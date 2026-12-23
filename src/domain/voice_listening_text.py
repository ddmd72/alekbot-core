"""ListeningText — which sentences of a spoken reply belong to a closed listening text
(VOICE_CALL_LIVE_TEXT_RFC §4.12). The pacer (`voice_live_text_pacer.py`) asks it before it lets a phrase out.

The unit is the sentence: the provider's phrases run to 3-4 seconds of speech, so one phrase can hold the end of the
text and the start of the first question. Two rules decide:

- The reply that reads the text (`reading`) is kept back from its first word until the text's last sentence has been
  spoken, whatever its words are: an introduction, a changed word or a text given in the call as a mere title cannot
  let the text out. When that last sentence is never recognised, the whole reply is kept back.
- Everywhere else, and after that last sentence, a sentence is kept back when it repeats the text: at least
  `_SAME_SHARE` of its words stand in the text in the same places. A question is never taken for a statement of the
  text. Such sentences count together with their neighbours, and fewer than `_QUOTE_WORDS` words in a row are a quotation,
  which is shown: a tutor's "right, the train leaves at eight" is no second reading.

A sentence still being generated is undecided (None), and so is a short repeat at the end of what has arrived: replies
are generated many times faster than they are played, so waiting for the rest costs nothing visible.

Pure: no I/O, no clock, no logging.
"""
import re
import unicodedata
from difflib import SequenceMatcher
from typing import List, NamedTuple, Optional, Sequence

_SAME_SHARE = 0.75
_QUOTE_WORDS = 8
_SENTENCE = re.compile(r".+?(?:[.!?…:;]+[\"'»”’)\]]*(?=\s|$)\s*|\n\s*|$)", re.DOTALL)
_SENTENCE_END = re.compile(r"(?:[.!?…:;]+[\"'»”’)\]]*\s*|\n\s*)$")
_WORD = re.compile(r"\w+|\?")  # "?" counts as a word, so a question differs from the statement it is made of


class Verdict(NamedTuple):
    """One sentence of a reply: where it ends in the reply's text, and whether it is kept back (None: not known yet)."""

    end: int
    closed: Optional[bool]


class ListeningText:
    """The texts a call has closed and not opened yet, as word lists."""

    def __init__(self) -> None:
        self._texts: List[List[str]] = []

    def add(self, text: str) -> None:
        words = _words(text)
        if words:
            self._texts.append(words)

    def judge(self, spoken: str, *, reading: bool, finished: bool, cut: bool = False) -> List[Verdict]:
        """The reply's sentences in order. `finished`: no more of it will come. `cut`: it was interrupted while it may
        have been incomplete; everything is decided now, and a repeat of any length is kept back."""
        sentences = [(match.end(), _words(match.group())) for match in _SENTENCE.finditer(spoken)]
        open_end = bool(sentences) and not finished and not cut and not _SENTENCE_END.search(spoken)
        read = 0  # the sentences up to the end of the text in the reply that reads it
        if reading:
            read = next((index + 1 for index, (_, words) in enumerate(sentences) if self._is_last_sentence(words)),
                        len(sentences))
        closed: List[Optional[bool]] = [True] * read
        known = max(len(sentences) - 1 if open_end else len(sentences), read)  # what is not still being said
        while len(closed) < known:
            start = stop = len(closed)
            while stop < known and self._repeats(sentences[stop][1]):
                stop += 1
            if stop == start:
                closed.append(False)
                continue
            repeat: Optional[bool] = (0 < read == start
                                      or sum(len(words) for _, words in sentences[start:stop]) >= _QUOTE_WORDS)
            if not repeat and stop == known and not finished:
                repeat = True if cut else None  # the repeat may go on in what has not arrived
            closed += [repeat] * (stop - start)
        closed += [None] * (len(sentences) - known)
        return [Verdict(end, verdict) for (end, _), verdict in zip(sentences, closed)]

    def read_to_end(self, spoken: str) -> bool:
        """Whether a reply holds the last sentence of the text closed last."""
        return any(self._is_last_sentence(_words(match.group())) for match in _SENTENCE.finditer(spoken))

    def _is_last_sentence(self, words: Sequence[str]) -> bool:
        if not words or not self._texts:
            return False
        return _same_share(words, self._texts[-1], len(self._texts[-1]) - len(words)) >= _SAME_SHARE

    def _repeats(self, words: Sequence[str]) -> bool:
        return bool(words) and any(_stands_in(words, text) for text in self._texts)


def _words(text: str) -> List[str]:
    return _WORD.findall(unicodedata.normalize("NFC", text).casefold())


def _same_share(words: Sequence[str], text: Sequence[str], offset: int) -> float:
    """The share of `words` that equal the words of `text` laid beside them from `offset` on."""
    same = sum(1 for index, word in enumerate(words)
               if 0 <= offset + index < len(text) and text[offset + index] == word)
    return same / len(words)


def _stands_in(words: Sequence[str], text: Sequence[str]) -> bool:
    longest = SequenceMatcher(None, words, text, autojunk=False).find_longest_match(0, len(words), 0, len(text))
    if not longest.size:
        return False
    offset = longest.b - longest.a
    if words[-1] == "?" and text[offset + len(words) - 1:offset + len(words)] != ["?"]:
        return False  # a question about the text, made of its words
    return _same_share(words, text, offset) >= _SAME_SHARE
