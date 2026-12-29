"""Which turns of a folded talk are a sitting's, and which sittings are still to be read by a pass of the fold (COACHING_PLATFORM_RFC §5.7;
`extension/fold.py` `ReadsTalk`). Pure: stdlib and domain.

Public interface:
    AWAITED_FOR
    sitting_numbers(sitting, turns) -> frozenset of int             the turns of `turns` that are the sitting's
    unread(sittings, generation, day, begins=0) -> bool             whether one of `sittings`, the ones a type reads, has its
                                                                    reading still before it
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Final, FrozenSet, Iterable, Sequence

from ..coaching_hooks import FoldTurn
from .names import SittingStatus
from .records import SittingRecord

# A sitting is waited for on its own client day and the next: a fold that never comes holds no plan longer.
AWAITED_FOR: Final[timedelta] = timedelta(days=1)


def sitting_numbers(sitting: SittingRecord, turns: Sequence[FoldTurn]) -> FrozenSet[int]:
    """From the turn that opened the sitting to the one that closed it, or to the last message it holds when no turn closed it;
    by the turns' numbers, never by the clock. One that is open, or that ends after these turns, goes on to the last of them.
    One whose opening lies before them and whose end is not among them was over before they began, unless it holds more messages
    than there were numbers before them (`SittingRecord.messages`, the opening one among them): each message has a number of its
    own, so it went on into them and past them, as the middle of a meeting that two folds cut does."""
    opening = sitting.envelope.turn
    if opening is None or not turns:
        return frozenset()
    by_id = {turn.id: turn.number for turn in turns if turn.id}
    numbers = [turn.number for turn in turns]
    start = by_id.get(opening.id, opening.seq)
    if start < 1:           # the run that opened it did not know its number
        return frozenset()
    end = by_id.get(sitting.closed_turn or sitting.last_message or opening.id)
    if end is None:
        over = sitting.status is not SittingStatus.OPEN and start + (sitting.messages or 1) - 1 < min(numbers)
        if over:
            return frozenset()
        end = max(numbers)
    elif sitting.status is SittingStatus.OPEN:
        end = max(numbers)
    return frozenset(n for n in numbers if start <= n <= end)


def unread(sittings: Iterable[SittingRecord], generation: int, day: date, begins: int = 0) -> bool:
    """A sitting is unread while the session its turns are in goes on, since its fold is still to come: the session it was
    opened in (`generation`: the project's own now), or the one whose first own turn is `begins` (0: not known) when its opening
    turn is not below that. A message answered while the talk before it is folded names the old generation and is stored in the
    new one, and only its number tells. Of a sitting a fold cut in two, the opening turn decides."""
    return any(s.envelope.turn is not None and (s.envelope.turn.generation == generation or 0 < begins <= s.envelope.turn.seq)
               for s in sittings if s.performed_on >= day - AWAITED_FOR)
