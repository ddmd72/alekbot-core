# Decision: on a learner's message Learning's cards are ranked by title, and one cut runs over the four lists

**Status:** Accepted (owner); built
**Date:** 2026-12-26
**Supersedes:** the lists and the cut of [learning_hints_one_per_list.md](learning_hints_one_per_list.md)
**Changes:** [homework_written_at_the_close.md](homework_written_at_the_close.md) (a close without homework is taken),
[hints_stay_in_the_talk.md](hints_stay_in_the_talk.md) (no list for what code counts)
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 16, "Learning's hints")
User guide: none — the guide does not describe how the assistant picks its hints

## Context

The tutor heard what matters now from several places. A ranker judged each card by its condition, on the message, and the
best of each of three lists came. Cards for what code counts had conditions of their own, and a list of their own. The
state of an open lesson carried reminder lines, each written for one case: homework not given yet, the plan's one question not
asked yet, how many messages so far. And a close without homework was sent back once.

Each such line knows its own case and nothing of the others. Several may speak at once, and none can say that the plan's main
task is still untried, because nothing measures a lesson against its plan. Nor do they leave anything to look at when
they are wrong: no share, no rank, no trace of what else could have been said.

## Decision

- **Cards are ranked by title on a learner's message.** A card names its moment in one sentence, `Title:`. The engine reads
  how to judge, the state of the course, the talk with the tutor's own note under each reply, and the new message, and
  answers for each title how well it says what is going on and how much it matters now. A card
  is asked when the input its file name states is at hand: the learner's message always; a fact code counts, while that
  fact stands and is handed over; the state of the lesson, while a lesson is open. It is one rule read from the name, with
  no list of cards. The five cards of the day's message have no title, since their input is never there.
- **The words to judge by fit the moment.** With no lesson open there is no plan and there are no turns, so what the engine
  is told of the lesson's side, and the question it is asked of it, speak of where the course stands instead.
- **Four lists**, by what the title is about: `learner`, `answer`, `tutor`, `lesson`. What code counts is of the lesson
  and is no list of its own.
- **One cut.** The best card of each list, ordered by share. The first is kept at 0.70 or more, else none is. Each next
  one is kept while it lies at most 0.15 below the one before it. So at most four come and never two of one list.
- **Added cards.** Some moments are true of many messages and worth no more than a word: slips of typing. A card with an
  `Added:` line is ranked like any other; when it is the first of its list, the next card takes the list's place and
  the tutor gets the one sentence. This is a kind of card and not an exception for one.
- **A lesson is counted in turns.** Each part of a lesson's plan says how many of the learner's messages it is meant to
  take, and an opening without that is refused. Code keeps for each message the part it came to, and the lesson's
  state shows planned and had, part by part.
- **The reminders go.** The lines on homework, on the plan's question and on the count of messages are gone from an open
  lesson, and a close is not sent back for homework. What stays is data: the question of tonight's line with whether it was
  asked, and one an earlier lesson left. Each of those moments is a card, ranked with the others. One
  mechanism takes their place, and its log shows what to change when it is wrong: the title, the list, or the rule.

## Alternatives

- **A bar for each list.** Rejected: four numbers to keep right, one for each list, where one rule does.
- **The project's steps.** Rejected: they are made for cards that answer one question, where a second one has to be close to
  add anything. These lists ask four questions, so a wider step fits them.
- **No floor.** Rejected: on an ordinary message nothing is worth saying, and the tutor would hear the least false card.
- **Always the first of each list.** Rejected: a list always has a first, true or not, and a false card can turn the
  reply to something that is not there.
- **Every titled card asked on every message.** Rejected: a title is one sentence and cannot carry the whole of its
  condition. The engine then has to infer what code already knows, that a fact does not stand or that no lesson is open,
  and a card that cannot be true may take the lesson's place from one that is.
- **A reminder line for each case.** Rejected: every new miss adds a line, none knows of the others, and nothing shows
  which of them to change.
- **Titles fitted until the right cards win.** Rejected: the rule is chosen for the cards and not the cards for the rule.
  A title changes when it says its moment badly.

## Consequences

- Homework may be missed at a close. The fold asks for it later, unless the next lesson comes before the fold, and the card
  that says so comes only if it ranks. This is the first thing to look at.
- The second engine gives a point and no share, so there the best card of each list at point 2.0 or more comes, without steps.
- A run without the learner's message (the day's message) is ranked by the cards' conditions and cut
  list by list, as before. Projects of other types are ranked and cut as before.
- A lesson opened before parts had turns goes on and closes without the line of turns.
- `[ChainRanking] run` in the log names each kept card with its share and each added one. To watch: how often nothing comes;
  how often one card comes at message after message (its title is true too often, or it is an added card); a card
  that never comes; the share of the second and third (whether 0.15 is the right step); lessons closed without homework;
  the main part of a plan not reached though its card came.
