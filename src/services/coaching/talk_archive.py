"""The turns of a day that an earlier fold took out of the session, read back from the archive (`domain/project_archive.py`),
for a talk that is gone over once more at its fold (`talk_pass.py`), and for the day of a call (`day_talk.py`).

A day may be folded more than once, say a talk at noon and a sitting in the evening. What the client had been shown that day
before they wrote decides whether their words are their own, so without the noon the evening proves nothing. The archive has the
words and not where they came from: such a turn has no id, is not known to have been typed and can carry no quote. The
assistant's part there holds the text of its tools too, which can only make code refuse more.

What is missing is told by the numbers, which run without a gap: the archives are read back, the newest first, until the
numbers reach a turn of an earlier day or the project's first. When they do not, `since` says so, and the day counts as one
whose beginning nobody saw.

An archive lies under the month of its fold, which its number does not tell. The fold before this one may be of a month before
the talk's first turn, and on a day of two folds the one that matters is the fold before that. So the months looked in begin
`_BEFORE` the previous fold.

Public interface:
    ArchiveText                         (user id, workspace path) -> the file's text, or None
    MAX_FOLDS_BACK
    earlier_words(read, user_id, slug, generation, talk, stored, first, zone, cutoff, now, folded, folds_back) -> (turns, since)
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Awaitable, Callable, Collection, Dict, List, Optional, Tuple

from ...domain.coaching.client_day import client_day
from ...domain.coaching_hooks import FoldTurn
from ...domain.project_archive import ArchiveTurn, archive_base, parse_archive
from ...utils.logger import logger

ArchiveText = Callable[[str, str], Awaitable[Optional[str]]]
MAX_FOLDS_BACK = 10         # of one day and the one before it; a bound on the reads, not a count to expect
_BEFORE = timedelta(days=31)


def _months(first: datetime, last: datetime) -> List[str]:
    """The months a fold between the two was archived under, the latest first."""
    first, last = first.astimezone(timezone.utc), last.astimezone(timezone.utc)
    year, month, out = last.year, last.month, []
    while (year, month) >= (first.year, first.month):
        out.append(f"{year:04d}-{month:02d}")
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return out


async def _fold(read: ArchiveText, user_id: str, slug: str, generation: int, months: List[str]) -> List[ArchiveTurn]:
    for month in months:
        base = f"{archive_base(slug, month)}{generation}"
        whole = await read(user_id, f"{base}.md")
        if whole is not None:
            return parse_archive([whole])
        parts: List[str] = []
        while (part := await read(user_id, f"{base}/part-{len(parts) + 1:03d}.md")) is not None:
            parts.append(part)
        if parts:
            return parse_archive(parts)
    return []           # no archive: a fold that kept every turn writes none


def _turn(lines: List[ArchiveTurn]) -> FoldTurn:
    return FoldTurn(number=lines[0].seq, id="", at=lines[0].at,
                    words="\n\n".join(line.text for line in lines if line.author_name == "owner"),
                    answer="\n\n".join(line.text for line in lines if line.author_name == "assistant"))


async def earlier_words(read: ArchiveText, user_id: str, slug: str, generation: int, talk: Tuple[FoldTurn, ...],
                        stored: Collection[int], first: datetime, zone: str, cutoff: int,
                        now: datetime, folded: Optional[datetime] = None,
                        folds_back: int = MAX_FOLDS_BACK) -> Tuple[Tuple[FoldTurn, ...], Optional[datetime]]:
    """The turns missing from `talk` since the start of the client day of `first`, its earliest turn that is to be read, and
    `FoldMoment.since`: an instant of the last day whose beginning is not seen, None when the project began on that day. `stored`: the
    numbers at hand, those of other members' messages too, which are no turns of a talk. `generation`: the last one folded;
    `folded`: when the one before it was, None when there was none. `folds_back`: how many archives are looked in at most."""
    day: date = client_day(first, zone, cutoff)
    found: Dict[int, FoldTurn] = {}
    days = {turn.number: turn.at for turn in talk}
    known = set(stored)
    months = _months(min(first, folded or first) - _BEFORE, now)

    def reached() -> int:
        """The lowest number from which none is missing."""
        lowest = max(known)
        while lowest - 1 in known:
            lowest -= 1
        return lowest

    def whole() -> bool:
        lowest = reached()
        return lowest <= 1 or lowest in days and client_day(days[lowest], zone, cutoff) < day

    for back in range(generation, max(-1, generation - folds_back), -1):
        if whole():
            break
        try:
            turns = await _fold(read, user_id, slug, back, months)
        except Exception as e:      # as if it were not there: the day's beginning is not seen
            logger.warning("[CoachingTalk] %s:%s archive of fold %d not read: %s: %s", user_id[:8], slug, back,
                           type(e).__name__, e)
            continue
        by_number: Dict[int, List[ArchiveTurn]] = {}
        for turn in turns:
            by_number.setdefault(turn.seq, []).append(turn)
        for number, lines in by_number.items():
            days.setdefault(number, lines[0].at)
            if number not in known:
                found[number] = _turn(lines)
                known.add(number)
    lowest = reached()
    begins = days.get(lowest, first)
    since = None if lowest <= 1 and client_day(begins, zone, cutoff) == day else begins
    return tuple(turn for number, turn in sorted(found.items())
                 if (turn.words or turn.answer) and number >= lowest and client_day(turn.at, zone, cutoff) >= day), since
