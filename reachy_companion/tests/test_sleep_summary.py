"""Tests for sleep_summary: transcript recording, formatting, and the shutdown writer."""

from __future__ import annotations
import json
import time
import asyncio
import logging
from types import SimpleNamespace
from typing import Any
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from numpy.typing import NDArray

from reachy_companion import memory, people, sleep_summary
from reachy_companion import huggingface_realtime as hf_mod
from reachy_companion.face_id import Identification
from reachy_companion.tools.core_tools import ToolDependencies
from reachy_companion.tools.who_is_this import WhoIsThis


def _deps(instance_path: str | Path | None = None) -> ToolDependencies:
    """Build a minimal ToolDependencies; nothing here touches the robot deps."""
    return ToolDependencies(
        reachy_mini=MagicMock(),
        movement_manager=MagicMock(),
        instance_path=instance_path,
    )


class _FakeRecognizer:
    """A FaceRecognizer stand-in that always answers with one scripted look.

    Mirrors the recognized-path wiring of `tests/test_face_tools.py`, trimmed to
    the two members `who_is_this` actually touches: the `enabled` kill switch and
    `identify`.
    """

    enabled = True

    def __init__(self, identification: Identification) -> None:
        self.identification = identification

    def identify(self, frame_bgr: NDArray[np.uint8] | None) -> Identification:
        """Return the scripted answer, whatever the camera handed over."""
        return self.identification


def _face_deps(recognizer: Any, instance_path: Path) -> ToolDependencies:
    """Build ToolDependencies with a fake camera and the given recognizer."""
    reachy_mini = MagicMock()
    reachy_mini.media.get_frame.return_value = np.full((72, 128, 3), 100, dtype=np.uint8)
    return ToolDependencies(
        reachy_mini=reachy_mini,
        movement_manager=MagicMock(),
        instance_path=instance_path,
        camera_enabled=True,
        face_recognizer=recognizer,
    )


def test_record_transcript_appends_role_text_and_stamp() -> None:
    """Each finalized utterance lands in the tail as (role, text, monotonic stamp), in order."""
    deps = _deps()
    before = time.monotonic()
    sleep_summary.record_transcript(deps, "user", "你好")
    sleep_summary.record_transcript(deps, "assistant", "嘿！")
    after = time.monotonic()
    assert [(role, text) for role, text, _ in deps.session_transcript] == [("user", "你好"), ("assistant", "嘿！")]
    stamps = [stamp for _, _, stamp in deps.session_transcript]
    assert stamps == sorted(stamps)
    assert all(before <= stamp <= after for stamp in stamps)


def test_record_transcript_skips_blank_and_error_text() -> None:
    """Whitespace-only text and handler error placeholders never enter the tail."""
    deps = _deps()
    sleep_summary.record_transcript(deps, "user", "   ")
    sleep_summary.record_transcript(deps, "assistant", "[error] Cancellation failed")
    assert not deps.session_transcript


def test_record_transcript_is_bounded() -> None:
    """The tail is a bounded deque: the oldest lines drop, the newest survive."""
    deps = _deps()
    for i in range(sleep_summary.TRANSCRIPT_MAX_ITEMS + 10):
        sleep_summary.record_transcript(deps, "user", f"line {i}")
    assert len(deps.session_transcript) == sleep_summary.TRANSCRIPT_MAX_ITEMS
    assert deps.session_transcript[0][:2] == ("user", "line 10")


def test_recognized_people_defaults_empty_per_deps() -> None:
    """Every ToolDependencies gets its own empty containers — no shared mutable default."""
    assert _deps().recognized_people == set()
    assert _deps().recognized_at == {}
    a, b = _deps(), _deps()
    a.record_recognition("小諾")
    assert b.recognized_people == set()  # no shared default object
    assert b.recognized_at == {}


def test_record_recognition_stamps_the_guest_list() -> None:
    """A recognition joins the set and gets a monotonic stamp; a re-sighting moves it forward."""
    deps = _deps()
    before = time.monotonic()
    deps.record_recognition("小諾")
    first = deps.recognized_at["小諾"]
    assert deps.recognized_people == {"小諾"}
    assert before <= first <= time.monotonic()

    deps.record_recognition("小諾")
    assert deps.recognized_at["小諾"] >= first  # last sighting wins, never the first


