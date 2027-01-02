"""Offline wire fixtures for the Live Responses tool bridge."""

from __future__ import annotations
import json
import base64
import asyncio
import importlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from reachy_companion.live import delegation
from reachy_companion.hanova import nas, tv_session
from reachy_companion.memory import add_memory_fact
from reachy_companion.home_net import HOME
from reachy_companion.tools.face import Face
from reachy_companion.tools.drive import Drive
from reachy_companion.live.behavior import LiveActionGuard
from reachy_companion.tools.core_tools import Tool, ToolDependencies
from reachy_companion.conversation_mode import ConversationMode


class FakeTool(Tool):
    """Local in-memory handler used to observe tool dispatch."""

    def __init__(self, name, *, result=None, wait=None):
        """Create a tool with optional asynchronous completion."""
        self.name = name
        self.description = name
        self.parameters_schema = {"type": "object", "properties": {"question": {"type": "string"}}}
        self.result = result or {"ok": True}
        self.wait = wait
        self.calls = []

    async def __call__(self, deps, **kwargs):
        """Record the call and return its synthetic result."""
        self.calls.append(kwargs)
        if self.wait is not None:
            await self.wait.wait()
        return self.result


class Fixture:
    """A single session driven by documented event shapes."""

    def __init__(self, monkeypatch, *tools, gate=None, **deps_kwargs):
        """Inject only fake tools and state for this session."""
        self.registry = {tool.name: tool for tool in tools}
        monkeypatch.setattr(delegation, "get_tools", lambda: self.registry)
        self.deps = ToolDependencies(MagicMock(), MagicMock(), **deps_kwargs)
        self.events = []
        self.allowed = True
        self.mode = ConversationMode.ONE_ON_ONE
        self.sharing = False
        self.bridge = delegation.LiveDelegation(
            self.deps,
            self.send,
            lambda: self.allowed and (gate is None or gate.caller_authorized()),
            lambda: self.mode,
            lambda: self.sharing,
        )
        self.config = self.bridge.config()["responses"]

    async def send(self, event):
        """Collect the outgoing event in order."""
        self.events.append(event)

    async def start(self, did="d1", rid="r1"):
        """Open a delegated backend response."""
        await self.bridge.handle(
            {
                "type": "session.delegation.created",
                "delegation": {
                    "id": did,
                    "target": "responses",
                    "response_id": rid,
                },
            }
        )
        await self.response("response.created", did, response={"id": rid})

    async def response(self, kind, did="d1", **kwargs):
        """Forward a nested Responses event."""
        await self.bridge.handle({"type": "response.event", "delegation_id": did, "event": {"type": kind, **kwargs}})

    async def call(self, name, call_id="c1", did="d1", arguments="{}"):
        """Add one completed function call to the response."""
        await self.response(
            "response.output_item.done",
            did,
            item={
                "type": "function_call",
                "name": name,
                "call_id": call_id,
                "arguments": arguments,
            },
        )

    async def done(self, did="d1", rid="r1"):
        """Finish generation and let the queued tool task execute."""
        await self.response("response.completed", did, response={"id": rid, "output": []})
        for _ in range(6):
            await asyncio.sleep(0)

    def outputs(self):
        """Extract JSON tool results in order."""
        return [
            json.loads(e["item"]["output"])
            for e in self.events
            if e.get("item", {}).get("type") == "function_call_output"
        ]


