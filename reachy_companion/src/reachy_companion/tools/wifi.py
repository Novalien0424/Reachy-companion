"""The robot's own Wi-Fi: learn a network shown to the camera, or switch to a saved one (D-064).

Filename == Tool.name. Four actions:

- `scan` takes a short burst of photos with the head held still and ranks them
  by sharpness. A Wi-Fi QR code in any of them is decoded on the robot and
  parked for confirmation; its password never reaches the model. With no QR
  code the sharpest photo is returned for the model to read the printed name
  and password from.
- `save` takes the name and password the model read, and parks them the same way.
- `join` switches to a saved network that is in range.
- `status` reports the connection and the saved networks.

`save` and `join` change how the robot reaches the world, so both go through
`hanova.confirm.GATE`: the first call does no work and returns the exact action
to read back, and only `confirm=true` runs it, from the parked payload. Saving
never changes the current connection. Switching drops the conversation while
the network changes, so it runs after the reply has been spoken, falls back to
the previous network on failure (`wifi_profiles.switch`), and its result is
spoken by whichever session is connected afterwards.
"""

from __future__ import annotations
import time
import base64
import asyncio
import logging
from typing import Any, Dict, Final

from numpy.typing import NDArray

from reachy_companion import wifi_scan, wifi_profiles
from reachy_companion.hanova import settings
from reachy_companion.wifi_scan import OPEN, WifiNetwork
from reachy_companion.hanova.confirm import GATE, confirmation_expired
from reachy_companion.tools.core_tools import Tool, ToolDependencies
from reachy_companion.tools.face_support import hold_still, capture_frame


logger = logging.getLogger(__name__)

BURST_FRAMES: Final[int] = 5
BURST_GAP_S: Final[float] = 0.15
# Long enough for the spoken notice to play before the network goes away.
SWITCH_DELAY_S: Final[float] = 8.0
# How far back the visit transcript is cleared when a password is about to be
# read back: the request, and anything said about the label, sit just before it.
FORGET_SPEECH_S: Final[float] = 60.0
# Which requested action may confirm which parked operation.
_CONFIRMS: Final[Dict[str, tuple[str, ...]]] = {"save": ("save", "scan"), "join": ("join",)}

_UNAVAILABLE: Final[Dict[str, Any]] = {
    "ok": False,
    "status": "unavailable",
    "reason": "wireless_robot_only",
    "error": "Wi-Fi settings exist only on the Wireless robot; say you cannot do that here.",
}
_QR_PROBLEMS: Final[Dict[str, str]] = {
    "unsupported_security": "That Wi-Fi code is for a login type this robot cannot join (enterprise or WEP).",
    "invalid": "That Wi-Fi code is incomplete or damaged.",
}
_background: set[asyncio.Task[None]] = set()


async def _burst(deps: ToolDependencies) -> list[NDArray[Any]]:
    """Take a few frames with the head and the speech wobble held still."""
    frames: list[NDArray[Any]] = []
    async with hold_still(deps):
        for index in range(BURST_FRAMES):
            frame, _ = await capture_frame(deps)
            if frame is not None:
                frames.append(frame)
            if index + 1 < BURST_FRAMES:
                await asyncio.sleep(BURST_GAP_S)
    return frames


def _read_burst(frames: list[NDArray[Any]]) -> tuple[WifiNetwork | None, str | None, bytes | None]:
    """Return `(network, qr problem, jpeg of the sharpest frame)`. CPU work, off the loop."""
    ranked = wifi_scan.sharpest_first(frames)
    problem: str | None = None
    for frame in ranked:
        for text in wifi_scan.read_qr_texts(frame):
            network, why = wifi_scan.parse_wifi_qr(text)
            if network is not None:
                return network, None, None
            # A Wi-Fi code that cannot be used says more than "some other code".
            problem = why if problem in (None, "not_wifi") else problem
    # Some other QR code beside the printed details still leaves a label to read.
    readable = problem in (None, "not_wifi")
    return None, problem, wifi_scan.encode_jpeg(ranked[0]) if readable else None


def _keep_password_out_of_the_transcript(deps: ToolDependencies) -> None:
    """Close the visit transcript around a spoken password, and drop its last minute.

    The transcript feeds the sleep summary and is written to disk when the
    summary has to wait. A password spelled aloud does not belong in either.
    """
    wifi_profiles.keep_speech_private(settings.confirm_ttl_s() + 30.0)
    cutoff = time.monotonic() - FORGET_SPEECH_S
    kept = [line for line in deps.session_transcript if line[2] < cutoff]
    deps.session_transcript.clear()
    deps.session_transcript.extend(kept)


async def _switch_later(uuid: str) -> None:
    await asyncio.sleep(SWITCH_DELAY_S)
    try:
        await asyncio.to_thread(wifi_profiles.switch, uuid)
    except Exception as exc:  # noqa: BLE001 - a background task has nobody to raise to
        logger.warning("Wi-Fi switch ended unexpectedly: %s", type(exc).__name__)


