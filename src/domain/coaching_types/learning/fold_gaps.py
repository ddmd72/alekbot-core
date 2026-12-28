"""What a course's record holds wrong or unfinished, as the fold is told of it (COACHING_PLATFORM_RFC §5.7,
`docs/04_solution_strategy/decisions/fold_puts_the_record_right.md`). Pure.

The fold is the only reader of the whole record: a tutor records in the middle of a talk, a call is recorded from its text,
and nobody looks at either again. So it is told, beside the places of the talk (`fold_places.py`), what code can count:

| Gap | Counted when | Named |
|---|---|---|
| `end`, `homework` | the learner is quiet, and the last lesson was not ended, or its end lacks its homework or what its call is to be played from (`fold_end.py`) | the lesson's id |
| `mistake` | an error of any day, a call's included, names neither an item nor a typical mistake, so it counts for nothing | the record's id |
| `label` | an item is called known in a skill, and a miss of it was recorded, or put right to be one, after that, whatever its day: who set the label could not count it (`EvidenceRecord.counts_from`) | the label's key, `<item>:<skill>` |
| `answer` | a part of a lesson's plan was finished, and an item it works on has no answer of that day | `<day>:<item>` |

Of the lessons the ones of the talk's days are looked at and the last one before them, so that a gap passed over is asked
about once more while its lesson is near. A gap is closed by what changes the record, or by a reason for leaving it
(`GAP_ANSWER`, kept under the gap's key), and then not named again. The key of a label holds its newest miss, so another miss
asks anew. At most `GAPS_SHOWN` are named at one fold: the lesson's end, the labels, the lessons, then the mistakes, the newest first.

A label with such a miss may still be right: whether later answers outweigh it is the fold's to judge, and one written again
as it was is newer than the miss, so it is asked no more.

**While lessons are read once more** (`Shelf.read_apart`) how a form or a phrase block stands in writing has one writer, the reading
after the fold (`brick_label.py`), which also makes the verdicts on them. One rule says what is left to it: a gap of one in writing
whose answer, or whose lesson, stands on turns the reading that follows this very fold gets, when the brick is on that reading's list
(`ToRead`). Every other is named as ever: one missed outside a sitting, one the lesson worked on that the list has not, one of a talk
whose reading came to nothing or left it out. Since the tutor writes no such label either, one missed that has none at all is a
gap too. With something left to the reading the block says why verdicts and labels of it are not wanted (`_APART`), and beside a
gap of one in writing that this is the fold's to fill (`_YOURS`). What the packs teach beside these, a spelling rule or a sound, no
reading is asked about, nor about another skill.

Beside the gaps stand what the record holds of the talk's days, each answer by its id, since the tutor's may be wrong too; how
those items and all the known ones are held (what a reading marked in a call is left out: it goes over every brick, and would push the tutor's
out of the list); and every course item up to the learner's level, or to
that of the highest item on record when it is higher (`index_level`), a short line each
(`ITEM_WORDS` characters): for a pack of 180 items about five thousand tokens by estimate. An index by half-levels would lose the
item a mistake is a case of, which is as a rule an old one.

Public interface:
    GAPS_SHOWN, MISTAKE_GAP, LABEL_GAP, ANSWER_GAP
    ToRead(bricks, records, lessons)             what the reading after this fold gets: the ids of the bricks on its list, of the
                                                 records on its turns and of the lessons among them; none: nothing is read
    Shelf(labels, answers, read_apart=False, to_read=ToRead())     the values the gaps are counted against, all in force; `read_apart`
                                                 and `to_read`: see above
    Lack(gap, key, said)                         one gap: what the kernel counts, where a reason for leaving it is kept, its line
    lacks(talk, things, shelf) -> tuple of Lack
    failed(e) -> bool                            whether an answer is a miss
    misses_since(talk, of, label) -> list of EvidenceRecord    the misses of what a label names that it could not count, the
                                                 newest last
    named_by(e, mistaken) -> set of str          the items an answer is counted under
    same_place(e, other) -> bool                 whether both rest on the same words of one message or file: by the places the record
                                                 keeps, else by the words alone
    each_slip_once(evidence, mistaken) -> list of EvidenceRecord     without the later of two misses that are one slip of a call: over
                                                 the same words of its file, of the same item. A reading of the call may mark what its
                                                 review then records as a mistake; the record keeps both, a count takes one
    amend_text(talk, things, shelf) -> str       the block of the fold's request ("" for a talk without a word of theirs)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Final, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import EvidenceRecord, FoldTalk, Gap, SittingRecord, ValueRecord
from ...emphasis import as_read
from .call_evidence import before_review
from .fold_end import END_GAP, HOMEWORK_GAP, left, left_text
from .fold_judging import SKILL
from .lesson_rule import KNOWN, CourseThings, LabelOf, worked_unanswered
from .practice import LESSON, last_lessons
from .typical_mistakes import index_level
from .vocabulary import ERROR, VERDICT

GAPS_SHOWN: Final[int] = 50
ITEM_WORDS: Final[int] = 120
MISTAKE_GAP, LABEL_GAP, ANSWER_GAP = "mistake", "label", "answer"
_WORD_CAP: Final[int] = 200
_ANSWERS_SHOWN: Final[int] = 60
_LOOSE_NAMED: Final[int] = 6

_TITLE: Final[str] = """\
WHAT MAY BE WRONG OR UNFINISHED IN THE RECORD, AND HOW YOU PUT IT RIGHT
A mistake without an id counts for no item, so nothing is taught again because of it; an item called known is not asked any
more, whatever was missed since; an answer nobody recorded is an item nobody will come back to. The tutor meets each of these
once, in the middle of a talk, and nobody but you sees the record whole. What you write here stands beside the old record, with
your reason, and can be undone; what you guess is believed. The objects stand in the same list, `type_writes`. Each has
`record`, the name code gives the thing below, `kind`, and `why`, the reason in a few words; none has `turn` or `quote`, but for
`fact`:
- `correct`: an answer on record, the tutor's too. The keys that change: `item`, `mistake`, or `verdict` (`right` or `wrong`).
  null takes an id away from a mistake;
