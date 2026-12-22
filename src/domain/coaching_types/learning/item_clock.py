"""The item clock of a course: the ladder of `word_schedule` with the hold on a corrected phrase
(COACHING_PLATFORM_RFC §5.6.1). Pure: stdlib and domain.

**Why a hold.** A phrase the learner said wrongly and was given right is recalled in a round long before it replaces the
old habit in free speech. So the ladder brings it back every 25 days, and no more rarely, until the learner says it right
in a call; a round, where the phrase is asked for, never lifts the hold.

**The rule.** A phrase is *on hold* while its last correction (`corrected`) is not followed by a later day on which it was
said right in a call (`said_in_call`). What each event does:

| Event | The clock |
|---|---|
| recalled when due (a pass) | one step up: 1, 4, 10, 25, 60, 150 days; the recheck passed, the same step again |
| recalled before it is due | recorded; the schedule is kept |
| missed (a fail) | asked again the next day; two steps lower, never below the first; a new word stays at the start |
| corrected in a lesson | the day is kept as `corrected`: the phrase is on hold. A step past 25 days comes back to it, due at most 25 days on; a lower step, a pending recheck, an earlier day and a parking's day stay |
| said right in a call (a pass of a call's review) | the day is kept as `said_in_call`, for every phrase; the hold ends first, then the pass counts as any other, so a phrase due at the 25-day step goes on to 60 |
| said right in a call on a day it was already answered right | the day is kept as `said_in_call` and nothing else changes: no second result, no step, no due day |
| said right in a call on a day it was missed | nothing: that day's first answer stands |
| on hold | every event above, but a pass never leads past the 25-day step: at it, the phrase is due again in 25 days; and in the rounds it is never due later than that |
| out of the rounds (parked, dropped) | as without a hold: a parking may last longer than 25 days, and both days are kept, so a phrase that comes back is still on hold. An answer ends the parking, and from that day the phrase is due within 25 days |
| put back to the first step (reset) | as without a hold; both days are kept |
| after a long break | nothing: no day of the break changes a clock. What fell due waits, the most overdue first |

A correction and a call on one day leave the phrase on hold: the order within the day is not known, and a phrase given
that same day is repeated, not recalled. A result is one a day per phrase, which protects the schedule from being
stretched twice; it says nothing against the hold ending, so a learner whose round comes before the call each day still
ends it. A correction of a dropped phrase is refused.

*Held* means learnt elsewhere (`topic_map.is_held`); here a phrase is *on hold*. The two are independent: a phrase on
hold at the 25-day step is learnt.

Public interface:
    HOLD_STEP
    on_hold(clock) -> bool
    answered(clock, result, day, in_call=False) -> WordClock      raises ValueError as `word_schedule.apply_result`
    said_after_the_round(clock, day) -> Optional[WordClock]        a call's pass on a day already answered; None: nothing
                                                                  to keep
    corrected(clock, day) -> WordClock                            raises ValueError for a dropped phrase
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from typing import Final, Optional

from .word_schedule import HistoryEntry, WordClock, WordResult, apply_result, out_of_rounds, step_days

HOLD_STEP: Final[int] = 4          # the 25-day step of `word_schedule.STEP_DAYS`


def on_hold(clock: WordClock) -> bool:
    """Whether the phrase was corrected and not said right in a call on a later day."""
    if clock.corrected is None:
        return False
    return clock.said_in_call is None or clock.said_in_call <= clock.corrected


def _within_hold(clock: WordClock, day: date) -> WordClock:
    """`clock` as the hold leaves it on `day`: no step past `HOLD_STEP`, and a phrase in the rounds due within its
    pause (a parked one keeps the day it comes back on)."""
    if not on_hold(clock):
        return clock
    due = clock.due if out_of_rounds(clock, day) else min(clock.due, day + timedelta(days=step_days(HOLD_STEP)))
    return replace(clock, step=min(clock.step, HOLD_STEP), due=due)


def answered(clock: WordClock, result: WordResult, day: date, in_call: bool = False) -> WordClock:
    """The clock after the learner's first answer of `day`; `in_call`: the answer is a call's (module table)."""
    after = apply_result(clock, result, day)
    if in_call and result is WordResult.PASS:
        after = replace(after, said_in_call=day)
    return _within_hold(after, day)


def said_after_the_round(clock: WordClock, day: date) -> Optional[WordClock]:
    """The clock after a call's pass on a `day` whose first answer was a pass: that day as `said_in_call`, and nothing
    else. None when it has nothing to keep: the day's answer was a fail, or there was none, or a call of that day or a
    later one is kept already."""
    if HistoryEntry(day, WordResult.PASS) not in clock.history:
        return None
    if clock.said_in_call is not None and clock.said_in_call >= day:
        return None
    return replace(clock, said_in_call=day)


def corrected(clock: WordClock, day: date) -> WordClock:
    """The clock of a phrase that was, on `day`, the right form of what the learner had said wrongly."""
    if clock.dropped is not None:
        raise ValueError("a dropped word takes no correction")
    return _within_hold(replace(clock, corrected=day), day)
