"""The turn summary (COACHING_PLATFORM_RFC §5.3.4, §5.3.7): hook 1's summary part, computed from the programme's
records on every run of a coaching project and never stored. Pure: stdlib and domain.

What it holds, by run kind (the kernel's sections; a type's sections follow, each within its byte budget):
- **chat**: the anchor lines first (an open sitting of a `held` box, then each step at work that has a skill: whether
  its text is in this generation, from the skill names the host saw), the header, the re-run note on a turn's later
  attempt, the position (phase, bound for, unit, attempt), the next line whole while a unit is in progress, the open
  sittings, the progress section of each step at work, the with-client lines (open wishes, direction, engagement),
  what is coming up (dated entries from today on), today, the ids in force, the policies in force (every switch a
  text reads, `reader: text`) and the count of records this version cannot show;
- **call review**: the status and today's sittings;
- **reminder** (and any other run without the owner): the status and the next line's `what` (no ids).
The agenda joins the chat row with its due kinds (P19), and the day message's row with the day plan (P13).

Values the coach or the client wrote are quoted through `signal_value` (one line, capped): data, never text a reader
could take for an instruction; `client/now.md` renders the same sections uncut (`uncut`). A type section over its
budget is cut at it and says so in one line (`Summary.cut` names it, for the log).

Public interface:
    RunKind                                        chat · call_review · reminder
    SummaryInput(...)                              what the summary is computed from
    AnchorShown(name, skill, shown)                one anchor line placed (for the run line)
    Summary(text, anchors, cut)
    render_summary(input, kind, uncut=False) -> Summary
"""
from __future__ import annotations

from dataclasses import dataclass, fields as dataclass_fields
from datetime import date
from enum import Enum
from typing import Any, List, Mapping, Optional, Tuple

from ..code_signal import signal_value
from . import summary_texts as texts
from .descriptor import TypeDescriptor
from .extension.vocabulary import FieldKind
from .facts import Facts
from .kernel_vocabulary import KERNEL_VOCABULARY
from .names import (AGREED_DATES, BOUND_FOR, COMMON_TEXT, DIRECTION, ENGAGEMENT, EVENTS, GOALS_ATTR, HOW_COACHED,
                    PAUSES, PHASE, PROGRAMME_PLAN, SITUATIONS, UNIT, UNIT_PLAN_ATTR, WEEKDAYS, EntryStatus,
                    GoalOutcome)
from .records import EvidenceRecord, SittingLine, SittingRecord, ValueRecord
from .status import programme_status
from .step_at_work import ProgressState, progress, step_exit, steps_at_work
from .switches import TEXT



class RunKind(str, Enum):
    CHAT = "chat"
    CALL_REVIEW = "call_review"
    REMINDER = "reminder"


@dataclass(frozen=True)
class SummaryInput:
    descriptor: TypeDescriptor
    switches: Any                                       # the type's resolved `Switches`
    facts: Facts
    open_sittings: Tuple[SittingRecord, ...] = ()
    next_line: Optional[Tuple[str, Mapping[str, Any]]] = None   # the line id and its fields
    unit_in_progress: bool = False
    epoch: Optional[str] = None                         # the current epoch (intake's window)
    evidence: Tuple[EvidenceRecord, ...] = ()           # the progress window's evidence
    skill_names: Tuple[str, ...] = ()                   # the skill bodies visible in this generation
    skipped: int = 0
    recorded: Tuple[str, ...] = ()                      # what an earlier attempt of this turn recorded


@dataclass(frozen=True)
class AnchorShown:
    name: str
    skill: str
    shown: bool


@dataclass(frozen=True)
class Summary:
    text: str
    anchors: Tuple[AnchorShown, ...] = ()
    cut: Tuple[str, ...] = ()
    steps: Tuple[str, ...] = ()


def _attribute(descriptor: TypeDescriptor, name: str) -> Any:
    return KERNEL_VOCABULARY.attribute(name) or descriptor.vocabulary.attribute(name)


def _quoted(text: Any, uncut: bool) -> str:
    return " ".join(str(text).split()) if uncut else signal_value(str(text))


def value_words(value: ValueRecord, descriptor: TypeDescriptor, uncut: bool = False) -> str:
    """A value's typed fields in words: free text quoted, every other kind as stored."""
    attribute = _attribute(descriptor, value.attribute)
    specs = {s.name: s for s in (attribute.fields_for(value.key if attribute and attribute.parts else None)
                                 if attribute else ())}
    parts = []
    for name, raw in value.fields.items():
        if raw is None:
            continue
        spec = specs.get(name)
        shown = _quoted(raw, uncut) if spec is None or spec.kind is FieldKind.TEXT else (
            ", ".join(raw) if isinstance(raw, (list, tuple)) else str(raw))
        parts.append(shown if name in ("value", "text") and len(value.fields) == 1 else f"{name}: {shown}")
    if value.standing:
        parts.append(f"standing {value.standing}")
    return " · ".join(parts)


