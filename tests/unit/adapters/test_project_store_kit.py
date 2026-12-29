"""ProjectStorePort kit (PROJECT_CHANNELS_RFC §5.2, §5.5): the docstring of `src/ports/project_store_port.py` checked
against `FirestoreProjectStore` on `kit_db`, with the index refusal ON (the user listing is one equality). Assertions are
on the raw stored documents and on what the store returns.

Interleavings are forced with `Rendezvous` on the store's transactional record read (`_read_record`): every party has
read the record before any commits, so the losers' commits conflict and re-run on the record the winner wrote.
"""
import asyncio
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import src.adapters.firestore_project_store as store_module
from src.adapters.firestore_project_store import FirestoreProjectStore, split_utf8
from src.domain.exceptions import ProjectContentTooLarge, ProjectSessionOvertaken
from src.domain.llm import NativeItems
from src.domain.project import (
    AttachedModule,
    FoldBaseline,
    ModuleAttach,
    FoldPathRecord,
    PendingFold,
    Project,
    ProjectArchive,
    ProjectExecutionSetting,
    ProjectSessionState,
    ProjectTurnDraft,
    RequestFrame,
    SessionCut,
    SnapshotReplace,
    TurnKind,
    children_digest,
    history_order,
    prefix_key,
)
from src.domain.project_fold_pass import AskedRequest, PassRequest
from src.domain.project_mode import ProjectModeEntry
from src.domain.project_spend import DaySpend, ProjectBillingTag, ProjectSpendKind
from src.domain.subproject import (
    StructureChange,
    StructureEvent,
    StructureEventKind,
    StructureOutcome,
    Subproject,
    SubprojectClose,
    SubprojectSummary,
)
from src.domain.turn_note import standing_silence
from src.domain.user import PerformanceTier
from tests.support.redelivery_world import Rendezvous, require

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
PROJECTS = "eval_projects"
REC = "u1:demo-project"
T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
# Multi-byte text (2-, 3- and 4-byte characters), so a chunk boundary falls inside a character unless the split backs off.
WIDE = "Texto de exemplo — çãõ 🙂 "


def _project(slug: str = "demo-project", user_id: str = "u1", created_at: datetime = T0, **over) -> Project:
    fields = dict(template="demo-template", execution=SETTING, provenance_key="amber-falcon-river")
    fields.update(over)
    return Project(user_id=user_id, slug=slug, created_at=created_at, **fields)


def _owner(text: str = "plan the week", started_at: datetime = T0, **over) -> ProjectTurnDraft:
    fields = dict(kind=TurnKind.OWNER, created_at=started_at + timedelta(seconds=30), started_at=started_at, text=text,
                  tool_activity="Tool call: workspace({})\n\nTool result: # State", answer="Monday: topic alpha",
                  prompt_text="Tool call: workspace({})\n\nTool result: # State\n\nMonday: topic alpha", prompt_tokens=41000)
    fields.update(over)
    return ProjectTurnDraft(**fields)


def _member(text: str = "add a check on Friday") -> ProjectTurnDraft:
    return ProjectTurnDraft(kind=TurnKind.MEMBER, created_at=T0, text=text, prompt_text=f"[Member] {text}",
                            author_user_id="u2", author_display_name="Member")


def _background(text: str = "reminder: weekly check") -> ProjectTurnDraft:
    return ProjectTurnDraft(kind=TurnKind.BACKGROUND, created_at=T0, text=text, answer="Topic beta starts now",
                            prompt_text="Topic beta starts now", prompt_tokens=39000)


def _frame(owner_seq: int, system_prompt: str = "You are Alek.") -> RequestFrame:
    return RequestFrame(owner_seq=owner_seq, provider="claude", model="claude-opus-5-5", thinking_effort="medium",
                        system_prompt=system_prompt, tools=[{"name": "workspace", "parameters": {"type": "object"}}],
                        response_schema={"type": "object", "properties": {"full_response": {"type": "string"}}},
                        saved_at=T0)


class Kit:
    def __init__(self, kit_db, chunk_bytes: int = 800_000) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={PROJECTS: "development_projects"})
        self.store = FirestoreProjectStore(self.db, PROJECTS, chunk_bytes=chunk_bytes)

    @property
    def records(self) -> dict:
        return self.db.collection(PROJECTS).docs

    def turns(self, rec: str = REC) -> dict:
        return self.db.collection(f"{PROJECTS}/{rec}/turns").docs

    def chunks(self, path: str) -> dict:
        return self.db.collection(f"{PROJECTS}/{REC}/{path}/chunks").docs


@pytest.fixture
def kit(kit_db):
    return Kit(kit_db)


async def _seed(kit: Kit, **over) -> Project:
    project = _project(**over)
    require(await kit.store.create_project(project), "the project was created")
    return project


# ------------------------------------------------------------------------------------------------ the record

async def test_record_round_trips_every_field_and_create_is_create_only(kit):
    project = _project(bound_channel="C0PROJ1",
                       session=ProjectSessionState(generation=2, active_from_seq=5, kept_seqs=[2], next_seq=8,
                                                   last_owner_turn_started_at=T0 + timedelta(minutes=9),
                                                   last_finished_owner_turn_started_at=T0, last_owner_seq=7),
                       pending_fold_id="fold-a")
    assert await kit.store.create_project(project, state_snapshot="# State") is True
    assert await kit.store.get_project("u1", "demo-project") == project
    assert kit.records[REC]["execution"]["tier"] == "performance"
    assert kit.records[REC]["pending_fold_id"] == "fold-a"
    assert await kit.store.get_state_snapshot("u1", "demo-project") == "# State"

    assert await kit.store.create_project(_project(template="other", provenance_key="other-key"),
                                          state_snapshot="# Other") is False
    assert (await kit.store.get_project("u1", "demo-project")).provenance_key == "amber-falcon-river"
    assert await kit.store.get_state_snapshot("u1", "demo-project") == "# State"
    assert await kit.store.get_project("u1", "missing") is None


async def test_list_projects_is_the_users_own_oldest_first(kit):
    await _seed(kit, slug="garden-plan", created_at=T0 + timedelta(days=1))
    await _seed(kit, slug="demo-project", created_at=T0)
    await _seed(kit, slug="b-same-time", created_at=T0)
    await _seed(kit, slug="demo-project", user_id="u2")
    assert [p.slug for p in await kit.store.list_projects("u1")] == ["b-same-time", "demo-project", "garden-plan"]
    assert [p.user_id for p in await kit.store.list_projects("u2")] == ["u2"]


async def test_binding_and_execution_updates(kit):
    await _seed(kit)
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
    assert await kit.store.set_bound_channel("u1", "demo-project", "C0PROJ1") is True
    assert await kit.store.set_execution("u1", "demo-project", eco) is True
    stored = await kit.store.get_project("u1", "demo-project")
    assert stored.bound_channel == "C0PROJ1" and stored.execution == eco
    assert await kit.store.set_bound_channel("u1", "demo-project", None) is True
    assert (await kit.store.get_project("u1", "demo-project")).bound_channel is None
    assert await kit.store.set_bound_channel("u1", "missing", "C0") is False
    assert await kit.store.set_execution("u1", "missing", eco) is False


async def test_owner_start_mark_never_moves_back(kit):
    await _seed(kit)
    later = T0 + timedelta(minutes=5)
    assert await kit.store.mark_owner_turn_started("u1", "demo-project", later) is True
    assert await kit.store.mark_owner_turn_started("u1", "demo-project", T0) is True
    assert kit.records[REC]["session"]["last_owner_turn_started_at"] == later
    assert await kit.store.mark_owner_turn_started("u1", "missing", T0) is False


# ------------------------------------------------------------------------------------------------ turns

async def test_appends_allocate_consecutive_seqs_and_store_each_turn_whole(kit):
    await _seed(kit)
    owner = await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1")
    member = await kit.store.append_turn("u1", "demo-project", _member(), "turn-2")
    background = await kit.store.append_turn("u1", "demo-project", _background(), "turn-3")
    assert [owner.seq, member.seq, background.seq] == [1, 2, 3]
    assert set(kit.turns()) == {"000000001", "000000002", "000000003"}
    raw = kit.turns()["000000002"]
    assert raw["kind"] == "member" and raw["author_display_name"] == "Member" and raw["chunks"] == 0
    session = kit.records[REC]["session"]
    assert session["next_seq"] == 4 and session["last_owner_seq"] == 1
    assert session["last_finished_owner_turn_started_at"] == T0
    assert await kit.store.load_turns("u1", "demo-project", [3, 1, 2, 9]) == [owner, member, background]


async def test_an_owner_turn_that_started_earlier_does_not_move_the_finished_mark_back(kit):
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _owner(started_at=T0 + timedelta(minutes=2)), "turn-1")
    await kit.store.append_turn("u1", "demo-project", _owner(started_at=T0), "turn-2")
    session = kit.records[REC]["session"]
    assert session["last_finished_owner_turn_started_at"] == T0 + timedelta(minutes=2)
    assert session["last_owner_seq"] == 1


async def test_append_to_a_missing_project_writes_nothing(kit):
    assert await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1") is None
    assert kit.turns() == {} and kit.records == {}


async def test_concurrent_owner_member_background_appends_get_three_seqs(kit):
    """Owner, member and background appends are not ordered by any lock: each reads `next_seq` before any commits.
    Every turn is stored once, under its own seq, and `next_seq` counts all three."""
    await _seed(kit)
    rv = Rendezvous(parties=3)
    rv.wrap(kit.store, "_read_record")

    async def append(draft: ProjectTurnDraft, turn_id: str):
        try:
            return await kit.store.append_turn("u1", "demo-project", draft, turn_id)
        finally:
            rv.done()

    turns = await asyncio.gather(append(_owner(), "turn-1"), append(_member(), "turn-2"), append(_background(), "turn-3"))
    require(rv.met and not rv.stalled, "all three appends read the record before any committed")
    assert sorted(t.seq for t in turns) == [1, 2, 3]
    assert kit.records[REC]["session"]["next_seq"] == 4
    stored = await kit.store.load_turns("u1", "demo-project", [1, 2, 3])
    assert sorted(t.kind.value for t in stored) == ["background", "member", "owner"]
    assert {t.seq: t for t in stored} == {t.seq: t for t in turns}


async def test_a_turn_past_the_chunk_size_is_split_and_reassembled(kit_db):
    kit = Kit(kit_db, chunk_bytes=50)
    await _seed(kit)
    big = _owner(text=WIDE * 3, tool_activity=f"Tool result: {WIDE * 9}", answer=WIDE * 2,
                 prompt_text=f"Tool result: {WIDE * 9}\n\n{WIDE * 2}")
    turn = await kit.store.append_turn("u1", "demo-project", big, "turn-1")
    raw = kit.turns()["000000001"]
    assert raw["chunks"] > 1 and raw["payload"] is None
    pieces = kit.chunks("turns/000000001")
    assert len(pieces) == raw["chunks"]
    assert all(len(p["data"].encode("utf-8")) <= 50 for p in pieces.values())
    assert await kit.store.load_turns("u1", "demo-project", [1]) == [turn]
    assert turn.tool_activity == big.tool_activity and turn.prompt_text == big.prompt_text


async def test_a_turn_over_one_document_round_trips_at_the_default_size(kit):
    """A turn whose content passes Firestore's 1 MiB document limit is stored and read back whole."""
    await _seed(kit)
    result = ("x" * 1000 + "\n") * 1500       # about 1.5 MB of tool result
    turn = await kit.store.append_turn("u1", "demo-project", _owner(tool_activity=f"Tool result: {result}"), "turn-1")
    assert kit.turns()["000000001"]["chunks"] == 2
    assert (await kit.store.load_turns("u1", "demo-project", [1]))[0].tool_activity == turn.tool_activity


def test_split_never_cuts_a_character():
    for size in (1, 4, 5, 7, 50):
        pieces = split_utf8(WIDE * 4, size)
        assert "".join(pieces) == WIDE * 4
        assert all(len(p.encode("utf-8")) <= max(size, 4) for p in pieces)
    assert split_utf8("", 10) == []


# ------------------------------------------------------------------------------------------------ session and cut

async def _three_turns(kit: Kit) -> None:
    await _seed(kit)
    for n, draft in enumerate((_owner(), _member(), _background()), start=1):
        await kit.store.append_turn("u1", "demo-project", draft, f"turn-{n}")


async def test_load_session_is_the_kept_turns_then_the_active_range(kit):
    await _three_turns(kit)
    await kit.store.append_turn("u1", "demo-project", _owner("next", started_at=T0 + timedelta(hours=1)), "turn-4")
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [1], 3)) is not None,
            "the fold is stored")
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=3, kept_seqs=[1], state_snapshot="# State v1")) is True
    session = await kit.store.load_session("u1", "demo-project")
    assert [t.seq for t in session.turns] == [1, 3, 4]
    assert session.project.session.generation == 1 and session.state_snapshot == "# State v1"
    assert await kit.store.load_session("u1", "missing") is None


async def test_cut_is_compare_and_set_on_generation(kit):
    await _three_turns(kit)
    await kit.store.save_pending_fold("u1", "demo-project", PendingFold(
        fold_id="u1:demo-project:0", generation=0, active_from_seq=4, kept_seqs=[2], output={"keep": []},
        stored_at=T0))
    cut = SessionCut(fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=4, kept_seqs=[2],
                     state_snapshot="# State v1")
    assert await kit.store.commit_cut("u1", "demo-project", cut) is True
    after = dict(kit.records[REC]["session"])
    assert (after["generation"], after["active_from_seq"], after["kept_seqs"]) == (1, 4, [2])
    assert kit.records[REC]["pending_fold_id"] is None
    assert await kit.store.get_pending_fold("u1", "demo-project") is None

    assert await kit.store.commit_cut("u1", "demo-project", cut) is False      # a second delivery of the same fold
    assert dict(kit.records[REC]["session"]) == after
    assert await kit.store.commit_cut("u1", "missing", cut) is False


async def test_each_cut_writes_the_next_generations_thread_and_a_cut_without_one_clears_it(kit):
    """The note on where the conversation stopped belongs to the generation its cut starts: stored on the session
    record by the cut, read back with the session, and replaced by the next cut, "" included, so it never outlives
    its generation. It is no turn: seqs and owner marks are untouched."""
    await _three_turns(kit)
    marks = {k: kit.records[REC]["session"].get(k) for k in ("next_seq", "last_owner_seq")}
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [], 4)) is not None,
            "the first fold is stored")
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=4, state_snapshot="# State v1",
        thread="The owner asked for the venue list; three options went out.")) is True
    session = await kit.store.load_session("u1", "demo-project")
    assert session.project.session.thread == "The owner asked for the venue list; three options went out."
    assert {k: kit.records[REC]["session"].get(k) for k in ("next_seq", "last_owner_seq")} == marks
    assert session.turns == []

    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:1", [], 4,
                                                                           generation=1)) is not None,
            "the second fold is stored")
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:1", expected_generation=1, active_from_seq=4, state_snapshot="# State v2")) is True
    assert (await kit.store.load_session("u1", "demo-project")).project.session.thread == ""


