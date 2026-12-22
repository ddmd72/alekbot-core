"""A project's record tools build registry lines in code (decision `project_catalogue_tool.md`; PROJECT_CHANNELS_RFC
§5.7). Pure: stdlib and domain only; the workspace service reads and writes the files.

The owner's principle (2026-12-08): the model describes the work in words and never hand-writes a strict format. A
registry record is a positional line of up to a dozen fields that the fold and the views read field by field; a model
writing it with the workspace tool miscounted fields and gave up. So two local tools write records, and this module
builds the line:
- `catalogue` writes the catalogues (role `catalogue`): the model gives the thing's name, aliases, description, the
  kind's own fields and, on update, its status; code gives the id, `first_seen` and `last_updated` (today, the owner's
  day), the starting status and `provenance` (from the run: `provenance_for`; the model only flags a member's word with
  `member_word`, and code then records `member`, on an add and on an update);
- `learning` writes Learning's `review.md` and `mistakes.md`: the model gives the meaning fields (the item and its key
  idea, a mistake's cause, what, why, approach and rule) and, on update, a review's result, a mistake's status or that
  it was seen again; code gives the id, a review item's box, due and lapses (the fold's own add), the review's date, a
  mistake's date and its times seen.

Every write runs the fold's own edit code (`project_registry.apply_record_edit`) and ends with the write-time check
(`check_written_lines`), so a line the tool writes is always one the fold reads. An add takes the next free id the way
the fold does (`project_fold_inputs.next_free_id`: quarantined ids count, none is reused); an add whose name or alias
equals a live record's (the comparison of `record_names`) writes nothing and returns that record, and so do a catalogue
add whose `ref` a live record holds and a review item already recorded word for word; a `workspace:` ref must name a
live file of the project's folder. An update changes only the fields given; its aliases join those held, repeats and the
canonical name dropped; a mistake seen again is reopened. A value's ` · ` and line breaks are normalised, never
refused.

Public interface:
    CATALOGUE_TOOL, LEARNING_TOOL (from `project_catalogue_texts`)
    GENERAL_TOOL_ROLES                                 the general record tools and the roles each writes
    record_tool_for(ledger) -> Optional[str]           which tool writes a registry (None: the workspace tool)
    tool_registries(registries, tool) -> Tuple[LedgerFile, ...]
    kind_of(ledger) -> str                             a registry's kind, its file name without `.md`
    model_fields(ledger) -> Tuple[FieldSpec, ...]      the fields the model gives
    MEMBER_PROVENANCE, MEMBER_WORD_PARAM               the provenance of, and the catalogue tool's flag for, a member's word
    provenance_for(origin) -> str
    write_record(template, ledger, text, log_text, args, *, today, provenance, live_paths) -> RecordOutcome
    drop_records_of(text, ledger, path) -> Tuple[str, List[str]]
    clean_value(value) -> str
    field_form(spec) -> str
"""
from dataclasses import dataclass
from datetime import date
from typing import Any, Collection, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from . import project_catalogue_texts as texts
from .external_task_entry import REMINDER_RUN_ORIGIN
from .playbook import WORKER_RESULT_RUN_ORIGIN
from .project_catalogue_texts import CATALOGUE_TOOL, LEARNING_TOOL
from .project_fold_inputs import next_free_id
from .project_registry import (
    ALIAS_SEPARATOR,
    REF_FIELD,
    REVIEW_RESULT_FIELDS,
    WORKSPACE_REF,
    RecordEdit,
    RecordOp,
    RegistryRecord,
    apply_record_edit,
    check_written_lines,
    read_registry,
    record_names,
)
from .project_template import (
    EMPTY_FIELD,
    FIELD_SEPARATOR,
    MERGED_MARK,
    MERGED_STATUS,
    REVIEW_CODE_FIELDS,
    STATUS_FIELD,
    FieldKind,
    FieldSpec,
    LedgerFile,
    ProjectTemplate,
    RegistryRole,
    canonical_id,
    merged_target,
)
from .voice_errand import VOICE_RUN_ORIGINS

