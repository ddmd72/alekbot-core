"""The mark of a talk that is read after its fold (COACHING_PLATFORM_RFC §5.7, hook 10): one small document of a programme
(`coaching_current/_talk_read`) that says which folded turns a type still has to read (`extension/fold.py` `ReadsTalk`) and
which it has read. Operational, no record: nothing about the client is read from it. Pure: stdlib and domain.

| Field | Meaning |
|---|---|
| `state`, `at`, `task` | `queued`, `running`, `done`, `failed`; since when; by which task |
| `waiting` | the numbers of the turns taken at a fold and not read; while a number stands here, its turn is kept |
| `since` | when the oldest of `waiting` was taken: what `KEPT_FOR` counts from, whatever happens to the mark later |
| `read` | the numbers read (or given up) whose turns may still be stored: the ones the session keeps, so that the next fold does not have them read again, and the ones not deleted yet |

A turn goes from `waiting` to `read` in one step and is deleted after it, so a task that dies between the two leaves neither a
turn read twice nor one nobody deletes: whoever comes next, the next reading or the hourly tick, deletes what stands in
`read` and has left the session.

Public interface:
    TalkState, TalkReadMark(state, at, task, waiting, read, since)
    RUNNING_FOR, KEPT_FOR
    task_key(mark, generation, now) -> str                          the task a fold's offer is read by
    offered(mark, now, task, numbers) -> TalkReadMark               the turns of one more fold
    withdrawn(mark, now, task, numbers) -> TalkReadMark | None      an offer nobody will read
    running(mark, now) -> bool
    taken(mark, now, task) -> TalkReadMark | None                   None: nothing waits, or a task is at it
    looks_again(mark, now, task) -> TalkReadMark | None             the task has gone and comes back
    uncut(mark, now, task) -> TalkReadMark | None                   the fold's cut never came: the turns are the session's
    settled(mark, now, task, numbers, state) -> TalkReadMark | None read, or given up
    cleaned(mark, gone) -> TalkReadMark | None                      the turns `gone` are deleted
    overdue(mark, now) -> bool                                      `waiting` has been kept as long as it may be
    sitting_numbers(sitting, turns) -> frozenset of int             the turns of `turns` that are the sitting's
    unread(sittings, mark, generation, day, begins=0) -> bool       whether one of `sittings`, the ones a type reads, has its
                                                                    reading still before it
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Collection, Final, FrozenSet, Iterable, Optional, Sequence, Tuple

from ..coaching_hooks import FoldTurn
from .names import SittingStatus
from .records import SittingRecord

RUNNING_FOR: Final[timedelta] = timedelta(minutes=30)       # the task's own deadline: past it, its process is gone
# The owner's limit for a kept turn is two days. The tick that keeps it is hourly, so it counts an hour less.
KEPT_FOR: Final[timedelta] = timedelta(hours=47)
# A sitting is waited for on its own client day and the next: a fold that never comes, or a mark nobody cleans, holds no plan longer.
AWAITED_FOR: Final[timedelta] = timedelta(days=1)


class TalkState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class TalkReadMark:
    state: str
    at: datetime
    task: str
    waiting: Tuple[int, ...] = ()
    read: Tuple[int, ...] = ()
    since: Optional[datetime] = None


def _sorted(numbers: Iterable[int]) -> Tuple[int, ...]:
    return tuple(sorted(set(numbers)))


def running(mark: Optional[TalkReadMark], now: datetime) -> bool:
    return mark is not None and mark.state == TalkState.RUNNING.value and now - mark.at < RUNNING_FOR


def task_key(mark: Optional[TalkReadMark], generation: int, now: datetime) -> str:
    """One generation is cut once, so its number names the fold, and a fold delivered again finds its own task. Only after
    that task gave up waiting for the cut is there another: the queue still holds the first one's name."""
    base = str(generation)
    if mark is None or mark.task.split("-")[0] != base:
        return base
    return f"{base}-{int(now.timestamp())}" if mark.state == TalkState.FAILED.value else mark.task


