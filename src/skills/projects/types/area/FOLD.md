# What an Area project keeps through a fold

An Area is an ongoing zone of the owner's attention with no end: a standard kept up, or a topic of interest with no
standard, where understanding grows over time. Its durable knowledge lives in the topic notes, one file per topic in the
notes folder template names; state.md holds the hub that points at them (Topics), the recurring checks, a few ideas for
later (Ideas), the goals that grew out of the Area, the agent's Agenda, and short current-status text. The instruction
above says how every fold works; this text says what an Area needs beyond it. Where the owner's own rules for this
project ask for something else, they win, within what code checks.

The Standard section is the owner's statement of the Area: its purpose, the standard it keeps up, what is out of
scope, the constraints. The checks and the notes are measured against it, so only the owner's own save writes it,
and the fold never writes it itself. When the owner's own turns in this session settled a change to it that the
section as it stands does not say, and no draft shown to him in this session already carries it, propose it through
owner_drafts as the instruction above describes. An Area kept as a topic of interest may have no standard at all;
that is not a gap.

An Area has no progress. Nothing it holds measures how far along it is, and no text you write should. Focus and Next
step carry the way of working the agent and the owner agreed, so the next session holds the Area to it:
- Focus is the current cycle goal - where the owner's attention goes in this cycle - and the day the cycle ends, as the
  owner last agreed them; a weekly review in this session sets the next ones. Before a cycle is agreed, Focus says what
  the owner's attention is on now.
- Next step is the agreed next action with its moment. When the Area runs on a Now list, it is the tasks in progress,
  one per line, three at most: code refuses a longer Next step. A new task takes a place only when the owner's turns
  let one of the three go, and goes to Ideas only when they put it there; when he has not chosen, Handoff says the
  task waits for his choice.
- The way of working the owner agreed to - the cycle length, the day of the weekly review, a Now list - is a decision,
  recorded as one.

The topic notes are where this fold matters most, because a note is the only place understanding survives: whatever
the session came to understand and nobody wrote into a note is left only in the archive.
- Append to a topic's note the points this session established about that topic: what was found, what was explained
  and settled, a source worth returning to, a correction of what the note or an earlier session believed. Write each
  point so it reads on its own months later, without the conversation, with what it rests on: the owner's words, a
  member's words with the member named, a source named, or the agent's conclusion with what it was drawn from. A
  working conclusion says why it holds and how to apply it. Code puts a line with the fold's date above what you
  append to a note; a point established on another day of the session carries that day.
- A correction is appended as a new point naming what it corrects; the earlier point stays as written, so the note
  shows what changed and when.
- The agent writes notes while it works, and its tool activity in this session shows what it wrote. Append only what
  is not already there, so a point never stands in a note twice.
- A topic new in this session gets a Topics item and an append to its note in the same fold: the item links the note,
  and code accepts the link only when the note exists or this fold creates it by appending. The link, and the key of
  that note in appends, is written <notes folder>/<file>.md: the notes folder template names, a slash, then a file
  name of lower-case letters, digits, hyphens and underscores that begins with a letter or a digit, then .md. Material
  that belongs to an existing topic goes into that topic's note rather than a new one, so the hub stays short enough
  to scan.
- A Topics item is one line saying what its note covers; update it when the session changed what the note is about.

Recurring checks keep the standard from slipping. A check's fields are what is checked, its cadence and the day it
was last done; code's Due view computes the next due day from those two, and lists a check at once when it was never
done, so both are written in the one form code reads:
- cadence: a whole number from 1 up, followed directly by one letter, d for days, w for weeks or m for months - no
  space, no other word, nothing after the letter. Write whatever cadence the owner gave in that form; one that is
  not a whole number of weeks or months is written in days. A check without a cadence would never come due, so code
  refuses an empty one, and a cadence is never yours to guess: when the owner named a check but no cadence, leave the
  check as Recurring checks holds it now, a new one out, and Handoff says its cadence waits for the owner, so the
  agent asks.
- last done: the date as YYYY-MM-DD, or - when the check was never done.
- When the session shows a check done - on the owner's word, or as work the agent did in the session - update its last
  done to the day it was done, which turns shows, not to today; Due then moves on by exactly one cadence.
- A new check, or a changed cadence, comes only from the owner's turns: his own words, or his yes to the agent's
  proposal.
- A starting measurement the setup took is the first result of the check it measures: a check log line with its
  figure, and that check's last done set to the day it was taken.

Ideas holds possibilities worth keeping that are not for now, so they do not pull the cycle off course; its cap of
three keeps it read, and which idea leaves it is the owner's choice. Add an idea the session put there. When the list
is full, retire the one the owner's turns chose to give way, its reason saying so; when he chose none, the new idea
stays out and Handoff says it waits for his choice. An idea the owner takes up
is retired with a reason naming what it became: a topic, a check, or a spawned goal; an idea a weekly review dropped is
retired saying so.

Agenda holds the agent's own moves to make later, so they come back at their moment without anyone remembering them:
a thing to re-check, a proposal to put at a review, something to verify happened. An item's fields are the move, its
trigger - what brings it due: a day, a check, an event - and since, the day the agent set it.
- Add an item only where the agent's answer said plainly that it will make that move later. A move the agent only
  considered, or one the owner is to make, is not an Agenda item.
- What another section or a reminder already brings back stays there: the owner's tasks in Next step, a check in
  Recurring checks, a thing due at a clock time in a reminder, a question in Open questions, what has been understood
  in the topic notes.
- Retire an item once the session shows the move made or no longer applying, with a reason saying which; code refuses
  an Agenda retire without one. Update an item whose trigger the session moved.
- The cap is five, so only live moves stay: at the cap, a new move takes a place only after an item is retired.

When the owner opened a Goal project for something that grew out of this Area, add a Spawned goals item naming that
project and what it took over, with a spawn log line. The Area's topic stays where it is; the Goal carries the work
toward its result.

Status follows the owner's word: active, or dormant when the owner set the Area aside. A dormant Area's Next step says
what would bring it back. Closed is set only by the owner's close, on its closing fold: code refuses it in any other,
and sets it in that one. When he said in this session that he stops keeping the Area but has not closed it, keep the
status, and Handoff says that the close waits for him. A closed status already in state.md, on an Area still open, was
written by a fold from before closes existed and means the same: write active, and say in Handoff that the close waits
for him. In the closing fold, Next step says what is left to tidy up, or that nothing is.

A note log line records that a topic's understanding changed in a way a later reader would want to trace; a check log
line records a check done, with its result as a figure when the session gave one, or a check added or changed.
