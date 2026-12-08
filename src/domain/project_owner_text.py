"""A project's owner texts and the drafts of them (decision `project_owner_texts_by_draft.md`).

Two texts of a project bind every later session and are the owner's alone: the Brief, an owner-only section of
`state.md` (titled by the type's `brief_heading`: Standard in an Area), and `rules.md`. No model command and no
background write changes either (`workspace.parse_workspace_path`). The bot only drafts: Smart on an owner turn (the
`propose_project_text` tool) or the fold (its `owner_drafts` key); code checks the proposal and stores it as a project
draft of kind `brief` or `rules` (`domain.project_draft`); the owner gets the exact new text and saves it by a click or
by `$project save CODE`. Only that save writes.

A proposal is the whole new text of one target: for the Brief the section's body without its heading, for the rules
the whole file. Its draft carries the base it was made against (the rules' file generation, the Brief body's digest),
so a save refuses a draft whose target changed since.

Public interface:
    OwnerTextTarget                                   the two texts (the draft kind of the same name)
    BRIEF_MAX_CHARS, RULES_MAX_CHARS, REASON_MAX_CHARS
    OwnerTextProposal                                 one proposed text with its reason (the fold's `owner_drafts`)
    proposal_problem(target, text, reason) -> str?    the refusal line of a malformed proposal, or None
    parse_owner_drafts(raw) -> tuple                  the fold's `owner_drafts`; ValueError naming the field
    text_digest(text) -> str                          the base of a Brief draft
    OwnerTextPayload                                  the payload of a `brief` or `rules` draft

The module holds several small types of one concept (the owner text) on purpose, waiving the one-public-class rule.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel, ConfigDict

BRIEF_MAX_CHARS = 4000
RULES_MAX_CHARS = 8000
REASON_MAX_CHARS = 400
_HEADING_LINE = "## "


class OwnerTextTarget(str, Enum):
    """Which owner text a draft replaces."""
    BRIEF = "brief"
    RULES = "rules"


_CAPS: Dict[OwnerTextTarget, int] = {OwnerTextTarget.BRIEF: BRIEF_MAX_CHARS, OwnerTextTarget.RULES: RULES_MAX_CHARS}


@dataclass(frozen=True)
class OwnerTextProposal:
    """One proposed owner text: the target, the whole new text, and the reason the owner reads."""
    target: OwnerTextTarget
    text: str
    reason: str
    subproject: Optional[str] = None    # a child's Brief (None: the project's own text)


def proposal_problem(target: OwnerTextTarget, text: str, reason: str) -> Optional[str]:
    """The one-line refusal of a proposal whose shape is wrong, or None. What it checks: a text that says something,
    within its target's cap; a Brief with no line that starts a section (`## `), which would split `state.md`; a
    reason that says something, within its cap."""
    if not text.strip():
        return "text is empty; it must be the whole new text"
    cap = _CAPS[target]
    if len(text) > cap:
        return f"text is {len(text)} characters, over the cap of {cap} for {target.value}"
    if target is OwnerTextTarget.BRIEF and any(line.startswith(_HEADING_LINE) for line in text.split("\n")):
        return "a line of the brief starts with '## ', which would start another section of state.md"
    if not reason.strip():
        return "reason is empty; say what changes and which of the owner's words it follows from"
    if len(reason) > REASON_MAX_CHARS:
        return f"reason is {len(reason)} characters, over the cap of {REASON_MAX_CHARS}"
    return None


def parse_owner_drafts(raw: Any) -> Tuple[OwnerTextProposal, ...]:
    """The fold's `owner_drafts`: a list of objects with exactly `target`, `text` and `reason`, at most one per target,
    each passing `proposal_problem`. ValueError naming the entry otherwise."""
    if not isinstance(raw, list):
        raise ValueError("owner_drafts: must be a list")
    proposals = []
    seen = set()
    for i, entry in enumerate(raw):
        where = f"owner_drafts[{i}]"
        if not isinstance(entry, dict) or set(entry) != {"target", "text", "reason"}:
            raise ValueError(f"{where}: must be an object with exactly target, text and reason")
        try:
            target = OwnerTextTarget(entry["target"])
        except ValueError:
            raise ValueError(f"{where}.target: must be 'brief' or 'rules'") from None
        text, reason = entry["text"], entry["reason"]
        if not isinstance(text, str) or not isinstance(reason, str):
            raise ValueError(f"{where}: text and reason must be strings")
        if target in seen:
            raise ValueError(f"{where}: a second proposal for {target.value}; at most one per target")
        seen.add(target)
        problem = proposal_problem(target, text, reason)
        if problem is not None:
            raise ValueError(f"{where}: {problem}")
        proposals.append(OwnerTextProposal(target=target, text=text, reason=reason))
    return tuple(proposals)


def text_digest(text: str) -> str:
    """The digest a Brief draft is based on: the body without its surrounding blank lines."""
    return hashlib.sha256(text.strip("\n").encode("utf-8")).hexdigest()


class OwnerTextPayload(BaseModel):
    """What a draft of an owner text carries (`ProjectDraft.payload` of the `brief` and `rules` kinds): the whole new
    text, the base it was made against — the `rules.md` generation as a decimal string ("0": the file was absent) or the
    Brief body's `text_digest` — and the heading of the project's owner-only section (`Brief`; `Standard` in an Area).
    `subproject` names the child whose Brief the draft replaces (its file, its Brief heading); None: the project's."""
    model_config = ConfigDict(extra="forbid")
    text: str
    base: str
    heading: str
    subproject: Optional[str] = None
