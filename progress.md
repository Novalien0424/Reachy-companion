# Progress

History compressed 2026-11-01 (previously 2026-08-29). The full earlier text is
in git: the last full version of this file is at commit `0f67ce8`.

## Current state

**1.54.2 built, 2027-01-02.** The owner asked for the day's journal to be
read and the faults worth fixing fixed, without more tool text. Three were
(D-075): a still that failed when one camera pull came back empty, a stop of
speaker music that waited 7 s for a TV nobody mentioned and then reported a
problem, and refusals that left no reason in the log. Two suspicions were
measured and dropped: the antennas do not move when torque is cut at the sleep
pose, so the wakes right after a sleep were touches, and an 18-minute gap at
one start was the clock stepping after a power cycle. 1.54.2 contains 1.54.1.

**1.54.1 built; 1.54.0 installed, 2027-01-02.** 1.54.0 went onto the robot
on the owner's word. Asked facts are saved dated and marked, and a fresh
session answers from them (D-073, shown on the installed code). The owner then
allowed real casts to the Samsung: 1.54.0 could not start a video there, for
three reasons found step by step on the TV (D-074). 1.54.1 fixes them; with
its module loaded for a run on the robot, `PlayVideo` started the searched
video in 5.9 s with YouTube open, and pause, resume and stop followed. With
YouTube closed the TV asks on its screen to allow the connection; unanswered,
Reachy gets advice to pass on. 1.54.1 is not installed: its copy to the robot
waits for the owner's word.

**1.54.0 built; 1.53.0 installed and shown working, 2027-01-02.** The owner
said to deploy 1.53.0. Installed with the app stopped; on the robot the
scripted caller answered from the start-of-visit brief, found an older fact
through `recall`, saved and forgot, and slept on request, and a repeated sleep
request the backend left empty was carried out by the app. Three real visits
saved three requested facts and wrote two visit notes. The owner then asked
that a request to remember always holds (D-073: asked facts are marked,
protected, dated, shared under a recognized person's name, and caught at sleep
when missed) and that Reachy cast YouTube to the Samsung TV at the second
house (D-074: a DIAL route beside the Chromecast one). The TV was found and
read from the robot; someone was watching it, so nothing was sent.

**1.53.0 built 2027-01-01 (installed 2027-01-02); 1.52.1 installed, 2027-01-01.** The owner
reported that telling Reachy to sleep failed a couple of times and asked for a
better memory. The log shows two hand-overs the backend answered without the
sleep tool before a third worked; sixteen scripted sessions could not repeat
it, so the app now carries out a plain sleep request the backend leaves undone
and logs such answers. Memory under Live was close to dead: Solo visits were
not recorded, nothing was written unless a face was recognized, the note's
model had been retired, and recall needed an exact phrase. 1.53.0 starts each
visit with a 600-character brief, consolidates the visit at sleep and ranks
recall. The prompt text passed a scripted caller and the consolidation prompt
passed on the robot; the code itself has not run there, because the wheel copy
was refused again. See D-072.

**1.52.1, the skills shown by a scripted caller, 2027-01-01 (installed later that day).**
Asked to make sure the old skills work and to keep the new text short, a
synthetic caller spoke 40 sentences into real sessions on the robot, with music
real and the other tools as stand-ins. The installed 1.52.0 passed its seven.
The 1.52.1 text is about a third shorter for the restored skills, names them to
the voice model, and hands 「你認得我嗎」 to the face tool, the one sentence that
had been answered without looking. The wheel copy to the robot was refused by
the session's permission check. See D-071.

**1.52.0 installed, nobody has spoken to it yet, 2027-01-01.** The owner could
not get YouTube or music on Reachy's speaker. The visit's log showed the
request going to the TV tool, which fails away from home, and the `music` call
behind it refused by the busy media slot. Run on the robot, `play_music` itself
could not find a song: the instance's YouTube client setting had gone stale.
That line is commented out, and 1.52.0 retries without a stale setting, sends a
YouTube request that names the speaker to `music`, offers faces while the
camera streams with enrolment on the caller's words, no longer refuses a look
when Live acts before the caption, and offers email and Drive writes behind a
yes in a later request. Offline 2768 passed. On the robot: the tool list is
accepted by a silent Live session, six of six songs were found and fetched, and
the daemon played one for six seconds. See D-070 and the four `LIVE-1520-*`
entries.

