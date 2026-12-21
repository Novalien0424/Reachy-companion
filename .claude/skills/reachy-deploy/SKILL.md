---
name: reachy-deploy
description: Release, roll back or control the managed Reachy Companion app. Verify an installation, instance or authorized physical test on Wireless.
---

# Reachy deployment

Use the [shared release procedure](../../../.agents/skills/reachy-companion-release/SKILL.md).
For read-only checks use [status](../../../.agents/skills/reachy-mini-status/SKILL.md).
Read `REACHY_HOST` and `REACHY_SSH_USER` from the ignored root `.env` at runtime.
Use trusted SSH. Windows setup and `REACHY_HOSTKEY` are in [windows.md](windows.md).
Keep connection details and credentials private.

## Protect the current visit

The legacy `scripts/deploy.sh` can stop **any** current app and leaves it
stopped. Use the shared procedure to preserve the active app, startup
selection and operator's test. A stop timeout can occur during normal exit.
Check the app state again. Only a confirmed persistent `stopping` state
falls under the narrow D-038 recovery procedure in `DECISIONS.md`.
Record any such intervention. No system packages, reboots, process kills
or persistent jobs.

## Instance and rollback

Back up the effective instance and any legacy package state privately on
the robot. Protect `.env`, `persona.md`, memory, people, faces, snapshots,
`pending_sleep_summary.json`, `google-oauth.json`, `google-workspace-mcp/`,
`nas-video-index.json` and its previous copy. Check the backup before
replacement. Temporary storage can vanish on reboot. Restore only missing
or damaged files with their original permissions. Roll back using the
verified prior wheel, retaining newer instance data.

Compare the instance persona with `scripts/persona_sync.sh status` only
when its default path applies. A push overwrites the operator's copy.
Changing the prompt builder requires a new wheel.

## Test the right surface

Follow the [voice skill](../../../.agents/skills/reachy-companion-voice/SKILL.md).
`qa_replay.py` and `name_latency_bench.py` target Realtime.
`live_case.sh` may stop the app, mute the microphone and inject text.
`device_check.sh` can operate actual devices. None proves GPT-Live heard
a spoken request. For NAS inventory use a read-only listing. Check accepted
work, tool completion, audible playback and the physical state separately.
