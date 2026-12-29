"""What the pass over a finished sitting is told of its messages (COACHING_PLATFORM_RFC §5.7;
`docs/05_building_blocks/coaching_learning/ENGINEERING.md`). Pure.

The model has the talk before it and not the numbers code knows its messages by, so each one it may quote is named by its number,
which is `FoldTurn.number` as it is, and its first words. Those the writer would refuse a quote of (`services/coaching/`) are not named:
the ones not typed, the ones of no sitting under reading, and the day's earlier words out of the archive.

What a lesson's messages do not prove is said beside them (`of_lessons`), by code and not in the standing text: in an
assessment a gap or a choice is a task whose answer is wanted evidence, and one reading may hold both.

Public interface:
    messages_index(talk, reading) -> str          a line a message, `number · "its first words"`; "" when none can be quoted
    of_lessons(numbers) -> str                    `numbers`: the turns that are a lesson's; "" for none
"""
from __future__ import annotations

from typing import Collection, List

from ...code_signal import signal_value
from ...coaching.api import FoldTalk, TalkReading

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


def messages_index(talk: FoldTalk, reading: TalkReading) -> str:
    return "\n".join(f"{turn.number} · {signal_value(turn.words)}" for turn in talk.turns
                     if turn.number in reading.numbers and turn.typed and turn.words.strip())
