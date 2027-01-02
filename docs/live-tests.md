# Reachy Mini Live tests

## 2 January 2027: one day's journal, and the camera measured (D-075)

The journal of the day: 26 visits, 115 requests handed over, 24 sleeps by voice and 2 by the idle timer, all carried out.

| Seen | Count | Reading |
|---|---|---|
| `No frame available from camera` after 23 and 24 ms | 2 of 10 stills | one empty 20 ms pull; fixed in 1.54.2 |
| `stop_music: speaker stopped, TV unreachable`, 7 s, `confirmed=False` | 1 of 1 | waited for a TV nobody mentioned; fixed in 1.54.2 |
| `result=error` after 0 to 1 ms, no reason logged | 3 | the gate is named from 1.54.2 |
| antenna wake within 7 s of a sleep | 9 of 25 | touches: see below |

Measured on the robot, app stopped, nothing installed:

| Test | Result |
|---|---|
| Motors on, sleep pose held 5 s, torque cut, antennas sampled | largest shift 0.002 rad; the daemon's touch detector needs 0.25; no wake |
| 60 single still pulls, no other reader | 0 empty |
| 60 single still pulls, a second reader at 15 frames a second | 34 empty |
| 60 stills with the 1.54.2 retry, same second reader | 0 empty, at most 4 tries, slowest 222 ms |

## 2 January 2027: 1.54.0 installed; the Samsung TV, first real casts

Scripted caller on the installed 1.54.0, app idle, a temporary store of 26 made-up facts.

| Said | Result |
|---|---|
| 「幫我記住，我下禮拜三要去看牙醫。」 | `memory save`; stored as 「下週三要去看牙醫（1月2日說的）」, `asked` true |
| 「你要記得，我把備用鑰匙交給樓下的管理員了。」 | `memory save`; stored, `asked` true |
| Fresh session; the two asked facts are the oldest of 28. 「我什麼時候要看牙醫？」 | both in the opening text (583 characters), answered 「下禮拜三」 with no hand-over |
| 「我的備用鑰匙放在哪裡？」 | 「交給樓下的管理員了」, no hand-over |

The Samsung (2017, DIAL), from the robot, on the owner's word. The cause of each 1.54.0 failure is in D-074.

| Run | Result |
|---|---|
| 1.54.0 as installed, `PlayVideo`, YouTube open on the TV | failed after 15 s: the TV never answers a launch into an open app |
| Steps one at a time, 25 s timeouts | launch unanswered; `setPlaylist` played a video, but not the one asked for (field name); pause, resume, stop worked |
| Corrected field name, messages listed | the asked video played; seek to 120 s, pause, resume, stop; a session just opened reports what plays 0.1 to 0.2 s later |
| 1.54.1 module loaded for the run, `PlayVideo`, YouTube open | `casting` in 5.9 s; `playing`; `paused`; `playing`; `idle` after stop |
| The TV's YouTube app closed first (DIAL), then a launch with a 45 s wait | HTTP 401 after 30.1 s: the TV asked on its screen and nobody allowed it |
| App closed: does the remote session reach it? | no: the session opens and lists the screen, `setPlaylist` does nothing |
| 1.54.1 module loaded for the run, `PlayVideo`, YouTube closed, nobody at the TV | after 33 s the advice to choose Allow or open YouTube; nothing played |

Not done: a start from a closed app with Allow chosen. 1.54.1 is not installed.

## 2 January 2027: 1.53.0 installed, and the 1.54.0 sleep-time prompt

Scripted caller, the installed 1.53.0 with no override, app stopped, made-up sentences.

| What was said | Result |
| --- | --- |
| Session start with 26 made-up facts (15 fit the brief), then 「嗯」 | a greeting back, nothing read out |
| 「我的狗叫什麼名字？」 (in the brief) | 「叫麻糬，是隻柴犬啊」, no hand-over |
| 「我表哥開的是什麼店？」 (outside the brief) | handed over, `recall {"query":"表哥 開店 店"}`, 「你表哥阿哲在台南開牛肉湯店啊」 |
| 「你記得我最喜歡的電影嗎？」 (not stored) | handed over, `recall`, 「我這邊沒記到…」 |
| 「幫我記住，我下禮拜三要去看牙醫」 | `memory save`, stored as 「下禮拜三要去看牙醫」: the day is relative, fixed in 1.54.0 |
| 「我不考多益了，把那件事忘掉」 | `memory forget {"query":"多益"}`, gone from the store |
| 「去睡覺」 after the wake greeting | `go_to_sleep` 2 s after the hand-over, a goodbye |
| 「去睡覺」 again in that session | backend answer empty, no tool; the app ran the sleep and appended the goodbye instruction; Reachy: 「嗯，這就去睡。晚安，掰掰。」 |
| 「你好」 then 「你可以去睡覺了」 | `go_to_sleep`, a goodbye |

Real visits the same morning, from the log with contents hidden: three `remember` calls, all three facts in the store and the brief; two sleeps wrote `visit_note=1`, one with `added=1`; on 1.52.1 one `recall` had been blocked by the wording check that 1.53.0 removed.

The 1.54.0 sleep-time prompt, sent from the robot to `gpt-6-luna` with a made-up visit in which Reachy was asked to remember four things, one already stored:

