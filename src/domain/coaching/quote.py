"""A quote matched in the turn's own words, or in the text of the file the run reads (COACHING_PLATFORM_RFC §5.3.1
"Quotes"). Pure: stdlib and domain.

Why code matches. Evidence quoting the client is stored as the client's own words, so the stored text is always a
span of the turn, or of the file, never the model's spelling of it. The model says what it quotes; code finds it.

The match. Both texts are compared word by word under a key that folds case, compatibility forms, diacritics and
punctuation, the marks of italics, bold and code among it (a word that folds to nothing, a dash, is skipped; an
underscore between letters is a part of the word). The quote matches where its keys appear as one run of
consecutive words of the turn. It must match exactly once: a quote that matches nowhere, or in two places, is refused,
since code would otherwise pick a span the model did not mean. The span is the turn's characters from the first
matched word to the last; its text is those words as they are read, without the marks (`domain/emphasis.py`), which
would otherwise be cut in half with the pair they belong to, and without the quotation marks they stand in. (The host's `project_quote_span` answers another need: it takes the
closest window, where this match must refuse all but an exact one, and its fold keeps diacritics. So the span is
copied here, the same characters the match covers.)

Public interface:
    QuoteSpan(start, end, text)                           the place as written, and the words as read
    find_quote(text, quote, in_file=False) -> QuoteSpan | str    where the quote is in `text`, or why it is refused
    NO_MATCH, TWO_MATCHES, EMPTY_QUOTE                    the refusals; NO_FILE_MATCH, TWO_FILE_MATCHES of a file's text
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Tuple, Union

from ..emphasis import as_read

NO_MATCH = "the quote is not in the client's words of this turn"
TWO_MATCHES = "the quote is in the client's words of this turn more than once; quote more of it"
NO_FILE_MATCH = "the quote is not in the client's words of the file this run reads"
TWO_FILE_MATCHES = "the quote is in the client's words of the file this run reads more than once; quote more of it"
EMPTY_QUOTE = "the quote has no words"
_WORD = re.compile(r"\S+")
_NON_WORD = re.compile(r"[^\w]+")
_QUOTED = re.compile(r'["«»“”„]*([^"«»“”„]+)["«»“”„]*([.,;:]?)')       # quotation marks at the edges alone


@dataclass(frozen=True)
class QuoteSpan:
    start: int
    end: int
    text: str


def _key(word: str) -> str:
    decomposed = unicodedata.normalize("NFKD", word)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _NON_WORD.sub("", plain.casefold()).strip("_")


def _words(text: str) -> List[Tuple[str, int, int]]:
    return [(key, m.start(), m.end()) for m in _WORD.finditer(text) if (key := _key(m.group()))]


def _as_kept(text: str) -> str:
    """The words as read; marks of quotation go only from around the whole of it."""
    read = as_read(text)
    around = _QUOTED.fullmatch(read)
    return around.group(1) + around.group(2) if around else read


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
    return QuoteSpan(start, end, _as_kept(text[start:end]))
