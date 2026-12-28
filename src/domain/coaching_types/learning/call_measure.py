"""A call that is a measure (COACHING_PLATFORM_RFC §5.6.2): a sample of what the learner does alone, which the course judges
from. Pure: stdlib.

A lesson's call teaches: the voice partner nudges, gives a word, mends a sentence. In a sample each of these would make
the answer his. So such a call's task carries a mark (`kept_call.CallTask.measure`), and the mark is read twice: by the
voice partner, whose block says it and whose task opens with the words that say so (`HEARD_ALONE`), and by the call's review, which then judges by the scale the
coach uses for the same sample in the chat. The scale is the coach's own text, which the review loads; it is never
written out here a second time.

| Measure | What it samples | The text with its scale |
|---|---|---|
| `intake` | how they speak before the course is planned | `coach-intake` |
| `check` | the check tasks a lesson's sheet looks for (`lesson_sheet.Sheet.measure`) | `coach-block-check` |
| `unit` | the final task of a unit whose lines have run | `coach-unit-end` |

Public interface:
    Measure                                         INTAKE, CHECK, UNIT
    HEARD_ALONE                                     model text: how the task of such a call opens in the call's block
    MEASURE_FRAMING                                 model text: what the mark means to the voice partner
    review_of_measure(measure, checks) -> str       model text: how the review of such a call judges; "" for no measure
"""
from __future__ import annotations

import json
from enum import Enum
from typing import Dict, Final, Optional, Sequence


class Measure(str, Enum):
    INTAKE = "intake"
    CHECK = "check"
    UNIT = "unit"


HEARD_ALONE: Final[str] = "To hear how the learner speaks on their own, without help: "
MEASURE_FRAMING: Final[str] = (
    "measure says that this call is there to hear how the learner speaks and not to teach: from what they do alone in the "
    "task the project decides what they are taught next, so a word, a form or a correction of yours would make the answer "
    "yours and the decision wrong. Nudges, models and corrections wait for another call. When they did "
    "not follow you, say your question once more in simpler words, those the step gives when it gives some, and then once in "
    "easier words of your own; then go on. Never translate, also where talk or how_to_talk speaks of their own language; offer "
    "no answers to choose from; do not finish their sentence or say it back put right. When they break off in the middle, give "
    "back their last word or a short sound, and ask nothing new. Leave their mistakes unmended, and let them search, go round "
    "a word or leave it. "
    "Tell them once, as it begins, that this one is theirs to do alone, so that your holding back is not taken for coldness. ")

_SKILLS: Final[Dict[Measure, str]] = {Measure.INTAKE: "coach-intake", Measure.CHECK: "coach-block-check",
                                      Measure.UNIT: "coach-unit-end"}
_JUDGED: Final[Dict[Measure, str]] = {
    Measure.INTAKE: "how the learner speaks before the course is planned. Judge the call as a whole: record what "
                    "came of it as that text asks for a speaking sample, and say in the note of the sample the "
                    "half-level their speech held at and what in it showed that, since the coach makes the level "
                    "of speaking from these notes. The task says in its steps what they were to do. Each that they "
                    "really tried is also a learning:can_do_attempt, by the id of the can-do of speaking in "
                    "client/programme-items/ that comes nearest at that half-level, not_done too; one with no "
                    "can-do near it, or that never came up, gets none. Judge each by what Lelik really told them: a fact of the "
                    "task that he left out is no miss of theirs, telling them the situation is no help with the "
                    "answer, also where their own sentence uses the words he told it in, and only his line said back is "
                    "no answer; with_help is only for help he gave; where so much was left out that the answer "
                    "shows nothing of the can-do, it gets none. These tell the lessons what to practise "
                    "and do not make the level: such a mark rests on a few sentences, "
                    "the level on all of the call. No word or phrase is kept from "
                    "this call, since lessons have not begun. Your answer says one thing they managed on their own and "
                    "stops there: it explains no mistake and gives nothing to try, since this call only finds out, "
                    "and it names no level: they hear it when all their calls are in. ",
    Measure.CHECK: "the call was there to do its check_tasks. Each of them that was held gets its "
                   "learning:check_task, with the score and max of that text's bands, beside the other evidence; one the "
                   "call never came to gets nothing. ",
    Measure.UNIT: "the final task of the unit whose lines have run. Record it as a learning:task_step, with the help that "
                  "text judges by, beside the other evidence. ",
}


def review_of_measure(measure: Optional[Measure], checks: Sequence[str] = ()) -> str:
    if measure is None:
        return ""
    named = f"The check_tasks: {json.dumps(list(checks), ensure_ascii=False)}. " if checks else ""
    return (f"This call's task was a measure: {_JUDGED[measure]}{named}"
            f"The scale is the one the coach judges the same sample by in the chat, so load the {_SKILLS[measure]} skill too, "
            "and take from it how a sample is judged and nothing else: the step it belongs to, its decision and its exit "
            "stay with the coach, who takes them in the chat from what you record here. Lelik was asked to give no help "
            "in the task; where he gave some all the same, what rests on it is with_help. ")
