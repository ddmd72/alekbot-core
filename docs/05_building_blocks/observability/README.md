<!-- human-doc
about:
  src/utils/logger.py
  src/utils/logging_context.py
  src/utils/telemetry.py
  src/utils/logfire_redacting_exporter.py
  src/utils/memory_scope.py
  src/adapters/bigquery_prompt_content_adapter.py
  src/adapters/proc_memory_probe.py
  src/adapters/tracemalloc_census.py
  src/ports/prompt_content_store.py
  src/ports/memory_census.py
  src/ports/memory_probe.py
  src/domain/observability.py
  src/domain/log_redaction.py
  src/domain/memory_telemetry.py
  src/services/memory_telemetry_service.py
  src/composition/memory_telemetry_setup.py
-->
# Observability

## What it is for

A system that thinks in the background, delegates between agents and calls several vendors cannot be understood by reading
its code. This block is what the system records about itself while it runs, and why each record exists. The aim is that
when something goes wrong, there is a place to look that answers the actual question, and that looking never puts the
owner's data at risk or changes how the system behaves.

Different questions need different records, so there are several streams rather than one:

- **Logs** say what happened, in order, for one request or one user.
- **Spans** say how long things took, who called whom and which vendor served a call. They show the cascade: which agent
  delegated to which, what each got back, which calls failed.
- **Prompt content** keeps exactly what was sent to and returned by each model call, in a durable store inside the owner's
  own cloud perimeter, expiring on its own.
- **Memory measurements** put on record how much memory a running container used and which units of work were open at the
  time. The host kills a container that crosses its memory limit and leaves no log of what was running; this stream
  explains such deaths.

The streams are joined by a shared trace identifier, so one request can be followed across all of them.

What it is not. It is not alerting and not billing. Which alert rules exist is an operations matter, and the cost of a call
is [billing and quota](../billing_and_quota/README.md). How to read the data, with queries and filters, is the logging
procedure in the deployment folder. The marks that stop an event from being handled twice are not observability; they
belong to [background work](../background_work/README.md).

## How it fits

- **Agents.** Every model call goes through one place in the base agent, which is where logs, the call span and the prompt
  record are made. Agents write business context only, because lifecycle lines come from the base.
- **Providers and billing.** Records say which vendor and model actually served a call, not which was asked for. See
  [model providers](../model_providers/README.md).
- **The chat channels and workers.** They set the context that gives logs their user, session and event identifiers.
- **Files and privacy.** What may leave the process in telemetry is limited. See
  [trust and untrusted content](../../08_concepts/trust_and_untrusted_content.md).
- **Where it runs.** Every service reports; the container-memory measurements are wired into each service's start.
  See [topology](../../07_deployment/TOPOLOGY.md).

## How it works

**Logs.** In the cloud, logs are structured and carry the user, session, event and trace identifiers as labels, so a
request can be found by label. Locally they go to a console and a file. Third-party HTTP libraries are held quiet, because
their informational lines contain full addresses, and for Telegram those hold the bot's secret.

**Spans.** A tracing backend is chosen by configuration: the cloud's own tracing, Logfire, both, or none. Our own spans cover
intake, conversation, delegation, voice and the drive connector. Each model call adds one leaf span with metadata only: the
model, the agent, the vendor, tokens and latency, never content. Optionally, vendor SDK instrumentation also attaches the
real prompt and response to its own span, which shows what the adapters and prompt caching actually did.

**Prompt content.** After a successful model call, a record of the request and the response is written in the background
to a table that expires by partition, so no cleanup job exists. Capture is a best-effort side effect: it never blocks and
never breaks a request. Content records carry text and tool calls, never file or image bytes. Deep research and voice turns
write their own records outside the normal path.

**Why two places hold content.** The durable store and the cascade view serve different needs. The table is durable and
can be queried in bulk but has no notion of parent and child. Logfire shows the cascade but is a hosted analysis tool.
The split is durability against analysis, not sensitivity, because both hold content.

**Memory measurements.** Each process samples its own memory on a timer, and samples more often when it is close to the
limit, so the last seconds before a kill are on record. Call sites wrap units of work, such as a background task, a chat
turn, an agent execution or a subprocess, in a scope that records the container's memory at the start, the end and the
peak. An opt-in, slow census can attribute memory to code lines for one investigation window.

## Principles and what must never break

- **Measurement never changes behaviour.** Capture and memory sampling never gate, throttle or raise into the code they
  observe. A failed probe is skipped; a failed record write is logged and dropped. The work-unit scope does nothing until
  the service installs its hooks and never raises.
- **A failed model call leaves no prompt record and no call span.** Recording sits on the success path. Failed calls are
  visible in the cascade view and in logs only.
- **File contents never leave the process in a span.** Anything that is not text, a tool call or reasoning is replaced with
  a placeholder at export time. If the redacting exporter cannot be built, content capture is switched off rather than
  sent unredacted.
- **Secrets and addresses stay out of logs.** Exception text from vendors and libraries may carry paths or addresses, so it
  passes through redaction before it is logged.
- **Two context sets feed two streams.** The logging context and the telemetry context are separate; setting only one
  leaves the other stream without the identifier.
- **A memory scope's change is the container's change, not the unit's.** Everything that ran alongside is included. Read
  the overlapping samples before blaming a unit, and weight samples by their interval, because rows are not time.
- **The census is slow on purpose.** Switch it on for one window and off after, because it slows the process and, in the
  cloud, needs processor time after a response which the host may withhold.
- **Scope kinds are a fixed set.** The column must stay groupable.
- **Keep the capture switches honest.** Prompt capture needs both its switch and its dataset; the content switch for the
  hosted tool is a separate kill switch that defaults to off.

## Decisions behind it

- [Prompt content capture](../../04_solution_strategy/decisions/logfire_prompt_content_capture.md): threat model and
  alternatives.
- [Tracing backend, interim](../../04_solution_strategy/decisions/tracing_backend_both_interim.md),
  [LLM observability pending](../../04_solution_strategy/decisions/llm_observability_pending.md),
  [Gemini instrumentation](../../04_solution_strategy/decisions/gemini_logfire_instrumentation.md).
- [Memory telemetry](../../04_solution_strategy/decisions/memory_telemetry.md): why container memory is measured.
- [Task deduplication](../../04_solution_strategy/decisions/worker_task_dedup.md): the marks that stop an event from
  being handled twice.
- Reading the data, including the memory analysis queries: the [logging procedure](../../07_deployment/LOGGING.md) and
  [alerting](../../07_deployment/ALERTING.md).

## Where to start reading

- `src/utils/logger.py` and `src/utils/telemetry.py`: logs, spans and the backend choice.
- `src/utils/logfire_redacting_exporter.py`: what is stripped from spans.
- `src/agents/base_agent.py`: the single capture point of every model call.
- `src/adapters/bigquery_prompt_content_adapter.py`: the durable prompt store.
- `src/domain/log_redaction.py`: how secrets are kept out of log lines.
- `src/services/memory_telemetry_service.py` and `src/utils/memory_scope.py`: sampling and work-unit scopes.
