---
name: reachy-reuse-first
description: Check the official Reachy Mini SDK and Conversation App before changing robot hardware integration or porting upstream features.
---

# Reachy Reuse First

Follow [Reuse first](../../../AGENTS.md#reuse-first) and the
[robot integration skill](../../../.agents/skills/reachy-mini-development/SKILL.md).

## Before writing code

- **Name the module.** Name the official module you are reusing or adapting
  (its path in `reference/`), or record in the task file why nothing exists.
- **Trace every call.** Every SDK or app call in our code traces to a
  signature in the research notes or to a direct read of the cloned source.
- If a clone is absent or stale, verify the matching official source.
  Report any interface you cannot verify and continue independent work.

## What the failure looks like

It usually arrives as reasonable prose:
- a "fallback in case the official app is insufficient";
- a smoothing or arbitration layer that "is genuinely ours" (the official app
  already ships layered motion and speech-reactive movement);
- a "small" new emotion animation;
- skipping inspection under a deadline. Running the official app is the
  fastest spike there is.

**Signs in code:**
- a filter or smoother class for head or gaze motion;
- a keyframe player or a motion arbiter;
- an emotion authored from scratch.

When you see one of these: remove that code, run the ladder, and spike the
official app.

## Research: clone, survey, refresh

`reference/` is gitignored and holds full clones. They are not shallow or
blobless, because history is how upstream changes are traced:

```sh
git clone https://github.com/pollen-robotics/reachy_mini reference/reachy_mini
git clone https://github.com/pollen-robotics/reachy_mini_conversation_app reference/reachy_mini_conversation_app
```

**The notes:**
- **Files:** `docs/research-reachy-sdk.md` and
  `docs/research-conversation-app.md`. Each title records the commit it maps.
- **Content, per subsystem:**
  - verified entry points with `file:line`;
  - what is reusable for each POC feature;
  - the gaps against the POC's requirements.
- **Rules:** the notes are a map, not a mirror. Research from the cloned
  source, not from web summaries, because API signatures come from code.

**Survey** a subsystem not yet mapped:
- **Who:** one Opus subagent per repo. The main session reviews the reports
  and merges them into the notes.
- **SDK scope:**
  - robot connection, robot state, app lifecycle;
  - camera, mic and speaker;
  - face and head tracking;
  - motion.
- **Conversation App scope:**
  - realtime integration, turn handling, tool calling;
  - audio and camera;
  - face tracking;
  - emotion moves, speech-reactive movement, movement arbitration.

**Refresh** when upstream has moved:
1. Compare with the official release in a separate checkout. Preserve
   existing read-only reference clones.
2. Run `git log --oneline <note's commit>..HEAD` and
   `git diff <note's commit> HEAD -- <paths we touch>`.
3. Classify each relevant change:
   - **client library:** we can take it by bumping our dependency;
   - **daemon:** we cannot, because deploys are app-only.
4. Record the change in the note's dated `## Upstream changes since baseline`
   section.
5. Update the `Delta-refreshed … to <sha>` line under the note's title.

Stop at the map; deep-dive per task later.
