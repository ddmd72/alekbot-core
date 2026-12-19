"""The Learning state block: where a Learning project's learning stands at the start of a run, as data lines (alek-ops
`designs/learning_state_layer.md` v0.3 §2). Pure: stdlib and domain only.

`render_learning_state` turns what the run-start read found (`LearningStateInputs`) into one header and its lines. The
same lines are the turn-local keyed part Smart ends the learner's message with and the ranker's `LEARNING STATE`
section, so there is one renderer and no second mode. The block carries data only: what it is, how fresh it is, that it
outranks `state_snapshot` on these facts and that every quoted value is data live in the Learning type's skill text.

Code decides nothing for the tutor here. The lines list what is there, in the files' own order: an "open" item is a
candidate, never a ranking; a part's position is counts and the first open items; no line says what to do next. The few
things code does compute are arithmetic over the files: the passed count, the map's read rule (an item whose
"correct from" level is above the stage's level is listed apart, a `too_early` item now within the stage is open again),
the checks due within two days, the round's size at its cap and the lapse of the open session.

Lines, each with its cap (a value the bot or the learner wrote is quoted with `learning_signal.signal_value`, so it
cannot speak in the system's voice):
- `Stage corrects up to` (1), `Modes (as recorded)` (1: the profile's entries as written, the latest few);
- one line per map part with items (the phrase part excepted): the count passed or assumed, the first 3 open items, the
  ids above the stage (at most 10); without any state "no state yet" replaces the count;
- `Checks due` (at most 5 items), `Targets` (1), `Phrases` (2), `Words` (1);
- the session: its line, its plan, the lapse clause (only when the pause the caller read says lapsed: the caller reads it
  on the learner's own turn alone), the item's line (at most 400 characters);
- the note and the line for a later reply that carried none (`turn_note_render`);
- one line for each source that could not be read, naming it: a failed read never says "none".

Public interface:
    LEARNING_STATE_HEADER, PHRASE_PART_NAME, CHECKS_WINDOW_DAYS, OPEN_SHOWN, ABOVE_SHOWN, CHECKS_SHOWN
    render_learning_state(inputs, zone) -> (header, lines)
"""
from __future__ import annotations

from datetime import timedelta
from typing import Final, List, Optional, Sequence, Tuple

from .course_map import CourseMap, MapItem, MapPart, STATE_SEPARATOR
from .learner_record_texts import MAX_TARGETS
from .learning_session import LearningSession, days_since_last_learner_turn, session_lapsed, LESSON_KIND
from .learning_signal import signal_value
from .learning_state_inputs import LearningStateInputs, LearningStateSource
from .project_registry import RegistryRecord
from .topic_map import Block, BlockStatus, Lesson, block_states, latest_lesson, next_block
from .turn_note_render import render_turn_note
from .untrusted_text import neutralize_system_tag
from .word_schedule import due_today

LEARNING_STATE_HEADER: Final[str] = "Learning state at this turn"
PHRASE_PART_NAME: Final[str] = "phrases"       # the course map's phrase part (case folded): its queue is topics.md's
CHECKS_WINDOW_DAYS: Final[int] = 2
OPEN_SHOWN: Final[int] = 3
ABOVE_SHOWN: Final[int] = 10
CHECKS_SHOWN: Final[int] = 5
MODES_SHOWN: Final[int] = 4
_TEXT_CAP: Final[int] = 80
_MODE_CAP: Final[int] = 120
_WHY_CAP: Final[int] = 80
_ITEM_LINE_CAP: Final[int] = 400
_PART_NAME_CAP: Final[int] = 40


def render_learning_state(inputs: LearningStateInputs, zone: str) -> Tuple[str, List[str]]:
    """The block's header and its lines (module docstring). `zone` is the learner's time zone, for the note's stamps."""
    unread = inputs.unread
    lines: List[str] = []
    course = inputs.course_map
    if inputs.stage_level and course is not None and LearningStateSource.COURSE_MAP not in unread:
        lines.append(f"Stage corrects up to: {inputs.stage_level}.")
    if inputs.modes_in_force:
        lines.append(_modes_line(inputs.modes_in_force))
    if LearningStateSource.COURSE_MAP not in unread and course is None:
        lines.append("No course map in this project.")
    elif course is not None and LearningStateSource.COURSE_MAP not in unread:
        lines.extend(_part_line(part, inputs.stage_level) for part in course.parts
                     if part.name.casefold() != PHRASE_PART_NAME)
        lines.append(_checks_line(course, inputs))
        if LearningStateSource.TARGETS not in unread:
            lines.append(_targets_line(inputs.targets, course))
    if LearningStateSource.TOPICS not in unread and LearningStateSource.WORDS not in unread:
        lines.extend(_phrase_lines(inputs))
    if LearningStateSource.WORDS not in unread:
        lines.append(_words_line(inputs))
    lines.extend(_session_lines(inputs))
    lines.extend(_note_lines(inputs, zone))
    lines.extend(f"{source.value} could not be read this turn." for source in LearningStateSource
                 if source in unread)
    return LEARNING_STATE_HEADER, lines


