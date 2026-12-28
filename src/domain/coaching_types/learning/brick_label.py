"""How a form or a phrase block stands in one skill after a talk was read: in writing after a sitting, in speaking after a call (COACHING_PLATFORM_RFC §5.7;
`docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

The model marks what today's words show; what the brick is called follows by rule from that mark and everything on record, so that
two meetings join and the learner can be shown which words a label rests on:

| The reading, with what is on record | The label |
|---|---|
| right and whole, two free right quotes on record, no miss on the day of the last of them or after it | whole: `known_paper` in writing, `said_right` in speaking (`lesson_rule.WHOLE_IN`) |
| the same, with such a miss | `in_part` |
| right otherwise, with a free quote | `in_part` and its corner, never in place of a known one: that keeps its name, and loses the day of a check that was due |
| the same in speaking, called whole over one free quote | `in_part`, its corner `SECOND_SENTENCE` |
| doubtful | `shaky` |
| wrong | `unknown`; `shaky` when a free right quote is on record too |
| nothing of it reached the record | none |

- **A free quote** is a right verdict on record: a copied one gets none (`talk_answer.py`, `fold_bricks.py`). Two over the same words
  of one message, the tutor's and the reading's, are one. So are two with equal words wherever they stand (`said_words.same`: case,
  accents and punctuation let go): a sentence sent again shows nothing new.
- **A right answer never lowers a label.** One goes down only when a miss is on record that no right answer came after, whatever
  the mark: a doubtful reading that quotes nothing wrong leaves a better label as it stands.
- `assumed` gives way to any mark, `too_early` to a right one; an excused brick is not touched, and `known_use` is the tutor's alone to give.
- **The check.** `in_part` keeps the corner not seen in `check`, behind `CORNER`; a brick that is whole loses it. Both take
  away the day of the next check, which was for something that did not hold. An `unknown` or `shaky` one keeps its check. After a
  lesson it is to be asked again `CHECK_AFTER` the day of today's words, so that what was missed comes back while the lesson is near;
  should the reading come later than that, on the day after it. The sitting today's words come from decides, so a lesson read
  together with an assessment keeps its day. An assessment sets none: what it found is for the map to place.

**After the review of a lesson's call** (`recounted`) no reading has gone over the bricks, and the answers its review wrote are all there is.
A label in speaking that is there is counted anew from them by the same table: only right is `right`, only wrong is `wrong`, both are
`doubtful`. A review names no corner, so what it finds right is never whole: it makes no label `said_right`, and leaves the corner on
record as it is. A miss sets the day of the next check, as in a lesson. A brick with no label gets none, and `known_use` is left to
the tutor, whom the fold asks about a miss (`fold_gaps.py`).

**A call read late.** The answers of a call may be judged days after it, and a miss of a later day may be on record by then. Right
answers from before that miss move no label in speaking, neither in a reading nor in a recount.

The label cites the records today's quotes rest on, a whole one also the right ones that make it whole. The same reading over the
same record gives the same label, which then stands already (`fold_amends.py`).

Public interface:
    CORNER                                                 what stands in `check` before the corner not seen
    SECOND_SENTENCE                                        the corner of a brick shown whole in one sentence of a call
    CHECK_AFTER
    label_key(brick, skill=SKILL) -> str                   the key of its label in that skill
    apart(rights) -> tuple of EvidenceRecord               the right answers that are quotes of their own, the oldest first
    label_of(held, record, now, reading, check_on=None, skill=SKILL) -> fields | None          the table. `record`: every answer on the
                                                           brick in the skill, the oldest first; `now`: those today's quotes rest on;
                                                           `check_on`: the day of the next check, None: no day is set
    brick_labels(talk, things, shelf, readings, numbers, lessons=(), skill=SKILL) -> tuple of FoldWrite         items of the kind `label`, over a talk
                                                           read anew after the quotes were written; `numbers`: the turns under reading;
                                                           `lessons`: those of them that are a lesson's
    recounted(talk, things, shelf, path) -> tuple of FoldWrite         the same after the review of the lesson's call kept as `path`
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Collection, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Tuple

from ...code_signal import signal_value
from ...coaching.api import EvidenceRecord, FoldTalk, FoldWrite, ValueRecord
from ...emphasis import as_read
from .fold_amends import LABEL
from .fold_gaps import Shelf, failed, same_place
from .fold_judging import SKILL, words_overlap
from .lesson_rule import IN_PART, KNOWN, WHOLE_IN, CourseThings, LabelOf
from .said_words import same
from .talk_answer import DOUBTFUL, RIGHT, WRONG, BrickReading
from .vocabulary import ERROR, VERDICT

CORNER: Final[str] = "not seen yet: "
SECOND_SENTENCE: Final[str] = "a second sentence of their own"
CHECK_AFTER: Final[timedelta] = timedelta(days=4)
_UNKNOWN, _SHAKY, _TOO_EARLY, _IN_USE = "unknown", "shaky", "too_early", "known_use"
_WHOLE_QUOTES: Final[int] = 2
_ORDER: Final[Tuple[str, ...]] = (_UNKNOWN, _SHAKY, IN_PART, *KNOWN)
_QUOTE_CAP: Final[int] = 100
_READ, _REVIEWED = "the talk read whole", "the review of a lesson's call"
_WHY: Final[Mapping[str, str]] = {
    RIGHT: "right in their own words", DOUBTFUL: "evidence both ways, or not plainly this", WRONG: "it came wrong or was missing"}


def label_key(brick: str, skill: str = SKILL) -> str:
    return f"{brick}:{skill}"


def _one_quote(e: EvidenceRecord, other: EvidenceRecord) -> bool:
    """Whether both hold equal words, or rest on the same ones."""
    return same(e.answer_text, other.answer_text) or same_place(e, other)


def apart(rights: Iterable[EvidenceRecord]) -> Tuple[EvidenceRecord, ...]:
    """The shorter ones are taken first, so a verdict on a whole message does not swallow the two sentences quoted out of it."""
    taken: List[EvidenceRecord] = []
    for e in sorted(rights, key=lambda e: len(as_read(e.answer_text))):
        if not any(_one_quote(e, held) for held in taken):
            taken.append(e)
    return tuple(sorted(taken, key=lambda e: (e.envelope.on, e.envelope.at)))


def _below(value: str, held: Any) -> bool:
    return held in _ORDER and _ORDER.index(value) < _ORDER.index(held)


def label_of(held: Optional[ValueRecord], record: Sequence[EvidenceRecord], now: Sequence[EvidenceRecord],
             reading: BrickReading, check_on: Optional[date] = None, skill: str = SKILL) -> Optional[Dict[str, Any]]:
    stands = held.fields if held is not None else {}
    corner = reading.missing
    was, rights = stands.get("value"), [e for e in record if not failed(e)]
    if not now or stands.get("excused") or was == _TOO_EARLY and reading.mark != RIGHT:
        return None
    last = max((e.envelope.on for e in rights), default=None)
    missed = any(failed(e) and (last is None or e.envelope.on >= last) for e in record)
    if reading.mark == RIGHT:
        if all(failed(e) for e in now):
            return None
        whole = reading.whole and len(apart(rights)) >= _WHOLE_QUOTES
        corner = SECOND_SENTENCE if reading.whole and skill != SKILL and len(apart(rights)) < _WHOLE_QUOTES else reading.missing
        if was in KNOWN and (not whole or was == _IN_USE and not missed):
            due = stands.get("next_check")
            over = isinstance(due, date) and due <= max(e.envelope.on for e in now) and not missed
            return {"value": was, "next_check": None} if over else None
        value = WHOLE_IN[skill] if whole and not missed else IN_PART
    elif reading.mark == DOUBTFUL:
        value = _SHAKY
    else:
        if not any(failed(e) for e in now):
            return None
        value = _SHAKY if rights else _UNKNOWN
    if _below(value, was) and not missed:
        return None
    fields: Dict[str, Any] = {"value": value}
    if value in (IN_PART, *KNOWN):
        fields["next_check"] = None
        if value != IN_PART or reading.whole or reading.missing or was != IN_PART:      # else the corner on record is still the one
            fields["check"] = f"{CORNER}{corner}" if value == IN_PART and corner else None
    elif check_on is not None:
        fields["next_check"] = check_on.isoformat()
    return fields


def _rest_on(talk: FoldTalk, reading: BrickReading, of_brick: Collection[str], numbers: Collection[int]) -> List[EvidenceRecord]:
    """The answers on the brick that stand on the words today's quotes prove it by, whoever wrote them."""
    words = {t.number: t.words for t in talk.turns if t.number in numbers}
    return [e for number, said in words.items() for e in talk.on_record.get(number, ()) if e.envelope.id in of_brick and any(
        q.turn == number and q.proves and words_overlap(said, q.text, e.answer_text) for q in reading.quotes)]


