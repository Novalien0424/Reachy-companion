"""Find a home video and cast it to the TV, in one call (D-018, R2/R4/R6). Filename == Tool.name.

The clip is copied off the NAS into the LAN-served media cache and its URL is
cast, because a Chromecast dereferences the URL itself. The rest of the clip's
trip becomes the session playlist, so `nas_skip` can move through it.

2026-10-30: this also plays a whole trip (it absorbed `nas_play_folder`). Live,
the mini model searched first in every session and twice stopped between the
search and the play, so the first call it reaches for has to finish the job.
"""

from __future__ import annotations
import logging
from typing import Any, Dict

from reachy_companion.hanova import nas, redact, settings, local_cast, tv_session
from reachy_companion.home_net import AWAY, HOME, home_state, home_unknown, away_from_home
from reachy_companion.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class PlayNasVideo(Tool):
    """Find and play a home video, or a whole trip, on the TV."""

    name = "play_nas_video"
    description = "Find a family home video and play it on the TV. 用於找出並播放家庭影片。"
    parameters_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {
            # 2026-08-31 tool diet: these reach the model through the `nas` family
            # schema, so they must name a call the model can still make.
            "path": {"type": "string", "description": "A clip's path, from an earlier result."},
            "top_folder": {"type": "string", "description": "A trip's top_folder, from an earlier result."},
            "year": {"type": "integer", "description": "Year."},
            "place": {"type": "string", "description": "Place or trip, in English."},
            "keyword": {"type": "string", "description": "Any English word to match."},
            "screen": {"type": "string", "description": "A screen's name, only when a result asked which one."},
        },
        "required": [],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Resolve one clip (or a trip's first), stage it on the LAN, and cast it."""
        available, reason = settings.tool_status(self.name)
        if not available:
            return settings.unavailable(reason)
        # Finding 12 + round 2 finding 3: three verdicts, three branches. On
        # UNKNOWN nothing is read, staged or cast -- "I cannot tell where I am"
        # is not permission, and it is not absence either.
        verdict = await home_state()
        if verdict == AWAY and not settings.is_away():
            return away_from_home()
        if verdict not in (HOME, AWAY):
            return home_unknown()

        index = nas.load_index()
        if index is None:
            # The prerequisite said the file exists; it is unreadable or malformed.
            return settings.unavailable("NAS_INDEX_FILE")

        path = str(kwargs.get("path") or "").strip()
        top_folder = str(kwargs.get("top_folder") or "").strip()
        filters = {key: kwargs.get(key) for key in ("year", "year_from", "year_to", "place", "keyword")}
        if not path and not top_folder and all(value in (None, "") for value in filters.values()):
            return {"ok": False, "error": "say what to play: a place, year or keyword, or a path or top_folder"}
        folder = nas.resolve_top_folder(index, top_folder) if top_folder and not path else None
        # Only the free-text words can be a translation miss: real folder names
        # and paths contain Chinese.
        words = [] if path or folder is not None else [filters["place"], filters["keyword"]]
        if path:
            matches = [video for video in index.get("videos", []) if video.get("path") == path]
        elif folder is not None:
            matches = nas.folder_playlist(index, folder)
        else:
            # A top_folder that names no folder is a search phrase. Live
            # 2026-10-31, mini sent top_folder="England" beside place="England",
            # and the folder lookup hid the place that would have found the trip.
            if top_folder and filters["place"] in (None, "") and filters["keyword"] in (None, ""):
                filters["keyword"] = top_folder
            matches = nas.filter_index(
                index,
                year=filters["year"],
                year_from=filters["year_from"],
                year_to=filters["year_to"],
                place=str(filters["place"]) if filters["place"] else None,
                keyword=str(filters["keyword"]) if filters["keyword"] else None,
            )
        if not matches:
            deps.youtube_needs_consent = True  # D-047: YouTube waits for the user's yes
            return nas.search_miss(index, words, for_playback=True)

        ready = [video for video in matches if video.get("cast_ready")]
        if not ready:
            return {"ok": False, "error": "not_ready"}
        trips = nas.trip_summary(ready)
        if len(trips) > 1:
            # Nothing is cast on a guess: which trip is the user's call.
            return {
                "ok": False,
                "error": "several trips match; ask which one, then play it by top_folder",
                "candidates": trips,
            }
        video = ready[0]

        logger.info("Tool call: play_nas_video %s", redact.ident(video.get("path")))
        if settings.is_away():
            local_cast.choose(str(kwargs.get("screen") or ""))
        result = await nas.stage_and_cast(video, deps.instance_path)
        if not result["ok"]:
            # Finding 16: a failed play leaves whatever was on the TV alone, and
            # therefore leaves the trip session alone too.
            return {key: result[key] for key in ("ok", "status", "error", "tv_state") if key in result}

        playlist = nas.folder_playlist(index, str(video.get("top_folder") or ""))
        position = next(
            (i for i, item in enumerate(playlist) if item.get("path") == video.get("path")),
            -1,
        )
        if position >= 0:
            nas.start_session(playlist, position)
        else:
            nas.clear_session()
        # A video is on the TV now: Reachy answers only when called (plan W3),
        # and camera / look_around say what it is; the URL plays it again.
        tv_session.mark_started("nas", title=result["title"], place=video.get("place"), recast=result.get("url"))

        return {
            "ok": True,
            "status": "casting",
            "title": result["title"],
            # The trip it belongs to, so the one Reachy names comes from here (live
            # 2026-10-29: a Taiwan clip was announced as the trip asked for).
            "top_folder": video.get("top_folder"),
            # Where the trip went, from the operator's index (2026-10-31): asked
            # 「我們在哪裡」 during a clip, mini reached for the camera 2 of 3 times
            # while the answer was nowhere in its context.
            "place": video.get("place"),
            "clips_left": nas.remaining(),
            # Away from home this is not the living-room TV, so name it (D-063).
            **({"screen": local_cast.device_name()} if settings.is_away() else {}),
        }
