"""ListeningText — which sentences of a spoken reply belong to a closed listening text
(VOICE_CALL_LIVE_TEXT_RFC §4.12). The pacer (`voice_live_text_pacer.py`) asks it before it lets a phrase out.

The unit is the sentence: the provider's phrases run to 3-4 seconds of speech, so one phrase can hold the end of the
text and the start of the first question. A sentence repeats the text when `_SAME_SHARE` of its words stand in the text
in the same places; a question never repeats a statement. What is kept back depends on where the reading stands:

- `AWAITED`, the text was closed and not heard yet. The reply that holds a sentence of the text is the reading, and it is
  kept back from its first word to the text's last sentence (all of it when that sentence never comes), so an
  introduction or a changed word cannot let the text out. A reply that ended without one is an ordinary answer and is
  shown. When the call gave no words, or a mere title (`words_known`), the next reply is taken for the reading, and its
  statements are learnt as the text.
- `CUT_SHORT`, the reading was interrupted before the text's last sentence. Until that sentence is spoken, every repeat is
  kept back, however short.
- Otherwise a repeat is kept back when it is two sentences in a row or most of a text. One sentence of a longer text said
  alone is shown: by its words it is no different from a true-or-false statement or a comment on an answer, which is why
  the partner is told to close the text again before every further reading.

What cannot be told yet is undecided (None). Replies are generated many times faster than they are played, so waiting
for the rest delays no sound and rarely the text.

Pure: no I/O, no clock, no logging.
"""
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence, Tuple

AWAITED = "awaited"
CUT_SHORT = "cut_short"

_SAME_SHARE = 0.75
_SENTENCE = re.compile(r".+?(?:[.!?…:;]+[\"'»”’)\]]*(?=\s|$)\s*|\n\s*|(?=¿)|$)", re.DOTALL)
_SENTENCE_END = re.compile(r"(?:[.!?…:;]+[\"'»”’)\]]*\s*|\n\s*)$")
_WORD = re.compile(r"\w+|\?")  # "?" counts as a word, so a question differs from the statement it is made of


class ListeningText:
    """The texts a call has closed and not opened yet, as word lists, the one closed last at the end."""

    def __init__(self) -> None:
        self._texts: List[List[str]] = []
        self.words_known = False  # the text closed last came with its words
        self._repeat_of: Dict[Tuple[str, ...], bool] = {}  # a reply is judged again at every phrase and beat

    def add(self, text: str) -> None:
        """A text is closed. A text ends as a sentence does; a title given in its place does not."""
        self.words_known = self._add(_words(text)) and bool(_SENTENCE_END.search(text))

    def learn(self, spoken: str) -> bool:
        """The reply that read a text whose words the call did not give: its statements are the text. False when it
        held none (it only asked something), or when the words are known."""
        if self.words_known:
            return False
        self.words_known = self._add([word for _, words in _sentences(spoken) if words[-1:] != ["?"] for word in words])
        return self.words_known

    def holds_part_of(self, spoken: str) -> bool:
        """Whether a sentence of `spoken` repeats a closed text."""
        return any(self._repeats(words) for _, words in _sentences(spoken))

    def end_in(self, spoken: str) -> Optional[int]:
        """Where the last sentence of the text closed last ends in `spoken`; None when it is not there."""
        return next((end for end, words in _sentences(spoken) if self._is_last_sentence(words)), None)

    def judge(self, spoken: str, *, reading: Optional[str], finished: bool,
              cut: bool = False) -> List[Tuple[int, Optional[bool]]]:
        """The reply's sentences in order: where each ends in `spoken`, and whether it is kept back (None: not known
        yet). `reading`: AWAITED or CUT_SHORT as it stood when the reply started, else None. `finished`: no more of the
        reply will come. `cut`: it was interrupted, so everything is decided now, the undecided as kept back."""
        sentences = _sentences(spoken)
        whole = len(sentences)  # the sentences said to their end
        if sentences and not finished and not _SENTENCE_END.search(spoken):
            whole -= 1
        repeats = [self._repeats(words) for _, words in sentences[:whole]]
        undecided = True if cut else None

        end = self.end_in(spoken[:sentences[whole - 1][0]]) if whole else None
        read = whole + 1 if end is None else sum(1 for sentence_end, _ in sentences if sentence_end <= end)
        closed: List[Optional[bool]] = []
        if reading == AWAITED:
            if not self.words_known or any(repeats):
                closed = [True] * min(read, len(sentences))
            elif not finished:
                return [(sentence_end, undecided) for sentence_end, _ in sentences]
        while len(closed) < whole:
            start = stop = len(closed)
            while stop < whole and repeats[stop]:
                stop += 1
            if stop == start:
                closed.append(False)
                continue
            kept_back: Optional[bool] = (stop - start > 1 or self._is_most_of_a_text(sentences[start][1])
                                         or (reading == CUT_SHORT and start < read))
            if not kept_back and stop == whole and not finished:
                kept_back = undecided  # the repeat may go on in what has not arrived
            closed += [kept_back] * (stop - start)
        if len(closed) < len(sentences):
            closed.append(undecided if self._repeats(sentences[-1][1]) or not cut else False)
        return [(sentence_end, kept) for (sentence_end, _), kept in zip(sentences, closed)]

    def _add(self, words: List[str]) -> bool:
        if words:
            self._texts = [text for text in self._texts if text != words] + [words]
            self._repeat_of.clear()
        return bool(words)

    def _is_last_sentence(self, words: Sequence[str]) -> bool:
        if not words or not self._texts:
            return False
        return _same_share(words, self._texts[-1], len(self._texts[-1]) - len(words)) >= _SAME_SHARE

    def _repeats(self, words: Sequence[str]) -> bool:
        # One word alone ("Two:" before a statement) says nothing: it stands in almost any text.
        key = tuple(words)
        if key not in self._repeat_of:
            self._repeat_of[key] = len(words) > 1 and any(_stands_in(words, text) for text in self._texts)
        return self._repeat_of[key]

    def _is_most_of_a_text(self, words: Sequence[str]) -> bool:
        return any(len(words) >= _SAME_SHARE * len(text) and _stands_in(words, text) for text in self._texts)


def _sentences(spoken: str) -> List[Tuple[int, List[str]]]:
    """Where each sentence ends, and its words."""
    return [(match.end(), _words(match.group())) for match in _SENTENCE.finditer(spoken)]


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
