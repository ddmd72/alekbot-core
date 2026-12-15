# Decision: the chat carries conversation only — no reports, receipts or "was it you?" notices

**Date:** 2026-12-14
**Status:** Accepted (owner); implemented on `feat/quiet-chat`.
Human docs: docs/05_building_blocks/delivery_and_notifications/README.md, docs/05_building_blocks/drive_search/README.md, docs/05_building_blocks/account_security/README.md, docs/05_building_blocks/remote_mcp_server/README.md, docs/05_building_blocks/user_drive/README.md, docs/05_building_blocks/voice_companion/README.md, docs/05_building_blocks/self_reminders/README.md, docs/05_building_blocks/fact_lifecycle/README.md, docs/05_building_blocks/memory_search/README.md, docs/05_building_blocks/deep_research/README.md
User guide: none — the guide and the capability catalog never say that any removed notice is sent
**Context:** over time the bot had grown a
layer of service messages in the owner's chat: receipts for what the system had just done, weekly reports, and notices
asking "was this you?" after a sign-in. None of them answers anything the owner said.

## Decision

The chat carries three things and nothing else:

1. **Conversation** — the owner speaks, the bot answers.
2. **Results the owner asked for** — a document, a report, a deep-research answer, a reminder's firing.
3. **Calls to action** — a question waiting for the owner, a command to confirm, a problem the owner must fix.

A report of what the system did, a receipt and a "not you?" notice are none of these. They are removed **at the source**:
the send is deleted together with its helper, its UI strings and its locale keys. There is no "quiet" flag and no
per-notice setting. Log lines and Cabinet records are kept.

## Removed

| Notice | Where it was sent (pre-change) |
|---|---|
| Reminder set / updated / deleted | `src/agents/notes_agent.py` (`_notify`) |
| Receipt of a task queued inside a reminder run | `src/infrastructure/external_task_tools.py`, `UserNotificationService.post_task_receipt` |
| The Lelik call summary posted to the chat (the history pair stays) | `UserNotificationService.notify_call_summary`, now `record_call_summary` |
| "Calling you back now" | `src/web/voice_webhook_app.py` |
| Drive note receipts (the erase request stays) | `UserNotificationService.notify_drive_note_receipt`, `render_drive_note_receipt` |
| Drive file replace / delete receipts | `src/infrastructure/drive_operations.py` |
| New Cabinet sign-in notice | `src/services/device_session_service.py` (`_announce`) |
| Passkey / capture key added or removed | `src/services/passkey_service.py` |
| Connector approved | `src/web/mcp_consent_app.py` |
| Chat account / phone number linked | `src/web/user_cabinet_app.py`, `src/services/channel_link_service.py` |
| Facts PIN set / removed | `src/services/facts_pin_service.py` |
| The weekly fact-review digest | `src/services/fact_review_service.py` (step 14) |
| "From this message: model" | `src/services/project_draft_event_task.py`, `src/handlers/conversation_handler.py` |
| The deep-research drive-copy line | `src/handlers/agent_worker_handler.py` |

## Kept

Call answer copies, reminder firings, reconnect / deletion-deadline / unreadable-drive-files / worker-URL-refused notices,
memory candidates waiting, fact-review **questions**, the facts-PIN "reset requested" notice (and the reset-done line),
account locked, failure notices of ordered things (deep research, document, errand, video, a reminder that did not run),
language change, the `$consolidate` outcome, owner-requested deliveries, the drive note **erase request** (a confirm
command is a call to action), and the receipt of a task held for the owner's confirmation (`$task send <code>`).

## Where the information still lives

| Was in the chat | Now |
|---|---|
| Reminder set / updated / deleted | the answer to the owner's own request in the same turn; the Cabinet's reminders; the workspace file |
| Task queued in a reminder run | the Cabinet's task list; the task's completion alert |
| Call summary | the call note in session history (the next turn and the next call read it) and the Cabinet's call record; the memory-inbox path is unchanged |
| Drive note and file receipts | the item's card in the Cabinet; the model's history line keeps the note's ref so "undo that" works |
| Sign-in, passkey, connector, link, PIN notices | Cabinet Devices, passkeys, connectors and link pages; the log lines |
| Weekly digest | each fact's trail and state in the Cabinet's Memory page; the invoice digest questions in the Cabinet group |
| Model line | the project's status; the project settings |
| Drive-copy line | the file on the drive; the log (a failed copy is logged at ERROR) |

## Alternatives considered

- **A per-notice setting** ("quiet mode", one toggle per notice kind). Rejected by the owner for simplicity: every toggle
  is a settings surface, a default, a test matrix and a doc row, and most owners would never find the right switch. The
  rule is one sentence; a setting would turn it into a menu.
- **A separate feed** (an "activity" channel or a Cabinet inbox that receives the same messages). Rejected: the
  Cabinet already holds the records, and a second delivery path is the same noise one click away.

## Security trade-off (accepted by the owner)

Two of the removed notices were security controls:

1. **The new-sign-in and passkey / connector / link / PIN notices** told the owner about a change to the account's
   access, so a stranger's action did not stay silent (CABINET_DEVICE_SESSIONS_RFC §7.5).
2. **The reminder receipt** showed the *full instruction* of a task queued inside a reminder run. It was the control
   against an injected reminder: a reminder that a hostile text had planted could queue work, and the receipt was where the
   owner would see it. `external_task_confirmation_and_alerts.md` required it, and the security review (A1 register,
   item 8) counted on it. **The owner removed this control.** A task queued in a reminder run now leaves no trace in
   the chat; the completion alert and the Cabinet remain.

What remains against both: the Cabinet pages (Devices, passkeys, connectors, tasks), the kill switch (`$devices off`),
the account lock, and the log lines of every one of these events. The owner accepts that an unauthorised sign-in or a
planted reminder is now found by looking, not by being told.

## Consequences

- The plumbing that served only the removed notices is deleted with them, not kept as dead code: the fact-review digest
  (`claim_digest`, `mark_digest`, `release_digest`, `mark_undigested`, `timeout_histories`, the `undigested_since` and
  `last_digest_at` state fields, `fact_review_digest.py`, the `MEMORY_DIGEST_*` keys, `digest_due`, `iso_week_of`), the
  project `model_notice` flag with `claim_model_notice` and the `announce` argument of `set_execution`, and the
  deep-research copy outcome strings (the copy service now returns nothing).
- The notification service is no longer injected into `DeviceSessionService`, `PasskeyService`, `ChannelLinkService`
  or `create_voice_webhook_blueprint`; `FactReviewService` lost `cabinet_url` and `person_cards`, and
  `ProjectDraftEventTask` its store.
- Stored documents stay readable: a review state with the retired digest fields loads (the model ignores extra fields),
  and a project record with `model_notice` loads (a `before` validator drops it).
- The Lelik call event in history now says the note "was not posted to the user's chat".
- Tests of a removed notice are deleted; a test that asserts a notice is not posted stands in its place, one per area.

## Revise when

The owner misses one of these messages; restore **that one notice** at its source, not a general switch.
