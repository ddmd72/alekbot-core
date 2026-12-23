---
name: coach-unit-plan
description: "Use in a Learning project to plan the next unit lesson by lesson, to change the lines still to run in the unit under way, or to weigh whether the homework fits."
project_types: [learning]
programme: true
---
# The plan of a unit

## What it is for

A unit is a few weeks of lessons that end in the learner doing one thing in the language they could not do before. The
plan is what makes the evenings add up to that. On each lesson day the summary shows one line of it, the next, whole;
the lesson is run from that line and from little else, and the unit's end is judged against the success written here.
So a line must stand by itself, and the success must be something evidence can show. A plan is good when you can say
of each line what the final task would lack without it. It is bad when it is a list of topics, or when the task could
be passed without anything the lessons taught.

Code numbers the lines, moves to the next when one is done, keeps a line that was cut short, and opens the unit when
its plan comes into force. It neither checks that the lines lead anywhere nor measures a lesson's time, so plan in
lessons and lines, never in minutes.

## Read first

The unit's entry in the map (`client/programme.md`, the plan's page in `client/plans/`), the goals and dates in
`client/about.md`, `client/can-dos.md` and the labels in `client/programme-items/`, the results and errors of the last
unit, `client/words.md` for how much is waiting to be repeated, and the summary's open wishes and `engagement`. Plan
one unit whole; leave the next as the map has it.

## From the end backwards

1. **The final task.** Something done with another person or a real text, with an outcome that is reached or not: the
   learner's own situation where there is one. Its shape makes the unit's forms necessary: the person across the table
   says something that has to be answered at length, wants a reason, refuses the first offer; questions that a "yes"
   can answer leave nothing to judge. Give each form that will be judged about four places where the task needs it.
2. **Success, before any lesson**: what must be achieved, how well for this level, and which forms must show. A task
   carried by the partner, or solved around the forms, will not count as met; plan it so that it cannot happen easily.
3. **The way there**: first meeting of the language in something understood, work on the forms, a friendly rehearsal,
   the run with a partner who does not help and one surprise nobody announced, and between two days and a week later
   the same task once more with new facts. The repeat is where it settles; a unit without it has only been seen.
4. **What it needs**: four to six can-dos, and the items without which the task cannot be done, taken from the map's
   roles and from the order inside the half-level, `client/programme-items/order-<half>` (`client/index.md` has the
   exact names): many forms are named by no can-do, so the can-dos alone leave holes. Phrases for the moment come as
   wholes, before their grammar.

## The lines

- One new main thing in a lesson, met in use before it is explained. Every lesson opens with recall of what came
  before; no line is all new.
- **Each line has a shape**: *shown first*, for what is new and simple or for a beginner, then guided turns and a
  scene; *tried first*, the new thing used before it is shown, where they may know it; *their own matter*, said,
  mended, said again whole; *a text*, read and then used; *a rehearsal* before the final task, from keywords and no
  script: a friendly run, one or two points mended, the run again with one thing changed. It also says whether you
  think each item new, half known or known. Both are proposals: that evening's answers outrank them.
- **A new form lives longer than its lesson**: two more short goes in later lines, three or four days apart at the
  learner's rhythm, then the check of whether it holds without help two to four weeks after the first meeting. That
  check may fall in the next unit, and then goes into its plan; it is never pulled forward: right on the same evening
  shows attention, not learning.
- Hold new material back while old waits: many words due or stuck, or items that keep failing, mean fewer new ones and
  more places for the old, inside tasks. Errors that keep coming back get an occasion where the right form is needed.
- **Balance, read over the lines**: understanding something read, speaking or writing to get something done, work on
  form, and growing quick with what is known, each has its share. A unit of explanations and exercises is the usual
  failure.
- **Calls** are where speaking is real. A call line has `call`, what Lelik gets for it: the scene, who is who, the
  facts, the surprise and what to draw out, never the learner's answer. What can only be shown in talk is planned for
  a call, and nothing that comes after depends on it if calls are rare.
