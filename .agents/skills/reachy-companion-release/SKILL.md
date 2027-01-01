---
name: reachy-companion-release
description: Prepare, deploy, roll back or control the managed reachy_companion app on the household Wireless robot. Use for app releases and lifecycle changes, including start, stop and restart.
---

# Release the Companion app

Keep release preparation local until the request includes deployment. Check the intended version in `reachy_companion/pyproject.toml`. Build from `reachy_companion/` with `uv build --wheel .` and identify the artifact by version and SHA-256. Verify that the wheel includes the locked profile, static files and `reachy_companion.main:ReachyCompanion` entry point. Exclude secrets and household state.

For a live operation, use [the status helper](../reachy-mini-status/SKILL.md) to identify the physical target, current app, startup selection and previous package. The [daemon](https://huggingface.co/docs/reachy_mini/en/SDK/apps) owns the app slot. Preserve unrelated sessions and the original stopped/running state unless the requested outcome changes them.

Leave an active household test alone. For a voice release, follow the [voice checks](../reachy-companion-voice/SKILL.md). Verify the installed handler loads the intended mode, persona and camera preference. The instance selects the startup mode independently of the package default and daemon startup app. Realtime text injection cannot verify a GPT-Live voice turn.

## App replacement

- `DECISIONS.md` D-009 scopes installs to `/venvs/apps_venv`. Compare the wheel's SDK requirement with the actual daemon and shared SDK. If incompatible, report the conflict. A daemon change is a separate operation via the official updater. D-033 documented a one-time upgrade. [SDK 1.16's automatic refresh](https://github.com/pollen-robotics/reachy_mini/releases/tag/v1.16.0) targets the official Conversation App, a different distribution.
- Retain a verified previous wheel for rollback and back up instance data privately before replacement. D-035 supersedes the original storage layout. Check `config.resolve_instance_path` for the `~/.config/reachy_companion` default, `REACHY_COMPANION_INSTANCE_PATH` override and legacy fallback inside the package. A reinstall can wipe that fallback. Preserve the operator's persona, credentials, people, faces and memory. Avoid restoring stale data over the external directory.
- Use trusted SSH and a private staging directory. Verify the transferred wheel hash. Inspect the dependency plan for changes to the shared SDK or other apps before stopping Companion. The repo's two-step install uses `/venvs/apps_venv/bin/python -m pip install --force-reinstall --no-deps "$wheel"` followed by `/venvs/apps_venv/bin/python -m pip install "$wheel"`. Avoid a forced dependency reinstall. Check for new dependency conflicts and SDK drift.
- Verify the installed entry point, version and wheel digest. After a change to the Live transport, run `/venvs/apps_venv/bin/python -m reachy_companion.live.probe` with the app stopped: it opens one silent session and must exit 0 (D-069). The robot's GStreamer differs from a development machine's, so local tests cannot stand in for it. If replacement fails, use the retained artifact to recover the previous version within the authorized scope. Report any unresolved dependency or instance drift. Never hide a failed install by changing the daemon.

## App lifecycle

Use the robot's [REST API](https://huggingface.co/docs/reachy_mini/en/API/rest-api) on port 8000. Check the live schema for version differences. For a requested start prefer `POST /api/apps/start-app/reachy_companion/no-evict`. A busy slot can belong to a remote session. Check `GET /api/apps/current-app-status` immediately before `POST /api/apps/stop-current-app` or `POST /api/apps/restart-current-app` since these affect whichever app is active. Proceed only for Companion.

Verify the resulting app identity and state with a bounded status check. A dropped stop response may accompany normal exit. Check before retrying. Startup selection is independent of a one-time start. Separate installation evidence from a running process and from a successful conversation.
