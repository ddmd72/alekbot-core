"""A Learning project's record tool, `learner_record`, builds its registry lines in code (alek-ops
`designs/learning_type_build_plan.md` §2.4; the pattern of `project_catalogue_write`). Pure: stdlib and domain; the
workspace service reads and writes the files.

The model says what it observed; code writes the line:
- `word`: add gives the word, its meaning and its use, and code starts its clock (`word_schedule.new_word`: added and
  due today, not yet passed); update changes those fields by id, and with `result` records the learner's first answer
  of the day, from which code computes the word's next state at once (`word_schedule.apply_result`). A second result of
  the same word on the same day is refused with a `Tool note:`: "one first answer per contact" is held by code, not by
  the prompt. An add of a word the file already holds (case and spaces ignored) writes nothing and returns that record;
- `journal`: add only (the journal is append-only), dated today by code; an entry identical, whitespace aside, to one
  already written on the same day is refused (a turn repaired after a refused sibling may send its records again);
- `profile`: one record; add and update both write it (code creates it when the file holds none). Its `modes` (the
  method's modes in force, § 5 "active modes") is dated by code like a word's `measure`: each value given is kept as a
  dated entry after the earlier ones, so the field is the modes' history and no entry is rewritten.
- `block`: one line of topics.md, a block of a topic (its topic, its name, its plan; an add without a plan is open); an
  add of a block whose topic and name the file already holds (case and spaces ignored) is refused. A word's `block`
  must name a block of topics.md (code keeps its canonical id). A lesson is the phrases of one block added on one day
  (`topic_map`): an add of a fourth such phrase is refused unless the item says the learner asked for more
  (`asked_for_more`, a word add only). A word's `origin` is code's, set on the add from the run that adds it
  (`word_origin_for`): a word the voice tutor's call review adds is a call's, any other a lesson's; a call's word is
  never capped and never joins a lesson.
- `target`: one of the learner's target slots in targets.md (at most three), each naming an item of the project's course
  map; the map checks are `course_record_write.checked_target`, refused with a `Tool error:`. `item_state` is not a
  registry write: `course_record_write.write_item_state` writes it into course_map.md;
- the measures on a problem word (`park`, `drop`, `reset`; method P5): each names the word by id and the `measure` taken
  with the signal that called for it, and code does the schedule part (`word_schedule.park` / `drop` / `reset`): the
  model gives only the day a park ends (`until`), never a step or a due. Every `measure` the model gives, on these or on
  a plain add or update, is kept by code as a dated entry after the earlier ones, so the next signal shows what was tried.
The model never gives a code field: the tool takes no such parameter. `due_today` reads the words and lists the round
code composes now (`word_schedule.due_today`); `topic_map` reads the blocks and the words and shows each block's status
and the latest lesson as code computes them now (`topic_map`); neither writes anything. `send_sheet` renders a phrase
sheet from words.md (`phrase_sheet`, scope lesson, block, topic or ids), which the caller attaches to the reply; a lesson's
sheet also gets the lesson's journal row (`lesson_row`, about lesson), written by code and never by the model (a row
about lesson from the model is refused). Whether a lesson is open is the session record's (`learning_session`), never read
from a journal row: a lesson phrase added opens the lesson, the sheet closes it, and `topic_map` shows the lesson closed
unless the open session is that block's lesson.

Every write runs the fold's own edit code (`project_registry.apply_record_edit`, `set_code_fields`) and ends with the
write-time check (`check_written_lines`), so a line the tool writes is one the fold reads.

Public interface:
    LEARNER_ROLES, learner_kind(ledger) -> str, learner_registries(registries) -> tuple
    learner_model_fields(ledger) -> tuple[FieldSpec, ...]
    word_origin_for(run_origin) -> str
    write_learner_record(template, ledger, text, log_text, args, *, today, blocks_text=None, origin=ORIGIN_LESSON,
                         map_text=None) -> RecordOutcome
    due_today_result(ledger, text, today, *, independent=False, cap=ROUND_CAP) -> str
    topic_map_result(words, words_text, blocks, blocks_text, today, open_session=None) -> str
    dated_entries(value) -> tuple[str, ...]   the entries of a dated field as written
    last_measure_on(measure, today) -> Optional[date]   the day of the last measure a word's `measure` field holds
    send_sheet_result(words, words_text, blocks, blocks_text, args, today) -> (str, Optional[PhraseSheet])
    lesson_row(template, journal, text, log_text, sheet, blocks, blocks_text, today) -> Optional[RecordOutcome]
    code_journal_row(template, journal, text, log_text, about, entry, today) -> RecordOutcome
    lesson_block_added(ledger, args, origin) -> str
"""
import re
from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import learner_record_texts as texts
from . import project_catalogue_texts as record_texts
from .course_record_write import CourseRefusal, checked_target
from .project_catalogue_write import ID_PARAM, KIND_PARAM, OP_PARAM, RecordOutcome, clean_value, field_form
from .learning_session import LESSON_KIND, LearningSession
from .phrase_sheet import (
    SHEET_SCOPES,
    PhraseSheet,
    SheetScope,
    block_sheet,
    ids_sheet,
    lesson_sheet,
    read_sheet_phrases,
    topic_sheet,
)
from .project_fold_inputs import next_free_id
from .project_registry import (
    RecordEdit,
    RecordOp,
    apply_record_edit,
    check_written_lines,
    read_registry,
    set_code_fields,
)
from .project_template import (
    BLOCK_NAME_FIELD,
    BLOCK_PLAN_FIELD,
    BLOCK_TOPIC_FIELD,
    JOURNAL_DATE_FIELD,
    FieldKind,
    FieldSpec,
    LedgerFile,
    ProjectTemplate,
    RegistryRole,
    canonical_id,
)
from .topic_map import (
    BLOCK_FIELD,
    LESSON_NEW_PHRASES,
    OPEN_PLAN,
    block_id_of,
    block_states,
    latest_lesson,
    lesson_phrases_added,
    name_key,
    read_blocks,
    read_phrases,
)
from .tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from .word_schedule import (
    DROPPED,
    ORIGIN,
    ORIGIN_CALL,
    ORIGIN_LESSON,
    PARKED_UNTIL,
    ROUND_CAP,
    DueWord,
    WordClock,
    WordResult,
    apply_result,
    clock_from_fields,
    direction_for,
    drop,
    due_today,
    park,
    reset,
)

