<!-- living-doc
covers:
  src/domain/project.py
  src/domain/project_archive.py
  src/domain/project_checks.py
  src/domain/project_command.py
  src/domain/project_composition.py
  src/domain/project_files.py
  src/domain/project_fold.py
  src/domain/project_fold_inputs.py
  src/domain/project_fold_request.py
  src/domain/project_packages.py
  src/domain/project_prompt.py
  src/domain/project_registry.py
  src/domain/project_template.py
  src/domain/project_tool_activity.py
  src/domain/project_turn_keys.py
  src/domain/project_views.py
  src/domain/chat_channel.py
  src/ports/project_store_port.py
  src/ports/chat_channel_info_port.py
  src/adapters/firestore_project_store.py
  src/adapters/filesystem_project_template_loader.py
  src/adapters/slack/channel_info_adapter.py
  src/agents/project_fold_agent.py
  src/agents/project_keepalive_agent.py
  src/services/project_command_service.py
  src/services/project_fold_files.py
  src/services/project_owner_access.py
  src/services/project_prompt_service.py
  src/services/project_prefix_service.py
  src/services/project_session_service.py
  src/services/project_session_target.py
  src/services/channel_session_handoff.py
  src/services/project_text_service.py
  src/services/project_draft_service.py
  src/services/project_draft_event_sender.py
  src/services/project_draft_event_task.py
  src/domain/project_draft_event.py
  src/domain/project_draft_event_texts.py
  src/services/project_close_reminders.py
  src/domain/project_close_reminders.py
  src/services/project_draft_save_choice.py
  src/domain/project_owner_text.py
  src/domain/project_draft.py
  src/domain/project_draft_receipt.py
  src/ports/project_draft_repository.py
  src/adapters/firestore_project_draft_repository.py
  src/infrastructure/project_text_tools.py
  src/composition/project_*.py
  src/infrastructure/project_flags.py
  src/agents/projects_agent.py
  src/services/project_management_service.py
  src/infrastructure/project_management_tools.py
  src/domain/project_proposal.py
  src/domain/project_catalogue.py
  src/domain/project_catalogue_write.py
  src/domain/project_catalogue_texts.py
  src/infrastructure/project_catalogue_tools.py
  src/services/project_registry_guard.py
  src/domain/project_cost_table.py
  src/domain/project_management_texts.py
  src/domain/project_names.py
  src/domain/project_spend.py
  src/domain/project_thread_note.py
  src/ports/project_spend_recorder.py
  src/domain/project_inbox.py
  src/domain/project_inbox_texts.py
  src/domain/project_inbox_sending.py
  src/ports/project_inbox_port.py
  src/adapters/firestore_project_inbox.py
  src/skills/projects/
  src/skills/playbook/
  src/domain/playbook.py
  src/domain/run_events.py
  src/adapters/filesystem_playbook_loader.py
  src/agents/playbook_selector_agent.py
  src/infrastructure/playbook_pilot.py
  src/composition/playbook_pilot_setup.py
  src/skills/playbook_moments/
  src/adapters/filesystem_moment_playbook_loader.py
  src/adapters/gemini_decision_ranker_adapter.py
  src/services/chain_ranking_service.py
  src/domain/moment_index.py
  src/domain/chain_selection.py
  src/domain/subproject.py
  src/domain/subproject_fold.py
  src/domain/subproject_moves.py
  src/domain/subproject_closes.py
  src/services/project_structure_service.py
  src/domain/moment_vocabulary.py
  src/domain/run_inputs.py
  src/domain/word_schedule.py
  src/domain/word_leech.py
  src/domain/code_signal.py
  src/domain/learning_signal.py
  src/domain/learning_signal_finders.py
  src/domain/learning_clock_state.py
  src/domain/learning_clock_round.py
  src/domain/learning_clock_texts.py
  src/domain/learning_lesson_offer.py
  src/domain/learning_silence.py
  src/domain/learner_record_write.py
  src/domain/learner_record_texts.py
  src/domain/course_map.py
  src/domain/course_pack.py
  src/domain/course_record_write.py
  scripts/learning_course_map_seed.py
  src/domain/topic_map.py
  src/domain/phrase_sheet.py
  src/domain/tutor_binding.py
  src/domain/voice_binding.py
  src/domain/coaching_hooks.py
  src/domain/call_opening.py
  src/domain/call_file_source.py
  src/domain/tutor_call_block.py
  src/domain/tutor_call_review_texts.py
  src/domain/tutor_lesson_opening.py
  src/domain/voice_learnt_phrases.py
  src/services/learning_clock_service.py
  src/services/learning_signal_reader.py
  src/domain/learning_run_start.py
  src/domain/lesson_pause.py
  src/services/learning_silence_reader.py
  src/services/tutor_binding_service.py
  src/services/tutor_call_service.py
  src/services/tutor_call_review_task.py
  src/services/tutor_call_handoff_service.py
  src/composition/tutor_call_setup.py
-->
# Project channels: engineering map

The human page for this block is [README.md](README.md) next to this file. The design and its deltas as built:
[`PROJECT_CHANNELS_RFC.md`](../../10_rfcs/PROJECT_CHANNELS_RFC.md). The fold's worker task (answers, retries,
deadline, dedup key) is documented where every `/worker` task is: `docs/07_deployment/SCHEDULERS.md`, which owns
`src/services/project_fold_task.py`, `src/services/project_fold_scheduler.py` and `src/domain/project_fold_task_keys.py`.
Smart's side of a project turn (the pinned execution, the prompt layout) is in
[Smart orchestrator](../smart_orchestrator/ENGINEERING.md) § Flows, 6.

## Purpose

