"""The fold of a project with subprojects: one call folds the family, code applies it per contour (docs: alek-ops design
`project_subprojects_design.md`; RFC D18-D20 of `project_chain_ranking_rfc.md`). Pure: stdlib and domain only.

The family is the project and its open subprojects. The fold's output carries the project's own parts (sections, items,
log, keep, off_topic, status, ...) and, under `subprojects`, one part per child it folds (`ChildFold`: sections, items,
status). `apply_family_fold` applies the project's part to its `state.md` and each child's part to the child's state
file, each by `apply_fold` and its own template, then checks what only the family can see: a part for every child the
caller folds and for no other, and no item id leading lines in two contours (one id space per family). The fold never
moves an item between contours: moves are made by code at the fold, from the moves the owner confirmed by his press,
before the model's inputs are built (`subproject_moves.apply_structure`, keeping an item's id when the target prefix is
the same and otherwise giving it the next free id of the family there), so the texts this function receives already
show them, and so does every file the model read.
The project's own part is the only one with a log: the family's log lines are the project's, and a line a child's part
caused (a `[retired]` line) is written to the same log with the child's id after its first word (`MS2 (S1) ...`), so
the id stays the line's first word, which the retired-id reading relies on.

A closing child (`FoldChild.closing`: the outcome it closes with) is folded as closing: its status is the outcome,
whatever the model proposed; `REPLACED_OUTCOME` closes the file with the type's last close status (a goal `dropped`, an
area `closed`).

The structure lines (`[subproject]` lines of `Project.structure` entries no earlier fold logged, each saying what the
fold made of its event: a move done under which id, or why the item stayed) are the caller's input and come out as the
project's own code-written lines, after its `[mode]` lines.

`render_closed_subprojects` is the rendering of the closed children of a record, the file `subprojects/closed.md`: the
bot reads it to learn closed parts exist and what became of them; the record stays the source.

Pure and deterministic: the same inputs give the same output (the fold task's re-apply rule).

Waived on purpose: `FoldChild` is the one small type beside the functions of this concept.

Public interface:
    FoldChild                                          one subproject the fold folds
    CLOSED_SUBPROJECTS_FILE                            the path of the closed list, relative to the project's folder
    apply_family_fold(...) -> FoldApplication
    render_closed_subprojects(children, slug) -> str
"""
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Collection, Dict, List, Mapping, Optional, Sequence, Tuple

from .project_checks import FoldCheck, FoldViolation
from .project_fold import FoldApplication, FoldOutput, apply_fold, item_ids
from .project_template import SUBPROJECT_TAG, ProjectTemplate, canonical_id
from .subproject import REPLACED_OUTCOME, SUBPROJECTS_FOLDER, Subproject, subproject_state_path

CLOSED_SUBPROJECTS_FILE = f"{SUBPROJECTS_FOLDER}/closed.md"
_PARENT = "the project"


@dataclass(frozen=True)
class FoldChild:
    """One subproject the fold folds: its entry on the record, its composed template (`compose_child`) and, when it is
    folded as closing, the outcome it closes with (`REPLACED_OUTCOME` or one word of its type's close statuses)."""

    subproject: Subproject
    template: ProjectTemplate
    closing: Optional[str] = None


def _closing_status(child: FoldChild) -> str:
    """The status a closing child's file gets: the outcome; a replaced child's the type's last close status."""
    outcome = child.closing or ""
    if outcome != REPLACED_OUTCOME:
        return outcome
    if not child.template.close_statuses:
        raise ValueError(f"the type of {child.subproject.id} has no close status to end a replaced part with")
    return child.template.close_statuses[-1]


def _prefixed(sid: str, violation: FoldViolation) -> FoldViolation:
    return replace(violation, detail=f"subproject {sid}: {violation.detail}")


def _tagged(line: str, sid: str, source: ProjectTemplate, target: ProjectTemplate) -> str:
    """A child's log line in the project's format, its text's first word followed by ` (<sid>)`."""
    parsed = source.log_line_format.match(line)
    if parsed is None:
        return line
    day, tag, text = parsed
    try:
        when = date.fromisoformat(day)
    except ValueError:
        return line
    first, space, rest = text.partition(" ")
    return target.log_line_format.render(when, tag, f"{first} ({sid}){space}{rest}")


def _contours(parent_state: str, parent_template: ProjectTemplate, children: Sequence[FoldChild],
              child_states: Mapping[str, str]) -> Dict[str, List[str]]:
    """The contours (the project's `the project`, each child's id) each canonical item id leads a line in."""
    found: Dict[str, List[str]] = {}
    for item_id in item_ids(parent_state, parent_template):
        found.setdefault(canonical_id(item_id), []).append(_PARENT)
    for child in children:
        text = child_states.get(child.subproject.id)
        if text is None:
            continue
        for item_id in item_ids(text, child.template):
            found.setdefault(canonical_id(item_id), []).append(child.subproject.id)
    return found