def offered(mark: Optional[TalkReadMark], now: datetime, task: str, numbers: Collection[int]) -> TalkReadMark:
    """A task at work keeps the mark: it has its own numbers, and the new ones wait for `task`."""
    if mark is None:
        return TalkReadMark(TalkState.QUEUED.value, now, task, _sorted(numbers), (), now)
    waiting = _sorted({*mark.waiting, *numbers} - set(mark.read))
    since = mark.since if mark.waiting and mark.since is not None else now
    if running(mark, now):
        return replace(mark, waiting=waiting, since=since)
    return TalkReadMark(TalkState.QUEUED.value, now, task, waiting, mark.read, since)


def withdrawn(mark: Optional[TalkReadMark], now: datetime, task: str,
              numbers: Collection[int]) -> Optional[TalkReadMark]:
    if mark is None:
        return None
    left = _sorted(set(mark.waiting) - set(numbers))
    if running(mark, now):
        return replace(mark, waiting=left, since=mark.since if left else None)
    return TalkReadMark(TalkState.FAILED.value, now, task, left, mark.read, mark.since if left else None)


def taken(mark: Optional[TalkReadMark], now: datetime, task: str) -> Optional[TalkReadMark]:
    if mark is None or not mark.waiting or running(mark, now):
        return None
    return replace(mark, state=TalkState.RUNNING.value, at=now, task=task)


def looks_again(mark: Optional[TalkReadMark], now: datetime, task: str) -> Optional[TalkReadMark]:
    return replace(mark, state=TalkState.QUEUED.value, at=now) if mark is not None and mark.task == task else None


def uncut(mark: Optional[TalkReadMark], now: datetime, task: str) -> Optional[TalkReadMark]:
    """`waiting` stays: the cut may still come, and then nobody but its readers and `KEPT_FOR` would delete the turns."""
    if mark is None or mark.task != task or running(mark, now):
        return None
    return replace(mark, state=TalkState.FAILED.value, at=now)


def settled(mark: Optional[TalkReadMark], now: datetime, task: str, numbers: Collection[int],
            state: TalkState) -> Optional[TalkReadMark]:
    """What a fold offered while `task` was at work goes on waiting, for the task of that fold; it came after `mark.at`."""
    if mark is None:
        return None
    waiting = _sorted(set(mark.waiting) - set(numbers))
    read = _sorted({*mark.read, *(set(mark.waiting) & set(numbers))})
    since = max(mark.since or mark.at, mark.at) if waiting else None
    if mark.task != task and running(mark, now):
        return replace(mark, waiting=waiting, read=read, since=since)
    return TalkReadMark(TalkState.QUEUED.value if waiting else state.value, now, task, waiting, read, since)


def cleaned(mark: Optional[TalkReadMark], gone: Collection[int]) -> Optional[TalkReadMark]:
    if mark is None or not set(mark.read) & set(gone):
        return None
    return replace(mark, read=_sorted(set(mark.read) - set(gone)))


def overdue(mark: Optional[TalkReadMark], now: datetime) -> bool:
    return (mark is not None and bool(mark.waiting) and not running(mark, now)
            and now - (mark.since or mark.at) >= KEPT_FOR)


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


def unread(sittings: Iterable[SittingRecord], mark: Optional[TalkReadMark], generation: int, day: date,
           begins: int = 0) -> bool:
    """A sitting is unread while the session its turns are in goes on, since its fold is still to come: the session it was
    opened in (`generation`: the project's own now), or the one whose first own turn is `begins` (0: not known) when its opening
    turn is not below that. A message answered while the talk before it is folded names the old generation and is stored in the
    new one, and only its number tells. It is unread too while its opening turn waits to be read. One whose turns went unread is neither, so nobody waits for it.
    Of a sitting a fold cut in two, the opening turn decides."""
    waiting = mark.waiting if mark is not None else ()
    return any(s.envelope.turn is not None and (s.envelope.turn.generation == generation or s.envelope.turn.seq in waiting
                                                or 0 < begins <= s.envelope.turn.seq)
               for s in sittings if s.performed_on >= day - AWAITED_FOR)