LEARNER_ROLES: Mapping[RegistryRole, str] = {
    RegistryRole.WORDS: "word", RegistryRole.JOURNAL: "journal", RegistryRole.PROFILE: "profile",
    RegistryRole.BLOCKS: "block", RegistryRole.TARGETS: "target",
}
RESULT_PARAM = "result"
UNTIL_PARAM = "until"
WORD_FIELD, ENTRY_FIELD, MEASURE_FIELD, USE_FIELD, MODES_FIELD = "word", "entry", "measure", "use", "modes"
JOURNAL_ABOUT_FIELD, LESSON_ABOUT = "about", "lesson"   # the journal row code writes when a lesson's sheet is sent
_RESERVED = frozenset({KIND_PARAM, OP_PARAM, ID_PARAM})
_MEASURE_JOIN = "; "   # between the dated entries of a word's measure field and of the profile's modes


_ENTRY_START = re.compile(re.escape(_MEASURE_JOIN) + r"(?=\d{4}-\d{2}-\d{2} )")   # the join before a day: an entry starts


def dated_entries(value: str) -> Tuple[str, ...]:
    """The entries of a dated field (a profile's `modes`, a word's `measure`) as written, in order: `value` split on the
    field's own join where a day follows it (so a "; " inside an entry's words does not split it), blank pieces left
    out. Nothing is judged about them."""
    return tuple(piece.strip() for piece in _ENTRY_START.split(value) if piece.strip())


class _Refused(Exception):
    """A request the tool answers with nothing written; carries the reason."""


def learner_kind(ledger: LedgerFile) -> str:
    """The kind the tool names a registry by: word, journal, profile or block."""
    role = ledger.role
    return LEARNER_ROLES[role] if role is not None and role in LEARNER_ROLES else ledger.path.removesuffix(".md")


def learner_registries(registries: Sequence[LedgerFile]) -> Tuple[LedgerFile, ...]:
    """The registries the tool writes, in the template's order."""
    return tuple(r for r in registries if r.role in LEARNER_ROLES)


def learner_model_fields(ledger: LedgerFile) -> Tuple[FieldSpec, ...]:
    """The fields the model gives, in the line's order: every field but code's and a tool parameter's name."""
    return tuple(s for s in ledger.fields if s.name not in ledger.code_fields and s.name not in _RESERVED)


def _given(value: Any) -> bool:
    return value is not None and value is not False and str(value).strip() != ""