ADD, UPDATE = RecordOp.ADD.value, RecordOp.UPDATE.value
KIND_PARAM, OP_PARAM, ID_PARAM = "kind", "op", "id"
NAME_FIELD, ALIASES_FIELD = "name", "aliases"
FIRST_SEEN, LAST_UPDATED, PROVENANCE = "first_seen", "last_updated", "provenance"
LAST_REVIEWED, LAST_RESULT = REVIEW_RESULT_FIELDS
RESULT_PARAM = "result"
ITEM_FIELD = "item"
DATE_FIELD, WHAT_FIELD, TIMES_SEEN = "date", "what", "times_seen"
SEEN_AGAIN_PARAM = "seen_again"
MISTAKE_OPEN = "open"   # the mistakes role's required status word (`project_template._ROLE_CHOICES`)

OWNER_PROVENANCE = "owner"
MEMBER_PROVENANCE = "member"                           # another channel member's word, when the model says so
MEMBER_WORD_PARAM = "member_word"
CHAT_ORIGIN = "chat"                                   # the owner's own interactive turn (`ConversationHandler`)
EMAIL_REVIEW_ORIGIN = "background:daily_email_review"  # `notify`'s origin of the daily email review's run
_NAMED_ORIGINS: Mapping[str, str] = {
    WORKER_RESULT_RUN_ORIGIN: "worker",
    REMINDER_RUN_ORIGIN: "reminder",
    EMAIL_REVIEW_ORIGIN: "email",
}

# The host's general record tools and the roles each writes. A type's own record tool is the type's to declare
# (`TypePackage.tool_roles`); the composed template's ledgers carry it (`LedgerFile.tool`, COACHING_PLATFORM_RFC §6.2
# row 9), so the host names no type's tool.
GENERAL_TOOL_ROLES: Mapping[str, FrozenSet[RegistryRole]] = {
    CATALOGUE_TOOL: frozenset({RegistryRole.CATALOGUE}),
    LEARNING_TOOL: frozenset({RegistryRole.REVIEW, RegistryRole.MISTAKES}),
}
# The fields code writes, by role; the model never gives them.
_CODE_FIELDS: Mapping[RegistryRole, FrozenSet[str]] = {
    RegistryRole.CATALOGUE: frozenset({FIRST_SEEN, LAST_UPDATED, PROVENANCE}),
    RegistryRole.REVIEW: frozenset({*REVIEW_CODE_FIELDS, *REVIEW_RESULT_FIELDS}),
    RegistryRole.MISTAKES: frozenset({DATE_FIELD, TIMES_SEEN}),
}
# The field an add cannot do without, by role.
_REQUIRED_ON_ADD: Mapping[RegistryRole, Tuple[str, str]] = {
    RegistryRole.CATALOGUE: (NAME_FIELD, texts.REASON_NAME_MISSING),
    RegistryRole.REVIEW: (ITEM_FIELD, texts.REASON_ITEM_MISSING),
    RegistryRole.MISTAKES: (WHAT_FIELD, texts.REASON_WHAT_MISSING),
}
_RESERVED_PARAMS = frozenset({KIND_PARAM, OP_PARAM, ID_PARAM, MEMBER_WORD_PARAM})


@dataclass(frozen=True)
class RecordOutcome:
    """What a record tool call did: the registry's text (unchanged when nothing was written), the tool's result line,
    and the record's id and line when one was written."""

    text: str
    message: str
    written: bool = False
    record_id: Optional[str] = None
    line: Optional[str] = None


# --- which tool, which fields ------------------------------------------------------------------------------------------

