# Reachy Mini Live tests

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
