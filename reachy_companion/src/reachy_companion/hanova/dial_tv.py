"""Play YouTube on a smart TV that is not a Chromecast, through DIAL and YouTube's own remote API.

Many TVs (Samsung, LG) answer DIAL: a discovery reply, and a small HTTP service
on the TV that starts its YouTube app. The app then gives a screen id, and with
it YouTube's "lounge" service -- what a phone's cast button uses -- reads the
player and sends play, pause, seek and stop. Only YouTube works this way; such a
TV has no way to be handed a URL of ours.

`local_cast` chooses the TV and calls this module from a worker thread, one call
at a time. Everything here is synchronous and bounded: each operation has one
time budget that all its requests share.

An address learned from the network is used only when it is plain HTTP on the
private address that answered, and redirects are not followed. Nothing here logs
a TV's name or address, a screen id, a token or a video id.
"""

from __future__ import annotations
import re
import html
import json
import math
import time
import socket
import logging
import ipaddress
import threading
from typing import Any, Dict, List, Tuple, TypeVar, Callable
from datetime import datetime, timezone
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from reachy_companion.hanova import redact
from reachy_companion.http_tls import tls_context


logger = logging.getLogger(__name__)
# httpx logs every request URL at info level; these carry the TV's address and the lounge token.
logging.getLogger("httpx").setLevel(logging.WARNING)

_T = TypeVar("_T")

_SSDP = ("239.255.255.250", 1900)
_DIAL_SERVICE = "urn:dial-multiscreen-org:service:dial:1"
_SEARCH_S = 3.0
_SEARCH_REPEAT_S = 1.0  # UDP gets lost on Wi-Fi, so the question is asked again
_DESCRIBE_S = 2.5  # for reading every answering device's description together
_MAX_DEVICES = 8

_CONNECT_S = 2.0
_HTTP_S = 4.0
_MAX_BODY = 1_000_000
# With the two limits above, a request begun just inside the budget still ends within
# `local_cast._COMMAND_S`.
_COMMAND_BUDGET_S = 6.0
_START_BUDGET_S = 30.0
# A 2017 Samsung asks on its screen, for 30 s, whether a device new to it may connect, and answers
# the launch only after that (401 when nobody allows it). The wait covers the question.
_APP_START_S = 28.0
_REFUSED = frozenset({401, 403})
_LAUNCH_PLAYS_S = 5.0  # how long the DIAL launch gets to play the video by itself
_POLL_S = 0.5

_YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{6,20}")
_LOUNGE = "https://www.youtube.com/api/lounge/"
_TOKEN_URL = _LOUNGE + "pairing/get_lounge_token_batch"
_BIND_URL = _LOUNGE + "bc/bind"
# The remote's self-description, as `casttube` sends it; the TV may show the name when it connects.
_REMOTE: Dict[str, Any] = {
    "device": "REMOTE_CONTROL", "id": "aaaaaaaaaaaaaaaaaaaaaaaaaa", "name": "Reachy",
    "mdx-version": 3, "pairing_type": "cast", "app": "android-phone-13.14.55",
}
# A session falls out of step after about 30 s (casttube's note), and its events carry the
# position as of the event, so an older one is opened again before use.
_SESSION_MAX_AGE_S = 20.0
# After a session opens, the app reports what it is playing a moment later, not in the reply
# (seen on a 2017 Samsung: absent 0.1 s after, there by 0.2 s).
_SETTLE_S = 2.0
_SETTLE_POLL_S = 0.2
_STALE = frozenset({400, 401, 404, 410})

_PLAYER_STATES = {"": "idle", "-1": "idle", "0": "idle", "1": "playing", "2": "paused", "3": "buffering"}


class TvHttpError(RuntimeError):
    """An HTTP status other than success, kept as a field so `redact.error` can show it."""

    def __init__(self, status_code: int) -> None:
        """Keep the status; the address stays out of the message."""
        super().__init__("the request was refused")
        self.status_code = status_code


class AppNotRunning(RuntimeError):
    """The TV's YouTube app is not running, or has not given its screen id."""


class AppNotOpened(AppNotRunning):
    """The TV was asked to open its YouTube app and did not: refused, or not allowed on its screen."""


@dataclass(frozen=True)
class DialDevice:
    """A TV that answered discovery."""

    friendly_name: str
    host: str
    apps_url: str


@dataclass(frozen=True)
class App:
    """What the TV says about its YouTube app."""

    running: bool
    screen_id: str


