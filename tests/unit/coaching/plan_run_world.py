"""The world of the plan run's tests (COACHING_PLATFORM_RFC §5.4.8): `DayWorld` with the kernel as composition builds it
(`coaching_kernel` over the real write, sitting and reader services), the plan run's queue and task, and the plan check's
queue and task. The task queue is the recording one: the test delivers its tasks itself. The coach is scripted: `Coach`
stands where the notifier stands, starts hook 1 as a background run does, makes the calls the test gave it and ends the
run. Every value is invented; the toy's subject is balance drills."""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.composition.coaching_setup import coaching_kernel
from src.domain.agent import AgentStatus
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.api import StepUse
from src.domain.coaching.check_run import CheckFinding
from src.domain.coaching.records import SittingLine
from src.domain.coaching_hooks import ProjectRun, ProjectView, RunEnd, RunStart
from src.domain.llm import ToolCall
from src.domain.notify_result import NotifyResult
from src.domain.turn_event import TURN_EVENT_KEY
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching.day_task import DayTask
from src.services.coaching.plan_check_queue import PlanCheckQueue
from src.services.coaching.plan_check_task import PlanChecker, PlanCheckTask
from src.services.coaching.plan_run_queue import PLAN_RUN_TASK, PlanRunQueue
from src.services.coaching.plan_run_task import PlanRunTask
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.day_world import DEADLINE, MORNING, DayWorld
from tests.unit.coaching.test_coaching_write_service import _toy_steps
from tests.unit.coaching.write_world import ZONE, item, programme_item

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)
WORDS = "Toy answer one today."
# One call of the coach: the step and its records.
Call = Tuple[str, Sequence[Mapping[str, Any]]]
BOUND_PLAN = ("review", [item("set", attribute="bound_for", value="plan")])
UNIT_PLAN = item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}], in_force=True)
MAP = ("plan", [item("set", attribute="bound_for", value="plan_check"), programme_item()])
UNIT = ("unit_plan", [UNIT_PLAN])


def toy_with_planning(monkeypatch: Any) -> None:
    """The toy with a skill for each planning step, so that a chat's summary has their lines to show or to drop."""
    _toy_steps(monkeypatch, uses=toy.STEPS.uses + (StepUse("plan", "toy-planning"), StepUse("unit_plan", "toy-unit"),
                                                   StepUse("plan_check", "toy-check")))


class TickingClock:
    """`now`, a second on with each reading, so that no two records share an instant."""

    def __init__(self, now: datetime = MORNING) -> None:
        self.now = now

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


class Coach:
    """The notifier's `notify`: one background run of a scripted coach over hook 1. `runs` holds what each run does:
    the calls it makes (a coroutine function among them is awaited in its place), or an exception it dies of."""

    def __init__(self, world: "PlanWorld") -> None:
        self.world = world
        self.runs: List[Any] = []
        self.calls: List[Dict[str, Any]] = []
        self.starts: List[RunStart] = []
        self.answers: List[str] = []

    async def __call__(self, **kwargs: Any) -> NotifyResult:
        self.calls.append(kwargs)
        does = self.runs.pop(0) if self.runs else []
        start = await self.world.hooks.run_start(VIEW, ProjectRun(
            user_id=kwargs["user_id"], owner_present=False, zone=ZONE, generation=1,
            run_origin=f"background:{kwargs['origin_detail']}",
            context={TURN_ID_CONTEXT_KEY: kwargs.get("turn_id"), TURN_EVENT_KEY: kwargs["turn_event"].to_context()}))
        self.starts.append(start)
        if isinstance(does, Exception):
            raise does
        for call in does:
            if callable(call):
                await call()
                continue
            self.answers.append((await start.handlers[texts.COACHING_TOOL](_tool(call))).result_str)
        await start.finish(RunEnd())
        return NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, turn_started=True)


def _tool(call: Call) -> ToolCall:
    return ToolCall(name=texts.COACHING_TOOL, args={"step": call[0], "records": list(call[1])})


