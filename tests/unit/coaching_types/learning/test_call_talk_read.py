"""A sent call as the talk its bricks are read from (`call_talk_read.py`, COACHING_PLATFORM_RFC §5.6.2). Every value is a marker."""
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching_types.learning.call_brick_texts import call_brick_instruction
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.call_talk_read import EarlierCall, answers_in, call_talk, place_of, read_for_bricks, request_text
from src.domain.coaching_types.learning.kept_call import CallTask, learner_lines, with_task
from tests.support.fold_talk_kit import evidence, talk

AT, ON, PATH = datetime(2027, 3, 8, 18, 0, tzinfo=timezone.utc), date(2027, 3, 8), "calls/toy.md"
TALK = (("", "Toy opening."), ("Uno dos.", "Toy reply."), ("Tres. Uno dos. Tres.", ""), ("Uno dos.", "Toy end."))


def _text(talk_=TALK, task=CallTask("Toy task", None, Measure.INTAKE)):
    return with_task(render_call_text_file("Toy", AT, 60, "", [CallTextEntry(*said) for said in talk_]), task)


@pytest.mark.parametrize("text, read", [
    (_text(), True), (_text(TALK[:1]), False), (_text(task=None), False), (_text(task=CallTask("Toy", None)), False),
    (_text(task=CallTask("Toy", None, Measure.CHECK)), False), ("", False)])
def test_only_an_assessments_call_the_learner_answered_in_is_read(text, read):
    assert read_for_bricks(text) is read


def test_the_chat_of_the_day_stands_before_the_call_and_each_answer_has_its_own_records():
    def held(id_, span, kind="verdict", file=PATH):
        e = evidence(id_, kind, "toy", item="T1")
        return replace(e, source=replace(e.source, kind="file_quote", file=file, turn_ids=(), span=span))
    day = replace(talk(("toy noon", "Toy one."), ("toy later", "Toy two.")), evidence=(
        held("ev-1", (0, 3)), held("ev-2", (9, 13), "error"), held("ev-3", (0, 3), file="calls/other.md"), held("ev-4", (0, 3), "sample")))
    of = call_talk(day, PATH, _text(), ON, AT)
    assert [(t.number, t.words, t.answer) for t in of.turns] == [
        (-2, "toy noon", "Toy one."), (-1, "toy later", "Toy two."), (0, "", "Toy opening."),
        *((n, words, answer) for n, (words, answer) in enumerate(TALK[1:], start=1))]
    assert set(of.days.values()) == {ON} and answers_in(_text()) == {1, 2, 3}
    assert {n: [e.envelope.id for e in es] for n, es in of.on_record.items()} == {1: ["ev-1"], 2: ["ev-2"]}


def test_a_quote_has_its_place_in_the_learners_lines_or_none():
    text = _text()
    start, end, words = place_of(text, 3, "uno  dos")
    assert learner_lines(text)[start:end] == words == "Uno dos." and start > 20
    assert [place_of(text, *of) for of in ((2, "Tres"), (1, "Tres"), (9, "Uno"))] == [None] * 3        # twice there, not there, no answer


def test_the_reader_is_given_the_chat_only_when_there_was_one():
    said = request_text("Spanish", "toy list", call_talk(talk(("toy noon", "Toy one.")), PATH, _text(), ON, AT), _text())
    assert said.startswith("The language: Spanish\n\n# The bricks\ntoy list\n\n# The chat of that day, before the call\nlearner: toy noon\n\n"
                           "coach: Toy one.\n\n# The call\nTUTOR: Toy opening.\nLEARNER 1: Uno dos.")
    said = request_text("", "toy list", call_talk(talk(), PATH, _text(), ON, AT), _text())
    assert "The chat" not in said and said.startswith("The language: not named")


def test_the_instruction_names_the_language_and_every_field_of_the_answer():
    text = call_brick_instruction("Spanish\n")
    assert text.startswith("A learner of Spanish has") and "{" in text and "{language}" not in text
    assert all(f"`{name}`" in text for name in ("id", "mark", "covers", "missing", "quotes", "m", "text", "shows", "copied"))


def test_an_earlier_call_of_that_day_stands_among_the_turns_before_it_by_its_beginning():
    first = EarlierCall("calls/first.md", _text((("", "Toy dialled."), ("Toy cut", "Toy off."))), datetime(2027, 3, 8, 17, 30, tzinfo=timezone.utc))
    of = call_talk(talk(("toy noon", "Toy one.")), PATH, _text(), ON, AT, (first,))
    assert [(t.number, t.words, t.answer) for t in of.turns if t.number < 0] == [
        (-3, "toy noon", "Toy one."), (-2, "", "Toy dialled."), (-1, "Toy cut", "Toy off.")]
    said = request_text("Spanish", "toy list", of, _text())
    assert ("# The chat of that day, before the call\nlearner: toy noon\n\ncoach: Toy one.\n\n# What was said in an earlier call of that day\n"
            "Lelik: Toy dialled.\nlearner: Toy cut\nLelik: Toy off.\n\n# The call\n") in said
