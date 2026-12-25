# A project's prompt prefix is built once per generation and stored

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-04
**Status:** Built (project channels, cache fix phase 2); amended the same day: the block stamp is the generation
alone and the owner-removal exception is dropped (§ Decision, "Nothing mid-session"); amended 2026-12-25: a type with a
room of its own (a course) carries no life facts (`course_own_room.md`)
**Scope:** `src/services/project_prefix_service.py` (`ProjectPrefixService`, `PREFIX_VERSION`), `src/domain/project.py`
(`prefix_key`, `history_order`, `GenerationHistory`, `ProjectTurnDraft.sent_text` and `history_mark`),
`src/adapters/firestore_project_store.py` (`claim_prefix_frame`, `get_prefix_frame`, the `frames/prefix` document),
`src/agents/core/smart_response_agent.py` (project mode sends the stored prefix), `src/services/user_notification_service.py`
(a background turn stored as sent), `src/agents/project_keepalive_agent.py` (the cut in history order),
`PromptBuilderPort.build_for_agent(template_out=…)` (the tokens' text); since the amendment also
`src/services/project_prompt_service.py` (the stamp), `src/services/project_text_service.py` (the Brief save) and
`src/domain/project_draft_event.py` (the saved text and a module's procedure in the frame). Builds on
`docs/10_rfcs/PROJECT_CHANNELS_RFC.md` §5.3.

## Context

A project turn is cheap only while the provider's prompt cache reads its prefix: the tools, the system prompt with the
project block, and the history up to the owner's previous words. Within one generation that prefix is meant to be one
byte string, and the keep-alive and the fold re-send it from the stored frame (`decisions/project_cache_keepalive.md`).

Live traces showed project requests writing the whole prefix again inside one generation, with no fold between them.
The rewrites came to about a third of a project's spend. Phase 1 removed the causes in the tool list (owner-only tools
declared on every run, stable delegate intents), the block's nonce (derived, not drawn) and the long turn (stored as the
owner turn). What remained had four sources:
- **Account drift.** Smart rebuilt the system prompt on every request, and the account parts of it (life facts,
  standing directives, location, the skills catalog) change whenever the main chat learns something. One new fact
  changes the system prompt, and the next project request writes everything again.
- **Run kinds.** A reminder, an external-task delivery, a draft event or a daily email review in a workroom ran on
  Smart through `notify`, each building its own request at its own moment.
- **History stored in another form than sent.** A background run sent `[System: <alert><suffix>]` stamped at run time;
  the store kept the bare alert stamped at store time. The next owner turn re-sent different bytes and lost the cache
  from that message on.
- **Order.** A turn gets its seq when it is stored. A background turn stored while an owner turn ran got a lower seq
  than the owner turn, so the next request's history placed it before words whose request never saw it.

## Decision

Owner decision (2026-12-04): life facts, standing directives, location and the skills catalog are frozen per
generation. They refresh when the block stamp changes, and the stamp is the generation alone: a fold or `$new`.

**Nothing mid-session** (owner rule, 2026-12-04, amending the first version of this record): a project session's
prefix never changes mid-session; every change reaches it at the fold.
- *A rules or Brief save is no longer a stamp change.* The first version keyed the block with the `rules.md` generation,
  the snapshot's revision (bumped by a Brief save), the procedure text (a module attach or detach) and the title and
  aliases (a rename). Each save then rebuilt the block, so the next request (the turn the save itself queues) wrote the
  whole prefix again at the cache-write rate, tens of thousands of tokens at the one-hour rate, and the keep-alive went
  on pinging the frame of before the save. Now `ProjectPromptService` keys the block by the generation, and a Brief save
  writes the live `state.md` only: the generation's snapshot is left to the fold's cut, which reads the live file.
- *The saved text still reaches the model at once.* The turn after the save (`domain/project_draft_event.py`) quotes a
  saved rules or Brief text in its frame, with why it is quoted and which text is in force until the fold. The frame is
  that turn's own words, stored as sent, so every later request of the generation re-sends it without the prefix
  changing. No new mechanism: the save already queued that turn.
- *A module attached or detached reaches the model the same way.* The block's procedure takes a module's agent text
  only at the fold; the turn after the press quotes the text an attach adds (in force for the rest of the session) or
  the part a detach takes away (no longer followed), when the module's name enters or leaves the project. A module
  the owner attaches with `$project add` gets the same turn, queued by the command through the same sender
  (`command_event`), its frame naming the command instead of a press.
- *The owner-removal exception is dropped* (owner: removals apply at the fold). The first version put the account's
  count of the owner's own fact removals in the key, so a Cabinet delete or a review answer that sets a fact aside
  rebuilt every open project's prefix at its next request. The counter, its writes and its read are deleted with it
  (`count_owner_removal`, `get_biographical_context_and_removals`, `RequestFrame.owner_removals`); an account document
  may still hold the old `owner_removals` field, which nothing reads.

