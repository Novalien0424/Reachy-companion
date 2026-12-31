"""GPT-Live decides when to speak. Code keeps only what the model cannot know or undo (D-068)."""

import logging
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import numpy as np
import pytest

import reachy_companion.live.handler as live
from reachy_companion.tools.core_tools import ToolDependencies
from reachy_companion.conversation_mode import ConversationMode


VOICE = (np.sin(np.arange(480) / 5) * 8000).astype("<i2").tobytes()
QUIET = bytes(960)


@pytest.fixture
def room(monkeypatch):
    """Build a connected handler in a quiet room, with the speaker as a mock."""
    monkeypatch.delenv("LIVE_MODEL_DECIDES_SPEECH", raising=False)
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "solo")
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "true")
    monkeypatch.setenv("LIVE_CONTROL_RECOVERY", "false")
    monkeypatch.setattr(live.music_hooks, "on_user_speech_candidate", Mock())
    monkeypatch.setattr(live.music_hooks, "on_turn_without_response", Mock())
    monkeypatch.setattr(live.tv_session, "active", lambda: False)
    monkeypatch.setattr(live.PLAYER, "current", lambda: None)
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(live, "time", SimpleNamespace(monotonic=lambda: clock.now))
    h = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    h.guard = live.LiveActionGuard(h.mode, clock=lambda: clock.now)
    h.peer = Mock(video_active=False, send=AsyncMock())
    h.tools = Mock(busy=False, handle=AsyncMock(), config=lambda: {"responses": {"tools": []}})
    h.player = Mock(speaking=False)
    h._ready = True
    h._mark_activity = Mock()
    return h, clock


def _stream(h, clock, packet: bytes, count: int) -> int:
    before = h.player.feed.call_count
    for _ in range(count):
        clock.now += 0.02
        h._audio(packet)
    return h.player.feed.call_count - before


def test_speech_nobody_prompted_is_heard(room) -> None:
    """Robot, 2026-12-31: Reachy spoke 28 s after the last voice and the window had closed on it."""
    h, clock = room
    clock.now += 28

    assert _stream(h, clock, VOICE, 25) == 25


@pytest.mark.parametrize("mode", [ConversationMode.ONE_ON_ONE, ConversationMode.GROUP])
def test_no_caption_and_no_name_is_needed_for_the_speaker(room, mode) -> None:
    """The mode policy tells Live whom to answer. The speaker does not second-guess it."""
    h, clock = room
    h.mode = mode
    h.guard.set_mode(mode)

    assert _stream(h, clock, VOICE, 10) == 10


@pytest.mark.parametrize("busy", ["tv", "music", "job", "muted"])
def test_playback_work_and_a_muted_microphone_do_not_silence_reachy(room, monkeypatch, busy) -> None:
    """Live hears the room and knows what is playing; it chooses whether to talk over it."""
    h, clock = room
    if busy == "tv":
        monkeypatch.setattr(live.tv_session, "active", lambda: True)
    elif busy == "music":
        monkeypatch.setattr(live.PLAYER, "current", lambda: object())
    elif busy == "job":
        h.tools.busy = True
    else:
        h.set_mic_muted(True)

    assert _stream(h, clock, VOICE, 10) == 10


def test_an_answer_is_not_held_back_while_the_caller_still_speaks(room) -> None:
    """Live is full duplex and times its own turn; nothing waits for a local pause."""
    h, clock = room
    h.on_local_speech(True)

    _stream(h, clock, VOICE, 3)

    assert all(call.kwargs == {} for call in h.player.feed.call_args_list)


def test_speech_keeps_the_visit_awake(room) -> None:
    """The idle timer counts Reachy's own speech, prompted or not."""
    h, clock = room
    h.player.feed.side_effect = lambda _: setattr(h.player, "speaking", True)

    _stream(h, clock, VOICE, 2)

    h._mark_activity.assert_called_once_with("assistant_audio_delta")


def test_speech_gives_no_permission_to_act(room) -> None:
    """Being free to talk is not being free to use tools."""
    h, clock = room
    h.mode = ConversationMode.GROUP
    h.guard.set_mode(ConversationMode.GROUP)

    _stream(h, clock, VOICE, 10)

    assert not h._can_act() and not h.guard.claim()


def test_record_mode_stays_quiet(room, caplog) -> None:
    """Record is silence by definition. Only a named request opens the speaker there."""
    h, clock = room
    h.mode = ConversationMode.RECORD

    with caplog.at_level(logging.INFO):
        assert _stream(h, clock, VOICE, 10) == 0
    assert caplog.text.count("Live speech withheld reason=record") == 1

    h._permit_reply()
    assert _stream(h, clock, VOICE, 10) == 10


def test_after_the_sleep_request_only_the_goodbye_is_heard(room) -> None:
    """Sleep is the owner's word; the model cannot talk past it."""
    h, clock = room
    h.deps.sleep_requested = True

    assert _stream(h, clock, VOICE, 10) == 0


@pytest.mark.asyncio
async def test_a_stop_still_holds_the_rest_of_the_answer(room, caplog) -> None:
    """The one thing a person can take back from the model is the answer in progress."""
    h, clock = room
    _stream(h, clock, VOICE, 20)

    h._apply_stop("停")
    with caplog.at_level(logging.INFO):
        assert _stream(h, clock, VOICE, 50) == 0
    assert "Live speech withheld reason=stopped" in caplog.text

    _stream(h, clock, QUIET, 40)
    assert _stream(h, clock, VOICE, 10) == 10


def test_the_switch_brings_the_timed_windows_back(room, monkeypatch) -> None:
    """LIVE_MODEL_DECIDES_SPEECH=false is the way back without a reinstall."""
    monkeypatch.setenv("LIVE_MODEL_DECIDES_SPEECH", "false")
    h, clock = room
    gated = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    gated.peer, gated.player, gated._ready = h.peer, Mock(speaking=False), True

    assert _stream(gated, clock, VOICE, 10) == 0
    gated._permit_reply()
    assert _stream(gated, clock, VOICE, 10) == 10
