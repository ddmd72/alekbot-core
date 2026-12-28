"""The marks a reader makes of a sent call, one for each of the learner's answers (COACHING_PLATFORM_RFC §5.6.2). Pure.

After the call a strong model reads the talk whole and marks, for every answer, whether the learner followed what Lelik had
just said, how they said it, and their mistakes (`call_reading_texts.py` asks for it). The coach would otherwise learn of a
place that was not followed only when the review happened to write of it.

1. `answers_of` takes the talk from the call's kept file: each of the learner's lines, numbered in its order, with its place
   among them (`kept_call.learner_lines`, the text a run's file holds) and what Lelik had said before it. `numbered_talk` is
   what the reader is given. Nothing code wrote into the file is part of either: neither the lines of the call page nor the
   parts under the talk, the sheet and the task least of all, since they tell what the call was to show.
2. `read_marks` takes the answer whole or refuses it. An answer of the learner's the reader left out is `cannot_tell`.
3. Each `no` becomes evidence `learning:not_followed`, written by code (`TutorCallRecord.not_followed`). The words are found
   by their place and not by a search, since people say the same few words every time they do not follow.
4. All of them go with the review's task (`marks_sent`, `marks_from`) and stand in its header (`marks_in_review`), where they
   are one more reader's opinion. Marks too long to send are left out, for the review comes first.

`TRIES` and `READ_WAITS_S`: how often a call is read, and the waits before each later try. A later try writes the records
alone, as the review has run by then.

Public interface:
    CallAnswer(number, start, end, words, asked)    `asked`: Lelik's words before it, "" when he had said nothing yet
    Mark(number, followed, said, mistakes, helped)  `helped`: of an answer not followed, else ""
    answers_of(text) -> Tuple[CallAnswer, ...]
    numbered_talk(text) -> str
    replies_of(text) -> Tuple[str, ...]             all that Lelik said up to the first answer, then after each until the next
    read_marks(data, count) -> Tuple[Mark, ...]     `count`: how many answers the talk has. ValueError for any other shape
    marks_sent(marks) -> list                       as a task's payload carries them; [] when they are too long
    marks_from(value) -> Tuple[Mark, ...]           of that; () for any other shape
    marks_in_review(marks, text) -> str             model text for the review's header; "" for none
    ASKED_MAX, MARKS_MAX_BYTES, TRIES, READ_WAITS_S
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, Final, List, Optional, Sequence, Tuple

from ...code_signal import cut_at_word, signal_value
from ...voice_text_view import CALL_PAGE_LINE
from .call_pace import PACE_HEADING, PACES_HEADING
from .call_reading_texts import FOLLOWED, HELPED, SAID
from .tutor_call_review_texts import MUST_SAY_HEADING, SHEET_HEADING, TASK_HEADING, above

READ_WAITS_S: Final[Tuple[int, ...]] = (15 * 60, 45 * 60, 3 * 3600, 8 * 3600)
TRIES: Final[int] = len(READ_WAITS_S) + 1
ASKED_MAX: Final[int] = 300                  # of Lelik's words before a place: the field's own limit (`vocabulary.yaml`)
MARKS_MAX_BYTES: Final[int] = 60_000        # a task of the queue holds a megabyte: far under it, and more than any call's marks
NOT_FOLLOWED_MARK, CANNOT_TELL = "no", "cannot_tell"
_RULE, _SAID_LINE, _ASIDE = "\n---\n", "> ", "**Lelik**"
_FIELDS: Final = {"n", "followed", "helped", "said", "mistakes"}
_LINE_CAP, _MISTAKE_CAP = 60, 80            # characters of a line, and of one side of a mistake, in the review's header


@dataclass(frozen=True)
class CallAnswer:
    number: int
    start: int
    end: int
    words: str
    asked: str


@dataclass(frozen=True)
class Mark:
    number: int
    followed: str
    said: str = ""
    mistakes: Tuple[Tuple[str, str], ...] = ()
    helped: str = ""

    @property
    def not_followed(self) -> bool:
        return self.followed == NOT_FOLLOWED_MARK


def _talk(text: str) -> List[Tuple[bool, str]]:
    """The lines of the talk in order: whether the learner said it, and the words."""
    talk = above(text, MUST_SAY_HEADING, TASK_HEADING, SHEET_HEADING, PACE_HEADING, PACES_HEADING).partition(_RULE)[2]
    said: List[Tuple[bool, str]] = []
    for line in talk.split("\n"):
        if line.startswith(_SAID_LINE):
            said.append((True, line[len(_SAID_LINE):]))
        elif line.strip() and line.strip() != _ASIDE and not line.startswith(CALL_PAGE_LINE):
            said.append((False, line[1:] if line.startswith(("\\>", f"\\{CALL_PAGE_LINE}")) else line))
    return said


def answers_of(text: str) -> Tuple[CallAnswer, ...]:
    found: List[CallAnswer] = []
    place, asked = 0, ""
    for of_learner, words in _talk(text):
        if of_learner:
            found.append(CallAnswer(len(found) + 1, place, place + len(words), words, asked))
            place += len(words) + 1
        else:
            asked = words
    return tuple(found)


def replies_of(text: str) -> Tuple[str, ...]:
    said: List[List[str]] = [[]]
    for of_learner, words in _talk(text):
        if of_learner:
            said.append([])
        else:
            said[-1].append(words)
    return tuple("\n".join(lines) for lines in said)


def numbered_talk(text: str) -> str:
    lines, number = [], 0
    for of_learner, words in _talk(text):
        number += of_learner
        lines.append(f"LEARNER {number}: {words}" if of_learner else f"TUTOR: {words}")
    return "\n".join(lines)


def read_marks(data: Any, count: int) -> Tuple[Mark, ...]:
    """The answer checked entry by entry, one mark for each of the talk's `count` answers. The error names an entry and a
    field, never the learner's words."""
    if not isinstance(data, dict) or set(data) != {"answers"} or not isinstance(data["answers"], list):
        raise ValueError("the answer is one JSON object with the single key answers, a list")
    marks: Dict[int, Mark] = {}
    for n, item in enumerate(data["answers"], start=1):
        mark = _entry(f"entry {n}", item, count)
        if mark.number in marks:
            raise ValueError(f"entry {n}: the answer {mark.number} is marked already")
        marks[mark.number] = mark
    if count and not marks:
        raise ValueError("no answer of the learner is marked")
    return tuple(marks.get(n) or Mark(n, CANNOT_TELL) for n in range(1, count + 1))


