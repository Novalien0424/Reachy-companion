# Companion package

Follow the [project contract](../AGENTS.md). This app was scaffolded from
Pollen Robotics' Conversation App (D-001). Keep upstream changes easy to port.

Paths below are relative to `src/reachy_companion/`.

- `main.py` selects the backend. With `REACHY_LIVE_ENABLED=true`, start at
  `live/handler.py` and `live/behavior.py`. Only the Realtime fallback uses
  `openai_realtime.py` and `huggingface_realtime.py` for its conversation loop.
- `config.py` resolves the external instance and locked profile. The instance
  `persona.md` can override `profiles/_reachy_companion_locked_profile/profile.md`
  at the package root. Inspect the actual assembled instructions. The shipped
  profile also lists tools. See [adding a tool](../docs/adding-a-skill.md).
- Run tests from this directory. `tests/conftest.py` identifies upstream cases
  incompatible with the locked profile. Investigate new failures and skips.
