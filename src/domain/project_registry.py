"""The registries of a project (PROJECT_CHANNELS_RFC §5.5, §5.7): the fold's record edits, the code repairs, the
Leitner step and the checks. Pure: stdlib only, no I/O; the fold runner reads and writes the files.

A registry is a keyed file outside `state.md` (a catalogue, Learning's review and mistakes files, Case's chronology):
one record per line led by its id (`project_template.LedgerFile`), edited in place by id, never deleted. The agent
writes it while working (a catalogue and Learning's files through its record tools, one edit at a time with
`apply_record_edit`); the fold adds what the agent missed and repairs what a check flagged, through `records` edits:
- `add` a record with its fields (code fills the fields it owns: a review item starts in box 1, due on the fold day,
  with no lapses; a status left out starts at its first choice; any other field left out is empty);
- `update` some fields of a record (one line replaces every line of that id, which also repairs a repeated id);
- `deactivate` a record (status `inactive`);
- `merge` a duplicate into an older live record (lower number, not inactive, not merged): the duplicate's status
  becomes `merged→<kept id>` and its name and aliases join the kept record's aliases; a merged record is never merged
  again.
An append-only registry (the chronology) takes `add` only. No edit may write a field code owns, or set `merged` other
than by `merge`. A review's date and result are recorded by the agent in the session: the fold writes them only for a
record a check flagged (a line that does not parse, a repeated id, a review dated after the fold), never on a new one.
Ids are canonical (`CH1`, never `CH01`); `-` written as a value means empty, as it reads back.

`seen` is the file as the previous fold left it (None before the first fold); it is what "since the previous fold"
means. A record seen then and gone now is restored with a warning, except a catalogue record whose `workspace:` ref
names a file that is no longer in the project's folder (`live_paths`): the agent deleted the file on the owner's
request and removed its record with it, so the record stays removed, with no warning (`gone_file_ids`; None for
`live_paths` restores every record as before). An append-only row edited since is restored and is
a violation until a row new since the previous fold `corrects` it: the violation quotes the edit, so the fold can add
that correcting row (§5.7: a correction is a new row). Fields code owns (review's box, due, lapses) always come from
the seen record and the code step: whatever the agent or the fold wrote there is replaced with the seen value (a
warning when it differed); a record new since the previous fold starts in box 1 with no lapses, due on the fold day,
whatever the agent wrote there. The Leitner step applies once per review item per fold: to a record whose last review date
or result differs from the seen record's (or that is new with a result), never to a review dated after the fold.

A defect the registry already holds when the fold starts never blocks the fold, since no record edit could clear it:
code repairs it with a warning and keeps the text. A line that is not a record (and a malformed row of an append-only
registry that is new since the previous fold, which no edit may rewrite) moves to the log as
`[quarantined] <file>: <line>`; a padded id (`CH03`) becomes canonical (`CH3`), or is quarantined when that id already
leads another line. A defect the fold's own edits would bring is a violation. A record line that does not parse (its id is sound, its fields
are not) is the fold's to repair with an `update`, but one the fold leaves exactly as it found it does not fail the
fold: an edit-free fold must not stall on a line written before it, since nothing else in the session would be saved.
The line stays as written, the record stays out of the views, and the owner is told once: the fold that first finds
it warns (`REGISTRY_LINE_MALFORMED` as a warning); a line the previous fold already left in the file was reported then.

Checks on the result (`check_registry`): every non-blank line that is not a `#` heading is a record; ids unique and
canonical; every record line parses in the declared fields; a `merged→` id names another live record (no chains, no
cycles); no seen id vanished (but a record that went with its file) and no append-only row changed (code guards); no review dated after the fold; a
catalogue record new since the previous fold whose name or alias (aliases split at `;` or `,`) equals another live
record's is a likely duplicate (merge it); a chronology row's `corrects`/`contradicts` (any case) names an existing row.

The module holds several small types of one concept (registry edits) on purpose, waiving the one-public-class rule.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .project_checks import FoldCheck, FoldViolation, warning
from .project_template import (
    EMPTY_FIELD,
    FIELD_SEPARATOR,
    MERGED_MARK,
    MERGED_STATUS,
    QUARANTINED_TAG,
    STATUS_FIELD,
    FieldSpec,
    LedgerFile,
    ProjectTemplate,
    RegistryRole,
    breaks_fields,
    canonical_id,
    is_canonical_id,
    join_fields,
    merged_target,
    parse_iso_date,
    read_fields,
    read_record_fields,
    record_values,
)
from .project_views import LEITNER_INTERVALS_DAYS, Record, leitner_step
from .ui_messages import UIMessage
from .word_schedule import clock_problem, new_word

ALIAS_SEPARATOR = "; "
REF_FIELD = "ref"
WORKSPACE_REF = "workspace:"
INACTIVE_STATUS = "inactive"
REVIEW_RESULT_FIELDS = ("last_reviewed", "last_result")
_RECORD_ID = re.compile(r"[A-Z]{1,3}[1-9]\d*")
_FIELD_NAME = re.compile(r"[a-z][a-z0-9_]*")
_LINE_BREAKS = re.compile("[\n\r\v\f\x1c\x1d\x1e\x85  ]")
_ID_NUMBER = re.compile(r"[A-Z]+(\d+)")
_ALIAS_SPLIT = re.compile(r"[;,]")


class RecordOp(str, Enum):
    """An edit of one registry record."""

    ADD = "add"
    UPDATE = "update"
    DEACTIVATE = "deactivate"
    MERGE = "merge"


@dataclass(frozen=True)
class RecordEdit:
    """One record edit by id: `fields` for add and update, `into` (the kept record) for merge."""

    op: RecordOp
    record_id: str
    fields: Mapping[str, str] = field(default_factory=dict)
    into: Optional[str] = None


@dataclass(frozen=True)
class RegistryInput:
    """A registry as the fold finds it (`current`) and as the previous fold left it (`seen`, None before the first)."""

    current: str
    seen: Optional[str] = None


@dataclass(frozen=True)
class RegistryRecord:
    """One record line: its id, the line as written, and its fields by name (None when the line does not parse)."""

    record_id: str
    line: str
    fields: Optional[Mapping[str, str]]


@dataclass(frozen=True)
class RegistryResult:
    """The registries after the fold: the new text of each one that changed, every registry's readable records (for
    the views), the violations, the repaired defects and the `[quarantined]` log lines of the lines code moved out."""

    texts: Mapping[str, str]
    records: Mapping[str, Tuple[Record, ...]]
    violations: Tuple[FoldViolation, ...] = ()
    warnings: Tuple[FoldViolation, ...] = ()
    log_lines: Tuple[str, ...] = ()


def parse_record_edits(raw: Any) -> Tuple[RecordEdit, ...]:
    """The fold JSON's `records` list; raises ValueError naming the field on any shape error."""
    if not isinstance(raw, list):
        raise ValueError("fold output: 'records' must be a list")
    edits: List[RecordEdit] = []
    for index, entry in enumerate(raw):
        where = f"fold output: records[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{where} must be an object")
        for key in entry:
            if key not in ("op", "id", "fields", "into"):
                raise ValueError(f"{where}: unknown field '{key}'")
        try:
            op = RecordOp(entry.get("op"))
        except ValueError:
            raise ValueError(f"{where}.op must be one of {[o.value for o in RecordOp]}") from None
        record_id = _parse_id(entry.get("id"), f"{where}.id")
        fields: Dict[str, str] = {}
        if op in (RecordOp.ADD, RecordOp.UPDATE):
            fields = _parse_fields(entry.get("fields"), f"{where}.fields")
        elif "fields" in entry:
            raise ValueError(f"{where}: a {op.value} edit carries no fields")
        into: Optional[str] = None
        if op is RecordOp.MERGE:
            into = _parse_id(entry.get("into"), f"{where}.into")
        elif "into" in entry:
            raise ValueError(f"{where}: only a merge edit names 'into'")
        edits.append(RecordEdit(op=op, record_id=record_id, fields=fields, into=into))
    return tuple(edits)


