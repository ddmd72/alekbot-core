"""`domain/coaching_types/learning/lesson_call`: the kept lesson call's payload (built, capped, read back strictly), its
lines for the Cabinet
card, its span and its type's policy (decisions/lesson_calls_in_owner_inbox.md)."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.coaching_types.learning.lesson_call import (
    LESSON_CALL_KEEP, LESSON_CALL_POLICY, MAX_LESSON_CALL_BYTES, LessonCall, LessonCallTooLarge, call_span,
    joined_payload, lesson_call_payload, payload_hash, with_title,
)
from src.domain.owner_inbox_cabinet_view import InboxCardLine, Speaker
from src.domain.owner_inbox_policy import InboxSchedule, Provenance
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from src.domain.voice_call_pace import CallPace, PaceChange, PaceOutcome, PaceWish
from src.domain.voice_mode import VoiceMode
from src.domain.voice_pace import VoicePace
from src.domain.voice_text_view import TextMark, mark_line

UTC = timezone.utc
START = datetime(2026, 12, 9, 9, 50, tzinfo=UTC)
OPENING = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),))
TURNS = [
    {"request_text": "", "response_text": "Hallo Alex!", "started_at": START.isoformat(),
     "ended_at": (START + timedelta(seconds=4)).isoformat(), "finish_reason": "completed"},
    {"request_text": "Guten Morgen", "response_text": "Sehr gut, und das Haus?",
     "started_at": (START + timedelta(seconds=9)).isoformat(),
     "ended_at": (START + timedelta(minutes=6)).isoformat(), "finish_reason": "interrupted"},
]


def test_the_payload_is_the_reported_call_and_reads_back_as_the_project_request():
    started, duration = call_span(TURNS, START + timedelta(hours=1))
    payload = lesson_call_payload(TURNS, OPENING, started, duration)

    call = LessonCall.from_payload(payload)

    assert (call.started, call.duration_s, call.opening, call.title) == (START, 360.0, OPENING, None)
    request = call.request()
    assert (request.target, request.mode, request.opening, request.started) == ("project", VoiceMode.TUTOR, OPENING, START)
    assert [(e.source, e.text, e.interrupted) for e in request.entries] == [
        ("", "Hallo Alex!", False), ("Guten Morgen", "Sehr gut, und das Haus?", True)]


def test_the_cards_lines_say_who_spoke_in_order_and_leave_out_an_empty_side():
    call = LessonCall.from_payload(lesson_call_payload(TURNS, OPENING, START, 360.0))

    assert call.lines() == (InboxCardLine(Speaker.LELIK, "Hallo Alex!"), InboxCardLine(Speaker.OWNER, "Guten Morgen"),
                            InboxCardLine(Speaker.LELIK, "Sehr gut, und das Haus?"))


def test_a_missing_turn_time_counts_from_the_reports_arrival():
    arrived = START + timedelta(minutes=7)

    assert call_span([{"request_text": "Hallo", "response_text": "Hallo!"}], arrived) == (arrived, 0.0)
    assert call_span([], arrived) == (arrived, 0.0)


def test_a_call_above_the_cap_is_refused_and_one_at_it_is_kept():
    line = "x" * 1000
    many = [{"request_text": line, "response_text": line}] * (MAX_LESSON_CALL_BYTES // 2000 + 1)

    with pytest.raises(LessonCallTooLarge):
        lesson_call_payload(many, OPENING, START, 1.0)
    assert lesson_call_payload(many[:10], OPENING, START, 1.0)["turns"] == many[:10]


def test_a_malformed_report_is_refused():
    with pytest.raises(ValueError):
        lesson_call_payload([{"request_text": 1, "response_text": ""}], OPENING, START, 1.0)


@pytest.mark.parametrize("change", [
    {"turns": "not a list"}, {"turns": [1]}, {"opening": None}, {"opening": {"slug": ""}}, {"started": "noon"},
    {"duration_s": -1}, {"duration_s": True}, {"turns": [{"request_text": 1, "response_text": ""}]},
])
def test_a_stored_call_of_another_shape_is_refused_whole(change):
    payload = {**lesson_call_payload(TURNS, OPENING, START, 360.0), **change}

    with pytest.raises(ValueError):
        LessonCall.from_payload(payload)


def test_the_title_rides_the_payload_and_never_its_hash():
    payload = lesson_call_payload(TURNS, OPENING, START, 360.0)
    titled = with_title(payload, "  Greetings in the morning ")

    assert LessonCall.from_payload(titled).title == "Greetings in the morning"
    assert payload_hash(titled) == payload_hash(payload) and "title" not in with_title(titled, "  ")
    assert payload_hash(lesson_call_payload(TURNS[:1], OPENING, START, 360.0)) != payload_hash(payload)


def test_the_type_is_the_owners_own_words_handed_only_on_his_press_kept_a_week_and_a_day_after_its_send():
    inv = LESSON_CALL_POLICY.invariants

    assert (inv.provenance, inv.wakes_bot, inv.press_only) == (Provenance.OWNER_DEVICE, False, True)
    assert inv.pending_keep == LESSON_CALL_KEEP == timedelta(days=7) and inv.purge_after_final == timedelta(days=1)
    assert LESSON_CALL_POLICY.settings.schedule is InboxSchedule.ON_DEMAND


def test_the_pace_lelik_spoke_at_is_kept_with_the_call_and_never_costs_it():
    pace = CallPace(VoicePace.SLOW, (PaceChange(START, PaceWish.FASTER, VoicePace.SLOW, VoicePace.UNHURRIED,
                                                PaceOutcome.NOW, True),))
    payload = lesson_call_payload(TURNS, OPENING, START, 360.0, pace)

    assert LessonCall.from_payload(payload).pace == pace
    assert LessonCall.from_payload({**payload, "pace": "another shape"}).pace is None
    assert "pace" not in lesson_call_payload(TURNS, OPENING, START, 360.0)


@pytest.mark.parametrize("wish", list(PaceWish))
def test_what_the_relay_reported_of_the_pace_is_told_to_the_coach_in_words(wish):
    """Every wish the pace tool takes has words of its own (`call_pace.pace_told`)."""
    opening = LessonOpening(OPENING.slug, OPENING.words, pace=VoicePace.SLOW)
    pace = CallPace(VoicePace.SLOW, (PaceChange(START + timedelta(minutes=2), wish, VoicePace.SLOW, VoicePace.UNHURRIED,
                                                PaceOutcome.NOT_POSSIBLE, True),))
    call = LessonCall.from_payload(lesson_call_payload(TURNS, opening, START, 360.0, pace))

    told = call.request().opening.told

    assert told.asked_for is VoicePace.UNHURRIED and "another pace" not in told.words


def test_the_marks_of_the_calls_text_are_kept_with_it_and_stand_in_the_file_and_not_on_the_card():
    marks = (TextMark(1, False, True),)
    payload = lesson_call_payload(TURNS, OPENING, START, 360.0, text_marks=marks)
    call = LessonCall.from_payload(payload)
    assert call.text_marks == marks and [e.above for e in call.request().entries] == [(), (mark_line(marks[0]),)]
    assert call.lines() == LessonCall.from_payload(lesson_call_payload(TURNS, OPENING, START, 360.0)).lines()
    assert LessonCall.from_payload({**payload, "text_view": "another shape"}).text_marks == ()
    assert "text_view" not in lesson_call_payload(TURNS, OPENING, START, 360.0)


def test_a_call_gone_on_with_keeps_the_marks_of_both_halves_at_their_turns():
    first = lesson_call_payload(TURNS, OPENING, START, 360.0, text_marks=(TextMark(1, False, True),))
    joined = joined_payload(first, "s2", TURNS, START + timedelta(minutes=7), 60.0, text_marks=(TextMark(0, True, True),))
    assert LessonCall.from_payload(joined).text_marks == (
        TextMark(1, False, True), TextMark(2, False, False), TextMark(2, True, True))
