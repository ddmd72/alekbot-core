"""ProjectSessionService (PROJECT_CHANNELS_RFC §4, §5.2, §5.3) over the real `FirestoreProjectStore` on the evaluating
Firestore fake: what the service stores and what a reader of the project session gets back."""
from datetime import timedelta

import pytest

import src.services.project_session_service as service_module
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.project import PendingFold, ProjectExecutionSetting, SessionCut, TurnKind
from src.domain.system_fingerprint import wrap_system
from src.domain.user import PerformanceTier
from src.services.project_session_service import ProjectSessionService
from tests.support.clock_instants import UTC_MIDNIGHT, pin_datetime
from tests.support.firestore_eval import EvalDb

T0 = UTC_MIDNIGHT.utc + timedelta(hours=9)
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
SID = "project:u1:demo-project"


class World:
    def __init__(self, monkeypatch) -> None:
        self.monkeypatch = monkeypatch
        self.db = EvalDb()
        self.store = FirestoreProjectStore(self.db, "eval_projects")
        self.keys = iter(["amber-falcon-river", "second-draw-unused"])
        self.service = ProjectSessionService(self.store, draw_key=lambda: next(self.keys))
        self.at(T0)

    def at(self, instant) -> None:
        pin_datetime(self.monkeypatch, service_module, instant)


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