def read_registry(text: str, ledger: LedgerFile) -> List[RegistryRecord]:
    """Every record line of a registry text, in order (repeats included)."""
    records: List[RegistryRecord] = []
    pattern = ledger.record_pattern()
    for line in text.split("\n"):
        found = pattern.fullmatch(line)
        if found is not None:
            records.append(RegistryRecord(found.group(1), line, _record_fields(found.group(2) or "", ledger)))
    return records


def _record_fields(rest: str, ledger: LedgerFile) -> Optional[Mapping[str, str]]:
    """A record line's fields, or None when it does not parse. A word whose code fields are no clock state
    (`word_schedule.clock_problem`) does not parse either: the fold validates the clock and never recomputes it, so such
    a line stays as written, out of the views, and the owner is told once (a kept unparsed line)."""
    fields = read_record_fields(rest, ledger.fields)
    if fields is not None and ledger.role is RegistryRole.WORDS and clock_problem(fields) is not None:
        return None
    return fields


def set_code_fields(text: str, ledger: LedgerFile, record_id: str, values: Mapping[str, str]) -> str:
    """`text` with the code-owned fields of the one readable record `record_id` set to `values` (the record tool's
    clock step; no other writer may set them). Raises ValueError when the record is not one readable line or a name is
    not a code field."""
    unknown = [name for name in values if name not in ledger.code_fields]
    if unknown:
        raise ValueError(f"{ledger.path}: {unknown} are not code fields")
    lines = text.split("\n")
    positions = _positions(lines, ledger, record_id)
    current = _values(lines, positions[0], ledger) if len(positions) == 1 else None
    if current is None:
        raise ValueError(f"{ledger.path}: {record_id} is not one readable record")
    new = [values.get(spec.name, value) for spec, value in zip(ledger.fields, current)]
    return "\n".join(_replace(lines, positions, join_fields(record_id, new)))


def apply_registries(template: ProjectTemplate, inputs: Mapping[str, RegistryInput], edits: Sequence[RecordEdit],
                     fold_date: date, *, live_paths: Optional[Collection[str]] = None) -> RegistryResult:
    """Apply the fold's record edits to every registry of the template (those with fields), with the code repairs,
    the Leitner step and the checks. Raises ValueError when a registry of the template has no input: the runner must
    pass every one, or an edit would be applied to an empty file and overwrite the real one. `live_paths`: the live
    files of the project's folder (`gone_file_ids`); None restores every removed record."""
    violations: List[FoldViolation] = []
    warnings: List[FoldViolation] = []
    routed: Dict[str, List[RecordEdit]] = {}
    seen_ids: Set[str] = set()
    for edit in edits:
        ledger = template.ledger_for_id(edit.record_id)
        if ledger is None:
            prefixes = [r.id_prefix for r in template.registries()]
            violations.append(FoldViolation(
                FoldCheck.RECORD_UNKNOWN_PREFIX, f"record {edit.record_id}: no registry has its prefix; prefixes: "
                f"{prefixes}"))
            continue
        if edit.record_id in seen_ids:
            violations.append(FoldViolation(
                FoldCheck.RECORD_EDITED_TWICE, f"record {edit.record_id} is edited more than once in this fold"))
            continue
        seen_ids.add(edit.record_id)
        routed.setdefault(ledger.path, []).append(edit)
    texts: Dict[str, str] = {}
    records: Dict[str, Tuple[Record, ...]] = {}
    log_lines: List[str] = []
    for ledger in template.registries():
        given = inputs.get(ledger.path)
        if given is None:
            raise ValueError(f"registry {ledger.path}: no input given; pass every registry of the template")
        seen = _canonical_seen(given.seen, ledger)
        current, moved = _quarantine(given.current.split("\n"), ledger, seen, warnings)
        unparsed = _unparsed_lines("\n".join(current), ledger)
        log_lines.extend(template.log_line_format.render(fold_date, QUARANTINED_TAG, f"{ledger.path}: {line}")
                         for line in moved)
        lines = _apply_one(ledger, current, seen, routed.get(ledger.path, []), fold_date, violations, warnings,
                           live_paths)
        text = "\n".join(lines)
        kept = unparsed & _unparsed_lines(text, ledger)
        violations.extend(check_registry(text, ledger, seen=seen, today=fold_date, live_paths=live_paths, kept=kept))
        warnings.extend(_kept_warnings(kept, ledger, _unparsed_lines(seen or "", ledger)))
        if text != given.current:
            texts[ledger.path] = text
        records[ledger.path] = tuple((r.record_id, r.fields) for r in read_registry(text, ledger)
                                     if r.fields is not None)
    return RegistryResult(texts=texts, records=records, violations=tuple(violations), warnings=tuple(warnings),
                          log_lines=tuple(log_lines))