async def test_the_finished_owner_mark_outlives_a_cut_and_only_an_owner_turn_moves_it(kit):
    """The start mark of the latest stored owner turn is the project's, not the generation's: the playbook pilot reads
    it as the owner's last message across generations (the owner-returns event). A cut keeps it, and after the cut
    a member or background append leaves it while the next owner turn moves it."""
    await _three_turns(kit)
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [], 4)) is not None,
            "the fold is stored")
    require(await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=4)) is True, "the cut committed")
    assert kit.records[REC]["session"]["last_finished_owner_turn_started_at"] == T0
    await kit.store.append_turn("u1", "demo-project", _member(), "turn-4")
    await kit.store.append_turn("u1", "demo-project", _background(), "turn-5")
    assert (await kit.store.get_project("u1", "demo-project")).session.last_finished_owner_turn_started_at == T0
    later = T0 + timedelta(days=20)
    await kit.store.append_turn("u1", "demo-project", _owner("back again", started_at=later), "turn-6")
    session = kit.records[REC]["session"]
    assert (session["last_finished_owner_turn_started_at"], session["last_owner_seq"]) == (later, 6)


async def test_an_append_racing_a_cut_lands_in_the_new_generation(kit):
    """A turn appended while the fold commits its cut: both read the record before either commits; the turn keeps its
    own seq, after the folded range, so it is in the new generation and in no fold."""
    await _three_turns(kit)
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [], 4)) is not None,
            "the fold is stored before the race")
    rv = Rendezvous(parties=2)
    rv.wrap(kit.store, "_read_record")

    async def run(coro):
        try:
            return await coro
        finally:
            rv.done()

    turn, cut = await asyncio.gather(
        run(kit.store.append_turn("u1", "demo-project", _member("the venue changed"), "turn-4")),
        run(kit.store.commit_cut("u1", "demo-project", SessionCut(fold_id="u1:demo-project:0",
                                                                   expected_generation=0, active_from_seq=4))))
    require(rv.met and not rv.stalled, "the append and the cut both read the record before either committed")
    assert cut is True and turn.seq == 4
    session = await kit.store.load_session("u1", "demo-project")
    assert [t.seq for t in session.turns] == [4] and session.project.session.generation == 1


async def test_pending_fold_is_stored_only_on_its_generation(kit):
    await _three_turns(kit)
    fold = PendingFold(fold_id="u1:demo-project:0", generation=0, active_from_seq=4, kept_seqs=[],
                       output={"sections": {"Focus": "topic alpha"}, "log": ["2026-11-02 [plan] week set"]}, stored_at=T0)
    assert await kit.store.save_pending_fold("u1", "demo-project", fold) == fold
    assert await kit.store.get_pending_fold("u1", "demo-project") == fold
    assert kit.records[REC]["pending_fold_id"] == fold.fold_id
    stale = fold.model_copy(update={"fold_id": "fold-stale", "generation": 1, "output": {"keep": [1]}})
    assert await kit.store.save_pending_fold("u1", "demo-project", stale) is None
    assert await kit.store.get_pending_fold("u1", "demo-project") == fold
    assert kit.records[REC]["pending_fold_id"] == fold.fold_id
    assert await kit.store.save_pending_fold("u1", "missing", fold) is None


async def test_pending_fold_keeps_the_structure_watermark_and_the_folded_children(kit):
    await _three_turns(kit)
    fold = PendingFold(fold_id="u1:demo-project:0", generation=0, active_from_seq=4, kept_seqs=[],
                       output={"sections": {"Focus": "topic alpha"}}, modes_through=2, structure_through=3,
                       subprojects_folded={"S1": True, "S2": False}, stored_at=T0)
    assert await kit.store.save_pending_fold("u1", "demo-project", fold) == fold
    loaded = await kit.store.get_pending_fold("u1", "demo-project")
    assert loaded == fold
    assert loaded.structure_through == 3 and loaded.subprojects_folded == {"S1": True, "S2": False}


async def test_delete_removes_folded_turns_with_their_chunks_and_refuses_current_ones(kit_db):
    kit = Kit(kit_db, chunk_bytes=50)
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _owner(tool_activity=WIDE * 6), "turn-1")
    await kit.store.append_turn("u1", "demo-project", _member(), "turn-2")
    await kit.store.append_turn("u1", "demo-project", _background(), "turn-3")
    require(kit.turns()["000000001"]["chunks"] > 1, "the first turn is chunked")
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [2], 3)) is not None,
            "the fold is stored")
    require(await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=3, kept_seqs=[2])), "the cut committed")

    assert await kit.store.delete_turns("u1", "demo-project", [1, 2, 3, 99]) == [1]
    assert set(kit.turns()) == {"000000002", "000000003"}
    assert kit.chunks("turns/000000001") == {}


# ------------------------------------------------------------------------------------------------ request frame

async def test_request_frame_round_trips_chunked_and_an_older_turn_never_replaces_it(kit_db):
    kit = Kit(kit_db, chunk_bytes=60)
    await _seed(kit)
    long_frame = _frame(5, system_prompt=WIDE * 8)
    assert await kit.store.save_request_frame("u1", "demo-project", long_frame) is True
    assert await kit.store.get_request_frame("u1", "demo-project") == long_frame
    many = len(kit.chunks("frames/last_owner"))
    require(many > 1, "the long frame is chunked")

    assert await kit.store.save_request_frame("u1", "demo-project", _frame(4)) is False
    assert await kit.store.get_request_frame("u1", "demo-project") == long_frame

    short = _frame(6, system_prompt="short")
    assert await kit.store.save_request_frame("u1", "demo-project", short) is True
    assert await kit.store.get_request_frame("u1", "demo-project") == short
    assert len(kit.chunks("frames/last_owner")) == kit.db.collection(f"{PROJECTS}/{REC}/frames").docs[
        "last_owner"]["chunks"]                                       # the stale chunks are gone
    assert await kit.store.save_request_frame("u1", "missing", short) is False
    assert await kit.store.get_request_frame("u1", "missing") is None


# ------------------------------------------------------------------------------------------------ G3 fix round:
# one pending fold per generation, deletes behind next_seq, versioned chunks, re-read on an overtaken read, sizes,
# idempotent appends

async def _session_of_three(kit: Kit) -> None:
    await _seed(kit)
    for n, draft in enumerate((_owner(), _member(), _background()), start=1):
        await kit.store.append_turn("u1", "demo-project", draft, f"turn-{n}")


def _fold(fold_id: str, keep: list, active_from_seq: int, generation: int = 0,
          kept_seqs: list | None = None) -> PendingFold:
    return PendingFold(fold_id=fold_id, generation=generation, active_from_seq=active_from_seq,
                       kept_seqs=keep if kept_seqs is None else kept_seqs, output={"keep": keep}, stored_at=T0)


async def _fold_and_cut(kit: Kit, active_from_seq: int, kept: tuple = (), snapshot: str = "# State v1") -> None:
    stored = await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-a", list(kept), active_from_seq))
    require(stored is not None and stored.fold_id == "fold-a", "the fold is stored")
    require(await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-a", expected_generation=0, active_from_seq=active_from_seq, kept_seqs=list(kept),
        state_snapshot=snapshot)), "the cut committed")


async def test_the_first_fold_of_a_generation_wins_and_only_it_may_cut(kit):
    await _session_of_three(kit)
    first = await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-idle", [1], 2))
    second = await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-ceiling", [2], 3))
    assert first == second == _fold("fold-idle", [1], 2)               # the loser gets the winner's output to re-apply
    assert await kit.store.get_pending_fold("u1", "demo-project") == _fold("fold-idle", [1], 2)
    assert kit.records[REC]["pending_fold_id"] == "fold-idle"

    loser = SessionCut(fold_id="fold-ceiling", expected_generation=0, active_from_seq=3, kept_seqs=[2])
    assert await kit.store.commit_cut("u1", "demo-project", loser) is False
    assert kit.records[REC]["session"]["generation"] == 0
    winner = SessionCut(fold_id="fold-idle", expected_generation=0, active_from_seq=2, kept_seqs=[1])
    assert await kit.store.commit_cut("u1", "demo-project", winner) is True
    assert kit.records[REC]["pending_fold_id"] is None
    assert await kit.store.get_pending_fold("u1", "demo-project") is None
    assert await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-late", [2], 3)) is None   # generation 0


async def test_two_folds_of_one_generation_racing_store_one_output(kit):
    """Idle and ceiling folds of one generation read the record before either stores: one output is stored and both
    get it back, so they apply the same keep list and only its id can cut."""
    await _session_of_three(kit)
    rv = Rendezvous(parties=2)
    rv.wrap(kit.store, "_read_record")

    async def save(fold):
        try:
            return await kit.store.save_pending_fold("u1", "demo-project", fold)
        finally:
            rv.done()

    a, b = await asyncio.gather(save(_fold("fold-idle", [1], 2)), save(_fold("fold-ceiling", [2], 3)))
    require(rv.met and not rv.stalled, "both folds read the record before either stored")
    assert a == b and a.fold_id in {"fold-idle", "fold-ceiling"}
    assert kit.records[REC]["pending_fold_id"] == a.fold_id
    assert await kit.store.get_pending_fold("u1", "demo-project") == a


async def test_a_cut_without_a_pending_fold_is_refused(kit):
    await _session_of_three(kit)
    cut = SessionCut(fold_id="fold-a", expected_generation=0, active_from_seq=3)
    assert await kit.store.commit_cut("u1", "demo-project", cut) is False
    assert kit.records[REC]["session"]["active_from_seq"] == 1


async def test_delete_refuses_a_seq_appended_after_its_read(kit, monkeypatch):
    """The probe's race: delete reads the record (next_seq 3), an append lands seq 3, then the delete runs. Seq 3 was
    not allocated when the delete read the record, so it is refused and the live turn stays."""
    await _seed(kit)
    for n in (1, 2):
        await kit.store.append_turn("u1", "demo-project", _member(f"note {n}"), f"turn-{n}")
    read_project = kit.store.get_project

    async def racing(user_id, slug):
        project = await read_project(user_id, slug)
        await kit.store.append_turn("u1", "demo-project", _member("live"), "turn-3")
        return project

    monkeypatch.setattr(kit.store, "get_project", racing)
    assert await kit.store.delete_turns("u1", "demo-project", [3]) == []
    monkeypatch.setattr(kit.store, "get_project", read_project)
    assert [t.text for t in (await kit.store.load_session("u1", "demo-project")).turns] == [
        "note 1", "note 2", "live"]


async def test_a_frame_replaced_while_it_is_read_is_read_again_whole(kit_db, monkeypatch):
    """The probe's race: a newer frame is saved between the frame document read and its chunk reads. The old chunks
    are gone with the save, so the reader reads the document again and returns the newer frame whole."""
    kit = Kit(kit_db, chunk_bytes=20)
    await _seed(kit)
    require(await kit.store.save_request_frame("u1", "demo-project", _frame(5, "A" * 100)), "frame 5 stored")
    text_of = kit.store._text_of
    raced = []

    async def racing(ref, data):
        if not raced:
            raced.append(True)
            await kit.store.save_request_frame("u1", "demo-project", _frame(6, "B" * 40))
        return await text_of(ref, data)

    monkeypatch.setattr(kit.store, "_text_of", racing)
    frame = await kit.store.get_request_frame("u1", "demo-project")
    require(raced, "the save ran between the reads")
    assert frame == _frame(6, "B" * 40)


async def test_a_frame_of_the_same_owner_turn_is_written_once(kit):
    await _seed(kit)
    assert await kit.store.save_request_frame("u1", "demo-project", _frame(5, "first")) is True
    assert await kit.store.save_request_frame("u1", "demo-project", _frame(5, "second")) is False
    assert (await kit.store.get_request_frame("u1", "demo-project")).system_prompt == "first"


# ------------------------------------------------------------------------------------------------ prefix frame
# decisions/project_prefix_frozen_per_generation.md: one prefix per key, first writer wins.

def _prefix(system_prompt: str = "You are Alek.", generation: int = 0, stamp: str = "[0, 0]") -> RequestFrame:
    return _frame(0, system_prompt).model_copy(update={"generation": generation, "block_stamp": stamp,
                                                       "prefix_version": 1, "generation_key": "amber-falcon-river"})


async def test_the_first_prefix_of_a_key_is_stored_chunked_and_a_later_one_of_that_key_gets_it_back(kit_db):
    kit = Kit(kit_db, chunk_bytes=60)
    await _seed(kit)
    first = _prefix(system_prompt=WIDE * 8)
    assert await kit.store.claim_prefix_frame("u1", "demo-project", first) == first
    require(len(kit.chunks("frames/prefix")) > 1, "the long prefix is chunked")
    assert kit.db.collection(f"{PROJECTS}/{REC}/frames").docs["prefix"]["prefix_key"] == prefix_key(first)

    # Another process built the same key with other bytes (it read the account later): it sends the stored one.
    assert await kit.store.claim_prefix_frame("u1", "demo-project", _prefix(system_prompt="later facts")) == first
    assert await kit.store.get_prefix_frame("u1", "demo-project") == first
    # The owner turn's frame is another document: the prefix never touches it.
    assert await kit.store.get_request_frame("u1", "demo-project") is None


async def test_a_prefix_of_another_key_replaces_the_stored_one_and_its_chunks(kit_db):
    kit = Kit(kit_db, chunk_bytes=60)
    await _seed(kit)
    require(await kit.store.claim_prefix_frame("u1", "demo-project", _prefix(WIDE * 8)) is not None, "first stored")
    nxt = _prefix("the next generation", generation=1, stamp="[1, 0]")
    assert await kit.store.claim_prefix_frame("u1", "demo-project", nxt) == nxt
    assert await kit.store.get_prefix_frame("u1", "demo-project") == nxt
    doc = kit.db.collection(f"{PROJECTS}/{REC}/frames").docs["prefix"]
    # The replaced prefix's chunks are gone: only the new version's remain.
    assert sorted(kit.chunks("frames/prefix")) == sorted(f"{doc['version']}.{n}" for n in range(doc["chunks"]))
    assert await kit.store.claim_prefix_frame("u1", "missing", nxt) is None
    assert await kit.store.get_prefix_frame("u1", "missing") is None


async def test_two_writers_of_one_key_at_once_store_one_prefix_and_both_get_it(kit):
    """Both read the prefix document before either commits: the loser's transaction re-runs, finds the winner's
    prefix of its key and returns it, so both requests send the same bytes."""
    await _seed(kit)
    rv = Rendezvous(parties=2)
    rv.wrap(kit.store, "_read_record")

    async def claim(system_prompt: str):
        try:
            return await kit.store.claim_prefix_frame("u1", "demo-project", _prefix(system_prompt))
        finally:
            rv.done()

    a, b = await asyncio.gather(claim("built by process A"), claim("built by process B"))
    require(rv.met and not rv.stalled, "both claims read before either committed")
    assert a == b and a.system_prompt in ("built by process A", "built by process B")
    assert await kit.store.get_prefix_frame("u1", "demo-project") == a


