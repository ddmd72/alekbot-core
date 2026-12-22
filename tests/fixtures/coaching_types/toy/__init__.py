"""The toy coaching type (COACHING_PLATFORM_RFC §7.4): registered only in tests, no `ProjectType` member.

It exercises every kernel feature a shipped type uses, with values different from Learning's, and reaches the kernel
only through `src.domain.coaching.api`, as a type package must (wall rules 2 and 5). The kernel suite
(`tests/unit/coaching/`) runs on it alone. Its subject is invented: a practice of balance drills.

What it declares (the RFC's list):
- four attributes: `toy:skill_label` (`keyed: open`), `toy:check_result` (with anchor values), `toy:level` (a belief
  with a standing scheme), `toy:kit` (a list);
- two evidence kinds: `toy:drill` (typed fields) and `toy:remark` (a quote);
- one due kind (`toy:retest`) and one card (`toy:streak`); one page (`gear.md`) and `page_by: side`;
- one check kind with its mapping (`toy:retest_check`); two decision steps, `toy:shift` (moves the frame without
  goals) and `toy:regoal` (exits to `goals`); one milestone of its own with a checker input (`toy:after_shift`);
- one break kind of its own with no practice (`toy:travel`);
- two boxes with different `activity` and `presence` (`toy:session`, held; `toy:checkin`) and one origin override
  (`toy:phone`, presence no); one opener through the sitting interface (`toy:start_slip`);
- a fact provider with one typed fact (`toy:due_count`) and a `return_sign`; one `after_write` (`toy:level`); one
  client wait (`intake`, `toy:drill`); one policy override (`day_ladder`); one kernel milestone turned off
  (`setting_change`).
"""
from __future__ import annotations

from datetime import date
from typing import Any, List, Mapping, Optional, Tuple

from src.domain.coaching.api import (COMMON_TEXT, Attribute, Box, BreakKind, CardKind, CheckProgress, ChecklistItem,
    ChecklistKind, ClientWait, DayPlan, DayRow, DueKind, DueLine, DuesSpec, EvidenceKind, ExitWrite, Facts,
    FieldKind, FieldSpec, KeyKind, Layer, MergeRule, Milestone, Opener, Origin, Outcome, Page, PlanFields, Practice,
    RankedCard, SittingRecord, SittingRule, StandingScheme, StepUse, StepsSpec, SummarySection, TypeDescriptor,
    TypeFact, TypeFactKind, TypeFacts, TypeStep, TypeStepKind, ValueRecord, Views, Vocabulary)

PACKAGE = "toy"
SESSION, CHECKIN = "toy:session", "toy:checkin"
LINES = ("u1:l1", "u1:l2", "u1:l3")
POLICY_OVERRIDES: Mapping[str, Any] = {"day_ladder": (3, 9)}
TEXTS = frozenset({"toy-session", "toy-checkin", "resources/retest.md", "resources/shift.md", "resources/regoal.md"})
SKILLS = frozenset({"toy-intake", "toy-retest"})

VOCABULARY = Vocabulary(
    attributes=(
        Attribute("toy:skill_label", Layer.BELIEF, KeyKind.KEYED_OPEN,
                  fields=(FieldSpec("label", FieldKind.ENUM, ("new", "steady", "shaky")),), page="gear.md"),
        Attribute("toy:check_result", Layer.PROCESS, fields=(FieldSpec("result", FieldKind.ENUM, ("better", "flat")),),
                  anchor_values=(("result", "flat"),), page="programme.md"),
        Attribute("toy:level", Layer.BELIEF, fields=(FieldSpec("grade", FieldKind.NUMBER),), merge=MergeRule.STANDING,
                  standing=StandingScheme(levels=("stated", "tested"), epoch_steps=("intake",),
                                          override_steps=("toy:shift",)),
                  concluders=("toy:retest_check",), page="about.md"),
        Attribute("toy:kit", Layer.GIVEN, KeyKind.LIST, fields=(FieldSpec("item"),), merge=MergeRule.ACCUMULATE,
                  id_prefix="kit", page="gear.md"),
    ),
    evidence_kinds=(
        EvidenceKind("toy:drill", fields=(FieldSpec("reps", FieldKind.NUMBER),
                                          FieldSpec("side", FieldKind.ENUM, ("left", "right"))),
                     sources=("turn", "code"), modalities=("typed",)),
        EvidenceKind("toy:remark", fields=(FieldSpec("text"),), sources=("turn_quote",)),
    ),
    plan_fields=PlanFields(unit_kinds=("block",), size_unit="sittings", line_fields=(FieldSpec("drill"),)),
    frame_values=("toy:first_stand", "toy:long_stand"),
    setting_values=("toy:home", "toy:park"),
    origins=(Origin("toy:phone", presence=False),),
    break_kinds=(BreakKind("toy:travel", practice=Practice.NONE, practice_may_change=False, open_note=False),),
    type_facts=(TypeFact("toy:due_count", TypeFactKind.NUMBER), TypeFact("toy:intake_done", TypeFactKind.FLAG)),
)

