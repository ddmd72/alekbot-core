"""Which bricks the reader of a finished sitting is asked about, and how each stands in its list
(COACHING_PLATFORM_RFC §5.7; `docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

A brick is a form or a phrase block of the course's pack. In an assessment nobody knows the learner's border yet, so all of them
are asked about, at every half-level the pack has. One held whole in the skill (writing, or speaking for a call) is left out: another right answer tells nothing, and a
slip reaches the record as the tutor's or the fold's mistake, which puts it back here once its label is lowered. While lessons are
read too nobody but this reading lowers it or takes the day of its check away (`Shelf.read_apart`), so there one missed since its label, or whose check is due, stays on the list.

**After a lesson** the border is known, and most of the pack says nothing of an evening. Asked about are

- the half-level writing is placed at and the next one, of those the pack teaches; past the last one, none;
- every brick below them whose label says that something is still to come: `unknown`, `shaky`, `in_part`, or a check that is due;
- every other brick with an answer on record in these turns: the tutor leaves its label to this reading, so one taught from an
  earlier or a later level would have none at all.

With no level placed the course's frame says where the skill stands (`pack_records.standing_at`). With neither no border is guessed,
and the list is an assessment's.

One call is not asked about every brick at once: a long list invites a model to pass some over. So the list is parted into calls
of about `BRICKS_A_CALL`, between half-levels and as evenly as these allow: a call then holds what is near in level.

A brick that has a label says how it stood **before** this talk: the mark, the last words it rested on, and the corner not
seen. A corner shown then and another shown today make it whole, and a reader who does not see the first cannot say so. What the
messages under reading have on record already is not told: it is the same words.

Public interface:
    BRICKS_A_CALL
    BrickCall(ids, text)                          the bricks of one call, and the block of the request that lists them
    brick_calls(talk, things, shelf, numbers, lesson=False, skill=SKILL, only=None) -> tuple of BrickCall       `numbers`: the turns under reading; `lesson`: they
                                                  are of lessons alone; `only`: the ids of the bricks wanted, None for every one; none:
                                                  nothing to ask
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import combinations
from typing import Collection, Dict, Final, List, Mapping, Optional, Sequence, Set, Tuple

from ...code_signal import signal_value
from ...coaching.api import EvidenceRecord, FoldTalk, ValueRecord
from .brick_label import CORNER, label_key
from .fold_gaps import Shelf, failed, misses_since, named_by
from .fold_judging import SKILL
from .lesson_rule import IN_PART, KNOWN, CourseThings, LabelOf
from .pack import HALVES, PackItem
from .pack_records import said, standing_at
from .vocabulary import ERROR, LEVEL, VERDICT

BRICKS_A_CALL: Final[int] = 120
_WORDS_SHOWN: Final[int] = 2
_WORD_CAP: Final[int] = 160
_STILL_TO_COME: Final[Tuple[str, ...]] = ("unknown", "shaky", IN_PART)
_HALVES_AHEAD: Final[int] = 2                # the one writing stands at, and the next
_FRAME, _BEYOND = "frame", "beyond"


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


def _earlier(talk: FoldTalk, brick: PackItem, things: CourseThings, shelf: Shelf, now: Collection[str],
             skill: str) -> str:
    key = label_key(brick.id, skill)
    label = shelf.label(key)
    value = label.fields.get("value") if label is not None else None
    if label is None or not value:
        return ""
    of = LabelOf(things)
    rested: List[EvidenceRecord] = [e for e in talk.evidence if e.evidence_kind in (VERDICT, ERROR) and e.envelope.id not in now
                                    and of(key, e.fields, talk.facts)][-_WORDS_SHOWN:]
    words = "; ".join(f"{signal_value(e.answer_text, _WORD_CAP)} ({'wrong' if failed(e) else 'right'})" for e in rested)
    corner = str(label.fields.get("check") or "")
    return " · ".join(p for p in (f"  earlier: {value}", words, corner if corner.startswith(CORNER) else "") if p)


def _whole(talk: FoldTalk, things: CourseThings, shelf: Shelf) -> Set[str]:
    of = LabelOf(things)
    return {str(v.key) for v in shelf.labels if v.fields.get("value") in KNOWN
            and not (shelf.read_apart and (_due(talk, v) or misses_since(talk, of, v)))}


def _due(talk: FoldTalk, label: ValueRecord) -> bool:
    day = label.fields.get("next_check")
    return isinstance(day, date) and day <= talk.facts.day


def _of_a_lesson(talk: FoldTalk, things: CourseThings, shelf: Shelf, numbers: Collection[int], skill: str,
                 halves: Mapping[str, List[PackItem]]) -> Dict[str, List[PackItem]]:
    """Those of `halves` a lesson's reader is asked about (module docstring)."""
    level = said(talk.facts, LEVEL, skill)
    now = standing_at(level, said(talk.facts, _FRAME))
    if now is None and level != _BEYOND:
        return dict(halves)
    ahead = [half for half in HALVES[HALVES.index(now):] if halves[half]][:_HALVES_AHEAD] if now is not None else []
    below = HALVES[:HALVES.index(now)] if now is not None else HALVES
    open_ = {str(v.key) for v in shelf.labels if not v.fields.get("excused")
             and (v.fields.get("value") in _STILL_TO_COME or _due(talk, v))}
    mistaken = things.mistaken_items(talk.facts)
    answered = {i for number in numbers for e in talk.on_record.get(number, ()) if e.evidence_kind in (VERDICT, ERROR)
                and e.fields.get("skill") in (None, "", skill) for i in named_by(e, mistaken)}
    return {half: [b for b in bricks if half in ahead or b.id in answered or half in below and label_key(b.id, skill) in open_]
            for half, bricks in halves.items()}


def brick_calls(talk: FoldTalk, things: CourseThings, shelf: Shelf, numbers: Collection[int],
                lesson: bool = False, skill: str = SKILL,
                only: Optional[Collection[str]] = None) -> Tuple[BrickCall, ...]:
    halves: Dict[str, List[PackItem]] = {half: [] for half in HALVES}
    for brick in things.bricks_of(talk.facts):
        if only is None or brick.id in only:
            halves[brick.half].append(brick)
    if lesson:
        halves = _of_a_lesson(talk, things, shelf, numbers, skill, halves)
    whole = _whole(talk, things, shelf)
    asked = [(half, left) for half, bricks in halves.items() if (left := [b for b in bricks if label_key(b.id, skill) not in whole])]
    if not asked:
        return ()
    now = {e.envelope.id for number in numbers for e in talk.on_record.get(number, ())}
    calls = []
    for start, end in _parted([len(bricks) for _, bricks in asked]):
        lines = []
        for half, bricks in asked[start:end]:
            lines.append(f"{half}:")
            for brick in bricks:
                earlier = _earlier(talk, brick, things, shelf, now, skill)
                lines += [f"- {brick.id} · {' '.join(brick.text.split())}", *([earlier] if earlier else [])]
        calls.append(BrickCall(tuple(b.id for _, bricks in asked[start:end] for b in bricks), "\n".join(lines)))
    return tuple(calls)
