<!-- human-doc
about:
  src/handlers/worker_handler.py
  src/handlers/agent_worker_handler.py
  src/web/main_service_routes.py
  src/web/worker_oidc_verifier.py
  src/web/indexer_worker_app.py
  src/adapters/gcp_task_queue.py
  src/adapters/firestore_task_claim_store.py
  src/services/task_dispatch_service.py
  src/services/disabled_task.py
  src/services/user_notification_service.py
  src/infrastructure/notification_sla.py
  src/domain/worker_task.py
  src/domain/cloud_task_delivery.py
  src/domain/notify_result.py
  src/ports/task_queue.py
  src/ports/task_claim_store.py
  src/composition/worker_setup.py
  src/composition/background_jobs_setup.py
  indexer_main.py
  job_main.py
-->
# Background work

## What it is for

A lot of what the system does has no chat turn behind it: thinking about what the user said earlier, firing a reminder,
writing the morning mail review, indexing a drive, building a document that takes minutes, renewing a connection before
it expires. This block is how that work is triggered, delivered, protected against being done twice, and bounded in time.

It does not decide what each piece of work does. Those are the jobs of their own blocks (consolidation, reminders, email,
drive indexing). This block is the road they all travel on.

## How it fits

Two Google Cloud services start work. Cloud Scheduler is the clock: on a rhythm it sends a small tick that says "look for
due work". Cloud Tasks is the queue: it carries one unit of work to the service, retries it if the service asks, and
spreads it out. A tick usually does not do the work itself. It finds what is due and puts one queued task per piece of
work, so one slow user cannot hold up the others.

Everything arrives at one entry on the main service, the worker entry, and is dispatched by task type to the block that
owns it. The drive indexer is a separate service with its own queue and its own entry, because it parses hostile files
and must not share a process or an identity with the main service. Deep research is the one kind of work that runs as a
Cloud Run Job: it takes far longer than a request may, and it gets its own container.

When the work has something to tell the user, it goes out through the one notification service, to the channel where
the request began, else the primary channel, else the last one the user was active in (see
[delivery and notifications](../delivery_and_notifications/README.md)).

Where each piece of this runs, and why the services are split as they are, is told in
[topology](../../07_deployment/TOPOLOGY.md). The schedule itself and the full list of task types are in
[the schedulers procedure](../../07_deployment/SCHEDULERS.md).

## How it works

1. **A tick or a task arrives.** Scheduler ticks come with a Google identity token. So do queued tasks. The entry checks
   the token in the application itself. The service has to stay open to the internet, because it also hosts the chat
   webhooks, sign-in callbacks, the Cabinet and the MCP server, so the worker entry protects itself. With no identity
   configured it refuses every call in the cloud and opens only on a developer's machine.
2. **The delivery is claimed by its name.** Queues deliver at least once, and sometimes twice at the same moment. The
   first delivery writes a claim under the task's name. A second delivery of the same task finds the claim and answers
   "duplicate" without running anything. If the first attempt failed in a way that asks for a retry, its claim is
   released so the retry can run. If the claim store itself is down, the task runs anyway: a duplicate is better than a
   lost task.
3. **It is dispatched by type.** One registry maps a task type to the code that handles it. An unknown type is refused.
   A feature whose dependencies are not wired is registered as disabled and gives its usual refusal, never a crash. A
   locked user's tasks are dropped quietly, not retried (see [account security](../account_security/README.md)).
4. **The answer tells the queue what to do.** A failure answer asks for a retry. A success or a refusal ends the task.
   A handler asks for a retry only when running again is safe.
5. **A turn that started is final.** Reminders and the morning review run a whole model turn, which may already have
   sent messages, written to a task list or started a document. If such a turn fails, the system does not run it again:
   the outcome is recorded, and for a reminder the owner is told once that it did not run. Only a failure before the
   turn even began, such as having no channel to talk to, is retried.
6. **Time is budgeted by purpose.** Each kind of notification has its own time budget, and a reminder's budget grows
   with how demanding the reminder is. The queue's own deadline for a task is derived from that budget, so raising a
   budget raises the matching transport limit with it. A task that can run longer than the default deadline must say
   so when it is queued, or the queue will cut it mid-run and retry the whole thing.
7. **Rhythm comes from stored state, not from names.** A task name only prevents two near-simultaneous copies. It is
   never a promise of "once a day". Whether a daily thing has run today is recorded as data.
8. **Asynchronous specialists use the same road.** When Smart hands a slow job to a specialist (a document, an image, a
   long analysis), it is queued as a task and the finished result is delivered to the channel that asked.

## Principles and what must never break

- **Work must be safe to run twice.** The infrastructure promises at least once, never exactly once. Every handler is
  either idempotent or protected by a claim, a stored mark or a deterministic id.
- **A retry may only repeat what has not happened yet.** This is why a started turn is final. Repeating it would send a
  second message or create a second document.
- **A duplicate is better than a lost task.** When the protection itself fails, the work still runs.
- **The entry never trusts the network.** No identity, no work.
- **Each runtime has its own identity.** The main service, the indexer, the relay and the research job run under
  separate service accounts, and the identity that may start drive work cannot start work on the main service. A
  compromised file parser must not be able to impersonate the scheduler.
- **A fan-out never costs a user their turn.** A failure in the second pass of a tick, such as sending notices, does not
  prevent the work already queued.
- **Silence is a result, not an error.** A tick whose feature is not configured answers that it is disabled instead of
  failing, so it does not raise an alert on every beat.
- **Cloud Run stops giving CPU once a response is sent.** Work started inside a request and left running after the
  answer will stall. Anything that must outlive a request is queued.

## Decisions behind it

- [Cloud Tasks, not Cloud Run Jobs, for routine background work](../../04_solution_strategy/decisions/cloud_tasks_vs_jobs.md):
  why a job per reminder would cost more than it saves, and why deep research is the exception.
- [Worker OIDC verification](../../04_solution_strategy/decisions/worker_oidc_and_docx_sandbox.md): why the entry checks
  the caller in the application.
- [Task dedup by claim](../../04_solution_strategy/decisions/worker_task_dedup.md): the duplicate incident and the claim
  rule.
- [A background turn that started is final](../../04_solution_strategy/decisions/background_turn_started_is_final.md).
- [Per-tier time budgets](../../04_solution_strategy/decisions/notification_sla_per_tier.md).
- [One service account per runtime](../../04_solution_strategy/decisions/runtime_service_accounts.md).
- [Notification delivery refactor](../../10_rfcs/NOTIFICATION_DELIVERY_REFACTOR_RFC.md).

## Where to start reading

- `src/handlers/worker_handler.py`: the claim and the dispatch by task type.
- `src/composition/worker_setup.py`: where the task types are registered.
- `src/web/worker_oidc_verifier.py`: the identity check at the entry.
- `src/adapters/gcp_task_queue.py`: how work is queued, named and given a deadline.
- `src/infrastructure/notification_sla.py`: the time budgets.
- `src/services/user_notification_service.py`: where results go.
- `docs/07_deployment/SCHEDULERS.md`: the task-type map and the Scheduler jobs.
