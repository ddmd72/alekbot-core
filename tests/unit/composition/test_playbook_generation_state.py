"""The project's state.md and the fold date reach the ranked pilot: the store's cut writes the date, the generation
reader returns state and date, `begin` reads them fresh each run, and the ranker call carries them."""
import functools
from datetime import datetime, timezone
from typing import Any, List

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition.playbook_pilot_setup import project_generation_reader
from src.domain.chain_selection import ChainSelection
from src.domain.moment_index import MOMENT_EVENT_POINTERS, moment_tree
from src.domain.playbook import PlaybookGeneration
from src.domain.project import PendingFold, ProjectExecutionSetting, SessionCut
from src.domain.user import PerformanceTier
from src.infrastructure.playbook_pilot import PlaybookPilot
from src.services.project_session_service import ProjectSessionService
from tests.support.firestore_eval import EvalDb
from tests.unit.infrastructure.test_playbook_pilot import MOMENT_TREE, NOW, SHED, _FILES, _UPDATED

STATE_V1 = "## Plan\n- Roofing felt ordered, 10 m².\n- Door to hang next."
STATE_V2 = "## Plan\n- Roofing felt delivered.\n- Door hung."
FOLD_AT = datetime(2026, 12, 3, 22, 30, tzinfo=timezone.utc)


async def _world():
    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    await sessions.create_project("u1", "demo-project", "demo-template", ProjectExecutionSetting(
        provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium"), state_snapshot="skeleton")
    return store, sessions


async def _fold(store, sessions, fold_id: str, generation: int, state: str, stored_at: datetime):
    next_seq = (await sessions.load_session("u1", "demo-project")).project.session.next_seq
    await store.save_pending_fold("u1", "demo-project", PendingFold(
        fold_id=fold_id, generation=generation, active_from_seq=next_seq, kept_seqs=[], output={},
        stored_at=stored_at))
    assert await store.commit_cut("u1", "demo-project", SessionCut(
        fold_id=fold_id, expected_generation=generation, active_from_seq=next_seq, kept_seqs=[],
        state_snapshot=state, folded_at=stored_at))


async def test_a_new_project_has_no_fold_date_and_a_folded_one_has_state_and_date():
    store, sessions = await _world()
    read = project_generation_reader(sessions)
    first = await read("u1", "demo-project")
    assert first.folded_at is None and first.state_text == "" and first.kept_lead is False   # generation 0: no fold
    await _fold(store, sessions, "f1", 0, STATE_V1, FOLD_AT)
    second = await read("u1", "demo-project")
    assert (second.state_text, second.folded_at) == (STATE_V1, FOLD_AT)


class _Reader:
    def __init__(self, *answers: PlaybookGeneration) -> None:
        self.answers, self.calls = list(answers), 0

    async def __call__(self, user_id: str, slug: str):
        self.calls += 1
        return self.answers[min(self.calls, len(self.answers)) - 1]


class _Ranker:
    def __init__(self) -> None:
        self.calls: List[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> ChainSelection:
        self.calls.append(kwargs)
        return ChainSelection()


def _pilot(reader, ranker):
    return PlaybookPilot(MOMENT_TREE, ranker=ranker, clock=lambda: NOW, generation_reader=reader,
                         event_pointers=MOMENT_EVENT_POINTERS, slicer=functools.partial(moment_tree, _FILES, _UPDATED))


async def _run(pilot, ranker):
    trace = await pilot.begin(user_id="usr-1", slug="garden-shed", project_type="goal", generation=1,
                              run_origin="chat", owner_turn=True, title="Garden shed", description=None)
    await pilot.select(trace, "The roofing felt is ordered, 10 m².", account_id="acc-1")
    return trace


async def test_the_pilot_passes_the_state_and_reads_it_fresh_each_run():
    reader = _Reader(PlaybookGeneration(turns=(), after_fold=False, state_text=STATE_V1, folded_at=FOLD_AT),
                     PlaybookGeneration(turns=(), after_fold=False, state_text=STATE_V2, folded_at=NOW))
    ranker = _Ranker()
    pilot = _pilot(reader, ranker)
    trace = await _run(pilot, ranker)
    assert (trace.state_text, str(trace.folded_on)) == (STATE_V1, "2026-12-03")
    await _run(pilot, ranker)
    states = [call["states"] for call in ranker.calls]
    assert states[0][SHED.path].text == STATE_V1 and str(states[0][SHED.path].folded_on) == "2026-12-03"
    assert states[1][SHED.path].text == STATE_V2 and reader.calls == 2


async def test_a_state_without_a_fold_date_is_passed_dateless_and_no_snapshot_passes_nothing():
    for text, expected in (("skeleton", ("skeleton", None)), ("", None)):
        reader = _Reader(PlaybookGeneration(turns=(), after_fold=False, state_text=text, folded_at=None))
        ranker = _Ranker()
        await _run(_pilot(reader, ranker), ranker)
        states = ranker.calls[0]["states"]
        if expected is None:
            assert states == {}
        else:
            assert (states[SHED.path].text, states[SHED.path].folded_on) == expected


async def test_kept_turns_leading_the_generation_are_flagged():
    store, sessions = await _world()
    for n in (1, 2):
        started = await sessions.mark_owner_turn_start("u1", "demo-project")
        await sessions.append_owner_turn("u1", "demo-project", turn_id=f"C0:{n}", started_at=started, text=f"t{n}",
                                         tool_activity="", answer=f"a{n}", prompt_tokens=10)
    next_seq = (await sessions.load_session("u1", "demo-project")).project.session.next_seq
    await store.save_pending_fold("u1", "demo-project", PendingFold(
        fold_id="f1", generation=0, active_from_seq=next_seq, kept_seqs=[2], output={}, stored_at=FOLD_AT))
    assert await store.commit_cut("u1", "demo-project", SessionCut(
        fold_id="f1", expected_generation=0, active_from_seq=next_seq, kept_seqs=[2], state_snapshot=STATE_V1,
        folded_at=FOLD_AT))
    got = await project_generation_reader(sessions)("u1", "demo-project")
    assert got.kept_lead is True and got.state_text == STATE_V1


async def test_child_snapshots_reach_the_pilot_from_generation_one_only():
    from types import SimpleNamespace

    def sessions(generation: int):
        state = SimpleNamespace(generation=generation, active_from_seq=0, folded_at=FOLD_AT,
                                last_finished_owner_turn_started_at=None)
        session = SimpleNamespace(project=SimpleNamespace(session=state), turns=[], state_snapshot=STATE_V1,
                                  subproject_snapshots={"S1": "Felt ordered."})

        class _Sessions:
            async def load_session(self, user_id: str, slug: str):
                return session
        return _Sessions()

    assert (await project_generation_reader(sessions(1))("u1", "oak-street")).child_states == {"S1": "Felt ordered."}
    assert (await project_generation_reader(sessions(0))("u1", "oak-street")).child_states == {}
