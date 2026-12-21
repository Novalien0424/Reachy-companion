# Realtime fallback

Use when `REACHY_LIVE_ENABLED` is off. Commands run from `reachy_companion/`.
This backend has its own transcript, VAD and response protocol.

- Trace the assembled `_mode_instructions()`, `prompts.py`, the locked
  profile and instance persona. Give each rule one owner. Per-response
  instructions replace the session instructions for that response.
- `openai_realtime.py` configures transcription, VAD, resampling and
  serialized session updates. With `create_response=False`, the client
  decides when to call `_safe_response_create()`.
- In `huggingface_realtime.py`, preserve mode and interruption eligibility at
  speech onset. Trace partial and completed transcripts through a single
  decision. Check speculative pause and resume in Solo, name and follow-up
  handling in Group, hold-off and TV controls. On interruption, truncate
  history to audio heard. Compare `response.done` with `hanova/audio_drain.py`.
- Check tool exposure using `toolboxes.py` and `record_mode.py`. Trace
  `_deliver_tool_result()`, `needs_response` and exact read-back. For sleep,
  wait for the farewell and speaker drain before parking.
- Exercise the affected events with `.venv/bin/python -m pytest -q` and the
  relevant tests in `tests/test_conversation_modes.py`, `test_solo_barge.py`,
  `test_turn_holdoff.py`, `test_followup_window.py`, `test_toolboxes.py` or
  `test_prompts_hardening.py`. Realtime text replay can test tool selection.
  Verify audible behavior separately with spoken input.
