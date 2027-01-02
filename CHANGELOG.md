# Changelog

Reachy Companion versions map to on-robot installs: the minor number is the
install that shipped the release (`1.17.0` = the seventeenth install), patch
numbers are fix-only redeploys. Versions before 1.17.0 were assigned
retroactively — the wheel said `1.0.0` for the first sixteen installs — and
their entries below are compact summaries reconstructed from `progress.md`
and `DECISIONS.md` (D-numbers cite the design records). There is no `1.18.0`:
the eighteenth install was a metadata-only redeploy that re-shipped the
`1.17.0` wheel, so it carried no release of its own.

## [1.54.2] — 2027-01-02 · Three faults from a day's log

- A photo no longer fails with "no frame" now and then: the camera is asked again for up to 0.8 s. Two of ten did on 2027-01-02, and one was the photo of a photo-and-upload.
- 「停」 and 「暫停」 for a song on Reachy's speaker answer at once. Before, away from home, Reachy waited 7 s for a TV nobody had mentioned and then reported a problem.
- A tool call refused before it runs now says which rule refused it in the log. Nothing Reachy is told or says changes.

## [1.54.1] — 2027-01-02 · YouTube on the Samsung TV, after the first real casts

- With YouTube open on the TV, a video Reachy finds now starts there. 1.54.0 waited for an answer this TV never gives, and named the video in a way the TV did not read, so it played something else.
- With YouTube closed, the TV asks on its screen whether to allow the connection. Reachy waits for that, and if nobody chooses Allow it says what to press instead of reporting a fault.
- Right after connecting, a playing video is no longer read as nothing playing.

## [1.54.0] — 2027-01-02 · What Reachy is asked to remember it keeps, and YouTube on a Samsung TV (installed 2027-01-02)

- A fact you ask Reachy to remember is marked as yours. It stays when older facts have to go, only 「把…忘掉」 removes it, and the next visit starts with it.
- 「下禮拜三要去看牙醫」 is saved with the day it was said.
- A fact saved while Reachy recognizes someone is also kept where every visit starts, under that person's name. Before, it was out of reach until the face was recognized again.
- Going to sleep catches anything Reachy was asked to remember and did not save.
- Away from home Reachy can put a YouTube video on a smart TV that is not a Chromecast, such as a Samsung, and pause, resume and stop it. Family videos and pictures still need a Chromecast or Google TV.

## [1.53.0] — 2027-01-01 · Reachy remembers between visits, and a sleep request is not left undone (installed 2027-01-02)

- Reachy starts each visit knowing what it has been told and what the last visits were about, and can answer from that at once.
- Going to sleep now writes down the visit: a short note, lasting facts people shared, and corrections. Before, nothing was written unless a face had been recognized, a visit in Solo was never recorded, and the model that wrote the note had been retired, so every note failed.
- Asking about something older finds it by similar wording. Before, only an exact phrase matched.
- 「去睡覺」 that Reachy's helper answered without acting on is now carried out by the app itself, with a goodbye.
- Record mode's summary works again: it used the same retired model.

## [1.52.1] — 2027-01-01 · The same skills in shorter prompt text

- The text Reachy's session carries for the restored skills is about a third shorter, after OpenAI's GPT-Live prompting guide: each rule is said once.
- Reachy's own prompt now names face remembering, email and Drive as things to hand off, and checks 「你認得我嗎」 with the face tool before answering.
- A scripted caller (`scripts/live_voice_trial.py`) speaks test sentences into a real session on the robot and shows which tool each one reaches.

## [1.52.0] — 2027-01-01 · Music from YouTube on Reachy's own speaker, and faces, looking, email and Drive work again

- A song can be found again. A YouTube setting on the robot had gone stale and made every song search fail; the app now tries once more without it.
- 「用你的喇叭播 YouTube 的…」 plays the sound on Reachy's speaker. Before, the word YouTube sent the request to the TV, which fails away from home, and the music request behind it was refused.
- When the TV does not start a video, Reachy offers to play the sound itself.
- 「你認得我嗎」 and 「記住我的臉」 work again. Both were unreachable while the camera streams, which is the whole visit.
- Asking Reachy to look no longer fails when it acts before the caption of the request arrives.
- Sending an email, and uploading to or trashing in Google Drive, are back. Each reads the action back and waits for a yes in the next sentence.

## [1.51.1] — 2027-01-01 · Reachy can hold a conversation again

- 1.51.0 could not start a conversation on the robot at all. Reading one value from the media stack destroyed the object the connection needed. That read is gone.
- The size limit for a picture is now the 64 KiB the robot really sends, whatever the other end allows.
- `python -m reachy_companion.live.probe` opens one silent test session on the robot, so an install can be checked without waking anyone.

## [1.51.0] — 2027-01-01 · Reachy no longer goes silent after a look, and GPT-Live decides when to speak

- Asking Reachy to look somewhere no longer leaves it silent for the rest of the visit. The picture is made small enough for the connection before it is sent.
- When a result cannot be sent, Reachy says so and carries on instead of hanging.
- GPT-Live decides when to speak and when to listen. The timed reply windows no longer gate the speaker; sleep, a spoken stop and Record mode still do. `LIVE_MODEL_DECIDES_SPEECH=false` brings the windows back.
- The log says when speech was withheld and why, and how large an event the connection takes.

## [1.50.2] — 2026-12-31 · A stop stays stopped, and the settings page over Tailscale

- After 「停」 or 「安靜」 the rest of the stopped answer is no longer heard when someone speaks next. Reachy drops it until the model has gone quiet, and tells the model to leave the answer there.
- The settings page works from a browser on a Tailscale address. `SETTINGS_ALLOW_TAILNET=false` closes it again. The daemon's own page is not changed.

## [1.50.1] — 2026-12-31 · Review fixes

- An interrupted action stays in doubt for the whole request that hears about it; asking again afterwards runs it.
- Forgetting or clearing a memory, a person or a face also erases the set-aside copy of a damaged file.
- A store damaged at the byte level is set aside too.
- The sleep sound plays once when another app's move was in the way.

## [1.50.0] — 2026-12-31 · Daemon 1.16.0 and the audit fixes

- The robot's daemon and SDK are at 1.16.0. Going to sleep and waking up wait for a move another app started instead of failing.
- A command that already ran, such as pause or a lamp, is no longer refused later in the same visit.
- The operator's "say" is heard again on Live.
- One failed move no longer freezes the body for the rest of the visit, and the antennas leave the listening pose when a session drops.
- Less work per word of speech: the voice effect costs about half, and Home Assistant and media calls no longer stall the app for about 28 ms each on the robot.
- A camera still no longer pauses speech while it is taken.
- A spoken Wi-Fi password that is refused is also kept out of the visit transcript.
- Settings files are written whole, and a damaged memory, people or face file is kept as `.bad` instead of being overwritten.
- Needs daemon 1.16.0 or newer.

## [1.49.1] — 2026-12-31 · Speech that does not break apart

- Reachy's Live voice no longer cuts out and restarts when the robot is busy. Speech starts with a 160 ms cushion, so short stalls are not heard.
- Speech that arrives late is played late instead of being dropped.
- Each conversation logs one line of audio health counts.
- `LIVE_PLAYOUT_CUSHION_MS` sets the cushion; 0 turns it off.

## [1.49.0] — 2026-12-30 · Wi-Fi from the camera

- Show Reachy a Wi-Fi QR code or a printed network name and password and ask it to remember the network. It takes five photos, uses the sharpest and says what it found.
- A QR code is read on the robot. A printed password is read from the photo and spelled back. Nothing is saved before a yes.
- Saving keeps the current connection. Reachy joins the new network when it is in range and the current one is not, also after a restart.
- Ask Reachy to switch to a saved network. It goes back to the previous one if the new one fails or has no internet, then says how it went.
- Ask which network Reachy is on and which ones it knows.
- GPT-Live only. The Realtime fallback does not offer it.
- New dependency: `zxing-cpp`.

