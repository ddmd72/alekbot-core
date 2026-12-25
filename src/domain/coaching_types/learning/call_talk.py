"""How Lelik talks in a call of a course (COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain.

The voice partner has nothing of the course but the call's block, and a stage's name does not tell him how long a sentence
this learner can follow tonight. So every call of a course is given a way of talking, in two parts:

- **`talk`**, words for him: how long a sentence may be, whether new words come in, how much of the learner's own language
  he uses, how hard he presses.
- **`pace`**, one of `PACES`, which code can read as well as he can: how fast he speaks the language being learnt.

The coach writes both beside a plan line's scene, its `call` or its `practice`, from the learner as heard so far. Either may be missing: the line has
no scene, its plan is older than these fields or was saved with the gap its answer named, or the call is of no line. Code
then fills it in, and a call without a way of talking does not exist.

- The words are the stage's, with the learner's own wishes named as what comes first.
- The pace is the first of these that is known (`call_course.py` finds the first two):
  1. the one the learner last asked for in a call themselves (`learning:call_pace`), so that nobody has to ask twice;
  2. the one their level starts at (`LEVEL_PACE`, a product rule): the lower of listening and speaking;
  3. the one their stage starts at. A stage spans more than one level, so it takes the slowest of them:

     | Stage | Levels it spans (the packs' course map) | Pace |
     |---|---|---|
     | `learning-words` | A1 | `very_slow` |
     | `learning-sentences` | A1, A2 | `very_slow` |
     | `learning-grammar` | A2, B1 | `slow` |
     | `learning-independent` | B1 and up | `unhurried` |

  4. `very_slow`.

Public interface:
    CALL_MAX, GIVES_MAX, TALK_MAX           characters of a plan line's scene (`call`, `practice`), of its `call_gives` and
                                            of its `talk` (`coaching/vocabulary.yaml`)
    PACES                                   the paces a plan line may name, from the slowest up
    LEVEL_PACE                              level -> pace;  level_pace(levels) -> Optional[VoicePace], of the lowest
    STAGE_TALK                              stage -> CallTalk, what code fills in; UNKNOWN_STAGE_TALK with no stage
    CallTalk(words, pace)
    pace_of(value) -> Optional[VoicePace]
    call_talk(stage, words="", pace=None, wishes=False, known=None) -> CallTalk
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Iterable, Mapping, Optional, Tuple

from ...code_signal import cut_at_word
from ...voice_pace import VoicePace

CALL_MAX: Final[int] = 2000
GIVES_MAX: Final[int] = 300
TALK_MAX: Final[int] = 300
PACES: Final[Tuple[VoicePace, ...]] = (VoicePace.VERY_SLOW, VoicePace.SLOW, VoicePace.UNHURRIED, VoicePace.NATURAL)
# The values of `learning:level`, from the lowest up.
LEVEL_PACE: Final[Mapping[str, VoicePace]] = {
    "pre_A1": VoicePace.VERY_SLOW, "A0": VoicePace.VERY_SLOW, "A1": VoicePace.VERY_SLOW,
    "A1+": VoicePace.SLOW, "A2": VoicePace.SLOW, "A2+": VoicePace.SLOW,
    "B1": VoicePace.UNHURRIED, "B1+": VoicePace.UNHURRIED,
    "B2": VoicePace.NATURAL, "B2+": VoicePace.NATURAL, "C1": VoicePace.NATURAL, "C2": VoicePace.NATURAL,
    "C2+": VoicePace.NATURAL, "beyond": VoicePace.NATURAL,
}


@dataclass(frozen=True)
class CallTalk:
    words: str
    pace: VoicePace


# The speed is `pace`'s alone, never the words': the coach may have written the one and not the other.
_OWN_LANGUAGE = "their own language for one short sentence, when a second, simpler try was not understood"
STAGE_TALK: Final[Mapping[str, CallTalk]] = {
    "learning-words": CallTalk(
        "a few words to a sentence, one question at a time and time to answer it; words they know already, none new beyond "
        f"what the call itself brings; {_OWN_LANGUAGE}; do not press, one word is a whole answer.", VoicePace.VERY_SLOW),
    "learning-sentences": CallTalk(
        "short sentences in plain order, one question at a time; hardly a new word beyond what the call itself brings; "
        f"{_OWN_LANGUAGE}; press a little, for a simple sentence where one word came.", VoicePace.VERY_SLOW),
    "learning-grammar": CallTalk(
        "one clause to a sentence, of what was and what will be too; a new word now and then, where the talk makes it "
        f"plain; {_OWN_LANGUAGE}; press for a reason or a detail after a short answer.", VoicePace.SLOW),
    "learning-independent": CallTalk(
        "sentences as long as in life, and the words people really use; their own language only when they ask for it; press "
        "as life does: disagree, ask why, do not settle for a short answer.", VoicePace.UNHURRIED),
}
UNKNOWN_STAGE_TALK: Final[CallTalk] = CallTalk(
    "begin with a few words to a sentence and one question at a time, then go by "
    f"what you hear, longer and richer only as far as they come along; {_OWN_LANGUAGE}; do not press.", VoicePace.VERY_SLOW)
_WISHES_FIRST = "their own wishes first; for the rest, "


def pace_of(value: Any) -> Optional[VoicePace]:
    """The pace a plan line names; None for none, and for a name this code does not know."""
    return next((pace for pace in PACES if pace.value == value), None)


def level_pace(levels: Iterable[str]) -> Optional[VoicePace]:
    """The pace the lowest of `levels` starts at; None when none is known."""
    return min((LEVEL_PACE[level] for level in levels if level in LEVEL_PACE), key=PACES.index, default=None)


def call_talk(stage: str, words: str = "", pace: Optional[VoicePace] = None, wishes: bool = False,
              known: Optional[VoicePace] = None) -> CallTalk:
    """`words` and `pace` as the coach wrote them, each filled in where it is missing: the words from `stage`, the pace from
    `known`, what the course knows of it, else from `stage`; `wishes`: whether the learner has any, which the filled-in
    words then put first."""
    of_stage = STAGE_TALK.get(stage, UNKNOWN_STAGE_TALK)
    return CallTalk(cut_at_word(words, TALK_MAX) or (_WISHES_FIRST if wishes else "") + of_stage.words,
                    pace or known or of_stage.pace)
