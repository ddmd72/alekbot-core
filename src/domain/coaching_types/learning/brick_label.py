"""How a form or a phrase block stands in writing after a sitting was read (COACHING_PLATFORM_RFC §5.7;
`docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

The model marks what today's words show; what the brick is called follows by rule from that mark and everything on record, so that
two meetings join and the learner can be shown which words a label rests on:

| The reading, with what is on record | The label |
|---|---|
| right and whole, two free right quotes on record, no miss on the day of the last of them or after it | `known_paper` |
| the same, with such a miss | `in_part` |
| right otherwise, with a free quote | `in_part` and its corner, never in place of a known one: that keeps its name, and loses the day of a check that was due |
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

The label cites the records today's quotes rest on, a whole one also the right ones that make it whole. The same reading over the
same record gives the same label, which then stands already (`fold_amends.py`).

Public interface:
    CORNER                                                 what stands in `check` before the corner not seen
    CHECK_AFTER
    label_key(brick) -> str                                the key of its label in writing
    apart(rights) -> tuple of EvidenceRecord               the right answers that are quotes of their own, the oldest first
    label_of(held, record, now, reading, check_on=None) -> fields | None          the table. `record`: every answer on the brick in
                                                           writing, the oldest first; `now`: those today's quotes rest on;
                                                           `check_on`: the day of the next check, None: no day is set
    brick_labels(talk, things, shelf, readings, numbers, lessons=()) -> tuple of FoldWrite         items of the kind `label`, over a talk
                                                           read anew after the quotes were written; `numbers`: the turns under reading;
                                                           `lessons`: those of them that are a lesson's
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Collection, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Tuple

from ...code_signal import signal_value
from ...coaching.api import EvidenceRecord, FoldTalk, FoldWrite, ValueRecord
from ...emphasis import as_read
from .fold_amends import LABEL
from .fold_gaps import Shelf, failed
from .fold_judging import SKILL, words_overlap
from .lesson_rule import IN_PART, KNOWN, CourseThings, LabelOf
from .said_words import same
from .talk_answer import DOUBTFUL, RIGHT, WRONG, BrickReading
from .vocabulary import ERROR, VERDICT

CORNER: Final[str] = "not seen yet: "
CHECK_AFTER: Final[timedelta] = timedelta(days=4)
_UNKNOWN, _SHAKY, _TOO_EARLY = "unknown", "shaky", "too_early"
_WHOLE_QUOTES: Final[int] = 2
_ORDER: Final[Tuple[str, ...]] = (_UNKNOWN, _SHAKY, IN_PART, *KNOWN)
_QUOTE_CAP: Final[int] = 100
_WHY: Final[Mapping[str, str]] = {
    RIGHT: "the talk read whole: right in their own words", DOUBTFUL: "the talk read whole: evidence both ways, or not plainly this",
    WRONG: "the talk read whole: it came wrong or was missing"}



def label_key(brick: str) -> str:
    return f"{brick}:{SKILL}"


def _one_quote(e: EvidenceRecord, other: EvidenceRecord) -> bool:
    """Whether both hold equal words, or rest on the same words of one message or file: by the places the record keeps, else by
    the words alone."""
    if same(e.answer_text, other.answer_text):
        return True
    if (e.source.file, e.source.turn_ids) != (other.source.file, other.source.turn_ids):
        return False
    one, two = e.source.span, other.source.span
    if one is not None and two is not None:
        return one[0] < two[1] and two[0] < one[1]
    first, second = as_read(e.answer_text), as_read(other.answer_text)
    return first in second or second in first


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
             reading: BrickReading, check_on: Optional[date] = None) -> Optional[Dict[str, Any]]:
    stands = held.fields if held is not None else {}
    was, rights = stands.get("value"), [e for e in record if not failed(e)]
    if not now or stands.get("excused") or was == _TOO_EARLY and reading.mark != RIGHT:
        return None
    last = max((e.envelope.on for e in rights), default=None)
    missed = any(failed(e) and (last is None or e.envelope.on >= last) for e in record)
    if reading.mark == RIGHT:
        if all(failed(e) for e in now):
            return None
        whole = reading.whole and len(apart(rights)) >= _WHOLE_QUOTES
        if was in KNOWN and (not whole or was != KNOWN[0] and not missed):
            due = stands.get("next_check")
            over = isinstance(due, date) and due <= max(e.envelope.on for e in now) and not missed
            return {"value": was, "next_check": None} if over else None
        value = KNOWN[0] if whole and not missed else IN_PART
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
            fields["check"] = f"{CORNER}{reading.missing}" if value == IN_PART and reading.missing else None
    elif check_on is not None:
        fields["next_check"] = check_on.isoformat()
    return fields


def _rest_on(talk: FoldTalk, reading: BrickReading, of_brick: Collection[str], numbers: Collection[int]) -> List[EvidenceRecord]:
    """The answers on the brick that stand on the words today's quotes prove it by, whoever wrote them."""
    words = {t.number: t.words for t in talk.turns if t.number in numbers}
    return [e for number, said in words.items() for e in talk.on_record.get(number, ()) if e.envelope.id in of_brick and any(
        q.turn == number and q.proves and words_overlap(said, q.text, e.answer_text) for q in reading.quotes)]


def brick_labels(talk: FoldTalk, things: CourseThings, shelf: Shelf, readings: Iterable[BrickReading],
                 numbers: Collection[int], lessons: Collection[int] = ()) -> Tuple[FoldWrite, ...]:
    of, answers = LabelOf(things), [e for e in talk.evidence if e.evidence_kind in (VERDICT, ERROR)]
    found: Dict[str, FoldWrite] = {}
    for reading in readings:
        key = label_key(reading.id)
        record = [e for e in answers if of(key, e.fields, talk.facts)]
        of_brick = {e.envelope.id for e in record}
        now, taught = _rest_on(talk, reading, of_brick, numbers), _rest_on(talk, reading, of_brick, lessons)
        check_on = max(max(e.envelope.on for e in taught) + CHECK_AFTER, talk.facts.day + timedelta(days=1)) if taught else None
        fields = label_of(shelf.label(key), record, now, reading, check_on) if key not in found else None
        if fields is None:
            continue
        rights = apart(e for e in record if not failed(e))[-_WHOLE_QUOTES:] if fields["value"] in KNOWN else ()
        missed = next((e for e in reversed(now) if failed(e)), None)
        why = _WHY[reading.mark] + (f"; wrong in {signal_value(missed.answer_text, _QUOTE_CAP)}" if missed is not None else "")
        cites = list(dict.fromkeys(e.envelope.id for e in (*now, *rights)))
        found[key] = FoldWrite(len(found) + 1, 0, LABEL, "", why, {**fields, "cites": cites}, record=key)
    return tuple(found.values())
