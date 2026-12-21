#!/usr/bin/env python3
"""Open the running robot's Live settings through a loopback-only SSH tunnel."""

from __future__ import annotations
import sys
import json
import time
import argparse
import subprocess
import webbrowser
import urllib.request
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "companion_backend"))
from backend.config import load_settings  # noqa: E402


def main() -> None:
    """Forward the UI alone. Never start an app, microphone or camera."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the tunnel and exit without opening a browser.",
    )
    args = parser.parse_args()
    config = load_settings()
    if not config.reachy_host or not config.reachy_ssh_user:
        raise SystemExit("Set REACHY_HOST and REACHY_SSH_USER in the repo .env.")
    url = "http://127.0.0.1:17860"
    command = [
        "ssh",
        "-NT",
        "-F",
        "/dev/null",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=5",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-L",
        "127.0.0.1:17860:127.0.0.1:7860",
        "-l",
        config.reachy_ssh_user,
        "--",
        config.reachy_host,
    ]
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with subprocess.Popen(command, stderr=subprocess.DEVNULL) as tunnel:
        try:
            for _ in range(20):
                time.sleep(0.25)
                if tunnel.poll() is not None:
                    raise SystemExit(
                        "SSH tunnel failed. Check robot access and whether port 17860 is already in use."
                    )
                try:
                    with client.open(url + "/live/status", timeout=1) as response:
                        status = json.load(response)
                except (OSError, ValueError):
                    continue
                if (
                    status.get("model") == "gpt-live-1.2"
                    and status.get("pin_required") is False
                ):
                    break
            else:
                raise SystemExit(
                    "Start Reachy Companion on the robot and wait for Live settings to load."
                )
            if args.check:
                print("Live settings reached over SSH.")
                return
            print(
                f"Open {url} and keep this window open. Press Ctrl+C to close the tunnel."
            )
            webbrowser.open(url)
            tunnel.wait()
        except KeyboardInterrupt:
            pass
        finally:
            tunnel.terminate()


if __name__ == "__main__":
    main()