@pytest.mark.asyncio
async def test_config_exposes_only_permitted_registry_tools(monkeypatch):
    """Only the configured, safe local functions enter the Responses config."""
    monkeypatch.setattr(delegation.settings, "tool_available", lambda name: True)
    fixture = Fixture(
        monkeypatch,
        FakeTool("email_send"),
        FakeTool("unknown_remote"),
        Drive(),
        Face(),
        FakeTool("camera"),
        FakeTool("head"),
        camera_enabled=True,
        face_recognizer=MagicMock(),
    )
    config = fixture.config
    specs = {spec["name"]: spec for spec in config["tools"]}
    assert set(specs) == {"drive", "face", "head", "camera", "email_send"}
    assert specs["drive"]["parameters"]["properties"]["action"]["enum"] == ["list", "trash", "upload"]
    assert specs["face"]["parameters"]["properties"]["action"]["enum"] == ["identify", "remember"]
    assert all(spec["type"] == "function" for spec in specs.values())
    assert config["model"] == "gpt-6-luna"
    assert config["include_input_audio"] is False and config["parallel_tool_calls"] is False
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_collect_batch_dedupe_and_continue_once(monkeypatch):
    """Duplicate function and completion events never dispatch a call twice."""
    tool = FakeTool("head")
    fixture = Fixture(monkeypatch, tool)
    await fixture.start()
    await fixture.call("head", "c1")
    await fixture.call("head", "c1")
    await fixture.call("head", "c2")
    assert tool.calls == [] and fixture.bridge.busy
    await fixture.done()
    await fixture.done()
    assert tool.calls == [{}, {}]
    assert [e["type"] for e in fixture.events] == ["response.item.create", "response.item.create", "response.create"]
    assert fixture.outputs() == [{"ok": True}, {"ok": True}]
    await fixture.response("response.created", response={"id": "r2"})
    await fixture.call("head", "c3")
    await fixture.done(rid="r2")
    assert len(tool.calls) == 3
    await fixture.response("response.created", response={"id": "r3"})
    await fixture.done(rid="r3")
    assert not fixture.bridge.busy
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["gate", "mode", "registry", "args", "unknown"])
async def test_recheck_permissions_at_execution(monkeypatch, change):
    """Validate again immediately before invoking the actual tool."""
    tool = FakeTool("head")
    fixture = Fixture(monkeypatch, tool)
    await fixture.start()
    await fixture.call("head" if change != "unknown" else "email_send", arguments="[]" if change == "args" else "{}")
    if change == "gate":
        fixture.allowed = False
    elif change == "mode":
        fixture.mode = ConversationMode.RECORD
    elif change == "registry":
        fixture.registry.clear()
    await fixture.done()
    assert tool.calls == []
    assert "error" in fixture.outputs()[0]
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_write_action_cannot_reach_original_family(monkeypatch):
    """A yes nobody was asked for and an enrolment nobody asked for reach no tool (D-070)."""
    monkeypatch.setattr(delegation.settings, "tool_available", lambda name: True)
    fixture = Fixture(monkeypatch, Drive(), Face(), face_recognizer=MagicMock(), camera_enabled=True)
    await fixture.start()
    await fixture.call("drive", "c1", arguments='{"action":"trash","confirm":true}')
    await fixture.call("face", "c2", arguments='{"action":"remember","name":"Person"}')
    await fixture.done()
    assert all("error" in output for output in fixture.outputs())
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_still_requires_fresh_caller_request_and_attaches_jpeg_separately(monkeypatch):
    """A caller request authorizes one image as a Responses input item."""
    jpeg = base64.b64encode(b"\xff\xd8abc\xff\xd9").decode()
    camera = FakeTool("camera", result={"b64_im": jpeg})
    fixture = Fixture(monkeypatch, camera, camera_enabled=True)
    await fixture.start()
    await fixture.call("camera", arguments='{"question":"please take a photo"}')
    await fixture.done()
    assert not camera.calls and "error" in fixture.outputs()[0]
    await fixture.bridge.handle({"type": "session.input_transcript.delta", "delta": "幫我拍"})
    await fixture.bridge.handle({"type": "session.input_transcript.delta", "delta": "一張照"})
    await fixture.start("d2", "r2")
    await fixture.call("camera", "c2", "d2")
    await fixture.call("camera", "c3", "d2")
    await fixture.done("d2", "r2")
    images = [e["item"] for e in fixture.events if e.get("item", {}).get("type") == "message"]
    assert len(camera.calls) == len(images) == 1
    assert images[0]["content"][0]["image_url"] == "data:image/jpeg;base64," + jpeg
    assert fixture.outputs()[1] == {"image_attached": True}
    assert "error" in fixture.outputs()[2]
    assert all("b64_im" not in output for output in fixture.outputs())
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_cancel_drops_stale_result_and_blocks_uncertain_retry(monkeypatch):
    """Cancellation prevents stale output and repetition of uncertain actions."""
    tool = FakeTool("head", wait=asyncio.Event())
    fixture = Fixture(monkeypatch, tool)
    await fixture.start()
    await fixture.call("head")
    await fixture.done()
    assert fixture.bridge.busy and len(tool.calls) == 1 and fixture.events == []
    fixture.bridge.cancel()
    await asyncio.sleep(0)
    await fixture.start("d2", "r2")
    await fixture.call("head", "c2", "d2")
    await fixture.done("d2", "r2")
    assert len(tool.calls) == 1
    assert "Prior execution" in fixture.outputs()[0]["error"]
    await fixture.bridge.shutdown()
    assert not fixture.bridge.busy