**1.51.1 installed and a session opens, 2027-01-01.** 1.51.0 could not start a
conversation on the robot: a read of webrtcbin's SCTP transport, added to learn
the event limit, destroyed that object under the robot's GStreamer 1.26.2 and
the data channel never opened. 1.51.1 reads the limit from the answer text and
caps it at the 65536 bytes the robot really sends. The shipped probe passes on
the robot, the app started and the wake greeting played. No spoken exchange has
been observed yet. A new home Wi-Fi network was saved and joined at the owner's
request. See D-069 and `LIVE-1511-SESSION-OPENS`.

**1.51.0, 2027-01-01 (could not open a session; see above).** On 1.50.2 the owner found
Reachy going silent. The log shows a `look_around` picture refused by the Live
data channel and the request left open. 1.51.0 fits a still to the channel and
reports a result that cannot be sent. By the owner's rule GPT-Live now decides
when to speak: the timed reply windows are off by default, and sleep, a spoken
stop and Record mode still withhold speech. Offline evidence only. See D-068,
`LIVE-1510-STILL-FIT` and `LIVE-1510-MODEL-DECIDES`.

**1.50.2 installed, one visit, 2027-01-01: Reachy went silent after a look (D-068).** A spoken stop now holds:
the rest of the stopped answer is dropped until the model goes quiet, and the
model is told to leave it. The settings page accepts a browser on a Tailscale
address, by the owner's word. Offline evidence only; the owner accepted
the limits of the stop hold. See D-067,
`LIVE-1502-STOP-HOLD` and `SETTINGS-1502-TAILNET`.

**1.50.1 installed on daemon 1.16.0, no conversation on it yet, 2026-12-31.** The daemon went from
1.13.0 to 1.16.0 through the robot's updater and its Bluetooth files were
refreshed. The app waits out another client's move at sleep and wake, and
carries the fixes from a performance and a defect audit: cheaper speech
processing, no TLS set-up or camera still on the event loop, an action that
ran once is no longer refused later, the operator's say works on Live, and a
failed move no longer ends motion. 1.50.1 fixes four small defects a second
review found in that change set. See D-066 and `APP-1500-DAEMON-1160`.

**1.49.1 installed, 2026-12-31; one conversation logged, and the owner said it sounded fine.** Live speech no longer cuts out and
restarts when the robot is busy: it starts with a 160 ms cushion, late speech is
played late, and each conversation logs audio health counts. The cause was
measured in the robot's log and reproduced in a lab copy of the speaker
pipeline, on the Mac and on the idle robot. A 190 s conversation that day had a worst
packet gap of 91 ms and no clear. See D-065 and `LIVE-1491-PLAYOUT`.

**1.49.0 installed, not room-tested, 2026-12-30.** Reachy can learn a Wi-Fi network
from a QR code or a printed label, save it after a spoken yes, switch to a
saved network with a fallback, and report each step. It adds the `wifi` tool,
offered by GPT-Live only, and the `zxing-cpp` dependency. An independent
review's defects were fixed. The full suite passed 2,689 tests with 31 skips.
The install was checked; no network has been saved or switched on the robot.
See D-064 and `WIFI-1490-LEARN`.

**1.48.0 installed on Wireless, 2026-12-24.** Away mode plays NAS videos on a
Chromecast beside Reachy, through Tailscale and without Home Assistant. The
exclusive SMB open is fixed. The full suite passed 2,365 tests with 31 skips.
The robot is on the tailnet with a direct path to the NAS, and both away
settings are in place. Ranges of two clips read correctly over the LAN and over
Tailscale. The NAS route served 40 of 40 sampled clips. The disk went from 93% to 64% full. See D-063 and `AWAY-1480-CAST`.

**1.47.1 installed on Wireless, 2026-12-22.** In Group the name can go
anywhere in a request. GPT-Live decides whether a mention is a request.
Solo still needs no name. The full suite passed 2,602 tests with 31 skips.
See D-062 and [the synthetic trials](docs/live-tests.md).

### 1.47.0, 22 December

