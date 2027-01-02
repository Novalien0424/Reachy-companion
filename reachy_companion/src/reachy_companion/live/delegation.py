"""Responses delegation for a single Live session and its local tools.

The Live continuation commands address the session's current backend response,
so a superseded delegation must never submit outputs into its successor.
"""

from __future__ import annotations
import os
import re
import copy
import json
import time
import uuid
import base64
import asyncio
import logging
import binascii
from typing import Any
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from dataclasses import field, dataclass
from collections.abc import Callable, Awaitable

from jsonschema import Draft202012Validator

from reachy_companion import wifi_profiles
from reachy_companion.hanova import settings
from reachy_companion.memory import rank_facts, shared_copy, list_memory_facts
from reachy_companion.people import facts_for_person
from reachy_companion.toolboxes import CORE_TOOL_NAMES
from reachy_companion.live.stills import shrink_jpeg
from reachy_companion.live.behavior import _address_pattern, backend_instructions
from reachy_companion.live.media_work import CONTROL_SPEC, MediaWork, media_request
from reachy_companion.tools.core_tools import Tool, ToolDependencies, get_tools
from reachy_companion.conversation_mode import ConversationMode
from reachy_companion.live.tool_context import compact_tool


logger = logging.getLogger(__name__)

# No useful Live meaning: Live ends a turn without a tool.
_BLOCKED = {"wait_for_user"}
_STILL_TOOLS = {"camera", "look_around"}
# Camera permission is based on caller speech, independently of the model's
# proposed function arguments. Each explicit request grants a single still.
_STILL_REQUEST = re.compile(
    r"拍(?:一張|張|照|個照)|照(?:一張|張)相|看(?:一|了)?下|看看|看著|看到什麼|看得到|看得見|"
    r"看我|看這|看那|看左|看右|看上|看下|我(?:穿|拿|手上)|(?:左|右|上|下)邊(?:有|是)什麼|"
    r"\b(?:take (?:a |one )?(?:photo|picture|snapshot)|look at|look (?:left|right|up|down)|"
    r"what (?:do|can) you see|what am i (?:holding|wearing))\b",
    re.IGNORECASE,
)
# A Wi-Fi scan photographs what the caller holds up, and the photo goes to the
# backend when no QR code is in it. The caller has to have asked about a network.
_WIFI_SCAN_REQUEST = re.compile(
    r"wi-?\s?fi|無線|網路|密碼|熱點|二維碼|條碼|qr|ssid|hotspot|network|password", re.IGNORECASE
)
_IMAGE_TOOLS = _STILL_TOOLS | {"wifi"}
# Offered by Live alone. Its yes is checked against the delegation that asked,
# which the Realtime fallback has no way to do.
_LIVE_ONLY = {"wifi"}
# After a scan or a reading that did not work out, "is this better?" is a fresh
# request to look again, with or without the word Wi-Fi in it.
_WIFI_RETRY_S = 90.0
# D-070. Enrolling a face writes to the robot's people file, so the caller has
# to have asked for it in words. The words are wide on purpose: a rail that
# misses 「以後要認得我」 is the skill broken again. The window covers the name
# being asked for and a second try after "hold still".
_FACE_ENROLL_REQUEST = re.compile(
    r"記住|记住|記得|记得|記一下|记一下|記下|记下|認識|认识|認得|认得|臉|脸|"
    r"\b(?:remember|memori[sz]e|enrol+|recogni[sz]e|face)\b",
    re.IGNORECASE,
)
_FACE_ENROLL_WINDOW_S = 90.0
# D-070. 「用你的喇叭播 YouTube 的…」 names YouTube and is still a request for the
# robot's own speaker. The backend reached for the TV tool on that word alone.
_SPEAKER_REQUEST = re.compile(
    r"喇叭|揚聲器|扬声器|你自己(?:播|放|唱)|自己的聲音|只(?:要|聽|听)(?:聲音|声音|音樂|音乐)|"
    r"不(?:要|用)(?:用|投|開|开)?(?:到)?電視|不(?:要|用)(?:用|投|开)?(?:到)?电视|"
    r"\b(?:your (?:own )?speaker|robot(?:'s)? speaker|audio only|sound only|just (?:the )?(?:audio|sound)|"
    r"not on (?:the )?tv|no tv|without (?:the )?tv)\b",
    re.IGNORECASE,
)
# D-072. A plain spoken sleep request that Live handed over and the backend
# answered without the tool is carried out here (robot, 2027-01-01: two requests
# in a row, the third worked). The whole sentence has to be the request:
# 「我要去睡覺了」 and 「妹妹，去睡覺」 are somebody else's bedtime.
_SLEEP_REQUEST = re.compile(
    r"(?:(?:請|请|好了?|那|你|先|可以|快|現在|现在|晚安|please)[\s，,、。！!]*){0,4}"
    r"(?:去睡覺|去睡觉|睡覺|睡觉|去睡|關機|关机|go to sleep|shut ?down|power off)"
    r"(?:吧|了|啦|囉|喔| now| please)*[\s，,、。.！!?？]*(?:晚安[\s，。.！!]*)?",
    re.IGNORECASE,
)
_SLEEP_GOODBYE = "對方請你去睡覺，你已經開始入睡。現在只說一句自然的道別，然後安靜。"
# Tools whose write runs only on `confirm: true` after a read-back (hanova.confirm).
# The yes has to come in a later delegation than the one that asked.
_CONFIRM_TOOLS = {"wifi", "email_send", "drive"}
_STILL_DENIAL = re.compile(r"不要|別拍|別看|不用拍|不用看|停止|\b(?:don't|do not|stop|never)\b", re.IGNORECASE)
_MAX_STILL_AGE_S = 15.0
_MAX_IMAGE_BASE64 = 2_000_000
# Room an event needs around its picture or its tool output: type, ids, JSON quoting.
_EVENT_ENVELOPE_BYTES = 1024
_RECALL_SPEC = {
    "type": "function",
    "name": "recall",
    "description": "On a memory question, look up earlier visits and saved facts. query: the topic words.",
    "parameters": {
        "type": "object",
        "properties": {"query": {"type": "string", "minLength": 2, "maxLength": 48}},
        "required": ["query"],
        "additionalProperties": False,
    },
    "strict": False,
}
_RECALL_INTENT = re.compile(
    r"記得|记得|記不記|記住|記憶|记忆|上次|之前|以前|提過|說過|说过|remember|recall|last time|previously", re.I
)