async def test_a_background_turn_keeps_its_sent_text_and_an_owner_turn_its_history_mark(kit):
    await _seed(kit)
    sent = "[System: The reminder is due now. Your response to this message will be read by the user.]"
    background = _background("The reminder is due now.").model_copy(update={"sent_text": sent, "message_at": T0})
    owner = _owner().model_copy(update={"history_mark": 1})
    stored = [await kit.store.append_turn("u1", "demo-project", draft, f"turn-{n}")
              for n, draft in enumerate((background, owner))]
    assert await kit.store.load_turns("u1", "demo-project", [1, 2]) == stored
    assert stored[0].sent_text == sent and stored[0].text == "The reminder is due now."
    assert stored[1].history_mark == 1 and kit.turns()["000000002"]["history_mark"] == 1


NATIVE = NativeItems(provider="openai", model="gpt-6.2-sol", items=[
    {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "enc-" + WIDE * 4},
    {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "workspace", "arguments": "{}"},
    {"type": "function_call_output", "call_id": "call_1", "output": "{'result': '# State'}"},
    {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed",
     "content": [{"type": "output_text", "text": "Monday: topic alpha", "annotations": []}]},
])


@pytest.mark.parametrize("chunk_bytes", [800_000, 50])
async def test_an_owner_turns_native_items_round_trip_beside_its_texts(kit_db, chunk_bytes):
    kit = Kit(kit_db, chunk_bytes=chunk_bytes)
    await _seed(kit)
    stored = await kit.store.append_turn("u1", "demo-project", _owner(native=NATIVE), "turn-native")
    plain = await kit.store.append_turn("u1", "demo-project", _owner("and Tuesday"), "turn-plain")

    loaded = await kit.store.load_turns("u1", "demo-project", [1, 2])
    assert loaded == [stored, plain]
    assert loaded[0].native == NATIVE and loaded[1].native is None
    assert loaded[0].prompt_text == _owner().prompt_text
    assert "native" not in kit.turns()["000000001"]        # in the content document, never in the turn's metadata
    session = await kit.store.load_session("u1", "demo-project")
    assert session is not None and session.turns[0].native == NATIVE


async def test_a_turn_too_large_with_its_native_items_is_stored_as_text(kit, monkeypatch, caplog):
    await _seed(kit)
    text_only = len(FirestoreProjectStore._turn_content(_owner()).encode("utf-8"))
    monkeypatch.setattr(store_module, "MAX_CONTENT_BYTES", text_only + 10)

    stored = await kit.store.append_turn("u1", "demo-project", _owner(native=NATIVE), "turn-big")

    assert stored is not None and stored.native is None
    [loaded] = await kit.store.load_turns("u1", "demo-project", [stored.seq])
    assert loaded.native is None and loaded.answer == "Monday: topic alpha"
    assert "stored as text only" in caplog.text


async def test_an_owner_turn_whose_request_read_the_generation_before_a_cut_keeps_its_seqs_place(kit):
    """The owner's request read the history at next_seq 2; a fold cut ran while it ran (keeping turn 2, the generation
    starting at 4). Its mark is from the old generation: kept, it would sort the turn before the kept one."""
    await _session_of_three(kit)
    await _fold_and_cut(kit, active_from_seq=4, kept=(2,))
    stored = await kit.store.append_turn("u1", "demo-project", _owner().model_copy(update={"history_mark": 2}), "late")
    assert stored is not None and stored.seq == 4 and stored.history_mark is None
    assert kit.turns()["000000004"].get("history_mark") is None
    session = await kit.store.load_session("u1", "demo-project")
    assert session is not None and [t.seq for t in history_order(session.turns)] == [2, 4]
    current = await kit.store.append_turn("u1", "demo-project", _owner().model_copy(update={"history_mark": 4}), "now")
    assert current is not None and current.history_mark == 4          # a mark of the current generation stays


async def test_load_session_overtaken_by_a_fold_reads_again_whole(kit, monkeypatch):
    """A fold commits and deletes its folded turns between the session's record read and its turn reads: the read is
    made again and returns the new generation whole, with its snapshot."""
    await _session_of_three(kit)
    load_turns = kit.store.load_turns
    raced = []

    async def racing(user_id, slug, seqs):
        if not raced:
            raced.append(True)
            await _fold_and_cut(kit, active_from_seq=3, kept=(2,), snapshot="# State v1")
            require(await kit.store.delete_turns("u1", "demo-project", [1]) == [1], "the folded turn is deleted")
        return await load_turns(user_id, slug, seqs)

    monkeypatch.setattr(kit.store, "load_turns", racing)
    session = await kit.store.load_session("u1", "demo-project")
    require(raced, "the fold ran between the reads")
    assert [t.seq for t in session.turns] == [2, 3]
    assert session.project.session.generation == 1 and session.state_snapshot == "# State v1"


async def test_a_turn_whose_chunks_go_while_it_is_read_is_skipped(kit_db, monkeypatch):
    kit = Kit(kit_db, chunk_bytes=50)
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _owner(tool_activity=WIDE * 6), "turn-1")
    await kit.store.append_turn("u1", "demo-project", _member(), "turn-2")
    await _fold_and_cut(kit, active_from_seq=2)
    text_of = kit.store._text_of
    raced = []

    async def racing(ref, data):
        if not raced:
            raced.append(True)
            await kit.store.delete_turns("u1", "demo-project", [1])
        return await text_of(ref, data)

    monkeypatch.setattr(kit.store, "_text_of", racing)
    assert await kit.store.load_turns("u1", "demo-project", [1]) == []
    require(raced, "the delete ran between the turn read and its chunk reads")


@pytest.mark.parametrize("write", ["turn", "frame", "fold", "cut", "create"])
async def test_content_over_one_commit_is_refused_before_anything_is_written(kit, monkeypatch, write):
    await _session_of_three(kit)
    before = {"record": dict(kit.records[REC]), "turns": set(kit.turns())}
    monkeypatch.setattr(store_module, "MAX_CONTENT_BYTES", 64)
    big = "x" * 65
    calls = {
        "turn": lambda: kit.store.append_turn("u1", "demo-project", _owner(answer=big), "turn-big"),
        "frame": lambda: kit.store.save_request_frame("u1", "demo-project", _frame(9, big)),
        "fold": lambda: kit.store.save_pending_fold("u1", "demo-project", PendingFold(
            fold_id="fold-a", generation=0, active_from_seq=2, kept_seqs=[], output={"log": [big]}, stored_at=T0)),
        "cut": lambda: kit.store.commit_cut("u1", "demo-project", SessionCut(
            fold_id="fold-a", expected_generation=0, active_from_seq=2, state_snapshot=big)),
        "create": lambda: kit.store.create_project(_project(slug="garden-plan"), state_snapshot=big),
    }
    with pytest.raises(ProjectContentTooLarge):
        await calls[write]()
    assert dict(kit.records[REC]) == before["record"] and set(kit.turns()) == before["turns"]
    assert "u1:garden-plan" not in kit.records
    assert await kit.store.get_request_frame("u1", "demo-project") is None


async def test_large_texts_live_apart_from_the_record(kit_db):
    kit = Kit(kit_db, chunk_bytes=40)
    assert await kit.store.create_project(_project(), state_snapshot=WIDE * 4) is True
    assert await kit.store.get_state_snapshot("u1", "demo-project") == WIDE * 4
    stored = await kit.store.save_pending_fold("u1", "demo-project", PendingFold(
        fold_id="fold-a", generation=0, active_from_seq=1, kept_seqs=[], output={"log": [WIDE * 3]}, stored_at=T0))
    assert await kit.store.get_pending_fold("u1", "demo-project") == stored
    assert not {"state_snapshot", "pending_fold"} & set(kit.records[REC])
    assert "state_snapshot" not in kit.records[REC]["session"]
    assert len(kit.chunks("state/snapshot")) > 1 and len(kit.chunks("folds/pending")) > 1

    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-a", expected_generation=0, active_from_seq=1, state_snapshot="# State v1")) is True
    assert await kit.store.get_state_snapshot("u1", "demo-project") == "# State v1"
    assert kit.chunks("state/snapshot") == {} and kit.chunks("folds/pending") == {}
    assert (await kit.store.load_session("u1", "demo-project")).state_snapshot == "# State v1"
    assert await kit.store.get_state_snapshot("u1", "missing") is None


async def test_a_retried_append_returns_the_stored_turn(kit):
    await _seed(kit)
    first = await kit.store.append_turn("u1", "demo-project", _member("the venue changed"), "C0PROJ1:1730000001.1")
    again = await kit.store.append_turn("u1", "demo-project", _member("the venue changed"), "C0PROJ1:1730000001.1")
    assert first == again and first.seq == 1 and first.turn_id == "C0PROJ1:1730000001.1"
    assert set(kit.turns()) == {"000000001"} and kit.records[REC]["session"]["next_seq"] == 2


async def test_concurrent_retries_of_one_turn_store_it_once(kit):
    await _seed(kit)
    rv = Rendezvous(parties=2)
    rv.wrap(kit.store, "_read_record")

    async def append():
        try:
            return await kit.store.append_turn("u1", "demo-project", _background(), "reminder:42:2026-11-02T09:00")
        finally:
            rv.done()

    a, b = await asyncio.gather(append(), append())
    require(rv.met and not rv.stalled, "both deliveries read the record before either stored")
    assert a.seq == b.seq == 1 and set(kit.turns()) == {"000000001"}
    assert kit.records[REC]["session"]["next_seq"] == 2


async def test_a_retry_after_its_turn_was_folded_away_stores_nothing(kit):
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _member("first"), "turn-1")
    await kit.store.append_turn("u1", "demo-project", _member("second"), "turn-2")
    await _fold_and_cut(kit, active_from_seq=2)
    require(await kit.store.delete_turns("u1", "demo-project", [1]) == [1], "turn 1 deleted")
    late = await kit.store.append_turn("u1", "demo-project", _member("first"), "turn-1")
    assert late.seq == 1 and set(kit.turns()) == {"000000002"} and kit.records[REC]["session"]["next_seq"] == 3


# ------------------------------------------------------------------------------------------------ G3 fix round 2:
# the folded range is pinned on the pending fold, empty turn ids, a session read overtaken twice

def _pinned(fold_id: str, active_from_seq: int, kept_seqs: list, generation: int = 0) -> PendingFold:
    return PendingFold(fold_id=fold_id, generation=generation, active_from_seq=active_from_seq, kept_seqs=kept_seqs,
                       output={"keep": kept_seqs}, stored_at=T0)


async def test_a_fold_reapplying_the_stored_output_cannot_cut_past_the_stored_range(kit):
    """The probe's scenario: fold A read turns 1-2 and stored its output (start 3). Turns 3-4 arrive. Fold B finds A's
    output, re-applies it, and tries to cut at its own later range (start 5) under A's id: refused, so turns 3-4,
    which A never archived, stay in the session. The cut with A's own range commits."""
    await _seed(kit)
    for n in (1, 2):
        await kit.store.append_turn("u1", "demo-project", _member(f"note {n}"), f"turn-{n}")
    require(await kit.store.save_pending_fold("u1", "demo-project", _pinned("fold-a", 3, [])) is not None,
            "fold A is stored")
    for n in (3, 4):
        await kit.store.append_turn("u1", "demo-project", _member(f"note {n}"), f"turn-{n}")
    back = await kit.store.save_pending_fold("u1", "demo-project", _pinned("fold-b", 5, []))
    require(back is not None and back.fold_id == "fold-a", "fold B gets fold A's output back")
    assert (back.active_from_seq, back.kept_seqs) == (3, [])

    before = dict(kit.records[REC])
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id=back.fold_id, expected_generation=0, active_from_seq=5)) is False
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id=back.fold_id, expected_generation=0, active_from_seq=3, kept_seqs=[1])) is False
    assert dict(kit.records[REC]) == before
    assert await kit.store.delete_turns("u1", "demo-project", [1, 2, 3, 4]) == []

    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id=back.fold_id, expected_generation=0, active_from_seq=3)) is True
    assert [t.seq for t in (await kit.store.load_session("u1", "demo-project")).turns] == [3, 4]
    assert await kit.store.delete_turns("u1", "demo-project", [1, 2, 3, 4]) == [1, 2]


@pytest.mark.parametrize("turn_id", ["", "   "])
async def test_an_empty_turn_id_is_refused(kit, turn_id):
    await _seed(kit)
    with pytest.raises(ValueError):
        await kit.store.append_turn("u1", "demo-project", _member(), turn_id)
    assert kit.turns() == {} and kit.records[REC]["session"]["next_seq"] == 1


async def test_a_session_read_overtaken_twice_raises(kit, monkeypatch):
    """Two folds commit, one during each read attempt: the store raises rather than return a partial session or an
    empty snapshot."""
    await _seed(kit)
    for n in (1, 2, 3):
        await kit.store.append_turn("u1", "demo-project", _member(f"note {n}"), f"turn-{n}")
    load_turns = kit.store.load_turns
    folds = iter([(0, 2), (1, 3)])

    async def racing(user_id, slug, seqs):
        generation, start = next(folds, (None, None))
        if generation is not None:
            fold = _pinned(f"fold-{generation}", start, [], generation=generation)
            require(await kit.store.save_pending_fold("u1", "demo-project", fold) == fold, "the fold is stored")
            require(await kit.store.commit_cut("u1", "demo-project", SessionCut(
                fold_id=fold.fold_id, expected_generation=generation, active_from_seq=start,
                state_snapshot=f"# State v{generation + 1}")), "the cut committed")
        return await load_turns(user_id, slug, seqs)

    monkeypatch.setattr(kit.store, "load_turns", racing)
    with pytest.raises(ProjectSessionOvertaken):
        await kit.store.load_session("u1", "demo-project")
    require(next(folds, None) is None, "a fold committed during each of the two reads")


# ------------------------------------------------------------------------------------------------ G3 fix round 3:
# a fold's range is checked when it is stored

@pytest.mark.parametrize("active_from_seq, kept_seqs", [
    (5, []),          # a start just past next_seq (4: only seqs 1-3 exist)
    (9, []),          # a start far past next_seq
    (2, [2]),         # keeps a turn at the new start
    (3, [7]),         # keeps a turn that does not exist
])
async def test_a_fold_with_an_impossible_range_is_refused_and_stores_nothing(kit, active_from_seq, kept_seqs):
    """An impossible range would win the generation and make every cut of it raise, with nothing able to clear it."""
    await _session_of_three(kit)
    before = dict(kit.records[REC])
    with pytest.raises(ValueError):
        await kit.store.save_pending_fold("u1", "demo-project", _pinned("fold-bad", active_from_seq, kept_seqs))
    assert dict(kit.records[REC]) == before and kit.records[REC]["pending_fold_id"] is None
    assert await kit.store.get_pending_fold("u1", "demo-project") is None

    good = _pinned("fold-good", 3, [1])
    assert await kit.store.save_pending_fold("u1", "demo-project", good) == good
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-good", expected_generation=0, active_from_seq=3, kept_seqs=[1])) is True
    assert [t.seq for t in (await kit.store.load_session("u1", "demo-project")).turns] == [1, 3]


