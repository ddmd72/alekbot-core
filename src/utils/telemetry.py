import contextlib
import logging
import os
import time
from contextvars import ContextVar
from typing import Dict, Iterator, Optional, Any
from opentelemetry import trace, context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
from opentelemetry.propagate import inject, extract
from opentelemetry.trace import Status, StatusCode

from .logfire_redacting_exporter import RedactingExporter

_TRACE_ID_CTX: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)
_SESSION_ID_CTX: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
_EVENT_ID_CTX: ContextVar[Optional[str]] = ContextVar("event_id", default=None)
_USER_ID_CTX: ContextVar[Optional[str]] = ContextVar("user_id", default=None)

_tracer = None


def _resolve_backend() -> str:
    """Pick the tracing backend. Explicit TRACING_BACKEND wins; else legacy default.

    Returns one of: ``cloud_trace`` | ``logfire`` | ``both`` | ``none``.
    Legacy default (unset) preserves prior behavior: Cloud Trace in production,
    nothing locally — so no environment starts exporting without opting in.
    """
    backend = os.getenv("TRACING_BACKEND", "").lower().strip()
    if backend:
        return backend
    return "cloud_trace" if os.getenv("APP_ENV", "development").lower() == "production" else "none"


def _make_cloud_trace_processor(redact_files: bool = False):
    """Build a BatchSpanProcessor → Cloud Trace, or None on failure (e.g. no auth).

    `redact_files` wraps the exporter so file parts of LLM spans never reach Cloud Trace.
    """
    try:
        exporter = CloudTraceSpanExporter()
        return BatchSpanProcessor(RedactingExporter(exporter) if redact_files else exporter)
    except Exception as e:
        print(f"⚠️ Failed to initialize Cloud Trace exporter: {e}")
        return None


def _content_capture_enabled() -> bool:
    """Whether prompt/response text is attached to Logfire spans.

    Kill switch for the all-or-nothing content capture: flipping the env var
    reverts to metadata-only tracing without a code deploy.
    """
    return os.getenv("LOGFIRE_CAPTURE_CONTENT", "false").lower() == "true"


def sdk_spans_suppressed():
    """Context manager: provider-SDK spans started inside it are not created (no file bytes in a span).

    A span our own code emits after the block still exports. A no-op when logfire is not importable.
    """
    try:
        import logfire
    except ImportError:
        return contextlib.nullcontext()
    return logfire.suppress_instrumentation()


def _logfire_redacting_processor(token: str):
    """A BatchSpanProcessor → Logfire's intake, behind the redacting exporter. Mirrors how logfire builds its own."""
    from urllib.parse import urljoin

    from logfire._internal.config import get_base_url_from_token
    from opentelemetry.exporter.otlp.proto.http import Compression
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    import logfire as _logfire

    exporter = OTLPSpanExporter(
        endpoint=urljoin(get_base_url_from_token(token), "/v1/traces"),
        headers={"User-Agent": f"logfire/{_logfire.VERSION}", "Authorization": token},
        compression=Compression.Gzip,
    )
    return BatchSpanProcessor(RedactingExporter(exporter, drop_pending=True))


GENAI_SPANS_OFF_WARNING = "Gemini SDK spans off: instrumentation supports google-genai <3; re-enable when it does"


def google_genai_instrumentation_decision(version: Optional[str]) -> bool:
    """Whether to drive the vendor Gemini instrumentor for the installed google-genai `version`.

    `opentelemetry-instrumentation-google-genai` declares support for google-genai <3: on 3.x its `instrument()` logs an
    ERROR and patches nothing, and bypassing its dependency check would patch an SDK it was not written for. So the
    decision is explicit, from the major version; an unreadable version (None) keeps the old behaviour (instrument).
    """
    if version is None:
        return True
    try:
        return int(version.split(".", 1)[0]) < 3
    except ValueError:
        return True


def _installed_google_genai_version() -> Optional[str]:
    from importlib import metadata

    try:
        return metadata.version("google-genai")
    except metadata.PackageNotFoundError:
        return None


