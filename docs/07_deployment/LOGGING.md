<!-- living-doc
covers: none
-->

# Logging Guide

How to read what the system recorded. Four sources, each answering a different question; pick by the question, not by
habit. The short version for agents is in the root `CLAUDE.md` § Debugging Cloud Run; this file holds the detail.
Project ID, service and user IDs come from `.env` / memory, never from this file.

| Question | Source |
|---|---|
| What happened, errors, tracebacks, control flow | Cloud Logging (this file, below) |
| The actual prompt and response of an LLM call, tokens, history over many turns | BigQuery `prompt_content` |
| Who delegated to whom, what each call got and returned, failed calls | Logfire |
| Memory over time per process | BigQuery `alek_memory_dev` (§ Memory telemetry below) |

Why the content stores (BigQuery, Logfire) are split as they are, and their sensitivity rules:
[observability](../05_building_blocks/observability/README.md).

## How a log line is produced

`src/utils/logger.py::setup_logger` picks the handler by `src/utils/cloud_run.py::on_cloud_run` (a Cloud Run service sets `K_SERVICE`, a job sets `CLOUD_RUN_JOB`):

- **Cloud Run (service or job):** `StructuredLogHandler` at INFO writes one JSON object per line to stdout. `_CloudContextFilter` adds
  the labels `user_id`, `session_id`, `event_id`, `trace_id` (from `src/utils/logging_context.py` and the active span),
  so they are filterable as `labels.user_id=...` in Cloud Logging. Only INFO and above reach it. Cloud Logging lifts
  the special fields out of each line (severity, labels, `sourceLocation`); a line left with only its message is stored
  as **`textPayload`** — most lines. A line with `extra={"json_fields": {...}}` is stored as **`jsonPayload`** (the
  fields plus `message`): the memory telemetry lines, the OpenAI payload line and the coaching run line. An entry in `textPayload` with
  `sourceLocation` and `labels.python_logger` is therefore a parsed structured line, not a plain print.
- **Otherwise (local only):** INFO to the console through `AlekFormatter`, DEBUG to `alek_debug.log` (truncated on every start).

Traps:
- `LOG_TRACE_CONTEXT` (`make logs-mode-clean` / `logs-mode-full`) is read only by `AlekFormatter`. A Cloud Run service
  uses no such formatter, so on the service those two targets change nothing in the logs.
- Plain `extra={...}` fields of a log call do not reach Cloud Logging: the handler serializes the message, the labels
  and `json_fields` only. A `jsonPayload.event=...` filter finds only `json_fields` lines (memory telemetry); for any
  other line grep the message text.
- `fetch-logs`, `-relay` and `-indexer` write the `textPayload` of each entry, so a `jsonPayload` line (memory
  telemetry) comes out as an empty line; `fetch-logs-job` writes gcloud's default job-log format. Once fetched, grep
  the local file instead of looping `gcloud logging read`.

## Cloud Logging

The `Makefile` targets use `SERVICE_NAME`, `RESEARCH_JOB`, `VOICE_RELAY`, `INDEXER` (the `*-dev` names; there is one
live environment) and `K` (default 300). Most pass `--project=<PROJECT_ID>` from `.env`; `make logs` and the `logs-mode-*` targets use
gcloud's active project. `logs-job` and `logs-execution` ignore `K` (fixed 100 and 200 entries).

| Workload | View | Fetch to a local file | Live |
|---|---|---|---|
| Main service | `make logs` | `make fetch-logs` -> `alek_debug.log` | `make logs-tail` (`logs-perf`: perf lines only) |
| Deep-research job | `make logs-job` | `make fetch-logs-job` -> `alek_debug_job.log` | none |
| Voice relay | `make logs-relay` | `make fetch-logs-relay` -> `alek_debug_relay.log` | none |
| Drive indexer | `make logs-indexer` | `make fetch-logs-indexer` -> `alek_debug_indexer.log` | none |

A single job execution: `make list-jobs`, then `make logs-execution EXECUTION=<name>`. Job logs have resource type
`cloud_run_job`, so `logs-tail` (which filters `cloud_run_revision`) never shows them.

Filters for the Log Explorer or `gcloud logging read '<filter>' --project=<PROJECT_ID> --limit=N --format=json`:

```
resource.type="cloud_run_revision" AND resource.labels.service_name="<SERVICE_NAME>" AND severity>=ERROR
labels.user_id="<USER_ID>"
labels.session_id="<SESSION_ID>"
resource.type="cloud_run_job" AND resource.labels.job_name="<RESEARCH_JOB>"
```

