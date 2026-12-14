# RFC: Voice notes and the owner inbox — capture on a locked iPhone, decide in one digest

**Status:** Draft (2026-12-14), design stage; nothing is built. Owner decisions of 2026-12-13 and 2026-12-14 (§2) are
binding; §18 lists what remains to check at build.
**Related:** `NATIVE_CALL_APP_RFC.md` (the iOS app, its sign-in, the app key), `CABINET_DEVICE_SESSIONS_RFC.md`
(devices, kill switch, account lock), `SECRETS_AT_REST_RFC.md` (KMS, the cipher port), `PROJECT_INBOX_RFC.md` (handing
items to a project), `MEMORY_FACT_CONFIRMATION_RFC.md` and `decisions/memory_facts_owner_confirmed.md` (the owner-confirmed
session pair), `MCP_MEMORY_SUBMISSIONS_RFC.md` and `decisions/memory_inbox_external_submissions.md` (the memory inbox,
which this RFC turns into one item type, §11), `decisions/voice_message_transcription.md` (transcription),
`decisions/rich_content_one_delivery_path.md`, `decisions/confirm_command_button.md` and
`docs/05_building_blocks/delivery_and_notifications/README.md` (delivery, interactive messages).
`decisions/` = `docs/04_solution_strategy/decisions/`. Line numbers are as of `main` 629a47af3. Claims marked
**(unverified)** were not checked against code or a primary source and must be checked at build.

## 1. Purpose and non-goals

The owner has fleeting ideas and reminders-to-self, often about a project or a case, unstructured. Their value is in
being captured within seconds, before they are gone, without unlocking the phone. Later, at a calm moment, each one is
turned into what it should become: an item for a project, a reminder, a fact for memory, or a kept note.

Voice notes are one of several things that arrive from outside the chat and wait for the owner's decision: outside
assistants' memory submissions and Lelik call notes already do, and more will (bank transactions by webhook). This RFC
designs voice notes on top of **one universal, extensible owner inbox** for all of them (§9): a source is added by
registering an item type, never by building a pipeline.

Designed here: capture on the iPhone app (§5), encryption (§6), the offline queue (§7), the upload credential (§8), the
owner inbox (§9), the voice-note type (§10), the memory inbox as a type and its migration (§11), and how push and the
in-app inbox plug in later (§12).

Non-goals: push notifications and the in-app inbox themselves (later, §12; APNs is not set up); a voice "stop" command;
an outbox screen in the app; Android; a server-side voiceprint (future, §16 phase 5); the internals of the memory
inbox's triage and final pass (kept as they are, moved behind the type interface, §11).

## 2. Owner decisions (binding)

**2026-12-13, voice notes:**
- **Purpose:** fleeting ideas and reminders-to-self; capture within seconds.
- **Capture:** one press of the Action button, a Control Center or Lock Screen control, or Siri "Ask Alek capture";
  from a **locked** phone, **no Face ID** (a wrong note is harmless: every note is confirmed later). Recording stops
  10 s after the owner's last speech; no speech in the first 10 s discards the note; a 5-minute cap; pressing again
  stops. Gentle start and end tones, a soft tick every 10 s, a distinct discard tone. A connected Bluetooth headset
  records through its microphone (HFP). No voice "stop" command. No outbox screen; an app-icon badge counts notes not
  yet sent.
- **Offline:** notes queue on the phone and go when the network is back.
- **Encryption:** "everything recorded on the phone must be protected" (owner).
- **Upload without Face ID:** a separate narrow credential that can only submit notes.
- **Server:** decrypt, transcribe, the bot proposes an action; the owner accepts it, defers it to the Cabinet, or
  corrects it by replying in words. Nothing reaches memory without the owner's confirmation; the transcript is the
  owner's own words and is attributed so.
- **Later:** a server-side voiceprint to cut or flag other speakers.
- **Spike results** on the device are constraints (§13).

**2026-12-14, answers to the first draft's questions:**
- Server key: **X-Wing** in Cloud KMS; the RSA-OAEP fallback stays designed (§6.2).
- Server audio is **deleted at the decision** (§6.3).
- Stuck notes are shown **only by a status line on the app's home screen**; no local notification; the badge stays the
  count of unacked notes (§7.4).
- The `keep` action: the **Cabinet and a monthly workspace file** (§10.5).
- The `project` action: the **project inbox only** (§10.5).
- An undecided item moves to the Cabinet **after 7 days**; a deferred item **expires after 90 days** (§9.6).
- Button labels are **UI strings in the owner's UI language**.
- The Cabinet's inbox is **behind the facts PIN** (§9.8).
- **No third button**: discarding is a correction ("drop it") or a Cabinet action (§9.6).

