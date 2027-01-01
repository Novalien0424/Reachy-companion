"""Scripted caller into one real GPT-Live session with the installed package (D-071).

Do not run this file as it is: `build_live_voice_trial.py` on a Mac turns a
plan of sentences into synthetic Taiwan Mandarin speech and writes a copy of
this file with the audio inside. Pipe that copy to the apps Python on the
robot over SSH, with the app stopped and nobody in a visit.

What is real: the session, the voice and backend prompts, the tool list, the
turn guard and every rail in `LiveDelegation._invoke`, and `music` (search,
fetch and the robot's speaker; `TRIAL_REAL=` with no value makes it a stand-in
too). What is not: the microphone, the camera, the motors and every other
tool, which record their call and return a canned result. The handler's local
stop shortcut is not run, so a bare stop phrase shows as a refused tool call.
Audio goes out on an absolute 20 ms clock; paced with plain sleeps it arrives
stretched and is captioned as one word. `TRIAL_INPUT=typed` sends text.

It prints the caller's captions, Reachy's words and each tool call. The
sentences are the plan's own, so nothing from the household is in the output.
`TRIAL_GREETING=1` opens the session as the app does on the first connection
of a visit, with the wake greeting. A plan with `facts` starts the session
with those made-up memories in a temporary store, as the app starts one with
the household's, and runs `memory` and `recall` for real against that store.
"""
import os
import sys
import gzip
import json
import time
import base64
import shutil
import asyncio
import logging
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
from dotenv import load_dotenv


UTTERANCES: list = []  # filled in by the builder
OVERRIDE: dict | None = None  # filled in by the builder
FACTS: list = []  # filled in by the builder: made-up shared memories, newest first
BRIEF: str = ""  # filled in by the builder: the tree's startup memory text for FACTS

inst = Path.home() / ".config" / "reachy_companion"
load_dotenv(inst / ".env")
tmp = Path(tempfile.mkdtemp(prefix="trial-"))
os.environ["HANOVA_MEDIA_DIR"] = str(tmp)
logging.basicConfig(level=logging.WARNING, format="log: %(message)s")

from reachy_companion.live import (  # noqa: E402
    behavior,
    delegation,  # noqa: E402
    tool_context,
)
from reachy_companion.tools import core_tools as core  # noqa: E402
from reachy_companion.live.probe import _key  # noqa: E402
from reachy_companion.live.behavior import LiveActionGuard, build_instructions  # noqa: E402
from reachy_companion.live.transport import RATE, MODEL, LivePeer  # noqa: E402
from reachy_companion.conversation_mode import ConversationMode  # noqa: E402


if OVERRIDE:
    tool_context._DESCRIPTIONS.clear()
    tool_context._DESCRIPTIONS.update(OVERRIDE["descriptions"])
    tool_context._PARAMETER_DESCRIPTIONS.clear()
    tool_context._PARAMETER_DESCRIPTIONS.update(OVERRIDE["parameters"])
    behavior.backend_instructions = lambda: OVERRIDE["backend"]
    delegation.backend_instructions = behavior.backend_instructions
REAL = set(os.getenv("TRIAL_REAL", "music,memory" if FACTS else "music").split(","))
MODE = ConversationMode.ONE_ON_ONE
TYPED = os.getenv("TRIAL_INPUT") == "typed"
typed = {"ms": 1000}
T0 = time.monotonic()


def say(*parts):
    """Print one line with the time since the start."""
    print(f"[{time.monotonic() - T0:6.1f}]", *parts, flush=True)


