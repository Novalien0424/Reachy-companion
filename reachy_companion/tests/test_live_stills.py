"""Stills are fitted to the Live data channel with the GStreamer the transport already uses."""

import logging

import numpy as np
import pytest


pytest.importorskip("gi")

from reachy_companion.live import stills, transport  # noqa: E402


def _pull(gst, launch: str, payload: bytes):
    pipe = gst.parse_launch(launch)
    src = pipe.get_by_name("src")
    src.emit("push-buffer", gst.Buffer.new_wrapped(payload))
    src.emit("end-of-stream")
    pipe.set_state(gst.State.PLAYING)
    sample = pipe.get_by_name("out").emit("try-pull-sample", 5 * gst.SECOND)
    pipe.set_state(gst.State.NULL)
    return sample


@pytest.fixture(scope="module")
def gst():
    """Skip where GStreamer has no JPEG codec."""
    try:
        g = transport._gst()[0]
    except Exception:
        pytest.skip("GStreamer is not available")
    if not all(g.ElementFactory.find(name) for name in ("jpegenc", "jpegdec", "videoscale")):
        pytest.skip("GStreamer has no JPEG codec")
    return g


@pytest.fixture(scope="module")
def frame_jpeg(gst) -> bytes:
    """Encode a detailed 1280x720 frame the way the SDK encodes a still."""
    rng = np.random.default_rng(1)
    frame = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
    frame[::2] //= 2
    sample = _pull(
        gst,
        "appsrc name=src caps=video/x-raw,format=BGR,width=1280,height=720,framerate=1/1 ! "
        "videoconvert ! video/x-raw,format=I420 ! jpegenc ! appsink name=out sync=false",
        frame.tobytes(),
    )
    buffer = sample.get_buffer()
    return bytes(buffer.extract_dup(0, buffer.get_size()))


def _size(gst, jpeg: bytes) -> tuple[int, int]:
    sample = _pull(gst, "appsrc name=src caps=image/jpeg ! jpegdec ! appsink name=out sync=false", jpeg)
    shape = sample.get_caps().get_structure(0)
    return shape.get_value("width"), shape.get_value("height")


def test_a_still_that_fits_is_left_alone(frame_jpeg: bytes) -> None:
    """Nothing is re-encoded without need."""
    assert stills.shrink_jpeg(frame_jpeg, len(frame_jpeg)) is frame_jpeg


def test_a_full_frame_is_reduced_to_fit_the_default_channel(gst, frame_jpeg: bytes) -> None:
    """A 720p still is several times the 64 KiB a default data channel takes."""
    room = (65536 - 1024) * 3 // 4 - 3
    assert len(frame_jpeg) > room

    small = stills.shrink_jpeg(frame_jpeg, room)

    assert small is not None and len(small) <= room
    assert small.startswith(b"\xff\xd8") and small.endswith(b"\xff\xd9")
    width, height = _size(gst, small)
    assert width * 9 == height * 16


def test_quality_pays_before_size(gst, frame_jpeg: bytes) -> None:
    """Small print needs the pixels, so the frame keeps its size while quality alone is enough."""
    small = stills.shrink_jpeg(frame_jpeg, len(frame_jpeg) * 2 // 3)

    assert small is not None and _size(gst, small) == (1280, 720)


def test_a_still_that_fits_at_no_size_is_refused(frame_jpeg: bytes, caplog) -> None:
    """The caller is told, and sends nothing."""
    with caplog.at_level(logging.WARNING):
        assert stills.shrink_jpeg(frame_jpeg, 200) is None
    assert "does not fit" in caplog.text


def test_bytes_that_are_no_picture_are_refused() -> None:
    """A damaged still cannot hang the request."""
    assert stills.shrink_jpeg(b"not a jpeg" * 100, 50) is None


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("v=0\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\na=max-message-size:20000\r\n", (20000, "answer")),
        ("v=0\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\na=sctp-port:5000\r\n", (65536, "default")),
        # What OpenAI answered on 2027-01-01, while the robot refused a 70 KB event itself.
        ("v=0\r\na=max-message-size:1073741823\r\n", (65536, "local")),
        ("v=0\r\na=max-message-size:0\r\n", (65536, "local")),
    ],
)
def test_the_channel_limit_comes_from_the_answer(answer: str, expected: tuple[int, str]) -> None:
    """Never more than the robot's own media stack sends, whatever the answer allows."""
    assert transport.LivePeer._message_limit(answer) == expected


def test_reading_the_limit_never_asks_the_media_stack() -> None:
    """Asking webrtcbin for its SCTP transport at this point kept the channel shut on the robot (D-069)."""
    touched: list[str] = []

    class Untouchable:
        def __getattr__(self, name: str) -> object:
            touched.append(name)
            raise AttributeError(name)

    peer = transport.LivePeer.__new__(transport.LivePeer)
    peer.g, peer.rtc, peer.sdp = transport._gst()
    peer.peer = Untouchable()
    peer._command = lambda name, value: None  # type: ignore[method-assign]

    peer.answer("v=0\r\no=- 1 1 IN IP4 0.0.0.0\r\ns=-\r\nt=0 0\r\na=max-message-size:1000\r\n")

    assert peer.max_message_bytes == 1000
    assert touched == []
