"""Offline Live farewell tests through the real delegation and sleep boundaries."""

import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import numpy as np
import pytest

from reachy_companion import app_lifecycle
from reachy_companion.live import handler as live
from reachy_companion.live import delegation
from reachy_companion.hanova import audio_drain, music_hooks
from reachy_companion.tools.core_tools import ToolDependencies
from reachy_companion.tools.go_to_sleep import GoToSleep


@pytest.fixture
def visit(monkeypatch):
    """Connect the real handler and tool bridge to an in-memory data channel."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "one_on_one")
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "true")
    monkeypatch.setenv("LIVE_CONTROL_RECOVERY", "false")
    monkeypatch.setenv("VOICEFX_ENABLED", "false")
    monkeypatch.setattr(delegation, "get_tools", lambda: {"go_to_sleep": GoToSleep()})
    audio_drain.reset()
    clock = SimpleNamespace(now=100.0, monotonic=lambda: clock.now)
    monkeypatch.setattr(live, "time", clock)
    monkeypatch.setattr(audio_drain, "time", clock)
    generation = 0

    def begin_response():
        nonlocal generation
        generation = audio_drain.begin_response()

    monkeypatch.setattr(music_hooks, "on_user_speech_candidate", Mock())
    monkeypatch.setattr(music_hooks, "on_turn_without_response", Mock())
    monkeypatch.setattr(music_hooks, "on_response_created", begin_response)
    monkeypatch.setattr(music_hooks, "on_response_audio", lambda n, rate: audio_drain.note_enqueued(generation, n, rate))
    monkeypatch.setattr(music_hooks, "on_assistant_turn_ended", lambda _deps: audio_drain.close_response(generation))
    audio = SimpleNamespace(clear_player=Mock())
    robot = SimpleNamespace(media=SimpleNamespace(audio=audio))
    deps = ToolDependencies(robot, Mock(), camera_enabled=False, go_to_sleep=Mock())
    handler = live.LiveHandler(deps)
    handler.player._clock = clock.monotonic
    events = []

    async def send(event):
        events.append(event)

    handler.peer = SimpleNamespace(send=send, set_video=Mock(), video_active=False)
    handler._ready = True
    stream = SimpleNamespace(handler=handler, _mic_muted=False)

    def begin_sleep():
        deps.sleep_requested = True
        app_lifecycle.begin_sleep_quiesce(stream, logging.getLogger(__name__))

    deps.begin_sleep = begin_sleep
    handler.tools = delegation.LiveDelegation(
        deps,
        handler._send,
        handler._actions_available,
        lambda: handler.mode,
        handler._sharing,
        claim=handler.guard.claim,
        request=lambda: handler.guard.request,
        permit_reply=handler._permit_reply,
    )
    handler.tools.config()
    yield SimpleNamespace(handler=handler, stream=stream, events=events, clock=clock, audio=audio)
    audio_drain.reset()


def _sleep_events():
    yield {"type": "session.input_transcript.delta", "delta": "瑞奇，進入睡眠模式", "start_ms": 0, "end_ms": 1000}
    yield {"type": "session.delegation.created", "delegation": {"target": "responses", "id": "d", "response_id": "r"}}
    for event in (
        {"type": "response.created", "response": {"id": "r"}},
        {
            "type": "response.output_item.done",
            "item": {"type": "function_call", "name": "go_to_sleep", "call_id": "sleep", "arguments": "{}"},
        },
        {"type": "response.completed", "response": {"id": "r"}},
    ):
        yield {"type": "response.event", "delegation_id": "d", "event": event}


async def _accept_sleep(visit, *, early_audio=False):
    h = visit.handler
    h.loop = asyncio.get_running_loop()
    for event in _sleep_events():
        if early_audio and event.get("event", {}).get("type") == "response.completed":
            visit.clock.now += 0.25
            h._audio(_voice())
            visit.clock.now += 0.5
        await h._event(event)
    await asyncio.gather(*h.tools._tasks)


@pytest.mark.asyncio
async def test_accepted_sleep_preserves_farewell_permission_after_quiesce(visit):
    """The real tool continuation survives its own same-loop quiescence."""
    await _accept_sleep(visit)
    h = visit.handler
    assert visit.stream._mic_muted
    assert h.deps.sleep_requested
    assert h.tools.farewell_requested
    assert visit.events[-1]["type"] == "response.create"
    await asyncio.sleep(0)
    assert h._may_speak()


def _voice():
    samples = (6000 * np.sin(2 * np.pi * 440 * np.arange(4800) / 24000)).astype("<i2")
    return samples.tobytes()


def _play_queue(h):
    h.player.tick()
    while not h.output_queue.empty():
        rate, pcm = h.output_queue.get_nowait()
        audio_drain.note_chunk(pcm.size, rate)
    audio_drain.note_queue_empty()
    h.player.tick()


@pytest.mark.asyncio
async def test_sleep_discards_old_pcm_then_plays_and_drains_its_goodbye(visit):
    """Retire old speech and await fresh farewell PCM through the sink."""
    h = visit.handler
    h.player.feed(_voice())
    assert not h.output_queue.empty()
    stale_voiced = h.player.last_voiced
    visit.clock.now += 2

    await _accept_sleep(visit)
    assert h.output_queue.empty()
    assert not h.player.speaking
    visit.audio.clear_player.assert_called_once()

    await h._event(
        {"type": "session.input_transcript.delta", "delta": "瑞奇，停止", "start_ms": 3000, "end_ms": 4000}
    )
    assert not h._can_act()
    assert h._may_speak()

    h._audio(_voice())
    assert h.player.last_voiced > stale_voiced
    assert not h.output_queue.empty()
    assert h.player.speaking
    await asyncio.to_thread(app_lifecycle.begin_sleep_quiesce, visit.stream, logging.getLogger(__name__))
    await asyncio.sleep(0)
    assert h.player.speaking and not h.output_queue.empty()
    visit.audio.clear_player.assert_called_once()

    parked = asyncio.create_task(h._finish_visit())
    await asyncio.sleep(0)
    h.deps.go_to_sleep.assert_not_called()
    visit.clock.now += 0.25
    _play_queue(h)
    assert audio_drain.is_audible()
    h.deps.go_to_sleep.assert_not_called()

    visit.clock.now += 1.0
    h.player.tick()
    visit.clock.now += 0.61
    assert not h.player.speaking and not audio_drain.is_audible()
    await asyncio.wait_for(parked, 1)
    h.deps.go_to_sleep.assert_called_once_with()
    assert h._stop.is_set()
    assert not h._may_speak()


@pytest.mark.asyncio
async def test_goodbye_already_in_progress_survives_tool_result(visit):
    """Live can begin the goodbye before the delegated response completes."""
    h = visit.handler
    await _accept_sleep(visit, early_audio=True)
    visit.audio.clear_player.assert_not_called()
    assert h.player.speaking and not h.output_queue.empty()
    assert h._may_speak()
    _play_queue(h)
    visit.clock.now += 1.5
    h.player.tick()
    assert await asyncio.wait_for(h.wait_for_reply_finished(), 1)


@pytest.mark.asyncio
async def test_silent_farewell_wait_deadline_still_parks(visit, caplog):
    """A missing farewell cannot prevent the accepted physical sleep."""
    h = visit.handler
    caplog.set_level("INFO")
    h.player.feed(_voice())
    visit.clock.now += 2
    await _accept_sleep(visit)
    parked = asyncio.create_task(h._finish_visit())
    await asyncio.sleep(0)
    visit.clock.now += 1
    await asyncio.sleep(0.06)
    h.deps.go_to_sleep.assert_not_called()
    assert live._SLEEP_FIRST_AUDIO_S < live._SLEEP_FAREWELL_WAIT_S
    visit.clock.now += live._SLEEP_FIRST_AUDIO_S - 1
    await asyncio.wait_for(parked, 1)
    h.deps.go_to_sleep.assert_called_once_with()
    assert "Live farewell voiced=False drained=False" in caplog.text
    assert "進入睡眠模式" not in caplog.text
    assert h._stop.is_set()


@pytest.mark.asyncio
async def test_cross_thread_sleep_quiesces_once_and_blocks_input(visit):
    """Lifecycle-driven quiescence is thread-safe and idempotent."""
    h = visit.handler
    h.loop = asyncio.get_running_loop()
    h._permit_reply()
    h._audio(_voice())
    assert h.player.speaking

    await asyncio.to_thread(h.deps.begin_sleep)
    await asyncio.sleep(0)
    assert visit.stream._mic_muted and h.deps.sleep_requested
    assert not h._may_speak()
    assert not h.player.speaking and h.output_queue.empty()
    visit.audio.clear_player.assert_called_once()
    await h.receive((16000, np.ones(320, dtype=np.int16)))
    assert h._sent_audio == 0
    await asyncio.to_thread(h.deps.begin_sleep)
    await asyncio.sleep(0)
    visit.audio.clear_player.assert_called_once()


@pytest.mark.asyncio
async def test_operator_mute_blocks_new_farewell_pcm(visit):
    """Explicit operator mute remains effective during an accepted sleep."""
    h = visit.handler
    await _accept_sleep(visit)
    h.set_mic_muted(True)
    h._audio(_voice())
    assert h.output_queue.empty() and not h.player.speaking
    assert not h._can_act()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["session.closed", "transport.error"])
async def test_peer_loss_after_sleep_result_still_parks(visit, monkeypatch, kind):
    """Early connection closure cannot strand an already accepted sleep."""
    h = visit.handler
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test")
    monkeypatch.setattr(music_hooks, "on_session_started", AsyncMock(return_value=1))
    monkeypatch.setattr(music_hooks, "on_session_shutdown", AsyncMock())
    peer = Mock(events=asyncio.Queue(), frames=0, packets=0, video_active=False)
    peer.connect = AsyncMock()

    async def send(event):
        if event["type"] == "response.create":
            peer.events.put_nowait({"type": kind, "code": "test"})

    peer.send = send
    monkeypatch.setattr(live, "LivePeer", lambda on_audio: peer)

    async def settings():
        h.tools.config()
        return {}

    monkeypatch.setattr(h, "_settings", settings)
    peer.events.put_nowait({"type": "session.started"})
    for event in _sleep_events():
        peer.events.put_nowait(event)
    if kind == "transport.error":
        with pytest.raises(RuntimeError, match="Live media connection failed"):
            await asyncio.wait_for(h.start_up(), 4)
    else:
        await asyncio.wait_for(h.start_up(), 4)
    assert h._sleep_task is not None
    await asyncio.wait_for(h._sleep_task, 1)
    h.deps.go_to_sleep.assert_called_once_with()
