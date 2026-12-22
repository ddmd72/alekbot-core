"""Status and pause spans (`src/domain/coaching/{status,breaks}.py`, COACHING_PLATFORM_RFC §5.2.3, §5.4.5)."""
from datetime import date

import pytest

from src.domain.coaching.breaks import PauseSpan, overlap, parse_span, registered_break_kinds
from src.domain.coaching.names import Contact, Practice, SpanKind
from src.domain.coaching.status import ProgrammeStatus, current_span, programme_status, status_span
from tests.fixtures.coaching_types.toy import VOCABULARY

KINDS = registered_break_kinds(VOCABULARY)


def _span(start, resumes_on=None, ended_on=None, kind=SpanKind.PAUSE, id="brk-1"):
    return PauseSpan(id=id, start=start, break_kind="ordinary", practice=Practice.A_LITTLE, contact=Contact.UNSAID,
                     span_kind=kind, resumes_on=resumes_on, ended_on=ended_on)


DATED = _span(date(2027, 3, 10), resumes_on=date(2027, 3, 15))
ENDED = _span(date(2027, 3, 10), ended_on=date(2027, 3, 12))
OPEN = _span(date(2027, 3, 10))
END = _span(date(2027, 4, 1), kind=SpanKind.END, id="brk-2")
END_RETURNED = _span(date(2027, 4, 1), ended_on=date(2027, 5, 1), kind=SpanKind.END, id="brk-2")


@pytest.mark.parametrize("spans, day, expected", [
    ((), date(2027, 3, 10), ProgrammeStatus.ACTIVE),
    ((DATED,), date(2027, 3, 9), ProgrammeStatus.ACTIVE),
    ((DATED,), date(2027, 3, 10), ProgrammeStatus.PAUSED),
    ((DATED,), date(2027, 3, 14), ProgrammeStatus.PAUSED),
    ((DATED,), date(2027, 3, 15), ProgrammeStatus.ACTIVE),     # resumes_on is the first active day
    ((ENDED,), date(2027, 3, 12), ProgrammeStatus.ACTIVE),     # so is ended_on
    ((OPEN,), date(2028, 1, 1), ProgrammeStatus.PAUSED),
    ((OPEN, END), date(2027, 4, 1), ProgrammeStatus.STOPPED),
    ((END_RETURNED,), date(2027, 5, 1), ProgrammeStatus.ACTIVE),
])
def test_status_is_computed_from_the_spans(spans, day, expected):
    assert programme_status(spans, day) is expected


def test_the_current_span_is_the_one_covering_the_day():
    assert current_span((DATED, END), date(2027, 3, 12)) == DATED
    assert current_span((DATED,), date(2027, 3, 15)) is None


def test_a_stopped_programme_is_active_again_from_the_day_its_end_span_is_given():
    """§5.2.3: one rule ends a pause and an end, `resumes_on` the first active day of either."""
    opened = _span(date(2027, 4, 1), resumes_on=date(2027, 5, 1), kind=SpanKind.END, id="brk-2")
    assert programme_status((opened,), date(2027, 4, 30)) is ProgrammeStatus.STOPPED
    assert programme_status((opened,), date(2027, 5, 1)) is ProgrammeStatus.ACTIVE


def test_the_span_that_gives_the_status_is_the_end_before_a_pause_and_none_while_active():
    assert status_span((OPEN, END), date(2027, 4, 1)) == END and status_span((OPEN, END), date(2027, 3, 20)) == OPEN
    assert status_span((DATED,), date(2027, 3, 15)) is None


def test_of_two_spans_over_one_day_an_end_gives_the_status_and_else_the_latest_started():
    """A write refuses two that overlap; should two be stored, the status and its span are still one answer."""
    later = _span(date(2027, 4, 10), id="brk-3")
    for spans in ((OPEN, END, later), (later, END, OPEN)):
        assert status_span(spans, date(2027, 4, 12)) == END
        assert status_span([s for s in spans if s is not END], date(2027, 4, 12)) == later


def test_the_kernel_kinds_come_by_default_beside_the_types_own():
    assert {"ordinary", "illness_or_loss", "toy:travel"} <= set(KINDS)
    assert KINDS["ordinary"].open_note and KINDS["ordinary"].practice is Practice.A_LITTLE
    assert KINDS["illness_or_loss"].practice is Practice.NONE and not KINDS["illness_or_loss"].open_note


GOOD = {"start": "2027-03-10", "resumes_on": "2027-03-15", "break_kind": "ordinary", "practice": "none",
        "contact": "may_write"}


def test_a_span_is_parsed_from_its_typed_fields():
    span = parse_span("brk-3", GOOD, KINDS)
    assert span == PauseSpan(id="brk-3", start=date(2027, 3, 10), break_kind="ordinary", practice=Practice.NONE,
                             contact=Contact.MAY_WRITE, resumes_on=date(2027, 3, 15))


@pytest.mark.parametrize("change, problem", [
    ({"break_kind": None}, "a span needs break_kind"),
    ({"practice": None}, "a span needs break_kind"),
    ({"contact": "sometimes"}, "a span needs break_kind"),
    ({"break_kind": "holiday"}, "unregistered break kind 'holiday'"),
    ({"break_kind": "toy:travel", "practice": "a_little"}, "keeps practice none"),
    ({"break_kind": "illness_or_loss", "practice": "a_little"}, "keeps practice none"),
    ({"resumes_on": "2027-03-10"}, "ends after its start"),
])
def test_a_span_is_refused_with_the_form_or_its_reason(change, problem):
    fields = {**GOOD, **change}
    fields = {k: v for k, v in fields.items() if v is not None}
    assert problem in parse_span("brk-3", fields, KINDS)


def test_an_overlapping_span_names_the_other():
    later = _span(date(2027, 3, 14), id="brk-4")
    assert overlap(later, (DATED,)) == "brk-1"
    assert overlap(_span(date(2027, 3, 15), id="brk-4"), (DATED,)) is None
    assert overlap(_span(date(2027, 3, 1), resumes_on=date(2027, 3, 11), id="brk-4"), (OPEN,)) == "brk-1"
