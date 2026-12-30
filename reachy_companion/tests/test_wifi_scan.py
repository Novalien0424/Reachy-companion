"""Choosing the best photo and reading a Wi-Fi QR code, without a robot (D-064)."""

from __future__ import annotations

import numpy as np
import pytest

from reachy_companion import wifi_scan
from reachy_companion.wifi_scan import SAE, WPA, OPEN, WifiNetwork, problem_with, parse_wifi_qr


def qr_frame(text: str, *, scale: int = 4, size: tuple[int, int] = (720, 1280)) -> np.ndarray:
    """Return a synthetic BGR camera frame with one QR code on a grey wall."""
    zxingcpp = pytest.importorskip("zxingcpp")
    code = np.array(zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode).to_image(scale=scale))
    frame = np.full((*size, 3), 180, dtype=np.uint8)
    frame[100 : 100 + code.shape[0], 300 : 300 + code.shape[1]] = code[..., None]
    return frame


def blurred(frame: np.ndarray, width: int) -> np.ndarray:
    """Smear a frame sideways over `width` pixels, the way a moving hand does."""
    wide = frame.astype(np.float32)
    return (sum(np.roll(wide, shift, 1) for shift in range(width)) / width).astype(np.uint8)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("WIFI:T:WPA;S:HomeNet;P:correct horse;;", WifiNetwork("HomeNet", "correct horse", WPA)),
        ("WIFI:S:HomeNet;T:WPA2;P:correct horse;H:true;;", WifiNetwork("HomeNet", "correct horse", WPA, True)),
        ("wifi:t:SAE;s:New Net;p:longer-secret;;", WifiNetwork("New Net", "longer-secret", SAE)),
        ("WIFI:T:nopass;S:Cafe;;", WifiNetwork("Cafe", "", OPEN)),
        ("WIFI:S:Cafe;;", WifiNetwork("Cafe", "", OPEN)),
        # `\` escapes the separators, and quotes guard a value that looks like hex.
        (r"WIFI:T:WPA;S:Semi\;Colon;P:pa\:ss\\word\,1;;", WifiNetwork("Semi;Colon", r"pa:ss\word,1", WPA)),
        ('WIFI:T:WPA;S:"abcdef";P:"12345678";;', WifiNetwork("abcdef", "12345678", WPA)),
        # Quotes that are escaped belong to the password.
        (r"WIFI:T:WPA;S:Net;P:\"quoted pass\";;", WifiNetwork("Net", '"quoted pass"', WPA)),
        # What home routers actually print for the type, and a type left out.
        ("WIFI:T:WPA/WPA2;S:Net;P:12345678;;", WifiNetwork("Net", "12345678", WPA)),
        ("WIFI:T:WPA2-PSK;S:Net;P:12345678;;", WifiNetwork("Net", "12345678", WPA)),
        ("WIFI:T:WPA3;S:Net;P:12345678;;", WifiNetwork("Net", "12345678", SAE)),
        ("WIFI:S:Net;P:12345678;;", WifiNetwork("Net", "12345678", WPA)),
        ("\ufeff  WIFI:T:nopass;S:Cafe;P:ignored;;", WifiNetwork("Cafe", "", OPEN)),
    ],
)
def test_wifi_qr_payloads_are_read_exactly(text: str, expected: WifiNetwork) -> None:
    """Every field order, escape and security word phones and routers print."""
    assert parse_wifi_qr(text) == (expected, None)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("https://example.invalid/menu", "not_wifi"),
        ("WIFI:T:WEP;S:Old;P:abcde;;", "unsupported_security"),
        ("WIFI:T:WPA2-EAP;S:Office;E:PEAP;I:someone;P:secret-secret;;", "unsupported_security"),
        ("WIFI:T:SOMETHING;S:Net;P:12345678;;", "unsupported_security"),
        ("WIFI:T:WPA;S:HomeNet;;", "invalid"),
        ("WIFI:T:WPA;S:HomeNet;P:short;;", "invalid"),
        ("WIFI:T:WPA;P:correct horse;;", "invalid"),
        ("WIFI:T:WPA;S:Hotspot;P:correct horse;;", "invalid"),
    ],
)
def test_unusable_qr_codes_are_named_not_saved(text: str, problem: str) -> None:
    """A code the robot cannot join comes back as a reason, never as a network."""
    assert parse_wifi_qr(text) == (None, problem)