@pytest.mark.asyncio
async def test_rejected_config_and_session_replacement_disable_execution(monkeypatch):
    """Rejected settings prevent subsequent delegation execution."""
    tool = FakeTool("head")
    fixture = Fixture(monkeypatch, tool)
    await fixture.start()
    await fixture.bridge.handle({"type": "error", "error": {"code": "responses_validation_failed"}})
    await fixture.call("head")
    await fixture.done()
    await fixture.start("d2", "r2")
    await fixture.call("head", "c2", "d2")
    await fixture.done("d2", "r2")
    assert not fixture.bridge.busy and tool.calls == [] and fixture.events == []
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_record_registry_and_authorized_mode_switch_result(monkeypatch):
    """A mode switch result survives its own mode change; subsequent calls are gated."""
    from reachy_companion.tools.set_conversation_mode import SetConversationMode

    async def switch(mode):
        fixture.mode = ConversationMode(mode)
        return {"ok": True, "mode": mode, "status": "mode_set"}

    head = FakeTool("head")
    summary = FakeTool("summarize_conversation")
    fixture = Fixture(monkeypatch, head, summary, SetConversationMode(), set_conversation_mode=switch)
    await fixture.start()
    await fixture.call("set_conversation_mode", arguments='{"mode":"record"}')
    await fixture.call("head", "c2")
    await fixture.done()
    assert fixture.outputs()[0] == {"ok": True, "mode": "record", "status": "mode_set"}
    assert not head.calls
    assert "error" in fixture.outputs()[1]
    assert {spec["name"] for spec in fixture.bridge.config()["responses"]["tools"]} == {
        "set_conversation_mode",
        "summarize_conversation",
    }
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["list", "play"])
async def test_nas_miss_holds_youtube_across_response_continuations(monkeypatch, action):
    """Use the real family consent rail even if a late ASR fragment clears the shared flag."""
    nas_module = importlib.import_module("reachy_companion.tools.nas")
    youtube_module = importlib.import_module("reachy_companion.tools.youtube")
    for name in ("nas_video_query", "play_nas_video"):
        module = importlib.import_module(f"reachy_companion.tools.{name}")
        monkeypatch.setattr(module, "home_state", AsyncMock(return_value=HOME))
    monkeypatch.setattr(delegation.settings, "tool_status", lambda name: (True, ""))
    monkeypatch.setattr(nas, "load_index", lambda: {"videos": [], "folders": {}})
    play = AsyncMock(return_value={"ok": True, "status": "casting", "title": "Aurora documentary"})
    monkeypatch.setattr(type(youtube_module.Youtube.DELEGATE), "__call__", play)
    fixture = Fixture(monkeypatch, nas_module.Nas(), youtube_module.Youtube())
    await fixture.start()
    await fixture.call("nas", arguments=json.dumps({"action": action, "place": "Iceland"}))
    await fixture.done()
    assert fixture.outputs()[-1]["ask_user"] == nas.ASK_YOUTUBE
    assert fixture.deps.youtube_needs_consent

    # Simulate a trailing transcript fragment from the original utterance.
    fixture.deps.youtube_needs_consent = False
    await fixture.response("response.created", response={"id": "r2"})
    await fixture.call("youtube", "c2", arguments='{"query":"Iceland aurora"}')
    await fixture.done(rid="r2")
    assert fixture.outputs()[-1]["ask_user"] == nas.ASK_YOUTUBE
    play.assert_not_awaited()
    await fixture.response("response.created", response={"id": "r3"})
    await fixture.done(rid="r3")
    assert not fixture.bridge.busy

    # The trusted input handler recognizes a new caller turn, as in D-047.
    fixture.deps.youtube_needs_consent = False
    await fixture.start("d2", "r4")
    await fixture.call("youtube", "c3", "d2", arguments='{"query":"Iceland aurora"}')
    await fixture.done("d2", "r4")
    play.assert_awaited_once_with(fixture.deps, query="Iceland aurora")
    assert fixture.outputs()[-1]["status"] == "casting"
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_video_family_specs_keep_available_actions_and_playback_controls(monkeypatch):
    """The Live media surface uses the same families and preserves the unconditional stop lane."""
    nas_module = importlib.import_module("reachy_companion.tools.nas")
    youtube_module = importlib.import_module("reachy_companion.tools.youtube")
    music_module = importlib.import_module("reachy_companion.tools.music")
    monkeypatch.setattr(delegation.settings, "tool_available", lambda name: name == "nas_video_query")
    fixture = Fixture(monkeypatch, nas_module.Nas(), youtube_module.Youtube(), music_module.Music())
    specs = {spec["name"]: spec["parameters"] for spec in fixture.config["tools"]}
    assert specs["nas"]["properties"]["action"]["enum"] == ["list"]
    assert specs["music"]["properties"]["action"]["enum"] == ["pause", "resume", "stop"]
    assert "youtube" not in specs
    await fixture.start()
    await fixture.call("nas", arguments='{"action":"play","place":"Iceland"}')
    await fixture.call("youtube", "c2", arguments='{"query":"Iceland aurora"}')
    await fixture.done()
    assert all("error" in output for output in fixture.outputs())
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("confirmed", [True, False])
async def test_youtube_returns_actual_cast_verdict_and_continues(monkeypatch, confirmed):
    """A direct public-video request uses the existing cast and confirmation path."""
    youtube_module = importlib.import_module("reachy_companion.tools.youtube")
    play_module = importlib.import_module("reachy_companion.tools.play_video")
    monkeypatch.setattr(delegation.settings, "tool_status", lambda name: (True, ""))
    monkeypatch.setattr(delegation.settings, "cast_entity", lambda: "media_player.example")
    monkeypatch.setattr(delegation.settings, "ha_script_youtube", lambda: "cast_youtube")
    monkeypatch.setattr(delegation.settings, "cast_confirm_timeout_s", lambda: 1.0)
    monkeypatch.setattr(play_module, "home_state", AsyncMock(return_value=HOME))
    monkeypatch.setattr(nas, "load_index", lambda: {"videos": []})
    search = MagicMock(return_value={"ok": True, "id": "example", "title": "Aurora documentary"})
    monkeypatch.setattr(play_module.ytdlp, "search", search)
    cast = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(play_module, "ha_run_script", cast)
    verify = AsyncMock(return_value={"confirmed": confirmed, "state": "playing" if confirmed else "off"})
    monkeypatch.setattr(play_module, "confirm_cast_started", verify)
    fixture = Fixture(monkeypatch, youtube_module.Youtube())
    tv_session.reset_for_tests()
    try:
        await fixture.start()
        await fixture.call("youtube", arguments='{"query":"Iceland aurora documentary"}')
        await fixture.done()
        await asyncio.wait_for(asyncio.gather(*fixture.bridge._tasks), timeout=2)
        search.assert_called_once_with("Iceland aurora documentary", None)
        cast.assert_awaited_once_with("cast_youtube", {"youtube_id": "example", "entity_id": "media_player.example"})
        verify.assert_awaited_once_with("media_player.example", timeout_s=1.0, expected_youtube_id="example")
        assert fixture.outputs()[-1]["ok"] is confirmed
        assert fixture.outputs()[-1]["title"] == "Aurora documentary"
        assert tv_session.active() is confirmed
        assert fixture.events[-1]["type"] == "response.create"
        await fixture.response("response.created", response={"id": "r2"})
        await fixture.done(rid="r2")
        assert not fixture.bridge.busy
    finally:
        await fixture.bridge.shutdown()
        nas.clear_session()
        tv_session.reset_for_tests()


