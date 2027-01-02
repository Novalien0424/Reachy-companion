# Session handoff — 2027-01-02 (1.54.0 installed; 1.54.2 built, not installed)

**Latest: 1.54.2 (D-075).** One day's journal was read on the owner's word.
Fixed: the still retry (`tools/camera._grab_still`), the speaker stop that
waited for an unmentioned TV (`tools/stop_music._both`), and a journal line
naming the gate that refused a tool call (`live/delegation._refused`). No tool
or prompt text changed. Measured and left alone: wakes right after a sleep
(touches) and an 18-minute gap at one start (clock step after a power cycle).
1.54.2 contains 1.54.1; install it in place of 1.54.1. Wheel SHA-256
`ed0b0fd5223adf09981660954e24c7004c1905404ee78040bb09923077d33c88`; `release-1542/` on the robot has the 1.54.0
wheel and an instance backup, and the copy waits for the owner's word. To read a day's journal:
`journalctl -u reachy-mini-daemon --since … | grep reachy_companion`, app idle.

1.53.0 went onto the robot on the owner's word and passed the scripted caller
there (first section of `docs/live-tests.md`, D-072). The owner then asked for
two more things, built as 1.54.0:

- **D-073.** What Reachy is asked to remember it keeps: marked `asked`, last
  out of a full store, not removable by the sleep-time pass, first in the
  brief, dated when it names a relative day, copied to the shared store when a
  person was recognized, and caught at sleep when the helper did not save it.
- **D-074.** YouTube on a DIAL smart TV (the 2017 Samsung at the second
  house) through `hanova/dial_tv.py`, chosen by `local_cast` beside
  Chromecasts.

Robot facts worth knowing: the instance directory is
`~/.config/reachy_companion/`; the robot's clock is UTC; at the second house
the app's verdict is away with away mode on; `reachy_companion` is the startup
app, so check `current-app-status` before every install or trial.

1.54.0 is installed (2027-01-02) and D-073 is shown on it. Its Samsung start
does not work; D-074 says why. 1.54.1 fixes it: on `main`, built, SHA-256
`40d58aa1d3105828d66e79abb152567097182572736a850b707d137a2662be1d`, not installed.
`release-1541/` on the robot holds the 1.54.0 wheel and an instance backup; the
copy of the 1.54.1 wheel waits for the owner's word. After the copy: hash, dry
run, `current-app-status` is `null`, the two pip steps, version, entry point,
`pip check`, then one `PlayVideo` run with the instance `.env` loaded
(`home_state()` first, so that away mode is on).

The Samsung, as learned: an open YouTube app is driven through YouTube's
remote service and needs no permission. A closed one needs a DIAL launch,
which the TV puts to the person on its screen for 30 s; nobody has chosen
Allow yet, so that path is proven only up to the advice. Every failed launch
shows that question on the TV, so do not repeat it idly. The tests closed the
TV's YouTube app and left it closed.

The owner also asked for the OpenAI credit left and its expiry. The robot's
key is a project key: the billing endpoints want a browser session and the
usage endpoint a scope it lacks. No browser here is signed in to the OpenAI
platform. It is read at platform.openai.com, Settings, Billing.

For the owner, in the room: 「幫我記住，我下禮拜三要去看牙醫」, 「去睡覺」, wake,
「我什麼時候要看牙醫？」; and, once 1.54.1 is on, with YouTube open on the TV,
「在 YouTube 找…放到電視」, 「暫停」, 「繼續」, 「停」.

# Session handoff — 2027-01-01 (1.53.0 built, not installed: sleep recovery and Live memory; 1.52.1 on the robot)

The owner said sleep requests had failed a couple of times and asked for a
better memory system. D-072 has the evidence, the design and the limits; the
first section of `docs/live-tests.md` has the robot runs.