@dataclass(frozen=True)
class Playback:
    """What the lounge says the YouTube app is showing."""

    video_id: str | None = None
    code: str = ""
    position_s: float | None = None

    @property
    def state(self) -> str:
        """Return the media_player state; an unlisted code (an ad) counts as buffering."""
        return _PLAYER_STATES.get(self.code, "buffering") if self.video_id else "idle"


class _Budget:
    """The time one operation has left, shared by its requests."""

    def __init__(self, seconds: float) -> None:
        self._end = time.monotonic() + seconds

    def left(self) -> float:
        return self._end - time.monotonic()


# --- HTTP ------------------------------------------------------------------
def _client() -> httpx.Client:
    """Return the HTTP client. A seam tests replace."""
    return httpx.Client(verify=tls_context(), follow_redirects=False, trust_env=False, timeout=_HTTP_S)


def _beside(work: Callable[[], None]) -> None:
    """Run *work* beside the caller (the tests' seam)."""
    threading.Thread(target=work, name="dial-launch", daemon=True).start()


def _request(
    client: httpx.Client, method: str, url: str, budget: _Budget, *, patient: bool = False, **kwargs: Any
) -> Tuple[httpx.Headers, str]:
    """Make one bounded request and return its headers and text; raise on any status but 2xx.

    A *patient* request waits for its answer as long as the budget lasts.
    """
    left = budget.left()
    if left <= 0:
        raise TimeoutError
    timeout = httpx.Timeout(left if patient else min(_HTTP_S, left), connect=min(_CONNECT_S, left))
    with client.stream(method, url, timeout=timeout, **kwargs) as response:
        if not 200 <= response.status_code < 300:
            raise TvHttpError(response.status_code)
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            # httpx limits the wait for each chunk, not their sum.
            if budget.left() <= 0:
                raise TimeoutError
            if len(body) > _MAX_BODY:
                raise ValueError("the reply is too long")
        return response.headers, body.decode("utf-8", "replace")


# --- Discovery -------------------------------------------------------------
def _search() -> List[Tuple[str, str]]:
    """Ask the network for DIAL devices; return each answer's (LOCATION, sender address). A seam tests replace."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(_SSDP)  # sends nothing; it tells which of our addresses faces the LAN
        own = str(probe.getsockname()[0])
    question = (
        f"M-SEARCH * HTTP/1.1\r\nHOST: {_SSDP[0]}:{_SSDP[1]}\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: {_DIAL_SERVICE}\r\n\r\n"
    ).encode("ascii")
    answers: List[Tuple[str, str]] = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((own, 0))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own))
        sock.settimeout(0.2)
        end = time.monotonic() + _SEARCH_S
        ask_at = 0.0
        while time.monotonic() < end:
            if time.monotonic() >= ask_at:
                sock.sendto(question, _SSDP)
                ask_at = time.monotonic() + _SEARCH_REPEAT_S
            try:
                data, sender = sock.recvfrom(4096)
            except TimeoutError:
                continue
            answer = (_location(data), str(sender[0]))
            if answer[0] and answer not in answers:
                answers.append(answer)
    return answers


def _location(answer: bytes) -> str:
    """Return the LOCATION of one DIAL discovery answer, or ""."""
    headers: Dict[str, str] = {}
    for line in answer.decode("utf-8", "replace").splitlines()[1:]:
        key, _, value = line.partition(":")
        headers[key.strip().lower()] = value.strip()
    return headers.get("location", "") if headers.get("st") == _DIAL_SERVICE else ""


def _is_on(url: str, sender: str) -> bool:
    """Return whether *url* is plain HTTP on the private IPv4 address that answered."""
    try:
        parts = urlsplit(url)
        address = ipaddress.IPv4Address(parts.hostname or "")
        parts.port  # noqa: B018 - raises on a malformed port
    except ValueError:
        return False
    private = address.is_private and not (address.is_loopback or address.is_link_local or address.is_unspecified)
    return parts.scheme == "http" and parts.username is None and private and str(address) == sender


def _tag(xml: str, name: str) -> str:
    """Return the text of the first <name> element, whatever its namespace, or ""."""
    found = re.search(rf"<(?:[\w.-]+:)?{name}(?:\s[^>]*)?>([^<]*)<", xml)
    return " ".join(html.unescape(found.group(1)).split()) if found else ""


def _describe(client: httpx.Client, location: str, sender: str, budget: _Budget) -> DialDevice | None:
    """Read one device's name and application address; None when either address is unsafe."""
    if not _is_on(location, sender):
        return None
    headers, xml = _request(client, "GET", location, budget)
    apps_url = headers.get("Application-URL", "").strip()
    if not _is_on(apps_url, sender):
        return None
    return DialDevice(_tag(xml, "friendlyName") or "TV", sender, apps_url.rstrip("/") + "/")


