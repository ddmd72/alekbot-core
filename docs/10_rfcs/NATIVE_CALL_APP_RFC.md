# RFC: The native call app — Lelik, the interpreter and the tutor on iOS

**Status:** ACCEPTED (owner, 2026-12-11); the server side is implemented, the iOS app is not built
**Owner decisions:** 2026-12-11 (§2), final. Slices, file anchors and the build order go to a private delivery plan
written after this RFC is accepted; this RFC is the binding design.

## 1. Problem

On iOS a caller reaches Lelik through the web call page (`/cabinet/call` and its mode pages), opened in Safari or
installed as a Home Screen web app. Three things make a relaxed conversation impossible, and none of them is fixable in
a web page:

1. **The call dies when the screen goes off.** The page does not stop the microphone (`call.html` keeps the call on
   `pagehide`, VOICE_CALL_CONTROL_CHANNEL_RFC §7.2); iOS stops audio capture for any web page that is not in the
   foreground. VOICE_WEB_TRANSPORT_RFC §3 accepted this limit and named a native app (CallKit) as the way out. The
   caller must keep the screen on for the whole call.
2. **Three steps of sign-in at every call.** A call start needs a passkey assertion under 5 minutes old
   (CABINET_DEVICE_SESSIONS_RFC §7.3, §13 decision 1). The passkey sheet asks which key, then to continue, then for
   Face ID. A native app would ask for Face ID once.
3. **A microphone prompt at every launch.** iOS does not keep a Home Screen web app's microphone permission between
   launches and offers no "always allow" (WebKit bug 280394, open). A native app asks once, at install.

## 2. Owner decisions (2026-12-11)

- **A native iOS app, written in Swift.** Android, if ever, is a separate app on the same server contract.
  Kotlin Multiplatform and Flutter were considered and rejected (§4.1).
- **v1 is voice calls only, in three modes:** plain Lelik, the interpreter, the tutor. Chat stays in Slack and
  Telegram. The web call pages stay (other users, desktop browsers, the fallback) and do not change; the
  location setting of §5.6 does not reach them.
- **The call screen in v1 carries:** call and hang up, live text, Ask Lelik and Show / Flip (interpreter), "To
  project" (tutor), Share my location, and the Save menu (copy text, file to chat, file to drive). Microphone and
  speaker pickers are replaced by the system audio-route button.
- **The paid Apple Developer Program** (yearly fee) for TestFlight distribution.
- **Location at call start** (owner, 2026-12-11): a Cabinet setting sends the caller's current position to Lelik at
  the start of every call (§5.6) (app only, owner 2026-12-11: on the web it would add a permission prompt at every
  call; the geo button covers it).
- The design of §4–§11 was approved by the owner as written (2026-12-11).
- **Amendment (owner, 2026-12-11):** the app key is the v2 hybrid of a P-256 and an ML-DSA-65 key, both signatures
  required, replacing the P-256-only v1 outright (§5.3); the sign-in callback is an https URL on the service host
  under Associated Domains, replacing the `lelik-call://` scheme (§5.2, §6); the call's client report carries the
  negotiated DTLS and SRTP protection (`dtls_cipher`, `srtp_cipher`, `tls_version`).

## 3. Goals, non-goals, anti-goals

Goals:
1. A call keeps going with the screen off and the phone in a pocket; the lock screen shows it as a call.
2. Opening the app and calling takes one Face ID glance; a Google sign-in only on first install, or after the
   phone's Face ID set changed.
3. The microphone and location permissions are asked once.
4. Every server-side call path stays untouched: the same SFU transport, relay, providers, modes, control channel and
   save endpoints the web page uses (VOICE_WEB_TRANSPORT_RFC goal 5 built it for this app).

Non-goals (v1):
- Incoming calls (Lelik calling the owner: PushKit), text chat, Android, iPad layouts, a Mac app.
- Network handover during a call (Wi-Fi to cellular). The web page does not survive it either; a redial within the
  5-minute grace needs no new Face ID.
