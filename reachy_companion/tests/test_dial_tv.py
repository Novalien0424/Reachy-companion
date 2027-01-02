"""YouTube on a DIAL smart TV: discovery, the start order, commands, state and stale sessions.

No network: the SSDP search (`_search`) and the HTTP client (`_client`) are
replaced, the client by one whose transport is a fake TV and a fake lounge.
"""

import re
import json
import socket
import logging
import threading
from urllib.parse import parse_qs

import httpx
import pytest

from reachy_companion.hanova import dial_tv


HOST = "198.51.100.5"
LOCATION = f"http://{HOST}:7678/nservice/"
NAME = "[TV] Example 6 Series (65)"
VIDEO = "dQw4w9WgXcQ"
OTHER = "aaaaaaaaaaa"
SCREEN = "SCREEN_q9"


class FakeTv:
    """A TV with a YouTube app, and the lounge service in front of it."""

    def __init__(self):
        """Start with an idle, running app."""
        self.calls = []
        self.running = True
        self.screen = SCREEN
        self.launch_plays = True
        self.polls_to_start = 2
        self.now = {}
        self.events = []  # further messages after nowPlaying
        self.silent = 0  # state replies that come before the app has said what it plays
        self.launch_hangs = False
        self.launch_status = 201
        self.refuse = []  # statuses for the next calls made inside a session
        self.apps_url = f"http://{HOST}:8080/ws/apps/"
        self.down = False
        self.forms = []

    def names(self):
        """Return the calls without the app polls."""
        return [call for call in self.calls if call != "app"]

    def handle(self, request):
        """Answer one request and write down what it was."""
        if request.url.host == HOST:
            return self._on_tv(request)
        assert request.url.host == "www.youtube.com", request.url
        form = {key: values[0] for key, values in parse_qs(request.content.decode(), keep_blank_values=True).items()}
        if request.url.path.endswith("get_lounge_token_batch"):
            assert form == {"screen_ids": self.screen}
            self.calls.append("token")
            return httpx.Response(200, json={"screens": [{"loungeToken": "TOKEN_q9"}]})
        assert request.headers["X-YouTube-LoungeId-Token"] == "TOKEN_q9"
        params = request.url.params
        if "SID" not in params:
            self.calls.append("bind")
            return self._reply([[0, ["c", "SID_q9", "", 8]], [1, ["S", "GS_q9"]]])
        assert (params["SID"], params["gsessionid"]) == ("SID_q9", "GS_q9")
        action = "state" if params["RID"] == "rpc" else form[f"req{int(params['RID']) - 1}__sc"]
        if self.refuse:
            status = self.refuse.pop(0)
            self.calls.append(f"{action}:{status}")
            return httpx.Response(status)
        self.calls.append(action)
        if action == "state" and self.silent > 0:
            self.silent -= 1
            return httpx.Response(200, text=_chunk([6, ["noop"]]))
        if action == "state":
            return httpx.Response(200, text=_chunk([6, ["nowPlaying", self.now]]) + _chunk([7, ["noop"]], *self.events))
        self.forms.append((params["RID"], form))
        self._obey(action, form)
        return self._reply([])

    def _on_tv(self, request):
        if self.down:
            raise httpx.ConnectTimeout("SENTINEL")
        if request.url.path == "/nservice/":
            xml = f'<?xml version="1.0"?><root xmlns="u"><device><friendlyName>{NAME}</friendlyName></device></root>'
            return httpx.Response(200, text=xml, headers={"Application-URL": self.apps_url})
        assert request.url.path == "/ws/apps/YouTube"
        if request.method == "POST":
            assert request.headers["Content-Type"] == "text/plain; charset=utf-8"
            self.calls.append("launch")
            if self.launch_hangs:
                raise httpx.ReadTimeout("SENTINEL")
            if self.launch_status != 201:
                return httpx.Response(self.launch_status)
            if self.launch_plays:
                self.now = {"videoId": request.content.decode().removeprefix("v="), "state": "1", "currentTime": "0.5"}
            return httpx.Response(201)
        self.calls.append("app")
        if not self.running and "launch" in self.calls and self.launch_status == 201:
            self.polls_to_start -= 1
            self.running = self.polls_to_start <= 0
        extra = f"<additionalData><screenId>{self.screen}</screenId></additionalData>" if self.running else ""
        state = "running" if self.running else "stopped"
        return httpx.Response(200, text=f'<service xmlns="urn:dial"><state>{state}</state>{extra}</service>')

    def _obey(self, action, form):
        if action == "setPlaylist":
            video_id = next(value for key, value in form.items() if re.fullmatch(r"req\d+_videoId", key))
            self.now = {"videoId": video_id, "state": "1", "currentTime": "0"}
        elif action == "seekTo":
            self.now["currentTime"] = next(value for key, value in form.items() if re.fullmatch(r"req\d+_newTime", key))
        elif action == "stopVideo":
            self.now = {}
        elif action in ("pause", "play"):
            self.now["state"] = "2" if action == "pause" else "1"

    @staticmethod
    def _reply(messages):
        text = json.dumps(messages)
        return httpx.Response(200, text=f"{len(text)}\n{text}\n")