def discover() -> List[DialDevice]:
    """Return the DIAL TVs on this network, one per address. Blocking."""
    answers = _search()
    found: Dict[str, DialDevice] = {}
    budget = _Budget(_DESCRIBE_S)
    with _client() as client:
        for location, sender in answers[:_MAX_DEVICES]:
            if sender in found:
                continue
            try:
                device = _describe(client, location, sender, budget)
            except Exception as exc:  # noqa: BLE001 - one odd device must not hide the others
                logger.info("dial tv: a device could not be read: %s", redact.error(exc))
                continue
            if device is not None:
                found[sender] = device
    return list(found.values())


# --- The lounge ------------------------------------------------------------
def _messages(text: str) -> List[List[Any]]:
    """Return the `[name, payload, ...]` messages of every chunk of a lounge reply, in order.

    A reply is a run of JSON lists with a length line before each. What the
    length counts is not known, so each list is read to its own end instead.
    Reading stops at the first list that does not parse.
    """
    decoder = json.JSONDecoder()
    messages: List[List[Any]] = []
    first = at = text.find("[")
    while at >= 0:
        try:
            batch, end = decoder.raw_decode(text, at)
        except ValueError:
            if at == first:
                raise  # nothing readable is not the same as nothing playing
            break
        for item in batch:
            if isinstance(item, list) and len(item) == 2 and isinstance(item[1], list) and item[1]:
                messages.append(item[1])
        at = text.find("[", end)
    return messages


def _playback(messages: List[List[Any]]) -> Playback:
    """Fold the player messages, oldest first, into what is on the screen now."""
    now: Dict[str, Any] = {}
    for name, *rest in messages:
        payload = rest[0] if rest and isinstance(rest[0], dict) else {}
        if name == "nowPlaying":
            now = dict(payload)
        elif name == "onStateChange":
            now.update({key: value for key, value in payload.items() if value not in (None, "")})
    try:
        position: float | None = float(now["currentTime"])
    except (KeyError, TypeError, ValueError):
        position = None
    if position is not None and not math.isfinite(position):
        position = None
    return Playback(str(now.get("videoId") or "") or None, str(now.get("state") or ""), position)


