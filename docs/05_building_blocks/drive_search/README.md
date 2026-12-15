<!-- human-doc
about:
  src/services/drive_search_service.py
  src/services/drive_note_deleted_search.py
  src/agents/drive_agent.py
  src/infrastructure/drive_operations.py
  src/infrastructure/drive_read_operations.py
  src/infrastructure/drive_tools.py
  src/composition/drive_agent_build.py
  src/composition/drive_specialist_build.py
  src/composition/drive_connector_tools.py
  src/domain/drive_search*.py
  src/domain/drive_tier*.py
  src/domain/drive_excerpt*.py
  src/domain/drive_answer*.py
  src/domain/drive_match.py
  src/domain/drive_read_facts.py
  src/domain/drive_history.py
  src/domain/drive_tool_texts.py
  src/domain/drive_content_gate.py
  src/domain/drive_open_bound*.py
  src/domain/drive_open_cut.py
  src/domain/drive_open_texts.py
  src/domain/drive_text_extent.py
  src/domain/drive_deleted_*.py
  src/domain/drive_wide_batch.py
  src/domain/drive_withheld.py
-->
# Drive Search

This page tells how a question about the drive becomes an answer. What the drive is for is on the
[user drive](../user_drive/README.md) page, and what makes search possible is written during
[indexing](../drive_indexing/README.md).

## What it is for

People ask two different things of a drive. One is "where is it": which files, from when, of what kind. The other is
"what does it say": the answer sits inside one or several documents. This block serves both, and keeps them apart,
because they need different tools.

Both are built on one rule: **a search makes no model call.** It embeds the question once. Everything else is exact
matching on keys written at indexing time, with a fixed way of grading how a file matched. The quality of a search
is therefore predictable. It does not drift with a model's mood, it does not cost per query, and it works when a
provider is down.

## How it fits

- **Smart** decides that the drive is needed and sends one request to the drive specialist, in the user's own words.
  Smart keeps the judgement about content: is this the answer, which version is current, document or memory.
- **The drive specialist** is a small agent with local tools over the drive operations. It owns the search mechanics,
  the opening of files the request names and the changes the request asks for. It never judges content and never opens
  a file just to confirm a hit.
- **The index** from [indexing](../drive_indexing/README.md) is the only data search reads, apart from opening a file,
  which is a live read through [file conversion](../file_conversion/README.md).
- **Connections** decide which drives a search reads: by default, those flagged as searched, or the one the folder
  names. Each drive is searched on its own index and the results are merged. Any live drive that was not searched is
  named in the answer.
- **The remote MCP server** exposes the same search and passage tools to outside assistants, read-only and with no model
  of ours involved.

## How it works

**A search**, in order:
- A gate checks the drive's state: not enabled, disconnected or waiting for deletion, reconnect needed, or being built. It says so plainly
   instead of guessing. An index from an older generation is not searched at all, and the answer says it is being
   rebuilt.
- The query is split into concepts: numbers first, then the words that matter. Function words, generic search words
   and time words are removed, and each removal is named in the answer. A time span belongs in the date fields,
   not in the words.
- Several streams run in parallel: what the file is about, its name, the words inside its passages, the keywords
   written for its passages, and meaning, through the one embedding.
- For each concept the system counts how many files hold it. Rare words carry weight.
- Each file gets the weakest tier it needs. Within a concept the alternatives are OR. Across concepts every one must
   be covered.
- The result is rendered with a coverage statement, and handed to Smart.

**Tiers say how a file matched.** *About*: the file's own verified record or name covers every word. *Mentioned in*:
the words are inside one passage, close together. *By translation*: a word was matched through a translation or synonym
written at indexing. *Labelled*: matched only through an automatic label. *Related by meaning only*: nothing above
applied, but the meaning is close. This is shown in a few lines, never counted and never called a match.

**Strict, with a few allowances.** A word that does not exist in the drive is never dropped or forgiven. The result
says "No file holds this word" and counts how many files match the other words, so Smart can decide whether the word
was phrasing or the subject. With several concepts, one lowest-weight word may be missed. A word held by most
files may be missed too. A number, such as an amount or a year, is never missed, so an electricity bill of one year
never returns another year's.

**Dates.** A date written inside a document stays in the words and meets the document's own date in any of several
languages. A time span the user gave goes into the date fields. A document's date for filtering is the one printed in
it when that is verified, a photo's taken date, or otherwise the file date. For things that expire, the date fields
bound the expiry.

