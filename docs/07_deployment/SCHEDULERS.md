<!-- living-doc
audited: 2026-12-21
covers:
  src/handlers/worker_handler.py
  src/composition/worker_setup.py
  src/web/worker_oidc_verifier.py
  src/domain/worker_task.py
  src/domain/cloud_task_delivery.py
  src/adapters/gcp_task_queue.py
  src/ports/task_queue.py
  src/services/task_dispatch_service.py
  src/adapters/firestore_task_claim_store.py
  src/ports/task_claim_store.py
  src/services/disabled_task.py
  src/services/billing_daily_summary_task.py
  src/services/deep_research_failed_task.py
  src/services/geo_mark_turn_task.py
  src/services/external_task_timer_task.py
  src/services/external_task_delivery_task.py
  src/services/external_task_wake_task.py
  src/services/memory_inbox_sweep_task.py
  src/services/memory_inbox_triage_task.py
  src/services/memory_inbox_final_task.py
  src/services/owner_inbox_worker_tasks.py
  src/domain/memory_inbox_task_keys.py
  src/services/project_fold_task.py
  src/services/project_fold_scheduler.py
  src/domain/project_fold_task_keys.py
  src/services/project_keepalive_task.py
  src/services/project_keepalive_scheduler.py
  src/domain/project_keepalive.py
  src/domain/project_cache_schedule.py
  scripts/infrastructure/cloudbuild_scheduler_jobs.sh
  scripts/infrastructure/setup-daily-email-review-scheduler.sh
  src/services/background_empty_answer_reporter.py
  src/services/geo_database_refresh_task.py
-->
# Worker hub, Cloud Scheduler jobs and queues

Everything that runs in the background reaches the main service as `POST /worker`: from Cloud Scheduler (a fan-out or
a sweep tick) or from Cloud Tasks (one unit of work). This doc owns the hub that receives it, the task-type map, the
Scheduler jobs, the drive queue and the deadlines. Manual triggers: root `CLAUDE.md` § Manual Triggers.

## The hub

- **Gate.** `/worker` verifies a Google OIDC token in the app (`src/web/worker_oidc_verifier.py::build_oidc_gate`): valid
  signature, an accepted service-account email, no audience pinning (several callers, so the audience is not part of the check; the build-managed Scheduler jobs
  send the target URL as the audience, as Cloud Tasks does by default).
  An empty accepted set refuses every call on Cloud Run and opens only locally. Refused: 401, the handler never runs
  (`decisions/worker_oidc_and_docx_sandbox.md`).
- **Dispatch.** `src/handlers/worker_handler.py::WorkerHandler.handle` claims the delivery, then `WorkerHandler._dispatch`
  looks the payload's `task_type` up in one registry. An unknown type is 400. A queued Slack event has no `task_type`
  and is recognised by its `event` and `session_id` keys.
- **Registry.** The handler's own entries plus the runners composition builds in
  `src/composition/worker_setup.py::build_worker_tasks` (each a `src/domain/worker_task.py::WorkerTask`, owning only
  its dependencies). A type served by both raises at construction. A feature whose dependency is absent is registered
  as `src/services/disabled_task.py::DisabledTask`, which answers the refusal the task always gave. A new task type is
  a runner plus one registry line plus a row in the map below.
- **Claims.** Every Cloud Tasks delivery is claimed by its task name (`src/domain/cloud_task_delivery.py::CloudTaskDelivery`,
  `src/ports/task_claim_store.py::TaskClaimStore`), so a redelivery of a finished task is acked as `duplicate`. Status
  decides the claim: 5xx and 429 release it (Cloud Tasks retries and the retry runs); any other status marks it done.
  A store error fails open (the task runs). A request without Cloud Tasks headers (Scheduler, curl) is never claimed.
  Why and the limits: `decisions/worker_task_dedup.md`.
- **Status contract.** 5xx asks Cloud Tasks to retry; 2xx and 4xx end the task. A handler answers 5xx only when a rerun
  is safe. Once a background turn has started its outcome is final and 200, even a failed one, because a rerun would
  repeat what the turn already did (`decisions/background_turn_started_is_final.md`).
- **Enqueue.** Services enqueue through the `src/ports/task_queue.py::TaskQueue` port
  (`src/adapters/gcp_task_queue.py::GcpTaskQueue`); some hold it directly, others through the wrapper
  `src/services/task_dispatch_service.py::TaskDispatchService`.
  `enqueue_worker_task(..., dedup_key=)` names the Cloud Tasks task `{task_type}-<sha256(key)[:32]>`; an
  `AlreadyExists` is a silent no-op (returns `None`). Cloud Tasks keeps a name only while the task is queued or
  running and for about an hour after, so a name merges tasks created close together; it never means "once a day".
  Rhythm comes from stored state (a mark or a deterministic document id), not from a name.

## Task-type map

The Scheduler column says who sends it; the cron values are in `scripts/infrastructure/cloudbuild_scheduler_jobs.sh`.
All Scheduler jobs POST to the main service, with OIDC (`/health` keep-alive excepted).

