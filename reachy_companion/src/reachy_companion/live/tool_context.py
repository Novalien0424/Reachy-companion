"""Short, Live-specific routing descriptions for the existing tool schemas.

The Realtime registry keeps its original model-facing descriptions. Here the
Live bridge has already filtered tools and actions according to local policy.
Only description annotations change. Names and validation constraints come from
the registry, including dynamic enums and numeric limits.
"""

from __future__ import annotations
import copy
from typing import Any


_DESCRIPTIONS = {
    "camera": (
        "One explicitly requested still where the head points, without moving. Describe visible objects, clothing or "
        "appearance. For a named direction use look_around; identity use face identify; TV content use nas/youtube results."
    ),
    "look_around": (
        "Turn toward a named direction, then take one explicitly requested still. With no direction use camera; "
        "movement alone use head turn; identity use face identify; TV content use nas/youtube results. "
        "Claim the turn only if direction_requested matches, and describe only the returned picture."
    ),
    "play_emotion": (
        "Short matching body reaction alongside normal speech for good news, jokes, surprise, sympathy or requested "
        "emotion. For a requested dance use dance."
    ),
    "dance": (
        "Requested dance: play (random if move omitted); reply normally before motion starts. Stop ends dance or "
        "emotion motion immediately without preamble. Use play_emotion for brief reactions, music stop for playback."
    ),
    "head": (
        "Turn briefly without capturing an image; face-following resumes automatically. Follow tracks the user's face "
        "until stop_following. For directional sight use look_around; forward sight use camera. Claim a turn only when "
        "direction_requested matches; never claim vision from head."
    ),
    "face": (
        "Faces, on the robot only. identify answers identity questions: recognized (name and facts), unknown, "
        "ambiguous, no_face, too_far or unavailable, with no picture. Speak returned names/facts exactly; never guess "
        "an identity. remember learns the one person in front under the name they gave, only when they ask to be "
        "remembered (記住我的臉): ask the name first if missing, ask them to face you and hold still two seconds, then "
        "call. saved means learned; on no_face, too_far or several people say what to change and try again."
    ),
    "memory": (
        "Across visits, quietly save one fact shared by the speaker (recognized person if known): ongoing plans first, "
        "then preferences, hobbies and people. Reply naturally. Forget on request or when outdated; save the corrected "
        "fact. Exclude temporary or sensitive facts (passwords, addresses, payment details, health diagnoses), or facts "
        "about the speaker reported by others. Use face for faces."
    ),
    "home_control": (
        "Switch an allowlisted Home Assistant device on/off by target. Turn-on may take 10s; brief lead-in. Off is quick. "
        "For TV playback use youtube/nas; speaker playback use music."
    ),
    "music": (
        "Play a song, artist, mood, or the sound of a YouTube/online video on the robot's own speaker with query; "
        "brief lead-in. Use it whenever the caller wants music or names your speaker (喇叭), even if they say YouTube; "
        "it needs no TV and no home network. Pause, resume and stop control both "
        "speaker and TV even after failed play; act without preamble. Pause keeps position, resume continues, stop ends "
        "playback (replaying starts over). TV video requests use youtube/nas. Do not use for quiet conversation."
    ),
    "set_conversation_mode": (
        "Stay awake and change mode: one_on_one for conversation and commands without a name, group for named requests, "
        "record for silent notes and named summaries. Confirm briefly. "
        "Use go_to_sleep to end the visit; no mode change for temporary quiet."
    ),
    "go_to_sleep": (
        "Only for a clear request to end the visit, go off or sleep; not temporary quiet or mode changes. Call with no "
        "other text before or alongside. On sleeping_soon use farewell_context for one goodbye, then stay quiet. "
        "The body rests after playback."
    ),
    "youtube": (
        "Search and play on the living-room TV, to be watched: explicit YouTube, internet or public video (MV, trailer, "
        "show, how-to). On the robot's own speaker, sound only, or with no TV around, use music play with the same query. "
        "For family/place/trip/year/event video or 影片庫/NAS use nas first; after a NAS miss use YouTube only with consent. "
        "Audio only and playback pause/stop use music."
    ),
    "nas": (
        "Home archive (影片庫/NAS). Search here first for family, place, trip, year or event videos. "
        "For an inquiry use list without playback. Only on request, play finds and plays on TV or skip advances. "
        "Search each trip afresh in English. On no match, ask for consent before searching YouTube. "
        "Public video uses youtube; audio and playback pause/stop use music."
    ),
    "draw_picture": (
        "Generate a new AI image from the request and show it on the living-room TV. For videos or existing media use "
        "youtube/nas."
    ),
    "drive": (
        "The user's configured Google Drive. list shows recent files. upload sends one photo from the robot's camera; "
        "trash moves one listed file to the trash. upload and trash first return needs_confirmation with a summary: "
        "relay it word for word and send confirm only after the caller's yes in a later turn."
    ),
    "email_send": (
        "Send an email on request. The first call returns needs_confirmation with response_text naming recipients, "
        "cc, subject and the whole body: say it exactly, then send confirm alone only after the caller's yes in a "
        "later turn; what was read is what is sent. Without a clear yes, do not confirm."
    ),
    "wifi": (
        "The robot's own Wi-Fi, only on request. scan takes a few photos and keeps the sharpest: a Wi-Fi QR code is "
        "read locally and returns needs_confirmation; otherwise photo_ready attaches the photo, so read the printed "
        "name and password exactly and call save, or say which part is unclear without guessing. save and join return "
        "needs_confirmation: relay the whole summary, spelling a password character by character, and send confirm "
        "only after the caller's yes in a later turn. Saving keeps the current connection; join switches now and "
        "falls back if it fails. Report each returned status as it is. Other pictures use camera."
    ),
    "summarize_conversation": (
        "In record mode, summarize this visit's running record for recap or meeting notes. Personal remembered facts "
        "use memory; current view uses camera."
    ),
    "pollen_robotics_reachy_mini_search_tool__search_web": (
        "Search the web for current facts (news, weather, prices, scores, events), even without an explicit search request. "
        "Answer from returned titles, snippets and URLs. Brief lead-in in conversation language, then call. "
        "Media playback uses music/youtube/nas; date/time uses get_time."
    ),
    "pollen_robotics_reachy_mini_time_tool__get_time": (
        "Get current weekday, date and time locally or in a named place, optionally comparing two timezones. "
        "Call directly without asking city or promising a check. Other current facts use search_web."
    ),
    "media_task": (
        "Check pending picture/video/music preparation. Cancel ONLY on explicit caller cancellation or replacement, "
        "never for conversation, friends talking, new questions or stopping speech. Device playback controls use music."
    ),
}

