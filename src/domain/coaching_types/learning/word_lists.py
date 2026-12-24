"""The lists code computes from a course's words, each defined here and nowhere else (COACHING_PLATFORM_RFC §5.6.1,
§5.6.2). Pure.

**The learner's three lists.** Asked what they have learnt and what comes next, a learner is told three different
things, which never read as one pool:

| List | What is in it |
|---|---|
| learnt | the phrases that hold: recalled on two later days after their lesson, no recheck pending (`topic_map.is_held`) |
| under review | every other phrase still kept, a parked one included: taught, not yet holding. Said only when asked for |
| next | the phrases the next lesson line brings: those the line itself words (`to_say`), else those of the pack's phrase items it names; when it gives none, what the line is about in plain words. One the learner was given before is left out by whoever holds their words (`call_word_lists.py`) |

**A pack's phrase item is mostly a description**, in the course's own working language, of what is done with words
("asking the way"), and the phrases that do it stand in it in double quotes. Only these can be said, so only they are
"next"; the description never is, nor is an item's text with nothing in quotes, since nothing tells a phrase from a
description there.

**A line's `to_say`** is a field of the coach's own, which nothing asks for or checks: a list, or a text with `;` or a new
line between the phrases. It is taken as written, a note beside a phrase too. Two phrases are the same (`same_phrase`)
when their words are, whatever the case, the spaces, the marks around them and a note in brackets behind; one of several
forms (`uno / una`) is each of them, and one with a gap (`…`, within or at the end) is every phrase that has its words
around whatever fills the gap. A note of the coach's among them ("one question", in words of the course's own) cannot be
told from a phrase by code: it is the same as no phrase the learner has, and who reads the list out is told of it.

A dropped word is in no list. A phrase that held and then failed is under review again: the list says how it stands
now, not that it once held.

**Today's words**, what the daily practice and the summary speak of. Over the words due and not yet answered today
(`word_schedule.due_today`), the most overdue first:

| Field | What it is |
|---|---|
| `due` | how many are due, all of them |
| `round_ids` | the round: at most `ROUND_CAP`, 20 |
| `smaller_ids` | the lighter round for a learner who has been quiet: one word, an easy one, another each day (below); none when none is due |
| `stuck_ids` | the words that keep failing although reviewed, in rounds today (`learning_signal_finders.stuck_finding`) |

A round in a pause is at most `PAUSE_ROUND`, 5: the first of `round_ids`.

**The one word of a quiet day** (`smaller_ids`). A learner who does not answer is met with the thing they can do, and not
with the same one every evening. The easy words are the due ones answered right the last time, those that held longest
first; with fewer than two of them, the two easiest of all that are due. Of these the day asks the one asked longest ago.
What the silent days before asked is kept nowhere: it is worked out again from the first of them, since no word's clock
moves while nobody answers. So two days in a row ask the same word only when no other is due.

**How the words go** (`words_going`), what the chat's summary says of them beside how many are due:

| Field | What it is |
|---|---|
| `kept` | how many words are kept, a parked one included |
| `due` | the words due and not answered today, the most overdue first, all of them |
| `before`, `before_on` | how many stood due `DIRECTION_DAYS` ago, before that day's answers; None when no word was kept then |
| `new` | the words added in the last `NEW_DAYS` |
| `passed`, `missed` | the words answered today, by the day's first answer |
| `last_on`, `last_right`, `last_missed` | the last day before `day` on which words were answered, how many were right, and those missed; None when none was |
| `failing` | the words that keep failing (`word_leech.py`, as `stuck_ids`), each with the misses its rule counted, the one missed last first; only words that fail now (`learning_signal_finders.failing_now`) |

**Today is the day asked for, the course's**, which ends at 04:00, while a word's result is dated by the learner's
calendar day. So a result dated after that day, given past midnight, is of today; one given past midnight and looked at
after 04:00 counts with the new day, since the ledger keeps no hour.

The past number is worked out from each word's own history, since no count is kept: its clock is replayed up to that
day. What leaves no trace in the history (an earlier parking, a reset, a hold at a correction) is not in it, so it shows
a direction and is no statistic.

This module holds the lists' shapes, waiving the one-public-class rule.

Public interface:
    PAUSE_ROUND
    WordsToday(due, round_ids, smaller_ids, stuck_ids)
    words_today(records, day, last_active=None) -> WordsToday      `last_active`: the day the learner's silence is counted from
    word_records(rows) -> the ledger's lines, from the rows the facts carry
    DIRECTION_DAYS, NEW_DAYS
    Failing(word, finding), WordsGoing(...), words_going(records, day) -> WordsGoing
    learnt(phrases), under_review(phrases) -> tuple[Phrase, ...]
    to_say(value) -> the phrases of a line's `to_say`, as written
    quoted(items, phrase_records) -> the phrases in quotes in the pack's phrase items `items`
    same_phrase(said, word) -> bool             `said`: a line's or a pack's; `word`: the learner's list has it so
    NextUp(phrases, about), next_up(items, what, phrase_records, said=None) -> NextUp      `said`: the line's `to_say`
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Tuple

from ...project_registry import RegistryRecord
from .item_clock import answered
from .learning_signal_finders import failing_now, known_records, last_miss, stuck_finding
from .topic_map import Phrase, is_held, name_key
from .word_leech import LeechFinding
from .word_schedule import DueWord, WordClock, WordResult, due_today, new_word

PAUSE_ROUND: Final[int] = 5
DIRECTION_DAYS: Final[int] = 4      # far enough back to show a direction, near enough that the course was the same
NEW_DAYS: Final[int] = 14
_REPLAYED: Final[int] = 14      # the silent days worked out again: past the ladder no day asks, and a chat waits for this
_SAID: Final = re.compile(r'"([^"]+)"')      # a phrase in the text of a pack's phrase item
_BETWEEN: Final = re.compile(r"[;\n]")       # what parts the phrases of a line's `to_say`
_FORMS: Final = re.compile(r"\s*/\s*")
_NOTE: Final = re.compile(r"\s*\([^()]*\)\s*$")
_GAP: Final = re.compile(r"…|\.\.\.")
_MARKS: Final[str] = " .,;:!¡?¿…\"'«»“”"


@dataclass(frozen=True)
class WordsToday:
    """The words of one day (module docstring); the ids are those of the words ledger, most overdue first."""

    due: int = 0
    round_ids: Tuple[str, ...] = ()
    smaller_ids: Tuple[str, ...] = ()
    stuck_ids: Tuple[str, ...] = ()


def word_records(rows: Iterable[Mapping[str, Any]]) -> List[RegistryRecord]:
    """The lines of the words ledger, from the rows the type's facts and a page's reads carry; a line that did not parse
    has its id alone, and no fields."""
    return [RegistryRecord(str(r["id"]), "", {k: str(v) for k, v in r.items() if k != "id"} or None) for r in rows]


def _easy(words: Sequence[DueWord], day: date) -> List[DueWord]:
    """The words a quiet day may ask, the easiest first (module docstring)."""
    first, rest = due_today(words, day)
    ranked = sorted((*first, *rest), key=lambda w: (not _right_last(w.clock), -w.clock.step))      # stable: then the most overdue
    right = [w for w in ranked if _right_last(w.clock)]
    return right if len(right) > 1 else ranked[:2]


def _right_last(clock: WordClock) -> bool:
    return bool(clock.history) and clock.history[-1].result is WordResult.PASS


def _one_word(words: Sequence[DueWord], day: date, last_active: Optional[date]) -> Tuple[str, ...]:
    """The one word `day` asks a quiet learner (module docstring)."""
    asked: Dict[str, date] = {}
    chosen: Optional[DueWord] = None
    first = last_active + timedelta(days=1) if last_active is not None else day
    on = min(max(first, day - timedelta(days=_REPLAYED)), day)
    while on <= day:
        chosen = min(_easy(words, on), key=lambda w: asked.get(w.record_id, date.min), default=None)
        if chosen is not None:
            asked[chosen.record_id] = on
        on += timedelta(days=1)
    return (chosen.record_id,) if chosen is not None else ()


def words_today(records: Sequence[RegistryRecord], day: date, last_active: Optional[date] = None) -> WordsToday:
    """`day`'s words over the ledger's lines; a line whose clock does not read is in none."""
    known = known_records(records)
    words = [w for _, w in known]
    round_, later = due_today(words, day)
    ids = tuple(w.record_id for w in round_)
    stuck = tuple(w.record_id for r, w in known if stuck_finding(r, day, w.clock) is not None)
    return WordsToday(len(round_) + len(later), ids, _one_word(words, day, last_active), stuck)


@dataclass(frozen=True)
class Failing:
    """A word that keeps failing, with the rule that found it and the misses the rule counted."""

    word: DueWord
    finding: LeechFinding


@dataclass(frozen=True)
class WordsGoing:
    """How the words go on one day (module docstring)."""

    kept: int = 0
    due: Tuple[DueWord, ...] = ()
    before: Optional[int] = None
    before_on: Optional[date] = None
    new: Tuple[DueWord, ...] = ()
    passed: Tuple[DueWord, ...] = ()
    missed: Tuple[DueWord, ...] = ()
    last_on: Optional[date] = None
    last_right: int = 0
    last_missed: Tuple[DueWord, ...] = ()
    failing: Tuple[Failing, ...] = ()


def _clock_on(clock: WordClock, day: date) -> Optional[WordClock]:
    """`clock` as the day `day` began; None for a word that was not kept yet, or no longer. With no answer since, the
    clock now is that of then."""
    if clock.added > day or (clock.dropped is not None and clock.dropped <= day):
        return None
    if not any(entry.day >= day for entry in clock.history):
        return replace(clock, dropped=None)
    then = new_word(clock.added)
    for entry in clock.history:
        if entry.day >= day:
            break
        then = answered(then, entry.result, entry.day)
    return then


def words_going(records: Sequence[RegistryRecord], day: date) -> WordsGoing:
    """How the ledger's words go on `day`; a line whose clock does not read is in none of it."""
    known = known_records(records)
    words = [w for _, w in known]
    first, rest = due_today(words, day)
    today = {w.record_id: w.clock.history[-1].result for w in words
             if w.clock.history and w.clock.history[-1].day >= day}
    then = day - timedelta(days=DIRECTION_DAYS)
    kept = [clock for w in words if (clock := _clock_on(w.clock, then)) is not None]
    failing = tuple(sorted((Failing(w, finding) for r, w in known if (finding := failing_now(r, day, w.clock)) is not None),
                           key=lambda f: last_miss(f.word.clock), reverse=True))
    results = [(w, e) for w in words for e in w.clock.history if e.day < day]
    last = max((e.day for _, e in results), default=None)
    return WordsGoing(
        last_on=last, last_right=sum(1 for _, e in results if e.day == last and e.result is WordResult.PASS),
        last_missed=tuple(w for w, e in results if e.day == last and e.result is WordResult.FAIL),
        kept=sum(1 for w in words if w.clock.dropped is None),
        due=first + rest, before=sum(1 for c in kept if c.in_rounds(then) and c.due <= then) if kept else None,
        before_on=then if kept else None,
        new=tuple(w for w in words if w.clock.added > day - timedelta(days=NEW_DAYS)),
        passed=tuple(w for w in words if today.get(w.record_id) is WordResult.PASS),
        missed=tuple(w for w in words if today.get(w.record_id) is WordResult.FAIL), failing=failing)


