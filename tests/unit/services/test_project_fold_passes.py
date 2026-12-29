"""The passes of a project fold (`services/project_fold_passes.py`, decisions/project_fold_passes.md) through the real fold task
over the Firestore fake: when they run, what a delivery after a crash asks and writes again, and that nothing a pass does holds
the cut. The model is a table of answers by the request's text; assertions are on what was asked, what reached the pass's records
and what is stored."""
import asyncio

import pytest

from src.domain.coaching_hooks import FoldWritten
from src.domain.project_fold_pass import PassRequest
from src.domain.project_policy import Gardener, ProjectPolicy
from src.domain.project_spend import ProjectSpendKind
from src.services import project_fold_passes, project_fold_task
from src.services.project_fold_passes import ProjectFoldPasses
from src.services.project_fold_task import FOLD_DEADLINE_S, FoldSideServices
from tests.unit.services.test_project_fold_task import NOW, SLUG, STATE, U, _fold, _levels
from tests.unit.services.test_project_fold_task_records import RecordsWorld
from tests.unit.services.test_project_fold_task_writes import _refuse_the_cut_once

CALL_S = 600.0


class ToyPass:
    """Asks one request a topic that has no record yet, and records each topic once, as a pass must."""

    spend = ProjectSpendKind.TALK_READ

    def __init__(self, world, name="toy", topics=("alpha", "beta")) -> None:
        self.world, self.name, self.topics = world, name, topics
        self.records, self.writes, self.moments = {}, [], []
        self.fails = {}                                 # step -> what it raises, once

    def _step(self, step) -> None:
        if step in self.fails:
            raise self.fails.pop(step)

    async def requests(self, user_id, project, moment):
        self._step("requests")
        self.moments.append((moment, project.session.generation, self.world.live(STATE)))
        return tuple(PassRequest(f"{self.name} {topic}", topic, {"topic": topic}) for topic in self.topics
                     if topic not in self.records)

    def read(self, project, answer) -> None:
        pass

    async def write(self, user_id, project, moment, answered):
        self.writes.append([request.name for request, _ in answered])
        written = already = 0
        for request, answer in answered:
            if request.given["topic"] in self.records:
                already += 1
                continue
            self.records[request.given["topic"]] = answer["said"]
            written += 1
            self._step("write")
        return FoldWritten(written=written, already=already)


class PassesWorld(RecordsWorld):
    def __init__(self, kit_db, *topics_of) -> None:
        super().__init__(kit_db, None)
        self.passes = [ToyPass(self, name, topics) for name, topics in topics_of or (("toy", ("alpha", "beta")),)]
        self.asked_of_model, self.said, self.cuts, self.given = [], {}, [], []
        self.with_passes()

    def with_passes(self, call_timeout_s=CALL_S) -> None:
        self.task = self.with_side(FoldSideServices(
            passes=ProjectFoldPasses(self.store, self.passes, self.ask, call_timeout_s, self.policy_of), after_cut=self.after_cut))

    async def ask(self, user_id, account_id, slug, seqs, call):
        self.asked_of_model.append(call.text)
        self.given.append((account_id, tuple(seqs)))
        said = self.said.get(call.text, f"{call.text} read")
        if callable(said):
            said = await said()
        if isinstance(said, BaseException):
            raise said
        return {"said": said}

    def policy_of(self, project_type):
        return ProjectPolicy(gardener=Gardener(tuple(one.name for one in self.passes)))

    async def after_cut(self, user_id, project, moment):
        self.cuts.append((project.slug, project.session.generation, (await self.project()).session.generation))


async def _world(kit_db, *topics_of, folds=1):
    world = PassesWorld(kit_db, *topics_of)
    await world.create()
    await world.turns(2)
    world.answers = [_fold() for _ in range(folds)]
    return world


async def _stored_turns(world):
    return [t.seq for t in await world.store.load_turns(U, SLUG, range(1, 3))]


async def _is_cut(world) -> bool:
    session = (await world.project()).session
    return session.generation == 1 and await world.store.get_pending_fold(U, SLUG) is None