def _fields(ledger: LedgerFile, args: Mapping[str, Any]) -> Dict[str, str]:
    """The model's field values given (an empty one is not given); a parameter the record has no field for, or a value
    invalid for its field, is refused."""
    own = {spec.name: spec for spec in learner_model_fields(ledger)}
    takes = set(own) | ({RESULT_PARAM, UNTIL_PARAM, texts.ASKED_FOR_MORE_PARAM} if ledger.role is RegistryRole.WORDS
                        else set())
    for name, value in args.items():
        if name not in _RESERVED and name not in takes and _given(value):
            if name == RESULT_PARAM:
                raise _Refused(texts.REASON_RESULT_NOT_WORD)
            raise _Refused(record_texts.reason_not_a_field(name, learner_kind(ledger), sorted(takes)))
    fields: Dict[str, str] = {}
    for name, spec in own.items():
        if not _given(args.get(name)):
            continue
        value = clean_value(args[name])
        if spec.kind is FieldKind.CHOICE:
            value = value.lower()
        if value and not spec.accepts(value):
            raise _Refused(record_texts.reason_invalid(name, field_form(spec)))
        if value:
            fields[name] = value
    return fields


def word_origin_for(run_origin: str) -> str:
    """The origin code gives a word added in a run of `run_origin`: a call's in the voice tutor's call review, a
    lesson's in any other run."""
    return ORIGIN_CALL if run_origin == TUTOR_CALL_RUN_ORIGIN else ORIGIN_LESSON


def _asked_for_more(args: Mapping[str, Any]) -> bool:
    """Whether the item says the learner asked for more than a lesson's phrases (true, or its text)."""
    value = args.get(texts.ASKED_FOR_MORE_PARAM)
    return value is True or str(value).strip().lower() in ("true", "yes")


def _known_block(value: str, template: ProjectTemplate, blocks_text: Optional[str]) -> str:
    """A word's block as its canonical id, when topics.md holds that block; refused otherwise."""
    block_id = block_id_of(value)
    blocks = template.ledgers_with_role(RegistryRole.BLOCKS)
    if not blocks or block_id not in {b.record_id for b in read_blocks(blocks[0], blocks_text or "")}:
        raise _Refused(texts.reason_unknown_block(value))
    return block_id


def _result(args: Mapping[str, Any]) -> Optional[WordResult]:
    if not _given(args.get(RESULT_PARAM)):
        return None
    try:
        return WordResult(clean_value(args[RESULT_PARAM]).lower())
    except ValueError:
        raise _Refused(record_texts.reason_invalid(RESULT_PARAM, "one of pass, fail")) from None


def write_learner_record(template: ProjectTemplate, ledger: LedgerFile, text: str, log_text: str,
                         args: Mapping[str, Any], *, today: date, blocks_text: Optional[str] = None,
                         origin: str = ORIGIN_LESSON, map_text: Optional[str] = None) -> RecordOutcome:
    """One add or update of a record of `ledger` (a registry of `template`; `text` its current text, `log_text` the
    project's `log.md`, for the quarantined ids) from the tool's arguments. `blocks_text`: topics.md's text, read by
    the caller when a word names a block (None reads as an empty file); `origin`: a new word's origin
    (`word_origin_for` of the run). A journal row about lesson is refused: it is code's (`lesson_row`), and topic_map
    reads it as the lesson closed. `map_text`: the project's course_map.md, read by the caller for a target (None when
    the project has none); a target naming no item of it, a fourth slot, and any target without a map are refused with
    a `Tool error:` (`course_record_write.checked_target`). Never raises for the model's input: a refusal is an outcome
    with nothing written."""
    return _write(template, ledger, text, log_text, args, today=today, blocks_text=blocks_text, origin=origin,
                  map_text=map_text)


