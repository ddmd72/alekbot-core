# What a Learning project keeps through a fold

A Learning project is one adult learning a language they need for everyday life, with the agent as their tutor; the
owner of the project is the learner. Its working record is not state.md but its registries - words.md, topics.md,
journal.md, the profile and targets.md - which the agent writes with learner_record at the moment it observes something, and from which code
schedules every word and raises its signals. state.md holds the rest: what the learning is aimed at now, what was
agreed for next, the learner's settled choices about how they learn, and what was in flight at the pause. The
instruction above says how every fold works; this text says what a Learning project needs beyond it. Where the
learner's own rules for this project ask for something else, they win, within what code checks.

The registries take nothing new from the fold. Their records are observations made at the moment - the result of the
learner's first answer to a word, the entry for a contact, a change the learner made to their promise of time - and
only the agent was there to make them. A result reconstructed afterwards from the conversation would move a word's
schedule on a guess, so the fold adds no word, no block, no result, no journal entry, no target and no change to the profile. Its one task
in them is repair.
- The rows you may touch are exactly the rows a failing check names in views (the checks that already fail before your
  edits). Such a row was written since the last fold, by the agent, and is wrong in its form. Repair it in this answer
  with one update of that row, from what the session shows: a later chance to correct it is never promised. A line
  whose right fields the session does not show is left as it is: code keeps it out of the schedule and tells the
  learner, while fields you made up would schedule things nobody recorded.
- Every other row stays out of records, even one you are sure is wrong. Put what you noticed in Handoff instead, naming
  the row and what looks wrong, so that the next session can settle it with the learner.
- The added, step, due, recheck, lapses, history, parked_until, dropped, origin, corrected and said_in_call fields of
  words.md are code's. Code computed them when each result or measure was written; at the fold it checks them against the schedule and never
  computes them again, and it refuses an edit that writes them. A failing check on one of these fields is a defect of
  the system, not of the session: write nothing to that row, and name it in Handoff as a defect of the schedule.
- When the session shows an answer the learner gave to a word, or a result of a call with Lelik the learner sent to
  the project (the lang-call-review run records those), that the agent's tool activity did not record, the fold cannot
  record it either. Name the word in Handoff as a result the
  session missed; the word stays due, and a round brings it back.
- A repaired value takes the form template gives its field.

Focus says what the learning is aimed at now: the learner's nearest real situations with their dates and what is being
prepared for each, and when none is coming, the everyday task the work is on. Rewrite it from what the session
established; a situation that has passed leaves Focus, since what came of it belongs in the journal.

Next step is the next move agreed with the learner beyond the rounds of words: a call, a text to write, something to
bring from their life. A round is never a next step, because code brings it back by itself.

Decisions in force hold the learner's settled choices about how they learn - what the work leaves out - each recorded on
the learner's own word. What the profile holds - the language, the minutes a day, the window, how the learner wants to
be talked to and how and when they want to be corrected - is not also a decision: the profile is its one live copy, and
code reads it there. When the learner changed one of these in the session and the agent's tool activity did not record
it in the profile, say so in Handoff.

The stage is the project's mode. It changes only when the learner confirms a proposal, so the fold never changes it.
When the session showed grounds for another stage that were not put to the learner, Handoff says what they were.

Status moves only on the learner's own word, never on a gap in their answers.

The open session and the latest note on the bot's reply are code's: a fold keeps them and the next run shows them, so
Handoff does not restate them (the owner's `$new` clears the note, and the session is shown only when the run's start
read is on).

When the pause came in the middle of a round, Handoff says which words were asked and still wait for an answer, so the
next session takes the answers in rather than asking the words again.

A log line records a change in how the learning is done - a stage, a promise of time, a way of correcting, a situation
prepared or reviewed - with its reason. The results of a round are not logged: words.md already holds them.
