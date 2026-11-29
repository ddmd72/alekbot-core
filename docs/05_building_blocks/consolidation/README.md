<!-- human-doc
about:
  src/services/consolidation_service.py
  src/services/consolidation_window_resolver.py
  src/services/overflow_routing_service.py
  src/services/owner_timezone_resolver.py
  src/domain/consolidation*.py
  src/domain/memory_write_lease.py
  src/domain/fact_update*.py
  src/domain/fact_write_context.py
  src/domain/fact_expiry.py
  src/domain/pass_actor.py
  src/domain/new_fact_attributes.py
  src/domain/lease.py
  src/agents/consolidation_agent.py
  src/adapters/fact_management_adapter.py
  src/adapters/firestore_consolidation_queue.py
  src/adapters/firestore_memory_write_lease.py
  src/adapters/firestore_session_store.py
  src/ports/consolidation_queue.py
  src/ports/memory_write_lease.py
  src/ports/fact_management_port.py
  src/composition/consolidation_model_setup.py
  src/composition/memory_setup.py
  src/composition/session_routing_setup.py
-->
# Consolidation

## What it is for

Consolidation is the process that turns conversation into facts. It runs in the background, after the fact, and it is
the only regular writer of memory. Everything the bot learns about the owner from ordinary chat passes through it.

It is a separate step for a reason. Deciding what is worth remembering takes care: reading a stretch of conversation,
checking what is already known, deciding whether something is new, a correction, a repeat or noise. Doing that inside
the answer to a message would slow every reply and tempt the bot to remember its own guesses. Done later, over a
batch, by a model that has only this job, it is calmer and more accurate.

What it is not: it does not decide how facts are found (see [memory_search](../memory_search/README.md)), and it does
not decide what happens to a fact whose time has passed (see [fact_lifecycle](../fact_lifecycle/README.md)). It does
not run for companion channels either, which have their own extraction.

## How it fits

- [conversation_sessions](../conversation_sessions/README.md) keeps each channel's recent history and decides when it
  has grown too long. Consolidation receives what overflows from there.
- [background_work](../background_work/README.md) provides the task queue and the schedulers that run consolidation
  one batch at a time and sweep up what failed.
- [memory](../memory/README.md) is the umbrella: what a fact is and the rules about who may write one.
- [fact_lifecycle](../fact_lifecycle/README.md) shares the same per-account lease, so the review of stale facts and
  consolidation never write at the same time.
- [email](../email/README.md) supplies indexed mail for the last pass of a run.
- [prompts](../prompts/README.md) holds the instructions the consolidator reads. They are stored data, not code.
- [model_providers](../model_providers/README.md) decides which model does the work, and why there is no fallback.
- [companion_agents](../companion_agents/README.md) receive the overflow of channels bound to a companion.

## How it works

### From a message to a batch

Every message and reply is appended to the channel's history. When the history passes a threshold, the oldest messages
are cut into a batch, repeatedly, until the rest fits. Nothing is time-driven: a channel that never grows past the
threshold is never consolidated on its own, and the owner has a manual command in chat to force it.

The batch is stored in a queue before it leaves the history, so a failure in between loses nothing. A batch is
identified by its content, and the queue stores a batch only if it does not already hold it, so handing the same
messages over twice is harmless. The boundaries of each batch are recorded when it is formed, so changing the window
later does not cut a repeated hand-off differently from the first one.

What the consolidator will read is prepared at this point. The owner's words are kept in full. The bot's replies are
reduced to the short summary the bot wrote for its own history, never the long reply with its web results, because a
long reply is full of material that is not the owner's. The consolidator's instructions add a second guard, against the
echo trap: when the bot recalls a fact and the owner merely agrees, that agreement must not become a second copy of the
fact.

### One batch per task

A background task consolidates exactly one batch and, if more remain, queues the next task at once. The reason is the
platform: once a response has been sent, the server throttles its processor, so one request cannot be trusted to finish
a long chain. Each batch gets its own request, and an hourly sweep catches any account left with unfinished batches.

### The lease

Before it does anything, the task takes a lease on the account. Only one writer per account may run: the consolidation
of two users of one account, two tasks of one user, the manual command and the review of stale facts all queue behind
one another. Two runs at once would search, decide and write on stale views of each other and produce duplicates or
contradictory decisions. The precondition on each individual write protects against clobbering, but not against two
models making overlapping choices, so the system serialises them.

A task that finds the lease taken does not fail and does not spin. If the user has an unfinished batch, it queues
itself to try again later, and several losers share one retry. A run that died leaves its batch marked as being
processed. The next run under the lease notices that it is too old to be alive, counts the lost attempt and puts it back
in the queue. A batch that kills its worker every time therefore ends as failed instead of looping forever.

Nothing checks the lease before each individual write. The run is bounded by its own timeout instead, which is shorter
than the lease. A new kind of writer must therefore either take the lease or work in single-document steps that guard
themselves.

### A run

The consolidator is one model with a small set of tools and several passes, each with its own instruction.

