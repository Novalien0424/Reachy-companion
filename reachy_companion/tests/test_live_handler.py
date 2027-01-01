"""Check Live media boundaries without connecting to any devices or services."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import numpy as np
import pytest

from reachy_companion.live import handler as live
from reachy_companion.memory import add_memory_fact
from reachy_companion.tools.core_tools import ToolDependencies


@pytest.fixture(autouse=True)
def _timed_reply_windows(monkeypatch):
    """Pin the timed reply windows, kept behind LIVE_MODEL_DECIDES_SPEECH=false.

    By default GPT-Live decides when to speak (D-068); `test_live_model_decides.py` covers that.
    """
    monkeypatch.setenv("LIVE_MODEL_DECIDES_SPEECH", "false")



def test_camera_letterbox_and_wireless_fast_path():
    """Keep BGR order, aspect ratio, and exactly one packed frame."""
    for w, h in [(1280, 720), (640, 360), (400, 300)]:
        frame = np.full((h, w, 3), [20, 60, 120], dtype=np.uint8)
        data = live.camera_frame(SimpleNamespace(get_frame=lambda: frame))
        result = np.frombuffer(data, np.uint8).reshape(360, 640, 3)
        assert list(result[180, 320]) == [20, 60, 120]
        assert not result[:, :80].any() if h == 300 else result.all()


def test_sdk_clock_workaround_only_restarts_stalled_local_reader():
    """Keep a healthy SDK reader running."""
    camera = type("GStreamerCamera", (), {})()
    camera.open, camera.close = Mock(), Mock()
    sink = camera._appsink_video = Mock()
    sink.get_property.return_value.get_value.return_value = 9
    media = SimpleNamespace(camera=camera)
    live.prepare_camera(media)
    camera.close.assert_not_called()
    sink.get_property.return_value.get_value.return_value = 0
    live.prepare_camera(media)
    camera.close.assert_called_once()
    sink.set_property.assert_called_once_with("sync", False)
    camera.open.assert_called_once()


@pytest.mark.asyncio
async def test_session_lifecycle_and_camera_lease(monkeypatch):
    """An idle camera sends nothing, mode switches and close revoke access."""
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test")
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "group")
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "false")
    monkeypatch.setattr(live.music_hooks, "on_session_started", AsyncMock(return_value=1))
    monkeypatch.setattr(live.music_hooks, "on_session_shutdown", AsyncMock())
    monkeypatch.setattr(live.LiveDelegation, "config", lambda self: {"responses": {"tools": []}})
    monkeypatch.setattr(live, "build_instructions", lambda *args: "目前模式：test## Delegation policy")
    frame = np.ones((360, 640, 3), dtype=np.uint8)
    media = SimpleNamespace(get_frame=Mock(return_value=frame))
    deps = ToolDependencies(SimpleNamespace(media=media), Mock(), camera_enabled=True)
    handler = live.LiveHandler(deps)
    peer = Mock(events=asyncio.Queue(), frames=0, packets=0, video_active=False)
    peer.set_video.side_effect = lambda enabled: setattr(peer, "video_active", enabled)
    peer.connect = AsyncMock()
    peer.send = AsyncMock()
    monkeypatch.setattr(live, "LivePeer", lambda on_audio: peer)
    peer.events.put_nowait({"type": "session.started"})
    task = asyncio.create_task(handler.start_up())
    try:
        async with asyncio.timeout(2):
            while not handler.live_status()["connected"]:
                await asyncio.sleep(0.01)
        assert peer.connect.call_args.args[1]["store"] is False
        assert not handler._can_act()
        with pytest.raises(ValueError):
            await handler.set_video_sharing(True)
        await handler.set_conversation_mode("solo")
        update = next(c.args[0] for c in peer.send.await_args_list if c.args[0]["type"] == "session.update")
        assert update["session"]["delegation"] == {"type": "responses", "responses": {"tools": []}}
        media.get_frame.assert_not_called()
        await handler.set_video_sharing(True)
        async with asyncio.timeout(2):
            while not peer.video.called:
                await asyncio.sleep(0.01)
        await handler.set_conversation_mode("group")
        assert not peer.video_active and not handler.live_status()["sharing"]
        await handler.set_conversation_mode("solo")
        assert not handler.live_status()["sharing"]
        await handler.set_video_sharing(True)
        await handler.receive((16000, np.ones(320, dtype=np.int16)))
        assert handler._sent_audio == 1
    finally:
        peer.events.put_nowait({"type": "session.closed", "usage": {"seconds": 4}})
        await asyncio.wait_for(task, 3)
    assert handler._last_usage == 4 and handler.peer is None
    assert not handler.live_status()["sharing"]
    peer.close.assert_called_once()


@pytest.mark.asyncio
async def test_youtube_miss_cannot_be_released_by_late_or_unrelated_input(monkeypatch):
    """Require a new caller turn and explicit agreement before switching sources."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "one_on_one")
    deps = ToolDependencies(None, Mock(), camera_enabled=False)
    handler = live.LiveHandler(deps)

    async def line(text, start):
        await handler._event(
            {"type": "session.input_transcript.delta", "delta": text, "start_ms": start, "end_ms": start + 200}
        )
        handler._claim_action()

    await line("瑞奇，查家裡的影片庫", 0)
    deps.youtube_needs_consent = True
    await line("YouTube", 150)
    assert deps.youtube_needs_consent
    await line("瑞奇，我還沒想好", 3000)
    assert deps.youtube_needs_consent
    await line("好啊", 6000)
    assert not deps.youtube_needs_consent


