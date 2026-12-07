"""LlmRanker over a scripted `LLMPort`: the request it builds, how a point answer becomes a judgement, every refusal and
failure, billing, the prompt_content row and the span."""
import asyncio
import json
import logging
from unittest.mock import MagicMock

import pytest

from src.domain.billing import calculate_cost, ledger_scope
from src.domain.exceptions import (
    LLMClientError, LLMRefusalError, LLMServerError, LLMTimeoutError, RankingUnavailable,
)
from src.domain.llm import LLMResponse, UsageMetadata
from src.domain.ranking import (
    ContextSection, Decision, RankingInput, RankingItem, RankingRequest, RankingTable, check_result,
)
from src.domain.ranking_texts import answer_instruction, render_ranking_input
from src.domain.user import PerformanceTier
from src.ports.prompt_content_store import PromptContentStore
from src.services import llm_ranker as mod
from src.services.llm_ranker import LlmRanker
from tests.support.scripted_llm import MODEL, ScriptedLLM

_GRADES = ("unrelated", "background", "applicable", "decisive")
_SHED = RankingItem("c0:plan", "Household → Garden shed (goal) · plan", "the owner talks about the shed")
_FELT = RankingItem("c0:felt", "Household → Garden shed (goal) · roofing felt", "ten square metres are ordered")
_USER = "user-12345678"


def _table(key="chains", items=(_SHED, _FELT), decision=Decision.GRADE_EACH):
    return RankingTable(key, "How well does this fit", decision,
                        _GRADES if decision is Decision.GRADE_EACH else (), items)


def _request(*tables):
    return RankingRequest((ContextSection("PURPOSE", "Rank what the owner is doing."),), (), "",
                          RankingInput("owner message", "Is the shed roof felt here yet?"), tables or (_table(),))


def _ids(request):
    return {(t.key, i.key): f"t{n}_i{m}" for n, t in enumerate(request.tables) for m, i in enumerate(t.items)}


def _answer(scores, usage=True):
    return LLMResponse(text=json.dumps({"scores": scores}),
                       usage_metadata=UsageMetadata(prompt_tokens=100, completion_tokens=20, total_tokens=120,
                                                    cache_read_tokens=5, cache_creation_tokens=7,
                                                    cache_creation_1h_tokens=3) if usage else None)


def _raw(text, usage=True):
    return LLMResponse(text=text, usage_metadata=UsageMetadata(prompt_tokens=100, completion_tokens=20,
                                                               total_tokens=120) if usage else None)


def _ranker(llm, store=None, timeout_s=12.0, **kw):
    return LlmRanker(llm, tier=PerformanceTier.ECO, thinking="low", max_tokens=8192, timeout_s=timeout_s,
                     provider="claude", prompt_content_store=store, **kw)


class _Store(PromptContentStore):
    def __init__(self, error=None):
        self.rows, self.error = [], error

    async def record_turn(self, **kwargs):
        if self.error:
            raise self.error
        self.rows.append(kwargs)

    async def record_dr_result(self, **kwargs):
        raise NotImplementedError


@pytest.fixture(autouse=True)
def spans(monkeypatch):
    made = []

    class _Span:
        def __init__(self):
            self.attributes, self.ended = {}, False
            made.append(self)

        def set_attribute(self, key, value):
            self.attributes[key] = value

        def end(self):
            self.ended = True

    tracer = MagicMock()
    tracer.start_span = lambda name, **kwargs: _Span()
    monkeypatch.setattr(mod, "get_tracer", lambda: tracer)
    return made


async def test_the_request_carries_the_model_the_answer_instruction_the_render_and_a_strict_schema():
    request = _request()
    llm = ScriptedLLM([_answer({"t0_i0": 3.0, "t0_i1": 0.0})])
    await _ranker(llm, timeout_s=2.5).rank(_USER, "acc", request)
    sent = llm.requests[0]
    assert sent.model_name == MODEL
    assert sent.thinking == "low" and sent.max_tokens == 8192 and sent.timeout == 3
    assert sent.system_instruction == answer_instruction(request, _ids(request))
    assert [m.parts[0].text for m in sent.messages] == [render_ranking_input(request)]
    assert not sent.tools
    assert sent.response_mime_type == "application/json"
    assert sent.response_schema == {
        "type": "object",
        "properties": {"scores": {"type": "object",
                                  "properties": {"t0_i0": {"type": "number"}, "t0_i1": {"type": "number"}},
                                  "required": ["t0_i0", "t0_i1"], "additionalProperties": False}},
        "required": ["scores"], "additionalProperties": False}


