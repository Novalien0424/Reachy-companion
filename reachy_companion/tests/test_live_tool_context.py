"""Live description compaction keeps the registry's actual validation contract."""

from __future__ import annotations
import copy
import json

import pytest
from test_live_skill_matrix import session  # noqa: F401

from reachy_companion.live import delegation
from reachy_companion.conversation_mode import ConversationMode
from reachy_companion.live.tool_context import compact_tool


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
            before = len(json.dumps(original, ensure_ascii=False, separators=(",", ":")).encode())
            after = len(json.dumps(compacted, ensure_ascii=False, separators=(",", ":")).encode())
            assert after < before
            if mode is ConversationMode.ONE_ON_ONE and not sharing:
                assert after < before * 0.8
                print(f"Full locked-profile Live tools: {before} -> {after} bytes")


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
