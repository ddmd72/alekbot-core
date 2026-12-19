"""The stuck threshold of a course-map item: when a grammar form or a sound has gone through its rounds without
passing and the bot should act on it by the target-stuck card (alek-ops `designs/learning_language_method.md` P7 items 5
and 7, and P11 on failure). Pure: stdlib and domain.

The method's rules, as code counts them:
- a form (map id letters `G`): P7 item 7, not appeared after two cycles — two rounds that ended another_round;
- a sound (letters `S`): P11, about four practice cycles — four rounds that ended another_round.
Items of any other letters (`H` hearing only, `F` phrases, anything else) are never counted: phrases are words of the
words ledger, a failing one is a word-leech there.

A round is a judged check that ended `another_round`; P7 item 5 puts the check two to four weeks after the first meeting,
so two rounds lie at least `ROUND_GAP_DAYS` apart. Over an item's states in the order written:
- the run is the states after the item's last state that is not `another_round` (`passed`, `too_early`, `assumed`
  each end the run, so the count restarts after them);
- the run's first state is a counted round; each later state is a counted round when it is written `ROUND_GAP_DAYS` or
  more days after the last counted round, and otherwise an amendment of the round before it, never a new round;
- the item is stuck when its latest state is a counted round's own (nothing was written after the counting round) and
  the count n of counted rounds is N (`ROUNDS_TO_RAISE`), or n > N with (n - N) % N == 0.

The fact closes by the file: any state written on the item after the counting round (an amendment, `too_early`,
`passed`) makes the latest state something else. It comes back after N further counted rounds.

Public interface:
    ROUND_STATE, ROUND_GAP_DAYS, ROUNDS_TO_RAISE
    ItemKind, StuckFinding(kind, rounds, first_day, last_day)
    item_kind(item_id) -> Optional[ItemKind]
    stuck_finding(item) -> Optional[StuckFinding]
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import Enum
from types import MappingProxyType
from typing import Final, List, Mapping, Optional

from .course_map import ItemState, MapItem

ROUND_STATE: Final[str] = "another_round"
ROUND_GAP_DAYS: Final[int] = 14
# The id letters of the map's own spelling -> the rounds that end another_round before the item is stuck.
ROUNDS_TO_RAISE: Mapping[str, int] = MappingProxyType({"G": 2, "S": 4})

_LETTERS = re.compile(r"[A-Z]+")


class ItemKind(str, Enum):
    """What a counted item is."""

    FORM = "form"
    SOUND = "sound"


_KIND_OF_LETTERS: Final[Mapping[str, ItemKind]] = MappingProxyType({"G": ItemKind.FORM, "S": ItemKind.SOUND})


@dataclass(frozen=True)
class StuckFinding:
    """A crossed threshold: the item's kind, the counted rounds of its run, and the days of the first and last."""

    kind: ItemKind
    rounds: int
    first_day: date
    last_day: date


def _letters(item_id: str) -> str:
    found = _LETTERS.match(item_id)
    return found.group(0) if found is not None else ""


def item_kind(item_id: str) -> Optional[ItemKind]:
    """The kind of the item `item_id` (by the letters before its digits), None for an item no round is counted on."""
    return _KIND_OF_LETTERS.get(_letters(item_id))


def stuck_finding(item: MapItem) -> Optional[StuckFinding]:
    """The stuck threshold the item crosses now, or None (module docstring)."""
    kind, raise_at = item_kind(item.item_id), ROUNDS_TO_RAISE.get(_letters(item.item_id))
    if kind is None or raise_at is None or not item.states:
        return None
    run: List[ItemState] = []
    for state in reversed(item.states):
        if state.state != ROUND_STATE:
            break
        run.append(state)
    run.reverse()
    rounds: List[ItemState] = []
    for state in run:
        if not rounds or (state.day - rounds[-1].day).days >= ROUND_GAP_DAYS:
            rounds.append(state)
    count = len(rounds)
    if not run or run[-1] is not rounds[-1] or count < raise_at or (count - raise_at) % raise_at != 0:
        return None
    return StuckFinding(kind, count, rounds[0].day, rounds[-1].day)
