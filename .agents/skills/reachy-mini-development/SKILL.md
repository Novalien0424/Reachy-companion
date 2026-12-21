---
name: reachy-mini-development
description: Develop or debug Reachy Companion hardware integration, motion, tracking, media or wake and sleep behavior. Compare upstream Reachy Mini SDK and Conversation App changes for this fork.
---

# Work on the robot integration

Look for the capability in Pollen's SDK first, then its Conversation App. Keep adaptations in the fork. The gitignored `reference/reachy_mini` and `reference/reachy_mini_conversation_app` clones are read-only snapshots. Check their revisions before using them as evidence of current behavior. When absent or stale, use official tagged source.

For the spoken greeting, voice level, conversational video or a missed sleep command, start with the [voice skill](../reachy-companion-voice/SKILL.md). Distinguish a generated greeting from the SDK's motion sounds. Confirm sleep with the pose or daemon evidence. An idle app slot alone is inconclusive.

## Find the owner

Paths below are in `reachy_companion/src/reachy_companion/`.

- **Managed app.** [Pollen's app contract](https://huggingface.co/docs/reachy_mini/en/SDK/apps) supplies the connected robot and stop event to `main.py::ReachyCompanion.run`. Preserve the `reachy_mini_apps` entry point and module launch path. The standalone branch constructs its own client.
- **Motion.** Use `moves.py::MovementManager` and `dance_emotion_moves.py` to compose motion with daemon tracking and speech. For manual head control, pair `suspend_head_tracking(owner)` and `restore_head_tracking(owner)` even on cancellation. A second writer can fight tracking or undo speech holds. See the [Python SDK](https://huggingface.co/docs/reachy_mini/en/SDK/python-sdk).
- **Media.** `console.py::LocalStream` owns recording and playback through the SDK. `tools/camera.py` requests a JPEG for an explicit picture. Keep recognition frames and face signatures local per `docs/PRD.md`. [Media architecture](https://huggingface.co/docs/reachy_mini/en/SDK/media-architecture) distinguishes on-device IPC and audio from remote WebRTC. Avoid opening a competing hardware stream.
- **Sleep.** Trace `app_lifecycle.py` and the sleep callback in `main.py`. Quiesce input and let the farewell drain, stop wobble and motion without a neutral reset, then park and finish shutdown. A missing stop response can mean shutdown already began. The [web and mobile lifecycle contract](https://huggingface.co/docs/reachy_mini/en/SDK/lifecycle-contract) describes different clients.

## Check compatibility

Use [SDK releases](https://github.com/pollen-robotics/reachy_mini/releases) and [Conversation App releases](https://github.com/pollen-robotics/reachy_mini_conversation_app/releases) for upstream changes. Compare with the live daemon, the app's dependency floor in `pyproject.toml`, and the dev environment separately. As of 2026-12-20 the robot and dev SDK were 1.13.0.

- [SDK 1.16.0](https://github.com/pollen-robotics/reachy_mini/releases/tag/v1.16.0) adds reconnection after a dropped socket. An in-flight move may still fail and motor state can change after restart. Avoid assuming recovery on 1.13 or replaying old motion.
- [Conversation App 1.3.1](https://github.com/pollen-robotics/reachy_mini_conversation_app/releases/tag/v1.3.1) changed gesture loading around microphone startup and custom MCP configuration. Check for the equivalent path in the fork before porting a fix.

For motion and shutdown, select from `tests/test_moves.py`, `tests/test_app_lifecycle.py` and `tests/test_main.py` with `.venv/bin/python -m pytest -q` from `reachy_companion/`. For an SDK connection check, run `.venv/bin/reachy-mini-daemon --mockup-sim --no-media --fastapi-port 8001` locally and `.venv/bin/python ../scripts/smoke_sdk.py` from a second terminal there. The smoke client is localhost-only. Simulation verifies protocol and pose shape. Physical movement, microphone pickup and speaker timing need separate in-room evidence.
