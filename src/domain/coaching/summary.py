"""The turn summary (COACHING_PLATFORM_RFC §5.3.4, §5.3.7): hook 1's summary part, computed from the programme's
records on every run of a coaching project and never stored. Pure: stdlib and domain.

What it holds, by run kind (the kernel's sections; a type's sections follow, each within its byte budget):
- **chat**: the anchor lines first (an open sitting of a `held` box, by the box's text, but one of the intake by the
  intake's own, which its step's line names already; then each step at work that has a skill: whether
  its text is in this generation, from the skill names the host saw; while a pause or an end covers the day the steps
  wait, and one line naming the state, its span and the write that ends it stands for theirs), one sentence on how to
  read what follows, the re-run note on a turn's later attempt, the failed line while the plan check in force failed or
  its run was lost (P15, from the projection alone; the agenda takes it over in P19), with no line left of a unit in
  progress that its end comes next and by which text, the progress section of each step at work, the open re-plan
  triggers (id and text; P19's agenda takes them over); then **how the programme goes** (`strands.py`): its strands
  whole while no sitting is open, only what touches its line while one is, the type's sections in their place among
  them; then the direction and the ids in force, only while a planning step (`PLANNING`) is at work, which writes by
  them, or while a plan in force is unchecked or a version waits for its check, today with whether it is an agreed day, the
  policies in force (every switch a text reads, `reader: text`) and the count of records this version cannot show;
- **call review**: the status and today's sittings, the plan of the day's sitting and how its parts stand (while it is
  open that run says it anew, as a chat's does: `sitting_state.py`), the type's sections, and the client's open wishes, which the review
  of a call is held against;
- **reminder** (and any other run without the owner): the status, the next line's `what` (no ids), the type's sections that
  stand always (`SummarySection.always`) and the client's open wishes on how to be coached, since that run speaks to them;
- **day message** (the kernel's day run, `COACHING_DAY_RUN_ORIGIN`): how the programme goes, as a chat reads it but for what
  serves a reply or a plan (`strands.py`), and today with the status and whether it is an agreed day; a small message
  (the way back, a pause, a client gone quiet) has the dates ahead, their wishes, today and the type's sections that stand
  always. No anchor
  lines, progress, ids or policies: that run records nothing. The day plan's row and lines reach the run as its event
  (`day_message.day_event`), which the day task computed before it started the run, so the summary does not plan the day
  a second time; what a type's section needs of them it finds in `Facts.day_message`.
- **planning** (the run that makes the next plan, `COACHING_PLAN_RUN_ORIGIN`, §5.4.8): the chat's row whole, since it decides
  as a chat does, but for where a sitting's text is: it opens none.
While that run is under way (`SummaryInput.plan_ahead`), a chat's planning steps (`MADE_AHEAD`) are not at work in it: one
line says who makes the plan and what the client can do meanwhile, in place of their anchor lines and progress. A unit in
progress goes on only while a check's findings are answered; what else is planned moves its lines (`PlanDue.lines_move`),
so no sitting opens on the old ones. A plan that waits for a sitting to be read (`plan_held`) is told the same way, by a line
that says what it waits for. While a sitting is open, a review that a re-plan trigger asks for and the answers to a
check's findings (`PlanDue.after_sitting`) are no step at work in a chat, and one line says so: the client's message is
answered, the sitting is not cut, and the plan run does that work once it has ended. When that run fails or never comes, the step is at work again in the next
chat with no sitting open: what is due is read from the records, so nothing is lost by the wait.
**A reason that is gone:** while a re-plan trigger is open and a line is ahead, a chat with no sitting open and the day's message
are told that a line made for that reason alone is not opened, or named, as if it still counted. Which trigger says so is
the coach's to read: the records do not mark it.
**Still to tell** (`still_to_tell.py`), in a chat with no sitting open and no plan being made: how long the way is, where
a new unit leads and what a review changed, until a sitting opened after it.
The agenda joins the chat row with its due kinds (P19).

Values the coach or the client wrote are quoted (`value_words`: one line, capped at `signal_value`'s cap): data, never
text a reader could take for an instruction; the chat's next line, or the open sitting's, is quoted whole, never capped
(the reminder's `what` keeps the cap). A wish on how to be coached is shown whole or left out with the cut line, an open
request whole or by its id alone.
`client/now.md` renders the same sections uncut (`uncut`), a type's own as `SummarySection.whole` gives it.

**Bounds** (§5.3.4, §5.3.7 item 5). The summary stays under `SUMMARY_MAX` (6,000) characters, and under that and its actual
length (at most `LINE_STATE_MAX`, 1,700) while how the things of the next line stand is shown, so that nothing else gives way to it; a step's progress
section at most `PROGRESS_MAX` (1,000). The anchor lines, the header, the line at hand, how the
things of the next line stand on record (`Views.line_state`), a
sitting's plan and how it stands, today, the ids, the policies, the skipped count and a type's section that says so (`kept`) are never cut. Every other section
(the re-run note, each progress section, the open re-plan triggers, each strand, the type's sections) is cut by the type sections' rule, in order: at its own budget (`*_MAX`, here and in
`strands.py`; a type section's bytes from `views`) or at the room the summary has left, whichever is smaller; a cut section keeps the lines that fit and ends with one line saying so, `client/now.md` holds it
whole, and `Summary.cut` names it for the run line. So the bound holds whatever the records hold, unless the never-cut
lines alone pass it (a line at hand or the held sittings' anchors that large).

Public interface:
    SummaryInput(...)                              what the summary is computed from
    AnchorShown(name, skill, shown)                one anchor line placed (for the run line)
    Summary(text, anchors, cut)
    render_summary(input, kind, uncut=False, line_state=True) -> Summary
"""
from __future__ import annotations