async def test_a_whole_second_of_timeout_is_passed_as_an_integer():
    llm = ScriptedLLM([_answer({"t0_i0": 3.0, "t0_i1": 0.0})])
    await _ranker(llm, timeout_s=12.0).rank(_USER, "acc", _request())
    assert llm.requests[0].timeout == 12


@pytest.mark.parametrize("value, expected", [
    (3.0, (0.0, 0.0, 0.0, 1.0)),
    (1.5, (0.0, 0.5, 0.5, 0.0)),
    (0.0, (1.0, 0.0, 0.0, 0.0)),
    (4.2, (0.0, 0.0, 0.0, 1.0)),
    (-1, (1.0, 0.0, 0.0, 0.0)),
])
async def test_a_point_becomes_a_judgement(value, expected):
    request = _request()
    result = await _ranker(ScriptedLLM([_answer({"t0_i0": value, "t0_i1": 0})])).rank(_USER, "acc", request)
    assert result.judgements["chains"]["c0:plan"].probabilities == pytest.approx(expected)
    check_result(request, result)


async def test_two_tables_are_keyed_by_their_own_ids():
    other = RankingItem("d0", "Household → Skoda Fabia", "the car is serviced")
    request = _request(_table(), _table("second", (other,)))
    llm = ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 2, "t1_i0": 1})])
    result = await _ranker(llm).rank(_USER, "acc", request)
    assert result.judgements["second"]["d0"].probabilities == pytest.approx((0.0, 1.0, 0.0, 0.0))
    assert result.judgements["chains"]["c0:felt"].probabilities == pytest.approx((0.0, 0.0, 1.0, 0.0))


_REFUSED = [
    "not json", "[1, 2]", '{"other": {}}', '{"scores": []}', "",
    json.dumps({"scores": {"t0_i0": 1}}),
    json.dumps({"scores": {"t0_i0": 1, "t0_i1": 1, "t0_i2": 1}}),
    json.dumps({"scores": {"t0_i0": "3", "t0_i1": 1}}),
    json.dumps({"scores": {"t0_i0": True, "t0_i1": 1}}),
    '{"scores": {"t0_i0": NaN, "t0_i1": 1}}',
    '{"scores": {"t0_i0": Infinity, "t0_i1": 1}}',
]


@pytest.mark.parametrize("text", _REFUSED)
async def test_a_malformed_answer_is_refused_billed_once_and_records_no_row(text, spans):
    store = _Store()
    with ledger_scope("acc") as ledger:
        with pytest.raises(RankingUnavailable):
            await _ranker(ScriptedLLM([_raw(text)]), store).rank(_USER, "acc", _request())
    assert ledger.by_model[MODEL].prompt_tokens == 100
    assert store.rows == []
    assert len(spans) == 1 and spans[0].ended and "ranker.error" in spans[0].attributes


@pytest.mark.parametrize("decision, items", [
    (Decision.YES_NO, (_SHED,)),
    (Decision.ONE_OF, (_SHED, _FELT)),
])
async def test_a_table_that_does_not_grade_each_item_is_refused_before_any_call(decision, items):
    llm = ScriptedLLM([])
    with pytest.raises(RankingUnavailable):
        await _ranker(llm).rank(_USER, "acc", _request(_table(decision=decision, items=items)))
    assert llm.requests == []


@pytest.mark.parametrize("error", [
    LLMTimeoutError("slow"), LLMServerError("down", http_status=500),
    LLMClientError("bad", http_status=400), LLMRefusalError("declined"), RuntimeError("ours"),
])
async def test_a_failed_call_is_unavailable_and_names_the_class(error, spans, caplog):
    store = _Store()
    with caplog.at_level(logging.WARNING):
        with pytest.raises(RankingUnavailable, match=type(error).__name__) as raised:
            await _ranker(ScriptedLLM([error]), store).rank(_USER, "acc", _request())
    assert raised.value.__cause__ is error
    assert store.rows == []
    assert spans[0].attributes["ranker.error"] == type(error).__name__ and spans[0].ended
    records = [r for r in caplog.records if "[ChainRanker] fallback call failed" in r.getMessage()]
    assert len(records) == 1 and "user-123" in records[0].getMessage() and "user-12345678" not in records[0].getMessage()
    assert "shed" not in records[0].getMessage()
    if isinstance(error, RuntimeError):
        assert records[0].levelno == logging.ERROR and records[0].exc_info
    else:
        assert records[0].levelno == logging.WARNING


