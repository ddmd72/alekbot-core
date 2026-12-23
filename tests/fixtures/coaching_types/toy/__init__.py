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
  (`toy:phone`, presence no); one opener through the sitting interface (`toy:start_slip`), one closer of its own
  (`toy:close`) and one pack part (`drills-<side>`);
- a fact provider with one typed fact (`toy:due_count`) and a `return_sign`; one `after_write` (`toy:level`); one
  client wait (`intake`, `toy:drill`); one policy override (`day_ladder`); one kernel milestone turned off
  (`setting_change`);
- the kernel's rule of a line for the held box (`COVER_RULE`, on `cover_descriptor()`): declarations alone;
- a sitting's plan for the same box (`PLANNED_BOX`, on `planned_descriptor()`): declarations alone, with a section that
  shows inside a sitting the labels of what its plan touches;
- open points for that box (`pointed_descriptor()`): a skill's label holds the day its side is checked on again, and with
  `rests` a side may use another. Declarations alone.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, List, Mapping, Optional, Tuple

import yaml

from src.domain.coaching.api import (COMMON_TEXT, Answer, Box, CardKind, CheckProgress, ChecklistItem, ChecklistKind,
    ClientWait, DayPlan, DayRow, DueKind, DueLine, DuesSpec, ExitWrite, Facts, FieldKind, FieldSpec, LineRule, Milestone, NamedThings,
    NamelessLine, OpenPoints, Opener, Outcome, PackSpec, Page, PageExtra, PageRead, PageSource, Planned, ProgrammeRef, RankedCard, SittingRule, SittingView, StateView, StepUse, StepsSpec, SummarySection,
    TypeDescriptor, TypeFacts, TypeStep, TypeStepKind, ValueRecord, Verdict, Views, missing_things, parse_vocabulary, with_line_rule)

PACKAGE = "toy"
SESSION, CHECKIN = "toy:session", "toy:checkin"
LINES = ("u1:l1", "u1:l2", "u1:l3")
POLICY_OVERRIDES: Mapping[str, Any] = {"day_ladder": (3, 9)}
TEXTS = frozenset({"toy-session", "toy-checkin", "resources/retest.md", "resources/shift.md", "resources/regoal.md"})
SKILLS = frozenset({"toy-intake", "toy-retest"})

# Read as a shipped type's will be: its data file, loaded by the caller, parsed by the kernel's pure parser.
VOCABULARY = parse_vocabulary(yaml.safe_load((Path(__file__).parent / "coaching" / "vocabulary.yaml").read_text()))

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


def _judge(view: SittingView) -> Verdict:
    """Done with two drills or more, partial with one, unknown with none (values unlike Learning's)."""
    drills = sum(1 for e in view.evidence if e.kind == "toy:drill")
    outcome = Outcome.DONE if drills >= 2 else Outcome.PARTIAL if drills == 1 else Outcome.UNKNOWN
    return Verdict(outcome, {"drills": drills})


def _advance(view: SittingView, verdict: Verdict) -> Optional[str]:
    """Always names one line on, whatever the outcome; past the last line it names one that is not in force."""
    line = getattr(view.line, "line", view.line)
    index = LINES.index(line) if line in LINES else len(LINES)
    return LINES[index + 1] if index + 1 < len(LINES) else "u1:l9"


