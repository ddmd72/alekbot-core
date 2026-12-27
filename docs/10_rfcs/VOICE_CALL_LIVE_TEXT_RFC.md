# RFC: Live call text on the web call screen

**Status:** Accepted (owner decisions recorded 2026-11-08, §8), amended 2026-11-16 (§8). Built: S1 (relay pacer, adapter deltas, barge-in cut, line/snapshot frames, `text` feature; text panel on both mode pages), S2 (interpreter Show view), S2a (save as file), the closed listening text of a tutor call (§4.12, switched off), the learner's button that puts the text away (§4.13, 2026-12-27). Probe P1 not run: the barge-in cut is the relay's alone (§4.3). P2 (ear lag) at the first UAT call. Not built: S3–S5.
**Date:** 2026-11-08
**Owner:** Dmytro
**Milestone:** Voice — modes, next

**Related:** `VOICE_WEB_TRANSPORT_RFC.md` (the page, the SFU, the relay), `VOICE_MULTI_PROVIDER_RFC.md` (turn ownership),
`decisions/lelik_voice_modes.md` ("on-screen text" is its listed next step), `decisions/voice_xai_protocol_probe.md`,
`decisions/deep_research_drive_copy.md` (the drive save that save-as-file shares, §4.11).
The control-channel RFC (branch `docs/voice-control-channel-rfc`, being written in parallel) owns the page↔relay socket;
this RFC only names what rides on it. No POC exists: the production code is the spec, plus the xAI probe of
2026-11-08 (12 runs, the full event stream of `grok-voice-3.0`, two of them quoted in §2).

---

## 1. Problem

During a web call the screen shows only "Live" and a timer. In the two modes that is the weak point:

- **Interpreter.** The person across the table hears a translation once. Text they can read (and re-read) is what
  a printed phrasebook gives and a voice does not.
- **Spanish tutor.** A learner keeps up far better reading the sentence they hear, and seeing what the recogniser
  understood of their own Spanish is pronunciation feedback.

Today nothing reaches the page during a call. The adapters map only whole utterances — the caller's
`conversation.item.input_audio_transcription.completed` → `user_transcript`, Lelik's
`response.output_audio_transcript.done` → `model_transcript` (`src/adapters/xai_realtime_adapter.py:147-150`,
`src/adapters/openai_realtime_adapter.py:254-257`). The relay concatenates them per turn
(`src/services/voice_session_service.py:406-424`) into `VoiceCallBuffer` (`src/domain/voice_call_buffer.py:28-30`) and
sends the whole transcript to the main service once, at call end (`voice_session_service.py:282-287`).

## 2. What the provider actually gives (xAI probe, 2026-11-08)

