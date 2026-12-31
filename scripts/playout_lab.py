"""Measure how much speech the speaker path loses when the conversation loop stalls.

    reachy_companion/.venv/bin/python scripts/playout_lab.py [--seconds 20] [--profiles light,busy,spike]

Real pieces: `LivePlayback` (voice effects, resampling, cushion) and GStreamer.
The speaker is a copy of the SDK's playback pipeline
(`reachy_mini.media.audio_gstreamer`): a live appsrc whose first buffer of an
utterance carries a running-time PTS, a queue, an audiomixer with a live
silence source, and a clock-synchronised sink that records what would have
been heard. No robot, device or network is used.

The input is a steady tone in 20 ms packets, as GPT-Live sends speech. A stall
freezes the loop, as a busy CPU does; the packets that came in meanwhile then
arrive together. The `slow` and `crawl` profiles have no stalls: every pass of
the loop takes 30 or 100 ms instead. A hole in the recorded tone is a hole in
a word.

`--playback FILE` measures another version of `live/playback.py`, and
`--legacy-loop` applies the limits the loop had before D-065 (20 packets kept
through a stall, one queue item per speaker push).
"""

from __future__ import annotations
import os
import sys
import json
import time
import random
import asyncio
import argparse
import importlib.util
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock

import gi
import numpy as np


gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402


RATE, CHANNELS = 16000, 2
GAP_RESET_NS = 200_000_000
PACKET_S = 0.02
PASS_S = 0.004
PROFILES: dict[str, tuple[list[float], float]] = {
    # (stall lengths in seconds, one drawn every 0.6 to 1.4 s; seconds per loop pass)
    "light": ([0.03, 0.04, 0.05, 0.06], PASS_S),
    "busy": ([0.04, 0.06, 0.08, 0.10, 0.12, 0.15], PASS_S),
    "spike": ([0.10, 0.15, 0.25, 0.40, 0.60, 1.20], PASS_S),
    "slow": ([], 0.03),
    "crawl": ([], 0.10),
}


class Speaker:
    """The SDK's playback half with a recording sink."""

    def __init__(self) -> None:
        """Build and start the pipeline."""
        caps = f"audio/x-raw,format=F32LE,channels={CHANNELS},rate={RATE},layout=interleaved"
        self.pipe = Gst.parse_launch(
            f"appsrc name=src is-live=true format=time do-timestamp=false caps={caps} ! queue ! mix. "
            f"audiotestsrc is-live=true wave=silence ! {caps} ! queue ! mix. "
            "audiomixer name=mix ! queue ! audioconvert ! audioresample ! "
            f"appsink name=out sync=true emit-signals=true max-buffers=0 "
            f"caps=audio/x-raw,format=F32LE,channels=1,rate={RATE}"
        )
        self.src = self.pipe.get_by_name("src")
        self.heard: list[np.ndarray] = []
        self.first_sound_at = 0.0
        self.pipe.get_by_name("out").connect("new-sample", self._sample)
        self.pts = -1
        self.pipe.set_state(Gst.State.PLAYING)
        self.pipe.get_state(5 * Gst.SECOND)

    def _sample(self, sink: Gst.Element) -> Gst.FlowReturn:
        buf = sink.emit("pull-sample").get_buffer()
        block = np.frombuffer(buf.extract_dup(0, buf.get_size()), np.float32).copy()
        if not self.first_sound_at and np.any(np.abs(block) > 1e-3):
            self.first_sound_at = time.monotonic()
        self.heard.append(block)
        return Gst.FlowReturn.OK

    def push(self, pcm: np.ndarray) -> None:
        """Stamp and push as `AudioBase._push_appsrc_buffer` does."""
        mono = pcm.astype(np.float32) / 32768.0
        data = np.column_stack((mono, mono))
        running = self.src.get_current_running_time()
        duration = (data.shape[0] * Gst.SECOND) // RATE
        buf = Gst.Buffer.new_wrapped(data.tobytes())
        if self.pts < 0 or running > self.pts + GAP_RESET_NS:
            buf.set_flags(Gst.BufferFlags.DISCONT)
            buf.pts = buf.dts = running
            self.pts = running + duration
        else:
            self.pts += duration
        self.src.emit("push-buffer", buf)

    def close(self) -> np.ndarray:
        """Let the tail play out and return everything recorded."""
        time.sleep(0.8)
        self.pipe.set_state(Gst.State.NULL)
        return np.concatenate(self.heard) if self.heard else np.zeros(0, np.float32)


