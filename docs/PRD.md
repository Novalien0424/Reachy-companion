# PRD — Reachy Companion

Reachy Companion is the app that makes a Reachy Mini Wireless a household
companion. You talk to it in Chinese, and it looks at you, reacts with its
body, looks when asked, finds things out, plays the family's videos and music,
and acts on the house.

This file says what Reachy does and the rules it is built under.
- **Build state:** `progress.md` and `feature_list.json` (each capability's
  verification state).
- **The reasons behind each rule:** `DECISIONS.md`.
- **The original long PRD** (user stories, journeys, architecture) is in git
  at `bb0291f`. The section numbers that `DECISIONS.md` and older plans cite
  refer to it.

## Goal

The project answers one question: does a fast, interruptible, tool-using
realtime voice model, placed behind an expressive body, feel categorically
different from a smart speaker? The gap it targets is presence, not
intelligence. Latency, turn-taking, gaze and physical reaction have to be good
enough that people stop adapting to the machine.

**Users:**
- **A family at home.** Several people may be in the room. They speak Chinese,
  and Reachy follows whatever language a person opens with.
- **A developer** adding a capability without touching the conversation
  engine (`docs/adding-a-skill.md`).

## What Reachy can do

The following describes the product goals. See [Live deployment](live.md)
for the current subset, including restrictions on confirmation, enrollment
and interruption history.

### Converse

- **Voice.** Speech to speech on `gpt-live-1.2`, in a voice of its
  own: an on-device character filter (pitch-shifted, duration kept, with an
  off switch).
- **Persona.** The persona is the operator's. It lives in `persona.md` on the
  robot and changes without a rebuild.
- **Three ways of taking part,** switched by voice:
  - **多人 (group)** requires Reachy’s name anywhere in each request,
    including follow-ups. GPT-Live judges whether the speaker is talking to
    Reachy or about Reachy. Nearby conversation must leave ongoing work alone.
  - **一對一 (one-on-one, household startup mode)** lets GPT-Live decide when
    to answer or use any available tool without a name, including during playback.
    Anyone in the room can give a command. A standalone “STOP” from a bystander
    stops speech, work and active playback. Chatter or a cough alone does nothing.
  - **紀錄模式 (record):** Reachy stays silent and keeps notes of everything
    said. 「瑞奇幫我總結」 reads back a summary, and leaving the mode wipes the
    notes.
- **Silence.** Reachy stays quiet when nothing is meant for it: silence,
  noise, TV sound, people talking to each other.
- **Slow work.** It says a short lead-in before work that takes a while (a
  search, music, a remote tool), and does fast actions without one.
- **Clock.** It knows the time and the date.

### Move

- **Face tracking.** It follows the face in front of it from the moment it
  wakes. The model is not involved.
- **Reacting.** It moves while it speaks, and its antennas take a listening
  pose on the first syllable it hears.
- **Gestures on request.** It plays emotion reactions from the official
  library alongside what it says, and it dances on request. It also turns its
  head on request, or keeps it on you (「抬頭」, 「一直看著我」), and stops
  moving when asked.

### See and recognize

- **Pictures on request.** It takes one picture when asked and describes it:
  what someone is holding, what colour it is, how they look. It can turn
  toward a direction first (「轉到右邊去看看有誰」). A still grants no ongoing camera access.
- **Shared video.** With the household preference enabled, Live receives
  video in all modes while awake and unmuted. Explicit camera stop pauses
  sharing for the visit, including across reconnects. Five idle minutes put
  Reachy to sleep. With this preference disabled, a manual solo grant expires
  after 120 seconds. The local settings page shows sharing state and controls.
- **Faces.**
  - **Live recognition** requires pausing sharing and uses the local registry on an addressed request.
    Live keeps enrollment and automatic face-based greetings disabled.

  - **Privacy:** recognition runs on the robot, and recognition
    buffers and face signatures stay local. Shared video and requested
    pictures may include people in view.

### Remember

- **Facts about people.** It saves facts people tell it and forgets them on
  request. While someone is recognized, the facts go into that person's own
  record, and Reachy brings them up on later visits.
- **Asked to remember, it remembers.** A fact someone asks Reachy to keep is
  marked. It leaves a full store last, only a request to forget removes it,
  and the next visit starts with it. A fact that names a relative day gets
  the day it was said. A recognized person's fact is also kept in the shared
  store under their name, so it is there whoever wakes Reachy. A request the
  helper did not save is caught when Reachy goes to sleep.
- **Memory from the first second.** A Live visit starts with the shared facts
  and the last two visit notes in view, within 600 characters, and Reachy
  looks up anything older on a question.
- **Visit notes.** Going to sleep writes down the visit whether or not anyone
  was recognized: a short note, up to four lasting facts people shared,
  anything it was asked to remember and had not saved, and corrections to
  earlier facts it picked up itself. A recognized person also gets their own note.
  Passwords, addresses, payment details and health diagnoses are never kept.
- **People backend.** A Mac-side backend (`companion_backend/`, home network
  only) manages people:
  - enrollment from photos;
  - curating the facts;
  - a push to the robot;
  - a previewed import of what the robot learned.

### Find out and act

- **Web search.** It searches the web unprompted when an answer needs today's
  facts. The time and date come from a separate tool. Both are Pollen's MCP
  tool Spaces.
- **Home control.**
  - **Devices:** it controls Home Assistant devices on an allowlist, for
    example the TV.
  - **Read-back:** it reads the device's state back before saying the action
    worked.
  - **Away from home:** house actions are refused on positive evidence that
    the robot is on another network.
