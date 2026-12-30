"""Turn a burst of camera frames into a Wi-Fi network to save (D-064).

Three jobs, all on the robot and all pure enough to test without one:

- **Pick the best photo.** `sharpness` scores focus and motion blur, so the tool
  can take a few frames and keep the clearest one.
- **Read a Wi-Fi QR code.** `read_qr_texts` decodes with `zxing-cpp` (the one
  dependency this feature adds, approved 2026-12-30) and `parse_wifi_qr` reads
  the `WIFI:T:..;S:..;P:..;;` payload phones and routers show. A password read
  this way never leaves the robot.
- **Hand over a photo.** With no QR code in view, `encode_jpeg` turns the best
  frame into the JPEG the model reads the printed name and password from. The
  encoder is the ffmpeg binary the `imageio-ffmpeg` wheel already ships, as in
  `face_snapshot.py`: the app has no image library.

Nothing here logs a network name or a password.
"""

from __future__ import annotations
import re
import logging
import subprocess
from typing import Any, Final
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from reachy_companion.hanova.ytdlp import ffmpeg_exe


logger = logging.getLogger(__name__)

WPA: Final[str] = "wpa"
SAE: Final[str] = "sae"
OPEN: Final[str] = "open"
SECURITIES: Final[tuple[str, ...]] = (WPA, SAE, OPEN)

# Pollen's own access-point profile (`daemon/app/routers/wifi_config.py`). A
# network saved under this name would collide with it in NetworkManager.
RESERVED_NAME: Final[str] = "Hotspot"

ENCODE_TIMEOUT_S: Final[float] = 10.0
# mjpeg's -q:v runs 2 (best) to 31. Small print has to survive the encode.
_JPEG_QSCALE: Final[str] = "3"

_HEX_KEY = re.compile(r"[0-9A-Fa-f]{64}")


@dataclass(frozen=True)
class WifiNetwork:
    """One network as it will be saved. `password` is empty for an open network."""

    ssid: str
    password: str = ""
    security: str = WPA
    hidden: bool = False


def problem_with(network: WifiNetwork) -> str | None:
    """Return a fixed, speakable reason this network cannot be saved, or None."""
    ssid_bytes = len(network.ssid.encode("utf-8"))
    if not network.ssid.strip() or ssid_bytes > 32 or any(ord(ch) < 32 for ch in network.ssid):
        return "The network name must be 1 to 32 bytes of visible text."
    if network.ssid == RESERVED_NAME:
        return "That name is reserved for the robot's own hotspot."
    if network.security not in SECURITIES:
        return "Only WPA, WPA3 and open networks are supported."
    if network.security == OPEN:
        return "An open network takes no password." if network.password else None
    if any(ord(ch) < 32 or ord(ch) > 126 for ch in network.password):
        return "The password has characters a Wi-Fi password cannot contain."
    if network.security == WPA and not (8 <= len(network.password) <= 63 or _HEX_KEY.fullmatch(network.password)):
        return "A Wi-Fi password is 8 to 63 characters."
    if not network.password:
        return "This network needs a password."
    return None


def _qr_fields(body: str) -> dict[str, str]:
    r"""Split `T:WPA;S:name;P:pass;;`, where `\` escapes the next character.

    A value wrapped in unescaped double quotes loses them: the format quotes a
    value that could be mistaken for hex. Escaped quotes are part of the value.
    """
    fields: dict[str, str] = {}
    key: str | None = None
    current: list[tuple[str, bool]] = []  # (character, was escaped)

    def close() -> None:
        if key is None:
            return
        value = current
        if len(value) >= 2 and value[0] == ('"', False) and value[-1] == ('"', False):
            value = value[1:-1]
        fields.setdefault(key.upper(), "".join(char for char, _ in value))

    chars = iter(body)
    for char in chars:
        if char == "\\":
            current.append((next(chars, ""), True))
        elif char == ":" and key is None:
            key, current = "".join(c for c, _ in current), []
        elif char == ";":
            close()
            key, current = None, []
        else:
            current.append((char, False))
    close()
    return fields


def _qr_security(kind: str, has_password: bool) -> str | None:
    """Map the code's `T` field to a security this robot can join, or None."""
    if "EAP" in kind or kind == "WEP":
        return None
    if kind in ("SAE", "WPA3"):
        return SAE
    if kind.startswith("WPA"):  # WPA, WPA2, WPA/WPA2, WPA2-PSK
        return WPA
    if kind == "NOPASS":
        return OPEN
    if kind == "":  # some generators leave the type out
        return WPA if has_password else OPEN
    return None


