# The ranker runs on the second version of the Decisions engine

**Date:** 2026-12-23. **Status:** decided by the owner.

## Decision

Every caller of `GeminiDecisionRankerAdapter` uses `gemini-decision-2`: the hint cards of project chats
(`ChainRankingService`) and the memory search ranking. The id is one constant (`_MODEL`), so the two callers cannot
drift apart. The port, the request, the grades, the cutoffs and the depth setting are unchanged.

## Why

- The second version costs the same ($0.10 per million input tokens) and answers through the same call.
- The hint cards for the Learning type and their 70% threshold were checked on the second version only: on 60 invented
  moments with 181 cards, 59 of the 63 judged hints that would be shown were true and one was harmful, at about a
  second a call. Running the first version live would mean running an engine those numbers do not describe.

## What is not known

The memory search's numbers (`docs/10_rfcs/MEMORY_SEARCH_RANKING_RFC.md`: the measured order and the depth of 80) and
the general project cards' cutoffs were set on the first version. The second version's probabilities may lie
differently, which would show as more or fewer facts, or hints, passing the same threshold.

## Rejected

- **Only the hint cards on the second version.** Two engines behind one adapter, for a difference nobody has seen.
- **A switch in the environment.** The rollback is the constant; its price row is kept.
