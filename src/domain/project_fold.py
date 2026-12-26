"""The fold of a project session (PROJECT_CHANNELS_RFC §5.5): the model's output, the state merge and the post-fold
checks. Pure: stdlib only, no I/O; nothing here calls a model or writes a file.

Why the checks exist: a model that rewrites a state document whole loses detail abruptly ("context collapse"), so the
fold never rewrites `state.md` as a whole. It names new text for the regenerated sections and edits items by stable id;
code builds the new `state.md` from the template's section list and refuses a result that lost structure. A failed
check is fed back to the model once, then the fold fails and nothing is written.

Flow: `parse_fold_output` (the fold JSON, `json.loads`, ValueError on bad JSON or shape — no regex fallback) ->
`apply_fold` (merge + every check) -> `FoldApplication` (the new `state.md`, the log lines to append, the violations,
the warnings; empty violations = pass). `check_state` is the structural part alone (headings, size, item caps, item
homes), usable on any `state.md`, e.g. a template's skeleton. `section_body` and `replace_section_body` read and
replace one section's body by the same reading of the document (the owner's save of the Brief).

The owner texts. The fold never writes the Brief or `rules.md`; `owner_drafts` (`project_owner_text`) carries what it
proposes for them, parsed here with the rest of the output and left out of the merge: code sends each to the owner after
the cut (`project_fold_task`).

The thread. `thread` (optional: the token that asks for it ships after the code) says where the conversation stopped;
the merge leaves it alone, the cut stores it for the next generation, whose history opens with it
(`project_thread_note`). Over `THREAD_MAX_CHARS` it is a violation, since it is sent with every message of that
generation.

The awaiting-answers list. `awaiting_answers_outcomes` (optional, as `thread`) is the fold's verdict on the open entries of the agent's awaiting-answers list
(`project_awaiting_answers`): `{id, outcome, note?}` by entry id. The merge and every file ignore it; `project_fold_task` applies
it after the files landed (code closes the entries and cancels their check reminders). Nothing of the log enters
`state.md`, `log.md` or the registries.

The type's records. `type_writes` (optional) is what the fold asks to be written to the records of the project's type, a
list of items `{turn, kind, quote, why, …}` (`FoldWrite`). Only a type that writes its records at the fold reads it
(`project_fold_task`); the merge and every file ignore it. A record is never worth a fold, so nothing in this key is an
error: an item of another shape is dropped and counted (`parse_type_writes`), and the rest of the answer stands.

Violations versus warnings. A violation blocks the fold: it is something the fold output did, or a structure the new
`state.md` must not have. A defect already in the OLD `state.md` (someone edited the file) never blocks: the fold could
not fix it and would fail forever. The merge repairs it without losing text and reports it as a warning:
- a line that looks like a template heading but is not exact (`### Topic plan`, `##Topic plan`, `## topic plan`) is
  read as that heading and written back exact;
- a template heading repeated: the repeat's lines join the first block of that heading (itemised, owner-only); the
  repeat of a regenerated section is replaced with it;
- an item line under another itemised section's heading moves to its own section (one home per id);
- an item id at the start of a line of an old regenerated section that is not an item of the new state (that text is
  replaced by design, so the id would leave unnoticed).

The state merge, by section class (`project_template.SectionClass`):
- regenerated: the body is replaced by the fold's text for that heading. A regenerated section the fold left out, or
  gave only whitespace, is a violation: it is rewritten at every fold, and "nothing" is said in words ("Nothing due."),
  which also tells the next session the section was considered. A section with `max_lines` (the core's Next step: a
  Now list of at most three) whose text holds more non-blank lines is a violation too;
- itemised: item lines (one per item, the id first after an optional `- `/`* ` bullet: `T07 · topic · status`) are
  merged by id in place — `add` appends after the last item, `update` replaces the line, `retire` removes every line
  of that id and records one `[retired]` log line per removed line, dated with the fold's date, whose text is the
  removed item (`T07 rest`); other lines of the section are kept and count for nothing;
- owner-only: untouched.
Text before the first heading and sections the template does not name are kept, each after the template section it
followed, except a section a module brings that the template no longer holds (`dropped_headings`: left over from a
detached module), which is dropped and whose lines count for nothing. A template section missing from the old state is
re-created (empty unless the fold fills it).

The id set. An item id counts wherever it leads a line outside the regenerated sections (itemised, owner-only, unnamed
sections, the text before the first heading), so text moved out of an itemised section by a broken heading is still
seen. Regenerated sections are left out on purpose: their text is replaced at every fold, so an id the model once wrote
there (a plan for an item not yet added) would otherwise "vanish" at the next fold and fail it with no edit that could
satisfy the check; such ids are reported as warnings instead.

Only code writes `[retired]` lines; a model log line dated outside the session (by default: other than the fold's date)
is a violation. A log entry is a line in the template's format or an object `{date, tag, text}` (`LogEntry`), which
code renders in that format (`render_log`) before any check reads it, so the format is never the model's to get wrong;
the tag and the date range are checked on the rendered line as on any other.

The shape is code's where code can hold it. An item's `text` is the line after its id: a copy of its own id the model
put at its start (`D3 · …`) is taken off when the output is parsed, not refused. Known limit: an id retired in an EARLIER fold can be added again unless the caller passes the ids
retired so far (`retired_ids`, read from the log history; the fold runner owns that read).

Types and modules (§5.7, slice C1). A composed template (`project_composition`) adds, and the fold applies:
- `status`: the status the fold proposes, one of the template's `status_values` (required when it has any); code
  shows it in the Passport. A template whose coaching programme keeps the status (`status_owner`, COACHING_PLATFORM_RFC
  §5.4.5) carries the Passport's line through instead: the fold proposes none (one that differs from the line is a
  `status_unknown` violation), and only the owner's closing fold sets it;
- code views: a regenerated section with a `view` is written by code after the merge (`project_views`: Passport, Due
  per type, Case's Gaps, Recurring mistakes); the model's `sections` may not carry it;
- `records`: edits of the registries by id (`project_registry`), with their repairs and checks; the new texts come back
  in `FoldApplication.registry_texts`;
- `appends`: lines appended to the type's notes (`<notes_folder>/<subject>.md`: a Goal's notes, an Area's topic
  notes), which code never rewrites; they come back in `FoldApplication.appends`, each note's batch led by one line
  with the fold's date (`NOTE_BATCH_STAMP`), so every point a note holds is dated by the batch it came in;
- a retire edit may carry a `reason`, written into its `[retired]` log line; retiring a decision (`D`) or an item of
  the agent's Agenda (`AG`) requires one, and a `superseded by D<n>` in it must name a decision of the new state;
- a decision item is `decision · since:date · basis` (`project_composition.DECISION_FIELDS`). Its basis is grounded:
  either `accepted your proposal: <its wording>` (the owner's yes to a proposal of the agent's) or the owner's own
  words in quotation marks, each quote found (whitespace, case and quote marks normalised) in an owner turn of the
  folded session (`owner_turns`; not checked when the caller has none to give). A session with no owner turn changes
  no decision's basis. An update that keeps the item's basis is not checked again. Every added decision has a
  `[decision]` log line naming its id. A decision line written before decisions had fields holds the decision alone
  and stays valid as it is: it is never reported unreadable, and an update gives it its fields;
- the item lines of a section with declared `fields` parse in them: an added or updated one is a violation, an old
  one the fold left alone a warning;
- the notes hub: in a template with a notes folder, every item of a section with a `note` field (Goal's Notes, Area's
  Topics) links a note that exists or is appended to now;
- materials: a catalogue record with a `ref` field whose ref is `workspace:<path>`, new or changed since the previous
  fold, names a file of the project's folder that exists (`project_paths`; not checked when the caller has none);
- the type checks: Case — a new chronology
  row that `contradicts` another needs a `[contradiction]` log line naming it; any `[contradiction]` log line is
  also a warning (a Work's canon contradiction is flagged, never resolved). A Work's own files are out of the fold's
  reach by construction: it writes `state.md`, `log.md`, the registries and the notes folder only;
- the shrink warning: after a session of `SHRINK_MIN_TURNS` turns or more, a regenerated section the model rewrote
  from `SHRINK_MIN_CHARS` characters or more down to under `SHRINK_KEEP_PERCENT` percent of its length (whole
  rewrites lose detail; durable knowledge belongs in items or registries).
Templates without these (the B1 shape) behave exactly as before.

The module holds several small types of one concept (the fold) on purpose, waiving the one-public-class rule.
"""
import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date
from enum import Enum
from typing import Any, Callable, Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union

from .project_awaiting_answers import ASK_ID_PREFIX, TEXT_MAX_CHARS, AskOutcome, AskVerdict
from .project_checks import FoldCheck as FoldCheck
from .project_checks import FoldViolation as FoldViolation
from .project_checks import warning
from .project_owner_text import OwnerTextProposal, parse_owner_drafts
from .project_thread_note import THREAD_MAX_CHARS
from .ui_messages import UIMessage
from .project_registry import (
    REF_FIELD,
    WORKSPACE_REF,
    RecordEdit,
    RegistryInput,
    apply_registries,
    chronology_references,
    parse_record_edits,
    read_registry,
)
from .project_quote_span import closest_span, quoted
from .project_template import (
    EMPTY_FIELD,
    FIELD_SEPARATOR,
    CODE_ONLY_TAGS,
    MODE_TAG,
    QUARANTINED_TAG,
    RETIRED_TAG,
    SECTION_HEADING_PREFIX,
    SUBPROJECT_TAG,
    CodeView,
    ProjectTemplate,
    ProjectType,
    RegistryRole,
    SectionClass,
    StateSection,
    breaks_fields,
    canonical_id,
    is_canonical_id,
    parse_iso_date,
    read_fields,
    split_fields,
)
from .subproject import SUBPROJECT_ID
from .project_views import (
    DEFAULT_LEECH_LAPSES,
    DEFAULT_REVIEW_WINDOW_DAYS,
    PassportFacts,
    Record,
    chronology_gaps,
    due_entries,
    render_due,
    render_gaps,
    render_passport,
    render_recurring_mistakes,
)

_ITEM_ID = re.compile(r"[A-Z]{1,3}\d+")
_FOLD_KEYS = ("sections", "items", "log", "keep", "off_topic")
_OPTIONAL_FOLD_KEYS = ("status", "records", "appends", "owner_drafts", "thread", "awaiting_answers_outcomes",
                       "subprojects", "type_writes")
TYPE_WRITES = "type_writes"
TYPE_WRITES_MAX = 20                # the items of one answer that rest on a turn; a lesson brings a handful
RECORD_WRITES_MAX = 60              # those that put a record right: above the gaps one fold is shown
TYPE_WRITE_QUOTE_MAX = 300          # a quote longer than this is a retelling, and is dropped
_TYPE_WRITE_KEYS = ("turn", "kind", "quote", "why")
_RECORD = "record"
_CHILD_FOLD_KEYS = ("sections", "items", "status")
_HEADING_LIKE = re.compile(r"\s*#+\s*(.*?)[\s#]*")
# Every line boundary str.splitlines knows except "\n": a model text with one would split differently in a reader.
_OTHER_LINE_BREAKS = re.compile("[\r\v\f\x1c\x1d\x1e\x85\u2028\u2029]")
# A basis's own ` · `, as stored (`_kept`).
_KEPT_SEPARATOR = FIELD_SEPARATOR[:-1] + "\u00a0"
_SUPERSEDED_BY = re.compile(r"\b(?i:superseded\s+by)\s+(D\d+)\b")
DECISION_PREFIX = "D"
_DECISION_ID = re.compile(r"D\d+")
# The agent's own Agenda (Goal and Area): its moves to make later. A retired move says why (made, or no longer
# applying), so the log shows what became of each.
AGENDA_PREFIX = "AG"
CONTRADICTION_TAG = "contradiction"
DECISION_TAG = "decision"
ACCEPTED_PROPOSAL = "accepted your proposal:"
BASIS_FIELD = "basis"
HUB_NOTE_FIELD = "note"
NOTE_BATCH_STAMP = "### {date} (fold)"
# The owner's words quoted in a decision's basis: straight, curly, guillemet or low-high quotation marks.
_QUOTED = re.compile(r'"([^"]+)"|\u201c([^\u201d]+)\u201d|\u00ab([^\u00bb]+)\u00bb'
                     r'|\u201e([^\u201c\u201d]+)[\u201c\u201d]')