def _recall(deps: ToolDependencies, query: str) -> dict[str, Any]:
    # A person's own facts only while the robot recognizes them. Never read the face registry.
    person = deps.current_person
    texts = [fact.text for fact in facts_for_person(deps.instance_path, person)] if person else []
    # A person's saved fact also has a copy in the shared store (`Remember`).
    copies = {shared_copy(person, text) for text in texts} if person else set()
    texts += [fact.text for fact in list_memory_facts(deps.instance_path) if fact.text not in copies]
    matches = [text[:160] for text in rank_facts(query, texts, 4)]
    if not matches:
        return {"memories": [], "note": "沒有找到相關記憶。就說不記得，不要猜。"}
    return {"memories": matches}


def _clock_result(args: dict[str, Any]) -> dict[str, Any]:
    """Read both time zones at the same instant without a network round trip."""
    primary = args.get("timezone") or os.getenv("HANOVA_TZ") or "Asia/Taipei"
    other = args.get("compare_timezone")
    try:
        here = datetime.now(ZoneInfo(primary))
        result = {"timezone": primary, "time": here.isoformat(timespec="seconds"), "weekday": here.strftime("%A")}
        if other:
            there = here.astimezone(ZoneInfo(other))
            result.update(
                compare_timezone=other,
                compare_time=there.isoformat(timespec="seconds"),
                compare_weekday=there.strftime("%A"),
            )
        return result
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return {"error": "Unknown time zone. Use an IANA name such as Asia/Taipei."}


def _confirm_key(name: object, args: dict[str, Any]) -> str | None:
    """Name the read-back a call belongs to, or None when the call needs no yes."""
    if name not in _CONFIRM_TOOLS:
        return None
    action = args.get("action")
    if name == "wifi":
        return None if action == "status" else "wifi"
    if name == "drive":
        return f"drive:{action}" if action in ("upload", "trash") else None
    return str(name)


def _refused(reason: str, message: str, **more: Any) -> tuple[dict[str, Any], None]:
    """Refuse a tool call before it runs, and name the gate in the journal.

    On 2027-01-02 three calls read `result=error` after 0 to 1 ms and nothing
    said which gate it was. The message goes to the backend; the log gets the
    gate's name only.
    """
    logger.info("Live tool refused reason=%s", reason)
    return {**more, "error": message}, None


def _outcome(authorized: bool, result: dict[str, Any]) -> str:
    """Distinguish admission, local results and pending work without logging content."""
    if not authorized:
        return "blocked"
    if "error" in result or result.get("ok") is False:
        return "error"
    if result.get("status") in ("sleeping_soon", "in_progress", "queued", "already_submitted"):
        return str(result["status"])
    return "ok" if result.get("ok") is True else "returned"


@dataclass
class _Response:
    delegation_id: str
    response_id: str
    mode: ConversationMode
    sharing: bool
    authorized: bool
    missing_address: bool = False
    request: str | None = None
    youtube_needs_consent: bool = False
    calls: list[dict[str, Any]] = field(default_factory=list)
    started_actions: set[tuple[str, str]] = field(default_factory=set)
    reporting: tuple[str, str] | None = None
    answered: set[str] = field(default_factory=set)
    created: bool = False
    complete: bool = False
    continuing: bool = False
    continued: bool = False