1. **Conversation to facts.** The model lists what in the conversation could be a fact, decides for each whether it is a
   standing directive and how long it is expected to hold, then searches existing memory once per candidate. Only then
   does it decide: create a new fact, update an existing one, merge several, or discard. Discarding is the answer to
   questions, chitchat, logistics, file operations, assistant statements the owner did not confirm, and anything
   already known. Code does not catch near-duplicates; the model is told to search first and discard. A fact that is
   too long is split into smaller facts, and the old one is marked as replaced by them. An owner's correction is
   recorded as new information, not as a repeat.
2. **Cluster review.** Only if the first pass wrote something. For each written fact the neighbouring facts are
   gathered, and the model tidies the cluster: merges repeats, splits compounds, fixes contradictions. It sees no
   conversation.
3. **Directive review.** On every run, even when nothing was written. The whole standing rulebook is reviewed and kept
   short; see the standing directives section of [memory](../memory/README.md).
4. **Mail.** Only after the earlier passes succeeded, and on a best-effort basis: if time is short or this pass fails,
   the batch still counts as done and the mails wait for the next run. The pass reads small summary cards of indexed
   mail, not raw mail, and it can never create a directive.

Every write goes through one gate that checks it completely before storing anything: the values must be valid, the
expiry must be sensible, and a refused call leaves nothing behind. Expiry deserves a note. For each fact the model only
decides which of three things it is: a fact with an end date, a fact to look at again if the owner does not repeat it,
or something that stays. Code turns this into dates. A decision that would make the fact stale the moment it is
written is refused, and the model has to discard it or rewrite it as history.

The date a fact was last stated is code's business too. It is clamped into the time span of the batch, so a model
cannot claim the owner said something after the conversation ended.

### After a run

When the passes are done, the baseline is rebuilt so that the next message already sees the new facts, the batch is
deleted from the queue, and, still under the lease, the retrieval profiles of the account's facts are brought up to
date (see [memory_search](../memory_search/README.md)). A run that failed after it had written something rebuilds the
baseline too, because rebuilding a cache is not a write.

### When things go wrong

A failed run retries the whole batch a limited number of times, and a failed batch is revived by the hourly sweep a
limited number of times more. After that it stays failed with its messages intact, and an error is logged for the
operator. A pass that runs out of turns without a final report raises an alert, and its writes so far stand. There is
one deliberately lossy case: if the hand-off from a session fails every time and the history keeps growing, the oldest
messages are eventually cut without being handed over, and a loud error is logged.

## Principles and what must never break

- **One writer per account.** Without it the model's decisions overlap. The lease is the guarantee.
- **The account comes from the profile only.** Never from the user id. A wrong guess would put personal facts under
  another key. A user without a profile cannot be consolidated, and that is a failure, not a fallback.
- **A model never moves to another provider for writes.** An outage fails the pass and the batch waits.
- **Bounded failure.** Every retry has a ceiling, and nothing may loop forever on a broken batch, including one that
  keeps killing its worker. A broken batch that is still waiting must not chain the next task, or the chain would spin
  at once and forever.
- **The bot's long replies are never read as facts.** Only the owner's words and the bot's own short summaries.
- **When unsure, keep.** Keeping a duplicate is preferred to losing a detail that a merge might have dropped.
- **A refused write writes nothing.** All checks come before any embedding or storage.
- **Only the system marks a fact stale.** The model is refused that state everywhere.
- **The prompts are stored data.** What the consolidator is told is changed by uploading prompt text, with tests that tie
  the vocabulary of the prompts to the code.

## Decisions behind it

- [consolidation_one_batch_per_task](../../04_solution_strategy/decisions/consolidation_one_batch_per_task.md)
- [consolidation_failed_batch_bounded](../../04_solution_strategy/decisions/consolidation_failed_batch_bounded.md)
- [fact_versions_one_writer](../../04_solution_strategy/decisions/fact_versions_one_writer.md)
- [consolidation_provider_model_eval](../../04_solution_strategy/decisions/consolidation_provider_model_eval.md) and
  [the adaptive-thinking stall](../../04_solution_strategy/decisions/sonnet55_adaptive_thinking_stall.md): which
  model consolidates and why.
- [smart_deduplication_keep_duplicate_over_lost_detail](../../04_solution_strategy/decisions/smart_deduplication_keep_duplicate_over_lost_detail.md)
- [fact_s1_defects](../../04_solution_strategy/decisions/fact_s1_defects.md)
- RFCs: [DELIBERATE_FACT_MANAGEMENT_RFC](../../10_rfcs/DELIBERATE_FACT_MANAGEMENT_RFC.md) and
  [CLUSTER_REVIEW_RFC](../../10_rfcs/CLUSTER_REVIEW_RFC.md).
- The full technical map: [ENGINEERING.md](../memory/ENGINEERING.md).

## Where to start reading

- `src/services/consolidation_service.py`: the lease, the queue and the one-batch task.
- `src/agents/consolidation_agent.py`: the passes and the tool loop.
- `src/adapters/fact_management_adapter.py`: the gate every write goes through.
- `src/services/overflow_routing_service.py` and `src/adapters/firestore_session_store.py`: from history to batch.
- `src/domain/pass_actor.py`: which rules apply to which pass.
- `prompts_snapshot/tokens/system/`: the consolidator's instructions.
