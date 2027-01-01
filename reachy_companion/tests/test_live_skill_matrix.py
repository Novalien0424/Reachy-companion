"""Offline wire-to-tool checks using the locked profile and synthetic external I/O."""

from __future__ import annotations
import json
import base64
import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import numpy as np
import pytest
import pytest_asyncio

from reachy_companion.live import delegation
from reachy_companion.hanova import nas, settings, ha_client
from reachy_companion.memory import list_memory_facts
from reachy_companion.conversation_mode import ConversationMode


WEB = "pollen_robotics_reachy_mini_search_tool__search_web"
CLOCK = "pollen_robotics_reachy_mini_time_tool__get_time"
JPEG = b"\xff\xd8synthetic\xff\xd9"


def _mod(name):
    return importlib.import_module(f"reachy_companion.tools.{name}")


class Session:
    """A synthetic caller and the real Live bridge."""

    def __init__(self, core, tmp_path):
        """Supply local dependencies without contacting a robot."""
        self.mode = ConversationMode.ONE_ON_ONE
        self.sharing = False
        self.events = []
        self.sequence = 0
        self.claim = MagicMock(return_value=True)
        robot = MagicMock()
        robot.get_current_head_pose.return_value = np.eye(4)
        robot.get_current_joint_positions.return_value = ([0.0] * 7, [0.0, 0.0])
        robot.media.get_frame_jpeg.return_value = JPEG
        robot.media.get_frame.return_value = np.zeros((2, 2, 3), dtype=np.uint8)
        self.deps = core.ToolDependencies(
            robot,
            MagicMock(),
            instance_path=tmp_path,
            camera_enabled=True,
            motion_duration_s=0.0,
            face_recognizer=MagicMock(),
            set_conversation_mode=AsyncMock(side_effect=self.switch),
            go_to_sleep=MagicMock(),
            begin_sleep=MagicMock(side_effect=self.begin_sleep),
        )
        self.bridge = delegation.LiveDelegation(
            self.deps,
            self.send,
            lambda: True,
            lambda: self.mode,
            lambda: self.sharing,
            claim=self.claim,
        )
        self.refresh()

    async def switch(self, mode):
        """Apply a simulated handler mode switch."""
        self.mode = ConversationMode(mode)
        self.refresh()
        return {"ok": True, "status": "mode_set", "mode": mode}

    def refresh(self):
        """Read the actual configured tool schemas."""
        self.specs = {spec["name"]: spec for spec in self.bridge.config()["responses"]["tools"]}

    def begin_sleep(self):
        """Simulate the handler muting the microphone."""
        self.deps.sleep_requested = True

    async def send(self, event):
        """Capture outgoing protocol events."""
        self.events.append(event)

    async def invoke(self, name, args, transcript=None):
        """Send a complete function call and assert exactly one response continuation."""
        self.sequence += 1
        did, rid, cid = (f"{prefix}{self.sequence}" for prefix in ("d", "r", "c"))
        if transcript is not None:
            await self.bridge.handle({"type": "session.input_transcript.delta", "delta": transcript})
        self.events.clear()
        await self.bridge.handle(
            {
                "type": "session.delegation.created",
                "delegation": {"target": "responses", "id": did, "response_id": rid},
            }
        )

        async def event(kind, **fields):
            await self.bridge.handle(
                {"type": "response.event", "delegation_id": did, "event": {"type": kind, **fields}}
            )

        await event("response.created", response={"id": rid})
        await event(
            "response.output_item.done",
            item={
                "type": "function_call",
                "name": name,
                "call_id": cid,
                "arguments": json.dumps(args),
            },
        )
        await event("response.completed", response={"id": rid})
        await asyncio.wait_for(asyncio.gather(*self.bridge._tasks), timeout=3)
        outputs = [e["item"] for e in self.events if e.get("item", {}).get("type") == "function_call_output"]
        assert len(outputs) == 1 and outputs[0]["call_id"] == cid
        assert self.events[-1]["type"] == "response.create"
        assert sum(e["type"] == "response.create" for e in self.events) == 1
        result = json.loads(outputs[0]["output"])
        await event("response.created", response={"id": rid + "-continued"})
        await event("response.completed", response={"id": rid + "-continued"})
        assert not self.bridge.busy
        return result


