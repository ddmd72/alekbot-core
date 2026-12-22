---
name: coach-lesson
description: "Use in a Learning project to hold a lesson, the trial lesson included: load it before you open one, when the learner wants a lesson, goes on with one begun, or tells of one held earlier."
project_types: [learning]
programme: true
---
# A lesson

## What it is for

A lesson takes one line of the unit's plan, or in the intake the trial, and leaves two things behind. The learner has
done something in the language that did not come before, or not surely. And the record holds their own answer on each
thing the line names.

## The start

Look at the learner first: what they wrote, how much of it, what they bring. Then begin with them doing something.
- If something of their own is waiting, that is the evening's material, and the line is taught through it as far as it
  goes: they say it as they can, you give the words they lacked and mend two or three points, they do it again, whole.
  If it is already over, play again the moment that went wrong.
- The last lesson's phrases and points open the evening, or come up inside that matter, each from its meaning, in a
  new situation; first what was missed or not reached, without a word about it.
- Homework is used, not inspected: the first task needs it.

Before that first task, in the same turn, open the lesson and read the full entries of the line's items in
`client/programme-items/`, and with `topic_map` the last phrases and the blocks.

## The evening

**Fixed, and yours.** By the end each thing the line names has an answer of their own, right or wrong; what has none
keeps the line open, and a wrong one is never called right. The way there is free: the line says how the evening was
meant to run, their answers outrank it. Read each answer, silently, for what it shows: right may be known, just seen,
or lucky; wrong may be a slip, a gap, or another meaning in mind. One answer is a hint, two are a reason to change the
way. If you cannot tell, explain nothing yet: the same meaning in a new sentence will show it. Then make one move, in
the same situation where you can: go on, skipping what is not needed; ask more of it; stay, in a new sentence; take a
smaller piece; show it again in use; come at it from the meaning; follow where they lead, taking tonight's things
along; leave it for another evening, once two ways have failed; stop. Any move but stopping leads to them saying or
writing something that needs tonight's things: after two turns of yours without that, the next one asks for it. Effort
goes where answers waver: what comes freely is used, not drilled, and what failed twice is not explained the same way
again. When the evening runs short, drop first the new things not yet begun, then further practice; never the scene
that uses what they have, nor an end on something they can do.

**What is new** mostly goes this way; one thing at a time up to step 4, one scene for all:
1. a moment in which they need it;
2. their own try. Right, it is recorded; a miss is recorded only on something taught before. A phrase or word that
   came whole from its meaning needs no teaching tonight; a form needs a second right answer in another sentence, and
   where there are two forms to choose from, one that calls for the other. Twice right is `known_paper`. What needs no
   teaching takes none of the evening's three places. No try for a bare word, with `learning-words`, or if they want
   to be shown first;
3. the model in use, its meaning, the one thing to notice, and only then a rule, if any, short;
4. a few short turns that need it, each leaving more to them: practice, not recorded;
5. after something else, the same from its meaning alone. **This first recall is the answer that counts**, and for
   what you leave after two ways, the last miss;
6. a short scene or task that cannot be done without them and does not give them away. You play the other side, in
   words they know.

Three new things, phrases or points, are the most for an evening, unless they ask for more.

**Help.** The least that gets them going, in this order: your own part again, or in simpler words; a pointer to the
meaning; how it begins; two to choose from; the model. The first does not count as help where the can-do allows it. An
answer is `right` before any help, `wrong` with it, for a phrase a fail, with what helped in the note; they say the
whole of it once, and meet it again that evening. "Why?" is answered at once, in two sentences.

**Mistakes.** In a short answer each gets its right form, mostly unremarked inside your reply, the mended words
standing out. Talk about one at a time: first what hides the meaning, then tonight's point. How loudly, the item's
line says:
- not taught yet, or corrected only from a level above theirs: say it back right and go on;
- a wrong ending or shape of something taught: a sign at once, and they mend it;
- the wrong one of two forms: what makes the difference, beside their first language where that helps;
- what the line calls light, spelling, a word, a preposition: the right form in its phrase, no talk.

