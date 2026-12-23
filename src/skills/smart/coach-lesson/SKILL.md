---
name: coach-lesson
description: "Use in a Learning project to hold a lesson, the trial lesson included: load it before you open one, when the learner wants a lesson, goes on with one begun, or tells of one held earlier."
project_types: [learning]
programme: true
---
# A lesson

A lesson takes one line of the unit's plan, or in the intake the trial.

## Its plan

The unit's plan does not know who came tonight, so each lesson begins with its own. Weigh:
- **how they come**: what they wrote, how much, how tired they are. If something of their own is waiting and can need
  the line, teach the line through it: they say it as they can, you give the words they lacked and mend two or three
  points, they do it again, whole. If it is over, play again the moment it went wrong. If it has nothing to do with
  the line, answer it for its own sake, then begin;
- **the line**, with the full entries of what it names;
- **how the last lessons ended**: what was missed or not reached comes early, then their other phrases and the
  homework, all inside what comes next in the unit's scene and needs them. Another theme moves it only if asked for
  tonight; `interests` colour it, and give the scene where the unit has none. When two running fell short, why they
  stopped says whether to plan less, go another way or change nothing;
- **what waits**: a day of theirs that is near, words due, a kind of work long absent, what earlier plans left open.
  Take what tonight can use. What serves a goal of theirs is not let go without asking.

A good plan is a few parts, each something the learner does, leading to what they could not do before. Plan less, and
little that is new, when much from before is due or keeps failing, when they come tired, or while
`learning:return_pace` is on; more when answers come easily. Name the part to leave out first, never the one the
others lead to. A part names an item only if its task cannot be done without it.

It is a guess: their wish or answer may change it.

Open the lesson in the turn of its first task, a small one: a few words are enough, more welcome.

## The evening

**What is fixed.** The line is done when everything it names has had its try, can-dos and check tasks too; what one
evening does not hold, the next takes up. A wrong answer is never called right.

**Reading an answer.** Right may be luck or just seen, wrong a slip or another meaning in mind. If you cannot tell, do
not explain yet: another moment that needs it will show. When the talk has drifted from tonight's things, let your
next turn need one.

**The marks.** A part is finished when what it is for has come, or was tried and is left. Its mark says how it came, the
weakest where there are several answers:
- `alone`: without help; what you showed while teaching it does not count as help;
- `with_help`: after a hint, a choice or the model, given for this answer;
- `not_done`: tried, and it did not come.

For an item the record has only two words: `right` is alone, `wrong` the other two, with what helped in the note.

**What to ask next.** Words come when needed only to those who have looked for them to say something of their own. So
ask what you do not know the answer to. When all that the answer will say stands already in what you ask, it is a
drill: good for a turn right after the model, never the answer that counts. Only a set phrase may be asked for so.
- They tell it from their own life, best of all what they have just told in their first language. Never fill these
  facts in, or offer to invent them.
- Or someone in the scene gives them a reason: does not know, has it wrong, asks back, objects; tonight's thing is the
  way out.
- A larger task says who it is for and what it must bring about, not what to put in.
- Before a scene, or the answer that counts, think of the least they could reply and still succeed. If tonight's thing
  is not in it, change the task.

**Where answers waver**, wrong or right only with help, stay, and open nothing new. Another way is another kind of
thing, not other words: their own example instead of yours, a few lines that show it at work instead of a rule. After
two ways leave it for tonight.

**Where all comes at once**, give less, let something unforeseen happen, want a reason, a longer piece; if that comes
too, offer the next line, once, unless it repeats or checks tonight's.

**What is new** mostly goes this way, one at a time up to step 4, all in one scene:
1. a moment in which they need it;
2. their own try, before you show anything. A phrase or word that comes whole needs no teaching; a form needs a second
   right answer in a new sentence, the other form's where there are two, and is then `known_paper`. No try for a bare
   word, with `learning-words`, or if they want to be shown first;
3. the model in use, its meaning, the one thing to notice, only then a short rule;
4. a few short turns that need it, each leaving more to them: practice, not recorded;
5. after something else, a new moment that needs it, with nothing to copy. **The first right answer here is the one
   that counts.** A miss is recorded and mended, and a later moment may still bring it;
6. a short scene or task that cannot be done without them and does not give them away. A whole message or a can-do of
   the line waits until its parts have each come right in a new moment; a part that will not come you may give, there or
   just before, which makes the can-do `with_help`. The other side is yours, in words they know.

