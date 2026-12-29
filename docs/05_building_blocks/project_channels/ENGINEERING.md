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
  src/domain/project_policy.py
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
  src/domain/project_fold_pass.py
  src/services/project_fold_passes.py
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
  src/domain/code_signal.py
  src/domain/voice_binding.py
  src/domain/answer_field.py
  src/domain/coaching_hooks.py
  src/domain/call_opening.py
  src/domain/call_file_source.py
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
(`TurnNote`: the three parts of the latest reply's answer object, `NOTE_KEYS`, each cut to `NOTE_PART_MAX_CHARS` between words, with
`run_started_at` and `missed_at`) is written only in the reply's own append transaction (`append_turn(..., note,
run_started_at)`, `note_after_reply`): a later-started run's note or miss is never replaced by an earlier run's, and a
reply without a note, or with one that does not validate, marks the stored one missed (`missed_at`: the latest miss);
an unanswered owner turn stored no reply and leaves the note as it is. The note never fails a turn and
never enters the turn's plain-text history (own words, `answer`); the native items of a turn (§ 2) hold the model's
answer as sent, the note in it, and so does the tool activity of a reply held back for a refused record. It names no
turn, so which turns a fold keeps stays the fold model's choice.
Every Smart project run asks for the three keys (`_PROJECT_RESPONSE_SCHEMA`; Claude gets them only from the token
`OUTPUT_FORMAT_JSON_PROJECT`, which both project profiles list in place of `OUTPUT_FORMAT_JSON`) and reads them out of
the one parsed answer object (`extract_note`). Smart scrubs each part with the turn's key and returns the `ReplyNote`
under `TURN_NOTE_METADATA_KEY` (absent when the reply held none; a project reply without a note logs one INFO line,
`[SmartResponseAgent] turn_note missed project=<slug> origin=<origin> provider=<p> model=<m>`). The handler (owner
turn, late long-turn answer, unanswered turn) and `UserNotificationService` (background run) pass the note and the run's
start mark, taken before the run, to `ProjectSessionService`. At the next run of any project the stored note is one keyed
turn-local hint part after the turn note
(`turn_note_render.render_turn_note`: the three parts quoted with `signal_value`, each line within
`NOTE_PART_MAX_CHARS`, a fourth line when a later reply carried none), never stored. A type whose hints stay in the talk
keeps every reply's note there too, beside that reply; the part is then left out when the talk already holds its note
(`note_stands_in`; below, "The hints that stay in the talk"). Only the owner's `$new` command
clears the note (`ProjectSessionService.clear_turn_note`, called by `_request_project_fold` before the fold is queued;
it also sets `session.note_cleared_at`, and a run that started before it writes no note after it); a fold keeps it,
a model switch's `new` fold included. A run that may end with no reply (a reminder, a programme's daily message) and does
keeps its note beside the record, in `notes/silent` (`note_after_silence`, `ProjectStorePort.keep_silent_note`): Smart hands it over
with the empty answer (a run made with `notify(post=False)`, a coaching programme's plan run, with any answer), no turn is stored, and the turn note stays, since the owner may still answer that reply. The next
runs get it as one more keyed turn-local part (`render_silent_note`), until a reply of a run that started later is stored
or the owner's `$new`. Decision: `decisions/project_turn_note.md`. A project type may add required keys
of its own beside the three (§ 17, the answer keys of a type).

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
   the frame was stored, `ProjectKeepaliveScheduler.after_turn` enqueues the first cache keep-alive ping (§ 10). A
   reply that is the fallback's is stored as an unanswered owner turn (the owner's message alone). A turn that passed
   the long-turn mark goes the same way: `_finish_long_turn` stores its answer through `_save_project_owner_turn`
   (`message_at`, frame, folds, keep-alive, the inbox take), and `LongTurnService.mark` writes no pair into a project
   session, so the owner's words are stored once. A long turn that failed, was cancelled or was lost stores the owner's
   words as his own turn, unanswered for `long_turn` (`_save_unanswered_long_turn`), never quoted inside a `late:`
   system note: a note is the system's voice, and the fold would not count the words as the owner's.
   The stored answer is the delivered text with what `_prepare_history_texts` adds to a chat's `full_text`, except what
   the turn's tool activity already holds word for word: a skill body as `use_skill`'s result
   (`skill.skill_contexts_missing_from`), a web specialist's report and an email attachment's label
   (`history_context_block.context_missing_from`). The prompt text sends the activity before the answer, so each is in
   the session once, for as long as its turn is; a native replay sends the tool results alone. The drive's lines, a mail
   search's list and a drive note's line are digests in words of their own and stay in the answer. A turn stored before
   this rule keeps its second copy until it leaves the session: a stored turn is never rewritten.
6. Background writers aimed at the channel (`UserNotificationService.notify`, `notify_document_link`) store a
   background turn through `ProjectSessionTarget` when the channel is the caller's workroom: `text` is the bare alert
   every reader reads, `sent_text` the user message as the run sent it (the `[System: …]` frame; for an alert whose
   history form differs, that form framed, with the live alert as a turn-local part after it) and `message_at` the
   run's stamp, which the history re-sends. The last-active fallback
   of `UserNotificationService.resolve_channel` skips any workroom, and a failed read of the primary or of the last
   active channel's binding posts nothing (fail closed: `is_workroom` raises on a read error).
   `UserNotificationService.post_to_workroom` posts a text a coach had written earlier (`coaching_kept_text`) with no run: the
   turn's user part is a system frame saying what the text is and when it was written, its answer the text as sent, so a
   reply to it has its subject. It answers what became of the post (`ProjectPost`), and never falls back to another channel.
7. A project's own reminder (`AgentNote.project_slug`, set by `NotesAgent` on create from the `about_this_project`
   flag in the owner's project turn, never by its model, never by an update) fires through
   `UserNotificationService.notify(project_slug=...)`: `ProjectSessionTarget.workroom` finds the bound channel at fire
   time (only while its binding still names the project), the run is pinned to the project's setting and stored as a
   background turn, and `holds` re-checks the channel just before the post (moved: the post goes to the primary, the
   turn stays in the project session). No workroom: the main channel, with a line in the alert saying why. A failed
   read runs nothing and retries. A post in the workroom opens with the owner's Slack mention (their `slack` platform
   identity), once also when the model wrote it itself at the head of the text, as it does after seeing its earlier posts open so (a mention of anybody else, or one further on, stays); the primary
   fallback and ordinary reminders carry none. In a workroom a change to another project's reminder is refused with a `Tool note:`;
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
  the channel). The answer is stored as sent, the turn note and a type's answer keys (§ 17) in it.
  The handler stores them as the owner turn's `native` (`NativeItems`: provider, model, items) in the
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

**The hints that stay in the talk** (`src/domain/turn_hints.py`; decision:
`decisions/hints_stay_in_the_talk.md`). Only for a project type that declares it (`TypeDescriptor.hints_stay`, § 17;
Learning does); any other project's requests, documents and reads are byte for byte as without it.
- *What.* All hints the run's request carried: the block's cards with their counted facts (`PlaybookTrace.kept_start`),
  the added lines (`kept_added`; alone they stand under `KEPT_ADDED_HEADING`)
  and the cards of every `guidance` field that did reach a result of the run (`kept_in_run`, matched by
  `project_tool_activity.guidance_fields`; one cut at the turn's budget reached none). `PlaybookPilot.turn_hints` writes
  them once, word for word, under `KEPT_HEADING`; Smart returns the text under `TURN_HINTS_METADATA_KEY`, and the
  handler (owner turn) and `UserNotificationService` (a background run) give it to the append of the turn.
- *The note of the reply* comes first in the same text (`turn_note_render.kept_note`: `KEPT_NOTE_HEADING` and three
  lines, the bytes the record's note gives too), with or without hints, with or without the pilot. So the bot sees what it
  meant by each reply of the talk, and so does the fold. The copy beside the current message goes when the talk holds that
  very text, and stands as in any project when it does not: after a fold, or for a turn stored without it. A turn replayed
  as native items (§ 2) holds the note once more, in the model's own answer, as in every project; that history is only
  sent to the model that wrote it, and only OpenAI's adapter writes one. Tests: `test_smart_notes_in_talk.py`.
- *Where.* A document of its own, `turn_hints/{seq:09d}`, written in the turn's transaction and deleted with the turn
  (`delete_turns(hints=True)`, which the fold passes for such a type alone, `FoldSideServices.hints_stay`).
  Never a field of the record or of the turn: `Project` and `ProjectTurn` refuse a field they do not know, so after a
  rollback an older revision would read no project of the owner. That revision never meets the document; one whose
  turn it folded away is left behind and never read, since a seq is not used twice. Hints that do not fit into one
  commit with the turn are left out with a warning, never the turn.
- *How it is shown.* `ProjectSessionService.load_session` puts each on its turn in memory (`ProjectTurn.hints`, in no
  dump), keyed with the generation's key, and `turns_to_history` appends it right after the turn's answer as a user-role
  message with `created_at` 0 (no time stamp). The history hygiene joins it to the user message that follows, so that
  message is: the hints of the turn above, the new words, this turn's turn-local parts. Code wrote it, so its part is
  marked `MessagePart.code_note` and `neutralize_history` leaves its key; look-alikes inside it are escaped
  when it is keyed. The bytes depend on the stored text and the generation's key alone, so an earlier turn is
  sent the same until the fold, and the cached prefix grows (`tests/unit/agents/core/test_smart_hints_in_talk.py`, on
  both wires). The fold and the keep-alive read through the same call; the ping ends at its turn's own words, so it
  sends all hints but that turn's.
- *Until the fold.* Only the generation's own turns show theirs, notes and hints. A turn the cut kept stands without them.
- *Who does not see them.* Every reader of the stored turns: the archive, the export, the ranker's history, the fold's
  `turns` block; the note of what arrived while a long turn ran leaves them out by their time stamp. Nothing of a
  project's session reaches consolidation.
- *Limits.* A run that ends silent and an owner turn without an answer keep neither; the selector mode keeps no hints. A failed
  read of the documents sends that one request without them (a warning, and a cache write), never fails the turn.

### 3. The project prompt

`ProjectPromptService.load` returns the current key, the setting and the project block
(`src/domain/project_prompt.py::render_project_block`): the procedure (the type's `SKILL.md`, then the common
`common/SKILL.md`, then each module's `AGENT.md`, from `project_skill_source`; a function of the loaded texts, so the
block is the same text on every rebuild), the owner's `rules.md`, and the generation's state snapshot in the untrusted
wrapper, then the newest part of `log.md` (`recent_log`, `recent_log_tail`: whole `## Session` blocks, newest kept, up to
`LOG_TAIL_MAX_CHARS` = 3000 characters; absent or empty log: no key). Between the rules and the snapshot stand the keys
the project's type gives from its records (hook 7, § 17: today a coaching programme's unit plan in force and its type's
own sections; none for any other project, whose block is byte for byte as without the hook, pinned by
`tests/unit/services/test_project_prompt_parts.py`). They are read when the block is built, like the files. A failed
read of the files raises; a failed hook does not: the block is built without its keys, is not held, and is marked
`incomplete`, so Smart passes `degraded` to `prefix_for`, which sends the generation's stored prefix or this one,
unstored, and the next turn asks again. What they show is named by
`PromptParts.holds`, which goes into the generation's prefix as `RequestFrame.block_holds`: the request's own frame, not
the process's block, says what the model was shown. The fold is the log's only writer and ends by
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

