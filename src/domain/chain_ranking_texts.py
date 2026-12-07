"""Model-facing text of the chain ranking at turn start, and the PROJECT TREE rendering. Pure: stdlib and domain.

The ROLE text tells the ranking engine what a chain is and how to read the request. It names the section headings the
engine's input carries by interpolating the constants of `ranking_texts.py`, so the two never drift apart. The
grades and the judgement line are the refined criteria the probe settled on.

Public interface:
    role_text(shape, open_turn=, alongside=) -> str
    ROLE_TITLE, ROLE_TEXT, PROJECT_TREE_TITLE, MOMENTS_JUDGEMENT, MOMENT_GRADES
    project_tree(contours, purposes) -> str
"""
from __future__ import annotations

from typing import Mapping, Sequence

from .moment_cut import Contour
from .ranking_texts import (
    ALONGSIDE_HEADING, HISTORY_HEADING, INPUT_HEADING, ITEMS_HEADING, LAST_REPLY_HEADING, OPEN_TURN_HEADING,
)
from .run_inputs import InputShape

ROLE_TITLE = "ROLE"
PROJECT_TREE_TITLE = "PROJECT TREE"

_CHAINS_EXPLAINED = (
    "You rank chains for another model that leads the owner's project. A chain is written "
    "`` `<target scope>` (<type>) · <input> · <playbook entry> ``: a part of the project (its name in backticks, as in "
    "`PROJECT TREE`), what brought the new text, and a "
    f"playbook entry that guides one kind of moment; `{ITEMS_HEADING}` lists each chain with when its entry applies."
)

_OWNER_JUDGED = (
    f"Read `{INPUT_HEADING}` in the context of `{HISTORY_HEADING}`, `{LAST_REPLY_HEADING}`, and "
    f"`{PROJECT_TREE_TITLE}`, and judge each chain strictly by what the input does on that specific target scope at "
    f"this turn. Casual chat, thanks, or a direct answer to `{LAST_REPLY_HEADING}` that changes neither planned work "
    "nor tracked state calls for no chain."
)

ROLE_TEXT = f"{_CHAINS_EXPLAINED} {_OWNER_JUDGED}"

_CLOSING = (
    f"Read it in the context of `{HISTORY_HEADING}`, `{LAST_REPLY_HEADING}` and `{PROJECT_TREE_TITLE}`."
)

_OPEN = f"`{OPEN_TURN_HEADING}`"
_ALONG = f"`{ALONGSIDE_HEADING}`"


def role_text(shape: InputShape, *, open_turn: bool, alongside: bool) -> str:
    """The ROLE text for an input of `shape`: what a chain is, then how this shape of input is read. `open_turn`:
    the request carries the owner's message of the turn; `alongside`: it carries other new inputs of the run. A
    paragraph names a heading only when the request has that section."""
    if shape is InputShape.OWNER_TEXT:
        if not alongside:
            return ROLE_TEXT
        return (
            f"{ROLE_TEXT} {_ALONG} holds what other places handed to the project, shown to the leading model beside "
            "this message; each of those is rated in a call of its own, so here it is only context for what the "
            "message refers to."
        )
    return f"{_CHAINS_EXPLAINED} {_paragraph(shape, open_turn, alongside)} {_CLOSING}"


