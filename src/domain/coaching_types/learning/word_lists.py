"""The lists code computes from a course's words, each defined here and nowhere else (COACHING_PLATFORM_RFC §5.6.1,
§5.6.2). Pure.

**The learner's three lists.** Asked what they have learnt and what comes next, a learner is told three different
things, which never read as one pool:

| List | What is in it |
|---|---|
| learnt | the phrases that hold: recalled on two later days after their lesson, no recheck pending (`topic_map.is_held`) |
| under review | every other phrase still kept, a parked one included: taught, not yet holding. Said only when asked for |
| next | the phrases the next lesson line brings, taken from the pack's phrase items the line names; when it names none, what the line is about in plain words |

A dropped word is in no list. A phrase that held and then failed is under review again: the list says how it stands
now, not that it once held.

**Today's words**, what the daily practice and the summary speak of. Over the words due and not yet answered today
(`word_schedule.due_today`), the most overdue first:

| Field | What it is |
|---|---|
| `due` | how many are due, all of them |
| `round_ids` | the round: at most `ROUND_CAP`, 20 |
| `smaller_ids` | the lighter round for a learner who has been quiet: at most `SMALLER_ROUND`, 15 |
| `stuck_ids` | the words that keep failing although reviewed, in rounds today (`learning_signal_finders.stuck_finding`) |

A round in a pause is at most `PAUSE_ROUND`, 5: the first of `round_ids`.

This module holds the lists' shapes, waiving the one-public-class rule.

Public interface:
    SMALLER_ROUND, PAUSE_ROUND
    WordsToday(due, round_ids, smaller_ids, stuck_ids), words_today(records, day) -> WordsToday
    learnt(phrases), under_review(phrases) -> tuple[Phrase, ...]
    NextUp(phrases, about), next_up(items, what, phrase_records) -> NextUp
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Iterable, Mapping, Sequence, Tuple

from ...project_registry import RegistryRecord
from .learning_signal_finders import known_words, stuck_finding
from .topic_map import Phrase, is_held
from .word_schedule import due_today

SMALLER_ROUND: Final[int] = 15
PAUSE_ROUND: Final[int] = 5


@dataclass(frozen=True)
class WordsToday:
    """The words of one day (module docstring); the ids are those of the words ledger, most overdue first."""

    due: int = 0
    round_ids: Tuple[str, ...] = ()
    smaller_ids: Tuple[str, ...] = ()
    stuck_ids: Tuple[str, ...] = ()


def words_today(records: Sequence[RegistryRecord], day: date) -> WordsToday:
    """`day`'s words over the ledger's lines; a line whose clock does not read is in none."""
    round_, later = due_today(known_words(records), day)
    ids = tuple(w.record_id for w in round_)
    stuck = tuple(r.record_id for r in records if stuck_finding(r, day) is not None)
    return WordsToday(len(round_) + len(later), ids, ids[:SMALLER_ROUND], stuck)


def learnt(phrases: Iterable[Phrase]) -> Tuple[Phrase, ...]:
    """The phrases that hold, in the order given."""
    return tuple(p for p in phrases if p.clock.dropped is None and is_held(p.clock))


def under_review(phrases: Iterable[Phrase]) -> Tuple[Phrase, ...]:
    """The phrases kept that do not hold yet, or no longer do, in the order given."""
    return tuple(p for p in phrases if p.clock.dropped is None and not is_held(p.clock))


@dataclass(frozen=True)
class NextUp:
    """What the next lesson brings: its phrases as the pack words them, or, when its line names none, what the line is
    about (`about`); one of the two is empty."""

    phrases: Tuple[str, ...] = ()
    about: str = ""


def next_up(items: Sequence[str], what: str, phrase_records: Iterable[Mapping[str, Any]]) -> NextUp:
    """The next line's phrases: its pack `items` found among `phrase_records` (the records of the programme's own copy
    of the pack that are phrases), in the line's order; else `what`."""
    texts = {str(r.get("id")): str(r.get("text") or "") for r in phrase_records}
    named = tuple(texts[item] for item in items if texts.get(item))
    return NextUp(phrases=named) if named else NextUp(about=" ".join(what.split()))
