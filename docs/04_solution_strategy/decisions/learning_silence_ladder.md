# Decision: the Learning silence ladder is computed at read time; the return mode is the model's profile entry

**Status:** Adopted; amended 2026-12-21: the learning clock that sent the round, the comeback line and recorded the bound call day was deleted (COACHING_PLATFORM_RFC §6.3 P5a), so activity is the owner turn and the kept calls; amended again 2026-12-21: Learning's own return gap and its card were deleted with the pilot's Learning branch (§6.3 P5b1), so the ladder now sets only `due_today`'s cap; amended a third time 2026-12-21: its reader (`LearningSilenceReader`) and the profile that held the return mode were deleted with the old ledgers (§6.3 P5b2), so nothing reads the ladder and `due_today` takes the full round; amended a fourth time 2026-12-23: the ladder lives in the coaching kernel (`src/domain/coaching/ladder.py`), and the owner set its first step to three full silent days (`day.ladder` (3, 7)).
**Date:** 2026-12-17
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 16, "The clock", "The silence ladder")
User guide: none — the user guide does not describe the Learning type's daily round

## Context

The language method (alek-ops `designs/learning_language_method.md` P18) asks for a ladder when a learner goes quiet:
after two days of missed drills, come back with the fifteen most needed words and spread the rest; after seven days of
silence, one short message about what is realistic now, and no layered reminders; a learner who comes back after the
silence starts in a "return mode" (one easy task tied to a real need, only the top item, tasks back one at a time),
lifted after about two weeks of answers. The method keeps a mode as a dated line of the profile's "active modes".

## Decision

- **Activity** is the latest of three stored facts (`learning_silence.project_last_active_day`, the one reading):
  the learner's last owner turn stored in the project (`session.last_finished_owner_turn_started_at`, read in the
  learner's zone), the last call with the voice tutor sent to the project (its file kept under
  `projects/<slug>/calls/` by code, origin `tutor_call`, named by the call's start day) and the day of the last call
  bound to the project, sent or not. A bound call that is never sent left no trace, so code records its day when it
  ends: `TutorCallHandoff.call_ended` hands its start to `TutorCallService.record_call_day`, which writes the learner's
  day into `Project.clock.last_call_on` (`ProjectStorePort.record_call_day`). It is a code-only field, written as one
  dotted field inside a transaction and only when the day is later, so it never overwrites the clock's round claim.
  It is the call's trace, not ladder state.
- **Computed when asked, nothing stored** (`domain/learning_silence.py`). On the learner's day D with the last active
  day L: the round takes 15 words after two full silent days (D - L - 1 >= 2), else 20; `learner_record`'s
  `due_today` takes the same cap (`LearningSilenceReader`), so the tool and the clock agree. On D - L == 7 the clock's
  run carries one code-written line with the days counted, pointing to the `lang-comeback` skill, and no round; when
  D - L > 7 the clock sends nothing until the learner is active again. The exact day is the once-per-stretch rule: a
  clock that misses it gives that stretch no line (accepted). The daily round is not a "task" of P18's "three
  unanswered tasks", so only the day count applies.
- **The return** is the `owner_returns` run-start event with Learning's own gap (7 days, `run_events`), measured by
  the same activity: the pilot asks `LearningSilenceReader.quiet_days` at a Learning owner run's start and the event
  fires when the learner writes after seven or more silent learner days. A learner who kept calling is not returning;
  once they write, that turn is the last activity, so it fires once per silence. Its card loads `lang-comeback`, which
  writes the return mode as an entry of the profile's `modes` field on that turn; the Quiet run writes no mode. Code dates each entry and
  keeps the earlier ones (like a word's `measure`); the model paces by it and lifts it with an entry of its own after
  about two weeks of answers.
- **A paused project** (its Passport's status) gets nothing from the clock.
- Gone-quiet is no code signal and no card; the signal path is unchanged.

## Alternatives rejected

- **A stored return-mode state machine** (a built and superseded version of this unit): `Project.clock` kept the
  return mode, its weekly counts and the false-count run, the clock's stored round cap and the days rounds were sent,
  and a `gone-quiet` code signal with its card raised once per stretch. Rejected: every value it stored can be read
  from what is already stored, and each stored copy could drift from the files the model and the learner see (the
  mode in code, the profile saying another). The method keeps modes in the profile, where the model reads and lifts
  them; code keeps only the thresholds it can count.
- **Counting the clock's unanswered rounds** as P18's "three tasks without an answer": the round is a daily rhythm,
  not a task the learner was asked to do, and counting it needed stored send days.
- **A stored "comeback sent" mark** to guarantee one line per stretch: the exact day already gives at most one, and a
  missed day costs one message in a rare case, against a stored field and its migration.

## Consequences

- The clock, `due_today` and the Learning return read three stores on a Learning project's day (the project record,
  the user's zone, the `calls/` listing); the only write is a bound call's day on the project's clock when the call
  ends. A failed write is logged and the call goes on; that call then does not count as activity.
- The `owner_returns` event of a Learning run no longer reads the stored owner turn's time; without the silence reader
  (a pilot built without it) or when its read fails, no Learning return fires.
- The profile line gains a fifth field, `modes`. A profile line written before it reads `modes` empty: every reader
  of a registry takes the tolerant reader (`project_template.read_record_fields`, a trailing optional field a line lacks
  reads as empty), so the clock still finds `window_start` and the tutor call and `learner_record` still read the
  profile; the line's next write writes it whole, and no data is migrated.