def _paragraph(shape: InputShape, open_turn: bool, alongside: bool) -> str:
    if shape is InputShape.RELAYED_WORDS:
        own_turn = f" when the run opened: {_OPEN} is his message here, rated in a call of its own" if open_turn else ""
        others = f"; {_ALONG} is rated in calls of its own" if alongside else ""
        return (
            f"`{INPUT_HEADING}` holds the owner's own words, said earlier in another place (its kind names where) and "
            "relayed to this project; code checked that he said them. Read them as his message to this project: what "
            "they report, decide or ask is his, as if said here. Judge each chain strictly by what these words do on "
            f"that specific target scope{own_turn}{others}. Words that only repeat what `{HISTORY_HEADING}` already "
            "settled call for no chain."
        )
    if shape is InputShape.SENDER_NOTE:
        if open_turn and alongside:
            rated = f"; {_OPEN} and {_ALONG} are rated in calls of their own"
        elif open_turn:
            rated = f"; {_OPEN} is rated in a call of its own"
        elif alongside:
            rated = f"; {_ALONG} is rated in calls of its own"
        else:
            rated = ""
        return (
            f"`{INPUT_HEADING}` is a note another place handed to this project (its kind names where): the sender's "
            "own account or proposal, not the owner's words; the leading model puts it to the owner before acting on "
            "it. Judge each chain strictly by what the note would do on that specific target scope if the owner took "
            f"it up{rated}. A note that touches no target scope calls for no chain."
        )
    if shape is InputShape.CHECKPOINT:
        return (
            f"No one wrote to the project: `{INPUT_HEADING}` is a reminder the leading model set for itself earlier, "
            "now fallen due: its name, then the instruction it left for this moment. It brings no new fact about the "
            "work; what it can call for is the check it was set for: whether what was due by now on a target scope "
            "happened, slipped, or needs the owner. Judge each chain strictly by that check on that specific target "
            "scope; a reminder about something outside the project calls for no chain."
        )
    if shape is InputShape.DRAFT_PRESS:
        return (
            f"`{INPUT_HEADING}` is code's account of a decision the owner just made by pressing a button on a "
            "proposal the leading model put to him: which proposal, what he chose, the change it saved, and the reply "
            "he was shown. The press is his word, as binding as a message. Judge each chain strictly by what that "
            "decision settles, changes or leaves open on that specific target scope. A press that only confirms what "
            f"`{HISTORY_HEADING}` already agreed, with nothing left to plan or track, calls for no chain."
        )
    if shape is InputShape.EMAIL_BATCH:
        return (
            f"`{INPUT_HEADING}` is the owner's email of the last day, brought into this project for review: outside "
            "text no one has judged yet, most of which will not concern the project. Judge each chain strictly by "
            "what a message in the batch does on that specific target scope: a fact, change, decision or question for "
            "it. Mail that touches no target scope calls for no chain."
        )
    answering = f", while answering {_OPEN}" if open_turn else ""
    besides = f"; {_ALONG} is what started the run besides" if alongside else ""
    return (
        f"`{INPUT_HEADING}` arrived inside the run: the result of a step the leading model took, its kind naming the "
        f"step (a file it read, a web search, a specialist's answer, an outside worker's result){answering}{besides}. "
        "Chains already placed in this run are not listed. Judge each chain strictly by what this result brings to "
        "that specific target scope that the run did not have before it: a fact, change, decision or question. A "
        "result that only answers what was asked, with nothing new for a target scope, calls for no chain."
    )


MOMENTS_JUDGEMENT = f"Rate how strongly `{INPUT_HEADING}` calls for chain"

MOMENT_GRADES = (
    "Not applicable to this target scope or entry.",
    "Background only: mentions the subject as context, with no new fact, change, decision, or question for this "
    "target scope under this entry.",
    "Applicable secondary effect: introduces a concrete fact, change, decision, or question on this target scope that "
    "calls for this entry, while the turn's main focus lies elsewhere.",
    "Directly applicable: this entry on this target scope is a primary focus of the turn.",
)

_PATH_JOIN = " → "


def project_tree(contours: Sequence[Contour], purposes: Mapping[tuple[str, ...], str]) -> str:
    """One line per contour: `- `<path>` (<type>)`, followed by ` — <purpose>` when `purposes` holds its path. The
    purpose is written as the owner saved it."""
    lines = []
    for contour in contours:
        line = f"- `{_PATH_JOIN.join(contour.path)}` ({contour.type.value})"
        purpose = purposes.get(contour.path)
        if purpose:
            line += f" — {purpose}"
        lines.append(line)
    return "\n".join(lines)
