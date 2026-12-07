"""LlmRanker: the ranker port on any `LLMPort`, the fallback engine for the Decisions API.

The engine reads the shared input (`domain/ranking_texts.render_ranking_input`) as the user message and the answer
instruction (`answer_instruction`) as the system text, and answers one number per item as strict JSON. Each number is
read as a position on the table's grades (`point_judgement`). Only `GRADE_EACH` tables are asked of this engine; any
other decision kind is refused before any call. Every failure (the call, a malformed answer, a result the port's
contract refuses) is `RankingUnavailable`, with no retry: the caller's deadline bounds the fallback.

Per call: the usage goes to the ledger in scope, one `prompt_content` row records the request and the response, and
one `llm.call` span carries the timing. None of them can fail the call. The input text is never logged.

Public interface:
    LlmRanker(llm, *, tier, thinking, max_tokens, timeout_s, provider, prompt_content_store=None)
        .rank(user_id, account_id, request) -> RankingResult
"""
from __future__ import annotations

import asyncio
import json
import math
import time
from typing import Any, Mapping, Optional

from ..domain.billing import current_ledger
from ..domain.exceptions import LLMError, RankingUnavailable
from ..domain.llm import LLMRequest, LLMResponse, Message, MessagePart
from ..domain.ranking import Decision, Judgement, RankingRequest, RankingResult, check_result
from ..domain.ranking_points import point_judgement
from ..domain.ranking_texts import answer_instruction, render_ranking_input
from ..domain.user import PerformanceTier
from ..ports.llm_port import LLMPort
from ..ports.prompt_content_store import PromptContentStore
from ..ports.ranker_port import RankerPort
from ..utils.logger import logger
from ..utils.telemetry import get_tracer

_AGENT = "chain_ranker"


class LlmRanker(RankerPort):

    def __init__(self, llm: LLMPort, *, tier: PerformanceTier, thinking: Optional[str], max_tokens: int,
                 timeout_s: float, provider: str,
                 prompt_content_store: Optional[PromptContentStore] = None) -> None:
        """`llm` answers on `llm.get_model_for_tier(tier)` (resolved once, here); `provider` labels the
        prompt_content row and the span (composition's word, never compared)."""
        self._llm = llm
        self._model = llm.get_model_for_tier(tier)
        self._thinking = thinking
        self._max_tokens = max_tokens
        self._timeout_s = timeout_s
        self._provider = provider
        self._store = prompt_content_store

    async def rank(self, user_id: str, account_id: str, request: RankingRequest) -> RankingResult:
        ids = _wire_ids(request)
        count = len(ids)
        llm_request = LLMRequest(
            model_name=self._model, system_instruction=answer_instruction(request, ids),
            messages=[Message(role="user", parts=[MessagePart(text=render_ranking_input(request))])],
            response_mime_type="application/json", response_schema=_schema(list(ids.values())),
            thinking=self._thinking, max_tokens=self._max_tokens, timeout=math.ceil(self._timeout_s))
        started = time.perf_counter()
        start_ns = time.time_ns()
        try:
            response = await asyncio.wait_for(self._llm.generate_content(request=llm_request),
                                              timeout=self._timeout_s)
        except Exception as e:  # every cause of a failed call is one outcome for the caller
            latency_ms = (time.perf_counter() - started) * 1000
            self._emit_span(start_ns, latency_ms, count, None, type(e).__name__)
            _log_failure(user_id, e)
            raise RankingUnavailable(f"the fallback ranking call failed: {_describe(e)}") from e
        latency_ms = (time.perf_counter() - started) * 1000
        usage = response.usage_metadata
        _bill(self._model, usage)
        try:
            result = _result(request, ids, response.text)
        except RankingUnavailable as e:
            self._emit_span(start_ns, latency_ms, count, usage, type(e).__name__)
            logger.warning(f"[ChainRanker] fallback answer refused for user {user_id[:8]}: {e}")
            raise
        self._emit_span(start_ns, latency_ms, count, usage, None)
        await self._record(account_id, llm_request, response, latency_ms)
        return result

    async def _record(self, account_id: str, llm_request: LLMRequest, response: LLMResponse,
                      latency_ms: float) -> None:
        """One `prompt_content` row for the call. Best-effort."""
        if self._store is None:
            return
        try:
            await self._store.record_turn(
                request=llm_request, response=response, agent_id=_AGENT, agent_type=_AGENT,
                account_id=account_id or None, turn=0, latency_ms=latency_ms, provider=self._provider)
        except Exception as e:  # recording must never break the ranking
            logger.warning(f"[ChainRanker] prompt_content row skipped: {type(e).__name__}")

    def _emit_span(self, start_ns: int, latency_ms: float, questions: int, usage: Any, error: Optional[str]) -> None:
        """One `llm.call` span per call, success or failure (the attributes of `BaseAgent`'s span). Best-effort."""
        try:
            span = get_tracer().start_span("llm.call", start_time=start_ns)
            try:
                span.set_attribute("llm.model", self._model)
                span.set_attribute("llm.agent_type", _AGENT)
                span.set_attribute("llm.turn", 0)
                span.set_attribute("llm.latency_ms", latency_ms)
                span.set_attribute("llm.provider", self._provider)
                span.set_attribute("ranker.questions", questions)
                if usage is not None:
                    span.set_attribute("llm.tokens.prompt", usage.prompt_tokens)
                    span.set_attribute("llm.tokens.completion", usage.completion_tokens)
                    span.set_attribute("llm.tokens.total", usage.total_tokens)
                    span.set_attribute("llm.tokens.cache_read", usage.cache_read_tokens)
                if error is not None:
                    span.set_attribute("ranker.error", error)
            finally:
                span.end()
        except Exception as e:  # tracing must never break the ranking
            logger.debug(f"llm.call span emission skipped: {e}")


