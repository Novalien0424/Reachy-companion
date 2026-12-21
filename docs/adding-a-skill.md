# Adding a Skill

Here a Skill means an application tool. For GPT-Live, follow the
[voice skill](../.agents/skills/reachy-companion-voice/SKILL.md) and check
the requested action, the schema exposed to the backend and the result
heard by the user. Prefer an existing tool family when it fits.

All paths below are relative to `reachy_companion/`.

## Step 1 — create `src/reachy_companion/tools/<name>.py`

**The filename is the contract.** The loader imports `reachy_companion.tools.<tool_name>`
where `<tool_name>` is the string listed in the profile
(`tools/core_tools.py:403`), then picks up every non-abstract `Tool` subclass
*defined in that module* (`core_tools.py:212-230`). So the file must be named after the
tool, and `Tool.name` must match the filename — otherwise the profile enables a name
the registry never produces.

Minimal complete skeleton (trimmed from `home_control.py`):

```python
"""One-line summary of what this Skill does. Filename == Tool.name."""

import os
import logging
from typing import Any, Dict

from reachy_companion.tools.core_tools import Tool, ToolDependencies

logger = logging.getLogger(__name__)


class MySkill(Tool):
    """Docstring: ruff lints this package under pydocstyle."""

    name = "my_skill"                              # == the filename, == the profile entry
    description = "What it does and when the model should call it."
    parameters_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {"target": {"type": "string", "description": "..."}},
        "required": ["target"],
    }
    # needs_response = False   # opt out of the spoken follow-up (see below)

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Run the Skill. Must not raise."""
        target = str(kwargs.get("target", ""))
        if not target:
            return {"ok": False, "error": "target is required"}
        api_key = (os.getenv("MY_SKILL_KEY") or "").strip()
        if not api_key:
            return {"ok": False, "error": "MY_SKILL_KEY is not set"}
        logger.info("Tool call: my_skill target=%s", target)
        return {"ok": True, "target": target}
```

The `Tool` ABC (`core_tools.py:62-93`) requires exactly `name`, `description`,
`parameters_schema` and `async __call__`. That is the whole surface.

## Step 2 — enable it in the locked profile

Add the tool name to `default_tools` in
`profiles/_reachy_companion_locked_profile/profile.md` (the app ships as a single
persona; `config.LOCKED_PROFILE` overrides `REACHY_MINI_CUSTOM_PROFILE`):

```toml
default_tools = [
  "camera",
  "play_emotion",
  "home_control",   # <- one line
]
```

Add the name to `CORE_TOOL_NAMES` in `toolboxes.py` for core tools.
Check mode exclusions and `tests/test_toolboxes.py`. Adding a tool to the
registry alone does not expose it in a Live session.

## Step 3 — check the advertised tools

For GPT-Live, inspect `live/delegation.py`. `LiveDelegation._available_spec`
filters tools and actions for mode, prerequisites, permissions and camera
state. `config()` adds session-specific tools and calls `live/tool_context.py`
to shorten descriptions. Keep the original schema and dynamic enums intact.
Use the description for routing and distinctions between related actions.
Keep consent, argument validation and access control at the execution boundary.

Test `LiveDelegation.config()["responses"]["tools"]` before and after mode
changes. Verify the delegated function call, result, continuation and final
effect. For the Realtime fallback check `get_tool_specs()` with the active
exclusions and the result delivered by `_deliver_tool_result()`.
Rebuild the registry in tests with `initialize_tools(force=True)`. New files
load on the next app startup.

## Rules the loader and the runtime enforce

- **Never raise — return an error.** Convention is `{"ok": False, "error": "..."}`, plus
  any field that helps the model self-correct (`home_control.py:91` echoes the known
  device list). A raised exception is caught by the dispatcher and turned into
  `{"error": "TypeError: ..."}` (`core_tools.py:518-521`) — a differently shaped payload
  with no `ok` key. Degrade, don't die.