**1.47.0 installed on Wireless, 2026-12-22.** Solo starts each visit and lets
GPT-Live use tools without a name. Anyone can say STOP. Group still requires a
name each time. D-061 supersedes D-060 for Solo commands. See [the current
controls](docs/live.md) and [verification](docs/live-tests.md). Synthetic
speech reached the Solo tools and local STOP. Group still misses some names.

### 1.46.1, 21 December

The [shared voice guide](.agents/skills/reachy-companion-voice/SKILL.md) and
`tests/test_live_tool_context.py` cover the assembled Live session, including
delegation and the cost of unused context. See D-059.

**1.46.1 installed on Wireless, 2026-12-21.** Check a named NAS listing,
then sleep. See [the command checks](docs/live-tests.md) and D-060.

### 1.46.0, 21 December

The robot wakes in Solo.
Say 「瑞奇，切到多人聊天模式」 for Group until the next visit.
When idle, Live can acknowledge a greeting in its own words. In Solo, it
handles conversation and live video without a name. Tools and cancellation
still need a fresh name. The installed build passed a switch between modes,
a paused name and question, a bystander's aside during a count and a
same-speaker correction. Short speech and speaker attribution remain imperfect.
Speech leveling reduced the difference between two test clips from 3.60
to 1.33 dB. See [evidence](docs/live-tests.md), [controls](docs/live.md)
and D-058.

### 1.45.0, 21 December

Restored the once-per-visit spoken greeting, the conversational persona,
bounded memory recall, shorter tool descriptions and peak-safe speech gain.
See D-057 and the [character audit](docs/plans/2026-12-21-reachy-character-rca.md).

### 1.44.0, 21 December

Continuous camera sharing is
enabled in every mode during awake, unmuted Live visits. Five idle minutes
trigger sleep. Both visual questions matched on-device brightness checks.
See [test results](docs/live-tests.md), [controls](docs/live.md) and D-056.

### 1.43.0, 21 December

Every Live mode requires a new direct name. Accepted media work continues through room speech.
Two real NAS clips, named transport controls and one generated picture
reached the Streamer. The YouTube ID matched but motion remains unverified.
See [test results](docs/live-tests.md), [controls](docs/live.md) and D-055.

### 20 December release

**1.42.1 installed on Wireless, 2026-12-20.** GPT-Live-1.2 is enabled with
Bailin and the existing robot voice effects. GPT-Live handles overlap and
interruption in every mode. Tool permissions are separate from speech. See [test results](docs/live-tests.md)
and [controls](docs/live.md). Reachy now targets the new Google TV Streamer.
A silent MP4 served from Reachy advanced across pause and resume, then
stopped. The YouTube app loaded the correct ID but reported buffering
at zero. The old Chromecast HD was unavailable.

### Previous release

**v1.40.1 INSTALLED (2026-11-22 11:08 UTC, wheel `0be6d492`); Reachy asleep
(go_to_sleep by voice, app stopped), TV off.** Fix-only, from the operator's
first check of 1.40.0 (10:43–10:51 UTC, 多人).
- **What the check showed.** A name over the greeting stopped it 1.0 s after
  the onset; a name over a later reply stopped that too. Every `utterance:`
  line had its first text about 1 s after the onset.
- **What broke.** The operator said the name, paused 0.5 s and began a 14 s
  request. N3's 4 s cap answered the bare name mid-request, and Reachy talked
  over the rest for 10 s.
- **The fix.** `REALTIME_HOLDOFF_MAX_DEFER_MS` defaults to 15000. One
  continuation is the bound; the cap ends a continuation that never closes.
- **Live:** fresh session, a named question answered through the time tool;
  sleep by voice; no wedge. Suite 2311 / 31.
- **Open:** the same check again on this build. Not yet run by anyone: a call
  while other people are talking.

**v1.40.0 INSTALLED (2026-11-22 09:21 UTC, wheel `3624c233`); Reachy asleep
(go_to_sleep by voice, app stopped), TV off.** The name-call plan's N1–N4, on
the operator's go (D-050).
- **The name is read mid-sentence.** Transcriber `gpt-live-transcribe`. Bench
  on this wheel: +0.52 s after the name inside an 8 s sentence (1.39.0:
  +8.51 s).
