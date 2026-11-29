"""Smart on a turn that may end with no reply (a reminder, `silence_allowed` in the message context): the empty end is
logged at INFO as `silent_end`, not as an `empty_answer` error, and text the model wrote beside an empty terminal answer
is not promoted to the reply. The returned failure is the same, the reminder task reads it; every other turn is unchanged."""
import logging

from src.domain.agent import AgentStatus
from tests.support.agent_answer_fakes import FakeEngine, empty_answer_records, result
from src.agents.core import smart_response_agent as MODULE
from tests.unit.agents.core.test_smart_response_agent import (  # noqa: F401  (fixtures)
    smart_agent_config, mock_llm_port, mock_session_store, mock_prompt_builder, mock_coordinator,
    smart_agent, create_query_message,
)


async def _run(agent, monkeypatch, delegation, *, silence_allowed):
    monkeypatch.setattr(MODULE, "DelegationEngine", FakeEngine(delegation))
    message = create_query_message("complex")
    if silence_allowed:
        message.context["silence_allowed"] = True
    return await agent.execute(message)


async def test_an_allowed_silent_end_is_an_info_line_and_the_same_failure(smart_agent, monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        r = await _run(smart_agent, monkeypatch, result(text="", args={}), silence_allowed=True)

    assert (r.status, r.error) == (AgentStatus.FAILED, "empty_answer")
    assert not empty_answer_records(caplog)
    assert [x.levelno for x in caplog.records if getattr(x, "event", None) == "silent_end"] == [logging.INFO]
    assert not [x for x in caplog.records if x.levelno >= logging.ERROR and "empty_answer" in x.getMessage()]


async def test_text_beside_an_empty_answer_is_not_the_reply_when_silence_is_allowed(smart_agent, monkeypatch):
    r = await _run(smart_agent, monkeypatch, result(text="condition not met, staying silent", args={"response": ""}),
                   silence_allowed=True)

    assert (r.status, r.error) == (AgentStatus.FAILED, "empty_answer")


async def test_without_the_flag_the_empty_end_is_still_an_error_and_beside_text_is_the_reply(
        smart_agent, monkeypatch, caplog):
    r = await _run(smart_agent, monkeypatch, result(text="X", args={"response": ""}), silence_allowed=False)
    assert (r.status, r.result.text) == (AgentStatus.SUCCESS, "X")

    r = await _run(smart_agent, monkeypatch, result(text="", args={}), silence_allowed=False)
    assert r.error == "empty_answer" and len(empty_answer_records(caplog)) == 1
    assert not [x for x in caplog.records if getattr(x, "event", None) == "silent_end"]
