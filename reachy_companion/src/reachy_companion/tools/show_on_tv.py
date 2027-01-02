"""Generate a picture and put it on the TV (D-018, R2/R4). Filename == Tool.name.

The image is generated with the OpenAI Images API, written into the LAN-served
media cache, and cast by URL through a Home Assistant script. The TV fetches the
URL itself, so the base URL must be the robot's own LAN address -- which is what
`HANOVA_MEDIA_HTTP_BASE` is for.
"""

from __future__ import annotations
import time
import asyncio
import logging
from typing import Any, Dict

from reachy_companion.hanova import nas, images, redact, settings, local_cast, tv_session, media_store
from reachy_companion.home_net import AWAY, HOME, home_state, home_unknown, away_from_home
from reachy_companion.hanova.ha_client import (
    ha_get_state,
    ha_run_script,
    media_app_name,
    media_content_id,
    media_state_and_title,
)
from reachy_companion.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)

_IMAGE_CAST_TIMEOUT_S = 60.0
_AWAY_TV_TIMEOUT_S = 25.0
_IMAGE_POLL_S = 0.5


async def confirm_image_cast(entity: str, url: str, *, timeout_s: float) -> Dict[str, Any]:
    """Read back this picture's unique URL. A still image can leave Cast idle."""
    if not entity or timeout_s <= 0:
        return {"confirmed": None, "state": None}
    deadline = time.monotonic() + timeout_s
    last_state = "unknown"
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        try:
            reply = await asyncio.wait_for(
                ha_get_state(entity, timeout_s=min(remaining, 10.0)),
                timeout=remaining,
            )
        except TimeoutError:
            break
        if reply.get("ok"):
            last_state, _ = media_state_and_title(reply)
            if media_content_id(reply) == url:
                if last_state in {"playing", "paused"} or (
                    last_state == "idle" and media_app_name(reply) == "Default Media Receiver"
                ):
                    return {"confirmed": True, "state": last_state}
        await asyncio.sleep(min(_IMAGE_POLL_S, max(0.0, deadline - time.monotonic())))
    logger.info("image cast unconfirmed: target state %s", redact.ident(last_state))
    return {"confirmed": False, "state": last_state}


class ShowOnTv(Tool):
    """Draw something and show it on the living-room TV."""

    name = "show_on_tv"
    description = "Draw a picture and show it on the TV. 用於把畫面或圖片放到電視上。"
    parameters_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "request": {
                "type": "string",
                "description": "What the picture should show.",
            },
        },
        "required": ["request"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Generate an image, publish it on the LAN, and cast it to the TV."""
        # `OPENAI_API_KEY` and the live media mount are both prerequisites in
        # settings.TOOL_PREREQS, so no client is constructed to answer this
        # (findings 10, 11 and 18).
        available, reason = settings.tool_status(self.name)
        if not available:
            return settings.unavailable(reason)
        # Round 2, finding 3: UNKNOWN does no work. That matters most here --
        # the round-1 shape generated a real (billed) image and wrote it to disk
        # before discovering it could not cast it.
        verdict = await home_state()
        if verdict == AWAY and not settings.is_away():
            return away_from_home()
        if verdict not in (HOME, AWAY):
            # Round 2, finding 3: UNKNOWN is not permission. Nothing is
            # resolved, downloaded, generated, staged or cast on this path.
            return home_unknown()

        request = str(kwargs.get("request", "")).strip()
        if not request:
            return {"ok": False, "error": "request is required"}

        logger.info("Tool call: show_on_tv request=%s", redact.text(request))
        if settings.is_away():
            # The picture is billed, so make sure there is a TV to show it on first (D-063).
            tv = await ha_get_state(settings.cast_entity(), timeout_s=_AWAY_TV_TIMEOUT_S)
            if not tv.get("ok"):
                return {"ok": False, "error": tv.get("tv_error") or "The TV could not be reached, so no picture was made."}
            refusal = local_cast.url_refusal()
            if refusal:
                return {"ok": False, "error": refusal}
        try:
            images_dir = media_store.media_dir("images", deps.instance_path)
        except OSError as exc:
            logger.warning("Could not open the image cache: %s", redact.error(exc))
            return {"ok": False, "error": "the image cache is unavailable"}
        generated = await images.generate_image(request, images_dir)
        if not generated["ok"]:
            return {"ok": False, "error": generated["error"]}

        url = media_store.media_url("images", str(generated["filename"]))
        if url is None:
            return {"ok": False, "error": "HANOVA_MEDIA_HTTP_BASE is not set; the TV has no URL to fetch."}

        fields: Dict[str, Any] = {"url": url, "media_type": "image/png"}
        entity = settings.cast_entity()
        if entity:
            fields["entity_id"] = entity
        cast = await ha_run_script(
            settings.ha_script_image_url(),
            fields,
            timeout_s=_IMAGE_CAST_TIMEOUT_S,
        )
        media_store.prune("images", deps.instance_path, settings.image_keep())
        if not cast["ok"]:
            logger.info("show_on_tv cast failed: %s", redact.text(cast.get("error") or ""))
            return {
                "ok": False,
                "status": "cast_failed",
                "url": url,
                "error": "The picture was generated, but Home Assistant did not confirm the cast request. "
                "Ask the user to check the TV before attempting another paid generation.",
            }
        check = await confirm_image_cast(entity, url, timeout_s=settings.cast_confirm_timeout_s())
        if check["confirmed"] is False:
            return {
                "ok": False,
                "status": "tv_not_responding",
                "tv_state": check["state"],
                "url": url,
                "error": "The picture was generated, but the TV has not confirmed this image. "
                "Ask the user to check the screen before attempting another paid generation.",
            }
        # Supersede the old trip and video only after receiver confirmation, or
        # on an explicitly disabled confirmation (the legacy dispatch behavior).
        nas.clear_session()
        tv_session.mark_ended("show_on_tv")
        if check["confirmed"] is None:
            return {"ok": True, "status": "cast_dispatched", "confirmed": None, "url": url}
        return {"ok": True, "status": "casting", "confirmed": True, "url": url}