def _one(facts: Facts, attribute: str, field_name: str = "value") -> Optional[Any]:
    value = facts.value(attribute)
    return value.fields.get(field_name) if value is not None else None


def _line_words(line: Any) -> str:
    if isinstance(line, SittingLine):
        return f"{line.line} (plan {line.plan} v{line.version}, unit {line.unit} attempt {line.attempt})"
    return str(line)


def _anchor_lines(inp: SummaryInput, steps: Tuple[str, ...]) -> List[AnchorShown]:
    shown: List[AnchorShown] = []
    for sitting in inp.open_sittings:
        box = next((b for b in inp.descriptor.boxes if b.id == sitting.box), None)
        if box is not None and box.held and box.texts:
            shown.append(AnchorShown(f"box:{box.id}", box.texts[0], box.texts[0] in inp.skill_names))
    for step in steps:
        use = inp.descriptor.steps.use(step)
        if use is not None and use.skill and use.skill != COMMON_TEXT:
            shown.append(AnchorShown(step, use.skill, use.skill in inp.skill_names))
    return shown


def _progress_lines(inp: SummaryInput, step: str) -> List[str]:
    since = step_exit(inp.facts.anchors, step, inp.descriptor)
    items = progress(step, inp.descriptor, inp.facts, inp.epoch, inp.evidence, since)
    if not items:
        return []
    lines = [texts.progress_header(step, step == "intake")]
    for item in items:
        if item.exit and item.name == "placed beliefs":
            lines.append(texts.progress_exit_beliefs(item.state is ProgressState.YES))
        elif item.exit:
            words = {ProgressState.YES: texts.YES, ProgressState.NO: texts.NO}.get(item.state, texts.NOT_COMPUTED)
            lines.append(texts.progress_exit_fact(item.name, words))
        elif item.state is ProgressState.DONE:
            lines.append(texts.progress_done(item.name, item.detail))
        elif item.state is ProgressState.NOT_SHOWN:
            lines.append(texts.progress_not_shown(item.name))
        elif item.state is ProgressState.NOT_COMPUTED:
            lines.append(texts.progress_exit_fact(item.name, texts.NOT_COMPUTED))
        else:
            lines.append(texts.progress_open(item.name, texts.gathered(item.detail)))
    return lines


def _with_client(inp: SummaryInput, uncut: bool) -> List[str]:
    facts, d = inp.facts, inp.descriptor
    lines = [f"- open wish {v.key}: {value_words(v, d, uncut)}" for v in facts.values.get(HOW_COACHED, ())
             if v.status != EntryStatus.ENDED.value]
    for name in (DIRECTION, ENGAGEMENT):
        value = facts.value(name)
        if value is not None:
            lines.append(f"- {name}: {value_words(value, d, uncut)}")
    return [texts.WITH_CLIENT, *lines] if lines else []


def _dated(value: ValueRecord) -> List[Tuple[date, str]]:
    f = value.fields
    out = []
    for name in ("date", "moved_to", "resumes_on", "start"):
        day = f.get(name)
        if isinstance(day, date):
            out.append((day, name))
    return out


def _coming_up(inp: SummaryInput, uncut: bool) -> List[str]:
    facts, day = inp.facts, inp.facts.day
    rows: List[Tuple[date, str]] = []
    for attribute in (GOALS_ATTR, SITUATIONS, EVENTS, AGREED_DATES, PAUSES):
        for value in facts.values.get(attribute, ()):
            if value.status == EntryStatus.ENDED.value:
                continue
            if attribute == GOALS_ATTR and value.fields.get("outcome") not in (None, GoalOutcome.OPEN.value):
                continue
            for when, name in _dated(value):
                if when >= day:
                    rows.append((when, f"- {when.isoformat()} {attribute} {value.key} ({name}): "
                                       f"{value_words(value, inp.descriptor, uncut)}"))
    rows.sort(key=lambda r: r[0])
    return [texts.COMING_UP, *(r[1] for r in rows)] if rows else []


