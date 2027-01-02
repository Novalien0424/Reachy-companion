# GPT-Live on Reachy Mini

The household Wireless robot runs Companion 1.47.1 with `gpt-live-1.2`. The robot's existing project API key authenticated both Live and delegated Responses calls. The Mac only forwards the settings page. It needs neither an OpenAI key nor permission to use its own camera or microphone.

## Talk and share

The household robot has `LIVE_CONTINUOUS_VIDEO=true`. When Reachy wakes and Live connects, it sends the robot camera view to OpenAI in group, solo and record modes, including people in view. Make sure everyone present knows about the camera.

| Setting | Choose it when | How to talk |
| --- | --- | --- |
| **Solo** | Reachy starts here on the household robot. Say 「瑞奇，切到一對一聊天模式」 or use **Switch to solo** to come back. | Ask directly, including for tools, playback controls, mode changes or sleep. Anyone can say “STOP.” |
| **Group** | Several people are talking or the TV is on. Say 「瑞奇，切到多人聊天模式」 or use **Return to group**. | Use “Reachy”, “Richie”, “Ritchie”, 「瑞奇」 or a configured alias anywhere in each request. |
| **Record** | Everyone has agreed to a room summary. | Reachy listens quietly. Use a name for a summary, mode change or sleep. |

Mode changes last for the current visit, including reconnects. The next fresh wake starts in Solo. The buttons appear on the standalone local settings page while Live is connected.

In Solo, try 「幫我查一下家裡的 NAS 有哪些影片，只查不播」. Follow up with 「播第一段」 or end the visit with 「進入睡眠模式」. GPT-Live uses context to decide whether a request is for Reachy. Anyone within earshot can issue commands. Choose Group when you want a name required for each request.

