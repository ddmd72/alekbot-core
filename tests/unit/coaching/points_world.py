"""The world of the open points' tests (COACHING_PLATFORM_RFC §5.3.4): the toy that declares them, over the store kit with
the real write service, sitting service, reader, pages and hooks. A plan names sides; a practice takes some on, answers them
and says how its parts stand. A drill is a success, a swing a miss. Every value is invented."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any, Mapping, Optional, Sequence, Tuple

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.answer_field import AnswerOutcome, FieldAnswer
from src.domain.coaching.extension.boxes import Answer
from src.domain.coaching.line_rule import with_line_rule
from src.domain.coaching.open_points import OpenPoint, open_points
from src.domain.coaching.records import SittingLine
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import RunEnd
from src.domain.run_project import run_zone_scope
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.sitting_service import SittingService
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER
from tests.unit.coaching.test_coaching_sitting_plan_service import part
from tests.unit.coaching.test_coaching_sitting_state_run import Runs
from tests.unit.coaching.write_world import DAY, MORNING, ZONE, item

PAGE = "open-points.md"


def registry(descriptor: Any) -> CoachingRegistry:
    return CoachingRegistry.build([TypeRegistration(descriptor, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])


def line(what: str, *sides: str) -> Mapping[str, Any]:
    return {"what": what, "sides": list(sides)}


def named_type(*things: str, rests: Optional[Mapping[str, Tuple[str, ...]]] = None,
               right: Optional[Tuple[str, ...]] = None) -> Any:
    """The toy that declares open points, over `things` in place of its two sides: a drill of any of them, or of those in
    `right` alone, is a success."""
    d = toy.pointed_descriptor(rests)
    kinds = tuple(replace(k, fields=tuple(replace(f, values=things) if f.name == "side" else f for f in k.fields))
                  for k in d.vocabulary.evidence_kinds)
    box = d.sitting_box
    named = replace(box.named, answers=(Answer("toy:drill", "side", right or things), Answer("toy:swing", right=())))
    held = with_line_rule(replace(box, named=named, rule=None, record_fields=toy.BOXES[0].record_fields), toy.COVER_RULE)
    return replace(d, vocabulary=replace(d.vocabulary, evidence_kinds=kinds), boxes=(held, d.boxes[1]))


class PointsWorld(Runs):
    def __init__(self, kit_db: Any, descriptor: Any = None) -> None:
        super().__init__(kit_db)
        self.type = descriptor or toy.pointed_descriptor()
        self.kit.store = self.store = FirestoreCoachingStore(self.kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([self.type]),
                                                             meter=self.kit.meter)
        self.registry = registry(self.type)
        self.attempts = {"u1": 1}
        self.plan: Tuple[str, str, int] = ("", "", 0)           # its id, its unit, its version
        self._turns = 0

        async def nothing(user_id: str, slug: str, package: str) -> None:
            return None

        self.writes = CoachingWriteService(self.store, self.registry, self.dispatch.dispatch, clock=self.clock)
        self.sittings = SittingService(self.store, self.registry, nothing, clock=self.clock)
        self.reader = ProgrammeReader(self.store, self.registry, {toy.PACKAGE: self.services})
        self.pages = ClientPagesService(self.reader, self.store, clock=self.clock)

    def turn(self) -> str:
        self._turns += 1
        return f"t-{self._turns}"

    def _on(self, days: int) -> None:
        self.clock.now = max(self.clock.now, MORNING + timedelta(days=days))

    async def put(self, step: str, *records: Any, days: int = 0) -> str:
        self._on(days)
        answer = await self.write(step, *records, run=self.run(self.turn(), days=days))
        assert not answer.failed, answer.text
        return answer.text

    async def planned(self, *outline: Mapping[str, Any], unit: str = "u1", days: int = 0, in_force: bool = True) -> None:
        """A version of the unit's plan, in force unless it is only saved."""
        await self.put("unit_plan", item("plan", kind="unit_plan", for_=unit, outline=list(outline), in_force=in_force,
                                         why="correction: toy reason"), days=days)
        if in_force:
            newest = max((r for r in self.raw("coaching_plans").values() if r["for"] == unit), key=lambda r: r["version"])
            self.plan = newest["id"], unit, newest["version"]
            self.attempts[unit] = self.raw("coaching_current")["_pointer"]["attempt"]

    async def ended(self, result: str = "met", days: int = 0, **fields: Any) -> None:
        await self.put("unit_end", item("set", attribute="unit_result", fields={"result": result, **fields}), days=days)

    def at(self, line_id: Optional[str] = None) -> SittingLine:
        plan, unit, version = self.plan
        return SittingLine(plan, version, unit, self.attempts[unit], line_id or self.next_line())

    async def opens(self, *sides: str, days: int = 0, at: Optional[SittingLine] = None) -> None:
        """A practice opened on the next line, with one part of its plan for each of `sides`."""
        self._on(days)
        opened = await self.begin({"why": "toy reason", "parts": [part(f"part {s}", s) for s in sides] or [part("warm up")]},
                                  days=days, line=at or self.at(), turn=self.turn())
        assert not isinstance(opened, str), opened

    async def shows(self, side: str, hit: bool = True, days: int = 0) -> None:
        """A drill of the side, or a swing: tried, and missed."""
        await self.put("sitting", item("observe", kind="toy:drill" if hit else "toy:swing", fields={"side": side}), days=days)

    async def stands(self, value: str, days: int = 0) -> None:
        self._on(days)
        run = await self.start(turn=self.turn(), registry=self.registry)
        await run.finish(RunEnd(answers={"sitting_state": FieldAnswer(AnswerOutcome.GIVEN, value)}))

    async def shuts(self, days: int = 0, **fields: Any) -> None:
        self._on(days)
        closed = await self.close(fields, days=days, turn=self.turn())
        assert not isinstance(closed, str), closed

    async def evening(self, *sides: str, days: int = 0, begun: Sequence[str] = (), hit: Sequence[str] = (),
                      missed: Sequence[str] = (), at: Optional[SittingLine] = None, silent: bool = False,
                      **fields: Any) -> None:
        """A whole practice: its parts, those begun, what was answered, and its close; `silent`: nothing was said of how the
        parts stood."""
        await self.opens(*sides, days=days, at=at)
        for side in hit:
            await self.shows(side, days=days)
        for side in missed:
            await self.shows(side, hit=False, days=days)
        if sides and not silent:
            await self.stands("; ".join(f"p{n} {'in work' if s in begun else 'not reached'}" for n, s in
                                        enumerate(sides, start=1)), days=days)
        await self.shuts(days=days, **fields)

    async def let_go(self, thing: str, days: int = 0, why: str = "toy reason to leave it") -> str:
        """The answer's one item line."""
        self._on(days)
        answer = await self.write("unit_plan", item("add", attribute="let_go", value=thing, why=why),
                                  run=self.run(self.turn(), days=days))
        return answer.text.split("\n")[1]

    async def seen(self, days: int = 0) -> Any:
        return await self.reader.read(USER, SLUG, toy.PACKAGE, DAY + timedelta(days=days), DAY, state=True)

    async def points(self, days: int = 0) -> Any:
        read = await self.seen(days)
        return open_points(self.type, read.facts, read.next_line[0] if read.next_line else None)

    async def says(self, days: int = 0) -> str:
        return render_summary(await self.seen(days), RunKind.CHAT).text

    async def strand(self, days: int = 0) -> str:
        """The summary's lines on the open points: their heading and the indented lines under it."""
        lines = (await self.says(days)).split("\n")
        at = next((n for n, text in enumerate(lines) if text.startswith("OPEN POINTS")), None)
        if at is None:
            return ""
        end = next((n for n in range(at + 1, len(lines)) if not lines[n].startswith("  ")), len(lines))
        return "\n".join(lines[at:end])

    async def page(self, days: int = 0, path: str = PAGE) -> str:
        self._on(days)
        with run_zone_scope(ZONE):
            return await self.pages.read(USER, SLUG, path)


def told(points: Sequence[OpenPoint]) -> Tuple[Tuple[str, str, int], ...]:
    """Each point by its thing, its mark and how often it was carried."""
    return tuple((p.thing, p.mark.value, p.carried) for p in points)