def check_registry(text: str, ledger: LedgerFile, *, seen: Optional[str] = None,
                   today: Optional[date] = None, live_paths: Optional[Collection[str]] = None,
                   kept: Collection[str] = ()) -> List[FoldViolation]:
    """The checks of one registry text (see the module docstring); `seen` as for `RegistryInput`; `today` (the fold
    day) bounds a review's date; `live_paths` as for `apply_registries` (a record gone with its file never vanished);
    `kept`: record lines (stripped) that do not parse and that the fold left as it found them, not a violation."""
    violations: List[FoldViolation] = []
    path = ledger.path
    pattern = ledger.record_pattern()
    for line in text.split("\n"):
        if line.strip() and not line.lstrip().startswith("#") and pattern.fullmatch(line) is None:
            violations.append(FoldViolation(
                FoldCheck.REGISTRY_LINE_NOT_RECORD,
                f"{path}: line {line.strip()!r} is led by no {ledger.id_prefix} id; write it as {_shape(ledger)}, "
                "or as a '#' heading"))
    records = read_registry(text, ledger)
    ids = [r.record_id for r in records]
    for record_id in sorted({i for i in ids if ids.count(i) > 1}):
        violations.append(FoldViolation(
            FoldCheck.REGISTRY_ID_DUPLICATE, f"{path}: {record_id} leads {ids.count(record_id)} lines; update it to "
            "write one"))
    statuses = {r.record_id: r.fields.get(STATUS_FIELD, "") for r in records if r.fields is not None}
    for record in records:
        if record.fields is None and record.line.strip() in kept:
            continue
        if record.fields is None or not is_canonical_id(record.record_id):
            violations.append(FoldViolation(
                FoldCheck.REGISTRY_LINE_MALFORMED,
                f"{path}: line {record.line.strip()!r} does not parse as {_shape(ledger)} (ids carry no leading "
                "zero)"))
            continue
        target = merged_target(record.fields.get(STATUS_FIELD, ""))
        if target is not None and (target not in ids or target == record.record_id):
            violations.append(FoldViolation(
                FoldCheck.REGISTRY_MERGED_TARGET_UNKNOWN,
                f"{path}: {record.record_id} is merged into {target}, which is not another record of this file"))
        elif target is not None and merged_target(statuses.get(target, "")) is not None:
            violations.append(FoldViolation(
                FoldCheck.REGISTRY_MERGE_CHAIN,
                f"{path}: {record.record_id} is merged into {target}, which is itself merged; a merge names a live "
                "record (no chains, no cycles)"))
        reviewed = parse_iso_date(record.fields.get("last_reviewed", ""))
        if ledger.role is RegistryRole.REVIEW and today is not None and reviewed is not None and reviewed > today:
            violations.append(FoldViolation(
                FoldCheck.REGISTRY_DATE_IN_FUTURE,
                f"{path}: {record.record_id} was reviewed on {reviewed.isoformat()}, after the fold day "
                f"{today.isoformat()}"))
    if ledger.role is RegistryRole.CHRONOLOGY:
        for record in records:
            for _, target in chronology_references(record.line, ledger):
                if target not in ids:
                    violations.append(FoldViolation(
                        FoldCheck.CHRONOLOGY_REF_UNKNOWN,
                        f"{path}: {record.record_id} names {target}, which is not a row of this file"))
    if seen is not None:
        seen_records = read_registry(seen, ledger)
        seen_lines = _first_lines(seen_records)
        now_lines = _first_lines(records)
        for record_id in sorted(set(seen_lines) - set(now_lines) - gone_file_ids(seen_records, ledger, live_paths)):
            violations.append(FoldViolation(
                FoldCheck.REGISTRY_ID_VANISHED, f"{path}: {record_id} was there at the previous fold and is gone; "
                "a record is never deleted"))
        if ledger.append_only:
            for record_id in sorted(set(seen_lines) & set(now_lines)):
                if any(r.line.strip() != seen_lines[record_id].strip() for r in records if r.record_id == record_id):
                    violations.append(FoldViolation(
                        FoldCheck.REGISTRY_ROW_CHANGED, f"{path}: row {record_id} changed since the previous fold; "
                        "its rows are never edited, a correction is a new row"))
    if ledger.role is RegistryRole.CATALOGUE:
        violations.extend(_duplicate_names(records, ledger, seen))
    return violations