def learnt(phrases: Iterable[Phrase]) -> Tuple[Phrase, ...]:
    """The phrases that hold, in the order given."""
    return tuple(p for p in phrases if p.clock.dropped is None and is_held(p.clock))


def under_review(phrases: Iterable[Phrase]) -> Tuple[Phrase, ...]:
    """The phrases kept that do not hold yet, or no longer do, in the order given."""
    return tuple(p for p in phrases if p.clock.dropped is None and not is_held(p.clock))


@dataclass(frozen=True)
class NextUp:
    """What the next lesson brings: its phrases as they are said, or, when its line gives none, what the line is about
    (`about`); one of the two is empty."""

    phrases: Tuple[str, ...] = ()
    about: str = ""


def to_say(value: Any) -> Tuple[str, ...]:
    sent = value if isinstance(value, (list, tuple)) else _BETWEEN.split(value) if isinstance(value, str) else ()
    return tuple(dict.fromkeys(said for said in (" ".join(str(p).split()) for p in sent) if said))


def quoted(items: Iterable[str], phrase_records: Iterable[Mapping[str, Any]]) -> Tuple[str, ...]:
    """Each once, in the order of `items`."""
    texts = {str(r.get("id")): str(r.get("text") or "") for r in phrase_records}
    return tuple(dict.fromkeys(" ".join(said.split()) for item in items for said in _SAID.findall(texts.get(item, ""))
                               if said.strip()))


