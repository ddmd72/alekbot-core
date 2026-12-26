# Decision: the fold must put the type's record right, not only add to it

**Status:** Built. Supersedes in part [fold_writes_type_records.md](fold_writes_type_records.md): its "observations and the
type's own ledger, nothing else", its 30 seconds, and "the tutor's word stands"
**Changed by:** [every_lesson_has_its_call.md](every_lesson_has_its_call.md) (2026-12-26): the fold also writes the sheet
of a call still owed, and its task goes out only together with one
**Date:** 2026-12-26
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching/ENGINEERING.md ("What the fold writes"), docs/05_building_blocks/coaching_learning/ENGINEERING.md, docs/05_building_blocks/project_channels/ENGINEERING.md (§ 4)
User guide: none — nothing here is asked of the learner
**Scope:** evidence that can be replaced (`src/domain/coaching/records.py`, `projection.py`, `write_ops.py`, the store),
the kernel's half of the fold (`src/services/coaching/fold_writes.py`, `extension/fold.py`), Learning's
(`fold_gaps.py`, `fold_amends.py`, `FOLD.md`).

## Context

The fold could add what a tutor had left out, and nothing more. What stood on record wrong stayed wrong: a mistake kept
without an id counted for no item, an item called known kept the label after it was missed, an item worked through in a
lesson had no answer. The tutor meets each of these once, in the middle of a talk. The fold's request even named the loose
mistakes, and told it to leave them. Nobody else reads the whole record, so nobody put it right.

## Decision

- **Evidence is replaced by a later record, never edited.** The new one keeps the day, the instant, the words, the source and
  the place of the old one, and carries who corrected it and why. Several may replace one (a split); one may replace it by
  nothing (a withdrawal). A reader sees what is in force; the store has the rest. A correction is itself corrected to undo it.
- **One outcome for a race.** A record is replaced once. The same correction again is answered as already there; another one of
  the same record is refused and told what stands.
- **A closed sitting stays as it was judged.** Its line is counted by the ids its answers had at first
  (`EvidenceRecord.line_fields`), so an id given later neither finishes nor reopens it.
- **It is a duty.** Code counts the gaps: mistakes without an id of any day, labels missed since, items of finished parts
  with no answer. Each is numbered and gets a write, or `no_id_fits` or `not_sure` with a reason. The reason is stored, so the
  gap is not named again; one passed over or refused is named at the next fold. A line of the log tells what became of each.
- **What it is shown for that**: the gaps with their words and notes, the answers of the talk's days by name, the labels of
  those items, and the course's items up to the learner's level, 120 characters each: for a pack of 180 items some five
  thousand tokens by estimate, once a fold. An index by half-levels would lack the items old mistakes belong to.
- **Code checks what it can know**: the ids are the course's, a label cites answers on that item in that skill, a known one
  needs a right answer with no miss on its day or after it, a fact of the learner's life is a quote of theirs.
- **A label may cite what the same fold put right.** The fold knows a record by the id it was shown. Labels are written after the
  corrections, whatever their order in the answer, and what they cite is followed to the records that stand in its place.
- **A miss counts from when it got its id.** Whoever set a label could not count a mistake that named nothing. So a "known" label
  is a gap when a miss of its item was recorded, or corrected to be one, after the label was set, whatever the miss's day
  (`EvidenceRecord.corrected_at`). Whether right answers of later days outweigh it is the fold's to judge; a label that holds is written again.
- **The talk first, amendments after.** What rests on a message is written before what names a record, so that a new answer
  can fill a gap and time lost is lost on what comes back. 20 items of the talk and 60 others; 120 seconds. An item
  is a read and a commit; planned at half a second each, eighty take 40, which leaves room three times over.
- **A typical mistake counts under its item** on every card, so that one form missed under two names is one thing.
- **The end nobody made is a gap too**: a lesson left open by a learner who fell silent, or one that owes its homework
  ([homework_written_at_the_close.md](homework_written_at_the_close.md)). It is written after the talk's own records, which the close judges.
- **Not the fold's**: where the course stands, its plans, the homework as it was given, levels. Those are agreed with the
  learner. The kernel lets a type's fold set only the values the type names (`TypeDescriptor.fold_sets`).

What the older record decides beside this stands: one answer and no second call, code decides, a record is never worth a
fold, `PROJECT_FOLD_TYPE_WRITES=off`.

## Alternatives rejected

- **Editing the stored record.** The history and the way back would be gone, and a copy already read would disagree.
- **A run of its own that repairs the record.** A second reading of the same talk, and its price.
- **Code guessing the id from the words.** It would be right for the easy ones and wrong without a trace for the rest.
- **Asking again within the fold for the gaps passed over.** The whole session would be sent again; the next fold asks.
- **Raising the first cap for all items.** Twenty of one evening's talk is still a limit against a fold that records everything.

## Consequences

- A fold names at most fifty gaps (`GAPS_SHOWN`); the rest are counted and named later.
- A revision from before this one reads a replaced record beside its replacement, as two answers. After a rollback such a
  course counts a corrected mistake twice until the revision returns.
- A wrong correction is believed as much as a wrong record was. It shows in the store with its reason, and is undone by one
  more.
- The fold's `type_writes` may hold other objects for a gap than for the talk. The forms are in the request, beside the gaps,
  and not in `FOLD.md`, so a type without gaps is told nothing of them.
