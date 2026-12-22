"""Recover missed, short transport controls during active work."""

from __future__ import annotations
import os
import re
import json
import base64
import asyncio
import logging
from collections.abc import Callable, Awaitable

import soxr
import numpy as np
from websockets.asyncio.client import connect

from reachy_companion.hanova import nas
from reachy_companion.live.behavior import LiveActionGuard
from reachy_companion.openai_realtime import _transcription
from reachy_companion.conversation_mode import ConversationMode


logger = logging.getLogger(__name__)
_BYTES_PER_SECOND = 32000
_PRE = _BYTES_PER_SECOND // 2  # include the name before the VAD rising edge
_MAX = _BYTES_PER_SECOND * 5
_ENDPOINT = "wss://api.openai.com/v1/realtime?intent=transcription"


def transport_command(line: str, mode: ConversationMode = ConversationMode.GROUP) -> tuple[str, str] | None:
    """Only accept complete commands. Never grant a conversation turn from this path."""
    gate = LiveActionGuard(mode)
    gate.input_delta(line, 0, 1)
    if gate.is_stop():
        return "stop", gate.request
    # Only the explicit stop may bypass Live without a name.
    if not gate.named:
        return None
    text = re.sub(r"[。！!. ]+$", "", gate.request.casefold())
    if re.fullmatch(
        r"(?:(?:請|请|先|幫我|帮我)\s*){0,3}(?:暫停|暂停)(?:一下|播放)?|(?:please )?pause(?: playback)?", text
    ):
        return "pause", text
    if re.fullmatch(r"(?:請|请|幫我|帮我)?(?:繼續|继续)(?:播放|播)?|(?:please )?resume(?: playback)?", text):
        return "resume", text
    if re.fullmatch(
        r"(?:請|请|幫我|帮我)?(?:播|播放|跳到|換|换)?下一(?:段|部|個|个)(?:影片|視頻|视频)?|(?:please )?next (?:clip|video)",
        text,
    ):
        return "skip", text
    return None


async def recognize(pcm: bytes) -> str:
    """Commit one bounded speech segment. Discard all partial results."""
    samples = soxr.resample(np.frombuffer(pcm, dtype="<i2"), 16000, 24000)
    config = _transcription()
    if config["model"] != "gpt-live-transcribe":
        return ""
    async with connect(
        _ENDPOINT,
        additional_headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
        proxy=None,
        close_timeout=0.3,
        max_queue=16,
    ) as ws:
        audio = {"format": {"type": "audio/pcm", "rate": 24000}, "transcription": config, "turn_detection": None}
        await ws.send(
            json.dumps({"type": "session.update", "session": {"type": "transcription", "audio": {"input": audio}}})
        )
        async for raw in ws:
            event = json.loads(raw)
            if event["type"] == "session.updated":
                await ws.send(
                    json.dumps(
                        {"type": "input_audio_buffer.append", "audio": base64.b64encode(samples.tobytes()).decode()}
                    )
                )
                await ws.send('{"type":"input_audio_buffer.commit"}')
            elif event["type"] == "conversation.item.input_audio_transcription.completed":
                return str(event.get("transcript") or "")
            elif event["type"] in ("error", "conversation.item.input_audio_transcription.failed"):
                break
    return ""


class ControlRecovery:
    """Hold only a short in-memory utterance from the existing robot microphone."""

    def __init__(
        self,
        deliver: Callable[[str, str], Awaitable[None]],
        mode: Callable[[], ConversationMode] = lambda: ConversationMode.GROUP,
    ):
        """Start empty. The handler supplies activity, privacy and lifecycle checks."""
        self._deliver = deliver
        self._mode = mode
        self._samples = bytearray()
        self._recording = False
        self._pending: set[asyncio.Task[None]] = set()
        self._sequence = self._handled = 0
        self._cursor: nas.CursorToken | None = None

    def feed(self, data: bytes) -> None:
        """Retain pre-roll, or an entire short utterance. Never classify a truncated tail."""
        self._samples.extend(data)
        if len(self._samples) > _MAX:
            self._recording = False
        if not self._recording:
            del self._samples[:-_PRE]

    def edge(self, speaking: bool, eligible: bool) -> None:
        """Let a second speaker start while the first transcription is pending."""
        if speaking:
            self._recording = eligible
            self._cursor = nas.peek_next()[1] if eligible else None
        elif self._recording:
            self._recording = False
            if eligible and len(self._pending) < 2 and len(self._samples) >= _BYTES_PER_SECOND // 2:
                self._sequence += 1
                task = asyncio.create_task(self._check(bytes(self._samples), self._sequence, self._cursor))
                self._pending.add(task)
                task.add_done_callback(self._pending.discard)
            self._samples.clear()

    async def _check(self, data: bytes, sequence: int, cursor: nas.CursorToken | None) -> None:
        try:
            # Give late primary deltas priority. An accepted Live turn cancels this task.
            await asyncio.sleep(0.55)
            command = transport_command(await asyncio.wait_for(recognize(data), 6.0), self._mode())
            if command and command[0] == "skip" and (cursor is None or nas.peek_next()[1] != cursor):
                return
            if command and sequence > self._handled:
                self._handled = sequence
                await self._deliver(*command)
        except Exception as exc:
            logger.warning("Live control verification unavailable (%s)", type(exc).__name__)

    def clear(self) -> None:
        """Drop stale data on a primary address, mute, mode change or disconnect."""
        self._recording = False
        self._samples.clear()
        self._handled = self._sequence
        for task in self._pending:
            task.cancel()

    async def close(self) -> None:
        """Retire pending network work before the peer is replaced."""
        self.clear()
        if self._pending:
            await asyncio.gather(*self._pending, return_exceptions=True)
