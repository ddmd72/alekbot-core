# Decision: an unclosed Learning lesson carries a lesson card on every owner turn, and lapses with the fold's pause

**Status:** Superseded 2026-12-21: the lesson card, the session record that held a lesson open and its pause were deleted with the Learning PoC's session (COACHING_PLATFORM_RFC §6.3 P5b1), and the lesson's journal row with the journal (§6.3 P5b2); the record stays as history.
**Date:** 2026-12-17
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 16, "The lesson card")
User guide: none — the user guide describes what a lesson brings, not how the assistant keeps it on track

## Decision

A chat lesson (three new phrases of one block, run by the `lang-lesson` skill) works in one sitting. Between its steps
the learner asks about other things, and a lesson that is only ranked like any moment drifts away under the side
remarks. The owner's rules:

1. While a lesson is not closed, a lesson card reaches the bot on every owner turn. It is not ranked.
2. A lesson lapses after the pause that folds the session (the idle fold, about two hours), after `$new`, and after
   `$project off` followed by a new binding. A fold caused by the session's size does not lapse it.
3. A lapsed lesson starts again with the same phrases; no new phrases on that block.
4. A lesson closes when `send_sheet` scope lesson writes code's journal row (`lesson_closed`).

How code holds them:

- **Nothing is stored for the lesson.** At the start of a Learning run the one run-start read
  (`LearningSignalReader.run_start`) reads `journal.md` beside `words.md`: the latest lesson (`topic_map.latest_lesson`)
  is open while the journal holds no closing row for it. A failed read places no card.
- **Two unranked events**, `lesson_open` and `lesson_lapsed` (`PlaybookEvent`), fired by `run_events.events_for_run`
  on a Learning owner run only, placed in full like the after-fold and owner-returns events. Each points one static
  card under `src/skills/playbook_moments/events/`; the model reads the phrases and their state with `topic_map`.
- **The lapse** (`lesson_pause.lesson_lapsed`) is read from the project record only for an open lesson: the gap since
  the previous owner turn's start mark against the idle fold's delay computed by `ProjectFoldScheduler.idle_delay_s`
  itself (over that turn's stored request frame), or the owner's cut since that turn. The turn after a lapse is an
  ordinary one, so the open card returns until the lesson closes; the restart needs no detection.
- **The cut's trigger is recorded.** Nothing on the record told a `$new` or unbind cut from a size cut, so every cut now
  writes the fold's trigger as the next generation's `session.cut_by` (code-only). `restarted_since_owner_turn` is true
  when it is `new` or `unbind` and the latest owner turn sits below `active_from_seq`.
- **The card is turn-local**: it rides after the owner's words in memory and is never stored with the turn, so a card
  on every turn neither grows the session nor brings the size fold sooner.

## Alternatives

- **A stored lesson record** (opened, lapsed, closed). Rejected: the lesson is already the group of phrases words.md
  holds and its close is code's journal row; a third record could drift from both.
- **Ranking the lesson card.** Rejected by the owner: the card is needed on every turn of an unclosed lesson, and a
  ranker that drops it on a side question is exactly the drift it exists to stop.
- **A fixed two-hour constant.** Rejected: the lapse must follow the pause that folds the session, whose delay depends
  on the provider's cache schedule and a manual override; a second constant would drift from the scheduler.
- **Telling cuts apart by `folded_at` or the thread.** Rejected: neither names what raised the fold (a `$new` cut writes
  no thread, but neither does a fold that wrote none).

## Consequences

- A lesson begun before this change and never closed gets the open card until the learner closes it (the card says to
  close with what was given when the learner does not want it now).
- An unbind whose fold finds nothing to fold (the generation already cut by size since the previous owner turn) cuts
  nothing and records no trigger, so that rebind does not lapse the lesson. A written deferral: closing it would need
  the binding itself to leave a mark.
- `events/after-fold_for_learning.md` no longer tells the bot to resume an open lesson where it stopped: the lesson
  card decides whether it goes on or starts again.

## Update 2026-12-19: the lesson is a session, and the state carries it

Decided by the owner with the Learning state layer (alek-ops `designs/learning_state_layer.md` v0.3, §4 and §2):

- **One source of "is a lesson open":** the project record's learning session (`Project.learning_session`), opened by
  code on the first lesson phrase of a block (on any run, a clock run included) and closed by the lesson's sheet or by
  code after seven days with no step of the learner. The journal row and `lesson_closed` no longer decide anything, and
  `lesson_open` is read from the session.
- **The lapse rule changed.** There is no lapsed card and no "start the same lesson again" path: after the pause that
  folds the session, after `$new` or a rebind, the bot follows one general rule for every session, a lesson included:
  answer the learner's message, ask one recall question on what the session was on, continue. The lapse is computed at
  the run's start from the same pause facts as before and shown in the state block only on the learner's own turns; a
  clock, reminder or call-review run shows none.
- **The state carries the lesson.** Every Learning run shows the open session, its plan, how many days since the last
  step and the item's own line in the turn's learning state (`ENGINEERING.md` § 16, "The Learning state block"), so the
  bot no longer calls `topic_map` to find where the lesson stands. The lesson card stays, unranked, on the learner's
  turns of an open lesson.
- Alternatives and their reasons: the design's §8 (D12 to D17).
