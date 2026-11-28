"""`background_response_language` and `LanguageCode.english_name`: the language of a turn the system starts."""
import pytest

from src.domain.language import LanguageCode, background_response_language

EN, UK, FR, ES = LanguageCode.EN, LanguageCode.UK, LanguageCode.FR, LanguageCode.ES


@pytest.mark.parametrize("mirror", [True, False])
def test_a_stored_language_is_the_response_language_whatever_the_mirror_setting(mirror):
    assert background_response_language(FR, mirror, ui_language=UK, system_default=EN) is FR


def test_a_mirroring_user_with_nothing_stored_gets_the_ui_language_chain():
    assert background_response_language(None, True, ui_language=ES, system_default=EN) is ES


def test_a_fixed_language_user_with_nothing_stored_gets_the_system_default_not_the_ui_chain():
    assert background_response_language(None, False, ui_language=ES, system_default=UK) is UK


@pytest.mark.parametrize("code", list(LanguageCode))
def test_every_language_has_an_english_name(code):
    assert code.english_name.isascii() and code.english_name[0].isupper()


def test_the_english_names_of_the_supported_languages():
    assert {c.value: c.english_name for c in LanguageCode} == {
        "uk": "Ukrainian", "en": "English", "fr": "French", "es": "Spanish"}