def apply_family_fold(parent_state: str, fold: FoldOutput, parent_template: ProjectTemplate,
                      children: Sequence[FoldChild], child_texts: Mapping[str, str], session_seqs: Collection[int],
                      fold_date: date, *, structure_lines: Sequence[Tuple[date, str]] = (),
                      **apply_fold_kwargs: Any) -> FoldApplication:
    """Apply a family's fold: the project's part to `parent_state` (every `apply_fold_kwargs` goes to it; its notes
    folders are the family's and its code lines are `structure_lines`, tagged `subproject`), each child's part to
    `child_texts[<id>]` (a child with no text yet starts from none, so the merge writes its skeleton) by the child's
    template, with the arguments that hold for a part (`session_start`, `retired_ids`, `owner_turns`,
    `owner_turns_by_seq`, and `note_paths` with the notes the project's part appends). A child with no part is a
    `SUBPROJECT_PART_MISSING` violation and is not applied; a part for an id not in `children` a
    `SUBPROJECT_PART_UNKNOWN` one. An item id that leads lines in two contours of the new states, and did not in the
    old, is `ITEM_ID_DUPLICATE`. Violations and warnings of a child carry `subproject <id>: ` before their detail. The
    log lines are the project's, then each child's in id order. Raises ValueError for a replaced child whose type has no
    close status."""
    parts = dict(fold.subprojects)
    folders = sorted({t.notes_folder for t in (parent_template, *(c.template for c in children))
                      if t.notes_folder is not None})
    parent = apply_fold(
        parent_state, replace(fold, subprojects={}), parent_template, session_seqs, fold_date,
        notes_folders=folders, code_lines=[(day, SUBPROJECT_TAG, text) for day, text in structure_lines],
        **apply_fold_kwargs)
    violations: List[FoldViolation] = list(parent.violations)
    warnings: List[FoldViolation] = list(parent.warnings)
    known = {c.subproject.id for c in children}
    for sid in sorted(set(parts) - known, key=_number):
        violations.append(FoldViolation(
            FoldCheck.SUBPROJECT_PART_UNKNOWN,
            f"subprojects[{sid!r}]: {sid} is not a subproject folded in this call; its part is not applied"))
    child_args = {key: apply_fold_kwargs[key] for key in
                  ("session_start", "retired_ids", "owner_turns", "owner_turns_by_seq") if key in apply_fold_kwargs}
    notes = {*apply_fold_kwargs.get("note_paths", ()), *fold.appends}
    states: Dict[str, str] = {}
    statuses: Dict[str, str] = {}
    log_lines: List[str] = list(parent.log_lines)
    for child in sorted(children, key=lambda c: _number(c.subproject.id)):
        sid = child.subproject.id
        part = parts.get(sid)
        if part is None:
            violations.append(FoldViolation(
                FoldCheck.SUBPROJECT_PART_MISSING,
                f"subprojects has no part for {sid} ({child.subproject.title}); give one for every subproject "
                "this fold folds"))
            continue
        status = _closing_status(child) if child.closing is not None else part.status
        applied = apply_fold(
            child_texts.get(sid, ""),
            FoldOutput(sections=part.sections, items=part.items, log=(), keep=(), off_topic=(), status=status),
            child.template, session_seqs, fold_date, project_name=child.subproject.title,
            closing=child.closing is not None, notes_folders=folders, note_paths=notes,
            **child_args)
        violations.extend(_prefixed(sid, v) for v in applied.violations)
        warnings.extend(_prefixed(sid, w) for w in applied.warnings)
        states[sid] = applied.state_text
        if applied.status is not None:
            statuses[sid] = applied.status
        log_lines.extend(_tagged(line, sid, child.template, parent_template) for line in applied.log_lines)
    before = _contours(parent_state, parent_template, children, child_texts)
    after = _contours(parent.state_text, parent_template, children, states)
    for item_id, where in sorted(after.items()):
        if len(where) > 1 and len(before.get(item_id, ())) < 2:
            violations.append(FoldViolation(
                FoldCheck.ITEM_ID_DUPLICATE,
                f"item {item_id} leads lines in {where}; an id is unique across the project and its subprojects "
                "(a moved item is retired in one place and added in the other)"))
    return replace(parent, log_lines=tuple(log_lines), violations=tuple(violations), warnings=tuple(warnings),
                   child_states=states, child_statuses=statuses)


def _number(sid: str) -> int:
    return int(sid[1:])


def render_closed_subprojects(children: Sequence[Subproject], slug: str) -> str:
    """The file `CLOSED_SUBPROJECTS_FILE` from the record: one entry per closed child in id order, `## <id> · <title> ·
    <type>[, <mode>] · closed <day> as <outcome>`, then its summary (`Done`, `Came of it`, `Ended`) and `Final state:`
    the path of its state file, a blank line between entries; empty when none is closed. Written from the record alone and
    rewritten whole: the record is the source, this file its rendering."""
    entries: List[str] = []
    for child in sorted(children, key=lambda c: _number(c.id)):
        closed = child.closed
        if closed is None:
            continue
        kind = f"{child.template}, {child.mode}" if child.mode else child.template
        entries.append("\n".join((
            f"## {child.id} · {child.title} · {kind} · closed {closed.closed_at.date().isoformat()} as "
            f"{closed.outcome}",
            f"Done: {closed.summary.done}",
            f"Came of it: {closed.summary.result}",
            f"Ended: {closed.summary.ending}",
            f"Final state: {subproject_state_path(slug, child.id)}")))
    return "\n\n".join(entries) + "\n" if entries else ""
