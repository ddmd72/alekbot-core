"""The judge of a `brick`: one quote of the learner's as evidence for a form or a phrase block, out of the reading of a
whole sitting (`talk_answer.py`; COACHING_PLATFORM_RFC §5.7, `docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

It becomes a verdict in the skill it is read for, in writing as the fold's own `verdict` does, and what that kind means by typed, read that day and known
(`fold_writes.py`) holds here too. The fold notes one thing a message showed; a reading goes over every brick and quotes for each, so
one message is evidence for many, more than once for one, and stands beside what the tutor noted of it:

| On record of the message | A right quote | A wrong quote |
|---|---|---|
| a verdict on this brick over the same words | `ALREADY`, or refused when it says otherwise: the first answer stands, and the label counts it (`brick_label.py`) | the same |
| a mistake over words they share, on this brick | refused | `ALREADY`: that slip is counted once |
| such a mistake that names no brick | refused: it may be this one; in a call written, see below | written |
| such a mistake on another brick | written: a slip of the one says nothing of the other | written |
| anything on other words | written | written |

**Words read that day** prove nothing, with one exemption: a run of words the learner had written earlier that day, before the
tutor's text that holds it, is theirs (`said_words.copied`). What stood on a phrase sheet has none, since nobody knows when it was read.

**In a call** one line of speech holds many bricks, and a mistake with no id in it would keep each of them from being shown right.
What went wrong there the reading marks itself, by the brick, so such a mistake stops none. And a quote is refused as read that day only
when it is nearly all out of one line (`said_words.taken_over`); of less the reading's own `copied` decides.

Public interface:
    BRICK                                    the kind; its fields are `item` and `verdict`
    brick(item, rows, things, skill=SKILL) -> Refusal | Observation | ALREADY
"""
from __future__ import annotations

from typing import Final, FrozenSet, Sequence

from ...coaching.api import EvidenceRecord, FoldItem
from ...emphasis import as_read
from . import said_words
from .fold_judging import (ALREADY, SKILL, Judged, Refusal, Row, named_in, observed, of_message, overlaps, seen, sheet_sent, shown_turns,
                           text_of)
from .lesson_rule import CourseThings
from .vocabulary import ERROR, VERDICT

BRICK: Final[str] = "brick"
_RIGHT, _WRONG = "right", "wrong"


def _bricks(e: EvidenceRecord, item: FoldItem, things: CourseThings) -> FrozenSet[str]:
    """What a mistake is counted under: the brick it names, and the one its typical mistake belongs to."""
    of = things.mistaken_items(item.talk.facts).get(str(e.fields.get("mistake") or ""), "")
    return frozenset({str(e.fields.get("item") or ""), of} - {""})


def _was_read(item: FoldItem, rows: Sequence[Row], skill: str) -> bool:
    """Whether any of the quoted words were read that day and are not the learner's own (module docstring)."""
    day, taken = item.talk.before(item.turn), said_words.copied if skill == SKILL else said_words.taken_over
    if any(taken(item.words, turn.answer, [t.words for t in day if t.number <= turn.number])
           for turn in shown_turns(item.talk, item.turn)):
        return True
    return sheet_sent(item.talk, item.turn) and any(taken(item.words, str(row.get("word") or "")) for row in rows)


def brick(item: FoldItem, rows: Sequence[Row], things: CourseThings, skill: str = SKILL) -> Judged:
    sent, verdict = text_of(item.write.fields, "item"), text_of(item.write.fields, "verdict").lower()
    if not sent or verdict not in (_RIGHT, _WRONG):
        return Refusal.FIELDS
    thing = named_in(sent, things.items_of(item.talk.facts))
    if not thing:
        return Refusal.UNKNOWN_ID
    same = [e for e in of_message(item, VERDICT) if e.fields.get("item") == thing and as_read(e.answer_text) == as_read(item.words)]
    if same:
        return ALREADY if any(e.fields.get("verdict") == verdict for e in same) else Refusal.STANDS
    slips = [_bricks(e, item, things) for e in of_message(item, ERROR) if overlaps(item, e)]
    if verdict == _WRONG and any(thing in named for named in slips):
        return ALREADY
    if verdict == _RIGHT:
        if any(thing in named or not named and skill == SKILL for named in slips):
            return Refusal.STANDS
        if not seen(item.talk, item.turn):
            return Refusal.DAY_NOT_SEEN
        if _was_read(item, rows, skill):
            return Refusal.SHOWN
    return observed(item, VERDICT, {"item": thing, "verdict": verdict}, skill=skill)
