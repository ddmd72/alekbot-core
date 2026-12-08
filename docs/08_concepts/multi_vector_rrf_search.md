<!-- human-doc
about:
  src/domain/rrf.py
  src/domain/deduplication_service.py
  src/domain/fact_search_rank.py
  src/services/search_enrichment_service.py
  src/services/fact_search_service.py
-->
# Search by meaning and agreement

How the system finds what the owner means rather than what he typed, and how it decides that two things it found are
really the same. Memory search uses these ideas most (see
[memory search](../05_building_blocks/memory_search/README.md)); the task list, the mail index and
the drive build on the same ground.

## Search by meaning

A model can turn a piece of text into a list of numbers, a vector, such that texts with similar meaning land close
together. Storing a vector beside each fact, task or card lets the system find "the trip to the coast" when the owner
asks about "that holiday by the sea", although the two share no word.

This only works if both sides are measured with the same ruler. Stored texts and questions must be turned into vectors
by the same model, with the same size, or their distances mean nothing. That is why a change of the embedding model is
a migration of every stored vector, and never a quiet swap.

Meaning is powerful and blunt. It finds the right neighbourhood, not the right house. So search by meaning is never
used alone where precision matters: memory adds labels that a model wrote for each fact (the area of life, the people,
places and times it names), and the drive adds exact keys, reporting a match found only by meaning as exactly that and
never as a proven match.

## Several representations, one answer

One question against one vector loses information. A short domain noun matches a fact's labels better than its prose; a
narrative phrase matches the text; a date or an identifier matches the structured part. So a fact is described in more
than one way, and a search asks in more than one way: a few keywords, a phrase, an alternative phrasing, each sent to the
representations that suit it. The lists that come back must then be merged into one.

## Ranks, not scores

The obvious way to merge is by score, and it is wrong. A similarity of a given value means something different for
each question: one query's best match may score lower than another query's tenth. Taking the maximum lets one lucky
list win; adding scores is unbounded and still depends on the question; weighting them would need tuning per kind of
question.

A rank, in contrast, is comparable everywhere: first is always "best in this list". Reciprocal rank fusion scores an
item by adding up a small amount for each list it appears in, more for a higher place. Two consequences are the point:

- **Agreement wins.** An item that several representations place near the top beats an item that one list places first
  and the others ignore. What several views agree on is more likely what was meant.
- **The top matters, but gently.** The gap between first and tenth place is small, so appearing in more lists
  outweighs one better position.

The main memory search takes a different road. It orders the candidates of each phrase by one score tuned on
examples, and before it merges several phrases it makes each phrase's scores relative to that phrase's own cut line, so
that no phrase wins just because its scores run high. A fact that several phrases found counts by its best phrase: a
bonus for being found more than once is provided for, but gives nothing until there are examples to tune it on. Rank
fusion itself serves the consolidator's own search and the companion's records.

## Ordered for the moment

Every score above compares a fact with the search phrases, and the phrases are a model's short summary of what is
needed. A fact worded past them lands low or below the cut, although it answers the question. So the memory search has
one more, last stage after the fusion: when the caller says what moment the search serves (the owner's message and the
conversation before it, or the need the asking assistant wrote), it keeps more candidates than it would show, a ranking
model grades each one for that moment (a direct answer, on the subject the moment implies, or off it), and the result is
the answers first, then the facts on the subject. How sure the model must be that a fact is on the subject before it
stays is one setting the owner can move. The ranker only orders and trims what the search found; when it is slow or
unavailable the search's own order is returned unchanged. See
[the memory search ranking RFC](../10_rfcs/MEMORY_SEARCH_RANKING_RFC.md).

## Keep a near-duplicate rather than lose a detail

Two facts can be almost identical in meaning and still say different things: the same appointment on another day, the
same plan with a new amount, the same statement with a place added. Facts written by a model are phrased very
consistently, so a high similarity alone says little. Merging too eagerly would quietly throw away exactly the details
that make memory useful.

So the rule is: **better to keep a near-duplicate than to lose information.** Two facts count as the same only when
they are very close in meaning, and:

- **numbers outrank similarity.** If the numbers in the two texts differ, they are different facts, however alike
  they read. The numbers are compared after sorting, so their order in the sentence does not matter.
- **more detail is kept.** At a moderate similarity, a clearly longer new text is taken as the more detailed one and
  kept beside the old.

The rule is honest about its limits. Because numbers are compared after sorting, a change of direction between the same
two values is not seen; a sign or a unit is not read. That is accepted, because a change of value is the case that
matters, and fact versions keep the history anyway (see [the memory model](memory_model.md)).

## Where deduplication is switched off

The search that serves a reader, such as the bot's prefetch, its own search tool or an outside assistant, folds
near-duplicates so the reader gets a clean list. The consolidator's search does not. Its job is to find scattered,
overlapping facts and merge them, and a filtered list would hide exactly the facts it exists to merge. It decides
duplicates itself, after seeing them side by side. No write path filters duplicates in code; the model decides there.

## What must never break

- **One vector space.** Stored and query vectors come from the same model and size, or are migrated together.
- **Meaning is a candidate, not a proof.** Where precision matters, labels or exact keys carry the match.
- **Merge by rank or by relative score, never by raw score.**
- **Where lists are fused by rank, agreement across them is rewarded.**
- **When in doubt, keep both facts.** Numbers and detail outrank similarity.
- **The consolidator sees duplicates.** Deduplication is for readers, not for the writer.
- **The ranking never costs a search.** A failed or late ranking returns the search's own order.

## Decisions behind it

- [Number-aware deduplication: keep a duplicate rather than lose detail](../04_solution_strategy/decisions/smart_deduplication_keep_duplicate_over_lost_detail.md).
- [The fact profile RFC](../10_rfcs/FACT_PROFILE_RFC.md): labels per fact and the scored search.
- [Router prefetch once per message](../04_solution_strategy/decisions/router_prefetch_once_per_message.md).
- [Embedding model migration](../04_solution_strategy/decisions/embedding_model_migration_v1_to_v2.md): why a new model
  means new vectors everywhere.
- Reciprocal rank fusion: Cormack, Clarke and Büttcher, SIGIR 2009.

## Where to start reading

- `src/domain/rrf.py`: reciprocal rank fusion.
- `src/domain/deduplication_service.py`: the number-aware duplicate rule.
- `src/domain/fact_search_rank.py`: the scored search and how several phrases are fused.
- `src/services/fact_search_service.py`: memory search as readers use it.
- `src/services/search_enrichment_service.py`: the several-representation search the consolidator uses.
