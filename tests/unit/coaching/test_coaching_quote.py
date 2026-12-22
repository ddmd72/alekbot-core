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
