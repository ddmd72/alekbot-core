"""The world of the lesson's tests (COACHING_PLATFORM_RFC §5.6.2): a Learning course as it runs once the type is
registered. The kernel's hooks and Learning's own are the ones composition joins, over the store kit, the project store,
the words ledger and an in-memory workspace, so a test sends what the tutor's model sends and reads what is stored. The
descriptor is the shipped one with the owed step texts taken as written; `COACHING_TYPES` stays empty, so none of this
runs live. Every value is a marker."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional, Sequence

from src.composition.coaching_setup import (ServicesDeps, build_words_ledger, coaching_kernel, learning_lessons,
                                            learning_run_hooks, learning_services)
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import Modality
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.run import CoachingRun
from src.domain.coaching_types.learning.boxes import LESSON
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.kept_call import TASK_FIELD, CallTask
from src.domain.coaching_types.learning.steps import CALLS_READ, READING_TASKS, WRITING_TASKS
from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from src.domain.coaching_types.learning.vocabulary import SKILLS
from src.domain.coaching_hooks import ProjectRun, ProjectView, RunStart, joined_run_hooks
from src.domain.llm import ToolCall
from src.domain.local_time import local_date
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, SPOKEN_TURN_KEY, RunFile
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.infrastructure.delegation_engine import ToolResult
from src.infrastructure.project_catalogue_tools import make_record_handler
from src.infrastructure.workspace_tools import WorkspaceSession
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER, CoachingStoreKit
from tests.unit.coaching.write_world import DAY, ZONE, Clock, item
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY
from tests.unit.services.test_workspace_service_catalogue_record import SETTING
from tests.unit.services.test_workspace_service_catalogue_record import World as HostWorld

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.coaching.store_schema import StoreSchema

EVENING = datetime(2027, 3, 8, 17, 0, tzinfo=timezone.utc)      # 18:00 in Berlin, on DAY
TYPED = "Línea uno de prueba. Línea dos de prueba. Línea tres de prueba."
LINES = ({"items": ["G01", "G02", "G03"]}, {"items": ["G04", "G05"]}, {"what": "Toy line three"})
WITH_CAN_DO = ({**LINES[0], "can_dos": ["CD001"]}, *LINES[1:])          # the same, its first line with a can-do as well


# What a lesson is opened with when a test is not about its plan: one part that works on nothing with an id.
ANY_PLAN = {"why": "Toy reason", "parts": [{"name": "toy part", "text": "Toy sentence.", "turns": 5}]}
# The sheet of its call, when a test is not about that: one thing to hear, which the course teaches.
ANY_SHEET = {"call_gives": "Toy aim.", "situation": "Toy scene.", "settled": "Toy end.",
             "look_for": [{"id": "G01", "moment": "Toy moment."}]}


def _planned(args: Mapping[str, Any], owes: bool = True) -> Dict[str, Any]:
    """`args` of one record, with `ANY_PLAN` beside an opening that says nothing of a plan, and `ANY_SHEET` beside what opens
    or ends a lesson and says nothing of the sheet of its call. The trial has no call, so it gets none; `owes`: whether the
    lesson the call is of has one still to come. A test that means to leave either out sends None."""
    if args.get("op") != "lesson" or str(args.get("line") or "").lower() == "trial":
        opens = args.get("op") == "lesson" and str(args.get("action")).lower() == "open"
        return {"lesson_plan": ANY_PLAN, **args} if opens else dict(args)
    action = str(args.get("action")).lower()
    sheet = {"call_sheet": ANY_SHEET} if action == "report" or owes and action in ("open", "close") else {}
    return {**({"lesson_plan": ANY_PLAN} if action == "open" else {}), **sheet, **args}


COMES_BACK = "the end is said in one call"


class Turn:
    """One run of the learner's turn: the two tools' calls, answered as the model reads them."""

    def __init__(self, world: "LessonWorld", start: RunStart) -> None:
        self.world, self.start = world, start

    @property
    def note(self) -> str:
        return "\n".join(self.start.summary)

    async def once(self, **args: Any) -> ToolResult:
        """One call, answered as it is."""
        if isinstance(args.get("records"), list):
            args["records"] = [_planned(record, self._owes(record)) for record in args["records"]]
        return await self.start.handlers["learner_record"](ToolCall(name="learner_record", args=_planned(args, self._owes(args))))

    async def tool(self, **args: Any) -> ToolResult:
        """One call; an end that comes back once for what it leaves out (`LessonDesk`) is sent again as it was, but for the
        evidence, which is written: so an evening that is not about that ends as its test says it. Its answer is then both."""
        first = await self.once(**args)
        if COMES_BACK not in first.result_str:
            return first
        ends = [r for r in args.get("records") or [args] if r.get("op") == "lesson" and r.get("action") in ("close", "report")]
        again = await self.once(**{k: v for k, v in ends[-1].items() if k != "evidence"})
        written = first.result_str.partition("The lesson's record was not changed")[0].removeprefix("Tool note: ")
        written = f"Tool note: {written}" if written else ""
        return replace(again, result_str=f"{written}{again.result_str}")

    def _owes(self, args: Mapping[str, Any]) -> bool:
        """Whether an opening or a close now takes a sheet: the one opens a lesson, the other ends one whose call is to come."""
        now = [held for held in self.world.lessons() if held["status"] == "open"]
        return (not now if str(args.get("action")).lower() == "open" else
                any(held["record"].get("call") == "owed" for held in now))

    async def lesson(self, action: str = "", **args: Any) -> ToolResult:
        return await self.tool(op="lesson", action=action, **args)

    async def coaching(self, step: str, *records: Mapping[str, Any]) -> ToolResult:
        return await self.start.handlers["coaching"](ToolCall(name="coaching", args={"step": step,
                                                                                    "records": list(records)}))


# What an intake ends with: its beliefs, here with nothing shown of any skill, and what only the learner can say.
PLACED = (*(item("set", attribute="learning:level", key=s, standing="not_shown", why="correction: toy") for s in SKILLS),
          item("set", attribute="learning:first_language", value="other", why="correction: toy"))
TOLD = (item("add", attribute="goals", fields={"what": "toy goal"}),
        item("add", attribute="situations", fields={"text": "toy situation", "outcome": "toy outcome"}),
        item("set", attribute="self_view", fields={"text": "toy past"}, why="correction: toy"),
        item("add", attribute="interests", fields={"text": "toy like"}))


class LessonWorld:
    def __init__(self, kit_db: Any) -> None:
        self.kit = CoachingStoreKit(kit_db)
        self.store = FirestoreCoachingStore(self.kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]),
                                            meter=self.kit.meter)
        self.clock, self.host = Clock(EVENING), HostWorld()
        self.words = build_words_ledger(self.host.store, self.host.guard)
        services = learning_services(ServicesDeps(self.host.projects, self.host.store, self.host.guard))
        self.kernel = coaching_kernel(REGISTRY, self.store, {"learning": services}, clock=self.clock)
        self.hooks = joined_run_hooks(self.kernel.hooks, learning_run_hooks(
            self.words, None, learning_lessons(REGISTRY, self.kernel.sittings)))
        self.session = WorkspaceSession()
        self.view: Optional[ProjectView] = None
        self.turns = self.calls = 0

    async def begin(self, lines: Sequence[Mapping[str, Any]] = LINES, *, bound_for: str = "unit_plan") -> "LessonWorld":
        """The course begun, with a unit plan of `lines` in force (none: no unit plan yet). Its start and its intake are
        not lived here, and neither ends unlived, so a step after them binds it; `acquainted` ends an intake it is bound for."""
        await self.host.sessions.create_project(USER, SLUG, "learning", SETTING)
        template = await self.host.guard.catalogues(USER, SLUG)
        self.view = ProjectView(slug=SLUG, project_type="learning", registries=template.registries())
        await self.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=EVENING,
                                                               start_on=DAY))
        turn = await self.turn()
        await self.wrote(turn.coaching("learning:level_change", item("set", attribute="bound_for", value=bound_for)))
        if lines:
            await self.plan(lines)
        await self.wrote(turn.tool(kind="block", op="add", topic="Topic one", name="Block one"))
        return self

    async def acquainted(self) -> None:
        """What an intake ends with, on record the way it comes there in one evening: every task tried and every call read, each
        belief placed, and each thing only the learner can say. The end itself is the test's to write."""
        await self.tried("reading", READING_TASKS)
        await self.tried("writing", WRITING_TASKS)
        await self.called(CALLS_READ)
        await self.wrote((await self.turn()).coaching("intake", *PLACED, *TOLD))

    async def tried(self, skill: str, times: int, help_: str = "alone") -> None:
        """So many tasks of the intake, one attempt at a can-do each."""
        await self.wrote((await self.turn()).coaching("intake", *(
            item("observe", kind="learning:can_do_attempt", quote="Línea uno",
                 fields={"can_do": f"toy-can-do-{n}", "skill": skill, "help": help_}) for n in range(times))))

    async def called(self, times: int = 1) -> None:
        """So many calls of the intake, each sent and read by its review, which found the learner's speech in it."""
        for _ in range(times):
            self.calls += 1
            name = f"toy-{self.calls}"
            file = RunFile(f"projects/toy/calls/{name}.md", "Line marker one\nLine marker number two",
                           {TASK_FIELD: CallTask("Toy task", None, Measure.INTAKE).to_record()}, self.today())
            review = await self.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
                TURN_ID_CONTEXT_KEY: f"call:{name}", RECORD_DAY_KEY: self.today().isoformat(), RUN_FILE_KEY: file.to_context()})
            await self.wrote(review.lesson("record", evidence=[
                {"kind": "sample", "fields": {"skill": "speaking", "help": "alone"}, "quote": "marker number two"}]))

    async def plan(self, lines: Sequence[Mapping[str, Any]], unit: str = "u1") -> None:
        turn = await self.turn()
        await self.wrote(turn.coaching("unit_plan", item("plan", kind="unit_plan", for_=unit, outline=list(lines),
                                                         in_force=True, why="correction: the plan of the unit")))

    @staticmethod
    async def wrote(call: Any) -> ToolResult:
        result = await call
        assert not result.failed, result.result_str
        return result

    async def turn(self, text: str = TYPED, *, spoken: bool = False, again: bool = False, learner: bool = True,
                   origin: str = "chat", context: Optional[Mapping[str, Any]] = None,
                   hints: Optional[Mapping[str, datetime]] = None) -> Turn:
        """The learner's next turn (`again`: the same turn run again on another provider); `hints`: the cards the talk
        still shows (`ProjectRun.hints_given`)."""
        self.turns += not again
        given: Dict[str, Any] = {TURN_ID_CONTEXT_KEY: f"t-{self.turns}", **(context or {}),
                                 "current_message_parts": [SimpleNamespace(text=text)]}
        if spoken:
            given[SPOKEN_TURN_KEY] = True
        call = self.host.call(origin=origin, tools={"learner_record"})

        def record(write: Any) -> Any:
            async def bound(name: str, args: Any) -> Any:
                return await write(call.__class__(**{**call.__dict__, "user_id": USER}), SLUG, name, args, self.today())
            return make_record_handler(bound, self.session)

        run = ProjectRun(user_id=USER, owner_present=learner, context=given, record=record, zone=ZONE,
                         run_origin=origin, generation=1, hints_given=hints or {})
        return Turn(self, await self.hooks.run_start(self.view, run))

    def today(self) -> date:
        """The host's day: the learner's local date."""
        return local_date(self.clock.now.timestamp(), ZONE)

    def night(self, days: int = 1) -> None:
        """The same hour, `days` later."""
        self.clock.now = EVENING + timedelta(days=(self.clock.now - EVENING).days + days)

    async def phrase(self, turn: Turn, text: str, **args: Any) -> ToolResult:
        return await turn.tool(kind="word", op="add", word=text, block="B1", **args)

    def lessons(self) -> List[dict]:
        """The lessons as stored, oldest first."""
        return [doc for _, doc in sorted(self.kit.raw("coaching_sittings").items())]

    def next_line(self) -> Optional[str]:
        return self.kit.raw("coaching_current")["_pointer"]["line"]

    async def call_in(self, n: int = -1) -> None:
        """The call the lesson `n` owes is sent and read, and what it was for came up: put on that lesson by its key, open or
        closed, as the call's review puts it there (`call_desk.py`). A lesson that owes none fails the test."""
        key, lesson = sorted(self.kit.raw("coaching_sittings").items())[n]
        assert lesson["record"].get("call") == "owed", lesson["record"]
        run = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=self.clock.now, origin="toy",
                          modality=Modality.TYPED, turn=TurnRef(f"call:{key}", 1, 0, 1), turn_text="", asked_text="")
        done = (await self.kernel.sittings.feed(run, LESSON, lambda held: {"call": "in"}) if lesson["status"] == "open" else
                await self.kernel.sittings.amend(run, LESSON, key, {"call": "in"}, "the call came in"))
        assert not isinstance(done, str), done

    def of_before(self, n: int = -1) -> None:
        """The lesson `n` as a revision from before calls were owed wrote it."""
        record = self.lessons()[n]["record"]
        record.pop("call"), record.pop("call_sheet", None)

    def evidence(self) -> List[dict]:
        return [doc for _, doc in sorted(self.kit.raw("coaching_evidence").items())]


def verdict(item_id: str, mark: str = "right", quote: str = "Línea uno", **extra: Any) -> Dict[str, Any]:
    return {"kind": "learning:verdict", "quote": quote,
            "fields": {"item": item_id, "skill": "writing", "verdict": mark}, **extra}