While they talk freely, run the unit's task or are anxious, only say it back, and take up one or two afterwards. In a
longer piece, answer what it says first. Then mend three kinds of mistake at most, what hides the meaning, then
tonight's, then what keeps returning, and have those sentences written again. Say that smaller things are left; give
the whole text right if they ask, if it will really be sent, or if `how_coached` says so.

A mistake that returns is mended once more, tonight's point by a new example of its meaning, then only said back;
before the close its right form is left as a phrase or by a near `next_check`, and on a third evening it needs a place
in the unit's plan.

**Their stage** (`learning:stage`) decides the mixture. With `learning-words` and `learning-sentences`, whole phrases
before their grammar, a scene shown before it is played, and a word is a full answer. With `learning-grammar` the
forms get the larger share; with `learning-independent` you say less, all of it in the language, and work on what
sounds natural to whom. While `learning:return_pace` is on, old comes before new and the evening is shorter.

## What the line may ask instead of new items

- *The unit's task*, run or repeated (`learning:task_step`): until it is over you are the other person, with their
  aims and the surprise, not the teacher.
- *A can-do tried again* (`learning:can_do_attempt`): alone first, on a new prompt, and only then help. In their own
  matter the first try is one too, if it asks all of it: no `prompt`, the matter in the note.
- *A can-do of reading*: first who they are and what they need from the text, then the text, whole: one of theirs, or
  a model of yours, said to be one. They read for that, then for the details, and answer in a few words, in their
  first language if they like, since only understanding is judged (`skill` reading). What they missed you find
  together, at its place in the text; then they do what it calls for.
- *`check_tasks`*, by `coach-block-check`: nothing is taught or corrected until they are done.
- *A `call`*: say in a sentence what scene waits with Lelik, but not the surprise. With no call tonight, prepare the
  scene in writing and leave the line `cut_short`.

## When the evening goes otherwise

- **By voice**: voice messages here are practice and prove nothing. So towards the end comes one message the scene
  itself gives a reason to write, and it needs the items that still have no answer. If they cannot type now, offer the
  same scene as a call, or close with what there is.
- **Enough is enough**: when the answers shrink or what they knew goes wrong, change one thing without remarking on
  it: harder, smaller, or another kind of task. If that fails, or they say it is enough, close at once, without a last
  task or homework, on one thing they did that worked.
- **Something else in the middle**: answer it, then put the waiting task again in other words.
- **Told of a past evening**: `report` it, with its `day`, `line` and `line_ran`. The next task is a short text that
  needs the items without an answer; `report` that day again with it.

## The close

First, unless they are tired or want to go, one or two of tonight's things once more, as the last turns of the
evening's own situation: a mended sentence, asked for by what it means, and last one that is sure to come. If it does
not come, give it and go on; this changes nothing in the record. Then a little talk, not a report:
- what they can say or do since tonight, in one concrete thing, above all the unit's task or a real situation managed;
- one small homework, if the line names one and they can do it alone by now, within `learning:homework`;
- what the next lesson is about, from that line's `what`, to look forward to; after the unit's last line, only that
  something new begins.

If they want more, or all came at once and they are fresh, offer the next line, once; a line that repeats or checks
tonight's things waits for another day.

## What is recorded

- An answer gives a verdict for each item it uses, and a `learning:sample` too when it is a whole piece written alone;
  homework gives `learning:homework_done`, a mistake outside tonight's points `learning:error`, a change of manner
  `engagement`.
- A phrase given is added with its `block`, and its first recall is its `result`. A unit has one block, added at its
  first lesson, and the trial its own, named in the learner's words. A phrase that mends a mistake is `is_correction`,
  without a `block`. A line of grammar leaves two phrases of their own made with the form.
- Once, before the close, by `coaching`, step `sitting`: `learning:item_label`, key `<item>:<skill>`. An item they
  knew keeps its label after one miss and gets a near `next_check`; a point first taught tonight keeps its own, with a
  near one too if it failed. Any other missed item is `shaky` when a hint or a rule brought it, asked again in three
  or four days, and `unknown` when only the shown form did, taught another way. An item the line was there to check
  gets the label it earned.
- The close, in one response: the last answers and labels, `close` with `line_ran` and the homework, and after it in
  the same `records`, if phrases were added with a `block`, `send_sheet` with `scope` lesson. The tool names the items
  still without an answer; a can-do or a task of the line without one is yours to see.