def record_tool_for(ledger: LedgerFile) -> Optional[str]:
    """The record tool that writes this registry: the type's own tool the ledger carries (`LedgerFile.tool`), else the
    general tool of its role; None for one the workspace tool still writes (a chronology)."""
    if ledger.tool is not None:
        return ledger.tool
    return next((tool for tool, roles in GENERAL_TOOL_ROLES.items() if ledger.role in roles), None)


def tool_registries(registries: Sequence[LedgerFile], tool: str) -> Tuple[LedgerFile, ...]:
    """The registries `tool` writes, in the template's order."""
    return tuple(ledger for ledger in registries if record_tool_for(ledger) == tool)


def kind_of(ledger: LedgerFile) -> str:
    """A registry's kind as the tools name it: its file name without `.md` (`materials`, `review`)."""
    return ledger.path.removesuffix(".md")


def model_fields(ledger: LedgerFile) -> Tuple[FieldSpec, ...]:
    """The fields the model gives, in the line's order: every field but code's and the status (a parameter of its own)
    and a field whose name a tool parameter already takes."""
    code = _CODE_FIELDS.get(ledger.role, frozenset()) if ledger.role is not None else frozenset()
    return tuple(spec for spec in ledger.fields
                 if spec.name not in code and spec.name != STATUS_FIELD and spec.name not in _RESERVED_PARAMS)


def provenance_for(origin: str) -> str:
    """Whose word a record written in this run rests on, from the run's origin: the owner on his own turn and on his
    request in a call; `worker`, `reminder` and `email` for a delivered task, a reminder and the email review; any
    other run by its origin's name."""
    if origin == CHAT_ORIGIN or origin in VOICE_RUN_ORIGINS:
        return OWNER_PROVENANCE
    if origin in _NAMED_ORIGINS:
        return _NAMED_ORIGINS[origin]
    name = origin.split(":", 1)[1] if ":" in origin else origin
    return clean_value(name) or "unknown"


# --- values ------------------------------------------------------------------------------------------------------------

def clean_value(value: Any) -> str:
    """A value as one field holds it: every run of spaces and line breaks one space, the field separator ` · ` a dash,
    a leading or trailing `·` dropped; `-` alone is empty, as it reads back."""
    text = " ".join(str(value).split()).replace(FIELD_SEPARATOR, " - ").strip().strip("·").strip()
    return "" if text == EMPTY_FIELD else text


def _given(value: Any) -> bool:
    """Whether a tool argument carries something (a model may send every declared parameter, empty)."""
    if value is None or value is False:
        return False
    if isinstance(value, (list, tuple)):
        return any(_given(v) for v in value)
    return str(value).strip() != ""


def field_form(spec: FieldSpec) -> str:
    """How a value of the field is written, in words (a parameter's description, a refusal)."""
    if spec.kind is FieldKind.DATE:
        return "a date, year-month-day in digits"
    if spec.kind is FieldKind.INT:
        return "a whole number in digits"
    if spec.kind is FieldKind.CADENCE:
        return "a repeat interval: a whole number followed at once by d, w or m"
    if spec.kind is FieldKind.CHOICE:
        return "one of " + ", ".join(c for c in spec.choices if c != MERGED_STATUS)
    return "one line of text"


def _aliases(raw: Any) -> List[str]:
    items = raw if isinstance(raw, (list, tuple)) else [raw]
    return [clean_value(item) for item in items if _given(item)]


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


def _joined_aliases(held: Sequence[str], added: Sequence[str], canonical: str) -> str:
    """The aliases field: the held names then the added ones, each once (case and spaces ignored), the canonical name
    dropped."""
    out: List[str] = []
    seen = {_key(canonical)}
    for name in [*held, *added]:
        if name and _key(name) not in seen:
            seen.add(_key(name))
            out.append(name)
    return ALIAS_SEPARATOR.join(out)


def _held_aliases(fields: Mapping[str, str]) -> List[str]:
    text = fields.get(ALIASES_FIELD, "")
    return [part.strip() for part in text.replace(",", ";").split(";") if part.strip()]