@pytest_asyncio.fixture
async def session(monkeypatch, tmp_path):
    """Load the locked-profile registry using an isolated instance and fake remote clients."""
    core = _mod("core_tools")
    for attr, value in (
        ("_TOOLS_SIGNATURE", None),
        ("_TOOLS_INSTANCE_PATH", tmp_path),
        ("ALL_TOOLS", {}),
        ("EXTRA_TOOLS", {}),
        ("_LOADED_TOOL_CLASS_CACHE", {}),
        ("_LOADED_REMOTE_TOOL_CACHE", {}),
    ):
        monkeypatch.setattr(core, attr, value)
    monkeypatch.setattr(core.config, "AUTOLOAD_EXTERNAL_TOOLS", False)
    monkeypatch.setenv("HA_ENTITIES", '{"test lamp":"light.test_lamp"}')
    monkeypatch.setattr(settings, "ha_url", lambda: "http://ha.invalid")
    monkeypatch.setattr(settings, "ha_token", lambda: "test-only")
    monkeypatch.setattr(settings, "tool_status", lambda name: (True, ""))
    monkeypatch.setattr(settings, "media_dir_override", lambda: None)
    monkeypatch.setenv("FACE_GREETING_FACTS", "2")
    clients = {}

    def build_client(alias, *args, **kwargs):
        client = clients[alias] = SimpleNamespace(call_tool=AsyncMock())
        return client

    monkeypatch.setattr(core, "build_remote_client", build_client)
    core.initialize_tools(instance_path=tmp_path, force=True)
    monkeypatch.setattr(delegation, "get_tools", core.get_tools)
    monkeypatch.setattr(_mod("move_head"), "MOVE_HEAD_HOLD_S", 0.0)
    monkeypatch.setattr(_mod("look_around"), "LOOK_AROUND_SETTLE_S", 0.0)
    library = MagicMock()
    library.list_moves.return_value = ["laughing2"]
    monkeypatch.setattr(_mod("play_emotion"), "RecordedMoves", MagicMock(return_value=library))
    harness = Session(core, tmp_path)
    harness.clients = clients
    try:
        yield harness
    finally:
        await harness.bridge.shutdown()
        nas.clear_session()


@pytest.mark.asyncio
async def test_real_config_and_invalid_arguments(session):
    """Each advertised tool rejects unknown arguments and continues the response."""
    names = {
        "camera",
        "look_around",
        "play_emotion",
        "dance",
        "head",
        "face",
        "memory",
        "recall",
        "home_control",
        "music",
        WEB,
        CLOCK,
        "set_conversation_mode",
        "go_to_sleep",
        "youtube",
        "nas",
        "draw_picture",
        "drive",
        "email_send",
        "media_task",
    }
    assert set(session.specs) == names
    for name in sorted(names - {"media_task"}):
        assert "permitted schema" in (await session.invoke(name, {"unexpected": True}))["error"], name
    assert "error" in await session.invoke("media_task", {"action": "invalid"})
    for name, args in (
        ("face", {"action": "forget", "name": "Test"}),
        ("drive", {"action": "delete", "file_id": "test-id"}),
        ("home_control", {"action": "turn_on", "target": "not-allowed"}),
        ("set_conversation_mode", {"mode": "invalid"}),
        ("dance", {"action": "play", "repeat": "2"}),
        (WEB, {"query": "test", "max_results": 11}),
    ):
        assert "permitted schema" in (await session.invoke(name, args))["error"]
    for name in ("wait_for_user", "summarize_conversation"):
        assert "error" in await session.invoke(name, {})
    # A yes nobody was asked for, and an enrolment nobody asked for, do nothing.
    for name, args in (
        ("email_send", {"confirm": True}),
        ("drive", {"action": "trash", "confirm": True}),
        ("drive", {"action": "upload", "confirm": True}),
        ("face", {"action": "remember", "name": "Test"}),
    ):
        assert "未執行" in (await session.invoke(name, args))["error"], name
    session.deps.face_recognizer.enroll.assert_not_called()
    session.deps.reachy_mini.media.get_frame_jpeg.assert_not_called()
    session.deps.movement_manager.queue_move.assert_not_called()
    assert session.claim.call_count == session.sequence


