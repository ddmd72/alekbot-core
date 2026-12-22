"""The silence ladder (`src/domain/coaching/ladder.py`, COACHING_PLATFORM_RFC §5.4.5, ruling 9)."""
from datetime import date, timedelta

import pytest

from src.domain.coaching.breaks import PauseSpan
from src.domain.coaching.ladder import LadderStep, ladder_step, silence
from src.domain.coaching.names import Contact, Practice

START = date(2027, 3, 1)
LAST = date(2027, 3, 8)


@pytest.mark.parametrize("days, expected", [
    (0, LadderStep.FULL), (1, LadderStep.FULL), (2, LadderStep.SMALLER), (6, LadderStep.SMALLER),
    (7, LadderStep.COMEBACK), (8, LadderStep.QUIET), (40, LadderStep.QUIET),
])
def test_the_ladder_steps_on_the_switch_days(days, expected):
    assert ladder_step(days, (2, 7)) is expected


def test_silence_counts_days_since_the_last_inbound_contact():
    assert silence(LAST + timedelta(days=3), (START, LAST), (), START) == 3
    assert silence(LAST, (LAST,), (), START) == 0
    assert silence(START + timedelta(days=5), (), (), START) == 5     # no contact yet: from the programme's start


def test_a_pause_is_never_silence_and_the_welcome_is_day_zero():
    welcome = date(2027, 3, 20)
    span = PauseSpan(id="brk-1", start=date(2027, 3, 9), break_kind="ordinary", practice=Practice.NONE,
                     contact=Contact.UNSAID, resumes_on=welcome)
    assert silence(welcome, (LAST,), (span,), START) == 0
    assert ladder_step(silence(welcome + timedelta(days=2), (LAST,), (span,), START), (2, 7)) is LadderStep.SMALLER
    assert ladder_step(silence(welcome + timedelta(days=7), (LAST,), (span,), START), (2, 7)) is LadderStep.COMEBACK
    assert silence(date(2027, 3, 15), (LAST,), (span,), START) == 7   # a span not yet ended does not count