- Siri and the Action Button ("call Lelik" hands-free): a good fit for the voice-first rule, left for v1.1 (§11).
- App Store release. TestFlight only.

Anti-goals (a failure even if it works):
- A second sign-in system beside device sessions. The app is one more device session: listed in the Cabinet,
  revocable, honouring the kill switch and the account lock.
- Any weakening of the call-start proof: the Face ID key must be at least as strong as a passkey.
- Infrastructure details (service URLs, bundle and team ids) in the public repo.

## 4. Approaches considered

### 4.1 Platform

| Option | For | Against |
|---|---|---|
| **Swift / SwiftUI, iOS only (chosen)** | The hard part (CallKit, the audio session under WebRTC, the Secure Enclave key, background audio) is written directly on Apple's APIs, where every sample and every bug report lives | Android, if it comes, rewrites the screens and the server client (about a third of the work); the server contract and design carry over |
| Kotlin Multiplatform (+ Compose Multiplatform, stable on iOS since 1.8.0, May 2025) | Screens and server client shared with a later Android app | Two build systems and a Kotlin↔iOS bridge from day one, for an Android app with no user yet; no existing WebRTC + CallKit binding, so the hard part is still native on each side |
| Flutter | One code base, ready plugins for WebRTC, calls, biometrics | The plugins cover exactly the hard part, in third-party code; a background-audio defect there is ours to fix in someone else's plugin |

The platform-specific part is the same in every option; the shareable part is small. One platform today makes Swift
the cheapest to build and to debug.

### 4.2 Audio transport

| Option | Verdict |
|---|---|
| **Native WebRTC to the same Cloudflare SFU (chosen)** | The server path is the web call's, unchanged. Google's libwebrtc for iOS gives Opus, jitter buffering and echo cancellation |
| A WebSocket of PCM straight to the relay | Needs a new relay transport, and TCP on a mobile link stalls on loss; rejected |
| A WKWebView shell around `call.html` with native CallKit | WebRTC inside a web view is muted in the background like Safari; rejected |

### 4.3 The Face ID proof

| Option | Verdict |
|---|---|
| **An app key in the Secure Enclave, usable only with the current Face ID set (chosen)** | One Face ID prompt and nothing else. Stronger than a passkey: the passcode cannot unlock it. CABINET_DEVICE_SESSIONS_RFC §12 designed it as the "native approver", and `SignerVerifierPort` was shaped to take it |
| The existing passkeys through AuthenticationServices | No new server crypto, but the system passkey sheet the owner wants gone comes back, and it needs an associated-domains file on the sign-in host |

## 5. Design

### 5.1 What stays as it is

The whole call path: `POST /api/voice/web-call` (with `mode`), `/connect`, `/renegotiate`, `/hangup`, `/status`,
`/client-report`; the control socket `/ctl` (hello token, `listening`, Ask arm/disarm, `geo`, live-text frames);
`POST /api/voice/call-text/file` (the Save menu and "To project"); `GET /api/voice/ui-language`. The app is a second
client of these endpoints and changes none of them. The refresh, logout and `/auth/me` routes also stay: the app keeps
the session cookies in its own cookie jar (§5.4).

### 5.2 Sign-in from the app (Google, once)

Google refuses OAuth inside embedded web views, so the app signs in through `ASWebAuthenticationSession`, a system
browser sheet whose cookies the app cannot read. The session is handed over with a one-time code and PKCE:

