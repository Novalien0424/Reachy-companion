"""Cast a video to the living-room TV (D-018, R2/R4). Filename == Tool.name.

This is upstream's "Path A": yt-dlp resolves the query to a YouTube id, and the
id alone is handed to a Home Assistant script that launches the TV's own YouTube
app. No bytes and no URL of ours ever leave the robot, so this works identically
from a Raspberry Pi as it did from the operator's Mac -- as long as the robot is
on the home LAN, which is what `home_state()` decides.
"""

from __future__ import annotations
import asyncio
import logging
from typing import Any, Dict, List

from reachy_companion.hanova import nas, ytdlp, redact, settings, tv_session
from reachy_companion.home_net import AWAY, HOME, home_state, home_unknown, away_from_home
from reachy_companion.hanova.ha_client import ha_run_script, confirm_cast_started, youtube_cast_unconfirmed
from reachy_companion.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


def _nas_clips_in(query: str) -> List[Dict[str, Any]]:
    index = nas.load_index()
    return nas.clips_by_file(index, query) if index is not None else []


class PlayVideo(Tool):
    """Search YouTube and cast the result to the TV."""

    name = "play_video"
    description = "Cast a video to the living-room TV. 用於在電視上播放影片。"
    parameters_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "What to watch: a title, topic, or channel.",
            },
        },
        "required": ["query"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Resolve the query to a video id and ask Home Assistant to cast it."""
        available, reason = settings.tool_status(self.name)
        if not available:
            return settings.unavailable(reason)
        # Finding 12 + round 2 finding 3: three verdicts, three branches.
        # AWAY is proven absence and says so. UNKNOWN (401, HA down, a VPN, a
        # refused port) means we cannot tell -- so nothing is resolved and
        # nothing is cast, and the answer is its own status rather than a lie in
        # either direction.
        verdict = await home_state()
        if verdict == AWAY and not settings.is_away():
            return away_from_home()
        if verdict not in (HOME, AWAY):
            # Round 2, finding 3: UNKNOWN is not permission. Nothing is
            # resolved, downloaded, generated, staged or cast on this path.
            return home_unknown()

        query = str(kwargs.get("query", "")).strip()
        if not query:
            return {"ok": False, "error": "query is required"}

        logger.info("Tool call: play_video query=%s", redact.text(query))
        # Ours (2026-10-29, live): with a family clip just found by `nas query`, the
        # model passed its path here, and the search found nothing. A NAS file is
        # not a search phrase, so it is refused with the call that plays it. Words
        # are not checked -- which source they are for is the model's call, and the
        # `youtube` / `nas` split by source is what makes it (D-038). Off the loop:
        # reading and scanning the full index takes ~0.1 s on the robot.
        clips = await asyncio.to_thread(_nas_clips_in, query)
        if clips:
            logger.info("play_video: the query is %d NAS clip file(s); not searching", len(clips))
            refusal: Dict[str, Any] = {
                "ok": False,
                "error": "that is a file on the family's NAS, which a YouTube search cannot reach; play it with "
                "nas action=play and the clip's path",
            }
            if len(clips) == 1:
                refusal["path"] = clips[0].get("path")
            return refusal

        found = await asyncio.to_thread(ytdlp.search, query, None)
        if not found["ok"]:
            logger.info("play_video search failed: %s", redact.text(found["error"] or ""))
            return {
                "ok": False,
                "error": (
                    "no playable result for that query: try again yourself with different words, and tell the user "
                    "only if that also finds nothing"
                ),
            }

        fields: Dict[str, Any] = {"youtube_id": found["id"]}
        entity = settings.cast_entity()
        if entity:
            fields["entity_id"] = entity
        cast = await ha_run_script(settings.ha_script_youtube(), fields)
        if not cast["ok"]:
            logger.info("play_video cast failed: %s", redact.text(cast.get("error") or ""))
            return {"ok": False, "error": cast.get("tv_error") or "Home Assistant could not start the video on the TV"}
        # D-018 / finding 16: this supersedes whatever trip was on the TV, so the
        # nas_skip playlist must not silently continue afterwards.
        nas.clear_session()
        # 2026-08-24, operator report: HA accepts the script run even when the
        # TV is off, so "casting" here was a lie whenever nothing appeared.
        check = await confirm_cast_started(
            entity, timeout_s=settings.cast_confirm_timeout_s(), expected_youtube_id=str(found["id"])
        )
        # A matching video can be controlled even when the receiver stays
        # buffering. Record it for stop/pause and the named-turn conversation gate.
        if check["confirmed"] is True or check.get("matched"):
            tv_session.mark_started("youtube", title=str(found["title"]), recast=str(found["id"]))
        if check["confirmed"] is not True:
            return {**youtube_cast_unconfirmed(check), "title": found["title"], "video_id": found["id"]}
        return {"ok": True, "status": "casting", "title": found["title"], "video_id": found["id"]}
