"""Offline Live voice-to-delegation checks with synthetic model events."""

import json
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import pytest
import pytest_asyncio

from reachy_companion.live import handler as live
from reachy_companion.live import delegation, media_work
from reachy_companion.tools.nas import Nas
from reachy_companion.tools.music import Music
from reachy_companion.tools.core_tools import ToolDependencies
from reachy_companion.tools.draw_picture import DrawPicture


@pytest.fixture(autouse=True)
def _timed_reply_windows(monkeypatch):
    """Pin the timed reply windows, kept behind LIVE_MODEL_DECIDES_SPEECH=false.

    By default GPT-Live decides when to speak (D-068); `test_live_model_decides.py` covers that.
    """
    monkeypatch.setenv("LIVE_MODEL_DECIDES_SPEECH", "false")



class Session:
    """Drive handler events and capture model replies without any external I/O."""

    def __init__(self, monkeypatch, mode):
        """Wire the same real guard and delegation callbacks used for a visit."""
        monkeypatch.setenv("REALTIME_DEFAULT_MODE", mode)
        monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "true")
        monkeypatch.setenv("LIVE_CONTROL_RECOVERY", "false")
        monkeypatch.setattr(delegation.settings, "tool_available", lambda name: True)
        monkeypatch.setattr(live.music_hooks, "on_user_speech_candidate", Mock())
        monkeypatch.setattr(live.music_hooks, "on_turn_without_response", Mock())
        monkeypatch.setattr(live, "record_transcript", Mock())
        monkeypatch.setattr(live, "record_room_transcript", Mock())
        monkeypatch.setattr(live.PLAYER, "current", lambda: None)
        self.tv = False
        monkeypatch.setattr(live.tv_session, "active", lambda: self.tv)
        self.now = 100.0
        monkeypatch.setattr(live, "time", SimpleNamespace(monotonic=lambda: self.now))
        self.nas = AsyncMock(return_value={"ok": True, "places": ["Coast"]})
        self.music = AsyncMock(return_value={"ok": True})
        self.picture = AsyncMock(return_value={"ok": True, "confirmed": True})
        monkeypatch.setattr(Nas, "__call__", self.nas)
        monkeypatch.setattr(Music, "__call__", self.music)
        monkeypatch.setattr(DrawPicture, "__call__", self.picture)
        registry = {tool.name: tool for tool in (Nas(), Music(), DrawPicture())}
        monkeypatch.setattr(live, "get_tools", lambda: registry)
        monkeypatch.setattr(delegation, "get_tools", lambda: registry)
        h = self.handler = live.LiveHandler(ToolDependencies(None, Mock(), camera_enabled=False))
        h.guard = live.LiveActionGuard(h.mode, clock=lambda: self.now)
        h.peer = Mock(video_active=False, send=AsyncMock())
        h.player = Mock(speaking=False)
        h._mark_activity = Mock()
        h._emit_transcript = Mock()
        h.tools = live.LiveDelegation(
            h.deps,
            h._send,
            h._actions_available,
            lambda: h.mode,
            h._sharing,
            claim=h._claim_action,
            request=lambda: h.guard.request,
            permit_reply=h._permit_reply,
        )
        h.tools.config()
        self.number = 0
        self.start_ms = 0

    async def caption(self, text):
        """Simulate a fresh utterance with local speech edges and captions."""
        self.now += 3.0
        self.start_ms += 3000
        self.handler.guard.set_tv(self.tv, preserve_action=self.handler.tools.busy)
        self.handler.on_local_speech(True)
        event = {
            "type": "session.input_transcript.delta",
            "delta": text,
            "start_ms": self.start_ms,
            "end_ms": self.start_ms + 500,
        }
        await self.handler._event(event)
        self.handler.on_local_speech(False)
        return event

    async def call(self, name, **arguments):
        """Send a model-picked function call, including duplicate wire events."""
        previous_results = len(self.outputs())
        self.number += 1
        did = f"d{self.number}"
        rid = f"r{self.number}"
        h = self.handler
        created = {
            "type": "session.delegation.created",
            "delegation": {"id": did, "target": "responses", "response_id": rid},
        }

        async def response(kind, **fields):
            await h._event({"type": "response.event", "delegation_id": did, "event": {"type": kind, **fields}})

        await h._event(created)
        await h._event(created)
        await response("response.created", response={"id": rid})
        item = {"type": "function_call", "name": name, "call_id": f"c{self.number}", "arguments": json.dumps(arguments)}
        await response("response.output_item.done", item=item)
        await response("response.output_item.done", item=item)
        await response("response.completed", response={"id": rid})
        await response("response.completed", response={"id": rid})
        tasks = tuple(h.tools._tasks)
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
        await response("response.created", response={"id": rid + "-continued"})
        await response("response.completed", response={"id": rid + "-continued"})
        results = self.outputs()
        assert len(results) == previous_results + 1
        return results[-1]

    def outputs(self):
        """Return the actual tool results delivered to the model."""
        return [
            json.loads(event["item"]["output"])
            for args in self.handler.peer.send.await_args_list
            if (event := args.args[0]).get("item", {}).get("type") == "function_call_output"
        ]