1. The app makes a random `verifier`, opens the sheet at `GET /auth/native/start?challenge=<S256(verifier)>`.
2. `/auth/native/start` keeps the challenge in a short-lived HttpOnly cookie and runs the existing Google redirect.
3. `/auth/callback` runs every existing check (CSRF state, whitelist, account lock). When the native cookie is
   present it starts **no** session and sets no session cookies in that browser. It stores
   `{user_id, account_id, challenge}` in the `EphemeralStore` under a random code (60 s) and redirects to the app's
   callback URL with `?code=`: `https://<service host>/auth/native/done` (the host of the Google callback,
   `native_app_callback`). The sheet takes it as an https callback, which iOS hands only to the app the host's
   `/.well-known/apple-app-site-association` names (`webcredentials`, from the optional knob `NATIVE_APP_APPLE_ID`; 404
   while unset). A plain browser that reaches `/auth/native/done` gets a page saying to open the app, and the code in its
   query is burned (taken from the store, never redeemed or shown).
4. The app posts `{code, verifier}` to `POST /auth/native/exchange` (anonymous by design). The server takes the
   record once (`get_and_delete`), checks `S256(verifier)`, runs `resume_session` (active user, whitelisted email,
   existing account), starts a device session with `client = app` (§5.3) and the app's label, and answers with the
   access token, its expiry and the refresh secret in the body.

The Google redirect URI does not change. No secret ever rests in the ephemeral store: the session is made at the
exchange. The native branch ignores a pending invite code (it stays in its cookie untouched): joining a team is a web
action on the `/join` page. A whitelisted user signing in for the first time ever is registered by the callback as
today. The new-sign-in chat notice fires as for any Google sign-in. `/auth/native/exchange` is a new entry point:
it joins `test_locked_user_entry_points.py`, the offline URL map and the anonymous `PUBLIC` list.

### 5.3 The app key (Face ID)

**Records.** `PasskeyKind` gains `APP_KEY`; `SessionAuthKind` gains `APP_KEY`. `DeviceSession` gains
`client: SessionClient` (`web` | `app`), set at start: `app` by the native exchange and the app-key sign-in, `web`
everywhere else (existing records read as `web`).

**Which proof a call start needs.** `call_start_allowed` reads the session's client: a `web` session needs a fresh
assertion when the user has a live WebAuthn passkey (today's rule: today every live key is WebAuthn); an `app` session
always needs a fresh app-key assertion. So a user whose only key is the app key still calls from the web as before, and
the app never starts a call without Face ID. The grace stays `CALL_PASSKEY_GRACE` (5 minutes).

**Each kind stays on its own routes.** The WebAuthn step-up refuses an `app` session and the app-key step-up refuses a
`web` session, so a session's `passkey_at` is always set by the kind its client uses, and no new stored field is
needed. Each sign-in route accepts only records of its own kind. Changes to the user's keys (`_require_fresh`) keep
today's rule over keys of every kind: a fresh assertion of any kind or a Google sign-in under 5 minutes old (the same
root of trust that lets a new device enrol, CABINET_DEVICE_SESSIONS_RFC §7.3).

**The key (v2, hybrid).** Two keys generated in the Secure Enclave with access control `biometryCurrentSet`: a P-256
key and an ML-DSA-65 key (iOS 26 CryptoKit). Only the current Face ID set unlocks them, not the passcode; re-enrolling
Face ID destroys them. The private keys never leave the chip. Why two: P-256 is widely suspected to be the target of the
weakness the December 2026 joint statement on internet cryptography warns of (Chrome distrusts P-256 CA keys from
2027-03-15), and ML-DSA is young; the server accepts a signature only when both verify, so the key holds while either
algorithm does. v1 (P-256 alone) was removed before any app shipped.

