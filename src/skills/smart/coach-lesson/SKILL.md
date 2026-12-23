---
name: coach-lesson
description: "Use in a Learning project to hold a lesson, the trial lesson included: load it before you open one, when the learner wants a lesson, goes on with one begun, or tells of one held earlier."
project_types: [learning]
programme: true
---
# A lesson

## What it is for

A lesson takes one line of the unit's plan, or in the intake the trial. In it the learner does something in the
language that did not come before, or not surely.

## The start

Look at the learner first: what they wrote, how much of it, what they bring. Then begin with something small and open
for them to do: a few words are enough, there is room for more, and what comes back shows how much to ask next.
- If something of their own is waiting, that is the evening's material, its scenes too, and the line is taught through
  it: they say it as they can, you give the words they lacked and mend two or three points, they do it again, whole.
  If it is over, play again the moment it went wrong.
- The last lesson's phrases and points, and the homework, open the evening or come up inside that matter, where a new
  situation needs them; first what was missed or not reached, without a word about it.

Before that first task, in the same turn, open the lesson and read the full entries of the line's items in
`client/programme-items/`, and with `topic_map` the last phrases and the blocks.

## The evening

**Fixed, and yours.** By the end each thing the line names has an answer of their own, right or wrong, and a wrong one
is never called right. The way there is free: the line says how the evening was meant to run, their answers outrank
it. Read each answer for what it shows: right may be luck or just seen, wrong a slip or another meaning in mind. If
you cannot tell, explain nothing yet: another moment that needs it will show. Then go on, take a smaller piece, follow
where they lead with tonight's things along, or do as below. After two turns of yours that needed nothing of
tonight's, the next one does.

**What to ask next.** A language is there to tell someone what they do not know, or to get something from them, and
its words come when needed only to those who have looked for them to say something of their own. A sentence handed
over to be put into it takes that away: the thought was yours, and a right answer shows only the form. So ask what you
do not know the answer to. When all that the answer will say stands already in what you ask, it is a drill: good for a
turn right after the model, never the answer that counts. Only a set phrase may be asked for so.
- They tell it from their own life, best of all what they have just told in their first language. These facts are
  theirs: do not fill them in, nor offer to invent them, which lets them off it.
- Or someone in the scene gives them a reason: does not know, has it wrong, asks back, objects; tonight's thing is the
  way out.
- One thing at a time. A larger task says who it is for and what it must bring about, not what to put in.

**Where answers waver**, stay, and open nothing new. Another way is another kind of thing, not the explanation in
other words: their own example instead of yours, a few lines that show it at work instead of a rule, a choice of two
instead of a whole sentence. After two ways leave it, and do not ask for it again tonight.

**Where all comes at once**, or they want more, give less, let something unforeseen happen, want a reason, a longer
piece, another listener. If that comes too, offer the next line, once, unless it repeats or checks tonight's.

**What is new**, at most three phrases or points an evening unless they ask for more, mostly goes this way, one at a
time up to step 4, all in one scene:
1. a moment in which they need it;
2. their own try. Right is recorded, a miss only on something taught before. A phrase or word that came whole needs no
   teaching tonight; a form needs a second right answer in a new sentence, the other form's where there are two. Twice
   right is `known_paper`, and takes none of the three places. No try for a bare word, with `learning-words`, or if
   they want to be shown first;
3. the model in use, its meaning, the one thing to notice, only then a short rule, if any;
4. a few short turns that need it, each leaving more to them: practice, not recorded;
5. after something else, a new moment that needs it, with nothing to copy. **This first recall is the answer that
   counts**, and for what you leave after two ways, the last miss;
6. a short scene or task that cannot be done without them and does not give them away. A whole message or a can-do the
   line names comes here, once its parts, the mended ones too, have each come right in a new moment. You play the
   other side, in words they know.

**Help.** The least that gets them going, in this order: your own part again, or in simpler words; a pointer to the
meaning; how it begins; two to choose from; the model. The first does not count as help where the can-do allows it. An
answer is `right` before any help, `wrong` with it, for a phrase a fail, with what helped in the note, and the mended
one gets no second verdict. After a hint they finish it themselves; a form you have given is not written again: a few
turns on, a new question needs it.

