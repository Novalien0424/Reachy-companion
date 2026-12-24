"""Away mode (D-063): the NAS through Tailscale, and a Chromecast without Home Assistant.

No network, no Cast device: PyChromecast is replaced at `_discover` and `_open`,
the two functions that touch it. What these pin: which TV may receive a family
video, that every away value follows the verdict, that the Home Assistant code
paths drive the direct route unchanged, and that another house on the same
address range is told apart before the token leaves the robot.
"""

import json
import types
import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from reachy_companion import home_net
from reachy_companion.hanova import nas, settings, ha_client, local_cast, nas_stream
from reachy_companion.tools.core_tools import ToolDependencies
from reachy_companion.tools.show_on_tv import ShowOnTv
from reachy_companion.tools.play_nas_video import PlayNasVideo
from reachy_companion.tools.nas_video_query import NasVideoQuery


HOME_ROUTER = "02:00:00:00:00:01"
OTHER_ROUTER = "02:00:00:00:00:02"
AWAY_ADDRESS = "198.51.100.20"
VIDEO = {
    "path": "SRC_q9/TRIP_q9/clip01.mp4", "cast_path": "CAST_q9/TRIP_q9/clip01.mp4", "cast_ready": True,
    "year": 2019, "place": "Testville", "label": "morning", "top_folder": "TRIP_q9", "name": "clip01", "seq": 1,
}


def _info(name, uuid="u1"):
    return types.SimpleNamespace(friendly_name=name, uuid=uuid)


class _Media:
    """A receiver that obeys, keeping the state the real one would report."""

    def __init__(self):
        self.calls = []
        self.is_active = True
        self.status = types.SimpleNamespace(
            player_state="UNKNOWN", content_id=None, title=None, current_time=0.0, last_updated=None
        )

    def update_status(self):
        pass

    def play_media(self, url, content_type, title=None, stream_type=None):
        self.calls.append(("play", url, content_type, stream_type))
        self.status.player_state, self.status.content_id, self.status.title = "PLAYING", url, title
        self.status.last_updated = datetime.now(timezone.utc)

    def pause(self, timeout):
        self.calls.append(("pause",))
        self.status.player_state = "PAUSED"

    def play(self, timeout):
        self.calls.append(("resume",))
        self.status.player_state = "PLAYING"

    def stop(self, timeout):
        self.calls.append(("stop",))
        self.status.player_state = "IDLE"

    def seek(self, position, timeout):
        self.calls.append(("seek", position))
        self.status.current_time, self.status.last_updated = position, datetime.now(timezone.utc)


def _cast(info):
    return types.SimpleNamespace(
        cast_info=info, media_controller=_Media(), status=types.SimpleNamespace(app_id="CC1AD845", display_name="x"),
        socket_client=types.SimpleNamespace(is_connected=True), disconnect=lambda timeout: None,
        quit_app=lambda timeout: None,
    )


@pytest.fixture
def tvs(monkeypatch):
    """Put TVs on the network; return the list of names and the connections opened."""
    world = types.SimpleNamespace(names=["Bedroom TV"], opened=[], searches=0)

    def discover(wanted):
        world.searches += 1
        return [_info(n, n) for n in world.names if not wanted or wanted.casefold() in n.casefold()]

    def open_(info):
        world.opened.append(_cast(info))
        return world.opened[-1]

    monkeypatch.setattr(local_cast, "_discover", discover)
    monkeypatch.setattr(local_cast, "_open", open_)
    monkeypatch.setattr(ha_client, "_STOP_POLL_S", 0.01)
    return world


@pytest.fixture(autouse=True)
def configured(monkeypatch, tmp_path):
    """Configure home and away side by side; any Home Assistant request fails the test."""
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"folders": {}, "videos": [VIDEO]}), encoding="utf-8")
    for key, value in {
        "HA_URL": "http://ha.example.invalid:8123", "HA_TOKEN": "tok",
        "HANOVA_NAS_HOST": "nas-home.invalid", "HANOVA_AWAY_NAS_HOST": "nas-away.invalid",
        "HANOVA_NAS_USER": "u", "HANOVA_NAS_PASSWORD": "p", "HANOVA_NAS_SHARE": "s",
        "HANOVA_NAS_SUBPATH": "SRC_q9", "HANOVA_NAS_CAST_SUBPATH": "CAST_q9", "HANOVA_NAS_INDEX_PATH": str(index),
        "HANOVA_NAS_HTTP_BASE": "http://nas-home.invalid:8091", "HANOVA_CAST_ENTITY": "home_tv_entity",
        "HANOVA_MEDIA_HTTP_BASE": "http://robot-home.invalid:7861", "HANOVA_HA_SCRIPT_VIDEO_URL": "v",
        "HANOVA_HA_SCRIPT_IMAGE_URL": "i", "OPENAI_API_KEY": "k", "HANOVA_CAST_CONFIRM_S": "2",
    }.items():
        monkeypatch.setenv(key, value)
    for key in ("HANOVA_AWAY_CAST", "HANOVA_HOME_GATEWAYS", "HANOVA_HOME_NETWORKS", "HANOVA_NAS_STREAM"):
        monkeypatch.delenv(key, raising=False)

    async def never(*args, **kwargs):
        raise BaseException("Home Assistant must not be called")  # noqa: TRY002

    monkeypatch.setattr(httpx.AsyncClient, "request", never)
    home_net.reset_cache()
    local_cast.reset()
    settings.set_media_mount_ready(True)
    nas_stream._REGISTRY.clear()
    yield
    home_net.reset_cache()
    local_cast.reset()
    settings.set_media_mount_ready(False)
    nas.clear_session()


