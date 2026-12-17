"""When an open Learning lesson lapses (`domain/lesson_pause.py`, owner 2026-12-17): the owner's own cut since the
previous owner turn, or a pause of at least the idle fold's delay since that turn started; nothing known lapses
nothing."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.lesson_pause import LessonPause, lesson_lapsed

NOW = datetime(2026, 12, 17, 18, 0, tzinfo=timezone.utc)
DELAY = timedelta(seconds=7500)
PAUSE = LessonPause(previous_owner_turn_at=NOW - timedelta(hours=1), idle_delay=DELAY)


@pytest.mark.parametrize("pause, lapsed", [
    (PAUSE, False),
    (replace(PAUSE, previous_owner_turn_at=NOW - DELAY), True),                               # exactly the delay
    (replace(PAUSE, previous_owner_turn_at=NOW - DELAY + timedelta(seconds=1)), False),       # just below it
    (replace(PAUSE, restarted=True), True),                                                   # the owner's cut
    (replace(PAUSE, idle_delay=None, previous_owner_turn_at=NOW - timedelta(days=3)), False),  # delay not known
    (LessonPause(), False),                                                                   # nothing stored
    (LessonPause(restarted=True), True),
])
def test_the_lapse_rule(pause, lapsed):
    assert lesson_lapsed(pause, NOW) is lapsed


def test_a_naive_stored_mark_reads_as_utc():
    pause = LessonPause(previous_owner_turn_at=(NOW - DELAY).replace(tzinfo=None), idle_delay=DELAY)
    assert lesson_lapsed(pause, NOW) is True
    assert lesson_lapsed(replace(pause, previous_owner_turn_at=(NOW - DELAY / 2).replace(tzinfo=None)), NOW) is False
