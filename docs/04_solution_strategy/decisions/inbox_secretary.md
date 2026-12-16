# The inbox secretary: a tool-less reader writes an envelope box's letters down for the bot

Human docs: docs/05_building_blocks/owner_inbox/README.md
User guide: none — the secretary runs in the background on the box's schedule; the owner meets it through the bot's own reminder and the Cabinet's inbox list

**Date:** 2026-12-16. **Status:** Built (`feat/inbox-secretary`). Map: `docs/05_building_blocks/owner_inbox/README.md`
§ The inbox secretary. Builds on `decisions/owner_inbox_single_intake.md` (the door, the mailbox model, inbox keys) and
`docs/10_rfcs/VOICE_NOTES_RFC.md` §9 (the inbox core); uses the workspace read-only attribute
(`AGENT_WORKSPACE_RFC.md` D19). The money transaction box is its first user.

## Problem

The money box stored envelopes and did nothing else: no run, not offered in `$inbox`, items listed in the Cabinet. The
owner wants the bot to keep his money records from what his sources send. Three things stood in the way:

- **The letters are raw.** A forwarded notice, a scanned statement, a photo of a receipt, the same PDF twice. Reading
  them inside a chat turn spends the bot's context on post and mixes outside text into its working conversation.
- **The owner's rule on key-fed boxes:** whatever sorts what a program sent with an inbox key must run without outward
  tools (`owner_inbox_single_intake.md`, "Which boxes admit keys"). The bot has tools.
- **Repeats are not junk.** The same statement sent again "for the tax return" carries new context, so dropping a
  duplicate at the door loses information, and recording it twice corrupts the ledger.

## Decision

- **A secretary session is the `hand` of every envelope box.** At the box's time (money: daily 07:00, owner-local,
  changeable per user in Admin -> Inbox) or on the Cabinet's Process now, the run hands the box's oldest pending letters
  (at most `run_max_items`, money 20) to `InboxSecretaryService.session`. Every envelope box shares one type,
  `EnvelopeBoxItemType`; a box is a registration naming its policy, intake spec and `SecretaryBox` (prompt profile and
  default skill). The bot is not woken: `wakes_bot=False`, a declared invariant with no default that replaces
  `store_only`; the `$inbox` picker offers only types that wake the bot.