- **The frame is the prefix.** Smart still builds the request on every project run, as a candidate frame, then sends
  what `ProjectPrefixService.prefix_for` returns. The stored frame (`frames/prefix` under the project record) is reused
  while its key matches: the generation, the block stamp, the provider, the model, the thinking effort,
  `PREFIX_VERSION`, and one digest of the prompt tokens' text, the tools and the schema. The key holds no secret, and no account text: the facts stay frozen, while a token upload, a tool or
  intent switched and a schema change reach an open project at its next request. Otherwise the candidate is stored by a transaction over the record and that
  document. The first writer of a key wins, and a concurrent writer of the same key reads the winner's frame back and
  sends it. A different key replaces the stored frame. The frame Smart sends is the request frame the handler stores
  for the fold and the keep-alive.
- **Failure costs the cache, never the turn.** A store error or a missing record sends the built frame and stores nothing.
  A request whose facts or skills could not be read sends the stored prefix of the same generation, stamp, model and
  version, and never stores its own: a transient read failure must not replace the prefix with a poorer one.
- **The owner's removals.** Since the amendment none is counted: a fact the owner removed leaves the baseline at its
  refresh, and a project's frozen prefix at its next fold, like every other change.
- **The tokens' text** is the assembly's cached static template (`template_out`), so the digest costs no read and no
  model call beyond the template the prompt is built from anyway.
- **Version.** `PREFIX_VERSION` is raised by any change to how the frame is built, so a deploy never reuses an old build's
  prefix.
- **Turn-local parts.** Everything that varies per request goes after the own words as a turn-local part: the anchor,
  the turn note with the time, a run's TurnEvent, `email_for_triage`, the inbox items, the running-jobs, tool-choice,
  chat-since and wrap-up notes.
- **Stored as sent.** A background turn keeps `sent_text` (its message as its run sent it) and the run's stamp as
  `message_at`. An owner turn keeps `history_mark`: the next seq when its request read the history.
  `history_order` places the owner turn before every turn whose seq is at least the mark. The keep-alive cuts the
  history in the same order. The seq is unchanged, so the inbox take and the frame stamp still use it.
- **The main chat is unchanged.** Every change is gated on project mode, and a golden test pins the main chat's Smart
  requests.

**Exception (2026-12-25).** A run on a setting of its own (`RUN_EXECUTION_KEY`, unequal to the project's) sends the
prefix it assembled, claims none and leaves no request frame: the store keeps one prefix per project, and another key
would replace it. See `course_call_review_on_openai.md`.

## Alternatives

- **Drop the account parts from project prompts.** This gives the most stable prefix and costs nothing to store, but
  the project would lose what the assistant knows about the owner. Rejected by the owner. Since 2026-12-25 a course drops
  the life facts, and only those: it searches memory when a plan needs them (`course_own_room.md`).
- **Reserve the owner turn's seq at turn start.** Router runs between the start mark and Smart's history read, so a
  turn stored in that window would be in the request yet sorted after the owner turn. That is worse than before. A mark
  read with the history itself has no window.
- **Order the history by time.** Rejected: it depends on clock skew between processes, and tests pin the store clock.
- **Freeze the account parts in the prompt service's per-process cache.** Rejected: two instances, or one instance
  after a restart, would still disagree. Only a stored frame is shared.
- **The system text before the cache boundary as the token digest.** Rejected: the facts, directives, location and
  skills sit there too, so every fact would rebuild the prefix.

## Consequences

- A fact learned in the main chat reaches a project after its next fold, not on the next message, and so does a fact
  the owner removed. A saved `rules.md` or Brief is in the project block from the next fold; until then the model reads
  it in the stored turn after the save. A module attached or detached reaches the block at the next fold too, and the
  model at once through the turn after the press, which quotes its procedure; a rename reaches the block at the fold,
  and the turn after it says what changed. The human page says so.
- What still rebuilds the prefix mid-generation is what the key holds beyond the generation: a model or thinking-effort
  switch, a token upload, a tool or intent switched, a schema change, and a deploy that raises `PREFIX_VERSION`.
- A process that builds the block later in a generation (a restart, a second instance) reads the files as they are
  then; its candidate has the stored prefix's key and is answered with it, so the newer files reach that process's
  requests only if the stored prefix is gone (a store error, a missing record) or the key changes.
- Known limits: the keep-alive interval is the first writer's of a key; two processes whose per-process caches
  disagree (a template cached before a token upload, an agent built before an intent was switched) replace each
  other's prefix until those caches refresh. The main service runs one instance, so that is a deploy's overlap.
- Neither frame outlives a closed project: the close deletes the prefix, and the closing fold's cut deletes the owner
  frame it re-sent.
- What a project's type shows of its own records in the block (hook 7) is frozen the same way, and the frame names it
  (`RequestFrame.block_holds`), so a later turn can say what is newer. The names are no part of the key: a newer plan
  must not rebuild the prefix. No type fills it since 2026-12-25 (`coaching_texts_read_from_pages.md`).
- One more document per project, about the size of the owner-turn frame, rewritten once per stamp. Like that frame, it
  stays out of the data export because it holds the generation key.
- A new path into a project session must be classified in `tests/unit/test_project_run_kinds.py`, an AST scan that fails
  on an unclassified site. A new Smart run kind also gets a builder in
  `tests/unit/agents/core/test_smart_project_prefix.py`, which compares every kind at the SDK boundary on Claude and
  OpenAI, across two processes, across account drift, and across midnight and DST.
