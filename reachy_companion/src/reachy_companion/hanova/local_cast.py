"""Cast straight to a TV on the network Reachy is on, without Home Assistant (D-063).

Away from home there is no Home Assistant to cast through, but the TV next to
Reachy is on the same Wi-Fi. This module answers the three calls `ha_client`
makes about a TV -- run a cast script, call a media_player service, read the
state -- in Home Assistant's own reply shapes, for the one entity id
`settings.AWAY_CAST_ENTITY`. Everything built on those calls (confirmation,
stop, pause, resume, the kept place) therefore works on both routes unchanged.

Which TV: the one `nas play` was given by name, else `HANOVA_AWAY_CAST`, else
the only one with a screen. With several and no name nothing is cast: family
videos must not appear on a stranger's TV because it answered first.

Two kinds of TV are found, side by side: a Chromecast or Google TV, which plays
anything, and a smart TV that answers DIAL (`dial_tv`), which plays only
YouTube. A box that is both is used as a Chromecast.

PyChromecast is synchronous and keeps a socket thread, so every call runs in a
worker thread behind one lock, and the connection is kept between calls.
Nothing here logs a TV's name or address.
"""

from __future__ import annotations
import time
import asyncio
import logging
import threading
from typing import Any, Dict, List, Callable, Protocol
from concurrent.futures import ThreadPoolExecutor

from reachy_companion.hanova import redact, dial_tv, settings


logger = logging.getLogger(__name__)
# The library logs device names and addresses at warning level.
logging.getLogger("pychromecast").setLevel(logging.CRITICAL)

_DISCOVER_S = 6.0
# Answers from several TVs arrive within a second of each other; without a name
# to look for, wait this long after the first so "the only one" is a fact.
_DISCOVER_SETTLE_S = 2.5
_CONNECT_S = 8.0
_COMMAND_S = 10.0

_YOUTUBE_ONLY = (
    "The TV here is not a Chromecast, so only YouTube videos can be sent to it. Nothing was sent. Tell the person "
    "that family videos and pictures need a Chromecast or Google TV."
)
_ALLOW_ON_TV = (
    "The TV did not open its YouTube app. The first time, it asks on its own screen whether to allow the "
    "connection: tell the person to choose Allow with the TV remote, or to open YouTube on the TV, and then "
    "to ask again. Nothing is playing yet."
)


class TvLink(Protocol):
    """A kept connection to one TV, of either kind."""

    takes_urls: bool

    @property
    def name(self) -> str:
        """Return the TV's own name."""

    def alive(self) -> bool:
        """Return whether the connection can still be used."""

    def play(self, fields: Dict[str, Any]) -> None:
        """Start a YouTube id, or a URL when `takes_urls`."""

    def command(self, service: str, data: Dict[str, Any]) -> None:
        """Carry out one media_player service."""

    def state(self) -> Dict[str, Any]:
        """Return a Home Assistant state object."""

    def close(self) -> None:
        """Let the TV go."""


_LOCK = threading.Lock()
_tv: TvLink | None = None
_wanted: str = ""
_found_as: str = ""  # the wanted name `_tv` was found by, which can be its DIAL name


class LocalCastError(RuntimeError):
    """A failure with `advice`, a sentence written here for the model to act on."""

    def __init__(self, advice: str) -> None:
        """Keep the advice as its own field, so no other exception's text can pass for it."""
        super().__init__("no TV was chosen")
        self.advice = advice


def choose(name: str) -> None:
    """Use the TV with this name from now on; blank keeps the current choice."""
    global _wanted
    if name.strip():
        _wanted = name.strip()


def _wanted_name() -> str:
    return _wanted or settings.away_cast()


def device_name() -> str | None:
    """Return the connected TV's own name, so Reachy can say where the video went."""
    tv = _tv
    return tv.name if tv is not None else None


def url_refusal() -> str | None:
    """Return the advice for a picture or family video when the connected TV plays only YouTube, else None."""
    tv = _tv
    return _YOUTUBE_ONLY if tv is not None and not tv.takes_urls else None


def _matches(friendly_name: str | None, wanted: str) -> bool:
    return wanted.casefold() in (friendly_name or "").casefold()


