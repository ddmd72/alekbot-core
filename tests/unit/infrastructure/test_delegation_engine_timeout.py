"""A specialist timeout reads as "result unknown", never as a rejected request."""
from unittest.mock import AsyncMock, MagicMock

from src.domain.agent import AgentResponse
from src.domain.llm import ToolCall
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import SEARCH_WEB_MAPS_FANOUT, Intent
from src.infrastructure.delegation_engine import DelegationEngine

TIMEOUT_TEXT = (
    "Tool error: the specialist did not finish within its time limit, so its result is unknown: not empty, "
    "and for a change it was asked to make, not known either way. Do not tell the user that what they asked "
    "about is absent or that the change was not made; say it did not finish."
)
NOTE = (
    "Tool note: the additional specialist (Maps) did not answer this time; "
    "that says nothing about what was asked."
)


def _timeout():
    return AgentResponse.timeout(task_id="t", agent_id="web_search_agent_u1", error="Agent failed. Last error: timed out")


def _ok(text="Maps answer"):
    return AgentResponse.success(task_id="t", agent_id="a", result=text)


def _rejection():
    return AgentResponse.failure(task_id="t", agent_id="x", error="query is empty")


async def _dispatch(*responses, fanout=None):
    coordinator = MagicMock(spec=AgentCoordinator)
    coordinator.handle_delegation = AsyncMock(side_effect=list(responses))
    coordinator.is_intent_available = AsyncMock(return_value=True)
    return await DelegationEngine(coordinator).dispatch(
        ToolCall(name="delegate_to_specialist", args={"intent": "search_web", "query": "q"}),
        {"user_id": "u1"}, intent_remap={}, intent_fanout=fanout or {}, calling_agent_id="smart",
    )


async def test_single_dispatch_timeout_is_a_tool_error_without_a_correction_line():
    result = await _dispatch(_timeout())
    assert result.result_str == TIMEOUT_TEXT
    assert result.failed is True
    assert "Correct your input" not in result.result_str


async def test_a_non_timeout_failure_keeps_the_rejection_text():
    result = await _dispatch(_rejection())
    assert result.result_str == (
        "Tool note: Specialist agent rejected the request. Error: query is empty Correct your input and try again."
    )
    assert result.failed is True


async def test_fanout_primary_timeout_carries_the_text_and_drops_the_both_answered_hint():
    result = await _dispatch(_timeout(), _ok(), fanout={Intent.SEARCH_WEB: SEARCH_WEB_MAPS_FANOUT})
    text = result.result_str
    assert "[Primary specialist: Web Search]\n" + TIMEOUT_TEXT in text
    assert "Maps answer" in text
    assert "Two specialists answered" not in text
    assert "Correct your input" not in text
    assert result.failed is True


async def test_fanout_primary_rejection_keeps_its_text_and_the_hint():
    result = await _dispatch(_rejection(), _ok(), fanout={Intent.SEARCH_WEB: SEARCH_WEB_MAPS_FANOUT})
    assert "Tool note: Specialist rejected: query is empty" in result.result_str
    assert "Two specialists answered" in result.result_str


async def test_fanout_secondary_timeout_gets_the_note_and_no_hint():
    result = await _dispatch(_ok("Web answer"), _timeout(), fanout={Intent.SEARCH_WEB: SEARCH_WEB_MAPS_FANOUT})
    assert "Web answer" in result.result_str
    assert NOTE in result.result_str
    assert "Two specialists answered" not in result.result_str
    assert "did not finish" not in result.result_str
    assert result.failed is False


async def test_fanout_secondary_failure_gets_the_note_and_no_hint():
    result = await _dispatch(_ok("Web answer"), _rejection(), fanout={Intent.SEARCH_WEB: SEARCH_WEB_MAPS_FANOUT})
    assert NOTE in result.result_str
    assert "Two specialists answered" not in result.result_str
    assert result.failed is False


async def test_fanout_secondary_exception_gets_the_note_and_no_hint():
    result = await _dispatch(_ok("Web answer"), RuntimeError("boom"), fanout={Intent.SEARCH_WEB: SEARCH_WEB_MAPS_FANOUT})
    assert NOTE in result.result_str
    assert "Two specialists answered" not in result.result_str


async def test_fanout_both_answered_keeps_the_hint_and_no_note():
    result = await _dispatch(_ok("Web answer"), _ok(), fanout={Intent.SEARCH_WEB: SEARCH_WEB_MAPS_FANOUT})
    assert "Two specialists answered" in result.result_str
    assert "did not answer this time" not in result.result_str
    assert result.failed is False
