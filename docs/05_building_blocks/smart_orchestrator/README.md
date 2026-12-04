<!-- human-doc
about:
  src/agents/core/
  src/infrastructure/delegation_engine.py
  src/infrastructure/task_execution_resolver.py
  src/domain/task_complexity.py
  src/domain/complexity_settings.py
  src/domain/tone.py
  src/domain/turn_clock.py
  src/services/agent_fallback_service.py
-->
# The Smart orchestrator: how a chat turn is run

## What it is for

When the owner writes to the bot, one agent has to hold the whole turn: understand the message, remember what matters,
decide whether specialists are needed, call them, and write the answer. This block is that agent and the small
machinery around it.

Three parts do the work.

- **The Router** is a quick first look. It reads the message, decides what kind of task this is and in what mood the
  person writes, and starts fetching relevant memory while it thinks. It also loads the reminders the system has set for
  itself. It answers one question: what kind of task is this?
- **Smart** is the orchestrator. It has the conversation, the memory and the owner's standing directives in front of it,
  and a short list of things it may delegate. It decides what to do and writes the final answer.
- **Quick** is the lightweight sibling. It receives no normal traffic. It exists for two jobs: the emergency
  fallback when Smart fails, and the formatter of background notifications.

Tasks come in four kinds: small talk, a search for information, simple analysis, and deep reasoning. The kind decides
how much model power and thinking effort the turn gets, so that a greeting does not cost as much as a hard problem.

What it is not. It does not choose a specialist by rules: the orchestrating model chooses, from the list the registry
offers it. It does not own what specialists do, and it does not own the tables that say which model a tier means.

## How it fits

- Specialists and the way delegation is dispatched belong to [specialist agents](../specialist_agents/README.md). The
  orchestrator knows intent names, never implementations.
- Which model, provider and effort a tier means is the business of [model providers](../model_providers/README.md).
  This block only decides which tier and effort a turn needs.
- The owner's tuning of the four task kinds is part of the configuration levels, see
  [configuration hierarchy](../configuration_hierarchy/README.md).
- The prefetch of memory runs through [memory search](../memory_search/README.md); standing directives and biography
  arrive through [prompts](../prompts/README.md).
- Channels bound to an agent, such as a companion, skip the Router and go straight to that agent; see
  [companion agents](../companion_agents/README.md).
- A project's channel skips the Router too: the owner's message goes straight to Smart, which runs it on the project's
  own model, without the memory search and the reminders list the Router brings to the main chat; see
  [project channels](../project_channels/README.md).
- A turn that runs very long is the subject of [long running turns](../long_running_turns/README.md).
- The notes the engine writes for the model are marked as described in [system voice](../system_voice/README.md).
- The outside task queue is offered to Smart only under its own conditions; see
  [external task queue](../external_task_queue/README.md).

The split between the Router and the resolver is deliberate. The Router decides what kind of task it is. A separate
resolver decides how to run that kind of task, combining the default for the kind with whatever the owner has
configured. Neither knows how the other works, so either can change without touching the other.

## How it works

**1. The first look.** The Router makes one short model call with the recent messages and gets back the kind of task,
the tone, and whether the message needs memory at all. In parallel, a separate small step has already started turning
the same messages into search phrases for memory. If the Router says no memory is needed, that work is thrown away;
otherwise the results are collected, minus what is already in the biography. If the Router's model is unavailable or
its call fails, a crude keyword classifier takes over, so a turn never fails at the first step. A picture in the
message always forces the deep-reasoning kind.

**2. Everything goes to Smart.** Whatever the kind, the message goes to Smart with the classification, the prefetched
facts and the active reminders attached. The kind does not choose the agent; it chooses the settings.

**3. Resolving how to run.** For each call Smart asks the resolver for an execution context. The inputs are the kind of
task and the owner's settings. Each kind has a built-in tier, effort and optional provider. The owner, the account and
the system can each override any single field, and each field inherits independently: setting only a tier does not
discard the default effort. A pin of a specific model beats any tier. Background work that has no Router, such as
reminders, supplies the kind itself.

