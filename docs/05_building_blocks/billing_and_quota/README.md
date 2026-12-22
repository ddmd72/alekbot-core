<!-- human-doc
about:
  src/domain/billing.py
  src/services/cost_calculator.py
  src/services/billing_daily_summary_task.py
  src/ports/quota_service.py
  src/adapters/firestore_quota_service.py
  src/adapters/firestore_account_repo.py
  src/agents/infrastructure/billing_agent.py
  src/utils/billed_scope.py
  src/composition/operations_setup.py
  scripts/billing/
  scripts/validation/check_pricing.py
  scripts/validation/price_consensus.py
-->
# Billing and Quota

## What it is for

This block answers one question: what did each billed call cost, and on whose account does it land. It prices the usage of
every model the system calls, collects it into a ledger for one unit of work, adds it to the account's counters, and tells
the operations channel when a day's spend crosses the account's limit. It also holds the audit that keeps the price table
honest.

The point is visibility, not control. The owner decided that cost should be known, never enforced by the system: the
daily limit is advisory. Crossing it posts one alert and refuses nothing. The reasoning is a plain risk comparison: a
counter that is wrong must never switch the assistant off, and that is a worse failure than an overspent day. Cost
optimisation happens elsewhere, by choosing tiers sensibly, see [model providers](../model_providers/README.md).

What it is not. It is not a cap and not a historical source. Older counter values carry earlier accounting mistakes that
were left as they were. For the actual token cost of recent LLM calls, the prompt log is the better source, see
[observability](../observability/README.md). That log holds LLM calls only, so image and video spend does not appear in it.

## How it fits

- **Agents.** Each agent execution gets its own ledger when it starts and writes it once when it ends. See
  [specialist agents](../specialist_agents/README.md).
- **Model providers.** Adapters report usage in a shared shape, and the price of the model that really served a turn is
  used, including after a failover. See [model providers](../model_providers/README.md).
- **Work outside agents.** Indexers, embeddings, web routes, tool calls and notes open their own scope so their usage is
  billed to the right account.
- **Paths that price their own spend.** Image and video generation, voice calls, transcription batches and the deep
  research job know their own costs and book them directly. See [media generation](../media_generation/README.md),
  [voice companion](../voice_companion/README.md) and [deep research](../deep_research/README.md).
- **Alerts and the daily summary.** The ops channel gets the day's crossing and a daily summary of usage per account, sent
  through a scheduled background task. See [background work](../background_work/README.md).
- **Accounts.** The counters live on the account, the tenant unit. See
  [multi-tenancy](../../08_concepts/multi_tenancy.md).

## How it works

**Pricing a call.** A price is a rate per model for four kinds of usage that never overlap: fresh input, output, input read
from a cache and input written to a cache. Adapters must report these as separate parts, however their vendor reports
them; one vendor counts written tokens inside its input total, so its adapter subtracts them first. All prices are kept in
one place in the domain, and nowhere else.

**One execution.** When an agent starts working on a request, a fresh ledger opens for that execution only. Every model
turn adds its usage under the name of the model that served it. When the execution ends, the ledger is written once: the
total cost, with each model's part at its own rate, and the total tokens. The write is awaited, never left running in the
background, because the host throttles work after a response is sent, and it swallows its own errors: a failed write loses
that call's usage rather than breaking the answer.

**Models that embed or rank.** The embedding model and the Decisions API ranking model are priced on input tokens only (no
output, no cache legs) and booked on the same ledger as the LLMs. They are not "the model that ran the turn": the labels
built from a ledger's legs (a turn's model name in logs and alerts) leave them out, so a turn that only ranked and
embedded names no model.

**Work outside an agent.** A scope opens a ledger around a natural unit such as an indexing tick, an email page or a web
request. It books usage per model when the block ends, even on error. If no scope is open, embedding usage goes to a
visible process tally of unbilled tokens, so the gap is seen and not lost.

**The counters and the alert.** The account keeps total, daily and monthly counters; days and months are UTC and rotate on
the first write of a new period, keeping a snapshot of the one that ended. Readers use the stamps, so an idle yesterday
reads as nothing. The increment is lock-free so that concurrent executions do not abort each other and lose usage, and
the alert fires exactly once, on the crossing, never again for a day already over.

**A project's own record.** Beside the account's counters, an execution that is a project's work (a turn in a project
channel with every specialist it calls, the project's fold, its cache pings, the check of a coaching plan) also adds its cost to that project's spend
record, per day and per kind of work, with the same lock-free increments. Which project and kind is decided once, by the
outermost execution, and inherited by everything under it, so each execution still counts once. A failed write there is
logged and lost, never touching the account's record. It only feeds the project's status; it limits nothing. Details:
[project channels](../project_channels/ENGINEERING.md) § 11.

**The price audit.** A command compares the price table with the live model list and with two public catalogs, and writes
a report. A dated, announced price change outranks the catalogs, because they lag announcements by days. A promotion's
final price is held in the table while it lasts, so spend reads slightly high rather than low.

## Principles and what must never break

- **Cost is visible and never gating.** No counter, however wrong, may refuse a request.
- **Accumulate per execution, never per agent instance.** An agent instance serves many concurrent executions; counters on
  the instance would mix unrelated work.
- **The price belongs to the model that ran the turn.** An execution may use several models; one default price cannot
  express that.
- **Never under-report.** Where a price is uncertain, the table holds the higher or final figure.
- **An unknown model costs nothing, silently.** So a price row must exist before any tier points at the model.
- **Every usage write goes through the quota service.** Writing counters directly increments them but never announces the
  day's crossing.
- **Cost is not tokens.** A per-second voice leg is priced but kept out of the token counter.
- **Usage shapes differ by vendor, so adapters normalise them.** Counters from one vendor are running totals; adapters
  report only the increment.
- **Never write a price into documentation.** The table moves.
- **Known gaps are stated, not hidden.** Long-prompt price tiers are not modelled, speech-to-text of chat voice messages is
  deliberately not billed (an audio file opened in chat is), and silence between the last reply and a hang-up is not counted.
- **A batched billing path exists but no production code feeds it.** New spend does not go through it.

## Decisions behind it

- [Per-execution ledger and the advisory alert](../../04_solution_strategy/decisions/billing_execution_scoped_ledger.md).
- [Per-model pricing](../../04_solution_strategy/decisions/billing_per_model_pricing.md).
- [Cache writes and voice seconds](../../04_solution_strategy/decisions/billing_cache_write_and_voice_seconds.md).
- [Embeddings](../../04_solution_strategy/decisions/billing_embeddings.md).
- [Lock-free increment](../../04_solution_strategy/decisions/billing_usage_increment_lock_free.md).
- [Transcription not billed](../../04_solution_strategy/decisions/transcription_cost_not_billed.md).
- The audit and the schedule: [price refresh](../../04_solution_strategy/decisions/price_refresh_2026_10.md),
  [a provider price cut](../../04_solution_strategy/decisions/openai_gpt56_price_cut.md),
  [a promotion made permanent](../../04_solution_strategy/decisions/claude_sonnet_5_intro_pricing_made_permanent.md).
- The daily summary task is in the [schedulers procedure](../../07_deployment/SCHEDULERS.md).

## Where to start reading

- `src/domain/billing.py`: the price rule, the ledger and how a unit of work gets one.
- `src/agents/base_agent.py`: where an execution becomes a write.
- `src/utils/billed_scope.py`: the same for work outside an agent.
- `src/adapters/firestore_quota_service.py`: the write and the alert.
- `src/adapters/firestore_account_repo.py`: the counters.
- `scripts/validation/price_consensus.py`: the audit's override data.
