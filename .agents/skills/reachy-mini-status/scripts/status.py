"""Read-only Reachy Mini status, optional package identity and Live visit evidence."""

import argparse
import hashlib
import inspect
import json
import re
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "companion_backend"))
from backend.config import load_settings  # noqa: E402

APP = "reachy_companion"
PROJECT = ROOT / APP
# Read distribution metadata and package code only. Importing the app loads instance configuration.
REMOTE = """
import hashlib, importlib.metadata as md, json
app = md.distribution("reachy_companion")
archive = json.loads(app.read_text("direct_url.json") or "{}").get("archive_info", {})
print(json.dumps({
    "version": app.version,
    "sdk": md.version("reachy-mini"),
    "entry": [p.value for p in app.entry_points if p.group == "reachy_mini_apps" and p.name == "reachy_companion"],
    "wheel": archive.get("hashes", {}).get("sha256"),
    "modules": {str(p): hashlib.sha256(p.locate().read_bytes()).hexdigest()
                for p in app.files if p.parts[0] == "reachy_companion" and p.suffix == ".py"}
}))
"""


def get(host, route):
    """Use direct HTTP even on Macs where Python lacks local network access."""
    result = subprocess.run(
        [
            "curl",
            "-qfs",
            "--noproxy",
            "*",
            "--max-time",
            "6",
            "--max-filesize",
            "1048576",
            "-w",
            "\n%{http_code}",
            f"http://{host}:8000/api/{route}",
        ],
        capture_output=True,
        timeout=8,
        check=True,
    )
    body, _, code = result.stdout.rpartition(b"\n")
    if code != b"200":
        raise ValueError("unexpected HTTP response")
    return json.loads(body)


def token(value):
    """Never copy free text such as server errors or command output into reports."""
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.+-]{1,64}", value):
        raise ValueError("unexpected field")
    return value


def is_companion(value):
    return token(value) == APP


def daemon(data):
    if data["type"] != "daemon_status":
        raise ValueError("unexpected daemon")
    result = {"state": token(data["state"]), "version": token(data["version"])}
    for key in ("wireless_version", "simulation_enabled", "mockup_sim_enabled"):
        result[key] = data.get(key) if isinstance(data.get(key), bool) else None
    return result


def installed(data):
    if not isinstance(data, list):
        raise ValueError("unexpected inventory")
    return any(is_companion(item["name"]) for item in data)


def startup(data):
    return data["startup_app"] is not None and is_companion(data["startup_app"])


def current(data):
    if data is None:
        return None
    return {
        "app": APP if is_companion(data["info"]["name"]) else "other",
        "state": token(data["state"]),
    }


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trusted_ssh(host, user, script):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", user):
        raise ValueError("missing SSH user")
    result = subprocess.run(
        [
            "ssh",
            "-F",
            "/dev/null",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "UpdateHostKeys=no",
            "-o",
            "ConnectTimeout=5",
            "-l",
            user,
            host,
            "/venvs/apps_venv/bin/python -I -B -",
        ],
        input=script,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    return json.loads(result.stdout)


def package(host, user):
    remote = trusted_ssh(host, user, REMOTE)
    project = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]
    local = {
        str(p.relative_to(PROJECT / "src")): digest(p)
        for p in (PROJECT / "src" / APP).rglob("*.py")
    }
    wheels = list((PROJECT / "dist").glob(f"{APP}-{project['version']}-*.whl"))
    return {
        "installed": token(remote["version"]),
        "checkout": project["version"],
        "sdk": token(remote["sdk"]),
        "entry_point_matches": remote["entry"]
        == [project["entry-points"]["reachy_mini_apps"][APP]],
        "checkout_python_files": len(local),
        "python_sources_match": bool(local) and local == remote["modules"],
        "local_wheel_matches": any(digest(p) == remote["wheel"] for p in wheels)
        if wheels and remote["wheel"]
        else None,
    }