- `split`: one mistake that holds several slips. `into`: an object for each slip, with its `item`, its `mistake` or both, and
  `note`, which of the slips it is; one that no id fits has `note` alone;
- `withdraw`: an answer that is none, because the words are not theirs, show nothing of it or are recorded twice;
- `label`: how an item stands in one skill, its name the item's id, a colon and the skill. `value`: `unknown`, `shaky`, `known_paper`, in
  speaking `said_right`, or `known_use`; `cites`: the names of the answers it rests on; `next_check`: a day to come, when it should be asked again. A known
  one needs a right answer among them with no miss on its day or after it. Whoever set a label could not count a miss that had
  no id then. So whenever you give a mistake its id, look below at how that item is held, and in this same list write its label
  when it no longer holds. The miss alone does not say so: weigh how many right answers without help came on later days, and
  how plain the slip is. A known one that holds is written again as it is, citing those answers, and is not asked about then;
- `leave`: a gap that stays. `answer`: `no_id_fits` when none of the course's items and typical mistakes is what it is, `not_sure`
  when the words allow two readings or do not show it. The reason is kept and the gap is not named again;
- `fact`: what they told of their life and the record lacks. It rests on a turn, so it has `turn` and `quote`, and no `record`.
  Later lessons take it for their own life, and what is said inside a played scene is their part's, so that is none. The quote is
  kept as it stands and read without the talk: take the sentence that states it plainly. `about`: `events`, `situations`, `interests` or
  `requests`; `date`, when the day is certain."""
_APART: Final[str] = """\
FORMS AND PHRASES IN WRITING ARE JUDGED AFTER YOU. Once you are done, another reading goes through the talk of its sitting for them alone,
one by one, and their labels in writing are counted from what it finds and from the answers and mistakes on record. A second judge of the
same words would only contradict it. So, but for what a gap below names, verdicts on forms and phrases in writing are not wanted here:
another reading makes them. Nor is a `label` of one in writing, not even where a mistake of it has just got its id from you. What the record says of them has to be
true all the same: a mistake it lacks, an id a mistake lacks, and an answer of the tutor's that is wrong are yours as before."""
_YOURS: Final[str] = (" A gap here of a form or a phrase in writing is yours to fill, by a verdict or a label as it asks: no other "
                      "reading is asked about it.")
_GAPS: Final[str] = ("GAPS, {count}. Each is answered: by the object that fills it, or by `leave`. One you pass over is named again at "
                     "the next fold.{more}")
_BOTH: Final[str] = (" A mistake without an id may be the very answer a worked item lacks. Given that item's id by `correct`, it "
                     "fills both gaps; the same words are not written a second time.")