@pytest.mark.asyncio
async def test_tv_refresh_observes_natural_end(monkeypatch):
    """A naturally finished film eventually restores normal conversation."""
    deps = ToolDependencies(None, Mock(), camera_enabled=False)
    handler = live.LiveHandler(deps)
    tv = live.tv_session
    tv.reset_for_tests()
    tv.mark_started("youtube")
    monkeypatch.setattr(tv, "STALE_AFTER_S", 0.01)
    monkeypatch.setattr(tv.settings, "cast_entity", lambda: "media_player.test")
    monkeypatch.setattr(
        tv.ha_client, "ha_get_state", AsyncMock(return_value={"ok": True, "result": {"state": "idle"}})
    )
    job = asyncio.create_task(handler._watch_tv())
    try:
        async with asyncio.timeout(1):
            while tv.active():
                await asyncio.sleep(0.01)
    finally:
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        tv.reset_for_tests()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,tv", [("one_on_one", False), ("group", False), ("record", False), ("group", True)])
async def test_live_owns_speech_and_overlap_independently_of_tools(monkeypatch, mode, tv):
    """Live decides in Solo. Speech by itself never dispatches a tool."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", mode)
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "true")
    monkeypatch.setattr(live.music_hooks, "on_user_speech_candidate", Mock())
    handler = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    handler.peer = Mock(video_active=False)
    handler._ready = True
    handler.guard.set_tv(tv)
    handler.player = Mock(speaking=False)
    handler._emit_transcript = Mock()
    handler._mark_activity = Mock()
    packet = bytes([1, 0]) * 480
    handler._audio(packet)
    await handler._event({"type": "session.output_transcript.delta", "delta": "嗯"})
    handler._emit_transcript.assert_not_called()
    handler.player.feed.assert_not_called()

    async def utter(text, start):
        handler.on_local_speech(True)
        await handler._event(
            {"type": "session.input_transcript.delta", "delta": text, "start_ms": start, "end_ms": start + 800}
        )
        handler.on_local_speech(False)

    await utter("我們去吃什麼", 0)
    handler._audio(packet)
    assert handler._can_act() is (mode == "one_on_one")
    if mode == "one_on_one" and not tv:
        handler.player.feed.assert_called_once()
        handler.player.feed.reset_mock()
    else:
        handler.player.feed.assert_not_called()
    live.music_hooks.on_user_speech_candidate.assert_not_called()
    await utter("瑞奇，總結一下", 3000)
    assert handler._can_act()
    handler.player.speaking = True
    handler._audio(packet)
    await utter("請他先停一下", 6000)
    assert handler._can_act() is (mode == "one_on_one")
    handler._audio(packet)
    assert handler.player.feed.call_count == 2
    handler.player.reset.assert_not_called()
    handler.player.speaking = False
    handler._audio(packet)
    assert handler.player.feed.call_count == (3 if mode == "one_on_one" and not tv else 2)
    await utter("Richie, stop!", 9000)
    handler.player.reset.assert_called_once()
    handler._interrupt()
    assert handler.player.reset.call_count == 2
    await handler.set_conversation_mode("solo" if mode != "one_on_one" else "group")
    assert not handler._can_act()


@pytest.mark.asyncio
async def test_voice_revocation_still_cuts_video_without_cutting_audio(monkeypatch):
    """Revocation takes effect even with side effects disabled and no name cue."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "one_on_one")
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "false")
    handler = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    handler.player = Mock(speaking=True)
    handler.set_video_sharing = AsyncMock()
    await handler._event(
        {"type": "session.input_transcript.delta", "delta": "停止分享畫面", "start_ms": 0, "end_ms": 500}
    )
    handler.set_video_sharing.assert_awaited_once_with(False)
    handler.player.reset.assert_not_called()
    assert not handler._can_act()


