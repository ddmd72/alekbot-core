"""ConversationHandler long-turn flow (RFC §5.3–5.7) — Review Focus 1, 2, 4, 5."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.agent import AgentResponse, AgentStatus
from src.domain.long_turn import LongTurnStatus, RetryVerdict
from src.domain.messaging import MessageContext, SmartResponse
from src.domain.settings import ConsolidationSettings
from src.domain.turn_clock import CURRENT_TURN_CLOCK, TurnClock
from src.domain.ui_messages import UIMessage
from src.handlers.conversation_handler import ConversationHandler
from src.services.long_turn_service import LongTurnService


_CHANNEL_METHODS = (
    "send_status", "send_message", "send_chunked_message", "send_flat_response",
    "update_message", "send_rich_content", "update_status_with_phrase_and_dots",
    "send_late_answer", "on_long_turn", "send_document_link", "send_file", "send_literal",
)


def _build(notice_after_s: float, heartbeat_s: float):
    session_store = MagicMock()
    session_store.append_messages_batch = AsyncMock()
    session_store.load_session = AsyncMock(return_value=None)
    factory = MagicMock()
    factory.ensure_agents_for_user = AsyncMock()
    factory.get_session_store = MagicMock(return_value=session_store)
    factory.user_repo.get_user = AsyncMock(return_value=None)

    coordinator = MagicMock()
    coordinator.route_message = AsyncMock()

    fallback = MagicMock()
    fallback.try_quick_fallback = AsyncMock(side_effect=lambda response, *a, **k: response)

    service = AsyncMock(spec=LongTurnService)
    service.notice_after_s = notice_after_s
    service.heartbeat_s = heartbeat_s
    service.check_retry.return_value = RetryVerdict.NEW
    service.heartbeat.return_value = False
    service.new_clock = MagicMock(side_effect=lambda session_id: TurnClock.start())

    handler = ConversationHandler(
        coordinator=coordinator, agent_factory=factory,
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        fallback_service=fallback, long_turn_service=service,
    )

    channel = MagicMock()
    channel.channel_id = "D1"
    channel.platform = "slack"
    for name in _CHANNEL_METHODS:
        setattr(channel, name, AsyncMock())
    status_id = "status-1"
    channel.send_status_with_phrase = AsyncMock(return_value=(status_id, "phrase"))
    channel.get_status_phrase = AsyncMock(return_value="processing")
    channel.message_link = AsyncMock(return_value="https://example.invalid/msg")
    channel.max_message_length = 4000
    channel.supports_message_editing = True

    turn_id = "slack:E1"

    def make_context():
        return MessageContext(
            text="find me flights", session_id="u:D1", user_id="u", account_id="a",
            attachments=[],
            metadata={"turn_id": turn_id, "origin_message_id": "100.1",
                      "event_time": 100.1, "channel": "D1"},
        )

    def route(result=None, status=AgentStatus.SUCCESS, delay=0.0):
        async def _route(message):
            await asyncio.sleep(delay)
            return AgentResponse(task_id="t", agent_id="smart", status=status,
                                 result=result, confidence=1.0, metadata={})
        coordinator.route_message.side_effect = _route

    async def handle():
        await handler.handle_message(make_context(), channel)

    def ui(key: str) -> str:
        return handler._ui_string(make_context(), UIMessage(key))

    route(result=SmartResponse(text="default"))
    return SimpleNamespace(
        handler=handler, channel=channel, service=service, store=session_store,
        fallback=fallback, coordinator=coordinator, status_id=status_id, turn_id=turn_id,
        route=route, handle=handle, ui=ui, make_context=make_context,
    )


@pytest.fixture
def handler_factory():
    return _build


@pytest.fixture
def lt(handler_factory):
    """handler_factory: build a ConversationHandler the way the existing
    tests/unit/handlers/test_conversation_handler*.py files do, plus a
    long_turn_service AsyncMock with notice_after_s=0.05, heartbeat_s=0.02."""
    return handler_factory(notice_after_s=0.05, heartbeat_s=0.02)


async def test_short_turn_is_unchanged(lt):
    lt.route(result=SmartResponse(text="quick"), delay=0.0)
    await lt.handle()
    lt.channel.send_chunked_message.assert_awaited()
    lt.channel.send_late_answer.assert_not_awaited()
    lt.service.mark.assert_not_awaited()
    lt.store.append_messages_batch.assert_awaited_once()   # normal pair only


async def test_long_turn_marks_then_posts_late_answer(lt):
    lt.route(result=SmartResponse(text="the long answer"), delay=0.2)
    await lt.handle()
    lt.service.mark.assert_awaited_once()
    lt.channel.update_message.assert_any_await(lt.status_id, lt.ui("long_turn_notice"))
    lt.channel.on_long_turn.assert_awaited_once()
    args = lt.channel.send_late_answer.call_args
    assert args.args[0] == "the long answer" and args.args[1] == lt.ui("late_answer_prefix")
    lt.channel.send_chunked_message.assert_not_awaited()
    lt.service.save_late_answer.assert_awaited_once()
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.DONE)


async def test_agent_finishing_during_the_mark_delivers_exactly_once(lt):
    # Review Focus 1: mark() is slow; the agent completes while it runs.
    async def slow_mark(**kw):
        await asyncio.sleep(0.1)
    lt.service.mark.side_effect = slow_mark
    lt.route(result=SmartResponse(text="answer"), delay=0.07)
    await lt.handle()
    delivered = lt.channel.send_late_answer.await_count + lt.channel.send_chunked_message.await_count
    assert delivered == 1
    assert lt.channel.send_late_answer.await_count == 1   # the mark won, so the answer is late


async def test_cancel_cancels_the_agent_and_reports(lt):
    lt.service.heartbeat.return_value = True
    lt.route(result=SmartResponse(text="never"), delay=5.0)
    await lt.handle()
    assert lt.channel.send_late_answer.call_args.args[0] == lt.ui("long_turn_cancelled")
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.CANCELLED)


async def test_failure_after_the_mark_posts_a_line_not_a_quick_answer(lt):
    lt.route(status=AgentStatus.FAILED, delay=0.2)
    await lt.handle()
    lt.fallback.try_quick_fallback.assert_not_awaited()
    assert lt.channel.send_late_answer.call_args.args[0] == lt.ui("long_turn_failed")
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.FAILED)


async def test_rich_only_long_answer_still_marked(lt):
    # Review Focus 4
    rich = MagicMock(fallback_text="table of offers", content_type="table", data={})
    lt.route(result=SmartResponse(text="", structured_data=rich), delay=0.2)
    await lt.handle()
    assert lt.channel.send_late_answer.await_count == 1
    assert lt.service.save_late_answer.call_args.kwargs["history_text"] == "table of offers"


async def test_link_failure_still_delivers(lt):
    # Review Focus 5
    lt.channel.message_link.return_value = None
    lt.route(result=SmartResponse(text="ans"), delay=0.2)
    await lt.handle()
    note = lt.service.save_late_answer.call_args.kwargs["note_text"]
    assert "no link" in note


@pytest.mark.parametrize("verdict,expect_line", [
    (RetryVerdict.RUNNING, False), (RetryVerdict.FINISHED, False), (RetryVerdict.STALE, True),
])
async def test_retry_verdicts_at_entry(lt, verdict, expect_line):
    lt.service.check_retry.return_value = verdict
    await lt.handle()
    lt.coordinator.route_message.assert_not_awaited()
    if expect_line:
        assert lt.channel.send_late_answer.call_args.args[0] == lt.ui("long_turn_lost")
    else:
        lt.channel.send_late_answer.assert_not_awaited()
        lt.channel.send_status_with_phrase.assert_not_awaited()


# --- Additional coverage beyond the brief -------------------------------------------


async def test_short_turn_still_uses_quick_fallback(lt):
    lt.route(status=AgentStatus.FAILED, delay=0.0)
    await lt.handle()
    lt.fallback.try_quick_fallback.assert_awaited_once()
    lt.channel.send_late_answer.assert_not_awaited()
    lt.service.mark.assert_not_awaited()


async def test_agent_runs_with_the_turn_clock_and_handler_does_not_keep_it(lt):
    seen = {}

    async def _route(message):
        seen["clock"] = CURRENT_TURN_CLOCK.get()
        seen["timeout_ms"] = message.timeout_ms
        return AgentResponse(task_id="t", agent_id="smart", status=AgentStatus.SUCCESS,
                             result=SmartResponse(text="ok"), confidence=1.0, metadata={})
    lt.coordinator.route_message.side_effect = _route
    await lt.handle()
    assert isinstance(seen["clock"], TurnClock)
    assert seen["timeout_ms"] == 1_560_000
    assert CURRENT_TURN_CLOCK.get() is None


async def test_mark_writes_clean_user_parts_and_event_time(lt):
    lt.route(result=SmartResponse(text="late"), delay=0.2)
    await lt.handle()
    kw = lt.service.mark.call_args.kwargs
    assert kw["turn_id"] == lt.turn_id and kw["session_id"] == "u:D1"
    assert kw["event_time"] == 100.1
    assert kw["notice_text"] == lt.ui("long_turn_notice")
    assert [p.text for p in kw["user_parts"]] == ["find me flights"]
    # the late path writes only the late-answer pair; the user message went in with the mark
    lt.store.append_messages_batch.assert_not_awaited()


async def test_mark_failure_still_delivers_a_late_answer(lt):
    lt.service.mark.side_effect = RuntimeError("firestore down")
    lt.route(result=SmartResponse(text="still here"), delay=0.2)
    await lt.handle()
    assert lt.channel.send_late_answer.call_args.args[0] == "still here"
    lt.channel.send_chunked_message.assert_not_awaited()


async def test_agent_exception_after_the_mark_posts_the_failure_line(lt):
    async def _route(message):
        await asyncio.sleep(0.2)
        raise RuntimeError("boom")
    lt.coordinator.route_message.side_effect = _route
    await lt.handle()
    assert lt.channel.send_late_answer.call_args.args[0] == lt.ui("long_turn_failed")
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.FAILED)


async def test_heartbeat_reports_the_clock_step(lt):
    lt.route(result=SmartResponse(text="x"), delay=0.15)
    await lt.handle()
    assert lt.service.heartbeat.await_count >= 1
    assert lt.service.heartbeat.call_args.args == (lt.turn_id, "starting")


async def test_no_turn_id_means_no_long_turn_machinery(lt):
    lt.route(result=SmartResponse(text="old path"), delay=0.0)
    ctx = lt.make_context()
    ctx.metadata.pop("turn_id")
    await lt.handler.handle_message(ctx, lt.channel)
    lt.service.check_retry.assert_not_awaited()
    lt.service.new_clock.assert_not_called()
    lt.channel.send_chunked_message.assert_awaited()


async def test_late_answer_passes_no_consolidation_texts(lt):
    # A stale metadata key no longer reaches the late-answer pair (MEMORY_FACT_CONFIRMATION_RFC §6).
    async def _route(message):
        await asyncio.sleep(0.2)
        return AgentResponse(task_id="t", agent_id="smart", status=AgentStatus.SUCCESS,
                             result=SmartResponse(text="saved"), confidence=1.0,
                             metadata={"consolidation_text": ["fact A", "fact B"]})
    lt.coordinator.route_message.side_effect = _route
    await lt.handle()
    lt.service.save_late_answer.assert_awaited_once()
    assert "consolidation_texts" not in lt.service.save_late_answer.call_args.kwargs


# --- Fix round 1 ---------------------------------------------------------------------


@pytest.mark.slow
async def test_transient_late_answer_write_is_retried(lt):
    # A real LongTurnService over the handler's session store: the mark write succeeds,
    # the late-answer write fails once with a transient gRPC error, then succeeds.
    registry = AsyncMock()
    registry.get = AsyncMock(return_value=None)
    registry.heartbeat = AsyncMock(return_value=False)
    service = LongTurnService(registry=registry, session_store=lt.store)
    service.notice_after_s, service.heartbeat_s = 0.05, 0.02
    lt.handler._long_turns = service
    lt.store.append_messages_batch.side_effect = [None, RuntimeError("503 UNAVAILABLE"), None]
    lt.route(result=SmartResponse(text="late and saved"), delay=0.2)
    await lt.handle()
    assert lt.store.append_messages_batch.await_count == 3   # mark + failed try + late pair
    late = lt.store.append_messages_batch.call_args.kwargs["messages"]
    assert [m.role for m in late] == ["user", "model"]
    assert late[1].parts[0].text == "late and saved"
    lt.channel.send_message.assert_not_awaited()             # no generic error
    registry.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.DONE)


async def test_animation_failure_does_not_break_the_late_answer(lt, monkeypatch):
    real_sleep = asyncio.sleep

    async def sleep(delay, *a, **k):
        if delay == 10:   # the status animation's tick
            raise RuntimeError("animation broke")
        return await real_sleep(delay, *a, **k)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    lt.route(result=SmartResponse(text="delivered anyway"), delay=0.2)
    await lt.handle()
    assert lt.channel.send_late_answer.call_args.args[0] == "delivered anyway"
    lt.channel.send_message.assert_not_awaited()
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.DONE)


async def test_watcher_crash_is_logged_and_the_answer_still_late(lt, monkeypatch):
    from src.handlers import conversation_handler as mod
    errors = []
    monkeypatch.setattr(mod.logger, "error", lambda msg, *a, **k: errors.append(msg % a if a else msg))
    real_ui = lt.handler._ui_string

    def ui(context, message, **fmt):
        if message is UIMessage.LONG_TURN_NOTICE:
            raise RuntimeError("bad locale")
        return real_ui(context, message, **fmt)
    monkeypatch.setattr(lt.handler, "_ui_string", ui)
    lt.route(result=SmartResponse(text="late"), delay=0.2)
    await lt.handle()
    assert lt.channel.send_late_answer.call_args.args[0] == "late"
    assert any("watcher failed" in e for e in errors)


# --- Final review fix wave ------------------------------------------------------------


class _FakeRegistry:
    """In-memory LongTurnRegistry: enough for retry classification end to end."""

    def __init__(self, records=None):
        self.records = dict(records or {})
        self.finished = []

    async def start(self, record):
        self.records[record.turn_id] = record

    async def get(self, turn_id):
        return self.records.get(turn_id)

    async def heartbeat(self, turn_id, step):
        rec = self.records.get(turn_id)
        if rec is not None:
            self.records[turn_id] = rec.model_copy(update={"heartbeat_at": __import__("time").time()})
        return False

    async def finish(self, turn_id, status):
        self.finished.append((turn_id, status))
        rec = self.records.get(turn_id)
        if rec is not None:
            self.records[turn_id] = rec.model_copy(update={"status": status})

    async def list_running(self, user_id):
        return []

    async def request_cancel(self, user_id, turn_id):
        return False


def _real_service(lt, registry):
    service = LongTurnService(registry=registry, session_store=lt.store)
    service.notice_after_s, service.heartbeat_s = 0.05, 0.02
    lt.handler._long_turns = service
    return service


def _fresh_running(turn_id):
    import time as _t
    from src.domain.long_turn import LongTurnRecord
    return LongTurnRecord(turn_id=turn_id, user_id="u", session_id="u:D1", title="t",
                          started_at=_t.time() - 120, heartbeat_at=_t.time())


# C1 ---------------------------------------------------------------------------------


async def test_retry_with_fresh_heartbeat_not_live_here_reports_lost(lt):
    registry = _FakeRegistry({lt.turn_id: _fresh_running(lt.turn_id)})
    _real_service(lt, registry)
    await lt.handle()
    lt.coordinator.route_message.assert_not_awaited()
    assert lt.channel.send_late_answer.call_args.args[0] == lt.ui("long_turn_lost")
    assert registry.finished == [(lt.turn_id, LongTurnStatus.FAILED)]
    # Posted once: a further retry sees FINISHED and stays silent.
    lt.channel.send_late_answer.reset_mock()
    await lt.handle()
    lt.channel.send_late_answer.assert_not_awaited()


async def test_duplicate_delivery_while_the_turn_is_live_here_is_silent(lt):
    registry = _FakeRegistry()
    _real_service(lt, registry)
    lt.route(result=SmartResponse(text="the long answer"), delay=0.3)
    first = asyncio.create_task(lt.handle())
    await asyncio.sleep(0.15)                       # past the mark: the record exists
    assert lt.turn_id in registry.records
    await lt.handle()                               # the duplicate
    assert lt.channel.send_late_answer.await_count == 0
    await first
    assert lt.coordinator.route_message.await_count == 1
    assert [c.args[0] for c in lt.channel.send_late_answer.call_args_list] == ["the long answer"]
    assert registry.finished == [(lt.turn_id, LongTurnStatus.DONE)]


async def test_entry_passes_whether_the_turn_is_live_here(lt):
    await lt.handle()
    assert lt.service.check_retry.call_args.kwargs["live_in_process"] is False


async def test_live_set_is_emptied_after_short_long_and_failed_turns(lt):
    lt.route(result=SmartResponse(text="quick"), delay=0.0)
    await lt.handle()
    assert not lt.handler._live_turns
    lt.route(result=SmartResponse(text="late"), delay=0.2)
    await lt.handle()
    assert not lt.handler._live_turns

    async def boom(message):
        raise RuntimeError("boom before the mark")
    lt.coordinator.route_message.side_effect = boom
    await lt.handle()
    assert not lt.handler._live_turns


# I4 ---------------------------------------------------------------------------------


async def test_check_retry_error_treats_the_event_as_new(lt):
    lt.service.check_retry.side_effect = RuntimeError("firestore down")
    lt.route(result=SmartResponse(text="still answered"), delay=0.0)
    await lt.handle()
    lt.coordinator.route_message.assert_awaited_once()
    lt.channel.send_chunked_message.assert_awaited()
    lt.channel.send_message.assert_not_awaited()


# I5 ---------------------------------------------------------------------------------


async def test_failed_long_turn_closes_the_question_in_history(lt):
    lt.route(status=AgentStatus.FAILED, delay=0.2)
    await lt.handle()
    kw = lt.service.save_late_answer.call_args.kwargs
    assert kw["history_text"] == lt.ui("long_turn_failed")
    assert "find me flights" in kw["note_text"]
    assert kw["session_id"] == "u:D1" and kw["owner_id"] == "u"


async def test_cancelled_long_turn_closes_the_question_in_history(lt):
    lt.service.heartbeat.return_value = True
    lt.route(result=SmartResponse(text="never"), delay=5.0)
    await lt.handle()
    kw = lt.service.save_late_answer.call_args.kwargs
    assert kw["history_text"] == lt.ui("long_turn_cancelled")
    assert "find me flights" in kw["note_text"]


async def test_lost_long_turn_closes_the_question_in_history(lt):
    lt.service.check_retry.return_value = RetryVerdict.STALE
    await lt.handle()
    kw = lt.service.save_late_answer.call_args.kwargs
    assert kw["history_text"] == lt.ui("long_turn_lost")
    assert "find me flights" in kw["note_text"]


async def test_closing_pair_save_failure_still_posts_the_line(lt):
    lt.service.save_late_answer.side_effect = RuntimeError("firestore down")
    lt.route(status=AgentStatus.FAILED, delay=0.2)
    await lt.handle()
    assert lt.channel.send_late_answer.call_args.args[0] == lt.ui("long_turn_failed")
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.FAILED)
    lt.channel.send_message.assert_not_awaited()


# I6 ---------------------------------------------------------------------------------


async def test_delivery_failure_keeps_the_answer_in_history_and_posts_the_failure_line(lt):
    order = []
    lt.service.save_late_answer.side_effect = lambda **kw: order.append("save")

    async def send(text, *a, **k):
        order.append(("send", text))
        if text == "the long answer":
            raise RuntimeError("slack down")
    lt.channel.send_late_answer.side_effect = send
    lt.route(result=SmartResponse(text="the long answer"), delay=0.2)
    await lt.handle()
    assert order[0] == "save"                                     # persisted before delivery
    assert lt.service.save_late_answer.call_args.kwargs["history_text"] == "the long answer"
    assert ("send", lt.ui("long_turn_failed")) in order
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.FAILED)
    lt.channel.send_message.assert_not_awaited()                  # no generic in-thread error


async def test_delivery_and_failure_line_both_failing_still_closes_the_record(lt):
    lt.channel.send_late_answer.side_effect = RuntimeError("slack down")
    lt.route(result=SmartResponse(text="the long answer"), delay=0.2)
    await lt.handle()
    lt.service.save_late_answer.assert_awaited_once()
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.FAILED)
    assert not lt.handler._live_turns


# M4 ---------------------------------------------------------------------------------


async def test_mark_gets_the_turn_start_time(lt):
    import time as _t
    before = _t.time()
    lt.route(result=SmartResponse(text="late"), delay=0.2)
    await lt.handle()
    started_at = lt.service.mark.call_args.kwargs["started_at"]
    assert before <= started_at <= before + 0.05   # the turn's start, not the 50 ms mark


# M5 ---------------------------------------------------------------------------------


async def test_late_answer_link_is_fetched_once_and_passed_in(lt):
    lt.route(result=SmartResponse(text="ans"), delay=0.2)
    await lt.handle()
    lt.channel.message_link.assert_awaited_once()
    assert lt.channel.send_late_answer.call_args.kwargs["link"] == "https://example.invalid/msg"
    assert "https://example.invalid/msg" in lt.service.save_late_answer.call_args.kwargs["note_text"]


# Tails: delivery after the answer, live-set leaks, user-local time ---------------------


async def test_delivery_item_failing_after_the_answer_is_not_a_failed_turn(lt):
    from src.domain.agent import DeliveryItem

    async def _route(message):
        await asyncio.sleep(0.2)
        return AgentResponse(
            task_id="t", agent_id="smart", status=AgentStatus.SUCCESS,
            result=SmartResponse(text="the long answer"), confidence=1.0, metadata={},
            delivery_items=[DeliveryItem(type="message", data={"text": "extra"})],
        )
    lt.coordinator.route_message.side_effect = _route
    lt.channel.send_message.side_effect = RuntimeError("slack down")
    await lt.handle()
    texts = [c.args[0] for c in lt.channel.send_late_answer.call_args_list]
    assert texts == ["the long answer"]                       # no failed line under the answer
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.DONE)


async def test_rich_content_failing_after_the_answer_is_not_a_failed_turn(lt):
    lt.handler._deliver_rich_content = AsyncMock(side_effect=RuntimeError("render down"))
    from src.domain.messaging import RichContent
    structured = RichContent(content_type="table", data={"rows": []}, fallback_text="fb")
    lt.route(result=SmartResponse(text="the long answer", structured_data=structured), delay=0.2)
    await lt.handle()
    texts = [c.args[0] for c in lt.channel.send_late_answer.call_args_list]
    assert texts == ["the long answer"]
    lt.service.finish.assert_awaited_with(lt.turn_id, LongTurnStatus.DONE)


async def test_live_set_is_emptied_when_the_prefix_lookup_raises(lt):
    real = lt.handler._ui_string

    def ui(context, message, **fmt):
        if message is UIMessage.LATE_ANSWER_PREFIX:
            raise RuntimeError("no prefix")
        return real(context, message, **fmt)
    lt.handler._ui_string = ui
    lt.route(result=SmartResponse(text="late"), delay=0.2)
    await lt.handle()
    assert not lt.handler._live_turns


async def test_live_set_is_emptied_when_a_marked_turn_is_cancelled_while_the_record_is_closing(lt):
    gate = asyncio.Event()
    started = asyncio.Event()

    async def hang(*a, **k):
        started.set()
        await gate.wait()
    lt.service.finish.side_effect = hang
    lt.route(result=SmartResponse(text="late"), delay=0.2)
    task = asyncio.create_task(lt.handle())
    await asyncio.wait_for(started.wait(), 5)
    assert lt.turn_id in lt.handler._live_turns
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not lt.handler._live_turns


@pytest.mark.parametrize("zone,instant", [
    ("Europe/Lisbon", "2026-01-15T12:34:00+00:00"),
    ("Europe/Lisbon", "2026-07-15T12:34:00+00:00"),
    ("Europe/Kyiv", "2026-01-15T12:34:00+00:00"),
    ("Not/AZone", "2026-01-15T12:34:00+00:00"),
    ("", "2026-01-15T12:34:00+00:00"),
])
async def test_asked_at_is_the_users_local_time(lt, zone, instant):
    from datetime import datetime, timezone as dtz
    from zoneinfo import ZoneInfo
    moment = datetime.fromisoformat(instant)
    try:
        expected = moment.astimezone(ZoneInfo(zone)).strftime("%H:%M")
    except Exception:
        expected = moment.astimezone(dtz.utc).strftime("%H:%M")
    lt.handler.agent_factory.user_repo.get_user = AsyncMock(
        return_value=SimpleNamespace(config=SimpleNamespace(timezone=zone)))
    context = lt.make_context()
    context.metadata["event_time"] = moment.timestamp()
    await lt.handler._close_long_turn_in_session(context, lt.service, None, "answer")
    note = lt.service.save_late_answer.call_args.kwargs["note_text"]
    assert expected in note
