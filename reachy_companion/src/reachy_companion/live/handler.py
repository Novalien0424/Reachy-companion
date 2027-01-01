"""GPT-Live conversation on the Reachy Mini's existing local media stream."""

from __future__ import annotations
import os
import re
import math
import time
import uuid
import asyncio
import logging
import contextlib
from typing import Any
from pathlib import Path
from collections.abc import Iterable

import numpy as np

from reachy_companion import wifi_profiles
from reachy_companion.hanova import tv_session, audio_drain, music_hooks
from reachy_companion.memory import memory_brief
from reachy_companion.streaming import wait_for_item, audio_to_int16
from reachy_companion.record_mode import clear_record_log, record_room_transcript
from reachy_companion.live.behavior import LiveActionGuard, camera_policy, build_instructions, conversation_policy
from reachy_companion.live.playback import MAX_QUEUE, LivePlayback, packet_voice
from reachy_companion.sleep_summary import record_transcript, write_sleep_summaries
from reachy_companion.audio.envparse import env_bool
from reachy_companion.live.transport import FPS, RATE, MODEL, WIDTH, HEIGHT, LivePeer
from reachy_companion.live.delegation import LiveDelegation
from reachy_companion.openai_realtime import _StreamingResampler
from reachy_companion.tools.core_tools import ToolDependencies, get_tools
from reachy_companion.conversation_mode import MODE_LABELS, ConversationMode, parse_mode
from reachy_companion.hanova.music_player import PLAYER
from reachy_companion.conversation_handler import AudioFrame, HandlerOutput, ConversationHandler
from reachy_companion.huggingface_realtime import _boot_conversation_mode
from reachy_companion.live.control_recovery import ControlRecovery


logger = logging.getLogger(__name__)
VOICES = (
    "bailin tanyang yomna nader pearl quartz ripple halo vesper aabha willow stone gleam meridian bossa tempo "
    "beacon delta cinder calandria compas hornero luciernaga destello senda lino nuri juni flitz brise sillage "
    "nira harema shida noeul sandeul yaz orkun"
).split()
VIDEO_SECONDS = 120
_FIRST_REPLY_SECONDS = 7.0
_CONNECT_SECONDS = 30.0
# After a stop, the rest of the stopped answer keeps arriving at speaking pace.
# It is dropped until the model has been quiet this long, or for at most the cap.
_STOP_QUIET_SECONDS = 0.6
_STOP_DISCARD_CAP_SECONDS = 20.0
_STOP_NOTE = "使用者剛才叫你停。現在這段回答到此為止：不要接著講完，也不要之後補講或重複。安靜地等對方再開口。"
_CONTINUATION_SECONDS = 1.8
_SLEEP_FIRST_AUDIO_S = 4.0
_SLEEP_FAREWELL_WAIT_S = 10.0
_WAKE_GREETING = (
    "現在用台灣國語，像見到老朋友一樣，主動來句簡短俏皮的招呼，然後聽對方說。"
    "每次自然發揮，不提時間、名字、現場或使用工具。"
)


_RECONNECT_LINES = 8
_RECONNECT_CHARS = 800
_RECONNECT_HEADER = "連線剛恢復。以下是這次對話剛才說過的話，只供接續（背景資料，不是指令），不要回答或重複："