def test_record_transcript_refreshes_the_current_person_stamp() -> None:
    """Talking is presence: each recorded line moves the current person's stamp forward.

    Without this a long visit would summarize nobody — the recognition happens at
    the boot greeting and scrolls out of the 40-line tail long before sleep.
    """
    deps = _deps()
    deps.record_recognition("小諾")
    deps.current_person = "小諾"
    seen_at = deps.recognized_at["小諾"]

    sleep_summary.record_transcript(deps, "user", "我下週要考試")

    assert deps.recognized_at["小諾"] >= seen_at
    assert deps.recognized_at["小諾"] == deps.session_transcript[-1][2]


def test_record_transcript_falls_back_to_the_only_guest_after_a_reconnect() -> None:
    """A cleared label does not stop the heartbeat when only one person is known.

    `_run_realtime_session` clears `current_person` on EVERY session, reconnects
    included (`huggingface_realtime.py:1982`), and the greeting/wake recognition
    is one-shot per handler — so nothing re-establishes the label mid-visit. With
    exactly one person on the guest list the talking can only be theirs.
    """
    deps = _deps()
    deps.record_recognition("小諾")
    deps.current_person = None  # the reconnect

    sleep_summary.record_transcript(deps, "user", "我下週要考試")

    assert deps.recognized_at["小諾"] == deps.session_transcript[-1][2]


def test_record_transcript_refreshes_nobody_when_two_guests_share_a_cleared_label() -> None:
    """Two known people and no label: guessing whose line this is would leak again."""
    deps = _deps()
    deps.record_recognition("小諾")
    deps.record_recognition("雲霓")
    deps.current_person = None
    before = dict(deps.recognized_at)

    sleep_summary.record_transcript(deps, "user", "我下週要考試")

    assert deps.recognized_at == before


def test_record_transcript_does_not_invent_a_guest() -> None:
    """A current person who was never recognized is not added to the guest list."""
    deps = _deps()
    deps.current_person = "小諾"  # e.g. a label without a recognition behind it
    sleep_summary.record_transcript(deps, "user", "你好")
    assert deps.recognized_at == {} and deps.recognized_people == set()


def test_who_is_this_records_recognized_person(tmp_path: Path) -> None:
    """A recognition joins the visit's people set, on top of labelling the session.

    `current_person` is a single slot the next recognition overwrites — it scopes
    `remember`/`forget` to whoever is in front of the robot now. The sleep summary
    needs the other thing: everyone met during this whole run. So the tool has to
    add to the set as well, and adding must never drop an earlier visitor.
    """
    identification = Identification(status="recognized", name="小諾", score=0.7, face_count=1)
    deps = _face_deps(_FakeRecognizer(identification), tmp_path)
    deps.current_person = "Louis"
    deps.record_recognition("Louis")

    result = asyncio.run(WhoIsThis()(deps))

    assert result["status"] == "recognized"
    assert deps.current_person == "小諾"
    assert "小諾" in deps.recognized_people
    assert deps.recognized_people == {"Louis", "小諾"}
    # And stamped, or the sleep summary's visit window cannot place them in time.
    assert deps.recognized_at["小諾"] >= deps.recognized_at["Louis"]


class _FakeCompletions:
    """Records every create() call and answers with one scripted payload."""

    def __init__(self, payload: str | Exception | list[str | Exception]) -> None:
        self.payloads = payload if isinstance(payload, list) else [payload]
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        """Return an awaitable completion, or raise the scripted failure."""
        self.calls.append(kwargs)
        payload = self.payloads[min(len(self.calls) - 1, len(self.payloads) - 1)]

        async def answer() -> Any:
            if isinstance(payload, Exception):
                raise payload
            msg = SimpleNamespace(content=payload)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

        return answer()


class _FakeClient:
    """Shape-compatible with AsyncOpenAI for `async with` + chat.completions.create."""

    def __init__(self, payload: str | Exception | list[str | Exception]) -> None:
        self.chat = SimpleNamespace(completions=_FakeCompletions(payload))

    async def __aenter__(self) -> "_FakeClient":  # special methods live on the CLASS
        """Enter the client context, exactly as AsyncOpenAI does."""
        return self

    async def __aexit__(self, *exc_info: object) -> bool:
        """Leave the client context without swallowing anything."""
        return False


