<!-- human-doc
about:
  src/ports/llm_port.py
  src/ports/embedding_service.py
  src/ports/provider_resilience_port.py
  src/domain/llm.py
  src/domain/model_settings.py
  src/domain/native_format.py
  src/domain/vector_math.py
  src/services/provider_registry.py
  src/services/agent_context_builder.py
  src/services/alerting_llm_proxy.py
  src/services/provider_breaker_alerter.py
  src/services/agent_fallback_service.py
  src/composition/built_in_config.py
  src/composition/service_container.py
  src/adapters/claude_adapter.py
  src/adapters/gemini_adapter.py
  src/adapters/openai_adapter.py
  src/adapters/grok_adapter.py
  src/adapters/gemini_embedding_adapter.py
  src/adapters/gemini_decision_ranker_adapter.py
  src/adapters/in_memory_provider_resilience.py
  src/utils/genai_sdk_compat.py
-->
# Model Providers

## What it is for

The system uses large language models from several vendors: Anthropic, Google, OpenAI and xAI. This block keeps every
other part of the system independent of them. An agent never says "call that vendor's model". It says what kind of
thinking it needs, a tier, and this block turns that request, together with the owner's settings, into a concrete vendor,
a concrete model and a plan for what to do if the vendor fails.

Four reasons for the independence. Vendors change, get cheaper, retire models and have outages, and the system must
survive all of it without rewriting agents. Different work suits different vendors, and that fit is a measured choice per
agent, not a global one. The owner can steer cost and quality from the Cabinet's administration area without a deploy.
And an outage of one vendor should degrade a turn, not end it.

The block also turns text into vectors, because search by meaning needs them: facts, drive cards, mail cards and tasks are
all found this way. That is the same idea of independence applied to embeddings: one port, so callers never name a
vendor.

What it is not. It is not the price list (that is [billing and quota](../billing_and_quota/README.md)), not the choice
among Smart's per-request tiers (that is [Smart orchestrator](../smart_orchestrator/README.md)), and not the prompt cache
policy (see [prompts](../prompts/README.md)). It does not cover speech models for calls (see
[voice companion](../voice_companion/README.md)) or image and video generation (see
[media generation](../media_generation/README.md)).

## How it fits

- **Agents** call one port. They are handed a ready execution context: the vendor, the model, the failover plan and
  wrappers for caching and alerting.
- **Settings.** The tier, the vendor, the thinking effort and an optional model pin per agent come from the configuration
  levels: the user, else the account, else the system, else a built-in default. See
  [configuration hierarchy](../configuration_hierarchy/README.md) and the concept page
  [providers and tiers](../../08_concepts/providers_and_tiers.md).
- **Thinking effort scale.** Six levels, from no extra thinking up to the maximum. Each provider gets the level its
  model accepts, and a level a model does not have is lowered to the nearest one it has instead of failing: the top
  level reaches Claude, Grok and the newest OpenAI models as it is, while older OpenAI models and Gemini, which has
  nothing above high, get their own highest level.
- **Billing.** Every call's usage, embeddings included, is booked to whoever triggered it, at the price of the model that
  really served it. See [billing and quota](../billing_and_quota/README.md).
- **Memory, drive, mail, tasks.** Each of them owns its own vectors; this block only produces them. See
  [search by meaning](../../08_concepts/multi_vector_rrf_search.md).
- **Files.** Which file formats a model reads as raw bytes instead of converted text is declared here. See
  [file conversion](../file_conversion/README.md).
- **Alerts.** A vendor that keeps failing is made visible to the owner, because failover would otherwise hide it.

## How it works

**Resolving a context.** For one agent the resolver takes the vendor from the agent's strategy, unless a setting names
another vendor that the agent is allowed to use. A setting naming a vendor the agent may not use is silently ignored, not
an error. Then it takes the tier from the settings, falling back to the agent's default, and then the model from that
vendor's tier map unless a pin is set. A fallback vendor, when the strategy defines one, is resolved at the same time.

**A floor for project work.** A vendor may declare the lowest tier a project may run at, because its smaller models
make no sense for a long, stateful project conversation. OpenAI declares its PERFORMANCE tier: a project setting, a
rotation or a fallback that would land on its small model runs on its PERFORMANCE model instead, and a project is never
offered a tier below the floor. The same tiers outside projects are untouched.