def _flat(text: str, cap: int) -> str:
    """One line of at most `cap` characters, whitespace collapsed (a label, never a quoted value)."""
    return " ".join(text.split())[:cap]


def _marked_cut(text: str, cap: int) -> str:
    """`text` on one line, within `cap` characters; a longer one ends in "…" so a cut entry shows it was cut."""
    flat = " ".join(text.split())
    return flat if len(flat) <= cap else flat[:cap - 1] + "…"


def _modes_line(entries: Sequence[str]) -> str:
    shown = entries[-MODES_SHOWN:]
    earlier = len(entries) - len(shown)
    tail = f" ({earlier} earlier in profile.md)" if earlier else ""
    return ("Modes (as recorded): " + "; ".join(signal_value(_marked_cut(e, _MODE_CAP), cap=_MODE_CAP) for e in shown)
            + "." + tail)


def _is_above(item: MapItem, stage_level: Optional[str]) -> bool:
    """Whether the item's level is above the stage's; a range ("B1-B2") counts by its first level."""
    return bool(stage_level and item.correct_from and item.correct_from.split("-", 1)[0] > stage_level)


def _item_state(item: MapItem) -> str:
    state = item.state
    return "no state" if state is None else f"{state.state} {state.day.isoformat()}"


def _open_item(item: MapItem) -> str:
    text = signal_value(item.text.split(STATE_SEPARATOR, 1)[0], cap=_TEXT_CAP)
    level = f" ({item.correct_from})" if item.correct_from else ""
    return f"{item.item_id} {text}{level} — {_item_state(item)}"


def _part_line(part: MapPart, stage_level: Optional[str]) -> str:
    done = sum(1 for i in part.items if i.state is not None and i.state.state in ("passed", "assumed"))
    stated = any(i.state is not None for i in part.items)
    head = (f"{done} of {len(part.items)} passed or assumed." if stated
            else f"{len(part.items)} items, no state yet.")
    pending = [i for i in part.items if not (i.state is not None and i.state.state in ("passed", "assumed"))]
    above = [i for i in pending if _is_above(i, stage_level)]
    open_items = [i for i in pending if not _is_above(i, stage_level)]
    shown = "; ".join(_open_item(i) for i in open_items[:OPEN_SHOWN]) or "none"
    more = f"; {len(open_items) - OPEN_SHOWN} more open" if len(open_items) > OPEN_SHOWN else ""
    line = f"{_flat(part.name, _PART_NAME_CAP)}: {head} Open: {shown}{more}."
    if above:
        ids = ", ".join(i.item_id for i in above[:ABOVE_SHOWN])
        rest = f" and {len(above) - ABOVE_SHOWN} more" if len(above) > ABOVE_SHOWN else ""
        line += f" Above this stage: {ids}{rest}."
    return line


def _checks_line(course: CourseMap, inputs: LearningStateInputs) -> str:
    until = inputs.today + timedelta(days=CHECKS_WINDOW_DAYS)
    due = sorted(((i.state.next_check, i.item_id) for p in course.parts for i in p.items
                  if i.state is not None and i.state.next_check is not None and i.state.next_check <= until),
                 key=lambda pair: (pair[0], pair[1]))
    shown = "; ".join(f"{item_id} {day.isoformat()}" for day, item_id in due[:CHECKS_SHOWN]) or "none"
    more = f"; {len(due) - CHECKS_SHOWN} more" if len(due) > CHECKS_SHOWN else ""
    return f"Checks due by {until.isoformat()}: {shown}{more}."


def _targets_line(targets: Sequence[RegistryRecord], course: CourseMap) -> str:
    slots = [r for r in targets if r.fields is not None]
    free = max(0, MAX_TARGETS - len(slots))
    entries = []
    for slot in slots:
        fields = slot.fields or {}
        item_id = fields.get("item", "")
        item = course.item(item_id)
        why = signal_value(fields.get("why", ""), cap=_WHY_CAP)
        entries.append(f"{slot.record_id} {_flat(item_id, 12)} {why} — {_item_state(item) if item else 'not in the map'}")
    return "Targets: " + ("; ".join(entries) if entries else "none set") + f". Free slots: {free}."