`session_id` is `f"{user_id}:{channel_id}"` (`docs/08_concepts/DATABASE_SCHEMA.md`). Add `--freshness=2h` to bound a
user or session query.

### Provider failover and breaker lines

`BaseAgent` and the breaker log these as message text, with the agent and the `<from>-><to>` providers inside it:
`llm_fallback`, `llm_fallback_ok`, `llm_fallback_failed`, `llm_fallback_refused`, `llm_no_fallback`, `llm_both_open`
(`src/agents/base_agent.py`), `provider_breaker_open provider=... agent=...` (the agent whose failure tripped it) and
`provider_breaker_closed` (`src/adapters/in_memory_provider_resilience.py`).

```bash
grep 'llm_fallback\|llm_no_fallback\|llm_both_open\|provider_breaker_' alek_debug.log   # add: | grep agent=<type>
```

### The coaching run line

One INFO line per run of a coaching project, logged when the run ends (`KernelRunHooks._run_line`,
`src/services/coaching/kernel_hooks.py`; COACHING_PLATFORM_RFC §5.4.7). Its message is
`[CoachingRun] user=<8> package=<p> kind=<chat|call_review|reminder> read=<bool> steps=<ids> anchors=<n> unloaded=<n> cut=<n> calls=<n> written=<n> refused=<n> flagged=<n> corrected=<n> unresolved=<n> state=<outcome>`
(the local console shows it so). It carries `json_fields`, so on Cloud Run it is a `jsonPayload` (and `fetch-logs`
writes it as an empty line: query it): `event="coaching.run"`, `message` and the fields `user` (the first eight characters), `package`, `generation`, `run_kind`, `origin`, `read` (false: the
programme's records were not read and the summary said so), `steps_at_work`, `anchors` (one object per anchor line:
`name`, `skill`, `shown` in this generation, `loaded` by the run), `summary_chars`, `sections_cut` (the type sections
cut at their budget), `skipped` (records this version cannot show), and the coaching tool's `calls`, `written`,
`refused`, `flagged`, `corrected` and `unresolved` (references by name, `attribute:key` or `sitting:today`, that
resolved to no record and were kept as written, §5.3.1), and `state`, what came of the answer key `sitting_state` (how the
parts of a sitting's plan stand, §5.3.2; `-` in the message and empty in the field for a type without the key). It holds no project name, no value and no text. `unloaded` counts the anchor lines
whose text was neither shown nor loaded: a run that acted on a step without its text. Learning is the one coaching type
registered.

```
jsonPayload.event="coaching.run" AND jsonPayload.anchors.shown=false
```

`state` is one of: `kept`; `partly`, `missing`, `none`, `unreadable` (the misses); `overtaken` (a run that began later has
said its state); `not_due`; `no_reply` and `not_asked` (the host's own outcomes); `failed` (the store did not take it, or not
in time: an ERROR line `sitting state not kept` stands beside it). How often a state that was due is missed is the misses
over the misses and `kept`; the model is not in the line, so join by time with the LLM call to tell providers apart.

A miss has a WARNING line of its own, `[CoachingState] ... <outcome>: due=<p1,p2> unread=<p2>`, with
`event="coaching.sitting_state"` and `user`, `package`, `run_kind`, `outcome`, `due` and `unread` (parts by their numbers:
no name, no value, no text).

### Document service and reader lines

- `[DocumentService] read <status>: kind=... store=... caller=... detail=... request=...` is the one failure line of the
  document service (`src/services/document_service.py::DocumentService._done`): ERROR for the systemic statuses
  (`_ERROR_STATUSES`), WARNING otherwise.
- A failed provider call of the document reader leaves no span content; it leaves one WARNING
  `llm_call_failed provider=<p> error_type=<t> window=reader` (`src/agents/drive_document_reader_agent.py`).

## LLM content: BigQuery `prompt_content`

Rows are one per successful LLM call through `LLMPort`, written by `BaseAgent._call_llm`, day-partitioned with a 30-day
expiry (`src/adapters/bigquery_prompt_content_adapter.py`). A failed call has no row; look for it in Logfire.

- Capture is on only when `DEBUG_PROMPTS=true` and `BIGQUERY_PROMPT_DATASET` are both set
  (`src/composition/service_container.py::ServiceContainer._init_prompt_content_store`). `DEBUG_PROMPTS` defaults to
  `false` (`src/config/settings.py`); `cloudbuild-dev.yaml` sets both for the service and the job. Locally set both in
  `.env` to capture.
- Read it with `bq query --project_id=<PROJECT_ID> --use_legacy_sql=false --format=json`. Use JSON: `request_text` is
  multi-line and breaks CSV. Columns: the root `CLAUDE.md` § Debugging Cloud Run; the recording point is
  `src/agents/base_agent.py::BaseAgent._call_llm` (its rules: `src/agents/CLAUDE.md`).
- `trace_id` carries a `tr_` prefix (`src/utils/telemetry.py`); strip it before joining to Logfire. The stored
  `span_id` is the enclosing span, and there is no `parent_span_id`, so BigQuery cannot answer relationship questions.
- The deep-research runner calls the Claude SDK directly and bypasses `LLMPort`, so its prompts and per-turn calls are
  not captured. It logs a summary-only INFO line per pass (`src/agents/base_agent.py::BaseAgent._debug_raw_turn`), found
  in the job logs. The job does write the query and each pass's result as rows under the same gate
  (`job_main.py::_capture_research_result`).

## Logfire: the cascade

Logfire holds the same content plus the call tree. Use it for anything about relationships between calls and for failed
calls. It is on when `TRACING_BACKEND` is `logfire` or `both` and `LOGFIRE_CAPTURE_CONTENT=true`,
and `LOGFIRE_TOKEN` is set; without the token tracing degrades to Cloud Trace (`src/utils/telemetry.py`; the capture flag is a kill switch that drops back to metadata-only without a deploy). Design
and threat model: `docs/04_solution_strategy/decisions/logfire_prompt_content_capture.md`.

Traps:
- Gemini SDK spans are off while google-genai is 3.x or newer
  (`src/utils/telemetry.py::google_genai_instrumentation_decision`). Gemini turns carry only our own `llm.call` spans;
  their content is in BigQuery.
- File parts of an LLM call (images, PDFs sent natively) are replaced by `{"type": "file_omitted", ...}` in the exported
  `gen_ai.*` attributes (`src/utils/logfire_redacting_exporter.py`). The document reader's provider calls run with SDK
  instrumentation suppressed (`src/utils/telemetry.py::sdk_spans_suppressed`), so a reader call shows only our
  `llm.call` span.

Logfire exposes an MCP server, so an agent session can run SQL over the telemetry. That is local tooling, not a
project dependency: nothing is added to `requirements.txt` or the container.

## Memory telemetry

Every process (`main.py`, `indexer_main.py`, `relay_main.py`, `job_main.py`) samples its own memory and writes
`memory.*` records (`memory.boot`, `memory.sample`, `memory.scope`, `memory.payload`, `memory.census`) as structured log
lines; a log sink routes them to BigQuery (sink and dataset: [README.md](README.md) § Memory telemetry sink). Record
shapes: `src/domain/memory_telemetry.py` (`sample_fields`, `scope_fields`); rationale:
[`memory_telemetry.md`](../04_solution_strategy/decisions/memory_telemetry.md).

### Analyst caveats

- `usage_mb` is the container's metered memory (cgroup), the figure Cloud Run kills on. It includes the in-memory
  writable layer (`/tmp`, reported as `tmp_mb`), which `rss_mb` does not.
- `children[]` and `scopes[]` are capped (`sample_fields`: largest children first, oldest scopes first), so use
  `n_children` / `n_scopes` for the true count.
- **`delta_mb` is the container's change, not the unit's.** It includes everything that ran alongside.
  `concurrent` (`src/utils/memory_scope.py::_Open.concurrent_peak`) counts every scope open at the busiest moment,
  including the unit's own enclosing and nested scopes. So `concurrent = 1` proves nothing else overlapped, but a chat
  turn that ran an agent has `concurrent >= 2` even when it ran alone. For such units read the overlapping
  `memory.sample` rows (their `scopes[]`).
- **`usage_peak_mb` can miss a spike shorter than the sample interval.** It is the highest sample a tick saw while the
  scope was open, plus its start and end reads.
- **`memory.payload` covers OpenAI only.** Claude, Gemini and Grok requests are not measured. It can be joined to
  `memory.scope` by `trace_id`, which for a payload row is in the log labels, not in `jsonPayload`; both ids come from
  the request's tracing context and are not guaranteed equal.
- **The census is slow by design.** `tracemalloc` slows the process and holds bookkeeping memory: switch it on for one
  investigation window and off after. `traced_mb` counts Python allocations since tracing started; `usage_mb` is the
  whole container, so the two differ by the interpreter, native libraries and the tracing bookkeeping.
- **Reading a census.** `MEMORY_TRACEMALLOC` switches it on at process start, so only later allocations are attributed.
  After a long `chat_turn` scope (at most one cycle per cooldown, `src/domain/memory_telemetry.py`) it writes three
  `memory.census` rows: `turn_end` (what still holds memory when the turn ends), `idle` (the same after a quiet delay;
  the cycle only waits, it does not check that no scope is open) and `released` (after `gc.collect()` and
  `malloc_trim(0)`). `usage_after_mb` well below `usage_before_mb` means the process held free allocator pages; no drop
  with `traced_mb` still high means a live reference holds the memory, and `sites[0]` names the allocating line.
- **Cloud Run throttles CPU outside requests** (request-based billing). The sampler then runs in bursts and a census, which needs CPU after the response has gone
  out, may never complete. For a census window turn CPU throttling off on the service (instance-based billing while
  it is off) and restore it afterwards. That is a live Cloud Run change: the owner decides it.
- **Rows are not time.** The sampling interval depends on pressure and on `MEMORY_SAMPLE_INTERVAL_S`, so weight rows by
  their interval when computing a duration (third query below; under throttling real gaps are longer, so that figure
  is a lower bound). `boot` separates processes of one revision.

### Queries

BigQuery, dataset `alek_memory_dev`, table `run_googleapis_com_stdout`, date-partitioned (retention: the deployment
doc). Replace `<PROJECT_ID>`. The columns are fields of `jsonPayload`; the `CAST`s guard against numeric fields typed as
strings.

Peak container memory per hour, per service:

```sql
SELECT TIMESTAMP_TRUNC(timestamp, HOUR) AS hr, jsonPayload.svc AS svc,
       MAX(CAST(jsonPayload.usage_mb AS FLOAT64)) AS peak_mb
FROM `<PROJECT_ID>.alek_memory_dev.run_googleapis_com_stdout`
WHERE jsonPayload.event = 'memory.sample' AND timestamp > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 14 DAY)
GROUP BY hr, svc ORDER BY hr
```

Which work units were open at the highest samples (the black box for an OOM):

```sql
SELECT timestamp, jsonPayload.svc, jsonPayload.usage_pct, jsonPayload.n_scopes, jsonPayload.scopes
FROM `<PROJECT_ID>.alek_memory_dev.run_googleapis_com_stdout`
WHERE jsonPayload.event = 'memory.sample' AND CAST(jsonPayload.usage_pct AS FLOAT64) >= 85
ORDER BY timestamp DESC LIMIT 50
```

How long memory stayed above a level, per process. The query hardcodes each sample's sleep interval: 1 s at or above
75% usage (`PRESSURE_SAMPLE_AT_PCT`), otherwise 15 s (`BASE_SAMPLE_INTERVAL_S`). Change the 15 if a process ran with
`MEMORY_SAMPLE_INTERVAL_S` (`memory.boot` carries `interval_s`). A CPU-throttled sampler stalls, so the result is a
lower bound:

```sql
SELECT jsonPayload.svc AS svc, jsonPayload.boot AS boot,
       SUM(IF(CAST(jsonPayload.usage_pct AS FLOAT64) >= 75, 1, 15)) / 60 AS minutes_over_500mb
FROM `<PROJECT_ID>.alek_memory_dev.run_googleapis_com_stdout`
WHERE jsonPayload.event = 'memory.sample' AND CAST(jsonPayload.usage_mb AS FLOAT64) > 500
GROUP BY svc, boot ORDER BY minutes_over_500mb DESC
```

Heaviest work units by memory growth, among units that overlapped no other scope (`concurrent = 1`). This keeps
leaf scopes (agent executions without nested scopes, subprocesses) and drops most chat turns and worker tasks, which
nest others; for those read the samples instead:

```sql
SELECT jsonPayload.kind AS kind, jsonPayload.name AS name, COUNT(*) AS n,
       AVG(CAST(jsonPayload.delta_mb AS FLOAT64)) AS avg_delta_mb, MAX(CAST(jsonPayload.dur_s AS FLOAT64)) AS max_s
FROM `<PROJECT_ID>.alek_memory_dev.run_googleapis_com_stdout`
WHERE jsonPayload.event = 'memory.scope' AND CAST(jsonPayload.concurrent AS INT64) = 1
GROUP BY kind, name ORDER BY avg_delta_mb DESC
```