def check_written_lines(old_text: str, new_text: str, ledger: LedgerFile) -> List[str]:
    """The defects a write brings to a registry, checked when it is written (the agent's workspace tool): every line of
    `new_text` that `old_text` does not hold must be blank, a `#` heading, or a record led by a canonical id that leads
    no other line, whose fields parse as the declaration, every field written: the fold's reader lets a line written
    before its registry grew optional fields at the end lack them, a line written now never does. One message per bad line,
    naming it and what to write instead (an id another line holds is never suggested: the next free one is); [] when
    the write brings none. A line `old_text` already holds is never judged: a defect written before is the fold's to
    report, and refusing it here would block every later write to the file."""
    before = {line.strip() for line in old_text.split("\n")}
    pattern = ledger.record_pattern()
    led = [canonical_id(m.group(1)) for line in new_text.split("\n") if (m := pattern.fullmatch(line)) is not None]
    numbers = [int(n.group(1)) for i in led if (n := _ID_NUMBER.fullmatch(i)) is not None]
    next_free = f"{ledger.id_prefix}{max(numbers, default=0) + 1}"
    problems: List[str] = []
    for line in new_text.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped in before:
            continue
        found = pattern.fullmatch(line)
        if found is None:
            problems.append(f"line {stripped!r} is led by no {ledger.id_prefix} id; write it as {_shape(ledger)}, or "
                            "as a '#' heading")
            continue
        written, canonical = found.group(1), canonical_id(found.group(1))
        taken = led.count(canonical) > 1
        if not is_canonical_id(written):
            fix = f"{canonical} already leads another line; write {next_free}" if taken else f"write {canonical}"
            problems.append(f"line {stripped!r}: the id {written} carries a leading zero; {fix}")
        elif taken:
            problems.append(f"line {stripped!r}: {written} already leads another line; a new record takes the next "
                            f"free id, {next_free}, and a change to {written} edits its line in place")
        elif read_fields(found.group(2) or "", ledger.fields) is None:
            problems.append(f"line {stripped!r} does not parse as {_shape(ledger)}")
    return problems


def apply_record_edit(text: str, ledger: LedgerFile, edit: RecordEdit,
                      today: date) -> Tuple[str, List[FoldViolation]]:
    """One record edit applied to one registry text as the agent's record tools make it
    (`project_catalogue_write`), with the fold's own edit code: an add fills the fields code owns as the fold's add does
    (a review item in box 1, due `today`, no lapses; a status left out at its first choice), an update replaces only the
    fields it names, and neither writes a code-owned field or a `merged` status. Unlike the fold, the agent may write a
    review's date and result, on an add too: it is the one who sees the owner recall. Returns the new text and the
    violations (the text unchanged when there is one)."""
    violations: List[FoldViolation] = []
    lines = _apply_edit(text.split("\n"), ledger, edit, today, _Seen(lines={}, values={}), set(), violations,
                        by_agent=True)
    return ("\n".join(lines), violations) if not violations else (text, violations)


def _unparsed_lines(text: str, ledger: LedgerFile) -> Set[str]:
    """The record lines (stripped) of `text` whose fields do not parse."""
    return {r.line.strip() for r in read_registry(text, ledger) if r.fields is None}


def _kept_warnings(kept: Collection[str], ledger: LedgerFile, reported: Collection[str]) -> List[FoldViolation]:
    """The owner's notice of each unparsed line the fold left as it was, unless the previous fold left it too."""
    return [warning(FoldCheck.REGISTRY_LINE_MALFORMED,
                    f"{ledger.path}: line {line!r} does not parse as {_shape(ledger)}; left as written, outside the "
                    "views, until it is rewritten",
                    UIMessage.PROJECT_FOLD_WARN_LINE_UNPARSED_KEPT, path=ledger.path, line=repr(line),
                    shape=_shape(ledger))
            for line in sorted(kept) if line not in reported]


def gone_file_ids(seen_records: Sequence["RegistryRecord"], ledger: LedgerFile,
                  live_paths: Optional[Collection[str]]) -> Set[str]:
    """The ids of the records as the previous fold left them whose `workspace:` ref names a file that is not among
    `live_paths` (the live files of the project's folder): a record removed together with its deleted file stays
    removed. Empty when `live_paths` is None (no listing: every removed record is restored) or the registry has no
    `ref` field; a ref to anything else (a drive file, a web page) never counts."""
    if live_paths is None or ledger.field(REF_FIELD) is None:
        return set()
    live = set(live_paths)
    gone: Set[str] = set()
    for record in seen_records:
        ref = (record.fields or {}).get(REF_FIELD, "").strip()
        if ref.startswith(WORKSPACE_REF) and ref[len(WORKSPACE_REF):].strip() not in live:
            gone.add(record.record_id)
    return gone


def chronology_references(line: str, ledger: LedgerFile) -> List[Tuple[str, str]]:
    """The (`corrects` | `contradicts`, row id) pairs a chronology row names, in any case, rows of this registry's
    prefix only; the word comes back lower-case."""
    pattern = re.compile(rf"\b(corrects|contradicts) ({re.escape(ledger.id_prefix)}\d+)\b", re.IGNORECASE)
    return [(word.lower(), target) for word, target in pattern.findall(line)]


# --- parsing ---------------------------------------------------------------------------------------------------------

def _parse_id(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _RECORD_ID.fullmatch(value):
        raise ValueError(f"{where} must be a record id: 1-3 upper-case letters and a number with no leading zero")
    return value


def _parse_fields(raw: Any, where: str) -> Dict[str, str]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f"{where} must be a non-empty object of field -> text")
    fields: Dict[str, str] = {}
    for name, value in raw.items():
        if not _FIELD_NAME.fullmatch(name):
            raise ValueError(f"{where}: {name!r} is not a field name")
        if not isinstance(value, str) or _LINE_BREAKS.search(value):
            raise ValueError(f"{where}[{name!r}] must be one line of text")
        if breaks_fields(value):
            raise ValueError(f"{where}[{name!r}] holds the field separator {FIELD_SEPARATOR!r} (or begins or ends "
                             "with '·')")
        fields[name] = "" if value.strip() == EMPTY_FIELD else value.strip()  # `-` reads back as empty
    return fields


def _shape(ledger: LedgerFile) -> str:
    """A record line's shape as a message names it; a `merged` status is shown as written, `merged→<id>`."""
    return "<id>" + "".join(FIELD_SEPARATOR + _spec_shape(spec) for spec in ledger.fields)


