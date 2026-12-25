"""The plan check's invariants over every short sequence of plan writes (COACHING_PLATFORM_RFC §5.3.6; the cycle
table of `src/domain/coaching/plan_check.py`), through the write tool over the store kit with the toy type: two frames,
both plan kinds (a unit-plan milestone that always holds), and the setting's milestone on.

After each step the stored records are read back and checked against a model of the rule written here, apart from
the code:
1. no version comes into force without its own finding set answered, when it has a check of its own, or while the
   newest open check of its scope is another version's (unless it derives from that version, itself or through versions
   that have no check of their own, or a later check of the scope was passed), and in every case the version cites each
   finding of that check that was accepted;
2. a version kept out of force is held back by its own check, its scope's or its parent's of its kind (a unit plan
   also by the frame's first check, PP-34), and once every open check is answered and its version set in force no
   check is left open;
3. a revision of the plan in force comes into force on the coach's write (kernel concept 4.5) when that plan passed the
   newest check of its frame and nothing asked for a check since. This one names no gate, so a rule that model and code
   share cannot hide a version held back for good.

The walks start from three states, each a prefix of steps: a first plan saved; a first plan given up for a second one
that passed its own check at a setting change; the same with the second frame. A sequence that starts with any other
step repeats a shorter one, so the first step is never walked. In these every finding is rejected; a walk of its own
accepts them all, and derives versions with and without citing them.
Every value is invented."""
import itertools
from dataclasses import replace
from typing import List, Optional, Set

import pytest

from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.api import Milestone
from src.domain.coaching.names import RecordKind
from src.domain.coaching.records import PlanFinding
from tests.support.coaching_store_kit import SLUG, USER, env, value
from tests.unit.coaching.test_coaching_write_service import FRAME_A, FRAME_B, _toy_steps
from tests.unit.coaching.write_world import World, item, programme_item

pytestmark = [pytest.mark.asyncio, pytest.mark.slow]        # 657 sequences of four to seven steps

STEPS = ("save A", "save B", "derive A", "unit", "answer", "set", "setting")
KERNEL = ("first_plan", "after_reintake", "setting_change", "plateau_option")
UNIT_MILESTONE = "toy:first_block"
ACCEPTING = ("save A", "derive A", "cite A", "answer", "set", "setting")
CHECKED = ("answer", "set")
WALKS = {("save A",): 3, ("save A", "setting", "save A", *CHECKED): 2, ("save A", "setting", "save B", *CHECKED): 2}


