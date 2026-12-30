"""Saving and switching Wi-Fi against a scripted NetworkManager (D-064).

No test runs a real command: `wifi_profiles._run` is the one seam, and
`FakeNetworkManager` answers it the way `nmcli -t` does.
"""

from __future__ import annotations
import logging
from collections.abc import Sequence

import pytest

from reachy_companion import wifi_profiles as wp
from reachy_companion.wifi_scan import SAE, OPEN, WifiNetwork


SUDO = ["sudo", "-n", "/usr/bin/nmcli"]
SECRET = "s3cret-Passw0rd"


class FakeNetworkManager:
    """Hold profiles the way NetworkManager does and answer the argv this module sends."""

    def __init__(self) -> None:
        """Start on the home network with the robot's own hotspot profile saved."""
        self.rows: list[dict[str, str]] = [
            {"name": "Home:5G", "uuid": "u-home", "ssid": "Home:5G", "mode": "infrastructure", "device": "wlan0"},
            {"name": "Hotspot", "uuid": "u-hot", "ssid": "reachy-mini-ap", "mode": "ap", "device": ""},
        ]
        self.in_range: dict[str, str] = {"Home:5G": "WPA2", "Phone": "WPA2 WPA3"}
        self.writes: list[list[str]] = []
        self.fail_up: set[str] = set()
        self.refuse_sudo = False
        self.drop_adds = False
        self.one_line = False
        self.rescans = 0
        self.down = False

    @staticmethod
    def _escape(value: str) -> str:
        return value.replace("\\", "\\\\").replace(":", "\\:")

    def run(self, argv: Sequence[str], timeout: float) -> wp.CommandResult:
        """Answer one command."""
        args = list(argv)
        if self.down:
            return wp.CommandResult(None, timed_out=True)
        if args[:3] == SUDO:
            self.writes.append(args)
            if self.refuse_sudo:
                return wp.CommandResult(1, stderr="sudo: a password is required")
            return self._write(args[3:])
        assert args[0] == "/usr/bin/nmcli", args
        if args[1:] == ["-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show"]:
            lines = [":".join((self._escape(r["name"]), r["uuid"], "802-11-wireless", r["device"])) for r in self.rows]
            return wp.CommandResult(0, "\n".join([*lines, "Wired:u-eth:802-3-ethernet:"]) + "\n")
        if args[1:3] == ["-g", "802-11-wireless.ssid,802-11-wireless.mode,802-11-wireless.hidden"]:
            row = next(r for r in self.rows if r["uuid"] == args[-1])
            values = (self._escape(row["ssid"]), row["mode"], row.get("hidden", "no"))
            return wp.CommandResult(0, (":" if self.one_line else "\n").join(values) + "\n")
        if args[1:3] == ["-g", "connection.autoconnect"]:
            row = next(r for r in self.rows if r["uuid"] == args[-1])
            return wp.CommandResult(0, row.get("autoconnect", "no") + "\n")
        if args[1:3] == ["-g", "802-11-wireless-security.key-mgmt"]:
            row = next(r for r in self.rows if r["uuid"] == args[-1])
            return wp.CommandResult(0, row.get("key", "wpa-psk") + "\n")
        if args[1:] == ["-t", "-f", "SSID,SECURITY", "device", "wifi", "list", "ifname", "wlan0"]:
            return wp.CommandResult(0, "".join(f"{self._escape(s)}:{sec}\n" for s, sec in self.in_range.items()))
        raise AssertionError(f"unexpected command: {args}")

    def _write(self, args: list[str]) -> wp.CommandResult:
        if args[:2] == ["connection", "add"]:
            if not self.drop_adds:
                name = args[args.index("con-name") + 1]
                ssid = args[args.index("ssid") + 1]
                extra = {"hidden": "yes" if "802-11-wireless.hidden" in args else "no"}
                extra["key"] = args[args.index("wifi-sec.key-mgmt") + 1] if "wifi-sec.key-mgmt" in args else ""
                extra["autoconnect"] = args[args.index("autoconnect") + 1] if "autoconnect" in args else "no"
                uuid = f"u-new-{len(self.rows)}"
                row = {"name": name, "uuid": uuid, "ssid": ssid, "mode": "infrastructure", "device": ""}
                self.rows.append({**row, **extra})
            return wp.CommandResult(0)
        if args[:3] == ["connection", "modify", "uuid"]:
            row = next(r for r in self.rows if r["uuid"] == args[3])
            if "connection.autoconnect" in args:
                row["autoconnect"] = args[args.index("connection.autoconnect") + 1]
            return wp.CommandResult(0)
        if args == ["device", "wifi", "rescan", "ifname", "wlan0"]:
            self.rescans += 1
            return wp.CommandResult(0)
        if args[:2] == ["--wait", "45"] and args[2:5] == ["connection", "up", "uuid"]:
            uuid = args[5]
            if uuid in self.fail_up:
                # A failed activation has already let go of the old network.
                for row in self.rows:
                    row["device"] = ""
                return wp.CommandResult(4, stderr="Error: Connection activation failed")
            for row in self.rows:
                row["device"] = "wlan0" if row["uuid"] == uuid else ""
            return wp.CommandResult(0)
        raise AssertionError(f"unexpected write: {args}")