On the robot: 1.52.1 (installed today on the owner's word), app stopped.
`reachy_companion` is the startup app, so a power cycle starts a visit.
`release-1530/` holds the 1.52.1 wheel and an instance backup taken before
anything else.

1.53.0 is on `main` and built, SHA-256
`a8a5131cc24564e729d4498e9f8f612e8adbca35280eea4ef64c953492be87c9`. Its copy to the
robot was refused by the session's permission check and needs the owner's
word. Then: check the hash on the robot, dry-run the dependencies, confirm
`current-app-status` is `null`, install in the two pip steps, check version,
entry point and `pip check`, and compare the instance with the backup. After
that, with no override:
- a sleep trial and a memory trial with `facts` (plans like those in
  `docs/live-tests.md`), which exercise the new `recall`;
- `write_sleep_summaries` against a temporary instance directory with a
  made-up transcript, to see the store written on the robot.

For the owner, in the room, after the install: 「幫我記住，我養了一隻貓叫橘子」,
「去睡覺」, wake, 「我的貓叫什麼？」, 「上次我們聊了什麼？」; and 「去睡覺」 as the first
sentence of a visit, five visits. Read the first real visit notes on the robot
(`memory.v1.json` in the instance directory) before trusting them.

Open: facts saved in English before today; `uv.lock` still names 1.52.0 for
the package itself; yt-dlp on the robot is old and has no JavaScript runtime.

# Session handoff — 2027-01-01 (1.52.1 built, not installed; 1.52.0 on the robot passes the scripted caller)

After 1.52.0 the owner asked that the old skills be shown to work and that the
new text follow the GPT-Live prompting guide. D-071 and the first section of
`docs/live-tests.md` have what was done.

On the robot: 1.52.0, app stopped, asleep. A synthetic caller spoke seven
sentences to it in a real session: recognise, email read-back and yes, Drive
list, face enrolment and a YouTube song on the speaker all reached their tools,
and the song played. Stand-ins took the place of the camera, recognizer,
motors, SMTP and Drive.

1.52.1 is on `main` and built: shorter tool and backend text, the restored
skills named in the voice prompt, and 「你認得我嗎」 handed to the face tool.
Wheel SHA-256 `cd4f1b2279e12d7996ff34b070ccd0715d5ba412bb23ddc100fcb00d33d58e0c`.
Copying it to the robot was refused by that session's permission check; it
needs the owner's word. `release-1521/` on the robot already holds the 1.52.0
wheel and a checked instance backup. After the install, run the release
checks, then a short scripted caller with no override:
`scripts/build_live_voice_trial.py PLAN.json OUT.py`, and pipe OUT.py to the
apps Python over SSH.

Still for the owner, in the room: the sentences in the handoff below, by voice.

# Session handoff — 2027-01-01 (1.52.0 installed: speaker music, faces, looks, email and Drive writes)

The owner reported that Reachy cannot play YouTube or music on its own speaker
and asked for the older skills, faces and music named, to be checked and fixed.
D-070 has the log of the visit, the causes and the changes.

1.52.0 is installed, with no app running before or after; the robot is asleep.
Two things changed on the robot: the app package, and one line of the instance
`.env`, where `HANOVA_YTDLP_EXTRACTOR_ARGS` is commented out (copy beside it).
That setting made every song search fail. `release-1520/` holds the 1.51.1
wheel and a checked instance backup.

Checked on the installed package with the app stopped: the tool list Live gets,
one silent session with that list (accepted), the search fallback, and search
plus fetch for six songs. Six seconds of one song were played through the
daemon earlier, on 1.51.1, with no visit open.

Nobody has spoken to 1.52.0. Ask the owner for:
「用你的喇叭播 YouTube 的〈歌名〉」, then 「暫停」, 「繼續」, 「停」; 「你認得我嗎」;
「記住我的臉，我叫〈名字〉」; 「這是什麼」 with an object in hand; and, if they want
them, an email to their own address and one throwaway Drive file. Read the tool
lines of that visit afterwards, not during it: SSH during a visit can cut its
speech (D-065), and this session did that between 08:10 and 08:21 robot time.

Open: yt-dlp on the robot is 2026.08.19 with no JavaScript runtime. It found
and fetched six of six songs today and one fetch got a 403. A newer yt-dlp and
a runtime are a dependency change and need the owner's word.

# Session handoff — 2027-01-01 (1.51.1 installed, Reachy on a new home network)

The owner took the robot to another place and it did not respond. It was
reachable; 1.51.0 itself could not open a Live session. D-069 has the cause
(reading webrtcbin's SCTP transport from Python destroys it on the robot), the
experiments, and the measured event limit: 65536 bytes, set by the robot's
GStreamer, although OpenAI's answer allows 1 GiB.

1.51.1 is installed and the app was started for a real check on the owner's
word: the session opened and the wake greeting played. Nobody spoke to it; it
took no user turn in five minutes and slept. A synthesized question fed into a
silent session was heard and answered. Ask the owner to speak to it, then read `Live input`, `Live still
reduced` and `Live speech withheld` lines. The room checks of D-068 are all
still open.

After an install that touches the Live transport, run
`/venvs/apps_venv/bin/python -m reachy_companion.live.probe` on the robot with
the app stopped. Unit tests on the Mac cannot show this class of fault: its
GStreamer does not have it.

A new home network is saved on the robot and it is on it now; the phone tether
stays saved.

Port 7860 over Tailscale is refused by the tailnet access policy, not by the
app (the Mac's Tailscale log says `rejected due to acl`; 22 and 8000 pass). The
owner has to allow `tcp:7860` to the robot's tag; the policy API token in the
owner's deploy tooling has expired. The root `.env` now points at the robot's
Tailscale address. Use the address, not the name: the daemon refuses a host
name that is not `.local`.

# Session handoff — 2027-01-01 (1.51.0 installed)

The owner reported that Reachy stops responding. One visit on 1.50.2 was read
from the log: a `look_around` picture was refused by the Live data channel,
the request was never answered and Reachy stayed silent. The owner then set a
rule: GPT-Live decides when to speak and when to listen, and gates that are
not needed go. 1.51.0 does both; D-068 has the log, the cause, what is not
established and what the new default gives up.

1.51.0 is installed, with the app stopped before and after; the robot is
asleep. No conversation has run on it. After the first one, read `Live data
channel limit`, any `Live still reduced` and any `Live speech withheld` line,
and record the limit in D-068.
The window code stays behind `LIVE_MODEL_DECIDES_SPEECH=false` until the
default has been heard in the room.

# Session handoff — 2026-12-31 (1.50.2 installed)

The owner answered the open questions: they touched the antenna at 13:05, that
conversation "sounded fine", and a Tailscale address is allowed on the
settings page. They asked for the stop defect to be fixed. 1.50.2 has both
changes; D-067 has the design, what OpenAI's Live guides offer, and the
limits.

1.50.2 is installed, with the app stopped before and after. The owner asked
at midnight for the app to stay stopped and the robot not to be woken: it is
asleep, motors disabled, nothing was started. Next, on the owner's word:
`LIVE-1502-STOP-HOLD` and `SETTINGS-1502-TAILNET`. No conversation has run on
1.50.2. The owner accepted the limits of the stop hold.

# Session handoff — 2026-12-31 (daemon 1.16.0, app 1.50.1 installed)

The owner asked for the daemon update, everything related, and an audit. The
daemon is at 1.16.0 from PyPI, installed by the robot's updater; its Bluetooth
files were refreshed as root with the owner's word. Companion 1.50.1 needs
that daemon. D-066 has the authorization, the measurements, the audit table
and what was left alone.

The robot is asleep with no app running. No conversation has run on 1.50.1.
Next, when the owner asks: the checks in `APP-1500-DAEMON-1160`. Open
questions for the owner: how the 13:05 conversation sounded, whether an
antenna was touched then, and whether the settings page should accept a
tailnet address. A stopped app now leaves the robot awake with motors on;
scripts that stop it should request the sleep pose. Keep SSH checks short
during a visit.

# Session handoff — 2026-12-31 (1.49.1 installed)

The owner reported a voice that breaks apart. The robot's log shows the Live
speaker queue being cleared mid-speech when the CPU is busy. 1.49.1 adds a
160 ms playout cushion, hands all waiting speech to the speaker at once and
plays late speech late. D-065 has the measurements, the lab figures and the
cost: about 160 to 190 ms more before the first sound.

The robot has 1.49.1, installed with the app stopped. Next, read `Live audio
health` after a real conversation and set `LIVE_PLAYOUT_CUSHION_MS` from it.
The daemon is at 1.13.0 and upstream at 1.16.0; the notes are in
`docs/research-reachy-sdk.md`. A daemon update needs the owner's separate go. Keep SSH checks short during a visit: a
login and a wide journal search were heard as cut speech.

# Session handoff — 2026-12-30 (1.49.0 installed, not room-tested)

The `wifi` tool is in the tree: show Reachy a Wi-Fi QR code or a printed name
and password, and it saves the network after a yes. It can switch to a saved
network and comes back if that fails. Only GPT-Live offers it. D-064 has the
design, limits, review and rollback. One limit is the operator's to decide:
`sudo` logs the password argument to the robot's journal.

The robot has 1.49.0, installed with the app stopped. The owner asked for no
room test yet. Next, on request, run `WIFI-1490-LEARN` with a phone hotspot.

# Session handoff — 2026-12-24 (1.48.0 installed)

Away mode is installed and configured. D-063 has the design, limits and
rollback. The robot is on the tailnet with incoming connections, subnet routes
and DNS changes off. The app was not started.

Clip ranges read correctly over the LAN and over Tailscale. Nothing has been
cast with 1.48.0 yet. Next, cast a clip at home and one on the phone hotspot.

# Session handoff — 2026-12-22 (1.47.1 installed)

The robot is asleep. Solo needs no wake word. In Group, the name can be
anywhere in each request. GPT-Live judges intent. D-062 records the rule
and rollback. The installed package matches the tested build.

The synthetic Group trials used a middle name for pause and a final name for
resume. Both worked twice. A mention caused no tool use but got one spoken
response. Trailing-name STOP was inconsistent. See [the evidence](docs/live-tests.md)
and `LIVE-1471-ADDRESS` for room checks.

# Session handoff — 2026-12-22 (1.47.0 installed)

Companion starts in Solo on the household Wireless robot. D-061 supersedes
D-060. GPT-Live decides when to use tools without a name, including during
playback. Anyone can say STOP. In Group require a fresh name for every command
and stop. Record and camera privacy controls are unchanged.

The owner authorized sleep and installation. Verified the sleep pose and
disabled motors. Confirmed the wheel, installed source and instance settings
without starting the managed app. The rollback details are in D-061.
Synthetic speech reached name-free listing, pause, sleep and STOP in Solo.
Named Group controls worked when the name was captured. Some opening
syllables were missed. See [the voice checks](docs/live-tests.md) and `LIVE-1470-DIRECT` for
remaining in-room tests, including an interruption by a second speaker.

# Session handoff — 2026-12-21 (1.46.1 installed)

Start with the [project guide](AGENTS.md) and the [shared voice checks](.agents/skills/reachy-companion-voice/SKILL.md) for this build. D-059 describes the offline context regression test.

For missed commands, run the [status helper](.agents/skills/reachy-mini-status/SKILL.md) with `--last-live`. Check admission, tool result, speech and physical outcome separately. D-060 keeps the name and request together. Validate NAS listing and sleep in the room.

The Wireless robot has Companion 1.46.1, GPT-Live-1.2, Bailin, VoiceFX and
speech leveling. Solo is the household startup setting. Use 「瑞奇，切到多人聊天模式」
for a shared room and 「瑞奇，切到一對一聊天模式」 to return to Solo. An idle name
call can get a brief model-generated acknowledgment. Keep a fresh name for
actions and cancellation. Sharing still follows the existing household
preference, with five-minute idle sleep and manual pause.

See [the conversation audit](docs/live-tests.md), [controls](docs/live.md)
and D-058. The robot passed isolated digital tests with synthetic voices,
including a caller correction during a count. Missing or partial captions
and occasional replies to the wrong person remain possible. Validate in
the room with the owner. Keep earlier playback and YouTube checks open.

# Session handoff — 2026-12-21 (1.44.0 installed)

The household Wireless robot runs GPT-Live-1.2 with Bailin and VoiceFX.
Continuous video is enabled for all unmuted Live modes. Camera stop pauses
sharing for the visit. Keep five-minute idle sleep. See D-056 for rollback.
The name is required for every new Live request in every mode. A direct
stop is handled locally. The existing VAD and a second short transcription
can recover missed transport commands. See [controls and privacy](docs/live.md)
and [hardware evidence](docs/live-tests.md). The remaining high-priority
checks are real simultaneous speakers and independent YouTube screen
progress. Do not assume that a matching video ID proves motion. D-055
records the shared-room policy. No Claude skills changed.

# Session handoff — 2026-12-20 (1.42.1 installed)

The household Wireless robot uses GPT-Live-1.2 and the existing voice effects.
GPT-Live controls turns in all modes. The action guard handles tool eligibility
and visit memory. The tool schemas match 1.41.2.
See [the Live guide](docs/live.md) for startup and rollback, and
[the test results](docs/live-tests.md) for synthetic speech and TV evidence.
The Google TV Streamer replaces the unavailable Chromecast HD for Reachy.
Three HA scripts now honor the explicit Streamer target while keeping their
existing default. Direct MP4 playback, pause, resume and stop were confirmed.
YouTube reported buffering at zero despite a matching ID. See D-054.
The remaining room checks are tracked in `LIVE-1412-ROOM`.

# Session handoff — 2026-11-22 (v1.40.1 installed; N5 half run by the operator)

State: **v1.40.1 installed (wheel `0be6d492`); Reachy asleep (app stopped), TV
off.** Boots into 多人聊天模式 on `gpt-realtime-2.1`, transcribing with
`gpt-live-transcribe`. Daemon v1.13.0. No wedge in 7 app stops today.

## What this session did

- **1.39.0 (D-049): the full model.** `gpt-realtime-2.1` is the default.
  OpenAI has no "latest" alias: bare `gpt-realtime` is the deprecated 2025
  model.
- **RCA of the 2026-11-21 session and a plan**
  (`docs/plans/2026-11-22-name-call-rca-plan.md`), then, on the operator's go,
  **1.40.0 (D-050): N1–N4.**
  - N1: one `utterance:` journal line per transcript, and a line when the
    robot's own detector hears speech over a reply that the server missed.
  - N2: `gpt-live-transcribe`. The name arrives 0.52 s after it is spoken,
    mid-sentence (8.51 s before).
  - N3: 多人 and 紀錄模式 hold an answer for one continuation.
  - N4: the follow-up window starts when Reachy stops talking.
- **The operator's first check (10:43–10:51 UTC), then 1.40.1.** "Responds
  quick, but sometimes talks before I finish."
  - Worked: a name over the greeting stopped it 1.0 s after the onset, and a
    second name barge stopped a reply mid-sentence.
  - Broke: N3's 4 s cap answered that bare name four seconds into the
    caller's own 14 s request. 1.40.1 makes the cap a 15 s safety net.
  - Seen once, not changed: a sentence that paused about 2 s mid-way was
    answered at the pause (`late continuation 1031 ms after the window`).
    It followed Reachy talking over the caller, so it may not recur.
- **New tool:** `name_latency_bench.py` in the deploy skill's scripts.

## Open, in order

1. **N5 again on 1.40.1, the operator** (progress.md Next action has the four
   cases). Case d, a call while others talk, has not been run. If a sentence
   is still answered at a mid-way pause, count the `late continuation` lines
   before touching `REALTIME_COMMIT_HOLDOFF_MS` (700).
2. **After N5:** read the journal's `utterance:`, `turn hold-off:` and
   `name barge-in` lines. If a call over a reply shows no `utterance:` line
   and a `Local VAD heard speech while Reachy was talking` line instead, the
   microphone lost the caller during playback (D-050's last bullet).
3. **Cost check:** what an hour awake bills for `gpt-live-transcribe`.
4. **Owed from 2026-11-01:** the NAS transcode log's first `place_zh` run, and
   `watchdog_cron.sh status`.

## How to test cheaply

- **Deploy:** `bash .claude/skills/reachy-deploy/scripts/deploy.sh` (exit 3 =
  wedge).
- **Device truth, zero model tokens:** `device_check.sh nas|youtube|…`.
- **Model choice:** `qa_replay.py` + `qa_cases.json` on the robot.
- **Name timing:** `name_latency_bench.py --only V0` on the robot measures the
  installed wheel (clean audio).
- **Live:** `live_case.sh 1|0 "<話>"`. It mutes the mic. For a mic-open reply:
  `rpc.py say` then `rpc.py unmute` at once, and read the journal.
