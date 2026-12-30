"""Saved Wi-Fi networks on the Wireless robot, through NetworkManager (D-064).

**Why not the daemon's `/wifi/connect`.** The official route
(`reference/reachy_mini/.../daemon/app/routers/wifi_config.py`) joins the
network at once, and on any failure deletes the profile and raises the robot's
own hotspot, which takes it off the home network until someone provisions it
again. A password read from a photo can be wrong, so this module does the two
things that route cannot:

- `save` adds or updates a profile **without activating it**. NetworkManager
  joins it by itself when it is in range and nothing better is connected.
- `switch` activates a saved profile and **returns to the previous network**
  when the new one does not connect or has no internet.

Profiles keep the daemon's naming (the profile is named after its SSID), so the
dashboard lists and forgets them as its own. It uses the image's NOPASSWD
`nmcli`, as the watchdog does (D-034); nothing here touches the daemon,
deletes a profile or starts the hotspot.

Every function is synchronous, bounded by timeouts, and never raises. Call them
through `asyncio.to_thread`. No network name or password is ever logged, and
command output is never quoted, because it can name the network.
"""

from __future__ import annotations
import os
import ssl
import time
import socket
import logging
import threading
import subprocess
from typing import Any, Final
from dataclasses import dataclass
from collections.abc import Sequence

from reachy_companion.wifi_scan import SAE, OPEN, RESERVED_NAME, WifiNetwork


logger = logging.getLogger(__name__)

# The same values as `wifi_watchdog.py`, which stays a standalone POSIX script
# (it imports `fcntl` and `syslog`) and so cannot be imported on a Windows
# development machine, where this module still has to load.
NMCLI: Final[str] = "/usr/bin/nmcli"  # absolute: the sudoers rule names this path
WIFI_DEVICE: Final[str] = "wlan0"
WIFI_CONNECTION_TYPES: Final[frozenset[str]] = frozenset({"802-11-wireless", "wifi"})
ONLINE_HOST: Final[str] = "api.openai.com"
ONLINE_PORT: Final[int] = 443
# LC_ALL=C keeps nmcli's words untranslated; the PATH is the one cron gets.
COMMAND_ENV: Final[dict[str, str]] = {
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "LC_ALL": "C",
}

QUERY_TIMEOUT_S: Final[float] = 15.0
WRITE_TIMEOUT_S: Final[float] = 20.0
# `nmcli --wait` bounds the activation itself; the subprocess gets a little more.
ACTIVATE_WAIT_S: Final[int] = 45
ACTIVATE_TIMEOUT_S: Final[float] = 55.0
ONLINE_ATTEMPTS: Final[int] = 5
ONLINE_TIMEOUT_S: Final[float] = 5.0
ONLINE_PAUSE_S: Final[float] = 3.0
# A scan list can be minutes old; a hotspot switched on a moment ago is not in it.
RESCAN_SETTLE_S: Final[float] = 3.0

SWITCHED: Final[str] = "switched"
RETURNED: Final[str] = "returned_to_previous"
NO_INTERNET: Final[str] = "no_internet_returned"
OFFLINE: Final[str] = "failed_offline"
NOT_PERMITTED: Final[str] = "not_permitted"
UNCHANGED: Final[str] = "not_attempted"

# Fixed sentences for the spoken follow-up: a network name is the household's
# data and never travels in a session commentary.
_REPORTS: Final[dict[str, str]] = {
    SWITCHED: "Wi-Fi 已經切換到剛才指定的網路，連線正常。",
    RETURNED: "沒能連上剛才指定的 Wi-Fi，已經回到原本的網路。",
    NO_INTERNET: "剛才指定的 Wi-Fi 連上了但沒有網際網路，已經回到原本的網路。",
    OFFLINE: "Wi-Fi 切換失敗，目前的連線狀態不確定。",
    NOT_PERMITTED: "這台機器不允許我切換 Wi-Fi，連線沒有變動。",
    UNCHANGED: "我讀不到目前的網路設定，所以沒有切換 Wi-Fi，連線沒有變動。",
}

