"""Offline tests for Live camera consent through the local settings app."""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reachy_companion.console import LocalStream


class FakeLiveHandler:
    """Minimal handler with observable camera and voice operations."""

    def __init__(self) -> None:
        """Initialize a connected session with sharing off."""
        self.sharing = False
        self.connected = True
        self.calls: list[bool] = []
        self.voice = "bailin"
        self.control_loop = None

    def live_status(self) -> dict:
        """Return the synthetic session state."""
        return {
            "available": True,
            "connected": self.connected,
            "sharing": self.sharing,
            "remaining_s": 120 if self.sharing else 0,
            "mode": "solo",
            "model": "gpt-live-1.2",
        }

    async def set_video_sharing(self, enabled: bool) -> dict:
        """Track the loop and consent change."""
        self.control_loop = asyncio.get_running_loop()
        self.calls.append(enabled)
        self.sharing = enabled
        return self.live_status()

    async def get_available_voices(self) -> list[str]:
        """Return the trial voices."""
        return ["bailin", "tanyang"]

    def get_current_voice(self) -> str:
        """Return the selected voice."""
        return self.voice

    async def change_voice(self, voice: str) -> str:
        """Accept only the trial voices."""
        if voice in await self.get_available_voices():
            self.voice = voice
        return "Applied voice"


@pytest.fixture
def live_controls(monkeypatch):
    """Mount local routes with a separate conversation event loop."""
    monkeypatch.delenv("LIVE_CAMERA_CONTROL_PIN", raising=False)
    app = FastAPI()
    handler = FakeLiveHandler()
    robot = SimpleNamespace(media=SimpleNamespace(audio=None, backend=None))
    stream = LocalStream(handler, robot, settings_app=app)
    stream._init_settings_ui_if_needed()

    loop = asyncio.new_event_loop()
    started = threading.Event()

    def run_loop():
        asyncio.set_event_loop(loop)
        started.set()
        loop.run_forever()

    thread = threading.Thread(target=run_loop)
    thread.start()
    started.wait(2)
    stream._asyncio_loop = loop
    try:
        yield app, stream, handler
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(2)
        loop.close()


def test_live_local_start_requires_consent_and_exact_origin(live_controls):
    """A loopback browser must submit explicit same-origin consent."""
    app, stream, handler = live_controls
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        status = client.get("/live/status").json()
        assert status["available"] and status["connected"]
        assert status["start_allowed_here"] and not status["pin_required"]
        assert not status["sharing"] and handler.calls == []
        assert "live-camera-start" in client.get("/").text

        body = {"enabled": True, "consent": True}
        assert client.post("/live/video", json=body).status_code == 403
        assert client.post("/live/video", json=body, headers={"Origin": "http://attacker.example"}).status_code == 403
        headers = {"Origin": "http://localhost"}
        assert (
            client.post("/live/video", json={"enabled": "true", "consent": True}, headers=headers).status_code == 400
        )
        assert client.post("/live/video", json={"enabled": True}, headers=headers).status_code == 400
        assert handler.calls == []

        started = client.post("/live/video", json=body, headers=headers)
        assert started.status_code == 200
        assert started.json()["sharing"] and started.json()["remaining_s"] == 120
        assert handler.control_loop is stream._asyncio_loop
        assert client.post("/live/video", json=body, headers=headers).status_code == 409
        assert handler.calls == [True]

        stopped = client.post("/live/video", json={"enabled": False}, headers=headers)
        assert stopped.status_code == 200
        assert not stopped.json()["sharing"]
        assert handler.calls == [True, False]


def test_live_lan_start_requires_access_code_and_denies_rebinding(live_controls, monkeypatch):
    """A remote origin cannot start without the configured access code."""
    app, _, handler = live_controls
    headers = {"Origin": "http://testserver"}
    body = {"enabled": True, "consent": True}
    with TestClient(app) as client:
        assert not client.get("/live/status").json()["start_allowed_here"]
        assert client.post("/live/video", json=body, headers=headers).status_code == 403

    # Treat an arbitrary Host resolving to localhost as a remote origin.
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        assert client.post("/live/video", json=body, headers=headers).status_code == 403

    pin = "example-test-code-1234"
    monkeypatch.setenv("LIVE_CAMERA_CONTROL_PIN", pin)
    with TestClient(app) as client:
        status = client.get("/live/status")
        assert status.headers["Cache-Control"] == "no-store"
        assert status.json()["pin_required"] and status.json()["start_allowed_here"]
        assert pin not in status.text
        assert client.post("/live/video", json={**body, "pin": "bad"}, headers=headers).status_code == 403
        assert handler.calls == []
        assert client.post("/live/video", json={**body, "pin": pin}, headers=headers).status_code == 200
        # Anyone on the same settings origin may revoke sharing.
        assert client.post("/live/video", json={"enabled": False}, headers=headers).status_code == 200
        assert handler.calls == [True, False]