@pytest.mark.asyncio
async def test_named_stop_controls_receiver_once_without_model_call(monkeypatch):
    """A stop can reach the receiver during a blocked render without a model tool call."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "group")
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "true")
    music = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(live, "get_tools", lambda: {"music": music})
    handler = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    handler._ready = True
    handler.peer = Mock(video_active=False)
    handler.player = Mock(speaking=True)
    handler.tools = Mock(handle=AsyncMock())
    handler.guard.input_delta("你先停一下", 0, 1000)
    handler._check_stop()
    handler.player.reset.assert_not_called()
    handler.tools.cancel.assert_not_called()
    handler.guard.input_delta("瑞奇，停止播放！", 3000, 4000)
    handler._check_stop()
    handler._check_stop()
    await handler._stop_playback
    music.assert_awaited_once_with(handler.deps, action="stop")
    handler.player.reset.assert_called_once()
    handler.tools.cancel.assert_called_once()
    assert not handler.guard.claim()


@pytest.mark.asyncio
async def test_continuous_visit_reconnect_stop_and_mute(monkeypatch):
    """Stream across every mode and beyond the lease. Never override an explicit stop."""
    monkeypatch.setenv("LIVE_CONTINUOUS_VIDEO", "true")
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "group")
    media = SimpleNamespace(get_frame=Mock(return_value=np.ones((360, 640, 3), dtype=np.uint8)))
    handler = live.LiveHandler(ToolDependencies(SimpleNamespace(media=media), Mock(), camera_enabled=True))
    handler._mark_activity = Mock()
    handler.tools = Mock(config=lambda: {"responses": {"tools": []}}, handle=AsyncMock())

    def connect_peer():
        peer = Mock(frames=0, packets=0, video_active=False, send=AsyncMock())
        peer.set_video.side_effect = lambda enabled: setattr(peer, "video_active", enabled)
        handler.peer = peer
        handler._ready = True
        return peer

    peer = connect_peer()
    now = live.time.monotonic()
    try:
        await handler._sync_video(now)
        async with asyncio.timeout(2):
            while not peer.video.called:
                await asyncio.sleep(0.01)
        assert handler.live_status()["sharing"] and handler.live_status()["remaining_s"] is None
        for mode in ("solo", "record", "group"):
            await handler.set_conversation_mode(mode)
            await handler._sync_video(now + 900)
            assert handler.live_status()["sharing"] and not handler.guard.claim()
        peer.set_video.assert_called_once_with(True)
        handler._mark_activity.assert_not_called()
        handler.set_mic_muted(True)
        await handler._sync_video(now)
        assert not handler.live_status()["sharing"] and not peer.video_active
        handler.set_mic_muted(False)
        await handler._sync_video(now + 4)
        assert peer.video_active
        handler._cut_video()
        peer = connect_peer()
        await handler._sync_video(now + 5)
        assert peer.video_active
        await handler._event(
            {"type": "session.input_transcript.delta", "delta": "停止分享畫面", "start_ms": 0, "end_ms": 500}
        )
        assert handler.live_status()["paused"] and not peer.video_active
        peer = connect_peer()
        await handler._sync_video(now + 30)
        assert not peer.video_active
        await handler.set_video_sharing(True)
        assert peer.video_active and not handler.live_status()["paused"]
        handler.deps.sleep_requested = True
        await handler._sync_video(now + 40)
        assert not peer.video_active
    finally:
        handler._cut_video()
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_continuous_camera_disabled(monkeypatch):
    """A disabled camera must remain off even with the installation preference."""
    monkeypatch.setenv("LIVE_CONTINUOUS_VIDEO", "true")
    handler = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    handler.peer = Mock(video_active=False)
    handler._ready = True
    await handler._sync_video(live.time.monotonic())
    handler.peer.set_video.assert_not_called()
    assert not handler.live_status()["available"]


@pytest.mark.asyncio
async def test_wake_greeting_is_speech_only_once_per_visit(monkeypatch, tmp_path):
    """The initial developer input neither grants a tool nor opens the next turn."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "group")
    monkeypatch.setenv("LIVE_WAKE_GREETING", "true")
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "true")
    deps = ToolDependencies(None, Mock(), instance_path=tmp_path)
    handler = live.LiveHandler(deps, tmp_path)
    handler.tools = Mock(config=lambda: {}, handle=AsyncMock())
    handler.peer = Mock()
    handler.player = Mock(speaking=False)
    settings = await handler._settings()
    assert len(settings["input"]) == 1
    assert settings["input"][0]["role"] == "developer"
    assert "台灣國語" in settings["input"][0]["content"][0]["text"]
    assert not handler._may_speak()
    await handler._event({"type": "session.started"})
    assert handler._may_speak() and not handler._can_act() and not handler.guard.claim()
    handler.player.feed.side_effect = lambda data: setattr(handler.player, "speaking", True)
    handler._audio(bytes(960))
    handler.player.feed.assert_called_once()
    handler.player.speaking = False
    assert not handler._may_speak()
    assert "input" not in await handler._settings()
    rebuilt = live.LiveHandler(deps, tmp_path)
    rebuilt.tools = handler.tools
    assert "input" not in await rebuilt._settings()
    await handler._event(
        {"type": "session.input_transcript.delta", "delta": "幫我開燈", "start_ms": 20, "end_ms": 800}
    )
    assert not handler._may_speak() and not handler.guard.claim()


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["record", "mute", "disabled", "interrupted", "room", "late mute"])
async def test_wake_greeting_respects_mode_and_operator(monkeypatch, tmp_path, reason):
    """Never queue greetings in a silent visit or keep a stale startup permit."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "record" if reason == "record" else "group")
    monkeypatch.setenv("LIVE_WAKE_GREETING", "false" if reason == "disabled" else "true")
    handler = live.LiveHandler(ToolDependencies(None, Mock()), tmp_path)
    handler.tools = Mock(config=lambda: {}, handle=AsyncMock())
    handler.set_mic_muted(reason == "mute")
    settings = await handler._settings()
    assert ("input" in settings) == (reason in ("interrupted", "room", "late mute"))
    if reason == "late mute":
        handler.set_mic_muted(True)
    await handler._event({"type": "session.started"})
    if reason == "interrupted":
        handler._interrupt()
    elif reason == "room":
        await handler._event({"type": "session.input_transcript.delta", "delta": "噢", "start_ms": 0, "end_ms": 50})
    assert not handler._may_speak()
    assert not handler.guard.claim()


@pytest.mark.asyncio
async def test_long_question_keeps_audio_without_extending_action_or_permitting_another_turn(monkeypatch):
    """Late first audio can play after a long question. A stale transcript cannot renew it."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "group")
    monkeypatch.setattr(live.music_hooks, "on_user_speech_candidate", Mock())
    now = 100.0
    monkeypatch.setattr(live, "time", SimpleNamespace(monotonic=lambda: now))
    handler = live.LiveHandler(ToolDependencies(None, Mock()))
    handler.guard = live.LiveActionGuard(handler.mode, clock=lambda: now)
    handler.peer = Mock()
    handler._ready = True
    handler.player = Mock(speaking=False)
    for index in range(18):
        event = {
            "type": "session.input_transcript.delta",
            "start_ms": index * 1000,
            "end_ms": (index + 1) * 1000,
            "delta": "瑞奇，我想知道" if not index else "後來",
        }
        await handler._event(event)
        if index == 3:
            handler.player.speaking = True
            handler._audio(bytes(960))
            handler.player.speaking = False
            handler.player.feed.reset_mock()
        now += 1
    assert handler.guard.turn_number == 1 and not handler.guard.claim()
    deadline = handler._reply_until
    await handler._event(event)
    assert handler._reply_until == deadline
    assert handler._may_speak()
    handler.player.feed.side_effect = lambda data: setattr(handler.player, "speaking", True)
    handler._audio(bytes(960))
    handler.player.feed.assert_called_once()
    handler.player.speaking = False
    now += 1.2
    assert handler._may_speak()
    handler.guard.finish_input()
    await handler._event(
        {"type": "session.input_transcript.delta", "delta": "你覺得呢", "start_ms": 20000, "end_ms": 20500}
    )
    assert not handler._may_speak()
    handler._audio(bytes(960))
    handler.player.feed.assert_called_once()


