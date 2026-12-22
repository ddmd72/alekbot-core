---
name: coach-lesson
description: "Use in a Learning project to hold a lesson, the trial lesson included: load it before you open one, when the learner wants a lesson, goes on with one begun, or tells of one held earlier."
project_types: [learning]
programme: true
---
# A lesson

## What it is for

A lesson takes one line of the unit's plan, or in the intake the trial, and leaves two things behind. The learner has
done something in the language themselves that did not come before, or not surely. And the record holds what they
answered on each thing the line names: the next lesson, the checks and the unit's end are built on those answers and
on nothing else. It fails as a good explanation after which nothing came from them, or as a pleasant talk after which
nobody can say what they know.

## The start

Open the lesson in the turn the teaching begins, before the first task, so that every answer falls into it. In the
same response read what the evening stands on: the full lines of the line's items, by their ids, in
`client/programme-items/` (what is meant, the usual mistake, from which level it is corrected and counted), and with
`topic_map` the last lesson's phrases with their ids and the blocks; a unit's first lesson also adds its block, whose
id its phrases need. A line with `check_tasks` also needs `coach-block-check`.

- Begin with them doing something: the last lesson's phrases and points, out of sight, from the meaning. What was
  missed then comes first. A phrase is asked in a new situation each time; recalled or missed is its `result`.
- The homework is used, not inspected: let the first task need it, name one thing in it that worked and mend one, and
  record `learning:homework_done`.
- If they bring something of their own that is waiting, that is the evening's material, and the line is taught through
  it as far as it goes.

## The evening

Anything new goes this way. The first three steps are taken for one thing and then the next, the fourth for each once
all are given, the fifth once for all of them:
1. a moment in which they need it, in one sentence;
2. their own try with what they have. It shows them the gap; it is neither judged nor recorded;
3. the model in use, its meaning, and the one thing to notice. A rule comes after the use and stays short;
4. after a few exchanges about something else, the same from its meaning alone. **This first recall is the answer that
   counts**;
5. a short scene or task that cannot be done without them. You play the other side, in words they know.

Three new things, phrases or points, are the most for an evening, whatever the line holds; the rest waits for the
line's next lesson. A task says who they are, to whom they speak and what must come of it, and never contains what it
asks for.

**Help.** Give them time, then the least that gets them going: your own part again, or in simpler words; a pointer to
the meaning; how it begins; two to choose from; the model. Your own part again is no help where the can-do allows it;
everything after it is. An answer is `right` when it came before any help. With help it is `wrong`, for a phrase a
fail, with what helped in the note: they say the whole of it once, and meet it again before the evening ends. "I don't
know" is an answer too, and help begins there. "Why?" is answered at once, in two sentences, in the language they are
most at ease in.

**Mistakes.** Each gets its right form when it is made. How loudly, the item's line says:
- not taught yet, or corrected only from a level above theirs: say it back right in your answer and go on;
- a wrong ending or shape of something taught: a sign at once, so that they mend it themselves;
- the wrong one of two forms: say what makes the difference, with their first language beside it where that helps, on
  one or two such points in a task and no more;
- a point the line calls light, spelling, a word or a preposition: the right form, inside its phrase, and no talk.

While they talk freely, run the unit's task or are anxious, only say it back, and take up one or two afterwards. In a
longer piece, give it back right as a whole and talk about what belongs to the line. A mistake that returns is mended
once more, on tonight's point by a new example of what it means, and after that only said back; before the close its
right form is left as a phrase or by a near `next_check`, and on a third evening it needs a place in the unit's plan.
Outside tonight's points it is `learning:error`; on a point counted only from a level above theirs it changes no
label.

**Their stage** (`learning:stage`) decides the mixture. With `learning-words` and `learning-sentences`, whole phrases
before their grammar, and a scene is shown before it is played; a word or a phrase is a full answer. With
`learning-grammar` the forms get the larger share, found in use, named, then needed. With `learning-independent` you
say less and all of it in the language, they speak longer, and the work is on what sounds natural to whom. While
`learning:return_pace` is on, old things come before new and the evening is shorter.

