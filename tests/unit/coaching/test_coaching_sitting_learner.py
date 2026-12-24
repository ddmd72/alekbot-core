"""The sitting rule from the learner's side (COACHING_PLATFORM_RFC §5.3.2), through the real service over the store kit:
whatever a coach does, no line is passed that was not gone through, none gone through is given again unasked, evenings
that belong together finish their line, and an honest learner always gets to the end of the plan.

Written apart from the code and from `sitting_walk.py`: the oracle knows only what happened in each evening (the sides
shown, the client's yes), reads the outcomes and the pointer from the stored documents, and never calls the rules. The
type is the toy with `COVER_RULE` (a line needs both sides and a yes)."""
import random
from datetime import timedelta

import pytest

from src.domain.coaching.records import SittingLine
from tests.unit.coaching.test_coaching_sitting_service import CoverWorld
from tests.unit.coaching.write_world import DAY, item

BOTH = {"left", "right"}
LONG = 29           # PP-2: from this many days without a sitting on, a line begun before is gone over again


class Learner:
    def __init__(self, kit_db) -> None:
        self.world = CoverWorld(kit_db)
        self.day, self.turns, self.unit, self.breaks, self.paused_on = 0, 0, 0, 0, None
        self.shown, self.said_yes, self.on = {}, set(), {}      # by sitting: the sides, the yes, the day
        self.unclaimed = {}         # by day: the sides shown while no sitting of the day was open
        self.sizes, self.planned_on, self.replaced = {}, 0, []

    def stored(self):
        return self.world.raw("coaching_sittings")

    def pointer(self):
        return self.world.raw("coaching_current").get("_pointer")

    def _run(self, turn=None):
        self.turns += turn is None
        return self.world.run(turn=turn or f"t-{self.turns}", days=self.day)

    def _line(self, at, line=None):
        line = line or at["line"] or f"u{self.unit}:l1"
        return SittingLine(at["plan"], at["version"], line.split(":")[0], at["attempt"], line)

    async def _show(self, side, run):
        answer = await self.world.write("sitting", item("observe", kind="toy:drill", fields={"side": side}), run=run)
        assert not answer.failed, answer.text
        open_today = [k for k, s in self.stored().items()
                      if s["status"] == "open" and s["performed_on"] == str(DAY + timedelta(days=self.day))]
        for sides in [self.shown[k] for k in open_today] or [self.unclaimed.setdefault(self.day, set())]:
            sides.add(side)

    def _took(self, answer, sides=(), fields=None):
        if isinstance(answer, str):
            return None, None
        key = answer.record.envelope.id
        self.on[key] = (answer.record.performed_on - DAY).days
        if key not in self.shown:           # a new one takes what the day had and no sitting held
            self.shown[key] = self.unclaimed.pop(self.on[key], set())
        self.shown[key].update(sides)
        if (fields or {}).get("ran") == "yes":
            self.said_yes.add(key)
        return key, (fields or {}).get("next_line")

    @staticmethod
    def _told(unit, yes, name):
        return {**({"ran": "yes"} if yes else {"felt": "steady"}), **({"next_line": f"u{unit}:l{name}"} if name else {})}

    # ------------------------------------------------------------------------- what may happen

    async def open(self, which="next"):
        at = self.replaced[-1] if which == "replaced" and self.replaced else self.pointer()
        line = self._line(at, f"u{self.unit}:l2" if which == "second" else None)
        self._took(await self.world.sittings.open(self._run(), "toy:session", "chat", line, DAY + timedelta(days=self.day)))

    async def show(self, side):
        await self._show(side, self._run())

    async def close(self, sides, yes, name=None):
        run, fields = self._run(), self._told(self.unit, yes, name)
        for side in sides:
            await self._show(side, run)
        return self._took(await self.world.sittings.close(run, "toy:session", "toy:close", fields), (), fields)

    async def tell(self, back, sides, yes, name=None):
        if back > self.day:
            return None
        run, fields = self._run(), self._told(self.unit, yes, name)
        for side in sides:
            await self._show(side, run)
        return self._took(await self.world.sittings.report(
            run, "toy:session", "toy:close", DAY + timedelta(days=self.day - back), fields, "told later", "chat",
            self._line(self.pointer())), sides, fields)

    async def night(self, days):
        self.day += days
        self.world.clock.day(days)
        await self.world.sittings.settle(self._run())

    async def pause(self):
        if self.paused_on is None:
            fields = {"start": str(DAY + timedelta(days=self.day)), "break_kind": "ordinary", "practice": "none",
                      "contact": "unsaid"}
            answer = await self.world.write("start", item("add", attribute="pauses", fields=fields), run=self._run())
            if not answer.failed:           # a day of the last break starts no new one
                self.breaks, self.paused_on = self.breaks + 1, self.day

    async def back(self):
        if self.paused_on is not None:
            if self.day == self.paused_on:
                await self.night(1)
            ended = item("set", attribute="pauses", key=f"brk-{self.breaks}", why="correction: they are back",
                         fields={"resumes_on": str(DAY + timedelta(days=self.day))})
            answer = await self.world.write("start", ended, run=self._run())
            assert not answer.failed, answer.text
            self.paused_on = None

    async def plan(self, kind, lines):
        self.unit += kind == "unit" or not self.unit
        if self.pointer():
            self.replaced.append(self.pointer())
        await self.world.write("unit_plan", item("plan", kind="unit_plan", for_=f"u{self.unit}", in_force=True,
                                                 outline=[{"drill": "stand"}] * lines, why="correction: replanned"),
                               run=self._run())
        self.sizes[self.pointer()["plan"]], self.planned_on = lines, self.day

    # ------------------------------------------------------------------------- what must hold

    async def take(self, step):
        before, held = self.pointer(), self.stored()
        key, named = await getattr(self, step[0])(*step[1:]) or (None, None)
        after, now = self.pointer(), self.stored()
        assert sum(s["status"] == "open" for s in now.values()) <= 1
        for k, s in now.items():
            assert s["status"] == "open" or self.shown[k] <= set(s["record"].get("sides", ())), "a side shown is lost"
            assert set(held.get(k, {}).get("record", ())) <= set(s["record"]), "a field reported is lost"
        if step[0] == "plan":
            return
        if step[0] in ("open", "show", "pause"):
            assert after == before, f"{step[0]} moves the pointer"
        assert {**after, "line": None} == {**before, "line": None}, "a sitting restamps the pointer"
        order = [f"u{self.unit}:l{n + 1}" for n in range(self.sizes[after["plan"]])] + [None]
        moved = order.index(after["line"]) - order.index(before["line"])
        ran = sorted(k for k, s in now.items() if s["status"] == "closed" and s["line"]["plan"] == before["plan"]
                     and s["line"]["line"] == before["line"])
        if moved and after["line"] != named:
            last = max(k for k in ran if now[k]["outcome"] == "done")
            done = {s["line"]["line"] for k, s in now.items() if s["line"]["plan"] == before["plan"] and s["outcome"] == "done"
                    and k != last}
            due = [i for i in order[order.index(before["line"]) + 1:] if before["line"] in done or i not in done]
            assert after["line"] == due[0], "a line is passed over, or given again unasked"
            assert self._together(ran, last, now) == BOTH and last in self.said_yes, "a line not gone through is passed"
        elif not moved and key in ran and key in self.said_yes and self.shown[key] and named != before["line"] and (
                held.get(key, {}).get("outcome") != "done"):
            assert self._together(ran, key, now) != BOTH, "a line gone through is given again"

    def _together(self, ran, key, now):
        """The sides shown on a line up to the evening `key`: since the line was last done and the plan was made, and
        with no gap of `LONG` days between two sittings on the way."""
        first = self.on[key]
        for day in sorted({self.on[k] for k in now if self.on[k] <= first}, reverse=True):
            if first - day >= LONG:
                break
            first = day
        done = max((k for k in ran if k < key and now[k]["outcome"] == "done"), default="")
        counted = [k for k in ran if done < k < key and max(first, self.planned_on) <= self.on[k]
                   and now[k]["outcome"] == "partial"]
        return set().union(self.shown[key], *(self.shown[k] for k in counted))

    async def finish(self):
        """From wherever the walk ended: an evening for one side and the next for the other, to the end of the plan."""
        await self.take(("back",))
        for _ in range(8):
            for side in ("left", "right"):
                await self.take(("night", 1))
                if self.pointer()["line"] is None:
                    return
                await self.take(("open",))
                await self.take(("close", (side,), True))
        raise AssertionError(f"the plan never ends: {self.pointer()}")


def _step(rng):
    sides, yes, name = rng.choice([(), ("left",), ("right",), ("left", "right")]), rng.random() < 0.7, rng.choice(
        [None] * 7 + [1, 2])
    return rng.choice(
        [("open",)] * 5 + [("open", "second"), ("open", "replaced"), ("pause",), ("back",), ("back",)]
        + [("show", rng.choice(["left", "right"]))] * 4 + [("close", sides, yes, name)] * 6
        + [("night", rng.choice([1, 1, 1, 2, 7, 14, 28, 29, 40]))] * 4
        + [("tell", rng.choice([0, 1, 1, 2, 3]), sides, yes, name)] * 3
        + [("plan", rng.choice(["unit", "revision"]), rng.choice([2, 3]))])


@pytest.mark.slow
async def test_no_line_is_skipped_given_twice_or_stuck_whatever_the_coach_does(kit_db):
    rng = random.Random(20261222)
    for _ in range(250):
        steps = [_step(rng) for _ in range(rng.randint(4, 14))]
        learner = Learner(kit_db)
        await learner.plan("unit", 3)
        try:
            for step in steps:
                await learner.take(step)
            await learner.finish()
        except AssertionError as exc:
            raise AssertionError(f"{exc} — after {steps}") from exc
