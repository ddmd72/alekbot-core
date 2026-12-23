"""The turn summary (COACHING_PLATFORM_RFC §5.3.4, §5.3.7): hook 1's summary part, computed from the programme's
records on every run of a coaching project and never stored. Pure: stdlib and domain.

What it holds, by run kind (the kernel's sections; a type's sections follow, each within its byte budget):
- **chat**: the anchor lines first (an open sitting of a `held` box, then each step at work that has a skill: whether
  its text is in this generation, from the skill names the host saw; while a pause or an end covers the day the steps
  wait, and one line naming the state, its span and the write that ends it stands for theirs), the header, the re-run
  note on a turn's later attempt, the position (phase, bound for, unit, attempt), the failed line while the plan check
  in force failed or its run was lost (P15, from the projection alone; the agenda takes it over in P19), the next line
  whole while a unit is in progress, with where the text of a sitting is until one opens, or, with none left, that the
  unit's end comes next and by which text, the open sittings, the progress section of each step at work, the open re-plan triggers (id and text; P19's agenda takes them
  over), the with-client lines (open wishes, direction, engagement), what is coming up (dated entries from today on),
  today, the ids in force, the policies in force (every switch a text reads, `reader: text`) and the count of records
  this version cannot show;
- **call review**: the status and today's sittings; the type's sections follow, as in the chat and the day message;
- **reminder** (and any other run without the owner): the status and the next line's `what` (no ids);
- **day message** (the kernel's day run, `COACHING_DAY_RUN_ORIGIN`): no agenda; the status, the next line's `what` and
  the engagement. The day plan's row and lines reach the run as its event (`day_message.day_event`), which the day task
  computed before it started the run, so the summary does not plan the day a second time.
The agenda joins the chat row with its due kinds (P19).

Values the coach or the client wrote are quoted (`value_words`: one line, capped at `signal_value`'s cap): data, never
text a reader could take for an instruction; the chat row's next line of the unit plan is quoted whole, never capped
(the reminder's `what` keeps the cap).
`client/now.md` renders the same sections uncut (`uncut`).

**Bounds** (§5.3.4, §5.3.7 item 5). The summary stays under `SUMMARY_MAX` (6,000) characters, a step's progress
section at most `PROGRESS_MAX` (800). The anchor lines, the header, the position and next line, today, the ids, the
policies and the skipped count are never cut. Every other section (the re-run note, the open sittings, each progress
section, the open re-plan triggers, with the client, coming up, the type's sections) is cut by the type sections' rule,
in order: at its own budget (`*_MAX`; a type section's bytes from `views`) or at the room the summary has left,
whichever is smaller; a cut section keeps the lines that fit and ends with one line saying so, `client/now.md` holds it
whole, and `Summary.cut` names it for the run line. So the bound holds whatever the records hold, unless the never-cut
lines alone pass it (a next line or the held sittings' anchors that large).

Public interface:
    RunKind                                        chat · call_review · reminder · day_message
    SummaryInput(...)                              what the summary is computed from
    AnchorShown(name, skill, shown)                one anchor line placed (for the run line)
    Summary(text, anchors, cut)
    render_summary(input, kind, uncut=False) -> Summary
"""
from __future__ import annotations

from dataclasses import dataclass, fields as dataclass_fields
from datetime import date, timedelta
from enum import Enum
from typing import Any, List, Mapping, Optional, Tuple

from . import summary_texts as texts
from .breaks import PauseSpan, span_end
from .descriptor import TypeDescriptor
from .facts import Facts
from .check_run import overdue
from .names import (AGREED_DATES, BOUND_FOR, COMMON_TEXT, DIRECTION, ENGAGEMENT, EVENTS, GOALS_ATTR, HOW_COACHED,
                    PAUSES, PHASE, PLAN_CHECK, PROGRAMME_PLAN, REPLAN_TRIGGER, RETURN_ENTRY, SITUATIONS, UNCHECKED,
                    UNIT, UNIT_END, UNIT_PLAN_ATTR, WEEKDAYS, EntryStatus, GoalOutcome)
from .plan_check import CheckState
from .records import EvidenceRecord, SittingLine, SittingRecord, ValueRecord
from .status import programme_status, status_span
from .step_at_work import ProgressState, progress, step_exit, steps_at_work
from .value_words import quoted, quoted_whole, value_words
from .switches import TEXT



# Bounds (§5.3.4, §5.3.7 item 5), in characters except a type section's own (bytes, §5.3.4).
SUMMARY_MAX = 6000                  # the whole summary stays under this
PROGRESS_MAX = 800                  # one step's progress section
OPEN_SITTINGS_MAX = 600
TRIGGERS_MAX = 600
WITH_CLIENT_MAX = 800
COMING_UP_MAX = 800
RERUN_MAX = 400
CHARACTERS, BYTES = "characters", "bytes"


