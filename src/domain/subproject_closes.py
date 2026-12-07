"""The closes of a proposal that closes subprojects, checked in one place (cards SP7 and SP8): a restructure's and a
single close's (`ProjectStructureService`), and the close of the whole project with its open children
(`ProjectManagementService.propose_close`, owner decision 6: one proposal closes them all, each with its own summary).
Pure: stdlib and domain only.

Each entry names an open subproject, an outcome of that subproject's own type (`close_statuses`; `REPLACED_OUTCOME`,
set by code, for one a new subproject of the same proposal replaces) and a three-part summary. An entry that names a
child twice, one that is not open, an outcome the type does not close with and a summary that is not whole are refused
with the one line the caller hands to the model.

Public interface:
    close_specs(project, entries, replaced, statuses_of) -> List[CloseSpec]
    missing_closes(project, specs) -> List[str]     the open subprojects `specs` does not close
"""
from typing import AbstractSet, Callable, List, Mapping, Sequence, Tuple

from pydantic import ValidationError

from .exceptions import ProjectDraftRejected
from .project import Project
from .project_proposal import CloseSpec
from .subproject import REPLACED_OUTCOME, SubprojectSummary


def close_specs(project: Project, entries: Sequence[Mapping[str, object]], replaced: AbstractSet[str],
                statuses_of: Callable[[str], Tuple[str, ...]]) -> List[CloseSpec]:
    """The `CloseSpec` of each entry (`subproject`, `outcome`, `done`, `result`, `ending`) over `project`'s children;
    `replaced` the ids new subprojects of the proposal replace (closed as `REPLACED_OUTCOME` whatever outcome the entry
    gives, and each must be closed here); `statuses_of(type)` the type's `close_statuses`. ProjectDraftRejected."""
    specs: List[CloseSpec] = []
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        sid = str(entry.get("subproject") or "")
        child = project.subproject(sid)
        if child is None or not child.is_open or sid in seen:
            open_ids = ", ".join(c.id for c in project.open_subprojects) or "none"
            raise ProjectDraftRejected(f"closes[{i}]: {sid!r} is not an open subproject named once; open ones: "
                                       f"{open_ids}")
        seen.add(sid)
        outcome = str(entry.get("outcome") or "")
        if sid in replaced:
            outcome = REPLACED_OUTCOME
        else:
            allowed = statuses_of(child.template)
            if outcome not in allowed:
                raise ProjectDraftRejected(
                    f"closes[{i}]: outcome {outcome!r} does not close a {child.template}; "
                    + (f"one of {list(allowed)}" if allowed else "a subproject of this type cannot be closed"))
        try:
            summary = SubprojectSummary(done=str(entry.get("done") or ""), result=str(entry.get("result") or ""),
                                        ending=str(entry.get("ending") or ""))
        except ValidationError as e:
            raise ProjectDraftRejected(f"closes[{i}]: {e.errors()[0]['msg']}") from None
        specs.append(CloseSpec(id=sid, outcome=outcome, summary=summary))
    unclosed = sorted(replaced - seen)
    if unclosed:
        raise ProjectDraftRejected(f"replaces names {unclosed}, which the proposal does not close: close the replaced "
                                   "subproject in the same proposal, with its summary")
    return specs


def missing_closes(project: Project, specs: Sequence[CloseSpec]) -> List[str]:
    """The ids of `project`'s open subprojects that `specs` does not close, in id order."""
    closing = {s.id for s in specs}
    return [c.id for c in project.open_subprojects if c.id not in closing]