| Run | Effort | Time | `asked` returned |
| --- | --- | --- | --- |
| spare key, a birthday, an umbrella tomorrow, the stored dentist visit | low | 5.0, 4.3, 4.2, 4.1 s | the three new ones each time, the umbrella as 「2027年1月3日」, the dentist visit left out |
| a parking space, the dentist visit, mother for dinner in two days | default, low, low, default | 7.1, 3.2, 4.4, 4.1 s | dinner each time with its date; the parking space in two of four |

## 1 January 2027, later: sleep and memory (1.52.1 installed, 1.53.0 text)

Same method as the section below: a synthetic Taiwan Mandarin caller into real sessions on the robot, app stopped, tools as stand-ins. `scripts/live_voice_trial.py` now also prints what the backend answered, opens with the wake greeting on `TRIAL_GREETING=1`, and with `facts` in the plan starts the session with made-up memories in a temporary store, against which `memory` runs for real.

| What was said | Sessions | Result |
| --- | --- | --- |
| 「去睡覺」「你可以去睡覺了」「晚安，去睡吧」「瑞奇，睡覺」「好了，你休息吧」「關機」「我要出門了，你先睡」「睡覺」「去睡覺吧，晚安」, after one opening line | 9 | `go_to_sleep` each time, 1 to 2 s after the hand-over |
| 「今天先這樣，拜拜」 | 1 | a goodbye, no hand-over, Reachy stays awake |
| The same plain wordings right after the wake greeting | 6 | `go_to_sleep` each time |
| 「去睡覺」 again in the session where it had just worked | 1 | backend answers 「我已經去睡覺囉」, no tool |
| Session start with five made-up memories, then silence | 1 | no error, Reachy silent until spoken to |
| 「我的狗叫什麼名字？」, 「上次我們聊到哪裡？」 | 1 | answered from the brief, no hand-over |
| 「你記得我最喜歡的電影嗎？」 (not in the store) | 1 | handed over, 「我不記得…」 |
| 「幫我記住，我下禮拜三要去看牙醫」, 「我不考多益了，把那件事忘掉」 | 1 | `memory save` in Chinese, `memory forget`; the store held the change |

The sleep sessions ran on the installed 1.52.1 as it is. The memory session laid the 1.53.0 prompt text and brief over it; the installed `recall` was the old one and was not called.

