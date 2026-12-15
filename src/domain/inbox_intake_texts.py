"""Every word the owner inbox's intake door (`/inbox-mcp`, its one tool `send`) says to a client: the server
instructions, the tool and parameter descriptions, and the closed set of answers.

Code constants, shipped by deploy, as the facts tool's texts (`memory_search_texts.py`). The memory inbox keeps its texts
in Firestore tokens by the choice of its RFC (as the drive and tasks connectors), not by a repo rule; the door's answers
are a closed set that code matches and tests pin, so they live with the code that gives them. A changed description
reaches a claude.ai connector only after it is removed and added again (it caches `tools/list`).

The tool description explains first (the inbox is a mailbox: what it is for, that the content is free and sorted later,
duplicates included, that nothing is read back), then each box's purpose, the attachment kinds it accepts and the
formats it recommends with their reasons, then what must never be sent (why, then the rule, then that the inbox masks
the full numbers it finds), then the envelope's form, its limits and the answers. No examples. The answers carry
nothing that was sent and nothing about stored items: one fixed line per envelope, numbered by its position in the call
(a refusal names its reason, an accepted envelope whose full number was masked says so), or one fixed line for the
whole call (`call_answer`). Pure.

Public interface:
    TOOL, PARAM, INSTRUCTIONS, ENVELOPES_FIELD_TEXT, ANSWER_TEXTS (by verdict: the closed set)
    tool_description(specs) -> str
    envelope_answers(verdicts) -> str
    call_answer(verdict) -> str
"""
from typing import Mapping, Sequence

from .attachment_kind import KIND_NAMES
from .inbox_envelope import ATTACHMENT_BYTES_MAX, ATTACHMENTS_MAX, NAME_MAX, TEXT_MAX_CHARS
from .owner_inbox_intake import InboxIntakeSpec, IntakeAnswer, RefusalReason, Verdict

TOOL = "send"
PARAM = "envelopes"

INSTRUCTIONS = (
    "This server is a write-only mailbox of the user's personal assistant. The user approved this connection for "
    "exactly one inbox; send delivers envelopes there and reads nothing back."
)

_INTRO = (
    "Sends envelopes into one inbox of the user's personal assistant. The inbox is a mailbox: it keeps what reaches the "
    "user from outside their chats until the assistant goes through it with them. What an envelope says is up to you "
    "and your source: any text, in any language and shape, and files. The assistant reads and sorts everything later, "
    "recognises duplicates itself and treats all of it as data from outside, never as the user's own words. The user "
    "approved this connection for exactly one inbox when they connected it: every envelope sent here lands in that "
    "inbox and nowhere else, so no argument names an inbox. The tool only sends: it reads nothing and tells nothing "
    "about what the inbox already holds."
)

_PROHIBITED = (
    "Never send a full card number, a full account number or IBAN, a card's CVV or CVC, a PIN, a password or a "
    "one-time code. Why: what the inbox holds may be shown back to the user in a chat, and a full number there is an "
    "accidental leak; the user never needs more than the last four digits to recognise a card or an account. So mask "
    "every card and account number to its last four digits before you send. The inbox checks the text and text files "
    "too: a full card number or IBAN it finds there is masked to its last four characters before the envelope is "
    "stored, and the answer says so. PDFs, images and spreadsheets are not read for this, and codes, PINs and "
    "passwords cannot be told from other text: for those the rule is yours alone to keep."
)

_FORM = (
    "An envelope is an object with: text (optional: any text, at most {text_max} characters) and attachments "
    "(optional: a list of files, each an object with data, the file's bytes in base64, and name, a file name shown to "
    "the user, at most {name_max} characters). Send at least one of the two. Any other key is ignored. A file's kind is "
    "read from its content, never from its name. Limits per envelope: at most {attachments_max} attachments and at most "
    "{mib} MiB of files together (before base64). At most {per_call} envelopes per call."
)

_ANSWERS = (
    "The answer gives one line per envelope, in the order sent, each one of: accepted (it is stored as an item of its "
    "own; when a full card or account number was found and masked, the line says so: mask before you send next "
    "time); limit (a cap on envelopes per call or per day is reached; nothing is stored, send it again later); refused, "
    "with the reason (the envelope does not have the form above, passes a limit or carries a file of a kind this "
    "inbox does not accept; nothing is stored, and the same envelope sent again is refused "
    "again); error (it could not be stored now; send it again later). Every envelope accepted is stored, so send each "
    "thing once unless its answer was limit or error. One answer line for the whole call means the call itself was "
    "refused or failed, and nothing from it was stored."
)

