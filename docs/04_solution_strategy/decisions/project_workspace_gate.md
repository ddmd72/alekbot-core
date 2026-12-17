# A project's folder is written only by its own runs, and read by no other project's run

Human docs: docs/05_building_blocks/project_channels/README.md, docs/05_building_blocks/agent_skills_workspace/README.md
User guide: projects

**Date:** 2026-12-14
**Status:** Built (PROJECT_INBOX_RFC §5 S5, with its read twin). Superseded in part by `workspace_cases_root.md`
(2026-12-17): the gate decides by the path and the run alone, with no project list read; a project's run reads and
writes only its own folder; the bot's own work moved to `cases/`; every refusal is a `Tool note:`.
**Scope:** `src/domain/workspace.py` (`parse_workspace_path`, `foreign_folder`, `refusal_line`),
`src/domain/run_project.py` (the run's project), `src/agents/base_agent.py` and `src/handlers/agent_worker_handler.py`
(where it is set), `src/services/workspace_service.py` and `src/services/file_conversion_service.py` (`_read_workspace`;
where it is read), `src/infrastructure/drive_operations.py` and `src/agents/file_management_agent.py` (the refusal as a
result).

## Context

A project's files live in the assistant's workspace under `projects/<slug>/`. A project has one writer model: its
conversation and its fold keep its state, so a change made from elsewhere is a change they never heard of, and only a
project's own runs write its folder, so outside content read by an unrelated run cannot reach it. The owner decided on 2026-12-03
that only a project's own channel and its own background work write its files; anything from elsewhere goes into the
project's inbox (PROJECT_INBOX_RFC). The inbox (S1 to S4) was built first, so the gate (S5) could ship without
breaking "say it in the main chat, the bot puts it in the project".

A project channel may have members (a tutor, a colleague), and the model's reply there is read by them, so a run bound
to a project reads only its own project's files (and everything that belongs to no project); the owner decided this on
2026-12-14 (PROJECT_CHANNELS_RFC §5.9).

## Decision

One rule, in `parse_workspace_path`, given the run's project (`room`) and the owner's project slugs (closed included):

- **Writes (S5).** A model command that changes a path under `projects/<x>/`, `<x>` a project, is refused unless `<x>`
  is the run's own project. Background writes (the fold, a module attach, the create, an external task delivery) and the
  owner's save of `rules.md` are never gated. Top-level `projects/<name>.md` files and subfolders that name no project
  pass.
- **Reads.** A run bound to a project reads its own folder and everything that belongs to no project; another project's
  folder is refused, and a listing or a search over the whole workspace or `projects/` leaves those files out. A run of
  no project (the main chat, a call, an ordinary background run) reads every folder.
- **The run's project** is set by code from the run's context, never by a model: the slug of `history_session_id` when
  it is a project session of this user, else `project_run_slug`, which `notify` sets for a project's own reminder that
  fires in the main chat (`project_inbox_sending.project_room`, the same value the inbox's sender uses).
- **It is held for the execution** (`domain/run_project.py`), a `ContextVar` like the billing ledger and the project
  spend tag (`billing_execution_scoped_ledger.md`). `BaseAgent.process` sets it from the message context for every agent
  execution; `AgentWorkerHandler.handle_task` sets it around a queued task's prefetch and run. A token reset in a
  `finally` ends it, so an execution awaited inline leaves nothing on its caller, and a Task copies the context, so
  concurrent executions never see each other's. An outer project is kept: a specialist reached from a project's run
  stays bound to that project and cannot unbind itself.
- **It is read in the two places that apply the rule**: `WorkspaceService` (the workspace tool) and
  `FileConversionService._read_workspace`, which every other read of a `workspace:` ref passes (`open_file`,
  `send_file_to_user`, a delegation's prefetched `file_ref`, a drive copy's source, the image and video generators'
  reference images, `draft_skill`'s `from_file`, an external task's attached files). No caller passes the project.
- **The project list** is read (`ProjectRegistryGuard.slugs`, one `list_projects`) only for a path in another project's
  folder, at most once per workspace-tool execution. A failed read refuses the command (fail closed).
- **The refusal** is a `Tool error:` that names the path's project and says this run works only on its own project; it
  points to no other route (the main chat's project board already explains the inbox). The file specialist answers it as
  a result, not a failure, so the model is not told to correct its input and retry.

## Alternatives

- **No read gate** (writes only, as §4.2 first designed). Rejected by the owner: a project channel is shared, and the
  inbox makes cross-project reading unnecessary for the work; the main chat, which only the owner reads, keeps it.
- **A check per caller** (the workspace tool, `open_file`, the prefetch, each with its own test of the path). Rejected:
  the read paths of a `workspace:` ref are many and grow, and a copy of the rule drifts. The rule lives once in the
  domain, and every non-tool read funnels through `_read_workspace`.
- **Threading the project through each caller** (a `room` argument on `open`, `prefetch`, `resolve_file`,
  `resolve_bytes`, passed down by the coordinator, the file specialist and `DriveOperations`). Built first and replaced:
  each new reader of a `workspace:` ref had to thread it too, and a reader that forgot the argument read unbound. The
  execution's value closes the whole class: a reader inherits the binding of the execution it runs in.
- **The tool handler resolving the project list itself** (RFC §4.2's wording). The service owns the reader and the
  handler shares one cached copy per execution, so the gate is the same wherever `WorkspaceService` runs.

## Consequences

- A bound run that needs another project's material asks the owner, who hands it over through that project's inbox.
- A new reader of `workspace:` refs needs nothing: it reads through `_read_workspace` inside some execution. A new entry
  point that runs agent work outside `BaseAgent.process` (as the queued task's prefetch does) sets the scope itself.
- A read made outside any agent execution or queued task finds no project set and reads as a run of no project.