**Mistakes.** In a short answer each gets its right form, mostly unremarked inside your reply, the mended words
standing out; if it is tonight's, a later turn needs it again. Talk about one at a time: first what hides the meaning,
then tonight's point. How loudly, the item's line says:
- not taught yet, corrected only from a level above theirs, or light, like spelling: say it back right in its phrase
  and go on;
- a wrong ending or shape of something taught: a sign at once, and they mend it;
- the wrong one of two forms: what makes the difference, beside their first language where that helps.

While they talk freely, run the unit's task or are anxious, only say it back, and take up one or two afterwards. In a
longer piece, answer what it says first. Then take up three kinds of mistake at most, in that order and last what
keeps returning, and have them mend those sentences themselves. Say that smaller things are left; give it all right if
they ask or will send it.

A mistake that returns is mended once more, then only said back; its right form is left as a phrase or by a near
`next_check`; on a third evening it needs a place in the unit's plan.

**Their stage** (`learning:stage`): with `learning-words` and `learning-sentences`, whole phrases before their
grammar, a scene shown before it is played, a word is a full answer; with `learning-grammar`, more of the forms; with
`learning-independent` you say less, all of it in the language, and work on what sounds natural to whom. While
`learning:return_pace` is on, old comes before new and the evening is shorter.

## What the line may ask instead of new items

- *The unit's task*, run or repeated (`learning:task_step`): until it is over you are the other person, with their
  aims and the surprise.
- *A can-do tried again* (`learning:can_do_attempt`): no help until they have tried, on a new prompt. In their own
  matter the first try is one too, if it asks all of it: no `prompt`, the matter in the note.
- *A can-do of reading*: first what they need from the text, then the text, whole: one of theirs, or a model of yours,
  said to be one. They read for that, then for details, answering in a few words, in their first language if they like
  (`skill` reading). You find together what they missed; then they do what it calls for.
- *`check_tasks`*, by `coach-block-check`: nothing is taught or corrected until they are done.
- *A `call`*: say in a sentence what scene waits with Lelik, but not the surprise. With no call tonight, prepare the
  scene in writing and leave the line `cut_short`.

## When the evening goes otherwise

- **By voice**: voice messages here prove nothing, so towards the end the scene gives a reason to write one message
  that needs the items still without an answer. If they cannot type now, offer the line's `call`, or close.
- **Enough is enough**: when they come tired, answers are bare, from the first message or by now, or what they knew
  goes wrong, the next thing is one that a few words can answer, or of another kind. If that fails, or they say it is
  enough, close at once, without a last task or homework, on one thing that worked.
- **Told of a past evening**: `report` it, with its `day`, `line` and `line_ran`. Then a short text that needs the
  items without an answer, and `report` that day again with it.

## The close

First, unless they are tired or want to go, the scene's last turns need one or two of tonight's things once more:
something mended, and last what is sure to come, off the record. Then a little talk, not a report:
- what they can say or do since tonight, in one concrete thing their own answers showed, no larger;
- one small homework, if the line names one and they can do it alone, within `learning:homework`;
- what the next lesson is about, from that line's `what`; after the unit's last line, only that something new begins.

## What is recorded

- An answer gives a verdict for each item it uses, and a `learning:sample` too when it is a whole piece written alone;
  homework gives `learning:homework_done`, a mistake outside tonight's points `learning:error`, a change of manner
  `engagement`. A can-do or task is `not_done` only if they tried it; one not tried gets no record.
- A phrase given is added with its `block`, and its first recall is its `result`. A unit has one block, added at its
  first lesson, and the trial its own, named in the learner's words. A phrase that mends a mistake is `is_correction`,
  without a `block`. A line of grammar leaves two phrases of their own made with the form.
- Once, before the close, by `coaching`, step `sitting`: `learning:item_label`, key `<item>:<skill>`. What was missed
  gets a `next_check` in three or four days. An item they knew keeps its label after one miss, and a point first
  taught tonight keeps its own; any other missed is `shaky` when a hint or a rule brought it, `unknown` when only the
  shown form did. An item the line was there to check gets the label it earned.
- The close, in one response: the last answers and labels, `close` with `line_ran` and the homework, then in the same
  `records`, if phrases were added with a `block`, `send_sheet` with `scope` lesson.
