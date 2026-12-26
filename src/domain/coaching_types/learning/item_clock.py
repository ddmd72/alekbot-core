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
| not said, or said wrongly, in a call on a day it was answered right | that day's answer becomes a miss: the clock as if the pass had never been, then a miss. A phrase that comes back in a round is not yet a phrase the learner has when they need it |
| on hold | every event above, but a pass never leads past the 25-day step: at it, the phrase is due again in 25 days; and in the rounds it is never due later than that |
| out of the rounds (parked, dropped) | as without a hold: a parking may last longer than 25 days, and both days are kept, so a phrase that comes back is still on hold. An answer ends the parking, and from that day the phrase is due within 25 days |
| put back to the first step (reset) | as without a hold; both days are kept |
| after a long break | nothing: no day of the break changes a clock. What fell due waits, the most overdue first |

A correction and a call on one day leave the phrase on hold: the order within the day is not known, and a phrase given
that same day is repeated, not recalled. A result is one a day per phrase, which protects the schedule from being
stretched twice; it says nothing against the hold ending, so a learner whose round comes before the call each day still
ends it. A correction of a dropped phrase is refused.

**The clock of before a pass** is not stored, so it is worked out from what the line keeps (`missed_in_call`). Of all the
clocks that the day's pass could have turned into this one, most often every one leads to the same clock after a miss. Where
they do not, since a pass at the last step, or at the one a hold stops at, looks the same from two steps, it is the one that
the days on the line lead to: its results, its last correction, its last call.

**Where that cannot be told, the miss counts all the same, from the lower of the possible steps.** A miss where the phrase was
needed is the stronger evidence, and one repetition too many is the cheaper mistake. So it is with
- a phrase corrected on an earlier day, answered right since and said in a call on that very day: an earlier call, which
  would have ended the hold, would have left its day in the same place. The phrase is then on hold;
- a phrase corrected on that very day that now stands at the 25-day step: a correction brings every higher step to it;
- a phrase at the last step said right in two calls or more since its correction: the days do not say which ended the hold;
- a phrase once put back to the first step, or corrected before its last correction: it has no day on the line for that, and
  its days mostly lead to another clock than the one there is. Should they lead to the same one, the miss is counted from a
  step beside the right one; the phrase is asked again the next day in any case.

*Held* means learnt elsewhere (`topic_map.is_held`); here a phrase is *on hold*. The two are independent: a phrase on
hold at the 25-day step is learnt.

Public interface:
    HOLD_STEP
    on_hold(clock) -> bool
    answered(clock, result, day, in_call=False) -> WordClock      raises ValueError as `word_schedule.apply_result`
    said_after_the_round(clock, day) -> Optional[WordClock]        a call's pass on a day already answered; None: nothing
                                                                  to keep
    missed_in_call(clock, day) -> Optional[WordClock]             a call's miss on a day already answered right; None: the
                                                                  day's answer was no pass, or the word is dropped
    corrected(clock, day) -> WordClock                            raises ValueError for a dropped phrase
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from typing import Final, List, Optional

from .word_schedule import (FIRST_STEP, LAST_STEP, NEW_STEP, HistoryEntry, WordClock, WordResult, apply_result, new_word,
                            out_of_rounds, step_days)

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


def _led_to(clock: WordClock, before: date) -> List[WordClock]:
    """The clocks of before the day `before` that the days kept on the line lead a new word to: every result, the last
    correction and the last call. When that call came after the correction, an earlier one may have ended the hold: each
    pass between them is tried as that one."""
    given, said = clock.corrected, clock.said_in_call
    earlier = [e for e in clock.history if e.day < before]
    freed: List[Optional[date]] = [e.day for e in earlier if e.result is WordResult.PASS and given is not None
                                   and said is not None and given < e.day <= said]
    found: List[WordClock] = []
    for day in freed or [said]:
        now, told = new_word(clock.added), False
        for entry in earlier:
            if given is not None and not told and given < entry.day:
                now, told = corrected(now, given), True
            now = answered(now, entry.result, entry.day, in_call=entry.day in (day, said))
        found.append(corrected(now, given) if given is not None and not told and given < before else now)
    return found


def _passed(was: WordClock, clock: WordClock, day: date, in_call: bool = False) -> bool:
    """Whether the pass of `day`, and what else that day brought, turns `was` into `clock`. `in_call`: the pass may have been
    a call's, which ends the hold before it counts."""
    if in_call and _passed(replace(was, corrected=None), clock, day):
        return True
    after = answered(was, WordResult.PASS, day)
    after = corrected(after, day) if clock.corrected == day else after
    return (after.step, after.recheck) == (clock.step, clock.recheck) and (
        after.due == clock.due or clock.parked_until is not None)


def _before_the_pass(clock: WordClock, day: date, in_call: bool, hidden: bool) -> List[WordClock]:
    """The clocks that the pass of `day` turns into `clock`. The day such a clock was due on tells no more than whether the
    pass came early, so one of each is tried. Its step is one its results allow: a pass takes a phrase one step up at most, a
    miss two down, and only a phrase put back to the first step lost its recheck. `hidden`: an earlier call may have ended
    the hold, so a step past the hold's is possible too. A line whose
    days cannot have led to it gives the one a step below."""
    earlier = clock.history[:-1]
    passes = sum(e.result is WordResult.PASS for e in earlier)
    missed_last = bool(earlier) and earlier[-1].result is WordResult.FAIL
    base = replace(clock, history=earlier, parked_until=None, corrected=None if clock.corrected == day else clock.corrected)
    found = [replace(base, step=step, due=due, recheck=None) for step in range(NEW_STEP, (1 if missed_last else min(passes + 1, LAST_STEP)) + 1)
             for due in {day, max(clock.due, day)}]
    if missed_last:
        found += [replace(base, step=step, due=day, recheck=day)
                  for step in range(NEW_STEP, min(max(passes - 1, 1), LAST_STEP) + 1)]
    return [was for was in found if (hidden or not (was.step > HOLD_STEP and on_hold(was)))
            and _passed(was, clock, day, in_call)] or [replace(base, step=max(clock.step - 1, NEW_STEP), due=day, recheck=None)]


def missed_in_call(clock: WordClock, day: date) -> Optional[WordClock]:
    """The clock after a call's miss on a `day` whose first answer was a pass (module docstring)."""
    if clock.dropped is not None or not clock.history or clock.history[-1] != HistoryEntry(day, WordResult.PASS):
        return None
    given, in_call = clock.corrected, clock.said_in_call == day
    clock = replace(clock, said_in_call=None) if in_call else clock
    hidden = in_call and given is not None and any(e.result is WordResult.PASS and given < e.day < day for e in clock.history)
    could = {answered(was, WordResult.FAIL, day).step: was for was in _before_the_pass(clock, day, in_call, hidden)}
    if len({max(step, FIRST_STEP) for step in could}) > 1:      # 0 and 1 are the same to a phrase just missed
        told = [] if hidden or given == day and clock.step == HOLD_STEP else _led_to(clock, day)
        led = {was.step: was for was in told if _passed(was, clock, day, in_call)}
        could = led if len(led) == 1 else could
    missed = answered(could[min(could)], WordResult.FAIL, day)
    return corrected(missed, day) if clock.corrected == day else missed


def corrected(clock: WordClock, day: date) -> WordClock:
    """The clock of a phrase that was, on `day`, the right form of what the learner had said wrongly."""
    if clock.dropped is not None:
        raise ValueError("a dropped word takes no correction")
    return _within_hold(replace(clock, corrected=day), day)
