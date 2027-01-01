"""One session-owned media operation, independent of the current Live response."""

from __future__ import annotations
import uuid
import asyncio
import logging
from typing import Any, Callable, Awaitable, Coroutine


logger = logging.getLogger(__name__)
INLINE_SECONDS = 2.0
_CONTROL = "media_task"
CONTROL_SPEC = {
    "type": "function",
    "name": _CONTROL,
    "description": (
        "Check progress of a requested picture, video or music preparation. Cancel ONLY if the caller explicitly "
        "cancels or replaces pending work. Conversation, friends talking, a new question and stopping speech do "
        "not cancel it. For playback controls on the actual device use music."
    ),
    "parameters": {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": ["status", "cancel"]}},
        "required": ["action"],
        "additionalProperties": False,
    },
    "strict": True,
}


def media_request(name: str, action: object) -> bool:
    """Select slow media launches, never read-only listing or transport controls."""
    return (
        name in {"youtube", "draw_picture"}
        or (name == "nas" and action in ("play", "skip"))
        or (name == "music" and action == "play")
    )


def _outcome(name: str, result: dict[str, Any]) -> str:
    """Use fixed facts for spoken updates. Paths, titles and tool text are untrusted."""
    if name == "draw_picture":
        if result.get("confirmed") is True:
            return "圖片已經畫好，電視已確認收到這張圖。"
        if result.get("url") or result.get("status") in {"cast_failed", "tv_not_responding", "cast_dispatched"}:
            return "圖片畫好了，但還沒確認電視有顯示。"
        return "這次沒能完成畫圖。"
    if name == "music":
        return "音樂已開始播放。" if result.get("ok") else "這次沒能確認音樂開始播放。"
    if result.get("status") == "playback_unconfirmed":
        return (
            "YouTube 已載入指定影片，但還沒確認開始播放。"
            if result.get("matched")
            else "已送出投放，還沒確認電視有播放。"
        )
    speaker = "要不要改用我自己的喇叭播聲音？" if name == "youtube" else ""
    if result.get("status") == "tv_not_responding":
        return "電視沒有回報指定影片正在播放。" + speaker
    if result.get("ask_user"):
        return "家庭影片庫沒有符合的影片，要改找 YouTube 嗎？"
    if result.get("ok") and result.get("status") == "casting":
        return "電視已回報指定影片開始播放。"
    return "這次沒能確認影片開始播放。" + speaker


class MediaWork:
    """Keep the submitted job alive through further speech and new delegations."""

    def __init__(self, send: Callable[[dict[str, Any]], Awaitable[None]], can_report: Callable[[], bool]):
        """Bind a single session and its hard lifecycle restrictions."""
        self._send = send
        self._can_report = can_report
        self._job: asyncio.Task[dict[str, Any]] | None = None
        self._notify: asyncio.Task[None] | None = None
        self._last: dict[str, Any] = {"status": "no_task"}
        self._source: str | None = None
        self._retiring: set[asyncio.Task[Any]] = set()

    @property
    def busy(self) -> bool:
        """True until completion has been recorded."""
        return self._job is not None

    def status(self) -> dict[str, Any]:
        """Return the most recent safe summary, without private media metadata."""
        return dict(self._last)

    def cancel(self) -> None:
        """Stop waiting and prevent further local dispatch. A sent request can still land."""
        for task in (self._job, self._notify):
            if task is not None and not task.done():
                self._retiring.add(task)
                task.add_done_callback(self._retiring.discard)
                task.cancel()
        if self._job is not None:
            self._job = None
            self._last = {
                "status": "local_work_stopped",
                "detail": "Already submitted requests may still take effect. Check the receiver before retrying.",
            }
        if self._notify is not None:
            self._notify = None

    async def shutdown(self) -> None:
        """Drain both coroutines before releasing session dependencies."""
        self.cancel()
        await asyncio.gather(*self._retiring, return_exceptions=True)

    async def run(
        self,
        source: str,
        name: str,
        execute: Callable[[], Coroutine[Any, Any, dict[str, Any]]],
        current: Callable[[], bool],
    ) -> dict[str, Any]:
        """Return fast results normally. Release the backend during a long cast or render."""
        if self.busy or self._source == source:
            return {**self.status(), "duplicate_or_busy": True, "instruction": "Do not repeat or replace this job."}
        self._source = source
        self._last = {"status": "in_progress", "tool": name, "detail": "Wait for the final update. Do not retry."}
        job = self._job = asyncio.create_task(execute(), name="live-media-" + name)
        pending = self.status()
        try:
            done, _ = await asyncio.wait({job}, timeout=INLINE_SECONDS)
            if done and self._job is job and current():
                return self._finish(job, name)
            return pending
        finally:
            # A new response owns its own call IDs. Never inject the old function
            # output into it. Complete the accepted work via session context.
            if self._job is job:
                self._notify = asyncio.create_task(self._report(job, name), name="live-media-result")

    def _finish(self, job: asyncio.Task[dict[str, Any]], name: str) -> dict[str, Any]:
        self._job = None
        try:
            result = job.result()
        except (Exception, asyncio.CancelledError):
            result = {"error": "Media outcome unknown. Verify before retrying."}
        self._last = {"tool": name, "status": result.get("status", "finished"), "detail": _outcome(name, result)}
        return result

    async def _report(self, job: asyncio.Task[dict[str, Any]], name: str) -> None:
        await asyncio.wait({job})
        if self._job is not job:
            return
        self._finish(job, name)
        if not self._can_report():
            return
        try:
            await self._send(
                {
                    "type": "session.commentary.append",
                    "event_id": "media_" + uuid.uuid4().hex,
                    "delegation_id": None,
                    "content": self._last["detail"],
                }
            )
        except Exception:
            logger.warning("Could not relay the completed media task")