# --- the write ---------------------------------------------------------------------------------------------------------

class _Refused(Exception):
    """A request the tool answers with nothing written; carries the reason."""


@dataclass(frozen=True)
class _Request:
    op: str
    record_id: Optional[str]
    fields: Dict[str, str]
    aliases: List[str]
    status: Optional[str]
    result: Optional[str]
    seen_again: bool
    member_word: bool = False


def write_record(template: ProjectTemplate, ledger: LedgerFile, text: str, log_text: str, args: Mapping[str, Any], *,
                 today: date, provenance: str, live_paths: Optional[Collection[str]]) -> RecordOutcome:
    """One add or update of a record of `ledger` (a registry of `template`; `text` its current text, `log_text` the
    project's `log.md`, for the quarantined ids) from a record tool's arguments. `live_paths`: the live files of the
    project's folder, against which a `workspace:` ref is checked (None: not checked). Never raises for the model's
    input: a refusal is an outcome with nothing written."""
    try:
        request = _parse(ledger, args)
        records = read_registry(text, ledger)
        if request.op == ADD:
            record_id = next_free_id(template, ledger, text, log_text)
            fields = _add_fields(ledger, request, records, today, provenance, live_paths)
            edit = RecordEdit(RecordOp.ADD, record_id, fields)
        else:
            record_id, fields = _update_fields(ledger, request, records, today, live_paths)
            edit = RecordEdit(RecordOp.UPDATE, record_id, fields)
    except _Refused as refusal:
        return RecordOutcome(text=text, message=texts.refused(str(refusal)))
    new_text, violations = apply_record_edit(text, ledger, edit, today)
    problems = [v.detail for v in violations] or check_written_lines(text, new_text, ledger)
    if problems:
        return RecordOutcome(text=text, message=texts.refused(texts.reason_not_read_back(problems)))
    line = next((r.line.strip() for r in read_registry(new_text, ledger) if r.record_id == edit.record_id), "")
    return RecordOutcome(text=new_text, message=texts.written(request.op, edit.record_id, ledger.path, line),
                         written=True, record_id=edit.record_id, line=line)


def _parse(ledger: LedgerFile, args: Mapping[str, Any]) -> _Request:
    op = clean_value(args.get(OP_PARAM) or "").lower()
    if op not in (ADD, UPDATE):
        raise _Refused(texts.REASON_OP)
    role = ledger.role
    own = {spec.name: spec for spec in model_fields(ledger)}
    takes = set(own)
    if ledger.field(STATUS_FIELD) is not None:
        takes.add(STATUS_FIELD)
    if role is RegistryRole.REVIEW:
        takes.add(RESULT_PARAM)
    if role is RegistryRole.MISTAKES:
        takes.add(SEEN_AGAIN_PARAM)
    for name, value in args.items():
        if name not in _RESERVED_PARAMS and name not in takes and _given(value):
            raise _Refused(texts.reason_not_a_field(name, kind_of(ledger), sorted(takes)))
    fields: Dict[str, str] = {}
    for name, spec in own.items():
        if name == ALIASES_FIELD or args.get(name) is None:
            continue
        value = clean_value(args[name])
        if spec.kind is FieldKind.CHOICE:
            value = value.lower()
        if value and not spec.accepts(value):
            raise _Refused(texts.reason_invalid(name, field_form(spec)))
        if value:   # an empty value is not given: an update changes only what it names
            fields[name] = value
    aliases = _aliases(args.get(ALIASES_FIELD)) if ALIASES_FIELD in own else []
    for alias in aliases:
        if "," in alias or ";" in alias:
            raise _Refused(texts.reason_alias_split(alias))
    status = _choice(ledger, STATUS_FIELD, args.get(STATUS_FIELD))
    result = _choice(ledger, LAST_RESULT, args.get(RESULT_PARAM), name=RESULT_PARAM) \
        if role is RegistryRole.REVIEW else None
    seen_again = role is RegistryRole.MISTAKES and str(args.get(SEEN_AGAIN_PARAM)).strip().lower() == "true"
    member_word = role is RegistryRole.CATALOGUE and args.get(MEMBER_WORD_PARAM) is True   # a real boolean only
    record_id = clean_value(args.get(ID_PARAM) or "").upper() or None
    if op == ADD:
        if status is not None:
            raise _Refused(texts.REASON_STATUS_ON_ADD)
        if result is not None:
            raise _Refused(texts.REASON_RESULT_ON_ADD)
        if seen_again:
            raise _Refused(texts.REASON_SEEN_AGAIN_ON_ADD)
    return _Request(op=op, record_id=canonical_id(record_id) if record_id else None, fields=fields, aliases=aliases,
                    status=status, result=result, seen_again=seen_again, member_word=member_word)