@pytest.fixture
def nm(monkeypatch: pytest.MonkeyPatch) -> FakeNetworkManager:
    """Replace the command seam and clear what a previous switch left behind."""
    fake = FakeNetworkManager()
    monkeypatch.setattr(wp, "_run", fake.run)
    monkeypatch.setattr(wp, "_online", lambda: True)
    monkeypatch.setattr(wp, "_report", None)
    monkeypatch.setattr(wp, "_last_switch", None)
    monkeypatch.setattr(wp, "_quiet_until", 0.0)
    monkeypatch.setattr(wp, "RESCAN_SETTLE_S", 0.0)
    return fake


def test_profiles_list_stations_only_and_unescape_names(nm: FakeNetworkManager) -> None:
    """The hotspot and the wired profile are not networks to join, and an escaped colon is one colon."""
    assert wp.profiles() == [wp.Profile(name="Home:5G", uuid="u-home", ssid="Home:5G", active=True)]
    assert wp.visible() == {"Home:5G": "WPA2", "Phone": "WPA2 WPA3"}
    assert wp.status() == {
        "ok": True,
        "status": "connected",
        "connected_to": "Home:5G",
        "saved_networks": ["Home:5G"],
    }


def test_saving_adds_a_profile_and_never_activates_it(nm: FakeNetworkManager) -> None:
    """One `connection add` named after the SSID, set to join by itself, and the robot stays where it was.

    Joining by itself is what makes the robot pick the network at start-up, so
    it is asked for outright and read back, not left to a default.
    """
    result = wp.save(WifiNetwork("Phone", SECRET))
    assert result == {"ok": True, "status": "saved", "in_range": True, "joins_automatically": True}
    assert nm.writes == [
        SUDO
        + ["connection", "add", "type", "wifi", "ifname", "wlan0", "con-name", "Phone"]
        + ["autoconnect", "yes", "ssid", "Phone", "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", SECRET]
    ]
    assert [p.ssid for p in wp.profiles() or [] if p.active] == ["Home:5G"]


def test_saving_picks_the_security_the_network_needs(nm: FakeNetworkManager) -> None:
    """What a scan shows of the network outranks the code's label; out of range, the label decides."""
    nm.in_range = {"Only3": "WPA3", "Both": "WPA2 WPA3"}
    wp.save(WifiNetwork("Only3", SECRET))
    assert nm.writes[-1][-4:] == ["wifi-sec.key-mgmt", "sae", "wifi-sec.psk", SECRET]
    wp.save(WifiNetwork("Both", SECRET, SAE))
    assert nm.writes[-1][-4:] == ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", SECRET]
    assert wp.save(WifiNetwork("Away", SECRET, SAE, hidden=True))["in_range"] is False
    assert nm.writes[-1][-6:] == ["802-11-wireless.hidden", "yes", "wifi-sec.key-mgmt", "sae", "wifi-sec.psk", SECRET]
    wp.save(WifiNetwork("Cafe", "", OPEN))
    assert nm.writes[-1][-2:] == ["ssid", "Cafe"]


