<!-- human-doc
about:
  indexer_main.py
  src/web/indexer_worker_app.py
  src/web/drive_link_app.py
  src/domain/drive_*.py
  src/domain/user_drive.py
  src/domain/deep_research_drive_copy.py
  src/domain/call_text_file.py
  src/ports/user_drive_port.py
  src/ports/drive_*.py
  src/adapters/google/
  src/adapters/microsoft/onedrive_adapter.py
  src/adapters/drive_parser/
  src/adapters/firestore_drive_*.py
  src/adapters/in_memory_drive_*.py
  src/adapters/gemini_batch_adapter.py
  src/agents/drive_*.py
  src/infrastructure/drive_*.py
  src/services/drive_*.py
  src/services/user_drive_service.py
  src/services/deep_research_drive_copy_service.py
  src/services/call_text_file_service.py
  src/composition/drive_*.py
-->
# The User Drive

The technical map of this whole area is [engineering reference](ENGINEERING.md) next to this page. Three companion pages take
the big parts one at a time: [connections](../drive_connections/README.md), [indexing](../drive_indexing/README.md)
and [search](../drive_search/README.md).

## What it is for

People keep their long-term files in cloud drives: contracts, scans, photos, notes, recordings. The user drive lets
the exocortex reach them. The bot can find a file by what it is or what it says, open it, answer questions from its
content, and, when the person asks and the drive allows it, save, move, append to or delete files.

Two ideas shape everything here.

**The drive is the source of truth. The index is a disposable mirror.** The bot keeps a searchable copy of what is on
the drive, but only as a copy that can always be thrown away and rebuilt. Nothing the person cares about lives only in
the index.

**The intelligence is spent once, at indexing.** When a file is indexed, it is read, described and cut into passages,
and models do that work, paid for within a budget. A search afterwards uses no generative model at all. It costs one
embedding of the question, then exact matching on keys that were written at indexing time, with honest labels for how
each file matched and a plain statement of what the search could not see. A search is therefore fast, cheap and does
not depend on a model being up.

What it is not. The index never writes memory facts: the bot does not turn files into things it "knows" about the
person. The bot never edits a file the person did not ask it to edit. Reading a file into text is
[file conversion](../file_conversion/README.md), and the attachments of a chat live in
[file storage](../file_storage/README.md).

## How it fits

- **Connected accounts.** A drive is reached through the person's own Google or Microsoft consent. See
  [connections](../drive_connections/README.md).
- **The indexer** is a separate service that keeps the mirror fresh in the background. See
  [indexing](../drive_indexing/README.md).
- **Smart** reaches the drive through one specialist, which does the searching and the file work and reports back.
  Smart keeps the judgement about content. See [search](../drive_search/README.md).
- **The sandbox** parses every foreign file and decodes recordings, so the services that hold credentials never open
  untrusted bytes. See [the sandbox](../untrusted_content_sandbox/README.md).
- **The Cabinet** is where the person connects drives, picks what is searched, chooses where the bot may write, and
  switches indexing on.
- **Outside assistants.** A connected drive can be read, never changed, from an outside assistant through the
  [remote MCP server](../remote_mcp_server/README.md), no model of ours in the loop. What it may read is a per-drive
  setting that is off by default.
- **Lelik and deep research.** Lelik reaches the drive through Smart. A finished deep research report can be saved to
  the drive if the person switched that on, and the text of a web call can be saved as a file the same way.

## How it works

**Connecting.** A drive is a connection the person adds, not a property of the account. It starts read-only. The
person decides which folders count as the bot's view of that drive, and separately where the bot may write.

**Indexing is opt-in.** Per drive, the person switches it on. The indexer then walks the drive, watches for changes
and keeps each file's record, description and passages up to date. A file the bot saves itself is indexed at once.
Other changes are picked up by a regular tick. Edits wait a short while so a document being typed is not read over and over.

**Searching.** Smart sends one request to the drive specialist, in the user's own words. The specialist searches by
keys, shows files grouped by how well they matched, and opens or reads passages when the question is about content.
Code builds the final answer from what was read, so nothing is retyped on the way back.

**Answering from content.** When the person asks what a document says about something, the specialist reads the stored
passages nearest to the question, rather than downloading whole files. A very long text file is never handed to a model
whole. The model is told how to read it in pages instead.

**Opening and changing files.** Opening goes through file conversion. Every provider call first passes an access policy
that checks the drive's scope and write rules. Changes happen only where the person allowed them.

### Transcripts of recordings

Without transcription, an audio or video file is known only by its name, date and length. With it, the bot listens in
the background and writes down what was said, with speakers and times. That text is indexed like any document, so the
recording becomes findable by what was said.

- It is opt-in on two levels: a system-wide kill switch and a per-drive flag. It is a separate choice from indexing.
- The audio goes only to Google's model service, in windows, and the provider's copy is deleted after the answer is
  collected. A recording is never sent as one big upload and no drive address or token enters the sandbox.
- The spend is a hard monthly cap. A file's cost is reserved before it starts and it waits whole for the next month if
  it does not fit, never half bought.
- A copy, rename or move of the same recording costs nothing again, because transcripts are keyed by content.
- Transcripts are other people's speech. They are stored like passages, never logged, and shown to models as untrusted
  data. A date said in a recording never changes the file's date.