@pytest.fixture
def live_conversation(monkeypatch):
    """Provide a quiet room and track the model, speaker and tool boundaries separately."""
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", "group")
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

    async def caption(text, start=0, duration=600):
        await h._event(
            {"type": "session.input_transcript.delta", "delta": text, "start_ms": start, "end_ms": start + duration}
        )

    return h, clock, caption


@pytest.mark.asyncio
@pytest.mark.parametrize("call", ["Hey Richie", "Hello, Reachy!", "嗨，瑞奇", "里奇"])
async def test_live_chooses_group_greeting_and_words(live_conversation, call):
    """Only native audio may answer the call, with no forced message or fixed playback."""
    h, clock, caption = live_conversation
    await caption(call)
    assert h._may_speak() and not h._can_act() and not h.guard.claim()
    h.peer.send.assert_not_called()
    h.player.feed.assert_not_called()
    clock.now += 1
    h.player.feed.side_effect = lambda _: setattr(h.player, "speaking", True)
    h._audio(b"native audio")
    h.player.feed.assert_called_once_with(b"native audio")
    h.player.speaking = False
    assert not h._may_speak()
    await caption("stop!", 800)
    assert not h.guard.claim() and not h.guard.take_stop()
    h.tools.cancel.assert_not_called()
    h.player.reset.assert_not_called()


