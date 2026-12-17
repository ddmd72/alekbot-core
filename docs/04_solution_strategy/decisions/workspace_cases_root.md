# The bot's own work lives in cases/; a project's run works only in its own folder

Human docs: docs/05_building_blocks/agent_skills_workspace/README.md, docs/05_building_blocks/project_channels/README.md
User guide: projects, workspace, cases

**Date:** 2026-12-17
**Status:** Built; ships with the one-time move of each user's files (`scripts/migration/workspace_cases_move.py`)
**Scope:** `src/domain/workspace.py` (`FOLDERS`, `run_folder_refusal`, `parse_workspace_path`, the listing, the moved
note, `inbox_copy_path`, `reminder_workspace_file_refusal`, the move constants), `src/services/workspace_service.py`,
`src/services/file_conversion_service.py`, `src/infrastructure/workspace_tools.py`, `src/agents/notes_agent.py`,
`src/services/project_management_service.py` (`InboxHandover`), `src/domain/external_task_delivery.py`
(`TaskOrigin.project`), the project block, the place texts and the board header. Supersedes in part
`project_workspace_gate.md`.

## Context

`projects/` held two things: the owner's projects (one folder each, created by code) and the bot's own long-running
files (`projects/<name>.md`, and folders that named no project). The gate therefore had to ask the owner's project list
whether `projects/<x>/` was a project, once per execution, and refuse when the read failed. A project's run could read
everything that belonged to no project, so the bot's own notes could reach a project channel whose members are not the
owner. A project without a channel was "not a project" in the tool's words, which was false.

## Decision

- **A fifth root, `cases/`,** holds the bot's own long-running work, one file or folder per case. `projects/` holds only
  the owner's projects, each with or without a channel. Only code creates a folder under `projects/`, so the path says
  whose a file is and no project list is read.
- **One path rule** (`run_folder_refusal`, called first in `parse_workspace_path`, before the owner-only, fold-owned and
  code-owned checks, so their notes are reached only where they are true):
  - a run of no project reads every folder; it writes no file under `projects/<x>/` (R1: the refusal names
    `cases/<rest>` for the bot's own work and the inbox route for what the project should get) and no file directly
    under `projects/` (R3);
  - a run bound to project y reads and writes only `projects/y/` (RP), because its channel may have other readers and
    its conversation should carry only the project's work; "" and `projects/` list only its folder.
  - Every refusal is a `Tool note:` naming the next step. Background writes and the owner's save stay ungated.
- **Inbox sends on the bot's own judgement** are allowed (marked as its judgement; the project asks the owner first).
- **A workspace file handed to a project goes as a copy** in the target's folder (binary in `files/`, outside content
  in `inbox/outside/`, other text in `inbox/`), made right before the item is stored; the sender must be able to read
  the source. A drive or chat file still goes by its ref (PROJECT_INBOX_RFC A6 amended).
- **A reminder's working file** lives in `cases/`; a project's own reminder keeps its file in that project's folder.
  Both are checked at the write, where the reminder's project is known.
- **An external task a project's run created** carries the project (`TaskOrigin.project`) and its result is written to
  `projects/<slug>/external_tasks/`. Past results stay in `references/external_tasks/`; they are not moved.

## Alternatives

- **Keep the project-list read** and only add `cases/`: still a read per execution, still a fail-closed refusal on a
  store blip, and a top-level `projects/` file would stay ambiguous. Rejected.
- **Let a project's run read what belongs to no project** (the 2026-12-14 rule): the bot's own notes could surface in
  a channel others read. Rejected by the owner on 2026-12-17.
- **Hand files over by ref only** (A6 as first written): a project's run could no longer open them. Rejected.
- **Resolve the project of an external task at delivery from its channel**: a resolver and a failure mode for a value
  the creating run already knows. Rejected for `TaskOrigin.project`; a channel rebound mid-task is an accepted edge.

## The sitting and the reverse

The move is one sitting: a dry run per active user before the merge, the reminders scheduler and the shared worker queue
paused, merge, deploy from a clean `main`, the move per user, then a check (a second dry run shows nothing to move, an
old path says "moved to", a project channel lists only its own folder) and resume. The reverse moves the current bytes
at each `cases/` path back and lists the reminders created after the cutover that name `cases/`, then a revert PR and a
deploy. Data goes first, then the code.

## What history loses

A moved file starts a new history at its new path; its old versions stay readable at the old path (`history`, `view`
with a generation, and the "moved to" note) but cannot be restored across paths. A reversed file lands on top of its old
history.

## Notes

- A folder `projects/<x>/` that is no project moves to `cases/<x>/`; `$project <x>` is then free. A later project named `<x>` would share the old paths' versions, which `history` shows marked "moved to".
- A project named `cases` would collide with the move's map; the dry run refuses to run while one exists.