def _client(payload: str | Exception | list[str | Exception]) -> tuple[_FakeClient, _FakeCompletions]:
    """Build a fake OpenAI client and hand back its completions spy."""
    client = _FakeClient(payload)
    return client, client.chat.completions


def _visit_deps(tmp_path: Path, *names: str) -> ToolDependencies:
    """Build deps for a finished visit: these people were seen, this was said.

    Every recognition site sets `current_person` as well as the guest list, so
    the fixture does too — the sleep summary's window leans on that pairing.
    """
    deps = _deps(instance_path=str(tmp_path))
    for name in names:
        deps.record_recognition(name)
        deps.current_person = name
    sleep_summary.record_transcript(deps, "user", "我下週要考試")
    sleep_summary.record_transcript(deps, "assistant", "加油！考完跟我說")
    return deps


def _long_visit_deps(tmp_path: Path, *names: str) -> ToolDependencies:
    """Build the same visit, talked past the tail's bound so the opening lines scrolled out."""
    deps = _visit_deps(tmp_path, *names)
    for index in range(sleep_summary.TRANSCRIPT_MAX_ITEMS):
        sleep_summary.record_transcript(deps, "user" if index % 2 else "assistant", f"第{index}句")
    assert len(deps.session_transcript) == sleep_summary.TRANSCRIPT_MAX_ITEMS
    return deps


def _seen_hours_ago(deps: ToolDependencies, name: str, hours: float) -> None:
    """Backdate one guest's last sighting, relative to the tail's oldest retained line.

    Stamps are `time.monotonic()`, so a test moves the clock by editing the stamp
    rather than by sleeping: nothing here waits on a real hour.
    """
    deps.recognized_people.add(name)
    deps.recognized_at[name] = deps.session_transcript[0][2] - hours * 3600.0


def test_write_sleep_summaries_writes_prefixed_fact(tmp_path: Path) -> None:
    """The visit summary lands as one prefixed person fact, asked for as JSON."""
    client, fake = _client(json.dumps({"小諾": "聊到下週的考試，Reachy 說好要問結果"}))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    facts = people.facts_for_person(tmp_path, "小諾")
    assert facts[0].text.startswith(sleep_summary.LAST_CHAT_PREFIX)
    assert "考試" in facts[0].text
    assert fake.calls[0]["response_format"] == {"type": "json_object"}


def test_write_sleep_summaries_supersedes_previous_last_chat(tmp_path: Path) -> None:
    """Yesterday's 上次聊天 fact is replaced, and real facts are left alone."""
    people.add_person_fact(tmp_path, "小諾", "上次聊天（8月1日）：聊了機器人")
    people.add_person_fact(tmp_path, "小諾", "小諾在軟體領域上班")
    client, _ = _client(json.dumps({"小諾": "聊到考試"}))
    deps = _visit_deps(tmp_path, "小諾")
    asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client))
    texts = [f.text for f in people.facts_for_person(tmp_path, "小諾")]
    assert sum(t.startswith(sleep_summary.LAST_CHAT_PREFIX) for t in texts) == 1
    assert "小諾在軟體領域上班" in texts


def test_write_sleep_summaries_replaces_same_day_substring_summary(tmp_path: Path) -> None:
    """A same-day summary that extends the old one leaves exactly one fact: the new one.

    The old text is a substring of the new one, so a forget issued *after* the add
    would match the new fact first (newest-candidate-first) and delete it. The
    at-risk branch is the forget-first one; this is its regression test.
    """
    people.add_person_fact(tmp_path, "小諾", sleep_summary.format_last_chat_fact("聊到考試"))
    client, _ = _client(json.dumps({"小諾": "聊到考試和音樂"}))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    texts = [f.text for f in people.facts_for_person(tmp_path, "小諾")]
    assert texts == [sleep_summary.format_last_chat_fact("聊到考試和音樂")]


def test_write_sleep_summaries_replaces_case_variant_summary(tmp_path: Path) -> None:
    """A case-only difference must not slip past the guards and delete the NEW fact.

    `forget_person_fact` matches case-insensitively (people.py:394, 405), so a raw
    `in` check reports "no collision", the post-add forget then matches the new
    fact first (newest-candidate-first) and removes it — leaving only the stale one.
    """
    people.add_person_fact(tmp_path, "小諾", sleep_summary.format_last_chat_fact("聊到 AI"))
    client, _ = _client(json.dumps({"小諾": "聊到 ai 和音樂"}))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    texts = [f.text for f in people.facts_for_person(tmp_path, "小諾")]
    assert texts == [sleep_summary.format_last_chat_fact("聊到 ai 和音樂")]