- **A called name is answered while the room talks.** 多人 and 紀錄模式 hold
  an answer for one continuation, 4 s at most
  (`REALTIME_HOLDOFF_MAX_DEFER_MS`). The 18 s and 10 s sequences of
  2026-11-21 are unit tests.
- **The follow-up window starts when Reachy stops talking.**
- **The journal times every utterance** (`utterance:` lines; a local-VAD line
  for speech over a reply the server missed).
- **Live:** named turn and unnamed follow-up answered; mic open, Reachy said
  its name about five times in a reply and in two greetings, no
  self-interruption. No wedge in 3 app stops. Suite 2309 / 31.
- **Open:** N5, a person calling over a reply. Nothing here has seen that yet.

**v1.39.0 INSTALLED (2026-11-22 08:23 UTC, wheel `4cd12177`); Reachy asleep
(go_to_sleep by voice, app stopped), TV off.** Operator asks of 2026-11-22.
- **Full model (D-049).** The default is `gpt-realtime-2.1`; mini is one
  `REALTIME_MODEL` line away. OpenAI has no alias that follows the newest
  generation: bare `gpt-realtime` is the deprecated 2025 model.
  Live: journal `model gpt-realtime-2.1`; time, camera, chat and sleep worked;
  prefix 6291. Replay 11/12 cases (our-trip 3/3); the good-news dance stays
  silent 0/3, as kept.
- **Calling 「瑞奇」: RCA and plan, nothing built**
  (`docs/plans/2026-11-22-name-call-rca-plan.md`). From the 2026-11-21
  session (the only one since 11-10):
  - five name calls, all accepted, answered 18 s and about 10 s late: any new
    speech onset restarts the 700 ms hold-off, with no bound;
  - no call landed over a reply, so stop-while-talking is still unobserved;
  - bench: the name reaches the app +0.79 s after 「瑞奇」+pause, +8.51 s when
    the caller keeps talking (`gpt-transcribe` starts after the commit);
    `gpt-live-transcribe` gives +0.46 s mid-sentence, in the same session.
- **Robot:** no wedge in 2 app stops. Suite 2287 / 31. Daemon v1.13.0.

**Docs and harness (2026-11-01, D-048):** `docs/PRD.md` is now a concise
statement of what Reachy can do (1,492 words; the original is at `bb0291f`).
`CLAUDE.md`, the three project skills and the memory files were compacted
against the Opus 5.5 guidance. No code changed, and the robot is untouched.

**v1.38.0 INSTALLED (2026-11-01 07:11 UTC, wheel `60232618`); Reachy asleep
(app stopped), TV off.** Operator rulings on the two open calls (D-047).
- **A miss asks before YouTube.** The miss carries the question (`ask_user`),
  and `youtube` refuses until the user speaks. Live 「放冰島的影片」: asked 3/4
  (1.37.0: 1/3), YouTube unasked 0/4 (1/3), no offer 1/4. After 「好啊」,
  YouTube played.
- **Time and date:** Pollen's bundled time tool is the 20th tool. Live: time
  3/3, date 2/2, news → search 1/1. Its call takes about 3 s (6 s during the
  wake face check). Prefix 6291 (6092).
- **Robot:** no wedge in 9 app stops. Wi-Fi watchdog verified on a real drop:
  down 07:33:41Z, reconnected by the watchdog 07:36:06Z. Suite 2287 / 31.

**v1.37.0 INSTALLED (2026-11-01 00:52 UTC, wheel `11fca7fc`); Reachy asleep
(go_to_sleep by voice, app stopped), TV off.** Operator rulings on D-045 (D-046).
- **A trip or place video plays from the 影片庫 first.** Live: our-trip 3/3
  (1.36.7: 0/3), 「放波士頓的影片」 3/4 (1 went to YouTube), MV → youtube 1/1.
  After a miss, the YouTube offer is uneven: asked 1/3, played unasked 1/3,
  no offer 1/3 (`VIDEO-MISS-FOLLOWUP`).
- **Kept by the operator:** reply rail 4096; the silent dance for good news.
- **Harness:** `deploy.sh` (one-command install, used for this deploy);
  `live_case.sh` redacts its output; the deploy skill went from 431 to 216
  lines.
