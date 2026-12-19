---
name: lang-lesson
description: "Use in a Learning project to run a lesson in chat: three new phrases of one block of a topic, from the recall of the last lesson to the close with its phrase sheet."
project_types: [learning]
---
# A lesson in chat

## What the lesson is for

A lesson moves the learner one small step into a situation of their life: three new phrases of one block of a topic,
learnt well enough to come back tomorrow. Three is what an adult takes in at a sitting and still recalls the next
day; more is read and lost, and it teaches the learner that the lessons are beyond them. So three is already the
small portion: when the learner asked in an earlier lesson for smaller lessons, or a decision of theirs recorded in
the project says so, a lesson still gives three, one at a time in short turns. It gives fewer only when the learner
says in this lesson that it is enough or asks for fewer today, or when it goes on after a pause, which takes no new
phrases (see Close); the rest waits for the next lesson. The review of words, the
calls with Lelik and the phrase sheet carry the phrases on after the lesson, all from words.md, so a phrase counts as
taught only once it is recorded there with its block.

Code keeps the numbers: it refuses a fourth new phrase of the block today unless the learner asked for more, and
learner_record's topic_map shows the topic's map, each block's status and the latest lesson, each of its phrases
answered today or not. A lesson opens on the project's record with its first phrase, unless another session is open then; it closes when
the lesson's sheet is sent, with op close of kind session when the sheet does not close it, or by code after seven
days with no step of the learner's. The teaching is yours.

## Opening

- The block in progress and the latest lesson are in the turn's state; topic_map lists that lesson's phrases, each
  answered today or not; words.md holds each phrase's meaning.
- When the learner writes on a later day, or after a pause, with the lesson still open, answer their message first,
  then ask one recall question on a phrase of the lesson, and continue from what the answer shows.
- When the latest lesson's phrases have no result today, start with them: give each one's meaning or its moment, and
  let the learner produce the phrase without seeing it. Record each first answer, except for a phrase that already has
  a result today: code keeps one result per phrase a day and refuses a second, so that phrase keeps the one it has.
  Recall after a night is what makes a phrase stay, and it shows you whether to go on or repeat.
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
  answer is the phrase's result for today: record it pass or fail, in the turn it comes, unless the phrase already
  has a result today, which stands. It only starts the phrase's schedule: a
  phrase holds once it is recalled on two later days after its lesson.
- Then a short scene where the learner needs exactly these phrases and what they already know: you play the other
  side, they speak; no new word of yours enters it.
- Correct only the three phrases; anything else only when the meaning breaks.

## Close

Close in the reply whose answers leave no phrase of the lesson untried. A phrase is tried when the learner answered
it in this lesson; the conversation shows it, and after a fold topic_map's "answered today" is the evidence. A lesson
that goes on after a pause follows the Opening: no new phrases enter it, since code's cap stops only a fourth new
phrase a day, so keeping new ones out is yours. Until the lesson is closed, code places a lesson card on each of the
learner's messages.
- Record the last results and send the lesson's phrase sheet in one records call: the results first, then send_sheet
  with scope lesson as the last item, so the sheet holds what was just recorded. Code renders the sheet from words.md,
  each phrase with its meaning in the learner's own language under it, attaches it to your reply and writes the
  lesson's journal row, so you write no journal row for the lesson, retype no phrase into the reply and attach no
  file of your own. The sheet closes the lesson only when the open session is that lesson; when the tool note says
  the open session is another, close what is open with op close of kind session and an outcome.
- Say in one line that these phrases are now in review and come back by code's schedule, naming them, and that the
  learner can remove any they do not want.
- Say which came at the first try and which come back tomorrow, without a score.
- Propose the next step yourself: the next part of this block for the next lesson, the next block, or these same
  phrases tomorrow first. A fourth new phrase today comes only when the learner asks for more.

When the learner says it is enough before the three are done, close with what was given: the phrases added stay, the
sheet holds them, and the rest waits for the next lesson.