class PlanWorld(DayWorld):
    def __init__(self, kit_db: Any) -> None:
        super().__init__(kit_db)
        self.clock = TickingClock()
        self.coach = Coach(self)
        self.plan_runs = PlanRunQueue(self.dispatch, self.store, DEADLINE, clock=self.clock)
        kernel = coaching_kernel(self.registry, self.store, {toy.PACKAGE: self.services}, clock=self.clock,
                                 on_check=PlanCheckQueue(self.dispatch).enqueue, plan_ahead=self.plan_runs.start)
        self.kernel, self.hooks = kernel, kernel.hooks
        self.task = PlanRunTask(self.users, self.projects, self.store, self.registry, self.plan_runs, self.coach,
                                self._ensure, clock=self.clock)
        self.day_task = DayTask(self.users, self.projects, self.store, self.registry, self.reader, self._settle,
                                self.mirror, self.notify, self._ensure, clock=self.clock,
                                plan_first=self.plan_runs.before_day)
        self.turns = 0

    # -- the client's side

    async def begins(self) -> RunStart:
        """The client writes: a chat's hook 1, a minute after what was before."""
        self.turns += 1
        self.clock.now += timedelta(minutes=1)
        return await self.hooks.run_start(VIEW, ProjectRun(
            user_id=USER, owner_present=True, zone=ZONE, run_origin="chat", generation=1,
            context={TURN_ID_CONTEXT_KEY: f"slack:ev-{self.turns}",
                     "current_message_parts": [SimpleNamespace(text=WORDS)]}))

    async def chat(self, *calls: Call) -> str:
        """One whole chat turn; its summary."""
        start = await self.begins()
        for call in calls:
            answer = await start.handlers[texts.COACHING_TOOL](_tool(call))
            assert not answer.failed, answer.result_str
        await start.finish(RunEnd())
        return start.summary[0]

    async def sits(self) -> Any:
        """The client opens a session on the unit plan's next line."""
        run = await self._run_of_chat()
        plan = await self.plan("unit_plan")
        line = SittingLine(plan=plan["plan"], version=plan["version"], unit="u1", attempt=1, line="u1:l1")
        answer = await self.kernel.sittings.open(run, toy.SESSION, "chat", line, run.day(4))
        assert not isinstance(answer, str), answer
        return answer

    async def _run_of_chat(self) -> Any:
        return (await self.begins()).programme.run

    # -- the queue's side

    def tasks(self, task_type: str = PLAN_RUN_TASK) -> List[Dict[str, Any]]:
        return [c for c in self.dispatch.calls if c["task_type"] == task_type]

    async def deliver(self, call: int = -1, retries: Optional[int] = None) -> Tuple[Dict[str, Any], int]:
        """The queue's delivery of the `call`-th plan run task, `retries` failed ones before it."""
        headers = {} if retries is None else {"X-CloudTasks-TaskName": "toy-task",
                                              "X-CloudTasks-TaskRetryCount": str(retries)}
        return await self.task(self.tasks()[call]["payload"], headers)

    async def findings(self, *found: str) -> Tuple[Dict[str, Any], int]:
        """The last plan check's delivery, which finds `found`."""
        async def run_checker(*args: Any) -> Tuple[CheckFinding, ...]:
            return tuple(CheckFinding("toy part", "toy criterion", text) for text in found)

        async def read_text(user_id: str, name: str) -> str:
            return ""

        self.clock.now += timedelta(minutes=2)
        checker = PlanChecker(run_checker, read_text)
        task = PlanCheckTask(self.users, self.projects, self.store, self.registry, self.reader, checker,
                             clock=self.clock, on_findings=self.plan_runs.start)
        return await task(self.tasks("coaching_plan_check")[-1]["payload"], {})

    # -- reading back

    async def plan(self, attribute: str) -> Optional[Mapping[str, Any]]:
        """The fields of the plan in force."""
        read = await self.store.read_projection(USER, SLUG, (attribute,))
        [doc] = read.docs.values()
        value = doc.value()
        return value.fields if value is not None else None

    async def state(self) -> Optional[str]:
        mark = await self.store.plan_run(USER, SLUG)
        return mark.state if mark is not None else None


__all__ = ["BOUND_PLAN", "Coach", "MAP", "PlanWorld", "UNIT", "UNIT_PLAN", "toy_with_planning"]
