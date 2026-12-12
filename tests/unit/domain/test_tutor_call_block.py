"""The tutor call's block (`domain/tutor_call_block.py`): today's must-say words from the clock, the profile, the data
form. The files are written by the same tool that writes them in production."""
from datetime import date, timedelta

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.word_schedule import ROUND_CAP
from src.domain.tutor_call_block import (
    TUTOR_BLOCK_FRAMING,
    learner_profile,
    must_say_words,
    practise_words,
    render_tutor_block,
)

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS, PROFILE = (TEMPLATE.ledgers_with_role(role)[0] for role in (RegistryRole.WORDS, RegistryRole.PROFILE))


def _write(ledger, text, today=DAY, **args):
    out = write_learner_record(TEMPLATE, ledger, text, "", args, today=today)
    assert out.written, out.message
    return out.text


def test_the_round_holds_the_due_words_the_learner_must_say_not_the_recognise_ones():
    text = _write(WORDS, "", op="add", word="das Haus", use="say")
    text = _write(WORDS, text, op="add", word="der Baum", use="recognise")
    text = _write(WORDS, text, op="add", word="die Katze", use="say")

    assert [w.word for w in must_say_words(WORDS, text, DAY)] == ["das Haus", "die Katze"]


def test_a_word_not_yet_due_is_not_in_the_round():
    text = _write(WORDS, "", op="add", word="das Haus", use="say")
    text = _write(WORDS, text, op="update", id="W1", result="pass")
    assert must_say_words(WORDS, text, DAY) == ()
    assert [w.word for w in must_say_words(WORDS, text, DAY + timedelta(days=40))] == ["das Haus"]


def test_the_block_carries_the_profile_the_mode_and_the_words_as_quoted_values():
    profile = _write(PROFILE, "", op="add", language="German", minutes_per_day="20")
    words = _write(WORDS, "", op="add", word='das "Haus"', meaning='the "house"', use="say")

    block = render_tutor_block(learner_profile(PROFILE, profile), "learning-practice", must_say_words(WORDS, words, DAY))

    assert 'language: "German"' in block and 'minutes_per_day: "20"' in block and 'mode: "learning-practice"' in block
    assert '{id: "W1", word: "das \\"Haus\\"", meaning: "the \\"house\\""}' in block


def test_a_project_with_no_profile_and_no_words_still_gives_an_empty_block():
    block = render_tutor_block(learner_profile(PROFILE, ""), "", must_say_words(WORDS, "", DAY))
    assert 'language: ""' in block and "must_say_today: [\n    ]" in block


def test_the_framing_tells_the_call_that_its_results_come_from_the_conversation_the_learner_sends():
    block = render_tutor_block({}, "", ())

    # No step after the call reports on its own any more: the learner sends the conversation, the project judges it.
    assert block.startswith(TUTOR_BLOCK_FRAMING)
    assert "may send the whole conversation to the project" in TUTOR_BLOCK_FRAMING
    assert "separate step" not in TUTOR_BLOCK_FRAMING and "summary" not in TUTOR_BLOCK_FRAMING


def test_each_must_say_word_carries_its_meaning_and_no_rules_follow_the_data():
    words = _write(WORDS, "", op="add", word="das Haus", meaning="the house", use="say")

    block = render_tutor_block({}, "", must_say_words(WORDS, words, DAY))

    assert '{id: "W1", word: "das Haus", meaning: "the house"}' in block
    # How to run the lesson is the lesson role's (VOICE_PERSONA_LESSON_ES): the block ends with its data.
    assert block.endswith("\n    ]\n}")


def test_the_framing_judges_a_word_by_who_said_it_first_and_reads_an_empty_list_as_nothing_due():
    assert "whether the learner said it before you said it anywhere in this call" in TUTOR_BLOCK_FRAMING
    assert "An empty must_say_today is not a missing value: it means nothing is due today" in TUTOR_BLOCK_FRAMING
    assert "its record id and its meaning" in TUTOR_BLOCK_FRAMING


def _answered(*results):
    """A words file whose words (all `say`, one per result) were added and answered on DAY."""
    text = ""
    for index, result in enumerate(results, start=1):
        text = _write(WORDS, text, op="add", word=f"w{index}", meaning=f"m{index}", use="say")
        text = _write(WORDS, text, op="update", id=f"W{index}", result=result)
    return text


def test_practise_words_are_the_say_words_already_answered_today_fails_first_then_by_id():
    text = _answered("pass", "fail", "pass", "fail")

    found = practise_words(WORDS, text, DAY)

    assert [w.record_id for w in found] == ["W2", "W4", "W1", "W3"]
    assert found[0].meaning == "m2"


def test_practise_words_leave_out_recognise_dropped_and_not_answered_words():
    text = _write(WORDS, "", op="add", word="a", use="recognise")
    text = _write(WORDS, text, op="update", id="W1", result="pass")
    text = _write(WORDS, text, op="add", word="b", use="say")
    text = _write(WORDS, text, op="update", id="W2", result="pass")
    text = _write(WORDS, text, op="add", word="c", use="say")
    text = _write(WORDS, text, op="update", id="W3", result="pass")
    text = _write(WORDS, text, op="drop", id="W3", measure="not needed")
    text = _write(WORDS, text, op="add", word="d", use="say")  # added, not answered

    assert [w.word for w in practise_words(WORDS, text, DAY)] == ["b"]
    assert practise_words(WORDS, text, DAY + timedelta(days=1)) == ()


def test_practise_words_are_capped_at_a_round():
    text = _answered(*(["pass"] * (ROUND_CAP + 2)))
    assert len(practise_words(WORDS, text, DAY)) == ROUND_CAP


def test_the_block_renders_practise_today_without_ids_and_empty_when_none():
    full = render_tutor_block({}, "", (), practise_words(WORDS, _answered("pass"), DAY))
    empty = render_tutor_block({}, "", (), ())

    assert '        {word: "w1", meaning: "m1"}' in full and "id:" not in full.split("practise_today: [")[-1]
    assert "practise_today: [\n    ]" in empty and "must_say_today: [\n    ]" in empty
    assert "practise_today lists the words the learner must say whose result for today is already recorded" in full


def test_the_block_carries_how_to_talk_capped_at_400_characters():
    block = render_tutor_block({"how_to_talk": "x" * 500}, "", ())

    assert f'how_to_talk: "{"x" * 400}"' in block and "x" * 401 not in block
    assert "how_to_talk is how the learner wants to be talked to" in block
    assert 'how_to_talk: ""' in render_tutor_block({}, "", ())
