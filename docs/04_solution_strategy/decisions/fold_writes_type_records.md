# Decision: the fold may write to the records of the project's type, through its one answer

**Status:** Built; in use since Learning is registered (COACHING_PLATFORM_RFC, P18). Superseded in part by
[fold_puts_the_record_right.md](fold_puts_the_record_right.md): the fold also corrects what is on record and sets values its
type names, and has 120 seconds for it. Its amendment of 2026-12-27 (a second reading after the fold) is superseded by
[project_fold_passes.md](project_fold_passes.md)
**Date:** 2026-12-24
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 4, § 17), docs/05_building_blocks/coaching/ENGINEERING.md ("What the fold writes"), docs/05_building_blocks/coaching_learning/ENGINEERING.md
User guide: none — no project uses a coaching type yet
**Scope:** `src/domain/coaching_hooks.py` (hook 9), `src/domain/project_fold.py`, `src/services/project_fold_task.py`,
`src/domain/project.py` (`spoken`), `src/domain/coaching/extension/fold.py`, `src/services/coaching/fold_writes.py`, Learning's
half and its `FOLD.md`.

## Context

In a sitting the coach leads and notes at once, and the noting gives way. It means to write a result down a little later,
and then the sitting is over. A reminder does not mend that. The fold reads the whole talk afterwards and has nothing else
to do, but it could only say in Handoff what was missing. It had no way to put it on record.

## Decision

- **One optional key of the fold's one answer.** `type_writes` is a list of flat items: the turn, a kind, a quote, a reason
  and the type's own keys. No second call, no tool, no other prompt token; the type's `FOLD.md` says what belongs there.
- **The model asks, code decides.** Nobody sees these writes and the client is gone, so a false one is believed for
  weeks. The host checks the shape, the kernel the turn, the quote and that the words were typed, the type's half what the item
  means. Where code cannot tell, it refuses. A refused item is dropped and logged, never handed back to the model.
- **A record is never worth a fold.** A bad shape, a hook that raises or a slow store is a line of the log. The items are
  handed over after the files and before the cut, for 30 seconds at most.
- **Written once.** A stored fold can be applied again after a crash. The kernel finds an observation of the same message with
  the same words and answers that it stands. What the coach noted is found the same way. The commit itself looks again, so
  two deliveries at once write one record.
- **Of the message's own moment.** A record carries the instant and the client's day of the message it rests on, so it lies in
  the sitting it belongs to. A closed sitting is not judged again and the next line does not move, although a late
  verdict might have changed both: the client has been told where they stand, and the price is a line gone over once more.
- **Observations and the type's own ledger, nothing else.** No value, plan, note or status is written at a fold.
- **Each message keeps whether it was typed** (`spoken`), in a project of such a type alone. A voice note is a machine's spelling
  and proves nothing of how the client writes. A turn from before the change does not say, and proves nothing either; nor
  does a message with a line quoted from another.
- **Words are compared and kept as they are read**, without the marks of italics, bold and code: in a scene the other
  person speaks in italics, and a finder that kept the marks lost just those phrases.
- **Every other project stays as it was**, byte for byte: its request, its stored turns, its stored answer. The revision before
  this one can take over after a rollback.
- **A switch.** `PROJECT_FOLD_TYPE_WRITES=off` keeps the writing off and leaves the rest.

## Alternatives rejected

- **A run of its own after each sitting.** A second reading of the same talk, its price, and two judgements to keep in step.
- **Tools for the fold.** The fold is one call that resends the cached session; a loop of calls would send it again.
- **A refused item asked for again.** The whole session would be paid for once more for the sake of one record.
- **Judging a closed sitting again.** See above.

## Consequences

- In a project of such a type a turn may carry a field, and a fold not yet cut a key, that the revision before does not read.
  Before going back to it, such a project's open fold has to be finished; with no such project there is nothing to do.
- The plan of the next sittings may have been made between the talk and its fold, without these records. How many came after
  it is logged; if that turns out to matter, the plan run is the place to act.
- The general fold instruction does not name the key and says that any other key fails the fold. In the first trial (three
  scripted evenings, four folds, a model in the learner's part) the model sent it at the first answer on the word of
  `FOLD.md` alone.
- What code cannot see stays the model's judgement: a hint, words pasted without a sign of it, a file other than the
  phrase sheet, and a call nobody sent to the project.

## Amendment (2026-12-27): a second reading after the fold (superseded)

**Superseded 2026-12-29 by [project_fold_passes.md](project_fold_passes.md):** the reading is a pass of the fold, before the cut; hook 10 as told
here, the task, the kept turns and the switch are gone. What stands: one writer, the lessons read too, and what the fold leaves to the reading.

"A run of its own after each sitting" was rejected above for its price and its second judgement. The owner takes it up for the
sittings a type names: the fold has the project's files to keep and is not asked to go through a sitting form by form.

- **The fold stays as it is.** Hook 10 (`talk_leaves`) is asked between the archive and the cut whether the type keeps the turns that
  leave; a task of its own reads them afterwards (`coaching_talk_read`). Nothing the reading does or fails to do reaches the fold.
- **One writer.** The items of the reading go through the fold's own writer and the same checks. No second path to the records.
- **The turns are kept until they are read, two days at the latest** (the owner's word). Without the text no quote can be checked,
  and the archive does not say what was typed. The hourly day tick enforces the limit.
- **Rejected:** the reading inside the fold (minutes before the cut, and its failure would hold the fold); the talk in the task's
  payload (a private copy in a queue); a Firestore expiry on the turns (a long turn's text lies in documents below it, which an
  expiry leaves).
- **Lessons, behind the switch** (`COACHING_TALK_READ=lessons`, the default on Cloud Run; elsewhere, unset, only the assessment meetings are read). An ordinary lesson can be
  read the same way. Three would then judge the same words, the tutor in the lesson, the fold and the reading, and the last to write
  would win. So while it holds the reading is the only writer of how a form or a phrase stands in writing; the other two go on recording the answers
  and mistakes it counts from, and are told why. The fold leaves it only what that very reading will be asked about, so that
  nothing is left to nobody: what a reading that came to nothing leaves without a label, the next fold names. Rejected: the reading correcting the others' labels (two judgements in one
  record, and no way to say which one a later plan rests on). No plan waits for a lesson's reading: a map rests on the assessment.
- **Off:** `COACHING_TALK_READ=off`.
