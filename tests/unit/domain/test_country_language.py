"""The country -> language table feeding the interpreter's default pair."""
import re

import pytest

from src.domain.country_language import COUNTRY_LANGUAGE, country_language
from src.domain.voice_language_pair import LANGUAGE_NAMES


def test_keys_are_two_uppercase_letters_and_values_are_known_codes():
    for country, language in COUNTRY_LANGUAGE.items():
        assert re.fullmatch(r"[A-Z]{2}", country), country
        assert language in LANGUAGE_NAMES, (country, language)


@pytest.mark.parametrize("country,language", [("CH", "de"), ("BE", "fr"), ("CA", "en"), ("LU", "fr"), ("IN", "en"),
                                              ("PT", "pt"), ("DE", "de")])
def test_multilingual_countries_pick_one(country, language):
    assert country_language(country) == language


def test_lookup_ignores_case_and_unknown_is_none():
    assert country_language("pt") == "pt"
    assert country_language("ZZ") is None
    assert country_language("") is None
    assert country_language(None) is None