class RunKind(str, Enum):
    CHAT = "chat"
    CALL_REVIEW = "call_review"
    REMINDER = "reminder"
    DAY_MESSAGE = "day_message"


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
    check: Optional[CheckState] = None                  # the plan check in force, its findings and answers (P14)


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


def _quoted(text: Any, uncut: bool) -> str:
    return quoted(text, uncut)


def _whole(value: Any, uncut: bool) -> str:
    if isinstance(value, (int, float, bool, date)):
        return str(value)
    return quoted(value, uncut=True) if uncut else quoted_whole(value)


def _one(facts: Facts, attribute: str, field_name: str = "value") -> Optional[Any]:
    value = facts.value(attribute)
    return value.fields.get(field_name) if value is not None else None


def _line_words(line: Any) -> str:
    if isinstance(line, SittingLine):
        return f"{line.line} (plan {line.plan} v{line.version}, unit {line.unit} attempt {line.attempt})"
    return str(line)


def _own_text(inp: SummaryInput, step: str) -> str:
    """The skill that holds a step's own text, empty when it has none."""
    use = inp.descriptor.steps.use(step)
    return use.skill if use is not None and use.skill != COMMON_TEXT else ""


def _anchor_lines(inp: SummaryInput, steps: Tuple[str, ...]) -> List[AnchorShown]:
    shown: List[AnchorShown] = []
    for sitting in inp.open_sittings:
        box = next((b for b in inp.descriptor.boxes if b.id == sitting.box), None)
        if box is not None and box.held and box.texts:
            shown.append(AnchorShown(f"box:{box.id}", box.texts[0], box.texts[0] in inp.skill_names))
    for step in steps:
        skill = _own_text(inp, step)
        if skill:
            shown.append(AnchorShown(step, skill, skill in inp.skill_names))
    return shown


def _steps_wait(inp: SummaryInput, span: PauseSpan, status: str, day: date) -> str:
    """The line that stands for the steps' while `span` covers the day. A span ends on the day after its start at the
    earliest (`parse_span`), so that is the day named on its first one."""
    end, skill = span_end(span), _own_text(inp, RETURN_ENTRY)
    return texts.steps_wait_line(status, span.id, span.start.isoformat(), end.isoformat() if end is not None else "",
                                 max(day, span.start + timedelta(days=1)).isoformat(), skill,
                                 skill in inp.skill_names)


def _unit_end(inp: SummaryInput, uncut: bool) -> str:
    """What follows a unit's last line. A page (`uncut`) knows nothing of the conversation, so it says nothing of the
    step's text, as it carries no anchor line."""
    skill = "" if uncut else _own_text(inp, UNIT_END)
    return texts.unit_end_next(UNIT_END, skill, skill in inp.skill_names)


def _sitting_text(inp: SummaryInput) -> List[str]:
    """Where the text of a sitting is, from the box that makes them: an open sitting's own line says it otherwise."""
    skill = next((box.texts[0] for box in inp.descriptor.boxes if box.makes_sittings and box.texts), "")
    return [texts.sitting_text_line(skill, skill in inp.skill_names)] if skill and not inp.open_sittings else []


def _open_triggers(inp: SummaryInput, uncut: bool) -> List[str]:
    """The open re-plan triggers, each text whole; their ids stand in the header, so a cut text leaves its id."""
    held = [v for v in inp.facts.values.get(REPLAN_TRIGGER, ()) if v.status == EntryStatus.OPEN.value]
    if not held:
        return []
    return [texts.open_triggers([v.key or "" for v in held]),
            *(f"- {v.key}: {_whole(v.fields.get('text') or '', uncut)}" for v in held)]


def _check_row(check: Optional[CheckState]) -> List[str]:
    """plan_check's exit row: every finding of the check in force answered (§5.3.7 item 2)."""
    if check is None or not check.findings_in:
        return [texts.progress_exit_findings_not_in()]
    findings = check.checked()
    return [texts.progress_exit_findings(len(findings) - len(check.unanswered()), len(findings))]


def _check_failed(inp: SummaryInput) -> str:
    """The line of a plan check nothing but the coach's retry will make: it failed, or its run was lost."""
    check = inp.check
    if check is None or check.value is None:
        return ""
    if check.failed:
        return texts.plan_check_failed(check.plan, check.version, check.failures)
    return texts.plan_check_lost(check.plan, check.version) if overdue(check.value, inp.facts.day) else ""