@pytest.mark.asyncio
async def test_camera_and_look_around(session):
    """One authorized JPEG travels separately from the actual camera tool result."""
    args = {"question": "what is there?"}
    assert "error" in await session.invoke("camera", args)
    assert await session.invoke("camera", args, "幫我拍一張照") == {"image_attached": True}
    image = session.events[0]["item"]["content"][0]
    assert image["image_url"] == "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
    result = await session.invoke("look_around", {"direction": "left", **args}, "看看左邊有什麼")
    assert result == {"image_attached": True, "direction_requested": "left", **args}
    manager = session.deps.movement_manager
    manager.clear_move_queue.assert_called_once()
    manager.queue_move.assert_called_once()
    manager.suspend_head_tracking.assert_called_once_with("look_around")
    manager.restore_head_tracking.assert_called_once_with("look_around")
    assert "error" in await session.invoke("look_around", {"direction": "right"})
    assert session.deps.reachy_mini.media.get_frame_jpeg.call_count == 2


@pytest.mark.asyncio
async def test_a_still_when_live_acted_before_the_caption(session):
    """The handler's empty request falls back to the caption, and streaming needs no words (D-070)."""
    args = {"question": "what is there?"}
    session.bridge._request = lambda: ""  # what the handler hands over before the caption lands
    assert await session.invoke("camera", args, "幫我拍一張照") == {"image_attached": True}
    assert "error" in await session.invoke("camera", args)
    session.sharing = True
    session.refresh()
    assert "explicitly requested by the caller" not in session.bridge._available_spec(
        delegation.get_tools()["camera"]
    )["description"]
    assert await session.invoke("camera", args) == {"image_attached": True}
    assert (await session.invoke("look_around", {"direction": "left", **args}))["image_attached"] is True
    assert session.deps.reachy_mini.media.get_frame_jpeg.call_count == 3


@pytest.mark.asyncio
async def test_face_recognition(session):
    """The local recognizer result preserves its identity envelope and includes no image."""
    recognizer = session.deps.face_recognizer
    recognizer.identify.return_value.as_dict.return_value = {"status": "recognized", "name": "Test Person"}
    result = await session.invoke("face", {"action": "identify"}, "你認得我嗎")
    assert result["status"] == "recognized" and result["name"] == "Test Person"
    assert result["require_repeat_verbatim"] is True and result["response_text"] == "Test Person"
    assert result["known_facts"] == [] and session.deps.current_person == "Test Person"
    recognizer.identify.assert_called_once()
    assert all(e.get("item", {}).get("type") != "message" for e in session.events)
    # D-070: the household robot streams its camera all visit, and faces still work.
    session.sharing = True
    session.refresh()
    assert session.specs["face"]["parameters"]["properties"]["action"]["enum"] == ["identify", "remember"]
    assert (await session.invoke("face", {"action": "identify"}))["status"] == "recognized"
    assert recognizer.identify.call_count == 2


@pytest.mark.asyncio
async def test_face_enrolment_needs_the_callers_words(session, monkeypatch):
    """`remember` runs on the local recognizer once the caller asked to be remembered (D-070)."""
    monkeypatch.setattr(_mod("remember_face"), "save_snapshot", MagicMock())
    recognizer = session.deps.face_recognizer
    record = SimpleNamespace(id="rec-1", name="小明", embeddings=[1, 2, 3])
    recognizer.enroll.return_value = (record, MagicMock())
    args = {"action": "remember", "name": "小明"}
    assert "未執行" in (await session.invoke("face", args, "今天天氣怎麼樣"))["error"]
    recognizer.enroll.assert_not_called()
    assert await session.invoke("face", args, "我是小明，記住我的臉") == {"status": "saved", "name": "小明", "samples": 3}
    assert recognizer.enroll.call_count == 3 and recognizer.enroll.call_args.args[1] == "小明"
    # One request enrols one person: the window closed with the save.
    assert "未執行" in (await session.invoke("face", args))["error"]
    # The name can arrive in the next sentence, which has no enrolment word in it.
    await session.bridge.handle({"type": "session.input_transcript.delta", "delta": "以後要認得我喔"})
    assert (await session.invoke("face", args, "我叫小明"))["status"] == "saved"


