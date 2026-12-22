---
name: reachy-companion-voice
description: Diagnose or change Reachy's GPT-Live or Realtime conversation, spoken commands, persona, video replies, turn timing, speech volume and tool routing.
---

# Reachy conversation

Check the selected backend and instance settings. The household uses
`REACHY_LIVE_ENABLED=true`. For the **Realtime fallback only**, use
[these notes](references/realtime.md). Paths below start in
`reachy_companion/src/reachy_companion/`.

## GPT-Live

Follow OpenAI's [Live prompting guide](https://developers.openai.com/api/docs/guides/live-prompting).
Describe the behavior and let Live choose the words. Keep **Backchannel
policy**, **Interruption policy** and **Delegation policy** distinct.
Fix intent mistakes with context, tool descriptions or results. Avoid
phrase lists, canned greetings and a second intent router.

- Inspect `LiveHandler._settings()`, `live/behavior.py` and the instructions
  appended on camera and mode changes. Keep Taiwan Mandarin, humor and
  conversational callbacks. Give a fresh, brief welcome once per visit
  when enabled and unmuted outside Record. A reconnect is the same visit.
- In Solo, GPT-Live decides when to answer and use tools. Any speaker can
  issue commands without a name, including during playback. A standalone
  STOP from anyone cancels locally. Group requires a name anywhere in each
  request, including STOP. Live judges direct address versus a mention.
  Keep phrase-based intent rules out of the guard. Record listens quietly. Active TV, music or a job
  can suppress ordinary Solo replies. Speaker cues can be misheard.
  Check
  [current permissions](../../../docs/live.md) before changing commands.
  A name alone can get an idle acknowledgment. Let a continuing caller finish.
  Distinguish a correction from a bystander's comment. Local speech detection
  must never cancel playback or work. Preserve operator stop and camera revocation.
- Keep ordinary chat and shared video on Live. Load relevant memory on request.
  Check [delegation](https://developers.openai.com/api/docs/guides/live-delegation)
  in `live/delegation.py` and the actual descriptions in `live/tool_context.py`.
  Keep validation, permission, confirmation and duplicate protection in code.
  Trace a call through its result and the spoken answer. A queued job can still fail.
- Follow [session events](https://developers.openai.com/api/docs/guides/live-conversations)
  in `live/transport.py` through captions, action admission, generated PCM,
  `_conversation_allowed()`, `_may_speak()` and `console.py::LocalStream`.
  Captions can be late, partial or absent. A transcript does
  not establish playback. For volume, compare matched audio through
  `live/playback.py` and `live/leveler.py` for loudness, peaks, clipped samples
  and first output. SDK wake and sleep sounds have a separate path.

## Verify

From `reachy_companion/`, run the affected checks. The second command reports
serialized UTF-8 sizes for synthetic sessions. Compare like configurations
and keep private prompts out of reports. Bytes and token counts differ.

```sh
.venv/bin/python -m pytest -q tests/test_live*.py
.venv/bin/python -m pytest -q -s tests/test_live_tool_context.py
node --test tests/live_camera_ui.test.mjs
```

Use [the conversation audit](../../../docs/live-tests.md) for comparison.
For authorized model trials, replay the same spoken cases, voice, tools and
video. Vary one factor. Include a miss, a bystander, a correction and a
failed tool. Count outcomes and measure end of speech to first playback,
including early speech separately. Use synthetic inputs and stub side effects.
Leave active visits alone. Keep only non-sensitive diagnostics. Report which
parts still need an in-room check.
