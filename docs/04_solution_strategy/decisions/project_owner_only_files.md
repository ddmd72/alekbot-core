# A project's rules.md is the owner's only; its state.md, log.md and archive are the fold's

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-02
**Status:** Built (project channels, phases B and C2)
**Scope:** `src/domain/workspace.py` (`is_owner_only_path`, `is_fold_owned_path`, `parse_workspace_path`),
`src/domain/project_files.py` (creation without `rules.md`), `src/services/project_prompt_service.py`,
`src/services/project_fold_task.py`, `src/services/project_command_service.py` (the module attach).

## Context

A project's files live in the assistant's workspace, which Smart edits with its `workspace` tool from any channel and
which background steps write without a model (`write_background`, `replace_background`, `append_background`). Two of a
project's files carry authority the others do not:
- `rules.md` holds the owner's own standing lines for the project. Its text sits in the project block of the cached
  system prompt as the project's own text, outside the untrusted wrapper. A model that could write it could promote
  any text, including text a channel member or a tool result put in front of it, into a standing rule.
- `state.md` is rebuilt by the fold from the session at every fold, by section and by item id, and checked by code.
  An edit by the model between folds either collides with the fold (a generation conflict on the fold's write) or is
  silently replaced by the next fold; and the prompt carries a snapshot of it, not the live file, so the edit would not
  even reach the next turn.
- `log.md` gets each session's dated, tagged lines appended by the fold, written last so a line never exists without
  its edit; a line written by the model would repeat one the fold writes or fall out of order. The transcript archive
  (`archive/`) is written once per part when turns leave the session and stays the record of what was said.

## Decision

- **`rules.md` (`projects/<slug>/rules.md`) is owner-only.** `parse_workspace_path` refuses it for every write: every
  model command and every background write, including create, move and delete. Project creation copies the type's
  skeleton without it, so no code path ever creates it; a missing `rules.md` reads as no rules. A catalogue whose kind
  is `rules` is refused at composition. The owner writes it by saving a draft the bot made
  (`project_owner_texts_by_draft.md`): `WorkspaceService.replace_owner_file`, reached only from
  the owner's save of a draft (`ProjectTextService.apply`), is the one write path, and `parse_workspace_path(by_owner=True)` admits only an
  owner-only path there.
- **`state.md`, `log.md` and every file under `archive/` are fold-owned** (`is_fold_owned_path`). Every model command
  is refused, each with its own `Tool note:` saying why (for `state.md`: the fold rebuilds it from this session, so keep
  what matters in the conversation and the registry files). Only the fold writes `state.md`: creation copies the type's
  skeleton as its starting text, and the module attach only inserts a new module's empty sections, refusing while a
  fold's output is stored (the fold would re-apply over it); the owner's Brief save (below) replaces only the
  owner-only section. Only the fold appends to `log.md` and writes the archive. Neither the owner nor the model edits
  these files directly.
- **The Brief stays the owner's text.** It is an owner-only section of `state.md` that the fold never writes. The owner
  changes it the same way as `rules.md`, by saving a draft (`project_owner_texts_by_draft.md`); that save is the one
  writer of `state.md` besides the fold, and it replaces only that section.
- All of these rules live in one function, `parse_workspace_path`, which every workspace write path goes through; the
  regular expressions match only those names directly under a project folder (and the archive folder below it).
- A reminder's `workspace_file` may not name a project's `log.md` either (refused at set time, RFC §5.8 delta C3): a
  run pointed at the log could write into the record of what was decided and done.
- Reading stays open: the agent views every one of these files, and from any channel.

## Alternatives rejected

- **Trust the procedure text** ("never rewrite `state.md`"). An untested assumption about model behaviour, where the
  owner's rule is that what must hold is enforced in code.
- **Let the model write `rules.md` on the owner's explicit request.** A model cannot verify who asked; in a project
  channel other members write too, and a tool result can carry instructions.
- **Let the model edit `state.md` and have the fold merge.** A three-way merge of a structured document, for edits the
  fold would carry anyway from the conversation.
- **Make the owner's rules a record field instead of a file.** Splits the project from its files; the workspace already
  versions, restores, exports and shows them.

## Triggers to revisit

- The owner's way to write `rules.md` or the Brief: designed and built in `project_owner_texts_by_draft.md` (a code
  path the owner alone reaches; the Brief save replaces only its section and commutes with the fold).
- A third writer of `state.md` is proposed (the voice entry point writes the log, never the state, RFC §9).
- A project file needs the same protection: add it to the same function, not to a second place.
