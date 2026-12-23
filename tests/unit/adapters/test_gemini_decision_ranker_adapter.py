"""GeminiDecisionRankerAdapter at the SDK boundary: `client.aio.decisions.create` is the one mocked method. The answers
are the SDK's own response models, so the attribute names the adapter reads are the real ones."""
import asyncio
import json
import logging
from unittest.mock import AsyncMock, MagicMock

import httpx
import pydantic
import pytest
from google.genai._gaos.errors import GenAiDefaultError
from google.genai._gaos.types.decisions import CreateDecisionResponse, NoulAnswer, ScoreAnswer
from google.genai._gaos.utils.serializers import construct_unvalidated

from src.adapters import gemini_decision_ranker_adapter as mod
from src.adapters.gemini_decision_ranker_adapter import GeminiDecisionRankerAdapter
from src.domain.billing import EMBEDDING_MODELS, calculate_cost, ledger_scope
from src.domain.exceptions import RankingUnavailable
from src.domain.ranking import (
    ContextSection, Decision, RankingInput, RankingItem, RankingRequest, RankingTable,
)
from src.domain.ranking_texts import item_question, render_ranking_input
from src.ports.prompt_content_store import PromptContentStore

_GRADES = ("does not fit", "fits partly", "fits")
_SHED = RankingItem("c0:plan", "Household → Garden shed (goal) · owner message · plan", "the owner talks about the shed")
_PERMIT = RankingItem("c0:permit", "Household (goal) · owner message · permit", "the owner asks about the permission")
_MODEL = "gemini-decision-2"


def _table(key="chains", items=(_SHED, _PERMIT), decision=Decision.GRADE_EACH, grades=_GRADES):
    return RankingTable(key, "How well does this fit", decision, grades if decision is Decision.GRADE_EACH else (), items)


def _request(*tables):
    return RankingRequest((ContextSection("PURPOSE", "Rank what the owner is doing."),), (), "",
                          RankingInput("owner message", "Is the shed permission here yet?"), tables or (_table(),))


def _score(*probabilities):
    return ScoreAnswer(confidence=max(probabilities), legend={},
                       probabilities={str(i): p for i, p in enumerate(probabilities)},
                       score=sum(i * p for i, p in enumerate(probabilities)))


def _response(answers, tokens=40):
    usage = {"total_input_tokens": tokens} if tokens is not None else None
    return CreateDecisionResponse(answers=answers, usage=usage)


def _client(result=None, error=None):
    client = MagicMock()
    client.aio.decisions.create = AsyncMock(return_value=result, side_effect=error)
    return client


def _adapter(client, store=None, timeout_s=3.0):
    return GeminiDecisionRankerAdapter("test-key", prompt_content_store=store, timeout_s=timeout_s, client=client)


@pytest.fixture(autouse=True)
def fresh_usage_log(monkeypatch):
    monkeypatch.setattr(mod, "_NO_USAGE_WARNING", mod._NoUsageLog())
    monkeypatch.setattr(mod, "_NO_LEDGER_WARNING", mod._NoUsageLog())


@pytest.fixture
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


_ANSWERS = {"t0_i0": _score(0.1, 0.2, 0.7), "t0_i1": _score(0.6, 0.3, 0.1)}


async def test_the_call_carries_the_model_the_rendered_input_and_one_score_question_per_item():
    request = _request()
    client = _client(_response(_ANSWERS))
    await _adapter(client).rank("user-1", "acc-1", request)
    kwargs = client.aio.decisions.create.call_args.kwargs
    assert kwargs["model"] == _MODEL
    assert kwargs["input"] == render_ranking_input(request)
    assert kwargs["questions"] == {
        "t0_i0": {"type": "score", "instructions": item_question(request.tables[0], _SHED), "criteria": list(_GRADES)},
        "t0_i1": {"type": "score", "instructions": item_question(request.tables[0], _PERMIT), "criteria": list(_GRADES)},
    }