_MORE: Final[str] = " {count} older ones are named when these are done."
_NO_GAPS: Final[str] = "GAPS: code counts none."
_LOOSE: Final[str] = "a mistake without an id · {id} · {seen}"
_LABEL: Final[str] = "called {value} since {day}; a miss was recorded, or got its id, after that · {id} · {misses} · {right}"
_UNLABELLED: Final[str] = "missed, and no label says how it is held · {id} · {misses} · {right}"
_RIGHT, _NEVER_RIGHT = "last right {day}, {id}", "no right answer on record"
_ANSWER: Final[str] = ("worked in a finished part of the lesson of {day}, with no answer on record of that day · {id} · {how}")
_SHOWN: Final[str] = "if a turn shows one, a `verdict` or an `error` on that turn fills it"
_MAY_BE: Final[str] = "of that day without an id: {ids}; if it is none of these and "
_RECORDED: Final[str] = "ANSWERS ON RECORD FROM THE DAYS OF THIS TALK, by name:"
_LABELS: Final[str] = "HOW ITEMS ARE HELD NOW, all that are called known and those of the answers above:"
_ITEMS: Final[str] = ("THE COURSE'S ITEMS UP TO {level}, by id; a line that ends in \u2026 is cut. The id of an item comes from this list, "
                      "that of a typical mistake from the list Typical mistakes above, or it is none:")


@dataclass(frozen=True)
class ToRead:
    """What the reading after this fold gets (module docstring)."""

    bricks: FrozenSet[str] = frozenset()
    records: FrozenSet[str] = frozenset()
    lessons: FrozenSet[str] = frozenset()


@dataclass(frozen=True)
class Shelf:
    """The labels of every item, and the reasons for which gaps were left (`GAP_ANSWER`), in force. `read_apart`: lessons are read
    once more, so the labels of forms and phrase blocks in writing have a writer of their own (module docstring), where the course's pack has any."""

    labels: Tuple[ValueRecord, ...] = ()
    answers: Tuple[ValueRecord, ...] = ()
    read_apart: bool = False
    to_read: ToRead = ToRead()

    def label(self, key: str) -> Optional[ValueRecord]:
        return next((v for v in self.labels if v.key == key), None)

    def left(self, key: str) -> Optional[ValueRecord]:
        return next((v for v in self.answers if v.key == key), None)


@dataclass(frozen=True)
class Lack:
    gap: Gap
    key: str
    said: str


def failed(e: EvidenceRecord) -> bool:
    return e.evidence_kind == ERROR or e.evidence_kind == VERDICT and e.fields.get("verdict") == "wrong"


def _day(value: Any) -> str:
    return f"{value:%a} {value.isoformat()}"


def _seen(talk: FoldTalk, e: EvidenceRecord) -> str:
    """The day, where it was, their words and the note."""
    number = next((n for n, held in talk.on_record.items() if e in held), None)
    where = "in a call" if e.source.file else f"turn {number}" if number is not None else "in the chat"
    note = f" · note: {signal_value(e.note, _WORD_CAP)}" if e.note.strip() else ""
    return f"{_day(e.envelope.on)}, {where} · {signal_value(e.answer_text, _WORD_CAP)}{note}"


def _loose(talk: FoldTalk, day: Optional[date] = None) -> List[Lack]:
    """The mistakes without an id, of `day` alone when it is given."""
    found = [e for e in talk.evidence if e.evidence_kind == ERROR and not e.fields.get("item") and not e.fields.get("mistake")
             and day in (None, e.envelope.on)]
    return [Lack(Gap(e.envelope.id, MISTAKE_GAP), e.envelope.id, _LOOSE.format(id=e.envelope.id, seen=_seen(talk, e)))
            for e in reversed(found)]


def _last_right(talk: FoldTalk, key: str, of: LabelOf) -> str:
    right = [e for e in talk.evidence if e.evidence_kind == VERDICT and not failed(e) and of(key, e.fields, talk.facts)]
    return _RIGHT.format(day=_day(right[-1].envelope.on), id=right[-1].envelope.id) if right else _NEVER_RIGHT


def same_place(e: EvidenceRecord, other: EvidenceRecord) -> bool:
    if (e.source.file, e.source.turn_ids) != (other.source.file, other.source.turn_ids):
        return False
    one, two = e.source.span, other.source.span
    if one is not None and two is not None:
        return one[0] < two[1] and two[0] < one[1]
    first, second = as_read(e.answer_text), as_read(other.answer_text)
    return first in second or second in first