| Fact | Evidence (probe runs `q1_both`, `q4_note_run2`) |
|---|---|
| Lelik's text streams: `response.output_audio_transcript.delta`, one per phrase of ~3–4 s of speech | 9 deltas over a 32 s reply; 5 over a 14 s reply |
| Each delta carries `start_time` (seconds into the reply's audio) and a `rid` shared with its audio chunks | `start_time` 0, 2.24, 5.44, 8.96 … lands 70–110 ms after the summed audio before it (2.17, 5.35, 8.87 …) |
| Generation runs 11–15× faster than playback | 32.3 s of audio arrived in 2.1 s; 14.1 s in 1.25 s |
| A delta arrives with or before its audio, never after | `q4_note_run2`: the 2nd phrase (`start_time` 1.92) arrived at 7.951, its audio at 8.135 |
| The caller's text has **no deltas**: only `…transcription.completed`, at the commit | 0.5–1.9 s after `speech_stopped`, in the same millisecond as the reply's first item, 0.3–0.4 s before its first audio |
| The recogniser is separate and errs where the model did not | heard "latest news about **Sad** James Webb"; the reply was right |
| Built-in search (if ever enabled) shows up only as `function_call` items **after** the spoken reply | the delay is visible only as a later first audio (2.19 s vs 0.70 s) |

Not covered by the probe: what xAI sends when the caller interrupts (§9, P1).

**Consequence.** "Text ahead of the audio" is not a few hundred milliseconds: the whole reply's text is on the relay
seconds before the caller hears its second sentence. Showing text on arrival would print 30 s of speech at once and
print words the caller may never hear (barge-in drops the queued audio, `voice_session_service.py:346-349`).
**Text must be released by the playback clock, not by the provider.**

## 3. Goals and non-goals

Goals: (1) the caller's words and Lelik's words on the mode pages, live, in step with the voice; (2) never show as
said what was not played; (3) the interpreter can show a translation to the other person; (4) nothing new persisted:
the one write is save-as-file (§4.11), which persists only the file the owner asks for, where they ask for it.

Non-goals: the control channel itself; changing the main page `/cabinet/call` (owner decision, §8 Q2); a stored
or shared transcript (the record stays `/voice/submit-transcript`); a server-kept copy of the lines (rejected,
2026-11-16: a TTL'd store for one button); phone calls (no screen); editing recognised text.

## 4. Design

### 4.1 What text, per mode

| Page | Lelik's lines | Caller's lines | Extra |
|---|---|---|---|
| Interpreter | yes, main text | yes, secondary, "as heard" | "Show" view (§4.8); "Ask Lelik" answers as Lelik blocks (§4.8) |
| Tutor | yes, main text, except a closed listening text (§4.12) | yes, secondary, "as heard" | marked corrections need a model tool (§8 Q6) |
| Main `/cabinet/call` | unchanged in v1 | — | opt-in later only if the owner wants it (§8 Q2) |

Modes are xAI-only (`decisions/lelik_voice_modes.md:28-30`), so v1 needs only the xAI deltas. OpenAI matters only if
the main page gets text.

### 4.2 Timing: the relay paces text by what was played

The relay already owns the playback clock. On a web call `_pace` sends one 20 ms frame to the SFU per tick and records
it as played (`src/handlers/sfu_stream_handler.py:237-261`, `PlaybackTracker.record_played`,
`src/domain/voice_playback_tracker.py:33-40`); `VoiceSessionService` notes where each reply item starts in that byte
stream (`voice_session_service.py:393-396`). Text is timed against the same counter:

- New pure domain class **`LiveTextPacer`** (one per call). Each Lelik delta is stored with an **anchor**: the byte
  offset at which its audio starts = `item_start_bytes + start_time × bytes_per_ms` when the provider gives an offset
  (xAI), else `playback.sent_bytes` at the delta's arrival (OpenAI, any provider without offsets: the text then leads
  by at most the audio still queued for that one phrase).
- In a reply spoken slower or faster than usual (`decisions/lelik_voice_modes.md` § The speed of his voice) it is not known
  whether xAI's offsets are stretched with the voice, so the anchor is held between two certain bounds: not before
  `playback.sent_bytes` at the delta's arrival (a phrase comes with or before its own audio), and, once the reply has
  ended, not after its last byte. So nothing whose audio had not come is shown or kept as heard. At the usual speed the
  offset is taken as it is.
- A pacer task in `VoiceSessionService` (the `_play_cue` pattern, `voice_session_service.py:553-586`; 100 ms tick)
  releases every phrase whose anchor ≤ `playback.played_bytes`, coalesced into one message per tick.
- Granularity is the phrase (subtitle-like: a phrase appears when its first word is played). Word-by-word reveal is
  a page-side option later: the pacer can attach the phrase's duration (next anchor − this one).
- "Played" is "sent to the SFU". The ear hears it after the SFU and the browser's jitter buffer — unmeasured; probe
  P2. A `LIVE_TEXT_LAG_MS` knob (`os.getenv`, default 0) shifts the release if the text visibly leads the voice.

Port change: the adapters gain `model_transcript_delta` `{item_id, text, audio_offset_ms|None}`, and `user_transcript`
gains `item_id`. The `.done` events keep feeding `VoiceCallBuffer` unchanged.

### 4.3 Barge-in

The cut must be ours whatever the provider does: at 11–15× generation, the reply is usually fully generated before
the caller interrupts, so the provider cannot know which part was heard.

- On interruption the relay calls `pacer.cut(playback.played_bytes)` **before** `clear_outbound_audio()`. Order
  matters: the SFU clear marks everything as played (`sfu_stream_handler.py:268-272`), the same trap the RELAY path
  already avoids by reading `heard_ms` first (`voice_session_service.py:444-451`).
- Both clear sites get the cut: PROVIDER (xAI) at `voice_session_service.py:346-349`, RELAY (OpenAI) inside
  `_barge_in`. The cue-tail clears (`:358-359`, `:389-391`) carry no reply audio; web calls have no cue anyway
  (`SfuStreamHandler` passes no `send_cue_audio`, `sfu_stream_handler.py:128-134`).
- Unreleased phrases are dropped; the line ends with `status: "interrupted"` (the page adds "…"). A phrase already
  released stays whole, though its tail may not have played: at most ~3–4 s of text, acceptable for subtitles.
- OpenAI's `conversation.item.truncate` (`openai_realtime_adapter.py:291`) removes the unheard transcript in OpenAI's
  context but never returns the cut text; it is no help for the screen. xAI's behaviour is probe P1.

### 4.4 The caller's lines: "as heard"

- Order is fixed by the relay, not by arrival: the caller's line id is allocated at `speech_stopped` (on xAI the reply's
  `response.created` comes before `input_audio_buffer.committed`, so allocating at the commit would put the caller's
  line under Lelik's; `turn_committed` only allocates when no line exists yet for its item), Lelik's at
  `response_created`; a line's text fills in when it comes. On OpenAI the transcription may finish after Lelik starts
  speaking; the caller's line still sits above his reply. An empty transcript removes the line.
- Shown in the secondary colour, smaller, with a one-time hint "as the recogniser heard it". No editing (the model
  heard the audio, not this text; an edit would change nothing).
- Shown immediately on arrival, not paced: the caller has already said it.
- Echo during the greeting (`voice_session_service.py:166-173`) can appear as a caller line; accepted.
- Later improvements (§7 S5): a language hint or key terms for the recogniser, if xAI's input transcription accepts
  them (unverified; OpenAI's transcription takes `language` and `prompt`).

### 4.5 Thinking, Alek, search

A `status` message, derived from state the relay already keeps (`_CallState`, `voice_session_service.py:81-121`):
`listening` (caller speaking), `thinking` (response active, no audio yet), `speaking`, `asking_alek` (a delegation in
`state.delegations`, no reply audible), `sent_to_chat` (an errand dispatched; a short-lived chip). The page shows a
one-line status under the title, replacing "Live". The delegation's query is **not** shown: it is model wording, and
the interpreter's screen is read by others. Built-in search (not enabled today) would only lengthen `thinking` (§2).

### 4.6 Delivery: the control channel, not a poll through the main service

**A — control channel (recommended).** The relay pushes JSON text frames on the page↔relay websocket of the
control-channel RFC (same relay process; ticket-bound short-lived token minted by main). The pacer, the barge-in cut
and the socket are in one process; nothing leaves the relay but what was played.

**B — relay → main → ephemeral store → page poll.** The relay POSTs each released batch to a new main route (OIDC,
like `/voice/submit-transcript`); main appends to `voice_web_call:{call_id}` in `FirestoreEphemeralStore`
(the record of `src/web/voice_web_call_app.py:127-130`); the page reads new lines through the 2 s status poll
(`src/web/static/call.html:810-828`, `voice_web_call_app.py:197-205`).

| | A | B |
|---|---|---|
| Text behind the voice | ~0.05 s + ear lag | 0.1–2.3 s (release + POST + write + poll) |
| New moving parts | one message type on a channel that is coming anyway | a route, a ticket→call index, a writer task in the relay's hot loop |
| Limits | none at this rate | Firestore sustains ~1 write/s per document: one call's lines are near it |
| Auth | the channel's token | existing Cabinet JWT + owner check (`voice_web_call_app.py:33-37`) |
| Page reload | snapshot on reconnect (§4.9) | free (lines are in the store) |
| Cost | none measurable | ~1 POST + 1 write per phrase, 1 read per 2 s: cents per call-hour |

B is viable only as "captions that trail the voice by up to 2 s"; it cannot be in step, and it moves call text through
Firestore for no gain. **Recommendation: A.** If the control channel is rejected or slips far, §8 Q1 asks whether to
build B as a stopgap.

### 4.7 Messages (relay → page, `v: 1`)

```json
{"v":1,"seq":41,"type":"line","line":"l7","who":"lelik","op":"append","text":"Esta pomada é para queimaduras"}
{"v":1,"seq":42,"type":"line","line":"l7","op":"end","status":"done"}          // or "interrupted"
{"v":1,"seq":43,"type":"line","line":"l8","who":"caller","op":"set","text":"How often should I use it?"}
{"v":1,"seq":44,"type":"status","state":"thinking"}
{"v":1,"seq":45,"type":"snapshot","lines":[{"line":"l1","who":"lelik","text":"…","status":"done"}],"state":"listening"}
{"v":1,"seq":46,"type":"line","line":"l9","who":"caller","kind":"ask","op":"set","text":"…"}
```

- `seq` is monotonic per call; the page drops any `seq` ≤ the last applied. Line ids are relay-made (`l1`, `l2` …),
  never provider ids.
- Every (re)connect gets one `snapshot` (the last 50 lines, ≤ 20 KB) and then live messages. No replay protocol:
  the snapshot is idempotent, so dedup is "replace the view".
- `kind: "ask"` marks both lines of an "Ask Lelik" exchange (the page draws them as a Lelik block, §4.8): the caller's
  utterance the relay marked with the ask note (`voice_session_service.py:555-558`) and Lelik's reply while the latch
  is `active`. Absent on every other line; snapshot lines carry it too.
- `closed_text` and the snapshot's `closed_texts` (tutor calls only) mark a listening text whose words are kept back
  (§4.12).
- Nothing goes page → relay for this feature. Whether the text is on the screen is a feature of its own, `text_view` (§4.13).

### 4.8 The page

Built into `call.html` behind `window.VOICE_MODE`, the way the mode label already is (`call.html:400-410`), so the
main page stays byte-for-byte the same in behaviour.

- **Layout while live** (`.screen`, max-width 420 px, `call.html:105-116`): the identity block shrinks to one row
  (48 px avatar, title, status), the text panel takes the middle (`flex: 1`, scrolls), the call button stays in the
  thumb zone. Before and after a call the page looks as today.
  On the interpreter page the call row has two side slots of equal width (`#call-slot-left`, `#call-slot-right`,
  built with the Speaker switch, `call.html:1280-1292`) that keep the call button centred: left holds the Speaker
  button (`decisions/lelik_voice_modes.md`), right holds the "Show" button.
- **Text:** the translation (Lelik's line) is what the reader came for, so it is large: `--text-main`, 20 px / 1.4;
  the source as heard (the caller's line) is small and muted: `--text-muted`, 17 px, a small "You" label. Sizes via
  `font: -apple-system-body` scaling so iOS Dynamic Type applies. Colours are the page's existing light and dark
  tokens only (`call.html:24-62`; the page follows the phone's theme), no new palette. Readable at arm's length on a
  phone is the target; P2 includes a look at it.
- **Lelik blocks** (interpreter): an "Ask Lelik" exchange is Lelik talking to the caller, not a translation, and must
  not read as one. Lines with `kind: "ask"` (§4.7) render as one distinct block labelled "Lelik": the question small
  and muted, the answer at normal size.
- **Scroll:** sticks to the bottom; if the user scrolls up it stops following and shows a "Latest ↓" pill. At most 50
  lines in the DOM.
- **Interpreter "Show" view:** the card the other person reads across the table. Opened by the "Show" button in the
  right slot or a tap on any translation line. It shows the latest translation at ~34 px, high contrast, with its
  source small above it, and follows new lines live (Lelik blocks are not translations and are skipped). It stays
  open until its explicit "Back" button: a stray tap by either person must not close it. "Flip" rotates it 180° for
  the person opposite.
- **Accessibility:** the panel is `role="log"` with `aria-live="off"`: a screen reader speaking every line would talk
  over Lelik. Status text stays as it is. `prefers-reduced-motion`: no reveal animations.
- **XSS:** text is model and recogniser output; it is set with `textContent` only, never `innerHTML`.

### 4.9 Lifecycle

- **Backgrounded / locked (iOS):** a backgrounded web call is out of scope (`VOICE_WEB_TRANSPORT_RFC.md` §3; Wake
  Lock keeps the screen on, `call.html:768-780`). If the socket drops while hidden, the page reconnects on
  `visibilitychange` and the snapshot restores the view.
- **Reconnect:** the channel's own; this feature needs only the snapshot.
- **Resumed provider session** (proposed in parallel): the pacer and the line list live in the relay's per-call
  state, not in the provider session, so a resumed session continues the same lines. A relay restart loses them.
  The built resume is a re-dial, which is a new call: it starts with a fresh pacer and a fresh line list.
- **Call end:** the text stays on screen until the next Call tap or `pagehide`, then is cleared. Never written to
  `localStorage`; the canonical record stays `/voice/submit-transcript`. Modes get no after-call summary
  (`decisions/lelik_voice_modes.md:35-38`), so the only ways to keep a lesson or a conversation are the owner's own
  buttons after the call: "Copy text" (§8 Q5) and save as file (§4.11).
- **Lines kept for the end:** the page keeps every line of the call in memory (a list, never storage) up to the
  save cap (§4.11); the 50-line DOM cap is a rendering cap only. A `snapshot` replaces the view and merges into the
  list by line id. A page reload keeps only what the snapshot brings back (the last 50 lines).

### 4.10 Security, tenancy, logging

The channel's token is bound to the call's ticket and its owner (control-channel RFC); a socket only ever receives
its own call's lines. Text is never logged: log lines carry counts and lengths with `fingerprint(ticket)`, as today.
No secrets or ids in messages beyond the relay's line ids. Rate: xAI ~0.3 messages/s per speaking side plus status;
the 100 ms tick caps any provider at 10/s.

### 4.11 Save as file (owner decision 2026-11-16)

A mode call leaves nothing behind (no summary to chat or memory), yet a lesson or a translated conversation is often worth
keeping. The owner keeps it by an explicit act after the call: two buttons next to "Copy text" on both mode pages,
**"File to drive"** and **"File to chat"**. The result is always a file, never a chat message.

**Source: what the page shows.** The page sends the lines it holds (§4.9) to one new route; nothing is read from the
relay or a store. The call record is deleted at hang-up (`voice_web_call_app.py:297-317`, every route resolves it
through `_owned`, `:81-82`), so the route is keyed by the Cabinet user (`g.user_id`), not by a call id. Consequences
by construction: nothing new is persisted server-side, and what barge-in cut (§4.3) is not in the file.

- **Page language:** the call pages show their texts in the owner's UI language from his settings (the language the
  server uses for the folder and summary below), read from `GET /api/voice/ui-language` after the first render; until it
  answers: the last server language stored in `localStorage`, the phone language, English.
- **Route:** `POST /api/voice/call-text/file`, Cabinet JWT. Body: `target` (`drive` | `chat`), `mode`,
  `duration_s`, and `entries` in display order, each a translation pair `{source, translation, interrupted}` or a
  Lelik block `{question, answer}`. Capped (512 KB body, 2,000 entries; over → 413, malformed → 400). It trusts the
  entries as the owner's own text: it writes only into the caller's own drive or chat. Text is never logged (counts
  and bytes only, §4.10). Pinned in the offline URL map like every route (`src/web/CLAUDE.md`).
  *Built later (2026-12-11):* a third target, `project`, for a tutor call bound to a Learning project: its entries may
  also hold Lelik's private notes `{note}`, no summarizer runs, and the file goes to the project's channel and
  workspace and queues the project's call review as a worker task, so the page gets its answer in seconds (409
  `no_project` without an open bound project). Its design and
  wiring are in `docs/05_building_blocks/project_channels/ENGINEERING.md` § 16.
- **One service** (`services/`) orchestrates through what exists, by constructor injection:
  - **Title and summary:** the existing `LelikSummarizerAgent` through `CompanionExtractorPort`
    (`composition/companion_extractor_runner.py:60-105`), its output extended by one `title` field. Its `records`
    (always `[]`, `lelik_summarizer_agent.py:93`) are ignored here, and nothing on this path writes memory or history.
    Each mode reads its own prompt, because its turns mean something else (an interpreter's are two people and the
    translations, a tutor's a learner and the lesson): the service passes `CALL_FILE_SUMMARIZER_TYPES[mode]`
    (`src/domain/voice_mode.py`) as the companion type; the runner maps it to the profile `lelik_summarizer_interpreter`
    or `lelik_summarizer_tutor` on the same agent and agent type (tier, provider, output token) and sends the owner's UI
    language (`resolve_ui_language`, USER → ACCOUNT → SYSTEM) as an `owner_language` block, so the note is in the
    owner's language, never the one the transcript leans to. The companion call keeps `voice` and its own profile.
    Each turn the summarizer reads keeps what the page knew (`summarizer_turns`, `src/domain/call_text_file.py`): `kind`
    is `ask` for an "Ask Lelik" block (the owner's question and Lelik's answer, never a translation) or `exchange` for
    a heard line and Lelik's line after it, which also carries `interrupted` (Lelik was cut off, the line is incomplete).
  - **The file:** a pure domain renderer builds the `.md`: title, date and time, duration, summary, then the entries
    (source small → translation; Lelik blocks labelled "Lelik").
  - **The name:** `deep_research_drive_filename` (`src/domain/deep_research_drive_copy.py:63-70`) generalised to
    `<stamp> <title><ext>` and shared by both callers: deep research keeps its date stamp and `.html`; the call file
    gets date and time (`YYYY-MM-DD HH.MM`, drive-safe) and `.md`. The time is the call's start (now − duration) in
    the user's timezone, as deep research reads it (`deep_research_drive_copy_service.py:122-129`).
- **Chat:** `UserNotificationService.notify_file_bytes` (`user_notification_service.py:692-777`): it uploads the file
  and appends no session history, so the consolidator, which reads only what history overflows into its queue
  (`overflow_routing_service.py:94-100`), never takes the file for the owner's words. The interpreter's "never reports
  to chat" rule (`voice_control_plane_app.py:188`) is about the call reporting on its own; this is the owner's act.
- **Drive:** the save steps inside `DeepResearchDriveCopyService._save` (primary connection → write folder → save →
  canonical path, `deep_research_drive_copy_service.py:99-120`) move into one `UserDriveService` method used by both
  deep research and this path; the deep research opt-in toggle stays in its own service. The call file goes to
  `Inbox/<voice calls folder>` under the primary's write folder (owner decision 2026-11-16), passed to the save as its
  `folder` (`save_to_primary(..., folder=)`; the Inbox itself is the save's default destination, MULTI_DRIVE_RFC D7).
  `<voice calls folder>` is the `CALL_FILES_DRIVE_FOLDER` UI string in the owner's UI language ("Voice calls",
  "Голосові дзвінки", "Appels vocaux", "Llamadas de voz"). The save creates the folder when it is missing and reuses it
  when present. Changing the UI language later starts a new folder in the new language; the old one stays. If the UI
  language cannot be resolved the save fails (`failed`), never falling back to another language's folder. The page answers with the saved path or a short failure line.
- **The drive button is shown only when it can work:** a primary drive that is writable and has a write folder. The
  check is the one the save itself refuses on (`capabilities.writable` and `write_folder_id`,
  `user_drive_service.py:382-388`), exposed as one predicate on the same `UserDriveService`. The page learns it from
  the start-call response (`POST /api/voice/web-call`, today `{call_id, sdp}`, `voice_web_call_app.py:249`) as one
  boolean. The check never fails the start (an error reads as false); the save can still be refused later (a
  connection gone, a folder the policy refuses) and then shows its failure line.
- **Summarizer output change:** the summarizer has no output-format token today; it returns plain text by design
  (`lelik_summarizer_agent.py:12-16`, profile `prompts_snapshot/profiles/lelik_summarizer.yaml`). Adding `title`
  makes its output structured, so it follows the output-format standard (`src/adapters/CLAUDE.md`): a new
  `OUTPUT_FORMAT_LELIK_SUMMARIZER` token (ships by token upload) and `{title, summary}` parsed with retry. The
  end-of-call summary of the companion call keeps reading `summary`. The code and the token ship in one release
  window; a gap between them fails that summary into its existing alert (`voice_control_plane_app.py:339-359`).

### 4.12 A listening text stays off the screen until it is opened

The page prints what Lelik says, so in a lesson a task for the ear alone was a reading task. In a tutor call Lelik can
therefore close a text: while he reads it the page shows a "Listen" mark in its place, his questions on it are printed
as usual, and the text appears where the mark stood once the learner has answered.

**The contract with the model: the words travel before the voice.** Two tools, `close_listening_text(text)` and
`open_listening_text()` (`src/domain/voice_listening_tools.py`). No provider speaks after a tool call by itself: the
relay answers the call and starts the next reply when the response ends, and the reading is that next reply. So a call
made before the reading is answered before the first word of it exists. And since the relay holds the words, it finds by
itself where the text ends and that a question is not the text. Every further reading, whole or in part, is closed again
by a call of its own; matching by words is only the net under a call that was forgotten. A pair of "start" and "stop"
calls was rejected: a call arrives when it is generated, seconds before the speech of its response has been played, and
on xAI after that speech.

**A call without the words is refused** and closes nothing: nothing readable in it, or not one sentence (a title). The
answer asks for the exact words. Keeping the whole next reply back instead was considered and rejected: an ordinary answer
in that place would be taken for the text, and the reading itself would then be printed whole. The text's own last full stop
may be missing.

**Which reply follows the call** is decided when the response that made it ends. One is started when the text was not
read in that response, or was the last thing said in it (the questions are still to come); none when the response read
the text and went on, or when the learner cut it, since their own turn gets the reply. A refused closing call starts a
reply, and so does an opening call, accepted or refused, that is all a response did: each at most once per turn of the
learner, so a partner who repeats a call is not asked for reply after reply.

The relay declares the tools itself, and only on a tutor call that has live text, because the text is kept back in that
call's pacer: no other call is offered them, and the main service and the relay need not agree on a version. **The switch
is off by default:** `VOICE_LISTENING_TOOLS=on` on the relay (`docs/07_deployment/README.md`). Off, a tutor call is what
it was before this section. Before it goes on:

- the lesson's persona text says how to use the tools;
- one real tutor call with the switch set by hand shows that Lelik closes the text before he reads it, gives the words
  he then says, numbers included, and opens it after the answers;
- the value stands in the relay's own `--set-env-vars` line in `cloudbuild-dev.yaml`. A deploy replaces that whole list,
  so a value set only on the running service is gone with the next one.

**What is kept back** (`ListeningText`, `src/domain/voice_listening_text.py`), sentence by sentence, since a phrase of
3-4 s can hold the end of the text and the start of a question. A sentence repeats the text when three quarters of its
words stand in the text in the same places; a question made of the text's words does not.

- The reading that was announced: the reply that holds a sentence of the text, from its first word to the text's last
  sentence. An introduction said in that reply is under the mark too, and when the last sentence is never recognised the
  whole reply is kept back, questions included. A reply that holds no sentence of the text is an ordinary answer (the
  learner asked to speak slower): its text is shown when it has been generated whole, the voice waits for nothing, and
  the reading stays awaited.
- After a reading the learner cut before the text's last sentence: every repeat, however short, until that sentence has
  been heard.
- Otherwise: two repeated sentences in a row, or one that is most of a closed text. One sentence of a longer text said
  alone is shown, because by its words it is no different from a true-or-false statement or a comment on an answer.

A sentence that cannot be judged yet waits; at a barge-in an undecided one is kept back.

**The page and the wire.** Kept words stay on the relay as an ordinary line whose frames are not sent. The page gets
only its place, and the snapshot names such lines beside `lines`:

```json
{"v":1,"seq":47,"type":"closed_text","line":"l9","state":"reading"}          // then "read"
{"v":1,"seq":48,"type":"snapshot","lines":[…],"closed_texts":[{"line":"l9","state":"read"}]}
```

Opening sends the line's usual `append` and `end`. An older page or app ignores the unknown frame type and key, so it
shows nothing in that place and then the opened text as a plain line. A new `kind` or `op` of `line` would not do: a
page draws a line of an unknown kind as plain text.

**When it opens.** On `open_listening_text`, which is refused while the learner has had no turn since they last heard the
text; and at the end of the call, before `bye`, when Lelik never opened it. No timer opens it sooner: the relay cannot
tell a forgotten text from a hard question. Every closed text opens at once. At a barge-in only what was played is kept
to be opened, as for any line (§4.3). A closed line is not dropped by the 50-line cap before its words are sent.

**Opening does not move the page**, which goes on following the voice (or stays where the reader scrolled to). When the
opened text is out of view, a small button at the top of the panel says that it is open and leads to it; it goes when
the text is seen.

**The record** is whole at every moment: the turns the relay reports, and so "To project", hold what was said, closed or not.
"Copy text" and the files are built after the call from the page's lines, when every text is open; a page that lost its
connection before the end misses the text, as it misses any last line.

**Known limits.**

- One long sentence of the text read again without a new closing call is printed, and so is a reading whose every
  sentence differs from the words the call gave.
- Numbers: the call is asked to write them as words. A sentence whose figures are read out as words may not be
  recognised; when it is the text's last one, the questions in that reply stay hidden with it, and when it is the whole
  text, the text is printed. Only a real call shows how often this happens.
- The page draws its last 50 lines, so a text opened above them is in "Copy text" and the files but not on the page, and
  gets no button.
- When another reply starts while the reading still plays, the questions of the first stand below the first lines of the
  second.
- A call that is dialled again is a new call: it starts with nothing closed.

### 4.13 The learner puts the text away (delta 2026-12-27)

`decisions/call_text_put_away.md`. A button under the text panel hides the text and shows it again, on both mode pages, so
that listening can be practised without reading. The page keeps applying frames while the text is hidden: the words come
back in their places, and copying and saving never miss them. A call starts with the text shown. A lost connection and the
end of the call leave it as the learner has it.

**The wire.** A tutor call offers the feature `text_view` in `welcome`; its one frame goes page → relay:

```json
{"type":"text_view","away":true}
```

The page sends its state after every `welcome` that offers the feature, the first one included, and at each press. The page
is the one that knows, so nothing answers the frame and `welcome` carries no state. A repeat changes nothing; a frame
without a boolean `away` is ignored. An interpreter call does not offer it: nothing there depends on it, and a note before a
translation could be taken for something to translate. Where it is not offered the button works on the page alone.

**What Lelik is told.** Notes of the kind `geo` uses (`_mid_call_note`): an item in the conversation, with no reply asked for
and none cut. The first frame also says that this page has the button, and the note says so; without it Lelik never speaks of
a button. It waits for the end of the first reply, so that nothing comes between the opening and the greeting. After that, one note
for each change. What the text does to listening, and how he may ask for it, stands in the lesson block
(`tutor_call_block.py`), which hangs its words on that first note. Since a note gives Lelik no turn to speak, he asks the
learner to tell him when the text is away and makes plain that he waits for their word. A learner who only presses and waits
hears nothing until they speak: the provider owns the turns of a tutor call, and the relay's silence prompt exists only
where the relay owns them.

**What is kept.** Each change is a `TextMark` (`src/domain/voice_text_view.py`): the turn, whether its reply was being heard,
and the new state. The place goes by the bytes played and not by what was generated, since a reply is made long before it has
been heard. A change made once the learner has spoken and before the reply is heard stands after their words, by when they were
heard to speak and to stop (`Words`), since the text of their words may come after the press; one made while they speak, or
between two parts of one answer, says so. Where the order cannot be known the mark stands above the words, and the review
then says that it cannot be told. In the file the lines stand in the order in which the changes were made: one whose place
would be before an earlier one's stands right after it (`call_text_file.py`), so the last line is always how the text was
left. The marks go in the end report as `text_view`, beside `turns` and never inside a turn, since an older main service
refuses a turn with a field it does not know. They are kept with the call (`LessonCall`), and the call's file gets a line of
its own at each place, beginning `[Call page:`; a reply that begins so is escaped, so nobody can say one. The copy posted in the
learner's channel goes without these lines. A call gone on with after it broke off starts with its text shown.

**Beside §4.12.** The two do not meet: a closed text's mark lies in the panel and is hidden with it. That mechanism is still
switched off; before it goes on, the lesson's words must say which of the two ways Lelik takes.

## 5. Cost and load

No provider cost: both transcripts are already produced and billed (xAI bills audio seconds). Relay CPU: one 100 ms
task per call next to the 50 frames/s of resampling and pacing — negligible; under 1 KB/s per call on the socket.
Main service and Firestore: untouched under A while the call runs. Save as file (§4.11) costs, per button press, one
summarizer call on its ECO tier (`src/domain/user.py:93`) and one upload; the start-call response gains one
connection read for the drive check.

## 6. Tests

Offline (unit): `LiveTextPacer` — anchors with and without offsets, release by `played_bytes`, coalescing, `cut`
before clear, snapshot bounds; adapter wire tests for `model_transcript_delta` built from the probe's real event
shapes (`start_time`, `rid`); `VoiceSessionService` with a fake session and tracker — line order when the caller's
transcript arrives late, cut ordering on both turn ownerships, nothing released past the cut, `kind: "ask"` on both
lines of an ask exchange. Save as file: the renderer and the generalised file name (pure); the summarizer's
`{title, summary}` parse and retry; the service with fakes (drive, notifications, extractor) — chat writes no
history, drive goes to `Inbox/<voice calls folder>` (created, then reused; named by the UI language), failures give their line; the route — auth, caps, target; the drive predicate and
the start response's flag. The closed listening text (§4.12): no word of it in a frame or a snapshot while it is read,
after a barge-in, by a late delta, on a reconnected page or at a second reading; it opens at the call's end when nobody
opened it; the reported words stay whole. Deep research's existing drive-copy tests stay green unchanged. The page: manual UAT.

Live probes (each a few cents of xAI audio): **P1** barge-in on xAI — a long reply interrupted at ~3 s: is there a
cancel, what do `.done` and `response.done` carry, do deltas keep coming. **P2** ear lag — a UAT call watching text
against voice; set `LIVE_TEXT_LAG_MS` from it. **P3** (only with Q2 = text on the main page) OpenAI delta timing and
whether `gpt-transcribe` streams input deltas.

## 7. Slices

| # | Slice | Needs |
|---|---|---|
| S0 | Probes P1 (+ doc check for xAI recogniser hints) | nothing |
| S1 | Adapter deltas + `LiveTextPacer` + barge-in cut + `line`/`snapshot` messages (with `kind: "ask"`); plain text panel on both mode pages, Lelik blocks | control channel slice 1 |
| S2 | Interpreter "Show" view: the right-slot "Show" button, tap on a translation line, source above, Back, Flip | S1 |
| S2a | Save as file (§4.11): summarizer `title` field + `OUTPUT_FORMAT_LELIK_SUMMARIZER` token; the generalised file-name helper; the drive save extracted from `DeepResearchDriveCopyService` into `UserDriveService` with its predicate; the renderer, the service and the route; the page's after-call buttons ("Copy text", "File to chat", "File to drive" shown only when the start response says the drive can take it) | S1, after S2 |
| S3 | `status` messages and the one-line status | S1 |
| S4 | Main page, if Q2 says so (OpenAI deltas, P3) | S1, owner |
| S5 | Later: word-level reveal, recogniser hints, tutor corrections (Q6), the heard cut into `VoiceCallBuffer` (§9) | owner |

## 8. Owner decisions (2026-11-08) — all decided

Each of the seven is decided as the RFC proposes (the recommended option of each): accepted as proposed (owner delegated the call, 2026-11-08).

1. **Delivery.** A — the control channel (recommended), or B — poll through main (§4.6). If the channel is late:
   wait (recommended: B is throwaway) or build B as a trailing-captions stopgap.
2. **Main page.** Unchanged (recommended for v1) / a "Text" toggle, off by default / always on.
3. **Text after a barge-in.** Drop what was not played (recommended) / show it dimmed as "not said".
4. **Caller's lines.** Shown dimmed "as heard" in both modes (recommended) / Lelik's lines only.
5. **After the call.** Keep on screen until the next call + a "Copy text" button on mode pages (recommended) / clear
   at hang-up. Or should a tutor session go to chat or the drive instead (a summary-path change, separate)?
6. **Tutor corrections highlighted.** Needs a model tool (e.g. `show_on_screen(text)`) the tutor calls with a
   corrected sentence — a prompt and tool experiment with latency risk. Explore after S1 (recommended) / not at all.
7. **Interpreter "Show".** Latest Lelik line, large, flippable (recommended) / the whole log, larger.

Decided: 1–7 = the recommended option, accepted as proposed (owner delegated the call, 2026-11-08).

### Owner decisions 2026-11-16 (design session on a mockup)

Amend Q5 and Q7; each is folded into its section.

1. **Look.** Translation large, source small and muted; the page's existing light and dark tokens, no new palette
   (§4.8).
2. **"Ask Lelik" answers** are a distinct block labelled "Lelik", not a translation line (§4.7, §4.8).
3. **Live layout.** Call row side slots: left Speaker, right "Show" (§4.8).
4. **Show view.** Opened by "Show" or a tap on any translation line; latest translation with its source above,
   follows live, closes only by "Back"; "Flip" stays (§4.8; amends Q7).
5. **Save as file.** "File to drive" and "File to chat" after the call, as a file only, built from what the page
   shows; "Copy text" stays (§4.11; adds to Q5).
6. **Slices.** New S2a "Save as file"; "copy at end" leaves S5 (§7).
7. **Persistence.** Nothing new persisted; save as file writes only the file the owner asks for (§3).

## 9. Side findings (outside this RFC)

- **xAI never truncates.** Under PROVIDER ownership the relay only drops queued audio (`voice_session_service.py:346-349`);
  with replies generated 11–15× faster than played, xAI's context holds the whole reply as said after every barge-in.
  The pacer's cut gives the heard point that a later change could send through the port's `truncate` (whether xAI
  honours it is untested).
- **The call record includes unheard text.** `VoiceCallBuffer` stores the full `.done` transcript
  (`voice_session_service.py:408-424`), which feeds the summary and Alek's `call_context`
  (`voice_call_buffer.py:32-40`). The same cut could store only what was heard.
