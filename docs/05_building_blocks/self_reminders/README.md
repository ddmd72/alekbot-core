<!-- human-doc
about:
  src/agents/notes_agent.py
  src/domain/agent_note.py
  src/domain/reminder_alert.py
  src/domain/literal_notice.py
  src/domain/local_time.py
  src/ports/agent_note_port.py
  src/ports/recurrence_port.py
  src/adapters/firestore_agent_note_adapter.py
  src/adapters/dateutil_recurrence_adapter.py
  src/services/reminders_service.py
  src/services/execute_reminder_task.py
  scripts/prompt/migrate_reminder_rrule_tokens.py
-->
# Self-reminders

## What it is for

A self-reminder is a **deferred instruction the bot writes to itself**. When its time comes, the instruction runs as a
full turn of [Smart](../smart_orchestrator/README.md), with all of Smart's tools, in the owner's own channel, so Smart
sees that channel's history. The turn is started by the system, not by anything the owner typed, and it does not wait for
the owner to speak first.

That is what makes "in two hours, check the flight" and "every morning, brief me" work. The owner sees a reminder as a
schedule; underneath it is an instruction to a capable agent that may look things up, act, and decide whether there is
anything worth saying.

Each reminder has two texts. A short label shows in compact lists. The instruction is the full context and the only part
the fired turn receives, so whoever writes it must make it self-contained.

What it is not:
- It is not the owner's task list. Personal tasks live in [personal tasks](../personal_tasks/README.md).
- It is not memory. The bot never writes memory itself; see [memory](../memory/README.md) for how the messages of a fired
  turn are treated.
- It has no delivery mechanism of its own. Whatever the turn says is delivered through the common route in
  [delivery and notifications](../delivery_and_notifications/README.md).

## How it fits

- **Creating and editing** goes through a dedicated specialist that Smart delegates to in plain language. The owner can
  also see and edit reminders in the [Cabinet](../user_cabinet/README.md).
- **Firing** is a background job: a scheduler ticks, due reminders are claimed, and each fire becomes its own queued
  task. See [background work](../background_work/README.md) and the scheduler procedures in
  [SCHEDULERS](../../07_deployment/SCHEDULERS.md).
- **Time budget** for a fire scales with how complex the reminder's work is, so a one-line nudge gets a short clock and a
  deep investigation a long one.
- A reminder can name a [workspace file](../agent_skills_workspace/README.md) that the fired turn works on.
- A reminder set in a project's workroom about that project belongs to the project
  ([project channels](../../10_rfcs/PROJECT_CHANNELS_RFC.md) §5.8): it fires in that workroom and its run continues the
  project's conversation, on the project's model setting. Any other reminder, and a project's reminder whose project no
  longer has a channel, fires in the owner's main channel as before. A project's workroom does not change another
  project's reminders. The set, updated and deleted notices of a change made in a project's workroom (by the owner, or
  by a run there) are posted in that workroom, since every project message stays in the project's channel; a change
  made anywhere else notifies the main channel as before. A project's log file can never be a reminder's workspace
  file.
- A reminder's run is one of the few entries allowed to hand work to an outside worker; see
  [external task queue](../external_task_queue/README.md). The owner approved the reminder when it was set.

## How it works

1. **Creating.** Smart sees the active reminders in its prompt (in the main chat; a project's channel does not show
   them) and delegates a change in natural language. The specialist reads the active reminders itself, so a change asked
   for in a project's channel works the same way. The specialist runs a small tool loop to create, update or delete, and can fix a refused call in the same run. Its
   answer to Smart is written by code from what was stored: every change with its name, time and schedule, every
   failure, then the model's short note on what code cannot know. Every change sends the owner a
   transparency notice that shows the instruction literally, byte for byte. A reminder needs no confirmation, because
   the owner sees exactly what was stored, and Smart may also set one at Lelik's request.
2. **Time.** A time without a zone is the owner's wall-clock time in the owner's time zone. A wall time the clocks skip is
   refused, never guessed.
