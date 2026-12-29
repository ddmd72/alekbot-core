# Decision: the fold runs passes over the warm cache, then cuts

**Status:** Built. Supersedes the "Amendment (2026-12-27)" of [fold_writes_type_records.md](fold_writes_type_records.md): the
separate reading after the fold, its task, its mark and its switch are gone
**Date:** 2026-12-29
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 4), docs/05_building_blocks/coaching/ENGINEERING.md ("A talk gone over once more"), docs/05_building_blocks/coaching_learning/ENGINEERING.md
User guide: none — nothing the owner operates changes
**Scope:** `src/domain/project_fold_pass.py`, `src/services/project_fold_passes.py`, `src/services/project_fold_task.py`,
`src/agents/project_fold_agent.py`, `src/composition/coaching_engine_setup.py` (`coaching_fold_passes`),
`src/services/coaching/talk_pass.py` (the pass `lesson_marks`), Learning's half (`talk_brick_texts.py`, `brick_answer.py`).

## Context

A finished sitting of a course was read once more for the forms and phrases it showed. That reading was a task of its own: it
ran after the cut, on a prompt of its own, so nothing of it came from the cache. The folded turns had to be kept for it past the
cut, two days at most, and that took a mark, a queue, retries over hours, a sweep in the hourly tick and somebody to delete the
turns. Yet at the fold the whole session stands in the provider's cache and its turns are still stored.

One list of all the forms also reads worse than several short ones: a long list invites a model to pass some over. So several requests
are needed, and they are affordable only on a warm cache.

## Decision

- **The fold is a service that works over the warm cache and then cuts.** Its own answer comes first and is the opening step, no
  pass: it says which turns leave. Then come the passes, in the order of a list, then the archive and the cut.
- **A pass** (`FoldPass`) says what to ask, how an answer is read and where it is written. The runner knows nothing else of it: one
  more pass is one more entry of the list. Which passes a project type has, and in what order, its
  policy says by name (`gardener` in the type's `template.yaml`, [project_type_policy.md](project_type_policy.md)); a name no pass has stops the start.
- **A request is the session's cached prefix and one message.** It is not told the fold's own answer, so the requests of a pass go
  out side by side. The model is the project's own, and no other serves it: another one has no cache of this session.
- **An answer is paid for once.** The requests of a pass are stored with the pending fold before they are asked, and each answer as
  it comes. A delivery after a crash asks only what has no answer. After a part of a pass is written the records no longer
  tell what had been asked, so the requests cannot be made again from them.
- **Written once** by the rule the fold's own items have: the writer finds what is on record already.
- **A pass is never worth a fold.** A request without an answer, a pass that raises or takes longer than two minutes over its
  own work, and a pass there is no time left for are logged, and the cut follows. What went unread is not read later: the next fold
  names what is still without a label, and a request that failed costs its own part of the list alone.
- **After the cut the type is told of it** (hook 10, `after_cut`, 15 seconds at most): a plan that waited for the talk to be read is then asked for.
- **What the pass of Learning asks ships with the code** (`talk_brick_texts.py`), not as a prompt token. A form is marked whole only
  when each of its corners has the learner's words, one wording is evidence once, and a small word's mistake leaves the verb form right.
- **No switch** (the owner's word). Lessons and assessment meetings are read, and a sent call is read before its review.

One writer of how a form or a phrase stands in writing, and what the fold leaves to it (`fold_gaps.ToRead`), stay as decided before.
So does a plan resting on an assessment alone: no plan waits for a lesson.

## Alternatives rejected

- **The reading as a task of its own** (what stood before): a cold prompt and the machinery above, for a text that was at hand.
- **One request that answers the fold and the list together.** The widest list reads worst, and a bad mark would fail the fold.
- **No stored requests.** A process that died between two answers would pay for all of them again.
- **A pass that holds the cut until it succeeds.** The session would grow and leave the cache, and the fold with it.
- **A registry of passes, dependencies between them, settings of each.** Nothing needs them; an ordered list of names does.

## Consequences

- A fold of a course takes longer by its slowest request, inside the same budget. With less than one call's time left a pass asks nothing.
- An answer in flight when the process dies is lost and asked for again. Two deliveries that apply one stored fold at the same moment
  may both ask a request; what they write is written once.
- A store that fails while a pass writes costs those items. No second reading comes; an ERROR names it.
- A process that dies between the cut and `after_cut` leaves the plan to the next chat's end or the day task.
- **At the deploy:** no fold's turns may still wait for the old reading, since nothing reads or deletes them afterwards. Before it, and once
  after it, look for a `coaching_current/_talk_read` with numbers in `waiting`. A task `coaching_talk_read` still queued is
  answered 400 and retries out. The name `_talk_read` stays reserved. The tokens `COGNITIVE_PROCESS_COACHING_TALK_READER` and
  `OUTPUT_FORMAT_COACHING_TALK_READER` have no reader any more.