from dataclasses import dataclass, fields as dataclass_fields
from datetime import date, timedelta
from typing import Any, Iterable, List, Mapping, Optional, Tuple

from . import strands, summary_texts as texts
from .breaks import PauseSpan, span_end
from .check_run import overdue
from .descriptor import TypeDescriptor
from .extension.views import LINE_STATE_MAX, SummarySection
from .facts import Facts
from .held_evidence import HeldRead
from .names import (AVAILABILITY, BOUND_FOR, COMMON_TEXT, DIRECTION, GOALS, INTAKE, PLAN, PLAN_CHECK, PLATEAU,
                    PROGRAMME_PLAN, REPLAN_TRIGGER, RETURN_ENTRY, REVIEW, TRIAL_LINE, UNCHECKED, UNIT, UNIT_END, UNIT_PLAN,
                    UNIT_PLAN_ATTR, WEEKDAYS, EntryStatus)
from .plan_check import CheckState
from .plan_due import PlanDue, plan_due
from .records import EvidenceRecord, SittingRecord
from .run_kind import RunKind
from .sitting_day import SITTINGS_PART, agreed_on
from .status import programme_status, status_span
from .step_at_work import ProgressState, progress, rests_now, step_exit, steps_at_work
from .still_to_tell import still_to_tell
from .value_words import quoted, value_words, whole_words
from .switches import TEXT

# Bounds (§5.3.4, §5.3.7 item 5), in characters except a type section's own (bytes, §5.3.4).
SUMMARY_MAX = 6000                  # the whole summary stays under this, `Views.line_state` aside
PROGRESS_MAX = 1000                 # one step's progress section
TRIGGERS_MAX = 600
RERUN_MAX = 400
TELL_MAX = 900
# The steps that write by the direction and the ids in force.
PLANNING = frozenset({GOALS, PLAN, PLAN_CHECK, UNIT_PLAN, UNIT_END, PLATEAU, REVIEW})
# The steps a plan run takes off the chat while it is under way.
MADE_AHEAD = frozenset({PLAN, PLAN_CHECK, UNIT_PLAN, REVIEW})
CHARACTERS, BYTES = "characters", "bytes"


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
    empty: Tuple[str, ...] = ()                         # the attributes of its `entries` items that hold nothing yet
    held: HeldRead = HeldRead()                         # what the held items of its checklist are counted over
    skill_names: Tuple[str, ...] = ()                   # the skill bodies visible in this generation
    skipped: int = 0
    recorded: Tuple[str, ...] = ()                      # what an earlier attempt of this turn recorded
    zone: str = "UTC"                                   # the client's, for a time of day
    check: Optional[CheckState] = None                  # the plan check in force, its findings and answers (P14)
    plan_ahead: Optional[PlanDue] = None                # what a run of the coach's own is making now (§5.4.8)
    plan_held: bool = False                             # that run is not under way yet: it waits for a sitting to be read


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


def _one(facts: Facts, attribute: str, field_name: str = "value") -> Optional[Any]:
    value = facts.value(attribute)
    return value.fields.get(field_name) if value is not None else None


def _own_text(inp: SummaryInput, step: str) -> str:
    """The skill that holds a step's own text, empty when it has none."""
    use = inp.descriptor.steps.use(step)
    return use.skill if use is not None and use.skill != COMMON_TEXT else ""