## [1.48.0] — 2026-12-24 · Family videos away from home

- On another network, find and play NAS videos through Tailscale on a Chromecast that shares Reachy's Wi-Fi. Pause, resume, stop, skip, YouTube and pictures use the same TV. Set `HANOVA_AWAY_NAS_HOST` to turn it on.
- Ask which TV when several are nearby. Never send a family video to one picked by chance.
- Recognize another house that uses the same address range by its router (`HANOVA_HOME_GATEWAYS`).
- Let a TV overlap its requests for one clip. The NAS file was opened exclusively and the second request was refused.

## [1.47.1] — 2026-12-22 · Flexible name placement

- In Group, say Reachy’s name anywhere in the request. GPT-Live decides whether someone is talking to Reachy or about it.
- Keep the words before and after the name. Handle “Stop, Richie!” locally, including when captions split the phrase or add spaces. Leave other cancellation wording to GPT-Live.
- Solo continues to accept requests without a name.

## [1.47.0] — 2026-12-22 · Direct commands in Solo

- Let GPT-Live use tools without a wake word in Solo, including during playback and short follow-ups. Anyone can say “STOP” to interrupt Reachy and stop active playback or work.
- Keep the name requirement for each Group request and the existing quiet Record controls. Preserve explicit capture and source-switch permissions.
- Accept a Solo delegation before a late caption and bind both to one turn. Keep an early spoken goodbye through sleep shutdown.

## [1.46.1] — 2026-12-21 · Spoken commands and sleep

- Keep actions name-protected. In Solo, explain how to repeat a request when the name is missing. Expire unused permission after a completed answer when a new speaker starts.
- Keep a goodbye that starts before the tool result. Allow four seconds for silent responses and up to ten for actual speech to drain before the usual sleep sequence.
- Separate library inquiries from playback suggestions. Record command outcomes and timing without saving conversation text.

## [1.46.0] — 2026-12-21 · Solo conversation and more consistent speech

- Start the household robot in Solo. Let GPT-Live answer conversation and shared-video questions without a wake word. Keep direct names for Group requests, tools, playback and cancellation.
- When idle, answer a direct greeting in Reachy's own words. Let the caller finish if they continue. Keep accepted work running through unrelated speech.
- Smooth loudness differences with a speech leveler before the peak limiter. Preserve the existing voice effects, mixer and startup sounds.
- Count speech, caption, address and playback events without logging conversation text. See the [conversation audit](docs/live-tests.md).

## [1.45.0] — 2026-12-21 · Live conversation and wake greeting

- Restore a playful, generic wake greeting once per visit. Keep the fresh-name rule for every request and leave face recognition out of startup.
- Keep long questions and short pauses from losing replies. Prompt for direct answers, personality and conversational callbacks. Load relevant saved facts on request and shorten backend tool descriptions.
- Add 3 dB of Live speech gain with peak limiting when VoiceFX is enabled. Keep the system mixer and wake and sleep effects unchanged.

## [1.44.0] — 2026-12-21 · Camera while awake

- Enable continuous video on the household robot in all Live modes. Preserve five-minute idle sleep and the name requirement for replies.
- Show live transmission status in settings. Pause video for the visit by voice or settings. Mute suspends video. Other installs retain manual solo sharing by default.

## [1.43.0] — 2026-12-21 · Named requests in shared rooms

- Require fresh direct address for Live replies and tools in every mode. Handle named stops locally. Recheck missed short transport controls during activity with optional GPT-Live-Transcribe.
- Keep accepted media jobs alive across conversation, serialize launches and report completion independently. A new question can ask for progress.
- Verify exact receiver identity and playback state for NAS and YouTube, and image identity for stills. Use GPT Image 2.6 Sunburst for drawings. Keep the existing robot voice effects.

## [1.42.1] — 2026-12-20 · Speaker idle detection

- Ignore the persistent one-bit decoder residue observed after Live speech when tracking speaker activity. Preserve quiet acknowledgements, consonant lead-in and effect tails.

## [1.42.0] — 2026-12-20 · Native GPT-Live turn-taking

- Give GPT-Live control over interruptions, overlapping speech and short acknowledgements in every mode. Local transcript checks still protect tools and visit memory. Stop-sharing requests revoke the camera locally.
- Route replies through the existing on-robot VoiceFX preset. Allow immediate playback after an operator clear. Keep the same tool definitions and mode restrictions as 1.41.2.

## [1.41.2] — 2026-12-20 · Interruptions and offline TVs

- Yield to an active caller's explicit correction in Mandarin or English.
- End the playback check early for a Cast receiver Home Assistant has reported unavailable for at least a minute. Preserve the normal cold-start window for a reachable TV or a recent disconnect.

## [1.41.1] — 2026-12-20 · Conversation and media compatibility

- Tuned conversational instructions, joined delayed transcript fragments and switched the Live time tool to the robot clock.
- Kept playback confirmations audible, checked for natural TV endings and added pause and resume controls during playback. An archive miss requires fresh caller agreement before trying YouTube.
- Used metadata-only YouTube search for casting, independent of downloadable formats. The music download path retains format selection.

## [1.41.0] — 2026-12-20 · GPT-Live on Reachy Mini Wireless

- Enabled GPT-Live-1.2 on the household robot. The SDK microphone and speaker
  carry a full-duplex WebRTC conversation with local VoiceFX. The original
  Realtime backend remains selectable.
- Added consent-based H.264 video, a local countdown, group and solo switching,
  a voice picker and a loopback-only SSH helper. See [Live controls](docs/live.md).
- Separated the Taiwan Mandarin voice instructions from delegated Responses
  tools. Restricted tools that need verified read-back or enrollment.
- Recovered the stalled Wireless camera reader and closed the Live session
  before tearing down audio callbacks. The shared SDK remains at 1.13.0.

## [1.40.1] — 2026-11-22 · a bare name waits for the caller's own sentence

Fix-only redeploy (wheel sha `0be6d492…`), from the operator's first check of
1.40.0: "it responds quick, but sometimes it talks before I finish".

- **The room's cap is a safety net now: `REALTIME_HOLDOFF_MAX_DEFER_MS`
  defaults to 15000, was 4000.** The journal of the check showed one cause.
  The operator said 「Richie,」 over the greeting (the reply stopped 1.0 s
  after the onset) and began the request 0.5 s later. The 4 s cap answered
  the bare name four seconds into that 14 s sentence, and Reachy talked for
  10 s over the rest of it. Nothing in the audio tells the caller going on
  from the room talking, so the bound that matters is the one continuation;
  the cap only has to end a continuation that never closes.
- The 2026-11-21 sequences are unaffected: both were answered by the
  one-continuation rule, not by the cap.
- Suite 2311 passed, 31 skipped (two new tests replay the sequence above).

## [1.40.0] — 2026-11-22 · a called name is heard mid-sentence and answered while the room talks