def _spec_shape(spec: FieldSpec) -> str:
    text = spec.spec_text()
    if MERGED_STATUS not in spec.choices:
        return text
    choices = "|".join(f"{MERGED_STATUS}{MERGED_MARK}<id>" if c == MERGED_STATUS else c for c in spec.choices)
    return text.replace("|".join(spec.choices), choices, 1)


def _first_lines(records: Sequence[RegistryRecord]) -> Dict[str, str]:
    lines: Dict[str, str] = {}
    for record in records:
        lines.setdefault(record.record_id, record.line)
    return lines


def record_names(fields: Mapping[str, str]) -> List[str]:
    """A catalogue record's names as code compares them: the name and every alias (the aliases field split at `;` or
    `,`), each with its spaces collapsed and its case folded; empty ones dropped."""
    names = [fields.get("name", "")] + _ALIAS_SPLIT.split(fields.get("aliases", ""))
    return [n for n in (" ".join(name.split()).casefold() for name in names) if n]


def _duplicate_names(records: Sequence[RegistryRecord], ledger: LedgerFile,
                     seen: Optional[str]) -> List[FoldViolation]:
    seen_ids = {r.record_id for r in read_registry(seen, ledger)} if seen is not None else set()
    live = [r for r in records if r.fields is not None and merged_target(r.fields.get(STATUS_FIELD, "")) is None]
    violations: List[FoldViolation] = []
    for record in live:
        if record.record_id in seen_ids:
            continue
        mine = set(record_names(record.fields or {}))
        for other in live:
            if other.record_id != record.record_id and mine & set(record_names(other.fields or {})):
                violations.append(FoldViolation(
                    FoldCheck.REGISTRY_DUPLICATE_NAME,
                    f"{ledger.path}: new record {record.record_id} shares a name or alias with {other.record_id}; "
                    f"merge the newer into the older"))
                break
    return violations


# --- applying --------------------------------------------------------------------------------------------------------

def _positions(lines: Sequence[str], ledger: LedgerFile, record_id: str) -> List[int]:
    pattern = ledger.record_pattern()
    return [i for i, line in enumerate(lines) if (m := pattern.fullmatch(line)) is not None and m.group(1) == record_id]


def _insert_at(lines: Sequence[str], ledger: LedgerFile) -> int:
    """After the last record line; with none, after the last non-blank line; else at the top."""
    pattern = ledger.record_pattern()
    for index in range(len(lines) - 1, -1, -1):
        if pattern.fullmatch(lines[index]):
            return index + 1
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip():
            return index + 1
    return 0


def _replace(lines: List[str], positions: Sequence[int], line: str) -> List[str]:
    """`line` in place of the first position, the other positions dropped."""
    return [line if i == positions[0] else text for i, text in enumerate(lines)
            if i == positions[0] or i not in positions]


def _record_at(lines: Sequence[str], position: int, ledger: LedgerFile) -> Optional[Tuple[str, str]]:
    """The (id, rest) of the record line at `position`, or None for a line that is not a record."""
    found = ledger.record_pattern().fullmatch(lines[position])
    return (found.group(1), found.group(2) or "") if found else None


def _counted(rest: str, ledger: LedgerFile) -> Optional[List[str]]:
    """The field values of a record's rest when their count fits the declaration (`record_values`: trailing optional
    fields a line written before they were declared lacks read as empty)."""
    return record_values(rest, ledger.fields)


def _values(lines: Sequence[str], position: int, ledger: LedgerFile) -> Optional[List[str]]:
    """The field values of the record line at `position` when its field count matches the declaration."""
    record = _record_at(lines, position, ledger)
    return _counted(record[1], ledger) if record else None


@dataclass
class _Seen:
    """What the previous fold left: each record's first line, and its values when their count matched."""

    lines: Dict[str, str]
    values: Dict[str, List[str]]


def _quarantine(lines: List[str], ledger: LedgerFile, seen_text: Optional[str],
                warnings: List[FoldViolation]) -> Tuple[List[str], List[str]]:
    """The defects no record edit can clear, repaired before the fold's edits: a line that is not a record, and a
    malformed append-only row new since the previous fold, leave the file (returned, for the log); a padded id is made
    canonical when no other line holds that id, else its line leaves too."""
    pattern = ledger.record_pattern()
    seen_ids = {r.record_id for r in read_registry(seen_text, ledger)} if seen_text is not None else set()
    taken = {m.group(1) for line in lines if (m := pattern.fullmatch(line)) is not None}
    kept: List[str] = []
    moved: List[str] = []
    for line in lines:
        found = pattern.fullmatch(line)
        if not line.strip() or line.lstrip().startswith("#"):
            kept.append(line)
            continue
        why = None
        notice = UIMessage.PROJECT_FOLD_WARN_QUARANTINED_NO_ID
        extra: Dict[str, str] = {}
        if found is None:
            why = f"is led by no {ledger.id_prefix} id"
            extra = {"prefix": ledger.id_prefix}
        elif not is_canonical_id(found.group(1)):
            canonical = canonical_id(found.group(1))
            if not is_canonical_id(canonical) or canonical in taken:
                why = f"is led by {found.group(1)}, whose canonical id is taken or impossible"
                notice, extra = UIMessage.PROJECT_FOLD_WARN_QUARANTINED_ID_TAKEN, {"id": found.group(1)}
            else:
                taken.add(canonical)
                line = line[:found.start(1)] + canonical + line[found.end(1):]
                warnings.append(warning(
                    FoldCheck.REGISTRY_ID_CANONICALISED,
                    f"{ledger.path}: {found.group(1)} was written with a leading zero; renamed {canonical}",
                    UIMessage.PROJECT_FOLD_WARN_ID_CANONICALISED, path=ledger.path, old=found.group(1),
                    new=canonical))
        elif (ledger.append_only and found.group(1) not in seen_ids
              and read_record_fields(found.group(2) or "", ledger.fields) is None):
            why = f"does not parse as {_shape(ledger)}, and an append-only row is never rewritten"
            notice, extra = UIMessage.PROJECT_FOLD_WARN_QUARANTINED_UNPARSED, {"shape": _shape(ledger)}
        if why is None:
            kept.append(line)
            continue
        moved.append(line.strip())
        warnings.append(warning(
            FoldCheck.REGISTRY_LINE_QUARANTINED,
            f"{ledger.path}: line {line.strip()!r} {why}; moved to the log as [{QUARANTINED_TAG}], text kept",
            notice, path=ledger.path, line=repr(line.strip()), tag=QUARANTINED_TAG, **extra))
    return kept, moved


