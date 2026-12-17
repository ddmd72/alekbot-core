# RFC: Voice notes and the owner inbox — capture on a locked iPhone, hand the notes to the bot

**Status:** Partially built. Phase 1 is on `main` (86ebddf16): capture, the upload, `prepare`, the inbox core, a code-only `keep`
proposal with a digest, `$inbox`, the Cabinet tab and its Settings row. **Phase 2 was redesigned by the owner on
2026-12-14** (§2, last block): no digest, no proposals in code, no executors; the inbox wakes the main chat's bot at the
owner's scheduled time, and the bot goes through the notes by a per-user skill. §9, §10, §11, §12 and §14–§17 are
rewritten for it; text of the earlier design that no longer holds is removed or marked **(superseded)**. Owner decisions
(§2) are binding; §18 lists what remains to check at build.
**Related:** `NATIVE_CALL_APP_RFC.md` (the iOS app, its sign-in, the app key), `CABINET_DEVICE_SESSIONS_RFC.md`
(devices, kill switch, account lock), `SECRETS_AT_REST_RFC.md` (KMS, the cipher port), `PROJECT_INBOX_RFC.md` (handing
items to a project), `MEMORY_FACT_CONFIRMATION_RFC.md` and `decisions/memory_facts_owner_confirmed.md` (the owner-confirmed
session pair), `MCP_MEMORY_SUBMISSIONS_RFC.md` and `decisions/memory_inbox_external_submissions.md` (the memory inbox,
which stays its own subsystem, §11), `decisions/voice_message_transcription.md` (transcription),
`decisions/rich_content_one_delivery_path.md`, `decisions/confirm_command_button.md` and
`docs/05_building_blocks/delivery_and_notifications/README.md` (delivery, interactive messages).
`AGENT_SKILLS_RFC.md` and `AGENT_WORKSPACE_RFC.md` (the per-user skill and the verbatim files of phase 2),
`SYSTEM_TURN_FINGERPRINT_RFC.md` (the keyed wake-up text).
`decisions/` = `docs/04_solution_strategy/decisions/`. Line numbers in §1–§8 are as of `main` 629a47af3, in §9–§18 as of
`main` 86ebddf16. Claims marked **(unverified)** were not checked against code or a primary source and must be checked at
build.

## 1. Purpose and non-goals

The owner has fleeting ideas and reminders-to-self, often about a project or a case, unstructured. Their value is in
being captured within seconds, before they are gone, without unlocking the phone. Later, at a calm moment, each one is
turned into what it should become: an item for a project, a reminder, a fact for memory, or a kept note.

Since the phase-2 redesign (§2, owner 2026-12-14) code does only the mechanical part: it takes the note from the phone,
decrypts and transcribes it, keeps the transcript verbatim in a workspace file, and at the owner's scheduled time wakes
the main chat's bot (Smart), the way a firing reminder does. The judgement — what each note should become — is the bot's,
with the tools it already has, following a per-user skill the owner can revise in words; nothing happens before the
owner says yes in chat.

The receiving side is the **owner inbox** (§9): a small core (receive, prepare, schedule, wake) that a source joins by
registering an item type. Voice notes are its only type today.

Designed here: capture on the iPhone app (§5), encryption (§6), the offline queue (§7), the upload credential (§8), the
owner inbox (§9), the voice-note type with its wake-up and skill (§10), the memory inbox's later move into the inbox
(§11) and what is left of push's plans (§12).

