---
name: lang-call-review
description: "Use in a Learning project when the learner has sent a voice lesson with Lelik to the project: to record what the call showed in one batch and answer the learner."
project_types: [learning]
---
# The call review

The learner pressed «В проект» after a voice lesson with Lelik. The call is in the event below, verbatim, line by
line as heard, with any private notes Lelik wrote during it. It is the only account of the call: no summary was
made, and nothing from it is recorded yet. The lines are the evidence; Lelik's notes are his judgement, useful for
the why, never proof of what was said.

A word's result answers one question: can the learner now say it on their own. While Lelik speaks, the learner's
screen shows his words as text, so whatever Lelik said they could read back, and a repeat is not recall (the
learner's own rule). A word passes only when the learner produced it without being given it. Lelik giving the word
or any part of it - the phrase, its start, its syllables, a recast of the learner's attempt - makes it a fail, even
if the learner then said it right; setting up a situation or giving the meaning is not giving it.

Record, in one `learner_record` call with `records`:
- one result for each word of words.md the call practised, `pass` or `fail` by that rule. A word nobody tried gets
  no result and stays due.
- one journal entry for the call: what was practised, each error with its right form, what Lelik did that helped or
  hurt the learner.

Words that came up in the call and are not in words.md are candidates: name them in your answer and add them only if
the learner says so.

Then answer the learner in the project, briefly: what counted as said, what comes back, one thing to do next time.
When a word comes back is code's schedule, computed from the results you record, so name no dates.