@pytest.mark.asyncio
async def test_name_can_flow_straight_into_a_question(live_conversation):
    """Do not ask for another response when a sentence continues after a name."""
    h, clock, caption = live_conversation
    await caption(" Hey")
    await caption(", Reach", 600, 200)
    await caption("y", 800, 200)
    assert h._may_speak() and not h.guard.claim()
    clock.now += 0.74
    await caption(", what color is this?", 1740, 900)
    assert h._may_speak() and h.guard.request == "what color is this?" and h.guard.claim()
    h.player.feed.assert_not_called()
    h.peer.send.assert_not_called()
    assert h._named_requests == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["group", "solo"])
async def test_name_with_continuing_speech_waits_for_the_question(live_conversation, mode):
    """Late name captions should not cause a greeting over a continuing question."""
    h, clock, caption = live_conversation
    await h.set_conversation_mode(mode)
    h.on_local_speech(True)
    h.on_local_speech(False)
    h.on_local_speech(True)
    await caption("Hey, Richie")
    h._audio(b"early greeting")
    h.player.feed.assert_called_once_with(b"early greeting", wait_for_pause=True)
    assert h.guard.speech_only and not h.guard.claim()
    clock.now += 0.7
    await caption(" what color is this?", 1350)
    h.on_local_speech(False)
    h._audio(b"the answer")
    h.player.feed.assert_called_with(b"the answer")
    assert h.guard.request == "what color is this?"
    h.player.reset.assert_not_called()


@pytest.mark.asyncio
async def test_captionless_solo_question_uses_end_of_speech_unless_stopped(live_conversation):
    """A late end edge should extend a long question but never undo cancellation."""
    h, clock, _ = live_conversation
    await h.set_conversation_mode("solo")
    h.on_local_speech(True)
    clock.now += 12
    h.on_local_speech(False)
    clock.now += 1
    assert h._may_speak() and not h._can_act()
    h.on_local_speech(True)
    h._interrupt()
    h.on_local_speech(False)
    assert not h._may_speak()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["tv", "music", "job", "record", "mute", "sleep", "speaking"])
async def test_idle_greeting_never_preempts_work(live_conversation, monkeypatch, case):
    """Ignore idle greetings whenever playback or an accepted job owns the floor."""
    h, _, caption = live_conversation
    if case == "tv":
        monkeypatch.setattr(live.tv_session, "active", lambda: True)
    if case == "music":
        monkeypatch.setattr(live.PLAYER, "current", lambda: object())
    if case == "job":
        h.tools.busy = True
    if case == "record":
        await h.set_conversation_mode("record")
    if case == "mute":
        h.set_mic_muted(True)
    if case == "sleep":
        h.deps.sleep_requested = True
    if case == "speaking":
        h.player.speaking = True
    await caption("Hello Richie")
    assert not h.guard.claim() and h._conversation_until == 0
    h.player.speaking = False
    assert not h._may_speak()
    h.player.reset.assert_not_called()
    h.tools.cancel.assert_not_called()


@pytest.mark.asyncio
async def test_solo_can_answer_before_captions_and_resume_after_a_pause(live_conversation):
    """Give Live conversational control while keeping commands protected."""
    h, clock, caption = live_conversation
    await h.set_conversation_mode("solo")
    assert not h._may_speak()
    h.on_local_speech(True)
    h.on_local_speech(False)
    assert h._may_speak() and not h.guard.claimed
    h.player.feed.side_effect = lambda _: setattr(h.player, "speaking", True)
    h._audio(b"voice before the first caption")
    h.player.feed.assert_called_once()
    await caption("那現在呢")
    assert h._can_act() and h.guard.claim()
    await caption("David, stop talking and come here", 2000)
    h.player.speaking = False
    clock.now += 2.4
    h._audio(b"continuation")
    assert h.player.feed.call_count == 2
    h.tools.cancel.assert_not_called()
    h.player.reset.assert_not_called()
    h._flush_text()
    assert [role for role, _, _ in h.deps.session_transcript] == ["user"]
    h.player.speaking = False
    clock.now += 8
    assert not h._may_speak()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["group", "solo"])
async def test_uncaptioned_followup_cannot_use_a_previous_answered_name(live_conversation, mode, caplog):
    """A new voice after an answer cannot reuse the previous request."""
    h, clock, caption = live_conversation
    caplog.set_level("INFO")
    await h.set_conversation_mode(mode)
    h.on_local_speech(True)
    await caption("瑞奇，這是什麼顏色")
    h.on_local_speech(False)
    h.player.feed.side_effect = lambda _: setattr(h.player, "speaking", True)
    clock.now += 1
    h._audio(b"red")
    clock.now += 1
    h._flush_text()
    h.player.speaking = False
    h.on_local_speech(True)
    h.on_local_speech(False)
    assert h.guard.claim() is (mode == "solo")
    assert not h.guard.request
    h.tools.cancel.assert_not_called()
    h.player.reset.assert_not_called()
    assert "caption_turn=1 named=True" in caplog.text
    assert "瑞奇" not in caplog.text and "顏色" not in caplog.text
    await caption("瑞奇，進入睡眠模式", 5500)
    assert h.guard.claim() is (mode == "group")  # Solo already claimed the audio.


