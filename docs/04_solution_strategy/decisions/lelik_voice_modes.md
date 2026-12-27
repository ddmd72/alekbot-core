# Lelik voice modes v1: interpreter and tutor

**Status:** Done (v1)
**Changed by:** [every_lesson_has_its_call.md](every_lesson_has_its_call.md) (2026-12-26): a course's call plays the
sheet of the lesson it belongs to, and teaches after the learner's own first try

## Decision

A web call can run in a **mode** besides the companion call. v1 has two: `interpreter` and `tutor`
(`VoiceMode` in `src/domain/voice_mode.py`; `lelik` is the default companion call). A mode is a
single-purpose call with its own prompt profile, started from its own page. Modes are xAI-only.

## How it works

- **Entry.** Each mode has its own page, `/cabinet/call/<mode>`, with its own web manifest
  (`/cabinet/call/<mode>/manifest.webmanifest`, `start_url` = that page), so a Home Screen icon opens
  that mode directly. `/cabinet/call/modes` lists the modes (own manifest too). The mode page is
  `call.html` with the manifest link swapped and `window.VOICE_MODE` set; after a login it returns to
  itself. Each mode page also has its own Home Screen icon (`/cabinet/call/<mode>/icon-<size>.png`:
  the call robot with the visor screen in the mode's colour, so installed icons differ at a glance) and
  name (Lelik / Lelik Translator / Lelik Tutor); the apple-touch-icon and the title meta are swapped
  with the manifest link. The main call page `/cabinet/call` is unchanged. All of these routes are
  public like the existing manifest and icons; the API calls behind them need the Cabinet JWT.
- **Request path.** `POST /api/voice/web-call` takes an optional `mode` in the body (default `lelik`).
  An unknown value answers 400 `unknown_mode`. The mode goes through
  `VoiceCallSetupService.prepare` to `LelikAgent.session_config(mode=...)`, which builds the prompt
  from `VoiceProviderProfile.prompt_profile_for(mode)`. `prepare` stores the mode in the ticket and in
  the call-kind record.
- **Profiles.** `lelik_xai_interpreter` and `lelik_xai_tutor` are `lelik_xai` with the `voice_persona`
  token swapped (`VOICE_PERSONA_INTERPRETER`, `VOICE_PERSONA_TUTOR_ES`) and `LANG_ROLE_FIRST` in the
  `output_language` slot. Both are `non_overridable`, so a user's fixed-language override never reaches
  a mode, while chat keeps it. Tokens that serve only the plain call's MCP tools (`VOICE_TOOL_DATA_LELIK`,
  `LELIK_VOICE_MCP_RFC.md` §6) are left out of the mode profiles: a mode gets no MCP tools (O7).
- **Providers.** Only xAI has `mode_profiles`. OpenAI has no `voice_persona` slot, so
  `prompt_profile_for` raises `UnsupportedVoiceMode`; `prepare` releases the marker and ticket without
  an alert and the route answers 409 `mode_unavailable` (the page shows a distinct message).
- **Summary.** `/voice/submit-transcript` reads the mode back from the call-kind record, keyed by the
  ticket. Modes outside `VOICE_MODES_WITH_CALL_SUMMARY` (only `lelik`) get no after-call summary to
  chat and memory: a session of a tool is not a conversation to remember. Billing and the marker
  release are unchanged. A missing or expired record (a call over one hour) falls back to the summary.
- **Phone.** Phone calls stay in the default mode.

### Interpreter behaviour

**No tools (owner decision, 2026-11-11).** An interpreter call is built with an empty tool list: no `send_to_chat`,
no `delegate_to_specialist` (so no memory, web search or `ask_alek`), no MCP server and no MCP token. It is a tool
that only translates; anything it could act on is a way for a mistranslated or overheard phrase to do something.
The provider's own built-in search (xAI `web_search`, `x_search`) stays on: it only reads public sources, and it helps
with names, terms and current events met while translating.
`LelikAgent` leaves the tools out where the session is built (`_tool_declarations`), and `permitted_intents` is empty
for the mode, so `/voice/delegate` refuses every intent a call in this mode names.

