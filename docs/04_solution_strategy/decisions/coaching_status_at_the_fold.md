# Decision: the fold writes where the sitting stands, from the talk and the records together, and code dates it

**Status:** Built; in use since Learning is registered (COACHING_PLATFORM_RFC, P18)
**Date:** 2026-12-23
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching/ENGINEERING.md ("At the fold"), docs/05_building_blocks/project_channels/ENGINEERING.md (§ 4, § 17)
User guide: none — no project uses a coaching type yet
**Scope:** `src/domain/coaching_hooks.py` (hook 8), `src/services/project_fold_task.py`, `src/domain/project_fold_request.py`,
`src/domain/coaching/fold_view.py`, `src/services/coaching/fold_records.py`, `src/services/coaching/card_count.py`,
`src/skills/projects/types/learning/FOLD.md`.

## Context

A fold can fall in the middle of a sitting. The coach of the next generation then had the records, which say what is
planned and what was answered, and a short Handoff. How the talk had gone was lost: how much of an answer had been given
away before it came, what was meant and not done, what a hint had asked for that still makes sense. The fold sees the whole talk, but it
did not see what the record made of it, nor the facts code counts for hints beyond the few a run is handed. Such a fact
can hold for a whole sitting without the coach or the fold knowing of it.

## Decision

- **The fold writes the status of the sitting** into Handoff. No new store and no new delivery: `state.md` already stands in
  every turn's state block.
- **Code gives the fold the records of this moment** as its last block, `type_records`: the last sitting with its plan
  and marks, what the records show, and every counted fact that holds. The host knows a hook and a block, nothing of
  coaching; what the fold makes of the block is the type's `FOLD.md`. The fold token does not change.
- **Hints are sorted, not reported.** The fold still asks of every hint in the talk, and of every counted fact, whether it
  makes sense for what comes next. If so, it goes into the status as advice in plain words; that a hint came, was followed or
  was left is not told, since the coach can do nothing with it.
- **The day is code's.** A model asked to date the text would put today's day on an old status. Code knows whether a
  sitting was held since the last fold. If one was, what the fold wrote replaces the section. If not, the earlier status is
  kept word for word under its own day, and this fold's words stand beneath it. When the records could not be read, the
  same, and the line above the new words says that it is not known whether a sitting was held.
- **The answer is changed before it is stored.** The head lines are in the pending fold's own `sections`, so a re-apply
  writes the same bytes and an older revision, which refuses a field it does not know, finds none.
- **The fold is the evening's analyst** (2026-12-24). It alone reads the evening whole and has no reply to give, so its
  text asks what the answers show together, not only where the lesson stands. What comes of it stands in the same
  Handoff: a few findings with the learner's words, guesses called guesses, and errands for the tutor (homework named
  and never set, a question put off). A separate run after the lesson was weighed and set aside: it costs a run a lesson
  and brings a second reading to keep in step. A reminder of its own to wake the tutor was not built: the daily message
  is made by the tutor with Handoff in view.
- **The rules explain first.** The text starts from the reader and what they lack, gives the questions to sort the talk by,
  and holds no example. It is long; it is read once a fold.

## Alternatives rejected

- **A status of code's making, from the records alone.** The records are what the coach has anyway; the gap is the talk.
- **A field of the fold's answer for the status, stored apart.** A new stored field, a second place to read, and an older
  revision that refuses it.
- **The model writes the day and keeps the old status itself.** Nothing in wording holds that at the tenth fold.
- **Every counted fact under each message instead.** They would crowd the one hint that fits; the fold weighs them against the
  whole talk once.
- **A cap on the section.** The one cap is `state.md`'s; the fold is asked again when an answer is over it. A status cut in the
  middle would be worse than a long one.

## Consequences

- A status can be some thousand characters, and it is read with every message of the next generation.
- A fold that fails leaves the old status and the whole conversation, as before.
- With no hints in the stored talk the text still holds: it asks for nothing the talk does not show.