class Model:
    """The stored plans, checks, findings and values in force, read back after a step."""

    def __init__(self, world: World) -> None:
        values = sorted(world.values().values(), key=lambda v: v["at"])
        self.plans = world.raw("coaching_plans")
        self.findings = world.raw("coaching_code_findings")
        self.checks = [v for v in values if v["attribute"] == "plan_check"]
        self.pendings = [v for v in self.checks if v["fields"]["status"] == "pending"]
        self.forced = {k: [v for v in values if v["attribute"] == k] for k in ("programme_plan", "unit_plan")}
        self.answers = [v for v in values if v["attribute"] == "finding"]

    def kind(self, pending) -> str:
        return "programme_plan" if pending["fields"]["milestone"] in KERNEL else "unit_plan"

    def derived(self, plan: str) -> Optional[str]:
        """What `plan` derives from: of a version with no check of its own the nearest checked one behind it, if any."""
        source = named = self.plans[plan].get("derived_from")
        if self.own(plan) is not None:
            return named
        while source is not None and self.own(source) is None:
            source = self.plans[source].get("derived_from")
        return source if source is not None and self.plans[source]["plan_kind"] == self.plans[plan]["plan_kind"] else named

    def uncited(self, checked: str, plan: str, before) -> Set[str]:
        """The findings on `checked` accepted by then that `plan` does not cite."""
        accepted = {a["key"] for a in self.answers if a["at"] < before and a["fields"].get("status") == "accepted"}
        return {f for f, r in self.findings.items() if r["plan"] == checked and f in accepted
                and f not in (self.plans[plan].get("cites") or ())}

    def passed(self, pending, before) -> bool:
        w = pending["fields"]["plan"]
        return any(pending["at"] < v["at"] < before and w in (v["fields"]["plan"], self.derived(v["fields"]["plan"]))
                   for v in self.forced[self.kind(pending)])

    def own(self, plan: str, before=None):
        return next((p for p in self.pendings if p["fields"]["plan"] == plan
                     and (before is None or p["at"] < before)), None)

    def in_scope(self, pending, plan: str) -> bool:
        saved = self.plans[plan]
        if self.kind(pending) != saved["plan_kind"]:
            return False
        return (pending["fields"]["milestone"] != "first_plan"
                or self.plans[pending["fields"]["plan"]]["for"] == saved["for"])

    def released(self, pending, plan: str, before) -> bool:
        """Whether a check asked after `pending`, over the same versions, was passed: `pending`'s version was given up
        (a frame's first check is released by a check of that frame only)."""
        frame = self.plans[plan]["for"]
        saved = self.plans[plan]["at"]      # a version written before the later check was not covered by it
        return any(pending["at"] < p["at"] < saved and self.in_scope(p, plan) and self.passed(p, before)
                   and (pending["fields"]["milestone"] != "first_plan"
                        or self.plans[p["fields"]["plan"]]["for"] == frame) for p in self.pendings)

    def open_checks(self) -> List[dict]:
        return [p for p in self.pendings if not any(
            p["at"] < v["at"] and p["fields"]["plan"] in (v["fields"]["plan"], self.derived(v["fields"]["plan"]))
            for v in self.forced[self.kind(p)])]

    def answered(self, plan: str, before) -> bool:
        status = [c for c in self.checks if c["fields"]["plan"] == plan and c["at"] < before
                  and c["fields"]["status"] in ("findings_in", "answered")]
        ids = [f for f, r in self.findings.items() if r["plan"] == plan]
        done = {a["key"] for a in self.answers if a["at"] < before and a["fields"].get("status")}
        return bool(status) and all(f in done for f in ids)


async def _checked(world: World, fid: str, check) -> None:
    """What P15's checker leaves, dated by the clock: one finding, then the check's status `findings_in`."""
    now = world.clock()
    finding = PlanFinding(envelope=replace(env(fid, RecordKind.PLAN_FINDING, by="plan_check", actor="code"),
                                           on=now.date(), at=now), plan=check["plan"], version=check["version"],
                          milestone=check["milestone"], part="toy part", criterion="toy criterion", text="toy finding")
    await world.store.append_code_record(USER, SLUG, finding, key=fid)
    stamp = value(f"val-s{fid}", "plan_check", {"status": "findings_in", "plan": check["plan"],
                                               "version": check["version"], "milestone": check["milestone"]},
                  by="plan_check")
    later = world.clock()
    await world.kit.append(replace(stamp, envelope=replace(stamp.envelope, on=later.date(), at=later)))


def invariant_one(m: Model) -> None:
    """No version in force past a check it must pass (module docstring, 1)."""
    for values in m.forced.values():
        for v in values:
            if v["by"] == "engine":
                continue                # code's end of the mark restates the unit plan already in force
            plan, at = v["fields"]["plan"], v["at"]
            own = m.own(plan, at)
            if own is not None:
                assert m.answered(plan, at), f"{plan} came into force without its own findings answered"
                assert not m.uncited(plan, plan, at), f"{plan} came into force with a finding of its own accepted"
                continue
            scope = [p for p in m.pendings if p["at"] < at and m.in_scope(p, plan) and not m.passed(p, at)
                     and not m.released(p, plan, at)]
            if scope:
                w = scope[-1]["fields"]["plan"]
                assert w in (plan, m.derived(plan)), f"{plan} came into force past the open check of {w}"
                assert m.answered(w, at), f"{plan} came into force before {w}'s findings were answered"
                assert not m.uncited(w, plan, at), f"{plan} came into force citing not every accepted finding on {w}"


