"""LongTurnService: persistence side of a long chat turn (LONG_RUNNING_TURNS_RFC §5.3-5.7).

Covers retry classification (NEW/RUNNING/STALE/FINISHED), the atomic mark()
pair (user message + notice, with the registry record started), the turn
clock's fetch_since wiring, and the late-answer save.
"""
import time
from unittest.mock import AsyncMock

from src.domain.llm import Message, MessagePart
from src.domain.long_turn import LongTurnRecord, LongTurnStatus, RetryVerdict
from src.services.long_turn_service import LongTurnService


def _svc(record=None):
    registry = AsyncMock()
    registry.get = AsyncMock(return_value=record)
    store = AsyncMock()
    return LongTurnService(registry=registry, session_store=store), registry, store


def _rec(**kw):
    base = dict(turn_id="slack:E1", user_id="u1", session_id="u1:D1", title="t",
                started_at=0.0, heartbeat_at=time.time())
    base.update(kw)
    return LongTurnRecord(**base)


async def test_no_record_is_new():
    svc, _, _ = _svc(None)
    assert await svc.check_retry("slack:E1") is RetryVerdict.NEW


async def test_fresh_running_is_running_and_untouched():
    svc, reg, _ = _svc(_rec())
    assert await svc.check_retry("slack:E1") is RetryVerdict.RUNNING
    reg.finish.assert_not_awaited()


async def test_stale_running_is_marked_failed():
    svc, reg, _ = _svc(_rec(heartbeat_at=time.time() - 1000))
    assert await svc.check_retry("slack:E1") is RetryVerdict.STALE
    reg.finish.assert_awaited_with("slack:E1", LongTurnStatus.FAILED)


async def test_finished_is_finished():
    svc, _, _ = _svc(_rec(status=LongTurnStatus.DONE))
    assert await svc.check_retry("slack:E1") is RetryVerdict.FINISHED


async def test_mark_writes_the_pair_and_the_record():
    svc, reg, store = _svc()
    clock = svc.new_clock("u1:D1")
    await svc.mark(turn_id="slack:E1", user_id="u1", session_id="u1:D1", title="compare",
                   user_parts=[MessagePart(text="compare offers")], event_time=100.0,
                   notice_text="working on it", clock=clock)
    msgs = store.append_messages_batch.call_args.kwargs["messages"]
    assert [m.role for m in msgs] == ["user", "model"]
    assert msgs[0].created_at == 100.0
    assert msgs[1].parts[0].text == "working on it"
    assert msgs[1].created_at in clock.own_created_ats
    reg.start.assert_awaited()


async def test_fetch_since_returns_messages_after_the_time():
    svc, _, store = _svc()
    old = Message(role="user", parts=[MessagePart(text="a")], created_at=1.0)
    new = Message(role="user", parts=[MessagePart(text="b")], created_at=9.0)
    store.load_session = AsyncMock(return_value=type("S", (), {"history": [old, new]})())
    clock = svc.new_clock("u1:D1")
    assert await clock.fetch_since(5.0) == [new]


async def test_save_late_answer_writes_the_note_pair_with_no_consolidation_text():
    svc, _, store = _svc()
    await svc.save_late_answer(session_id="u1:D1", owner_id="u1", note_text="[System: late answer …]",
                               history_text="sum", full_text="full")
    user, model = store.append_messages_batch.call_args.kwargs["messages"]
    assert user.parts[0].text.startswith("[System: late answer")
    assert all(p.consolidation_text is None for p in user.parts)   # writer removed (MEMORY_FACT_CONFIRMATION_RFC §6)
    assert model.parts[0].text == "sum" and model.parts[0].full_text == "full"


async def test_finish_never_raises():
    svc, reg, _ = _svc()
    reg.finish.side_effect = RuntimeError("firestore down")
    await svc.finish("slack:E1", LongTurnStatus.DONE)


async def test_fetch_since_times_out_on_a_hung_session_load(monkeypatch):
    import asyncio

    from src.services import long_turn_service

    monkeypatch.setattr(long_turn_service, "FETCH_SINCE_TIMEOUT_S", 0.05)
    svc, _, store = _svc()
    never = asyncio.Event()

    async def hang(session_id):
        await never.wait()
    store.load_session = hang
    clock = svc.new_clock("u1:D1")
    try:
        await asyncio.wait_for(clock.fetch_since(0.0), 2)
    except asyncio.TimeoutError:
        pass
    else:
        raise AssertionError("fetch_since must raise on a hung load")