@pytest.mark.asyncio
async def test_nas_play_skip_and_stop_keep_confirmed_results(monkeypatch):
    """A home trip and its continuation use the actual media facades with mocked I/O."""
    nas_module = importlib.import_module("reachy_companion.tools.nas")
    music_module = importlib.import_module("reachy_companion.tools.music")
    stop_module = importlib.import_module("reachy_companion.tools.stop_music")
    for name in ("play_nas_video", "nas_skip"):
        module = importlib.import_module(f"reachy_companion.tools.{name}")
        monkeypatch.setattr(module, "home_state", AsyncMock(return_value=HOME))
    monkeypatch.setattr(delegation.settings, "tool_status", lambda name: (True, ""))
    videos = [
        {"path": f"trip/clip{i}.mp4", "top_folder": "Coast", "place": "Coast", "cast_ready": True, "seq": i}
        for i in (1, 2)
    ]
    monkeypatch.setattr(nas, "load_index", lambda: {"videos": videos, "folders": {}})
    cast = AsyncMock(side_effect=[{"ok": True, "title": "Coast 1"}, {"ok": True, "title": "Coast 2"}])
    monkeypatch.setattr(nas, "stage_and_cast", cast)
    monkeypatch.setattr(stop_module, "_tv_entity", lambda: "media_player.example")
    monkeypatch.setattr(stop_module.PLAYER, "stop", AsyncMock(return_value={"status": "nothing_playing"}))
    stop = AsyncMock(return_value={"result": "stopped", "state": "idle"})
    monkeypatch.setattr(stop_module, "stop_tv_playback", stop)
    gate = LiveActionGuard(ConversationMode.ONE_ON_ONE)
    fixture = Fixture(monkeypatch, nas_module.Nas(), music_module.Music(), gate=gate)
    nas.clear_session()
    tv_session.reset_for_tests()
    try:
        gate.input_delta("瑞奇，播放海岸的影片", 0, 1000)
        await fixture.start()
        await fixture.call("nas", arguments='{"action":"play","place":"Coast"}')
        await fixture.done()
        assert fixture.outputs()[-1] == {
            "ok": True, "status": "casting", "title": "Coast 1", "top_folder": "Coast", "place": "Coast",
            "clips_left": 1,
        }
        assert tv_session.active()
        assert fixture.events[-1]["type"] == "response.create"
        gate.set_tv(tv_session.active(), preserve_action=fixture.bridge.busy)
        assert gate.caller_authorized()
        await fixture.response("response.created", response={"id": "r2"})
        await fixture.done(rid="r2")

        gate.finish_input()
        gate.input_delta("瑞奇，播下一段", 3000, 4000)
        await fixture.start("d2", "r3")
        await fixture.call("nas", "c2", "d2", arguments='{"action":"skip"}')
        await fixture.done("d2", "r3")
        assert fixture.outputs()[-1]["title"] == "Coast 2"
        assert fixture.outputs()[-1]["clips_left"] == 0
        assert cast.await_count == 2
        await fixture.response("response.created", "d2", response={"id": "r4"})
        await fixture.done("d2", "r4")

        gate.finish_input()
        gate.input_delta("瑞奇，停止", 6000, 7000)
        await fixture.start("d3", "r5")
        await fixture.call("music", "c3", "d3", arguments='{"action":"stop"}')
        await fixture.done("d3", "r5")
        await asyncio.wait_for(asyncio.gather(*fixture.bridge._tasks), timeout=2)
        stop.assert_awaited_once_with("media_player.example")
        assert fixture.outputs()[-1] == {"ok": True, "status": "stopped", "stopped": ["tv"]}
        assert not tv_session.active()
        gate.set_tv(tv_session.active(), preserve_action=fixture.bridge.busy)
        assert gate.caller_authorized()
        await fixture.response("response.created", "d3", response={"id": "r6"})
        await fixture.done("d3", "r6")
        assert not fixture.bridge.busy
    finally:
        await fixture.bridge.shutdown()
        nas.clear_session()
        tv_session.reset_for_tests()


def test_clock_uses_same_instant_for_both_zones(monkeypatch):
    """Local clock honors the instance timezone and reports invalid zones."""
    from datetime import datetime

    monkeypatch.setenv("HANOVA_TZ", "Asia/Taipei")
    reply = delegation._clock_result({"compare_timezone": "UTC"})
    local = datetime.fromisoformat(reply["time"])
    assert local.utcoffset().total_seconds() == 28800
    assert datetime.fromisoformat(reply["compare_time"]) == local
    assert "error" in delegation._clock_result({"timezone": "../unknown"})


