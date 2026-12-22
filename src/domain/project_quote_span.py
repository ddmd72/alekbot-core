"""The owner's exact words for a decision's basis: the model points at the owner turn a decision rests on and says what
it quotes; code copies the words from that turn (PROJECT_CHANNELS_RFC §5.7, decisions). Pure: stdlib only.

Why code copies. A decision's basis must be the owner's own words, and a model retyping a quote drops or changes a
letter often enough to fail a fold on it. Pointing is what the model is reliable at; copying is what code is. So the
basis written is always a span of the cited turn's text, never the model's spelling of it.

The span. Words are compared by a key (case, compatibility forms and apostrophes folded, punctuation dropped). A word
that folds to nothing (a dash) is not compared or counted, in the turn as in the quote; one between two matched words
is copied with them. Every window of the turn as many words long as the quote is a candidate: a window equal to the
quote wins outright; otherwise the window whose keys, read as one string, are most like the quote's (difflib's ratio,
letter by letter, so a misspelt word still counts) wins, the first on a tie. The turn's text from the window's first
word to its last is taken as written, whitespace collapsed to one line. No similarity threshold: the only refusal is a
quote that shares not one word with the turn, which says the model pointed at the wrong turn (a quote misspelt in every
word is refused with it; the fold then fails, as any wrong pointer does). Whatever the window, what is written is the
owner's words from the turn the model cited.

Public interface:
    closest_span(turn_text, quote) -> Optional[str]
    quoted(span) -> str
"""
import re
import unicodedata
from difflib import SequenceMatcher
from typing import List, Optional, Tuple

_WORD = re.compile(r"\S+")
_NON_WORD = re.compile(r"[^\w]+")
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'"})
# Quotation marks a basis may wrap a quote in, in order of preference: the first pair the span does not hold.
_QUOTE_PAIRS = (('"', '"'), ("“", "”"), ("«", "»"))


def _key(word: str) -> str:
    return _NON_WORD.sub("", unicodedata.normalize("NFKC", word).translate(_APOSTROPHES).casefold())


def _words(text: str) -> List[Tuple[str, int, int]]:
    """Each word of `text` with its key and its character span, without the words that fold to nothing (a dash)."""
    return [(key, m.start(), m.end()) for m in _WORD.finditer(text) if (key := _key(m.group()))]


def closest_span(turn_text: str, quote: str) -> Optional[str]:
    """The words of `turn_text` that best match `quote` (module docstring), on one line; None when the quote shares no
    word with the turn or either is empty."""
    turn = _words(turn_text)
    wanted = [key for key, _, _ in _words(quote)]
    keys = [key for key, _, _ in turn]
    if not set(wanted) & set(keys):
        return None
    size = min(len(wanted), len(turn))
    best, best_score = 0, -1.0
    matcher = SequenceMatcher(autojunk=False)
    matcher.set_seq2(" ".join(wanted))
    for start in range(len(turn) - size + 1):
        window = keys[start:start + size]
        if window == wanted:
            best = start
            break
        matcher.set_seq1(" ".join(window))
        score = matcher.ratio()
        if score > best_score:
            best, best_score = start, score
    span = turn_text[turn[best][1]:turn[best + size - 1][2]]
    return " ".join(span.split())


def quoted(span: str) -> str:
    """`span` in the first pair of quotation marks it does not itself hold (the basis's quote reader takes all three);
    straight marks inside are dropped when it holds every pair."""
    for opening, closing in _QUOTE_PAIRS:
        if opening not in span and closing not in span:
            return f"{opening}{span}{closing}"
    return '"' + span.replace('"', "") + '"'