@pytest_asyncio.fixture
async def session(monkeypatch, request):
    """Keep every delegation and stop task scoped to one isolated visit."""
    visit = Session(monkeypatch, request.param)
    await visit.handler._event({"type": "session.started", "session": {"id": "synthetic"}})
    try:
        yield visit
    finally:
        if visit.handler._stop_playback:
            await visit.handler._stop_playback
        await visit.handler.tools.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("session", ["one_on_one", "group"], indirect=True)
async def test_name_free_listing_and_short_playback_followups(session):
    """Solo accepts model-picked commands; Group needs an address each turn."""
    h = session.handler
    solo = session.handler.mode.value == "one_on_one"
    await session.caption("家裡的影片庫有什麼？")
    result = await session.call("nas", action="list")
    if solo:
        assert result == {"ok": True, "places": ["Coast"]}
        session.nas.assert_awaited_once_with(h.deps, action="list")
        h._audio(bytes(960))
        h.player.feed.assert_called_once()
    else:
        assert "error" in result
        session.nas.assert_not_called()
        h._audio(bytes(960))
        h.player.feed.assert_not_called()
        await session.caption("瑞奇，家裡的影片庫有什麼？")
        assert (await session.call("nas", action="list"))["ok"]
        session.nas.assert_awaited_once_with(h.deps, action="list")
    assert not h.tools.busy

    session.tv = True
    h._mark_activity.reset_mock()
    h.player.feed.reset_mock()
    live.music_hooks.on_user_speech_candidate.reset_mock()
    await session.caption("我們晚餐吃什麼？")  # The model elects to ignore a bystander.
    h._audio(bytes(960))
    h.player.feed.assert_not_called()
    h._mark_activity.assert_not_called()
    live.music_hooks.on_user_speech_candidate.assert_not_called()
    session.music.assert_not_called()

    for text, action in (("暫停", "pause"), ("繼續", "resume"), ("下一段", "skip")):
        await session.caption(text)
        result = await session.call("nas" if action == "skip" else "music", action=action)
        assert (result.get("ok") is True) == solo
        h.player.feed.reset_mock()
        h._audio(bytes(960))
        assert h.player.feed.call_count == int(solo)
    assert session.nas.await_count == (2 if solo else 1)
    assert [call.kwargs["action"] for call in session.music.await_args_list] == (["pause", "resume"] if solo else [])
    # A distinct model request cannot reuse the already-consumed utterance.
    assert "error" in await session.call("nas", action="skip")
    assert session.nas.await_count == (2 if solo else 1)
    if not solo:
        await session.caption("瑞奇，下一段")
        assert (await session.call("nas", action="skip"))["ok"]
        assert session.nas.await_count == 2
    assert not h.tools.busy


@pytest.mark.asyncio
@pytest.mark.parametrize("session", ["one_on_one", "group"], indirect=True)
async def test_model_selected_stop_after_natural_request(session):
    """Let the model select a real receiver stop from the conversation."""
    h = session.handler
    solo = h.mode.value == "one_on_one"
    session.tv = True
    await session.caption("我看夠了，影片可以收掉了。")
    session.music.assert_not_called()
    assert h._stop_playback is None
    result = await session.call("music", action="stop")
    assert (result.get("ok") is True) == solo
    assert session.music.await_count == int(solo)


