<!-- human-doc
about:
  src/services/email_indexing_service.py
  src/services/email_search_service.py
  src/services/email_card_indexer.py
  src/services/email_card_service.py
  src/services/email_card_search_service.py
  src/services/email_attachment_text_service.py
  src/services/gmail_reconnect_flag.py
  src/agents/email_classification_agent.py
  src/agents/email_card_agent.py
  src/agents/email_search_agent.py
  src/adapters/gmail_provider_adapter.py
  src/adapters/firestore_indexed_email_repo.py
  src/adapters/firestore_email_job_repo.py
  src/adapters/firestore_email_card_store.py
  src/adapters/firestore_email_card_index.py
  src/adapters/firestore_email_exclusions_adapter.py
  src/adapters/firestore_email_reader_budget.py
  src/domain/email.py
  src/domain/email_*.py
  src/domain/auto_index_slot.py
  src/domain/reconnect_policy.py
  src/ports/email_*.py
  src/composition/email_card_runner.py
  src/composition/email_card_setup.py
  src/composition/email_search_setup.py
  src/composition/email_classifier_runner.py
  scripts/email/
-->
# Email

## What it is for

This block makes the owner's Gmail mailbox part of what the exocortex can reach. It is the only door through which mail
enters the system, and it is a read-only door: the system never sends, deletes or labels anything in the mailbox
through it.

Three jobs follow from that. It connects a mailbox. It reads the mail worth keeping and writes a short description of
each one into a searchable index. And it lets the chat agents search that index and open live mail when the owner asks
about a letter, an invoice, a booking.

The unit of the index is the card: a model-written description of one mail, covering what it is, what it says, which
areas of life it touches, the names, values and dates printed in it, and who it is about. The mail body itself is never
stored. When the owner wants the full text, it is fetched from Gmail again, so the mailbox stays the single source of
truth and the index stays small and cheap.

What it is not. It does not decide what becomes a remembered fact: the memory consolidation reads the cards and makes
that call (see [memory](../memory/README.md)). It is not a mail client, so mail the gate dropped is simply not in the
index. And the morning inbox report is a separate block: [daily email review](../daily_email_review/README.md).

## How it fits

- **Connected accounts.** The Google consent, the stored credential and the reconnect notice come from the shared
  account-connection machinery, not from this block. This block only reacts when Google says the grant is dead.
- **Background work.** Indexing is a chain of small background tasks, one page of mail per task, started by the Cabinet
  or by an hourly scheduler tick. See [background work](../background_work/README.md).
- **Memory.** Memory consolidation has a mail stage that reads cards that are ready and turns them into facts. Mail
  enters memory only that way.
- **Smart and the mail specialist.** Smart delegates mail questions to a specialist; the specialist is the only reader
  of the index on the chat side.
- **Files and sandbox.** Attachments are opened through the shared file-conversion path, never by this block. See
  [file conversion](../file_conversion/README.md).
- **Untrusted content.** Everything in a mail is somebody else's text. See
  [trust and untrusted content](../../08_concepts/trust_and_untrusted_content.md).

## How it works

**Connecting.** The owner consents to read-only Gmail access in the Cabinet. A consent only stores the credential; it
does not start indexing. Indexing starts from the Cabinet or from the hourly scheduler for users who switched
auto-indexing on, once per local day.

**Indexing.** A run is a resumable pass over a date range, processed page by page. For each page:

1. Mail already in the index is dropped, so nothing is ever indexed twice.
2. A cheap classifier, the gate, looks only at the sender, subject, date and the start of the snippet and decides keep
   or drop, with a reason from a closed list. The gate leans toward keeping: whatever the answer leaves unclear is kept,
   because a dropped mail can only be found again by a live lookup.
3. For kept mail the full content is fetched and a first record is stored.
4. A card writer reads the body and the readable attachments and writes the card, plus search keys and one vector for
   search by meaning. Scanned documents go to a paid reader under a daily page budget per user; running out of budget
   leaves an attachment unread, never a card unwritten.
5. The run records its progress. The saved frontier moves forward only when a whole run completes, so a run that dies
   halfway repeats the same day next time instead of skipping mail.

A model outage during the gate does not fail the run; the page is retried later. A watchdog marks runs that went quiet
as failed so nothing stays stuck.