_lock = threading.Lock()
_report: str | None = None
_last_switch: str | None = None
_quiet_until = 0.0


@dataclass(frozen=True)
class Profile:
    """One saved Wi-Fi network. `active` means the robot is on it now."""

    name: str
    uuid: str
    ssid: str
    active: bool
    hidden: bool = False  # never listed by a scan, so "in range" cannot be checked
    secured: bool = True  # False only when NetworkManager says it has no key


@dataclass(frozen=True)
class CommandResult:
    """Outcome of one command: `returncode` is None when it timed out or could not start."""

    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        """Report whether the command ran and exited 0."""
        return self.returncode == 0


def _run(argv: Sequence[str], timeout: float) -> CommandResult:
    """Run one command with a timeout, never raising. The single seam tests replace."""
    try:
        done = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=COMMAND_ENV,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(None, timed_out=True)
    except OSError:
        return CommandResult(None)
    return CommandResult(done.returncode, done.stdout, done.stderr)


def split_terse(line: str) -> list[str]:
    r"""Split one line of `nmcli -t` output, where `\:` and `\\` are escapes."""
    fields: list[str] = []
    current: list[str] = []
    chars = iter(line)
    for char in chars:
        if char == "\\":
            current.append(next(chars, ""))
        elif char == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
    fields.append("".join(current))
    return fields


def _sudo(*args: str) -> list[str]:
    """Return the argv for one NOPASSWD nmcli call; `-n` fails instead of prompting."""
    return ["sudo", "-n", NMCLI, *args]


def _refused(result: CommandResult) -> bool:
    return "password is required" in result.stderr


def available() -> bool:
    """Whether this machine has NetworkManager's CLI: the Wireless robot does."""
    return os.access(NMCLI, os.X_OK)


def profiles() -> list[Profile] | None:
    """Return the saved station profiles, or None when NetworkManager cannot say."""
    listed = _run([NMCLI, "-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show"], QUERY_TIMEOUT_S)
    if not listed.ok:
        return None
    found: list[Profile] = []
    for line in listed.stdout.splitlines():
        fields = split_terse(line)
        if len(fields) < 4 or fields[2] not in WIFI_CONNECTION_TYPES or fields[0] == RESERVED_NAME:
            continue
        name, uuid, device = fields[0], fields[1], fields[3]
        detail = _run(
            [NMCLI, "-g", "802-11-wireless.ssid,802-11-wireless.mode,802-11-wireless.hidden"]
            + ["connection", "show", "uuid", uuid],
            QUERY_TIMEOUT_S,
        )
        # One value per line, or all on one line: both split the same way.
        values = [field for line in detail.stdout.splitlines() for field in split_terse(line)] if detail.ok else []
        ssid, mode, hidden = values[:3] if len(values) >= 3 else (name, "", "")
        if mode.strip() == "ap":
            continue  # an access point the robot serves, not a network it joins
        key = _run(
            [NMCLI, "-g", "802-11-wireless-security.key-mgmt", "connection", "show", "uuid", uuid], QUERY_TIMEOUT_S
        )
        found.append(
            Profile(
                name=name,
                uuid=uuid,
                ssid=ssid or name,
                active=device not in ("", "--"),
                hidden=hidden.strip() == "yes",
                secured=not (key.ok and key.stdout.strip() in ("", "none")),
            )
        )
    return found


def visible(*, rescan: bool = False) -> dict[str, str] | None:
    """Return `{ssid: security words}` for networks in range, or None when unknown.

    *rescan* asks for a fresh scan first, as the daemon does before it joins.
    """
    if rescan and _run(_sudo("device", "wifi", "rescan", "ifname", WIFI_DEVICE), QUERY_TIMEOUT_S).ok:
        time.sleep(RESCAN_SETTLE_S)
    listed = _run(
        [NMCLI, "-t", "-f", "SSID,SECURITY", "device", "wifi", "list", "ifname", WIFI_DEVICE], QUERY_TIMEOUT_S
    )
    if not listed.ok:
        return None
    seen: dict[str, str] = {}
    for line in listed.stdout.splitlines():
        fields = split_terse(line)
        if len(fields) >= 2 and fields[0]:
            seen.setdefault(fields[0], fields[1])
    return seen