def _write(template: ProjectTemplate, ledger: LedgerFile, text: str, log_text: str, args: Mapping[str, Any], *,
           today: date, blocks_text: Optional[str] = None, origin: str = ORIGIN_LESSON,
           code_row: bool = False, map_text: Optional[str] = None) -> RecordOutcome:
    """`write_learner_record`; `code_row`: the row is code's own (`lesson_row`), so a journal row about lesson is
    written, never refused."""
    try:
        op = clean_value(args.get(OP_PARAM) or "").lower()
        if op not in (texts.OP_ADD, texts.OP_UPDATE, *texts.WORD_MEASURE_OPS):
            raise _Refused(texts.REASON_OP)
        fields = _fields(ledger, args)
        asked_for_more = _asked_for_more(args)
        if asked_for_more and op != texts.OP_ADD:
            raise _Refused(texts.REASON_ASKED_FOR_MORE_ADD_ONLY)
        if not code_row and ledger.role is RegistryRole.JOURNAL and fields.get(JOURNAL_ABOUT_FIELD) == LESSON_ABOUT:
            raise _Refused(texts.REASON_LESSON_ROW_IS_CODES)
        if fields.get(BLOCK_FIELD) and ledger.role is RegistryRole.WORDS:
            fields[BLOCK_FIELD] = _known_block(fields[BLOCK_FIELD], template, blocks_text)
        result = _result(args)
        records = read_registry(text, ledger)
        if ledger.role is RegistryRole.TARGETS and op in (texts.OP_ADD, texts.OP_UPDATE):
            own = canonical_id(clean_value(args.get(ID_PARAM) or "").upper()) if op == texts.OP_UPDATE else ""
            fields = checked_target(fields, op, own, records, map_text)
        until = _until(args, today)
        if op in texts.WORD_MEASURE_OPS:
            return _measure_outcome(ledger, text, records, args, op, fields, result, until, today)
        if until is not None:
            raise _Refused(texts.REASON_UNTIL_NOT_PARK)
        if ledger.role is RegistryRole.PROFILE:
            existing = next((r for r in records), None)
            op = texts.OP_UPDATE if existing is not None else texts.OP_ADD
            record_id = existing.record_id if existing is not None else next_free_id(template, ledger, text, log_text)
        elif op == texts.OP_ADD:
            record_id = next_free_id(template, ledger, text, log_text)
            _check_add(ledger, fields, result, records, today, text=text,
                       asked_for_more=asked_for_more or origin == ORIGIN_CALL)
            if ledger.role is RegistryRole.BLOCKS and not fields.get(BLOCK_PLAN_FIELD):
                fields = {**fields, BLOCK_PLAN_FIELD: OPEN_PLAN}
        else:
            if ledger.role is RegistryRole.JOURNAL:
                raise _Refused(texts.REASON_JOURNAL_APPEND_ONLY)
            record_id = _record_id(args, ledger, records)
        fields = _with_measure(fields, _held_measure(records, record_id), today, "")
        fields = _with_dated(fields, MODES_FIELD, _held(records, record_id, MODES_FIELD), today, "",
                             texts.REASON_MODES_TOO_LONG)
        new_text = _apply(ledger, text, op, record_id, fields, today)
        if op == texts.OP_ADD and ledger.role is RegistryRole.WORDS and ledger.field(ORIGIN) is not None:
            new_text = set_code_fields(new_text, ledger, record_id, {ORIGIN: origin})
        if result is not None:
            new_text = _record_result(ledger, new_text, record_id, result, today)
        elif op == texts.OP_UPDATE and not fields:
            raise _Refused(record_texts.REASON_NOTHING_GIVEN)
    except CourseRefusal as refusal:
        return RecordOutcome(text=text, message=texts.course_refused(str(refusal)))
    except _Refused as refusal:
        return RecordOutcome(text=text, message=record_texts.refused(str(refusal)))
    problems = check_written_lines(text, new_text, ledger)
    if problems:
        return RecordOutcome(text=text, message=record_texts.refused(record_texts.reason_not_read_back(problems)))
    line = next((r.line.strip() for r in read_registry(new_text, ledger) if r.record_id == record_id), "")
    return RecordOutcome(text=new_text, message=record_texts.written(op, record_id, ledger.path, line), written=True,
                         record_id=record_id, line=line)


def _until(args: Mapping[str, Any], today: date) -> Optional[date]:
    """The day a park ends, given with `park` only: a day after today."""
    if not _given(args.get(UNTIL_PARAM)):
        return None
    try:
        until = date.fromisoformat(clean_value(args[UNTIL_PARAM]))
    except ValueError:
        raise _Refused(texts.REASON_UNTIL_INVALID) from None
    if until <= today:
        raise _Refused(texts.REASON_UNTIL_INVALID)
    return until


def _held(records: Sequence[Any], record_id: str, name: str) -> str:
    record = next((r for r in records if r.record_id == record_id), None)
    return (record.fields or {}).get(name, "") if record is not None and record.fields is not None else ""


def _held_measure(records: Sequence[Any], record_id: str) -> str:
    return _held(records, record_id, MEASURE_FIELD)