def _choice(ledger: LedgerFile, field_name: str, raw: Any, *, name: Optional[str] = None) -> Optional[str]:
    """A choice parameter's word (status, a review's result), or None when not given; `merged` is the fold's."""
    if not _given(raw):
        return None
    spec = ledger.field(field_name)
    choices = [c for c in (spec.choices if spec is not None else ()) if c != MERGED_STATUS]
    value = clean_value(raw).lower()
    if value.split(MERGED_MARK)[0].strip() == MERGED_STATUS:
        raise _Refused(texts.reason_merged_status(choices))
    if value not in choices:
        raise _Refused(texts.reason_invalid(name or field_name, "one of " + ", ".join(choices)))
    return value


def _check_ref(ledger: LedgerFile, fields: Dict[str, str], live_paths: Optional[Collection[str]]) -> None:
    """A `ref` given as a project path is a workspace ref; a workspace ref names a live file of the project's folder."""
    ref = fields.get(REF_FIELD)
    if not ref or ledger.field(REF_FIELD) is None:
        return
    if ref.startswith("projects/"):
        ref = fields[REF_FIELD] = WORKSPACE_REF + ref
    if ledger.role is RegistryRole.CATALOGUE and ref.startswith(WORKSPACE_REF) and live_paths is not None:
        if ref[len(WORKSPACE_REF):].strip() not in set(live_paths):
            raise _Refused(texts.reason_ref_missing(ref))


def _live(records: Sequence[RegistryRecord]) -> List[RegistryRecord]:
    return [r for r in records if r.fields is not None and merged_target(r.fields.get(STATUS_FIELD, "")) is None]


def _add_fields(ledger: LedgerFile, request: _Request, records: Sequence[RegistryRecord], today: date,
                provenance: str, live_paths: Optional[Collection[str]]) -> Dict[str, str]:
    role = ledger.role
    fields = dict(request.fields)
    required, reason = _REQUIRED_ON_ADD[role] if role is not None and role in _REQUIRED_ON_ADD else ("", "")
    if required and not fields.get(required):
        raise _Refused(reason)
    if role is RegistryRole.CATALOGUE:
        fields[ALIASES_FIELD] = _joined_aliases([], request.aliases, fields[NAME_FIELD])
        mine = set(record_names(fields))
        for record in _live(records):
            if mine & set(record_names(record.fields or {})):
                shared = next(n for n in [fields[NAME_FIELD], *request.aliases] if _key(n) in
                              set(record_names(record.fields or {})))
                raise _Refused(texts.reason_duplicate(shared, record.record_id, ledger.path, record.line.strip()))
        _check_ref(ledger, fields, live_paths)
        ref = fields.get(REF_FIELD, "").strip()
        for record in _live(records) if ref else ():
            if (record.fields or {}).get(REF_FIELD, "").strip() == ref:
                raise _Refused(texts.reason_duplicate_ref(ref, record.record_id, ledger.path, record.line.strip()))
        fields.update({FIRST_SEEN: today.isoformat(), LAST_UPDATED: today.isoformat(),
                       PROVENANCE: MEMBER_PROVENANCE if request.member_word else provenance})
    elif role is RegistryRole.REVIEW:
        for record in records:
            if record.fields is not None and _key(record.fields.get(ITEM_FIELD, "")) == _key(fields[ITEM_FIELD]):
                raise _Refused(texts.reason_duplicate_item(record.record_id, ledger.path, record.line.strip()))
    elif role is RegistryRole.MISTAKES:
        _check_ref(ledger, fields, live_paths)
        fields.update({DATE_FIELD: today.isoformat(), TIMES_SEEN: "1"})
    return {name: value for name, value in fields.items() if ledger.field(name) is not None}


