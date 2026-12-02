# A project's rules.md is the owner's only; its state.md is the fold's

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

## Decision

- **`rules.md` (`projects/<slug>/rules.md`) is owner-only.** `parse_workspace_path` refuses it for every write: every
  model command and every background write, including create, move and delete. Project creation copies the type's
  skeleton without it, so no code path ever creates it; a missing `rules.md` reads as no rules. A catalogue whose kind
  is `rules` is refused at composition. How the owner writes it from chat is parked by the owner (the `$project rules`
  word is reserved and answers "not available yet").
- **`state.md` (`projects/<slug>/state.md`) is fold-owned.** Every model command is refused with a `Tool note:` that
  says why: the fold rebuilds it from this session, so keep what matters in the conversation and the registry files.
  Background writes may write it, and there are exactly two: the fold, and the module attach's structural insert of a
  new module's empty sections, which refuses while a fold's output is stored (the fold would re-apply over it).
- Both rules live in one function, `parse_workspace_path`, which every workspace write path goes through; the regular
  expressions match only those two names directly under a project folder.
- Reading stays open: the agent views both files, and from any channel.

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

- The owner's way to write `rules.md` (or the Brief) from chat is designed: it must be a code path the owner alone
  reaches, never a model command.
- A third writer of `state.md` is proposed (the voice entry point writes the log, never the state, RFC §9).
- A project file needs the same protection: add it to the same function, not to a second place.