**The verifier.** A second `SignerVerifierPort` implementation (`adapters/`, ECDSA P-256 over SHA-256 and ML-DSA-65
with the empty context, via `cryptography`, already a dependency). `PasskeyService` picks the verifier by the record's
kind. What both keys sign is built by one pure domain function: the tag `alek-app-key-v2`, the ceremony purpose
(`register`, `sign_in`, `step_up`), the challenge (base64url) and, for `step_up`, the session id, one per line. The key
id is base64url (no padding) of SHA-256(`alek-app-key-v2\n` + P-256 X9.62 point + ML-DSA-65 public key); the record
stores the two public keys joined, and a stored key that is not such a pair (a v1 record) never verifies. Wire forms:
register `{"credential": {"public_key", "mldsa_public_key", "signature", "mldsa_signature"}, "install_id"}` (about
7.2 KB), step-up and sign-in `{"credential": {"key_id", "signature", "mldsa_signature"}}`; test vectors in
`tests/unit/domain/test_passkey_app_key.py`. So a signature for one ceremony never passes another, and a step-up
signature never proves another session. Challenges are single-use (`_take`); the Secure Enclave keeps no counter, so
the record's counter stays 0 (`sign_count_advances` already accepts 0/0).

**Ceremonies** (routes beside the passkey ones in `device_auth_app.py`, same nonce-cookie pattern, refusals 400 behind
the gate):
- **Register**, right after the Google sign-in of §5.2: the session's Google proof is under 5 minutes old, which
  `change_proof_fresh` already accepts. The app posts the public key and a `register` signature over the challenge
  (proof of possession). A new key from the same app install revokes that install's older app keys (the install id is a
  random value the app keeps in the Keychain, stored on the key record).
- **Step-up** before a call: the app signs `step_up` over the challenge and its session id; the server records the
  assertion on the session (`record_passkey_assertion`), and the unchanged call-start check passes.
- **Sign-in** when the app's session has ended (idle 14 days, absolute 30 days, revoked): the app signs `sign_in`
  with its key id; the server checks the key is live, runs `resume_session`, starts a new `app` session, and answers
  with the tokens in the body as the exchange does. Google is needed again only when the key is gone (Face ID set
  changed, key removed in the Cabinet, app reinstalled).

The key is listed in the Cabinet with the passkeys ("iPhone app key") and removed the same way.

### 5.4 The session inside the app

The refresh secret lives in the Keychain (this device only, available after first unlock, so a call can refresh with
the screen locked). After the exchange or the app-key sign-in the app writes the access token and the refresh secret
into its URLSession cookie storage as the two `__Host-` cookies of the Cabinet host. From then on the app behaves like
the browser: every API call carries the cookies, `/auth/refresh` rotates them through `Set-Cookie`, and the app copies
the new refresh secret back to the Keychain. A refused refresh means the session is over: the app runs the app-key
sign-in (§5.3), and only if that fails, the Google sign-in.

### 5.5 The app

**Home screen.** Three large buttons, one per mode, in the modes' existing colours (interpreter green, tutor orange),
each starting a call in that mode; the tutor's asks which course first when there is more than one (§5.8). On opening, if the session lacks a fresh proof, the app runs the Face ID step-up at
once, so the call button answers immediately; a call started more than 5 minutes later asks for Face ID again.

**Calling.** The call is a CallKit outgoing call: the green status pill, the lock-screen controls, mute and hang-up from
there. The app declares the `audio` and `voip` background modes. libwebrtc runs with manual audio: CallKit activates
the audio session (`provider(_:didActivate:)`), the app then enables WebRTC audio. The call flow is the web page's
(VOICE_WEB_TRANSPORT_RFC §5.2): offer, start, connected, connect, renegotiate, status polling, hangup. The idle timer
stays enabled, so the screen goes off as usual and the call goes on.

**Call screen**, by mode:
- all modes: the timer, hang up, live text (the VOICE_CALL_LIVE_TEXT_RFC frames from `/ctl`), the system route picker
  (`AVRoutePickerView`), Share my location (CoreLocation when-in-use, sent as the `geo` frame);
- interpreter: Ask Lelik (arm/disarm over `/ctl`), Show and Flip (large text for the other person; keeps the screen on
  while open);
