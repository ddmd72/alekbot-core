"""Which bricks the reader of a finished assessment meeting is asked about, and how each stands in its list
(COACHING_PLATFORM_RFC §5.7; `docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

A brick is a form or a phrase block of the course's pack. In an assessment nobody knows the learner's border yet, so all of them
are asked about, at every half-level the pack has. One held whole in writing is left out: another right answer tells nothing, and a
slip reaches the record as the tutor's or the fold's mistake, which puts it back here once its label is lowered.

One call is not asked about every brick at once: a long list invites a model to pass some over. So the list is parted into calls
of about `BRICKS_A_CALL`, between half-levels and as evenly as these allow: a call then holds what is near in level.

A brick that has a label says how it stood **before** this talk: the mark, the last words it rested on, and the corner not
seen. A corner shown then and another shown today make it whole, and a reader who does not see the first cannot say so. What the
messages under reading have on record already is not told: it is the same words.

Public interface:
    BRICKS_A_CALL
    BrickCall(ids, text)                          the bricks of one call, and the block of the request that lists them
    brick_calls(talk, things, shelf, numbers) -> tuple of BrickCall       `numbers`: the turns under reading; none: nothing to ask
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Collection, Dict, Final, List, Sequence, Tuple

from ...code_signal import signal_value
from ...coaching.api import EvidenceRecord, FoldTalk
from .brick_label import CORNER, label_key
from .fold_gaps import Shelf, failed
from .lesson_rule import KNOWN, CourseThings, LabelOf
from .pack import HALVES, PackItem
from .vocabulary import ERROR, VERDICT

BRICKS_A_CALL: Final[int] = 120
_WORDS_SHOWN: Final[int] = 2
_WORD_CAP: Final[int] = 160


@dataclass(frozen=True)
class BrickCall:
    ids: Tuple[str, ...]
    text: str


def _parted(sizes: Sequence[int]) -> Tuple[Tuple[int, int], ...]:
    """The half-levels as runs from one place to another, as many as the bricks need, the largest as small as it can be."""
    calls = min(len(sizes), -(-sum(sizes) // BRICKS_A_CALL))
    cuts = min(((0, *at, len(sizes)) for at in combinations(range(1, len(sizes)), calls - 1)),
               key=lambda c: max(sum(sizes[a:b]) for a, b in zip(c, c[1:])))
    return tuple(zip(cuts, cuts[1:]))


def _earlier(talk: FoldTalk, brick: PackItem, things: CourseThings, shelf: Shelf, now: Collection[str]) -> str:
    label = shelf.label(label_key(brick.id))
    value = label.fields.get("value") if label is not None else None
    if label is None or not value:
        return ""
    of = LabelOf(things)
    rested: List[EvidenceRecord] = [e for e in talk.evidence if e.evidence_kind in (VERDICT, ERROR) and e.envelope.id not in now
                                    and of(label_key(brick.id), e.fields, talk.facts)][-_WORDS_SHOWN:]
    words = "; ".join(f"{signal_value(e.answer_text, _WORD_CAP)} ({'wrong' if failed(e) else 'right'})" for e in rested)
    corner = str(label.fields.get("check") or "")
    return " · ".join(p for p in (f"  earlier: {value}", words, corner if corner.startswith(CORNER) else "") if p)


def brick_calls(talk: FoldTalk, things: CourseThings, shelf: Shelf, numbers: Collection[int]) -> Tuple[BrickCall, ...]:
    whole = {str(v.key) for v in shelf.labels if v.fields.get("value") in KNOWN}
    halves: Dict[str, List[PackItem]] = {half: [] for half in HALVES}
    for brick in things.bricks_of(talk.facts):
        if label_key(brick.id) not in whole:
            halves[brick.half].append(brick)
    asked = [(half, bricks) for half, bricks in halves.items() if bricks]
    if not asked:
        return ()
    now = {e.envelope.id for number in numbers for e in talk.on_record.get(number, ())}
    calls = []
    for start, end in _parted([len(bricks) for _, bricks in asked]):
        lines = []
        for half, bricks in asked[start:end]:
            lines.append(f"{half}:")
            for brick in bricks:
                earlier = _earlier(talk, brick, things, shelf, now)
                lines += [f"- {brick.id} · {' '.join(brick.text.split())}", *([earlier] if earlier else [])]
        calls.append(BrickCall(tuple(b.id for _, bricks in asked[start:end] for b in bricks), "\n".join(lines)))
    return tuple(calls)
