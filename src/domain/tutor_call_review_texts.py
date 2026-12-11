"""The text code hands to the run a tutor call sent to its Learning project starts (the "to the project" button, alek-ops
`designs/learning_type_build_plan.md` §2.7): the alert frame and the TurnEvent header. Pure: stdlib only.

Model-read text. The alert frame is the run's own message (`[System: ...]`, kept in the project's history and sent
again on later turns), so it names only what started the run and where the call's file is kept, for a later turn to
open. The event header, keyed for this run alone, says what the run is, how the file's lines read and which skill to
work by; the event's lines are the file itself, so the run needs no read round. The file's layout is
`call_text_markdown`'s.

Public interface:
    TUTOR_CALL_ORIGIN, TUTOR_CALL_RUN_ORIGIN       `notify`'s origin_detail and the run's `run_origin`
    CALL_REVIEW_SKILL
    alert_frame(path) -> str                       path: the workspace path of the kept file, "" when it was not kept
    event_header(path) -> str
"""
from __future__ import annotations

from typing import Final

from .call_text_markdown import NOTE_LABEL

TUTOR_CALL_ORIGIN: Final[str] = "tutor_call"
TUTOR_CALL_RUN_ORIGIN: Final[str] = f"background:{TUTOR_CALL_ORIGIN}"
CALL_REVIEW_SKILL: Final[str] = "lang-call-review"


def alert_frame(path: str) -> str:
    """The run's stored message: the learner sent a call; where its file is kept, when it is."""
    kept = f", and its file is kept as workspace:{path}" if path else ""
    return f"The learner sent a voice lesson with Lelik to this project{kept}; the call is in the event below."


def event_header(path: str) -> str:
    """The keyed header over the file's lines."""
    kept = (f" and kept as workspace:{path}, where a later turn can open it" if path
            else "; it could not be kept in the workspace, so this event is the only copy a run sees")
    return (
        "This run was started by the learner: after a voice lesson with Lelik, the voice tutor bound to this project, "
        "they pressed the button on the call page that sends the whole call to this project. The call's text was "
        f"posted in this channel as a file{kept}. The lines below are that file, whole and verbatim, so nothing needs "
        "to be opened in this run. After the title and the call's time span, a line starting with > is what the "
        "learner said and the line under it is Lelik's reply; a block under **Lelik** is a question the learner put to "
        f"Lelik aside and his answer; a line starting with {NOTE_LABEL} is a private note Lelik wrote during the "
        f"call for this project, which the learner never heard. Load the {CALL_REVIEW_SKILL} skill with use_skill and "
        "work by it. The learner reads your answer in this channel.")
