"""The pause tool's pure part (decisions/lelik_voice_modes.md § The pause before he answers)."""
import pytest

from src.domain.voice_call_pace import PaceOutcome
from src.domain.voice_pause import PAUSE_MS, WaitingPause, added_s, pause_of
from src.domain.voice_pause_tool import (
    CHANGE, PauseWish, parse_pause_wish, pause_step, pause_tool_answer, pause_tool_declaration,
)

USUAL, LONG, VERY_LONG = WaitingPause


def test_the_waits():
    assert PAUSE_MS == {USUAL: 800, LONG: 1500, VERY_LONG: 2500}
    assert [added_s(pause) for pause in WaitingPause] == [0.0, 0.7, 1.7]


@pytest.mark.parametrize("pause, wish, after", [
    (USUAL, PauseWish.LONGER, LONG), (LONG, PauseWish.LONGER, VERY_LONG), (VERY_LONG, PauseWish.LONGER, VERY_LONG),
    (USUAL, PauseWish.MUCH_LONGER, VERY_LONG),
    (VERY_LONG, PauseWish.SHORTER, LONG), (LONG, PauseWish.SHORTER, USUAL), (USUAL, PauseWish.SHORTER, USUAL),
    (VERY_LONG, PauseWish.USUAL, USUAL),
])
def test_where_a_wish_leads(pause, wish, after):
    assert pause_step(pause, wish) is after


@pytest.mark.parametrize("arguments, wish", [('{"change": "longer"}', PauseWish.LONGER), ('{"change": "slower"}', None),
                                             ("{}", None), ("[]", None), ("not json", None), (None, None)])
def test_what_a_call_may_carry(arguments, wish):
    assert parse_pause_wish(arguments) is wish


def test_the_declaration_offers_every_wish_and_only_them():
    assert pause_tool_declaration()["parameters"]["properties"][CHANGE]["enum"] == [wish.value for wish in PauseWish]


@pytest.mark.parametrize("wish", list(PauseWish))
def test_only_a_confirmed_change_is_told_as_done(wish):
    told = {outcome: pause_tool_answer(wish, outcome) for outcome in PaceOutcome}
    assert all(text.startswith("Tool note: ") for text in told.values())
    assert [outcome for outcome, text in told.items() if text.startswith("Tool note: done")] == [PaceOutcome.NOW]


def test_a_name_this_revision_does_not_know_is_no_pause():
    assert pause_of("endless") is None and pause_of(None) is None and pause_of("long") is LONG
