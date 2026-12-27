"""What a fold leaves to the reading after it, what the reader is told of a lesson's messages
(`LearningFold`; COACHING_PLATFORM_RFC §5.7). Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.agents.coaching_talk_reader_agent import talk_message
from src.domain.coaching.api import TalkReading
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching_types.learning.fold_gaps import Shelf
from src.services.coaching_types.learning.fold_writes import READER_NOTE, LearningFold
from tests.support.coaching_store_kit import at
from tests.support.fold_talk_kit import evidence, talk
from tests.support.learning_kit import DAY, facts, lesson
from tests.unit.coaching_types.learning.test_lesson_read_list_and_dates import LANGUAGE, THINGS, _label, _level

FOUR_ON = (DAY + timedelta(days=4)).isoformat()


def _sitting(first, last, line="u1:l1"):
    held = lesson(DAY, line)
    return replace(held, envelope=replace(held.envelope, id=f"s-{first}", turn=TurnRef(f"t-{first}", 0, first, 1)), closed_turn=f"t-{last}")


def _miss(id_, turn, verdict="wrong", minute=40):
    e = evidence(f"ev-{id_}-{turn}", "verdict", f"toy {turn}", turn, item=id_, verdict=verdict, skill="writing")
    return replace(e, envelope=replace(e.envelope, at=at(DAY, minute)))


def _talk(sittings, *answers, turns=4):
    of = talk(*((f"toy {n}", "Good.") for n in range(1, turns + 1)))
    on = {n: tuple(e for e in answers if e.source.turn_ids == (f"t-{n}",)) for n in range(1, turns + 1)}
    return replace(of, evidence=answers, on_record=on, facts=replace(
        facts(LANGUAGE, _level("A2"), sittings=tuple(sittings)), standing=of.facts.standing))


def _half(*labels, on=True):
    async def shelf(programme):
        return Shelf(tuple(labels))

    async def nothing(*args):
        return ()
    return LearningFold(nothing, nothing, THINGS, shelf=shelf, lessons_read=on)


async def _named(half, of):
    return [gap.id for gap in await half.gaps(of)]


LESSON = _sitting(2, 3)


@pytest.mark.parametrize("labels", [(_label("G2", "known_paper"),), ()])
@pytest.mark.parametrize("turn, named", [(1, True), (2, False), (3, False), (4, True)])
async def test_a_miss_is_left_to_the_reading_when_it_stands_on_a_turn_of_the_lesson(labels, turn, named):
    of = _talk([LESSON], _miss("G2", turn))
    assert await _named(_half(*labels), of) == (["G2:writing"] if named else [])
    assert await _named(_half(*labels, on=False), of) == (["G2:writing"] if labels else [])            # as ever


async def test_a_known_form_the_list_has_not_is_named_and_one_missed_long_ago_with_no_label_is_not():
    old = replace(_miss("G0", 1), envelope=replace(_miss("G0", 1).envelope, on=DAY - timedelta(days=30)))
    assert await _named(_half(), _talk([LESSON], old)) == []
    assert await _named(_half(_label("G0", "known_paper")), _talk([LESSON], _miss("G0", 1))) == ["G0:writing"]


async def _note(*sittings, on=True):
    half, numbers = _half(on=on), frozenset({1, 2, 3, 4})
    [request] = await half.requests(_talk(sittings), TalkReading(tuple(sittings), numbers))
    return request.given.get(READER_NOTE, "")


async def test_the_reader_is_told_which_messages_are_of_a_lesson_and_what_they_do_not_prove():
    said = await _note(_sitting(1, 4))
    assert "messages 1 to 4 were written in a lesson" in said and "no evidence for `right`" in said and "still a mistake" in said
    assert "messages 3 to 4 were" in await _note(_sitting(1, 2, "trial"), _sitting(3, 4))
    assert await _note(_sitting(1, 4, "trial")) == ""
    text = talk_message("u", "a", "toy", None, "Toy", ("- G1",), "toy talk", note=said).payload["text"]
    assert text.index("# The bricks") < text.index(said) < text.index("# The talk")
    assert "lesson" not in talk_message("u", "a", "toy", None, "Toy", ("- G1",), "toy talk").payload["text"]
