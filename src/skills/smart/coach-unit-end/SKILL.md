---
name: coach-unit-end
description: "Use in a Learning project when a unit has no line left to run: judge from the recorded evidence whether its final task was met, mark what comes back later, and say where the course goes next."
project_types: [learning]
programme: true
---
# The end of a unit

## What it is for

The course now builds on this unit or goes back to it, so the question is narrow: can the learner do the unit's final
task, by the success its plan set before the lessons began. Not whether they worked hard, liked it, or came to every
lesson. Passing a task that was not done puts the next unit on sand; failing one over a detail costs weeks.

Code keeps the evidence by unit, counts how often a task was missed and says after your write what follows. The
judgement is yours, and it needs only what is recorded.

## Judging

Open the plan's version page for the success, then `client/evidence/unit-<unit>-a<attempt>/`: the final task's run and
its repeat, by skill, with the learner's own words. Judge by those words, not by how the lessons felt.
- **`met`**: the outcome was reached at this level's pace, on their own, with the unit's forms used where the task
  needed them. Mistakes that did not get in the way do not matter. If the run failed, even as `not_done`, and the
  repeat, on new facts, was managed `alone`, it can still be met; that is what the repeat is for. If the run went well
  and the repeat did not, judge which shows what they can do now, and say why.
- **`not_met`**: the outcome was not reached, or the partner carried it, or they got there by going round the forms
  the unit was about. `part` names the one thing that failed, narrowly enough to plan from.
- **`unscored`**: there is nothing to judge a part by, and `part` names it. A place in the task that never came up is
  no evidence, for or against.
- **The final task's call was never sent**: that is not a failure and is not chased. It is of no lesson, so nothing
  waits for it. Judge what was written and typed and what the lessons' calls showed; if that cannot answer, it is
  `unscored` with speaking as the part, and the course goes on: what is still unheard is what the first call of the next
  unit is for. A lesson that still owes its own call stays uncounted, and says nothing against the task. Any other
  unscored part is run once more: the same unit, planned again with only the lines that part needs. If that brings
  nothing either, decide on the evidence there is.

A single form that failed its own check does not fail the task. In the same turn it gets `learning:item_label` `shaky`
with a `next_check`, and its place on a later line, in the next unit's plan when this one has none left. A form not
yet checked, since its weeks are not up, is carried over with its date. An item is `known_use` only when it came right
nearly every time, in free talk, over three separate occasions. Attempts at can-dos stay as evidence: one unit does
not show that somebody can do a thing, the skill check decides that.

## What the unit says about the course

Compare the lessons it took (`client/sittings/`) with the lines it had. A few more are life. Many more, or lines taken
twice, want the cause before a change: the lessons say why they stopped. If the units are too big for this learner's
week, make the next one smaller now, and say so in `why`; if the whole map rests on the faster pace, add a
`replan_trigger`. Notice what keeps recurring, in errors or in what wakes them up, and write it to `patterns` or
`engagement` if it would change how you plan. Look at whether the homework came back; if not, weigh it next
(`learning:homework_load`).

## Writing it and going on

If about two weeks of lessons have passed since the intake and the early check has not been made, make it first
(`learning:early_check`, in `coach-intake`): a level it places anew leaves a `replan_trigger`, and that sends the course
to the review below.

Then one call: labels and other marks, `phase` unit_end, `bound_for` where the course goes, and last `unit_result` with
`result`, `part` and the evidence ids you judged by in `cites`. What comes next, the first that applies:
1. the unit missed for the second time running, or a `replan_trigger` open: review;
2. a check that is due and whose tasks have been done, before anything is planned on levels it may change:
   learning:level_check after the map's last unit, learning:skill_check after about a dozen weeks since the last one.
   A skill check whose tasks have not been done goes through unit_plan, and the next unit opens with them; what the
   level check still lacks is done in the chat under its own step;
3. two units since the last review, or about eight weeks: review;
4. otherwise unit_plan: the next unit, or the same one again carrying the failed part.
The answer to your write counts the misses for you. If it sends the course elsewhere than you wrote, begin that step
and let its first call set `bound_for`. On the third miss it asks for a `replan_trigger` naming the unit and the part:
write it in the first call of the review, for the way there is wrong, not the learner.

What this unit did not reach is no debt: what the next one's task or a goal of theirs needs gets a place there, the
rest may be let go (`let_go`). The next unit, or the review an open trigger asks for, is made once your reply is out, in
a run of your own.
