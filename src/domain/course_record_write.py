"""`learner_record`'s writes and read that rest on a Learning project's course map (alek-ops `designs/learning_cycle_plan.md` §1
invariant 1: a target, or a state, names an item of the map). Pure: stdlib and domain; the workspace service reads
`course_map.md` and writes what these return.

- `item_state`: the model's judgement of one item (passed, another_round, too_early, assumed), its reason and, when it
  gives one, the day of the item's next check; code writes it as a dated line under the item (`course_map.with_item_state`)
  and keeps the earlier lines. The same line given again on the same day writes nothing.
- a target (`targets.md`, role targets): code checks the item names an item of the map (kept in the map's own
  spelling), that a new slot leaves at most `MAX_TARGETS` slots, and that no other slot holds the same item.
Both are refused in a project with no map. A refusal is a `Tool error:` the model can act on
(`learner_record_texts.course_refused`); nothing is written.

The same invariant holds for a write the workspace tool makes to the targets registry (`targets_write_problems`, used
by `WorkspaceService` on the registry the guard names): a slot line the write brings must name an item of the map in
its own spelling, and the write must not leave more than `MAX_TARGETS` slots. `course` is the read: the map's parts,
each item with its latest state, and the target slots (`course_result`); it writes nothing.

Public interface:
    CourseRefusal
    write_item_state(map_text, args, today) -> RecordOutcome
    checked_target(fields, op, own_id, records, map_text) -> Dict[str, str]     raises CourseRefusal
    targets_write_problems(old_text, new_text, ledger, map_text) -> List[str]
    course_result(map_text, targets, targets_text) -> str
"""
from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Sequence

from . import learner_record_texts as texts
from .course_map import STATE_SEPARATOR, CourseMapError, ITEM_STATES, item_id_of, parse_course_map, with_item_state
from .project_catalogue_write import KIND_PARAM, OP_PARAM, RecordOutcome, clean_value
from .project_registry import RegistryRecord, read_registry
from .project_template import TARGET_ITEM_FIELD, LedgerFile

_ITEM_STATE_PARAMS = frozenset({OP_PARAM, KIND_PARAM, texts.ITEM_PARAM, texts.STATE_PARAM, texts.REASON_PARAM,
                                texts.NEXT_CHECK_PARAM})


class CourseRefusal(ValueError):
    """A state or a target the map does not allow; carries the reason."""


def _given(value: Any) -> bool:
    return value is not None and value is not False and str(value).strip() != ""


def _map_item(map_text: Optional[str], value: str) -> str:
    """The map's own spelling of the item `value` names; CourseRefusal when there is no map, it does not read, or it
    holds no such item."""
    if not map_text or not map_text.strip():
        raise CourseRefusal(texts.REASON_NO_MAP)
    try:
        course_map = parse_course_map(map_text)
    except CourseMapError:
        raise CourseRefusal(texts.REASON_MAP_UNREADABLE) from None
    if not value:
        raise CourseRefusal(texts.REASON_ITEM_MISSING)
    item_id = item_id_of(value, course_map)
    if item_id is None:
        raise CourseRefusal(texts.reason_not_map_item(value))
    return item_id


def _next_check(args: Mapping[str, Any], today: date) -> Optional[date]:
    if not _given(args.get(texts.NEXT_CHECK_PARAM)):
        return None
    try:
        day = date.fromisoformat(clean_value(args[texts.NEXT_CHECK_PARAM]))
    except ValueError:
        raise CourseRefusal(texts.REASON_NEXT_CHECK_INVALID) from None
    if day <= today:
        raise CourseRefusal(texts.REASON_NEXT_CHECK_INVALID)
    return day


def write_item_state(map_text: Optional[str], args: Mapping[str, Any], today: date) -> RecordOutcome:
    """One `item_state` call on the project's `course_map.md` (`map_text`, None or empty when the project has none).
    `written` with the new text when a line was written; `written` with the text unchanged and a note when the same line
    is already today's; not `written` with a `Tool error:` otherwise. Never raises for the model's input."""
    text = map_text or ""
    try:
        extra = sorted(name for name, value in args.items() if name not in _ITEM_STATE_PARAMS and _given(value))
        if extra or _given(args.get(KIND_PARAM)):
            raise CourseRefusal(texts.REASON_ITEM_STATE_ALONE)
        item_id = _map_item(map_text, clean_value(args.get(texts.ITEM_PARAM) or ""))
        state = clean_value(args.get(texts.STATE_PARAM) or "").lower()
        if state not in ITEM_STATES:
            raise CourseRefusal(texts.REASON_STATE)
        reason = clean_value(args.get(texts.REASON_PARAM) or "")
        if not reason:
            raise CourseRefusal(texts.REASON_REASON_MISSING)
        if len(reason) > texts.MAX_MEASURE_CHARS:
            raise CourseRefusal(texts.REASON_REASON_TOO_LONG)
        next_check = _next_check(args, today)
        try:
            new_text = with_item_state(text, item_id, state, reason, next_check, today)
        except ValueError:
            raise CourseRefusal(texts.REASON_REASON_MISSING) from None
    except CourseRefusal as refusal:
        return RecordOutcome(text=text, message=texts.course_refused(str(refusal)))
    if new_text == text:
        return RecordOutcome(text=text, message=texts.ITEM_STATE_UNCHANGED, written=True, record_id=item_id)
    item = parse_course_map(new_text).item(item_id)
    last = item.states[-1] if item is not None and item.states else None
    line = (f"{last.day.isoformat()} · {last.state} · {last.reason}"
            + (f" · next check {last.next_check.isoformat()}" if last.next_check else "")) if last else ""
    return RecordOutcome(text=new_text, message=texts.item_state_written(item_id, state, line), written=True,
                         record_id=item_id, line=line)


