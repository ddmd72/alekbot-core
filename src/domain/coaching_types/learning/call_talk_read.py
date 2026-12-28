"""A sent call as the talk its bricks are read from (COACHING_PLATFORM_RFC §5.6.2; `docs/05_building_blocks/coaching_learning/ENGINEERING.md`).
Pure.

What the words of a finished meeting show of each form and phrase is read, judged and counted by one set of rules
(`talk_list.py`, `talk_answer.py`, `fold_bricks.py`, `brick_label.py`). A call goes through the same, as a talk of its own:

- **Its turns** are the learner's answers, by the numbers the reader sees (`call_marks.numbered_talk`); what Lelik said after one, up
  to the next, is the answer to it, and turn 0 holds what he said before the first. Before them stand the chat's turns of that
  day up to the call, under numbers below 0. So the rule of what could have been read holds as it stands: every line of Lelik's
  stands on the learner's screen, and what the coach put right in the chat an hour before is not theirs either. A call broken off and
  dialled again is two calls, so the earlier calls of that day stand among those turns, each at its beginning.
- **The records of an answer** are those that quote its words in the call's file, by their place.
- **All of it is one day**, the course's day of the call, seen from its beginning (`services/coaching/day_talk.py` sees to that).

A place in the file is a place in the learner's lines alone (`kept_call.learner_lines`), which is what a run's file holds.

Public interface:
    SPEAKING
    read_for_bricks(text) -> bool                       whether the kept file `text` is of a call of the intake with an answer in it
    EarlierCall(path, text, at)                         another call of that day, which began `at`, before this one
    call_talk(day, path, text, on, at, earlier=()) -> FoldTalk      `day`: the chat of the day before the call, beside the records; `on`: the
                                                        course's day of the call; `at`: when it began
    answers_in(text) -> FrozenSet[int]                  the numbers of the learner's answers
    place_of(text, number, quote) -> (start, end, words) | None      where the quote stands in the learner's lines; None: not there, or twice
    request_text(language, bricks, talk, text) -> str   what the reader is given
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Dict, Final, FrozenSet, List, Optional, Sequence, Tuple

from ...coaching.api import EvidenceRecord, FoldTalk, FoldTurn, find_quote
from .call_marks import answers_of, numbered_talk, replies_of
from .call_measure import Measure
from .kept_call import task_of
from .vocabulary import ERROR, VERDICT

SPEAKING: Final[str] = "speaking"
_EARLIER: Final[str] = "earlier call: "         # the id of a turn of one


@dataclass(frozen=True)
class EarlierCall:
    """See the module docstring."""

    path: str
    text: str
    at: datetime


def read_for_bricks(text: str) -> bool:
    task = task_of(text)
    return task is not None and task.measure is Measure.INTAKE and bool(answers_of(text))


def answers_in(text: str) -> FrozenSet[int]:
    return frozenset(a.number for a in answers_of(text))


def _said(text: str, at: datetime, id_: str = "") -> List[FoldTurn]:
    replies = replies_of(text)
    return [FoldTurn(0, id_, at, answer=replies[0]),
            *(FoldTurn(a.number, id_, at, words=a.words, answer=replies[a.number]) for a in answers_of(text))]


def call_talk(day: FoldTalk, path: str, text: str, on: date, at: datetime, earlier: Sequence[EarlierCall] = ()) -> FoldTalk:
    answers, said = answers_of(text), _said(text, at)
    before = sorted((*day.turns, *(turn for call in earlier for turn in _said(call.text, call.at, f"{_EARLIER}{call.path}"))), key=lambda t: t.at)
    chat = [replace(turn, number=n - len(before)) for n, turn in enumerate(before)]
    of_call = [e for e in day.evidence if e.source.file == path and e.evidence_kind in (VERDICT, ERROR)]
    held: Dict[int, Tuple[EvidenceRecord, ...]] = {
        a.number: tuple(e for e in of_call if e.source.span is not None and e.source.span[0] < a.end and a.start < e.source.span[1])
        for a in answers}
    turns = (*chat, *said)
    return replace(day, turns=turns, days={turn.number: on for turn in turns}, on_record={n: es for n, es in held.items() if es},
                   since_day=None, of_files=(), quiet=False)


def place_of(text: str, number: int, quote: str) -> Optional[Tuple[int, int, str]]:
    answer = next((a for a in answers_of(text) if a.number == number), None)
    found = find_quote(answer.words, quote) if answer is not None else ""
    if answer is None or isinstance(found, str):
        return None
    return answer.start + found.start, answer.start + found.end, found.text


def request_text(language: str, bricks: str, talk: FoldTalk, text: str) -> str:
    chat: List[str] = []
    calls: List[str] = []
    for turn in talk.turns:
        if turn.number < 0:
            called = turn.id.startswith(_EARLIER)
            lines, other = (calls, "Lelik") if called else (chat, "coach")
            lines += [f"{who}: {words.strip()}" for who, words in (("learner", turn.words), (other, turn.answer)) if words.strip()]
    return "\n\n".join((f"The language: {language or 'not named'}", f"# The bricks\n{bricks}",
                        *(["# The chat of that day, before the call\n" + "\n\n".join(chat)] if chat else []),
                        *(["# What was said in an earlier call of that day\n" + "\n".join(calls)] if calls else []),
                        f"# The call\n{numbered_talk(text)}"))
