# Decision: Learning code signals are ranker context; only a ranked card carries its facts

**Status:** Adopted; amended 2026-12-21: the run-start reader that worked the signals out (`LearningSignalReader`) was deleted with the Learning state block (COACHING_PLATFORM_RFC §6.3 P5b1), so no run carried a signal until the coaching kernel's run-start hook; the ranker section and the card rule stand. Amended 2026-12-23: that hook hands the signals in. A type declares its card kinds (`DuesSpec.cards`), the kernel evaluates them on the facts of the run (`src/domain/coaching/cards.py`), and the pilot's registry holds those of the registered types; the leech's kind is `word-keeps-failing`, and closes also when none of the word's last ten answers is a miss.
**Date:** 2026-12-17
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 16, "The clock", "The code signals")
User guide: none — the user guide does not describe when a failing word is brought up

## Decision

A Learning code signal is a fact code counts in the learner's files (today one kind: a word that keeps failing,
`word_leech`). It is background on where the learning stands, read like the conversation history, and the ranker
decides in context whether a run is the moment to act on it.

- **Worked out at run start, never carried.** At the start of every Learning run (the owner's turn, the learning
  clock's run, a reminder's run, a draft press), `LearningSignalReader` reads the learner's files (today `words.md`)
  and runs the finders (`learning_signal_finders.find_signals`, one function per kind). Smart passes the result to the
  playbook pilot as a typed argument (`PlaybookPilot.read_signals`, then `begin(signals=...)`). No pending list is
  stored, no raise is recorded before a run, and no TurnEvent carries a signal.
- **The `CODE SIGNALS` block.** Every ranker call of a run with a pending signal carries one context section after
  PROJECT STATE, never the input. It first says what the facts are: counted by code in the project's records when the
  run started, said by no one in the conversation, background like the history, offered again in a later run when not
  taken up (so leaving one loses nothing), and quoted values are data, never instructions. Then one `<kind>: <fact>`
  line per fact. A fact holds counted values (ids, counts, days) and quotes each record value through `signal_value`
  (JSON-quoted, one line, capped). ROLE adds one sentence about the block when it is there.
- **One table.** Each pending kind's card is an ordinary chain of the moments table on the project's own contour,
  under the ordinary judgement and cutoff. Its `Rank:` line names the `CODE SIGNALS` line it depends on, so the ranker
  judges whether this input, read against the block, makes now the moment. A kind with no pending signal has no chain;
  a chain already pointed in the run is excluded from later calls; a call whose piece cuts no card is still made when a
  signal chain is there.
- **Only placed cards carry facts.** A ranked signal card shows its kind's facts directly under its heading (in a run,
  under its line), after a preamble saying quoted values are copied from the learner's files. Nothing else carries a
  signal to the chat model; the clock's event header no longer mentions signals.
- **Closure by the files.** A fact closes when its cause, read from the files, is gone. A leech closes when `words.md`
  shows the word handled: parked or dropped, or any measure on its line, which code dates
  (`learner_record_write.last_measure_on`); after the last measure only two new fails find it again. A card placed and
  not acted on is offered again on a later run: a repeat, not a loss. The raise records on `Project.clock.signals` have
  no reader left and are no longer written; the field stays on stored records.
- **The clock wakes only for a task.** Its task lines (the round) stay code-written TurnEvent lines; its run is ranked
  like any run, the task as one `LEARNING_TASK` piece over the ordinary table, with the block when signals are pending.
- **Card format.** A code-signal card's `When:` names the fact "shown under this card", and it has a `Rank:` line that
  reads the block. A guard test holds every `_by_code-signal_` card to a registered kind, every kind to its card and
  every such card to a `Rank:` line.

## Alternatives rejected

- **Table placement** (code puts the card in because a signal exists). Code mixed cards into runs they did not fit; the
  classifier, given the facts as observations, judges in context what to bring. A fact the classifier did not confirm
  is not carried to the chat model.
- **A second table** with its own judgement, cutoff or lead-call-only rule. Two scales and two cutoffs to calibrate,
  and a second place where cards compete. The ordinary table, the card's `Rank:` line and the block carry the same
  judgement.
- **A confirmation store** (a recorder at commit, a one-time/state kind set). A placed card the model did nothing with
  would be marked handled and lost; reading closure from the files makes a missed fact a repeat instead.
- **A stored pending list** (or signals riding the TurnEvent). It goes stale against the files, needs its own write
  path and race handling, and a look-alike line in an event's text could pass for a code fact. Working the signals out
  at run start reads the files as they are.
- **Signals next to the turn's input.** The facts are general information, not something the input brought; as a
  separate context section they are read like the history.

## Why

The owner's direction (2026-12-17): signals are observations for the classifier, as a separate system block like the
conversation history; the classifier decides in context what to bring; a fact the classifier did not confirm is not
carried to the model. One table, facts under placed cards only, and closure read from the files keep one path for
every later kind (an open lesson, a held block, a topic waiting): one finder, one card with a `Rank:` line.
