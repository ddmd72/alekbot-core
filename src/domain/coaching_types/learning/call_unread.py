"""The coach's line about a sent call that was not read (COACHING_PLATFORM_RFC §5.6.2). Pure.

A call's review is tried a bounded number of times (`tutor_call_review_task.py`). When it fails for good code leaves a mark
of its own in the course's evidence, `learning:call_unread`, dated by the call's day and quoting the call's file, and the
chat's summary says so in one line: what the learner said there may be missing from everything the coach judges by, and
nothing else would tell. Code tells the learner nothing: the coach says it with his next turn, so the line carries what
can still be done. The text is kept, and he can read it when the learner wants; what he reads so is no evidence of speech
(only a review's run may quote a call), so a new call is what the course can count. The line stands for the kernel's
recent days, or until a call of a later day is read after the mark: one read before it does not count, since a call may
wait for days in the learner's inbox and be sent after a later one. While it stands the coach may have said it already,
in a conversation he no longer sees, and the line allows for that.

Public interface:
    unread_call(facts, run_kind) -> str
    UNREAD_CALL                             the summary's section
"""
from __future__ import annotations

from datetime import timedelta
from typing import Final

from ...coaching.api import RECENT_DAYS, Facts, SummarySection
from .vocabulary import CALL_RESULT, CALL_UNREAD

UNREAD_BUDGET: Final[int] = 800
_CHAT = "chat"                      # the kernel's run kind, as `render` receives it


def unread_call(facts: Facts, run_kind: str) -> str:
    mark, read = facts.latest_evidence.get(CALL_UNREAD), facts.latest_evidence.get(CALL_RESULT)
    if run_kind != _CHAT or mark is None or mark.envelope.on < facts.day - timedelta(days=RECENT_DAYS):
        return ""
    if read is not None and read.envelope.on > mark.envelope.on and read.envelope.at > mark.envelope.at:
        return ""
    return (f"- The call of {mark.envelope.on.isoformat()} was not read to its end: its review failed, and is not tried again. "
            "What of it is on record stands; the rest, and an answer to the learner, are missing, and only you can tell them. "
            "Unless you have told them already, say so once, in a sentence, and what can be done: the call's text is kept, "
            f"and when they want, you read it and answer them about it (workspace:{mark.source.file}); how they speak is "
            "judged from the next call they send.")


UNREAD_CALL: Final[SummarySection] = SummarySection("learning:call_unread", UNREAD_BUDGET, unread_call, inside=True)
