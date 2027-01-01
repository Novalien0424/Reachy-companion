"""Open one Live session with no microphone, camera or speaker, and say whether it started.

Run it on the robot with the app stopped, after an install that touched the
Live transport: ``python -m reachy_companion.live.probe``. It uses the same
`LivePeer` the conversation uses, so it shows what the unit tests cannot: that
the event channel really opens and carries an event as large as a fitted
still (D-069). It costs a few seconds of a session, prints no address, key or
session text, and exits 0 only when both held.
"""

from __future__ import annotations
import os
import sys
import time
import asyncio
from typing import Any
from pathlib import Path

from dotenv import dotenv_values

from reachy_companion.live.transport import MODEL, LivePeer


WAIT_SECONDS = 15.0


def _key() -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if key:
        return key
    instance = Path(os.getenv("REACHY_COMPANION_INSTANCE_PATH", "~/.config/reachy_companion")).expanduser()
    return str(dotenv_values(instance / ".env").get("OPENAI_API_KEY") or "").strip()


async def run(wait: float = WAIT_SECONDS) -> bool:
    """Return True when the session starts and a full-size event is sent on its channel."""
    started = time.monotonic()

    def say(text: str) -> None:
        print(f"[{time.monotonic() - started:5.2f}s] {text}", flush=True)

    key = _key()
    if not key:
        say("no OPENAI_API_KEY in the environment or the instance .env")
        return False
    peer = LivePeer(lambda data: None)
    try:
        await peer.connect(key, {"model": MODEL, "store": False})
        say(f"answer applied, event limit {peer.max_message_bytes} bytes")

        def state(name: str) -> str:
            return str(peer.peer.get_property(name).value_nick)

        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                event: dict[str, Any] = await asyncio.wait_for(peer.events.get(), 0.5)
            except asyncio.TimeoutError:
                continue
            kind = str(event.get("type"))
            if kind == "session.started":
                say("session started")
                # Not a real event type: the server answers it with an error and nothing else happens.
                size = peer.max_message_bytes - 1024
                await peer.send({"type": "probe.size_check", "pad": "x" * size})
                say(f"an event of {size} bytes was sent")
                return True
            if kind == "transport.error":
                say(f"transport error: {event.get('code')}")
                return False
        say(
            f"no session.started in {wait:.0f} s: ice={state('ice-connection-state')} "
            f"peer={state('connection-state')} channel={peer.channel.get_property('ready-state').value_nick}"
        )
        return False
    except Exception as exc:
        say(f"failed: {type(exc).__name__}: {str(exc)[:120]}")
        return False
    finally:
        peer.close()


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run()) else 1)
