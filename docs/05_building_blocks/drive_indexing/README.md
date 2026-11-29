<!-- human-doc
about:
  indexer_main.py
  src/web/indexer_worker_app.py
  src/services/drive_indexing_service.py
  src/services/drive_sync_scheduler_service.py
  src/services/drive_transcript_stage.py
  src/services/drive_transcript_mirror.py
  src/adapters/drive_parser/
  src/adapters/subprocess_content_extractor.py
  src/adapters/gemini_batch_adapter.py
  src/adapters/geo_place_table.py
  src/adapters/firestore_drive_index_repo.py
  src/adapters/firestore_drive_mirror_repo.py
  src/adapters/in_memory_drive_index_repo.py
  src/adapters/in_memory_drive_mirror_repo.py
  src/agents/drive_document_reader_agent.py
  src/agents/drive_image_triage_agent.py
  src/agents/drive_profiler_agent.py
  src/agents/drive_passage_agent.py
  src/agents/drive_transcriber_agent.py
  src/ports/drive_index_repository.py
  src/ports/drive_mirror_repository.py
  src/ports/content_extractor_port.py
  src/ports/image_triage_port.py
  src/ports/document_profiler_port.py
  src/ports/passage_hint_port.py
  src/ports/media_audio_port.py
  src/ports/batch_transcription_port.py
  src/domain/drive_index*.py
  src/domain/drive_card.py
  src/domain/drive_chunker.py
  src/domain/drive_text_gate.py
  src/domain/drive_keys.py
  src/domain/drive_key_forms.py
  src/domain/drive_name_keys.py
  src/domain/drive_content_terms.py
  src/domain/drive_enrich*.py
  src/domain/drive_profile.py
  src/domain/drive_grade.py
  src/domain/drive_hints.py
  src/domain/drive_capture.py
  src/domain/drive_accuracy.py
  src/domain/drive_labels.py
  src/domain/drive_extraction.py
  src/domain/drive_usage.py
  src/domain/drive_reread.py
  src/domain/drive_upgrade_read.py
  src/domain/drive_scope_diff.py
  src/domain/drive_transcript*.py
  src/domain/drive_mirror*.py
  src/domain/batch_transcription.py
  src/domain/document_extraction.py
  src/domain/document_kind.py
  src/domain/place_lookup.py
  src/domain/text_data_uris.py
  src/composition/drive_indexing_setup.py
  src/composition/drive_model_setup.py
  src/composition/drive_reader_runner.py
  src/composition/drive_triage_runner.py
  src/composition/drive_profiler_runner.py
  src/composition/drive_passage_runner.py
  src/composition/drive_transcript_runner.py
  src/assets/geo/
-->
# Drive Indexing

This page tells how files on a drive become searchable. The idea of the drive is on the
[user drive](../user_drive/README.md) page; how the drives are attached is [connections](../drive_connections/README.md);
how the result is used is [search](../drive_search/README.md). The technical map is in the
[engineering reference](../user_drive/ENGINEERING.md).

## What it is for

Search over a drive must be fast, cheap and honest, and it must work for scans, photos, spreadsheets and recordings,
not only for text files. That is only possible if the hard work is done earlier, once per file. Indexing is that
work. For each file it records what the file is, reads what it says, writes a short description, cuts the text into
passages and prepares the keys that search will match on.

All the intelligence is spent here. A model reads a scan, describes a photo, profiles a document. After that,
searching needs no model.

## How it fits

- **A separate service.** Indexing runs in its own service, the indexer, never in the main service. It is slow,
  bursty and holds the credentials of every drive, so it is kept away from the chat path, can be paused alone, and
  scales on its own. Only internal calls from the scheduler and the queue can reach it.
- **The scheduler.** A periodic fan-out in the main service finds the drives with indexing on and queues one task per
  drive. The bot's own saves queue a task at once, so a file the bot just wrote is searchable almost immediately.
- **The sandbox.** Parsing and media decoding happen in the [sandbox](../untrusted_content_sandbox/README.md). The
  indexer never opens a foreign file in its own process.
