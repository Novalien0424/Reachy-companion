"""Make a camera still small enough for the Live data channel.

A still travels to Live as one event on the WebRTC data channel, and the
channel refuses an event above the size the two ends agreed on. A full camera
frame is larger than that. On 2026-12-31 a `look_around` picture was refused,
the request was left without its result and Reachy stopped answering (D-068).
"""

import logging
from typing import Any


logger = logging.getLogger(__name__)

# Tried in order until one fits. Detail first: the model reads small print in
# a still, so the frame keeps its size for as long as quality alone can pay.
_STEPS: tuple[tuple[int, int], ...] = ((0, 70), (0, 50), (960, 60), (960, 40), (640, 50), (640, 30), (480, 30))
_ENCODE_WAIT_S = 3


def _encode(gst: Any, jpeg: bytes, width: int, quality: int) -> bytes | None:
    scale = f"videoscale ! video/x-raw,width={width},pixel-aspect-ratio=1/1 ! " if width else ""
    pipe = gst.parse_launch(
        "appsrc name=src caps=image/jpeg ! jpegdec ! videoconvert ! "
        f"{scale}jpegenc quality={quality} ! appsink name=out sync=false"
    )
    try:
        src = pipe.get_by_name("src")
        src.emit("push-buffer", gst.Buffer.new_wrapped(jpeg))
        src.emit("end-of-stream")
        pipe.set_state(gst.State.PLAYING)
        sample = pipe.get_by_name("out").emit("try-pull-sample", _ENCODE_WAIT_S * gst.SECOND)
        if sample is None:
            return None
        buffer = sample.get_buffer()
        return bytes(buffer.extract_dup(0, buffer.get_size()))
    finally:
        pipe.set_state(gst.State.NULL)


def shrink_jpeg(jpeg: bytes, max_bytes: int) -> bytes | None:
    """Return the still within `max_bytes`, re-encoded only as far as needed, or None."""
    if len(jpeg) <= max_bytes:
        return jpeg
    try:
        from reachy_companion.live.transport import _gst

        gst = _gst()[0]
        for width, quality in _STEPS:
            small = _encode(gst, jpeg, width, quality)
            if small and len(small) <= max_bytes:
                logger.info(
                    "Live still reduced bytes=%d to %d width=%s quality=%d",
                    len(jpeg),
                    len(small),
                    width or "kept",
                    quality,
                )
                return small
    except Exception as exc:
        logger.warning("Live still could not be reduced (%s)", type(exc).__name__)
        return None
    logger.warning("Live still of %d bytes does not fit %d bytes at any size", len(jpeg), max_bytes)
    return None