def _anchor_lines(inp: SummaryInput, steps: Tuple[str, ...]) -> List[AnchorShown]:
    shown: List[AnchorShown] = []
    for sitting in inp.open_sittings:
        box = next((b for b in inp.descriptor.boxes if b.id == sitting.box), None)
        if box is not None and box.held and box.texts:
            own = _own_text(inp, INTAKE) if sitting.line == TRIAL_LINE else ""      # the box's text runs a line of a plan
            if not own:
                shown.append(AnchorShown(f"box:{box.id}", box.texts[0], box.texts[0] in inp.skill_names))
            elif own not in {_own_text(inp, step) for step in steps}:
                shown.append(AnchorShown(f"box:{box.id}", own, own in inp.skill_names))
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


def _direction(inp: SummaryInput, uncut: bool) -> List[str]:
    value = inp.facts.value(DIRECTION)
    return [texts.direction_line(value_words(value, inp.descriptor, uncut))] if value is not None else []


def _open_triggers(inp: SummaryInput, uncut: bool) -> List[str]:
    """The open re-plan triggers, each text whole; their ids stand in the header, so a cut text leaves its id."""
    held = [v for v in inp.facts.values.get(REPLAN_TRIGGER, ()) if v.status == EntryStatus.OPEN.value]
    if not held:
        return []
    return [texts.open_triggers([v.key or "" for v in held]),
            *(f"- {v.key}: {whole_words(v.fields.get('text') or '', uncut)}" for v in held)]


def _reason_gone(inp: SummaryInput, text: str) -> List[str]:
    """What an open trigger may mean for the line that is ahead (`text`), said only while there are both."""
    held = any(v.status == EntryStatus.OPEN.value for v in inp.facts.values.get(REPLAN_TRIGGER, ()))
    return [text] if held and inp.unit_in_progress and inp.next_line is not None else []


def _after_sitting(inp: SummaryInput) -> Optional[str]:
    """The step that a run of its own does once the open sitting has ended (module docstring), or None."""
    due = plan_due(inp.facts, inp.descriptor) if inp.open_sittings else None
    return due.after_sitting if due is not None else None


def _still_to_tell(inp: SummaryInput, uncut: bool) -> List[str]:
    told = still_to_tell(inp.facts, inp.descriptor)
    lines = [texts.way_to_tell(told.way.envelope.on.isoformat())] if told.way is not None else []
    if told.unit is not None:
        lines.append(texts.unit_to_tell(str(told.unit.fields.get("id") or ""), told.unit.envelope.on.isoformat()))
    if told.change is not None:
        lines.append(texts.change_to_tell(told.change.envelope.on.isoformat(), _quoted(told.change.fields["changed"], uncut)))
    return [texts.STILL_TO_TELL, *lines] if lines else []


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
    items = progress(step, inp.descriptor, inp.facts, inp.epoch, inp.evidence, since, inp.empty, inp.held)
    row = _check_row(inp.check) if step == PLAN_CHECK else []
    if not items and not row:
        return []
    lines = [texts.progress_header(step, step == "intake"), *row]
    untold = [(item.name, item.words) for item in items if item.state is ProgressState.UNTOLD]
    lines += [texts.progress_untold(untold)] if untold else []
    counts = [item.words for item in items if item.state is ProgressState.COUNTED]
    lines += [texts.progress_counted(counts)] if counts else []
    said = {item.shown_by for item in items}                # evidence the line of its belief speaks of already
    for item in items:
        if item.name in said or item.state is ProgressState.COUNTED:       # the latter are said above, on one line
            continue
        if item.exit and item.name == "placed beliefs":
            lines.append(texts.progress_exit_beliefs(item.state is ProgressState.YES))
        elif item.exit:
            words = {ProgressState.YES: texts.YES, ProgressState.NO: texts.NO}.get(item.state, texts.NOT_COMPUTED)
            lines.append(texts.progress_exit_fact(item.name, words))
        elif item.state is ProgressState.UNTOLD:            # said above, all of them on one line
            continue
        elif item.state is ProgressState.DONE:
            words = value_words(item.value, inp.descriptor) if item.value is not None else item.detail
            lines.append(texts.progress_done(item.name, words))
        elif item.state is ProgressState.NOT_SHOWN:
            lines.append(texts.progress_not_shown(item.name))
        elif item.state is ProgressState.NONE_YET:
            lines.append(texts.progress_none_yet(item.name))
        elif item.state is ProgressState.NOT_COMPUTED:
            lines.append(texts.progress_exit_fact(item.name, texts.NOT_COMPUTED))
        else:
            lines.append(texts.progress_shown(item.name, item.shown_by) if item.shown_by else
                         texts.progress_open(item.name, texts.gathered(item.detail), item.words))
    return lines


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