@pytest.mark.asyncio
@pytest.mark.parametrize("session", ["one_on_one", "group"], indirect=True)
async def test_bystander_stop_is_local_and_not_duplicated(session):
    """An unequivocal standby stop works even before a model call."""
    h = session.handler
    session.tv = True
    event = await session.caption("STOP!")
    if h.mode.value == "group":
        assert h._stop_playback is None
        assert "error" in await session.call("music", action="stop")
        session.music.assert_not_called()
        event = await session.caption("瑞奇，STOP!")
    assert h._stop_playback is not None
    await h._stop_playback
    session.music.assert_awaited_once_with(h.deps, action="stop")
    await h._event(event)
    await session.call("music", action="stop")
    session.music.assert_awaited_once_with(h.deps, action="stop")
    h.player.reset.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("session", ["one_on_one"], indirect=True)
async def test_model_selected_cancellation_of_pending_work(session, monkeypatch):
    """Room speech preserves a render; a fresh natural cancellation can end it."""
    h = session.handler
    wait = asyncio.Event()

    async def render(*args, **kwargs):
        await wait.wait()
        return {"ok": True}

    session.picture.side_effect = render
    monkeypatch.setattr(media_work, "INLINE_SECONDS", 0.0)
    await session.caption("幫我畫一棵樹。")
    assert (await session.call("draw_picture", request="A tree"))["status"] == "in_progress"
    assert h.tools.media.busy
    await session.caption("他還在畫圖嗎？")  # No delegation from Live.
    assert h.tools.media.busy
    await session.caption("那張圖就先不用做下去了。")
    assert h.tools.media.busy
    assert (await session.call("media_task", action="cancel"))["status"] == "local_work_stopped"
    assert not h.tools.media.busy
    session.picture.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("session", ["one_on_one", "group"], indirect=True)
async def test_delegation_before_caption_does_not_replay(session):
    """Only Solo can use fresh audio without waiting for the caption."""
    h = session.handler
    assert "error" in await session.call("nas", action="list")
    h.on_local_speech(True)
    h.on_local_speech(False)
    solo = h.mode.value == "one_on_one"
    assert (await session.call("nas", action="list")).get("ok") is (True if solo else None)
    await h._event({"type": "session.input_transcript.delta", "delta": "有哪些影片", "start_ms": 0, "end_ms": 600})
    assert "error" in await session.call("nas", action="list")
    assert session.nas.await_count == int(solo)


@pytest.mark.asyncio
@pytest.mark.parametrize("session", ["one_on_one"], indirect=True)
async def test_mute_discards_solo_input(session):
    """Neither a pre-mute request nor a delayed caption unlocks an action."""
    h = session.handler
    await session.caption("幫我暫停")
    h.set_mic_muted(True)
    await session.caption("下一段")
    assert "error" in await session.call("music", action="pause")
    h.set_mic_muted(False)
    assert "error" in await session.call("nas", action="skip")
    session.music.assert_not_called()
    session.nas.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("session", ["group"], indirect=True)
async def test_group_live_decides_whether_a_name_is_a_request(session):
    """A mention alone cannot start a job, stop, duck music or add visit memory."""
    h = session.handler
    session.tv = True
    for aside in ("小明叫瑞奇停一下", "我在說瑞奇", "She told Richie to stop."):
        await session.caption(aside)
        h._flush_text()
    session.music.assert_not_called()
    h.player.reset.assert_not_called()
    live.music_hooks.on_user_speech_candidate.assert_not_called()
    live.record_transcript.assert_not_called()
    h._mark_activity.assert_not_called()
    await session.caption("Could you, Richie, pause the video?")
    assert (await session.call("music", action="pause"))["ok"]
    await session.caption("可以把影片關了嗎，瑞奇？")
    assert (await session.call("music", action="stop"))["ok"]
    assert [call.kwargs["action"] for call in session.music.await_args_list] == ["pause", "stop"]
    await session.caption("Play the next one")
    assert "error" in await session.call("nas", action="skip")
    session.nas.assert_not_called()