**Where the system prompt goes.** Each vendor sends the agent's instructions where its cache can reuse them. For the
newest OpenAI models that means the first item of the conversation rather than the separate instructions field, which
those models place after the conversation and bill in full on every request; older OpenAI models keep the field.
On those newest models the field becomes the channel for what concerns one turn only (the turn's hints and notes in a
project channel): it is never kept in the history, so the conversation itself holds only what the next turn sends
again, and a project's past turn goes back to the same model exactly as it was sent, which its cache can read whole.

**The strategy table.** One table has an entry per agent type: its default vendor, the vendors it is allowed to run on,
which vendor is its fallback, and sometimes a different tier for the fallback. This is the only place where an agent is
pinned to a vendor. Pinning has two honest reasons: a vendor is the only one that honours the agent's output format, or
measurements showed that only that vendor is good enough. Several memory agents deliberately have no fallback: a cheaper,
wrong answer is worse than a failure.

**Failover.** A single place handles a vendor failure. Only a closed set of transient errors counts: rate limits,
unavailability, network and server errors. A client error such as a bad request never triggers failover. The rule behind
the rest is that one transcript stays on one vendor, because a multi-turn conversation carries vendor-specific state such
as tool identifiers, thinking blocks and cache. So:

1. If the vendor's circuit breaker is open, the call is not even made.
2. A request that already carries tool state is retried on the same vendor and then fails; it never switches.
3. A fresh request fails over once to the strategy's fallback vendor. If that fails too, the call fails.
4. When Smart's run fails because its transcript is tied to the failing vendor (step 2), Smart rotates: it re-runs the
   whole delegation from scratch on the next allowed vendor at the same tier, unless the turn is already long.
5. If Smart still fails, the turn goes to Quick, the smaller always-available responder, and last to a plain apology.

**The circuit breaker.** After enough failures in a rolling window the breaker for that vendor opens, so the system stops
sending traffic to a dead service, and after a cooldown it lets one call test it. When a breaker opens, the owner is alerted
once in a throttled way. The breaker is per process, so each running instance has its own view.

**The next Claude generation.** Every Sonnet and Opus choice is still a 5.5 model; a 5.6 model runs only when a setting or
a rollback lever names it. The Claude adapter is already ready for it. A 5.6 model cannot run without thinking, so a
request for no thinking asks it for the least thinking. It refuses to be forced to call a tool, so it is asked instead.
An answer that came back without matching its required format is thrown away and the same request is sent once more; a
second such answer counts as a vendor failure, and failover takes over.

**Long tool arguments on Claude.** Claude reads its own earlier tool calls back with non-Latin letters in lists and
objects escaped, which costs several times more. A tool may name the arguments that travel to Claude as text instead; the
adapter turns them back into lists, so nothing else sees a difference. The course's record tools do.

**Native formats.** Each model declares which file types it can read directly. When an agent delegates file work, the
declaration of the vendor actually serving it travels with the request, so a fallback vendor declares its own. A file is
passed natively only when its type is declared and it fits within the declared limits; otherwise it is converted to text.

**Embeddings.** One port turns text into vectors. Today one vendor serves it. Stored text and query text are
embedded with different roles on purpose. Batches are done one text at a time, with a concurrency cap and retries per text,
so one failure does not repeat a batch. Usage is counted into the ledger in scope; a call outside any scope lands on a
visible tally of unbilled tokens instead of vanishing.

**Ranking.** One port asks an engine to grade a list of items against one shared input, and the answer is a
distribution over grades per item, not text. Two callers use it: the project
playbook's chain ranking, behind its own switch, and the memory search, which orders what it found. The engine of both is
Google's Decisions API, on one version for both: not a chat model, no tier, a short deadline and no retry. When it is
unavailable the memory search keeps its own order, and the chain ranking turns to a second engine, a
fallback built on the chat-model port over the one Claude adapter, at the cheapest tier with low thinking; it asks the
model for one number per item and turns the numbers into the same kind of distribution. It has its own deadline, and its
answers are judged on their own cutoff. When both fail the result is "nothing ranked", which the caller turns into doing
nothing. Usage is counted into the ledger in scope (the primary input tokens only, the fallback input, output and cache),
and each valid call leaves one record of the exact input and answer.

## Principles and what must never break

- **Agents ask for a tier, never a model.** A tier is not a model: changing a default tier or a tier map changes the model,
  and models differ in what parameters they accept. Check the resolved model against everything the agent sends.
