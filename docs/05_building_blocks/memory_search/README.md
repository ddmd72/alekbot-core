<!-- human-doc
about:
  src/services/fact_search_service.py
  src/services/search_enrichment_service.py
  src/services/biographical_context_service.py
  src/services/fact_profile_service.py
  src/services/lelik_persona_service.py
  src/domain/fact_search_*.py
  src/domain/fact_profile*.py
  src/domain/fact_query*.py
  src/domain/fact_domains.py
  src/domain/fact_embedding.py
  src/domain/person_cards.py
  src/domain/confirmed_people.py
  src/domain/place_names.py
  src/domain/profile_*.py
  src/domain/memory_search_*.py
  src/domain/search_moment.py
  src/domain/rrf.py
  src/domain/search.py
  src/domain/deduplication_service.py
  src/agents/memory_search_agent.py
  src/agents/fact_query_slots_agent.py
  src/agents/fact_profiler_agent.py
  src/agents/core/router_agent.py
  src/ports/fact_search_port.py
  src/ports/fact_profiler_port.py
  src/ports/biographical_cache_port.py
  src/ports/search_enrichment_port.py
  src/ports/person_card_repository.py
  src/ports/confirmed_people_repository.py
  src/ports/profile_answer_repository.py
  src/adapters/gemini_embedding_adapter.py
  src/adapters/firestore_person_card_repo.py
  src/adapters/firestore_confirmed_people_repo.py
  src/adapters/firestore_profile_answer_repo.py
  src/composition/memory_search_setup.py
  src/composition/fact_search_setup.py
  src/composition/fact_query_slots_setup.py
  src/composition/fact_profile_setup.py
  src/composition/fact_profiler_runner.py
-->
# Memory search

## What it is for

Facts are only useful if the right ones are in front of the bot at the right moment. Memory search is everything that
brings facts back: the standing baseline in every message, the lookup the system does for each message before the main
agent answers, the search the agent can ask for, and the narrower views given to Lelik and to outside assistants.

The difficulty is that a model can hold only so much, and most facts are irrelevant to most messages. Putting
everything in would be expensive, noisy and slow. Putting nothing in would make the bot forget the owner. Search
resolves this: a small steady core always, and the rest on demand.

## How it fits

- [consolidation](../consolidation/README.md) writes the facts that this block reads, and rebuilds the baseline after
  every run.
- [fact_lifecycle](../fact_lifecycle/README.md) decides when a fact stops being visible. A fact that goes stale leaves
  every reader at once.
- [smart_orchestrator](../smart_orchestrator/README.md) is the consumer. A router decides what to look up while it
  decides which agent answers, and the main agent reads the result.
- [prompts](../prompts/README.md) puts the baseline into the prompt and keeps the part that changes per message apart
  from the part that does not.
- [voice_companion](../voice_companion/README.md): Lelik is given a filtered slice, nothing more.
- [remote_mcp_server](../remote_mcp_server/README.md): an outside assistant that holds the search connector asks the
  same search and gets the same answer format.
- [model_providers](../model_providers/README.md) supplies the embeddings that make search by meaning possible.
- The idea of search by meaning is told in [08_concepts](../../08_concepts/multi_vector_rrf_search.md).

## How it works

### The baseline

The baseline is the facts that go into every message. It is chosen, ordered and stored when memory changes, not when
a message arrives, so reading it costs almost nothing.

Its first part is an identity block: facts that say who the owner is. The profile of each fact says whether it is of
that kind. If room remains, the baseline is filled with the most important facts of all areas, most important first and
newest first within the same importance. Principles, the facts that express how the owner thinks, are carved out of the
same room. Standing directives are collected separately; see [memory](../memory/README.md).

In the prompt, facts appear grouped by the area of life they are about, each with the date it was recorded, under a
note that the conversation history wins when it disagrees. Facts are passed through the same security check as other
untrusted text.

The baseline is rebuilt when a consolidation run ends, when the owner deletes a fact, when a stale fact is hidden, and
when the review rewrites one. If it cannot be read, the agents answer without it, and Lelik refuses to open a call
rather than speak without context. The limits of the baseline are settings of the account, not of the user.

### The prefetch

For every message, as soon as it arrives, a small reading step turns the recent turns into a structured question: what
the message is about, what kinds of fact are wanted, which people, places and dates are involved. A search runs on it in
parallel with the router's decision about which agent should answer. If the router decides no memory is needed, the
search is dropped. What is found, minus what the baseline already holds, is handed to the main agent as facts selected
for this message.

This is the one search per message that every orchestrator turn shares. The main agent's own searches are on top of it.

### The search tool

When the agent wants to look further, it calls the memory search tool with a few short phrases in English, most
important first. No model is involved in the tool itself. Each phrase is read into the same structured question, then
the search scores and combines the results. The answer lists, per phrase, how many facts were found, and per fact a
line saying which phrases found it, its area, when it applies and when it was recorded, followed by the text and any
context. If nothing matches, it says so. The outside connector and the main agent share one formatter, so both read the
same thing.

### How the search ranks