def _with_measure(fields: Mapping[str, str], held: str, today: date, label: str) -> Dict[str, str]:
    """`fields` with the model's `measure` kept as a dated entry after the entries already on the line (code dates and
    joins them: the model gives the measure and its signal, never the history)."""
    return _with_dated(fields, MEASURE_FIELD, held, today, label, texts.REASON_MEASURE_TOO_LONG)


def _with_dated(fields: Mapping[str, str], name: str, held: str, today: date, label: str,
                too_long: str) -> Dict[str, str]:
    """`fields` with the model's value of the dated field `name` kept as a dated entry after the entries already on the
    line. An entry the line already holds, same day and same words, is not added again: a record sent twice (a batch
    re-sent after a refused item) changes nothing."""
    out = dict(fields)
    given = out.get(name)
    if not given:
        return out
    if len(given) > texts.MAX_MEASURE_CHARS:
        raise _Refused(too_long)
    entry = f"{today.isoformat()} {label + ': ' if label else ''}{given}"
    if f"{_MEASURE_JOIN}{held}{_MEASURE_JOIN}".find(f"{_MEASURE_JOIN}{entry}{_MEASURE_JOIN}") >= 0:
        out[name] = held
        return out
    out[name] = f"{held}{_MEASURE_JOIN}{entry}" if held else entry
    return out


def last_measure_on(measure: str, today: date) -> Optional[date]:
    """The latest day among the dated entries of a word's `measure` field as `_with_measure` writes them
    (`<YYYY-MM-DD> <text>`, joined by `_MEASURE_JOIN`); None when no entry carries a day. A day after `today` is not
    read: code dates an entry with the day it is written, so a later one is text, not a code date."""
    days = []
    for entry in measure.split(_MEASURE_JOIN):
        head = entry.strip()[:10]
        try:
            day = date.fromisoformat(head)
        except ValueError:
            continue
        if len(head) == 10 and day <= today:
            days.append(day)
    return max(days) if days else None


def _measure_outcome(ledger: LedgerFile, text: str, records: Sequence[Any], args: Mapping[str, Any], op: str,
                     fields: Mapping[str, str], result: Optional[WordResult], until: Optional[date],
                     today: date) -> RecordOutcome:
    """`park`, `drop` or `reset` on one word: the measure recorded with it, the schedule moved by code."""
    if ledger.role is not RegistryRole.WORDS:
        raise _Refused(texts.REASON_MEASURE_ON_NOT_WORD)
    if ledger.field(PARKED_UNTIL) is None or ledger.field(DROPPED) is None or ledger.field(MEASURE_FIELD) is None:
        raise _Refused(texts.REASON_NO_MEASURE_FIELDS)
    if result is not None:
        raise _Refused(texts.REASON_RESULT_ON_MEASURE)
    if not fields.get(MEASURE_FIELD):
        raise _Refused(texts.REASON_MEASURE_MISSING)
    if op == texts.OP_PARK and until is None:
        raise _Refused(texts.REASON_UNTIL_MISSING)
    if op != texts.OP_PARK and until is not None:
        raise _Refused(texts.REASON_UNTIL_NOT_PARK)
    record_id = _record_id(args, ledger, records)
    record = next(r for r in records if r.record_id == record_id)
    clock = clock_from_fields(record.fields or {})
    word = (record.fields or {}).get(WORD_FIELD, "")
    if clock is None:
        raise _Refused(texts.reason_unreadable_clock(record_id))
    if clock.dropped is not None:
        raise _Refused(texts.reason_word_dropped(record_id, word))
    moved = _moved(clock, op, until, today)
    new_text = _apply(ledger, text, texts.OP_UPDATE, record_id,
                      _with_measure(fields, _held_measure(records, record_id), today, op), today)
    new_text = set_code_fields(new_text, ledger, record_id, moved.fields())
    problems = check_written_lines(text, new_text, ledger)
    if problems:
        raise _Refused(record_texts.reason_not_read_back(problems))
    line = next((r.line.strip() for r in read_registry(new_text, ledger) if r.record_id == record_id), "")
    return RecordOutcome(text=new_text, message=texts.measure_taken(op, record_id, until.isoformat() if until else None,
                                                                     line),
                         written=True, record_id=record_id, line=line)


def _moved(clock: WordClock, op: str, until: Optional[date], today: date) -> WordClock:
    if op == texts.OP_PARK and until is not None:
        return park(clock, until, today)
    return drop(clock, today) if op == texts.OP_DROP else reset(clock, today)


