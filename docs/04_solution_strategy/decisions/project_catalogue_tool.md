# A project's registry records are written by tools that build the line in code

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-08
**Status:** Built (project channels, record tools)
**Scope:** `src/domain/project_catalogue_write.py`, `src/domain/project_catalogue_texts.py`,
`src/domain/project_registry.py` (`apply_record_edit`, `record_names`), `src/domain/project_fold_inputs.py`
(`next_free_id`), `src/services/workspace_service.py` (`catalogue_record`, the registry refusal, a delete's records),
`src/services/project_registry_guard.py` (`catalogues`), `src/services/project_prompt_service.py` (`registries`),
`src/infrastructure/project_catalogue_tools.py`, `src/agents/core/smart_response_agent.py`, the catalogue and Learning
`AGENT.md`, `common/SKILL.md`. RFC: `docs/10_rfcs/PROJECT_CHANNELS_RFC.md` §5.7.

## Context

A catalogue record (`materials.md`) is a positional line of nine fields after its id; Learning's `review.md` and
`mistakes.md` have eight and ten. The agent wrote them with the workspace tool, following rules on field order,
separators, the next id, the date form, alias syntax and provenance. The write-time check
(`check_written_lines`) refused a malformed line, but did not make writing one easier: Smart twice failed to add a
materials record (a wrong field count) and gave up. The owner's principle (2026-12-08): the bot describes the work in
words and never hand-writes a strict format; code builds it.

## Decision

- **Two local tools in a project run.** `catalogue(kind, op, id?, name?, aliases?, description?, <the kinds' own
  fields>, status?)` writes the catalogues; `learning(kind, op, id?, <meaning fields>, result?, status?, seen_again?)`
  writes `review.md` and `mistakes.md`. The model gives meaning; code gives the id (the fold's next free id,
  quarantined ids counted, `next_free_id`), the dates (today in the owner's zone), the starting status, a review item's
  box, due and lapses (the fold's own add), a review's date, a mistake's date and times seen, and a catalogue record's
  provenance from the run's origin (owner for his turn and `ask_alek` / `send_to_chat`, `worker`, `reminder`, `email`,
  else the origin's name); the catalogue tool's optional boolean `member_word` (a real `true` only) makes it `member`
  instead, on an add and on an update, for a record resting on another channel member's word. Every write runs the fold's edit code (`apply_record_edit`) and ends with
  `check_written_lines`; the result echoes the line with its id.
- **What code refuses.** An add whose name or alias equals a live record's (the comparison of `record_names`) writes
  nothing and returns that record; so do a catalogue add whose `ref` a live record holds and a review item recorded
  word for word (a mistake is not checked). An alias with `,` or `;`, a status of
  `merged`, a value outside a field's kind, a field the kind does not have, and a `workspace:` ref naming no file of the
  project's folder (the fold's `MATERIAL_REF_MISSING` check, now at write time) are refused with the reason. A value's
  ` · ` and line breaks are normalised. An update changes only the fields given; aliases merge without repeats or the
  canonical name; provenance changes only when `member_word` is true; a mistake seen again is reopened (its prevention did not hold, and only
  open mistakes show as recurring).
- **Workspace.** A run that declares a record tool has `create`, `str_replace` and `insert` on that tool's registries
  refused (`reason="registry"`) with a pointer to the tool. Which tools a run declares is its generation's prefix's
  (`WorkspaceSession.record_tools`, set by Smart after the prefix): a generation stored before the tools keeps the
  workspace's line check until its next fold. A `delete` of a project file also removes every catalogue record whose ref
  is `workspace:<path>`; the fold already keeps such a record removed (`gone_file_ids`).
- **Ordering.** The record tools share the run's `WorkspaceSession` lock with the workspace tool, so a copy and its
  record in one response land in that order; a record whose copy was refused is refused by the ref check.
- **Frozen per generation.** The registries are read with the project block (`ProjectPromptContext.registries`) and the
  tool list is the generation's prefix (decision `project_prefix_frozen_per_generation.md`), like `awaiting_answers`.
  A template that does not compose gives no tools and no procedure (logged at ERROR, the procedure source's own
  pattern), so a module text naming a tool never ships without it; the fold refuses that project too.
- **Texts.** The `AGENT.md` of the catalogue and Learning modules keep what the records are for and when to write
  them; the format, the id rule, alias syntax, dates, provenance and status words left them. `common/SKILL.md` lost the
  copy, read-the-last-id, write-the-rows choreography and the record step after a delete. `FOLD.md` is unchanged.

## Alternatives

- **One tool with a kind enum over catalogues and Learning.** Rejected: it would take about nineteen parameters, two of
  them (`ref`, `status`) with different meanings per kind (a material's location versus where a mistake happened;
  active/inactive versus open/fixed), and one description would have to explain two unrelated purposes. Two tools share
  the domain writer, the service method and the handler; only the declarations differ.
- **Keep the workspace write and improve the refusal.** Rejected: the refusal already named the shape; counting
  positional fields is the failure, not the message.
- **Drop the fold's `MATERIAL_REF_MISSING`.** Not done: the fold still adds records the agent missed, and the check
  guards those; for the agent's records it never fires, since the tool refused them first.

## Consequences

- Provenance is taken from the run, except that the model can flag a member's word (`member_word`): a link a member
  posted, written on the owner's turn, is stamped `owner` unless the model flags it. The flag is the model's judgement,
  so a missed flag leaves `owner`. The `learning` tool has no such flag.

- A new review item's due date is the add day; the fold resets a record new since the previous fold to the fold day
  (`_own_code_fields`), with a `REGISTRY_CODE_FIELD_RESET` warning when the days differ, as it did for the agent's `-`.
- A catalogue kind's own field named `kind`, `op` or `id` cannot be given (it would collide with a parameter); no
  shipped kind has one.
- The record tools are not on the P14 tool-field surface (`tests/support/tool_fields.py`), like `awaiting_answers`.
