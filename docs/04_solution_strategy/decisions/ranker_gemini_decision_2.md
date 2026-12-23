# The ranker runs on the second version of the Decisions engine

**Date:** 2026-12-23. **Status:** decided by the owner.
Human docs: docs/05_building_blocks/model_providers/README.md
User guide: none — the guide does not name the engine

## Decision

Every caller of `GeminiDecisionRankerAdapter` uses `gemini-decision-2`: the hint cards of project chats
(`ChainRankingService`) and the memory search ranking. The id is one constant (`_MODEL`), so the two callers cannot
drift apart. The port, the request, the grades, the cutoffs and the depth setting are unchanged.

## Why

- The second version costs the same ($0.10 per million input tokens) and answers through the same call.
- The hint cards being prepared for the Learning type were checked on the second version only, offline and outside this
  repository, at the 70% threshold all project cards share: on 60 invented moments with 181 cards, 59 of the 63 judged
  hints that would be shown were true and one was harmful, at about a second a call. The first version has no such check.

## What is not known

The memory search's numbers (`docs/10_rfcs/MEMORY_SEARCH_RANKING_RFC.md`: the measured order and the depth of 80) and
the cutoffs of the project cards (`playbook_pilot_setup.py`) were set on the first version. The second version's probabilities may lie
differently, which would show as more or fewer facts, or hints, passing the same threshold.

## Rejected

- **Only the hint cards on the second version.** Two engines behind one adapter, for a difference nobody has seen.
- **A switch in the environment.** The rollback is the constant; its price row is kept.