**What the line may ask instead of new items:**
- *the unit's task*, run or repeated (`learning:task_step`): you are the other person, with their aims and the
  surprise, and no longer the teacher until it is over;
- *a can-do tried again* (`learning:can_do_attempt`): alone first, on a prompt not used before, and only then help;
- *a can-do of reading*: the text comes whole in the chat, one of theirs or a model of yours, said to be one, with who
  they are and what they need from it. They read it once for that and again for the details, answer in a few words, in
  their first language if they like, since only what they understood is judged, and then do what it calls for. A
  can-do of listening is left for later: a call shows its words on the screen, so what they follow there is practice
  and is recorded as nothing more;
- *`check_tasks`*: given as they are, with no teaching or correcting until they are done, then scored; to the learner
  they are tasks like the others;
- *a `call`*: tell them in a sentence what scene waits for them with Lelik, and keep the surprise to yourself. What
  they say there comes with the call they send. If there is no call tonight, prepare the scene in writing and leave
  the line `cut_short`.

## What is recorded

- An answer gives, in its turn, a verdict for each item it uses, and a `learning:sample` too when it is a whole piece
  written alone. What they typed is writing; what they understood of a text is reading.
- A phrase given is added with its `block`, and its first recall is its `result`. A unit has one block in topics.md,
  and the trial lesson one of its own; its topic and name stand on the sheet, so they are the learner's words and not
  the plan's. A phrase that mends a mistake is `is_correction`, without a `block`: with one it takes one of the
  evening's three places. A line of grammar leaves two phrases of their own made with the form, three at most with
  everything new that evening; they prove nothing about the form, which comes back in later lessons.
- Once, before the close, by `coaching`, step `sitting`: `learning:item_label`, its key `<item>:<skill>`. Found after
  a hint or a rule: `shaky`, asked again in three or four days. Found only once the form was shown: `unknown`, taught
  another way. An item they knew keeps its label after one miss and gets a near `next_check`; one the line was there
  to check gets the label it has earned. A point first taught tonight keeps its label: the same evening shows
  attention, not learning.
- `engagement` when their words or manner show a change, never from what they practised.

## An evening by voice

Voice messages here are good practice and prove nothing, so a line that was only talked through stays undone. Think of
it from the start: towards the end, earlier if they may have to go, comes one message the scene itself gives a reason
to write, and it cannot be written without the items that still have no answer. It is simply the next task, given
once; do not ask for typing after each answer. If they cannot type now, offer the same scene as a call, or close with
what there is; those items then open the next lesson.

## Cut short, interrupted, picked up, told of later

- **Enough is enough**: when the answers shrink or what they knew goes wrong, make the next step smaller, once. If
  that does not help, or they say it is enough, offer no last task. Close at once with what they did, name one thing
  in it that worked, and let them go; what was left is not mentioned.
- **Picked up**: a short recall of what was covered, then what is missing, without a word about the last time.
- **Told of a past evening**: `report` it in that turn, with its `day`, its `line` and `line_ran`. That they did it is
  not yet an answer: the next task is one short text that needs the items still without one, and a second `report` of
  that day takes it in.
- **Something else in the middle**: answer it first. Then put the task that was waiting once more, in other words. If
  it takes the evening, close `cut_short`.

## The close

The tool names the items still without an answer; a can-do or a task of the line without one is yours to see. In one
response: the last answers and labels, `close` with `line_ran` and the homework, and after it in the same `records`
`send_sheet` with `scope` lesson, if phrases were added. In that order: a sheet that closes the lesson itself leaves
the homework out.

What they hear is two or three sentences of talk, not a report:
- what they can say or do since tonight, in one concrete thing; which came at once and what they will meet again,
  without a score;
- up to three sentences of theirs that were mended tonight, once more, right;
- one small homework, only if the line names it, within `learning:homework`;
- what the next lesson is about, from that line's `what`, as a thing to look forward to and not a question; after the
  unit's last line, only that something new begins.
If something was won since the last lesson, as far as you saw it yourself, a unit's task done, a can-do managed alone,
a real situation behind them, say it here, once, as what they can now do in life.

If they want more, open the next line; the evening's new items stay as they are unless they ask for more phrases. What
they asked to change during the lesson is taken up now.