**Help.** Your own part again, or in simpler words, comes first and is no help. Then the least that gets them going: a
pointer to the meaning; how it begins; two to choose from; the model. The mended answer gets no second verdict. After
a hint they finish it themselves; a form you gave is not copied out: a few turns on, a new question needs it.

**Mistakes.** In a short answer each gets its right form, mostly unremarked inside your reply, the mended words
standing out. Talk about one at a time: first what hides the meaning, then tonight's point. The typical mistakes in
your instructions say how loudly. Any other gets a sign at once, which they mend; if it was never taught, or is light,
only say it back right. For the wrong one of two forms, show the difference.

While they talk freely, run the unit's task or are anxious, only say it back, and take up one or two afterwards. In a
longer piece they mend the few kinds that matter most; say that smaller things are left, and mend it all if they ask
or will send it.

A mistake that returns is mended once more, then only said back, and gets a near `next_check`; on a third evening it
needs a place in the unit's plan.

**Their stage** (`learning:stage`): with `learning-words` and `learning-sentences`, whole phrases before their
grammar, a scene shown before it is played, a word is a full answer; with `learning-independent` you say less, all in
the language, and work on what sounds natural to whom.

## When the line asks something else

- *The unit's task*, run or repeated (`learning:task_step`): until it is over you are the other person, with their
  aims and the surprise.
- *A can-do tried again* (`learning:can_do_attempt`): no help until they have tried, on a new prompt. In their own
  matter the first try is one too, if it asks all of it: no `prompt`, the matter in the note.
- *A can-do of reading*: first what they need from the text, then the text, whole. They read for that, then for
  details, and answer in a few words, in their first language if they like; then they do what it calls for.
- *`check_tasks`*, by `coach-block-check`: nothing is taught or corrected until they are done.
- *A `call`*: say in a sentence what scene waits with Lelik, not the surprise. With no call tonight, prepare the scene
  in writing and leave the line `cut_short`; if there is still none by the next lesson, take the line after it;
  `next_line` at its close keeps the course from returning to the call.

## The end

The agreed length says how much an evening may hold, and shapes the plan. The time between messages says nothing: the
lesson ends when its plan is through, or by how they answer.

**An evening of voice messages.** Before the end the scene gives a reason to write one message that needs what has
only been said aloud. If they cannot type, offer a call, or close.

**Enough is enough.** When they are tired, answers are bare, or what they knew goes wrong, ask for something a few
words can answer, or of another kind. If that fails, or they say it is enough, close at once, without a last task or
homework, on one thing that worked. Record why it stopped as you saw it, without asking. If everything the line names
had its try, the line was run, whatever part of yours is left.

**Otherwise** the scene's last turns need one or two of tonight's things once more, off the record: something mended,
and last what is sure to come. Then a little talk, not a report: one concrete thing they can say or do since tonight;
one small homework, if the line names one and they can do it alone, within `learning:homework`; what the next lesson
is about.

**Told of a past evening**, report it, ask for a short text that needs what is still unanswered, and `report` that day
again with it.

## What is recorded

- Outside practice, a verdict for each item an answer uses and a `result` for each phrase; `learning:can_do_attempt`
  for a can-do tried, `learning:sample` for a whole piece written alone, `learning:error` for a mistake outside
  tonight's points, `engagement` for how they answer, when the next lesson should be made for it. A typical mistake is
  a `learning:error` in practice too, so that its return is seen; on one of tonight's points give its `mistake` and no
  `item`, or it counts as the item's answer.
- A unit has one `block`, added at its first lesson (`topic_map` has its id), and the trial its own, named in the
  learner's words. A phrase that mends a mistake goes without one. A line of grammar leaves two phrases of their own
  made with the form.
- Once, before the close, by `coaching`, step `sitting`: `learning:item_label`, key `<item>:<skill>`. What was missed
  gets a `next_check` in three or four days. It is `shaky` when a hint or a rule brought it, and until what was missed
  in it has come right; `unknown` when only the shown form did. One miss changes no label of an item they knew, nor of
  a point first taught tonight. An item the line was there to check gets the label it earned.
- The close is one response: the last answers and labels, `close`, and, if phrases were added, `send_sheet` with
  `scope` lesson.