_QUOTE_MARKS = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})
SHRINK_MIN_TURNS = 20
SHRINK_MIN_CHARS = 300
SHRINK_KEEP_PERCENT = 40
# The section each type's Due view reads (project_template checks a typed template has it).
_DUE_SOURCE: Mapping[ProjectType, str] = {ProjectType.GOAL: "MS", ProjectType.CASE: "DL", ProjectType.AREA: "RC"}
# The waits a type's Due view also lists on their chase day: a Goal's Waiting for (the owner's own commitments too).
_DUE_WAITS: Mapping[ProjectType, str] = {ProjectType.GOAL: "WF"}


class ItemOp(str, Enum):
    """An edit of one item of an itemised section."""

    ADD = "add"
    UPDATE = "update"
    RETIRE = "retire"


@dataclass(frozen=True)
class BasisRef:
    """A decision's basis as the model points at it: the owner turn it rests on (its number in `turns`) and the words
    the model quotes from it. Code writes the turn's own words in its place (`project_quote_span`)."""

    turn: int
    quote: str


FieldValue = Union[str, BasisRef]


@dataclass(frozen=True)
class ItemEdit:
    """One item edit by stable id; `text` is the item line after the id (None for `retire`, and for an edit given as
    `fields` until `render_items` writes it); `fields` the item's field values by name, which code renders into `text`
    in the template's order; `reason` is a retire's reason (None for add and update)."""

    op: ItemOp
    item_id: str
    text: Optional[str] = None
    reason: Optional[str] = None
    fields: Optional[Mapping[str, FieldValue]] = None


@dataclass(frozen=True)
class LogEntry:
    """A log line the model gave as its parts (`{"date", "tag", "text"}`); `render_log` renders it in the template's
    line format."""

    day: date
    tag: str
    text: str


LogLine = Union[str, LogEntry]


def render_log(entries: Sequence[LogLine], template: ProjectTemplate) -> Tuple[str, ...]:
    """The fold's log entries as lines of the template's format: a line as given, an entry rendered."""
    line_format = template.log_line_format
    return tuple(e if isinstance(e, str) else line_format.render(e.day, e.tag, e.text) for e in entries)


@dataclass(frozen=True)
class ChildFold:
    """The fold's part for one subproject (`FoldOutput.subprojects`, by child id): the regenerated section texts of the
    child's state file, its item edits and the status it proposes. A child has no log, no turns to keep and no
    registries of its own: the log lines, the kept turns and the notes are the project's, in the parent's part."""

    sections: Mapping[str, str]
    items: Tuple[ItemEdit, ...]
    status: Optional[str] = None


@dataclass(frozen=True)
class FoldWrite:
    """One item of `type_writes`, the records the fold's answer asks for: its `place` in the list (from 1), the number of
    the `turn` it rests on, its `kind`, a word of the type's, the exact words it quotes from that turn, the reason, and
    every other key of the item as it was sent (`fields`), which only the type reads. An item that puts right what is on
    record names that instead (`record`, the name the type gave it in the request) and rests on no turn: its `turn` is 0 and its
    `quote` empty. The host has checked the shape and nothing more (`parse_type_writes`)."""

    place: int
    turn: int
    kind: str
    quote: str
    why: str
    fields: Mapping[str, Any] = field(default_factory=dict)
    record: str = ""


@dataclass(frozen=True)
class FoldOutput:
    """The fold JSON: regenerated section texts by heading, item edits, log lines, kept and off-topic turn numbers;
    and for a typed template the proposed status, the registry edits and the lines appended to notes by path; the
    owner texts it proposes (`owner_drafts`), which the merge never applies; and `thread`, where the conversation
    stopped, which the cut stores for the next generation's history (None: none written, as before the field)."""

    sections: Mapping[str, str]
    items: Tuple[ItemEdit, ...]
    log: Tuple[LogLine, ...]       # read through `render_log`, which renders the entries given as objects
    keep: Tuple[int, ...]
    off_topic: Tuple[int, ...]
    status: Optional[str] = None
    records: Tuple[RecordEdit, ...] = ()
    appends: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    owner_drafts: Tuple[OwnerTextProposal, ...] = ()
    thread: Optional[str] = None
    awaiting_answers_outcomes: Tuple[AskVerdict, ...] = ()   # the sweep of the awaiting-answers list; applied by the fold task, not the merge
    subprojects: Mapping[str, ChildFold] = field(default_factory=dict)   # the parts of a family's fold, by child id
    type_writes: Tuple[FoldWrite, ...] = ()             # what it asks of the type's records; written by the fold task, not the merge
    type_writes_dropped: int = 0                        # the items of another shape, for the log


@dataclass(frozen=True)
class FoldApplication:
    """The result of applying a fold: the new `state.md`, the log lines to append (the fold's, then the retired
    lines code wrote), every violation, and the defects of the old state the merge repaired (`warnings`, which never
    block); the new text of each registry that changed, the lines to append per note, and the proposed status. Write
    nothing unless `violations` is empty."""

    state_text: str
    log_lines: Tuple[str, ...]
    violations: Tuple[FoldViolation, ...] = field(default=())
    warnings: Tuple[FoldViolation, ...] = field(default=())
    registry_texts: Mapping[str, str] = field(default_factory=dict)
    appends: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    status: Optional[str] = None
    child_states: Mapping[str, str] = field(default_factory=dict)      # the new state file of each folded subproject
    child_statuses: Mapping[str, str] = field(default_factory=dict)    # the status each folded subproject now has

    @property
    def ok(self) -> bool:
        return not self.violations


def parse_fold_output(raw: str) -> FoldOutput:
    """The fold JSON as a `FoldOutput`; raises ValueError on invalid JSON or any shape error, naming the field."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"fold output is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("fold output: must be a JSON object")
    for key in _FOLD_KEYS:
        if key not in data:
            raise ValueError(f"fold output: '{key}' is required")
    for key in data:
        if key not in _FOLD_KEYS and key not in _OPTIONAL_FOLD_KEYS:
            raise ValueError(f"fold output: unknown field '{key}'")
    writes, dropped = parse_type_writes(data.get(TYPE_WRITES))
    return FoldOutput(sections=_parse_sections(data["sections"]), items=_parse_items(data["items"]),
                      log=_parse_log(data["log"]), keep=_parse_turns(data["keep"], "keep"),
                      off_topic=_parse_turns(data["off_topic"], "off_topic"),
                      status=_parse_status(data["status"]) if "status" in data else None,
                      records=parse_record_edits(data["records"]) if "records" in data else (),
                      appends=_parse_appends(data["appends"]) if "appends" in data else {},
                      owner_drafts=parse_owner_drafts(data["owner_drafts"]) if "owner_drafts" in data else (),
                      thread=parse_thread(data["thread"]) if "thread" in data else None,
                      awaiting_answers_outcomes=(parse_awaiting_answers_outcomes(data["awaiting_answers_outcomes"])
                                        if "awaiting_answers_outcomes" in data else ()),
                      subprojects=_parse_subprojects(data["subprojects"]) if "subprojects" in data else {},
                      type_writes=writes, type_writes_dropped=dropped)


def parse_type_writes(raw: Any) -> Tuple[Tuple[FoldWrite, ...], int]:
    """The fold's `type_writes` as items, and how many were dropped: an item is an object with a turn number and three
    texts that say something, its quote at most `TYPE_WRITE_QUOTE_MAX` characters, and it is one of the first
    `TYPE_WRITES_MAX`; or one that names a `record`, with a kind and a reason, among the first `RECORD_WRITES_MAX` of those.
    The two are counted apart, so that old gaps never push out what a talk showed. Its other keys are the type's to read.
    Never raises; a value that is no list is one dropped item."""
    if raw is None:
        return (), 0
    if not isinstance(raw, list):
        return (), 1
    left = {False: TYPE_WRITES_MAX, True: RECORD_WRITES_MAX}
    found = []
    for place, item in enumerate(raw, start=1):
        of_record = isinstance(item, dict) and isinstance(item.get(_RECORD), str) and bool(item[_RECORD].strip())
        left[of_record] -= 1
        write = _record_write(place, item) if of_record else _type_write(place, item)
        if write is not None and left[of_record] >= 0:
            found.append(write)
    return tuple(found), len(raw) - len(found)


def _record_write(place: int, item: Mapping[str, Any]) -> Optional[FoldWrite]:
    kind, why = (value.strip() if isinstance(value := item.get(key), str) else "" for key in ("kind", "why"))
    if not (kind and why):
        return None
    return FoldWrite(place, 0, kind, "", why, {k: v for k, v in item.items() if k not in (_RECORD, *_TYPE_WRITE_KEYS)},
                     item[_RECORD].strip())


def _type_write(place: int, item: Any) -> Optional[FoldWrite]:
    if not isinstance(item, dict) or isinstance(item.get("turn"), bool) or not isinstance(item.get("turn"), int):
        return None
    texts = [item.get(key) for key in _TYPE_WRITE_KEYS[1:]]
    kind, quote, why = (text.strip() if isinstance(text, str) else "" for text in texts)
    if not (kind and quote and why) or len(quote) > TYPE_WRITE_QUOTE_MAX:
        return None
    return FoldWrite(place, item["turn"], kind, quote, why, {k: v for k, v in item.items() if k not in _TYPE_WRITE_KEYS})


def without_type_writes(fold: FoldOutput, output: Mapping[str, Any]) -> Tuple[FoldOutput, Dict[str, Any]]:
    """The answer of a project whose type takes no such item: the key is left out before it is stored, so what is stored
    is what every revision reads."""
    return (replace(fold, type_writes=(), type_writes_dropped=0),
            {key: value for key, value in output.items() if key != TYPE_WRITES})


def parse_awaiting_answers_outcomes(raw: Any) -> Tuple[AskVerdict, ...]:
    """The fold's `awaiting_answers_outcomes`: a list of `{id, outcome, note?}` (`id` is `A<digits>`, `outcome` one of
    `AskOutcome`, `note` one line, cut to `TEXT_MAX_CHARS`). A repeated id keeps the first. Optional on purpose: the token
    that asks for it ships after the code. A bad shape, an unknown outcome or a bad id is a ValueError."""
    where = "fold output: awaiting_answers_outcomes"
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a list")
    verdicts: Dict[str, AskVerdict] = {}
    for item in raw:
        if not isinstance(item, dict) or not {"id", "outcome"} <= set(item) or not set(item) <= {"id", "outcome", "note"}:
            raise ValueError(f"{where}: each entry is an object with 'id', 'outcome' and an optional 'note'")
        ident = item["id"]
        if (not isinstance(ident, str) or not ident.startswith(ASK_ID_PREFIX) or not ident[1:].isascii()
                or not ident[1:].isdigit()):
            raise ValueError(f"{where}: id must look like {ASK_ID_PREFIX}<number>")
        try:
            outcome = AskOutcome(item["outcome"])
        except ValueError:
            raise ValueError(f"{where}: outcome must be one of {', '.join(o.value for o in AskOutcome)}") from None
        note: Optional[str] = None
        if item.get("note") is not None:
            if not isinstance(item["note"], str):
                raise ValueError(f"{where}: note must be text")
            note = " ".join(item["note"].split()) or None
            if note is not None and len(note) > TEXT_MAX_CHARS:
                note = note[:TEXT_MAX_CHARS].rstrip()   # a long note is cut, never a failed fold (the domain logs nothing)
        verdicts.setdefault(ident, AskVerdict(entry_id=ident, outcome=outcome, note=note))
    return tuple(verdicts.values())


def _parse_subprojects(raw: Any) -> Dict[str, ChildFold]:
    """The fold's `subprojects`: child id (`S1`) -> `{sections, items, status}`, as the project's own `sections` and
    `items` and `status`. A key of a part other than those three, or an id that is no subproject id, is a ValueError
    naming it; a missing `sections` or `items` is an empty one (a regenerated section the part leaves out is a
    violation of the fold, which the model is asked to repair)."""
    where = "fold output: subprojects"
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be an object of subproject id -> part")
    parts: Dict[str, ChildFold] = {}
    for sid, part in raw.items():
        if SUBPROJECT_ID.fullmatch(sid) is None:
            raise ValueError(f"{where}: {sid!r} is not a subproject id")
        if not isinstance(part, dict):
            raise ValueError(f"{where}[{sid!r}] must be an object")
        for key in part:
            if key not in _CHILD_FOLD_KEYS:
                raise ValueError(f"{where}[{sid!r}]: unknown field '{key}'")
        parts[sid] = ChildFold(
            sections=_parse_sections(part.get("sections", {})), items=_parse_items(part.get("items", [])),
            status=_parse_status(part["status"]) if "status" in part else None)
    return parts


def parse_thread(raw: Any) -> Optional[str]:
    """The fold's `thread`: text, stripped; None when it holds nothing. Optional on purpose: the token that asks for it
    ships after the code, so a fold without it is valid and gives no note. A value that is not text is a shape error."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("fold output: 'thread' must be text")
    _no_other_breaks(raw, "fold output: thread")
    return raw.strip() or None