def _ids(inp: SummaryInput) -> List[str]:
    facts = inp.facts
    parts = []
    for name in (PROGRAMME_PLAN, UNIT_PLAN_ATTR):
        value = facts.value(name)
        if value is not None:
            extra = f" under_check v{value.fields['under_check']}" if value.fields.get("under_check") else ""
            parts.append(f"{name} {value.fields.get('plan')} v{value.fields.get('version')}{extra}")
    unit = facts.value(UNIT)
    if unit is not None:
        parts.append(f"unit {unit.fields.get('id')}")
    if inp.epoch:
        parts.append(f"epoch {inp.epoch}")
    return [f"{texts.IDS} {' · '.join(parts)}"] if parts else []


def _policies(switches: Any) -> List[str]:
    rows = [f"- `{f.metadata['id']}`: {getattr(switches, f.name)}" for f in dataclass_fields(switches)
            if f.metadata.get("reader") == TEXT]
    return [texts.POLICIES, *rows] if rows else []


def _status(inp: SummaryInput) -> str:
    return programme_status(inp.facts.spans, inp.facts.day).value


def _today(inp: SummaryInput) -> str:
    day = inp.facts.day
    keys = [s.envelope.id for s in inp.facts.sittings if s.performed_on == day]
    return texts.today_line(day.isoformat(), WEEKDAYS[day.weekday()], _status(inp), ", ".join(keys) or texts.NONE)


def _type_sections(inp: SummaryInput, kind: RunKind, uncut: bool) -> Tuple[List[str], List[str]]:
    lines, cut = [], []
    for section in inp.descriptor.views.sections:
        text = section.render(inp.facts, kind.value).strip()
        if not text:
            continue
        raw = text.encode("utf-8")
        if not uncut and len(raw) > section.budget:
            text = raw[:section.budget].decode("utf-8", "ignore").rstrip()
            lines.extend([text, texts.section_cut(section.id, section.budget)])
            cut.append(section.id)
        else:
            lines.append(text)
    return lines, cut


def render_summary(inp: SummaryInput, kind: RunKind, uncut: bool = False) -> Summary:
    """The summary of one run (module docstring); `uncut` is `client/now.md`'s form (no anchor lines, nothing cut)."""
    facts = inp.facts
    if kind is RunKind.REMINDER:
        reminder = [texts.SUMMARY_HEADER, texts.STATUS_LINE.format(status=_status(inp))]
        what = inp.next_line[1].get("what") if inp.next_line else None
        if what:
            reminder.append(f"{texts.NEXT_LINE} {_quoted(what, uncut)}")
        return Summary("\n".join(reminder))
    if kind is RunKind.CALL_REVIEW:
        return Summary("\n".join([texts.SUMMARY_HEADER, _today(inp)]))
    bound = _one(facts, BOUND_FOR)
    steps = steps_at_work(facts.anchors, facts.latest_evidence.values(), str(bound) if bound else None,
                          inp.descriptor)
    anchors = [] if uncut else _anchor_lines(inp, steps)
    lines: List[str] = [(texts.sitting_anchor_line(a.name.removeprefix("box:"), a.skill, a.shown)
                         if a.name.startswith("box:") else texts.anchor_line(a.name, a.skill, a.shown))
                        for a in anchors]
    lines.append(texts.SUMMARY_HEADER)
    if inp.recorded:
        lines.append(texts.rerun_note(inp.recorded))
    unit = facts.value(UNIT)
    lines.append(texts.position_line(str(_one(facts, PHASE) or texts.NONE), str(bound or texts.NONE),
                                     str(unit.fields.get("id")) if unit else texts.NONE,
                                     str(unit.fields.get("attempt")) if unit else texts.NONE))
    if inp.unit_in_progress:
        if inp.next_line is None:
            lines.append(texts.NO_NEXT_LINE)
        else:
            line_id, line_fields = inp.next_line
            words = " · ".join(f"{k}: {_quoted(v, uncut)}" for k, v in line_fields.items() if v is not None)
            lines.append(f"{texts.NEXT_LINE} {line_id} · {words}" if words else f"{texts.NEXT_LINE} {line_id}")
    for sitting in inp.open_sittings:
        lines.append(f"{texts.OPEN_SITTING} {sitting.envelope.id} · box {sitting.box} · line "
                     f"{_line_words(sitting.line)} · origin {sitting.origin} · opened "
                     f"{sitting.opened_at.strftime('%H:%M')} UTC")
    for step in steps:
        lines.extend(_progress_lines(inp, step))
    lines.extend(_with_client(inp, uncut))
    lines.extend(_coming_up(inp, uncut))
    lines.append(_today(inp))
    lines.extend(_ids(inp))
    lines.extend(_policies(inp.switches))
    if inp.skipped:
        lines.append(texts.skipped_line(inp.skipped))
    type_lines, cut = _type_sections(inp, kind, uncut)
    lines.extend(type_lines)
    return Summary("\n".join(lines), tuple(anchors), tuple(cut), steps)