def test_a_saved_network_gets_its_password_replaced_in_place(nm: FakeNetworkManager) -> None:
    """No second profile with the same name: the existing one is modified."""
    nm.rows.append({"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""})
    modify = SUDO + ["connection", "modify", "uuid", "u-phone", "connection.autoconnect", "yes"]
    replaced = wp.save(WifiNetwork("Phone", SECRET))
    # A profile that had been told not to join by itself is told to again.
    assert replaced["status"] == "password_replaced" and replaced["joins_automatically"] is True
    assert nm.writes == [modify + ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", SECRET]]
    wp.save(WifiNetwork("Phone", "", OPEN))
    assert nm.writes[-1] == modify + ["remove", "802-11-wireless-security"]
    # Already open: there is no key to remove.
    nm.rows[-1]["key"] = ""
    assert wp.save(WifiNetwork("Phone", "", OPEN))["status"] == "already_saved"
    assert nm.writes[-1] == modify


def test_the_network_in_use_is_never_rewritten(nm: FakeNetworkManager) -> None:
    """A misread password on the active network would strand the robot at its next reconnect."""
    assert wp.save(WifiNetwork("Home:5G", SECRET)) == {"ok": True, "status": "already_connected"}
    assert nm.writes == []


def test_save_failures_are_reported_as_they_are(nm: FakeNetworkManager) -> None:
    """A refused sudo and a write that did not stick are different, and neither is 'saved'."""
    nm.refuse_sudo = True
    assert wp.save(WifiNetwork("Phone", SECRET))["status"] == "not_permitted"
    nm.refuse_sudo, nm.drop_adds = False, True
    refused = wp.save(WifiNetwork("Phone", SECRET))
    assert refused["ok"] is False and refused["status"] == "save_failed"


def test_switching_joins_the_saved_network_and_queues_one_report(nm: FakeNetworkManager) -> None:
    """A switch that holds is reported once, by whoever asks first."""
    nm.rows.append({"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""})
    assert not wp.report_pending()
    assert wp.switch("u-phone") == wp.SWITCHED
    assert nm.writes == [SUDO + ["--wait", "45", "connection", "up", "uuid", "u-phone"]]
    assert wp.status()["connected_to"] == "Phone" and wp.status()["last_switch"] == wp.SWITCHED
    assert wp.report_pending()
    assert wp.take_report() == wp._REPORTS[wp.SWITCHED]
    assert wp.take_report() is None and not wp.report_pending()


def test_the_transcript_closes_for_a_while_and_reopens(
    nm: FakeNetworkManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A password read-back keeps speech out of the transcript for a bounded time."""
    clock = [1000.0]
    monkeypatch.setattr(wp.time, "monotonic", lambda: clock[0])
    assert not wp.speech_is_private()
    wp.keep_speech_private(120.0)
    wp.keep_speech_private(10.0)
    clock[0] += 119.0
    assert wp.speech_is_private()
    clock[0] += 2.0
    assert not wp.speech_is_private()


def test_a_failed_switch_returns_to_the_previous_network(nm: FakeNetworkManager) -> None:
    """A wrong password must not leave the robot offline."""
    nm.rows.append({"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""})
    nm.fail_up = {"u-phone"}
    assert wp.switch("u-phone") == wp.RETURNED
    assert [w[-1] for w in nm.writes] == ["u-phone", "u-home"]
    assert wp.status()["connected_to"] == "Home:5G"
    assert wp.take_report() == wp._REPORTS[wp.RETURNED]


def test_a_network_without_internet_is_left_again(nm: FakeNetworkManager, monkeypatch: pytest.MonkeyPatch) -> None:
    """Joined is not enough: the conversation needs the internet behind it."""
    nm.rows.append({"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""})
    monkeypatch.setattr(wp, "_online", lambda: False)
    assert wp.switch("u-phone") == wp.NO_INTERNET
    assert wp.status()["connected_to"] == "Home:5G"


def test_no_switch_is_tried_without_a_way_back(nm: FakeNetworkManager) -> None:
    """If the saved networks cannot be read there is nothing to return to, so nothing is activated."""
    nm.down = True
    assert wp.switch("u-phone") == wp.UNCHANGED
    assert nm.writes == []
    assert wp.peek_report() == wp._REPORTS[wp.UNCHANGED] and wp.report_pending()
    assert wp.take_report() == wp._REPORTS[wp.UNCHANGED]


def test_a_hung_activation_still_returns_to_the_previous_network(
    nm: FakeNetworkManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command that never comes back is a failure like any other."""
    nm.rows.append({"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""})
    real = nm.run

    def hang_on_phone(argv: Sequence[str], timeout: float) -> wp.CommandResult:
        if list(argv)[-1] == "u-phone" and "up" in argv:
            nm.writes.append(list(argv))
            return wp.CommandResult(None, timed_out=True)
        return real(argv, timeout)

    monkeypatch.setattr(wp, "_run", hang_on_phone)
    assert wp.switch("u-phone") == wp.RETURNED
    assert [w[-1] for w in nm.writes] == ["u-phone", "u-home"]


def test_a_sign_in_page_is_not_the_internet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Online means a verified TLS handshake with the service, not an open port."""
    opened: list[tuple[str, int]] = []

    class Plain:
        def __enter__(self) -> "Plain":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    class Context:
        def __init__(self, trusted: bool) -> None:
            self.trusted = trusted

        def wrap_socket(self, raw: object, server_hostname: str) -> Plain:
            assert server_hostname == "api.openai.com"
            if not self.trusted:
                raise wp.ssl.SSLCertVerificationError("a portal's own certificate")
            return Plain()

    monkeypatch.setattr(wp.socket, "create_connection", lambda address, timeout: opened.append(address) or Plain())
    monkeypatch.setattr(wp.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(wp.ssl, "create_default_context", lambda: Context(False))
    assert wp._online() is False and len(opened) == wp.ONLINE_ATTEMPTS
    monkeypatch.setattr(wp.ssl, "create_default_context", lambda: Context(True))
    assert wp._online() is True


def test_profile_details_read_the_same_in_either_layout(nm: FakeNetworkManager) -> None:
    """One value per line or all on one line: the name, the hotspot filter and the flags survive."""
    nm.rows.append({**nm.rows[0], "name": "Quiet", "uuid": "u-q", "ssid": "Quiet", "device": "", "hidden": "yes"})
    nm.rows.append({**nm.rows[0], "name": "Cafe", "uuid": "u-c", "ssid": "Cafe", "device": "", "key": ""})
    by_line = wp.profiles()
    nm.one_line = True
    assert wp.profiles() == by_line
    assert by_line is not None and [(p.ssid, p.hidden, p.secured) for p in by_line] == [
        ("Home:5G", False, True),
        ("Quiet", True, True),
        ("Cafe", False, False),
    ]
    assert wp.visible(rescan=True) == {"Home:5G": "WPA2", "Phone": "WPA2 WPA3"} and nm.rescans == 1
    assert nm.writes == [SUDO + ["device", "wifi", "rescan", "ifname", "wlan0"]]


def test_a_switch_that_cannot_return_says_so(nm: FakeNetworkManager) -> None:
    """Nothing is claimed about a connection nobody could restore, and a refusal changes nothing."""
    nm.rows.append({"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""})
    nm.fail_up = {"u-phone", "u-home"}
    assert wp.switch("u-phone") == wp.OFFLINE
    nm.fail_up, nm.refuse_sudo = set(), True
    nm.rows[0]["device"] = "wlan0"
    assert wp.switch("u-phone") == wp.NOT_PERMITTED
    assert wp.status()["connected_to"] == "Home:5G"


def test_no_name_or_password_reaches_a_log_line(nm: FakeNetworkManager, caplog: pytest.LogCaptureFixture) -> None:
    """Saved networks say where the household goes; the password says the rest."""
    caplog.set_level(logging.DEBUG)
    nm.rows.append({"name": "Phone", "uuid": "u-phone", "ssid": "Phone", "mode": "infrastructure", "device": ""})
    wp.save(WifiNetwork("Elsewhere", SECRET))
    wp.save(WifiNetwork("Phone", SECRET))
    nm.fail_up = {"u-phone"}
    wp.switch("u-phone")
    nm.refuse_sudo = True
    wp.save(WifiNetwork("Third", SECRET))
    assert caplog.records
    for text in (SECRET, "Elsewhere", "Phone", "Home:5G", "Third"):
        assert text not in caplog.text


def test_without_network_manager_nothing_is_claimed(monkeypatch: pytest.MonkeyPatch) -> None:
    """On a machine with no nmcli every read says unknown instead of raising."""
    monkeypatch.setattr(wp, "NMCLI", "/nonexistent/nmcli")
    assert wp.available() is False
    monkeypatch.setattr(wp, "_run", lambda argv, timeout: wp.CommandResult(None))
    assert wp.profiles() is None and wp.visible() is None
    assert wp.status()["ok"] is False
    assert wp.save(WifiNetwork("Phone", SECRET))["status"] == "save_failed"
