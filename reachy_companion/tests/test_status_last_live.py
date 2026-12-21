"""Offline privacy and visit-boundary checks for the status skill."""

import json
import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / ".agents/skills/reachy-mini-status/scripts/status.py"
spec = importlib.util.spec_from_file_location("reachy_status", SCRIPT)
assert spec and spec.loader
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


def _row(message, unit="reachy-mini-daemon.service"):
    return json.dumps({"MESSAGE": message, "_SYSTEMD_UNIT": unit, "__REALTIME_TIMESTAMP": "1797860000000000"})


def _managed(message):
    return _row(f"reachy_mini.apps.manager.runner - INFO - {message}")


def _logged(message, logger="live.handler"):
    return _managed(f"2026-12-21 12:00:00,000 INFO reachy_companion.{logger}:123 | {message}")


START = _logged("Live session started: gpt-live-1.2 voice=private_voice_token")
MIC = _logged("Live SDK microphone sending rate=16000")
END = _logged("Live closed final=True seconds=12.3 mic=9 received=4 voiced=3 frames=2 video_packets=1")


def test_latest_visit_only():
    """Discard the earlier visit and unrelated app output."""
    result = status.summarize_live(
        [
            START,
            MIC,
            END,
            _managed("Starting app reachy_companion"),
            START,
            _logged("Live local speech start=2 prior_caption_turn=1"),
            _logged("Live input mode=group vad_starts=2 caption_turn=1 named=False"),
            _logged("Live delegation mode=group admission=no_fresh_name", "live.delegation"),
            _logged("Live tool name=nas result=error elapsed_ms=10", "live.delegation"),
            _logged("Tool call: nas_video_query filters=2", "tools.nas_video_query"),
            _logged("Tool call: go_to_sleep", "tools.go_to_sleep"),
            END,
            MIC,
            _logged("sleep quiesce: speaker quiet after 0.2s", "utils"),
            _managed("App stopped successfully"),
            _managed("Robot is asleep; leaving it limp in the sleep pose."),
            _managed("Starting app other_app"),
            START,
            MIC,
        ]
    )
    assert result["session_end_observed"] is True
    assert result["app_stop_observed"] is True
    assert [event["event"] for event in result["events"]] == [
        "local_speech",
        "input",
        "admission",
        "tool",
        "nas_lookup",
        "sleep_tool",
        "session_end",
        "speaker_quiet",
        "app_stopped",
        "sleep_pose_confirmed",
    ]
    assert result["events"][1]["named"] is False
    assert result["events"][3]["elapsed_ms"] == 10
    assert "private_voice_token" not in json.dumps(result)


def test_unknown_and_malformed_messages_never_escape():
    """Reject unknown fields, malformed messages, or text around a known marker."""
    result = status.summarize_live(
        [
            "not json SECRET",
            _row(["SECRET"]),
            _row("SECRET", "other.service"),
            START,
            _row("Live SDK microphone sending rate=SECRET"),
            _logged("Live input mode=SECRET vad_starts=1 caption_turn=1 named=False"),
            _logged("Live tool name=SECRET result=ok elapsed_ms=10", "live.delegation"),
            _logged("Live tool name=nas result=ok elapsed_ms=10 SECRET", "live.delegation"),
            _logged("SECRET Live SDK microphone sending rate=16000"),
            _logged("Live SDK microphone sending rate=16000", "other"),
            _logged("Live input mode=record vad_starts=1 caption_turn=1 named=False\nSECRET"),
            MIC,
        ]
    )
    assert [event["event"] for event in result["events"]] == ["microphone"]
    assert result["session_end_observed"] is False
    assert "SECRET" not in json.dumps(result)


def test_missing_start_and_event_limit():
    """An incomplete window makes no claim about a session that started earlier."""
    assert status.summarize_live([MIC, END]) == {"status": "start_not_observed", "events": []}
    result = status.summarize_live([START] + [MIC] * 205)
    assert len(result["events"]) == 200
    assert result["events_omitted"] == 5
    assert result["session_end_observed"] is False