def canned(name, args):
    """Return the stand-in result of a tool that is not run for real."""
    a = args.get("action")
    if name == "face":
        return {"status": "saved", "name": args.get("name")} if a == "remember" else {"status": "unknown"}
    if name == "email_send":
        if args.get("confirm"):
            return {"ok": True, "status": "sent"}
        return {"status": "needs_confirmation", "response_text": f"要寄給 {args.get('to')}，主旨「{args.get('subject')}」，內容「{args.get('body')}」。確定要寄嗎？"}
    if name == "drive" and a == "trash":
        if args.get("confirm"):
            return {"ok": True, "status": "trashed"}
        return {"status": "needs_confirmation", "summary": "要把「測試筆記.txt」丟到垃圾桶嗎？"}
    if name == "drive":
        return {"ok": True, "count": 2, "files": [{"id": "f-001", "name": "測試筆記.txt"}, {"id": "f-002", "name": "旅行照片.jpg"}]}
    if name in ("camera", "look_around"):
        return {"ok": False, "error": "測試中，相機沒有接上。", "direction_requested": args.get("direction")}
    if name == "youtube":
        return {"ok": True, "status": "playing", "title": args.get("query")}
    if name == "go_to_sleep":
        return {"status": "sleeping_soon", "farewell_context": {"reason": "user_asked_to_end_the_interaction", "listening_stopped": True, "person": None}}
    if name.endswith("get_time"):
        return {"ok": True, "local_time": "2027-01-01 17:30", "weekday": "Friday"}
    return {"ok": True, "status": "done"}


core.build_remote_client = lambda alias, *a, **k: MagicMock()
core.initialize_tools(instance_path=inst, force=True)
for tool in core.ALL_TOOLS.values():
    if tool.name in REAL:
        continue

    def make(name):
        """Build the stand-in call for one tool."""
        async def fake(self, deps, **kwargs):
            return canned(name, kwargs)
        return fake

    type(tool).__call__ = make(tool.name)

robot = MagicMock()
robot._daemon_http_url = "http://127.0.0.1:8000"
# With made-up memories the store is a temporary one: the household's own is not read or written.
memory_home = tmp / "instance" if FACTS else inst
if FACTS:
    from reachy_companion.memory import add_memory_fact

    for fact in reversed(FACTS):
        add_memory_fact(memory_home, fact)
deps = core.ToolDependencies(
    robot, MagicMock(), instance_path=memory_home, camera_enabled=True, face_recognizer=MagicMock(),
    set_conversation_mode=MagicMock(), go_to_sleep=MagicMock(), begin_sleep=MagicMock(),
)


def voice_prompt() -> str:
    """Return the voice prompt, with the tree's replacements when the builder gave any."""
    text = build_instructions(inst, MODE, False)
    for old, new in (OVERRIDE or {}).get("voice", []):
        if old not in text:
            print("voice override did not apply:", old[:30])
        text = text.replace(old, new)
    return text


