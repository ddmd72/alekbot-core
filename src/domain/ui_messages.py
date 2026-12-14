"""
Platform-agnostic status types and default messages.
"""
from enum import Enum


class StatusType(Enum):
    """Semantic status types for conversation processing."""
    THINKING = "thinking"
    SEARCHING_MEMORY = "search_memory"
    SEARCHING_WEB = "search_web"
    PROCESSING_FILE = "processing_file"
    ERROR = "error"


class UIMessage(Enum):
    """Fixed single-string UI messages resolved via LocalizationPort.

    Values are keys into each locale module's UI_STRINGS dict. Entries may be
    str.format templates (e.g. UNKNOWN_COMMAND uses ``{command}``).
    """
    RESPONSE_READY = "response_ready"
    RESPONSE_TRUNCATED_SUFFIX = "response_truncated_suffix"
    EMPTY_MODEL_RESPONSE = "empty_model_response"
    UNKNOWN_COMMAND = "unknown_command"
    NEW_TOPIC_ACK = "new_topic_ack"
    NEW_TOPIC_NO_EFFECT = "new_topic_no_effect"
    COMMANDS_HELP = "commands_help"
    COMMANDS_HELP_TITLE = "commands_help_title"
    SOURCES_HEADING = "sources_heading"
    CONSOLIDATION_STARTED = "consolidation_started"
    # A request Lelik sent during a call failed after the call stopped waiting for it.
    VOICE_REQUEST_FAILED = "voice_request_failed"
    # $skill command family (save/list/delete a custom skill).
    SKILL_USAGE = "skill_usage"
    SKILL_SAVED = "skill_saved"
    SKILL_DRAFT_NOT_FOUND = "skill_draft_not_found"
    SKILL_NOT_SAVED = "skill_not_saved"
    SKILL_LIST_HEADER = "skill_list_header"
    SKILL_LIST_EMPTY = "skill_list_empty"
    SKILL_SYSTEM_HEADER = "skill_system_header"
    SKILL_DELETED = "skill_deleted"
    SKILL_NOT_FOUND = "skill_not_found"
    SKILL_BUILT_IN = "skill_built_in"
    SKILL_UNAVAILABLE = "skill_unavailable"
    # skill_preview delivery (ConversationHandler._deliver_item) — no MessageContext there,
    # language comes from the response_channel instead (see _ui_string_for_language).
    SKILL_PREVIEW_FILE_TITLE = "skill_preview_file_title"
    SKILL_PREVIEW_DELIVERY_FAILED = "skill_preview_delivery_failed"
    # skill_preview: model-written reference files + change summary (delivery C, Task 7).
    SKILL_PREVIEW_REF_FILE_TITLE = "skill_preview_ref_file_title"
    SKILL_LIST_FILES = "skill_list_files"
    SKILL_CHANGE_NEW = "skill_change_new"
    SKILL_CHANGE_NEW_UPLOAD = "skill_change_new_upload"
    SKILL_CHANGE_CHANGED = "skill_change_changed"
    SKILL_CHANGE_CHANGED_UPLOAD = "skill_change_changed_upload"
    SKILL_CHANGE_REMOVED = "skill_change_removed"
    SKILL_CHANGE_UNCHANGED = "skill_change_unchanged"
    # Memory facts the owner confirms (MEMORY_FACT_CONFIRMATION_RFC): preview + $memory command.
    MEMORY_PREVIEW_FILE_TITLE = "memory_preview_file_title"
    MEMORY_PREVIEW_HEADER = "memory_preview_header"
    MEMORY_PREVIEW_DELIVERY_FAILED = "memory_preview_delivery_failed"
    MEMORY_USAGE = "memory_usage"
    MEMORY_SAVED = "memory_saved"
    MEMORY_DRAFT_NOT_FOUND = "memory_draft_not_found"
    MEMORY_UNAVAILABLE = "memory_unavailable"
    # External tasks (EXTERNAL_TASK_QUEUE_RFC §5.3): the literal receipt, `$task send` and its replies; the Slack Send
    # button on the command message, whose press gets the same replies.
    EXTERNAL_TASK_HELD = "external_task_held"
    EXTERNAL_TASK_QUEUED_FROM_REMINDER = "external_task_queued_from_reminder"
    EXTERNAL_TASK_ID_LINE = "external_task_id_line"
    EXTERNAL_TASK_USAGE = "external_task_usage"
    EXTERNAL_TASK_SENT = "external_task_sent"
    EXTERNAL_TASK_NOT_FOUND = "external_task_not_found"
    EXTERNAL_TASK_UNAVAILABLE = "external_task_unavailable"
    EXTERNAL_TASK_SEND_BUTTON = "external_task_send_button"
    # Owner notes on drive files (DRIVE_FILE_NOTES_RFC §4.8): the `$drive-notes` command's own replies (part C). The
    # request, erased and partial replies are part A's DRIVE_NOTE_ERASE_* strings, rendered by drive_note_receipt.
    DRIVE_NOTES_USAGE = "drive_notes_usage"
    DRIVE_NOTES_UNAVAILABLE = "drive_notes_unavailable"
    DRIVE_NOTES_NONE = "drive_notes_none"
    DRIVE_NOTES_NO_SUCH_REQUEST = "drive_notes_no_such_request"
    # The Slack confirm button on a command confirmed by code (domain/confirm_command.py): one label per family; a press
    # gets the command's own replies.
    CONFIRM_SAVE_FACTS_BUTTON = "confirm_save_facts_button"
    CONFIRM_SAVE_SKILL_BUTTON = "confirm_save_skill_button"
    CONFIRM_ERASE_NOTES_BUTTON = "confirm_erase_notes_button"
    # Long-running turns (LONG_RUNNING_TURNS_RFC §3, §5.3–5.7).
    LONG_TURN_NOTICE = "long_turn_notice"
    LATE_ANSWER_PREFIX = "late_answer_prefix"
    LONG_TURN_FAILED = "long_turn_failed"
    LONG_TURN_CANCELLED = "long_turn_cancelled"
    LONG_TURN_LOST = "long_turn_lost"
    # User drive receipts (USER_DRIVE_RFC §4.10) — destructive actions only.
    DRIVE_DELETED_FILE = "drive_deleted_file"
    DRIVE_DELETED_FOLDER = "drive_deleted_folder"
    DRIVE_REPLACED = "drive_replaced"
    DRIVE_DELETE_FAILED = "drive_delete_failed"
    DRIVE_REPLACE_FAILED = "drive_replace_failed"
    DRIVE_MIRROR_WRITE_REFUSED = "drive_mirror_write_refused"   # the Step 1 guard (USER_DRIVE_INDEXING_RFC §27.9.8)
    # The transcript mirror's files on the user's drive (USER_DRIVE_INDEXING_RFC §27.9.1, §27.9.10; D49): the read-me
    # of `_Transcripts`, the file header's labels and managed line, and the four stub sentences. Folder names are
    # fixed in every language (D49: `_Transcripts`, `Archive`, `Long paths`), so none is localized here. Counts use
    # `{n}`, the stub sentences `{duration}`; all go through `str.format`.
    DRIVE_TRANSCRIPTS_README = "drive_transcripts_readme"
    DRIVE_TRANSCRIPT_OPEN_RECORDING = "drive_transcript_open_recording"
    DRIVE_TRANSCRIPT_MANAGED_LINE = "drive_transcript_managed_line"
    DRIVE_TRANSCRIPT_DURATION_MINUTES = "drive_transcript_duration_minutes"
    DRIVE_TRANSCRIPT_SPEAKERS_ONE = "drive_transcript_speakers_one"
    DRIVE_TRANSCRIPT_SPEAKERS_MANY = "drive_transcript_speakers_many"
    DRIVE_TRANSCRIPT_STUB_NO_SPEECH = "drive_transcript_stub_no_speech"
    DRIVE_TRANSCRIPT_STUB_TOO_LONG = "drive_transcript_stub_too_long"
    DRIVE_TRANSCRIPT_STUB_TOO_LARGE = "drive_transcript_stub_too_large"
    DRIVE_TRANSCRIPT_STUB_NO_AUDIO = "drive_transcript_stub_no_audio"
    # Deep research report copy to the user's drive (decisions/deep_research_drive_copy.md): the drive
    # folder's name per UI language, and the one line that follows the delivered report's link.
    DEEP_RESEARCH_DRIVE_FOLDER = "deep_research_drive_folder"
    DEEP_RESEARCH_DRIVE_COPIED = "deep_research_drive_copied"
    DEEP_RESEARCH_DRIVE_NOT_CONNECTED = "deep_research_drive_not_connected"
    DEEP_RESEARCH_DRIVE_COPY_FAILED = "deep_research_drive_copy_failed"
    # Files the bot cannot open (USER_DRIVE_INDEXING_RFC §26.2, D33): the fan-out's notice. The count and the fix
    # only; the paths travel in the attached list, so no file name is ever part of the chat text.
    DRIVE_INACCESSIBLE_NOTICE = "drive_inaccessible_notice"
    DRIVE_INACCESSIBLE_LIST_TITLE = "drive_inaccessible_list_title"
    # The one chat notice of a Cabinet disconnect (decisions/disconnect_purge_24h.md): `{what}` is DATA_DELETION_GMAIL or
    # DATA_DELETION_DRIVE (with `{name}`, the drive's name), `{hours}` the hours left. A lost grant has its reconnect notice.
    DATA_DELETION_NOTICE = "data_deletion_notice"
    DATA_DELETION_GMAIL = "data_deletion_gmail"
    DATA_DELETION_DRIVE = "data_deletion_drive"
    # A reminder fire that ended final with nothing sent: not re-run (`execute_reminder`); `{name}` is the note text.
    REMINDER_NOT_RUN = "reminder_not_run"
    # The refused wake-up of a worker (EXTERNAL_TASK_QUEUE_RFC §5.8): `{label}` and the closed `WakeRefusal` `{code}`.
    EXTERNAL_TASK_WAKE_REFUSED = "external_task_wake_refused"
    # Slack message dropped after the session stayed busy through every re-queue (s1b AB2).
    MESSAGE_NOT_PROCESSED_BUSY = "message_not_processed_busy"
    # The memory review's question and its replies (Facts S4 plan §3.17, P2-3). These twenty-eight are also the label set
    # of `fact_review_language`: a language without UI strings gets a checked model-written copy under the same keys.
    MEMORY_REVIEW_QUESTION = "memory_review_question"
    MEMORY_OPTION_STILL_TRUE = "memory_option_still_true"
    MEMORY_OPTION_ENDED = "memory_option_ended"
    MEMORY_OPTION_NEVER = "memory_option_never"
    MEMORY_OPTION_DONT_KNOW = "memory_option_dont_know"
    MEMORY_REPLY_HINT = "memory_reply_hint"
    MEMORY_ANSWER_NOTED = "memory_answer_noted"
    MEMORY_REPLY_NOTED = "memory_reply_noted"
    MEMORY_ALREADY_ANSWERED = "memory_already_answered"
    MEMORY_FACT_CHANGED = "memory_fact_changed"
    MEMORY_QUESTION_CLOSED = "memory_question_closed"
    MEMORY_DIGEST_HEADER = "memory_digest_header"
    MEMORY_DIGEST_FOOTER = "memory_digest_footer"
    MEMORY_DIGEST_ARCHIVED = "memory_digest_archived"
    MEMORY_DIGEST_INVALIDATED = "memory_digest_invalidated"
    MEMORY_REVIEW_QUESTION_HAPPENED = "memory_review_question_happened"
    MEMORY_REVIEW_QUESTION_RENEWED = "memory_review_question_renewed"
    MEMORY_REVIEW_QUESTION_PAID = "memory_review_question_paid"
    MEMORY_OPTION_HAPPENED = "memory_option_happened"
    MEMORY_OPTION_NOT_HAPPENED = "memory_option_not_happened"
    MEMORY_OPTION_RENEWED = "memory_option_renewed"
    MEMORY_OPTION_NOT_RENEWED = "memory_option_not_renewed"
    MEMORY_OPTION_NOT_NEEDED = "memory_option_not_needed"
    MEMORY_OPTION_PAID = "memory_option_paid"
    MEMORY_OPTION_NOT_PAID = "memory_option_not_paid"
    MEMORY_DIGEST_HISTORY_HEADER = "memory_digest_history_header"
    MEMORY_DIGEST_INVOICES_HEADER = "memory_digest_invoices_header"
    MEMORY_DIGEST_INVOICES_CABINET = "memory_digest_invoices_cabinet"
    # Profile questions (FACT_PROFILE_RFC §4.7): the question line of each kind, the two options only they have, and the
    # note that a reply in words could not be read (the form that is read, by kind), and the date question's own reply hint.
    MEMORY_PROFILE_PLACE_QUESTION = "memory_profile_place_question"
    MEMORY_PROFILE_PERSON_QUESTION = "memory_profile_person_question"
    MEMORY_PROFILE_DATE_QUESTION = "memory_profile_date_question"
    MEMORY_OPTION_KEEP_AS_WRITTEN = "memory_option_keep_as_written"
    MEMORY_OPTION_NOT_LISTED = "memory_option_not_listed"
    MEMORY_PROFILE_NOT_READ = "memory_profile_not_read"
    MEMORY_PROFILE_DATE_NOT_READ = "memory_profile_date_not_read"
    MEMORY_PROFILE_DATE_REPLY_HINT = "memory_profile_date_reply_hint"
    # Owner notes on drive files (DRIVE_FILE_NOTES_RFC §4.6, §4.8): the receipt's header per outcome, its classifier,
    # searchability and undo lines, and the erase request and outcome. Rendered by `domain.drive_note_receipt` only;
    # placeholders `{path}`, `{version}`, `{doc_type}`, `{areas}`, `{versions}`, `{count}`, `{minutes}`, `{erased}`,
    # `{left}`. The note's own text is never a template: the renderer appends it byte for byte.
    DRIVE_NOTE_SAVED = "drive_note_saved"
    DRIVE_NOTE_UNCHANGED = "drive_note_unchanged"
    DRIVE_NOTE_CLEARED = "drive_note_cleared"
    DRIVE_NOTE_NOTHING_TO_CLEAR = "drive_note_nothing_to_clear"
    DRIVE_NOTE_RESTORED = "drive_note_restored"
    DRIVE_NOTE_REDONE = "drive_note_redone"
    DRIVE_NOTE_RESTORED_EMPTY = "drive_note_restored_empty"
    DRIVE_NOTE_UNDO_REPEATED = "drive_note_undo_repeated"
    DRIVE_NOTE_TYPE = "drive_note_type"
    DRIVE_NOTE_AREAS = "drive_note_areas"
    DRIVE_NOTE_UNDO_HINT = "drive_note_undo_hint"
    DRIVE_NOTE_STATUS_SOON = "drive_note_status_soon"
    DRIVE_NOTE_STATUS_INDEXING_OFF = "drive_note_status_indexing_off"
    DRIVE_NOTE_STATUS_NOT_INDEXED = "drive_note_status_not_indexed"
    DRIVE_NOTE_STATUS_NO_CARD = "drive_note_status_no_card"
    DRIVE_NOTE_STATUS_ARCHIVED = "drive_note_status_archived"
    DRIVE_NOTE_STATUS_OTHER_DRIVE = "drive_note_status_other_drive"
    DRIVE_NOTE_ON_DRIVE = "drive_note_on_drive"
    DRIVE_NOTE_ERASE_REQUEST = "drive_note_erase_request"
    DRIVE_NOTE_ERASE_ALL_REQUEST = "drive_note_erase_all_request"
    DRIVE_NOTE_ERASED = "drive_note_erased"
    DRIVE_NOTE_ERASE_PARTIAL = "drive_note_erase_partial"
    DRIVE_NOTE_ERASE_ALL_PARTIAL = "drive_note_erase_all_partial"
    # Name of the drive Inbox subfolder that holds saved voice-call text files (VOICE_CALL_LIVE_TEXT_RFC §4.11).
    CALL_FILES_DRIVE_FOLDER = "call_files_drive_folder"
    # Title of a tutor call's file sent to its Learning project (the call page's "to the project" button).
    TUTOR_CALL_FILE_TITLE = "tutor_call_file_title"
    # Geo marks (GEO_MARKS_RFC §4.4–4.6): the `$geo` link line (`{minutes}`) and its label, the confirmation the bot
    # posts and keeps as the model message of the pair (`{address}`, `{accuracy}`, `{time}`), the refusals, and the
    # Slack page's strings (`GeoMarkService.page_strings`; the page fills `{address}` and `{accuracy}` itself).
    GEO_LINK_LINE = "geo_link_line"
    GEO_LINK_LABEL = "geo_link_label"
    GEO_SAVED = "geo_saved"
    GEO_SAVED_WITH_LANDMARKS = "geo_saved_with_landmarks"
    GEO_SAVED_NO_ADDRESS = "geo_saved_no_address"
    GEO_NOT_SAVED = "geo_not_saved"
    GEO_UNAVAILABLE = "geo_unavailable"
    GEO_BOUND_CHANNEL = "geo_bound_channel"
    # `$agent <type>` refused because the agent's intent is switched off for the user (CONFIG_OVERRIDE_HIERARCHY_RFC §3),
    # and the notice for a bound channel's turn refused for the same reason.
    AGENT_BIND_REFUSED = "agent_bind_refused"
    PROJECT_CHANNEL_BINDING_LOCKED = "project_channel_binding_locked"
    # `$agent off` / `$agent <type>` in a channel bound by someone else: only the one who bound it may ({name} when it
    # is known); a binding with no binder recorded may be changed only by the account's owner.
    AGENT_BINDING_BINDER_ONLY = "agent_binding_binder_only"
    AGENT_BINDING_BINDER_ONLY_UNNAMED = "agent_binding_binder_only_unnamed"
    AGENT_BINDING_OWNER_ONLY = "agent_binding_owner_only"
    # The project fold (PROJECT_CHANNELS_RFC §5.5). `$new` in the owner's project channel: the fold is queued ({slug}).
    # After a fold that repaired defects or kept an outside edit: {slug}, {count} and up to 20 `- <line>` {lines},
    # each one of the PROJECT_FOLD_WARN_* strings below. A fold that cannot run: no registry baseline, state and registries past
    # what one cut stores, the workspace full or a file too large ({slug}).
    PROJECT_FOLD_REQUESTED = "project_fold_requested"
    PROJECT_FOLD_WARNINGS = "project_fold_warnings"
    # One line of the warnings notice per repaired defect or skipped path (`- <line>`): fields are identifiers, paths
    # and quoted project text only.
    PROJECT_FOLD_WARN_ITEM_FIELDS = "project_fold_warn_item_fields"
    PROJECT_FOLD_WARN_HEADING_REWRITTEN = "project_fold_warn_heading_rewritten"
    PROJECT_FOLD_WARN_HEADING_REPEATED = "project_fold_warn_heading_repeated"
    PROJECT_FOLD_WARN_ID_DROPPED = "project_fold_warn_id_dropped"
    PROJECT_FOLD_WARN_SECTION_SHRANK = "project_fold_warn_section_shrank"
    PROJECT_FOLD_WARN_ITEM_MOVED = "project_fold_warn_item_moved"
    PROJECT_FOLD_WARN_ID_CANONICALISED = "project_fold_warn_id_canonicalised"
    PROJECT_FOLD_WARN_QUARANTINED_NO_ID = "project_fold_warn_quarantined_no_id"
    PROJECT_FOLD_WARN_QUARANTINED_ID_TAKEN = "project_fold_warn_quarantined_id_taken"
    PROJECT_FOLD_WARN_QUARANTINED_UNPARSED = "project_fold_warn_quarantined_unparsed"
    PROJECT_FOLD_WARN_LINE_UNPARSED_KEPT = "project_fold_warn_line_unparsed_kept"
    PROJECT_FOLD_WARN_RECORD_RESTORED = "project_fold_warn_record_restored"
    PROJECT_FOLD_WARN_ROW_RESTORED = "project_fold_warn_row_restored"
    PROJECT_FOLD_WARN_CODE_FIELD_INVALID = "project_fold_warn_code_field_invalid"
    PROJECT_FOLD_WARN_CODE_FIELD_CHANGED = "project_fold_warn_code_field_changed"
    PROJECT_FOLD_WARN_CONTRADICTION = "project_fold_warn_contradiction"
    PROJECT_FOLD_WARN_SKIP_INPUT_GONE = "project_fold_warn_skip_input_gone"
    PROJECT_FOLD_WARN_SKIP_DELETED = "project_fold_warn_skip_deleted"
    PROJECT_FOLD_WARN_SKIP_GONE_CHANGED = "project_fold_warn_skip_gone_changed"
    PROJECT_FOLD_WARN_SKIP_OUTSIDE_CHECKS = "project_fold_warn_skip_outside_checks"
    PROJECT_FOLD_WARN_SKIP_OUTSIDE_LOGS = "project_fold_warn_skip_outside_logs"
    PROJECT_FOLD_BLOCKED_BASELINE = "project_fold_blocked_baseline"
    PROJECT_FOLD_BLOCKED_SIZE = "project_fold_blocked_size"
    PROJECT_FOLD_BLOCKED_WORKSPACE = "project_fold_blocked_workspace"
    PROJECT_FOLD_STUCK = "project_fold_stuck"
    # `$project` (PROJECT_CHANNELS_RFC §5.6, §5.7 "Attaching"): one key per reply line the command service returns
    # (`domain/project_command.ProjectReply`). Fields: {slug}, {other} a slug; {template} a composition
    # (`goal + catalogue:kind=people + learning`); {types}, {modules} lists in backticks; {channel}, {old_channel} a Slack
    # channel id rendered `<#ID>`; {reason} English check text; {count} >= 1; {files}, {path}, {module}, {model},
    # {projects} (item lines), {type}, {word} (a reserved word: model, brief, rules).
    PROJECT_SLACK_ONLY = "project_slack_only"
    PROJECT_UNAVAILABLE = "project_unavailable"
    PROJECT_CHECK_FAILED = "project_check_failed"
    PROJECT_FAILED = "project_failed"
    PROJECT_USAGE = "project_usage"
    # `$project help`: the line after the usage that points to the guide's projects section; {url} the section's page
    # address (`...?lang=xx#projects`). PROJECT_HELP_GUIDE_FILE when no page is wired: it names `$guide` instead.
    PROJECT_HELP_GUIDE = "project_help_guide"
    PROJECT_HELP_GUIDE_FILE = "project_help_guide_file"
    PROJECT_SLUG_INVALID = "project_slug_invalid"
    PROJECT_DM_REFUSED = "project_dm_refused"
    PROJECT_GROUP_DM_REFUSED = "project_group_dm_refused"
    PROJECT_PUBLIC_REFUSED = "project_public_refused"
    PROJECT_SHARED_REFUSED = "project_shared_refused"
    PROJECT_PRIMARY_REFUSED = "project_primary_refused"
    PROJECT_NO_PRIMARY_REFUSED = "project_no_primary_refused"
    PROJECT_OTHERS_PRIMARY_REFUSED = "project_others_primary_refused"
    PROJECT_STILL_BOUND = "project_still_bound"
    PROJECT_LEFT_UNBOUND = "project_left_unbound"
    PROJECT_AGENT_CHANNEL_REFUSED = "project_agent_channel_refused"
    PROJECT_NOT_OWNER = "project_not_owner"
    PROJECT_CHANNEL_TAKEN = "project_channel_taken"
    PROJECT_TYPE_REQUIRED = "project_type_required"
    PROJECT_TYPE_UNKNOWN = "project_type_unknown"
    PROJECT_CREATE_REFUSED = "project_create_refused"
    PROJECT_FOLDER_TAKEN = "project_folder_taken"
    PROJECT_CREATED = "project_created"
    PROJECT_BOUND = "project_bound"
    PROJECT_MOVED = "project_moved"
    PROJECT_ALREADY_BOUND = "project_already_bound"
    PROJECT_MEMBERS = "project_members"
    PROJECT_MEMBERS_NONE = "project_members_none"
    PROJECT_ARGS_IGNORED = "project_args_ignored"
    PROJECT_HISTORY_HANDED_OFF = "project_history_handed_off"
    PROJECT_HISTORY_HANDOFF_FAILED = "project_history_handoff_failed"
    PROJECT_NOT_BOUND = "project_not_bound"
    PROJECT_STATUS = "project_status"
    PROJECT_SPEND = "project_spend"
    PROJECT_SPEND_NONE = "project_spend_none"
    PROJECT_INBOX_WAITING = "project_inbox_waiting"   # `$project` status: items wait in the inbox (PROJECT_INBOX_RFC A1)
    PROJECT_LIST = "project_list"
    PROJECT_LIST_ITEM = "project_list_item"
    PROJECT_LIST_NO_CHANNEL = "project_list_no_channel"
    PROJECT_LIST_EMPTY = "project_list_empty"
    PROJECT_LIST_PRIMARY_ONLY = "project_list_primary_only"
    PROJECT_LIST_NO_PRIMARY = "project_list_no_primary"
    PROJECT_ADD_FOLD_PENDING = "project_add_fold_pending"
    PROJECT_ADD_REFUSED = "project_add_refused"
    PROJECT_ADD_FILE_EXISTS = "project_add_file_exists"
    PROJECT_ADD_CHANGED = "project_add_changed"
    PROJECT_MODULE_ADDED = "project_module_added"
    PROJECT_UNBOUND = "project_unbound"
    PROJECT_UNBOUND_FOLD_NOT_QUEUED = "project_unbound_fold_not_queued"
    # `$project model|brief|rules`: no command, the owner says what he wants in the project's channel and is shown a
    # proposal (alek-ops design project_conversational_management.md, principle 4).
    PROJECT_TALK_INSTEAD = "project_talk_instead"
    # A proposal of the projects specialist (draft kinds `create` and `bind`): the notice's header by kind, its lines
    # ({reason} fields are model text, sent literally), the cost class words, the buttons, and the answers of its save.
    PROJECT_NEW_DRAFT_HERE = "project_new_draft_here"
    PROJECT_NEW_DRAFT_NO_CHANNEL = "project_new_draft_no_channel"
    PROJECT_NEW_TYPE_LINE = "project_new_type_line"
    PROJECT_NEW_MODULES_LINE = "project_new_modules_line"
    PROJECT_NEW_MODULES_NONE = "project_new_modules_none"
    PROJECT_NEW_MODEL_LINE = "project_new_model_line"
    PROJECT_COST_LOW = "project_cost_low"
    PROJECT_COST_MEDIUM = "project_cost_medium"
    PROJECT_COST_HIGH = "project_cost_high"
    PROJECT_COST_VERY_HIGH = "project_cost_very_high"
    PROJECT_COST_UNKNOWN = "project_cost_unknown"
    PROJECT_BIND_DRAFT = "project_bind_draft"
    PROJECT_CREATE_HERE_BUTTON = "project_create_here_button"
    PROJECT_CREATE_NO_CHANNEL_BUTTON = "project_create_no_channel_button"
    PROJECT_BIND_HERE_BUTTON = "project_bind_here_button"
    PROJECT_CREATED_NO_CHANNEL = "project_created_no_channel"
    PROJECT_PROPOSAL_STALE = "project_proposal_stale"
    PROJECT_PROPOSAL_EXISTS = "project_proposal_exists"
    PROJECT_PROPOSAL_NO_PROJECT = "project_proposal_no_project"
    PROJECT_PROPOSAL_CHANGED = "project_proposal_changed"
    # The projects specialist's changes of a project (draft kinds `attach`, `detach`, `model`, `unbind`): the notices
    # ({reason} and {trade_off} are model text, sent literally), the buttons, the answers of the save, the line the
    # next owner turn posts after a model switch, and the refusals of a re-attach and of a stale proposal.
    PROJECT_ATTACH_DRAFT = "project_attach_draft"
    PROJECT_DETACH_DRAFT = "project_detach_draft"
    PROJECT_MODEL_DRAFT = "project_model_draft"
    PROJECT_MODEL_FRESH_LINE = "project_model_fresh_line"
    PROJECT_UNBIND_DRAFT = "project_unbind_draft"
    PROJECT_ATTACH_BUTTON = "project_attach_button"
    PROJECT_DETACH_BUTTON = "project_detach_button"
    PROJECT_SWITCH_BUTTON = "project_switch_button"
    PROJECT_SWITCH_FRESH_BUTTON = "project_switch_fresh_button"
    PROJECT_UNBIND_BUTTON = "project_unbind_button"
    PROJECT_MODULE_REMOVED = "project_module_removed"
    PROJECT_MODEL_SWITCHED = "project_model_switched"
    PROJECT_MODEL_SWITCHED_FRESH = "project_model_switched_fresh"
    PROJECT_MODEL_FROM_NOW = "project_model_from_now"
    PROJECT_MODEL_NOT_SWITCHED = "project_model_not_switched"
    PROJECT_MODEL_SWITCHED_NOT_FRESH = "project_model_switched_not_fresh"
    PROJECT_RATIO_CLAUSE = "project_ratio_clause"
    PROJECT_PROPOSAL_MODULES_CHANGED = "project_proposal_modules_changed"
    PROJECT_PROPOSAL_MODEL_CHANGED = "project_proposal_model_changed"
    PROJECT_PROPOSAL_NOT_HERE = "project_proposal_not_here"
    PROJECT_CHANGE_FOLD_PENDING = "project_change_fold_pending"
    PROJECT_ADD_FILE_UNREADABLE = "project_add_file_unreadable"
    # A project's close (draft kind `archive`; {reason} is model text, sent literally; {outcome} is the type's status
    # word) and its reopen (a `bind` draft of a closed project): the notices, the buttons, the answers of the save, the
    # refusals of a closed project, and the closed projects of `$project list`.
    PROJECT_LIST_ARCHIVED = "project_list_archived"
    PROJECT_LIST_ARCHIVED_ITEM = "project_list_archived_item"
    PROJECT_CLOSE_DRAFT = "project_close_draft"
    PROJECT_CLOSE_BUTTON = "project_close_button"
    PROJECT_CLOSED = "project_closed"
    PROJECT_CLOSED_FOLD_NOT_QUEUED = "project_closed_fold_not_queued"
    PROJECT_IS_ARCHIVED = "project_is_archived"
    PROJECT_PROPOSAL_ARCHIVED = "project_proposal_archived"
    PROJECT_REOPEN_DRAFT = "project_reopen_draft"
    PROJECT_REOPEN_BUTTON = "project_reopen_button"
    PROJECT_REOPENED = "project_reopened"
    PROJECT_RENAME_DRAFT = "project_rename_draft"
    PROJECT_RENAME_BUTTON = "project_rename_button"
    PROJECT_RENAMED = "project_renamed"
    PROJECT_MODE_REQUIRED = "project_mode_required"
    PROJECT_NEW_MODE_LINE = "project_new_mode_line"
    PROJECT_MODE_DRAFT = "project_mode_draft"
    PROJECT_MODE_BUTTON = "project_mode_button"
    PROJECT_MODE_SET = "project_mode_set"
    PROJECT_MODE_REFUSED = "project_mode_refused"
    PROJECT_MODE_UNCHANGED = "project_mode_unchanged"
    PROJECT_STATUS_NO_MODE = "project_status_no_mode"
    PROJECT_STATUS_MODE = "project_status_mode"
    PROJECT_MODE_DRAFT_FIRST = "project_mode_draft_first"
    # A change of a project's subprojects (draft kinds `subproject`, `restructure`, `close_subproject`): the notice's
    # header and footer, one line per child opened (with its purpose and Brief), closed (with its summary), item moved
    # and item that stays, the buttons, and the answer of the save with the tree after it.
    PROJECT_STRUCTURE_DRAFT = "project_structure_draft"
    PROJECT_STRUCTURE_OPEN_LINE = "project_structure_open_line"
    PROJECT_STRUCTURE_PURPOSE_LINE = "project_structure_purpose_line"
    PROJECT_STRUCTURE_BRIEF_LINE = "project_structure_brief_line"
    PROJECT_STRUCTURE_CLOSE_LINE = "project_structure_close_line"
    PROJECT_STRUCTURE_MOVE_LINE = "project_structure_move_line"
    PROJECT_STRUCTURE_STAY_LINE = "project_structure_stay_line"
    PROJECT_STRUCTURE_THE_PROJECT = "project_structure_the_project"
    PROJECT_STRUCTURE_SAVED = "project_structure_saved"
    PROJECT_STRUCTURE_MOVES_AT_FOLD = "project_structure_moves_at_fold"
    PROJECT_STRUCTURE_TREE_EMPTY = "project_structure_tree_empty"
    PROJECT_SUBPROJECT_BUTTON = "project_subproject_button"
    PROJECT_RESTRUCTURE_BUTTON = "project_restructure_button"
    PROJECT_CLOSE_SUBPROJECT_BUTTON = "project_close_subproject_button"
    # A subproject's own changes and its listings (`$project mode S1 MODE`, `$project subprojects`, the status's
    # tree, the drafts of a part's mode and names): {parts} is a reply of one line per part; texts the model wrote
    # ({purpose}, {title}, the summary) are sent literally.
    PROJECT_SUBPROJECT_MODE_SET = "project_subproject_mode_set"
    PROJECT_SUBPROJECT_MODE_UNCHANGED = "project_subproject_mode_unchanged"
    PROJECT_SUBPROJECT_UNKNOWN = "project_subproject_unknown"
    PROJECT_SUBPROJECT_RENAMED = "project_subproject_renamed"
    PROJECT_STATUS_SUBPROJECTS = "project_status_subprojects"
    PROJECT_SUBPROJECT_LINE = "project_subproject_line"
    PROJECT_SUBPROJECT_BRIEF_AT_FOLD = "project_subproject_brief_at_fold"
    PROJECT_SUBPROJECT_MOVE_AT_FOLD = "project_subproject_move_at_fold"
    PROJECT_SUBPROJECTS_NONE = "project_subprojects_none"
    PROJECT_SUBPROJECTS_OPEN = "project_subprojects_open"
    PROJECT_SUBPROJECTS_NO_OPEN = "project_subprojects_no_open"
    PROJECT_SUBPROJECTS_CLOSED = "project_subprojects_closed"
    PROJECT_SUBPROJECT_CLOSED_LINE = "project_subproject_closed_line"
    PROJECT_SUBPROJECT_MODE_DRAFT = "project_subproject_mode_draft"
    PROJECT_SUBPROJECT_RENAME_DRAFT = "project_subproject_rename_draft"
    PROJECT_NEW_ALIASES_LINE = "project_new_aliases_line"
    # The project's one-sentence description ({description} is model text the owner saves, sent literally): a line of
    # the new-project and rename notices, and of the rename's answer when the save changed it.
    PROJECT_DESCRIPTION_LINE = "project_description_line"
    PROJECT_CLOSED_REMINDERS = "project_closed_reminders"
    PROJECT_CLOSED_REMINDER_ONCE = "project_closed_reminder_once"
    PROJECT_CLOSED_REMINDER_REPEATS = "project_closed_reminder_repeats"
    # A draft of a project's owner text (decision `project_owner_texts_by_draft.md`): the header of the literal notice
    # (by who drafted it), the reason line ({reason} is model text, sent literally), the part named ({heading} is the
    # template's Brief heading), the Save button, and every outcome of the save, by click or by `$project save`.
    PROJECT_TEXT_DRAFT_TURN = "project_text_draft_turn"
    PROJECT_TEXT_DRAFT_FOLD = "project_text_draft_fold"
    PROJECT_TEXT_REASON_LINE = "project_text_reason_line"
    PROJECT_TEXT_PART_BRIEF = "project_text_part_brief"
    PROJECT_TEXT_PART_RULES = "project_text_part_rules"
    PROJECT_DRAFT_SAVE_BUTTON = "project_draft_save_button"
    PROJECT_TEXT_SAVED = "project_text_saved"
    PROJECT_DRAFT_NOT_FOUND = "project_draft_not_found"
    PROJECT_TEXT_STALE = "project_text_stale"
    PROJECT_TEXT_NO_PROJECT = "project_text_no_project"
    PROJECT_DRAFT_REJECTED = "project_draft_rejected"
    PROJECT_DRAFT_UNAVAILABLE = "project_draft_unavailable"
    PROJECT_DRAFT_DELIVERY_FAILED = "project_draft_delivery_failed"
    PROJECT_DRAFT_FILE_FALLBACK = "project_draft_file_fallback"
    PROJECT_FOLD_WARN_DRAFT_DROPPED = "project_fold_warn_draft_dropped"
    # An owner turn in a project channel whose project record could not be read: no model runs (the project may pin
    # its execution), the owner is told and his message is kept unanswered.
    PROJECT_SETTINGS_UNREADABLE = "project_settings_unreadable"
    AGENT_BOUND_TURN_REFUSED = "agent_bound_turn_refused"
    GEO_DM_ONLY = "geo_dm_only"
    GEO_USE_TELEGRAM_PIN = "geo_use_telegram_pin"
    GEO_TELEGRAM_VENUE = "geo_telegram_venue"
    GEO_TELEGRAM_LIVE = "geo_telegram_live"
    GEO_PAGE_LOCATING = "geo_page_locating"
    GEO_PAGE_SAVED = "geo_page_saved"
    GEO_PAGE_SAVED_NO_ADDRESS = "geo_page_saved_no_address"
    GEO_PAGE_QUESTION_SENT = "geo_page_question_sent"
    GEO_PAGE_QUESTION_NOT_SENT = "geo_page_question_not_sent"
    GEO_PAGE_DENIED = "geo_page_denied"
    GEO_PAGE_DENIED_HOWTO = "geo_page_denied_howto"
    GEO_PAGE_UNAVAILABLE = "geo_page_unavailable"
    GEO_PAGE_RETRY = "geo_page_retry"
    GEO_PAGE_GONE = "geo_page_gone"
    GEO_PAGE_NOT_SAVED = "geo_page_not_saved"
    # A Cabinet sign-in from a device the user never signed in from (CABINET_DEVICE_SESSIONS_RFC §7.5, amended
    # 2026-12-14): {device} is line 1 of the devices list in vocabulary words ("Mac · Chrome"), {place} is ", City,
    # Country", ", Country" or empty.
    DEVICE_SIGN_IN_NOTICE = "device_sign_in_notice"
    # `$devices` and `$devices off` (CABINET_DEVICE_SESSIONS_RFC §7.5, §7.6).
    DEVICES_UNAVAILABLE = "devices_unavailable"
    DEVICES_USAGE = "devices_usage"
    DEVICES_LIST_HEADER = "devices_list_header"
    DEVICES_LIST_EMPTY = "devices_list_empty"
    DEVICES_LIST_LINE = "devices_list_line"
    # A `$devices` entry's second line (CABINET_DEVICE_SESSIONS_RFC §7.5, amended 2026-12-14): "signed in {date}"
    # ({date} is DEVICES_DATE with a month of DEVICES_MONTHS, twelve words split on spaces) and "active {age}".
    DEVICES_SIGNED_IN = "devices_signed_in"
    DEVICES_ACTIVE = "devices_active"
    DEVICES_DATE = "devices_date"
    DEVICES_MONTHS = "devices_months"
    DEVICES_LIST_FOOTER = "devices_list_footer"
    # The words of a `$devices` line (`device_line.DeviceLine`): the device and app when unknown, the app kinds, and how
    # long ago it was active ({n} where a count is shown).
    DEVICES_UNKNOWN = "devices_unknown"
    DEVICES_APP_BROWSER = "devices_app_browser"
    DEVICES_APP_HOME_SCREEN = "devices_app_home_screen"
    DEVICES_APP_LELIK = "devices_app_lelik"
    DEVICES_CALLS = "devices_calls"
    DEVICES_AGE_NOW = "devices_age_now"
    DEVICES_AGE_MINUTES = "devices_age_minutes"
    DEVICES_AGE_HOURS = "devices_age_hours"
    DEVICES_AGE_YESTERDAY = "devices_age_yesterday"
    DEVICES_AGE_DAYS = "devices_age_days"
    DEVICES_OFF_DONE = "devices_off_done"
    DEVICES_CHECKLIST = "devices_checklist"
    # A passkey added to or removed from the user's Cabinet sign-in (CABINET_DEVICE_SESSIONS_RFC §7.3, §7.5); {label} is
    # untrusted text.
    PASSKEY_ADDED_NOTICE = "passkey_added_notice"
    CAPTURE_KEY_ADDED_NOTICE = "capture_key_added_notice"     # an iPhone capture key: it can only send voice notes
    PASSKEY_REMOVED_NOTICE = "passkey_removed_notice"
    # An MCP connector approved on the consent page (`mcp_consent_app.py`); {client} is the client's registered name,
    # untrusted text.
    MCP_CONNECTOR_APPROVED_NOTICE = "mcp_connector_approved_notice"
    # A new chat account ({platform}: Telegram or Slack) or phone number linked in the Cabinet
    # (`ChannelLinkService.announce`); the notice names no id.
    CHAT_ACCOUNT_LINKED_NOTICE = "chat_account_linked_notice"
    PHONE_NUMBER_LINKED_NOTICE = "phone_number_linked_notice"
    # The facts PIN (CABINET_DEVICE_SESSIONS_RFC §7.7): set for the first time (with its duress code); removed; a reset
    # asked for ({platform_hint} is untrusted text, {time} is when it takes effect) and applied.
    FACTS_PIN_SET_NOTICE = "facts_pin_set_notice"
    FACTS_PIN_REMOVED_NOTICE = "facts_pin_removed_notice"
    FACTS_PIN_RESET_REQUESTED_NOTICE = "facts_pin_reset_requested_notice"
    FACTS_PIN_RESET_DONE_NOTICE = "facts_pin_reset_done_notice"
    # The account lock (§7.8), posted to every stored channel: by the duress code, by five wrong PINs in a row, or by
    # the system owner from the administration area (CONFIG_OVERRIDE_HIERARCHY_RFC §4.8).
    ACCOUNT_LOCKED_DURESS_NOTICE = "account_locked_duress_notice"
    ACCOUNT_LOCKED_PIN_ATTEMPTS_NOTICE = "account_locked_pin_attempts_notice"
    ACCOUNT_LOCKED_OPERATOR_NOTICE = "account_locked_operator_notice"
    # A `$<digits>` code in chat (§7.9): never echoing the code. No PIN set; the real PIN; a wrong code ({left}: the
    # attempts left); an account already locked; the check unavailable.
    FACTS_PIN_CHAT_NO_PIN = "facts_pin_chat_no_pin"
    FACTS_PIN_CHAT_REAL_PIN = "facts_pin_chat_real_pin"
    FACTS_PIN_CHAT_WRONG = "facts_pin_chat_wrong"
    FACTS_PIN_CHAT_LOCKED = "facts_pin_chat_locked"
    FACTS_PIN_CHAT_UNAVAILABLE = "facts_pin_chat_unavailable"
    # `$pin cancel` (§7.7): a pending reset cancelled; none pending; any other `$pin`.
    FACTS_PIN_RESET_CANCELLED = "facts_pin_reset_cancelled"
    FACTS_PIN_NO_RESET_PENDING = "facts_pin_no_reset_pending"
    FACTS_PIN_USAGE = "facts_pin_usage"
    # The memory inbox's notice after a triage that made new candidates (MCP_MEMORY_SUBMISSIONS_RFC §11): a count only,
    # never a candidate's text. `{source}` is the one outside assistant they all came from (untrusted text, the
    # registered client's name); without one, the generic wording names no source.
    MEMORY_INBOX_CANDIDATES = "memory_inbox_candidates"
    MEMORY_INBOX_CANDIDATES_FROM = "memory_inbox_candidates_from"
    # The owner inbox's chat surface (VOICE_NOTES_RFC §9.6, §9.7): the digest, its replies, the `$inbox` picker and status.
    # Posted literally to the chat, never to a model. `CABINET_WORD` and `ALL_WORD` are PARSED in a reply: one word each.
    OWNER_INBOX_DIGEST_HEADER = "owner_inbox_digest_header"
    OWNER_INBOX_REPLY_HINT = "owner_inbox_reply_hint"
    OWNER_INBOX_CABINET_WORD = "owner_inbox_cabinet_word"
    OWNER_INBOX_ALL_WORD = "owner_inbox_all_word"
    OWNER_INBOX_OPTION_ACCEPT = "owner_inbox_option_accept"
    OWNER_INBOX_OPTION_DEFER = "owner_inbox_option_defer"
    OWNER_INBOX_OPTION_RETRY = "owner_inbox_option_retry"
    OWNER_INBOX_OUTCOME_ACCEPTED = "owner_inbox_outcome_accepted"
    OWNER_INBOX_OUTCOME_DEFERRED = "owner_inbox_outcome_deferred"
    OWNER_INBOX_OUTCOME_DISCARDED = "owner_inbox_outcome_discarded"
    OWNER_INBOX_OUTCOME_EXPIRED = "owner_inbox_outcome_expired"
    OWNER_INBOX_OUTCOME_REPLACED = "owner_inbox_outcome_replaced"
    OWNER_INBOX_OUTCOME_PROCESSING = "owner_inbox_outcome_processing"
    OWNER_INBOX_OUTCOME_GONE = "owner_inbox_outcome_gone"
    OWNER_INBOX_FAILED_LINE = "owner_inbox_failed_line"
    OWNER_INBOX_SUMMARY_LINE = "owner_inbox_summary_line"
    OWNER_INBOX_MORE_LINE = "owner_inbox_more_line"
    OWNER_INBOX_TYPE_VOICE_NOTE = "owner_inbox_type_voice_note"
    OWNER_INBOX_TYPE_MEMORY_SUBMISSION = "owner_inbox_type_memory_submission"
    OWNER_INBOX_REPLY_APPLIED = "owner_inbox_reply_applied"
    OWNER_INBOX_REPLY_STALE = "owner_inbox_reply_stale"
    OWNER_INBOX_REPLY_REFUSED = "owner_inbox_reply_refused"
    OWNER_INBOX_REPLY_CUT = "owner_inbox_reply_cut"
    OWNER_INBOX_REPLY_FORM = "owner_inbox_reply_form"
    OWNER_INBOX_PICKER_PROMPT = "owner_inbox_picker_prompt"
    OWNER_INBOX_PICKER_OK_LABEL = "owner_inbox_picker_ok_label"
    OWNER_INBOX_PICKER_PLAIN_HINT = "owner_inbox_picker_plain_hint"
    OWNER_INBOX_PICKER_NOTHING_WAITING = "owner_inbox_picker_nothing_waiting"
    OWNER_INBOX_PICKER_PROCESSING = "owner_inbox_picker_processing"
    OWNER_INBOX_PICKER_DONE = "owner_inbox_picker_done"
    OWNER_INBOX_PICKER_NOTHING_NEW = "owner_inbox_picker_nothing_new"
    OWNER_INBOX_PICKER_PICK_ONE = "owner_inbox_picker_pick_one"
    OWNER_INBOX_PICKER_FORM = "owner_inbox_picker_form"
    OWNER_INBOX_STATUS_LINE = "owner_inbox_status_line"
    OWNER_INBOX_STATUS_NO_RUN = "owner_inbox_status_no_run"
    OWNER_INBOX_STATUS_NONE = "owner_inbox_status_none"
    OWNER_INBOX_USAGE = "owner_inbox_usage"
    OWNER_INBOX_UNAVAILABLE = "owner_inbox_unavailable"
    OWNER_INBOX_BOUND_CHANNEL = "owner_inbox_bound_channel"