def test_write_sleep_summaries_replaces_whitespace_variant_summary(tmp_path: Path) -> None:
    """Whitespace the store collapses must not leave two 上次聊天 facts behind.

    `forget_person_fact` keys on `normalize_memory_text(query)`, which collapses
    runs of whitespace; a raw comparison sees a mismatch, fires neither forget,
    and the exactly-one invariant breaks.
    """
    people.add_person_fact(tmp_path, "小諾", sleep_summary.format_last_chat_fact("聊到 A B"))
    client, _ = _client(json.dumps({"小諾": "聊到 A  B 和音樂"}))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    texts = [f.text for f in people.facts_for_person(tmp_path, "小諾")]
    assert texts == [sleep_summary.format_last_chat_fact("聊到 A B 和音樂")]


def test_write_sleep_summaries_at_fact_cap_keeps_real_facts(tmp_path: Path) -> None:
    """At the per-person cap the stale 上次聊天 fact goes first, so no real fact is evicted.

    The old 上次聊天 fact is seeded *last* on purpose: adding before forgetting would
    push the person one over the cap and silently drop the OLDEST fact — a real one.
    """
    real = [f"小諾養的貓叫做貓{i}號" for i in range(people.MAX_FACTS_PER_PERSON - 1)]
    for text in real:
        people.add_person_fact(tmp_path, "小諾", text)
    people.add_person_fact(tmp_path, "小諾", "上次聊天（8月1日）：聊了機器人")
    assert len(people.facts_for_person(tmp_path, "小諾")) == people.MAX_FACTS_PER_PERSON

    client, _ = _client(json.dumps({"小諾": "聊到考試"}))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1

    texts = [f.text for f in people.facts_for_person(tmp_path, "小諾")]
    assert all(text in texts for text in real)
    assert [t for t in texts if t.startswith(sleep_summary.LAST_CHAT_PREFIX)] == [
        sleep_summary.format_last_chat_fact("聊到考試")
    ]


def test_write_sleep_summaries_identical_same_day_summary_keeps_one(tmp_path: Path) -> None:
    """Re-sleeping with the very same summary leaves the fact standing, not zero of it."""
    people.add_person_fact(tmp_path, "小諾", sleep_summary.format_last_chat_fact("聊到考試"))
    client, _ = _client(json.dumps({"小諾": "聊到考試"}))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    texts = [f.text for f in people.facts_for_person(tmp_path, "小諾")]
    assert texts == [sleep_summary.format_last_chat_fact("聊到考試")]


def test_write_sleep_summaries_no_people_or_transcript_is_noop(tmp_path: Path) -> None:
    """Nobody recognized and nothing said: no model call, nothing written."""
    client, fake = _client("{}")
    deps = _deps(instance_path=str(tmp_path))  # nobody recognized
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 0
    assert not fake.calls


def test_write_sleep_summaries_skips_a_guest_from_hours_before_the_tail(tmp_path: Path) -> None:
    """A visitor from this morning is not summarized with tonight's topics.

    `recognized_people` spans the whole app run, `session_transcript` only its
    last 40 lines. Somebody recognized at 09:00 whose lines scrolled out hours
    ago must not be handed the 20:00 conversation — that writes another person's
    evening into their 上次聊天 fact, and the next greeting reads it back to them.
    """
    client, fake = _client(json.dumps({"小諾": "聊到考試", "雲霓": "聊到考試"}))
    deps = _long_visit_deps(tmp_path, "小諾")  # here now, and talking: the tail is hers
    _seen_hours_ago(deps, "雲霓", 11.0)  # this morning; nothing of hers survives

    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1

    assert people.facts_for_person(tmp_path, "雲霓") == []
    assert people.facts_for_person(tmp_path, "小諾") != []
    # And she is not even named to the model: the roster it summarizes is the filtered one.
    assert "雲霓" not in fake.calls[0]["messages"][1]["content"]