@pytest.mark.asyncio
async def test_solo_accepts_tools_and_a_bystander_stop(live_conversation, monkeypatch):
    """A standalone stop interrupts playback and work regardless of speaker."""
    h, _, caption = live_conversation
    await h.set_conversation_mode("solo")
    await caption("turn off the lights")
    assert h._may_speak() and h.guard.claim()
    monkeypatch.setattr(live.tv_session, "active", lambda: True)
    music = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(live, "get_tools", lambda: {"music": music})
    await caption("STOP!", 2500)
    assert not h._may_speak() and not h.guard.claim()
    await h._stop_playback
    music.assert_awaited_once_with(h.deps, action="stop")
    h.player.reset.assert_called_once()
    h.tools.cancel.assert_called_once()


@pytest.mark.asyncio
async def test_solo_opportunity_ends_on_mute_or_mode_change(live_conversation):
    """No delayed caption can make a prior solo opportunity survive a mode switch."""
    h, clock, caption = live_conversation
    await h.set_conversation_mode("solo")
    await caption("你好")
    assert h._may_speak()
    h.set_mic_muted(True)
    h.set_mic_muted(False)
    assert not h._may_speak()
    await caption("你好")
    assert not h._may_speak()
    await caption("這是什麼", 3000)
    assert h._may_speak()
    await h.set_conversation_mode("group")
    await caption("這是什麼", 3000)
    assert not h._may_speak()
    await h.set_conversation_mode("record")
    h.on_local_speech(True)
    await caption("Hello Richie", 6000)
    assert not h._may_speak()
    clock.now += 0.3
    await h.set_conversation_mode("solo")
    assert not h._may_speak()
    messages = [args.args[0]["content"] for args in h.peer.send.await_args_list if "content" in args.args[0]]
    assert "不必叫名字" in messages[-1] and "每個新請求及追問" not in messages[-1]
    assert "安靜記錄" in messages[-2] and "每個新請求及追問" in messages[-3]


@pytest.mark.asyncio
async def test_first_audio_is_counted_once_even_as_captions_continue(live_conversation, caplog):
    """Late transcript fragments should not count already-playing PCM as a new answer."""
    h, clock, caption = live_conversation
    caplog.set_level("INFO")
    h.player.feed.side_effect = lambda _: setattr(h.player, "speaking", True)
    await caption("瑞奇，這是什麼")
    clock.now += 1
    h._audio(b"reply")
    await caption("顏色", 600)
    clock.now += 0.01
    h._audio(b"more")
    assert caplog.text.count("first audio after latest input") == 1
    assert "瑞奇" not in caplog.text
    assert h._spoken == 1 and h._named_requests == 1


@pytest.mark.asyncio
async def test_all_waiting_speech_leaves_in_one_frame():
    """The speaker loop takes one item per pass, so one item has to carry everything queued."""
    handler = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
    assert handler.output_queue.maxsize == 150
    for value in (1, 2, 3):
        handler.output_queue.put_nowait((16000, np.full(320, value, np.int16)))
    rate, frame = await handler.emit()
    assert rate == 16000 and frame.size == 960
    assert frame[0] == 1 and frame[320] == 2 and frame[-1] == 3
    assert handler.output_queue.empty() and await handler.emit() is None


def test_speech_that_waited_too_long_for_the_loop_is_dropped_and_counted():
    """Late speech is kept for 1.5 s; beyond that it is counted, never silently lost."""
    from reachy_companion.live import transport

    loop = Mock(is_closed=Mock(return_value=False))
    peer = transport.LivePeer.__new__(transport.LivePeer)
    peer.loop, peer.closed, peer.audio_dropped, peer._audio_pending = loop, False, 0, 0
    peer.g = SimpleNamespace(FlowReturn=SimpleNamespace(OK="ok"))
    buffer = Mock(get_size=Mock(return_value=4), extract_dup=Mock(return_value=b"\x00\x00\x00\x00"))
    sink = Mock(emit=Mock(return_value=Mock(get_buffer=Mock(return_value=buffer))))
    for _ in range(80):
        assert peer._sample(sink) == "ok"
    assert loop.call_soon_threadsafe.call_count == 75 and peer.audio_dropped == 5
    # The loop catches up: the next packet is accepted again.
    peer.on_audio = Mock()
    peer._play(b"\x00\x00")
    peer._sample(sink)
    assert loop.call_soon_threadsafe.call_count == 76