@pytest.fixture
def away(monkeypatch):
    """Attach the robot to a declared-foreign network."""
    monkeypatch.setenv("HANOVA_HOME_NETWORKS", "203.0.113.0/24")

    async def lan(host, port, timeout_s):
        return home_net.LanProbe(reachable=False, local_address="", same_subnet=False)

    async def local(host, timeout_s):
        return AWAY_ADDRESS

    monkeypatch.setattr(home_net, "lan_signal", lan)
    monkeypatch.setattr(home_net, "local_address", local)


def _deps(tmp_path):
    return ToolDependencies(reachy_mini=None, movement_manager=None, instance_path=str(tmp_path))


@pytest.mark.asyncio
async def test_every_address_follows_the_verdict_and_returns_home(monkeypatch, away):
    """NAS, TV and media addresses switch together, both ways."""
    assert (settings.nas_host(), settings.cast_entity()) == ("nas-home.invalid", "home_tv_entity")
    assert await home_net.home_state() == home_net.AWAY
    assert settings.nas_host() == "nas-away.invalid"
    assert settings.cast_entity() == settings.AWAY_CAST_ENTITY
    assert settings.media_http_base() == f"http://{AWAY_ADDRESS}:7861"
    assert settings.nas_http_base() == "", "a TV elsewhere cannot fetch from the house"
    settings.set_away_address("")
    assert settings.nas_host() == "nas-home.invalid"
    assert settings.media_http_base() == "http://robot-home.invalid:7861"


@pytest.mark.asyncio
async def test_without_the_switch_away_still_refuses(monkeypatch, away, tvs, tmp_path):
    """An unset HANOVA_AWAY_NAS_HOST keeps the old behavior."""
    monkeypatch.delenv("HANOVA_AWAY_NAS_HOST")
    result = await PlayNasVideo()(_deps(tmp_path), place="Testville")
    assert result["status"] == "away_from_home"
    assert settings.nas_host() == "nas-home.invalid"
    assert tvs.searches == 0


@pytest.mark.asyncio
async def test_a_home_video_plays_pauses_resumes_and_stops_on_the_tv_beside_reachy(away, tvs, tmp_path):
    """The Home Assistant helpers drive the direct route unchanged."""
    result = await PlayNasVideo()(_deps(tmp_path), place="Testville")
    assert result["ok"] is True, result
    assert result["screen"] == "Bedroom TV"
    media = tvs.opened[0].media_controller
    _, url, content_type, stream_type = media.calls[0]
    assert url.startswith(f"http://{AWAY_ADDRESS}:7861/hanova-media/nas-stream/")
    assert (content_type, stream_type) == ("video/mp4", "BUFFERED")

    entity = settings.cast_entity()
    assert (await ha_client.pause_tv_playback(entity))["result"] == "paused"
    assert (await ha_client.resume_tv_playback(entity))["result"] == "resumed"
    assert (await ha_client.stop_tv_playback(entity))["result"] == "stopped"
    assert [call[0] for call in media.calls] == ["play", "pause", "resume", "stop"]
    assert tvs.searches == 1, "one connection serves the whole visit"


@pytest.mark.asyncio
async def test_a_kept_place_resumes_through_the_direct_route(away, tvs):
    """A stopped video is cast again and sought to its place."""
    await home_net.home_state()
    mark = {"kind": "nas", "recast": "http://x.invalid/c.mp4", "title": "t", "position_s": 60.0}
    result = await ha_client.recast_from_bookmark(settings.cast_entity(), mark)
    assert (result["result"], result["from"]) == ("resumed", "where it stopped")
    assert ("seek", 60.0) in tvs.opened[0].media_controller.calls


@pytest.mark.asyncio
async def test_several_tvs_are_named_and_none_receives_the_video(away, tvs, tmp_path):
    """Family videos never go to a TV picked by chance."""
    tvs.names = ["Bedroom TV", "Neighbour"]
    result = await PlayNasVideo()(_deps(tmp_path), place="Testville")
    assert result["ok"] is False
    assert "Bedroom TV" in result["error"] and "Neighbour" in result["error"]
    assert tvs.opened == []
    result = await PlayNasVideo()(_deps(tmp_path), place="Testville", screen="bedroom")
    assert (result["ok"], result["screen"]) == (True, "Bedroom TV")


