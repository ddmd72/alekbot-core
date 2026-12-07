"""Model-facing text of the chain ranking at turn start, and the PROJECT TREE rendering. Pure: stdlib and domain.

The ROLE text tells the ranking engine what a chain is and how to read the request. It names the section headings the
engine's input carries by interpolating the constants of `ranking_texts.py`, so the two never drift apart. The
grades and the judgement line are the refined criteria the probe settled on.

Public interface:
    ROLE_TITLE, ROLE_TEXT, PROJECT_TREE_TITLE, MOMENTS_JUDGEMENT, MOMENT_GRADES
    project_tree(contours, purposes) -> str
"""
from __future__ import annotations

from typing import Mapping, Sequence

from .moment_cut import Contour
from .ranking_texts import HISTORY_HEADING, INPUT_HEADING, ITEMS_HEADING, LAST_REPLY_HEADING

ROLE_TITLE = "ROLE"
PROJECT_TREE_TITLE = "PROJECT TREE"

ROLE_TEXT = (
    "You rank chains for another model that leads the owner's project. A chain is written "
    "`` `<target scope>` (<type>) · <input> · <playbook entry> ``: a part of the project (its name in backticks, as in "
    "`PROJECT TREE`), what brought the new text, and a "
    f"playbook entry that guides one kind of moment; `{ITEMS_HEADING}` lists each chain with when its entry applies. "
    f"Read `{INPUT_HEADING}` in the context of `{HISTORY_HEADING}`, `{LAST_REPLY_HEADING}`, and "
    f"`{PROJECT_TREE_TITLE}`, and judge each chain strictly by what the input does on that specific target scope at "
    f"this turn. Casual chat, thanks, or a direct answer to `{LAST_REPLY_HEADING}` that changes neither planned work "
    "nor tracked state calls for no chain."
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