@pytest.fixture
def tv(monkeypatch):
    """One fake TV behind the module's two seams, with no real waiting."""
    fake = FakeTv()
    monkeypatch.setattr(dial_tv, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handle)))
    monkeypatch.setattr(dial_tv, "_search", lambda: [(LOCATION, HOST)])
    monkeypatch.setattr(dial_tv, "_POLL_S", 0.01)
    monkeypatch.setattr(dial_tv, "_APP_START_S", 0.1)
    monkeypatch.setattr(dial_tv, "_LAUNCH_PLAYS_S", 0.05)
    monkeypatch.setattr(dial_tv, "_SETTLE_POLL_S", 0.01)
    monkeypatch.setattr(dial_tv, "_beside", lambda work: work())
    return fake


def _link():
    return dial_tv.DialTv(dial_tv.DialDevice(NAME, HOST, f"http://{HOST}:8080/ws/apps/"))


# --- discovery -------------------------------------------------------------
def test_a_discovery_answer_gives_its_location():
    """Headers are read whatever their case; another service's answer is not a DIAL TV."""
    answer = f"HTTP/1.1 200 OK\r\nLocation: {LOCATION}\r\nST: {dial_tv._DIAL_SERVICE}\r\n\r\n"
    assert dial_tv._location(answer.encode()) == LOCATION
    assert dial_tv._location(answer.replace("dial:1", "other:1").encode()) == ""
    assert dial_tv._location(b"\xff\x00 nonsense") == ""