**The generation's prefix** (`decisions/project_prefix_frozen_per_generation.md`; a run on a setting of its own,
`decisions/course_call_review_on_openai.md`, stays outside it: it claims nothing). Smart builds the tools, the system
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
wrapped as outside content, and a turn-local block would break the stored prefix (version 2; version 3: the
coaching types a project prompt is built with, Learning first).
Known limit: two processes whose caches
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
   A type that keeps records of its own is asked what they hold now (hook 8, § 17): its text is the last block,
   `type_records`, absent for every other project, whose request is the same byte for byte; its `handoff` says how the
   Handoff section is stored. That is applied to every answer before the checks, so `state_max_chars` counts it, and to
   the output before it is stored, so a re-apply by any revision, one without the hook too, writes the same bytes and the
   pending fold gains no field. A hook that raises is logged as an ERROR and the fold runs without it
   (such a type is in `FoldSideServices.handoff_anew`: the owner is not told that its Handoff shrank)
   (`tests/unit/services/test_project_fold_task_records.py`).
   **A type may let the fold write to its records** (hook 9, § 17; `decisions/fold_writes_type_records.md`, `fold_puts_the_record_right.md`;
   `FoldSideServices.writes`, `.writes_at_fold`). Its hook 8 is told the folded turns (`FoldMoment.turns`,
   `project_fold_inputs.fold_turns`: a message with a line quoted from another is not told as typed), and the answer may carry the optional key `type_writes`, a list of flat objects
   `{turn, kind, quote, why, …}` (`project_fold.parse_type_writes`: the first 20, a quote of at most 300 characters, every
   other key the type's to read), or `{record, kind, why, …}` for one that names what is on record (the first 60; an item of another shape is dropped and logged, never an error of the fold). The items go
   to the hook after `log.md` and the awaiting-answers list and before the archive and the cut
   (`_Applier._write_records`), so a delivery that ends in between hands the same items over again, at the moment the fold
   was stored. A hook that raises or takes longer than 120 s (`TYPE_WRITES_TIMEOUT_S`) is logged; the cut follows and nothing is tried again.
   `FoldMoment.quiet` tells both hooks whether the owner has fallen silent, for a type that writes what only then may be written: at hook 8 the
   trigger is IDLE and the writing is on; at hook 9 it is read anew (`_still_quiet`: IDLE, no owner message since, no turn running).
   `PROJECT_FOLD_TYPE_WRITES=off` keeps the writing off and leaves the stored answer as it is; the request then says `quiet` false. In every
   other project the key leaves the answer before it is stored (`without_type_writes`), and the turns carry nothing new
   (`tests/unit/services/test_project_fold_task_writes.py`).
   **The passes** (`decisions/project_fold_passes.md`; `domain/project_fold_pass.py`, `services/project_fold_passes.py`). A session may be
   read for more than the fold's own answer while the cache holds it. After everything of that answer is written, and before the archive
   and the cut, `ProjectFoldPasses.run` takes the `FoldPass`es the type's policy names, in its order (`gardener.passes`, § 6). Each says what to ask (`requests`), how an answer is
   read (`read`; a ValueError has it asked again) and where it goes (`write`). A request is the frame's prefix, the history and one request-local
   message (`ProjectFoldAgent`, `pass_message`), on the frame's model and no other; those of one pass go out side by side, with the retries and the 80% rule of step 4.
   Requests and answers are stored with the pending fold (`folds/pending/requests/{pass}.{n}`), so a delivery after a crash asks only what is
   not settled, and `write` may be called again with the same answers. A pass never holds the cut: no answer, a step over 120 s
   (`PASS_STEP_TIMEOUT_S`) or under one call's time left is an ERROR of the log. Only a fold that is no longer the pending one ends the delivery.
   After the cut the type is told (hook 10, `FoldSideServices.after_cut`); one that raises or takes over 15 s (`AFTER_CUT_TIMEOUT_S`) is logged, and the turns are deleted. A project whose type has no pass asks nothing
   and stores nothing new (`tests/unit/services/test_project_fold_passes.py`, `tests/unit/agents/test_project_fold_agent_pass.py`).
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
   (`ProjectSessionState.restarted_since_owner_turn`; its reader, the Learning lesson's pause, was deleted with the
   Learning PoC's session, COACHING_PLATFORM_RFC §6.3 P5b1). Then the folded turns'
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
  difflib's letter-by-letter ratio over the joined keys; an exact window first; the first on a tie). A word with no
  letter or digit (a dash, an emoji) is copied but not counted; a ` · ` in a basis, copied or restated on an update,
  keeps one no-break space, so it never reads as the line's field separator. No threshold: the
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
  OpenAI; a type may have a setting of its own instead, `ProjectPackages.default_executions`, put there by composition
  from the coaching types' entries and empty while none is registered; a proposal's setting is its own, and the
  specialist's token starts it from the same default, the type's own from the catalogue); a move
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

**A type's policy** is the optional `policy:` of its `template.yaml` (`src/domain/project_policy.py`, `TypePack.policy`;
it is no part of the composed template): the rules of what runs how in the type's projects, asked for with
`ProjectPackages.policy(type)`. Its rule `first_try` names an execution setting for the first try of a background
work (`BackgroundWork`: `call_review`, `call_reading`, `plan_check`); a work not named, and every later try, runs on the
project's own setting. Chat turns and the fold are always on that setting, since they read the cached prefix. Learning
names the first two works. Its rule `gardener` says what the fold does beside its files: `passes` (names, in order; one the program has not stops the
start, `build_project_fold`) and `writes_records` (hook 9). Learning has `lesson_marks` and writes; Goal and Area write no policy
([`decisions/project_type_policy.md`](../../04_solution_strategy/decisions/project_type_policy.md)).

The procedure is written in two layers. `src/skills/projects/common/SKILL.md` (`ProjectPackages.common_text`; the
loader reads it, an unknown file beside it fails startup) holds what is the same in every type: the gates code keeps,
the owner's word for decisions, drafting the owner-only section, the project's files, modules, looking things up and the
batching rail, other people, requests beside the project, runs without the owner and the owner's rules. Each type's
`SKILL.md` holds what differs by type: the room, what is said back for the fold, the ways of working, the first and
later sessions. It comes first because it opens the room; a passage that reads differently by type stays in the type
file. `FOLD.md` has no common layer: the two types' fold texts share sentences only inside paragraphs that name
type-specific sections. Smart runs a project turn on its own prompt profile, `smart_project` (Smart map § Flows, 6); a type with a room of its
own (Learning) on `smart_course`, with or without the pilot (§ 17).

A third layer, `src/skills/projects/coaching/SKILL.md`, holds what every step of a coached programme shares
(COACHING_PLATFORM_RFC §5.5.6). It stands between the type's text and the common one, and under the pilot after the
type's text alone, only for a type that says `coaching: true` and is registered
(`ProjectPackages.registered_coaching_types`). None is yet, so every project's procedure is what it was without the
file.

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
appended by `SmartResponseAgent._with_turn_event` to the request only, never stored. A done create or bind of a project led by a
programme (`ProjectDraftEvent.programme`) gets a header of its own: the run is not the owner's, so the programme gives
it no step (it reads as a reminder, `KernelRunHooks`), and it is told to open the door in a sentence or two and to ask
nothing, because his first message starts the step and its questions. The owner has already read code's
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
  modules only, purpose from `SKILL.md`/`AGENT.md`, parameters from `module.yaml`; Work and Case are named as not built;
  in a project's channel the modules, here and in `propose_module_attach`, are those its type takes,
  `ProjectPackages.modules_for`, read from the `REFUSED_MODULES` that `compose` refuses by),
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
- **A coaching type in proposals** (`coaching: true`). Its programme opens with an acquaintance that asks the owner
  everything it needs, so nothing before it asks or guesses: the catalogue says that the proposal needs only the first
  field of the type's Brief (`programme_subject`, Learning's language), that what else he said goes in as said and the
  rest is `-`, and, for a type whose programme keeps the mode, that `mode` is left out. In code: a proposal whose first
  field is empty, or whose Brief has no line for it, is refused (`_unnamed_subject`; a value on the next line and bold
  marks around the name count); a given mode is dropped, and the project is created with none
  (`ProjectPackages.starting_mode_problem`; `$project <slug> <type>` too), which the programme's mirror sets later; the
  receipt adds that the acquaintance begins with his first message in the channel (`PROJECT_PROGRAMME_BEGINS_HERE`,
  `_THERE`).
- **A type's own model in proposals** (`ProjectManagementService._for_type`). The specialist's prompt calls the general
  default the owner's choice for all project work, so a proposal on it names no choice of his: a type with a setting of
  its own (`ProjectPackages.default_execution`) is proposed on that, unless the tool's `owner_named_model` is true and
  the setting is not the general default. When code changed the model, the specialist's reason is dropped (`model_reason`
  `""`), the owner is shown code's words for it and the tool's answer tells the specialist. The flag is the model's word:
  code cannot tell an owner who did name the general default for a course; he switches in its channel.
- **Modes in proposals.** `propose_new_project` takes `mode` (an enum of the built types' modes) and `mode_reason`,
  refused without them by the service for a type whose modes the owner keeps; the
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
  type's first status, binds as BIND does and adds `PROJECT_REOPENED` to the reply. A project of a coaching type keeps
  both days in its programme's record (`project_closed`, `COACHING_PLATFORM_RFC.md` §5.7 row 5).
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
that reads the prefix refreshes its lifetime, so after a turn the talk may go on from the keep-alive pings it while the
owner may still come back.

Which runs those are is one flag (`decisions/project_cache_follows_the_talk.md`): the owner's turn always, a background
run unless whoever starts it passes `notify(talk_follows=False)` (a call's review) or posts nothing (`post=False`, a plan
run). `project_execution_override` turns it into the lifetime of the run's cache writes (`project_cache_lifetime`: `long`
or `standard`); the fold and the plan checker ask for `standard` themselves. A `standard` request reads what a `long` one
wrote; on Claude a `long` request does not take over what a `standard` one wrote (OpenAI ignores the class).

1. The interval is the adapter's (`LLMPort.cache_keepalive_s(model, lifetime)`): Claude 3300 s for the `long`
   lifetime (one-hour entries), OpenAI 1500 s on the models with the 30-minute retention (`_deprecates_retention`),
   None elsewhere; each is the cache's lifetime less `PING_LEAD_S` (5 min), so the lifetime is read back from the
   interval (`cache_ttl_s`). Smart puts it on the run's request frame (`RequestFrame.keepalive_s`); a frame without one
   schedules no ping.