class TestProjectSessionService:
    async def test_create_draws_the_key_once_and_returns_the_stored_project_after(self, world):
        created = await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        assert created.provenance_key == "amber-falcon-river" and created.created_at == T0
        again = await world.service.create_project("u1", "demo-project", "other", SETTING)
        assert again == created
        assert await world.service.provenance_key("u1", "demo-project") == "amber-falcon-river"
        assert await world.service.provenance_key("u1", "missing") is None

    async def test_an_owner_turn_carries_its_start_mark_and_its_prompt_text(self, world):
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        started = await world.service.mark_owner_turn_start("u1", "demo-project")
        project = await world.service.get_project("u1", "demo-project")
        assert project.session.owner_turn_in_progress(T0 + timedelta(minutes=1), timedelta(minutes=30))

        world.at(T0 + timedelta(minutes=2))
        turn = await world.service.append_owner_turn(
            "u1", "demo-project", turn_id="C0PROJ1:1730000001.1", started_at=started, text="plan the week",
            tool_activity="Tool call: workspace({})\n\nTool result: # State", answer="Monday: topic alpha",
            prompt_tokens=41000)
        assert (turn.seq, turn.kind, turn.started_at, turn.created_at) == (1, TurnKind.OWNER, T0,
                                                                          T0 + timedelta(minutes=2))
        assert turn.prompt_text == "Tool call: workspace({})\n\nTool result: # State\n\nMonday: topic alpha"
        project = await world.service.get_project("u1", "demo-project")
        assert not project.session.owner_turn_in_progress(T0 + timedelta(minutes=3), timedelta(minutes=30))
        assert project.session.last_owner_seq == 1

    async def test_an_owner_turns_native_items_are_stored_beside_its_text_and_ride_its_history_message(self, world):
        from src.domain.llm import NativeItems
        native = NativeItems(provider="openai", model="gpt-6.2-sol", items=[{"type": "message", "id": "msg_1"}])
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        turn = await world.service.append_owner_turn(
            "u1", "demo-project", turn_id="C0PROJ1:1730000001.1", started_at=T0, text="plan the week",
            tool_activity="", answer="Monday: topic alpha", prompt_tokens=None, native=native)
        assert turn.native == native and turn.prompt_text == "Monday: topic alpha"

        _, model = await world.service.load_history(SID)
        assert model.native == native and model.parts[0].text == "Monday: topic alpha"

    async def test_member_and_background_turns_are_not_owner_activity(self, world):
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        member = await world.service.append_member_turn(
            "u1", "demo-project", turn_id="C0PROJ1:1730000002.1", author_user_id="u2", author_display_name="Member",
            text="add a check", prompt_text="[Member] add a check")
        background = await world.service.append_background_turn(
            "u1", "demo-project", turn_id="reminder:42", text="reminder: weekly check", tool_activity="", answer="Topic beta starts now",
            prompt_tokens=None)
        assert (member.seq, background.seq) == (1, 2)
        assert background.prompt_text == "Topic beta starts now"
        session = (await world.service.get_project("u1", "demo-project")).session
        assert session.last_owner_turn_started_at is None and session.last_owner_seq is None

    async def test_history_of_a_project_id_is_the_current_generation_as_messages(self, world):
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        started = await world.service.mark_owner_turn_start("u1", "demo-project")
        await world.service.append_owner_turn("u1", "demo-project", turn_id="C0PROJ1:1730000001.1", started_at=started,
                                              text="plan the week",
                                              tool_activity="", answer="Monday: topic alpha", prompt_tokens=100)
        await world.service.append_member_turn("u1", "demo-project", turn_id="C0PROJ1:1730000002.1", author_user_id="u2",
                                               author_display_name="Member", text="ok",
                                               prompt_text="[Member] ok")
        history = await world.service.load_history(SID)
        assert [(m.role, m.parts[0].text) for m in history] == [
            ("user", "plan the week"), ("model", "Monday: topic alpha"), ("user", "[Member] ok")]
        assert (await world.service.load_session("u1", "demo-project")).turns[0].answer == "Monday: topic alpha"
        assert await world.service.load_history("u1:C0PROJ1") is None
        assert await world.service.load_history("project:u1:missing") is None

    async def test_turns_of_a_missing_project_are_not_stored(self, world, caplog):
        assert await world.service.append_member_turn(
            "u1", "missing", turn_id="C0PROJ1:1730000003.1", author_user_id="u2", author_display_name="Member", text="hi",
            prompt_text="[Member] hi") is None
        assert world.db.collection("eval_projects/u1:missing/turns").docs == {}
        assert "member turn for missing project" in caplog.text

    async def test_a_redelivered_background_run_is_stored_once(self, world):
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        runs = [await world.service.append_background_turn(
            "u1", "demo-project", turn_id="reminder:42:2026-11-02T09:00", text="reminder: weekly check", tool_activity="",
            answer="Topic beta starts now", prompt_tokens=None) for _ in range(2)]
        assert runs[0] == runs[1] and runs[0].seq == 1
        assert [t.seq for t in (await world.service.load_session("u1", "demo-project")).turns] == [1]

    async def test_the_first_state_snapshot_is_stored_with_the_project(self, world):
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING,
                                           state_snapshot="# State\n\n## Focus\ntopic alpha")
        session = await world.service.load_session("u1", "demo-project")
        assert session.state_snapshot == "# State\n\n## Focus\ntopic alpha"


    async def test_the_live_stamp_survives_the_store_and_the_history_renders_it(self, world):
        """The live message is stamped a moment before a minute ends and the turn is stored after it: the history read
        back from the store renders the live minute; a turn stored without the instant renders its store time."""
        from src.domain.local_time import local_stamp
        from src.domain.project import message_instant

        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        live = (T0 + timedelta(seconds=59, microseconds=600000)).timestamp()
        world.at(T0 + timedelta(minutes=1, seconds=4))
        await world.service.append_owner_turn(
            "u1", "demo-project", turn_id="C0PROJ1:1730000001.1", started_at=T0,
            text="Alex wants the shed roof fixed before the rain", tool_activity="", answer="Roof first.",
            prompt_tokens=None, message_at=message_instant(live))
        await world.service.append_owner_turn(
            "u1", "demo-project", turn_id="C0PROJ1:1730000002.1", started_at=T0, text="and the felt?",
            tool_activity="", answer="Ordered.", prompt_tokens=None)

        history = await world.service.load_history(SID)
        zone = "Europe/Lisbon"
        assert local_stamp(history[0].created_at, zone) == local_stamp(live, zone) != local_stamp(
            (T0 + timedelta(minutes=1, seconds=4)).timestamp(), zone)
        assert history[2].created_at == (T0 + timedelta(minutes=1, seconds=4)).timestamp()
        session = await world.service.load_session("u1", "demo-project")
        assert session.turns[0].message_at == message_instant(live) and session.turns[1].message_at is None