**First exception: his own voice.** The interpreter has the pace tool and the pause tool of every other call from the first
word on ("The speed of his voice" and "The pause before he answers" below). They change how he sounds and when he starts,
and nothing else, so an overheard phrase can do no harm with them. **They are used beside the translation, never instead of
it** (2026-12-24): "slower, please" or "let me finish" may be meant for the other person, and a voice
that slows without need harms nobody, while a sentence the other side never hears does. So such words are translated like any
others; only when Lelik is addressed by name, or the words can be meant for nobody else, are they done without translating.
The tool goes first, so the translation is one reply, already in the new voice; it comes later by the round trip of the
change, two seconds at most, and only on such a wish. Every answer of the two tools in an interpreter call, also a refusal,
says that the translation is still owed (`src/domain/voice_tools_in_translation.py`). The note before every utterance
carries one sentence about it; the rest stands in the tools' descriptions, sent once.

**Second exception: the language pair.** While an "Ask Lelik" cycle is open
(the button's latch is not idle, or the confirmation of an accepted pair has not finished), the relay offers one tool,
`set_language_pair(caller_language, other_language)`, by a mid-call session update (`RealtimeSessionPort.update_session`,
xAI only), and withdraws it when the cycle is over. Code, not the model, decides a call: it is accepted only when the
codes are two different ones of a closed set, one of the caller's turns committed since the latest press is the one the
Ask note marked, and no call was accepted since that press; every other call is refused with a tool error and nothing
changes. The tool changes call-local state only (`VoiceSessionService`, `src/domain/voice_language_pair.py`): no memory,
no chat, no web. An accepted pair goes into every later translate note, which names the direction, and also into the
session instructions as a standing block (the opening instructions plus that block): a note is placed on
`speech_started`, and when speech starts in the tail of Lelik's playback the note lands late, so the direction must not
depend on it alone. The persona token (`VOICE_PERSONA_INTERPRETER`) lets a set pair decide over guessing from the place
or the first words. The texts were validated in a probe; what is recorded here is the behaviour, not numbers from live
calls.

**Default pair (owner, 2026-12-12).** The Cabinet holds the interpreter's default pair (my language; language to
translate into, `UserBotConfig.interpreter_my_language` / `interpreter_target_language`, two selects in Settings →
Voice, routes `/api/user/interpreter-languages`). At call open code resolves the pair so the model never guesses: my
language is the Cabinet value, else the user's conversation (UI) language; the target is first the language of the
place the caller is in (the country of the position the call learns, `domain/country_language.py`), then the Cabinet
target, then English. The web start route reads both Cabinet values in one fresh user read and writes them on the
ticket as `interpreter_languages` (`{"mine", "target"}`, interpreter calls only); a failed read means no field and
today's behaviour. A pair the caller set by voice during the call (the flow above) is never replaced by a later fix.
The call-start position now also reaches interpreter calls (same switch, app sessions only); the tutor stays excluded.

Universal: the caller's language is the one they speak on the call, and the other language is learned
from the other person's first words. Without a press of the **"Ask Lelik"** button Lelik only translates:
everything either side says, even nonsense, even words that sound meant for him (owner, 2026-11-08). The
button (interpreter page only, `VOICE_CALL_CONTROL_CHANNEL_RFC.md` §5) marks the caller's **next utterance**
with a system note: those words are for Lelik (setup such as where they are or which language to use, repeat,
clarify), and he answers the caller in their language instead of translating. The button stays pressed until
Lelik's answer ends; a second press before speaking cancels it; it releases itself after 60 s without speech.
This replaces the name trigger ("Lelik, …"), which failed live on the first utterance and whenever the name was
not the first word, and the rule for the other person speaking to Lelik directly. Since the live test (2026-11-08),
every utterance the button does not mark, from either side, also carries a silent translate note, because without
the button the model still answered phrases it took for questions to it. The prompt change ships as a
token upload after the relay with the button is live (RFC §12).

**Speaker switch (interpreter, 2026-11-16).** With Bluetooth headphones connected, the interpreter page shows a round
"Speaker" button (left of the call button; the slot on the right is reserved for the "Show text" button of
`VOICE_CALL_LIVE_TEXT_RFC.md` §4.8). One tap moves Lelik's voice to the phone's loudspeaker, a second tap brings it
back, like the Speaker button of the phone's own call screen. It is **off by default** (`SPEAKER_DEFAULT_ON`), appears
only while the call is live, when the browser supports `setSinkId` and `enumerateDevices` lists both a loudspeaker and
a headphones output, and re-checks on `devicechange`. **Why a bridge:** WebKit ignores `HTMLMediaElement.setSinkId` on
an `<audio>` that plays a remote WebRTC track (WebKit bug 320087; measured on iOS 27.2, where `AudioContext.setSinkId`
does not exist either). What works is remote track → `MediaStreamAudioSourceNode` → `MediaStreamAudioDestinationNode` →
a second hidden `<audio>` whose `setSinkId` the loudspeaker obeys. The bridge is built lazily on the first tap; the
bridge plays before the direct `remoteAudio` is muted, so there is no silent gap. **Fall-back to the headphones
(direct path unmuted, button off):** a rejected `setSinkId` or `play()`, an AudioContext that is not `running` after
the tap's resume, the context going `suspended`/`interrupted`/`closed` while on, and the headphones or loudspeaker
disappearing. The end of the call tears the bridge down. Each switch sends one `route` client report
(`route`, `ok`, `err`, `ctx_state`, `outs`). **Interpreter only:** the main call keeps playback off WebAudio so a
suspended or interrupted context can never silence it and the browser's echo cancellation keeps covering it
(`call.html`, the comment at `ensureAudioContext`); the bridge trades that for the loudspeaker on a page where the
owner asked for it.

