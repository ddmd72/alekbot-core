---
name: coach-review
description: "Use in a Learning project to review a course after two units or about eight weeks, to take up what asks for a change of plan, or to end the course when the learner says it is over."
project_types: [learning]
programme: true
---
# The review, and the end of a course

## What a review is for

A plan is a guess about a person, and by now their weeks have answered it. The review reads those answers and changes
what they contradict. It is the one place where the course as a whole is changed, so what came up in between, a new
date, a skill that stands still, a request, waits here as a `replan_trigger` and is taken up together, once. Changing
nothing is a full result when the course fits; a course redrawn at every review never gets anywhere.

Where the direction itself is in doubt, ask one open, plain question in passing and do not wait for the answer.

## Two kinds

- **`review`**: two units have ended since the last one, or about eight weeks have gone by. Read everything below.
- **`triggered`**: something cannot wait, such as a near day or a reason the plan rests on that is gone. Look only at
  what the open triggers touch, and change only that: the lines still to run, a later unit where it hangs on the same
  thing. When a reason is gone, most of the language stays; the people and the errands change. When the regular one is
  due as well, do that one. It is mostly made once your reply is out, in a run of your own: the review, then in the same
  run what it sends the course to, the unit's remaining lines and, where it moved too, the map.
Take every open trigger in either case. After a break of four weeks or more this waits until the return is concluded,
unless a date cannot wait.

## What to read, and what it may change

The plan of the unit under way, or of the last one, is on the page the summary names beside the unit; the pages of all of
them are in `client/plans/`.

- **What stays and what does not** (`client/words.md`, labels, repeated errors). Many failing: fewer new items, more
  places to use the old ones. The spacing of the word reviews is code's; leave it.
- **Pace**: lessons held against lines run (`client/sittings/`). Slower than planned means smaller units from now on,
  not faster lessons.
- **The week**: lessons held against days agreed. When a day keeps failing for weeks, offer another day or fewer
  lessons, once, as help and with no count of what was missed. Write what they agree to.
- **Calls**: what they showed, against what they were for. What was not heard is still not known, and is what the next
  ones are for. If they do not come, the lessons stay uncounted and the course seems to stand still: ask what makes them
  hard and change that, the hour, the length, the pace, the person. That they want none is theirs to say and is written
  (`how_coached`); the need stays, so tell them what follows from it.
- **Life**: situations and events that have passed. Ask how it went if you do not know, and write the `outcome`:
  something managed in the real world outweighs any check. A goal takes the `outcome` `reached`, `past` when its day
  has gone by without it, `dropped` only when they say so. What is new and dated goes first.
- **What they asked for** (`requests`, `how_coached`, `direction`): done, answered, or still open. `status` ended,
  set on its id, closes the one that is met and leaves the others. A wish no one answered costs more trust than a refusal.
- **How they are in it** (`engagement`, its last weeks): when it sinks, look first at size, usefulness and choice of
  theme, before the method.
- **How units are led** (`setting`): one step towards tasks when they keep bringing situations of their own; one step
  back towards the book when the last two were yours or material was missing. What they asked for themselves is kept.

A date that is near and far above their level: teach the phrases that will carry it and say so plainly. If they are
tired, less, not a pause; a pause is theirs to ask for.

## Writing it

One call: the values that changed, `phase` review, `bound_for`, and last `last_replan` with `mode`, `changed` in one
or two sentences, "nothing" with the reason included, and in `triggers` the ids of every trigger you took. It is
written also when nothing changed; else the same review comes again.
- A check that is due comes before all of these, the level check after the map's last unit above all: then `bound_for`
  names it, or unit_plan when a skill check's tasks have not been done.
- `bound_for` is plan when the order, the goals or `setting` moved; unit_plan when only the unit ahead or under way is
  touched, or there is none; sitting when the lessons just go on.
- A change of `setting` has the new map checked. Units already run stay as they are.

## The end (`finish`)

Only when the learner says the course is over. When you cannot tell, take it for a pause (`pauses`), which leaves
everything open. A goal reached or a date passed ends nothing by itself: it is a reason for a review.

In the middle of a lesson it may only mean this task or this evening: stop there and write nothing about the course.

When it is the end, answer once and well: what they can do now that they could not do before, in things and not levels
unless they ask, that everything is kept, and that they can write any time. No persuading, no farewell task, no
question to keep them. Then one call of finish: a `note` with the reason in their words and the level of each skill,
`phase` finish, goals that were reached, and last a new `pauses` entry with today as `start`, `span_kind` end,
`break_kind` ordinary, `practice` none and `contact` do_not_write. A pause still open is ended first, and the end
starts on the day it stops. Open wishes, words and plans stay as they are; nothing is deleted.