def _wire_ids(request: RankingRequest) -> dict[tuple[str, str], str]:
    """(table key, item key) -> wire id `t{t}_i{i}`. Refuses what this engine cannot ask, before any call."""
    ids: dict[tuple[str, str], str] = {}
    for t, table in enumerate(request.tables):
        if table.decision is not Decision.GRADE_EACH:
            raise RankingUnavailable(f"table {table.key!r} decides {table.decision.value}; the LLM ranker only "
                                     f"grades each item")
        for i, item in enumerate(table.items):
            ids[(table.key, item.key)] = f"t{t}_i{i}"
    return ids


def _schema(wire_ids: list[str]) -> dict[str, Any]:
    """Strict: every id required, nothing else allowed. No bounds (the Claude grammar drops them); the clamp is code."""
    return {
        "type": "object",
        "properties": {"scores": {
            "type": "object",
            "properties": {wire_id: {"type": "number"} for wire_id in wire_ids},
            "required": list(wire_ids),
            "additionalProperties": False,
        }},
        "required": ["scores"],
        "additionalProperties": False,
    }


def _result(request: RankingRequest, ids: Mapping[tuple[str, str], str], text: str) -> RankingResult:
    try:
        answer = json.loads(text)
    except (TypeError, ValueError) as e:
        raise RankingUnavailable(f"the answer is not JSON ({type(e).__name__})") from e
    scores = answer.get("scores") if isinstance(answer, dict) else None
    if not isinstance(scores, dict):
        raise RankingUnavailable("the answer has no `scores` object")
    expected = set(ids.values())
    missing = sorted(expected - set(scores))
    if missing:
        raise RankingUnavailable(f"no score for {missing[0]}")
    extra = sorted(set(scores) - expected)
    if extra:
        raise RankingUnavailable(f"a score for unknown id {extra[0]}")
    judgements: dict[str, dict[str, Judgement]] = {table.key: {} for table in request.tables}
    for table in request.tables:
        for item in table.items:
            wire_id = ids[(table.key, item.key)]
            value = scores[wire_id]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise RankingUnavailable(f"the score for {wire_id} is not a finite number")
            judgements[table.key][item.key] = point_judgement(value, table.outcome_count)
    result = RankingResult.of(judgements)
    check_result(request, result)
    return result


def _bill(model: str, usage: Any) -> None:
    """Meter the usage on the ledger in scope; a gap (no usage, no ledger) is a warning."""
    if usage is None:
        logger.warning("[ChainRanker] fallback response carried no usage; tokens unbilled")
        return
    ledger = current_ledger()
    if ledger is None:
        logger.warning("[ChainRanker] no billing scope; fallback tokens unbilled")
        return
    ledger.add(model=model, prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens,
               cache_read_tokens=usage.cache_read_tokens, cache_creation_tokens=usage.cache_creation_tokens,
               cache_creation_1h_tokens=usage.cache_creation_1h_tokens)


def _log_failure(user_id: str, error: BaseException) -> None:
    """One line per failed call: a provider error or a timeout is an outage (warning); anything else is a defect of
    ours (error with traceback). Never the input."""
    who = user_id[:8]
    if isinstance(error, (LLMError, asyncio.TimeoutError)):
        logger.warning(f"[ChainRanker] fallback call failed for user {who}: {_describe(error)}")
    else:
        logger.error(f"[ChainRanker] fallback call failed for user {who} on our side: {_describe(error)}",
                     exc_info=error)


def _describe(error: BaseException) -> str:
    """The cause of a failed call: class and HTTP status when present. Never the input."""
    status = getattr(error, "http_status", None)
    return type(error).__name__ + (f", HTTP {status}" if isinstance(status, int) else "")