async def test_a_range_valid_when_stored_still_commits_after_more_turns(kit):
    await _session_of_three(kit)
    fold = _pinned("fold-a", 4, [2])
    assert await kit.store.save_pending_fold("u1", "demo-project", fold) == fold
    await kit.store.append_turn("u1", "demo-project", _member("after the fold read"), "turn-4")
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-a", expected_generation=0, active_from_seq=4, kept_seqs=[2])) is True
    assert [t.seq for t in (await kit.store.load_session("u1", "demo-project")).turns] == [2, 4]


async def test_an_unanswered_owner_turn_round_trips_and_ends_the_start_mark(kit):
    await _seed(kit)
    started = T0 + timedelta(minutes=1)
    await kit.store.mark_owner_turn_started("u1", "demo-project", started)
    draft = ProjectTurnDraft(kind=TurnKind.OWNER, created_at=T0, started_at=started, text="plan the week",
                             unanswered="fallback")
    turn = await kit.store.append_turn("u1", "demo-project", draft, "turn-u")
    assert turn.unanswered == "fallback" and turn.answer == "" and turn.prompt_text == ""
    assert kit.turns()["000000001"]["unanswered"] == "fallback"
    assert await kit.store.load_turns("u1", "demo-project", [1]) == [turn]
    session = kit.records[REC]["session"]
    assert (session["last_finished_owner_turn_started_at"], session["last_owner_seq"]) == (started, 1)
    project = await kit.store.get_project("u1", "demo-project")
    assert not project.session.owner_turn_in_progress(started + timedelta(minutes=1), timedelta(minutes=30))


# ------------------------------------------------------------------------------------------------ B4: the fold task's
# per-path records, abandon and the registry baseline committed with the cut

STATE_PATH, REVIEW_PATH = "projects/demo-project/state.md", "projects/demo-project/review.md"


def _full_fold(fold_id: str = "fold-a", **over) -> PendingFold:
    fields = dict(fold_id=fold_id, generation=0, active_from_seq=3, kept_seqs=[1], output={"keep": [1], "log": ["x"]},
                  stored_at=T0, run_inputs={STATE_PATH: 4, REVIEW_PATH: 0}, note_paths=["topics/topic-alpha.md"],
                  log_lines=["- 2026-11-02 [decision] D1 one", "- 2026-11-02 [retired] OQ1 gone"])
    fields.update(over)
    return PendingFold(**fields)


def _state_docs(kit: Kit) -> dict:
    return kit.db.collection(f"{PROJECTS}/{REC}/state").docs


def _baseline_chunks(kit: Kit) -> int:
    return sum(len(kit.db.collection(f"{PROJECTS}/{REC}/state/{d}/chunks").docs) for d in _state_docs(kit)
               if d.startswith("baseline_"))


async def test_pending_fold_round_trips_every_field_and_its_path_records(kit):
    await _session_of_three(kit)
    stored = await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    assert stored == _full_fold()
    assert await kit.store.record_fold_path("u1", "demo-project", "fold-a", STATE_PATH, landed_generation=7) is True
    assert await kit.store.record_fold_path("u1", "demo-project", "fold-a", REVIEW_PATH,
                                            extra_log_lines=["- 2026-11-02 [quarantined] review.md: a"]) is True
    assert await kit.store.record_fold_path("u1", "demo-project", "fold-a", REVIEW_PATH, skipped=True,
                                            warning="the outside edit was kept") is True
    read = await kit.store.get_pending_fold("u1", "demo-project")
    assert read == _full_fold(paths={
        STATE_PATH: FoldPathRecord(landed_generation=7),
        REVIEW_PATH: FoldPathRecord(skipped=True, extra_log_lines=["- 2026-11-02 [quarantined] review.md: a"],
                                    warning="the outside edit was kept")})
    assert read.applied(STATE_PATH) and read.applied(REVIEW_PATH) and not read.applied("projects/demo-project/log.md")


async def test_record_fold_path_replaces_extra_lines_and_refuses_another_fold(kit):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    await kit.store.record_fold_path("u1", "demo-project", "fold-a", REVIEW_PATH, extra_log_lines=["a", "b"])
    await kit.store.record_fold_path("u1", "demo-project", "fold-a", REVIEW_PATH, extra_log_lines=["c"])
    assert (await kit.store.get_pending_fold("u1", "demo-project")).paths[REVIEW_PATH].extra_log_lines == ["c"]
    assert await kit.store.record_fold_path("u1", "demo-project", "fold-b", REVIEW_PATH, skipped=True) is False
    assert await kit.store.record_fold_path("u1", "missing", "fold-a", REVIEW_PATH, skipped=True) is False
    assert not (await kit.store.get_pending_fold("u1", "demo-project")).paths[REVIEW_PATH].skipped

    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-a", expected_generation=0, active_from_seq=3, kept_seqs=[1])) is True
    assert await kit.store.record_fold_path("u1", "demo-project", "fold-a", STATE_PATH, landed_generation=1) is False
    assert kit.db.collection(f"{PROJECTS}/{REC}/folds/pending/paths").docs == {}


async def test_abandon_is_refused_once_a_path_record_is_applied(kit):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    await kit.store.record_fold_path("u1", "demo-project", "fold-a", REVIEW_PATH, extra_log_lines=["a"])
    assert await kit.store.abandon_pending_fold("u1", "demo-project", "fold-b") is False
    await kit.store.record_fold_path("u1", "demo-project", "fold-a", STATE_PATH, landed_generation=7)
    assert await kit.store.abandon_pending_fold("u1", "demo-project", "fold-a") is False
    assert kit.records[REC]["pending_fold_id"] == "fold-a"


async def test_abandon_removes_a_fold_nothing_of_which_landed_with_its_records_and_chunks(kit_db):
    kit = Kit(kit_db, chunk_bytes=40)
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold(output={"log": [WIDE * 3]}))
    await kit.store.record_fold_path("u1", "demo-project", "fold-a", REVIEW_PATH, extra_log_lines=["a"])
    require(len(kit.chunks("folds/pending")) > 1, "the output is chunked")
    assert await kit.store.abandon_pending_fold("u1", "demo-project", "fold-a") is True
    assert kit.records[REC]["pending_fold_id"] is None
    assert await kit.store.get_pending_fold("u1", "demo-project") is None
    assert kit.chunks("folds/pending") == {} and kit.db.collection(f"{PROJECTS}/{REC}/folds/pending/paths").docs == {}
    again = await kit.store.save_pending_fold("u1", "demo-project", _full_fold("fold-b"))
    assert again is not None and again.fold_id == "fold-b" and again.paths == {}


ASKED = (PassRequest("which topics?", "1 of 2", {"ids": ["a", "b"]}), PassRequest("çãõ 🙂", "2 of 2"))


def _request_docs(kit: Kit) -> dict:
    return kit.db.collection(f"{PROJECTS}/{REC}/folds/pending/requests").docs


async def test_what_a_pass_asked_is_stored_once_and_each_answer_beside_it(kit):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    where = ("u1", "demo-project", "fold-a")
    assert await kit.store.fold_requests(*where, "toy") == ()
    assert await kit.store.save_fold_requests(*where, "toy", ASKED) is True
    assert await kit.store.save_fold_requests(*where, "other", ASKED[1:]) is True
    assert await kit.store.save_fold_requests(*where, "toy", ASKED[1:]) is True          # another delivery: the first stands
    assert await kit.store.fold_requests(*where, "toy") == tuple(AskedRequest(r) for r in ASKED)
    assert await kit.store.settle_fold_request(*where, "toy", 1, {"topics": ["çãõ"], "deep": [[1], [2]]}) is True
    assert await kit.store.settle_fold_request(*where, "toy", 0, None) is True
    assert await kit.store.fold_requests(*where, "toy") == (
        AskedRequest(ASKED[0], True, None), AskedRequest(ASKED[1], True, {"topics": ["çãõ"], "deep": [[1], [2]]}))
    assert await kit.store.fold_requests(*where, "other") == (AskedRequest(ASKED[1]),)
    assert await kit.store.settle_fold_request(*where, "toy", 2, None) is False


async def test_the_requests_of_a_pass_live_and_go_with_their_fold(kit):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    assert await kit.store.save_fold_requests("u1", "demo-project", "fold-b", "toy", ASKED) is False
    assert await kit.store.settle_fold_request("u1", "demo-project", "fold-b", "toy", 0, None) is False
    assert await kit.store.fold_requests("u1", "demo-project", "fold-b", "toy") == ()
    await kit.store.save_fold_requests("u1", "demo-project", "fold-a", "toy", ASKED)
    assert len(_request_docs(kit)) == 2
    assert await kit.store.abandon_pending_fold("u1", "demo-project", "fold-a") is True and _request_docs(kit) == {}
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold("fold-c"))
    assert await kit.store.fold_requests("u1", "demo-project", "fold-c", "toy") == ()
    await kit.store.save_fold_requests("u1", "demo-project", "fold-c", "toy", ASKED)
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-c", expected_generation=0, active_from_seq=3, kept_seqs=[1], state_snapshot="# S1"))
    assert _request_docs(kit) == {}
    assert await kit.store.settle_fold_request("u1", "demo-project", "fold-c", "toy", 0, None) is False


async def test_the_cut_stores_the_registry_baseline_per_path_chunked_and_replaces_it_whole(kit_db):
    kit = Kit(kit_db, chunk_bytes=40)
    await _session_of_three(kit)
    assert await kit.store.get_fold_baseline("u1", "demo-project") == FoldBaseline(generation=0, texts={})
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    baseline = {"review.md": WIDE * 3, "characters.md": "CH1 · Name one"}
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-a", expected_generation=0, active_from_seq=3, kept_seqs=[1], state_snapshot="# S1",
        registry_baseline=baseline)) is True
    assert await kit.store.get_fold_baseline("u1", "demo-project") == FoldBaseline(generation=1, texts=baseline)
    assert len([d for d in _state_docs(kit) if d.startswith("baseline_")]) == 2 and _baseline_chunks(kit) > 1

    await kit.store.append_turn("u1", "demo-project", _owner("next"), "turn-4")
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold("fold-b", generation=1, active_from_seq=4,
                                                                          kept_seqs=[]))
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-b", expected_generation=1, active_from_seq=4, state_snapshot="# S2",
        registry_baseline={"review.md": "Q1 short"})) is True
    assert await kit.store.get_fold_baseline("u1", "demo-project") == FoldBaseline(generation=2,
                                                                                   texts={"review.md": "Q1 short"})
    assert len([d for d in _state_docs(kit) if d.startswith("baseline_")]) == 1   # the dropped path's doc is deleted
    assert _baseline_chunks(kit) == 0                                               # and the replaced chunks


async def test_a_baseline_past_one_commit_is_refused_with_nothing_written(kit, monkeypatch):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    before = dict(kit.records[REC])
    monkeypatch.setattr(store_module, "MAX_CONTENT_BYTES", 64)
    with pytest.raises(ProjectContentTooLarge):
        await kit.store.commit_cut("u1", "demo-project", SessionCut(
            fold_id="fold-a", expected_generation=0, active_from_seq=3, kept_seqs=[1], state_snapshot="x" * 40,
            registry_baseline={"review.md": "y" * 30}))
    assert dict(kit.records[REC]) == before
    assert await kit.store.get_fold_baseline("u1", "demo-project") == FoldBaseline(generation=0, texts={})


async def test_a_later_generation_without_a_complete_baseline_has_none(kit):
    await _session_of_three(kit)
    await _fold_and_cut(kit, 3, (1,))
    # A cut stores a manifest (empty here): generation 1 has an empty baseline.
    assert await kit.store.get_fold_baseline("u1", "demo-project") == FoldBaseline(generation=1, texts={})
    snapshot = _state_docs(kit)["snapshot"]
    _state_docs(kit)["snapshot"] = {k: v for k, v in snapshot.items() if k != "baseline"}
    assert await kit.store.get_fold_baseline("u1", "demo-project") is None
    assert await kit.store.get_fold_baseline("u1", "missing") is None


async def test_a_baseline_text_of_another_generation_reads_as_none(kit):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-a", expected_generation=0, active_from_seq=3, kept_seqs=[1], registry_baseline={"review.md": "Q"}))
    name = next(d for d in _state_docs(kit) if d.startswith("baseline_"))
    _state_docs(kit)[name] = {**_state_docs(kit)[name], "generation": 0}
    assert await kit.store.get_fold_baseline("u1", "demo-project") is None


# ------------------------------------------------------------------------------------------------ attach (C2)

PEOPLE = AttachedModule(name="catalogue", params={"kind": "people", "fields": ["role", "contact"]})
LEARNING = AttachedModule(name="learning")


async def test_create_stores_the_modules_and_attach_appends_in_order(kit):
    await _seed(kit, modules=[PEOPLE])
    assert kit.records[REC]["modules"] == [{"name": "catalogue", "params": {"kind": "people",
                                                                            "fields": ["role", "contact"]}}]
    assert await kit.store.attach_module("u1", "demo-project", LEARNING, expected_count=1) is ModuleAttach.ATTACHED
    assert (await kit.store.get_project("u1", "demo-project")).modules == [PEOPLE, LEARNING]


async def test_attach_is_refused_while_a_fold_is_pending_and_writes_nothing(kit):
    await _seed(kit)
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-a", [], 1)) is not None,
            "a fold is pending")
    before = dict(kit.records[REC])
    assert await kit.store.attach_module("u1", "demo-project", LEARNING, expected_count=0) is ModuleAttach.FOLD_PENDING
    assert kit.records[REC] == before


async def test_attach_on_a_stale_count_or_a_missing_project_writes_nothing(kit):
    await _seed(kit, modules=[PEOPLE])
    assert await kit.store.attach_module("u1", "demo-project", LEARNING, expected_count=0) is ModuleAttach.CHANGED
    assert (await kit.store.get_project("u1", "demo-project")).modules == [PEOPLE]
    assert await kit.store.attach_module("u1", "missing", LEARNING, expected_count=0) is ModuleAttach.NO_PROJECT
    assert "u1:missing" not in kit.records


async def test_two_attaches_racing_on_one_count_attach_one(kit):
    await _seed(kit)
    rv = Rendezvous(parties=2)
    rv.wrap(kit.store, "_read_record")

    async def attach(module: AttachedModule) -> ModuleAttach:
        try:
            return await kit.store.attach_module("u1", "demo-project", module, expected_count=0)
        finally:
            rv.done()

    outcomes = await asyncio.gather(attach(PEOPLE), attach(LEARNING))
    require(rv.met and not rv.stalled, "both attaches read the record before either committed")
    assert sorted(o.value for o in outcomes) == ["attached", "changed"]
    assert len((await kit.store.get_project("u1", "demo-project")).modules) == 1