**2026-12-14, the universal inbox** (replacing the first draft's "the memory inbox stays beside"):
- **One universal, extensible inbox** for everything that arrives from outside the chat and needs the owner's
  decision: voice notes, outside assistants' memory submissions, Lelik call notes, and future sources such as bank
  transactions by webhook. Adding a source is registering an item type (adapter + processor + policy).
- **Each type has a default processing schedule:** immediately, batched at set times, or on demand only. Processing
  turns pending items into proposals; delivery is **one digest message per processing run**, grouped, with per-item
  actions — a card per item would make the bot chatter.
- **A chat command processes everything pending now,** regardless of schedules (owner's phrase:
  "clear the inbox"; §9.7).
- **The memory inbox becomes one item type;** its attestation, batch final pass and PIN-gated editing become that
  type's processor and policy (§11).
- **Phase 1 still ships capture → transcript quickly, on the universal inbox from day one** (§16).

**2026-12-14, answers to the second draft's questions:**
- **Voice notes are processed once a day** by default, at a set time that is a setting (§10.3).
- **A forced run is a chat command, per type:** `$inbox` shows a picker of the types with their pending counts; the
  owner picks and confirms (§9.7). `$inbox status` stays. The natural phrase is served by **the command only**, no bot
  intent.
- **Chat-born confirmations** (`$memory save`, `$task send`, `$skill save`, `$drive-notes erase`) **become item types**
  in the push phase (§12).
- **Lelik call notes stay** a source of the memory-submission type for now (§11).
- **No "accept all"** (dangerous): every decision is per item.
- **Quiet hours:** the owner is never woken at night; a digest due in quiet hours waits until they end. Default
  23:00–08:00 in his timezone, a setting (§9.5). Narrowed on 2026-12-14 (the Settings design): they hold only what runs
  on no clock (`immediate`); a daily or interval run at a time the owner chose runs at that time.
- **Settings:** each type's settings are explicit, readable and editable later by the user or a system admin; a system
  default per type plus an optional per-user override, resolved field by field, stored as data, validated in code
  (§9.10). For now the owner edits the system level directly in the database.

## 3. Architecture overview

```
 iPhone (locked)                                       Main service (Cloud Run)                     Owner
 ───────────────                                       ────────────────────────                     ─────
 press / Siri ─► capture engine (voice processing,
                 level VAD); PCM in memory only
                   ▼
                 sealer: X-Wing encapsulation to the
                 server key, AES-256-GCM chunks
                   ▼
                 queue/<note_id>.vnote (ciphertext)
                   ▼
                 sender (one path, §7) ── signed POST ──► source adapter (voice upload)
                   ▲ badge = unacked files               │   other source adapters:
                   └──────── 200 ack ◄───────────────────┤   MCP memory submit, Lelik call note,
                                                         │   later a bank webhook
                                                         ▼
                                              OwnerInboxService.receive ─► item `received`
                                                         ▼
                                              type.prepare (voice: decrypt, transcribe), now
                                                         ▼
                                              item `pending`; the type's policy sets when it runs
                                                         ▼   (or `$inbox` runs every type now)
                                              type.process(pending items) ─► proposals
                                                         ▼
                                              ONE digest per run (rich-content path) ───────────► digest: per item
                                                                                                    "Accept" / "To Cabinet",
                                              decide / correct ◄────────────────────────────────── replies "2: …"
                                                         ▼
                                              type.execute ─► project inbox | reminder |
                                              memory pair | workspace | memory final pass
                                              Cabinet (PIN): every type, decide later ◄───────────
```

## 4. Threat model (phone and transit)

1. **A phone in another person's hands, locked or unlocked:** must not yield any recorded note. A forged note made
   by pressing the button is harmless (the owner sees and confirms every note).
2. **A forensic image or a backup of the app's container** (after first unlock, the usual state of a carried phone):
   must not yield notes.
3. **A compromised or buggy app build** reading its own files: must not yield notes already sealed.
4. **A stolen upload credential:** can submit junk notes until revoked; can read nothing, start nothing.
5. **Network observer:** TLS; the payload is ciphertext under it in any case.
6. **The server side** is trusted as today: the transcript is content, stored like chat history (§10.6).
7. **Harvest now, decrypt later** against queued ciphertext: covered by a hybrid post-quantum KEM (§6.2).

## 5. Capture on the phone

The app is the native call app of `NATIVE_CALL_APP_RFC.md`, gaining a capture feature; §13 lists the platform
constraints the spike proved.

- **Triggers:** an App Intent `CaptureNoteIntent` that is both an `AudioRecordingIntent` and a `LiveActivityIntent`,
  exposed as a Control (Control Center, Lock Screen, Action button) and as an App Shortcut phrase ("Ask Alek capture").
  It needs no authentication **(unverified: the iOS 26 property that allows a locked device)**.
- **States:** idle → `listening` (start tone; 10 s for first speech, else discard tone, nothing kept) → `recording`
  (tick every 10 s; stop at 10 s after the last speech, at 5 min, or on a second press; end tone) → `sealed` (the file
  is closed and in the queue). A Live Activity shows the state for the whole recording.
- **Speech detection:** level-based on the voice-processed input. The owner's first words fix a reference level; a
  frame counts as speech when it is within −15 dB of that reference. Timers are wall-clock.
- **Audio:** the engine's PCM is resampled in memory to 24 kHz mono 16-bit (`AVAudioConverter` at its highest quality)
  and handed to the sealer in chunks; no plaintext audio file is ever written (no `AVAudioFile`, no temp file). 24 kHz
  is the transcriber's own input rate (owner, 2026-12-14: "if the device gives the maximum and the speech-to-text
  consumes it, give the maximum"), so the phone, not the server, converts from the microphone's 48 kHz, and the server
  hands the audio on at the rate it came. Notes the first app build recorded at 16 kHz and still queued are accepted
  as they are. PCM is 2.88 MB per minute at 24 kHz, 14.4 MB at the 5-minute cap (16 kHz: 1.92 MB, 9.6 MB).
- **Headset:** when a Bluetooth HFP route exists the session prefers it (`.allowBluetoothHFP`), else the built-in mic.

## 6. Encryption design

### 6.1 Options considered

| Option | Phone writes while locked | Phone uploads while locked | Can anything on the phone read a note back | Verdict |
|---|---|---|---|---|
| iOS Data Protection alone, class `CompleteUnlessOpen` | Yes (a new file may be created while locked) | **No**: a closed file cannot be read while locked, so the sender must wait for an unlock | Yes, the app after unlock, and anything that runs as the app | Fails "upload anytime" and "nobody on the phone reads it" |
| Data Protection `CompleteUntilFirstUnlock` alone | Yes | Yes | Yes, after first unlock (the usual state): equal to a forensic image | Fails threats 2–3 |
| A symmetric key in the Keychain (`AfterFirstUnlockThisDeviceOnly`) + AES-GCM | Yes | Yes | Yes: the key must be readable while locked, so whoever runs as the app reads it | Adds a key to manage, protects no more than the previous row |
| **Envelope to a server public key (chosen)** | Yes | Yes | **No**: the phone holds only a public key; the private key is in Cloud KMS | Meets every requirement; iOS file protection stays as a second layer |

The phone never needs to read a note back: it only records and sends. A public-key envelope is the one design where
"write while locked", "send while locked" and "unreadable on the phone" all hold.

### 6.2 The scheme

- **Server key (owner, 2026-12-14):** a Cloud KMS key with purpose `KEY_ENCAPSULATION`, algorithm `KEM_XWING` (X25519 +
  ML-KEM-768, a hybrid: it holds while either half holds, the same stance as the app key's P-256 + ML-DSA pair). Cloud
  KMS performs only decapsulation; encapsulation runs on the client with the public key (Cloud KMS docs, "Key
  encapsulation mechanisms"). Cloud KMS lists its KEMs as **Preview** (release notes, 2025-09-23; no GA entry as of
  2026-12-14). The designed fallback is an `ASYMMETRIC_DECRYPT` key, `RSA_DECRYPT_OAEP_3072_SHA256`, wrapping a random
  content key (GA; classical only). The envelope header names the algorithm, so switching is a key rotation, not a
  format change; the opener adapter implements both from the start.
- **Phone:** CryptoKit on iOS 26 has `XWingMLKEM768X25519` (WWDC25 session 314; Apple's "quantum-secure workflows"
  sample). Per note: `(ss, enc) = encapsulate(server_pk)`; content key `K = HKDF-SHA256(ss, salt = note_id,
  info = "alek-voice-note-v1|" + key_version)`. Raw KEM encapsulation (not the HPKE wrapper) is assumed available in
  CryptoKit **(unverified: confirm the API in the spike)**; with HPKE only, the server runs the same HPKE key schedule
  over the decapsulated secret.
- **File format** (`.vnote`): a header (magic, format version, `note_id` UUIDv4, `key_version` (the KMS key version
  name's last segment), `kem` id, `enc`, `recorded_at` UTC, the owner-local offset, codec and sample rate: 16000 or
  24000, anything else refused, and every reader on the server takes the note's own rate, never a constant), then
  chunks. Each chunk is AES-256-GCM over about one second of PCM (at most 65536 bytes of plaintext) with nonce = 7-byte
  random prefix ‖ 4-byte counter ‖ 1-byte last-chunk flag (the STREAM construction), AAD = SHA-256 of the header.
  Reordering, truncation and header edits fail to decrypt; a file without a last-flagged chunk is a recording cut short
  (§7.6), decrypted up to its last whole chunk.
- **Key material lifetime on the phone:** `ss` and `K` live in memory from the first chunk to the seal, then are zeroed.
  Nothing secret is ever written.
- **Second layer:** queue files carry `NSFileProtectionCompleteUntilFirstUnlock` (the strongest class that still lets
  the sender read them while locked, which it must, §7.2) and are excluded from backup.
- **Server:** the source adapter stores the ciphertext as received. The voice type's `prepare` calls KMS `Decapsulate`
  once per note, derives `K`, decrypts chunks in memory, writes a WAV at the header's sample rate into the container's
  in-memory `/tmp` for the transcription port (which takes a path, `src/ports/audio_transcription_port.py:54`) and
  removes it in a `finally`. Only the main service's identity holds decapsulate permission on this key; the relay,
  sandbox, indexer and job do not (same rule as `secrets_at_rest/README.md` "Only the main service and the drive indexer
  use the cipher").

### 6.3 Keys, rotation, deletion

- **Public key distribution:** `GET /api/voice-notes/key` (app session, not the capture key) returns
  `{key_version, kem, public_key}`; the app keeps it (not a secret). Every upload ack carries the current
  `key_version`; when it differs from the app's, the app fetches the new key at the next app session. Notes already
  sealed keep their version.
- **Rotation:** yearly, or at once on suspicion. A new KMS key version becomes current; the old version stays
  **enabled** for `KEY_RETIRE_AFTER` = 90 days, longer than the phone's queue age cap (`QUEUE_MAX_AGE` = 60 days,
  §7.5), so no note sealed before the rotation can outlive its key. Then disabled, then destroyed (KMS schedules
  destruction). A note whose version is already disabled is refused `key_retired` (permanent, §7.4).
- **Deletion on the phone:** a queue file is deleted only after the server's ack (§7.3). Discarded captures never
  reach the disk.
- **Deletion on the server (owner, 2026-12-14):** the ciphertext blob is deleted when the item's decision is final
  (accepted and executed, discarded, or expired); plaintext audio exists only in memory and `/tmp` during `prepare`. A
  note whose `prepare` failed keeps its ciphertext so "Retry" can work, until it is decided or expires.

## 7. The offline queue and the sender

Every rule below exists to make one promise hold: **a note recorded is either acknowledged by the server or visibly
stuck on the phone; it is never silently lost and never shown twice.**

### 7.1 One path: always enqueue, then send

Every note becomes a sealed file in the queue before any network call; one sender drains the queue. The alternative,
"send directly and queue on failure", has two paths: the direct one carries the note in memory, so a crash, a
termination at the end of background time, or a lost response between "sent" and "acked" either loses the note or
needs the queue anyway, and every failure is handled twice. With one path the queue is the only state, the badge is a
count of files, retries and the first try are the same code, and the cost is one local file write that the sealer does
anyway (the sealer writes chunks while recording, so the note is on disk before it ends).

### 7.2 When the sender runs

Apple's documented limits, which decide the combination:
- A transfer started while the app is in the background, in a background `URLSession`, is always discretionary: the
  system "always starts transfers at its discretion" and ignores `isDiscretionary = false` ("isDiscretionary"). It
  may wait for Wi-Fi and power.
- Background sessions take uploads **from a file only**; the transfer runs in a separate system process, continues
  while the app is suspended, and relaunches the app to report completion ("Downloading files in the background").
- Each relaunch for a background session raises a delay before the next task started in the background; the delay
  resets when the app comes to the foreground (same page).
- `beginBackgroundTask` gives extra time whose maximum is `backgroundTimeRemaining`; Apple documents no fixed duration
  ("Extending your app's background execution time"). Commonly about 30 s **(unverified)**.
- `BGContinuedProcessingTask` (iOS 26) must start in the foreground and shows progress in a Live Activity
  ("BGContinuedProcessingTask"): it does not fit a capture from a locked phone, and is not used.
- A force-quit stops background transfers **(unverified: from general knowledge, not the page read)**.

The combination, in order of use:
1. **Right after the seal, in-process.** The app is still alive (it held the audio session); it takes a
   `beginBackgroundTask` and drains the queue with an ordinary `URLSession` (immediate, not discretionary). This is
   the path that makes "within seconds" true, and it covers the usual case.
2. **When background time is about to expire** with files still unacked, the expiration handler hands each of them to
   the **background session** as an upload-from-file task, all at once (one session, many tasks, as Apple advises).
   The system sends them whenever it decides; the ack arrives through `handleEventsForBackgroundURLSession`.
3. **On app foreground**, the sender drains in-process (this also resets the background rate limiter).
4. **On network change** while the process is alive (`NWPathMonitor` turns satisfied), the sender drains in-process.
5. **`BGAppRefreshTask`**, opportunistic: drains in-process if the system grants a run.

Paths 1 and 2 can overlap with each other and with 3–5 (a background task still in flight when the app opens). That
is safe by idempotency (§7.3); the sender keeps one in-memory "in flight" set per process so it does not start the same
file twice in one process, and nothing else.

### 7.3 Idempotency and the ack

- The `note_id` is a UUIDv4 made at capture start; it is in the header (inside the AAD) and in the signed request. It
  is the inbox item's source id.
- The server creates the item with a precondition on `(type, source id)`. A second upload of the same id with the same
  body hash answers `200 {status: "duplicate"}`, the same as the first; with another body hash it answers
  `409 note_id_conflict` (a bug; permanent, §7.4).
- **Ack** = a 200 whose body names the `note_id`. Only then the phone deletes the file. The server answers 200 only
  after the ciphertext blob and the `received` item are durable and `prepare` is enqueued (Cloud Run throttles CPU
  after the response: nothing is left to run after it).
- The server keeps every voice item's id for 90 days (the item, or a tombstone after it is purged), so a late
  duplicate from the background session never creates a second note.

### 7.4 Errors

| Class | Examples | Phone does | Owner sees |
|---|---|---|---|
| Transient | no network, timeout, 5xx, 429, 503 | keeps the file, retries with exponential backoff from 30 s, full jitter, capped at 30 min between tries; no total limit while the file is younger than `QUEUE_MAX_AGE` | the badge |
| Credential | 401 `capture_key_revoked` / `unknown_key`, 403 `account_locked` | stops sending every file (a revoked key fails all of them), keeps them; on the app's next Face-ID'd session registers a new capture key and drains | the badge + the status line "notes are waiting: sign in" |
| Permanent | 400 malformed, 413 too large, 409 conflict, 410 `key_retired`, 422 `bad_signature` | moves the file to `quarantine/`, never retries it | the badge (quarantined files count) + the status line with "Send report" (§7.8) and "Delete" |
| After acceptance | decapsulation or transcription fails | nothing: the phone's job ended at the ack | the server's retry, then the item in the next digest as "could not be processed" with "Retry" (§10.7) |

**The status line (owner, 2026-12-14)** is the only surface for stuck notes besides the badge: one line on the app's
home screen, shown only when something is waiting or stuck ("3 notes waiting — offline", "notes are waiting: sign in",
"1 note could not be sent"), with its two actions where they apply. No local notification, no list, no playback (the
app cannot play a sealed note anyway). The owner learns of a stuck note from a badge that does not go to zero, and the
line says why when he opens the app.

### 7.5 Limits

- `QUEUE_MAX_FILES` = 100 and `QUEUE_MAX_BYTES` = 500 MB. When full, a new capture is refused at the start with the
  discard tone and a Live Activity line; the queue never drops its oldest note to make room (a note is a thought that
  exists nowhere else).
- `QUEUE_MAX_AGE` = 60 days. A file older than that stays and is shown as stuck (permanent class); the server would
  still accept it until its key retires (§6.3), so "Retry" on it works until then.
- Order: oldest first by `recorded_at`; a file in backoff does not block younger ones.

### 7.6 A recording cut short

If the app dies while recording (memory pressure, a crash), the file has no last-flagged chunk. At the next launch the
sender seals nothing (the key is gone by design) and uploads it as is; the server decrypts up to the last whole chunk
and marks the item `cut_short`; the digest says so.

### 7.7 Time and order

A note keeps its recording time: `recorded_at` and the owner-local offset come from the header and are what the
digest, the Cabinet and the proposal show (the proposal reads "tomorrow" against that time, not the upload time).
Notes may arrive out of order; the digest lists items by recording time. The upload time is stored for diagnostics.

### 7.8 What the badge counts, and observability

- **Badge** = files in `queue/` + files in `quarantine/`: every note on the phone the server has not acked. Zero means
  every recorded note reached the server. Setting the badge needs the notification permission with badges
  (`UNUserNotificationCenter.setBadgeCount`), asked once with the microphone **(unverified: authorization required
  for the badge alone)**.
- **Phone log** (no content, no transcript, no key material): a local ring buffer of events per note: `note_id`
  prefix, `recorded_at`, sealed bytes and duration, each attempt (path 1–5, HTTP status or error class, backoff),
  ack, quarantine. "Send report" in the status line posts the last 200 events to `POST /api/voice-notes/report`
  (app session).
- **Upload headers:** each upload carries `queued_count` and the age of the oldest queued file; the server logs a
  WARNING when the oldest is over a day, so a phone that stopped sending is visible without the phone.
- **Server log lines** `[OwnerInbox] type=voice_note id=<8 chars> state=<s> bytes=<n> key=<version> attempt=<n>`,
  never text; Logfire spans per step; the proposal call lands in `prompt_content` as any LLM call.

## 8. The upload credential (the capture key)

### 8.1 What it is

A third app key, beside the call app's Face ID key: a hybrid P-256 + ML-DSA-65 pair generated in the Secure Enclave
**without** biometric access control, accessibility `AfterFirstUnlockThisDeviceOnly`, so it signs while the phone is
locked (**unverified: a Secure Enclave key with these attributes signs while locked; confirm in the spike**). The
private key never leaves the chip. It can sign exactly one thing the server accepts: a note submission.

### 8.2 Why a key and not a bearer secret

A bearer token in the Keychain must be readable while locked, so a forensic image after first unlock yields it, and it
then works from anywhere until revoked. A Secure Enclave key cannot be copied off the phone: a stolen image yields
nothing usable. The server side costs nothing new: the verifier of the app key v2 (`SignerVerifierPort`, its second
implementation, `NATIVE_CALL_APP_RFC.md` §5.3) and its signing-input function (`src/domain/passkey_app_key.py:51`,
`app_key_message`) take one more purpose, `note_submit`; signatures for one purpose never verify for another.

### 8.3 Issue, store, revoke

- **Issue:** inside a Face-ID'd app session (a fresh app-key step-up, under the 5-minute grace), the app generates the
  pair and posts `{public keys, register signature, install_id}` to a new route beside the app-key ceremonies
  (`src/web/device_auth_app.py`). The record is a `Passkey` of a new kind `CAPTURE_KEY` (`src/domain/passkey.py:20`):
  listed in the Cabinet with the keys ("iPhone capture key"), revoked the same way, and revoked by `$devices off` and
  the account lock with every key (`revoke_all`, `src/ports/device_session_repository.py:57`). Each sign-in and
  step-up route already accepts only records of its own kind (`NATIVE_CALL_APP_RFC.md` §5.3), so a capture key can
  never sign in or start a call. A new capture key from the same install revokes that install's older one.
- **Lifetime:** independent of the app's device session (which ends after 30 days): capture must keep working for an
  owner who has not opened the app for a month. It ends by revocation, reinstall, or a new key from the install.
- **Each upload** carries `key_id` and the two signatures over `note_submit`, `note_id`, SHA-256 of the body, and the
  sealed time. No server challenge (the phone is often offline when it seals): a replay is the same note id and is
  absorbed by §7.3; a body cannot be altered.
- **Checks, in order:** the key is live and of kind `CAPTURE_KEY`; both signatures verify; the stored user is active
  (read fresh; the new entry point joins `tests/unit/test_locked_user_entry_points.py`); the rate limits pass; the body
  is at most `MAX_UPLOAD_BYTES` (`src/domain/voice_note.py`: a 5-minute note at 24 kHz, 14,400,000 bytes of PCM, plus 1
  MiB for the envelope and a stop that overshoots: 15,448,576 bytes; under Quart's default `MAX_CONTENT_LENGTH` of 16
  MiB and Cloud Run's request limit); the sealed time is within `QUEUE_MAX_AGE`.
- **Rate limits** (`WindowCounter`, `src/ports/window_counter.py:19`): 30 notes per hour and 200 per day per key.
  Over the limit: 429 (transient on the phone; the hour passes).

### 8.4 Why it is safe

Its only power is to add a note to the owner's own inbox, which the owner reads before anything happens. It reads
nothing (every answer is an ack or an error code), starts no call, cannot sign in, and cannot reach memory, a project
or a reminder without the owner's decision. Its worst misuse is a flood of junk items, bounded by the rate limits and
ended by one revocation in the Cabinet.

## 9. The owner inbox

### 9.1 The idea

Things arrive from outside the chat and wait for the owner: a voice note, what an outside assistant learned, a Lelik
call note, later a bank transaction. They differ in where they come from, what a model does with them and what a
decision does; they share everything else: an item is received, prepared, turned into a proposal at a time that suits
its kind, shown to the owner together with others, decided once from any surface, executed, and purged. The inbox owns
that shared life; an **item type** supplies only what differs. Adding a source is registering a type; there is one
store, one service, one schedule runner, one digest, one Cabinet view.

Named the **owner inbox** in code (`owner_inbox`) to keep it apart from the project inbox (`src/domain/project_inbox.py`),
which is a project's queue of items to read, not a list of decisions.

### 9.2 The pieces (domain)

- **`OwnerInboxItem`** (one stored record per item): `item_id`, `user_id`, `account_id`, `type_id`, `source_id` (the
  source's own id: a note id, a submission id; unique per type and user), `received_at`, `occurred_at` (the source's
  own time: recording time, `said_when`), `state` (§9.3), `payload` (type-owned, opaque to the inbox; a voice note's
  transcript, a submission's text), `proposal` (the current one, with `revision`), `corrections` (the owner's words,
  in order), `decision` (option, by surface, at), `effect_ref`, `attempts`, `error`, `purge_after`.
- **`InboxProposal`**: `revision`, `summary` (the bot's or the type's reading, shown), `action` (a type-defined kind
  with typed fields), `action_line` (rendered by the type's code from the fields, never by a model), `options` (the
  decisions this item offers: `accept` and `defer` for most types; `true` and `not_true` for an attestation type).
- **`InboxTypePolicy`**, two halves:
  - **settings** (data, resolved per user, §9.10): `schedule` (`immediate` | `daily` | `interval` | `on_demand`),
    `run_times`, `interval_days`, `to_cabinet_days` (default 7), `expire_days` (default 90), plus the inbox-wide
    `quiet_hours` and `digest_max_items`;
  - **invariants** (code, declared by the type, never a setting, because they are safety or semantics, not taste):
    `chat_detail` (`full`: the item's text appears in the digest | `summary_only`: a count and a Cabinet link, the
    text never reaches chat), `cabinet_gate` (`facts_pin` for every type, owner 2026-12-14), `execution`
    (`immediate` | `batched(debounce)`, the memory final pass, §11), the options it offers, `purge_after_final`
    (30 days).
- **`InboxDecision`** and **`DecisionOutcome`** (`applied` | `stale` | `refused`, with the item's new state).

### 9.3 States

`received` → (`prepare`, immediate) → `pending` → (`process`, on the type's schedule) → `proposed` → the owner
decides: `accepted` → (`execute`) → `done`; or `deferred` (in the Cabinet; still decidable); or `discarded`.
`proposed` with no decision for `to_cabinet_days` becomes `deferred` by itself; `deferred` for `expire_days` becomes
`expired`. A failed step leaves the state, counts an attempt and, at the cap, sets `failed` with the step's name
(decidable: "Retry" re-runs the step). A correction moves `proposed` or `deferred` back to `pending` with the owner's
words appended, and the item is processed at once (the owner is present). Every transition is a precondition write on
`(state, revision)`, so a press, a reply, a sweep and the Cabinet never overwrite each other.

### 9.4 The item type (ports)

`InboxItemTypePort`, one implementation per type, registered in composition:

| Member | What it does |
|---|---|
| `type_id`, `policy` | identity and defaults (§9.2) |
| `prepare(item)` | optional, runs at once after receipt: turns the raw payload into readable content (voice: decrypt and transcribe); idempotent |
| `process(items, context)` | turns a batch of `pending` items into proposals (a model call, a code rule, or a triage pass); returns one proposal per item, or a decision the type may take itself where its rules allow (the memory triage's `discard`, §11) |
| `render(item)` | the item's lines for the digest and the Cabinet, as plain text (the inbox wraps them literally) |
| `execute(items, decision)` | performs the accepted action; idempotent by `item_id`; a `batched` type receives the batch when its debounce ends |
| `on_final(item)` | cleanup when the item is final (voice: delete the ciphertext) |

**Source adapters** are not part of the type: each is an entry point that authenticates its caller and calls
`OwnerInboxService.receive(type_id, source_id, payload, occurred_at)`. The voice upload route (§8), the memory-inbox MCP
tool (`/memory-inbox-mcp`, `submit_user_information`), the Lelik call summary (`src/composition/voice_call_summary.py:95`,
today `MemoryInboxService.submit`) and, later, a bank webhook route are four adapters of this kind.

### 9.5 Schedules and the runner

- `immediate`: `receive` enqueues `prepare`, and a `pending` item enqueues `process` at once.
- Every other schedule writes the `(user, type)` **schedule state** (`due_at`, last run, run lock): `daily` sets the
  next of `run_times` in the owner's timezone; `interval` the first of `run_times` after `interval_days` owner-local
  days; `on_demand` never sets one (only `$inbox` runs it).
- **Quiet hours** (owner, 2026-12-14; narrowed the same day with the Settings design, §9.10): they hold only a digest
  on no clock the owner chose. An `immediate` item that becomes pending inside `quiet_hours` (default 23:00–08:00, the
  owner's timezone from his profile) waits until they end. A `daily` or `interval` run is at a time the owner chose (or
  kept) in Settings, so its `due_at` is never moved: a 23:30 run time posts at 23:30 (`scheduled_due` is `next_run`,
  `src/domain/owner_inbox_policy.py`). What the owner starts (`$inbox`, a correction, a press) answers at once, since he
  is awake. Quiet hours stay one inbox-wide setting; Settings shows them only with "Right after I record".
- **One runner:** a Cloud Scheduler job `owner_inbox_tick` every 5 minutes enqueues one `owner_inbox_process` task per
  `(user, type)` whose `due_at` has passed (named by `due_at`). The rhythm lives in stored state, never in task names
  (repo trap: Cloud Tasks names dedupe for about an hour only). The same tick moves `proposed` items to `deferred`
  after `to_cabinet_days`, expires `deferred` ones after `expire_days`, re-enqueues items stuck in `received` or
  `accepted` (the backstop for a lost task), and fires due `batched` executions. The tick reads each user's resolved
  settings fresh (§9.10), so an edit applies at the next tick.
- A run takes the `(user, type)` run lock with a precondition write; a type that writes memory also takes the
  account's memory-write lease inside its `process` (§11).

### 9.6 The digest

**One message per processing run.** A run processes one type on its schedule, or the types the owner picked on
`$inbox` (§9.7); its digest groups items by type, then by recording or arrival time. Built by the inbox as a platform-neutral
`InboxDigest` (domain), delivered as a new rich-content type `inbox_digest` through `RichContentService.deliver`
(`src/services/rich_content_service.py:98`, `decisions/rich_content_one_delivery_path.md`) to the primary channel (the
notification destination rule; never a project channel), posted literally and not written to history.

- **Per item:** its number in this digest, its time, the type's `render` lines (for voice: the transcript as a quote,
  the bot's reading, the code-rendered action), and its options.
- **Slack** renders each item as a section with its buttons ("Accept", "To Cabinet"); a button carries the binding
  `owner_inbox:<item_id>.<revision>` through the existing interactive codec, so a press reaches
  `InteractiveMessageRouter` → a `ChoiceHandlerPort` of kind `owner_inbox` (`src/ports/choice_handler_port.py:9`), as
  every button does today. Only the owner's press counts (the clicker checked against the item's owner, as
  `ConfirmCommandChoice` does, `src/services/confirm_command_choice.py:36`).
- **Every platform**, Telegram included (which shows no buttons), takes a reply to the digest, parsed **by code**:
  a reply made only of item numbers accepts those items; the localized "cabinet" word followed by numbers defers
  them; `N: text` (or plain text when the digest has one item) is a correction of item N. Anything else gets a
  code-written line naming the form. Replies arrive as `reply_to_message_id`
  (`src/adapters/slack/http_adapter.py:74`, `src/adapters/telegram/webhook_adapter.py:27`) and are taken before any
  agent turn, the way the memory review's replies are (`src/handlers/conversation_handler.py:1548`).
- **Redraw:** after a decision from any surface, every digest that showed the item is edited to show the outcome
  (decided, deferred, replaced by revision n+1). A correction's new proposal is posted as a reply digest holding only
  the corrected items.
- **Size:** at most `digest_max_items` items with full detail (a setting, default 10, at most 10 because Slack allows
  50 blocks per message **(unverified at build: the current limit)**); more items end with "and N more in the
  Cabinet". There is no "accept all" (owner, 2026-12-14).
- **The delivery ledger** (`InboxDeliveryLedger`): one record per showing (item, revision, surface, platform,
  channel, message ref, number in the digest). It answers "which item is number 2 of the digest this reply answers" and
  "where must I redraw". `ResponseChannel.send_rich_content` must return the posted message's ref for this; today it
  does not **(gap: one addition per platform adapter)**.
- A `summary_only` type contributes one line to the digest ("4 new from your assistants — review in the Cabinet"),
  never the text.

### 9.7 Processing now: `$inbox` and its picker

`$inbox` is handled in code before any agent, as `$memory` and `$project` are
(`src/handlers/conversation_handler.py:2151-2178`); commands are English `$` words in every language, their help lines
localized in the four UI languages. It is the only way to force a run (owner, 2026-12-14: no bot intent for the natural
phrase).

- **`$inbox`** answers with a **picker**: one row per type that has pending items, with its localized name and count
  ("1 — Voice notes (3)", "2 — From your assistants (5)"); types with nothing pending are not listed. With no pending
  item at all it says so; with exactly one type pending the picker still shows (one row), so the command always means
  "show me, then I choose".
- **Slack:** the rows are a `checkboxes` element plus an "OK" button. A checkbox toggle needs no handling (Slack sends
  a `block_actions` event for it; the router acknowledges and ignores it); "OK" carries the binding
  `owner_inbox_pick:<picker_id>` and its payload's `state.values` holds the ticked rows **(unverified: that a message's
  `block_actions` payload carries `state.values` for checkboxes; confirm at build)**.
- **Telegram (and any platform without controls):** the rows are a numbered list with the hint line; a reply made only
  of row numbers ("1 3") picks those types and runs at once; the localized word for "all" picks every row. Parsed by
  code with the digest's reply grammar (§9.6).
- **On confirm:** one run over the picked types, one digest (§9.6); the picker message is redrawn "processing: …" and
  then "done, see below". A picker older than 30 minutes, or one whose counts changed, still works: it runs whatever
  is pending in the picked types at that moment.
- **`$inbox status`** (unchanged): counts per type and state, and each type's next scheduled run.
- **Adapter gaps:** today an interactive message is a single choice of 2–5 options (`src/domain/interactive_message.py`,
  `MIN_OPTIONS`/`MAX_OPTIONS`; one digit picks one option, `option_for_reply`). The picker needs (1) a multi-select
  message shape in the domain (`InteractiveSelection`: rows, a confirm option, the multi-number reply rule), (2) a Slack
  renderer with `checkboxes` and handling of toggle events and `state.values` in the Slack interactive adapter
  (`src/adapters/slack/interactive_message_adapter.py`), (3) the multi-number reply in the plain-text adapter
  (`src/adapters/plain_text_interactive_message_adapter.py`). The digest's per-item buttons and reply grammar (§9.6) need
  the same plain-text multi-number rule, so it is built once.

### 9.8 The Cabinet

One section, "Inbox", behind the facts PIN (owner, 2026-12-14): every type's open items (`proposed`, `deferred`,
`failed`), filterable by type, newest first, each rendered by its type with the type's own controls: Accept, Edit
(a text box whose text is a correction, as a chat reply is), Discard, Retry for voice notes; True / Not true with
editable fields for memory candidates (§11). A decision here goes through the same service, so the chat digests are
redrawn. Decided items are listed for 30 days with their outcome, then purged; a **discarded item is listed nowhere**
(owner, 2026-12-14: what he discarded is gone for him; it stays stored until its purge, and only an admin restores one).

Above the items to decide, the tab lists the items that **arrived and are not processed yet** (`received`, `pending`),
one group per type, each row with its arrival time and the type's next scheduled run (the stored `due_at` that
`$inbox status` reads; no time for a type that runs on no clock, such as `on_demand`), and one **"Process now"** button
per type (owner, 2026-12-14). The button queues the type's `owner_inbox_process` task for the owner, whose runner runs
and delivers the digest as `$inbox` does after a pick; the request answers before the run (which may call a model over a
batch), so the page reads the list again a few seconds later. A type with no `pending` item queues nothing.

### 9.9 Adding a type (the test of extensibility)

A bank transaction arriving by webhook would need: a webhook route that verifies the bank's signature and calls
`receive` (the source adapter); a type whose `process` proposes a category or a reminder for an unusual charge, with
`chat_detail: full` and its executors; its built-in settings (`schedule: daily`, `run_times: ["20:00"]`), one more
member of each setting family (§9.10). No change to the store, the runner, the digest, the picker, the Cabinet, the
settings or the push surface.

### 9.10 Settings: system default per type, per-user override

The repository already has one rule for this, and the inbox uses it rather than inventing one: the configuration
hierarchy (`CONFIG_OVERRIDE_HIERARCHY_RFC.md`, `docs/05_building_blocks/configuration_hierarchy/README.md`). A
setting is declared once in the setting registry (`src/domain/setting_registry.py`, `SettingDeclaration`, `:145`); its
value comes from the most specific level that sets it (USER, else ACCOUNT, else SYSTEM, else the built-in in code),
resolved per setting and per member by `config_resolution.resolve` (`src/domain/config_resolution.py:374`) and read
through `ConfigurationService.effective_for(user_id)` (`src/services/configuration_service.py:65`). A per-type setting
is a **`FAMILY`** declaration (`SettingKind.FAMILY`, one value per member at `field.<member>`): the members are the
registered type ids, and the built-ins come from each type's code through `BuiltInConfig.family(key)`, fed by
composition when the type is registered. That is the field-by-field resolution the owner asked for: each
`(setting, type)` pair is resolved on its own, so a user who overrides only `run_times` for voice notes inherits every
other field.

| Setting (registry key) | Kind | Value | Built-in | Valid |
|---|---|---|---|---|
| `inbox_schedule` | FAMILY by type | choice: `immediate` `daily` `interval` `on_demand` | voice `daily`; memory `interval` | the type's allowed schedules |
| `inbox_run_times` | FAMILY by type | list of local times `HH:MM` | voice `["08:30"]`; memory `["08:30"]` | 1–4 entries, each a valid time |
| `inbox_interval_days` | FAMILY by type | integer | memory 1 (today's `memory_inbox_triage_interval_days` default) | 1–30 |
| `inbox_to_cabinet_days` | FAMILY by type | integer | 7 | 1–30 |
| `inbox_expire_days` | FAMILY by type | integer | 90; memory 30 (its `ANSWER_WINDOW`) | 7–365, and above `to_cabinet_days` |
| `inbox_quiet_hours` | SCALAR (inbox-wide) | local time range `HH:MM-HH:MM` | `23:00-08:00` | a valid range, may cross midnight |
| `inbox_digest_max_items` | SCALAR (inbox-wide) | integer | 10 | 3–10 |

- **Why two are inbox-wide:** a digest can hold several types and the owner has one night; a per-type quiet window or
  digest size would let one type wake him or split one digest.
- **Levels:** SYSTEM and USER (owner, 2026-12-14); ACCOUNT is not declared, and declaring it later is one line.
- **Where stored:** SYSTEM in the system configuration document (`{prefix}system_config_v1/system`,
  `src/adapters/firestore_system_config_store.py`), as `inbox_run_times.voice_note: ["08:30"]`; USER in the user's
  `UserProfile.config` level map (`Storage.LEVEL_MAP`). Both are readable fields the owner edits by hand today.
- **Validated in code:** a stored value outside its declaration (`allowed_values`, `minimum`, `maximum`, the form) is
  not a setting: the resolver skips it, logs it and falls back to the next level (the registry's `honours` rule), so a
  typo made by hand in the database never stops the inbox. Cross-field checks (expiry after the move to the Cabinet,
  `interval` needs `interval_days`) run in the domain policy after resolution and fall back to the built-in for the
  pair.
- **Later editing** needs nothing new: the owner's administration area is generated from the registry, so the rows
  appear there. The user's own Cabinet Settings edits the USER level of the voice-note type in one row, Settings →
  Voice → "Voice notes" (owner's design, 2026-12-14): one dropdown "Process my notes" (Every day, Every few days, Right
  after I record, Only when I ask) and on screen only the chosen schedule's own fields (one to four times of day in
  half-hour steps; N days from 2 to 30 at one time; the quiet hours; a line on `$inbox` and Process now). Every change
  saves at once and states the whole of one schedule (`PUT /api/user/voice-notes/settings`,
  `src/web/cabinet_voice_note_settings.py` over `InboxScheduleSettingsService` and `domain/inbox_schedule_edit.py`):
  the chosen schedule's fields are written, the type's `run_times` and `interval_days` it does not use are removed at
  USER (they inherit again), every value is checked by the registry's own declaration, and the quiet hours are only
  ever set, never removed (inbox-wide). So no two stored settings of the type disagree. The row also names the newest
  iPhone capture key (from the passkey list) with a link to Face ID and passkeys, where it is removed. **Gap:** the registry's
  `ValueKind` has no time-of-day, time list or time range (`setting_registry.py:81-89`); two value kinds
  (`TIME_LIST`, `TIME_RANGE`) and their Cabinet controls are added with this work.
- **Migration:** `memory_inbox_triage_interval_days` (a USER-only personal key today, `src/domain/user.py:255`) becomes
  the USER value of `inbox_interval_days.memory_submission` in §11.2 step 1, copied once by the migration's script;
  the old key is then removed.
- **Invariants stay code** (`chat_detail`, `cabinet_gate`, `execution`, options, purge): no level can make memory
  candidates' text reach chat.

## 10. The voice-note type

### 10.1 Intake (the voice source adapter)

`POST /api/voice-notes` verifies the capture key (§8.3), stores the ciphertext in a private bucket under
`owner-inbox/<user>/voice_note/<note_id>.vnote`, calls `receive("voice_note", note_id, {blob, header}, recorded_at)`,
and answers 200 (§7.3).

### 10.2 Prepare (immediate)

Decapsulate and decrypt (§6.2); write the PCM as a WAV at the note's own sample rate (16 or 24 kHz, from its header;
the server never resamples: the phone already records at the transcriber's rate, §5) and transcribe it with
`AudioTranscriptionPort.transcribe` and the user's `voice_languages`
(`src/domain/user.py:310`), as a chat voice message is (`decisions/voice_message_transcription.md`; not billed,
`transcription_cost_not_billed.md`). The transcript is stored in the item's payload. An empty transcript (only noise
passed the level detector) ends the item `discarded` silently. Preparing at once, though processing waits, puts the
text in the Cabinet immediately and surfaces a failure early, while the note is fresh.

### 10.3 Default policy (owner, 2026-12-14: once a day)

Settings (§9.10): `schedule: daily`, `run_times: ["08:30"]`. Invariants: `chat_detail: full`, `execution: immediate`.

Why 08:30: it is the first half hour after the default quiet hours, so the digest of yesterday's notes is the first
thing of the day and arrives while the day's reminders are still ahead; an evening time would leave every note
recorded after it waiting almost a full day. The cost of once a day is stated plainly: a note about "today" recorded
after 08:30 is proposed the next morning, and a reminder whose time has passed is refused by the check and proposed as
`keep`; `$inbox` processes it at once when the owner wants that. The time is a setting, so a second time (a list of up
to four) is a change of data.

### 10.4 Process: the proposal

A new non-routed agent `VoiceNoteAgent` (`src/agents/voice_note_agent.py`), reached through the coordinator with an
internal intent, the way the memory inbox triage reaches the consolidation agent
(`src/services/memory_inbox_triage_pass.py`). Its prompt is a Firestore token (`PROTOCOL_VOICE_NOTE`) plus
`OUTPUT_FORMAT_VOICE_NOTE`; no fallback prompt; tier from the account configuration, default the eco tier. It follows
`docs/how_to/NEW_AGENT_PLAYBOOK.md` and the capability catalog gains the feature. No tools in v1. One call per run
covers all the run's notes (each is its own object in the payload; each gets its own proposal).

**What it receives** (code-built): each transcript marked as the owner's dictated note (and `cut_short` when so), with
its recording time in the owner's zone; the current time; the project board (one line per open project, name and
description, as `PROJECT_INBOX_RFC.md` §4.9 shows the main chat); the active reminders' labels and times (to notice a
duplicate); on a correction, the previous proposal and the owner's corrections in order; the action kinds, each with
what it does downstream (the prompt explains, then rules).

**What it returns** (the contract; code enforces it), per note:

```json
{"note_id": "...", "summary": "...", "action": "project|reminder|memory|keep|discard",
 "project": "...", "project_text": "...",
 "reminder": {"label": "...", "instruction": "...", "due_local": "YYYY-MM-DDTHH:MM", "recurrence": "RRULE or null"}}
```

`summary` (at most 300 characters, in the owner's response language) is the only free text shown, labelled as the
bot's reading. Invalid JSON: the standard retry (`src/adapters/CLAUDE.md`, Agent Output Format Standards). A valid
answer whose checks fail for a note: one retry with the refusal as a tool note; a second failure proposes `keep` with
a code line saying the bot could not propose.

### 10.5 Actions and executors

| Action | Existing capability | Code checks |
|---|---|---|
| `project` (owner, 2026-12-14: inbox only) | `ProjectManagementService.send_to_inbox` (`src/services/project_management_service.py:803`) with a new `InboxSourceKind.VOICE_NOTE`; the sender's `owner_text` is the transcript, so the item is `OWNER_WORDS`; no post in the project's channel | `project` resolves to exactly one open project (`match_projects`, `src/domain/project_names.py:170`); `project_text` 1..`TEXT_MAX_CHARS` (1,500) |
| `reminder` | a self-reminder through `AgentNotePort.create_note` (`src/ports/agent_note_port.py:33`), fired by the due-reminder sweep like any reminder | label ≤ 15 words; due in the future and within a year; RRULE parses |
| `memory` | the `$memory save` session pair (`MemoryFactService.confirm`, `src/services/memory_fact_service.py:43`), user part = the transcript (§10.6) | nothing from the model is stored: only the kind is taken |
| `keep` (owner, 2026-12-14) | the item stays in the Cabinet's history, and the note is appended to a workspace file `voice-notes/<YYYY-MM>.md` through `WorkspaceStorePort.put` (`src/ports/workspace_store_port.py:40`), so Smart finds it later with its `workspace` tool | none |
| `discard` | none (the item becomes `discarded`) | allowed only after a correction; refused on a first proposal (owner, 2026-12-14: no third button) |

Every executor is idempotent by `item_id`: the project inbox item id is already deterministic (`inbox_item_id`,
`src/domain/project_inbox.py:167`) with the item id as its turn id; the workspace append checks for the item's id line;
the reminder and the session pair need a create-if-absent by key, which `create_note` and `MemoryFactService.confirm`
do not offer today **(gap: two small additions)**.

### 10.6 History and memory

Nothing enters a chat session when a note arrives: the digest is literal and not written to history, like
`notify_ui_notice` (`src/services/user_notification_service.py:442`), and replies to it are taken before any agent turn.
Memory is reached only by an accepted `memory` action: the owner-confirmed session pair of `$memory save`, whose user
part is the transcript itself, verbatim, with the owner's corrections, under a code-written head that says it is a
voice note the owner recorded at that time and confirmed. No bot-written text is in that user part. This is the path
for the owner's own words (`decisions/memory_facts_owner_confirmed.md`); the memory-submission type (§11) is the path
for text that is not his own words. Until a voiceprint exists a transcript may hold another speaker's words; the
owner's decision covers that.

### 10.7 Failures after acceptance

Each step is retried by the task queue (a raise → redelivery) up to 3 attempts; then the item is `failed` with the
step's name and appears in the next digest as "a voice note from 14:32 could not be processed" with "Retry". The
ciphertext stays until the item is final, so a failed note can always be retried.

## 11. The memory inbox as an item type, and the migration

### 11.1 The mapping

| Memory inbox today (`docs/05_building_blocks/memory/ENGINEERING.md` §5.7) | As an item type `memory_submission` |
|---|---|
| MCP tool `submit_user_information`, day caps per user and client | source adapter; caps stay in the adapter |
| Lelik call note submitted under `LELIK_CALL_CLIENT` | a second source adapter of the same type (owner, 2026-12-14: stays here for now) |
| a submission `received` | an item `pending` (no `prepare`) |
| daily triage under the memory-write lease; `record_candidate`, `discard_submissions` | `process`, `schedule: interval` with `inbox_interval_days.memory_submission` (§9.10): the same agent, scope and caps; a candidate is the proposal (a submission merged into another's candidate is decided `merged` by the type, a discarded one `discarded` with its reason) |
| one literal count notice | `chat_detail: summary_only`: one digest line with the count |
| Cabinet "From your assistants", PIN, one card at a time, editable fields, True / Not true | the Cabinet inbox (PIN), the type's controls; options `true`, `not_true` |
| final pass an hour after the last True | `execute`, `batched(debounce = 1 h)`: the same final pass |
| `ANSWER_WINDOW` 30 days → `expired` | the type's built-in `inbox_expire_days` is 30 (§9.10) |

The attestation semantics are kept exactly: "True" attests authenticity, not an order; the final pass stays the only
writer of facts.

### 11.2 Migration (phases, no redesign of the internals)

1. **Interface first.** The triage pass and the final pass are wrapped as the type's `process` and `execute` behind
   `InboxItemTypePort`, still reading and writing the memory inbox's own store through a type-local adapter. The
   memory inbox shows in the Cabinet inbox and in `$inbox` digests. No data moves.
2. **Intake cut-over.** The MCP tool and the Lelik call summary call `OwnerInboxService.receive`; new submissions land
   in the owner inbox store. The old store gets nothing new and serves only its open records, which close within its
   30-day window.
3. **Drain and delete.** When the old store holds no open record, its repository, port, collection indexes and the
   memory-inbox Cabinet page are deleted (no dual read, no copy migration), with their tests, in one PR. The sweep's
   expiry and backstop jobs fold into the inbox tick.

## 12. Push and in-app inbox (later phase)

Plug in without touching types: the digest gains a push surface (a `PushNotificationPort` with an APNs adapter; the
device token registered by the app session): one push per digest, not per item. The app reads open items through
`GET /api/inbox` and decides through `POST /api/inbox/<item_id>` with its app session; each showing is a ledger record,
so a decision in chat withdraws or updates the push and a decision in the app redraws the chat digest. Open points for
that phase: whether a decision from a notification action needs an unlocked phone (recommended: yes, no Face ID), what
a fired reminder's push carries.

**Chat-born confirmations become item types in this phase** (owner, 2026-12-14): `$memory save`, `$task send`,
`$skill save`, `$drive-notes erase`, each a type with `schedule: immediate` and one more invariant, `chat_surface:
own`: the type keeps posting its own chat message (the command and its button, `decisions/confirm_command_button.md`)
instead of joining a digest, so the chat form the owner knows does not change, while the phone's list and push see
them as inbox items. Their codes stay the chat form; each family gains a confirm-by-reference beside confirm-by-code,
because a held task keeps its code only as a keyed digest (`decisions/external_task_confirmation_and_alerts.md`) and
the code must not be stored again for push.

## 13. iOS platform constraints (proven by the spike)

- `AudioRecordingIntent` must also be a `LiveActivityIntent`; otherwise it runs in the widget extension, which has no
  microphone.
- Siri: `perform()` returns at once and audio starts after it returns; starting audio inside `perform()` fails while
  Siri holds the audio session.
- The SoundAnalysis speech classifier does not run in the background, so speech detection is level-based on the
  voice-processed input, relative to the owner's first words (−15 dB), with wall-clock timers.
- `AVAudioEngine` with voice processing; restart on a configuration change (route change, interruption); full teardown
  at stop, or the next press fails to activate.
- Tones play through the capture engine's own player node and must survive engine restarts.
- A Live Activity must exist for the whole recording.
- Controls work only after the app has been opened once after install.
- Added by this design, to confirm in the next spike: a Secure Enclave signing key without biometry signs while locked
  (§8.1); CryptoKit's raw X-Wing encapsulation API (§6.2); badge permission (§7.8).

## 14. Hexagonal placement

| Layer | New | Reused |
|---|---|---|
| `domain/` | `owner_inbox.py` (`OwnerInboxItem`, states and transitions), `owner_inbox_policy.py` (`InboxTypePolicy`, schedule arithmetic), `owner_inbox_proposal.py` (`InboxProposal`, `InboxDecision`, `DecisionOutcome`), `owner_inbox_digest.py` (`InboxDigest`, the reply grammar); `interactive_selection.py` (`InteractiveSelection`, the picker, §9.7); `setting_registry.py` gains the inbox families and scalars and the value kinds `TIME_LIST`, `TIME_RANGE` (§9.10); `voice_note.py` (the voice payload, actions and their checks); `voice_note_envelope.py` (header parse, chunk framing, HKDF info; no crypto calls); `passkey_app_key.py` gains `note_submit`; `passkey.py` gains `CAPTURE_KEY`; `project_inbox.py` gains `VOICE_NOTE` | `interactive_binding.py`, `project_names.py`, `agent_note.py`, `messaging.RichContent` |
| `ports/` | `owner_inbox_repository.py` (items, schedule state, run lock); `owner_inbox_item_type_port.py`; `owner_inbox_delivery_ledger.py`; `sealed_note_opener_port.py` | `AudioTranscriptionPort`, `ChoiceHandlerPort`, `SignerVerifierPort`, `WindowCounter`, `DeviceSessionRepository`, `AgentNotePort`, `WorkspaceStorePort`, `MemoryInboxRepository` (until phase 3 of §11.2), the task queue, the private media storage port **(which one fits a binary blob: check at build)** |
| `adapters/` | `firestore_owner_inbox_repository.py`, `firestore_owner_inbox_delivery_ledger.py` (each with its store kit); `gcp_kms_note_opener_adapter.py` (KMS `Decapsulate` or RSA `AsymmetricDecrypt`, then AES-GCM via `cryptography`); Slack and Telegram renderers of `inbox_digest`; the Slack checkboxes picker and the plain-text multi-number reply (§9.7) | the app-key verifier, the interactive codec |
| `services/` | `owner_inbox_service.py` (receive, run, decide, correct, redraw, `$inbox`); `owner_inbox_choice.py` (the `owner_inbox` and `owner_inbox_pick` click handlers); `voice_note_item_type.py` and `voice_note_actions.py`; `memory_submission_item_type.py` (wraps today's passes, §11) | `RichContentService`, `ProjectManagementService`, `MemoryFactService`, `MemoryInboxTriagePass`, `MemoryInboxFinalPass`, `ConfigurationService` (constructor-injected) |
| `agents/` | `voice_note_agent.py` | the consolidation agent's triage task |
| `handlers/` | `/worker` types `owner_inbox_prepare`, `owner_inbox_process`, `owner_inbox_execute`, `owner_inbox_tick`; `$inbox` in `ConversationHandler`; its reply check widens from the memory review to `OwnerInboxService.answer_reply` | |
| `web/` | `voice_notes_api.py` (the voice source adapter, key, report); capture-key registration in `device_auth_app.py`; the Cabinet "Inbox" and its Settings group | the memory-inbox MCP route, the owner's administration area (rows generated from the registry) (re-pointed in §11.2 phase 2) |
| `composition/` | `owner_inbox_setup.py` (registers types, builds the service and runner) | `application_graph.py`, `voice_call_summary.py` |

## 15. Data stored and retention

| Where | What | Until |
|---|---|---|
| Phone `queue/`, `quarantine/` | ciphertext `.vnote` | the server's ack; never auto-deleted otherwise |
| Phone Secure Enclave / Keychain | capture key (non-extractable); server public key (not secret) | revocation or reinstall |
| Phone event log | ids, sizes, statuses | ring buffer of 500 events |
| GCS private bucket | ciphertext `.vnote` | the item is final (decided and executed, discarded, expired) |
| Firestore owner inbox | items: ids, times, state, payload (transcript, submission text), proposal revisions, corrections, decision, effect ref | `purge_after` 30 days after final; a 90-day id tombstone for voice notes (§7.3) |
| Firestore schedule state | per user and type: `due_at`, last run, lock | while the type is registered |
| Firestore delivery ledger | showings | 30 days after the item is final |
| Cloud Run `/tmp` | WAV during one `prepare` | the step's `finally` |
| KMS | X-Wing key versions | rotation + 90 days, then destroyed |
| Effects | project inbox item, reminder, session pair (→ facts by consolidation), workspace file, facts from the final pass | their own rules |

## 16. Phases

1. **Capture to transcript, on the inbox.** App: capture, sealer, queue, sender, status line, capture key (§5–§8).
   Server: the owner inbox core (store, service, tick runner with quiet hours, ledger, `inbox_digest` on Slack and
   Telegram, `$inbox` with its picker and `status`, the inbox settings in the registry, read from the SYSTEM document
   and the user's level map), the voice source adapter and the voice type with `prepare` (KMS, transcription) and a **code-only
   `process`** that proposes `keep` for every note. The digest shows transcripts with "Accept" (keep: Cabinet +
   workspace file) and "To Cabinet"; the Cabinet "Inbox" lists them. Nothing built here is replaced later.
2. **Proposals.** `VoiceNoteAgent` replaces the code-only `process`; the `project`, `reminder`, `memory`, `discard`
   executors (with the two idempotency additions); corrections by reply and in the Cabinet.
3. **The memory inbox joins** (§11.2 steps 1–3), Lelik call notes with it.
4. **Push and the in-app inbox** (§12).
5. **Later:** a server-side voiceprint (at `prepare`, segments by speaker; other speakers' segments cut or flagged
   before the proposal; its own RFC: enrolment, a biometric template, consent of others); further types such as bank
   transactions (§9.9).

## 17. Risks

- **Cloud KMS KEMs are Preview:** no SLA; a change could block decryption of queued notes. Mitigated by the header's
  algorithm id and the RSA-OAEP fallback built into the opener (§6.2), and by `prepare` running within minutes.
- **iOS background time is not guaranteed:** the in-process send may not finish; the background session then sends at
  the system's discretion, possibly hours later. The owner sees it on the badge.
- **The level-based speech detector** may cut a quiet speaker or keep recording in noise; the 5-minute cap bounds it.
- **One inbox for every source** concentrates risk: a bug in the runner stalls all types. Mitigated by per-type run
  locks, per-item attempts and the tick's backstop; the memory type keeps its lease.
- **Text from outside in chat:** a `full` type puts outside text in the owner's channel; it is posted literally (never
  formatted or obeyed) and never written to history. The memory type stays `summary_only`.
- **Two new trigger paths into writes** (reminder, project inbox) from a model proposal: the owner's decision is the
  gate, the executor runs only code-checked fields, and the digest shows exactly those fields.
- **Executor idempotency gaps** (§10.5) must be closed in phase 2, or a retried acceptance can duplicate a reminder or
  a session pair.
- **Once a day is slow for "today" notes:** a note about later today, recorded after the morning run, is proposed
  the next morning, and a past reminder time becomes `keep`. Accepted by the owner's choice; `$inbox` is the way out
  (§10.3).
- **Settings edited by hand in the database** can be mistyped: an invalid value is skipped with a log line and the
  next level applies (§9.10), so a typo degrades to the default, never to a stalled inbox.
- **The digest is outside history:** the main chat's Smart does not know an item unless its effect is visible to it
  (inbox board, reminders, workspace, facts). Accepted.

## 18. Open questions for the owner

None open: every question of the first two drafts is decided (§2). What remains are build-time checks, each marked
**(unverified)** where it is stated: the iOS 26 locked-device intent property (§5), raw X-Wing encapsulation in
CryptoKit (§6.2), a non-biometric Secure Enclave key signing while locked (§8.1), badge permission (§7.8), the
background-time figure (§7.2), Slack's block limit (§9.6) and `state.values` in a message's checkbox payload (§9.7),
and which storage port fits a binary blob (§14).
