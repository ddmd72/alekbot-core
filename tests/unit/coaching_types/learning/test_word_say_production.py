"""A word to say is always asked production-first (meaning to word), whatever its results or the stage; a word to
recognise stays word to meaning (`word_schedule.direction_for`, `due_today` output)."""
from datetime import date, timedelta

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.coaching_types.learning.learner_record_write import due_today_result, write_learner_record
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.coaching_types.learning.word_schedule import (
    Direction,
    HistoryEntry,
    WordClock,
    WordResult,
    direction_for,
)

DAY = date(2031, 3, 10)


def _clock(*results: str) -> WordClock:
    history = tuple(HistoryEntry(DAY - timedelta(days=len(results) - n), WordResult(r)) for n, r in enumerate(results))
    return WordClock(added=DAY - timedelta(days=30), step=1, due=DAY, recheck=None, lapses=0, history=history)


@pytest.mark.parametrize("results", [(), ("pass",), ("pass", "pass"), ("fail", "fail"), ("pass", "fail", "pass")])
@pytest.mark.parametrize("independent", [False, True])
def test_a_say_word_is_always_asked_from_its_meaning(results, independent):
    assert direction_for(_clock(*results), "say", independent) is Direction.MEANING_TO_WORD
    assert direction_for(_clock(*results), " Say ", independent) is Direction.MEANING_TO_WORD


@pytest.mark.parametrize("use", ["recognise", "", "read"])
@pytest.mark.parametrize("independent", [False, True])
def test_any_other_word_is_asked_from_the_word(use, independent):
    assert direction_for(_clock("pass", "pass", "pass"), use, independent) is Direction.WORD_TO_MEANING


def test_the_direction_values_are_the_words_due_today_prints():
    assert Direction.MEANING_TO_WORD.value == "meaning to word"
    assert Direction.WORD_TO_MEANING.value == "word to meaning"


def test_due_today_prints_the_production_direction_for_a_say_word_from_its_first_ask():
    template = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
    words = template.ledgers_with_role(RegistryRole.WORDS)[0]
    text = write_learner_record(template, words, "", "", {"op": "add", "word": "das Haus", "use": "say"}, today=DAY).text
    text = write_learner_record(template, words, text, "", {"op": "add", "word": "die Tür", "use": "recognise"},
                                today=DAY).text
    for independent in (False, True):
        answer = due_today_result(words, text, DAY, independent=independent)
        assert "W1 · das Haus · meaning to word" in answer
        assert "W2 · die Tür · word to meaning" in answer