def find(saved: Sequence[Profile], wanted: str) -> Profile | None:
    """Find a saved network by its SSID, or failing that by its profile name."""
    return next((p for p in saved if p.ssid == wanted), None) or next((p for p in saved if p.name == wanted), None)


def status() -> dict[str, Any]:
    """Report the current connection and the saved networks for a spoken answer."""
    saved = profiles()
    if saved is None:
        return {"ok": False, "status": "unknown", "error": "The network manager did not answer."}
    current = next((p.ssid for p in saved if p.active), None)
    result: dict[str, Any] = {
        "ok": True,
        "status": "connected" if current else "not_connected",
        "connected_to": current,
        "saved_networks": [p.ssid for p in saved],
    }
    with _lock:
        if _last_switch is not None:
            result["last_switch"] = _last_switch
    return result


def _security_args(network: WifiNetwork, in_range: dict[str, str] | None) -> list[str]:
    """Choose the key management. A scan of the network itself outranks the code's label.

    WPA2 works on every radio and on a WPA2/WPA3 network, so it is used
    whenever the network offers it. `sae` is for a network seen to be
    WPA3-only, or one out of range whose code says WPA3.
    """
    if network.security == OPEN:
        return []
    words = set((in_range or {}).get(network.ssid, "").upper().split())
    if words & {"WPA1", "WPA2"}:
        key_mgmt = "wpa-psk"
    elif "WPA3" in words:
        key_mgmt = "sae"
    else:
        key_mgmt = "sae" if network.security == SAE else "wpa-psk"
    return ["wifi-sec.key-mgmt", key_mgmt, "wifi-sec.psk", network.password]


def save(network: WifiNetwork) -> dict[str, Any]:
    """Add the network, or replace the password of an inactive saved one. Never joins it.

    Every profile it writes is set to join automatically, which is what lets
    the robot pick it at start-up or when the current network goes away.

    Returns `status`: `saved`, `password_replaced`, `already_saved`,
    `already_connected` (left untouched: a wrong password on the network in use
    would strand the robot at its next reconnect), `not_permitted` or
    `save_failed`; plus `in_range` and `joins_automatically`, read back from
    NetworkManager after the write.
    """
    saved = profiles()
    if saved is None:
        return {"ok": False, "status": "save_failed", "error": "The network manager did not answer."}
    existing = [p for p in saved if p.ssid == network.ssid]
    if any(p.active for p in existing):
        return {"ok": True, "status": "already_connected"}
    in_range = visible()
    security = _security_args(network, in_range)
    if existing:
        outcome = "password_replaced"
        if network.security != OPEN:
            change = security
        elif existing[0].secured:
            change = ["remove", "802-11-wireless-security"]
        else:
            change, outcome = [], "already_saved"  # already open: there is no key to remove
        done = _run(
            _sudo("connection", "modify", "uuid", existing[0].uuid, "connection.autoconnect", "yes", *change),
            WRITE_TIMEOUT_S,
        )
    else:
        hidden = ["802-11-wireless.hidden", "yes"] if network.hidden else []
        done = _run(
            _sudo("connection", "add", "type", "wifi", "ifname", WIFI_DEVICE, "con-name", network.ssid)
            + ["autoconnect", "yes", "ssid", network.ssid, *hidden, *security],
            WRITE_TIMEOUT_S,
        )
        outcome = "saved"
    if not done.ok:
        logger.warning("Wi-Fi save failed (exit %s, timed out %s)", done.returncode, done.timed_out)
        if _refused(done):
            return {"ok": False, "status": NOT_PERMITTED, "error": "This robot does not let the app change Wi-Fi."}
        return {"ok": False, "status": "save_failed", "error": "The network manager refused the change."}
    # Report what is actually stored, not what was asked for.
    stored = next((p for p in profiles() or [] if p.ssid == network.ssid), None)
    if stored is None:
        logger.warning("Wi-Fi save reported success but the profile is not listed")
        return {"ok": False, "status": "save_failed", "error": "The network was not stored."}
    auto = _run([NMCLI, "-g", "connection.autoconnect", "connection", "show", "uuid", stored.uuid], QUERY_TIMEOUT_S)
    logger.info("Wi-Fi network %s", outcome)
    return {
        "ok": True,
        "status": outcome,
        "in_range": None if in_range is None else network.ssid in in_range,
        "joins_automatically": auto.stdout.strip() == "yes" if auto.ok else None,
    }


