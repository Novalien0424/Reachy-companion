"""Read only the configured Reachy Mini's daemon and optional package identity."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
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


def package(host, user):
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
        input=REMOTE,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    remote = json.loads(result.stdout)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-package",
        action="store_true",
        help="compare installed code via trusted key-based SSH",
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
    if errors:
        report["unverified"] = errors
    print(json.dumps(report, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