def summarize_live(rows):
    """Extract only typed events from known managed-app logger templates."""
    number = r"[0-9]{1,10}"
    flag = r"True|False"
    mode = r"one_on_one|group|record"
    tools = (
        "camera|look_around|play_emotion|dance|head|face|memory|home_control|music|"
        "pollen_robotics_reachy_mini_search_tool__search_web|"
        "pollen_robotics_reachy_mini_time_tool__get_time|set_conversation_mode|"
        "summarize_conversation|go_to_sleep|youtube|nas|draw_picture|drive|recall|media_task|unavailable"
    )
    outcome = r"blocked|error|sleeping_soon|in_progress|queued|already_submitted|ok|returned"
    patterns = {
        "live.handler": (
            ("microphone", rf"Live SDK microphone sending rate=(?P<rate>{number})"),
            ("local_speech", rf"Live local speech start=(?P<count>{number}) prior_caption_turn=(?P<caption_turn>{number})"),
            ("input", rf"Live input mode=(?P<mode>{mode}) vad_starts=(?P<vad_starts>{number}) caption_turn=(?P<caption_turn>{number}) named=(?P<named>{flag})"),
            ("speech", rf"Live speech start=(?P<count>{number}) vad_starts=(?P<vad_starts>{number}) caption_turn=(?P<caption_turn>{number})"),
            ("greeting", r"Live wake greeting reached playback"),
            ("first_audio", rf"Live first audio after latest input ms=(?P<elapsed_ms>{number})"),
            ("action_request", rf"Live action request vad_starts=(?P<vad_starts>{number}) caption_turn=(?P<caption_turn>{number})"),
            ("recovered_control", rf"Live recovered (?P<action>pause|resume|skip|stop) confirmed=(?P<confirmed>{flag})"),
            ("playback_stop", rf"Live (?:named )?playback stop confirmed=(?P<confirmed>{flag})"),
            ("farewell", rf"Live farewell voiced=(?P<voiced>{flag}) drained=(?P<drained>{flag}) wait_ms=(?P<wait_ms>{number})"),
            ("conversation_totals", rf"Live conversation vad_starts=(?P<vad_starts>{number}) caption_turns=(?P<caption_turns>{number}) caption_fragments=(?P<caption_fragments>{number}) name_holds=(?P<name_holds>{number}) named_requests=(?P<named_requests>{number}) speech_starts=(?P<speech_starts>{number})"),
            ("session_end", rf"Live closed final=(?P<final>{flag}) seconds=(?P<seconds>{number}(?:\.[0-9]{{1,18}})?) mic=(?P<mic>{number}) received=(?P<received>{number}) voiced=(?P<voiced>{number}) frames=(?P<frames>{number}) video_packets=(?P<video_packets>{number})"),
        ),
        "live.delegation": (
            ("admission", rf"Live delegation mode=(?P<mode>{mode}) admission=(?P<admission>accepted|no_fresh_name|blocked)"),
            ("nas_action", r"Live NAS action=(?P<action>list|play|skip)"),
            ("tool", rf"Live tool name=(?P<tool>{tools}) result=(?P<result>{outcome}) elapsed_ms=(?P<elapsed_ms>{number})"),
            ("tool_continuation", r"Live tool continuation sent"),
            ("tool_execution_failed", r"Live tool execution failed"),
            ("tool_delivery_uncertain", r"Live tool result could not be delivered; outcome may be uncertain"),
        ),
        "tools.go_to_sleep": (("sleep_tool", r"Tool call: go_to_sleep"),),
        "tools.nas_video_query": (("nas_lookup", r"Tool call: nas_video_query filters=(?P<filters>[0-5])"),),
        "utils": (
            ("microphone_muted", r"sleep quiesce: microphone muted"),
            ("sleep_requested", r"Going to sleep before stopping conversation app\."),
            ("idle_sleep", rf"No activity for (?P<minutes>{number}\.[0-9]) minutes; going to sleep\."),
            ("speaker_quiet", rf"sleep quiesce: speaker quiet after (?P<seconds>{number}\.[0-9])s"),
            ("speaker_drain_timeout", rf"sleep quiesce: drain cap reached after (?P<seconds>{number}\.[0-9])s with audio still playing"),
            ("app_shutdown_started", r"App stop event detected, shutting down\.\.\."),
            ("app_shutdown_complete", r"Shutdown complete\."),
        ),
    }
    patterns["main"] = patterns["utils"]
    patterns["app_lifecycle"] = patterns["utils"]
    runner = re.compile(r"reachy_mini\.apps\.manager\.runner - (?:INFO|WARNING|ERROR) - ")
    source = re.compile(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2},[0-9]{3} "
        r"(?:DEBUG|INFO|WARNING|ERROR) reachy_companion\.([a-z_.]+):[0-9]{1,6} \| "
    )
    start = re.compile(r"Live session started: gpt-live-1\.2 voice=[a-zA-Z0-9_-]{1,32}")
    report = {"status": "start_not_observed", "events": []}
    active = False
    companion = None
    for row in rows:
        try:
            entry = json.loads(row)
            if not isinstance(entry, dict) or entry.get("_SYSTEMD_UNIT") != "reachy-mini-daemon.service":
                continue
            message = entry.get("MESSAGE")
            timestamp = entry.get("__REALTIME_TIMESTAMP")
            if not isinstance(message, str) or not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{16}", timestamp):
                continue
            when = datetime.fromtimestamp(int(timestamp) / 1_000_000, timezone.utc).isoformat(timespec="milliseconds")
        except (ValueError, TypeError, OverflowError, OSError):
            continue
        outer = runner.match(message)
        if not outer:
            continue
        message = message[outer.end():]
        if message.startswith("Starting app "):
            companion = message == "Starting app reachy_companion"
            active = False
            continue
        if companion is False:
            continue
        inner = source.match(message)
        event = None
        if inner:
            logger = inner[1]
            message = message[inner.end():]
            if logger == "live.handler" and start.fullmatch(message):
                report = {
                    "status": "start_observed",
                    "started_at": when,
                    "session_end_observed": False,
                    "app_stop_observed": False,
                    "events_omitted": 0,
                    "events": [],
                }
                active = True
                continue
            if active and (not report["session_end_observed"] or logger in ("utils", "main", "app_lifecycle")):
                for kind, pattern in patterns.get(logger, ()):
                    if match := re.fullmatch(pattern, message):
                        event = {"event": kind}
                        for key, value in match.groupdict().items():
                            if value in ("True", "False"):
                                event[key] = value == "True"
                            elif re.fullmatch(number, value):
                                event[key] = int(value)
                            elif re.fullmatch(r"[0-9]+\.[0-9]+", value):
                                event[key] = float(value)
                            else:
                                event[key] = value
                        break
        elif active and message == "Stopping app reachy_companion":
            event = {"event": "app_stop_requested"}
        elif active and message in ("App reachy_companion finished", "App stopped successfully"):
            event = {"event": "app_stopped"}
            report["app_stop_observed"] = True
            active = False
        elif (
            message == "Robot is asleep; leaving it limp in the sleep pose."
            and report.get("app_stop_observed")
            and report["events"][-1]["event"] == "app_stopped"
            and 0 <= (datetime.fromisoformat(when) - datetime.fromisoformat(report["events"][-1]["at"])).total_seconds() <= 5
        ):
            event = {"event": "sleep_pose_confirmed"}
        if event:
            if event["event"] == "session_end":
                report["session_end_observed"] = True
            if len(report["events"]) == 200:
                report["events"].pop(0)
                report["events_omitted"] += 1
            report["events"].append({"at": when, **event})
    return report


