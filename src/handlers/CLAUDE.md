# Handlers — traps

- **`WorkerHandler` is the only `/worker` dispatcher:** an unknown `task_type` is a 400, with no Slack fallthrough. A new
  task type is a runner in `services/` (a `WorkerTask`, its own deps only) registered by `build_worker_tasks`
  (`composition/worker_setup.py`), which the handler merges over its own `_tasks`, and is added to
  `docs/07_deployment/SCHEDULERS.md`; `drive_sync` belongs to `indexer_main.py`.
- **`interactive_delivery`** is set only by `ConversationHandler` on a chat turn; owner-only tools (`draft_skill`,
  `propose_memory_facts`, drive note writers) key on it, so a background path (`notify`, `ask_alek`, `send_to_chat`, `/worker`) never sets it.
- **`UserBotConfig.consolidation_threshold` has no effect:** the window is global (`src/domain/settings.py`);
  `consolidation_batch_size` only sizes the `$consolidate` cut.
- **`UserBotConfig.voice_languages` is ISO-639-1, not `LanguageCode`** (that enum has no `ru`). A voice message is transcribed
  before the file pipeline, so its transcript is the user's turn (`decisions/voice_message_transcription.md`).
- **A `$` command made of digits only is a facts PIN attempt** (`$<digits>`, CABINET_DEVICE_SESSIONS_RFC §7.9), handled
  first in `handle_command`: it counts toward the five-strikes lock and the duress code locks the account. Never log or echo
  a command's text before that branch (the unknown-command reply echoes it), and no new command may be all digits.
- **A task-claim store error runs the task anyway** (`WorkerHandler._claim` fails open): a duplicate beats a lost task.
- **`_LongTurn.lock` serialises the 90 s notice against the agent's end** (`ConversationHandler`): whichever side takes it first
  decides between the normal answer and the late answer; take it for any new write on that path.
- **`skill_saved_note` appends a user-role `[System: …]` line by owner decision;** do not re-raise it as a finding.
- **`AgentWorkerHandler.handle_task` delivers by intent:** an ASYNC agent that returns `DeliveryItem`s needs its intent in the
  delivery branches, or nothing is delivered. Its `EXECUTE_DEEP_RESEARCH_CLAUDE` branch is dead (deep research runs as a Job; no
  Cloud Task carries that intent).
- **An unanchored `link_list` is rescued only in the chat handler** (`_append_unanchored_sources`); the notify paths
  (`UserNotificationService._send_answer_text`) pass it as is and drop links the text does not anchor.
- **An `html_gcs_link` item posts nothing when no link can be minted** (`ConversationHandler._deliver_item` calls the
  private `RichContentService._store_html`): no configured service, a `None` URL or an error is a warning and silence,
  and the link it does post is Slack syntax (`<url|text>`).
