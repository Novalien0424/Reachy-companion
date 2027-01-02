"""Tests for the camera tool."""

import base64
from unittest.mock import MagicMock

import pytest

from reachy_companion.tools import camera
from reachy_companion.tools.camera import Camera
from reachy_companion.tools.core_tools import ToolDependencies


@pytest.mark.asyncio
async def test_camera_tool_returns_base64_of_sdk_jpeg() -> None:
    """The tool base64-encodes the JPEG bytes returned by the SDK."""
    jpeg_bytes = b"\xff\xd8jpeg\xff\xd9"
    reachy_mini = MagicMock()
    reachy_mini.media.get_frame_jpeg.return_value = jpeg_bytes

    deps = ToolDependencies(
        reachy_mini=reachy_mini,
        movement_manager=MagicMock(),
        camera_enabled=True,
    )

    result = await Camera()(deps, question="What color is this?")

    assert result["b64_im"] == base64.b64encode(jpeg_bytes).decode("utf-8")


@pytest.mark.asyncio
async def test_camera_tool_reports_error_when_no_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no frame for the whole wait the tool returns an error."""
    monkeypatch.setattr(camera, "_STILL_WAIT_S", 0.1)
    reachy_mini = MagicMock()
    reachy_mini.media.get_frame_jpeg.return_value = None

    deps = ToolDependencies(
        reachy_mini=reachy_mini,
        movement_manager=MagicMock(),
        camera_enabled=True,
    )

    result = await Camera()(deps, question="What color is this?")

    assert "error" in result
    assert reachy_mini.media.get_frame_jpeg.call_count > 1, "one empty pull is not yet a dead camera"


@pytest.mark.asyncio
async def test_camera_tool_asks_again_when_a_pull_comes_back_empty() -> None:
    """The SDK waits 20 ms a pull; an empty one between two frames is asked again (2027-01-02)."""
    jpeg_bytes = b"\xff\xd8jpeg\xff\xd9"
    reachy_mini = MagicMock()
    reachy_mini.media.get_frame_jpeg.side_effect = [None, None, jpeg_bytes]
    deps = ToolDependencies(reachy_mini=reachy_mini, movement_manager=MagicMock(), camera_enabled=True)

    result = await Camera()(deps, question="What color is this?")

    assert result["b64_im"] == base64.b64encode(jpeg_bytes).decode("utf-8")
    assert reachy_mini.media.get_frame_jpeg.call_count == 3


@pytest.mark.asyncio
async def test_camera_tool_reports_error_when_camera_disabled() -> None:
    """With the camera disabled the tool returns an error and never reads a frame."""
    reachy_mini = MagicMock()
    deps = ToolDependencies(
        reachy_mini=reachy_mini,
        movement_manager=MagicMock(),
        camera_enabled=False,
    )

    result = await Camera()(deps, question="What color is this?")

    assert "error" in result
    reachy_mini.media.get_frame_jpeg.assert_not_called()