def _check_add(ledger: LedgerFile, fields: Mapping[str, str], result: Optional[WordResult],
               records: Sequence[Any], today: date, *, text: str, asked_for_more: bool) -> None:
    if result is not None:
        raise _Refused(texts.REASON_RESULT_ON_ADD)
    if ledger.role is RegistryRole.WORDS:
        if not fields.get(WORD_FIELD):
            raise _Refused(texts.REASON_WORD_MISSING)
        for record in records:
            if record.fields is not None and name_key(record.fields.get(WORD_FIELD, "")) == name_key(fields[WORD_FIELD]):
                raise _Refused(texts.reason_duplicate_word(record.record_id, record.line.strip()))
        block = fields.get(BLOCK_FIELD, "")
        if (block and not asked_for_more
                and lesson_phrases_added(read_phrases(ledger, text), block, today) >= LESSON_NEW_PHRASES):
            raise _Refused(texts.reason_lesson_cap(block))
    if ledger.role is RegistryRole.BLOCKS:
        if not fields.get(BLOCK_TOPIC_FIELD) or not fields.get(BLOCK_NAME_FIELD):
            raise _Refused(texts.REASON_BLOCK_NEEDS)
        for record in records:
            held = record.fields or {}
            if (record.fields is not None and name_key(held.get(BLOCK_TOPIC_FIELD, "")) == name_key(fields[BLOCK_TOPIC_FIELD])
                    and name_key(held.get(BLOCK_NAME_FIELD, "")) == name_key(fields[BLOCK_NAME_FIELD])):
                raise _Refused(texts.reason_duplicate_block(record.record_id, record.line.strip()))
    if ledger.role is RegistryRole.JOURNAL:
        if not fields.get(ENTRY_FIELD):
            raise _Refused(texts.REASON_ENTRY_MISSING)
        entry = " ".join(fields[ENTRY_FIELD].split())
        for record in records:
            held = record.fields or {}
            if (held.get(JOURNAL_DATE_FIELD) == today.isoformat()
                    and " ".join(held.get(ENTRY_FIELD, "").split()) == entry):
                raise _Refused(texts.reason_duplicate_entry(record.record_id))


def _record_id(args: Mapping[str, Any], ledger: LedgerFile, records: Sequence[Any]) -> str:
    raw = clean_value(args.get(ID_PARAM) or "").upper()
    if not raw:
        raise _Refused(record_texts.REASON_ID_MISSING)
    record_id = canonical_id(raw)
    record = next((r for r in records if r.record_id == record_id), None)
    if record is None:
        raise _Refused(record_texts.reason_unknown_id(record_id, ledger.path))
    if record.fields is None:
        if ledger.role is RegistryRole.WORDS:
            raise _Refused(texts.reason_unreadable_clock(record_id))
        raise _Refused(record_texts.reason_unreadable(record_id, ledger.path))
    return record_id


def _apply(ledger: LedgerFile, text: str, op: str, record_id: str, fields: Mapping[str, str], today: date) -> str:
    """The model's fields written by the fold's own edit code (an add starts the code fields as code does)."""
    if op == texts.OP_UPDATE and not fields:
        return text
    edit = RecordEdit(RecordOp.ADD if op == texts.OP_ADD else RecordOp.UPDATE, record_id, dict(fields))
    new_text, violations = apply_record_edit(text, ledger, edit, today)
    if violations:
        raise _Refused(record_texts.reason_not_read_back([v.detail for v in violations]))
    return new_text


def _record_result(ledger: LedgerFile, text: str, record_id: str, result: WordResult, today: date) -> str:
    """The word's clock after today's first answer, written into its code fields."""
    record = next((r for r in read_registry(text, ledger) if r.record_id == record_id), None)
    clock = clock_from_fields(record.fields) if record is not None and record.fields is not None else None
    if record is None or clock is None:
        raise _Refused(texts.reason_unreadable_clock(record_id))
    if clock.dropped is not None:
        raise _Refused(texts.reason_word_dropped(record_id, (record.fields or {}).get(WORD_FIELD, "")))
    if clock.answered_on(today):
        held = clock.history[-1].result.value
        raise _Refused(texts.reason_answered_today(record_id, (record.fields or {}).get(WORD_FIELD, ""), held))
    if clock.history and clock.history[-1].day > today:
        raise _Refused(texts.reason_answered_today(record_id, (record.fields or {}).get(WORD_FIELD, ""),
                                                   clock.history[-1].result.value))
    return set_code_fields(text, ledger, record_id, apply_result(clock, result, today).fields())