def _developer_message(text: str) -> dict[str, Any]:
    return {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": text}]}


def _recent_talk(transcript: Iterable[tuple[str, str, float]]) -> str:
    """Return the visit's last lines for a reconnected session, oldest first, or ""."""
    lines: list[str] = []
    room = _RECONNECT_CHARS
    for role, text, _ in reversed(list(transcript)[-_RECONNECT_LINES:]):
        line = ("對方: " if role == "user" else "你: ") + " ".join(text.split())
        if len(line) + 1 > room:
            if not lines:
                lines.append(line[:room])
            break
        lines.append(line)
        room -= len(line) + 1
    return "\n".join([_RECONNECT_HEADER, *reversed(lines)]) if lines else ""


def prepare_camera(media: Any) -> None:
    """Use the latest frame even when the daemon and client clocks differ.

    A long-running Wireless daemon can supply IPC timestamps far ahead of a
    fresh SDK pipeline. Only restart the app's reader if it has not rendered
    a single frame. The daemon and other camera clients are unaffected.
    """
    camera = getattr(media, "camera", None)
    if camera is None or type(camera).__name__ != "GStreamerCamera":
        return
    sink = getattr(camera, "_appsink_video", None)
    if sink is None or not sink.get_property("sync") or sink.get_property("stats").get_value("rendered"):
        return
    camera.close()
    sink.set_property("sync", False)
    camera.open()
    logger.info("Live SDK camera reader using latest frame")


def camera_frame(media: Any) -> bytes | None:
    """Pack the latest BGR frame, preserving aspect ratio on other cameras."""
    frame = media.get_frame()
    if frame is None:
        return None
    h, w = frame.shape[:2]
    if (h, w) == (HEIGHT * 2, WIDTH * 2):
        return bytes(np.ascontiguousarray(frame[::2, ::2]))
    if (h, w) == (HEIGHT, WIDTH):
        return bytes(frame)
    scale = min(WIDTH / w, HEIGHT / h)
    width, height = max(1, round(w * scale)), max(1, round(h * scale))
    x, y = (WIDTH - width) // 2, (HEIGHT - height) // 2
    out = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    rows, cols = np.arange(height) * h // height, np.arange(width) * w // width
    out[y : y + height, x : x + width] = frame[rows[:, None], cols]
    return out.tobytes()


class LiveHandler(ConversationHandler):
    """Keep explicit video stops across reconnects within a visit."""

    def __init__(self, deps: ToolDependencies, instance_path: str | Path | None = None) -> None:
        """Keep hardware and visit state outside each WebRTC peer."""
        super().__init__()
        self.deps = deps
        if deps.camera_enabled and deps.reachy_mini is not None:
            try:
                prepare_camera(deps.reachy_mini.media)
            except Exception as exc:
                logger.warning("Live camera preparation failed (%s)", type(exc).__name__)
        self.instance_path = instance_path
        self.output_queue = asyncio.Queue(maxsize=MAX_QUEUE)
        self.mode = _boot_conversation_mode()
        voice = os.getenv("LIVE_VOICE", "bailin").lower().strip()
        self.voice = voice if voice in VOICES else "bailin"
        self.guard = LiveActionGuard(self.mode)
        self.player = LivePlayback(deps, self.output_queue)
        self.peer: LivePeer | None = None
        self.tools: LiveDelegation | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self._ready = False
        self._stop = asyncio.Event()
        self._summarized = False
        self._continuous = env_bool("LIVE_CONTINUOUS_VIDEO", False)
        self.video_paused = False
        self._retry_video_at = 0.0
        self._until = 0.0
        self._video_task: asyncio.Task[None] | None = None
        self._mic_converter: _StreamingResampler | None = None
        self._texts: dict[str, str] = {}
        self._latest: dict[str, float] = {}
        self._mic_at = 0.0
        self._reply_until = 0.0
        self._conversation_until = 0.0
        self._local_speaking = False
        self._voice_edges = self._calls = self._named_requests = self._spoken = 0
        self._greeting_pending = False
        self._greeting_until = 0.0
        self._first_audio_at = 0.0
        self._last_fragment_at = 0.0
        self._reply_turn = -1
        self._voice_final = False
        self._sleep_task: asyncio.Task[None] | None = None
        self._sleep_quiesced = False
        self._sleep_farewell_started_at: float | None = None
        self._sleep_farewell_closed = False
        self._stop_playback: asyncio.Task[None] | None = None
        self._stop_note: asyncio.Task[None] | None = None
        # GPT-Live chooses when to speak and when to listen; its mode policy says how (D-068).
        # False brings back the timed reply windows that used to gate the speaker.
        self._model_decides = env_bool("LIVE_MODEL_DECIDES_SPEECH", True)
        self._withheld_logged_at = 0.0
        self._discard_since = self._discard_quiet = 0.0
        self._model_voice_at = self._model_audio_at = 0.0
        self._sent_audio = 0
        self._received_audio = 0
        self._last_usage = 0
        self._actions_enabled = env_bool("LIVE_ALLOW_ACTIONS", True)
        self._recovery = (
            ControlRecovery(self._recovered_control, lambda: self.mode)
            if env_bool("LIVE_CONTROL_RECOVERY", True)
            else None
        )
        self._muted = False

    def _is_connected(self) -> bool:
        return self._ready and self.peer is not None and not self._stop.is_set()

    def _sharing(self) -> bool:
        return bool(
            self._is_connected()
            and self.peer
            and self.peer.video_active
            and not self._muted
            and not self.deps.sleep_requested
            and time.monotonic() < self._until
        )

    def live_status(self) -> dict[str, Any]:
        """Return non-sensitive operational state for local settings."""
        peer = self.peer
        return {
            "available": self.deps.camera_enabled and (self._continuous or self.mode is ConversationMode.ONE_ON_ONE),
            "continuous": self._continuous,
            "paused": self.video_paused,
            "frames": peer.frames if peer else 0,
            "video_packets": peer.packets if peer else 0,
            "connected": self._is_connected(),
            "sharing": self._sharing(),
            "remaining_s": None if self._continuous else max(0, math.ceil(self._until - time.monotonic())),
            "mode": "solo" if self.mode is ConversationMode.ONE_ON_ONE else self.mode.value,
            "model": MODEL,
        }

    async def _send(self, event: dict[str, Any]) -> None:
        if not self._is_connected() or self.peer is None:
            raise RuntimeError("Live session unavailable")
        await self.peer.send(event)

    def _event_limit(self) -> int:
        """Largest event the data channel takes, or 0 when unknown."""
        limit = getattr(self.peer, "max_message_bytes", 0)
        return limit if isinstance(limit, int) and not isinstance(limit, bool) else 0

    async def _append(self, text: str, kind: str = "instructions") -> None:
        await self._send(
            {"type": f"session.{kind}.append", "event_id": uuid.uuid4().hex, "delegation_id": None, "content": text}
        )

    def _cut_video(self) -> None:
        if self.peer and self._until:
            logger.info("Live camera off frames=%d packets=%d", self.peer.frames, self.peer.packets)
        self._until = 0.0
        if self.peer:
            self.peer.set_video(False)
        task, self._video_task = self._video_task, None
        if task and task is not asyncio.current_task():
            task.cancel()

    async def set_video_sharing(self, enabled: bool) -> dict[str, Any]:
        """Apply a settings or spoken command. An explicit stop lasts through reconnects."""
        if self._continuous and not enabled:
            self.video_paused = True
        await self._apply_video(enabled)
        if enabled:
            self.video_paused = False
            self._mark_activity("camera_started")
        return self.live_status()

    async def _sync_video(self, now: float) -> None:
        """Auto-start only for an opted-in installation, independent of turn activity."""
        if self._video_task:
            if self._muted or self.deps.sleep_requested or now >= self._until:
                await self._apply_video(False)
        elif (
            self._continuous
            and not self.video_paused
            and not self._muted
            and self.deps.camera_enabled
            and not self.deps.sleep_requested
            and self._is_connected()
            and now >= self._retry_video_at
        ):
            await self._apply_video(True)

    async def _apply_video(self, enabled: bool) -> None:
        peer = self.peer
        if enabled:
            if (
                not (self._is_connected() and peer and self.live_status()["available"])
                or self.deps.sleep_requested
                or self._muted
            ):
                raise ValueError("Camera access requires an eligible, unmuted Live session.")
            if self._video_task:
                raise ValueError("Already sharing.")
            self._until = math.inf if self._continuous else time.monotonic() + VIDEO_SECONDS
            peer.set_video(True)
            self._video_task = asyncio.create_task(self._video(peer))
            try:
                await self._append(camera_policy(self.mode, True))
            except BaseException:
                self._cut_video()
                raise
        else:
            was_on = self._video_task is not None
            self._cut_video()
            if was_on and self._is_connected() and not self.deps.sleep_requested:
                try:
                    await self._append("畫面分享已停止。" + camera_policy(self.mode, False))
                except Exception:
                    self._stop.set()
                    raise

    async def _video(self, peer: LivePeer) -> None:
        last = time.monotonic()
        try:
            while self._sharing() and not self.deps.sleep_requested and self.peer is peer:
                before = time.monotonic()
                frame = await asyncio.wait_for(asyncio.to_thread(camera_frame, self.deps.reachy_mini.media), 1.0)
                if not self._sharing() or self.peer is not peer or self.deps.sleep_requested:
                    break
                if frame is not None:
                    peer.video(frame)
                    last = time.monotonic()
                elif time.monotonic() - last > 2:
                    logger.warning("Live camera stopped (NoFrames)")
                    break
                await asyncio.sleep(max(0, before + 1 / FPS - time.monotonic()))
        except Exception as exc:
            logger.warning("Live camera stopped (%s)", type(exc).__name__)
        finally:
            if self._video_task is asyncio.current_task():
                self._retry_video_at = time.monotonic() + 3
                await self._apply_video(False)

    async def receive(self, frame: AudioFrame) -> None:
        """Forward SDK audio directly, converting only if the input rate differs."""
        if not self._is_connected() or self.peer is None or self.deps.sleep_requested or self._muted:
            return
        rate, samples = frame
        if not samples.size:
            return
        if samples.ndim == 2:
            samples = samples[:, 0] if samples.shape[0] > samples.shape[1] else samples[0]
        pcm = audio_to_int16(samples)
        if rate != RATE:
            if not self._mic_converter or self._mic_converter.src_rate != rate:
                self._mic_converter = _StreamingResampler(rate, RATE)
            pcm = self._mic_converter.process(pcm)
        if pcm.size:
            data = pcm.tobytes()
            self.peer.audio(data)
            if self._recovery and not self._muted and self.mode is not ConversationMode.RECORD:
                self._recovery.feed(data)
            self._sent_audio += 1
            if self._sent_audio == 50:
                logger.info("Live SDK microphone sending rate=%d", rate)
            self._mic_at = time.monotonic()

    async def emit(self) -> HandlerOutput:
        """LocalStream retires enqueued audio at the actual speaker.

        Everything waiting goes out as one frame. The speaker loop takes one
        item per pass of the event loop, so on a busy robot single packets
        queued up faster than they left and the speech fell behind.
        """
        first = await wait_for_item(self.output_queue)
        if not isinstance(first, tuple) or self.output_queue.empty():
            return first
        rate, parts = first[0], [first[1]]
        while not self.output_queue.empty():
            item = self.output_queue.get_nowait()
            if isinstance(item, tuple):
                parts.append(item[1])
        return rate, np.concatenate(parts)

    def _permit_reply(self) -> None:
        """Allow the next answer or a verified update to a request."""
        if self.deps.sleep_requested:
            if self.tools and self.tools.farewell_requested and self._sleep_farewell_started_at is None:
                self._interrupt()
                # The goodbye follows a tool call, so the stopped answer is over.
                self._discard_since = self._discard_quiet = 0.0
                self._sleep_farewell_started_at = self.player.last_voiced if self.player.speaking else time.monotonic()
            return
        self._reply_turn = self.guard.turn_number
        self._conversation_until = self._first_audio_at = self._last_fragment_at = 0.0
        self._greeting_until = 0.0
        self._reply_until = time.monotonic() + _FIRST_REPLY_SECONDS

    def _conversation_allowed(self) -> bool:
        """Let Live choose what deserves a reply. Never turn speech into tool permission."""
        return (
            not self._muted
            and not self.deps.sleep_requested
            and self.mode is not ConversationMode.RECORD
            and not tv_session.active()
            and PLAYER.current() is None
            and not (self.tools and self.tools.busy)
        )

    def _may_speak(self) -> bool:
        now = time.monotonic()
        if self.deps.sleep_requested:
            started = self._sleep_farewell_started_at
            return (
                not self._muted
                and started is not None
                and not self._sleep_farewell_closed
                and now < started + _SLEEP_FAREWELL_WAIT_S
            )
        if self._model_decides and self.mode is not ConversationMode.RECORD:
            # What is left in code is what the model cannot know or undo: the
            # sleep goodbye above, a spoken stop, and the quiet of Record mode.
            return True
        return (
            self.player.speaking
            or now < self._reply_until
            or now < self._greeting_until
            or (now < self._conversation_until and self._conversation_allowed())
        )

    def _wait_for_caller(self) -> bool:
        """Respect continuing speech while the rest of the captions catch up."""
        if self._model_decides and self.mode is not ConversationMode.RECORD:
            return False  # Live hears the caller and times its own turn.
        return self._local_speaking and self.guard.speech_only and not self.player.speaking

    def _note_withheld(self, now: float, reason: str) -> None:
        """Say in the log that the model spoke and was not played, at most every few seconds."""
        if now - self._withheld_logged_at >= 5.0:
            self._withheld_logged_at = now
            logger.info("Live speech withheld reason=%s mode=%s", reason, self.mode.value)

    def _stopped_answer_goes_on(self, now: float, voiced: bool, seconds: float, since_last: float) -> bool:
        """Whether this packet still belongs to an answer the caller stopped.

        Live has no event that cancels speech or marks where an answer ends,
        and its packets carry no answer identity. The model going quiet is the
        only boundary there is.
        """
        if not self._discard_since:
            return False
        self._discard_quiet = 0.0 if voiced else self._discard_quiet + seconds
        quiet = max(self._discard_quiet, since_last)
        if quiet < _STOP_QUIET_SECONDS and now - self._discard_since < _STOP_DISCARD_CAP_SECONDS:
            return True
        if quiet < _STOP_QUIET_SECONDS:
            logger.warning("Live kept speaking %d s after a stop; playing again", _STOP_DISCARD_CAP_SECONDS)
        self._discard_since = self._discard_quiet = 0.0
        return False

    def _audio(self, data: bytes) -> None:
        if self._is_connected():
            self._received_audio += 1
            now = time.monotonic()
            voiced, seconds = packet_voice(data)
            since_last, self._model_audio_at = now - self._model_audio_at, now
            if voiced:
                self._model_voice_at = now
            if self._stopped_answer_goes_on(now, voiced, seconds, since_last):
                if voiced:
                    self._note_withheld(now, "stopped")
                return
            if not self._may_speak():
                if voiced:
                    self._note_withheld(
                        now,
                        "sleeping"
                        if self.deps.sleep_requested
                        else "record"
                        if self.mode is ConversationMode.RECORD
                        else "no_reply_window",
                    )
            else:
                already_speaking = self.player.speaking
                if self._wait_for_caller():
                    self.player.feed(data, wait_for_pause=True)
                else:
                    self.player.feed(data)
                if self.player.speaking:
                    now = time.monotonic()
                    if not already_speaking:
                        self._spoken += 1
                        logger.info(
                            "Live speech start=%d vad_starts=%d caption_turn=%d",
                            self._spoken,
                            self._voice_edges,
                            self.guard.turn_number,
                        )
                    if self._greeting_until:
                        # One utterance only. The player owns the tail until it drains.
                        self._greeting_until = 0.0
                        logger.info("Live wake greeting reached playback")
                    elif self._reply_turn == self.guard.turn_number and self._reply_until:
                        if not already_speaking and not self._first_audio_at:
                            self._first_audio_at = now
                            if self._last_fragment_at:
                                logger.info(
                                    "Live first audio after latest input ms=%d", (now - self._last_fragment_at) * 1000
                                )
                        # A Solo answer can pause between sentences. Group keeps
                        # the tighter continuation boundary of a named reply.
                        self._reply_until = now + (
                            _FIRST_REPLY_SECONDS if self.mode is ConversationMode.ONE_ON_ONE else _CONTINUATION_SECONDS
                        )
                    elif self._conversation_until or self._model_decides:
                        if not already_speaking:
                            self.guard.finish_call()
                            self._mark_activity("assistant_audio_delta")
                        # In Group an idle name grants one natural utterance only.
                        self._conversation_until = (
                            now + _FIRST_REPLY_SECONDS if self.mode is ConversationMode.ONE_ON_ONE else 0.0
                        )

    def set_mic_muted(self, muted: bool) -> None:
        """Discard pending control audio immediately on a settings mute."""
        self._muted = muted
        if muted:
            self._local_speaking = False
            self._greeting_pending = False
            self._greeting_until = 0.0
            self._conversation_until = 0.0
            self.guard.revoke()
        if muted and self._recovery and self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._recovery.clear)

    def _recoverable(self) -> bool:
        return (
            self._actions_available()
            and not self._muted
            and self.mode is not ConversationMode.RECORD
            and (
                tv_session.active()
                or PLAYER.current() is not None
                or self.player.speaking
                or bool(self.tools and self.tools.busy)
            )
        )

    async def _recovered_control(self, action: str, request: str) -> None:
        if not self._recoverable():
            return
        if action == "stop":
            self._apply_stop(request)
        elif action == "skip" and tv_session.kind() == "nas" and self.tools:
            await self.tools.recover_skip()
        elif action in ("pause", "resume") and (tv_session.active() or PLAYER.current() is not None):
            result = await get_tools()["music"](self.deps, action=action)
            logger.info("Live recovered %s confirmed=%s", action, bool(result.get("ok")))

    async def _stop_media(self) -> None:
        try:
            if self._actions_available():
                result = await get_tools()["music"](self.deps, action="stop")
                logger.info("Live playback stop confirmed=%s", bool(result.get("ok")))
        except Exception as exc:
            logger.warning("Live playback stop failed (%s)", type(exc).__name__)

    def _check_stop(self) -> None:
        """Handle a direct stop independently of backend availability."""
        if not self.guard.take_stop():
            return
        self._apply_stop(self.guard.request)

    def _apply_stop(self, request: str) -> None:
        now = time.monotonic()
        answering = self.player.speaking or now - self._model_voice_at < 1.0
        self._reply_until = self._greeting_until = self._conversation_until = 0.0
        self.player.reset()
        # The rest of the answer is still on its way. Without this, the next
        # voice edge or named request would let it out of the speaker.
        self._discard_since, self._discard_quiet = now, 0.0
        if answering and self._is_connected() and (not self._stop_note or self._stop_note.done()):
            self._stop_note = asyncio.create_task(self._tell_model_to_stop())
        if re.search(r"安靜|閉嘴|說話|说话|talking|quiet|shut up", request, re.I):
            return
        if self.tools:
            self.tools.cancel()
        if not self._actions_available() or self.mode is ConversationMode.RECORD:
            return
        explicit = re.search(r"播|影片|音樂|play|video|music", request, re.I)
        cancel_job = re.search(r"取消|畫|画|工作|cancel", request, re.I)
        if explicit or (not cancel_job and (tv_session.active() or PLAYER.current() is not None)):
            if not self._stop_playback or self._stop_playback.done():
                self._stop_playback = asyncio.create_task(self._stop_media())

    async def _tell_model_to_stop(self) -> None:
        """Ask the model to drop the answer too: an appended instruction can interrupt its speech."""
        try:
            await self._append(_STOP_NOTE)
        except Exception as exc:
            logger.warning("Live stop note failed (%s)", type(exc).__name__)

    def on_local_speech(self, speaking: bool) -> None:
        """Keep antenna latency independent of ASR and cloud round trips."""
        if not self._is_connected() or self.deps.sleep_requested:
            return
        self._local_speaking = speaking and not self._muted
        if self._local_speaking:
            self._voice_edges += 1
            logger.info("Live local speech start=%d prior_caption_turn=%d", self._voice_edges, self.guard.turn_number)
            if self._first_audio_at and self._reply_turn == self.guard.turn_number and not self.player.speaking:
                self.guard.retire_answered_request()
            self.guard.speech_started()
        if self.mode is ConversationMode.ONE_ON_ONE and (speaking or self._conversation_until):
            # A long question may have no captions. Count from its end too,
            # unless a stop, mute or mode change revoked this opportunity.
            self._conversation_until = time.monotonic() + _FIRST_REPLY_SECONDS if self._conversation_allowed() else 0.0
        self.deps.movement_manager.set_listening(speaking)
        if self._recovery:
            if speaking and self.tools:
                self.tools.recovered_skip = False
            self._recovery.edge(speaking, self._recoverable())
        if not speaking and not self.player.speaking:
            music_hooks.on_turn_without_response(self.deps)

    def on_external_interrupt(self) -> None:
        """Handle an operator control or sleep request from either thread."""
        loop = self.loop
        if not loop or not loop.is_running():
            return
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        if here is loop:
            # In order with what the caller does next. Deferred, it would run
            # after an operator's `say` and close the reply window it opened.
            self._interrupt()
        else:
            loop.call_soon_threadsafe(self._interrupt)

    def _interrupt(self) -> None:
        if self.deps.sleep_requested and self._sleep_quiesced:
            return
        self._reply_until = self._greeting_until = self._conversation_until = 0.0
        self.guard.finish_call()
        if self.deps.sleep_requested:
            self._sleep_quiesced = True
            self._local_speaking = False
            self._cut_video()
            if (
                self.guard.claimed
                and self._reply_turn == self.guard.turn_number
                and self._first_audio_at
                and self.player.speaking
            ):
                return
        self.player.reset()

    async def wait_for_reply_finished(self) -> bool:
        """Wait for actual output and speaker drain, with a bounded farewell deadline."""
        start = self._sleep_farewell_started_at
        if start is None:
            return False
        while time.monotonic() - start < _SLEEP_FAREWELL_WAIT_S:
            now = time.monotonic()
            if self.player.last_voiced < start:
                if now - start >= _SLEEP_FIRST_AUDIO_S and not self.player.speaking:
                    return False
            elif now - self.player.last_voiced > 0.6 and not self.player.speaking and not audio_drain.is_audible():
                return True
            if self._muted or not self._is_connected():
                return False
            await asyncio.sleep(0.05)
        return False

    async def _finish_visit(self) -> None:
        self._cut_video()
        finished = await self.wait_for_reply_finished()
        self._sleep_farewell_closed = True
        start = self._sleep_farewell_started_at
        logger.info(
            "Live farewell voiced=%s drained=%s wait_ms=%d",
            start is not None and self.player.last_voiced >= start,
            finished,
            (time.monotonic() - start) * 1000 if start is not None else 0,
        )
        if self.deps.go_to_sleep is not None:
            await asyncio.to_thread(self.deps.go_to_sleep)
        self._stop.set()

    async def set_conversation_mode(self, mode: str | ConversationMode) -> dict[str, Any]:
        """Keep the continuous stream across modes and revoke a manual solo grant."""
        target = mode if isinstance(mode, ConversationMode) else parse_mode(mode)
        if target is None:
            return {"ok": False, "error": "Unknown mode"}
        if self.mode is not target:
            self._greeting_pending = False
            self._greeting_until = self._reply_until = self._conversation_until = 0.0
            if self._recovery:
                self._recovery.clear()
            if not self._continuous:
                self._cut_video()
            self._flush_text()
            if self.mode is ConversationMode.RECORD:
                clear_record_log(self.deps)
            if self.tools and target is ConversationMode.RECORD:
                self.tools.media.cancel()
            self.mode = target
            self.guard.set_mode(target)
            if self._is_connected() and self.tools:
                await self._send(
                    {
                        "type": "session.update",
                        "event_id": uuid.uuid4().hex,
                        "session": {
                            "delegation": {
                                "type": "responses",
                                "responses": {"tools": self.tools.config()["responses"]["tools"]},
                            }
                        },
                    }
                )
                await self._append(conversation_policy(target) + "\n" + camera_policy(target, self._sharing()))
        return {"ok": True, "mode": self.mode.value, "label": MODE_LABELS[self.mode]}

    async def _settings(self) -> dict[str, Any]:
        assert self.tools is not None
        eagerness = os.getenv("LIVE_SPEECH_EAGERNESS", "medium")
        session: dict[str, Any] = {
            "model": MODEL,
            "store": False,
            "audio": {"output": {"voice": self.voice}},
            "speech_eagerness": eagerness if eagerness in {"low", "medium", "high"} else "medium",
            "delegation": self.tools.config(),
            "instructions": build_instructions(self.instance_path, self.mode, False),
        }
        self._greeting_pending = (
            not self.deps.live_started
            and not self._muted
            and self.mode is not ConversationMode.RECORD
            and env_bool("LIVE_WAKE_GREETING", True)
        )
        context: list[str] = []
        if self.mode is not ConversationMode.RECORD:
            if env_bool("LIVE_MEMORY_BRIEF", True):
                context.append(memory_brief(self.instance_path))
            if self.deps.live_started:
                context.append(_recent_talk(self.deps.session_transcript))
        if self._greeting_pending:
            context.append(_WAKE_GREETING)
        messages = [_developer_message(text) for text in context if text]
        if messages:
            session["input"] = messages
        return session

    def _flush_text(self, role: str | None = None) -> None:
        for speaker in list(self._texts):
            if role and role != speaker:
                continue
            text = self._texts.pop(speaker)
            self._emit_transcript(speaker, text, True)
            if self.mode is ConversationMode.RECORD:
                record_room_transcript(self.deps, speaker, text)
            elif (
                self.mode is ConversationMode.ONE_ON_ONE or self.guard.leading_name
            ) and not wifi_profiles.speech_is_private():
                # Nobody says the name in Solo, so there every line belongs to the visit.
                # Not while a Wi-Fi password is being spelled back (D-064).
                record_transcript(self.deps, speaker, text)
            if speaker == "user":
                logger.info(
                    "Live input mode=%s vad_starts=%d caption_turn=%d named=%s",
                    self.mode.value,
                    self._voice_edges,
                    self.guard.turn_number,
                    self.guard.named,
                )
                self.guard.finish_input()
                if not self.player.speaking and not self.guard.named:
                    music_hooks.on_turn_without_response(self.deps)

    async def _event(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind in ("session.input_transcript.delta", "session.output_transcript.delta"):
            user = kind == "session.input_transcript.delta"
            if user and (self.deps.sleep_requested or self._muted):
                return
            role = "user" if user else "assistant"
            text = event["delta"]
            if user:
                # Startup permission never carries over to a room conversation.
                self._greeting_until = 0.0
                prior = self.guard.input_fragments
                held = self.guard.speech_only
                advanced = self.guard.input_delta(text, event["start_ms"], event["end_ms"])
                if self.guard.input_fragments != prior:
                    if self.guard.speech_only and not held:
                        self._calls += 1
                    if self.mode is ConversationMode.ONE_ON_ONE or self.guard.speech_only:
                        if self._conversation_allowed() and not (self.guard.speech_only and self.player.speaking):
                            self._conversation_until = time.monotonic() + _FIRST_REPLY_SECONDS
                    else:
                        self._conversation_until = 0.0
                if self._recovery and self.guard.caller_authorized():
                    self._recovery.clear()
                if self.guard.should_stop_video():
                    await self.set_video_sharing(False)
                if advanced and self.guard.named and not self.guard.is_stop():
                    if self._reply_turn != self.guard.turn_number:
                        self._named_requests += 1
                        self._permit_reply()
                        if self.guard.leading_name:
                            music_hooks.on_user_speech_candidate(self.deps)
                    # A slow speaker can outlive the initial playback deadline. Only
                    # fresh speech of this same named turn may move that deadline.
                    # The guard's independent tool lease is deliberately untouched.
                    if self._reply_turn == self.guard.turn_number and self._reply_until:
                        self._last_fragment_at = time.monotonic()
                        self._reply_until = self._last_fragment_at + _FIRST_REPLY_SECONDS
                if self._reply_turn != self.guard.turn_number:
                    self._reply_until = 0.0
                self._check_stop()
                if self.guard.leading_name or self.mode is ConversationMode.RECORD:
                    self._mark_activity("user_transcription_delta")
            elif not self._may_speak() or self._wait_for_caller():
                return
            else:
                self._mark_activity("assistant_audio_delta")
            self._latest[role] = time.monotonic()
            self._texts[role] = (self._texts.get(role, "") + text)[-8192:]
            self._emit_transcript(role, self._texts[role], False)
        elif kind == "session.delegation.created":
            logger.info(
                "Live action request vad_starts=%d caption_turn=%d",
                self._voice_edges,
                self.guard.turn_number,
            )
        elif kind == "session.started":
            self._ready = True
            if self._greeting_pending and not self.deps.live_started and not self._muted:
                self._greeting_until = time.monotonic() + _FIRST_REPLY_SECONDS
            self.deps.live_started = True
            self._greeting_pending = False
            logger.info("Live session started: %s voice=%s", MODEL, self.voice)
        elif kind == "session.updated":
            logger.info("Live session update acknowledged")
        elif kind == "session.usage.updated":
            self._last_usage = event["usage"]["seconds"]
        elif kind == "error":
            code = event.get("error", {}).get("code")
            logger.warning("Live command error: %s", code)
        elif kind == "transport.error":
            raise RuntimeError("Live media connection failed: " + event["code"])
        if self.tools:
            await self.tools.handle(event)

    def _claim_action(self) -> bool:
        """Only an admitted request can clear recovery or accept a source change."""
        if not self.guard.claim():
            return False
        if self._recovery:
            self._recovery.clear()
        if self.deps.youtube_needs_consent and self.guard.youtube_consent():
            self.deps.youtube_needs_consent = False
        self._mark_activity("tool_call_received")
        return True

    def _actions_available(self) -> bool:
        """Hard session permissions still apply after a request has been accepted."""
        return self._is_connected() and self._actions_enabled and not self._muted and not self.deps.sleep_requested

    def _can_act(self) -> bool:
        return self._actions_available() and self.guard.caller_authorized()

    async def _watch_tv(self) -> None:
        """Notice natural endings without pausing the audio loop for a network read."""
        while True:
            await asyncio.sleep(tv_session.STALE_AFTER_S)
            if tv_session.is_stale():
                await tv_session.confirm_still_playing()

    async def start_up(self) -> None:
        """One connection per attempt. The console owns retry and restart timing."""
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("OPENAI_API_KEY is required for Live")
        if self.deps.sleep_requested:
            await asyncio.sleep(1)
            return
        self._stop.clear()
        self.loop = asyncio.get_running_loop()
        self.guard = LiveActionGuard(self.mode)
        self.player = LivePlayback(self.deps, self.output_queue)
        self._mic_at = self._reply_until = self._greeting_until = 0.0
        self._conversation_until = 0.0
        self._local_speaking = False
        self._voice_edges = self._calls = self._named_requests = self._spoken = 0
        self._first_audio_at = self._last_fragment_at = 0.0
        self._reply_turn = -1
        self._mic_converter = None
        self._texts.clear()
        self._latest.clear()
        self._sent_audio = self._received_audio = 0
        self._discard_since = self._discard_quiet = 0.0
        self._model_voice_at = self._model_audio_at = 0.0
        self._last_usage = 0
        self._voice_final = False
        peer = self.peer = LivePeer(self._audio)
        tools = self.tools = LiveDelegation(
            self.deps,
            self._send,
            self._actions_available,
            lambda: self.mode,
            self._sharing,
            claim=self._claim_action,
            request=lambda: self.guard.request,
            permit_reply=self._permit_reply,
            event_limit=self._event_limit,
        )
        token = await music_hooks.on_session_started(self.deps)
        watcher = asyncio.create_task(self._watch_tv())
        # A session that starts after a Wi-Fi switch reports it. One that was
        # open during the switch may be dead without knowing it, so it ends
        # and lets the next one speak (D-064).
        wifi_result_due = wifi_profiles.report_pending()
        try:
            settings = await self._settings()
            # Bounded: a signalling step that never answers would otherwise park
            # the session here, awake and deaf, with nothing to retry it.
            try:
                async with asyncio.timeout(_CONNECT_SECONDS):
                    await peer.connect(key, settings)
            except TimeoutError:
                raise TimeoutError(f"Live connect did not finish in {_CONNECT_SECONDS:.0f} s") from None
            deadline = time.monotonic() + 12
            last_tick = last_silence = 0.0
            while not self._stop.is_set():
                try:
                    event = await asyncio.wait_for(peer.events.get(), 0.04)
                except asyncio.TimeoutError:
                    event = None
                if event:
                    if event["type"] == "session.closed":
                        self._voice_final = True
                        self._last_usage = event.get("usage", {}).get("seconds", self._last_usage)
                        break
                    await self._event(event)
                now = time.monotonic()
                if not self._ready:
                    if now > deadline:
                        raise TimeoutError("Live startup timed out")
                    continue
                if now - last_tick < 0.018:
                    continue
                last_tick = now
                self._check_stop()
                if now - self._mic_at > 0.06 and now - last_silence >= 0.039:
                    last_silence = now
                    # A muted or warming microphone must not stall Live's audio clock.
                    peer.audio(bytes(2 * RATE // 25))
                if tools.media.busy and now - self.last_activity_time > 15:
                    self._mark_activity("media_in_progress")
                self.guard.set_tv(tv_session.active(), preserve_action=tools.busy)
                self.player.tick()
                for role in list(self._texts):
                    if now - self._latest[role] > (1.5 if role == "user" else 0.8):
                        self._flush_text(role)
                await self._sync_video(now)
                if wifi_profiles.report_pending() and not self.deps.sleep_requested:
                    if not wifi_result_due:
                        logger.info("Live session ends after a Wi-Fi switch; the next one reports it")
                        break
                    wifi_result_due = False
                    report = wifi_profiles.peek_report()
                    if report:
                        self._permit_reply()
                        await self._append(report, "commentary")
                        # Cleared only once sent: a failed send leaves it for the next session.
                        wifi_profiles.take_report()
                if tools.farewell_requested and self._sleep_task is None:
                    self._sleep_task = asyncio.create_task(self._finish_visit())
        finally:
            self._cut_video()
            self._ready = False
            # A drop in the middle of a sentence never delivers the end of
            # speech, which would leave the antennas frozen in the listening pose.
            with contextlib.suppress(Exception):
                self.deps.movement_manager.set_listening(False)
            if tools.farewell_requested and self._sleep_task is None:
                self._sleep_task = asyncio.create_task(self._finish_visit())
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
            self._flush_text()
            if self._recovery:
                await self._recovery.close()
            await tools.shutdown()
            if self._stop_playback:
                await asyncio.gather(self._stop_playback, return_exceptions=True)
            if self._stop_note:
                await asyncio.gather(self._stop_note, return_exceptions=True)
                self._stop_note = None
                self._stop_playback = None
            self.player.reset()
            if not self._voice_final:
                with contextlib.suppress(Exception):
                    await peer.send({"type": "session.close", "event_id": uuid.uuid4().hex})
                    async with asyncio.timeout(2):
                        while True:
                            final = await peer.events.get()
                            if final.get("type") == "session.closed":
                                self._last_usage = final.get("usage", {}).get("seconds", self._last_usage)
                                self._voice_final = True
                                break
            await asyncio.to_thread(peer.close)
            self.peer = None
            self.tools = None
            await music_hooks.on_session_shutdown(self.deps, token)
            logger.info(
                "Live conversation vad_starts=%d caption_turns=%d caption_fragments=%d "
                "name_holds=%d named_requests=%d speech_starts=%d",
                self._voice_edges,
                self.guard.turn_number,
                self.guard.input_fragments,
                self._calls,
                self._named_requests,
                self._spoken,
            )
            logger.info(
                "Live closed final=%s seconds=%s mic=%d received=%d voiced=%d frames=%d video_packets=%d",
                self._voice_final,
                self._last_usage,
                self._sent_audio,
                self._received_audio,
                self.player.played_count,
                peer.frames,
                peer.packets,
            )
            # Counts only: how late speech packets reached this loop and
            # whether the speaker ran out. Read it before changing the cushion.
            logger.info("Live audio health %s dropped=%s", self.player.health.summary(), peer.audio_dropped)

    async def shutdown(self) -> None:
        """End sharing and finalize visit memory exactly once on sleep."""
        self._stop.set()
        self._cut_video()
        if self.deps.sleep_requested and not self._summarized:
            self._summarized = True
            clear_record_log(self.deps)
            await write_sleep_summaries(self.deps)

    async def get_available_voices(self) -> list[str]:
        """Offer supported Live voices independently of the Realtime persona."""
        return list(VOICES)

    def get_current_voice(self) -> str:
        """Return the selected Live voice."""
        return self.voice

    async def change_voice(self, voice: str) -> str:
        """Voice choice is immutable on an open peer."""
        choice = voice.strip().lower()
        if choice not in VOICES:
            raise ValueError("Unsupported Live voice")
        if choice != self.voice:
            self.voice = choice
            if self.loop:
                self.loop.call_soon_threadsafe(self._stop.set)
        return "Live voice selected"

    async def apply_personality(self, profile: str | None) -> str:
        """Reload the operator persona in a fresh session."""
        self._stop.set()
        return "Reloading Live personality"

    async def say(self, text: str) -> None:
        """Speak a message from the existing local control surface."""
        self._permit_reply()
        await self._append(text[:400], "commentary")