def render_items(fold: FoldOutput, template: ProjectTemplate, fold_date: date, session_start: date,
                 owner_turns_by_seq: Optional[Mapping[int, str]]) -> Tuple[FoldOutput, List[FoldViolation]]:
    """What code writes from the model's structured fields, before the merge and the checks read the fold: every item
    edit given as `fields` gets its `text` (the values in the template's field order, `-` for an empty one); a basis
    that points at an owner turn becomes that turn's own words (`project_quote_span`); and each decision the fold adds
    gets its `[decision]` log line naming its id, unless the model's log already has one. An edit whose fields cannot be
    rendered (a name the section does not have, a value holding the separator, a basis pointing at no owner turn) is a
    violation and leaves the fold."""
    violations: List[FoldViolation] = []
    items: List[ItemEdit] = []
    for edit in fold.items:
        if edit.fields is None:
            items.append(edit)
            continue
        text = _render_fields(edit, template, owner_turns_by_seq, violations)
        if text is not None:
            items.append(replace(edit, text=text))
    rendered = replace(fold, items=tuple(items))
    return replace(rendered, log=rendered.log + _decision_lines(rendered, template, fold_date, session_start)), violations


def _render_fields(edit: ItemEdit, template: ProjectTemplate, owner_turns_by_seq: Optional[Mapping[int, str]],
                   violations: List[FoldViolation]) -> Optional[str]:
    section = template.section_for_item_id(edit.item_id)
    given = dict(edit.fields or {})
    if section is None or not section.fields:
        violations.append(FoldViolation(
            FoldCheck.ITEM_FIELDS_INVALID, f"item {edit.item_id}: its section has no fields; give the item as text"))
        return None
    names = [spec.name for spec in section.fields]
    unknown = sorted(set(given) - set(names))
    if unknown:
        violations.append(FoldViolation(
            FoldCheck.ITEM_FIELDS_INVALID, f"item {edit.item_id}: unknown fields {unknown}; its fields are {names}"))
        return None
    values: List[str] = []
    for name in names:
        value = given.get(name, "")
        if isinstance(value, BasisRef):
            resolved = _resolve_basis(edit.item_id, value, owner_turns_by_seq, violations)
            if resolved is None:
                return None
            value = resolved
        elif name == BASIS_FIELD:   # a kept basis restated: the model may write the no-break space back as a plain one
            value = _kept(value)
        if breaks_fields(value):
            violations.append(FoldViolation(
                FoldCheck.ITEM_FIELDS_INVALID, f"item {edit.item_id}: field {name!r} holds '·' where it separates "
                f"fields: '{FIELD_SEPARATOR}' inside the value, or '·' at its start or end"))
            return None
        values.append(value or EMPTY_FIELD)
    return FIELD_SEPARATOR.join(values)


def _resolve_basis(item_id: str, ref: BasisRef, owner_turns_by_seq: Optional[Mapping[int, str]],
                   violations: List[FoldViolation]) -> Optional[str]:
    """The owner's words from the turn `ref` points at, quoted; with no turns given (a caller with no session), the
    model's quote as given."""
    if owner_turns_by_seq is None:
        return quoted(" ".join(ref.quote.split()))
    turn = owner_turns_by_seq.get(ref.turn)
    if turn is None:
        violations.append(FoldViolation(
            FoldCheck.DECISION_QUOTE_NOT_OWNERS, f"decision {item_id}: turn {ref.turn} is not an owner turn of this "
            "session; point at the owner turn whose words the decision rests on"))
        return None
    span = closest_span(turn, ref.quote)
    if span is None:
        violations.append(FoldViolation(
            FoldCheck.DECISION_QUOTE_NOT_OWNERS, f"decision {item_id}: the quote shares no word with owner turn "
            f"{ref.turn}; point at the turn that holds the words"))
        return None
    return quoted(_kept(span))


def _kept(basis: str) -> str:
    """`basis` with each ` · ` in it kept as text: its second space no-break, so the line is not split there. The words
    stay whole, and the quote check (`_plain`) reads the two spaces alike."""
    return basis.replace(FIELD_SEPARATOR, _KEPT_SEPARATOR)


def _decision_lines(fold: FoldOutput, template: ProjectTemplate, fold_date: date,
                    session_start: date) -> Tuple[str, ...]:
    """The `[decision]` log line of each decision the fold adds: `<id> <the decision>`, dated its `since` when that
    is a day of the session, else the fold's date. A decision the model's own log already names keeps that line."""
    section = _decision_section(template)
    if section is None or DECISION_TAG not in template.log_tags:
        return ()
    line_format = template.log_line_format
    logged = [parsed[2] for line in render_log(fold.log, template)
              if (parsed := line_format.match(line)) is not None and parsed[1] == DECISION_TAG]
    lines: List[str] = []
    for edit in fold.items:
        if edit.op is not ItemOp.ADD or edit.text is None or not _DECISION_ID.fullmatch(edit.item_id):
            continue
        named = re.compile(rf"(?<![A-Za-z0-9]){re.escape(edit.item_id)}(?![0-9])")
        if any(named.search(text) for text in logged):
            continue
        values = split_fields(edit.text)
        decision = values[0] if values else edit.text
        since = parse_iso_date(values[1]) if len(values) > 1 else None
        day = since if since is not None and session_start <= since <= fold_date else fold_date
        lines.append(line_format.render(day, DECISION_TAG, f"{edit.item_id} {decision}"))
    return tuple(lines)


def apply_fold(previous_state: str, fold: FoldOutput, template: ProjectTemplate, session_seqs: Collection[int],
               fold_date: date, *, session_start: Optional[date] = None, retired_ids: Collection[str] = (),
               registries: Optional[Mapping[str, RegistryInput]] = None, note_paths: Collection[str] = (),
               project_name: Optional[str] = None, dropped_headings: Collection[str] = (),
               owner_turns: Optional[Sequence[str]] = None,
               project_paths: Optional[Collection[str]] = None, closing: bool = False,
               owner_turns_by_seq: Optional[Mapping[int, str]] = None,
               mode_lines: Sequence[Tuple[date, str]] = (), notes_folders: Collection[str] = (),
               code_lines: Sequence[Tuple[date, str, str]] = ()) -> FoldApplication:
    """Merge the fold into `previous_state` and run every check (merge violations first, then the post-fold checks).
    A model log line must be dated from `session_start` (default: `fold_date`) to `fold_date`; `retired_ids` are the
    ids retired by earlier folds, which an `add` may not reuse. `registries` holds every registry of the template by
    path (ValueError when one is missing), `note_paths` the note files that exist now (`topics/<topic>.md`), and
    `project_name` the name the Passport shows (default: the template's name), and `dropped_headings` the headings a
    module brings (`ProjectPackages.module_headings`): a section of one the template does not hold is dropped.
    `owner_turns` are the texts of the owner turns of the folded session, which a decision's quoted basis is found in;
    `project_paths` the workspace paths of the live files of the project's folder, which a `workspace:` ref names. None
    leaves the check that reads it out (a caller with no session or no listing). `closing` marks the fold that follows
    the owner's close: any other fold may not propose a status of the template's `close_statuses`.
    `owner_turns_by_seq` (the same turns by their number) lets a decision's basis point at its turn (`render_items`);
    when given and `owner_turns` is not, the owner turns are its texts. `mode_lines` are the `[mode]` lines code
    writes (day, text), one per confirmed mode change no earlier fold logged; the caller computes them.
    `notes_folders` are further folders an append and a note link may be under, besides the template's (a family's
    notes); `code_lines` the other lines code writes (day, tag, text), rendered after the `[mode]` lines (the structure
    lines of a family, tagged `subproject`)."""
    if owner_turns is None and owner_turns_by_seq is not None:
        owner_turns = list(owner_turns_by_seq.values())
    shown_status = _shown_status(previous_state, fold, template, closing)
    fold, render_violations = render_items(fold, template, fold_date, session_start or fold_date, owner_turns_by_seq)
    registry = apply_registries(template, registries or {}, fold.records, fold_date, live_paths=project_paths)

    def views(state_text: str) -> Dict[str, str]:
        return _view_texts(state_text, template, shown_status, fold_date, registry.records,
                           project_name or template.name)

    dropped = frozenset(dropped_headings) - set(template.headings())
    state_text, retired_lines, merge_violations, warnings = _merge(
        previous_state, fold, template, fold_date, session_turns=len(session_seqs), views=views, dropped=dropped)
    model_log = _check_model_log(fold, template, session_start or fold_date, fold_date)
    mode_rendered = tuple(template.log_line_format.render(day, MODE_TAG, text) for day, text in mode_lines)
    code_rendered = tuple(template.log_line_format.render(day, tag, text) for day, tag, text in code_lines)
    log_lines = (render_log(fold.log, template) + tuple(retired_lines) + registry.log_lines + mode_rendered
                 + code_rendered)
    checks = check_fold(previous_state, state_text, log_lines, fold, template, session_seqs, retired_ids=retired_ids,
                        note_paths=note_paths, dropped=dropped, owner_turns=owner_turns, closing=closing,
                        notes_folders=notes_folders)
    contradictions, flagged = _check_contradictions(fold, template, registries or {}, registry.records)
    contradictions.extend(_check_workspace_refs(template, registries or {}, registry.records, project_paths))
    warnings.extend(_old_items_unreadable(state_text, fold, template))
    return FoldApplication(state_text=state_text, log_lines=log_lines,
                           violations=(tuple(render_violations) + tuple(merge_violations) + tuple(model_log)
                                       + tuple(checks)
                                       + registry.violations + tuple(contradictions)),
                           warnings=tuple(warnings) + registry.warnings + tuple(flagged),
                           registry_texts=registry.texts, appends=stamped_appends(fold.appends, fold_date),
                           status=shown_status)


