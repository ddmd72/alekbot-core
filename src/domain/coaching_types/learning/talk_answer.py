"""What the reader of a finished sitting answered, as the items its quotes come to (COACHING_PLATFORM_RFC §5.7;
`docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

The answer is one JSON object, `{"bricks": [...]}`; an entry has `id`, `mark` (`right`, `wrong`, `doubtful`), `covers` (`whole`,
`part`), `missing`, and `quotes`, each with `m`, the number of the learner's message (its `FoldTurn.number`), `text`, `shows` (`right`,
`wrong`) and `copied`. An object with no such list is no answer: ValueError. Of a list that reads, what does not is left out and counted, for a
brick not marked costs little and a guessed one is believed: an id the list did not hold (`unlisted`), and an entry without a mark
or a quote that reads, or of a brick answered before it (`unread`).

**A quote is copied** unless the answer says it is not. A right one that is copied proves nothing, so no item is made of it;
a mistake is one wherever the words came from.

Public interface:
    MARKS, RIGHT, WRONG, DOUBTFUL, QUOTES_A_BRICK
    Quoted(turn, text, shows, copied) with .proves          whether an item is made of it
    BrickReading(id, mark, whole, missing, quotes)
    TalkAnswer(bricks, unlisted, unread)
    read_answer(answer, listed) -> TalkAnswer               `listed`: the ids the model was given; ValueError: see above
    brick_writes(answer, why=...) -> tuple of FoldWrite     one item a quote, of the kind `brick` (`fold_bricks.py`)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Collection, Final, Mapping, Optional, Set, Tuple

from ...code_signal import cut_at_word
from ...coaching.api import FoldWrite
from .fold_bricks import BRICK

RIGHT, WRONG, DOUBTFUL = "right", "wrong", "doubtful"
MARKS: Final[Tuple[str, ...]] = (RIGHT, WRONG, DOUBTFUL)
QUOTES_A_BRICK: Final[int] = 2
_WHOLE, _PART = "whole", "part"
_CORNER_CAP: Final[int] = 160                # a few words; a longer text is no corner and would fill every later list
_NUMBER: Final = re.compile(r"\d{1,9}")
_WHY: Final[str] = "read in the whole talk of the sitting, after it"


@dataclass(frozen=True)
class Quoted:
    turn: int
    text: str
    shows: str
    copied: bool

    @property
    def proves(self) -> bool:
        return self.shows == WRONG or not self.copied


@dataclass(frozen=True)
class BrickReading:
    """What the words of one sitting say about one brick. `missing`: the main corner not seen yet, "" for a whole one."""

    id: str
    mark: str
    whole: bool
    missing: str
    quotes: Tuple[Quoted, ...]


@dataclass(frozen=True)
class TalkAnswer:
    bricks: Tuple[BrickReading, ...] = ()
    unlisted: int = 0
    unread: int = 0


def _word(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _number(value: Any) -> int:
    """The message's number; 0, which no turn has, for anything else."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    text = _word(value)
    return int(text) if _NUMBER.fullmatch(text) else 0


def _quotes(sent: Any) -> Tuple[Quoted, ...]:
    found = []
    for one in sent if isinstance(sent, list) else ():
        if not isinstance(one, Mapping):
            continue
        number, text, shows = _number(one.get("m")), one.get("text"), _word(one.get("shows")).lower()
        if number > 0 and isinstance(text, str) and text.strip() and shows in (RIGHT, WRONG):
            found.append(Quoted(number, text.strip(), shows, one.get("copied") is not False))
    return tuple(dict.fromkeys(found))


def _brick(id_: str, entry: Mapping[str, Any]) -> Optional[BrickReading]:
    mark, covers, quotes = _word(entry.get("mark")).lower(), _word(entry.get("covers")).lower(), _quotes(entry.get("quotes"))
    if mark not in MARKS or covers not in (_WHOLE, _PART) or not quotes:
        return None
    return BrickReading(id_, mark, covers == _WHOLE, "" if covers == _WHOLE else cut_at_word(_word(entry.get("missing")), _CORNER_CAP),
                        quotes)


def read_answer(answer: Any, listed: Collection[str]) -> TalkAnswer:
    entries = answer.get("bricks") if isinstance(answer, Mapping) else None
    if not isinstance(entries, list):
        raise ValueError("the answer has no list of bricks")
    known, found = {i.casefold(): i for i in listed}, []
    seen: Set[str] = set()
    unlisted = unread = 0
    for entry in entries:
        id_ = known.get(_word(entry.get("id")).casefold()) if isinstance(entry, Mapping) else ""
        if id_ is None:
            unlisted += 1
            continue
        read = _brick(id_, entry) if id_ and id_ not in seen else None
        if read is None:
            unread += 1
            continue
        seen.add(id_)
        found.append(read)
    return TalkAnswer(tuple(found), unlisted, unread)


def brick_writes(answer: TalkAnswer, why: str = _WHY) -> Tuple[FoldWrite, ...]:
    quoted = [(b.id, q) for b in answer.bricks for q in [q for q in b.quotes if q.proves][:QUOTES_A_BRICK]]
    return tuple(FoldWrite(place, q.turn, BRICK, q.text, why, {"item": id_, "verdict": q.shows})
                 for place, (id_, q) in enumerate(quoted, start=1))