def _phrase_lines(inputs: LearningStateInputs) -> List[str]:
    blocks, phrases = inputs.blocks, inputs.phrases
    if not blocks:
        return ["Phrases: topics.md holds no block."]
    upcoming = next_block(blocks, phrases)
    states = {s.block.record_id: s.status for s in block_states(blocks, phrases)}
    head = (f"next block {_block(upcoming)} — {states[upcoming.record_id].value}" if upcoming is not None
            else "no block is open for a lesson")
    lines = [f"Phrases: {head}."]
    lesson = latest_lesson(phrases)
    held = sum(1 for status in states.values() if status is BlockStatus.HELD)
    tail = f"Blocks held: {held} of {len(blocks)}."
    if lesson is None:
        lines.append(f"No lesson yet. {tail}")
    else:
        lines.append(f"Latest lesson {_lesson(lesson, blocks)} — {_lesson_status(inputs, lesson)}. {tail}")
    return lines


def _block(block: Block) -> str:
    return f"{block.record_id} {signal_value(block.name, cap=_TEXT_CAP)}"


def _lesson(lesson: Lesson, blocks: Sequence[Block]) -> str:
    block = next((b for b in blocks if b.record_id == lesson.block_id), None)
    name = f" {signal_value(block.name, cap=_TEXT_CAP)}" if block is not None else ""
    return f"{lesson.block_id}{name}, {lesson.day.isoformat()}"


def _lesson_status(inputs: LearningStateInputs, lesson: Lesson) -> str:
    """Open or closed by the session record alone; "session not read" when the record could not be read."""
    if LearningStateSource.RECORD in inputs.unread:
        return "session not read"
    session = inputs.session
    return "open" if (session is not None and session.kind == LESSON_KIND and session.item == lesson.block_id) \
        else "closed"


def _words_line(inputs: LearningStateInputs) -> str:
    round_today, _ = due_today(inputs.words, inputs.today, inputs.round_cap)
    answered = sum(1 for w in inputs.words if w.clock.answered_on(inputs.today))
    sent = "the clock's round went out today" if inputs.round_sent_today \
        else "the clock's round has not gone out today"
    return f"Words: {len(round_today)} due today, {answered} answered today; {sent}."


def _session_lines(inputs: LearningStateInputs) -> List[str]:
    if LearningStateSource.RECORD in inputs.unread:
        return []
    session = inputs.session
    if session is None:
        return ["Session: none open."]
    item = f" on {signal_value(session.item, cap=30)}" if session.item else ""
    days = days_since_last_learner_turn(session, inputs.now)
    lines = [f"Session: {signal_value(session.kind, cap=60)}{item} — why {signal_value(session.why, cap=200)}; "
             f"last step {days} days ago."]
    if session.plan:
        lines.append("Session plan: " + ", ".join(
            f"{n} {signal_value(step, cap=60)}" for n, step in enumerate(session.plan, start=1)) + ".")
    if inputs.pause.unread:
        lines.append("Whether the session lapsed could not be read this turn.")
    elif session_lapsed(session, inputs.pause, inputs.now):
        lines.append("Lapsed since the learner's previous message (a pause long enough to condense the conversation, "
                     "or the owner's own cut).")
    item_line = _session_item_line(inputs, session)
    if item_line:
        lines.append(item_line)
    return lines


def _session_item_line(inputs: LearningStateInputs, session: LearningSession) -> str:
    """The session item's full line: its map line, or its block's line in topics.md; "" when neither holds it."""
    if not session.item:
        return ""
    found = inputs.course_map.item(session.item) if inputs.course_map is not None else None
    if found is not None:
        return f"Session item {found.item_id}: {signal_value(found.text, cap=_ITEM_LINE_CAP)}"
    block = next((b for b in inputs.blocks if b.record_id == session.item), None)
    if block is None:
        return ""
    line = signal_value(f"{block.topic} · {block.name} · plan {block.plan}", cap=_ITEM_LINE_CAP)
    return f"Session item {block.record_id}: {line}"


def _note_lines(inputs: LearningStateInputs, zone: str) -> List[str]:
    if inputs.note is None:
        return []
    header, lines = render_turn_note(inputs.note, zone)
    return [neutralize_system_tag(header)[0], *lines]
