"""GeminiDecisionRankerAdapter: the ranker port on the Gemini Decisions API (`gemini-decision-1`).

The engine reads one shared input (`domain/ranking_texts.render_ranking_input`) and answers one `score` question per
item: the table's judgement of the item, graded on the table's grades. The API answers with a distribution over the
grade levels, which is exactly a `Judgement`. Only `GRADE_EACH` tables are asked of this engine; any other decision
kind is refused before the network (`RankingUnavailable`), as is a request over the API's limits. Every failure of the
call becomes `RankingUnavailable` (the pilot then places nothing); there is no retry here, the SDK's own
retries included.

Per call: the input tokens go to the ledger in scope, one `prompt_content` row records the exact wire input and the
answers (the calibration data), and one `llm.call` span carries the timing. None of them can fail the call. The input
text itself is never logged.

Public interface:
    GeminiDecisionRankerAdapter(api_key, *, prompt_content_store=None, timeout_s=10.0, client=None,
                                agent_type="chain_ranker", log_label="ChainRanker")
        .rank(user_id, account_id, request) -> RankingResult
        .warm() -> None
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Mapping, Optional

import httpx
from google import genai
from google.genai import types as genai_types

from ..domain.billing import current_ledger
from ..domain.exceptions import RankingUnavailable
from ..domain.llm import LLMRequest, LLMResponse, Message, MessagePart, UsageMetadata
from ..domain.ranking import (
    Decision,
    Judgement,
    RankingItem,
    RankingRequest,
    RankingResult,
    RankingTable,
    check_result,
)
from ..domain.ranking_texts import item_question, render_ranking_input
from ..ports.prompt_content_store import PromptContentStore
from ..ports.ranker_port import RankerPort
from ..utils.genai_sdk_compat import GENAI_API_VERSION, NETWORK_ERRORS, TIMEOUT_ERRORS
from ..utils.logger import logger
from ..utils.telemetry import get_tracer

_MODEL = "gemini-decision-1"
_PROVIDER = "gemini"
_AGENT = "chain_ranker"
# The prefix of the chain ranking's log lines; an alert or a grep may match it, so the default never changes.
_LOG_LABEL = "ChainRanker"
# The API's limits: questions per request, levels per score question.
_MAX_QUESTIONS = 1000
_MAX_GRADES = 255
_USAGE_LOG_INTERVAL_S = 60.0
# The warm-up call: one item, two grades, no text of anyone's.
_WARM_INPUT = "WARM-UP\nOne item, graded to open the connection."
_WARM_QUESTIONS = {"w0": {"type": "score", "instructions": 'Does this item fit "W001".', "criteria": ["no", "yes"]}}


class _NoUsageLog:
    """Lets one warning through at most once per interval (a hot path must not flood the log)."""

    def __init__(self) -> None:
        self._last: Optional[float] = None

    def due(self) -> bool:
        now = time.monotonic()
        if self._last is None or now - self._last >= _USAGE_LOG_INTERVAL_S:
            self._last = now
            return True
        return False


_NO_USAGE_WARNING = _NoUsageLog()
_NO_LEDGER_WARNING = _NoUsageLog()


class GeminiDecisionRankerAdapter(RankerPort):

    def __init__(self, api_key: str, *, prompt_content_store: Optional[PromptContentStore] = None,
                 timeout_s: float = 10.0, client: Any = None, agent_type: str = _AGENT,
                 log_label: str = _LOG_LABEL) -> None:
        """`client` is for tests only: a stand-in for the `genai.Client` the key would build. `agent_type` names the
        caller on the `prompt_content` row and the `llm.call` span (the chain ranking by default; the memory search
        ranking passes its own), so the two callers' calls and latencies stay apart. `log_label` is the prefix of
        every log line of this instance (the chain ranking's by default), so each caller's lines and alerts stay
        apart."""
        if client is None:
            if not api_key:
                raise ValueError("GEMINI_API_KEY is required for GeminiDecisionRankerAdapter")
            client = genai.Client(api_key=api_key,
                                  http_options=genai_types.HttpOptions(
                                      api_version=GENAI_API_VERSION,
                                      # one attempt: the SDK would otherwise retry 408/429/5xx with backoff, past the timeout
                                      retry_options=genai_types.HttpRetryOptions(attempts=1)))
        self._client = client
        self._store = prompt_content_store
        self._timeout_s = timeout_s
        self._agent = agent_type
        self._label = log_label

    async def warm(self) -> None:
        """One minimal Decisions call (one item, two grades), so a new instance's cold first call (seconds) is paid
        here, at start, not inside a search. Nothing is billed or recorded; any failure is one WARNING, never raised."""
        started = time.perf_counter()
        try:
            await asyncio.wait_for(
                self._client.aio.decisions.create(model=_MODEL, input=_WARM_INPUT, questions=_WARM_QUESTIONS),
                timeout=self._timeout_s)
        except Exception as e:  # a failed warm-up costs only the first ranking its cold start
            logger.warning(f"[{self._label}] warm-up call failed ({self._agent}): {_describe(e)}")
            return
        logger.info(f"[{self._label}] warm-up done ({self._agent}) ms={int((time.perf_counter() - started) * 1000)}")

    async def rank(self, user_id: str, account_id: str, request: RankingRequest) -> RankingResult:
        questions = _questions(request)
        rendered = render_ranking_input(request)
        wire_questions = {wire_id: question for wire_id, (_, _, question) in questions.items()}
        started = time.perf_counter()
        start_ns = time.time_ns()
        try:
            response = await asyncio.wait_for(
                self._client.aio.decisions.create(model=_MODEL, input=rendered, questions=wire_questions),
                timeout=self._timeout_s)
        except Exception as e:  # every cause of a failed call is one outcome for the caller
            latency_ms = (time.perf_counter() - started) * 1000
            reason = _describe(e)
            _emit_span(start_ns, latency_ms, len(questions), None, type(e).__name__, self._agent)
            _log_failure(user_id, reason, e, self._label)
            raise RankingUnavailable(f"the Decisions API call failed: {reason}") from e
        latency_ms = (time.perf_counter() - started) * 1000
        tokens = _input_tokens(response)
        _bill(tokens, self._label)
        try:
            result, scores = _result(request, questions, response)
        except RankingUnavailable as e:
            _emit_span(start_ns, latency_ms, len(questions), tokens, type(e).__name__, self._agent)
            logger.warning(f"[{self._label}] decisions answer refused for user {user_id[:8]}: {e}")
            raise
        _emit_span(start_ns, latency_ms, len(questions), tokens, None, self._agent)
        await self._record(account_id, request, rendered, questions, result, scores, tokens, latency_ms)
        return result

    async def _record(self, account_id: str, request: RankingRequest, rendered: str,
                      questions: Mapping[str, tuple[RankingTable, RankingItem, dict[str, Any]]],
                      result: RankingResult, scores: Mapping[str, float], tokens: Optional[int],
                      latency_ms: float) -> None:
        """One `prompt_content` row for the call (the exact wire input and the answers). Best-effort."""
        if self._store is None:
            return
        try:
            lines = [f"{wire_id}: {question['instructions']}" for wire_id, (_, _, question) in questions.items()]
            criteria = "\n".join(f"criteria of {table.key}: {list(table.grades)}" for table in request.tables)
            text = f"{rendered}\n\nQUESTIONS\n" + "\n".join(lines) + f"\n{criteria}"
            answers = {
                wire_id: {"item": item.key, "score": scores[wire_id],
                          "probabilities": list(result.judgements[table.key][item.key].probabilities)}
                for wire_id, (table, item, _) in questions.items()
            }
            used = tokens or 0
            await self._store.record_turn(
                request=LLMRequest(model_name=_MODEL, messages=[Message(role="user", parts=[MessagePart(text=text)])]),
                response=LLMResponse(text=json.dumps(answers),
                                     usage_metadata=UsageMetadata(prompt_tokens=used, total_tokens=used)),
                agent_id=self._agent, agent_type=self._agent, account_id=account_id or None, turn=0,
                latency_ms=latency_ms, provider=_PROVIDER)
        except Exception as e:  # recording must never break the ranking
            logger.warning(f"[{self._label}] prompt_content row skipped: {type(e).__name__}")


def _questions(request: RankingRequest) -> dict[str, tuple[RankingTable, RankingItem, dict[str, Any]]]:
    """wire id -> (table, item, the API question). Refuses what this engine cannot ask, before any call."""
    total = sum(len(table.items) for table in request.tables)
    if total > _MAX_QUESTIONS:
        raise RankingUnavailable(f"{total} questions are over the Decisions API limit of {_MAX_QUESTIONS}")
    questions: dict[str, tuple[RankingTable, RankingItem, dict[str, Any]]] = {}
    for t, table in enumerate(request.tables):
        if table.decision is not Decision.GRADE_EACH:
            raise RankingUnavailable(f"table {table.key!r} decides {table.decision.value}; the Decisions API ranker "
                                     f"only grades each item")
        if len(table.grades) > _MAX_GRADES:
            raise RankingUnavailable(f"table {table.key!r} has {len(table.grades)} grades, over the limit of {_MAX_GRADES}")
        for i, item in enumerate(table.items):
            questions[f"t{t}_i{i}"] = (table, item, {
                "type": "score", "instructions": item_question(table, item), "criteria": list(table.grades)})
    return questions


def _result(request: RankingRequest, questions: Mapping[str, tuple[RankingTable, RankingItem, dict[str, Any]]],
            response: Any) -> tuple[RankingResult, dict[str, float]]:
    answers = getattr(response, "answers", None)
    if answers is not None and not isinstance(answers, Mapping):
        raise RankingUnavailable("the Decisions API answers are not a mapping")
    if not answers:
        raise RankingUnavailable("the Decisions API returned no answers"
                                 + (" (input refused by its filters)" if getattr(response, "prompt_feedback", None) else ""))
    judgements: dict[str, dict[str, Judgement]] = {table.key: {} for table in request.tables}
    scores: dict[str, float] = {}
    for wire_id, (table, item, _) in questions.items():
        answer = answers.get(wire_id)
        if answer is None:
            raise RankingUnavailable(f"no answer for question {wire_id}")
        if getattr(answer, "type", None) != "score":
            raise RankingUnavailable(f"question {wire_id} was answered as {getattr(answer, 'type', None)!r}, not score")
        try:
            probabilities = answer.probabilities
            if not isinstance(probabilities, Mapping):
                raise TypeError("probabilities is not a mapping")
            judgement = Judgement(
                tuple(float(probabilities.get(str(level), 0.0)) for level in range(len(table.grades))))
            score = float(answer.score)
        except (AttributeError, TypeError, ValueError) as e:
            raise RankingUnavailable(f"question {wire_id} has a malformed answer: {type(e).__name__}") from e
        judgements[table.key][item.key] = judgement
        scores[wire_id] = score
    result = RankingResult.of(judgements)
    check_result(request, result)
    return result, scores


def _input_tokens(response: Any) -> Optional[int]:
    tokens = getattr(getattr(response, "usage", None), "total_input_tokens", None)
    if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0:
        return tokens
    return None


def _bill(tokens: Optional[int], label: str) -> None:
    """Meter the input tokens on the ledger in scope; a gap (no usage, no ledger) is a rate-limited warning."""
    if tokens is None:
        if _NO_USAGE_WARNING.due():
            logger.warning(f"[{label}] response carried no usage; tokens unbilled")
        return
    ledger = current_ledger()
    if ledger is None:
        if _NO_LEDGER_WARNING.due():
            logger.warning(f"[{label}] no billing scope; {tokens} input tokens unbilled")
        return
    ledger.add(_MODEL, prompt_tokens=tokens)


def _log_failure(user_id: str, reason: str, error: BaseException, label: str) -> None:
    """One line per failed call. An API error, a timeout or a transport error is an outage and a warning; anything
    else is a defect of ours inside the call (a malformed question) and is logged as an error with its traceback. A
    timeout drops the response, so the call may have been charged while nothing is billed."""
    who = user_id[:8]
    if isinstance(error, (asyncio.TimeoutError, *TIMEOUT_ERRORS)):
        logger.warning(f"[{label}] decisions call timed out for user {who}: {reason}; the call may have been "
                       f"charged but was not billed (the response is dropped)")
    elif isinstance(getattr(error, "status_code", None), int) or isinstance(error, (httpx.HTTPError, OSError, *TIMEOUT_ERRORS, *NETWORK_ERRORS)):
        logger.warning(f"[{label}] decisions call failed for user {who}: {reason}")
    else:
        logger.error(f"[{label}] decisions call failed for user {who} on our side: {reason}", exc_info=error)


def _describe(error: BaseException) -> str:
    """The cause of a failed call: class, HTTP status and the API's `error.code` when present. Never the input."""
    parts = [type(error).__name__]
    status = getattr(error, "status_code", None)
    if isinstance(status, int):
        parts.append(f"HTTP {status}")
    body = getattr(error, "body", None)
    if isinstance(body, str):
        try:
            code = json.loads(body).get("error", {}).get("code")
        except (ValueError, AttributeError):
            code = None
        if code is not None:
            parts.append(f"code {code}")
    return ", ".join(parts)


def _emit_span(start_ns: int, latency_ms: float, questions: int, tokens: Optional[int], error: Optional[str],
               agent: str = _AGENT) -> None:
    """One `llm.call` span per call, success or failure (the attributes of `BaseAgent`'s span). Best-effort."""
    try:
        span = get_tracer().start_span("llm.call", start_time=start_ns)
        try:
            span.set_attribute("llm.model", _MODEL)
            span.set_attribute("llm.agent_type", agent)
            span.set_attribute("llm.turn", 0)
            span.set_attribute("llm.latency_ms", latency_ms)
            span.set_attribute("llm.provider", _PROVIDER)
            span.set_attribute("ranker.questions", questions)
            if tokens is not None:
                span.set_attribute("llm.tokens.prompt", tokens)
                span.set_attribute("llm.tokens.total", tokens)
            if error is not None:
                span.set_attribute("ranker.error", error)
        finally:
            span.end()
    except Exception as e:  # tracing must never break the ranking
        logger.debug(f"llm.call span emission skipped: {e}")
