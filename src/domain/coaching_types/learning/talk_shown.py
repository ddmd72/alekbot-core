"""A finished sitting's talk as its reader sees it (COACHING_PLATFORM_RFC §5.7; `docs/05_building_blocks/coaching_learning/ENGINEERING.md`).
Pure.

Each message stands under its number and who said it. A message and the answer to it are one turn and share the number, so a quote's
`m` is a `FoldTurn.number` as it is. Beside "learner" stands what forbids a quote: that the words were not typed, and that they are not of
this sitting. The writer checks both again (`services/coaching/`); said here, the model does not spend its two quotes on them. The day's
earlier words out of the archive (a turn with no id) are not shown: they are for the code that asks what was read before.

Public interface:
    talk_text(talk, reading) -> str
"""
from __future__ import annotations

from ...coaching.api import FoldTalk
from ...coaching.extension.fold import TalkReading

NOT_TYPED, NOT_OF_IT = "not typed", "not of this sitting"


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