@pytest.mark.asyncio
async def test_body_actions(session):
    """Real head, dance and emotion tools reach the movement manager."""
    manager = session.deps.movement_manager
    assert await session.invoke("head", {"action": "turn", "direction": "up"}) == {
        "status": "move_queued",
        "direction_requested": "up",
    }
    assert manager.queue_move.call_args.args[0].target_head_pose.shape == (4, 4)
    assert (await session.invoke("head", {"action": "follow"}))["head_tracking"] is True
    assert (await session.invoke("head", {"action": "stop_following"}))["head_tracking"] is False
    manager.set_head_tracking.assert_has_calls([call(True), call(False)])
    move = session.specs["dance"]["parameters"]["properties"]["move"]["enum"][0]
    assert await session.invoke("dance", {"action": "play", "move": move, "repeat": 2}) == {
        "status": "queued",
        "move": move,
        "repeat": 2,
    }
    assert await session.invoke("play_emotion", {"emotion": "happy"}) == {"status": "queued", "emotion": "laughing2"}
    assert manager.queue_move.call_count == 4
    assert await session.invoke("dance", {"action": "stop"}) == {
        "status": "stop_queued",
        "stopped": ["dance", "emotion"],
    }
    assert manager.clear_move_queue.call_count == 2


@pytest.mark.asyncio
async def test_memory(session):
    """The real memory family writes only the temporary test instance."""
    fact = "Enjoys synthetic puzzle games"
    assert (await session.invoke("memory", {"action": "save", "fact": fact}))["saved"] == fact
    assert [f.text for f in list_memory_facts(session.deps.instance_path)] == [fact]
    assert (await session.invoke("memory", {"action": "forget", "query": "synthetic puzzle"}))["removed"] == fact
    assert list_memory_facts(session.deps.instance_path) == []


@pytest.mark.asyncio
async def test_home_control_and_drive(session, monkeypatch):
    """HA control reads back the allowed device and Drive lists only the requested folder."""
    read = AsyncMock(side_effect=[{"ok": True, "result": {"state": s}} for s in ("off", "on")])
    service = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(ha_client, "ha_get_state", read)
    monkeypatch.setattr(ha_client, "ha_call_service", service)
    assert await session.invoke("home_control", {"action": "turn_on", "target": "test lamp"}) == {
        "ok": True,
        "action": "turn_on",
        "target": "test lamp",
        "state": "on",
    }
    service.assert_awaited_once_with("light", "turn_on", {"entity_id": "light.test_lamp"}, timeout_s=20.0)
    assert read.await_count == 2
    monkeypatch.setattr(settings, "drive_parent_id", lambda: "test-folder")
    files = MagicMock(return_value=[{"id": "synthetic-id", "name": "test.txt", "mimeType": "text/plain"}])
    monkeypatch.setattr(_mod("drive_list").gdrive, "list_files", files)
    result = await session.invoke("drive", {"action": "list", "limit": 2})
    assert result["ok"] is True and result["count"] == 1 and result["files"][0]["name"] == "test.txt"
    files.assert_called_once_with("test-folder", 2, False)


@pytest.mark.asyncio
async def test_music_and_media_status(session, monkeypatch):
    """Real audio family dispatch through Live to a fake download and speaker."""
    play, stop = _mod("play_music"), _mod("stop_music")
    monkeypatch.setattr(stop, "_tv_entity", lambda: "")
    search = MagicMock(return_value={"ok": True, "id": "track", "title": "Test track"})
    monkeypatch.setattr(play.ytdlp, "search", search)
    path = session.deps.instance_path / "sample.m4a"
    download = MagicMock(return_value={"ok": True, "path": str(path)})
    monkeypatch.setattr(play.ytdlp, "download_audio", download)
    player = SimpleNamespace(
        play=AsyncMock(return_value={"ok": True, "status": "playing", "title": "Test track"}),
        pause_by_user=AsyncMock(return_value={"status": "paused"}),
        resume_by_user=AsyncMock(return_value={"status": "resumed"}),
        stop=AsyncMock(return_value={"status": "stopped"}),
    )
    monkeypatch.setattr(play, "PLAYER", player)
    monkeypatch.setattr(stop, "PLAYER", player)
    assert await session.invoke("music", {"action": "play", "query": "Test track"}) == {
        "ok": True,
        "status": "playing",
        "title": "Test track",
    }
    search.assert_called_once_with("Test track", 900)
    assert download.call_args.kwargs == {"transcode_mp3": False}
    player.play.assert_awaited_once_with(session.deps, video_id="track", title="Test track", source_path=path)
    assert (await session.invoke("media_task", {"action": "status"}))["status"] == "playing"
    for action, status in (("pause", "paused"), ("resume", "resumed"), ("stop", "stopped")):
        assert await session.invoke("music", {"action": action}) == {"ok": True, "status": status, status: ["speaker"]}
    for method in (player.pause_by_user, player.resume_by_user, player.stop):
        method.assert_awaited_once_with(session.deps)


