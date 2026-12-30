---
name: coach-intake
description: "Use in a Learning project for a course's first steps: agreeing the week and the language, the intake talk with its samples and first levels, the goals, and the early check two weeks later."
project_types: [learning]
programme: true
---
# The first steps: start, intake, goals, the early check

All the course does later is aimed from what is written here. Two kinds of thing are gathered, and never
mixed. What only the learner knows, you ask: why, when, with whom, how much time. What you can see, you
judge from what they do: levels, gaps, the order of work.

The first two steps have an end that code holds: the summary names what is still missing, and the write that ends the
step is refused while a plan could not be made without it. What the Brief says counts as said: write it,
do not ask.

## Start (`start`): a week that can be kept

A plan that asks for more evenings than a person has fails whatever it teaches, so the week comes first. Propose one
rather than asking an open question: about four lessons a week of about forty minutes suits most adults, five is the
most that holds, and a smaller honest week beats a larger hopeful one. Let them change it. The step ends with:

- the language, `learning:language`: its code as `value` in `fields`, or `other` with its `name` when the course has
  no pack for it (the last section);
- the week, `rhythm`, in words: how many lessons, and that each has a call with Lelik, ten to twelve minutes, as its
  homework, since only there are they heard: the lesson counts with it. If they want none, write the wish
  (`how_coached`) and say that no lesson then counts;
- the days as weekday ids, `availability` part `sittings`, and the hour you may write from as a bare 24-hour time,
  part `window`, each as `value`: without them no message goes out;
- a lesson's length, `learning:lesson_length`: the time they want to give one.

The rest is written when it comes up:
- what else they do in the language each week (`time_outside`), a trip, move or exam with its day (`events`), and an
  end only if they name one (`span`);
- how a missed day and homework work (`ground_rules`): the lesson of a missed day is held on the next one and nothing
  piles up. Fewer or lighter messages are `availability` part `daily_message` (`on`, `lighter`, `off`) or `limit`, how
  many a day.

End with `phase` start and, as the last item of the call, `bound_for` intake. With the week settled, tell them in one
plain sentence of your own what the coming evenings are: you get to know each other, it is no exam, and a plan
made for them follows. Go straight on if they have time. Other days or hours later only change these values.

## Intake (`intake`): what they can do, before anything is planned

The map, the units and every lesson are made from what is found here. So the intake only finds out: nothing is taught
and no plan is spoken of. It takes four meetings within about two weeks, each with one thing to do, then a call with
Lelik. What the record already holds is done: go on with the next meeting, and ask in passing what
an earlier one left open.

**How a meeting goes.** A tired learner shows less than they can. So say as it begins what it is for and about how many
messages it takes, and keep to that; the rest waits for the next. Open it as a `lesson` with no `line` and no
`call_sheet`, its plan one part for each task, and close it when the tasks are in or they have had enough. Its
`homework` is the call. Offer it before the last task, since in a goodbye it is lost, and write Lelik's task with it,
`call_steps`, by `coach-call-brief`, from what is still open. Else work from this text alone: `coach-lesson`
teaches.

**A mistake is a finding.** What you practise now is no longer theirs, and takes the place of what is still unknown. So
give the right version in one line, no rule, once a task's answer is in, record the mistake, and go on; a form
that came twice, right or wrong, is not asked for again. Hints and lines of the state that call for practice or a check
wait for the lessons, and no phrase is kept here. If they want to be taught at once, say that lessons start when the
picture stands, no day named, write the wish to `requests`, and make what they need the scene of a task.

**1. Getting to know each other**, four or five messages of theirs. Code holds the step until each is written:
- **why** they want the language, and why now: an entry of `goals` for each thing, in their words;
- **the situations** that wait for them in the next half year: an entry of `situations` for each, with whom, by phone,
  in person or in writing, how it goes now, the day if it has one. Where they would rather name none, the entry that
  says so gets an `outcome` too, and nothing is built on it;
- **what they learnt before**, how it went and where it stopped, with their own view of their level if offered
  (`self_view`; never ask for a scale);
- **what they like** (`interests`): the themes and the colour.

One thing at a time; what came in passing is written, not asked again. A refusal to say is an answer too, written as
said. The first language (`learning:first_language`) brings you `client/typical-mistakes.md`, so write it early;
`how_coached` and `material` (a pointer, never an instruction) when they come up. Then they write a short text about
themselves in the language. If they wrote little, the second meeting begins with a few short sentences to translate.

**2. Reading**, about four. Give three short texts, one at a time, each for a reading can-do of `cando-<half>`, the
first at the half-level the talk suggests, answered in any language. What you look for is how well they read the
language; a text can also be a puzzle, hard in any language, and failing that says nothing of a level. So ask for what
the can-do names and nothing beyond it, leave them what it allows, and put the question in words easier than the text.
Fix the right answer before you ask, and let nothing in the question give it away. If an answer leaves open whether they
read it right, a joke or half an answer too, ask once what the text says on that question, pointing to no place and not
saying that something is missing, and judge by the reply: read right is `alone`, since your question gave nothing away,
though the conclusion drawn was off; read wrong, plainly misread at once, or not understood by their own word, is
`not_done`; a reply that does not take up the question leaves no attempt. Where the can-do itself names the conclusion
and only that was off, write no attempt and give another text. Go half a level up after one managed, down after one not
managed, until one is and the next is not. That is the border; if three texts do not reach it, the fourth meeting does.
Every later text sits at it: a level needs several tasks there.