- **File conversion** shares the same reading road, with stricter rules about when the paid reader model may help.
- **Model providers.** Reading, photo triage, profiling and passage hints are small model agents with no tools. They
  run on an OpenAI or Anthropic model (OpenAI unless configured otherwise), fail over automatically to Google's
  model, and are billed to the user.
- **Search** reads only what indexing wrote. The two sides agree on one set of key rules, so a word is spelled the same
  way when written and when searched.

Why a periodic tick and not provider push notifications: a notification says only that something changed, and the tick
would still have to read the change feed. Push would add a public webhook, subscription renewals and an unverified
scope question, and a periodic sync would stay anyway for missed notices. For content it gains almost nothing, because
an edit waits out a quiet period anyway.

## How it works

**One drive at a time, under a lease.** Each tick works on one connection. A lease stops two ticks from working on
the same drive. A tick begins with a gate that reads the connection fresh: a disconnected drive or a drive that lost access waits out its 24-hour deletion window and is then purged
(the index and the transcripts of its recordings), a drive whose indexing was turned off is purged, and a different drive behind the
same connection starts over. Then the tick observes changes, works off due files in order of importance, and queues a
continuation if time ran out.

**Observe and decide.** For each changed item, code decides what it is and whether it may be read at all. Some things
get only a name card and are never read: kinds the policy does not admit, things named like secrets, remote or
malware-flagged items, machine-generated logs, code repositories and similar dense folders. Folders that look like a
repository or package collapse into one card. A file that is too large is never downloaded. An outcome that still holds
is kept, so a rename or a move never causes a re-read.

**When a file is read.** A new file is read at once. An edit waits until the file has been quiet for a while, so a
document someone is typing is not read every minute. A file that a paid model read waits longer before it is read
again. Work comes in classes: edits first, then structure, then new files, then maintenance, then retries.

**Extract: parser first, model second.** The bytes' own header decides the kind, not the name. The sandbox parser reads
the file. If a PDF yields no text, thin text or garbled text, it goes on to a reader model that looks at the pages in
windows. A parser that was killed for time or memory is treated as a bomb and not sent on. An image goes to triage
first: a model looks at a batch of thumbnails and says whether each is a photograph or a picture of text. A photograph
gets a description, objects, a scene and visible text. Its place comes from its GPS data and an offline place table,
never from the model. A picture of text goes to the reader.

**Brief, text and keys.** The reader also writes a short brief, whose document date makes date filters work on scans.
Text passes a gate that rejects machine output but lets bank statements and invoices through. It is cut into
passages with some overlap, each passage gets a vector, and every passage and name gets exact keys: word forms in
several languages, transliteration, numbers and dates. There is no query-time synonym list. Every translation or
synonym that search can use was written per file at this moment.

**Commit under a fence.** Passages are written under a new generation number, and the file's record is read again. The
result is committed only if the file is still the version the run began with, otherwise the passages are collected.
A crash or an overlapping edit is therefore invisible to search.

**Card and enrichment.** Each file gets a card: its name, kind, description, facets. Then two small jobs enrich a text
file. The profiler writes a title, what the file is, its document type, dates, entities, key values and topics. The
passage job writes keywords and questions for each passage, each with a quote copied from the passage. Everything a
model says is graded against the file's own text. Verified values can make a match exact. Values the text does not
hold stay searchable only as automatic labels and never set a date or an expiry.

**Money and limits.** Every class of model work has a monthly budget in dollars, priced at the model that actually ran.
A file starts only if it can be paid for in full, and the first build of a drive has a one-time allowance so a
reconnect does not buy a second one. Counts of cards and passages per person bound the cost of search.

**Outages are not the file's fault.** A provider that is down, rate limited or out of credit defers the model work and
nothing else: parsing, cards, renames and deletions continue, and search says how many documents are not read yet. A
file is charged only for failures that look like its own. After enough charged failures it stays failed until it
changes.