@pytest.mark.asyncio
async def test_youtube_on_the_robots_speaker_goes_to_music(session, monkeypatch):
    """Naming the speaker sends a YouTube request to music; nothing is cast (D-070)."""
    video, play = _mod("play_video"), _mod("play_music")
    cast = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(video, "ha_run_script", cast)
    monkeypatch.setattr(video, "home_state", AsyncMock(return_value=video.HOME))
    search = MagicMock(return_value={"ok": True, "id": "track", "title": "Test track"})
    monkeypatch.setattr(video.ytdlp, "search", search)
    for words in ("用你的喇叭播 YouTube 的周杰倫", "YouTube 找周杰倫，不要用電視", "play it on your own speaker"):
        result = await session.invoke("youtube", {"query": "周杰倫"}, words)
        assert result["ok"] is False and "music" in result["error"], words
    search.assert_not_called()
    cast.assert_not_awaited()
    assert not session.bridge.media.busy
    path = session.deps.instance_path / "sample.m4a"
    monkeypatch.setattr(play.ytdlp, "download_audio", MagicMock(return_value={"ok": True, "path": str(path)}))
    player = SimpleNamespace(play=AsyncMock(return_value={"ok": True, "status": "playing", "title": "Test track"}))
    monkeypatch.setattr(play, "PLAYER", player)
    result = await session.invoke("music", {"action": "play", "query": "周杰倫"}, "用你的喇叭播 YouTube 的周杰倫")
    assert result["status"] == "playing"
    player.play.assert_awaited_once()


@pytest.mark.asyncio
async def test_email_and_drive_writes_wait_for_a_later_yes(session, monkeypatch):
    """The real gated tools read back first and act only on a yes in a later request (D-070)."""
    mail, trash = _mod("email_send"), _mod("drive_trash")
    send = MagicMock()
    monkeypatch.setattr(mail.gmail_smtp, "send_mail", send)
    envelope = {"to": "friend@example.com", "subject": "Hello", "body": "See you at six."}
    asked = await session.invoke("email_send", envelope, "幫我寄信")
    assert asked["status"] == "needs_confirmation" and "friend@example.com" in asked["response_text"]
    send.assert_not_called()
    sent = await session.invoke("email_send", {"confirm": True}, "好，寄出")
    assert sent.get("ok") is True
    send.assert_called_once()
    assert "See you at six." in [*send.call_args.args, *send.call_args.kwargs.values()]
    monkeypatch.setattr(trash.gdrive, "get_file", MagicMock(return_value={"id": "f1", "name": "old.txt"}))
    remove = MagicMock(return_value={"id": "f1"})
    monkeypatch.setattr(trash.gdrive, "set_trashed", remove)
    asked = await session.invoke("drive", {"action": "trash", "file_id": "f1"}, "把 old.txt 丟掉")
    assert asked["status"] == "needs_confirmation" and "old.txt" in asked["summary"]
    remove.assert_not_called()
    assert (await session.invoke("drive", {"action": "trash", "confirm": True}, "對")).get("ok") is True
    remove.assert_called_once_with("f1", True)