1. Wake Reachy or start **Reachy Companion**. Try 「瑞奇，我手上的紙現在是哪一面？」. GPT-Live samples the video and may miss quick changes or small text.
2. Run `python3 scripts/live_settings.py` on this Mac. Keep the terminal open to see [local settings](http://127.0.0.1:17860) over SSH. The status indicator uses outgoing frame and packet counts. Closing the browser leaves sharing unchanged.
3. Click **Stop camera sharing** or say 「停止分享畫面」 to pause video for this visit. Check for **Camera paused**. Changing modes, reconnecting or changing the voice preserves the pause. Use **Resume camera sharing** to restart. Muting suspends video until unmuted. A new app visit uses the installation preference.
4. Say 「瑞奇，去睡覺」 to end the session, or let it sleep after five idle minutes. Camera frames alone never extend the visit. At [current rates](https://developers.openai.com/api/docs/models/gpt-live-1.2), five active minutes with video cost US$0.35 including audio, compared with US$0.25 for audio alone. Tools and extra transcription are billed separately.

For manual sharing, set `LIVE_CONTINUOUS_VIDEO=false` in the instance configuration and restart Companion. This is the default on other installs. In that configuration the operator can share for up to 120 seconds in solo mode. Switching mode, muting or disconnecting revokes the grant.

Face identification and 「記住我的臉」 work while video is streaming (D-070). Enrolment needs a remembering word from the caller, in that request or in the 90 seconds before it. While the camera streams, a still needs no particular words. With sharing off, a one-off request such as 「瑞奇，拍一張，看看我手上拿什麼」 can authorize a single still without starting continuous sharing: the app checks for a recent explicit camera request in the input transcript. Recognition templates stay on Reachy. Shared images can still contain faces. Live uses `store: false`. This does not change [OpenAI abuse-monitoring retention](https://developers.openai.com/api/docs/guides/your-data). A still travels to Live as one event on the data channel, which takes events up to an agreed size; the app re-encodes a larger still to fit, quality first, then size. The limit of each session is in the log as `Live data channel limit`.

## Memory

Each Live session starts with a short background message: the shared facts Reachy has been told and the notes of the last two visits, at most 600 characters (`LIVE_MEMORY_BRIEF=false` turns it off). Reachy answers from it directly. For something older it asks the backend, which looks through the shared facts and, while the robot recognizes someone, that person's facts. 「幫我記住…」 saves a fact and 「把…忘掉」 removes one. A fact saved on request is marked as asked for: it comes first in the background message, stays when the store of 60 is full and other facts have to go, and is removed only on request. A fact about 明天 or 下禮拜三 gets the day it was said. If a face was recognized, the fact is the person's and also in the shared facts under their name.

Going to sleep sends what was said to and by Reachy in that visit to the backend's model once. It returns a note of the visit, up to four lasting facts, anything Reachy was asked to remember that is not stored yet, and corrections, and the app stores them on the robot. A visit with only commands, or only TV or room talk, leaves nothing. In Solo every captioned line of the visit is part of what is sent; in Group only named requests are. Record mode is not part of this. If the robot is stopped before the note is written, it is written at the next start.

## Conversation timing

Live requests a brief, playful Taiwan Mandarin hello on the first connection of a visit. It never needs face recognition or a memory lookup. Reconnecting or changing the voice does not repeat it. Record mode, mute and `LIVE_WAKE_GREETING=false` suppress the greeting. Let the hello finish before asking the first question. Incoming speech can take priority over a pending hello.

Ordinary chat and questions about shared video go directly to Live. Earlier details from the same conversation stay available. For a previous visit, ask about a specific topic, for example 「瑞奇，你還記得上次旅行嗎？」. The backend can look up one literal phrase from that request and return up to two matching global facts of 160 characters each. This search cannot access per-person files or faces. It does not preload saved facts or turn a greeting into an identity check.

When Reachy is idle, say “Hey Richie” or “Hello Richie” and pause. Live picks a brief acknowledgment in its own words. If you keep talking, it should wait and answer the question. A name alone gives no permission to operate a device. A nearby voice never automatically flushes the speaker. Live can briefly pause or misjudge who spoke. In Solo it should follow your correction and continue through a bystander's aside. This uses conversational cues, with no speaker enrollment or identity guarantee.

GPT-Live decides when to speak and when to listen. The mode tells it whom to answer: anyone in Solo, a person who names it in Group. The app plays what Live says. It withholds speech in three cases only: after a sleep request, where only the goodbye is heard; after a spoken stop, until Live has gone quiet; and in Record mode, where only a named request opens the speaker. Tools are a separate matter: being free to talk gives no permission to act. When speech is withheld the log says `Live speech withheld` with the reason. `LIVE_MODEL_DECIDES_SPEECH=false` brings back the earlier timed windows: seven seconds after fresh input for a first answer, pauses up to seven seconds in Solo and 1.8 seconds in Group. See the [timing and interruption checks](live-tests.md).

For music, or the sound of a YouTube video, on Reachy's own speaker say so: 「用你的喇叭播 YouTube 的…」 or 「放…的歌」. This needs no TV and no home network. A request that names the speaker never goes to the TV (D-070).

In Solo, follow 「播家裡的影片」 with 「暫停」, 「繼續」 or 「下一段」. In Group, include the name each time, even during playback or a job. Clips do not advance automatically.

A standalone “STOP” or 「停一下」 in Solo clears queued speech, cancels local work and stops active Reachy playback, even from another speaker. In Group say “Reachy, stop” or 「瑞奇，停一下」. Use 「安靜」 in Solo or 「瑞奇，安靜」 in Group for speech only. A direct request to stop camera sharing can revoke consent even without the name. The operator retains mute, manual controls and shutdown. The robot can acknowledge completion of an earlier accepted job without another name. After a stop the rest of that answer is dropped until the model has gone quiet for 0.6 s, so it is not heard when someone speaks next; ask again a moment later for a new answer.

Live receives microphone audio while the visit is open, including nearby conversations. The local check limits speech and tool execution. It cannot isolate every speaker, remove overheard context from the model, or force Live to keep generating speech. In record mode room transcripts still feed the requested summary. Mute the microphone or stop the app for privacy.

When a short local speech segment occurs during playback, speech or an active job, a missing or unusable primary caption can trigger a second check. It sends up to five seconds of the same microphone audio, which may include bystanders, to [GPT-Live-Transcribe](https://developers.openai.com/api/docs/models/gpt-live-transcribe) on the same OpenAI project. It costs $0.017 per minute of audio checked and can add several seconds. This path accepts exact named stop, pause, resume or next NAS clip commands. In Solo it also accepts a standalone stop. A skip requires an unchanged playlist position and goes through the normal media queue. This check cannot authorize a new conversation or general tool use. The buffer stays in memory. Set `LIVE_CONTROL_RECOVERY=false` to disable the second check. It requires the local speech detector, the default transcription model and enabled actions. It is off in record mode.

In Group, try “Could you, Richie, pause the video?” or 「請暫停播放，瑞奇」. The app checks for the name anywhere in that request. GPT-Live uses tone and context to distinguish a direct request from a remark about Reachy. If the caption misses the name, the request can still be blocked. In Solo, Live can delegate on fresh speech before its caption arrives. A still, memory lookup or agreement to switch video sources still requires transcript evidence. Check the receiver before repeating a launch. An operation already submitted to a device or image service may still finish after cancellation.

## Wi-Fi

Hold a Wi-Fi QR code or a printed network name and password in front of Reachy and say 「幫我記住這個 Wi-Fi」. Reachy takes five photos and uses the sharpest. It reads a QR code on the robot. With no QR code the photo goes to OpenAI, and Reachy spells the password back. Say yes to save. Reachy stays on its current network and joins the new one when it is in range and the current one is not. The same holds after a restart: with several saved networks in range it takes the one it used last.

To move now, say 「切換到剛才那個 Wi-Fi」 and answer yes. The conversation pauses for up to a minute. Reachy returns to the previous network if the new one fails or has no internet, then says how it went. A new Wi-Fi request cancels a question you have not answered. Ask 「你現在連哪個網路？」 for the current and saved networks.

Reachy has to be online to hear you, so save the next place's network before you leave. In Group include the name in each request and in the yes. Forget a saved network from the robot's dashboard. This needs the Wireless robot and GPT-Live, and is not available in Record.

## Sound

The SDK plays its own `wake_up.wav` and `go_sleep.wav` when the corresponding motions run. Starting an already awake app may skip the wake sound. Live provides the words and voice. The robot applies its existing VoiceFX preset before playback, including a five-semitone pitch lift with duration preservation and a 2 ms comb filter and 250 Hz ring modulation. The preset is an approximation of the character in speech. The stock effects remain separate.

Speech starts with a 160 ms cushion so that a short stall on a busy robot is not heard as a hole in a word; `LIVE_PLAYOUT_CUSHION_MS` changes it and 0 turns it off. Each conversation logs one `Live audio health` line of counts when it closes.

With VoiceFX enabled, the speech leveler follows loudness gradually, with up to 6 dB of correction in either direction and no extra buffering. Then Live applies 3 dB of gain and a smooth peak limiter at −3 dBFS or a lower configured ceiling. Set `LIVE_SPEECH_LEVELING=false` to keep just the 1.45.0 gain and limiter. Set `LIVE_SPEECH_GAIN_DB=0` to bypass all three stages. The mixer, microphone and stock sound files are unchanged.

In **Live voice**, choose a voice and click **Apply voice**. The selection persists as `LIVE_VOICE`. A voice change reconnects Live. Continuous video resumes unless paused or muted. Bailin is the initial choice. To hear the underlying model alone, set `VOICEFX_ENABLED=false` in the robot's instance configuration and restart Companion. The 37-second listening sample at `artifacts/live/reachy-1.46-installed.mp3` includes wake, both greetings, a paused video question and a joke. Hear the two-speaker development tests in `artifacts/live/reachy-1.46-solo.mp3`. These are selected synthetic calls captured digitally before the speaker. The original comparison samples in this checkout are `artifacts/live/plain.wav` and `artifacts/live/robot.wav`. They contain the same generic greeting and are excluded from Git.

## Conversation and playback testing

See the [on-robot test notes](live-tests.md) for dialogue samples, tested skills and the remaining in-room checks. In this checkout `artifacts/live/bailin-dialogue.mp3` and `artifacts/live/tanyang-dialogue.mp3` combine the scripted caller with filtered output sent to the robot speaker. Neither includes microphone audio. The two voices generated their own replies.

The Live time tool reads the robot's clock and `HANOVA_TZ` (default `Asia/Taipei`). A slow or unavailable time service no longer blocks ordinary clock questions. A video search sends an ID to the Cast YouTube app. A family-library miss requires another caller turn before changing sources. A receiver marked unavailable for at least a minute fails the post-dispatch check early. A reachable TV still gets its full startup window.

### Google TV Streamer

Reachy uses the new Google TV Streamer for TV controls and casting. The Home Assistant scripts for YouTube, video URLs and image URLs honor this explicit receiver. Their previous default still applies to callers that omit the target. The direct video test advanced and responded to transport controls. YouTube launched the requested ID but reported buffering at zero. The new checks require a matching video and either a playing state or increasing raw position. A matching YouTube video that stays in buffering is reported as unconfirmed after at most 15 more seconds. Companion does not automatically recast it.

## Runtime and rollback

- `REACHY_LIVE_ENABLED=true` selects Live at app startup. `REALTIME_MODEL` controls only the fallback. Set `REACHY_LIVE_ENABLED=false` and restart Companion to return to the prior conversation engine. A full package rollback can use the verified 1.47.0 wheel in the robot’s private `~/.local/state/reachy-companion/release-1471-3evd0kpl/` directory. Preserve newer household files during rollback.
- The household uses `REALTIME_DEFAULT_MODE=one_on_one`. Set `REALTIME_DEFAULT_MODE=group` and restart Companion to restore Group at startup. `LIVE_SPEECH_EAGERNESS` defaults to `medium`. `LIVE_IDLE_MINUTES` defaults to five minutes or the existing shorter timeout. Activity can extend a visit. This timer is **not a spending cap**.
- [Published rates](https://developers.openai.com/api/docs/pricing) are US$0.05/minute for active audio including silence and $0.07/minute total during active video. [WebRTC startup](https://developers.openai.com/api/docs/guides/voice-latency-cost?api=live) normally bills a 15-second minimum credited toward runtime. Delegation, images and other services may add costs.
- `LIVE_ALLOW_ACTIONS=false` blocks local tool execution during a trial. Normal operation enables validated local tools with mode, transcript and availability checks. The [Responses backend](https://developers.openai.com/api/docs/guides/live-delegation) uses `gpt-6-luna` with low reasoning effort. Since 1.52.0 (D-070) Live offers email sending, Drive upload and trash, and face enrollment; a write runs only on a yes given in a later request than its read-back. Arbitrary extra MCP tools stay withheld. Exact read-back by voice and interruption history still require evaluation in the room.
- `SETTINGS_ALLOW_TAILNET=false` closes the settings page to browsers on a Tailscale address. By default the page works from the LAN address, the `.local` name, loopback and a tailnet address; a host name other than `.local` is refused by the SDK. The page has no login.
- Video uses the robot's existing SDK reader and the same [WebRTC peer](https://developers.openai.com/api/docs/guides/voice-webrtc?api=live) as audio. The enabled stream feeds the H.264 encoder at 640×360 and 5 fps. With the 1.13 Wireless SDK, a stalled reader can wait on a timestamp from the long-running daemon. Companion reopens only its own stalled reader with sink clock synchronization off. No daemon or shared SDK patch is required.
- The [migration study](plans/2026-12-20-gpt-live-1.2.md) and [evaluation protocol](plans/2026-12-20-gpt-live-evaluation.md) document the original baseline. D-051 through D-056 record the deployment and timing changes. To verify a running app without activating media, run `python3 scripts/live_settings.py --check`. To verify an installed package, use `python3 .agents/skills/reachy-mini-status/scripts/status.py --verify-package`.
