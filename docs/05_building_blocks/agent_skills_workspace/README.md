<!-- human-doc
about:
  src/skills/
  src/domain/skill.py
  src/domain/workspace.py
  src/ports/skill_repository.py
  src/ports/workspace_store_port.py
  src/adapters/filesystem_skill_loader.py
  src/adapters/firestore_skill_repository.py
  src/adapters/gcs_workspace_adapter.py
  src/services/skill_service.py
  src/services/skill_file_resolver.py
  src/services/workspace_service.py
  scripts/validation/dry_run_workspace.py
  src/infrastructure/skill_tools.py
  src/infrastructure/workspace_tools.py
  src/utils/skill_md.py
  src/utils/safe_regex.py
  scripts/skills/
  scripts/validation/workspace_review*.py
-->
# Agent skills and workspace

## What it is for

Smart, the main chat agent, keeps two things for its own work. Both are **pulled, never pushed**: nothing from them sits
in the prompt except a short catalog of skill names with their trigger lines, and Smart reaches for them only when a
request calls for it.

A **skill** is a named procedure: a trigger line saying when it applies, and a body saying what to do. When a request
matches a trigger, Smart loads the body and follows it. Skills are Smart's own tools, not specialists it delegates to.
There are two kinds. **System skills** ship with the product and are read-only. **Custom skills** belong to one owner
and are saved only when the owner confirms.

The **workspace** is a set of versioned files that Smart builds and follows between conversations and runs: a running
log, a checklist a reminder updates, a notes file a skill appends to. It is how an instruction that must "keep state"
gets somewhere to keep it.

Its folders say whose a file is:

| Folder | What it holds |
|---|---|
| cases | the bot's own long-running work for the owner, one file or folder per case: a plan, a running record, a reminder's or a recurring job's working file |
| projects | only the owner's projects, one folder each, with or without a channel; nothing of the bot's own sits there |
| references | where things live and how to find them |
| scratch | drafts, removed a week after the last change |
| binary files | binary files (PDF, images, scans) that belong to no project; a project keeps its own in its folder |

What they are not:
- Neither stores facts about the owner. Facts go to [memory](../memory/README.md), and only by the owner's own save.
- The workspace is not the owner's [drive](../user_drive/README.md); it is the bot's working area.
- A skill is not a prompt token. Tokens are the system's own instructions, uploaded by the operator; a skill is a
  procedure the owner or the product authors for Smart to use on request.

## How it fits

- It lives inside [Smart](../smart_orchestrator/README.md): both are local tools of that one agent, offered per
  request. Smart's catalog block sits in the prompt next to the standing directives; see [prompts](../prompts/README.md).
- Skill files and workspace files are read through the ordinary [file reference](../file_conversion/README.md) path, as
  references of their own kind, so any tool that opens a file can open them.
- [Self-reminders](../self_reminders/README.md) can bind to a workspace file: a firing reminder is told which file to
  work on.
- The [external task queue](../external_task_queue/README.md) is where an owner's skills decide when work is handed to
  an outside worker, and where a worker's result comes back as a workspace file.
- The workspace lives in its own versioned storage bucket, separate from file storage for chat uploads.

## How it works

**Skills.**
1. On every Smart request, the owner's skills are listed: system skills merged with the owner's custom ones. The
   catalog goes into the prompt. If the store cannot be read, the system skills still work.
2. When a request matches a trigger, Smart asks for the skill. The body comes back as a marked tool result, together
   with references to the skill's other text files.
3. The loaded body is kept in the turn's full history text and a neutral stub in its summary. When the turn ages out,
   the body drops from the prompt and the stub tells Smart it can load it again. A body still visible in history is not
   loaded twice, unless a newer version exists. In a project channel the turn's kept tool results already hold the
   body, so it is stored once, there, and stays until that turn leaves the project's session.
4. Authoring happens only in an interactive chat. Smart can propose a skill; the proposal is checked and shown to the
   owner as a rendered preview, with a save command. **Only the owner pasting that command saves it.** Listing,
   deleting and reading skills are owner commands too; reading sends the owner the whole skill as files.
5. System skills are read from the repository at startup. A malformed one stops the boot instead of quietly vanishing.
6. A system skill may name the project types it belongs to. Such a skill is offered only while the bot works in a
   project of one of those types; in the main chat and in other projects it is not offered. A skill that names no
   type is offered everywhere. A skill naming a type that does not exist stops the boot.
7. In a course's channel the catalog lists only the course's own texts. The texts on handing work to a specialist are
   named by the hand-over tool instead, and the owner's other skills are not listed. All of them still load by name, and a
   wrong name is answered with every name there is.

**The workspace.**
1. Smart gets one tool, with a small set of commands: view, search, create, edit, insert, copy, rename, delete,
   restore and history. It is available wherever storage is configured, in chat or in a background run.
2. A command never raises. A rule, a conflict, a missing file or a storage failure each come back as a short tool
   note the model can act on.
