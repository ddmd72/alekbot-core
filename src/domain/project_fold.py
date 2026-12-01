"""The fold of a project session (PROJECT_CHANNELS_RFC §5.5): the model's output, the state merge and the post-fold
checks. Pure: stdlib only, no I/O; nothing here calls a model or writes a file.

Why the checks exist: a model that rewrites a state document whole loses detail abruptly ("context collapse"), so the
fold never rewrites `state.md` as a whole. It names new text for the regenerated sections and edits items by stable id;
code builds the new `state.md` from the template's section list and refuses a result that lost structure. A failed
check is fed back to the model once, then the fold fails and nothing is written.

Flow: `parse_fold_output` (the fold JSON, `json.loads`, ValueError on bad JSON or shape — no regex fallback) ->
`apply_fold` (merge + every check) -> `FoldApplication` (the new `state.md`, the log lines to append, the violations,
the warnings; empty violations = pass). `check_state` is the structural part alone (headings, size, item caps, item
homes), usable on any `state.md`, e.g. a template's skeleton.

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
  which also tells the next session the section was considered;
- itemised: item lines (one per item, the id first after an optional `- `/`* ` bullet: `T07 · topic · status`) are
  merged by id in place — `add` appends after the last item, `update` replaces the line, `retire` removes every line
  of that id and records one `[retired]` log line per removed line, dated with the fold's date, whose text is the
  removed item (`T07 rest`); other lines of the section are kept and count for nothing;
- owner-only: untouched.
Text before the first heading and sections the template does not name are kept, each after the template section it
followed. A template section missing from the old state is re-created (empty unless the fold fills it).

The id set. An item id counts wherever it leads a line outside the regenerated sections (itemised, owner-only, unnamed
sections, the text before the first heading), so text moved out of an itemised section by a broken heading is still
seen. Regenerated sections are left out on purpose: their text is replaced at every fold, so an id the model once wrote
there (a plan for an item not yet added) would otherwise "vanish" at the next fold and fail it with no edit that could
satisfy the check; such ids are reported as warnings instead.

Only code writes `[retired]` lines; a model log line dated outside the session (by default: other than the fold's date)
is a violation. Known limit: an id retired in an EARLIER fold can be added again unless the caller passes the ids
retired so far (`retired_ids`, read from the log history; the fold runner owns that read).

The module holds several small types of one concept (the fold) on purpose, waiving the one-public-class rule.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .project_template import RETIRED_TAG, SECTION_HEADING_PREFIX, ProjectTemplate, SectionClass, StateSection

_ITEM_ID = re.compile(r"[A-Z]{1,3}\d+")
_FOLD_KEYS = ("sections", "items", "log", "keep", "off_topic")
_HEADING_LIKE = re.compile(r"\s*#+\s*(.*?)[\s#]*")
# Every line boundary str.splitlines knows except "\n": a model text with one would split differently in a reader.
_OTHER_LINE_BREAKS = re.compile("[\r\v\f\x1c\x1d\x1e\x85  ]")


class ItemOp(str, Enum):
    """An edit of one item of an itemised section."""

    ADD = "add"
    UPDATE = "update"
    RETIRE = "retire"


@dataclass(frozen=True)
class ItemEdit:
    """One item edit by stable id; `text` is the item line after the id (None for `retire`)."""

    op: ItemOp
    item_id: str
    text: Optional[str] = None


@dataclass(frozen=True)
class FoldOutput:
    """The fold JSON: regenerated section texts by heading, item edits, log lines, kept and off-topic turn numbers."""

    sections: Mapping[str, str]
    items: Tuple[ItemEdit, ...]
    log: Tuple[str, ...]
    keep: Tuple[int, ...]
    off_topic: Tuple[int, ...]


class FoldCheck(str, Enum):
    """The name of a violated rule or a repaired defect; the value is what feedback and logs carry."""

    HEADING_MISSING = "heading_missing"
    HEADING_OUT_OF_ORDER = "heading_out_of_order"
    HEADING_MALFORMED = "heading_malformed"
    HEADING_REPEATED = "heading_repeated"
    STATE_OVER_CAP = "state_over_cap"
    ITEM_CAP_EXCEEDED = "item_cap_exceeded"
    ITEM_IN_WRONG_SECTION = "item_in_wrong_section"
    ID_VANISHED = "id_vanished"
    ID_IN_REGENERATED_SECTION = "id_in_regenerated_section"
    RETIRED_ID_STILL_PRESENT = "retired_id_still_present"
    ITEM_ID_REUSED = "item_id_reused"
    LOG_LINE_FORMAT = "log_line_format"
    LOG_TAG_UNKNOWN = "log_tag_unknown"
    LOG_DATE_INVALID = "log_date_invalid"
    LOG_DATE_OUT_OF_RANGE = "log_date_out_of_range"
    LOG_RETIRED_BY_MODEL = "log_retired_by_model"
    TURN_NOT_IN_SESSION = "turn_not_in_session"
    TURN_LISTED_TWICE = "turn_listed_twice"
    REGENERATED_SECTION_MISSING = "regenerated_section_missing"
    REGENERATED_SECTION_EMPTY = "regenerated_section_empty"
    SECTION_NOT_REGENERATED = "section_not_regenerated"
    ITEM_UNKNOWN_PREFIX = "item_unknown_prefix"
    ITEM_ADD_EXISTS = "item_add_exists"
    ITEM_UNKNOWN_ID = "item_unknown_id"
    ITEM_EDITED_TWICE = "item_edited_twice"


@dataclass(frozen=True)
class FoldViolation:
    """One violated rule (or, in `FoldApplication.warnings`, one repaired defect) with a one-line detail fit to be fed
    back to the model."""

    check: FoldCheck
    detail: str


@dataclass(frozen=True)
class FoldApplication:
    """The result of applying a fold: the new `state.md`, the log lines to append (the fold's, then the retired
    lines code wrote), every violation, and the defects of the old state the merge repaired (`warnings`, which never
    block); write nothing unless `violations` is empty."""

    state_text: str
    log_lines: Tuple[str, ...]
    violations: Tuple[FoldViolation, ...] = field(default=())
    warnings: Tuple[FoldViolation, ...] = field(default=())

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
        if key not in _FOLD_KEYS:
            raise ValueError(f"fold output: unknown field '{key}'")
    return FoldOutput(sections=_parse_sections(data["sections"]), items=_parse_items(data["items"]),
                      log=_parse_log(data["log"]), keep=_parse_turns(data["keep"], "keep"),
                      off_topic=_parse_turns(data["off_topic"], "off_topic"))


def apply_fold(previous_state: str, fold: FoldOutput, template: ProjectTemplate, session_seqs: Collection[int],
               fold_date: date, *, session_start: Optional[date] = None,
               retired_ids: Collection[str] = ()) -> FoldApplication:
    """Merge the fold into `previous_state` and run every check (merge violations first, then the post-fold checks).
    A model log line must be dated from `session_start` (default: `fold_date`) to `fold_date`; `retired_ids` are the
    ids retired by earlier folds, which an `add` may not reuse."""
    state_text, retired_lines, merge_violations, warnings = _merge(previous_state, fold, template, fold_date)
    model_log = _check_model_log(fold, template, session_start or fold_date, fold_date)
    log_lines = tuple(fold.log) + tuple(retired_lines)
    checks = check_fold(previous_state, state_text, log_lines, fold, template, session_seqs, retired_ids=retired_ids)
    return FoldApplication(state_text=state_text, log_lines=log_lines,
                           violations=tuple(merge_violations) + tuple(model_log) + tuple(checks),
                           warnings=tuple(warnings))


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
        for block in blocks:
            if block.heading != section.heading:
                continue
            for line in block.lines:
                home = _foreign_home(line, section, template)
                if home is not None:
                    violations.append(FoldViolation(
                        FoldCheck.ITEM_IN_WRONG_SECTION,
                        f"line {line.strip()!r} is under '{section.heading}' but its id belongs to '{home.heading}'"))
    return violations


def check_fold(previous_state: str, new_state: str, log_lines: Sequence[str], fold: FoldOutput,
               template: ProjectTemplate, session_seqs: Collection[int], *,
               retired_ids: Collection[str] = ()) -> List[FoldViolation]:
    """The post-fold checks: `check_state` on the new state; no item id of the old state gone unless a `[retired]`
    line of `log_lines` names it, and no retired id still present; no `add` of an id in `retired_ids`; every log line
    in the template's format with a known tag and a real date; every `keep` and `off_topic` number a turn of the session
    being folded, listed once in one of the two."""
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
        if tag not in template.log_tags:
            violations.append(FoldViolation(
                FoldCheck.LOG_TAG_UNKNOWN, f"log line {line!r}: tag {tag!r} is not one of {list(template.log_tags)}"))
        if _date(day) is None:
            violations.append(FoldViolation(FoldCheck.LOG_DATE_INVALID, f"log line {line!r}: {day!r} is not a date"))
        if tag == RETIRED_TAG:
            retired_now.add(text.split()[0])
    before = _all_ids(previous_state, template)
    after = _all_ids(new_state, template)
    for item_id in sorted(before - after - retired_now):
        violations.append(FoldViolation(
            FoldCheck.ID_VANISHED, f"item {item_id} left state.md without a [{RETIRED_TAG}] log line"))
    for item_id in sorted(retired_now & after):
        violations.append(FoldViolation(
            FoldCheck.RETIRED_ID_STILL_PRESENT,
            f"item {item_id} has a [{RETIRED_TAG}] log line but is still in state.md; retire it with an item edit"))
    earlier = set(retired_ids)
    for edit in fold.items:
        if edit.op is ItemOp.ADD and edit.item_id in earlier:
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
    return violations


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
            if key not in ("op", "id", "text"):
                raise ValueError(f"{where}: unknown field '{key}'")
        try:
            op = ItemOp(entry.get("op"))
        except ValueError:
            raise ValueError(f"{where}.op must be one of {[o.value for o in ItemOp]}") from None
        item_id = entry.get("id")
        if not isinstance(item_id, str) or not _ITEM_ID.fullmatch(item_id):
            raise ValueError(f"{where}.id must be an item id: 1-3 upper-case letters and digits")
        text = entry.get("text")
        if op is ItemOp.RETIRE:
            if "text" in entry:
                raise ValueError(f"{where}: a retire edit carries no text")
        elif not isinstance(text, str) or not text.strip() or "\n" in text:
            raise ValueError(f"{where}.text must be one non-empty line")
        else:
            _no_other_breaks(text, f"{where}.text")
        edits.append(ItemEdit(op=op, item_id=item_id, text=None if op is ItemOp.RETIRE else text))
    return tuple(edits)


def _parse_log(raw: Any) -> Tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(line, str) for line in raw):
        raise ValueError("fold output: 'log' must be a list of text lines")
    for index, line in enumerate(raw):
        _no_other_breaks(line, f"fold output: log[{index}]")
    return tuple(raw)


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
    """The model's own log lines: never `[retired]` (code writes those from retire edits), dated within the session."""
    violations: List[FoldViolation] = []
    for line in fold.log:
        parsed = template.log_line_format.match(line)
        if parsed is None:
            continue  # reported by check_fold
        day, tag, _ = parsed
        if tag == RETIRED_TAG:
            violations.append(FoldViolation(
                FoldCheck.LOG_RETIRED_BY_MODEL,
                f"log line {line!r}: [{RETIRED_TAG}] lines are written by code; retire the item with an item edit"))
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