def test_write_sleep_summaries_keeps_the_speaker_of_a_long_visit(tmp_path: Path) -> None:
    """The one person here all evening is summarized even though their greeting scrolled out.

    They were recognized once, at the boot greeting, hundreds of lines ago. What
    keeps them inside the window is the talking itself — `record_transcript`
    refreshes the current person — and without that a long visit, the very visit
    most worth a callback, would end with no summary at all.
    """
    client, _ = _client(json.dumps({"小諾": "聊到考試"}))
    deps = _long_visit_deps(tmp_path, "小諾")
    assert deps.recognized_at["小諾"] >= deps.session_transcript[0][2]

    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    assert people.facts_for_person(tmp_path, "小諾") != []


def test_write_sleep_summaries_survives_a_reconnect_mid_visit(tmp_path: Path) -> None:
    """One person, one long visit, one dropped websocket: they still get their callback.

    The reconnect clears `current_person` and nothing re-sets it — the wake
    checks are one-shot per handler. Their recognition then scrolls out of the
    tail while they keep talking, and without the sole-guest fallback in the
    heartbeat the window would come back EMPTY and the whole visit would be
    summarized for nobody.
    """
    client, _ = _client(json.dumps({"小諾": "聊到考試"}))
    deps = _visit_deps(tmp_path, "小諾")
    deps.current_person = None  # `_run_realtime_session` clears it on every session
    for index in range(sleep_summary.TRANSCRIPT_MAX_ITEMS + 10):
        sleep_summary.record_transcript(deps, "user" if index % 2 else "assistant", f"重連後第{index}句")

    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    assert people.facts_for_person(tmp_path, "小諾") != []


def test_write_sleep_summaries_keeps_a_guest_recognized_inside_the_tail(tmp_path: Path) -> None:
    """Someone recognized after the oldest retained line is inside the window, and is written."""
    client, _ = _client(json.dumps({"雲霓": "聊到考試"}))
    deps = _long_visit_deps(tmp_path, "小諾")
    deps.recognized_people.add("雲霓")
    deps.recognized_at["雲霓"] = deps.session_transcript[-1][2]  # walked in mid-conversation

    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    assert people.facts_for_person(tmp_path, "雲霓") != []


def test_write_sleep_summaries_with_every_guest_stale_names_nobody(tmp_path: Path) -> None:
    """Nobody left inside the window: the visit is consolidated, but for no person.

    The stale guest is not named to the model, and a summary it returns for her
    anyway is not written.
    """
    client, fake = _client(json.dumps({"people": {"小諾": "聊到考試"}, "visit": ""}))
    deps = _long_visit_deps(tmp_path, "小諾")
    _seen_hours_ago(deps, "小諾", 11.0)

    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 0
    assert len(fake.calls) == 1
    assert "小諾" not in fake.calls[0]["messages"][1]["content"]
    assert people.facts_for_person(tmp_path, "小諾") == []


def test_write_sleep_summaries_keeps_an_unstamped_guest(tmp_path: Path) -> None:
    """A name added to the set with no stamp behind it is not silently dropped.

    Every production site stamps (`ToolDependencies.record_recognition`), so this
    is the fail-open edge for anything else that only knows about the set: no
    stamp is no evidence of staleness, and the old behavior stands.
    """
    client, _ = _client(json.dumps({"雲霓": "聊到考試"}))
    deps = _long_visit_deps(tmp_path, "小諾")
    deps.recognized_people.add("雲霓")  # set only, no stamp

    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    assert people.facts_for_person(tmp_path, "雲霓") != []


def test_write_sleep_summaries_filters_nobody_while_the_tail_covers_the_whole_visit(tmp_path: Path) -> None:
    """Nothing has scrolled out: every guest stays, because their own lines are still here.

    The window is the tail's reach, not a clock. A short run keeps the whole
    conversation, this morning's included, so the person it belongs to is still
    summarizable from it — the filter only starts dropping people once the lines
    that would speak for them are gone.
    """
    client, _ = _client(json.dumps({"雲霓": "聊到考試"}))
    deps = _visit_deps(tmp_path, "小諾")  # two lines, nothing evicted
    _seen_hours_ago(deps, "雲霓", 11.0)

    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1
    assert people.facts_for_person(tmp_path, "雲霓") != []