def _shown_status(previous_state: str, fold: FoldOutput, template: ProjectTemplate, closing: bool) -> Optional[str]:
    """The status the Passport shows after the fold: the fold's, or, for a template whose coaching programme keeps the
    status (`status_owner`), the line the Passport already says, carried through (the owner's closing fold still sets
    its outcome)."""
    if template.status_owner is None or closing:
        return fold.status
    return passport_status(previous_state, template)


def stamped_appends(appends: Mapping[str, Tuple[str, ...]], fold_date: date) -> Dict[str, Tuple[str, ...]]:
    """The lines appended to each note, led by a line with the fold's date (`parse_fold_output` refuses an empty batch)."""
    stamp = NOTE_BATCH_STAMP.format(date=fold_date.isoformat())
    return {path: (stamp, *lines) for path, lines in appends.items()}


def check_state(state_text: str, template: ProjectTemplate) -> List[FoldViolation]:
    """The structure of one `state.md`: every template heading present once, exact and in order; size under the cap;
    every itemised section within its item cap and holding only its own items."""
    violations: List[FoldViolation] = []
    blocks, malformed = _split(state_text, template)
    for line, heading in malformed:
        violations.append(FoldViolation(
            FoldCheck.HEADING_MALFORMED, f"line {line!r} looks like the heading '## {heading}' but is not it"))
    expected = template.headings()
    found = [b.heading for b in blocks if b.heading is not None and b.heading in expected]
    for heading in expected:
        if heading not in found:
            violations.append(FoldViolation(FoldCheck.HEADING_MISSING, f"section '## {heading}' is missing"))
    present_in_order = [h for h in expected if h in found]
    if found != present_in_order:
        violations.append(FoldViolation(
            FoldCheck.HEADING_OUT_OF_ORDER,
            f"sections must appear once each in the order {list(expected)}; found {found}"))
    if len(state_text) > template.state_max_chars:
        violations.append(FoldViolation(
            FoldCheck.STATE_OVER_CAP,
            f"state.md is {len(state_text)} characters, over the cap of {template.state_max_chars}"))
    for section in template.itemised_sections():
        count = len(_section_ids(blocks, section))
        if section.max_items is not None and count > section.max_items:
            violations.append(FoldViolation(
                FoldCheck.ITEM_CAP_EXCEEDED,
                f"section '{section.heading}' holds {count} items, over its cap of {section.max_items}"))
    violations.extend(_check_id_homes(blocks, template))
    return violations


def _check_id_homes(blocks: Sequence["_Block"], template: ProjectTemplate) -> List[FoldViolation]:
    """Every line led by an item id in an itemised section or a section the template does not name stands in its own
    section, and no id (in any spelling) leads two lines. Regenerated and owner-only sections and the text before the
    first heading are not read for ids: owner-only text is the owner's free text."""
    violations: List[FoldViolation] = []
    spellings: Dict[str, List[str]] = {}
    for block in blocks:
        if not _holds_items(block.heading, template):
            continue
        for line in block.lines:
            home = next(((s, i) for s in template.itemised_sections() if (i := _item_id(line, s)) is not None), None)
            if home is None:
                continue
            section, item_id = home
            spellings.setdefault(canonical_id(item_id), []).append(item_id)
            if block.heading != section.heading:
                violations.append(FoldViolation(
                    FoldCheck.ITEM_IN_WRONG_SECTION,
                    f"line {line.strip()!r} is under '{block.heading}' but its id belongs to '{section.heading}'"))
    for ids in spellings.values():
        if len(ids) > 1:
            violations.append(FoldViolation(
                FoldCheck.ITEM_ID_DUPLICATE,
                f"item {ids[0]} leads {len(ids)} lines of state.md ({ids}); an id is unique across the state"))
    return violations


def check_fold(previous_state: str, new_state: str, log_lines: Sequence[str], fold: FoldOutput,
               template: ProjectTemplate, session_seqs: Collection[int], *,
               retired_ids: Collection[str] = (), note_paths: Collection[str] = (),
               dropped: Collection[str] = (), owner_turns: Optional[Sequence[str]] = None,
               closing: bool = False, notes_folders: Collection[str] = ()) -> List[FoldViolation]:
    """The post-fold checks: `check_state` on the new state; no item id of the old state gone unless a `[retired]`
    line of `log_lines` names it, and no retired id still present; no `add` of an id in `retired_ids`; every log line
    in the template's format with a known tag and a real date; every `keep` and `off_topic` number a turn of the session
    being folded, listed once in one of the two; a `thread` within `THREAD_MAX_CHARS`. Then the typed rules (module
    docstring): the status, the decision rules and the basis of added and updated decisions (`owner_turns`: the owner turns' texts, None leaves the quote
    check out), the fields of added and updated items, the appends' paths and the notes hub's links (`note_paths`: the
    note files that exist). Lines of the old state's `dropped` sections (left over from a detached module, dropped by
    the merge) count for nothing."""
    violations = check_state(new_state, template)
    log_format = template.log_line_format
    retired_now: Set[str] = set()
    for line in log_lines:
        parsed = log_format.match(line)
        if parsed is None:
            violations.append(FoldViolation(
                FoldCheck.LOG_LINE_FORMAT, f"log line {line!r} is not in the format {log_format.template!r}"))
            continue
        day, tag, text = parsed
        if tag not in template.log_tags and tag not in CODE_ONLY_TAGS:
            violations.append(FoldViolation(
                FoldCheck.LOG_TAG_UNKNOWN, f"log line {line!r}: tag {tag!r} is not one of {list(template.log_tags)}"))
        if _date(day) is None:
            violations.append(FoldViolation(FoldCheck.LOG_DATE_INVALID, f"log line {line!r}: {day!r} is not a date"))
        if tag == RETIRED_TAG:
            retired_now.add(text.split()[0])
    before = _all_ids(previous_state, template, skip=dropped)
    after = _all_ids(new_state, template)
    for item_id in sorted(before - after - retired_now):
        violations.append(FoldViolation(
            FoldCheck.ID_VANISHED, f"item {item_id} left state.md without a [{RETIRED_TAG}] log line"))
    for item_id in sorted(retired_now & after):
        violations.append(FoldViolation(
            FoldCheck.RETIRED_ID_STILL_PRESENT,
            f"item {item_id} has a [{RETIRED_TAG}] log line but is still in state.md; retire it with an item edit"))
    earlier = {canonical_id(i) for i in retired_ids}
    for edit in fold.items:
        if edit.op is ItemOp.ADD and canonical_id(edit.item_id) in earlier:
            violations.append(FoldViolation(
                FoldCheck.ITEM_ID_REUSED, f"item {edit.item_id} was retired earlier; a new item takes a new id"))
    seqs = set(session_seqs)
    listed: Set[int] = set()
    for name, turns in (("keep", fold.keep), ("off_topic", fold.off_topic)):
        for seq in turns:
            if seq not in seqs:
                violations.append(FoldViolation(
                    FoldCheck.TURN_NOT_IN_SESSION, f"{name}: {seq} is not a turn of this session"))
            if seq in listed:
                violations.append(FoldViolation(
                    FoldCheck.TURN_LISTED_TWICE, f"{name}: turn {seq} is already listed in keep or off_topic"))
            listed.add(seq)
    violations.extend(_check_status(fold, template, closing, previous_state))
    violations.extend(_check_decisions(fold, _decisions_in_force(new_state, template)))
    violations.extend(_check_agenda_retires(fold, template))
    violations.extend(_check_decision_basis(previous_state, fold, template, owner_turns))
    violations.extend(_check_decisions_logged(fold, template))
    violations.extend(_check_canonical_ids(fold, template))
    violations.extend(_check_item_fields(fold, template))
    violations.extend(_check_appends(fold, template, notes_folders))
    violations.extend(_check_note_links(new_state, fold, template, note_paths, notes_folders))
    if fold.thread is not None and len(fold.thread) > THREAD_MAX_CHARS:
        violations.append(FoldViolation(
            FoldCheck.THREAD_TOO_LONG, f"thread is {len(fold.thread)} characters, over the cap of {THREAD_MAX_CHARS}; "
            "say in two or three sentences where the conversation stopped"))
    return violations


# --- the typed checks (C1) -------------------------------------------------------------------------------------------

def _check_status(fold: FoldOutput, template: ProjectTemplate, closing: bool = False,
                  previous_state: str = "") -> List[FoldViolation]:
    values = list(template.status_values)
    if template.status_owner is not None and not closing:
        kept = passport_status(previous_state, template)
        if fold.status is None or fold.status == kept:
            return []
        return [FoldViolation(
            FoldCheck.STATUS_UNKNOWN,
            f"status {fold.status!r} is not the fold's to set here: this project's status is kept by its "
            f"{template.status_owner} programme (the Passport says {kept or '-'}); leave status out")]
    if fold.status is None:
        return [FoldViolation(FoldCheck.STATUS_MISSING, f"status is missing; propose one of {values}")] if values else []
    if fold.status not in values:
        allowed = f"one of {values}" if values else "none (this template has no status)"
        return [FoldViolation(FoldCheck.STATUS_UNKNOWN, f"status {fold.status!r} is not allowed here: {allowed}")]
    if not closing and fold.status in template.close_statuses:
        return [FoldViolation(
            FoldCheck.STATUS_SET_BY_CLOSE_ONLY,
            f"status {fold.status!r} is set only by the owner's close of the project; propose one of "
            f"{[v for v in values if v not in template.close_statuses]}")]
    return []


def _decisions_in_force(new_state: str, template: ProjectTemplate) -> Set[str]:
    """The canonical ids of the decision items of the new state (the core's `D` section only)."""
    section = template.section_with_prefix(DECISION_PREFIX)
    if section is None:
        return set()
    return {canonical_id(item_id) for item_id, _ in _item_lines(new_state, template, section)}


def _check_canonical_ids(fold: FoldOutput, template: ProjectTemplate) -> List[FoldViolation]:
    """A typed template's items take canonical ids (`D1`, never `D01`): two spellings of one number would pass as two
    ids. B1 templates keep their own spelling (`T01`); there, ids still compare by number."""
    if template.project_type is None:
        return []
    return [FoldViolation(FoldCheck.ITEM_ID_NOT_CANONICAL, f"item {edit.item_id}: write it "
                          f"{canonical_id(edit.item_id)} (no leading zero)")
            for edit in fold.items if not is_canonical_id(edit.item_id)]


