"""The interpreter call's default pair: caller's language, then the place, the Cabinet target, English."""
from src.domain.voice_language_pair import LanguagePair, default_language_pair


def test_takes_the_place_first_then_the_cabinet_target_then_english():
    assert default_language_pair("en", "pt", "de") == LanguagePair("en", "pt")
    assert default_language_pair("en", None, "de") == LanguagePair("en", "de")
    assert default_language_pair("pt", None, None) == LanguagePair("pt", "en")


def test_skips_a_candidate_equal_to_mine_or_unknown():
    assert default_language_pair("pt", "pt", "de") == LanguagePair("pt", "de")
    assert default_language_pair("pt", "xx", "pt") == LanguagePair("pt", "en")
    assert default_language_pair("en", "en", None) is None


def test_without_a_known_mine_is_none():
    assert default_language_pair(None, "pt", "de") is None
    assert default_language_pair("xx", "pt", "de") is None


def test_block_and_note_carry_the_by_speaker_rule():
    pair = LanguagePair("en", "pt")
    assert "English" in pair.block() and "Portuguese" in pair.block()
    assert "who said them" in pair.block()
    assert "the caller's words in Portuguese and the other person's words in English" in pair.note()
    assert "if they are in another language" in pair.note()