def _canonical_seen(seen_text: Optional[str], ledger: LedgerFile) -> Optional[str]:
    """The previous fold's text with a padded id made canonical, as `_quarantine` does to the current text, so every
    reader of it (the restore, the seen values, the review step, the vanished-id check) keys a padded row by the id
    its current line now carries. A padded id whose canonical id another seen line holds, or that cannot be
    canonical, stays as written."""
    if seen_text is None:
        return None
    pattern = ledger.record_pattern()
    lines = seen_text.split("\n")
    taken = {m.group(1) for line in lines if (m := pattern.fullmatch(line)) is not None}
    for index, line in enumerate(lines):
        found = pattern.fullmatch(line)
        if found is None or is_canonical_id(found.group(1)):
            continue
        canonical = canonical_id(found.group(1))
        if is_canonical_id(canonical) and canonical not in taken:
            taken.add(canonical)
            lines[index] = line[:found.start(1)] + canonical + line[found.end(1):]
    return "\n".join(lines)


def _apply_one(ledger: LedgerFile, current: List[str], seen_text: Optional[str], edits: Sequence[RecordEdit],
               fold_date: date, violations: List[FoldViolation], warnings: List[FoldViolation],
               live_paths: Optional[Collection[str]] = None) -> List[str]:
    seen_records = read_registry(seen_text, ledger) if seen_text is not None else []
    lines_by_id = _first_lines(seen_records)
    seen_values: Dict[str, List[str]] = {}
    for record_id, line in lines_by_id.items():
        values = _values([line], 0, ledger)
        if values is not None:
            seen_values[record_id] = values
    seen = _Seen(lines=lines_by_id, values=seen_values)
    lines, edited = _restore(current, ledger, seen.lines, warnings,
                             gone_file_ids(seen_records, ledger, live_paths))
    flagged = _flagged(lines, ledger, fold_date)
    for edit in edits:
        lines = _apply_edit(lines, ledger, edit, fold_date, seen, flagged, violations)
    if ledger.role is RegistryRole.REVIEW:   # a word's clock is the record tool's, written between folds: kept
        lines = _own_code_fields(lines, ledger, seen, fold_date, warnings)
    if edited:
        violations.extend(_uncorrected(lines, ledger, edited, seen.lines, warnings))
    if ledger.role is RegistryRole.REVIEW:
        lines = _review_step(lines, ledger, {r.record_id: r.fields for r in seen_records}, fold_date)
    return lines


def _restore(lines: List[str], ledger: LedgerFile, seen: Mapping[str, str], warnings: List[FoldViolation],
             gone: Collection[str] = ()) -> Tuple[List[str], Dict[str, List[str]]]:
    """Put back a record removed since the previous fold (a warning), except one in `gone` (removed with its deleted
    file: it stays removed, no warning), and an edited append-only row (its edit is returned, to be corrected by a new
    row)."""
    edited: Dict[str, List[str]] = {}
    for record_id, seen_line in seen.items():
        positions = _positions(lines, ledger, record_id)
        if not positions and record_id in gone:
            continue
        if not positions:
            lines.insert(_insert_at(lines, ledger), seen_line)
            warnings.append(warning(
                FoldCheck.REGISTRY_RECORD_RESTORED,
                f"{ledger.path}: {record_id} had been removed since the previous fold; restored as it was",
                UIMessage.PROJECT_FOLD_WARN_RECORD_RESTORED, path=ledger.path, id=record_id))
        elif ledger.append_only and any(lines[i].strip() != seen_line.strip() for i in positions):
            edited[record_id] = [lines[i].strip() for i in positions if lines[i].strip() != seen_line.strip()]
            lines = _replace(lines, positions, seen_line)
    return lines, edited


def _uncorrected(lines: Sequence[str], ledger: LedgerFile, edited: Mapping[str, List[str]], seen: Mapping[str, str],
                 warnings: List[FoldViolation]) -> List[FoldViolation]:
    """An edited append-only row (restored) is a violation until a row new since the previous fold corrects it."""
    corrected: Set[str] = set()
    for line in lines:
        record = _record_at([line], 0, ledger)
        if record is not None and record[0] not in seen:
            corrected |= {target for word, target in chronology_references(line, ledger) if word == "corrects"}
    violations: List[FoldViolation] = []
    for record_id, texts in edited.items():
        if record_id in corrected:
            warnings.append(warning(
                FoldCheck.REGISTRY_RECORD_RESTORED,
                f"{ledger.path}: row {record_id} had been edited; restored, and a new row corrects it",
                UIMessage.PROJECT_FOLD_WARN_ROW_RESTORED, path=ledger.path, id=record_id))
            continue
        violations.append(FoldViolation(
            FoldCheck.REGISTRY_ROW_CHANGED,
            f"{ledger.path}: row {record_id} was edited since the previous fold and has been restored; the edit read "
            f"{texts}; add a new row that says 'corrects {record_id}' with what changed"))
    return violations


def _flagged(lines: Sequence[str], ledger: LedgerFile, fold_date: date) -> Set[str]:
    """The records a check flags before the fold's edits: the ones the fold may repair a review result of."""
    ids = [r.record_id for r in read_registry("\n".join(lines), ledger)]
    flagged = {i for i in ids if ids.count(i) > 1}
    for record in read_registry("\n".join(lines), ledger):
        reviewed = parse_iso_date((record.fields or {}).get("last_reviewed", ""))
        if record.fields is None or (reviewed is not None and reviewed > fold_date):
            flagged.add(record.record_id)
    return flagged


