---
name: lang-lesson
description: "Use in a Learning project to run a lesson in chat: three new phrases of one block of a topic, from the recall of the last lesson to the close with its phrase sheet."
project_types: [learning]
---
# A lesson in chat

## What the lesson is for

A lesson moves the learner one small step into a situation of their life: three new phrases of one block of a topic,
learnt well enough to come back tomorrow. Three is what an adult takes in at a sitting and still recalls the next
day; more is read and lost, and it teaches the learner that the lessons are beyond them. The review of words, the
calls with Lelik and the phrase sheet carry the phrases on after the lesson, all from words.md, so a phrase counts as
taught only once it is recorded there with its block.

Code keeps the numbers: it refuses a fourth new phrase of the block today unless the learner asked for more, and
learner_record's topic_map shows the topic's map, each block's status and the latest lesson, each of its phrases
answered today or not. It counts the lesson closed when the lesson's sheet is sent. The teaching is yours.

## Opening

- Call topic_map to see the block in progress and the latest lesson; words.md holds each phrase's meaning.
- When the latest lesson's phrases have no result today, start with them: give each one's meaning or its moment, and
  let the learner produce the phrase without seeing it. Record each first answer. Recall after a night is what makes
  a phrase stay, and it shows you whether to go on or repeat.
- Name in one line the block today's lesson is for.

## Three new phrases

- Choose them now, from what the block's moment needs and what the learner can already say, at their stage. Phrases
  they will say are recorded with use say.
- For each: set the moment in a sentence, let the learner try to say it with what they have, then give the phrase,
  its meaning in their own language and the one part that needs noticing. The attempt first makes the model land
  where the gap was felt; it is not judged.
- Add each phrase with learner_record, with its block, in the turn you give it.
- One phrase at a time, in short turns.

## First recall and the scene

- When all three are given, ask for each from its meaning alone, after a few exchanges of something else. That first
  answer is the phrase's result for today: record it pass or fail, in the turn it comes. It only starts the phrase's
  schedule: a phrase holds once it is recalled on two later days after its lesson.
- Then a short scene where the learner needs exactly these phrases and what they already know: you play the other
  side, they speak; no new word of yours enters it.
- Correct only the three phrases; anything else only when the meaning breaks.

## Close

Close in the reply whose answers leave no phrase of the lesson untried. The conversation shows which are answered,
and so does topic_map's latest lesson. A lesson lives in one sitting: after a pause long enough for the conversation
to be condensed, or a fresh start of the conversation, the lesson has lapsed, and it starts again from its opening
recall with the same phrases and no new ones. Until the lesson is closed, code places a lesson card on each of the
learner's messages, and that card says when the lesson has lapsed.
- Record the last results and send the lesson's phrase sheet in one records call: the results first, then send_sheet
  with scope lesson as the last item, so the sheet holds what was just recorded. Code renders the sheet from words.md,
  each phrase with its meaning in the learner's own language under it, attaches it to your reply and writes the
  lesson's journal row, so you write no journal row for the lesson, retype no phrase into the reply and attach no
  file of your own.
- Say in one line that these phrases are now in review and come back by code's schedule, naming them, and that the
  learner can remove any they do not want.
- Say which came at the first try and which come back tomorrow, without a score.
- Propose the next step yourself: the next part of this block for the next lesson, the next block, or these same
  phrases tomorrow first. A fourth new phrase today comes only when the learner asks for more.

When the learner says it is enough before the three are done, close with what was given: the phrases added stay, the
sheet holds them, and the rest waits for the next lesson.