@pytest.mark.asyncio
async def test_web_and_time(session):
    """Bundled web schema uses the MCP adapter, whereas time resolves locally."""
    web = session.clients["pollen_robotics_reachy_mini_search_tool"].call_tool
    web.return_value = {"structured_content": {"results": [{"title": "Test", "url": "https://example.invalid"}]}}
    assert await session.invoke(WEB, {"query": "synthetic weather", "max_results": 1}) == web.return_value
    web.assert_awaited_once()
    assert web.call_args.args[1] == {"query": "synthetic weather", "max_results": 1}
    result = await session.invoke(CLOCK, {"timezone": "Asia/Taipei", "compare_timezone": "UTC"})
    assert result["timezone"] == "Asia/Taipei" and result["compare_timezone"] == "UTC"
    assert "error" in await session.invoke(CLOCK, {"timezone": "Test/Invalid"})
    session.clients["pollen_robotics_reachy_mini_time_tool"].call_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_modes_record_summary_and_sleep(session, monkeypatch):
    """Real mode, summary and sleep tools return valid continuations after handler changes."""
    assert (await session.invoke("set_conversation_mode", {"mode": "group"}))["mode"] == "group"
    assert (await session.invoke("set_conversation_mode", {"mode": "record"}))["mode"] == "record"
    assert set(session.specs) == {"set_conversation_mode", "go_to_sleep", "summarize_conversation"}
    assert "error" in await session.invoke("summarize_conversation", {"unexpected": True})
    assert "error" in await session.invoke("head", {"action": "follow"})
    session.deps.record_log.append(("user", "Synthetic note", 1.0))
    summary = AsyncMock(return_value="Synthetic summary")
    monkeypatch.setattr(_mod("summarize_conversation"), "summarize_record_log", summary)
    assert await session.invoke("summarize_conversation", {}) == {
        "summary_text": "Synthetic summary",
        "speak_verbatim": True,
        "lines": 1,
    }
    summary.assert_awaited_once_with(session.deps, client=None)
    assert (await session.invoke("set_conversation_mode", {"mode": "one_on_one"}))["mode"] == "one_on_one"
    assert "head" in session.specs and "summarize_conversation" not in session.specs
    result = await session.invoke("go_to_sleep", {})
    assert result["status"] == "sleeping_soon" and result["farewell_context"]["listening_stopped"] is True
    assert session.bridge.farewell_requested
    session.deps.begin_sleep.assert_called_once()
    session.deps.go_to_sleep.assert_not_called()  # The handler owns the post-farewell pose.


@pytest.mark.asyncio
async def test_live_recall_is_targeted_bounded_and_read_only(session):
    """A lookup is ranked and bounded, and never the whole store."""
    from reachy_companion.memory import add_memory_fact, list_memory_facts

    trips = [f"旅行時帶{item}" for item in ("帳篷", "相機", "背包", "雨衣", "水壺")]
    for fact in ["unrelated", *trips, "長" * 200 + "露營"]:
        add_memory_fact(session.deps.instance_path, fact)
    before = list_memory_facts(session.deps.instance_path)
    assert "旅行時" not in json.dumps(session.bridge.config(), ensure_ascii=False)
    session.bridge._request = lambda: "你還記得我們出去玩的事嗎？"
    # The query need not be quoted from the question.
    result = await session.invoke("recall", {"query": "旅行 相機"})
    assert result["memories"][0] == "旅行時帶相機" and len(result["memories"]) == 4
    assert "unrelated" not in result["memories"]
    (long,) = (await session.invoke("recall", {"query": "露營 長長"}))["memories"]
    assert len(long) == 160
    missed = await session.invoke("recall", {"query": "鋼琴"})
    assert missed["memories"] == [] and "不記得" in missed["note"]
    for query in ("上次", " ", "？？"):
        assert "error" in await session.invoke("recall", {"query": query})
    session.mode = ConversationMode.RECORD
    session.refresh()
    assert "recall" not in session.specs
    assert list_memory_facts(session.deps.instance_path) == before


@pytest.mark.asyncio
async def test_live_recall_before_the_caption_arrives(session):
    """The caller's words are not checked: a memory question need not hold a memory word (D-072)."""
    from reachy_companion.memory import add_memory_fact

    add_memory_fact(session.deps.instance_path, "養了一隻狗叫麻糬")
    session.bridge._request = lambda: ""
    assert (await session.invoke("recall", {"query": "狗叫"}))["memories"] == ["養了一隻狗叫麻糬"]
    assert "memories" in await session.invoke("recall", {"query": "狗叫"}, transcript="我的狗叫什麼？")


@pytest.mark.asyncio
async def test_live_recall_reads_a_persons_facts_only_while_recognized(session):
    """Per-person facts stay out until the robot itself recognizes that person."""
    from reachy_companion.memory import add_memory_fact
    from reachy_companion.people import add_person_fact

    path = session.deps.instance_path
    add_memory_fact(path, "家裡常去海邊")
    add_person_fact(path, "小諾", "小諾喜歡海邊衝浪")
    add_person_fact(path, "雲霓", "雲霓怕海邊的水母")
    session.bridge._request = lambda: "你記得海邊的事嗎"
    assert (await session.invoke("recall", {"query": "海邊"}))["memories"] == ["家裡常去海邊"]
    session.deps.current_person = "小諾"
    assert set((await session.invoke("recall", {"query": "海邊"}))["memories"]) == {"家裡常去海邊", "小諾喜歡海邊衝浪"}
