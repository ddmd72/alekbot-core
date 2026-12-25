"""`language_names.language_label`: what a language is called on a screen, in each UI language."""
import pytest

from src.domain.language import LanguageCode
from src.domain.language_names import language_label
from src.domain.voice_language_pair import LANGUAGE_NAMES


@pytest.mark.parametrize("ui", list(LanguageCode))
def test_every_language_the_voice_knows_has_its_own_capitalised_name_in_the_ui_language(ui):
    names = {code: language_label(code, ui) for code in LANGUAGE_NAMES}
    assert len(set(names.values())) == len(LANGUAGE_NAMES)
    assert all(name[:1].isupper() for name in names.values())
    if ui is not LanguageCode.EN:                       # a missing entry would fall back to the English name
        same = {code for code, name in names.items() if name == LANGUAGE_NAMES[code]}
        assert same <= {"hi", "ca"}, same


def test_a_name_is_in_the_language_asked_and_an_unknown_code_has_none():
    assert [language_label("de", ui) for ui in (LanguageCode.EN, LanguageCode.UK, LanguageCode.FR, LanguageCode.ES)] == [
        "German", "Німецька", "Allemand", "Alemán"]
    assert language_label("xx", LanguageCode.EN) == ""
