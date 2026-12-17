# Decision: the Learning silence ladder is computed at read time; the return mode is the model's profile entry

**Status:** Adopted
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

- **Activity** is the later of two stored facts: the learner's last owner turn stored in the project
  (`session.last_finished_owner_turn_started_at`, read in the learner's zone) and the last call with the voice tutor
  sent to the project (its file kept under `projects/<slug>/calls/` by code, origin `tutor_call`, named by the call's
  start day). A call never sent to the project leaves no stored trace and does not count.
- **Computed when asked, nothing stored** (`domain/learning_silence.py`). On the learner's day D with the last active
  day L: the round takes 15 words after two full silent days (D - L - 1 >= 2), else 20; `learner_record`'s
  `due_today` takes the same cap (`LearningSilenceReader`), so the tool and the clock agree. On D - L == 7 the clock's
  run carries one code-written line with the days counted, pointing to the `lang-comeback` skill, and no round; when
  D - L > 7 the clock sends nothing until the learner is active again. The exact day is the once-per-stretch rule: a
  clock that misses it gives that stretch no line (accepted). The daily round is not a "task" of P18's "three
  unanswered tasks", so only the day count applies.
- **The return** is the `owner_returns` run-start event with Learning's own gap (7 days, `run_events`); its card loads
  `lang-comeback`, which writes the return mode as an entry of the profile's `modes` field. Code dates each entry and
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

- The clock and `due_today` read three stores on a Learning project's day (the project record, the user's zone, the
  `calls/` listing); nothing new is written.
- The `owner_returns` event measures its gap from the last stored owner turn only: a learner whose only activity in
  the week was a sent call is still met as returning when they next write.
- The profile line gains a fifth field, `modes`; older four-field lines read it empty (short registry lines read
  padded).
