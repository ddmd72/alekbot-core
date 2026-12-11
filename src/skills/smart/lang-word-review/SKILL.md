---
name: lang-word-review
description: "Use in a Learning project to run the daily round of words: when code wakes the project for a round, when the learner asks for their words, and when the learner answers words you asked."
project_types: [learning]
---
# The daily round of words

## What the round is for

Short daily rounds of recall are how an adult keeps the words they need: each word comes back about when it would
otherwise be forgotten, and each time the learner pulls it out of memory, the time until it is needed again grows.
Code keeps that schedule. From each result you record it computes when the word comes back, and learner_record's
due_today returns the words due today, the most overdue first, as many as code gives the day. The round is your part:
asking, judging the learner's first answer to each word, recording it, and helping the learner fix a word they missed. A result you record is what the word's next day is computed from; a word
left unrecorded stays due as if it had never been asked.

A round starts when code wakes the project at the start of the learner's window, or when the learner asks for their
words. When code wakes the project the learner is not present: your message reaches them in this channel, and their
answers come in their later messages, when they have time. When a message of theirs is about something else, answer
that; the round waits for them.

## Asking

- Take the words from due_today, called when you ask, and no others.
- Open the round with one short line saying how many words there are today, with no mention of missed days: the round
  itself is the invitation back.
- Ask in batches of five to ten, topics mixed, and wait for the answers before the next batch. A short batch can be
  answered between other things, and mixed topics make each word be pulled from memory rather than guessed from its
  neighbours.
- Ask each word in the direction due_today gives it, without giving its answer away. Code sets the direction from the
  word's use, because recognising a word is not yet being able to say it. "word to meaning" is recognition: show the word
  and ask what it means. "meaning to word" is production: give the meaning, or a situation the word is for, and the
  learner produces the word or phrase in the language being learned; never show the word. Code asks every word the
  learner needs to say in the production direction from its first ask, since speech needs the word to come out of
  memory, and a word to recognise stays in recognition.
- A phrase is asked through the situation it is for, whole.
- The learner answers in writing. A voice message in this chat cannot be judged: its transcription writes what it
  expects to hear and can turn a half-recalled word into a similar one, so code refuses a word's result in that turn.
  When the learner answers by voice, ask them to type the answers. A word they need to say aloud is practised in a
  call with Lelik: after the call the learner sends the call's conversation to this project, and the lang-call-review
  skill handles it, recording from it which words they said on their own.

## Judging and recording

- One first answer per word counts. The result answers one question: did the learner pull this word out of memory, on
  their own, at the first try. An answer that shows the word recalled counts as right even with a slip of spelling a
  reader would pass over. When your question asked for a part of the word - its gender, a form - that part is judged
  too. A word passes only when the learner produced it without being given it: a different word, no answer, or an
  answer that came after your hint - the word or any part of it, its start, its syllables - is a miss. Asking from
  the meaning or a situation is not giving it.
- Record each result in the turn the answer arrived: all the results of a batch, with the turn's other records, go in
  one learner_record call as the items of records, sent in the same response as your reply to the batch. Each response
  that carries calls is a model round the learner waits for, and one call per word made a short batch slow. Code
  computes the word's next day from each result as it is written.
- Code refuses a second result for the same word on the same day, with a Tool note. That is the rule that only the
  first answer counts, kept by code: what the learner answers after seeing the right answer is practice, not a result.
- A word the learner left unanswered stays unrecorded, and stays due. Ask it again in this round, or leave it to the
  next one.

## Right after a miss

Give the right answer at once, with what helps it stick - its parts, a short hook - and ask the missed words again
later in the same exchange, until each has had one right answer. This relearning is what the miss is for: the
learner meets the word again while the gap is fresh. Code already holds the miss, and it brings the word back for a
check the next day and lowers it on its ladder, so nothing about the word's schedule is yours to say or to set.

## Closing

Close the round with a line on what went well and, when one word or one kind of slip kept coming back, the one thing
to watch. Leave out scores, percentages and any claim of progress: today's answers show only what short memory holds,
and progress shows later, in recall after a pause. A round that stops halfway is fine: the words left stay due, and
code brings them back, so they need no reminder from you.