- **Music** on its own speaker: play, pause, resume, stop.
- **The living-room TV:**
  - the family's own videos from the NAS. A trip or place video is found and
    played in one step. When nothing fits, Reachy asks before trying YouTube;
  - YouTube;
  - a picture Reachy draws with AI.
  - away from home with no Chromecast, a smart TV that answers DIAL (a
    Samsung, for one) takes YouTube videos, with pause, resume and stop. When
    YouTube is closed on it, such a TV may first ask on its screen to allow
    the connection, and Reachy then says what to press. It
    cannot show family videos or pictures (D-074).
- **Google Drive:** list recent files, move one to the trash, upload a camera
  photo.
- **Email.** It reads the recipients, the subject and the whole body back word
  for word, and sends only after a yes.

### Look after itself

- **Wake and sleep.** A touch on the antennas wakes it. Live gives one brief, generic greeting per visit outside record mode, unless muted or disabled. The greeting grants no tool or follow-up permission. 「睡覺吧」 gets a
  goodbye; then Reachy lies down and the app stops.
- **Install.** It installs as a managed app under the robot's own daemon. Each
  wake picks up the newest NAS video index.
- **Wi-Fi.** It rejoins Wi-Fi on its own after a drop (a watchdog, proven on a
  real drop).
  - **Learn a network.** Asked to, it photographs a Wi-Fi QR code or a printed
    name and password, uses the sharpest of a few photos, reads the network
    back and saves it after a yes. Saving keeps the current connection.
  - **Switch.** Asked to, it joins a saved network and returns to the previous
    one if that fails.
  - **Report.** It says what it found, what it saved and how a switch went.
- **Missing services.** It starts normally with any optional service missing.
  A tool whose configuration is absent says it is unavailable.

## Acceptance

The POC succeeds when five demonstrations work reliably in front of a person:

1. **Conversation:** a multi-turn Chinese conversation in which the person
   interrupts Reachy mid-speech with “STOP” in Solo or “Reachy, stop” in Group.
2. **Expression:** a fitting physical reaction during conversation.
3. **Vision:** Reachy correctly describes an object it is shown.
4. **Web:** a question about today triggers a search the person didn't ask
   for.
5. **Skill:** one real home device changes state on request.

**Status:**
- Demos 1–4 passed on the simulator on 2026-08-17.
- Demo 5 passed live on the robot on 2026-10-30 (TV on and off, read back).
- The formal in-room run of all five, `docs/five-demo-checklist.md`, is still
  pending (`DEMO-1`…`DEMO-5`).

Everything else in "What Reachy can do" is additive to these five. Several
capabilities are built and in daily use but not yet formally verified;
`feature_list.json` says which.

## Known limits

- **TV sound** can be taken for a person speaking to Reachy.
- **On good news,** Reachy sometimes reacts or dances without saying anything.
  The operator chose to leave the dance case as it is.
- **The daemon's own app stop** sometimes sticks, and a daemon restart clears
  it.
- **After a video-library miss,** Reachy occasionally says nothing found
  without offering YouTube.

## Rules

- **Live voice and vision.** The household robot uses `gpt-live-1.2`
  with a fixed `gpt-6-luna` Responses backend for delegated work (D-051).
  The operator can select `gpt-realtime-2.1` for rollback.
- **Conversation boundaries.** In Group, Companion checks for the name
  anywhere in the current request, including controls and follow-ups (D-062). In Solo, GPT-Live
  uses context for conversation and tool use (D-061). Never ask for a wake word
  in Solo. When idle, acknowledge a caller who pauses and listen if they continue.
  A request to stop sharing video can always revoke consent.

- **Movement runs without the model.** Tracking, idle motion and arbitration
  run on the official Reachy code. The model triggers expressions; it doesn't
  steer motors.
- **Reuse first.** Check the [official SDK and Conversation App](../AGENTS.md#reuse-first)
  before writing new hardware code. Keep the diff against upstream small.
- **Irreversible actions need a yes in code.** Email and Drive trash get a
  read-back and the person's yes, within a short window. The confirmed call
  runs the action that was read back, not new arguments.
- **Privacy:**
  - only requested stills or explicitly shared video go to OpenAI for vision;
  - a Wi-Fi password in a QR code stays on the robot. A printed one is in the
    requested photo and is spoken back for the yes;
  - face recognition templates stay on the robot;
  - secrets live in `.env` files, never in source;
  - no tool text carries a personal identifier.
- **The robot stays the robot's.** Deploys are app-only, and the daemon is
  the robot's infrastructure.

## Non-goals

**Out of scope:**
- a generic agent platform or plugin marketplace, or a Skill SDK;
- dynamic selection among backend models;
- a long-term memory architecture or an identity system beyond the bounded
  stores below: the per-person store, and the shared store of at most 60
  short facts with its start-of-visit brief and sleep-time consolidation
  (D-072, on the owner's request);
- always-on video sharing;
- a new motion engine or custom motor control;
- mobile or desktop apps;
- production observability;
- enterprise security or authorization systems;
- OAuth flows or an MCP management UI.

**Promoted, under bounded constraints:**
- **Face recognition (2026-08-18):**
  - it reuses the SDK's face detector and adds one model and no new
    dependencies;
  - it runs on the robot only;
  - it is one check at wake plus explicit requests, never a running loop.
- **Per-person memory and the Mac backend (2026-08-28):**
  - the robot gets no new subsystem, only a sibling JSON store;
  - photos never reach the robot;
  - all management lives on the Mac, which treats the robot's stores as a
    rebuildable copy;
  - design: `docs/superpowers/specs/2026-08-28-person-memory-and-backend-design.md`.

**Removed by operator decision (D-039):** Google Calendar, Google Tasks and
Notion.