@pytest.mark.asyncio
async def test_media_survives_friends_and_unrelated_delegations(monkeypatch):
    """An approved render outlives its voice turn and retains a separate completion channel."""
    from reachy_companion.live import media_work

    monkeypatch.setattr(media_work, "INLINE_SECONDS", 0.0)
    monkeypatch.setattr(delegation.settings, "tool_available", lambda name: True)
    gate = LiveActionGuard(ConversationMode.GROUP)
    picture = FakeTool("draw_picture", wait=asyncio.Event(), result={
        "ok": True, "status": "casting", "confirmed": True, "url": "private-test-image"
    })
    head = FakeTool("head")
    fixture = Fixture(monkeypatch, picture, head)
    fixture.bridge._claim = gate.claim
    gate.input_delta("瑞奇，畫一隻貓", 0, 500)
    await fixture.start()
    await fixture.call("draw_picture")
    await fixture.done()
    assert fixture.outputs()[-1]["status"] == "in_progress"
    assert fixture.bridge.media.busy
    gate.input_delta("朋友，停一下", 2000, 2500)
    await fixture.start("d2", "r2")
    await fixture.call("head", "c2", "d2")
    await fixture.done("d2", "r2")
    assert not head.calls and fixture.bridge.media.busy
    assert len(fixture.outputs()) == 1
    # The original response still owns its continuation while the picture runs.
    await fixture.response("response.created", response={"id": "r1-continued"})
    await fixture.done(rid="r1-continued")
    assert fixture.bridge.media.busy
    gate.input_delta("Richie, how is it going?", 4000, 4500)
    await fixture.start("d3", "r3")
    await fixture.call("media_task", "c3", "d3", '{"action":"status"}')
    await fixture.done("d3", "r3")
    assert fixture.outputs()[-1]["status"] == "in_progress"
    gate.input_delta("瑞奇，轉頭", 6000, 6800)
    await fixture.start("d4", "r4")
    await fixture.call("head", "c4", "d4")
    await fixture.done("d4", "r4")
    assert head.calls == [{}] and len(picture.calls) == 1
    picture.wait.set()
    await asyncio.wait_for(fixture.bridge.media._notify, 1)
    assert not fixture.bridge.media.busy
    assert fixture.events[-1]["type"] == "session.commentary.append"
    assert "圖片" in fixture.events[-1]["content"]
    assert "private-test-image" not in str(fixture.events)
    assert len(fixture.outputs()) == 3
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["cancel", "shutdown", "stop"])
async def test_media_single_flight_and_cancel(monkeypatch, end):
    """Second launches cannot replace or duplicate an in-flight task."""
    from reachy_companion.live import media_work

    monkeypatch.setattr(media_work, "INLINE_SECONDS", 0.0)
    monkeypatch.setattr(delegation.settings, "tool_available", lambda name: True)
    tool = FakeTool("draw_picture", wait=asyncio.Event())
    fixture = Fixture(monkeypatch, tool)
    for n in (1, 2):
        await fixture.start(f"d{n}", f"r{n}")
        await fixture.call("draw_picture", f"c{n}", f"d{n}")
        await fixture.done(f"d{n}", f"r{n}")
    assert len(tool.calls) == 1 and fixture.outputs()[-1]["duplicate_or_busy"]
    if end == "cancel":
        await fixture.start("d3", "r3")
        await fixture.call("media_task", "c3", "d3", '{"action":"cancel"}')
        await fixture.done("d3", "r3")
        assert fixture.outputs()[-1]["status"] == "local_work_stopped"
    if end == "stop":
        fixture.bridge.cancel()
    await fixture.bridge.shutdown()
    assert not fixture.bridge.busy
    assert not any(e["type"] == "session.commentary.append" for e in fixture.events)