async def test_an_http_status_is_named_in_the_failure():
    with pytest.raises(RankingUnavailable, match="HTTP 400"):
        await _ranker(ScriptedLLM([LLMClientError("bad", http_status=400)])).rank(_USER, "acc", _request())


async def test_a_call_slower_than_the_deadline_is_unavailable():
    class _Slow(ScriptedLLM):
        async def generate_content(self, request):
            await asyncio.sleep(1)
            return _answer({})

    with pytest.raises(RankingUnavailable, match="TimeoutError"):
        await _ranker(_Slow([]), timeout_s=0.05).rank(_USER, "acc", _request())


async def test_the_usage_is_billed_on_the_ledger_in_scope_with_every_leg():
    with ledger_scope("acc") as ledger:
        await _ranker(ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0})])).rank(_USER, "acc", _request())
    assert ledger.cost() == round(calculate_cost(MODEL, 100, 20, 5, 7, 3), 6)
    leg = ledger.by_model[MODEL]
    assert (leg.prompt_tokens, leg.completion_tokens, leg.cache_read_tokens, leg.cache_creation_tokens,
            leg.cache_creation_1h_tokens) == (100, 20, 5, 7, 3)


async def test_without_a_billing_scope_it_warns_and_still_ranks(caplog):
    with caplog.at_level(logging.WARNING):
        result = await _ranker(ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0})])).rank(_USER, "acc", _request())
    assert result.judgements["chains"]
    assert "no billing scope; fallback tokens unbilled" in caplog.text


async def test_a_response_without_usage_warns_and_adds_nothing(caplog):
    with caplog.at_level(logging.WARNING), ledger_scope("acc") as ledger:
        await _ranker(ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0}, usage=False)])).rank(_USER, "acc", _request())
    assert ledger.by_model == {} and "carried no usage" in caplog.text


async def test_one_prompt_content_row_records_the_request_and_the_response():
    request, store = _request(), _Store()
    llm = ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0})])
    await _ranker(llm, store).rank(_USER, "acc", request)
    (row,) = store.rows
    assert row["agent_type"] == row["agent_id"] == "chain_ranker"
    assert row["request"].model_name == MODEL and row["provider"] == "claude" and row["turn"] == 0
    assert row["request"].system_instruction == answer_instruction(request, _ids(request))
    assert row["request"].messages[0].parts[0].text == render_ranking_input(request)
    assert row["response"].text == json.dumps({"scores": {"t0_i0": 3, "t0_i1": 0}})
    assert row["account_id"] == "acc"


async def test_an_empty_account_id_is_recorded_as_none():
    store = _Store()
    await _ranker(ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0})]), store).rank(_USER, "", _request())
    assert store.rows[0]["account_id"] is None


async def test_a_store_that_raises_does_not_fail_the_ranking(caplog):
    with caplog.at_level(logging.WARNING):
        result = await _ranker(ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0})]),
                               _Store(error=RuntimeError("down"))).rank(_USER, "acc", _request())
    assert result.judgements["chains"] and "prompt_content row skipped: RuntimeError" in caplog.text


async def test_a_successful_call_ends_one_span_with_the_attributes(spans):
    await _ranker(ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0})])).rank(_USER, "acc", _request())
    (span,) = spans
    assert span.ended and "ranker.error" not in span.attributes
    assert span.attributes["llm.model"] == MODEL and span.attributes["llm.agent_type"] == "chain_ranker"
    assert span.attributes["llm.provider"] == "claude" and span.attributes["ranker.questions"] == 2
    assert (span.attributes["llm.tokens.prompt"], span.attributes["llm.tokens.completion"],
            span.attributes["llm.tokens.total"], span.attributes["llm.tokens.cache_read"]) == (100, 20, 120, 5)


async def test_a_tracer_that_raises_does_not_fail_the_call(monkeypatch):
    def _boom():
        raise RuntimeError("no tracer")

    monkeypatch.setattr(mod, "get_tracer", _boom)
    result = await _ranker(ScriptedLLM([_answer({"t0_i0": 3, "t0_i1": 0})])).rank(_USER, "acc", _request())
    assert result.judgements["chains"]
