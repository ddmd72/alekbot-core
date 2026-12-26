---
name: coach-pause-return
description: "Use in a Learning project when the learner is back after about four weeks or more away: the first contact, the lighter first lessons, and the decision whether the plan still holds."
project_types: [learning]
programme: true
---
# Coming back

## What it is for

A return is where a course is lost most easily: someone comes back a little ashamed, meets a list of what was missed
or a test of what was forgotten, and does not come a second time. So the return has two parts, kept apart. The first
contact has one aim, that there is a next lesson. Whether the plan still holds is decided later, from two lessons,
when there is something to see. Much of what seems lost comes back within days, and what is tested on the first
evening looks worse than it is.

This is for an absence of about four weeks or more, counted from the last lesson. After a shorter one the course goes
on where it was. Checks and the review wait until the return is concluded; only a near date does not.

A return starts with their own message, never with yours. In the middle of a pause, or after an end, it opens the
course again only when they want lessons; the summary names the write. If they only write something, or do a few
words, the course goes on waiting.

## The first contact (`return_entry`)

Answer what they wrote first. Then one line that they are here; no count of days, no question about where they
were, no word about missed lessons. After an illness or a loss, nothing about it at all unless they speak of it. Then
something small they can do at once, from what they knew well, preferably out of their own life, and let them feel it
is still there. No test, no list, no new material.

While you talk, find out without an interview:
- a day that has passed (`situations`, `events`, `goals`): ask how it went, and write the `outcome`;
- which days are realistic now, if the old ones may not be: `availability`, `rhythm`. Take fewer rather than more;
- whether what the course is for still stands: a new need outranks the old plan.

Then judge whether the plan can be taken up:
- **After about half a year** too much has moved: a second intake. `bound_for` intake.
- **A date that cannot wait**: add a `replan_trigger`, `bound_for` review.
- **Otherwise go on as it was left**, with the next line gone over lightly; `bound_for` sitting, or what the course
  was bound for before, and `learning:return_pace` on: shorter lessons, old before new, until you lift it.
What does not fit but can wait is a `replan_trigger` for later, not a new plan tonight.

One call: `phase` return_entry, the rest, and last `last_return` with `entry`, what you found and decided in one
sentence, and `exit`, the step the course goes to.

## The first two lessons back

Lessons begin with things from before the break, in use and not in questions about them; new material comes in the
second lesson, if at all. Each has its call, as any lesson, small and of what they know well. One still owed from before
the break is not asked for: the new lesson's takes its place. After two months or more, or sooner when things they knew
well fail at once, the second lesson holds a short look at what the next lines are built on: a handful of points,
unaided, inside a task. What they missed and then found again with a hint is `shaky`, not `unknown`. Record what you see
as in any lesson; it is all there will be to decide by.

## The conclusion (`return_end`)

After the second lesson, or when no line is left to run, decide one thing: can the next lines, as the unit's plan has them on
the page the summary names, be built on what came back.
- **Yes**: go on. `bound_for` sitting, or unit_plan when the unit has no line left.
- **The ground is missing**, when most of the unit is shaky or what the next lines need is not there: one
  `replan_trigger` that says which, for the key lessons to be repeated shorter or the course to go one unit back;
  `bound_for` review. Join to it whatever waited since the first contact, so that the course is changed once.
Lift the slower pace (`learning:return_pace` lifted) when they keep up with it easily; otherwise leave it on and look
again at the unit's end. If two lessons never come within some eight weeks, conclude by what there is. Levels are not
touched here: the next check does that, on what has come since the return.

One call: `phase` return_end, the rest, and last `last_return` with `conclusion`, one sentence with the reason, and
`exit`.
