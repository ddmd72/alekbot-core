<!-- living-doc
covers:
  src/domain/coaching_types/learning/
-->
# Coaching type Learning (engineering map)

The human page for the platform this type belongs to is [coaching/README.md](../coaching/README.md); this page is the
technical map of the Learning type's own code. The design is
[`COACHING_PLATFORM_RFC.md`](../../10_rfcs/COACHING_PLATFORM_RFC.md): §4.1 says where every piece of a type lives,
§5.6 what Learning holds, §6 the cleanup that takes Learning out of the general files, §13 the build plan. How a Learning
project behaves today (its modes, its ledgers, the word clock, the tutor calls) is told in
[project channels](../project_channels/ENGINEERING.md) § 16; this page does not repeat it.

## Purpose

Learning is the first coaching type. Its code is being gathered out of the general folders into the type's own
package, so that the host ends up naming no type (COACHING_PLATFORM_RFC §6, wall rule 3 in §7.1). That happens in
steps: the type's ledger rules were its first file (P5b2), its domain modules moved in P6, its services, the learner
tool and the learner cases of the workspace service move in P7, and P8 turns on the wall rule that forbids host files
to import the package. Until then the modules below are imported by host files exactly as before the move: P6 changed
paths, not behaviour.

## What lives where

**Pure code, `src/domain/coaching_types/learning/`.** Moved here in P6 unchanged in content (names, signatures, values),
except for their import paths:
- The words ledger: `ledger_rules.py` (the format of a words line, named by `template.yaml`'s `rules: words`),
  `word_schedule.py` (the word clock, which reads that format), `word_leech.py` (the leech threshold).
- The learner record tool's pure side: `learner_record_write.py` (the lines code builds) and `learner_record_texts.py`
  (its declaration and answer texts).
- The course: `course_map.py`, `course_pack.py` (a language's pack under `src/skills/projects/types/learning/packs/`),
  `topic_map.py` (a block's status from `words.md`), `phrase_sheet.py`.
- Code signals: `learning_signal.py`, `learning_signal_finders.py`, `learning_signal_texts.py`; the silence ladder:
  `learning_silence.py`.
- The voice tutor's pure side: `tutor_binding.py`, `tutor_call_block.py`, `tutor_call_review_texts.py`,
  `tutor_lesson_opening.py`, `voice_learnt_phrases.py`, `voice_lesson_note.py`, `lesson_call.py`.

`learning_signal_finders.py`, `learning_silence.py` and `voice_lesson_note.py` have no production importer left (only
their tests import them); the RFC keeps them for the type's later steps (§5.6.1), so they
moved with the rest.

**Still outside the package until P7** (on the Learning list of `tests/support/coaching_wall.py`, which the wall's rule
1 bans from the kernel): the services `src/services/tutor_call_service.py`, `src/services/tutor_call_review_task.py`,
`src/services/tutor_call_handoff_service.py`, `src/services/tutor_binding_service.py` and
`src/services/lesson_call_item_type.py`; the learner cases of `src/services/workspace_service.py`; the learner part of
`src/infrastructure/project_catalogue_tools.py`.

**Data and texts:** `src/skills/projects/types/learning/` (`template.yaml`, the packs, `SKILL.md`, `FOLD.md`, the
skeleton) and the box skills `src/skills/smart/lang-*`.

**Tests:** the moved modules' own tests are in `tests/unit/coaching_types/learning/`; the host tests that import a
Learning module stay next to the host code they test. The ledger rules' test is `tests/unit/domain/test_ledger_rules.py`.

## Invariants and traps

- **The package is domain code.** Its modules import only stdlib and `src/domain/` (`make typecheck` runs
  mypy strict over them). They reach the general domain modules they build on (`project_registry`, `project_template`,
  `project_catalogue_write` and the like) with three-dot relative imports, and each other with one dot.
- **The ledger rules are loaded by name.** The template loader computes
  `src.domain.coaching_types.<code>.ledger_rules` from `template.yaml`'s `code:` (the host's one computed import, wall
  rule 7; `src/adapters/filesystem_project_template_loader.py`), and `ledger_rules.py` imports only stdlib and
  `src.domain.project_template`. Renaming the package or that file breaks startup, not an import.
- **No old paths.** Nothing is re-exported from the modules' old places in `src/domain/`: an import of an old path
  fails at once.
- **The wall.** The kernel never imports this package (`tests/unit/architecture/test_arch_coaching_wall.py`, rule 1,
  through its ban on `coaching_types`); the package imports from the kernel only `src.domain.coaching.api` (rule 2).
  Host files still import it until P8 (rule 3).

## Where to start reading

- `src/domain/coaching_types/learning/word_schedule.py` and `src/domain/coaching_types/learning/ledger_rules.py` — the
  word clock and the words line.
- `src/domain/coaching_types/learning/learner_record_write.py` — what the learner record tool writes.
- `src/domain/coaching_types/learning/tutor_call_block.py` — what a tutor call is given at its start.
- `tests/support/coaching_wall.py` — where the kernel and the types live, and what is still on the Learning list.
