"""A quote matched in the turn's own words, or in the text of the file the run reads (COACHING_PLATFORM_RFC §5.3.1
"Quotes"). Pure: stdlib only.

Why code matches. Evidence quoting the client is stored as the client's own words, so the stored text is always a
span of the turn, or of the file, as written, never the model's spelling of it. The model says what it quotes; code finds it.

The match. Both texts are compared word by word under a key that folds case, compatibility forms, diacritics and
punctuation (a word that folds to nothing, a dash, is skipped). The quote matches where its keys appear as one run of
consecutive words of the turn. It must match exactly once: a quote that matches nowhere, or in two places, is refused,
since code would otherwise pick a span the model did not mean. The span stored is the turn's characters from the
first matched word to the last, as written. (The host's `project_quote_span` answers another need: it takes the
closest window, where this match must refuse all but an exact one, and its fold keeps diacritics. So the span is
copied here, the same characters the match covers.)

Public interface:
    QuoteSpan(start, end, text)
    find_quote(text, quote, in_file=False) -> QuoteSpan | str    where the quote is in `text`, or why it is refused
    NO_MATCH, TWO_MATCHES, EMPTY_QUOTE                    the refusals; NO_FILE_MATCH, TWO_FILE_MATCHES of a file's text
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Tuple, Union

NO_MATCH = "the quote is not in the client's words of this turn"
TWO_MATCHES = "the quote is in the client's words of this turn more than once; quote more of it"
NO_FILE_MATCH = "the quote is not in the client's words of the file this run reads"
TWO_FILE_MATCHES = "the quote is in the client's words of the file this run reads more than once; quote more of it"
EMPTY_QUOTE = "the quote has no words"
_WORD = re.compile(r"\S+")
_NON_WORD = re.compile(r"[^\w]+")


@dataclass(frozen=True)
class QuoteSpan:
    start: int
    end: int
    text: str


def _key(word: str) -> str:
    decomposed = unicodedata.normalize("NFKD", word)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _NON_WORD.sub("", plain.casefold())


def _words(text: str) -> List[Tuple[str, int, int]]:
    return [(key, m.start(), m.end()) for m in _WORD.finditer(text) if (key := _key(m.group()))]


def find_quote(text: str, quote: str, in_file: bool = False) -> Union[QuoteSpan, str]:
    """Where `quote` is in `text` (module docstring): its span, or the reason it is refused."""
    wanted = [key for key, _, _ in _words(quote)]
    if not wanted:
        return EMPTY_QUOTE
    words = _words(text)
    keys = [key for key, _, _ in words]
    size = len(wanted)
    starts = [i for i in range(len(keys) - size + 1) if keys[i:i + size] == wanted]
    if not starts:
        return NO_FILE_MATCH if in_file else NO_MATCH
    if len(starts) > 1:
        return TWO_FILE_MATCHES if in_file else TWO_MATCHES
    first = starts[0]
    start, end = words[first][1], words[first + size - 1][2]
    return QuoteSpan(start, end, text[start:end])