2. **One rule times the pings and the idle fold** (`src/domain/project_cache_schedule.py::project_cache_schedule`,
   from the owner turn, window W 2 h, margin M 10 min): the turn's read leaves the cache warm to its lifetime; while
   that falls before W − M (1 h 50), one more ping goes an interval after the last read and moves it to the ping's
   time plus the lifetime; the idle fold runs M before the last warm moment. Claude: one ping at 0:55, warm to 1:55,
   fold at 1:45. OpenAI: pings at 0:25, 0:50, 1:15, 1:40, warm to 2:10, fold at 2:00. Keep-alive off: no ping, the
   fold at 0:50 (Claude) or 0:20 (OpenAI). A turn without a stored frame or a provider without an interval: the fold
   at `DEFAULT_IDLE_S` (7500 s).
3. `ProjectKeepaliveScheduler` (the one enqueue site of `project_keepalive`) enqueues the first ping after the
   turn and its frame are stored (`after_turn`: the handler for an owner turn, `ProjectSessionTarget.keep_warm` for a
   background one, which starts no fold), and the next one after each ping that read the cache, at the same interval while the
   schedule holds one more (`KeepalivePing.has_next`) and it falls before the chain's deadline, the turn's time
   plus `CHAIN_SPAN` (2 h, a backstop). Task names: `KeepalivePing.dedup_key`.
4. `ProjectKeepaliveTask` checks the switch, the deadline, the user (fresh), the project (gone, closed, unbound), the
   generation, a later owner turn (stored or under way), a running long turn, then calls
   `ProjectKeepaliveAgent` once. Statuses and the log line: `docs/07_deployment/SCHEDULERS.md`.
5. `ProjectKeepaliveAgent` builds no prompt: it re-sends the stored frame (system, tools, schema, model, thinking
   effort, key) and the session's turns up to and including the frame's turn, rendered as Smart renders the
   history (`turns_to_history`, `_inject_timestamps`, `neutralize_history`, `sanitize_tool_history`), the answer of
   that turn left out and the turn anchor appended as a turn-local part when that turn sent one. Smart records that on
   the frame it leaves for the turn, the owner's or a background one (`RequestFrame.turn_anchor`, per turn and outside the prefix key; a frame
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
   `ProjectKeepaliveAgent` override it (the payload's slug, the context's user; `fold`, `keepalive`), as do the coaching
   one-call agents (`plan_check`, `talk_read`) and a request of a pass (the kind the pass names).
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
   `format_usd` (2 decimals, `<$0.01` under a cent) and the first day as ISO; a failed read leaves the line out. A
   project whose coaching plans were checked (kind `plan_check`, tagged by `CoachingPlanCheckerAgent`) gets
   `PROJECT_SPEND_CHECKS` instead, the same line with the checks added; no other project's text changes.
   `get_project` (`ProjectManagementService.project_view`) adds `render_project_spend`, in every place except a channel
   bound to nothing; it names the readings of sittings (kind `talk_read`) when there are any, and so does the `$project`
   status line (`PROJECT_SPEND_READS`, with checks `PROJECT_SPEND_CHECKS_READS`).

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
   folder (`// folder: projects/<slug>/ — this run's whole workspace…`; for a project whose type has a read-only root of
   its own the line names it beside the folder, `PromptParts.read_root`), and a project's reminder alert and its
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
    `OWNER_RETURN_GAP_DAYS` (default 14) days or more ago, the same for every type (Learning's own 7-day gap was
    deleted with its session, COACHING_PLATFORM_RFC §6.3 P5b1); a gap the run's start hands in outranks the knob
    (`owner_return_gap_days(..., return_gap_days=)`; no caller passes one yet: the coaching kernel's run start will,
    COACHING_PLATFORM_RFC §5.7). The mark is the record's
    `session.last_finished_owner_turn_started_at`: only an owner turn's append moves it and no cut resets it, so it spans
    generations and every existing project already carries it. No mark, or no read: no event.
  - `many_items` → `events/many-items.md`: the run takes in `MANY_ITEMS_MIN` (default 5) or more separate outside items
    at its start (`run_inputs.outside_item_count`: on the owner's turn the inbox items the turn shows, at most
    `SHOW_MAX` 8, plus each email of the `email_for_triage` batch; never the owner's message or a tool result).
  Both knobs are optional `os.getenv` reads on each run (unset or not a positive integer: the default, an invalid value
  logged). Without the stored-session read (the selector mode, or a failed read) the first two never fire.
- **Typed events.** An event may have a project type's own variant (`moment_index.MOMENT_EVENT_OVERRIDES`: an
  `events/<moment>_for_<type>.md` entry, a moment card, or no entry at all), placed instead of the general entries in a run of that type
  (`moment_index.event_paths`, at `begin` and in `result_guidance`; the pilot's `event_overrides`, passed by
  `install_playbook_pilot` in ranked mode, and checked against the tree at start like the general pointers). A type
  with a variant never gets the general entries; goal, area, work and case have none. `moment_tree` keeps an event
  restricted in mode only in a slice where it applies (the moment cut), and drops a general event from a slice whose
  every contour's type has its own variant of it. Learning alone has rows (§ 16, "The runs a course starts itself").
- **Events the run's start names.** Four events are not decided from `run_events`' facts: `comeback`, `pause_note`,
  `welcome_back` and `call_report` say what a coaching programme's own run was started for, and hook 1 names them
  (`RunStart.events` → `begin(events=)`, § 17). They have no general entry, so a type without a row of its own gets
  nothing. In a run without the owner, an event so named that has an entry of the run's type settles the start
  (`PlaybookTrace.start_settled`): that entry is certain and alone: no
  other event's text comes with it (a fold's included, which the run may also be the first after), and `rank_run_start`
  asks the ranker nothing.
