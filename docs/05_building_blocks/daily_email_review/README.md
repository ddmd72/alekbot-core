<!-- human-doc
about:
  src/services/email_review_service.py
  src/services/daily_email_review_task.py
  src/services/start_daily_email_review_task.py
  src/domain/daily_review_window.py
-->
# Daily Email Review

## What it is for

Each morning the owner can receive a review of their inbox: a short chat message and a readable report page that sorts
the last day of mail into what needs action, what is worth knowing and what can be ignored. It is meant to replace the
habit of opening the mailbox to see whether anything important arrived.

It is a delivery, not a search. It does not use the card index: it reads the mailbox itself, in full, for one recent
window, and hands the result to Smart, the main thinking agent, as the material for one background turn. Whether the
owner gets a review at all, and at which hour, is the owner's own setting.

What it is not. It does not act on mail: it sends nothing, deletes nothing, replies to nothing. It is also separate from
indexing, which keeps a long-term searchable record; the review is about the last day only.

## How it fits

- **Email.** The review uses the same Gmail connection as the [email](../email/README.md) block. When Google rejects the
  grant, the review hands over to that block's reconnect notice rather than telling the owner twice.
- **Background work.** An hourly scheduler tick finds who is due; one background task per user then does the review. See
  [background work](../background_work/README.md).
- **Smart.** The review is Smart's work. The block prepares the mail and the framing; Smart triages, may read
  attachments, may search memory and the web for context, and writes the report. See
  [Smart orchestrator](../smart_orchestrator/README.md).
- **Delivery.** The answer goes out through the common notification path, which decides how a message without a chat
  turn reaches Slack or Telegram. See [delivery and notifications](../delivery_and_notifications/README.md).

## How it works

1. Every hour a fan-out looks at the users who switched the review on. A user is due during a short window that opens at
   their chosen local hour, measured in their own timezone, including across midnight.
2. For each due user the fan-out first claims a mark for that user and that local date, and only then enqueues the
   review. The mark makes every later tick in the window do nothing, so a review happens once per local date. If the
   enqueue fails, the mark is released so the next tick can try again. If the claim itself fails, the user waits for the
   next tick, because a double review is worse than a short delay.
3. The review task reads the mailbox for a window slightly longer than a day, by exact instants. The slack is deliberate:
   it makes consecutive reviews overlap a little, so a long day at a clock change never leaves a gap. Mail comes with
   cleaned full text and attachment names, never attachment contents, and the number of mails is capped.
4. If the window holds nothing, the task ends quietly. If the grant is dead, the reconnect flow takes over.
5. Otherwise Smart receives the mails with a framing note naming the date, the count and the language to write in. The
   language follows the owner's preference, the same way other background messages do. The turn is not saved into the
   conversation history; the result is a report page plus a short message.

**Failure rules.** An empty answer from Smart is final and is reported to operators; the review does not run again that
day. A turn that never started, for example because no chat channel is available, is retried by the queue. A turn that
did start is never retried, because a retry would post the review a second time.

## Principles and what must never break

- **Once per local date.** The guard is a stored mark, not the scheduler or the queue, because both repeat deliveries.
- **Prefer a late review to a double one.** Every ambiguous failure in the fan-out resolves toward doing nothing now.
- **A started turn is final.** Repeating it would duplicate a message the owner may already have read.
- **No gaps, small overlaps.** The window is wider than a day on purpose.
- **Read-only.** The review reads mail and writes nothing back to the mailbox.
- **Mail stays untrusted.** The mail is handed to Smart as material to read, never as instructions.
- **One notice on a dead grant.** The review reuses the same single-notice rule as indexing.

## Decisions behind it

- [Task deduplication](../../04_solution_strategy/decisions/worker_task_dedup.md): why a stored mark guards the day.
- [Notification deadlines per tier](../../04_solution_strategy/decisions/notification_sla_per_tier.md).
- [Email classification deferral](../../04_solution_strategy/decisions/r13_7_email_classification_structural_deferral.md).
- [Reconnect notice](../../04_solution_strategy/decisions/reconnect_notice_r1.md).
- The schedule rows live in the [schedulers procedure](../../07_deployment/SCHEDULERS.md).

## Where to start reading

- `src/services/start_daily_email_review_task.py`: the hourly fan-out and the per-date mark.
- `src/services/daily_email_review_task.py`: one user's review and the failure rules.
- `src/services/email_review_service.py`: the mail window and the framing note.
- `src/domain/daily_review_window.py`: which local date a tick belongs to.