def last_live(host, user):
    """Run the journal extraction on the robot, returning only its typed summary."""
    remote = "import json, re, subprocess\nfrom datetime import datetime, timezone\n"
    remote += inspect.getsource(summarize_live)
    remote += """
rows = subprocess.run(
    ["journalctl", "-u", "reachy-mini-daemon", "--since=-24h", "-n", "6000",
     "--no-pager", "-q", "-o", "json", "--output-fields=MESSAGE,__REALTIME_TIMESTAMP,_SYSTEMD_UNIT"],
    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12, check=True,
).stdout.splitlines()
report = summarize_live(rows)
report["journal_row_limit_reached"] = len(rows) >= 6000
print(json.dumps(report))
"""
    return trusted_ssh(host, user, remote)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-package",
        action="store_true",
        help="compare installed code via trusted key-based SSH",
    )
    parser.add_argument(
        "--last-live",
        action="store_true",
        help="read a bounded, transcript-free summary of the latest managed Live session via SSH",
    )
    args = parser.parse_args()
    settings = load_settings()
    host = settings.reachy_host.strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host):
        parser.error(
            "Set REACHY_HOST to the robot hostname or IPv4 address in the repo .env"
        )
    report = {}
    errors = {}

    def check(key, operation):
        try:
            report[key] = operation()
        except subprocess.CalledProcessError as exc:
            errors[key] = f"{exc.cmd[0]} exit {exc.returncode}"
        except (
            OSError,
            subprocess.TimeoutExpired,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ) as exc:
            errors[key] = type(exc).__name__

    check("daemon", lambda: daemon(get(host, "daemon/status")))
    if "daemon" in report:
        check(
            "installed", lambda: installed(get(host, "apps/list-available/installed"))
        )
        check("startup", lambda: startup(get(host, "apps/startup-app")))
        check("current", lambda: current(get(host, "apps/current-app-status")))
        if args.verify_package and report.get("installed"):
            check("package", lambda: package(host, settings.reachy_ssh_user))
    if args.last_live:
        check("last_live", lambda: last_live(host, settings.reachy_ssh_user))
    if errors:
        report["unverified"] = errors
    print(json.dumps(report, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