def _all_ids(state_text: str, template: ProjectTemplate) -> Set[str]:
    """The id set of a state: ids leading a line anywhere outside the regenerated sections (see the docstring)."""
    blocks, _ = _split(state_text, template)
    skip = _regenerated(template)
    return _loose_ids([line for b in blocks if b.heading not in skip for line in b.lines], template)


# --- the merge -------------------------------------------------------------------------------------------------------

def _merge(previous_state: str, fold: FoldOutput, template: ProjectTemplate,
           fold_date: date) -> Tuple[str, List[str], List[FoldViolation], List[FoldViolation]]:
    violations: List[FoldViolation] = []
    warnings: List[FoldViolation] = []
    blocks, malformed = _split(previous_state, template)
    for line, heading in malformed:
        warnings.append(FoldViolation(
            FoldCheck.HEADING_MALFORMED, f"line {line!r} of the old state was read as '## {heading}' and rewritten"))
    regenerated = _regenerated(template)
    old_regenerated_ids = _loose_ids([line for b in blocks if b.heading in regenerated for line in b.lines], template)

    known = set(template.headings())
    bodies: Dict[str, List[str]] = {}
    carried: Dict[Optional[str], List[_Block]] = {None: []}
    anchor: Optional[str] = None
    for block in blocks[1:]:
        if block.heading not in known:  # a section the template does not name: kept after the one it followed
            carried[anchor].append(block)
        elif block.heading not in bodies:
            bodies[block.heading] = list(block.lines)
            anchor = block.heading
            carried[anchor] = []
        else:
            warnings.append(FoldViolation(
                FoldCheck.HEADING_REPEATED,
                f"'## {block.heading}' was repeated in the old state; the repeat was joined to the first"))
            if block.heading not in regenerated:
                bodies[block.heading].extend(block.lines)
    for section in template.sections:
        bodies.setdefault(section.heading, [""])

    warnings.extend(_rehome_items(bodies, template))

    regenerated_texts = [s.heading for s in template.sections if s.section_class is SectionClass.REGENERATED]
    for heading in fold.sections:
        if heading not in regenerated:
            violations.append(FoldViolation(
                FoldCheck.SECTION_NOT_REGENERATED,
                f"sections[{heading!r}] is not a regenerated section of this template; regenerated: "
                f"{regenerated_texts}"))

    edits_by_section, edit_violations = _route_edits(fold.items, template)
    violations.extend(edit_violations)

    retired_lines: List[str] = []
    out: List[_Block] = [blocks[0], *carried[None]]
    for section in template.sections:
        body = bodies[section.heading]
        if section.section_class is SectionClass.REGENERATED:
            text = fold.sections.get(section.heading)
            if text is None:
                violations.append(FoldViolation(
                    FoldCheck.REGENERATED_SECTION_MISSING,
                    f"sections[{section.heading!r}] is missing; a regenerated section is rewritten at every fold"))
            elif not text.strip():
                violations.append(FoldViolation(
                    FoldCheck.REGENERATED_SECTION_EMPTY,
                    f"sections[{section.heading!r}] is empty; say in words that there is nothing"))
            else:
                body = text.strip("\n").split("\n") + [""]
        elif section.section_class is SectionClass.ITEMISED:
            body = _apply_edits(body, section, edits_by_section.get(section.heading, []), template, fold_date,
                                retired_lines, violations)
        out.append(_Block(heading=section.heading, lines=body))
        out.extend(carried.get(section.heading, []))
    state_text = _render(out)

    for item_id in sorted(old_regenerated_ids - _all_ids(state_text, template)):
        warnings.append(FoldViolation(
            FoldCheck.ID_IN_REGENERATED_SECTION,
            f"{item_id} led a line of a regenerated section of the old state and is not an item of the new one"))
    return state_text, retired_lines, violations, warnings