async def test_the_passes_run_in_order_after_the_folds_writes_and_before_the_cut_that_is_then_told(kit_db):
    world = await _world(kit_db, ("one", ("alpha", "beta")), ("two", ("gamma",)))
    skeleton = world.live(STATE)
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert world.asked_of_model == ["one alpha", "one beta", "two gamma"]
    one, two = world.passes
    assert one.records == {"alpha": "one alpha read", "beta": "one beta read"} and two.records == {"gamma": "two gamma read"}
    [(moment, generation, state)] = one.moments
    assert (moment.now, [t.number for t in moment.turns], generation) == (NOW, [1, 2], 0)
    assert state == world.live(STATE) != skeleton
    assert await _is_cut(world) and world.cuts == [(SLUG, 0, 1)]


async def test_a_pass_is_given_every_folded_turn_the_kept_one_too_and_the_others_go_after_the_cut(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(keep=[2])]
    assert (await world.deliver())[0]["status"] == "folded"
    [(moment, *_)] = world.passes[0].moments
    assert [t.number for t in moment.turns] == [1, 2] and {seqs for _, seqs in world.given} == {(1, 2)}
    assert (await world.project()).session.kept_seqs == [2] and await _stored_turns(world) == [2]


async def test_the_requests_of_one_pass_go_out_side_by_side(kit_db):
    world = await _world(kit_db)
    arrived, both = [], asyncio.Event()

    async def together():
        arrived.append(1)
        if len(arrived) == 2:
            both.set()
        await asyncio.wait_for(both.wait(), 5)
        return "read"
    world.said = {"toy alpha": together, "toy beta": together}
    await world.deliver()
    assert world.passes[0].records == {"alpha": "read", "beta": "read"}


async def test_a_pass_with_nothing_to_ask_asks_and_writes_nothing(kit_db):
    world = await _world(kit_db, ("toy", ()))
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.asked_of_model == [] and world.passes[0].writes == [] and await _is_cut(world)


async def test_one_request_without_an_answer_costs_the_others_nothing_and_the_fold_is_cut(kit_db, caplog):
    world = await _world(kit_db)
    world.said["toy alpha"] = RuntimeError("fold_invalid_output: no retry (cache_miss)")
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert world.passes[0].writes == [["beta"]] and world.passes[0].records == {"beta": "toy beta read"}
    assert _levels(caplog, "pass toy, request alpha has no answer") == {"ERROR"} and await _is_cut(world)
    assert world.notices == []


async def _hangs(*args):
    await asyncio.sleep(5)


@pytest.mark.parametrize("step", ["requests", "write", "answers", "slow requests", "slow write"])
async def test_a_failed_pass_never_holds_the_cut_nor_the_pass_after_it(kit_db, monkeypatch, step):
    world = await _world(kit_db, ("one", ("alpha",)), ("two", ("beta",)))
    first, second = world.passes
    if step == "answers":
        world.said["one alpha"] = RuntimeError("the provider is down")
    elif step.startswith("slow"):
        monkeypatch.setattr(project_fold_passes, "PASS_STEP_TIMEOUT_S", 0.01)
        setattr(first, step.split()[1], _hangs)
    else:
        first.fails[step] = RuntimeError("toy records down")
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert second.records == {"beta": "two beta read"} and await _is_cut(world) and len(world.calls) == 1
    assert await _stored_turns(world) == []


async def test_with_no_time_for_a_call_a_pass_asks_nothing_and_the_fold_is_cut(kit_db, caplog):
    world = await _world(kit_db)
    world.call_seconds = FOLD_DEADLINE_S - CALL_S
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.asked_of_model == [] and world.passes[0].writes == [] and await _is_cut(world)
    assert _levels(caplog, "pass toy asks no more") == {"ERROR"}


# -------------------------------------------------------------------------------------- a delivery after one that died

async def _dies_at_the_settling_of(world, place):
    settle = world.store.settle_fold_request

    async def dies(*args):
        if args[4] == place:
            world.store.settle_fold_request = settle
            raise asyncio.CancelledError()
        return await settle(*args)
    world.store.settle_fold_request = dies


async def test_after_a_death_between_the_requests_and_the_answers_the_stored_requests_are_asked(kit_db):
    world = await _world(kit_db)

    async def dies(*args):
        raise asyncio.CancelledError()
    ask, world.ask = world.ask, dies
    world.with_passes()
    with pytest.raises(asyncio.CancelledError):
        await world.deliver()
    world.ask = ask
    world.passes[0].topics = ("alpha", "beta", "gamma")     # the records moved meanwhile; what was asked is what is stored
    world.with_passes()
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.asked_of_model == ["toy alpha", "toy beta"] and len(world.passes[0].moments) == 1
    assert set(world.passes[0].records) == {"alpha", "beta"} and len(world.calls) == 1