- **One model reading per letter, no tools.** Each attachment is opened by the standard open path
  (`FileConversionService.open` with the model's native formats) and given after a text part `Attachment <n>: <name>`
  (a provider may drop a file's name, and a file not read leaves a gap in the order); a text body and the letter's own
  text are presented as outside content (`present_text`). A text body over 60,000 characters (`ATTACHMENT_TEXT_MAX`, the
  delivered store's presentation cap) is cut by the secretary itself, so the chat's cut note never reaches the model and
  the header says "Text cut at 60,000 characters; the rest is not in this record — open the original." The letter's text, every file and the code's notes go to the `inbox_secretary` agent
  in one call; it answers free Markdown (Gemini Flash primary, OpenAI Luna fallback, thinking low, `max_tokens` 64k, 600 s). The prompt
  is the box's profile: the shared `INBOX_SECRETARY` token (what the record is for) and the box's own token (money: every
  operation and statement row exactly as printed, nothing computed). The prompt is loaded as the drive's extractor
  prompts are, with the owner's language as a block and no biography, directives or user overrides.
- **The model: Gemini Flash, Luna as the fallback (owner decision 2026-12-16).** The strategy's primary is Gemini
  (`gemini-3.8-flash`, the BALANCED tier, which is the secretary's default tier), the fallback is OpenAI `gpt-6-luna` at
  ECO, thinking is low on both, and Claude stays allowed as a switch. The owner preferred Flash for the reading; it costs
  about 15 times Luna per token (`src/domain/billing.py`), which is cents a month at inbox volume. Nothing is added for
  caching: both providers cache the shared prompt prefix implicitly and their adapters report it. A Cabinet switch of
  the provider to OpenAI leaves no fallback (it would equal the primary).
- **Code writes the facts.** Per letter, code writes the header: label, received time, sender (masked), each
  attachment with its number, masked name, kind, ref and "opens until" (received + 30 days, the media bucket's rule),
  identity notes, and why a file was not read in the secretary's own short words (`unread_reason`, by the read's status:
  the open path's chat notes, written to make a chat model ask the user, never reach a batch). An identity note says an attachment (by SHA-256) or the letter's text is identical to one in a
  handed letter of the box or an earlier letter of the session, naming its label, time and batch. Notes only: nothing
  is withheld, the model still transcribes the file and says it came before. Full numbers are masked in the model's text
  and in sender-chosen names (`mask_full_numbers`).
- **One read-only batch per session.** The records are written once, at the end, with `write_background(...,
  read_only=True)`, origin `background:inbox_secretary`, to `references/inbox/<type_id>/YYYY-MM-DD-HHMM.md` (the
  session's owner-local start). The name is chosen before any letter is read, so a note naming the batch being written
  is never stale: a name a live file already holds (a file the bot made, another session in that minute) moves it one
  minute on, up to 5 tries, else the session raises before reading; a file that takes the chosen name during the
  session makes the write raise (the run's retry). The bot never sees a half-written
  batch, so "the batches after my cursor, in order" is exact. The letters written become `done` with `effect_ref` = the
  batch name.
- **Retention is one number.** A box's handed items are kept `purge_after_final` (money 60 days): each keeps its text
  and its attachments' hashes, so the identity window does not depend on the files. Each session first prunes the
  secretary's own batches older than that (`WorkspaceService.prune_background`, only its origin, each delete
  conditional on the generation listed), so every identity note names a batch that still exists. `on_final` deletes
  nothing: originals stay until the media bucket's 30-day rule, which the batch's "opens until" states.
- **Outcomes.** `LetterReading` is OK (Markdown, cut at the output limit), REFUSED (a 400/413/422, a safety stop, an
  empty answer asked once more; or a letter with nothing readable, without a call) or UNAVAILABLE (429, 5xx, timeout,
  account errors, a missing prompt, an open-path outage, anything unexpected), sorted by the drive's error split, moved
  unchanged to `src/infrastructure/model_call_errors.py`. REFUSED is written "Letter not read: <reason>." and closed.
  UNAVAILABLE keeps the letter pending, logs `ERROR [InboxSecretary] type=<t> letter=<label> received=<date> unread:
  <reason>` (the ERROR alert), and the session goes on; two in a row end it. A letter starts only while
  `elapsed + call_timeout + 60 s < RUN_LOCK_FOR`, so a session is never killed mid-way and finished letters are always
  written.
- **The bot reads on its own reminder.** At the box's first letter its default skill (`money-inbox`) is seeded once
  (`OwnerInboxSkillSeed`, shared with voice notes). The skill describes the batches (the read-only files in the box's
  folder), the identity notes, a cursor the bot keeps, the records it keeps, and a reminder that ends silently when
  nothing needs the owner. The bot opens an original by the ref in the batch: an envelope's attachment key is a
  delivered ref (`is_envelope_attachment_key`), opened under the existing ownership check.

## Key-fed text reaches the bot, and why that meets the owner's rule

Text a program sent with an inbox key does reach the bot: through the bot's own reminder turn, when it views a batch or
opens an original. The owner's rule is that whatever sorts a key-fed box runs without outward tools. It holds:

- **The sorter has no tools.** The secretary's call carries no tool declarations; its only output is a Markdown record
  that code writes into a file. Nothing in a letter can make it fetch, send or change anything.
- **The bot reads a transcription, marked as outside.** What the bot sees is the secretary's record with full numbers
  masked, in a folder whose reads are wrapped as outside content (`is_outside_content` covers
  `references/inbox/`), under a code-written header. The file is read-only to every model command.
- **Originals open marked as delivered.** An attachment key classifies as `delivered`, whose reads are wrapped as
  external content (`src/domain/untrusted_text.py`, `_TAGS`).
- **The same exposure as an email attachment.** The bot already opens outside files the owner received (email
  attachments, delivered files) under the same marking. A key-fed letter adds no new path into the bot, only a new
  sender of such files, filtered first by a tool-less reader.

So the box admits keys exactly while it does not wake the bot (`check_policy`: `bearer_keys` requires
`wakes_bot=False`).

## Alternatives considered

- **Wake the bot with the raw letters, as voice notes do.** Rejected: a key-fed box would put a tool-holding model
  straight on outside text, against the owner's rule, and the bot would spend its turn on raw post.
- **Deduplicate at the door.** Rejected by the mailbox model (`owner_inbox_single_intake.md`): a repeat may carry new
  context. Identity notes keep the information and stop double recording.
- **A structured record schema from the model (JSON).** Rejected: every source describes money differently; a schema
  forces translation and drops what does not fit. Free Markdown, with the facts code knows in a code-written header.
- **One file per letter, or a file appended per letter.** Rejected: one batch written once per session gives the bot an
  exact "after my cursor" order and never a half-written file; a crash loses only that session's calls.
- **Records under `scratch/inbox/`** (`VOICE_NOTES_RFC.md` §9.9). Rejected: `scratch/` is deleted 7 days after the
  last write, and `scratch/inbox/` is where outside jobs write raw files, not where code keeps its records.
- **Deleting a letter's files when it is handed** (the former money type's `on_final`). Rejected: the batch names the
  originals, which the bot may still need to open.

## Consequences

- A box that receives nothing keeps its old batches until its next session.
- A crash between the batch write and the marking refiles those letters under the same labels in a later batch; the
  skill's rule "a letter label you already recorded is a repeat" covers it.
- A fault that outlasts 30 days ends with the files gone; the letter is then recorded as not read.
- The secretary's reading is recorded in `prompt_content` and billed to the account; the row is flushed before the
  read answers (Cloud Run throttles the CPU after the response).

## Revise when

- A box needs the secretary to act (call a tool, reach outside): the owner's rule must be revisited first.
- A cheap-tier model's output limit falls below the configured `max_tokens`, or letters are routinely cut.
- A second envelope box needs a different session shape (another cap, another retention): the box's policy carries
  both today.