Deployed as the forty-eighth install (wheel sha `3624c233…`). Decision D-050;
the RCA and plan are `docs/plans/2026-11-22-name-call-rca-plan.md` (N1–N4, with
the operator's go on N2's cost and N4's wider window).

- **Reachy reads its name while you are still talking.** The input transcriber
  is `gpt-live-transcribe`. Bench against this wheel: the name arrives 0.52 s
  after it is spoken inside 「瑞奇，你先停一下，我想問你…」 (1.39.0: 8.51 s,
  after the whole sentence). It costs $0.017 per minute against $0.0045;
  `REALTIME_TRANSCRIPTION_MODEL=gpt-transcribe` is the way back.
- **In 多人 and 紀錄模式, a called name no longer waits for the room to go
  quiet.** An answer is held for one continuation at most, and never past
  `REALTIME_HOLDOFF_MAX_DEFER_MS` (4000). The two call sequences of
  2026-11-21 that took 18 s and 10 s are unit tests now. 一對一 is unchanged.
- **The follow-up window starts when Reachy stops talking.** The 20 s used to
  run from the accepted turn, so a long reply used them up.
- **The journal times every utterance.** One `utterance:` line per transcript
  (speech length, first text, transcript delay, whether Reachy was audible),
  and a line when the robot's own detector hears speech over a reply that the
  server never reported.
- **Live on the robot:** time and an unnamed follow-up answered; with the mic
  open Reachy said its own name about five times in one reply and in two
  greetings with no self-interruption; sleep by voice; no wedge in 3 stops.
  Suite 2309 / 31.
- **Still to check, with a real voice:** stopping when called over a reply
  (the plan's N5). The test harness mutes the mic, so only a person in the
  room can.

## [1.39.0] — 2026-11-22 · Reachy runs on the full realtime model

Deployed as the forty-seventh install (wheel sha `4cd12177…`). Decision D-049
(operator: switch from mini to the normal model, on an id that stays current).

- **The default model is `gpt-realtime-2.1`,** the full tier (audio $32/$64
  per 1M tokens; mini is $10/$20). `REALTIME_MODEL` still overrides it, and
  the robot's instance `.env` sets none.
- **There is no "latest" alias to follow.** OpenAI's bare `gpt-realtime` is the
  deprecated 2025 model (shutdown 2027-01-20), not a pointer to the newest
  one. `gpt-realtime-2.1` is itself undated; a new generation is a one-line
  `REALTIME_MODEL` change.
- **Live on the robot:** the journal says `model gpt-realtime-2.1`; time,
  camera, a chat turn and sleep by voice all worked; prefix 6291 tokens, as
  before. Text replay of the 12 tool-choice cases: 11 pass at 3/3 or 2/2,
  including `our-trip` 3/3 (mini: 12/24 in replay, 0/3 live on 1.36.7). The
  good-news dance stays silent 0/3, the behavior the operator kept.
- **Not in this build:** the fixes for calling 「瑞奇」. Their RCA and plan are
  in `docs/plans/2026-11-22-name-call-rca-plan.md`.

## [1.38.0] — 2026-11-01 · a miss asks before YouTube; Reachy knows the time and date

Deployed as the forty-sixth install (wheel sha `60232618…`). Decision D-047
(operator rulings on `VIDEO-MISS-FOLLOWUP` and `TIME-OF-DAY-ANSWER`).

- **When the 影片庫 has nothing, Reachy asks before it searches YouTube.** The
  miss result now carries the question in an `ask_user` field, and the error
  points to it first. `youtube` also refuses while the user hasn't spoken
  since the miss, so YouTube can't play unasked. Live, 「放冰島的影片」: asked
  3/4 (1.37.0: 1/3), YouTube unasked 0/4 (1/3), no offer 1/4. After 「好啊」,
  YouTube played.
- **「現在幾點？」 and 「今天幾號？」 get answered.** Pollen's bundled time tool
  (an MCP tool space) is the 20th tool, with the operator's OK. Its text now
  says when to use it, and search hands it the time and the date. Live: time
  3/3, date 2/2, news still goes to search 1/1. The call takes about 3 s
  (6 s while the wake-time face check runs). Prefix 6291 tokens (6092).

## [1.37.0] — 2026-11-01 · a trip video plays from the 影片庫 first

Deployed as the forty-fifth install (wheel sha `11fca7fc…`), with the new
`deploy.sh`. Decision D-046 (operator rulings on D-045's open questions).

- **A video of a place, a trip, a year or an event looks in the family's
  影片庫 first and plays what it finds.** There's no "影片庫 or YouTube?"
  question any more. Live: 「放我們去波士頓旅行的影片」 3/3 (0/3 on 1.36.7);
  「放波士頓的影片」 3/4. A named YouTube or an MV still goes to YouTube.
- **When the 影片庫 has nothing**, the error tells Reachy to say so and ask
  about YouTube. Live, it asked 1/3, played YouTube unasked 1/3, and gave no
  offer 1/3 (`VIDEO-MISS-FOLLOWUP`).
- **Kept as they are, by the operator:** the 4096-token reply rail, and the
  silent dance for good news.
- **Harness:**
  - `deploy.sh` runs the whole app-only install: build, gate, stop, backup,
    two-step install, verify and discovery;
  - `live_case.sh` redacts addresses itself;
  - `device_check.sh` is shorter;
  - `rpc.py` reports an asleep app in one line;
  - `qa_replay.py`'s `no_tool` also checks the follow-up reply;
  - the deploy skill is half its length.

## [1.36.7] — 2026-10-31 · long replies finish, 「我們」 names the source, a quieter journal

Deployed as the forty-fourth install (wheel sha `3dc93b1b…`). 1.36.4 (`a4cb5956…`),
1.36.5 (`6370acfd…`) and 1.36.6 (`e1d16490…`) were the measuring steps of the
same day. Decision D-045.

- **The reply rail is 4096 tokens (about 160 s), up from 900.** A news rundown
  and a requested story were cut mid-word; on 1.36.7 both finished live.
- **「我們」 counts as naming the source.** 「放我們去波士頓旅行的影片」 is meant
  for the family's own videos; a place alone still asks. Replay 12/24 from 0/4,
  but live 0/3: recorded at mini's ceiling.
- **The NAS index refresh no longer logs SMB handshakes** (the NAS address and
  the SMB username were in every wake's journal).
- **The dance description asks for the reply in the same turn.** Kept for a
  measured side effect on the video source choice; the dance itself still
  goes silent 3 times in 4.

## [1.36.3] — 2026-10-31 · a trip asked for by a slightly wrong name still plays

Deployed as the fortieth install (wheel sha `6f821c41…`). Decision D-044.

- **`top_folder` is matched loosely.** Case, spacing and punctuation are
  ignored, and a name that fits two folders matches neither. Live on 1.36.2,
  「換成我們去波士頓的影片」 failed twice: mini copied a folder name that runs the
  year into the place with a space added between them.
- **A `top_folder` that names no folder is searched.** The search uses the
  place or keyword beside it, or the name itself; the several-trips guard
  still applies. Live, `top_folder="England"` had hidden `place="England"`.
- Live rerun of the failed session: England played, the switch to Boston played
  in one call, and 「停」 stopped it.

## [1.36.2] — 2026-10-31 · Reachy says "it's on" sooner

Deployed as the thirty-ninth install (wheel sha `fe5341f2…`). Decision D-044.

- **The cast read-back polls every 0.5 s instead of 2 s.** On an idle
  receiver a NAS clip played 1.1 s after the call, but the 2 s poll held the
  tool until 2.8 s, and with it Reachy's confirmation. Now the tool returns
  within about 0.3 s of the picture. YouTube and picture casts share the poll.

## [1.36.1] — 2026-10-31 · home videos outlive Reachy's sleep

Deployed as the thirty-eighth install (wheel sha `ddbcde53…`). Decision D-044.

- **The NAS serves the clip (W6, live).** The operator set up a QNAP virtual
  host on the cast-copy folder, and the instance `.env` has
  `HANOVA_NAS_HTTP_BASE`. Its root answers 403 with no listing; a clip answers
  a range request with 206.
  - pause, resume, stop and the bookmark resume all ran over the NAS route;
  - a clip kept playing 90 s after Reachy went to sleep (it used to die after
    about 30 s);
  - a clip paused before sleep stayed paused through 60 s of sleep and resumed
    after the next wake.
- **A video resumed after a wake is recorded again.** Waking had forgotten
  the video, so the quiet-while-a-video-plays rule (W3) and the stop bookmark
  were off for it. `resume` now records a video the app has no record of: a
  NAS clip by our URL, a YouTube video by the app, anything else as a plain
  `tv` video (quiet-gated, never bookmarked). Live: `recorded as nas`, and
  the next stop kept its place.
- `device_check.sh sleep | paused-sleep`, and `tv_state.py` prints the port
  the TV fetches from.

## [1.36.0] — 2026-10-31 · pause, quiet while a video plays, group barge by name

Deployed as the thirty-seventh install (wheel sha `c712306b…`). Decision D-044.

- **Pause and resume.** `music` is now `play | pause | resume | stop`.
  - Pause and resume act on the speaker and the TV alike, and each is read back.
  - On the real TV a NAS clip paused at 12.5 s, held for 5 s, and resumed from
    12.7 s. YouTube did the same.
- **Stop stops everything.** One `music stop` ends the speaker and the TV
  together (`stopped: ["speaker", "tv"]`, live).
  - It keeps a bookmark of a video Reachy started, so 「繼續」 after a stop
    re-casts it and seeks back ("where it stopped", live for NAS and YouTube).
    This also makes mini's misread 「暫停」 (mini picks `stop` about 1 time in 3)
    cost a moment rather than the place.
- **Quiet while a video plays.** While a video Reachy started is on the TV
  (paused counts), 一對一 and 多人 answer only a turn that names Reachy or says
  a control phrase. A clip that ends on its own reopens the normal rules after
  one TV read.
- **Group barge by name.**
  - In 多人, and in 一對一 during a video, unaddressed speech no longer cuts
    Reachy off. Before, 1.6 s of any speech did, the TV soundtrack included.
  - A name or 「停」 still does.
  - While a video plays, soundtrack speech no longer delays the answer to a
    named turn.
  - `REALTIME_PARTY_BARGE=persistence` restores the old rule.
- **The NAS can serve the clip** (`HANOVA_NAS_HTTP_BASE`), so a video survives
  Reachy's sleep. It is off until the operator's QNAP virtual host is set up.
- **Answers about the clip.** The `nas` results carry the trip's `place`. While
  a video plays, `camera` and `look_around` also return `video_on_tv`, so
  「我們在哪裡」 is answered from the trip even via the camera (replay 3/3,
  against 1/3).
- **Search.**
  - camelCase labels match again (`OpeningNY` for "NY"; a 1.35.0 regression).
  - Chinese place names (`place_zh`, from the operator's index) match Chinese
    queries.
- **Small fixes:**
  - `response_cancel_not_active` no longer shows as a transcript error;
  - the sleep goodbye drain cap is 10 s (was 6);
  - a sleep summary that times out is kept and written at the next start;
  - the transcript's tool-result copy is readable UTF-8.
- **QA without voice sessions:**
  - `qa.tool` (test-only RPC, only while `/tmp/reachy_qa` exists);
  - `device_check.sh`, which ran every playback path on the real TV and speaker
    with zero model tokens;
  - `qa_replay.py`, which runs model-choice cases as text-only sessions built
    from the installed wheel: about 50 short turns in all, no audio.
- Suite 2272 / 31; ruff and mypy clean.

## [1.35.0] — 2026-10-31 · the right trip, found the first time

Deployed as the thirty-sixth install (wheel sha `810050c2…`). Decision D-043.

- **A UK search finds the UK trip.** Its index text now names the countries it
  covers and its main places. Boston's text no longer says "New England",
  which had made an 「England」 search find only Boston. Live: the UK trip was
  found in 4 of 4 runs, against 2 of 4.
- **Short search words match whole words.** "UK", "NY" and "USA" no longer
  match inside longer place and clip names.
- **Text for mini:**
  - `nas` searches each new trip request afresh, and skips only when asked.
  - `camera` is not for the video on the TV: that answer is the clip's title.
- **Live, 4 fresh runs per case:**
  - The Boston follow-up was answered right 4/4.
  - 「我們在哪裡？」 during a clip never skipped (0/4), and was answered from
    the title 3/4 (camera 1/4).
  - 「下一段」 still skipped 4/4.
- The fixed prefix is unchanged (about 5,960–6,010).

## [1.34.0] — 2026-10-31 · 「停」 really stops the video

Deployed as the thirty-fifth install (wheel sha `bee8d2ee…`). Decision D-042.

- **Telling Reachy to stop now stops the video on the TV.** `music stop` stops
  the speaker music, or, when none is playing, the TV.
  - It tries a normal stop first, then closes the casting app if the TV keeps
    playing, as the YouTube app did.
  - It reads the TV back before saying it stopped.
  - Before, it only knew the speaker, and Reachy said 「停下來了」 while a home
    video kept playing.
- **Reachy says exactly what happened:**
  - what it stopped;
  - that nothing was playing;
  - that the video did not stop and the remote can stop it;
  - that a stopped video starts from the beginning when played again.
- Live: 6 of 6 stop requests went to `music stop`, and every video ended (NAS
  in ~2 s, YouTube in ~5 s). Nothing-playing and 「暫停」 answers were true.
- The fixed prefix grew by 112 tokens (5,872 → 5,984).

## [1.33.0] — 2026-10-31 · new home videos arrive on their own

Deployed as the thirty-fourth install (wheel sha `c0bd5d93…`). Decision D-041.

- **Each wake picks up the latest video index from the NAS.** The operator's
  nightly Mac pass now rebuilds the index, makes TV copies of new files and
  leaves the index in the share. Reachy reads it in the background at start.
  - It swaps the copy in only when it is newer and sane.
  - It keeps the old copy as `nas-video-index.json.prev`.
  - It never delays the wake.
  - `HANOVA_NAS_INDEX_REFRESH=0` turns it off.
- New folders need no hand edits: the year and place come from the folder name.
- Why: the 2026 Boston trip (with its Canada leg) was on the NAS, but the
  robot's index dated from June, so Reachy said there was no such trip.

## [1.32.0] — 2026-10-31 · Reachy answers when it is called

Deployed as the thirty-third install (wheel sha `5700c98a…`). Decision D-029,
amendment 2026-10-31.

- **Reachy starts in 多人聊天模式.** It answers when someone says its name
  (Reachy, Richie, Ritchie, 瑞奇, 里奇, 小瑞, 瑞曲) or 「停」, and keeps
  answering for 20 s after it last answered. Other speech in the room gets no
  reply. 一對一聊天模式 is still one spoken request away. Before, a morning
  with several people in the room had Reachy answering side conversation and
  being cut off by it about a dozen times in five minutes.
- **A face alone no longer counts as calling Reachy.** People face the robot
  while talking to each other. `REALTIME_PARTY_FACE_GATE=1` restores it.
- The instance `.env` now sets `REALTIME_DEFAULT_MODE=group`, and the
  `set_conversation_mode` text names group as the start mode.
- The fixed prefix grew by 14 tokens (5,858 → 5,872): the group rules block is
  longer than the one-on-one block.
- Live: a fresh session boots as `Tools in session (group, startup, 19)`. The
  gate is unit-tested; real room speech is checked in the next conversation.

## [1.31.3] — 2026-10-30 · Reachy says something while the TV comes on

Fix redeploy of the thirty-second install (wheel sha `f886ff8e…`). Decision
D-040.

- **「把電視打開」 gets a reply right away.** The TV takes 4–7 s to come on,
  and Reachy used to stay silent until it had, because the rules treat home
  control as a quick action. The tool's description now says turning a
  device on can take up to ten seconds and counts as slow work. Live:
  - a short line first in 5 of 5 turn-ons, against 1 of 4 before (for
    example 「好，來開一下電視，稍微等一下。」);
  - none of those lines claimed the TV was on before it was;
  - in a warm session the first sound now comes about 3 s after the request
    instead of about 9 s;
  - turning off stays quick and mostly silent until the answer.
- **The journal shows what a preamble said.** Preamble text stays out of the
  transcript and memory as before, but now gets a `Preamble transcript`
  journal line, so a live check can confirm it doesn't claim a result early.
- The fixed prefix grew by 31 tokens (5,827 → 5,858).

## [1.31.2] — 2026-10-30 · a slow answer is checked, a refusal is named

Fix redeploy of the thirty-second install (wheel sha `bb955ab7…`). Decision
D-040.

- **A command Home Assistant didn't answer in time is still checked.** The
  tool used to say the device was not switched; a slow TV can still come on,
  so it now reads the device back and reports what it shows.
- **A refusal is called a refusal.** HA answering 400 or 401 used to come out
  as "not responding". Now Reachy hears that HA refused the command.
- Installed while Reachy slept. A direct on-robot call against the real TV
  returned `state: off, was_already: off`.

## [1.31.1] — 2026-10-30 · a device is "on" only when it reads on

Fix redeploy of the thirty-second install (wheel sha `73ec8d60…`). Decision
D-040.

- **Reachy checks the device before saying it's done.** `home_control` used
  to report success as soon as Home Assistant answered, and HA answers yes
  whether or not the device moved. It now reads the device before the
  command and again until it settles, and returns that state. A device that
  ignores the command, is offline or isn't known to HA comes back as a
  failure that says what to tell the person. Toggling is judged against the
  state before the call, and a device already in the asked state says so
  (`was_already`). Live: TV on 3/3, off 3/3, already off 3/3, and a device
  Home Assistant doesn't have 3/3, each said truthfully.
- **「把電視打開」 no longer times out.** The TV took 9.0 s to answer turn-on
  in a probe, past the old 8 s limit, so the tool reported an error for a TV
  that did come on. The limit is now 20 s.
- **No LAN address in errors.** An HTTP error used to carry Home Assistant's
  full URL into the model's result and the log. Requests now go through the
  shared HA client, which redacts it, and the result no longer carries the
  entity ID.

## [1.31.0] — 2026-10-30 · Reachy reads less and says it right

Deployed as the thirty-second install (wheel sha `9e6e945b…`). Decision D-039.

- **What Reachy reads before every answer dropped by 41 %** (9,866 → about
  5,800 tokens). Every rule is now written once, where it's needed: tool
  descriptions are shorter and lost their lists of example phrases, the
  persona keeps who Reachy is, and the advice for a failure comes with the
  failure itself.
- **Email read-back is complete.** Reachy reads one sentence naming the
  recipient, the copies, the subject and the whole message before asking to
  send.
- **Failures Reachy can fix, it fixes.** A search in Chinese, or a song query
  that finds nothing, is retried on its own instead of being handed back to
  you.
- **Asking 影片庫 or YouTube is skipped when you've already named one.**

## [1.30.0] — 2026-10-30 · every tool at hand, and the TV turns off by voice

Deployed as the thirty-first install (wheel sha `4382beb5…`). Decision D-039.

- **No more toolboxes.** All 19 tools are always available, so playing a
  video no longer needs an extra step first.
- **Calendar, tasks and Notion are gone**, as decided.
- **Fewer tools to choose from.** One `dance` that also stops any motion,
  one `head`, one `memory` and one `face` replace eight separate tools.
- **「把電視關掉」 works.** The TV is now a home device.

## [1.29.1] — 2026-10-30 · Reachy sees the trips it should ask about

Deployed as the thirtieth install (wheel sha `35379bea…`). Decision D-038.

- **"Which trip?" now offers real trips.** When several trips matched, Reachy
  asked which one but made up the choices (once offering 花蓮 for Japan). The
  list of matching trips never reached it. It does now, and the same fix
  delivers the choices from every tool that asks back: calendar and task
  deletes, unknown home devices.
- **No more "15 seconds left".** After starting a trip Reachy read the number
  of clips left as seconds. The field is now called `clips_left`.

## [1.29.0] — 2026-10-30 · one call puts the trip on the TV

Deployed as the twenty-ninth install (wheel sha `dadb2dc3…`). Plan:
`docs/plans/2026-10-30-nas-one-call-play-plan.md`. Decision D-038.

- **「家裡的影片庫」 now puts the video on in one step.** Reachy always
  looked a trip up before playing it, and sometimes stopped after the lookup
  and only talked about the trip. Asking it to play is now a single step: it
  finds the trip and starts it. When several trips match, it asks which one.
  Asking what's there is a separate step that never plays anything.
- **Searching in Chinese no longer ends in 「查不到」.** The video library is
  catalogued in English. A Chinese word that finds nothing now tells Reachy
  to search again in English, instead of answering that nothing is there.
- **Shorter instructions.** The NAS tool's text went from about 2,000 to 720
  characters and the YouTube tool's from about 1,000 to 560. The prompt
  says the media rule once.

## [1.28.0] — 2026-10-29 · the source you name decides where Reachy looks

Deployed as the twenty-eighth install (wheel sha `52dd3f1a…`), then fix redeploys
1.28.1 (`52dc3577…`), 1.28.2 (`950010c2…`), 1.28.3 (`20ee340a…`), 1.28.4 (`d5295120…`) and 1.28.5 (`c2114015…`). Plan:
`docs/plans/2026-10-29-media-source-routing-plan.md`. Decision D-038.

- **「從 NAS 找」 and 「從 YouTube 找」 are different requests.** The TV tool
  was named after the screen, so after finding a family clip on the NAS,
  Reachy reached for it to put the clip "on the TV" and searched YouTube for
  a file path. The video tools are now named for where a video comes from:
  `youtube`, and `nas` for the family's 影片庫. Both play on the same TV, and
  `draw_picture` puts a new picture there.
- **Reachy asks when it can't tell.** If you don't say where and nothing shows
  whether it's your own video or something public, Reachy asks which one you
  mean. If the source you named has nothing, it says so and offers the other
  one, and switches only if you agree.
- **A YouTube request goes to YouTube.** The 1.27.3 check refused YouTube
  searches whose words matched a home clip's title. It now refuses only a NAS
  file path or file name, so whatever you ask YouTube for is searched.
- **1.28.1 — 「電視上放花蓮的影片」 gets a question, not a guess.** Live, a
  request naming only a place went straight to YouTube. The YouTube tool's
  example 「電視上放周杰倫的 MV」 had the same shape as the request. Both video
  tools now open with the same "ask first" rule for a bare place, trip, year
  or event, and no example leans on the TV.
- **1.28.2 — opening the video tools no longer forbids the question.** 1.28.1
  still went straight to YouTube. The toolbox rule (「載入後同一輪直接呼叫，不要再
  問使用者一次」) told Reachy never to ask after opening a box, which overrode
  "ask first". It now forbids only asking for the go-ahead again, and the
  prompt asks "影片庫 or YouTube?" before Reachy opens the box.
- **1.28.3 — `nas play` no longer picks a clip on its own.** Live, `play` was
  called with only a trip folder (an argument of `play_folder`). That matched
  the whole archive, so the archive's first clip, from Taiwan, went to the TV,
  and Reachy called it the Okinawa trip. Now it plays nothing and says to pass
  a clip's path from `query`, or to use `play_folder` for a whole trip.
- **1.28.4 — after you say 「家裡的影片庫」, Reachy plays it.** Once it had
  asked where to look, Reachy sometimes found the trip and only described it.
  The video tool taught a two-step search-then-play for every request, and
  the request to play was a turn behind. Now it plays a trip in one call,
  searching only when you want to see what's there, and it remembers what you
  asked for when it asks where to look. A clip that starts playing also
  reports which trip it belongs to.
- **1.28.5 — the question comes before the video again.** In live checks of
  1.28.4, one of three sessions skipped the 「影片庫還是 YouTube？」 question
  and played a YouTube travel guide: the new wording 「要放就直接放」 ("just
  play it") read as permission to play at once. The rule now says to wait
  for the answer before calling either video tool, then play from the
  source chosen. Live: no video tool before the answer in 3 of 3 sessions.
  Still open: after the answer, Reachy always searches first, and in 1 of 3
  sessions it said it would play and stopped there.

## [1.27.0] — 2026-10-29 · finding the family's videos the way people ask

Deployed as the twenty-seventh install (wheel sha `4a874796…`), then fix
redeploys 1.27.1 (`20d9ad6f…`), 1.27.2 (`cecd7f1a…`) and 1.27.3 (`394994fa…`). Plan:
`docs/plans/2026-10-29-nas-fuzzy-search-plan.md`. Decision D-037.

- **「日本的影片」 finds the Japan trips.** The video archive is catalogued in
  English, so Reachy now translates what you say before searching, and when
  a search still misses it gets the whole list of trips to choose from
  instead of telling you the video does not exist. Live: 日本, 女兒小時候,
  去年, 看企鵝那次 and 沖繩 all found the right trips.
- **Every matching trip is mentioned.** Long answers used to stop at 40
  clips, so 2025 sounded like Brisbane and Nagoya only; now Reachy hears
  every trip that matched (Brisbane, Nagoya, Sri Lanka, UK).
- **Loosely typed folder names match.** "chiang mai", "sri lanka" or
  "tokyo okinawa" find their trips however the folder was spelled.
- **1.27.1 — typing to Reachy no longer garbles the conversation.** A
  message sent from the web UI or the phone was written to the OpenAI link
  from the wrong thread and could corrupt it; it now goes through the
  conversation's own loop.
- **1.27.2 — home videos are played from the NAS, not looked up on
  YouTube.** Reachy had once sent a home clip's name to the YouTube search
  and played a stranger's video; the two TV tools now explain to the model
  which one plays which.
- **1.27.3 — a home clip handed to the YouTube search is sent back to the
  NAS.** The 1.27.2 explanation was not enough: on the retest Reachy found
  the Okinawa clips and again passed one to the YouTube search. Now the TV
  search refuses a clip it recognises from the archive (by its path, file
  name or title) and tells Reachy to play it from the NAS. A plain place
  name still searches YouTube. Reachy also no longer asks for a file name
  before searching the home videos.

Robot configuration (no release): the Home Assistant address and the TV's
Home Assistant entity in the robot's settings were updated after Home
Assistant moved on 2026-10-25; until then every home, TV and NAS request
answered that the robot could not tell whether it was at home.

## [1.26.0] — 2026-10-29 · MCP v2, leaner web results

Deployed as the twenty-sixth install (wheel sha `69b0b60b…`, backup
`20261029T044542Z-12819`), clean boot 04:46 UTC robot time. Plan:
`docs/plans/2026-10-29-mcp-v2-search-trim-plan.md`. Decision D-036.

- **Web search results cost the model about 60% fewer tokens.** Each result
  used to arrive twice, plus four fields naming the tool that was just
  called; now the model reads it once (a live Taipei-weather search: 1,700 →
  729 characters). Nothing the model could use is removed: failures still
  say what went wrong, and images or other non-text content still come
  through.
- **The MCP client moves to the v2 SDK**, as in the official app: it speaks
  the 2026-07-28 MCP spec and every older revision, and stays compatible with
  the official conversation app's current release in the shared app
  environment. Remote MCP connections verify against the app's own, current
  CA bundle, like the OpenAI link.

## [1.25.0] — 2026-10-28 · data folder, Wi-Fi recovery, faster ears

Deployed as the twenty-fifth install (wheel sha `091137c8…`, backup
`20261028T142759Z-5241`), clean boot 14:29 robot time; first start migrated
7 items to `~/.config/reachy_companion`.

Plans: `docs/plans/2026-10-28-instance-path-plan.md`,
`…-wifi-recovery-plan.md`, `…-latency-observability-plan.md`,
`…-local-vad-listening-plan.md`. Decisions D-034, D-035.

- **Reachy's memory now lives outside the app.** Settings, persona, enrolled
  faces, people, Google and Drive grants and the NAS index move once, on the
  first start, to `~/.config/reachy_companion` on the robot. Reinstalls and a
  Bluetooth software reset no longer touch them, and deploys no longer need a
  restore step.
- **The antennas react the moment you start talking.** A small voice detector
  runs on the robot's own microphone (Silero, ported from the official app),
  so the listening pose starts on your first syllable instead of after a
  round trip to OpenAI. It stays out of the way while Reachy itself talks.
- **An outage no longer floods the robot's log.** When OpenAI is unreachable
  the app retries at growing intervals (5 s up to 60 s) and warns once per
  10 minutes, so the log keeps the evidence of what went wrong.
- **Wi-Fi recovery (opt-in).** A watchdog checks the network every 2 minutes,
  even while Reachy sleeps, and reconnects or restarts the Wi-Fi radio when
  the router stops answering (at most 4 times an hour). It runs once the
  operator adds its crontab line (D-034).
- **Answers about long conversations and web results cost fewer tokens.**
  Tool results reach the model as plain Chinese text instead of `\u` escapes.
  Each reply now logs its token usage, and two opt-in switches
  (`REALTIME_TRUNCATION_POST_INSTRUCTIONS`, `REALTIME_IMAGE_DETAIL`) are ready
  for the latency A/B; nothing changes until they are set.
- **Camera colours are right** — fixed by the SDK 1.13 upgrade (standard
  YCbCr JPEGs, checked on the robot).

## [1.24.0] — 2026-10-28 · upstream refresh

Deployed as the twenty-fourth install (wheel sha `1d1c98aa…`, backup
`20261028T130625Z-2812`), clean first boot 13:07 robot time, on the robot's
daemon upgraded the same day from v1.10.0rc5 to v1.13.0 with telemetry off
(D-033). The app now requires `reachy-mini>=1.13.0`.

Ported from the official Conversation App v1.1.1 and SDK v1.13.0 (plan
`docs/plans/2026-10-28-upstream-refresh-plan.md`):

- **Trusts certificates from the app's own, current CA bundle.** After the
  emSign CA compromise, the app requires `certifi>=2026.10.19`, and the OpenAI
  realtime link verifies against that bundle instead of the robot's system
  store.
- **A dropped Wi-Fi link no longer leaves the robot deaf.** A microphone send
  stuck for 5 seconds now drops the connection, and the robot reconnects at
  once instead of waiting minutes for TCP to give up.
- **No false start at boot.** Microphone audio captured while the audio
  pipeline warms up is discarded, so startup noise cannot open a turn.
- **Steadier listening.** The microphone is read on its own thread, so a slow
  read no longer delays playback, the realtime events or the barge-in timers;
  and the antennas can no longer stick in the listening pose after a quick
  on-off-on.
- **Failures are reported as failures.** A remote MCP tool call that errors
  (e.g. Notion, web search) is now recorded as failed, with the server's
  message, instead of as completed.
- **A damaged tool manifest costs only the remote tools.** A corrupt or
  half-written tool-Spaces manifest is logged and skipped instead of leaving
  the robot with no tools at all.
- **Faster first answer after boot** (heavy imports warm up during robot init)
  and a web console that reconnects when it loads before the app is ready.

## [1.23.0] — 2026-09-05 · solo interruption

Deployed as the twenty-third install (wheel sha `70516de8…`, backup
`20260905T042941Z-70561`), clean first boot 05:30 robot time.

Design record D-032, from `docs/rca-solo-interrupt-2026-09-04.md`: in the
2026-09-04 session, 19 of 22 attempts to interrupt failed, and the old reply
played out before the new answer.

- **In 一對一聊天模式, anything you actually say stops the reply.** Until now
  only the robot's name or 「停」 could interrupt it; 「等一下」 or 「你就播吧」
  left it talking. In a one-person room there is nobody else you could be
  talking to, so any real sentence now stops it — a 「嗯」 or a cough still does
  not. `REALTIME_SOLO_NAME_GATE=1` restores the old, story-telling behaviour for
  a noisy room; 多人聊天模式 and 紀錄模式 are unchanged.
- **A long sentence stops it too.** Speech that runs past about 1.6 seconds now
  stops the reply on the spot, instead of waiting for a transcript that cannot
  arrive in time and letting the reply resume over you at four seconds.
- **It remembers what you heard, not what it was going to say.** An
  interruption cuts the robot's own memory of the reply at the point that
  actually reached your ears, so asking 「你剛剛講到哪」 afterwards refers to the
  part you heard — and the conversation carries on from your latest sentence,
  never from where the old reply left off.
- **Interrupting stops whatever is speaking.** A follow-up after a tool, an
  earlier answer still playing, the wake-up greeting: all of them stop now,
  instead of going quiet for a moment and then finishing themselves.
- **It answers you once.** The repair that covers an interrupted turn no longer
  races the turn's own answer, so the same sentence is not answered twice.
- **Saying the name mid-reply is fast again.** The name showing up in a partial
  transcript stops the reply immediately in every mode, not just in the
  name-gated one.
- **Reachy now boots into 一對一聊天模式.** Operator instruction 2026-09-04
  (D-029 decision 5, amended): the code default, the `set_conversation_mode`
  description and the dead-knob warning all follow; `REALTIME_DEFAULT_MODE=group`
  restores the room posture. The robot's instance `.env` already carries the
  new value, so the installed 1.22.0 wheel boots solo before this ships.

### For contributors

- The RCA this release answers: `docs/rca-solo-interrupt-2026-09-04.md` — why
  solo-mode interruption was hard (name gate + a pause cap that fires before
  the transcript exists) and why the old reply played out before the new answer
  (rollback resumes fully-buffered audio; the new answer queues behind it),
  plus first-audio latency growing 2 s → 10 s over a session, which is NOT
  addressed here.
- New INFO journal lines: `late solo interrupt declined (audible=<bool>,
  verdict=<reason>)` — the missing evidence for RCA Finding 3's open case —
  `solo barge: cancelling a newer response (<id>) the user talked over`, `late
  solo interrupt held: the barge watchdog already answered this turn`,
  `accepted turn already answered by the barge watchdog`, and `ignoring tool
  call from cancelled response <id>`. `conversation.item.truncate refused` moves
  from DEBUG to INFO: that refusal is the one case where the unheard tail
  survives in the model's context.
- `late solo interrupt (…)` gains `substantive` as a reason; the pause and the
  late path now share one `_solo_interrupt_verdict`.
- Barge state that used to be session-wide is stamped per input item —
  late eligibility, the pause's utterance, and which utterance the repair
  watchdog answered — because `transcription.completed` can land after the next
  utterance has already started.
- Plan and review log: `docs/plans/2026-09-05-solo-interrupt-plan.md` (rev 3;
  two Codex rounds, 15 findings, 15 accepted, 0 rejected).

## [1.22.0] — 2026-09-02 · calibration and tool-surface symmetry

Deployed as the twenty-second install (commit `5d0e9e2`, wheel sha `4ba4e698…`).
Design record D-031 (addendum). A same-day follow-up to 1.21.0 after the
operator asked whether the 700 ms hold-off has a research basis (it did not).

- **It now measures its own pauses.** Every time the hold-off merges a
  fragment with its continuation the journal records how long the pause really
  was and how long the robot had been holding; and when someone resumes
  speaking within two seconds after a window already expired, it says so. A
  handful of real turns will show whether 700 ms should move.
- **Its tools say what they are not for.** Eleven always-on tools that had a
  one-line description now carry matching use-when / do-not-use pairs, so
  emotion versus dance, stop-emotion versus stop-dance, remember versus forget,
  and status versus cancel are told apart by the description rather than by
  luck.
- **It varies how it says things.** A new rule asks for different lead-ins and
  acknowledgements from turn to turn, because the lead-ins are audible now and
  the same 「我查一下」 every time sounds like a recording.

### For contributors

- `docs/research-holdoff-calibration-2026-09.md` records the external evidence
  for the window and the audit of the repo's research docs; D-031's addendum
  lists the seven next-wave candidates in priority order.
- New INFO journal lines: `turn hold-off: awaiting continuation (…) gap=<ms>
  held=<ms>` and `turn hold-off: late continuation <ms> ms after the window
  (window=<ms> ms)`.

## [1.21.0] — 2026-09-02 · the field-test fix wave

Deployed as the twenty-first install (commit `c3e46cf`, wheel sha `a96e06ed…`).
Design record D-031. Fixes three of the six findings from the 2026-09-01
field test, in the operator's order.

- **It waits for you to finish the sentence.** Mid-sentence pauses were being
  committed as turns — 「你。」「就是。」 got answers in under half a second, and
  the rest of the sentence got a second answer. After it accepts a turn the
  robot now holds its reply for a short window; if you keep talking, the
  fragment and the continuation are answered together. If what followed was
  only a cough, the original question is still answered. The window is
  `REALTIME_COMMIT_HOLDOFF_MS` (default 700 ms; 0 restores the old behaviour).
- **It tells you it is looking before a slow lookup.** Web searches used to
  mean eight to ten seconds of silence because every pre-tool remark was
  swallowed on purpose. Those remarks are audible again, the instructions say
  where they belong (before slow work — search, finding music, remote services
  — and not before quick moves), and they never end up in the room log or the
  sleep-time memory as if they were answers.
- **It sends "play that" to the speaker, not to the search engine.** The
  search and music tools now name the boundary between them, and YouTube
  playback requests belong to `music`.
- **It reads the "if you did not hear it, ask" rule last.** Moved to the end
  of the instructions, restated positively, so it is the freshest rule at the
  moment a fragment arrives.
- **「睡覺吧」 ends cleanly.** The robot's own daemon hangs up on the stop
  request a moment early, and that used to be mistaken for a failure that
  switched the microphone back on seconds before the app died. The early
  hang-up is now understood as the stop succeeding, the microphone stays off
  once sleep has begun, and a stuck motion writer can no longer abort the
  pose or the shutdown cleanup.
- **It gets a second chance to remember the visit.** The end-of-visit summary
  was a single eight-second call; one timeout lost the memory. It now retries
  once, briefly.

### For contributors

- New env knob `REALTIME_COMMIT_HOLDOFF_MS`; documented in `.env.example` and
  the README table.
- Commentary-phase items: audio passes, transcript withheld. The journal lines
  changed accordingly (`commentary-phase item … is audible; transcript
  withheld`, `withholding commentary-phase transcript for item …`); the old
  `suppressing …` / `dropping commentary-phase audio …` lines are gone.
- Bundled tool-space specs override a manifest's cached description at read
  time, so description edits reach a robot that already has a manifest.
- `persona.md` and the locked profile changed one line each; the instance
  persona must be re-synced at deploy (it was, sha in `progress.md`).
- `request_stop_current_app` catches `URLError`, `HTTPException` and `OSError`
  and logs the exception type; the C6 unmute recovery covers only pre-pose
  failures; the sleep summary retries a `TimeoutError` once with a fixed 4 s
  budget.
- Plan and review log: `docs/plans/2026-09-01-field-test-fixes-plan.md`
  (rev 3, two Codex rounds under the new 2-round cap, 14 findings, 0 rejected).

## [1.20.0] — 2026-09-01 · the LLM-first instructing wave

Deployed as the twentieth install (commit `…`, wheel sha `…`).
Design record D-030.

The rule this release is built on: the model decides what to say and which tools
to call; the app instructs it and holds the safety rails.

- **It says goodbye before it lies down.** 「睡覺吧」 used to produce a tool call
  with no words at all, and the robot posed in silence. Now the sleep tool only
  mutes the microphone and hands the turn back; the goodbye gets a response of
  its own that nothing else can ride along with, and the body waits for that
  sentence to finish playing before it moves. The inactivity timeout, which has
  nobody to say goodbye to, still just lies down.
- **Its head actually turns when you tell it to look somewhere.** 「看右邊」 sent
  the right command every time and the daemon's face tracker overrode it within
  a frame, so the photo came back showing whoever was straight ahead. Manual head
  moves now hold the head against face-following for as long as they need it, and
  hand it back exactly as they found it — off stays off.
- **It stops guessing at bad arguments.** A direction it does not recognise, the
  string "false" where a yes/no belonged, a toolbox that does not exist: all of
  them used to be quietly coerced into *something*. They now come back as a
  correction naming what is allowed, so the robot can fix its own mistake in the
  same breath.
- **It stops claiming things it has only started.** "Looking right" was said the
  moment the movement was queued. The robot now reports what is actually true —
  the direction it asked for — and the prompt tells it that is what to say.
- **It reads one set of instructions instead of two.** The character file said
  "use the calendar", the system rules said "open the toolbox first"; the
  character file said "follow whatever language they use", the system rules said
  "stay in Taiwanese Mandarin". One authority each now, all in Taiwan Traditional
  Chinese, with the sentence-count rules replaced by "length follows content".
- **What it remembers about you is labelled as background, not as orders** — and
  says out loud that what you tell it now wins.

### For contributors

- The `finish_session` rename is an A/B alias, not the shipped name. It is
  exposed only when `INSTRUCTING_FINISH_SESSION_ALIAS` is set; the default
  surface still carries `go_to_sleep`.
- Two controller fix loops are part of the reviewed state: the Task 3 farewell
  tests now patch the dispatcher's imported `core_tools` module rather than a
  reloadable string path, and Task 12 reconciled the commentary-only test with
  the request-scoped response waiter while removing the last stale
  `run_go_to_sleep_tool` comment.

## [1.19.0] — 2026-08-31 · the conversation-modes wave

Deployed as the nineteenth install (commit `…`, wheel sha `…`).
Design record D-029.

Reachy now has three ways of being in a room, and you switch between them by
saying so.

- **It wakes up in 多人聊天模式.** In a room with several people it listens
  quietly and answers when you say its name — the failure it used to have was
  waking up ready to answer every overheard sentence. 「切到一對一聊天模式」
  gives you the old always-answering behaviour back when it is just the two of
  you, and 「進入紀錄模式」 turns it into a silent scribe that writes the whole
  meeting down and reads a summary back when you ask (「瑞奇幫我總結」). That
  record lives in memory only and is wiped when you leave the mode or go to
  sleep.
- **It stops answering things you did not say to it.** Every reply is now the
  robot's own decision rather than the server's reflex, which also kills the
  double answer: talk over Reachy and the sentence it was saying resumes — no
  second full answer queued behind it.
- **It turns its head when you tell it to look somewhere.** 「轉到右邊去看看
  有誰」 moves first and describes second, instead of describing whatever was
  already in front of it.
- **It finishes saying goodbye before it lies down.** 「睡覺吧」 mutes the
  microphone, lets the goodbye play out, and only then takes the sleep pose —
  no more cut-off farewells, and no turn opened by the goodbye's own echo.
- **It picks the right tool more often, because it sees 22 instead of 41.**
  The calendar/to-do/drive/email/Notion family and the TV/NAS-video family load
  the moment a request needs them, six overlapping tool families became one
  tool each, and three tools nobody used were retired. Music stays always
  loaded, so 「音樂關掉」 never has to wait for anything.
- **And it stops muttering to itself.** The 2.x model's 「讓我想想…」-style
  preambles are dropped before they reach the speaker.

### For contributors

- `ConversationMode` enum + `set_conversation_mode` replace the `party_mode`
  boolean; `REALTIME_DEFAULT_MODE` replaces `REALTIME_PARTY_DEFAULT`, which is
  now a dead knob that warns. New: `REALTIME_ONE_ON_ONE_ANSWER_GATE`,
  `RECORD_SUMMARY_TIMEOUT_S`, `SLEEP_GOODBYE_DRAIN_CAP_S`.
- All live `session.update`s go through one ordered, acknowledged,
  single-flight mechanism with an unmatched-acknowledgement debt counter — mode
  flips and toolbox opens await it, so the model never speaks under a session
  shape the server has not applied yet.
- Three Codex review rounds, 45 findings, 45 accepted. Suite 1746/30.

## [1.17.0] — 2026-08-31 · the human-like-conversation wave

Deployed as the seventeenth install (commit `26573f0`, wheel sha `c5cccfa0…`).
Design record D-028.

Reachy now handles a room full of talk the way a person telling a story does.

- **Say its name to interrupt.** While Reachy is speaking, only 「瑞奇」/"Reachy"
  (or a stop phrase — 停/閉嘴/stop, which always win) takes the floor away.
  A cough, an 「嗯」, or a sentence aimed at someone else just pauses the reply
  for a beat, then it carries on. Talk past it for more than ~4 seconds and it
  resumes right through the side conversation — and still yields if the name
  turns out to have been said (`REALTIME_SOLO_NAME_GATE`,
  `REALTIME_BARGE_MAX_PAUSE_MS`).
- **It stops rushing you.** End-of-turn silence window raised to 1 second, and
  the session pins `reasoning.effort=low` so replies start fast and stay fast.
  The `semantic_vad eagerness=low` "wait until you actually sound finished"
  mode is one env flip away for a live A/B.
- **It remembers only what you heard.** Every committed interruption now sends
  `conversation.item.truncate`, so a reply you cut off no longer lives on in
  the model's memory as if it had been finished — the thing that made Reachy
  refer back to explanations nobody heard.
- **It talks like a friend, sized to the moment.** The prompts teach length
  calibration (one-line answers for one-line questions, real explanations when
  the topic deserves them) and ban the filler: preambles (「讓我想想…」),
  repeating what you just said, unasked background. No sentence caps — a
  900-token safety rail (`REALTIME_MAX_OUTPUT_TOKENS`) only catches runaway
  monologues, loudly.

### For contributors

- Client-side barge decisions gained a late-interrupt path with a careful
  response-id lifecycle (eligibility captured at speech onset), partial-
  transcript fast commit, and heard-audio accounting for truncate
  (stash-at-pause, always rounded down). 100+ new tests; suite 1571/30.
- `REALTIME_BARGE_CONFIRM_MS` is now gate-off-only; the confirm-vs-silence
  startup warning is semantic-VAD-aware (fixes a recorded defect).
- New knobs documented in `.env.example` and the README table.

## Earlier installs (retroactive)

- **1.16.0 — 2026-08-30 · engagement memory** (D-027): the sleep-time
  last-chat summary (「上次聊天…」 written per recognized person when you send
  Reachy to sleep by voice), open-loop-first memory guidance, and the Mac-side
  `consolidate.py` store tidy-up CLI.
- **1.15.0 — 2026-08-28/29 · person memory + Mac backend** (D-025, D-026):
  per-person fact stores with personalized wake greetings, still-pose face
  enrollment with snapshots, and the `companion_backend/` FastAPI app for
  managing people/photos/facts from a Mac, with guarded push/import/merge.
- **1.14.0 — 2026-08-27 · face-recognition fix wave** (D-024): identity
  routing (「你記得我嗎」 goes to `who_is_this`, never the camera), the
  extended wake window for late recognition, threshold retuning.
- **1.13.0 — 2026-08-27 · voice robustness** (D-023): the pause-then-decide
  solo barge-in with false-interruption rollback, `wait_for_user` prompt
  hardening, far-field noise reduction, `gpt-transcribe` with keyword biasing.
- **1.12.0 — 2026-08-24/25 · multi-person & media hardening** (D-022, party
  plan): party mode (address-gated answers in a group), TV-cast churn fixes,
  music barge-in coordination.
- **1.9.0 – 1.11.0 — 2026-08-21/23 · the tool wave** (D-018…D-021): the
  HomeAssistant-Nova port — 39 tools spanning home control, music, TV/NAS
  video, calendar/tasks/email/Notion/Drive with spoken confirmation gates —
  persona v2, the coral V13 voice, static tool registration for latency.
- **1.7.0 – 1.8.0 — 2026-08-20 · character** (D-016, D-017): the persona
  externalized to an editable on-robot `persona.md`, and the VoiceFX
  comb/soft-knee chain behind Reachy's voice.
- **1.2.0 – 1.6.0 — 2026-08-17/19 · memory, faces, first hardening**
  (D-009…D-015): first on-robot deploys and the backup/restore ritual, WSOLA
  pitch shift, `remember`/`forget` fact memory, on-device face recognition
  with enrolment-by-name, the adversarial-audit fix wave.
- **1.0.0 – 1.1.0 — 2026-08-16 · foundation** (D-001…D-008): scaffold from
  Pollen Robotics' official conversation app, the `gpt-realtime-2.1` backend,
  the locked Chinese-first profile.