def _check_decisions(fold: FoldOutput, in_force: Set[str]) -> List[FoldViolation]:
    """A retired decision says why; a decision named as its successor is in force in the new state (ADR practice)."""
    violations: List[FoldViolation] = []
    for edit in fold.items:
        if edit.op is not ItemOp.RETIRE or not _DECISION_ID.fullmatch(edit.item_id):
            continue
        if not edit.reason:
            violations.append(FoldViolation(
                FoldCheck.DECISION_RETIRE_NO_REASON, f"retiring decision {edit.item_id} needs a reason "
                f"('superseded by D<n>' when a newer decision replaces it)"))
            continue
        for successor in _SUPERSEDED_BY.findall(edit.reason):
            if canonical_id(successor) not in in_force:
                violations.append(FoldViolation(
                    FoldCheck.DECISION_SUPERSEDER_UNKNOWN,
                    f"decision {edit.item_id} is superseded by {successor}, which is not a decision in force"))
    return violations


def _check_agenda_retires(fold: FoldOutput, template: ProjectTemplate) -> List[FoldViolation]:
    """A retired Agenda item says why: the move was made, or it no longer applies."""
    section = template.section_with_prefix(AGENDA_PREFIX)
    if section is None:
        return []
    return [FoldViolation(FoldCheck.AGENDA_RETIRE_NO_REASON, f"retiring agenda item {edit.item_id} needs a reason: "
                          "the move was made, or why it no longer applies")
            for edit in fold.items
            if edit.op is ItemOp.RETIRE and not edit.reason and section.item_id_pattern().fullmatch(edit.item_id)]


def _decision_section(template: ProjectTemplate) -> Optional[StateSection]:
    """The core's decision section when its items carry a basis (a composed template); None otherwise."""
    section = template.section_with_prefix(DECISION_PREFIX)
    if section is None or not any(spec.name == BASIS_FIELD for spec in section.fields):
        return None
    return section


def _plain(text: str) -> str:
    """Text as a quote is compared: compatibility forms folded, one apostrophe, case folded, whitespace collapsed."""
    return " ".join(unicodedata.normalize("NFKC", text).translate(_QUOTE_MARKS).casefold().split())


def plain_quote(text: str) -> str:
    """`text` normalised as a decision quote is compared (`_plain`): the project inbox checks and keys the owner's quoted
    words the same way (PROJECT_INBOX_RFC §4.3)."""
    return _plain(text)


def _check_decision_basis(previous_state: str, fold: FoldOutput, template: ProjectTemplate,
                          owner_turns: Optional[Sequence[str]]) -> List[FoldViolation]:
    """A decision added or given a new basis rests on the owner's word (module docstring). A decision binds every later
    session, so code holds its ground to the owner turns of this session: a quote the owner never wrote, or a basis
    with neither a quote nor an accepted proposal, is refused."""
    section = _decision_section(template)
    if section is None:
        return []
    before = {canonical_id(item_id): read_fields(rest, section.fields)
              for item_id, rest in _item_lines(previous_state, template, section)}
    owners = None if owner_turns is None else [_plain(text) for text in owner_turns if text.strip()]
    violations: List[FoldViolation] = []
    for edit in fold.items:
        if edit.op is ItemOp.RETIRE or edit.text is None or not _DECISION_ID.fullmatch(edit.item_id):
            continue
        fields = read_fields(edit.text, section.fields)
        if fields is None:      # _check_item_fields reports it
            continue
        basis = fields[BASIS_FIELD]
        old = before.get(canonical_id(edit.item_id))
        if edit.op is ItemOp.UPDATE and old is not None and old.get(BASIS_FIELD) == basis:
            continue
        if owners is not None and not owners:
            violations.append(FoldViolation(
                FoldCheck.DECISION_WITHOUT_OWNER_TURN, f"decision {edit.item_id}: this session holds no owner turn, so "
                "no decision is added or given a new basis"))
            continue
        if basis.casefold().startswith(ACCEPTED_PROPOSAL):
            if basis[len(ACCEPTED_PROPOSAL):].strip():
                continue
            quotes: List[str] = []
        else:
            quotes = [text for found in _QUOTED.finditer(basis) for text in found.groups() if text and text.strip()]
        if not quotes:
            violations.append(FoldViolation(
                FoldCheck.DECISION_BASIS_UNGROUNDED, f"decision {edit.item_id}: basis {basis!r} is neither the owner's "
                f"words in quotation marks nor '{ACCEPTED_PROPOSAL} ' followed by the proposal's wording"))
            continue
        for quote in quotes if owners is not None else ():
            if not any(_plain(quote) in turn for turn in owners or ()):
                violations.append(FoldViolation(
                    FoldCheck.DECISION_QUOTE_NOT_OWNERS, f"decision {edit.item_id}: the quote {quote!r} is not in any "
                    "owner turn of this session; quote the owner's own words as he wrote them"))
    return violations


def _check_decisions_logged(fold: FoldOutput, template: ProjectTemplate) -> List[FoldViolation]:
    """Each added decision has a `[decision]` log line naming its id: the log keeps why it was taken."""
    if _decision_section(template) is None:
        return []
    texts = [parsed[2] for line in render_log(fold.log, template)
             if (parsed := template.log_line_format.match(line)) is not None and parsed[1] == DECISION_TAG]
    violations: List[FoldViolation] = []
    for edit in fold.items:
        if edit.op is not ItemOp.ADD or not _DECISION_ID.fullmatch(edit.item_id):
            continue
        named = re.compile(rf"(?<![A-Za-z0-9]){re.escape(edit.item_id)}(?![0-9])")
        if not any(named.search(text) for text in texts):
            violations.append(FoldViolation(
                FoldCheck.DECISION_NOT_LOGGED, f"decision {edit.item_id} is added without a [{DECISION_TAG}] log line "
                f"naming {edit.item_id}"))
    return violations


def _legacy_decision(section: StateSection, rest: str) -> bool:
    """A decision line written before decisions had fields: the decision alone, which stays valid as it is."""
    return section.id_prefix == DECISION_PREFIX and len(split_fields(rest)) == 1


def _check_item_fields(fold: FoldOutput, template: ProjectTemplate) -> List[FoldViolation]:
    violations: List[FoldViolation] = []
    for edit in fold.items:
        section = template.section_for_item_id(edit.item_id)
        if edit.text is None or section is None or not section.fields:
            continue
        if read_fields(edit.text, section.fields) is None:
            violations.append(FoldViolation(
                FoldCheck.ITEM_FIELDS_INVALID, f"item {edit.item_id}: {edit.text!r} does not parse as "
                f"{_item_shape(section)}"))
    return violations


def _item_shape(section: StateSection) -> str:
    """The shape of an item line as `state.md` holds it, the id first."""
    return "<id>" + "".join(" · " + spec.spec_text() for spec in section.fields)


def _note_path_ok(path: str, template: ProjectTemplate, notes_folders: Collection[str] = ()) -> bool:
    """A path under the template's notes folder or any of `notes_folders` (a family's: the parent appends to the notes
    folder of a child's type too)."""
    folders = [f for f in (template.notes_folder, *notes_folders) if f is not None]
    return any(re.fullmatch(rf"{re.escape(folder)}/[a-z0-9][a-z0-9_-]*\.md", path) for folder in folders)


def _check_appends(fold: FoldOutput, template: ProjectTemplate,
                   notes_folders: Collection[str] = ()) -> List[FoldViolation]:
    """The fold appends to the type's notes only: nothing else (a Work's own files above all) is in its reach."""
    where = f"'{template.notes_folder}/<topic>.md'" if template.notes_folder else "no file in this template"
    return [FoldViolation(FoldCheck.APPEND_OUTSIDE_NOTES, f"appends[{path!r}]: the fold appends to {where}")
            for path in fold.appends if not _note_path_ok(path, template, notes_folders)]


def _check_note_links(new_state: str, fold: FoldOutput, template: ProjectTemplate,
                      note_paths: Collection[str], notes_folders: Collection[str] = ()) -> List[FoldViolation]:
    """The notes hub (a section whose items have a `note` field, in a template with a notes folder: Goal's Notes,
    Area's Topics): every item links a note that exists, or that this fold creates by appending to it."""
    if template.notes_folder is None:
        return []
    existing = set(note_paths) | {p for p in fold.appends if _note_path_ok(p, template, notes_folders)}
    violations: List[FoldViolation] = []
    for section in template.itemised_sections():
        if not any(spec.name == HUB_NOTE_FIELD for spec in section.fields):
            continue
        noun = section.fields[0].name
        for item_id, rest in _item_lines(new_state, template, section):
            links = [token for token in re.split(r"[\s·]+", rest) if _note_path_ok(token, template, notes_folders)]
            if not links or links[0] not in existing:
                target = links[0] if links else "no note link"
                violations.append(FoldViolation(
                    FoldCheck.TOPIC_NOTE_MISSING, f"{noun} {item_id}: {target} is not an existing note; link "
                    f"'{template.notes_folder}/<{noun}>.md' and append to it to create it"))
    return violations


def _check_workspace_refs(template: ProjectTemplate, inputs: Mapping[str, RegistryInput],
                          records: Mapping[str, Tuple[Record, ...]],
                          project_paths: Optional[Collection[str]]) -> List[FoldViolation]:
    """A catalogue record's `workspace:` ref, new or changed since the previous fold, names a live file of the
    project's folder: a material is found again by its ref, so a ref to nothing loses it."""
    if project_paths is None:
        return []
    existing = set(project_paths)
    violations: List[FoldViolation] = []
    for ledger in template.ledgers_with_role(RegistryRole.CATALOGUE):
        if ledger.field(REF_FIELD) is None:
            continue
        given = inputs.get(ledger.path)
        seen: Dict[str, str] = {}
        if given is not None and given.seen is not None:
            seen = {r.record_id: r.fields.get(REF_FIELD, "") for r in read_registry(given.seen, ledger)
                    if r.fields is not None}
        for record_id, fields in records.get(ledger.path, ()):
            ref = fields.get(REF_FIELD, "").strip()
            if not ref.startswith(WORKSPACE_REF) or seen.get(record_id, "").strip() == ref:
                continue
            if ref[len(WORKSPACE_REF):].strip() not in existing:
                violations.append(FoldViolation(
                    FoldCheck.MATERIAL_REF_MISSING, f"{ledger.path}: {record_id}: {ref} names no file of this "
                    "project's folder; write the path of the file the session saved, as the workspace tool names it"))
    return violations


def _check_contradictions(fold: FoldOutput, template: ProjectTemplate, inputs: Mapping[str, RegistryInput],
                          records: Mapping[str, Tuple[Record, ...]]) -> Tuple[List[FoldViolation],
                                                                                List[FoldViolation]]:
    """A `[contradiction]` log line is flagged as a warning (kept, never resolved); a new chronology row that
    `contradicts` another needs such a line naming it."""
    flagged: List[FoldViolation] = []
    logged: List[str] = []
    for line in render_log(fold.log, template):
        parsed = template.log_line_format.match(line)
        if parsed is not None and parsed[1] == CONTRADICTION_TAG:
            flagged.append(warning(FoldCheck.CONTRADICTION_FLAGGED, f"flagged by the fold: {parsed[2]}",
                                   UIMessage.PROJECT_FOLD_WARN_CONTRADICTION, text=parsed[2]))
            logged.append(parsed[2])
    violations: List[FoldViolation] = []
    for ledger in template.ledgers_with_role(RegistryRole.CHRONOLOGY):
        given = inputs.get(ledger.path)
        seen = read_registry(given.seen, ledger) if given is not None and given.seen is not None else []
        seen_ids = {r.record_id for r in seen}
        for record_id, fields in records.get(ledger.path, ()):
            text = " ".join(fields.values())
            contradicts = [t for word, t in chronology_references(text, ledger) if word == "contradicts"]
            named = any(re.search(rf"\b{record_id}\b", line) for line in logged)
            if record_id not in seen_ids and contradicts and not named:
                violations.append(FoldViolation(
                    FoldCheck.CONTRADICTION_NOT_LOGGED, f"{ledger.path}: {record_id} contradicts {contradicts[0]}; "
                    f"add a [{CONTRADICTION_TAG}] log line naming {record_id}"))
    return violations, flagged


