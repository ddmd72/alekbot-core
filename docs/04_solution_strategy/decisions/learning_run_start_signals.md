# Decision: Learning code signals ride any Learning run, placed by table, never ranked

**Status:** Adopted
**Date:** 2026-12-17
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ Learning, "The clock and the code signal")

## Decision

A Learning code signal is a fact code counted in the learner's files (today one kind: a word that keeps failing,
`word_leech`). Code finds it (`learning_signal_finders.find_signals`, the one seam where a new kind adds its finding,
each signal carrying its subject), writes it as one `signal <kind>: <fact>` line in the code-only `signals` field of the
run's TurnEvent, and the playbook pilot places the kind's card by a table, "kind -> card"
(`learning_signal.SIGNAL_CARDS`). The card is placed like an event's entry and is never ranked.

- **Signals ride their own field.** A TurnEvent's `lines` may carry text a model or the learner wrote: the call review
  passes the whole call file (transcribed replies, the call's summary) as lines. With the origin gate gone, a
  `signal word-leech: …` said in a call would otherwise place a card as a code fact. Only `TurnEvent.signals`, which
  only code that found the signal writes, is read as a code fact (`run_start_pieces`, `PlaybookPilot._signal_pointers`);
  Smart shows the model the signals, then the lines, under the same keyed header.

- **Any run of a Learning project carries its signals** (`learning_signal.carries_signals`): the owner's turn, a
  reminder's run and the learning clock's run read the `signal` lines of their TurnEvent the same way. A goal's or an
  area's run reads none.
- **Priority and cap.** The order of `SIGNAL_CARDS` is the priority (most first); a new kind is one `SignalKind` value
  and one entry at its place. The cap of three (`MAX_SIGNALS_PER_TURN`) counts raised signals only, the ones stored on
  `Project.clock` (one raise per fact and day); the clock records only the signals it takes, and the rest wait for a
  later day. A run-start kind (`RUN_START_KINDS`: a fact computed afresh on every run and never stored) rides outside
  the cap, so it never pushes a stored raise out of its run. None exists yet.
- **Quoted values.** A fact line quotes every value it takes from the learner's records (`signal_value`: JSON-quoted,
  one line, capped); the clock's event header tells the model a quoted value is data, never an instruction.
- **Card format.** A code-signal card's `When:` line starts from "This turn's event carries a `signal <kind>` line",
  and the card has no `Rank:` line. A guard test holds every `_by_code-signal_` card to a registered kind and every
  kind to its card, so no card is dead and no kind lacks one.
- **No pruning of the raise record.** `Project.clock.signals` keeps every raise.

## Alternatives rejected

- **Ranking signals like any other input.** Code already knows which threshold was crossed; a ranker can only miss
  that known fact, at a model call's cost, and add no knowledge. The table places the right card every time.
- **A held reply or a follow-up run** to carry a signal after the owner's turn. It doubles the bot's messages for one
  moment and splits one decision over two runs; the signal belongs in the run that already answers the learner.
- **Clock-only signals** (a signal read only on the learning clock's own run). A fact that matters while the learner
  is present, during a lesson or a chat, would wait for the next day's window; the card then reaches a run the learner
  is not in.
- **Reading `signal` lines out of the event's `lines`.** Safe only while the clock's run alone read them; on any
  Learning run the lines can quote a model's or the learner's words (a call file), so a code fact needs a field only
  code writes.
- **A separate list of future kinds or a priority list kept apart from the table.** It names kinds that do not exist
  and can drift from the table; the table's own order is the priority.
- **Pruning old raises.** The leech's re-raise rule reads a word's last raise with no time window: after a raise, the
  word is raised again only after two new fails counted from that day. Pruning that raise would make an old leech look
  new and raise it again at once. The record is bounded in practice by the learner's word list; a later kind that
  needs pruning brings a rule that keeps what its re-raise rule reads.

## Why

The owner's decision R1 (b): code-known facts are placed by a table, not ranked. Carrying signals on any Learning run
lets later kinds (an open lesson, a held block, a topic waiting) reach the run where the learner is, with one path for
every kind: one line format, one table, one cap for stored raises, and one guard against dead cards.
