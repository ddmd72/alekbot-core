<!-- human-doc
about:
  src/domain/channel_binding.py
  src/domain/bound_channel_history_turn.py
  src/adapters/slack/channel_history.py
  src/domain/session_mode.py
  src/domain/companion_config.py
  src/domain/companion_extraction.py
  src/ports/channel_binding_port.py
  src/ports/companion_extractor_port.py
  src/adapters/firestore_channel_binding_adapter.py
  src/services/channel_binding_service.py
  src/services/overflow_routing_service.py
  src/composition/companion_setup.py
  src/composition/companion_extractor_runner.py
  src/agents/domain_researcher_agent.py
-->
# Bound channels (and what is left of the companion agents)

## What it is for

Normally every chat message goes to the main bot. This block lets a channel be **handed to one specialist agent**
instead.

A **channel binding** says: every message in this channel goes straight to agent X. The main bot is not reachable there
at all. The bound agent may call only the helpers on its own short list, and the main orchestrator is never among them.
A bound agent is stateless: it reads the channel's own platform history and writes nothing to the owner's session store
or memory. The domain researcher is the designed example.

What it is not: it does not read or write the owner's facts, it is not the voice companion (Lelik), and it is not the
mail or drive pipeline.

## What was removed

This page used to describe the **companion**: a bound agent whose channel also kept a memory of its own, with records
about the conversation and a rolling summary, a second memory subsystem beside the owner's. The only such agent was the
text language tutor. It was removed together with all of that machinery, because a second agent with a second memory
duplicates what [project channels](../project_channels/README.md) now do with skills and the workspace. The reasons and
the exact list are in the [decision record](../../04_solution_strategy/decisions/text_tutor_removed.md).

What stays, because the voice companion uses it: the extractor that turns a finished call into a summary, and the
setting that says how a model's turns are condensed when they are written down for consolidation. The voice tutor mode
is a different thing that shares a name; it is not affected. See the [voice companion](../voice_companion/README.md).

## How it fits

- Several whitelisted people may talk in a bound channel; each message is a turn under its sender's own identity. The
  history the agent sees says who wrote each message: the sender's own messages are their turns, another member's
  message is outside content labelled with that member's name (the same wrapper a project channel uses for a member),
  a message of a bot that is not ours is outside content too, never a model turn, and our own bot's messages are the
  assistant's turns.
- Only the person who bound the agent can unbind or change it (turn it off, or bind another agent); anyone else gets a short
  refusal naming who can. A binding stored with no binder can be changed by the account's owner, and the next bind
  records the binder. Looking at the binding and listing the agents stay open to every member.
- The binding is set by a command in chat. Any registered agent can be bound, but binding to one the owner has
  switched off is refused.
- The [chat flow](../conversation_sessions/README.md) loads the binding for each incoming message and chooses one of
  two modes: the normal flow, or direct delegation without storing anything. (A project channel is a third mode,
  described on its own page.)
- Overflow from the session window is routed by [conversation sessions](../conversation_sessions/README.md) to
  [consolidation](../consolidation/README.md); every session routes the same way.
- The agent roster and delegation rules are in [specialist agents](../specialist_agents/README.md).

## Principles and what must never break

- **A bound agent does not touch the owner's memory.** It neither reads the biography nor writes facts.
- **Delegation has a cycle guard.** A bound agent that delegates can be called back by what it called; the coordinator
  refuses re-entering an agent already on the chain and caps the depth.
- **Re-binding overwrites.** There is no refusal of a second binding.

## Decisions behind it

- [Text tutor removed](../../04_solution_strategy/decisions/text_tutor_removed.md): what went, what stayed, what waits
  for the owner.
- [Companion agents RFC](../../10_rfcs/COMPANION_AGENTS_RFC.md): obsolete; the historical design of the removed
  companion.
- [Bound thread agents RFC](../../10_rfcs/BOUND_THREAD_AGENTS_RFC.md): channel binding, session modes and the primary
  channel. Some later phases are not built.
- [Project channels RFC](../../10_rfcs/PROJECT_CHANNELS_RFC.md): section 8 is the removal.
- [An allowlist may name an internal intent](../../04_solution_strategy/decisions/allowlist_names_internal_intent.md).
- [Delegation cycle guard](../../04_solution_strategy/decisions/delegation_cycle_guard.md).

## Where to start reading

1. `src/domain/session_mode.py` and `src/handlers/conversation_handler.py`: the modes of a message and how a channel
   gets bound.
2. `src/services/overflow_routing_service.py`: where an overflowing batch goes.
3. `src/composition/companion_setup.py`: wiring of the voice call summary extractor, which is all that remains of the
   companion machinery.
