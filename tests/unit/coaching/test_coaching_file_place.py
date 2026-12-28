"""Code's own write of a file's words by their place (COACHING_PLATFORM_RFC §5.3.1 "Quotes"): the words may stand twice, and
what is stored is still a span of the file. Nobody else's argument of that name is looked at. Every value is a marker."""
from dataclasses import replace

import pytest

from src.domain.coaching.quote import EMPTY_QUOTE, NO_PLACE, TWO_FILE_MATCHES, QuoteSpan, quote_at
from tests.unit.coaching.test_coaching_file_quotes import FILE, world  # noqa: F401  (a fixture)
from tests.unit.coaching.write_world import item

TWICE = "No entiendo\nToy line two\nNo entiendo"
SECOND = TWICE.rindex("No")


def _swing(reps=1, **args):
    return item("observe", kind="toy:swing", fields={"side": "left", "reps": reps}, **args)


def _run(world, actor="code", text=TWICE):  # noqa: F811
    return replace(world.run("call-1", text=""), file_id=FILE, file_text=text, actor=actor)


def test_the_place_gives_the_words_that_stand_there_as_they_are_read():
    assert quote_at(TWICE, SECOND, len(TWICE)) == QuoteSpan(SECOND, len(TWICE), "No entiendo")
    assert quote_at("a _toy_ b", 2, 7) == QuoteSpan(2, 7, "toy")
    assert quote_at("¿?", 0, 2) == QuoteSpan(0, 2, "¿?")            # no word in it, and still what was said


@pytest.mark.parametrize("place", [(-1, 3), (3, 3), (5, 2), (0, len(TWICE) + 1), (11, 12)])
def test_a_place_that_is_none_or_holds_nothing_is_refused(place):
    assert quote_at(TWICE, *place) == NO_PLACE


async def test_code_writes_both_of_two_equal_lines_each_with_its_own_place(world):  # noqa: F811
    for reps, start in ((1, 0), (2, SECOND)):
        done = await world.write("intake", _swing(reps, span=[start, start + 11]), run=_run(world))
        assert not done.failed, done.text
    kept = world.raw("coaching_evidence").values()
    assert [(e["answer_text"], e["source"]["span"]) for e in kept] == [("No entiendo", [0, 11]), ("No entiendo", [SECOND, SECOND + 11])]
    again = await world.write("intake", _swing(2, span=[SECOND, SECOND + 11]), run=_run(world))
    assert not again.failed and len(world.raw("coaching_evidence")) == 2


@pytest.mark.parametrize("actor", ["coach_turn", "fold"])
async def test_of_anyone_else_the_place_is_not_looked_at(world, actor):  # noqa: F811
    run = _run(world, actor)
    assert TWO_FILE_MATCHES in (await world.write("intake", _swing(quote="No entiendo", span=[0, 11]), run=run)).text
    assert (await world.write("intake", _swing(span=[0, 11]), run=run)).failed
    assert world.raw("coaching_evidence") == {}


async def test_a_place_that_is_no_pair_of_numbers_leaves_code_to_quote_as_before(world):  # noqa: F811
    for span in ([0], ["0", "11"], [True, 11], "0-11"):
        assert EMPTY_QUOTE in (await world.write("intake", _swing(quote="...", span=span), run=_run(world))).text
    assert NO_PLACE in (await world.write("intake", _swing(span=[0, 900]), run=_run(world))).text