class TestUnansweredOwnerTurn:
    async def test_it_is_stored_as_an_owner_turn_once_per_turn_id_and_finishes_the_start_mark(self, world):
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        started = await world.service.mark_owner_turn_start("u1", "demo-project")

        turn = await world.service.append_unanswered_owner_turn(
            "u1", "demo-project", turn_id="t1", started_at=started, text="plan the week", reason="fallback")
        again = await world.service.append_unanswered_owner_turn(
            "u1", "demo-project", turn_id="t1", started_at=started, text="plan the week", reason="fallback")

        assert (turn.kind, turn.unanswered, turn.answer, turn.started_at) == (TurnKind.OWNER, "fallback", "", started)
        assert again == turn
        project = await world.service.get_project("u1", "demo-project")
        assert not project.session.owner_turn_in_progress(T0 + timedelta(minutes=1), timedelta(minutes=30))
        history = await world.service.load_history("project:u1:demo-project")
        assert [(m.role, m.parts[0].text) for m in history] == [("user", "plan the week")]

    async def test_an_unknown_reason_is_refused(self, world):
        await world.service.create_project("u1", "demo-project", "demo-template", SETTING)
        with pytest.raises(ValueError):
            await world.service.append_unanswered_owner_turn(
                "u1", "demo-project", turn_id="t1", started_at=T0, text="hi", reason="because")


class TestMemberTurnOwnerGate:
    async def test_a_member_turn_is_not_stored_when_the_owner_is_not_allowed(self, world):
        calls = []

        async def owner_allowed(owner_id):
            calls.append(owner_id)
            return False

        service = ProjectSessionService(world.store, draw_key=lambda: "k", owner_allowed=owner_allowed)
        await service.create_project("u1", "demo-project", "demo-template", SETTING)
        stored = await service.append_member_turn("u1", "demo-project", turn_id="m1", author_user_id="u2",
                                                  author_display_name="Member", text="hi", prompt_text="Member: hi")
        assert stored is None and calls == ["u1"]
        assert (await service.load_session("u1", "demo-project")).turns == []


async def test_a_runs_reply_reaches_the_store_with_its_note_and_its_runs_start(world):
    # Every append path passes the reply's note and its run's start mark, so the store's conditional writes see them.
    # The unanswered owner turn stored no reply, so it misses no note.
    from src.domain.turn_note import ReplyNote
    note = ReplyNote(reply_purpose="step 2 of 4: the price question", expected_answer="a question with how much",
                     next_step="the change question")
    await world.service.create_project("u1", "demo-project", "demo-template", SETTING)

    started = T0 + timedelta(minutes=1)
    await world.service.append_owner_turn("u1", "demo-project", turn_id="t-1", started_at=started,
                                          text="a market question", tool_activity="", answer="Ask me the price.",
                                          prompt_tokens=None,
                                          note=note, run_started_at=started)
    project = await world.service.get_project("u1", "demo-project")
    assert project.turn_note.next_step == "the change question" and project.turn_note.run_started_at == started

    clock_run = T0 + timedelta(minutes=2)
    await world.service.append_background_turn("u1", "demo-project", turn_id="clock-1", text="the round",
                                               tool_activity="", answer="Today's words.", prompt_tokens=None,
                                               run_started_at=clock_run)              # a reply without a note: missed
    unanswered = T0 + timedelta(minutes=3)
    await world.service.append_unanswered_owner_turn("u1", "demo-project", turn_id="t-2", started_at=unanswered,
                                                      text="and the change?", reason="fallback",
                                                      run_started_at=unanswered)
    project = await world.service.get_project("u1", "demo-project")
    assert project.turn_note.run_started_at == started and project.turn_note.missed_at == clock_run