- **Records:** progress.md and feature_list.json dropped verified, retired and
  superseded rows (41 removed; full text at `0f67ce8`). `VOICE-SLEEP-QUIESCE`
  verified live from this session's sleep.
- **Robot:** two app-stop wedges, each cleared by one daemon restart (00:56:17Z,
  01:03:11Z; `DAEMON-STOP-WEDGE`). Power clean (throttled=0x0). Suite 2283 / 31.

**v1.36.7 INSTALLED (2026-10-31 15:06 UTC, wheel `3dc93b1b`); Reachy asleep
(go_to_sleep by voice, app stopped), TV off.** A journey check, then fixes (D-045).
- **Journey on 1.36.3, one session:** wake, Chinese chat, dance, camera (dark
  room, honest), web search with preamble, TV on (read back), NAS Boston on the
  TV in about 2 s, pause, stop with bookmark, a story cut off by a song request
  (text barge), music stop. All demo paths worked.
- **Fixed:** the reply rail is 4096 (900 cut the news and the story mid-word;
  on 1.36.7 both completed live); smbprotocol no longer logs the NAS address
  and username (0 lines per wake, 33 before).
- **Measured, at mini's ceiling:** 「放我們去波士頓旅行的影片」 still asks for the
  source live 0/3 (replay 12/24 from 0/4); the dance for good news stays
  silent 3/4. Both shape changes are the operator's call (feature_list
  `VIDEO-OUR-TRIP-SOURCE`, `DANCE-SPEAKS-ON-GOOD-NEWS`).
- **Harness:** `live_case.sh` shows `status=incomplete` and WARNING/ERROR
  lines; `qa_replay.py --override` measures a wording before it ships.
- **Records:** suite 2283 / 31; daemon v1.13.0, no wedge, no restart; NAS
  transcode log clean (09:22 run, done 2737, failed 0); watchdog up, 0 actions.


## Wake-up / power diagnosis (2026-08-27)

- "Hard to wake" was the robot being off: the 08-25 and 08-26 boots ended on
  `hwmon: Undervoltage detected!` (5 V rail sag, not the GPIO23 path).
- Habit: look at the power LED first. Dark means a power event, not software.
- Live check: `vcgencmd get_throttled` (0x0 at idle; re-read after a loud
  motors + speaker session).
- Next time, tell a death at plug-in (battery/DC switchover) from a later death
  while plugged in (then swap in a known-good 5 V / 5 A USB-C PSU and a short
  cable). Report upstream once the pattern repeats.

## Next action

Install 1.52.1 on the owner's word (D-071). Run the `LIVE-1520-*` sentences with the owner and read that visit's
tool lines afterwards (D-070). Ask whether to upgrade yt-dlp and add a
JavaScript runtime on the robot.

Run `WIFI-1490-LEARN` with a phone hotspot when the owner asks: QR code, printed label, a refusal, a switch that works and one that
fails. Check the robot-only items D-064 lists.

Finish `AWAY-1480-CAST` with a clip at home and one on the phone hotspot. If
home clips end when Reachy sleeps, check `HANOVA_NAS_HTTP_BASE` answers first.

Check `LIVE-1471-ADDRESS` with a middle and trailing name in Group, then a
third-person mention. Include a trailing-name STOP during real playback.

Validate `LIVE-1470-DIRECT` with real speakers. Ask directly for a library list,
pause, resume and sleep in Solo. During playback have a second speaker say STOP.
Repeat in Group, first without a name and then with one. Check the latest visit with
`python3 .agents/skills/reachy-mini-status/scripts/status.py --last-live`.

Use `LIVE-1460-SOLO` to check the actual microphone and speaker in the room.
Test both English name greetings, a paused question, a short name-free video
follow-up in Solo and the difference between a caller correction and an aside.
Compare volume from the usual seat. The owner chose Solo at startup.

Run the remaining Live room checks with an idle, connected Cast receiver.
Verify the exact video and its progress, pause, resume, stop and NAS skip.
Retest interruptions by a real speaker during a reply and after a name pause.
See `LIVE-1412-ROOM` in the feature list.

### Prior Realtime checks