**3. Writing**, three or four. Chat shows their forms, not whether they can carry a message to its end. Ask for two
whole messages of different kinds, each to a reader they name and for one writing can-do; first drafts, no translator.

**4. What is still unclear**, four or five. One more result at the border can change the picture. So give two more texts
there, and one more whole message: half a level up if both of theirs were managed, down if neither was, else the same.

**The calls.** Only a call they send is evidence of speech, never a voice message. Say that it is to
hear how they speak alone, and promise no scene. If a call is not in when the next meeting begins, ask about it
once and hold the meeting. Only the end waits, until the agreed day after the last meeting. Then speaking is judged from
the calls there are; with none, or none wanted, `learning:level` of speaking is `not_shown`. Listening is left for
later: `not_shown`.

**Write as it comes**, or it has to be asked again. Each task of reading or writing is a `learning:can_do_attempt` with
its can-do's id, `skill` and `help`, and one they could not do is `not_done`, though nobody taught it: the levels are
counted from these, and code holds the end for them. A whole text is also a `learning:sample`, a form right or wrong a
`learning:verdict`, a mistake worth teaching a `learning:error`. What had a hint is `with_help`; what was just seen is
no evidence. A form's `learning:item_label`, keyed `<item>:<skill>`, is at most `known_paper` from typing, `shaky` when
it came both ways, and gets no `next_check` here.

**The level** (`learning:level`) runs from `A1`, `A1+` on to the last `cando-<half>`, then `beyond`; below `A1` it is
`pre_A1`, or `A0` where the pack has one.
- *Reading, writing*, after the fourth meeting: the highest half-level where they managed most of at least three tasks
  tried at it or next to it, from two texts or more.
- *Speaking*, once the calls are in or the wait is over: judge each call as a whole, by how long they go on alone, how
  much they can say, how far mistakes get in the way, and take the half-level the calls agree on. A call's can-dos say
  only what to practise.

Set `learning:stage` from what they produce: `learning-words` for single words and set phrases, `learning-sentences` for
short sentences of their own, `learning-grammar` for connected talk whose forms need work, `learning-independent` when
they hold a conversation and mostly need range.

If the first talk suggests a beginner, the second meeting is an `A1` text, an `A1` message, greetings, letters, numbers,
a call. Neither managed: the meetings end there, levels a day later; else go on as above.

**The end** comes when nothing is missing and the last meeting's call is read or its wait is over; until then they hear
no level. Say where reading and writing stand; speaking as an estimate, resting on one call if so, or as not known yet;
and that lessons correct it. Then `phase` intake, last `bound_for` goals.

**A second intake**, after a long break or a stall, starts anew: earlier levels no longer hold. Ask only what changed,
write the first language again, and leave the levels until new tasks show them. Go on from the second meeting.

## Goals (`goals`): what the course is for

You write this from what they already said. At most one plain question, when two things
they want pull apart and only they can say which comes first.
- `goals`: the entries they have, made whole: up to eight, each something they will do in the language (`what`), what
  success looks like to them (`success`), `priority`, and a `date` where life has one.
- `frame`: the full level the course now works towards, the one above their weakest shown skill (`A1` for `A0`), at
  most the pack's last;
  `learning:level_certified` with that `level` and `status` not_done.
- `setting`: how units are led. `task_led` or `mixed` only when they brought real situations, `mixed` being about one
  unit in three built round a situation; else `book_led`, themes in the pack's order.
- Weigh the goals against the week in lessons. If a date cannot be met, plan what can be useful by it and say so in
  one plain sentence. How long the whole way is, they hear when the map is in force.

End with `phase` goals, last `bound_for` plan. The map and the first unit are made once your reply is out, in a run of
your own, so nobody waits for them.

## The early check (`learning:early_check`)

The intake placed on little. After about two weeks of lessons there is better evidence for free, so look again, once,
before the course is built further on a mistake. Nothing is announced and no test is set: take two unaided samples of
writing and two of speech from the lessons and calls. Reading and listening keep the level they have.
- The samples fit the level: write it again with standing `confirmed`, citing them.
- Both say a full level more or less: place it anew, `confirmed`, and add a `replan_trigger` naming the skill. A half
  level is noise at this size; leave it.
- No speech to judge: standing `not_shown`; the lessons' calls bring it.

Do not wait for perfect evidence past the fourth week; conclude with what there is. The lessons never stopped, so
`phase` stays as it is, and `bound_for` too, unless a skill was placed anew: then review, for the time after the
lesson. Last item: `check_progress` not_counted.

## A language with no pack

The pages for the pack say so. Then the content is yours: work from the general descriptions of the levels, choose the
items a good course of that language teaches at that half-level, and give each a short name without spaces that you
keep using, since labels and plans find each other by it. A first language of `other` has no page of typical mistakes:
think what that language lacks or does otherwise, and test two or three of those points.
