"""The summarizer's output contract: one {title, summary} JSON object ({keep, title, summary} for the companion call),
parsed with json.loads, retried once on a bad output, then a parse_error failure (src/adapters/CLAUDE.md, Agent Output
Format Standards)."""
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.agents.lelik_summarizer_agent import _COMPANION_RESPONSE_SCHEMA, _RESPONSE_SCHEMA, LelikSummarizerAgent
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentStatus
from src.domain.companion_extraction import EXTRACTION_TASK
from src.domain.language import LanguageCode
from src.domain.user import PerformanceTier
from src.ports.llm_port import AgentExecutionContext, LLMPort, ProviderCapabilities
from src.ports.prompt_builder_port import PromptBuilderPort

_GOOD = json.dumps({"title": " Check-in at Albergo Immaginario ", "summary": " Alex Doe checked in at Albergo Immaginario with booking RM-55120. "})
# The same note as the companion call returns it (OUTPUT_FORMAT_LELIK_SUMMARIZER_COMPANION): kept, with its keep field.
_GOOD_KEPT = json.dumps({"keep": True, "title": " Check-in at Albergo Immaginario ", "summary": " Alex Doe checked in at Albergo Immaginario with booking RM-55120. "})


def _reply(text):
    return MagicMock(text=text, usage_metadata=MagicMock(total_tokens=7))


def _agent(texts):
    llm = AsyncMock(spec=LLMPort)
    llm.generate_content.side_effect = [_reply(t) for t in texts]
    pb = AsyncMock(spec=PromptBuilderPort)
    pb.build_for_agent.return_value = "You are Lelik's end-of-call summarizer."
    config = AgentConfig(agent_id="lelik_summarizer_test", agent_type="lelik_summarizer",
                         timeout_ms=60000, capabilities=["lelik_summarizer"])
    ctx = AgentExecutionContext(
        agent_type="lelik_summarizer", provider=llm, model_name="claude-sonnet-5", tier=PerformanceTier.BALANCED,
        capabilities=ProviderCapabilities(), provider_name="claude", resilience_port=InMemoryProviderResilience(),
    )
    return LelikSummarizerAgent(config=config, execution_context=ctx, prompt_builder=pb), llm


def _request(call):
    """The LLMRequest of one provider call, whether it was passed by position or by keyword."""
    return call.args[0] if call.args else next(iter(call.kwargs.values()))


def _message():
    return AgentMessage(
        task_id="t1", sender="test", recipient="lelik_summarizer_test", intent=AgentIntent.DELEGATE,
        payload={"task": EXTRACTION_TASK, "messages": [
            {"request_text": "We have a booking under RM-55120.", "response_text": "Abbiamo una prenotazione con il codice RM-55120."}]},
        context={"account_id": "acc-1"},
    )


async def test_valid_json_gives_records_title_and_summary():
    agent, llm = _agent([_GOOD_KEPT])
    response = await agent.execute(_message())
    assert response.status is AgentStatus.SUCCESS
    assert response.result == {"records": [], "keep": True, "title": "Check-in at Albergo Immaginario", "summary": "Alex Doe checked in at Albergo Immaginario with booking RM-55120."}
    assert llm.generate_content.await_count == 1


@pytest.mark.parametrize("bad", ["```json\n" + _GOOD_KEPT + "\n```", "Alex Doe checked in at Albergo Immaginario with booking RM-55120."])
async def test_a_bad_output_is_retried_with_the_output_and_a_correction(bad):
    agent, llm = _agent([bad, _GOOD_KEPT])
    response = await agent.execute(_message())
    assert response.status is AgentStatus.SUCCESS
    assert response.result["title"] == "Check-in at Albergo Immaginario"
    assert llm.generate_content.await_count == 2
    second = _request(llm.generate_content.await_args_list[1])
    assert [m.role for m in second.messages] == ["user", "model", "user"]
    assert second.messages[1].parts[0].text == bad
    assert "not valid JSON" in second.messages[2].parts[0].text


async def test_two_invalid_outputs_fail_after_exactly_two_calls():
    agent, llm = _agent(["nope", "still nope"])
    response = await agent.execute(_message())
    assert response.status is AgentStatus.FAILED
    assert response.error == "parse_error"
    assert llm.generate_content.await_count == 2


@pytest.mark.parametrize("payload", [
    {"keep": True, "summary": "We asked."},
    {"keep": True, "title": "Coimbra", "summary": 3},
    ["title", "summary"],
])
async def test_a_wrong_shape_is_retried(payload):
    agent, llm = _agent([json.dumps(payload), _GOOD_KEPT])
    response = await agent.execute(_message())
    assert response.status is AgentStatus.SUCCESS
    assert llm.generate_content.await_count == 2


