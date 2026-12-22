"""The silence ladder (`src/domain/coaching/ladder.py`, COACHING_PLATFORM_RFC §5.4.5, ruling 9), with the PoC's
timing until the owner rules on the RFC's two readings: it replaces Learning's PoC ladder (`learning_silence`,
deleted), whose cases are the first three tests here."""
from datetime import date, timedelta

import pytest

from src.domain.coaching.breaks import PauseSpan
from src.domain.coaching.ladder import LadderStep, Silence, ladder_step, silence
from src.domain.coaching.names import Contact, Practice

START = date(2027, 3, 1)
LAST = date(2027, 3, 8)
LADDER = (2, 7)


@pytest.mark.parametrize("days, expected", [
    (0, LadderStep.FULL), (1, LadderStep.FULL), (2, LadderStep.FULL),     # D - L = 2: one full silent day
    (3, LadderStep.SMALLER), (6, LadderStep.SMALLER),                   # two full silent days and more
])
def test_the_message_is_smaller_after_two_full_silent_days(days, expected):
    assert ladder_step(silence(LAST + timedelta(days=days), (LAST,), (), START), LADDER) is expected


@pytest.mark.parametrize("days, expected", [(6, LadderStep.SMALLER), (7, LadderStep.COMEBACK),
                                            (8, LadderStep.QUIET), (30, LadderStep.QUIET)])
def test_the_comeback_line_is_the_exact_day_and_nothing_follows_it(days, expected):
    assert ladder_step(silence(LAST + timedelta(days=days), (LAST,), (), START), LADDER) is expected


def test_contact_after_the_day_does_not_count_and_contact_on_it_is_no_silence():
    assert silence(LAST, (LAST, LAST + timedelta(days=2)), (), START) == Silence(0)
    assert ladder_step(silence(LAST, (LAST,), (), START), LADDER) is LadderStep.FULL
    # A later contact never shortens the count of an earlier day (review: the case above passes unfiltered too).
    assert silence(LAST + timedelta(days=3), (LAST, LAST + timedelta(days=5)), (), START) == Silence(3)


def test_with_no_contact_yet_there_is_no_ladder():
    # As the PoC: no known activity runs no ladder (open question for the owner; §5.4.5 is silent).
    assert silence(START + timedelta(days=9), (), (), START) is None
    assert ladder_step(silence(START + timedelta(days=9), (), (), START), LADDER) is LadderStep.FULL
    assert silence(START + timedelta(days=9), (START - timedelta(days=1),), (), START) is None   # before the start


def test_after_a_dated_pause_the_ladder_restarts_from_the_welcome_day_zero():
    welcome = date(2027, 3, 20)
    span = PauseSpan(id="brk-1", start=date(2027, 3, 9), break_kind="ordinary", practice=Practice.NONE,
                     contact=Contact.UNSAID, resumes_on=welcome)
    assert silence(welcome, (LAST,), (span,), START) == Silence(0, since_welcome=True)
    steps = [ladder_step(silence(welcome + timedelta(days=d), (LAST,), (span,), START), LADDER) for d in range(9)]
    assert steps == [LadderStep.FULL, LadderStep.FULL] + [LadderStep.SMALLER] * 5 + [LadderStep.COMEBACK,
                                                                                      LadderStep.QUIET]
    assert silence(date(2027, 3, 15), (LAST,), (span,), START) == Silence(7)   # a span not yet ended: no welcome
    assert silence(welcome, (welcome,), (span,), START) == Silence(0)          # they wrote on it: an active day