def due_today_result(ledger: LedgerFile, text: str, today: date, *, independent: bool = False,
                     cap: int = ROUND_CAP) -> str:
    """The tool's answer to `due_today`: the round code composes now from `text` (words.md), at most `cap` words (the
    silence ladder's cut, `learning_silence.round_cap`), one line per word with the direction it is asked in
    (`word_schedule.direction_for`; `independent`: the learner is at the independent stage)."""
    words = [DueWord(r.record_id, r.fields.get(WORD_FIELD, ""), clock,
                     direction_for(clock, r.fields.get(USE_FIELD, ""), independent))
             for r in read_registry(text, ledger)
             if r.fields is not None and (clock := clock_from_fields(r.fields)) is not None]
    now, later = due_today(words, today, cap)
    lines = [f"{w.record_id} · {w.word} · {w.direction.value}" + (" · recheck" if w.clock.recheck is not None else "")
             + (f" · due since {w.clock.due.isoformat()}" if w.clock.due < today else "") for w in now]
    return texts.due_today_text(today.isoformat(), lines, len(later))


def _lesson_state(clock: WordClock, today: date) -> str:
    if clock.answered_on(today):
        return texts.LESSON_ANSWERED_TODAY
    return texts.LESSON_DUE_TODAY if clock.in_rounds(today) and clock.due <= today else texts.LESSON_NOT_DUE


def topic_map_result(words: LedgerFile, words_text: str, blocks: LedgerFile, blocks_text: str, today: date,
                     open_session: Optional[LearningSession] = None, session_known: bool = True) -> str:
    """The tool's answer to `topic_map`: each topic of topics.md with its blocks, each block's status computed now from
    words.md (`topic_map.block_states`), and the latest lesson with where each of its phrases stands today, marked
    closed unless `open_session` (the project's open session) is a lesson on that lesson's block; with
    `session_known` False (the record could not be read) its state is said not to be known."""
    phrases = read_phrases(words, words_text)
    topics: Dict[str, List[str]] = {}
    for state in block_states(read_blocks(blocks, blocks_text), phrases):
        block = state.block
        topics.setdefault(block.topic, []).append(texts.block_line(
            block.record_id, block.name, state.status.value, state.held, state.taught, block.plan))
    lesson = latest_lesson(phrases)
    lesson_text = (texts.lesson_line(lesson.block_id, lesson.day.isoformat(),
                                     [(p.record_id, p.word, _lesson_state(p.clock, today)) for p in lesson.phrases],
                                     closed=not (open_session is not None and open_session.kind == LESSON_KIND
                                                 and open_session.item == lesson.block_id),
                                     known=session_known)
                   if lesson is not None else texts.NO_LESSON_YET)
    return texts.topic_map_text(list(topics.items()), lesson_text)


# --- send_sheet ----------------------------------------------------------------------------------------------------------