async def test_a_fold_notice_is_claimed_once_per_pending_fold_and_kind(kit):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold())
    assert await kit.store.claim_fold_notice("u1", "demo-project", "fold-a", "base_failed") is True
    assert await kit.store.claim_fold_notice("u1", "demo-project", "fold-a", "base_failed") is False
    assert await kit.store.claim_fold_notice("u1", "demo-project", "fold-a", "turns_missing") is True
    assert await kit.store.claim_fold_notice("u1", "demo-project", "fold-b", "base_failed") is False
    assert await kit.store.claim_fold_notice("u1", "missing", "fold-a", "base_failed") is False
    # A path record keeps the claims; a new pending fold starts with none.
    await kit.store.record_fold_path("u1", "demo-project", "fold-a", REVIEW_PATH, extra_log_lines=["a"])
    assert await kit.store.claim_fold_notice("u1", "demo-project", "fold-a", "base_failed") is False
    assert await kit.store.abandon_pending_fold("u1", "demo-project", "fold-a") is True
    await kit.store.save_pending_fold("u1", "demo-project", _full_fold("fold-b"))
    assert await kit.store.claim_fold_notice("u1", "demo-project", "fold-b", "base_failed") is True


async def test_a_blocked_notice_is_claimed_once_per_generation_and_kind(kit):
    await _three_turns(kit)
    assert await kit.store.claim_blocked_notice("u1", "demo-project", 0, "size") is True
    assert await kit.store.claim_blocked_notice("u1", "demo-project", 0, "size") is False
    assert await kit.store.claim_blocked_notice("u1", "demo-project", 0, "baseline") is True
    assert await kit.store.claim_blocked_notice("u1", "demo-project", 1, "size") is False     # not the current one
    assert await kit.store.claim_blocked_notice("u1", "missing", 0, "size") is False
    assert dict(kit.db.collection(f"{PROJECTS}/{REC}/folds").docs["blocked"]) == {
        "generation": 0, "kinds": ["baseline", "size"]}
    # No pending fold is needed; a pending fold that comes and goes leaves the claims of the generation as they were.
    await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [1], 3))
    assert await kit.store.claim_blocked_notice("u1", "demo-project", 0, "size") is False
    # A later generation starts with no claims.
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=3, kept_seqs=[1],
        state_snapshot="# State v1")) is True
    assert await kit.store.claim_blocked_notice("u1", "demo-project", 1, "size") is True
    assert await kit.store.claim_blocked_notice("u1", "demo-project", 0, "baseline") is False
    assert dict(kit.db.collection(f"{PROJECTS}/{REC}/folds").docs["blocked"]) == {"generation": 1, "kinds": ["size"]}



# ------------------------------------------------------------------------------------------------ the snapshot replace

async def _with_snapshot(kit: Kit, snapshot: str = "# State v0") -> None:
    require(await kit.store.create_project(_project(), state_snapshot=snapshot), "the project was created")


async def test_a_snapshot_replace_stores_the_edit_for_the_same_generation_and_bumps_the_revision(kit):
    await _with_snapshot(kit)
    seen = []

    def edit(text: str) -> str:
        seen.append(text)
        return text + "\n## Brief\nThe new brief."

    assert await kit.store.replace_state_snapshot("u1", "demo-project", edit) is SnapshotReplace.REPLACED
    assert seen == ["# State v0"]
    assert await kit.store.get_state_snapshot("u1", "demo-project") == "# State v0\n## Brief\nThe new brief."
    assert kit.records[REC]["session"]["snapshot_revision"] == 1
    assert (await kit.store.get_project("u1", "demo-project")).session.snapshot_revision == 1
    session = await kit.store.load_session("u1", "demo-project")     # the generation still matches: a whole read
    assert session.state_snapshot == "# State v0\n## Brief\nThe new brief."
    assert await kit.store.replace_state_snapshot("u1", "demo-project", lambda text: text + "!") \
        is SnapshotReplace.REPLACED
    assert kit.records[REC]["session"]["snapshot_revision"] == 2


async def test_a_chunked_snapshot_is_replaced_and_its_old_chunks_are_deleted(kit_db):
    kit = Kit(kit_db, chunk_bytes=50)
    await _with_snapshot(kit, WIDE * 10)
    old_chunks = set(kit.chunks("state/snapshot"))
    require(len(old_chunks) > 1, "the first snapshot is chunked")
    assert await kit.store.replace_state_snapshot("u1", "demo-project", lambda text: text.replace(
        WIDE * 10, WIDE * 12) + "\n## Brief\nsaved") is SnapshotReplace.REPLACED
    assert await kit.store.get_state_snapshot("u1", "demo-project") == WIDE * 12 + "\n## Brief\nsaved"
    chunks = set(kit.chunks("state/snapshot"))
    assert chunks and not chunks & old_chunks
    assert all(c.startswith("0r1.") for c in chunks)


async def test_a_snapshot_replace_is_refused_while_a_fold_is_pending_and_for_a_missing_project(kit):
    await _session_of_three(kit)
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-a", [], 2)) is not None,
            "the fold is stored")
    before = await kit.store.get_state_snapshot("u1", "demo-project")
    assert await kit.store.replace_state_snapshot(
        "u1", "demo-project", lambda text: "changed") is SnapshotReplace.FOLD_PENDING
    assert await kit.store.get_state_snapshot("u1", "demo-project") == before
    assert kit.records[REC]["session"].get("snapshot_revision", 0) == 0
    assert await kit.store.replace_state_snapshot(
        "u1", "missing", lambda text: "changed") is SnapshotReplace.NO_PROJECT


async def test_a_snapshot_replace_whose_edit_declines_or_whose_snapshot_is_of_another_generation_writes_nothing(kit):
    await _with_snapshot(kit)
    assert await kit.store.replace_state_snapshot(
        "u1", "demo-project", lambda text: None) is SnapshotReplace.NOT_APPLIED
    assert kit.records[REC]["session"].get("snapshot_revision", 0) == 0
    state = kit.db.collection(f"{PROJECTS}/{REC}/state")
    state.docs["snapshot"] = {**state.docs["snapshot"], "generation": 7}
    assert await kit.store.replace_state_snapshot(
        "u1", "demo-project", lambda text: "changed") is SnapshotReplace.NOT_APPLIED
    assert await kit.store.get_state_snapshot("u1", "demo-project") == "# State v0"


async def test_a_cut_after_a_snapshot_replace_writes_the_next_generation_over_it(kit):
    await _session_of_three(kit)
    assert await kit.store.replace_state_snapshot(
        "u1", "demo-project", lambda text: "# State with the saved brief") is SnapshotReplace.REPLACED
    await _fold_and_cut(kit, 3, snapshot="# State v1")
    assert await kit.store.get_state_snapshot("u1", "demo-project") == "# State v1"
    project = await kit.store.get_project("u1", "demo-project")
    assert project.session.generation == 1 and project.session.snapshot_revision == 1


# ------------------------------------------------------------------------------------------------ detach, model notice

async def test_detach_removes_the_first_equal_module_when_the_list_is_the_one_read(kit):
    from src.domain.project import ModuleDetach
    await _seed(kit, modules=[PEOPLE, LEARNING, PEOPLE])
    assert await kit.store.detach_module("u1", "demo-project", PEOPLE,
                                         expected=[PEOPLE, LEARNING, PEOPLE]) is ModuleDetach.DETACHED
    assert (await kit.store.get_project("u1", "demo-project")).modules == [LEARNING, PEOPLE]


async def test_detach_on_another_list_an_absent_module_a_pending_fold_or_no_project_writes_nothing(kit):
    from src.domain.project import ModuleDetach
    await _seed(kit, modules=[PEOPLE])
    assert await kit.store.detach_module("u1", "demo-project", PEOPLE, expected=[]) is ModuleDetach.CHANGED
    assert await kit.store.detach_module("u1", "demo-project", LEARNING,
                                         expected=[PEOPLE]) is ModuleDetach.CHANGED
    assert await kit.store.detach_module("u1", "missing", PEOPLE, expected=[PEOPLE]) is ModuleDetach.NO_PROJECT
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-a", [], 1)) is not None,
            "a fold is pending")
    before = dict(kit.records[REC])
    assert await kit.store.detach_module("u1", "demo-project", PEOPLE,
                                         expected=[PEOPLE]) is ModuleDetach.FOLD_PENDING
    assert kit.records[REC] == before and "u1:missing" not in kit.records


async def test_a_set_execution_stores_the_setting_and_no_model_notice(kit):
    await _seed(kit)
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
    assert await kit.store.set_execution("u1", "demo-project", eco) is True
    assert (await kit.store.get_project("u1", "demo-project")).execution == eco
    assert "model_notice" not in kit.records[REC]
    assert await kit.store.set_execution("u1", "missing", eco) is False


async def test_a_record_stored_with_the_retired_model_notice_still_loads(kit):
    await _seed(kit)
    kit.records[REC]["model_notice"] = True
    assert (await kit.store.get_project("u1", "demo-project")).execution == SETTING


async def test_a_record_stored_with_the_retired_clock_still_loads_and_a_field_update_leaves_the_map_alone(kit):
    # COACHING_PLATFORM_RFC §6.3 P5a: the Learning PoC's clock left the model; a record it wrote keeps the map, which
    # loads as nothing and is never rewritten by the store's field updates.
    await _seed(kit)
    stored = {"last_round_on": "2026-12-08", "last_call_on": "2026-12-07", "last_sent_on": "2026-12-08",
              "signals": [{"kind": "word-leech", "subject": "W3", "raised_on": "2026-12-08"}]}
    kit.records[REC]["clock"] = stored
    project = await kit.store.get_project("u1", "demo-project")
    assert project is not None and project.execution == SETTING and "clock" not in project.model_dump()
    assert [p.slug for p in await kit.store.list_projects("u1")] == ["demo-project"]
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
    assert await kit.store.set_execution("u1", "demo-project", eco) is True
    assert (await kit.store.get_project("u1", "demo-project")).execution == eco
    assert kit.records[REC]["clock"] == stored


async def test_a_record_stored_with_the_retired_learning_session_still_loads_and_an_append_leaves_the_map_alone(kit):
    # COACHING_PLATFORM_RFC §6.3 P5b1: the Learning PoC's open session left the model; a record it wrote keeps the map,
    # which loads as nothing and is never rewritten by a field update or by an owner turn's append (whose note path
    # once moved its last learner turn).
    await _seed(kit)
    stored = {"kind": "lesson", "why": "the garden group meeting needs questions", "plan": ["task", "practice"],
              "item": "B1", "opened_at": "2026-12-08T18:00:00+00:00", "last_learner_turn_at": "2026-12-08T18:00:00+00:00"}
    kit.records[REC]["learning_session"] = stored
    project = await kit.store.get_project("u1", "demo-project")
    assert project is not None and project.execution == SETTING and "learning_session" not in project.model_dump()
    assert [p.slug for p in await kit.store.list_projects("u1")] == ["demo-project"]
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
    assert await kit.store.set_execution("u1", "demo-project", eco) is True
    later = T0 + timedelta(days=9)
    turn = await kit.store.append_turn("u1", "demo-project", _owner(started_at=later), "turn-1", run_started_at=later)
    assert turn.seq == 1 and (await kit.store.get_project("u1", "demo-project")).execution == eco
    assert kit.records[REC]["learning_session"] == stored


async def test_a_pending_execution_is_applied_or_dropped_once_and_a_plain_set_replaces_it(kit):
    await kit.store.create_project(_project(), state_snapshot="")
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
    assert await kit.store.apply_pending_execution("u1", "demo-project") is None
    assert await kit.store.set_pending_execution("u1", "demo-project", eco) is True
    assert await kit.store.set_pending_execution("u1", "missing", eco) is False
    assert (await kit.store.get_project("u1", "demo-project")).execution == SETTING      # nothing switched yet
    assert await kit.store.apply_pending_execution("u1", "demo-project") == eco
    stored = await kit.store.get_project("u1", "demo-project")
    assert (stored.execution, stored.pending_execution) == (eco, None)
    assert await kit.store.apply_pending_execution("u1", "demo-project") is None          # once
    await kit.store.set_pending_execution("u1", "demo-project", SETTING)
    assert await kit.store.drop_pending_execution("u1", "demo-project") == SETTING
    assert await kit.store.drop_pending_execution("u1", "demo-project") is None
    assert (await kit.store.get_project("u1", "demo-project")).execution == eco
    await kit.store.set_pending_execution("u1", "demo-project", SETTING)
    await kit.store.set_execution("u1", "demo-project", eco.model_copy(update={"thinking_effort": None}))
    stored = await kit.store.get_project("u1", "demo-project")
    assert stored.pending_execution is None and stored.execution.thinking_effort is None
    assert await kit.store.drop_pending_execution("u1", "missing") is None


# ------------------------------------------------------------------------------------------------ the owner's close

CLOSED_AT = T0 + timedelta(days=18)


async def test_a_close_is_recorded_once_and_a_reopen_clears_it(kit):
    from src.domain.project import ProjectArchive, ProjectArchiving
    await _seed(kit, bound_channel="C0PROJ1")
    close = ProjectArchive(outcome="reached", archived_at=CLOSED_AT)
    assert await kit.store.archive_project("u1", "demo-project", close) is ProjectArchiving.ARCHIVED
    assert (await kit.store.get_project("u1", "demo-project")).archived == close
    assert kit.records[REC]["archived"]["outcome"] == "reached"
    assert kit.records[REC]["bound_channel"] == "C0PROJ1"            # the channel is released by the caller
    # Closed already: the stored close stands, whatever this one says.
    other = ProjectArchive(outcome="dropped", archived_at=CLOSED_AT + timedelta(hours=1))
    assert await kit.store.archive_project("u1", "demo-project", other) is ProjectArchiving.ALREADY_ARCHIVED
    assert (await kit.store.get_project("u1", "demo-project")).archived == close

    assert await kit.store.reopen_project("u1", "demo-project") == close
    assert (await kit.store.get_project("u1", "demo-project")).archived is None
    assert await kit.store.reopen_project("u1", "demo-project") is None           # not closed: nothing written
    assert await kit.store.archive_project("u1", "missing", close) is ProjectArchiving.NO_PROJECT
    assert await kit.store.reopen_project("u1", "missing") is None