async def test_the_request_carries_the_schema_and_json_mime():
    """Each profile's request carries its own schema: the companion call {keep, title, summary}, a file mode
    {title, summary}; both ask for JSON."""
    agent, llm = _agent([_GOOD_KEPT])
    await agent.execute(_message())
    request = _request(llm.generate_content.await_args)
    assert request.response_schema == _COMPANION_RESPONSE_SCHEMA
    assert request.response_mime_type == "application/json"
    agent, llm = _agent([_GOOD])
    await agent.execute(_file_message())
    request = _request(llm.generate_content.await_args)
    assert request.response_schema == _RESPONSE_SCHEMA
    assert request.response_mime_type == "application/json"


# The companion call's own contract (OUTPUT_FORMAT_LELIK_SUMMARIZER_COMPANION, decisions/lelik_call_summary_keep.md):
# {keep, title, summary}; keep is a bool, and a kept note has text. A call kept as a file keeps {title, summary}.

_KEPT = {"keep": True, "title": "Friday reminder", "summary": "You want a nudge on Friday to call Lukas Weber."}
_DROPPED = {"keep": False, "title": "Weather in Lisbon", "summary": ""}


def _file_message():
    message = _message()
    message.payload.update(profile="lelik_summarizer_tutor", owner_language=LanguageCode.EN)
    return message


@pytest.mark.parametrize("output", [_KEPT, _DROPPED])
async def test_the_companion_call_returns_keep_with_title_and_summary(output):
    agent, llm = _agent([json.dumps(output)])
    response = await agent.execute(_message())
    assert response.status is AgentStatus.SUCCESS
    assert response.result == {"records": [], **output}
    assert llm.generate_content.await_count == 1


@pytest.mark.parametrize("bad", [
    {"title": "Friday reminder", "summary": "You want a nudge on Friday."},
    {"keep": "true", "title": "Friday reminder", "summary": "You want a nudge on Friday."},
    {"keep": 1, "title": "Friday reminder", "summary": "You want a nudge on Friday."},
    {"keep": None, "title": "Friday reminder", "summary": ""},
    {"keep": True, "title": "Friday reminder", "summary": "  "},
])
async def test_an_invalid_companion_output_is_retried_with_a_correction(bad):
    agent, llm = _agent([json.dumps(bad), json.dumps(_KEPT)])
    response = await agent.execute(_message())
    assert response.status is AgentStatus.SUCCESS and response.result["keep"] is True
    assert llm.generate_content.await_count == 2
    second = _request(llm.generate_content.await_args_list[1])
    assert second.messages[1].parts[0].text == json.dumps(bad)
    assert "keep" in second.messages[2].parts[0].text


async def test_two_invalid_companion_outputs_fail_with_parse_error():
    missing = json.dumps({"title": "Friday reminder", "summary": "You want a nudge on Friday."})
    empty_kept = json.dumps({"keep": True, "title": "Friday reminder", "summary": ""})
    agent, llm = _agent([missing, empty_kept])
    response = await agent.execute(_message())
    assert response.status is AgentStatus.FAILED and response.error == "parse_error"
    assert llm.generate_content.await_count == 2


async def test_the_companion_request_carries_its_own_schema():
    agent, llm = _agent([json.dumps(_KEPT)])
    await agent.execute(_message())
    request = _request(llm.generate_content.await_args)
    assert request.response_schema == _COMPANION_RESPONSE_SCHEMA
    assert request.response_schema["properties"]["keep"] == {"type": "boolean"}
    assert set(request.response_schema["required"]) == {"keep", "title", "summary"}
    assert request.response_mime_type == "application/json"


async def test_a_call_kept_as_a_file_keeps_the_title_and_summary_contract():
    agent, llm = _agent([_GOOD])
    response = await agent.execute(_file_message())
    assert response.status is AgentStatus.SUCCESS
    assert response.result == {"records": [], "title": "Check-in at Albergo Immaginario",
                               "summary": "Alex Doe checked in at Albergo Immaginario with booking RM-55120."}
    assert _request(llm.generate_content.await_args).response_schema == _RESPONSE_SCHEMA


async def test_a_file_note_is_never_asked_for_keep_and_an_empty_one_is_still_a_note():
    """File modes are unchanged: keep is neither required nor read, and their summary rules stay in their token."""
    agent, llm = _agent([json.dumps({"title": "Lesson", "summary": ""})])
    response = await agent.execute(_file_message())
    assert response.status is AgentStatus.SUCCESS and "keep" not in response.result
    assert llm.generate_content.await_count == 1