- tutor: To project, the name of the course the call is of (§5.8), and (delta 2026-12-27, not built in the app) a button that
  puts the text away and brings it back, told to the relay as `text_view {away}` after every `welcome` that offers the feature
  and at each press (VOICE_CALL_LIVE_TEXT_RFC §4.13); an app without the button sends nothing;
- after the call (all modes): the Save menu (copy text, file to chat, file to drive; To project for the tutor).

**Languages.** The app's UI languages are the call page's four (uk, en, fr, es), chosen by the same
`/api/voice/ui-language` answer.

**Permissions.** Microphone (`NSMicrophoneUsageDescription`) and location when in use, each asked once.

### 5.6 Location at call start

Today a position reaches Lelik only when the caller presses Share my location: the client sends a `geo` frame over
`/ctl`, the relay geocodes it and inserts `render_call_note(mark)` as a system note in the provider conversation. The
note is in-call only: never in the transcript, the post-call chat note or memory (GEO_MARKS_RFC §4.7), so sending it
on every call adds nothing to the owner's memory.

- **The setting.** A per-user boolean "Send my location to Lelik when a call starts", off by default, in the Cabinet's
  own Settings (every user sets it for themself). It applies from the next call.
- **Which calls.** Plain Lelik calls and, since the amendment of 2026-12-12, interpreter calls. The interpreter
  still has no memory and no tools, but the place the caller is in picks the language to translate into (the
  Cabinet's interpreter default pair, `lelik_voice_modes.md` § Interpreter behaviour), so the position is no longer
  noise there; the call-start position note stays on interpreter calls. The tutor's call is the frozen Learning
  baseline (no note may be added around its instructions during the PoC); extending the setting to the tutor is the
  owner's decision after the PoC.
- **How the client learns it.** The server decides, the clients only obey: when the setting is on and the mode is
  plain Lelik or interpreter, the main service marks the call's ticket, and the relay then offers a new control feature `geo_start`
  in `welcome` (VOICE_CALL_CONTROL_CHANNEL_RFC §4.2: a new capability is a new feature, never a changed meaning of
  `geo`). Only the app (§5.5) obeys it, by sending one `geo_start` frame (the fields of `geo`) on a `welcome`
  that offers it. The web call page never sends it (owner, 2026-12-11: it would add a location permission prompt at
  every call, and the page has its Share my location button), so the start route marks the ticket and answers
  `send_location_at_start` only for a session whose client is `app`; a web session, or a missing session record,
  gets neither. A client cannot make Lelik believe in a setting that is off, and an older relay never offers the feature. A refused or
  failed position sends nothing and shows the usual geo state; the call goes on.
- **When the client asks the phone** (amended 2026-12-28). iOS gives a position only while the app is on the screen,
  and a call on a weak link can go live late, when the phone may already be locked. So the app
  asks for the position as soon as the start answer says `send_location_at_start`, keeps it for this call only, and
  sends it on the `welcome` that offers `geo_start`. While the relay has not answered for one, it asks again when the
  call goes live and each time the app returns to the screen; `not_ready` and a lost socket leave the share owed, any
  other answer, one to a `geo` too, settles it.
- **What the server hears.** Each attempt made once the call is live is one `client-report` with the stage `geo_start`: `geo_outcome` (`sent`,
  `denied`, `unavailable`, `send_failed`), `geo_attempt` and `app_active`; never a position. It is one log line, so a
  missing position can be explained.
- **The note.** A new `GeoSource` value for the automatic share, with its own `source_phrase`, so Lelik reads it
  truthfully: the position was sent automatically at the start of the call by the caller's own setting; it is
  background for the conversation, to use when what the caller says makes it relevant, not a topic they raised. It is
  a call note only, never stored as a mark. The wording follows the repository's prompt rule (explain what it is for, then the rule) and ships by deploy
  (`domain/geo_mark.py`).

### 5.7 Repository, configuration, distribution

The app lives in its own private repository: the bundle id, team id and service URL identify infrastructure. The
service URL comes from a git-ignored configuration file; the callback is that host's `/auth/native/done`, and the
app id of its association file comes from a knob (`NATIVE_APP_APPLE_ID`, never in the repo). The server side of §5.2–§5.3 is built
in this repository with its usual rules (hexagonal placement, tests, the living-docs contract). The app is distributed
by TestFlight to its testers; any whitelisted user could sign in, nothing in the server is owner-specific.

### 5.8 The course of a tutor call

A learner can have more than one open course. The tutor stays one button on every screen, named for a tutor of any
language. With two open courses or more it opens a choice screen with a card per course (its name, its language's code
and the level it works towards), and the second tap on a card starts the call, as a
home tile of the app does: the first arms the card, which fills with the tutor's colour and says "Tap again to start" (a
screen reader hears it); the second counts from 0.4 s to 3 s after the first, so neither a double tap nor a stray touch
later calls. A tap on another card moves the arm; a tap elsewhere, the 3 s, Back, leaving the page and a new list without
that course drop it. Back is an arrow at the top left that stays in reach while the cards scroll. With one course, or
none, the button starts the call as before and names no course. During the call the screen shows the course's name.