def settled(m: Model) -> Optional[str]:
    """The plan in force when it passed the newest check asked of its frame, itself or by its source, else None."""
    if not m.forced["programme_plan"]:
        return None
    plan = m.forced["programme_plan"][-1]["fields"]["plan"]
    asked = [p for p in m.pendings if m.kind(p) == "programme_plan"]
    newest = asked[-1]["fields"]["plan"] if asked else None
    return plan if newest in (plan, m.derived(plan)) else None


def allowed_reasons(m: Model, plan: str) -> Set[str]:
    """Every text a version may be kept out of force with (module docstring, 2)."""
    saved = m.plans[plan]
    checks = [p for p in m.pendings if p["fields"]["plan"] == plan or m.in_scope(p, plan)]
    parent = m.own(saved.get("derived_from") or "")
    if parent is not None and m.kind(parent) == saved["plan_kind"]:
        checks.append(parent)
    reasons = set()
    for c in checks:
        w, version = c["fields"]["plan"], c["fields"]["version"]
        reasons.add(texts.i7_no_findings(w, version, plan))
        ids = tuple(f for f, r in m.findings.items() if r["plan"] == w)
        done = {a["key"] for a in m.answers if a["fields"].get("status")}
        open_ = tuple(f for f in ids if f not in done)
        if open_:
            reasons.add(texts.i7_unanswered(open_))
        accepted = {a["key"] for a in m.answers if a["fields"].get("status") == "accepted"}
        uncited = tuple(f for f in ids if f in accepted and f not in (saved.get("cites") or ()))
        if uncited and not open_:
            reasons.add(texts.i7_uncited(uncited))
    reasons |= {texts.second_unit(u) for u in ("u1", "u2")}
    return reasons