async def test_two_tables_get_their_own_wire_ids_and_criteria():
    other = _table("second", (_PERMIT,), grades=("no", "yes"))
    client = _client(_response({**_ANSWERS, "t1_i0": _score(0.25, 0.75)}))
    result = await _adapter(client).rank("user-1", "acc-1", _request(_table(), other))
    questions = client.aio.decisions.create.call_args.kwargs["questions"]
    assert sorted(questions) == ["t0_i0", "t0_i1", "t1_i0"]
    assert questions["t1_i0"]["criteria"] == ["no", "yes"]
    assert result.judgements["second"]["c0:permit"].probabilities == (0.25, 0.75)


async def test_the_answers_become_judgements_keyed_by_table_and_item():
    result = await _adapter(_client(_response(_ANSWERS))).rank("user-1", "acc-1", _request())
    assert result.judgements["chains"]["c0:plan"].probabilities == (0.1, 0.2, 0.7)
    assert result.judgements["chains"]["c0:permit"].probabilities == (0.6, 0.3, 0.1)


async def test_a_level_missing_from_the_probabilities_has_no_mass():
    answers = {"t0_i0": ScoreAnswer(confidence=1.0, legend={}, probabilities={"2": 1.0}, score=2.0), "t0_i1": _score(1, 0, 0)}
    result = await _adapter(_client(_response(answers))).rank("user-1", "acc-1", _request())
    assert result.judgements["chains"]["c0:plan"].probabilities == (0.0, 0.0, 1.0)


@pytest.mark.parametrize("decision", [Decision.ONE_OF, Decision.YES_NO])
async def test_a_table_that_does_not_grade_each_item_is_refused_before_any_call(decision):
    client = _client(_response(_ANSWERS))
    with pytest.raises(RankingUnavailable, match="grades each item"):
        await _adapter(client).rank("user-1", "acc-1", _request(_table(decision=decision)))
    client.aio.decisions.create.assert_not_called()


async def test_more_than_a_thousand_questions_are_refused_before_any_call():
    items = tuple(RankingItem(f"k{i}", f"item {i}", "when") for i in range(1001))
    client = _client(_response({}))
    with pytest.raises(RankingUnavailable, match="1001 questions"):
        await _adapter(client).rank("user-1", "acc-1", _request(_table(items=items)))
    client.aio.decisions.create.assert_not_called()


async def test_a_table_with_more_than_255_grades_is_refused_before_any_call():
    client = _client(_response({}))
    grades = tuple(f"grade {i}" for i in range(256))
    with pytest.raises(RankingUnavailable, match="256 grades"):
        await _adapter(client).rank("user-1", "acc-1", _request(_table(grades=grades)))
    client.aio.decisions.create.assert_not_called()


async def test_exactly_255_grades_and_1000_questions_are_asked():
    items = tuple(RankingItem(f"k{i}", f"item {i}", "when") for i in range(1000))
    grades = tuple(f"grade {i}" for i in range(255))
    answers = {f"t0_i{i}": _score(*([1.0] + [0.0] * 254)) for i in range(1000)}
    client = _client(_response(answers))
    await _adapter(client).rank("user-1", "acc-1", _request(_table(items=items, grades=grades)))
    assert len(client.aio.decisions.create.call_args.kwargs["questions"]) == 1000


def _malformed(answer, tokens=40):
    """A 200 body the SDK parsed without validating: its fields can hold any JSON value."""
    return construct_unvalidated({"answers": {"t0_i0": answer, "t0_i1": _score(0.6, 0.3, 0.1)},
                                  "usage": {"total_input_tokens": tokens}}, CreateDecisionResponse)


_GOOD = {"type": "score", "confidence": 0.7, "legend": {}, "probabilities": {"0": 0.1, "1": 0.2, "2": 0.7}, "score": 1.6}


