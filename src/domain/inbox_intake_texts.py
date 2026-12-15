"""Every word the owner inbox's intake door (`/inbox-mcp`, its one tool `put_record`) says to a client: the server
instructions, the tool and parameter descriptions, and the closed set of answers.

Code constants, shipped by deploy, as the facts tool's texts (`memory_search_texts.py`). The memory inbox keeps its texts
in Firestore tokens by the choice of its RFC (as the drive and tasks connectors), not by a repo rule; the door's answers
are a closed set that code matches and tests pin, so they live with the code that gives them. A changed description
reaches a claude.ai connector only after it is removed and added again (it caches `tools/list`).

The tool description explains first (what the tool feeds, what happens to a record, why it reads nothing) and then
gives the rules; each box adds its own record format (`InboxIntakeSpec.format_text`). No examples. The answers carry no
record content, no id of any record and no exception text: one fixed line per record, numbered by its position in the
call, or one fixed line for the whole call (`call_answer`). Pure.

Public interface:
    TOOL, PARAM, INSTRUCTIONS, RECORDS_FIELD_TEXT, ANSWER_TEXTS
    tool_description(specs) -> str
    record_answers(answers) -> str
    call_answer(answer) -> str
"""
from typing import Mapping, Sequence

from .owner_inbox_intake import InboxIntakeSpec, IntakeAnswer

TOOL = "put_record"
PARAM = "records"

INSTRUCTIONS = (
    "This server is a write-only door into one inbox of the user's personal assistant. The user approved this "
    "connection for exactly one inbox; put_record stores records there and reads nothing back."
)

_DESCRIPTION = (
    "Puts records into one inbox of the user's personal assistant, which keeps what reaches the user from outside "
    "their chats until the assistant goes through it with them. The user approved this connection for exactly one "
    "inbox when they connected it: every record sent here lands in that inbox and nowhere else, so no argument names "
    "an inbox. A record is one thing your source knows about, in the inbox's format below; the assistant treats it as "
    "data from outside, never as the user's own words. The tool only puts: it reads nothing, and it tells nothing about "
    "what the inbox already holds. Its answer gives one line per record, in the order sent, each one of: accepted (it "
    "is stored); duplicate (this connection already sent a record with the same source_id; nothing is stored, which is "
    "how a resend after a lost answer stays harmless); limit (a cap on records per call or per day is reached; nothing "
    "is stored, send it again later); refused (the record does not have the inbox's format; nothing is stored, a resend "
    "unchanged is refused again); error (it could not be stored now; send it again later). So give every record your "
    "own stable id as source_id and send it once. One answer line for the whole call means the call itself was refused "
    "or failed, and nothing from it was stored."
)

RECORDS_FIELD_TEXT = (
    "The records to put: a list of objects, one per record, in the format of the inbox this connection was approved "
    "for (described in the tool's description)."
)

ANSWER_TEXTS: Mapping[IntakeAnswer, str] = {
    IntakeAnswer.ACCEPTED: "accepted: stored in the inbox.",
    IntakeAnswer.DUPLICATE: "duplicate: this connection already sent a record with this source_id; nothing was stored.",
    IntakeAnswer.LIMIT: "limit: a cap on records per call or per day is reached; nothing was stored; send it later.",
    IntakeAnswer.REFUSED: "refused: not a record this connection may put into its inbox; nothing was stored.",
    IntakeAnswer.ERROR: "error: it could not be stored now; send it again later.",
}


def tool_description(specs: Sequence[InboxIntakeSpec]) -> str:
    """The description: what the tool is for and its rules, then each box's record format and per-call cap."""
    parts = [_DESCRIPTION]
    for spec in specs:
        parts.append(f"{spec.format_text} At most {spec.caps.per_call} records per call.")
    return "\n\n".join(parts)


def record_answers(answers: Sequence[IntakeAnswer]) -> str:
    """One numbered fixed line per record, in the order sent."""
    return "\n".join(f"{number}. {ANSWER_TEXTS[answer]}" for number, answer in enumerate(answers, start=1))


def call_answer(answer: IntakeAnswer) -> str:
    """The one fixed line of a call refused or failed as a whole."""
    return ANSWER_TEXTS[answer]