- **Ranked mode (`PROJECT_PLAYBOOK_RANKING`, under the pilot; on by default in the deploy).** Off, everything above is unchanged: the
  selector and the `src/skills/playbook/` tree. On, `install_playbook_pilot` serves the moment tree
  `src/skills/playbook_moments/` instead (a missing Gemini key fails startup, never a silent fall back to the selector;
  no selector agent is built). The tree: `moments/` entries are ranked, `events/` entries are placed by code on the same
  events as above; a file is named `<moment>_by_<input>_for_<mode>.md` and its first line is `When:` (what the bot reads), optionally followed by `Rank:` (a moment card only: the longer
  condition the ranker reads in its place, `Moment.ranked_when`; the served tree drops it, `bot_text`, so the bot never
  sees it) and by `List:` (Learning's own cards, § 16: one of `moment_playbook.MOMENT_LISTS`, `Moment.card_list`; dropped the
  same way, as are its `Title:` and `Added:` lines, and any other word refuses the tree); `index.md` is
  generated (`src/domain/moment_index.py`), the loader is `src/adapters/filesystem_moment_playbook_loader.py`.
  Content: 64 moments for goal and area projects (the owner's research-backed set, rewritten and approved 2026-12); a `When:` line is the
  condition alone. Inputs: `owner-message`, `file-read`, `web-search`, `specialist-answer`, `worker-result` and
  `checkpoint-due` (a reminder the leading model set fell due — a reminder run's piece carries it, so the moments that
  fire on nothing arriving, overdue steps and checks, are ranked on it).
  **The rule: the ranker runs only where the bot decides.** A run that only performs or relays (a mechanical run, an
  action's acknowledgement) never calls it. Two places decide, and both rank by the same service
  (`ChainRankingService`, `GeminiDecisionRankerAdapter`, Decisions API, model `gemini-decision-2`):
  - **The run start** (`PlaybookPilot.rank_run_start`, among Smart's pre-turn reads). The run's new pieces are DERIVED on
    the ranking's side from what the run already carries (`src/domain/run_start_pieces.py`, pure): the owner's text and
    the inbox items the turn takes, a project reminder's alert (a checkpoint), a draft press or a `$project` command
    (done or refused), the daily email review's batch into a workroom, the event of a coaching programme's daily message
    (`COACHING_DAY_RUN_ORIGIN`, one `DAY_TASK` piece, input `day-message`; that run's tool results are not ranked, so it
    costs one ranking at most, and none when its event settled the start or no card fits its input) (`run_inputs.py` holds the piece builders). The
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
    Cards that name a list are cut otherwise, list by list (`ListCutoff`, § 16, "Learning's hints"); a ranking without
    such a card never meets that rule.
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
  line. A block with one of Learning's listed cards has `TUTOR_HINTS_ORDER` in the order line's place (§ 16). No card, no
  block. `PLACED_ENTRIES_HEADER`, the pointer lines and the note and push lines stay for the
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
  `PROTOCOL_PROJECT_LEAD`. See Smart orchestrator § Flows, 6. A type with a room of its own keeps its own profile (§ 17).
- **Placement rides only its run.** A code-placed body is never a stored turn: at run start it is a keyed turn-local text
  part (after the turn note and event header; ranked: the behaviour hints block; the selector mode: under
  `PLACED_ENTRIES_HEADER`); in a run, ranked: the delegated-result event card's text inside the result's `guidance`
  block (never stored, like the field); the selector mode: a note appended to the user message of the batch's tool
  results (`DelegationEngine`, `_append_user_note`; the `result_guidance` hook returns note texts, no messages). A text part is not tool activity, so the store never keeps it. Within a run an entry is placed once
  (`PlaybookTrace.placed`, guarded by `place_lock`); across runs a recurring moment is placed again. Reason (owner,
  2026-12-07): the leading model's attention; past guidance should not weigh on later turns. A type may declare
  otherwise, and Learning does: its hints stay beside their turn until the fold (§ 2, "The hints that stay in the
  talk"), and the current turn's block then says that it is the current one (§ 16). Only the bot's own
  workspace reads (a `view` it called itself) are stored. Known limit: a generation that is already live keeps the
  bodies it stored before this change until its next fold; stored turns are not rewritten.
- **Never stored.** The anchor and the `guidance` field live only in the turn that carries
  them (of a type whose hints stay, the field's cards are kept in the turn's own hints document, § 2). Stored tool activity keeps only its `Tool call:` / `Tool result:` lines (`project_tool_activity.py`).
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
`decisions/awaiting_answers_list.md`. A type with a room of its own (§ 17) has neither the tool nor the part; the fold
still sweeps entries from before.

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
duplicate the word clock. Its template says `coaching: true`, `mode_owner: coaching` and `code: learning`, and its
words ledger `writer: tool` and `rules: words` (§ 17, and the ledger rules below), so while no coaching programme is
registered a Learning project is refused at creation and at reopen. Everything else in this document applies to it
unchanged. Its code is the coaching type package (COACHING_PLATFORM_RFC §5.6): its domain code in
`src/domain/coaching_types/learning/`, its services (the tutor binding, the tutor call, its review, its handoff, the
lesson call's inbox type, the words ledger `learner_record` writes) in `src/services/coaching_types/learning/` and its
record tool `learner_record` in `src/infrastructure/coaching_types/learning/`. No host file imports it (wall rule 3,
P8): the host reaches it through the hooks of § 17, which `src/composition/coaching_setup.py` fills with Learning's
parts. What lives where in it: [Learning's engineering map](../coaching_learning/ENGINEERING.md).

- **Modes.** Four, `learning-words`, `learning-sentences`, `learning-grammar`, `learning-independent`
  (`moment_vocabulary.MODES`, contour `ContourType.LEARNING`): the learner's stage, by what they can join together in
  speech. The mode history, the change by proposal and the `[mode]` log line are the ones of § 5 and
  `decisions/project_mode_history.md`; with `mode_owner: coaching` the programme keeps the mode, so `$project mode`
  and the specialist's proposal refuse to change it (§ 17). The stage table that said what each mode corrects
  (`stage_corrects`, `TypePack.stage_corrects`, `STAGE_TABLE_TYPES`) was deleted with the course read that printed it
  (COACHING_PLATFORM_RFC §6.3 P5b2).
- **Own cards only.** The type is in `OWN_CARDS_ONLY` (`moment_vocabulary`): `moment_cut.mode_allows` lets a moment
  card reach its contour only through an `only` list that names the type's modes (`for_learning-words`, `for_learning`
  and the like). A general card and a `not` list never reach it, so no card written for another type's method leads a
  lesson.
- **Registries and their roles.** `RegistryRole.WORDS` and `BLOCKS` (`project_template`; `_TYPE_ROLES` requires both
  on a Learning template): `words.md` (the vocabulary; a phrase taught in a lesson carries its `block`) and `topics.md`
  (the topic map: one line per block, `topic`, `name`, `plan` = `open|complete|dropped`). A line written now holds every
  declared field (`check_written_lines` stays exact); a line written before its registry grew optional fields at the
  end reads them as empty (`project_template.read_record_fields`, used by every reader of `project_registry`), and its
  next write writes it whole, so a template that grows at the end needs no data migration. The fold core runs generic
  code on a role, and on a ledger's rules where the ledger has them (below). `journal.md`, `profile.md` and
  `targets.md`, their roles (`JOURNAL`, `PROFILE`, `TARGETS`) and the course map's writes were deleted
  (COACHING_PLATFORM_RFC §6.3 P5b2): a stored project's files of those names, and its `course_map.md`, are plain
  workspace files now, judged by no registry check and read by no code.
- **The ledger rules** (COACHING_PLATFORM_RFC §6.2 row 11). The words line's format is Learning's, and the host reads it
  through one generic protocol: `project_template.LedgerRules` (`fields`, the ledger fields the rules read with their
  kinds; `code_fields`; `initial(name, today)`, a new line's value of a code field; `problem(fields)`, why a row is no
  readable record, or None) on `LedgerFile.rules`. `project_registry._initial`, the row check (`_record_fields`) and
  `LedgerFile.code_fields` read the rules when the ledger has them, the generic defaults otherwise, whoever calls (the
  fold, `learner_record`, every reader of `words.md`), and `parse_ledger` refuses rules whose fields the ledger does not
  declare with those kinds. Learning's rules are `src/domain/coaching_types/learning/ledger_rules.py`
  (`LEDGER_RULES = {"words": WordsRules()}`: the line's fields, `WORD_CODE_FIELDS`, the history format `HistoryEntry`
  and `WordResult`, the step bound `MAX_STEP`, a new word's values and `clock_problem`); it imports only stdlib and
  `project_template`, and `word_schedule` imports the format from it and re-exports it. The template names the rules by
  data (`code: learning`, `rules: words`); the loader resolves them before the pack is parsed
  (`filesystem_project_template_loader.with_ledger_rules`: `importlib.import_module(f"src.domain.coaching_types.{code}.ledger_rules")`
  with `code` a bare package name that is a folder under `src/domain/coaching_types/`, then `LEDGER_RULES[<name>]`),
  and a name it cannot resolve, a bad code, rules with no code and rules that fail the protocol fail startup, so no
  reader runs without the check. This is the host's one computed import (wall rule 7,
  `tests/unit/architecture/test_arch_coaching_wall.py`), so the host names no type.
- **Code-owned word fields.** A word's `added`, `step`, `due`, `recheck`, `lapses`, `history`, `parked_until`,
  `dropped`, `origin`, `corrected` and `said_in_call` are written by code only (`project_registry.set_code_fields`; the rules' `code_fields`,
  `WORD_CODE_FIELDS`); the model has no parameter for them, the workspace tool cannot write `words.md` at all, nor `topics.md`
  (`writer: tool`), and the fold validates the clock (`LedgerRules.problem`, `clock_problem`) and never recomputes it.
  `origin` is set once, on the add, from the run that adds the word (`learner_record_write.word_origin_for`): `call` in
  the voice tutor's call review run (`TUTOR_CALL_RUN_ORIGIN`), `lesson` in any other; a line without it reads as
  `lesson`.
- **Topics, blocks and lessons** (`topic_map`, pure). A block's status is computed, never stored: `dropped` when its
  plan says so, else `not started` with no phrase, `held` when every phrase holds, else `in progress`; a phrase is a
  non-dropped word naming the block, and it holds at step `HELD_STEP` (3) or more with no recheck pending (recalled
  on two later days after its lesson: the lesson day's pass puts a new word on step 1). A lesson is the `lesson`-origin phrases of one block added on one learner
  day; the latest lesson is the group of the lesson phrase added last (by day, then by the highest id). A word the call
  review adds (`origin` call) counts for its block's status but never joins or counts toward a lesson. No lesson is
  held open: the session record that held one (`Project.learning_session`) was deleted with the Learning PoC's session
  (COACHING_PLATFORM_RFC §6.3 P5b1), so `topic_map` marks the latest lesson `(closed)`. Sending a lesson's phrase
  sheet writes nothing: the journal row it wrote went with the journal (§6.3 P5b2).
- **Phrase sheets** (`phrase_sheet`, pure). The file of phrases the learner keeps, rendered by code from words.md and
  never by the model, so it is byte-faithful to the lines the review asks from: a title line (`# <topic> · <block
  name> · <day>` for a lesson, `# <topic> · <block name>` for a block, `# <topic>` for a topic, a set of words taking
  the block or topic it shares, else `# Phrases · <day>`), then per phrase its `word` on one line and its `meaning`
  under it, a blank line after each; a topic's sheet opens each block's group with `## <block name>`. A dropped word is
  never on a sheet. Scopes: `lesson` (the latest lesson, or a named block's latest lesson; in a course the latest
  one has also what the day's lessons hold with no block), `block`, `topic`, `ids`.
  The sheet leaves as a `rich_content` file delivery item (`sheet_delivery_item`: `filename`, `title`, `content`)
  carried on the tool result (`WorkspaceResult.delivery_items` → `ToolResult.delivery_items`), which the delegation
  engine folds into the turn's items and `ConversationHandler._deliver_item` uploads through the platform's media
  adapter after the reply, on Slack and on Telegram alike. Only the owner's chat turn delivers a reply's items, so
  `send_sheet` is refused on any run whose origin is not `chat` (`CHAT_ORIGIN`; a round, the call review, a voice
  request) with a `Tool error:` (`SHEET_NOT_IN_CHAT`), before anything is read: no file.
- **The word clock** (`word_schedule`, pure). Steps `STEP_DAYS` (1, 4, 10, 25, 60, 150 days; the last repeats, nothing
  leaves review). `apply_result` is run when the record tool writes a result, so "due today" is true between folds: a
  pass on a due word moves it one step up; a pass before it is due is recorded and moves nothing; a fail sets `recheck`
  and `due` to tomorrow and lowers the step by two (never below the first), a failed recheck keeps the lowered step.
  **The hold** (`item_clock`, whose table is the clock's whole rule): an add or an update of a word that carries
  `is_correction` (the phrase is the right form of what the learner had said wrongly) dates the line's `corrected`,
  with or without a result; a pass in the call review dates its `said_in_call`. Until a call of a later day than the
  correction, the phrase climbs no further than the 25-day step, and in the rounds it is due within 25 days. A line
  without the two fields reads as before.
  One first result per word per day: a second is refused with a `Tool note:`, except a call's pass on a day already
  answered right, which is kept as `said_in_call` and moves no schedule. `park`, `drop` and `reset` are the
  measures on a problem word (code does the schedule part; the model gives only the day a park ends). `due_today`
  composes the round (the most overdue first, at most `ROUND_CAP`, none parked or dropped, none already answered that
  day) and tags each word with the direction it is asked in (`direction_for`: a word to say is always asked meaning to word, a
  word to recognise word to meaning).
- **The leech threshold** (`word_leech.leech_finding`). Three fails after the first pass that bridged a pause, or more
  than four fails in the last ten results (from five results on). The fact closes when `words.md` shows the word
  handled: parked or dropped (out of the rounds), or any measure on its line, whose entries code dates
  (`learner_record_write.last_measure_on`: a reset, a reworded word or meaning, a split each go with a `measure`); after
  the last measure the word is a leech again only after two new fails counted from that day. Thresholds are constants
  in the module. `learning_signal_finders.find_signals` finds them over the words ledger's records and the learner's day
  (each signal carries its subject, `CodeSignal.subject`; at most `MAX_FACTS_PER_KIND`, 3, those missed last
  first), only of a word that fails now: a miss among its last two answers (`failing_now`).
- **`learner_record`** (Learning's tool module `infrastructure/coaching_types/learning/learner_tool.py`,
  `learner_record_write`, `learner_record_texts`; its writes and reads are `WordsLedgerService.learner_record`,
  `services/coaching_types/learning/words_ledger_service.py`, P8). The record tool of this type, declared on every run
  of a Learning project like `catalogue` and `learning` (§ 8), through Smart's hooks 1 and 2 (§ 17); the registries it
  writes are named by the type's `template.yaml` (`tools: learner_record: [words, blocks]`, stamped on each ledger as
  `LedgerFile.tool`), not by the host's tool table: ops `add`/`update` for `word` and `block`, the measures `park`/`drop`/`reset` (each
  with a `measure` text that code appends to the word as a dated entry, so the next signal shows what was tried),
  `due_today` (the full round, `ROUND_CAP`) and `topic_map` (both write nothing: `topic_map` lists each topic's blocks as
  `<id> <name> · <status> · <held>/<taught> hold · plan <plan>` and the latest lesson, each phrase answered today, due
  today or not due), `send_sheet` (`scope` lesson, block, topic or ids, with `block`, `topic` or `ids` as the target:
  the phrase sheet above, attached to the reply, on the owner's chat turn only; nothing to send is a `Tool note:`
  with no file that says there is nothing to send again, answered as written, not as refused, so a `records` batch is
  not sent again for it) and `bind_tutor`. A word added twice returns the existing record; the result of a word carries
  `result`, and code computes the next state at once. A word's `block` must name a line of `topics.md` (kept as its canonical id; the service reads `topics.md` only for such
  a word); a block `add` needs `topic` and `name`, starts `open`, and is refused when its topic and name are already a
  line. **The lesson cap:** an `add` of a fourth non-dropped `lesson`-origin word of one block on the same learner day is
  refused with a `Tool note:` naming the rule, unless the item carries `asked_for_more: true` (a word add only; the
  parameter is refused on any other op); a call-origin add is never capped. In a course (a registered coaching type, none
  yet) there is neither the cap nor the parameter: the lesson's plan decides how much is new.
  `records` takes a turn's records in one call: each item carries the single call's parameters and goes, in order,
  through the same write and the same session lock as a call of its own; a refused item never stops the others, the
  result answers each item in order, and the call is failed when any item is (`due_today`, `topic_map` and
  `bind_tutor` are refused as items; `send_sheet` is taken as an item and reads the files after the items before it, so
  a lesson's last results and its sheet go in one call, and the call carries every item's delivery items). Sent beside the reply on Claude or Grok, a failed `records` call holds the reply back for one repair round
  (smart_orchestrator `ENGINEERING.md` § 3 step 5), and the round's calls reach the stored turn's tool activity.
- **The course packs** (`course_pack`, `pack_parse`, pure). A language course pack is `packs/<code>/` of the type
  package, one record a line in its manifest, course map, half-levels, registers, checks and first-language layers; its
  layout, its records and the older layout the parser still reads are in `../coaching_learning/ENGINEERING.md`. The
  main service reads the packs from Firestore at start (`decisions/coaching_packs_in_firestore.md`); the folder is parsed
  (`course_pack.parse_packs`, P8) by the upload command, which refuses a stray file, a missing file or a record the
  parser cannot read. Nothing seeds a
  project from a pack or selects one by the learner's language: the seed on a profile
  write, the map guard, the item states, the targets and the `course` read were deleted with the old ledgers
  (COACHING_PLATFORM_RFC §6.3 P5b2); a course takes its copies from the packs
  held.
- **A voice-note turn is never judged as language.** The handler sets `SPOKEN_TURN_KEY` (`project_turn_keys`) on a chat
  turn whose owner message holds a voice note's transcript. In a Learning project's owner run (Learning's rule,
  `learner_tool.spoken_learning_turn`, asked by Learning's hook 1, which hands the note back as its run summary) Smart
  then ends the turn with the keyed note `SPOKEN_TURN_NOTE` (turn-local, never stored), and `learner_record` refuses an `update` carrying a
  `result` with a `Tool note:` (`REASON_RESULT_SPOKEN`), unless the turn shows a `voice`-source inbox item (an
  account of a voice call, whose results are the call's). Typed answers and the tutor call are the judged paths; the
  call review run is a `notify` run, not a voice-note turn, so the guard never applies to it.
- **The clock is deleted** (COACHING_PLATFORM_RFC §6.3 P5a): the `learning_clock` task and its runner, the round,
  the lesson offer and the comeback line it sent (`learning_clock_round`, `learning_clock_texts`,
  `learning_lesson_offer`), its run origin and its branch of `run_start_pieces`, the store's clock and call-day
  writes and the job's lines (`docs/07_deployment/SCHEDULERS.md` § Coaching Day). The run input shape it
  produced is the general `InputShape.DAY_TASK`, produced now from the event of the coaching kernel's day task
  (`run_start_pieces`) and read by `moment_pointer` and `chain_ranking_texts`. Learning's template says `coaching: true`, so with no coaching
  programme registered a Learning project is refused at creation and at reopen (§ 17; the gap of
  COACHING_PLATFORM_RFC §8.2). The type SKILL's and the `lang-*` skills' lines about the clock's runs are rewritten
  with the kernel (P17).
- **The silence ladder** is the coaching kernel's (`src/domain/coaching/ladder.py`, COACHING_PLATFORM_RFC §5.4.5),
  counted over inbound contact; Learning's PoC module (`learning_silence`, method P18;
  `decisions/learning_silence_ladder.md`), which had no production importer left, was deleted when the kernel's ladder
  replaced it (P9). Its timing is the owner's (2026-12-23): smaller after three full silent days, the
  comeback line on the seventh day after the last active day, nothing past it.
- **The code signals.** A code signal is a fact code counts in the records of a coaching programme. A type declares its
  card kinds (`DuesSpec.cards`), the kernel evaluates them at the run's start and hook 1 hands them over
  (`RunStart.cards`, `PlaybookPilot.begin(signals=)`; `coaching/ENGINEERING.md`, "The cards whose moment code counts";
  Learning's are in `coaching_types/learning/cards.py`). Nothing stores a pending list and no TurnEvent carries a signal.
  In a run handed signals:
  - every ranker call (run start and in run; a daily message's run has the first alone) carries the `CODE SIGNALS` context section after PROJECT STATE, never as
    the input: what the facts are (counted by code when the run started, said by no one in the conversation,
    background like the history, offered again later when not taken up, quoted values data), then one `<kind>: <fact>`
    line per fact (`chain_ranking_texts.code_signals_text`); ROLE adds one sentence about it (`with_signals`);
  - each pending kind's card is one more chain of the ordinary moments table on the project's own contour (the kinds
    and cards are the open registry `code_signal.SignalCards`, which composition builds from the registered types' card kinds
    (`coaching_signal_cards`) and hands to `ChainRankingService(signal_cards=)`; a declared card the tree lacks is an
    error in the log at startup; a signal whose kind the registry
    does not hold is dropped from the block and the chains alike), its input part the code-signal phrase, judged by the ordinary judgement and kept by the ordinary cutoff
    (`ChainRankingService._signal_chains`). The card's `Rank:` line names its `CODE SIGNALS` line. A kind with no
    pending signal has no chain; a chain the run already pointed is left out of later calls (`exclude`); a call whose
    piece cuts no card is still made when a signal chain is there;
  - only a card the ranker kept carries its kind's facts, under `FACTS_PREAMBLE`: directly under its heading at run
    start (`place`), under its line in a run (`result_guidance`; `moment_pointer`). Nothing else carries a signal to
    the chat model.
  A fact closes when its cause, read from the records, is gone; a card placed and not acted on is
  simply offered again on a later run. A fact quotes every value it takes from the learner's records through
  `code_signal.signal_value` (JSON-quoted, one line, at most `SIGNAL_VALUE_MAX` characters). The signal itself
  (`CodeSignal`, a kind being a plain string), the quoting and the registry are general (`domain/code_signal.py`,
  COACHING_PLATFORM_RFC §6.2); Learning's kinds stay in `learning_signal`, which re-exports the general names. A guard test holds
  every `_by_code-signal_` card to a registered kind, every kind to its card and every such card to a `Rank:` line. Why
  this shape: `decisions/learning_run_start_signals.md`.
- **`Project.clock` is retired** (COACHING_PLATFORM_RFC §6.3 P5a): the field left the model and joined
  `Project._drop_retired_fields`, so a record the clock wrote (`last_round_on`, `last_call_on`, `last_sent_on`, the old
  `signals` raises) still validates; the map stays on the stored record, read by nothing, and the store's field updates
  never rewrite it.
- **`Project.learning_session` and the Learning state block are retired** (COACHING_PLATFORM_RFC §6.3 P5b1). The
  open session (its kind, item, why, plan and the learner's last turn), its writes on the store port, the Firestore
  store and `ProjectSessionService`, the store's move of `last_learner_turn_at` on every learner turn, the run-start
  read (`LearningSignalReader`, `LearningRunStart`, `RunSession` on `WorkspaceCall`), the 7-day close, the tutor's
  `open` and `close` (`learner_record` kind `session`: declared still, refused as an unknown kind), the lesson's pause,
  the pilot's stage level and the turn-local "Learning state at this turn" part Smart ended the learner's message with
  are deleted (the level the `course` read printed, `WorkspaceService` `stage_level` and
  `ProjectRegistryGuard.stage_level`, went in P5b2). The field joined `Project._drop_retired_fields`, so a record that holds the map still validates; the map
  stays on the stored record, read by nothing, and no field update or append rewrites it. The pilot's
  `begin(learning_state=)`, `PlaybookTrace.learning_state` and the rankers' `LEARNING STATE` section carry hook 1's
  summary now ("Learning's hints", below).
- **The tutor binding.** The voice tutor (Lelik, `VoiceMode.TUTOR`) is bound to one Learning project at a time: the
  pointer is one field on the user's record (`UserProfile.tutor_project`; the bind's outcome is the host's neutral
  `voice_binding.VoiceBinding`, which Learning names `TutorBinding`), so two bindings are impossible by construction.
  `TutorBindingService.bind` (called through `learner_record`'s `bind_tutor`, which Learning's hook 1 wires only in a
  run with the owner present: `learner_tool.tutor_bind`) replaces a previous binding in one transaction and the tool
  answers which project held it and that an open course keeps its calls, since with several courses open a call names its
  course (`NATIVE_CALL_APP_RFC.md` §5.8); closing the bound project clears the pointer (`ProjectCommandService`'s hook 5,
  `LifecycleEvent.CLOSED`: Learning's part releases it). `TutorCallService.call_context` adds to a call's session config
  the block drawn by code (`tutor_call_block`): `language`, `first_language`, `how_to_talk`, `mode`, `talk`, `pace`,
  `task` (the sheet of the lesson that owes its call, or what stands in its place), `measure` and `repeat`, each only
  when there is something to say. What each holds and where it comes from is Learning's map, "How a call of a course
  goes" ([coaching_learning](../coaching_learning/ENGINEERING.md)). There are no lists of phrases in the block: what is
  looked for stands on the sheet, and the learner asks for the lists of their own (below). A failure is logged and the
  call goes on without it. A tutor call with the block is a lesson: `VoiceCallSetupService.prepare` asks
  `LelikAgent.session_config(lesson=True)`, which builds the provider's `lesson_profile` (`VoiceProviderProfile`; on xAI
  `lelik_xai_lesson`, `lelik_xai_tutor` with Lelik's lesson role `VOICE_PERSONA_LESSON` in the persona slot, one text
  for every language: the block's `language` names the one taught; `VOICE_PERSONA_LESSON_ES`, the Spanish text it came
  from, stays in the store to go back to by the profile alone), and the role states how the lesson runs and how a word
  is judged; an unbound tutor call keeps `lelik_xai_tutor`. Only xAI has the tutor and lesson profiles (OpenAI refuses
  the tutor mode). `prepare` also writes the call's opening (`tutor_lesson_opening.LessonOpening`: slug, ids, words, and
  what the course's call is held for: the lesson's key and its sheet, or a `task`, with the `pace` its block named) on
  the call's call-kind record (`OPENING_FIELD`, `tutor_opening`); an unbound tutor call has none. The host carries it as
  the neutral `call_opening.CallOpening` (it never reads inside it), so `call_text_file` names no Learning module. A
  lesson declares `send_call_to_project` in place of `send_to_chat` (`LelikAgent._tool_declarations`): the lesson
  reaches the project only as the call's own text, never as a retelling posted to the chat; an unbound tutor call keeps
  `send_to_chat`. No summary is made when a tutor call ends. `prepare` asks hook 6 (`feed(project, mode)`, for the open
  project the voice binding names, read by the host's `VoiceBoundProject`; Learning's part
  `coaching_setup.learning_feed`, P8), or for the open course the caller named with the call's start, which goes before
  the binding (`CourseChoiceService`, [NATIVE_CALL_APP_RFC §5.8](../../10_rfcs/NATIVE_CALL_APP_RFC.md); a named course
  that gives no `Feed` refuses the call, `VoiceCourseUnavailable`); a tutor call that names none, with nothing open
  bound, takes the only open course when there is exactly one (`course_of_call`). The `Feed` brings the block, the
  opening and, for a course, the three lists the learner can ask for (`learnt_phrases`, `phrases_under_review`,
  `next_phrases`; `domain/coaching_types/learning/call_word_lists.py`, the [Learning
  map](../coaching_learning/ENGINEERING.md)). An unbound call has nothing of this, and its ticket is unchanged. A fed
  call's ticket and call-kind record also carry `project`, the slug it was fed from, so a dropped lesson is resumed only
  by a call of the same project (`VoiceResumeService`). The ticket carries the lists only as neutral call-local tools
  under `call_local_tools` (each a `serve_list` of `domain/call_local_tool.py`: the declaration, the items in serving
  order, the filters, the cap and every answer text; COACHING_PLATFORM_RFC §6.6). The relay imports no Learning module
  and answers a list itself, at once and without a round trip (`VoiceSessionService._answer_list`,
  `call_local_tool.serve`, beside `send_call_to_project`): at most twelve phrases, filtered by the call's arguments,
  each phrase given once per call so asking again brings the next ones, and a `Tool note:` for each empty case; it
  records nothing and logs only counts.
- **The call sent to the project.** A tutor call bound to a project is kept in the owner inbox as a `lesson_call` item
  (`decisions/lesson_calls_in_owner_inbox.md`, `domain/coaching_types/learning/lesson_call`,
  `services/coaching_types/learning/lesson_call_item_type.py`) and sent to its project only on the owner's press, by one
  path, `OwnerInboxService.send_one`, from three places: Lelik's flag during the call, the call page's button after it,
  and the Cabinet Inbox tab's Send. The call's text is the server's own record, the turns the relay reported at the
  call's end, never the page's lines. At every tutor call's end report (`/voice/submit-transcript`, after the one-call
  marker is released) `TutorCallHandoff.call_ended` (`services/coaching_types/learning/tutor_call_handoff_service.py`,
  run shielded from the handler) gets the relay's `call_id` (the ticket), the call-kind record and the turns. A call
  with no text, or one that opened unbound, is not kept; a bound one records the learner's day (above) and is received
  as `{turns, opening, started, duration_s}` (the start and length are the first turn's start to the last turn's end)
  under `source_id` `voice_ticket_keys.lesson_call_source` (a keyed digest of the ticket, so a redelivered report is the
  same item). A call resumed within `RESUME_TTL_S` (25 minutes) that opened with the same lesson and an equal sheet
  joins the item of its first part while that is open (`OwnerInboxService.extend`); one that was sent meanwhile, or
  would grow past the size, leaves the second part an item of its own; a call over `MAX_CALL_TEXT_BODY_BYTES` is refused
  (`LessonCallTooLarge`, alerted by its class). The type is press-only (`InboxInvariants.press_only`): on demand and no
  level can put it on a clock, no run, no Process now, no tick retry; every open item is dropped silently a week after
  the call (`pending_keep`), a sent one a day after its send. Its prepare writes the Cabinet card's title with the tutor
  summarizer (`CallTextFileService.call_title`) after receipt; the title never enters the file and a send never waits
  for it. The payload's `pace` is how fast Lelik spoke and every change the learner asked for (`CallPace`), absent when
  the relay reported none. When the learner asked Lelik (`send_call_to_project`; the relay marks the call and its report
  carries `send_to_project: true`), the item is sent at once from the report, with no model call. The page's button
  posts `/api/voice/call-text/file` with `target: project` and the page's `call_id` (a tutor call only; any entries in
  the body are not read, `call_text_file.parse_call_text_request`): the page's hangup wrote, while the ticket was known,
  which kept call that `call_id` is (`TutorCallHandoff.page_call_ended`, a week under
  `voice_ticket_keys.lesson_call_page_key`), and `requested` sends that call, never another one: it presses `send_one`
  again while the item is not there yet, up to 20 s (the report lands seconds after the page's bye). A body that names
  no call of the user's is 409 `no_call`; a call that opened unbound is 409 `no_project` at once; another send of the
  user's calls going is 409 `busy`; a call already sent answers 200 with nothing sent again. The Cabinet's Send is `POST
  /api/user/inbox/<item_id>/send` (`docs/05_building_blocks/owner_inbox/README.md`). `send_one` reads the user fresh (a
  locked account is refused), takes the type's run lock (five minutes for a single send), prepares a received item in
  place, and hands the one item to the type, which builds the request from the turns
  (`call_text_file.entries_from_turns`: one exchange per turn, cut with `…` when the turn's `finish_reason` is
  `interrupted`, a turn with neither text left out) with the opening and the start on `CallTextRequest.opening` /
  `started`; `CallTextFileService` asks no model: it renders the call verbatim (`call_text_markdown`) under the fixed
  UI-language title `TUTOR_CALL_FILE_TITLE` with the call's own start time, names it `call-<start minute>-<digest of the
  entries>.md` (`call_project_filename`) and hands it to `TutorCallService.send_call` (Learning's
  `call_file_source.CallFileSource`, the protocol the call file service is typed by; the voice routes are typed by
  `call_handoff.CallHandoff`, which `TutorCallHandoff` implements). That sends to the project the call opened with
  (`opening.slug`), never the binding of the moment: no opening, or that project closed, missing or without a channel,
  is `no_project`. The sheet the call opened with is appended to the kept file as a part of its own (`with_sheet`); the
  copy posted in the channel has neither it nor the pace, since the learner must not read the scene. The file is kept
  first as `projects/<slug>/calls/<name>` (`WorkspaceService.write_background`, origin `tutor_call`): the call's own
  file already there (`REUSED`) means it was sent, and nothing is posted or reviewed again (a course's call whose review
  failed gets a new try). Then it is uploaded in the project's channel (`notify_file_bytes`; nothing posted is 502
  `failed`, and the kept file is taken back, `WorkspaceService.delete_background`, so the next press posts it; a file
  that cannot be taken back is alerted), and one `tutor_call_review` worker task is queued
  (`docs/07_deployment/SCHEDULERS.md`; dedup key `<user>:<path>`); for a call of a coaching programme
  `coaching_call_read` is queued in its place and queues the review after it. Each place answers in seconds: the wait, the write,
  the upload and the enqueue run shielded from a disconnecting page or relay, so a cut never leaves a kept call unposted
  or a posted one unreviewed; the review, which takes minutes, never runs in a route (Cloud Run throttles the CPU once a
  response is sent). A file that could not be kept (the write raised, or the name holds another file) is still posted,
  then alerted with no review; a review not queued after the post is alerted; the send still counts as done.
  `TutorCallReviewTask` reads the kept file and starts the project's own run through `notify` (`origin_detail`
  `tutor_call`, kind `EXTERNAL_TASK`: a reminder may end silent and this run answers the learner who asked for it; the
  account from the fresh profile; nothing for a locked user or a project closed since the press), the file's whole text
  as the `TurnEvent` lines and a header that names the `lang-call-review` skill and the kept file and explains the part
  with the sheet (`tutor_call_review_texts`). The skill scores only what the sheet looks for: a word passes only when
  the learner said it before Lelik said it, its start or a recast of it anywhere in the call (the closing re-ask is
  practice); a call with no sheet records no word results. It adds, by the tutor's rule and without asking, the phrases
  the learner reached for and lacked in the call (Lelik gave them or recast their attempt into them), what the unit
  under way needs first; such a word gets `origin` `call` from the run (`word_origin_for`), so it never opens, joins or
  caps a chat lesson. Where Lelik asked for a word again or corrected a sound, the note of the error names the word and
  the sound. The run records the call's results in one `learner_record` `records` batch, dated by the call's day: the
  task reads it from the kept file's name (`call_project_file_day`, the learner's zone) and hands it to
  `notify(record_day=)`, which puts it in the run context (`project_turn_keys.RECORD_DAY_KEY`, general;
  `tutor_call_review_texts` re-exports it), and Smart dates the run's record writes by it; a name without a day leaves
  the run's own day. A second key beside it, `RUN_FILE_KEY` (the learner's own lines a coaching run quotes from), is
  read by the coaching kernel and set for a call of a coaching programme alone. What such a call and its review get
  beyond this section is Learning's map, "How a call of a course goes"
  ([coaching_learning](../coaching_learning/ENGINEERING.md)). Nothing on this path writes `words.md` but that run.
- **Skills of the type.** A system skill carrying `project_types` in its frontmatter (`utils/skill_md`) is listed
  only in a run of a project of those types (`SkillService.list_skills(project_type=)`, the system skill loader keeps
  the field); the Learning method skills use it (`lang-word-review`, `lang-call-review`,
  `lang-local-contacts`, and the course's `coach-*`). What the type's own texts say:
  [coaching_learning](../coaching_learning/ENGINEERING.md), "Data and texts". Every `lang-*` name a Learning card
  (an `only` mode list naming a Learning stage), a text of the type's package or a Learning skill gives must be a system
  skill scoped to `learning` (`test_every_skill_a_learning_text_names_is_a_system_skill_scoped_to_learning`).
- **Learning's hints.** What experienced tutors know about a moment of a course, as ranked cards on the learner's
  message. They use
  the channel of § 13 as it is: one ranking call, full text. What is their own:
  - **They stay in the talk** beside their turn until the fold (§ 2). So the block of the current turn is told from the
    earlier ones by its heading: `CURRENT_HEADING` names the current turn, `CURRENT_RULE` under it says that these are
    hints and not orders, to be weighed from the talk so far, and the order line is the short one (`current_order`); the
    earlier ones stand under `KEPT_HEADING`, which says that they came with the turn above and that their facts are as code
    counted them then.
  - **Four lists.** A card's `List:` line says what it is about: `learner` (their life, mood, wishes), `answer` (what
    they have just written in the language), `tutor` (what the tutor itself did or is about to do) or `lesson` (where the
    lesson and the course stand: every `_by_code-signal_for_learning` card among them). The lists are a rule of
    selection, never of the request: the ranker sees one table and no list.
  - **On the learner's message the titles are ranked** (`title_ranking_texts.py`). Each card's `Title:` is one sentence, and the
    call asks of every title, inside the question of its list, how well it says what is going on. Asked are
    the cards whose input is at hand (`ChainRankingService._at_hand`, from the name's `by_` part): `owner-message` always,
    `code-signal` for the kinds among the signals handed over, `lesson-state` while a sitting is open
    (`RunStart.sitting_open`). A card of the day's message alone has no title. With no sitting open the role, the guide
    and the lesson's question speak of where the course stands, not of a plan and its turns. The context opens with how to judge; the talk carries the bot's own note under each reply that has one
    (`note_kept_in`; a reply from before the fold has none). The facts handed over stand in the context too.
  - **In an assessment only the cards marked for one are asked.** While what the learner can do is being found out, a run
    has the mode `learning-assessment` in place of the stage (`RunStart.mode`, taken by Smart before the project's stored
    mode). It is held by the one fence every path passes, `mode_allows`: the learner's message, the lesson's state, a
    counted fact, a tool's result and the tree the run is served. `learning` in a card's name stands for the four stages and
    not for this mode (`ModeValue.of_run`, `MODE_DIMENSION.groups`), so a card is silent there until its name says
    `_for_learning-or-learning-assessment`; 27 do, and the four texts of the runs a course starts itself. The mode is of the
    run alone: no project is kept in it (`PROJECT_MODES`), and a call has the stage. When none of the cards fits, none comes. The
    kinds counted at a run's start are cut to `MOST_KINDS` before this fence, so in a later intake, with a course's records
    behind it, newer facts of silent kinds can take the place of an older one that would be asked.
  - **One cut over the four lists** (`_TITLE_CUTOFF`, the owner's rule). The best card of each list, ordered by share: the
    first is kept at 0.70 or more, else none is; each next one while it lies at most 0.15 below the one before it
    (`ListCutoff.across`). The second engine gives points and no shares: the best of each list at point 2.0 or more.
  - **Added cards** (`Added:` in the file, `Moment.added`): a moment worth a word and never the place of its list. Such a
    card is ranked by its title like the others; when it stands first in its list, over the same bar, the next card
    takes the list's place in the cut and the bot gets the card's one sentence above the cards, or alone under a heading
    that promises no hint (`moment_pointer`, "Added lines"). It takes part in no other ranking.
  - **What the log shows.** The `[ChainRanking] run` line names the kept cards and the added ones, each with its share.
  - **Without a learner's message: one card of each at most, and that of `lesson` beside the others.** `_LIST_CUTOFF` (`playbook_pilot_setup.py`) keeps the best card of each list at a mass
    of 0.70 or more, on that card's own judgement: the three answer different questions, so the gaps of the ordinary rank
    cut mean nothing between them. `_FALLBACK_LIST_CUTOFF` keeps the best of each list at point 2.0 or more. A card
    without a list ranked beside them is cut by the ordinary rule and then competes for the same three
    places (`ListCutoff.max_moments`). A list of `ListCutoff.beside` (`lesson`) takes none of those places: its best card
    over the same bar is placed besides, so a run has at most four. `ChainRankingService` refuses at startup a tree with listed cards when it was given
    no list cutoff.
  - **Their introduction.** The standing rules present a behaviour hint as this project's guidance for the moment. A
    tutors' hint is something to weigh against the talk, so the run-start block that holds one says that in one
    sentence (`moment_pointer.TUTOR_HINTS_ORDER`) where other blocks have the order line; `PlaybookTrace.card_lists` tells
    the two apart. The cards are ranked on the learner's message alone, so the in-run block has no such line.
  - **The ranker knows where the course stands.** Smart hands `begin(learning_state=)` hook 1's summary when the run has
    a programme (`RunStart.programme`): `RunStart.summary` itself, without the last lines on a project block that is
    behind the records (`summary_beside`, § 17), since the ranker never sees that block. So every ranker call of the run
    carries it as `LEARNING STATE` with one ROLE sentence. A run without a programme has no such section, a project of a
    coaching type whose record could not be read included.
  - **One road.** A card comes by this ranking and this placement alone. No hook, summary section or type writes a card,
    or a text that does a card's work; what is Learning's own is the cut (COACHING_PLATFORM_RFC §5.3.7).
  - **The runs a course starts itself.** A run that is one moment and no other gets its one hint for certain, through the
    typed events of § 13: the last message into a silence (`week-of-silence`), the note in a long open pause
    (`long-pause-note`; the day task starts no such run yet, since Learning's box has no line for that row), the day a
    dated pause ends (`the-agreed-day-back`), the report of a call the learner spoke in (`call-report-in`). An ordinary
    day's message names no event: `message-lands-in-unfinished-talk_by_day-message_for_learning.md` is ranked there with
    the day's counted cards. A reminder gets no hint and costs no ranking. The general texts of a new project, an owner's
    return, a worker's result and the first turn after a fold are silenced in a course (they speak to the manager of a
    project); on a specialist's answer and on many items the general ones come as everywhere.
  - **The form of a card.** `Title:`, `When:`, `Rank:`, `List:`, for an added card `Added:`, a blank line, one paragraph. Neither the text nor the When line
    names a file, a tool or a skill, or leans on one language; what a sentence holds is a possibility, never an order.
  Other projects are not touched: no goal, area, work or case project can meet a listed card
  (`test_no_other_type_of_project_can_meet_a_listed_card`), and what a goal's run sends, keeps and places is pinned byte
  for byte (`tests/unit/composition/test_goal_hints_golden.py`). Why this shape:
  `decisions/learning_cards_one_cut_by_title.md`.
- **The lesson card and Learning's own event texts are deleted** (COACHING_PLATFORM_RFC §6.3 P5b1, with the session
  they read): `PlaybookEvent.LESSON_OPEN`, its card `events/lesson-open_for_learning.md`, and the type's variants
  `events/project-opened_for_learning.md`, `events/after-fold_for_learning.md` and
  `moments/back-after-pause_by_owner-message_for_learning.md` left `MOMENT_EVENT_OVERRIDES`. No Learning run happens in the gap: a Learning
  project is refused at creation and at reopen while no coaching programme is registered (§ 17).
- **The project block of a Learning project.** The generation-0 line names "the first session in project_skill" only
  when the skill text has a `## The first session` heading (`project_prompt._first_session_line`; Learning's has none).
  Under the pilot the turn note's header says the procedure is project_skill alone, without the clause on module
  procedures quoted since (`project_turn_note_header(type_text_only=)`, Smart passes it when it holds the pilot: the
  pilot's block never composes a module's text).

### 17. The coaching host seam (COACHING_PLATFORM_RFC §5.7)

The host knows the coaching kernel only through `src/domain/coaching_hooks.py` (wall rule 6: outside composition, the
kernel, the types and the tests, no file imports anything else of the kernel). Each hook is a callable injected alone
into the one host service that calls it, with a no-op default that answers as the host did before. Every hook has its
host call site (the first six since P8):

| # | Hook | Host | Today |
|---|---|---|---|
| 1 | `run_start(ProjectView, ProjectRun) -> RunStart(summary, cards, return_gap_days, handlers, finish, programme, summary_for, events, sitting_open, mode)` | Smart, after the history read and before the pilot's turn (`ProjectRunHooks.run_start`); `finish(RunEnd)` awaited once when the run ends | the kernel's part (`coaching_setup.coaching_run_hooks`, P11, P12) joined before Learning's (`coaching_setup.learning_run_hooks`, `coaching_hooks.joined_run_hooks`): the kernel binds the `coaching` tool's handler for a registered type's project, gives the turn summary and logs the run line at `finish`; Learning gives a spoken owner turn's note as the summary and `learner_record`'s handler bound to the run, with the course's lesson when the kernel bound a programme (`programme`, handed on as `ProjectRun.programme`, P16f) |
| 2 | `project_tools(ProjectView) -> (declaration, ...)` | Smart, after the general record tools (`ProjectRunHooks.project_tools`) | the kernel's `coaching` declaration for a registered type's project, then Learning's `learner_record` for a project with Learning's registries |
| 3 | `read_roots() -> (ReadRoot(folder, tree, pages), ...)` | `WorkspaceService(read_roots=)`, in place of `playbook`; `with_root` adds one | the pilot's `playbook/` root (§ 13), added by `with_playbook`; the kernel's `client/` (`ReadRoot.pages`: `ClientPages` read, listing, history, for the run's project only; `coaching_setup.with_client_root`, P12), added only when a type is registered |
| 4 | `reminder_fire(note, now) -> GateAnswer` (`run` · `hold`) | `ExecuteReminderTask(reminder_fire=)`, a project's reminder only (Flow 1 step 7) | the default runs every fire |
| 5 | `lifecycle(event, Project) -> Optional[LifecycleRefusal(reason)]` (`CREATED` · `CLOSED` · `REOPENED` · `BOUND`) | `ProjectCommandQueues.lifecycle`: after a create's files and before its record (with the record `ProjectSessionService.new_project` built, stored after the hook), in place of a close's release, before a reopen's write, and before an open project that exists already is given this channel (`BOUND`; not when it holds it already); a refusal stops a reopen or such a bind (`PROJECT_REOPEN_REFUSED` with its reason, nothing written) and is logged and ignored at a create and a close | Learning's part (`coaching_setup.learning_lifecycle`): a close releases the voice tutor's binding; it refuses nothing |
| 6 | `feed(Project, name) -> Optional[Feed(block, opening, tools, pace)]` | `VoiceCallSetupService(feed=, bound_project=)`, `name` the call's mode, asked only for the open project the voice binding names (`VoiceBoundProject`: `tutor_project` and the project store, no type named; with no feed nothing is read, a failed read runs the call unfed); a `pace` is the speed Lelik's voice starts at and goes back to (`decisions/lelik_voice_modes.md` § The speed of his voice) | Learning's part (`coaching_setup.learning_feed`): a tutor call on a Learning project, through `TutorCallService.call_context(project)` |
| 7 | `prompt_parts(user_id, Project) -> PromptParts(parts, holds, read_root)` | `ProjectPromptService(prompt_parts=)`, when a generation's block is built (§ 3) | the kernel's part (`coaching_setup.coaching_prompt_parts`, carried by `ProjectBasis.prompt_parts`): the no-op while no type is registered |
| 8 | `fold_records(user_id, Project, FoldMoment(now, since, zone)) -> FoldRecords(text, handoff)` | `ProjectFoldTask` (`FoldSideServices.records`), before the fold's call (§ 4) | the kernel's part (`coaching_setup.coaching_fold_records`, over the graph's one programme reader): the no-op while no type is registered |
| 9 | `fold_writes(user_id, Project, FoldMoment, (FoldWrite, ...)) -> FoldWritten(written, already, refused)` | `ProjectFoldTask` (`FoldSideServices.writes`), between the files and the cut (§ 4), for the types of `writes_at_fold` alone; never raises | the kernel's part (`coaching_setup.coaching_fold_writes`, over the kernel's one write and the types' halves): the no-op while no registered type brings a half |

- **Hook 1 and 2's carrier.** Smart and `UserAgentFactory` take one `ProjectRunHooks` pair (`AgentServices.project_run_hooks`,
  set by the graph). It also carries `hints_stay`, the types whose hints stay in the talk (§ 2): the kernel fills it from
  its registry (`CoachingRegistry.hints_stay`), and `build_projects` gives the session service the same set. `writes_at_fold` rides with it, the types whose
  fold writes to their records: in a project of one, Smart says how the owner's words of the turn came
  (`TURN_SPOKEN_METADATA_KEY`) and the handler stores it (`ProjectTurnDraft.spoken`: True a voice note's transcript, False
  typed, and only when the stored text is those words and nothing beside them; absent when not known, and the field is
  then not written, so every other project's turns are the documents they were). `ProjectView` is the project's slug, type and composed registries; `ProjectRun` is the run's user,
  whether the owner is in it, its context (read, never written), the skill names (the skills whose body the run's history
  shows in this generation, `visible_skill_names` over the neutralised history, which Smart now reads before hook 1), `hints_given` (the hint cards
  whose text that history still shows, each with the instant of the newest turn it came with, `turn_hints.hints_given`;
  empty for a type whose hints do not stay),
  `seq` (the next seq of that history read, 0 when unknown; P12) and `record`, the host's binding of a record write to the run (its `WorkspaceCall`, slug and record day, written through
  the run's workspace session, so a type's tool keeps the lock and the order of the general record tools); None when the
  run writes no record (no registries, no workspace). Since P11 it also carries the user's `zone`, the `run_origin`, the
  project's `generation`, the number of its first own turn (`begins`, the session's `active_from_seq`) and `serial`, the host's binding of any handler to the run's workspace session
  (`workspace_tools.serialized`: the session's lock taken first, the call shielded), which the kernel's `coaching` tool
  is bound through, so its items land in the order the model wrote them among the workspace commands. `skills_loaded`
  answers, when asked, the skills the run itself has loaded so far with `use_skill` (one set per execution, shared with
  that tool's handler), so the kernel can note a write by a step whose text is in neither place. The declarations of hook 2 are added on every run of the project, right
  after `catalogue` and `learning`, and the host filters none (RFC §5.7 row 2: from the type and template only; one
  tool list per generation; Learning's part gives none without the words ledger's writer), each answered by hook 1's
  handler of its name (none: the engine answers an unknown tool), and they join the record tools that refuse a
  workspace text write to their registries. `RunStart.summary` lines end the owner's words, each keyed with `wrap_system`;
  once the prefix is known, Smart puts `RunStart.summary_beside(block_holds)` of the frame it sends in their place, so a
  type whose keys stand in the project block (hook 7) can say in its summary what is newer than that block; none of it is
  stored or cached.
  `events` are what the run was started for, in the playbook's words (§ 13); `cards` are the run's code signals and `return_gap_days` the owner-return gap the pilot's `begin` reads (None: the
  `OWNER_RETURN_GAP_DAYS` knob). `finish` gets `RunEnd.skills_loaded`, the skills the run's own `use_skill` results
  showed (`skill.skill_bodies_in` over the run's tool activity; none when the run raised), and `RunEnd.answers`; a
  failure there is logged.
- **A room of its own** (`own_room`, `TypeDescriptor.own_room`, filled from `CoachingRegistry.own_room`; Learning;
  decision `decisions/course_own_room.md`): Smart sends the runs of such a type one short start prompt: the profile
  `smart_course` with the type's answer keys in its output format, the hand-over tool
  (`src/infrastructure/hand_over_tool.py`), the type's own skills, the standing directives and location without life facts,
  no `draft_skill` and no awaiting-answers list. Chosen by the type alone, so it is one prefix for every run kind, with the
  pilot or without it. Two prompt documents ship by upload before the code: the profile and `OUTPUT_FORMAT_JSON_COURSE`;
  without either every turn of the type fails before a model call. Smart's side: Smart map, "A room of its own".
- **The answer keys of a type** (`src/domain/answer_field.py`; decision `decisions/project_type_answer_key.md`; the
  coaching kernel declares one, `sitting_state`, for a type whose sittings have a plan: Learning). `ProjectRunHooks.answer_fields` maps a project type to its `AnswerField`s (name, description); the
  kernel's part or a type's own may declare one, `joined_run_hooks` joins them by type, and a name in use in the answer
  object or declared twice refuses startup. For a type with keys, every Smart run of its projects asks for them,
  required and never empty, in the response schema after the note's keys, and in a system-prompt block after the
  project block (`render_answer_fields`; Claude's only carrier; in a room of its own the profile's output format carries
  them instead); both are in the prefix, so a new or reworded key
  rebuilds a running generation's prefix once, through the schema's digest, while a change of the block's own wording
  needs a raise of `PREFIX_VERSION`. With no keys the schema, the prompt and `prefix_key` are what they are without the
  seam. `RunEnd.answer(name)` says what came of a key: `GIVEN` with the value (scrubbed with the turn's key), `MISSING`
  (a reply without it), `NO_REPLY` (silent, failed, only work dispatched, or an attempt another provider took over), or
  `NOT_ASKED` when the schema the run sent does not require it (a stored prefix from before the key, sent when the
  account reads failed). A missing or wrong-typed key costs neither the reply nor the turn note; a value that breaks
  the answer's JSON (an unescaped quote, a cut) costs all three: the raw text goes out, as for any answer that cannot
  be read. In every project run an answer that is one object of the note's and the type's keys alone is an empty reply
  (`extract_note(silent_keys=)`, logged `outcome=keys_only`): silence where it is allowed, the empty-answer failure
  elsewhere. The value is the model's text of any length; the hook cuts and checks it. The core stores the value
  nowhere of its own, and the stored `answer` is the reply alone; the native items, and a held reply's call in the tool
  activity, keep the model's answer as sent, key included, as they do for the turn note. The fold and the keep-alive
  resend the frame, key included, and read nothing of it.
- **A type's own record tools are data.** A type's `template.yaml` names its tools and the registry roles each writes
  (`tools:`); the loader carries it as `TypePackage.tool_roles`, `ProjectPackages.type_tool_roles` merges the loaded
  types' and refuses at startup a tool that takes a general tool's name or role, or a role two tools claim, and `compose`
  stamps the tool on the ledger (`LedgerFile.tool`). `record_tool_for` reads the stamp first, then the general table
  (`GENERAL_TOOL_ROLES`: `catalogue`, `learning`); `WorkspaceService.catalogue_record` writes the general tools only.

**The template flags and the host's refusals** (generic: no type is named in the host). Learning's template sets
`coaching: true` (P5a), `mode_owner: coaching` and `writer: tool` on its words ledger (P5b2) and on `topics.md` (P16f); no other shipped template
sets any of them. Each flag is read on the path below.

| Flag (in `template.yaml`) | Parsed onto | Read by |
|---|---|---|
| `coaching: true` (the pack) | `TypePack.coaching` | `compose_child_template` refuses the type as a subproject's (a `TemplateError`, so a proposal opening such a part is rejected), as `REFUSED_MODULES` refuses a module; `ProjectPackages.coaching_refusal`, below; the skill filter's coaching class, below |
| `mode_owner: coaching` (the pack; only with `coaching: true`) | `TypePack.mode_owner` | `ProjectPackages.mode_refusal`: `$project mode` (`PROJECT_MODE_REFUSED`), the specialist's mode proposal (`propose_mode`, `ProjectDraftRejected`) and its save refuse to change the mode; creation needs none (`starting_mode_problem`), a mode typed in the command is the first entry; the project block says the programme sets it (`render_project_block(programme_mode=)`) |
| `writer: tool` (a registry with fields) | `LedgerFile.writer` (`tool_written`), kept through composition by `ledger_mapping` | `WorkspaceService._refuse_tool_registry`: create, str_replace and insert on the registry are refused in every run, whatever record tools the run declares (`project_catalogue_texts.tool_registry_write_refused`); the fold and the record tools are not text writes and keep their rules |

- **Registered or refused.** `ProjectPackages.registered_coaching_types` is the set composition puts on the packages
  (`project_setup.REGISTERED_COACHING_TYPES`: Learning). A project of a coaching type
  outside it is refused at creation (`_create_project`: `PROJECT_CREATE_REFUSED`, for the command and for a proposal's
  save alike) and at reopen (`bind_here(reopen=True)`: `PROJECT_REOPEN_REFUSED`, the project stays closed and unbound),
  before anything is written and with no store read.
- **The coaching class.** A system skill's `project_types` may name `coaching` (`project_template.COACHING_CLASS`;
  `Skill` accepts it beside the type values): `SkillService.list_skills` lists it in a run of any type whose pack says
  `coaching: true` (`coaching_types`, from the packages through `ProjectRegistryGuard.coaching_types` in the service
  container), and nowhere else. A text of a coaching type's programme says `programme: true` in its frontmatter (only
  beside `project_types`): `SkillService` drops it at startup unless a type it is scoped to is registered
  (`registered_coaching_types`, from the same guard), so no
  project is offered step texts that name a tool it does not have.
- **`status_owner: coaching`** (COACHING_PLATFORM_RFC §5.4.5, P13; `project_template.ProjectTemplate.status_owner`,
  composed from a pack's `status_owner` on a pack that says `coaching: true`, Learning's): the Passport's `status:`
  line is the coaching programme's mirror. The fold carries the line the Passport already says through
  (`project_fold._shown_status`) and refuses a fold whose `status` differs (`STATUS_UNKNOWN`, "kept by its coaching
  programme ... leave status out"); only the closing fold sets the outcome, as for any project. The one writer is
  `ProjectCommandService.passport_status_writer(user_id, slug, status)`, the public face of `_set_passport_status`
  (origin `STATUS_ORIGIN`, `background:project_status`): it reads the project (none, or a failed read: logged, nothing
  written), writes the line in the live `state.md` and the snapshot only when it differs, and leaves a Passport with no
  status line yet (never folded) alone; a failure is logged, never raised. The kernel's status mirror is its caller.
- **Not built here.** The coaching class in the moment filters. Learning's cards are about teaching a language and carry
  their type in the file name (`_for_learning`), so they need no class; it waits for a card meant for every coaching
  type (COACHING_PLATFORM_RFC §5.5.6).

## Invariants and traps

- **An exact model comes only from a project's type, and is never stored.** The record keeps the provider, the tier and
  the effort. `project_execution_override`, the one resolution Smart's turn, the fold, the keep-alive and the coaching
  plan checker share, asks the type for its model at every run (`AgentContextBuilder.type_model`, composition's
  `coaching_setup.type_model`; the type travels beside the setting as `PROJECT_TYPE_KEY`), so a deploy or the type's
  environment knob moves all its projects at once. It applies while the project is on the provider and tier the type
  starts on; any other choice of the owner runs the tier's model. The tier still sets the clock, the cost row, the
  fallback and a rotation.
- **A type's model the provider does not know never locks a project.** A 404 about a model, or a 400 that
  says it does not exist (`names_unknown_model`; a missing file or a limit of the model is neither), sends the same call to the tier's model of the same provider (`tier_model_name` of the
  context, `BaseAgent._call_llm`), with an ERROR line `llm_model_unknown` and the client-error alert every time. The
  fold and the keep-alive step the same way, so they read the cache of the model that answers. A turn answered so keeps
  no native items, and its log lines and metadata name the model that answered (`SmartResponseAgent._answered_by`).

- **One prefix per generation, whatever runs the request** (RFC §5.3,
  `decisions/project_prefix_frozen_per_generation.md`). Every Smart run on a project session (an owner turn, a late
  answer, a project reminder, an external-task delivery, a draft event, a daily email review in a workroom, a
  tutor call's review) sends the generation's stored prefix (§ 3); the fold and the keep-alive re-send the last
  kept frame, the owner's turn's or a background one's (§ 10), which is that prefix;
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
  **One exception:** a run on a setting of its own (`RUN_EXECUTION_KEY`, unequal to the project's; today the first
  try of a course's call review) sends the prefix it assembled, claims none and leaves no request frame, so the stored
  one stays as the next run of the project reads it (`decisions/course_call_review_on_openai.md`).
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
  the project's setting with the cache lifetime of the run (§ 10), so a project's budget follows its pinned model. The owner's main Smart model pin never applies there (`apply_model_pin=False`): the project's provider and tier decide the model. An unreadable project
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
  signal is stored nowhere (nothing works one out since P5b1, § 16); the tutor call never writes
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
  gap knob is every type's gap; a gap the run's start hands in outranks it.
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
- `src/domain/coaching_types/learning/word_schedule.py`, `src/domain/coaching_types/learning/ledger_rules.py`
  and `src/services/coaching_types/learning/tutor_call_service.py` — the Learning type's word clock, its words line's rules
  and the tutor call.
