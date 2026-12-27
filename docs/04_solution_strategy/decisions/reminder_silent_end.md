# A reminder turn that ends with no reply is a silent success

**Date:** 2026-11-29
**Status:** Built
**Scope:** `ExecuteReminderTask` (`src/services/execute_reminder_task.py`), `UserNotificationService.notify`,
`SmartResponseAgent`, `extract_structured_response`.

## Decision

A reminder may be conditional ("only when something changed"). When its condition is not met the right outcome is that
the user hears nothing. A reminder turn that ends with no reply (an empty `full_response`, no widget, table or file) is
therefore a success: status `silent`, one info line, the fire stamped delivered, a one-time note deleted, a recurring
note kept. No ops alert, no "reminder did not run" notice.

## Why

Before, a conditional reminder could never stay silent: the default `notify()` framing said only "inform the user", so
the model always wrote something, and when it did end empty the task raised an alert and told the owner the reminder
"did not run and will not be retried", which was false: it ran and had nothing to say.

## What stays

- `turn_cap_final` and `failed_final` keep the notice and the error line; the retryable 500 path is unchanged.
- Every other background path (daily email review, deep-research notice, drive reconnect notice) keeps "empty answer
  final" plus the ops alert (`claude_deliver_response_string_tool.md`).

## Enforcement

- Framing: the reminder passes `REMINDER_FRAMING_SUFFIX` as `framing_suffix`. It says the reply is a chat message, that
  the user set the condition so they hear only when it is met, and how to end with nothing sent.
- Silence-allowed flag: `notify()` puts `silence_allowed` in the message context for `NotificationKind.REMINDER`, and for a
  run of which nothing is posted whatever it answers (`post=False`, a coaching programme's plan run).
  Smart then skips promoting text written beside an empty terminal answer to the reply (narration such as "condition not
  met" would otherwise be sent) and logs the empty end at INFO (`silent_end`) instead of ERROR, and `notify()` logs it at INFO
  too; a failure of any other kind, or an empty end nobody allowed, stays a WARNING there. The returned
  `EMPTY_ANSWER_ERROR` failure is unchanged: the task reads it.

## Rejected

Keeping the alert for reminders: it would fire twice a day per watch on a correct outcome and bury real alerts.
