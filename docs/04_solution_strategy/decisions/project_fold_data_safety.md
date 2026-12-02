# The project fold is safe against redelivery, overlap and outside edits by storing its answer first

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-02
**Status:** Built (project channels, phase B)
**Scope:** `src/services/project_fold_task.py` (`ProjectFoldTask`, its module docstring is the full flow),
`src/services/project_fold_files.py`, `src/domain/project.py` (`PendingFold`, `FoldPathRecord`, `FoldBaseline`,
`SessionCut`), `src/adapters/firestore_project_store.py` (`save_pending_fold`, `record_fold_path`,
`abandon_pending_fold`, `commit_cut`). RFC: `docs/10_rfcs/PROJECT_CHANNELS_RFC.md` §5.5 and its "Delta as built".

## Context

A fold rewrites the project's `state.md`, edits registries, appends to notes and `log.md`, writes the transcript
archive and cuts the session. It runs as a Cloud Task, which can be delivered twice (the worker claim fails open and is
released on a 5xx or 429), and several triggers (idle, ceiling, `$new`, unbind) can fold one generation. Meanwhile the
owner keeps working (new turns arrive), the agent writes registries, and a module attach may insert sections into
`state.md`. The workspace bucket keeps old versions only for a while. A fold that half-lands — files from one model
answer, the archive from another, a log line without its edit, turns cut but not archived — corrupts the project in a
way nobody notices.

## Decision

1. **One answer per generation, stored before any write.** The checked output is saved as the pending fold with a
   random fold id and the folded range (`save_pending_fold`). The first fold stored for a generation wins; any other
   fold of that generation, and any redelivery, re-applies the stored output and makes no model call. Only the winner's
   id may commit the cut, and only with exactly the range it stored, so turns that arrived meanwhile stay live.
2. **Recompute from what was read, not from the live files.** The pending fold stores the generation of every input it
   read (`run_inputs`). A re-apply computes from those versions; the live file may already hold the fold's own adds.
3. **Each path once, recorded.** Every write is stamped with the stored fold id, made under the generation read and
   recorded on the pending fold when it lands (`record_fold_path`). On a conflict the path's history decides: the fold's
   own version counts as landed; a file deleted meanwhile is skipped and never recreated; another writer's version gets
   the same output applied over it (item and record edits are by id; an append appends) and is checked again.
4. **Log last.** The order is `state.md`, the registries, the notes, then `log.md`, then the archive, then the cut.
   The log carries the base lines plus every path's extra lines (a quarantine a recompute found), so a crash never
   leaves a log line whose edit did not land, and a line is never written twice. A skipped file gets no log line.
5. **Abandon only before anything landed.** When a recompute over an outside edit fails its checks, or a version the
   fold read is gone from history, the fold is abandoned while no path is applied (`abandon_pending_fold`; the next
   trigger calls afresh). Once a path landed the fold cannot be abandoned: the outside edit wins for that path, the path
   is skipped and the owner gets one warning after the cut.
6. **Baseline at the cut.** The cut stores each live registry as the next fold's baseline (`seen`) in the same commit
   as the new snapshot: as written; a skipped one with the previous baseline (so the next fold applies this session's
   changes to it once); an untouched one as read. The next fold never derives `seen` from version history. A later
   generation with no complete baseline fails closed and tells the owner.
7. **Archive before cut, all or nothing.** Every leaving turn is loaded before any write; a missing one stops the fold
   with nothing written, archived or cut. The archive path carries the generation, so a retry meets its own file.
8. **The owner hears only what retrying cannot fix,** in the main chat (the primary, else the last active channel,
   never a workroom), never once per trigger: that the project cannot fold (no baseline, past the cut cap, a refused
   workspace write) once per project, generation and reason (`claim_blocked_notice`, `folds/blocked`); that a stored
   output cannot finish once per stored output and kind (`claim_fold_notice`); and after the cut one note of the
   defects repaired and the paths left to an outside edit. A successful fold posts nothing in the workroom.

## Alternatives rejected

- **A three-way merge of `state.md`.** The only other writer is the module attach, which refuses while a fold is
  pending; a merge engine for one structural case is not worth its risk.
- **A new model call on every retry.** Two answers could land in one generation: `state.md` from one, the archive and
  the kept turns from another.
- **Deriving `seen` from the bucket's version history.** Old versions expire; the baseline must outlive them.
- **Restoring the previous files on failure.** Checking before any write means a failing fold writes nothing; after a
  partial landing the stored output, not a restore, finishes the job.
- **Relying on Cloud Tasks dedup.** A task name dedupes only for about an hour (`worker_task_dedup.md`); correctness
  rests on the stored state and the compare-and-set cut.

## Triggers to revisit

- A second writer of `state.md` that cannot wait for a pending fold.
- Abandoned or failed folds show up in the weekly reading (`[ProjectFold]` lines) often enough to need a cheaper path.
- The last-resort mechanical cut (RFC §5.5, not built) is built: it must follow the same order and never cut unarchived turns.
