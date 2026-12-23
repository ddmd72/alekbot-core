"""One line over the versions of a unit plan (COACHING_PLATFORM_RFC §5.3.2, §5.3.4). Pure.

Within a version a line is its id. Across versions it is its words (`what`), since a line put in before it moves every id
after it. Words that two lines of either version share tell neither: no id is given for them, rather than a wrong one. A
line with no words, or of a version that was not read, is told in its own version alone.

This is the one place that says so. What a chat's summary shows of a line (`standing.py`) and which earlier sittings the
closing rule counts toward it (`sittings.counted`) both ask here, so the summary never shows as answered what the rule
asks for again.

Public interface:
    lines_of(plan) -> its lines, each (id, fields)
    fields_of(line, versions) -> its fields in its own version; None: not found
    words_of(line, versions) -> its words; its id when it has none, or its version was not read
    like(line, plan, versions) -> the ids in `plan` of every line with the words of `line`
    id_in(line, plan, versions) -> the id `line` has in `plan`, or None
    same_line(a, b, versions) -> whether two sittings' lines are one line of one attempt at the unit
    since(line, versions) -> the first day a version held `line`; None when its own was not read
"""
from __future__ import annotations

from datetime import date
from typing import Any, Mapping, Optional, Sequence, Tuple

from .records import PlanRecord, SittingLine
from .write_rules import line_ids

Fields = Mapping[str, Any]


def same_words(words: str) -> str:
    """What two lines' words are compared by: neither case nor spacing tells them apart."""
    return " ".join(words.casefold().split())


def lines_of(plan: Optional[PlanRecord]) -> Tuple[Tuple[str, Fields], ...]:
    return tuple(zip(line_ids(plan.for_, plan.outline), plan.outline)) if plan is not None else ()


def _version(line: SittingLine, versions: Sequence[PlanRecord]) -> Optional[PlanRecord]:
    return next((p for p in versions if p.envelope.id == line.plan), None)


def _ids_of(words: str, plan: Optional[PlanRecord]) -> Tuple[str, ...]:
    return tuple(i for i, f in lines_of(plan) if same_words(str(f.get("what") or i)) == same_words(words))


def fields_of(line: SittingLine, versions: Sequence[PlanRecord]) -> Optional[Fields]:
    return dict(lines_of(_version(line, versions))).get(line.line)


def _what(line: SittingLine, versions: Sequence[PlanRecord]) -> str:
    return str((fields_of(line, versions) or {}).get("what") or "")


def words_of(line: SittingLine, versions: Sequence[PlanRecord]) -> str:
    return _what(line, versions) or line.line


def like(line: SittingLine, plan: Optional[PlanRecord], versions: Sequence[PlanRecord]) -> Tuple[str, ...]:
    return _ids_of(words_of(line, versions), plan)


def id_in(line: SittingLine, plan: Optional[PlanRecord], versions: Sequence[PlanRecord]) -> Optional[str]:
    if plan is not None and line.plan == plan.envelope.id:
        return line.line
    if not _what(line, versions):
        return None
    there = like(line, plan, versions)
    return there[0] if len(there) == 1 and len(like(line, _version(line, versions), versions)) == 1 else None


def same_line(a: SittingLine, b: SittingLine, versions: Sequence[PlanRecord]) -> bool:
    if (a.unit, a.attempt) != (b.unit, b.attempt):
        return False
    if a.plan == b.plan:
        return a == b
    return id_in(a, _version(b, versions), versions) == b.line


def since(line: SittingLine, versions: Sequence[PlanRecord]) -> Optional[date]:
    if _version(line, versions) is None:
        return None
    return min((p.envelope.on for p in versions if p.for_ == line.unit and id_in(line, p, versions) is not None),
               default=None)
