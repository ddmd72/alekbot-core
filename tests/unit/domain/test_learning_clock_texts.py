"""The learning clock's lines (`domain/learning_clock_texts.py`), a contract with the model: the round line without a
next block is today's text byte for byte; the round's next step and the lesson offer name the block and its topic
quoted by `signal_value`; with no topic waiting, no waiting text is added; with topics waiting, they ride as quoted
counted facts with one proposal asked for."""
from src.domain.learning_clock_texts import (
    EVENT_HEADER,
    LESSON_OFFER_NO_MAP_LINE,
    LESSON_SKILL,
    lesson_offer_line,
    round_line,
)
from src.domain.learning_lesson_offer import WaitingTopic
from src.domain.learning_signal import signal_value

BLOCK = ("Asking for\n vitamin C", "At Farmácia Exemplo")
WAITING = (WaitingTopic("At Café Andorinha", 9, "Paying the bill"), WaitingTopic('At "Clínica" Ribeira', 7, "Booking"))


def test_the_round_line_without_a_next_block_is_unchanged():
    assert round_line(12) == ("Round of words: 12 due today. Load the lang-word-review skill with use_skill and run the "
                              "round by it; due_today gives the words.")


def test_the_rounds_next_step_names_the_block_quoted_and_says_not_to_start_it():
    line = round_line(4, BLOCK)
    assert line.startswith(round_line(4) + " ")
    assert f"the block {signal_value(BLOCK[0])} of the topic {signal_value(BLOCK[1])}" in line
    assert '"Asking for vitamin C"' in line and "do not start the lesson" in line and LESSON_SKILL in line
    assert "waiting" not in line
    assert round_line(4, BLOCK, ()) == line


def test_the_lesson_offer_names_the_block_quoted_asks_for_one_line_and_never_starts_the_lesson():
    line = lesson_offer_line(*BLOCK)
    assert line.startswith("Lesson offer:") and "Lesson offer" in EVENT_HEADER
    assert f"the block {signal_value(BLOCK[0])} of the topic {signal_value(BLOCK[1])}" in line
    assert "one line" in line and "do not start the lesson" in line and "no other lesson offer" in line
    assert "waiting topic" not in line and "left waiting" not in line
    assert lesson_offer_line(*BLOCK, ()) == line


def test_the_no_map_offer_invites_a_situation_and_starts_nothing():
    assert LESSON_OFFER_NO_MAP_LINE.startswith("Lesson offer:") and "no topic map" in LESSON_OFFER_NO_MAP_LINE
    assert "situation" in LESSON_OFFER_NO_MAP_LINE and "do not start a lesson" in LESSON_OFFER_NO_MAP_LINE


def test_waiting_topics_ride_as_quoted_counted_facts_with_one_proposal():
    for line in (round_line(4, BLOCK, WAITING), lesson_offer_line(*BLOCK, WAITING)):
        assert (f"{signal_value('At Café Andorinha')}, no word added for 9 days, next block "
                f"{signal_value('Paying the bill')}") in line
        assert '"At \\"Clínica\\" Ribeira", no word added for 7 days, next block "Booking"' in line
        assert "never two" in line and "never something the learner owes" in line and "dropped" in line
        assert "do not start the lesson" in line