- **One transcript stays on one vendor.** Never replay a conversation with tool state on another vendor.
- **Failover is once; rotation is Smart's; the floor is an apology.** Layers are explicit so a failing vendor degrades the
  answer instead of ending the turn.
- **Some agents must fail rather than degrade.** The memory-quality agents have no fallback by owner decision.
- **A dead vendor must be visible.** Failover keeps users served, so the breaker raises an alert.
- **A fallback success must not reset the breaker.** One lucky call would erase accumulated failures.
- **Silent parameter dropping, not errors.** Each adapter drops parameters a model does not take. No adapter sends sampling
  parameters at all. Claude's gates read a model by family and version, so a newer version gets the newest known
  behaviour instead of an older model's; adding a model still means probing it and reading every gate.
- **A model setting nobody reads is no setting.** Only agent types whose wiring actually reads a setting honour it.
- **One vector space.** Stored and query vectors must come from the same model and dimension, matching the database's
  vector indexes. Changing either changes every vector. Only the drive index stamps its vectors and re-embeds on a change;
  every other owner of vectors needs an explicit re-embed, or old and new are compared silently.
- **An unpriced model bills nothing and says nothing.** A model gets its price row before any tier points at it.
- **A system prompt billed in full on every request is a silent cost.** Before a new model enters a tier map, check
  where the vendor places the instructions relative to its cache, and probe it.
- **Provider quirks are traps for adapter authors, not for readers.** They live next to the adapters, not here.
- **Adding a model or adapter follows the wire-test protocol.** See the how-to for adapters.

## Decisions behind it

- [Transcript integrity](../../04_solution_strategy/decisions/transcript_integrity_one_provider.md) and
  [cross-provider retry](../../04_solution_strategy/decisions/cross_provider_execution_retry.md): why one transcript
  stays on one vendor and how Smart rotates.
- [Provider resilience port](../../04_solution_strategy/decisions/provider_resilience_port.md): the breaker seam.
- [Two-layer provider override](../../04_solution_strategy/decisions/two_layer_provider_override.md) and
  [agent tier default enforcement](../../04_solution_strategy/decisions/agent_tier_default_enforcement.md).
- [Model refresh](../../04_solution_strategy/decisions/model_refresh_2026_10.md): why the current models are what they are.
- [Claude 5.6 ready, not switched](../../04_solution_strategy/decisions/claude_5_6_ready_not_switched.md): why the
  tiers stay on Claude 5.5 while the code handles 5.6.
- [List arguments as text on Claude](../../04_solution_strategy/decisions/claude_list_arguments_as_text.md).
- [No sampling parameters](../../04_solution_strategy/decisions/temperature_removed.md),
  [explicit non-strict tool schemas](../../04_solution_strategy/decisions/delegate_tool_contract_and_strict.md).
- [The second look at the xAI integration](../../04_solution_strategy/decisions/grok_revival_2026_08.md) and
  [its first default agent](../../04_solution_strategy/decisions/html_page_grok_default.md).
- [OpenAI migration RFC](../../10_rfcs/GPT_5_6_MIGRATION_RFC.md).
- [Embedding migration](../../04_solution_strategy/decisions/embedding_model_migration_v1_to_v2.md) and
  [embedding billing](../../04_solution_strategy/decisions/billing_embeddings.md).
- [Typed retry policy](../../04_solution_strategy/decisions/typed_retry_policy.md).
- [External files RFC](../../10_rfcs/EXTERNAL_FILES_RFC.md): native formats.
- [Config override hierarchy RFC](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md).
- How to add or change an adapter: [wire testing](../../how_to/ADAPTER_WIRE_TESTING.md).

## Where to start reading

- `src/services/agent_context_builder.py`: the strategy table and the resolver.
- `src/agents/base_agent.py`: the one place a vendor failure is handled.
- `src/agents/core/smart_response_agent.py`: Smart's provider rotation.
- `src/adapters/in_memory_provider_resilience.py`: the circuit breaker.
- `src/ports/llm_port.py`: what a vendor adapter must be.
- `src/adapters/gemini_embedding_adapter.py`: the embedding adapter.
- `src/adapters/gemini_decision_ranker_adapter.py`: the ranking adapter (Decisions API).
- `src/services/llm_ranker.py`: the fallback ranking engine on the chat-model port.
- `src/adapters/CLAUDE.md`: tier maps, parameter gates and each vendor's traps.