def _compose(facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    """One fixed line per row, unlike Learning's word round; `smaller` lists the provider's items."""
    if plan.row is DayRow.PRACTICE and plan.smaller:
        return ("Practice smaller: " + ", ".join(facts.type_facts.smaller),)
    return (f"{plan.row.value.capitalize()}: one balance drill",)


RULE = SittingRule(opens_on=(Opener("toy:start_slip", "chat"),), judge=_judge, advance=_advance)

BOXES = (
    Box(SESSION, texts=("toy-session",), activity=True, presence=True, held=True, makes_sittings=True,
        evidence_kinds=("toy:drill", "toy:remark"), origins=("chat", "toy:phone"), closers=("toy:close",), rule=RULE,
        record_fields=(FieldSpec("drills", FieldKind.INTEGER), FieldSpec("felt", FieldKind.ENUM, ("steady", "shaky"))),
        compose=_compose),
    Box(CHECKIN, texts=("toy-checkin",), activity=True, presence=False, compose=_compose),
)


# The session box closed by the kernel's rule of a line; `cover_descriptor()` is the toy with it. What the toy declares:
# a line names the sides of a drill, and one that names none is run on both; a drill shows its side, a swing shows that
# it was tried and no more.
SIDES = ("left", "right")
NAMED = NamedThings(line_fields=("sides",), evidence_fields=("side",),
                    answers=(Answer("toy:drill", "side", ("left", "right")), Answer("toy:swing", right=())),
                    pages=("gear.md",))
COVER_RULE = LineRule(opens_on=(Opener("toy:start_slip", "chat"),), nameless=NamelessLine({"sides": SIDES}))
COVER_BOX = with_line_rule(replace(BOXES[0], named=NAMED, evidence_kinds=BOXES[0].evidence_kinds + ("toy:swing",)),
                           COVER_RULE)


def missing(view: SittingView) -> Tuple[str, ...]:
    """The sides no sitting of the line that counts has shown."""
    return missing_things(COVER_BOX, view)


def _page(facts: Facts, extra: PageExtra = PageExtra()) -> str:
    return "\n".join(f"{v.envelope.id} kit {v.fields.get('item', '')}" for v in facts.values.get("toy:kit", ()))


VIEWS = Views(pages=(Page("gear.md", _page),),
              sections=(SummarySection("toy:gear", 400, lambda facts, run_kind: _page(facts)),), page_by="side")


def _shifted(facts: Facts) -> bool:
    return facts.value("frame") is not None


def descriptor() -> TypeDescriptor:
    return TypeDescriptor(package=PACKAGE, vocabulary=VOCABULARY, steps=STEPS,
                          dues=DuesSpec(due_kinds=(DueKind("toy:retest", _retest, "toy:check_result"),),
                                        cards=(CardKind("toy:streak", _streak, "cards/streak.md",
                                                        "{count} things are due"),),
                                        return_sign=_return_sign),
                          boxes=BOXES, views=VIEWS, policies=POLICY_OVERRIDES,
                          pack=PackSpec(parts=("drills-<side>",)), predicates={"toy.shifted": _shifted})


def cover_descriptor() -> TypeDescriptor:
    """The toy whose lines name things, over the plan fields that name them."""
    plans = replace(VOCABULARY.plan_fields, line_fields=VOCABULARY.plan_fields.line_fields + (
        FieldSpec("what"), FieldSpec("sides", FieldKind.IDS)))
    return replace(descriptor(), vocabulary=replace(VOCABULARY, plan_fields=plans), boxes=(COVER_BOX, BOXES[1]))


named_descriptor = cover_descriptor


# The same box whose sittings open with a plan. A practice told over the phone is opened by code, with no plan.
PRACTICE = "practice"
PLANNED_BOX = replace(COVER_BOX, plan=Planned(PRACTICE, unplanned=("toy:phone",)))


def _labels(facts: Facts, run_kind: str) -> str:
    """The labels of what the open practice's plan touches: of all that were read when it has none."""
    standing = facts.standing
    if standing is None or standing.extra is None:
        return ""
    held = [v for v in standing.extra.values.get("toy:skill_label", ())
            if standing.touched is None or v.key in standing.touched]
    return "LABELS · " + " · ".join(f"{v.key} {v.fields['label']}" for v in held) if held else ""


def planned_descriptor() -> TypeDescriptor:
    label_read = PageRead(PageSource.DUE_VALUES, "toy:skill_label", line_keys=lambda line: tuple(line.get("sides") or ()),
                          plan_keys=lambda ids: ids)
    return replace(cover_descriptor(), boxes=(PLANNED_BOX, BOXES[1]), views=replace(
        VIEWS, sections=VIEWS.sections + (SummarySection("toy:labels", 400, _labels, outside=False, inside=True),),
        state=StateView(reads=(label_read,))))


def pointed_descriptor(rests: Optional[Mapping[str, Tuple[str, ...]]] = None) -> TypeDescriptor:
    """The toy whose sides, planned and not reached, are kept in sight; `rests`: which sides one uses."""
    points = OpenPoints(rests_on=(lambda facts: rests) if rests is not None else None, checks="toy:skill_label")
    named = replace(NAMED, open_points=points)
    return replace(planned_descriptor(), boxes=(replace(PLANNED_BOX, named=named), BOXES[1]))


def _sides_page(facts: Facts, extra: PageExtra) -> str:
    """One line per thing each of its reads gave."""
    lines = [f"label {v.key} {v.fields['label']}" for v in extra.values["toy:skill_label"]]
    lines += [f"{kind} {e.envelope.id}" for kind, found in extra.evidence.items() for e in found]
    lines += [f"{part} {r['id']}" for part, records in extra.parts.items() for r in records]
    return "\n".join(lines + [f"log {row['id']}" for row in extra.ledgers["log"]]) + "\n"


# A page with each kind of read beside the facts; `paged_descriptor()` is the toy with it.
SIDES_PAGE = Page("sides.md", _sides_page, reads=(
    PageRead(PageSource.ATTRIBUTE, "toy:skill_label"), PageRead(PageSource.EVIDENCE, "toy:drill", days=14),
    PageRead(PageSource.EVIDENCE, "toy:remark", days=3), PageRead(PageSource.PACK_PART, "drills-left"),
    PageRead(PageSource.PACK_PART, "drills-right"), PageRead(PageSource.LEDGER, "log")))


def paged_descriptor() -> TypeDescriptor:
    return replace(descriptor(), views=replace(VIEWS, pages=VIEWS.pages + (SIDES_PAGE,)))


class ToyServices:
    """The toy's I/O half (`TypeServices`): a fact provider over an in-memory ledger, one `after_write`, and one
    ledger a page may read."""

    fact_names: Tuple[str, ...] = ("toy:due_count", "toy:intake_done")
    after_write_kinds: Tuple[str, ...] = ("toy:level",)
    ledger_names: Tuple[str, ...] = ("log",)

    def __init__(self, due_items: Tuple[str, ...] = ()) -> None:
        self.due_items = due_items
        self.mirrored: List[Tuple[str, ...]] = []
        self.programmes: List[ProgrammeRef] = []            # whose programme each call named, in order
        self.log: Tuple[Mapping[str, Any], ...] = ()        # its own ledger's rows
        self.log_asked: List[Tuple[ProgrammeRef, str, int]] = []

    async def facts(self, programme: ProgrammeRef, kernel_facts: Facts, day: date) -> TypeFacts:
        self.programmes.append(programme)
        return TypeFacts(content_due=bool(self.due_items), smaller=self.due_items[:2],
                         typed={"toy:due_count": len(self.due_items),
                                "toy:intake_done": kernel_facts.value("bound_for") is not None})

    async def after_write(self, programme: ProgrammeRef, kinds: Tuple[str, ...],
                          written: Tuple[ValueRecord, ...]) -> None:
        self.programmes.append(programme)
        self.mirrored.append(tuple(v.envelope.id for v in written if v.attribute in self.after_write_kinds))

    async def ledger(self, programme: ProgrammeRef, name: str, limit: int) -> Tuple[Mapping[str, Any], ...]:
        self.log_asked.append((programme, name, limit))
        return self.log[:limit]