@pytest.mark.asyncio
async def test_other_speech_cannot_revoke_accepted_request(monkeypatch):
    """Authorization binds to one delegation and still checks hard session restrictions."""
    gate = LiveActionGuard(ConversationMode.GROUP)
    tool = FakeTool("head", wait=asyncio.Event())
    fixture = Fixture(monkeypatch, tool)
    fixture.bridge._claim = gate.claim
    gate.input_delta("瑞奇，往左看", 0, 600)
    await fixture.start()
    await fixture.call("head")
    await fixture.done()
    gate.input_delta("等一下要吃什麼", 2200, 3400)
    assert not gate.caller_authorized()
    tool.wait.set()
    await asyncio.gather(*fixture.bridge._tasks)
    assert fixture.outputs() == [{"ok": True}]
    await fixture.start("d2", "r2")
    await fixture.call("head", "c2", "d2")
    await fixture.done("d2", "r2")
    assert len(tool.calls) == 1
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("speech", ["朋友，轉頭", "瑞奇"])
async def test_unclaimed_delegation_cannot_replace_accepted_work(monkeypatch, speech):
    """Unclaimed backend requests cannot supersede a running named request."""
    gate = LiveActionGuard(ConversationMode.GROUP)
    tool = FakeTool("head", wait=asyncio.Event())
    fixture = Fixture(monkeypatch, tool)
    fixture.bridge._claim = gate.claim
    gate.input_delta("瑞奇，往左看", 0, 600)
    await fixture.start()
    await fixture.call("head")
    await fixture.done()
    gate.input_delta(speech, 2200, 3400)
    await fixture.start("d2", "r2")
    await fixture.call("head", "c2", "d2")
    await fixture.done("d2", "r2")
    for kind in ("response.failed", "response.incomplete", "response.cancelled", "error"):
        await fixture.response(kind, "d2")
    await fixture.bridge.handle(
        {"type": "error", "delegation_id": "d2", "error": {"code": "responses_validation_failed"}}
    )
    assert fixture.bridge.busy and tool.calls == [{}]
    assert fixture.events == []

    tool.wait.set()
    await asyncio.gather(*fixture.bridge._tasks)
    assert fixture.outputs() == [{"ok": True}]
    assert fixture.events[0]["item"]["call_id"] == "c1"
    await fixture.response("response.created", response={"id": "r3"})
    await fixture.done(rid="r3")
    assert not fixture.bridge.busy

    gate.input_delta("瑞奇，往右看", 6000, 6800)
    # Replaying the rejected event must not consume this fresh name grant.
    await fixture.start("d2", "r2")
    assert not fixture.bridge.busy
    await fixture.start("d3", "r4")
    await fixture.call("head", "c3", "d3")
    await fixture.done("d3", "r4")
    assert fixture.outputs() == [{"ok": True}, {"ok": True}]
    assert len(tool.calls) == 2
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_idle_unclaimed_delegation_rejects_calls_without_reserving_busy(monkeypatch, caplog):
    """Idle calls can return an error and continue without an authorized reply."""
    caplog.set_level("INFO")
    tool = FakeTool("head")
    fixture = Fixture(monkeypatch, tool)
    fixture.bridge._claim = MagicMock(return_value=False)
    fixture.bridge._permit_reply = MagicMock()
    await fixture.start()
    assert not fixture.bridge.busy
    sending = asyncio.Event()

    async def delayed_send(event):
        await sending.wait()
        await fixture.send(event)

    fixture.bridge._send = delayed_send
    await fixture.call("head")
    await fixture.done()
    assert fixture.bridge._tasks and not fixture.bridge.busy
    sending.set()
    await asyncio.gather(*fixture.bridge._tasks)
    assert not fixture.bridge.busy
    assert len(fixture.outputs()) == 1 and "error" in fixture.outputs()[0]
    assert "叫瑞奇" not in fixture.outputs()[0]["error"]
    assert "admission=blocked" in caplog.text and "name=head result=blocked" in caplog.text
    assert fixture.events[-1]["type"] == "response.create"
    fixture.bridge._permit_reply.assert_not_called()
    assert not tool.calls

    # Even a delayed rejection of the old continuation cannot stop new work.
    rejected_command = fixture.events[-1]["event_id"]
    fixture.bridge._claim.return_value = True
    await fixture.start("d2", "r2")
    await fixture.bridge.handle(
        {"type": "error", "error": {"client_event_id": rejected_command, "code": "responses_validation_failed"}}
    )
    await fixture.call("head", "c2", "d2")
    await fixture.done("d2", "r2")
    assert fixture.outputs()[-1] == {"ok": True}
    assert tool.calls == [{}]
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_diagnostics_keep_model_input_and_tool_output_private(monkeypatch, caplog):
    """Log coarse outcomes only, even for arbitrary IDs, names, errors and arguments."""
    caplog.set_level("INFO")
    head = FakeTool("head", result={"ok": False, "error": "private-error", "status": "private-status"})
    fixture = Fixture(monkeypatch, head)
    await fixture.start()
    await fixture.call("head", call_id="private-id", arguments='{"question":"private-request"}')
    await fixture.call("private-name", call_id="second-id")
    await fixture.done()
    assert head.calls == [{"question": "private-request"}]
    assert "admission=accepted" in caplog.text
    assert "name=head result=error" in caplog.text
    assert "name=unavailable result=error" in caplog.text
    # A call refused before it runs names its gate, and nothing else (2027-01-02).
    assert caplog.text.count("Live tool refused reason=") == 1
    assert "Live tool refused reason=not_offered" in caplog.text
    assert "Live tool continuation sent" in caplog.text
    assert "private-" not in caplog.text
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_recovered_skip_deduplicates_late_model_call(monkeypatch):
    """A late delegation must never advance the same spoken request twice."""
    from reachy_companion.tools.nas import Nas

    monkeypatch.setattr(delegation.settings, "tool_available", lambda name: True)
    skip = AsyncMock(return_value={"ok": True, "status": "casting"})
    monkeypatch.setattr(Nas, "__call__", skip)
    fixture = Fixture(monkeypatch, Nas())
    await fixture.bridge.recover_skip()
    await fixture.bridge.recover_skip()
    await fixture.start()
    await fixture.call("nas", arguments='{"action":"skip"}')
    await fixture.done()
    assert fixture.outputs()[-1]["status"] == "already_submitted"
    assert skip.await_count == 1
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_an_action_that_reported_back_can_be_asked_for_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """A finished action is not in doubt, however the reply after it ends."""
    tool = FakeTool("head")
    fx = Fixture(monkeypatch, tool)
    await fx.start("d1", "r1")
    await fx.call("head", "c1", "d1")
    await fx.done("d1", "r1")
    assert fx.outputs() == [{"ok": True}]
    # The caller speaks again before the closing sentence has finished.
    await fx.start("d2", "r2")
    await fx.done("d2", "r2")

    await fx.start("d3", "r3")
    await fx.call("head", "c3", "d3")
    await fx.done("d3", "r3")

    assert len(tool.calls) == 2 and fx.outputs() == [{"ok": True}, {"ok": True}]
    await fx.bridge.shutdown()


@pytest.mark.asyncio
async def test_an_action_survives_a_cut_closing_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    """A closing sentence that is cut off does not put the finished action in doubt."""
    tool = FakeTool("head")
    fx = Fixture(monkeypatch, tool)
    await fx.start("d1", "r1")
    await fx.call("head", "c1", "d1")
    await fx.done("d1", "r1")
    await fx.response("response.created", "d1", response={"id": "r1b"})
    await fx.response("response.incomplete", "d1", response={"id": "r1b"})

    await fx.start("d2", "r2")
    await fx.call("head", "c2", "d2")
    await fx.done("d2", "r2")

    assert len(tool.calls) == 2 and fx.outputs()[1] == {"ok": True}
    await fx.bridge.shutdown()


@pytest.mark.asyncio
async def test_a_doubt_holds_for_the_request_that_heard_it_and_ends_with_the_next(monkeypatch: pytest.MonkeyPatch) -> None:
    """The backend cannot use the doubt up by retrying; a new request from the caller can."""
    tool = FakeTool("head", wait=asyncio.Event())
    fx = Fixture(monkeypatch, tool)
    await fx.start()
    await fx.call("head")
    await fx.done()
    fx.bridge.cancel()  # cut off mid-run: whether it happened is not known
    await asyncio.sleep(0)
    tool.wait.set()

    await fx.start("d2", "r2")
    await fx.call("head", "c2", "d2")
    await fx.done("d2", "r2")
    # The backend tries again by itself in the same request.
    await fx.response("response.created", "d2", response={"id": "r2b"})
    await fx.call("head", "c2b", "d2")
    await fx.done("d2", "r2b")
    assert len(tool.calls) == 1
    assert ["Prior execution" in output.get("error", "") for output in fx.outputs()] == [True, True]

    await fx.start("d3", "r3")
    await fx.call("head", "c3", "d3")
    await fx.done("d3", "r3")
    assert len(tool.calls) == 2 and fx.outputs()[-1] == {"ok": True}
    await fx.bridge.shutdown()


