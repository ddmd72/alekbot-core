# The learner puts the text of a call away with a button

**Date:** 2026-12-27
**Status:** Built
Human docs: docs/05_building_blocks/voice_companion/README.md
User guide: chats
Technical map: docs/10_rfcs/VOICE_CALL_LIVE_TEXT_RFC.md §4.13,
docs/05_building_blocks/coaching_learning/ENGINEERING.md ("How a call of a course goes")
**Scope:** the call page, the control channel's `text_view`, the relay's notes and marks, the lesson block and the review

## Context

The page prints what Lelik says. Whoever sees the words need not hear them, so an answer to a passage said in a call showed
nothing of the learner's ear, and nobody could tell afterwards which it had been.

## Decision

- **A button under the text hides it and shows it again.** It is the learner's own switch. What is said meanwhile takes its
  place in the text, so nothing is lost on the screen, in "Copy text" or in the files.
- **The page tells the relay the state as a plain fact.** Lelik is told by a silent note, and the call's file gets a line where
  the text went away or came back. Code decides nothing by it, refuses nothing and reminds of nothing.
- **A call for the ear opens with the text away (2026-12-31):** one that measures, or a lesson's call whose sheet has a passage
  to be understood by ear. The button brings the text back, and Lelik says nothing of it. Every other call opens with it shown.
- **Lelik may ask for it before something meant for the ear**, and says why in his own way. The learner may refuse, or keep the
  text away for the whole call.
- **The review says "understood by ear" only where the text was away** from before the passage until the answer. Otherwise it
  cannot be told. No level of listening is claimed in either case.
- **Every page with live text has the button; only a tutor call tells the relay.** An interpreter has nothing to do with the
  fact, and a note before a translation could be taken for something to translate.

The owner decided on 2026-12-27 that there is such a button, that the state is a fact and no rule, and that the learner is free;
on 2026-12-31 that a call for the ear opens with the text away, since a press is easy to forget.

## Alternatives

- **Lelik reminds the learner at the start.** A press gives him no turn to speak, so both could wait in silence, and it costs the
  learner a press at every such call.
- **Hiding the passage by code** (RFC §4.12, built and never switched on): code has to know the passage, match words to it and
  find its end, and it takes the choice from the learner. It was removed on 2026-12-27, once the button was there.
- **The words of the state in each reported turn.** A main service that does not know a field of a turn refuses the whole
  report, and the call would be lost. The marks go beside the turns, as the pace does.
- **Telling Lelik of the button in the lesson block alone.** The block is drawn before any page is on the line, and an older
  page or an app has no button. The block explains; the relay's note, which only a page with the button brings about, says
  that there is one.
- **Guarding against a learner who peeks.** Nobody gains by it but the learner who loses the exercise.

## Consequences

- A page that loses its connection says its state again when it is back. A change made in between is noted at that moment, so
  a text brought back while the connection was down is known a little late.
- With an older relay the button works on the page alone, and the review says that it cannot be told.