def test_the_search_asks_for_dial_and_keeps_who_answered(monkeypatch):
    """The real sockets, with a device on the loopback address."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as device:
        device.bind(("127.0.0.1", 0))
        device.settimeout(5)
        asked = []

        def answer():
            data, sender = device.recvfrom(4096)
            asked.append(data)
            reply = f"HTTP/1.1 200 OK\r\nLOCATION: {LOCATION}\r\nST: {dial_tv._DIAL_SERVICE}\r\n\r\n".encode()
            device.sendto(reply, sender)
            device.sendto(reply, sender)

        monkeypatch.setattr(dial_tv, "_SSDP", device.getsockname())
        monkeypatch.setattr(dial_tv, "_SEARCH_S", 0.5)
        thread = threading.Thread(target=answer)
        thread.start()
        assert dial_tv._search() == [(LOCATION, "127.0.0.1")]
        thread.join(5)
    assert asked[0].startswith(b"M-SEARCH * HTTP/1.1\r\n")
    assert f"ST: {dial_tv._DIAL_SERVICE}\r\n".encode() in asked[0]


def test_discovery_reads_the_name_and_the_application_address(monkeypatch, tv):
    """Two answers from one TV are one TV."""
    monkeypatch.setattr(dial_tv, "_search", lambda: [(LOCATION, HOST), (LOCATION + "?2", HOST)])
    assert dial_tv.discover() == [dial_tv.DialDevice(NAME, HOST, f"http://{HOST}:8080/ws/apps/")]


@pytest.mark.parametrize(
    ("url", "sender"),
    [
        ("http://198.51.100.6/d", HOST),  # another host
        ("http://8.8.8.8/d", "8.8.8.8"),  # a public address
        ("http://127.0.0.1/d", "127.0.0.1"),
        ("https://198.51.100.5/d", HOST),
        ("http://tv.local/d", HOST),
        ("http://x@198.51.100.5/d", HOST),
        ("http://198.51.100.5:port/d", HOST),
        ("", HOST),
    ],
)
def test_an_unsafe_address_is_never_requested(monkeypatch, tv, url, sender):
    """A reply cannot point Reachy at another machine."""
    def never(request):
        raise BaseException("must not be requested")  # noqa: TRY002

    monkeypatch.setattr(dial_tv, "_client", lambda: httpx.Client(transport=httpx.MockTransport(never)))
    monkeypatch.setattr(dial_tv, "_search", lambda: [(url, sender)])
    assert dial_tv.discover() == []


@pytest.mark.parametrize("apps_url", ["http://198.51.100.6:8080/ws/apps/", "http://8.8.8.8/", ""])
def test_an_unsafe_application_address_drops_the_tv(tv, apps_url):
    """The second address is held to the same rule."""
    tv.apps_url = apps_url
    assert dial_tv.discover() == []


def test_redirects_are_not_followed():
    """A TV cannot send a request elsewhere."""
    with dial_tv._client() as client:
        assert client.follow_redirects is False


# --- starting --------------------------------------------------------------
def test_a_start_from_a_stopped_app(tv):
    """Launch, wait for the app, open the lounge; the video already plays, so nothing more is sent."""
    tv.running = False
    _link().play({"youtube_id": VIDEO})
    assert tv.names() == ["launch", "token", "bind", "state"]
    assert tv.calls[:4] == ["app", "launch", "app", "app"], "asked until the app runs"


def test_a_start_in_a_running_app(tv):
    """An open app is sent the video and no launch: a 2017 Samsung leaves that launch unanswered."""
    tv.now = {"videoId": OTHER, "state": "1"}
    _link().play({"youtube_id": VIDEO})
    assert tv.names() == ["token", "bind", "setPlaylist"]
    assert tv.now["videoId"] == VIDEO


def test_an_unanswered_launch_is_not_a_failure(tv):
    """The TV may be starting the app all the same, so the wait for it goes on."""
    tv.running, tv.launch_hangs, tv.launch_plays = False, True, False
    _link().play({"youtube_id": VIDEO})
    assert tv.names()[:3] == ["launch", "token", "bind"]
    assert tv.names()[-1] == "setPlaylist" and tv.now["videoId"] == VIDEO


@pytest.mark.parametrize("before", [{}, {"videoId": OTHER, "state": "1"}, {"videoId": VIDEO, "state": "-1"}])
def test_a_launch_that_does_not_play_is_followed_by_set_playlist(tv, before):
    """An idle app, another video, or this one not started."""
    tv.running, tv.launch_plays, tv.now = False, False, before
    _link().play({"youtube_id": VIDEO})
    assert tv.names()[0] == "launch"
    assert tv.names()[-1] == "setPlaylist" and tv.names().count("setPlaylist") == 1
    # The field names are casttube's: two underscores before the action, one before a field.
    assert tv.forms == [("1", {
        "count": "1", "req0__sc": "setPlaylist", "req0_videoId": VIDEO, "req0_currentTime": "0",
        "req0_currentIndex": "-1", "req0_audioOnly": "false", "req0_listId": "",
    })]


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_launch_ends_the_wait_at_once(monkeypatch, tv, status):
    """Nobody allowed the connection on the TV's screen: that is known as soon as the TV says so."""
    monkeypatch.setattr(dial_tv, "_APP_START_S", 3600.0)
    tv.running, tv.launch_status = False, status
    with pytest.raises(dial_tv.AppNotOpened):
        _link().play({"youtube_id": VIDEO})
    assert tv.calls == ["app", "launch", "app"]


def test_the_launch_is_asked_beside_the_wait(monkeypatch, tv):
    """Its answer can take as long as a question on the TV's screen, so the wait does not queue behind it."""
    asked = []
    monkeypatch.setattr(dial_tv, "_beside", asked.append)
    tv.running = False
    with pytest.raises(dial_tv.AppNotOpened):
        _link().play({"youtube_id": VIDEO})
    assert len(asked) == 1 and "launch" not in tv.calls
    asked[0]()
    assert tv.calls[-1] == "launch"


