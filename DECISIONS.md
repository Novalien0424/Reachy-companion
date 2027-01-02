# Decisions

Durable implementation decisions, compacted 2026-08-27 — full narrative,
evidence and review logs remain in this file's git history. Every decision ID is
retained. Values quoted here (env keys, thresholds, paths, routes,
authorizations) are operative.

## D-001 — Repo strategy: own app via the official scaffolder (2026-08-16)

Create our app with `reachy-mini-app-assistant create --template conversation`
(clones the official Conversation App, renames the package, rewires
`pyproject.toml`/entry points), then adapt in place. Not a git fork (upstream
deleted the multi-backend seam in `5b8d974`; their AGENTS.md says the app is not
meant to be forked/vendored) and not a library dependency (module-level
singletons + hardcoded tool discovery make it non-importable). `reference/`
clones stay read-only for diffing against upstream fixes.

## D-002 — Realtime backend: new `openai_realtime.py` handler (2026-08-16)

Keep the maintained `huggingface_realtime.py` event loop; replace only the
client build (`AsyncOpenAI(api_key=OPENAI_API_KEY)`), `model="gpt-realtime-2.1"`
in `realtime.connect`, 24 kHz `AudioPCM`, the OpenAI voice list and turn
detection. The deleted upstream handler is recoverable at
`git show 5b8d974^:src/…/openai_realtime.py`. Resampling 16 kHz (robot, fixed by
the SDK) ↔ 24 kHz (model) lives in our handler.

## D-003 — Turn handling for Chinese: configurable server-side VAD (2026-08-16)

Expose `threshold`/`prefix_padding_ms`/`silence_duration_ms` and optional
`SemanticVad(eagerness=…)` via env; default `silence_duration_ms=800` for
mid-sentence pauses (US-01), `REALTIME_TRANSCRIPTION_LANGUAGE=zh`, and a
Chinese-first profile (the upstream default forces English).

## D-004 — MCP: reuse the client, replace the installer (2026-08-16)

`mcp_client.py` (streamable HTTP, auth headers, namespacing) and `RemoteMcpTool`
are reused unchanged; the HF-Space-locked URL validator in `tool_spaces.py` is
replaced by a generic env-fed config plus a persistent extra-tools registration
seam in `core_tools.py` (`initialize_tools()` rebuilds the registry). Hosted
`mcp.notion.com` OAuth/PKCE will NOT be built (static bearer first, self-hosted
`notion-mcp-server` as fallback). Discovery failures degrade (retry → log →
skip), never block startup. Notion later deferred — D-014.

## D-005 — Home Control: local Tool → Home Assistant REST (2026-08-16)

`tools/home_control.py` as a standard `Tool` subclass calling
`POST /api/services/{domain}/{service}` with a Bearer token from env — chosen
over MCP for demo reliability and to exercise the local-tool pattern (US-09).

## D-006 — Web search: keep the preinstalled Pollen search tool (2026-08-16)

The Space-backed `search_web` tool is preinstalled, enabled by default and
auto-invoked from its description — Demo 4 needs zero new code. A direct
provider tool is the recorded fallback only if the Space proves slow.

## D-007 — Motion: daemon tracking + wobbler + copied arbitration (2026-08-16)

Face tracking = SDK `start_head_tracking(weight)`; speech-reactive motion = SDK
`enable_wobbling()`; emotion/breathing/tracking arbitration = the conversation
app's `moves.py`, retained from the scaffold; emotion clips = HF dataset
`pollen-robotics/reachy-mini-emotions-library`, preloaded before demos. Never
recreate any of these.

## D-008 — Dev environment: Windows host + mockup-sim daemon (2026-08-16)

Develop against `reachy-mini-daemon --mockup-sim`, verify finally on the robot,
SDK and daemon versions pinned to match. Amendment (2026-08-17): the app
requires `reachy-mini>=1.10.0rc2`; dev venv at **1.10.0rc5**. `mcp` is bounded
`<2` (mcp 2.0 renamed attributes and silently broke the 1.x-style reads in
`mcp_client.py`); lifted 2026-10-29 by D-036 (v2 client). Superseded in
practice by the Mac mini as deploy host — see the Python 3.12 requirement in
`progress.md`.

## D-009 — Robot deployment: app-only, daemon untouchable (2026-08-17)

**Operator authorization (2026-08-17): deploy `reachy_companion` to the physical
Reachy Mini as a managed app ONLY.** Hard limits: never modify/upgrade/restart
the robot's daemon or its config, no system packages; install only into
`/venvs/apps_venv`; start/stop only via the official apps API or dashboard.
Version gate: if the daemon is below the SDK floor (`>=1.10.0rc2`), deployment
STOPS. Procedure of record: `.claude/skills/reachy-deploy/SKILL.md`.

Route/install facts read from SDK source that the skill depends on: the daemon
version comes from `GET /update/install-source` (there is no
`/api/daemon/version`), because `update`/`cache`/`logs`/`wifi_config` are
mounted **without** the `/api` prefix while `apps` is not (so
`/api/apps/list-available/installed`). Never `pip install --force-reinstall
<wheel>` bare — it reinstalls `reachy-mini`, whose
`PyGObject>=3.42.2,<=3.46.0` range has no wheels and would trigger a source
build; use `--force-reinstall --no-deps <wheel>` then a plain `pip install
<wheel>` (**two-step install**). `check_and_sync_apps_venv_sdk()` force-syncs
the apps venv's `reachy_mini` to the daemon's version/git-ref on every daemon
start, which is what makes the version gate decisive. The instance path is the
installed package directory,
`/venvs/apps_venv/lib/python3.12/site-packages/reachy_companion/` — it exists
immediately after install and is **wiped by every reinstall**, so `.env`,
`persona.md`, `memory.v1.json`, `faces.v1.json` and the three HA-Nova JSON files
must be re-placed each time.

**Scoped daemon-update exception (2026-08-17, attempt 3):** the operator
authorized a one-time daemon update, scoped to the robot's own official updater.
Daemon **1.9.0 (pypi) → 1.10.0rc5 (git, ref `v1.10.0rc5`, commit `221b3c3c`)**
via `POST /update/start-from-ref?git_ref=v1.10.0rc5` (a GitHub tag, not a pip
ref; the PyPI route cannot reach a prerelease). **Verified rollback path,
unused:** the same endpoint with `git_ref=v1.9.0` — it works as a downgrade
because the ref route has no `is_update_available()` guard. The daemon is now a
**git**-source install, so official update/sync behavior differs from a stock
PyPI robot. Any further daemon change needs a new explicit authorization.

**Autostart (operator request):** `PUT /api/apps/startup-app` with
`{"startup_app": "reachy_companion"}`, persisted to
`~/.config/reachy_mini/daemon_config.json` — the one config write D-009 permits.
The Wireless boots **asleep**; an antenna touch wakes it into the startup app.
Carry-over: the shared apps_venv `mcp` was downgraded 2.0.0 → 1.29.0 by our `<2`
pin (harmless, but the venv is shared).

## D-010 — Voice: local VoiceFX chain, not cascaded TTS (2026-08-17)

Operator requirement: a "very cute robotic voice." `gpt-realtime-2.1` has a
fixed 10-voice catalog and no custom voices, and "robotic" is a DSP texture no
TTS produces natively — so keep speech-to-speech and add an env-gated local DSP
chain at the handler's emit chokepoint, before the 24k→16k resample. **Zero new
dependencies** (python-stretch resets state per call, pedalboard primes 1 s of
silence, neither ships aarch64 wheels). Revisit trigger: if live tuning cannot
reach "cute enough", escalate to cascaded TTS (`output_modalities=["text"]` + zh
TTS) keeping the same FX chain on top.

## D-011 — Pitch: duration-preserving WSOLA, in numpy (2026-08-18)

Operator verdict after D-010 round 1: keep the pitch, kill the speed-up. A
**streaming WSOLA time-stretch in numpy** is composed with the soxr stream —
stretch `2**(st/12)`, resample `2**(-st/12)` — so pitch rises and duration is
unchanged. Geometry at 24 kHz: 20 ms hann window, 10 ms synthesis hop (periodic
hann → COLA sums to exactly 1.0), ±5 ms similarity search by normalized
cross-correlation. Lookahead **35.0 ms** deterministic; live `pending_delay`
peak 63.6 ms. **Controller ruling (2026-08-18): the latency budget is 70 ms**
(`LATENCY_BUDGET_MS = 70.0`), that peak accepted as a soxr block-buffering
transient over a ~40 ms standing delay. Cost **14.8 % of one robot core** while
the assistant speaks. Contract: `duration_ratio` pinned at 1.0 and
`len(out) + pending_delay == total_in` in input samples. The profile's "语速放慢"
compensation line is gone.

## D-012 — Memory: enable upstream `remember`/`forget` (2026-08-18)

Upstream ships the tools, the JSON store and the prompt-injection path; nothing
was wired because the locked profile did not list them. Both enabled in
`default_tools` (13 → 15 tools) plus a Chinese behaviour line. Operational
consequence: `<instance_path>/memory.v1.json` is inside site-packages and wiped
by every reinstall, so the `reachy-deploy` skill backs it up and restores it
alongside `.env` as mandatory steps.

## D-013 — Face memory: SFace on top of the SDK's YuNet, cv2-free (2026-08-18)

Operator requirement, promoted from a PRD non-goal. Reuse
`reachy_mini.vision.face_detector.FaceDetector` untouched for detection; add
**one** model — SFace fp32 from `opencv/face_recognition_sface` (36.9 MiB,
Apache-2.0, 128-d) — with **zero new Python dependencies**, preloaded like
YuNet. Decisive constraint: no cv2 in the dev app venv, so `alignCrop` and
`blobFromImage` are replicated in numpy (`face_id.py`), following the SDK's own
precedent in `media/camera_utils.py`; our modules import cv2 nowhere and a test
asserts it. Storage is a **sibling** file `faces.v1.json`, never an extension of
`memory.v1.json` (`MemoryFact.to_json` is an external contract read by the
mobile app); same instance path, same reinstall-wipe, same backup/restore
ritual. Privacy is a design property: no image is ever persisted or transmitted
(names, 128-float vectors, timestamps only), recognition is not continuous (one
wake check plus explicit `who_is_this`), enrollment is explicit and verbal,
`FACE_MEMORY_ENABLED=0` removes the feature and `FACE_AUTO_GREET=0` keeps the
tools without the automatic look. Hardware finding: the robot is a Raspberry Pi
**CM4**, not a Pi 5 — one embed costs 239 ms idle / 362 ms with the app running.
Threshold and thread rules superseded by D-015. Storage/marker details extended
by D-024 (alignment field).

## D-014 — Audit outcome: what we accept, defer and close (2026-08-19)

A five-auditor adversarial review of `docs/PRD.md` against the code produced six
real defects, fixed in `a5f682d` (background-tool wedge guard at both call
sites, per-server MCP discovery isolation, `move_head` body-yaw arguments, the
face-tool reason contract, dead package data, a dead env key), and four standing
rulings. **(1) The local console and `/rpc` stay unauthenticated** — served on
`0.0.0.0:7860` with methods that make Reachy speak, interrupt it, mute the mic
and rewrite persona/tool settings, with no password, token or origin check;
accepted as-is for a POC on a trusted home network, documented in PRD §12.7 and
the root README, and to be revisited before anything leaves a home LAN. **(2)
The idle-motion policy stays** — after 180 s of inactivity the app picks a
movement locally and plays it without telling the model, and since
`idle_do_nothing` is not in the locked profile's `default_tools` the idle timer
in this build *always* moves; accepted as personality. **(3) Notion is deferred,
not blocked** — the bundled web-search tool is already a remote MCP Space
discovered through the same seam and has run live, so F-K3 is satisfied; a
second server is a new `mcp_servers._SERVER_ENV` tuple plus two env vars. **(4)
The face tool's `reason` is a closed machine-code contract** — an
`Identification` is echoed verbatim to the cloud model, so `reason` is typed
`IdentificationReason`, a seven-member `Literal`: `face_memory_disabled`,
`camera_disabled`, `no_frame`, `unsupported_frame`, `model_unavailable`,
`invalid_name`, `internal_error`; exception detail is logged locally, never
travels, and tests pin the closure.

## D-015 — Face pipeline tuned from measured evidence (2026-08-19)

