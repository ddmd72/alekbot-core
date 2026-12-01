"""Unit tests for AgentFallbackService — the ops alert on primary (Smart) failure.

Incident 2026-07-13: a mis-cased provider made Smart fail 100%; the Quick fallback masked it
so all traffic silently looked like it was on Quick. The alert makes that failure visible.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock

from src.services.agent_fallback_service import AgentFallbackService
from src.domain.agent import AgentResponse, AgentStatus
from src.domain.messaging import MessageContext


def _failed(error="Provider 'openAI' not registered"):
    return AgentResponse(
        task_id="t", agent_id="smart_response_agent_u",
        status=AgentStatus.FAILED, result=None, confidence=0.0, error=error,
    )


def _ctx():
    return MessageContext(text="hi", session_id="s", user_id="user-1234", account_id="a")


def _coordinator_returns_quick_ok():
    coordinator = MagicMock()
    coordinator.route_message = AsyncMock(
        return_value=AgentResponse.success(task_id="t", agent_id="quick", result="ok")
    )
    return coordinator


@pytest.mark.asyncio
async def test_primary_failure_fires_ops_alert_with_detail():
    alert = MagicMock()
    alert.post = AsyncMock()
    svc = AgentFallbackService(_coordinator_returns_quick_ok(), alert_webhook=alert)

    await svc.try_quick_fallback(_failed(), _ctx(), [])

    alert.post.assert_awaited_once()
    msg = alert.post.await_args.args[0]
    assert "Smart primary FAILED" in msg
    assert "openAI" in msg  # the underlying failure detail is surfaced


@pytest.mark.asyncio
async def test_no_alert_when_primary_succeeds():
    alert = MagicMock()
    alert.post = AsyncMock()
    svc = AgentFallbackService(MagicMock(), alert_webhook=alert)

    ok = AgentResponse.success(task_id="t", agent_id="smart", result="ok")
    result = await svc.try_quick_fallback(ok, _ctx(), [])

    assert result is ok
    alert.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_alert_failure_does_not_break_fallback():
    alert = MagicMock()
    alert.post = AsyncMock(side_effect=RuntimeError("slack down"))
    svc = AgentFallbackService(_coordinator_returns_quick_ok(), alert_webhook=alert)

    resp = await svc.try_quick_fallback(_failed(), _ctx(), [])

    assert resp.status == AgentStatus.SUCCESS  # Quick fallback still delivered


@pytest.mark.asyncio
async def test_no_webhook_configured_is_safe():
    svc = AgentFallbackService(_coordinator_returns_quick_ok())  # no alert_webhook

    resp = await svc.try_quick_fallback(_failed(), _ctx(), [])

    assert resp.status == AgentStatus.SUCCESS


def _timed_out(error="Agent failed. Last error: Task execution timeout"):
    return AgentResponse.timeout(task_id="t", agent_id="smart_response_agent_u", error=error)


@pytest.mark.asyncio
async def test_non_timeout_failure_keeps_apology_note():
    svc = AgentFallbackService(_coordinator_returns_quick_ok())

    await svc.try_quick_fallback(_failed(), _ctx(), [])

    sent_message = svc._coordinator.route_message.await_args.args[0]
    note = sent_message.context["fallback_note"]
    assert "apolog" in note.lower()


@pytest.mark.asyncio
async def test_timeout_still_falls_back_to_quick():
    svc = AgentFallbackService(_coordinator_returns_quick_ok())

    response = await svc.try_quick_fallback(_timed_out(), _ctx(), [])

    assert response.status == AgentStatus.SUCCESS  # Quick fallback still worked


@pytest.mark.asyncio
async def test_timeout_note_does_not_promise_a_follow_up():
    """Nothing runs after the fallback (LONG_RUNNING_TURNS_RFC §5.9), so Quick must
    not promise that a fuller answer will follow."""
    svc = AgentFallbackService(_coordinator_returns_quick_ok())

    await svc.try_quick_fallback(_timed_out(), _ctx(), [])

    sent_message = svc._coordinator.route_message.await_args.args[0]
    note = sent_message.context["fallback_note"]
    assert isinstance(note, str) and note.strip(), "the timeout fallback must carry a note"
    assert "could follow" not in note.lower()
    assert "may follow" not in note.lower()


@pytest.mark.asyncio
async def test_the_project_history_keys_reach_the_quick_fallback():
    coordinator = _coordinator_returns_quick_ok()
    svc = AgentFallbackService(coordinator)

    await svc.try_quick_fallback(
        _failed(), _ctx(), [],
        turn_context={"history_session_id": "project:u1:demo-project", "history_window": "full", "other": 1})

    sent = coordinator.route_message.await_args.args[0].context
    assert sent["history_session_id"] == "project:u1:demo-project" and sent["history_window"] == "full"
    assert "other" not in sent


@pytest.mark.asyncio
async def test_an_ordinary_turn_sends_quick_no_history_keys():
    coordinator = _coordinator_returns_quick_ok()
    svc = AgentFallbackService(coordinator)

    await svc.try_quick_fallback(_failed(), _ctx(), [], turn_context={"session_id": "s"})
    await svc.try_quick_fallback(_failed(), _ctx(), [])

    for call in coordinator.route_message.await_args_list:
        assert "history_session_id" not in call.args[0].context and "history_window" not in call.args[0].context
