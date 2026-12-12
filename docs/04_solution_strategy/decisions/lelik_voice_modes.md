# Lelik voice modes v1: interpreter and Spanish tutor

**Status:** Done (v1)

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

**Exception: the language pair.** The session still opens with no function tools. While an "Ask Lelik" cycle is open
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

## Alternatives rejected

- **Mode buttons on the main call page.** The owner wants that page to stay as it is, and a button
  there invites accidental taps on a paid call.
- **The user prompt override.** USER overrides are user-wide: the language swap leaked into chat.
  Non-overridable mode profiles keep the mode inside the call.
- **A provider speed setting for the tutor's pace.** The owner wants pace controlled by the prompt,
  with reminders added later.

## Not in v1 / next

- Switching mode mid-call, and entering or leaving a mode by voice.
- On-screen text: `VOICE_CALL_LIVE_TEXT_RFC.md` (accepted, amended 2026-11-16: Show view, save as file).
- The tutor's lesson plan made outside the call and fed back from it.
- Periodic pace reminders.
- Modes as agent skills.

## Resumption (xAI only)

A call that drops (not one ended with the hang-up button) can be continued by a re-dial within 25 minutes in the same mode on
the same provider: the relay reports xAI's conversation id with the transcript, the main service keeps it per user
(`voice_resume:{user_id}`: handle, mode, provider; no transcript), and the next call's session config carries it, so the
adapter reconnects with `conversation_id` and Lelik opens with a resume note, in his own words and showing he is in the topic.
xAI raises no error for an unknown or expired id; the adapter detects an honoured resume by replayed items before
`session.updated`, else the call is fresh. Details and probe facts: `VOICE_CALL_CONTROL_CHANNEL_RFC.md` §6.

## Triggers to revise

A third mode, a second provider with a voice-persona slot, or a mode that should be remembered
(its summary then moves into `VOICE_MODES_WITH_CALL_SUMMARY`).