class Lounge:
    """One remote-control session with the YouTube app behind a screen id."""

    def __init__(self, client: httpx.Client, screen_id: str, budget: _Budget) -> None:
        """Get the screen's token; `bind` opens the session."""
        self.screen_id = screen_id
        self._client = client
        _, text = _request(client, "POST", _TOKEN_URL, budget, data={"screen_ids": screen_id})
        self._token = str(json.loads(text)["screens"][0]["loungeToken"])
        self._ids: Dict[str, str] = {}
        self._first: List[List[Any]] = []
        self._bound_at = -math.inf
        self._sent = 0
        self._reported = False

    def _post(self, params: Dict[str, Any], data: Dict[str, Any], budget: _Budget) -> str:
        headers = {
            "Origin": "https://www.youtube.com/", "X-YouTube-LoungeId-Token": self._token,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        return _request(self._client, "POST", _BIND_URL, budget, params=params, data=data, headers=headers)[1]

    def is_fresh(self) -> bool:
        """Return whether the session is young enough to be used as it is."""
        return time.monotonic() - self._bound_at < _SESSION_MAX_AGE_S

    def bind(self, budget: _Budget) -> None:
        """Open the session, or open it again."""
        self._bound_at = -math.inf
        text = self._post({"RID": 0, "VER": 8, "CVER": 1}, _REMOTE, budget)
        sid, gsession = (re.search(rf'\["{key}",\s*"(.*?)"', text) for key in ("c", "S"))
        if sid is None or gsession is None:
            raise ValueError("the lounge gave no session")
        self._ids = {"SID": sid.group(1), "gsessionid": gsession.group(1)}
        self._first = _messages(text)
        self._sent = 0
        self._bound_at = time.monotonic()
        self._reported = False

    def read(self, budget: _Budget) -> Playback:
        """Return what the app is showing."""
        params = {
            **self._ids, "loungeIdToken": self._token, "RID": "rpc", "TYPE": "xmlhttp", "t": 1, "AID": 5, "CI": 1,
            "VER": 8, "v": 2, **_REMOTE,
        }
        # This call answers from message 6 on; the earlier ones came with the bind.
        while True:
            messages = self._first + _messages(self._post(params, {}, budget))
            # A new session has not said what is playing yet: silence is not "nothing is playing".
            self._reported = self._reported or any(message[0] == "nowPlaying" for message in messages)
            waited = time.monotonic() - self._bound_at
            if self._reported or waited >= _SETTLE_S or budget.left() <= _SETTLE_POLL_S:
                return _playback(messages)
            time.sleep(_SETTLE_POLL_S)

    def send(self, action: str, fields: Dict[str, Any], budget: _Budget) -> None:
        """Send one player command."""
        # As casttube names them: `req0__sc` for the action, `req0_videoId` for a field.
        prefix = f"req{self._sent}"
        form = {"count": 1, f"{prefix}__sc": action, **{f"{prefix}{key}": value for key, value in fields.items()}}
        self._post({**self._ids, "RID": self._sent + 1, "VER": 8, "CVER": 1}, form, budget)
        self._sent += 1


# --- The TV ----------------------------------------------------------------
class DialTv:
    """A chosen DIAL TV, in the shape `local_cast` drives."""

    takes_urls = False

    def __init__(self, device: DialDevice) -> None:
        """Keep the TV's address; nothing is sent."""
        self.name = device.friendly_name
        self._app_url = device.apps_url + "YouTube"
        self._client = _client()
        self._lounge: Lounge | None = None
        self._answers = True
        self._last: Playback | None = None
        self._last_at = ""
        self._launch_status: int | None = None

    def alive(self) -> bool:
        """Return whether the TV answered its last DIAL request; if not, it is looked for again."""
        return self._answers

    def close(self) -> None:
        """Close the HTTP connections."""
        self._client.close()

    # -- the steps of a start, in order --
    def launch(self, video_id: str, budget: _Budget) -> None:
        """Ask the TV to open its YouTube app on this video, without waiting for the answer.

        The answer can take as long as a question on the TV's screen stays up, so
        the request is left open beside the wait for the app. `_launch_status` is
        its HTTP status once there is one.
        """
        if budget.left() <= 0:
            raise TimeoutError
        self._launch_status = None

        def ask() -> None:
            try:
                _request(
                    self._client, "POST", self._app_url, budget, patient=True,
                    content=f"v={video_id}".encode("ascii"), headers={"Content-Type": "text/plain; charset=utf-8"},
                )
                self._launch_status = 201
            except TvHttpError as exc:
                self._launch_status = exc.status_code
            except Exception as exc:  # noqa: BLE001 - the wait for the app decides the outcome
                logger.info("dial tv: the launch request got no answer: %s", redact.error(exc))

        _beside(ask)

    def app(self, budget: _Budget) -> App:
        """Ask the TV about its YouTube app."""
        self._answers = False
        _, xml = _request(self._client, "GET", self._app_url, budget)
        self._answers = True
        return App(_tag(xml, "state").lower() == "running", _tag(xml, "screenId"))

    def wait_until_running(self, budget: _Budget) -> App:
        """Wait for the app to run and give its screen id."""
        end = time.monotonic() + _APP_START_S
        while True:
            try:
                app = self.app(budget)
                if app.running and app.screen_id:
                    return app
            except (httpx.HTTPError, TvHttpError) as exc:
                # A TV that is busy starting the app can miss a request.
                logger.info("dial tv: no answer while the app starts: %s", redact.error(exc))
            if self._launch_status in _REFUSED:
                logger.info("dial tv: the TV refused the launch (%s)", self._launch_status)
                raise AppNotOpened("the TV refused to open the YouTube app")
            if min(end - time.monotonic(), budget.left()) <= _POLL_S:
                raise AppNotOpened("the YouTube app did not start")
            time.sleep(_POLL_S)

    def launch_played(self, screen_id: str, video_id: str, budget: _Budget) -> bool:
        """Watch for a few seconds whether the launch alone plays the video."""
        end = time.monotonic() + _LAUNCH_PLAYS_S
        while True:
            now = self._in_lounge(lambda lounge: lounge.read(budget), budget, screen_id)
            if now.video_id == video_id and now.state in ("playing", "buffering"):
                return True
            if time.monotonic() + _POLL_S >= end:
                return False
            time.sleep(_POLL_S)

    def set_playlist(self, video_id: str, budget: _Budget) -> None:
        """Play the video through the lounge."""
        fields = {"_videoId": video_id, "_currentTime": "0", "_currentIndex": -1, "_audioOnly": "false", "_listId": ""}
        self._in_lounge(lambda lounge: lounge.send("setPlaylist", fields, budget), budget)

    # -- what `local_cast` calls --
    def play(self, fields: Dict[str, Any]) -> None:
        """Start a YouTube video."""
        video_id = str(fields.get("youtube_id") or "")
        if not _YOUTUBE_ID.fullmatch(video_id):
            raise ValueError("not a YouTube id")
        budget = _Budget(_START_BUDGET_S)
        try:
            app = self.app(budget)
        except (httpx.HTTPError, TvHttpError):
            app = App(False, "")
        if app.running and app.screen_id:
            # An open app is sent the video: this TV leaves a launch request unanswered then.
            self.set_playlist(video_id, budget)
            logger.info("dial tv: sent the video to the running app")
            return
        self.launch(video_id, budget)
        app = self.wait_until_running(budget)
        if self.launch_played(app.screen_id, video_id, budget):
            logger.info("dial tv: the app launch started the video")
            return
        self.set_playlist(video_id, budget)
        logger.info("dial tv: the launch did not start the video; sent it to the running app")

    def command(self, service: str, data: Dict[str, Any]) -> None:
        """Carry out one media_player service."""
        fields: Dict[str, Any] = {}
        if service == "media_pause":
            action = "pause"
        elif service == "media_play":
            action = "play"
        elif service in ("media_stop", "turn_off"):
            # The app stays open: the person may have been using it.
            action = "stopVideo"
        elif service == "media_seek":
            action, fields = "seekTo", {"_newTime": float(data["seek_position"])}
        else:
            raise ValueError("unsupported media_player service")
        budget = _Budget(_COMMAND_BUDGET_S)
        self._in_lounge(lambda lounge: lounge.send(action, fields, budget), budget)

    def state(self) -> Dict[str, Any]:
        """Describe the TV the way Home Assistant does."""
        budget = _Budget(_COMMAND_BUDGET_S)
        try:
            app = self.app(budget)
        except (httpx.HTTPError, TvHttpError, TimeoutError) as exc:
            logger.info("dial tv: the TV did not answer: %s", redact.error(exc))
            app = App(False, "")
        now = Playback()
        if app.running and app.screen_id:
            now = self._in_lounge(lambda lounge: lounge.read(budget), budget, app.screen_id)
        # Within one session the last event is repeated until the next one, so its
        # position is as of when it was first read, not of this read.
        if now != self._last:
            self._last, self._last_at = now, datetime.now(timezone.utc).isoformat()
        return {
            "state": now.state if app.running else "off",
            "attributes": {
                "app_name": "YouTube",
                "media_title": None,
                "media_content_id": now.video_id,
                "media_position": now.position_s,
                "media_position_updated_at": self._last_at if now.position_s is not None else None,
            },
        }

    # -- the lounge session --
    def _in_lounge(self, call: Callable[[Lounge], _T], budget: _Budget, screen_id: str = "") -> _T:
        """Run *call* in the session: as it is, then bound again, then with a new token, then give up."""
        if self._lounge is not None and screen_id and self._lounge.screen_id != screen_id:
            self._lounge = None
        for prepare in (self._current, self._rebound):
            try:
                return call(prepare(budget))
            except TvHttpError as exc:
                if exc.status_code not in _STALE:
                    raise
                logger.info("dial tv: the session was refused: %s", redact.error(exc))
        return call(self._renewed(budget))

    def _current(self, budget: _Budget) -> Lounge:
        if self._lounge is None:
            return self._renewed(budget)
        if not self._lounge.is_fresh():
            self._lounge.bind(budget)
        return self._lounge

    def _rebound(self, budget: _Budget) -> Lounge:
        if self._lounge is None:
            return self._renewed(budget)
        self._lounge.bind(budget)
        return self._lounge

    def _renewed(self, budget: _Budget) -> Lounge:
        self._lounge = None
        app = self.app(budget)
        if not app.running or not app.screen_id:
            raise AppNotRunning("the YouTube app is not running")
        self._lounge = Lounge(self._client, app.screen_id, budget)
        self._lounge.bind(budget)
        return self._lounge
