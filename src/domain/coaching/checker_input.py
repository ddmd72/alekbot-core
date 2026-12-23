"""What the plan checker reads (COACHING_PLATFORM_RFC §5.3.6; kernel concept §3.5): a context of its own, assembled by
code from named artefacts only, so the checker sees neither the conversation nor any reason the coach gave for the
plan outside the plan itself. Pure: stdlib and domain. Which artefact goes in is this module's; what each is for is
said to the model by the checker's prompt tokens, so a section here is a header and data.

- **the plan** checked, at its version: what it is for, the milestones it was saved at, what it derives from and
  cites, its prose, its outline line by line, whole;
- beside a **unit plan**, the programme plan it stands in: the one in force for the frame, else the frame's newest;
- beside a **programme plan**, the plan of the unit that runs under this very check (`under_check`, PP-34), whole, with
  the text that plan was made by: it is taught before the check's answer is in, and no check of its own ever reads it.
  Left out when no unit was planned under the check;
- the **pack part** the plan covers (`PackSpec.part_for`, over the programme's own copy), left out when the type
  names none;
- the **frame** and the **setting** in force, and the **text the plan was made by** (the step's skill body), or a line
  saying the step has none of its own (a step run on the kernel's common text, `COMMON_TEXT`, until P17 writes it);
- the client's **open constraints**: every pause span that has not ended, with its break kind; and the values in force
  of every attribute the checker inputs name, over ALL the milestones that held at the save (`milestone` and `held`),
  each once, in the milestones' order: a kernel milestone's input from `steps.checker_inputs`, a type's from its
  `checker_input`;
- at the milestone `plateau_option`, the log of `check_progress` and the last re-plan.

Values are shown whole on one line (`value_words`, uncut) under their record's id. An attribute with no value in force
says so, so the checker can tell an empty record from an input nobody gave it.

Public interface:
    CheckerFacts(...)                                        what the task read
    SECTION_TITLES, NONE_IN_FORCE                            what the prompt token names
    input_attributes(descriptor, milestones) -> tuple of attribute keys
    plan_step(plan) -> str                                   the step whose text made the plan
    render_checker_input(facts, descriptor) -> str
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, List, Mapping, Optional, Tuple

from .breaks import span_end
from .descriptor import TypeDescriptor
from .extension.pack import PackRecords
from .facts import Facts
from .names import CHECK_PROGRESS, FRAME, KERNEL_MILESTONES, LAST_REPLAN, PLAN, SETTING, UNIT_PLAN, PlanKind
from .plan_check import PLATEAU_OPTION, held_milestones
from .records import PlanRecord, ValueRecord
from .value_words import quoted, value_words

NONE_IN_FORCE = "no value in force"
# The section headers, which the prompt token explains by name.
SECTION_TITLES = (_THE_PLAN, _PROGRAMME, _CONTENT, _FRAME, _MADE_BY, _BREAKS, _RECORD, _CHECKS, _UNIT, _UNIT_BY) = (
    "the plan to check", "the programme plan it stands in", "the content it must cover", "frame and setting in force",
    "the text it was made by", "open breaks", "what the record holds about the client",
    "the checks so far and the last re-plan", "the unit that already runs under this check",
    "the text that unit was made by")


@dataclass(frozen=True)
class CheckerFacts:
    """What the task read for one check: the pending record, the checked plan, the facts of the client day, the frame in
    force, the programme plan beside a unit plan, the values of the milestones' inputs by attribute, the text the plan
    was made by (None: its step has none of its own), for the plateau's option the log of `check_progress`, the parts
    of the programme's pack copy the type asked for (`PackSpec.part_reads`), and beside a programme plan the plan of the
    unit that runs under this check, with the text it was made by."""

    pending: ValueRecord
    plan: PlanRecord
    facts: Facts
    frame: str = ""
    programme: Optional[PlanRecord] = None
    values: Mapping[str, Tuple[ValueRecord, ...]] = field(default_factory=dict)
    made_by: Optional[str] = None
    progress: Tuple[ValueRecord, ...] = ()
    parts: PackRecords = field(default_factory=dict)
    unit: Optional[PlanRecord] = None
    unit_made_by: Optional[str] = None


def input_attributes(descriptor: TypeDescriptor, milestones: Tuple[str, ...]) -> Tuple[str, ...]:
    """Every attribute the milestones' checker inputs name, each once, in order."""
    declared = {m.id: m.checker_input for m in descriptor.steps.milestones}
    named: List[str] = []
    for milestone in milestones:
        inputs = (descriptor.steps.checker_inputs.get(milestone, ()) if milestone in KERNEL_MILESTONES
                  else declared.get(milestone, ()))
        named.extend(a for a in inputs if a not in named)
    return tuple(named)


