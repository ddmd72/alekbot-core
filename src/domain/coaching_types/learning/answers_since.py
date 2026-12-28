"""What a course item's label does not know yet: the answers given after it was written (COACHING_PLATFORM_RFC §5.6.1). Pure.

A label stands until somebody writes it anew, and lessons go on meanwhile. Whoever plans from the page of the items (`pages.py`)
would take a stale label for the state of things, so the page says beside it on which days the item came right or wrong since. An answer is of a
label when it names the item, or a typical mistake of it, in the label's skill or in none (`lesson_rule.LabelOf`). A day is said
once for each outcome, in the order of the answers, and one slip of a call is one miss (`fold_gaps.each_slip_once`). Only the last `RECENT_DAYS` days are read: for an older label the page says that.

Public interface:
    AnswersSince(things)(facts, evidence) -> (label) -> str       "" with no later answer; made once for a page
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable, Dict, Final, Iterable, List, Tuple

from ...coaching.api import RECENT_DAYS, EvidenceRecord, Facts, ValueRecord
from .fold_gaps import each_slip_once, failed
from .lesson_rule import CourseThings

_SINCE: Final[str] = "since then"
_CUT: Final[str] = f"{_SINCE}, of the last {RECENT_DAYS} days alone"
_Answer = Tuple[date, datetime, str, str]                   # when, in which skill ("" for none), and how it came


@dataclass(frozen=True)
class AnswersSince:
    """A class, so that two descriptors built from one package are equal."""

    things: CourseThings

    def __call__(self, facts: Facts, evidence: Iterable[EvidenceRecord]) -> Callable[[ValueRecord], str]:
        mistaken = self.things.mistaken_items(facts)
        of: Dict[str, List[_Answer]] = {}
        for e in sorted(each_slip_once(evidence, mistaken), key=lambda e: (e.envelope.on, e.envelope.at)):
            named = {str(i) for i in (e.fields.get("item"), mistaken.get(str(e.fields.get("mistake") or ""))) if i}
            for item in named:
                of.setdefault(item, []).append((e.envelope.on, e.envelope.at, str(e.fields.get("skill") or ""),
                                                "wrong" if failed(e) else "right"))
        read_from = facts.day - timedelta(days=RECENT_DAYS)

        def since(label: ValueRecord) -> str:
            item, _, skill = (label.key or "").partition(":")
            written = label.envelope
            later = [f"{how} on {on.isoformat()}" for on, at, of_skill, how in of.get(item, ())
                     if (on, at) > (written.on, written.at) and (not skill or of_skill in ("", skill))]
            return f"{_CUT if written.on < read_from else _SINCE}: {', '.join(dict.fromkeys(later))}" if later else ""

        return since