def _online() -> bool:
    """Whether the service the conversation needs answers on this network.

    A verified TLS handshake, not a bare connection: a sign-in page answers on
    port 443 too, but it cannot present this host's certificate.
    """
    context = ssl.create_default_context()
    for attempt in range(ONLINE_ATTEMPTS):
        try:
            with socket.create_connection((ONLINE_HOST, ONLINE_PORT), timeout=ONLINE_TIMEOUT_S) as raw:
                with context.wrap_socket(raw, server_hostname=ONLINE_HOST):
                    return True
        except (OSError, ValueError):
            if attempt + 1 < ONLINE_ATTEMPTS:
                time.sleep(ONLINE_PAUSE_S)
    return False


def _activate(uuid: str) -> CommandResult:
    return _run(_sudo("--wait", str(ACTIVATE_WAIT_S), "connection", "up", "uuid", uuid), ACTIVATE_TIMEOUT_S)


def switch(uuid: str) -> str:
    """Join one saved network now; return to the previous one if that fails.

    Returns `switched`, `returned_to_previous`, `no_internet_returned`,
    `failed_offline`, `not_permitted` or `not_attempted`, and queues the
    matching spoken report for whichever conversation is connected afterwards.
    """
    saved = profiles()
    if saved is None:
        # Without the list there is no network to go back to. Leave it alone.
        outcome = UNCHANGED
    else:
        previous = next((p for p in saved if p.active and p.uuid != uuid), None)
        joined = _activate(uuid)
        if joined.ok and _online():
            outcome = SWITCHED
        elif _refused(joined):
            outcome = NOT_PERMITTED
        else:
            failure = NO_INTERNET if joined.ok else RETURNED
            logger.warning("Wi-Fi switch did not hold (exit %s, timed out %s)", joined.returncode, joined.timed_out)
            outcome = failure if previous is not None and _activate(previous.uuid).ok else OFFLINE
    logger.info("Wi-Fi switch outcome: %s", outcome)
    global _report, _last_switch
    with _lock:
        _last_switch = outcome
        _report = _REPORTS[outcome]
    return outcome


def report_pending() -> bool:
    """Whether a switch has finished whose result nobody has spoken yet."""
    with _lock:
        return _report is not None


def peek_report() -> str | None:
    """Read the unspoken result of the last switch without clearing it."""
    with _lock:
        return _report


def take_report() -> str | None:
    """Hand over the unspoken result of the last switch, once."""
    global _report
    with _lock:
        report, _report = _report, None
    return report


def keep_speech_private(seconds: float) -> None:
    """Keep the visit transcript closed while a password is being read back.

    The read-back spells a Wi-Fi password aloud. The transcript feeds the sleep
    summary and can be written to disk when the summary has to wait, so nothing
    said in this window is recorded.
    """
    global _quiet_until
    with _lock:
        _quiet_until = max(_quiet_until, time.monotonic() + seconds)


def speech_is_private() -> bool:
    """Whether the transcript is closed for a password read-back right now."""
    with _lock:
        return time.monotonic() < _quiet_until