3. **Schedule.** A repeating reminder is a calendar-standard recurrence rule anchored at the next fire. The rule owns the
   schedule: the time the model proposes only means "not before", and the first fire is the rule's first occurrence
   after it. A rule that is too frequent for the scheduler to honour is rejected.
4. **Firing.** On each tick, due reminders are **claimed first**. A repeating one moves to its next occurrence; a
   one-time one is marked as fired. Only a won claim enqueues a fire. Occurrences missed during an outage are skipped, not
   replayed.
5. **Delivering one fire.** The task re-reads the reminder and builds an alert that tells the model this is its own
   earlier intent, which reminder it is, and what its schedule is, and invites it to act on anything of value. The turn
   runs on the owner's Smart.
6. **Outcomes.** A turn that never started is retried. Once the turn has started, every outcome is final. A turn that ends
   with nothing to say is a success: a conditional reminder may end silently. If a turn fails or hits its cap with
   nothing sent, the owner is told once that the reminder did not run. A one-time reminder is deleted last.

"Until X happens" is not part of the schedule. It is written into the instruction, and the run that sees X deletes the
reminder.

## Principles and what must never break

- **A fire runs at most once.** Claiming is done before enqueueing, and the claim is the deduplication: two scheduler
  ticks cannot produce two fires. A crash after the turn started but before it was stamped can re-run it on a retry; that
  is a known, accepted residual.
- **A started turn is final.** A retry would repeat actions the turn already took, so only a failure before the turn
  started is retried.
- **The owner's wall clock governs.** "Daily at nine" stays nine across daylight-saving changes. A rule that needs the
  thirty-first skips short months rather than clamping.
- **Rules are open-ended by design.** A rule with a count or an end date is rejected. If a reminder should stop, the
  instruction says when, and the run decides.
- **One reminder, one schedule.** Any repeat pattern is one note with one rule, never several notes.
- **The scheduler's rhythm and the minimum repeat interval are one contract.** Change one and the other must change
  with it.
- **The rule is shown raw to models and phrased for people.** Prompts carry the exact rule so models can quote and edit
  it; owner-facing notices and the Cabinet describe it in words.
- **Reminder text is shown, not obeyed.** Notices carry the model's words literally; the platform shows them and
  executes nothing in them.
- **The deadline for a fire is set by the wiring.** If it were left to a default, a long fire could be cut and the
  whole turn retried.

## Decisions behind it

- [Proactive self-reminders RFC](../../10_rfcs/PROACTIVE_SELF_REMINDERS_RFC.md): the original design; its schedule model
  has been superseded.
- [Notification delivery refactor RFC](../../10_rfcs/NOTIFICATION_DELIVERY_REFACTOR_RFC.md): the split into claim, enqueue
  and deliver.
- [Reminders: recurrence-rule schedules](../../04_solution_strategy/decisions/reminder_rrule_schedules.md): the current
  schedule model, the minimum interval and the no-replay rule.
- [Per-tier SLA for notifications](../../04_solution_strategy/decisions/notification_sla_per_tier.md): why the budget
  scales with complexity.
- [A reminder may end silently](../../04_solution_strategy/decisions/reminder_silent_end.md).
- [Task deduplication](../../04_solution_strategy/decisions/worker_task_dedup.md) and
  [a started background turn is final](../../04_solution_strategy/decisions/background_turn_started_is_final.md).

## Where to start reading

1. `src/services/reminders_service.py`: the scheduler tick and the claim.
2. `src/services/execute_reminder_task.py`: one fire, its outcomes and its retry rules.
3. `src/agents/notes_agent.py`: create, update and delete, including how the schedule is snapped to the rule.
4. `src/adapters/dateutil_recurrence_adapter.py`: rule validation and wall-clock expansion.
5. `src/adapters/firestore_agent_note_adapter.py`: the transactional claims.
6. `src/domain/reminder_alert.py`: what the fired turn is told.