**int8 quantization is rejected**: the Cortex-A72 has no dot-product
instructions, so ORT's int8 path is slower than fp32 (OpenCV zoo's own Pi 4
benchmark: **27 % slower**); the fp32 model stays. **Alignment uses all five
landmarks and the threshold is OpenCV's**: YuNet computes five keypoints but the
SDK parser discards the mouth corners, so `face_id._decode_five_points`
re-parses the same raw outputs in a `FaceDetector` subclass overriding `_decode`
only, completing `REFERENCE_POINTS` to the canonical five-row ArcFace template;
the pipeline now reproduces `alignCrop` semantics, so **`FACE_MATCH_THRESHOLD`
defaults to 0.363** (OpenCV's own number for this model) with the 0.05 margin
rule unchanged. **Consequence: embeddings enrolled under the three-point warp
are not comparable — any pre-existing `faces.v1.json` must be re-enrolled.**
**The SFace session runs on three threads with busy-spinning off** —
`session.intra_op.allow_spinning=0` plus `FACE_ORT_INTRA_OP_THREADS=3` (default
3, clamped 1–4), superseding D-013's one-thread rule *for the recognizer only*
(the SDK's YuNet detector keeps its own one-thread session); dev-box median per
embed 17.4 → 8.3 ms. **The wake check may look at up to three frames** —
`FACE_WAKE_ATTEMPTS` (default 3, clamped 1–5) rounds inside the **unchanged**
1200 ms `FACE_WAKE_BUDGET_MS` deadline, 150 ms apart, first confident hit wins.

## D-016 — Persona externalized to an instance `persona.md` (2026-08-20)

Operator-requested: rewriting the character must not require a redeploy. A
`persona.md` in the app's instance directory (beside `.env`) overrides the
built-in locked profile; `PERSONA_FILE` (absolute path) moves the lookup. The
parser is **shared** with `profile.md` — same `+++` delimiter, same TOML dialect
— with every field optional (`voice`, `greeting`, `default_tools`; `hidden`
deliberately not accepted) and the body as persona text; fields the file omits
keep the built-in value, so the overlay is per field, not per file. **Every
failure is total, never partial**: missing, not-a-file, unreadable, bad TOML,
unknown key or empty body → WARNING naming the problem and the built-in profile
used *whole*. One proof line — `persona: instance persona.md (<path>)` or
`persona: built-in locked profile` — is logged from `main.run` after the
instance `.env` loads; resolution is cached on path+mtime+size. **It is user
state**: inside site-packages, wiped by reinstall, covered by the deploy skill's
backup/restore; losing it silently reverts the character and that startup line
is how it is caught.

## D-017 — VoiceFX static: comb + soft knee replace the tremolo and the hard clip (2026-08-20)

Operator report: "not very robotic and cute, rather full of static noise."
Diagnosed on the **shipped code**, chunked as the runtime chunks it: the "ring
modulator" `x*(1-mix) + x*sin*mix` is an interpolation — a 6.02 dB **tremolo**
whose 55 Hz carrier sat at the psychoacoustic roughness peak (+23.1 dB of
30–120 Hz envelope energy) — and its −2.26 dB RMS cost is *why* makeup gain was
+5 dB, which then hard-clipped 3.29 % of samples and overshot the 24k→16k
resample into a second clip.

New chain: `int16 → float32 → WSOLA+soxr pitch (unchanged) → feedback comb →
[AM, off by default] → makeup gain → soft-knee saturator → np.clip(±1) (retained
no-op) → int16`. The comb is the only colour stage measuring *cleaner* than the
untreated reference, because it is LTI. A lookahead-free limiter was implemented
and rejected: quieter, 6.7× the CPU, ~3 ms more latency and **chunk-size
dependent** — fatal, since delta sizes are not ours to control. The saturator is
memoryless and tanh-asymptotic, so the trailing clip is a genuine no-op. The
chain is byte-exactly chunk-invariant; state resets via `VoiceFX.reset()`,
reached by barge-in through `_reset_output_pipeline`.

Defaults: `VOICEFX_PITCH_SEMITONES` 4.0 → **5.0**; `VOICEFX_RINGMOD_HZ` 55.0 →
**0.0** with legal set `{0}` and `[150, 4000]`; `VOICEFX_RINGMOD_MIX` 0.25 →
**0.0**; new `VOICEFX_COMB_MS` **4.0** (0 = off, else clamp 0.5–20),
`VOICEFX_COMB_FEEDBACK` **0.45** (clamp 0–0.9), `VOICEFX_COMB_MIX` **0.35**
(clamp 0–1), `VOICEFX_CEILING_DBFS` **−1.0** (clamp −12–0), `VOICEFX_KNEE`
**0.75** (clamp 0.1–0.99, read as a *fraction of the ceiling*);
`VOICEFX_GAIN_DB` keeps 5.0 and its −6..12 range but now means "gain into the
saturator". A carrier in `(0, 150)` is **refused with a warning and defaults to
off**, not clamped up — 55 Hz, the value that shipped, is unreachable. **No
`VOICEFX_PRESET`** (it would silently shadow explicit `.env` values);
`.env.example` carries three paste-able blocks instead — "cute robot (default)",
"more metallic", "plain pitched voice". The startup INFO line names the whole
chain and is how the operator verifies what is deployed. Also fixed:
`streaming.audio_to_int16` now clips before scaling (latent int16 wrap).
Measured: 0.00 % clipped samples at every level from −20 dBFS to full scale,
true peak −0.98 dBTP, latency delta zero, CPU ~16 % of one CM4 core. Live
values superseded by D-021.

## D-018 — HomeAssistant-Nova ported natively, not consumed over MCP (2026-08-21)

The operator's `ha-actions` stdio MCP server (23 tools, pinned to one Mac) was
**ported natively** because consuming it would push real
calendar/Drive/Gmail/task/place identifiers into every model prompt (porting
externalises all of it to configuration, and `tests/test_hanova_integration.py`
fails if any reappears in the package, profile or `.env.example`), because its
synchronous single-threaded stdin loop makes `stop_music` unanswerable during a
long `play_music_here` — a robot that cannot be stopped by voice — because
32.5 KB of descriptions rewritten at ≤120 chars each is ~2 KB, and because our
MCP client speaks Streamable HTTP only. The model now sees **39 tools**.

Deliberate behavioural changes: `play_music` always plays on the robot's own
speaker (Voice-PE/TV music paths dropped, `play_music_here` merged away); pause
is **synthesised** (the daemon media API is only `play_sound`/`stop_sound`, and
`/api/volume/set` is system-wide) by banking the offset and re-cutting from it;
`show_on_tv` generates its own image via the OpenAI Images API and serves it;
`drive_upload` uploads a freshly captured camera frame at confirm time, never
anyone-with-link readable; NAS auto-advance is not ported (the session keeps the
playlist, `nas_skip` advances it — no background task); media is served from the
app's existing FastAPI server at `/hanova-media` (no new port); Notion's `Owner`
property is dropped (real people's names).

Four cross-cutting behaviours live in code, not in the prompt: **per-tool**
enablement aggregated into one tri-state verdict line per family (the app boots
green with zero new configuration); a **tri-state** home probe —
`away_from_home` only on positive off-home routing evidence against
`HANOVA_HOME_NETWORKS`, and `home_status_unknown`, doing **no** house work at
all, when HA is merely broken, unauthorised or reached over a tunnel; a
90-second confirmation gate scoped to the conversation **and to an immutable
claim id**, executing the *parked* action and spending the authorisation on
success or terminal failure while transient connection/timeout faults
`release()` instead; and metadata-only logging through one shared
`hanova/redact.py`, with exempt modules named and justified in `_REDACT_EXEMPT`.
`email_send` is included but gated: the read-back names **every** recipient (To
and CC), the subject and the **entire message body verbatim**, capped at 500
chars with longer bodies refused as `body_too_long` rather than condensed, and
the send executes the parked envelope, never the second call's args.

**Approved non-goals** (not oversights): Drive restore (a voice-driven untrash
would fuzzy-match over the trash namespace for a capability the Drive UI already
gives for ~30 days; `gdrive.set_trashed` keeps its boolean but no tool may
expose `trashed=False`); email **BCC** (a blind recipient is by definition one
the read-back cannot surface — `send_mail` has no `bcc` parameter at all); and
the self-destruct gag keeps its in-character ritual, using the shared
`ConfirmationGate` TTL/claim/abort but **not** the generic read-back summary (a
test fails if the persona starts pre-explaining it).

**New dependencies (operator-approved):** `yt-dlp`, `imageio-ffmpeg`,
`smbprotocol` — pure wheels, no system packages; `imageio-ffmpeg` over
`static-ffmpeg` because it ships the binary inside a `manylinux2014_aarch64`
wheel. **New instance state (deploy ritual):**
`google-workspace-mcp/<account>.json`, `google-oauth.json`,
`nas-video-index.json`, all added to backup/restore; the `hanova_media/` cache
deliberately is **not** (regenerable, hundreds of MB). In the same move the
robot's connection details left the tracked deploy skill for the gitignored
repo-root `.env`: `REACHY_HOST`, `REACHY_SSH_USER`, `REACHY_SSH_PASSWORD`,
`REACHY_HOSTKEY`, documented by a tracked placeholder-only `.env.example`
(which needed a `!/.env.example` negation placed **after** every
`.env`-matching rule in `.gitignore`).

**One assumption the code cannot enforce:** NAS path containment
(`nas.validate_cast_path`, `HANOVA_NAS_SUBPATH` / `HANOVA_NAS_CAST_SUBPATH`) is
a client-side check over the normalized path string, while `smbprotocol`
follows symlinks and reparse points wherever the **server** resolves them — so
the two configured subpaths must contain no symlink leading out of the subtree.

Later live-found fixes: `dd591f2` — the NAS source-path bound wrongly gated the
*original* file's extension, refusing DVD-era trips whose transcoded `.mp4` twin
is what actually plays; the gate now applies only to the cast copy. `c4e1951` —
YouTube began demanding a JS runtime, so `HANOVA_YTDLP_EXTRACTOR_ARGS` forwards
`--extractor-args` (`youtube:player_client=android` verified). Latency pass:
`play_music` downloads the native audio stream instead of re-encoding mp3 and
`HANOVA_YTDLP_SEARCH_N` defaults to 2 (command→audible 15.8 s worst case);
`/hanova-media/nas-stream/` proxies the requested byte range off SMB
(`HANOVA_NAS_STREAM=0` restores staging), taking whole-trip start to 0.32 s and
skip to 0.27–0.30 s. Next-clip prefetch and serving the TV straight from the NAS
(DLNA/Plex) were both **rejected** — the copy they hid no longer exists, and
both would couple our curated index to a second server.

## D-019 — Keep the static 39-tool array on gpt-realtime-2.1 (2026-08-22)

No lazy schema loading on the Realtime endpoint. Measured: tools and
instructions are sent exactly once per connection; the 39-tool array is ~4,350
tokens, instructions ~1,060, session-open ~5,400 — about 1/3 of the documented
~16k instructions+tools ceiling. OpenAI's deferred tool loading
(`tool_search`/`defer_loading`) is Responses-only. Mid-session tool injection
would bust the KV-cached prefix (turning a one-time prefill into a recurring
per-turn cost) and add an audible round trip — the inverse of the vendors'
designs, which append at the END of context. The real risk axis at 39 tools is
selection **accuracy**, not latency (OpenAI: "fewer than 20 functions" as a soft
bar; Anthropic: degradation at 30–50). Follow-ups: instrument `cached_tokens`
per turn, watch for silent truncation, trim the `dance` schema (2.4 KB, 13 % of
the array). Escalation only on real misrouting: the realtime handoff pattern or
a per-turn `response.tools` experiment. Findings:
`docs/research-realtime-tool-payload.md`.

## D-020 — Robot LAN address and SSH user in the tracked handoff (2026-08-22)

Operator-authorized: `REACHY_HOST` and `REACHY_SSH_USER` values may appear in
the tracked `session-handoff.md` so a fresh checkout on the Mac mini reaches the
robot — deliberately reversing the review-round scrub for exactly these two
values, in a private repository. The identifier scan carries an absolute cap
(`_OPERATOR_AUTHORIZED_DISCLOSURES`: one private-IPv4 occurrence in
`session-handoff.md`); a second address there, or any address anywhere else,
still fails. **`REACHY_SSH_PASSWORD` and the host-key fingerprint remain
forbidden in every tracked file, permanently.** Reverting means removing the
handoff block and the scan cap; the value stays in git history either way.

## D-021 — Reachy's voice: coral + V13 "robot-3"; volume 90; persistent journald (2026-08-23)

A 13-version live audition (`scripts/voice_audition.py`) ended with the operator
picking **V13**: base voice **coral**, pitch **+5.0 st**, comb **2.0 ms /
feedback 0.62 / mix 0.55**, ring-mod **250 Hz at 0.16 mix**, into the D-017
soft-knee ceiling. Baked in permanently: `voice = "coral"` in the tracked
`persona.md` front matter (deployed sha-exact) and the six `VOICEFX_*` lines
written into the instance `.env` proper (audition markers removed). Speaker
volume set to **90** via `/api/volume/set` and force-saved with `alsactl store`
— it survived a hard power loss, so it is genuinely persistent. Same day the
robot dropped off the LAN hard (matches upstream `reachy_mini#1115`, closed
without a documented fix) and the RAM journal destroyed the evidence, so
journald on the robot is now **persistent and capped**:
`/etc/systemd/journald.conf.d/90-persistent-capped.conf` (`Storage=persistent`,
`SystemMaxUse=100M`) plus `/var/log/journal`. This touches systemd only, not the
Reachy daemon, and reverts by deleting that file and directory.

**Amendment (2026-09-03) — speaker volume 90 → 95.** Operator ask. Set via
`POST /api/volume/set {"volume": 95}` (daemon reports `{"volume":95,
"device":"Reachy Mini Audio"}`; ALSA PCM playback 57/60 = 95 %, −3 dB) and
persisted with `sudo alsactl store` (`/var/lib/alsa/asound.state` rewritten,
PCM value 57). Why 95 and not 100: the last 5 % is the soft-knee headroom the
VoiceFX chain already drives into (+5 dB into a knee at −1 dBFS, D-017); 100 %
would trade loudness for clipping on the pitch-shifted voice. External
context: low volume is a documented Reachy Mini complaint — the official
troubleshooting page lists "low audio volume" as a known issue (fixed by
updating past 1.2.3, then `alsamixer` PCM as the global control), and
upstream issue pollen-robotics/reachy_mini#569 "[Improvement] louder sound"
asks for more output in noisy rooms or with people who are not close. Our
robot is past that firmware; what is left is the mixer, which is what this
amendment moves. If 95 is still not enough in a noisy room, the next lever is
the VoiceFX output gain (D-017), not the mixer.

## D-022 — TV cast fixed: HA cast-entity churn, scripts retargeted, runbook (2026-08-24)

"Cast succeeds but TV shows nothing" was **entity churn in Home Assistant**, not
a Chromecast/YouTube protocol change: the living-room device had re-registered
over time, leaving four `media_player` entities, and `HANOVA_CAST_ENTITY` *and*
the hardcoded `target:` in all three `tv_show_*` HA scripts pointed at the dead
original (`…an_he_ke_ting`, state `unavailable`). The live video-cast entity is
`…an_he_ke_ting_3`; `…_4` is a Music Assistant **speaker** proxy for the same
device and must never receive video. Fix: all seven references retargeted to
`_3` via the HA script config API (the operator's HA was modified — recorded
here), and the robot instance `.env` now carries the live entity plus
`HANOVA_CAST_CONFIRM_S=45` (a cold YouTube-app launch measured >25 s, and the
first 25 s window produced a false `tv_not_responding`). The same-day
`ha_client.confirm_cast_started` honesty path is what made the corpse visible:
HA accepts a script run regardless of the target's state, so dispatch was being
reported as display. **Why this survives:** robot-side values are in the
instance `.env` (covered by backup/restore); the script changes live in HA's own
storage. **If it recurs** (the TV re-registers as `_5`): Reachy now *says* the
TV is not responding instead of claiming success — that sentence is the alarm.
Runbook: list HA's `media_player` entities, find the live 安和客廳 entry that is
neither `unavailable` nor the `device_class: speaker` proxy, then point
`HANOVA_CAST_ENTITY` and the three scripts' `target:` at it.

## D-023 — Voice robustness round (2026-08-25)

Eight tasks against `docs/research-realtime-voice-best-practices.md`, on top of
the 2026-08-24 multi-person hardening (T1–T3 in
`docs/multi-person-investigation.md`: `input_audio_noise_reduction: far_field`
on every session, robot `REALTIME_VAD_THRESHOLD=0.7`, and party mode's
`party_mode` tool, debounced client barge-in and address gate). Codex reviewed
in three rounds (18 findings, 18 accepted). Suite 1211/31 → 1309/31 in-round
(1319/31 after the final fix wave `3899d5c`), ruff + mypy clean. Written as
verified against unit tests and a fake connection only; on-robot rows live in
`feature_list.json`, and the 2026-08-27 install verified the boot gate and the
transcription upgrade live.

**Model default → `gpt-realtime-2.1-mini`.** `openai_realtime.realtime_model()`
returns `REALTIME_MODEL` if set, else the mini model — $10/$20 vs $32/$64 per 1M
audio tokens, a 3.2× cut on the dominant cost of an always-listening companion.
Risk: mini's tool-calling quality across the tool array, exactly the axis D-019
flagged. **Revert: `REALTIME_MODEL=gpt-realtime-2.1`** in the instance `.env`.

**Backchannel/substantive classifier (`audio/backchannel.py`).**
`is_backchannel`/`is_substantive`, a lexicon+length heuristic with CJK atom
segmentation (so 嗯哼/好喔 decompose instead of passing as "unknown, therefore
real"); `REALTIME_MIN_TURN_CHARS` (default 2) is the content floor. Consumed by
the party gate and the solo rollback; no standalone revert lever.

**`wait_for_user` no-op tool + prompt hardening.** A tool
(`tools/wait_for_user.py`, `needs_response=False`) the model calls to end a turn
silently instead of speaking into silence, noise, TV audio or side conversation
— an affirmative action is more reliable than asking a model to do nothing.
`prompts._HARDENING_BLOCK` (non-addressed audio → `wait_for_user`; ask once for
a repeat on unclear audio; pin to Taiwan Mandarin unless the user switches) is
appended **after** the resolved profile body, including an operator `persona.md`
override (D-016), so a persona rewrite cannot silently drop it. **Revert:
`REALTIME_PROMPT_HARDENING=0`** (the tool stays registered).

**Transcription: `gpt-transcribe` + `keywords` + prompt.** Default model is now
`gpt-transcribe` (OpenAI's retirement notice for `gpt-4o-transcribe` was the
trigger), with `keywords` defaulting to `REALTIME_PARTY_ADDRESS_NAMES` and a
free-text `REALTIME_TRANSCRIPTION_PROMPT`. If the API rejects the session
config, the handler retries **once** with the legacy shape and logs `retrying
with legacy transcription shape` — the absence of that line is the positive
signal. **Revert: `REALTIME_TRANSCRIPTION_MODEL=gpt-4o-transcribe`** (or
`whisper-1`).

**Per-response onset amplitude ramp** (`REALTIME_ONSET_RAMP_MS`, default
120 ms). Each reply fades in linearly from silence so the hardware AEC converges
before the mic self-triggers on a hard onset; applied at the emit chokepoint
ahead of VoiceFX and re-armed on every barge-in rollback resume. **Revert:
`REALTIME_ONSET_RAMP_MS=0`** is byte-identical to the old path.

**Boot gate.** The first session opens with `turn_detection=None` so the
greeting cannot commit as a "user" turn via the robot's own speaker. Release
fires on the first `response.done` while gated, then waits for
`audio_drain.is_audible()` to clear (100 ms poll, **3 s cap**) before
re-enabling VAD and clearing the input buffer; `REALTIME_BOOT_GATE_TIMEOUT_S`
(default 8 s) is the hard backstop. Journal: `boot gate released (<reason>)`.
**Honest limitation:** the effective ceiling is `response.done` + the 3 s drain
cap, which can exceed the configured timeout — draining audio is the correctness
condition, so that env is not a hard upper bound. **Revert:
`REALTIME_BOOT_GATE=0`.**

**Party gate hardening + face signal.** Order: control phrases (always pass) →
backchannel/substantive filter (always deny non-substantive) → name match → open
follow-up window → face signal. The face branch accepts an unaddressed but
substantive turn when `get_tracked_face(wait=False)` (the SDK's non-blocking
cached read, never a new capture) reports a face that is detected, fresh
(`REALTIME_PARTY_FACE_FRESH_S`, default 3.0 s, checked on `time.monotonic()`
matching `FaceTarget.ts`) and centered (`REALTIME_PARTY_FACE_CENTER`, default
0.4 normalized x). Session start resets the follow-up window. Journal: `party
gate: accepted via engaged face` / `party gate: denied ambient turn`. **Stated
limitation:** "detected and centered" is a presence proxy for orientation, not
gaze. **Revert: `REALTIME_PARTY_FACE_GATE=0`** leaves name + follow-up window.

**Solo pause-then-decide barge-in.** In solo mode only, `interrupt_response` is
now `false`. On `input_audio_buffer.speech_started` while a reply is audible the
handler **pauses** playback into a FIFO instead of flushing, and the transcript
normally decides. `REALTIME_BARGE_CONFIRM_MS` (default **1400 ms**) is the
sustained-speech backstop and **must outlast
`REALTIME_VAD_SILENCE_DURATION_MS` (800 ms)** — the server cannot report
`speech_stopped` until its silence window elapses, so a shorter confirm makes
every rollback branch dead code; `warn_if_barge_confirm_races_vad()` warns at
session-config build. A confirmed barge cancels the response — unless
`_active_response_id` has moved on from the id captured at pause, in which case
that response is the *answer* to the barging turn and is kept — flushes the held
audio, opens `REALTIME_BARGE_COOLDOWN_MS` (default 800 ms) against the cancelled
tail's echo, and arms a 1.5 s watchdog (`_BARGE_RESPONSE_WATCHDOG_S`, not
env-tunable) to repair the auto-response the server's one-active-response rule
would reject — **that rejection mechanism is unverified against the live API**.
Rollback (resume with the onset ramp re-armed) on backchannel, empty or failed
transcript, or `REALTIME_BARGE_ROLLBACK_TIMEOUT_S` (default 2.0 s) with no
transcript. A control phrase (`_PARTY_CONTROL_RE`: 停/閉嘴/stop/…) is checked
**before** the substantive test and always confirms — 「停」 is one character and
would otherwise fail `REALTIME_MIN_TURN_CHARS=2`, leaving the robot talking over
the person telling it to stop. Journal: `barge-in rolled back; resuming reply`,
`solo barge rolled back (<reason>)`. Parked, non-blocking: a held-audio drop
without the matching `note_cleared()` when `_clear_queue` is `None`
(unreachable in production). **Revert: `REALTIME_SOLO_CLIENT_BARGE=0`** restores
immediate flush + server-side `interrupt_response=true`.

## D-024 — Face recognition made reachable: routing, retries, a real wake window (2026-08-27)

The recognizer core was never the problem. Live robot evidence (journal
2026-08-24 → 27): the boot wake check failed **14/14 times** since Aug 24 (8×
`no_face` — nobody posed in frame at that single instant — 2× a `multiple_faces`
hard refusal, the rest inside a 1200 ms budget that fits only 1–2 of its 3
rounds on the CM4); asked 「是誰。」 in the 2026-08-24 party session the model
called **`camera`**, never `who_is_this`; meanwhile same-session recognition
scored **0.594** against the D-015 threshold 0.363 and cross-person similarity
(Lena↔Louis) measured **0.1446**, matching the 0.11/0.15 wake scores that were
correct rejections. The store had also been **empty Aug 19–26** (`score=None`
wake lines) with nothing logging how many people were loaded. Five decisions
follow. **(1) Identity questions belong to the face tools — in the descriptions
*and* in the persona:** `camera` now emphatically disclaims identity and names
`who_is_this`, the two face tools claim identity and enrollment, and the rule is
written into both `profile.md` and the instance `persona.md`, since D-016 makes
the latter the body the model actually reads. **(2) Identification scores the
largest face; enrollment still requires exactly one:** the selection rule is the
SDK's own (`face = max(faces, key=_area)`, `reachy_mini/vision/face_tracking.py`)
so recognition scores the face the head is already aiming at, while storing a
bystander under the user's name is worse than refusing — `enroll` keeps the
exactly-one contract and `multiple_faces` stays a member of the closed
`Identification` contract (D-014). **(3) Retries live in our tool layer, not in
the recognizer:** `capture_frame` retries `None` frames (the appsink is
drop=True/max-buffers=1 — a miss is routine on a loaded CM4),
`identify_with_retries` looks up to 3 times with the first recognition winning
and the most informative miss reported otherwise, and one `remember_face` call
stores up to 3 samples, the extras best-effort so a refused one is never an
error. **(4) The wake check gets a bounded second window, not continuous
scanning:** `FACE_WAKE_EXTENDED_MS` (default 8000, clamp 0–20000, 0 disables)
keeps looking *after* the greeting is queued, so the greeting is never delayed;
every await is bounded against the shared deadline, the window closes silently
once the user speaks (a context item landing mid-turn could steer the answer),
it aborts if the session reconnects, and it is cancelled-and-awaited at
shutdown. It remains the **single** automatic recognition hook — D-013's privacy
property holds. **(5) The store declares its alignment:**
`faces.ALIGNMENT_VERSION = "arcface5"` is written into every record and a
*different* marker drops that record with a warning, while records with **no**
marker are grandfathered (the live Louis/Lena records *are* arcface5 and get
stamped on their next rewrite); the ready log now reports `N people enrolled`,
and a malformed embedding reports `internal_error` instead of the mislabeled
`invalid_name`. Fixed in passing: the 0.05 margin rule now only compares
candidates that **themselves** clear the threshold (a stranger at 0.35 no longer
drags a 0.38 match to `ambiguous`), and `scripts/preload_assets.py` downloads
the SDK-pinned YuNet revision so the warmed cache entry is the one
`FaceDetector` actually loads. **Deliberately not done:** continuous recognition
(rejected on privacy, D-013); a forget/list-faces tool (no operator need yet —
the store is editable on disk); retry after a failed model load (a load failure
is a deploy defect and retrying would hide it); relocating `faces.v1.json` out
of site-packages (the `reachy-deploy` backup/restore ritual covers it, and
moving it is a deploy-wide change, not a face change). Written as verified
against the unit suite and the RCA only — the four `FACE-*` rows in
`feature_list.json` are the live gate.

## D-025 — Person memory: a Mac-authoritative backend, a projected robot (2026-08-28)

The PRD §9 amendment of 2026-08-28 promotes five non-goals into the POC:
per-person memory, a recognition-aware boot greeting, still-pose enrollment, a
Mac-side management backend with a UI, and photo-upload enrollment. Spec:
`docs/superpowers/specs/2026-08-28-person-memory-and-backend-design.md`; plan
and its three-round Codex log (22 findings, 20 accepted, 2 partially, 0 rejected
outright): `docs/superpowers/plans/2026-08-28-person-memory-and-backend.md`.
Seven decisions. **(1) Architecture option C — the Mac is the source of truth,
the robot holds a projection.** `companion_backend/` (FastAPI plus a vanilla
ES-module UI on `127.0.0.1:8710`, run out of `reachy_companion/.venv`, **no new
dependency**) owns `data/people.json` — names, uploaded photos, the SFace
vectors computed from them, per-person facts — and projects it onto the robot's
`faces.v1.json` + `people.v1.json` **through the robot's own writers**
(`faces._write_faces_file`, `people.upsert_person`/`add_person_fact`), so the
`arcface5` marker, the 12/3/20 caps, the fact ordering and the eviction policy
are right by construction rather than by a second serializer. The robot's copies
are rebuildable and are wiped by every reinstall; this store is not — that
inversion is the whole point. Sync is a **guarded remote promote** (scp both
files to temp names, one ssh command re-checks the pre-push sha256s and `mv`s
both into place, then a read-back verifies the robot's own bytes), drift is
hash-based against the last verified push, and a push is **refused exactly when
the robot holds content the backend does not know** — one import clears it. Push
deliberately does **not** restart the app: both stores are re-read per use, so a
pushed face and a pushed fact apply live; only the global memory prompt is
session-scoped and this feature does not touch it. **(2) The boot greeting is
three-way, on a 4 s wake budget.** `_send_startup_greeting_prompt` branches on
the full `Identification`: *recognized* → a prefix carrying the name and up to
`FACE_GREETING_FACTS` (default 6) of that person's facts, instructing a warm
greeting by name with no self-introduction; *stranger present*
(`unknown`/`ambiguous`/`multiple_faces`/`too_far` with `face_count > 0`) → a
prefix saying someone unfamiliar is here; *nobody* → the profile greeting
verbatim. All three are prefixes on the existing profile `greeting` (the
`_FACE_GREETING_PREFIX` pattern), so no profile or persona schema field is
added. `FACE_WAKE_BUDGET_MS` 1200 → **4000** and `FACE_WAKE_ATTEMPTS` 3 → **5**,
on the unchanged single-shared-deadline mechanism, exiting early on the first
confident hit; the facts read is off the loop under a 1 s bound with
warn-and-continue, on both the greeting path and D-024's extended window (whose
spawn condition becomes "unless the greeting already went to a recognized
person"). Accepted edge: a `multiple_faces`/`too_far` boot speaks the **stranger**
line even with an enrolled person among the faces — only `recognized` takes the
named branch — and the extended window is the correction that arrives seconds
later. **(3) Person scoping is one runtime label, cleared per session.**
`ToolDependencies.current_person` is set on boot-wake recognition, on
extended-window recognition and on every `who_is_this` → `recognized`; `remember`
then writes into that person's `people.v1.json` record and returns
`scope: "person:<name>"` (global store as the fallback when the person store
refuses the name), `forget` searches that person before the global store, and
`who_is_this` returns `known_facts`. It is cleared at handler init **and on
reconnect** — per *session*, not per app run — and a non-recognized `who_is_this`
deliberately does **not** clear it (R1-4: a blink or a `too_far` glance must not
drop a valid label mid-conversation). It is a memory label only; nothing gates
behaviour on it. **(4) Enrollment holds the head still.** `remember_face`
brackets its capture burst in `tools/face_support.hold_still`: the head parks at
its current pose on a weight-0 anchor, wobbling is disabled, 0.35 s of settle
runs before the first frame, and the release lives in a `finally` inside the
guarded region so a cancellation cannot leave the robot parked. Mid-hold,
`set_speaking`/`set_head_tracking` update their flags but issue **no** robot
calls — the state they demand is applied on release — and a queued move is
dropped with a log line: the photo wins. The wobble re-enable is unconditional
(no SDK getter, and the only wobble-off state is sleep, which enrollment cannot
reach). **(5) `embedding_for_frame` is the shared seam.** The extraction half of
the recognizer — detect, require exactly one face large enough to embed
honestly, align, embed — with neither `identify()`'s store comparison nor
`enroll()`'s store write, so the Mac embeds uploaded photos through the
identical YuNet+SFace pipeline and a vector computed there is comparable to one
enrolled by voice; `enroll()` keeps its already-matches return contract
(extract → match → upsert). Photos still never reach the robot: the projection
carries vectors only. **Unchecked on a real person:** that a Mac-embedded photo
and a robot voice enrollment of the same face actually score like a same-person
pair — `BACKEND-PUSH-LIVE` owns that measurement. **(6) Robot-side deletions are
imported, not reverted.** Push snapshots the two projected files under
`data_dir/last_push/`; a fact in that snapshot and absent on the robot now is a
robot deletion — it blocks the push, and the import applies it to the Mac store.
Two guards keep it conservative: the deletion is only honoured while the fact is
still on the Mac, and never while the robot person sits at the 20-fact cap
(indistinguishable from eviction). Consequence, accepted: a Mac person with ≥20
facts always projects at exactly 20, so removals are never readable for them.
`changed_faces` uses **subset** semantics (the robot holds an embedding the
backend does not know), not set equality — equality would block pushes for the
legitimate Mac-side edits the push exists to deliver. Face *removals* are not
modelled at all: no robot-side person-deletion tool exists. **(7) The backend
store is durable, so a corrupt one is never clobbered:** an unparseable
`people.json` is renamed `people.json.corrupt.<epoch_ms>` with a WARNING naming
the path and the store starts fresh, where the robot projection instead tolerates
per-record damage (`faces.py` idiom). The backend is a **trusted-LAN POC
surface** with the standing of the PRD §12.7 console ruling: `127.0.0.1` bind, no
auth, no CSRF, no rate limiting; reach it from another machine by ssh tunnel,
never by re-binding. **Deliberately not done:** a robot-side `people.*` RPC
(option B — a wheel rebuild per change, and it widens the unauthenticated `:7860`
surface); extending `memory.v1.json` / `MemoryFact.to_json` (a locked external
contract, D-013 — person facts live in a sibling store); greeting or person
fields in the profile/persona schema (both closed metadata field sets stay
closed); any new conversational tool (the 41-tool array does not grow);
mid-conversation automatic re-identification (D-013's privacy property holds —
the wake check and its bounded extended window remain the only automatic hooks);
face photos on or in transit to the robot; and deploy from the backend UI (D-009
keeps a human in the loop). **Verified against the unit suites and one reduced,
face-less Mac selftest run only** — the seven `PERSON-*` / `ENROLL-STILL` /
`BACKEND-*` rows in `feature_list.json` are the live gate, and `people.v1.json`
must join the `reachy-deploy` backup/restore manifest before any of it survives
a reinstall.

## D-026 — Profile merge, and one enrollment snapshot per person (2026-08-28)

Operator-requested after the *first live use* of the backend, which found two
things D-025 had no answer for: the robot misheard "Linna" as "Lena" and
enrolled one person twice, and a person imported from a voice enrollment had no
picture anywhere. Plan and its three-round Codex log (12 findings, **all 12
accepted**, review closed at the round cap):
`docs/superpowers/plans/2026-08-28-merge-and-snapshots-addendum.md` §Review log.
Five decisions. **(1) A merge is a fold that leaves two kinds of memory
behind.** `store.merge_people` folds the source into the target under one lock
hold and one `_write_document`: facts through the store's own case-insensitive
dedupe, photo records *and* photo bytes (`stored_as` is photo-id-based, so the
move cannot collide), and — for both lists — an **interleave by timestamp,
newest-first, stable on ties** rather than a concatenation, because the
projection takes the newest ≤3 embeddings and ≤20 facts off the front and the UI
prints each row's own time. The target keeps its own `face_id` and adopts the
source's only when it had none; every id that does not end up primary lands in
`former_face_ids`, ids the source had itself inherited included, so a *chain* of
merges cannot forget the robot ids at its start. The source's name and aliases
become the survivor's `aliases`, normalized by `faces.normalize_face_name`
exactly as names are. Source person and directory deleted. **(2) One
normalized-name index over `name` + `aliases`.** `create_person`,
`rename_person`, merge and import-attach all ask the same index the same
question, so one normalized string reaches at most one person; renaming onto your
*own* alias is allowed and swaps (the merge's undo), onto anyone else's name or
alias is `DuplicateNameError` → 409. Concrete exception classes throughout, since
the API maps them: `PersonNotFoundError` → 404, `MergeError` → 400,
`DuplicateNameError` → 409. **(3) The changed-face test is redefined
store-wide**, and this **retires D-025's accepted three-slot re-block quirk**: a
known robot record is *changed* iff it holds an embedding present in **none** of
the mapped person's stored photos (synthetic included) — not merely absent from
the projected newest-3 window. Content the backend holds anywhere is known
content, so one import always clears the gate, and a push may legitimately
*collapse* several robot records (survivor plus inherited ids) into the single
projected one. The sync layer resolves robot names through aliases and robot ids
through `former_face_ids`; an attach under an alias keeps the primary link and
records the fresh robot id as a former one, or the next diff would report that
face as new again forever. Neither field is ever projected. **(4) D-013 is
amended (operator-directed):** **one** posed snapshot per enrolled person, taken
at the moment of explicit verbal enrollment — the person is knowingly posing into
the still-pose hold — written to `<instance>/face_snapshots/<record_id>.jpg` by
`face_snapshot.save_snapshot` through the ffmpeg binary the `imageio-ffmpeg`
wheel already ships (D-018), atomic tmp+rename, overwritten per re-enroll.
Recognition stays snapshot-free, no other path writes an image, and continuous
capture remains rejected; "no image is ever persisted" now describes
`faces.v1.json` itself, and the `remember_face` tool description says so. It is
**fire-and-forget**: the first accepted sample's frame is copied, the write is
scheduled into an owned task set and wrapped in `asyncio.to_thread` with a 10 s
subprocess bound, and the tool result never awaits it — a snapshot may never
fail, delay or raise into an enrollment. Realistic sizes: ~2.8–4 MB for the raw
HD frame copy, low hundreds of KB for the JPEG, one scp per enrollment; nothing
downscales, because this is the only photo of a person the system will ever have.
**(5) An imported snapshot is a *display-only* photo.** The import best-effort
scps the file for every face it applies (new, changed, attach) and stores it with
`display_only=True` — an explicit persisted flag, never inferred from "has bytes
and no embedding", which also describes an upload mid-embed. The projection skips
the flag **structurally**, so a picture can never take one of the three
recognition slots, and new bytes are sha256-deduped against every photo the
person already has, so a re-import adds nothing. The robot record id is matched
against the exact generated shape `^f_\d+_[a-z0-9]{6}$` **before** it is
interpolated into the remote path — `faces.v1.json` is a plain file on a robot
anyone can ssh into — and an id that fails, a missing file, or a failed transfer
all skip the snapshot **only**, never the face. **Deliberately not done:** no
cascade from `forget_face` (orphan files are harmless and overwritten on
re-enroll, matching the existing no-cascade posture); no backfill — nobody
enrolled before the deploy ever gets a picture; no downscale; no snapshot on any
recognition path. **Consequences to hold:** `face_snapshots/` must join the
`reachy-deploy` backup/restore manifest beside `people.v1.json` or the first
reinstall wipes every picture, and merging is Mac-side so it works the moment the
backend restarts, while snapshots need both the next deploy *and* a fresh
enrollment. **Verified against the unit suites only** — backend 213 passed with
ruff and `mypy --strict` clean, robot 1449 passed / 30 skipped, ruff and mypy
strict clean — with `BACKEND-IMPORT` (extended) and the new `ENROLL-SNAPSHOT` row
in `feature_list.json` as the live gate.

## D-027 — Engagement memory: a last-chat callback, and a consolidation pass (2026-08-29)

Operator direction after the first family session on the fifteenth install: the
robot remembers *facts* but not *conversations*, so a recognized person is
greeted with trivia instead of a follow-up. Plan and its three-round Codex log
(23 findings, 22 accepted, 1 accepted as a recorded limitation):
`docs/plans/2026-08-29-engagement-memory-plan.md` §Review Log. Six decisions.
**(1) Engagement is a prompt problem first.** The persona's `### remember`
section and the `remember` tool description now rank the *open loop* — a plan, a
coming exam, a song being written — above the stable trait, and explicitly allow
a fact to name another enrolled person (「牙牙是雲霓的女兒」); `### who_is_this`
gains one line telling the model to follow up on 「上次聊天」 or an ongoing thing
rather than reciting the memory list. No code path changes — facts are free text
already. The persona half is synced to the robot instance ahead of the wheel
(D-016); the `remember` description rides the next install. The identity-routing
tripwire (`test_identity_routing_clauses_pin_camera_vs_face_tools`) was re-pinned
onto the fact-fidelity wording (`facts as returned` / `never guess a name`) that
the same day's prompt fix introduced. **(2) The unit of memory is the visit, not
the session.** `ToolDependencies` gains `recognized_people: set[str]`,
`session_transcript: deque[tuple[str, str]]` (maxlen 40 =
`sleep_summary.TRANSCRIPT_MAX_ITEMS`, restated because importing it into
`core_tools` would be a cycle) and `sleep_requested: bool`. Neither container is
cleared on reconnect — deliberately unlike `current_person`, which is
per-session (D-025 §3): a dropped websocket is not a new visitor. Every site
that sets `current_person` (boot wake, the extended window, every recognized
`who_is_this`) also adds the name to `recognized_people`. Transcript recording
happens at exactly **two** sites — the accepted user final and the assistant
final — and two neighbouring pushes are excluded on purpose: the party-mode
**denied** ambient turn (speech the robot decided was not addressed to it) and
the solo-barge **rolled-back** backchannel (a 「嗯」 the barge logic
un-committed). Both exclusions came out of the Codex rounds; neither is
conversation. **(3) `上次聊天` is a text convention, not a schema field.**
`PersonFact` gets no `kind` — one would ripple through `backend/store.py`,
`projection.py` and the sync diff, and D-013's `memory.v1.json` contract is
locked. The fact reads `上次聊天（M月D日）：<summary>` and the **prefix alone is
the supersession key**. Being newest-first it lands inside the
`FACE_GREETING_FACTS` (6) facts the boot greeting and `who_is_this` already
inject, so the callback needed **zero** greeting-code change. Supersession is
ADD-then-FORGET, so a failure between the two leaves a duplicate and never zero
— with a FORGET-first branch in exactly two cases: at the 20-fact cap
(add-first would evict a *real* fact) and when an old fact's key is contained in
the new one. The second is not theoretical: `forget_person_fact` matches on a
**case-insensitive, whitespace-collapsed substring, newest-first**
(`people.py:394, 405`), so a same-day re-sleep — and every case- or
whitespace-only variant of it — was a proven silent delete of the fact just
written. Every guard is therefore keyed through
`normalize_memory_text(text).lower()`, the exact key `forget` matches on, and
all four variants are regression-tested. **(4) The summary runs at shutdown,
gated on sleep, and never raises.** `HuggingFaceRealtimeHandler.shutdown()` is
awaited on a live loop, so async work completes there — but it also runs for
settings and backend restarts (`console.py:307`, `:697`), which are mid-visit.
So the `go_to_sleep` closure in `main.py` is the **only** writer of
`deps.sleep_requested`, and the summary runs only under it, once
(`_sleep_summary_done`: `shutdown()` can legitimately run twice, its own call
site plus the session `finally`). It is placed **after** `on_session_shutdown`
and before `connection.close()` — the call can take seconds and the daemon would
play music through all of them with Reachy already in the sleep pose — and that
ordering is pinned by a test, not by a comment. One `gpt-5-mini` call
(`MEMORY_LAST_CHAT_MODEL`), `MEMORY_LAST_CHAT_TIMEOUT_S` 8.0 s clamped 1–30,
`MEMORY_LAST_CHAT_ENABLED` as the kill switch, and the client is built **and
closed** by the writer itself through `hanova.images.build_client` rather than
borrowed, so it cannot close a client out from under its owner. Every failure —
no client, timeout, non-object JSON, a name off the list — logs an exception
*type* and returns 0: memory must never break going to sleep. **(5)
Consolidation is an operator command, not a service.**
`companion_backend/scripts/consolidate.py` over `backend/consolidate.py` hands
the model one person's whole fact list and takes back a merged, de-contradicted
(「以前…，現在…」), usefulness-ranked one. Dry run by default, and the printed
unified diff **is** the write: `after` is normalized and deduped through the
store's own rules, so a preview can never show three items where two land. A
model answer is validated whole or refused whole — half a rewrite applied over
somebody's memory deletes the other half — and a refusal costs that person
nothing. Writes go through the new `store.replace_facts(...,
preserve_updated_at=True)`, the store's only **in-place** writer: a background
pass over everybody must not reshuffle projection's top-12 recency ranking
(`projection.py:104`), and the stored *position* matters as much as the
timestamp because that sort is stable. `texts[0]` is the newest and that
ordering is pinned by a round-trip test through projection into the robot's
prepending writer. The Mac store stays uncapped; only projection trims to 20.
**No scheduler** (YAGNI; launchd is a later choice). And because `store`'s lock
is process-local (`store.py:93`), the CLI **fails closed**: it probes
`:8710/api/config` on every plausible bind — loopback, `COMPANION_BACKEND_HOST`,
and the live `tailscale ip -4`, because the documented production bind is the
*tailnet IP* and loopback alone proves nothing — and only a refused connection
on all of them lets the run continue; an answer, a timeout, a TLS error all exit
3. Exit codes are 0 done / 1 refused or failed / 2 no OpenAI client / 3 backend
up-or-unproven. `--import-first` and `--push-after` reuse `backend/robot.py`
directly so the whole round trip runs with the backend stopped, in the only safe
order (import, consolidate, push); an empty store is never pushed, because a
push projects and would clear the robot's faces. **(6) The callback fact is not
the model's business — and that rule is also a repair.** Every `上次聊天` fact is
popped before the prompt is built, any the model hands back carrying that prefix
is dropped (an invented callback is a callback to a conversation that never
happened), and only the newest popped one is put back at position 0, the body
taking the rest of the robot's 20 slots. That keep-newest dedupe heals a real
sync hole: robot-side removal detection is disabled at the 20-fact cap
(`backend/robot.py:548`, where eviction and deletion are indistinguishable), so
the Mac can retain a stale callback and push it straight back — and
`test_full_sync_cycle_heals_stale_last_chat` pins the whole cycle. One boundary
restated here because it bit twice: `reachy_companion.config` runs
`load_dotenv(override=True)` at **import** time (`config.py:305`), so backend
and CLI code must never import a robot module that reaches it — `LAST_CHAT_PREFIX`
is restated in `backend/consolidate.py` rather than imported, and a test pins the
restatement to the robot's own constant. **Accepted limitations:** a stop issued
from the dashboard or the mobile app writes **no** summary — only the voice
`go_to_sleep` sets `sleep_requested`, and voice sleep is the normal end of a
visit; a multi-person visit gets **topic-level** summaries only, because the
transcript carries no speaker identity and the prompt forbids attributing an
utterance to anyone the transcript does not name (diarization is a non-goal);
cross-person links written into facts surface **one-sided**, since retrieval is
per-person by design (PRD non-goals); and `consolidate.run` assumes **exclusive**
store access — the CLI's probe guard is what provides it, and nothing else may
call `run` while the server serves. **Deliberately not done:** SQLite or any
embedding retrieval / `recall_about_person` tool; a scheduler; Mem0/Zep/Letta; a
`kind` field on `PersonFact`; raising the 12-people or 20-fact caps; a new
conversational tool (the 41-tool array does not grow); speaker diarization. All
of it is post-POC per the plan's §Non-goals and PRD §9. **Verified against the
unit suites only** — robot **1468 passed / 30 skipped**, backend **267 passed**,
ruff and `mypy --strict` clean on both sides; `mypy tests/` on the backend runs
against a known baseline (12 errors on `main`, 17 here, the five new ones the
same `attr-defined` monkeypatch-target class `test_robot_sync.py` already
carries). The three `MEMORY-LAST-CHAT` / `MEMORY-OPEN-LOOPS` /
`BACKEND-CONSOLIDATE` rows in `feature_list.json` are the live gate, and the
robot half of it needs the **sixteenth install** — only the persona edit is live
today.

**Amendment (2026-08-30, final whole-branch review).** Both halves of the record
above had a guard that was open, and both are now closed. **(a) The visit is a
time window, not the whole app run.** §(2)'s two containers span different
things — `recognized_people` is unbounded and spans the run, `session_transcript`
is its last 40 lines — so a robot left awake all day gave *every* name it had
ever recognized a summary of the *evening's* tail: the person greeted at 09:00
got tonight's visitor's topics written into their 上次聊天 fact, and read back to
them at the next greeting. So entries are now stamped with `time.monotonic()`
(§(2)'s `deque[tuple[str, str]]` is `deque[tuple[str, str, float]]`),
`ToolDependencies` gains `recognized_at: dict[str, float]`, and
`record_recognition(name)` is the single sanctioned writer of both containers —
all three recognition sites call it, and the LAST sighting wins. Before building
the prompt, `write_sleep_summaries` keeps only the guests the tail can honestly
speak for: **once lines have been evicted**, a guest must have been last seen
at-or-after the oldest surviving line; while nothing has scrolled out the tail
*is* the whole run and nobody is filtered. An empty roster returns 0 before the
client is built, so an all-stale run costs no token. Two deliberate softenings,
both fail-open: `record_transcript` refreshes the speaker's stamp (talking is
presence — otherwise a long visit, the visit most worth a callback, would end
with no summary at all, its boot recognition having scrolled out), and a name
with no stamp behind it is kept, since no stamp is no evidence of staleness. The
speaker is `current_person` when there is one, and otherwise the **sole** guest
on the list: `_run_realtime_session` clears that label on *every* session
including reconnects (`huggingface_realtime.py:1982`) and the wake checks that
set it are one-shot per handler, so a dropped websocket leaves a live visit
unlabelled — with exactly one person known this run the talking can only be
theirs. With **two or more** known and no label, nobody's stamp refreshes:
guessing whose line it is would recreate the very leak this closes. **Residuals,
deliberate:** a guest is dropped once 40 transcript lines have elapsed since
their last recognition *or* last heartbeat — **whether or not they are still in
the room speaking**, because the heartbeat follows the label and there is no
diarization (a second guest in an unlabelled multi-person visit is therefore the
case that loses a callback); and in the other direction, while the tail is not
yet full an hours-old guest is still summarized, because their own lines are
still in the transcript being summarized. **(b) The consolidation
guard now asks the kernel first.** §(5)'s probe list is a *guess* at addresses,
and it missed the LAN bind: `COMPANION_BACKEND_HOST=192.168.x.x ./run.sh` in
another shell puts that variable in *that* shell's environment, `tailscale ip
-4` never reports a LAN address, and so every candidate refused and the guard
failed **open** — the one direction it must never fail. `backend_objection` now
runs `lsof -nP -iTCP:8710 -sTCP:LISTEN` **before** the HTTP probes (cheaper, and
it sees every bind); any listener is an objection naming the command that holds
the port. A missing or unhappy `lsof` is explicitly **not** a refusal — failing
closed on an absent binary would strand operators and buy nothing, because the
probes below are the floor and already fail closed. The README's §Consolidation
carries both, plus the reminder to export `COMPANION_BACKEND_HOST` in the CLI's
own shell when the server runs with a custom bind. Suites after the amendment:
robot **1480 passed / 30 skipped** (`test_sleep_summary.py` 19 → **31**),
backend **271 passed** (`test_consolidate.py` 37 → **45**), ruff and
`mypy --strict` clean on both sides. `mypy --strict tests/` on the backend moves
17 → **25** against its known baseline, every new one the same `attr-defined`
monkeypatch-target complaint about `cli.shutil` / `cli.subprocess` the file
already carried eight times. Still **no on-robot run**: both fixes ride the
sixteenth install, and the visit window adds a second negative control to
`MEMORY-LAST-CHAT` (two people hours apart, only the recent one summarized).

## D-028 — Name-gated barge-in, turn patience, and an honest interrupted context (2026-08-30)

Operator ask of 2026-08-30: Reachy should barge in only when addressed ("like a
human, listen for barge-in if 'REACHY' is mentioned"), should not rush to reply
"before speaker is silent", and should stay talkative in character without
"obviously speaking too much". Research: `docs/research-realtime-api-2026-08.md`;
compact summary of what changed: `docs/human-like-conversation.md`. Plan and its
three-round Codex log (26 findings — 23 accepted outright, 3 accepted in part or
rejected with a recorded reason):
`docs/plans/2026-08-30-name-gate-patience-plan.md` §Review log. Eight decisions.

**(1) The name gate is on by default, and it gates interruption only.**
`REALTIME_SOLO_NAME_GATE` (default 1) makes a paused solo reply commit only when
`_gate_text_accepts(text)` says the words address the robot: a control phrase
(停/閉嘴/stop — checked first and always winning, gate on or off) or one of
`REALTIME_PARTY_ADDRESS_NAMES`, the same list party mode and the transcription
keyword bias already use. Anything else rolls back and the sentence resumes
where it left off (journal `solo barge rolled back (unaddressed)` /
`(backchannel)`). `0` restores the pre-gate substantive-transcript rule, which
stays shipped. **The scope is deliberate:** an unaddressed turn is still
transcribed, still committed and still answered whenever Reachy is not already
speaking — the gate decides who may take the floor *away*, not who gets an
answer. There is no server-side primitive to lean on (research §4): no wake
word, nothing like "respond only when addressed", so name gating is necessarily
client-side on transcript text, and it slots into the pause-then-decide machine
D-023 already built. Latency lever: `_maybe_commit_on_partial(partial, item_id)`
commits the moment a *partial* delta carries the name, without waiting for
`transcription.completed`. Building it exposed a latent bug — the base partial
accumulator kept only the newest fragment (`deltas = [delta]`, snapshot
semantics), so a name split across chunks (瑞 + 奇) could never match; the OpenAI
subclass now appends, because GA deltas are incremental. With our shipped
`gpt-transcribe` the partials effectively arrive post-commit anyway, so that
fast path is really staged for `gpt-live-transcribe` +
`REALTIME_TRANSCRIPTION_DELAY` (unset by default, the server's own default
standing).

**(2) An unaddressed pause is bounded, and resuming *through* the chatter is the
requested behavior, not a defect.** With the gate on, sustained speech proves
nothing — a name can only arrive by transcript — but an unaddressed 30-second
side conversation must not hold the reply hostage either. `REALTIME_BARGE_MAX_PAUSE_MS`
(default **4000**) is the cap: when it fires the reply resumes and Reachy keeps
talking while the room talks past it (`solo barge pause hit its cap with no
address; resuming reply`). Codex read the resume-while-speech-is-still-open as a
defect; **rejected as a defect, accepted as a doc gap** — it is exactly what a
person telling a story does, and decision 3 is what makes it safe. `0` disables
the gate-on pause entirely, leaving the late interrupt as the only way to stop a
reply. `REALTIME_BARGE_CONFIRM_MS` therefore becomes a **gate-off-only** knob: it
commits nothing while the gate is on, and still governs the
`REALTIME_SOLO_NAME_GATE=0` path, where it must outlast the VAD silence window
(now **1600** over 1000).

**(3) The late interrupt is what makes the cap safe, and eligibility is decided
at speech onset.** `_late_solo_interrupt` fires when a *committed* turn addresses
the robot while it is still audible and the pause is already over — rolled back
at the cap, swallowed by the post-barge cooldown, or never armed — because
otherwise the gate's worst case is Reachy talking over the person who just called
its name. The permissive branch (no resumed id ⇒ cancel) is kept honest by
`_barge_late_eligible`, set in `_solo_speech_started`'s client-barge branch as
`self._robot_audible()` **at onset, before the cooldown return**, so both the
cooldown-suppressed and the pause paths capture it while a turn that started in
silence records False. That design is a **review ruling against the plan text**:
Codex round 1's finding-6 rule protected the cooldown case but let an idle
addressed turn cancel its *own* answer, since with `gpt-transcribe` the answer's
`response.created` routinely precedes `transcription.completed`. Eligibility is
deliberately **not** cleared at `response.done` — a reply keeps draining out of
the speaker long after that event, and that gap is precisely when 「停」 over a
resumed reply arrives; staleness is bounded because the next onset rewrites the
flag. It *is* cleared everywhere the resumed id is cleared, in
`on_external_interrupt`, and on `set_party_mode` flips (a stale value must not
survive a party→solo flip). The late path arms the barge watchdog for the same
reason a committed barge does — with `interrupt_response=false` the auto-response
of a turn that commits mid-reply "may fail to create", so an addressed turn could
otherwise end in silence — and it honours `REALTIME_SOLO_CLIENT_BARGE=0`. Journal:
`late solo interrupt (name|control phrase) on committed turn`.

**(4) Every committed interruption truncates the model's copy of the reply; no
rollback path ever may.** On **WebSocket** the server never trims an interrupted
reply (WebRTC and SIP get it for free), and neither we nor upstream Pollen ever
sent `conversation.item.truncate` — so after every barge the model believed it
had said the whole reply, and then talked as if it had. That is a real driver of
"speaks too much / repeats itself". All three commit paths now send it: the solo
commit, the party barge, the late interrupt. Truncation deletes the item's
transcript server-side and cannot be undone, so **no rollback path may reach it**
— rollbacks resume the audio. `_heard_audio_ms()` is `enqueued − outstanding −
device buffer − 300 ms slack`, floored at 0, always rounding **DOWN**, because an
`audio_end_ms` above the item's real duration is a server error: undershoot
deletes a fragment the user actually heard from context, overshoot loses the
whole truncate. The solo path stashes `(item_id, heard_ms)` at pause time and truncates the stash in
both commit branches — the answer-already-live branch included, since that
paused reply's tail was still dropped — because by commit time the flush has
zeroed the drain counters and `_audio_item_id` may have moved on; the party and
late paths have no pause, so they measure live, ahead of the flush. Three
accepted biases, recorded rather than fixed: `audio_drain.outstanding_s()` is
**global** (there is one sink) while `_audio_item_enqueued_ms` is per item, so
residue from an earlier item can only make the figure *smaller* — under-truncate,
the safe direction; true per-item accounting would need item identity plumbed
through `console.play_loop`'s sink handoff, disproportionate for a POC. On the
pause path the device-buffer term is subtracted from a figure the pause already
froze, so it double-counts and can **over-cut by up to ~1.3 s per barge** — again
the safe direction. And a multi-item reply truncates only its **last** item; the
earlier items keep their full text in context, which is likewise safe.

**(5) The audio-item tracker resets on item change, not on `response.created` —
a second ruling against the plan text.** The plan mandated clearing
`_audio_item_id` on `response.created`; the implementation review showed that
opens a reachable no-truncate hole in the tool-heavy path (a second response
created after a tool call while the first response's audio still plays → the
barge stashes `(None, 0)` → nothing is truncated, the exact symptom this wave
exists to remove). The reset now happens when a delta arrives carrying a
*different* item id, which covers every case the other one covered. Residual,
accepted: a fully drained item keeps its id until the next item's first delta, so
a barge inside that window sends a harmless truncate at about `duration − 300 ms`
of an item nobody is still hearing. A delta with no item id no longer accumulates
into the previous item's tally.

**(6) Patience is three numbers and one pin.**
`REALTIME_VAD_SILENCE_DURATION_MS` 800 → **1000** (the API's own default is 500)
so a Mandarin mid-sentence pause of about a second does not commit the turn; past
roughly 1100 ms the robot reads as sluggish rather than patient, and that is the
practical ceiling. `REALTIME_BARGE_CONFIRM_MS` 1400 → **1600** in step with it,
keeping the gate-off rollback branch reachable. `reasoning.effort` is pinned to
**low** (`REALTIME_REASONING_EFFORT`; `off` omits the field entirely) — gpt-realtime-2.x
reasons before it speaks and `low` is OpenAI's documented voice-agent
recommendation, so pinning stops a future server-side default change from
silently adding pre-speech latency. The field is **not** in the installed SDK
TypedDict, so it rides a runtime-dict cast, and the one-shot session-config retry
**drops it** along with the transcription upgrade: a rejection does not say which
field the server refused, and losing the effort pin on a degraded session costs
latency while a mute robot costs everything. Live mitigation if it is ever
rejected on device: `REALTIME_REASONING_EFFORT=off`; the tell in the journal is
`session.update rejected; retrying with legacy transcription shape`. The other
patience mechanism, `semantic_vad` + `eagerness=low`, is better on paper —
eagerness sets a *maximum* wait (low ≈ 8 s, medium ≈ 4 s, high ≈ 2 s), not a
fixed delay, so a finished-sounding sentence still turns over fast — but it is
not documented as Mandarin-tuned, so it stays one env flip away for the
`VOICE-SEMANTIC-VAD-AB` live trial rather than shipping blind.

**(7) `max_output_tokens` is a rail, not the brevity mechanism — and it never
clamps silently.** `REALTIME_MAX_OUTPUT_TOKENS` defaults to **900**; at roughly
20–25 output tokens per spoken second that is about 40 s of speech, and
`inf`/`off`/`0` removes the ceiling. Hitting it cuts the reply **mid-word** with
no wrap-up sentence and no error anywhere, so a `response.done` whose status is
not `completed` is now logged — `Reply cut off by REALTIME_MAX_OUTPUT_TOKENS
(status=incomplete)` at WARNING, every other non-completed status at INFO. Seeing
that warning in normal conversation means the rail is too tight, not that the
robot is verbose. A malformed value warns and falls back, an out-of-range one
warns and clamps: **clamping silently was the review's one Important finding** —
`-5` is a one-token, effectively mute robot, and "every knob degrades with a
warning" is this file's rule. Brevity itself is prompt work. The hardening block
gains a 回答長度 section teaching **calibration**, not a cap — 長度跟著內容走: a
one-line answer where one line suffices, a real explanation or story where the
topic deserves it — after the operator ruled (2026-08-31) that a flat
one-to-two-sentence rule is "over strict". What it cuts is filler: repeating the
speaker, restating itself, unasked background, reading tool data verbatim, more
than one clarifying question at a time, and 「讓我想想」-style preambles, which
gpt-realtime-2.x generates by default. `persona.md` gains one matching
no-preamble line and keeps its own calibration lines untouched.

**(8) The confirm-vs-silence startup warning now only fires where it can bite.**
`warn_if_barge_confirm_races_vad()` used to compare the two values
unconditionally. It is suppressed with the name gate on (the confirm timer
commits nothing there, so there is no dead branch to warn about) and under
`REALTIME_VAD_TYPE=semantic_vad`, where the server ignores
`REALTIME_VAD_SILENCE_DURATION_MS` entirely — the comparison was against a value
with no effect, and that known edge in `progress.md` is retired by this wave.

**Rejected alternatives.** Solo `create_response=false` plus an explicit client
`response.create` (party mode's shape): it would put every solo *answer* behind
our gate, so a missed name would cost the user a reply rather than an
interruption — the inverse of decision 1's scope. An acoustic wake word: the real
primitive, but it means an on-device spotter (LiveKit ships `livekit-wakeword`),
and short names like "Reachy" degrade spotter accuracy — out of POC scope, while
transcript gating fits the machine we already run (research §4).

**Verified against the unit suites only** — robot **1571 passed / 30 skipped**,
`ruff check .` and `mypy --strict src` clean. The five live rows
`VOICE-NAME-GATE`, `VOICE-LATE-INTERRUPT`, `VOICE-TRUNCATE`, `VOICE-PATIENCE`
and `VOICE-BREVITY` in `feature_list.json` are the gate, and all of them ride the
**seventeenth install**; `persona.md` changed, so it additionally needs the
operator's scp + sha256 re-sync (D-016) to reach the robot at all. Residual risks
if they cannot be exercised on device: live acceptance of `reasoning.effort` and
of the `status_details` shape; on-robot acceptance of our `audio_end_ms`
(community reports of partial trims — research §2); semantic-VAD behavior on
Mandarin; and `gpt-live-transcribe` partial latency.

## D-029 — Conversation modes, a client-driven answer gate, and the tool diet (2026-08-31)

Operator ask of 2026-08-31, in three parts: Reachy should have named
conversation *modes* it can be switched between by voice (one-on-one, group,
and a quiet meeting scribe); it should stop answering things nobody said to it;
and it should pick the right tool, after 「轉到右邊去看看有誰」 kept selecting
`camera` instead of moving the head. Two on-robot defects rode along: a goodbye
cut off mid-sentence by the sleep pose, and 2.x preambles playing out loud.
Research: `docs/research-mini-tool-calling-2026-08.md`; the plumbing survey the
plan was built on: `docs/survey-conversation-modes-plumbing.md`. Plan and its
three-round Codex log (45 findings — 3 Critical / 27 Important / 15 Minor, **45
accepted, 0 rejected**):
`docs/plans/2026-08-31-conversation-modes-plan.md` §Review log. Nine design
decisions, five open questions, one post-review operator amendment.

**(1) A three-valued enum replaces the boolean, and `_party_mode` survives on
purpose.** `ConversationMode` (`conversation_mode.py`) is `ONE_ON_ONE` /
`GROUP` / `RECORD`, and `set_party_mode` becomes `set_conversation_mode`. But
`_party_mode` is *kept*, as a read-only property returning
`self._current_mode() is not ConversationMode.ONE_ON_ONE`. A dozen call sites
branch on it and every one asks the same binary question — debounced room
barge-in and a gate at `transcription.completed`, or the solo pause-then-decide
machine? RECORD wants the room answer at all of them, so rewriting each site to
a three-way branch would have been twelve chances to get one wrong for no
behavior change. Sites whose behavior genuinely differs per mode read
`_conversation_mode` instead. The property's `getattr` default is deliberately
`ONE_ON_ONE`, not `DEFAULT_MODE`: the contract it preserves is
`getattr(self, "_party_mode", False)`, i.e. a handler with no mode state at all
(tests construct via `__new__`) emits the solo config exactly as it did before
this wave.

**(2) Interruption and answering are two gates, not one.** D-028's
`REALTIME_SOLO_NAME_GATE` decides what may take the floor *away* from a reply
in progress. This wave adds `REALTIME_ONE_ON_ONE_ANSWER_GATE` (`open` default,
`name_only` fallback), which decides what gets a reply *at all* in
一對一聊天模式. They are separate concerns and are now separate knobs; the deny
line is `one-on-one gate: no answer for a non-substantive turn`, alongside
GROUP's `party gate: denied ambient turn` and RECORD's `record gate:
transcribed without answering`.

**(3) `create_response=false` in every mode, so the client owns every answer.**
Party mode already did this; solo did not, and the difference was the pile-up:
the server auto-answered a turn the client had *just* rolled back as an
unaddressed barge, so talking over Reachy queued a second full answer behind
the resumed reply. With the flag off everywhere, a turn is answered only by
`_safe_response_create()` after its mode's gate accepted it. The cost is one
queue hop of latency per turn versus server auto-answer — party mode's week of
use says that is acceptable, and it is measured on-robot by
`VOICE-NO-DOUBLE-ANSWER`.

**(4) The answer gate got its OWN environment variable, and that is the whole
point (Open question 1).** Overloading `REALTIME_SOLO_NAME_GATE` to mean "and
also only answer when named" was the obvious economy and is exactly wrong here:
the instance `.env` on the robot sets that variable explicitly, and the deploy
ritual restores `.env` from backup on *every* install. An overloaded knob would
therefore have re-flipped 一對一聊天模式 to name-only answering on every deploy
— silently, forever, with no line in any diff to explain it. A new variable
that nobody's `.env` mentions defaults cleanly and costs one row in a table.
**Consequence for the deploy: no `.env` surgery is owed by this wave.**

**(5) Mode survives a reconnect; the boot posture is `GROUP` (Open question 2,
plus the operator amendment).** A dropped websocket mid-meeting must not
silently end 紀錄模式, so `_conversation_mode` is deliberately *not* reset by
`_party_reset_for_new_session()` — only the per-turn state is (follow-up
window, open-speech flags, barge timers), for the research doc's SAS carry-over
hazard. What a *settings or backend restart* does is different, and is covered
in decision 6. **The boot default is 多人聊天模式**, by explicit operator
instruction applied after the review closed: the robot sits in a room with
several people in it, and one that wakes up ready to answer every overheard
sentence is the precise failure party mode was built to fix. It is now
`REALTIME_DEFAULT_MODE` (`_boot_conversation_mode()`, values through
`parse_mode`, default `group`); `record` is accepted but logs a warning,
because a robot that boots silent looks exactly like a robot that failed to
start. `REALTIME_PARTY_DEFAULT` is **deprecated-superseded**: it is no longer
read at all, and setting it while `REALTIME_DEFAULT_MODE` is unset logs a
warning naming the mode actually booted. Its old truthy meaning is now the
default, so `=1` lands where it asked; `=0` is the case that stings, and the
warning names `REALTIME_DEFAULT_MODE=one_on_one` as its replacement. The
amendment changed a default, not a mechanism — no gate, session-update,
toolbox, sleep or record-log behavior moved with it — so it did not reopen the
review.

**Amendment 2026-09-04 — the boot posture is 一對一聊天模式.** Operator
instruction after three days of live use: every session opened with the same
spoken switch out of 多人聊天模式, and the 09-04 session's own transcript
shows one person addressing the robot directly throughout. `DEFAULT_MODE` is
now `ONE_ON_ONE`; `REALTIME_DEFAULT_MODE=group` restores the room posture,
and the dead-knob warning now names that value as the replacement for
`REALTIME_PARTY_DEFAULT=1` (the case that stings flipped with the default).
The `set_conversation_mode` description and its `mode` enum text moved "the
mode Reachy starts in / 開機預設" to `one_on_one` (instructing rung 1 — the
description is where the model reads the boot posture). Mechanism untouched
again; the robot's instance `.env` carries the value explicitly so the
still-installed v1.22.0 wheel boots the same way before the next install.
The reasons for the 08-31 GROUP default stand for a room; they no longer
match how the robot is used. Related, not changed here: the interruption
gate (`REALTIME_SOLO_NAME_GATE`) still applies in solo mode — see
`docs/rca-solo-interrupt-2026-09-04.md`.

**Amendment 2026-10-31 — the boot posture is 多人聊天模式 again, and a face
alone no longer passes.** Operator instruction after a morning with several
people in the room: Reachy should answer only when someone calls it, not
everything it hears. The 07:12 local session that morning (一對一, five
minutes) answered side conversation — 「你要自己注意時間喔」, 「不是別人設，
是我設的」 — and room speech cut its replies off about a dozen times.
`DEFAULT_MODE` is `GROUP` again, and the instance `.env` carries
`REALTIME_DEFAULT_MODE=group`. The GROUP gate's face path
(`REALTIME_PARTY_FACE_GATE`, Task 7) now defaults **off**: the family sits
facing the robot while talking to each other, so an engaged face says nothing
about who a sentence is for. What still passes in GROUP: a control phrase, an
address name, and the 20 s follow-up window after an accepted turn, so a person
who called Reachy can keep talking without repeating the name. The name list
is unchanged: the journal since 10-27 has 20 turns calling Reachy and the list
caught 19. The miss, 「里娜」, is deliberately not added because it is close to
a family member's name. The dead-knob warning now names `one_on_one` as the
replacement for `REALTIME_PARTY_DEFAULT=0`. Tool text: the start-mode label
moved to `group` in `set_conversation_mode` (description and enum).
Unchanged: GROUP barge-in is still by persistence
(`REALTIME_PARTY_BARGE_CONFIRM_MS`, 1.6 s of speech over a reply), not by name.

**(6) `record_log` at 2000 and `session_transcript` at 40 are different data,
not two sizes of the same data.** The D-027 transcript is forty accepted turns
feeding a per-person 「上次聊天」 callback. A meeting record is the opposite on
both axes: it wants every line anyone said — *especially* the ones the answer
gate declined — and forty lines is a few minutes. So 紀錄模式 gets its own
deque, in memory only, never written to disk and never exported (PRD non-goal:
long-term memory). It is cleared when the mode is left and again at the sleep
that ends the visit — and, per P1-5, **not** on a settings/backend restart,
which D-027 already treats as mid-visit; throwing away a meeting that was still
happening would be worse than keeping it. **The accepted cost, recorded:** such
a restart drops the mode back to the boot default, so recording *silently
stops* while the log survives, and a second 紀錄模式 appends to the abandoned
log with an unmarked gap between the stretches. The summarizer prompt is told
the truth about this rather than guessing at seams from timestamps. Mode
persistence across restarts is the obvious follow-up and is deliberately not in
this wave.
**RECORD presence heartbeat (Task 4 ruling).** A *user*-role room-log line beats
D-027's `touch_presence`, because in 紀錄模式 the answer gate declines the
meeting's speech before `record_transcript` is ever reached — a room that talked
for an hour would otherwise look to `write_sleep_summaries` like a room whose
people were last seen at the boot greeting. An assistant line does not: the
robot's own voice is no evidence that anybody is still in front of it. And
`session_transcript` is deliberately *not* fed from the record log — the sleep
summary's input stays "turns the robot actually took part in".

**(7) RECORD's tool allowlist is six local names, and the `[OFFICIAL]`
under-20-tools rule is why it is a list at all.** `set_conversation_mode`,
`summarize_conversation`, `go_to_sleep`, `wait_for_user` — the four the model
uses — plus `task_status` and `task_cancel`, which are `SystemTool` values the
background tool manager injects into every profile and which the model needs to
follow up a long-running call (Open question 4: hiding them would break the
tools that *are* allowed). Everything else is excluded through the registry's
existing `exclusion_list` seam, so nothing in the tool pipeline had to learn
about modes. **`EXTRA_TOOLS` are never hidden in ANY mode, RECORD included**
(P2-8): an MCP tool belongs to no toolbox, so no `open_toolbox` category could
bring it back, and hiding it would strand it for the whole meeting. Every count
in this record is therefore "plus any `EXTRA_TOOLS`".

**(8) `look_around` is one composite tool, and it reports
`direction_requested`, not `direction_moved` (P2-2).** The selection failure was
the right tool present but not ranked first — `move_head` losing to `camera` on
「轉到右邊去看看有誰」 — so the fix is a single tool that does both, in order,
rather than a prompt teaching the model to chain two. It calls
`clear_move_queue()` first so its move is not stuck behind an older one. The
field is named for what the motion API can attest and nothing more: `MoveHead`
returns on *queueing*, `MovementManager` publishes no accepted/completed
signal, and `set_hold_still` can drop a queued move silently — so the tool can
honestly say where the head was *sent*, never that it arrived, and the
description tells the model to describe the returned picture rather than assert
completed motion. Three outcomes are spelled out separately: move failure (no
direction field), capture failure (direction + error, no image), success.
「看一下你後面」 was removed from both `look_around`'s and `camera`'s
descriptions (P2-4) — there is no `behind` in the schema and body rotation is
out of scope — and a test asserts neither 「後面」 nor "behind" survives. The
image-attachment path was generalized in the same pass (P2-1, Critical): the
handler keyed the attach site on `tool_name == "camera"`, so `look_around`'s
picture would never have reached the model and its base64 would have been dumped
into the tool JSON. Both the sanitizer and the attach condition now key on
`"b64_im" in tool_result`, for any tool.

**(9) Going to sleep is silence → wait → drain → pose, and silencing comes
first (P2-10 Critical, then round 2's 2a-6).** `go_to_sleep` runs from the tool
worker *before* `response.done`, so `is_audible()` could be false while the
goodbye was still being generated and the robot lay down mid-sentence. The fix
is a bounded `wait_for_reply_finished()` seam on `_response_done_event`. The
*order* then mattered more than the wait: waiting first left the microphone live
for up to ten seconds, which is how a repeated 「睡覺吧」 or the goodbye's own
echo opened a turn nobody would answer. So `quiesce_for_sleep` is split —
`begin_sleep_quiesce` (mute the mic, disarm the barge machine) runs first, then
the bounded wait, then `wait_for_speaker_quiet`, then the pose. Journal order,
which is the verification contract:

```
Tool call: go_to_sleep
sleep quiesce: microphone muted
sleep quiesce: barge machine disarmed
    (the bounded wait for the reply to finish — silent unless it overruns, and
     then `go_to_sleep: the goodbye response did not finish in time`)
Going to sleep before stopping conversation app.
sleep quiesce: speaker quiet after N.Ns
    | sleep quiesce: drain cap reached after N.Ns with audio still playing
    (the pose, only after that)
```

**It never flushes.** The quiesce silences *inputs* and waits for the speaker;
nothing on this path drops queued audio, because the whole purpose is to let the
goodbye finish. `SLEEP_GOODBYE_DRAIN_CAP_S` (default 6.0) exists only so a stuck
drain estimate cannot hold the robot awake, and the cap branch says so out loud
rather than logging "speaker quiet" over audio that is still playing (P2-11).
**The seam is loop-aware** (2a-5): the inactivity path runs `GoToSleep` via
`asyncio.run` on a daemon thread, so `wait_for_reply_finished` captures
`_handler_loop` at session start, awaits directly when already on it, marshals
via `asyncio.run_coroutine_threadsafe` with the same bounded timeout otherwise,
and reports success when the loop is gone.
**Two defects found during implementation, recorded because neither was in the
plan.** First, the plan had `begin_sleep()` set `go_to_sleep_requested` — that
event is the pose closure's own duplicate latch, so claiming it in the quiesce
would have made the very sleep it was preparing return `already_requested`, for
every voice sleep. `begin_sleep` therefore sets only `deps.sleep_requested`
(D-027's flag, idempotent) and runs the quiesce. Second, nulling `_handler_loop`
in the receive loop's `finally` strands the *live* session: a replacement session
captures the loop near the top of `_run_realtime_session`, before it publishes
its connection, so a dying session's `finally` landing in that window nulls the
loop the live session just captured — after which `wait_for_reply_finished`
short-circuits `True` for the rest of that session and the goodbye is cut off
again. The field is now nulled only in `__init__` and `shutdown()`; the session
`finally` still *sets* `_response_done_event`, conn-guarded, so a session that
dies mid-response does not leave the sleep path burning its whole timeout
(round 3, finding 2).

**Design decision 9 — one ordered, acknowledged, single-flight session update.**
Four review findings (P1-1, P1-3, P1-4, P2-9) were ruled one defect family and
fixed once. `_apply_session_update(build_session, what=…)` takes a **builder**,
not a payload, and holds `_session_update_lock` across ticket check, payload
build, waiter install, send and acknowledgement wait as one uninterrupted region
— taking the lock twice (2a-1, Critical) let a newer flip overtake an older
payload between them and made the monotonic ticket worthless. Every live-session
caller goes through it — `_push_mode_update`, `_push_turn_detection_update`,
`change_voice`, `apply_personality` — because `session.updated` carries no
client `event_id` and an uncorrelated ack would otherwise resolve somebody
else's waiter. The one exemption is the initial `session.update` in
`_run_realtime_session`, which runs before the receive loop exists. A client
`event_id` *is* stamped, because an `error` names the event it rejected, and
that is how a rejection is told apart from an unrelated server error — resolving
the update's waiter and `continue`ing, never touching the response-create path.
`set_conversation_mode` and `open_toolbox` **await** it: the model's confirmation
sentence, and any tool call right after it, must run under the mode being
confirmed. Every update logs `Tools in session (<mode>): [...]`, because the
startup-only `Tools to be used in conversation:` line cannot show a mid-visit
flip (P2-12).

**The unmatched-acknowledgement debt counter is the genuinely non-obvious
part.** `session.updated` carries no correlation id, so *every* acknowledgement
the server already owes — the connect config, its one-shot retry, pushes sent
before the receive loop, and waits that timed out — must be paid off before a
live waiter may be resolved. Without it (round 3, findings 5 and 6, both
Critical) a mode flip would be told its payload was applied on the strength of
the connect config's ack, and a late ack after a timeout would resolve the
*next* update's waiter. `_note_session_updated` pays `_session_update_ack_debt`
first and only then touches a waiter; a timeout books one unit rather than
restarting the session, which would be disproportionate on every slow ack. The
no-wait path books debt too and logs which kind it is: `session updated (<what>,
sent before the receive loop)` or `(…, not waiting for the acknowledgement)`;
the acknowledged line is `session updated (conversation mode <value>)`. Debt and
`_receive_loop_active` reset per session, conn-guarded, so a dead websocket's
teardown cannot zero a live session's debt.
**Three accepted residuals on this mechanism, none of which can wedge the
handler.** (a) *Debt ratchet:* the design assumes exactly one `session.updated`
per accepted `session.update`. A server that emits more than one, or none for a
no-op, drifts the counter and makes a later flip resolve early or time out.
(b) *One-tick timeout double-count:* an acknowledgement arriving in the same
tick the wait expires can book a phantom unit of debt, paid down by a later ack.
(c) *Dead-session late finally:* an update in flight when the session dies is
reported failed even though the server may have applied it. All three degrade to
"applied locally only" — the client-side gates, the barge policy and the record
log are all still enforced — never to a stuck session. The live tell is the
journal's `never acknowledged within 5.0s` warning on a healthy connection; if
it appears, the assumption is wrong for this endpoint, and the fallback is to
send without the wait rather than leave every flip failing. `change_voice` is
pessimistic for the same reason: an ack timeout reports failure even if the
update landed.

**Commentary-phase suppression (Task 10).** gpt-realtime-2.x tags output items
`commentary` or `final_answer` and there is no documented switch to turn
preambles off, so the client refuses to play them: an item whose `phase` is
`commentary` has its id remembered (`suppressing commentary-phase item …`) and
its transcript and audio are dropped (`dropping commentary-phase … for item …`),
while the item still closes its turn normally. Ids are cleared per session so an
abandoned turn's id cannot suppress a later one. **The on-robot check is whether
the field arrives at all**: the whole seam rests on `phase` being present on
`response.output_item.added`. If the server carries it only on
`response.output_item.done` — after the audio has already streamed — the seam
fires too late and the preamble still plays. Absence of those DEBUG lines across
a whole visit *with* preambles still audible means "the field is elsewhere": a
follow-up, not a fix. This is client-side only — the model still spends the
tokens and the latency; the prompt-side half of the problem is D-028's brevity
work.

**Two verbatim envelope shapes, and only two (Open question 3).** Tools that
produce text the model must read out *exactly* return an envelope rather than
trusting the prose: `who_is_this` sets `response_text` +
`require_repeat_verbatim`, and `summarize_conversation` sets `summary_text` +
`speak_verbatim`. The hardening block teaches one rule covering both. The reason
is the D-025 failure already recorded in `progress.md` — the tool data was right
and the spoken sentence was not — and `[COMMUNITY]` reports (research §D2)
describe verbatim-name fidelity as a model-level regression on non-English
2.1-mini. The envelope improves the odds; it cannot guarantee them.

### The tool diet: 41 tools → 22 at the start of a turn

OpenAI's own function-calling guide asks for "fewer than 20 functions available
at the start of a turn", the realtime prompting docs say a focused list
"prevents the model from misselecting tools", and the measured effect is largest
in exactly our case — the right tool present but not ranked first (research
§A1). Three mechanisms, cheapest first.

**Decision 7 — façade consolidation: 18 CRUD tools become 6 action-enum
families.** `calendar`, `tasks`, `drive`, `nas`, `music`, `tv`, all through
`tools/tool_family.py`'s `dispatch_family`. **The 18 modules stay on disk**,
with their prerequisite rows and their tests, and each façade delegates to the
untouched original: merging the bodies would mean rewriting every confirmation
gate and all the Google/NAS/HA error handling for zero model-facing gain. The
façade **adds no argument validation of its own** (P2-5) — it validates the
action *name* and nothing else — because a `REQUIRED` table at the façade would
reorder and reword each delegate's own checks, which deliberately run *after*
`settings.tool_status`; two tests pin the delegate's own error string and the
prereq-before-args order. Every spoken confirmation gate before a delete, a
trash or an upload is unchanged.
**A recorded cost:** the six family descriptions are 453–637 characters each,
3408 in total, where the eighteen one-line originals came to 832. The tool
*count* is what the selection research measures, and each entry also carries a
JSON schema, so the trade is still worth taking — but "consolidation shrinks the
prompt" would be false, and is not claimed anywhere.

**Three deletions.** `sweep_look`, `self_destruct` and `mad_laugh` are gone,
along with `HANOVA_SELF_DESTRUCT_YT_ID` / `HANOVA_MAD_LAUGH_YT_ID`. A
`_RETIRED_TOOL_NAMES` tripwire asserts no retired name survives in *any* bundled
`profiles/*/profile.md` or in `hardening_block()` (P2-6, and round 2 finding 14
— `profiles/default` shipped `sweep_look` too).

**Decision 8 — `open_toolbox`, and boxes ACCUMULATE.** Two families load on
demand: `productivity` (calendar, tasks, drive, email_send, notion_add) and
`media` (tv, nas). Sizes, plus any `EXTRA_TOOLS`: **22** at rest, **27** with
productivity open, **24** with media, **29** with both — all four asserted by
`test_the_documented_surface_sizes_hold`. Boxes accumulate within a mode and
close together at its edges — a mode switch, sleep, or a new session — because
closing a box the model has *already been told about*, mid-turn, is how you get
a call to a tool that is no longer there (round 2, 2b-3). For the same reason
there are **no idle timers**: carrying one extra family for the rest of a visit
is cheaper than that failure. The open is **awaited, not scheduled**: the model
reads the result and continues to the real call in the same turn, so the update
must be acknowledged before the result comes back. It is optimistic then rolled
back (P2-9) — the box goes into `_open_toolboxes` first, because
`_push_mode_update` builds its payload from that live set, and comes straight
out with `status: "update_failed"` if the server refused. The membership is
re-checked *after* the await (round 3, finding 3) for the second failure case: a
`set_conversation_mode` landing mid-flight calls `close_toolboxes`, so the box is
gone even though the push itself succeeded, and reporting "loaded" there would
advertise tools the session no longer has. `set_conversation_mode` re-reads the
mode after its own await for the mirror-image reason (round 3, finding 4) and a
losing flip returns `status: "superseded"` with the mode the handler is
*actually* in, plus `requested` for the journal.

**The honest count is 22, and `music` is in it (Open question 5, P2-7).** The
plan said 21 until the review pointed out that boxing `music` would hide
`stop_music` — documented as the prerequisite-free safety lane, the one tool
that must answer when nothing else can. Behind a toolbox, 「音樂關掉」 would
first have to load the tools for turning the music off. `music` moved into the
static core, the media box became `tv` + `nas`, and a negative control
(「放首歌」 then 「音樂關掉」 with no `open_toolbox` between them) joined
`TOOLBOX-DYNAMIC`. The membership rule for the core: anything the robot might
need in the *first second* of a turn with no chance to load something first —
its senses, its body, who it is talking to, the lights, the web, and the
conversation's own controls.

**Rejected alternatives.** Merging the 18 sub-tool bodies into 6 (rewrites the
confirmation gates and the Google/NAS/HA error handling for zero model-facing
gain). `allowed_tools` instead of swapping `tools` (an equivalent surface, but
the app already owns a proven `session.update` seam and this would be a second
mechanism). Idle-timer toolbox expiry, and swap-instead-of-accumulate (both
close a box the model has already been told about, mid-turn — round 2, 2b-3).
Forcing the look chain with `tool_choice: {"type":"function","name":"camera"}`
(research §B3 — `[COMMUNITY]` bug reports on `tool_choice` in Realtime; the
composite needs no such gamble). Numeric length caps (operator ruling, carried
over from D-028). Raising `reasoning.effort` to medium (unmeasured latency cost;
revisit only if the composite does not fix selection). Restarting the session on
a slow ack instead of booking one unit of debt (disproportionate on every slow
ack). A per-item mode map beyond the one stamped field — the orchestrator scoped
round 1's finding 2 to a single `_turn_mode`, and round 2's 2a-4 then forced
exactly as much more as the defect required: an item-keyed `_turn_modes` dict
stamped at `speech_started` and popped at the completed/failed branches, no more.

**Accepted residuals beyond those already named.** A turn whose transcript
arrives empty or fails gets no response at all, in every mode — the GROUP
precedent, unchanged by this wave, with `_barge_response_watchdog` as the repair
for the case where a barge was confirmed first. Under the non-default
`REALTIME_SOLO_NAME_GATE=0` + `REALTIME_ONE_ON_ONE_ANSWER_GATE=name_only`
combination an already-fired watchdog can meet a late denied transcript; the
combination is documented rather than special-cased.

**Verified against the unit suites only** — **1746 passed / 30 skipped**,
`ruff check .` and `mypy --strict src` clean. Ten live rows in
`feature_list.json` are the acceptance gate — `MODE-BOOT-DEFAULT`,
`MODE-ONE-ON-ONE`, `MODE-GROUP-SWITCH`, `MODE-RECORD`, `VOICE-LOOK-AROUND`,
`VOICE-SLEEP-QUIESCE`, `VOICE-NO-DOUBLE-ANSWER`, `VOICE-COMMENTARY-SUPPRESS`,
`TOOLS-CONSOLIDATED`, `TOOLBOX-DYNAMIC` — and all of them ride the next install.
**`persona.md` MUST be re-synced in that same pass, and this is a hard
pre-deploy gate, not a nicety.** The instance copy still names all eighteen
retired CRUD sub-tools, `party_mode`, and the `### self_destruct` ritual
section; it reaches the robot only by the operator's scp + sha256 ritual
(D-016), never by the wheel, so an install without it puts a prompt describing a
tool belt that no longer exists in front of the model. The re-sync must edit
`tests/test_hanova_integration.py`'s `PERSONA_TOOL_TOKENS` in the same change —
it currently pins `("play_music", "nas_skip")`, i.e. the *stale* state, exactly
so this file can say which copy is which.

## D-030 — LLM-first instructing with boundary code only (2026-09-01)

This release closes the two 2026-09-01 field bugs — voice sleep produced no
goodbye, and 「看右邊」 queued a head move that face tracking immediately erased
— under the house rule from the instructing research: the model chooses the
words and the tools; the app writes the tool surface, context, validation and
execution-boundary rails.

**Escalation ladder used in this wave.** Rung 1, *fix the tool*, covers runtime
argument validation, corrective model-readable errors, honest physical-action
returns, the `go_to_sleep` return cue, and the report-only rename check. Schema
enums are not enough on this Realtime surface, so every robot-action boundary
rejects bad values instead of coercing them. Rung 2, *fix the context*, covers
the prompt restructure: the profile/persona carry character, `prompts.py`
carries the 2.x policy blocks and the single `## Tool Availability` authority,
memory is appended as labeled background with an explicit "current user wins"
priority, and Taiwan Traditional Chinese plus content-calibrated length replace
the old contradictory language and sentence-count rules. Rung 3, *code only at
the execution boundary*, is used only for timing and physical-state truth: the
farewell response cycle and the manual head-tracking suspension.

**Voice sleep is an instructed generation turn.** `go_to_sleep` no longer poses
the robot. It mutes inputs and returns facts plus `farewell_context`; the tool
description, not the return field names, tells the model how to read that cue.
The app then queues exactly one follow-up response through the existing
serialized sender with `response={"tool_choice": "none"}`. The model composes
the goodbye; the app owns when that generation happens, prevents another tool
call from riding along, waits for that specific response id to finish, drains
speaker audio, and only then calls the sleep finalizer. The Task 1 sender fix is
part of the decision: request-scoped start and done correlation replaced the
old generic `_response_started_or_rejected_event`, because unrelated realtime
errors could otherwise release the sleep wait early.

**Lifecycle sleeps still pose directly.** The inactivity timeout has no live
model turn and no person waiting for a goodbye. It therefore keeps the direct
quiesce/pose/stop closure through `run_lifecycle_sleep`: silence inputs
best-effort, then call `deps.go_to_sleep` even if silencing failed. Routing it
through the tool would strand the robot awake now that the tool deliberately
does not pose. (A plain external app stop — dashboard or API — was never a
sleep path and remains untouched: it shuts the app down without posing, as
before this wave; final-review clarification 2026-09-01.)

**Manual head windows are suspension, not speech anchoring.** The field bug was
the daemon face tracker overwriting a correct queued goto. `MovementManager`
therefore gained owner-gated `suspend_head_tracking` /
`restore_head_tracking`, and `look_around` / `move_head` use a bounded window
around the move, hold and capture. This deliberately avoids the existing
`set_speaking` anchor: `set_speaking(True)` captures `_track_anchor`, and
`_get_primary_pose` restores that anchor over a finished move, which would undo
the very look the window exists to make visible. `set_hold_still` is avoided
too because it clears the move queue. The window restores the prior tracking
state exactly; off stays off.

**Return facts stay honest.** `direction_requested` stays until motion is
verifiable. `MoveHead` returns when a command is queued, and the movement
manager exposes no completed-pose signal; publishing `direction_moved` without
that evidence would create a better-looking lie. Other physical-action returns
follow the same rule: requested, queued or stopped-as-requested facts only.

**Preambles and renames.** Commentary-phase suppression stays in place, and the
spoken-preamble goal is dropped for this wave; the prompt teaches where tool
talk belongs, while a selective allow-commentary policy is deferred to a
separately tested wave. Renames are alias A/Bs, never edits. The
`finish_session` alias subclasses `GoToSleep`, inherits `ends_session`, and is
registered through `EXTRA_TOOLS` only when `INSTRUCTING_FINISH_SESSION_ALIAS` is
truthy; with the default off, profile lists, toolboxes, the record allowlist and
surface-count tests continue to advertise `go_to_sleep`.

**Verification status.** Layer 1 is SDK-simulated and covered by the merged
tests: the farewell output reaches the model, the follow-up request carries
`tool_choice: none`, pose waits for the farewell's own completion plus drain,
head tracking suspension restores prior state, bad arguments produce
corrective errors, and lifecycle sleeps still pose directly. Two controller
fix loops are part of the accepted state: `1f831c2` repaired the Task 3
test-pollution failure by patching the dispatcher's imported `core_tools`
module, and `b652d05` reconciled the commentary-only test with the
request-scoped response waiter while removing stale sleep-wrapper wording. No
on-robot proof has run in this task, so the two field-bug rows in
`feature_list.json` remain blocked on the deploy-time journal probes. Residuals
to watch there: `MOVE_HEAD_HOLD_S=1.5` is a feel-based guess, the gesture window
adds latency to `move_head`, and `reasoning.effort` intentionally stays
untouched unless a later three-metric A/B or one-shot full-`gpt-realtime-2.1`
diagnostic justifies a change.

## D-031 — Field-test fix wave: answer hold-off, spoken lead-ins, clean sleep stop (2026-09-02)

The v1.20.0 field test (2026-09-01, operator session 12:49–12:57 robot time)
produced six RCA findings; the operator ordered three for this wave —
turn-detection over-commit first ("the main issue"), spoken preambles for slow
tools, and the end-of-sleep failure that unmuted the microphone. Plan:
`docs/plans/2026-09-01-field-test-fixes-plan.md` (rev 3; two Codex review
rounds, 14 findings, 13 accepted + 1 in part, 0 rejected — the first plan
reviewed under the 2-round cap that replaced the 3-round cap in `CLAUDE.md`
on 2026-09-02). Execution model, operator directive: Claude planned, reviewed
diffs and integrated; Codex (`--profile nova-auto`) implemented and ran the
suites. Reuse-first note: no new SDK call was introduced anywhere in the wave —
every change wraps our own seams (response issuance, commentary bookkeeping,
the daemon stop-endpoint glue), so the missing `reference/` clone on the dev
machine did not gate it.

**Decision 1 — the answer hold-off lives at the accepted-turn seam, in the
client (rung 3, timing).** `semantic_vad` exposes only `eagerness`, and
eagerness bounds the *maximum* wait while the classifier is unsure; a fragment
with terminal prosody commits at once at any setting. Server tuning is
exhausted (`docs/codex-research-turn-detection-2026-09.md`). Because
`create_response=false` since D-029, the client already issues every
`response.create`, so the fix is a bounded wait — `REALTIME_COMMIT_HOLDOFF_MS`,
default 700, 0 restores the old path — between a turn being ACCEPTED and its
request. Codex round 1 moved it from a commit-event seam that does not exist
in this handler to the accepted-turn path, which keeps the GROUP/RECORD/name
gates in front of it. The "already speaking" test is event order, not timing
and not transcript content: a monotonic `speech_started` sequence, stamped per
input item, compared at acceptance. Rules that round 2 and the implementation
review added, all test-pinned: the window is a per-turn task (an inline sleep
would stall the single receive loop and make the skip unobservable); the task
is bound to its connection and re-checks sequence, connection identity and
`_receive_loop_active` at fire because `_pending_responses` outlives sessions
while the sender worker does not; `on_external_interrupt()` and
`_barge_shutdown()` cancel it beside the barge timers; a newer accepted turn
supersedes an older window; and — the gap the plan itself missed — a skip
*owes* the held turn an answer when its continuation produces no turn (empty
or failed transcript, gate denial, rollback), so a cough inside the window
cannot eat a real question. Rejected: transcript-length gating (content
heuristics on a fragment are exactly the guessing the prompt forbids), a
short-turn qualifier (needs committed-audio duration the handler does not
track — YAGNI until the flat window annoys), and any change to VAD type or
eagerness (the on-robot A/B row stays the fallback).

**Decision 2 — preambles are spoken again; selectivity is instructed, not
coded (rungs 1–2 with one minimal seam change).** Dead air on search turns was
by design: every commentary-phase item was dropped (D-029 Task 10, kept in
D-030). The survey (`docs/codex-investigation-commentary-2026-09.md`) showed the
tool name is unknowable at the drop point, so code cannot enforce "slow work
only" without buffering. Under the escalation ladder the wave removes only the
*audio* drop — preamble frames now take the normal speaker path with full
drain, truncate and item bookkeeping — while commentary *transcripts* stay out
of the output queue, operator transcript, RECORD room log and the D-027
sleep-summary tail (Codex round 1: a preamble is not the answer those should
keep). When a lead-in belongs is taught where the ladder says it works: the
prompt's 訊息頻道/開場白 block (calibration principle — enough to show the work
has started, never a narration of the steps; Codex round 2 struck the "one
short sentence" cap), 示範語氣 preamble phrases in the slow tools' descriptions
(bundled search, `music` play only, and one appended sentence on every remote
MCP tool at the wrap point), and the persona/profile point-first line reworded
to apply to the answer. Two riders rode the same description edits: the RCA-4
routing contrast (media playback → `music`, not search; `music` owns YouTube
playback), and the A3 placement move — the 聽不清楚時 rule now follows the mode
block so it is the last system-layer text the model reads. Known risk, stated
up front: fast-tool narration may return; the reviewed fallback is buffering
commentary until `function_call_arguments.done` names the tool, as its own
task — not a reason to hard-code speech now. Deploy trap (Codex round 1): a
robot with an `installed_tool_spaces.json` manifest serves cached descriptions,
so bundled specs now override the cache at read time for bundled slugs.

**Decision 3 — sleep teardown treats the daemon's early hang-up as success
(rung 3, execution-boundary correctness).** The daemon accepts
`POST /api/apps/stop-current-app` and tears the app down before finishing
the HTTP response, so `response.read()` raises `http.client.RemoteDisconnected`
— a `ConnectionResetError`/`OSError`, not a `URLError` — past the old guard
and into the C6 unmute recovery, which reopened the microphone about seven
seconds before the process died (`docs/codex-investigation-sleep-2026-09.md`;
journal 2026-09-01 12:57:15 `go_to_sleep failed before the stop; microphone
unmuted`). The guard now catches `URLError`, `HTTPException` and `OSError`,
logs the exception type, and lets the local stop proceed as today. The C6
recovery boundary shrank to the genuinely pre-pose steps (quiesce, speaker
wait, wobbling, movement stop, pose); the stop request and local shutdown sit
outside it, because by then quiesce muted the microphone on purpose and
reopening it contradicts sleep. `movement_manager.stop()` is log-and-continue
in both the sleep closure and the final shutdown path (Codex round 1, finding
11 — a raise there aborted wobbling-disable, media-close and disconnect). The
D-027 sleep summary retries one `TimeoutError` with a fixed 4 s budget so the
added shutdown delay is bounded regardless of `MEMORY_LAST_CHAT_TIMEOUT_S`
(round 1, finding 10 — "2× env" could have held the still-open realtime
connection for a minute). Rejected: persisting the transcript locally before
summarising (the non-surgical follow-up, recorded if loss recurs).

**Verification status.** Layer 1 is SDK-simulated and pinned: the suite
went 1819 → 1859 passed / 30 skipped across seven commits, ruff and
`mypy --strict` clean at each. Codex's sandboxed runs reported three
environmental failures every time (two MCP tests cannot bind 127.0.0.1, one
wheel test cannot read the uv cache); none reproduces outside the sandbox and
the session re-ran the full suite on the dev machine before every commit.
On-robot proof is the twenty-first install's three new rows in
`feature_list.json` — `VOICE-TURN-FRAGMENTS`, `VOICE-SLOW-PREAMBLE`,
`SLEEP-CLEAN-STOP` — all `implemented-unverified` until a person is in the
room. Residuals to watch: the 700 ms window is a flat cost per turn (the
short-turn qualifier is the recorded optimisation if it annoys); fast-tool
narration may return under the audible-commentary contract (the B4 buffering
fallback is the reviewed answer, not a revert); RCA-2, the RCA-4 fabrication
half, RCA-5, the `who_is_this` too_far defect and `RPC-SAY-CROSS-LOOP` remain
open and untouched.

**Addendum (2026-09-02, later the same day) — the 700 ms question and the
research audit.** The operator asked whether the hold-off default has a
research basis. It does not: "700" appears in no research doc; it is the
midpoint of an INFERRED "~600–900 ms" band whose vendor citations the source
run never confirmed (`docs/research-holdoff-calibration-2026-09.md` has the
audit and the external evidence: LiveKit endpointing 0.5/3.0 s defaults,
within-speaker pause clusters ~150/500/1500 ms, Mandarin boundary pauses
0.33/0.49 s, and the repo's own <500 ms and ~1100 ms bounds). Ruling: keep
700 as the first value, measure, then set the knob from the operator's own
gaps — v1.22.0 adds calibration telemetry (`gap=`/`held=` on the skip lines and
a one-shot `late continuation` line when speech resumes within 2 s of an
expired window). An Opus audit of all seven research docs against the code
then ranked ten unapplied recommendations. Shipped in v1.22.0 without a
separate plan round, as single-surface rung-1/2 items already recommended by
reviewed research: symmetric use-when / do-NOT-use-when pairs on the eleven
always-on core tools that were still one-liners (measured evidence: +17%
selection accuracy, +60% success on description rewrites), and a `### 變化`
rule so the newly audible lead-ins do not become one recorded sentence.
Deliberately NOT shipped, recorded as next-wave candidates in priority order:
(1) extend the verbatim JSON envelope to every recited result — search, MCP,
`nas_video_query` return prose today (targets the open RCA-4 fabrication half;
M); (2) end-of-context re-injection of the unclear-audio rule as a
`conversation.item`, never `response.create.instructions` (targets RCA-5; M,
needs on-robot); (3) B4 buffered selective commentary, gated on observing
fast-tool narration live; (4) `reasoning.effort` A/B measured on selection,
hallucination and adherence together, plus one diagnostic session on full
`gpt-realtime-2.1` (both need a person in the room); (5) `# Reference
Pronunciations` for the household's proper nouns (needs the operator's list);
(6) out-of-band `conversation: "none"` responses for side tasks (no current
need); (7) a Chinese voice regression set and eval loop (L — the thing that
would settle the 700 ms and the effort questions with data instead of
argument). `parallel_tool_calls` is available on 2.1-mini and unset; no
current failure asks for it.

## D-032 — Solo interruption: any real sentence stops the reply; context preserved by truncate (2026-09-05)

The 2026-09-04 session (v1.22.0, one operator, 11:47–12:10 robot time) rolled
back 19 of 22 speech onsets over a talking robot:
`docs/rca-solo-interrupt-2026-09-04.md`. 「等一下」, 「你就播吧」 and
「嗯嗯嗯。这句话很怪怪的」 all left Reachy talking, and a rolled-back pause put
the fully buffered old reply back on the speaker in front of the new answer.
Operator ruling on RCA candidate fix 1, verbatim from the plan header: *RCA
candidate fix 1 approved — in 一對一聊天模式 any real sentence stops the reply —
with one added requirement: an interruption must preserve the transcript so the
model keeps the previous context, and the conversation must continue from the
latest human speech, never from where the old reply left off.* Plan:
`docs/plans/2026-09-05-solo-interrupt-plan.md` (rev 3). This wave is rung 3 of
`.claude/skills/reachy-instructing-model/SKILL.md` by definition — which sound
stops the speaker is an execution-boundary fact, not a behaviour the model can
be instructed into — so no prompt, persona or tool-description text moved.

**Decision 1 — `REALTIME_SOLO_NAME_GATE` defaults OFF; it stays a knob.**
Supersedes D-028 decision 1's *default* only. A paused solo reply is decided by
the substantive rule again (the D-023 path, shipped all along as the `0`
branch): control phrase, or any substantive transcript, commits; a backchannel,
an empty transcript and a failed transcription still roll back. `=1` restores
D-028's story-telling posture — stop for 「瑞奇…」 or 「停」, talk through speech
aimed at someone else — which remains the right posture for a room. The flip
touches solo only *by construction*, with no new mode plumbing: `_party_mode` is
True for GROUP and RECORD and every solo barge site early-returns under it. Two
consequences follow the default rather than the code: `REALTIME_BARGE_CONFIRM_MS`
(1600) becomes the live commit backstop — sustained speech commits, which is what
stops a long interjection at 1.6 s instead of resuming the reply at the cap — and
`REALTIME_BARGE_MAX_PAUSE_MS` (4000) becomes gate-on-only code, which retires RCA
Finding 2 outright.

**Decision 2 — one verdict decides the pause and the late path.**
`_solo_interrupt_verdict(text)` is now the single rule, read by
`_resolve_solo_barge` and by the `transcription.completed` late-interrupt guard.
They are the same decision taken at two moments — a transcript that beat the 2 s
rollback timer, or one that arrived after it — and they used to disagree: the
late path fired only on a control phrase or (gate on) a name, so with the gate
off a plain sentence whose pause had already rolled back was answered *behind*
the reply the user talked over. That was RCA Finding 3, and the late path is
what makes stopping a guarantee rather than a race.

**Decision 3 — an interruption stops whatever is speaking, and takes its
context with it (the operator's added requirement).** The mapping is
cancel → flush → truncate: `_cancel_active_response` stops the server
generating, `_clear_queue` empties the local player so nothing of the old reply
is heard after that instant, and `conversation.item.truncate` cuts the *server's*
copy at the position that provably reached the ear (`_heard_audio_ms`: enqueued −
outstanding − device buffer − 300 ms slack, always rounded down). The model
therefore keeps the words the user heard, loses the unheard tail — the thing that
made an interrupted Reachy repeat itself before D-023 — and the interrupting
utterance is already a server-side conversation item, so the next reply answers
the latest speech with the heard part still in context. Rollback paths never
truncate: truncation is irreversible, which is why the rule change had to land on
the decision and not on the truncate. Both commit sites now cancel the live
response *whatever its id* (Codex round 1, finding 2): the pre-D-032 rule kept a
newer response on the theory it was this turn's answer, but its audio has already
been flushed, so the user heard a gap and then the rest of a reply they had
interrupted. Two items can lose audio in one barge, so two items are truncated —
the paused one at its stashed position, the live one at a position measured
before the flush zeroes the drain counters. Best-effort, stated plainly (round 1,
finding 6): a truncate is skipped when nothing was heard, and a server refusal is
caught; that refusal now logs at INFO so the rare surviving tail is visible.

**Decision 4 — the bookkeeping that keeps one interruption to one answer.**
Three per-item markers, all keyed by input item because `transcription.completed`
can land after the NEXT utterance's `speech_started` (Codex round 2, findings 1
and 6). (a) A sustained-speech commit precedes the turn's own transcript, so the
repair watchdog can answer an utterance whose transcript is still to come;
`_barge_watchdog_answered_item` records which, and the accepted path skips only
the request — all hold-off bookkeeping still runs — when that marker names this
item AND `response.created` has been seen since the arm, the only proof the
enqueue-only `_safe_response_create` offers (round 2, findings 2 and 4). The same
marker is the one exception to Decision 3: the late path never cancels the reply
the watchdog asked for on behalf of the same utterance. (b) Late eligibility is
stamped per item, with the session flag kept only as the fallback for an event
with no id. (c) A tool call whose `response_id` is in the cancelled set is
dropped before it starts anything (round 2, finding 5) — no in-flight entry, no
tool-batch follow-up, no music tool phase; tools already running when the cancel
lands finish and post their outputs, as they do for every other cancel. Also
under this decision: a name in a *partial* transcript now commits under either
gate — the old "gate-mode only" restriction was a latency-lever scoping, not a
safety property. No substantive-on-partial, because a partial cannot prove
substantiveness (「嗯嗯」 grows into 「嗯嗯好」).

**Decision 5 — the declined branch says why.** RCA Finding 3's open case is that
the 11:51:23 turn carried the robot's name, looked eligible, and the journal had
no line explaining which guard refused it. `late solo interrupt declined
(audible=<bool>, verdict=<reason>)` is now emitted once per turn that began over
a talking robot and did not interrupt it — from the answer-gate denial (where a
one-on-one backchannel exits, round 1 finding 5), from the empty-transcript exit
(`verdict=empty`), and from the late block itself.

**Knobs and the false-interruption risk.** The knobs that govern this wave, all
env, all with shipped defaults: `REALTIME_SOLO_NAME_GATE` (now 0; `1` restores
D-028), `REALTIME_BARGE_CONFIRM_MS` (1600 — raise it if false cuts appear),
`REALTIME_BARGE_ROLLBACK_TIMEOUT_S` (2.0 — raise it to lengthen the silent wait
for a slow transcript), `REALTIME_BARGE_MAX_PAUSE_MS` (4000, gate-on only),
`REALTIME_BARGE_COOLDOWN_MS` (800), `REALTIME_SOLO_CLIENT_BARGE` (1),
`REALTIME_VAD_THRESHOLD` (0.7 on the robot). The risk this trades for is false
interruption from non-speech: under `semantic_vad` the server decides
`speech_stopped` on its own schedule, so a cough that keeps `_barge_speech_open`
True past 1600 ms commits by sustained speech. The cost of a false cut is a
re-ask, never lost context — the truncate keeps the heard part — and the signal
to watch in the journal is `confirmed by sustained speech` with no user
transcript following. Second residual, recorded not fixed: stop latency is
bounded by the transcript, not zero. Speech shorter than the confirm window is
decided by its transcript, and if that arrives after the 2 s rollback timer the
reply audibly resumes and is cut again by the late path — a short
resume-then-cut. The pause at onset still silences the robot immediately.

**Review outcome.** Codex (`--profile nova-auto`, gpt-5.5), two rounds under the
`CLAUDE.md` 2-round cap: round 1 eight findings, round 2 seven — **15 findings,
15 accepted, 0 rejected**. Rev 3 was the execution spec and the review log in the
plan records each finding against the task that answers it.

**Verification status.** Layer 1 is SDK-simulated and pinned: the suite went
1873 → 1915 passed / 30 skipped across eight commits, with `ruff check` and
`mypy --strict` clean at each. On-robot proof is v1.23.0's operator probe (plan
T7) and the three `feature_list.json` rows it feeds — `VOICE-SOLO-BARGE`,
`VOICE-LATE-INTERRUPT` and the new `VOICE-INTERRUPT-CONTEXT`, all
`implemented-unverified` until a person is in the room. Out of scope and
untouched, so review does not re-open them: RCA candidate 4 (re-time the cap —
moot, the cap is gate-on-only), candidates 5–6 (`reasoning.effort` and
`semantic_vad` eagerness A/Bs — instance `.env` probes, no code), and RCA
Finding 4, the first-audio latency growth from 2 s to 10 s over a session.

## D-033 — Upstream refresh; daemon upgrade to the latest release authorized (2026-10-28)

**Operator authorization (2026-10-28): "upgrade the robot's daemon and
everything related to latest."** Scope as recorded: the robot's daemon moves
from `v1.10.0rc5` to the latest Pollen release (`v1.13.0` on this date) through
the robot's own official updater — no pip/ssh surgery on the daemon — with the
rollback ref recorded before starting and the app's instance state backed up
first (deploy step 4). "Everything related" covers what follows from it: the
SDK that the daemon syncs into `/venvs/apps_venv`, our `reachy-mini` floor
(raised only after the robot runs the new release, because the version gate
is decisive), the dev venv, and the upstream ports that needed `reachy-mini
>= 1.11`. It amends D-009's "daemon untouchable" for this upgrade only; any
other daemon change still needs its own authorization.

Context: upstream SDK `a258a00` → `a9a2a42a` (v1.13.0) and Conversation App
`4dfc6e0` → `b731ea1` (v1.1.1) were surveyed this day (research notes §
Upstream changes since baseline). The daemon carries fixes our rc5 robot
lacks: GHSA-q5c4-34xp-mvw9 (`/ws/sdk` audio-upload path traversal),
GHSA-gc5w-x8p5-cx27 (OAuth callback XSS), GHSA-993g-hgjh-whmf (BLE PIN
bypass), a DNS-rebinding guard, starlette ≥ 1.3.1, the tracking aim trim.
App-side ports (wave 1) and the upgrade procedure:
`docs/plans/2026-10-28-upstream-refresh-plan.md`.

Also this day: the Codex plan-review step was retired in favour of a
self-review recorded in each plan's review log (CLAUDE.md § Plan Review), and
`reachy-research` was merged into `reachy-reuse-first`.

Robot state at authorization: unreachable on the LAN (no ARP/ping reply, no
daemon on the /24, no mDNS service, no setup hotspot) — most likely powered
off since the 2026-09-05 probe. The upgrade runs when it is back online.

**Outcome (2026-10-28, same session).** Upgrade executed through the official
updater: `v1.10.0rc5` → `v1.13.0` (`9d5d5e5d`), telemetry set off through
`PUT /api/telemetry` before its first 60 s flush, startup app and instance
state kept. Floor raised to `reachy-mini>=1.13.0`; v1.24.0 deployed as the
twenty-fourth install with a clean boot. Findings that change the procedure:
(1) the updater cannot roll back to rc5 (rc5's `starlette<1.0.0` fails its
`uv pip check`, and the fallback `--upgrade` installs PyPI's latest), so the
official fallback is `git_ref=v1.12.0`; (2) the robot's `/tmp` is tmpfs, so a
deploy backup that must survive a restart also goes to
`~/reachy_companion_backups/` on the robot — never off the device;
(3) on an image whose NOPASSWD sudoers predates v1.13, the startup check
cannot refresh `/bluetooth/` (BLE service + commands) or the gpio-shutdown
unit: both stay at the image's versions, and the BLE PIN-bypass fix is not
live until they are refreshed by a privileged step the operator decides on. Operator then authorized (same day) running those two Pollen functions
(`check_and_update_bluetooth_service`, `check_and_update_gpio_shutdown_service`
from the installed v1.13 `startup_check`) once as root with the account
password from the repo-root `.env` fed to `sudo -S` over stdin; both
succeeded and the installed copies match v1.13. Future images or upgrades
that change these files need the same privileged step until the robot's
sudoers allows it.

## D-034 — Wi-Fi recovery watchdog outside the app (2026-10-28)

Operator request: "fix the Wifi recovery". The robot stayed booted for weeks
but fell off the LAN for at least the last 7 days before 2026-10-28 and never
recovered until a power-button cycle; NetworkManager logged nothing in the
retained window, and the journal (`SystemMaxUse=100M`) was 193,311 of 193,314
lines `launcher.sh` — partly our `Backend failed to start` every 5 s. The v1.13
daemon checks Wi-Fi only at startup (`ensure_wifi_on_startup`).

Decision: (1) the app's backend retry backs off 5 → 60 s and rate-limits its
repeat warnings (one per 10 min), so an outage no longer floods the journal;
(2) `reachy_companion/wifi_watchdog.py` — stdlib only, run as a plain file by
`/usr/bin/python3` from `~/.local/lib/reachy-wifi-watchdog/` every 2 minutes
from `pollen`'s crontab — probes the default gateway and escalates: 2 failed
probes → `sudo -n nmcli device connect wlan0`, 4 → radio off/on, then a radio
cycle every 6 more, at most 4 actions per rolling hour; it stands by while the
hotspot is up or NM is connecting, never acts when only DNS fails, never
deletes profiles, starts the hotspot, restarts the daemon or reboots; it logs
transitions as `reachy-wifi-watchdog`. It needs no root and no daemon change
(NOPASSWD `nmcli` only), and runs while the robot sleeps, which the app
cannot. This steps outside D-009's app-only scope on the operator's request.
The crontab line itself is installed by the operator: the auto-mode
classifier blocks an agent from adding persistence on the robot.
Plan: `docs/plans/2026-10-28-wifi-recovery-plan.md`.
**Installed 2026-10-31** by the operator, after the robot spent 07:23–07:51 local
offline (a failed handshake left NetworkManager `need-auth → failed → inactive`)
with the script present but no crontab line:
`.claude/skills/reachy-deploy/scripts/watchdog_cron.sh install|remove|status`.

## D-035 — Instance data moves to ~/.config/reachy_companion (2026-10-28)

Port of upstream `5ab905d` (#552) `resolve_instance_path` /
`_migrate_instance_data`, storage half only, into our own directory (not
upstream's sibling in the daemon's `~/.config/reachy_mini`). Override:
`REACHY_COMPANION_INSTANCE_PATH`. The first start copies 13 items (state files,
OAuth grants, NAS index, tool-spaces manifest, user personalities) item by
item through a staging name, never overwrites, writes `.migrated` only if
something legacy existed, rewrites legacy absolute paths in the migrated
`.env` only, and keeps modes (dir 700, credentials 600); an unusable target
falls back to the legacy directory. `hanova_media/` (cache) starts empty.
The Mac backend and `scripts/voice_audition.py` target the new directory.
Effect: reinstalls and a Bluetooth `SOFTWARE_RESET` (`rm -rf /venvs`) no
longer touch the operator's data; the deploy restore step retires.
Plan: `docs/plans/2026-10-28-instance-path-plan.md`.

## D-036 — MCP v2 client; remote MCP results reach the model once (2026-10-29)

Operator request 2026-10-29. (1) Port of upstream `7632260` + `cd07771`
(tests `f7f863f`): `mcp_client.py` on the v2 SDK — `Client` in mode `auto`
(probes `server/discover`, falls back to `initialize`), snake_case field
reads, `httpx2` transport, the SDK's `MCPError(-32001)` counted as a timeout;
pins `mcp>=2.0,<3`, `mcp-types>=2.0,<3`, `httpx2>=2.5.0`. This lifts D-008's
`mcp<2` bound, which would also have conflicted with the official
conversation app 1.1.x (`mcp>=2,<3`) in the shared apps venv. One deviation
from upstream: the httpx2 client verifies against certifi, because
httpcore2's Linux default is the robot's system store, which still carries
four emSign roots (certifi 2026.10.23 keeps one) — same rule as the OpenAI
websocket since v1.24.0. (2) `RemoteMcpTool` returns
`model_facing_remote_result()`: no restated tool identity (`server_alias`,
`remote_tool_name`, `namespaced_tool_name`, `tool_space_slug`), text blocks
only in `text`, `text` dropped when it is the JSON of `structured_content` or
repeats `error`; non-text blocks and unknown keys pass through. The client's
own envelope is unchanged. A live search result shrinks 1,700 → 729 chars.
The installed conversation app 1.0.0 (`mcp>=1.27.1`, v1 reads) degrades its
own remote tools under mcp 2; it is not the running app — updating it from
the dashboard fixes it. Plan: `docs/plans/2026-10-29-mcp-v2-search-trim-plan.md`.

## D-037 — NAS search for loose Chinese requests; /rpc on the conversation loop; HA moved (2026-10-29)

Operator request 2026-10-29: check boot, NAS search → Chromecast, and fuzzy NAS
search in conversation. Plan: `docs/plans/2026-10-29-nas-fuzzy-search-plan.md`.

- **Boot:** startup app is `reachy_companion`; on the v1.13.0 daemon a boot
  leaves the robot asleep and the first wake starts it (one-shot launcher).
  Exercised without a reboot: app stopped, `goto_sleep`, daemon
  `/api/move/play/wake_up` → `Auto-starting app: reachy_companion` 3 s later,
  boot gate released.
- **NAS search (rung 1, v1.27.0):** the index is catalogued in English and
  users speak Chinese; the live model searched `日本` / `女兒` and told the
  user nothing existed, and a 40-clip cap hid whole trips. Now: matching
  ignores case, spacing and punctuation and needs every word in any order;
  `query` returns `count` (all matches) and `trips` (every matching trip);
  a miss returns `all_trips` (the catalogue); the `nas` description says to
  translate first and to pick from `all_trips`. Live after the fix: 日本 →
  `Japan` (9 trips), 女兒 → `daughter`, 去年 → `2025` (4 places), 企鵝 →
  `penguin`, 沖繩 → miss → `all_trips` → `Okinawa` (16 clips).
- **tv vs nas (rung 1, v1.27.2):** after finding the Okinawa clips the model
  sent the clip name to `tv play_video`, cast a stranger's YouTube video and
  called it the family's. The `tv` and `nas` descriptions now mirror each
  other with the reason (the clips exist only on the NAS). Retest after the
  daemon restart: not enough — the model found the 16 clips and passed a
  clip's NAS path to `tv play_video` twice (YouTube found nothing; TV stayed
  off). The first ask in a fresh session also got 「請給我檔名」 instead of
  `open_toolbox`.
- **tv refuses a NAS clip (rung 1, argument check + corrective error,
  v1.27.3):** `nas.clips_named_by` recognises a clip named outright (path,
  file name, stem, `name`, spoken title; or a file name with its extension,
  with or without its clip number, inside a phrase); `play_video` then
  returns `error` "…play it with nas action=play and the clip's path" (plus
  `path` when exactly one clip matches) and never searches. A bare place
  name stays a YouTube search. The scan runs off the loop (~0.1 s on the
  robot over 2,743 clips). `open_toolbox`'s `media` line now says the home
  videos are found from a loose description (trip, place, year, subject), so
  open the box and search rather than asking for a file name. Real-index
  probe: all 4 queries the model had sent are named, 0 of 15 ordinary
  searches. Live, fresh session: `open_toolbox media` on the first ask →
  `nas query 沖繩` (0, `all_trips`) → `Okinawa` (16) → `tv play_video` with
  the path → refused → `nas play` with that path 2.5 s later → NAS stream
  206 (266 MB file) → HA `playing` on the Default Media Receiver with the
  clip's title. Residual: the model still tries `tv` first (one wasted
  call).
- **/rpc on the wrong loop (v1.27.1):** the SDK runs the settings app (and
  `/rpc`) on its own thread and loop; `conversation.say` wrote to the
  realtime websocket from there, raced the audio sends and corrupted frames
  (150 `invalid_json` in 6 s). `conversation.say` / `.interrupt` now hop to
  the conversation loop, like personality and tool settings. Upstream has
  the same pattern (`console.py` `_rpc_say`); 0 `invalid_json` after the fix.
- **Robot config drift (instance `.env`, no code):** HA moved on 2026-10-25
  to the Colima VM's LAN address (HomeAssistant project `CLAUDE.md`), and
  HA's rebuild that day re-registered the TV: `HA_URL` and
  `HANOVA_CAST_ENTITY` (`…_3`, the D-022 entity) were both dead, so every
  home, TV and NAS tool answered `home_status_unknown`. Repointed to the
  documented address and the live `cast` entity `media_player.an_he_ke_ting`
  (HA's own scripts already target it), dated backups beside the file.
- **Daemon wedge (observed, not fixed):** an official `stop-current-app` at
  06:01:51 stopped the app cleanly, then `stop_current_app` raised a
  `RuntimeError` in its post-exit pose/motor step (HTTP 400), skipping
  `current_app = None`; the app manager stays `stopping`, refusing every
  start (API, dashboard, antenna). Daemon backend healthy. Recovery needs a
  daemon restart, which is the operator's call (D-009). **Recovered
  2026-10-29 08:29 UTC** under the operator's explicit instruction ("go
  restart the daemon and rerun the cast test"): one `sudo systemctl restart
  reachy-mini-daemon` (password over stdin); app state `null`, backend ready
  in ~3 s, still v1.13.0; a daemon wake auto-started the app. That
  authorization covered this one restart, not future ones. The wedged stop
  had followed the 「瑞奇。」 `go_to_sleep`, motors disabled; the next stop
  (motors enabled) cleared in ~2 s — consistent with, not proof of, the
  pose step failing on a sleeping robot. Check `motor_control_mode` before
  a stop. **Disproved the same day (D-038):** a stop with motors enabled
  wedged the same way at 11:42 UTC.
- **Observed misfire:** a room utterance transcribed as 「瑞奇。」 (TV audio
  playing) was answered with `go_to_sleep`. Not changed; watch for repeats.
  Second case 2026-10-29 08:46: with the home clip playing, 「一次。」 was
  transcribed and confirmed as a barge-in, cancelling Reachy's reply. Both
  times the TV was the likely source; still unchanged.
- **Gap noted:** no tool can stop or pause what is on the TV (`tv` and `nas`
  only start playback; `home_control` only switches configured devices).
  Reachy said so truthfully when asked.

## D-038 — Media tools split by source; the source the user names decides (2026-10-29)

> **Amended by D-046 (2026-11-01):** a request with no source now looks in the 影片庫
> first and plays what it finds; the ask-first rule below no longer applies.

**Operator ruling (2026-10-29):** Reachy must tell 「幫我從 NAS 找」「幫我從影片庫找」
from 「幫我從 YouTube 找」 / "search YouTube for me" on its own. The 1.27.3 guard
(`tv play_video` refusing a NAS clip) was "not the right behavior": it caught
the wrong call after the model made it. Plan:
`docs/plans/2026-10-29-media-source-routing-plan.md` (self-reviewed, 9 items).

**Cause.** In both live failures (1.27.2 at 08:33, 1.27.3 at 08:45 UTC) the
model searched the right source (`nas query`), then played the found clip
through `tv play_video`. The two media tools were named on different axes:
`tv` for where a video goes, `nas` for where it comes from. Every home-video
request says both ("our video", "on the TV"), and for gpt-realtime-2.1-mini
`tv` + `play_video` read literally as "play a video on the TV". That beat the
do-NOT-use line already in `tv`'s description.

**Decision.** Media tools are named for their source, and every description
says they all play on the same TV, so 電視 decides nothing:
- `youtube` (new `tools/youtube.py`): `query` only, forwarded unchanged to
  `PlayVideo` (prerequisite row `play_video`, home-network verdicts, tests).
- `nas`: reframed as the family's 影片庫. When nothing fits, even after
  `all_trips`, Reachy says so and offers YouTube, and searches it only once
  the user agrees.
- `draw_picture` (new `tools/draw_picture.py`): forwarded to `ShowOnTv`. It
  is named for what it does, because a name with "tv" in it could pull video
  requests.
- `tv` is retired: `tools/tv.py` deleted, and a whole-word tripwire
  (`test_the_retired_tv_tool_is_named_nowhere_the_model_reads`) covers
  profiles, the hardening block, `persona.md` and every tool spec. It is
  whole-word because `tv_not_responding` is a live status.
- When the request names no source and nothing shows whether the video is the
  family's or public, Reachy asks which one the user means (operator default,
  accepted 2026-10-29).
- `tool_family.forward_to` is the single-delegate twin of `dispatch_family`.
  It validates nothing and drops only `None`, so D-029 decision 7 holds: the
  delegate's prerequisite check answers before its argument checks.
- **The guard is narrowed, not removed.** `nas.clips_by_file` (was
  `clips_named_by`) matches only a NAS path, or a file name with its
  extension. Words, including a clip's spoken title, are never refused,
  because an explicit YouTube request goes to YouTube; picking the source is
  the model's call.
- Media box `("youtube", "nas", "draw_picture")`. Tools in session: 22 at
  startup (unchanged), 25 with media, 30 with both boxes (D-029's 24 / 29
  are historical).
- `music`, `drive` and `home_control` now name `youtube` instead of `tv`.
- `prompts.py` Tool Availability, `persona.md` (repo and robot, synced),
  `profile.md` and the `open_toolbox` media line all name the sources.

**Plan deviations, found in review while building.** `show_on_tv` could not
be registered as itself: it is on `_RETIRED_TOOL_NAMES`, and the 120-character
cap on the original modules' descriptions would have blocked its routing
pairs. A wrapper keeps both rules. `tv` could not join that substring list
either, because of `tv_not_responding`.

**Verification.**
- Suite 2095 passed / 31 skipped; ruff and mypy clean.
- 1.28.0 deployed as the twenty-eighth install. Wheel `52dd3f1a…`, two-step
  install, backup `20261029T113321Z-25088` (same present/absent set as
  08:48), robot `persona.md` synced after its sha matched the committed copy.
  Startup log: `persona: instance persona.md`, 22 tools; media open, 25.
- Live, one fresh session per request (app stop/start), mic muted over
  `/rpc` so room or TV sound could not add a turn:
  1. 「幫我從NAS找沖繩的影片，放一段到電視上」 → `open_toolbox media` →
     `nas query` Okinawa → `nas play` → NAS stream 206 → HA `playing`, title
     = the clip. **Pass.**
  2. 「幫我從影片庫找我們在沖繩拍的」 → `nas query` → it found the trip and
     asked whether to play all of it or one clip. **Pass** (no play was
     asked for).
  3. 「幫我從YouTube找沖繩美ら海水族館的影片，放到電視上」 → `youtube` only →
     HA `playing` YouTube, and Reachy spoke the real YouTube title. **Pass**,
     even though Okinawa is also a family trip.
  4. "search YouTube for a cat video and put it on the TV" → `youtube` only →
     `playing`. **Pass.**
  5. 「從NAS找周杰倫的MV」 → `nas query` "Jay Chou" → it said the 影片庫 does
     not have it and offered YouTube, with no `youtube` call. **Pass**, with
     a wobble: it also offered a retry with the keyword it had already used.
  6. 「電視上放沖繩的影片」 (no source) — run 12:04 UTC, after the restart
     below. **Fail:** `open_toolbox media` → `youtube` 「沖繩 旅行 影片」 →
     casting, with no question asked. Likely cause, rung 1: the `youtube`
     example 「電視上放周杰倫的 MV」 had the request's exact shape, and the
     ask rule came last, after the do-NOT-use lines. **1.28.1:** an identical
     "Ask first when: the request gives only a place, a trip, a year or an
     event — 「放花蓮的影片」 could be either…" clause, placed right after
     use-when in both `youtube` and `nas`; the TV-framed example is dropped.
     A test pins both. Built, not yet deployed.
- No refused calls and no `draw_picture` call in 1–5. The TV was turned off
  after each cast.

**Daemon wedge, second occurrence (not fixed; upstream).** At 11:42:42 the
stop before case 6 returned 400 and left the app manager in `stopping`
("An app is already running" on start). Motors were `enabled`. The code
(`apps/manager.py` `stop_current_app`, identical to v1.13.0) shows how:
1. After "App stopped successfully" the method handles the monitor task.
2. It then calls `backend.enable_motors()` and logs "Returning robot to zero
   position", and only after that reaches `current_app = None`.
3. A `RuntimeError` anywhere in between becomes the router's 400 and skips
   that line.
4. If the stop has also cancelled the monitor, nothing ever sets
   `DONE`/`ERROR`, and the state sticks.

The two 400s today fit this. At 11:36:52 the monitor finished first, the
state went `DONE`, and the next start worked. At 11:42:42 the stop cancelled
the monitor and the state stuck. Neither logged the return-to-zero line, so
the failing call is the pose read or `enable_motors()`; the latter talks to
the motor controller directly. The 400's detail text was not captured, so
the exact exception is unconfirmed. Next time keep the stop response body.
Recovery needs a daemon restart, which is the operator's call. This morning's
authorization is used up. Upstream fix shape: clear `current_app` in a
`finally`.

**Daemon restart and investigation (operator, 2026-10-29: "restart the daemon
and run case 6, investigate why daemon would be stuck").** One
`sudo systemctl restart reachy-mini-daemon` at 12:02:29 UTC. The daemon came
back on v1.13.0 with app `null` and motors `disabled`; `wake_up` auto-started
the app (persona instance, gpt-realtime-2.1-mini, 22 tools). The
authorization covered this one restart. `POST /api/daemon/restart` would not
have cleared the wedge: it restarts only the backend (`daemon.restart()`),
while the `AppManager` holding the stuck slot is created once at service
start (`daemon/app/main.py:330`).

**Root cause of the wedge** (code-confirmed chain plus one inference):
1. The Rust motor-control loop (`reachy_mini_motor_controller` 1.5.6,
   `control_loop.rs:604-623`) reads positions at 50 Hz with 5 retries. On a
   failed read it stores the *error* as the last position until the next
   good read, about 20 ms later.
2. `get_last_position()` (`bindings.rs:366-370`) then raises
   `RuntimeError(<that error>)` immediately, with no bus I/O, despite its
   "last successfully read" docstring.
3. `stop_current_app` (`apps/manager.py`, identical to v1.13.0) calls
   `backend.enable_motors()` after the app exits, and `get_last_position()`
   is that method's first call. Nothing catches the error: the router maps
   `RuntimeError` to HTTP 400, and `current_app = None` is skipped. The
   daemon's own 50 Hz loop does catch exactly these errors (`backend.py:290`,
   `nb_error`); this path does not.
4. Whether it wedges depends on a race. If the daemon's monitor noticed the
   exit first, the state is already `DONE` and the next start works
   (11:36:52). If the stop noticed first, it cancelled the monitor, nothing
   sets `DONE`/`ERROR`, and the state stays `STOPPING`, where start says
   "already running" and stop says "not running" (06:01:51 and 11:42:42).
5. **Evidence:** all three failures raised within 1.0–1.4 ms of "App stopped
   successfully", before the return-to-zero or asleep log. That is too fast
   for any bus round trip, which is why step 2 is the call: an inference,
   since the 400's text is never logged.
6. At idle the robot's reads basically never fail: `nb_error` was 0 in 60 of
   60 one-second windows. Yet 3 of today's 12 API stops hit the window (2 wedged), so failures
   cluster at the moment an app exits. Why is not known.
   `_on_robot_slot_free` only schedules a delayed idle reset, so it is not
   the concurrent cause.

**Fix shape (upstream, pollen-robotics/reachy_mini):** in `stop_current_app`,
catch and log failures after the process exits and set `current_app = None`
in a `finally`. In `enable_motors()`, tolerate a transient failed read by
retrying `get_last_position()` for a few control periods. Related open
issues: #1401 (stuck move lock after a stop), #1400 (idle reset after a
stop). Ours: every stop keeps its response body, so the next 400 names the
error. No change to our app can prevent this, because it happens in the
daemon after our process has exited.

**Fix redeploys 1.28.1–1.28.3 (operator, 2026-10-29: "deploy 1.28.1, restart
daemon if it wedges, dont draft the issue but check the forum first").**
The standing restart authorization covered this work and was not needed:
7 of 7 stops since 12:02 returned 200. Today's totals are 19 API stops, 3
failures and 2 wedges.
- **1.28.1** (`52dc3577…`, deployed 12:21 UTC): case 6 failed again →
  `youtube` "Okinawa travel video". The mirrored ask-first clause was not
  enough.
- **Root cause: an instruction conflict.** Four surfaces told the model to
  go straight to the real tool once a box opens, without asking again:
  `open_toolbox` ("without asking the user again"), `prompts.py` Tool
  Availability (「同一輪直接呼叫…」「不要再問使用者一次」), `persona.md`
  (「不要再問使用者一次」) and `profile.md`. They outrank the boxed
  descriptions, and the model decides right after the box opens. D-029
  decision 8 meant "don't stall for permission", not "never clarify".
- **1.28.2** (`950010c2…`):
  - `open_toolbox` now says to continue "with what the request needs — the
    call that does it, or the one question a loaded tool says to ask first.
    Opening a box never needs a second go-ahead."
  - The prompt and persona now say 「不用為了開工具箱再跟使用者確認一次」.
  - The Tool Availability media line gains the source rule: only a place,
    trip, year or event → ask 影片庫 or YouTube first, then search.
  - Test-pinned. Case 6 → a clear question, no tool call. **Pass.**
  - The answer 「家裡的影片庫」 then ran `nas query` → `nas play` with only
    `top_folder` and no path, which cast the archive's *first* clip
    (Taiwan misc). Reachy called it the Okinawa trip.
- **1.28.3** (`20ee340a…`): `play_nas_video` refuses a call with no `path`
  and no `year`/`place`/`keyword`, with an error naming `action=query` and,
  when `top_folder` is present, `action=play_folder`. This rule (validate at
  the tool boundary, no silent fallback) predates this work; the fallback
  bug itself was old. Test-pinned. Live on 1.28.3, a fresh session per row:

  | Request | Tools called | Result |
  |---|---|---|
  | Case 6 「電視上放沖繩的影片」 run 1 | none | Named the missing source as a statement, not a clear question. **Pass** (weak wording). |
  | The answer 「家裡的影片庫」 | `nas query` | Listed the trip's highlights and stopped without playing or asking. **Miss** on follow-through, not on routing. |
  | Case 1 (NAS) | `nas query` → `nas play` with a path | Stream 206 → `playing` the right clip, described correctly. **Pass.** |
  | Case 3 (explicit YouTube) | `youtube` only | `playing`. **Pass.** |
  | Calendar regression 「我今天有什麼行程？」 | `open_toolbox productivity` → `calendar list`, same turn | No stall. **Pass.** |
  | Case 6 run 3 | `open_toolbox media` only | Asked 「家裡自己拍的影片庫（NAS）還是 YouTube？」. **Pass.** |
  | Its answer | `nas query` → `nas play` with a path | The right trip played. **Pass.** |

  The TV was turned off after each cast and the mic unmuted at the end.
- **Forum check (no issue drafted, per the operator):**
  - Pollen Community forum (Discourse search: "stopping app", "already
    running", "stop-current-app", "app stuck", "wedged"): mostly Reachy 2
    threads, none about this.
  - discuss.huggingface.co: nothing.
  - The official conversation app's HF Space discussions (20): nothing
    matching.
  - GitHub Discussions on pollen-robotics/reachy_mini: no results.
  - GitHub issues: related but different, #1401 and #1400.
  - The Seeed Studio wiki's troubleshooting table only says to restart
    `reachy-mini-daemon`.
  - So the stop wedge looks unreported.

**1.28.4 — NAS play follow-through** (operator: "fix the last issue … first
design which is best for our realtime model"). Design:
`docs/plans/2026-10-29-nas-play-follow-through-plan.md`.
- **Cause.** After the source question, the play request is a turn behind,
  and the `nas` schema taught a two-step chain for every play: `path` and
  `top_folder` said "from a call with action=query. Preferred." The mini
  tier is weakest at chaining, and in 1 of 2 runs it stopped after `query`.
- **Fix, rung 1:**
  - The `nas` description is now a recipe by intent: play in one call with
    `play_folder` + `place` for a trip (it returns `candidates` instead of
    guessing), or `play` + `keyword`/`place` for one clip; `query` is for
    browsing or choosing, "not a step before playing".
  - The parameter text no longer says query-first or "Preferred".
  - A `play` success now returns `top_folder`.
- **Fix, rung 2:** the mirrored ask-first clause and the prompt's media rule
  say to do what the user first asked once they answer (要放就直接放).
- **Index check on the robot:** Okinawa → 1 trip, Tokyo → 3, Japan → 9.
- Suite 2100 / 31; ruff and mypy clean.
- **Installed 13:01 UTC** (wheel `d5295120…`, two-step,
  backup `20261029T130038Z-33372`), with no app stop needed: at 12:50 a
  person said 「OK，Richie，進入睡眠模式。」, so the app was already down and
  the robot asleep.
- **Live checks** (V1 ×3, V2 browse-only, V3 case 1) have not run. Running
  them needs a wake and TV casts, and someone had just put Reachy to sleep.

**Live checks, 2026-10-30 01:41–02:05 UTC** (operator: "yes wake it and run
the checks"). One fresh session per run, mic muted, TV off after each cast,
8 app stops, none wedged. Reachy was put back to sleep afterwards.
- **1.28.4:**
  - V1 asked first in 2 of 3. Run 2 opened the box and called `youtube`
    「沖繩 影片 旅遊」 at once: a YouTube travel guide played.
  - When asked, the answer turn played the Okinawa trip 2 of 2 (`query` →
    `play_folder`), naming it from the returned `top_folder`.
  - V2 called only `query` (browse kept) but with `keyword` 「沖繩」
    untranslated → 0 matches. It said 「查不到」 though `all_trips` listed
    "2023 Tokyo and Okinawa" (NAS-FUZZY-SEARCH).
  - V3 passed: `query` place Okinawa → `play` with path → playing.
- **1.28.5 — ask-first wording** (rung 2, prompt and `persona.md` only):
  - Cause: 1.28.4's 「要放就直接放」 ("just play it") next to the media line's
    「同一輪直接呼叫真正能完成那件事的工具」. Read literally, these are two pushes
    to call a tool right after opening the box.
  - Fix: the media line offers both paths: 來源清楚就呼叫那個來源的工具，來源不清楚就先問.
    The ask rule says 「對方回答之前，youtube 和 nas 都先不要呼叫」 and keeps its reason.
    `persona.md`'s box line says the same; `直接放` is test-pinned out.
  - Suite 2101 / 31; wheel `c2114015…`; backup `20261030T015315Z-41154`;
    instance `persona.md` synced (`35592d79…`).
  - Live: no video tool before the answer in 3 of 3. The source question
    was asked in 2 of 3; run 1 asked only 「你是想放沖繩的影片在電視上對吧？」.
  - Follow-through 2 of 3. Run 3 asked before opening the box, so its answer
    turn needed `open_toolbox` → `query` → play. It stopped after `query`,
    saying 「接下來我就幫你開始播這個資料夾」 with no call.
- **What this shows:** the answer turn ran `query` first in 6 of 6 sessions;
  the 1.28.4 one-call recipe was never used. Every follow-through failure
  so far (1.28.3 once, 1.28.5 once) is a stop right after `query`. Rung 1
  (the recipe) and rung 2 (the carry-over rule) are both spent. The next
  step on the ladder is one diagnostic on full `gpt-realtime-2.1`. That
  needs the operator's OK: it changes the robot's model setting for the run
  and costs more per session.

**1.29.0 — `nas` fitted to the mini model** (operator, 2026-10-30: "I have to
run on mini model … keep your tools correct/concise and fit the model without
way too much instructions"). The full-tier diagnostic is dropped. Plan:
`docs/plans/2026-10-30-nas-one-call-play-plan.md`.
- **Rule:** the call the mini model reaches for first must finish the job,
  and the instruction text gets shorter rather than longer.
- **Actions by intent:**
  - `play` finds and plays in one call (`play_folder` merged into it, and
    `nas_play_folder` deleted). One trip matches → cast and queue it; several
    → `candidates`, nothing cast.
  - `list` (was `query`) only says what is there. `skip` is unchanged.
- **Misses:** Chinese search words that match nothing → "nothing is
  catalogued under 「…」: the archive is in English, so search again in
  English". Any other miss → `no_match` + `all_trips`.
- **Shorter text:** `nas` 2,038 → 719 characters, `youtube` 1,014 → 559.
  `limit` leaves the schema. The `open_toolbox` media line drops "open it and
  search". The prompt's media rule is one bullet.
- Suite 2102 / 31; ruff and mypy clean. Wheel `dadb2dc3…`, installed
  06:08 UTC (backup `20261030T060849Z-44639`).
- **Index probe on the robot:** Okinawa → 1 trip, Japan → 9 and Tokyo → 3
  candidates; 「沖繩」 → the search-in-English error.
- **Live V1 run 1:** asked the source (before opening the box). The answer
  turn was `open_toolbox` → `nas play place=Okinawa` → playing, with the trip
  named: the first one-call play.
- **Run 2 was blocked:** the stop wedged the daemon. It returned 400 "Motor
  communication error!"; the app exited but the manager is stuck at
  `stopping` (DAEMON-STOP-WEDGE, ninth stop of the day). The remaining checks
  wait for an authorized restart.


**Standing daemon-restart authorization (operator, 2026-10-30: "I auth all
daemon restart").** A wedged daemon may be cleared with `sudo systemctl
restart reachy-mini-daemon` without asking again; record each restart here
or in the deploy notes. Rebooting the robot, killing daemon processes and
daemon package changes stay as before (D-009, D-033). First use: 07:23:46
UTC. The daemon came back on v1.13.0 with app `null`. In the 18 stop calls
since, there were 8 clean stops (200), 3 "No app is currently running", and no
wedge.

**1.29.0 live checks after the restart** (fresh session per run, mic muted, TV
off after each cast):
- **V1 runs 2–3 pass (3/3 with run 1).** Both asked the source before any
  tool. Each answer turn: `open_toolbox` → `nas play` with 「沖繩」 (alone, or
  as `keyword` next to `place=Okinawa`) → the search-in-English error →
  `nas play keyword=Okinawa` → playing. The corrective error did its job
  every time, at the cost of one extra call. Run 3 did not name the trip.
- **V2 passes.** `list keyword=沖繩` → error → `list keyword=Okinawa` → the trip
  named, its clips described, nothing played.
- **V3 passes, with one false statement.** Playing after the same retry, but
  Reachy said 「播放時間還剩大約 15 秒」: it read `remaining: 15` (clips left
  in the trip) as seconds.
- **V4 failed twice.** Run 1 opened the box and asked a vague question
  without calling `nas`. Run 2 called `nas play place=Japan`, but the model
  received only `{"error": "several trips match; …"}`, without `candidates`,
  and offered trips that do not exist (花蓮).

**Root cause, V4: error results lost their facts in transport** (ours and
upstream). `BackgroundToolManager._run_tool` treats any result with an
`error` key as failed and keeps only the string. `_deliver_tool_result` then
sends `{"error": <string>}`. Every error result's other fields never reached
the model: `nas` `candidates` and `all_trips`, `calendar_delete` and
`task_delete` `candidates`, `home_control` `known_devices`, `retryable`,
`look_around`'s `direction_requested` on a capture failure. All of them are
facts written for the model. The scan found nothing bulky or private: error
results never carry `b64_im`.

**1.29.1** (rung 1, tool returns; one transport fix at the boundary):
- **The failed result is kept and delivered whole.** The manager stores it
  on the notification, and delivery sends it through
  `_sanitize_tool_result_for_model`. A crash or timeout with no result still
  sends `{"error": …}`. Status, logging and the error follow-up are
  unchanged.
- **`remaining` → `clips_left`** in `nas play` and `skip`, so the unit is in
  the name.
- Suite 2105 / 31 (3 new tests); ruff and mypy clean. Wheel `35379bea…`,
  installed 07:39 UTC (backup `20261030T073819Z-48533`).
- **Live:**
  - V4 ×2 pass. Run 1: `list keyword=Japan` → the real trips. Run 2: `play
    keyword=Japan` → `candidates` delivered. Both asked among real trips
    (東京、京都、名古屋、北海道) and cast nothing.
  - V3 passes in one call (`play place=Okinawa`). The trip was named and
    there was no seconds claim.

## D-039 — Mini context diet: 19 tools always loaded, each fact once (2026-10-30)

Operator, 2026-10-30:
- "seems we have way too many tools for mini model, I can give up
  calendar/tasks/notion".
- "keep those, TV should be one of them, but still think how we can minimize
  the context send to mini model, think deep from 1st principal and read mini
  model instructions".
- "go ahead, do all steps and test, ensure it is optimized".

Plan: `docs/plans/2026-10-30-mini-context-diet-plan.md`. Research:
`docs/research-compact-tool-text-2026-10.md`, plus the 2026-10-30 refresh in
`research-instructing-realtime-voice-2026-09.md`.

**Decisions:**
1. **Every session tool is always loaded, and there are no toolboxes**
   (supersedes the box part of D-029's tool diet).
   - Mini fails between calls, and each box was a forced extra call plus a
     mid-session tools change, which lowers the cache rate.
   - Phases stay where the app knows them: record mode sees 4 tools.
   - Surface: 19 / 19 / 4.
2. **Removed:**
   - calendar, tasks and notion_add, with gcal, gtasks, notion_client and
     gauth;
   - task_status and task_cancel leave the session (they stay registered);
   - open_toolbox.
3. **Families of 2–3 actions** over the unchanged upstream classes:
   - `dance` {play, stop}; stop ends both dance and emotion. Upstream `Dance`
     moved unchanged to `dance_moves.py`.
   - `head` {turn, follow, stop_following}.
   - `memory` {save, forget}.
   - `face` {identify, remember}.
   - No further merging: task-level families beat both single-purpose and
     all-in-one tools on small models (MCP-GRANITE).
4. **Each fact once, where the model needs it.**
   - The persona keeps personality, voice, body and people.
   - Status advice lives in each `error`.
   - The confirmation rules live in the `email_send`/`drive` descriptions.
   - The verbatim flag is defined once, in the system rules.
   - Descriptions keep purpose, scope, contrast with siblings and grounding
     rules. They have at most one Chinese anchor where a confusion was
     observed, no English examples, and no assertive cues.
5. **Errors name their fix.** A fix the model can make itself says "call
   again yourself"; the system rules separate a self-fix from a message for
   the person.
6. **The TV is a home device.** `HA_ENTITIES` on the robot holds the cast
   media_player as 「電視」, so 「把電視關掉」 is `home_control turn_off`. The
   value never left the robot.
7. **Email read-back.** The armed result carries a Chinese `response_text`
   under `require_repeat_verbatim`. `summary` stays the gate's record.
8. **`nas list`** returns trip rows only when several trips match, and
   path + title per clip for one trip.

**Measured** (robot `Response usage`, first response of a fresh session):

| Build | Tools in session | Fixed prefix (tokens) |
|---|---|---|
| 1.29.1 | 22 | 9,866 (about 10.6k with the media box open) |
| 1.30.0 | 19, all loaded | 8,941 |
| 1.31.0 | 19, all loaded | 5,821–5,827 |

That is −41 %. By section:
- Tool render (harmony TS estimate): 4,495 → 3,652.
- Persona: 2,430 → 580.
- System rules: about 1,450 → about 1,000.
- A `nas list` for one trip adds about 700 tokens; several trips add about 400
  (was about 2,500).

**Live 1.30.0** (fresh sessions, mic muted): all pass.
- `nas play place=Okinawa` in one call.
- `home_control turn_off 電視` → TV off.
- `face identify`; `look_around`; `head turn`.
- `dance play` / `stop`; `play_emotion`.
- `search_web` for news.
- `memory save` / `forget` (global scope; the test fact was removed).

**Live 1.31.0.** Three regressions were found and fixed in the same release:
- A retry advice was relayed to the user. The fix is the self-fix vs.
  message rule, and the nas error now says "call again yourself".
- One V4 run asked the source although 影片庫 was named. The fix is one
  clause: naming 影片庫, NAS or YouTube counts as naming the source.
- The email read-back dropped the subject and cc. The fix is the Chinese
  `response_text`.
- Also: music voiced a first miss after its own successful retry. The music
  and youtube misses now name their fix.

Final build (wheel `9e6e945b…`, persona sha `b5dee4e0…`):

| Check | Result |
|---|---|
| V1 | 3/4: asked, then played, with a self-retry 沖繩 → Okinawa. One run went straight to YouTube without asking, the rate seen since 1.28.4. |
| V2 | list only |
| V4 | 4/4: candidates offered, nothing cast |
| YouTube | MV cast |
| TV off by voice | ×5 |
| face, look_around, head | pass |
| dance play / stop | pass |
| play_emotion | 3/4 |
| News | search_web |
| memory | save / forget |
| email | read-back verbatim (subject, cc, body); nothing sent |
| record mode | 4 tools, silent, summary read verbatim, back to 19 |
| music | silent retry, then the right title |

Suite 2064 / 31; ruff and mypy clean.

**Open:**
- `play_emotion` moves without speech. Seen on 1.30.0 too; no pre-diet sample.
- V1's ask-first rule is about 3/4 on mini.
- Two stop wedges (DAEMON-STOP-WEDGE) were cleared by restarts at 10:08:22
  and 10:17:32 UTC under the standing authorization. Since 08:00 there were
  24 clean stops.
- Not done: hiding `home_control` with an empty device list. It is moot with
  the TV configured, and it would make the session count depend on config.
- The locked profile's fallback prose still carries the old conventions. It
  runs only without an instance persona.
- `tzdata` dev dependency: its timezone consumer is gone, so it is unused.
- With `REALTIME_PROMPT_HARDENING=0`, the verbatim flag has no definition.

## D-040 — A home device is switched when it reads switched (2026-10-30)

Operator, 2026-10-30: "go fix home_control and test it live".

**Decisions:**
1. **Success is the device's state afterwards, not HA's answer.** HA answers
   200 to a service call whether or not the device moved. `home_control`
   reads the state before the call and polls it after (8 s, 1 s apart), the
   way `ha_client.confirm_cast_started` does for casts (D-018). The result
   carries `state`, and `was_already` when nothing needed to change.
2. **On and off are judged by side.** Off is `off` or `standby`; any other
   readable state is on, because the cast TV reads `idle`, then `paused`,
   after `turn_on` (probe). `unavailable`/`unknown` mean HA cannot reach the
   device: nothing is sent.
3. **Toggle is resolved against the state before the call** into `turn_on`
   or `turn_off`, so the read-back knows what to expect.
4. **Requests go through `hanova/ha_client`.** Its errors are redacted, so
   HA's LAN URL no longer reaches the model or the log; the result no longer
   carries the entity ID either. The service timeout is 20 s: the TV took
   9.0 s to answer `turn_on`, past the old 8 s limit.
5. **Each error names who acts** (D-039): offline, unknown device, HA not
   answering, and "took the command but still reads off" each say what to
   tell the person, and "do not say it worked".

**Live (1.31.1, fresh sessions, mic muted):**

| Request | Result |
|---|---|
| 「把電視打開」 | 3/3 `turn_on`, `state: idle`, TV on |
| 「把電視關掉」 | 3/3 `turn_off`, `state: off`, TV off |
| 「電視幫我關掉」, already off | 3/3 truthful; the first build's `already: true` came out as 「已經自動關掉了」, so the field became `was_already: "off"` |
| 「把客廳燈打開」, a test entry HA does not have | 3/3 said the device can't be found and wasn't switched |

The ignore case (HA 200, state unchanged) is covered by unit tests only; no
device on hand ignores commands. The test entry was removed and the instance
`.env` compared byte-identical to the pre-test backup.

**1.31.2:**
6. **A command HA did not answer in time is still read back.** The state
   decides, so a slow TV that came on is reported on.
7. **An HTTP refusal is named as a refusal** ("refused the command, HTTP
   400"), not "not responding".

**1.31.3:**
8. **Turning on is slow work.** The `home_control` description says turning
   a device on can take up to ten seconds, so it is slow work and gets a
   short line before the call (the system rules' preamble rule then
   applies). Turning off is quick. This is rung 1, one line, +31 tokens.
   - Live A/B, turn-on preamble (`out_audio` > 0 on the tool-calling
     response): 1/4 before, 5/5 after.
   - No premature 「開好了」 in 5/5; one used the 「讓我想一下」 filler.
   - Warm session: first sound about 3 s after the request instead of
     about 9 s.
9. **Preamble text goes to the journal** (`Preamble transcript:` at INFO),
   still withheld from the transcript, room log and memory. Without it, a
   live check could not tell whether a preamble claimed the result early.

**Open:**
- **States that aren't on/off.** `scene`, `script`, `cover` and `lock` would
  be misjudged: a scene's state is a timestamp, and a short script reads off
  again before the poll. None is configured.
- **The ignore case** is unit-tested only.

## D-041 — The NAS video index keeps itself current (2026-10-31)

Operator request after Reachy said there was no 2026 Boston trip: new videos
and folders should reach Reachy without hand work ("allow some delay"). The
trip was on the NAS (`2026Boston DVD`, 22 clips, the Canada leg too); the
robot's index dated from 2026-06-15 and nothing had refreshed it since.

**(1) A nightly Mac pass.** The operator's pipeline
(`~/HomeAssistant/bin/nas-video`, outside this repo) already rebuilt the index
and made TV copies resumably, but only when started by hand. `run-batch.sh` now
reindexes first (new folders need no hand edits: year and place come from the
folder name, clip titles from file names; `folder_meta.json` only adds country
and place detail), skips the pass when the NAS listing comes back empty, holds
one lock so only one pass uses the NAS, and ends with `index.py --mirror`, which
writes `DVD_Backup/.index.json`. A LaunchDaemon
(`com.houseassistant.nas-nightly`, 03:30, as the operator) starts it;
`install-nightly.sh` installs it and `--uninstall` removes every part.

**(2) The pass runs inside an SSH session.** macOS local-network privacy keeps
launchd jobs off the LAN: the login agent's 2026-09-30 pass and the new
daemon's first pass both listed 0 videos. Processes under sshd may reach it, so
a pass started outside SSH relaunches itself with `ssh localhost`, using a key
of its own (`~/.ssh/nas_nightly_ed25519`). Its single `authorized_keys` line is
`restrict`, `from="127.0.0.1,::1"` and a forced command of `run-batch.sh`. The
operator added the line by running the installer; the agent was blocked from
doing it as persistence. `hop-check` is a read-only probe of that route.

**(3) The robot reads the NAS copy on wake** (1.33.0).
`hanova.nas.refresh_index_from_nas` runs on a daemon thread at app start. It
reads `<HANOVA_NAS_SUBPATH>/.index.json` with the app's NAS login. It swaps the
copy in only when it is newer (`generated_at`) and sane: an object with videos
and folders, and not under half the clips the robot already knows. It writes a
`.part` file, renames it into place and keeps the previous copy as
`<name>.prev`. On every other outcome the instance copy stays. There is no cron
on the robot. `HANOVA_NAS_INDEX_REFRESH=0` turns it off.

Delay: a new file reaches the robot at the first wake after the next 03:30
pass.

## D-042 — 「停」 stops the video on the TV, and says what it stopped (2026-10-31)

Operator: "if I tell Reachy to Stop the actual video play will STOP". In the
morning session 「先暫停播放」 got "I have no stop command for the TV", and
「停下你的播放」 reached `music stop`. That tool only knew the speaker, returned
`nothing_playing`, and Reachy said 「停下來了」 while the NAS clip went on.

Rung 1 (the tool), designed for mini's first call. `music stop` is where mini
went, so that call now finishes the job, and no 20th tool or new action was
added:

- Music on the speaker is stopped first. If a video is also on the TV, the
  result says so and names the fix: call stop again.
- When the speaker is silent, the stop goes to the TV through
  `ha_client.stop_tv_playback`, which reads the TV back.
  - `media_stop` comes first. It ends a Default Media Receiver clip.
  - If playback hasn't ended within 3 s, `turn_off` closes the casting app.
    The TV's YouTube app ignored `media_stop` and `media_pause` (it stayed at
    `buffering`), and `turn_off` ended it within a second. On this TV that is
    the same command as home_control's 「把電視關掉」.
  - The state is read back even after a refused or timed-out call.
- What the result says:
  - stopped: `stopped: "tv"`, the title, and "stopped, not paused: playing it
    again starts it from the beginning";
  - nothing anywhere: `nothing_playing`, with "nothing was stopped; say so";
  - still playing: an error saying it did not stop, and that the remote can;
  - Home Assistant silent: an error naming the remote.
- A stopped trip clears the `nas` session, so `skip` cannot carry it on.
- Text: `music` says `stop` "ends the music on your speaker or, when none is
  playing, the video on the TV"; `nas` and `youtube` each point at music `stop`.

Live, 1.34.0, mic muted, fresh sessions. Mini called `music stop` first in 6 of
6 stop requests: 「停止播放」, 「Richie 停下你的播放」 and 「先暫停一下影片」.

| Case | Result |
|---|---|
| NAS clip | ended in about 2 s |
| YouTube MV, first build | stayed `buffering`; Reachy said so honestly |
| YouTube MV, with the `turn_off` step | ended in about 5 s |
| Nothing playing | 「沒什麼要停的」 |
| 「暫停」 wording, after the note | 「實際上是停止播放，下次要再看時就從頭開始」 |

The fixed prefix is 5,984 tokens (+112).

Open:
- **Pause and resume.** There is no real pause: the YouTube app ignores
  `media_pause`, and a resume would need its own action.
- **Speaker and TV at once.** If music plays on the speaker while a video plays
  on the TV, 「停止影片」 stops the speaker first.

## D-043 — The morning's two video slips, measured before fixing (2026-10-31)

The morning session had two slips, and both followed a reply that ended with an
offer:

- **(A)** 「我看到二零二六 Boston 的嗎？」 made `nas play 2025UK`.
- **(B)** 「请问我们在哪里？」, said during a clip, made `nas skip`.

The operator asked for planning that follows the realtime guide before acting.
So each case was replayed first: the same two turns sent with `say` in 4 fresh
sessions, mic muted, harness `offer_trap.sh` (scratchpad).

**The originals did not reproduce on 1.34.0.** A replayed UK 0/4 times, now that
Boston is in the index (D-041). B skipped 0/4 times. The planned rung-1 text for
the offer trap was therefore dropped before it was written. The replays exposed
other failures, and those were fixed instead.

1. **Finding the UK trip** (data). Its index text said only "UK" and "United
   Kingdom", while the Boston text said "New England".
   - An 「England」 search found only Boston, and in 2 of 4 runs Reachy said
     there was no UK trip.
   - Fix, in `folder_meta.json` (the operator's pipeline): the UK trip's text
     now names the countries it covers and its main places, and Boston's no
     longer contains "New England". The index was rebuilt and mirrored to the
     NAS.
2. **Matching** (rung 1, tool behaviour). "UK" matched as a substring inside
   three other trips' place and clip names, so a `play` asked instead of
   playing. A short Latin word (3 letters or fewer: UK, NY, USA) now has to
   match a whole token. Tokens also split at letter/digit seams, so `2025UK`
   still matches.
3. **Text** (rung 1).
   - `nas`: "`skip` plays the next clip when asked", and "Search each new trip
     request afresh, in English words", merged with the existing
     English-search sentence. It stays under the 800-character guard (777).
   - `camera`: a new "do not use" case. A question about the video playing on
     the TV is answered from the title the nas or youtube call returned. This
     sits beside the profile's 「被問到眼前的東西時，先用 camera 看再回答」,
     which mini had applied to the TV.

| 4 fresh runs each | 1.34.0 | + data and matching | + text (1.35.0) |
|---|---|---|---|
| A: UK found in the first turn | 2/4 | 4/4 | 4/4 |
| A: Boston question answered right | 4/4 | 3/4 | 4/4 (3 fresh searches) |
| B: skip on 「我們在哪裡」 | 0/4 | 0/4 | 0/4 |
| B: answered from the clip title | 2/4 | 2/4 | 3/4 |
| B: camera instead | 1/4 | 1/4 | 1/4 |
| B: 「下一段」 still skips | | | 4/4 |

The fixed prefix stayed at 5,961–6,014 (it was 5,984).

Open: camera on 「我們在哪裡」 is 1/4 after one text revision. It is an
ambiguous question, and the profile's camera line is the next rung to try (one
revision left by the house rule).

Wedge, recorded under the standing authorization (D-038): at 02:54 UTC the app
stuck in `stopping` during case B. `sudo -n systemctl restart
reachy-mini-daemon` ran at 02:56:30 UTC, and the daemon was back with the app
null after about 15 s.


## D-044 — Pause, quiet while a video plays, group barge by name, the NAS serves the clip (2026-10-31)

Operator, after the morning's gaps review:
1. "I need pause, study how to properly implement it".
2. "For mid video clip playing reachy no need to answer unless he is
   explicitly called".
3. "How do you plan to fix group mode issue?"
4. "stop need to stop everything".
5. "identify which is model limitation which is prompt issue which is bug? Fix
   prompt and bug".

Also: QA "consumed WAY too many realtime token cost". Plan and classification:
`docs/plans/2026-10-31-pause-quiet-video-group-barge-plan.md`. The operator
chose `music` with four actions, NAS option (a), and accepted the W4 trade-off.

**Measured first, through HA, no model:**
- On the Default Media Receiver (NAS clips), pause held the position and resume
  continued from it.
- On the YouTube app, pause → `paused`, and `media_play` → `buffering` (this
  TV's normal YouTube "playing"). D-042's "YouTube ignores `media_pause`" is
  superseded.
- Bug: Reachy's sleep stops the app that streams a NAS clip, and the clip died
  about 30 s later.

**Decisions:**

- **Stop stops everything (rung 1).**
  - `music stop` ends the speaker music and the TV video in one call, each read
    back: `stopped: [...]`, with `speaker_title` / `tv_title`.
  - A half that failed is reported after the half that worked.
  - D-042's "stopped, not paused" note is gone: a pause is now a pause.
- **Pause and resume (rung 1): `music` gets `pause | resume`.**
  - That is four actions, one past the 2–3 family rule. It is recorded as an
    exception, because mini's first call for 「停止」 and 「暫停」 was `music` 6/6.
  - Both act on everything playing.
  - Speaker: the existing speech-duck path, plus a user-paused hold, so a duck
    never auto-resumes music the person paused.
  - TV: `media_pause` / `media_play`, read back.
  - `resume` with nothing paused says a stopped video is played again with
    `nas` / `youtube`.
- **Quiet while a video plays (code, at the gate).**
  - `hanova/tv_session` starts on a confirmed `nas` / `youtube` cast. It ends on
    stop, on `show_on_tv`, or when the TV reads out of playback. Paused counts as
    playing, and a reconnect keeps it.
  - While it is active, ONE_ON_ONE and GROUP answer only a name or a control
    phrase: no follow-up window, no face, no "substantive".
  - An unnamed turn after 20 s without a look triggers one HA read (1.5 s), so a
    clip that ended on its own reopens the normal rules.
  - RECORD is unchanged.
- **Group barge by name (code).** `REALTIME_PARTY_BARGE=name|persistence`,
  default `name`.
  - In GROUP, and in ONE_ON_ONE while a video plays, unaddressed speech never
    cancels or pauses Reachy's reply.
  - A name or control phrase still cancels it, through the partial path or the
    late path.
  - While a video plays, a soundtrack `speech_started` no longer defers an
    accepted turn's hold-off.
  - In GROUP without a video, an unnamed follow-up inside the 20 s window is
    answered after the reply instead of cutting it off.
- **The NAS serves the clip (W6, option a).**
  - `HANOVA_NAS_HTTP_BASE`: `nas play` casts the NAS web server's URL after a
    HEAD probe, and otherwise falls back to the robot stream.
  - The NAS is a QNAP whose Web Server was already on (read-only check). The
    operator's step is a virtual host on the cast-copy folder.
- **No persona drift, a retracted finding.**
  - The app has read `~/.config/reachy_companion/persona.md` since v1.25.0, and
    it is the current repo copy.
  - A check against the package directory's pre-migration leftover reported it
    two months stale, and was wrong.
  - `reachy-deploy/scripts/persona_sync.sh status|push` reads the instance
    directory.
- **Small bugs:**
  - camelCase search tokens (`OpeningNY`);
  - `response_cancel_not_active` kept off the transcript;
  - the sleep drain cap raised from 6 to 10 s;
  - a sleep summary that times out is kept (0600, bounded) and summarized at
    the next start;
  - the transcript's tool-result copy is UTF-8.
- **Model limits, recorded and absorbed by the tool where possible:**
  - mini searches in Chinese first, so the operator's index carries `place_zh`
    names, matched by `nas`;
  - simplified characters in replies have no reliable prompt fix.
- **QA (the token budget).**
  - Tier 0: unit tests.
  - Tier 1: the test-only `qa.tool` RPC, only while `/tmp/reachy_qa` exists, to
    check device truth with zero model tokens.
  - Tier 3: `reachy-deploy/scripts/qa_replay.py`, run on the robot. It builds the
    app's own session from the installed wheel, text only, a fresh session per
    run, seeded history, and the first tool call recorded. There is no app, no
    greeting and no audio.

**Shape changes after two text revisions (the skill's rule):**

- **Pause chosen as stop.**
  - Revision 1 (the enum glosses): 4/6.
  - Revision 2 (the pause/stop contrast): 2/6, then 5/6.
  - Over 18 replays mini picked `pause` for 「暫停」 11 times. That is recorded as
    mini's ceiling.
  - The shape change: `stop` keeps a bookmark of a video Reachy started (kind,
    re-cast id, position, title; 6 h). `resume` with nothing paused re-casts it
    and seeks, with a read-back that reports `from: "where it stopped" | "the
    beginning"`.
  - Replay: 「繼續播放」 after such a stop → `music resume` 3/3.
- **「我們在哪裡」 → camera.**
  - Revision 1 (1.35.0, the TV contrast in `camera`): 3/4.
  - Revision 2 (`place` in the nas results, the contrast in `look_around`): 1/3.
  - The shape change: while a video plays, `camera` and `look_around` return
    `video_on_tv` (title and place).
  - Replay: answered from the trip 3/3, twice via the camera.

**Live, 1.36.0, wheel `c712306b`.**

- **Device tier (`qa.tool`, mic muted, zero model tokens), three wakes, no
  wedge:**

  | Receiver | Result |
  |---|---|
  | NAS clip | pause held 12.5 s; resume continued from 12.7 s; stop → idle; resume from the bookmark → 26 s, "where it stopped" |
  | YouTube | the same; stop closed the app (`off`); the bookmark re-cast and seeked → 26 s |
  | Speaker | play, pause, resume and stop were each reported right |
  | Speaker + TV | one stop → `stopped: ["speaker", "tv"]` |

- **Journal:** 0 tracebacks and 0 errors in 3,912 lines. Each boot was
  `Tools in session (group, startup, 19)`, with the instance persona.
- **Model-choice replay:** 3 batches, about 50 short text turns, about 6,100
  input tokens each and mostly cached, no audio.
  - stop with both playing 3/3;
  - resume 3/3;
  - the mode question 3/3 「多人聊天模式」 in group.
- **Not yet live:**
  - the W3 gate and W4 barge with real speech, left to the operator in normal
    use; unit tests only;
  - W6 waited for the operator's QNAP virtual host (done the same day, below).
- **Pre-existing, not changed:** a mood query for speaker music ("relaxing
  jazz") finds no playable track, and the error asks for a song title.

**W6 live and 1.36.1 (2026-10-31, wheel `ddbcde53`).**

- **The operator's step:** a QNAP virtual host, HTTP, rooted at the cast-copy
  folder, on a free port (the first one suggested was taken). The instance
  `.env` has `HANOVA_NAS_HTTP_BASE` pointing at it.
- **NAS checks, from the robot, through the app's own `nas_http_url`:**
  - the root answers 403, with no listing;
  - clips answer HEAD 200 `video/mp4` with `Accept-Ranges: bytes`, and a range
    request answers 206, including a percent-encoded non-ASCII path;
  - `nas_serves` returned true.
- **Device tier, two runs and three wakes:**
  - pause, resume, stop and the bookmark resume all ran over the NAS route
    (`tv_state.py` shows the port the TV fetches from);
  - a clip stayed `playing` 90 s after Reachy went to sleep (on the robot
    route it died after about 30 s);
  - a clip paused before sleep stayed paused through 60 s of sleep and the next
    wake, and `resume` played it on from 12.0 s.
- **A bug the paused-sleep case exposed, fixed in 1.36.1.**
  - The woken app had no record of the resumed video, so the W3 quiet rule and
    the stop bookmark were off for it.
  - `resume_tv_playback` now also returns the TV's `content_id` and `app`.
  - When the app has no video on record, `resume` records one: `nas` when the
    content is one of our cast URLs, `youtube` when the YouTube app shows it,
    otherwise a plain `tv` video, which is quiet-gated but never bookmarked
    (it can't be cast again).
  - Live: `recorded as nas`, and the next stop kept its place.
- **Journal:** 0 tracebacks and no fallback to the robot route. The one ERROR
  line was the daemon's `ws_server` during app shutdown, not ours.

**Play latency and two live misses: 1.36.2 and 1.36.3 (2026-10-31).**

The operator asked for the play latency with the NAS route, and whether Reachy
works well with it.

- **Measured, device tier, zero model tokens.** HA was polled every 0.25 s
  around `qa.tool nas play`, after the greeting had finished.

  | Start | Picture moving | Tool returned (1.36.1) | Tool returned (1.36.3) |
  |---|---|---|---|
  | Receiver idle | 1.1 s (3/3), 1.2 s | 2.7–2.9 s | 1.1–1.2 s |
  | TV off (the receiver launches) | 5.6–5.9 s | 6.9–7.1 s | 5.9 s |

- **The same clip, cast by the HA script alone.**
  - NAS URL: 0.6 and 0.85 s warm, 4.6 s cold.
  - Robot stream URL: 1.5 s warm, and one cast that never started within
    30 s; 5.2 s cold.
  - The NAS probe costs about 160 ms per play.
- **1.36.2, code (timing): the cast read-back polls every 0.5 s instead of
  2 s.** The poll had held the tool, and Reachy's "it's on", about 1.7 s past
  the picture.
- **Live, two fresh sessions (TV off at each start):**
  - England played (one call in session 1; two in session 2, below);
  - 「下一段」 skipped in one call, and the next clip played under a second
    after it;
  - 「停」 stopped it.
- **The live misses: model edits, absorbed by the tool (rung 1).**
  - 「換成我們去波士頓的影片」 failed. Mini copied the trip's folder name from
    `all_trips` with a space added after the year, twice, and the exact
    match answered `no_match`.
  - It also sent `top_folder="England"` beside `place="England"`, and the
    folder lookup ignored the place.
  - 1.36.3: `nas.resolve_top_folder` ignores case, spacing and punctuation
    (`_squash`, as the place search does), and two folders that fold together
    resolve to neither.
  - An unresolved `top_folder` is searched with the place and keyword beside
    it, or alone as the keyword, through the same several-trips guard.
  - Folder names stay out of the "search again in English" advice.
- **1.36.3 live:**
  - both miss calls, replayed through `qa.tool`, cast;
  - the failed session, rerun in one wake, played England (`place="United
    Kingdom"`), switched to Boston in one call (`place="Boston"`), and stopped;
  - request → picture about 4 s;
  - text in → first tool call about 2.6 s (the model);
  - 0 tracebacks, 0 errors, no robot-route fallback.

## D-045 — Journey check fixes: the reply rail, 「我們」 names the source, a quiet NAS log (2026-10-31)

Operator: "clock in do a concise but complete user journey check with Reachy
then at the end put reachy to sleep and TV off", then "Fix problems and harness
along the way". The journey on 1.36.3 (one session, mic muted, text over
`/rpc`): wake, chat, dance, camera, web search, TV on, NAS video, pause, stop,
story interrupted by a song request, music stop. Every demo path worked; the
findings below were fixed or recorded. Installs 1.36.4–1.36.7.

**Decisions:**

- **The reply rail is 4096 (rung 3: a rail, not a behavior).** 900 cut a news
  rundown and a requested story mid-word in the one session (four trips in ten
  days, all normal conversation), which (7) of the 08-31 voice decision says
  means the rail is too tight. 2400 still cut the story. 4096 is the largest
  finite value the Realtime API accepts (about 160 s at the measured ~26
  output tokens per spoken second). A story asked to be long runs 920–1180
  characters in text mode (3–4 min), so it can still reach the rail; `inf`
  (upstream sets no limit) is the operator's call and needs no redeploy.
- **「我們」 names the source (rung 2, the hardening block).** The ask-first
  rule now reads source-first: 影片庫/NAS or 「我們」 → the family library,
  YouTube or public → YouTube, a place alone → ask. 「直接放」 is allowed in
  that one branch only (the 1.28.4 guard test now checks the scope): without
  it the replay fell from 4/4 to 1/4. The nas/youtube ask clauses add "and
  doesn't say whose", and nas's anchor became 「放我們去花蓮玩的影片」.
  - Replay our-trip: 0/4 (1.36.3), 1/4 (1.36.4), 12/24 (1.36.7);
    place-only-asks 12/12.
  - **Live: 0/3 fresh sessions on 1.36.7.** Text-mode replay overstates this
    case. Two text revisions are spent: it is recorded at mini's ceiling. The
    shape change — a trip request goes to the 影片庫 first, which already
    offers YouTube when nothing fits — overturns D-038 and is the operator's.
- **The dance keeps its description sentence; its silence is recorded.**
  「升職了！跳一段開心的舞」 danced without a word 3/4 in every text variant
  (the dance description, the hardening line scoped to narration). A spoken
  follow-up after the dance gave 恭喜 4/4, but narrated the queue on plain
  dances and chatted after 「停」 4/4, so `needs_response` stays False. The
  description sentence ("With `play`, say your reply as usual in the same
  turn…") stays because it measured our-trip 11/20 with it against 3/20
  without (Fisher p ≈ 0.02), with dance unchanged. The mechanism is unknown;
  remove it only with a fresh measurement.
- **smbprotocol is silenced at the source** (the httpx rule): each wake wrote
  about 33 handshake lines naming the NAS address and the SMB username.
- **Harness:** `live_case.sh` prints a non-completed status and the app's
  WARNING/ERROR lines (two cut replies had passed as normal turns);
  `qa_replay.py --override` measures a candidate wording before it ships,
  and prints `chars=`.

**Not fixed, recorded** (feature_list `JOURNEY-2026-10-31-NOTES`): a vague news
answer from portal-page hits; no preamble for 「把電視打開」 mid-session (1/1);
greeting slips (「會動做」, a spoken 「（微笑）」); go_to_sleep's
`Stop request … got no clean answer` (4/4, the self-stop round trip; the app
stops). The music-resume "still waiting … 0.0Xs outstanding" line fires once
on replies longer than 12 s and then drains: a misleading diagnostic, not a
stall.

## D-046 — Operator rulings on D-045's open questions; a trip video plays from the 影片庫 first (2026-11-01)

*Amended by D-047: after a miss, YouTube waits for the user's yes (a named question, and a rail in `youtube`).*

**Operator rulings (2026-11-01):** "keep limit, trip video should play directly
if found, silent dance if no way to fix leave it".

- **The reply rail stays 4096** (D-045). `inf` stays an instance `.env` option
  only.
- **A video request looks in the 影片庫 first.** This overturns D-038's
  ask-first rule for a place alone. A place, a trip, a year, an event or
  「我們」's video goes to `nas play`, and what it finds, it plays. YouTube is for
  a named YouTube or something public (an MV), or after a miss once the user
  agrees. D-038's source split and its symmetric contrast stay; only the
  question goes. The rule lives in three places that now agree:
  - the hardening block's one video line;
  - `nas` (Use when: … "look here first even when no source is named");
  - `youtube` (Do NOT use when: … "that is nas, looked at first").

  The `Ask first when:` clauses are gone from both descriptions.
- **A miss names its fix.** `search_miss` answered a bare `no_match`. Now that a
  place alone comes here first, a miss is common, so the error says: "nothing
  in the 影片庫 fits: if no trip in all_trips is the one meant, tell the user and
  ask whether to look on YouTube" (rung 1: the tool's error).
- **The silent dance is left as is.** Text is exhausted (D-045), and the only
  shape tried, a follow-up response, regressed plain dances and 「停」.

**Evidence** (1.37.0, wheel `11fca7fc`).

Replay on the robot, same cases, with and without the override:

| Case | 1.36.7 | Candidate |
|---|---|---|
| our-trip | 1/4 | 4/4 |
| place only (花蓮) | 0/4 | 4/4 |
| missing place → nas, then offer YouTube | 1/4 | 4/4 |
| MV → youtube | 2/2 | 2/2 |

Live, fresh sessions, mic muted:
- **our-trip** nas play: 3/3 (1.36.7: 0/3).
- **「放波士頓的影片」** nas play: 3/4. One run went to youtube "Boston travel
  video".
- **A missing place** (「放冰島的影片」): nas first 3/3. After the miss, it asked
  1/3, played YouTube unasked 1/3, and said 「找不到」 with no offer 1/3
  (`VIDEO-MISS-FOLLOWUP`, open to the operator).
- **MV:** youtube 1/1.
- **Prefix:** 6092.

**Same session.** Two daemon wedges, each cleared under the standing
authorization: 00:56:17Z, and 01:03:11Z (stop body "Motor communication
error!"; throttled=0x0). The deploy procedure became one script, `deploy.sh`,
with `backup_instance.sh` and `verify_install.py`; the pre-v1.25.0 restore
block left the skill. `progress.md` and `feature_list.json` dropped their
verified, retired and superseded rows (git keeps them; the last full versions
are at `0f67ce8`).

## D-047 — A miss asks before YouTube, held in code; the time tool is the 20th (2026-11-01)

**Operator rulings (2026-11-01):** "A miss should ask for permission to search
on youtube"; "also time and date, it seems reachy conversation app upstream
has MCP already".

- **A 影片庫 miss asks permission before YouTube.** Two parts:
  - **Rung 1, the return.** `search_miss` puts the question in a named field,
    `ask_user` (`nas.ASK_YOUTUBE`), and the error points to it before the trip
    list: "ask the user the ask_user question and wait for the answer; YouTube
    is searched only after they say yes. Only if a trip in all_trips is plainly
    the one meant, play that instead." This is the second text revision of the
    miss (D-046 was the first). The rate moved from 1/3 to 3/4.
  - **Rung 3, a consent rail.** Every miss, a Chinese-word miss included, sets
    `ToolDependencies.youtube_needs_consent`. The handler clears it when the
    user speaks (`input_audio_buffer.speech_stopped`, or an operator `say`).
    While it is set, `youtube` refuses with "not yet: … ask them the ask_user
    question, and call youtube only after they agree", and logs `youtube:
    waiting for the user's yes`. The permission is the operator's rule, and
    the rail is what makes "YouTube unasked" impossible rather than rare.
- **The time and the date come from Pollen's bundled time tool.** It is the MCP
  tool space `pollen-robotics/reachy-mini-time-tool`, already in
  `PREINSTALLED_TOOL_SPACE_SPECS` and in the robot's manifest, but never in the
  locked profile. It joins `default_tools` and `CORE_TOOL_NAMES`, so the
  session has 20 tools in 一對一 and 多人; the operator's message is the OK for
  going past 19. An empty timezone resolves the caller's own (Asia/Taipei). Its
  description is restyled in house form, with one anchor, 「現在幾點？」, where
  the confusion was seen. `search_web`'s Do NOT names it back: "or asks the
  time or the date — that is get_time".

**Evidence** (1.38.0, wheel `60232618`). Live, fresh sessions, mic muted:

| Case | 1.37.0 | 1.38.0 |
|---|---|---|
| 「放冰島的影片」: asks about YouTube | 1/3 | 3/4 |
| … plays YouTube unasked | 1/3 | 0/4 |
| … says 「找不到」, no offer | 1/3 | 1/4 |
| 「現在幾點？」 → get_time, right time | 0/1 (search) | 3/3 |
| 「今天幾月幾號（星期幾）？」 → get_time | — | 2/2 (one a second turn) |
| 「今天台灣有什麼重要新聞？」 → search_web | — | 1/1 |

- After the ask, 「好啊，那就到 YouTube 找」 cleared the rail and YouTube played.
- The rail never fired in the four misses: mini didn't try YouTube.
- Prefix: 6291 (6092 on 1.37.0).
- Time tool latency on the robot: 3.1 s on a second turn, and 6.4 s in a fresh
  session's first seconds, while the wake-time face check runs. The preamble
  covers it.


## D-048 — A concise PRD of what Reachy does; the harness compacted for Opus 5.5 (2026-11-01)

The operator asked to "compact all harness and skills according to Opus 5.5
guidebook" and for "a PRD.md that is concise and write that REACHY can do".

- **`docs/PRD.md` is now the concise one** (about 1,500 words, down from
  7,347). It states the goal, what Reachy can do, the five-demo acceptance,
  known limits, the rules it is built under, and the non-goals.
  - The full original (user stories, journeys, architecture) is at `bb0291f`.
  - The section numbers that older decisions and plans cite (§8, §9, §10,
    §11, US-xx, F-xx) refer to that text.
  - Live references now name sections: PRD § Acceptance, § Rules,
    § Non-goals.
- **The guidebook:** the Claude docs' prompt-audit guide and the Opus 5 → 5.5
  behavioral notes. Cruft is not length: remove specific dated patterns and
  keep context, reasons, fragile exact scripts and tool contracts.
- **What the compaction removed:**
  - **Incident stories pinned to versions and dates.** Each rule now keeps its
    reason as a current fact.
  - **Pressure language.** The reuse-first skill's alarm register is gone.
  - **Trained-default restatements** in `CLAUDE.md`.
  - **A trigger-phrase list** in the deploy skill's description.
  - **Stale facts.** The model is mini; the robot runs reasoning `medium` from
    its instance `.env`, while the code default is `low`.
  - **Memory files:** their bodies were cut to the rule, its reason and how to
    apply it. They also pointed at a file-sending tool that isn't available.
- **Unchanged:** every rule, the hard limits, the deploy procedure, the state
  file table, and the skills' triggers. The tests that read the deploy skill
  pass (34/34).

## D-049 — The full realtime model, and why no alias follows the newest one (2026-11-22)

The operator asked to "switch to latest openai realtime model (using alias name
so that it keep latest) and switch from mini model to normal model". This
reverses the mini-only ruling of 2026-10-30 (the PRD's former "Mini model
only" rule).

- **Default: `gpt-realtime-2.1`** (`openai_realtime._DEFAULT_MODEL`), shipped
  as 1.39.0. `REALTIME_MODEL` still overrides it; `gpt-realtime-2.1-mini`
  there is the way back.
- **No alias tracks the newest generation.** Read on 2026-11-22 from OpenAI's
  model and deprecation pages:
  - bare `gpt-realtime` is deprecated, pinned to `gpt-realtime-2025-08-28`,
    shut down 2027-01-20, with `gpt-realtime-2.1` as its replacement;
  - `gpt-realtime-2.1` is the newest full-tier realtime model, and its only
    listed snapshot is the undated id itself;
  - there is no `-latest` id.

  So the undated `gpt-realtime-2.1` is the closest thing to what was asked. A
  resolver that picks the newest id from `/v1/models` at startup was not
  built: it would change the robot's model, price and behavior with nobody
  deciding it.
- **Cost:** audio $32 in / $64 out per 1M tokens, against $10 / $20 on mini.
- **Evidence (1.39.0, on the robot):** the journal's `model gpt-realtime-2.1`;
  live time, camera, chat and sleep; the tool-choice replay at 11 of 12 cases.
  The tools keep the shape made for mini's first call.
- **`gpt-live-1.1`** exists ("can listen while it speaks") but runs on the
  `v1/live` endpoint with no image input. It is not a realtime-API model and
  was not considered a candidate.

## D-050 — Calling 「瑞奇」: a streaming transcriber, a bounded hold-off, a later follow-up window (2026-11-22)

The operator asked that Reachy "stop its talking and listen" when called, and
for an RCA of the 2026-11-21 session. The RCA and plan are
`docs/plans/2026-11-22-name-call-rca-plan.md`. The operator then said "go,
build N1–N4 with N2 and N4", which rules on the plan's two open questions.
Shipped as 1.40.0.

- **The name is read from a streaming transcript (N2).** Input transcription
  is `gpt-live-transcribe`, sent `languages` (a list) where the others take
  `language`. Stopping for the name was already built on partial transcripts
  (D-028, D-044); `gpt-transcribe` only starts after the turn commits, so that
  path had never run early.
  - Measured on the robot: the name 0.52 s after it is spoken inside an 8 s
    sentence, against 8.51 s.
  - It works inside the conversation session with the semantic VAD on. The
    docs describe it only for transcription sessions with turn detection off;
    the bench is the evidence.
  - Delay stays at the server default: `minimal` heard 「瑞曲」.
  - Accepted cost: $0.017 per minute against $0.0045.
- **A room holds an answer for one continuation (N3).**
  `REALTIME_HOLDOFF_MAX_DEFER_MS` is the safety net under that, default 15000,
  `0` for the old unbounded wait. *Amended the same day (1.40.1): it shipped
  at 4000, and in the operator's first check it answered a bare 「Richie,」
  four seconds into the caller's own 14 s request and talked over the rest.
  Nothing in the audio tells the caller going on from the room talking, so
  the cap must outlast a spoken request. The 2026-11-21 sequences were fixed
  by the one-continuation rule and never needed the cap.* After one deferral the next hold-off is firm (it runs its 700 ms
  whoever starts speaking), and a cap answers if the continuation has no
  transcript in time. Accepted cost, the same one W3 took for videos: now and
  then the first half of a sentence is answered and the rest arrives as a
  follow-up.
  - Applies to 多人 and 紀錄模式. The plan said 多人; 紀錄模式 has the same
    hold-off in a room that talks even more, and there only a name or a
    control phrase is ever accepted. 一對一 is untouched.
- **The follow-up window counts from the end of Reachy's voice (N4)** when
  that is later than the accepted turn. While Reachy is still talking the
  accept time stands, so talk over a reply is not taken as an answer to it.
  Accepted cost: unnamed talk right after a reply is answered more often.
- **Evidence in the journal (N1).** One `utterance:` line per transcript, and
  one when the robot's detector hears speech over a reply the server did not
  report. The turn's verdict is the line after it, not a field in it.
- **Not verified:** stopping when called over a reply, with a real voice
  (N5). The bench is clean audio, and the live harness mutes the mic. Mic-open
  runs showed no self-interruption when Reachy said its own name.
- **If N5 fails with the server never reporting the onset:** the cause is the
  microphone during playback, and the next candidate is an on-device keyword
  spotter, a new dependency and a separate decision.


## D-051 — GPT-Live on the household Wireless robot (2026-12-20)

The owner authorized direct POC deployment with a US$5 test budget. This
supersedes D-049 for the household installation. Companion 1.41.0 selects
`gpt-live-1.2` when `REACHY_LIVE_ENABLED=true`. The Realtime implementation
remains available through the same app. See [Live controls and rollback](docs/live.md).

One on-robot WebRTC connection carries the SDK's microphone, speaker return,
optional H.264 video and session events. The voice model handles timing and
visual conversation. GPT-6 Luna handles Responses delegation with validated
local functions. The conversation prompt keeps Taiwan Mandarin and the
operator's conversational traits. A separate backend prompt governs tools.
Withhold email sending, Drive writes, face enrollment and arbitrary extra
MCP operations until the associated local controls are ready. The household
default stays group. A local operator may enable video in solo mode for up to
120 seconds. A fresh explicit still request is separate from video consent.

The original SDK sounds accompany wake and sleep. Use Bailin and the existing
on-device VoiceFX preset for speech. Voice choice is independent of the legacy
persona. A voice change reopens the session. The default Live inactivity limit
is five minutes, subject to a shorter configured timeout.

**Evidence.** The robot was physically reachable, using daemon and SDK 1.13.0.
The local camera reader produced no samples until its stalled playback clock
was bypassed. Companion now recovers that reader without changing the daemon.
A real visual test correctly selected the brighter half of the camera image,
checked on-device. The final managed trial connected in group mode, switched
to solo with sharing off, sent 55 frames and 570 H.264 RTP buffers in 11
seconds, and revoked video on return to group. Both session updates were
acknowledged. The SDK sent and played 16 kHz audio with VoiceFX enabled.
Live confirmed closure at 20 seconds with no command or validation errors.
Hardware trials blocked tool execution. A separate controlled delegation test
exercised a time-tool round trip. Real household actions, interruptions in a
busy room and subjective sound quality remain unverified.

The installed wheel SHA-256 was
`120e773bb4d735452062b3a9011d6f502c4b1cabfe1f7f9cbd7f459a9dbee9fb`.
All 116 Python modules and 32 static assets matched. Only the Live switch and
voice were added to the robot's instance configuration. The previous wheel
and private configuration backup remain on the robot. Companion is selected
for startup and was left stopped after testing.

Offline checks passed 2,318 tests with 31 skipped. The run excluded
`tests/test_hanova_integration.py` to keep Claude skills untouched. The Live
subset passed 41 tests. See the [study](docs/plans/2026-12-20-gpt-live-1.2.md)
and [evaluation plan](docs/plans/2026-12-20-gpt-live-evaluation.md) for the
baseline and remaining in-room experiments.

## D-052 — Live conversation and media compatibility (2026-12-20)

Deployed 1.41.1 and then 1.41.2 on the household Wireless device. The
1.41.2 wheel SHA-256 is
`3c8a4cc03bf39ea517a1a3d97688b2e2c939f582feccc4b5ec361e15b144fd03`.
The app's shared dependencies, Home Assistant setup and robot settings were
preserved. The 1.41.0 and 1.41.1 wheels are available for rollback.

Keep the conversational prompt brief. Join delayed input fragments, yield
on explicit caller corrections, and use the on-device clock for time zones.
Keep the initiating reply across TV transitions. Recheck an active TV for
natural endings and wait for fresh caller consent after an archive miss.
YouTube casting needs metadata, so the receiver handles stream selection.
A receiver already unavailable for a minute can report failure early.

The [test report](docs/live-tests.md) distinguishes measured conversation,
actual service calls, local decoding and simulated media controls. The final
managed run sent 40 camera frames in eight seconds, carried real 16 kHz
audio in both directions, acknowledged both mode changes and closed cleanly.
The app was left stopped with its startup selection intact.

## D-053 — Native Live speech and separate permissions (2026-12-20)

In 1.42.0, remove local transcript-based playback decisions and correction
keywords in all Live modes. Let GPT-Live decide when to yield, continue,
or wait. Group and record silence now depend on the model following the
[Live prompt](https://developers.openai.com/api/docs/guides/live-prompting).
Keep explicit operator controls, camera revocation, mode restrictions,
tool permission checks and visit-memory eligibility local. Hands-free
video sharing still requires a fresh grant from the controls.

Keep the 24 kHz VoiceFX chain before the SDK speaker resampler. On Wireless,
decoded silence after speech often measured one PCM16 unit. Treating every
nonzero value as speech held the speaking indicator open. In 1.42.1,
peaks of at most three units count as idle for filter draining. The
pipeline retains a 40 ms lead-in. A quiet 40 ms tone at amplitude 20 passes
with and without effects. The [trial log](docs/live-tests.md) records
the on-robot results and the limits of the controlled tests.

The 1.42.1 wheel SHA-256 is
`cc3a09485e5b2f6913d316434c85ea0b37daea51fe2af7d559dfc73f0955ac07`.
The previous stable 1.41.2 wheel and private configuration snapshot
remain on the robot. No changes to the shared SDK or daemon.

## D-054 — Reachy Cast target on the replacement Streamer (2026-12-20)

The new Google TV Streamer was identified by matching the Cast discovery
UUID to the Home Assistant Cast integration. The Chromecast HD was offline.
Point Reachy's `HANOVA_CAST_ENTITY` and the matching `HA_ENTITIES` TV entry
at the Streamer. The three script config API updates use a fixed target
when the explicit entity matches that Streamer and retain their old
default otherwise. The YouTube retry also reads the chosen receiver.
All three scripts and the robot settings passed read-back. The private
robot backup under `~/.local/state/reachy-companion/live-1410/cast-streamer-20261220`
contains the original and staged configuration. Compare them before any
rollback to preserve subsequent household edits. No app rebuild was needed.

The [hardware test](docs/live-tests.md) confirmed direct MP4 progression
and transport controls. YouTube still needs independent evidence of motion.

## D-055 — Direct address for every Live request (2026-12-21)

The operator’s shared-room rule supersedes D-053 on spontaneous speech and
interruptions in all Live modes. The robot admits a named reply or the result
of accepted work. GPT-Live-1.2 controls timing inside that reply. The local
guard requires a new name before a new delegation. Preserve work over
bystander speech and use an explicit named stop for cancellation. A camera
privacy revocation still works without a name. Session shutdown, sleep,
operator controls and permission revocations remain authoritative.

A request belongs to its accepted delegation. A long media job belongs to
the session, with one launch slot, separate completion and no automatic
retry. Transport controls may use a bounded second transcription of short
speech when primary captions miss the command. This adds processing cost,
latency and potential bystander audio. It cannot authorize general work.
The [operating guide](docs/live.md) explains the opt-out and the
[trial report](docs/live-tests.md) records failures and residual limits.

Installed Companion 1.43.0 from wheel SHA-256
`40281ad05f11f29353743cc19e34b9812bc19d3a53ae8723a150dc5ecd7b3eb0`.
The robot retained the 1.42.1 rollback wheel and a private instance backup.
The shared SDK remained 1.13.0 and the install added no dependency conflicts.

## D-056 — Continuous Live video during awake visits (2026-12-21)

The owner selected automatic camera sharing while awake with five minutes
of idle time before sleep. This supersedes the D-051 manual solo limit for
the household installation. Other installations retain manual solo sharing
unless configured. The robot starts video after Live connects, in every
mode. Keep D-055 name admission unchanged. Video frames do not count as
conversation activity. A camera stop lasts until explicit resume or the next
app visit. Mute suspends video and sleep ends the session. Reconnection
retains the explicit pause.

The robot's instance has `LIVE_CONTINUOUS_VIDEO=true`. The existing WebRTC
connection carries 640 × 360 H.264 at five frames per second. The active
rate including audio is US$0.07 per minute. See [controls and cost](docs/live.md).
The operator can roll back to manual sharing by removing that preference
and restarting Companion. The previous 1.43.0 wheel and private instance
backup are retained. The 1.44.0 wheel SHA-256 is
`09b1983ee302be3326a910cff2baa6593dd9ec73ea6a3c2ee1801ec322c36737`.
The shared SDK and daemon remain 1.13.0.

## D-057 — A wake greeting and faster conversational replies (2026-12-21)

The owner requested restoration of Reachy's voice, humor, greeting and prompt feedback with video. Companion 1.45.0 makes a single exception to D-055 for a short generic developer-requested greeting on first Live connection per visit. No face check, tool authority or follow-up window accompanies it. Each request still requires direct address. Keep D-056 video and idle controls.

Refresh first-answer timing on new fragments of a named question independently of action permissions. Allow natural short pauses. Keep medium speech eagerness after the [paired conversation audit](docs/live-tests.md). Preserve the 95% mixer, add 3 dB to quiet Live speech with soft limiting and keep VoiceFX bypass. Load bounded, matching global facts on demand. The [initial investigation](docs/plans/2026-12-21-reachy-character-rca.md) covers the preceding build.

Installed wheel SHA-256 `572621bea061a37e8836957787505efe35851134cab57bb9a5eef4addd504b3a`. The verified 1.44.0 wheel and private instance and legacy backups remain under `~/.local/state/reachy-companion/release-145-JfCjHdVZ/` on the robot. The instance and shared SDK were unchanged. The managed app was idle during installation and the synthetic trials released their sessions before handoff.

## D-058 — Natural Solo conversation and idle greetings (2026-12-21)

The owner wants a natural reply to a direct greeting, time to continue a question and protection from other people's conversations. Companion 1.46.0 amends D-055 for speech. The owner selected Solo for each new visit. The household instance uses `REALTIME_DEFAULT_MODE=one_on_one`, superseding the earlier household Group choice in D-029. The software default remains Group. Voice and UI switches affect the current visit only. In Group, a direct name alone can admit one idle acknowledgment. In Solo, GPT-Live follows the conversation and answers questions about shared video without a wake word. The camera preference, mute, five-minute timeout, once-per-visit greeting and Record behavior carry forward. No new voice identification or enrollment is involved.

Use the [Live prompting guidance](https://developers.openai.com/api/docs/guides/live-prompting) for timing, interruptions and delegation. Live chooses the wording. Local speech detection lets Solo playback start before captions and keeps a new greeting from talking over a continuing question. A speech edge never clears playing audio. Retain a fresh named request for tools, cancellation and playback controls. A separate turn following a lone name can get a spoken answer without inheriting action privileges. Ignore ineligible delegations while a claimed job is running. Camera revocation remains available without a name.

Smooth speech before the existing gain and peak limiter, using a gated loudness estimate with bounded correction. Keep the household mixer, microphone and stock effects unchanged. See the [on-device tests](docs/live-tests.md) and [rollback controls](docs/live.md).

Installed wheel SHA-256 `4115aa0d8572ec9d9c48930d85f515cf78c5d31bb5934450fa6422b7e53176f4`. The verified 1.45.0 wheel and private instance and legacy backups are in `~/.local/state/reachy-companion/release-146-dF3OZmHb/`. Package-only update on SDK and daemon 1.13.0. The existing MediaPipe dependency warning is unchanged.

## D-059 — One conversation guide across coding assistants (2026-12-21)

Use [AGENTS.md](AGENTS.md) and the [shared voice skill](.agents/skills/reachy-companion-voice/SKILL.md). Load Realtime details only for the fallback backend. For GPT-Live, check what the actual session sends, including delegated instructions and tools. An offline test compares startup settings before and after filling unused memory and profile sections in all three modes. Report serialized bytes separately from tokens. Use synthetic voice trials and observable device results to check behavior.

## D-060 — Keep commands name-protected and shorten silent sleep waits (2026-12-21)

The owner kept direct address for all tools, including sleep and read-only family video inquiries. In Solo, let Live explain how to say the name and request together. Maintain D-058 for chat and D-056 for camera controls. Keep the goodbye through microphone shutdown, allow four seconds for the first audio and ten seconds total for speech and drain. The SDK still owns the sleep movement.

Companion 1.46.1 installed on Wireless. Wheel SHA-256 `2c0a22a8cf111955105e8f064e6641ab6785446879469868c65fbcaec8df0cec`. The 1.46.0 rollback wheel and private backups remain in `~/.local/state/reachy-companion/release-1461-0o9x8RR1/`. Instance data, daemon and SDK 1.13.0 stayed unchanged. See the [command audit](docs/live-tests.md). The [status helper](.agents/skills/reachy-mini-status/SKILL.md) returns bounded event evidence without speech content.

## D-061 — GPT-Live decides when to use tools in Solo (2026-12-22)

The owner supersedes D-060's name requirement in Solo. Anyone can issue a command, including a standalone STOP. Treat names as optional in Solo even during playback or a job. Group retains a direct name on every request and stop. Record keeps its existing quiet controls. Stopping camera sharing remains available in every mode.

Live decides whether to delegate. A fresh Solo caption or local speech start can support one delegation. A late caption for that same speech does not grant a second one. Local speech detection alone never starts work or interrupts playback. Keep the existing exact stop shortcut, and let Live interpret other Solo cancellations. Keep operator controls, tool schemas, privacy checks, source consent, duplicate protection and the existing visit transcript filter. See [checks](docs/live-tests.md).

Installed Companion 1.47.0 on Wireless. Wheel SHA-256 `f6271c59d38a5d66784802baa1c27bbdd1ed9c20491e07c6fefc2f2fde595332`. The verified 1.46.1 wheel and private backups are in `~/.local/state/reachy-companion/release-147-5clm2g15/`. The instance, SDK and daemon stayed unchanged.

## D-062 — Accept the name anywhere in a Group request (2026-12-22)

The owner wants GPT-Live to handle ambiguity. In Group the local guard checks for a complete configured name in the current request. It can come first, in the middle or at the end. GPT-Live uses the whole utterance, tone and context to decide whether the speaker wants Reachy to respond or act. A third-person mention alone never dispatches a tool. Preserve the request on both sides of the name for still permission, recall and public-source consent. An exact stop can use the local shortcut. GPT-Live can delegate other clear cancellation requests. A name later in a sentence does not expand visit transcript collection or automatically duck music.

Solo still needs no name. Record keeps its quiet controls. See the [GPT-Live prompting guide](https://developers.openai.com/api/docs/guides/live-prompting) and [tests](docs/live-tests.md).

Installed Companion 1.47.1 on Wireless. Wheel SHA-256 `25a4c49e7cdddbccadebc8ae82d7d00a169f1000224e54cb890fa5c82d2942c7`. The verified 1.47.0 wheel and private backups are in `~/.local/state/reachy-companion/release-1471-3evd0kpl/`. The SDK and daemon remain on 1.13.0.

## D-063 — Away mode: the NAS through Tailscale, the TV cast to directly (2026-12-24)

The owner wants the family videos to play on a Chromecast wherever Reachy is, for example on a phone hotspot. The robot joins the tailnet and relays. It reads the clip from the NAS over Tailscale and serves it to a Chromecast on the same Wi-Fi through the existing range stream.

- **Route.** `hanova/local_cast.py` (PyChromecast, a new approved dependency) answers the three calls `ha_client` makes about a TV, in Home Assistant's reply shapes, for one reserved entity id. Confirmation, stop, pause, resume and the kept place are shared by both routes.
- **Switch.** `HANOVA_AWAY_NAS_HOST`. Unset, AWAY refuses as before. UNKNOWN never does house work.
- **Where am I.** A second site uses the same private range as home, so an address cannot settle it. `HANOVA_HOME_GATEWAYS` declares the home router's MAC. A different router means away, decided before the Home Assistant token is sent anywhere.
- **Which TV.** The named one, else the only one with a screen. Several and no name casts nothing and asks. A family video must not reach a stranger's TV by chance.
- **Tailscale on the robot.** 1.106.6 from the official Debian package, with no subnet routes, no DNS changes, no Tailscale SSH and shields up. Subnet routes were rejected because the two sites overlap. Funnel was rejected because it is public and bandwidth-limited.
- **Exclusive SMB opens, fixed.** `smbclient.open_file` opens exclusively by default. Against the real NAS 13 of 16 overlapping reads of one clip failed with a sharing violation. With `share_access="r"` 16 of 16 worked. All three opens now share.

Limits. Most phone clips are HEVC, which Google does not list for Chromecast 1st to 3rd gen. A clip needs about 2 to 24 Mbps, and a relayed tailnet path measured 7. On shared Wi-Fi the robot's own ports are reachable by others there.

Installed Companion 1.48.0 on Wireless. Wheel SHA-256 `a9222017f9da6e2c07e881f8f69a1022870a074f9de149e668bbc1c5ad72720d`. The 1.47.1 wheel and a private instance backup are in `~/.local/state/reachy-companion/release-1480/`. Release backups now leave out `hanova_media`. Five copies of that cache had filled 2.7 GB of the robot's disk.

NAS account. The robot no longer stores the NAS administrator login. It has its own account that reads only the two video folders, each published as a hidden read-only share, with `HANOVA_NAS_SHARE=/`. It cannot write, open other shares or use SSH.

Rollback. Reinstall the 1.47.1 wheel, or only unset `HANOVA_AWAY_NAS_HOST` and `HANOVA_HOME_GATEWAYS`. Remove Tailscale with `sudo apt remove tailscale` on the robot.

## D-064 — Reachy learns a Wi-Fi network from the camera (2026-12-30)

The owner wants to show Reachy a Wi-Fi network, as a QR code or as a printed name and password, and have Reachy keep it as its own. Reachy acts only when told to, takes a few photos, uses the best one and says what happened at each step.

- **Tool.** `wifi` with `scan`, `save`, `join` and `status`. Only GPT-Live offers it. The Realtime fallback keeps its 20 tools (D-047), because it cannot check that a yes came in a later turn than the read-back.
- **Photos.** `scan` holds the head still (`face_support.hold_still`), takes five frames and ranks them by the variance of a Laplacian (`wifi_scan.sharpness`).
- **QR code.** Decoded on the robot with `zxing-cpp`, a new dependency the owner approved today. The app had no image library. The password in a QR code reaches NetworkManager and nothing else: not the model, not a log, not the read-back.
- **Printed details.** With no Wi-Fi QR code the sharpest photo goes to the backend model at high detail. It reads the name and password and calls `save`. The owner chose a read-back that speaks the name and spells the password, because 0 and O or 1 and l are easy to misread.
- **A yes, in code.** `save` and `join` park the action in `hanova.confirm.GATE` and return the exact sentence to read back. `confirm=true` runs the parked action, not new arguments. The confirming call must come in a later delegation than the one that asked, so the model cannot approve its own read-back. A new Wi-Fi request withdraws an unanswered read-back, and a yes that names a different action does nothing. This is the first gated write Live exposes; email and Drive writes stay blocked.
- **Asking first.** On Live a scan needs a recent caption that mentions a network, a password or a QR code, or asks for a photo. It follows the rule for stills. For 90 seconds after a look, the next request may look again without those words (“is this better?”), still once per request and never against a no. An interrupted Wi-Fi call does not block the next one.
- **Saving does not switch.** The profile is added with `nmcli connection add` and left inactive. NetworkManager joins it when it is in range and the current network is not.
- **Start-up.** Every profile `save` writes is set `autoconnect yes`, and the result reports the value NetworkManager holds afterwards (`joins_automatically`). After a restart NetworkManager joins a saved network that is in range. With several in range it takes the higher `autoconnect-priority`, then the one used most recently, so a network that has never been joined waits behind home. With none in range the daemon raises its hotspot, as before. The daemon's `/wifi/connect` was not used: on any failure it deletes the profile and raises the hotspot, which takes the robot off the home network, and a misread password is the likely failure here.
- **The network in use is never rewritten.** A wrong password there would strand the robot at its next reconnect. An inactive saved network gets its password replaced, and the read-back says so. A label read without a password does not turn a saved, secured network into an open one.
- **Switching.** `join` activates a saved network after a yes. It asks for a fresh scan first and refuses a network that is not in range; a hidden network cannot be checked and is tried. Online means a verified TLS handshake with `api.openai.com`, so a sign-in page does not count. If the network does not connect or is not online, the robot returns to the previous one. If the saved networks cannot be read, nothing is switched. One switch runs at a time. A reboot was considered and dropped: with the home network still in range NetworkManager picks it again.
- **Status.** Every result names what happened: photos taken, what was found, saved or replaced, in range or not. A session open during a switch ends, and the next one says how the switch went.
- **Profiles.** Named after the SSID, as the daemon names them, so the dashboard lists and forgets them. Nothing here deletes a profile, starts the hotspot or touches the daemon. It uses the NOPASSWD `nmcli` of D-034.

Limits. Reachy has to be online to hear the request, so this cannot bring an offline robot onto its first network. Save the next place's network before leaving. A printed password is in the photo OpenAI receives, is spoken in the room and is in that conversation. The visit transcript drops its last minute and stays closed while the password is read back, and the sleep summary is told to leave passwords out. `nmcli` takes the password as an argument, as the daemon's own route does, so `sudo` writes it to the robot's own journal. Keeping it out needs a sudoers change, which is the operator's. A saved password is not tested until the robot joins.

Not verified on the robot. The suite covers the parser, the photo choice, the exact `nmcli` commands against a scripted NetworkManager, and the Live bridge. The real commands, the model's reading of a label, the spoken read-back and a real switch need an install and a room test. To check on the robot: `connection modify … remove 802-11-wireless-security`, a name that starts with `-`, and WPA3 on this radio. See `WIFI-1490-LEARN`.

Read on the robot, 2026-12-30, changing nothing (NetworkManager 1.52.1): the hotspot profile is `autoconnect no`, so it does not compete at start-up; the saved station profiles are `autoconnect yes`; no configuration file overrides auto-join; `nmcli -g` with three fields prints one value per line, which the parser reads; `sudo -n -l` allows `connection add` and `device wifi rescan`.

Review, 2026-12-30. An independent review before any install found defects, all fixed and tested the same day: a switch with no known way back, a bare-connection internet check, a yes that could run a different parked action, a scan blocked for the rest of a session after an interruption, a spelled password reaching the visit transcript, hidden networks that could never be joined, and several QR type variants.

Installed Companion 1.49.0 on Wireless, 2026-12-30, with the app stopped before and after. Wheel SHA-256 `a28c27d7bb307ce3bc9d9567369d0ddbf50b22af1daa7b9e57775ef4276e5a18`. The install added `zxing-cpp` 3.2.3 and changed nothing else; the SDK stays 1.13.0. On the robot the decoder read a generated Wi-Fi code and the app finds `nmcli`. The 1.48.0 wheel and a private instance backup are in `~/.local/state/reachy-companion/release-1490/`. `pip check` reports mediapipe against protobuf 7, a state from 2026-10-29 that this install did not touch. The owner asked for no room test yet, so no network was saved or switched.

Rollback. Remove `wifi` from the locked profile and from `_LIVE_ONLY` in `live/delegation.py`, or reinstall the 1.48.0 wheel. Forget a saved network from the dashboard.

## D-065 — Live speech gets a playout cushion and is no longer cut when the robot is busy (2026-12-31)

The owner reported that Reachy's voice sometimes breaks apart.

Measured on the robot, reading only. In seven days of log the line `Live speaker queue full; clearing stale buffered audio` appears seven times, six of them on 2026-12-31 inside three minutes of one conversation. Each one throws away the queued speech, flushes the SDK player and starts the speech again a moment later. The load average was 5 on four cores, with the daemon near one full core and the app spread over several threads. Four of the six came within three seconds of two SSH logins made for this diagnosis: a login starts the user's PipeWire stack, and a week-wide journal search used 5 to 9 s of CPU. The other three came with no login open, two of them right after the app started.

Cause. GPT-Live sends speech over WebRTC at the pace it is spoken, one 20 ms packet at a time, and the app passed each packet straight to the speaker. Three things followed.

- **No margin.** The speaker had nothing in hand. In a copy of the SDK's playback pipeline a 30 ms stall of the conversation loop opened a 200 ms hole in the sound.
- **One packet per pass.** The speaker loop took one queue item per pass of the event loop, while every packet that had arrived was queued in the same pass. When a pass took longer than 20 ms the queue grew, and at 50 items the code cleared everything.
- **Late speech dropped.** The transport kept 20 packets for a loop that was away and dropped the rest without a count.

Changes, all in the app's Live path.

- **Cushion.** `LivePlayback` holds the first 160 ms of a burst of speech and hands it over at once, so the speaker runs that far ahead of the clock. A new cushion is built only when the speaker has run dry: a short pause between sentences adds no delay. `LIVE_PLAYOUT_CUSHION_MS` sets it, from 0 (off) to 400.
- **Everything waiting leaves in one frame.** `LiveHandler.emit` returns all queued speech as one frame, so a slow pass cannot make the queue grow.
- **Clearing is for a dead consumer only.** The queue limit went from 1 s to 3 s.
- **Late speech is played late.** The transport keeps 75 packets (1.5 s) and counts what it drops beyond that.
- **Health line.** Each session logs `Live audio health …` at its close: how many packets were 60, 120 and 250 ms late, the worst arrival, how often and for how long the speaker ran out, the queue peak, clears and drops. Counts only.

Lab, 2026-12-31, on the Mac: `scripts/playout_lab.py` drives the real `LivePlayback` with the robot's voice preset into a copy of the SDK pipeline (GStreamer 1.28.6) and records what the speaker would play. Thirty seconds of tone for the stall profiles and twenty for the slow-loop ones, same seed before and after.

| Loop behaviour | Before | After |
| --- | --- | --- |
| Stalls of 30 to 60 ms, about one a second | 1 hole, 222 ms | no hole |
| Stalls of 40 to 150 ms | 1 hole, 264 ms | no hole |
| Stalls of 0.1 to 1.2 s | 13 holes, 6.5 s; 6.1 s of speech lost | 4 holes, 2.0 s; 1.1 s lost |
| Every pass takes 30 ms | 20 clears, 17.0 of 20 s lost | no hole |
| Every pass takes 100 ms | 21 clears, 18.0 of 20 s lost | no hole |

Cost. The first sound of a burst comes about 160 to 190 ms later (lab: 157 to 211 ms before, 354 to 396 ms after). Smaller cushions were measured against the two short-stall profiles: 0 gave 4 to 5 holes, 80 ms one hole of up to 118 ms, 120 ms up to two short holes, 160 ms none or one of 21 ms.

Lab on the robot, 2026-12-31, idle with no app running (GStreamer 1.26.2, fifteen seconds per profile): the 1.49.0 code gave 4 holes for each short-stall profile, and with every pass at 30 ms it cleared 11 times and lost 9.3 of 15 s. The 1.49.1 code gave no hole in any of the three. First sound moved from about 155 ms to about 340 ms.

Installed Companion 1.49.1 on Wireless, 2026-12-31, with the app stopped before and after. Wheel SHA-256 `a66d130212fbe0887c0c30f687d017b106637fa20db5e789ee1cad7a2477242c`. Only the app package changed. The 1.49.0 wheel and a private instance backup are in `~/.local/state/reachy-companion/release-1491/`. The installed SDK has the 200 ms gap reset and 50 ms sink buffer the lab copies.

Not verified in a conversation. The lab's stalls are invented. The robot's own stall lengths are not known yet: the health line is there to show them, and the cushion should be set from it. The load itself is untouched: the daemon is outside app deploys. Upstream daemon releases after 1.13.0 are listed in `docs/research-reachy-sdk.md`; the one stated CPU saving is four points of a core.

Care during a visit. An SSH login and a wide journal search were heard as cut speech here. Keep checks short while someone is talking to the robot.

Rollback. Set `LIVE_PLAYOUT_CUSHION_MS=0` for immediate playback, or reinstall the 1.49.0 wheel.

## D-066 — Daemon 1.16.0, Bluetooth files refreshed, audit fixes in 1.50.0 (2026-12-31)

**Operator authorization (2026-12-31):** "prepare the app and run the official updater, update everything and improve everything, then do another audit on performance and bugs", and for the file the updater cannot write, "go ahead and refresh the Bluetooth service file too, I auth you". Like D-033 this covers one daemon update through the robot's own updater and one privileged refresh. Any other daemon change still needs its own authorization.

**Daemon.** `POST /update/start` with no app running: 1.13.0 (git, `v1.13.0`) to 1.16.0 (PyPI). The install source is PyPI again, as on a stock robot. The updater upgraded the daemon's and the apps environment's SDK dependencies; motor controller 1.6.0, IMU library 1.1.0, `winnie_nfc` 1.1.0. On first boot the daemon refreshed the official Conversation App from the Hub (1.1.1 to the current revision). The daemon environment has no broken requirement; the apps environment keeps only the mediapipe/protobuf mismatch from 2026-10-29. Telemetry stayed off and the startup app stayed `reachy_companion`. Package lists from before and after are on the robot in `~/.local/state/reachy-companion/daemon-1160/`. Rollback is `POST /update/start-from-ref?git_ref=v1.13.0`; an app built for 1.16.0 must be replaced by the 1.49.1 wheel first.

**Bluetooth files.** The start-up check could not copy `/bluetooth/bluetooth_service.py` and `SOFTWARE_RESET.sh`: the robot's passwordless sudo rules do not allow it. `check_and_update_bluetooth_service` from the installed 1.16.0 was run once as root, with the account password from the repo-root `.env` fed to `sudo -S` over stdin. All five installed files match the package and the service is advertising. A later daemon release that changes these files needs the same step.

**Daemon CPU with the app stopped:** 34% of one core before, 32% after, twenty seconds each.

**The app after the restart.** Nineteen seconds after the daemon came up it logged "Waking up from antenna touch" and started the startup app. A conversation of 190 s followed and ended with a spoken go-to-sleep. Whether a person touched the antenna or the restart was read as a touch is not known. Its health line on 1.49.1: 3,588 packets, 9 later than 60 ms, none later than 120 ms, worst gap 91 ms, no clear, no drop. The post-update check over SSH overlapped with it for some seconds and the daemon logged one "Can't record audio fast enough".

**What 1.16.0 changes for the app** is in `docs/research-reachy-sdk.md`. Acted on:

- A move is refused while another client's move runs. `app_lifecycle.run_move` waits and retries for up to 8 s; for the sleep pose it also sends `StopMoveCmd`. The SDK floor is `reachy-mini>=1.16.0`.
- A stopped app leaves the robot awake with motors on. `device_check.sh` requests the sleep pose after its stop. The app's own sleep is unchanged.
- Not acted on: the settings page and `/rpc` now refuse a browser that comes in by a tailnet address or a host name other than `.local`. The LAN address, `.local` and the SSH tunnel work. Admitting the tailnet range is the operator's security decision. (Allowed the same day, see D-067.)

**Audit.** Two read-only reviews of the app, one for performance and one for defects, plus a source review of the SDK change. Fixed in 1.50.0:

| Finding | Change |
| --- | --- |
| The voice effect's alignment search ran a matrix product for every speech packet on the event loop | `np.correlate`: same offsets in 4,000 trials. On the robot 2.36 ms to 1.21 ms per 20 ms packet |
| Every Home Assistant and daemon media call built a TLS context on the event loop | One shared context (`http_tls.tls_context`). On the robot 28.5 ms to 0.18 ms per client |
| A camera still was grabbed and JPEG-encoded on the event loop | `tools.camera.take_still`: a worker thread, one still at a time |
| An action that had reported back could be refused for the rest of the visit as "may have happened" | Only a call the backend never heard back from is in doubt. The doubt holds for the request that hears it and ends with the caller's next request |
| The operator's `conversation.say` was silent on Live: the deferred interrupt closed the reply window it opened | The interrupt runs in order when called on the event loop |
| One exception in the motion loop ended all motion for the visit | The failed move is dropped and the loop goes on |
| A session that dropped mid-sentence left the antennas in the listening pose | The pose is released when a session ends |
| A spoken Wi-Fi password that failed a check stayed in the visit transcript | The transcript closes before any check |
| `.env` and the start-up settings were written in place | Whole-file writes that keep the permissions (`safe_write`) |
| An unparsable memory, people or face store read as empty and was overwritten by the next save | The first unreadable copy is kept as `<name>.bad` |
| The Live connect had no overall limit | 30 s |
| The health line's `starved` count included the quiet between replies | Counted only when the speaker ran out while packets were due |

Not changed, with the reason:

- A local stop is not sent to the server, so the rest of a stopped answer can still arrive and play at the next voice edge. A latch that drops audio until the server goes quiet could also drop the start of the next reply; it needs a test on the robot. (Fixed in 1.50.2, see D-067.)
- A spoken report (Wi-Fi result, media finished) can be lost in Group mode when someone speaks before its first word.
- Nothing but ICE ends a session whose media path is dead.
- Each Live session leaves six descriptors and about 0.5 MB behind (measured on macOS). Each wake is a new process.
- Face tracking in the daemon stays on while Reachy speaks unless a face is locked. That is the 2026 design: pausing earlier blocks finding a face. Its CPU share was not measured.
- The microphone queue is unbounded: bounding it would drop words after a stall.
- Memory tools read and write their small files on the event loop.

**Checks:** 2711 passed, 31 skipped against SDK 1.16.0; ruff and mypy clean; the playback lab shows no hole in three profiles.

**Installed Companion 1.50.0 on Wireless, 2026-12-31,** with the app stopped before and after. Wheel SHA-256 `1be0952e020a9ffb65daa0dd28ac52a6f09570159336012aae02caeea91b9a37`. Only the app package changed. The 1.49.1 wheel and a private instance backup are in `~/.local/state/reachy-companion/release-1500/`.

**1.50.1, same day.** A second review read the 1.50.0 change set and found no blocking defect and four small ones, fixed here. The doubt about an interrupted action was used up by the first refusal, so the backend could retry it by itself in the same request; it now lasts for that request. A `.bad` copy survived a forget or a clear; both erase it now. A store with bytes that are not UTF-8 was not set aside; it is. The SDK's sleep sound could play twice when another move was in the way; the stop request now goes out before the first try. Whole-file writes use a file name of their own, and a connect that runs out of time says so. 2715 passed, 31 skipped. Installed with the app stopped: wheel SHA-256 `31949004247d36981c5cf19b5e9ca0705d920ae057ade42696d639234d9f8f9d`, the 1.50.0 wheel and the instance backup in `~/.local/state/reachy-companion/release-1501/`. The review also confirmed that the new tests fail without their fixes. Left as it is: two writers of `.env` at once can still lose one of the two changes.

**Not verified.** No conversation has run on 1.50.0 or 1.50.1. The busy-move retry, the new barge-in flush of 1.16.0 and the tracking hand-back have not been seen on the robot.

## D-067 — A stop holds until the model goes quiet; the settings page admits tailnet browsers (1.50.2, 2026-12-31)

**The owner's words, 2026-12-31.** About the 13:05 conversation of D-066: "yes I touched it, sounded fine, fix the local stop issue too". About the settings page: "tailscale Ip is allowed". So the antenna touch that started that conversation was the owner's, and the first conversation on 1.49.1 with daemon 1.16.0 sounded fine to them.

**The stop defect.** A spoken stop cleared the speaker and closed the reply windows, and nothing else. Live kept streaming the same answer. Its packets carry no answer identity, so the next voice edge in Solo, or the next named request in Group, opened a window and the tail of the stopped answer came out of the speaker.

**What Live offers,** read from OpenAI's Live guides on 2026-12-31 (WebRTC, Live conversations, server controls): no client event cancels or clears speech in progress, and no server event marks the start or the end of a spoken answer. The guides tell the client to drop the output itself, and say that `session.instructions.append` "can interrupt speech in progress". The Realtime API's cancel and truncate events are not listed for Live and were not tried.

**Decision.**
- `_apply_stop` starts a hold. While it lasts, every packet from the model is dropped before the reply gate. The hold ends when the model has been quiet for 0.6 s, counted both ways: silent packets adding up, or no packet arriving. It also ends after 20 s whatever happens, with a warning in the log, so a stream that never pauses cannot leave Reachy mute.
- If Reachy was speaking, or the model's last sound was under a second ago, the app also appends one instruction telling the model that it was told to stop, to leave that answer there and not to repeat it. A stop with nothing being said, such as stopping music, sends nothing.
- The sleep goodbye clears the hold, since it follows a tool call.

**Limits.** A pause longer than 0.6 s inside the stopped answer ends the hold; what follows then plays only if a reply window is open. The first 0.6 s of quiet after a stop is spent by the hold, so an answer that starts sooner than that after a stop would lose its beginning. In the 13:05 log the first sound came 1 s or more after the request. Whether the appended instruction cuts the model's speech short has not been observed on a live session. The operator's interrupt and the microphone mute do not start a hold.

**The settings page.** SDK 1.16 refuses a state-changing request or a `/rpc` socket from a page whose origin is not the robot's LAN address, a `.local` name or loopback. The rule is one function, `is_trusted_origin`, shared by the guard and the `/rpc` server. `reachy_companion/tailnet.py` wraps it at app start so that an `http` or `https` origin on an address in the carrier-grade NAT range, which Tailscale assigns from, also passes. Only the app process changes: the daemon's page and API keep the SDK's rule. Host names stay refused, a MagicDNS name included, because the SDK's Host check comes first. If a later SDK moves the function, nothing is widened and a warning is logged. `SETTINGS_ALLOW_TAILNET=false` turns it off. The page has no login, so every device on the tailnet can change settings; starting the camera from the page still needs loopback or the camera code.

**Evidence, offline.** `tests/test_live_handler.py`: the tail of a stopped answer never reaches the player across a reopened window and a short breath, the next answer plays whole, a stop in silence sends no instruction, a stream that stops also ends the hold, and the 20 s limit. Two of these fail with the hold disabled. `tests/test_tailnet.py` runs the SDK's real guard and `/rpc` server: a tailnet origin is refused before and accepted after, a public origin and a host name stay refused. Full suite 2730 passed, 31 skipped; ruff and mypy clean.

**The owner on the limits, 2026-12-31:** "yes, install it. When a person say Reachy stop yes it should stop talking. The limit is accepted".

**Installed Companion 1.50.2 on Wireless, 2026-12-31,** with the app stopped before and after. Wheel SHA-256 `7e9dacf8b243be6da18b278bd420f6abcb69e4586185ae0a096a80460b0d915c`. Only the app package changed. The 1.50.1 wheel and a fresh private instance backup, 13 files and no difference from the live instance, are in `~/.local/state/reachy-companion/release-1502/`. On the robot's SDK 1.16.0 the installed package wraps the origin rule: a tailnet origin is refused before and accepted after. The status helper reports matching sources and wheel. The owner asked during the install for the app to stay stopped and the robot not to be woken, it being midnight; nothing was started, moved or played. Motors disabled.

**Not verified.** No conversation has run on 1.50.2: no spoken stop, and no browser over the tailnet.

## D-068 — A refused still no longer hangs the visit; GPT-Live decides when to speak (1.51.0, 2027-01-01)

**The owner's words, 2027-01-01.** "it seems this version the reachy sometimes will stop responding or very slow go check". Then, during the check: "The general rule is that gpt-live will decide when to speak and when to listen, if you have given too many constraint and gate you must remove it and give it the flexibility as well. Now fix the first issue then do this".

**What the robot's log shows, 1.50.2, one visit of about four minutes (robot clock 22:47 to 22:51).** Three answers were heard. Then a `look_around` took its picture in 1.9 s and 4 ms later logged `Live tool result could not be delivered`. Nothing was heard for 28 s. Speech then started 34 ms after the next local voice edge, which means Live was already speaking and the reply window had been closed on it. After 22:48:23 five more utterances were captioned and none was answered. No stop, no reconnect, no speaker clear, no error line. CPU was not the cause: temperature 55 °C, no throttling.

**Cause of the hang.** A still goes to Live as one `response.item.create` event on the WebRTC data channel, and a channel takes events only up to the size named in the SDP answer, 64 KiB when it names none (RFC 8841). A 1280×720 frame from the SDK's encoder is larger than that. The send raised, the handler caught every exception without recording its kind, ended the request locally and told the backend nothing, so the delegated request stayed open on the server. In the ten days of journal before this, no still had ever been returned on Live: the earlier camera calls ended in tool errors. The picture path over the data channel had not been exercised on the robot before.

**Not established.** The exact limit of OpenAI's answer and the text of the refused send were not captured; the old code discarded both. The new log lines record them on the next visit. A local two-peer reproduction with GStreamer 1.28 did not negotiate and was dropped. That the server keeps a session quiet while a delegation is unanswered is an inference from the log, not something the guides state.

**Decision, the still.** (The first item was wrong on the robot and is replaced by D-069.)
- `LivePeer.answer` reads the limit: from the SCTP transport if it exposes one, else from `a=max-message-size` in the answer, else 65536. It is logged as `Live data channel limit bytes=… source=…`.
- `live/stills.py` re-encodes a still that does not fit, with the GStreamer the transport already loads: quality 70 then 50 at full size, then 960, 640 and 480 pixels wide. No new dependency. A still that fits is not touched. One that fits at no step is reported to the backend as too large.
- A tool output longer than the channel is replaced by a short error.
- When a send still fails, the log gives the size, the limit and the kind of error, and the bridge answers every unanswered call of the request with a short error and asks for the continuation. Only if that fails too does it end the request.

**Decision, who chooses when Reachy speaks.** Until now the speaker played Live's audio only inside timed windows opened by a caption, a name or a local voice edge, and closed during playback, tool work and a muted microphone. The mode policy already tells Live whom to answer in Solo, Group and Record, so the windows were a second opinion on top of the model's, and on this visit they cut speech Live had chosen to say. By default the speaker now plays what Live says. Code withholds speech in three cases, each something the model cannot know or undo: after a sleep request only the goodbye is heard; after a spoken stop the hold of D-067 applies; and Record mode keeps its windows, because silence is what that mode is. A caller who is still speaking no longer makes an answer wait or be skipped. Tool permission is unchanged: speech never grants it. `LIVE_MODEL_DECIDES_SPEECH=false` restores the windows without a reinstall; that code stays until the new default has been heard in the room, then it can go.

**What this gives up.** In Group the name requirement for speech now rests on the policy text alone, so Live may answer without being named when it judges it was addressed. During a video or music Live may talk over it, or answer the film. A muted microphone no longer closes the speaker. These are the model's calls now; the switch is the way back.

**Evidence, offline.** `tests/test_live_delegation.py`: an oversized still is reduced before sending, one that cannot be reduced is reported and not sent, a refused send is logged with its reason and answered so the request continues, a dead channel ends the request, a long tool output is replaced. `tests/test_live_stills.py` runs real GStreamer on a 1280×720 frame: fits 64 KiB, keeps 16:9, quality before size, refuses what cannot fit, and reads the limit from three answers. `tests/test_live_model_decides.py`: unprompted speech is heard, no caption or name is needed, playback, work and mute do not silence, nothing waits for the caller's pause, speech keeps the visit awake and grants no tool permission, Record stays quiet, sleep and stop still hold, and the switch restores the windows. The 28 tests that describe the windows now set the switch. Full suite 2757 passed, 31 skipped; ruff and mypy clean.

**Installed Companion 1.51.0 on Wireless, 2027-01-01,** on the owner's word ("when verificatino done, go deploy to reachy immediately ad commit push"), with the app stopped before and after. Wheel SHA-256 `ab405dab3f5a6d93c937c2503a82bf05b62de400e5b5a808c91cf85652b19d45`. Only the app package changed. The 1.50.2 wheel and a fresh private instance backup, 13 files and no difference from the live instance, are in `~/.local/state/reachy-companion/release-1510/`. On the robot's GStreamer 1.26.2 the installed package reduced a worst-case 1280×720 still from 617 KB to 44 KB, inside the 48 KB a 64 KiB channel leaves, in 268 ms off the event loop. The status helper reports matching sources and wheel. Motors disabled.

**Not verified.** No conversation has run on 1.51.0: no look, no still, and the new speaking rule has not been heard in the room.

## D-069 — 1.51.0 could not open a conversation on the robot: reading the SCTP transport destroyed it (1.51.1, 2027-01-01)

**The owner's words, 2027-01-01.** "Right now reachy is on a new environment and probably through tailscale with Wifi tether to my phone, please try to reach, it does not respond". Then: "DO RCA then make the fix correct , I auth you to wake robot to do REAL check and connection".

**What happened.** The robot was reachable and the daemon healthy. The app had started at boot on 1.51.0, the first start of that version. Every Live attempt got its SDP answer and then logged `Live startup timed out` twelve seconds later; after five minutes without a session the app slept and stopped. The network was not the cause: the robot had internet, UDP and a verified TLS answer from OpenAI on the phone tether.

**Cause.** 1.51.0 added one read in `LivePeer.answer`: `peer.get_property("sctp-transport").get_property("max-message-size")`, to learn the event limit (D-068). On the robot that read destroys the transport object. webrtcbin hands the object to Python holding a single reference; when the Python variable goes out of scope the object is freed while webrtcbin still uses it. webrtcbin then never learns that the SCTP association came up, so the data channel stays closed, no `session.started` arrives and the session times out.

**Evidence, all on the robot with the app stopped, 2027-01-01.** Each row is one silent session or one offline check; no microphone, camera, speaker or motor.

| Check | Result |
| --- | --- |
| 1.51.0 as installed | ICE connected in 0.4 s, DTLS connected, channel never opened, no `session.started` in 30 s |
| Same code, answer applied as 1.50.2 did (no read) | channel open and `session.started` 0.6 s after the answer |
| The read, then Python lets the object go (offline, offer only) | reference count 1 at the read; the object's finalizer ran while webrtcbin was alive |
| The read, but the object is kept | `session.started` in 3.0 s |
| The read twice in one process | segmentation fault |
| Same offline check on the development Mac (GStreamer 1.28.10, PyGObject 3.50.2) | reference count 2, object not destroyed |

The robot runs GStreamer 1.26.2 with PyGObject 3.46.0. Which of the two differs from the Mac's pair was not isolated; the fix does not depend on it.

**Second finding: the real event limit.** OpenAI's answer names `a=max-message-size:1073741823`. The robot's GStreamer still refuses, locally, any event above 65536 bytes: 60 KB events were sent and answered, 70 KB to 1.5 MB were refused before leaving the robot. So the `look_around` hang of D-068 was the robot's own media stack refusing the still, not OpenAI. Trusting the answer's figure would have sent stills unreduced and had every one refused.

**Why it was released.** The tests for the limit set the peer to `None`, so the read never ran, and on the Mac it is harmless anyway. No real session was opened with the new wheel before or after the install: D-068 lists "no conversation has run on 1.51.0" under not verified, and that check would have shown the fault in two seconds.

**Decisions.**
- `LivePeer._message_limit` reads the answer's text and nothing else. It returns the answer's figure when that is 65536 or less, and 65536 otherwise (`source=local`, or `default` when the answer names none).
- No code reads an object out of webrtcbin during setup. `tests/test_live_stills.py` fails if the answer step touches the peer.
- `python -m reachy_companion.live.probe` ships in the package. It opens one silent session with the conversation's own `LivePeer`, waits for `session.started`, sends one event of the largest allowed size and exits 0 only if both worked. The release procedure runs it on the robot after any install that touches the Live transport. It costs a few seconds of a session and prints no address, key or session text.

**Evidence for the fix.** Offline: full suite 2759 passed, 31 skipped; ruff and mypy clean; the guard test fails against the 1.51.0 read. On the robot, before any install, the probe run against the fixed `transport.py`: `event limit 65536`, `session started` at 2.2 s, an event of 64512 bytes sent.

**Wi-Fi, same session.** At the owner's request a new home network was saved through `wifi_profiles.save` and joined through `wifi_profiles.switch`, which reported `switched` in 8 s with the internet check passed. It is set to join automatically and was the most recently used profile afterwards. The first name given differed in letter case from the real network and was removed. The name and password are not recorded here. This is the first join made with the 1.49.0 code path on the robot; it was run from a shell, not by voice, so `WIFI-1490-LEARN` stays unverified.

**Installed Companion 1.51.1 on Wireless, 2027-01-01,** on the owner's word ("I auth you to DO ALL direct fix"), with the app stopped. Wheel SHA-256 `f2bed49a1ee3172142c10cdf586176a2fc62c6a9507edbbaaa0a3a1d2a40b5c1`. Only the app package changed; `pip check` shows only the known mediapipe and protobuf mismatch. The 1.50.2 and 1.51.0 wheels and a fresh private instance backup, 13 files and no difference from the live instance, are in `~/.local/state/reachy-companion/release-1511/`. 1.50.2 is the version to roll back to; 1.51.0 cannot hold a conversation. The status helper, pointed at the robot's tailnet address, reports installed and checkout 1.51.1 with matching sources and wheel.

**Real check, 2027-01-01, on the owner's word ("I auth you to wake robot to do REAL check and connection").**
- Probe on the installed package, three runs with the app stopped: `session started` at 2.9 s, 3.5 s and 1.7 s, each with a 64512-byte event sent.
- The app was started through the daemon at 07:30:06 robot time. It woke the robot, logged `Live data channel limit bytes=65536 source=local` at 07:30:19 and `Live session started` at 07:30:20. The wake greeting reached playback at 07:30:25 and the SDK speaker received it.
- Nobody was asked to speak to the robot. In the 310 s session its own voice detector fired 55 times and Live took no user turn; earlier sessions took a turn for 40 to 70 percent of such triggers. Nothing was withheld and no warning or error was logged. Microphone packets went out at 62.2 a second, the same rate as the four working sessions before it. After five minutes without a turn the app slept and stopped, as designed.
- To separate the room from the link, a synthesized spoken question was fed into one silent session on the installed package through `LivePeer.audio` (no microphone, no speaker): Live returned its transcript, answered it correctly in text and sent 1.3 s of voiced audio. So Live hears and answers through this transport. Whether the 55 triggers were speech meant for the robot is not known.

**Not verified.** A person's spoken exchange on 1.51.1 through the robot's microphone and speaker, a look with a still, and everything D-068 lists. The settings page over Tailscale, `SETTINGS-1502-TAILNET`, for the reason below.

**Why port 7860 fails over Tailscale, 2027-01-01** (the owner: "You should look why port failed, I need everything fixed"). The tailnet's access policy does not let the development Mac reach the robot on that port. The Mac's own Tailscale log says so for each try: `flow TCP … > …:7860 rejected due to acl`. Ports 22 and 8000 answer; 7860, 443 and unused ports all time out the same way, app running or not. The app and the robot are not involved: on the robot the page listens on every address. The 1.50.2 change that admits tailnet origins therefore cannot be reached from the Mac until the policy allows `tcp:7860` to the robot's tag. Whether the owner's phone, tablet or PC are allowed was not tested. The policy was not changed: the API token the owner's tooling uses for it is rejected as expired (HTTP 401), and a policy edit is the owner's to make. Until then `scripts/live_settings.py` reaches the page from the Mac through an SSH tunnel on the allowed port 22.

**The robot's address in the tooling.** The ignored root `.env` held the home LAN address, which is wrong on another network. It now holds the robot's Tailscale address, which works at home and away, and the file is private to the user. A Tailscale name cannot be used there: the daemon answers `400 Untrusted Host header` to any host name that is not `.local`. The status helper runs again with no override.


## D-070 — The skills Live withheld or refused work again: speaker music for a YouTube request, faces, stills, email and Drive writes (1.52.0, 2027-01-01)

**The owner's words, 2027-01-01.** "Reachy now cannot play Youtube video/music on it own speaker you goota fix it". "Also you need to check all the old reachy skills like remembering faces and playing music ,fix all of them". "Youtube videos (the audio part) should play on its speaker when told so - gotta check what went wrong and ensure it fixed".

**What the robot's log showed.** One visit on 1.51.1, 2027-01-01 from 08:05 robot time, on the new network (home probe: away). Tool names, outcomes and timings only; no request text is in the log.

| Seen | Count | What it was |
| --- | --- | --- |
| `youtube` called, `play_video cast failed` 15 s and 12 s later | 2 | the TV tool was chosen for a YouTube request; away from home the cast cannot work |
| `music` answered `in_progress` in 3 ms, 4 s after the second `youtube` call | 1 | the one media-job slot was held by the failing cast, so `play_music` never ran |
| `play_music` reached in 72 h of log | 0 | the speaker path was never tried |
| `face` error in 1 ms | 1 | see Faces below |
| `camera` error in 1 to 27 ms (three more on 2026-12-29), `look_around` error in 1 ms | 5 | see Stills below |

Then, with no visit open, the app's own `play_music` tool was run once on the robot in a separate process against the daemon (temporary cache, six seconds of sound, then stop):

| Run | Result |
| --- | --- |
| With the instance settings as they were | `yt-dlp search exited 1`; the tool answered "no playable result" after 6.5 s |
| The same search by hand, with and without `HANOVA_YTDLP_EXTRACTOR_ARGS=youtube:player_client=android` | with: exit 1, "Requested format is not available" for every candidate; without: exit 0, results in 8 s |
| The tool with that one setting blanked | found, fetched 7.9 MB, the daemon (1.16.0) accepted the file: `playing` after 14.6 s; `stopped` on request |

So the speaker path was broken twice over: the request did not reach `play_music`, and `play_music` could not have found a song. yt-dlp on the robot is 2026.08.19 and warns that it is old and that no JavaScript runtime is present; the plain command works today all the same.

**Causes.**
- *No song could be found.* The instance sets `HANOVA_YTDLP_EXTRACTOR_ARGS=youtube:player_client=android`, the cure for a YouTube refusal on 2026-08-22. That client now offers no format yt-dlp can take, so every full search fails. The TV path was moved to a metadata-only search on 2026-12-20, which is why `youtube` still found videos; the note of that day says "Music retains its existing download checks", and music was not run on the robot afterwards.
- *YouTube on the speaker.* Nothing told the backend that a YouTube request for the robot's own speaker is `music`: both descriptions sent the word YouTube to the TV tool. A `music` call in the same delegation as a pending cast is refused by `MediaWork.run` by design.
- *Faces.* D-051 withheld enrolment. The bridge also hid the whole `face` tool while the camera streams, and since D-056 the household robot streams for the whole visit. So in normal use neither `identify` nor `remember` could run.
- *Stills.* `_take_still_permission` used the caption only when the handler's request was `None`. The handler never gives `None`: it gives `""` whenever Live acts before the caption arrives, which is the usual case in Solo. The rail then searched an empty string and refused. The offline tests passed because their bridge had no request callback.
- *Email and Drive writes.* Withheld by D-051 "until the associated local controls are ready".

**Decisions.**
- `hanova.ytdlp` runs a search or a download with the configured extractor args and, if that exits non-zero, once more without them; the form that worked is kept for the process. A search that ran and found nothing is not retried. The working value follows YouTube, so the code no longer depends on the setting being current.
- On the robot the setting is commented out in the instance `.env` (a copy is beside it as `.env.bak-<time>-ytdlp-extractor-args`; no other line changed). This needs no new wheel: on the installed 1.51.1 the app's own search then found a song in 7.5 s.
- `music` is the tool for a song and for the sound of a YouTube video on the robot's speaker; the Live descriptions and the backend prompt say so, and the `youtube` description names the speaker case. The Realtime `music` description is unchanged: its 2026-10-30 rule keeps the word YouTube out of it. When the caller's words name the speaker (喇叭, 你自己播, 只要聲音, 不要用電視, "your speaker", "audio only") a `youtube` call is refused before anything is searched or cast, with the instruction to call `music play` with the same query. A cast that fails now ends with the offer to play the sound on the speaker. The one-job slot is unchanged.
- `face` is offered while the camera streams, with both actions. Recognition and enrolment still run on the robot and no recognition buffer goes to Live; what changes is that a name can now be spoken in a visit whose video OpenAI already receives. `remember` runs only if the caller used a remembering word (記住, 記得, 認得, 認識, 臉, remember, face …) in this request or in the 90 s before it, so the name can come in the next sentence; a save closes the window.
- A still needs no words while the camera is streaming: the view already leaves the robot. With sharing off the words are still required, and an empty request now falls back to the caption.
- `email_send` and Drive `upload` and `trash` are offered. Each already parks its action and acts only on `confirm` (`hanova.confirm`, D-018). The bridge adds the rule Wi-Fi has had since D-064: the confirming call must come in a later delegation than the read-back, so the backend cannot answer its own question. A confirm with no read-back behind it does nothing.
- Still withheld: extra MCP tools that are not in the core list.

**What this gives up.** The D-051 plan said to stop sharing before enrolment. On a robot that streams all visit that made face memory unreachable; the owner asked for it back. Anyone in earshot in Solo can ask for an email; the read-back and the later yes are the control, as they were before Live.

**Not changed, seen in the same log.** One `play_emotion` was blocked because Live delegated twice on one utterance and the guard admits one delegation per utterance. That is the turn guard working as designed.

**Evidence.** Offline: full suite 2768 passed, 30 skipped; ruff and mypy clean. New cases: `tests/test_hanova_ytdlp.py` (the stale setting falls back, both forms failing keeps the setting, an empty result is not retried), `tests/test_live_skill_matrix.py` (a YouTube request that names the speaker reaches `music` and casts nothing; `identify` and `remember` while streaming; enrolment refused without the caller's words; a still when Live acted before the caption; the real email and Drive tools wait for a later yes), `tests/test_live_delegation.py` (a confirm in the delegation that asked is refused, in the next it runs, a second one has nothing behind it). On the robot: the table above; the search and the six seconds of sound are the only things run there, and the temporary files were removed.

**Installed Companion 1.52.0 on Wireless, 2027-01-01,** on the owner's word ("go ahead and ensure you commit and push"), with no app running before or after; the robot stayed asleep. The first attempt to copy the wheel had been refused by the session's permission check and waited for that word. Wheel SHA-256 `c00ccef60dc1ffc4d855c2eb616fd5ea9745d1da7c2870fc41cf457ac6e25850`, the same on the robot. The dependency plan named the app package alone; `pip check` shows only the known mediapipe and protobuf mismatch. Six changed source files have the same hashes installed as in the tree. `~/.local/state/reachy-companion/release-1520/` holds the 1.51.1 wheel for rollback and a private instance backup of 13 files; after the install the only file that differs from it is `.env`, by the one commented line. The development Mac that had made the earlier releases had a clean tree at the same commit, and nobody else was logged in to the robot.

**Checks on the installed package, same hour, app stopped, no microphone, camera, speaker or motor.**
- The configured registry offers 20 tools to Live with the camera streaming and 20 with it paused: `face` with `identify` and `remember`, `drive` with `list`, `trash` and `upload`, `email_send`, and the rest as before.
- One silent Live session opened with exactly that tool configuration: `session.started` at 4.9 s and no error event in the five seconds after it. OpenAI accepts the new list.
- With the stale client setting forced on for one process, the search failed with it, worked without it and logged `yt-dlp failed with the configured extractor args and worked without them`. The fetch that followed in that run failed once with a 403 from YouTube.
- The app's own search and fetch for six different songs with the instance settings: six of six, 6 to 7.5 s to find and 4 to 5.5 s to fetch.

**Not verified.** Everything by voice: which tool the backend picks for a spoken request, the read-backs, face enrolment in the room, how the microphone behaves while music plays. No email was sent and no Drive file was touched. The one 403 above: yt-dlp on the robot is 2026.08.19 and has no JavaScript runtime, which it warns will cost formats; 2026.12.12 is current. A newer yt-dlp and a runtime are a dependency change in the shared apps environment and wait for the owner's word. `draw_picture` is not in the Live list on the robot as configured away from home; it was not in this work.

**During the diagnosis** the robot's log was read over SSH several times while a visit was open. D-065 found that a login and a wide journal search can be heard as cut speech; if that visit sounded broken between 08:10 and 08:21 robot time, this is the likely cause. No SSH was opened again until the app had stopped.

## D-071 — The restored skills in short text, and a scripted caller to prove them (1.52.1, 2027-01-01)

**The owner's words.** "ensure all old reachy skill really works" and "must follow gpt-live prompt guide to make it short and compact".

**What the guide asks.** OpenAI's [GPT-Live prompting guide](https://developers.openai.com/api/docs/guides/live-prompting), read on 2027-01-01: keep the conversation prompt short and put the workflows in the backend; list the backend's capabilities in the Delegation policy, because the voice model hands off only what the list names; the application, not the prompt, checks permissions and confirmations.

**What 1.52.0 sent.** It added 1.7 KB to the session for five restored skills, and said the confirmation rule three times for email and Drive: in the backend instructions, the tool description and the parameter. The voice prompt's capability list did not name email or Drive at all.

**Decisions.**
- Each rule is said once. The backend instructions carry the procedures in one line each; a tool description says what the tool is for and what it returns; `needs_confirmation` is described where it is returned. The rail in `LiveDelegation` enforces it whatever the text says (D-070).
- The voice prompt names the restored skills in its list (認人記臉、寄信、雲端硬碟), reads a confirmation aloud for all three kinds, and hands off 「你認得我嗎」 before answering. In the first trial that question was answered from the conversation with no tool call.
- A test holds a budget a little above today's sizes, so added wording has to replace wording.
- `scripts/live_voice_trial.py` and its builder are kept. Earlier trials were described in [the test log](docs/live-tests.md) and their scripts were not kept.

| Sent to the session | 1.51.1 | 1.52.0 | 1.52.1 |
| --- | --- | --- | --- |
| Backend instructions, bytes | 2,038 | 2,407 | 2,203 |
| Live tool descriptions, bytes | 4,986 | 6,130 | 5,533 |
| Parameter descriptions, bytes | 1,408 | 1,634 | 1,570 |
| Voice prompt, Solo, offline measure, bytes | | 2,942 | 3,040 |
| Whole Solo startup in the offline measure, bytes | | 19,546 | 18,779 |

**Evidence.** Offline: 2769 passed, 30 skipped; ruff and mypy clean. On the robot, app stopped, a synthetic Taiwan Mandarin caller into real sessions, 40 sentences in four runs: see [the test log](docs/live-tests.md). With the 1.52.1 text every request reached its tool except 「你認得我是誰嗎」 in the first run, which led to the 認人 line; with the line it did. The log explains the two other sentences that show no call. The installed 1.52.0 passed its seven. Music was real each time: found, fetched, played on the speaker, paused, resumed and stopped through the daemon.

**Installed, 2027-01-01.** The owner answered "YES RUN ANYWAY". The 1.52.1 wheel (SHA-256 `cd4f1b2279e12d7996ff34b070ccd0715d5ba412bb23ddc100fcb00d33d58e0c`) was copied to `release-1521/`, checked there, and installed with the app stopped; the four Live source files on the robot hash the same as the commit, `pip check` shows only the known mediapipe and protobuf mismatch, and the instance files are untouched. Sixteen scripted sleep requests (D-072) and the memory trial ran on it.

**Not verified.** A person's voice in the room, the real camera, face recognizer, motors, SMTP and Drive: the trial used stand-ins for all of them, and no email was sent. The handler's own paths (local stop shortcut, playback gating, video) are outside the trial.

## D-072 — Live memory that works, and a sleep request that cannot be left undone (1.53.0, 2027-01-01)

**The owner's words.** "tell Reachy to sleep failed a couple times, you need to ensure it works" and "improve the reachy memory system, you are free to implement proven ones that can work for gpt-live model".

**Sleep: what the robot showed.** In the visit of 2027-01-01 (robot log, counts only) Live handed three requests to the backend within a minute. The first two ended with no tool call and no error line; the third called `go_to_sleep` and the robot slept 6 s later. A response that completes without a call left no line in the log, so what was asked cannot be read back. A scripted caller then asked for sleep 16 times in 16 real sessions on the installed 1.52.1, ten wordings, six of them right after the wake greeting: every plain request reached the tool. 「今天先這樣，拜拜」 was taken as a goodbye, with no hand-over. Asked a second time in one session, the backend answered 「我已經去睡覺囉」 without the tool. So the miss is the backend answering in words, and it was not reproduced on demand.

**Sleep: decisions.**
- A plain sleep request that Live handed over and the backend finished without a call, or failed on, is carried out by the app: `LiveDelegation._recover_sleep` runs the same `go_to_sleep` tool, opens the farewell and asks Live for one goodbye. It needs Live's own hand-over first, so talk Live ignored (a parent sending a child to bed) never reaches it, and the whole sentence has to be the request: 「我要去睡覺了」 and 「妹妹，去睡覺」 do not match.
- A backend answer without a tool now logs `Live backend answered without a tool`, so the next miss can be counted.

**Memory: what was wrong under Live.** Four things, each found in the code or on the robot.
1. The visit was never written down in Solo. The handler recorded a line only when it began with Reachy's name; in Solo nobody says it.
2. Nothing was written at sleep unless a face had been recognized, which Live rarely does.
3. The model that writes the visit note, `gpt-5-mini`, has been retired: every call answered 404 (robot, 2027-01-01). Record mode's summary used the same name.
4. The voice model started every visit with no memory, and `recall` matched the query as an exact substring of facts that had been saved in English.

**Memory: what the guide offers.** OpenAI's GPT-Live guides, read 2027-01-01: context the model needs from the start goes in `session.input` (up to 128 messages, 8,192 tokens); the application keeps the important facts and gives back the relevant ones; after a lost connection a new session is seeded with saved text. The shape chosen is the one ChatGPT's saved memories and the sleep-time consolidation of Letta and Mem0 use: a small store in the model's view from the first second, and a pass after the conversation that adds, corrects and drops.

**Memory: decisions.**
- **A brief at the start.** Every Live session starts with one developer message in `session.input`: the shared facts, visit notes first, newest first, at most 600 characters, labelled as background that the person's words override (`memory.memory_brief`; `LIVE_MEMORY_BRIEF=false` turns it off). A session that reconnects inside a visit also gets the last eight lines of that visit. Record mode gets neither.
- **The visit is recorded in Solo**, both sides, except while a Wi-Fi password is being spelled. Group still records only named requests.
- **Consolidation at sleep, recognized or not.** One call to the backend's model (`gpt-6-luna`) returns a note for each recognized person as before, one shared visit note, up to four lasting facts in Taiwan Traditional Chinese, and the ids of facts the visit corrected. The app applies it: only ids it showed can be dropped, the cap is enforced in code, sensitive kinds are excluded in the prompt. With exactly one person recognized the new facts go to that person, otherwise to the shared store. The store keeps the two newest visit notes, and they never push out a fact. The visit is saved to the existing pending file before the call and removed after it, so a stop in between costs nothing.
- **Recall that finds things.** It ranks by shared character pairs over the shared facts and visit notes, and over a person's facts only while the robot recognizes that person; it returns at most four, and says when nothing matched. The check of the caller's wording is gone: Live hears the question, often before its caption exists, and 「我的狗叫什麼？」 holds no memory word.
- **Saving by voice** stays for 「幫我記住…」 and 「把…忘掉」. Facts are saved in Taiwan Traditional Chinese.
- No new file, dependency or store format. The PRD's non-goal is reworded to allow this bounded design.

**Sizes.** Backend instructions 2,203 → 2,196 bytes. Voice prompt, Solo, default persona: 3,418 → 3,530. The brief adds at most 600 characters as its own message.

**Evidence.** Offline: 2816 passed, 30 skipped; ruff and mypy clean. On the robot, app stopped, scripted caller, made-up facts in a temporary store, the new text laid over the installed 1.52.1: [the test log](docs/live-tests.md). The session accepted the brief and stayed silent until spoken to; 「我的狗叫什麼名字？」 and 「上次我們聊到哪裡？」 were answered from it with no hand-over; an unknown film was handed over and answered 「我不記得」; a fact was saved in Chinese and another forgotten. The consolidation prompt on `gpt-6-luna`, three made-up visits: 4.3 s, 2.3 s and 1.7 s; the family visit gave a visit note, three facts and the right id to drop, and left the Wi-Fi password out; a visit of commands and one of TV speech gave nothing.

**Installed, 2027-01-02.** The owner said "Yes go ahead and deploy on Reachy". The 1.53.0 wheel (SHA-256 `a8a5131cc24564e729d4498e9f8f612e8adbca35280eea4ef64c953492be87c9`) was copied to `release-1530/`, checked there and installed with the app stopped. Version 1.53.0, SDK 1.16.0, the entry point loads, the seven changed files hash the same as the commit, and `pip check` shows only the known mediapipe and protobuf mismatch.

**On the robot after the install, 2027-01-02** ([the test log](docs/live-tests.md)). Scripted caller, installed code, no override. Memory, 26 made-up facts of which 15 fit the brief: the dog's name answered from the brief with no hand-over; the cousin's shop, outside the brief, found by `recall`; an unknown film answered as not remembered; a fact saved and another forgotten. Sleep: three plain requests reached the tool; a fourth, asked again in the same session, got an empty backend answer, and the app carried out the sleep and Reachy said goodbye, which is the recovery working. Three real visits (log, counts only): the voice asked for `remember` three times and all three facts are in the store and in the brief; two sleeps each wrote a visit note 4 to 5 s after the robot lay down, one with a fact added.

**Not verified.** The reconnect lines inside a visit. Whether a real evening's talk gives notes worth having: the first notes should be read on the robot.

**Known limits.** Facts saved before today in English match only a query that shares their words. A visit interrupted between writing its facts and clearing the pending file is summarized again at the next start. Each sleep now makes one model call of a few seconds after the robot is already resting.

## D-073 — What Reachy is asked to remember, it keeps (1.54.0, 2027-01-02)

**The owner's words.** "you do need to ensure if user ask to remember it should remember".

**What was checked first.** The three facts the owner asked Reachy to remember on 2027-01-02 are in the store and in the text the next visit starts with. The path works. Four ways it could still lose a requested fact were found in the code and in a trial.

1. **A recognized person.** With a face recognized, a saved fact went only to that person's record. A visit starts with the shared facts and nobody recognized, and Live recognizes only on request, so the fact was out of reach at the next visit. D-072 sent sleep-time facts the same way.
2. **A full store.** At 60 facts the oldest leaves, whether Reachy picked it up by itself or was asked to keep it. Each sleep can add four.
3. **A correction by the model.** The sleep-time pass may remove a fact it judges corrected.
4. **A day that moves.** The trial saved 「下禮拜三要去看牙醫」 as said. Read back a month later it names another Wednesday. The model that saves has no calendar.

There is also the miss nobody can rule out: the backend answers 「記住了」 without calling the tool.

**Decisions.**
- **Asked facts are marked.** A fact saved through `memory save` carries `"asked": true` in `memory.v1.json`; other facts keep the old shape. A full store lets go of the oldest fact nobody asked for first. The sleep-time pass cannot remove an asked fact: only 「把…忘掉」 does. The brief lists visit notes, then asked facts, then the rest.
- **A person's fact is also shared.** Saved while someone is recognized, the fact stays in that person's record and a copy goes to the shared store as `名字：事實`. Forgetting either removes both. Sleep-time facts of the one recognized person go the same way. This makes a person's voice-saved facts audible to whoever talks to Reachy next; in a family robot the owner's requirement outweighs that, and facts pushed from the Mac stay in the person's record only.
- **The day is added in code.** A fact that speaks of 明天, 下禮拜三 or 週一 and holds no date gets 「（1月2日說的）」 (`memory.date_relative_fact`). The sleep-time prompt is given the visit's date and told to write dates.
- **A second chance at sleep.** The sleep-time answer has a new list, `asked`: everything the person asked Reachy to remember that the store does not hold yet. Up to eight are saved as asked facts, outside the cap of four.
- **The sleep-time call asks for low effort** (`MEMORY_LAST_CHAT_EFFORT`, default `low`), as the delegated backend does. It took 4 to 8 s at the default, against a timeout of 8 s, and 3 to 5 s at low.

**Evidence.** Offline tests for each decision in `tests/test_memory.py` and `tests/test_sleep_summary.py`. On the robot, the new prompt on `gpt-6-luna` with a made-up visit holding three requests the store did not have and one it had: four runs of four returned exactly the three, dated, in 4.1 to 5.0 s. With a parking space among them it was returned in two runs of four; a place reads to the model like an address, which the prompt excludes.

**Known limits.** The robot's clock is UTC, so between midnight and 08:00 in Taiwan the added day is the day before; visit notes have always been dated the same way. A request made in a visit that ends without sleep and without a later start is not seen by the second chance. The copy under a person's name is only as right as the recognition was.

## D-074 — YouTube on a smart TV that is not a Chromecast (1.54.0, 2027-01-02)

**The owner's words.** "there is a Samsung series 6 65TV in the same LAN, check if Reachy can cast to that TV, so that I can ask for youtube search and Reachy help me cast".

**What is there.** Read from the robot, changing nothing: one TV on the robot's network at the second house, a 2017 Samsung Tizen set (UA65MU6103). It is not a Chromecast. It answers DIAL discovery, its DIAL service reports the YouTube app and a screen id, and YouTube's remote service (the one a phone's cast button uses) opens a session with that id and reads the player. The robot is in away mode there (D-063), so `youtube` already reaches `local_cast`, which until now found no TV.

**Decisions.**
- **A second kind of TV in `local_cast`.** `hanova/dial_tv.py` finds DIAL TVs by SSDP, starts the TV's own YouTube app on a video id, and drives the player through YouTube's remote service: play, pause, resume, seek, stop, state. It answers the same three calls in Home Assistant's shapes, so confirmation, stop, pause, resume and the kept place are the existing code.
- **Only YouTube.** Such a TV cannot be handed a URL of ours. A family video or a picture is refused before anything is sent or paid for, with advice to say so.
- **The same choice rule** (D-063) over both kinds: the named TV, else the only one; several and no name sends nothing and asks. A box that answers both ways is used as a Chromecast.
- **Start order (1.54.0; replaced in 1.54.1, below):** DIAL launch with the id, wait for the app and its screen id, read the player for 5 s, and send the video through the remote service only if it is not playing. One log line says which of the two started it.
- **Stop leaves the app open.** `media_stop` and `turn_off` stop the video; the person may have been using the app.
- **Addresses from the network are checked.** A discovery answer is used only when its URLs are plain HTTP on the private address that answered; redirects are not followed. Nothing logs a TV's name, address, screen id, token or a video id.
- **No new dependency or setting.** The standard library for discovery and httpx, every request inside one time budget. `casttube`, which PyChromecast uses for the same remote service, was read for the protocol and not used: it calls without timeouts, and its reader failed on the TV's multi-part answer.
- `HANOVA_AWAY_CAST` names the TV when there are several, as before.

**Goes to YouTube.** The screen id, a video id and player commands, from the robot, as a phone sends them when it casts. The TV may show "Reachy" as the connected remote.

**Limits.** The TV has to be on: nothing wakes it. The first time, someone has to choose Allow on the TV, or YouTube has to be open on it. Ads play first and are reported as buffering. With no Chromecast around, the first video after a start takes about 6 s longer while one is looked for. The remote service is YouTube's own and undocumented; it can change without notice.

**Checked on the robot without sending anything, 2027-01-02.** Four reads over two hours each found a video playing on the TV, so no start was tried then.

**1.54.0 installed, 2027-01-02** (SHA-256 `e671db595e080ea324e8cb9da6d80a990f890bbb8aaf058929775e7e05a1070e`), on the owner's word, with the app idle: hash, dry run, the two pip steps, version, entry point, eight changed files identical to the commit, instance untouched. `release-1540/` holds the 1.53.0 wheel and an instance backup.

**D-073 on the installed code** (scripted caller, made-up store of 26 facts, `docs/live-tests.md`): two requests were saved with `asked` true, the one naming 下週三 with the day it was said. A fresh session from a store in which the two asked facts were the oldest of 28 had both in its opening text (583 characters; an unasked older fact was not) and answered both without handing over.

**D-074: the first real casts, 2027-01-02.** The owner: "You goota try if from Reachy we can play youtube to Samsung I auth you to try". What the TV did:
- *A launch request into an open YouTube app is never answered.* The 1.54.0 start waited 4 s for it and failed with a read timeout.
- *From a closed app the TV asks on its screen, for 30 s, whether to allow the device,* and answers 401 when nobody does. While the app is closed the remote service does not reach it.
- *The video id was sent under the wrong field name* (`req0__videoId`; YouTube's is `req0_videoId`, two underscores only before the action). The TV then played a video of its own choosing.
- *A session just opened has not yet said what is playing:* 0.1 s after, nothing; by 0.2 s, the playing video. Read at once it looked idle.
- Pause, resume, seek and stop worked as built; after a stop the state is idle and the app stays open.

**Changed in 1.54.1** (this replaces the start order above):
- An open app is sent the video through the remote service, with no launch.
- A closed app is asked to open beside a wait of up to 28 s for it, so the question on the TV can be answered. A refusal, or no app by then, comes back as advice for the person: choose Allow on the TV, or open YouTube there, and ask again.
- Field names as YouTube takes them.
- After a session opens, a read waits up to 2 s for the app's first report.

**Evidence for 1.54.1 on the robot**, through `PlayVideo` (search, cast, confirm) with the changed module loaded for the run and nothing installed: with YouTube open the tool answered `casting` in 5.9 s and the state read `playing`; then `paused`, `playing` and `idle` after pause, resume and stop. With YouTube closed and nobody at the TV it answered after 33 s with the advice, and nothing played. Offline: 2892 passed, 30 skipped.

**Not installed: 1.54.1** (SHA-256 `40d58aa1d3105828d66e79abb152567097182572736a850b707d137a2662be1d`). `release-1541/` on the robot holds the 1.54.0 wheel and an instance backup; the copy of the new wheel waits for the owner's word. The robot runs 1.54.0, whose Samsung start fails as described.

**Not verified.** A start from a closed app after Allow was chosen on the TV (whether the TV remembers the choice, and whether the launch alone plays the video). Whether YouTube open behind another input or app still reports `running`. A person's voice asking for a video. How long the Live helper waits for a tool: the closed-app case takes about 33 s.

## D-075 — What one day's log showed, and the three things changed (1.54.2, 2027-01-02)

**The owner's words.** "Check today's Reachy's log and there are some failed skills and command, identify the things worth doing and proceed to implement, but ensure it should not make skills too much".

**What was read.** The daemon journal of 2027-01-02 (UTC), Companion lines only: 26 visits, 115 requests handed to the backend, 10 camera stills, one song. No tool, prompt or description text was added or changed: the three changes are in how existing tools behave.

**Changed.**
- **A still asks the camera again when a pull comes back empty.** Two of ten stills failed with `No frame available` after 23 and 24 ms; one was the photo of a photo-and-upload, so nothing was uploaded. The SDK's `read()` waits 20 ms, frames come every 33 ms or more, and the Live camera worker pulls from the same sink. `tools/camera._grab_still` now tries for up to 0.8 s with 30 ms between tries. `look_around` and the Drive photo use the same function.
- **A stop or pause that did its work on the speaker does not wait for a TV with nothing of Reachy's on it.** 「停」 stopped a song at once, then waited 7 s for the TV half (away from home the TV is searched for first), and answered `ok: false` with advice about the remote. Now that TV half gets 2 s (`_UNASKED_TV_S`) and then ends unwatched, and a TV out of reach is no failure. The operator's rule of 2026-10-31 (stop stops everything) holds where it can: a TV that answers in time is stopped and named, and with nothing on the speaker, or a video of Reachy's on the TV, the tool waits and reports as before.
- **A tool call refused before it runs names its gate in the journal.** Three calls read `result=error` after 0 to 1 ms (`look_around`, `head`, `play_emotion`), two of them repeated by the backend two seconds later with success, and nothing said which gate refused. One line, `Live tool refused reason=<gate>`, with the gate's name only. What the backend is told is unchanged.

**Looked at and left.**
- **Nine of 25 sleeps were followed by an antenna wake within 7 s.** The app's sleep move leaves torque on and the daemon cuts it as it frees the app slot, the moment its antenna watcher arms, so a jump at the cut would read as a touch. Measured on the sleeping robot (motors on, sleep pose held 5 s, torque cut, antennas sampled): they moved 0.002 rad against the 0.25 the watcher needs. Those wakes were touches.
- **One start shows 18 minutes between the home probe and the session.** The app's process number was low and the start was the boot-time one: the robot had been powered off and on, and the clock stepped forward when time came back. Nothing waited.
- **`Stop request … got no clean answer` at every sleep** is the shape of a stop that worked (plan rev 3 C1). **A second request right after `go_to_sleep`** is refused by design. **One sleep summary timed out** and was written at the next start.
- **Seven requests of the first visit show no outcome:** that visit ran 1.53.0, which did not log an answer given without a tool.

**Evidence.** Offline: 2898 passed, 30 skipped; ruff and mypy clean. On the robot, app stopped, with a second reader pulling frames at 15 a second as the app does: one pull came back empty 34 of 60 times; the 1.54.2 loop returned a frame 60 of 60, at most 4 tries, slowest 222 ms. With no second reader, 0 of 60 empty either way.

**Not verified.** The stop change and the refusal line on the robot, and a person's photo-and-upload: they need 1.54.2 installed.

**Not installed: 1.54.2** (SHA-256 `ed0b0fd5223adf09981660954e24c7004c1905404ee78040bb09923077d33c88`; it contains 1.54.1). `release-1542/` on the robot holds the 1.54.0 wheel and an instance backup; the copy of the new wheel waits for the owner's word.