A Slack channel bound by `$project` to one project of its owner. The owner's turn goes straight to Smart, with no
Router (no triage, no per-message memory search, no reminders list); its history is the project's session, read and written under its own id and sent whole; the project's provider,
tier and thinking effort are pinned; the project block (procedure, owner's rules, state snapshot) sits in the cached
static prompt. A fold condenses the session into the project's workspace files under `projects/<slug>/`, archives the
folded turns and starts the next generation of the session.

## Owned data

**Firestore, collection `{prefix}projects`** (`EnvironmentConfig.projects_collection`; layout in the module docstring of
`src/adapters/firestore_project_store.py`, the table in `docs/08_concepts/DATABASE_SCHEMA.md` § 3.8). Firestore only:
there is no object store for turns. The record `{user_id}:{slug}` holds no large text; turns, the state snapshot, the
registry baseline, the pending fold, the request frame and the generation's prefix are their own documents, each text inline up to
`CHUNK_BYTES` and chunked under a per-content version past it, and refused past `MAX_CUT_BYTES` (one commit's room)
with `ProjectContentTooLarge` before anything is written. A closed project keeps its record with `archived`
(`ProjectArchive`: the outcome and when; § 9); nothing of it is deleted. What the project cost is one more document
under the record, `usage/summary` (§ 11), what other places handed to the project waits in the record's
`project_inbox` subcollection (§ 12), and what the bot asked and waits on is the record's `project_awaiting_answers`
subcollection (§ 14).

**The turn note** (`Project.turn_note`, `src/domain/turn_note.py`; alek-ops `designs/learning_state_layer.md` §3.5,
widened to every project). The latest note on the bot's own reply
(`TurnNote`: the three parts of the latest reply's answer object, `NOTE_KEYS`, each cut to `NOTE_PART_MAX_CHARS`, with
`run_started_at` and `missed_at`) is written only in the reply's own append transaction (`append_turn(..., note,
run_started_at)`, `note_after_reply`): a later-started run's note or miss is never replaced by an earlier run's, and a
reply without a note, or with one that does not validate, marks the stored one missed (`missed_at`: the latest miss);
an unanswered owner turn stored no reply and leaves the note as it is. The note never fails a turn and
never enters the stored history; it names no turn, so which turns a fold keeps stays the fold model's choice.
Every Smart project run asks for the three keys (`_PROJECT_RESPONSE_SCHEMA`; Claude gets them only from the token
`OUTPUT_FORMAT_JSON_PROJECT`, which both project profiles list in place of `OUTPUT_FORMAT_JSON`) and reads them out of
the one parsed answer object (`extract_note`). Smart scrubs each part with the turn's key and returns the `ReplyNote`
under `TURN_NOTE_METADATA_KEY` (absent when the reply held none; a project reply without a note logs one INFO line,
`[SmartResponseAgent] turn_note missed project=<slug> origin=<origin> provider=<p> model=<m>`). The handler (owner
turn, late long-turn answer, unanswered turn) and `UserNotificationService` (background run) pass the note and the run's
start mark, taken before the run, to `ProjectSessionService`. At the next run of any project, except a Learning run with
the pilot on (its state block carries the note), the stored note is one keyed turn-local hint part after the turn note
(`turn_note_render.render_turn_note`: the three parts quoted with `signal_value`, each line within
`NOTE_PART_MAX_CHARS`, a fourth line when a later reply carried none), never stored. Only the owner's `$new` command
clears the note (`ProjectSessionService.clear_turn_note`, called by `_request_project_fold` before the fold is queued;
it also sets `session.note_cleared_at`, and a run that started before it writes no note after it); a fold keeps it,
a model switch's `new` fold included. Decision: `decisions/project_turn_note.md`.

**The mode** (`Project.modes`, `src/domain/project_mode.py`; decision `decisions/project_mode_history.md`). Every goal
or area project has a mode (`goal-dispatcher`, `goal-engineer`, `goal-shaping`, `goal-mapping`, `area-standard`,
`area-topic`: the values of `MODES` in `moment_vocabulary.py`, each starting with its type's name). The record keeps the
**history**, oldest first, append-only: a `ProjectModeEntry` is `mode`, `since`, `generation` (the session generation
when it took effect) and `proposal` (the code of the saved draft, None for the owner's own command); the current mode is
the last entry (`Project.mode`). Nothing is rewritten or removed (`ProjectStorePort.append_mode` appends in one
transaction and answers `ModeChange`: set, no project, archived, changed meanwhile, wrong type). The model validator
refuses an entry whose mode belongs to another type and generations that decrease. `[]` is a record made before modes:
it shows "none yet" and its mode is set by the owner. `ProjectSessionState.modes_logged` counts the entries a fold has
written a `[mode]` line for; `PendingFold.modes_through` is `len(modes)` as the fold read it.

**Subprojects** (`Project.subprojects`, `Project.structure`, `src/domain/subproject.py`; § 15). A child is an entry on
its parent's record, never a `Project`: id (`S1`…, never reused), title and aliases, purpose (one line, at most 150
characters), type (`template`), its own mode history, when and by which press it opened, its close (outcome, three-part
summary, `folded` once a fold applied it) and the closed child it `replaces`. At most five are open. Every confirmed
change appends one `StructureEvent` to `Project.structure` (append-only); `ProjectSessionState.structure_logged` counts
the events a fold has applied and logged. A child's state is the fold-owned file `projects/<slug>/subprojects/<id
lower>.md`; its snapshot of the generation is `state/snapshot_<id>` under the record.

**Workspace files** (the versioned workspace bucket, `src/services/workspace_service.py`): `projects/<slug>/state.md`,
`log.md`, `rules.md` (the owner's, never created by code), the registries and notes the type and modules declare, and
a project's binary files under `projects/<slug>/files/` (binary only, copy-only, opened by `workspace:projects/<slug>/files/<name>`;
`workspace.is_binary_path`, AGENT_WORKSPACE_RFC §6 delta 2026-12-02), and the transcript archive `projects/<slug>/archive/<yyyy-mm>/<generation>.md` (or `<generation>/part-NNN.md`,
`src/domain/project_archive.py::archive_paths`). Every background write is stamped with its origin
(`background:project_create`, `background:project_attach`, `background:project_fold`, `background:project_close`
for the Passport's status line written at a close or a reopen).

**Channel binding** (`{prefix}channel_bindings`, `src/domain/channel_binding.py`): `kind = "project"`, `project_slug`,
`created_by` = the owner. The binding is the source of truth for routing; `Project.bound_channel` follows it.

**Turn context keys** (`src/domain/project.py`, `src/domain/project_turn_keys.py`): `history_session_id`
(`project:{user_id}:{slug}`, `project_session_id`), `history_window = "full"`, `project_execution` (the stored setting
as a dict); response metadata `tool_activity`, the last call's prompt size, `request_frame`.
`message.context["session_id"]` keeps naming the channel's own session.

## Flows

### 1. A turn in a project channel

1. `ConversationHandler._binding_for_turn` reads the binding fresh (never the five-minute cache);
   `ConversationHandler._resolve_session_mode` checks a project binding before any other binding kind.
2. A sender other than the binding's creator: `ConversationHandler._store_member_turn` stores a member turn on the
   owner's project session (the display name as the label outside, the text inside the untrusted wrapper (`domain/project_member_turn.py`) and cut to `MEMBER_TEXT_MAX_CHARS` at store time; no Router, no Smart) when `ProjectOwnerAccess.allowed`
   finds the stored owner active and whitelisted; otherwise it is dropped. An `app_mention` in a project channel is
   dropped: the same text arrives as a plain message event.
3. The owner's turn: the handler puts the history keys and the setting on the context, marks the owner turn's start
   (`ProjectSessionService.mark_owner_turn_start`) and sends the turn to `smart_response_agent_{user_id}`, not to the
   Router (owner decision 2026-12-04): the project's model is pinned, so a triage's complexity would change nothing, and
   the Router's memory search and the owner's reminders list belong to the main chat. Everything else the turn needs
   stays where it was: `$` commands are taken by the adapter before the handler, the long turn's clock, watcher and hard
   stop are the handler's, attachments ride the message parts, and the Quick fallback runs as before. Smart drops
   `enriched_context` and `agent_notes` in project mode whoever set them. Background runs into the session never went
   through the Router (`notify` addresses Quick or Smart; the fold and the keep-alive are their own agents). When the project record cannot be read
   (`ConversationHandler._project_record` raises), the turn runs no model at all, neither Smart on the ordinary
   resolution nor the Quick fallback, since the project may pin its execution:
   `ConversationHandler._unreadable_project_notice` answers with the fixed localized `PROJECT_SETTINGS_UNREADABLE`
   notice, marked as a fallback answer, so the session keeps only the owner's message, unanswered. Smart, Quick and the fallback read
   `history_session_id or session_id` through `ProjectHistoryReader` (a `project:` id goes to the project session,
   any other to the session store; an unreadable project session fails the turn). A model switch posts no line into the channel (`decisions/chat_carries_conversation_only.md`); the record has no `model_notice`
   flag any more (a record stored with it still loads).
4. Smart (see the Smart map, Flow 6) returns the answer, this turn's tool activity as text
   (`src/domain/project_tool_activity.py`), the prompt size of its last call, the request frame and the instant it
   stamped the live user message with (`USER_MESSAGE_AT_METADATA_KEY`), and, when one model served the whole run on an
   adapter that keeps them, the turn's native items (`NATIVE_ITEMS_METADATA_KEY`, § 2 "Native turn history").
5. `ConversationHandler._save_project_owner_turn` appends the owner turn (text, tool activity, answer, the prompt text
   built from them, that instant as `message_at`, which `turns_to_history` stamps the user message with, the
   history mark Smart returns, § 2, and the native items when Smart returned them) under the chat turn id, then saves
   the request frame stamped with the turn's seq, then
   `ProjectFoldScheduler.after_owner_turn` enqueues the idle fold (its delay from the stored frame's provider, § 10)
   and, over the ceiling, the ceiling fold, then, when
   the frame was stored, `ProjectKeepaliveScheduler.after_owner_turn` enqueues the first cache keep-alive ping (§ 10). A
   reply that is the fallback's is stored as an unanswered owner turn (the owner's message alone). A turn that passed
   the long-turn mark goes the same way: `_finish_long_turn` stores its answer through `_save_project_owner_turn`
   (`message_at`, frame, folds, keep-alive, the inbox take), and `LongTurnService.mark` writes no pair into a project
   session, so the owner's words are stored once. A long turn that failed, was cancelled or was lost stores the owner's
   words as his own turn, unanswered for `long_turn` (`_save_unanswered_long_turn`), never quoted inside a `late:`
   system note: a note is the system's voice, and the fold would not count the words as the owner's.
6. Background writers aimed at the channel (`UserNotificationService.notify`, `notify_document_link`) store a
   background turn through `ProjectSessionTarget` when the channel is the caller's workroom: `text` is the bare alert
   every reader reads, `sent_text` the user message as the run sent it (the `[System: …]` frame; for an alert whose
   history form differs, that form framed, with the live alert as a turn-local part after it) and `message_at` the
   run's stamp, which the history re-sends. The last-active fallback
   of `UserNotificationService.resolve_channel` skips any workroom, and a failed read of the primary or of the last
   active channel's binding posts nothing (fail closed: `is_workroom` raises on a read error).
7. A project's own reminder (`AgentNote.project_slug`, set by `NotesAgent` on create from the `about_this_project`
   flag in the owner's project turn, never by its model, never by an update) fires through
   `UserNotificationService.notify(project_slug=...)`: `ProjectSessionTarget.workroom` finds the bound channel at fire
   time (only while its binding still names the project), the run is pinned to the project's setting and stored as a
   background turn, and `holds` re-checks the channel just before the post (moved: the post goes to the primary, the
   turn stays in the project session). No workroom: the main channel, with a line in the alert saying why. A failed
   read runs nothing and retries. A post in the workroom opens with the owner's Slack mention (their `slack` platform
   identity); the primary fallback and ordinary reminders carry none. In a workroom a change to another project's reminder is refused with a `Tool note:`;
   a `workspace_file` naming a project's `log.md` is refused at set time (RFC §5.8, delta C3).
   Before its run, a project's reminder passes the reminders gate (`ExecuteReminderTask(reminder_fire=)`, hook 4 of
   § 17): a held fire is stamped as delivered and ends silent (a one-time note removed, nothing run or posted, status
   `held`); a failed gate lets the fire run. The default gate runs every fire, and an ordinary reminder never asks it.
8. The reminder notices of a project turn (set, updated, deleted) go to the workroom: `NotesAgent` passes the turn's
   `origin_channel_id` / `origin_platform` as `notify_raw`'s override when the context's `history_session_id` is a
   project session of this user (`_ProjectRun.channel`). That covers an owner turn (the conversation handler sets the
   origin) and a background run into the workroom, a reminder editing itself included (`notify` sets the origin and the
   history id); delegation copies the context whole. Any other turn passes no override, and `resolve_channel` decides
   as before (primary, then last active).

### 2. Generations and the provenance key

`ProjectSessionState`: the current generation is `kept_seqs` (verbatim turns from earlier generations) plus every seq
from `active_from_seq` to `next_seq - 1`. Seqs are allocated by the store in the transaction that stores the turn, and a
caller turn id (`turn_ids/{sha256}` marker) makes an append idempotent. `generation_key` is drawn at create and again
inside `commit_cut`'s transaction; `Project.current_key` is what Smart and the fold key code-written text with. The
request frame records the generation and key of the turn it came from, and the fold keys its final message with the
frame's key, never the record's (a cut may have rotated it). The key never reaches a stored turn, the archive, the
export or a log (`decisions/project_provenance_key_per_generation.md`).

**The note on where the conversation stopped** (`ProjectSessionState.thread`, `src/domain/project_thread_note.py`). The
fold's optional `thread` (two or three sentences on where the talk stopped) is stored by `commit_cut` on the record of
the generation the cut starts; every cut writes the field, "" included (a fold that wrote none, a closing fold), so a
note never outlives its generation. `generation_history(thread, turns)` renders it as the first message of that
generation's history, in a fixed English frame (a reminder, not the owner's message, the details in Handoff), as one
user message with `created_at` 0, so no time stamp and the same bytes on every request: Smart (through
`ProjectSessionService.load_history`), the fold and the keep-alive all render the history through it, so the cached
prefix holds. It is no turn: no seq, no owner mark, no `turns` block line, not among the owner texts a decision quote is
checked against. Before the owner's first message of the generation it is one user message more, so the history
hygiene (`sanitize_tool_history`) joins it to that message, as it joins a member's message: the note is that user
message's first part. About 100 tokens per request; capped at `THREAD_MAX_CHARS` (800) by a fold check
(`THREAD_TOO_LONG`).

**The history's order** (`domain/project.py::history_order`). A turn gets its seq when it is stored, at its run's end,
so a background turn stored while an owner turn ran has a lower seq than the owner turn although the owner's request
never saw it. The owner turn stores `history_mark`: the `next_seq` its request read the history with
(`GenerationHistory.next_seq`, carried to Smart in the session's metadata under `HISTORY_NEXT_SEQ_KEY` and back under
`HISTORY_MARK_METADATA_KEY`). `history_order` places that owner turn right before every turn whose seq is at least
the mark; every other turn keeps its seq's place. `generation_history` renders in this order and the keep-alive cuts
in it (`ProjectKeepaliveAgent._messages`), so the next request's history up to the owner's own words is what his
request sent. The fold's turns block and the archive list the turns in this order too, so `keep` and `off_topic`
name the turn the model read at that place (`ProjectFoldAgent._messages`, `project_fold_inputs.archive_turns`). The
seq itself is unchanged: the inbox take, the frame stamp and the fold's seqs use it as before. A mark below the
generation's `active_from_seq` (the owner turn ran across a fold cut) is dropped when the turn is stored
(`append_turn`): the turn keeps its seq's place, after the turns the cut kept.

**Native turn history (OpenAI GPT-6.2+, `docs/10_rfcs/NATIVE_TURN_HISTORY_RFC.md`).** A past owner turn replayed as
its `prompt_text` is not what its run sent, so the next turn's cache stopped at that turn's own words. On a model of
`OpenAIAdapter._INSTRUCTIONS_AFTER_INPUT_PREFIXES` the turn also keeps its native items:
- *Request.* Every project request (Smart's turn, the keep-alive, the fold) sets `LLMRequest.project_layout`, so the
  adapters lay the shared history out alike, with or without turn-local parts. On those models the adapter sends the
  turn's whole context in top-level `instructions` (never kept in history): the anchor and persona, the turn-local parts
  after the own words, the engine's turn-local notes on a tool-results message (in a project request the delegation
  engine marks its wrap-up and pilot notes turn-local) and each result's `guidance` field, named by its call; the
  `function_call_output` holds the result alone. Outside text (`MessagePart.third_party`: the inbox items, an email
  under review, what arrived while a long turn ran) stays a user item.
- *Storage.* At the end of a project turn Smart asks the provider for `native_items(run, model)` unless the run rotated
  (`_EffectiveExecution.rotated`) or a fallback answered a call (`served_by_fallback`); the OpenAI adapter returns the
  run's output items as the SDK sent them (`model_dump(mode="json", exclude_unset=True)`) and the outputs as converted,
  or None (another provider's message in the run, a tool result with a file, a call without its output, a model without
  the channel). The handler stores them as the owner turn's `native` (`NativeItems`: provider, model, items) in the
  turn's content document; a turn over `MAX_CONTENT_BYTES` with them is stored as text alone (logged), never refused.
- *Replay.* `turns_to_history` puts a turn's `native` on its model message (`Message.native`, never dumped). The OpenAI
  adapter sends the items in place of the text when `native.model` is the request's model and the model has the
  channel; every other adapter and model sends the text. Not `raw_content`: the history is not provider-locked, so a
  turn's first call still fails over and the other provider reads the text. Smart, the keep-alive and the fold all
  render through `turns_to_history`, so all three replay natively with no code of their own; the fold's turns block,
  the archive, the export (which leaves `native` out) and every other reader keep the text form.
- *Keep-alive.* When the pinged turn kept native items for the frame's model, `ProjectKeepaliveAgent._messages` keeps
  its model message after the own words, and the OpenAI adapter sends a prefill-only request's last native message
  only through its last `function_call_output`: the ping re-sends the input of that turn's last call, the entry the
  next turn reads (probe: reads the whole tail, writes nothing). Without native items the ping ends at the own words.

### 3. The project prompt

`ProjectPromptService.load` returns the current key, the setting and the project block
(`src/domain/project_prompt.py::render_project_block`): the procedure (the type's `SKILL.md`, then the common
`common/SKILL.md`, then each module's `AGENT.md`, from `project_skill_source`; a function of the loaded texts, so the
block is the same text on every rebuild), the owner's `rules.md`, and the generation's state snapshot in the untrusted
wrapper, then the newest part of `log.md` (`recent_log`, `recent_log_tail`: whole `## Session` blocks, newest kept, up to
`LOG_TAIL_MAX_CHARS` = 3000 characters; absent or empty log: no key). The fold is the log's only writer and ends by
starting a new generation. The block's stamp is the generation alone (owner rule: a project session's prefix never
changes mid-session, every change reaches it at the fold), so the block is built once per generation, from the files
as they are then (at the fold's cut or `$new`): one record read per turn, the files read only when a generation's
block is built. Nothing saved between folds rebuilds it: not a `rules.md` or Brief save, a module attach or detach, or
a rename. The live `state.md` never reaches the prompt between folds, and nothing replaces the generation's snapshot
but the close's status line (`replace_state_snapshot`); a saved Brief or `rules.md` reaches the model at once through
the turn after its save, which quotes it (§ 7), and the block at the next generation. A process that builds the block
later in a generation (a restart, a second instance) reads the files as they are then, and its candidate is answered
with the generation's stored prefix of the same key.
While the record's generation is 0 (the project was never folded) the block carries one comment line saying this is
the project's first session, nothing is set up beyond what it was created with, and the first session in
`project_skill` applies (`render_project_block(..., generation=)`, keyword-only). The generation is the stamp the
block is held by, so the line leaves with the first cut and the block stays one cached unit per generation.

**The nonce of the marked bodies** (`state_snapshot`, `recent_log`, one nonce for both) is derived, never drawn:
`project_prompt_service.block_nonce` is `keyed_digest(SECRET_DIGEST_KEY, "project_block_nonce", …)` of the user, the
slug, the project's creation instant and the stamp (the generation), cut to 16 hex characters; composition passes the
key (`ProjectPromptService(nonce_key=…)`), a test may pass a fixed `nonce_source`, and a service with neither is
refused. So every process (a deploy, a second instance) builds the same nonce for one generation; a random nonce per
process broke every project's cache on each new instance. The marking keeps its strength: the wrapped texts are written
before the generation they are shown in exists (the fold that starts it), and the key is server-only, never
`project.current_key` or anything else a model sees.

**The generation's prefix** (`decisions/project_prefix_frozen_per_generation.md`). Smart builds the tools, the system
prompt and the response schema on every project run, as a candidate frame, and sends what
`ProjectPrefixService.prefix_for` (`src/services/project_prefix_service.py`) returns: the frame stored in the
record's `frames/prefix` while its `prefix_key` (`domain/project.py::prefix_key`: generation, block stamp, provider,
model, thinking effort, `PREFIX_VERSION`, and one digest of the prompt tokens' text, the tools and the response schema)
equals the candidate's; otherwise the candidate, stored by
`claim_prefix_frame` (one transaction over the record and that document: the first writer of a key wins and a
concurrent writer of the same key gets the winner's frame back; another key replaces it). The returned frame is
also the request frame the handler stores for the fold and the keep-alive (§ 10). So within one generation,
everything the account adds to the system prompt (life facts, standing directives, location, the skills catalog) is
what the generation's first request read; what the main chat learns later reaches the project at the next fold or
`$new`, and so does a fact the owner removed himself (a Cabinet delete, a review answer that sets it aside): no count of
removals keys the prefix. What still rebuilds the prefix mid-generation is a change the key holds: a model or
thinking-effort switch, and a token upload, a tool or intent switched, or a schema change, which alter the digest: the token text comes from the assembly's cached static template
(`build_for_agent(template_out=…)`: no fact, no extra read). A request whose facts or skills could not be read
(`degraded`) sends the stored prefix of the same generation, stamp, provider, model, thinking and version whatever its
content, and never stores its own. A store error or a missing
record sends the built frame and stores nothing (logged; the cost is the cache, never the turn). Smart's local
tool handlers follow the prefix's declarations (`SmartResponseAgent._prefix_local_tools`). `PREFIX_VERSION` is
raised with any change to how Smart builds the frame, so a deploy never reuses a prefix the old build made. A project
frame always carries `EXTERNAL_REMINDER` as a second static block after the project block: members' turns arrive
wrapped as outside content, and a turn-local block would break the stored prefix (version 2).
Known limits: the keep-alive interval (`keepalive_s`) is the first writer's of the key; two processes whose caches
disagree (a template cached before a token upload, an agent built before an intent was switched) replace each
other's prefix until their caches refresh, which the main service's single instance limits to a deploy's overlap.

### 4. The fold

Triggers, the payload, the answers and the delivery cap: `docs/07_deployment/SCHEDULERS.md` (`project_fold`). The
runner is `ProjectFoldTask`; its module docstring is the authoritative flow. In outline:

1. Re-read the record; leave on a stale generation, for any trigger but `close` on a closed project (`archived`), or
   for an idle fold superseded by a later owner turn.
2. A pending fold of this generation is re-applied from its stored output, no new call.
3. Otherwise read the inputs at known generations (`state.md`, `log.md`, each registry and note) and the registry
   baseline (and the live `rules.md`, read only, for the `rules` block the fold's `owner_drafts` start from), and
   make the call: `ProjectFoldAgent` resends the stored request frame with the session's history rendered as Smart
   reads it and appends one keyed user message (`render_fold_message`: the `OUTPUT_FORMAT_PROJECT_FOLD` token and the
   blocks code builds). The fold object travels as JSON text inside Smart's `full_response`. A frame whose
   provider or model no longer matches the project's setting is refused (`stale_frame`); nothing is called. The fold
   message is request-local (`Message.request_local`): Claude puts no cache breakpoint on it (nothing reads it after
   the cut) and reads the history at the last two stored user messages, where the owner's turns wrote it
   (`tests/unit/agents/test_project_fold_cache_wire.py`).
4. `apply_fold` merges and checks (`dropped_headings`: every module section heading the composed template no longer
   holds, `ProjectPackages.module_headings`, so a detached module's sections leave `state.md` here and their ids are
   not counted as vanished). The heavy call is asked again only from the cache
   (`decisions/project_fold_cached_retry.md`). The task hands the agent the same check (`check`: `apply_fold` over the
   inputs it read, the close's outcome applied) through `run_fold`, so one judge sees every answer: a tool call, an
   empty answer, a fold object that does not parse, or one with violations. A rejected answer is asked for again in
   the same request, up to `MAX_PARSE_RETRIES` (2) times: the first request's messages unchanged, then the rejected
   fold text as a model message (none for a tool call or an empty answer) and a keyed correction
   (`render_fold_correction`: what happened, the problems in the untrusted wrapper, the whole fold object asked for
   again), both request-local, so Claude's breakpoints stay on the owner messages the first call read
   (`tests/unit/agents/test_project_fold_cached_retry_wire.py`). The gate is measured on the first call: no retry when
   it was re-served by the fallback provider (`rotation`), reported no usage or input (`no_usage`), or read less than
   80% of its input from cache (`PROJECT_FOLD.retry_min_cached_share`, `cache_miss`); every retry also needs the
   agent's budget (`timeout_ms` from the start of the fold) to hold one `call_timeout_s` (`no_time`). A refusal or
   exhausted retries fail the call `fold_invalid_output` (the detail: the reason, the first call's cached share, the
   provider and model, the faults by code); the task answers `failed` (200) and posts one ops alert (`alert_sink`,
   best effort), as it does when its own check after the call refuses the answer. A redelivery never re-makes the
   call for what an answer said; only a provider error or a timeout asks Cloud Tasks for another delivery (503). So
   code writes every strict line (`render_items`, before the
   merge): an item given as `fields` gets its line in the template's field order (`-` for an empty one), a decision's
   `basis` given as `{turn, quote}` becomes the owner's own words from that turn (`project_quote_span.closest_span`,
   below; the quote is only a pointer, so a quote across the owner's line breaks parses with its whitespace collapsed,
   and only an empty one is a shape error), each decision added gets its `[decision]` log line `<id> <decision>`
   unless the model's log names the id, and a log entry may be `{date, tag, text}`, rendered in the template's line format. An item's text still loses a
   leading copy of its own id. The delivery is one `project_fold.delivery` span, ERROR when it ends `failed`; the log
   names the failed checks by code only.
5. The checked output is stored as the pending fold (`save_pending_fold`, first fold of a generation wins; on a closed
   project only an output marked `closing`, so a fold whose call began before the close stores nothing), then the
   writes: `state.md`, the registries, the notes, `log.md` last, then the archive, then `commit_cut` with the new
   snapshot, the registry baseline and the fold's `thread` (§ 2; none on a closing fold), and the trigger of the fold
   that cuts as the next generation's `session.cut_by` (`FoldTrigger`; None on a record from before it): the one way
   code tells the owner's own cut (`$new`, `$project off`) from a cut by the prompt's size or the owner's quiet
   (`ProjectSessionState.restarted_since_owner_turn`, read by the Learning lesson card, § 16). Then the folded turns'
   documents are deleted.

The data-safety design (one answer per generation, recompute from the inputs read, log last, abandon only before
anything landed, the baseline at the cut): `decisions/project_fold_data_safety.md`.

**Knowledge kept across sessions** (alek-ops design `project_lead_rails.md` §6). The checks `apply_fold` runs for it:
- *Decisions with a basis.* The core's `D` items are `decision · since:date · basis`
  (`project_composition.DECISION_FIELDS`, all required). An added decision, or an update that changes the basis, is
  grounded: `accepted your proposal: <wording>`, or the owner's words in quotation marks (straight, curly,
  guillemets), each quote found in an owner turn of the folded session after NFKC, one apostrophe, casefold and
  collapsed whitespace (`DECISION_QUOTE_NOT_OWNERS`; no quote and no accepted proposal: `DECISION_BASIS_UNGROUNDED`;
  a session with no owner turn: `DECISION_WITHOUT_OWNER_TURN`). The model points, code copies: a basis given as
  `{"turn": n, "quote": …}` must name an owner turn of the folded session (else `DECISION_QUOTE_NOT_OWNERS`), and code
  writes the window of that turn's words, as long as the quote, that is most like it (word keys folded as above, then
  difflib's letter-by-letter ratio over the joined keys; an exact window first; the first on a tie). No threshold: the
  one refusal is a quote sharing no word with the turn, which says the pointer is wrong. Whatever is written is the
  owner's own words. Every added decision has a `[decision]` log line naming its id, which code writes when the model's
  log has none (`DECISION_NOT_LOGGED` stays as the invariant). The fold task passes the owner turns by number
  (`_owner_turns_by_seq`): the session read for the call, and on a re-apply the folded turns loaded for the archive;
  none leaves the quote check out and a pointer's quote is taken as given. A
  decision line written before the fields (one value: the decision alone) stays valid, is never reported unreadable,
  and an update must give it all three fields. No live data is migrated.
- *The mode line.* Code writes it, never the model: for each history entry from `session.modes_logged` up to
  `PendingFold.modes_through` the fold adds one `[mode]` log line (`mode_line`: the mode, the one before it, and
  whether the owner's press or command confirmed it; never the proposal's code). `modes_through` is `len(project.modes)`
  read once with the record and stored on the pending fold, so a re-apply builds the same lines, and the cut sets
  `modes_logged` to it (`SessionCut.modes_logged`); an entry appended while the fold's call runs is the next fold's. A
  mode set at creation is logged the same way (it has no press frame). A pending fold stored before the field
  (`modes_through` None) writes no `[mode]` line.
- *The notes hub.* In a template with a notes folder, every item of a section with a `note` field links a note that
  exists or is appended to now (`TOPIC_NOTE_MISSING`, named by the hub's first field: Goal `subject`, Area `topic`).
- *Dated batches.* `FoldApplication.appends` leads each note's batch with `### <fold date> (fold)` (`NOTE_BATCH_STAMP`),
  so the writes, a conflict's re-append and a re-apply all append the same lines.
- *Material refs.* A catalogue record with a `ref` field whose ref is `workspace:<path>`, new or changed since the
  previous fold (`seen`), must name a live file of the project's folder (`MATERIAL_REF_MISSING`). The fold task lists
  the folder (`ProjectFoldFiles.live_paths`) only when a catalogue has a `ref` field, at the call and again at a
  re-apply (not stored on the pending fold): a file removed in between fails the re-apply's base check. The agent's
  record tools check the same at write time (below), so the check fires only for a record the fold itself adds.
- *A material deleted with its record.* Code restores a registry record removed since the previous fold, except a
  catalogue record whose `workspace:` ref (as the previous fold left it) names no file of that same listing: the owner
  had the file deleted and the workspace's `delete` removed its record with it (`project_registry.gone_file_ids`), so it
  stays removed, with no warning and no `REGISTRY_ID_VANISHED`; the `views` pre-check uses the same listing. No extra
  read: no listing (no `ref` field) restores every record as before; a drive or web ref is always restored. The archive
  keeps its links.
- *The record tools* (decision `project_catalogue_tool.md`). Smart writes a catalogue with `catalogue` and Learning's
  `review.md` / `mistakes.md` with `learning` (`infrastructure/project_catalogue_tools.py`), declared on every run of a
  project whose composed template has such a registry (`ProjectPromptContext.registries`, read with the block from
  `project_registries_source`, frozen per generation with the prefix). The model gives meaning; code builds the line
  (`project_catalogue_write.write_record`: the next free id as the fold counts it, `project_fold_inputs.next_free_id`;
  today's dates in the owner's zone; the starting status; a review item's box, due and lapses and a review's date; a
  mistake's date and times seen; a catalogue record's provenance from the run's origin, `provenance_for`, or `member` when the catalogue tool's `member_word` is true), applies it
  with the fold's own edit code (`project_registry.apply_record_edit`) and ends with `check_written_lines`. An add whose
  name or alias equals a live record's (`record_names`), a catalogue add whose `ref` a live record holds, or a review
  item already recorded, writes nothing and returns that record; a mistake seen again is reopened; a `workspace:` ref
  naming no live file of the project's folder is refused. A template that does not compose gives no tools and no
  procedure (`project_registries_source` returns None). `WorkspaceService.catalogue_record` writes the registry under the generation it read and re-reads once on a conflict; the project's
  template comes from `ProjectRegistryGuard.catalogues`. The tools share the run's `WorkspaceSession` lock with the
  workspace tool, so a copy and its record in one response land in that order. A workspace `delete` of a project file
  removes every catalogue record whose ref is `workspace:<path>` and says so in its result.
- *A registry line that does not parse.* A run that declares a record tool (`WorkspaceCall.record_tools`, set from the
  generation's tool list) has `create`, `str_replace` and `insert` on that tool's registries refused
  (`reason="registry"`) with a pointer to the tool. Any other registry write (a chronology; the main chat; a generation
  whose prefix predates the tools) is checked line by line: `create`,
  `str_replace` and `insert` on a registry of the project (`ProjectRegistryGuard.ledger_for`, built by
  `build_project_basis` before the container and given to `WorkspaceService` as `registry_ledger`) check every line the write brings with the fold's reader
  (`project_registry.check_written_lines`) and answer a `Tool note:` naming each bad line and the shape; a line the file
  already held is never judged. One already in the file does not fail the fold either: a record line whose id is sound
  and whose fields do not parse, which the fold leaves exactly as it found it, stays as written, out of the views, and
  is a `REGISTRY_LINE_MALFORMED` warning (`PROJECT_FOLD_WARN_LINE_UNPARSED_KEPT`) on the fold that first finds it; a
  line the previous fold already left (`seen`) is not reported again. The fold may still repair it with an `update`.

**Owner notices.** A successful fold posts nothing into the workroom unless it has something to tell. Notices go
through `UserNotificationService.notify_ui_notice` with the project's bound channel as the override (read with the
record), literally and not into history; only a project with no channel (an unbind fold) falls back to the primary
chat, else the last active one, which is never a workroom (owner decision: every project message in the project's
channel):
- *cannot fold* (`PROJECT_FOLD_BLOCKED_*`: no registry baseline, the snapshot and baseline past the cut cap, the
  workspace refusing a write): once per project, generation and reason (`claim_blocked_notice`, stored in
  `folds/blocked`), whether or not a fold is pending, not once per trigger;
- *stuck* (`PROJECT_FOLD_STUCK`: a stored output that no longer applies after part of it landed, or leaving turns still
  missing at the delivery cap): once per stored output and kind (`claim_fold_notice`);
- *warnings* (`PROJECT_FOLD_WARNINGS`): after the cut, when the fold repaired a defect or skipped a path an outside
  edit had changed. Every line is a `PROJECT_FOLD_WARN_*` string of the owner's UI language (`UserNotificationService.ui_text`,
  uk/en/fr/es): a repaired defect carries its string and fields (`FoldViolation.notice`, built by `warning()`), a skipped
  path stores them as JSON in its path record (`warning`); fields are identifiers, paths and quoted project text only.
  The English `detail` of a violation stays for the model and the logs.
- *owner drafts* (`owner_drafts`, `decisions/project_owner_texts_by_draft.md`): after the cut, each proposal is drafted
  (`ProjectTextService.draft`, origin `fold`) and posted to the project's channel
  (`UserNotificationService.post_project_draft`); a refused proposal is a `PROJECT_FOLD_WARN_DRAFT_DROPPED` line of
  the warnings notice; a store or post failure is logged;
- *every failure path logs at ERROR* besides its notice: a call that raised or failed, no budget left for a call, an
  answer that failed its checks, a write kept changing, a refused workspace write, a cut too large, missing turns, a stored output that no
  longer applies. A delivery that ends `failed` also logs the summary line at ERROR.

### 5. `$project`

Grammar: `src/domain/project_command.py`. Flows: `ProjectCommandService` (the handler only dispatches and renders).
- **BIND** (create, bind existing, move, already bound): the channel checks, then for a new project the modules
  (`creation_modules`: the type pack's `start_modules` ahead of the chosen ones, a chosen module of the same name and
  kind never doubled; the one place, for the command and every proposal) and the files (`creation_files`: the type skeleton minus `rules.md`, module sections inserted before Handoff, module skeletons with
  placeholders filled, `state.md` checked against the composed template), each written with `write_background` and
  reused on a retry, then the record (the command's setting: `PROJECT_DEFAULT_EXECUTION`, OpenAI at PERFORMANCE with
  effort high, owner decision 2026-12-08, or the user's current main-agent setting where this deployment has no
  OpenAI; a proposal's setting is its own, and the specialist's token starts it from the same default); a move
  unbinds the old channel (`unbind_if`), then `bind_if_absent`, then `set_bound_channel`; then `ChannelSessionHandoff` hands the
  channel's ordinary session to the main consolidation in batch-sized chunks, each cut only after its hand-off; every
  other user's session `{user}:{channel}` in the channel is handed off the same way through their own user id
  (`list_users`; best effort, logged, never part of the owner's reply).
  Checks and order: `decisions/project_binding_safety.md`.
- **ADD**: compose and validate, write the module's skeleton files (a file already there from an earlier attach is
  adopted, never overwritten, when it is one of the module's registries and `check_registry` reads it; any other
  file there refuses the attach, `PROJECT_ADD_FILE_EXISTS`, and a registry that does not read refuses it with the
  first problem, `PROJECT_ADD_FILE_UNREADABLE`), `attach_module` (refused while a fold is pending
  or when another attach landed), then insert the module's sections into the live `state.md` (a failure is logged; the
  next fold re-creates missing sections).
- **OFF**: request the unbind fold, then `unbind_if`; never refused, no channel checks. When `unbind_if` loses (the
  binding changed meanwhile) and the record still names this channel, the record's channel is cleared.
- **Mode at creation.** A type with modes is never created without one (`mode_problem`, the one rule the command, the
  proposal and the set-mode change share; nothing is written before it passes). In the command the type word may be a
  mode value: `split_type_word` turns `$project garden-shed goal-shaping` into type `goal` and mode `goal-shaping`, so the
  parser is unchanged; a bare `goal` is answered with the list of its modes (`PROJECT_MODE_REQUIRED`). The first history
  entry is written with the record (generation 0).
- **MODE** (`$project mode <value>`, in the bound project's channel): the typed command is the owner's confirmation. The
  value must be a mode of the project's type (`PROJECT_MODE_REFUSED` names why), not the one in force
  (`PROJECT_MODE_UNCHANGED`); a closed project is refused. `append_mode(expected_current=...)` appends an entry with the
  record's current generation and no proposal; a change that landed meanwhile is refused. No generation starts. Then a
  `mode` draft event is queued (`mode_command_event`), a system turn that tells the model the new mode as the rest of the
  stretch's mode in force (`_mode_note`), because the cached project block still shows the mode of the generation's start.
  `mode` is reserved, so no project is named `mode`. **STATUS** shows the mode (`PROJECT_STATUS_MODE`, or
  `PROJECT_STATUS_NO_MODE` with the type's modes for an unmigrated record).
- **LIST**: only in the owner's primary chat (it names every project and its channel; the closed ones after the
  others, `PROJECT_LIST_ARCHIVED`, with the outcome and the day). **STATUS**: the bound project (with its spend line,
  § 11, and, when items wait in its inbox, `PROJECT_INBOX_WAITING`, § 12). BIND of a closed
  project is refused (`PROJECT_IS_ARCHIVED`): it is reopened only through the specialist's bind proposal (§ 9).
- **SAVE** (`$project save CODE`): the owner's save of a draft of the project's Brief or `rules.md`, from any chat
  (`ConversationHandler._project_save` over `ProjectDraftService.save`; the Save button's click ends in the same call
  through `ProjectDraftSaveChoice`). See § 7.
- **HELP** (`$project help`, words after it ignored): answered by `ConversationHandler._project_help`, never by the
  service, before the channel id and platform checks, so it works in any chat, Telegram included: `PROJECT_USAGE`, then
  `PROJECT_HELP_GUIDE` with the guide page's address plus `#projects` (`PROJECTS_SECTION_ID` of
  `src/domain/user_guide.py`; the page scrolls to the section with that id), or `PROJECT_HELP_GUIDE_FILE` (names
  `$guide`) when no page is wired. `help` is a reserved word, so no project can be named `help`.
- `model`, `brief`, `rules` are reserved words that answer "tell me in the project's channel what you want; I'll
  propose it" (`PROJECT_TALK_INSTEAD`): changes are proposed by the projects specialist (§ 8); `save` is reserved too.
- The BIND and create steps, ADD, OFF and the model switch are also public methods (`bind_refusal`, `create_here`,
  `create_unbound`, `bind_here`, `add_module_here`, `detach_here`, `switch_model`, `unbind_here`, each returning
  `ProjectApplied`) that the projects specialist's save calls, so a click writes through the same code as the command.
  Removing a module, switching the model and closing a project (`close_project`, § 9) have no command; nothing new is
  added to `$project`.

`$new` / `$reset` from the owner in the workroom enqueue the `new` fold instead of a topic marker. `$agent` refuses a
project channel; `$geo` refuses it like any bound channel.

### 6. Packages

`load_project_packages` (`src/adapters/filesystem_project_template_loader.py`) reads `src/skills/projects/types/*` and
`modules/*` once at startup into `ProjectPackages`; the packages never enter the skills catalog. Every type is
composed bare, with each module and with all modules: a package that does not compose fails startup. A project's
template is `ProjectPackages.compose` (the shared core, the type pack, the modules before Handoff,
`src/domain/project_composition.py::compose_template`); the fold's inputs and checks read the composed template.
Built: the Goal, Area and Learning types (§ 16), the Catalogue and Learning modules. The Goal skeleton's Brief is `Purpose`, `Done when`,
`Starting point`, `Resources`, `Out of scope`, `Constraints`; the Area's Standard is `Purpose`, `Standard to keep`, `Out
of scope`, `Constraints` (the specialist's catalogue reads these starting shapes from the skeletons). The Goal keeps
notes in `notes/` with a `Notes` hub (`N`, `subject · note`); the Area in `topics/` with `Topics`. Both start every new
project with a `materials` catalogue (`start_modules`: catalogue `kind=materials`, own fields `ref · use`, prefix `MA`);
the specialist's catalogue names it as already attached and does not suggest it. The Area no longer suggests `sources`:
it sits in `retired_catalogues`, which keeps its fixed prefix `SR` for the projects that have one. A project's modules
are stored on its record, so a project created before keeps exactly the modules it has.

The procedure is written in two layers. `src/skills/projects/common/SKILL.md` (`ProjectPackages.common_text`; the
loader reads it, an unknown file beside it fails startup) holds what is the same in every type: the gates code keeps,
the owner's word for decisions, drafting the owner-only section, the project's files, modules, looking things up and the
batching rail, other people, requests beside the project, runs without the owner and the owner's rules. Each type's
`SKILL.md` holds what differs by type: the room, what is said back for the fold, the ways of working, the first and
later sessions. It comes first because it opens the room; a passage that reads differently by type stays in the type
file. `FOLD.md` has no common layer: the two types' fold texts share sentences only inside paragraphs that name
type-specific sections. Smart runs a project turn on its own prompt profile, `smart_project` (Smart map § Flows, 6).

The type `SKILL.md` texts make the bot the project's lead (alek-ops design `project_lead_rails.md`): it holds the
agenda, brings what this kind of work needs, explains why, and proposes concretely; the owner corrects. The gates are
stated once as facts, since code keeps them: the Brief changes only on the owner's Save of a draft, the status only on
his word, `state.md` and `log.md` only by the fold (`workspace.is_fold_owned_path`), the setup only through the
projects specialist's button. A first-session section gives the ground to cover (Goal: result, Done when, dated
milestones, where things stand, method, obstacles, resources, first step and rhythm; Area: coverage, standard,
current state, signs of slipping, checks and cadence, first topics or spawned goals, first step) as territory, keyed on
the block's first-session line or a state with no plan yet; the Brief/Standard is drafted whole with
`propose_project_text`, open parts filled with proposals the reason names. The type `FOLD.md` texts match the fold
token: the fold never writes the owner-only section and proposes an `owner_drafts` entry when the owner's turns
settled a change no draft shown in the session carries.

The knowledge rails (design §6) in the same texts: a settlement is said back so the owner can answer yes, his yes to a
proposal is his decision and a proposal he did not answer stays one (the fold token's `whose_words` and `items`
explain the decision fields and their checked basis); every note point dated and marked by what it rests on, a
correction added beside what it corrects; Goal lessons at any fold that shows what changes how the work is done,
reviewed whole when the status becomes reached or dropped; the Brief's Starting point at the first session and later
measurements in progress log lines; a dictated text saved as a file in the project's folder and linked by the fold (a
materials record, else a log line: the token's `keep`); the owner's own commitment with a day in Waiting for with him as
who (the Goal Due view lists it from its chase day on, below); materials: texts under
`materials/`, binaries under `files/`, drive files and URLs by ref, a materials record added with the `catalogue` tool
when a material enters the work and looked up before asking again (catalogue `AGENT.md` / `FOLD.md`); "Looking things
up" reads the log first for
why and when, and ends with the batching rail: independent workspace operations go in one response, since every step
re-reads the whole project context; the code side is the handler's session lock (`workspace_tools.py`), which applies
one response's calls in emission order.

The ways of working (alek-ops design `project_ways_of_working.md`): each type `SKILL.md` names the terms a work lead
operates with, each with what it is for and where it lives (Goal: finish line, milestone with what counts as reached,
backward plan, pace and re-estimate, slip options, cycle and cycle goal, next step, Now list and work-in-progress
limit, Waiting for, parked, measurement, weekly review, retrospective, timebox, fresh start, the Agenda; Area: the
standard, cadence check, measurement and the same process terms without the milestone ones), tells the agent to name a
term and say what it is for at its first use, chooses the way of working at setup from the shape of the work (fixed
date, own date, a stream of tasks, a routine: the Area), and gives every later session its moves (opening, during,
closing, weekly review, at a milestone, by way of working). No external board is replicated: the project keeps
plan-level items; a connected board is read at reviews and never copied. What code adds for it:
- **Next step's line cap.** A regenerated section may carry `max_lines` (template key, only on a section the fold
  writes; `StateSection.max_lines`); the core's Next step has `NEXT_STEP_MAX_LINES` = 3 (one action, or a Now list of
  three). A fold text with more non-blank lines is refused (`REGENERATED_SECTION_TOO_LONG`); the fold's template block
  says "at most 3 lines". Old states are not checked (the section is rewritten at every fold).
- **Parked** (Goal only): itemised, `PK`, cap 3, free text; the Area's `Ideas` (`ID`, cap 3) is its parked list.
- **Agenda** (Goal and Area): itemised, `AG`, cap 5, `move! · trigger! · since:date!` — the agent's own moves to make
  later, written by the fold from what the agent said plainly; a retire without a reason is refused
  (`AGENDA_RETIRE_NO_REASON`, `project_fold.AGENDA_PREFIX`).
- **Due lists waits on their day** (Goal): `due_entries(..., waits=)` adds each Waiting for item whose `next_check` is
  today or past (no lead time; an item without a chase day never), as `WF<n> · <who>: <what> · <date> · <distance>`,
  sorted with the milestones; the Passport's due count includes them (`project_fold._DUE_WAITS`).
- **Whether a field may be empty is the template's word only** (`!` in the type's `template.yaml`, beside the FOLD.md
  that tells the model when to leave it empty): `project_template._check_type` checks that a type has the fields its
  code reads and of the right kind, and never makes one required. A Goal milestone the owner set no date for is
  `MS<n> · <milestone> · - · <status>`, as the Goal FOLD.md says, and the Due view simply does not list it; an Area check
  without a cadence is likewise never due.
- A state written before `Parked` and `Agenda` existed gains the empty sections in template order at its next fold
  (the merge re-creates a missing template section); no migration. Focus carries the cycle goal and its end date, and
  a milestone's text says what counts as reached: fold texts only, no new field.
- **A catalogue prefix colliding with `AG` or `PK`** (a catalogue kind whose derived prefix is `AG`, e.g. one starting
  with "ag", attached without an explicit prefix) is refused at composition like any prefix collision.

### 7. Project drafts and the owner's texts (Brief, `rules.md`)

`decisions/project_owner_texts_by_draft.md`. **One path for every change the bot proposes and the owner saves**
(`src/domain/project_draft.py`): one store (`ProjectDraftRepository`, `{prefix}project_drafts`, id `{user_id}:{code}`,
7-day `expires_at`, TTL registry; a draft is a `ProjectDraft` with a `kind` and the kind's `payload`; codes are drawn by
the port's `store_draft`), one delivery (`PROJECT_DRAFT_DELIVERY`, `post_project_draft_to`: the kind's literal notice,
then the command, with the Save button on Slack; shared by the chat turn's `DeliveryItem` and the fold's post; the notice's file upload is retried twice on a transient failure — `ChannelFileUploadTransient`, which the Slack adapter raises for a 5xx, timeout or lost connection — after 1 s and 3 s, and when it still fails the same text goes inline, literally, split in order by the channel, one WARNING logged, then the command as usual), one
command (`$project save CODE`) and one button binding (`project_draft_save`, `ProjectDraftSaveChoice`; its id carries the asking owner's platform id, `<owner>:<slug>`, and another clicker is ignored silently, a bare-slug binding posted earlier falling back to the project check), both ending in
`ProjectDraftService.save`, which reads the draft under the owner's id and dispatches it to the applier of its kind
(`build_project_drafts` wires the map; a kind with no applier is refused as unavailable). Kinds built: `brief` and
`rules`, both drafted and applied by `ProjectTextService`; `create`, `bind`, `attach`, `detach`, `model`, `unbind` and
`archive` (the close, § 9), proposed and applied by `ProjectManagementService` (§ 8); a later kind adds an enum member, a payload and an applier.
A kind may offer a second button (`SAVE_OPTIONS`: only `model`, option `fresh`): its option id is `{code}.{option}`
(`option_id`, `split_option`), and `ProjectDraftService.save` refuses an option the kind does not take as not found.

**The owner texts.** Drafted by Smart (`propose_project_text`, declared on every run with a project and a project text
service, so the tool list is one per generation, and refused with a `Tool error:` on a run the owner is not in; the
handler binds the owner and the turn's project) or by the fold
(`owner_drafts`, `FoldOutput.owner_drafts`, parsed by `parse_owner_drafts`). `ProjectTextService.draft` checks
(`proposal_problem`, the template, `check_state` on the replaced document for a Brief, sameness, security as UNTRUSTED)
and stores the draft (payload: the text, its base, the section heading). The notice files the exact text.
`ProjectTextService.apply` (the project and its channel, the security check again, then):
rules through `WorkspaceService.replace_owner_file` under the generation the draft was based on; the Brief through
`replace_background` of `state.md` with only that section replaced (`replace_section_body`, one retry on a generation
conflict). Either save is `SAVED` and leaves the running session's prompt as it is (§ 3): the turn after the save
quotes the saved text (below), the fold's cut builds the next snapshot from the live `state.md`, and the next block
reads the live `rules.md`.

**The turn after a save** (`src/domain/project_draft_event.py`). Once the applier wrote, or refused for good,
`ProjectDraftService.save` hands the result to `ProjectDraftEventSender`, which queues one `project_draft_event` worker
task (`ProjectDraftEventTask`; answers, key and mark: `docs/07_deployment/SCHEDULERS.md`). The task starts one
background Smart run through `notify` in the place the proposal was made (`ProjectDraftEvent.place()`: after a create
or a bind there, the new workroom; an owner text, which has no place, in the project's workroom), so Smart answers the
owner's press once and takes the step agreed before it, without waiting for his next message. Owner decisions: every
kind but `unbind` and `archive`; no turn for a save with an option (a switch that starts fresh: its session is folded
and the switch lands at the cut); a refusal only when it removes the button and its receipt is not the whole answer (`TOLD_REFUSALS`: no project, rejected; a stale refusal gets no turn, because its receipt already says what to do and the turn's model cannot know a newer save is landing at the same moment); `$project save CODE`
the same as the button. The run's user part is the frame `draft_event_frame` (`[System: project <slug> — the
owner pressed Save on proposal <code> (<kind>): <done|refused>]`), stored as sent as a background turn in a workroom and
as a pair elsewhere (the consolidator discards that pair: `CONSOLIDATION_POLICIES` `Domain_Scope.project_setup_event`);
the fold reads the frame as the owner's yes to exactly that proposal (`OUTPUT_FORMAT_PROJECT_FOLD` `whose_words`). A
done `rules` or `brief` save carries its text (`ProjectDraftEvent.saved_text`, `heading`), and the frame goes on after
the press line, inside its brackets, with why the text is quoted (the project block keeps the text the session began
with until the next fold) and which text is in force (this one), then the saved text in a `'''` value, escaped as the
block escapes the project's own text (`project_prompt.own_text`). A done `attach` or `detach` whose module name enters or
leaves the project goes the same way (`module_procedure`, the sender holding the loaded packages; `module`,
`module_text`): the frame quotes the module's agent text, on an attach as part of the procedure in force for the rest
of the session, on a detach as the part of `project_skill` no longer followed. A module the owner attaches with
`$project add` (no draft; the command and its reply never enter the conversation) gets the same turn: the command
service, given the same sender (`events`), queues `command_event` once the attach is done, under a fresh code, in the
channel the command ran in; the frame names the command instead of a press (`[System: project <slug> — the owner ran
the command `$project add <module>`: done]`, `ProjectDraftEvent.command`), the header says the command and its reply
never reach the conversation, and both tokens read that frame too (the consolidator discards it, the fold records the
command as the owner's decision). There is no command that removes a module. Being the turn's own words, stored as
sent, the frame is re-sent by every later request of the generation: the model reads the text at once without the
prefix changing; the consolidation rule names the continuation as part of the same discarded event. What
the model reads besides is a `TurnEvent` (`src/domain/turn_event.py`): the keyed header of
`project_draft_event_texts.render_event_header`, then the change lines and the owner's reply in English outside the key,
appended by `SmartResponseAgent._with_turn_event` to the request only, never stored. The owner has already read code's
receipt of the save or the command (or its refusal) by the time the run answers, so the header makes the answer a
follow-up to it: it opens with a short marker in the conversation's language (the equivalent of "Update:"), does not
repeat the receipt, and says what the change or the refusal means for the project's work; a refused save's header
claims no approval. The run is not interactive, so no
proposal tool is offered in it (the event approves nothing new); it has the write tools of a reminder run. A done model
switch posts no line (`decisions/chat_carries_conversation_only.md`). Cost: one Smart turn per such press, at the project's tier (the first read on a switched model moves from the
owner's next message to this turn).

### 8. The projects specialist (`manage_project`)

The owner describes the work in words; the specialist proposes the whole setup and the owner confirms with one click.
`ProjectsAgent` (`internal=True`, lazy, `NO_RETRY_POLICY`) is offered by Smart under its own gate (`_offer_projects`):
the owner's interactive Slack turn, no call chain, and a place from `ProjectManagementService.place`: his project's
channel (`PROJECT`), an unbound channel that passes every BIND check (`UNBOUND`, `bind_refusal` is None), or his
primary chat (`PRIMARY`). The agent repeats the gate and reads the place itself before any model call. For the inbox
(§ 12 item 7) both gates also admit, decided first, the owner's request on a call (`VOICE`) and a run `notify` started
(`BACKGROUND`), and the owner's primary chat on any platform.

- **The prompt** (profile `projects`: `COGNITIVE_PROCESS_PROJECTS`, `LANG_MIRROR`, `OUTPUT_FORMAT_PROJECTS`; blueprint
  `projects_agent_v1` renders `policies`) carries the owner's response language: `LANG_MIRROR` is overridable, so his
  language setting's `LANG_FIXED_*` replaces it. The Brief, the reasons and the note are written in that language
  whatever language Smart relayed his words in; the Brief text is saved exactly as written, so which fields are
  proposals goes into the note, and each field keeps its name and order on its own line, several items listed one per
  line. The prefix before the cache boundary holds no per-call part, so `projects` is cacheable and multi-turn in
  `PromptCacheStrategy`.

- **What the model reads** (after `PROMPT_CACHE_BOUNDARY`): the place with its open proposal, if any
  (`open_proposal`, `render_open_proposal`: the place's current proposal, so a correction is built on it), the catalogue (`render_catalogue`: built types and
  modules only, purpose from `SKILL.md`/`AGENT.md`, parameters from `module.yaml`; Work and Case are named as not built),
  and the cost table (`build_cost_table`: Smart's providers × ECO..ULTRA from `ProviderCatalogue`, output price from
  `billing.output_price`, a class by fixed thresholds ≤3 / ≤12 / ≤30 / above, USD per million output tokens, and the
  ratio to the owner's main Smart setting; an unpriced model is "unknown", never free; a tier below the provider's
  project tier floor, `ProviderCatalogue.project_tier_floors`, is not listed and `execution_problem` refuses it:
  OpenAI below PERFORMANCE, its Luna model, owner decision 2026-12-08). A project run resolves with `project=True`
  (Smart's project override and rotation, the fold, the keep-alive), which lifts a stored setting below the floor
  to it (`AgentContextBuilder._build`).
- **Tools** (`project_management_tools.declarations`): `get_project` and `list_projects` everywhere (`list_projects`
  answers only in the primary chat; in a project channel `get_project` reads only that project, with its session's
  turn count; in an unbound channel, which other people may read, it says only whether the project exists and its
  type; elsewhere its view shows the Passport, the Brief and the next step of the live `state.md` (a tool result, not
  the cached prompt, so a Brief saved mid-session shows at once), names the project's folder, each registry file by its path, as
  `ProjectPackages.registry_paths` resolves it from the composed template, and the notes folder, so Smart reads an
  exact count or list from the live file; the `manage_project` description says so), `propose_new_project` in `UNBOUND` and `PRIMARY`, `propose_bind` in `UNBOUND`, and in `PROJECT` the changes of
  that project: `propose_module_attach`, `propose_module_detach`, `propose_model`, `propose_unbind`; `propose_close` in
  `PROJECT` and, naming the project, in `PRIMARY` (§ 9).
- **Modes in proposals.** `propose_new_project` requires `mode` (an enum of the built types' modes) and `mode_reason`; the
  catalogue gives the tests that choose one (`_MODE_TESTS`: a goal whose result cannot yet be stated as something to
  check starts in `goal-shaping`, or `goal-mapping` when the way is unknown too; an area is `area-standard` when a
  standard is kept, else `area-topic`). `propose_mode` (`PROJECT` place only; owner's turn only: the tool is declared
  everywhere and refused at execution like the other owner-only tools) stores a `mode` draft (`ModePayload`: the mode,
  `previous` as read, the channel) after `mode_problem` and a check that the mode differs; the press appends the entry
  (`proposal` = the draft's code), changes no file and starts no generation. "Never a dispatcher or engineer before the
  result can be checked" is text (catalogue, tool descriptions, skill, moments), not a code guard
  (`decisions/project_mode_history.md`).
- **A proposal is a draft** of kind `create` (`NewProjectPayload`: type, modules, Brief, execution, the place's channel
  or none, the reasons, the cost class and ratio) or `bind` (`BindPayload`), stored through the one draft store and
  delivered as `PROJECT_DRAFT_DELIVERY` with a button labelled by kind ("Create project here", "Create without a
  channel", "Bind here"). Code checks at proposal: slug rules, the name free (else "propose_bind binds it" in a channel),
  `packages.compose`, Brief caps and no `## ` line, a Smart provider/tier/effort that exists, every BIND check, the
  security check (UNTRUSTED) of every model-written text. A repeat guard (`claim_proposal`, a 7-day record keyed by
  kind + place + essentials) refuses the identical proposal twice in one place; `set_current_proposal` makes the newest
  proposal of a place the only one that can be saved.
- **A change of a project** is a draft proposed in its own channel (`_here`: the place is that project's channel, the
  project is read, and a pending fold refuses an attach and a detach). `attach` and `detach` carry the module and
  the modules as read (`ModulePayload.expected`); a removal also carries what the owner is shown: the module's files,
  which stay as plain files, and the `state.md` sections that leave at the next fold (the template's headings with the
  module minus those without it). `model` carries the new and the current execution (`ModelPayload.previous`), the
  cost class and ratio from the cost table, the trade-off, and whether a second button, "Switch and start fresh", is
  offered; the notice states that the first message on the new model reads the history without the cache. `unbind`
  carries the channel. The repeat key of a change includes the session's generation. Buttons: "Add module", "Remove
  module", "Switch" (and "Switch and start fresh"), "Unbind".
- **The click** (`ProjectDraftService.save` → `ProjectManagementService.apply`): the draft must still be the place's
  current proposal (else `STALE`), every check runs again (a changed answer is `PROJECT_PROPOSAL_CHANGED`, a project made
  meanwhile `PROJECT_PROPOSAL_EXISTS`, a bind's project gone `PROJECT_PROPOSAL_NO_PROJECT`, a failed read `UNAVAILABLE`
  and the draft is kept), then `create_here` / `create_unbound` / `bind_here` write through the `$project` code with the
  Brief inserted into the skeleton's Brief section (`with_brief`) and the chosen execution, not a copy of the main
  setting. Only the draft's owner can save it. A change is refused when its project left the channel
  (`PROJECT_PROPOSAL_NOT_HERE`), when the modules or the model changed since the proposal
  (`PROJECT_PROPOSAL_MODULES_CHANGED`, `PROJECT_PROPOSAL_MODEL_CHANGED`), and, keeping the button, an attach or
  a detach while a fold is pending (`PROJECT_CHANGE_FOLD_PENDING`) or a check fails on a read. Then:
  `add_module_here` (ADD, § 5); `detach_here` (`detach_module`, a transaction that removes the module from the record only: its files stay, its sections leave at
  the next fold, § 4); `switch_model` (`set_execution(announce=True)` at once, from the next message, which posts
  the notice of Flow 1; "start fresh" instead records the setting as `pending_execution` and requests the `new`
  fold, as `$new`: the fold runs on the current setting, whose model its stored request frame names, and its cut
  applies the pending setting with the notice flag; a `new` fold with nothing to fold applies it at once; one that
  ends `failed` or `stale_frame` drops it and posts `PROJECT_MODEL_NOT_SWITCHED` in the channel; a fold that cannot be
  queued switches at once and says the fresh start did not happen (`PROJECT_MODEL_SWITCHED_NOT_FRESH`); a plain
  switch meanwhile replaces it); `unbind_here` (OFF: the session is
  folded, then the channel unbound; the project and its files stay, nothing is deleted).
- **Names** (`domain/project_names.py`). The slug is the project's id: its record, its folder, its session id and every
  link; it never changes. Beside it the record holds a `title` (what the owner calls it, shown first) and `aliases`
  (short names), both optional, so a record made before them reads `None` / `[]` and is shown and found by its slug,
  byte for byte as before. `propose_new_project` takes `title` (required: its tool handler refuses a call without
  one; the service accepts none, since `$project` creates untitled projects) and `aliases`; `NewProject` carries them into `ProjectSessionService.create_project`. The names of
  all of an owner's projects, closed ones included, are one namespace compared after `normalize` (NFKC, case-folded,
  `-`/`_` as spaces): `name_clash` refuses a new id, title or alias that is another project's name, at the proposal and
  again at the save. A title is one line of at most 80 characters, an alias at most 40, at most 5 aliases, none with a
  backtick, `<` or `>` (a Slack ping or link where the name is shown); both pass the security check as UNTRUSTED.
  **Lookup:** `get_project`, `propose_bind` and `propose_close`/`propose_rename` in `PRIMARY` take the field `project`:
  any name as the owner said it, never an id derived from it (`match_projects`): an exact normalized name is the project; anything else is
  never resolved: in `PRIMARY` the near projects (containment or a word subset) are listed for Smart to ask which, in
  `UNBOUND`, which others may read, the result only says to ask for the exact name. In `PROJECT` a given name must be
  one of that project's. **Rename** is a draft kind (`rename`, `RenamePayload`: the new title and aliases, the ones
  read at the proposal, the channel or none), proposed in the project's channel or, naming it, in the main chat; never
  for a closed project; not blocked by a pending fold. The save re-checks shape and clashes and writes through
  `ProjectStorePort.set_names` (one transaction: refused when the project is closed or its names are not the ones the
  proposal read, `PROJECT_PROPOSAL_CHANGED`); it answers `PROJECT_RENAMED`; button "Rename". The project block
  (`render_project_block`) renders `title:` and `also_called:` after `name:` when there is a title, and the names are
  part of the block's key in `ProjectPromptService`, so a rename rebuilds it once. **Display:** the model reads
  `model_name` ("Title (slug); also called …"); the owner reads `display_name` ("Title (`slug`)", or "`slug`") through
  the field `{project}` of `PROJECT_LIST_ITEM`, `PROJECT_LIST_ARCHIVED_ITEM`, `PROJECT_STATUS`, `PROJECT_CREATED`,
  `PROJECT_CREATED_NO_CHANNEL`, `PROJECT_BOUND`, `PROJECT_MOVED`, `PROJECT_REOPENED`, `PROJECT_CLOSED`,
  `PROJECT_CLOSED_FOLD_NOT_QUEUED` and the create, bind, reopen and close notices; every other string keeps `{slug}` (paths, commands, refusals). A draft carries the project's `title`
  for its notice. `$project <slug> <type>` stays slug-only and creates no title. The Passport's `name:` stays the slug.
  **Description:** `Project.description`, one sentence of at most 160 characters, one line, no backtick/`<`/`>`
  (`description_problem`, stored stripped; None before it): required by the `propose_new_project` tool (not the
  service), changed by `propose_rename`'s optional `description` (left out: kept) and written only by the owner's save
  (`NewProject` → `create_project`; `set_names` compares and writes it beside the names); never by the fold.
  `list_projects` shows it on each line (`- names: description; type …`, "no description yet" without one) and
  `get_project` on its second line; the cards show `PROJECT_DESCRIPTION_LINE`; it is not in the project block.

### 9. Closing a project, and reopening it

The owner's close moves a project to the archive: it stays readable and listed apart, its files stay, its name stays
taken, and nothing of it changes until it is reopened. Archive cleanup (deleting a closed project's data) is not built.
- **The outcome** is one of the type's `close_statuses` (`template.yaml`, parsed by `parse_type_pack`; each must be a
  non-first `status_values` entry): a Goal closes as `reached` or `dropped`, an Area as `closed` (its final status,
  never `dormant`). The specialist proposes it from the owner's words and asks when they name none.
- **The proposal** (`propose_close`, kind `archive`, `ArchivePayload`: the outcome and the project's channel, or none
  when proposed by name in the primary chat): refused in an unbound channel, for another project than the channel's, for
  a project closed already, for an outcome the type does not close with, and for a reason the security check flags. Not
  refused while a fold is pending: the click is (below). Button "Close project".
- **The click** (`ProjectCommandService.close_project`): the channel the close was proposed in must still hold the
  project; `archive_project` records the close in a transaction (refused while a fold's output is stored:
  `PROJECT_CHANGE_FOLD_PENDING`, the button is kept; a project closed already is `ALREADY_ARCHIVED` and the steps after
  it run again, so a repeated press finishes what a crash left); the Passport's `status:` line in the live `state.md`
  and in the snapshot is set to the outcome (`with_passport_status`; a project never folded has no status line yet and
  is left alone); the `close` fold is requested; the project's channels are released as OFF does (`unbind_if`, then
  `set_bound_channel(None)`); every item still waiting in its inbox is dropped (`project_closed`, § 12). Reply `PROJECT_CLOSED`, or `PROJECT_CLOSED_FOLD_NOT_QUEUED`.
- **The last fold** (`close` trigger, the only one a closed project folds on): its `session` block carries a
  `closing: <outcome>` line; code sets the fold's status to the outcome whatever the model proposed and drops its
  `owner_drafts` (`project_fold.as_closing`), and the stored output is marked `PendingFold.closing`. The type's fold
  rules for that status apply (a Goal's Lessons on reached or dropped; an Area's Next step names what is left to tidy
  up).
- **Frozen while closed:** every change proposal (`_here`) and its click (`_project_here`: `PROJECT_PROPOSAL_ARCHIVED`),
  a Brief or rules save (`ProjectTextService.apply`: `NO_PROJECT`), BIND by command, and every fold but the close.
  `propose_new_project` refuses the name (in a channel: "propose_bind reopens it").
- **Reopen** is a bind proposal of the closed project (`BindPayload.reopens`, notice `PROJECT_REOPEN_DRAFT`, button
  "Reopen here"): `bind_here(reopen=True)` clears the close (`reopen_project`), sets the Passport's status back to the
  type's first status, binds as BIND does and adds `PROJECT_REOPENED` to the reply.
- **Reminders** tied to the project (`AgentNote.project_slug`) are not touched by the close: they keep firing, into the
  primary chat once the channel is released (Flow 1, step 7). After a done close click, `ProjectCloseReminders.tell`
  lists the open ones (`list_active_notes`, the project's own, the soonest first) and
  `UserNotificationService.post_closed_project_reminders` posts them to the primary chat literally (`PROJECT_CLOSED_REMINDERS`:
  each one's label, next firing in the owner's zone and repetition, then the question what to keep, move or cancel)
  and appends the pair `[System: project <slug> closed — Alek listed its open reminders]` (user, bare, the memory-review
  shape: `domain/project_close_reminders.py`) + the message (model) to the primary session, which Smart reads on the
  owner's next turn there and works with its reminder tools. No open reminder: no message. The consolidator discards
  the pair (`CONSOLIDATION_POLICIES`, `Domain_Scope.closed_project_reminders`). A failure is logged and never changes
  the click's answer; a post that failed stores no pair. The repetition phrase is the recurrence port's, in English.

### 10. The cache keep-alive

`decisions/project_cache_keepalive.md`; RFC §5.4, delta 2026-12-03. A project turn reads its history from the provider's
prompt cache; after a pause longer than the cache's lifetime the next turn writes the whole prefix again. A request
that reads the prefix refreshes its lifetime, so after an owner turn the keep-alive pings it while the owner may still
come back.

1. The interval is the adapter's (`LLMPort.cache_keepalive_s(model, lifetime)`): Claude 3300 s for the `long`
   lifetime (one-hour entries), OpenAI 1500 s on the models with the 30-minute retention (`_deprecates_retention`),
   None elsewhere; each is the cache's lifetime less `PING_LEAD_S` (5 min), so the lifetime is read back from the
   interval (`cache_ttl_s`). Smart puts it on the request frame (`RequestFrame.keepalive_s`); a frame without one
   schedules no ping.
2. **One rule times the pings and the idle fold** (`src/domain/project_cache_schedule.py::project_cache_schedule`,
   from the owner turn, window W 2 h, margin M 10 min): the turn's read leaves the cache warm to its lifetime; while
   that falls before W − M (1 h 50), one more ping goes an interval after the last read and moves it to the ping's
   time plus the lifetime; the idle fold runs M before the last warm moment. Claude: one ping at 0:55, warm to 1:55,
   fold at 1:45. OpenAI: pings at 0:25, 0:50, 1:15, 1:40, warm to 2:10, fold at 2:00. Keep-alive off: no ping, the
   fold at 0:50 (Claude) or 0:20 (OpenAI). A turn without a stored frame or a provider without an interval: the fold
   at `DEFAULT_IDLE_S` (7500 s).
3. `ProjectKeepaliveScheduler` (the one enqueue site of `project_keepalive`) enqueues the first ping after the owner
   turn and its frame are stored, and the next one after each ping that read the cache, at the same interval while the
   schedule holds one more (`KeepalivePing.has_next`) and it falls before the chain's deadline, the owner turn's time
   plus `CHAIN_SPAN` (2 h, a backstop). Task names: `KeepalivePing.dedup_key`.
4. `ProjectKeepaliveTask` checks the switch, the deadline, the user (fresh), the project (gone, closed, unbound), the
   generation, the owner turn (a later one stored or under way), a running long turn, then calls
   `ProjectKeepaliveAgent` once. Statuses and the log line: `docs/07_deployment/SCHEDULERS.md`.
5. `ProjectKeepaliveAgent` builds no prompt: it re-sends the stored frame (system, tools, schema, model, thinking
   effort, key) and the session's turns up to and including the frame's owner turn, rendered as Smart renders the
   history (`turns_to_history`, `_inject_timestamps`, `neutralize_history`, `sanitize_tool_history`), the answer of
   that turn left out and the turn anchor appended as a turn-local part when that turn sent one. Smart records that on
   the frame it stores for the owner turn (`RequestFrame.turn_anchor`, per turn and outside the prefix key; a frame
   stored before the field reads as sent): a turn the playbook pilot runs sends no anchor, and OpenAI and Grok lift the
   anchor into the request's leading developer item, so a ping or a fold that added one would differ from the first
   input item on. The fold follows the same flag for the anchor it puts in its final message. That is the next turn's
   request up to the previous owner message's own words, where the next turn's previous-user breakpoint reads (tested
   byte for byte, on
   both wires). The provider is resolved as Smart's project turn resolves it; a frame that resolution would not produce
   is refused with no call. `LLMRequest.prefill_only`: Claude sends `max_tokens` 1 on its ordinary streamed path (0 is
   refused with `stream`; 1 with adaptive thinking was probed live and read the prefix whole) and skips its
   same-provider model fallback; OpenAI sends its smallest `max_output_tokens` (16) with the frame's reasoning effort. No cross-provider failover. The answer is discarded; billing and the `prompt_content`
   row carry agent type `project_keepalive`.
6. A ping that read no more than it wrote or sent uncached (`is_cache_miss`) ends the chain: the prefix was gone or no
   longer matches, and a chain of misses would write the whole prefix at every ping.
7. **The idle fold comes at the chain's end.** `ProjectFoldScheduler.after_owner_turn` takes the frame the handler
   just stored for the turn (the one the keep-alive starts from) and sets the idle fold's delay by the schedule of
   point 2 (`idle_delay_s`; the kill switch read at that turn, a frame without a generation counts as no ping). The
   fold resends that frame, so it reads the prefix the last ping kept warm; its cut starts a new generation, and a
   ping after it answers `stale_generation`. `PROJECT_FOLD_IDLE_S`, when set, overrides the delay for every provider
   (a manual lever; a value below the schedule's cuts the chain at the fold, one above it reads a cold cache).

### 11. What a project costs (S6)

RFC "Delta as built (2026-12-03, per-project spend, S6)". Display only: no cap, no budget, nothing gated.

1. **The tag.** `domain/project_spend.py`: `ProjectBillingTag(user_id, slug, kind)`, kind `turn`, `fold` or
   `keepalive`, held in a ContextVar beside the TokenLedger's. `BaseAgent.process` opens `project_billing_scope` outside
   the ledger scope, with the tag `_project_billing_tag(message)` resolves: by default `turn` when the context's
   `history_session_id` parses as a project session id (`parse_project_session_id`), else `turn` of the project the
   context's `project_run_slug` names (set by `notify` whenever it runs a project's own work, § 12), else None.
   `ProjectFoldAgent` and
   `ProjectKeepaliveAgent` override it (the payload's slug, the context's user; `fold`, `keepalive`).
2. **Inheritance.** A tag already current is kept: a specialist delegated from a project turn (awaited inline, or
   gathered: a Task copies the context) records under the turn's tag whatever its own context says, and the scope's
   `reset` keeps an inline execution's tag from leaking to its caller. Every turn in the project's history carries the
   project id: the owner's and members' turns (the chat handler, § 1) and every background run delivered into the
   workroom (`UserNotificationService.notify` sets `history_session_id` for a project's own reminder and for any run
   whose channel is a workroom, the draft event's included). A project reminder whose project has no channel fires in
   the main chat and is still that project's `turn` spend (`project_run_slug`); any other background run delivered
   elsewhere (a draft event answered in the main chat) is main-chat work and has no tag.
3. **Recording.** `BaseAgent._flush_billing` records the execution's cost to the account (`QuotaService`, unchanged)
   and, under a tag, through `ProjectSpendRecorder.record(tag, cost, day)` (`ports/project_spend_recorder.py`; the day
   is today in UTC), whenever tokens accrued. Each execution flushes its own ledger, so nested executions never count
   twice. A recorder error is logged at ERROR and dropped. The recorder is bound like the quota service:
   `AgentRuntime.project_spend`, from `AgentServices.project_spend` (the project store, passed by
   `build_application_graph` to `build_agents`); agents bound outside `UserAgentFactory` (the drive model runners,
   the email classifier, the fact profiler, the companion extractors) get none, so their share of a project turn is
   counted for the account only.
4. **The document.** `FirestoreProjectStore` implements the recorder: `{prefix}projects/{user_id}:{slug}/usage/summary`,
   one `set(merge=True)` of server-side `Increment`s with no read (lock-free, as the account counters): `total_usd`,
   `by_kind.<kind>`, `by_day.<YYYY-MM-DD>.total` and `by_day.<YYYY-MM-DD>.<kind>`. `by_day` is never trimmed: its
   first key is when counting began (the S6 deploy; no backfill). `ProjectStorePort.get_spend` reads the days back.
5. **Display.** `summarize_project_spend(days, today)` gives the total, the rolling week (today and the 6 days before,
   UTC) and both by kind. `$project` status adds one line, `PROJECT_SPEND` (or `PROJECT_SPEND_NONE`), with amounts from
   `format_usd` (2 decimals, `<$0.01` under a cent) and the first day as ISO; a failed read leaves the line out.
   `get_project` (`ProjectManagementService.project_view`) adds `render_project_spend`, in every place except a channel
   bound to nothing.

### 12. The inbox (PROJECT_INBOX_RFC, slices S1 to S5)

`docs/10_rfcs/PROJECT_INBOX_RFC.md` is the design. Only a project's own channel writes its files, so what another
place hands to a project waits in its inbox until the owner's next message there; nothing runs when it arrives. Built:
the store, the delivery, the sending (item 7), the board in the main chat (item 8) and the write gate with its read
twin (item 9).

1. **The store.** `InboxItem` (`src/domain/project_inbox.py`: provenance set by code, state `new` → `taken` /
   `dropped`, `purge_after` = then + 30 days once it leaves `new`; the pure transitions `held`, `released`, `taken`,
   `dropped`) behind `ProjectInboxPort` (`src/ports/project_inbox_port.py`), implemented by `FirestoreProjectInbox`
   (`src/adapters/firestore_project_inbox.py`) — its own class beside `FirestoreProjectStore`, sharing the record id:
   `{prefix}projects/{user_id}:{slug}/project_inbox/{item_id}`. The id is a hash of the sending turn, the slug and the
   checked quote (or the normalised text, `project_fold.plain_quote`), so a retried send is one item (`put` is
   create-only and returns the stored item). Every state change is a transaction over a single-field equality on
   `state`. Built by `build_projects`; the handler and `$project` reach it through `ProjectSessionService.inbox`
   (both constructors sit at the arity cap), the data export through its own argument (`projects/inbox.jsonl`, the
   open items only). TTL policy on the `project_inbox` collection group's `purge_after` (`config/ttl_registry.json`;
   named apart from `inbox`, since a collection-group policy covers every collection of that name).
2. **Hold at read.** On an owner turn in a workroom whose record was read, `ConversationHandler._hold_inbox` calls
   `hold_open` with the turn id: every `new` item not held by another live turn becomes held by this one and rides the
   turn's context under `PROJECT_INBOX_KEY` (plain JSON). A hold is live for `HOLD_LIVE_FOR` (30 min), so a turn that
   died frees its items. A member turn, a background run and a turn whose record was unreadable read nothing; a read
   error is logged at ERROR and the turn answers without the items. `_specialist_context` drops the key, so no
   specialist and no Cloud Task body gets the items.
3. **Shown as a turn-local part.** Smart (project turns only) takes the held items oldest first, at most `SHOW_MAX`
   (8), and ends the last user message with one more `turn_local` part after the turn note: `INBOX_HEADER`
   (`src/domain/project_inbox_texts.py`, keyed with the turn's key; it says only the quoted owner words on the item's
   own line count as his request, and ends with `EXTERNAL_REMINDER`) and the lines outside the key — the item's label
   (its id's first 8 characters), source, day (UTC), `owner's words: "…"` or `sender's judgement`, the sender's text in
   the untrusted wrapper (store `chat`, a nonce per wrapper), the file ref; past the cap one line saying how many more
   wait. Never stored: the project block, the frame and the stored history are untouched, and a turn with no items
   carries nothing.
4. **Recorded in the model message.** Smart puts `inbox_note` (`Inbox note:` lines, the sender's text still wrapped) at
   the head of the turn's `tool_activity`, so it heads the stored model message, which the next turn writes to the
   cache anyway and the keep-alive leaves out.
   It returns `InboxShown` (the shown ids, the generation, the note) under `INBOX_SHOWN_METADATA_KEY`. The owner turn's
   `text` stays his own words, so the fold's quote check (owner turns' `text` only) refuses a decision quoting an item;
   `OUTPUT_FORMAT_PROJECT_FOLD` says what an inbox note is (`whose_words`; token upload).
5. **Taken.** After `_save_project_owner_turn` stores the turn, `_take_inbox` calls `take` with the turn id, the shown
   ids and the stored seq: the shown items become `taken` (`taken_seq`, `taken_generation`), every other item this turn
   held is released at once, so "K more wait" come with the next message. A project long turn's answer is the owner
   turn (§ 1, point 5), so the note heads its tool activity and the take uses its seq, as above. A `late:` pair (a
   failed, cancelled or lost long turn) takes nothing. A fallback answer, an unanswered or failed turn, or a failed save takes nothing: the hold lapses
   and the items show again. A failed take is logged; the items show once more.
6. **Waiting and closing.** `$project` status adds `PROJECT_INBOX_WAITING` (the count) only when items wait; a failed
   count leaves the line out. `close_project` calls `drop_all(project_closed)` after the close; a repeated close drops
   nothing more.
7. **Sending (S3).** Through the projects specialist, never a Smart tool: Smart delegates `manage_project` with the
   target and the item in `query` and the owner's words in the `context_schemas` field `quoted_owner_words`, which the
   agent reads from the payload in code. Places (§ 8): `PRIMARY` (on any platform; off Slack with the reads and the
   inbox only, `declarations(proposals=False)`) and `PROJECT` add `send_to_project_inbox` and `withdraw_inbox_item`;
   two new `ProjectPlaceKind`s are decided before the platform and the place: `VOICE` (`task_entry` VOICE, chain exactly
   `[*VOICE_CALL_CHAIN, projects_agent]`: `list_projects`, send, withdraw) and `BACKGROUND` (a run `notify` started,
   `run_origin` `background:…`, chain exactly `[projects_agent]`: `list_projects` with the open projects' names only,
   send). `UNBOUND` gets no sending. A run that cannot propose reads only where it is (no catalogue, no cost table).
   The provenance is `domain/project_inbox_sending.py`, from the run's context alone (the tools have no source or
   whose field): the source is `main_chat`, `project` (the sending project's slug: another project's channel, a
   background run in a workroom, or a project's own reminder), `voice` or `background` (its `run_origin`); `owner_words`
   only when the quote, normalised as a decision quote, has at least `QUOTE_MIN_WORDS` (3) words and is found, on word boundaries, in `OWNER_TEXT_KEY` (`MessageContext.text`, set by the
   chat handler; never `current_message_parts`, whose labels would pass), on a call always, with only his own lines as
   the quote (`CALL_OWNER_WORDS_KEY`: the Alek gateway joins his last two runs of `user`-role exchanges of the
   structured call context, so a request followed by Lelik's offer and his "yes" keeps the request, or the one run when
   there is one, or with none passes Lelik's request alone, capped at
   `CALL_OWNER_WORDS_MAX_CHARS` with only the end kept; never the commission's header, caveat, Lelik's lines or note, nor
   a model's quote), and never for a background run. `OWNER_TEXT_KEY` is taken before the handler writes a file prompt
   or a transcription alert in the owner's place (a transcript stays his). The sending turn is `turn_id`, else
   `run_fire_key`, else `<run_origin>:<task id>`. `ProjectManagementService.send_to_inbox` finds the target by an exact
   name (near names listed in `PRIMARY` and `VOICE` only) and refuses a closed project, the room's own project (the
   slug of `history_session_id`, else `project_run_slug`), an empty or over-long text, a file ref that is not a
   workspace, drive or chat-file ref, and a project with `MAX_OPEN_ITEMS` waiting (`InboxSendRefused`, a `Tool note:`
   result). A workspace file outside the target's folder goes as a copy (decision `workspace_cases_root.md`): the
   sender must be able to read it (the path gate for `sender.room`), a missing source refuses the send, and right
   before the item is stored, after every other check, `InboxHandover.keep_copy`
   (`WorkspaceService.keep_copy_background`, origin `background:inbox-handover:<item id>`, reused on a resend) copies
   it to `projects/<target>/files/<id8>-<name>` (a binary), `projects/<target>/inbox/outside/<id8>-<name>` (outside
   content, still read as such) or `projects/<target>/inbox/<id8>-<name>`; the item stores the copy's ref. A drive or
   chat-file ref is stored as given. The result names the item's label, how it is marked and why, where it waits and the items this turn sent
   there; an id already stored and waiting answers "already sent", one withdrawn (or shown, or dropped at a close)
   earlier in the turn answers "not sent again" (`render_inbox_not_resent`); a call's result says the item is withdrawn
   by its label in the main chat. `withdraw_inbox_item` drops a `new` item by its label (`owner`). `match_projects` also
   takes a list line's `Title (slug)` head copied whole. `notify` puts `project_run_slug` on every run passed `project_slug`.
8. **The board (S4).** Smart's prompt carries `open_projects` (`render_open_projects`,
   `src/domain/project_management_texts.py`): a header saying what the list is for and when to delegate (on the
   owner's word or a skill, and on the orchestrator's own judgement when a project's work needs something, which the
   item is marked as), then one
   `    - ` line per open project, oldest first, `render_board_line` (`model_name` and the description, or "no
   description yet": the head of the specialist's `list_projects` line, one format). It sits **after the cache marker,
   right after `active_reminders`** (`PromptAssemblyService._inject_runtime_context`, keyword `open_projects`), so the
   main chat's cached static part never changes with it. Read by `SmartResponseAgent._place_and_board` concurrently
   with the facts and the skills: the owner's own turn in his primary chat (any platform; the place is read once by
   `_chat_place` and reused by `_offer_projects`) or the Smart a call reaches (`_entry_chain_holds`), and only when
   the projects specialist is offered there and `manage_project` is available to the user (`is_intent_available`);
   then one `ProjectManagementService.open_projects_board` (one `list_projects`). Never in a project turn, an unbound or another
   project's channel, a `notify` run or a Smart reached by other delegation; no open project, or a failed read
   (logged), is no block.
9. **The path gate (S5, decision `workspace_cases_root.md`).** One rule, `src/domain/workspace.py::run_folder_refusal`,
   applied in `parse_workspace_path` with the run's project (`room`) before the owner-only, fold-owned and code-owned
   checks (so their notes are reached only by a project's own run inside its folder, where they are true). The path
   decides: only code creates a folder under `projects/` (a project's create), so `projects/<x>/` is project x's
   folder by construction, and the bot's own long-running work lives in `cases/`. No project list is read. A run of no
   project (the main chat, a call, an ordinary reminder or background run) reads every folder; a model command there
   writes no file under `projects/<x>/` (R1: what project x should get goes to its inbox through `manage_project`,
   anything not a project's is written at `cases/<rest>`) and no file directly under `projects/` (R3: `cases/<name>`).
   A run bound to project y reads and writes only `projects/y/`; any other path (`cases/`, `references/`, `scratch/`,
   `binary_files/`, another project's folder, a top-level `projects/<name>`) is refused (RP), naming the inbox for a
   read or a write to another project, and its own folder for any other write, and telling the run to tell the owner
   when a skill or reminder names that path. A listing, history or search of `""` or `projects/` in a bound run shows
   only its folder under a header that says so. Every refusal is a `Tool note:` (reason `FOREIGN_PROJECT`); the file
   specialist and `open_file` answer it as a result. Background writes (the fold, the module attach, the create, an
   external-task delivery, an inbox item's copy) and the owner's save are never gated. `room` is set by code from the
   run's context alone (`project_inbox_sending.project_room`: the slug of `history_session_id` when it is a project
   session of this user, else `project_run_slug`, which `notify` sets for a project's own reminder that fires in the
   main chat). It is held for the execution (`src/domain/run_project.py`, a `ContextVar` like the billing ledger): set
   by `BaseAgent.process` from the message context for every agent execution and by `AgentWorkerHandler.handle_task`
   around a queued task's prefetch and run, reset in a `finally`; an outer project is kept, so a specialist reached
   from a project's run stays bound. It is read only where the rule applies: `WorkspaceService` (its first parse of
   every command, and `_visible` for listings) and `FileConversionService._read_workspace`, which every other read of a
   `workspace:` ref passes: the coordinator's `file_ref` prefetch (the refusal becomes the specialist's `file_note`),
   `open_file` and a video resend (`DriveOperations`), `send_file_to_user`, a drive copy's source, the image and video
   generators' reference images, `draft_skill`'s `from_file` and an external task's attached files. The record tools
   (`catalogue`, `learning`) write only `project.slug` and are not gated. The project block tells a project's run its
   folder (`// folder: projects/<slug>/ — this run's whole workspace…`), and a project's reminder alert and its
   learning clock frame say the same where no project block is. A reminder's `workspace_file` follows the rule: never
   directly under `projects/` (refused before any model call), a project's own reminder only in its folder, an ordinary
   reminder never in a project's folder (`reminder_workspace_file_refusal`, at the write, where the reminder's project
   is known; before any model call when no reminder the request may write could keep the file). The refusal reaches
   the orchestrator word for word, in place of the generic "not applied" note, since only it can change the field.
   An external task a project's run created (`TaskOrigin.project`) writes its result to
   `projects/<slug>/external_tasks/`. `decisions/project_workspace_gate.md`, superseded in part by
   `decisions/workspace_cases_root.md`.

**As built, beside the RFC** (no behaviour of §4 changed): `take` names the turn (`turn_id`) and releases that turn's unshown holds (without it the items past the
cap stayed held 30 minutes and "come with the next message" was false); the port has `list_open` (the export) and takes
`now`; an item's "number" is the first 8 characters of its id (the RFC names no counter); the store is the Firestore
adapter on the evaluating fake in tests (no separate in-memory class). S3: a background run with no `turn_id` and no
fire key (the daily email review) keys its items by `<run_origin>:<specialist task id>` (the RFC names no turn id for
it); `withdraw_inbox_item` is also offered in another project's channel (the owner's own turn); a Telegram chat that is
not the owner's primary answers `ANSWER_UNAVAILABLE_TURN` as before (a project's turn off Slack before the place is
read, since a workroom is never the primary chat); an item's id holds its normalised text beside the checked quote
(RFC §4.3), so two different items resting on one quote are two items and the same text sent twice in a turn is one.

### 13. The playbook pilot (`PROJECT_PLAYBOOK_PILOT`)

Decision record: `decisions/project_pm_playbook_pilot.md`. Off by default; on, every project channel of the service runs
under it (no per-project switch). Off, every pilot object is `None` and every path runs as without it.

- **Where it lives.** The tree `src/skills/playbook/` (an `index.md` per folder; `common/` entries for moments of any
  project, `common/events/` entries code places on events, `area/` entries of one project type, `goal/` prose only, no
  entries yet), loaded by `src/adapters/filesystem_playbook_loader.py` (a broken tree fails startup) into
  `src/domain/playbook.py::Playbook`. The workspace tool reads it through a read-only `playbook/` root
  (`WorkspaceService`, `workspace_tools.py`): one of the service's read roots (`read_roots`, hook 3 of § 17), which
  `with_playbook` gives the pilot's tree; a call's own slice (`WorkspaceCall.playbook_tree`) is served instead. Entries are guidance text, not skills. The engine is
  `src/infrastructure/playbook_pilot.py::PlaybookPilot`; the selector `src/agents/playbook_selector_agent.py`; the wiring
  `src/composition/playbook_pilot_setup.py::install_playbook_pilot`, which also drops the template skill from the project
  block (`no_template_skill`; an `OWN_CARDS_ONLY` type keeps its own type text) and gives each user's Smart a pilot copy holding that user's selector.
- **A turn.** (1) `begin` records the run and its code events. (2) On an owner turn, `select` makes ONE selector call
  over the group blocks of `common/` and of the project type's folder (agent `playbook_selector`; tokens
  `PROTOCOL_PLAYBOOK_SELECTOR`, `OUTPUT_FORMAT_PLAYBOOK_SELECTOR`; strategy in `AgentContextBuilder`: OpenAI gpt-6-luna
  at ECO with no reasoning, Claude fallback). Its input: the generation's earlier turns as history (owner messages and the
  bot's answers, background answers labelled, never tool activity; read by `project_history_reader` through
  `ProjectSessionService.load_session`), then the owner's message and the bot's last reply. A turn can be mixed: several
  entries are as ordinary as one or none. (3) `place` puts a chosen entry's text into the request of this run only
  (see "Placement" below): a keyed turn-local text part after the turn note and the event header, opened by
  `PLACED_ENTRIES_HEADER` and rendered through the workspace `view` of the entry's path (`render_placed_entries`); an
  entry is placed once within a run, and a recurring moment is placed again in the next run. The turn-local anchor names each entry ("read and additionally apply the instructions from <tag>"),
  says it is a hint and not an algorithm, and carries a close-the-loop line. (4) `commit` on success or `end` on any other outcome hands the turn's `PlaybookTrace` to the trace sink.
- **The mode on the contour.** `begin` takes the project's current mode (`Project.mode`, read each run) and
  `PlaybookTrace.mode` puts it on the ranker's `Contour`, so the moments written for the mode (`_for_<mode>`) reach the run
  and a change takes effect on the next run, mid-generation. A mode-having project with no mode (unmigrated) is logged
  once (`no mode project=...`) and only moments open to every mode of its type reach it. The cached project block shows
  the mode as of the generation's start (`project_prompt`); a change in between is carried by the draft event's note and
  the fold's `[mode]` line.
- **Code events** (`EVENT_POINTERS`, `src/domain/playbook.py`): an outside worker's result (the run `notify` starts,
  `WORKER_RESULT_RUN_ORIGIN`), a delegated specialist's result (`result_guidance`: the tool result carries a `guidance`
  field naming entries, and a body not yet placed in this run rides a note appended to the user message that carries the batch's tool
  results; the field keeps only pointers; code writes the field, never the
  data), and the first run of a higher generation than the process last saw (the first turn after a fold). They are never
  chosen from the owner's words and ride the TurnEvent header.
- **Run-start events (owner, 2026-12-07).** `begin` gathers plain facts and the pure `src/domain/run_events.py::
  events_for_run` decides; no service knows of the playbook. The facts: the run origin and `owner_turn` (Smart's
  `interactive_delivery`), the generation, the one stored-session read (`project_generation_reader`:
  `PlaybookGeneration.owner_turn_stored`, `last_owner_turn_at`), and the run's context (`begin(context=)`). Each event
  fires at most once per run and points one `events/` entry (`MOMENT_EVENT_POINTERS`, ranked mode only):
  - `project_opened` → `events/project-opened.md`: an owner run of generation 0 with no owner turn stored. A reminder or
    a worker's result that runs first does not fire it; the first owner turn does.
  - `owner_returns` → `events/owner-returns.md`: an owner run whose previous stored owner turn started
    `OWNER_RETURN_GAP_DAYS` (default 14) days or more ago; a type with its own gap keeps it whatever the knob says
    (`run_events.OWNER_RETURN_GAP_DAYS_BY_TYPE`: Learning, 7), and a gap the run's start hands in outranks both
    (`owner_return_gap_days(..., return_gap_days=)`; no caller passes one yet: the coaching kernel's run start will,
    COACHING_PLATFORM_RFC §5.7). The mark is the record's
    `session.last_finished_owner_turn_started_at`: only an owner turn's append moves it and no cut resets it, so it spans
    generations and every existing project already carries it. No mark, or no read: no event.
  - `many_items` → `events/many-items.md`: the run takes in `MANY_ITEMS_MIN` (default 5) or more separate outside items
    at its start (`run_inputs.outside_item_count`: on the owner's turn the inbox items the turn shows, at most
    `SHOW_MAX` 8, plus each email of the `email_for_triage` batch; never the owner's message or a tool result).
  - `lesson_open` (Learning only, owner 2026-12-17): a Learning owner run while the project's open session is a
    lesson; no general entry (§ 16, "The lesson card").
  Both knobs are optional `os.getenv` reads on each run (unset or not a positive integer: the default, an invalid value
  logged). Without the stored-session read (the selector mode, or a failed read) the first two never fire.
- **Typed events.** An event may have a project type's own variant (`moment_index.MOMENT_EVENT_OVERRIDES`: an
  `events/<event>_for_<type>.md` entry or a moment card), placed instead of the general entries in a run of that type
  (`moment_index.event_paths`, at `begin` and in `result_guidance`; the pilot's `event_overrides`, passed by
  `install_playbook_pilot` in ranked mode, and checked against the tree at start like the general pointers). A type
  with a variant never gets the general entries; goal, area, work and case have none. `moment_tree` keeps an event
  restricted in mode only in a slice where it applies (the moment cut), and drops a general event from a slice whose
  every contour's type has its own variant of it. Learning's variants: § 16.
- **Ranked mode (`PROJECT_PLAYBOOK_RANKING`, under the pilot; on by default in the deploy).** Off, everything above is unchanged: the
  selector and the `src/skills/playbook/` tree. On, `install_playbook_pilot` serves the moment tree
  `src/skills/playbook_moments/` instead (a missing Gemini key fails startup, never a silent fall back to the selector;
  no selector agent is built). The tree: `moments/` entries are ranked, `events/` entries are placed by code on the same
  events as above; a file is named `<moment>_by_<input>_for_<mode>.md` and its first line is `When:` (what the bot reads), optionally followed by `Rank:` (a moment card only: the longer
  condition the ranker reads in its place, `Moment.ranked_when`; the served tree drops it, `bot_text`, so the bot never
  sees it); `index.md` is
  generated (`src/domain/moment_index.py`), the loader is `src/adapters/filesystem_moment_playbook_loader.py`.
  Content: 64 moments for goal and area projects (the owner's research-backed set, rewritten and approved 2026-12); a `When:` line is the
  condition alone. Inputs: `owner-message`, `file-read`, `web-search`, `specialist-answer`, `worker-result` and
  `checkpoint-due` (a reminder the leading model set fell due — a reminder run's piece carries it, so the moments that
  fire on nothing arriving, overdue steps and checks, are ranked on it).
  **The rule: the ranker runs only where the bot decides.** A run that only performs or relays (a mechanical run, an
  action's acknowledgement) never calls it. Two places decide, and both rank by the same service
  (`ChainRankingService`, `GeminiDecisionRankerAdapter`, Decisions API, model `gemini-decision-1`):
  - **The run start** (`PlaybookPilot.rank_run_start`, among Smart's pre-turn reads). The run's new pieces are DERIVED on
    the ranking's side from what the run already carries (`src/domain/run_start_pieces.py`, pure): the owner's text and
    the inbox items the turn takes, a project reminder's alert (a checkpoint), a draft press or a `$project` command
    (done or refused), the daily email review's batch into a workroom (`run_inputs.py` holds the piece builders). The
    producers (reminder, draft, email review) know nothing of ranking, and a guard test forbids a service importing the
    ranking modules. A run of any other origin has no start piece (an outside worker's result is ranked when its file is
    read). Each piece is ranked by its own call, in parallel, with the run's other pieces as context
    (`alongside`); the chains are merged, one per contour x moment with the best score. A chain passes when its mass,
    P(applicable) + P(directly applicable), is at least 0.5; then the owner's rank cut (2026-12-08) runs once over the
    merged chains' DISTINCT moment files, ordered by their best chain's mass: the 1st is kept only at 0.70 or more (else
    nothing is), the 2nd only when the 1st was kept and it is at most 0.10 below it (two cards really compete), the 3rd
    only when the 2nd was kept and it is at most 0.05 below it (it really props up the 2nd), never more than 3
    (`chain_selection.py`: `Cutoff.top_min`, `Cutoff.gaps`, `Cutoff.max_moments`, applied by `cut_moments`; a moment on
    several contours is one file and all its passing chains are kept). An in-run call is cut the same way on its own.
    The candidates of a piece are cut by the project's contour and the piece's input (`src/domain/moment_cut.py`).
  - **A tool result inside the run** (`PlaybookPilot.result_guidance`, the delegation engine's hook). A result with new
    text is a decision input when its intent's `result_nature` maps to an input (`ResultNature` in
    `src/domain/result_nature.py`, declared per intent on `AgentDescriptor` in `agent_manifest.py`, mapped to the
    ranking's input words only in `src/domain/ranking_result_inputs.py`: web content, file content and findings are
    inputs, an action done and a reference lookup are not) or when it is a workspace view of a file an outside job wrote
    (the inbox, `is_outside_written`: a `worker-result`; `src/infrastructure/playbook_tool_inputs.py`). A view of the
    project's own files is no input: it is the bot's own record. Owner, 2026-12-07: memory search and maps are a reference lookup;
    the to-do list and the task queue are an action done (creating, cancelling or listing a held task is the bot's own
    write or acknowledgement); a worker's result is ranked in the run its delivery starts, when its inbox file is read (a
    `get` of the task through the specialist is not ranked).
    The new chains ride the result's `guidance` field as short hints only: their texts are NOT placed (owner,
    2026-12-07: up to five in-run calls of five cards each would keep about 25 card texts in front of the model). The
    field is one Markdown block, `## Behaviour hints for the <tool> result "<main argument>"` (`in_run_what`: the
    intent and the query of a delegation, `workspace` and the path of a view, cut to 60 characters): the
    delegated-result event card first, `### <path>` and its text when this call placed it (else one line), then
    `IN_RUN_ORDER` (which also says to view a hint's file when its When fits) directly above the ranked lines,
    `- N of M · When: … · <path>` per card (`ranked_short_cards`); a card the run placed earlier gets the same line. No note follows the tool turn. The hooks of one tool batch run concurrently and under the turn clock (past it the results go
    back unguided); a chain is pointed once per run. A test fails an intent that does not declare its nature.
  **Relevance.** Every ranked hint carries `N of M` (`moment_pointer.relevance_labels`): N is its card's
  rank among the distinct cards its ranking call kept, best first, M how many that call kept (per call: the run start's
  merged selection, each in-run call its own). "Relevance", not "priority", so no order of execution is read into it.
  **Run start: one block, no pointer lines** (owner, 2026-12-07). Ranked, neither the turn note nor the TurnEvent header
  carries a pointer (`note_pointer_block`, `event_pointer_block` are empty). `place` renders one Markdown block
  (`hints_block`; the owner wants no XML mixed with Markdown): `---`, `## Behaviour hints for <what>`, the event cards
  first, `### <path>` and their text, then the order line `RUN_START_ORDER` directly above the ranked cards (review
  F2: it orders the ranked cards, not the event ones), `### N of M · <path>` and their text (`full_card`). A card's text is its When line, a blank line and its body without a
  leading `# title` line and with any other heading line demoted to plain text (`card_text`; the content pass drops
  the titles; no shipped card has an inner heading today). Values in a heading are single-line (`single_line`).
  `<what>` names the input the block follows, one noun phrase per start-piece shape (`RUN_START_INPUT_NOUNS`: the
  owner's message that opened this turn, the inbox items this turn shows, the reminder that started this run, the
  button the owner pressed, the owner's command, the emails brought for review, joined with "and"), or with no piece
  the worker's result or the event that started this run (`run_start_what`); a block of event cards only has no order
  line. No card, no block. `PLACED_ENTRIES_HEADER`, the pointer lines and the note and push lines stay for the
  selector mode only. What they carried that still matters lives elsewhere: "this run only, not kept, placed again
  when it recurs" is in the standing rules' `playbook` text; which entry a text belongs to is the card's `###` path;
  "read it against the turn" is the standing rules' "a hint is read
  against what is actually happening in the turn"; the push to close the loop is the standing rules' lead discipline.
  The workspace serves only the project's slice of the tree for that turn (`served_playbook`, `WorkspaceCall.playbook_tree`).
  The ranking engine reads a ROLE text per input shape (`src/domain/chain_ranking_texts.py::role_text`).
  **PROJECT STATE.** The request carries a PROJECT STATE section (`project_state`): each contour's `state.md` as of the
  last fold, with the fold's date when stored; the state is never cut, and generation 0 (no fold yet) has no section.
  The state and its date come from storage fresh in `begin` (`PlaybookTrace.state_text`, `folded_on`, `kept_lead`),
  never from the cached project block. The date is the new stored session field `folded_at`, written by the fold's cut
  (`PendingFold.stored_at`; absent on a session from before it, then the header says `as of the last fold`). ROLE names
  the section only when it is there and says the conversation after the fold is newer; a generation that opens with the
  turns the fold kept (`kept_lead`) gets another sentence, since its history starts before the fold's state.
  **The pointer line** `SELECTOR_POINTER_LINE` (the selector mode only, knob off; the ranked pilot points nothing)
  says "behaviour hint". The delegate tool's `guidance` sentence says the entries
  "bear on reading this result". Moment files are
  unchanged: a non-owner input finds no moments until the content pass, so it makes no call (one log line); the fixed
  pointer for a specialist's answer stays. The after-fold marker is read from storage, so it survives a restart.
  **The contour** is the project: named by its title (the slug when it has none), of its type, and carrying
  `Project.description` as its purpose (read fresh on each load, `ProjectPromptContext.title/description`); a project
  without a description is ranked on its type alone (logged once). The `work` and `case` types are contour types without
  modes.
  **Failure** has a second engine behind it. The primary call has a 10 s timeout, no retry (SDK retries off). Only when it
  raises `RankingUnavailable` (or its answer fails `check_result`) does `ChainRankingService` send the identical request
  to the fallback, `LlmRanker` (`src/services/llm_ranker.py`, behind the same `RankerPort`), built on `LLMPort` over the
  container's one Claude adapter at the ECO tier (Haiku), thinking `low`, a strict JSON schema with one number per
  item, 12 s deadline. It reads the same rendered input plus an answer instruction (`ranking_texts.answer_instruction`);
  `point_judgement` (`src/domain/ranking_points.py`) turns each number into a grade distribution. It serves GRADE_EACH
  tables only. Its scale differs from the primary's, so its answer is judged on its own cutoff (`_FALLBACK_CUTOFF` /
  `_FALLBACK_IN_RUN_CUTOFF` in `playbook_pilot_setup.py`: point >= 2.0, five distinct moment files at most, no rank cut:
  every chain it keeps has mass 1.0, so gaps cannot tell its files apart), not the primary's. A run start whose pieces
  were all ranked by the fallback is cut by the fallback's cutoff; one with both engines by the primary's. Any other error
  propagates; every fallback failure is `RankingUnavailable`. Both engines failing places nothing: the cause names both
  (`primary: ...; fallback: ...`), it is recorded as the trace failure `ranking` and the turn runs on. The `[ChainRanking]`
  result log line ends `engine=primary|fallback`. Without an Anthropic key the setup logs one warning at start and runs
  the primary only. **Cost:** the call's input tokens go to the
  turn's ledger (input only, output is free) and one `prompt_content` row is written per valid call (calibration data);
  the model is not "the model that ran the turn" (`EMBEDDING_MODELS`). The fallback bills input, output and cache tokens
  on the run's ledger, writes one row per accepted answer (`agent_type` `chain_ranker`; the `model` column tells the
  engines apart) and opens a span. The same adapter class serves the memory search ranking as a second, separate
  instance (`MEMORY_SEARCH_RANKING_RFC.md`): it is built with `agent_type="memory_search_ranker"`, so its rows and
  `llm.call` spans stay apart from the chain ranking's (`chain_ranker`, the default), and only it is warmed at start
  (`warm()`, one minimal call). Its log lines carry `log_label="MemoryRanker"`; the chain ranking's keep the
  default `[ChainRanker]` prefix.
- **Smart's side.** The profile is `smart_project_pilot`: `PROTOCOL_PROJECT_STANDING_RULES` replaces
  `PROTOCOL_PROJECT_LEAD`. See Smart orchestrator § Flows, 6.
- **Placement rides only its run.** A code-placed body is never a stored turn: at run start it is a keyed turn-local text
  part (after the turn note and event header; ranked: the behaviour hints block; the selector mode: under
  `PLACED_ENTRIES_HEADER`); in a run, ranked: the delegated-result event card's text inside the result's `guidance`
  block (never stored, like the field); the selector mode: a note appended to the user message of the batch's tool
  results (`DelegationEngine`, `_append_user_note`; the `result_guidance` hook returns note texts, no messages). A text part is not tool activity, so the store never keeps it. Within a run an entry is placed once
  (`PlaybookTrace.placed`, guarded by `place_lock`); across runs a recurring moment is placed again. Reason (owner,
  2026-12-07): the leading model's attention; past guidance should not weigh on later turns. Only the bot's own
  workspace reads (a `view` it called itself) are stored. Known limit: a generation that is already live keeps the
  bodies it stored before this change until its next fold; stored turns are not rewritten.
- **Never stored.** The anchor and the `guidance` field live only in the turn that carries
  them. Stored tool activity keeps only its `Tool call:` / `Tool result:` lines (`project_tool_activity.py`).
- **State** is in process memory under one `asyncio.Lock`, shared by every per-user copy: the last generation seen, and the bot's last reply per project
  (the selector's second input, kept on success). There is no placement ledger any more (it was a process-memory record per generation; a restart lost it).
- **Prompt cache.** Placements sit at the tail of the turn and are turn-local, so the cached prefix of earlier turns is
  untouched. As before the pilot, the next turn re-writes the previous turn's tool activity, because the stored form
  differs from the live one.
- **Prompt documents** (`PROTOCOL_PROJECT_STANDING_RULES` (its `playbook` paragraph describes the ranked chain lines as well), `PROTOCOL_PLAYBOOK_SELECTOR`, `OUTPUT_FORMAT_PLAYBOOK_SELECTOR`,
  the blueprint `playbook_selector_v1`, the profiles `playbook_selector` and `smart_project_pilot`) ship by token upload
  (`firestore_utils/snapshot_upload.py`), not by deploy: upload them before turning the knob on. Without the profile
  `smart_project_pilot` every pilot turn fails its prompt build; without the token `PROTOCOL_PROJECT_STANDING_RULES`
  the turn runs silently with no lead protocol; without the selector's documents the selector chooses nothing
  (`[PlaybookSelector] prompt build failed`) and the turn runs on.
- **Model-facing text** writes the owner without gendered pronouns (a writing convention, not checked by code).

### 14. The awaiting-answers list (`awaiting_answers`)

The bot's short-term memory (RAM) of what it started and waits on; never a project record (HDD: `state.md`, `log.md`,
the registries). Owner, 2026-12-07: the asker writes the entry, because only the asker knows why it asked. Decision and alternatives:
`decisions/awaiting_answers_list.md`.

- **Record.** In a project run Smart declares the tool `awaiting_answers` (one tool list per generation, so on every run of
  the project, whoever starts it). One call adds one entry: `asked` (`owner` | `async-call`), `question`, `why`, optional
  `check_on` (a later day). The tool only adds. The project is the turn's, never an argument. `ProjectAwaitingAnswersService.record`
  checks the draft (`draft_from_args`: `question`/`why` one line of at most 200 characters, `check_on` as `YYYY-MM-DD` after
  today in the owner's zone), stores it and, with a `check_on`, creates a project reminder at 09:00 owner-local whose text
  names the entry id; the entry keeps the note id (`reminder_note_id`). A reminder that cannot be set leaves the entry and
  tells the model so in the result line (`Tool note:`). Result lines are `Tool error:` / `Tool note:`, never the system's voice.
- **Visibility.** Every Smart project run gets the turn-local part "What you asked and are waiting on" (even with nothing
  open), after the turn note and the inbox part, before the running jobs, ahead of the placed playbook cards. It is never
  stored, so it never reaches a fold's history. The sentence "record first" is in it only when the tool is declared in the
  run (a generation whose stored prefix predates the tool has none until its next fold: the part is re-rendered without it
  once the prefix is known). A failed read renders a distinct text that says the list could not be read and does not
  invite recording again. The standing rules carry the why (`PROTOCOL_PROJECT_STANDING_RULES`, key `awaiting_answers`).
- **Sweep.** The bot never closes an entry. The fold is shown the open entries (block `awaiting_answers`, in the untrusted
  wrapper, absent when none) and may return `awaiting_answers_outcomes`, a list of `{id, outcome: answered | not-needed, note?}`
  (optional like `thread`; the token ships after the code). The merge ignores it and nothing is copied into `state.md`, the
  log or the registries. `ProjectFoldTask` stores the ids it showed in the pending fold (`awaiting_answers_shown`);
  after the files landed and before the cut `_settle_asks` hands the verdicts that name a shown id to `settle` (ids not
  shown are dropped and logged; a close fold also closes every entry left open as `not-needed`). `settle` closes each entry
  and deletes its reminder; it is idempotent, so a re-applied stored fold is a no-op. The list is not a project record: a
  read that fails at the fold is a WARNING and the fold runs without the block; a `settle` that raises is a WARNING and never
  holds the cut back (the next fold sees the entry still open and sweeps it).
- **Storage.** One document per entry, `projects/{user_id}:{slug}/project_awaiting_answers/{A<n>}` (`AskEntry`: `entry_id`,
  `number`, `asked`, `question`, `why`, `since`, `check_on`, `reminder_note_id`, `state` open / closed, `created_at`,
  `outcome`, `note`, `closed_at`, `closed_by_fold`). Ids `A1`… from a counter document in `project_awaiting_answers_meta/ids`
  (never reused). Caps: 20 open entries per project (a 21st is refused with a reason), 200 characters per text. The
  record and the project record are never touched together, so a record never contends with turn appends. No TTL, no
  `purge_after`, no composite index (one equality on `state`). Closed entries stay.
- **Export.** `projects/awaiting_answers.jsonl` in the owner's data export: every entry of each project, open and closed;
  a failed read raises, like every read of the export.
- **Tokens (upload after deploy, not by deploy).** `PROTOCOL_PROJECT_STANDING_RULES` (key `awaiting_answers`) and
  `OUTPUT_FORMAT_PROJECT_FOLD` (the `given` and `answer_shape` texts and the key `awaiting_answers_outcomes`). Until the fold
  token is uploaded the fold simply returns no outcomes; the code reads the key as optional.

### 15. Subprojects (`decisions/project_subprojects.md`)

A part of a project that needs its resources but is led another way: its own type, mode, Brief and state file, in the
parent's channel. Everything else per project (channel, session, fold, prefix, rules, modules, materials, notes folders,
inbox, awaiting-answers list, reminders, spend, model) stays the parent's and serves the family. A part has no
registries of its own: the catalogues and Learning's files are the project's, written by the record tools (`catalogue`,
`learning`) for the whole family, and a part's state file is no registry (`ProjectRegistryGuard.ledger_for` names none
for `subprojects/*.md`).

1. **Open, restructure, close** (`ProjectStructureService`, draft kinds `subproject`, `restructure`, `close_subproject`;
   the specialist's `propose_subproject`, `propose_restructure`, `propose_close_subproject`, project channel only). The
   proposal checks names, purpose, type and mode, the cap of five open, a close's outcome against its type, and plans
   the requested moves over the live files (`subproject_moves.plan_moves`: an item with no home in the target's type is
   shown as staying; an unknown id or a family section refuses the proposal). The owner's press writes the **record
   only**: one `change_structure` transaction (opens, closes, events: OPENED with title, type, mode and Brief; MOVED
   with item, source and target; CLOSED with the outcome), checked against the digest of the children list the proposal
   read; a repeated press finds its events (`ALREADY`). No workspace file is written; a pending fold does not refuse it.
   A type change is a close as `replaced` plus an open with `replaces`.
2. **A child's mode and names** go through `propose_mode` / `propose_rename` with `subproject`, or `$project mode Sn
   <mode>`; each is one `change_structure` with its event.
3. **Closing the parent with open children** closes them with it: `propose_close` carries one summary per open child,
   and the press closes the children first, then the project.
4. **The family fold** (`project_fold_task.py`, module docstring "The family"; `subproject_fold.apply_family_fold`). One
   call folds the parent and every open child, plus every closed child whose close no fold applied yet (as closing);
   the set is stored on the pending fold (`subprojects_folded`) and a re-apply rebuilds exactly that set. Before the
   model's inputs are built, code applies the structure events past `structure_logged` (bounded by the stored
   `structure_through`, `subproject_moves.apply_structure`): a child whose file holds nothing starts from its skeleton
   and the Brief of its OPENED event; each moved item's line goes into its target and out of its source, in memory, its
   id kept for the same prefix, else the family's next free id at this fold. The model reads the files after the moves;
   the application starts from them too, so the moves reach storage through the fold's own per-path writes. One
   `[subproject]` line per event, rendered from the event (a move dated by the fold's day; an item that stayed, with
   why). The cut stores each open child's snapshot, marks the closing ones folded and moves the watermark. A fold that
   folds a closing child rewrites `subprojects/closed.md` from the record.
5. **What the models read.** The project block lists the open children (one index line each, a child opened since the
   last fold marked as having no file yet) and one line on where closed parts' work is read; never a child's state.
   The specialist's `get_project(subproject=)` reads one part (before its first fold: its Brief from the OPENED event)
   and the items queued to move into or out of it. The ranker sees every open child as a contour with its snapshot; in
   a run with children a hint names the parts its card was ranked for (`· for <names>`), and `FOR_EACH` stands under
   the block heading when a card names several (`moment_pointer.py`).
6. **Views and export.** `$project` lists the open children; `$project subprojects` every child, closed ones with their
   summaries, and what waits for the next fold. The data export carries the record's `subprojects` and `structure` and
   each open child's snapshot (`subproject_snapshots`).

### 16. The Learning type (`ProjectType.LEARNING`)

A project type for learning a language, with the bot as the tutor. Its package is `src/skills/projects/types/learning/`
(`template.yaml`, `skeleton/`, `SKILL.md`, `FOLD.md`, and `packs/<code>/`, the language course packs below). It is the one type that brings its own registries, so the
`learning` module is refused on it (`project_composition.REFUSED_MODULES`, `module_refused`): its review boxes would
duplicate the word clock. Everything else in this document applies to it unchanged.

- **Modes.** Four, `learning-words`, `learning-sentences`, `learning-grammar`, `learning-independent`
  (`moment_vocabulary.MODES`, contour `ContourType.LEARNING`): the learner's stage, by what they can join together in
  speech. The mode history, the change by proposal and the `[mode]` log line are the ones of § 5 and
  `decisions/project_mode_history.md`. What each stage corrects is one type-level table, `stage_corrects` in the type's
  `template.yaml` (`TypePack.stage_corrects`: each mode to the highest course-map "correct from" level it corrects,
  `A1` to `C2`); `parse_type_pack` requires it on a Learning pack with every Learning mode, and refuses it on any other
  type, so a package without it fails startup.
- **Own cards only.** The type is in `OWN_CARDS_ONLY` (`moment_vocabulary`): `moment_cut.mode_allows` lets a moment
  card reach its contour only through an `only` list that names the type's modes (`for_learning-words`, `for_learning`
  and the like). A general card and a `not` list never reach it, so no card written for another type's method leads a
  lesson.
- **Registries and their roles.** `RegistryRole.WORDS`, `JOURNAL`, `PROFILE`, `BLOCKS`, `TARGETS` and the field kind `TIME`
  (`project_template`): `words.md` (the vocabulary; a phrase taught in a lesson carries its `block`), `topics.md` (the
  topic map: one line per block, `topic`, `name`, `plan` = `open|complete|dropped`), `journal.md` (append-only, dated by
  code, the category field is `about`, `lesson` among its values: a lesson's row is code's, below) and `profile.md` (one record: `language`,
  `minutes_per_day`, `window_start`, `how_to_talk`, the learner's standing wish on how to be talked to in chat and in
  calls, and `modes`, the method's modes in force: each value the model gives is one entry code dates and keeps after
  the earlier ones, like a word's `measure`, so the field is the modes' history; the return mode of the silence ladder
  lives there), and `targets.md` (`T`, `item!` and `why`: the learner's target slots, at most three, each an item of
  the project's course map, below). A line written now holds every declared field (`check_written_lines` stays exact); a line written before
  its registry grew optional fields at the end reads them as empty (`project_template.read_record_fields`, used by every
  reader of `project_registry`), and its next write writes it whole, so a template that grows at the end needs no data
  migration: a profile line written before `modes` reads it empty, and the clock still finds its `window_start`. The
  fold core runs generic code on a role and the type brings none.
- **Code-owned word fields.** A word's `added`, `step`, `due`, `recheck`, `lapses`, `history`, `parked_until`,
  `dropped` and `origin` are written by code only (`project_registry.set_code_fields`; `word_schedule.WORD_CODE_FIELDS`);
  the model has no parameter for them, and the fold validates the clock (`word_schedule.clock_problem`) and never
  recomputes it. `origin` is set once, on the add, from the run that adds the word (`learner_record_write.word_origin_for`):
  `call` in the voice tutor's call review run (`TUTOR_CALL_RUN_ORIGIN`), `lesson` in any other; a line without it reads
  as `lesson`. The journal's `date` is code's too.
- **Topics, blocks and lessons** (`topic_map`, pure). A block's status is computed, never stored: `dropped` when its
  plan says so, else `not started` with no phrase, `held` when every phrase holds, else `in progress`; a phrase is a
  non-dropped word naming the block, and it holds at step `HELD_STEP` (3) or more with no recheck pending (recalled
  on two later days after its lesson: the lesson day's pass puts a new word on step 1). A lesson is the `lesson`-origin phrases of one block added on one learner
  day; the latest lesson is the group of the lesson phrase added last (by day, then by the highest id). A word the call
  review adds (`origin` call) counts for its block's status but never opens, joins or counts toward a lesson. Whether
  a lesson is open is the session record's (`Project.learning_session`, below): the first lesson phrase added with its
  block opens it (`open_decision` by code: none open, a session of kind `lesson` on that block with no why and no plan,
  its first learner turn the run's start mark; the next phrase of the block is `ALREADY_OPEN`, nothing written; with
  another session open the phrase is stored and the tool note says no lesson opened). It opens on any run that adds a
  lesson phrase (chat, the clock, a reminder, a draft event, a delivered result, `voice:*`), keyed on the phrase's
  origin being `lesson`; a call review's phrases (origin call) open nothing. It closes when its phrase sheet is sent
  (`send_sheet` scope `lesson`, chat only): code writes the lesson's journal row, `about` lesson, entry
  `lesson of <block id> <block name> on <lesson day> closed, its sheet sent: <id> <word>; …`
  (`learner_record_texts.lesson_closed_entry`), once per such entry (the same sheet sent again writes none), and clears
  the lesson session conditionally on the one the run knows. The row is a journal record only: nothing reads it. `topic_map`
  marks the latest lesson `(closed)` unless the open session is a lesson on its block, and says its state is not known
  when the record could not be read. A lesson sheet leaves an open session that is not that lesson open, and its tool
  note names it and says that op `close` closes it. The tool refuses
  a model-written journal row about lesson (`REASON_LESSON_ROW_IS_CODES`, pointing at a row about note for how the
  lesson went).
- **Phrase sheets** (`phrase_sheet`, pure). The file of phrases the learner keeps, rendered by code from words.md and
  never by the model, so it is byte-faithful to the lines the review asks from: a title line (`# <topic> · <block
  name> · <day>` for a lesson, `# <topic> · <block name>` for a block, `# <topic>` for a topic, a set of words taking
  the block or topic it shares, else `# Phrases · <day>`), then per phrase its `word` on one line and its `meaning`
  under it, a blank line after each; a topic's sheet opens each block's group with `## <block name>`. A dropped word is
  never on a sheet. Scopes: `lesson` (the latest lesson, or a named block's latest lesson), `block`, `topic`, `ids`.
  The sheet leaves as a `rich_content` file delivery item (`sheet_delivery_item`: `filename`, `title`, `content`)
  carried on the tool result (`WorkspaceResult.delivery_items` → `ToolResult.delivery_items`), which the delegation
  engine folds into the turn's items and `ConversationHandler._deliver_item` uploads through the platform's media
  adapter after the reply, on Slack and on Telegram alike. Only the owner's chat turn delivers a reply's items, so
  `send_sheet` is refused on any run whose origin is not `chat` (`CHAT_ORIGIN`; a round, the call review, a voice
  request) with a `Tool error:` (`SHEET_NOT_IN_CHAT`), before anything is read or written: no file, no lesson row.
- **The word clock** (`word_schedule`, pure). Steps `STEP_DAYS` (1, 4, 10, 25, 60, 150 days; the last repeats, nothing
  leaves review). `apply_result` is run when the record tool writes a result, so "due today" is true between folds: a
  pass on a due word moves it one step up; a pass before it is due is recorded and moves nothing; a fail sets `recheck`
  and `due` to tomorrow and lowers the step by two (never below the first), a failed recheck keeps the lowered step.
  One first result per word per day: a second is refused with a `Tool note:`. `park`, `drop` and `reset` are the
  measures on a problem word (code does the schedule part; the model gives only the day a park ends). `due_today`
  composes the round (the most overdue first, at most `ROUND_CAP`, none parked or dropped, none already answered that
  day) and tags each word with the direction it is asked in (`direction_for`: a word to say is always asked meaning to word, a
  word to recognise word to meaning).
- **The leech threshold** (`word_leech.leech_finding`). Three fails after the first pass that bridged a pause, or more
  than four fails in the last ten results (from five results on). The fact closes when `words.md` shows the word
  handled: parked or dropped (out of the rounds), or any measure on its line, whose entries code dates
  (`learner_record_write.last_measure_on`: a reset, a reworded word or meaning, a split each go with a `measure`); after
  the last measure the word is a leech again only after two new fails counted from that day. Thresholds are constants
  in the module; the leech is the only signal kind today. `learning_signal_finders.find_signals` is the one seam a new
  kind adds its finder to (over the words ledger's records and the learner's day; each signal carries its subject,
  `CodeSignal.subject`; at most `MAX_FACTS_PER_KIND`, 3, of one kind, the first in file order).
- **`learner_record`** (`project_catalogue_tools`, `learner_record_write`, `learner_record_texts`; a branch of
  `workspace_service`). The record tool of this type, declared on every run of a Learning project like `catalogue` and
  `learning` (§ 8): ops `add`/`update` for `word`, `block`, `journal`, `profile` and `target`, `item_state` (an item
  of the course map, above; batchable as an item of `records`), the measures `park`/`drop`/`reset` (each
  with a `measure` text that code appends to the word as a dated entry, so the next signal shows what was tried),
  `due_today`, `course` (the course map's read, below) and `topic_map` (all write nothing: `topic_map` lists each topic's blocks as
  `<id> <name> · <status> · <held>/<taught> hold · plan <plan>` and the latest lesson, each phrase answered today, due
  today or not due), `send_sheet` (`scope` lesson, block, topic or ids, with `block`, `topic` or `ids` as the target:
  the phrase sheet above, attached to the reply, on the owner's chat turn only; nothing to send is a `Tool note:`
  with no file that says there is nothing to send again, answered as written, not as refused, so a `records` batch is
  not sent again for it; a lesson's sheet goes out only once its journal row is written) and `bind_tutor`. A word added twice returns the
  existing record; a profile `add` updates its one record; the result of a word carries `result`, and code computes the
  next state at once. A journal entry identical (whitespace aside) to one written the same learner day is refused. A
  word's `block` must name a line of `topics.md` (kept as its canonical id; the service reads `topics.md` only for such
  a word); a block `add` needs `topic` and `name`, starts `open`, and is refused when its topic and name are already a
  line. **The lesson cap:** an `add` of a fourth non-dropped `lesson`-origin word of one block on the same learner day is
  refused with a `Tool note:` naming the rule, unless the item carries `asked_for_more: true` (a word add only; the
  parameter is refused on any other op); a call-origin add is never capped.
  `records` takes a turn's records in one call: each item carries the single call's parameters and goes, in order,
  through the same write and the same session lock as a call of its own; a refused item never stops the others, the
  result answers each item in order, and the call is failed when any item is (`due_today`, `topic_map`, `course` and
  `bind_tutor` are refused as items; `send_sheet` is taken as an item and reads the files after the items before it, so
  a lesson's last results and its sheet go in one call, and the call carries every item's delivery items). Sent beside the reply on Claude or Grok, a failed `records` call holds the reply back for one repair round
  (smart_orchestrator `ENGINEERING.md` § 3 step 5), and the round's calls reach the stored turn's tool activity.
- **The course map** (`course_map`, `course_pack`, `course_record_write`, pure; alek-ops
  `designs/learning_cycle_plan.md` Ю1). A language course pack is `packs/<code>/` of the type package: `pack.yaml`
  (`language`, `names` - one-word names a profile may give the language, case folded, no name in two packs - and
  `stages`, the phrase stages, each a `topic` and its `blocks`, the first stage first) and `course_map.md`. The loader
  parses both at startup (`parse_course_pack`; a stray file or a map with no part holding an item fails startup) into
  `TypePackage.course_packs`; `ProjectPackages.course_pack(type, language)` picks the pack one of whose names is the
  profile's whole `language` field, case and surrounding spaces ignored (`pack_for_language`): a seed cannot be undone,
  so a longer text that merely contains a name ("Portuguese (close to Spanish)") selects nothing, and the profile's
  `language` meaning asks for the name alone. The map is a project file, `course_map.md`, the model reads;
  code parses only its parts (`## ` headings holding items), the item ids (`- <id> · <text>`, the map's own spelling,
  once each) in file order, and the dated state lines code writes under an item (`  - <day> · <state> · <reason>[ ·
  next check <day>]`, the last the item's state now, the earlier ones its history). No position, rank or next item is
  computed: the model reads the map (its first section says how) and judges. **The seed:** the language is not known at
  creation, so a project is seeded when a `learner_record` profile write leaves the profile naming a language a pack
  serves and the project holds no `course_map.md` (`WorkspaceService._seed_course`, the guard's `course_pack`): the
  pack's stages are added as blocks at the end of `topics.md` (open; a block already there by topic and name is
  skipped), `targets.md` gets its `#` heading line when absent, and `course_map.md` is written last, so a seed cut
  short is completed by the next profile write; each file is written under the generation read. A conflict with
  another write re-reads every file and seeds once more (the seed adds only what is missing); a conflict that persists
  is a WARNING and a `Tool note:` in the profile's result (`course_seed_conflict`: the next profile write adds the map);
  any other failure is an ERROR. None fails the profile write. The profile's result then carries `course_seeded`. A project that named
  its language before the packs existed is seeded by the one-off `scripts/learning_course_map_seed.py` (dry run by
  default, `--write` to write, `--pack` when the language selects none). Blocks are read in id order
  (`topic_map.read_blocks`), so in such a project the stages' blocks come after the learner's own in `next_block`.
  **Invariant 1** (a state or a target names a map item) is code's: `item_state` and a target are refused with a
  `Tool error:` (`learner_record_texts.course_refused`) when the project holds no map, the item is not one of the
  map's (matched without case, kept in the map's spelling), the state is not one of `ITEM_STATES` (passed,
  another_round, too_early, assumed), the reason is missing, `next_check` is not after today, an add finds the three
  slots taken (`MAX_TARGETS`; the refusal names the item each slot holds), or another slot holds the item. A slot
  changes by `update`; a record is never deleted. The workspace tool cannot route around it: any command that would
  create, change, move, delete or restore `course_map.md` of a project whose template keeps a targets registry is
  refused with a `Tool error:` naming `item_state` and `course` (`WorkspaceService._refuse_course_map`, in the path gate
  every changing command passes; a deleted map would otherwise be seeded blank by the next profile write, losing every
  state), and a workspace write to `targets.md` is held to at most three slots, each an item of the map in its own
  spelling (`course_record_write.targets_write_problems`, a `Tool error:`). **The read:** `course` answers each part
  with its items in the map's order, each with its name (its line up to the first ` · `) and its latest state and
  reason, then the target slots (`course_result`); a project with no map gets a `Tool note:` saying so.
- **A voice-note turn is never judged as language.** The handler sets `SPOKEN_TURN_KEY` (`project_turn_keys`) on a chat
  turn whose owner message holds a voice note's transcript. In a Learning project's owner run Smart then ends the turn
  with the keyed note `SPOKEN_TURN_NOTE` (turn-local, never stored), and `learner_record` refuses an `update` carrying a
  `result` with a `Tool note:` (`REASON_RESULT_SPOKEN`), unless the turn shows a `voice`-source inbox item (an
  account of a voice call, whose results are the call's). Typed answers and the tutor call are the judged paths; the
  call review run is a `notify` run, not a voice-note turn, so the guard never applies to it.
- **The clock.** `LearningClockService` is the `/worker` task `learning_clock`, run hourly by its scheduler job
  (`docs/07_deployment/SCHEDULERS.md` § Learning Clock owns the task). Once per learner day, inside the profile's
  `window_start` (`learning_clock_round.round_day`, the owner's time zone), it raises the round into the project's own
  run (`run_origin` `background:learning_clock`, `learning_signal.LEARNING_CLOCK_RUN_ORIGIN`). It wakes only for a task,
  never for a fact alone. Its task lines (the round, `learning_clock_texts.round_line`, the lesson offer below, or the
  comeback line below) are code-written TurnEvent lines, and the run ranks them as one `InputShape.LEARNING_TASK` piece
  (`run_inputs.learning_task_input`, the clock's branch of `run_start_pieces`) over the ordinary table. A project whose
  Passport says `paused` (`project_fold.passport_status` over `state.md`) gets nothing and its day is not taken.
- **The lesson offer** (`learning_lesson_offer`, pure; owner 2026-12-17). On a round day (`ClockStep.ROUND`; the comeback
  and the silent days past it are unchanged) with no words due, a lesson is owed when no phrase of a chat lesson was
  added that day (`Phrase.of_lesson`, `added` == D) and the learner was active within `OFFER_ACTIVE_DAYS` (3) days
  (D - L <= 3, L as below). The run's one line is then `learning_clock_texts.lesson_offer_line`: the next block
  (`topic_map.next_block`: the latest lesson's block while its plan is open and it is not held, else the first block
  in map order open by plan and not held; `topic_map.open_blocks`) and its topic, record values quoted by
  `signal_value`, the first followed by "(names as the records write them)"; the run writes one line offering it and
  never starts the lesson. The model is told the next lesson "can be offered", never that it is owed. No blocks at
  all (the start assessment, whose plan waits for the learner) or blocks but none open: no lesson owed, no run. The
  offer is allowed only when the clock's last message was answered: `clock.last_sent_on`
  (`ProjectStorePort.record_clock_sent`, one dotted field in a transaction, only a later day; written after a round or
  an offer went out, `NotifyResult.delivered` or `sent`) is None or L >= it; else the offer is held (logged), so an
  unanswered message is followed by silence; the same gate keeps a round's line plain (no next block, no waiting
  topics) after an unanswered message. `last_round_on` cannot serve: the claim takes the day before anything is
  sent. A day with words due runs the round; its line names the next block as the proposed next step when there is
  one and the last message was answered (the text without a block is unchanged). Both the offer and the round's next step carry
  `learning_lesson_offer.waiting_topics`: up to `WAITING_TOPICS_CAP` (3) other topics, in map order, grouped by
  `topic_map.name_key` (the record tool's comparison), each with a block still open, a word in its blocks and none
  added for `WAITING_TOPIC_DAYS` (7) days or more, as counted facts (the name, the days, its next block); the model
  proposes one lesson, the named block or a waiting topic's next block, never two, and does not tell the learner the
  days counted. Dropping a topic the learner no longer needs is the type SKILL's (the block's plan). No per-topic
  state is stored. The type SKILL's "The turns you get" lists the offer run.
- **The silence ladder** (`learning_silence`, pure; method P18; `decisions/learning_silence_ladder.md`). Computed when
  asked from what is stored; code keeps no ladder state. The learner's last active day L
  (`learning_silence.project_last_active_day`, the one reading the clock, `due_today` and the return all take) is the
  latest of the last stored owner turn (`session.last_finished_owner_turn_started_at`, in the learner's zone), the last
  call with the voice tutor sent to the project (a live file directly in `projects/<slug>/calls/` with the origin
  `tutor_call`, its day read from the name `call_project_filename` gave it, `call_text_markdown.call_project_file_day`)
  and the day of the last call bound to the project, sent or not: `TutorCallHandoff.call_ended` hands a bound call's
  start to `TutorCallService.record_call_day`, which writes the learner's day into the record's `clock.last_call_on`
  (`ProjectStorePort.record_call_day`: one dotted field in a transaction, only a later day, so it never overwrites the
  round's `clock.last_round_on` claim; a failed write is logged and holds nothing up). No owner turn and no call: no
  ladder. On the claimed day D:
  - the round takes `CUT_ROUND_CAP` (15) words after `CUT_AFTER_FULL_DAYS` (2) full days with no activity
    (D - L - 1 >= 2), else `ROUND_CAP` (20); `learner_record`'s `due_today` takes the same cap through
    `LearningSilenceReader.round_cap` (the workspace service's `round_cap`, built by `build_workspace_service`), so the
    tool lists the words the clock's round counted;
  - when D - L is exactly `QUIET_DAYS` (7), the run's one task line is the comeback line
    (`learning_clock_texts.comeback_line`: the days counted, the last active day, the `lang-comeback` skill) and there
    is no round; past it the clock sends nothing at all until the learner is active again. The exact day is the
    once-per-stretch rule: a clock that misses it gives that stretch no comeback line. The round is not a "task" of
    P18's "three tasks unanswered", so only the days count. Gone-quiet is no code signal and no card;
  - the learner's return is the `owner_returns` event with Learning's own gap, `QUIET_DAYS` (§ 13, typed events),
    measured by the same activity: at a Learning owner run's start the pilot asks `LearningSilenceReader.quiet_days`
    (the container's one reader, `learning_silence`, built with the workspace service) and `run_events` fires the
    return when they are seven or more; the stored owner turn's time is not used for a Learning run, and without the
    reader, or when its read fails, no Learning return fires. A learner who kept calling is not returning; once they
    write, that turn is the last activity, so the return fires once per silence. Its card loads `lang-comeback`, which
    writes the return mode into the profile's `modes` on that turn, never on the Quiet run (the model lifts it after
    about two weeks of answers, P18).
- **The code signals.** A code signal is a fact code counts in the learner's files (two kinds: the leech and the stuck target). It is worked out
  at the start of every Learning run, never carried: Smart asks `PlaybookPilot.read_run_start` (the
  `LearningSignalReader.run_start` composition gives the ranked pilot: the words ledger read through the workspace store,
  the finders run for the learner's local day; the same read gives the lesson's state, below) and hands the result to
  `PlaybookPilot.begin(signals=..., lesson_open=...)`. Nothing stores a
  pending list and no TurnEvent carries a signal. In the run:
  - every ranker call (run start and in run) carries the `CODE SIGNALS` context section after PROJECT STATE, never as
    the input: what the facts are (counted by code when the run started, said by no one in the conversation,
    background like the history, offered again later when not taken up, quoted values data), then one `<kind>: <fact>`
    line per fact (`chain_ranking_texts.code_signals_text`); ROLE adds one sentence about it (`with_signals`);
  - each pending kind's card is one more chain of the ordinary moments table on the project's own contour (the kinds
    and cards are the open registry `code_signal.SignalCards`, which composition builds from Learning's
    `learning_signal.SIGNAL_CARDS` and hands to `ChainRankingService(signal_cards=)`; a signal whose kind the registry
    does not hold is dropped from the block and the chains alike), its input part the code-signal phrase, judged by the ordinary judgement and kept by the ordinary cutoff
    (`ChainRankingService._signal_chains`). The card's `Rank:` line names its `CODE SIGNALS` line. A kind with no
    pending signal has no chain; a chain the run already pointed is left out of later calls (`exclude`); a call whose
    piece cuts no card is still made when a signal chain is there;
  - only a card the ranker kept carries its kind's facts, under `FACTS_PREAMBLE`: directly under its heading at run
    start (`place`), under its line in a run (`result_guidance`; `moment_pointer`). Nothing else carries a signal to
    the chat model.
  A fact closes when its cause, read from the files, is gone (the leech above); a card placed and not acted on is
  simply offered again on a later run. A fact quotes every value it takes from the learner's records through
  `code_signal.signal_value` (JSON-quoted, one line, at most `SIGNAL_VALUE_MAX` characters). The signal itself
  (`CodeSignal`, a kind being a plain string), the quoting and the registry are general (`domain/code_signal.py`,
  COACHING_PLATFORM_RFC §6.2); Learning's kinds stay in `learning_signal`, which re-exports the general names. A guard test holds
  every `_by_code-signal_` card to a registered kind, every kind to its card and every such card to a `Rank:` line. Why
  this shape: `decisions/learning_run_start_signals.md`.
  - **The second kind, `target-stuck`** (`domain/target_stuck.stuck_finding`, fact `learning_signal_texts.target_stuck_fact`,
    card `target-stuck_by_code-signal_for_learning.md`). Input: the course map the run-start state already parses
    (`LearningSignalReader` builds the state first and passes `state.course_map` to `find_signals(course_map=...)`; no
    map, or one that is unread or does not parse, gives no such fact). Rule, per item in file order, at most
    `MAX_FACTS_PER_KIND`: only `G` items (forms, threshold 2) and `S` items (sounds, threshold 4), by the id letters;
    the run is the item's states after its last state that is not `another_round`; a round is the run's first state, then
    each state written `ROUND_GAP_DAYS` (14) or more days after the last round, a state inside the gap being an amendment
    of the round before it; the item is stuck when its latest state is a counted round's own and the round count n is N
    or N + k*N. Closure: any state written on the item after the counting round (an amendment, `too_early`, `passed`);
    it comes back after N further rounds. Why this shape: `decisions/learning_target_stuck_signal.md`.
- **`Project.clock`** (`LearningClockState`: `last_round_on`; optional, a project made before or of another type has
  none). `ProjectStorePort.claim_clock_round` owns it (takes the learner's day once, in one transaction; false for a
  missing or closed project), before the run starts, so a retried tick raises nothing twice and a round claimed but not
  delivered is not raised again that day. The rhythm is stored state, never a Cloud Tasks name. The `signals` list of
  `RaisedSignal` an earlier clock wrote stays readable on stored records; nothing writes or reads it any more (the
  store has no method for it): a signal's closure is read from the files.
- **`Project.learning_session`** (the Learning state layer's record, alek-ops `designs/learning_state_layer.md` §4;
  read at every Learning run's start by the pilot's start reader and written by the tutor and by code, below). Every learner turn appended with its run's start mark, answered or not, with a note or
  without (the turn note, Owned data), moves the open session's `last_learner_turn_at` forward in the same
  transaction. The open session (`learning_session.LearningSession`: `kind`, `item`, `why`, `plan`,
  `last_learner_turn_at`) is written by `open_learning_session` (only when none is open), `update_learning_session` and
  `close_learning_session` (only when the stored session equals the one the run read), each answering
  `LearningSessionChange`; the pure rules (one open, the same item replans, the tutor never opens `lesson`, the text
  caps, `SESSION_EXPIRY` of seven days from the last learner turn, the lapse) are `learning_session`'s. An open on the
  open session's item replaces its why and plan whatever kind it sent: the kind is ignored there and the stored kind
  stays (so a code-opened lesson gets its plan), and kind `lesson` on any other item is refused. The session in use:
  - **Run-start read.** `LearningSignalReader.run_start(user_id, slug, day, now)` (the pilot's start reader, so only with
    `PROJECT_PLAYBOOK_PILOT` and the ranking on) reads the project record and returns the open session
    (`LearningRunStart.session`) with `session_read` True; a project without a record, a failed read or no record
    source is `session_read` False, never "none open". The run keeps its own copy (`RunSession`, on
    `WorkspaceCall.run_session`: the read, replaced by each session write the run applied). A run with no run-start read
    (the pilot or its ranking off, or the read failed) reads the record on its first session need and that read fills
    the copy (`read` True), so auto-open, the sheet close, `topic_map` and the tutor's ops see one session; a record that
    cannot be read stays "not known" everywhere. A conditional write the record moved under (`CHANGED`) re-reads the
    record into the copy; the sheet close then tries once more on what is open now.
  - **7-day close.** In that read a session with `session_expired` is closed by code (`close_learning_session(expected)`);
    only on `APPLIED` the journal rows are written in one put under the generation read with one conflict retry
    (`LearningJournalWriter.append_rows`, built in composition and injected into the signal reader and the workspace service): a note row (`session "<kind>" on <item> closed by code: no step
    for N days; the work recorded stays`) and, for a lesson, a row about lesson (`lesson of <block> <name> on <day>
    closed by code: no step for N days`, never the sheet-sent form). A failed row write is logged at ERROR and never
    raised; `CHANGED` (a learner turn moved it since the read) writes nothing and re-reads the record.
  - **The tutor's `open` and `close`** (`learner_record`, kind `session`; the session's own parameter names are
    `session_kind`, `session_plan`, `outcome`, with the shared `why` and `item`; `WorkspaceService._session_op`): only on
    a reply to the learner's own message (`CHAT_ORIGIN`), and only when the session is known (otherwise a tool note says
    the record could not be read, never "no session is open"); every write is conditional on the run's own copy, and
    `CHANGED` is refused as "changed since this run began", naming the session open now. `close` writes one note row (`session
    "<kind>" on <item> closed: <outcome>`) and clears the field.
  The renderer's input is
  `learning_state_inputs.LearningStateInputs`; the ranker's section is `LEARNING STATE` (`chain_ranking_texts`).
- **The Learning state block** (alek-ops `designs/learning_state_layer.md` §2; owner 2026-12-19, D12 to D17). Every run
  of a Learning project under the playbook pilot with ranking on carries one keyed turn-local part headed "Learning
  state at this turn", rendered by code at the run's start and never stored (so it never reaches the history, the fold
  or the consolidator). It is built in three steps, all in the pilot's run-start read, so with the pilot or its ranking
  off there is no block (the session itself is still read on the run's first need, as above):
  - **The read** (`LearningSignalReader.run_start`): the course map, `targets.md`, `topics.md`, `profile.md` and
    `words.md` are read in parallel, each failure (a read that raises, a map that does not parse) its own entry of
    `LearningStateInputs.unread` and a WARNING; a failed template lookup names every source unread. The record gives the
    session and the clock's `last_sent_on`; a record that cannot be read is `unread` too. A file the project has not
    got is empty, not unread. The values are `LearningRunStart.state`.
  - **The pilot's part** (`PlaybookPilot.read_run_start(mode, owner_turn, note)`): the stage's level (`stage_level`, the
    type's `stage_corrects` through composition's `stage_level_reader`), the latest note (`Project.turn_note`, from
    Smart) and, only on the learner's own turn with a session open, the pause (`pause_reader`). On any other run the
    pause is not read, so no lapse is ever shown; a pause read that fails (or has no reader) is `LessonPause.unread`
    and the block says the lapse could not be read. A start read that fails as a whole gives a state naming every source
    unread. An expired session is not closed by code on a run whose `words.md` was not read (the lesson's closing row
    needs it); the next run closes it.
  - **The renderer** (`learning_state.render_learning_state`, pure): the lines, each with its cap and each value the bot
    or the learner wrote quoted with `signal_value`: the stage's level (only when a map was read); the profile's modes as recorded (the
    latest four entries, each quoted and marked "…" when cut, entries split only where a day follows the join; code
    does not judge which still hold); one line per map part with items except the part
    named `Phrases` (passed or assumed of all, the first three open items with their level and latest state, the ids
    above the stage, at most ten; an item whose "correct from" level is above the stage's is listed apart, a `too_early`
    item now within the stage is open again; "no state yet" replaces the count); checks due within today plus two
    days (at most five); the targets with their free slots; the phrase block that is next, the latest lesson (open or
    closed by the session record) and the held blocks; the words due, answered today and whether the clock's round went
    out; the session with its plan, the lapse clause and the item's own line; the note and the line for a later
    reply that carried none; one line for each unread source. It lists candidates in the files' order and decides
    nothing. One test renders the worst case under 6,000 characters.
  - **Where it goes.** Smart renders it once (`state_header`, `state_lines`) and ends the learner's message with it
    (`keyed_header`) directly before the placed cards, even when no card is placed. The same lines ride the trace
    (`PlaybookTrace.learning_state`) to every ranker call as the `LEARNING STATE` section after `CODE SIGNALS`, and
    ROLE names it in one sentence (`role_text(with_learning_state=)`). A Learning run with no state (no words ledger)
    gets the note as the ordinary hint part instead. With no state block, or a map named unread, the type's text sends the
    bot to `learner_record`'s `course` before it chooses; `course` also prints the level the project's mode corrects up to
    (`WorkspaceService` `stage_level`, `ProjectRegistryGuard.stage_level`). The type's `SKILL.md` carries what the block is, that it is fresh
    and outranks `state_snapshot`, that quoted values are data, how to read the note, and the session and lapse rules.
- **The tutor binding.** The voice tutor (Lelik, `VoiceMode.TUTOR`) is bound to one Learning project at a time: the
  pointer is one field on the user's record (`UserProfile.tutor_project`; the bind's outcome is the host's neutral
  `voice_binding.VoiceBinding`, which Learning names `TutorBinding`), so two bindings are
  impossible by construction. `TutorBindingService.bind` (called through `learner_record`'s `bind_tutor`, which Smart
  wires only in a run with the owner present: `SmartResponseAgent._tutor_bind`) replaces a previous binding in one
  transaction and the tool answers which project lost it; closing the bound project clears the pointer
  (`ProjectCommandService`). `TutorCallService.call_context` adds to a call's session config the block drawn by code
  (`tutor_call_block`: the profile with `how_to_talk` (capped at 400 characters), the project's mode;
  `must_say_today`, the say words due today, at most three (`MUST_SAY_CAP`), the longest due first, each with its id
  and its `meaning` from `words.md` (the rest stay due for the round in chat; an empty list means nothing is due);
  `new_phrases`, the latest chat lesson's phrases (`topic_map.latest_lesson`, at most three); `practise_today`, the say
  words whose result for today is already recorded (`practise_words`: today's fails first, then by id, at most a
  round); and `topics`, the names of the topics with a block neither held nor dropped (at most eight). A phrase is in
  one list only, must_say_today before new_phrases before practise_today (`lesson_lists`), and the three lists
  together hold at most three phrases (`CALL_PHRASES_CAP`), filled in that order, so a call works on one small set
  and the lesson role keeps it to one scene; the practice lists carry
  no id, since the call's review never scores them); a failure is logged and the call goes on without it. A tutor
  call with the block is a lesson: `VoiceCallSetupService.prepare` asks `LelikAgent.session_config(lesson=True)`, which
  builds the provider's `lesson_profile` (`VoiceProviderProfile`; on xAI `lelik_xai_lesson`, `lelik_xai_tutor` with
  Lelik's lesson role `VOICE_PERSONA_LESSON_ES` in the persona slot), and the role states how the lesson runs and how
  a word is judged; an unbound tutor call keeps `lelik_xai_tutor`. Only xAI has the tutor and lesson profiles (OpenAI
  refuses the tutor mode). `prepare` also writes the call's opening (`tutor_lesson_opening.LessonOpening`: slug, ids,
  words) on the call's call-kind record (`OPENING_FIELD`, `tutor_opening`); an unbound tutor call has none. The host
  carries it as the neutral `call_opening.CallOpening` (it never reads inside it), so `call_text_file` names no Learning
  module. A lesson
  declares `send_call_to_project` in place of `send_to_chat` (`LelikAgent._tool_declarations`): the lesson reaches the
  project only as the call's own text, never as a retelling posted to the chat; an unbound tutor call keeps
  `send_to_chat`. No summary is made when a tutor call ends. A lesson also carries `learnt_phrases`
  (`domain/voice_learnt_phrases.py`): `prepare` appends its declaration to the session's tools together with its data,
  the learnt list (`TutorCallContext.learnt`, config field `tutor_learnt`: every word not dropped with at least one
  result and not on the call's must_say_today (the call is judged on those, so the tool never hands one to Lelik), with
  its meaning, its block's topic (texts cut to 80 characters), its added and last-result days, step, lapses and whether
  its last result failed, the weakest first, at most 300), so a call has the tool exactly when it has the list; an
  unbound call has neither, and its ticket is unchanged. The ticket carries the list in both shapes
  (COACHING_PLATFORM_RFC §6.6): the older keys (the declaration in `tools`, the list under `tutor_learnt`) for a relay a
  release behind, and the neutral call-local tool under `call_local_tools` (`learnt_phrases_tool`, a `serve_list` of
  `domain/call_local_tool.py`: the declaration, the items in serving order, a `folded` filter on `topic`, a `days_back`
  filter on `days`, the cap and every answer text). The relay reads `call_local_tools` alone when it is there and the
  older keys otherwise (`call_local_tool_legacy`, a frozen copy of what those keys meant, pinned to Learning's originals
  by a test, gone once no main service writes them); it imports no Learning module. The relay answers the tool itself,
  at once and without a round trip (`VoiceSessionService._answer_list`, `call_local_tool.serve`, beside
  `send_call_to_project`): at most twelve phrases, the weakest first,
  filtered by `topic` (any area the project names, not only the open ones in `topics`) and `days` (first learnt, that
  is added, within that many days of the call's day), each phrase given once per call so asking again brings the next
  ones; a `Tool note:` for each empty case (nothing learnt; an area no phrase is in, naming the areas the list holds;
  a time no phrase was first learnt in; everything already given); it records nothing and logs only counts.
- **The call sent to the project.** A tutor call bound to a project is kept in the owner inbox as a `lesson_call` item
  (`decisions/lesson_calls_in_owner_inbox.md`, `domain/lesson_call`, `services/lesson_call_item_type.py`) and sent to
  its project only on the owner's press, by one path, `OwnerInboxService.send_one`, from three places: Lelik's flag
  during the call, the call page's button after it, and the Cabinet Inbox tab's Send. The call's text is the server's
  own record, the turns the relay reported at the call's end, never the page's lines. At every tutor call's end report
  (`/voice/submit-transcript`, after the one-call marker is released) `TutorCallHandoff.call_ended`
  (`services/tutor_call_handoff_service.py`, run shielded from the handler) gets the relay's `call_id` (the ticket),
  the call-kind record and the turns. A call with no text, or one that opened unbound, is not kept; a bound one records
  the learner's day (above) and is received as `{turns, opening, started, duration_s}` (the start and length are the
  first turn's start to the last turn's end) under `source_id` `voice_ticket_keys.lesson_call_source` (a keyed digest
  of the ticket, so a redelivered report is the same item); a call over `MAX_CALL_TEXT_BODY_BYTES` is refused
  (`LessonCallTooLarge`, alerted by its class). The type is press-only (`InboxInvariants.press_only`): on demand and
  no level can put it on a clock, no run, no Process now, no tick retry; every open item is dropped silently a week
  after the call (`pending_keep`), a sent one a day after its send. Its prepare writes the Cabinet card's title with the
  tutor summarizer (`CallTextFileService.call_title`) after receipt; the title never enters the file and a send never
  waits for it. When the learner asked Lelik (`send_call_to_project`; the relay marks the call and its report carries
  `send_to_project: true`), the item is sent at once from the report, with no model call. The page's button posts
  `/api/voice/call-text/file` with `target: project` and the page's `call_id` (a tutor call only; any entries in the
  body are not read, `call_text_file.parse_call_text_request`): the page's hangup wrote, while the ticket was known,
  which kept call that `call_id` is (`TutorCallHandoff.page_call_ended`, a week under
  `voice_ticket_keys.lesson_call_page_key`), and `requested` sends that call, never another one: it presses `send_one`
  again while the item is not there yet, up to 20 s (the report lands seconds after the page's bye). A body that names
  no call of the user's is 409 `no_call`; a call that opened unbound is 409 `no_project` at once; another send of the
  user's calls going is 409 `busy`; a call already sent answers 200 with nothing sent again. The Cabinet's Send is
  `POST /api/user/inbox/<item_id>/send` (`docs/05_building_blocks/owner_inbox/README.md`). `send_one` reads the user
  fresh (a locked account is refused), takes the type's run lock (five minutes for a single send), prepares a received
  item in place, and hands the one item to the type, which builds the request from the turns
  (`call_text_file.entries_from_turns`: one exchange per turn, cut with `…` when the turn's `finish_reason` is
  `interrupted`, a turn with neither text left out) with the opening and the start on `CallTextRequest.opening` /
  `started`; `CallTextFileService` asks no model: it renders the call verbatim (`call_text_markdown`) under the fixed
  UI-language title `TUTOR_CALL_FILE_TITLE` with the call's own start time, names it
  `call-<start minute>-<digest of the entries>.md` (`call_project_filename`) and hands it to
  `TutorCallService.send_call` (Learning's `call_file_source.CallFileSource`, the protocol the call file service is
  typed by; the voice routes are typed by `call_handoff.CallHandoff`, which `TutorCallHandoff` implements). That sends to the project the call opened with (`opening.slug`), never the binding of
  the moment: no opening, or that project closed, missing or without a channel, is `no_project`. The opening's list is
  appended as the file's last part (`with_must_say`: `**must_say_today at the call's start**`, one `- <id>: "<word>"`
  line per word, `(none)` when nothing was due). The file is kept first as `projects/<slug>/calls/<name>`
  (`WorkspaceService.write_background`, origin `tutor_call`): the call's own file already there (`REUSED`) means it was
  sent, and nothing is posted or reviewed again. Then it is uploaded in the project's channel (`notify_file_bytes`;
  nothing posted is 502 `failed`, and the kept file is taken back, `WorkspaceService.delete_background`, so the next
  press posts it; a file that cannot be taken back is alerted), and one `tutor_call_review` worker task is queued
  (`docs/07_deployment/SCHEDULERS.md`; dedup key `<user>:<path>`). Each place answers in seconds: the wait, the write,
  the upload and the enqueue run shielded from a disconnecting page or relay, so a cut never leaves a kept call unposted
  or a posted one unreviewed; the review, which takes minutes, never runs in a route (Cloud Run throttles the CPU once a
  response is sent). A file that could not be kept (the write raised, or the name holds another file) is still posted,
  then alerted with no review; a review not queued after the post is alerted; the send still counts as done. `TutorCallReviewTask` reads the kept file and starts the project's own run
  through `notify` (`origin_detail` `tutor_call`, kind `EXTERNAL_TASK`: a reminder may end silent and this run answers
  the learner who asked for it; the account from the fresh profile; nothing for a locked user or a project closed
  since the press), the file's whole text as the `TurnEvent` lines and a header that names the `lang-call-review`
  skill and the kept file and explains the list part (`tutor_call_review_texts`). The skill scores only the listed
  words: a word passes only when the learner said it before Lelik said it, its start or a recast of it anywhere in
  the call (the closing re-ask is practice); no list, or `(none)`, records no word results. It adds, by the tutor's
  rule and without asking, at most three phrases not in `words.md` that the learner reached for and lacked in the call
  (Lelik gave them or recast their attempt into them) and that fit a topic block or a coming situation; such a word gets
  `origin` `call` from the run (`word_origin_for`), so it never opens, joins or caps a chat lesson. Where Lelik asked for
  a word again or corrected a sound, the journal entry names the word and the sound, with no score. The run records the
  call's results in one `learner_record` `records` batch, dated by the call's day: the task reads it from the kept
  file's name (`call_project_file_day`, the learner's zone) and hands it to `notify(record_day=)`, which puts it in
  the run context (`project_turn_keys.RECORD_DAY_KEY`, general; `tutor_call_review_texts` re-exports it), and Smart dates the run's record writes by it; a name without a day leaves the
  run's own day. Nothing on this path writes `words.md` but that run.
- **Skills of the type.** A system skill carrying `project_types` in its frontmatter (`utils/skill_md`) is listed
  only in a run of a project of those types (`SkillService.list_skills(project_type=)`, the system skill loader keeps
  the field); the Learning method skills use it (`lang-word-review`, `lang-word-leech`, `lang-call-review`,
  `lang-placement`: the start assessment, which keeps what has no record yet in journal rows, `lang-lesson`,
  `lang-comeback`, `lang-local-contacts`, `lang-writing-feedback`). Every `lang-*` name a Learning card
  (an `only` mode list naming a Learning stage), a text of the type's package or a Learning skill gives must be a system
  skill scoped to `learning` (`test_every_skill_a_learning_text_names_is_a_system_skill_scoped_to_learning`).
- **Cards raised by the learner's words.** Ranked owner-message cards of the type (`_by_owner-message_for_learning`):
  `lesson-overload`, `language-switched`, `contact-avoided`, `method-change-asked`, `topic-asked` (the learner asks
  for an area of life: its blocks go to `topics.md`, the map is shown, the first block's lesson starts). A change of
  how the learner is corrected is recorded in the profile's `how_to_talk` and a journal row; the type keeps no separate
  history of method changes.
- **The lesson card** (owner 2026-12-17; `decisions/learning_lesson_mode.md`). While the project's open session is a
  lesson, every Learning owner run (never the clock's, a reminder's, the call review's or another background run)
  carries one unranked `lesson_open` event, placed in full like the other events: `events/lesson-open_for_learning.md`
  (load `lang-lesson`, answer, bring back the next step from the phrases not tried in this lesson, which the
  conversation shows; no second lesson; close with `send_sheet` scope lesson). It is Learning's entry of
  `MOMENT_EVENT_OVERRIDES` with no general entry; static, no facts line: the model reads the lesson with `topic_map`.
  There is no lapsed card: a lapse after a pause is the general lapse rule of `lang-lesson` (answer the learner's
  message, one recall question, continue). Nothing about the lesson is stored beyond the session record:
  - **open**: `LearningRunStart.lesson_open` is True when the run-start read holds a session of kind `lesson`, False
    when it holds none or another kind, None when the record was not read (no card on a guess);
  - the pilot's `pause_reader` (`project_lesson_pause_reader`, `lesson_pause`) is read for the state block's lapse
    clause, on the learner's own turn only (below);
  - the card is a turn-local part after the owner's words (`end_last_user_message(wrap_system(...))`), never stored
    with the turn, so a card on every turn does not grow the session or bring the size fold sooner.
- **Its own event texts** (§ 13, typed events). The project-manager texts of a new project, an owner's return and a
  fold push a Brief, dated waits, chase days and "the team"; a Learning run gets instead
  `events/project-opened_for_learning.md` (opens the start assessment, loads `lang-placement`),
  `moments/back-after-pause_by_owner-message_for_learning.md` for the owner's return, after 7 silent learner days
  (counted from the last owner turn or call, § 16 "The silence ladder") instead of 14 days since the last owner turn,
  and `events/after-fold_for_learning.md` (continuity from the state's Next step; an open lesson is left to the
  lesson card). The worker-result,
  specialist-answer and many-items events keep the general text.
- **The project block of a Learning project.** The generation-0 line names "the first session in project_skill" only
  when the skill text has a `## The first session` heading (`project_prompt._first_session_line`; Learning's has none).
  Under the pilot the turn note's header says the procedure is project_skill alone, without the clause on module
  procedures quoted since (`project_turn_note_header(type_text_only=)`, Smart passes it when it holds the pilot: the
  pilot's block never composes a module's text).

### 17. The coaching host seam (COACHING_PLATFORM_RFC §5.7)

The host knows the coaching kernel only through `src/domain/coaching_hooks.py` (wall rule 6: outside composition, the
kernel, the types and the tests, no file imports anything else of the kernel). Each hook is a callable injected alone
into the one host service that calls it, with a no-op default that answers as the host did before. Two hooks have a
host call site today:

| # | Hook | Host | Today |
|---|---|---|---|
| 3 | `read_roots() -> (ReadRoot(folder, tree), ...)` | `WorkspaceService(read_roots=)`, in place of `playbook` | the pilot's `playbook/` root (§ 13), added by `with_playbook`; the kernel adds `client/` with its pages |
| 4 | `reminder_fire(note, now) -> GateAnswer` (`run` · `hold`) | `ExecuteReminderTask(reminder_fire=)`, a project's reminder only (Flow 1 step 7) | the default runs every fire |

No composition passes a kernel answer yet: both hosts take the domain default, so a host built without the kernel
behaves as before. Hooks 1 and 2 (Smart), 5 (project lifecycle) and 6 (the voice call setup) join the module with the
PR that gives each its call site.

**The template flags and the host's refusals** (generic: no type is named in the host). No shipped template sets any of
them yet, so nothing changes for a live project; each flag is read on the path below.

| Flag (in `template.yaml`) | Parsed onto | Read by |
|---|---|---|
| `coaching: true` (the pack) | `TypePack.coaching` | `compose_child_template` refuses the type as a subproject's (a `TemplateError`, so a proposal opening such a part is rejected), as `REFUSED_MODULES` refuses a module; `ProjectPackages.coaching_refusal`, below; the skill filter's coaching class, below |
| `mode_owner: coaching` (the pack; only with `coaching: true`) | `TypePack.mode_owner` | `ProjectPackages.mode_refusal`: `$project mode` (`PROJECT_MODE_REFUSED`), the specialist's mode proposal (`propose_mode`, `ProjectDraftRejected`) and its save refuse to change the mode; creation still sets the first entry |
| `writer: tool` (a registry with fields) | `LedgerFile.writer` (`tool_written`), kept through composition by `ledger_mapping` | `WorkspaceService._refuse_tool_registry`: create, str_replace and insert on the registry are refused in every run, whatever record tools the run declares (`project_catalogue_texts.tool_registry_write_refused`); the fold and the record tools are not text writes and keep their rules |

- **Registered or refused.** `ProjectPackages.registered_coaching_types` is the set composition puts on the packages
  (`project_setup.REGISTERED_COACHING_TYPES`, empty until the first type registers). A project of a coaching type
  outside it is refused at creation (`_create_project`: `PROJECT_CREATE_REFUSED`, for the command and for a proposal's
  save alike) and at reopen (`bind_here(reopen=True)`: `PROJECT_REOPEN_REFUSED`, the project stays closed and unbound),
  before anything is written and with no store read.
- **The coaching class.** A system skill's `project_types` may name `coaching` (`project_template.COACHING_CLASS`;
  `Skill` accepts it beside the type values): `SkillService.list_skills` lists it in a run of any type whose pack says
  `coaching: true` (`coaching_types`, from the packages through `ProjectRegistryGuard.coaching_types` in the service
  container), and nowhere else.
- **Not built here.** `status_owner: coaching` (the Passport's `status:` line kept by the programme, the fold carrying
  it through) and the coaching class in the moment filters wait for an owner ruling on their shape
  (COACHING_PLATFORM_RFC §13.1, P4 row): a template that sets `status_owner` today fails startup as an unknown key.

## Invariants and traps

- **One prefix per generation, whatever runs the request** (RFC §5.3,
  `decisions/project_prefix_frozen_per_generation.md`). Every Smart run on a project session (an owner turn, a late
  answer, a project reminder, an external-task delivery, a draft event, a daily email review in a workroom, a
  learning clock round, a tutor call's review) sends the generation's stored prefix (§ 3); the fold and the keep-alive re-send the owner
  turn's frame, which is that prefix;
  every stored turn is re-sent as its run sent it (`text_parts`, `sent_text`, `message_at`, in `history_order`, § 2).
  Equal across processes and instants: nothing in the prefix is drawn at random (the block's nonce is derived, § 3;
  a test bans `secrets`, `uuid4` and `random` in the prefix module) or read from the clock (the time is turn-local).
  The project-mode tool list has no gate on the run type (owner-only tools are declared and refused at execution:
  Smart map, project mode, step 5). **The run-kind registry** `tests/unit/test_project_run_kinds.py` lists every site
  through which a request or a turn reaches a project session (a `notify` call, a write of `HISTORY_SESSION_ID_KEY`,
  a caller of a project turn writer, a frame reader) with its kind and whether it shares the prefix; an unclassified
  site fails. A new Smart run kind also gets a builder in `tests/unit/agents/core/test_smart_project_prefix.py`,
  which compares every Smart run kind at the SDK boundary (Claude, OpenAI), across two processes, across account
  drift and across midnight and DST. The main chat is pinned apart: `test_smart_main_chat_golden.py`.
- **The history is the next turn's cache prefix up to the previous owner message** (RFC §5.3, delta 2026-12-03). The
  owner's own words lead the last user message and are what the store keeps; the anchor and the notes are
  `MessagePart.turn_local` parts after them, never stored (the flag is excluded from every dump). The stored owner turn
  carries the live stamp's instant (`message_at`, rounded as `local_moment` rounds): a turn stamped with its store
  time renders another minute in about a third of turns and the next turn writes the whole history again. A message
  sent in several parts (a geo note, the text, each attachment's label, an alert) is stored as those parts
  (`text_parts`, `domain/project.py::owner_words`; `text` is their joined form for every other reader) and re-sent with
  the same boundaries: joined into one text it differs from the live blocks and breaks the cache one message early. The
  adapters key the cache on the mark: Claude puts a breakpoint on the own words, OpenAI sends the own words as their
  own item with an explicit breakpoint and the previous user item with one too (`src/adapters/CLAUDE.md`). Anything
  new added to a project turn's last user message goes after the own words and is marked turn-local. Turn-local
  today: the anchor, the turn note (the blueprint tail, the project skill's pointer, the tool-result-choice note; no
  reminders and no query facts, Smart drops them in project mode), a run's TurnEvent part,
  `email_for_triage` (a static block in the main chat), the inbox items, the running-jobs and tool-result-choice
  notes, a background run's live alert when its own words are the history form, and every note the delegation
  engine joins to a message that already holds a turn-local part (the chat-since and wrap-up notes) or, in a project
  request, to a tool-results message (the wrap-up and pilot notes; what arrived meanwhile is marked outside text). On a
  GPT-6.2+ model these go to `instructions`, outside text excepted (§ 2 "Native turn history"). The cache
  keep-alive (§ 10) re-sends this prefix from the frame and the store: a change to how Smart renders the project history
  must reach `ProjectKeepaliveAgent._messages` too, or every ping misses (the byte-for-byte test,
  `tests/unit/agents/test_project_keepalive_agent.py`, fails first). The three renderings share
  `generation_history` (the generation's note, then the turns); the long-turn service's "what arrived meanwhile" read
  uses `turns_to_history` alone, since the note did not arrive during a turn.
- **A keep-alive ping's thinking setting is the turn's.** On Claude a change of thinking or effort invalidates the
  cached messages, so a one-token `max_tokens` is what saves the output, never a lower effort; the same holds for OpenAI's
  reasoning effort, kept equal although its effect on the prefix is not documented.
- **Two session ids.** `session_id` stays `{user}:{channel}` (a dozen consumers parse the channel out of it); the
  project history is `history_session_id`. Never put a `project:` id into `session_id`.
- **The project session belongs to the binding's creator**, never to the sender. A member turn is not owner activity.
- **No consolidation from a project channel.** No window, no overflow, never the last-active channel;
  `propose_memory_facts` is not offered in project mode.
- **A project's folder** is gated in the same place (§ 12 item 9): written only by that project's own runs, read by
  every run of no project; a project's run reads and writes nothing outside its own folder. A run's project is
  code-set from its context, never a model's word.
- **Owner-only and fold-owned files** are enforced in one place, `src/domain/workspace.py::parse_workspace_path`:
  `rules.md` is refused for every write (model and background) except the owner's save
  (`parse_workspace_path(by_owner=True)`, called only by `replace_owner_file`, called only by `ProjectTextService`;
  an AST test holds both); `state.md`, `log.md` and every file under `archive/`
  are refused for every model command (`is_fold_owned_path`), each with a `Tool note:` saying why. Only the fold writes
  `state.md` (the create copies the skeleton, a module attach inserts empty sections; the owner's Brief save replaces
  only the owner-only section, § 7) and appends to `log.md`; the
  archive is written once per part (`decisions/project_owner_only_files.md`).
- **The pinned execution covers Smart only, and not the Quick fallback.** Owner turns and every background run delivered
  into a workroom (a project's own reminder, an external-task delivery, a deep-research notice: `notify` sets
  `project_execution` whenever it routes a run into a project session, reading the project record fresh) reach Smart on
  the project's setting with the long cache lifetime, so a project's budget follows its pinned model. The owner's main Smart model pin never applies there (`apply_model_pin=False`): the project's provider and tier decide the model. An unreadable project
  record on a delivery returns `project_read_failed` and the turn never starts. The ordinary Quick fallback of a failed
  project turn runs on Quick's own model and over the project history cut to Quick's window (owner decision: left as is);
  only an unreadable project record stops the fallback too (Flow 1, step 3).
- **The request frame must not leave the system:** it holds a generation key inside one JSON string that the export's
  secret stripping cannot reach (`FirestoreProjectStore.save_request_frame`), so the export leaves it out, with the pending
  fold. Neither frame outlives a closed project: the close (`archive_project`) deletes the prefix, which no request
  reads after it; the owner frame stays for the closing fold, which re-sends it, and that fold's cut deletes it
  (`commit_cut` of a `closing` fold). A reopened project builds both again.
- **The record's `pending_fold_id` blocks a module attach or detach, and a close**: the fold re-applies its stored
  output over `state.md`, computed against the modules it read; a close waits for it so that the last fold sees the
  whole session.
- **A catalogue kind's prefix is resolved at every composition**, never stored on the record (`_prefix`: the given
  `prefix`, else the pack's fixed one, else the kind's first two letters). Removing a kind from a pack's `catalogues`
  would renumber the ids of every project that has it: move it to `retired_catalogues` instead.
- **The mode history is append-only and a mode change is not a generation.** Nothing overwrites or removes an entry
  (`append_mode` only adds; the generation field records when, it does not move the session); reopening is for a type
  change only. Creation of a goal or an area without a mode is refused in one place (`mode_problem`). The `[mode]` log
  line is code's (`modes_logged` / `modes_through`), and carries no draft code, since the owner may be quoted the line.
- **A closed project takes only its closing fold's output** (`save_pending_fold` checks `archived` against
  `PendingFold.closing` inside its transaction): `archive_project` and a fold's store are serialised on the record.
- **A detached module's sections are dropped by heading** (`dropped_headings`): a heading the type's own template also
  holds (a goal's Due) is never dropped.
- **A Learning project's schedule is code's** (§ 16). No tool parameter, fold output or owner edit sets a word's
  `step`, `due`, `recheck`, `lapses`, `history` or `origin`, and no one writes a block's status (only its `plan`); a code
  signal is worked out from the files on every run and stored nowhere; the tutor call never writes
  `words.md`: a call the learner sends to the project is reviewed by the project's own run.
- **Composite indexes: none.** `list_projects` and `primary_users_of` are single-field equalities; everything else is
  a document read or a transaction.
- **A subproject is never a `Project`; depth 2 by construction** (`Subproject` has no children field, `extra="forbid"`).
  Nothing that lists or runs projects meets a child.
- **Child ids are never reused** (one past the highest ever on the record, closed children count), and **item ids are
  one space per family**: an id leads at most one line across the parent's state and every child file; `next_free_ids`
  counts every contour and the log, and an id a moved item left is never handed out again.
- **Code moves items, at the fold; the press only records** (§ 15). No model writes a child file (`workspace` refuses
  `subprojects/*.md` like `state.md`), and no press writes one either.
- **Not built:** `$project model` as a command (the model is switched by the specialist's proposal, § 8; Smart reads
  the record's setting every turn and nothing defers a change to the cut), the Work and Case types, the last-resort mechanical cut, deletion of
  a project's data (records, turns, the `turn_ids` markers, which outlive their turns on purpose), including a closed
  project's (archive cleanup).
## Settings and knobs

All optional, read with `os.getenv`, no deploy key; values and defaults in `docs/07_deployment/README.md` § Standing
levers.
- `PROJECT_FOLD_IDLE_S`, `PROJECT_FOLD_CEILING_TOKENS`: read once when the graph is built
  (`src/composition/project_setup.py::fold_knob`) and passed into `ProjectFoldScheduler`. `PROJECT_FOLD_IDLE_S` unset
  (the default), the idle fold's delay follows the cache schedule (§ 10, point 2); set, it overrides it.
- `PROJECT_CACHE_KEEPALIVE`: read at every call (`src/infrastructure/project_flags.py::cache_keepalive_enabled`); on
  unless `0`/`false`/`no`/`off`. Off, no owner turn schedules a ping and a ping already queued sends nothing.
- `PROJECT_PLAYBOOK_PILOT`: read once when the graph is built (`src/infrastructure/project_flags.py::playbook_pilot_enabled`,
  `src/composition/playbook_pilot_setup.py`); off unless `1`/`true`/`yes`/`on`; global for the service (§ 13). Deployed from
  `_PROJECT_PLAYBOOK_PILOT` (default `1`; deploy-only key `PROJECT_PLAYBOOK_PILOT_DEV`); a change needs a new revision.
- `PROJECT_PLAYBOOK_RANKING`: read once when the graph is built (`project_flags.playbook_ranking_enabled`, same setup
  module); off unless `1`/`true`/`yes`/`on`; only meaningful with the pilot on; needs the Gemini key (§ 13, ranked mode).
  Deployed from `_PROJECT_PLAYBOOK_RANKING` (default `1`; deploy-only key `PROJECT_PLAYBOOK_RANKING_DEV`, `0` rolls back to the selector); a change needs a
  new revision.
- `OWNER_RETURN_GAP_DAYS` (default 14), `MANY_ITEMS_MIN` (default 5): read on every project run
  (`src/infrastructure/playbook_pilot.py::_knob`); not a positive integer is the default (§ 13, run-start events). The
  gap knob sets the default only: a type's own gap (Learning, 7 days) is a constant.
- The cache lifetime class `long` of a project execution is not a knob (`decisions/prompt_cache_lifetime_class.md`).

## Where to start reading

- `src/domain/project.py` — the record, the session state, the pending fold, the frame, `turns_to_history`.
- `src/adapters/firestore_project_store.py::FirestoreProjectStore` — storage, seq allocation, the cut.
- `src/handlers/conversation_handler.py::ConversationHandler._resolve_session_mode` — where a channel becomes a workroom.
- `src/services/project_prompt_service.py::ProjectPromptService` — the project block and the key.
- `src/agents/project_fold_agent.py::ProjectFoldAgent` and `src/services/project_fold_task.py::ProjectFoldTask` — the fold.
- `src/agents/project_keepalive_agent.py::ProjectKeepaliveAgent` and `src/services/project_keepalive_task.py` — the cache
  keep-alive.
- `src/services/project_command_service.py::ProjectCommandService` — `$project`.
- `src/infrastructure/playbook_pilot.py::PlaybookPilot` and `src/composition/playbook_pilot_setup.py` — the playbook pilot.
- `src/services/chain_ranking_service.py::ChainRankingService` and `src/domain/run_start_pieces.py` — the ranked mode's run-start and in-run ranking.
- `src/domain/project_awaiting_answers.py`, `src/services/project_awaiting_answers_service.py`,
  `src/adapters/firestore_project_awaiting_answers.py` and `src/infrastructure/project_awaiting_answers_tools.py` — the
  awaiting-answers list.
- `src/domain/project_spend.py` and `src/agents/base_agent.py::BaseAgent._flush_billing` — what a project costs.
- `src/domain/project_composition.py::compose_template` — types and modules into a template.
- `src/domain/word_schedule.py`, `src/domain/learning_silence.py`, `src/services/learning_clock_service.py` and `src/services/tutor_call_service.py` — the
  Learning type's word clock, daily round and tutor call.