def _rehome_items(bodies: Dict[str, List[str]], template: ProjectTemplate) -> List[FoldViolation]:
    """Move item lines that sit under another itemised section's heading to their own section."""
    warnings: List[FoldViolation] = []
    for section in template.itemised_sections():
        kept: List[str] = []
        for line in bodies[section.heading]:
            home = _foreign_home(line, section, template)
            if home is None:
                kept.append(line)
                continue
            target = bodies[home.heading]
            target.insert(_insert_at(target, home), line)
            warnings.append(FoldViolation(
                FoldCheck.ITEM_IN_WRONG_SECTION,
                f"line {line.strip()!r} of the old state stood under '{section.heading}'; moved to '{home.heading}'"))
        bodies[section.heading] = kept
    return warnings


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
        if edit.item_id in seen:
            violations.append(FoldViolation(
                FoldCheck.ITEM_EDITED_TWICE, f"item {edit.item_id} is edited more than once in this fold"))
            continue
        seen.add(edit.item_id)
        routed.setdefault(section.heading, []).append(edit)
    return routed, violations


def _apply_edits(body: List[str], section: StateSection, edits: Sequence[ItemEdit], template: ProjectTemplate,
                 fold_date: date, retired_lines: List[str], violations: List[FoldViolation]) -> List[str]:
    lines = list(body)
    for edit in edits:
        matches = {i: item for i, line in enumerate(lines)
                   if (item := _item(line, section)) is not None and item[0] == edit.item_id}
        positions = list(matches)
        if edit.op is ItemOp.ADD:
            if positions:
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
        for item_id, rest in matches.values():  # one log line per removed line: no text is lost
            retired_lines.append(template.log_line_format.render(
                fold_date, RETIRED_TAG, f"{item_id} {rest}".rstrip()))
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