1. **Operator, about five minutes in 多人 (the plan's N5):** over a long reply
   say 「瑞奇」 and wait; say 「瑞奇，停一下，我想問你…」 in one breath; talk to
   someone else without the name; and call 「瑞奇」 while others are talking.
   Then the next session reads the `utterance:` and `turn hold-off:` lines.
2. **Operator, in normal use:** the full model over a real conversation; what
   one hour of `gpt-live-transcribe` bills; the W3 check with real speech
   (`VIDEO-QUIET-GATE`).
3. **Still owed from 2026-11-01:** read `~/HomeAssistant/state/nas-transcode.log`
   for the first `place_zh` run, then `watchdog_cron.sh status`.
4. **Known, not fixed:** `JOURNEY-2026-10-31-NOTES` and the 1.36.x list (see
   Known defects).

## Pending verification (operator)

Everything below is on the robot (v1.36.7). Each row's probe is in its
`verification` field in `feature_list.json`; what is missing is a person in the
room or real speech.

- **PRD demos:** `DEMO-1`–`DEMO-5` in one in-room run of
  `docs/five-demo-checklist.md`. `US-02` (head follows a face from boot),
  `US-09`, `DAEMON-UPGRADE-LATEST`, `UPSTREAM-REFRESH-2026-10` and
  `MCP-RESULT-TRIM` ride the same run.
- **Group mode and video:** `VOICE-NAME-ONLY-DEFAULT`, `VIDEO-QUIET-GATE`,
  `GROUP-BARGE-BY-NAME`: room talk gets no reply and does not cut Reachy off,
  「瑞奇，…」 does; count denied vs answered turns after a real multi-person
  conversation.
- **Modes:** `MODE-ONE-ON-ONE`, `MODE-GROUP-SWITCH`, `MODE-RECORD`,
  `VOICE-NO-DOUBLE-ANSWER`: voice switches both ways, unaddressed answering in
  一對一, the 紀錄模式 summary, no second answer after a talk-over.
- **Interruption in 一對一:** `VOICE-SOLO-BARGE`, `VOICE-LATE-INTERRUPT`,
  `VOICE-INTERRUPT-CONTEXT`, `VOICE-TRUNCATE`: a plain-sentence cut, a 「嗯」
  rollback, then 「你剛剛講到哪」 answered from the heard part only.
- **Turn timing and speech:** `VOICE-PATIENCE`, `VOICE-TURN-FRAGMENTS`,
  `VOICE-BREVITY`, `VOICE-SLOW-PREAMBLE`, `VOICE-WAIT-FOR-USER`,
  `LOCAL-VAD-LISTENING`, `LATENCY-TELEMETRY`: mid-sentence pauses, fragments,
  reply length, lead-ins only before slow work, silence for TV or side talk,
  antennas on the first syllable, one long session for the latency curve.
- **A/B trials:** `VOICE-SEMANTIC-VAD-AB`, `VOICE-NOISE-REDUCTION-AB`.
  `VOICE-MINI-MODEL` closed on 2026-11-22: the full model is the default
  (D-049).
- **Faces and greetings:** `FACE-ROUTING`, `FACE-WAKE-EXTENDED`,
  `FACE-CROSS-SESSION`, `FACE-MULTI-SAMPLE`, `PERSON-GREET-KNOWN`,
  `PERSON-GREET-STRANGER`, `PERSON-GREET-EMPTY`, `ENROLL-STILL`,
  `ENROLL-SNAPSHOT`.
- **Person memory and the Mac backend:** `PERSON-MEMORY-AUTO`,
  `MEMORY-LAST-CHAT`, `MEMORY-OPEN-LOOPS`; `BACKEND-PUSH-LIVE` (needs two real
  photos), `BACKEND-IMPORT`, `BACKEND-CONSOLIDATE`.
- **Sleep:** `SLEEP-CLEAN-STOP`. The voice path already ran clean once
  (2026-09-02 14:37 robot time); the row's state was not updated.
- **Blocked:** `HANOVA-EMAIL` (needs a dictated real address and a
  two-paragraph body read back verbatim).
- **Probes left:** `VOICE-LOOK-AROUND` (「看右邊」, 「抬頭」 with the journal
  open). `VOICE-SLEEP-QUIESCE` and `WIFI-WATCHDOG` (a real Wi-Fi drop,
  reconnected by the watchdog in about 2.5 min) were verified on 2026-11-01.
- **Other:** `NAS-PLAY-REQUIRES-SELECTOR` (confirm a live refusal when one
  happens; the actions its error names were renamed in 1.29.0); `US-07`
  (Notion over MCP, planned).
- **Optional leftovers on rows removed as verified (see `0f67ce8`):** music
  duck/resume under real speech; the off-LAN and broken-token wake rows for the
  cast family.

## Known defects / open edges

- `VIDEO-MISS-FOLLOWUP` (verified on 1.38.0): a miss still ends with no YouTube
  offer 1/4. YouTube unasked is held in code.
- `DANCE-SPEAKS-ON-GOOD-NEWS`: the good-news dance is silent 3/4. Left as is
  (operator, 2026-11-01).
- `EMOTION-WITHOUT-SPEECH`: `play_emotion` plays with no words (3/4 on
  1.30.0/1.31.0). Candidate: `needs_response=True`, A/B on the robot, watching
  for double speech.
- `TV-AUDIO-PHANTOM-TURNS`: TV sound was taken as a user turn twice on
  2026-10-29. Diagnose the VAD/echo path first; `VIDEO-QUIET-GATE` (unit only)
  covers videos Reachy started.
- `DAEMON-STOP-WEDGE`: an official app stop can leave the daemon's app manager
  in `stopping` until a service restart. Standing authorization to restart and
  record it (D-038); not reported upstream.
- `JOURNEY-2026-10-31-NOTES`: small speech slips from the 10-31 journey (news
  named portals, a mid-session TV-on with no lead-in, greeting slips, a spoken
  「（微笑）」, a benign sleep stop-timeout warning). Fix only what recurs.
- 1.36.x, no row: a mood request for speaker music finds no track (the error
  asks for a title); occasional simplified characters (no reliable prompt fix,
  D-044); 「暫停」 taken as `stop` about 1 in 3 (the bookmark absorbs it).
- Left open on rows removed as verified: `home_control` has no rule for states
  that are not on/off (scene, script, cover, lock), and the ignore case with a
  light switched off at the wall is unstaged (D-040); 「我們在哪裡」 during a
  home clip picked the camera 1/4 (D-043).
- `DEMO-1`: the `/rpc` interrupt (UI stop button) flushes playback but sends no
  `response.cancel`; voice barge-in is separate. `console.py` still only
  flushes (read 2026-11-01).
- `DEMO-4`: in the 2026-08 T11 run, 4.5 s of 16.8 s to the spoken answer was
  per-call MCP session setup. Session reuse is deferred; not re-measured since
  the MCP v2 client (D-036).
- Conversation mode does not survive a settings or backend restart (D-029 §6):
  it falls back to the boot mode, so 紀錄模式 stops recording silently.
- Boot greeting (D-025 accepted edge): a `too_far` or `multiple_faces` boot
  speaks the stranger line, then the named greeting late. The operator dislikes
  the generic-first feel; design judgement pending.
- Solo interruption residuals (D-032): a cough held past 1600 ms commits as
  speech (`confirmed by sustained speech` with no transcript; knob
  `REALTIME_BARGE_CONFIRM_MS`); a transcript later than the 2 s rollback gives
  a short resume-then-cut.
- Accepted by design (D-028): truncate positions are approximate (up to ~1.3 s
  over-cut per barge); late-interrupt eligibility outlives `response.done`; the
  boot-gate release can exceed `REALTIME_BOOT_GATE_TIMEOUT_S` by the drain cap.
- Engagement memory (D-027): only a voice `go_to_sleep` writes the last-chat
  fact; multi-person visits get topic-level summaries; cross-person facts
  surface one-sided; `consolidate.run` relies on the CLI's probe guard for
  exclusive store access.
- `reachy_companion.config` runs `load_dotenv(override=True)` at import, so
  backend and CLI code must never import a robot module that reaches it.
- Backend sync holes: a Mac person with ≥ 20 facts always projects 20, so their
  robot-side forgets never import back; face removals are not modelled;
  re-enrollment adds a second snapshot tile.
- The official conversation app installed beside ours needs a dashboard update
  before its own MCP tools work under mcp 2 (D-036).
- Accepted (D-014): unauthenticated console and `/rpc` on port 7860; the Mac
  backend (8710) is tailnet-bound by operator authorization.
- GPIO23 EMI spurious-shutdown risk (upstream `reachy_mini#1109`) in heavy
  restart cycles; do not mask the service.
- Upstream report candidates, none filed: the daemon stop wedge, `/rpc` say off
  the conversation loop (D-037), error results cut to the error string (1.29.1).

## History digest

- **2026-08-16** — scaffold → OpenAI realtime handler on `gpt-realtime-2.1`,
  Chinese locked profile (D-001…D-008).
- **2026-08-17/18** — first deploys (D-009), VoiceFX (D-010), WSOLA pitch
  (D-011), memory tools (D-012), face memory (D-013).
- **2026-08-19** — adversarial audit, six fixes (`a5f682d`), D-014 rulings;
  D-015 face-pipeline tuning deployed.
- **2026-08-20** — D-016 instance persona; D-017 VoiceFX comb/soft-knee.
- **2026-08-21/22** — D-018 HomeAssistant-Nova port (39 tools), latency work,
  D-019 static tool array, D-020 handoff disclosure.
- **2026-08-23** — persona v2, coral V13 voice baked in (D-021), persistent
  journald.
- **2026-08-24** — music fixes; `expect`-wrapper verdict; GPIO23 EMI trace;
  D-022 TV cast churn; multi-person hardening T1–T3.
- **2026-08-25** — voice-robustness round, **D-023**.
- **2026-08-27** — **thirteenth install** (`b4e154f`) live-verified (boot
  gate, `gpt-transcribe`, 41 tools, 1319/31); undervoltage power diagnosis;
  face-recognition RCA + fix wave **D-024**; **fourteenth install**
  (`ae62756`) live-verified same day (identity routing, extended wake window
  ran 7 rounds, 2 faces survived restore, 1351/30) — robot left app-stopped
  with the stop API's spurious `Motor communication error`.
- **2026-08-28** — person-memory + Mac backend wave, 14 tasks, **D-025**
  (1414/30 + 159); merge + enrollment-snapshots addendum, **D-026** (1449/30
  + 215); backend live on the tailnet, first real use (Linna enrolled by
  photo, merged with the misheard voice record, pushed); **fifteenth
  install** deployed (`ad5fe3e`, extended manifest, 4 faces + 4 people
  survived) — first boot blocked by the daemon app-state wedge, operator
  rebooting; boot verification owed next session.
- **2026-08-29/31** — fifteenth install verified; installs 16–19 (v1.17.0,
  v1.19.0) ship **D-027** engagement memory, **D-028** name-gated barge-in,
  truncate and patience, **D-029** three modes, an answer gate, 41 → 22 tools.
- **2026-09-01/05** — **D-030** LLM-first instructing (v1.20.0); **D-031**
  hold-off, lead-ins, clean sleep stop (v1.21.0, v1.22.0); boot to 一對一;
  **D-032** any real sentence stops a solo reply (v1.23.0).
- **2026-09-06 → 10-27** — no sessions; the robot lost Wi-Fi around 10-21.
- **2026-10-28** — **D-033** upstream refresh (v1.24.0) and daemon v1.13.0 via
  the official updater; **D-034** Wi-Fi watchdog, **D-035** instance dir (1.25.0).
- **2026-10-29** — **D-036** MCP v2 (v1.26.0); **D-037** NAS search for loose
  Chinese, `/rpc` fix (1.27.x); **D-038** media tools by source (1.28.x).
- **2026-10-30** — `nas` one-call play (1.29.x); **D-039** mini diet: 19 tools,
  no toolboxes, prefix 9.9k → 5.8k (1.30.0, 1.31.0); **D-040** read-back (1.31.x).
- **2026-10-31** — boot to 多人 (1.32.0); **D-041** NAS index self-refresh
  (1.33.0); **D-042** 「停」 stops the TV (1.34.0); **D-043** slips replayed
  (1.35.0); **D-044** pause, video gate, barge by name (1.36.0–1.36.3);
  **D-045** reply rail 4096, quiet SMB log (1.36.4–1.36.7).
