"""`round_day`: the learner's day when the window of the profile has started (`domain/learning_clock_round.py`)."""
from datetime import date, datetime, timezone

from src.domain.learning_clock_round import round_day


def _utc(hour: int, minute: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def test_before_the_window_there_is_no_round():
    assert round_day(_utc(7, 59), "UTC", "08:00") is None


def test_the_window_start_minute_opens_the_round_for_that_day():
    assert round_day(_utc(8, 0), "UTC", "08:00") == date(2026, 12, 10)
    assert round_day(_utc(23, 30), "UTC", "08:00") == date(2026, 12, 10)


def test_the_learners_day_is_the_local_day():
    # 23:30 UTC is already the next morning in Tokyo; 14:30 UTC is 06:30 in Los Angeles (UTC-8 in December)
    assert round_day(_utc(23, 30), "Asia/Tokyo", "08:00") == date(2026, 12, 11)
    assert round_day(_utc(14, 30), "America/Los_Angeles", "06:30") == date(2026, 12, 10)
    assert round_day(_utc(14, 30), "America/Los_Angeles", "06:31") is None


def test_an_unknown_timezone_counts_as_utc():
    assert round_day(_utc(9), "Not/AZone", "08:00") == date(2026, 12, 10)


def test_a_window_that_is_no_time_gives_no_round():
    assert round_day(_utc(9), "UTC", "") is None
    assert round_day(_utc(9), "UTC", "8am") is None
    assert round_day(_utc(9), "UTC", "25:00") is None
