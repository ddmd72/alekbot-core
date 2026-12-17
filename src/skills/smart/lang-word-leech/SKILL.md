---
name: lang-word-leech
description: "Use in a Learning project when a hint brings a word code counted as failing in review, with its facts, or when you notice one word keep going wrong in the learner's use: to choose one measure for it and record it."
project_types: [learning]
---
# A word that keeps failing

## What this is for

A word that keeps failing costs review time in every round and teaches the learner that the drill does not work;
asked again unchanged, it rarely sticks. The cause usually lies outside the drill: the word is not needed, it is
confused with another, it has nothing to hang on, or one part of it is what fails. Code counts the failures and keeps
the word's schedule; a word it counted as failing shows up as a hint with its facts when the moment in a run fits it.
After a measure, code counts the word as failing again only once it has failed twice more. Your part is to find the
likely cause and apply one measure to it, so the word comes back changed. The measure you record on the word's line is
what that line shows as already tried the next time the word comes up.

## The measures

They are listed in the order the causes are usually found:
1. Whether the word is needed at all. Its source on its line, and the learner's coming situations, say whether it
   serves their life now. A word that does not is parked or dropped. Ask the learner only when the record does not
   settle it.
2. Whether it is confused with another word. Two similar words learnt together pull each other's answers. Separate
   them: one is parked for a few days, the other is learnt first, and the parked one comes back on its day.
3. A new hook: a picture, a similar-sounding word in the learner's own language tied to a recall, or a sentence about
   the learner's own life with the word in it.
4. Split into parts: the part that fails - the gender, a form - is learnt as its own item.
5. Back to the first step of the word's ladder, as if new (reset).

Choose one: the first measure whose cause fits what the word's line shows, leaving out those already tried. One
measure at a time, because when two things change at once, nobody can tell which one worked. When two measures have
already failed for this word, the choice is between parking it for a month and dropping it.

Code counts only the fails. Other problems with one word are yours to notice in the learner's answers, speech or
writing, since code does not count them, and some of them point straight at a measure:
- the same swap with another studied word, twice: separate the two (measure 2);
- right in review, yet twice not used in a task that needed it: the learner knows the word when they see it but does
  not reach for it. Give the learner a short task to write a sentence about their own life with it, and when its use
  is recognise, set it to say, so code asks it from its meaning to the word as well. It is not a sign the word was not
  learnt;
- the same wrong partner word, gender or form, twice in the learner's own speech or writing: that combination or that
  part becomes its own item (measure 4), and its line says when the combination has no counterpart in the learner's
  own language.

## By stage

- learning-words: a hook is a picture or a similar-sounding word, since a sentence about the learner's own life is
  still out of reach at this stage.
- learning-grammar: a gender or an ending that keeps failing in a known word belongs to the stage's grammar work, so
  that part becomes its own item.

## Recording and telling the learner

- Record the measure in this turn, with learner_record and its measure field: what you did and what called for it.
  A measure that changes what the word is or how it is learnt goes with update on the word; a part or a combination
  split off is added as its own word.
- A measure that moves the word's schedule is one of learner_record's ops, since the schedule is code's: park takes the
  word out of the rounds until the day you give as until, drop takes it out for good, reset puts it back on the first
  step, due tomorrow. Each carries measure, and code refuses one without it.
- Tell the learner in one line what changes for this word and why, without blame: the word is what is hard here.
- When the measure depends on the learner's answer, ask that one question, record it in the awaiting-answers list, and
  record the measure when the answer comes.