async def test_the_frames_leave_with_the_close_and_its_last_fold(kit_db):
    """A closed project runs no Smart request: its prefix goes with the close, chunks included. The owner frame stays for
    the closing fold, which re-sends it, and goes with that fold's cut; an ordinary cut keeps both. A refused close
    deletes nothing. Each frame holds the generation key."""
    from src.domain.project import ProjectArchive, ProjectArchiving
    kit = Kit(kit_db, chunk_bytes=40)
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1")
    long_system = "You are Alek, planning the garden shed. " * 4
    require(await kit.store.save_request_frame("u1", "demo-project", _frame(1, long_system)), "the owner frame is stored")
    require(await kit.store.claim_prefix_frame("u1", "demo-project", _frame(0, long_system)) is not None,
            "the prefix is stored")
    frames = kit.db.collection(f"{PROJECTS}/{REC}/frames").docs
    require(set(frames) == {"last_owner", "prefix"} and kit.chunks("frames/prefix") and kit.chunks("frames/last_owner"),
            "both frames are stored in chunks")
    # An ordinary fold's cut keeps both (the next generation's first request replaces the prefix).
    await _fold_and_cut(kit, active_from_seq=2)
    assert set(frames) == {"last_owner", "prefix"}
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-b", [], 2, generation=1)) is not None,
            "a fold is pending")
    close = ProjectArchive(outcome="reached", archived_at=CLOSED_AT)
    assert await kit.store.archive_project("u1", "demo-project", close) is ProjectArchiving.FOLD_PENDING
    assert set(frames) == {"last_owner", "prefix"}                        # a refused close deletes nothing
    require(await kit.store.abandon_pending_fold("u1", "demo-project", "fold-b"), "the fold is abandoned")
    assert await kit.store.archive_project("u1", "demo-project", close) is ProjectArchiving.ARCHIVED
    assert set(frames) == {"last_owner"} and kit.chunks("frames/prefix") == {} and kit.chunks("frames/last_owner")
    assert await kit.store.get_prefix_frame("u1", "demo-project") is None
    assert await kit.store.get_request_frame("u1", "demo-project") is not None    # the closing fold re-sends it
    closing = _fold("fold-close", [], 2, generation=1).model_copy(update={"closing": True})
    require(await kit.store.save_pending_fold("u1", "demo-project", closing) is not None, "the closing fold is stored")
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-close", expected_generation=1, active_from_seq=2, kept_seqs=[], state_snapshot="# State v2"))
    assert frames == {} and kit.chunks("frames/last_owner") == {}
    assert await kit.store.get_request_frame("u1", "demo-project") is None


async def test_a_close_is_refused_while_a_fold_output_is_stored(kit):
    from src.domain.project import ProjectArchive, ProjectArchiving
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1")
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-a", [], 2)) is not None,
            "a fold is pending")
    close = ProjectArchive(outcome="reached", archived_at=CLOSED_AT)
    assert await kit.store.archive_project("u1", "demo-project", close) is ProjectArchiving.FOLD_PENDING
    assert (await kit.store.get_project("u1", "demo-project")).archived is None


async def test_a_closed_project_stores_only_its_closing_folds_output(kit):
    from src.domain.project import ProjectArchive
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1")
    await kit.store.archive_project("u1", "demo-project", ProjectArchive(outcome="reached", archived_at=CLOSED_AT))
    # A fold whose call began before the close: refused, nothing written.
    assert await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-idle", [], 2)) is None
    assert (await kit.store.get_project("u1", "demo-project")).pending_fold_id is None
    closing = _fold("fold-close", [], 2).model_copy(update={"closing": True})
    stored = await kit.store.save_pending_fold("u1", "demo-project", closing)
    assert stored is not None and stored.closing is True
    read = await kit.store.get_pending_fold("u1", "demo-project")
    assert (read.fold_id, read.closing) == ("fold-close", True)


async def test_an_open_projects_fold_is_stored_as_not_closing(kit):
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1")
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-a", [], 2)) is not None, "stored")
    assert (await kit.store.get_pending_fold("u1", "demo-project")).closing is False


# ------------------------------------------------------------------------------------------------ title and aliases

async def test_a_projects_title_and_aliases_round_trip_and_a_record_without_them_reads_none(kit):
    await _seed(kit, slug="garden-shed", title="Garden shed", aliases=["shed", "Коїмбра"])
    stored = await kit.store.get_project("u1", "garden-shed")
    assert (stored.title, stored.aliases) == ("Garden shed", ["shed", "Коїмбра"])
    assert (kit.records["u1:garden-shed"]["title"], kit.records["u1:garden-shed"]["aliases"]) == (
        "Garden shed", ["shed", "Коїмбра"])
    await _seed(kit)                                                   # made before titles
    legacy = await kit.store.get_project("u1", "demo-project")
    assert (legacy.title, legacy.aliases) == (None, [])


async def test_names_are_set_only_over_the_names_the_caller_read_and_never_on_a_closed_project(kit):
    from src.domain.project import NamesChange, ProjectArchive
    await _seed(kit, bound_channel="C0PROJ1")
    assert await kit.store.set_names("u1", "demo-project", "Garden shed", ["shed"], expected_title=None,
                                     expected_aliases=[]) is NamesChange.SET
    record = kit.records[REC]
    assert (record["title"], record["aliases"], record["slug"], record["bound_channel"]) == (
        "Garden shed", ["shed"], "demo-project", "C0PROJ1")         # the id and the binding stay
    # The names read before that rename are stale now: nothing is written.
    assert await kit.store.set_names("u1", "demo-project", "Tool hut", [], expected_title=None,
                                     expected_aliases=[]) is NamesChange.CHANGED
    assert await kit.store.set_names("u1", "demo-project", "Garden shed", [], expected_title="Garden shed",
                                     expected_aliases=["hut"]) is NamesChange.CHANGED
    assert (kit.records[REC]["title"], kit.records[REC]["aliases"]) == ("Garden shed", ["shed"])
    assert await kit.store.set_names("u1", "demo-project", "Garden shed", [], expected_title="Garden shed",
                                     expected_aliases=["shed"]) is NamesChange.SET
    assert kit.records[REC]["aliases"] == []
    await kit.store.archive_project("u1", "demo-project", ProjectArchive(outcome="reached", archived_at=CLOSED_AT))
    assert await kit.store.set_names("u1", "demo-project", "Tool hut", [], expected_title="Garden shed",
                                     expected_aliases=[]) is NamesChange.ARCHIVED
    assert kit.records[REC]["title"] == "Garden shed"
    assert await kit.store.set_names("u1", "missing", "Tool hut", [], expected_title=None,
                                     expected_aliases=[]) is NamesChange.NO_PROJECT


SHED_LINE = "A dry garden shed, standing and locking by June"


async def test_the_description_round_trips_and_is_set_only_over_the_one_the_caller_read(kit):
    from src.domain.project import NamesChange
    await _seed(kit, slug="garden-shed", title="Garden shed", description=SHED_LINE)
    assert (await kit.store.get_project("u1", "garden-shed")).description == SHED_LINE
    assert kit.records["u1:garden-shed"]["description"] == SHED_LINE
    await _seed(kit)                                                   # made before descriptions
    assert (await kit.store.get_project("u1", "demo-project")).description is None
    # A caller that read no description (the default) writes nothing over one that is there.
    assert await kit.store.set_names("u1", "garden-shed", "Garden shed", [], expected_title="Garden shed",
                                     expected_aliases=[]) is NamesChange.CHANGED
    assert await kit.store.set_names("u1", "garden-shed", "Garden shed", [], expected_title="Garden shed",
                                     expected_aliases=[], description="A tool shed",
                                     expected_description="Another sentence") is NamesChange.CHANGED
    assert kit.records["u1:garden-shed"]["description"] == SHED_LINE
    assert await kit.store.set_names("u1", "garden-shed", "Garden shed", [], expected_title="Garden shed",
                                     expected_aliases=[], description="A tool shed",
                                     expected_description=SHED_LINE) is NamesChange.SET
    assert (kit.records["u1:garden-shed"]["title"], kit.records["u1:garden-shed"]["description"]) == (
        "Garden shed", "A tool shed")
    assert await kit.store.set_names("u1", "demo-project", "Herb bed", [], expected_title=None, expected_aliases=[],
                                     description=SHED_LINE) is NamesChange.SET
    assert (await kit.store.get_project("u1", "demo-project")).description == SHED_LINE


async def test_the_fold_never_writes_the_description(kit):
    await _seed(kit, title="Garden shed", description=SHED_LINE)
    for n, draft in enumerate((_owner(), _member(), _background()), start=1):
        await kit.store.append_turn("u1", "demo-project", draft, f"turn-{n}")
    await _fold_and_cut(kit, 3, kept=(1,), snapshot="# State v1\nDescription: something else")
    record = await kit.store.get_project("u1", "demo-project")
    require(record.session.generation == 1, "the cut committed")
    assert (record.title, record.description) == ("Garden shed", SHED_LINE)


# ------------------------------------------------------------------------------------------------ spend (S6)

def _spend_doc(kit: Kit, rec: str = REC):
    return kit.db.collection(f"{PROJECTS}/{rec}/usage").docs.get("summary")


def _tag(kind: ProjectSpendKind, slug: str = "demo-project") -> ProjectBillingTag:
    return ProjectBillingTag(user_id="u1", slug=slug, kind=kind)


async def test_spend_adds_each_cost_to_the_total_the_kind_and_the_day(kit):
    await _seed(kit)
    d1, d2 = date(2026, 12, 4), date(2026, 12, 5)
    await kit.store.record(_tag(ProjectSpendKind.TURN), 0.5, d1)
    await kit.store.record(_tag(ProjectSpendKind.TURN), 0.25, d1)
    await kit.store.record(_tag(ProjectSpendKind.FOLD), 2.0, d2)
    assert _spend_doc(kit) == {
        "total_usd": 2.75,
        "by_kind": {"turn": 0.75, "fold": 2.0},
        "by_day": {"2026-12-04": {"total": 0.75, "turn": 0.75}, "2026-12-05": {"total": 2.0, "fold": 2.0}},
    }
    assert await kit.store.get_spend("u1", "demo-project") == {
        d1: DaySpend(total=0.75, by_kind={ProjectSpendKind.TURN: 0.75}),
        d2: DaySpend(total=2.0, by_kind={ProjectSpendKind.FOLD: 2.0}),
    }


async def test_concurrent_spend_records_of_one_project_all_add_up(kit):
    await _seed(kit)
    await asyncio.gather(*(kit.store.record(_tag(ProjectSpendKind.KEEPALIVE), 0.5, date(2026, 12, 4))
                           for _ in range(8)))
    doc = _spend_doc(kit)
    assert doc["total_usd"] == 4.0 and doc["by_kind"] == {"keepalive": 4.0}
    assert doc["by_day"] == {"2026-12-04": {"total": 4.0, "keepalive": 4.0}}


async def test_spend_is_kept_per_project_and_empty_for_a_project_with_none(kit):
    await _seed(kit)
    await _seed(kit, slug="herb-bed")
    await kit.store.record(_tag(ProjectSpendKind.TURN, "herb-bed"), 1.0, date(2026, 12, 4))
    assert await kit.store.get_spend("u1", "demo-project") == {}
    assert await kit.store.get_spend("u1", "missing") == {}
    assert _spend_doc(kit) is None and _spend_doc(kit, "u1:herb-bed")["total_usd"] == 1.0


async def test_spend_read_leaves_out_a_key_that_is_not_a_day_and_counts_an_unknown_kind_in_its_day_total(kit):
    await _seed(kit)
    await kit.db.collection(f"{PROJECTS}/{REC}/usage").document("summary").set({
        "total_usd": 5.0, "by_kind": {"turn": 2.0, "audit": 3.0},
        "by_day": {"2026-12-04": {"total": 5.0, "turn": 2.0, "audit": 3.0}, "someday": {"total": 1.0}},
    })
    assert await kit.store.get_spend("u1", "demo-project") == {
        date(2026, 12, 4): DaySpend(total=5.0, by_kind={ProjectSpendKind.TURN: 2.0})}


# ------------------------------------------------------------------------------------------------ the mode history

def _entry(mode: str, generation: int = 0, proposal: str | None = None, since: datetime = T0) -> ProjectModeEntry:
    return ProjectModeEntry(mode=mode, since=since, generation=generation, proposal=proposal)


async def test_a_mode_is_appended_over_the_current_one_the_caller_read_and_nothing_else_changes(kit):
    from src.domain.project import ModeChange
    await _seed(kit, slug="garden-shed", template="goal")
    rec = "u1:garden-shed"
    before = {k: v for k, v in kit.records[rec].items() if k != "modes"}
    first = _entry("goal-shaping", proposal="K7")
    assert await kit.store.append_mode("u1", "garden-shed", first, expected_current=None) is ModeChange.SET
    project = await kit.store.get_project("u1", "garden-shed")
    assert project.modes == [first] and project.mode == "goal-shaping"
    second = _entry("goal-dispatcher", generation=0, since=T0 + timedelta(days=1))
    assert await kit.store.append_mode("u1", "garden-shed", second,
                                       expected_current="goal-shaping") is ModeChange.SET
    project = await kit.store.get_project("u1", "garden-shed")
    assert project.modes == [first, second] and project.mode == "goal-dispatcher"
    assert {k: v for k, v in kit.records[rec].items() if k != "modes"} == before   # generation and the rest stay


async def test_a_stale_wrong_typed_closed_or_missing_mode_append_writes_nothing(kit):
    from src.domain.project import ModeChange, ProjectArchive
    await _seed(kit, slug="garden-shed", template="goal")
    rec = "u1:garden-shed"
    assert await kit.store.append_mode("u1", "garden-shed", _entry("goal-engineer"),
                                       expected_current=None) is ModeChange.SET
    assert await kit.store.append_mode("u1", "garden-shed", _entry("goal-mapping"),
                                       expected_current=None) is ModeChange.CHANGED
    assert await kit.store.append_mode("u1", "garden-shed", _entry("goal-mapping"),
                                       expected_current="goal-shaping") is ModeChange.CHANGED
    assert await kit.store.append_mode("u1", "garden-shed", _entry("area-topic"),
                                       expected_current="goal-engineer") is ModeChange.WRONG_TYPE
    assert [e["mode"] for e in kit.records[rec]["modes"]] == ["goal-engineer"]
    await kit.store.archive_project("u1", "garden-shed", ProjectArchive(outcome="reached", archived_at=CLOSED_AT))
    assert await kit.store.append_mode("u1", "garden-shed", _entry("goal-mapping"),
                                       expected_current="goal-engineer") is ModeChange.ARCHIVED
    assert [e["mode"] for e in kit.records[rec]["modes"]] == ["goal-engineer"]
    assert await kit.store.append_mode("u1", "missing", _entry("goal-mapping"),
                                       expected_current=None) is ModeChange.NO_PROJECT


async def test_a_cut_stores_the_modes_logged_watermark_only_when_it_carries_one(kit):
    await _session_of_three(kit)
    await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-a", [], 2))
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-a", expected_generation=0, active_from_seq=2, kept_seqs=[], modes_logged=2)) is True
    assert kit.records[REC]["session"]["modes_logged"] == 2
    await kit.store.save_pending_fold("u1", "demo-project", _fold("fold-b", [], 3, generation=1))
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="fold-b", expected_generation=1, active_from_seq=3, kept_seqs=[])) is True
    assert kit.records[REC]["session"]["modes_logged"] == 2