def _in_check(facts: Facts) -> bool:
    """A plan in force that was never checked, or whose newer version waits for its check: a warning, said by the ids."""
    return any(value.fields.get("under_check") or value.fields.get(UNCHECKED)
               for name in (PROGRAMME_PLAN, UNIT_PLAN_ATTR) if (value := facts.value(name)) is not None)


def _policies(switches: Any) -> List[str]:
    rows = [f"- `{f.metadata['id']}`: {getattr(switches, f.name)}" for f in dataclass_fields(switches)
            if f.metadata.get("reader") == TEXT]
    return [texts.POLICIES, *rows] if rows else []


def _status(inp: SummaryInput) -> str:
    return programme_status(inp.facts.spans, inp.facts.day).value


def _today(inp: SummaryInput, agreed: str = "") -> str:
    day = inp.facts.day
    keys = [s.envelope.id for s in inp.facts.sittings if s.performed_on == day]
    return texts.today_line(day.isoformat(), WEEKDAYS[day.weekday()], _status(inp), ", ".join(keys) or texts.NONE, agreed)


def _agreed(facts: Facts) -> str:
    """Whether today is an agreed day; nothing of it while no weekdays are agreed, or in a pause or after an end."""
    if facts.value(AVAILABILITY, SITTINGS_PART) is None or status_span(facts.spans, facts.day) is not None:
        return ""
    return texts.AGREED_DAY if agreed_on(facts, facts.day) else texts.NO_AGREED_DAY


@dataclass(frozen=True)
class _Block:
    """One section of the summary: its lines and, for a section that may be cut, its id, budget and unit."""

    lines: Tuple[str, ...]
    id: str = ""
    budget: int = 0
    unit: str = CHARACTERS
    row: Optional[strands.Strand] = None                # the strand whose one line is cut at its pieces
    adds_room: bool = False                             # the summary's bound grows by its size

    @property
    def size(self) -> int:
        return len("\n".join(self.lines)) + 1 if self.lines else 0


def _note(block: _Block, limit: int) -> str:
    return texts.section_cut(block.id, limit, block.unit)


def _cut(block: _Block, limit: int) -> List[str]:
    """`block` cut to `limit` characters (bytes for a type section), its newline included: the lines that fit, then
    the one cut line; a type section's text, or a first line longer than the limit, is cut inside the line; a line
    made of pieces keeps those that fit, each whole. The cut line alone when nothing else fits (`_fit` reserves room for
    it)."""
    note = _note(block, limit)
    left = limit - len(note.encode("utf-8")) - 2
    weights = [len(line.encode("utf-8")) if block.unit == BYTES else len(line) for line in block.lines]
    n = 0
    while n < len(weights) and weights[n] + 1 <= left:      # a cut block never fits whole: line n is reached
        left -= weights[n] + 1
        n += 1
    kept = list(block.lines[:n])
    if block.row is not None:
        opening, joiner = block.row.opening, block.row.joiner
        whole: List[str] = []
        for part in block.row.pieces:
            if len(opening + joiner.join([*whole, part])) + 1 <= left:
                whole.append(part)
        kept = [opening + joiner.join(whole)] if whole else []
    elif block.unit == BYTES or not kept:
        piece = block.lines[n].encode("utf-8")[:max(left, 0)].decode("utf-8", "ignore").rstrip()
        if piece:
            kept.append(piece)
    return [*kept, note]


def _type_blocks(inp: SummaryInput, kind: RunKind, uncut: bool,
                 sections: Optional[Iterable[SummarySection]] = None) -> List[_Block]:
    blocks = []
    rests = rests_now(inp.descriptor, inp.facts).sections
    for section in inp.descriptor.views.sections if sections is None else sections:
        if section.id in rests:
            continue
        render = section.whole if uncut and section.whole is not None else section.render
        text = render(inp.facts, kind.value).strip()
        if text:
            blocks.append(_Block((text,)) if section.kept else
                          _Block((text,), section.id, min(section.budget, SUMMARY_MAX), BYTES))
    return blocks