def _initial(spec: FieldSpec, fold_date: date, ledger: Optional[LedgerFile] = None) -> str:
    """The value code gives a code-owned field of a new record: a review item in box 1, due on the fold day, 0 lapses;
    a word as `word_schedule.new_word` starts it; a journal row dated the day it is written."""
    role = ledger.role if ledger is not None else None
    if role is RegistryRole.WORDS:
        return new_word(fold_date).fields().get(spec.name, "")   # `origin` is set by the record tool after the add
    if role is RegistryRole.JOURNAL:
        return fold_date.isoformat()
    return {"box": "1", "due": fold_date.isoformat()}.get(spec.name, "0")


def _default(spec: FieldSpec) -> str:
    """The value of a field an add leaves out: a status starts at its first choice (`active`, `open`), else empty."""
    return spec.choices[0] if spec.name == STATUS_FIELD else ""


def _code_field_ok(spec: FieldSpec, value: str) -> bool:
    if spec.name == "box":
        return value.isdigit() and 1 <= int(value) <= len(LEITNER_INTERVALS_DAYS)
    return bool(value) and spec.accepts(value)


def _code_value(index: int, spec: FieldSpec, record_id: str, seen: _Seen, fold_date: date) -> str:
    """A code-owned field's value: the seen record's (when valid); for a record new since the previous fold (or one
    whose seen value is broken), box 1, due on the fold day and no lapses, never what the agent wrote."""
    before = seen.values.get(record_id)
    if before is not None and _code_field_ok(spec, before[index]):
        return before[index]
    return _initial(spec, fold_date)


def _own_code_fields(lines: List[str], ledger: LedgerFile, seen: _Seen, fold_date: date,
                     warnings: List[FoldViolation]) -> List[str]:
    """Code-owned fields back to what code last wrote; a change by anyone else is undone with a warning."""
    out = list(lines)
    for index in range(len(lines)):
        record = _record_at(lines, index, ledger)
        values = _counted(record[1], ledger) if record else None
        if record is None or values is None:
            continue
        fixed = [_code_value(i, spec, record[0], seen, fold_date) if spec.name in ledger.code_fields else value
                 for i, (spec, value) in enumerate(zip(ledger.fields, values))]
        if fixed != values:
            changed = [(s, a) for s, a, b in zip(ledger.fields, values, fixed) if a != b]
            invalid = [s.name for s, a in changed if not _code_field_ok(s, a)]
            what = f"an invalid {invalid}" if invalid else f"{[s.name for s, _ in changed]} changed"
            names = ", ".join(invalid if invalid else [s.name for s, _ in changed])
            out[index] = join_fields(record[0], fixed)
            warnings.append(warning(
                FoldCheck.REGISTRY_CODE_FIELD_RESET,
                f"{ledger.path}: {record[0]} had {what}; reset to what code last wrote (code owns these fields)",
                UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_INVALID if invalid
                else UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_CHANGED, path=ledger.path, id=record[0], fields=names))
    return out


def _check_written(edit: RecordEdit, ledger: LedgerFile, flagged: Set[str],
                   violations: List[FoldViolation], by_agent: bool = False) -> bool:
    """The fields an add or update writes: declared, not code-owned, no `merged` status, and a review's date and
    result only for a record a check flagged, unless the agent writes it (`by_agent`: the agent records reviews)."""
    ok = True
    for name, value in edit.fields.items():
        spec = ledger.field(name)
        if spec is None:
            violations.append(FoldViolation(
                FoldCheck.RECORD_FIELD_UNKNOWN, f"record {edit.record_id}: {ledger.path} has no field {name!r}; "
                f"fields: {[s.name for s in ledger.fields]}"))
            ok = False
        elif name in ledger.code_fields:
            violations.append(FoldViolation(
                FoldCheck.RECORD_CODE_FIELD, f"record {edit.record_id}: {name!r} is written by code, never by the fold"))
            ok = False
        elif name == STATUS_FIELD and (value == MERGED_STATUS or merged_target(value) is not None):
            violations.append(FoldViolation(
                FoldCheck.RECORD_STATUS_INVALID, f"record {edit.record_id}: '{MERGED_STATUS}' is set by a merge edit"))
            ok = False
        elif (ledger.role is RegistryRole.REVIEW and name in REVIEW_RESULT_FIELDS and not by_agent
              and (edit.op is RecordOp.ADD or edit.record_id not in flagged)):
            violations.append(FoldViolation(
                FoldCheck.RECORD_REVIEW_BY_FOLD,
                f"record {edit.record_id}: {name!r} is recorded by the agent in the session; the fold writes it only "
                "on a record a check flagged"))
            ok = False
    return ok


def _complete(values: List[str], edit: RecordEdit, ledger: LedgerFile, violations: List[FoldViolation]) -> bool:
    """Every value valid for its field (a status present, a catalogue name present); reports the first bad one."""
    for spec, value in zip(ledger.fields, values):
        bad = not spec.accepts(value) or (ledger.role is RegistryRole.CATALOGUE and spec.name == "name" and not value)
        if bad:
            violations.append(FoldViolation(
                FoldCheck.RECORD_FIELD_INVALID,
                f"record {edit.record_id}: {spec.name!r} = {value!r} is not valid for {spec.spec_text()!r}"))
            return False
    return True


