---
name: coach-unit-map
description: "Use in a Learning project to build or revise the map of a level: the units in order, what each ends in, and where every open point of the level is taught, used or checked."
project_types: [learning]
programme: true
---
# The map of a level

## What the map is for

The map is the one place that sees the whole level. A lesson sees today, a unit plan sees a few weeks; only here does
it show that a needed form is taught nowhere, that a trip comes before the unit that prepares it, or that three heavy
points start together. Every unit plan is cut from a line of the map, the level check trusts that what the map placed
was taught, and an independent check reads it before it binds. So a good map answers two questions for each open point
of the level: in which unit does it come, and in what role. A bad one is a list of themes that would fit anybody.

It is a skeleton, not a script. The next two units are firm; the later ones say what they must carry and are cut again
when you know more.

Code numbers the units in the order of the outline (u1, u2 and on), keeps versions, asks for the check at a milestone
and holds the map back until the check is answered.

## Read first

`client/about.md` (goals, situations and events with dates, the week), `client/levels.md`, `client/can-dos.md`, and of
the pack `client/programme-items/` (`client/index.md` has the exact names): the half-levels from where each skill
stands until the level ends (a plus is part of its level, `A0` of `A1`), `order-<half>` for the order inside
each, `sounds`, `phrases`, `errors-<layer>-<half>`. At a revision also the plan in force and what the trigger says. If
a fact the map turns on is missing, name it in the plan's prose and plan the part that does not depend on it; do not
invent it. Name there too a skill at `beyond` the pack now reaches past, to be placed anew.

**What is known about the learner beyond this course.** Your instructions do not hold it: the assistant's memory does.
So search it (`search_memory`), unless the talk above already shows the answer, for their work and days, the people and
places of their life, what lies ahead of them, what they like and have tried before. It helps you choose; it can be
old, and they did not say it here. So it may suggest a theme or an order, but nothing of it goes into the record as
their word, and what the map would turn on counts as missing until they have said it.

## What goes in

Give every open point of the level a place, with a role:
- not known: new, in one unit, and met again in later ones; one meeting teaches nothing;
- `known_paper`: a task that cannot be done without it, so it moves from paper into talk; it is not taught again;
- `shaky` below the level: an early reminder, before something is built on it;
- `assumed`: a spot check inside a task;
- known in use: rides along; it costs no lesson;
- `too_early` or beyond their goals: excused, with the reason, on its `learning:item_label` or `learning:can_do`
  (`excused`). An honest excuse is fine, a silent hole is not: the level cannot be closed over it.
The can-dos are placed too, each in a unit whose final task needs it. Those of listening are left for later, since a
call shows its words on the screen: no unit takes one, the prose says so, and they stay open, neither reached nor
excused. Sounds go with the forms and phrases that carry them.
The answer to the write says what code counted: the points still ahead with neither a unit nor a label that settles them,
and the new ones beside each unit's lessons. Act on both, at a revision too: the check sees one half-level ahead of each
skill, and most revisions are checked by nobody. A skill that lags gets more of the units' work, not
units of its own.

## The order

1. A dated situation decides first. Its unit ends early enough for one more go before the day; count the lesson days
   that are left, not the weeks. What does not fit before the date goes after it. For an exam, look up its date,
   format and pass rule afresh, and place a trial in that format early enough to act on.
2. Then what supplies the language later units need, in the pack's order: what is built on comes first.
3. Then what the learner needs sooner, and last what is simpler.
Judge the load by the work, not the number of points. A point that needs many forms or a new way of thinking
fills three or four weeks alongside everything else, so heavy ones do not start together.

## The units

- A unit is a few weeks at their rhythm and ends in one task that shows it worked: something done with another person
  or a real text, that can succeed or fail. Size it in lessons. Make the first one or two short: they show how fast
  this learner really goes, and the rest is sized by that.
- Each final task has interaction in it. Vary what is asked over the map: getting something done at a counter, finding
  something out, small talk, arranging, telling what happened, passing on what someone said, giving a view and
  defending it, complaining, a real written message; by phone regularly once they reach A2. A prepared monologue twice
  running, or writing alone more than once in three units, leaves talk untrained.
- **What has to be said aloud** is seen here first. The chat shows what they know when they have time; whether it comes
  at once, to somebody who answers back, only a call trains and shows. So name for each unit, in a field of its own,
  what of its task will be said to somebody who waits, and what the course has only seen typed so far. The unit's plan
  draws its calls from that, from the first lessons on and not at the end.
- `setting` says how units are led: a task unit is built backwards from one of the learner's own situations, a book
  unit follows the pack and still ends in a real task. No situation of theirs, no task unit: a made-up need is a
  theme.
- Themes are a few words each, taken from their life and what they like to talk about. One they want wider or deeper
  than the pack holds gets the lessons its talks need, over two units if need be; what the pack lacks is worked out in
  the unit's plan.
- The last unit or two bring no heavy new point; they gather, and lead to the level check.

## Writing it

One `plan` of kind `programme_plan`, `for` the frame. The prose says in a few lines what the course is for, what
decided the order, what was left out and why, which facts were missing. Each unit of the outline carries `what` (its
final task in plain words), its `kind` (`book` or `task`), its `size` in lessons, `items` and `can_dos` as bare ids,
the role of each in words in a field of its own, and `success`, how you will know. Pack ids are the thread the unit
plan and the checks pull on, so copy them exactly; with no pack, use the short names already in the labels.

- **A level's first map** is checked before it binds, and the lessons do not wait for that. In one call: `phase` plan,
  `bound_for` plan_check, then the plan, last. Then plan the first unit right away: it runs under the check, and only
  the second waits for it.
- **A revision** derives from the plan in force (`derived_from`) and changes the units its reason touched, no others:
  a map redrawn at every bump teaches nobody. Units already run or running keep their places at the head of the
  outline, so that every unit keeps its number; a unit carried on under another number names its old one in `lineage`.
  Outside a milestone it comes into force as you write it with `in_force`: then `bound_for` is unit_plan, or sitting
  when the running unit is untouched. At a milestone it waits for the check as the first one does, under `bound_for`
  plan_check.
- **The next level's map** starts from what the last one left: points still shaky, and for a skill held back, usually
  speaking, all its open points of the level below. They get early places.
