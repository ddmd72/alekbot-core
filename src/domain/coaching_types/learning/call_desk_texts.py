"""Model texts of what the review of a sent call is answered with (COACHING_PLATFORM_RFC §5.6.2; `call_desk.py`). Pure:
stdlib only. As in the lesson's own texts (`lesson_texts.py`), what was written is said to be written before anything that
was refused, and a refusal names the call that does what was meant.

Public interface:
    CALL_*, call_*
"""
from typing import Final

CALL_COURSE_WENT_ON: Final[str] = (
    " The course does not stand on this call's line now, so the next_line you named was left out: a call moves the course "
    "from its own line alone, never back and never past a lesson not held.")
CALL_MESSAGE_NOT_KEPT: Final[str] = (
    " The homework message could not be kept, so nobody will post it: put it at the end of your answer to the learner, and "
    "send close again with homework.")
CALL_WHY: Final[str] = "the learner did the line's task in a call and sent it"
CALL_RESULT_WHY: Final[str] = "the call holds a sample of the learner's speech"
CALL_TASK_WHY: Final[str] = "the review said how the call's task went"
CALL_TASK_KEPT: Final[str] = " How the call's task went is kept with the call."
CALL_HAS_NO_TASK: Final[str] = ("this call was given no task of a lesson line, so it was practice, and practice is no "
                                "lesson; its evidence is what the course keeps of it")
CALL_KEEPS_NO_PLAN: Final[str] = " The lesson_plan was not kept: the call is over, and it changes no lesson's plan."
CALL_OPENS_NONE: Final[str] = ("a call that was sent is over, so no lesson is opened for it: send close, with line_ran, and "
                               "the call's lesson is written whole")


def call_held_already(count: int) -> str:
    """Pieces of evidence an earlier review of the same call wrote before it failed."""
    many = count > 1
    return (f"{count} piece{'s' if many else ''} of it {'are' if many else 'is'} on record already from an earlier review of "
            f"this call, and {'are' if many else 'is'} not written again: that judgement stands.\n")


def call_other_day(day: str) -> str:
    return f"this run records the call of {day} alone; leave day out"


def call_other_line(line: str, named: str) -> str:
    return (f"the call was given the task of {line}, so it can be the lesson of that line alone, and not of {named}; leave "
            "line out")


def call_fed_open(line: str) -> str:
    """The line's lesson is open in the chat: the call's evidence is in it, and the call does not close it."""
    return (f"It counts for the lesson on {line} that is open in the chat. That lesson is closed there, when it ends, "
            "and not by the call.")


def call_beside_open(line: str) -> str:
    return f" Today's lesson on {line} is still open in the chat, and is closed there."


def call_recorded(line: str) -> str:
    return (f"The call was given the task of {line}. If the task was held in the call, send close with line_ran, and the "
            "call is on record as a lesson of that line, resting on this evidence.")


CALL_RECORDED_ALONE: Final[str] = "The call was given no task of a lesson line, so its evidence stands on no lesson."