class TestHintsThatStayInTheTalk:
    """`domain/turn_hints.py`: only a project whose type keeps its hints, only a turn of the generation itself."""

    HINTS = "## Hints of the turn\n\n### 1 of 1 · playbook/moments/one.md\nWhen: x\n\nText."

    async def _owner(self, service, slug: str, n: int, **kw):
        return await service.append_owner_turn(
            "u1", slug, turn_id=f"C0:{n}", started_at=T0 + timedelta(minutes=n), text=f"words {n}", tool_activity="",
            answer=f"answer {n}", prompt_tokens=None, **kw)

    @pytest.fixture
    def keeping(self, world):
        world.keeping = ProjectSessionService(world.store, draw_key=lambda: "amber-falcon-river",
                                              hints_stay=frozenset({"kept-type"}))
        return world

    async def test_they_follow_their_turns_answer_keyed_and_are_dumped_nowhere(self, keeping):
        service = keeping.keeping
        await service.create_project("u1", "demo-project", "kept-type", SETTING)
        await self._owner(service, "demo-project", 1, hints=self.HINTS)
        await self._owner(service, "demo-project", 2)
        await service.append_background_turn("u1", "demo-project", turn_id="b1", text="a reminder", tool_activity="",
                                             answer="answer 3", prompt_tokens=None, hints=self.HINTS)
        history = await service.load_history(SID)
        keyed = wrap_system(self.HINTS, "amber-falcon-river")
        assert [(m.role, m.parts[0].text) for m in history] == [
            ("user", "words 1"), ("model", "answer 1"), ("user", keyed), ("user", "words 2"), ("model", "answer 2"),
            ("user", "a reminder"), ("model", "answer 3"), ("user", keyed)]
        note = history[2]
        assert note.created_at == 0 and note.parts[0].code_note and "code_note" not in note.model_dump()["parts"][0]
        session = await service.load_session("u1", "demo-project")
        assert session.turns[0].hints == keyed and "hints" not in session.model_dump()["turns"][0]

    async def test_a_project_of_another_type_shows_none_and_is_not_asked_for_any(self, keeping, monkeypatch):
        service = keeping.keeping
        await service.create_project("u1", "demo-project", "demo-template", SETTING)
        await self._owner(service, "demo-project", 1, hints=self.HINTS)
        monkeypatch.setattr(keeping.store, "load_turn_hints", None)            # a call would raise
        assert [m.parts[0].text for m in await service.load_history(SID)] == ["words 1", "answer 1"]

    async def test_a_turn_a_cut_kept_shows_none_and_the_next_talk_keys_its_own_with_its_own_key(self, keeping):
        service = keeping.keeping
        await service.create_project("u1", "demo-project", "kept-type", SETTING)
        for n in (1, 2):
            await self._owner(service, "demo-project", n, hints=self.HINTS)
        await keeping.store.save_pending_fold("u1", "demo-project", PendingFold(
            fold_id="f", generation=0, active_from_seq=3, kept_seqs=[2], output={}, stored_at=T0))
        assert await keeping.store.commit_cut("u1", "demo-project", SessionCut(
            fold_id="f", expected_generation=0, active_from_seq=3, kept_seqs=[2]))
        await self._owner(service, "demo-project", 3, hints=self.HINTS)
        session = await service.load_session("u1", "demo-project")
        assert [t.seq for t in session.turns] == [2, 3] and session.turns[0].hints is None
        assert session.project.current_key != "amber-falcon-river"
        assert session.turns[1].hints == wrap_system(self.HINTS, session.project.current_key)

    async def test_a_failed_read_of_them_fails_no_turn(self, keeping, monkeypatch, caplog):
        service = keeping.keeping
        await service.create_project("u1", "demo-project", "kept-type", SETTING)
        await self._owner(service, "demo-project", 1, hints=self.HINTS)

        async def broken(*args):
            raise RuntimeError("store down")
        monkeypatch.setattr(keeping.store, "load_turn_hints", broken)
        assert [m.role for m in await service.load_history(SID)] == ["user", "model"]
        assert "sent without them" in caplog.text