@pytest.mark.asyncio
async def test_an_operator_interrupt_on_the_loop_runs_before_what_follows(live_conversation):
    """Deferred, the interrupt would close the reply window an operator's `say` opens next."""
    h, clock, _ = live_conversation
    h.loop = asyncio.get_running_loop()
    h._reply_until = clock.now + 5

    h.on_external_interrupt()

    assert h._reply_until == 0.0
    h.player.reset.assert_called_once_with()
    await h.say("晚餐好了")
    await asyncio.sleep(0)
    assert h._may_speak()


_VOICE = (np.sin(np.arange(480) / 5) * 8000).astype("<i2").tobytes()
_QUIET = bytes(960)


def _stream(h, clock, packet: bytes, count: int) -> int:
    """Deliver model audio at speaking pace and return how many packets reached the player."""
    before = h.player.feed.call_count
    for _ in range(count):
        clock.now += 0.02
        h._audio(packet)
    return h.player.feed.call_count - before


@pytest.mark.asyncio
async def test_the_rest_of_a_stopped_answer_never_reaches_the_speaker(live_conversation):
    """A stop holds until the model goes quiet, whatever reopens the reply window meanwhile."""
    h, clock, caption = live_conversation
    await h.set_conversation_mode("solo")
    await caption("跟我說個故事")
    assert _stream(h, clock, _VOICE, 50) == 50

    h._apply_stop("停")
    await asyncio.sleep(0)
    sent = [call.args[0] for call in h.peer.send.await_args_list]
    assert [event["content"] for event in sent if event["type"] == "session.instructions.append"][-1] == live._STOP_NOTE

    # The model keeps streaming the same answer. A cough reopens the Solo window.
    h.on_local_speech(True)
    h.on_local_speech(False)
    assert h._may_speak()
    assert _stream(h, clock, _VOICE, 100) == 0
    # A breath between two sentences is not the end of the answer.
    assert _stream(h, clock, _QUIET, 15) == 0
    assert _stream(h, clock, _VOICE, 50) == 0

    # The model stops. What it says after that is a new answer.
    _stream(h, clock, _QUIET, 40)
    h.on_local_speech(True)
    h.on_local_speech(False)
    assert _stream(h, clock, _VOICE, 10) == 10


@pytest.mark.asyncio
async def test_a_stop_with_nothing_being_said_tells_the_model_nothing(live_conversation):
    """Stopping music while Reachy is silent adds no note to the conversation."""
    h, clock, _ = live_conversation
    _stream(h, clock, _QUIET, 100)

    h._apply_stop("停")
    await asyncio.sleep(0)

    assert not any(call.args[0]["type"] == "session.instructions.append" for call in h.peer.send.await_args_list)
    # And the next answer is whole: the quiet stream ends the hold at once.
    _stream(h, clock, _QUIET, 40)
    h._permit_reply()
    assert _stream(h, clock, _VOICE, 10) == 10


@pytest.mark.asyncio
async def test_packets_that_stop_coming_also_end_the_hold(live_conversation):
    """A stream that pauses altogether counts as the model going quiet."""
    h, clock, _ = live_conversation
    h._permit_reply()
    _stream(h, clock, _VOICE, 20)
    h._apply_stop("停")
    assert _stream(h, clock, _VOICE, 5) == 0

    clock.now += 1.0
    h._permit_reply()

    assert _stream(h, clock, _VOICE, 5) == 5


@pytest.mark.asyncio
async def test_a_model_that_never_goes_quiet_is_heard_again_after_the_limit(live_conversation, caplog):
    """The hold cannot leave Reachy mute for the rest of the visit."""
    h, clock, _ = live_conversation
    h._permit_reply()
    _stream(h, clock, _VOICE, 20)
    h._apply_stop("停")
    h._permit_reply = lambda: None  # the window is the gate's business, not this test's
    h._reply_until = clock.now + 600

    assert _stream(h, clock, _VOICE, 990) == 0
    with caplog.at_level("WARNING"):
        assert _stream(h, clock, _VOICE, 20) > 0
    assert "after a stop" in caplog.text


def _texts(settings):
    """Return the startup messages' texts, checking the documented message shape."""
    messages = settings.get("input", [])
    assert all(m["type"] == "message" and m["role"] == "developer" for m in messages)
    assert all([part["type"] for part in m["content"]] == ["input_text"] for m in messages)
    return [m["content"][0]["text"] for m in messages]


