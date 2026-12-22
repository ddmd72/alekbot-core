"""Builders for the tests of a Learning course's records: the shipped words ledger's lines, a lesson's sitting, facts.
Every word is a marker, every date invented.

    PACKAGES, TEMPLATE, WORDS                        the shipped packages, composed template and words ledger
    word(id, step, due, **clock) -> str              a line of words.md
    words_file(*lines) -> str
    lesson(on, line="u1:l1", outcome=..., **record) -> SittingRecord
    facts(*values, day=DAY, sittings=(), **typed) -> Facts   `typed`: the type facts a provider gave
"""
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Dict, Tuple

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.coaching.facts import Facts, TypeFacts
from src.domain.coaching.names import Outcome
from src.domain.coaching.records import SittingLine, SittingRecord, ValueRecord
from src.domain.coaching_types.learning.boxes import LESSON
from src.domain.coaching_types.learning.word_schedule import WordClock, WordResult
from src.domain.project_template import ProjectType, RegistryRole
from tests.support.coaching_store_kit import closed, sitting

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
TEMPLATE = PACKAGES.compose("toy-course", ProjectType.LEARNING, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]
DAY = date(2027, 3, 8)


def word(id_: str, step: int = 1, due: date = DAY, text: str = "", block: str = "", origin: str = "lesson",
         measure: str = "", **clock: Any) -> str:
    """One line of words.md, its word `toy <id>` unless given."""
    fails = sum(1 for entry in clock.get("history", ()) if entry.result is WordResult.FAIL)
    state = WordClock(**{"added": DAY - timedelta(days=90), "step": step, "due": due, "recheck": None, "lapses": fails,
                         "history": (), **clock})
    fields = {"word": text or f"toy {id_}", "meaning": "", "use": "", "measure": measure, **state.fields(),
              "block": block, "origin": origin}
    return " · ".join([id_, *(fields[f.name] or "-" for f in WORDS.fields)])


def words_file(*lines: str) -> str:
    return "\n".join(lines) + "\n"


def lesson(on: date, line: str = "u1:l1", outcome: Outcome = Outcome.DONE, **record: Any) -> SittingRecord:
    """A lesson held and closed on `on`; `line` is a unit's line, or `trial`."""
    held = sitting(1, on, box=LESSON)
    at_line = line if ":" not in line else SittingLine(plan="plan-1", version=1, unit="u1", attempt=1, line=line)
    return replace(closed(held), line=at_line, outcome=outcome, record=record, closed_by="tutor")


def facts(*values: ValueRecord, day: date = DAY, sittings: Tuple[SittingRecord, ...] = (), smaller: Tuple[str, ...] = (),
          **typed: Any) -> Facts:
    held: Dict[str, Tuple[ValueRecord, ...]] = {}
    for v in values:
        held[v.attribute] = held.get(v.attribute, ()) + (v,)
    return Facts(day=day, values=held, recent_sittings=sittings,
                 sittings=tuple(s for s in sittings if s.performed_on == day),
                 type_facts=TypeFacts(content_due=bool(typed.get("content_due")), smaller=smaller, typed=typed))
