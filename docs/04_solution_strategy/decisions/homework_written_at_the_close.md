# A lesson's homework is written in its close and given by code

**Date:** 2026-12-26
**Status:** Built
**Changed by:** [learning_cards_one_cut_by_title.md](learning_cards_one_cut_by_title.md) (2026-12-26): a close without homework no longer comes
back; the cards of the lesson say in time that it is not given
**Changed by:** [every_lesson_has_its_call.md](every_lesson_has_its_call.md) (2026-12-26): the homework is the lesson's call,
its task stands in the goodbye, and only the task the fold writes is given by code
Human docs: docs/05_building_blocks/coaching/README.md
User guide: none — the learner does nothing to get it
**Scope:** `src/domain/coaching/kept_text.py`, `src/services/coaching/kept_texts.py`, `src/services/coaching/kept_text_task.py`,
`src/services/coaching_types/learning/lesson_desk.py`, `call_desk.py`, `src/domain/coaching_types/learning/homework_kept.py`,
`src/services/user_notification_service.py` (`post_to_workroom`); for a lesson nobody ended `src/services/coaching/fold_ends.py`,
`src/domain/coaching_types/learning/fold_end.py`

## Context

Homework was set by the tutor in the talk, before the goodbye. A lesson seldom ends on the tutor's plan: the learner says
enough, falls silent, or the lesson is closed by its phrase sheet. Then the choice was between holding a tired learner back for
a task and letting them go without one, and the texts told the tutor to let them go. So by design a lesson
that ends early leaves nothing to do until the next one, and nothing in the system can notice it.

Two more things hung on how the evening ended. Why the line stopped could stay unsaid, and the next lesson was then planned
on a guess; and an answer to homework given on the evening it was set was recorded against an earlier lesson.

## Decision

- **The end is one call, whoever ends the lesson.** The close brings the last answers, the reason the line stopped, and the homework as a
  whole message to the learner, or their word that they want none. A close that leaves out the reason or an answer comes back once, with
  what is missing and why it matters; the next is taken as it comes.
- **Homework is owed after every lesson held**, whatever its line names, less of it for a tired learner, and after a lesson held as a call.
  Not after one with no work of theirs, nor where none is agreed.
- **The goodbye is light, and code gives the homework.** The text stays with the closed lesson, written and not given. Once the learner has
  been quiet for five minutes a task posts exactly that text, with no model call, stores it as a turn of the talk, and only
  then puts it on the lesson's record.
- **At most once.** The text is taken in a transaction before it is posted. A post that breaks off is not repeated: the next run of the
  tutor is told that nobody knows whether it arrived.
- **What code may not decide goes to the tutor.** A later lesson, a break, no channel: the text is left to them, and they see it.
- **The kernel holds a text and the name of the field it fills.** That it is homework is Learning's knowledge, and any type may use the same way.
- **An answer to homework is about the last lesson whose homework has none**, today's included.
- **A lesson the learner left without a goodbye is ended by the fold that comes once they are quiet.** The tutor is not called
  again there, and that fold reads the whole evening anyway. It says why the lesson stopped, as far as the talk shows it, and
  writes the homework; code closes the lesson as cut short under the same rule as any close, after the answers the fold adds, so
  where the course stands follows from the records and not from the fold. The text goes out in the hours of the daily message.
  A lesson closed without homework is asked for it in the same way, as long as it is the last one.
- **Never while the learner may be back.** A fold for the talk's size or a fresh start comes in the middle of a lesson and is asked for
  nothing. That they are still quiet is read again before anything is written, and the close itself refuses a lesson that
  has counted a message the fold did not read.
- **"They want none" needs their words** from that talk. An invented refusal would cost the homework without a trace.

## Why the "once" is kept in memory

It lives on the desk that serves one run. A turn run again, on another provider too, has a new model that has not seen the
question, so it is asked anew; within a run the second close always passes. Stored, it would let that second model through unasked,
and would have to be cleaned up. The most it can cost is one more call.

## Alternatives

- **A run of the tutor's after the lesson, to write the homework.** It reads the whole talk again for one short text the closing
  run could have written with all of it in view, costs a model call every evening, and can fail or say something else.
- **A reminder the tutor sets for itself.** It is a model run too, it is shown and changed as a reminder, and it depends on the
  tutor thinking of it, and that is the very thing it cannot be sure of.
- **Better wording alone.** The texts said it already. Two goals pulled against each other, a short goodbye and a task before it, and no
  wording removes that; giving the task its own message does.
- **Code refuses the close until everything is there.** A lesson would hang open on a missing answer, and the learner would wait.
- **Post first, mark after.** A crash between the two would post it twice. A message that comes twice looks broken; one that may
  not have come is put right by asking.
- **Homework goes on the record at the close.** Then everything that reads the record would say that it is set and wait for an
  answer to something the learner has not seen.
- **Close the lesson by code after some silence, with no one's words.** That is the day's end, which stays as the last resort: no
  reason, no homework.
- **The fold leaves the homework as an errand for the tutor.** It was so, and is so where code does not ask for it. Beside a text that goes
  out by itself it would offer the same task twice.
- **Post it at once.** The goodbye would no longer end the evening, and a learner who still writes would be answered over.

## Consequences

- The learner gets one more message after a lesson, beside the day's one message. After a close they were part of, the hour does not matter.
- A text whose look was lost gets another from the hourly day tick, in the hours of the day; after two days (three for one kept by
  day) the state of the course hands it to the tutor, and code no longer posts it.
- After a rollback to a revision without kept texts nothing is posted, and that revision may write the homework itself. Back on this one, a
  text whose field is filled counts as given, and one still waiting is taken up by the tick.
- A text written while the learner is away (`by_day`) waits for the programme's hours. The fold writes such ones, so a morning may bring
  the homework and the day's message one after the other.
- An open lesson the fold passes over ends with its day as before, and the next quiet fold is asked for its homework.
- With `PROJECT_FOLD_TYPE_WRITES=off` nothing is asked: the day's end closes the lesson, and the homework is an errand again.