class Wifi(Tool):
    """Save a Wi-Fi network from the camera, switch networks, or report the connection."""

    name = "wifi"
    description = (
        "Your own Wi-Fi connection. Use when: the user asks you to remember, scan or save a Wi-Fi network they "
        "are showing you, to switch to a saved one, or which network you are on. Do NOT use when: they want "
        "anything else looked at — that is camera. `scan` takes a few photos and keeps the sharpest. A Wi-Fi QR "
        "code is read on the robot and comes back as `needs_confirmation`. With no QR code the photo comes back "
        "with `photo_ready`: read the printed network name and password exactly as printed and call `save` with "
        "them; if any character is unclear, say which part and ask for a closer look instead of guessing. `save` "
        "and `join` ask first: read the returned `summary` in full, spelling a password one character at a time, "
        "and call again with `confirm=true` only after a clear yes in the user's next turn. Saving keeps the "
        "current connection; `join` switches now. Tell the user each returned status as it is."
    )
    parameters_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["scan", "save", "join", "status"],
                "description": "scan 拍照讀取；save 儲存讀到的網路；join 切換到已儲存的網路；status 回報連線。",
            },
            "ssid": {
                "type": "string",
                "description": "For save and join: the network name exactly as printed or as status lists it.",
            },
            "password": {
                "type": "string",
                "description": "For save: exactly as printed, case-sensitive. Leave out for an open network.",
            },
            "confirm": {
                "type": "boolean",
                "description": "true only after a clear yes to the summary read back; other fields can be left out.",
            },
        },
        "required": ["action"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Run one Wi-Fi action. Never raises."""
        action = kwargs.get("action")
        if action not in ("scan", "save", "join", "status"):
            return {"ok": False, "error": "action must be one of scan, save, join, status"}
        confirmed = kwargs.get("confirm") is True
        logger.info("Tool call: wifi action=%s confirm=%s", action, confirmed)
        if not wifi_profiles.available():
            return dict(_UNAVAILABLE)
        if action == "status":
            return await asyncio.to_thread(wifi_profiles.status)
        if _background:
            return {
                "ok": False,
                "status": "switch_in_progress",
                "error": "A Wi-Fi switch is under way. Wait for its result before changing anything else.",
            }
        if confirmed:
            return await self._execute_confirmed(str(action))
        # A new request replaces an unanswered one, so a yes can only ever
        # mean the read-back the user heard last.
        GATE.abort(self.name)
        if action == "scan":
            return await self._scan(deps)
        ssid = str(kwargs.get("ssid") or "")
        if not ssid:
            return {"ok": False, "error": "ssid is required"}
        if action == "join":
            return await self._propose_join(ssid)
        password = str(kwargs.get("password") or "")
        network = WifiNetwork(ssid, password, wifi_scan.WPA if password else OPEN)
        return await self._propose_save(deps, network, "photo")

    async def _scan(self, deps: ToolDependencies) -> Dict[str, Any]:
        """Photograph what is held up, and either park a QR network or return the best photo."""
        if not deps.camera_enabled:
            return {"ok": False, "status": "camera_disabled", "error": "Camera is disabled"}
        frames = await _burst(deps)
        if not frames:
            return {"ok": False, "status": "no_frame", "error": "The camera returned no picture."}
        report: Dict[str, Any] = {"photos_taken": len(frames), "picked": "sharpest"}
        try:
            network, problem, jpeg = await asyncio.to_thread(_read_burst, frames)
        except Exception as exc:  # noqa: BLE001 - an odd frame must come back as a result
            logger.warning("Wi-Fi scan could not read the photos: %s", type(exc).__name__)
            return {"ok": False, "status": "photo_failed", "error": "The photos could not be read.", **report}
        if network is not None:
            return {**await self._propose_save(deps, network, "qr_code"), **report}
        if problem is not None and problem != "not_wifi":
            return {"ok": False, "status": "qr_" + problem, "error": _QR_PROBLEMS[problem], **report}
        if jpeg is None:
            return {"ok": False, "status": "photo_failed", "error": "The photo could not be prepared.", **report}
        if not wifi_scan.qr_reader_available():
            report["qr_reader"] = "not_installed"
        return {
            "status": "photo_ready",
            "found": "other_qr_code" if problem else "no_qr_code",
            "next": (
                "Read the Wi-Fi name and password printed in the attached photo. If both are clearly legible, "
                "call wifi save with them. If not, say what is unreadable and ask for a closer or steadier look."
            ),
            "b64_im": base64.b64encode(jpeg).decode("ascii"),
            **report,
        }

    async def _propose_save(self, deps: ToolDependencies, network: WifiNetwork, source: str) -> Dict[str, Any]:
        """Check one network and park it for the user's yes. Changes nothing."""
        if source != "qr_code" and network.password:
            # Before any check that can turn the request down: a password that
            # was said aloud is in the transcript whether or not it is accepted.
            _keep_password_out_of_the_transcript(deps)
        problem = wifi_scan.problem_with(network)
        if problem is not None:
            return {"ok": False, "status": "invalid_network", "error": problem}
        saved = await asyncio.to_thread(wifi_profiles.profiles)
        if saved is None:
            return {"ok": False, "status": "unknown", "error": "The network manager did not answer."}
        existing = [p for p in saved if p.ssid == network.ssid]
        if any(p.active for p in existing):
            return {"ok": True, "status": "already_connected", "ssid": network.ssid, "source": source}
        if existing and source != "qr_code" and not network.password and existing[0].secured:
            # A password the model failed to read must not wipe a stored one.
            return {
                "ok": False,
                "status": "password_missing",
                "ssid": network.ssid,
                "error": "That network is already saved with a password. Read the password too, or leave it as it is.",
            }
        verb = "replace the saved password of" if existing else "save"
        if source == "qr_code":
            secret = "its password from the QR code" if network.password else "no password (an open network)"
            summary = f"{verb} the Wi-Fi network “{network.ssid}” with {secret}"
        elif network.password:
            summary = f"{verb} the Wi-Fi network “{network.ssid}” with the password “{network.password}”"
        else:
            summary = f"{verb} the Wi-Fi network “{network.ssid}” as an open network with no password"
        armed = GATE.arm(self.name, summary, {"op": "save", "network": network})
        return {**armed, "ssid": network.ssid, "source": source}

    async def _propose_join(self, wanted: str) -> Dict[str, Any]:
        """Check that a switch can work, and park it for the user's yes."""
        saved = await asyncio.to_thread(wifi_profiles.profiles)
        if saved is None:
            return {"ok": False, "status": "unknown", "error": "The network manager did not answer."}
        target = wifi_profiles.find(saved, wanted)
        if target is None:
            return {
                "ok": False,
                "status": "not_saved",
                "error": "That network is not saved yet. Save it first.",
                "saved_networks": [p.ssid for p in saved],
            }
        if target.active:
            return {"ok": True, "status": "already_connected", "ssid": target.ssid}
        # A hidden network never shows up in a scan, so only a visible one can be checked.
        in_range = None if target.hidden else await asyncio.to_thread(wifi_profiles.visible, rescan=True)
        if in_range is not None and target.ssid not in in_range:
            return {
                "ok": False,
                "status": "not_in_range",
                "ssid": target.ssid,
                "error": "That network is not in range.",
            }
        current = next((p.ssid for p in saved if p.active), None)
        fallback = f" and go back to “{current}” if it does not connect" if current else ""
        summary = f"switch Wi-Fi to “{target.ssid}” now{fallback}; the conversation pauses while the network changes"
        armed = GATE.arm(self.name, summary, {"op": "join", "uuid": target.uuid, "ssid": target.ssid})
        return {**armed, "ssid": target.ssid}

    async def _execute_confirmed(self, action: str) -> Dict[str, Any]:
        """Run the action the user approved, settling the claim on every path."""
        pending = GATE.claim(self.name)
        if pending is None:
            return confirmation_expired()
        try:
            payload = pending.payload
            if action not in _CONFIRMS[payload["op"]]:
                # The yes was given to one action and this call names another.
                return {
                    "ok": False,
                    "status": "confirmation_mismatch",
                    "error": "A different Wi-Fi action was waiting for the yes. Nothing was done; ask again.",
                }
            if payload["op"] == "join":
                task = asyncio.create_task(_switch_later(str(payload["uuid"])), name="wifi-switch")
                _background.add(task)
                task.add_done_callback(_background.discard)
                return {
                    "ok": True,
                    "status": "switching_soon",
                    "ssid": payload["ssid"],
                    "instruction": (
                        "Say now, briefly, that you are switching networks and will be quiet for up to a minute. "
                        "The outcome is announced when the connection is back."
                    ),
                }
            network: WifiNetwork = payload["network"]
            result = await asyncio.to_thread(wifi_profiles.save, network)
            result["ssid"] = network.ssid
            if result.get("status") in ("saved", "password_replaced", "already_saved"):
                result["connection"] = (
                    "Unchanged. The saved network could not be set to join by itself; ask to switch to move to it."
                    if result.get("joins_automatically") is False
                    else "Unchanged. The robot joins this network by itself, also after a restart, when it is in "
                    "range and the current one is not; ask to switch to move to it now."
                )
            return result
        finally:
            # Saving and switching are not retried on the same approval: a
            # failure has to be described and approved again.
            GATE.complete(self.name, pending.claim_id)