# ------------------------------------------------------------------------------------------------ the family

T1 = T0 + timedelta(days=1)
SHED = "A dry garden shed: roofing felt on, door hung, lock fitted"
GARDEN = "A kitchen garden: beds chosen, built and sown"
SUMMARY = SubprojectSummary(done="Walls up with Robin", result="The shed is dry and locks", ending="Reached in February")


def _child(sid: str = "S1", title: str = "Garden shed", purpose: str = SHED, mode: str = "goal-dispatcher") -> Subproject:
    return Subproject(id=sid, title=title, description=purpose, template="goal", modes=[_entry(mode, since=T1)],
                      created_at=T1, generation=0, proposal="K7")


def _shaping() -> Subproject:
    return _child("S2", "Kitchen garden", GARDEN, "goal-shaping")


def _opened(child: Subproject, proposal: str | None = "K7") -> StructureEvent:
    return StructureEvent(kind=StructureEventKind.OPENED, subproject=child.id, at=T1, proposal=proposal,
                          value=child.mode)


def _open(*children: Subproject, proposal: str | None = "K7", digest: str | None = None):
    return StructureChange(opens=children, closes={}, modes={}, names={}, proposal=proposal, expected_digest=digest,
                           events=tuple(_opened(c, proposal) for c in children))


def _mode_change(sid: str, mode: str, expected: str | None) -> StructureChange:
    event = StructureEvent(kind=StructureEventKind.MODE, subproject=sid, at=T1, proposal="K8", value=mode,
                           previous=expected)
    return StructureChange(closes={}, modes={sid: _entry(mode, since=T1)}, names={}, events=(event,), proposal="K8",
                           expected_digest=None, expected_modes={sid: expected})


def _close_change(sid: str = "S1", **over) -> StructureChange:
    close = SubprojectClose(outcome="reached", summary=SUMMARY, closed_at=T1, generation=0, proposal="K8")
    event = StructureEvent(kind=StructureEventKind.CLOSED, subproject=sid, at=T1, proposal="K8", value="reached")
    fields = dict(closes={sid: close}, modes={}, names={}, events=(event,), proposal="K8", expected_digest=None)
    fields.update(over)
    return StructureChange(**fields)


async def test_open_a_child_then_a_repeated_press_is_already(kit):
    await _seed(kit)
    assert await kit.store.change_structure("u1", "demo-project", _open(_child())) is StructureOutcome.APPLIED
    project = await kit.store.get_project("u1", "demo-project")
    assert [c.id for c in project.subprojects] == ["S1"] and project.subprojects[0].mode == "goal-dispatcher"
    assert [(e.kind, e.subproject, e.proposal) for e in project.structure] == [(StructureEventKind.OPENED, "S1", "K7")]
    assert kit.records[REC]["structure"][0]["kind"] == "opened"
    assert await kit.store.change_structure("u1", "demo-project", _open(_child())) is StructureOutcome.ALREADY
    assert len((await kit.store.get_project("u1", "demo-project")).structure) == 1


async def test_a_stale_digest_changes_nothing(kit):
    project = await _seed(kit)
    stale = children_digest(project)
    await kit.store.change_structure("u1", "demo-project", _open(_child()))
    assert await kit.store.change_structure(
        "u1", "demo-project", _open(_shaping(), proposal="K9", digest=stale)) is StructureOutcome.CHANGED
    assert [c.id for c in (await kit.store.get_project("u1", "demo-project")).subprojects] == ["S1"]
    fresh = children_digest(await kit.store.get_project("u1", "demo-project"))
    assert await kit.store.change_structure(
        "u1", "demo-project", _open(_shaping(), proposal="K9", digest=fresh)) is StructureOutcome.APPLIED


async def test_a_sixth_open_child_is_refused_and_nothing_is_written(kit):
    await _seed(kit)
    five = tuple(_child(f"S{n}", f"Part {n}") for n in range(1, 6))
    assert await kit.store.change_structure("u1", "demo-project", _open(*five)) is StructureOutcome.APPLIED
    assert await kit.store.change_structure(
        "u1", "demo-project", _open(_child("S6", "Part 6"), proposal="K9")) is StructureOutcome.REFUSED
    project = await kit.store.get_project("u1", "demo-project")
    assert len(project.subprojects) == 5 and len(project.structure) == 5


async def test_a_stale_expected_mode_and_an_unknown_child_change_nothing(kit):
    await _seed(kit)
    await kit.store.change_structure("u1", "demo-project", _open(_child()))
    assert await kit.store.change_structure(
        "u1", "demo-project", _mode_change("S1", "goal-shaping", "goal-shaping")) is StructureOutcome.CHANGED
    assert await kit.store.change_structure(
        "u1", "demo-project", _mode_change("S3", "goal-shaping", None)) is StructureOutcome.CHANGED
    assert len((await kit.store.get_project("u1", "demo-project")).subproject("S1").modes) == 1


async def test_close_and_rename_a_child_and_closing_an_unknown_one_is_refused(kit):
    await _seed(kit)
    await kit.store.change_structure("u1", "demo-project", _open(_child()))
    rename = StructureEvent(kind=StructureEventKind.RENAMED, subproject="S1", at=T1, proposal="K8",
                            previous="Garden shed")
    change = _close_change(names={"S1": ("Shed", ("hut",), SHED)}, events=(rename,))
    assert await kit.store.change_structure("u1", "demo-project", change) is StructureOutcome.APPLIED
    child = (await kit.store.get_project("u1", "demo-project")).subproject("S1")
    assert (child.title, child.aliases, child.is_open, child.closed.outcome) == ("Shed", ["hut"], False, "reached")
    assert await kit.store.change_structure(
        "u1", "demo-project", _close_change("S4", proposal="K9")) is StructureOutcome.REFUSED


async def test_missing_and_closed_projects(kit):
    assert await kit.store.change_structure("u1", "missing", _open(_child())) is StructureOutcome.NO_PROJECT
    await _seed(kit)
    require(await kit.store.archive_project("u1", "demo-project", ProjectArchive(
        outcome="closed", archived_at=T1)) is not None, "archived")
    assert await kit.store.change_structure("u1", "demo-project", _open(_child())) is StructureOutcome.ARCHIVED


async def _cut(kit: Kit, fold_id: str, generation: int, **fields) -> bool:
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold(fold_id, [], 1, generation=generation))
            is not None, "the fold is stored")
    return await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id=fold_id, expected_generation=generation, active_from_seq=1, state_snapshot="# State", **fields))


async def test_a_cut_writes_child_snapshots_and_the_next_cut_drops_the_missing_one(kit):
    await _seed(kit)
    await kit.store.change_structure("u1", "demo-project", _open(_child(), _shaping()))
    assert await _cut(kit, "u1:demo-project:0", 0, subproject_snapshots={"S1": "# S1 state", "S2": "# S2 state"},
                      structure_logged=2) is True
    session = await kit.store.load_session("u1", "demo-project")
    assert session.subproject_snapshots == {"S1": "# S1 state", "S2": "# S2 state"}
    assert session.project.session.structure_logged == 2
    assert await _cut(kit, "u1:demo-project:1", 1, subproject_snapshots={"S1": "# S1 next"}) is True
    docs = kit.db.collection(f"{PROJECTS}/{REC}/state").docs
    assert "snapshot_S2" not in docs and docs["snapshot_S1"]["generation"] == 2
    session = await kit.store.load_session("u1", "demo-project")
    assert session.subproject_snapshots == {"S1": "# S1 next"}
    assert session.project.session.structure_logged == 2


async def test_a_cut_without_child_snapshots_leaves_them_and_a_stale_one_is_not_returned(kit):
    await _seed(kit)
    await kit.store.change_structure("u1", "demo-project", _open(_child()))
    require(await _cut(kit, "u1:demo-project:0", 0, subproject_snapshots={"S1": "# S1 state"}), "first cut")
    require(await _cut(kit, "u1:demo-project:1", 1), "second cut")
    docs = kit.db.collection(f"{PROJECTS}/{REC}/state").docs
    assert docs["snapshot_S1"]["generation"] == 1
    assert (await kit.store.load_session("u1", "demo-project")).subproject_snapshots == {}


async def test_a_cut_marks_closed_children_folded(kit):
    await _seed(kit)
    await kit.store.change_structure("u1", "demo-project", _open(_child()))
    await kit.store.change_structure("u1", "demo-project", _close_change())
    assert (await kit.store.get_project("u1", "demo-project")).subproject("S1").closed.folded is False
    require(await _cut(kit, "u1:demo-project:0", 0, closed_folded=["S1"]), "the cut")
    assert (await kit.store.get_project("u1", "demo-project")).subproject("S1").closed.folded is True


async def test_child_snapshots_count_toward_the_commit_size(kit, monkeypatch):
    await _seed(kit)
    await kit.store.change_structure("u1", "demo-project", _open(_child()))
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [], 1)) is not None,
            "the fold is stored")
    monkeypatch.setattr(store_module, "MAX_CONTENT_BYTES", 100)
    with pytest.raises(ProjectContentTooLarge):
        await kit.store.commit_cut("u1", "demo-project", SessionCut(
            fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=1, state_snapshot="# S",
            subproject_snapshots={"S1": "x" * 200}))


async def test_a_structure_change_is_applied_while_a_fold_is_pending(kit):
    # The press writes the record only: the pending fold applies the events up to its stored structure_through and
    # the next fold the rest, so neither an open with a move nor a mode change waits for it.
    await _seed(kit)
    await kit.store.change_structure("u1", "demo-project", _open(_child()))
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [], 1)) is not None,
            "a fold is pending")
    moved = StructureEvent(kind=StructureEventKind.MOVED, subproject="S2", at=T1, proposal="K9", item="T3", source="")
    change = StructureChange(opens=(_shaping(),), closes={}, modes={}, names={}, proposal="K9", expected_digest=None,
                             events=(_opened(_shaping(), "K9"), moved))
    assert await kit.store.change_structure("u1", "demo-project", change) is StructureOutcome.APPLIED
    assert await kit.store.change_structure(
        "u1", "demo-project", _mode_change("S1", "goal-shaping", "goal-dispatcher")) is StructureOutcome.APPLIED
    project = await kit.store.get_project("u1", "demo-project")
    assert [e.kind for e in project.structure] == [StructureEventKind.OPENED, StructureEventKind.OPENED,
                                                   StructureEventKind.MOVED, StructureEventKind.MODE]
    assert [c.id for c in project.subprojects] == ["S1", "S2"] and project.pending_fold_id is not None


async def test_each_cut_records_what_raised_it_and_the_next_cut_replaces_it(kit):
    """`cut_by` belongs to the generation its cut starts, like the thread: written by every cut, None included."""
    from src.domain.project_fold_task_keys import FoldTrigger
    await _three_turns(kit)
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:0", [], 4)) is not None,
            "the first fold is stored")
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:0", expected_generation=0, active_from_seq=4, cut_by=FoldTrigger.NEW)) is True
    assert kit.records[REC]["session"]["cut_by"] == "new"
    state = (await kit.store.get_project("u1", "demo-project")).session
    assert state.cut_by is FoldTrigger.NEW and state.restarted_since_owner_turn()
    require(await kit.store.save_pending_fold("u1", "demo-project", _fold("u1:demo-project:1", [], 4,
                                                                           generation=1)) is not None,
            "the second fold is stored")
    assert await kit.store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="u1:demo-project:1", expected_generation=1, active_from_seq=4)) is True
    assert (await kit.store.get_project("u1", "demo-project")).session.cut_by is None


# ------------------------------------------------------------------------------------------------ the learning state
# The latest turn note of any project (alek-ops designs/learning_state_layer.md §3.5): every write is conditional on
# the record the transaction read.

def _reply_note(step: str):
    from src.domain.turn_note import ReplyNote
    return ReplyNote(reply_purpose=f"{step}: two counter questions, pick the one that asks where",
                     expected_answer="the second; a wrong pick means the question word reads as a statement",
                     next_step="two more items like it, then mixed ones")


async def _learner_turn(kit: Kit, turn_id: str, started: datetime, note=None, **over):
    return await kit.store.append_turn("u1", "demo-project", _owner(started_at=started, **over), turn_id,
                                       note=note, run_started_at=started)


async def test_the_latest_note_round_trips(kit):
    from src.domain.turn_note import TurnNote
    project = _project(turn_note=TurnNote(**_reply_note("step 3").model_dump(), run_started_at=T0,
                                          missed_at=T0 + timedelta(minutes=2)))
    assert await kit.store.create_project(project) is True
    assert await kit.store.get_project("u1", "demo-project") == project


async def test_a_reply_stores_its_note_and_other_appends_leave_it(kit):
    await _seed(kit)
    await kit.store.append_turn("u1", "demo-project", _member(), "turn-m")        # a member's message: no note field
    assert "turn_note" not in kit.records[REC] or kit.records[REC]["turn_note"] is None
    turn = await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert turn.seq == 2 and stored is not None and stored.run_started_at == T0
    assert stored.reply_purpose.startswith("step 1") and stored.missed_at is None
    await kit.store.append_turn("u1", "demo-project", _background(), "turn-b")    # no run_started_at: untouched
    assert (await kit.store.get_project("u1", "demo-project")).turn_note == stored


async def test_a_note_without_its_runs_start_or_on_a_member_turn_never_fails_the_turn(kit):
    # The note is never a reason to fail a turn: the turn is stored and the note left as it is.
    await _seed(kit)
    owner = await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1", note=_reply_note("step 1"))
    member = await kit.store.append_turn("u1", "demo-project", _member(), "turn-2", note=_reply_note("step 2"),
                                         run_started_at=T0)
    assert (owner.seq, member.seq) == (1, 2) and set(kit.turns()) == {"000000001", "000000002"}
    assert (await kit.store.get_project("u1", "demo-project")).turn_note is None


async def test_an_unanswered_learner_turn_misses_no_note(kit):
    # No reply was stored (the fallback answered), so no note was missed.
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))
    before = (await kit.store.get_project("u1", "demo-project")).turn_note
    later = T0 + timedelta(minutes=4)
    turn = await kit.store.append_turn("u1", "demo-project", ProjectTurnDraft(
        kind=TurnKind.OWNER, created_at=later, started_at=later, text="and the change?", unanswered="fallback"),
        "turn-2", run_started_at=later)
    assert turn.seq == 2
    project = await kit.store.get_project("u1", "demo-project")
    assert project.turn_note == before and project.turn_note.missed_at is None


async def test_a_note_with_a_blank_part_stores_the_reply_and_marks_the_note_missed(kit):
    from src.domain.turn_note import ReplyNote
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))
    blank = ReplyNote.model_construct(reply_purpose=" ", expected_answer="the price question",
                                      next_step="the change question")
    later = T0 + timedelta(minutes=3)
    turn = await _learner_turn(kit, "turn-2", later, note=blank, answer="How much is it?")
    assert turn.seq == 2 and (await kit.store.load_turns("u1", "demo-project", [2]))[0].answer == "How much is it?"
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert stored.reply_purpose.startswith("step 1") and stored.missed_at == later


