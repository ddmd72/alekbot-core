# Decision: what a call shows of each form is read from its text, by the rules of the written talk

**Status:** Built
**Date:** 2026-12-28
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching_learning/ENGINEERING.md ("How a call of a course goes")
User guide: none — nothing here is asked of the learner
**Scope:** `src/services/coaching_types/learning/call_bricks.py`, `call_read_task.py`, `tutor_call_review_task.py`,
`src/domain/coaching_types/learning/call_talk_read.py`, `brick_label.py`, `src/services/coaching/day_talk.py`.

## The problem

The assessment of a Learning course has meetings in the chat and voice calls. After a chat meeting a model reads the learner's
messages and code marks each form and phrase of the pack in writing. After a call only a sample of speech and a few verdicts of the
review are kept, so a call by itself fills no mark of speaking, and the next one would have to ask for the same things.

## The decision

- **The text of a call of the intake is read for its bricks** with the list, the judge and the label rule of the chat's reading. The skill
  is a parameter; for writing nothing changed. The records are `learning:verdict` in `speaking`, quoting the call's file, and the
  labels `<item>:speaking`.
- **It is read beside the marks of following, before the review.** The review may end the intake, and the plan of the course is made from the
  map then. Both readings share the bounded first try; a later try does only what failed.
- **`said_right` is the whole mark of speaking**: right, by themselves, all main corners, two quotes that differ. The fold and the count give it to speaking alone; the tutor's own tool is
  not held to that. It says nothing of writing, so it
  settles no point of the map. `known_use` stays the tutor's to give.
- **What the learner had just seen is not theirs**: Lelik's earlier lines stand on their screen, and what the coach wrote in the chat that day
  before the call, or Lelik said in an earlier call of that day, counts too. Such a call is known by its records, so one sent at the same time and not read yet is missed. When that day's chat cannot be read from its beginning, the call is not judged and the next try comes.
- **One slip is one miss.** The review hears the same mistake; its error over the same words for the same brick is not counted again. A slip
  that names no brick does not block a right one in the same spoken sentence, since a spoken turn is long.
- **After a lesson's call** the labels in speaking that exist are counted anew from the verdicts of its review. A review names no corners, so it
  makes no label and never a whole one.
- **The instruction ships with the code** (`call_brick_texts.py`), as the one for the marks does: it changes together with the parser.
- **The reader goes over its own entries last (2026-12-31).** For each it asks which form in the quote is the brick's own; without one the
  entry goes. A reading is one of several over parts of the list, so each part judges alone, and one mistake under bricks of two parts may
  still come twice.

## Alternatives

- *The review writes the labels itself.* It already does much in one run, and it ends the intake in the same run; marks by one
  model's memory of a long list were what the chat's reading replaced.
- *A new agent.* The call reader takes its instruction, schema and parser as arguments; a second one would copy it.
- *Read lesson calls too.* A lesson's call practises what the lesson taught, so its right answers show little by
  themselves; the verdicts of its review are enough to keep the labels fresh.
- *Judge without the day's chat.* A form put right an hour before the call would be marked as known, and a wrong "known" hides a hole.

## Consequences

- The review, and the learner's answer with it, comes later by what the bricks take beyond the marks. The bound of the first
  try holds for the model's requests alone: the verdicts and labels written after them, a commit each, have none.
- A reading that comes through only on a late try comes after the review, perhaps after the map: the map can be mended, nothing does it
  by itself.
- A call sent before this shipped is not read again: nothing enqueues `coaching_call_read` for an old call.
- Speech recognition mends and breaks grammar. The instruction makes a single miss a misheard sound would explain `doubtful`; that is a
  judgement of the model, measured by nothing here.
