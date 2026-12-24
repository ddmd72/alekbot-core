"""A quote matched in the turn's words (COACHING_PLATFORM_RFC §5.3.1 "Quotes", `quote.py`): case, spaces, punctuation
and diacritics folded; exactly one match, or the refusal; the span stored as the client wrote it."""
import pytest

from src.domain.coaching.quote import EMPTY_QUOTE, NO_MATCH, TWO_MATCHES, QuoteSpan, find_quote

TURN = "Ich stand  zwölf Sekunden — fast!\nDanach: zwei Minuten Pause."


@pytest.mark.parametrize("quote, text", [
    ("zwolf sekunden fast", "zwölf Sekunden — fast!"),
    ("ZWÖLF, Sekunden... FAST", "zwölf Sekunden — fast!"),
    ("fast danach", "fast!\nDanach:"),
])
def test_a_quote_matches_folded_and_keeps_the_words_as_written(quote, text):
    found = find_quote(TURN, quote)
    assert isinstance(found, QuoteSpan) and TURN[found.start:found.end] == text
    assert found.text == text


@pytest.mark.parametrize("quote, reason", [
    ("dreizehn Sekunden", NO_MATCH),
    ("zwölf Sekunden Pause", NO_MATCH),                  # the words must be consecutive
    ("— !", EMPTY_QUOTE),
])
def test_a_quote_that_matches_nowhere_or_has_no_words_is_refused(quote, reason):
    assert find_quote(TURN, quote) == reason


def test_a_quote_that_matches_twice_is_refused():
    assert find_quote("left, then left again", "left") == TWO_MATCHES


# ----------------------------------------------------------------------------- the marks of a chat


@pytest.mark.parametrize("text", ["He asks: _Toy uno, por favor?_ Now you.", "He asks: *Toy uno, por favor?* Now you.",
                                  "He asks: **Toy uno**, por favor? Now you.", "He asks: `Toy uno, por favor?` Now you.",
                                  "He asks: «_Toy uno_, por favor?» Now you.", "He asks: _Toy uno,_ — _por favor?_ Now you."])
@pytest.mark.parametrize("quote", ["Toy uno, por favor?", "_Toy uno, por favor?_"])
def test_the_marks_of_the_text_and_of_the_quote_are_no_part_of_the_words(text, quote):
    found = find_quote(text, quote)
    assert not isinstance(found, str) and not set(found.text) & set("_*`")
    assert text[found.start:found.end].lstrip("«_*`").startswith("Toy") and "favor?" in found.text


def test_an_ending_marked_inside_a_word_is_the_word_and_an_underscore_between_letters_is_not():
    assert find_quote("toy com**o** uno", "como uno").text == "como uno"
    assert find_quote("toy uno_dos tres", "unodos tres") == NO_MATCH == find_quote("toy unodos tres", "uno_dos tres")
    assert find_quote("toy uno_dos tres", "_uno_dos_").text == "uno_dos"


def test_quotation_marks_go_from_around_the_words_and_stay_inside_them():
    assert find_quote('He says: "Toy uno?", then', "Toy uno").text == "Toy uno?,"
    assert find_quote("He says: «_Toy uno_»", "toy uno").text == "Toy uno"
    assert find_quote('I "see" a "toy" now', "see a toy").text == '"see" a "toy"'


def test_once_is_judged_without_the_marks_too():
    assert find_quote("_Toy uno?_ Then: toy uno", "toy uno") == TWO_MATCHES