@pytest.mark.parametrize("response", [
    _response(None),                                                             # no answers (an input filter block)
    _response({"t0_i0": _score(0.1, 0.2, 0.7)}),                                 # an answer missing
    _response({**_ANSWERS, "t0_i1": NoulAnswer(confidence=0.9, legend={}, noul=0.1)}),   # another answer type
    _response({"t0_i0": _score(0.5, 0.5, 0.5), "t0_i1": _score(0.6, 0.3, 0.1)}),         # sums to 1.5
    construct_unvalidated({"answers": ["not", "a", "mapping"], "usage": {"total_input_tokens": 40}},
                          CreateDecisionResponse),
    _malformed({**_GOOD, "score": None}),
    _malformed({**_GOOD, "probabilities": None}),
    _malformed({k: v for k, v in _GOOD.items() if k != "probabilities"}),
    _malformed({**_GOOD, "probabilities": {"0": "x", "1": 0.2, "2": 0.7}}),
    _malformed({**_GOOD, "probabilities": [0.1, 0.2, 0.7]}),
    _malformed(["a", "list"]),
])
async def test_an_unusable_answer_is_unavailable_billed_once_and_not_recorded(response):
    store = AsyncMock(spec=PromptContentStore)
    with ledger_scope("acc-1") as ledger, pytest.raises(RankingUnavailable):
        await _adapter(_client(response), store).rank("user-1", "acc-1", _request())
    assert ledger.by_model[_MODEL].prompt_tokens == 40
    store.record_turn.assert_not_called()


async def test_a_malformed_answer_names_the_question_and_the_error_class():
    with pytest.raises(RankingUnavailable, match="question t0_i0 has a malformed answer: TypeError"):
        await _adapter(_client(_malformed({**_GOOD, "score": None}))).rank("user-1", "acc-1", _request())


@pytest.mark.parametrize("error, expected", [
    (GenAiDefaultError("bad", httpx.Response(400, text='{"error": {"code": 400}}')), "GenAiDefaultError, HTTP 400, code 400"),
    (GenAiDefaultError("slow down", httpx.Response(429, text="not json")), "GenAiDefaultError, HTTP 429"),
    (httpx.ConnectError("boom"), "ConnectError"),
])
async def test_a_failed_call_names_its_cause(error, expected):
    with pytest.raises(RankingUnavailable) as raised:
        await _adapter(_client(error=error)).rank("user-1", "acc-1", _request())
    assert expected in str(raised.value)
    assert raised.value.__cause__ is error


async def test_a_call_over_the_timeout_is_unavailable():
    client = MagicMock()

    async def hang(**kwargs):
        await asyncio.sleep(5)

    client.aio.decisions.create = hang
    with pytest.raises(RankingUnavailable, match="TimeoutError"):
        await _adapter(client, timeout_s=0.01).rank("user-1", "acc-1", _request())


async def test_a_failure_is_logged_once_with_the_short_user_id_and_never_the_input(caplog):
    with caplog.at_level(logging.WARNING), pytest.raises(RankingUnavailable):
        await _adapter(_client(error=httpx.ConnectError("boom"))).rank("user-12345678-long", "acc-1", _request())
    lines = [r.getMessage() for r in caplog.records if "[ChainRanker]" in r.getMessage()]
    assert len(lines) == 1 and "user-123" in lines[0] and "user-12345678" not in lines[0]
    assert "shed permission" not in lines[0]


async def test_the_input_tokens_are_billed_on_the_ledger_in_scope():
    with ledger_scope("acc-1") as ledger:
        await _adapter(_client(_response(_ANSWERS, tokens=40))).rank("user-1", "acc-1", _request())
    assert ledger.by_model[_MODEL].prompt_tokens == 40
    assert ledger.by_model[_MODEL].completion_tokens == 0


async def test_no_ledger_in_scope_is_a_rate_limited_warning(caplog):
    adapter = _adapter(_client(_response(_ANSWERS, tokens=40)))
    with caplog.at_level(logging.WARNING):
        await adapter.rank("user-1", "acc-1", _request())
        await adapter.rank("user-1", "acc-1", _request())
    assert len([r for r in caplog.records if "unbilled" in r.getMessage()]) == 1