def _entry(where: str, item: Any, count: int) -> Mark:
    if not isinstance(item, dict) or set(item) != _FIELDS:
        raise ValueError(f"{where} is an object with exactly the fields n, followed, helped, said, mistakes")
    if type(item["n"]) is not int or not 1 <= item["n"] <= count:       # bool is an int and no number
        raise ValueError(f"{where}: n is the number of an answer, 1 to {count}")
    for name, allowed in (("followed", FOLLOWED), ("helped", HELPED), ("said", SAID)):
        if item[name] not in allowed:
            raise ValueError(f"{where}: {name} is one of {', '.join(allowed)}")
    mistakes = _pairs(item["mistakes"])
    if mistakes is None:
        raise ValueError(f"{where}: mistakes is a list of pairs, their words and the right words")
    return Mark(item["n"], item["followed"], item["said"], mistakes, item["helped"] if item["followed"] == NOT_FOLLOWED_MARK else "")


def _pairs(value: Any) -> Optional[Tuple[Tuple[str, str], ...]]:
    if not isinstance(value, list) or not all(isinstance(p, list) and len(p) == 2 and all(isinstance(s, str) for s in p)
                                              for p in value):
        return None
    return tuple((" ".join(theirs.split()), " ".join(right.split())) for theirs, right in value)


def marks_sent(marks: Sequence[Mark]) -> List[List[Any]]:
    sent = [[m.number, m.followed, m.said, [list(pair) for pair in m.mistakes], m.helped] for m in marks]
    return sent if len(json.dumps(sent)) <= MARKS_MAX_BYTES else []         # the queue's own form: other letters are escaped


def marks_from(value: Any) -> Tuple[Mark, ...]:
    found: List[Mark] = []
    for item in value if isinstance(value, list) else ():
        if not isinstance(item, list) or len(item) != 5:
            return ()
        number, followed, said, pairs = item[0], item[1], item[2], _pairs(item[3])
        if (type(number) is not int or followed not in FOLLOWED or said not in (*SAID, "") or pairs is None
                or item[4] not in (*HELPED, "")):
            return ()
        found.append(Mark(number, followed, said, pairs, item[4]))
    return tuple(found)


_MARKS: Final[str] = (
    "Another reader has gone over the whole call before you and marked each answer of the learner's, so that no place they did "
    "not follow is passed over. The marks stand here by the number of the answer among the lines starting with >, each with "
    "the beginning of that line. They are that reader's opinion and may be wrong: weigh each against the call's text, and "
    "record nothing because a mark says so. That an answer was not followed is put on record by code; you write no evidence of "
    "it, and your answer and your notes may speak of it. The marks: ")
_FOLLOWED_WORDS: Final = {"yes": "followed", "after_help": "followed after help", "no": "not followed",
                          "cannot_tell": "cannot tell whether they followed"}


def _row(mark: Mark, words: str) -> str:
    parts = [_FOLLOWED_WORDS[mark.followed] + (f", what helped after it: {mark.helped}" if mark.helped else ""),
             f"said {mark.said}" if mark.said else "",
             *(f"mistake {signal_value(cut_at_word(theirs, _MISTAKE_CAP), _MISTAKE_CAP)}, right "
               f"{signal_value(cut_at_word(right, _MISTAKE_CAP), _MISTAKE_CAP)}" for theirs, right in mark.mistakes)]
    return f"{mark.number} {signal_value(cut_at_word(words, _LINE_CAP), _LINE_CAP)}: {', '.join(p for p in parts if p)}"


def marks_in_review(marks: Sequence[Mark], text: str) -> str:
    words = {a.number: a.words for a in answers_of(text)}
    rows = [_row(m, words[m.number]) for m in marks if m.number in words]
    return f"{_MARKS}{' · '.join(rows)}. " if rows else ""