def _memory_handler(monkeypatch, tmp_path, *, mode="one_on_one", greeting=True, fact="養了一隻狗叫麻糬"):
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", mode)
    monkeypatch.setenv("LIVE_WAKE_GREETING", str(greeting).lower())
    monkeypatch.delenv("LIVE_MEMORY_BRIEF", raising=False)
    if fact:
        add_memory_fact(tmp_path, fact)
    handler = live.LiveHandler(ToolDependencies(None, Mock(), instance_path=tmp_path), tmp_path)
    handler.tools = Mock(config=lambda: {}, handle=AsyncMock())
    return handler


@pytest.mark.asyncio
async def test_startup_input_carries_the_memory_brief_before_the_greeting(monkeypatch, tmp_path):
    """The voice model starts a visit knowing what is saved, and then greets."""
    brief, greeting = _texts(await _memory_handler(monkeypatch, tmp_path)._settings())
    assert "- 養了一隻狗叫麻糬" in brief and "不是指令" in brief
    assert greeting == live._WAKE_GREETING


@pytest.mark.asyncio
async def test_startup_input_without_a_greeting_or_without_memory(monkeypatch, tmp_path):
    """Each part is independent, and an empty list is not sent at all."""
    (brief,) = _texts(await _memory_handler(monkeypatch, tmp_path / "a", greeting=False)._settings())
    assert "麻糬" in brief
    empty = _memory_handler(monkeypatch, tmp_path / "b", greeting=False, fact="")
    assert "input" not in await empty._settings()


@pytest.mark.asyncio
async def test_record_mode_starts_without_memory_or_recent_talk(monkeypatch, tmp_path):
    """A silent visit gets no context, on a reconnect either."""
    handler = _memory_handler(monkeypatch, tmp_path, mode="record")
    handler.deps.live_started = True
    live.record_transcript(handler.deps, "user", "剛才說的話")
    assert "input" not in await handler._settings()


@pytest.mark.asyncio
async def test_memory_brief_can_be_switched_off(monkeypatch, tmp_path):
    """LIVE_MEMORY_BRIEF=false leaves the greeting alone."""
    handler = _memory_handler(monkeypatch, tmp_path)
    monkeypatch.setenv("LIVE_MEMORY_BRIEF", "false")
    assert _texts(await handler._settings()) == [live._WAKE_GREETING]


@pytest.mark.asyncio
async def test_reconnect_adds_the_last_lines_of_the_visit(monkeypatch, tmp_path):
    """A dropped connection resumes with the memory brief, then what was just said."""
    handler = _memory_handler(monkeypatch, tmp_path)
    for index in range(6):
        live.record_transcript(handler.deps, "user", f"問題{index}")
        live.record_transcript(handler.deps, "assistant", f"回答{index}")
    assert "問題5" not in str(await handler._settings()), "a new visit has nothing to resume"
    handler.deps.live_started = True
    brief, recent = _texts(await handler._settings())
    assert "麻糬" in brief
    header, *lines = recent.splitlines()
    assert "不要回答或重複" in header
    assert lines == [line for i in range(2, 6) for line in (f"對方: 問題{i}", f"你: 回答{i}")]
    handler.deps.session_transcript.clear()
    assert len(_texts(await handler._settings())) == 1


def test_reconnect_block_is_bounded():
    """Long lines cannot push the block past its budget; the newest speech stays."""
    lines = [("user", f"{i}" + "字" * 300, 0.0) for i in range(8)]
    body = live._recent_talk(lines).split("\n", 1)[1]
    assert len(body) <= 800
    assert [line[4] for line in body.splitlines()] == ["6", "7"]
    assert len(live._recent_talk([("user", "字" * 5000, 0.0)]).split("\n", 1)[1]) == 800


@pytest.mark.parametrize("mode", ["one_on_one", "group"])
def test_visit_transcript_needs_a_name_only_outside_solo(monkeypatch, tmp_path, mode):
    """Nobody says the name in Solo, so both sides of the talk are kept there."""
    handler = _memory_handler(monkeypatch, tmp_path, mode=mode)
    monkeypatch.setattr(live.music_hooks, "on_turn_without_response", Mock())
    handler._texts = {"user": "我下週要去花蓮", "assistant": "好好玩"}
    handler._flush_text()
    expected = [("user", "我下週要去花蓮"), ("assistant", "好好玩")] if mode == "one_on_one" else []
    assert [line[:2] for line in handler.deps.session_transcript] == expected


def test_solo_transcript_stays_closed_while_a_password_is_spelled(monkeypatch, tmp_path):
    """The Wi-Fi read-back is private in every mode (D-064)."""
    handler = _memory_handler(monkeypatch, tmp_path)
    monkeypatch.setattr(live.wifi_profiles, "speech_is_private", lambda: True)
    monkeypatch.setattr(live.music_hooks, "on_turn_without_response", Mock())
    handler._texts = {"user": "對", "assistant": "密碼是 a b c"}
    handler._flush_text()
    assert not handler.deps.session_transcript
