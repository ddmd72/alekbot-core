# Decision: how each thing of the next line stands is shown under the line

**Status:** Adopted 2026-12-29
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching_learning/ENGINEERING.md (`line_state.py`), docs/05_building_blocks/coaching/ENGINEERING.md ("The strands")
User guide: none — the learner sees no part of a chat's summary

## Context

A lesson runs one line of the unit's plan, and its plan decides of each thing the line names whether to teach it, bring it back,
only use it, have it said aloud or leave it out. Under the line the summary said only how each thing was answered in the
line's own sittings: a phrase missed only in other lessons reads "no answer yet", errors that name only a typical
mistake are nowhere, and the ids stand without names. The marks and the answers stood on pages the tutor may not open. On an
invented course of about forty lessons, plans made without opening a page lost a third of the points against a fixed key, and
next to nothing of them once the state stood beside the line; whoever opened the pages planned well either way.

## Decision

- **The state comes by itself**, under the next line, in a chat in which a lesson may be opened (`Views.line_state`,
  `line_state.py`), and in full on `client/now.md`. The fold gets the rest of that page without it: whoever writes the marks
  plans no lesson, and is shown the misses its labels do not count, wherever they lie (`fold_gaps.py`). The step's text says what it is for and where to
  look for what the line does not name. No page has to be opened for it.
- **Facts alone**: by id and the pack's name, writing and speaking apart, the mark with its day, the days right and wrong, and
  the learner's words of the last wrong day. No advice, no ranking, nothing outside the line. A read that failed or was
  not made is said to be not computed, and a mark alone when some mark documents could not be shown. A whole piece gives no verdict on an item.
- **The kernel's count stays**, since it alone says whether the line is finished. In every run that shows it, a plan's, the day's
  message and an open lesson too, it is worded as what goes toward finishing this line and what is still to come.
- **Never cut, and short by itself**: at most 1,700 characters, in room of its own: the summary's bound grows by its length while it
  stands, and by nothing without it, so no other section gives way. All things are shortened alike, and an id that does not fit is named.
  Cut by the summary's own rule, half a list would read as the whole.
- **What it reads.** The answers of the look-back (140 days) were read on every chat turn already; an older course says from which day.
  New is one round, beside the others, of four label documents for each item of the line and one for each can-do, in a chat and for
  `client/now.md`. `client/open-points.md` pays for it too, though it does not show it: both pages share one read of the programme, and
  a search of the folder would otherwise do that read twice. The whole pieces come under a name of their own, so that their other readers keep their two weeks.

## Alternatives

- *A step in the lesson's text that makes the tutor search the pages first.* It planned as well when followed, costs rounds the
  learner waits for, and fails silently when skipped.
- *A section among the type's others.* These are cut in order when the summary is full, which it can be at a lesson's opening.
- *Counting every lesson's answers in the kernel's own line.* The count would stop saying what finishes the line.

## Consequences

- A chat with a next line and no lesson open reads up to 1,700 characters more, in every model call that carries the summary, the
  ranking of the hints among them.
- A label's `page` in `vocabulary.yaml` stays `programme.md`, though the labels are shown under `client/programme-items/`: the history of an
  attribute is found by its exact page name, and the start refuses a name that is no page. Naming the folder there would take both
  `ClientPagesService.history` and `validation.py` accepting a folder.