def _old_items_unreadable(state_text: str, fold: FoldOutput, template: ProjectTemplate) -> List[FoldViolation]:
    """An item the fold left alone whose fields do not parse: reported, never blocking (an update repairs it)."""
    edited = {e.item_id for e in fold.items}
    warnings: List[FoldViolation] = []
    for section in template.itemised_sections():
        if not section.fields:
            continue
        for item_id, rest in _item_lines(state_text, template, section):
            if item_id not in edited and read_fields(rest, section.fields) is None \
                    and not _legacy_decision(section, rest):
                warnings.append(warning(
                    FoldCheck.ITEM_FIELDS_INVALID, f"item {item_id} does not parse as {_item_shape(section)}; "
                    "code views skip it until it is updated", UIMessage.PROJECT_FOLD_WARN_ITEM_FIELDS,
                    item=item_id, shape=_item_shape(section)))
    return warnings


# --- the code views --------------------------------------------------------------------------------------------------

def _item_lines(state_text: str, template: ProjectTemplate, section: StateSection) -> List[Tuple[str, str]]:
    """The (id, rest) of every item line under the section's heading, in order."""
    blocks, _ = _split(state_text, template)
    return [item for b in blocks if b.heading == section.heading for line in b.lines
            if (item := _item(line, section)) is not None]


def _items_of(state_text: str, template: ProjectTemplate, section: Optional[StateSection]) -> List[Record]:
    """The readable items of the section (none without one), as (id, fields)."""
    if section is None:
        return []
    return [(item_id, fields) for item_id, rest in _item_lines(state_text, template, section)
            if (fields := read_fields(rest, section.fields)) is not None]


def _role_records(template: ProjectTemplate, records: Mapping[str, Tuple[Record, ...]],
                  role: RegistryRole) -> List[Record]:
    return [r for ledger in template.ledgers_with_role(role) for r in records.get(ledger.path, ())]


def code_views(state_text: str, template: ProjectTemplate, status: Optional[str], fold_date: date,
               records: Mapping[str, Tuple[Record, ...]], name: str) -> Dict[str, str]:
    """The text of every code view of the template (heading -> text) for a state and the registries' readable records,
    exactly as `apply_fold` writes them: what the fold task shows the model before the fold."""
    return _view_texts(state_text, template, status, fold_date, records, name)


def item_ids(state_text: str, template: ProjectTemplate) -> Set[str]:
    """The item ids of a state wherever they lead a line outside the regenerated sections (module docstring)."""
    return _all_ids(state_text, template)


def _view_texts(state_text: str, template: ProjectTemplate, status: Optional[str], fold_date: date,
                records: Mapping[str, Tuple[Record, ...]], name: str) -> Dict[str, str]:
    """The text of every code view of the template, computed from the merged state and the new registries."""
    views = {s.heading: s.view for s in template.sections if s.view is not None}
    reviews = _role_records(template, records, RegistryRole.REVIEW)
    prefix = _DUE_SOURCE.get(template.project_type) if template.project_type else None
    source = template.section_with_prefix(prefix) if prefix else None
    waits_prefix = _DUE_WAITS.get(template.project_type) if template.project_type else None
    waits = template.section_with_prefix(waits_prefix) if waits_prefix else None
    due = due_entries(template.project_type, _items_of(state_text, template, source), reviews, fold_date,
                      review_window_days=template.settings.get("review_window_days", DEFAULT_REVIEW_WINDOW_DAYS),
                      waits=_items_of(state_text, template, waits))
    blocks, _ = _split(state_text, template)
    counts = [(s.heading, len(set(_section_ids(blocks, s)))) for s in template.itemised_sections()]
    renderers: Dict[CodeView, Callable[[], str]] = {
        CodeView.PASSPORT: lambda: render_passport(PassportFacts(
            name=name, project_type=template.project_type, status=status, fold_date=fold_date, item_counts=counts,
            due=due)),
        CodeView.DUE: lambda: render_due(due, fold_date),
        CodeView.GAPS: lambda: render_gaps(chronology_gaps(_role_records(template, records,
                                                                         RegistryRole.CHRONOLOGY))),
        CodeView.RECURRING_MISTAKES: lambda: render_recurring_mistakes(
            _role_records(template, records, RegistryRole.MISTAKES), reviews,
            leech_lapses=template.settings.get("leech_lapses", DEFAULT_LEECH_LAPSES)),
    }
    return {heading: renderers[view]() for heading, view in views.items()}


# --- parsing the fold JSON -------------------------------------------------------------------------------------------

def _no_other_breaks(text: str, where: str) -> None:
    if _OTHER_LINE_BREAKS.search(text):
        raise ValueError(f"{where} holds a line break other than '\\n'")


def _parse_sections(raw: Any) -> Dict[str, str]:
    if not isinstance(raw, dict):
        raise ValueError("fold output: 'sections' must be an object of heading -> text")
    sections: Dict[str, str] = {}
    for heading, text in raw.items():
        where = f"fold output: sections[{heading!r}]"
        if not isinstance(text, str):
            raise ValueError(f"{where} must be text")
        _no_other_breaks(text, where)
        if any(line.startswith(SECTION_HEADING_PREFIX) for line in text.split("\n")):
            raise ValueError(f"{where} must not hold a '{SECTION_HEADING_PREFIX}' heading")
        sections[heading] = text
    return sections


def _parse_items(raw: Any) -> Tuple[ItemEdit, ...]:
    if not isinstance(raw, list):
        raise ValueError("fold output: 'items' must be a list")
    edits: List[ItemEdit] = []
    for index, entry in enumerate(raw):
        where = f"fold output: items[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{where} must be an object")
        for key in entry:
            if key not in ("op", "id", "text", "fields", "reason"):
                raise ValueError(f"{where}: unknown field '{key}'")
        try:
            op = ItemOp(entry.get("op"))
        except ValueError:
            raise ValueError(f"{where}.op must be one of {[o.value for o in ItemOp]}") from None
        item_id = entry.get("id")
        if not isinstance(item_id, str) or not _ITEM_ID.fullmatch(item_id):
            raise ValueError(f"{where}.id must be an item id: 1-3 upper-case letters and digits")
        text = entry.get("text")
        reason: Optional[str] = None
        fields: Optional[Dict[str, FieldValue]] = None
        if op is ItemOp.RETIRE:
            if "text" in entry or "fields" in entry:
                raise ValueError(f"{where}: a retire edit carries no text and no fields")
            if "reason" in entry:
                reason = _one_line(entry["reason"], f"{where}.reason")
        elif "reason" in entry:
            raise ValueError(f"{where}: only a retire edit carries a reason")
        elif "fields" in entry:
            if "text" in entry:
                raise ValueError(f"{where}: an edit carries fields or text, not both")
            fields, text = _parse_item_fields(entry["fields"], f"{where}.fields"), None
        else:
            text = _without_own_id(_one_line(text, f"{where}.text"), item_id)
        edits.append(ItemEdit(op=op, item_id=item_id, text=None if op is ItemOp.RETIRE else text, reason=reason,
                              fields=fields))
    return tuple(edits)


def _parse_item_fields(raw: Any, where: str) -> Dict[str, FieldValue]:
    """An item's fields: name to a one-line value ("" or "-" for empty); a decision's `basis` may instead point at the
    owner turn it rests on, `{"turn": <number>, "quote": <the words>}` (`BasisRef`)."""
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f"{where} must be an object of field name -> value")
    fields: Dict[str, FieldValue] = {}
    for name, value in raw.items():
        if name == BASIS_FIELD and isinstance(value, dict):
            if set(value) != {"turn", "quote"} or not isinstance(value["turn"], int) \
                    or isinstance(value["turn"], bool):
                raise ValueError(f"{where}.basis must be text or {{turn, quote}} with a turn number")
            fields[name] = BasisRef(turn=value["turn"], quote=_pointer_quote(value["quote"], f"{where}.basis.quote"))
            continue
        if not isinstance(value, str) or "\n" in value:
            raise ValueError(f"{where}.{name} must be one line of text")
        _no_other_breaks(value, f"{where}.{name}")
        fields[name] = value.strip()
    return fields


def _without_own_id(text: str, item_id: str) -> str:
    """An item's text without a leading copy of its own id and the field separator after it (`D3 · x` -> `x`): the
    text is the line after the id, and code writes the id in front of it. A text that is nothing but the id stays."""
    found = re.match(rf"\s*{re.escape(item_id)}\s*·\s*", text)
    if found is None or not text[found.end():].strip():
        return text
    return text[found.end():]


def _pointer_quote(value: Any, where: str) -> str:
    """A basis quote, on one line. The quote only points at the owner's words: code copies the words themselves from
    the cited turn (`closest_span`). An owner who writes in short lines is quoted faithfully across those lines, so a
    line break in the quote is whitespace like any other, never an error."""
    if not isinstance(value, str) or not value.split():
        raise ValueError(f"{where} must be non-empty text")
    return " ".join(value.split())