A query is first embedded, then candidates are gathered in two ways: the nearest facts by meaning, and the facts that
share a label with the query: area of life, kind, place, person, time. One score, tuned on examples, orders the
candidates. Near-duplicates are folded and the list is cut. When several phrases were given, their lists are merged,
with more weight for the earlier phrases and a bonus for a fact that several phrases found. A snapshot of the
account's facts is reused while the baseline is unchanged, so repeated searches are cheap.

The last stage orders the result for the moment the search serves. The phrases are a model's short summary of the
need, so a fact worded past them can land low or below the cut. Each of the three searches therefore says what it
serves: the prefetch passes the owner's message and the conversation before it, the search tool passes the need the
main agent wrote with the owner's message, and an outside assistant must state the user's question or task in one
sentence. The search then keeps more candidates, a ranking model grades each one (a direct answer, on the subject the
moment implies, or off it), and the result is the answers first, then the facts on the subject. How sure the model must
be that a fact is on the subject before it stays is one setting, at every level, that the owner moves in the Cabinet's
administration area. The ranking only orders and trims what the search found; a slow or unavailable ranker returns
the search's own order, and a run of such failures raises an alert.

An older engine, which searches several kinds of embedding at once and combines the rankings by reciprocal rank
fusion, is still used by exactly one caller: the consolidator, which needs to see near-duplicates in order to merge
them.

### The fact profile

Retrieval by meaning alone is blunt. So each fact also carries a profile: which area of life it is about, a few label
words, the time points, places and people it names, what kind of fact it is, whether it says who the owner is, and
how sensitive it is. A model writes the profile, one fact at a time, after consolidation and under the same lease, only
for facts that lack one or whose inputs changed. A failure leaves the fact unprofiled, so it is not found by label but
is still found by meaning. Repeated failures on the same content stop the attempts until the content changes.

When the profile is unsure about a place, a person or a date, the system asks the owner through the review's question
channel; see [fact_lifecycle](../fact_lifecycle/README.md). The owner's answer is applied by code, and the facts that
name that point are re-derived without a model call. The owner's list of confirmed people keeps the profile from
confusing different people who share a name.

### People cards

From the profiles, code builds a card for each person who appears in enough facts. Cards are built without a model.
Search uses them to find a person named by another spelling or by relation, and the weekly digest lists them. They are
never facts and never enter a prompt.

### Who sees what

- The main agents see the baseline, the prefetch and the search tool.
- Lelik sees only facts whose area is open to voice and whose sensitivity is ordinary. A fact missing either mark never
  reaches a call. He gets no standing directives. Anything else he must ask the main agent for.
- An outside assistant sees search results only. Its description tells it that what memory returns is already in
  memory and must not be sent back into it, so that memory does not confirm itself.
- The Cabinet lets the owner browse by area and by state, see recently closed facts, and delete.

## Principles and what must never break

- **A fact is visible if and only if its state is current.** Every reader applies the same filter. A hidden fact must
  disappear from the baseline, the prefetch and the search together.
- **Search is scoped to the account.** A hit from another account is never possible.
- **The baseline is built at write time.** A message never waits for it.
- **Read failures degrade, they do not block.** The one exception is Lelik, who refuses to speak blind.
- **What memory returns is never sent back into memory.** An echo would turn into a fact.
- **Profiles are optional.** Search works without them, only less precisely. Nothing may fail because a fact has none.
- **Voice is filtered by sensitivity.** Anything not clearly ordinary stays out of a call.
- **The ranking never costs a search.** When it fails or is late, the search's own result is returned unchanged.

## Decisions behind it

- [FACT_PROFILE_RFC](../../10_rfcs/FACT_PROFILE_RFC.md): the profile and the scored search.
- [FACT_SEARCH_LIST_MODE_RFC](../../10_rfcs/FACT_SEARCH_LIST_MODE_RFC.md)
- [MEMORY_SEARCH_RANKING_RFC](../../10_rfcs/MEMORY_SEARCH_RANKING_RFC.md): the search ordered for its moment.
- [router_prefetch_once_per_message](../../04_solution_strategy/decisions/router_prefetch_once_per_message.md)
- [smart_deduplication_keep_duplicate_over_lost_detail](../../04_solution_strategy/decisions/smart_deduplication_keep_duplicate_over_lost_detail.md)
- [profile_question_free_replies](../../04_solution_strategy/decisions/profile_question_free_replies.md)
- [CONFIG_OVERRIDE_HIERARCHY_RFC](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): where the baseline limits and the
  voice areas are set.
- The full technical map: [ENGINEERING.md](../memory/ENGINEERING.md).

## Where to start reading

- `src/services/biographical_context_service.py`: choosing and storing the baseline.
- `src/services/fact_search_service.py`: the scored search and its ranking stage.
- `src/domain/memory_search_ranking.py` and `src/domain/search_moment.py`: what the ranker reads and how its answer
  orders the result.
- `src/agents/memory_search_agent.py` and `src/domain/memory_search_format.py`: the search tool and its answer.
- `src/agents/core/router_agent.py`: the prefetch.
- `src/services/fact_profile_service.py` and `src/domain/fact_domains.py`: the profile and the areas of life.
- `src/services/lelik_persona_service.py`: Lelik's slice.
