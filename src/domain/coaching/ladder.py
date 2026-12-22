"""The silence ladder (COACHING_PLATFORM_RFC §5.4.5; ruling 9, PP-12; `day.ladder`). Pure: stdlib and domain.

A client who goes quiet is neither buried in messages nor forgotten: the daily message gets smaller after the
ladder's first step (day 2), one comeback line comes on its second (day 7), then nothing until they are back. The
type composes "smaller" from its provider's `smaller` items.

Silence counts client days with no inbound contact (any `contact_in`), from the latest of their last active day and
the last span's first active day (`resumes_on` or `ended_on`), so a pause's days are never silent days; after a dated
pause the ladder restarts from the welcome: the welcome day is ladder day 0. With no known contact and no span the
count starts at the programme's first day.

The rule is the kernel's, neutral: Learning's PoC ladder (`coaching_types/learning/learning_silence.py`) counted the
learner's turns and kept calls and cut the round after two full silent days; this one counts inbound contact and its
steps are the switch's days as the RFC writes them.

Public interface:
    LadderStep                                       FULL | SMALLER | COMEBACK | QUIET
    silence(day, contact_days, spans, start_on)      the ladder day of `day`
    ladder_step(silence, ladder)                     the step for that day under `day.ladder`
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Iterable, Tuple

from .breaks import PauseSpan, span_end


class LadderStep(str, Enum):
    FULL = "full"
    SMALLER = "smaller"
    COMEBACK = "comeback"
    QUIET = "quiet"


def silence(day: date, contact_days: Iterable[date], spans: Iterable[PauseSpan], start_on: date) -> int:
    anchors = [start_on] + [d for d in contact_days if d <= day]
    for span in spans:
        end = span_end(span)
        if end is not None and end <= day:
            anchors.append(end)
    return max((day - max(anchors)).days, 0)


def ladder_step(days_silent: int, ladder: Tuple[int, int]) -> LadderStep:
    smaller_from, comeback_on = ladder
    if days_silent > comeback_on:
        return LadderStep.QUIET
    if days_silent == comeback_on:
        return LadderStep.COMEBACK
    if days_silent >= smaller_from:
        return LadderStep.SMALLER
    return LadderStep.FULL