class Walk:
    """One sequence: the toy with both milestone kinds, a day per step so no step meets I2's one value a day."""

    def __init__(self, world: World, answer: str = "rejected") -> None:
        self.world, self.day, self.units, self.found = world, 0, 0, 0
        self.verdict = answer
        self.setting = "toy:home"

    def run(self):
        self.day += 1
        self.world.clock.day(1)
        return self.world.run(f"t-{self.day}", days=self.day)

    def newest(self, kind: str, for_: Optional[str] = None) -> Optional[str]:
        """The newest saved plan of `kind` (and `for_`), by its id's number."""
        plans = [i for i, p in self.world.raw("coaching_plans").items()
                 if p["plan_kind"] == kind and (for_ is None or p["for"] == for_)]
        return max(plans, key=lambda i: int(i.split("-")[1]), default=None)

    async def answer(self) -> None:
        m = Model(self.world)
        for pending in m.open_checks():
            plan = pending["fields"]["plan"]
            if any(c["fields"]["plan"] == plan and c["fields"]["status"] == "findings_in" for c in m.checks):
                continue
            self.found += 1
            fid = f"find-{self.found}"
            self.world.clock.day(1)
            self.day += 1
            await _checked(self.world, fid, pending["fields"])
            answer = await self.world.write("plan_check", item("set", attribute="finding", key=fid,
                                                                value=self.verdict), run=self.run())
            assert not answer.failed, answer.text

    async def kept(self, answer, plan: Optional[str]) -> None:
        """A version kept out of force names a reason it may be held back by (invariant 2)."""
        if plan is None or not ("kept out of force" in answer.text or "kept, not in force" in answer.text):
            return
        reasons = allowed_reasons(Model(self.world), plan)
        assert any(r in answer.text for r in reasons), (plan, answer.text)

    async def step(self, name: str) -> None:
        w = self.world
        if name in ("save A", "save B"):
            await w.write("plan", programme_item(FRAME_A if name == "save A" else FRAME_B), run=self.run())
        elif name in ("derive A", "cite A"):
            source = self.newest("programme_plan", FRAME_A)
            extra = {"derived_from": source} if source else {}
            if name == "cite A":
                extra["cites"] = sorted(Model(w).findings)
            answer = await w.write("plan", programme_item(FRAME_A, in_force=True, **extra), run=self.run())
            await self.kept(answer, answer.written[0] if answer.written else None)
        elif name == "unit":
            self.units += 1
            source = self.newest("unit_plan")
            extra = {"derived_from": source} if source else {}
            answer = await w.write("unit_plan", item("plan", kind="unit_plan", for_=f"u{2 - self.units % 2}",
                                                     outline=[{"drill": "toy stand"}], in_force=True, **extra),
                                   run=self.run())
            await self.kept(answer, answer.written[0] if answer.written else None)
        elif name == "answer":
            await self.answer()
        elif name == "set":
            plan = self.newest("programme_plan")
            if plan is not None:
                answer = await w.write("plan", item("set", attribute="programme_plan", value=plan), run=self.run())
                assert not answer.failed, answer.text
                await self.kept(answer, plan)
        else:
            self.setting = "toy:park" if self.setting == "toy:home" else "toy:home"
            await w.write("review", item("set", attribute="setting", value=self.setting), run=self.run())

    async def revise(self) -> None:
        """A revision of a settled plan in force goes into force (invariant 3)."""
        m = Model(self.world)
        plan = settled(m)
        if plan is None:
            return
        checks = len(m.pendings)
        answer = await self.world.write("plan", programme_item(m.plans[plan]["for"], derived_from=plan, in_force=True,
                                                               text="toy revision"), run=self.run())
        after = Model(self.world)
        if len(after.pendings) == checks:       # a setting changed since: the revision is a milestone version itself
            assert after.forced["programme_plan"][-1]["fields"]["plan"] == answer.written[0], answer.text

    async def resolve(self) -> None:
        """Every open check answered and passed by its own version, or by one that cites what was accepted of it
        (invariant 2: none is held open for good)."""
        for _ in range(6):
            await self.answer()
            m = Model(self.world)
            opened = m.open_checks()
            if not opened:
                return
            # A version that takes an accepted finding in is a new one, so the newest check holds it: that one goes first.
            pending = opened[-1 if self.verdict == "accepted" else 0]
            plan = pending["fields"]["plan"]
            if m.kind(pending) == "programme_plan" and self.verdict == "accepted":
                await self.world.write("plan", programme_item(m.plans[plan]["for"], derived_from=plan, in_force=True,
                                                               cites=sorted(m.findings)), run=self.run())
            elif m.kind(pending) == "programme_plan":
                await self.world.write("plan", item("set", attribute="programme_plan", value=plan), run=self.run())
            else:
                for_ = m.plans[plan]["for"]
                await self.world.write("unit_plan", item("plan", kind="unit_plan", for_=for_, derived_from=plan,
                                                         outline=[{"drill": "toy stand"}], in_force=True),
                                       run=self.run())
            invariant_one(Model(self.world))
        assert not Model(self.world).open_checks(), [p["fields"] for p in Model(self.world).open_checks()]


@pytest.fixture
def toy_milestones(monkeypatch):
    _toy_steps(monkeypatch, milestones=(Milestone(UNIT_MILESTONE, when="toy.always", checks="unit_plan"),),
               milestones_off=())


async def _walked(kit_db, prefix, tail, verdict="rejected") -> None:
    world = World(kit_db)               # a database of its own per sequence (`EvalDb` in the unit suite)
    await world.root()
    walk = Walk(world, verdict)
    try:
        for name in prefix + tail:
            await walk.step(name)
            invariant_one(Model(world))
        await walk.revise()
        invariant_one(Model(world))
        await walk.resolve()
    except AssertionError as e:
        raise AssertionError(f"after {prefix + tail}: {e}") from e


@pytest.mark.parametrize("prefix", WALKS, ids=lambda p: " > ".join(p))
async def test_every_short_sequence_of_plan_writes_keeps_the_invariants(kit_db, toy_milestones, prefix):
    walked = 0
    for tail in itertools.product(STEPS, repeat=WALKS[prefix]):
        await _walked(kit_db, prefix, tail)
        walked += 1
    assert walked == len(STEPS) ** WALKS[prefix]


async def test_no_short_sequence_brings_in_a_version_that_leaves_an_accepted_finding_uncited(kit_db, toy_milestones):
    walked = 0
    for tail in itertools.product(ACCEPTING, repeat=3):
        await _walked(kit_db, ("save A",), tail, "accepted")
        walked += 1
    assert walked == len(ACCEPTING) ** 3