async def test_a_note_part_over_the_cap_is_cut_to_it_and_the_reply_is_stored(kit):
    from src.domain.turn_note import NOTE_PART_MAX_CHARS
    await _seed(kit)
    long_note = _reply_note("step 1").model_copy(update={"expected_answer": "x" * (NOTE_PART_MAX_CHARS + 120)})
    turn = await _learner_turn(kit, "turn-1", T0, note=long_note, answer="Ask me the price.")
    assert (await kit.store.load_turns("u1", "demo-project", [turn.seq]))[0].answer == "Ask me the price."
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert stored.expected_answer == "x" * NOTE_PART_MAX_CHARS and stored.reply_purpose.startswith("step 1")
    assert len(kit.records[REC]["turn_note"]["expected_answer"]) == NOTE_PART_MAX_CHARS


async def test_a_note_part_of_words_over_the_cap_is_kept_to_its_last_whole_word(kit):
    from src.domain.turn_note import NOTE_PART_MAX_CHARS
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1").model_copy(
        update={"expected_answer": "practice " * 60}))
    kept = (await kit.store.get_project("u1", "demo-project")).turn_note.expected_answer
    assert len(kept) <= NOTE_PART_MAX_CHARS and set(kept.split()) == {"practice"}


async def test_the_run_that_started_later_keeps_the_latest_note_and_a_later_miss_marks_it(kit):
    await _seed(kit)
    later, earlier = T0 + timedelta(minutes=5), T0 + timedelta(minutes=1)
    await _learner_turn(kit, "turn-late", later, note=_reply_note("step 4"))
    await _learner_turn(kit, "turn-early", earlier, note=_reply_note("step 3"))      # stored after, started before
    await _learner_turn(kit, "turn-early-miss", earlier)                            # an older run's miss
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert stored.reply_purpose.startswith("step 4") and stored.run_started_at == later and stored.missed_at is None

    missed_at = T0 + timedelta(minutes=9)
    await kit.store.append_turn("u1", "demo-project", _background(), "turn-clock", run_started_at=missed_at)
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert stored.reply_purpose.startswith("step 4") and stored.missed_at == missed_at   # the note stays, marked

    await _learner_turn(kit, "turn-next", T0 + timedelta(minutes=12), note=_reply_note("step 5"))
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert stored.reply_purpose.startswith("step 5") and stored.missed_at is None


async def test_two_replies_racing_keep_the_later_started_runs_note(kit):
    # Both appends read the record before either commits: the loser re-runs on the winner's record and its note,
    # older or newer, is judged against what the winner wrote.
    await _seed(kit)
    rv = Rendezvous(parties=2)
    rv.wrap(kit.store, "_read_record")

    async def run(coro):
        try:
            return await coro
        finally:
            rv.done()

    later = T0 + timedelta(minutes=2)
    await asyncio.gather(run(_learner_turn(kit, "turn-a", T0, note=_reply_note("step 1"))),
                         run(_learner_turn(kit, "turn-b", later, note=_reply_note("step 2"))))
    require(rv.met and not rv.stalled, "both appends read the record before either committed")
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert stored.run_started_at == later and stored.reply_purpose.startswith("step 2")
    assert kit.records[REC]["session"]["next_seq"] == 3


# ------------------------------------------------------------------------------------------------ the owner's `$new`
# Only the owner's `$new` command clears the turn note (decisions/project_turn_note.md): every fold keeps it, a model
# switch's `new` fold included, and a run that started before the clear writes no note after it.

async def test_the_owners_new_clears_the_note_and_a_run_that_started_before_it_writes_none_after(kit):
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))
    cleared_at = T0 + timedelta(minutes=10)
    assert await kit.store.clear_turn_note("u1", "demo-project", cleared_at) is True
    project = await kit.store.get_project("u1", "demo-project")
    assert project.turn_note is None and project.session.note_cleared_at == cleared_at

    straggler = await _learner_turn(kit, "turn-2", T0 + timedelta(minutes=5), note=_reply_note("step 2"))
    assert straggler.seq == 2                                       # the reply is stored, only its note is refused
    assert (await kit.store.get_project("u1", "demo-project")).turn_note is None
    await _learner_turn(kit, "turn-3", T0 + timedelta(minutes=11), note=_reply_note("step 3"))
    stored = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert stored.reply_purpose.startswith("step 3")                # a run that started after the clear writes its note


async def test_a_clear_for_a_missing_project_is_refused(kit):
    assert await kit.store.clear_turn_note("u1", "missing", T0) is False


async def test_a_fold_keeps_the_note_and_so_does_a_model_switchs_new_fold(kit):
    from src.domain.project_fold_task_keys import FoldTrigger
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))
    kept = (await kit.store.get_project("u1", "demo-project")).turn_note
    assert await _cut(kit, "u1:demo-project:0", 0, cut_by=FoldTrigger.IDLE) is True
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
    await kit.store.set_pending_execution("u1", "demo-project", eco)
    assert await _cut(kit, "u1:demo-project:1", 1, cut_by=FoldTrigger.NEW) is True
    project = await kit.store.get_project("u1", "demo-project")
    assert project.execution == eco and project.turn_note == kept and project.session.note_cleared_at is None


async def test_a_plan_checks_spend_is_kept_under_its_own_kind_and_a_record_without_one_still_reads(kit):
    await _seed(kit)
    d = date(2026, 12, 4)
    await kit.store.record(_tag(ProjectSpendKind.TURN), 0.5, d)
    assert (await kit.store.get_spend("u1", "demo-project"))[d].by_kind == {ProjectSpendKind.TURN: 0.5}
    await kit.store.record(_tag(ProjectSpendKind.PLAN_CHECK), 0.25, d)
    assert await kit.store.get_spend("u1", "demo-project") == {
        d: DaySpend(0.75, {ProjectSpendKind.TURN: 0.5, ProjectSpendKind.PLAN_CHECK: 0.25})}


# ------------------------------------------------------------------------------------------ the note of a silent run

async def _silent(kit):
    """The silent run's note while it stands, as the next run is shown it."""
    project = await kit.store.get_project("u1", "demo-project")
    return standing_silence(await kit.store.silent_note("u1", "demo-project"), project.turn_note,
                            project.session.note_cleared_at)


async def test_a_silent_runs_note_is_kept_with_no_turn_and_leaves_the_turn_note(kit):
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))
    before = await kit.store.get_project("u1", "demo-project")
    at = T0 + timedelta(minutes=5)
    assert await kit.store.keep_silent_note("u1", "demo-project", _reply_note("silent 1"), at) is True
    kept = await _silent(kit)
    assert kept.reply_purpose.startswith("silent 1") and kept.run_started_at == at
    assert await kit.store.get_project("u1", "demo-project") == before


async def test_a_silent_note_changes_no_field_of_the_record_so_an_older_revision_still_reads_the_project(kit):
    """`Project` refuses a field it does not know, and `list_projects` reads every project of the owner."""
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))
    ref = kit.store._ref("u1", "demo-project")
    before = (await ref.get()).to_dict()
    await kit.store.keep_silent_note("u1", "demo-project", _reply_note("silent"), T0 + timedelta(minutes=5))
    assert (await ref.get()).to_dict() == before


async def test_a_silent_note_that_does_not_read_is_none_and_the_next_one_takes_its_place(kit):
    await _seed(kit)
    kept_at = kit.store._silent_note_ref(kit.store._ref("u1", "demo-project"))
    await kept_at.set({"reply_purpose": "toy", "of_a_later_revision": 1})
    assert await kit.store.silent_note("u1", "demo-project") is None
    assert await kit.store.keep_silent_note("u1", "demo-project", _reply_note("silent"), T0) is True
    assert (await _silent(kit)).run_started_at == T0


async def test_a_silent_run_that_started_before_a_stored_reply_or_a_later_silence_writes_nothing(kit):
    await _seed(kit)
    await _learner_turn(kit, "turn-1", T0 + timedelta(minutes=10), note=_reply_note("step 1"))
    assert await kit.store.keep_silent_note("u1", "demo-project", _reply_note("early"), T0) is False
    assert await _silent(kit) is None
    late = T0 + timedelta(minutes=20)
    assert await kit.store.keep_silent_note("u1", "demo-project", _reply_note("late"), late) is True
    assert await kit.store.keep_silent_note("u1", "demo-project", _reply_note("between"),
                                            T0 + timedelta(minutes=15)) is False
    assert (await _silent(kit)).run_started_at == late


async def test_a_silent_note_stands_until_a_reply_of_a_run_that_started_later(kit):
    await _seed(kit)
    at = T0 + timedelta(minutes=10)
    await kit.store.keep_silent_note("u1", "demo-project", _reply_note("silent"), at)
    await _learner_turn(kit, "turn-1", T0, note=_reply_note("step 1"))                         # began before the silence
    await kit.store.append_turn("u1", "demo-project", _member(), "turn-m")
    await _learner_turn(kit, "turn-2", at + timedelta(minutes=1), answer="", unanswered="fallback")
    assert (await _silent(kit)).run_started_at == at
    await _learner_turn(kit, "turn-3", at + timedelta(minutes=2))                              # a reply without a note
    assert await _silent(kit) is None


async def test_the_owners_new_clears_the_silent_note_and_a_run_from_before_it_writes_none(kit):
    await _seed(kit)
    await kit.store.keep_silent_note("u1", "demo-project", _reply_note("silent"), T0)
    cleared_at = T0 + timedelta(minutes=10)
    await kit.store.clear_turn_note("u1", "demo-project", cleared_at)
    assert await _silent(kit) is None
    assert await kit.store.keep_silent_note("u1", "demo-project", _reply_note("late"), T0 + timedelta(minutes=5)) is False
    assert await _silent(kit) is None


async def test_a_silent_note_for_a_missing_project_is_refused_and_a_blank_one_is_none(kit):
    assert await kit.store.keep_silent_note("u1", "missing", _reply_note("silent"), T0) is False
    await _seed(kit)
    blank = _reply_note("silent").model_copy(update={"next_step": " "})
    assert await kit.store.keep_silent_note("u1", "demo-project", blank, T0) is False and await _silent(kit) is None


# --------------------------------------------------------------------------------- the hints that stay beside a turn

def _hints(kit) -> dict:
    return kit.db.collection(f"{PROJECTS}/{REC}/turn_hints").docs


async def test_a_turns_hints_are_stored_with_it_once_and_read_only_by_their_own_reader(kit):
    await _seed(kit)
    first = await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1", hints="### hint one")
    again = await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1", hints="### another text")
    await kit.store.append_turn("u1", "demo-project", _background(), "turn-2")
    assert first == again and await kit.store.load_turn_hints("u1", "demo-project", [1, 2, 9]) == {1: "### hint one"}
    assert await kit.store.load_turn_hints("u1", "demo-project", []) == {}
    session = await kit.store.load_session("u1", "demo-project")
    assert [t.hints for t in session.turns] == [None, None] and "hint one" not in repr(session)
    assert await kit.store.append_turn("u1", "missing", _owner(), "turn-1", hints="### hint one") is None
    assert set(_hints(kit)) == {"000000001"}


async def test_hints_change_no_field_of_the_record_or_the_turn_so_an_older_revision_reads_both_as_before(kit_db):
    """`Project` and `ProjectTurn` refuse a field they do not know: the documents an older revision reads are, field for
    field, those of a turn stored without hints; it folds and deletes such a turn, and what it leaves is never read."""
    kit = Kit(kit_db)
    await _seed(kit)
    await _seed(kit, slug="garden-plan")
    await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1", hints="### hint one")
    await kit.store.append_turn("u1", "garden-plan", _owner(), "turn-1")
    assert kit.turns() == kit.turns("u1:garden-plan")
    plain = {k: v for k, v in kit.records["u1:garden-plan"].items() if k != "slug"}
    assert {k: v for k, v in kit.records[REC].items() if k != "slug"} == plain

    left = dict(_hints(kit)["000000001"])
    await _fold_and_cut(kit, 2, ())
    kit.turns().pop("000000001")                              # the older revision's delete: the turn alone
    third = await kit.store.append_turn("u1", "demo-project", _owner(), "turn-2")
    session = await kit.store.load_session("u1", "demo-project")
    assert third.seq == 2 and [t.seq for t in session.turns] == [2] and _hints(kit) == {"000000001": left}
    assert await kit.store.load_turn_hints("u1", "demo-project", [t.seq for t in session.turns]) == {}


async def test_long_hints_are_chunked_and_go_with_their_turn(kit_db):
    kit = Kit(kit_db, chunk_bytes=50)
    await _seed(kit)
    for n in (1, 2):
        await kit.store.append_turn("u1", "demo-project", _owner(), f"turn-{n}", hints=WIDE * 6 + str(n))
    require(_hints(kit)["000000001"]["chunks"] > 1, "the hints are chunked")
    assert await kit.store.load_turn_hints("u1", "demo-project", [2, 1]) == {1: WIDE * 6 + "1", 2: WIDE * 6 + "2"}
    await _fold_and_cut(kit, 3, (2,))
    assert await kit.store.delete_turns("u1", "demo-project", [1, 2], hints=True) == [1]
    assert set(_hints(kit)) == {"000000002"} and kit.chunks("turn_hints/000000001") == {}


async def test_hints_that_do_not_fit_beside_the_turn_are_left_out_and_the_turn_is_stored(kit, monkeypatch, caplog):
    await _seed(kit)
    size = len(FirestoreProjectStore._turn_content(_owner()).encode("utf-8"))
    monkeypatch.setattr(store_module, "MAX_CONTENT_BYTES", size + 5)
    stored = await kit.store.append_turn("u1", "demo-project", _owner(), "turn-1", hints="### hint one")
    assert stored.seq == 1 and _hints(kit) == {} and "stored without them" in caplog.text


async def test_the_delete_of_folded_turns_looks_for_hints_only_when_it_is_told_to(kit, monkeypatch):
    """A project whose type keeps none pays no read for them at a fold (hints_stay_in_the_talk.md)."""
    await _seed(kit)
    for n in (1, 2):
        await kit.store.append_turn("u1", "demo-project", _owner(), f"turn-{n}", hints=f"### hint {n}")
    await _fold_and_cut(kit, 3, ())
    asked, real = [], kit.db.get_all
    monkeypatch.setattr(kit.db, "get_all", lambda refs, **kw: asked.append(len(refs)) or real(refs, **kw))
    assert await kit.store.delete_turns("u1", "demo-project", [1]) == [1]
    assert asked == [1]                                              # the turn alone
    assert await kit.store.delete_turns("u1", "demo-project", [2], hints=True) == [2]
    assert asked == [1, 1, 1] and set(_hints(kit)) == {"000000001"}