_PARAMETER_DESCRIPTIONS = {
    "look_around": {"direction": "Direction to look.", "question": "What to look for there."},
    "dance": {"action": "play or immediate stop of dance/emotion motion."},
    "head": {"action": "Turn once or control face-following.", "direction": "For turn."},
    "memory": {"fact": "For save: one short third-person fact."},
    "home_control": {"target": "Allowlisted device name."},
    "music": {"action": "play requires query; pause/resume/stop affect speaker and TV."},
    "set_conversation_mode": {"mode": "一對一聊天 / 多人聊天 / 紀錄模式, respectively."},
    "youtube": {"query": "Title, artist, topic or channel to search."},
    "nas": {
        "action": "play 放影片; list 列出; skip 下一段.",
        "path": "For play: exact clip path from earlier result.",
        "top_folder": "For play: exact trip folder from earlier result.",
        "place": "Place/trip in English.",
        "keyword": "Match English word.",
        "screen": "For play: screen name, only when a result asked which.",
    },
    "face": {"name": "For remember: the name they gave."},
    "drive": {
        "action": "list, upload (camera photo) or trash.",
        "confirm": "true only after the caller's yes in a later turn.",
    },
    "email_send": {"confirm": "true only after the caller's yes in a later turn; send it alone."},
    "wifi": {
        "action": "scan photographs the shown network; save stores it; join switches to a saved one; status reports.",
        "ssid": "Network name exactly as printed or listed.",
        "password": "For save: exactly as printed. Omit for an open network.",
        "confirm": "true only after the caller's yes in a later turn.",
    },
    "pollen_robotics_reachy_mini_time_tool__get_time": {
        "timezone": "IANA zone, e.g. Asia/Tokyo; empty means local.",
        "compare_timezone": "Optional second IANA zone.",
    },
}


def compact_tool(spec: dict[str, Any]) -> dict[str, Any]:
    """Return a smaller Live tool spec without altering schema constraints."""
    name = spec["name"]
    result = copy.deepcopy(spec)
    if name in _DESCRIPTIONS:
        result["description"] = _DESCRIPTIONS[name]
    properties = result.get("parameters", {}).get("properties", {})
    for parameter, description in _PARAMETER_DESCRIPTIONS.get(name, {}).items():
        if parameter in properties and "description" in properties[parameter]:
            properties[parameter]["description"] = description
    return result