A course is an open Learning project with a programme. The server keeps no second memory of the last choice: the choice
moves the voice binding (`UserProfile.tutor_project`), the one pointer the tutor's offer in the chat moves too.

**A start that names no course** (one course only, an older app, an old open page) goes, in this order, to:

1. the project the binding names, when it is open (a Learning project without a programme included);
2. the only open course, when nothing open is bound and exactly one course is open: the course called last was closed, or no
   choice was ever made;
3. none: the call is an ordinary tutor call, bound to no project. So it is too when nothing is bound and the courses cannot
   be read.

Only tutor calls follow it; the binding is not moved by it.

**The list.** `GET /api/voice/tutor-courses`, behind the Cabinet session:

```json
{"courses": [{"project": "vokabeln", "name": "German", "language": "de", "level": "B1", "last": true},
             {"project": "toy-course", "name": "Toylang", "language": null, "level": null, "last": false}]}
```

- `project`: the slug the start names the course by. `name`: the language in the owner's UI language; for a language no
  course pack covers, the name the learner gave it; the project's title while no language is recorded; the title after the
  language (`German · Title`) when two open courses share one.
- `language`: the language's code, `null` when no code stands for it. `level`: `A1` to `C2`, the course's `frame`; `null`
  before the course has one.
- `last`: a start that names no course goes to this one, by the rule above and the same code
  (`CourseChoiceService.course_of_call`); at most one is `true`, and none is when such a call would go to no listed course.
- The oldest course comes first. No course: an empty list.
- `404`: an older server, or one without courses; `503 {"error": "unavailable"}`: the courses could not be read. In both a
  client keeps its last list, or starts the tutor without a choice.

**The start.** `POST /api/voice/web-call` takes an optional `project` (a slug) with `"mode": "tutor"`; the other modes ignore
it, and absent or `null` it is a start as before.

- `409 {"error": "course_unavailable"}`: the course is closed, unknown, another user's, no course, or could not be read. It is
  checked before anything is claimed, so no call starts, a running call goes on, and no other course is called in its place.
  A client says so, reads the list again and lets the caller choose.
- `400 {"error": "invalid request"}`: `project` is not a text.
- The binding moves once the call is set up; a move that fails is logged and the call goes on.

**A dropped call.** The project a call is fed from is on its ticket and its call-kind record (`project`), and the provider's
conversation handle is kept with it: a re-dial goes on with the dropped lesson only when it is a call of the same course.

**After the call** nothing changes: the call's opening names its project, and To project sends the call there, whatever the
binding names by then. The Cabinet's card of a kept call names its course.

## 6. Security