async def main() -> int:
    """Open the session, speak the plan and print what happened."""
    guard = LiveActionGuard(MODE)
    peer = LivePeer(lambda data: None)

    async def send(event):
        if str(event.get("type", "")).endswith(".append"):
            say("  APPEND", event["type"].split(".")[1] + ":", str(event.get("content"))[:80])
        await peer.send(event)

    bridge = delegation.LiveDelegation(
        deps, send, lambda: True, lambda: MODE, lambda: False,
        claim=guard.claim, request=lambda: guard.request, permit_reply=lambda: None,
        event_limit=lambda: peer.max_message_bytes,
    )
    invoke = bridge._invoke

    async def logged(active, item):
        result, extra = await invoke(active, item)
        keep = {k: (v if len(str(v)) < 90 else str(v)[:90] + "…") for k, v in result.items() if k in ("ok", "status", "error", "name", "title", "message", "response_text", "summary")}
        say("  TOOL", item.get("name"), item.get("arguments"), "->", json.dumps(keep, ensure_ascii=False))
        return result, extra

    bridge._invoke = logged
    session = {
        "model": MODEL, "store": False, "audio": {"output": {"voice": os.getenv("LIVE_VOICE", "bailin")}},
        "speech_eagerness": "medium", "delegation": bridge.config(),
        "instructions": voice_prompt(),
    }
    opening = []
    if BRIEF:
        opening.append(BRIEF)
    elif FACTS:
        from reachy_companion.memory import memory_brief

        opening.append(memory_brief(memory_home))
    if os.getenv("TRIAL_GREETING"):
        # The app's own first connection of a visit: the wake greeting rides in session.input.
        from reachy_companion.live.handler import _WAKE_GREETING

        opening.append(_WAKE_GREETING)
    if opening:
        session["input"] = [{"type": "message", "role": "developer", "content": [{"type": "input_text", "text": text}]} for text in opening if text]
    await peer.connect(_key(), session)
    texts = {"user": "", "assistant": ""}
    stop = asyncio.Event()

    def flush(role):
        if texts[role].strip():
            say("  CALLER heard as:" if role == "user" else "  REACHY:", texts[role].strip())
        texts[role] = ""

    async def events():
        while not stop.is_set():
            try:
                event = await asyncio.wait_for(peer.events.get(), 0.3)
            except asyncio.TimeoutError:
                continue
            kind = str(event.get("type"))
            if kind == "session.input_transcript.delta":
                guard.input_delta(event["delta"], event["start_ms"], event["end_ms"])
                texts["user"] += event["delta"]
            elif kind == "session.output_transcript.delta":
                flush("user")
                texts["assistant"] += event["delta"]
            elif kind == "session.delegation.created":
                say("  DELEGATED")
            elif kind == "response.event":
                nested = event.get("event") or {}
                item = nested.get("item") or {}
                if nested.get("type") == "response.output_item.done" and item.get("type") == "message":
                    words = "".join(str(part.get("text", "")) for part in item.get("content") or [])
                    say("  BACKEND said:", words[:160])
                elif nested.get("type") in ("response.failed", "response.incomplete", "response.cancelled"):
                    say("  BACKEND", nested.get("type"))
            elif kind == "session.started":
                say("session started")
            elif kind in ("error", "transport.error"):
                say("  EVENT", kind, (event.get("error") or {}).get("code") or event.get("code"))
            try:
                await bridge.handle(event)
            except Exception as exc:
                say("  bridge error", type(exc).__name__, str(exc)[:120])

    pump = asyncio.create_task(events())
    chunk = RATE // 50 * 2
    rng = np.random.default_rng(7)

    def room(n_bytes):
        return rng.normal(0, 45, n_bytes // 2)

    def mixed(pcm):
        voice = np.frombuffer(pcm.ljust(chunk, b"\0"), dtype=np.int16).astype(np.float64)
        return np.clip(voice + room(chunk), -32000, 32000).astype(np.int16).tobytes()

    clock = {"next": time.monotonic()}

    async def tick(data):
        """Send one 20 ms chunk on an absolute clock, so a slow loop cannot stretch the audio."""
        peer.audio(mixed(data))
        clock["next"] += 0.02
        delay = clock["next"] - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        elif delay < -0.5:
            clock["next"] = time.monotonic()
            await asyncio.sleep(0)

    async def quiet(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            await tick(b"")

    async def stream(label, text, pcm, seconds_after):
        if TYPED:
            guard.speech_started()
            event = {"type": "session.input_transcript.delta", "delta": text, "start_ms": typed["ms"], "end_ms": typed["ms"] + 1500}
            typed["ms"] += 20000
            guard.input_delta(event["delta"], event["start_ms"], event["end_ms"])
            await bridge.handle(event)
            await peer.send({"type": "session.thinking.append", "delegation_id": None,
                             "content": f"The caller said: 「{text}」 Respond to it now as you would to speech."})
        else:
            for i in range(0, len(pcm), chunk):
                await tick(pcm[i:i + chunk])
                if i == chunk * 10:
                    guard.speech_started()
        await quiet(1.5)
        guard.finish_input()
        await quiet(seconds_after - 1.5)

    try:
        await quiet(4)
        for label, text, wait, blob in UTTERANCES:
            say(f"SAY {label}: {text}")
            await stream(label, text, gzip.decompress(base64.b64decode(blob)), wait)
            flush("user")
            flush("assistant")
    finally:
        stop.set()
        await pump
        try:
            from reachy_companion.hanova.music_player import PLAYER
            result = PLAYER.stop(deps) if PLAYER.stop.__code__.co_argcount > 1 else PLAYER.stop()
            say("cleanup stop:", (await result if asyncio.iscoroutine(result) else result).get("status"))
        except Exception as exc:
            say("cleanup stop failed", type(exc).__name__)
        peer.close()
        if FACTS:
            from reachy_companion.memory import list_memory_facts

            say("store now:", [fact.text for fact in list_memory_facts(memory_home)])
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


sys.exit(asyncio.run(main()))