- **`__init__` must never raise either.** Tools are instantiated at
  `core_tools.py:291`, *outside* the `try/except` that guards module loading
  (`:404-421`); an exception there propagates out of `initialize_tools()` and
  `main.py:360-364` exits the process. `home_control._entities()` is the worked example:
  a typo in the `HA_ENTITIES` JSON logs a warning and yields an empty allowlist instead
  of bricking startup with a `json.decoder` traceback.
- **Read env in `__init__` if you want it in the schema.** `main.py:179-189` loads the
  instance `.env` *before* `initialize_tools()` (`main.py:361`), so construction-time
  `os.getenv` is safe. `home_control` builds its `target` enum and description this way.
  This works because `Tool.spec()` reads `self.` (`core_tools.py:81-88`) — instance
  attributes shadow the class defaults, and nothing anywhere reads `type(tool).x`.
  A later env change needs an `initialize_tools(force=True)` rebuild.
- Keep blocking work off the conversation loop. Use an async client or
  `asyncio.to_thread` for unavoidable synchronous calls.
- `needs_response` governs Realtime confirmation. GPT-Live uses its own
  delegation and continuation path.

- **Names must be unique.** A duplicate `Tool.name` raises at registry build
  (`core_tools.py:300-305`).

## Verify it worked

Run the relevant tool tests, then the offline Live checks.

```sh
.venv/bin/python -m pytest -q tests/test_live_skill_matrix.py tests/test_live_delegation.py
.venv/bin/python -m pytest -q -s tests/test_live_tool_context.py
```

Use synthetic fixtures for a success, a near miss and a failed call. Verify
that denied requests have no side effects and that a queued action is
reported accurately. Compare the assembled context with the same fixtures.

## The other route: remote MCP tools

Realtime can discover tools from a remote MCP server. GPT-Live deliberately excludes arbitrary extra MCP tools.
`mcp_servers.py` discovers any HTTP(S) MCP endpoint declared in the environment at
startup and registers each of its tools through the persistent `EXTRA_TOOLS` seam
(`core_tools.py:111-124`), which survives every registry rebuild. Server aliases and
their env vars live in `mcp_servers.py:39` — currently
`NOTION_MCP_URL` / `NOTION_MCP_TOKEN`, documented in `.env.example`. Tool names are
namespaced by alias (`notion__search_pages`). Discovery is bounded and never raises:
an unreachable or unauthorized server is logged and skipped, and the app starts with
its local tools. Adding another server is a new tuple in `_SERVER_ENV` plus two env vars
— still no change to the conversational core.

## The ported HomeAssistant-Nova families (D-018)

Tools ported from the operator's `ha-actions` MCP server follow the additional
rules below. The home-network probe applies only to house-bound tools.
See `tests/test_hanova_integration.py` and the worked examples in
`src/reachy_companion/tools/drive_trash.py` for conventions 1 and 3
(per-tool gating, then the full arm/claim/complete lifecycle), and
`src/reachy_companion/tools/play_video.py` for convention 2 (per-tool gating,
then the three-way home verdict).

**1. Per-tool gating, per-family reporting.** Every ported tool declares its own
prerequisites in `settings.TOOL_PREREQS` and starts with
`settings.tool_status(self.name)`; a tool that is not configured returns
`settings.unavailable(reason)`, where *reason* is the name of the first missing
**config key** — never its value. Families aggregate their tools into one
tri-state startup line: `hanova family notion: disabled
(HANOVA_NOTION_TOKEN)` / `partial (2/4 tools ready; ...)` / `enabled`. The app
boots green with none of this configured. `stop_music` is the one documented
exemption: it has no prerequisites, because a robot that cannot be silenced by
voice is a safety defect.

**2. House-bound tools check the network, and the verdict is tri-state.**
Anything that needs Home Assistant or the NAS calls `await home_state()` from
`home_net.py` first and branches **all three** verdicts:

```python
verdict = await home_state()
if verdict == AWAY:
    return away_from_home()
if verdict != HOME:
    return home_unknown()      # status: home_status_unknown -- and do NO work
```

