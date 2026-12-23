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
- a second rule for the held box (`COVER_RULE`, on `cover_descriptor()`): a line finished over several sittings, the
  line the coach names to take next, a yes below the floor, and nothing left after the last line.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, List, Mapping, Optional, Tuple

import yaml

from src.domain.coaching.api import (COMMON_TEXT, NEXT_LINE_FIELD, Answer, Box, CardKind, CheckProgress, ChecklistItem, ChecklistKind,
    ClientWait, DayPlan, DayRow, DueKind, DueLine, DuesSpec, ExitWrite, Facts, FieldKind, FieldSpec, Flag, Milestone, NamedThings,
    Opener, Outcome, PackSpec, Page, PageExtra, PageRead, PageSource, ProgrammeRef, RankedCard, SittingRule, SittingView, StepUse, StepsSpec, SummarySection,
    TypeDescriptor, TypeFacts, TypeStep, TypeStepKind, ValueRecord, Verdict, Views, parse_vocabulary)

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


# A second rule for the session box, with a line's coverage over several evenings; `cover_descriptor()` is the toy with
# it. A line is run on both sides: done needs the client's yes (`ran`), one side at least shown in this sitting, and
# both sides shown by it and the earlier ones that count toward the line. A yes below that stays `partial`, flagged.
SIDES = ("left", "right")


def shown(view: SittingView) -> frozenset:
    """The sides this sitting's evidence and record hold."""
    return frozenset(e.fields.get("side") for e in view.evidence if e.kind == "toy:drill") & frozenset(SIDES) | frozenset(
        view.record.get("sides") or ())


def missing(view: SittingView) -> Tuple[str, ...]:
    """The sides no sitting of the line that counts has shown."""
    earlier = {side for s in view.earlier for side in s.record.get("sides") or ()}
    return tuple(side for side in SIDES if side not in shown(view) | earlier)


def _judge_cover(view: SittingView) -> Verdict:
    here, yes = shown(view), view.record.get("ran") == "yes"
    record = {"sides": sorted(here)}
    if yes and here and not missing(view):
        return Verdict(Outcome.DONE, record)
    if yes:
        return Verdict(Outcome.PARTIAL, record, flags=(Flag.YES_KEPT_PARTIAL,))
    return Verdict(Outcome.PARTIAL if here or view.report else Outcome.UNKNOWN, record)


def _advance_cover(view: SittingView, verdict: Verdict) -> Optional[str]:
    """The line the coach names, else the next in order; None after the last."""
    if view.report.get(NEXT_LINE_FIELD):
        return view.report[NEXT_LINE_FIELD]
    after = view.lines[view.lines.index(getattr(view.line, "line", "")) + 1:]
    return after[0] if after else None


COVER_RULE = SittingRule(opens_on=(Opener("toy:start_slip", "chat"),), judge=_judge_cover, advance=_advance_cover)
COVER_BOX = replace(BOXES[0], rule=COVER_RULE, record_fields=BOXES[0].record_fields + (
    FieldSpec("sides", FieldKind.IDS), FieldSpec("ran", FieldKind.ENUM, ("yes", "cut_short")),
    FieldSpec(NEXT_LINE_FIELD)))


def _page(facts: Facts, extra: PageExtra = PageExtra()) -> str:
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
                          boxes=BOXES, views=VIEWS, policies=POLICY_OVERRIDES,
                          pack=PackSpec(parts=("drills-<side>",)), predicates={"toy.shifted": _shifted})


def cover_descriptor() -> TypeDescriptor:
    return replace(descriptor(), boxes=(COVER_BOX, BOXES[1]))


# The toy whose lines name things: the sides of a drill. A drill shows its side; a swing shows it was tried, no more.
NAMED = NamedThings(line_fields=("sides",), evidence_fields=("side",),
                    answers=(Answer("toy:drill", "side", ("left", "right")), Answer("toy:swing", right=())),
                    pages=("gear.md",))


def named_descriptor() -> TypeDescriptor:
    plans = replace(VOCABULARY.plan_fields, line_fields=VOCABULARY.plan_fields.line_fields + (
        FieldSpec("what"), FieldSpec("sides", FieldKind.IDS)))
    return replace(descriptor(), vocabulary=replace(VOCABULARY, plan_fields=plans),
                   boxes=(replace(COVER_BOX, named=NAMED, ending_field="ran"), BOXES[1]))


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