async def test_missing_usage_adds_nothing_and_warns(caplog):
    with caplog.at_level(logging.WARNING), ledger_scope("acc-1") as ledger:
        await _adapter(_client(_response(_ANSWERS, tokens=None))).rank("user-1", "acc-1", _request())
    assert _MODEL not in ledger.by_model
    assert any("no usage" in r.getMessage() for r in caplog.records)


# The first version is no longer called, but the usage report prices its recorded calls from this table, and a rollback is
# the model constant alone: without the row the report leaves those calls out of the cost and a rolled-back call costs 0.
@pytest.mark.parametrize("model", [_MODEL, "gemini-decision-1"])
def test_the_ranker_model_is_priced_at_input_only_and_is_not_a_generation_model(model):
    assert model in EMBEDDING_MODELS
    assert calculate_cost(model, 1_000_000, 0) == pytest.approx(0.10)


async def test_one_prompt_content_row_records_the_wire_input_and_the_answers():
    store = AsyncMock(spec=PromptContentStore)
    request = _request()
    await _adapter(_client(_response(_ANSWERS, tokens=40)), store).rank("user-1", "acc-1", request)
    store.record_turn.assert_awaited_once()
    row = store.record_turn.call_args.kwargs
    assert (row["agent_id"], row["agent_type"], row["provider"], row["turn"]) == ("chain_ranker", "chain_ranker", "gemini", 0)
    assert row["account_id"] == "acc-1" and row["latency_ms"] >= 0
    assert row["request"].model_name == _MODEL
    text = row["request"].messages[0].parts[0].text
    assert text.startswith(render_ranking_input(request) + "\n\nQUESTIONS\n")
    assert f"t0_i0: {item_question(request.tables[0], _SHED)}" in text
    assert f"criteria of chains: {list(_GRADES)}" in text
    assert json.loads(row["response"].text) == {
        "t0_i0": {"item": "c0:plan", "score": pytest.approx(1.6), "probabilities": [0.1, 0.2, 0.7]},
        "t0_i1": {"item": "c0:permit", "score": pytest.approx(0.5), "probabilities": [0.6, 0.3, 0.1]},
    }
    assert row["response"].usage_metadata.prompt_tokens == 40 and row["response"].usage_metadata.total_tokens == 40


async def test_an_empty_account_id_is_recorded_as_none():
    store = AsyncMock(spec=PromptContentStore)
    await _adapter(_client(_response(_ANSWERS)), store).rank("user-1", "", _request())
    assert store.record_turn.call_args.kwargs["account_id"] is None


async def test_a_failed_call_records_no_row():
    store = AsyncMock(spec=PromptContentStore)
    with pytest.raises(RankingUnavailable):
        await _adapter(_client(error=httpx.ConnectError("boom")), store).rank("user-1", "acc-1", _request())
    store.record_turn.assert_not_called()


async def test_a_store_that_raises_does_not_fail_the_ranking():
    store = AsyncMock(spec=PromptContentStore)
    store.record_turn.side_effect = RuntimeError("bigquery down")
    result = await _adapter(_client(_response(_ANSWERS)), store).rank("user-1", "acc-1", _request())
    assert result.judgements["chains"]["c0:plan"].probabilities == (0.1, 0.2, 0.7)


async def test_a_successful_call_emits_one_ended_span_with_the_llm_call_attributes(spans):
    await _adapter(_client(_response(_ANSWERS, tokens=40))).rank("user-1", "acc-1", _request())
    assert len(spans) == 1 and spans[0].ended
    attrs = spans[0].attributes
    assert {k: attrs[k] for k in ("llm.model", "llm.agent_type", "llm.turn", "llm.provider", "llm.tokens.prompt",
                                  "llm.tokens.total", "ranker.questions")} == {
        "llm.model": _MODEL, "llm.agent_type": "chain_ranker", "llm.turn": 0, "llm.provider": "gemini",
        "llm.tokens.prompt": 40, "llm.tokens.total": 40, "ranker.questions": 2}
    assert attrs["llm.latency_ms"] >= 0 and "ranker.error" not in attrs


