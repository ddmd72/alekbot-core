# Utils — traps

- **Temp-file names are bounded in bytes, not characters** (`safe_temp_suffix()` in `file_conversion.py`): NAME_MAX is
  255 bytes and a Cyrillic character costs 2 (`docs/05_building_blocks/file_storage/README.md` § Invariants and traps).
- **Logfire's scrubbing never reaches `gen_ai.*.messages`**, so file bytes in an LLM call would be exported. With
  `LOGFIRE_CAPTURE_CONTENT=true` Logfire's own exporter is off (`send_to_logfire=False`) and `_init_logfire` sends spans
  through `RedactingExporter` (`logfire_redacting_exporter.py`), which replaces file parts with `file_omitted`; it wraps
  every exporter (Cloud Trace included). A span processor cannot do this (attributes are read-only at `on_end`). The
  document reader's provider calls also run under `sdk_spans_suppressed()`.
- **Two classes are named `CircuitBreaker`:** `utils/circuit_breaker.py` guards the Slack and Telegram webhook adapters
  and never an agent; the agent breaker is `BaseAgent`'s own class in `agents/base_agent.py`. Import by path.
- **`memory_scope` is a no-op until the telemetry service installs its hooks** (tests, local runs,
  `MEMORY_TELEMETRY=off`), and it passes the body's exceptions through unchanged; nothing in it catches the hooks, so a
  hook must never raise into the measured work.
- **`document_hardening.py` imports no logger or telemetry:** the drive extraction child process imports it and must
  start in milliseconds.
- **There are two request-context stores:** `logging_context` (`set_log_context`, read by log lines) and `telemetry`
  (`set_request_context`, read by spans and the prompt-content row), each with its own `ContextVar`s. Setting one
  leaves the other stream without the id; a code path that needs both sets both.
- **Third-party loggers are held at WARNING** (`quiet_third_party_loggers`): `httpx`/`httpcore` INFO lines carry the
  Telegram bot token in the URL. A new HTTP client library joins that list before its first deploy.
- **`OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` takes `NO_CONTENT`, `SPAN_ONLY`, `EVENT_ONLY` or
  `SPAN_AND_EVENT`, not a boolean** (`telemetry.py`): any other value falls back to `NO_CONTENT` with a warning and the
  Logfire panels stay empty.
- **`extra={...}` fields never reach Cloud Logging** except `extra={"json_fields": {...}}` (stored as `jsonPayload`); a
  message-only line is stored as `textPayload`. Put what you will grep for in the message text.