def _always(inp: SummaryInput, kind: RunKind, uncut: bool) -> List[_Block]:
    """The type's sections for a run that shows no other of them (`SummarySection.always`)."""
    return _type_blocks(inp, kind, uncut, (s for s in inp.descriptor.views.sections if s.always))


def _blocks(shown: Iterable[strands.Strand]) -> List[_Block]:
    return [_Block(s.lines, s.id, s.budget, row=s if s.pieces else None, adds_room=s.adds_room) for s in shown]


def _strand_blocks(inp: SummaryInput, text: Tuple[str, ...], uncut: bool, kind: RunKind = RunKind.CHAT,
                   opens: bool = False) -> List[_Block]:
    """How the programme goes (`strands.py`): whole with no sitting open, else what touches the open one. A type's
    section stands among the kernel's strands and takes the place of none. `text`: where the text of a sitting is; `opens`: whether
    one may be opened now."""
    chat = kind in (RunKind.CHAT, RunKind.PLANNING)
    facts, d, next_line = inp.facts, inp.descriptor, inp.next_line[0] if inp.next_line is not None else None
    if inp.open_sittings:
        return [*_blocks(strands.sitting(d, facts, inp.open_sittings[-1], next_line, uncut, inp.zone, chat)),
                *_type_blocks(inp, kind, uncut, (s for s in d.views.sections if s.inside)),
                *_blocks(strands.how(facts, uncut))]
    return [*_blocks(strands.programme(d, facts, inp.next_line, inp.unit_in_progress, text, uncut, chat, opens)),
            *_blocks(strands.points(d, facts, next_line, uncut)),
            *_blocks(strands.last_sittings(d, facts, uncut, ids=chat)),
            *_type_blocks(inp, kind, uncut, (s for s in d.views.sections if s.outside)),
            *_blocks(strands.life(facts, uncut)), *_blocks(strands.how(facts, uncut)),
            *(_blocks(strands.asked_for(facts, uncut)) if chat else ())]


def _weight(block: _Block) -> int:
    text = "\n".join(block.lines)
    return len(text.encode("utf-8")) if block.unit == BYTES else len(text)


def _fit(blocks: List[_Block], uncut: bool) -> Tuple[List[str], List[str]]:
    """The summary's lines from its blocks (module docstring, "Bounds"). Fixed blocks whole. The room left under
    `SUMMARY_MAX`, which grows by the blocks that add room, first reserves every other block's cut line, so a cut section can always say so; then each such
    block, in order, is whole when it fits its own budget and the room, else cut to the smaller of the two."""
    if uncut:
        return [line for b in blocks for line in b.lines], []
    reserve = {i: len(_note(b, b.budget)) + 1 for i, b in enumerate(blocks) if b.id}
    added = min(sum(b.size for b in blocks if b.adds_room), LINE_STATE_MAX)
    room = SUMMARY_MAX + added - 1 - sum(b.size for b in blocks if not b.id) - sum(reserve.values())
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


