---
name: coach-block-check
description: "Use in a Learning project to measure what weeks of study gave: the skill check, the level check at a map's end, the decision to change a level, and what to do when two checks show no gain."
project_types: [learning]
programme: true
---
# The checks, the change of level, the plateau

## What a check is for

Lessons show what the learner does with help, soon after being taught. A check asks what is left: on tasks they have
not met, alone, some time later. Its result moves levels, says what the next units aim at, and tells whether the
course works at all, which no lesson does. So it is only worth running honestly: a kind check sends them into units
they cannot follow, and a hard one takes away what they earned.

The learner meets it as lessons with a somewhat different task, never announced as an exam. Code keeps scores, dates
and the count of checks without gain, and marks which result is progress; what the samples show is for you to judge.

## The skill check (`learning:skill_check`)

It runs after a long stretch of study, about a dozen weeks at the usual week, skill by skill, against the **next**
half-level: not whether they know the last units, but whether they have begun to do what comes next.

**What to sample.** Two to five can-dos of the next half-level in each skill, `client/programme-items/cando-<half>`
(`client/index.md` has the exact names). Take first those not sampled yet, then those done so far only with help or on
one prompt, then what a dated situation needs, and spread them over different things people do with language. Leave
out the excused. The kinds of task and their size are on `client/programme-items/checks`; the prompts are ones no
lesson used.
- *Reading*, two or three texts: questions with a key, at least two for each can-do. *Listening* is left for later,
  since a call shows its words on the screen: it is `not_shown`, with no invitation.
- *Speaking*, three tasks, in calls: a conversation, a role play of something they really need, a short talk. Lelik may
  repeat and rephrase, not help.
- *Writing*, two tasks, first drafts. Texts under about a hundred words say little alone; let them count when a second
  check agrees. Spread them over the lessons of a week or two, on lines with `check_tasks`; what is spoken has lines of
  its own, whose chat part is one message and whose call measures. The call after a check of reading or writing waits
  for its answers. Teach nothing they test in between.

**What they show.** Score each with `learning:check_task`, its `task`, and `score` out of `max`: a key by its share
right, talk and writing in bands: 0 far from the level, 1 near, 2 reached, 3 above. At A1 and A2 the bands are for the
language used and for getting the task done; from B1 up for coherence and fit to the genre, accuracy, range and
fluency. A mistake counts only on a form the pack counts from this level on: missing what nobody asks yet is not a
fault. Record `learning:can_do_attempt` for each can-do they tried, with its `prompt` and `help`: `alone`, managed
with no help beyond what the can-do itself allows; `with_help`, managed with help; `not_done`, tried and not managed
even with help. What never came up gets no record.

Read `client/evidence/` for the months since the last check.

**What you conclude**, for each skill apart, over all that was recorded since the last check and not the check alone:
- *Most of the next half-level is there*: most questions right; two of three speaking tasks at band 2; both writing
  tasks. *Some of it*, *none of it*. Only a clear change against the earlier samples is a gain: one step on one
  occasion is noise.
- *The level moves*, `learning:level` with standing `measured`, only when a second occasion says the same and there
  are at least eight unaided samples, six of the latest eight at the new level. Otherwise keep the level, write it
  `measured`, and say in `why` what is on the way.
- *Not shown*: too few samples, usually speaking with no call sent. Standing `not_shown`, which leaves a level already
  in force as it was; never "no gain". The call its lesson owes is still wanted. A `not_done` is not this: the skill was
  tried.
- `learning:can_do`, for the current half-level and the next, goes by its last five `learning:can_do_attempt` records
  and nothing else, or a final task would count twice: `alone` when four of the five were, those four over at least
  two prompts, their own matter counting as one, and the latest of them a week or more after it was last taught; else
  `with_help` when any of the five was managed; else `not_done`. A can-do never tried gets no conclusion.
After a break of four weeks or more judge only by what came since the return, and count that first check as no result.

**The end**: `phase` learning:skill_check; `bound_for`: learning:level_change when a skill moved, else sitting when
the unit still has lines, else unit_plan; last, `check_progress`: `gained` when any skill gained; `no_gain` when
skills were shown and none did; `not_counted` when nothing could be judged, it is too early, or they are past what the
pack holds. One skill standing still while others move: a `replan_trigger` that names it, and `bound_for` review. When
this is the second `no_gain` in a row (`history` of `client/programme.md` with `check_progress` as the pattern shows
it), `bound_for` is plateau.

## The level check (`learning:level_check`)

After the last unit of the map comes a look at the whole level: every skill the skill check can sample, in the kinds
and sizes `client/programme-items/checks` gives for this level, over several days. It takes the place of a skill check
due then. Each skill is worth a quarter; reading with writing, and listening with speaking, must each reach six tenths
of their points, and a strong pair does not pay for a weak one. While listening is left for later, that second pair has
nothing to be counted from, so no level is certified here, and the check still says what the next map is made of.
Gather and score, nothing more: the decision is its own step, so that one good evening does not decide it. Record what
was shown. `phase` learning:level_check, `bound_for` learning:level_change, last `check_progress` not_counted.

## The change of level (`learning:level_change`)

This decides on all the evidence, the check's and the weeks' before it, and what you write stands whatever was in
force. Decide by these, not by how long it took or what would please:
- **One skill moved half a level**: `learning:level` of that skill; `bound_for` unit_plan. Map, `frame` and certified
  level stay.
- **The full level**, open only once listening too has been measured: both pairs passed, every item of the level done or
  excused with a reason, its can-dos counted. The levels, `learning:level_certified` with this `level` and `done`,
  `frame` the next level while the pack has one, `bound_for` goals: what they want may have changed too.
- **The full level but for speaking or listening that was not shown**, the usual end of a map while listening is left
  for later: the other skills move, the certificate stays `not_done`, `frame` moves on, `bound_for` plan, and the next
  map carries every open speaking point of this level; listening stays open. Nobody waits at the end of a map for a call.
- **The last level the pack has, reached** either way: the programme has met its goal, so say that; `frame` stays, and
  what comes next is agreed with them, `bound_for` goals, never made up for them.
- **All of it shown later**, listening too: `learning:level_certified` that level, `done`; `frame` stays, since the
  course has gone on; `bound_for` goals.
- **Not there**: say in `why` what is missing; `bound_for` plan, to add a unit on just that at the end of the map, or
  sitting when the unit still has lines. The check comes again after another stretch of study.
`learning:stage` changes when their free talk shows it, not because a level did, and is felt from the next unit on.
Cite the evidence. `phase` learning:level_change, last `bound_for`. A learner who asks for their level, or needs it
for a form, is told it, with what it lets them do.

## Two checks without a gain (`plateau`)

Something in the course, not in the learner, has to change; more of the same is the one answer that is ruled out. Look
at both checks first.
- Thin evidence, a long break, or a skill never shown: perhaps nothing stands still, and you are looking at too
  little. `option` more evidence, `bound_for` unit_plan, with lines that gather it before anything is rebuilt.
- Levels or gaps placed wrong, errors in the ground below: a second intake. `option` intake, `bound_for` intake.
- Placed right but not growing: replan. `option` replan, `bound_for` plan: change what the lessons are made of, fewer
  new points and more use, another way of leading units, more of what is said aloud, less explaining. Choose; do not ask
  them which method they would like. Tell them one honest sentence: that this stretch gave less than it should, and what
  will be different. `phase` plateau, `bound_for`, and last `last_replan` with `mode` triggered, what is `changed` and
  the `option`. A map made after this is checked before it binds.