3. Every change is checked against the version the run last saw. Within one run, commands apply in the order the model
   wrote them, and a write cut off by the turn clock cannot leave a half-applied change.
4. Files are meant to grow: appending and reading the tail are cheap. Deleting and renaming are soft; the previous
   version stays restorable, and the tool warns when a skill or a reminder still names the file.
5. Code that stores a file without a model turn, such as a worker's delivered result, writes through a separate path
   that creates but never overwrites.
6. Binary files (PDF, images, scans) live in two kinds of folder only: the account-wide binary-files folder and a
   project's own files folder, so a project's files go with the project. Both are copy-only: the model
   cannot create or edit them and search skips them; the file-opening tool opens them by their workspace path.
7. Where a file sits decides who touches it. A project's folder belongs to that project: only the project's own work
   changes it. A run that belongs to no project, such as the main chat, reads every folder, keeps its own work in the
   cases folder and hands a project what it should get through the project's inbox; when it tries to write a project's
   folder, it is told those two ways. A run bound to a project reads and writes only that project's folder, because a
   project's channel may have other readers and its conversation should carry only the project's own work; what it
   needs from elsewhere reaches it through its inbox or from the owner, and its listings and searches show only its
   folder. The same rule holds wherever a workspace file is read: the workspace tool, the file-opening tool, a file
   handed to a specialist or used as a picture's reference, a skill drafted from a file, a task's attachment. See
   [project channels](../project_channels/README.md).
8. A file that code keeps and adds to, such as a ledger the system writes, can be marked read-only by the code that
   writes it. The bot sees the mark in listings and file headers, can read and search such a file and copy it to
   work on the copy, and is refused any change, move or delete of it, so its edits cannot collide with what code
   writes next.

## Principles and what must never break

- **Pulled, never pushed.** Skill bodies and workspace files appear in the prompt only when Smart asks for them. This
  keeps the prompt small and means a stale file cannot silently steer a turn.
- **A skill is followed word for word, so its text is checked on every write.** A custom skill cannot take the name of a
  system skill. System skills skip the check because they arrive through code review.
- **Nothing is saved without the owner.** A model can draft a skill; it can never save one.
- **Tenancy is the object name.** The owner's id comes from the run, never from a tool argument, and a path cannot
  step outside the owner's own prefix.
- **A delete must never erase history.** In a versioned bucket, deleting a specific version destroys it for good. The
  adapter retires the live file instead, so every earlier version stays restorable.
- **A retry that landed is not a conflict.** If a write already went through, a repeated request reports success.
- **Background writes are allowed, and labelled.** Every version records who wrote it: chat, a background task, or a
  voice tool. Origin labels, history and restore are the safety net, not write gates, with one exception: a project's
  folder, which only that project's own work changes (item 7). Files in the inbox folder are written from outside the
  bot, so reading them wraps the text as outside content.
- **Which project a run belongs to is decided by code**, from where the run came from, never from what a model says.
- **The workspace has no injection defence of its own.** The bot can schedule any instruction for itself, so the real
  defence is the system-turn fingerprint that marks who is speaking, not rules about folders. See
  [system voice](../system_voice/README.md) and [trust and untrusted content](../../08_concepts/trust_and_untrusted_content.md).
- **A missing file is not protected by code.** Creating a path that was deleted succeeds. What guards it is the wording
  of the "missing file" answer, which tells the model who removed it and to offer restore, not recreate. That holds only as
  far as the model follows it.
- **Evaluation runs never touch the live bucket.** Local development shares the real storage, so test harnesses wrap the
  service in a dry-run version.

## Decisions behind it

- [Agent skills RFC](../../10_rfcs/AGENT_SKILLS_RFC.md): the catalog, how a body lives in history, authoring and text files.
- [Agent workspace RFC](../../10_rfcs/AGENT_WORKSPACE_RFC.md): the owner's decisions, the storage design, the tool
  contract, reminders, and the review criterion.
- [A course's channel is a room of its own](../../04_solution_strategy/decisions/course_own_room.md): the short catalog.
- [Agent skills](../../04_solution_strategy/decisions/agent_skills.md) and
  [agent workspace storage](../../04_solution_strategy/decisions/agent_workspace_storage.md).
- [Project workspace gate](../../04_solution_strategy/decisions/project_workspace_gate.md) and
  [the cases folder](../../04_solution_strategy/decisions/workspace_cases_root.md): who writes and who reads a
  project's folder, and where the bot's own work lives.
- [System turn fingerprint RFC](../../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md): why the defence is who is speaking.

## Where to start reading

1. `src/infrastructure/skill_tools.py`: what loading a skill returns, and when it short-circuits.
2. `src/services/skill_service.py`: how a proposal becomes a draft, and the checks on every write.
3. `src/domain/skill.py`: the catalog and how a body lives in history and becomes a stub.
4. `src/infrastructure/workspace_tools.py`: the per-run session, the ordering lock and the shielded writes.
5. `src/adapters/gcs_workspace_adapter.py`: the versioned storage and the soft delete.