def _scan_casts(wanted: str) -> List[Any]:
    """Return every Cast device seen on this network, stopping early at one named *wanted*. Blocking."""
    import zeroconf
    from pychromecast.discovery import CastBrowser, SimpleCastListener

    zconf = zeroconf.Zeroconf()
    browser = CastBrowser(SimpleCastListener(), zconf)
    try:
        browser.start_discovery()
        deadline = time.monotonic() + _DISCOVER_S
        settled: float | None = None
        while time.monotonic() < deadline:
            seen = list(browser.devices.values())
            if wanted and any(_matches(info.friendly_name, wanted) for info in seen):
                break
            if seen and settled is None:
                settled = time.monotonic() + _DISCOVER_SETTLE_S
            if not wanted and settled is not None and time.monotonic() >= settled:
                break
            time.sleep(0.1)
        return list(browser.devices.values())
    finally:
        browser.stop_discovery()
        zconf.close()


def _screen(info: Any) -> Any:
    """Return how to reach this Cast device if it has a screen, else None."""
    from pychromecast.dial import get_cast_type
    from pychromecast.const import CAST_TYPE_CHROMECAST
    from pychromecast.models import CastInfo, HostServiceInfo

    # By address rather than mDNS name: the browser that found it is already closed.
    direct = CastInfo(
        {HostServiceInfo(info.host, info.port)}, info.uuid, info.model_name, info.friendly_name,
        info.host, info.port, info.cast_type, info.manufacturer,
    )
    if direct.cast_type is None:
        direct = get_cast_type(direct, None, timeout=4)
    return direct if direct.cast_type == CAST_TYPE_CHROMECAST else None


def _scan_dial() -> List[dial_tv.DialDevice]:
    try:
        return dial_tv.discover()
    except Exception as exc:  # noqa: BLE001 - a Chromecast can still be used
        logger.warning("local cast: looking for DIAL TVs failed: %s", redact.error(exc))
        return []


