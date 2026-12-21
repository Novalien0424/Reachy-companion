# Why Reachy feels different after the Live migration

21 December 2026 · Companion 1.44.0 · Wireless · Times in Taipei

**The spoken greeting disappeared in 1.43.0.** That release removed the one-time greeting, told the model to remain silent even for greetings, and restricted which replies can reach the speaker. The saved character is intact. Other changes affect how often Reachy speaks, what it remembers without being asked, how it sounds, and whether it can finish a thought.

## What changed

| Version | Evidence | Effect on conversation |
| --- | --- | --- |
| 1.40.1, Realtime | The [prompt builder](../../reachy_companion/src/reachy_companion/prompts.py#L138) used the whole profile, response guidance and relevant saved memory. The [startup routine](../../reachy_companion/src/reachy_companion/huggingface_realtime.py#L4015) requested a greeting and could personalize it locally. The persona selected Coral. | Reachy could greet first, refer to a previous visit and follow an exchange without another name in some circumstances. |
| 1.41.0 through 1.42.1, Live | All five archived builds contain a one-time, playful Taiwan Mandarin greeting outside record mode. They can optionally add a locally recognized name. Live uses Bailin independently of the persona's voice field and takes selected sections of the persona. | The voice and access to context changed. The greeting survived the initial migration. |
| 1.43.0 | Comparing the 1.42.1 and 1.43.0 wheels shows removal of the greeting builder, the once-per-visit flag and the startup input. The updated [product description](../PRD.md#L80) explicitly disables automatic greetings. [D-055](../../DECISIONS.md#L3387) requires a fresh name for each new request. | The same silence rule covers room chatter, greetings and unnamed follow-ups. A deliberate wake no longer receives a spoken hello. |
| 1.44.0, installed | The startup input is still absent. [Automatic camera sharing](../../reachy_companion/src/reachy_companion/live/handler.py#L188) adds another instruction to wait for a name. [Local face identification](../../reachy_companion/src/reachy_companion/live/delegation.py#L149) is unavailable while sharing. | Seeing someone cannot trigger a greeting or establish who they are. Continuous video came after the loss of the greeting. |

### Why the personality feels thinner

Both starts logged the instance persona. Its contents matched [the original](../../persona.md) byte for byte. Rebuilding the [Live prompt](../../reachy_companion/src/reachy_companion/live/behavior.py#L27) confirmed the cheekiness, dry humor, self-deprecation, Taiwan Mandarin and instruction to be sincere when someone is upset. The Personality, Voice and Core Rule sections survived.

Live omits Body and People, including when to react physically and how to follow up on something a familiar person mentioned last time. It also omits the older automatic memory prompt. Memory and expression tools still exist, but the speaking model needs to request help to use them. The 1.43 rewrite also dropped specific instructions to skip preambles for fast tasks and to continue naturally after corrections. These differences plausibly explain a more generic or awkward manner. No household dialogue was retained or judged for humor.

The SDK wake sound is a separate effect tied to the [wake movement](../../reachy_companion/src/reachy_companion/app_lifecycle.py#L71). The spoken hello needs its own request and permission to play. Editing the character file alone cannot restore it.

## What happened on the robot

| Event | First visit | Second visit |
| --- | --- | --- |
| Daemon auto-start | 19:48:20 | 19:54:20 |
| Live ready | 19:48:36 | 19:54:38 |
| Microphone sending confirmed | 19:48:37 | 19:54:39 |
| SDK received tenth speaker chunk | 19:49:15 | 19:58:04 |
| Sleep tool ran | 19:53:58 | 19:58:07 |
| App stopped successfully | 19:54:13 | 19:58:22 |

Startup took 16–18 seconds from auto-start to Live readiness. The first playback markers arrived 39 and 206 seconds after readiness. Those intervals include time before anyone got a reply and cannot measure question latency. Six earlier Live starts on 20 December reached that marker in 5–6 seconds. Both observed visits closed with server confirmation. The app-stop request timed out during each shutdown, followed by a successful stop. Those timeouts came after the conversations.

### Where replies slow down or disappear

The two exchanges sampled near sleep had 1.71 and 1.96 seconds between the app reporting an accepted input and its first admitted assistant text. In the first, the SDK audio meter rose about 0.25 seconds later, roughly 2.3 seconds after the last above-threshold microphone sample. The next speech burst followed a 3.94-second gap. The sleep tool ran during this sequence. This is weak evidence for ordinary chat speed. Meter samples are periodic, the microphone hears the room, and transcript arrival differs from the physical end of speech.

There is a separate, reproducible defect in [reply timing](../../reachy_companion/src/reachy_companion/live/handler.py#L286). The seven-second deadline starts on the first accepted fragment. [Later fragments in the same turn](../../reachy_companion/src/reachy_companion/live/handler.py#L480) do not refresh it. The app discards incoming audio when the deadline expires before speech starts. It does not wait seven seconds before playing an answer.

An offline replay used a fake clock, one continuous named turn, one fragment per second and a first answer packet 1.1 seconds after the last fragment. The speaker received the packet with two fragments. With seven or nine fragments, the request was still authorized but the packet was dropped. A separate replay showed that once playback becomes inactive, a continuation can also be dropped after the 650 ms allowance expires. A tool result can renew permission. These are demonstrated failure modes. The current logs cannot establish how often either happened in the room.

### Volume and signal path

- The daemon and both ALSA playback channels agreed on **95%**, or **−3 dB**, with playback enabled. The microphone was at 100%. This matches the [saved speaker setting](../../DECISIONS.md#L401). The two visits used Bailin and the existing +5 semitone, 2 ms comb, 250 Hz modulation and +5 dB gain preset. VoiceFX code matched across 1.40.1–1.44.0. The Live playback module matched from 1.42.1 through 1.44.0.
- A saved synthetic greeting measured −23.3 LUFS before processing and −19.0 LUFS through the current chain. An offline +8 dB gain trial measured −16.1 LUFS with a −0.9 dB true peak and no full-scale samples. That leaves little peak margin. One clip cannot establish a safe setting for all speech.
- The local streaming replay produced its first nonzero block around 60 ms. On the robot, VoiceFX processed 20 ms synthetic blocks in about 3 ms at the 95th percentile. Neither observed visit logged a full speaker queue or Live command error. The robot reported no throttling, strong Wi-Fi signal and no UDP receive-buffer errors. These checks do not measure the internet path to the model.
- No calibrated room measurement was available. The app meter samples the signal sent to the SDK and saturates on louder frames. It cannot establish acoustic loudness, speaker health or how the new voice carries across a room.

## Recommended repair order

1. **Restore one brief, varied greeting on deliberate wake.** Give that greeting permission to speak only. Keep the name requirement for requests, disable actions and face recognition during the greeting, and avoid repeats on reconnect, voice change, mute or record mode. Test for microphone echo and let the caller take the floor.
2. **Keep a named answer alive through the end of the question.** Tie first-audio timing to the latest verified fragment of that request and bound it independently of tool authorization. Handle legitimate pauses within one answer without letting bystanders open another request. Add tests for long questions, pauses, overlapping speakers, stop and late tool results.
3. **Restore character within the existing privacy rules.** Bring back natural physical reactions, concise answers without filler, playful callbacks to the current exchange and warmth on serious topics. Use personal facts only when an authorized source supplies them. Compare the same scripted conversations for humor, corrections, serious responses and timing.
4. **Tune loudness separately.** Compare speech at the same listening position with the mixer held at 95%. Try a modest speech-only gain adjustment with peak limiting across quiet and emphatic samples. Leave stock wake and sleep effects alone. Measure end of speech, name recognition, first incoming audio, playback admission and SDK output separately for ordinary chat and tool requests.

## Verification and scope

The Wireless daemon and SDK were 1.13.0. The installed wheel and all 118 Python sources matched the checkout. The Live, persona, boot, memory, prompt and VoiceFX suites passed **275 tests**. The [existing greeting test](../../reachy_companion/tests/test_live_behavior.py#L224) checks that room speech cannot authorize actions. It never asserts that Live actually sends a greeting. The older boot tests exercise Realtime.

The investigation used status, filtered logs, timing and meter events, archived packages and synthetic audio. No household audio, images or transcript text were saved. I left the robot configuration and runtime code unchanged. Both visits ended through the robot’s own sleep path.