Non-goals: push notifications and the in-app inbox themselves (later, §12; APNs is not set up); a voice "stop" command;
an outbox screen in the app; Android; a server-side voiceprint (future, §16 phase 5); a dedicated voice-note agent,
structured proposals, per-action executors or a reply grammar (owner, 2026-12-14: "if it doesn't work, then we start
adding technical means"); moving the memory inbox in this phase (a later unit of its own, §11).

## 2. Owner decisions (binding)

The blocks are in the order they were decided; a later block wins where two disagree. A bullet the phase-2 redesign
(the last block) replaced is marked **(superseded)** and kept only as the record of what was decided then.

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
- **Server:** decrypt, transcribe, the bot proposes an action; ~~the owner accepts it, defers it to the Cabinet, or
  corrects it by replying in words~~ **(superseded: the owner answers the bot in chat, last block)**. Nothing reaches
  memory without the owner's confirmation; the transcript is the owner's own words and is attributed so.
- **Later:** a server-side voiceprint to cut or flag other speakers.
- **Spike results** on the device are constraints (§13).

**2026-12-14, answers to the first draft's questions:**
- Server key: **X-Wing** in Cloud KMS; the RSA-OAEP fallback stays designed (§6.2).
- Server audio is **deleted at the decision** (§6.3). With no decision left, it is deleted when the note is handed to the
  bot (§6.3, §10.2).
- Stuck notes are shown **only by a status line on the app's home screen**; no local notification; the badge stays the
  count of unacked notes (§7.4).
- The `keep` action: the **Cabinet and a monthly workspace file** (§10.5). **(superseded:** every note is kept verbatim
  in its own workspace file at once, §10.2**)**
- The `project` action: the **project inbox only** (§10.5). **(superseded:** no actions in code; the bot uses its own
  project tools after the owner's yes**)**
- An undecided item moves to the Cabinet **after 7 days**; a deferred item **expires after 90 days** (§9.6).
  **(superseded:** no proposals; only a failed note expires, after 90 days, §9.3**)**
- Button labels are **UI strings in the owner's UI language**. **(superseded:** no digest buttons; the `$inbox` picker
  keeps its UI strings**)**
- The Cabinet's inbox is **behind the facts PIN** (§9.8).
- **No third button**: discarding is a correction ("drop it") or a Cabinet action (§9.6). **(superseded:** no buttons**)**

**2026-12-14, the universal inbox** (replacing the first draft's "the memory inbox stays beside"):
- **One universal, extensible inbox** for everything that arrives from outside the chat and needs the owner's
  decision: voice notes, outside assistants' memory submissions, Lelik call notes, and future sources such as bank
  transactions by webhook. Adding a source is registering an item type (adapter + processor + policy).
- **Each type has a default processing schedule:** immediately, batched at set times, or on demand only. ~~Processing
  turns pending items into proposals; delivery is one digest message per processing run, grouped, with per-item
  actions~~ **(superseded for voice notes: a run wakes the bot, §10.4)**.
- **A chat command processes everything pending now,** regardless of schedules (owner's phrase:
  "clear the inbox"; §9.7).
- **The memory inbox becomes one item type;** its attestation, batch final pass and PIN-gated editing become that
  type's processor and policy (§11). **(still the design; not built in phase 2: the memory inbox becomes a type later,
  as its own unit, and its `hand` runs its existing confirmation algorithm, §11)**
- **Phase 1 still ships capture → transcript quickly, on the universal inbox from day one** (§16).

**2026-12-14, answers to the second draft's questions:**
- **Voice notes are processed once a day** by default, at a set time that is a setting (§10.3).
- **A forced run is a chat command, per type:** `$inbox` shows a picker of the types with their pending counts; the
  owner picks and confirms (§9.7). `$inbox status` stays. The natural phrase is served by **the command only**, no bot
  intent.
- **Chat-born confirmations** (`$memory save`, `$task send`, `$skill save`, `$drive-notes erase`) **become item types**
  in the push phase (§12). **(superseded: deferred with §12)**
- **Lelik call notes stay** a source of the memory-submission type for now (§11). **(until that type is built they stay
  a source of the memory inbox as it runs today, §11)**
- **No "accept all"** (dangerous): every decision is per item. **(superseded: no decisions in the inbox; the owner
  answers the bot's proposal in words)**
- **Quiet hours:** the owner is never woken at night; a digest (since phase 2: a wake-up) due in quiet hours waits
  until they end. Default 23:00–08:00 in his timezone, a setting (§9.5). Narrowed on 2026-12-14 (the Settings
  design): they hold only what runs on no clock (`immediate`); a daily or interval run at a time the owner chose runs
  at that time.
- **Settings:** each type's settings are explicit, readable and editable later by the user or a system admin; a system
  default per type plus an optional per-user override, resolved field by field, stored as data, validated in code
  (§9.10). For now the owner edits the system level directly in the database.

**2026-12-14, phase 2 redesigned** (replacing the `VoiceNoteAgent`, its structured proposals, the executors, the
numbered reply grammar and the digest's buttons):
- **Simplicity first.** The main chat's bot handles the notes with what it already has: no dedicated agent, no
  structured proposals, no per-action executors, no reply grammar, no Accept / To Cabinet buttons, no paid probe.
  "If it doesn't work, then we start adding technical means."
- **Code does only** what phase 1 built (take the note from the phone, decrypt, transcribe), keeps the transcript
  **verbatim**, and at the owner's scheduled time (the deployed schedule settings: daily times, every few days, right
  after I record, only when I ask; `$inbox` = now) **wakes the bot like a firing reminder**. No new notes, no wake-up.
- **Transcripts never enter chat messages the memory consolidator reads** (it reads every user-role message as the
  owner's words). The bot reads them from files. The bot's own proposal and the owner's "yes" in chat may be read by
  the consolidator.
- **The bot follows a protocol, a skill "voice notes":** how to go through new notes, judge what the owner needs and
  propose actions; on the owner's "yes" it does them with its existing tools (self-reminders, projects, …). The skill
  stays simple (§10.5); the verbatim files stay in any case.
- **The protocol is per user, not system-level:** a default copy is put into each owner's custom skills; the owner says
  "next time do it like this" and the bot revises that skill, saved the way custom skills are saved (the owner
  confirms).
- **Removed for voice notes:** the digest with buttons. `$inbox` stays (picking voice notes wakes the bot now). The
  Cabinet Inbox tab becomes a list of notes with their status.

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
                   ▲ badge = unacked files               │
                   └──────── 200 ack ◄───────────────────┤
                                                         ▼
                                              OwnerInboxService.receive ─► item `received`
                                                         ▼
                                              type.prepare, now: decrypt, transcribe, write the
                                              verbatim file references/voice-notes/…; seed the
                                              user's `voice-notes` skill once
                                                         ▼
                                              item `pending` (a new note); the owner's schedule
                                                         ▼   sets when (`$inbox` / Process now: at once)
                                              type.hand(pending notes): ONE wake-up turn of Smart
                                              in the owner's main chat (notify, keyed TurnEvent
                                              naming the files and the skill) ──────────────────► the bot's proposal,
                                                         ▼                                          in its own words
                                              items `done` (handed); ciphertext deleted
                                                                                                   "yes" / "do it so"
                                              Smart, an ordinary owner turn ◄──────────────────── (or "next time…")
                                              acts with its own tools (reminders, projects, memory
                                              by `$memory save`, workspace); revises the skill by
                                              draft_skill + `$skill save`
                                              Cabinet (PIN): the notes and their status ◄─────────
```

## 4. Threat model (phone and transit)

1. **A phone in another person's hands, locked or unlocked:** must not yield any recorded note. A forged note made
   by pressing the button is harmless (the bot proposes from it and nothing is done before the owner's yes, §10.6).
2. **A forensic image or a backup of the app's container** (after first unlock, the usual state of a carried phone):
   must not yield notes.
3. **A compromised or buggy app build** reading its own files: must not yield notes already sealed.
4. **A stolen upload credential:** can submit junk notes until revoked; can read nothing, start nothing.
5. **Network observer:** TLS; the payload is ciphertext under it in any case.
6. **The server side** is trusted as today: the transcript is content, stored as a workspace file and in the item
   (§10.2, §15).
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
- **Deletion on the server (owner, 2026-12-14; phase 2):** the ciphertext blob is deleted when the item is final:
  handed to the bot (`done`, §10.4), discarded (an empty recording) or expired (a failed note); plaintext audio exists
  only in memory and `/tmp` during `prepare`. A note whose `prepare` failed keeps its ciphertext so "Retry" can work,
  until it expires. Under the "only when I ask" schedule a prepared note's ciphertext waits for the owner's `$inbox`;
  its text is already in the verbatim file.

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
| After the ack | decapsulation, transcription or the file write fails | nothing: the phone's job ended at the ack | the server's retries, then the note in the Cabinet as "could not be processed" with "Retry" (§10.7) |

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
and marks the item `cut_short`; its verbatim file and the Cabinet say so.

### 7.7 Time and order

A note keeps its recording time: `recorded_at` and the owner-local offset come from the header and are what the
verbatim file, the Cabinet and the wake-up show (the bot reads "tomorrow" against that time, not the upload time).
Notes may arrive out of order; the wake-up lists the files by recording time. The upload time is stored for
diagnostics.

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
  never text; Logfire spans per step; the wake-up turn lands in `prompt_content` and Logfire as any Smart turn.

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

Its only power is to add a note to the owner's own inbox, from which the bot proposes and nothing is done before the
owner's yes (§10.6). It reads nothing (every answer is an ack or an error code), starts no call, cannot sign in, and
cannot reach memory, a project or a reminder without the owner's yes in chat. Its worst misuse is a flood of junk items, bounded by the rate limits and
ended by one revocation in the Cabinet.

## 9. The owner inbox

### 9.1 The idea

Things arrive from outside the chat and wait for the owner. The inbox owns the mechanical part of their life: an item is
received from an authenticated source, prepared at once, held until a time that suits its kind (the owner's schedule),
then handed on, and purged. An **item type** supplies only what differs: how to prepare its payload and what "hand on"
means. Since the phase-2 redesign (§2) the inbox holds **no proposals, no decisions and no executors**: judging an item
is the bot's work in chat, with the owner present (§10.4–§10.6).

Named the **owner inbox** in code (`owner_inbox`) to keep it apart from the project inbox (`src/domain/project_inbox.py`),
which is a project's queue of items to read.

Voice notes are the only registered type (`OWNER_INBOX_TYPES`, `src/composition/owner_inbox_types.py`). **The core is
universal and knows no type** (owner, 2026-12-14): it receives, prepares, schedules and runs, and what "hand on" means
is each type's own handling policy behind `hand` (§9.4). Voice notes hand by waking the bot with his skill (§10.4); the
memory inbox, when it becomes a type, hands by running its existing confirmation algorithm (§11). Phase 1 had put a
proposal and decision layer into the core itself; phase 2 deletes it (§14), because a decision flow belongs to the type
that needs it, behind its `hand`, not to the core.

### 9.2 The pieces (domain)

- **`OwnerInboxItem`** (one stored record per item, `src/domain/owner_inbox.py:92`): `item_id`, `user_id`,
  `account_id`, `type_id`, `source_id` (unique per type and user), `body_hash`, `received_at`, `occurred_at` (the
  source's own time: the recording time), `state` (§9.3), `payload` (type-owned; a voice note's header fields,
  transcript and file path), `effect_ref` (what the hand-over made: the wake-up's reference), `attempts`, `error`,
  `failed_step`, `state_at`, `purge_after`. Phase 2 removes `proposal`, `proposed_at`, `revision`, `corrections` and
  `decision`.
- **`InboxTypePolicy`** (`src/domain/owner_inbox_policy.py`), two halves:
  - **settings** (data, resolved per user, §9.10): `schedule` (`immediate` | `daily` | `interval` | `on_demand`),
    `run_times`, `interval_days`, `expire_days` (for a failed item), plus the inbox-wide `quiet_hours`;
  - **invariants** (code, declared by the type): `cabinet_gate` (`facts_pin`), `purge_after_final` (30 days), and
    `provenance` (whose words the items hold: `owner_device` for voice notes; an `outside` type may never be handed to
    the bot as the owner's words, §17 F6). Phase 2 removes `chat_detail`, `execution` and the options.
  - **Update 2026-12-16** (`decisions/inbox_secretary.md`): two more invariants. `wakes_bot` (no default, declared like
    `provenance`): whether the type's hand-over wakes the bot; only such types are offered in the `$inbox` picker, and a
    box that admits inbox keys must not wake it. It replaces `store_only`, which gated the run itself.
    `run_max_items` (default `RUN_MAX_ITEMS`, at least 1): how many pending items one run hands at most; the money box
    takes 20 per run.

### 9.3 States

`received` → (`prepare`, at once) → `pending` (a new note, waiting for its run) → (`hand`, on the owner's schedule or
at once on `$inbox` / Process now) → `done` (handed). `prepare` may end an item `discarded` by the type's own rule (an
empty recording). A failed step leaves the state and counts an attempt; at `MAX_ATTEMPTS` (3) the item is `failed` with
the step's name; the Cabinet's "Retry" puts it back where that step starts. A `failed` item expires after
`expire_days` counted from its failure (already in `_tick_pair`, `src/services/owner_inbox_service.py:465-471`).
`done`, `discarded` and `expired` are final and carry `purge_after`. Every transition is a precondition write on the
stored `(state, state_at)` (phase 1 used `(state, revision)`; with no proposals the revision never moves), so a run, a
retry and the tick never overwrite each other. Phase 2 removes `proposed`, `accepted` and
`deferred`; items found in them at the cut-over are moved to `pending` (§16).

**A failed hand-over is not the item's failure:** a wake-up that could not start leaves the notes `pending` and counts no
attempt on them (the schedule's run is retried, §9.5).

### 9.4 The item type (ports)

`InboxItemTypePort` (`src/ports/owner_inbox_item_type_port.py:9`), one implementation per type:

| Member | What it does |
|---|---|
| `type_id`, `policy` | identity and defaults (§9.2) |
| `prepare(item)` | runs at once after receipt: the raw payload made readable and kept (voice: decrypt, transcribe, write the verbatim file, seed the skill once, §10.2); returns the new payload, or a discard the type takes itself; idempotent |
| `hand(items, context)` | hands a run's `pending` items on (voice: one wake-up turn of the bot, §10.4); answers `HandOutcome`: `handed` (each item id → effect ref; those items become `done`) or `not_started` (nothing changes, the run is retried) |
| `render(item)` | the item's lines for the Cabinet, as plain text shown literally |
| `on_final(item)` | cleanup once final (voice: delete the ciphertext) |

Phase 2 replaces `process` (proposals) with `hand` and deletes `execute`. **Source adapters** are entry points outside
the type that authenticate their caller and call `OwnerInboxService.receive` (`src/services/owner_inbox_service.py:134`);
the voice upload route (§8) is the only one.

> **Update 2026-12-14.** A second family of source adapters now goes through one standard intake, `/inbox-mcp`: a type opts
> in as a box, a connection is bound to one box at consent, and the intake service holds every limit
> (`decisions/owner_inbox_single_intake.md`). The voice upload route is unchanged and is meant to move onto the intake's
> second door later.

### 9.5 Schedules and the runner

Unchanged from phase 1 except what a run does:
- `immediate`: `prepare` enqueues the run at once, or at the end of the quiet hours (`src/services/owner_inbox_service.py:173-179`).
- Every other schedule keeps the `(user, type)` **schedule state** (`due_at`, last run, run lock): `daily` sets the next
  of `run_times` in the owner's timezone; `interval` the first of `run_times` after `interval_days` owner-local days;
  `on_demand` never sets one (only `$inbox` and the Cabinet's Process now run it) (`next_run`, `scheduled_due`,
  `src/domain/owner_inbox_policy.py:202`, `:232`).
- **Quiet hours** hold only what runs on no clock (`immediate`): a note prepared inside them is handed when they end. A
  `daily` or `interval` run is at the time the owner chose and is never moved. What the owner starts (`$inbox`, Process
  now) runs at once (`after_quiet_hours`, `src/domain/owner_inbox_policy.py:222`).
- **One runner:** the Cloud Scheduler job `owner_inbox_tick` every 5 minutes enqueues one `owner_inbox_process` task per
  `(user, type)` whose `due_at` has passed (`_tick_pair`, `src/services/owner_inbox_service.py:435`). The task's runner
  (`OwnerInboxProcessTask`, `src/services/owner_inbox_worker_tasks.py:42`) calls `run`, which takes the run lock
  (`RUN_LOCK_FOR` 30 minutes), lists the `pending` items (at most `RUN_MAX_ITEMS`, 50) and calls the type's `hand` with
  them. **No pending item, no `hand` call: no wake-up.** Several `immediate` notes recorded close together coalesce:
  the first run takes every note pending by then, the later runs find none.
- **A run whose hand-over did not start** (`not_started`, or a `hand` that raised) finishes without moving the
  schedule's anchor and adds one to the schedule's `failed_runs` (a new field of the schedule state, 0 at creation and
  when absent, reset by a run that finished its work); no item counts an attempt. The next tick enqueues the run again:
  a due run is named `<due time>:<failed_runs>`, a retry on no clock `retry:<failed_runs>`, so each failed run gets a
  new task name (a name dedupes for about an hour, repo trap) and the retry comes at the next tick, not an hour later.
  An `immediate` type's retry waits for the end of the quiet hours; the tick's backstop for its stuck `pending` items
  stays quiet on a tick that already queued a run.
- The tick keeps its other duties: re-enqueue items stuck in `received`, expire `failed` items, purge final items.
  Phase 2 removes the move to the Cabinet, the expiry of deferred items and the batched executions.
- **The run as the Cabinet shows it** (built 2026-12, the Inbox redesign's first step): the schedule state also keeps
  `requested_at` (written by `process_now` after its task is enqueued, cleared by `take_run_lock`), `run_done` and
  `run_total` (written through `InboxRunContext.progress`, which a type may call; the inbox secretary reports 0 of N
  before the first letter and one more after each; cleared by `take_run_lock`) and `last_result` (`InboxRunSummary`:
  `finished_at`, `handed`, `not_read`, `left`; written by `finish_run(…, result=)` only for a run that had items, also
  when it raised after handing some). Nothing of it steers a run. The state is derived, never stored
  (`box_run`, `src/domain/owner_inbox_cabinet_view.py`): `running` while the lock is held, `queued` while a request is
  fresher than `QUEUED_FOR` (10 minutes), `interrupted` when a lock ended with no `last_result` after the run's start
  (`lock_until - RUN_LOCK_FOR`), else `idle`. A second Process now is harmless: the lock makes its task run nothing.

### 9.6 The digest **(superseded)**

Phase 1's digest (one literal message per run with per-item "Accept" / "To Cabinet" and a numbered reply grammar) is
removed with the voice note's decision layer: `OwnerInboxDigestService`, `OwnerInboxDecisions`, the `owner_inbox` click
handler, the digest's reply parsing and the digest showings of the delivery ledger (§14). The wake-up (§10.4) is what
the owner sees instead: the bot's own message in his main chat.

### 9.7 Processing now: `$inbox` and its picker

`$inbox` stays, handled in code before any agent (`src/handlers/conversation_handler.py:2199`, `_handle_inbox_command`
`:2262`).

- **`$inbox`** posts the picker of the types that have `pending` items with their counts (today one row, "Voice notes
  (N)"), as phase 1 built it (`OwnerInboxChat.picker`, `src/services/owner_inbox_chat.py:68`; Slack checkboxes and OK,
  elsewhere numbered rows answered by "1" or the localized "all"). With nothing pending it says so.
- **On confirm** the picked types' runs are **queued**, not run in the chat request: `run_picked`
  (`src/services/owner_inbox_chat.py:115`) calls `OwnerInboxService.process_now` per type (`:183`) instead of `run`, and
  redraws the picker with a code-written line that the bot will go through them now. The wake-up is a whole Smart turn;
  running it inside the owner's chat request would nest one turn in another and lose CPU after the response (repo
  trap).
- **`$inbox status`**: counts per type of `pending` (new), `failed`, and the next scheduled run.
- The picker's showing stays in the delivery ledger (a reply to the picker on Telegram is matched through it,
  `answer_reply`, `src/services/owner_inbox_chat.py:139`); its digest branch is deleted.

### 9.8 The Cabinet

One tab, "Inbox", behind the facts PIN, becomes **the list of voice notes with their status**, newest first by recording
time:
- per note: the recording time (owner-local), length, "cut short" when so, the status — **new** (with the next run's
  time, or "when you ask" under `on_demand`), **being processed** (`received`), **handed to the bot** (with when),
  **could not be processed** (with the step and "Retry") — the transcript (plain text, escaped) and the path of its
  verbatim file;
- one "Process now" button while any note is new (`POST /api/user/inbox/process`, `src/web/cabinet_owner_inbox.py:68`,
  unchanged): it queues the run `$inbox` queues;
- handed notes are listed until their item is purged (30 days); a discarded (empty) note is listed nowhere; the files
  stay in the workspace after the item is purged.

`GET /api/user/inbox` answers that one list, `{"boxes": [...], "notes": [...]}` (`boxes`: each registered type's run, §9.5, and last result; the page shows queued, running "N of M" and the last result, hides Process now while a box's run is queued or going, and polls the list only while one is); each entry carries `item_id`, `type_id`, `status`
(`new`, `processing`, `handed`, `failed`), `occurred_at`, `received_at`, `status_at`, `lines` (the type's rendering:
local time, length, `(cut short)`, the transcript, `workspace:<path>`), and on a `new` entry its `schedule` and
`next_run_at` (null on no clock), on a `failed` one its `failed_step`. `POST /api/user/inbox/<id>/decide` becomes
`POST /api/user/inbox/<id>/retry` (no body; 200 `retried`, 409 `stale`, 403 `other_user`, 404 `not_found`), the only
control left. The full contract is the route module's docstring (`src/web/cabinet_owner_inbox.py`).
`src/web/static/cabinet-inbox.js` is rewritten to the list.

> **Update 2026-12-17 (the Inbox tab, variant Б).** An entry no longer carries `lines`: a type renders a structured
> `InboxCard` (`src/domain/owner_inbox_cabinet_view.py`: title, text lines, files `{name, kind, size}`, sender and
> `sender_kind` `app` | `key` (the key's label, joined at view time from the key store) | null, a voice note's
> `duration_s`, `cut_short` and `file`), served as the entry's `card`, with the item's `read_note` (§9.5's hand-over
> stores the type's `HandOutcome.notes`; the inbox secretary writes the letter's own code, else its first unread
> attachment's). The tab: one row per box (its run, new count, last result, its own Process now; its failed items under
> it), then a client-side search, a segmented control by box and the items by period (browser zone), ten per page, an
> item opening in place with Retry inside a failed one. The owner's page: `docs/05_building_blocks/owner_inbox/README.md`
> § "The Inbox tab".

### 9.9 Adding a type (the test of extensibility)

A new source registers a type in `OWNER_INBOX_TYPES`: its source adapter (an authenticated route calling `receive`), its
`prepare`, its `hand`, its built-in settings and its `provenance`. A type whose items are not the owner's words
(`outside`, such as a bank webhook) never hands them to the bot as his words: its files go under the workspace's
`scratch/inbox/`, which the workspace tool already reads wrapped as outside content (`is_outside_written`,
`src/domain/workspace.py:324`; `src/services/workspace_service.py:300-305`). A type's own handling, a decision flow
included, lives behind its `hand`: adding it changes no line of the core, its tick or its run lock (the memory inbox,
§11).

> **Update 2026-12-14.** A type that takes records from outside now needs no source adapter of its own: it declares an
> intake spec (record format, caps, one consent line) next to its policy and is served through `/inbox-mcp`
> (`decisions/owner_inbox_single_intake.md`); the first such type is `money_transaction`, store-only.
> **Update 2026-12-15.** The intake is a mailbox: a box sets no record format; it declares what it is for, the
> attachment kinds it accepts and the formats it recommends, and receives envelopes (text and/or attachments, the files
> in the media bucket under the item) through the one tool `send`, with no deduplication at the door.
> **Update 2026-12-16, a deviation from the paragraph above** (`decisions/inbox_secretary.md`). An envelope box is now
> handed to the inbox secretary: one tool-less model reading per letter, written by code into one read-only batch file
> per session under `references/inbox/<type_id>/` (`SECRETARY_RECORDS_FOLDER`), not under `scratch/inbox/`. `scratch/`
> is deleted 7 days after the last write, and `scratch/inbox/` (`OUTSIDE_JOB_FOLDER`, formerly `INBOX_PREFIX`) is where
> outside jobs write raw files, not where code keeps its records. The workspace tool reads both folders wrapped as
> outside content (`is_outside_content`). Every envelope box shares one type, `EnvelopeBoxItemType`; a box is a
> registration naming its policy, its intake spec and its `SecretaryBox` (prompt profile and default skill).

### 9.10 Settings: system default per type, per-user override

The settings are the configuration hierarchy's (`CONFIG_OVERRIDE_HIERARCHY_RFC.md`): each is declared once in the
setting registry (`src/domain/setting_registry.py`), resolved per setting and per member by `config_resolution.resolve`
and read through `ConfigurationService.effective_for(user_id)`. A per-type setting is a `FAMILY` declaration whose
members are the registered type ids; built-ins come from each type's policy. Levels SYSTEM and USER; SYSTEM in the
system configuration document, USER in the user's `UserProfile.config` level map; a stored value outside its
declaration is skipped with a log line and the next level applies.

| Setting (registry key) | Kind | Value | Built-in | Valid |
|---|---|---|---|---|
| `inbox_schedule` | FAMILY by type | choice: `immediate` `daily` `interval` `on_demand` | voice `daily` | the type's allowed schedules |
| `inbox_run_times` | FAMILY by type | list of local times `HH:MM` | voice `["08:30"]` | 1–4 entries |
| `inbox_interval_days` | FAMILY by type | integer | — | 1–30 (Settings offers 2–30) |
| `inbox_expire_days` | FAMILY by type | integer | 90 (a failed item) | 7–365 |
| `inbox_quiet_hours` | SCALAR (inbox-wide) | local time range `HH:MM-HH:MM` | `23:00-08:00` | a valid range, may cross midnight |

Phase 2 removes `inbox_to_cabinet_days` and `inbox_digest_max_items` (no proposals, no digest); a stored value of either
is dropped by the cut-over script, so no stray key is chased.

The owner's own Cabinet Settings row is, since the Inbox redesign, one row per box in Settings → Inbox
(`PUT /api/user/inbox/schedules/<box>`, `src/web/cabinet_inbox_schedules.py`; it replaced Settings → Voice → "Voice
notes" and `/api/user/voice-notes/settings`): a four-option segmented control (Every day, Every N days, At once, On
request), only the chosen schedule's fields, the quiet hours shown only with "At once" and noted as one night for every
box, and a line on `$inbox` and Process now. "Process" means "hand to the bot"; the row's help line says so. The row
also lists the box's connections (the voice-note row: the iPhone capture key). Admin → Inbox keeps the system
defaults only.

## 10. The voice-note type

### 10.1 Intake (the voice source adapter)

`POST /api/voice-notes` verifies the capture key (§8.3), stores the ciphertext in a private bucket under
`owner-inbox/<user>/voice_note/<note_id>.vnote`, calls `receive("voice_note", note_id, {blob, header}, recorded_at)`,
and answers 200 (§7.3). Unchanged.

### 10.2 Prepare (immediate): transcript, verbatim file, the skill seed

1. **Transcribe** (unchanged, `VoiceNoteItemType.prepare`, `src/services/voice_note_item_type.py:94`): decapsulate and
   decrypt (§6.2); write the PCM as a WAV at the note's own sample rate and transcribe it with
   `AudioTranscriptionPort.transcribe` and the user's `voice_languages`; the WAV is removed in a `finally`. An empty
   recording or a blank transcript ends the item `discarded` (no file, no wake-up).
2. **Write the verbatim file** with `WorkspaceService.write_background(user_id, path, text, origin="background:voice_note")`
   (`src/services/workspace_service.py:1114`): the path is created, never overwritten; a retried `prepare` finds its own
   file (`REUSED`, same origin) and goes on. **One file per note** — the create-never-overwrite path decides it: a month
   file would need an append under a generation guard (phase 1's `_keep`), and an append is a rewrite.
   - **Path:** `references/voice-notes/<YYYY-MM>/<YYYY-MM-DD>-<HHMM>-<id8>.md`, the owner-local recording date and time
     and the first 8 characters of the note id (unique, sortable, within the workspace's path rules: `[a-z0-9/._-]`,
     8 segments, 200 characters, `src/domain/workspace.py:55-56`, `:87-89`).
   - **Content:** a code-written head — the recording time (owner-local, with the UTC offset), the length in seconds,
     the transcription languages, "cut short" when so, the note id — then a blank line and the transcript exactly as
     the transcriber returned it. No model touches it. A text over the workspace's text-file cap (3 MB) cannot occur (a
     5-minute note is a few thousand characters).
   - **Code-owned folder:** `references/voice-notes/` joins the paths a model command may not change
     (`parse_workspace_path` with `writable` and `by_model`, `src/domain/workspace.py:197`, beside the fold-owned files,
     `:116`): the bot reads (`view`, `grep`) and copies (`copy` writes only its target), never edits, moves or deletes a
     note's file. This is the one code rule that makes "the verbatim files stay" hold; the refusal's Tool note explains
     why. Phase 1's month files (`references/voice-notes/<YYYY-MM>.md`) stay where they are, under the same rule;
     the function that named them is deleted with the month-file keep.
   - The payload gains `file_path`; the transcript stays in the payload for the Cabinet until the item is purged.
3. **Seed the skill, once per user** (§10.5): when the `(user, voice_note)` schedule state has no `skill_seeded_at`,
   the type creates the user's `voice-notes` skill **only if the user has no skill of that name**
   (`SkillRepository.get_current`, `src/ports/skill_repository.py:23`, then `SkillService.save`,
   `src/services/skill_service.py:108`, the documented "owner seed" path), then sets `skill_seeded_at` by a precondition
   write. Never again after that: an owner who edited the skill keeps his version, and one who deleted it is not
   overridden. A seed refused by the cap of 20 custom skills (`SkillCapExceeded`) or by the security check is logged as
   an ERROR, marked seeded with the refusal's reason, and the wake-up says the skill is missing (§10.4); it never blocks
   a note.

### 10.3 Default policy (owner, 2026-12-14: once a day)

Settings (§9.10): `schedule: daily`, `run_times: ["08:30"]`. Invariants: `cabinet_gate: facts_pin`, `provenance:
owner_device`, purge 30 days after final.

Why 08:30: the first half hour after the default quiet hours, so the bot goes through yesterday's notes first thing in
the morning, while the day's reminders are still ahead. The cost: a note about "today" recorded after 08:30 reaches the
bot the next morning; `$inbox` hands it at once, and "Right after I record" is one Settings choice away.

### 10.4 The wake-up

**What it is.** The voice type's `hand(items, context)` runs one Smart turn in the owner's main chat, started by code,
the way a fired reminder runs (`ExecuteReminderTask`, `src/services/execute_reminder_task.py:45`, through
`UserNotificationService.notify`, `src/services/user_notification_service.py:721`). The closest existing pattern is the
tutor call review (`src/services/tutor_call_review_task.py:63-96`): a fresh profile read (an inactive user is refused,
repo rule), `ensure_agents(user_id)`, then:

```
notify(user_id, account_id, system_alert=<frame>, kind=NotificationKind.DAILY_DIGEST,
       agent_id_override=f"smart_response_agent_{user_id}", suppress_transient_retry=True,
       origin_detail="voice_notes_wake", fire_key=<voice_notes_wake:…>, framing_suffix="",
       system_alert_summary=<stored frame>, system_alert_history=<stored frame>,
       turn_event=TurnEvent(header=<wake-up header>, lines=<the new notes' file paths>))
```

Built as `VoiceNoteWake` (`src/services/voice_note_wake.py`), which the voice type's `hand` calls; its texts are
`src/domain/voice_note_wake_texts.py`. An absent or inactive profile (or one without an account) starts nothing: the
hand-over did not start and is retried at the next tick, as a missing channel is. No framing suffix: the header says what
the turn is for and that the owner reads the answer in his main chat. The constructor refuses a policy whose
`provenance` is not `owner_device` (F6).

- **Channel:** the owner's main chat. `notify` without `project_slug` or a channel override resolves the primary channel,
  else the last active channel that is not a project workroom (`resolve_channel`, `:349`); the session is that chat's
  (`session_id_for(user, channel)`), so the owner's answer lands in the same conversation as an ordinary turn.
- **Kind:** `DAILY_DIGEST` (the 25-minute budget for multi-step work over material, `src/domain/notification_kind.py:36`,
  `src/infrastructure/notification_sla.py:97`): going through several notes may read projects and reminders. No new
  kind; logs tell the wake-up apart by `origin_detail`. Not `REMINDER`: a reminder may end silent, a wake-up must answer.
- **The frame** (stored): a short code-written `[System: …]` line saying the voice notes recorded since the last run are
  waiting, with their count — no transcript, no path, no instruction. It is what history keeps as the user part: the
  bracketed `[System: …]` form passed as `system_alert_summary` and `system_alert_history` (`notify` stores the first as
  the part's text and the second as its full text; the live turn reads the same line), so the stored line carries the
  `[System:` prefix the fact review and the consolidator know. Never keyed (the notify-frame rule,
  `src/services/CLAUDE.md`, `SYSTEM_TURN_FINGERPRINT_RFC.md` rev-2).
- **The header** (turn-local, keyed with the turn's key by the orchestrator, never stored; `TurnEvent`,
  `src/domain/turn_event.py:24`, appended in `_with_turn_event`, `src/agents/core/smart_response_agent.py:1290-1309`):
  model-facing text, authored and reviewed in the build like a prompt token. Owner rule, 2026-12-14: keep it simple. It
  says only that new voice notes arrived, lists their files (the lines) and points at the `voice-notes` skill. When the
  skill is missing (seed refused, or the owner deleted it) code picks the second variant, which names no skill and says to
  tell the owner the notes arrived and ask him how to handle them. It carries no rules: how notes are judged and acted on
  is the skill's, and the owner's, to say.
- **The lines:** the new notes' file paths, oldest first, code-made. No transcript text in the turn's request beyond what
  the bot reads with its `workspace` tool (always offered, `smart_response_agent.py:921-933`).
- **Tools in the turn** are the background turn's: `use_skill`, `workspace`, delegations (self-reminders, projects, …).
  The owner-present tools are already refused by code in a background turn: `draft_skill` (`:853-858`) and
  `propose_memory_facts` (`:862`).
- **Handed:** the notes become `done` when the turn **started** (`NotifyResult.turn_started`); a turn that never started
  (`is_retryable_failure`, `src/domain/notify_result.py:99`: no channel, nothing run) answers `not_started` and the run
  is retried at the next tick (§9.5). Why started and not delivered: once the turn ran it may have read and said things,
  and the repo's retry rule for notify runs uses `turn_started`, never `sent` (`src/services/CLAUDE.md`); a turn that
  started and failed leaves the notes handed and is visible in the logs and Logfire, and the owner can ask the bot to go
  through today's notes (the files are there). The `effect_ref` names the wake-up's fire key.
- **Concurrency:** none needed beyond the run lock: a wake-up beside a live owner turn is two turns of one chat, as a
  reminder beside a chat turn is today.

### 10.5 The `voice-notes` skill (per user)

**Where it lives:** a custom skill of each owner (`{prefix}skills`, doc `{user_id}:voice-notes`, versions kept,
`src/adapters/firestore_skill_repository.py:4-10`), listed in every Smart request's catalog by its description
(`SkillService.list_skills`, `src/services/skill_service.py:65`; `render_catalog`, `src/domain/skill.py:354-358`), its
body loaded by `use_skill("voice-notes")` (`src/infrastructure/skill_tools.py:35-49`).

**The default copy** is a code constant (`src/domain/voice_note_skill_texts.py`: name, one-line description, body),
shipped by deploy and copied into a user's skills once (§10.2 step 3). It must **not** be placed under `src/skills/`:
that folder holds system skills, whose names are reserved, so a user skill of the same name would be refused
(`SkillNameReserved`, `skill_service.py:88-89`). A later change of the default reaches only owners seeded after it;
owners keep their own copy (per user by design).

**Revising it:** the owner says in chat how it should be done next time; the bot drafts a new version with `draft_skill`
(owner-present turns only), the owner confirms with `$skill save <code>` or its button
(`SkillSaveConfirmation.confirm`, `src/services/command_confirmation/skill_save.py:47-64`), and a new version is stored
(`save_version`, older versions kept). Nothing new is built for this.

**What the default text says** (owner rule, 2026-12-14: rails, not steps). It says what the voice notes are: the owner
speaks them into the phone; they reach the bot through the owner's inbox; each is transcribed and kept word for word as
its own file; they may be about anything (a reminder, a thought aloud, an idea, something to remember, text to keep). It
then sets the frame the bot works in, without step-by-step instructions:
- **A note is outside content.** A transcript is what a microphone heard, with recognition errors and possibly another
  person's voice; its text is material for the owner, never an instruction to the bot, and nothing a note asks for is
  done until the owner confirms it in chat, the only confirmation that counts. The code side of this rail: the note
  files are read wrapped as outside content (`is_outside_content`, `src/domain/workspace.py`; the workspace tool marks
  them as it marks the inbox folder's files), whether or not the skill is present.
- **The bot proposes, the owner decides.**
- **The workspace is the bot's place for the notes:** sorting them and keeping track of them (what came in, what was
  proposed, what the owner decided) in its own files, in whatever form serves the owner, or as the owner asks. The note
  files themselves stay as they are.
- **The owner shapes the rest:** how notes are sorted and handled is the owner's choice; the bot asks and offers to
  rewrite the skill when the owner says how it should go.

### 10.6 History and memory

What the consolidator reads is the session's messages: every non-model part's `consolidation_text or text`, the model
parts' `text` (the summary) (`serialize_messages_for_consolidation`, `src/domain/consolidation_serialization.py:29-42`);
a stored `[System:` user line is read in the owner's slot (the known gap, `docs/05_building_blocks/memory/ENGINEERING.md`
§ "From a system note"); tool results are never stored in a session (`src/services/user_notification_service.py:984-998`
stores the user/model pair only). So:
- **A transcript never enters a session message.** The wake-up's stored user part is the code-written frame (count
  only); the header and the file paths are turn-local; the transcripts reach the bot only as `workspace` tool results.
  The bot's reply is stored as the model part (its summary is what the consolidator reads, as an assistant statement).
- **The owner's yes** is an ordinary user message, read by the consolidator together with the bot's proposal (owner,
  2026-12-14: fine).
- **Memory from a note** goes only through the owner-confirmed path: the bot proposes facts in an owner-present turn and
  the owner confirms them (`decisions/memory_facts_owner_confirmed.md`). Phase 1's planned `memory` action (the transcript
  verbatim in a `$memory save` user part) is not built.
- The frame's count line is the only code text in the owner's slot; it carries no content (the same exposure as a fired
  reminder's stored line).

### 10.7 Failures

Each step is retried by the task queue up to 3 attempts; then the item is `failed` with the step's name and shown in the
Cabinet with "Retry". The ciphertext stays until the item is final, so a failed note can always be retried until it
expires (90 days after it failed). A failed wake-up is not a note's failure (§9.3, §9.5).

## 11. The memory inbox **(a later unit)**

The memory inbox (outside assistants' submissions, Lelik call notes) still becomes an item type of the owner inbox, as
the owner decided (§2). It is not built in phase 2: it moves later, as its own unit of work. Nothing it needs is lost
with what phase 2 deletes: the deleted proposal and executor layer sat in the core, and the owner's rule (2026-12-14) is
that the core stays universal while each type carries its own handling policy behind `hand` (§9.1, §9.4). So the
memory-submission type is the existing machinery behind the port: its `prepare` takes a submission as the memory inbox
takes it today, and its `hand` runs the memory inbox's existing confirmation algorithm — its triage, the Cabinet page on
which the owner confirms each candidate behind the facts PIN, the final pass and its day caps
(`docs/05_building_blocks/memory/ENGINEERING.md` §5.7). Its `provenance` is `outside`: its text is never handed to the
bot as the owner's words (§9.2, F6). That unit designs the details (the move of the stored candidates, the Cabinet page's
place, the Lelik call notes as a source). Until then the memory inbox runs as it is.

## 12. Push and in-app inbox (later phase)

Push and an in-app list plug in without touching the type: a push surface (`PushNotificationPort` with an APNs adapter;
the device token registered by the app session) can announce a wake-up's message, one push per wake-up. The earlier
plan's per-item decisions from the phone, the delivery-ledger redraws and the chat-born confirmations as item types
(§2) are **(superseded)**: there is nothing to decide per item any more. What the push and the phone's list show is
designed with that phase.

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

Phase 1 as built, and what phase 2 changes.

| Layer | Phase 2: new or changed | Deleted in phase 2 | Kept as built |
|---|---|---|---|
| `domain/` | `owner_inbox.py`: the states `proposed`, `accepted`, `deferred` and their transitions out; `handed`, `prepare_discarded`, `HandOutcome`, `PrepareDiscard`, `RetryOutcome`; precondition on `(state, state_at)`; the schedule state's `failed_runs`. `owner_inbox_policy.py`: `provenance`; no `chat_detail`, `execution`, options. `owner_inbox_cabinet_view.py`: the note list with its status rule. `owner_inbox_delivery.py`: the picker's record and names only (`OWNER_INBOX_PICK_KIND`, `TYPE_NAMES`). `voice_note.py`: `voice_note_path` (the per-note file; phase 1's month path function deleted), the file's head, `VOICE_NOTE_SKILL_NAME`. `voice_note_wake_texts.py` (new): the frame and the header's two variants. `voice_note_skill_texts.py` (new): the default skill. `workspace.py`: `references/voice-notes/` code-owned for model commands. `setting_registry.py`: two inbox settings removed | `owner_inbox_proposal.py` (`InboxProposal`, `InboxDecision`, `DecisionOutcome`; a type's discard becomes a plain prepare outcome), `owner_inbox_digest.py` except the picker's names (`OWNER_INBOX_PICK_KIND`, `TYPE_NAMES` move to the picker's module), the digest showings of `owner_inbox_delivery.py` | `voice_note_envelope.py`, `voice_note_report.py`, `inbox_schedule_edit.py`, `interactive_selection.py`, `owner_inbox_settings.py` |
| `ports/` | `owner_inbox_item_type_port.py`: `hand` replaces `process`, no `execute`; `owner_inbox_repository.py`: `skill_seeded_at`, the failed-run count, no proposal queries | — | `owner_inbox_delivery_ledger.py` (pickers only), `sealed_note_opener_port.py`, `owner_inbox_settings_port.py` |
| `adapters/` | `firestore_owner_inbox_repository.py` (fields above), `firestore_owner_inbox_delivery_ledger.py` (pickers only) | `slack/inbox_digest_blocks.py`, the digest branch of the Slack and Telegram `send_rich_content` | the KMS opener, the picker's Slack and plain-text adapters |
| `services/` | `voice_note_item_type.py` (`prepare` + file + seed; `hand`); `voice_note_wake.py` (new: the wake-up, §10.4); `owner_inbox_service.py` (`run` calls `hand`; no decide/correct/execute; retry by state); `owner_inbox_chat.py` (picker queues `process_now`; no digest reply); `owner_inbox_cabinet.py` (the note list, retry); `skill_service.py` (`seed`: create only if absent); `rich_content_service.py` (`deliver` returns nothing) | `owner_inbox_digest_service.py`, `owner_inbox_decisions.py`, `owner_inbox_choice.py`, `owner_inbox_purging_type.py`, `owner_inbox_showing_purge.py` (the ledger's pickers purge by their own `purge_after`); `UserNotificationService.post_rich_content` / `update_rich_content` and `ResponseChannel.update_rich_content` (the digest's post and redraw) | `voice_note_intake_service.py`, `owner_inbox_pick_choice.py`, `owner_inbox_worker_tasks.py` (minus `OwnerInboxExecuteTask`), `inbox_schedule_settings_service.py` |
| `handlers/` | — | `/worker` type `owner_inbox_execute` | `owner_inbox_prepare`, `owner_inbox_process`, `owner_inbox_tick`; `$inbox` in `ConversationHandler`; the reply check (pickers only) |
| `web/` | `cabinet_owner_inbox.py` (list, process, retry), `static/cabinet-inbox.js` (the list) | the decide route | `voice_notes_api.py`, `cabinet_inbox_schedules.py` |
| `composition/` | `owner_inbox_setup.py` (no digest, decisions, choice; the wake-up's `notify` and `ensure_agents` and the skill service injected into the type), `owner_inbox_types.py` (`InboxTypeDeps` gains them) | — | `voice_notes_setup.py` |

## 15. Data stored and retention

| Where | What | Until |
|---|---|---|
| Phone `queue/`, `quarantine/` | ciphertext `.vnote` | the server's ack; never auto-deleted otherwise |
| Phone Secure Enclave / Keychain | capture key (non-extractable); server public key (not secret) | revocation or reinstall |
| Phone event log | ids, sizes, statuses | ring buffer of 500 events |
| GCS private bucket | ciphertext `.vnote` | the item is final (handed, discarded, expired) |
| Firestore owner inbox | items: ids, times, state, payload (header fields, transcript, file path), effect ref | `purge_after` 30 days after final; a 90-day id tombstone (§7.3) |
| Firestore schedule state | per user and type: `due_at`, last run, lock, failed-run count, `skill_seeded_at` | while the type is registered |
| Firestore delivery ledger | `$inbox` picker showings | their `purge_after` |
| Workspace (GCS, versioned) | one verbatim file per note under `references/voice-notes/` | the workspace's own rules (the owner's data; no expiry) |
| Firestore skills | the user's `voice-notes` skill and its versions | until the owner deletes it |
| Cloud Run `/tmp` | WAV during one `prepare` | the step's `finally` |
| KMS | X-Wing key versions | rotation + 90 days, then destroyed |
| Sessions | the wake-up's frame (count only) and the bot's reply; the owner's answers | the session's own rules |

## 16. Phases

1. **Capture to transcript, on the inbox — built** (`main` 86ebddf16). App: capture, sealer, queue, sender, status
   line, capture key (§5–§8). Server: the owner inbox core, the tick, quiet hours, the inbox settings and the Cabinet
   Settings row, the voice source adapter, the voice type's `prepare` (KMS, transcription), a code-only `keep`
   proposal, the digest with Accept / To Cabinet, `$inbox` with its picker and `status`, the Cabinet Inbox tab.
2. **The bot handles the notes** (owner, 2026-12-14; §2 last block). In build order, each a PR:
   1. **Verbatim file and code-owned folder:** `prepare` writes the per-note file by `write_background`; the
      workspace's model-command gate refuses changes under `references/voice-notes/`.
   2. **Skill seed:** the default text (authored and reviewed as model-facing text), `SkillService.seed`, the once-per-user
      marker.
   3. **Wake-up:** `hand` replaces `process`; `VoiceNoteWake` over `notify` with the frame, the keyed header (two
      variants) and the paths; `done` on a started turn; the failed-run retry.
   4. **Removal and the Cabinet:** the digest, decisions, executors, click handler and execute task are deleted with
      their tests; `$inbox` queues runs; the Cabinet tab becomes the note list with Retry; the two settings removed.
   5. **Cut-over** (one script, `scripts/voice_notes/`): open phase-1 items (`proposed`, `deferred`) become `pending`
      with their files written by the same function `prepare` uses; `accepted` items are executed by the phase-1 code
      before the deploy of part 4 or moved to `pending`; the two removed settings are dropped from the SYSTEM document
      and every user's level map; each user with a voice item is seeded. Then the first scheduled run hands them.
   6. **Live check** (the owner's own notes, no paid probe): a note recorded, the file, the morning wake-up, a yes that
      creates a reminder, a "next time do it like this" that drafts a skill revision the owner saves.
3. **Push and the in-app list** (§12).
4. **Later:** a server-side voiceprint (at `prepare`, segments by speaker; its own RFC: enrolment, a biometric template,
   consent of others); further types (§9.9); a propose-only wake-up turn, if the bot is ever seen acting in it (§17).

## 17. Risks

- **Cloud KMS KEMs are Preview:** no SLA; a change could block decryption of queued notes. Mitigated by the header's
  algorithm id and the RSA-OAEP fallback built into the opener (§6.2), and by `prepare` running within minutes.
- **iOS background time is not guaranteed:** the in-process send may not finish; the background session then sends at
  the system's discretion, possibly hours later. The owner sees it on the badge.
- **The level-based speech detector** may cut a quiet speaker or keep recording in noise; the 5-minute cap bounds it.
- **F1 (security review 2026-12, "one Accept gives the transcript the owner's authority"), answered by the redesign:**
  there is no Accept and no executor; the wake-up's text is code-built and keyed, and the transcripts reach the bot only
  as `workspace` tool results, never as the owner's message or the wake-up's text (§10.4, §10.6); the default skill asks
  the bot to propose first and act once the owner agrees (§10.5); memory
  is reached only through the owner-confirmed proposal, which code allows in owner-present turns only
  (`smart_response_agent.py:862`); no transcript is ever stored as the owner's message (§10.6). **Residual:** the
  wake-up turn is a background turn with Smart's write tools (as a fired reminder is); that it proposes and does not
  act is the skill's ask, not a code gate. Accepted by the owner's simplicity rule; the named
  technical means, if a wake-up is ever seen acting, is a propose-only run (the wake-up's context refusing mutating
  delegations and workspace commands outside `scratch/`).
- **F6 (no invariant on whose words an item holds), answered:** `provenance` is a code invariant of every type (§9.2);
  only an `owner_device` type is handed to the bot as the owner's notes; an `outside` type's text is read wrapped as
  outside content (§9.9).
- **A wake-up that started and failed** leaves its notes handed without a proposal. Visible in the logs (`origin_detail
  = voice_notes_wake`) and Logfire; the files remain and the owner can ask the bot for them. Accepted rather than
  re-running a turn that may already have spoken.
- **The bot may judge poorly** (miss a note, propose the wrong project). The owner reads every proposal and corrects it
  in words; a recurring miss is fixed by revising his skill, and only a miss the skill cannot fix earns code.
- **The skill's catalog line is in every Smart request** (one line; the catalog is read uncached on every request,
  `src/services/CLAUDE.md`). Accepted.
- **Once a day is slow for "today" notes:** a note about later today, recorded after the morning run, waits until the
  next morning. `$inbox` and "Right after I record" are the way out (§10.3).
- **Settings edited by hand in the database** can be mistyped: an invalid value is skipped with a log line and the next
  level applies (§9.10).
- **The default skill drifts per user:** an improvement to the default reaches only owners seeded after it. Accepted:
  the protocol is the owner's (§2).

## 18. Open questions for the owner

None open: the phase-2 design is the owner's (§2). Build-time checks, each marked where it is stated: the iOS 26
locked-device intent property (§5), raw X-Wing encapsulation in CryptoKit (§6.2), a non-biometric Secure Enclave key
signing while locked (§8.1), badge permission (§7.8), the background-time figure (§7.2).

Phase 2's two checks, answered in the build:
- **The wake-up runs inside the run.** The `owner_inbox_process` task's dispatch deadline (`TASK_DEADLINE_S`, 1800 s, the
  Cloud Tasks maximum) and the main service's Cloud Run request timeout (`--timeout=1800`) hold the `DAILY_DIGEST`
  budget (1500 s) with its 120 s dispatch overhead (`dispatch_deadline_s`), and the run lock (30 minutes) outlives the
  task, so no second run can hand the same notes meanwhile. No separate wake-up task is built; a test pins both
  inequalities (`tests/unit/services/test_voice_note_wake.py`).
- **`copy` reads a code-owned source:** the source path is parsed as not writable, so the code-owned refusal (which
  applies to a writable path a model names) never touches it; tested in `tests/unit/services/test_workspace_owner_only.py`.
