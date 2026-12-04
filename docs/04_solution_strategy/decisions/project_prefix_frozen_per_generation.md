# A project's prompt prefix is built once per generation and stored

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-04
**Status:** Built (project channels, cache fix phase 2)
**Scope:** `src/services/project_prefix_service.py` (`ProjectPrefixService`, `PREFIX_VERSION`), `src/domain/project.py`
(`prefix_key`, `history_order`, `GenerationHistory`, `ProjectTurnDraft.sent_text` and `history_mark`),
`src/adapters/firestore_project_store.py` (`claim_prefix_frame`, `get_prefix_frame`, the `frames/prefix` document),
`src/agents/core/smart_response_agent.py` (project mode sends the stored prefix), `src/services/user_notification_service.py`
(a background turn stored as sent), `src/agents/project_keepalive_agent.py` (the cut in history order),
`FactRepository.count_owner_removal` and `get_biographical_context_and_removals` (the owner's removals),
`PromptBuilderPort.build_for_agent(template_out=…)` (the tokens' text). Builds on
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
generation. They refresh when the block stamp changes: a fold, `$new`, a module attach or detach, a Brief or `rules.md`
save. One exception, by the owner's default of privacy first: what the owner removes himself (a Cabinet delete, a
memory-review answer that sets a fact aside) leaves every project at its next request.

- **The frame is the prefix.** Smart still builds the request on every project run, as a candidate frame, then sends
  what `ProjectPrefixService.prefix_for` returns. The stored frame (`frames/prefix` under the project record) is reused
  while its key matches: the generation, the block stamp, the provider, the model, the thinking effort,
  `PREFIX_VERSION`, the account's count of the owner's removals, and one digest of the prompt tokens' text, the tools
  and the schema. The key holds no secret, and no account text: the facts stay frozen, while a token upload, a tool or
  intent switched and a schema change reach an open project at its next request. Otherwise the candidate is stored by a transaction over the record and that
  document. The first writer of a key wins, and a concurrent writer of the same key reads the winner's frame back and
  sends it. A different key replaces the stored frame. The frame Smart sends is the request frame the handler stores
  for the fold and the keep-alive.
- **Failure costs the cache, never the turn.** A store error or a missing record sends the built frame and stores nothing.
  A request whose facts or skills could not be read sends the stored prefix of the same generation, stamp, model and
  version, and never stores its own: a transient read failure must not replace the prefix with a poorer one.
- **The owner's removals.** The Cabinet delete and the review answer that sets a fact aside bump `owner_removals` on
  the account's baseline document, after the baseline is refreshed and never before, so a request that reads the new
  count reads the refreshed facts with it. Smart reads the facts and the count in its one baseline read. The janitor,
  consolidation and the review's own timeouts and folds are not counted. The owner cannot mark a fact sensitive and
  there is no `$memory` delete, so neither has a hook.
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

## Alternatives

- **Drop the account parts from project prompts.** This gives the most stable prefix and costs nothing to store, but
  the project would lose what the assistant knows about the owner. Rejected by the owner.
- **Reserve the owner turn's seq at turn start.** Router runs between the start mark and Smart's history read, so a
  turn stored in that window would be in the request yet sorted after the owner turn. That is worse than before. A mark
  read with the history itself has no window.
- **Order the history by time.** Rejected: it depends on clock skew between processes, and tests pin the store clock.
- **Freeze the account parts in the prompt service's per-process cache.** Rejected: two instances, or one instance
  after a restart, would still disagree. Only a stored frame is shared.
- **The system text before the cache boundary as the token digest.** Rejected: the facts, directives, location and
  skills sit there too, so every fact would rebuild the prefix.

## Consequences

- A fact learned in the main chat reaches a project after its next fold or stamp change, not on the next message; a
  fact the owner removed leaves it at the next request. The human page says so.
- Known limits: the keep-alive interval is the first writer's of a key; two processes whose per-process caches
  disagree (a template cached before a token upload, an agent built before an intent was switched) replace each
  other's prefix until those caches refresh. The main service runs one instance, so that is a deploy's overlap.
- Neither frame outlives a closed project: the close deletes the prefix, and the closing fold's cut deletes the owner
  frame it re-sent.
- One more document per project, about the size of the owner-turn frame, rewritten once per stamp. Like that frame, it
  stays out of the data export because it holds the generation key.
- A new path into a project session must be classified in `tests/unit/test_project_run_kinds.py`, an AST scan that fails
  on an unclassified site. A new Smart run kind also gets a builder in
  `tests/unit/agents/core/test_smart_project_prefix.py`, which compares every kind at the SDK boundary on Claude and
  OpenAI, across two processes, across account drift, and across midnight and DST.