def _one_line(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\n" in value:
        raise ValueError(f"{where} must be one non-empty line")
    _no_other_breaks(value, where)
    return value


def _parse_status(raw: Any) -> str:
    return _one_line(raw, "fold output: status").strip()


def _parse_appends(raw: Any) -> Dict[str, Tuple[str, ...]]:
    if not isinstance(raw, dict):
        raise ValueError("fold output: 'appends' must be an object of note path -> lines")
    appends: Dict[str, Tuple[str, ...]] = {}
    for path, lines in raw.items():
        where = f"fold output: appends[{path!r}]"
        if not isinstance(lines, list) or not lines:
            raise ValueError(f"{where} must be a non-empty list of lines")
        appends[path] = tuple(_one_line(line, f"{where}[{index}]") for index, line in enumerate(lines))
    return appends


_LOG_ENTRY_KEYS = frozenset({"date", "tag", "text"})


def _parse_log(raw: Any) -> Tuple[LogLine, ...]:
    """Each entry a line in the template's format (text) or an object of exactly `date`, `tag` and `text` (a
    `LogEntry`, rendered later): the date ISO `YYYY-MM-DD`, the tag and the text one line each. Whether the tag is the
    template's and the date within the session is checked on the rendered line."""
    if not isinstance(raw, list) or not all(isinstance(entry, (str, dict)) for entry in raw):
        raise ValueError("fold output: 'log' must be a list of text lines or {date, tag, text} objects")
    entries: List[LogLine] = []
    for index, entry in enumerate(raw):
        where = f"fold output: log[{index}]"
        if isinstance(entry, str):
            _no_other_breaks(entry, where)
            entries.append(entry)
            continue
        if set(entry) != _LOG_ENTRY_KEYS:
            raise ValueError(f"{where} must hold exactly date, tag and text")
        day = parse_iso_date(entry["date"]) if isinstance(entry["date"], str) else None
        if day is None:
            raise ValueError(f"{where}.date must be an ISO date YYYY-MM-DD")
        entries.append(LogEntry(day=day, tag=_one_line(entry["tag"], f"{where}.tag").strip(),
                                text=_one_line(entry["text"], f"{where}.text").strip()))
    return tuple(entries)


def _parse_turns(raw: Any, name: str) -> Tuple[int, ...]:
    if not isinstance(raw, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in raw):
        raise ValueError(f"fold output: '{name}' must be a list of turn numbers")
    return tuple(raw)


def _date(text: str) -> Optional[date]:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _check_model_log(fold: FoldOutput, template: ProjectTemplate, earliest: date,
                     latest: date) -> List[FoldViolation]:
    """The model's own log lines: never `[retired]` or `[quarantined]` (code writes those), dated within the
    session."""
    violations: List[FoldViolation] = []
    for line in render_log(fold.log, template):
        parsed = template.log_line_format.match(line)
        if parsed is None:
            continue  # reported by check_fold
        day, tag, _ = parsed
        if tag == RETIRED_TAG:
            violations.append(FoldViolation(
                FoldCheck.LOG_RETIRED_BY_MODEL,
                f"log line {line!r}: [{RETIRED_TAG}] lines are written by code; retire the item with an item edit"))
        elif tag == QUARANTINED_TAG:
            violations.append(FoldViolation(
                FoldCheck.LOG_RETIRED_BY_MODEL,
                f"log line {line!r}: [{QUARANTINED_TAG}] lines are written by code, for registry lines it moved out"))
        elif tag == MODE_TAG:
            violations.append(FoldViolation(
                FoldCheck.LOG_RETIRED_BY_MODEL,
                f"log line {line!r}: [{MODE_TAG}] lines are written by code, from the owner's confirmed mode changes"))
        elif tag == SUBPROJECT_TAG:
            violations.append(FoldViolation(
                FoldCheck.LOG_RETIRED_BY_MODEL,
                f"log line {line!r}: [{SUBPROJECT_TAG}] lines are written by code, from the owner's confirmed changes "
                "of the project's subprojects"))
        when = _date(day)
        if when is not None and not earliest <= when <= latest:
            violations.append(FoldViolation(
                FoldCheck.LOG_DATE_OUT_OF_RANGE,
                f"log line {line!r}: dated {day}, outside this session ({earliest.isoformat()} to "
                f"{latest.isoformat()})"))
    return violations


# --- the state document ----------------------------------------------------------------------------------------------

@dataclass
class _Block:
    """A heading and the lines under it; the heading is None for the text before the first heading."""

    heading: Optional[str]
    lines: List[str]


def _normal(text: str) -> str:
    return " ".join(text.split()).casefold()


def _split(text: str, template: ProjectTemplate) -> Tuple[List[_Block], List[Tuple[str, str]]]:
    """The blocks of a state text, and the (line, heading) pairs of lines read as a template heading although not
    written exactly as one."""
    by_normal = {_normal(h): h for h in template.headings()}
    blocks = [_Block(heading=None, lines=[])]
    malformed: List[Tuple[str, str]] = []
    for line in text.split("\n"):
        exact = line[len(SECTION_HEADING_PREFIX):].strip() if line.startswith(SECTION_HEADING_PREFIX) else None
        if exact is not None and exact in by_normal.values():
            blocks.append(_Block(heading=exact, lines=[]))
            continue
        like = _HEADING_LIKE.fullmatch(line)
        canonical = by_normal.get(_normal(like.group(1))) if like else None
        if canonical is not None:
            malformed.append((line, canonical))
            blocks.append(_Block(heading=canonical, lines=[]))
        elif exact is not None:
            blocks.append(_Block(heading=exact, lines=[]))
        else:
            blocks[-1].lines.append(line)
    return blocks, malformed


def section_body(state_text: str, template: ProjectTemplate, heading: str) -> Optional[str]:
    """The body of the first section titled `heading` (the lines under it, without the blank lines around them), as the
    fold reads the document; None when the document has no such section."""
    blocks, _ = _split(state_text, template)
    block = next((b for b in blocks if b.heading == heading), None)
    return None if block is None else "\n".join(block.lines).strip("\n")


def replace_section_body(state_text: str, template: ProjectTemplate, heading: str, body: str) -> Optional[str]:
    """`state_text` with the body of the first section titled `heading` replaced by `body`, followed by one blank
    line; every other line is kept as it is (a malformed heading is written back exact, as the fold does). None when the
    document has no such section."""
    blocks, _ = _split(state_text, template)
    block = next((b for b in blocks if b.heading == heading), None)
    if block is None:
        return None
    block.lines = body.strip("\n").split("\n") + [""]
    return _render(blocks)


_STATUS_LINE = "status: "


def passport_status(state_text: str, template: ProjectTemplate) -> Optional[str]:
    """The status the Passport of `state_text` says (the view code writes at every fold: the fold's checked status, or
    the owner's close); None when there is no Passport, no status line yet (a project never folded) or it says `-`."""
    heading = next((s.heading for s in template.sections if s.view is CodeView.PASSPORT), None)
    body = section_body(state_text, template, heading) if heading is not None else None
    if body is None:
        return None
    line = next((line for line in body.split("\n") if line.startswith(_STATUS_LINE)), None)
    value = line[len(_STATUS_LINE):].strip() if line is not None else ""
    return value if value and value != "-" else None


def with_passport_status(state_text: str, template: ProjectTemplate, status: str) -> Optional[str]:
    """`state_text` with the `status:` line of its Passport (the view code writes at every fold) saying `status`; every
    other line kept. None when there is nothing to change: no Passport, a Passport with no status line yet (a project
    never folded shows the skeleton's line), or one that already says it."""
    heading = next((s.heading for s in template.sections if s.view is CodeView.PASSPORT), None)
    body = section_body(state_text, template, heading) if heading is not None else None
    if heading is None or body is None:
        return None
    lines = body.split("\n")
    at = next((i for i, line in enumerate(lines) if line.startswith(_STATUS_LINE)), None)
    if at is None or lines[at] == _STATUS_LINE + status:
        return None
    lines[at] = _STATUS_LINE + status
    return replace_section_body(state_text, template, heading, "\n".join(lines))


def as_closing(fold: FoldOutput, output: Mapping[str, Any], outcome: str) -> Tuple[FoldOutput, Dict[str, Any]]:
    """The last fold of a project the owner closed: its status is the close's outcome, whatever the model proposed
    (code writes it into the Passport), and it proposes no owner text (a closed project's Brief and rules bind no later
    session). Returns the fold and the output object as the pending fold stores them."""
    kept = {key: value for key, value in output.items() if key != "owner_drafts"}
    kept["status"] = outcome
    return replace(fold, status=outcome, owner_drafts=()), kept


def with_section(fold: FoldOutput, output: Mapping[str, Any], heading: str, text: str) -> Tuple[FoldOutput, Dict[str, Any]]:
    """The fold and the output object, as the pending fold stores it, with `text` as the regenerated section `heading`."""
    return (replace(fold, sections={**fold.sections, heading: text}),
            {**output, "sections": {**output.get("sections", {}), heading: text}})


def item_lines(state_text: str, template: ProjectTemplate, heading: str) -> List[Tuple[str, str]]:
    """The (id, line) of every item line under the first section titled `heading`, in order, each line as the file
    holds it. Empty for a heading the template does not name, or one that is not itemised."""
    section = next((s for s in template.itemised_sections() if s.heading == heading), None)
    if section is None:
        return []
    blocks, _ = _split(state_text, template)
    return [(item[0], line) for b in blocks if b.heading == heading for line in b.lines
            if (item := _item(line, section)) is not None]


def remove_items(state_text: str, template: ProjectTemplate, ids: Collection[str]) -> str:
    """`state_text` without every line led by one of the item `ids` (in any itemised section); every other line is
    kept as it is (a malformed heading is written back exact, as the fold does). Nothing is logged: the caller that
    moves an item writes the structure line."""
    wanted = {canonical_id(i) for i in ids}
    blocks, _ = _split(state_text, template)
    for block in blocks:
        block.lines = [line for line in block.lines
                       if not any((found := _item_id(line, s)) is not None and canonical_id(found) in wanted
                                  for s in template.itemised_sections())]
    return _render(blocks)


def insert_items(state_text: str, template: ProjectTemplate, heading: str, lines: Sequence[str]) -> str:
    """`state_text` with `lines` inserted after the last item of the itemised section titled `heading` (after its last
    non-blank line when it holds none). ValueError when the template has no itemised section of that heading or the
    state no such heading: the caller checks a home exists before it moves an item."""
    section = next((s for s in template.itemised_sections() if s.heading == heading), None)
    if section is None:
        raise ValueError(f"the template has no itemised section '{heading}'")
    blocks, _ = _split(state_text, template)
    block = next((b for b in blocks if b.heading == heading), None)
    if block is None:
        raise ValueError(f"the state has no section '{heading}'")
    at = _insert_at(block.lines, section)
    block.lines[at:at] = list(lines)
    return _render(blocks)


def drop_sections(state_text: str, template: ProjectTemplate) -> str:
    """`state_text` keeping only the sections whose heading the template names (each with its lines, in the order the
    document holds them); a section the template does not name and the text before the first heading are dropped. The
    skeleton of a child's state file from the skeleton of a whole project's."""
    blocks, _ = _split(state_text, template)
    known = set(template.headings())
    return _render([b for b in blocks if b.heading in known])


def _render(blocks: Sequence[_Block]) -> str:
    lines: List[str] = []
    for block in blocks:
        if block.heading is not None:
            lines.append(SECTION_HEADING_PREFIX + block.heading)
        lines.extend(block.lines)
    return "\n".join(lines)


def _item(line: str, section: StateSection) -> Optional[Tuple[str, str]]:
    """The (id, rest) of an item line of this section, or None."""
    found = section.item_id_pattern().fullmatch(line)
    return (found.group(1), found.group(2) or "") if found else None


def _item_id(line: str, section: StateSection) -> Optional[str]:
    item = _item(line, section)
    return item[0] if item else None


def _foreign_home(line: str, section: StateSection, template: ProjectTemplate) -> Optional[StateSection]:
    """The other itemised section whose item this line is, or None."""
    for other in template.itemised_sections():
        if other.heading != section.heading and _item_id(line, other) is not None:
            return other
    return None


def _section_ids(blocks: Sequence[_Block], section: StateSection) -> List[str]:
    """The item ids under every block of this section's heading, in order, repeats included."""
    ids: List[str] = []
    for block in blocks:
        if block.heading == section.heading:
            ids.extend(i for i in (_item_id(line, section) for line in block.lines) if i is not None)
    return ids


def _loose_ids(lines: Sequence[str], template: ProjectTemplate) -> Set[str]:
    """Every item id of any itemised section that leads one of these lines."""
    return {i for line in lines for s in template.itemised_sections() if (i := _item_id(line, s)) is not None}


def _regenerated(template: ProjectTemplate) -> Set[str]:
    return {s.heading for s in template.sections if s.section_class is SectionClass.REGENERATED}


def _holds_items(heading: Optional[str], template: ProjectTemplate) -> bool:
    """Whether a block is read for item ids: an itemised section or one the template does not name; never a
    regenerated or owner-only section, nor the text before the first heading (free text)."""
    if heading is None:
        return False
    section = next((s for s in template.sections if s.heading == heading), None)
    return section is None or section.section_class is SectionClass.ITEMISED


def _all_ids(state_text: str, template: ProjectTemplate, skip: Collection[str] = ()) -> Set[str]:
    """The id set of a state: ids leading a line of a block that holds items (`_holds_items`), outside `skip`."""
    blocks, _ = _split(state_text, template)
    return _loose_ids([line for b in blocks if b.heading not in skip and _holds_items(b.heading, template)
                       for line in b.lines], template)


# --- the merge -------------------------------------------------------------------------------------------------------

def _merge(previous_state: str, fold: FoldOutput, template: ProjectTemplate, fold_date: date, *,
           session_turns: int = 0, views: Optional[Callable[[str], Mapping[str, str]]] = None,
           dropped: Collection[str] = (),
           ) -> Tuple[str, List[str], List[FoldViolation], List[FoldViolation]]:
    violations: List[FoldViolation] = []
    warnings: List[FoldViolation] = []
    blocks, malformed = _split(previous_state, template)
    for line, heading in malformed:
        warnings.append(warning(
            FoldCheck.HEADING_MALFORMED, f"line {line!r} of the old state was read as '## {heading}' and rewritten",
            UIMessage.PROJECT_FOLD_WARN_HEADING_REWRITTEN, line=repr(line), heading=heading))
    regenerated = _regenerated(template)
    code_views = {s.heading for s in template.sections if s.view is not None}
    old_regenerated_ids = _loose_ids([line for b in blocks if b.heading in regenerated - code_views
                                      for line in b.lines], template)

    known = set(template.headings())
    bodies: Dict[str, List[str]] = {}
    carried: Dict[Optional[str], List[_Block]] = {None: []}
    anchor: Optional[str] = None
    for block in blocks[1:]:
        if block.heading in dropped:     # a detached module's section: it leaves the state
            continue
        if block.heading not in known:  # a section the template does not name: kept after the one it followed
            carried[anchor].append(block)
        elif block.heading not in bodies:
            bodies[block.heading] = list(block.lines)
            anchor = block.heading
            carried[anchor] = []
        else:
            warnings.append(warning(
                FoldCheck.HEADING_REPEATED,
                f"'## {block.heading}' was repeated in the old state; the repeat was joined to the first",
                UIMessage.PROJECT_FOLD_WARN_HEADING_REPEATED, heading=block.heading))
            if block.heading not in regenerated:
                bodies[block.heading].extend(block.lines)
    for section in template.sections:
        bodies.setdefault(section.heading, [""])

    warnings.extend(_rehome_items(bodies, template, [b for group in carried.values() for b in group]))

    regenerated_texts = [s.heading for s in template.sections
                         if s.section_class is SectionClass.REGENERATED and s.heading not in code_views]
    for heading in fold.sections:
        if heading in code_views:
            violations.append(FoldViolation(
                FoldCheck.SECTION_IS_CODE_VIEW,
                f"sections[{heading!r}] is written by code from dates, counts and registries; leave it out"))
        elif heading not in regenerated:
            violations.append(FoldViolation(
                FoldCheck.SECTION_NOT_REGENERATED,
                f"sections[{heading!r}] is not a regenerated section of this template; regenerated: "
                f"{regenerated_texts}"))

    everywhere = {canonical_id(i) for i in _all_ids(previous_state, template)}
    edits_by_section, edit_violations = _route_edits(fold.items, template)
    violations.extend(edit_violations)

    retired_lines: List[str] = []
    out: List[_Block] = [blocks[0], *carried[None]]
    for section in template.sections:
        body = bodies[section.heading]
        if section.view is not None:
            pass  # written below, from the merged state
        elif section.section_class is SectionClass.REGENERATED:
            text = fold.sections.get(section.heading)
            if text is None:
                violations.append(FoldViolation(
                    FoldCheck.REGENERATED_SECTION_MISSING,
                    f"sections[{section.heading!r}] is missing; a regenerated section is rewritten at every fold"))
            elif not text.strip():
                violations.append(FoldViolation(
                    FoldCheck.REGENERATED_SECTION_EMPTY,
                    f"sections[{section.heading!r}] is empty; say in words that there is nothing"))
            elif section.max_lines is not None and _filled_lines(text) > section.max_lines:
                violations.append(FoldViolation(
                    FoldCheck.REGENERATED_SECTION_TOO_LONG,
                    f"sections[{section.heading!r}] holds {_filled_lines(text)} lines, over its cap of "
                    f"{section.max_lines}; one line per entry"))
            else:
                warnings.extend(_shrank(section.heading, body, text, session_turns))
                body = text.strip("\n").split("\n") + [""]
        elif section.section_class is SectionClass.ITEMISED:
            body = _apply_edits(body, section, edits_by_section.get(section.heading, []), template, fold_date,
                                retired_lines, violations, everywhere)
        out.append(_Block(heading=section.heading, lines=body))
        out.extend(carried.get(section.heading, []))
    state_text = _render(out)
    if views is not None and code_views:
        texts = views(state_text)
        for block in out:
            if block.heading is not None and block.heading in texts:
                block.lines = texts[block.heading].split("\n") + [""]
        state_text = _render(out)

    for item_id in sorted(old_regenerated_ids - _all_ids(state_text, template)):
        warnings.append(warning(
            FoldCheck.ID_IN_REGENERATED_SECTION,
            f"{item_id} led a line of a regenerated section of the old state and is not an item of the new one",
            UIMessage.PROJECT_FOLD_WARN_ID_DROPPED, item=item_id))
    return state_text, retired_lines, violations, warnings


def _filled_lines(text: str) -> int:
    """The non-blank lines of a section text (what a section's `max_lines` counts)."""
    return sum(1 for line in text.split("\n") if line.strip())


def _shrank(heading: str, old_body: Sequence[str], new_text: str, session_turns: int) -> List[FoldViolation]:
    """A model-written regenerated section cut sharply after a long session: a warning (ACE's context collapse)."""
    old_chars = _visible("\n".join(old_body))
    new_chars = _visible(new_text)
    if (session_turns >= SHRINK_MIN_TURNS and old_chars >= SHRINK_MIN_CHARS
            and new_chars * 100 < old_chars * SHRINK_KEEP_PERCENT):
        return [warning(
            FoldCheck.REGENERATED_SECTION_SHRANK,
            f"'{heading}' went from {old_chars} to {new_chars} characters after a {session_turns}-turn session; "
            "durable knowledge belongs in items or registries", UIMessage.PROJECT_FOLD_WARN_SECTION_SHRANK,
            heading=heading, old=old_chars, new=new_chars, turns=session_turns)]
    return []


def _visible(text: str) -> int:
    """Characters a reader sees: no whitespace and no format characters (zero-width spaces and joiners, Cf)."""
    return sum(1 for char in text if not char.isspace() and unicodedata.category(char) != "Cf")


def _rehome_items(bodies: Dict[str, List[str]], template: ProjectTemplate,
                  unknown: Sequence[_Block]) -> List[FoldViolation]:
    """Move item lines that sit under another itemised section's heading, or under a heading the template does not
    name, to their own section, where the fold can update or retire them."""
    warnings: List[FoldViolation] = []
    for section in template.itemised_sections():
        bodies[section.heading] = _move_out(bodies[section.heading], section.heading, bodies, template, warnings,
                                            lambda line: _foreign_home(line, section, template))
    for block in unknown:
        block.lines = _move_out(block.lines, block.heading, bodies, template, warnings,
                                lambda line: next((s for s in template.itemised_sections()
                                                   if _item_id(line, s) is not None), None))
    return warnings


def _move_out(lines: Sequence[str], heading: Optional[str], bodies: Dict[str, List[str]], template: ProjectTemplate,
              warnings: List[FoldViolation],
              home_of: Callable[[str], Optional[StateSection]]) -> List[str]:
    kept: List[str] = []
    for line in lines:
        home = home_of(line)
        if home is None:
            kept.append(line)
            continue
        target = bodies[home.heading]
        target.insert(_insert_at(target, home), line)
        warnings.append(warning(
            FoldCheck.ITEM_IN_WRONG_SECTION,
            f"line {line.strip()!r} of the old state stood under '{heading}'; moved to '{home.heading}'",
            UIMessage.PROJECT_FOLD_WARN_ITEM_MOVED, line=repr(line.strip()), heading=heading, home=home.heading))
    return kept


def _route_edits(edits: Sequence[ItemEdit],
                 template: ProjectTemplate) -> Tuple[Dict[str, List[ItemEdit]], List[FoldViolation]]:
    """Each edit to the section its id prefix names; an unknown prefix and a second edit of one id are violations."""
    routed: Dict[str, List[ItemEdit]] = {}
    violations: List[FoldViolation] = []
    seen: Set[str] = set()
    for edit in edits:
        section = template.section_for_item_id(edit.item_id)
        if section is None:
            prefixes = [s.id_prefix for s in template.itemised_sections()]
            violations.append(FoldViolation(
                FoldCheck.ITEM_UNKNOWN_PREFIX, f"item {edit.item_id}: no itemised section has its prefix; "
                f"prefixes: {prefixes}"))
            continue
        if canonical_id(edit.item_id) in seen:
            violations.append(FoldViolation(
                FoldCheck.ITEM_EDITED_TWICE, f"item {edit.item_id} is edited more than once in this fold"))
            continue
        seen.add(canonical_id(edit.item_id))
        routed.setdefault(section.heading, []).append(edit)
    return routed, violations


def _apply_edits(body: List[str], section: StateSection, edits: Sequence[ItemEdit], template: ProjectTemplate,
                 fold_date: date, retired_lines: List[str], violations: List[FoldViolation],
                 everywhere: Set[str]) -> List[str]:
    """`everywhere`: the canonical ids leading a line anywhere in the old state (outside regenerated sections), so an
    add never takes an id that stands elsewhere, in any spelling."""
    lines = list(body)
    for edit in edits:
        matches = {i: item for i, line in enumerate(lines)
                   if (item := _item(line, section)) is not None and item[0] == edit.item_id}
        positions = list(matches)
        if edit.op is ItemOp.ADD:
            if positions or canonical_id(edit.item_id) in everywhere:
                violations.append(FoldViolation(
                    FoldCheck.ITEM_ADD_EXISTS, f"item {edit.item_id} already exists; use update"))
                continue
            lines.insert(_insert_at(lines, section), f"{edit.item_id} {edit.text}")
            continue
        if not positions:
            violations.append(FoldViolation(
                FoldCheck.ITEM_UNKNOWN_ID, f"item {edit.item_id} ({edit.op.value}) is not in '{section.heading}'"))
            continue
        if edit.op is ItemOp.UPDATE:
            lines[positions[0]] = f"{edit.item_id} {edit.text}"
            continue
        why = f" (reason: {edit.reason})" if edit.reason else ""
        for item_id, rest in matches.values():  # one log line per removed line: no text is lost
            retired_lines.append(template.log_line_format.render(
                fold_date, RETIRED_TAG, f"{item_id} {rest}".rstrip() + why))
        lines = [line for i, line in enumerate(lines) if i not in positions]
    return lines


def _insert_at(lines: Sequence[str], section: StateSection) -> int:
    """After the last item line; with no item, after the last non-blank line; else at the top."""
    for index in range(len(lines) - 1, -1, -1):
        if _item_id(lines[index], section) is not None:
            return index + 1
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip():
            return index + 1
    return 0
