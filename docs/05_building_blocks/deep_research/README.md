<!-- human-doc
about:
  job_main.py
  src/agents/deep_research_agent.py
  src/agents/claude_deep_research_runner_agent.py
  src/ports/deep_research_port.py
  src/ports/job_runner_port.py
  src/adapters/claude_deep_research_adapter.py
  src/adapters/cloud_run_jobs_adapter.py
  src/services/deep_research_delivery.py
  src/services/deep_research_notice_sender.py
  src/services/deep_research_failed_task.py
  src/domain/deep_research_notices.py
  src/domain/deep_research_drive_copy.py
-->
# Deep research

**Status: hidden.** No model is offered the deep research capability, and Smart carries no instruction about it, so no
run starts from a chat turn. The owner runs deep research as an outside worker on the
[external task queue](../external_task_queue/README.md), briefed by a personal skill. The code below is kept as built,
for a future system skill to call.

## What it is for

Deep research is a long, expensive, autonomous investigation. A model searches and reads the web for a long stretch and
writes one cited report. This block starts such a run from a chat turn, runs it **outside the main service**, and brings
the report, or an honest failure notice, back to the channel the request came from.

Everything in the design follows from one fact: the work is far longer than a web request or a queued task can live. So
the chat side only **starts** a run and answers at once. The run itself is a Cloud Run Job that owns the whole loop and,
when done, hands the finished text back to the main service as ordinary background tasks.

What it is not:
- It is not a chat agent. It does not go through the provider and tier choice that chat uses; one provider, Anthropic's
  models, is the only backend.
- It writes no memory.
- It does not draw the report itself. The styled page is made by the page generator in
  [document generation](../document_generation/README.md).
- Whether Smart should start a run at all, asking what is missing and confirming the brief first, is prompt behaviour,
  not code.

## How it fits

- **Why a Job, not a task.** The main service lives in short requests, and routine background work is kept short on
  purpose. A research run is the one thing that is neither, so it gets a deployable unit of its own. See
  [topology](../../07_deployment/TOPOLOGY.md) and [background work](../background_work/README.md).
- The Job knows nothing of the application's wiring. It builds only what it needs: a model client, a task queue, the
  media store and the account records it bills against.
- It talks back to the main service only through background tasks, so it needs the service's worker identity. Without
  it, the tasks are refused and nothing is delivered.
- Delivery uses [document generation](../document_generation/README.md) for the page and
  [delivery and notifications](../delivery_and_notifications/README.md) for the failure notice.
- The cost is recorded on the account so research shows up in [billing and quota](../billing_and_quota/README.md).
- Optional per-owner switches in the [Cabinet](../user_cabinet/README.md): a second critic pass, and a copy of the page to
  the owner's [drive](../user_drive/README.md).

## How it works

1. **Start.** Smart delegates the research with a complete brief. The specialist builds a prompt, appends the language
   instruction, and asks the job runner to start an execution with the brief as input. It returns "started" immediately.
   The orchestrator treats that as a deferred delivery, so an empty reply after it is not an empty answer.
2. **Research.** Inside the Job, one streamed model session uses the provider's own search and fetch tools. The provider
   runs the tools; the agent only resumes the session when the provider pauses it, and retries a plain overload with
   backoff. It returns partial text if the model runs out of room and refuses to continue on a refusal.
3. **Optional critic pass.** If both the owner's setting and the environment allow it, a fresh session receives the first
   report as **unverified leads** and must write a new report as if those notes did not exist. A failed second pass keeps
   the first result.
4. **Capture, bill, deliver, in that order.** The raw outputs are saved and the cost recorded before delivery is tried, so
   a failed delivery never leaves expensive work uncounted or unsaved.
5. **Delivery.** The raw rounds are stored privately; the owner is not sent their links. A task asks the page generator to
   turn the report into a styled page, which is sent to the channel the request came from. If the owner opted in, the page
   is also copied to their drive, on a best-effort basis; the chat is not told about the copy, and a failed copy is only logged.
6. **Failure.** The Job cannot talk to the owner, so every failure ends by queueing a notice task. The notice states the
   reason in plain words, for example that the research finished but the report could not be prepared. It is sent once.

## Principles and what must never break

- **Paid work is never retried.** The runner has no retry, the Job is deployed without retries, and only a plain
  overload is retried inside the loop. A retry would redo and pay for the whole investigation.
- **The Job's own task timeout is the only ceiling.** No inner deadline cuts a run short.
- **Billing and capture come before delivery.** Expense and output are never lost to a delivery failure.
- **The report returns to the channel it was asked in,** whatever the owner's primary channel is.
- **A failed prompt build stops the run.** There is no fallback prompt, and no job is submitted.
- **A provider pin outside the allowed list fails the request;** it never falls back to another provider silently.
- **The report's input and output are priced separately.** Collapsing them would bill a report-sized output at the input
  rate.
- **A critic pass treats the first report as leads,** not facts, so errors are not simply copied forward.
- **The Job needs the worker identity, and the failure is silent without it.** Tasks sent without it are refused, so the
  report is never delivered. It is a deployment fault, not a runtime one.

## Decisions behind it

- [Deep research RFC](../../10_rfcs/DEEP_RESEARCH_RFC.md): the origin of the two-phase idea; only its Anthropic and Job parts
  match the code.
- [Why a Job](../../04_solution_strategy/decisions/cloud_tasks_vs_jobs.md).
- [Deep research hidden](../../04_solution_strategy/decisions/deep_research_specialist_hidden.md): why no model is offered
  it.
- [Drive copy of the report](../../04_solution_strategy/decisions/deep_research_drive_copy.md).
- [Notification budget per tier](../../04_solution_strategy/decisions/notification_sla_per_tier.md): the short notice
  has its own budget; the research does not.
- [Gemini adapter removal](../../04_solution_strategy/decisions/gemini_deep_research_adapter_removal.md) and
  [OpenAI adapter deferred](../../04_solution_strategy/decisions/openai_deep_research_adapter_deferred.md): why one
  provider.

## Where to start reading

1. `src/agents/deep_research_agent.py`: the kick-off.
2. `src/adapters/claude_deep_research_adapter.py`: tier to model and the job start.
3. `job_main.py`: the whole run, in order.
4. `src/agents/claude_deep_research_runner_agent.py`: the research loop.
5. `src/services/deep_research_delivery.py`: storage and the page task.
6. `src/services/deep_research_failed_task.py`: the failure path.