def checked_target(fields: Mapping[str, str], op: str, own_id: str, records: Sequence[RegistryRecord],
                   map_text: Optional[str]) -> Dict[str, str]:
    """A target's fields with its item in the map's own spelling; CourseRefusal when the project has no map, the item is
    not one of the map's, an add finds every slot taken, or another slot holds the item. `own_id`: the slot an update
    names ("" for an add)."""
    out = dict(fields)
    given = out.get(TARGET_ITEM_FIELD, "")
    if op == texts.OP_ADD or given or not map_text:
        out[TARGET_ITEM_FIELD] = _map_item(map_text, given)
    slots = [r for r in records if r.fields is not None]
    if op == texts.OP_ADD and len(slots) >= texts.MAX_TARGETS:
        raise CourseRefusal(texts.reason_targets_full(
            [(r.record_id, (r.fields or {}).get(TARGET_ITEM_FIELD, "")) for r in slots]))
    item_id = out.get(TARGET_ITEM_FIELD, "")
    for record in slots:
        if item_id and record.record_id != own_id and (record.fields or {}).get(TARGET_ITEM_FIELD) == item_id:
            raise CourseRefusal(texts.reason_target_held(record.record_id, item_id))
    return out



def _slots(text: str, ledger: LedgerFile) -> List[RegistryRecord]:
    return [r for r in read_registry(text, ledger) if r.fields is not None]


def targets_write_problems(old_text: str, new_text: str, ledger: LedgerFile, map_text: Optional[str]) -> List[str]:
    """What a workspace write that turns the targets registry `old_text` into `new_text` breaks of invariant 1, one
    message per problem; [] when nothing. A slot line `old_text` already holds is not judged again (as
    `check_written_lines`): a new or changed line must name an item of the map in the map's own spelling, and the write
    may not raise the slots past `MAX_TARGETS`. A line that does not parse is `check_written_lines`' to report."""
    problems: List[str] = []
    new_slots = _slots(new_text, ledger)
    old_count = len(_slots(old_text, ledger))
    if len(new_slots) > texts.MAX_TARGETS and len(new_slots) > old_count:
        problems.append(texts.reason_targets_over_cap(len(new_slots)))
    before = {line.strip() for line in old_text.split("\n")}
    for slot in new_slots:
        line = slot.line.strip()
        if line in before:
            continue
        value = (slot.fields or {}).get(TARGET_ITEM_FIELD, "")
        try:
            item_id = _map_item(map_text, value)
        except CourseRefusal as refusal:
            problems.append(texts.reason_target_line(line, str(refusal)))
            continue
        if item_id != value:
            problems.append(texts.reason_target_line(line, texts.reason_target_spelling(value, item_id)))
    return problems


def course_result(map_text: Optional[str], targets: Optional[LedgerFile], targets_text: str,
                  stage_level: Optional[str] = None) -> str:
    """`course`: each part of the map with its items in the map's order, each with its name (its line up to the first
    ' · ') and its latest state, then the target slots' lines (none when `targets` is None); a line gives the level the project's
    stage corrects up to when `stage_level` is known. A project with no map, or a
    map that no longer reads, gets a note saying so."""
    if not map_text or not map_text.strip():
        return texts.NO_COURSE_MAP
    try:
        course_map = parse_course_map(map_text)
    except CourseMapError:
        return texts.COURSE_MAP_UNREADABLE
    parts = []
    for part in course_map.parts:
        lines = []
        for item in part.items:
            state = item.state
            shown = ((state.day.isoformat(), state.state, state.reason,
                      state.next_check.isoformat() if state.next_check else None) if state is not None else None)
            lines.append(texts.course_item_line(item.item_id, item.text.split(STATE_SEPARATOR, 1)[0].strip(), shown))
        parts.append((part.name, lines))
    slots = [r.line.strip() for r in _slots(targets_text, targets)] if targets is not None else None
    return texts.course_text(parts, slots, stage_level)