def test_an_app_that_never_starts_ends_the_wait(tv):
    """The wait is bounded and the lounge is not touched."""
    tv.running, tv.polls_to_start = False, 10_000
    with pytest.raises(dial_tv.AppNotOpened):
        _link().play({"youtube_id": VIDEO})
    assert tv.names() == ["launch"]


@pytest.mark.parametrize("video_id", ["", "short", "a" * 21, "abc&v=12345", "../../etc", "abcdefghijk\n"])
def test_an_invalid_id_is_not_sent(tv, video_id):
    """The id goes into a request body, so only an id may pass."""
    with pytest.raises(ValueError, match="YouTube id"):
        _link().play({"youtube_id": video_id})
    assert tv.calls == []


# --- commands --------------------------------------------------------------
@pytest.mark.parametrize(
    ("service", "data", "form"),
    [
        ("media_pause", {}, {"req0__sc": "pause"}),
        ("media_play", {}, {"req0__sc": "play"}),
        ("media_stop", {}, {"req0__sc": "stopVideo"}),
        ("turn_off", {}, {"req0__sc": "stopVideo"}),
        ("media_seek", {"seek_position": 61.5}, {"req0__sc": "seekTo", "req0_newTime": "61.5"}),
    ],
)
def test_each_service_is_one_player_command(tv, service, data, form):
    """The app is never closed, not even by turn_off."""
    _link().command(service, data)
    assert tv.forms == [("1", {"count": "1", **form})]


def test_an_unknown_service_is_refused(tv):
    """Same answer as the Chromecast route."""
    with pytest.raises(ValueError, match="unsupported"):
        _link().command("volume_set", {})
    assert tv.calls == []


def test_commands_in_one_session_are_numbered(tv):
    """The second command of a session has its own number."""
    link = _link()
    link.command("media_pause", {})
    link.command("media_play", {})
    assert tv.names() == ["token", "bind", "pause", "play"]
    assert tv.forms[1] == ("2", {"count": "1", "req1__sc": "play"})


# --- state -----------------------------------------------------------------
@pytest.mark.parametrize(
    ("code", "state"),
    [("1", "playing"), ("2", "paused"), ("3", "buffering"), ("1081", "buffering"), ("0", "idle"), ("-1", "idle")],
)
def test_each_player_state(tv, code, state):
    """The shape is Home Assistant's."""
    tv.now = {"videoId": VIDEO, "state": code, "currentTime": "19.726", "duration": "205.589"}
    reply = _link().state()
    stamp = reply["attributes"].pop("media_position_updated_at")
    assert stamp.endswith("+00:00")
    assert reply == {"state": state, "attributes": {
        "app_name": "YouTube", "media_title": None, "media_content_id": VIDEO, "media_position": 19.726,
    }}


def test_a_later_state_change_wins(tv):
    """A change without a video id belongs to the video before it."""
    tv.now = {"videoId": VIDEO, "state": "3", "currentTime": "0"}
    tv.events = [[8, ["onStateChange", {"state": "2", "currentTime": "7.5"}]]]
    reply = _link().state()
    assert (reply["state"], reply["attributes"]["media_content_id"]) == ("paused", VIDEO)
    assert reply["attributes"]["media_position"] == 7.5


def _chunk(*messages):
    text = json.dumps(messages) + "\n"
    return f"{len(text)}\n{text}"


_STARTED = [6, ["nowPlaying", {"videoId": VIDEO, "state": "3", "currentTime": "0"}]]
_PAUSED = [7, ["onStateChange", {"state": "2", "currentTime": "7.5"}]]


@pytest.mark.parametrize(
    "body",
    [
        _chunk(_STARTED) + _chunk(_PAUSED),
        "999\n" + json.dumps([_STARTED]) + "\n1\n" + json.dumps([_PAUSED]),  # lengths are not relied on
        _chunk(_STARTED, _PAUSED) + "18\n[[9,[\"nowPlaying\",\n",  # the last one cut short
        _chunk(_STARTED, _PAUSED) + "12\n[[9, oops]]\n",
        json.dumps([_STARTED, _PAUSED]),  # one list, no length line
        json.dumps([_STARTED, _PAUSED], indent=1),
    ],
)
def test_every_chunk_of_a_reply_counts(body):
    """The TV's replies come in several chunks (measured 2027-01-02); reading ends at a broken one."""
    now = dial_tv._playback(dial_tv._messages(body))
    assert (now.video_id, now.state, now.position_s) == (VIDEO, "paused", 7.5)