**4. The delegation loop.** Smart sees one delegation tool, a tool to give the final answer, and a few local tools such
as skills, the workspace and memory proposals. The list of specialists it may name has already been filtered to what
this user has switched on.

- All delegations in one round run in parallel. A specialist that needs another's result is asked in a later round.
- Some intents are paired by design. A web search always goes together with a maps lookup. When both answer, a short
  hint says which source is authoritative for what; when the maps lookup does not, the model is told that this says
  nothing about what was asked.
- A failure is returned to the model as a plain note so it can correct its input. A timeout is reported as "result
  unknown", never as "empty", and without an instruction to retry; each orchestrator's own protocol decides that.
- The loop has a limit. When a turn has a clock, the clock sets the limit. Running out ends the turn as a failure.
- A turn that gives the final answer ends the loop, even if other calls were emitted beside it.

**5. A provider fails mid-turn.** A language model conversation with tool calls is a transcript that only one provider
can continue. If the provider fails in the middle, the whole turn is run again on the next allowed provider at the
same tier. Transcripts are never mixed between providers. When no provider is left, the failure goes to the fallback.
A long-running turn is the exception: it has one clock for its whole budget and does not rotate.

**6. The fallback.** If Smart does not succeed, Quick answers instead, with a note that tells it to apologise in the
user's language. If Quick fails too, a fixed apology is shown. The user never sees a technical error status.

**7. Quick as formatter.** Background notifications are phrased by Quick unless another agent is named. Its
configuration is deliberately fixed and independent of the resolver.

## Principles and what must never break

- **The Router decides what, the resolver decides how.** Never let one reach into the other.
- **Enrichment never fails a turn.** Memory prefetch, search and reminders are each allowed to fail silently. The turn
  goes on without that part.
- **Triage is paid on every message, so it is never retried.** Latency here is felt by the user every time.
- **Quick's configuration is fixed.** It is the last model-backed line before the static apology. Making it depend on
  the resolver would make the fallback fail when the resolver fails.
- **Each owner setting inherits per field.** A blank field in a console inherits; it does not zero the value. One
  reading of the merge serves both the turn and the reminder clock, so that the clock and the work agree.
- **A model pin beats a tier, and a present task kind beats the agent's general tier.** Nothing else outranks the
  pin.
- **Engine text speaks as a tool, not as the system.** Notes added by the loop are labelled as tool notes. Anything the
  loop adds in the system's voice is wrapped with the turn's key.
- **One transcript, one provider.** A turn never continues on a different provider mid-transcript.
- **The user always gets a displayable answer.** Smart, then Quick, then a fixed apology.
- **Cheap does not mean a separate path.** Reviving a cheap path for simple messages would be a tier question inside
  Smart, not a routing switch.

## Decisions behind it

- [Task complexity execution settings RFC](../../10_rfcs/TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC.md): the four kinds and
  what the owner can tune.
- [Config override hierarchy RFC](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): the levels the settings come from.
- [Fact profile RFC](../../10_rfcs/FACT_PROFILE_RFC.md): the memory prefetch that runs beside the first look.
- [Per-call execution context](../../04_solution_strategy/decisions/per_call_execution_context.md): why the context is
  resolved for each call and never stored on the agent.
- [Two-layer provider override](../../04_solution_strategy/decisions/two_layer_provider_override.md).
- [Cross-provider execution retry](../../04_solution_strategy/decisions/cross_provider_execution_retry.md): why a
  provider failure reruns the whole turn.
- [Quick agent, deferred deletion](../../04_solution_strategy/decisions/quick_agent_deferred_deletion.md): why Quick
  stays as the fallback.
- [Terminal tool and co-emitted calls](../../04_solution_strategy/decisions/terminal_tool_co_emitted_calls.md).
- [Long running turns](../../04_solution_strategy/decisions/long_running_turns.md): how the clock replaces the loop
  limit.

## Where to start reading

- src/agents/core/router_agent.py
- src/agents/core/smart_response_agent.py
- src/infrastructure/task_execution_resolver.py
- src/infrastructure/delegation_engine.py
- src/agents/core/quick_response_agent.py
- [ENGINEERING.md](ENGINEERING.md) (the technical map of this block)