`AWAY` requires **positive off-home routing evidence**: the robot's own address
outside every network in `HANOVA_HOME_NETWORKS`. A failed connection to Home
Assistant is not that — it is what an outage looks like from inside the house —
and neither is a 401, a 5xx, an HTTP timeout or a VPN-shaped route. All of those
are `UNKNOWN`, which returns `home_status_unknown` and performs nothing: telling
the user they are out of their own house on that evidence is a lie, and doing the
house action anyway is worse. Cloud tools and music must **not** call it; a
needless probe is pure latency. `tests/test_hanova_integration.py` enforces both
directions and the exact three-way shape.

**3. Destructive tools are gated in code, and the authorisation is spent on
success.** A gated tool called without `confirm: true` resolves the action,
parks it in `hanova/confirm.py`'s `GATE` with a 90 s TTL **stamped with the
current session epoch**, and returns
`{"status": "needs_confirmation", "summary": "<the exact action, in full>"}`.
The confirming call carries only `confirm: true` — the action fields are
optional in the schema so the model cannot mis-hear them a second time — and it
executes the **parked** payload. `GATE.claim()` takes it in flight and returns a
`PendingAction` carrying an opaque **`claim_id`**; every mutator requires that
id, so a call can only spend, retry or cancel *the authorisation it actually
holds*. Then: `GATE.complete(name, claim_id)` on success **and on a terminal
failure** (an auth error, a refused recipient, a validation error — the approved
action cannot succeed as approved, so it must be read back afresh),
`GATE.release(name, claim_id)` only on a **transient** failure so the user can
say "try again", and `GATE.abort()` when they say no. Re-arming a slot whose
action is mid-execution is refused with `action_in_flight`. A new realtime
session mints a new epoch, so nothing armed in one conversation can be confirmed
in another. The gate is never a prompt instruction alone.

`email_send` is the strictest case. Its `summary` carries every recipient (To
and CC), the subject and the **entire normalized body, verbatim** — not a
preview, not a digest of one. The digest that follows the body is only an
integrity token appended after it, never a substitute for reading it: two
messages sharing an opening line produced indistinguishable confirmations while
the sent mail differed. A body longer than `gmail_smtp.MAX_BODY_CHARS` (500) is
refused with `body_too_long` rather than summarised, and the persona is
instructed to read the body out in full rather than condense it.

**4. Nothing personal reaches a log line or an error string.** Ported tools log
through `hanova/redact.py`: counts, lengths, salted digests, HTTP statuses,
durations. Never a query, title, subject, recipient, id, path or URL, and never
a raw API error body — Google, Notion, Drive and SMTP all echo the request back
inside theirs. A tool's user-facing `error` is a fixed, speakable sentence, not
the upstream message. A module that logs nothing but fixed strings and counts
may skip the helper, but only as a named entry with its reason in
`_REDACT_EXEMPT` in `tests/test_hanova_integration.py` — the exemption list is a
deliberate act someone has to write down, and a second test re-reads every
exempt module's log lines to keep the claim honest. (Scope note: this covers the
ported tool surface. The framework's own model-visible tool-result logging is
unchanged by D-018.)

Adding a tool to one of these families is still one file, one profile line and one `CORE_TOOL_NAMES` entry;
it just also needs an entry in `TOOL_PREREQS`, possibly a home check, redacted
logging, and — if it destroys anything — a `confirm` parameter and the
claim/complete two-branch body.

### One deployment assumption the code cannot check

NAS path containment (`nas.validate_cast_path`, `HANOVA_NAS_SUBPATH` /
`HANOVA_NAS_CAST_SUBPATH`) is a **client-side check on the normalized path
string**: it refuses `..`, absolute paths and anything that does not resolve
inside the configured subtree. It cannot see the server side, and `smbprotocol`
follows symlinks and reparse points wherever the SMB server resolves them. So
the two configured subpaths must contain **no symlink or reparse point that
leads out of the subtree** — otherwise a path this check accepts can still open
a file elsewhere on the share. Treat that as a property of the operator's NAS
layout, verified when the share is set up, not as something the robot enforces.
