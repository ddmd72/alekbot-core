"""Pause spans and break kinds (COACHING_PLATFORM_RFC §5.2.3, §5.4.5). Pure: stdlib and domain.

A pause span is an entry of the list attribute `pauses` with typed fields `start`, `resumes_on` (optional: the first
active day of a dated span), `ended_on` (code: the first active day after a write ends it), `break_kind`, `practice`
and `contact`; the end span is an entry with `span_kind: end`. Both ends are the first active day, so one rule reads
both. A span without its break kind, practice and contact is refused with the form; an unregistered kind is refused;
practice is kept within what the kind allows; an overlapping span is refused naming the other.

Break kinds are data in a type's vocabulary: the kernel's two (`ordinary`, `illness_or_loss`) are taken by every
type by default and never re-declared; a type adds its own with its package prefix.

Public interface:
    PauseSpan(...)                              a parsed span
    registered_break_kinds(vocabulary)          id -> BreakKind: the kernel's two and the type's own
    parse_span(entry_id, fields, kinds)         PauseSpan, or the reason it is refused
    spans_of(values, kinds)                     the spans of `pauses` values that parse (a refused one is skipped)
    overlap(span, others)                       the id of a span it overlaps, or None
    span_end(span)                              the first day it no longer covers (None: open)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Iterable, Mapping, Optional, Tuple, Union

from .extension.vocabulary import BreakKind, Vocabulary
from .kernel_vocabulary import KERNEL_BREAK_KIND_SPECS
from .names import Contact, Practice, SpanKind

SPAN_FORM = "a span needs break_kind, practice (none | a_little) and contact (unsaid | may_write | do_not_write)"

SPAN_NEEDS: Final[Tuple[str, ...]] = ("start", "break_kind", "practice", "contact")


@dataclass(frozen=True)
class PauseSpan:
    id: str
    start: date
    break_kind: str
    practice: Practice
    contact: Contact
    span_kind: SpanKind = SpanKind.PAUSE
    resumes_on: Optional[date] = None
    ended_on: Optional[date] = None

    @property
    def is_open(self) -> bool:
        return self.resumes_on is None and self.ended_on is None


def registered_break_kinds(vocabulary: Vocabulary) -> Mapping[str, BreakKind]:
    kinds = {kind.id: kind for kind in KERNEL_BREAK_KIND_SPECS}
    kinds.update({kind.id: kind for kind in vocabulary.break_kinds})
    return kinds


def _day(value: Any) -> Optional[date]:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def parse_span(entry_id: str, fields: Mapping[str, Any], kinds: Mapping[str, BreakKind]) -> Union[PauseSpan, str]:
    """The span stored under `entry_id`, or why it is refused."""
    try:
        practice = Practice(fields["practice"])
        contact = Contact(fields["contact"])
        kind_id = str(fields["break_kind"])
        span_kind = SpanKind(fields.get("span_kind") or SpanKind.PAUSE.value)
        start, resumes_on, ended_on = _day(fields["start"]), _day(fields.get("resumes_on")), _day(fields.get("ended_on"))
    except (KeyError, ValueError):
        return SPAN_FORM
    if start is None:
        return SPAN_FORM
    kind = kinds.get(kind_id)
    if kind is None:
        return f"unregistered break kind {kind_id!r}; registered: {', '.join(sorted(kinds))}"
    if practice != kind.practice and not kind.practice_may_change:
        return f"break kind {kind_id!r} keeps practice {kind.practice.value}"
    for end in (resumes_on, ended_on):
        if end is not None and end <= start:
            return ("a span ends after its start (its end is the first active day), so a pause that began today ends "
                    "tomorrow at the earliest")
    return PauseSpan(id=entry_id, start=start, break_kind=kind_id, practice=practice, contact=contact,
                     span_kind=span_kind, resumes_on=resumes_on, ended_on=ended_on)


def spans_of(values: Iterable[Any], kinds: Mapping[str, BreakKind]) -> Tuple[PauseSpan, ...]:
    """The spans of the `pauses` values in force (`ValueRecord`s: key and fields); one that no longer parses (a kind
    since unregistered) is skipped, as the write would refuse it."""
    spans = []
    for value in values:
        span = parse_span(value.key or "", value.fields, kinds)
        if isinstance(span, PauseSpan):
            spans.append(span)
    return tuple(spans)


def span_end(span: PauseSpan) -> Optional[date]:
    """The first day the span no longer covers: the earlier of its two ends; None while it is open."""
    ends = [d for d in (span.resumes_on, span.ended_on) if d is not None]
    return min(ends) if ends else None


def covers(span: PauseSpan, day: date) -> bool:
    end = span_end(span)
    return span.start <= day and (end is None or day < end)


def overlap(span: PauseSpan, others: Iterable[PauseSpan]) -> Optional[str]:
    """The id of the first other span that shares a day with `span`, or None."""
    end = span_end(span)
    for other in others:
        if other.id == span.id:
            continue
        other_end = span_end(other)
        if (end is None or other.start < end) and (other_end is None or span.start < other_end):
            return other.id
    return None
