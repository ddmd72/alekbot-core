"""The programme plan waits for the finished sitting it rests on to be read, which the fold of its talk does (COACHING_PLATFORM_RFC
§5.4.8, §5.7; `domain/coaching/talk_read.py` `unread`, `services/coaching/plan_run_queue.py` `held`, `after_fold`): the plan run and the
fold with its pass over one store, each as composition builds it. Whatever dies on the way, the plan is made in the end and by a run,
and who writes meanwhile is not planned at. Every value is invented."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_engine_setup import build_coaching_wiring, plan_after_cut
from src.composition.coaching_setup import coaching_kernel
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching import plan_run_texts, summary_texts
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.plan_due import PlanDue, PlanNeed
from src.domain.coaching.plan_run import WAITING_FOR, PlanRunMark
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.talk_read import unread
from src.domain.coaching_hooks import FoldMoment, ProjectRun, RunEnd, no_after_cut
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching.day_task import DayTask
from src.services.coaching.plan_run_queue import PlanRunQueue
from src.services.coaching.plan_run_task import PlanRunTask
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.unread_sittings import UnreadSittings
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, at, sitting
from tests.unit.coaching.day_world import DAY, DEADLINE
from tests.unit.coaching.plan_run_world import BOUND_PLAN, MAP, UNIT, VIEW, WORDS, ZONE, PlanWorld, _tool, toy_with_planning
from tests.unit.coaching.talk_world import TalkWorld
from tests.unit.coaching.write_world import REGISTRY, item

WAITS = ({"waits": "a sitting is still to be read"}, 200)
BOUND_UNIT = ("review", [item("set", why="correction: toy reason", attribute="bound_for", value="unit_plan")])


class MapWorld(PlanWorld):
    """`PlanWorld` with a `TalkWorld` over the same records: the plan run's queue asks what is unread, and the fold's cut asks
    the queue for the run. The two clocks are moved together."""

    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        self.talk = TalkWorld(lambda **kwargs: self.db)
        self.plan_runs = PlanRunQueue(self.dispatch, self.store, DEADLINE, clock=self.clock, unread=self.talk.unread)
        kernel = coaching_kernel(self.registry, self.store, {toy.PACKAGE: self.services}, clock=self.clock,
                                 plan_ahead=self.plan_runs.start, plan_held=self.plan_runs.held)
        self.kernel, self.hooks = kernel, kernel.hooks
        self.task = PlanRunTask(self.users, self.projects, self.store, self.registry, self.plan_runs, self.coach, self._ensure,
                                clock=self.clock)
        self.day_task = DayTask(self.users, self.projects, self.store, self.registry, self.reader, self._settle, self.mirror,
                                self.notify, self._ensure, clock=self.clock, plan_first=self.plan_runs.before_day)
        self.talk.after_cut = plan_after_cut(self.registry, self.plan_runs)

    async def begins(self, words=WORDS):
        self.turns += 1
        self.clock.now += timedelta(minutes=1)
        generation = (await self.projects.get_project(USER, SLUG)).session.generation
        return await self.hooks.run_start(VIEW, ProjectRun(
            user_id=USER, owner_present=True, zone=ZONE, run_origin="chat", generation=generation,
            context={TURN_ID_CONTEXT_KEY: f"slack:ev-{self.turns}", "current_message_parts": [SimpleNamespace(text=words)]}))

    async def meeting(self) -> None:
        """The last sitting is held and over, and the coach binds the programme for its plan."""
        await self.talk.say("Toy one.", "Toy two.", "Toy three.")
        await self.talk.practice(1, 2)
        await self.chat(BOUND_PLAN)

    async def fold(self, told: bool = True) -> None:
        """`told` False: the process went between the cut and the asking for the run."""
        self.talk.clock.now = self.clock.now
        after_cut = self.talk.after_cut
        if not told:
            self.talk.after_cut = no_after_cut
        await self.talk.fold()
        self.talk.after_cut = after_cut

    async def held(self):
        return (await self.store.plan_run(USER, SLUG))

    async def is_planned(self) -> bool:
        """The run asked for last makes the plan."""
        self.coach.runs = [[MAP, UNIT]]
        return await self.deliver() == ({"planned": "map"}, 200)


@pytest.fixture
async def world(kit_db, monkeypatch):
    toy_with_planning(monkeypatch)
    w = MapWorld(kit_db)
    await w.programme()
    await w.meeting()
    return w


# ----------------------------------------------------------------------------- the wait and its end


async def test_the_map_is_made_once_the_last_sitting_has_been_read_and_not_before(world):
    assert await world.deliver() == WAITS                   # not folded yet
    assert world.coach.calls == [] and len(world.tasks()) == 1
    await world.fold()
    assert len(world.tasks()) == 2 and world.tasks()[-1]["payload"]["key"] == "fold:0"
    assert await world.is_planned() and len(world.coach.calls) == 1


async def test_a_fold_no_plan_waited_for_asks_for_no_run(world):
    world.talk.half.plan_awaits = lambda sitting: False
    asked = len(world.tasks())
    await world.fold()
    assert world.talk.model.calls and len(world.tasks()) == asked


async def test_a_run_that_waits_leaves_its_mark_over_the_need_and_holds_no_other(world):
    await world.deliver()
    mark = await world.held()
    assert mark.state == "done" and mark.cause == world.kit.raw("coaching_current")["bound_for"]["values"][0]["id"]


async def test_who_writes_in_between_plans_nothing_and_starts_nothing(world):
    await world.deliver()
    start = await world.begins()
    assert summary_texts.PLAN_HELD in start.summary[0] and "toy-planning" not in start.summary[0]
    assert summary_texts.PLAN_AHEAD not in start.summary[0]
    assert plan_run_texts.PLAN_AFTER_READING in (await start.handlers[texts.COACHING_TOOL](_tool(MAP))).result_str
    await start.finish(RunEnd())
    assert len(world.tasks()) == 1 and world.kit.raw("coaching_plans") == {}


async def test_a_run_under_way_is_told_as_that_though_a_sitting_is_unread(world):
    await world.store.move_plan_run(USER, SLUG, lambda mark: PlanRunMark("running", world.clock.now, "toy-task", "toy-need"))
    start = await world.begins()
    assert summary_texts.PLAN_AHEAD in start.summary[0] and summary_texts.PLAN_HELD not in start.summary[0]
    assert plan_run_texts.PLAN_AFTER_REPLY in (await start.handlers[texts.COACHING_TOOL](_tool(MAP))).result_str


@pytest.mark.parametrize("sittings", [(), (sitting(1),)])
@pytest.mark.parametrize("line", [None, ("l1", {"drill": "toy stand"})])
async def test_a_plan_that_waits_is_told_in_its_own_words_whatever_else_stands(world, sittings, line):
    inp = await ProgrammeReader(world.store, world.registry, {toy.PACKAGE: world.services}).read(USER, SLUG, toy.PACKAGE, DAY, DAY)
    said = render_summary(replace(inp, open_sittings=sittings, unit_in_progress=line is not None, next_line=line,
                                  plan_ahead=PlanDue(PlanNeed.MAP, "toy-need"), plan_held=True), RunKind.CHAT).text
    assert summary_texts.PLAN_HELD in said and "toy-planning" not in said
    assert not any(other in said for other in (summary_texts.PLAN_AHEAD, summary_texts.PLAN_AHEAD_IN_UNIT,
                                               summary_texts.PLAN_AHEAD_LINES_MOVE))


async def test_a_units_plan_waits_for_no_reading(world):
    await world.deliver()
    await world.chat(BOUND_UNIT)
    world.coach.runs = [[UNIT]]
    assert await world.deliver() == ({"planned": "unit"}, 200)


async def test_the_days_message_waits_once_and_then_goes_out_beside_a_map_that_still_waits(world):
    await world.deliver()
    await world.claimed()
    assert await world.day_task(world.payload(), {}) == ({"skipped": "held"}, 200)
    assert await world.deliver() == WAITS
    world.clock.now += timedelta(hours=1)
    await world.claimed()
    answer, _ = await world.day_task(world.payload(), {})
    assert answer != {"skipped": "held"} and world.claim()["state"] != "released"
    assert world.kit.raw("coaching_plans") == {}


# ----------------------------------------------------------------------------- whatever dies, the map is made


async def test_a_reading_that_came_to_nothing_starts_the_run_as_a_good_one_does(world):
    await world.deliver()
    world.talk.model.script = {name: RuntimeError("toy provider down") for name in ("1 of 2", "2 of 2")}
    await world.fold()
    assert len(world.talk.model.calls) == 2 and len(world.tasks()) == 2 and await world.is_planned()


async def test_a_cut_nobody_was_told_of_holds_no_map_and_the_next_chats_end_asks_for_it(world):
    await world.deliver()
    await world.fold(told=False)
    seen = await world.chat()
    assert summary_texts.PLAN_HELD not in seen and summary_texts.PLAN_AHEAD not in seen
    assert len(world.tasks()) == 2 and await world.is_planned()


async def test_a_cut_nobody_was_told_of_holds_no_map_and_the_day_task_asks_for_it(world):
    await world.deliver()
    await world.fold(told=False)
    await world.run_day(DAY + timedelta(days=1))
    assert len(world.tasks()) == 2 and await world.is_planned()


async def test_a_fold_that_never_came_holds_the_map_through_the_next_day_and_no_longer(world):
    await world.deliver()
    await world.run_day(DAY + timedelta(days=1))
    assert await world.deliver() == WAITS
    await world.run_day(DAY + timedelta(days=2))
    assert len(world.tasks()) == 3 and await world.is_planned()


async def test_a_store_that_cannot_tell_leaves_the_chat_to_plan_and_the_run_to_the_next_delivery(world, monkeypatch):
    await world.deliver()

    async def down(*args):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.talk.store, "sittings_since", down)
    seen = await world.chat()
    assert summary_texts.PLAN_HELD not in seen and summary_texts.PLAN_AHEAD not in seen and "toy-planning" in seen
    assert await world.deliver() == ({"error": "store_failed"}, 500) and world.coach.calls == []


# ----------------------------------------------------------------------------- when a sitting is unread


def _held(generation, seq, on=DAY):
    record = sitting(1, on=on)
    return replace(record, envelope=replace(record.envelope, turn=TurnRef("t-1", generation, seq, 1)))


@pytest.mark.parametrize("held, said", [
    (_held(3, 1), True),                                    # its session goes on
    (_held(2, 5), False),                                   # folded
    (_held(3, 1, DAY - timedelta(days=1)), True),
    (_held(3, 1, DAY - timedelta(days=2)), False),          # nobody waits longer
    (replace(_held(3, 1), envelope=replace(_held(3, 1).envelope, turn=None)), False),
])
def test_when_a_sitting_is_unread(held, said):
    assert unread([held], 3, DAY) is said and unread([], 3, DAY) is False


async def test_only_a_sitting_the_type_reads_is_waited_for(world):
    world.talk.half.reads_sitting = lambda record: False
    assert await world.is_planned()


# ----------------------------------------------------------------------------- as composition joins them


async def test_composition_has_the_cut_of_a_coaching_project_alone_ask_the_engines_queue(monkeypatch):
    basis = SimpleNamespace(coaching_registry=REGISTRY, coaching_store=object())
    reads = SimpleNamespace(services={toy.PACKAGE: toy.ToyServices()}, reader=SimpleNamespace(read=object()), folds={}, words=None)
    projects = SimpleNamespace(tutor_binding=object(), store=object())
    engine = build_coaching_wiring(basis, reads, projects, object(), None, object()).engine
    assert isinstance(engine.plan_runs._unread.__self__, UnreadSittings)
    asked = []

    async def after_fold(*args):
        asked.append(args)
    monkeypatch.setattr(engine.plan_runs, "after_fold", after_fold)
    session = SimpleNamespace(generation=2, active_from_seq=5)
    for template in ("goal", toy.PACKAGE):
        await plan_after_cut(REGISTRY, engine.plan_runs)(USER, SimpleNamespace(
            slug=SLUG, template=template, session=session), FoldMoment(at(DAY), None, ZONE))
    assert asked == [(USER, SLUG, toy.PACKAGE, 2, DAY, 5)]
    assert plan_after_cut(REGISTRY, None) is no_after_cut


# ----------------------------------------------------------------------------- the seams


@pytest.mark.parametrize("begins, said", [(0, False), (4, True), (5, True), (6, False)])
def test_a_sitting_of_the_old_generation_is_unread_when_its_turns_are_the_new_sessions(begins, said):
    assert unread([_held(2, 5)], 3, DAY, begins) is said


async def test_a_chat_is_told_of_a_wait_for_a_meeting_whose_turns_the_new_session_holds(kit_db, monkeypatch):
    toy_with_planning(monkeypatch)
    world = MapWorld(kit_db)
    await world.programme()
    await world.talk.say("Toy talk before.")
    await world.fold()
    numbers = await world.talk.say("Toy one.", "Toy two.")
    await world.talk.practice(numbers[0], numbers[1])
    await world.chat(BOUND_PLAN)
    world.clock.now += WAITING_FOR
    session = await world.talk.session()
    start = await world.hooks.run_start(VIEW, ProjectRun(
        user_id=USER, owner_present=True, zone=ZONE, run_origin="chat", generation=session.generation,
        begins=session.active_from_seq, context={TURN_ID_CONTEXT_KEY: "slack:ev-9"}))
    assert summary_texts.PLAN_HELD in start.summary[0]


async def test_a_trigger_that_comes_again_while_its_task_stands_in_the_queue_leaves_the_mark(world, monkeypatch):
    key = (await world.held()).task

    async def taken(*args, **kwargs):
        return None
    monkeypatch.setattr(world.dispatch, "enqueue_worker_task", taken)
    assert await world.plan_runs.start(USER, SLUG, key) is False
    assert (await world.held()).state == "waiting"


async def test_a_task_whose_runs_failed_is_not_asked_for_again_by_its_own_trigger(world):
    await world.store.move_plan_run(USER, SLUG, lambda mark: PlanRunMark("failed", world.clock.now, "talk:0", "toy-need"))
    assert await world.plan_runs.start(USER, SLUG, "talk:0") is False
    assert await world.plan_runs.start(USER, SLUG, "talk:1") is True
