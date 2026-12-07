"""A subproject: one part of a project, kept on its parent's record (alek-ops design `project_subprojects_design.md`
§4; RFC D18–D20 of `project_chain_ranking_rfc.md`).

A subproject is never a `Project`. It is an entry on its parent's record (`Project.subprojects`) plus one fold-owned
state file (`projects/<slug>/subprojects/<id lowercased>.md`); everything else that is per project (channel, session, fold,
prefix, inbox, reminders, spend, model, rules, modules, materials, notes) stays the parent's and serves the family.
`Subproject` has no children field and forbids extra fields, so depth 2 holds by construction. Ids are `S1`, `S2`…,
one past the highest ever on the record, never reused: a closed child stays on the record with its close and summary.

Every confirmed change of the family's structure appends one `StructureEvent` to `Project.structure` (append-only);
the fold writes one `[subproject]` log line per event (`structure_line`). `StructureChange` is what one transactional
write of the store applies, `StructureOutcome` what it came to.

Waived on purpose (one concept, several small types): the subproject entry, its close and summary, the structure
event and its kind, the change and its outcome, and the rules every entry point shares, so a child is checked in one
place.

Public interface:
    SUBPROJECT_ID, MAX_OPEN_SUBPROJECTS, SUBPROJECT_STATE_MAX_CHARS, SUBPROJECTS_FOLDER, REPLACED_OUTCOME,
    SUMMARY_FIELD_MAX_CHARS, SUBPROJECT_PURPOSE_MAX_CHARS
    purpose_problem(text) -> str?                 the one-line refusal of a purpose, or None
    SubprojectSummary                             what was done, what came of it, how it ended
    SubprojectClose                               a child's close: outcome, summary, when, by which proposal
    Subproject                                    one child entry on the parent's record
    StructureEventKind, StructureEvent            one confirmed change of the family's structure
    structure_line(event, *, new_item, stayed) -> str   the text of its `[subproject]` log line
    StructureChange, StructureOutcome             one structure write of the store and what it came to
    subproject_state_path(slug, sid) -> str
    next_subproject_id(children) -> str
    queued_for(structure, logged, sid, file_text) -> (OPENED event?, MOVED events)   what waits for the next fold
    queued_out(structure, logged, sid) -> MOVED events      the items queued to leave a part
    children_problem(children) -> str?            the refusal of a children list, or None
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Mapping, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .project_mode import ProjectModeEntry, mode_line, mode_problem, modes_problem

SUBPROJECT_ID = re.compile(r"S[1-9][0-9]{0,2}")
MAX_OPEN_SUBPROJECTS = 5
# A goal child carries the whole goal pack; half the project's cap is the least that holds a working goal. The state
# is never in the prompt (only the index line is), so the cap costs only the fold's and the ranker's input.
SUBPROJECT_STATE_MAX_CHARS = 6000
SUBPROJECTS_FOLDER = "subprojects"
# The close outcome of a child replaced by a new version (a type change: close `replaced`, open with `replaces`).
# Written only by code, never one of a type's `close_statuses`.
REPLACED_OUTCOME = "replaced"
SUMMARY_FIELD_MAX_CHARS = 400
# The purpose is the child's index line in the prompt and in the ranker's tree: one line, short.
SUBPROJECT_PURPOSE_MAX_CHARS = 150

_HEADING_LINE = "## "
_WORD = re.compile(r"\S+")


def _has_line_break(text: str) -> bool:
    return "\n" in text or "\r" in text


def purpose_problem(text: str) -> Optional[str]:
    """The one-line refusal of a subproject's purpose, or None: it says something, on one line, within
    `SUBPROJECT_PURPOSE_MAX_CHARS`."""
    if not text.strip():
        return "purpose is empty"
    if _has_line_break(text):
        return "purpose holds a line break; it is one line"
    if len(text) > SUBPROJECT_PURPOSE_MAX_CHARS:
        return f"purpose is {len(text)} characters, over the cap of {SUBPROJECT_PURPOSE_MAX_CHARS}"
    return None


class SubprojectSummary(BaseModel):
    """What a closed child leaves on the record: what was done, what came of it, how it ended. Owner-language text,
    written only by the owner's press of the proposal that drafted it; each field one paragraph."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    done: str
    result: str
    ending: str

    @field_validator("done", "result", "ending")
    @classmethod
    def _paragraph(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a summary field is empty")
        if len(value) > SUMMARY_FIELD_MAX_CHARS:
            raise ValueError(f"a summary field is {len(value)} characters, over the cap of {SUMMARY_FIELD_MAX_CHARS}")
        if _has_line_break(value):
            raise ValueError("a summary field is one paragraph, with no line break")
        if value.startswith(_HEADING_LINE):
            raise ValueError("a summary field starts with '## '")
        return value


class SubprojectClose(BaseModel):
    """A child's close: the outcome (`REPLACED_OUTCOME`, or one word of the type's `close_statuses`, which the service
    checks), the summary, when and in which session generation, and the proposal whose press closed it (None: the
    owner's own command). `folded` is set by the cut of the fold that applied the child's closing to its file; until
    then the child is folded as closing."""
    model_config = ConfigDict(extra="forbid")
    outcome: str
    summary: SubprojectSummary
    closed_at: datetime
    generation: int
    proposal: Optional[str]
    folded: bool = False

    @field_validator("outcome")
    @classmethod
    def _outcome(cls, value: str) -> str:
        if _WORD.fullmatch(value) is None:
            raise ValueError(f"a close outcome is one non-blank word, not {value!r}")
        return value

    @field_validator("closed_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("a close instant is timezone-aware")
        return value


class Subproject(BaseModel):
    """One child of a project, an entry on its parent's record: its id, the names the owner calls it by, its purpose
    (`description`, the one line of the prompt's index), its type (`template`) and append-only mode history, when and
    in which generation it opened and by which proposal (None: the owner's command), its close, and the closed child it
    replaces (a type change). No children field: depth 2 by construction."""
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str
    aliases: List[str] = []
    description: str
    template: str
    modes: List[ProjectModeEntry] = []
    created_at: datetime
    generation: int
    proposal: Optional[str]
    closed: Optional[SubprojectClose] = None
    replaces: Optional[str] = None

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if SUBPROJECT_ID.fullmatch(value) is None:
            raise ValueError(f"invalid subproject id: {value!r}")
        return value

    @field_validator("description")
    @classmethod
    def _purpose(cls, value: str) -> str:
        problem = purpose_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @model_validator(mode="after")
    def _modes_fit_the_type(self) -> "Subproject":
        problem = modes_problem(self.template, self.modes) or mode_problem(self.template, self.mode)
        if problem is not None:
            raise ValueError(problem)
        return self

    @property
    def mode(self) -> Optional[str]:
        """The current mode: the last entry of the history, None for a type without modes."""
        return self.modes[-1].mode if self.modes else None

    @property
    def is_open(self) -> bool:
        return self.closed is None


class StructureEventKind(str, Enum):
    """What a confirmed change of the family's structure did: a child opened, closed, changed mode, was renamed, or an
    item moved between contours."""
    OPENED = "opened"
    CLOSED = "closed"
    MODE = "mode"
    RENAMED = "renamed"
    MOVED = "moved"


class StructureEvent(BaseModel):
    """One entry of `Project.structure`, append-only: one per confirmed change. An event holds what it records as it
    was at the change, so its log line is rendered from the event alone (a later rename changes no earlier line).

    `subproject` is the child it is about (for `MOVED` the target contour, `""` the parent); `proposal` the draft whose
    press confirmed it (None: the owner's own command). By kind: `value` is the mode (OPENED), the new mode (MODE), the
    outcome (CLOSED) or the new title (RENAMED); `previous` the mode before (MODE) or the old title (RENAMED); OPENED
    also carries the child's `title`, its type (`template`), the closed child it `replaces` and the `brief` it opened
    with (the fold starts the child's state file from it); for MOVED, `item` the id of the item that moves, `source`
    the contour it leaves (`""` the parent, or a child id) and `value` its line as the proposal read it (shown in the
    views until the fold moves it; the fold takes the line from the file). A MOVED event records only what the owner
    confirmed: the fold moves the item, and decides there the id it takes (`subproject_moves.apply_structure`)."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: StructureEventKind
    subproject: str
    at: datetime
    proposal: Optional[str]
    value: Optional[str] = None
    previous: Optional[str] = None
    title: Optional[str] = None
    template: Optional[str] = None
    replaces: Optional[str] = None
    brief: Optional[str] = None
    item: Optional[str] = None
    source: Optional[str] = None


def _contour(ref: Optional[str]) -> str:
    return "the project" if not ref else ref


def structure_line(event: StructureEvent, *, new_item: Optional[str] = None, stayed: Optional[str] = None) -> str:
    """The text of the fold's `[subproject]` log line for one structure event, English and code-written, rendered from
    the event alone. A MOVED line's first word is the id of the item (the fold's retired-id reading relies on it), and
    its end is what the fold made of the move: `new_item` the id the item took there (none or the same: it kept its
    id), or `stayed` why it did not move; a MODE line is the child's id and the `[mode]` line's text."""
    sid = event.subproject
    # No draft code, as in the `[mode]` line: the owner may be quoted the line.
    confirmed = ("confirmed by the owner's press of a proposal" if event.proposal
                 else "confirmed by the owner's command")
    if event.kind is StructureEventKind.MODE:
        entry = ProjectModeEntry(mode=event.value or "", since=event.at, generation=0, proposal=event.proposal)
        return f"{sid} {mode_line(entry, event.previous)}"
    if event.kind is StructureEventKind.OPENED:
        kind = f"{event.template}, {event.value}" if event.value else (event.template or "")
        replacing = f", replacing {event.replaces}" if event.replaces else ""
        return f"{sid} opened: {event.title or sid} ({kind}){replacing}, {confirmed}"
    if event.kind is StructureEventKind.CLOSED:
        return f"{sid} closed as {event.value}, {confirmed}"
    if event.kind is StructureEventKind.RENAMED:
        return f"{sid} renamed {event.value} (was {event.previous}), {confirmed}"
    if stayed is not None:
        return (f"{event.item} stayed in {_contour(event.source)}, not moved to {_contour(sid)}: {stayed}; the move "
                f"was {confirmed}")
    took = f" as {new_item}" if new_item and new_item != event.item else ""
    return f"{event.item} moved from {_contour(event.source)} to {_contour(sid)}{took}, {confirmed}"


@dataclass(frozen=True, kw_only=True)
class StructureChange:
    """One structure write of the store (`ProjectStorePort.change_structure`), applied in one transaction: the children
    it opens, the closes, the modes appended and the names set (title, aliases, description) by child id, the events it
    appends, the proposal whose press it is (None: the owner's command), the digest of the children list the proposal
    read (`children_digest`; None: not checked) and the current mode each mode change read. It writes the record only:
    the files of a change (a new child's state file, the items moved) are written by the next fold."""
    opens: Tuple[Subproject, ...] = ()
    closes: Mapping[str, SubprojectClose]
    modes: Mapping[str, ProjectModeEntry]
    names: Mapping[str, Tuple[str, Tuple[str, ...], str]]
    events: Tuple[StructureEvent, ...]
    proposal: Optional[str]
    expected_digest: Optional[str]
    expected_modes: Mapping[str, Optional[str]] = field(default_factory=dict)


class StructureOutcome(str, Enum):
    """What a structure write came to: applied; already applied (an event of this proposal is stored: a repeated
    press, nothing written); no such project; the project is closed; the children list or a mode is not the one the
    caller read; or refused by the record's rules."""
    APPLIED = "applied"
    ALREADY = "already"
    NO_PROJECT = "no_project"
    ARCHIVED = "archived"
    CHANGED = "changed"
    REFUSED = "refused"


def subproject_file_name(sid: str) -> str:
    """The file name inside `subprojects/` for a child id: the workspace accepts lowercase paths only, so `S1` is `s1.md`."""
    return f"{sid.lower()}.md"


def subproject_state_path(slug: str, sid: str) -> str:
    """The workspace path of a child's fold-owned state file (the id in lower case: `projects/<slug>/subprojects/s1.md`)."""
    return f"projects/{slug}/{SUBPROJECTS_FOLDER}/{subproject_file_name(sid)}"


def _number(sid: str) -> int:
    return int(sid[1:])


def next_subproject_id(children: Sequence[Subproject]) -> str:
    """The id a new child takes: one past the highest ever on the record (closed children count), never reused."""
    return f"S{max((_number(c.id) for c in children), default=0) + 1}"


def queued_for(structure: Sequence[StructureEvent], logged: int, sid: str,
               file_text: str) -> Tuple[Optional[StructureEvent], Tuple[StructureEvent, ...]]:
    """What of child `sid` waits for the next fold: the structure events past the fold's watermark (`logged`, the
    session's `structure_logged`) are on the record but in no file yet. The child's OPENED event among them, and the
    MOVED events of the items to move into it, in order.

    One rule for "written yet", for every view: a child whose file (`file_text`, its live text) holds text is written.
    So the OPENED event is None once the file has text, even in the window where a fold wrote the file and its cut has
    not moved the watermark yet."""
    waiting = structure[logged:]
    opened = None if file_text.strip() else next(
        (e for e in waiting if e.kind is StructureEventKind.OPENED and e.subproject == sid), None)
    moves = tuple(e for e in waiting if e.kind is StructureEventKind.MOVED and e.subproject == sid)
    return opened, moves


def queued_out(structure: Sequence[StructureEvent], logged: int, sid: str) -> Tuple[StructureEvent, ...]:
    """The MOVED events past the fold's watermark (`logged`) of the items to move out of child `sid`, in order: they
    stay in its file until the next fold moves them."""
    return tuple(e for e in structure[logged:] if e.kind is StructureEventKind.MOVED and (e.source or "") == sid)


def children_problem(children: Sequence[Subproject]) -> Optional[str]:
    """The one-line refusal of a record's children list, or None: unique ids, at most `MAX_OPEN_SUBPROJECTS` open, and
    each `replaces` naming an entry of the list closed as `REPLACED_OUTCOME`."""
    ids = [c.id for c in children]
    if len(set(ids)) != len(ids):
        return "subproject ids are unique"
    open_count = sum(1 for c in children if c.is_open)
    if open_count > MAX_OPEN_SUBPROJECTS:
        return f"{open_count} subprojects are open, over the cap of {MAX_OPEN_SUBPROJECTS}"
    by_id = {c.id: c for c in children}
    for child in children:
        if child.replaces is None:
            continue
        replaced = by_id.get(child.replaces)
        if replaced is None or replaced.closed is None or replaced.closed.outcome != REPLACED_OUTCOME:
            return f"{child.id} replaces {child.replaces}, which is not a subproject closed as {REPLACED_OUTCOME}"
    return None