| Threat | Today (web) | With the app |
|---|---|---|
| An unlocked phone in another person's hands | Passkey sheet: Face ID or the passcode | App key: Face ID only (passcode refused) |
| A stolen refresh secret | Cookie in the Home Screen app's jar | Keychain, this device only; rotation detects reuse (§7.1) |
| A hijacked callback URL (another app claims the callback) | n/a | Closed: the callback is https on the service host, and iOS hands it only to the app the host's association file names; a custom scheme any app could claim is gone. A code that reaches a plain browser is burned. PKCE still guards the app's own flow |
| A sign-in an attacker started (their own challenge in a link the victim opens) | n/a | Closed for the app path: the code goes only to the named app or is burned in a browser, so the attacker never holds it to redeem and register his own key (a malicious app's own web view, where the victim would type the Google password into it, is phishing and out of scope). The new-sign-in chat notice fires at every exchange |
| P-256 broken (a quantum or classical attack on ECDSA) | Platform passkeys are ES256 (P-256), not ours to change | The app key is hybrid: a forged P-256 signature fails without the ML-DSA-65 one, and the reverse |
| `$devices off` / account lock | Revokes every session and every passkey (`revoke_all`, one transaction) | The same: the app key is a record of the passkey collection, so the kill switch revokes it too; the app then needs Google again |

## 7. Failure modes

| Failure | Effect | Handling |
|---|---|---|
| Face ID re-enrolled | The key is destroyed | App-key sign-in fails, the app runs Google and registers a new key; the old record is revoked by the install id |
| The access token expires during a long call with the screen locked | Status polling, `/hangup` and Save need the session | The app refreshes in the background (the Keychain item is available after first unlock); a refused refresh ends nothing in the call itself, and the app signs in again before the next request |
| A real phone call arrives during a Lelik call | CallKit asks which to keep | v1: answering it ends the Lelik call (the relay's silence logic would end it anyway) |
| Network handover mid-call | The call drops | Redial; the 5-minute grace skips Face ID |
| The ephemeral store loses the handoff record | The exchange fails | The app restarts the Google sheet |

## 8. Test plan

Server (this repository): the domain signing-input function (purposes and session binding never collide); the app-key
verifier (valid signature, wrong purpose, wrong session, other key, malformed input); `call_start_allowed` per client
and key kind (a web-only user unchanged); the handoff (start cookie, callback branch sets no cookies, single use,
wrong verifier, expired code, locked and de-listed users); app-key register / step-up / sign-in routes (both
signatures required; a stored v1 record refused); the https callback, its browser page burning the code and the
association file; the entry
point in the locked-user test; URL map pins; the location setting (start answer carries the flag only for plain Lelik
with the setting on and the session an app session; a web session gets no flag; the new source's note wording). App (its repository): unit tests for the call state machine, the `/ctl`
frame handling and the session store; the live checklist below.

## 9. Rollout

1. Server slices land and deploy (dark: nothing calls them).
2. Xcode and a Developer Program membership are set up; the first TestFlight build.
3. Live checklist on a test iPhone: first sign-in and key enrolment; a call in each mode; screen off and phone in a
   pocket for two minutes; lock-screen hang-up; Ask and Show in the interpreter; To project in the tutor; geo; the Save
   menu; a redial within 5 minutes without Face ID; app-key sign-in after the app's device row is logged out in the
   Cabinet; Google again after `$devices off`; the key listed and removable in the Cabinet; with the location setting
   on, Lelik knows where the caller is without being told, in the app and on the web page, and an interpreter or tutor
   call gets no position.

Rollback: remove the TestFlight build; the server routes are inert without the app. The location setting is off by
default.

## 10. Left to the builder

The SwiftUI structure, the libwebrtc package source, the app's label text, and the exact
route names of §5.2–§5.3 (beside the existing ones, following their patterns).

## 11. Later

Siri and the Action Button starting a call (App Intents); incoming calls from Lelik (PushKit, VoIP push); text chat;
Android on the same contract.