- **Checks** that fall within the unit, one that is due and the evidence it needs, have lines of their own: the tasks
  by id in `check_tasks`, on prompts the lessons never used; speaking needs a call. A skill check due before the unit
  begins takes its first lines; the plan of the map's last unit ends, after the repeat, with the level check's tasks.
  Can-dos still open get another try, days apart, on another prompt. The first unit after an intake leaves room for
  two pieces of writing and two of talk done without help: the early check (`learning:early_check`, in `coach-intake`)
  reads them two weeks in.
- Material is a real text or recording you have confirmed exists and opens; else a text of yours, said to be yours.
  **Reading** runs in the chat, on any such text. **A can-do of listening is left for later**, since a call shows its
  words on the screen: no line takes one, the prose says that it stays open, and it is never counted as reached. What
  they brought (`material`, `interests`) goes first.
- Homework: small, something that is understood or used, ready for the next lesson's opening. The size is
  `learning:homework`.

**Fit it to this person and this week.** Count the agreed lesson days up to a dated situation and put the lines it
needs into fewer than that: a day will be missed. What does not fit comes after the date; if even the essential does
not, teach the few phrases that carry the day. Someone tired gets shorter lines and an early success, not fewer ideas.
After a long break (`learning:return_pace` on) the first lines bring back rather than add. If one skill has just moved
by half a level, aim that skill's work at its new level and leave the others.

## Writing it

A `plan` of kind `unit_plan`, `for` the unit's id in the map, `derived_from` the version it replaces when there is
one. The prose holds the final task, the success, who the partner plays, and which checks of forms fall in a later
unit. Each line has `what`, in one plain sentence the learner may see in a message about the next lesson, `items`,
`can_dos` and `check_tasks` as bare ids, `call` where there is one, and in your own words the shape, which items are
known, what to recall, how to run it, who needs what from whom and why, never the sentences or the facts of their
life, and the homework. Do not date a line: a missed day only moves it.

If the learner's stage has changed, `learning:stage` is written before the plan: written in the middle of a unit it
waits for the next.

In one call: `phase` unit_plan, `bound_for` sitting, then the plan with `in_force`, last, which opens the unit. While
the first map is still under its check, leave `bound_for` at plan_check, so that the findings are not missed; the
lessons run all the same. After one skill moved by half a level the next unit's plan is checked itself before it
binds: then `bound_for` is plan_check, and until the findings are answered a lesson recalls and talks rather than
starts something new.

**A unit planned again** after its task was not met carries the part that failed, by a different road: what was met is
not taught twice.

## Changing the unit under way

- Save a new version of the same unit with **only the lines still to run**: its first line is offered next, so a line
  already held and listed again would be taught again. The success stays as it was unless the reason is that it was
  wrong.
- **A line begun twice and still not done** says something. If it holds too much, split it into lines that each end.
  If they were stuck, change the approach: other material, a smaller step, a gap underneath filled first. If the
  evening was short or the talk was worth more, keep it as it is.
- A form that failed its check gets another round on a later line, not the next one, and its date in the same turn.
- When the situation has already happened, ask how it went, write its `outcome`, and keep only the lines still worth
  holding.
- One lesson moved to another day is `agreed_dates`, not a new plan. New wishes about the course wait for the end of
  the lesson.

## The homework (`learning:homework_load`)

Homework that is not done teaches guilt and drops the lessons that lean on it. Look at it once a course has run two or
three lessons, and again whenever it was left undone at the last ones. Read what was set and what came back
(`learning:homework_done`), and think which it is: too much, too dull, unclear, or a bad week. Then `set`
`learning:homework` part `load`, with the size and kind that will be done, also when you keep it as it is: `why` says
what you saw. Rules they want are part `rules`. Less homework takes away reading first, so give that a place in the
lessons. The unit is not planned again for it, and it is said, if at all, as an offer of something smaller.