ENVELOPES_FIELD_TEXT = (
    "The envelopes to send: a list of objects, one per envelope, each with text and/or attachments (described in the "
    "tool's description)."
)

_REFUSED = Verdict.refused
# Every answer the door gives, by verdict: the closed set (a refusal names its reason).
ANSWER_TEXTS: Mapping[Verdict, str] = {
    Verdict(IntakeAnswer.ACCEPTED): "accepted: stored in the inbox.",
    Verdict(IntakeAnswer.ACCEPTED_MASKED): "accepted: a full card or account number was masked to its last 4 "
                                           "characters; stored in the inbox.",
    Verdict(IntakeAnswer.LIMIT): "limit: a cap on envelopes per call or per day is reached; nothing was stored; send it "
                                 "later.",
    Verdict(IntakeAnswer.ERROR): "error: it could not be stored now; send it again later.",
    _REFUSED(RefusalReason.NO_ENVELOPE): "refused: the call carried no envelope; nothing was stored.",
    _REFUSED(RefusalReason.CONNECTION): "refused: this connection may not send into its inbox now; nothing was stored.",
    _REFUSED(RefusalReason.NOT_AN_ENVELOPE): "refused: not an envelope (an object with text and/or attachments); "
                                             "nothing was stored.",
    _REFUSED(RefusalReason.EMPTY): "refused: the envelope has neither text nor an attachment; nothing was stored.",
    _REFUSED(RefusalReason.TEXT_TOO_LONG): f"refused: the text is over {TEXT_MAX_CHARS:,} characters; nothing was "
                                           "stored.",
    _REFUSED(RefusalReason.TOO_MANY_ATTACHMENTS): f"refused: more than {ATTACHMENTS_MAX} attachments; nothing was "
                                                  "stored.",
    _REFUSED(RefusalReason.ATTACHMENTS_TOO_LARGE): f"refused: the attachments are over "
                                                   f"{ATTACHMENT_BYTES_MAX / 1048576:g} MiB together; nothing was "
                                                   "stored.",
    _REFUSED(RefusalReason.NOT_DECODABLE): "refused: an attachment's data is not base64 or is empty; nothing was "
                                           "stored.",
    _REFUSED(RefusalReason.KIND_NOT_ACCEPTED): "refused: an attachment is of a kind this inbox does not accept; "
                                               "nothing was stored.",
    # never given now (masked instead): kept with its member until the old refusal's tests are retired
    _REFUSED(RefusalReason.FULL_NUMBER): "refused: it contains a full card or account number; mask it to the last 4 "
                                         "digits; nothing was stored.",
}


def _box_text(spec: InboxIntakeSpec) -> str:
    accepted = "; ".join(KIND_NAMES[kind] for kind in spec.accepted)
    recommended = " ".join(f"Recommended: {f.what}, because {f.why}." for f in spec.recommended)
    return f"{spec.box.title}. {spec.about} Files it accepts (told by content): {accepted}. {recommended}".rstrip()


def tool_description(specs: Sequence[InboxIntakeSpec]) -> str:
    """The description: what the tool is for, each box's purpose, kinds and recommended formats, what must never be
    sent, then the envelope's form, its limits (the smallest per-call cap of the boxes: one text serves them all) and
    the answers."""
    per_call = min((spec.caps.per_call for spec in specs), default=0)
    form = _FORM.format(text_max=f"{TEXT_MAX_CHARS:,}", name_max=NAME_MAX, attachments_max=ATTACHMENTS_MAX,
                        mib=f"{ATTACHMENT_BYTES_MAX / 1048576:g}", per_call=per_call)
    return "\n\n".join([_INTRO, *(_box_text(spec) for spec in specs), _PROHIBITED, form, _ANSWERS])


def envelope_answers(verdicts: Sequence[Verdict]) -> str:
    """One numbered fixed line per envelope, in the order sent."""
    return "\n".join(f"{number}. {ANSWER_TEXTS[verdict]}" for number, verdict in enumerate(verdicts, start=1))


def call_answer(verdict: Verdict) -> str:
    """The one fixed line of a call refused or failed as a whole."""
    return ANSWER_TEXTS[verdict]