def plan_step(plan: PlanRecord) -> str:
    return UNIT_PLAN if plan.plan_kind == PlanKind.UNIT_PLAN.value else PLAN


def _words(value: Any) -> str:
    return quoted(value, uncut=True)


def _plan_lines(plan: PlanRecord) -> List[str]:
    lines = [f"{plan.envelope.id} · {plan.plan_kind} for {_words(plan.for_)} · version {plan.version}"
             + (f" · derived from {_words(plan.derived_from)}" if plan.derived_from else "")
             + (f" · cites {', '.join(_words(c) for c in plan.cites)}" if plan.cites else "")]
    if plan.text:
        lines.append(f"prose: {_words(plan.text)}")
    name = "line" if plan.plan_kind == PlanKind.UNIT_PLAN.value else "unit"
    lines += [f"{name} {n}: " + " · ".join(f"{k}: {_words(v)}" for k, v in line.items() if v is not None)
              for n, line in enumerate(plan.outline, start=1)]
    return lines


def _value_lines(attribute: str, values: Tuple[ValueRecord, ...], descriptor: TypeDescriptor) -> List[str]:
    if not values:
        return [f"{attribute}: {NONE_IN_FORCE}"]
    return [f"{attribute}{':' + v.key if v.key else ''} ({v.envelope.id}, {v.envelope.on.isoformat()}): "
            f"{value_words(v, descriptor, uncut=True)}" for v in values]


def _pack_part(descriptor: TypeDescriptor, read: CheckerFacts) -> Optional[str]:
    part = descriptor.pack.part_for(read.frame, read.facts, read.parts)
    if part is None or isinstance(part, str):
        return part
    return json.dumps(part, ensure_ascii=False, default=str)


def _spans(facts: Facts) -> List[str]:
    lines = []
    for span in facts.spans:
        end = span_end(span)
        if end is not None and end <= facts.day:
            continue
        lines.append(f"{span.id}: {span.span_kind.value} · break kind {span.break_kind} · practice "
                     f"{span.practice.value} · contact {span.contact.value} · from {span.start.isoformat()}"
                     + (f" to {end.isoformat()}" if end is not None else ", no end set"))
    return lines or ["none"]


def _made_by(plan: PlanRecord, text: Optional[str]) -> str:
    return text if text is not None else f"the step {plan_step(plan)} has no text of its own"


def render_checker_input(read: CheckerFacts, descriptor: TypeDescriptor) -> str:
    """The checker's one user message (module docstring)."""
    facts, milestones = read.facts, held_milestones(read.pending)
    sections: List[Tuple[str, List[str]]] = [
        (_THE_PLAN, [f"saved at: {', '.join(milestones)}", *_plan_lines(read.plan)])]
    if read.programme is not None:
        sections.append((_PROGRAMME, _plan_lines(read.programme)))
    if read.unit is not None:
        sections.append((_UNIT, _plan_lines(read.unit)))
    part = _pack_part(descriptor, read)
    if part is not None:
        sections.append((_CONTENT, [part]))
    sections.append((_FRAME, [
        f"frame: {_words(read.frame) if read.frame else NONE_IN_FORCE}",
        *_value_lines(SETTING, facts.values.get(SETTING, ()), descriptor)]))
    sections.append((_MADE_BY, [_made_by(read.plan, read.made_by)]))
    if read.unit is not None:
        sections.append((_UNIT_BY, [_made_by(read.unit, read.unit_made_by)]))
    sections.append((_BREAKS, _spans(facts)))
    rows = [line for attribute in input_attributes(descriptor, milestones) if attribute not in (FRAME, SETTING)
            for line in _value_lines(attribute, read.values.get(attribute, ()), descriptor)]
    if rows:
        sections.append((_RECORD, rows))
    if PLATEAU_OPTION in milestones:
        sections.append((_CHECKS, [
            *_value_lines(CHECK_PROGRESS, read.progress, descriptor),
            *_value_lines(LAST_REPLAN, facts.values.get(LAST_REPLAN, ()), descriptor)]))
    return "\n\n".join("\n".join([f"## {title}", *lines]) for title, lines in sections)
