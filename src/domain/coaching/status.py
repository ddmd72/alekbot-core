"""The programme's status (COACHING_PLATFORM_RFC §5.4.5; R4): one source, computed from the spans, never stored.
Pure: stdlib and domain. For a coaching project the Passport's `status:` line is its mirror (written by code, P13).

`stopped` when an end span covers the day, `paused` when a pause does (from its `start` up to the day before
`resumes_on` or `ended_on`, the first active day of either); `active` otherwise. So a `resumes_on` opens a stopped
programme again as it ends a pause. The status and the span that gives it are one read, so they cannot disagree.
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


def status_span(spans: Iterable[PauseSpan], day: date) -> Optional[PauseSpan]:
    """The span that makes `day` stopped or paused (an end span before a pause, then the latest started), or None."""
    covering = [s for s in spans if covers(s, day)]
    return max(covering, key=lambda s: (s.span_kind is SpanKind.END, s.start)) if covering else None


def programme_status(spans: Iterable[PauseSpan], day: date) -> ProgrammeStatus:
    span = status_span(spans, day)
    if span is None:
        return ProgrammeStatus.ACTIVE
    return ProgrammeStatus.STOPPED if span.span_kind is SpanKind.END else ProgrammeStatus.PAUSED


def current_span(spans: Iterable[PauseSpan], day: date) -> Optional[PauseSpan]:
    """The pause span covering `day` (the latest started, should two be stored), or None."""
    return status_span((s for s in spans if s.span_kind is SpanKind.PAUSE), day)
