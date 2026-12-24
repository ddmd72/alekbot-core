"""The pace tool's pure part (decisions/lelik_voice_modes.md § The speed of his voice): where a wish leads, what a call's
arguments may be, what Lelik is told, and the call's record."""
from datetime import datetime, timezone

import pytest

from src.domain.voice_call_pace import CallPace, PaceChange, PaceOutcome, PaceWish
from src.domain.voice_pace import VoicePace
from src.domain.voice_pace_tool import CHANGE, pace_tool_answer, pace_tool_declaration, parse_pace_wish, step

VERY_SLOW, SLOW, UNHURRIED, NATURAL, QUICK = VoicePace
AT = datetime(2031, 5, 6, 18, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize("pace, wish, after", [
    (NATURAL, PaceWish.SLOWER, UNHURRIED), (UNHURRIED, PaceWish.SLOWER, SLOW), (SLOW, PaceWish.SLOWER, VERY_SLOW),
    (VERY_SLOW, PaceWish.SLOWER, VERY_SLOW),
    (NATURAL, PaceWish.MUCH_SLOWER, VERY_SLOW), (QUICK, PaceWish.MUCH_SLOWER, VERY_SLOW),
    (VERY_SLOW, PaceWish.FASTER, SLOW), (NATURAL, PaceWish.FASTER, QUICK), (QUICK, PaceWish.FASTER, QUICK),
    (VERY_SLOW, PaceWish.FULL_SPEED, NATURAL), (NATURAL, PaceWish.FULL_SPEED, NATURAL),
    (QUICK, PaceWish.FULL_SPEED, QUICK),    # a wish for full speed never slows the voice
    (VERY_SLOW, PaceWish.USUAL, NATURAL), (QUICK, PaceWish.USUAL, NATURAL),
])
def test_where_a_wish_leads(pace, wish, after):
    assert step(pace, wish) is after


def test_as_before_goes_back_to_the_pace_the_calls_block_named():
    assert step(NATURAL, PaceWish.USUAL, usual=VERY_SLOW) is VERY_SLOW
    assert step(VERY_SLOW, PaceWish.FULL_SPEED, usual=VERY_SLOW) is NATURAL


@pytest.mark.parametrize("arguments, wish", [
    ('{"change": "slower"}', PaceWish.SLOWER), ('{"change": "full_speed"}', PaceWish.FULL_SPEED),
    ('{"change": "slow"}', None), ('{}', None), ('[]', None), ("not json", None), (None, None),
])
def test_what_a_call_may_carry(arguments, wish):
    assert parse_pace_wish(arguments) is wish


def test_the_declaration_offers_every_wish_and_only_them():
    parameters = pace_tool_declaration()["parameters"]
    assert parameters["properties"][CHANGE]["enum"] == [wish.value for wish in PaceWish]
    assert parameters["required"] == [CHANGE]


@pytest.mark.parametrize("interpreting", [False, True])
@pytest.mark.parametrize("wish", list(PaceWish))
def test_only_a_confirmed_change_is_told_as_done(wish, interpreting):
    told = {outcome: pace_tool_answer(wish, SLOW, outcome, interpreting) for outcome in PaceOutcome}

    assert len(set(told.values())) == len(PaceOutcome)
    assert all(text.startswith("Tool note: ") for text in told.values())
    assert [outcome for outcome, text in told.items() if text.startswith("Tool note: done")] == [PaceOutcome.NOW]
    assert "ring you again" in told[PaceOutcome.NEXT_CALL] and "ring you again" not in told[PaceOutcome.NOT_POSSIBLE]


def test_the_record_comes_back_as_it_was_written():
    pace = CallPace(UNHURRIED, (
        PaceChange(AT, PaceWish.MUCH_SLOWER, UNHURRIED, VERY_SLOW, PaceOutcome.NOW, True),
        PaceChange(AT, PaceWish.SLOWER, VERY_SLOW, VERY_SLOW, PaceOutcome.AT_LIMIT, False)))

    assert CallPace.from_record(pace.to_record()) == pace
    assert pace.last is VERY_SLOW and CallPace(SLOW).last is SLOW


@pytest.mark.parametrize("raw", [None, "slow", {}, {"started": "slow"}, {"started": "warp", "changes": []},
                                 {"started": "slow", "changes": [{"wish": "slower"}]}])
def test_a_record_of_another_shape_is_no_record(raw):
    assert CallPace.from_record(raw) is None


def test_a_wish_kept_for_the_next_call_is_the_last_pace():
    """`last` is what the next call that goes by this one starts at: the pace asked for, met in this call or not."""
    kept = CallPace(NATURAL, (PaceChange(AT, PaceWish.SLOWER, NATURAL, UNHURRIED, PaceOutcome.NEXT_CALL, True),))
    assert kept.last is UNHURRIED
