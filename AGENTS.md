# Reachy Companion

Start with `git status --short --branch` and the latest entry in
[session-handoff.md](session-handoff.md). For current evidence and next steps,
read the top of [progress.md](progress.md) and its **Next action** section.
Look up individual IDs in `DECISIONS.md` and `feature_list.json` as needed.
[The PRD](docs/PRD.md) owns product behavior, acceptance demos and privacy limits.

## Find the right path

The household robot uses GPT-Live. Check the selected backend and instance
settings before diagnosing a turn. Load the relevant project skill.

- [Voice and tools](.agents/skills/reachy-companion-voice/SKILL.md) covers prompts, greetings, modes, interruptions, video conversation, latency and speech levels.
- [Robot integration](.agents/skills/reachy-mini-development/SKILL.md) covers motion, tracking, physical media and lifecycle.
- [Read-only status](.agents/skills/reachy-mini-status/SKILL.md) checks the managed app and installed build.
- [Release](.agents/skills/reachy-companion-release/SKILL.md) covers authorized installs, rollback and app control.

## Reuse first

For robot-facing work, inspect the official SDK, then the Conversation App
in the read-only `reference/` clones or corresponding official source.
Reuse their camera, audio I/O, tracking, smoothing, motion arbitration and
animations. Keep model integration, conversational behavior and tool routing
in this fork. Verify the relevant upstream interface before adapting it.

## Verify the change

Reproduce the issue and check the observable result. From `reachy_companion/`
run the affected tests with `.venv/bin/python -m pytest -q`. For broad changes,
run the full suite, `.venv/bin/ruff check .` and `.venv/bin/mypy`.
Keep a person's live test undisturbed. Separate offline evidence, model
behavior and physical observations. Record any missing evidence.

Check the PRD's privacy limits before extending recognition or memory.
Keep secrets, host details, household data and raw conversations out of
commits and reports. Preserve unrelated edits. Avoid broad process kills
or cleanup outside the task. New or upgraded major dependencies need
approval. Deploy only the app within the requested scope.
Daemon changes require separate authorization and the official updater.

For changed behavior or rules, update the relevant decision, feature evidence,
progress and handoff. Keep historical results dated. Remove temporary test
artifacts you created and check the final working tree.