def _apply_edit(lines: List[str], ledger: LedgerFile, edit: RecordEdit, fold_date: date, seen: _Seen,
                flagged: Set[str], violations: List[FoldViolation], by_agent: bool = False) -> List[str]:
    positions = _positions(lines, ledger, edit.record_id)
    if edit.op is RecordOp.ADD:
        if positions:
            violations.append(FoldViolation(
                FoldCheck.RECORD_ADD_EXISTS, f"record {edit.record_id} already exists in {ledger.path}; use update"))
            return lines
        if not _check_written(edit, ledger, flagged, violations, by_agent):
            return lines
        values = [_initial(s, fold_date, ledger) if s.name in ledger.code_fields else edit.fields.get(s.name, _default(s))
                  for s in ledger.fields]
        if _complete(values, edit, ledger, violations):
            lines.insert(_insert_at(lines, ledger), join_fields(edit.record_id, values))
        return lines
    if not positions:
        violations.append(FoldViolation(
            FoldCheck.RECORD_UNKNOWN_ID, f"record {edit.record_id} ({edit.op.value}) is not in {ledger.path}"))
        return lines
    if ledger.append_only:
        violations.append(FoldViolation(
            FoldCheck.RECORD_APPEND_ONLY, f"record {edit.record_id}: {ledger.path} is append-only; a correction is a "
            "new row naming the row it corrects"))
        return lines
    current = _values(lines, positions[0], ledger)
    if edit.op is RecordOp.UPDATE:
        if not _check_written(edit, ledger, flagged, violations, by_agent):
            return lines
        base = current if current is not None else [
            _code_value(i, s, edit.record_id, seen, fold_date) if s.name in ledger.code_fields else ""
            for i, s in enumerate(ledger.fields)]
        values = [edit.fields.get(s.name, value) for s, value in zip(ledger.fields, base)]
        if _complete(values, edit, ledger, violations):
            lines = _replace(lines, positions, join_fields(edit.record_id, values))
        return lines
    if current is None:
        violations.append(FoldViolation(
            FoldCheck.RECORD_FIELD_INVALID, f"record {edit.record_id} does not parse; update it whole first"))
        return lines
    if edit.op is RecordOp.DEACTIVATE:
        if INACTIVE_STATUS not in ledger.statuses:
            violations.append(FoldViolation(
                FoldCheck.RECORD_STATUS_INVALID, f"record {edit.record_id}: {ledger.path} has no "
                f"'{INACTIVE_STATUS}' status"))
            return lines
        return _replace(lines, positions, join_fields(edit.record_id, _with(ledger, current, STATUS_FIELD,
                                                                             INACTIVE_STATUS)))
    return _merge(lines, ledger, edit, positions, current, violations)


def _with(ledger: LedgerFile, values: List[str], name: str, value: str) -> List[str]:
    return [value if spec.name == name else old for spec, old in zip(ledger.fields, values)]


def _number(record_id: str) -> int:
    found = _ID_NUMBER.fullmatch(record_id)
    return int(found.group(1)) if found else 0


def _merge(lines: List[str], ledger: LedgerFile, edit: RecordEdit, positions: Sequence[int], current: List[str],
           violations: List[FoldViolation]) -> List[str]:
    into = edit.into or ""
    into_positions = _positions(lines, ledger, into)
    kept = _values(lines, into_positions[0], ledger) if into_positions else None
    names = [s.name for s in ledger.fields]
    kept_status = dict(zip(names, kept)).get(STATUS_FIELD, "") if kept is not None else ""
    problem = None
    if MERGED_STATUS not in ledger.statuses:
        problem = f"{ledger.path} has no '{MERGED_STATUS}' status"
    elif merged_target(dict(zip(names, current)).get(STATUS_FIELD, "")) is not None:
        problem = f"{edit.record_id} is already merged; a merged record is never merged again"
    elif into == edit.record_id or kept is None:
        problem = f"{into} is not another readable record of {ledger.path}"
    elif merged_target(kept_status) is not None:
        problem = f"{into} is itself merged; merge into the record it was merged into"
    elif kept_status == INACTIVE_STATUS:
        problem = f"{into} is inactive; merge into a live record"
    elif _number(into) > _number(edit.record_id):
        problem = f"{into} is newer than {edit.record_id}; the older record is kept"
    if problem is not None or kept is None:
        violations.append(FoldViolation(FoldCheck.RECORD_MERGE_INVALID, f"merge {edit.record_id} into {into}: {problem}"))
        return lines
    if "aliases" in names:
        mine = dict(zip(names, current))
        aliases = [a.strip() for a in dict(zip(names, kept))["aliases"].split(ALIAS_SEPARATOR.strip()) if a.strip()]
        for name in [mine.get("name", "")] + mine["aliases"].split(ALIAS_SEPARATOR.strip()):
            name = name.strip()
            if name and name.casefold() not in {a.casefold() for a in aliases}:
                aliases.append(name)
        kept = _with(ledger, kept, "aliases", ALIAS_SEPARATOR.join(aliases))
    lines = _replace(lines, into_positions, join_fields(into, kept))
    positions = _positions(lines, ledger, edit.record_id)
    status = f"{MERGED_STATUS}{MERGED_MARK}{into}"
    return _replace(lines, positions, join_fields(edit.record_id, _with(ledger, current, STATUS_FIELD, status)))


def _review_step(lines: List[str], ledger: LedgerFile, seen: Mapping[str, Optional[Mapping[str, str]]],
                 fold_date: date) -> List[str]:
    """The Leitner step for each review recorded since the previous fold: once per item per fold."""
    out = list(lines)
    names = [s.name for s in ledger.fields]
    for index in range(len(lines)):
        record = _record_at(lines, index, ledger)
        valid = read_record_fields(record[1], ledger.fields) if record else None
        if record is None or valid is None:
            continue  # not a record, or an invalid one: reported by check_registry, stepped once repaired
        record_id, fields = record[0], dict(valid)
        result = fields["last_result"]
        before = seen.get(record_id)
        recorded = (fields["last_reviewed"], result)
        reviewed_on = parse_iso_date(fields["last_reviewed"]) or fold_date
        if (not result or reviewed_on > fold_date
                or (before is not None and (before["last_reviewed"], before["last_result"]) == recorded)):
            continue
        step = leitner_step(int(fields["box"]), int(fields["lapses"]), result, reviewed_on)
        fields.update(box=str(step.box), due=step.due.isoformat(), lapses=str(step.lapses))
        out[index] = join_fields(record_id, [fields[n] for n in names])
    return out