def test_mute_revokes_sharing_and_disables_start(live_controls):
    """Muting stops camera sharing and prevents reactivation."""
    app, stream, handler = live_controls
    headers = {"Origin": "http://localhost"}
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        body = {"enabled": True, "consent": True}
        assert client.post("/live/video", json=body, headers=headers).status_code == 200
        with client.websocket_connect("/rpc") as ws:
            ws.send_json({"jsonrpc": "2.0", "id": "1", "method": "conversation.mic", "params": {"muted": True}})
            assert ws.receive_json()["result"] == {"muted": True}
        assert handler.calls == [True, False]
        assert stream._mic_muted and not client.get("/live/status").json()["sharing"]
        assert client.post("/live/video", json=body, headers=headers).status_code == 409


def test_live_camera_control_is_unavailable_for_existing_backend(live_controls):
    """Switching back to realtime removes the Live control capability."""
    app, stream, handler = live_controls
    stream._install_handler(MagicMock())
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        assert not client.get("/live/status").json()["available"]
        assert (
            client.post(
                "/live/video", json={"enabled": True, "consent": True}, headers={"Origin": "http://localhost"}
            ).status_code
            == 409
        )
        assert handler.calls == []


def test_live_voice_uses_independent_setting(live_controls, monkeypatch):
    """A Live voice choice leaves the realtime voice override intact."""
    _, stream, handler = live_controls
    persist = MagicMock()
    monkeypatch.setattr(stream, "_persist_env_values", persist)
    stream._voice_override = "coral"
    loop = stream._asyncio_loop
    assert asyncio.run_coroutine_threadsafe(stream.get_available_voices(), loop).result(2) == ["bailin", "tanyang"]
    assert stream.get_current_voice() == "bailin"
    asyncio.run_coroutine_threadsafe(stream.change_voice("tanyang"), loop).result(2)
    assert handler.voice == "tanyang"
    assert stream._voice_override == "coral"
    persist.assert_called_once_with({"LIVE_VOICE": "tanyang"})


def test_only_loopback_can_change_mode_and_switch_never_grants_video(live_controls):
    """A mode change must remain independent of consent."""
    from unittest.mock import AsyncMock

    app, _, handler = live_controls
    handler.set_conversation_mode = AsyncMock()
    headers = {"Origin": "http://localhost"}
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        assert client.post("/live/mode", json={"mode": "solo"}).status_code == 403
        assert client.post("/live/mode", headers=headers, json={"mode": "record"}).status_code == 400
        assert client.post("/live/mode", headers=headers, json={"mode": "solo"}).status_code == 200
    with TestClient(app, base_url="http://localhost", client=("192.0.2.4", 50000)) as client:
        assert client.post("/live/mode", headers=headers, json={"mode": "solo"}).status_code == 403
    handler.set_conversation_mode.assert_awaited_once_with("solo")
    assert handler.calls == []


def test_live_continuous_group_can_pause_and_resume(live_controls):
    """Expose stream counters and support explicit controls outside solo mode."""
    app, _, handler = live_controls
    original = handler.live_status
    handler.live_status = lambda: {
        **original(),
        "mode": "group",
        "continuous": True,
        "remaining_s": None,
        "frames": 640,
        "video_packets": 3200,
        "paused": not handler.sharing,
    }
    handler.sharing = True
    headers = {"Origin": "http://localhost"}
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        info = client.get("/live/status").json()
        assert info["continuous"] and info["remaining_s"] is None
        assert info["frames"] == 640 and info["video_packets"] == 3200
        assert client.post("/live/video", json={"enabled": False}, headers=headers).json()["paused"]
        assert client.post("/live/video", json={"enabled": True}, headers=headers).status_code == 400
        assert client.post("/live/video", json={"enabled": True, "consent": True}, headers=headers).json()["sharing"]