async def test_after_a_death_amid_the_answers_only_the_missing_one_is_asked(kit_db):
    world = await _world(kit_db)
    await _dies_at_the_settling_of(world, 1)
    with pytest.raises(asyncio.CancelledError):
        await world.deliver()
    assert world.asked_of_model == ["toy alpha", "toy beta"] and world.passes[0].writes == []
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.asked_of_model == ["toy alpha", "toy beta", "toy beta"]
    assert world.passes[0].writes == [["alpha", "beta"]] and await _is_cut(world)


async def test_after_a_death_amid_the_writing_the_answers_are_written_on_and_nothing_is_asked_or_written_twice(kit_db):
    world = await _world(kit_db)
    world.passes[0].fails["write"] = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await world.deliver()
    assert set(world.passes[0].records) == {"alpha"}
    world.said = {"toy alpha": "another", "toy beta": "another"}
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.asked_of_model == ["toy alpha", "toy beta"] and len(world.calls) == 1
    assert world.passes[0].records == {"alpha": "toy alpha read", "beta": "toy beta read"}


async def test_after_a_cut_that_failed_nothing_is_asked_again_a_failed_request_included(kit_db):
    world = await _world(kit_db)
    world.said["toy alpha"] = RuntimeError("the provider is down")
    await _refuse_the_cut_once(world)
    assert (await world.deliver())[1] == 503 and world.cuts == []
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.asked_of_model == ["toy alpha", "toy beta"] and world.passes[0].records == {"beta": "toy beta read"}
    assert world.cuts == [(SLUG, 0, 1)]


async def test_an_answer_that_could_not_be_stored_is_written_all_the_same(kit_db, caplog):
    world = await _world(kit_db, ("toy", ("alpha",)))

    async def down(*args):
        raise RuntimeError("store down")
    world.store.settle_fold_request = down
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.passes[0].records == {"alpha": "toy alpha read"} and _levels(caplog, "is not stored") == {"WARNING"}


async def test_a_delivery_whose_fold_another_has_cut_meanwhile_ends_there(kit_db):
    world = await _world(kit_db)

    async def other_delivery():
        world.said = {}
        assert (await world.deliver())[0]["status"] == "folded"
        return "late"
    world.said["toy alpha"] = other_delivery
    body, status = await world.deliver()
    assert status == 200 and await _is_cut(world) and len(world.calls) == 1 and world.cuts == [(SLUG, 0, 1)]
    assert world.passes[0].records["alpha"] == "toy alpha read"         # what the delivery that cut it wrote


async def test_whoever_waits_for_the_cut_never_undoes_it(kit_db, caplog):
    world = await _world(kit_db)

    async def down(*args):
        raise RuntimeError("queue down")
    world.after_cut = down
    world.with_passes()
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert await _is_cut(world) and _levels(caplog, "whoever waited for the cut is not told") == {"ERROR"}
    assert await _stored_turns(world) == []


async def test_who_never_hears_of_the_cut_leaves_no_folded_turn_behind(kit_db, caplog, monkeypatch):
    monkeypatch.setattr(project_fold_task, "AFTER_CUT_TIMEOUT_S", 0.01)
    world = await _world(kit_db)

    async def hangs(*args):
        await asyncio.Event().wait()
    world.after_cut = hangs
    world.with_passes()
    assert await asyncio.wait_for(world.deliver(), 5) == ({"status": "folded"}, 200)
    assert await _is_cut(world) and await _stored_turns(world) == []
    assert _levels(caplog, "whoever waited for the cut is not told") == {"ERROR"}


@pytest.mark.parametrize("named, asked", [(("second", "first"), ["second beta", "first alpha"]), (("second",), ["second beta"]), ((), [])])
async def test_a_project_has_the_passes_its_types_policy_names_in_its_order(kit_db, named, asked):
    world, types = await _world(kit_db, ("first", ("alpha",)), ("second", ("beta",))), []

    def policy_of(project_type):
        types.append(project_type)
        return ProjectPolicy(gardener=Gardener(named))
    world.policy_of = policy_of
    world.with_passes()
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert world.asked_of_model == asked and set(types) == {(await world.project()).template}