def each_slip_once(evidence: Iterable[EvidenceRecord], mistaken: Mapping[str, str]) -> List[EvidenceRecord]:
    kept: List[EvidenceRecord] = []
    missed: List[EvidenceRecord] = []
    for e in sorted(evidence, key=lambda e: e.envelope.at):
        if failed(e) and e.source.file:
            if any(same_place(e, held) and named_by(e, mistaken) & named_by(held, mistaken) for held in missed):
                continue
            missed.append(e)
        kept.append(e)
    return kept


def misses_since(talk: FoldTalk, of: LabelOf, label: ValueRecord) -> List[EvidenceRecord]:
    each = each_slip_once(talk.evidence, of.things.mistaken_items(talk.facts))
    return sorted((e for e in each if failed(e) and e.counts_from > label.envelope.at
                   and of(str(label.key), e.fields, talk.facts)), key=lambda e: e.counts_from)


def _missed(talk: FoldTalk, after: Sequence[EvidenceRecord]) -> str:
    return "; ".join(f"{e.envelope.id}, {_seen(talk, e)}" for e in after[-3:])


def _in_writing(talk: FoldTalk, things: CourseThings) -> Set[str]:
    return {f"{brick.id}:{SKILL}" for brick in things.bricks_of(talk.facts)}


def _is_read(shelf: Shelf, key: str, misses: Iterable[EvidenceRecord]) -> bool:
    """Whether the reading after this fold is asked about what the label `key` names, on turns one of the misses stands on."""
    brick, _, skill = key.partition(":")
    return skill == SKILL and brick in shelf.to_read.bricks and any(e.envelope.id in shelf.to_read.records for e in misses)


def _unlabelled(talk: FoldTalk, things: CourseThings, shelf: Shelf) -> List[Lack]:
    """The bricks missed in writing since the lesson before this talk with no label: the tutor writes none while lessons are read."""
    if not shelf.read_apart:
        return []
    of, days = LabelOf(things), {*talk.days.values(), *(lesson.performed_on for lesson in _lessons(talk))}
    late = [e for e in talk.evidence if failed(e) and e.envelope.on in days]
    held = {str(v.key) for v in shelf.labels if v.fields.get("value") or v.fields.get("excused")}
    found = []
    for key in sorted(_in_writing(talk, things) - held):
        misses = [e for e in late if of(key, e.fields, talk.facts)]
        if misses and not _is_read(shelf, key, misses):
            found.append(Lack(Gap(key, LABEL_GAP), f"{key}:{misses[-1].envelope.id}", _UNLABELLED.format(
                id=key, misses=_missed(talk, misses), right=_last_right(talk, key, of))))
    return found


def _labels(talk: FoldTalk, things: CourseThings, shelf: Shelf) -> List[Lack]:
    of = LabelOf(things)
    found = []
    for label in shelf.labels:
        value, key = label.fields.get("value"), str(label.key)
        after = misses_since(talk, of, label) if value in KNOWN else []
        if after and not _is_read(shelf, key, after):
            found.append(Lack(Gap(key, LABEL_GAP), f"{key}:{after[-1].envelope.id}", _LABEL.format(
                value=value, day=_day(label.envelope.on), id=key, misses=_missed(talk, after),
                right=_last_right(talk, key, of))))
    return [*found, *_unlabelled(talk, things, shelf)]


def _lessons(talk: FoldTalk) -> Tuple[SittingRecord, ...]:
    """The lessons of the talk's days, the open one among them, and the last one before (module docstring)."""
    standing, days = talk.facts.standing, set(talk.days.values())
    now = standing.open_sitting if standing is not None else None
    held = [*([now] if now is not None and now.box == LESSON else []), *last_lessons(talk.facts, len(talk.facts.recent_sittings))]
    before = next((s for s in held if days and s.performed_on < min(days)), None)
    return tuple(s for s in held if s.performed_on in days or s is before)


def named_by(e: EvidenceRecord, mistaken: Mapping[str, str]) -> Set[str]:
    return {str(e.fields.get("item") or ""), mistaken.get(str(e.fields.get("mistake") or ""), "")} - {""}


