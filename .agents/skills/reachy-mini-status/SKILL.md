---
name: reachy-mini-status
description: Check whether the house Reachy Mini is reachable, which app the daemon manages or runs, and whether the installed Companion matches this checkout. Read-only diagnostics.
---

# Check the Wireless robot

From the repo root, use Python 3.11+ with curl. Omit the flag for HTTP-only checks. Include it for deployment identity using the existing SSH key and known host.

```sh
python3 .agents/skills/reachy-mini-status/scripts/status.py --verify-package
```

Add `--last-live` to read the latest managed GPT-Live visit through the same trusted SSH connection. The robot returns only allowlisted timestamps, event counts, modes and outcomes from the last 24 hours (at most 6,000 journal rows and 200 events). Missing start or end markers and omitted events limit what can be concluded about missed speech.

The helper uses the Mac backend's settings loader. Process variables override the root `.env` for `REACHY_HOST` and `REACHY_SSH_USER`. `REACHY_HOST` must be an address or a `.local` name: the daemon answers `400 Untrusted Host header` to any other host name, a Tailscale name included. The robot's Tailscale address works at home and away; the tailnet policy lets it through on ports 22 and 8000 only (D-069). Keep the address, credentials, raw status, and household data private. A reachability check needs no app launch, movement, media, or configuration changes.

Interpret each observation independently.

- A valid daemon response establishes connectivity. Look for Wireless true and both simulation flags false before identifying physical hardware. The daemon can answer while its backend is stopped or in error.
- `installed` means the daemon lists `reachy_companion`. `startup` is the wake app selection. `current: null` means no managed app is active. It says nothing conclusive about sleep pose, power or a remote session.
- `package` compares the installed distribution and entry point with `reachy_companion/pyproject.toml`, Python source hashes with the working tree, and recorded wheel SHA-256 with a same-version file in `dist/` when available. A null wheel result is inconclusive. These checks leave instance state out and cannot identify a Git commit uniquely.
- Exit 1 means a check failed. Keep good observations, treat missing fields as unknown, and check `unverified`. Exit 0 can still report a mismatch or an absent app.

During a visit keep SSH checks short and narrow. A login starts the user's PipeWire stack and a wide journal search loads the CPU; on 2026-12-31 both were heard as cut speech (D-065).

For connection failures compare the configured address with `reachy-mini.local` on the home LAN. A failed ping alone is inconclusive. For route drift check the robot's `/openapi.json` on port 8000 against the [REST reference](https://huggingface.co/docs/reachy_mini/en/API/rest-api). The v1.13 daemon exposes `GET /api/apps/list-available/installed`. Use the [app guide](https://huggingface.co/docs/reachy_mini/en/SDK/apps) for lifecycle semantics. If SSH trust or key authentication fails, report package identity as unverified and preserve host checking.
