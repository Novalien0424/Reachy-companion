import time
import base64
import asyncio
import logging
import threading
from typing import Any, Dict

from reachy_companion.hanova import tv_session
from reachy_companion.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)

_STILL_LOCK = threading.Lock()
# The SDK waits 20 ms for a frame and the camera sends one every 33 ms or more, so
# one pull can come back empty: on 2027-01-02 two of ten stills failed that way,
# each after 23 ms, and one was the photo of a photo-and-upload.
_STILL_WAIT_S = 0.8
_STILL_GAP_S = 0.03


def _grab_still(media: Any) -> bytes | None:
    deadline = time.monotonic() + _STILL_WAIT_S
    with _STILL_LOCK:
        tries = 0
        while True:
            tries += 1
            jpeg: bytes | None = media.get_frame_jpeg()
            if jpeg is not None or time.monotonic() >= deadline:
                break
            time.sleep(_STILL_GAP_S)
    if tries > 1:
        logger.info("camera: %s after %d tries", "a frame" if jpeg is not None else "no frame", tries)
    return jpeg


async def take_still(deps: ToolDependencies) -> bytes | None:
    """Grab one JPEG from the camera without blocking the event loop.

    The grab and the encode take tens of milliseconds on the robot, and speech
    shares the loop. One still at a time: the SDK encodes through one pipeline.
    """
    return await asyncio.to_thread(_grab_still, deps.reachy_mini.media)


class Camera(Tool):
    """Take a picture with the camera to see what is in front of the robot."""

    name = "camera"
    description = (
        "Take a picture where the head already points and describe what is in front of you now; it moves "
        "nothing. Use when: the user asks what you see, what they are holding or wearing, or how they "
        "look, or asks you to look with no direction — call it rather than asking which way. Do NOT use "
        "when: the user names a direction (左邊、右邊、上面、下面、轉過去) — that is look_around, which turns first; or "
        "asks who someone is or whether you know them — that is face with action=identify; or asks about the "
        "video playing on the TV — answer from the title the nas or youtube call returned."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": (
                    "What to look at or answer from the picture."
                ),
            },
        },
        "required": ["question"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Take a picture with the camera and return the base64-encoded JPEG."""
        question = (kwargs.get("question") or "").strip()
        if not question:
            logger.warning("camera: empty question")
            return {"error": "question must be a non-empty string"}

        logger.info("Tool call: camera question=%s", question[:120])

        if not deps.camera_enabled:
            logger.error("Camera is disabled")
            return {"error": "Camera is disabled"}

        jpeg_bytes = await take_still(deps)
        if jpeg_bytes is None:
            logger.error("No frame available from camera")
            return {"error": "No frame available"}

        result: Dict[str, Any] = {"b64_im": base64.b64encode(jpeg_bytes).decode("utf-8")}
        # Ours (2026-10-31): asked 「我們在哪裡？」 during a clip, mini looked with the
        # camera 2 of 3 times. The picture shows the room; what the TV plays is
        # here, by name, next to it.
        on_tv = tv_session.on_tv()
        if on_tv is not None:
            result["video_on_tv"] = on_tv
        return result