def _sheet_ids(value: Any) -> Tuple[str, ...]:
    """The word ids of `ids` (a list, or one text of ids split by commas or spaces), canonical, in the order given."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").replace(",", " ").split()
    return tuple(canonical_id(clean_value(v).upper()) for v in items if clean_value(v))


def send_sheet_result(words: LedgerFile, words_text: str, blocks: Optional[LedgerFile], blocks_text: str,
                      args: Mapping[str, Any], today: date) -> Tuple[str, Optional[PhraseSheet]]:
    """The tool's answer to `send_sheet` and the sheet to attach (None: nothing is attached, the text says why: with
    `SHEET_EMPTY` nothing matches, an answer and no refusal; with any other text the call is refused). The
    sheet is rendered from `words_text` (words.md) as it is now, so an item of the same records call written before it
    is on it; topics.md (`blocks_text`) gives the blocks and the titles. Writes nothing."""
    scope = clean_value(args.get(texts.SCOPE_PARAM) or "").lower()
    if scope not in SHEET_SCOPES:
        return texts.sheet_refused(texts.REASON_SCOPE), None
    known_blocks = read_blocks(blocks, blocks_text) if blocks is not None else ()
    phrases = read_sheet_phrases(words, words_text)
    block_value = clean_value(args.get(BLOCK_FIELD) or "")
    block = next((b for b in known_blocks if b.record_id == block_id_of(block_value)), None) if block_value else None
    sheet: Optional[PhraseSheet]
    if scope == SheetScope.LESSON.value:
        if block_value and block is None:
            return texts.sheet_refused(texts.reason_sheet_unknown_block(block_value)), None
        sheet = lesson_sheet(phrases, read_phrases(words, words_text), known_blocks,
                             block.record_id if block is not None else "")
    elif scope == SheetScope.BLOCK.value:
        if not block_value:
            return texts.sheet_refused(texts.REASON_SCOPE_BLOCK), None
        if block is None:
            return texts.sheet_refused(texts.reason_sheet_unknown_block(block_value)), None
        sheet = block_sheet(block, phrases)
    elif scope == SheetScope.TOPIC.value:
        topic = clean_value(args.get(BLOCK_TOPIC_FIELD) or "")
        if not topic:
            return texts.sheet_refused(texts.REASON_SCOPE_TOPIC), None
        own = [b for b in known_blocks if name_key(b.topic) == name_key(topic)]
        if not own:
            return texts.sheet_refused(texts.reason_sheet_unknown_topic(topic)), None
        sheet = topic_sheet(own, phrases)
    else:
        ids = _sheet_ids(args.get(texts.IDS_PARAM))
        if not ids:
            return texts.sheet_refused(texts.REASON_SCOPE_IDS), None
        held = {r.record_id for r in read_registry(words_text, words)}
        unknown = [i for i in ids if i not in held]
        if unknown:
            return texts.sheet_refused(texts.reason_sheet_unknown_ids(unknown)), None
        sheet = ids_sheet(ids, phrases, known_blocks, today)
    if sheet is None:
        return texts.SHEET_EMPTY, None
    # A lesson's sheet reads as closing the lesson here; the caller that closes the session says what it did instead
    # (`WorkspaceService._close_lesson_session`), built after the close was tried.
    closing = (texts.lesson_sheet_closed(sheet.lesson.block_id, sheet.lesson.day.isoformat())
               if sheet.lesson is not None else "")
    return texts.sheet_sent(sheet.title, len(sheet.phrases), closing), sheet


def lesson_row(template: ProjectTemplate, journal: LedgerFile, text: str, log_text: str, sheet: PhraseSheet,
               blocks: Optional[LedgerFile], blocks_text: str, today: date) -> Optional[RecordOutcome]:
    """The journal row of a lesson whose sheet is sent (`about` lesson, dated today), naming the block, the lesson's day
    and the phrases sent; None when the journal already holds that very row (the sheet sent again writes no second
    one). Only code writes this row (a model's journal row about lesson is refused); it records that the lesson's sheet
    was sent, and nothing reads it: whether a lesson is open is the session record's."""
    lesson = sheet.lesson
    if lesson is None:
        return None
    known = read_blocks(blocks, blocks_text) if blocks is not None else ()
    name = next((b.name for b in known if b.record_id == lesson.block_id), "")
    entry = clean_value(texts.lesson_closed_entry(lesson.block_id, name, lesson.day.isoformat(),
                                                  [(p.record_id, p.word) for p in sheet.phrases]))
    for record in read_registry(text, journal):
        if record.fields is not None and name_key(record.fields.get(ENTRY_FIELD, "")) == name_key(entry):
            return None
    return _write(template, journal, text, log_text,
                  {OP_PARAM: texts.OP_ADD, JOURNAL_ABOUT_FIELD: LESSON_ABOUT, ENTRY_FIELD: entry}, today=today,
                  code_row=True)


def code_journal_row(template: ProjectTemplate, journal: LedgerFile, text: str, log_text: str, about: str, entry: str,
                     today: date) -> RecordOutcome:
    """One journal row code writes itself (`about`, `entry`, dated today): a session closed by the tutor or by code. A
    row about lesson is allowed here, as in `lesson_row`; the outcome says whether it was written."""
    return _write(template, journal, text, log_text,
                  {OP_PARAM: texts.OP_ADD, JOURNAL_ABOUT_FIELD: about, ENTRY_FIELD: clean_value(entry)}, today=today,
                  code_row=True)


def lesson_block_added(ledger: LedgerFile, args: Mapping[str, Any], origin: str) -> str:
    """The block id of a lesson phrase an add just wrote (a word added with its block in a run whose words are a
    lesson's), else "": the phrase that opens its lesson. A call review's phrases (origin call) open nothing."""
    if (ledger.role is not RegistryRole.WORDS or origin != ORIGIN_LESSON
            or clean_value(args.get(OP_PARAM) or "").lower() != texts.OP_ADD
            or not _given(args.get(BLOCK_FIELD))):
        return ""
    return block_id_of(clean_value(args[BLOCK_FIELD]))