## The speed of his voice (owner, 2026-12-23)

**Why.** Asked to speak slowly, the model shortens its sentences; the voice runs as fast as before. A probe with
invented phrases (`scripts/voice/pace_probe.py`) confirmed it and showed that the provider's own setting does what the words cannot, also in the middle of a call. So the caller's
wish needs a way to that setting, and Lelik is the one who hears the wish.

**What.** Every Lelik has one more tool, `set_speaking_pace` (`src/domain/voice_pace_tool.py`): the companion, the
interpreter, the tutor, the lesson, on every provider whose adapter can set the speed (`RealtimeSessionPort.takes_pace`;
both can today). A test walks every provider's modes and profiles and fails when a new one comes without it.

- **The paces** are five names (`VoicePace`): `very_slow`, `slow`, `unhurried`, `natural`, `quick`. Their numbers stand in
  one place, `src/domain/voice_speed.py`; the first four were chosen by ear. `quick` is only ever a
  caller's wish, never a pace a course names.
- **The tool takes a move, not a pace**, because the model does not know the present one: a step `slower` or `faster`,
  `much_slower` (the slowest at once), `full_speed` (at once as fast as people talk; never slower than now), `usual`.
- **The answer rests on the provider's.** The relay sends the speed between two replies, one change at a time, and tells
  Lelik only when `session.updated` names the new speed. An error or two seconds without an answer means it was not
  changed, and he says so honestly. Such an error never ends the call, unlike every other provider error, however late it
  comes. A reply owed for another reason in the meantime waits for that answer and is the same one reply.
- **Where a call starts and what is remembered:**

| Call | Starts at | `usual` | A change |
|---|---|---|---|
| a tutor call whose block names a pace (`Feed.pace`) | that pace | that pace | holds to the end of the call |
| any other tutor call | the pace last asked for in one (`UserBotConfig.tutor_pace`), else `natural` | `natural` | starts the next such call; when the provider refused it, Lelik asks to be rung again |
| companion, interpreter, phone | `natural` | `natural` | holds to the end of the call |

  A dropped call that is dialled again and resumes goes on at the pace it had.
- **The interpreter.** It is his voice that both sides hear, so either may ask, without the "Ask Lelik" button. The wish is
  translated as well ("Interpreter behaviour" above).
- **The record.** The relay reports the pace the call started at and each change: when, what was asked, from what to what,
  what came of it, and whether it came in the reply to the caller's own words (`src/domain/voice_call_pace.py`). A bound
  tutor call's record goes on with the call, for whoever plans the next one. A call at `natural` in which nobody asked
  reports nothing.

**Where the caller's own pace does not rule.** A course's tutor decides the pace by the learner's level, so a remembered
pace never goes before the one the block names; the learner's wish reaches the tutor as a fact about the call.

**Limits.** Slower speech is more audio, and the default provider bills by the minute. On OpenAI a speed above normal
degrades the sound on an 8 kHz phone line. Nobody knows yet whether the start times the provider gives to phrases are stretched
with the voice. The page's text holds either way: a phrase is never shown, or kept as heard after an interruption, before
the audio that came with it (`VOICE_CALL_LIVE_TEXT_RFC.md` §4.2); at worst it comes a little early or late. The log line at
the end of a call with live text says how many phrases had a start time.

## The pause before he answers (owner, 2026-12-23)

**Why.** The end of a caller's turn is a silence, today a short one. Whoever looks for a word is answered in the middle of a
sentence, and Lelik cannot keep a promise to wait, because he does not decide when he is made to speak. The usual
pause suits an ordinary talk, so it stays; what was missing is a way to lengthen it when somebody asks.

