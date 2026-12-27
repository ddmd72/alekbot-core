"""Whether words stand in what was said, for the code that writes to the record after the talk (`fold_writes.py`,
COACHING_PLATFORM_RFC §5.7). Pure: stdlib and domain. Every text is taken as it is read, without the marks of italics and bold
(`domain/emphasis.py`), or a phrase shown in them would pass for one never shown.

What is written there nobody sees being written, so each question is asked in the way that is wrong on the safe side:

| Question | How it is asked | Wrong only by |
|---|---|---|
| does this hold the phrase, so that a pass may stand on it (`holds`) | word by word, letter for letter with its accents; case and punctuation are let go | not finding one that is there: a changed form, a slip of an accent |
| might this hold the phrase, so that it could have been read there, or was not missed (`may_hold`) | any part of any of its forms, accents let go, also inside a longer word | finding one that is not there |
| how much of this was read elsewhere (`copied`) | the words that lie in a run of `RUN` or more shared with it, or all of them when the whole stands there | counting an echo that was the learner's own |

A tutor builds on what the learner writes, so their own words come back to them in the tutor's lines. So `copied` lets a run go
that stands in `own`, what the learner had written before the text that holds it: they did not learn it there. This holds for
runs alone; one or two words that stand there whole are too few to know whose they are.

A phrase is kept in `words.md` as a note for people: its forms parted by a slash, a gap as "…", a remark in brackets at
its end. `holds` takes each form that stands on its own and lets the gap hold any words; a slash inside a word
leaves no form it could be sure of, so nothing is found. A language written without spaces has no words to compare here, so
`holds` finds nothing in it either, and `may_hold` looks at its letters.

Public interface:
    RUN
    holds(text, phrase) -> bool
    may_hold(text, phrase) -> bool
    copied(text, shown, own=()) -> int      how many of the text's words were read in `shown`; `own`: see above
    word_count(text) -> int
    same(phrase, said) -> bool         whether what was said is the kept phrase itself, or one of its forms
"""
from __future__ import annotations

import re
import unicodedata
from typing import Final, Iterable, List, Sequence, Set, Tuple

from ...emphasis import as_read

RUN: Final[int] = 3                          # words in a row: fewer are shared by any two sentences on one thing
_SHORT: Final[int] = 4                       # letters: a shorter word stands inside too many others to be looked for there
_REMARK: Final = re.compile(r"\s*\([^()]*\)\s*$")
_FORMS: Final = re.compile(r"\s+/\s+")
_GAP: Final = re.compile(r"…|\.\.\.|_{2,}")
_ANY_SLASH: Final = re.compile(r"/")


def _exact(text: str) -> List[str]:
    found = (re.sub(r"[^\w]+", "", unicodedata.normalize("NFC", word).casefold()).strip("_") for word in as_read(text).split())
    return [word for word in found if word]


def _plain(text: str) -> List[str]:
    """The words with accents let go; a sign between two words with no space parts them too."""
    letters = "".join(c for c in unicodedata.normalize("NFKD", as_read(text)) if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", letters.casefold())


def _run_from(words: Sequence[str], run: Sequence[str], start: int) -> int:
    """Where `run` ends in `words`, looked for from `start`; -1 when it is not there."""
    size = len(run)
    return next((i + size for i in range(start, len(words) - size + 1) if list(words[i:i + size]) == list(run)), -1)


def _in_order(words: Sequence[str], parts: Sequence[Sequence[str]]) -> bool:
    at = 0
    for part in parts:
        at = _run_from(words, part, at)
        if at < 0:
            return False
    return bool(parts)


def holds(text: str, phrase: str) -> bool:
    words = _exact(text)
    forms = [form for form in _FORMS.split(_REMARK.sub("", phrase)) if not _ANY_SLASH.search(form)]
    return any(_in_order(words, [p for p in map(_exact, _GAP.split(form)) if p]) for form in forms)


def _spaced(part: str) -> bool:
    """Whether the part is of a script that is written word by word (a letter with no case may be of one that is not)."""
    return not any(unicodedata.category(c) == "Lo" for c in part)


def _might(words: Sequence[str], part: Sequence[str]) -> bool:
    joined = "".join(part)
    if _run_from(words, part, 0) >= 0:
        return True
    return (len(joined) >= _SHORT or not _spaced(joined)) and joined in "".join(words)


def may_hold(text: str, phrase: str) -> bool:
    words = _plain(text)
    parts = [part for form in _ANY_SLASH.split(_REMARK.sub("", phrase)) for piece in _GAP.split(form) if (part := _plain(piece))]
    return any(_might(words, part) for part in parts)


def _runs(words: Sequence[str]) -> Set[Tuple[str, ...]]:
    return {tuple(words[i:i + RUN]) for i in range(len(words) - RUN + 1)}


def copied(text: str, shown: str, own: Iterable[str] = ()) -> int:
    words, there = _plain(text), _plain(shown)
    if words and (len(words) < RUN and _run_from(there, words, 0) >= 0
                  or not _spaced("".join(words)) and "".join(words) in "".join(there)):
        return len(words)
    runs = _runs(there).difference(*(_runs(_plain(said)) for said in own))
    read: Set[int] = set()
    for i in range(len(words) - RUN + 1):
        if tuple(words[i:i + RUN]) in runs:
            read.update(range(i, i + RUN))
    return len(read)


def word_count(text: str) -> int:
    return len(_plain(text))


def same(phrase: str, said: str) -> bool:
    words = _plain(said)
    return bool(words) and any(_plain(form) == words for form in (phrase, *_FORMS.split(_REMARK.sub("", phrase))))