STEPS = StepsSpec(
    type_steps=(
        TypeStep("toy:retest_check", TypeStepKind.CHECK, "resources/retest.md", concludes=("toy:level",),
                 role="retest", progress={"better": CheckProgress.GAINED, "flat": CheckProgress.NO_GAIN}),
        TypeStep("toy:shift", TypeStepKind.DECISION, "resources/shift.md", concludes=("frame",)),
        TypeStep("toy:regoal", TypeStepKind.DECISION, "resources/regoal.md", concludes=("bound_for",)),
    ),
    uses=(
        StepUse("intake", "toy-intake", checklist=(ChecklistItem(ChecklistKind.ATTRIBUTE, "toy:level"),
                                                   ChecklistItem(ChecklistKind.EVIDENCE, "toy:drill", count=2),
                                                   ChecklistItem(ChecklistKind.TYPE_FACT, "toy:intake_done"))),
        StepUse("start", COMMON_TEXT),
        StepUse("toy:retest_check", "toy-retest", exit_write=ExitWrite("toy:check_result")),
        StepUse("toy:shift", COMMON_TEXT),
    ),
    milestones=(Milestone("toy:after_shift", when="toy.shifted", checks="programme_plan",
                          checker_input=("toy:level",)),),
    milestones_off=("setting_change",),          # one kernel milestone turned off (§7.4)
    client_waits=(ClientWait("intake", "toy:drill"),),
    intake_complete="toy:intake_done",
)


def _retest(facts: Facts) -> Optional[DueLine]:
    """Due when the newest check result is flat: the anchor value the vocabulary declares."""
    anchors = facts.anchors.get("toy:check_result")
    flat = anchors.by_value.get(("result", "flat")) if anchors else None
    return DueLine("toy:retest", flat.on, flat.id, "toy:check_result") if flat else None


def _streak(facts: Facts) -> Optional[RankedCard]:
    count = facts.type_facts.typed.get("toy:due_count", 0)
    return RankedCard("toy:streak", "cards/streak.md", {"count": count}) if count >= 3 else None


def _return_sign(facts: Facts) -> bool:
    return bool(facts.type_facts.typed.get("toy:due_count", 0))


def _outcome(line: Any, written: Tuple[Mapping[str, Any], ...]) -> Outcome:
    """Done with two drills or more, partial with one, unknown with none (values unlike Learning's)."""
    drills = sum(1 for w in written if w.get("kind") == "toy:drill")
    return Outcome.DONE if drills >= 2 else Outcome.PARTIAL if drills == 1 else Outcome.UNKNOWN


def _record(line: Any, written: Tuple[Mapping[str, Any], ...]) -> Mapping[str, Any]:
    return {"drills": sum(1 for w in written if w.get("kind") == "toy:drill")}


def _advance(pointer: Optional[str], outcome: Outcome, record: Mapping[str, Any]) -> Optional[str]:
    """Always moves one line on, whatever the outcome; past the last line it names one that is not in force."""
    if pointer is None:
        return LINES[0]
    index = LINES.index(pointer) if pointer in LINES else len(LINES)
    return LINES[index + 1] if index + 1 < len(LINES) else "u1:l9"


def _unit_complete(unit: str, records: Tuple[SittingRecord, ...]) -> bool:
    return sum(1 for r in records if r.outcome is Outcome.DONE) >= len(LINES)


def _compose(facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    """One fixed line per row, unlike Learning's word round; `smaller` lists the provider's items."""
    if plan.row is DayRow.PRACTICE and plan.smaller:
        return ("Practice smaller: " + ", ".join(facts.type_facts.smaller),)
    return (f"{plan.row.value.capitalize()}: one balance drill",)


RULE = SittingRule(opens_on=(Opener("toy:start_slip", "chat"),),
                   outcome=_outcome, record=_record, advance=_advance, unit_complete=_unit_complete)

BOXES = (
    Box(SESSION, texts=("toy-session",), activity=True, presence=True, held=True, makes_sittings=True,
        evidence_kinds=("toy:drill", "toy:remark"), origins=("chat", "toy:phone"), rule=RULE,
        record_fields=(FieldSpec("drills", FieldKind.NUMBER), FieldSpec("felt", FieldKind.ENUM, ("steady", "shaky"))),
        compose=_compose),
    Box(CHECKIN, texts=("toy-checkin",), activity=True, presence=False, compose=_compose),
)


def _page(facts: Facts) -> str:
    return "\n".join(f"{v.envelope.id} kit {v.fields.get('item', '')}" for v in facts.values.get("toy:kit", ()))


VIEWS = Views(pages=(Page("gear.md", _page),),
              sections=(SummarySection("toy:gear", 400, lambda facts, run_kind: _page(facts)),), page_by="side")


def _shifted(facts: Facts) -> bool:
    return facts.value("frame") is not None


def descriptor() -> TypeDescriptor:
    return TypeDescriptor(package=PACKAGE, vocabulary=VOCABULARY, steps=STEPS,
                          dues=DuesSpec(due_kinds=(DueKind("toy:retest", _retest, "toy:check_result"),),
                                        cards=(CardKind("toy:streak", _streak, "cards/streak.md"),),
                                        return_sign=_return_sign),
                          boxes=BOXES, views=VIEWS, policies=POLICY_OVERRIDES, predicates={"toy.shifted": _shifted})


class ToyServices:
    """The toy's I/O half (`TypeServices`): a fact provider over an in-memory ledger, and one `after_write`."""

    after_write_kinds: Tuple[str, ...] = ("toy:level",)

    def __init__(self, due_items: Tuple[str, ...] = ()) -> None:
        self.due_items = due_items
        self.mirrored: List[Tuple[str, ...]] = []

    async def facts(self, kernel_facts: Facts, day: date) -> TypeFacts:
        return TypeFacts(content_due=bool(self.due_items), smaller=self.due_items[:2],
                         typed={"toy:due_count": len(self.due_items),
                                "toy:intake_done": kernel_facts.value("bound_for") is not None})

    async def after_write(self, kinds: Tuple[str, ...], written: Tuple[ValueRecord, ...]) -> None:
        self.mirrored.append(tuple(v.envelope.id for v in written if v.attribute in self.after_write_kinds))