@pytest.mark.parametrize(
    "network",
    [
        WifiNetwork("", "12345678"),
        WifiNetwork("x" * 33, "12345678"),
        WifiNetwork("網" * 11, "12345678"),  # 33 bytes of UTF-8
        WifiNetwork("Net", "1234567"),
        WifiNetwork("Net", "x" * 64),
        WifiNetwork("Net", "密碼密碼密碼密碼"),
        WifiNetwork("Net", "tab\tinside"),
        WifiNetwork("Net", "12345678", OPEN),
        WifiNetwork("Net", "", SAE),
        WifiNetwork("Net", "12345678", "wep"),
        WifiNetwork("Hotspot", "12345678"),
    ],
)
def test_networks_that_cannot_work_are_refused(network: WifiNetwork) -> None:
    """The limits are the standard's, so a misread fails here and not on the radio."""
    assert problem_with(network)


def test_usable_networks_pass() -> None:
    """Ordinary passphrases, a raw 64-hex key and a UTF-8 name are all valid."""
    for network in (
        WifiNetwork("Net", "12345678"),
        WifiNetwork("Net", "x" * 63),
        WifiNetwork("Net", "a" * 64),
        WifiNetwork("網" * 10, "12345678"),
        WifiNetwork("Net", "", OPEN),
        WifiNetwork("Net", "pw", SAE),
    ):
        assert problem_with(network) is None


def test_the_sharpest_photo_is_picked_from_the_burst() -> None:
    """A steady frame outranks the same scene smeared by motion, wherever it sits in the burst."""
    sharp = qr_frame("WIFI:T:WPA;S:HomeNet;P:correct horse;;", size=(360, 640))
    soft, softer = blurred(sharp, 3), blurred(sharp, 9)
    assert wifi_scan.sharpness(sharp) > wifi_scan.sharpness(soft) > wifi_scan.sharpness(softer)
    ranked = wifi_scan.sharpest_first([softer, sharp, soft])
    assert ranked[0] is sharp and ranked[1] is soft and ranked[2] is softer
    assert wifi_scan.sharpness(np.zeros((2, 2, 3), np.uint8)) == 0.0
    # A grey or four-channel frame is scored, not an error.
    assert wifi_scan.sharpness(sharp[..., 0]) > wifi_scan.sharpness(soft[..., 0])
    assert wifi_scan.sharpness(np.dstack([sharp, sharp[..., :1]])) > 0.0


def test_a_qr_code_in_a_camera_frame_is_decoded_on_the_robot() -> None:
    """The real decoder reads a real QR code out of a full frame, escapes intact."""
    text = r"WIFI:T:WPA;S:Test\;Net;P:pa\:ss\\word1;;"
    frame = qr_frame(text)
    assert wifi_scan.qr_reader_available()
    assert wifi_scan.read_qr_texts(frame) == [text]
    assert parse_wifi_qr(text) == (WifiNetwork("Test;Net", r"pa:ss\word1", WPA), None)
    assert wifi_scan.read_qr_texts(np.full((720, 1280, 3), 180, np.uint8)) == []


def test_the_best_photo_becomes_a_jpeg() -> None:
    """The bundled ffmpeg turns a BGR frame into the JPEG the model reads."""
    if wifi_scan.ffmpeg_exe() is None:
        pytest.skip("no bundled ffmpeg in this environment")
    jpeg = wifi_scan.encode_jpeg(np.full((90, 160, 3), 120, np.uint8))
    assert jpeg is not None and jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9")
    assert wifi_scan.encode_jpeg(np.zeros((90, 160), np.uint8)) is None