def _forms(text: str) -> Tuple[Tuple[str, ...], ...]:
    """The forms of a phrase as they are compared, each the words around its gaps; the last is "" for one that ends open.
    A gap before the first word says nothing."""
    forms = ([name_key(words.strip(_MARKS)) for words in _GAP.split(part.strip().rstrip("?!"))]
             for part in _FORMS.split(_NOTE.sub("", text)))
    return tuple(tuple(form[1:] if len(form) > 1 and not form[0] else form) for form in forms if any(form))


def _fills(form: Tuple[str, ...], word: str) -> bool:
    """Whether `word` is `form` with its gaps filled, each by one word at least; the last one may stand empty."""
    if len(form) == 1:
        return word == form[0]
    pattern = r"\s.+\s".join(re.escape(words) for words in form if words)
    return re.fullmatch(pattern + (r"(?:\s.+)?" if not form[-1] else ""), word) is not None


def same_phrase(said: str, word: str) -> bool:
    known = [" … ".join(w for w in form if w) for form in _forms(word)]
    return any(_fills(form, w) for form in _forms(said) for w in known)


def next_up(items: Sequence[str], what: str, phrase_records: Iterable[Mapping[str, Any]], said: Any = None) -> NextUp:
    """The next line's phrases, each once and in its order: those it words itself (`said`), else what stands in quotes in
    its pack `items` found among `phrase_records` (the phrase records of the programme's own copy of the pack); else
    `what`."""
    named = to_say(said) or quoted(items, phrase_records)
    return NextUp(phrases=named) if named else NextUp(about=" ".join(what.split()))
