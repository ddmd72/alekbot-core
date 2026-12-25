# Decision: the unit's plan and a type's reference texts are read from pages, not carried in the project block

**Status:** Built. Replaces [coaching_parts_in_the_project_block.md](coaching_parts_in_the_project_block.md)
**Date:** 2026-12-25
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching/ENGINEERING.md ("In the cached prompt"), docs/05_building_blocks/coaching_learning/ENGINEERING.md
User guide: none — the guide says nothing of how the coach is instructed
**Scope:** `src/services/coaching/prompt_parts.py`, `src/domain/coaching/extension/views.py`,
`src/domain/coaching_types/learning/typical_mistakes.py`, `src/services/coaching_types/learning/fold_writes.py`, the type's
`SKILL.md` and `FOLD.md`, the step texts (`src/skills/smart/coach-*`, `lang-call-review`).

## Context

The plan of the unit under way and Learning's list of the mistakes usual for a first language stood whole in the project
block, on the ground that a model does not open a page for something it does not know it lacks. Against it:

- **It was paid for whether needed or not.** The block is part of the cached prefix, and the prefix is written anew at
  every start after the cache has gone cold, whether the turn needs the texts or not.
- **The copy went stale.** The block is frozen for a generation. A plan saved in the talk, a new level or a first
  language told a minute ago were not in it until the fold, so the summary had to say what the instructions held wrongly,
  and the coach had to trust the one over the other.
- **Standing in the prompt is no sign of being read.** Nothing in the block says at which moment a text is needed; a step
  text can say it at that moment.

The premise was the fault, not the texts: that a page goes unread is cured by saying that it exists and when it is read.

## Decision

- **The block names the pages' root and holds no text of the programme's.** Hook 7 answers with `read_root` alone.
- **The type's page says what exists; the step texts say when it is read.** The summary names the page of the plan in
  force beside the unit. A lesson's text has the plan and the mistakes read before the lesson is planned, unless the talk
  still shows them.
- **Learning's list is a page of the type's** (`client/typical-mistakes.md`), rendered when it is opened from the course's
  own pack copy, the first language and the level of that moment. Which records it holds and how they are grouped is as
  it was. Without a list it says why and what to do.
- **The fold is given the list.** It has no tools and may record an error by the id of a typical mistake it has read, so
  the page's text stands before the places code found, when there are such places. The page's length is
  added uncached to each fold's request.
- **The producers are deleted**, with the notices on an older block, since no type uses them: `prompt_block.py`,
  `Views.prompt`, `NamedThings.addresses`.

## Alternatives

- **Keep the texts in the block and shorten them.** Rejected: a shorter copy is as stale as a long one, and written as often.
- **A flag by which a type chooses block or page.** Rejected: one type exists, and nothing would use the other side.
- **Put the texts under the message.** Rejected: there they are never cached and would be paid for on every turn.
- **Have code read the pages before a lesson.** Rejected: which turn needs them is the coach's judgment.
- **Refuse, or remark on, a write by a coach who has not read the page.** Not built: it would be a mechanism for a failure
  the step texts are there to prevent; it waits for a sign of it.

## Consequences

- A lesson starts with one step of reading; the pages then stay in the talk, in its cached part.
- The fold sees the plan's next line whole, from the summary, and no longer the lines after the next two.
- The line that said which page explains which sort of id is gone; the summary names the pages beside the ids it shows, and
  `client/index.md` lists all.
- **Deferred:** the host can still take keys for the block and names of what it holds (`PromptParts.parts`, `holds`,
  `RunStart.summary_for`, `RequestFrame.block_holds`). They are empty for every type. They sit on Smart's path for all
  projects, so they are taken out in a change of their own.
- Step texts are loaded once and stay in the talk until the fold, so a course under way follows the new ones after its
  next fold.