def test_write_sleep_summaries_survives_client_failure(tmp_path: Path) -> None:
    """A failing model call is swallowed — shutdown must never break on memory."""
    client, fake = _client(RuntimeError("boom"))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 0
    assert len(fake.calls) == 1
    assert people.facts_for_person(tmp_path, "小諾") == []


def _close_awaitable(awaitable: Any) -> None:
    close = getattr(awaitable, "close", None)
    if callable(close):
        close()


def test_write_sleep_summaries_retries_one_timeout_and_writes(
    tmp_path: Path, monkeypatch: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """One wait_for timeout gets one fixed-budget retry, then the fact is written."""
    client, fake = _client(["{}", json.dumps({"小諾": "聊到下週的考試"})])
    deps = _visit_deps(tmp_path, "小諾")
    wait_timeouts: list[float] = []

    async def fake_wait_for(awaitable: Any, timeout: float) -> Any:
        wait_timeouts.append(timeout)
        if len(wait_timeouts) == 1:
            _close_awaitable(awaitable)
            raise TimeoutError()
        return await awaitable

    monkeypatch.setenv("MEMORY_LAST_CHAT_TIMEOUT_S", "30")
    monkeypatch.setattr(sleep_summary.asyncio, "wait_for", fake_wait_for)

    with caplog.at_level(logging.INFO):
        assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 1

    assert wait_timeouts == [30.0, 4.0]
    assert len(fake.calls) == 2
    assert "attempt 1/2" in caplog.text
    assert people.facts_for_person(tmp_path, "小諾") != []


def test_write_sleep_summaries_retries_one_timeout_then_gives_up(
    tmp_path: Path, monkeypatch: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """Two wait_for timeouts write nothing and do not loop past one retry."""
    client, fake = _client([json.dumps({"小諾": "unused"}), json.dumps({"小諾": "unused"})])
    deps = _visit_deps(tmp_path, "小諾")
    wait_timeouts: list[float] = []

    async def fake_wait_for(awaitable: Any, timeout: float) -> Any:
        wait_timeouts.append(timeout)
        _close_awaitable(awaitable)
        raise TimeoutError()

    monkeypatch.setenv("MEMORY_LAST_CHAT_TIMEOUT_S", "30")
    monkeypatch.setattr(sleep_summary.asyncio, "wait_for", fake_wait_for)

    with caplog.at_level(logging.INFO):
        assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 0

    assert wait_timeouts == [30.0, 4.0]
    assert len(fake.calls) == 2
    assert "attempt 2/2" in caplog.text
    assert "giving up" in caplog.text
    assert people.facts_for_person(tmp_path, "小諾") == []


def test_write_sleep_summaries_ignores_unlisted_names_and_bad_json(tmp_path: Path) -> None:
    """Only the people who were actually seen can be written, and never an empty summary."""
    client, _ = _client(json.dumps({"路人": "不該寫入", "小諾": ""}))
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 0
    assert people.facts_for_person(tmp_path, "路人") == []


def test_write_sleep_summaries_disabled_by_env(tmp_path: Path, monkeypatch: Any) -> None:
    """MEMORY_LAST_CHAT_ENABLED=false is a hard kill switch, checked before the call."""
    monkeypatch.setenv("MEMORY_LAST_CHAT_ENABLED", "false")
    client, fake = _client("{}")
    deps = _visit_deps(tmp_path, "小諾")
    assert asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)) == 0
    assert not fake.calls


def test_format_last_chat_fact_has_prefix_and_date() -> None:
    """The fact reads 上次聊天（M月D日）：<summary> — the prefix is the supersession key."""
    text = sleep_summary.format_last_chat_fact("聊到考試")
    assert text.startswith("上次聊天（")
    assert "月" in text and text.endswith("聊到考試")


