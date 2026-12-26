"""What the task of a lesson's call says to the learner, in one place for its two writers: the tutor at the goodbye
(`lesson_texts.py`) and the fold after a silence (`fold_end.py`). Pure: stdlib only.

The learner has nothing but this text when they ring, so the way to ring and to send stands in it. Whether the lesson
counts with the call is no part of it: only the lesson's judge knows (`line_rule.owes_alone`), so each writer is told it
by code.

Public interface:
    CALL_WAY            how a lesson's call is made and sent, as fact
    CALL_TASK_SAYS      what the task says, what it leaves out, and why
"""
from typing import Final

CALL_WAY: Final[str] = (
    "They ring with the tutor's button, on the home screen of the iPhone app or among the call modes of the Cabinet in a "
    "browser; the plain call to Lelik knows nothing of the lesson. When it is over, one press on the call's own screen sends "
    "it to the project; Lelik sends it too when asked during the call, and for a week it can be sent from the Cabinet's Inbox")

CALL_TASK_SAYS: Final[str] = (
    "They see neither the sheet nor the plan, and the task is all they have when they ring. So it says whom they get and what "
    "they want from that person; how long it takes; when it is done; what Lelik works on with them after; and how to ring "
    f"and to send, short and by these facts, since the call is not sent from this chat: {CALL_WAY}. What the sheet looks for "
    "is met in the call alone: the task neither gives it nor hints at it, and a phrase to have ready is never one of those, "
    "since what is read a minute before is repeated and not recalled, and then the call shows nothing. Where the evening has "
    "something else worth having ready, two or three such phrases are named, to be looked at and then put away; where it has "
    "not, none are. The surprise stays out too: what somebody is warned of, they prepare")