def _worked(talk: FoldTalk, things: CourseThings, shelf: Shelf) -> List[Lack]:
    taught, mistaken = set(things.items_of(talk.facts)), things.mistaken_items(talk.facts)
    found: Dict[str, Lack] = {}
    for lesson in _lessons(talk):
        loose = [lack.gap.id for lack in _loose(talk, lesson.performed_on)][:_LOOSE_NAMED]
        how = (_MAY_BE.format(ids=", ".join(loose)) if loose else "") + _SHOWN
        told = {i for e in talk.evidence if e.envelope.on == lesson.performed_on and e.evidence_kind in (VERDICT, ERROR)
                for i in named_by(e, mistaken)}
        for item in worked_unanswered(lesson, told):
            if item in taught and not (item in shelf.to_read.bricks and lesson.envelope.id in shelf.to_read.lessons):
                name = f"{lesson.performed_on.isoformat()}:{item}"
                found.setdefault(name, Lack(Gap(name, ANSWER_GAP, about=item), name,
                                            _ANSWER.format(day=_day(lesson.performed_on), id=name, how=how)))
    return list(found.values())


def _ending(talk: FoldTalk) -> List[Lack]:
    found = left(talk)
    if found is None:
        return []
    id_, kind = found.lesson.envelope.id, END_GAP if found.open else HOMEWORK_GAP
    return [Lack(Gap(id_, kind), f"{id_}:{kind}", left_text(talk, found))]


def _every(talk: FoldTalk, things: CourseThings, shelf: Shelf) -> List[Lack]:
    return [lack for lack in (*_ending(talk), *_labels(talk, things, shelf), *_worked(talk, things, shelf), *_loose(talk)) if shelf.left(lack.key) is None]


def lacks(talk: FoldTalk, things: CourseThings, shelf: Shelf) -> Tuple[Lack, ...]:
    """The gaps the fold is asked about, in the order it is shown them (module docstring)."""
    return tuple(_every(talk, things, shelf)[:GAPS_SHOWN])


def _recorded(talk: FoldTalk, things: CourseThings, shelf: Shelf, asked: Set[str]) -> List[str]:
    days, mistaken = set(talk.days.values()), things.mistaken_items(talk.facts)
    held = [e for e in talk.evidence if e.envelope.on in days and e.evidence_kind in (VERDICT, ERROR)
            and e.envelope.id not in asked and not before_review(e)][-_ANSWERS_SHOWN:]
    of, items = LabelOf(things), {i for e in held for i in named_by(e, mistaken)}
    labels = [f"{v.key} {v.fields.get('value') or 'no value'} since {v.envelope.on.isoformat()}"
              + (f", {_last_right(talk, str(v.key), of)}" if v.fields.get("value") in KNOWN else "") for v in shelf.labels
              if v.fields.get("value") in KNOWN or str(v.key).partition(":")[0] in items]
    lines = [" · ".join(str(part) for part in (
        e.envelope.id, "right" if not failed(e) else "wrong" if e.evidence_kind == VERDICT else "mistake",
        *(e.fields[n] for n in ("item", "mistake") if e.fields.get(n)), e.fields.get("skill") or "", _seen(talk, e)) if part)
        for e in held]
    return [*(["", _RECORDED, *(f"- {line}" for line in lines)] if lines else []),
            *(["", _LABELS, *(f"- {label}" for label in labels)] if labels else [])]


def _items(talk: FoldTalk, things: CourseThings) -> List[str]:
    level = index_level(talk.facts, things.level_answered(talk.facts, talk.evidence))
    index = things.index(talk.facts, level)
    return ["", _ITEMS.format(level=level), *(f"{id_} {_short(text)}" for id_, text in index)] if index else []


def _short(text: str) -> str:
    cut = cut_at_word(text, ITEM_WORDS - 2)
    return cut if len(cut) == len(" ".join(text.split())) else f"{cut} \u2026"


def amend_text(talk: FoldTalk, things: CourseThings, shelf: Shelf) -> str:
    if not any(turn.words.strip() for turn in talk.turns):
        return ""
    every = _every(talk, things, shelf)
    shown = every[:GAPS_SHOWN]
    more = _MORE.format(count=len(every) - len(shown)) if len(every) > len(shown) else ""
    kinds, writing = {lack.gap.kind for lack in shown}, _in_writing(talk, things) if shelf.read_apart else set()
    yours = any(lack.gap.id in writing or f"{lack.gap.about}:{SKILL}" in writing for lack in shown)
    gaps = [_GAPS.format(count=len(shown), more=more) + (_BOTH if kinds >= {MISTAKE_GAP, ANSWER_GAP} else "")
            + (_YOURS if yours else ""), *(f"{n}. {lack.said}" for n, lack in enumerate(shown, start=1))]
    return "\n".join((_TITLE, "", *([_APART, ""] if shelf.to_read.bricks else []), *(gaps if shown else [_NO_GAPS]),
                      *_recorded(talk, things, shelf, {lack.gap.id for lack in shown}), *_items(talk, things)))
