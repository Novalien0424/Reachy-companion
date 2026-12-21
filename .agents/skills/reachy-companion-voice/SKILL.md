---
name: reachy-companion-voice
description: Diagnose or change Reachy Companion's realtime turn-taking, barge-in, spoken persona, prompts and model-facing conversation tools.
---

# Reachy Companion voice and tools

Work from `reachy_companion/`. Modules below live in `src/reachy_companion/`. Check the selected backend first. The household Wireless app sets `REACHY_LIVE_ENABLED=true`. Unconfigured installations use Realtime.

## GPT-Live on Wireless

Trace one visit through `live/handler.py`, the WebRTC peer in `live/transport.py`, the action guard in `live/behavior.py`, and the actual SDK speaker in `console.py`. D-055 requires a fresh direct name in every Live mode. Trace both local PCM admission and delegation admission. Live controls timing inside the answer. Ordinary room speech must leave accepted work running. Test direct stop, partial words, bystander speech, playback progress and delayed tool results. Check bounded short-command recovery in `live/control_recovery.py` with the existing local VAD. Avoid retaining household audio. Check quiet acknowledgements, corrections, real speaker drain and explicit operator controls separately. Compare a synthetic turn before and after the on-device effects and check clipping. Keep the VoiceFX filter in `live/playback.py` independent of the SDK's stock wake and sleep sounds.

Review mode changes, authorization at execution, the advertised tool schema and Responses continuations in `live/delegation.py`. Check the household continuous video setting across modes and reconnects. A manual camera stop lasts for the visit and mute suspends transmission. Video frames never extend the idle timer. Without continuous sharing the solo grant expires after 120 seconds or on reconnect. Use `../docs/live.md` for controls, limitations and the charge model. Run `.venv/bin/python -m pytest -q tests/test_live*.py` offline. Use physical SDK media for authorized hardware trials, bound time and spend, and retain only non-sensitive measurements.

## Realtime fallback

The fallback event loop lives in `huggingface_realtime.py`.

### A missed name, unexpected answer or interruption

Trace one input item from speech onset through transcription, gate decision, response creation and actual speaker drain. Use synthetic utterances in tests and keep household transcripts private.

- `openai_realtime.py` configures transcription, VAD, audio resampling and session updates. Server VAD commits turns with `create_response=False`. The client decides when to reply via `_safe_response_create()`. Keep live updates serialized through `_apply_session_update()` and retire pending work on reconnect.
- In `huggingface_realtime.py`, answer and interruption eligibility are separate. Preserve the mode and interruption state captured at speech onset across overlapping items. Solo speculative pauses can resume. A committed interruption truncates the model's history to audio actually heard. Partial name detection and completed transcripts must not double-trigger.
- Group mode considers names and follow-ups. Record mode and active TV playback require a name or control phrase. Room modes allow one bounded continuation during hold-off. The group follow-up window accounts for actual playback end. Compare server `response.done` with `hanova/audio_drain.py` before changing timing. See D-050 in `../DECISIONS.md` for the bare-name pause case.

Exercise the affected sequence with fake events. Check reply count, late transcript handling and resume or truncation in `tests/test_conversation_modes.py`, `tests/test_solo_barge.py`, `tests/test_turn_holdoff.py` or `tests/test_followup_window.py`. Live microphone pickup and audible timing require in-room evidence.

### A persona, instruction or tool change

Inspect the assembled `_mode_instructions()`. `prompts.py` combines the locked profile, instance persona and runtime context. The instance `persona.md` can override packaged text. Keep the Taiwan Mandarin default, mode-specific rules and unclear-audio recovery consistent on startup, mode changes and reconnect.

For callable tools, use `../docs/adding-a-skill.md` with the current registry in `tools/core_tools.py`, `toolboxes.py` and `record_mode.py`. Match the module filename, `Tool.name` and profile entry. Check the active mode's allowlist and extras. Prefer an action in an existing family when it fits the tool budget (D-047).

Keep routing cues in descriptions and parameter constraints in schemas. Preserve confirmation and allowlist checks in code. Trace async results through `_deliver_tool_result()`, including `needs_response` and verbatim flags. Distinguish a queued operation from confirmed success in the spoken reply.

Run the relevant cases with `.venv/bin/python -m pytest -q` against `tests/test_prompts_hardening.py`, `tests/test_toolboxes.py` or the affected tests under `tests/tools/`. Check actual session exposure and the result delivered to the model for both success and failure.