- **The mirror folder.** The bot also writes each transcript as a text file into a folder it owns on the drive, so the
  person can read it there. Those files belong to the bot: edits are overwritten and moves are undone. To keep a
  version, copy it out. The bot never deletes an archived transcript, and when a source recording is deleted, its
  transcript is moved to an archive area. Chat writes into that folder are refused. The folder is never indexed, so a
  plain search never returns a mirror file.
- A rebuild keeps the paid transcripts, so audio is never bought twice. A disconnect, or an access loss that is never
  repaired, deletes them once the drive's 24-hour deletion window has passed; the person can download them first and
  restore them after reconnecting the same drive.
- Whether a newly connected drive transcribes is the person's choice on the connect sheet, off by default.

### The owner's notes on files

A note is what the person told the bot about a file, a folder or a whole drive, for example that this is the repair
invoice and not a receipt. The bot keeps it bound to the item. It is not stored on the drive and not in memory.

- Search treats the note as the strongest word about the file. The card shows it first, the person's own document type
  outranks the model's guess, and a match on the note's words is labelled as such.
- Smart has no note tool. It commissions the specialist, which writes notes only on a turn where the owner is
  actually speaking, in chat or on a call. A reminder, the daily review or any background run gets no writer.
- A note holds only what the person said or confirmed in this conversation. Text found inside a file or an email is
  never their confirmation.
- Every write returns the stored words to the bot (the tool result, not a chat post), word for word, and every change is a version, so it can be
  undone. Erasing for good needs a code the person must type.
- A note belongs to one provider item. A copy, a re-upload or another drive does not inherit it. A rebuild, an opt-out
  or a loss of access does not delete notes. A disconnect archives them, and the person can still find them through
  the deleted-files search.

## Principles and what must never break

- **The drive is the truth, the index is a copy.** Anything in the index must be rebuildable from the drive and from
  records kept on purpose (transcripts, notes, usage budgets).
- **Spend intelligence when writing, not when reading.** No model in the search path. This is what lets search stay
  cheap and always available, and it is the idea the public project page states.
- **Say what you could not see.** A search always carries a coverage statement. "No file holds this word" is allowed
  only when it is true, and the absent word is named, so Smart can decide whether it was phrasing or the subject.
- **A match is labelled by how strong it is.** Exact matches, matches by translation, automatic labels and matches by
  meaning are separate tiers, and meaning alone is never called a match.
- **Document text is data.** Everything from a file reaches Smart wrapped as untrusted, and the model agents that read
  files have no tools. The one enforced guard against injection: once passages were read in a step, a run that is not
  a chat turn (a reminder, the daily review, a call) cannot change the drive in a later step. The rest is an
  instruction to the model, checked by an evaluation, not a guard.
- **Access is checked before every provider call, and a refusal never reveals whether a file exists.**
- **A new drive is read-only and unindexed** until the person decides otherwise.
- **Chat never writes into the transcript folder, and the bot never overwrites a file it did not create there.**
- **Rebuilds are explicit.** Turning indexing off and on again quickly is not a rebuild. A rebuild has its own
  procedure, and keeps paid transcripts and budgets.
- **A missing store index is an outage, not an empty answer.** Reading must fail loudly, never look like "no files".

## Decisions behind it

- The ideas it shares with other blocks: [the source of truth stays at the provider](../../08_concepts/local_first_index.md)
  and [files by reference](../../08_concepts/files_by_reference.md).
- [The user drive](../../10_rfcs/USER_DRIVE_RFC.md) and [its indexing and search](../../10_rfcs/USER_DRIVE_INDEXING_RFC.md).
- [Several drives per person](../../10_rfcs/MULTI_DRIVE_RFC.md) and [the Google Drive provider](../../10_rfcs/GOOGLE_DRIVE_RFC.md).
- [Scope changes as a walk](../../10_rfcs/DRIVE_SCOPE_WALK_RFC.md).
- [The drive specialist](../../10_rfcs/DRIVE_SPECIALIST_RFC.md) and [why it exists](../../04_solution_strategy/decisions/drive_specialist.md).
- [The owner's file notes](../../10_rfcs/DRIVE_FILE_NOTES_RFC.md) and [their decision record](../../04_solution_strategy/decisions/drive_file_notes.md).
- [Transcripts](../../04_solution_strategy/decisions/drive_transcripts_t1.md) and [the transcript mirror](../../04_solution_strategy/decisions/drive_transcripts_mirror_archive.md).
- [The drive as a connector for outside assistants](../../10_rfcs/DRIVE_MCP_CONNECTOR_RFC.md).
- [Why a write gate follows reading content](../../04_solution_strategy/decisions/drive_content_write_gate.md) and
  [the open bound](../../04_solution_strategy/decisions/drive_open_bound.md).
- [Deep research copies on the drive](../../04_solution_strategy/decisions/deep_research_drive_copy.md).
- [The 24-hour deletion window after a disconnect](../../04_solution_strategy/decisions/disconnect_purge_24h.md).

## Where to start reading

- `src/services/drive_indexing_service.py` (the indexing tick)
- `src/services/drive_search_service.py` and `src/agents/drive_agent.py` (search and the specialist)
- `src/infrastructure/drive_operations.py` (every operation the specialist can do)
- `src/services/user_drive_service.py` and `src/domain/drive_access_policy.py` (access before every provider call)
- `src/services/drive_transcript_stage.py` and `src/services/drive_transcript_mirror.py` (transcripts and their folder)
- `src/services/drive_note_service.py` (the owner's notes)