async def test_a_failed_call_emits_one_span_naming_the_cause(spans):
    with pytest.raises(RankingUnavailable):
        await _adapter(_client(error=httpx.ConnectError("boom"))).rank("user-1", "acc-1", _request())
    assert len(spans) == 1 and spans[0].ended
    assert spans[0].attributes["ranker.error"] == "ConnectError"


async def test_a_refused_answer_emits_a_span_with_the_error(spans):
    with pytest.raises(RankingUnavailable):
        await _adapter(_client(CreateDecisionResponse())).rank("user-1", "acc-1", _request())
    assert spans[0].attributes["ranker.error"] == "RankingUnavailable"


async def test_a_tracer_that_raises_does_not_fail_the_ranking(monkeypatch):
    def broken():
        raise RuntimeError("no tracer")

    monkeypatch.setattr(mod, "get_tracer", broken)
    result = await _adapter(_client(_response(_ANSWERS))).rank("user-1", "acc-1", _request())
    assert len(result.judgements["chains"]) == 2


def test_the_real_client_is_built_on_v1beta_from_the_key(monkeypatch):
    built = {}
    monkeypatch.setattr(mod.genai, "Client", lambda **kwargs: built.update(kwargs) or MagicMock())
    GeminiDecisionRankerAdapter("test-key")
    assert built["api_key"] == "test-key" and built["http_options"].api_version == "v1beta"


def test_an_empty_key_is_refused():
    with pytest.raises(ValueError):
        GeminiDecisionRankerAdapter("")


def test_the_sdk_client_is_built_without_retries(monkeypatch):
    built = {}
    monkeypatch.setattr(mod.genai, "Client", lambda **kwargs: built.update(kwargs) or MagicMock())
    GeminiDecisionRankerAdapter("test-key")
    assert built["http_options"].retry_options.attempts == 1


def test_the_real_sdk_decisions_client_gets_no_retries():
    adapter = GeminiDecisionRankerAdapter("test-key")
    assert adapter._client.aio.decisions.sdk_configuration.retry_config.max_retries == 0   # the SDK's default is 4


async def test_a_defect_of_ours_inside_the_call_is_an_error_with_a_traceback(caplog):
    class _Question(pydantic.BaseModel):
        instructions: str

    try:
        _Question(instructions=None)  # type: ignore[arg-type]
    except pydantic.ValidationError as e:
        invalid = e
    with caplog.at_level(logging.WARNING), pytest.raises(RankingUnavailable, match="ValidationError"):
        await _adapter(_client(error=invalid)).rank("user-12345678", "acc-1", _request())
    records = [r for r in caplog.records if "[ChainRanker]" in r.getMessage()]
    assert len(records) == 1 and records[0].levelno == logging.ERROR and records[0].exc_info


async def test_an_outage_is_a_warning_without_a_traceback(caplog):
    error = GenAiDefaultError("slow down", httpx.Response(429, text="{}"))
    with caplog.at_level(logging.WARNING), pytest.raises(RankingUnavailable):
        await _adapter(_client(error=error)).rank("user-12345678", "acc-1", _request())
    records = [r for r in caplog.records if "[ChainRanker]" in r.getMessage()]
    assert len(records) == 1 and records[0].levelno == logging.WARNING and not records[0].exc_info


async def test_a_timeout_says_the_call_may_have_been_charged_but_was_not_billed(caplog):
    client = MagicMock()

    async def hang(**kwargs):
        await asyncio.sleep(5)

    client.aio.decisions.create = hang
    with caplog.at_level(logging.WARNING), ledger_scope("acc-1") as ledger, pytest.raises(RankingUnavailable):
        await _adapter(client, timeout_s=0.01).rank("user-12345678", "acc-1", _request())
    assert any("may have been charged but was not billed" in r.getMessage() for r in caplog.records)
    assert _MODEL not in ledger.by_model


