# A subproject is an entry on its parent's record and a fold-owned state file; the fold moves items

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-08
**Status:** Live
**Scope:** `src/domain/subproject.py`, `src/domain/subproject_fold.py`, `src/domain/subproject_moves.py`,
`src/domain/subproject_closes.py`, `src/domain/project.py` (`Project.subprojects`, `Project.structure`,
`ProjectSessionState.structure_logged`, `PendingFold.structure_through`, `PendingFold.subprojects_folded`),
`src/ports/project_store_port.py` (`change_structure`), `src/services/project_structure_service.py`,
`src/services/project_fold_task.py`, `src/infrastructure/playbook_pilot.py`, `src/domain/moment_pointer.py`.
Engineering map: `docs/05_building_blocks/project_channels/ENGINEERING.md` § 15.

## Problem

One project often holds work of several kinds: an area kept as upkeep holds a one-off job with a result to reach, a
goal holds a side question that needs shaping. Led by the parent's type and mode, such work is led the wrong way (a
one-off job inside upkeep never gets a plan). Splitting it into a separate project cuts it off from everything it
draws on: the channel, the conversation, the files, the rules, the budget.

## Options weighed

- **A. A subproject is a `Project`** with a parent pointer. Every list, fold, prefix, inbox, reminder and spend path
  would meet a child and have to decide what to do with it (twelve `list_projects` call sites alone); depth would need a
  check everywhere.
- **B1. Sections inside the parent's `state.md`.** No type, no mode, no own template: the work is still led the
  parent's way.
- **C. Tags on items.** Same as B1, with no place for a part's own Brief or state.
- **B2 (chosen). An entry on the parent's record plus one fold-owned state file.** `Project.subprojects` holds the
  children (`Subproject`: id, names, purpose, type, mode history, close and summary); each child has
  `projects/<slug>/subprojects/<id lower>.md`. Everything else per project stays the parent's and serves the family.
  Nothing that lists or runs projects can meet a child. `Subproject` has no children field and forbids extra fields, so
  depth 2 holds by construction.

## Decision

1. **Ids** `S1`, `S2`… are one past the highest ever on the record and never reused; a closed child stays on the record
   with its outcome and three-part summary. At most five are open.
2. **Every confirmed change is a `StructureEvent`** on `Project.structure`, append-only: opened (with its title, type,
   mode and Brief), closed, mode, renamed (old and new title), moved (item, source, target). An event holds what it
   records as it was at the change, so its `[subproject]` log line is rendered from the event alone.
3. **One store transaction** (`change_structure`) applies a change: children opened and closed, modes, names, events,
   checked against a digest of the children list the proposal read; an event of the same proposal stored already is
   `ALREADY` (a repeated press writes nothing).
4. **The press records; the fold moves** (owner, 2026-12-07). The owner's press writes the record only. The next fold
   applies the events past its watermark (`structure_logged`, bounded by the pending fold's `structure_through`) in
   code, before it builds the model's inputs: a child with no file starts from its skeleton and the Brief of its
   OPENED event, and each moved item's line goes into its target and out of its source, in memory. The fold writes the
   results with its own crash-safe per-path writes, so a re-apply from the stored inputs makes the same moves.
5. **One item-id space per family, allocated in one place.** A moved item keeps its id when its target section has the
   same prefix, else takes the family's next free id at the fold, counted over every contour and the log; the id it
   left is never reused. An item the fold no longer finds, or whose target is closed or full, stays, and its log line
   says why.
6. **The family folds in one call.** The output carries a part per folded child; code applies the parent's part to
   `state.md` and each child's to its file. A closed child is folded once more as closing; `subprojects/closed.md`
   lists closed children with their summaries, rendered from the record.
7. **The prompt carries the index, never a child's state.** One line per open child in the project block; a child's
   state is read on demand (Smart: workspace view; the specialist: `get_project(subproject=)`). The ranker sees every
   open child as a contour, with its own state snapshot.
8. **A ranked card names every part it was ranked for** (owner, 2026-12-07). In a run with open children a hint reads
   `· for <names>` by plain titles, and one card for several parts is one instruction for each. There is no parent/child
   rule that drops a contour: the parent and a child may each need the same moment, and dropping one would hide it.

## Why this order of writes

At first the press wrote the child file, the record, then edited source and target files. Four failures of one class
followed: an id allocated at the proposal taken by a fold's new item, remove-before-insert losing an item on a crash, an
orphan child file after a refused press, an item left in two contours. The fold already writes every family file
crash-safely and allocates ids in one place; giving it the moves removes the whole class.

## What stays the family's

Channel, session, fold, prefix, rules, modules, materials, notes folders, inbox, awaiting-answers list, reminders,
spend, model: the parent's, unchanged. Decisions in force, open questions and the Handoff are the parent's sections
and never move.

## Consequences

- A child opened since the last fold has no file until the next fold; the views show it from its OPENED event and list
  the items queued to move.
- A family fold before the fold token knows `subprojects` fails every time, so code ships before the token upload and
  the first child is opened after both.
