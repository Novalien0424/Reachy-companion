"""Bound and isolate the transport-only transcription fallback."""

import asyncio
from unittest.mock import Mock, AsyncMock

import pytest

from reachy_companion.live import handler
from reachy_companion.live import control_recovery as recovery
from reachy_companion.tools.core_tools import ToolDependencies


@pytest.fixture(autouse=True)
def _timed_reply_windows(monkeypatch):
    """Pin the timed reply windows, kept behind LIVE_MODEL_DECIDES_SPEECH=false.

    By default GPT-Live decides when to speak (D-068); `test_live_model_decides.py` covers that.
    """
    monkeypatch.setenv("LIVE_MODEL_DECIDES_SPEECH", "false")



@pytest.mark.parametrize(
    "line,action",
    [
        ("瑞奇，暫停播放。", "pause"),
        ("瑞奇，继续播放。", "resume"),
        ("瑞奇，停止播放。", "stop"),
        ("Richie, stop!", "stop"),
        ("Stop, Richie!", "stop"),
        (" Stop, Richie.", "stop"),
        (" 暫停，瑞奇。", "pause"),
        ("暫停播放，瑞奇。", "pause"),
        ("Please, Reachy, resume.", "resume"),
        ("Don't stop, Richie!", None),
        ("She told Reachy to stop.", None),
        ("Hey Reachy, pause.", "pause"),
        ("Ritchie resume", "resume"),
        ("停一下！", None),
        ("我叫瑞奇停止播放", None),
        ("小明，暫停一下", None),
        ("瑞奇，停車場在哪", None),
        ("Reachy, don't stop", None),
        ("瑞奇別停止播放", None),
        ("Richie, stop sign", None),
        ("瑞奇，播下一段。", "skip"),
        ("瑞奇，請幫我畫一張圖", None),
        ("瑞奇，關燈", None),
    ],
)
def test_transport_only(line, action):
    """Reject bystanders, negation, questions, new work, and unsupported commands."""
    command = recovery.transport_command(line)
    assert (command[0] if command else None) == action


def test_solo_recovery_can_stop_without_a_name():
    """Leave other name-free controls to Live's own delegation."""
    solo = recovery.ConversationMode.ONE_ON_ONE
    assert recovery.transport_command("STOP!", solo) == ("stop", "STOP!")
    assert recovery.transport_command("停一下", solo) == ("stop", "停一下")
    assert recovery.transport_command("stop sign", solo) is None
    assert recovery.transport_command("pause", solo) is None
    assert recovery.transport_command("STOP!") is None


@pytest.mark.asyncio
async def test_bounds_no_partial_tail_and_primary_wins(monkeypatch):
    """An ordinary accepted name or mic mute prevents a second copy of the action."""
    recognize = AsyncMock(return_value="瑞奇，停止播放。")
    monkeypatch.setattr(recovery, "recognize", recognize)
    deliver = AsyncMock()
    detector = recovery.ControlRecovery(deliver)
    detector.feed(bytes(100000))
    assert len(detector._samples) == recovery._PRE
    detector.edge(True, False)
    detector.feed(bytes(32000))
    detector.edge(False, False)
    assert not detector._pending
    detector.edge(True, True)
    detector.feed(bytes(200000))
    detector.edge(False, True)
    assert not detector._pending
    detector.edge(True, True)
    detector.feed(bytes(32000))
    detector.edge(False, True)
    assert detector._pending
    detector.clear()
    await detector.close()
    recognize.assert_not_awaited()
    deliver.assert_not_awaited()
    assert not detector._samples


@pytest.mark.asyncio
async def test_fallback_uses_final_only_and_never_grants_reply(monkeypatch):
    """A named recovery operates on existing playback without granting future permission."""
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "true")
    monkeypatch.setenv("LIVE_CONTROL_RECOVERY", "true")
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "group")
    monkeypatch.setattr(handler.tv_session, "active", lambda: True)
    music = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(handler, "get_tools", lambda: {"music": music})
    live = handler.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    live._ready = True
    live.peer = Mock(video_active=False)
    live.loop = asyncio.get_running_loop()
    monkeypatch.setattr(recovery, "recognize", AsyncMock(return_value="Richie, pause."))
    live.on_local_speech(True)
    live._recovery.feed(bytes(32000))
    live.on_local_speech(False)
    await asyncio.wait_for(asyncio.gather(*live._recovery._pending), 2)
    music.assert_awaited_once_with(live.deps, action="pause")
    assert not live._may_speak() and not live.guard.claim()
    live.set_mic_muted(True)
    await live._recovered_control("resume", "resume")
    assert music.await_count == 1
    await live._recovery.close()


@pytest.mark.asyncio
async def test_second_speaker_is_not_lost_and_old_result_cannot_override_stop(monkeypatch):
    """The previous bystander's slow verification must not hide a new addressed stop."""
    deliver = AsyncMock()
    detector = recovery.ControlRecovery(deliver)
    release = asyncio.Event()

    async def transcribe(pcm):
        if pcm[-1] == 1:
            await release.wait()
            return "Richie, resume."
        return "Richie, stop!"

    monkeypatch.setattr(recovery, "recognize", transcribe)
    for value in (1, 2):
        detector.edge(True, True)
        detector.feed(bytes([value]) * 32000)
        detector.edge(False, True)
    assert len(detector._pending) == 2
    tasks = list(detector._pending)
    await asyncio.wait(tasks, timeout=2, return_when=asyncio.FIRST_COMPLETED)
    release.set()
    await asyncio.gather(*tasks)
    deliver.assert_awaited_once_with("stop", "stop!")
    await detector.close()


@pytest.mark.asyncio
async def test_recovery_cannot_skip_a_changed_playlist(monkeypatch):
    """Ignore even a perfect transcript if playback changed during the check."""
    deliver = AsyncMock()
    detector = recovery.ControlRecovery(deliver)
    token = recovery.nas.CursorToken(generation=1, expected_index=0, next_index=1)
    monkeypatch.setattr(recovery.nas, "peek_next", Mock(side_effect=[({}, token, None), (None, None, "last_clip")]))
    monkeypatch.setattr(recovery, "recognize", AsyncMock(return_value="瑞奇，播下一段。"))
    detector.edge(True, True)
    detector.feed(bytes(32000))
    detector.edge(False, True)
    await asyncio.wait_for(asyncio.gather(*detector._pending), 2)
    deliver.assert_not_awaited()
    await detector.close()
