"""The programme's status (COACHING_PLATFORM_RFC §5.4.5; R4): one source, computed from the spans, never stored.
Pure: stdlib and domain. For a coaching project the Passport's `status:` line is its mirror (written by code, P13).

`stopped` with an end span and no end day; `paused` when a span covers the day (from its `start` up to the day before
`resumes_on` or `ended_on`); `active` otherwise.
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Iterable, Optional

from .breaks import PauseSpan, covers
from .names import SpanKind


class ProgrammeStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    STOPPED = "stopped"


def programme_status(spans: Iterable[PauseSpan], day: date) -> ProgrammeStatus:
    paused = False
    for span in spans:
        if span.start > day:
            continue
        if span.span_kind is SpanKind.END:
            if span.ended_on is None or day < span.ended_on:
                return ProgrammeStatus.STOPPED
        elif covers(span, day):
            paused = True
    return ProgrammeStatus.PAUSED if paused else ProgrammeStatus.ACTIVE


def current_span(spans: Iterable[PauseSpan], day: date) -> Optional[PauseSpan]:
    """The pause span covering `day` (the latest started, should two be stored), or None."""
    covering = [s for s in spans if s.span_kind is SpanKind.PAUSE and covers(s, day)]
    return max(covering, key=lambda s: s.start) if covering else None
