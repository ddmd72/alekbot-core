<!-- human-doc
about:
  src/domain/channel_binding.py
  src/domain/session_mode.py
  src/domain/companion*.py
  src/ports/channel_binding_port.py
  src/ports/companion_*.py
  src/adapters/firestore_channel_binding_adapter.py
  src/adapters/firestore_companion_*.py
  src/services/channel_binding_service.py
  src/services/companion_*.py
  src/services/overflow_routing_service.py
  src/composition/companion_*.py
  src/agents/tutor_agent.py
  src/agents/tutor_extractor_agent.py
  src/agents/domain_researcher_agent.py
-->
# Companion agents and bound channels

## What it is for

Normally every chat message goes to the main bot. This block lets a channel be **handed to one specialist agent**
instead, and lets some of those agents keep a memory of their own.

Two ideas, one stacked on the other.

A **channel binding** says: every message in this channel goes straight to agent X. The main bot is not reachable there
at all. The bound agent may call only the helpers on its own short list, and the main orchestrator is never among them.
A bound agent with nothing more is stateless: it reads the channel's own platform history and writes nothing to the
owner's session store or memory. The domain researcher is the designed example.

A **companion** is a bound agent whose binding also carries a memory policy. Its channel becomes a **session** of its
own. The turns are stored; when the conversation window overflows, a companion extractor reads the overflow and keeps
two things: records about the interaction and a rolling summary. Those are read back into the agent's prompt on later
turns. The text language tutor is the only companion of a bound channel. The voice companion's call summaries reuse the
same extraction machinery with their own summarizer, but they keep no records and have no bound channel.

The reason for the split is that the owner's facts are a biography, and a companion's records are about a
conversation. A tutor should remember recurring mistakes and what has been covered, never the drills themselves, and it
must never write into, or read from, the owner's biography. So companion memory is a second memory subsystem beside the
owner's, keyed by the session rather than by the person.

What it is not: it does not read or write the owner's facts, it is not the voice companion (Lelik), and it is not the
mail or drive pipeline.

## How it fits

- The binding is set by an owner command in chat. Any registered agent can be bound, but binding to one the owner has
  switched off is refused.
- The [chat flow](../conversation_sessions/README.md) loads the binding for each incoming message and chooses one of
  three modes: the normal flow, direct delegation without storing anything, or direct delegation with session storage.
- Overflow from the session window is routed by [conversation sessions](../conversation_sessions/README.md): to
  [consolidation](../consolidation/README.md) for the owner's own channels, to the companion extractor for a companion's.
  The routing looks at the channel's binding at the moment of overflow.
- Extraction runs as [background work](../background_work/README.md), with a periodic sweep that retries stuck batches.
- The tutor searches the web through [web and maps search](../web_and_maps_search/README.md), and that is the only tool
  it is allowed. The agent roster and delegation rules are in [specialist agents](../specialist_agents/README.md).
- Two memory subsystems exist side by side; see the [memory model](../../08_concepts/memory_model.md) and
  [memory](../memory/README.md). They share only the embedding service and the way search results are fused.

## How it works

1. **Binding.** The owner binds a channel. The binding records the agent and, for the tutor, a default companion policy
   that sets the window size, how much recent history is shown in full, and how model turns are condensed for extraction.
   Binding to the tutor is the only way companion memory gets switched on.
2. **A turn.** The handler loads the binding, loads the channel's history from the session store (for a companion), and
   hands the message straight to the agent. The tutor first assembles its companion context: the cached summary plus
   its own most relevant records, found by meaning. Each source fails soft; if one cannot be read the turn still
   answers. The turn is then saved to the session.
3. **Overflow.** When the window overflows, the oldest batch is handed to the router. For a companion channel it becomes
   an extraction batch in its own queue.
4. **Extraction.** A background task runs the extractor on one batch at a time. The extractor judges; it only returns
   records and a summary. The service drops incomplete records, embeds the rest, saves them with stable identifiers so a
   retry overwrites instead of duplicating, replaces the cached summary, and deletes the batch.
5. **Failures.** A failed batch is retried a bounded number of times. Each retry is paid for, so the total is capped,
   after which the batch stays failed with its messages kept.

## Principles and what must never break

- **A companion remembers the conversation, not the owner.** Its memory is keyed by the channel's session and shares no
  data with the owner's facts.
- **The tutor's read side is closed in code, not by setting.** It never receives the biography or the standing
  directives, and its tool list excludes memory search, which would reach the biography around that boundary. A
  configuration change cannot reopen it.
- **Two kinds of session identity.** The owner's sessions are keyed by user and channel; a companion's by platform and
  channel. Routing therefore keys on the binding at overflow time, not on the shape of the identifier. Binding a channel
  that already has an owner session sends that session's next overflow to the companion queue.
- **Retries are bounded, and each is paid.** A batch that always fails costs a fixed, small multiple of one extraction,
  never an endless loop.
- **The summary is a view of the latest batch, not of the whole session.** Do not read it as a cumulative record.
- **History depth is a property of the binding, read per message.** One agent serves every channel a user has bound, so
  a value stored in the agent would be wrong for the second channel.
- **The window must be larger than the batch it hands over,** or every overflow would empty the window.
- **Re-binding overwrites.** There is no refusal of a second binding, and unbinding leaves the records, the cached
  summary and any queued batches in place.
- **Delegation has a cycle guard.** A bound agent that delegates can be called back by what it called; the coordinator
  refuses re-entering an agent already on the chain and caps the depth.
- **Some read settings are stored but not yet consumed.** Changing them on a binding changes nothing yet; only the
  window sizes, how model turns are condensed and the history depth act.

## Decisions behind it

- [Companion agents RFC](../../10_rfcs/COMPANION_AGENTS_RFC.md): why two memory subsystems, the session as an identity,
  and shared infrastructure with a per-type extractor. A point-in-time record; the code wins.
- [Bound thread agents RFC](../../10_rfcs/BOUND_THREAD_AGENTS_RFC.md): channel binding, session modes and the primary
  channel. Some later phases are not built.
- [Companion write path](../../04_solution_strategy/decisions/companion_write_path.md): how the write side is turned on.
- [History depth per channel](../../04_solution_strategy/decisions/companion_history_recent_full_turns_per_channel.md).
- [An allowlist may name an internal intent](../../04_solution_strategy/decisions/allowlist_names_internal_intent.md).
- [Delegation cycle guard](../../04_solution_strategy/decisions/delegation_cycle_guard.md).

## Where to start reading

1. `src/domain/session_mode.py` and `src/handlers/conversation_handler.py`: the three modes of a message and how a
   channel gets bound.
2. `src/services/overflow_routing_service.py`: Alek's consolidation or the companion queue.
3. `src/services/companion_extraction_service.py`: the write side.
4. `src/services/companion_context_assembler_service.py`: the read side.
5. `src/agents/tutor_agent.py`: the one companion.
6. `src/composition/companion_setup.py`: how it is wired.
