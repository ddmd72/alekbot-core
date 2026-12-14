"""Owner-local wall-clock text (src/domain/clock_text.py): `HH:MM` times, lists of one to four, and `HH:MM-HH:MM` ranges."""
from datetime import time

import pytest

from src.domain.clock_text import format_hhmm, is_time_list, parse_hhmm, parse_time_range


@pytest.mark.parametrize("text, expected", [
    ("08:30", time(8, 30)), ("00:00", time(0, 0)), ("23:59", time(23, 59)), ("20:00", time(20, 0)),
])
def test_a_time_round_trips_through_its_text(text, expected):
    assert parse_hhmm(text) == expected
    assert format_hhmm(expected) == text


@pytest.mark.parametrize("text", ["8:30", "24:00", "08:60", "08:30 ", " 08:30", "0830", "08:3", "08:30:00", "", "ab:cd", 830, None])
def test_anything_but_two_digit_hours_and_minutes_is_no_time(text):
    assert parse_hhmm(text) is None


@pytest.mark.parametrize("value", [["08:30"], ["08:30", "20:00"], ["08:30", "12:00", "16:00", "20:00"]])
def test_one_to_four_distinct_times_are_a_time_list(value):
    assert is_time_list(value) is True


@pytest.mark.parametrize("value", [
    [], ["08:30", "08:30"], ["08:30", "12:00", "16:00", "20:00", "22:00"], ["8:30"], ["08:30", 2000], "08:30",
    ("08:30",), None,
])
def test_an_empty_long_repeating_malformed_or_non_list_value_is_no_time_list(value):
    assert is_time_list(value) is False


@pytest.mark.parametrize("text, expected", [
    ("23:00-08:00", (time(23, 0), time(8, 0))),        # crosses midnight
    ("09:00-17:30", (time(9, 0), time(17, 30))),
    ("00:00-00:00", (time(0, 0), time(0, 0))),         # start == end: no range at all, still valid
])
def test_a_range_parses_into_its_two_times(text, expected):
    assert parse_time_range(text) == expected


@pytest.mark.parametrize("text", ["23:00", "23:00-", "-08:00", "23:00 - 08:00", "23:00-25:00", "23:00-08:00 ", "", 2300, None])
def test_a_range_needs_two_valid_times_around_one_dash(text):
    assert parse_time_range(text) is None
