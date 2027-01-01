"""Live startup context measurements and tool validation contract."""

from __future__ import annotations
import copy
import json

import pytest
from test_live_skill_matrix import session  # noqa: F401

from reachy_companion.live import delegation
from reachy_companion.memory import MAX_FACTS, add_memory_fact, list_memory_facts
from reachy_companion.live.handler import LiveHandler
from reachy_companion.live.transport import MODEL
from reachy_companion.conversation_mode import ConversationMode
from reachy_companion.live.tool_context import compact_tool


def _json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _without_descriptions(value):
    if isinstance(value, dict):
        return {key: _without_descriptions(item) for key, item in value.items() if key != "description"}
    if isinstance(value, list):
        return [_without_descriptions(item) for item in value]
    return value


@pytest.mark.asyncio
async def test_real_live_tool_context_is_smaller_without_schema_changes(session, monkeypatch):  # noqa: F811
    """Measure the locked profile's real advertised tools and compare schemas in all modes."""
    for mode in ConversationMode:
        session.mode = mode
        for sharing in (False, True):
            session.sharing = sharing
            with monkeypatch.context() as patch:
                patch.setattr(delegation, "compact_tool", lambda spec: spec)
                original = session.bridge.config()["responses"]["tools"]
            compacted = session.bridge.config()["responses"]["tools"]
            assert compacted == [compact_tool(spec) for spec in original]
            assert _without_descriptions(compacted) == _without_descriptions(original)
            before = _json_bytes(original)
            after = _json_bytes(compacted)
            assert after < before
            if mode is ConversationMode.ONE_ON_ONE and not sharing:
                assert after < before * 0.8
                print(f"Full locked-profile Live tools: {before} -> {after} bytes")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", list(ConversationMode))
async def test_live_startup_context_excludes_unused_history(session, monkeypatch, tmp_path, mode):  # noqa: F811
    """Measure the full session; a full memory store adds one bounded brief and nothing else."""
    persona = tmp_path / "persona.md"
    traits = "## Personality\n喜歡雙關語。\n"
    persona.write_text(traits, encoding="utf-8")
    monkeypatch.setenv("PERSONA_FILE", str(persona))
    monkeypatch.setenv("REALTIME_DEFAULT_MODE", mode.value)
    monkeypatch.setenv("LIVE_VOICE", "bailin")
    monkeypatch.setenv("LIVE_SPEECH_EAGERNESS", "medium")
    monkeypatch.setenv("LIVE_WAKE_GREETING", "true")
    session.mode = mode
    handler = LiveHandler(session.deps, instance_path=tmp_path)
    handler.tools = session.bridge
    assert handler.mode is mode
    empty = await handler._settings()

    for index in range(MAX_FACTS):
        add_memory_fact(tmp_path, f"Synthetic prior fact {index}: " + "測試內容" * 60)
    assert len(list_memory_facts(tmp_path)) == MAX_FACTS
    persona.write_text(traits + "\n## Legacy procedures\n" + "Unused instruction.\n" * 500, encoding="utf-8")
    startup = await handler._settings()
    brief = startup.get("input", [])[: -len(empty["input"]) if "input" in empty else None]
    assert len(brief) == (0 if mode is ConversationMode.RECORD else 1)
    assert all(len(message["content"][0]["text"]) <= 600 for message in brief)
    # Apart from that brief, growing persisted context leaves the startup payload unchanged.
    rest = {key: value for key, value in startup.items() if key != "input"}
    assert rest == {key: value for key, value in empty.items() if key != "input"}
    assert startup.get("input", [])[len(brief) :] == empty.get("input", [])

    assert startup["model"] == MODEL and startup["store"] is False
    assert startup["audio"]["output"]["voice"] == "bailin"
    assert "tools" not in startup and startup["delegation"]["type"] == "responses"
    instructions = startup["instructions"]
    backend = startup["delegation"]["responses"]
    assert "喜歡雙關語" in instructions and "喜歡雙關語" not in backend["instructions"]
    assert backend["model"] == "gpt-6-luna" and backend["include_input_audio"] is False
    tools = backend["tools"]
    names = {spec["name"] for spec in tools}
    if mode is ConversationMode.RECORD:
        assert "input" not in startup
        assert names == {"set_conversation_mode", "summarize_conversation", "go_to_sleep"}
    else:
        assert "input" in startup
        assert {"recall", "memory"} <= names and "summarize_conversation" not in names

    if mode is ConversationMode.GROUP:
        assert "名字在句首、句中或句尾都可以" in instructions
        assert "不插話、不委派" in instructions
    assert "同一句開頭" not in str(startup)

    print(
        f"Live startup {mode.value}: session={_json_bytes(startup)} bytes, "
        f"voice instructions={_json_bytes(instructions)} bytes, delegated tools={len(tools)} ({_json_bytes(tools)} bytes)"
    )


def test_compact_tool_keeps_sensitive_routing_rules_and_dynamic_schema():
    """Routing cues are shortened and local allowlists/validation remain authoritative."""
    nas = {
        "name": "nas",
        "description": "Long archive routing description.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"enum": ["list", "play"], "type": "string", "description": "Actions"},
                "place": {"type": "string", "description": "English examples."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
        "strict": False,
    }
    original = copy.deepcopy(nas)
    compacted = compact_tool(nas)
    assert nas == original
    assert _without_descriptions(compacted) == _without_descriptions(nas)
    assert "ask for consent before searching YouTube" in compacted["description"]
    assert "English" in compacted["parameters"]["properties"]["place"]["description"]

    assert "ONLY" in compact_tool({"name": "media_task", "description": ""})["description"]
    assert "explicitly requested" in compact_tool({"name": "camera", "description": ""})["description"]
    assert "never guess" in compact_tool({"name": "face", "description": ""})["description"]
    assert "sensitive facts" in compact_tool({"name": "memory", "description": ""})["description"]
    fact = {"type": "object", "properties": {"fact": {"type": "string", "description": "Long."}}}
    memory = compact_tool({"name": "memory", "description": "", "parameters": fact})
    assert memory["parameters"]["properties"]["fact"]["description"] == "For save: one short fact in 台灣繁體中文."


def test_unknown_tool_annotations_are_preserved():
    """Leave unrecognized descriptions and nested schema metadata intact."""
    original = {
        "name": "future_tool",
        "description": "Instructions specific to a future tool.",
        "parameters": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": {"type": "string", "description": "A detail."}},
            },
            "required": ["items"],
        },
    }
    compacted = compact_tool(original)
    assert compacted == original
    assert compacted is not original
    assert compacted["parameters"] is not original["parameters"]


def test_restored_skills_are_named_to_the_voice_model_and_the_text_stays_short(tmp_path):
    """Live hands off only what its prompt lists; the backend text carries the procedure once (D-071)."""
    from reachy_companion.live import tool_context
    from reachy_companion.live.behavior import build_instructions, backend_instructions

    voice = build_instructions(tmp_path, ConversationMode.ONE_ON_ONE, False)
    for phrase in ("認人記臉、寄信、雲端硬碟", "先委派認人再答", "確認 Wi-Fi、寄信或雲端硬碟"):
        assert phrase in voice
    backend = backend_instructions()
    assert "說 YouTube 也一樣" in backend and "face remember" in backend
    # Budgets a little above the 1.52.1 sizes, so added wording has to replace wording.
    assert len(backend.encode("utf-8")) < 2300
    assert sum(len(text.encode("utf-8")) for text in tool_context._DESCRIPTIONS.values()) < 5700
    for name in ("face", "music", "youtube", "drive", "email_send"):
        assert len(tool_context._DESCRIPTIONS[name]) < 430, name