def _progress_lines(inp: SummaryInput, step: str) -> List[str]:
    since = step_exit(inp.facts.anchors, step, inp.descriptor)
    items = progress(step, inp.descriptor, inp.facts, inp.epoch, inp.evidence, since)
    row = _check_row(inp.check) if step == PLAN_CHECK else []
    if not items and not row:
        return []
    lines = [texts.progress_header(step, step == "intake"), *row]
    for item in items:
        if item.exit and item.name == "placed beliefs":
            lines.append(texts.progress_exit_beliefs(item.state is ProgressState.YES))
        elif item.exit:
            words = {ProgressState.YES: texts.YES, ProgressState.NO: texts.NO}.get(item.state, texts.NOT_COMPUTED)
            lines.append(texts.progress_exit_fact(item.name, words))
        elif item.state is ProgressState.DONE:
            words = value_words(item.value, inp.descriptor) if item.value is not None else item.detail
            lines.append(texts.progress_done(item.name, words))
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
            extra += " unchecked" if value.fields.get(UNCHECKED) else ""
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


@dataclass(frozen=True)
class _Block:
    """One section of the summary: its lines and, for a section that may be cut, its id, budget and unit."""

    lines: Tuple[str, ...]
    id: str = ""
    budget: int = 0
    unit: str = CHARACTERS

    @property
    def size(self) -> int:
        return len("\n".join(self.lines)) + 1 if self.lines else 0


def _note(block: _Block, limit: int) -> str:
    return texts.section_cut(block.id, limit, block.unit)


def _cut(block: _Block, limit: int) -> List[str]:
    """`block` cut to `limit` characters (bytes for a type section), its newline included: the lines that fit, then
    the one cut line; a type section's text, or a first line longer than the limit, is cut inside the line. The cut
    line alone when nothing else fits (`_fit` reserves room for it)."""
    note = _note(block, limit)
    left = limit - len(note.encode("utf-8")) - 2
    weights = [len(line.encode("utf-8")) if block.unit == BYTES else len(line) for line in block.lines]
    n = 0
    while n < len(weights) and weights[n] + 1 <= left:      # a cut block never fits whole: line n is reached
        left -= weights[n] + 1
        n += 1
    kept = list(block.lines[:n])
    if block.unit == BYTES or not kept:
        piece = block.lines[n].encode("utf-8")[:max(left, 0)].decode("utf-8", "ignore").rstrip()
        if piece:
            kept.append(piece)
    return [*kept, note]


def _type_blocks(inp: SummaryInput, kind: RunKind) -> List[_Block]:
    blocks = []
    for section in inp.descriptor.views.sections:
        text = section.render(inp.facts, kind.value).strip()
        if text:
            blocks.append(_Block((text,), section.id, min(section.budget, SUMMARY_MAX), BYTES))
    return blocks


def _weight(block: _Block) -> int:
    text = "\n".join(block.lines)
    return len(text.encode("utf-8")) if block.unit == BYTES else len(text)


def _fit(blocks: List[_Block], uncut: bool) -> Tuple[List[str], List[str]]:
    """The summary's lines from its blocks (module docstring, "Bounds"). Fixed blocks whole. The room left under
    `SUMMARY_MAX` first reserves every other block's cut line, so a cut section can always say so; then each such
    block, in order, is whole when it fits its own budget and the room, else cut to the smaller of the two."""
    if uncut:
        return [line for b in blocks for line in b.lines], []
    reserve = {i: len(_note(b, b.budget)) + 1 for i, b in enumerate(blocks) if b.id}
    room = SUMMARY_MAX - 1 - sum(b.size for b in blocks if not b.id) - sum(reserve.values())
    lines: List[str] = []
    cut: List[str] = []
    for i, block in enumerate(blocks):
        if not block.id:
            lines.extend(block.lines)
            continue
        space = room + reserve[i]
        if not block.lines or (_weight(block) + 1 <= block.budget and block.size <= space):     # empty: no cut line
            shown = list(block.lines)
        else:
            shown = _cut(block, max(min(block.budget, space), 0))
            cut.append(block.id)
        lines.extend(shown)
        room -= len("\n".join(shown)) + 1 - reserve[i]
    return lines, cut


