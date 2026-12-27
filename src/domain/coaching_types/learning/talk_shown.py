"""A finished sitting's talk as its reader sees it (COACHING_PLATFORM_RFC §5.7; `docs/05_building_blocks/coaching_learning/ENGINEERING.md`).
Pure.

Each message stands under its number and who said it. A message and the answer to it are one turn and share the number, so a quote's
`m` is a `FoldTurn.number` as it is. Beside "learner" stands what forbids a quote: that the words were not typed, and that they are not of
this sitting. The writer checks both again (`services/coaching/`); said here, the model does not spend its two quotes on them. The day's
earlier words out of the archive (a turn with no id) are not shown: they are for the code that asks what was read before.

What a lesson's messages do not prove is said beside the talk (`of_lessons`), by code and not in the reader's standing prompt: in an
assessment a gap or a choice is a task whose answer is wanted evidence, and one reading may hold both.

Public interface:
    talk_text(talk, reading) -> str
    of_lessons(numbers) -> str                    `numbers`: the turns that are a lesson's; "" for none
"""
from __future__ import annotations

from typing import Collection, List

from ...coaching.api import FoldTalk, TalkReading

NOT_TYPED, NOT_OF_IT = "not typed", "not of this sitting"


_OF_LESSONS = (
    "# What is of a lesson\nThe learner's messages {which} were written in a lesson. There much is said right after the form was "
    "explained, or chosen from forms on offer, or put into a gap. That shows the exercise was followed, not that the brick is there, so "
    "in these messages it is no evidence for `right`; a mistake there is still a mistake.")


def of_lessons(numbers: Collection[int]) -> str:
    runs: List[List[int]] = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    which = ", ".join(str(a) if a == b else f"{a} to {b}" for a, b in runs)
    return _OF_LESSONS.format(which=which) if runs else ""


def talk_text(talk: FoldTalk, reading: TalkReading) -> str:
    said = []
    for turn in talk.turns:
        if not turn.id:
            continue
        outside = turn.number not in reading.numbers
        if turn.words.strip():
            marks = [NOT_TYPED] * (not turn.typed) + [NOT_OF_IT] * outside
            said.append(f"[{turn.number}] learner{f' ({', '.join(marks)})' if marks else ''}:\n{turn.words.strip()}")
        if turn.answer.strip():
            said.append(f"[{turn.number}] tutor{f' ({NOT_OF_IT})' if outside else ''}:\n{turn.answer.strip()}")
    return "\n\n".join(said)