def render_summary(inp: SummaryInput, kind: RunKind, uncut: bool = False, line_state: bool = True) -> Summary:
    """The summary of one run (module docstring); `uncut` is `client/now.md`'s form (no anchor lines, nothing cut);
    `line_state` False: without how the next line's things stand, for a reader that plans no sitting and whose read left it out."""
    facts = inp.facts
    if kind is RunKind.REMINDER:
        head = [texts.SUMMARY_HEADER, texts.STATUS_LINE.format(status=_status(inp))]
        what = inp.next_line[1].get("what") if inp.next_line else None
        if what:
            head.append(f"{texts.NEXT_LINE} {_quoted(what, uncut)}")       # capped (§5.3.4); only chat's is whole
        lines, cut = _fit([_Block(tuple(head)), *_always(inp, kind, uncut), *_blocks(strands.wishes(facts, uncut))], uncut)
        return Summary("\n".join(lines), (), tuple(cut))
    if kind is RunKind.CALL_REVIEW:
        lines, cut = _fit([_Block((texts.SUMMARY_HEADER, _today(inp))),
                           *_blocks(strands.reviewed(inp.descriptor, facts, uncut, inp.zone)), *_type_blocks(inp, kind, uncut),
                           *_blocks(strands.wishes(facts, uncut))], uncut)
        return Summary("\n".join(lines), (), tuple(cut))
    if kind is RunKind.DAY_MESSAGE:
        today = _Block((_today(inp, _agreed(facts)),))
        gone = _reason_gone(inp, texts.REASON_GONE_DAY)
        moved = [_Block(tuple(_open_triggers(inp, uncut)), "open re-plan triggers", TRIGGERS_MAX), _Block(tuple(gone))] if gone else []
        if facts.day_message is not None and facts.day_message.small:
            shown = [*_blocks(strands.life(facts, uncut, ahead_only=True)), *_blocks(strands.wishes(facts, uncut))]
            lines, cut = _fit([_Block((texts.SUMMARY_HEADER,)), *moved, *_always(inp, kind, uncut), *shown, today], uncut)
            return Summary("\n".join(lines), (), tuple(cut))
        left = [texts.NO_NEXT_LINE] if inp.unit_in_progress and inp.next_line is None else []
        lines, cut = _fit([_Block((texts.SUMMARY_HEADER, *left)), *moved, *_strand_blocks(inp, (), uncut, kind), today], uncut)
        return Summary("\n".join(lines), (), tuple(cut))
    bound = _one(facts, BOUND_FOR)
    span = status_span(facts.spans, facts.day)          # while one covers the day, no step is at work: they wait
    steps = () if span is not None else steps_at_work(facts.anchors, facts.latest_evidence.values(),
                                                      str(bound) if bound else None, inp.descriptor)
    later = _after_sitting(inp) if inp.plan_ahead is None and kind is RunKind.CHAT else None
    if inp.plan_ahead is not None:
        steps = tuple(s for s in steps if s not in MADE_AHEAD)
    elif later is not None:
        steps = tuple(s for s in steps if s != later)
    anchors = [] if uncut else _anchor_lines(inp, steps)
    first = [texts.sitting_anchor_line(a.name.removeprefix("box:"), a.skill, a.shown) if a.name.startswith("box:")
             else texts.anchor_line(a.name, a.skill, a.shown) for a in anchors]
    if span is not None and not uncut:
        first.append(_steps_wait(inp, span, _status(inp), facts.day))
    if later is not None and not uncut:
        first.append(texts.PLAN_AFTER_SITTING)
    lines_stand = inp.unit_in_progress and inp.next_line is not None        # lines to go on with, or to be redrawn
    lines_wait = inp.plan_ahead is not None and not (lines_stand and (inp.open_sittings or not inp.plan_ahead.lines_move))
    if inp.plan_ahead is not None:
        first.append(texts.PLAN_HELD if inp.plan_held else texts.PLAN_AHEAD_IN_UNIT if not lines_wait else
                     texts.PLAN_AHEAD_LINES_MOVE if lines_stand else texts.PLAN_AHEAD)
    blocks: List[_Block] = [_Block(tuple(first)), _Block((texts.SUMMARY_HEADER,))]
    if inp.recorded:
        blocks.append(_Block((texts.rerun_note(inp.recorded),), "re-run note", RERUN_MAX))
    failed = _check_failed(inp)
    head = [failed] if failed else []
    if inp.unit_in_progress and inp.next_line is None:
        head += [texts.NO_NEXT_LINE] if span is not None else [texts.NO_NEXT_LINE, _unit_end(inp, uncut)]
    blocks.append(_Block(tuple(head)))
    for step in steps:
        blocks.append(_Block(tuple(_progress_lines(inp, step)), f"progress of {step}", PROGRESS_MAX))
    blocks.append(_Block(tuple(_open_triggers(inp, uncut)), "open re-plan triggers", TRIGGERS_MAX))
    if kind is RunKind.CHAT and span is None and inp.plan_ahead is None and not inp.open_sittings:
        blocks.append(_Block(tuple(_still_to_tell(inp, uncut)), "still to tell", TELL_MAX))
    # Where the text of a sitting is: in a pause none opens, and a page knows nothing of the conversation.
    may_open = span is None and kind is RunKind.CHAT and not lines_wait
    opens = may_open and not uncut
    if opens and not inp.open_sittings:
        blocks.append(_Block(tuple(_reason_gone(inp, texts.REASON_GONE))))
    blocks.extend(_strand_blocks(inp, tuple(_sitting_text(inp)) if opens else (), uncut, kind, may_open and line_state))
    planning = bool(PLANNING & set(steps))
    tail = [*(_direction(inp, uncut) if planning else ()), _today(inp, _agreed(facts)),
            *(_ids(inp) if planning or _in_check(facts) else ()), *_policies(inp.switches)]
    if inp.skipped:
        tail.append(texts.skipped_line(inp.skipped))
    blocks.append(_Block(tuple(tail)))
    lines, cut = _fit([b for b in blocks if b.lines], uncut)
    return Summary("\n".join(lines), tuple(anchors), tuple(cut), steps)
