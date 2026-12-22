"""The client day (`src/domain/coaching/client_day.py`, COACHING_PLATFORM_RFC §5.4.1): the local day cut at the
cutoff hour, across DST transitions (`tests/support/clock_instants.py`)."""
from datetime import date, datetime, time, timezone

import pytest

from src.domain.coaching.client_day import client_day, window_start
from tests.support.clock_instants import BERLIN, HELSINKI, NEW_YORK, transition


@pytest.mark.parametrize("utc_hour, minute, expected", [
    (0, 30, date(2027, 3, 7)),    # 01:30 Berlin: the day before
    (2, 59, date(2027, 3, 7)),    # 03:59
    (3, 0, date(2027, 3, 8)),     # 04:00: the day starts
    (22, 59, date(2027, 3, 8)),   # 23:59
])
def test_an_instant_before_the_cutoff_belongs_to_the_day_before(utc_hour, minute, expected):
    instant = datetime(2027, 3, 8, utc_hour, minute, tzinfo=timezone.utc)
    assert client_day(instant, BERLIN, 4) == expected


@pytest.mark.parametrize("zone, kind, label, expected", [
    (HELSINKI, "spring", "T-1m", date(2026, 3, 28)),   # 02:59 local, the hour before the skip
    (HELSINKI, "spring", "T", date(2026, 3, 29)),      # 04:00 local, right after it: the cutoff itself
    (BERLIN, "spring", "T+1m", date(2026, 3, 28)),     # 03:01 local
    (HELSINKI, "fall", "T-1m", date(2026, 10, 24)),    # 03:59 summer time
    (HELSINKI, "fall", "T+30m", date(2026, 10, 24)),   # 03:30 the second time
    (NEW_YORK, "fall", "T", date(2026, 10, 31)),       # 01:00 the second time
])
def test_the_cutoff_holds_across_dst(zone, kind, label, expected):
    assert client_day(transition(zone, kind, label).utc, zone, 4) == expected


def test_another_cutoff_moves_the_boundary():
    instant = datetime(2027, 3, 8, 0, 30, tzinfo=timezone.utc)   # 01:30 Berlin
    assert client_day(instant, BERLIN, 0) == date(2027, 3, 8)
    assert client_day(instant, BERLIN, 2) == date(2027, 3, 7)


@pytest.mark.parametrize("instant, zone, cutoff", [
    (datetime(2027, 3, 8, 12), BERLIN, 4),
    (datetime(2027, 3, 8, 12, tzinfo=timezone.utc), "Nowhere/Town", 4),
    (datetime(2027, 3, 8, 12, tzinfo=timezone.utc), BERLIN, 24),
])
def test_a_day_is_never_guessed(instant, zone, cutoff):
    with pytest.raises(ValueError):
        client_day(instant, zone, cutoff)


def test_the_window_starts_on_the_client_day_and_a_window_before_the_cut_on_the_next_date():
    assert window_start(date(2027, 3, 8), time(7, 30), BERLIN, 4) == datetime(2027, 3, 8, 6, 30, tzinfo=timezone.utc)
    # 02:00 belongs to the client day before it: the window of 8 March is in the night of 8 to 9 March
    assert window_start(date(2027, 3, 8), time(2, 0), BERLIN, 4) == datetime(2027, 3, 9, 1, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="cutoff"):
        window_start(date(2027, 3, 8), time(7, 30), BERLIN, 24)