def load_playback(path: str | None):
    """Return the LivePlayback class to measure, with the music hooks stubbed."""
    from reachy_companion.hanova import music_hooks

    for name in ("on_response_created", "on_response_audio", "on_assistant_turn_ended", "on_user_speech_candidate"):
        setattr(music_hooks, name, Mock())
    if path is None:
        from reachy_companion.live.playback import LivePlayback

        return LivePlayback
    spec = importlib.util.spec_from_file_location("playback_under_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.LivePlayback


def stall_plan(seconds: float, profile: str, seed: int) -> list[tuple[float, float]]:
    """Return `(when, how long)` for each stall of one run."""
    rng, at = random.Random(seed), 0.5
    plan: list[tuple[float, float]] = []
    lengths = PROFILES[profile][0]
    while lengths and at < seconds - 1.5:
        plan.append((at, rng.choice(lengths)))
        at += rng.uniform(0.6, 1.4)
    return plan


def measure(playback_cls, seconds: float, profile: str, seed: int, legacy_loop: bool) -> dict:
    """Play `seconds` of tone through the real playback code under one stall plan."""
    deps = SimpleNamespace(
        movement_manager=Mock(),
        reachy_mini=SimpleNamespace(media=SimpleNamespace(audio=SimpleNamespace(clear_player=Mock()))),
    )
    queue: asyncio.Queue = asyncio.Queue()
    playback = playback_cls(deps, queue)
    speaker = Speaker()
    clears = deps.reachy_mini.media.audio.clear_player
    keep = 20 if legacy_loop else 75  # transport: packets kept while the loop is away
    count = int(seconds / PACKET_S)
    tone = (7000 * np.sin(2 * np.pi * 440 * np.arange(count * 480) / 24000)).astype("<i2")
    plan = stall_plan(seconds, profile, seed)
    pass_s = PROFILES[profile][1]
    time.sleep(0.5)

    def drain() -> None:
        if legacy_loop:
            # The speaker loop took one queue item per pass of the event loop.
            if not queue.empty():
                speaker.push(queue.get_nowait()[1])
        elif not queue.empty():
            parts = []
            while not queue.empty():
                parts.append(queue.get_nowait()[1])
            speaker.push(np.concatenate(parts))

    start = time.monotonic()
    sent = dropped = step = 0
    while sent < count:
        now = time.monotonic()
        if step < len(plan) and now - start >= plan[step][0]:
            time.sleep(plan[step][1])
            step += 1
            continue
        if now < start + sent * PACKET_S:
            playback.tick()
            drain()
            time.sleep(pass_s)
            continue
        due = min(count, int((time.monotonic() - start) / PACKET_S) + 1) - sent
        for index in range(due):
            if index < keep:
                playback.feed(tone[sent * 480 : (sent + 1) * 480].tobytes())
            else:
                dropped += 1
            sent += 1
        playback.tick()
        drain()
        if pass_s > PASS_S:
            time.sleep(pass_s)
    end = time.monotonic() + 0.5
    while time.monotonic() < end:
        playback.tick()
        drain()
        time.sleep(PASS_S)
    heard = speaker.close()

    loud = np.abs(heard) > 1e-3
    edges = np.flatnonzero(loud)
    if not edges.size:
        return {"profile": profile, "error": "nothing was heard"}
    body = loud[edges[0] : edges[-1] + 1]
    # Silence longer than 5 ms inside the tone. A zero crossing is far shorter.
    quiet = np.diff(np.concatenate(([0], (~body).astype(np.int8), [0])))
    runs = (np.flatnonzero(quiet == -1) - np.flatnonzero(quiet == 1)) / RATE * 1000
    holes = runs[runs >= 5.0]
    sounding_ms = (body.size / RATE * 1000) - float(holes.sum())
    return {
        "profile": profile,
        "stalls": len(plan),
        "longest_stall_ms": round(max((length for _, length in plan), default=pass_s) * 1000),
        "holes": int(holes.size),
        "hole_ms": round(float(holes.sum())),
        "longest_hole_ms": round(float(holes.max())) if holes.size else 0,
        "speech_lost_ms": max(0, round(seconds * 1000 - sounding_ms)),
        "cut_and_restarted": clears.call_count,
        "packets_dropped": dropped,
        "first_sound_ms": round((speaker.first_sound_at - start) * 1000),
    }


def main() -> None:
    """Run the chosen profiles and print one JSON line each."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seconds", type=float, default=20.0)
    parser.add_argument("--profiles", default="light,busy,spike")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--playback", help="another version of live/playback.py to measure")
    parser.add_argument("--legacy-loop", action="store_true", help="loop limits from before D-065")
    args = parser.parse_args()
    os.environ.setdefault("VOICEFX_ENABLED", "true")
    os.environ.setdefault("VOICEFX_PITCH_SEMITONES", "5")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reachy_companion" / "src"))
    Gst.init(None)
    playback_cls = load_playback(args.playback)
    for profile in args.profiles.split(","):
        print(json.dumps(measure(playback_cls, args.seconds, profile, args.seed, args.legacy_loop)), flush=True)


if __name__ == "__main__":
    main()