@pytest.mark.asyncio
async def test_a_named_tv_that_is_absent_is_not_replaced_by_another(monkeypatch, away, tvs, tmp_path):
    """A configured name is a limit, not a preference."""
    monkeypatch.setenv("HANOVA_AWAY_CAST", "Travel stick")
    result = await PlayNasVideo()(_deps(tmp_path), place="Testville")
    assert result["ok"] is False and "Travel stick" in result["error"]
    assert tvs.opened == []


@pytest.mark.asyncio
async def test_a_dropped_connection_is_reopened(away, tvs):
    """A dead socket is replaced on the next call."""
    await home_net.home_state()
    assert (await local_cast.get_state(5))["ok"]
    tvs.opened[0].socket_client.is_connected = False
    assert (await local_cast.get_state(5))["ok"]
    assert len(tvs.opened) == 2


@pytest.mark.asyncio
async def test_a_failing_tv_reports_and_never_raises(monkeypatch, away, tvs):
    """Errors keep the shape-only contract of ha_client."""
    def broken(info):
        raise OSError("no route to SENTINEL")

    monkeypatch.setattr(local_cast, "_open", broken)
    reply = await local_cast.get_state(5)
    assert reply["ok"] is False and "SENTINEL" not in str(reply)


@pytest.mark.asyncio
async def test_the_library_can_be_listed_away(away, tmp_path):
    """The index is local, so listing needs no house."""
    result = await NasVideoQuery()(_deps(tmp_path), place="Testville")
    assert result["ok"] is True and result["count"] == 1


@pytest.mark.asyncio
async def test_no_picture_is_paid_for_without_a_tv(monkeypatch, away, tvs, tmp_path):
    """The TV is found before the billed generation."""
    tvs.names = []

    async def generate(*args):
        raise BaseException("must not generate")  # noqa: TRY002

    monkeypatch.setattr("reachy_companion.hanova.images.generate_image", generate)
    result = await ShowOnTv()(_deps(tmp_path), request="a cat")
    assert result["ok"] is False and "No Chromecast" in result["error"]


@pytest.mark.asyncio
async def test_another_house_on_the_same_range_is_away_and_never_sees_the_token(monkeypatch):
    """Two homes can share a private range; the router's MAC tells them apart."""
    monkeypatch.setenv("HANOVA_HOME_NETWORKS", "198.51.100.0/24")
    monkeypatch.setenv("HANOVA_HOME_GATEWAYS", HOME_ROUTER.upper())

    async def must_not_connect(*args, **kwargs):
        raise BaseException("nothing may be sent to the Home Assistant address")  # noqa: TRY002

    async def local(host, timeout_s):
        return AWAY_ADDRESS

    monkeypatch.setattr(home_net, "gateway_mac", lambda: OTHER_ROUTER)
    monkeypatch.setattr(home_net, "lan_signal", must_not_connect)
    monkeypatch.setattr(home_net, "local_address", local)
    assert await home_net.home_state() == home_net.AWAY
    assert settings.is_away()


@pytest.mark.asyncio
@pytest.mark.parametrize("mac", [HOME_ROUTER, ""])
async def test_the_home_router_or_an_unknown_one_leaves_the_old_rules(monkeypatch, mac):
    """Only a known, different router is evidence."""
    monkeypatch.setenv("HANOVA_HOME_NETWORKS", "198.51.100.0/24")
    monkeypatch.setenv("HANOVA_HOME_GATEWAYS", HOME_ROUTER)

    async def lan(host, port, timeout_s):
        return home_net.LanProbe(reachable=True, local_address=AWAY_ADDRESS, same_subnet=True)

    async def ok(self, url, headers=None):
        return types.SimpleNamespace(status_code=200)

    monkeypatch.setattr(home_net, "gateway_mac", lambda: mac)
    monkeypatch.setattr(home_net, "lan_signal", lan)
    monkeypatch.setattr(httpx.AsyncClient, "get", ok)
    assert await home_net.home_state() == home_net.HOME
    assert not settings.is_away()


@pytest.mark.asyncio
async def test_an_unknown_verdict_does_not_cut_off_an_away_clip(monkeypatch, away):
    """One failed probe leaves a playing clip its NAS address."""
    await home_net.home_state()
    home_net._write_cache(home_net.UNKNOWN)
    assert await home_net.home_state() == home_net.UNKNOWN
    assert settings.nas_host() == "nas-away.invalid"


def test_the_startup_refresh_uses_the_away_nas(monkeypatch, away):
    """The first NAS read of a visit already knows where it is."""
    hosts = []
    monkeypatch.setattr(nas, "refresh_index_from_nas", lambda: hosts.append(settings.nas_host()))
    nas.start_index_refresh().join(5)
    assert hosts == ["nas-away.invalid"]


@pytest.mark.asyncio
async def test_parallel_requests_share_one_search(away, tvs):
    """The lock keeps one connection per TV."""
    await home_net.home_state()
    replies = await asyncio.gather(*(local_cast.get_state(5) for _ in range(4)))
    assert all(reply["ok"] for reply in replies)
    assert tvs.searches == 1