def _discover(wanted: str) -> List[Any]:
    """Return the TVs of both kinds on this network, by name when one is wanted. Blocking."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        casts, dials = pool.submit(_scan_casts, wanted), pool.submit(_scan_dial)
        by_host = {device.host: device for device in dials.result()}
        seen = casts.result()
    found: List[Any] = []
    for info in seen:
        twin = by_host.get(info.host)
        # A box that answers both ways can carry a different name in each.
        names = [info.friendly_name, twin.friendly_name if twin else None]
        if wanted and not any(_matches(name, wanted) for name in names):
            continue
        screen = _screen(info)
        if screen is not None:
            found.append(screen)
            by_host.pop(info.host, None)
    return found + [device for device in by_host.values() if not wanted or _matches(device.friendly_name, wanted)]


def _pick(screens: List[Any], wanted: str) -> Any:
    names = sorted({str(info.friendly_name) for info in screens})
    exact = [info for info in screens if wanted and str(info.friendly_name).casefold() == wanted.casefold()]
    if len(exact) == 1:
        return exact[0]
    if len(screens) == 1:
        return screens[0]
    if screens:
        raise LocalCastError(
            f"Several TVs are on this network: {', '.join(names)}. Nothing was sent. Ask which one: nas play "
            "takes its name in screen, and later videos and pictures go to the same TV."
        )
    raise LocalCastError(
        (f"No TV named {wanted} was" if wanted else "No TV was")
        + " found on the network Reachy is on. Nothing was sent. Tell the person the TV has to be on, and on the "
        "same Wi-Fi as Reachy; guest and hotel Wi-Fi often hides it."
    )


def _open(info: Any) -> Any:
    from pychromecast import Chromecast

    cast = Chromecast(cast_info=info, tries=1, timeout=5.0)
    try:
        cast.wait(timeout=_CONNECT_S)
    except Exception:
        cast.disconnect(timeout=1)
        raise
    return cast


class _Chromecast:
    """A connected Chromecast as a `TvLink`."""

    takes_urls = True

    def __init__(self, cast: Any) -> None:
        self._cast = cast

    @property
    def name(self) -> str:
        return str(self._cast.cast_info.friendly_name)

    def alive(self) -> bool:
        return bool(self._cast.socket_client.is_connected)

    def play(self, fields: Dict[str, Any]) -> None:
        _play(self._cast, fields)

    def command(self, service: str, data: Dict[str, Any]) -> None:
        _command(self._cast, service, data)

    def state(self) -> Dict[str, Any]:
        return _state(self._cast)

    def close(self) -> None:
        self._cast.disconnect(timeout=1)


def _link(info: Any) -> TvLink:
    return dial_tv.DialTv(info) if isinstance(info, dial_tv.DialDevice) else _Chromecast(_open(info))


def _drop() -> None:
    global _tv
    tv, _tv = _tv, None
    if tv is not None:
        try:
            tv.close()
        except Exception as exc:  # noqa: BLE001 - it is being thrown away
            logger.info("local cast: closing the old connection failed: %s", redact.error(exc))


def _connected() -> TvLink:
    """Return a live connection to the chosen TV, finding it first when needed. Holds `_LOCK`."""
    global _tv, _found_as
    wanted = _wanted_name()
    if _tv is not None:
        if _tv.alive() and (not wanted or wanted == _found_as or _matches(_tv.name, wanted)):
            return _tv
        _drop()
    _tv = _link(_pick(_discover(wanted), wanted))
    _found_as = wanted
    logger.info("local cast: connected to a TV")
    return _tv


def _run(work: Callable[[TvLink], Any]) -> Dict[str, Any]:
    """Run one blocking operation on the TV and shape it like a Home Assistant reply."""
    if not _LOCK.acquire(timeout=_COMMAND_S):
        return {"ok": False, "error": "the TV is still busy with the previous request"}
    try:
        return {"ok": True, "result": work(_connected())}
    except LocalCastError as exc:
        return {"ok": False, "error": "no TV was chosen", "tv_error": exc.advice}
    except Exception as exc:  # noqa: BLE001 - the never-raises contract of ha_client
        # A refused command leaves a good connection; `_connected` replaces a dead one.
        logger.warning("local cast failed: %s", redact.error(exc))
        return {"ok": False, "error": redact.error(exc)}
    finally:
        _LOCK.release()


async def _in_thread(work: Callable[[TvLink], Any], timeout_s: float) -> Dict[str, Any]:
    try:
        return await asyncio.wait_for(asyncio.to_thread(_run, work), timeout=timeout_s)
    except asyncio.TimeoutError:
        return {"ok": False, "error": "the TV did not answer in time"}


def _play(cast: Any, fields: Dict[str, Any]) -> None:
    if fields.get("youtube_id"):
        from pychromecast.quick_play import quick_play

        quick_play(cast, "youtube", {"media_id": str(fields["youtube_id"])}, timeout=_COMMAND_S)
        return
    cast.media_controller.play_media(
        str(fields["url"]),
        str(fields.get("media_type") or "video/mp4"),
        title=str(fields.get("title") or "") or None,
        stream_type="BUFFERED",
    )


def _command(cast: Any, service: str, data: Dict[str, Any]) -> None:
    media = cast.media_controller
    if service == "media_stop":
        media.stop(timeout=_COMMAND_S)
    elif service == "turn_off":
        cast.quit_app(timeout=_COMMAND_S)
    elif service == "media_pause":
        media.pause(timeout=_COMMAND_S)
    elif service == "media_play":
        media.play(timeout=_COMMAND_S)
    elif service == "media_seek":
        media.seek(float(data["seek_position"]), timeout=_COMMAND_S)
    else:
        raise ValueError("unsupported media_player service")


def _state(cast: Any) -> Dict[str, Any]:
    """Describe the TV the way Home Assistant's cast integration does."""
    media = cast.media_controller
    app_id = getattr(cast.status, "app_id", None)
    if app_id and media.is_active:
        # Asks for a fresh position; the reply lands before the next poll reads it.
        media.update_status()
    status = media.status
    states = {"PLAYING": "playing", "BUFFERING": "buffering", "PAUSED": "paused"}
    state = states.get(status.player_state, "idle") if app_id else "off"
    updated = status.last_updated
    return {
        "state": state,
        "attributes": {
            "app_name": getattr(cast.status, "display_name", None),
            "media_title": status.title,
            "media_content_id": status.content_id,
            "media_position": status.current_time if state != "off" else None,
            "media_position_updated_at": updated.isoformat() if updated else None,
        },
    }


def _start(tv: TvLink, fields: Dict[str, Any]) -> None:
    if not fields.get("youtube_id") and not tv.takes_urls:
        raise LocalCastError(_YOUTUBE_ONLY)
    try:
        tv.play(fields)
    except dial_tv.AppNotOpened:
        raise LocalCastError(_ALLOW_ON_TV) from None


async def run_script(fields: Dict[str, Any], timeout_s: float) -> Dict[str, Any]:
    """Stand in for the operator's cast scripts: play a URL or a YouTube id."""
    return await _in_thread(lambda tv: _start(tv, fields), timeout_s)


async def call_service(service: str, data: Dict[str, Any], timeout_s: float) -> Dict[str, Any]:
    """Stand in for one `media_player` service."""
    return await _in_thread(lambda tv: tv.command(service, data), timeout_s)


async def get_state(timeout_s: float) -> Dict[str, Any]:
    """Stand in for the TV entity's state object."""
    return await _in_thread(lambda tv: tv.state(), timeout_s)


def reset() -> None:
    """Close the connection and forget the chosen TV (**tests only**)."""
    global _wanted
    with _LOCK:
        _wanted = ""
        _drop()