class LiveDelegation:
    """Bridge managed Responses events and the configured local registry."""

    def __init__(
        self,
        deps: ToolDependencies,
        send: Callable[[dict[str, Any]], Awaitable[None]],
        allowed: Callable[[], bool],
        mode: Callable[[], ConversationMode],
        sharing: Callable[[], bool],
        *,
        claim: Callable[[], bool] | None = None,
        request: Callable[[], str] | None = None,
        permit_reply: Callable[[], None] | None = None,
        event_limit: Callable[[], int] | None = None,
    ) -> None:
        """Bind dependencies and turn-policy callbacks for one session."""
        self._deps = deps
        self._send = send
        self._allowed = allowed
        self._mode = mode
        self._sharing = sharing
        self._claim = claim
        self._request = request
        self._permit_reply = permit_reply
        self._event_limit = event_limit
        self.media = MediaWork(self._announce, self._can_report)
        self._session_id: str | None = None
        self._active: _Response | None = None
        self._delegations: set[str] = set()
        self._responses: set[str] = set()
        self._calls: set[str] = set()
        self._commands: dict[str, str] = {}
        self.farewell_requested = False
        self.recovered_skip = False
        self._event_ids: set[str] = set()
        self._uncertain_actions: set[tuple[str, str]] = set()
        self._doubt_told: dict[tuple[str, str], str] = {}
        self._tasks: dict[asyncio.Task[None], _Response] = {}
        self._execution_lock = asyncio.Lock()
        self._closed = False
        self._invalid_config = False
        self._advertised: set[str] = set()
        self._transcript = ""
        self._transcript_end_ms: int | float | None = None
        self._transcript_at = 0.0
        self._still_used_at = 0.0
        self._armed: dict[str, str] = {}
        self._wifi_retry_until = 0.0
        self._face_enroll_until = 0.0

    def _available_spec(self, tool: Tool) -> dict[str, Any] | None:
        if (tool.name not in CORE_TOOL_NAMES and tool.name not in _LIVE_ONLY) or tool.name in _BLOCKED:
            # Arbitrary extra MCP tools can perform writes without Reachy's
            # confirmation controls. The known read-only search/time names
            # are already included in CORE_TOOL_NAMES.
            return None
        if self._mode() is ConversationMode.RECORD and tool.name not in {
            "set_conversation_mode",
            "go_to_sleep",
            "summarize_conversation",
        }:
            return None
        if tool.name == "summarize_conversation" and self._mode() is not ConversationMode.RECORD:
            return None
        if tool.name in _STILL_TOOLS and not self._deps.camera_enabled:
            return None
        if tool.name == "face" and (not self._deps.camera_enabled or self._deps.face_recognizer is None):
            return None
        if tool.name == "wifi" and not wifi_profiles.available():
            return None
        if tool.name == "set_conversation_mode" and self._deps.set_conversation_mode is None:
            return None
        if tool.name == "go_to_sleep" and self._deps.go_to_sleep is None:
            return None
        spec = copy.deepcopy(tool.spec())
        schema = spec["parameters"]
        properties = schema.get("properties", {})
        if tool.name in _STILL_TOOLS and not self._sharing():
            spec["description"] += " Use only for one still explicitly requested by the caller."
        if tool.name == "home_control" and (not settings.ha_url() or not settings.ha_token()):
            return None
        # Empty target enums cannot form a valid Responses tool schema.
        if any(prop.get("enum") == [] for prop in properties.values()):
            return None
        if tool.name in settings.TOOL_PREREQS and not settings.tool_available(tool.name):
            return None
        if tool.name == "drive":
            prerequisites = {"list": "drive_list", "upload": "drive_upload", "trash": "drive_trash"}
            actions = properties["action"]["enum"]
            properties["action"]["enum"] = [a for a in actions if settings.tool_available(prerequisites.get(a, a))]
            if not properties["action"]["enum"]:
                return None
        if tool.name == "email_send" and not settings.tool_available("email_send"):
            return None
        if tool.name == "youtube" and not settings.tool_available("play_video"):
            return None
        if tool.name == "draw_picture" and not settings.tool_available("show_on_tv"):
            return None
        if tool.name == "nas":
            prerequisites = {"list": "nas_video_query", "play": "play_nas_video", "skip": "nas_skip"}
            actions = properties["action"]["enum"]
            properties["action"]["enum"] = [a for a in actions if settings.tool_available(prerequisites[a])]
            if not properties["action"]["enum"]:
                return None
        if tool.name == "music" and not settings.tool_available("play_music"):
            properties["action"]["enum"].remove("play")
        schema["additionalProperties"] = False
        return {**spec, "strict": False}

    def config(self) -> dict[str, Any]:
        """Build a Responses configuration without hosted tools or extra audio."""
        specs = [spec for tool in get_tools().values() if (spec := self._available_spec(tool)) is not None]
        if any(s["name"] in {"nas", "music", "draw_picture", "youtube"} for s in specs):
            specs.append(copy.deepcopy(CONTROL_SPEC))
        if any(spec["name"] == "memory" for spec in specs):
            specs.append(copy.deepcopy(_RECALL_SPEC))
        self._advertised = {spec["name"] for spec in specs}
        return {
            "type": "responses",
            "responses": {
                "model": "gpt-6-luna",
                "instructions": backend_instructions(),
                "tools": [compact_tool(spec) for spec in specs],
                "tool_choice": "auto",
                "parallel_tool_calls": False,
                "max_output_tokens": 1024,
                "reasoning": {"effort": "low"},
                "include_input_audio": False,
            },
        }

    @property
    def busy(self) -> bool:
        """Whether accepted backend work or local execution is outstanding."""
        return (
            self.media.busy
            or (self._active is not None and self._active.authorized)
            or any(response.authorized and not task.done() for task, response in self._tasks.items())
        )

    async def recover_skip(self) -> None:
        """Use the same session media slot and registry for a missed named NAS skip."""
        if self.media.busy or self.recovered_skip or not self._can_report() or "nas" not in self._advertised:
            return
        tool = get_tools().get("nas")
        if tool is None or not settings.tool_available("nas_skip"):
            return
        self.recovered_skip = True

        async def execute() -> dict[str, Any]:
            if not self._can_report() or self._mode() is ConversationMode.RECORD:
                return {"error": "NAS playback is unavailable."}
            return await tool(self._deps, action="skip")

        # Announce via the session completion channel. No new backend call ID exists.
        await self.media.run(uuid.uuid4().hex, "nas", execute, lambda: False)

    def _can_report(self) -> bool:
        return not self._closed and not self._invalid_config and not self._deps.sleep_requested and self._allowed()

    async def _announce(self, event: dict[str, Any]) -> None:
        if self._permit_reply is not None:
            self._permit_reply()
        await self._send(event)

    def cancel(self, *, include_media: bool = True) -> None:
        """Invalidate this delegation after a trusted correction or explicit stop."""
        if include_media:
            self.media.cancel()
        if self._active is not None:
            self._uncertain_actions.update(self._active.started_actions)
        self._active = None
        self._transcript = ""
        self._still_used_at = time.monotonic()
        try:
            current = asyncio.current_task()
        except RuntimeError:
            current = None
        for task in self._tasks:
            if task is not current:
                task.cancel()

    async def shutdown(self) -> None:
        """Stop accepting new work and await cancellation of local execution."""
        self._closed = True
        self.cancel(include_media=False)
        await self.media.shutdown()
        tasks = [task for task in self._tasks if task is not asyncio.current_task()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _retire_rejection(self, active: _Response) -> None:
        """Discard an unauthorized response without cancelling accepted work."""
        self._active = None
        current = asyncio.current_task()
        for task, response in self._tasks.items():
            if response.delegation_id == active.delegation_id and task is not current:
                task.cancel()

    def _end_response(self, active: _Response) -> None:
        if active.authorized:
            self.cancel(include_media=False)
        else:
            self._retire_rejection(active)

    def _observe_transcript(self, event: dict[str, Any]) -> None:
        delta = event.get("delta")
        if not isinstance(delta, str) or not delta:
            return
        start = event.get("start_ms")
        end = event.get("end_ms")
        now = time.monotonic()
        if now - self._transcript_at > 2 or (
            isinstance(start, (int, float))
            and self._transcript_end_ms is not None
            and start - self._transcript_end_ms > 1200
        ):
            self._transcript = ""
        self._transcript = (self._transcript + delta)[-512:]
        self._transcript_at = now
        if _FACE_ENROLL_REQUEST.search(self._transcript):
            self._face_enroll_until = now + _FACE_ENROLL_WINDOW_S
        if isinstance(end, (int, float)):
            self._transcript_end_ms = end

    async def handle(self, event: dict[str, Any]) -> None:
        """Consume one wire event without waiting on tool or transport I/O."""
        if self._closed:
            return
        event_id = event.get("event_id")
        if isinstance(event_id, str):
            if event_id in self._event_ids:
                return
            self._event_ids.add(event_id)
        kind = event.get("type")
        if kind == "session.started":
            session = event.get("session", {})
            if isinstance(session, dict) and isinstance(session.get("id"), str):
                if self._session_id is not None and self._session_id != session["id"]:
                    self.cancel()
                    self._closed = True
                self._session_id = session["id"]
            return
        if self._session_id and event.get("session_id", self._session_id) != self._session_id:
            return
        if kind == "session.closed":
            self._closed = True
            self.cancel()
            return
        if kind == "session.input_transcript.delta":
            self._observe_transcript(event)
            return
        if kind == "error":
            error = event.get("error", {})
            if isinstance(error, dict):
                client_event_id = error.get("client_event_id")
                command_delegation = self._commands.get(client_event_id) if isinstance(client_event_id, str) else None
                scoped_delegation = command_delegation or event.get("delegation_id")
                if isinstance(scoped_delegation, str):
                    if self._active is not None and scoped_delegation == self._active.delegation_id:
                        self._end_response(self._active)
                        logger.warning("Live Responses continuation command rejected")
                elif error.get("code") == "responses_validation_failed":
                    self._invalid_config = True
                    self.cancel()
                    logger.warning("Live Responses configuration rejected")
            return
        if self._invalid_config:
            return
        if kind == "session.delegation.created":
            delegation = event.get("delegation", {})
            if not isinstance(delegation, dict) or delegation.get("target") != "responses":
                return
            delegation_id = delegation.get("id")
            response_id = delegation.get("response_id")
            if not isinstance(delegation_id, str) or delegation_id in self._delegations:
                return
            if not isinstance(response_id, str) or response_id in self._responses:
                return
            self._delegations.add(delegation_id)
            self._responses.add(response_id)
            available = self._allowed()
            authorized = available and (self._claim is None or self._claim())
            request = self._request() if self._request else None
            missing_address = (
                available and not authorized and not request and self._mode() is not ConversationMode.ONE_ON_ONE
            )
            logger.info(
                "Live delegation mode=%s admission=%s",
                self._mode().value,
                "accepted" if authorized else "no_fresh_name" if missing_address else "blocked",
            )
            if self._active is not None:
                if self._active.authorized:
                    # Only an accepted request can replace this response.
                    # A rejection uses the same continuation channel, so sending
                    # its outputs here would interfere with the accepted work.
                    if not authorized:
                        return
                    self._uncertain_actions.update(self._active.started_actions)
                else:
                    self._retire_rejection(self._active)
            # A Solo request can have a spoken lead-in or early goodbye before
            # the tool result, even when playback suppresses ordinary chat.
            if authorized and self._mode() is ConversationMode.ONE_ON_ONE and self._permit_reply is not None:
                self._permit_reply()
            # Let an already submitted operation finish. _current prevents stale replies.
            self._active = _Response(
                delegation_id,
                response_id,
                self._mode(),
                self._sharing(),
                authorized,
                missing_address=missing_address,
                request=request,
                youtube_needs_consent=self._deps.youtube_needs_consent,
            )
            return
        active = self._active
        if kind != "response.event" or active is None or event.get("delegation_id") != active.delegation_id:
            return
        nested = event.get("event", {})
        if not isinstance(nested, dict):
            return
        nested_kind = nested.get("type")
        response = nested.get("response", {})
        response_id = response.get("id") if isinstance(response, dict) else None
        if nested_kind == "response.created":
            if response_id == active.response_id:
                active.created = True
            elif active.continuing and isinstance(response_id, str) and response_id not in self._responses:
                self._responses.add(response_id)
                self._active = _Response(
                    active.delegation_id,
                    response_id,
                    active.mode,
                    active.sharing,
                    active.authorized,
                    missing_address=active.missing_address,
                    request=active.request,
                    youtube_needs_consent=active.youtube_needs_consent,
                    started_actions=active.started_actions,
                    created=True,
                    continued=True,
                )
            return
        if not active.created or (response_id is not None and response_id != active.response_id):
            return
        if nested.get("response_id", active.response_id) != active.response_id:
            return
        if nested_kind == "response.output_item.done" and not active.complete:
            item = nested.get("item", {})
            if isinstance(item, dict) and item.get("type") == "function_call":
                call_id = item.get("call_id")
                if isinstance(call_id, str) and call_id not in self._calls:
                    self._calls.add(call_id)
                    active.calls.append(item)
        elif nested_kind == "response.completed" and not active.complete:
            active.complete = True
            if not active.calls:
                self._active = None
                if not active.continued:
                    logger.info("Live backend answered without a tool")
                    self._recover_sleep(active)
                return
            task = asyncio.create_task(self._run_batch(active), name="live-tool-batch")
            self._tasks[task] = active
            task.add_done_callback(self._tasks.pop)
        elif nested_kind in {"response.failed", "response.incomplete", "response.cancelled", "error"}:
            self._end_response(active)
            logger.warning("Live backend response ended without completion")
            if not active.continued:
                self._recover_sleep(active)

    def _recover_sleep(self, active: _Response) -> None:
        """Carry out a plain sleep request that the backend left without its tool."""
        # The words as they stand now: at hand-over the caption was often one syllable.
        words = (self._request() if self._request else "") or self._heard(active)
        words = _address_pattern().sub("", words, count=1).strip()
        if (
            self._closed
            or self._invalid_config
            or not active.authorized
            or active.mode is not self._mode()
            or self._deps.sleep_requested
            or not self._allowed()
            or "go_to_sleep" not in self._advertised
            or not _SLEEP_REQUEST.fullmatch(words)
        ):
            return
        tool = get_tools().get("go_to_sleep")
        if tool is None:
            return

        async def sleep() -> None:
            logger.info("Live sleep request carried out locally: the backend left it without the tool")
            self.media.cancel()
            try:
                result = await tool(self._deps)
            except Exception:
                logger.warning("Live local sleep failed")
                return
            if not isinstance(result, dict) or result.get("status") != "sleeping_soon":
                return
            self.farewell_requested = True
            if self._permit_reply is not None:
                self._permit_reply()
            try:
                await self._send(
                    {
                        "type": "session.instructions.append",
                        "event_id": "sleep_" + uuid.uuid4().hex,
                        "delegation_id": None,
                        "content": _SLEEP_GOODBYE,
                    }
                )
            except Exception:
                logger.warning("Live sleep goodbye could not be requested")

        task = asyncio.create_task(sleep(), name="live-sleep-recovery")
        self._tasks[task] = active
        task.add_done_callback(self._tasks.pop)

    def _current(self, active: _Response) -> bool:
        return not self._closed and not self._invalid_config and self._active is active

    def _can_execute(self, active: _Response) -> bool:
        return (
            self._current(active)
            and active.authorized
            and self._allowed()
            and active.mode is self._mode()
            and active.sharing == self._sharing()
            and not self._deps.sleep_requested
        )

    def _heard(self, active: _Response) -> str:
        """Return the caller's words behind this request, or "" when none are fresh."""
        if active.request:
            return active.request
        return self._transcript if time.monotonic() - self._transcript_at <= _MAX_STILL_AGE_S else ""

    def _take_still_permission(self, active: _Response, *patterns: re.Pattern[str], follow_up: bool = False) -> bool:
        # The handler hands over "" when Live acted before the caption arrived
        # (Solo), so an empty request means "not known", like None (D-070).
        request = active.request or self._transcript
        if (
            self._transcript_at <= self._still_used_at
            or time.monotonic() - self._transcript_at > _MAX_STILL_AGE_S
            or not (follow_up or any(pattern.search(request) for pattern in patterns))
            or _STILL_DENIAL.search(self._transcript)
        ):
            return False
        self._still_used_at = time.monotonic()
        self._transcript = ""
        return True

    async def _invoke(self, active: _Response, item: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
        name = item.get("name")
        if active.missing_address:
            return _refused("no_name", "未執行。這次請求沒有聽到名字，請保持安靜，不要自動重試。")
        if not self._can_execute(active):
            return _refused("turn_over", "Action is no longer permitted in the current turn.")
        if not isinstance(name, str) or name not in self._advertised:
            return _refused("not_offered", "Tool is unavailable in this Live session.")
        if name == "media_task":
            try:
                control = json.loads(item.get("arguments", ""))
            except (TypeError, ValueError):
                control = None
            if control == {"action": "cancel"}:
                self.media.cancel()
            elif control != {"action": "status"}:
                return _refused("arguments", "Invalid media task command.")
            return self.media.status(), None
        if name == "recall":
            try:
                lookup = json.loads(item.get("arguments", ""))
            except (TypeError, ValueError):
                lookup = None
            if not Draft202012Validator(_RECALL_SPEC["parameters"]).is_valid(lookup):
                return _refused("arguments", "Tool arguments do not match the permitted schema.")
            query = lookup["query"].strip().casefold()
            # No check of the caller's words (D-072): Live hears the question, often
            # before its caption exists, and 「我的狗叫什麼？」 has no memory word in it.
            if (
                active.mode is ConversationMode.RECORD
                or len(query) < 2
                or not any(ch.isalnum() for ch in query)
                or _RECALL_INTENT.fullmatch(query)
                or any(key == "recall" for key, _ in active.started_actions)
            ):
                return _refused("recall_topic", "Ask about a specific previous topic first.")
            active.started_actions.add(("recall", query))
            return await asyncio.to_thread(_recall, self._deps, query), None
        tool = get_tools().get(name)
        spec = self._available_spec(tool) if tool is not None else None
        if tool is None or spec is None:
            return _refused("not_offered", "Tool is no longer available.")
        try:
            args = json.loads(item.get("arguments", ""))
        except (TypeError, ValueError):
            return _refused("arguments", "Tool arguments must be a JSON object.")
        if not isinstance(args, dict) or not Draft202012Validator(spec["parameters"]).is_valid(args):
            return _refused("arguments", "Tool arguments do not match the permitted schema.")
        if name == "nas" and args.get("action") in ("list", "play", "skip"):
            logger.info("Live NAS action=%s", args["action"])
        if name == "nas" and args.get("action") == "skip" and self.recovered_skip:
            return {"status": "already_submitted", "instruction": "Do not retry this skip."}, None
        # D-070. While the camera is streaming to Live the view already leaves
        # the robot, so a still adds nothing to what the caller agreed to. The
        # words are asked for only when sharing is off.
        if name in _STILL_TOOLS and not (self._sharing() or self._take_still_permission(active, _STILL_REQUEST)):
            return _refused("no_picture_request", "A fresh explicit caller request is required for a still picture.")
        if name == "youtube" and _SPEAKER_REQUEST.search(self._heard(active)):
            logger.info("Live youtube: the caller named the robot's speaker; sent to music")
            return _refused(
                "speaker_not_tv", "未執行。對方要的是你自己的喇叭，不是電視：改用 music，action=play，query 照原樣帶。", ok=False
            )
        if name == "face" and args.get("action") == "remember":
            if _FACE_ENROLL_REQUEST.search(active.request or ""):
                self._face_enroll_until = time.monotonic() + _FACE_ENROLL_WINDOW_S
            if time.monotonic() >= self._face_enroll_until:
                return _refused(
                    "no_face_request", "未執行。要對方親口說要你記住他（例如「記住我的臉」）才能登錄，請他再說一次。"
                )
        confirm_key = _confirm_key(name, args)
        if confirm_key is not None and args.get("confirm"):
            # The read-back and the yes are two caller turns. An approval that
            # arrives in the delegation that asked for it is the model's own.
            if self._armed.get(confirm_key) in (None, active.delegation_id):
                return _refused("not_confirmed", "未執行。先把確認內容念給對方聽，等對方在下一句親口答應後才能確認。")
        elif (
            name == "wifi"
            and args.get("action") == "scan"
            and not self._take_still_permission(
                active, _WIFI_SCAN_REQUEST, _STILL_REQUEST, follow_up=time.monotonic() < self._wifi_retry_until
            )
        ):
            return _refused("no_wifi_request", "A fresh explicit caller request about a Wi-Fi network is required to scan one.")
        if name == "pollen_robotics_reachy_mini_time_tool__get_time":
            return _clock_result(args), None
        fingerprint = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
        # Wi-Fi calls repeat by design (scan again, yes again) and each write is
        # single-use behind its own gate, so an interrupted one must not block the next.
        tracked = name != "wifi"
        active.reporting = None
        if tracked and fingerprint in self._uncertain_actions:
            told_in = self._doubt_told.setdefault(fingerprint, active.delegation_id)
            if told_in != active.delegation_id:
                # An earlier request was told of the doubt, and the caller has
                # asked again since. The backend retrying by itself inside that
                # request does not count.
                self._uncertain_actions.discard(fingerprint)
                del self._doubt_told[fingerprint]
        if tracked and fingerprint in self._uncertain_actions:
            return _refused("in_doubt", "Prior execution may have happened; verify its outcome before retrying.")
        # A repeated request cannot dispatch twice in a continuation.
        # A new request gets a fresh delegation.
        launch = media_request(name, args.get("action"))
        if not launch and tracked:
            active.started_actions.add(fingerprint)
            active.reporting = fingerprint
        # A NAS miss requires a new caller turn, not another backend response.
        # Keep the existing YouTube facade's consent check and refusal even if
        # delayed transcript activity changes the shared flag mid-delegation.
        if name == "youtube" and active.youtube_needs_consent:
            self._deps.youtube_needs_consent = True
            launch = False

        async def execute() -> dict[str, Any]:
            if not self._can_execute(active):
                return {"error": "Action permission changed before launch."}
            return await tool(self._deps, **args)

        try:
            if launch:
                result = await self.media.run(active.delegation_id, name, execute, lambda: self._current(active))
            else:
                if name == "go_to_sleep" or (name == "music" and args.get("action") == "stop"):
                    self.media.cancel()
                result = await execute()
        except asyncio.CancelledError:
            if tracked:
                self._uncertain_actions.add(fingerprint)
            raise
        except Exception:
            if tracked:
                self._uncertain_actions.add(fingerprint)
            logger.warning("Live tool execution failed")
            return {"error": "Tool execution failed; verify the action's outcome before retrying."}, None
        if name == "nas" and self._deps.youtube_needs_consent:
            active.youtube_needs_consent = True
        if not isinstance(result, dict):
            return {"error": "Tool returned an invalid result."}, None
        result = dict(result)
        result.pop("url", None)  # Keep robot-local image and media URLs on the robot.
        image = result.pop("b64_im", None)
        if image is not None:
            if name not in _IMAGE_TOOLS or not self._can_execute(active):
                return {"error": "Image is no longer authorized."}, None
            if not isinstance(image, str) or len(image) > _MAX_IMAGE_BASE64:
                return {"error": "Still picture exceeds the supported size."}, None
            try:
                jpeg = base64.b64decode(image, validate=True)
            except (ValueError, binascii.Error):
                return {"error": "Still picture is invalid."}, None
            if not jpeg.startswith(b"\xff\xd8") or not jpeg.endswith(b"\xff\xd9"):
                return {"error": "Still picture is not a JPEG."}, None
            result["image_attached"] = True
        if name == "face" and result.get("status") == "saved":
            # One request enrols one person.
            self._face_enroll_until = 0.0
        if confirm_key is not None:
            # The tool drops an unanswered read-back on every new request, so
            # this follows it: only the latest one can be answered.
            if result.get("status") == "needs_confirmation":
                self._armed[confirm_key] = active.delegation_id
            else:
                self._armed.pop(confirm_key, None)
            if name == "wifi" and args.get("confirm") is not True:
                self._wifi_retry_until = time.monotonic() + _WIFI_RETRY_S
        return result, image

    async def _command(self, active: _Response, event: dict[str, Any]) -> None:
        event_id = "live_" + uuid.uuid4().hex
        self._commands[event_id] = active.delegation_id
        await self._send({**event, "event_id": event_id})

    def _room(self) -> int:
        """Bytes one event may carry besides its envelope. 0 when the channel names no limit."""
        limit = self._event_limit() if self._event_limit is not None else 0
        return max(limit - _EVENT_ENVELOPE_BYTES, 1) if limit > 0 else 0

    async def _fit_image(self, image: str) -> str | None:
        """Return the still as it can travel on the data channel, or None when it cannot."""
        room = self._room()
        if not room or len(image) <= room:
            return image
        # Base64 carries three bytes in four characters.
        small = await asyncio.to_thread(shrink_jpeg, base64.b64decode(image), room * 3 // 4 - 3)
        return base64.b64encode(small).decode("ascii") if small else None

    async def _report_undelivered(self, active: _Response) -> bool:
        """Tell the backend that a result did not arrive, so the request is not left waiting."""
        try:
            for call in active.calls:
                call_id = call.get("call_id")
                if not isinstance(call_id, str) or call_id in active.answered:
                    continue
                await self._command(
                    active,
                    {
                        "type": "response.item.create",
                        "item": {
                            "type": "function_call_output",
                            "call_id": call_id,
                            "output": json.dumps(
                                {"error": "The result could not be delivered. Say so briefly; do not guess it."}
                            ),
                        },
                    },
                )
                active.answered.add(call_id)
            active.continuing = True
            if active.authorized and self._permit_reply is not None:
                self._permit_reply()
            await self._command(active, {"type": "response.create"})
        except Exception:
            return False
        logger.info("Live tool continuation sent after an undelivered result")
        return True

    async def _run_batch(self, active: _Response) -> None:
        try:
            async with self._execution_lock:
                for call in active.calls:
                    if not self._current(active):
                        return
                    started = time.monotonic()
                    result, image = await self._invoke(active, call)
                    name = call.get("name")
                    logger.info(
                        "Live tool name=%s result=%s elapsed_ms=%d",
                        name if isinstance(name, str) and name in self._advertised else "unavailable",
                        _outcome(active.authorized, result),
                        (time.monotonic() - started) * 1000,
                    )
                    if not self._current(active):
                        return
                    # Sleep intentionally closes microphone/turn permission
                    # before the backend can produce the farewell.
                    sleeping = call.get("name") == "go_to_sleep" and result.get("status") == "sleeping_soon"
                    if sleeping:
                        self.farewell_requested = True
                    mode_switched = (
                        call.get("name") == "set_conversation_mode"
                        and result.get("ok") is True
                        and result.get("mode") == self._mode().value
                    )
                    if active.authorized and not sleeping and not mode_switched and not self._can_execute(active):
                        result, image = (
                            {"error": "Action permission changed; previous outcome may be uncertain."},
                            None,
                        )
                    if image is not None:
                        image = await self._fit_image(image)
                        if not self._current(active):
                            return
                        if image is None:
                            result = {"error": "The picture was taken but is too large to send. Say so briefly."}
                    if image is not None:
                        await self._command(
                            active,
                            {
                                "type": "response.item.create",
                                "item": {
                                    "type": "message",
                                    "role": "user",
                                    "content": [
                                        {
                                            "type": "input_image",
                                            "image_url": f"data:image/jpeg;base64,{image}",
                                            # Printed credentials are small text.
                                            "detail": "high" if name == "wifi" else "auto",
                                        }
                                    ],
                                },
                            },
                        )
                    if not self._current(active):
                        return
                    output = json.dumps(result, ensure_ascii=False)
                    room = self._room()
                    if room and len(output.encode()) > room:
                        logger.warning("Live tool output of %d bytes exceeds the data channel", len(output.encode()))
                        output = json.dumps({"error": "The result is too long to deliver. Ask for less at a time."})
                    await self._command(
                        active,
                        {
                            "type": "response.item.create",
                            "item": {
                                "type": "function_call_output",
                                "call_id": call["call_id"],
                                "output": output,
                            },
                        },
                    )
                    active.answered.add(call["call_id"])
                    if active.reporting is not None:
                        # The backend now knows how this call went. Only a call
                        # it never heard back from can be in doubt later.
                        active.started_actions.discard(active.reporting)
                        active.reporting = None
                if self._current(active):
                    active.continuing = True
                    if active.authorized and self._permit_reply is not None:
                        self._permit_reply()
                    await self._command(active, {"type": "response.create"})
                    logger.info("Live tool continuation sent")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # A transport refusal says why in words of ours. Anything else gives its type only.
            reason = str(exc) if type(exc) is RuntimeError else type(exc).__name__
            logger.warning("Live tool result could not be delivered; outcome may be uncertain (%s)", reason)
            if self._current(active) and not await self._report_undelivered(active):
                self._end_response(active)
