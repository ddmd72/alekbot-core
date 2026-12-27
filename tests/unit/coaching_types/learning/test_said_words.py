"""Whether words stand in what was said (`domain/coaching_types/learning/said_words.py`): a find a pass may rest on is
exact, a find that forbids one is wide."""
import pytest

from src.domain.coaching_types.learning.said_words import copied, holds, may_hold, same, word_count


@pytest.mark.parametrize("text, phrase", [
    ("Toy uno, ¡Toy DOS!", "toy dos"), ("toy uno", "toy uno (a remark)"), ("the second toy", "first toy / second toy"),
    ("give me two toys now please", "give me … please"), ("toy él", "él")])
def test_a_phrase_is_found_as_it_is_kept_in_any_case_and_punctuation(text, phrase):
    assert holds(text, phrase) and may_hold(text, phrase)


@pytest.mark.parametrize("text, phrase", [
    ("toy el", "él"), ("toys", "toy"), ("uno toy", "toy uno"), ("please give me", "give me … please"),
    ("bigtoy box", "toy box"), ("big", "big/small"), ("toy", "…"), ("", "toy")])
def test_what_is_not_there_letter_for_letter_is_not_found(text, phrase):
    assert not holds(text, phrase)


@pytest.mark.parametrize("text, phrase", [
    ("toy el", "él"), ("two bigtoys", "toys"), ("only small ones", "big/small"), ("please", "give me … please"),
    ("玩具在这里", "玩具"), ("toy-uno", "toy uno")])
def test_a_phrase_that_might_be_there_is_found_in_the_wide_way(text, phrase):
    assert may_hold(text, phrase)


def test_a_short_word_is_not_looked_for_inside_others():
    assert not may_hold("another toy", "no") and not may_hold("toy", "(remark)")


def test_only_a_run_of_three_words_or_the_whole_counts_as_copied():
    assert copied("I have two toys", "Say: I have two of them") == 3
    assert copied("two toys", "I see two toys") == 2 == word_count("two toys")
    assert copied("two toys here", "two toys") == 0
    assert copied("Qué toy", "que TOY!") == 2
    assert copied("玩具", "这里有玩具吗") == 1 and copied("", "toy") == 0


def test_a_run_the_learner_had_written_before_is_their_own_and_only_a_run():
    shown = "Yes: one two three four."
    assert copied("one two three four", shown) == 4
    assert copied("one two three four", shown, ["ONE two three four"]) == 0
    assert copied("one two three four", shown, ["one two three"]) == 3                 # `two three four` was read there first
    assert copied("one two three", shown, ["one two", "two three"]) == 3               # no message of theirs holds the run
    assert copied("one two", shown, ["one two"]) == 2                                  # too few words to know whose they are


def test_a_kept_phrase_is_the_same_in_any_of_its_forms():
    assert same("Toy uno / toy dos (remark)", "¡Toy dós!") and not same("toy uno", "toy") and not same("…", "…")


def test_words_shown_in_the_marks_of_a_chat_are_words_shown():
    for shown in ("Say _toy_ now", "Say *toy* now", "Say `toy` now", "Say t**oy** now"):
        assert may_hold(shown, "toy") and holds(shown, "toy")
    assert copied("yo como pan y uno", "_Yo com**o** pan_ y dos") == 4
    assert same("Toy uno", "_Toy uno_") and not holds("uno_dos", "unodos")
