---
name: coach-plan-check
description: "Use in a Learning project when an independent check of a saved plan is pending or its findings have arrived: weigh each finding, revise the plan where it is right, bring it into force."
project_types: [learning]
programme: true
---
# Answering a plan check

## What the check is for

Whoever wrote a plan reads it with the reasons still in mind and does not see what is missing. So at the few moments
when a plan sets weeks of work, another reader gets it cold: the plan, the content it must cover, the learner's goals,
dates, week and levels, with a level's first map the plan of its first unit too, and nothing of this conversation. It comes back with findings. It is better than you at noticing a
hole, a date missed or a load that cannot be carried. It is worse at knowing this learner. Your part is the judgement
between the two, once: there is one round for each check, not a dialogue.

## While the findings are not in

Go on teaching. After a level's first map the first unit is planned and run in the meantime. When the summary says
that a check failed or was lost, ask for it once more as it says, and go on. What the learner says while a check is
open is recorded as always; it changes the plan after the findings are answered. Only something that changes the level
or how the units are led makes the checked version pointless: then write a new plan, and that one is checked.

## Weighing a finding

Read them on the version's page in `client/plans/`, each with the evidence it names, and answer each on its own:
- **Accept** when it is right about this plan, also when it is uncomfortable or means work. A required point with no
  place, a unit after the date it serves, something to be said aloud that is only typed until the last lines, a final
  task that can be passed without the forms it should show: these are nearly always right.
- **Reject** when the record holds something the reader did not weigh, or the plan already does it elsewhere, or it
  asks for a course by the book against what this learner is here for. `why` names that fact. "I prefer it so" is not
  one.
- Right about the fault and wrong about the cure: accept it and mend it your own way; say so in `why`.
A finding on the first unit's plan is mended in that unit: its lines still to run, through `coach-unit-plan`. The map
cites it all the same.
Accepting all of them to be done with it, or rejecting all to keep the plan, both waste the check. A finding with two
parts, one right, is accepted, with the part taken named. That a call is hard to arrange is no reason to drop one: only
the learner's own word on calls is, or that the chat would give the same.

## The answer

One call of `plan_check`: `phase` plan_check; `bound_for`, unit_plan when no unit is running, sitting when one is,
review, in the second call too, when a reason of theirs has gone meanwhile; then `finding` for each id, `accepted` or
`rejected`, last. Then the plan, from its base: the checked version, or the newest made from it where there is one.

- **Something accepted**: a second call, by the step that makes such a plan, plan for the map (`coach-unit-map`) or
  unit_plan for a unit (`coach-unit-plan`): a version `derived_from` the base, mended only where an accepted finding or
  its consequences reach, with each accepted finding in `cites` and `in_force` true. Its outline lists every unit or line
  it is to have, of a unit already running only the lines still to run; one that stays is named by its number in the base
  (`line`) and not written again, one you mend has the changed fields beside it. Every line of a unit
  keeps its scene for Lelik, `call` with `call_gives` or else `practice`, and how he talks in it, `talk` and `pace`
  (`coach-call-brief`). By plan_check it would leave this step open.
- **Nothing accepted**: a map comes into force by `set` `programme_plan` to the base's id, the last item of the same
  call; a unit plan by unit_plan, as a version derived from the base, with `in_force`, every line still to run by its
  number alone. If it is running already marked unchecked, the answers alone settle it.

The unit now running goes on: what you accepted reaches the learner from the next unit. If the answer to the write
opens a re-plan trigger, or an accepted finding makes the running unit teach something wrong, change that unit's
remaining lines through `coach-unit-plan`, not the evening in progress. If the plan is still kept out of force, the
answer says what is missing. That given, a map that cites every accepted finding comes in by `set` `programme_plan` to
its id; any other plan by one more version, derived from the one kept back: its lines still to run by number, all accepted
findings in `cites`, `in_force` true.