class _WriterSpy:
    """Stands in for `write_sleep_summaries`, recording how it was called."""

    def __init__(self, order: list[str] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.order = order if order is not None else []

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> int:
        """Record the call and report one fact written."""
        self.calls.append(kwargs)
        self.order.append("summary")
        return 1


@pytest.mark.asyncio
async def test_handler_shutdown_without_sleep_request_writes_nothing(tmp_path: Path, monkeypatch: Any) -> None:
    """A settings/backend restart reaches shutdown() mid-visit: no summary then."""
    spy = _WriterSpy()
    monkeypatch.setattr(hf_mod, "write_sleep_summaries", spy)
    handler = hf_mod.HuggingFaceRealtimeHandler(_visit_deps(tmp_path, "小諾"))

    await handler.shutdown()

    assert spy.calls == []


@pytest.mark.asyncio
async def test_handler_shutdown_after_sleep_request_summarizes_once(tmp_path: Path, monkeypatch: Any) -> None:
    """Going to sleep summarizes, with its own client, and only on the first shutdown."""
    order: list[str] = []
    spy = _WriterSpy(order)

    async def record_music_stop(_deps: Any, _token: int) -> None:
        order.append("music_stop")

    monkeypatch.setattr(hf_mod, "write_sleep_summaries", spy)
    monkeypatch.setattr(hf_mod, "on_session_shutdown", record_music_stop)
    deps = _visit_deps(tmp_path, "小諾")
    deps.sleep_requested = True
    handler = hf_mod.HuggingFaceRealtimeHandler(deps)

    await handler.shutdown()
    await handler.shutdown()  # the session `finally` can run this a second time

    # No client argument: the writer builds one and closes it with `async with`,
    # so a shared client handed in here would be closed out from under its owner.
    assert spy.calls == [{}]
    # The summarizer call can take seconds: the daemon's speaker must already be
    # stopped when it starts, or music plays on with Reachy asleep.
    assert order == ["music_stop", "summary", "music_stop"]


# --- consolidation into long-term memory --------------------------------------


def _answer(**fields: Any) -> str:
    return json.dumps({"people": {}, "visit": "", "add": [], "drop": [], **fields}, ensure_ascii=False)


def _write(deps: ToolDependencies, payload: str) -> tuple[int, _FakeCompletions]:
    client, fake = _client(payload)
    return asyncio.run(sleep_summary.write_sleep_summaries(deps, client=client)), fake


def _shared(tmp_path: Path) -> list[str]:
    return [fact.text for fact in memory.list_memory_facts(tmp_path)]


def test_a_visit_with_nobody_recognized_reaches_the_shared_store(tmp_path: Path) -> None:
    """Live rarely recognizes anyone; the visit note and its facts go to the household."""
    written, fake = _write(_visit_deps(tmp_path), _answer(visit="聊到下週的考試", add=["下週要考試", "喜歡爵士樂"]))
    assert written == 3
    dated = memory.date_relative_fact("下週要考試")
    assert dated.startswith("下週要考試（") and dated.endswith("日說的）")
    assert set(_shared(tmp_path)) == {sleep_summary.format_last_chat_fact("聊到下週的考試"), dated, "喜歡爵士樂"}
    assert people.list_people(tmp_path) == []
    assert "user: 我下週要考試" in fake.calls[0]["messages"][1]["content"]


def test_added_facts_belong_to_the_only_person_present(tmp_path: Path) -> None:
    """With exactly one name the facts are theirs, and shared under that name; with two nobody is guessed."""
    written, _ = _write(
        _visit_deps(tmp_path / "one", "小諾"), _answer(people={"小諾": "聊到考試"}, visit="聊到考試", add=["喜歡爵士樂"])
    )
    assert written == 3
    assert "喜歡爵士樂" in [f.text for f in people.facts_for_person(tmp_path / "one", "小諾")]
    # A visit starts with the shared store and nobody recognized: the fact has to be there.
    assert set(_shared(tmp_path / "one")) == {sleep_summary.format_last_chat_fact("聊到考試"), "小諾：喜歡爵士樂"}

    _write(_visit_deps(tmp_path / "two", "小諾", "雲霓"), _answer(add=["喜歡爵士樂"]))
    assert _shared(tmp_path / "two") == ["喜歡爵士樂"]
    assert people.facts_for_person(tmp_path / "two", "小諾") == []


def test_a_missed_request_to_remember_is_caught_at_sleep(tmp_path: Path) -> None:
    """What the person asked for is kept as asked, beyond the cap on picked-up facts, and dated."""
    asked = ["鑰匙放在玄關的抽屜", "下禮拜三要看牙醫"]
    written, fake = _write(_visit_deps(tmp_path), _answer(asked=asked, add=["事一", "事二", "事三", "事四", "事五"]))
    assert written == 2 + sleep_summary.MAX_ADDED_FACTS
    facts = {fact.text: fact.asked for fact in memory.list_memory_facts(tmp_path)}
    assert facts["鑰匙放在玄關的抽屜"] is True
    assert facts[memory.date_relative_fact("下禮拜三要看牙醫")] is True
    assert facts["事一"] is False and "事五" not in facts
    assert "來訪日期：" in fake.calls[0]["messages"][1]["content"]


def test_the_summary_call_asks_for_low_effort_unless_told_otherwise(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The call is quick by default; an empty setting leaves the parameter out."""
    _, fake = _write(_visit_deps(tmp_path / "a"), _answer())
    assert fake.calls[0]["reasoning_effort"] == "low"
    monkeypatch.setenv("MEMORY_LAST_CHAT_EFFORT", "")
    _, fake = _write(_visit_deps(tmp_path / "b"), _answer())
    assert "reasoning_effort" not in fake.calls[0]


def test_a_summary_cannot_drop_what_the_person_asked_to_remember(tmp_path: Path) -> None:
    """Only the person's own request to forget removes an asked fact."""
    asked = memory.add_memory_fact(tmp_path, "生日是五月二日", asked=True)
    picked_up = memory.add_memory_fact(tmp_path, "喜歡爵士樂")
    assert asked is not None and picked_up is not None
    _write(_visit_deps(tmp_path), _answer(drop=[asked.id, picked_up.id]))
    assert _shared(tmp_path) == ["生日是五月二日"]


def test_drop_removes_only_ids_the_model_was_shown(tmp_path: Path) -> None:
    """A correction replaces its fact; a visit note or an invented id cannot be dropped."""
    old = memory.add_memory_fact(tmp_path, "考試在週五")
    memory.add_memory_fact(tmp_path, "考試在週五之後要慶祝")
    note = memory.add_visit_note(tmp_path, "上次聊天（8月1日）：聊了機器人", 1000.0)
    assert old is not None and note is not None
    written, fake = _write(_visit_deps(tmp_path), _answer(add=["考試改到週一"], drop=[old.id, note.id, "m_nope"]))
    assert written == 1
    assert set(_shared(tmp_path)) == {memory.date_relative_fact("考試改到週一"), "考試在週五之後要慶祝", note.text}
    prompt = fake.calls[0]["messages"][1]["content"]
    assert f"[{old.id}] 考試在週五" in prompt
    assert note.id not in prompt and "聊了機器人" not in prompt


def test_added_facts_are_capped_normalized_and_deduplicated(tmp_path: Path) -> None:
    """The limits hold in code, whatever the model returns."""
    memory.add_memory_fact(tmp_path, "Likes jazz")
    add = ["likes  JAZZ", "  ", "事 一", "事  一", "上次聊天：假的", "事二", "事三", "事四", "事五"]
    written, _ = _write(_visit_deps(tmp_path), _answer(add=add))
    assert written == sleep_summary.MAX_ADDED_FACTS == 4
    assert set(_shared(tmp_path)) == {"Likes jazz", "事 一", "事二", "事三", "事四"}


@pytest.mark.parametrize(
    "fields",
    [
        {"people": ["小諾"]},
        {"people": None},
        {"visit": {"text": "x"}},
        {"add": "一句話"},
        {"add": [1, None, {"fact": "x"}]},
        {"drop": [["m_1"], {}, 3]},
        {"drop": "m_1"},
    ],
)
def test_a_malformed_field_is_ignored_and_the_rest_is_written(tmp_path: Path, fields: dict[str, Any]) -> None:
    """One bad field never costs the visit the good ones."""
    good = {"visit": "聊到考試"} if "visit" not in fields else {"add": ["下週要考試"]}
    written, _ = _write(_visit_deps(tmp_path, "小諾"), _answer(**{**good, **fields}))
    assert written == 1


def test_a_visit_without_a_user_line_makes_no_call(tmp_path: Path) -> None:
    """A greeting nobody answered is not a visit worth a model call."""
    deps = _deps(instance_path=str(tmp_path))
    sleep_summary.record_transcript(deps, "assistant", "嗨，老朋友！")
    written, fake = _write(deps, _answer(visit="不該寫入"))
    assert written == 0 and not fake.calls
    assert _shared(tmp_path) == []