def _update_fields(ledger: LedgerFile, request: _Request, records: Sequence[RegistryRecord], today: date,
                   live_paths: Optional[Collection[str]]) -> Tuple[str, Dict[str, str]]:
    record_id = request.record_id
    if record_id is None:
        raise _Refused(texts.REASON_ID_MISSING)
    record = next((r for r in records if r.record_id == record_id), None)
    if record is None:
        raise _Refused(texts.reason_unknown_id(record_id, ledger.path))
    if record.fields is None:
        raise _Refused(texts.reason_unreadable(record_id, ledger.path))
    target = merged_target(record.fields.get(STATUS_FIELD, ""))
    if target is not None:
        raise _Refused(texts.reason_merged(record_id, target))
    fields = dict(request.fields)
    if ledger.role is RegistryRole.CATALOGUE and (request.aliases or NAME_FIELD in fields):
        canonical = fields.get(NAME_FIELD) or record.fields.get(NAME_FIELD, "")
        if not canonical:
            raise _Refused(texts.REASON_NAME_MISSING)
        fields[ALIASES_FIELD] = _joined_aliases(_held_aliases(record.fields), request.aliases, canonical)
    if REF_FIELD in fields and fields[REF_FIELD] != record.fields.get(REF_FIELD, ""):
        _check_ref(ledger, fields, live_paths)
    if request.status is not None:
        fields[STATUS_FIELD] = request.status
    if request.result is not None:
        fields.update({LAST_RESULT: request.result, LAST_REVIEWED: today.isoformat()})
    if request.seen_again:
        held = record.fields.get(TIMES_SEEN, "")
        fields[TIMES_SEEN] = str((int(held) if held.isdigit() else 1) + 1)
        fields[STATUS_FIELD] = MISTAKE_OPEN   # a repeat: the prevention did not hold, and only open ones recur
    if not fields:
        raise _Refused(texts.REASON_NOTHING_GIVEN)
    if ledger.role is RegistryRole.CATALOGUE:
        fields[LAST_UPDATED] = today.isoformat()
        if request.member_word:
            fields[PROVENANCE] = MEMBER_PROVENANCE
    return record_id, {name: value for name, value in fields.items() if ledger.field(name) is not None}


# --- a deleted file's records ----------------------------------------------------------------------------------------

def drop_records_of(text: str, ledger: LedgerFile, path: str) -> Tuple[str, List[str]]:
    """`text` without every record of `ledger` whose ref is `workspace:<path>` (a file just deleted), and their ids. The
    fold keeps such a record removed (`project_registry.gone_file_ids`). A registry with no `ref` field is unchanged."""
    if ledger.field(REF_FIELD) is None:
        return text, []
    gone = {r.record_id for r in read_registry(text, ledger)
            if r.fields is not None and r.fields.get(REF_FIELD, "").strip() == f"{WORKSPACE_REF}{path}"}
    if not gone:
        return text, []
    pattern = ledger.record_pattern()
    kept = [line for line in text.split("\n") if (m := pattern.fullmatch(line)) is None or m.group(1) not in gone]
    return "\n".join(kept), sorted(gone, key=lambda i: (len(i), i))