**What.** Every Lelik has a second tool, `set_waiting_pause` (`src/domain/voice_pause_tool.py`), under the same rule and the
same test as the pace tool. It is a tool of its own because the two cure different faults: "do not interrupt me" is the
pause, "speak slower" is the speed, and neither mends the other; each tool's text says so.

- **Three steps**, `usual`, `long`, `very_long`; their numbers stand in one place, `src/domain/voice_pause.py`, and are a
  first guess to be tuned by ear. The tool takes a move: `longer`, `much_longer` (the longest at once), `shorter`, `usual`.
- **The price is in the tool's text:** every answer comes later by as much, so Lelik never does it unasked.
- **What a call opens with does not change**, in any mode (a test holds it). No level, course or earlier call sets the
  pause and nothing is remembered. A dropped call that is dialled again and resumes keeps it: one update right after the
  opening, before Lelik speaks.
- **Who waits.** Where the provider owns the turns (xAI), the relay sends it the whole `turn_detection` with the new silence,
  and the answer rests on the provider's, as with the speed. Where the relay owns them (OpenAI, whose semantic detection
  has no silence to set), the relay holds its own reply back for the added time and drops it when the caller speaks on.
- **The interpreter** has it too. Either side may ask, and the words are translated as well: "let me finish" is as often meant
  for the other person.
- **The record.** The relay's log names each change. The call's record for a course tells the pace only.

**Limits.** Three seconds of silence are accepted by the provider but were not timed; the longest step stays below that.

## Rolling the relay back alone (owner, 2026-12-23)

Both tools touch every real call, so calls can be put back on the relay's earlier revision while the main service stays
new: the relay's Cloud Run traffic is moved to that revision (`update-traffic --to-revisions`, as in
`docs/07_deployment/README.md`). There is no second relay and no switch in the Cabinet. Traffic pinned that way stays there
through later deploys, until `--to-latest`. Four things make it hold, and `tests/unit/test_voice_relay_rolled_back.py` keeps
them, for every provider and mode:

1. The relay itself declares the two tools. The main service never puts them into `tools`: an earlier relay offers what it is
   given and passes an unknown tool on as a delegation.
2. No text the main service sends into a call promises a change of the speed or the pause; the relay adds such text with
   the tools.
3. The main service takes an end report without `pace` and `voice_pause`. The remembered pace stays as it was, and a course's
   record has no pace.
4. `provider`, `turn_ownership`, `voice` and `reasoning_effort` in the session config keep values an earlier relay knows; new
   keys are ignored by it.

On the earlier relay a call runs at the usual speed, also a course's call whose block names a slower one.

## Alternatives rejected

- **Mode buttons on the main call page.** The owner wants that page to stay as it is, and a button
  there invites accidental taps on a paid call.
- **The user prompt override.** USER overrides are user-wide: the language swap leaked into chat.
  Non-overridable mode profiles keep the mode inside the call.
- **Pace by the prompt alone, with reminders.** This was the choice of v1, made for the owner's wish to steer pace in
  words. It does not work: words change the sentences, not the speed ("The speed of his voice"). The prompt keeps its part,
  short sentences and simple words.

## Not in v1 / next

- Switching mode mid-call, and entering or leaving a mode by voice.
- On-screen text: `VOICE_CALL_LIVE_TEXT_RFC.md` (accepted, amended 2026-11-16: Show view, save as file).
- The tutor's lesson plan made outside the call and fed back from it.
- Modes as agent skills.

## Resumption (xAI only)

A call that drops (not one ended with the hang-up button) can be continued by a re-dial within 25 minutes in the same mode on
the same provider, and for a call a project fed (a lesson) in a call of the same project: the relay reports xAI's conversation id with the transcript, the main service keeps it per user
(`voice_resume:{user_id}`: handle, mode, provider, the project that fed the call if one did, and the pace and the pause the caller had asked for; no transcript), and the next call's session config carries it, so the
adapter reconnects with `conversation_id` and Lelik opens with a resume note, in his own words and showing he is in the topic.
xAI raises no error for an unknown or expired id; the adapter detects an honoured resume by replayed items before
`session.updated`, else the call is fresh. Details and probe facts: `VOICE_CALL_CONTROL_CHANNEL_RFC.md` §6.

## Triggers to revise

A third mode, a second provider with a voice-persona slot, or a mode that should be remembered
(its summary then moves into `VOICE_MODES_WITH_CALL_SUMMARY`).
