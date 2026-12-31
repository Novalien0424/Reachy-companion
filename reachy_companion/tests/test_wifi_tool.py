"""The Wi-Fi tool end to end: camera burst, confirmation, save and switch (D-064).

The Live cases drive the real bridge and the locked-profile registry; the
network manager is `test_wifi_profiles.FakeNetworkManager` and no command runs.
"""

from __future__ import annotations
import json
import time
import base64
import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import numpy as np
import pytest
from test_wifi_scan import blurred, qr_frame
from test_wifi_profiles import SUDO, FakeNetworkManager
from test_live_skill_matrix import session  # noqa: F401

from reachy_companion import wifi_scan, wifi_profiles
from reachy_companion.live import handler as live
from reachy_companion.hanova.confirm import GATE
from reachy_companion.conversation_mode import ConversationMode


SECRET = "s3cret-Passw0rd"
QR_TEXT = f"WIFI:T:WPA;S:Phone;P:{SECRET};;"
ASK = "幫我記住這個 Wi-Fi"
JPEG = b"\xff\xd8best-photo\xff\xd9"
PHONE_ROW = {"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""}


def _mod(name: str):
    return importlib.import_module(f"reachy_companion.tools.{name}")


@pytest.fixture
def nm(monkeypatch, session):  # noqa: F811
    """Give the session a Wireless robot's network manager and an instant camera burst."""
    fake = FakeNetworkManager()
    monkeypatch.setattr(wifi_profiles, "available", lambda: True)
    monkeypatch.setattr(wifi_profiles, "_run", fake.run)
    monkeypatch.setattr(wifi_profiles, "_online", lambda: True)
    monkeypatch.setattr(wifi_profiles, "_report", None)
    monkeypatch.setattr(wifi_profiles, "_last_switch", None)
    monkeypatch.setattr(wifi_profiles, "_quiet_until", 0.0)
    monkeypatch.setattr(wifi_profiles, "RESCAN_SETTLE_S", 0.0)
    monkeypatch.setattr(_mod("wifi"), "BURST_GAP_S", 0.0)
    monkeypatch.setattr(_mod("wifi"), "SWITCH_DELAY_S", 0.0)
    monkeypatch.setattr(_mod("face_support"), "_HOLD_STILL_SETTLE_S", 0.0)
    GATE.begin_session()
    session.refresh()
    yield fake
    GATE.end_session()


def _tool(session):  # noqa: F811
    return importlib.import_module("reachy_companion.tools.core_tools").get_tools()["wifi"]


async def _batch(session, calls, transcript):  # noqa: F811
    """Send several function calls inside ONE delegation and return their results in order."""
    session.sequence += 1
    did, rid = f"wd{session.sequence}", f"wr{session.sequence}"
    await session.bridge.handle({"type": "session.input_transcript.delta", "delta": transcript})
    session.events.clear()
    await session.bridge.handle(
        {"type": "session.delegation.created", "delegation": {"target": "responses", "id": did, "response_id": rid}}
    )

    async def event(kind, **fields):
        await session.bridge.handle(
            {"type": "response.event", "delegation_id": did, "event": {"type": kind, **fields}}
        )

    await event("response.created", response={"id": rid})
    for index, args in enumerate(calls):
        await event(
            "response.output_item.done",
            item={"type": "function_call", "name": "wifi", "call_id": f"{did}-{index}", "arguments": json.dumps(args)},
        )
    await event("response.completed", response={"id": rid})
    await asyncio.wait_for(asyncio.gather(*session.bridge._tasks), timeout=3)
    outputs = [e["item"] for e in session.events if e.get("item", {}).get("type") == "function_call_output"]
    await event("response.created", response={"id": rid + "-continued"})
    await event("response.completed", response={"id": rid + "-continued"})
    return [json.loads(item["output"]) for item in outputs]


@pytest.mark.asyncio
async def test_wifi_is_offered_only_where_it_can_work(session, monkeypatch):  # noqa: F811
    """No network manager, no tool: a Lite robot or a laptop never advertises it."""
    assert "wifi" not in session.specs
    assert "error" in await session.invoke("wifi", {"action": "status"})
    assert (await _tool(session)(session.deps, action="status"))["status"] == "unavailable"
    monkeypatch.setattr(wifi_profiles, "available", lambda: True)
    session.refresh()
    spec = session.specs["wifi"]
    assert spec["parameters"]["additionalProperties"] is False
    assert spec["parameters"]["properties"]["action"]["enum"] == ["scan", "save", "join", "status"]
    session.mode = ConversationMode.RECORD
    session.refresh()
    assert "wifi" not in session.specs


@pytest.mark.asyncio
async def test_a_qr_code_is_read_on_the_robot_and_saved_after_a_yes(session, nm):  # noqa: F811
    """The password in a QR code goes from the camera to NetworkManager and nowhere else."""
    media = session.deps.reachy_mini.media
    media.get_frame.return_value = qr_frame(QR_TEXT)
    # Nobody asked about a network: no photo is taken at all.
    assert "error" in await session.invoke("wifi", {"action": "scan"})
    assert "error" in await session.invoke("wifi", {"action": "scan"}, "今天天氣怎麼樣")
    media.get_frame.assert_not_called()

    result = await session.invoke("wifi", {"action": "scan"}, ASK)
    assert result == {
        "status": "needs_confirmation",
        "summary": "save the Wi-Fi network “Phone” with its password from the QR code",
        "ssid": "Phone",
        "source": "qr_code",
        "photos_taken": 5,
        "picked": "sharpest",
    }
    assert media.get_frame.call_count == 5
    assert SECRET not in json.dumps(session.events, ensure_ascii=False)
    assert all(e.get("item", {}).get("type") != "message" for e in session.events)
    assert nm.writes == []
    manager = session.deps.movement_manager
    manager.set_hold_still.assert_any_call(True)
    manager.set_hold_still.assert_called_with(False)

    saved = await session.invoke("wifi", {"action": "save", "confirm": True}, "好，存起來")
    assert saved["ok"] is True and saved["status"] == "saved" and saved["ssid"] == "Phone"
    assert saved["in_range"] is True and saved["joins_automatically"] is True
    assert saved["connection"].startswith("Unchanged") and "after a restart" in saved["connection"]
    assert nm.writes == [
        SUDO
        + ["connection", "add", "type", "wifi", "ifname", "wlan0", "con-name", "Phone"]
        + ["autoconnect", "yes", "ssid", "Phone", "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", SECRET]
    ]
    assert SECRET not in json.dumps(session.events, ensure_ascii=False)
    # The approval is spent.
    assert "error" in await session.invoke("wifi", {"action": "save", "confirm": True}, "好")
    assert len(nm.writes) == 1


@pytest.mark.asyncio
async def test_printed_details_travel_as_the_sharpest_photo(session, nm, monkeypatch):  # noqa: F811
    """With no QR code the clearest of the burst is the one photo the model gets to read."""
    sharp = qr_frame("https://example.invalid/setup", size=(360, 640))  # some other QR code on the label
    soft, softer = blurred(sharp, 5), blurred(sharp, 15)
    session.deps.reachy_mini.media.get_frame.side_effect = [softer, soft, sharp, softer, soft]
    monkeypatch.setattr(wifi_scan, "read_qr_texts", lambda frame: ["https://example.invalid/setup"])
    encoded = []
    monkeypatch.setattr(wifi_scan, "encode_jpeg", lambda frame: encoded.append(frame) or JPEG)

    result = await session.invoke("wifi", {"action": "scan"}, "掃一下這張紙上的網路密碼")
    assert result.pop("next").startswith("Read the Wi-Fi name and password printed")
    assert result == {
        "status": "photo_ready",
        "found": "other_qr_code",
        "photos_taken": 5,
        "picked": "sharpest",
        "image_attached": True,
    }
    assert len(encoded) == 1 and encoded[0] is sharp
    image = session.events[0]["item"]["content"][0]
    assert image == {
        "type": "input_image",
        "image_url": "data:image/jpeg;base64," + base64.b64encode(JPEG).decode(),
        "detail": "high",
    }

    read_back = await session.invoke("wifi", {"action": "save", "ssid": "Phone", "password": SECRET})
    assert read_back == {
        "status": "needs_confirmation",
        "summary": f"save the Wi-Fi network “Phone” with the password “{SECRET}”",
        "ssid": "Phone",
        "source": "photo",
    }
    assert nm.writes == []
    assert (await session.invoke("wifi", {"action": "save", "confirm": True}, "對，沒錯"))["status"] == "saved"
    assert nm.writes[-1][-1] == SECRET


@pytest.mark.asyncio
async def test_the_model_cannot_approve_its_own_read_back(session, nm):  # noqa: F811
    """The yes has to be a later caller turn: the delegation that asked may not answer."""
    assert "error" in await session.invoke("wifi", {"action": "save", "confirm": True}, "好")
    proposed, approved = await _batch(
        session,
        [{"action": "save", "ssid": "Phone", "password": SECRET}, {"action": "save", "confirm": True}],
        ASK,
    )
    assert proposed["status"] == "needs_confirmation"
    assert approved["error"].startswith("未執行")
    assert nm.writes == []
    # The same parked action is still there for the caller's own answer.
    assert (await session.invoke("wifi", {"action": "save", "confirm": True}, "好"))["status"] == "saved"


@pytest.mark.asyncio
async def test_a_yes_runs_what_was_read_back_not_new_arguments(session, nm):  # noqa: F811
    """A mis-heard correction between the two turns cannot retarget the save."""
    tool = _tool(session)
    assert (await tool(session.deps, action="save", ssid="Phone", password=SECRET))["status"] == "needs_confirmation"
    done = await tool(session.deps, action="save", ssid="Other", password="different-pw", confirm=True)
    assert done["status"] == "saved" and done["ssid"] == "Phone"
    assert nm.writes[-1][-1] == SECRET and "Other" not in nm.writes[-1]
    assert (await tool(session.deps, action="save", confirm=True))["status"] == "confirmation_expired"


@pytest.mark.asyncio
async def test_readings_that_cannot_work_change_nothing(session, nm):  # noqa: F811
    """Each refusal says why, takes no approval and writes nothing."""
    tool, deps = _tool(session), session.deps
    assert (await tool(deps, action="save", ssid="Phone", password="short"))["status"] == "invalid_network"
    assert "error" in await tool(deps, action="save")
    assert "error" in await tool(deps, action="erase")
    assert (await tool(deps, action="save", ssid="Home:5G", password=SECRET))["status"] == "already_connected"
    deps.reachy_mini.media.get_frame.return_value = qr_frame("WIFI:T:WEP;S:Old;P:abcde;;")
    old = await tool(deps, action="scan")
    assert old["status"] == "qr_unsupported_security" and old["photos_taken"] == 5 and "b64_im" not in old
    deps.reachy_mini.media.get_frame.return_value = None
    assert (await tool(deps, action="scan"))["status"] == "no_frame"
    deps.camera_enabled = False
    assert (await tool(deps, action="scan"))["status"] == "camera_disabled"
    assert (await tool(deps, action="save", confirm=True))["status"] == "confirmation_expired"
    assert nm.writes == []


@pytest.mark.asyncio
async def test_a_saved_password_is_replaced_only_with_that_said(session, nm):  # noqa: F811
    """Replacing loses the old password, so the read-back names it as a replacement."""
    nm.rows.append(dict(PHONE_ROW))
    proposed = await _tool(session)(session.deps, action="save", ssid="Phone", password=SECRET)
    assert (
        proposed["summary"] == f"replace the saved password of the Wi-Fi network “Phone” with the password “{SECRET}”"
    )
    assert (await _tool(session)(session.deps, action="save", confirm=True))["status"] == "password_replaced"
    assert nm.writes[-1][3:7] == ["connection", "modify", "uuid", "u-phone"]


@pytest.mark.asyncio
async def test_switching_waits_for_a_yes_and_leaves_a_report(session, nm):  # noqa: F811
    """Only a saved network in range can be joined, and the result is kept for the next session."""
    tool, deps = _tool(session), session.deps
    missing = await tool(deps, action="join", ssid="Phone")
    assert missing["status"] == "not_saved" and missing["saved_networks"] == ["Home:5G"]
    nm.rows.append(dict(PHONE_ROW))
    nm.in_range.pop("Phone")
    assert (await tool(deps, action="join", ssid="Phone"))["status"] == "not_in_range"
    assert (await tool(deps, action="join", ssid="Home:5G"))["status"] == "already_connected"
    nm.in_range["Phone"] = "WPA2"

    proposed = await session.invoke("wifi", {"action": "join", "ssid": "Phone"})
    assert proposed == {
        "status": "needs_confirmation",
        "summary": (
            "switch Wi-Fi to “Phone” now and go back to “Home:5G” if it does not connect; "
            "the conversation pauses while the network changes"
        ),
        "ssid": "Phone",
    }
    # Looking for the network asks for a fresh scan and changes nothing.
    assert nm.rescans == 2 and all("rescan" in write for write in nm.writes)
    nm.writes.clear()
    switching = await session.invoke("wifi", {"action": "join", "confirm": True}, "好，切過去")
    assert switching["ok"] is True and switching["status"] == "switching_soon" and switching["ssid"] == "Phone"
    await asyncio.wait_for(asyncio.gather(*_mod("wifi")._background), timeout=3)
    assert nm.writes == [SUDO + ["--wait", "45", "connection", "up", "uuid", "u-phone"]]
    status = await session.invoke("wifi", {"action": "status"})
    assert status == {
        "ok": True,
        "status": "connected",
        "connected_to": "Phone",
        "saved_networks": ["Home:5G", "Phone"],
        "last_switch": "switched",
    }
    assert wifi_profiles.report_pending()


@pytest.mark.asyncio
async def test_a_yes_cannot_run_a_different_or_older_action(session, nm):  # noqa: F811
    """The yes belongs to the read-back heard last, and to the action it named."""
    nm.rows.append(dict(PHONE_ROW))
    tool, deps = _tool(session), session.deps
    assert (await tool(deps, action="join", ssid="Phone"))["status"] == "needs_confirmation"
    mismatch = await tool(deps, action="save", confirm=True)
    assert mismatch["ok"] is False and mismatch["status"] == "confirmation_mismatch"
    assert (await tool(deps, action="join", confirm=True))["status"] == "confirmation_expired"

    # A later request, even one that fails, withdraws the earlier read-back.
    assert (await session.invoke("wifi", {"action": "join", "ssid": "Phone"}))["status"] == "needs_confirmation"
    assert (await session.invoke("wifi", {"action": "save", "ssid": "Other", "password": "short"}))["ok"] is False
    assert (await session.invoke("wifi", {"action": "join", "confirm": True}, "好"))["error"].startswith("未執行")
    assert (await tool(deps, action="join", confirm=True))["status"] == "confirmation_expired"
    assert not _mod("wifi")._background and all("rescan" in write for write in nm.writes)


@pytest.mark.asyncio
async def test_a_stored_password_is_not_wiped_by_a_missing_one(session, nm):  # noqa: F811
    """A password the model did not read is not the same as an open network."""
    nm.rows.append(dict(PHONE_ROW))
    refused = await _tool(session)(session.deps, action="save", ssid="Phone")
    assert refused["ok"] is False and refused["status"] == "password_missing"
    assert (await _tool(session)(session.deps, action="save", confirm=True))["status"] == "confirmation_expired"
    assert nm.writes == []
    # An open network that is new is still an ordinary thing to save.
    assert (await _tool(session)(session.deps, action="save", ssid="Cafe"))["summary"] == (
        "save the Wi-Fi network “Cafe” as an open network with no password"
    )


@pytest.mark.asyncio
async def test_a_hidden_network_can_be_joined_though_no_scan_lists_it(session, nm):  # noqa: F811
    """A hidden network never appears by name, so 'not in range' cannot be claimed of it."""
    nm.rows.append({**PHONE_ROW, "hidden": "yes"})
    nm.in_range.pop("Phone")
    proposed = await _tool(session)(session.deps, action="join", ssid="Phone")
    assert proposed["status"] == "needs_confirmation" and nm.rescans == 0


@pytest.mark.asyncio
async def test_looking_again_needs_no_magic_word_and_survives_an_interruption(session, nm, monkeypatch):  # noqa: F811
    """After a first look, "is this better?" is a request to look again."""
    media = session.deps.reachy_mini.media
    media.get_frame.return_value = np.full((360, 640, 3), 120, np.uint8)
    monkeypatch.setattr(wifi_scan, "encode_jpeg", lambda frame: JPEG)
    assert "error" in await session.invoke("wifi", {"action": "scan"}, "好了，這樣看得清楚嗎")
    assert (await session.invoke("wifi", {"action": "scan"}, ASK))["status"] == "photo_ready"
    # A barge-in while the answer is still being spoken supersedes that
    # delegation. The next look still works.
    bridge = session.bridge
    await bridge.handle({"type": "session.input_transcript.delta", "delta": ASK})
    await bridge.handle(
        {"type": "session.delegation.created", "delegation": {"target": "responses", "id": "dx", "response_id": "rx"}}
    )
    call = {"type": "function_call", "name": "wifi", "call_id": "cx", "arguments": json.dumps({"action": "scan"})}
    for event in (
        {"type": "response.created", "response": {"id": "rx"}},
        {"type": "response.output_item.done", "item": call},
        {"type": "response.completed", "response": {"id": "rx"}},
    ):
        await bridge.handle({"type": "response.event", "delegation_id": "dx", "event": event})
    await asyncio.wait_for(asyncio.gather(*bridge._tasks), timeout=3)
    assert bridge.busy and media.get_frame.call_count == 10
    bridge.cancel(include_media=False)
    assert not any(name == "wifi" for name, _ in bridge._uncertain_actions)
    assert (await session.invoke("wifi", {"action": "scan"}, "好了，這樣看得清楚嗎"))["status"] == "photo_ready"
    assert media.get_frame.call_count == 15
    # Still one look per request, and never against a no.
    assert "error" in await session.invoke("wifi", {"action": "scan"})
    assert "error" in await session.invoke("wifi", {"action": "scan"}, "不要再拍了")
    assert media.get_frame.call_count == 15


@pytest.mark.asyncio
async def test_a_spelled_password_stays_out_of_the_visit_transcript(session, nm):  # noqa: F811
    """The read-back is spoken, so the transcript closes around it and drops the minute before."""
    deps, now = session.deps, time.monotonic()
    deps.session_transcript.extend([("user", "很久以前的話", now - 300), ("user", f"密碼是 {SECRET}", now - 5)])
    media = deps.reachy_mini.media
    media.get_frame.return_value = qr_frame(QR_TEXT)
    assert (await _tool(session)(deps, action="scan"))["status"] == "needs_confirmation"
    # A QR code is never spoken: nothing to hide.
    assert not wifi_profiles.speech_is_private() and len(deps.session_transcript) == 2
    assert (await _tool(session)(deps, action="save", ssid="Phone", password=SECRET))["status"] == "needs_confirmation"
    assert wifi_profiles.speech_is_private()
    assert [line[1] for line in deps.session_transcript] == ["很久以前的話"]


@pytest.mark.asyncio
async def test_nothing_else_changes_while_a_switch_is_under_way(session, nm, monkeypatch):  # noqa: F811
    """One network change at a time; asking where things stand is still allowed."""
    nm.rows.append(dict(PHONE_ROW))
    monkeypatch.setattr(_mod("wifi"), "SWITCH_DELAY_S", 30.0)
    tool, deps = _tool(session), session.deps
    await tool(deps, action="join", ssid="Phone")
    assert (await tool(deps, action="join", confirm=True))["status"] == "switching_soon"
    try:
        for args in ({"action": "save", "ssid": "Other", "password": SECRET}, {"action": "scan"}):
            assert (await tool(deps, **args))["status"] == "switch_in_progress"
        assert (await tool(deps, action="status"))["status"] == "connected"
        assert [write for write in nm.writes if "rescan" not in write] == []
    finally:
        for task in list(_mod("wifi")._background):
            task.cancel()
        await asyncio.gather(*_mod("wifi")._background, return_exceptions=True)


@pytest.mark.asyncio
async def test_the_session_after_a_switch_says_how_it_went(monkeypatch):
    """A session open during the switch ends; the next one speaks the result once."""
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test")
    monkeypatch.setenv("LIVE_ALLOW_ACTIONS", "false")
    monkeypatch.setattr(live.music_hooks, "on_session_started", AsyncMock(return_value=1))
    monkeypatch.setattr(live.music_hooks, "on_session_shutdown", AsyncMock())
    monkeypatch.setattr(live.LiveDelegation, "config", lambda self: {"responses": {"tools": []}})
    monkeypatch.setattr(live, "build_instructions", lambda *args: "目前模式：test## Delegation policy")
    monkeypatch.setattr(wifi_profiles, "_report", None)
    monkeypatch.setattr(wifi_profiles, "_quiet_until", 0.0)
    deps = live.ToolDependencies(SimpleNamespace(media=SimpleNamespace(get_frame=Mock())), Mock())
    handler = live.LiveHandler(deps)

    def connect(broken=False):
        peer = Mock(events=asyncio.Queue(), frames=0, packets=0, video_active=False)
        peer.connect, peer.send = AsyncMock(), AsyncMock()
        if broken:

            async def refuse(event):
                if event["type"].endswith("commentary.append"):
                    raise RuntimeError("the connection went away")

            peer.send.side_effect = refuse
        monkeypatch.setattr(live, "LivePeer", lambda on_audio: peer)
        peer.events.put_nowait({"type": "session.started"})
        return peer, asyncio.create_task(handler.start_up())

    def spoken(peer):
        return [
            c.args[0]["content"] for c in peer.send.await_args_list if c.args[0]["type"].endswith("commentary.append")
        ]

    first, task = connect()
    async with asyncio.timeout(2):
        while not handler.live_status()["connected"]:
            await asyncio.sleep(0.01)
    # While a password is spelled back, what is said is not recorded for the sleep summary.
    real_guard = handler.guard
    handler.guard = SimpleNamespace(leading_name=True)
    monkeypatch.setattr(handler, "_emit_transcript", Mock())
    wifi_profiles.keep_speech_private(60.0)
    handler._texts["assistant"] = "密碼是小寫 s、數字 3"
    handler._flush_text("assistant")
    assert not deps.session_transcript
    monkeypatch.setattr(wifi_profiles, "_quiet_until", 0.0)
    handler._texts["assistant"] = "今天天氣不錯"
    handler._flush_text("assistant")
    assert [line[1] for line in deps.session_transcript] == ["今天天氣不錯"]
    handler.guard = real_guard

    monkeypatch.setattr(wifi_profiles, "_report", wifi_profiles._REPORTS[wifi_profiles.RETURNED])
    await asyncio.wait_for(task, 3)
    assert spoken(first) == [] and wifi_profiles.report_pending()

    # A session that cannot say it keeps the result for the next one.
    _, task = connect(broken=True)
    with pytest.raises(RuntimeError):
        await asyncio.wait_for(task, 3)
    assert wifi_profiles.report_pending()

    second, task = connect()
    try:
        async with asyncio.timeout(2):
            while wifi_profiles.report_pending():
                await asyncio.sleep(0.01)
        assert spoken(second) == [wifi_profiles._REPORTS[wifi_profiles.RETURNED]]
        await asyncio.sleep(0.1)
        assert len(spoken(second)) == 1 and not task.done()
    finally:
        second.events.put_nowait({"type": "session.closed", "usage": {"seconds": 1}})
        await asyncio.wait_for(task, 3)


@pytest.mark.asyncio
async def test_a_spelled_password_that_is_refused_still_leaves_the_transcript(session, nm):  # noqa: F811
    """The words were said whether or not the network could be saved."""
    deps, now = session.deps, time.monotonic()
    deps.session_transcript.extend([("user", "很久以前的話", now - 300), ("user", "密碼是 abc12", now - 5)])

    result = await _tool(session)(deps, action="save", ssid="Phone", password="abc12")

    assert result["status"] == "invalid_network"
    assert wifi_profiles.speech_is_private()
    assert [line[1] for line in deps.session_transcript] == ["很久以前的話"]