def parse_wifi_qr(text: str) -> tuple[WifiNetwork | None, str | None]:
    """Read one QR payload. Returns `(network, None)` or `(None, problem code)`.

    Problem codes: `not_wifi` (some other QR code), `unsupported_security`
    (enterprise login or WEP) and `invalid` (a Wi-Fi code this robot cannot use).
    """
    text = text.lstrip("\ufeff \t\r\n")
    if text[:5].upper() != "WIFI:":
        return None, "not_wifi"
    fields = _qr_fields(text[5:])
    password = fields.get("P", "")
    security = _qr_security(fields.get("T", "").strip().upper(), bool(password))
    if security is None:
        return None, "unsupported_security"
    if security != OPEN and not password:
        return None, "invalid"
    network = WifiNetwork(
        ssid=fields.get("S", ""),
        password="" if security == OPEN else password,
        security=security,
        hidden=fields.get("H", "").lower() == "true",
    )
    return (network, None) if problem_with(network) is None else (None, "invalid")


def sharpness(frame: NDArray[Any]) -> float:
    """Score focus and motion blur: the variance of a Laplacian. Higher is sharper.

    Every second pixel is enough to rank frames of one scene against each
    other, and keeps a full-HD frame to a few milliseconds on the robot.
    """
    if frame.ndim not in (2, 3) or frame.shape[0] < 6 or frame.shape[1] < 6:
        return 0.0
    small = frame[::2, ::2].astype(np.float32)
    if small.ndim == 2:
        gray = small
    elif small.shape[2] == 3:
        gray = small @ np.array([0.114, 0.587, 0.299], dtype=np.float32)
    else:
        gray = small.mean(axis=2)
    laplacian = 4.0 * gray[1:-1, 1:-1] - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:]
    return float(laplacian.var())


def sharpest_first(frames: list[NDArray[Any]]) -> list[NDArray[Any]]:
    """Return the frames ordered from the clearest to the blurriest."""
    return [frame for _, _, frame in sorted(((sharpness(f), -i, f) for i, f in enumerate(frames)), reverse=True)]


def qr_reader_available() -> bool:
    """Whether the QR decoder is installed. An older install simply lacks it."""
    try:
        import zxingcpp  # noqa: F401
    except Exception:  # noqa: BLE001 - a broken wheel must degrade, not raise
        return False
    return True


def read_qr_texts(frame: NDArray[Any]) -> list[str]:
    """Return the text of every QR code in one BGR frame. Never raises."""
    try:
        import zxingcpp

        found = zxingcpp.read_barcodes(
            np.ascontiguousarray(frame),
            formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode),
            text_mode=zxingcpp.TextMode.Plain,
        )
        return [str(code.text) for code in found if code.valid and code.text]
    except Exception as exc:  # noqa: BLE001 - one unreadable frame must not fail the scan
        logger.warning("QR decoding failed: %s", type(exc).__name__)
        return []


def encode_jpeg(frame: NDArray[Any]) -> bytes | None:
    """Encode one BGR frame as JPEG bytes with the bundled ffmpeg, or None."""
    ffmpeg = ffmpeg_exe()
    if not ffmpeg or frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 3:
        logger.warning("Wi-Fi photo not encoded: no bundled ffmpeg or not a BGR frame")
        return None
    height, width = int(frame.shape[0]), int(frame.shape[1])
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24"]
    cmd += ["-s", f"{width}x{height}", "-i", "-", "-frames:v", "1", "-q:v", _JPEG_QSCALE]
    cmd += ["-f", "image2", "-c:v", "mjpeg", "pipe:1"]
    try:
        done = subprocess.run(
            cmd,
            input=np.ascontiguousarray(frame).tobytes(),
            capture_output=True,
            timeout=ENCODE_TIMEOUT_S,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Wi-Fi photo not encoded: %s", type(exc).__name__)
        return None
    jpeg = done.stdout
    if done.returncode != 0 or not jpeg.startswith(b"\xff\xd8") or not jpeg.endswith(b"\xff\xd9"):
        logger.warning("Wi-Fi photo not encoded: ffmpeg exit %s", done.returncode)
        return None
    return jpeg