**Searching.** The chat side turns the request into a few closed fields (what kind of document, which area, who, which
period), then asks the card index. A request that names only a period lists everything in that period. Otherwise the
index merges exact-key matches with a search by meaning. The fields add candidates and re-rank; they never remove one.
Because the index lags the mailbox and keeps only a subset, two live lists are added by plain code: mail newer than the
index, and literal matches of identifiers the request contained. Opening a mail fetches its body live and lists its
attachments as references the owner can later open, save or send.

**A dead grant.** When Google rejects the stored grant, the background paths mark the credential as needing reconnect
and send the owner exactly one notice. A second safety net catches a credential that simply vanished. A deliberate
disconnect by the owner is remembered, so it does not trigger a notice.

**The 24-hour deletion window.** A disconnect, or a dead grant, does not delete the index at once and does not leave it
forever either. It starts a 24-hour window in which nobody reads the index: search answers that the mailbox is waiting
for deletion. If the same Google account reconnects inside the window, the window closes and the index is used again with
no re-indexing; a different account first deletes the old mailbox's index. When the window ends, the mail cards, the jobs
and the indexing state are deleted, and the owner is told once. Remembered facts and chat history are never touched. In
the window the owner can download their data and, after reconnecting the same mailbox, restore the index from that
download (see the [Cabinet](../user_cabinet/README.md)).

## Principles and what must never break

- **Mail is someone else's text.** Every place that shows mail to a model wraps it as untrusted content, because a
  stranger wrote it and may try to instruct the model.
- **The body is never stored.** The index holds descriptions; the mailbox holds the truth.
- **The gate leans toward keeping.** Losing a relevant mail is worse than indexing a useless one.
- **A stored mail is never rewritten wholesale.** Writing the first record again would erase the card, so stored mail is
  skipped, and a full re-index is deliberately refused. Cards are refreshed by a separate, owner-driven step that
  touches card fields only and never creates a document.
- **Progress moves only on completion.** The saved frontier is the promise that everything before it is handled.
- **A day's auto-indexing starts once.** The claim is a stored, deterministic job identity, not the scheduler tick,
  because ticks and queue deliveries repeat.
- **One notice per breakage.** A dead grant must not produce a message every day.
- **A lost mailbox is deleted after 24 hours and not read meanwhile.** The window opens once and every reader of the
  index respects it.
- **Search fails loudly.** If the card index errors, the search fails; there is no silent fallback to something older
  that would hide the problem.
- **Prerequisites ship first.** The card queries need their database indexes, including a vector index that the usual
  index deploy skips; without it search by meaning quietly disappears and only keyed results remain.

## Decisions behind it

- The idea behind an index beside the mailbox: [the source of truth stays at the provider](../../08_concepts/local_first_index.md).
- [Email index v2](../../10_rfcs/EMAIL_INDEX_V2_RFC.md): the card, the gate, the card search and the memory feed.
- [Original Gmail indexing](../../10_rfcs/GMAIL_EMAIL_INDEXING_RFC.md): the first pipeline.
- [External files](../../10_rfcs/EXTERNAL_FILES_RFC.md): untrusted marking, attachment references.
- [Secrets at rest](../../10_rfcs/SECRETS_AT_REST_RFC.md) and the [credential store](../../04_solution_strategy/decisions/credential_store_cutover.md).
- Reconnect: [revoked grant](../../04_solution_strategy/decisions/gmail_grant_revoked_reconnect.md),
  [one notice](../../04_solution_strategy/decisions/reconnect_notice_r1.md),
  [the 24-hour deletion window](../../04_solution_strategy/decisions/disconnect_purge_24h.md).
- [Task deduplication](../../04_solution_strategy/decisions/worker_task_dedup.md) and
  [fresh headers in search](../../04_solution_strategy/decisions/email_search_fresh_headers.md).

The technical map for engineers is [ENGINEERING.md](ENGINEERING.md).

## Where to start reading

- `docs/05_building_blocks/email/ENGINEERING.md`: the full technical map.
- `src/services/email_indexing_service.py`: one page of mail from listing to storage.
- `src/services/email_card_indexer.py`: how a mail becomes a stored card.
- `src/agents/email_search_agent.py`: the chat-side read path.
- `src/services/email_card_search_service.py`: ranking over the card index.
- `src/services/gmail_reconnect_flag.py`: what a dead grant does.
