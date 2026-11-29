<!-- human-doc
about:
  src/services/agent_context_builder.py
  src/domain/user.py
  src/services/prompt_cache_strategy.py
-->
# Providers and tiers

How the system chooses which model does a piece of work, what it does when a model vendor fails, and how it keeps
the cost in hand. The mechanics are in [model providers](../05_building_blocks/model_providers/README.md) and
[the Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md); this page holds the reasoning.

## The idea: agents ask for a tier, never for a model

The system uses models from several vendors. No agent names one. An agent says what kind of thinking it needs, a
**tier**, from light and fast to the strongest available, and the system turns that request, together with the
owner's settings, into a concrete vendor, a concrete model and a plan for what to do if the vendor fails.

Why the indirection is worth it:

- **Vendors change under us.** They release models, retire them, change prices and have outages. With a tier between
  the agent and the model, a new model is a change in one table, not in every agent.
- **Different work suits different vendors**, and which vendor fits an agent is a measured choice, made per agent.
  One table holds it, and it is the only place an agent is tied to a vendor. An agent is tied only for an honest
  reason: one vendor alone honours its output format, or measurements showed that only one is good enough.
- **The owner steers without a deploy.** Tier, vendor, thinking effort and a model pin can be set per agent, at the
  person, account or system level (see [configuration levels](configuration_levels.md)).

A tier is not a model. Moving a tier to another model changes what parameters are accepted, so a tier change is
treated as a model change and checked against everything the agent sends.

## Complexity picks the tier

A chat turn is not one size. A greeting should not cost what a hard problem costs. So the first quick look at each
message, the Router, says what kind of task it is: small talk, a search for information, simple analysis, or deep
reasoning. The kind does not choose the agent; every turn goes to Smart. It chooses how Smart runs: which tier, how much
thinking effort, and optionally which vendor. Each kind has a built-in setting, and the owner can override any single
part of it at any level; a model pin beats any tier.

Background work that has no Router, such as a reminder firing, states its kind itself.

The split is deliberate: the Router decides what kind of task this is, a separate resolver decides how such a task is
run. Neither knows how the other works.

## When a vendor fails

A failure must degrade a turn, not end it. The layers are explicit:

1. **Only a transient failure counts.** Rate limits, unavailability, network and server errors may trigger a switch.
   A bad request never does: it would fail the same way elsewhere.
2. **A dead vendor is not even called.** A circuit breaker per vendor opens after repeated failures, stops traffic for a
   while, then lets one call test it. When it opens, the owner is told, because failover would otherwise hide a dead
   vendor behind working answers.
3. **Failover once.** A fresh request moves once to the agent's fallback vendor, if it has one.
4. **One transcript stays on one vendor.** A conversation that already carries tool calls holds vendor-specific state,
   so it is never continued on another vendor mid-way. If Smart's vendor fails in the middle of a turn, Smart
   **rotates**: it runs the whole turn again from the start on the next allowed vendor, at the same tier.
5. **The floor.** If Smart still fails, Quick, a small always-ready responder, answers with an apology in the person's
   language, and if that fails too, a fixed apology is shown. The person never sees a technical error.

## Why some memory work has no fallback

For most agents, a slightly weaker answer from another vendor beats no answer. For the agents that decide what the
system remembers, the opposite is true. Consolidation, the fact profiler and the other memory-quality agents have no
fallback vendor by the owner's decision. If their vendor is down, the work waits: a consolidation batch is tried again
later, and a fact the profiler could not reach stays unprofiled until a later run. A different model,
tuned for nothing in this task, deciding what to keep about the owner would leave wrong facts that outlive the outage;
a delay leaves nothing behind.

## Cost through stable prefixes

Cost is managed by choice, not by a cap. The owner sees what each call costs and on which account it lands, and a daily
alert tells him when a day was expensive, but no request is ever refused because of what the account has spent: a wrong
counter switching the assistant off would be a worse failure than an expensive day (see
[billing and quota](../05_building_blocks/billing_and_quota/README.md)). The one exception is the drive's background
model work, such as transcribing recordings, which has monthly budgets of its own and waits for the next month when one
is spent. The levers are the tier per task kind, and caching.

Vendors charge less for the part of a prompt they have seen before. The system arranges every prompt so that this part
is large and stable: personality, rules, the biography and the standing directives come first and stay the same between
requests; everything that changes per request, such as reminders, facts selected for this message and the turn's secret,
comes after a marker. The date is stamped on the message rather than placed in the prompt, so that it does not break the
prefix. Caching is asked for only where it pays: an agent that loops over many calls reads the cached part again and
again, while a single call would only pay the extra cost of writing it. Agents never ask for caching themselves; the
system decides per kind of agent and per vendor. Nothing is cached across a vendor switch. Details are in
[prompts](../05_building_blocks/prompts/README.md).

## What must never break

- **Agents ask for a tier, never a model.** The vendor table is the one place an agent is tied to a vendor.
- **The Router decides what, the resolver decides how.**
- **Failover is once, rotation is Smart's, the floor is an apology.**
- **One transcript, one vendor.**
- **A dead vendor is made visible**, and a lucky fallback call does not reset the breaker.
- **Memory-quality agents fail rather than degrade.**
- **Static before the cache marker, dynamic after.** Anything that varies placed before it silently ends the saving.
- **Cost is visible and never gates a request.**

## Decisions behind it

- [Transcript integrity: one transcript, one provider](../04_solution_strategy/decisions/transcript_integrity_one_provider.md)
  and [cross-provider retry](../04_solution_strategy/decisions/cross_provider_execution_retry.md).
- [The provider resilience port](../04_solution_strategy/decisions/provider_resilience_port.md).
- [Task complexity execution settings RFC](../10_rfcs/TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC.md).
- [Two-layer provider override](../04_solution_strategy/decisions/two_layer_provider_override.md) and
  [agent tier default enforcement](../04_solution_strategy/decisions/agent_tier_default_enforcement.md).
- [Consolidation model evaluation](../04_solution_strategy/decisions/consolidation_provider_model_eval.md): why memory
  work stays on a measured vendor.
- [Model refresh](../04_solution_strategy/decisions/model_refresh_2026_10.md): the current tier tables and why.
- [The hexagonal prompt caching RFC](../10_rfcs/HEXAGONAL_PROMPT_CACHING_RFC.md) and
  [the cost of cache writes](../04_solution_strategy/decisions/billing_cache_write_and_voice_seconds.md).

## Where to start reading

- `src/services/agent_context_builder.py`: the vendor table and the resolver.
- `src/agents/base_agent.py`: the one place a vendor failure is handled.
- `src/agents/core/smart_response_agent.py`: Smart's rotation and the fallback.
- `src/domain/user.py`: default tiers per agent.
- `src/services/prompt_cache_strategy.py`: which agents and vendors cache.
