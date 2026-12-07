# A project's mode is an append-only history on its record, changed by the owner and logged by code

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-07
**Status:** Live
**Scope:** `src/domain/project_mode.py`, `src/domain/project.py` (`Project.modes`, `ModeChange`,
`ProjectSessionState.modes_logged`, `PendingFold.modes_through`), `src/ports/project_store_port.py` (`append_mode`),
`src/services/project_command_service.py`, `src/services/project_management_service.py`,
`src/services/project_fold_task.py`, `src/infrastructure/playbook_pilot.py`, `src/infrastructure/project_management_tools.py`.
Parent design: the project-chain ranking RFC, decision D19.

## Problem

The playbook moments are written per mode (`_for_<mode>`: a goal that is being shaped, mapped, engineered or
dispatched; an area that keeps a standard or follows a topic), but a project had no mode stored anywhere. The ranker
could not tell which moments fit, and a project whose work moved on (its result became checkable, an area took up a
standard) kept being led by guidance for the stage it had left.

## Decision

1. **Every project of a type with modes has one, required at creation.** `mode_problem` is the one rule the
   `$project` command, the specialist's creation proposal and the set-mode change share; nothing is written before it
   passes. An unclear goal starts as shaping (or mapping when the way is unknown too), and an area unsure of a standard
   starts as topic. In the command the mode value stands in the type position, so the parser is unchanged.
2. **The mode is a list on the project record, append-only** (`Project.modes`: mode, since, generation, proposal). The
   current mode is the last entry. Nothing is rewritten or removed; the store appends in one transaction against the
   mode the caller read, and refuses a closed project and a mode of another type.
3. **The owner confirms every change**: the specialist's `propose_mode` button (project channel, owner's turn only), or
   his own `$project mode <value>`. A change appends an entry and nothing else: files, conversation and settings stay.
4. **A mode change starts no generation.** Reopening is for a type change only.
5. **Code writes the log line.** At the next fold each entry past the watermark (`modes_logged`) gets one `[mode]`
   line in `log.md`, up to `modes_through` (the length of the list as the fold read it, stored on the pending fold so a
   re-apply writes the same lines). The line names the mode, the one before and who confirmed, never a proposal code.
6. **The pilot reads the record each run**: the mode goes on the ranker's contour, so `_for_<mode>` moments reach the
   run the turn after a change. The cached project block shows the mode as of the generation's start; the change's own
   system turn and the fold's line carry it in between.
7. **Records made before modes stay unmigrated**: "none yet" in status, view and help, until the owner sets one with
   the command. Nothing is written to them by a script.

## Alternatives

- **Overwrite one field in place.** Simpler to read, but the owner's rule is that axes are never overwritten in place:
  what the project was run as, and since when, is exactly what a later reader (a fold, a review of why the model led the
  way it did) needs. A list costs one array and one validator.
- **A new generation per change.** A generation is the unit of the cached prefix, the state snapshot and the turn
  archive. A mode change touches none of them, so a cut would spend a fold and a cache rebuild on a one-line change.
  The generation is recorded on the entry instead, so history still says where in the session it happened.
- **A separate collection for the history.** A second document to read on every run, with its own transaction against
  the record's current value; the list is a handful of entries per project and the record is already read.
- **The fold model writes the log line from the press frame.** Needs a token rule and trusts the model to carry
  the line, and a mode set at creation has no frame at all. Code is deterministic, cannot skip or invent a line, and
  mirrors the `[decision]` and `[retired]` lines.
- **A code guard: no dispatcher or engineer goal before a checkable result exists.** Kept as text (catalogue, tool
  descriptions, skill, moments). The only field code could test is the Brief's free text "done when", whose presence
  says nothing about being checkable, and it would tie code to a skeleton label that is not a declared template field.
  There is no reliable signal yet; if there is one, the label becomes a declared field first and the guard follows.

## Why

The ranker needs the mode as data, the owner needs every change to be his, and a record of how the project was run
has to survive later changes. An append-only list gives all three with the smallest structure; keeping the change off
the generation machinery keeps it cheap enough that the assistant may propose it whenever the work shows it. The
line in the log is code's because it states a fact about the record, not a reading of the conversation.

## Consequences

- The project record and its session state gain fields (`docs/08_concepts/DATABASE_SCHEMA.md` § 3.8); the data export
  carries them unchanged (the record is dumped whole).
- `mode` is a reserved `$project` word; no project can be named `mode`.
- A mode change mid-generation reaches the ranker at once, the cached block at the next generation.