async def test_no_usage_and_no_ledger_warnings_do_not_hide_each_other(caplog):
    with caplog.at_level(logging.WARNING):
        await _adapter(_client(_response(_ANSWERS, tokens=None))).rank("user-1", "acc-1", _request())   # no usage
        await _adapter(_client(_response(_ANSWERS, tokens=40))).rank("user-1", "acc-1", _request())     # no ledger
    messages = [r.getMessage() for r in caplog.records]
    assert any("no usage" in m for m in messages) and any("no billing scope" in m for m in messages)


# ------------------------------------------------------------------------------------------------ warm-up and label
# (MEMORY_SEARCH_RANKING_RFC §3.6) One minimal call at start; a second caller names its rows and spans.

async def test_warm_makes_one_minimal_score_call_and_records_nothing(spans):
    store = AsyncMock(spec=PromptContentStore)
    client = _client(_response({"w0": _score(0.4, 0.6)}))
    with ledger_scope("acc-1") as ledger:
        await _adapter(client, store).warm()
    kwargs = client.aio.decisions.create.call_args.kwargs
    assert kwargs["model"] == _MODEL
    ((wire_id, question),) = kwargs["questions"].items()
    assert question["type"] == "score" and len(question["criteria"]) == 2
    store.record_turn.assert_not_called()
    assert _MODEL not in ledger.by_model and spans == []


@pytest.mark.parametrize("error", [httpx.ConnectError("boom"), RuntimeError("sdk defect"), asyncio.TimeoutError()])
async def test_a_failed_warm_up_is_one_warning_and_never_raised(caplog, error):
    with caplog.at_level(logging.WARNING):
        await _adapter(_client(error=error)).warm()
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "warm-up call failed" in warnings[0]


async def test_a_slow_warm_up_is_cut_at_the_adapters_timeout(caplog):
    async def never(**kwargs):
        await asyncio.sleep(5)
    client = MagicMock()
    client.aio.decisions.create = never
    with caplog.at_level(logging.WARNING):
        await _adapter(client, timeout_s=0.01).warm()
    assert any("warm-up call failed" in r.getMessage() for r in caplog.records)


async def test_a_named_caller_labels_its_row_and_its_span(spans):
    store = AsyncMock(spec=PromptContentStore)
    adapter = GeminiDecisionRankerAdapter("test-key", prompt_content_store=store, client=_client(_response(_ANSWERS)),
                                          agent_type="memory_search_ranker")
    await adapter.rank("user-1", "acc-1", _request())
    row = store.record_turn.call_args.kwargs
    assert (row["agent_id"], row["agent_type"]) == ("memory_search_ranker", "memory_search_ranker")
    assert spans[0].attributes["llm.agent_type"] == "memory_search_ranker"



async def test_a_named_log_label_prefixes_every_line_of_its_instance(caplog):
    labelled = GeminiDecisionRankerAdapter("test-key", client=_client(error=httpx.ConnectError("boom")),
                                           log_label="MemoryRanker")
    with caplog.at_level(logging.WARNING), ledger_scope("acc-1"):
        await labelled.warm()
        with pytest.raises(RankingUnavailable):
            await labelled.rank("user-1", "acc-1", _request())
        await GeminiDecisionRankerAdapter("test-key", client=_client(_response(_ANSWERS, tokens=None)),
                                          log_label="MemoryRanker").rank("user-1", "acc-1", _request())
    # the warm-up's failure, the call's failure and the answer without usage: three lines, all under the label
    lines = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert [line.split("] ", 1)[1][:24] for line in lines] == [
        "warm-up call failed (cha", "decisions call failed fo", "response carried no usag"]
    assert all(line.startswith("[MemoryRanker] ") for line in lines)


async def test_without_a_log_label_the_lines_keep_the_chain_rankers_prefix(caplog):
    with caplog.at_level(logging.WARNING):
        await _adapter(_client(error=httpx.ConnectError("boom"))).warm()
    (line,) = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert line.startswith("[ChainRanker] warm-up call failed")