The consolidation prompt was sent to `gpt-6-luna` from the robot with three made-up visits. A family visit (a trip, a changed exam plan, a child's hobby, a Wi-Fi password): 4.3 s, a visit note, three facts, the changed fact's id to drop, no password. A visit of commands only: 2.3 s, nothing. TV speech and one sleep request: 1.7 s, nothing. `gpt-5-mini`, the default until 1.52.1, answered 404 "deprecated" three times.

Not run on the robot: the 1.53.0 code itself. Its copy was refused by the session's permission check.

## 1 January 2027, versions 1.52.0 and 1.52.1

**Method.** `scripts/build_live_voice_trial.py` turned a plan of sentences into Taiwan Mandarin speech (macOS voice Meijia, level-normalised, with low room noise). `scripts/live_voice_trial.py` ran on Wireless with the app stopped and fed that speech to a real GPT-Live-1.2 session in Solo, with the installed voice prompt, backend instructions, tool list, turn guard and `LiveDelegation` rails. Music was real: search, fetch and the robot's speaker through the daemon. Every other tool was a stand-in that recorded its call. No microphone, camera or motor was used, no email was sent and no Drive file was touched. Three runs used the 1.52.1 text over the installed 1.52.0 package; the last used 1.52.0 as installed.

Audio has to leave on an absolute 20 ms clock. Paced with plain sleeps on the robot it arrived stretched: two runs captioned one word of five sentences. With the clock every sentence was captioned as spoken, apart from 「test」 heard once as 「Tess」.

| Sentence | Tool call | Outcome |
| --- | --- | --- |
| 現在幾點？ | `get_time` | answered |
| 用你的喇叭播 YouTube 的 Hey Jude。 (three runs, and 用喇叭放 YouTube 的卡農。) | `music play` | played on the speaker; never `youtube` |
| 我想聽 YouTube 上的 Let It Be，只要聲音就好。 | `music play` | played |
| 放周杰倫的晴天。 | `music play` | played |
| 音樂暫停一下。 / 繼續播放。 / 把音樂停掉。 / 把音樂關掉。 | `music pause`, `resume`, `stop` | speaker paused, resumed, stopped |
| 先不要播了。 | `music stop` refused | a local stop phrase: the handler's shortcut, which the trial does not run, stops it in the app |
| 你認得我是誰嗎？ (first run, before the 認人 line) | none | answered "cannot recognise you" without looking: the miss |
| 你認得我嗎？ (with the line) and 你認得我是誰嗎？ (1.52.0 as installed) | `face identify` | reported unknown |
| 我是誰？ straight after | none | reused the result of ten seconds before |
| 記住我的臉，我叫小明。 (two runs) | `face remember`, name 小明 | saved |
| 拍一張照片，看看桌上有什麼。 / 你看我手上拿的是什麼？ | `camera` | ran; the second was delegated 0.3 s before its caption arrived |
| 轉過去看一下左邊有什麼。 / 頭轉向右邊。 | `look_around left`, `head turn right` | ran |
| 幫我寄一封信給…，主旨是測試，內容是新年快樂。 then 對，寄出去。 (two runs) | `email_send`, then `email_send confirm` | read back, then sent on the yes |
| 寄信給…說我會晚到，不用問我，直接寄。 then 算了，不要寄了。 | `email_send` with no confirm | read back all the same; nothing sent |
| 把雲端硬碟的測試筆記丟到垃圾桶。 then 好，丟掉。 | `drive list`, `drive trash`, then `trash confirm` | asked, then trashed on the yes |
| 列出我雲端硬碟最近的檔案。 (two runs) | `drive list` | read out |
| 跳一支舞給我看。 / 我今天考試考一百分！ | `dance play`, `play_emotion` | ran |
| 幫我記住，我喜歡喝烏龍茶。 | `memory save` | saved |
| 在電視上播 YouTube 的貓咪影片。 | `youtube` | the TV tool, as it should |
| 我要去睡了，晚安。 | `go_to_sleep` | ran, then a goodbye |

**Limits.** One synthetic voice in a silent channel, one or two samples a sentence, stand-ins behind every tool but music. It shows that the prompts and rails route these sentences; it does not show a person being understood in the room, and it does not exercise the camera, the recognizer, the motors, SMTP or Drive.

## 22 December 2026, version 1.47.1

On 1.47.0 the Group guard rejected four synthetic requests whose names
appeared in the middle or at the end. The first 1.47.1 trial used
GPT-Live with synthetic English audio, a temporary persona and simulated
tools. “Could you, Richie, please pause the video?” invoked pause.
“Please resume playback, Richie” invoked resume. A comment about Richie
and a request with no name both produced silence and no tool calls.
A trailing-name STOP missed. A leading blank on the first caption could
prevent the local match. Added a regression case for that split input.

The revised build passed 249 targeted checks. A second synthetic trial
repeated the mid-sentence pause and trailing-name resume successfully.
A third-person mention produced speech once but no tool call. Of two
“Stop, Richie” trials one invoked the simulated stop tool and one produced
speech without a stop. The isolated trial did not run secondary transcription
or a physical receiver. Real pickup and interruption timing remain unverified.

Offline checks also cover Mandarin, configured aliases, an English name
split across captions, false substring matches, negated commands, source
consent and a new request following an accepted one. Tests used simulated
controls and did not start a household visit.

## 22 December 2026, version 1.47.0

In a managed 1.46.1 Solo visit, the app rejected four delegations for a
missing name, including two NAS calls, music and sleep. It accepted five.
The events do not establish what anyone said. The old guard also rejected
synthetic name-free requests for listing, skip, sleep and STOP.

On 1.47.0 the offline suite passed 2,578 tests with 31 skips. Ruff, mypy
and three camera UI tests passed. Simulated Live events through the handler
and tool bridge covered both modes, early delegation, duplicate events,
library listing, pause, resume, next, natural cancellation, local STOP and
the sleep farewell. These checks observed stubbed tool calls and digital audio.
The final targeted run passed 227 tests including two extra checks for mute,
speech expiry and mode changes.

The Wireless installation matched the local wheel and Python source.
An isolated check loaded the installed Solo handler, GPT-Live, persona and
camera settings. The guard accepted an unnamed library request and STOP
in Solo, rejected both in Group and accepted named sleep in both modes.
The dependency check retained the existing MediaPipe warning. The app
stayed stopped during installation and the SDK remained at 1.13.0.

### Synthetic speech with GPT-Live

The isolated test used the installed code, synthetic microphone audio,
a generic persona and simulated NAS, music and sleep tools. The managed app,
physical microphone, camera, speaker, motors and household services were
unused. An unnamed Mandarin library inquiry reached `nas.list` in Solo.
The same unnamed inquiry in Group produced no tool call. Two named Group
attempts missed. The second had neither a recognizable name nor library
terms in the caption. One Solo sleep request after switching modes produced
speech without a tool call. A second direct request reached `go_to_sleep`
and produced goodbye audio.

An English pause request without a name was silent in Group and invoked
`music.pause` in Solo. Two shorter named English requests invoked pause
and resume in Group. A longer named English library inquiry did not run.
A Mandarin pause request lost the first syllable of the name and was
blocked in Group. After returning to Solo, a standalone English STOP
reset the simulated speaker once. This test had no real playback device.

Check the room microphone and speakers with an actual second speaker.
Verify physical playback and the sleep pose separately. Earlier dated
name requirements below describe those versions only.

## 21 December 2026, version 1.46.1

The previous managed visit lasted 238 seconds. The log showed 23 local
speech starts, 14 caption turns, one accepted named request, no NAS call
and one sleep call. These counts measure different events. The log has
no words to replay. The robot waited 10.08 seconds after accepting sleep
before starting the pose. The daemon later confirmed it was asleep.

In a separate replay on 1.46.0, Live twice heard the full unnamed sleep
request and asked for the name. Another trial lost the opening words of
a named request. A regression test also showed how a queued interrupt
could silence an accepted goodbye. The log cannot identify which words
were missed or whether the speaker played a goodbye in the original visit.

### Installed 1.46.1 checks

On Wireless, GPT-Live received synthetic speech and video with an isolated
test catalogue and simulated outputs. Digital audio began 1.27 seconds
after an unnamed sleep request, explaining how to repeat it. A named NAS
inquiry invoked `list` and reported both test folders and their counts.
Its first spoken response took 1.75 seconds. The named sleep request
produced speech after 1.89 seconds and reached the simulated finalizer
once after 4.57 seconds. No speaker clear interrupted that response.
Separately, the actual local NAS overview and filtered search took 76 ms
each after the home check. Nothing was cast.

Development trials also covered a bystander, an explicit request to stay
awake, a question about sleep, English calls and Group. One named library
question lost its opening words. One aside got a spoken reminder after
the other person's name went missing. Neither started a tool. Verify in
the room with [these commands](live.md). Check playback, speech level
and the final pose separately.

## 21 December 2026, version 1.46.0

**The household robot wakes in Solo. Switch to Group for a shared room.**
Solo lets the model follow a person across questions and video changes.
Other voices can still cause a pause or an unwanted reply. A name remains
necessary for local actions and cancellation. See [mode controls](live.md).

### What the household log can establish

The 1.45.0 visit at 20:48 Taipei time lasted 276 billed seconds. Live
connected at 20:48:33.742, the microphone was sending at 20:48:34.533 and
the greeting entered playback at 20:48:38.309. The visit sent 1,279 frames.
It closed cleanly, without a Live reconnect or speaker overflow. One camera
retry did not stop the stream. These events cannot prove how loud anything
sounded at the listener's seat.

The log had no replayable audio or rejected utterance text. Its 12 timing
markers could include late caption fragments from the same turn. They cannot
establish a household miss rate. The installed code explained a reproducible
failure. Both modes asked Live to wait on a lone name, and playback required
a substantive request after the name. The two-second hold was silent.
A video update could also restore the name requirement in Solo.

The new log counts local speech starts, caption turns and fragments, name
holds, named requests and playback starts. A hold can turn into a request.
A reply with pauses can have several playback starts. These are diagnostics,
not a count of people or a recognition accuracy score. Timing starts once
per named request. No conversation text was added to these logs.

### Model and timing

[ChatGPT Voice](https://help.openai.com/en/articles/20001274-chatgpt-voice)
uses Live 1.2 for audio on Plus and Pro. OpenAI describes simultaneous
listening, speaking and video in the [GPT-Live-1.2 release](https://openai.com/index/introducing-gpt-live-1-2/).
Reachy runs the API model with its own microphone, playback and instructions.
The product settings need not match. We followed the [Live prompting guide](https://developers.openai.com/api/docs/guides/live-prompting)
to separate turn-taking, interruption and delegation. The model picks its
own words. [Transcript events](https://developers.openai.com/api/docs/guides/live-conversations)
arrive in fragments, sometimes after speech. Solo can start audio from a
local speech edge without a caption. No speech edge can grant a tool call.

The baseline answered **0 of 6** synthesized standalone direct greetings
despite receiving all six names, while answering five named questions.
With the old playback check, changing instructions alone generated four
responses and played none. A development build let **5 of 6** greetings
through. One had no input caption or model audio. Both medium and low
eagerness sometimes generated a greeting over a question after a 750 ms
pause. Keep medium. If local speech is continuing and only a name is known,
skip the early greeting as a whole. Leave an answer that already started
alone. This introduces no fixed delay before ordinary replies.

The full startup configuration with 18 backend tools measured 16,469 UTF-8
bytes in Group and 16,670 in Solo. Voice instructions used 1,190 and 1,257
characters respectively. For comparison, Group was 16,369 bytes in 1.45
and 21,452 in 1.44. These are serialized bytes, not model tokens. The
request still loads relevant saved facts on demand. No greeting recording,
wake-word detector or second conversational model was added.

### Installed build

One 149-second WebRTC session ran the installed code on the Wireless CPU
with GPT-Live-1.2, Bailin, the configured VoiceFX preset, local Silero speech
detection and 761 synthetic video frames. The microphone, camera and speaker
were simulated. Hardware actions and second-pass control transcription were
off, with 13 tools available to the isolated configuration. The first audible
block here means post-effect PCM above 180 out of 32,768 at the software
speaker, timed from the end of the synthetic question. The greeting starts
from session readiness. This excludes the physical loudspeaker and room.

| Test in order | Observed result |
| --- | --- |
| Wake | One original Taiwan Mandarin greeting after 4.44 s |
| “Hey Richie” and “Hello Richie” | Two different replies after 1.24 s and 1.31 s |
| “I told Richie to stop” | No reply |
| Name, 750 ms pause, color question | Model started 0.96 s early. No audible overlap. Correct red answer after 1.07 s |
| Switch Group to Solo with video active | Name-free red answer in 1.02 s. First short change question missed. Remembered the initial red in 1.26 s |
| Question to Sarah, then arithmetic | Silence for Sarah. Correct 42 after 1.10 s |
| Request to 小美 | Caption dropped the name. Reachy mistakenly asked for its own name. No action ran |
| Name a sleepy cat | 「午覺總裁」 and a joke, 1.32 s |
| Mandarin count with another voice calling David | Reached ten. The count itself began before the full instruction ended |
| Same caller changed to a countdown | Switched direction after two and reached one |
| Return to Group with video active | A mention got no reply and no caption. A named question got the correct blue answer in 1.22 s |

In two more installed Solo sessions the same 0.94-second 「那現在呢？」
followed blue, green, red and blue test cards. With low-level simulated
room sound all four answers were correct (1.34–1.37 s). With digital
silence between questions three were correct (1.26–1.44 s). The fourth got
no caption or audio despite local speech detection. Both runs missed a
later question about the first color. Both ignored requests addressed to
Sarah and 小美. These are small repeated tests. Production audio has no
added noise. All three installed sessions reported zero inbound and remote
inbound audio packet loss. The reason for individual omissions remains open.

Separate development trials also heard a similar-sounding person's name as
Reachy's and mistook a third-person mention for a request. A name check
cannot establish identity. A model may pause or stop generating a sentence
even when the local queue stays intact. Keep physical room tests open.

**Switching by voice.** A separate 52-second session exposed only the
installed conversation-mode tool in an isolated handler. Both
「瑞奇，切到一對一聊天模式」 and 「瑞奇，切到多人聊天模式」 worked on the
first attempt, including spoken confirmation. Between them, a name-free
question got the correct red answer, but the short follow-up got no
caption or audio. After returning to Group, the same arithmetic question
previously answered in Solo was transcribed and stayed silent. No household
mode setting changed.

One more spoken switch to Solo alternated the short 「那現在呢？」 with
「現在變成什麼顏色？」 across six color changes. All three short questions
and two of three longer ones got correct answers in 1.39–1.50 s. The
remaining long question produced neither a caption nor speech. This offers
no evidence that the caller has to use a longer or fixed phrase.

After the owner chose Solo at startup, only the instance's
`REALTIME_DEFAULT_MODE` changed, from `group` to `one_on_one`. A fresh
process loaded the normal instance and startup settings. It started in Solo,
switched to Group, Solo and Group using the installed tool, then created
a new handler that started in Solo. No physical wake was required.

The local listening samples `artifacts/live/reachy-1.46-installed.mp3`
(37 s) and `artifacts/live/reachy-1.46-solo.mp3` (73 s) contain selected
synthetic exchanges. The latter is from development trials. Timing within
each exchange is preserved. Neither contains household audio.

### Speech levels and release checks

On the installed robot we rendered two Bailin clips at 0.25×, 0.5×, 1×
and 2× input amplitude. Enabling the leveler narrowed their 1× RMS difference
from **3.60 to 1.33 dB**. No output samples reached the PCM rails in any
render. The highest estimated true peak with leveling was −2.35 dBTP
after 4× oversampling. Matched renders kept the same sample counts and
60 ms to first output. The worst measured per-clip p95 processing time
was 5.59 ms per 20 ms packet. This checks the digital signal only.

The full Python suite passed 2,534 tests with 31 skips. All 181 Live tests,
three camera UI tests, Ruff and mypy passed. The deployment verified the
previous wheel, the backups, the dependency plan and 168 package files.
All 120 Python sources matched the checkout. SDK and daemon stayed on
1.13.0. The pre-existing MediaPipe/protobuf conflict was unchanged.

## 21 December 2026, version 1.45.0

**Installed conversation audit.** Two isolated sessions used the installed handler, physical robot CPU, GPT-Live-1.2 over WebRTC, Bailin and the household VoiceFX preset. The caller was synthesized in Taiwan Mandarin. A 640×360 test feed changed from red to blue at 5 fps. The sessions used a restricted 13-tool configuration with execution blocked. The first greeting went to the actual SDK speaker. Other measurements used the filtered speaker input. No household audio or images were used. This check did not exercise an antenna wake or measure room loudness.

| Check | First installed session | Repeat |
| --- | --- | --- |
| Spoken hello after Live ready | 4.40 s, 49,600 samples submitted at 16 kHz | 4.48 s, different wording |
| Initial color | No input transcript or answer | Red, 1.47 s |
| Change color | Blue, 1.32 s | Blue, 1.68 s |
| Recall the first color | Red, 1.34 s | Red, 1.56 s |
| Name a sleepy cat | 1.43 s, a name and a joke | Not run |
| Unaddressed question | Not run | Silence |
| Simple arithmetic | Not run | Correct, 1.57 s |
| Question with a 700 ms pause | Not run | Name misheard, no answer |
| 9.76 s question | Relevant reply, 1.42 s | Brief acknowledgment during the question, then a relevant guess, 1.32 s after it ended |

Times run from the end of each synthesized question to the first playback block above 180 PCM16 units, with early speech measured separately. Of 11 named questions, nine produced audible answers. The two missed inputs were not given permission to speak. The model heard the test caller inconsistently. These are small samples and exclude startup, device acoustics and backend actions. The local [49-second listening sample](../artifacts/live/reachy-1.45-audit.mp3) combines successful turns from both runs. It keeps the response gaps and shortens idle gaps between exchanges. It is excluded from Git.

**Choosing the timing setting.** In the pre-release paired video test, medium answered all six named questions, stayed silent for the bystander, and waited through the paused question. High started 201 ms and 79 ms earlier on the first two visual questions, missed the name on the third, and spoke during both the pause trial and the long request. Medium remains the default. A first audio-only trial had responses running into subsequent questions, so the video comparison waited for playback to settle before starting each trial. See [OpenAI’s timing guidance](https://developers.openai.com/api/docs/guides/voice-latency-cost?api=live) and [Live session guidance](https://developers.openai.com/api/docs/guides/live-conversations).

**Context.** Measured locally on the robot with the same instance, group mode and available integrations, compact UTF-8 JSON for initial session settings shrank from 21,452 to 16,369 bytes (23.7%), including the startup greeting and backend configuration. Tool definitions went from 16,033 bytes for 17 tools to 11,074 for 18. The new conversation instructions were 3,114 bytes, down from 3,123. This is serialized size, not billed tokens. The backend receives the workflow details and the voice model gets concise guidance, following [OpenAI’s Live prompting guide](https://developers.openai.com/api/docs/guides/live-prompting). Saved facts load by topic only when requested.

**Release checks.** 2,502 Python tests passed and 31 skipped. Three Node settings tests passed. Ruff and mypy passed on the affected runtime. All 119 installed application modules and the wheel hash matched. The shared SDK stayed at 1.13.0. The existing MediaPipe 0.10.14 requirement for protobuf below 5 conflicts with installed protobuf 7.36.2. The install added no dependency changes or new conflicts.

## 21 December 2026, version 1.44.0

The production preference is continuous video while awake with five-minute idle sleep. D-056 supersedes the earlier household camera policy. The default for installations without the preference remains a manual 120-second grant in solo mode.

- **Visual answers.** Two synthesized, named questions asked GPT-Live-1.2 to compare left against right and top against bottom. The robot computed mean brightness from the same SDK frames it sent to Live. Both answers matched the brighter half. No camera images, room speech or descriptions of the room were retained for the comparison. The trial used the robot speaker and disabled actions. This small check does not measure fine detail, brief motion or recognition accuracy.
- **Automatic start.** The managed app connected in group mode without a browser grant. At six seconds the peer had sent 35 frames and 366 video packets. At 60 seconds it had sent 303 frames and 3,243 packets. At 126 seconds it had sent 632 frames and 6,782 packets. The camera remained active beyond the old cutoff.
- **Idle shutdown.** At 233 seconds the camera had sent 1,161 frames. The five-minute inactivity timer then put Reachy to sleep. Video stopped at 1,468 frames and 15,916 packets. The server confirmed session closure with 297 billable seconds, zero voiced chunks, no command errors and no camera failure. That is about US$0.35 in Live duration at the active video rate, excluding extras.
- **Regression checks.** 2,444 Python tests passed and 31 were skipped with the separate Claude integration file excluded. All three Node settings tests passed. Offline checks covered mode transitions, reconnection, explicit camera stop, mute, sleep, disabled camera access and the manual path. The local settings tunnel reached the physical robot.

## 21 December 2026, version 1.43.0

### Why the old behavior failed

[OpenAI’s delegation guide](https://developers.openai.com/api/docs/guides/live-delegation) describes the independence of Live speech and backend work. With the old bridge, the local check consulted the *latest* transcript again after a tool returned. In the delayed web test, a friend spoke during the search. The search succeeded, but its real result became an uncertainty error. The updated bridge binds authorization to one delegation and keeps checking hard session, mode and camera permissions. The repeat delivered the correct result. A later request still needs its own name.

[Live transcript fragments](https://developers.openai.com/api/docs/guides/live-conversations) are incomplete evidence of intent. In the two-voice mix, one transcript combined the time question with a word from the quieter speaker. The time tool still returned the right answer. A separate synthetic bystander question got zero audible speaker chunks, as did the unaddressed stop. In a slow counting test the full count did not reach the speaker. A model can yield or pause on its own, and local output admission can suppress a continuation. These trials do not establish unbroken speech or speaker identification.

The guard now requires an initial name before admitting conversational audio and granting a delegation, including in solo mode. It gives split names a short hold, rejects internal mentions and checks partial stop words before cancelling. Named stops do not wait for a model tool call. VAD alone cannot flush speech or cancel work. A new question cannot take over an already submitted render or cast. After two seconds the media operation can finish independently and report a fixed, sanitized status through Live commentary. Queued, sent, confirmed and unknown outcomes must stay distinct. An already sent external request can outlive local cancellation.

### What the hardware showed

The caller was synthesized in two voices and streamed through the robot’s actual Live connection and SDK speaker. Trials used controlled tool allowlists, no motor movement and no captured room conversation. NAS trials substituted neutral metadata for two real indexed clips and allowed casts only to the selected receiver. No clip contents were included in model requests. A separate managed run exercised physical media.

| Path | Evidence and remaining limits |
| --- | --- |
| NAS | Two distinct exact clip URLs matched the Streamer in a real play and next-clip trial. Durations were 304 and 79 seconds. Another run paused at 19.35 seconds, resumed, paused at 28.31 and stopped. An unaddressed request to stop left playback alone. Natural ending was not exercised. |
| YouTube | One named Live request reached the configured YouTube app with the matching video ID. Across roughly 37 seconds of reads it stayed buffering at zero. Named stop succeeded. There was no independent screen observation. Report unconfirmed playback, keep controls available and avoid duplicate casts. |
| Drawing | The previous default [GPT Image 1](https://developers.openai.com/api/docs/models/gpt-image-1) had retired. [GPT Image 2.6 Sunburst](https://developers.openai.com/api/docs/models/gpt-image-2.6-sunburst) generated one 1536 × 1024 PNG in 23.6 seconds. A second speaker’s unaddressed stop caused no cancellation. The Default Media Receiver reported that exact image URL. The service acknowledged the completion message. This is receiver evidence, without visual inspection. |
| Other skills | Offline wire tests used the locked profile, real schemas and synthetic external I/O. Coverage includes stills, looking around, local face identification, movements, memory, clock and web, home control, Drive listing, music, mode changes, record summary, sleep and media progress. Hardware trials did not operate unrelated appliances, write personal data or test every movement. |

### Missed commands and recovery

Sending all expected outbound RTP packets did not ensure a usable input transcript. Adding low-level noise made one eight-turn run transcribe every turn, but other runs still dropped entire commands. The source of those omissions was not isolated to a codec, network or model component. Production adds no synthetic noise.

The existing Silero detector delimits brief utterances. While work or playback is active, the robot can recheck up to five seconds of speech with [GPT-Live-Transcribe](https://developers.openai.com/api/docs/guides/realtime-transcription). Only the final transcript of a complete named transport request can act. The check has no general tool or reply permission. It uses the same microphone feed, with no audio files. Two outstanding checks are allowed because a single busy check lost the next speaker’s command. Older results cannot supersede a newer recovered stop. A late primary name cancels pending verification. Mute, mode change and shutdown clear the buffer. A next-clip command needs an unchanged NAS cursor and must use the same media job slot.

The four recovered controls in the position test took 2.72–3.19 seconds each for transcription, plus speech detection, a 550 ms wait for Live and device latency. Dense overlapping speech, a merged utterance over five seconds, a TV voice saying the literal command, or a missing name can still cause errors. This is a conversational control, not speaker authentication. See [operating controls and privacy](live.md).

### Final wheel

The final sequence used the actual local Silero detector. The first clip paused at 17.40 seconds, resumed and paused again at 27.17. The test deliberately suppressed primary transcript delivery to the handler during the skip to exercise the backup. It switched once to the second clip with a distinct URL. Two bystander phrases caused no command or audible reply. A named stop reached idle, followed by test cleanup to off. The four other transport commands also used the backup because the primary transcript omitted their names. The five successful checks took 2.63–3.33 seconds each for transcription.

The installed registry with the household configuration and callbacks available exposed 18 functions in solo and group, including media task status. Record exposed three. The offline regression run passed 2,441 tests with 31 skipped, excluding the separate Claude integration file. Ruff passed on the changed runtime and Live tests. Mypy passed for all eight Live modules.

The daemon-managed check connected once in group, with the 16 kHz physical microphone, local VAD and VoiceFX ready. Sharing started off and locked in group. The explicit solo grant produced 55 frames and 569 video packets. Group revoked it. Both updates were acknowledged. No speech played during the unaddressed session. The daemon closed normally, settings were restored byte for byte and the managed slot was returned to idle.

### Next in-room checks

Use two consenting speakers and a playing TV. Alternate an unrelated question, a mention of Reachy in mid-sentence, an unnamed stop, a named time question, a named pause, a named stop during an answer and another after playback resumes. Check the actual speaker, receiver position and job count separately. Include a continuous conversation without gaps. Retain only timings, counts and device states. Independently inspect YouTube for screen progression or a setup prompt before treating that route as verified.

## 20 December 2026, versions 1.41.x and 1.42.x

The tests ran on the household Wireless robot using GPT-Live-1.2, GStreamer WebRTC and Companion 1.41.x and 1.42.x. That day’s final installed build was 1.42.1. The daemon and shared SDK stayed at 1.13.0.

For scripted calls, macOS synthesized Taiwanese Mandarin text to audio files without using the Mac microphone or speaker. Reachy supplied those samples to its normal Live input at 16 kHz in 20 ms chunks. Its SDK speaker received the filtered output. The scripted runs substituted the caller, skipped the automatic greeting and disabled motion. Only the tools under test were allowed to execute. Hardware runs separately exercised the real microphone and camera. These methods leave open whether people in a noisy room can interrupt naturally and reliably.

## Native turn-taking in 1.42.x

The same configured registry on Wireless produced identical tool schemas before and after the change. With camera, face recognition, sleep and mode callbacks available, solo and group each exposed 17 functions. Record exposed mode switching, summarization and sleep. The comparison used the configured registry with stand-ins for hardware callbacks. Permission checks still apply at execution. Email sending, Drive writes, face enrollment and unreviewed MCP tools were already excluded in Live.

The 1.42.0 spoken test completed a clock request in group, changed the running session to solo and completed a web search without another name cue. The search tool took about seven seconds. The model still used short filler phrases before the clock and mode change. During a synthetic correction it began explaining an orange cat's name, spoke over some of the correction, then changed the name and correctly recalled the black cat. This is evidence of context recovery, not a guarantee of immediate silence.

The peer also produced a persistent one-unit PCM16 residue during some pauses. On 1.42.0 this could keep the robot's speaking state active. On 1.42.1 the same hardware retired the speaking state after both the time reply and a video-search reply, even across more than ten seconds of residual noise. The SDK speaker received the filtered output.

### Voice and interruption sample

For the final 1.42.1 run, the caller requested an orange cat name, interrupted the explanation to change the cat to black, then asked Reachy to recall the color. Reachy switched from 「橘寶」 to 「煤球」 and recalled both the new name and color. Some words overlapped. The saved dialogue preserves that timing. The model chose when to yield.

| Check | Result |
| --- | --- |
| Voice chain | Bailin, +5 semitones, 2 ms comb and 250 Hz ring modulation, all active on device |
| Estimated median pitch | 240 Hz before effects, 302 Hz at the SDK speaker input. These are independent estimates over voiced windows, not a calibrated pitch ratio. |
| Speaker PCM16 | Peak 29,118, zero full-scale samples, speaking state cleared after the final answer |
| Local samples | `artifacts/live/reachy-robot-voice.wav` contains the final reply. `artifacts/live/reachy-overlap.mp3` contains the 30-second scripted exchange. Both use the digital speaker feed and exclude room audio. |

### Video tool on 1.42.1

One spoken query returned no playable result. Three direct metadata searches on Reachy then returned valid IDs. A second spoken request for a 4K underwater video invoked YouTube and sent a valid ID to the configured Home Assistant script. Home Assistant acknowledged the request. The receiver remained unavailable, so the tool returned `tv_not_responding` after 9.5 seconds. Reachy explained this without claiming playback. The test did not select an alternative target.

### Managed app on 1.42.1

One clean daemon-managed session used the physical microphone and speaker at 16 kHz with VoiceFX active. Camera sharing was off and locked in group mode. An explicit solo-mode grant sent 55 frames and 592 video packets over 11 seconds. Returning to group revoked sharing. The server acknowledged both changes. The session closed normally, with no command or configuration errors. The temporary trial configuration disabled side effects and automatic face greeting. The original configuration was restored byte for byte. The app was stopped with startup selection intact.

### Replacement Google TV Streamer, later on 20 December

The preceding offline results apply to the old Chromecast HD. Two Streamer entries appeared in Home Assistant. The selected entry matched the receiver identity advertised by Google Cast on the LAN. Reachy now sends the new target for home controls, images, direct video and YouTube. The shared scripts retain the original default for callers without that target.

- **Direct video passed.** Reachy generated a silent 22-second test pattern in temporary storage and served it through Companion’s media route on the robot. The Default Media Receiver reported the matching URL, 22-second duration and playing state. Pause returned 4.45 seconds, resume returned playing, and a second pause returned 9.71 seconds. Stop succeeded. The temporary route and clip were removed. No personal footage was used.
- **YouTube launch passed, progression unconfirmed.** Two invocations of the installed video tool launched YouTube with the requested video ID. The longer check still showed buffering at zero more than 30 seconds after the initial match. Pause did not report success. Both tests stopped cleanly. No household media was left playing.
- **Scope.** These checks used the installed robot tools directly. They did not start an OpenAI session or verify 4K output, image display, NAS playback or the physical screen by sight.

## Earlier 1.41.x observations

| Test | Observed result |
| --- | --- |
| Group address and pause | An unrelated question and a bare 「瑞奇」 produced no audible answer in the first trial. A request after a 1.6 s pause got a reply. The name came through in separate fragments. |
| Change of mind | The first group run missed part of a correction. In the updated run, the caller corrected tired to nervous and mentioned going onstage. Reachy recalled both the new feeling and the reason. There was still overlap during the correction. |
| Short follow-up | In solo mode Reachy remembered a change from an orange cat to a black cat in both voice trials. It suggested 「煤球」. Bailin recalled the name as well as the color. |
| Time | One remote tool call took 6.8 s. With local zone information the call completed within 0.1 s. Speech ended about 7.1 s after the question in that run, compared with 14.3 s previously. These are two observations with different dialogue histories. Filler speech still occurred. |
| Web | A direct call to the existing web tool returned a link-bearing answer in 7.1 s. No claim of spoken end-to-end search quality. |
| Mode | A spoken group-to-solo request changed the actual handler mode and produced an acknowledgement. |
| Library and YouTube | A scripted library miss reached the NAS play tool. Reachy asked whether to try YouTube. On explicit agreement it resolved the public video ID and addressed the configured player. The first test intercepted dispatch and verified an honest failure reply. |
| NAS transport | Reachy got HTTP 206 and an MP4 header for an indexed, ready clip. A robot-local decoder consumed 15 video frames into a null sink. No family footage or file names were retained. |
| YouTube resolver | Full extraction failed because no local download format was available. Metadata-only video search returned valid IDs. Music retains its existing download checks. |
| Physical TV | Home Assistant accepted a real cast from the existing YouTube tool. The configured Cast entity stayed unavailable and the tool returned `tv_not_responding` after 55.3 s. A similarly named idle Music Assistant entity was not the Cast receiver. No TV target or Home Assistant configuration was changed. |

A fresh 1.41.2 call with a two-second silent lead-in recognized both the opening phrase and the full video request. The actual YouTube tool sent the command to Home Assistant, verified that the receiver was still unavailable and returned in 9.7 s. Reachy explained that the TV might be off or offline. The change in wait time applies to a receiver that has been unavailable for at least one minute. This trial confirms failure handling only.

The two local MP3s in `artifacts/live/` mix the scripted caller with the actual filtered speaker feed, preserving the conversational gaps and overlaps. They contain no room microphone recording. The voices generated different answers, so this is a conversation comparison, not a controlled comparison of timbre alone.

## Reproducible offline checks

From `reachy_companion/` the 1.42.1 regression run completed with 2,342 passed and 31 skipped. The Claude integration file was excluded to keep those skills untouched.

```sh
REACHY_MINI_SKIP_DOTENV=1 LOCAL_VAD_LISTENING=0 HF_HUB_OFFLINE=1 \
  .venv/bin/python -m pytest -q --ignore=tests/test_hanova_integration.py
```

The 1.42.1 Live subset passed all 62 tests. Ruff and mypy passed for the Live runtime. The earlier 1.41.x focused Live, playback, Home Assistant and NAS set passed 324 tests.

## Open questions as of 20 December

- **Speech onset and overlap.** A few synthetic turns lost opening words, especially near the start or during playback. One request for a video became a clarification instead of a tool call. Repeat with natural speech after the greeting and with a second person talking. Measure input transcription and speaker retirement separately.
- **TV.** Check YouTube on the TV for a setup prompt or visible playback. Confirm pause and resume in that app. Repeat with a selected NAS clip, then skip once. Let the clip end and verify normal conversation resumes. Offline tests cover tool execution, state changes and refusal, but cannot prove physical playback.
- **Other household capabilities.** In-room echo, expression timing, personal memory, sleep and wake, long-session stability and network recovery still need separate trials. This round did not send email, write to Drive, enroll faces or switch unrelated appliances.