def test_an_unreadable_reply_is_an_error_and_an_empty_one_is_not():
    """Unreadable must not pass for an idle TV."""
    assert dial_tv._messages("") == []
    with pytest.raises(ValueError):
        dial_tv._messages("9\n[[6, oops")


def test_a_repeated_event_keeps_its_time(tv):
    """A session repeats its last event, whose position is as old as the event."""
    tv.now = {"videoId": VIDEO, "state": "1", "currentTime": "10"}
    link = _link()
    first, again = link.state(), link.state()
    assert first == again
    tv.now["currentTime"] = "40"
    assert link.state()["attributes"]["media_position_updated_at"] != first["attributes"]["media_position_updated_at"]


def test_an_old_session_is_bound_again_before_use(monkeypatch, tv):
    """Its events would be old, and it may no longer listen."""
    link = _link()
    link.state()
    monkeypatch.setattr(dial_tv, "_SESSION_MAX_AGE_S", 0.0)
    link.state()
    assert tv.names() == ["token", "bind", "state", "bind", "state"]


def test_a_new_session_is_given_time_to_say_what_plays(monkeypatch, tv):
    """Right after a session opens the app has not reported yet; that silence is not idle."""
    tv.now = {"videoId": VIDEO, "state": "1", "currentTime": "9"}
    tv.silent = 2
    assert _link().state()["state"] == "playing"
    assert tv.names() == ["token", "bind", "state", "state", "state"]
    tv.calls.clear()
    tv.silent = 10_000
    monkeypatch.setattr(dial_tv, "_SETTLE_S", 0.05)
    assert _link().state()["state"] == "idle", "an app that never reports is idle after the wait"


def test_idle_stopped_and_switched_off(tv):
    """Nothing on, the app closed, and a TV that is gone."""
    link = _link()
    assert link.state()["state"] == "idle"
    tv.running = False
    reply = link.state()
    assert reply["state"] == "off" and link.alive()
    assert reply["attributes"]["media_content_id"] is None
    tv.down = True
    assert link.state()["state"] == "off"
    assert not link.alive(), "the next call looks for the TV again"


# --- a stale session -------------------------------------------------------
@pytest.mark.parametrize("status", [400, 404, 410])
def test_a_stale_session_is_bound_again_once(tv, status):
    """The command is then sent again."""
    tv.refuse = [status]
    _link().command("media_pause", {})
    assert tv.names() == ["token", "bind", f"pause:{status}", "bind", "pause"]


def test_a_second_refusal_gets_a_new_token_and_a_third_gives_up(tv):
    """Never a loop."""
    tv.refuse = [400, 404]
    link = _link()
    link.command("media_pause", {})
    steps = ["token", "bind", "pause:400", "bind", "pause:404", "token", "bind"]
    assert tv.names() == [*steps, "pause"]
    tv.calls.clear()
    tv.refuse = [400] * 9
    with pytest.raises(dial_tv.TvHttpError):
        _link().command("media_pause", {})
    assert tv.names() == ["token", "bind", "pause:400", "bind", "pause:400", "token", "bind", "pause:400"]


def test_another_error_is_not_retried(tv):
    """A server fault is reported as it is."""
    tv.refuse = [503]
    with pytest.raises(dial_tv.TvHttpError):
        _link().command("media_pause", {})
    assert tv.names() == ["token", "bind", "pause:503"]


def test_a_spent_budget_sends_nothing(tv):
    """Requests share one limit."""
    with pytest.raises(TimeoutError):
        _link().launch(VIDEO, dial_tv._Budget(0.0))
    assert tv.calls == []


def test_nothing_private_is_logged(tv, caplog):
    """Not by this module and not by httpx."""
    caplog.set_level(logging.INFO)
    tv.launch_plays = False
    tv.refuse = [400]
    dial_tv.discover()
    link = _link()
    link.play({"youtube_id": VIDEO})
    tv.down = True
    link.state()
    assert caplog.records
    for private in (HOST, NAME, VIDEO, SCREEN, "TOKEN_q9", "SID_q9", "SENTINEL"):
        assert private not in caplog.text
