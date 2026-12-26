"""Model texts of what the review of a sent call is answered with (COACHING_PLATFORM_RFC §5.6.2; `call_desk.py`). Pure:
stdlib only. As in the lesson's own texts (`lesson_texts.py`), what was written is said to be written before anything that
was refused, and a refusal names the call that does what was meant.

Public interface:
    CALL_*, LESSON_SHORT, call_*, sheet_not_taken(reason), lesson_lacks(ids), lesson_done(next_line)
"""
from typing import Final, Optional, Sequence

CALL_WHY: Final[str] = "the call this lesson owed was reviewed"
CALL_RESULT_WHY: Final[str] = "the call holds a sample of the learner's speech"
CALL_TASK_WHY: Final[str] = "the review said whether what the call was for came up"
CALL_RECORDED_ALONE: Final[str] = ("The call is of no lesson, so no lesson is written or judged by it: its evidence is what "
                                   "the course keeps of it.")
CALL_KEEPS_NO_PLAN: Final[str] = " The lesson_plan was not kept: the call is over, and it changes no lesson's plan."
CALL_LEAVES_THE_EVENING: Final[str] = (" The homework and the next_line you named were not kept: they are the evening's own, "
                                       "and a call says nothing of them.")
CALL_SHEET_NOT_KEPT: Final[str] = " The call_sheet was not kept: the lesson's call is in, so no other waits for it."
CALL_SHEET_LATER: Final[str] = (" The call_sheet was not kept: the lesson has a sheet written since this call began, with the task the "
                                "learner was given for it, and that one stands.")
CALL_OPENS_NONE: Final[str] = ("a call that was sent is over, so no lesson is opened for it: send close, with line_ran, and "
                               "the call counts for the lesson it is of")
CALL_SAY_IT_CAME_UP: Final[str] = ("say line_ran: yes when what the sheet's call_gives names came up in the call, however well "
                                   "it went, and cut_short when it never came up; without it the lesson goes on waiting for a "
                                   "call that was held")
CALL_LESSON_OPEN: Final[str] = " That lesson is still open in the chat, and it is closed there and not by the call."
LESSON_SHORT: Final[str] = (" The lesson stays as the evening left it, its line not run to its end, and a later lesson takes "
                            "the line up.")


def _lesson(line: str, day: str) -> str:
    return f"the lesson on {line} of {day}"


def call_held_already(count: int) -> str:
    """Pieces of evidence an earlier review of the same call wrote before it failed."""
    many = count > 1
    return (f"{count} piece{'s' if many else ''} of it {'are' if many else 'is'} on record already from an earlier review of "
            f"this call, and {'are' if many else 'is'} not written again: that judgement stands.\n")


def call_other_day(day: str) -> str:
    return f"this run records the call of {day} alone; leave day out"


def call_other_line(line: str, named: str) -> str:
    return f"the call opened with the sheet of a lesson on {line}, so it counts for that lesson and not for {named}; leave line out"


def call_recorded(line: str) -> str:
    return (f"The evidence is kept, and the lesson on {line} is not judged by it yet: when everything of the call is recorded, "
            "send close with line_ran.")


def call_came_up(line: str, day: str) -> str:
    return f"What the call was for came up, so the call of {_lesson(line, day)} is in."


def call_did_not(line: str, day: str, new_sheet: bool, later: bool = False) -> str:
    """`new_sheet`: the review gave a smaller one for what is missing; `later`: the lesson has one written since the call began."""
    waits = ("The sheet written since this call began waits for the next one." if later else
             "The sheet you gave takes the place of the one before and waits for a short call." if new_sheet else
             "The same sheet waits for the next call; to have only what is missing asked, send close once more with a small "
             "call_sheet for it.")
    return (f"What the call was for did not come up, so {_lesson(line, day)} does not count yet. What the learner answered "
            f"in the call is kept with it. {waits}")


def call_in_already(line: str, day: str) -> str:
    return f"The call of {_lesson(line, day)} was in already, and stays in."


def call_lesson_gone(line: str) -> str:
    return (f"The lesson on {line} that this call is of is not found on record, so nothing was judged by the call; its evidence "
            "is kept, and there is nothing to send again.")


def sheet_not_taken(reason: str) -> str:
    return (f"the call_sheet was not taken: {reason}. Send the close again with it put right, or without one, and the same "
            "sheet waits again")


def lesson_lacks(ids: Sequence[str]) -> str:
    """The things of the lesson's line that no evening and no call has an answer to."""
    many = len(ids) > 1
    return (f" The lesson stays partial: {', '.join(ids)} of its line {'have' if many else 'has'} no answer yet, and a later "
            f"lesson of the line asks {'them' if many else 'it'}.")


def lesson_done(next_line: Optional[str]) -> str:
    """`next_line`: the line the course went on to, "" when that was the unit's last; None: the course did not move."""
    if next_line is None:
        return " That lesson is done."
    return " That lesson is done, and " + (f"the course goes on to {next_line}." if next_line else
                                           "it was the last line of the unit.")