async def _ask_for_a_photo(fixture, monkeypatch):
    """Drive one caller request for a still through the bridge."""
    await fixture.bridge.handle({"type": "session.input_transcript.delta", "delta": "幫我拍一張照"})
    await fixture.start()
    await fixture.call("camera")
    await fixture.done()
    for _ in range(40):
        if not fixture.bridge.busy and fixture.outputs():
            break
        await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_a_still_larger_than_the_channel_is_reduced_before_it_is_sent(monkeypatch):
    """The data channel refuses a large event, so the picture is fitted to it first."""
    big = b"\xff\xd8" + b"a" * 90_000 + b"\xff\xd9"
    small = b"\xff\xd8small\xff\xd9"
    asked = []

    def shrink(jpeg, max_bytes):
        asked.append((jpeg, max_bytes))
        return small

    monkeypatch.setattr(delegation, "shrink_jpeg", shrink)
    fixture = Fixture(monkeypatch, FakeTool("camera", result={"b64_im": base64.b64encode(big).decode()}), camera_enabled=True)
    fixture.bridge._event_limit = lambda: 65536
    await _ask_for_a_photo(fixture, monkeypatch)

    images = [e["item"] for e in fixture.events if e.get("item", {}).get("type") == "message"]
    assert images[0]["content"][0]["image_url"] == "data:image/jpeg;base64," + base64.b64encode(small).decode()
    assert asked[0][0] == big and asked[0][1] * 4 // 3 + 1024 < 65536
    assert fixture.outputs() == [{"image_attached": True}]
    assert all(len(json.dumps(event)) < 65536 for event in fixture.events)
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_a_still_that_cannot_be_reduced_is_reported_and_not_sent(monkeypatch):
    """The backend hears that no picture came; nothing oversized goes out."""
    big = b"\xff\xd8" + b"a" * 90_000 + b"\xff\xd9"
    monkeypatch.setattr(delegation, "shrink_jpeg", lambda jpeg, max_bytes: None)
    fixture = Fixture(monkeypatch, FakeTool("camera", result={"b64_im": base64.b64encode(big).decode()}), camera_enabled=True)
    fixture.bridge._event_limit = lambda: 65536
    await _ask_for_a_photo(fixture, monkeypatch)

    assert not [e for e in fixture.events if e.get("item", {}).get("type") == "message"]
    assert "too large" in fixture.outputs()[0]["error"]
    assert fixture.events[-1]["type"] == "response.create"
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_a_refused_result_is_reported_so_the_request_is_not_left_waiting(monkeypatch, caplog):
    """Robot, 2026-12-31: a refused picture left the backend waiting and Reachy silent."""
    jpeg = base64.b64encode(b"\xff\xd8abc\xff\xd9").decode()
    fixture = Fixture(monkeypatch, FakeTool("camera", result={"b64_im": jpeg}), camera_enabled=True)
    permitted = []
    fixture.bridge._permit_reply = lambda: permitted.append(True)
    sent = fixture.send

    async def refuse_pictures(event):
        if event.get("item", {}).get("type") == "message":
            raise RuntimeError("Live data channel refused an event of 250000 bytes, limit 65536 (Error)")
        await sent(event)

    fixture.bridge._send = refuse_pictures
    with caplog.at_level("WARNING"):
        await _ask_for_a_photo(fixture, monkeypatch)

    assert "refused an event of 250000 bytes, limit 65536" in caplog.text
    assert "could not be delivered" in fixture.outputs()[0]["error"]
    assert fixture.events[-1]["type"] == "response.create" and permitted
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_a_dead_channel_ends_the_request_without_a_second_failure(monkeypatch):
    """When nothing can be sent at all, the request ends and the bridge is free again."""
    fixture = Fixture(monkeypatch, FakeTool("head"))

    async def dead(event):
        raise RuntimeError("Live data channel unavailable")

    fixture.bridge._send = dead
    await fixture.start()
    await fixture.call("head")
    await fixture.done()
    for _ in range(20):
        await asyncio.sleep(0.01)

    assert not fixture.bridge.busy and fixture.events == []
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_a_tool_output_longer_than_the_channel_is_replaced_by_a_short_error(monkeypatch):
    """A long listing cannot take the session down either."""
    fixture = Fixture(monkeypatch, FakeTool("head", result={"rows": "x" * 70_000}))
    fixture.bridge._event_limit = lambda: 65536
    await fixture.start()
    await fixture.call("head")
    await fixture.done()
    for _ in range(20):
        await asyncio.sleep(0.01)

    assert "too long" in fixture.outputs()[0]["error"]
    await fixture.bridge.shutdown()


class ConfirmTool(FakeTool):
    """A gated tool: the first call asks, `confirm` acts."""

    def __init__(self, name):
        """Accept the one argument a confirming call carries."""
        super().__init__(name)
        self.parameters_schema = {"type": "object", "properties": {"confirm": {"type": "boolean"}}}

    async def __call__(self, deps, **kwargs):
        """Ask on the first call and act on the confirming one."""
        self.calls.append(kwargs)
        return {"ok": True, "status": "sent"} if kwargs.get("confirm") else {"status": "needs_confirmation"}