def render_summary(inp: SummaryInput, kind: RunKind, uncut: bool = False) -> Summary:
    """The summary of one run (module docstring); `uncut` is `client/now.md`'s form (no anchor lines, nothing cut)."""
    facts = inp.facts
    if kind is RunKind.REMINDER:
        reminder = [texts.SUMMARY_HEADER, texts.STATUS_LINE.format(status=_status(inp))]
        what = inp.next_line[1].get("what") if inp.next_line else None
        if what:
            reminder.append(f"{texts.NEXT_LINE} {_quoted(what, uncut)}")       # capped (§5.3.4); only chat's is whole
        return Summary("\n".join(reminder))
    if kind is RunKind.CALL_REVIEW:
        lines, cut = _fit([_Block((texts.SUMMARY_HEADER, _today(inp))), *_type_blocks(inp, kind)], uncut)
        return Summary("\n".join(lines), (), tuple(cut))
    if kind is RunKind.DAY_MESSAGE:
        day = [texts.SUMMARY_HEADER, texts.STATUS_LINE.format(status=_status(inp))]
        what = inp.next_line[1].get("what") if inp.next_line else None
        if what:
            day.append(f"{texts.NEXT_LINE} {_quoted(what, uncut)}")
        engagement = facts.value(ENGAGEMENT)
        if engagement is not None:
            day.append(f"{ENGAGEMENT}: {value_words(engagement, inp.descriptor, uncut)}")
        lines, cut = _fit([_Block(tuple(day)), *_type_blocks(inp, kind)], uncut)
        return Summary("\n".join(lines), (), tuple(cut))
    bound = _one(facts, BOUND_FOR)
    span = status_span(facts.spans, facts.day)          # while one covers the day, no step is at work: they wait
    steps = () if span is not None else steps_at_work(facts.anchors, facts.latest_evidence.values(),
                                                      str(bound) if bound else None, inp.descriptor)
    anchors = [] if uncut else _anchor_lines(inp, steps)
    first = [texts.sitting_anchor_line(a.name.removeprefix("box:"), a.skill, a.shown) if a.name.startswith("box:")
             else texts.anchor_line(a.name, a.skill, a.shown) for a in anchors]
    if span is not None and not uncut:
        first.append(_steps_wait(inp, span, _status(inp), facts.day))
    blocks: List[_Block] = [_Block(tuple(first)), _Block((texts.SUMMARY_HEADER,))]
    if inp.recorded:
        blocks.append(_Block((texts.rerun_note(inp.recorded),), "re-run note", RERUN_MAX))
    unit = facts.value(UNIT)
    head = [texts.position_line(str(_one(facts, PHASE) or texts.NONE), str(bound or texts.NONE),
                                str(unit.fields.get("id")) if unit else texts.NONE,
                                str(unit.fields.get("attempt")) if unit else texts.NONE)]
    failed = _check_failed(inp)
    if failed:
        head.append(failed)
    if inp.unit_in_progress:
        if inp.next_line is None:
            head += [texts.NO_NEXT_LINE] if span is not None else [texts.NO_NEXT_LINE, _unit_end(inp, uncut)]
        else:
            line_id, line_fields = inp.next_line
            # The next line is shown whole (the coach runs all of it), quoted on one line, never capped.
            words = " · ".join(f"{k}: {_whole(v, uncut)}" for k, v in line_fields.items() if v is not None)
            head.append(f"{texts.NEXT_LINE} {line_id} · {words}" if words else f"{texts.NEXT_LINE} {line_id}")
            if span is None and not uncut:      # in a pause none opens; a page knows nothing of the conversation
                head += _sitting_text(inp)
    blocks.append(_Block(tuple(head)))
    blocks.append(_Block(tuple(
        f"{texts.OPEN_SITTING} {sitting.envelope.id} · box {sitting.box} · line {_line_words(sitting.line)} · "
        f"origin {sitting.origin} · opened {sitting.opened_at.strftime('%H:%M')} UTC"
        for sitting in inp.open_sittings), "open sittings", OPEN_SITTINGS_MAX))
    for step in steps:
        blocks.append(_Block(tuple(_progress_lines(inp, step)), f"progress of {step}", PROGRESS_MAX))
    blocks.append(_Block(tuple(_open_triggers(inp, uncut)), "open re-plan triggers", TRIGGERS_MAX))
    blocks.append(_Block(tuple(_with_client(inp, uncut)), "with the client", WITH_CLIENT_MAX))
    blocks.append(_Block(tuple(_coming_up(inp, uncut)), "coming up", COMING_UP_MAX))
    tail = [_today(inp), *_ids(inp), *_policies(inp.switches)]
    if inp.skipped:
        tail.append(texts.skipped_line(inp.skipped))
    blocks.append(_Block(tuple(tail)))
    blocks.extend(_type_blocks(inp, kind))
    lines, cut = _fit([b for b in blocks if b.lines], uncut)
    return Summary("\n".join(lines), tuple(anchors), tuple(cut), steps)