def _next_check(talk: FoldTalk, taught: Sequence[EvidenceRecord]) -> Optional[date]:
    return max(max(e.envelope.on for e in taught) + CHECK_AFTER, talk.facts.day + timedelta(days=1)) if taught else None


def _missed_later(record: Sequence[EvidenceRecord], now: Sequence[EvidenceRecord]) -> bool:
    """Whether what was right now was missed on a later day (module docstring, "A call read late")."""
    return bool(now) and not any(map(failed, now)) and any(
        failed(e) and e.envelope.on > max(n.envelope.on for n in now) for e in record)


def _written(place: int, key: str, fields: Mapping[str, Any], by: str, mark: str, now: Sequence[EvidenceRecord],
             record: Sequence[EvidenceRecord]) -> FoldWrite:
    rights = apart(e for e in record if not failed(e))[-_WHOLE_QUOTES:] if fields["value"] in KNOWN else ()
    missed = next((e for e in reversed(now) if failed(e)), None)
    why = f"{by}: {_WHY[mark]}" + (f"; wrong in {signal_value(missed.answer_text, _QUOTE_CAP)}" if missed is not None else "")
    cites = list(dict.fromkeys(e.envelope.id for e in (*now, *rights)))
    return FoldWrite(place, 0, LABEL, "", why, {**fields, "cites": cites}, record=key)