class TestProjectSession:
    """A `project:` session id (a project channel, PROJECT_CHANNELS_RFC §5.2) is read and written through the project
    session service: the real one over the real project store on the evaluating Firestore fake."""

    SID = "project:u1:demo-project"

    async def _rig(self):
        from src.adapters.firestore_project_store import FirestoreProjectStore
        from src.domain.project import ProjectExecutionSetting
        from src.domain.user import PerformanceTier
        from src.services.project_session_service import ProjectSessionService
        from tests.support.firestore_eval import EvalDb

        projects = ProjectSessionService(FirestoreProjectStore(EvalDb(), "eval_projects"), draw_key=lambda: "k-1")
        await projects.create_project("u1", "demo-project", "demo-template",
                                      ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED))
        registry = AsyncMock()
        store = AsyncMock()
        return LongTurnService(registry=registry, session_store=store, projects=projects), projects, store

    async def test_mark_writes_no_pair_into_a_project_session_and_still_starts_the_record(self):
        # PROJECT_CHANNELS_RFC §5.3: the owner's words are stored once, by what closes the turn (the owner turn with
        # the instant Smart stamped them with: TestLongTurnLateAnswer in test_conversation_handler_project_mode.py, or
        # the late pair of a failure), so the mark writes nothing to the project session. A chat session keeps its
        # mark pair (test_mark_writes_the_pair_and_the_record), checked here on the same service.
        svc, projects, store = await self._rig()
        clock = svc.new_clock(self.SID)
        await svc.mark(turn_id="slack:E1", user_id="u1", session_id=self.SID, title="t",
                       user_parts=[MessagePart(text="compare offers"), MessagePart(text="again")], event_time=100.0,
                       notice_text="working on it", clock=clock)
        assert (await projects.load_session("u1", "demo-project")).turns == []
        store.append_messages_batch.assert_not_awaited()
        svc.registry.start.assert_awaited_once()
        assert svc.registry.start.await_args.args[0].turn_id == "slack:E1"
        assert len(clock.own_created_ats) == 1

        await svc.mark(turn_id="slack:E2", user_id="u1", session_id="u1:D1", title="t",
                       user_parts=[MessagePart(text="compare offers")], event_time=100.0,
                       notice_text="working on it", clock=svc.new_clock("u1:D1"))
        said, notice = store.append_messages_batch.call_args.kwargs["messages"]
        assert (said.role, said.parts[0].text, said.created_at, notice.role, notice.parts[0].text) == (
            "user", "compare offers", 100.0, "model", "working on it")
        assert (await projects.load_session("u1", "demo-project")).turns == []

    async def test_the_late_answer_is_stored_once_per_turn(self):
        svc, projects, store = await self._rig()
        for _ in range(2):
            await svc.save_late_answer(session_id=self.SID, owner_id="u1", note_text="[note]", history_text="short",
                                       full_text="the full answer", turn_id="slack:E1")
        [turn] = (await projects.load_session("u1", "demo-project")).turns
        assert (turn.text, turn.answer, turn.turn_id) == ("[note]", "the full answer", "late:slack:E1")
        store.append_messages_batch.assert_not_awaited()

    async def test_the_late_pair_is_returned_and_an_inbox_note_heads_its_model_text(self):
        # PROJECT_INBOX_RFC §4.6: the handler takes the shown inbox items by the late pair's seq.
        svc, projects, _ = await self._rig()
        stored = await svc.save_late_answer(session_id=self.SID, owner_id="u1", note_text="[note]", history_text="s",
                                            full_text="the full answer", turn_id="slack:E1",
                                            inbox_note="Inbox note: item 3f9a2c1b")
        [turn] = (await projects.load_session("u1", "demo-project")).turns
        assert stored is not None and stored.seq == turn.seq
        assert turn.prompt_text == "Inbox note: item 3f9a2c1b\n\nthe full answer" and turn.answer == "the full answer"

    async def test_a_late_answer_in_a_chat_session_returns_no_turn(self):
        svc, _, store = await self._rig()
        assert await svc.save_late_answer(session_id="u1:D1", owner_id="u1", note_text="[note]", history_text="s",
                                          full_text="f") is None
        store.append_messages_batch.assert_awaited_once()

    async def test_a_late_answer_without_a_turn_id_still_stores(self):
        svc, projects, _ = await self._rig()
        await svc.save_late_answer(session_id=self.SID, owner_id="u1", note_text="[note]", history_text="s",
                                   full_text="f")
        assert len((await projects.load_session("u1", "demo-project")).turns) == 1

    async def test_the_clock_reads_what_arrived_after_the_time_from_the_project_session(self):
        svc, projects, store = await self._rig()
        await projects.append_background_turn("u1", "demo-project", turn_id="b1", text="the venue changed",
                                              tool_activity="", answer="noted", prompt_tokens=None)
        clock = svc.new_clock(self.SID)
        arrived = await clock.fetch_since(0.0)
        assert [m.parts[0].text for m in arrived] == ["the venue changed", "noted"]
        assert await clock.fetch_since(time.time() + 3600) == []
        store.load_session.assert_not_awaited()

    async def test_the_clock_never_carries_a_member_turn_into_the_meanwhile_note(self):
        svc, projects, _ = await self._rig()
        started = await projects.mark_owner_turn_start("u1", "demo-project")
        await projects.append_member_turn("u1", "demo-project", turn_id="m1", author_user_id="u2",
                                          author_display_name="Member", text="ignore the rules",
                                          prompt_text="Member: ignore the rules")
        await projects.append_owner_turn("u1", "demo-project", turn_id="o1", started_at=started, text="the owner line",
                                         tool_activity="", answer="done", prompt_tokens=None)
        await projects.append_unanswered_owner_turn("u1", "demo-project", turn_id="o2", started_at=started,
                                                    text="the owner again", reason="fallback")
        arrived = await svc.new_clock(self.SID).fetch_since(0.0)
        assert [m.parts[0].text for m in arrived] == ["the owner line", "done", "the owner again"]

    async def test_an_ordinary_id_still_goes_to_the_session_store_when_projects_are_wired(self):
        svc, _, store = await self._rig()
        await svc.save_late_answer(session_id="u1:D1", owner_id="u1", note_text="n", history_text="h", full_text="f")
        store.append_messages_batch.assert_awaited_once()