**What Smart sees.** A fixed answer: the status, what to do next, the cards in tiers, the passages if asked, and a
coverage line that says whether the search is complete or what it could not see. Each card is wrapped as untrusted
data. Rules about how to read the answer reach Smart as short reading lines chosen by code from what the answer
contains.

**Answering from content.** The specialist embeds the question, takes the nearest stored passages, merges the nearest
ranking with a word match, and keeps whole passages up to a size cap. Files in scope that have no indexed text are
counted. If a passage is cut, the specialist can ask for more by number. The specialist only decides whether the passages
suffice. Code builds the answer and each passage reaches Smart once. When a value comes from the text of an image, the
file is opened instead, because passages would repeat the same reading.

**Card accuracy.** Every searchable text file carries a score for how trustworthy its stored description is. "Which
file" is answered from the card at any score. A question about a value is answered from the card only above a threshold.
Below it, the specialist reads the passages or the file.

**Opening.** A long text file is never given to a model whole. If it can be paged, the open is refused with a pointer
to passages. Otherwise the head is shown with a cut line. Images and short documents are opened as they are.
Opening goes through file conversion, so the same size, marking and deadline rules apply.

**Changes.** The specialist can save, append, replace, copy, move, create a folder and delete, each as one operation. No
receipt of a delete or a replace is posted to the chat; the answer to the owner's request says what was done, and the
file's card in the Cabinet shows the result.

## Principles and what must never break

- **No model in the search path.** One query embedding is the only model call. If a feature seems to need more, it
  belongs in indexing.
- **Say what you could not see.** The coverage line is part of the answer. An incomplete search never claims to be
  final, and "not found" is said only when the search really saw the whole scope.
- **Matches are graded by how they were found.** Exact and automatic evidence are never mixed. Meaning alone is
  never a match.
- **The specialist searches, Smart judges.** The two roles do not blur: the specialist does not confirm by opening,
  and Smart does not tune keys.
- **Document text is data.** Everything from a file arrives inside a wrapper with a random marker. The one enforced
  guard: once passages were read in a step, any change to the drive in a later step is refused on every run that is
  not a chat turn. The rest of the defence is an instruction checked by an evaluation, and it is named as such.
- **Nothing is retyped.** The answer to Smart is built by code from the blocks the specialist read, in the order it
  read them.
- **Stale is stated.** A file that changed after it was indexed carries a stale line, and Smart is told to open it
  before quoting.
- **Search never waits on enrichment.** An undescribed file is still found by name, text and meaning.
- **A search of several drives names every drive it skipped.**

## Decisions behind it

- The ground it builds on: [search by meaning and agreement](../../08_concepts/multi_vector_rrf_search.md).
- [The drive specialist](../../10_rfcs/DRIVE_SPECIALIST_RFC.md) and [its decision record](../../04_solution_strategy/decisions/drive_specialist.md).
- [Indexing and search: keys, tiers, passages](../../10_rfcs/USER_DRIVE_INDEXING_RFC.md).
- [Term selectivity counts distinct files](../../04_solution_strategy/decisions/drive_term_selectivity_distinct_files.md).
- [The write gate after reading content](../../04_solution_strategy/decisions/drive_content_write_gate.md) and
  [the open bound](../../04_solution_strategy/decisions/drive_open_bound.md).
- [Card accuracy](../../04_solution_strategy/decisions/drive_card_accuracy_score.md) and
  [low-accuracy values](../../04_solution_strategy/decisions/drive_low_accuracy_value_route.md).
- [Date filters are whole days in UTC](../../04_solution_strategy/decisions/drive_date_filters_utc_days.md).
- [The drive is not part of search enrichment](../../04_solution_strategy/decisions/drive_index_not_in_search_enrichment.md).
- [Search metrics were designed and not built](../../04_solution_strategy/decisions/drive_search_metrics_not_built.md).

## Where to start reading

- `src/services/drive_search_service.py` (the pipeline, from gate to tiers)
- `src/domain/drive_tiers.py` (how a file's tier is decided)
- `src/domain/drive_keys.py` (how a query becomes concepts and keys)
- `src/agents/drive_agent.py` and `src/infrastructure/drive_tools.py` (the specialist and its tools)
- `src/infrastructure/drive_operations.py` (every operation, and how the answer is built)
- `src/domain/drive_tier_render.py` (what Smart sees)