def recounted(talk: FoldTalk, things: CourseThings, shelf: Shelf, path: str) -> Tuple[FoldWrite, ...]:
    of, skill = LabelOf(things), "speaking"
    answers = [e for e in talk.evidence if e.evidence_kind in (VERDICT, ERROR)]
    found: List[FoldWrite] = []
    for brick in things.bricks_of(talk.facts):
        key = label_key(brick.id, skill)
        held = shelf.label(key)
        counted = held is not None and held.fields.get("value") not in (None, "", _IN_USE)
        record = [e for e in answers if of(key, e.fields, talk.facts)] if counted else []
        now = [e for e in record if e.source.file == path]
        if not now or _missed_later(record, now):
            continue
        misses = sum(map(failed, now))
        mark = RIGHT if not misses else WRONG if misses == len(now) else DOUBTFUL
        fields = label_of(held, record, now, BrickReading(brick.id, mark, False, "", ()), _next_check(talk, now), skill)
        if fields is not None:
            found.append(_written(len(found) + 1, key, fields, _REVIEWED, mark, now, record))
    return tuple(found)


def brick_labels(talk: FoldTalk, things: CourseThings, shelf: Shelf, readings: Iterable[BrickReading],
                 numbers: Collection[int], lessons: Collection[int] = (), skill: str = SKILL) -> Tuple[FoldWrite, ...]:
    of, answers = LabelOf(things), [e for e in talk.evidence if e.evidence_kind in (VERDICT, ERROR)]
    found: Dict[str, FoldWrite] = {}
    for reading in readings:
        key = label_key(reading.id, skill)
        record = [e for e in answers if of(key, e.fields, talk.facts)]
        of_brick = {e.envelope.id for e in record}
        now, taught = _rest_on(talk, reading, of_brick, numbers), _rest_on(talk, reading, of_brick, lessons)
        if key in found or skill != SKILL and _missed_later(record, now):
            continue
        fields = label_of(shelf.label(key), record, now, reading, _next_check(talk, taught), skill)
        if fields is not None:
            found[key] = _written(len(found) + 1, key, fields, _READ, reading.mark, now, record)
    return tuple(found.values())