def _instrument_llm_sdks(logfire) -> None:
    """Attach Logfire's LLM instrumentation to the provider SDKs.

    Instruments the SDK *classes* (no client argument), so this is independent
    of when ServiceContainer builds its adapter singletons. ``version='latest'``
    emits OTel GenAI semantic-convention attributes (gen_ai.input.messages /
    gen_ai.output.messages / gen_ai.system_instructions) — the LLM panels and
    the conversation view are driven by those, not by our custom ``llm.*`` ones.

    One instrumentation failure (SDK absent, upstream API change) must not take
    the process down: tracing is diagnostic, never load-bearing.

    **Gemini goes through the VENDOR instrumentor, not logfire's wrapper.**
    `logfire.instrument_google_genai()` installs a shim whose `SpanEventLogger.emit`
    asserts `isinstance(record.body, dict)` — it still expects the old per-message
    GenAI events (`gen_ai.choice`, `gen_ai.*.message`), while
    opentelemetry-util-genai 1.0b0 emits ONE consolidated
    `gen_ai.client.inference.operation.details`. The assert fails on every call.
    `@handle_internal_errors` swallows it, so calls keep working — the symptom is
    silently missing telemetry plus an internal-error line per call, not an outage.
    Driving `GoogleGenAiSdkInstrumentor` directly skips that shim, and the standard
    OTel GenAI attributes it writes (`gen_ai.input.messages` /
    `gen_ai.output.messages`) are exactly what the Logfire LLM panels read.
    Verified live 2026-08-15: full prompt and response land on the span.
    See decisions/gemini_logfire_instrumentation.md.
    """
    # NOT a boolean. Valid values are NO_CONTENT / SPAN_ONLY / EVENT_ONLY /
    # SPAN_AND_EVENT; anything else (this said "true" until 2026-08-15) is rejected
    # with a warning and falls back to NO_CONTENT — which is why the content was
    # empty even once the packages could co-install. SPAN_ONLY over SPAN_AND_EVENT:
    # both put identical content on the span, the event adds a log record with a
    # null body. Read at instrumentation time, so it must be set before the loop.
    os.environ.setdefault("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "SPAN_ONLY")

    def _instrument_google_genai() -> None:
        if not google_genai_instrumentation_decision(_installed_google_genai_version()):
            logging.getLogger(__name__).warning(GENAI_SPANS_OFF_WARNING)
            return
        from opentelemetry.instrumentation.google_genai import GoogleGenAiSdkInstrumentor

        GoogleGenAiSdkInstrumentor().instrument()

    # openai covers Grok too — GrokAdapter drives the same AsyncOpenAI client.
    for label, instrument in (
        ("anthropic", lambda: logfire.instrument_anthropic(version="latest")),
        ("openai", lambda: logfire.instrument_openai(version="latest")),
        ("google_genai", _instrument_google_genai),
    ):
        try:
            instrument()
        except Exception as e:
            print(f"⚠️ Logfire {label} instrumentation unavailable: {e}")


def _init_logfire(service_name: str, also_cloud_trace: bool) -> bool:
    """Configure Logfire as the global OTel provider. Returns False to fall back.

    logfire.configure() replaces the global tracer provider, so the existing
    get_tracer()/start_span() route through Logfire with no call-site changes.
    For ``both``, Cloud Trace is attached as an additional span processor on the
    same provider — every span fans out to both backends.
    """
    token = os.getenv("LOGFIRE_TOKEN", "")
    if not token:
        print("⚠️ TRACING_BACKEND requests Logfire but LOGFIRE_TOKEN is unset — skipping.")
        return False
    try:
        import logfire
    except ImportError:
        print("⚠️ logfire not installed — skipping Logfire backend.")
        return False

    capture = _content_capture_enabled()
    extra = []
    redacted_intake = False
    if capture:
        # File contents must never leave the process in a span: Logfire's own exporter is replaced by ours, wrapped
        # in the redacting exporter (a span processor cannot edit attributes). Fail closed: when ours cannot be
        # built, content capture is switched off rather than sent unredacted.
        try:
            extra.append(_logfire_redacting_processor(token))
            redacted_intake = True
        except Exception as e:
            print(f"⚠️ Redacting Logfire exporter unavailable, content capture off: {e}")
            capture = False
    if also_cloud_trace:
        processor = _make_cloud_trace_processor(redact_files=True) if capture else _make_cloud_trace_processor()
        if processor is not None:
            extra.append(processor)

    logfire.configure(
        token=token,
        service_name=service_name,
        service_version=os.getenv("SERVICE_VERSION", "unknown"),
        environment=os.getenv("APP_ENV", "development"),
        console=False,
        send_to_logfire=not redacted_intake,
        additional_span_processors=extra or None,
    )

    if capture:
        _instrument_llm_sdks(logfire)

    return True


def init_telemetry(service_name: str = "alek-core") -> None:
    """Initialize OpenTelemetry with the configured tracing backend(s)."""
    global _tracer

    backend = _resolve_backend()

    # Logfire owns the global provider (and optionally fans out to Cloud Trace).
    if backend in ("logfire", "both"):
        if _init_logfire(service_name, also_cloud_trace=(backend == "both")):
            _tracer = trace.get_tracer(service_name)
            return
        # Logfire requested but unavailable — degrade to Cloud Trace on our own provider.
        backend = "cloud_trace"

    resource = Resource.create({
        "service.name": service_name,
        "service.version": os.getenv("SERVICE_VERSION", "unknown")
    })
    provider = TracerProvider(resource=resource)
    if backend in ("cloud_trace", "both"):
        processor = _make_cloud_trace_processor()
        if processor is not None:
            provider.add_span_processor(processor)

    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(service_name)


def get_tracer():
    return _tracer or trace.get_tracer("alek-core")


def set_request_context(
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
    event_id: Optional[str] = None,
    user_id: Optional[str] = None
) -> None:
    if trace_id:
        _TRACE_ID_CTX.set(trace_id)
    if session_id:
        _SESSION_ID_CTX.set(session_id)
    if event_id:
        _EVENT_ID_CTX.set(event_id)
    if user_id:
        _USER_ID_CTX.set(user_id)


@contextlib.contextmanager
def request_user_scope(user_id: Optional[str]) -> Iterator[None]:
    """`user_id` as the request context's user for the block, the previous one restored after.

    For a unit of work done for one user inside a request that names none (an email indexing page on `/worker`, an
    agent execution started from a Cloud Task): what reads the request context in the block (the prompt-content
    row's `user_id`) sees that user. A falsy `user_id` changes nothing: the current user stays, it is never reset to
    None. Concurrent blocks (`asyncio.gather`) each run in their own context copy and see their own user.
    """
    if not user_id:
        yield
        return
    token = _USER_ID_CTX.set(user_id)
    try:
        yield
    finally:
        _USER_ID_CTX.reset(token)


def get_request_context() -> Dict[str, Optional[str]]:
    return {
        "trace_id": _TRACE_ID_CTX.get(),
        "session_id": _SESSION_ID_CTX.get(),
        "event_id": _EVENT_ID_CTX.get(),
        "user_id": _USER_ID_CTX.get()
    }


def _format_trace_id(trace_id_int: int) -> str:
    return f"tr_{trace_id_int:032x}"


def _format_span_id(span_id_int: int) -> str:
    return f"sp_{span_id_int:016x}"


def get_trace_ids() -> Dict[str, Optional[str]]:
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx and ctx.is_valid:
        return {
            "trace_id": _format_trace_id(ctx.trace_id),
            "span_id": _format_span_id(ctx.span_id)
        }
    return {"trace_id": _TRACE_ID_CTX.get(), "span_id": None}


_ALLOWED_ATTR_TYPES = (bool, str, bytes, int, float)


def _sanitize_attribute(value: Any):
    if value is None:
        return None
    if isinstance(value, _ALLOWED_ATTR_TYPES):
        return value
    if isinstance(value, (list, tuple)):
        cleaned = [item for item in (_sanitize_attribute(v) for v in value) if item is not None]
        return cleaned or None
    return str(value)


def start_span(name: str, attributes: Optional[Dict[str, Any]] = None, ctx: Optional[context.Context] = None):
    tracer = get_tracer()
    span_cm = tracer.start_as_current_span(name, context=ctx)
    if not attributes:
        return span_cm

    cleaned = {
        key: _sanitize_attribute(value)
        for key, value in attributes.items()
    }
    cleaned = {key: value for key, value in cleaned.items() if value is not None}
    if not cleaned:
        return span_cm

    class _SpanWrapper:
        def __enter__(self):
            span = span_cm.__enter__()
            for key, value in cleaned.items():
                span.set_attribute(key, value)
            return span

        def __exit__(self, exc_type, exc, tb):
            return span_cm.__exit__(exc_type, exc, tb)

    return _SpanWrapper()


def annotate_span(span: Any, attributes: Dict[str, Any]) -> None:
    """Add `attributes` to `span` (one `start_span` entered), sanitized as `start_span`'s own: the outcome of the work it
    measured, known only at its end. A value that sanitizes to None is left out."""
    for key, value in attributes.items():
        cleaned = _sanitize_attribute(value)
        if cleaned is not None:
            span.set_attribute(key, cleaned)


def mark_span_error(span: Any, description: str) -> None:
    """Give `span` (one `start_span` entered) the ERROR status with `description`: an outcome that ended in failure
    without raising, which the span would otherwise show as fine."""
    span.set_status(Status(StatusCode.ERROR, description))


def inject_trace_headers(headers: Dict[str, str]) -> None:
    inject(headers)


def extract_context(headers: Dict[str, str]) -> context.Context:
    return extract(headers)


def build_trace_id(event_id: Optional[str]) -> str:
    suffix = (event_id or str(int(time.time() * 1000)))[:12]
    return f"tr_{suffix}"
