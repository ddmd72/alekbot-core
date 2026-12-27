# Every lesson has its own call, and is done only with it

**Date:** 2026-12-26
**Status:** Built
Human docs: docs/05_building_blocks/voice_companion/README.md, docs/05_building_blocks/owner_inbox/README.md
Technical map: docs/05_building_blocks/coaching_learning/ENGINEERING.md ("How a call of a course goes"),
docs/05_building_blocks/coaching/ENGINEERING.md ("What a sitting of a line may still owe")
User guide: chats, projects
**Scope:** the kernel's rule of a line (`src/domain/coaching/line_rule.py`, `LineRule.owes`), `SittingInterface.amend`,
Learning's sheet (`src/domain/coaching_types/learning/lesson_sheet.py`), the lesson's desk, the call's start and its
review, the coach's texts

## Context

A course wrote the scenes of its calls when it planned a unit, weeks before the evening they were for. By then the
learner had met other words, and the call practised what the plan had guessed. Beside the scene the call got lists of
phrases due, new and to practise, each by a rule of its own, and a table decided which of several scenes waited. The
call was extra: a line could be over with nothing of it ever said aloud to anybody, and the homework was one more thing
beside the call.

## Decision

- **Every lesson of a plan line has two parts: the chat, and a call with the voice partner.** The call is the lesson's
  homework, the only one. The trial, the intake's sample and the unit's final task owe none.
- **One sheet, written close to the call.** The coach writes it with the evening's plan and writes it anew at the end,
  from what was really met: the situation, what to look for, what may be taught. The call plays it, takes it along, and
  the review judges by the sheet the call began with. The unit's plan says what is taught and writes no scene.
- **A lesson is done only when its own call is in** and everything its line names has an answer. Until then it is held,
  and only its call is missing. "In" means that what the call was for came up. Whether it went well is a second fact:
  weak answers count, and what was weak comes back.
- **The learner is promised only what holds.** That the lesson counts with the call is said when nothing else is missing;
  otherwise they hear what the call brings and that the rest follows, and after the call how the lesson stands.
- **A debt blocks nothing.** Ring now, a short evening on the same line, or go on: that is the coach's judgement. The
  next lesson's sheet comes first; once its call is in, or on its way, the older one still owed is played, as homework
  not done. Only a later lesson on the same line takes an older one's place for good.
- **A silence judges nothing.** A lesson the learner fell silent in, or the day ended, is counted by its answers and its
  call like any other. The coach's own word that the line was not finished is a judgement and holds.
- **Only a call pays it.** "I did it" in the chat settles nothing, and neither does sending the phrase sheet.

The owner decided on 2026-12-26:
- a call whose point never came up does not count, and only what is missing is made up, in a short call;
- when nothing waits and the learner rings, they get the last situation once more with one thing changed, and no lesson
  hangs on it;
- there is no exception in code for a learner who wants no homework or no calls.

## Why it is built this way

- **The need looks at the lesson's own record.** The rule of a line adds up the answers of earlier lessons on it, which
  is right for answers. A call added up in the same way would let a line close on an evening that was never said aloud,
  because an earlier one had been.
- **The sheet is not on the plan's line.** A line is planned once and may take several evenings, each with its own
  sheet. A plan is stored whole with every change, so each evening would also have made a new version of it.
- **The kernel stamps the debt.** A lesson is opened by the coach, by code for one saved phrase, or reported whole
  afterwards. A stamp set by the coach's way of opening alone would leave the others as ways round it. The kernel writes
  it with the record's first write and does not know what it is about: a type names the field and the value.
- **An old record owes nothing.** The field is absent there, and absence is the only thing that tells old from new. No
  history is rewritten, no lesson once done opens again, and no switch has to be removed later. The scenes older plans
  hold stay readable and serve as material for a sheet.
- **A closed lesson is amended by its key, on any day.** The call comes tonight or days later. It carries the key of the
  lesson it opened with, so the review does not search a day for a lesson that might be meant, and a late call never
  moves the course back.
- **Code guards only what must hold:** a planned lesson has a sheet, nothing is done without its call, one sheet waits.
  What to teach, what a call is for and what becomes of a debt stay with the model.

## Alternatives

- **The call as a lesson of its own**, beside the lessons in the chat. It is what some lines had. Then most evenings go
  without speech, a call carries matter the learner met days ago, and the course needs a rule for how often one comes.
- **The call inside the lesson**, as a step of the evening before its end. The lesson would hang open on a ring that may
  come tomorrow, and the chat could not say goodbye. Whoever has no voice that evening would lose the lesson.
- **Scenes in the plan, better checked.** The checks were there. They saw that a scene was written and could not see
  that it was about the wrong evening.
- **Block the next lesson until the call is in.** One missed call would stop a course for a reason that has nothing to
  do with learning. The debt is seen and stays told, and that is enough.
- **Let the next lesson's sheet cancel the older debt.** So it was built first. The older line stayed open for a call that
  could no longer be made, and only a whole new lesson on it was a way out.
- **Count any call that was sent.** A line cut after a minute would close a lesson, and the learner would learn that.

## What a rollback does

- An older revision reads every record: it does not know the fields `call_sheet` and `call` and keeps them as stored.
- Lessons held since stay `partial` until they are reported or closed again by its rule; none is lost.
- A call sent to it is reviewed as before there were sheets: what it finds is evidence, and no lesson is settled by it.
- The opening of a call of no lesson keeps its task under a key (`talk`) that an older revision drops, so such a call is
  read there as one without a task.
- The voice role's text lives in the prompt store and does not go back with the code. The old text has to be uploaded
  again in the same hour, or the voice partner is told of a sheet that no call brings.

## Consequences

- An evening is no longer than before: the call is taken out of it, so the chat part holds about two thirds of its
  messages and fewer new phrases.
- A course moves on only as fast as its calls are held and sent. The chat therefore says how a call stands, a forgotten
  press included, and never says that nobody rang when somebody did.
- A call broken off and dialled again within 25 minutes joins the one still waiting to be sent, so one evening makes one
  call to judge. If the first half was sent already, the second opens with the same sheet and counts for the same lesson.
- Whether something **sounded** right stays the voice partner's remark. The review reads text and records no result on
  it.