@pytest.mark.asyncio
async def test_email_yes_must_come_in_a_later_delegation(monkeypatch):
    """The backend cannot answer its own read-back; the caller's next request can (D-070)."""
    monkeypatch.setattr(delegation.settings, "tool_available", lambda name: True)
    tool = ConfirmTool("email_send")
    fixture = Fixture(monkeypatch, tool)
    await fixture.start()
    await fixture.call("email_send", "c1")
    await fixture.call("email_send", "c2", arguments='{"confirm":true}')
    await fixture.done()
    asked, refused = fixture.outputs()
    assert asked == {"status": "needs_confirmation"} and "未執行" in refused["error"]
    assert tool.calls == [{}]
    await fixture.response("response.created", response={"id": "r1b"})
    await fixture.done(rid="r1b")
    fixture.events.clear()
    await fixture.start("d2", "r2")
    await fixture.call("email_send", "c3", "d2", arguments='{"confirm":true}')
    await fixture.done("d2", "r2")
    assert fixture.outputs() == [{"ok": True, "status": "sent"}]
    assert tool.calls == [{}, {"confirm": True}]
    # The yes is spent: a second confirm has no read-back behind it.
    await fixture.response("response.created", "d2", response={"id": "r2b"})
    await fixture.done("d2", "r2b")
    fixture.events.clear()
    await fixture.start("d3", "r3")
    await fixture.call("email_send", "c4", "d3", arguments='{"confirm":true}')
    await fixture.done("d3", "r3")
    assert "未執行" in fixture.outputs()[0]["error"] and len(tool.calls) == 2
    await fixture.bridge.shutdown()


@pytest.mark.asyncio
async def test_one_recall_per_delegation(monkeypatch, tmp_path):
    """The backend cannot walk through the store within one request."""
    add_memory_fact(tmp_path, "養了一隻狗叫麻糬")
    fixture = Fixture(monkeypatch, FakeTool("memory"), instance_path=tmp_path)
    await fixture.start()
    await fixture.call("recall", "c1", arguments='{"query": "狗叫"}')
    await fixture.call("recall", "c2", arguments='{"query": "麻糬"}')
    await fixture.done()
    await asyncio.gather(*fixture.bridge._tasks)
    first, second = fixture.outputs()
    assert first == {"memories": ["養了一隻狗叫麻糬"]}
    assert "error" in second


def _sleep_fixture(monkeypatch, request, **deps_kwargs):
    deps_kwargs.setdefault("go_to_sleep", MagicMock())
    tool = FakeTool("go_to_sleep", result={"status": "sleeping_soon"})
    fixture = Fixture(monkeypatch, tool, **deps_kwargs)
    fixture.bridge._request = lambda: request
    fixture.bridge._permit_reply = MagicMock()
    return fixture, tool


@pytest.mark.asyncio
@pytest.mark.parametrize("request_text", ["去睡覺。", "你可以去睡覺了", "瑞奇，睡覺", "晚安，去睡吧。", "Go to sleep now."])
async def test_a_plain_sleep_request_left_without_the_tool_is_carried_out(monkeypatch, request_text):
    """D-072: the backend answered in words only, twice in a row, on the robot."""
    fixture, tool = _sleep_fixture(monkeypatch, request_text)
    await fixture.start()
    await fixture.done()
    assert tool.calls == [{}]
    assert fixture.bridge.farewell_requested is True
    fixture.bridge._permit_reply.assert_called()
    (note,) = [e for e in fixture.events if e["type"] == "session.instructions.append"]
    assert note["delegation_id"] is None and "道別" in note["content"]


@pytest.mark.asyncio
async def test_a_failed_backend_response_to_a_sleep_request_still_sleeps(monkeypatch):
    """A backend error is no reason to stay awake."""
    fixture, tool = _sleep_fixture(monkeypatch, "去睡覺")
    await fixture.start()
    await fixture.response("response.failed", response={"id": "r1"})
    for _ in range(6):
        await asyncio.sleep(0)
    assert tool.calls == [{}] and fixture.bridge.farewell_requested is True


@pytest.mark.asyncio
@pytest.mark.parametrize("request_text", ["我要去睡覺了", "妹妹，去睡覺", "你幾點睡覺", "晚安", "不要睡覺", ""])
async def test_other_talk_about_sleep_is_left_to_the_model(monkeypatch, request_text):
    """Only the whole sentence being the request counts; somebody else's bedtime does not."""
    fixture, tool = _sleep_fixture(monkeypatch, request_text)
    await fixture.start()
    await fixture.done()
    assert tool.calls == [] and fixture.bridge.farewell_requested is False
    assert not [e for e in fixture.events if e["type"] == "session.instructions.append"]


@pytest.mark.asyncio
async def test_sleep_recovery_needs_an_admitted_request_and_the_tool(monkeypatch):
    """A refused hand-over, or a runtime that cannot sleep, recovers nothing."""
    fixture, tool = _sleep_fixture(monkeypatch, "去睡覺")
    fixture.allowed = False
    await fixture.start()
    await fixture.done()
    assert tool.calls == []
    fixture, tool = _sleep_fixture(monkeypatch, "去睡覺", go_to_sleep=None)
    await fixture.start()
    await fixture.done()
    assert tool.calls == []


@pytest.mark.asyncio
async def test_the_ordinary_sleep_path_is_not_run_twice(monkeypatch):
    """The words after the tool result complete a response with no call: that is not a miss."""
    fixture, tool = _sleep_fixture(monkeypatch, "去睡覺")
    await fixture.start()
    await fixture.call("go_to_sleep")
    await fixture.done()
    assert tool.calls == [{}]
    await fixture.response("response.created", response={"id": "r2"})
    await fixture.done(rid="r2")
    assert tool.calls == [{}]
    assert not [e for e in fixture.events if e["type"] == "session.instructions.append"]