| `task_type` | Sent by | Runs | Notes |
|---|---|---|---|
| `fire_due_reminders` | Scheduler | `WorkerHandler._handle_fire_due_reminders` → `RemindersService.fire_due_reminders` | Claims each due note, enqueues `execute_reminder` |
| `execute_reminder` | Cloud Task | `ExecuteReminderTask` | One claimed fire |
| `start_email_indexing` | Scheduler | `WorkerHandler._handle_start_email_indexing` | Fan-out; enqueues `email_indexing` per job |
| `email_indexing` | Cloud Task | `WorkerHandler._handle_email_indexing` | One page, re-enqueues itself while pages remain |
| `email_indexing_watchdog` | Scheduler | `WorkerHandler._handle_watchdog` | Fails `running` jobs not updated for the stale threshold |
| `start_daily_email_review` | Scheduler | `StartDailyEmailReviewTask` | Fan-out |
| `daily_email_review` | Cloud Task | `DailyEmailReviewTask` | Review flow: `docs/05_building_blocks/daily_email_review/README.md`, § Email jobs |
| `renew_all_task_subscriptions` | Scheduler | `WorkerHandler._handle_renew_all_task_subscriptions` | Fan-out: `renew_task_subscriptions` per To Do user (Microsoft webhook subscriptions expire; this keeps them alive) |
| `renew_task_subscriptions`, `setup_microsoft_todo`, `reindex_task_list` | Cloud Task | `WorkerHandler._handle_*` | To Do onboarding and upkeep; 501 without the To Do services |
| `reconnect_notice_sweep` | Scheduler | `WorkerHandler._handle_reconnect_notice_sweep` → `IntegrationReconnectService.sweep` | See below |
| `start_drive_sync` | Scheduler | `WorkerHandler._handle_start_drive_sync` → `DriveSyncSchedulerService.fan_out` | See § Start Drive Sync |
| `drive_sync` | Cloud Task on the drive queue | the indexer service (`indexer_main.py`), not this hub | See § Start Drive Sync |
| `sweep_consolidation`, `consolidation` | Scheduler, Cloud Task | `WorkerHandler._handle_sweep_consolidation`, `_handle_consolidation` | See § Consolidation sweeps |
| `sweep_companion_consolidation`, `companion_consolidation` | Scheduler, Cloud Task | `WorkerHandler._handle_retired_*` | **Retired** with the text tutor: 200 `{"status": "retired"}`, nothing done (see below) |
| `fact_lifecycle_sweep` | Scheduler | `WorkerHandler._handle_fact_lifecycle_sweep` | See § Fact Lifecycle Sweep |
| `fact_review`, `interactive_choice` | Cloud Task | `WorkerHandler._handle_fact_review`, `_handle_interactive_choice` | See § Fact Lifecycle Sweep |
| `memory_inbox_sweep` | Scheduler | `MemoryInboxSweepTask` | Daily 08:30 Europe/Madrid: expires unanswered inbox candidates, enqueues `memory_inbox_triage` per user with new submissions (interval in owner-local days) and the final backstop (`MCP_MEMORY_SUBMISSIONS_RFC.md` §10.1); 501 without the inbox |
| `memory_inbox_triage`, `memory_inbox_final` | Cloud Task | `MemoryInboxTriageTask`, `MemoryInboxFinalTask` | Triage under the account's memory-write lease (busy: one deferral task per account and 120 s bucket); the final pass one hour after the last "True", `not_due` when a later confirmation moved it (RFC §10.2, §10.3); 501 without the inbox |
| `owner_inbox_tick` | Scheduler | `OwnerInboxTickTask` → `OwnerInboxService.tick` | Every 5 minutes at `1-59/5`: re-enqueues items stuck in `received`, enqueues each due schedule's `owner_inbox_process` (and the retry of a run whose hand-over did not start), expires failed items, purges final ones; answers `{runs, expired, requeued, purged, errors}`; 501 without a task queue (`VOICE_NOTES_RFC.md` §9.5) |
| `owner_inbox_prepare` | Cloud Task | `OwnerInboxPrepareTask` | Payload `{user_id, item_id}`: one received item's prepare step; 200 `{"state"}` or `{"status": "no_item"}`, 400 without both keys; 501 without a task queue |
| `owner_inbox_process` | Cloud Task | `OwnerInboxProcessTask` | Payload `{user_id, type_id}`: one user's run of one type, which takes the run lock and calls the type's `hand` once with the pending items (none pending: no call); a phase-1 `item_ids` key is ignored. 200 `{handed, not_started, locked, errors}` (`handed` a count, the others lists of type ids), 400 on a missing key; 501 without a task queue. Queued by the tick, by `$inbox` and by the Cabinet's Process now |
| `project_fold` | Cloud Task | `ProjectFoldTask` | Folds a project's session into its files and cuts the session (`PROJECT_CHANNELS_RFC.md` §5.5); see § Tasks without a Scheduler job; 501 without a workspace |
| `project_keepalive` | Cloud Task | `ProjectKeepaliveTask` | One read of a project's prompt cache that keeps it alive while the talk may go on (`decisions/project_cache_keepalive.md`); see § Tasks without a Scheduler job; 501 without a task queue |
| `project_draft_event` | Cloud Task | `ProjectDraftEventTask` | The turn that follows the owner's save of a project draft: one Smart run in the proposal's place (see § Tasks without a Scheduler job); 501 without the project store or its marks |
| `coaching_day_tick` | Scheduler | `DayTickTask` | Hourly at `:22`: claims each running coaching programme's client day once its window opened and enqueues one `coaching_day`; with no registered coaching type it answers `{"skipped": "no_coaching_type"}` at once (see § Coaching Day); 501 without the engine, a task queue or the project store |
| `coaching_day` | Cloud Task | `DayTask` | Payload `{user_id, account_id, slug, day}`: one programme's daily message under the day's claim (see § Coaching Day); 400 on a malformed payload; 501 like the tick |
| `coaching_plan_check` | Cloud Task | `PlanCheckTask` | Payload `{user_id, slug, check}` (`check`: the id of the `plan_check` status record): one model check of a programme's plan (see § Coaching Plan Check); 400 on a malformed payload; 501 without the coaching kernel or the project store |
| `coaching_plan_run` | Cloud Task | `PlanRunTask` | Payload `{user_id, slug, key, look}`: one run of the coach's own that makes a programme's next plan, nothing posted (see § Coaching Plan Run); 400 on a malformed payload; 501 like the day tick |
| `coaching_kept_text` | Cloud Task | `KeptTextTask` | Payload `{user_id, slug, sitting}`: posts the text a closed sitting keeps for its client, once they are quiet, no model call (see § Coaching Kept Text); 400 on a malformed payload; 501 like the day tick |
| `coaching_talk_read` | Cloud Task | `TalkReadTask` | Payload `{user_id, slug, generation, key, look, tries, since}`: a folded talk read once more by a model, its findings written to the programme's records (see § Coaching Talk Read); 400 on a malformed payload; 501 without a reader, the fold or the task queue |
| `coaching_call_read` | Cloud Task | `CallReadTask` | Payload `{user_id, slug, path, attempt}`, and `left` when only a part is to be done again: a sent call of a course read whole by a model before its review, which it then queues (see § Tasks without a Scheduler job); 501 without the project store or the workspace |
| `tutor_call_review` | Cloud Task | `TutorCallReviewTask` | The call review run of a tutor call the learner sent to its Learning project: one Smart run in the project's workroom over the kept call file, a course's first try on OpenAI (`decisions/course_call_review_on_openai.md`; see § Tasks without a Scheduler job); 501 without the project store or the workspace |
| `geoip_refresh` | Scheduler | `GeoDatabaseRefreshTask` | Weekly (Wednesday 04:43 UTC): downloads the GeoLite2 City database and overwrites the one stored copy (see § GeoIP Refresh); 501 without the MaxMind keys or the media bucket |
| `billing_daily_summary` | Scheduler | `BillingDailySummaryTask` | Daily per-account usage report; 501 without the alert sink or account repo |
| `deep_research_failed`, `geo_mark_turn` | Cloud Task | `DeepResearchFailedTask`, `GeoMarkTurnTask` | See below |
| `external_task_timer` | Cloud Task | `ExternalTaskTimerTask` → `ExternalTaskService.on_timer` | Lease, deadline and hold timers of the external task queue; no Scheduler job; 501 without a task queue |
| `external_task_deliver` | Cloud Task | `ExternalTaskDeliveryTask` | A final external task's workspace file and its system alert to Smart; 501 without a task queue |
| `external_task_wake` | Cloud Task | `ExternalTaskWakeTask` → `ExternalTaskService.on_wake` | The content-free wake-up POST to a worker's target through the outbound-request guard; no Scheduler job; 501 without a task queue |
| `agent_execution`, `video_generation_polling`, `telegram_update`, queued Slack event | Cloud Task | agent worker, `VideoGenerationPollingTask`, platform workers | Platform entries answer 503 when the platform is not wired |

## Deadlines: two numbers, do not confuse them

The Scheduler attempt deadline bounds only the fan-out call (claim due work, enqueue tasks). Most jobs use the short
default; the ones that may post a notice or do a pass of work inside the request use a longer one (the script holds
each value). The work itself runs under the Cloud Tasks `dispatch_deadline` of the task the tick enqueued.
Left unset it is the Cloud Tasks default (600 s); an in-process budget above it is cut mid-run, the cut reads as a failure and the queue retries
the whole run.

A task type whose budget can exceed 10 minutes must pass `deadline_seconds` to `enqueue_worker_task`:

| Task | Deadline |
|---|---|
| `execute_reminder`, `daily_email_review` | `src/infrastructure/notification_sla.py::dispatch_deadline_s` of the kind (`REMINDER`, `DAILY_DIGEST`) |
| `external_task_deliver` | `src/domain/external_task_jobs.py::DELIVER_DEADLINE_S`, pinned by a test to `dispatch_deadline_s(EXTERNAL_TASK)` |
| `drive_sync` (every enqueue) | `src/domain/drive_index_params.py::TICK_DEADLINE_S` |
| `memory_inbox_triage`, `memory_inbox_final` (the sweep's enqueue, a deferral, a retry, the confirmation's own task) | `src/domain/memory_inbox_task_keys.py::INBOX_DEADLINE_S` (1800 s, the review's value); a deferral is delayed by `LEASE_BUSY_RETRY_DELAY_S` |
| `project_draft_event` | `dispatch_deadline_s(EXTERNAL_TASK)`, the SLA kind its turn runs under (`project_draft_event_task.DRAFT_EVENT_KIND`), passed to `ProjectDraftEventSender` by composition |
| `coaching_call_read` | `src/services/coaching_types/learning/call_read_task.py::CALL_READ_DEADLINE_S` (1800 s, the Cloud Tasks maximum); the first reading, which the review waits for, is cut at 300 s (`COACHING_CALL_READER`), a later one at 1,320 s |
| `tutor_call_review` | `dispatch_deadline_s(EXTERNAL_TASK)`, the SLA kind its run takes (`tutor_call_review_task.CALL_REVIEW_KIND`), passed to `TutorCallService` in its `CallDelivery` by composition |
| `project_fold` (every trigger) | `src/domain/project_fold_task_keys.py::FOLD_DEADLINE_S` (1800 s); one fold call is made only while its agent budget plus `DEADLINE_RESERVE_S` (210 s) is left |
| `project_keepalive` | `src/domain/project_keepalive.py::KEEPALIVE_DEADLINE_S` (300 s): one prefill-only call, cut at 120 s (`PROJECT_KEEPALIVE.call_timeout_s`) |
| `coaching_plan_check` | `src/services/coaching/plan_check_queue.py::CHECK_DEADLINE_S` (1800 s) |
| `coaching_plan_run` | `dispatch_deadline_s(REMINDER)`, the SLA kind its run takes, passed to `PlanRunQueue` by composition |
| `coaching_kept_text` | 120 s (`KEPT_TEXT_DEADLINE_S`): a few reads, one post, two writes |
| `coaching_talk_read` | `src/services/coaching/talk_read_queue.py::TALK_READ_DEADLINE_S` (1800 s, the Cloud Tasks maximum) |
| `owner_inbox_prepare`, `owner_inbox_process` | `src/services/owner_inbox_service.py::TASK_DEADLINE_S` (1800 s, the Cloud Tasks maximum) |
| `fact_review` (janitor enqueue, the review's own deferral) | `src/domain/fact_review_task_keys.py::REVIEW_DEADLINE_S`; the `next` send released by an answer sets none (it takes no lease and makes no model call); the review's own deferral is delayed by `LEASE_BUSY_RETRY_DELAY_S` |
| `consolidation` deferral, `geo_mark_turn` | `src/services/consolidation_service.py::_DEFERRAL_DEADLINE_S`, `src/services/geo_mark_service.py::TURN_DEADLINE_S` |
| anything else | what its enqueue method sets (`GcpTaskQueue`), else 600 s |

`dispatch_deadline_s` is derived, not hardcoded: the worst case across the kind's tier overrides in `NOTIFICATION_SLA`
plus handler headroom, clamped to the Cloud Tasks maximum (also this service's Cloud Run request timeout). Raising a
budget in `NOTIFICATION_SLA` raises its transport. A manual `gcloud tasks create-http-task` sets no deadline and gets
600 s.

## Scheduler jobs

Region `us-central1`. All jobs are created by the `scheduler-jobs` step of `cloudbuild-dev.yaml`, which runs
`scripts/infrastructure/cloudbuild_scheduler_jobs.sh` on every deploy: `describe && update || create` (the `/health`
keep-alive is `update || create`). `update` takes `--update-headers`, `create` takes `--headers`: a `gcloud` difference
to keep when adding a job. The OIDC identity is read from the `SERVICE_ACCOUNT_EMAIL` secret at build time, never
hardcoded. There is one live environment: every job is named `alek-bot-dev-<job>` (the voice keep-alive
`alek-voice-relay-dev-keep-alive`).

**Adding a job:** copy a block of the script, set its schedule, `--message-body` and `--attempt-deadline` (the longer
value only if a pass can exceed the short one), and add the task type to the map above and to this section if it
carries a trap. Keep the OIDC flags, or the job gets 401 at the `/worker` gate:

```bash
gcloud scheduler jobs describe <JOB_NAME> --location=us-central1 --project=$PROJECT_ID 2>/dev/null \
&& gcloud scheduler jobs update http <JOB_NAME> \
  --schedule="<CRON>" --uri="$SERVICE_URL/worker" --http-method=POST \
  --oidc-service-account-email="$SA" --oidc-token-audience="$SERVICE_URL/worker" \
  --message-body='{"task_type":"<TASK_TYPE>"}' --update-headers="Content-Type=application/json" \
  --location=us-central1 --attempt-deadline=<DEADLINE> --project=$PROJECT_ID \
|| gcloud scheduler jobs create http <JOB_NAME> ...   # same flags, with --headers instead of --update-headers
```

`$SERVICE_URL` and `$PROJECT_ID` come from the step's `env:` and `$SA` from the secret read at the top of the script;
Cloud Build substitutions do not apply inside the script file.

The job update runs after the `drive-queue` step, so a failing drive-queue step (for example a missing queue admin
grant) skips the job update too.

**Stagger.** Hourly fan-outs sit on distinct minutes so they do not collide with each other, `fire-due-reminders`
(every 5 min) and the keep-alives (every 10 min); the drive fan-out runs at `3-59/10` so it fires inside each 10-minute
`tick_key` bucket, not on its boundary. The owner inbox tick runs every 5 minutes at `1-59/5` (minutes 1, 6, ..., 56),
which collides with none of them. The coaching day tick has `:22`, the minute the deleted learning clock held. Pick a
free minute when adding one.

**Do not run `scripts/infrastructure/setup-daily-email-review-scheduler.sh`.** It deletes and recreates the
daily-review job on a different minute and with a different audience (the bare service URL); the next deploy overwrites it
again. The build-managed job is the authority.

### Fire Due Reminders

`WorkerHandler._handle_fire_due_reminders` → `src/services/reminders_service.py::RemindersService.fire_due_reminders`.
Per due note it claims the fire with an atomic precondition on the note's `due` (recurrent: reschedule; one-time: mark
fired, the note is deleted after delivery), and only a won claim enqueues `execute_reminder`, named by note and due
time. `src/services/execute_reminder_task.py::ExecuteReminderTask` answers 500 (retry) only when the turn never
started; once started every outcome is final and 200 (`ok`, `silent`, `turn_cap_final`, `failed_final`). A project's
reminder the reminders gate holds (the coaching seam's hook 4, `domain/coaching_hooks.py`; the default gate holds none)
is stamped and answers `held` (200) before any agent runs.
`silent` (the turn ended with no reply, which a conditional reminder does on purpose) is a success with no alert and no
notice; `turn_cap_final` and `failed_final` with nothing sent stamp the fire and tell the owner once. A stamped fire
answers `already_delivered` on a redelivery.

**The cadence is a contract.** Sub-hourly recurrence rules are limited to a 5-minute floor
(`src/adapters/dateutil_recurrence_adapter.py::_MIN_MINUTELY_INTERVAL`); the job fires every 5 minutes. Change both
together. Missed occurrences are skipped, not replayed.

### Email jobs

- `start_email_indexing` (hourly): for each Gmail user with auto-index on, `EmailIndexingService.start_indexing_for_eligible_users`
  starts at most one job per local date (deterministic job id, no job already running, credentials present) in the
  hour slot of the user's setting; the handler enqueues one `email_indexing` Cloud Task per job.
- `email_indexing_watchdog` (every 2 h): marks `running` jobs not updated within the stale threshold as `failed`; covers a task timeout
  or a crash.
- `start_daily_email_review` (hourly): `StartDailyEmailReviewTask` finds users whose review slot is open at this
  tick (`src/domain/daily_review_window.py::review_slot_date`), claims the mark `daily_review:{user}:{slot_date}`, and
  enqueues `daily_email_review` named by that mark with `slot_date` in the payload. A failed claim is retried next
  tick; a failed enqueue releases the mark. `daily_email_review` answers 500 only when the turn never started (same
  contract as reminders).

### Coaching Day

`coaching_day_tick` (job `alek-bot-dev-coaching-day`, hourly at `:22`, attempt deadline 180 s) and `coaching_day`, the
coaching kernel's day run (COACHING_PLATFORM_RFC §5.4.1; the engine's map: `docs/05_building_blocks/coaching/ENGINEERING.md`).
With no coaching type registered the tick answers `{"skipped": "no_coaching_type"}` and reads nothing,
and the day task posts nothing.

- **The tick** (`src/services/coaching/day_tick_task.py`) walks every active user with an account (read fresh: the
  payload names no user, so the `/worker` blueprint cannot refuse one) and each project of a registered coaching type
  that is neither closed nor unbound. A programme with no `availability:window` has no day run. Its client day (zone,
  `day.cutoff_hour`) fires once the tick is at or past that day's window start, and no longer from 22:00 in
  the client's zone on (`day.latest_hour`, `too_late`; the first hour from a later window start is allowed). While a sitting of the day is open or
  the client wrote less than 30 minutes ago (`day.quiet_minutes`) the day is left unclaimed for the next tick
  (`held`); otherwise it is claimed forward-only
  in one transaction (`claim_day`) and `coaching_day` enqueued under the dedup key `coaching_day:<user>:<slug>:<day>`
  (`:<attempt>` after it from the claim's second attempt on)
  with the REMINDER kind's dispatch deadline. **Rhythm is the stored claim, never the task name** (a name dedupes only
  for about an hour, `decisions/worker_task_dedup.md`): a later tick of the same day finds the claim and does nothing;
  a failed enqueue moves the claim `claimed → released` and the next tick takes it again (attempt + 1). Answers the
  counts `{programmes, enqueued, claimed_before, not_yet, too_late, no_window, held, name_taken,
  failed}`.
- **The day task** (`src/services/coaching/day_task.py`) moves the claim `claimed → started` (a redelivery that finds
  it `started` or `sent` ends 200 and posts nothing), settles, reads the facts, mirrors the status, plans the row,
  counts the client day under the lowest contact limit and starts the project's own run through `notify`. It answers
  500 (Cloud Tasks retries) only before a turn started: any failed read or call before `notify` (the user, the
  project, the root, the facts, the client's programmes for the limit, `ensure_agents`), or a turn that never started
  (`is_retryable_failure`); the claim then goes back to `claimed`. When a talk began after
  the tick, or the next plan is being made with no line ahead (§ Coaching Plan Run), the claim goes to `released` and the
  next tick takes the day again. An enqueue the queue answers with no
  task (the name is taken) releases the claim too. Every other outcome is final and ends `sent`.
  The payload names its user, so the `/worker` blueprint refuses a locked user before the task runs.

The Learning PoC's clock this replaces is gone (COACHING_PLATFORM_RFC §6.3 P5a), with its job's lines (job
`alek-bot-dev-learning-clock`, hourly at :22). The deploy updates or creates only the jobs the script names and never
deletes one, so the old job was deleted by hand (`gcloud scheduler jobs delete alek-bot-dev-learning-clock
--location=us-central1`); it is gone from the live project.

### Coaching Plan Check

`coaching_plan_check` (no Scheduler job; COACHING_PLATFORM_RFC §5.3.6) runs the plan checker for one status record of a
programme's plan check. `src/services/coaching/plan_check_queue.py` enqueues it after the coach's write that saved the
record, under the dedup key `coaching_plan_check:<user>:<slug>:<record>`; what the task does is decided by the stored
log, never by the name. A failed enqueue is logged and the write stands; the coach may queue the check again from the
next client day. With no coaching type registered nothing is enqueued, and a task answers
`{"skipped": "no_coaching_type"}`.

Answers (`src/services/coaching/plan_check_task.py`): 200 `skipped` with `no_coaching_type`, `user_inactive`,
`not_an_open_programme`, `no_programme` or `not_due` (a redelivery after the result, or a check a newer one replaced),
all before the model is called; 200 `{"findings": n}`; 503 `check_failed` or `stale`, delivered again; the third
delivery (`MAX_CHECK_DELIVERIES`) writes the check `failed` and answers 200 `{"failed": n}`; 500 `store_failed`. One
delivery makes one model call, on `BACKGROUND_EXECUTION` when no retry is counted and on the project's own execution
setting on a redelivery, more only when its answer cannot be read.

### Coaching Plan Run

`coaching_plan_run` (no Scheduler job; COACHING_PLATFORM_RFC §5.4.8) makes a programme's next plan after the reply, or redraws the
lines still to run when a reason of the plan is gone (`{"planned": "review"}`).
`src/services/coaching/plan_run_queue.py` enqueues it at a run's end (60 s later), after a plan check's findings, when a finished sitting has been read or given up, and from the
day task, under the dedup key `coaching_plan_run:<user>:<slug>:<key>` (`:<look>` from the second look on; `key` names the
trigger). That only one runs is the mark's doing (`coaching_current/_plan_run`), never the name's. A failed enqueue is logged,
the mark taken back and the reply stands; the next trigger asks again.

Answers (`src/services/coaching/plan_run_task.py`): 200 `skipped` with `no_coaching_type`, `user_inactive`,
`not_a_running_programme`, `no_programme`, `sitting_open`, `nothing_due` or `under_way`, all before a model is called; 200
`waits` (a message is being answered: another look 30 s later, five at most; or the map waits for a sitting to be read, and the end of that
reading asks again); 200 `{"planned": <need>}`; 200 `{"left":
"sitting_open"}`; 503 `still_due`, delivered again; the third delivery (`MAX_RUN_DELIVERIES`) marks the need `failed` and
answers 200 `{"failed": 3}`; 500 `store_failed`, delivered again and counted among the three. One of the first three deliveries
makes one Smart run on the project's own execution setting; a later one (after a 500) only reads what came of them.

### Coaching Talk Read

`coaching_talk_read` (no Scheduler job; COACHING_PLATFORM_RFC §5.7, hook 10) reads a folded talk once more.
`src/services/coaching/talk_read_queue.py` enqueues it at the fold, before the cut, under the dedup key
`coaching_talk_read:<user>:<slug>:<key>` (`:<look>` from the second look on; `key` is the generation the fold cuts). That a talk is read
once is the mark's doing (`coaching_current/_talk_read`), never the name's.

Answers (`src/services/coaching/talk_read_task.py`): 200 `waits` with its next look queued: the fold is not cut (60 s, five looks), a
reading is under way (when its 30 minutes are over), no answer or a failing store (15 minutes,
1, 4 and 12 hours after the first, five readings); 200 `{"read", "written", "already",
"refused"}`; 200 `skipped` with `no_such_programme`, `no_cut` or `nothing_waits`; 200 `{"failed": <tries>}`, the turns deleted unread;
500 `store_failed`, delivered again, before a model is called or when the next look cannot be queued. A task that is lost is made
good by `coaching_day_tick`: it deletes the turns within two days, for closed, unbound and locked programmes too.

### Coaching Kept Text

`coaching_kept_text` (no Scheduler job; COACHING_PLATFORM_RFC §5.4.9) gives the client the text a closed sitting keeps for them.
`src/services/coaching/kept_texts.py` enqueues it five minutes ahead when the text is written, and the task enqueues its own next
look for the instant a wait ends, under the dedup key `coaching_kept_text:<user>:<slug>:<sitting>:<due, epoch seconds>`. A look that
was lost (a revision that does not know the task answered it) gets another from `coaching_day_tick`, within the day's hours. No
model is called. That it is posted once is the stored state's doing (`posting` before the post), never the name's.

Answers (`src/services/coaching/kept_text_task.py`): 200 `skipped` with `no_coaching_type`, `nothing_kept`, the state the text is in
(`posting`, `left`) or `changed_meanwhile`; 200 `waits` with the next look's time; 200 `left` with `user_inactive`,
`not_a_running_programme`, `not_active`, `a_later_sitting`, `no_day_window` or `no_room`: the coach has it now; 200 `posted`, with
`on_record` false when the write after the post failed; 200 `unsure`, logged as an error and not posted again; 500 `not_posted`
(nothing was sent) and `look_failed`, delivered again.

### Reconnect Notice Sweep

`reconnect_notice_sweep` (hourly; the longer attempt deadline, because a pass may post through the formatter agent): lists users from the
feature stores (Gmail indexing states, To Do configs), not the credential store. For each with a past connection, no
credential and no deliberate disconnect it sends the one reconnect notice and raises a flag on the feature state; a
credential that is back lowers it. Drive's notice runs in the drive fan-out. Unconfigured it answers
`200 {"status": "disabled"}`, not 5xx: a 5xx request log is ERROR severity and would page every hour.
`decisions/reconnect_notice_r1.md`.

The same task then drives the 24-hour deletion windows (`DataPurgeWindowService.sweep`, `decisions/disconnect_purge_24h.md`;
it logs its own counts, `[PurgeWindow] sweep`; a failure counts in the answer's `errors`): per open window one ops alert per hour (rhythm from the stored `alerted_at`,
never from a task name), the user's one notice of a Cabinet disconnect, and once a window has passed the Gmail purge
(mail documents, jobs, reader pages, indexing state, deleted in the request before it answers) or, for a drive whose
indexer purge stamped `purged_at`, the deletion alert. The drive purge itself runs on the indexer's `drive_sync` tick,
which the 10-minute fan-out queues again once the window has passed. No new job, queue or index.

### Start Drive Sync

`start_drive_sync` (every 10 minutes = `src/domain/drive_index_params.py::TICK_INTERVAL`) is the fan-out:
`DriveSyncSchedulerService.fan_out` enqueues one `drive_sync` Cloud Task per connection, on the drive queue.
Spec: `docs/10_rfcs/USER_DRIVE_INDEXING_RFC.md` §7.1, §12.1, §12.5.

- **Candidates:** `ACTIVE` connections with indexing on, plus every connection with a stored `DriveSyncState` (indexing
  off, disconnected, user deleted), so an orphaned index is always purged. A connection with neither is skipped.
- **Skips:** a connection whose continuation was enqueued less than `TICK_DEADLINE_S` ago, or whose lease is held by a
  running tick. Task key `{connection_id}:tick:{10-min bucket}` (`src/domain/drive_task_keys.py::tick_task_key`), so a
  Scheduler retry in the same bucket is a no-op.
- **Minimal state:** right after a connection's own enqueue, an `ACTIVE` indexing connection with no sync state gets
  one (`created_at` only), so a connection whose ticks never land is alerted.
- **Second pass**, after every tick is enqueued: the reconnect and inaccessible-file notices and the ops alerts
  (staleness, search-v2, caps). A failure here never costs anyone their tick.
- **Unconfigured:** without `DRIVE_INDEXER_URL` (the first pass of the two-pass first deploy) it answers
  `200 {"status": "disabled"}`, not 501, which would be an ERROR log every 10 minutes.
- **Backlog:** while the queue drains it holds about one task per connection plus nudges. While it is stuck (indexer
  down, queue paused) each fan-out adds one per connection under a new bucket key; after recovery the backlog runs as
  cheap no-op ticks.

The ticks run on the indexer service (`indexer_main.py`, Cloud Run service `alek-bot-indexer-dev`), through a
dedicated queue `drive-sync-dev`, both provisioned in `cloudbuild-dev.yaml` (steps `drive-queue` and the indexer
deploy):

- **Queue:** The concurrency and dispatch-rate limits are a CPU/memory knob for the indexer
  instance; the per-connection Firestore lease is the correctness mechanism. The app never calls
  `create_queue_if_not_exists` on it (that would create it with concurrency 5). Retry is bounded (a few attempts with
  backoff): only an unhandled exception answers 500; every handled tick outcome is 200 and the tick enqueues its own
  continuation. The values are in the `drive-queue` step.
- **Target:** `/worker` of the indexer, `--ingress=internal` plus the in-app OIDC gate
  (`src/web/indexer_worker_app.py::indexer_audiences`: audience pinned to the service URL, bare or with `/worker`;
  fails closed on Cloud Run with no accepted identity). The identity is `DRIVE_INVOKER_SA_EMAIL` only (no fallback; a
  missing one refuses the start of the indexer and of the drive queue build on Cloud Run), plus the optional list
  `OIDC_TRANSITION_SA_EMAILS`.
- **IAM prerequisite:** the identity the build runs as needs `roles/cloudtasks.queueAdmin` on this queue (granted once
  by the owner), and the enqueuing runtime needs `actAs` on the task identity.
- **Deadline:** every `drive_sync` enqueue passes `TICK_DEADLINE_S`; the tick starts no new work after
  `TICK_START_BUDGET`.
- **Producers** (task-key helpers in `src/domain/drive_task_keys.py`): the fan-out; `UserDriveService` nudges after a bot
  mutation (re-enqueued as `…:r{n}` on a busy lease); the Cabinet toggle; the indexer's own continuations (after the
  tick releases its lease) and busy retries (once per lease holder).
- **Manual `drive_sync`:** needs the connection id (a body without it is refused with 400, never retried into success;
  the drive scripts list ids when `--connection` is missing) and goes through the queue:
  `gcloud tasks create-http-task --queue=drive-sync-dev --location=us-central1 --url=<indexer URL>/worker --oidc-service-account-email=<SA> --body-content='{"task_type":"drive_sync","user_id":"<id>","connection_id":"<connection id>"}' --header=Content-Type:application/json`.
  It gets the 600 s default deadline. `<indexer URL>` must be the value of `INDEXER_URL_DEV`: another `run.app` URL
  form of the same service gets 401.
- **Deploy order:** the queue, the indexer and its IAM step come after the main service, so a failing drive step never
  blocks a fix of the bot. `make deploy` refuses an empty `INDEXER_URL_DEV` unless `DRIVE_FIRST_PASS=1`
  ([README.md](README.md) § Indexer URL).

### GeoIP Refresh

`GeoDatabaseRefreshTask` (job `alek-bot-dev-geoip-refresh`, `43 4 * * 3` UTC, attempt deadline 300 s, no retries)
downloads the newest GeoLite2 City database from MaxMind (`src/adapters/maxmind/maxmind_download_client.py`, basic auth
with the `MAXMIND_ACCOUNT_ID` and `MAXMIND_LICENSE_KEY` secrets, one of the account's 30 downloads a day), checks the
member is a GeoLite2 City database, and overwrites the one object `geoip/GeoLite2-City.mmdb` in the media bucket. The
sign-in place lookup (`src/adapters/maxmind/maxmind_geo_adapter.py`) reads that object at most once a day per instance.
A failed download or upload answers 500 (`download_failed`, `store_failed`) and leaves the stored copy as it was; the
next week tries again, or run the job by hand. Why weekly and why one object: MaxMind publishes the database twice a
week and its licence asks for prompt updates and old copies destroyed within 30 days; the media bucket is unversioned,
its 7-day soft delete keeps a replaced copy for 7 days, and its 30-day age rule deletes the object if refreshes stop
(`decisions/signin_location_geolite.md`).

### Billing Daily Summary

`BillingDailySummaryTask` posts one message to the billing webhook (the alert sink) covering every account that used
tokens yesterday. Yesterday and its month are resolved against the calendar, not the raw snapshot, so an idle account is skipped; a day with no
activity posts nothing. The job runs in Europe/Madrid time (DST-aware). Prices: `src/domain/billing.py` is the authority.

### Fact Lifecycle Sweep (the fact janitor)

`WorkerHandler._handle_fact_lifecycle_sweep` → `FactLifecycleSweepService.sweep`, daily 09:30 Europe/Madrid (after the
09:00 billing summary), with the longer attempt deadline. What it does to facts, the breaker and the review: owner's map
`docs/05_building_blocks/memory/README.md` §5.5, §5.6; spec `docs/10_rfcs/FACT_LIFECYCLE_RFC.md` D4. Hub-level facts:

- **No retry on purpose** (the job sets no `--max-retry-attempts`): a retry after the attempt deadline would run beside a
  run still going. A failed run logs its type and stage, posts one failure line to the ops sink and answers 500; the
  next day's run catches up.
- **Run guard:** `FactLifecycleSweepService` takes a Firestore guard (held `src/domain/fact_lifecycle_run_guard.py::RUN_GUARD_SECONDS`)
  before reading anything; an overlapping run answers 200 `{"status": "busy"}` and does nothing, so a hand run during
  the scheduled one is safe. The ops line is posted once per UTC day, and the last run of
  a day replaces the day's snapshot. A hand run before 09:30 Europe/Madrid on the same UTC day takes the day's line,
  so the scheduled run then posts none (its numbers are in the snapshot).
- **The sweep works inside Scheduler's own request**, unlike the fan-outs: a run past the attempt deadline shows as a failed attempt
  in Scheduler while it goes on. It is not a Cloud Task, so there is no claim record, and it takes no memory-write lease.
- **Log-only unless switched on:** `FACT_LIFECYCLE_SWEEP_DRY_RUN` is read with `os.getenv` in
  `src/composition/memory_setup.py` and parsed by `src/domain/fact_lifecycle_sweep.py::sweep_dry_run`; only an explicit off value (`0`, `false`, `no`, `off`) makes it
  write. The deploy sets `0`. Rollback: remove the variable in `cloudbuild-dev.yaml` and deploy (`--set-env-vars`
  replaces every variable).
- **Indexes** (`config/firestore.indexes.json`, `READY` before the code ships): `(state, expires_at)` on the facts
  collection for the due query (without it the run answers 500), and `(account_id, state, valid_to DESC)` for the
  review's "set aside lately" read. The collections the sweep writes carry no field named `expires_at` and no TTL policy.

It enqueues the two memory-review task types. Neither has a Scheduler job; both are Cloud Tasks claimed by task name:

| Task type | Enqueued by | Payload | Dedup key | Runs |
|---|---|---|---|---|
| `fact_review` | the janitor when `review_due` names a reason; the review itself, to defer when the memory-write lease is taken; `FactAnswerService`, to send the next question after one closes | `{user_id, account_id, mode}`, `mode` is `daily` or `next` | `src/domain/fact_review_task_keys.py` (`daily_key`, `defer_key`, `next_key`) | `WorkerHandler._handle_fact_review` → `FactReviewService.run`; 200 for every outcome, 5xx when a lease, store or queue error raises, 400 on a missing id or another mode |
| `interactive_choice` | the Slack interactivity route (`src/adapters/slack/interactivity_route.py`) after verifying the Slack signature, one task per button press | the choice (`InteractiveChoice.to_payload`) | `interactive_choice-` + hash of the action | `WorkerHandler._handle_interactive_choice` → `InteractiveChoiceService.handle`; 400 when the payload is not a choice |

Without the service wired, `/worker` answers either with 501.

### Memory inbox (outside assistants' submissions)

Job `alek-bot-dev-memory-inbox-sweep`, `30 8 * * *` Europe/Madrid (before the 09:00 billing summary and the 09:30
janitor, so triage leases are mostly released before the review starts), attempt deadline 180 s, body
`{"task_type":"memory_inbox_sweep"}`. `MemoryInboxSweepTask` takes no model call and no lease and is idempotent, so a
Scheduler retry is harmless; it answers 200 `{"expired", "triage_enqueued", "final_backstop"}` (a task whose name already
exists is not counted). What it does to the inbox: owner's map `docs/05_building_blocks/memory/README.md` §5.7; spec
`docs/10_rfcs/MCP_MEMORY_SUBMISSIONS_RFC.md` §10. Hub-level facts:

| Task type | Enqueued by | Payload | Dedup key (`src/domain/memory_inbox_task_keys.py`) | Runs |
|---|---|---|---|---|
| `memory_inbox_triage` | the sweep, once per user whose interval elapsed; the triage's own deferral | `{user_id}` | `memory-inbox-triage:<user>:<owner-local date>`; deferral `memory-inbox-triage-defer:<account>:<120 s bucket>` | `MemoryInboxTriageTask`: 400 without a user; 200 `interval`, `deferred`, `completed`, `empty` or `failed`; a lease, store or queue error is a 5xx and Cloud Tasks retries (the interval recheck keeps a rerun safe) |
| `memory_inbox_final` | the Cabinet's "True", one hour later; the sweep's backstop; a retry an hour after a failed run; the final's own deferral | `{user_id}` | `memory-inbox-final:<user>:<final_due_at epoch s>`; deferral `memory-inbox-final-defer:<account>:<bucket>`; the sweep's backstop reuses the confirmation's name; a retry is `memory-inbox-final-retry:<user>:<final_due_at epoch s>:<failed runs>` | `MemoryInboxFinalTask`: 200 `not_due`, `deferred`, `completed`, `partial`, `failed` or `empty` |

- **Rhythm lives on the state document, never in a name.** The names only collapse near-simultaneous enqueues (a Cloud
  Tasks name outlives its task by about an hour: `decisions/worker_task_dedup.md`): the triage day is the owner's local date,
  a confirmation's name is its `final_due_at`, and a busy lease defers by `LEASE_BUSY_RETRY_DELAY_S` (120 s) under a
  per-bucket name. A burst of "True" enqueues N final tasks and only the one whose `final_due_at` has come runs.
- **Deadline:** both task types pass `INBOX_DEADLINE_S` (1800 s) to `enqueue_worker_task`; a pass runs under the account's
  memory-write lease for at most the lease's length.
- **Without a task queue** (no inbox) all three types answer 501 `{"error": "memory inbox not configured"}`
  (`DisabledTask`, `src/composition/worker_setup.py`).

### Consolidation sweeps

`sweep_consolidation` (hourly) closes a data hole: a batch whose attempts are exhausted (`FAILED`) stops the re-enqueue
chain, and its messages are already out of session history but not in memory. `WorkerHandler._handle_sweep_consolidation`
→ `ConsolidationService.find_stuck_users` (one projection query) → per user `revive_failed_batches` (bounded by
`src/domain/consolidation.py::MAX_FAILED_REVIVALS` over a batch's life) and an ordinary `consolidation` Cloud Task.
No-op when the queue is empty.

The `consolidation` task may defer itself: every batch runs under the account's memory-write lease. A task that finds
the lease taken while the user has an open batch enqueues one more `consolidation` task (delayed by `LEASE_BUSY_RETRY_DELAY_S`,
`_DEFERRAL_DEADLINE_S`) named from `consolidation-defer:<user>:<delay-width bucket>` and answers 200 without enqueueing the
next batch; losers in one bucket collapse into one task. The name is never fixed because Cloud Tasks keeps a name for
about an hour. The sweep takes no lease. A zombie reset (a `processing` batch past its threshold, shorter under the
lease) counts the lost run as an attempt, so a batch that kills its worker ends `failed` instead of looping. Memory map
`docs/05_building_blocks/memory/README.md` §3.

`sweep_companion_consolidation` and `companion_consolidation` are **retired** (`decisions/text_tutor_removed.md`): the
text tutor's extraction is gone, and the worker answers both with 200 `{"status": "retired"}` and does nothing. They stay
registered because the hourly Cloud Scheduler job for the sweep still exists (its lines are gone from the deploy's scheduler
script, so a deploy no longer recreates it) and a queued task may still arrive; an error status would be retried for
nothing. Deleting the live job, then, in a later change, the two retired task types, is the owner's action.

## Tasks without a Scheduler job

- **`deep_research_failed`** is enqueued by `job_main.py` on an agent failure, an empty result or a failed delivery
  (`reason`: `agent_failed`, `empty_result`, `delivery_failed`), with dedup key `deep_research_failed:<job_id>`.
  `DeepResearchFailedTask` tells the user in the origin channel (the channel comes from `session_id`): 400 without user
  or account, 500 only when the notice was not sent at all (Cloud Tasks retries); a sent notice is never resent;
  `delivery_failed` uses the "report could not be prepared" wording. A job killed by its task timeout or by the OS
  sends nothing.
- **The report task** `deliver_deep_research` enqueues (an `agent_execution` of the HTML page agent,
  `src/services/deep_research_delivery.py`) carries dedup key `deep_research_report:<job_id>`, so a retried create is
  idempotent: the create is retried twice more by that name, `AlreadyExists` counts as handed off, and only then is the
  failure reported (the job then enqueues `deep_research_failed` with `delivery_failed`). There is no polling task type.
- **`external_task_timer` and `external_task_deliver`** are enqueued by `ExternalTaskService`
  (`docs/10_rfcs/EXTERNAL_TASK_QUEUE_RFC.md` §5.8, §5.9; bodies in `src/domain/external_task_jobs.py`). A timer's
  dedup key is `lease:<task_id>:<generation>:<renewals>`, `deadline:<task_id>:<epoch s>` or `hold:<task_id>`; the
  delivery's is `deliver:<task_id>`. The timer answers 200 `{"changed": bool}` (a stale timer is a no-op) and 400 on a
  malformed body. The delivery answers 400 on a malformed body, 200 `gone` (no such final task), `already` (delivered
  before), `no_notice` (a cancelled task) or `delivered`. It writes a done task's result, or a worker's failure reason,
  as a workspace file (in the folder of the project whose run created the task, else under `references/external_tasks/`:
  `src/domain/external_task_delivery.py::result_path`), then sends Smart a system alert through `notify` (kind
  `EXTERNAL_TASK`, the task's origin channel, run origin `background:external_task_deliver`), as `execute_reminder`
  does (`docs/05_building_blocks/external_task_queue/README.md`). A refused file (caps) or no workspace changes the
  alert, not the outcome. Every outcome of the alert turn is final and recorded: no channel is logged at error level, an
  empty answer goes to the empty-answer report, a failed turn or a failed post is not run again. A store failure answers
  5xx and Cloud Tasks retries (the file of an earlier attempt, found by its origin, is reused).
- **`external_task_wake`** is enqueued by `ExternalTaskService` when a task becomes queued (a reminder-run create, a
  `$task send`) and is its worker's oldest queued task, or when a lease timer re-queues a task, and only for a worker
  that has a wake-up target and holds no unexpired lease (`docs/10_rfcs/EXTERNAL_TASK_QUEUE_RFC.md` §5.8). Body
  `{user_id, account_id, worker_id, generation}`, never task content; dedup key `external_task_wake:<worker_id>:
  <generation>`, where `generation` is the worker's stored `wake_generation` the enqueue moved on (rhythm from stored
  state, not from the name). The runner answers 400 on a malformed body; 200 `skipped` (a stale generation, a cleared
  target, a removed worker or no queued work) or `sent`; 503 `retry` when the target is down or slow (a 5xx, a
  connection failure, a timeout), so Cloud Tasks retries with the queue's backoff, up to `WAKE_MAX_ATTEMPTS` deliveries
  counted from `X-CloudTasks-TaskRetryCount`, after which it answers 200 `gave_up`; 200 `refused` when the guard refuses
  the target or it answers 3xx/4xx: final, logged once, and one literal notice naming the worker's label and the closed
  code goes to the origin channel of its oldest queued task. The task stays queued in every case.
- **`project_draft_event`** is enqueued by `ProjectDraftEventSender` from `ProjectDraftService.save`, after the applier
  wrote or refused for good (`src/domain/project_draft_event.py`: every kind but `unbind` and `archive`, no save with an
  option, a refusal only when it removes the button), and by the same sender from `ProjectCommandService` once a
  `$project add` command attached a module (`command_event`: a fresh code, `command` set). Body: the `ProjectDraftEvent` (user, code, kind, slug, done or
  refused and the outcome, the proposal's place, the change lines, the owner's reply in English, the model of a done
  switch, a done owner text's saved text, a done attach's or detach's module and procedure, the command of a
  command's event); dedup key `project_draft_event:<user>:<code>:<result>:<outcome>`. The runner takes a 7-day mark under the
  same key (`FirestoreDedupStore` on `worker_task_dedup`, `DRAFT_EVENT_MARK_TTL_S`) before the turn, so a redelivery or
  the same outcome queued again answers 200 `already`. It answers 400 on a malformed body, 200 `skipped` (no active
  profile with an account), 503 when the turn never started (no channel, the project not read: the mark is released and
  Cloud Tasks retries), else 200 `told`: once started, every outcome is final (an empty answer goes to the empty-answer
  report). The turn runs through `notify` (kind `EXTERNAL_TASK`, run origin `background:project_draft_event`, Smart) in
  the proposal's place, or the project's workroom for an owner text; a done model switch posts no line (`decisions/chat_carries_conversation_only.md`).
- **`project_fold`** is enqueued by `ProjectFoldScheduler` (`docs/10_rfcs/PROJECT_CHANNELS_RFC.md` §5.5, Triggers):
  after every stored owner turn of a project's workroom the `idle` fold, delayed by the turn's cache schedule
  (`src/domain/project_cache_schedule.py`, the rule the `project_keepalive` chain follows too: ten minutes before the
  cache the last ping, or the turn itself with the keep-alive off, kept warm cools; from the stored frame's provider,
  Claude 6300 s or 3000 s with the keep-alive off, OpenAI 7200 s or 1200 s; 7500 s for a turn without a frame or a
  provider without a keep-alive interval). `PROJECT_FOLD_IDLE_S`, when set, overrides that delay (a manual lever).
  And the `ceiling` fold at once when the prompt of the turn's last model call (every input leg) was above
  `PROJECT_FOLD_CEILING_TOKENS` (default 250000); the owner's `$new` / `$reset` in the workroom, and his "Switch and start
  fresh" click on a model proposal, enqueue `new` at once (and acknowledge it); `unbind` is reserved for `$project off`
  and the "Unbind" click on the projects specialist's proposal, which runs the same OFF; `close` is enqueued by the
  owner's "Close project" click (the project's last fold, the only trigger a closed project folds on: its status is
  the close's outcome). The fold's cut also stores the day the fold's output was stored as the session's `folded_at`
  (the ranker's PROJECT STATE date) and the fold's trigger as `cut_by`. With the awaiting-answers list wired, the fold is also shown the project's open list entries and its stored output may carry `awaiting_answers_outcomes`; after the files landed and before the cut the applier settles the entries it was shown (best effort: a failure there is logged and never holds the cut back; `docs/05_building_blocks/project_channels/ENGINEERING.md` § 14). The applier also appends one code-written `[mode]` line to `log.md` for each mode-history entry no earlier fold logged (a mode set at creation or confirmed since), counted through the pending fold so a redelivery writes the same lines once. Likewise one `[subproject]` line for each `Project.structure` event no earlier fold applied (a subproject opened, closed, renamed, re-moded or an item moved; a move made, or kept with its reason, by this fold before the model's inputs), bounded by the pending fold's `structure_through` (`docs/05_building_blocks/project_channels/ENGINEERING.md` § 15). A fold drops the `state.md`
  sections of a module detached since the last cut (`dropped_headings`). A `new` fold settles a fresh model switch
  waiting for it (`pending_execution`): its cut applies it, `empty` applies it at once, a final `failed` or
  `stale_frame` drops it with an owner notice in the project's channel (`PROJECT_MODEL_NOT_SWITCHED`). Body `{user_id, slug, generation, trigger, seq}`;
  dedup key `<user>:<slug>:<generation>:<trigger>:<seq>` (`fold_dedup_key`), so one turn's triggers never merge and a
  redelivered owner turn enqueues each once. A failed enqueue is logged at error level and the turn goes on. The
  runner answers 400 on a malformed body; 200 `skipped` (an inactive or unknown user, no fold agent), `no_project`,
  `archived` (a closed project and a trigger other than `close`; nothing is called),
  `stale` (the session was cut since the enqueue), `superseded` (an `idle` fold with a later owner turn, stored or
  under way for less than 30 minutes), `empty` (no turn since the last cut), `stale_frame` (no usable request frame),
  `folded`, `done` (another delivery finished the same fold), `abandoned` (an outside edit made the stored output
  unappliable before anything of it landed: the next trigger folds afresh) or `failed` (final: the template does not
  compose, the inputs or the output are refused, the registry baseline is missing, the files are past the cut cap, the
  workspace refuses a write; the owner gets a notice for the last three; a stored output that no longer applies after
  part of it landed, told once per stored output; an output that failed a check or is no fold object, after the
  agent's corrected retries from the cache, if its gate allowed any, with one ops alert
  (`decisions/project_fold_cached_retry.md`): content is never a redelivery). 503 `retry` asks for another delivery (a provider error or a timeout of the call, no budget
  left before the first call, a session overtaken while read, an archive that would miss turns; each logs at WARNING
  while another delivery will come and at ERROR on the last one, which ends `failed`) up to
  `MAX_FOLD_DELIVERIES` (3) counted from `X-CloudTasks-TaskRetryCount`, then 200 `failed` (missing turns: with one owner
  notice per stored output). The output is
  stored as the pending fold before the first file write; a redelivery re-applies it from the stored input versions
  without a new call, writes each path once and `log.md` last, then the archive, then the cut. After the cut the
  owner texts the output proposes (`owner_drafts`) are drafted and posted once (a redelivery after the cut answers
  `stale` and posts nothing; `decisions/project_owner_texts_by_draft.md`). Every owner notice of the fold (cannot fold,
  stuck, warnings, drafts) goes to the project's bound channel; only a project with no channel reaches the main chat.
- **`project_keepalive`** is enqueued by `ProjectKeepaliveScheduler` (`decisions/project_cache_keepalive.md`): after a
  stored, answered turn of a project's workroom the talk may go on from (the owner's, or a background run that posted, a
  call's review excepted) whose request frame was stored, the first ping, delayed by the
  frame's `keepalive_s` (the provider's interval for the turn's model and cache lifetime, `LLMPort.cache_keepalive_s`:
  Claude's one-hour entries 3300 s, OpenAI's 30-minute retention 1500 s, none for Gemini, Grok, older OpenAI models and
  five-minute entries, which get no ping); after a ping that read the cache, the next one at the same interval while the
  turn's cache schedule holds one more (`KeepalivePing.has_next`, `src/domain/project_cache_schedule.py`: pings until
  the cache stays warm to 1 h 50 or later, so Claude stops after its first ping at 0:55, OpenAI after its fourth at
  1:40) and it falls before the chain's deadline (the turn's time plus 2 h, `CHAIN_SPAN`, a backstop). The
  `[ProjectKeepalive]` line's `next=no` after a ping that read the cache is the schedule's end. Body `{user_id, slug, generation,
  seq, provider, model, interval_s, deadline, ping}` (`KeepalivePing`), never the generation's key; dedup key
  `project_keepalive:<user>:<slug>:<generation>:<seq>:<ping>`, so a redelivered ping does not enqueue its successor
  twice (the deadline and the stored owner turn bound the chain whatever a name does). A failed enqueue is logged at
  WARNING (a lost ping costs one cache rewrite). The runner answers 400 on a malformed body, else 200 with one
  `[ProjectKeepalive]` INFO line and a status: `disabled` (`PROJECT_CACHE_KEEPALIVE=0`), `past_deadline`,
  `user_inactive`, `no_project`, `archived`, `unbound`, `stale_generation` (a cut ran), `superseded` (a later owner
  turn is stored or under way: it scheduled its own chain), `long_turn_active` (the next turn's tools carry
  `cancel_long_turn`), `stale_frame` (the frame is not this turn's, the project's provider or model changed, no key),
  `failed` (the call failed: no retry, the chain ends), `missed` (the ping read no more than it wrote or sent uncached:
  the chain ends) or `pinged`. The call is `ProjectKeepaliveAgent` (agent type `project_keepalive`: its own billing
  and `prompt_content` row); its answer is discarded and nothing is stored or delivered.
- **`coaching_call_read`** is enqueued by `TutorCallService.send_call` in place of the review, for a call of a coaching
  programme while `COACHING_TALK_READ` is on (no Scheduler job); when it cannot be enqueued the review is queued
  directly. Body `{user_id, slug, path, attempt}`, in a later try also `left`, what the earlier ones did not bring when that is not all
  (`marks`, `bricks`, or ids of bricks); dedup key `coaching_call_read:<user_id>:<path>:<attempt>`. The first
  try reads the call, writes its records and queues `tutor_call_review` with the marks in the body (`marks`), under the
  review's own name `<user_id>:<path>`. The review is queued also when the reading fails, without marks, and also with
  nothing to read it (the switch turned off meanwhile); a delivery after one that died reads nothing, queues it and the next try. A
  failed try queues the next (attempts 2 to 5, after 15 minutes, 45 minutes, 3 and 8 hours), which writes records only
  and never queues a review. Answers: 400 a body that names no call file; 200 `skipped`, `gone`, `read`, `not_read`;
  200 `unread` when the review could not be queued on the last delivery and the call is marked so; 503 (delivered again)
  when the review or a next try could not be queued. The contract is `call_read_task.py`'s docstring.
- **`tutor_call_review`** is enqueued by `TutorCallService.send_call` when the learner sends a lesson call to its
  project (`OwnerInboxService.send_one` on the call's owner inbox item, `decisions/lesson_calls_in_owner_inbox.md`:
  asking Lelik during the call, sent at the call's end report `/voice/submit-transcript`, the call page's button after
  it, `/api/voice/call-text/file` with `target: project` and the page's `call_id`, or the Cabinet's
  `POST /api/user/inbox/<item_id>/send`), after the call's file was kept as `projects/<slug>/calls/<name>` and posted
  in the channel of the Learning project the call opened with: the route answers in
  seconds and the review, which takes minutes, runs here (Cloud Run throttles the CPU once a response is sent). Body
  `{user_id, slug, path}`, never the account (the runner reads it from the fresh profile); dedup key
  `<user_id>:<path>`, where the name is the call's start minute and a digest of its entries
  (`call_text_markdown.call_project_filename`); a call already kept is never posted again, and reviewed again only when a
  course's review of it failed (below), so the key only backs that up. A file not kept, or a failed enqueue, after the post is logged at ERROR and ops-alerted; the send
  still counts as done. The runner answers 400 on
  a body that names no file directly in the project's `calls/` folder; 200 `skipped` (no active profile with an
  account, the project gone or closed since the press), 200 `gone` (the kept file is not there, logged at ERROR), 503
  when the turn never started (Cloud Tasks retries), else 200 `reviewed`: once started, every outcome is final. The
  run goes through `notify` (kind `EXTERNAL_TASK`, run origin `background:tutor_call`, Smart, `project_slug`) with the
  file's whole text as the `TurnEvent` lines under a header naming the `lang-call-review` skill
  (`src/domain/coaching_types/learning/tutor_call_review_texts.py`); it records the call's results with `learner_record`
  (`docs/05_building_blocks/project_channels/ENGINEERING.md` § 16). For a coaching programme
  the run also gets the learner's own lines as the one file it may quote and a turn id of the
  file's name; a programme record that cannot be read raises, so Cloud Tasks retries. There a review that failed is
  tried again also when it had started: `MAX_REVIEW_TRIES` (3) tries, a turn stalled at its cap not once. The failed one
  answers 200 `again_later` and queues the next as a task of its own, `RETRY_DELAYS_S` later (2 minutes after the first
  failure, 13 after the second, by the task's schedule time; body with `attempt`, dedup key `<user_id>:<path>:<attempt>`);
  when that enqueue fails twice in a row it answers 503, the queue's own retry (the second asking finds by its name a
  task whose create landed and answered an error). A try whose deliveries broke off `MAX_TRY_DELIVERIES` (3)
  times runs nothing more and hands over to the next one, also when the store still cannot be read, whatever project
  the call is of: the queue uses up its own retries within seconds. The next run is given what the earlier one recorded, so no
  judgement is written twice. After the third try the runner queues a late one, marks the call in the course
  (`learning:call_unread`) and answers 200 `unread`; a mark that could not be written raises. The late tries are attempts 4 to
  6 of the same body, by the task's schedule time at the next of 08:00, 13:00 and 18:00 on the learner's clock an hour away or
  more; the last failed one marks the call given up. A try of a call read meanwhile answers 200 `read_already`; one that meets a run of the same
  call runs nothing and answers 200 `being_read`, a late one after it queued the next late one (503 when it could not). The learner's
  second send of an unread call queues attempt 3 at once (dedup key `<user_id>:<path>:sent-again-<five-minute bucket>`)
  (`docs/05_building_blocks/coaching_learning/ENGINEERING.md`, "How a call of a course goes").
- **`geo_mark_turn`** is enqueued by `GeoMarkService.redeem_link` (`POST /geo/<link_id>`) when the owner wrote text after
  `$geo`; a failed enqueue appends the question and the mark to the session instead. `GeoMarkTurnTask` hands the payload
  to the Slack adapter's turn runner, which re-authorizes the user and runs the turn: 400 on a missing key or another
  platform, 501 without a runner. Design: `docs/10_rfcs/GEO_MARKS_RFC.md` §4.5.

## Keep-alives

The two keep-alive jobs of § Scheduler jobs above, and the procedure behind them.

### The two jobs

`alek-bot-dev-keep-alive` is `GET /health` without OIDC; it avoids dev cold starts. `alek-voice-relay-dev-keep-alive`
POSTs `/voice/relay-warmup` on the main service (`src/web/voice_control_plane_app.py`, OIDC, audience = that route's
URL, empty body), which GETs the relay and waits for it. The relay's cold start outlasts Cloudflare's WebSocket
handshake, and Scheduler cannot call the relay directly: its request carries a `Content-Length`, which the relay's
`websockets` parser rejects. The attempt deadline must outlast the warm-up's own wait.

The ping is best effort: Cloud Run reclaims idle instances anyway. So a web call also wakes the relay when it starts
(`src/web/voice_web_call_app.py`, the same warm-up), and `/connect` waits for it, at most 12 s, before asking the SFU to
dial; past the bound it dials anyway.

### Why

The main service deploys with `--min-instances=0` (`cloudbuild-dev.yaml`, step `deploy-main`), so an idle instance is
shut down and the next request pays a cold start and rebuilds in-memory state. Scale-to-zero costs nothing; a
Cloud Scheduler job that sends `GET /health` on a short schedule keeps one instance alive for cents a month.
`min-instances=1` does the same for a real monthly cost. The owner's choice is the ping.

Keep-alive prevents instance shutdown only. It does not cure CPU throttling: Cloud Run throttles CPU once a response
is sent, so work started with `asyncio.create_task` in a route stalls even on a warm instance. Background work goes
through Cloud Tasks, a separate request with full CPU (`CLAUDE.md` § Traps, § The hub above).

### How it is set up

- **Live job: build-managed.** `scripts/infrastructure/cloudbuild_scheduler_jobs.sh` (step `scheduler-jobs` of
  `cloudbuild-dev.yaml`) updates or creates the job `alek-bot-dev-keep-alive` on every deploy; it is not set up by
  hand. Its schedule and attempt deadline are set in that script; the job list is § Scheduler jobs above.
- **Target:** `GET /health`, unauthenticated, answers 200 with a healthy status body
  (`src/web/main_service_routes.py::create_main_service_blueprint`).
- **The voice relay has its own keep-alive** (a different job, through the main service); see § The two jobs above.

### Checking and fixing

- Job exists and ran: `gcloud scheduler jobs describe <job> --location=<region>`; force a run with
  `gcloud scheduler jobs run <job> --location=<region>`.
- Execution results: Cloud Logging, `resource.type=cloud_scheduler_job` and `resource.labels.job_id=<job>`.
- 4xx/5xx in those logs: call `<service-url>/health` by hand; a healthy service answers 200.
- Instance count on the Cloud Run metrics page should stay at 1 between requests.

### Alternative: min-instances

`make start` sets `--min-instances 1` on the service and `make stop` sets it back to 0 (`Makefile`). Use it when the
ping is not enough; it is billed for the instance while idle.

### Removal

`gcloud scheduler jobs delete <job> --location=<region>`. For the build-managed job also remove its block from
`scripts/infrastructure/cloudbuild_scheduler_jobs.sh`, or the next deploy recreates it.
