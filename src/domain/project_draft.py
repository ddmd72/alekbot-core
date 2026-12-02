"""A project draft: a change to a project the bot proposed and only the owner's save applies (decisions
`project_owner_texts_by_draft.md`; the conversational management of projects builds its later kinds on the same store).

Every change of this shape takes one path: the bot drafts, code checks the draft and stores it under a short code, the
owner sees the exact proposal with a Save button (Slack) and the command `$project save CODE`, and the save runs the
kind's own applier, which re-checks everything before it writes. One store, one command, one button: the kind says
which applier the save dispatches to (`ProjectDraftService`).

Kinds today: `brief` and `rules`, the owner's texts (payload `OwnerTextPayload`, `domain.project_owner_text`). A new kind
adds a member here, a payload model and an applier; nothing else on the path changes.

Public interface:
    ProjectDraftKind                  what a draft changes
    DraftOrigin                       who drafted: Smart on an owner turn, or the fold
    SaveRefusal, SaveOutcome          what the owner's save came to
    ProjectDraft                      a stored draft
    ProjectDraftStored                a stored draft and its code
    ProjectDraftSaved                 a save that wrote, and the draft it wrote

The module holds the small types of one concept (the project draft) on purpose, waiving the one-public-class rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict

from .project_owner_text import OwnerTextPayload


class ProjectDraftKind(str, Enum):
    """What a draft changes. `brief` and `rules` replace one of the owner's texts (the values equal
    `OwnerTextTarget`'s)."""
    BRIEF = "brief"
    RULES = "rules"


class DraftOrigin(str, Enum):
    """Who drafted: Smart on an owner turn, or the fold."""
    MODEL = "model"
    FOLD = "fold"


class SaveRefusal(str, Enum):
    """Why the owner's save of a draft was refused: no draft with that code (wrong, used, expired, another user's);
    the project is gone or has no channel; the target changed since the draft; the security check flagged it; or the
    write could not be made now (another writer kept changing the file, a backend error, a kind with no applier): the
    draft stays."""
    NOT_FOUND = "not_found"
    NO_PROJECT = "no_project"
    STALE = "stale"
    REJECTED = "rejected"
    UNAVAILABLE = "unavailable"


class SaveOutcome(str, Enum):
    """A save that wrote: in force from the next message, or written to the files while a fold runs (its cut carries
    the new Brief, or the next fold does)."""
    SAVED = "saved"
    SAVED_NEXT_FOLD = "saved_next_fold"


class ProjectDraft(BaseModel):
    """A stored draft of one change to one project. `generation` is the project session's generation when it was
    drafted (for the logs); `fold_id` names the fold that proposed it; `payload` is the kind's own data."""
    model_config = ConfigDict(extra="forbid")
    user_id: str
    slug: str
    kind: ProjectDraftKind
    origin: DraftOrigin
    reason: str
    generation: int
    fold_id: Optional[str] = None
    payload: OwnerTextPayload


@dataclass(frozen=True)
class ProjectDraftStored:
    """A stored draft and the code the owner saves it with."""
    code: str
    draft: ProjectDraft


@dataclass(frozen=True)
class ProjectDraftSaved:
    """A save that wrote, and the draft it wrote."""
    outcome: SaveOutcome
    draft: ProjectDraft