**Upgrades.** Every rule that shapes the index has a version. When one changes, the indexer redoes exactly what depends
on it, within a maintenance share of its time. A new parser version re-reads files but compares the new text with the
stored one, so an unchanged result costs nothing, and an upgrade never calls the paid reader. A change that cannot be
done in place gates the old index until the owner rebuilds it, and search then says it is being rebuilt.

**Files the bot cannot see.** Some items are listed by the provider but refuse every direct read, because the app was
never granted access to them. The index marks them, keeps their card, and later tells the person once which files
need to be copied into the bot's folder.

**Recordings** are handled by the transcript stage described on the user drive page. It runs inside the same tick, with
its own money and its own share of time.

## Principles and what must never break

- **The drive is the truth, and the index can always be rebuilt.**
- **Indexing never blocks search and never waits on a model.** A file with no description is still found by name,
  text and meaning, and the coverage line says it is not described yet.
- **The foreign bytes are handled only in the sandbox.** A parser failure is logged as a type, a position and a hash,
  never its message, because the message can quote the document.
- **A model's output is a claim until checked against the text.**
- **Document text is data.** Descriptions and profiles of a file reach Smart only inside the untrusted wrapper, and the
  reading agents have no tools.
- **A run is persisted before it starts and committed under a fence.** A retry never reuses a crashed run's generation.
- **Costs are bounded before they are incurred**, in dollars, per class, per month, with one budget per provider
  account for the first build.
- **A systemic error ends the tick, a per-file error ends the file's run.** The two must never be mixed, or a store
  outage would look like a crowd of bad files.
- **A missing store index is an outage, not an empty page.** The tick stops and says so.
- **Turning indexing off and on is not a rebuild.** Only a tick that sees it off purges.
- **Prompt changes do not re-read anything.** To re-read, bump the version of the agent.
- **A fallback model must keep its own tier**, or failover silently resolves to the cheapest one.

## Decisions behind it

- [The drive indexing design](../../10_rfcs/USER_DRIVE_INDEXING_RFC.md) and [the scope walk](../../10_rfcs/DRIVE_SCOPE_WALK_RFC.md).
- [A lease and queue service for the indexer](../../04_solution_strategy/decisions/drive_indexer_lease_queue_service.md).
- [Model extractors as agents](../../04_solution_strategy/decisions/drive_model_extractor_agents.md) and
  [model outages defer model work](../../04_solution_strategy/decisions/drive_model_outage_defers_model_work.md).
- [The parser's resource isolation](../../04_solution_strategy/decisions/drive_parser_sandbox_resource_isolation.md).
- [Problem content classes](../../04_solution_strategy/decisions/drive_problem_content_classes.md) and
  [repositories uploaded across rounds](../../04_solution_strategy/decisions/drive_repo_uploaded_across_rounds.md).
- [The document date](../../04_solution_strategy/decisions/drive_document_date_effective_date.md),
  [the text gate](../../04_solution_strategy/decisions/drive_text_gate_financial_documents.md) and
  [re-reading by text change](../../04_solution_strategy/decisions/drive_reread_by_text_change.md).
- [The grace period after access is lost](../../04_solution_strategy/decisions/drive_index_opt_in_access_loss_grace.md),
  replaced by [the 24-hour deletion window](../../04_solution_strategy/decisions/disconnect_purge_24h.md).
- [Unreadable files are shown only in the Cabinet](../../04_solution_strategy/decisions/drive_unreadable_files_cabinet_only.md).

## Where to start reading

- `src/services/drive_indexing_service.py` (the tick, from gate to continuation)
- `src/domain/drive_index_planner.py` (what each observation means for a record)
- `src/domain/drive_index_params.py` and `src/domain/drive_index.py` (budgets, bounds and versions)
- `src/composition/drive_reader_runner.py` and `src/domain/drive_enrich_plan.py` (the model agents and the enrichment jobs)
- `src/services/drive_sync_scheduler_service.py` (the fan-out and its alerts)
- `indexer_main.py` and `src/web/indexer_worker_app.py` (the service itself)
