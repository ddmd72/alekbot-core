"""A project draft: a change to a project the bot proposed and only the owner's save applies (decisions
`project_owner_texts_by_draft.md`; the conversational management of projects builds its later kinds on the same store).

Every change of this shape takes one path: the bot drafts, code checks the draft and stores it under a short code, the
owner sees the exact proposal with a Save button (Slack) and the command `$project save CODE`, and the save runs the
kind's own applier, which re-checks everything before it writes. One store, one command, one button: the kind says
which applier the save dispatches to (`ProjectDraftService`).

Kinds today: `brief` and `rules`, the owner's texts (payload `OwnerTextPayload`, `domain.project_owner_text`); the
projects specialist's proposals (payloads in `domain.project_proposal`): `create`, a new project, and `bind`, a channel
bound to an existing one (`NewProjectPayload`, `BindPayload`); `attach` and `detach`, a module added to or removed from
a project (`ModulePayload`); `model`, the project's model switched (`ModelPayload`); `unbind`, the project's channel
made an ordinary chat again (`UnbindPayload`); `archive`, the project closed by the owner (`ArchivePayload`); `rename`,
the project's title and aliases set (`RenamePayload`); `subproject`, `restructure` and `close_subproject`, a change of
the project's family of subprojects (`StructurePayload`). A new
kind adds a member here, a payload model (in `_PAYLOADS`) and an applier; nothing else on the path changes.

A save may carry an option the kind offers as a second button (`SAVE_OPTIONS`): a `model` draft's `fresh` switches and
also starts the project's session fresh, as `$new` does.

Public interface:
    ProjectDraftKind                  what a draft changes
    FRESH_START, SAVE_OPTIONS         the option a kind's save may carry
    DraftOrigin                       who drafted: Smart on an owner turn, or the fold
    SaveRefusal, SaveOutcome          what the owner's save came to
    ProjectDraft                      a stored draft
    ProjectDraftStored                a stored draft and its code
    ProjectDraftSaved                 a save that wrote, the draft it wrote and, for a kind that answers itself, its
                                      answer

The module holds the small types of one concept (the project draft) on purpose, waiving the one-public-class rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Final, FrozenSet, Optional, Type, Union

from pydantic import BaseModel, ConfigDict, model_validator

from .project_command import ProjectReply
from .project_owner_text import OwnerTextPayload
from .project_proposal import (
    ArchivePayload,
    BindPayload,
    ModePayload,
    ModelPayload,
    ModulePayload,
    NewProjectPayload,
    RenamePayload,
    StructurePayload,
    UnbindPayload,
)


class ProjectDraftKind(str, Enum):
    """What a draft changes. `brief` and `rules` replace one of the owner's texts (the values equal
    `OwnerTextTarget`'s); `create` makes a new project, `bind` binds a channel to an existing one; `attach` and `detach`
    add or remove a module; `model` switches the project's model; `unbind` makes its channel an ordinary chat again;
    `archive` closes the project; `rename` sets its title and aliases; `mode` appends a mode to the project's mode history.
    `subproject` opens one child, with the items it moves there; `restructure` is any mix of opens, closes and moves;
    `close_subproject` closes one child with its summary. The three carry `StructurePayload`."""
    BRIEF = "brief"
    RULES = "rules"
    CREATE = "create"
    BIND = "bind"
    ATTACH = "attach"
    DETACH = "detach"
    MODEL = "model"
    UNBIND = "unbind"
    ARCHIVE = "archive"
    RENAME = "rename"
    MODE = "mode"
    SUBPROJECT = "subproject"
    RESTRUCTURE = "restructure"
    CLOSE_SUBPROJECT = "close_subproject"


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
    """A save that wrote: an owner text, in force from the next message (`SAVED`); or applied by a kind that answers
    with its own reply (`create`, `bind`)."""
    SAVED = "saved"
    APPLIED = "applied"


Payload = Union[OwnerTextPayload, NewProjectPayload, BindPayload, ModulePayload, ModelPayload, UnbindPayload,
                ArchivePayload, RenamePayload, ModePayload, StructurePayload]
_PAYLOADS: Dict[ProjectDraftKind, Type[BaseModel]] = {
    ProjectDraftKind.BRIEF: OwnerTextPayload, ProjectDraftKind.RULES: OwnerTextPayload,
    ProjectDraftKind.CREATE: NewProjectPayload, ProjectDraftKind.BIND: BindPayload,
    ProjectDraftKind.ATTACH: ModulePayload, ProjectDraftKind.DETACH: ModulePayload,
    ProjectDraftKind.MODEL: ModelPayload, ProjectDraftKind.UNBIND: UnbindPayload,
    ProjectDraftKind.ARCHIVE: ArchivePayload, ProjectDraftKind.RENAME: RenamePayload,
    ProjectDraftKind.MODE: ModePayload,
    ProjectDraftKind.SUBPROJECT: StructurePayload, ProjectDraftKind.RESTRUCTURE: StructurePayload,
    ProjectDraftKind.CLOSE_SUBPROJECT: StructurePayload,
}

FRESH_START: Final[str] = "fresh"
# The options a kind's save takes, beside the plain save (a second button on the proposal; never a command).
SAVE_OPTIONS: Dict[ProjectDraftKind, FrozenSet[str]] = {ProjectDraftKind.MODEL: frozenset({FRESH_START})}


class ProjectDraft(BaseModel):
    """A stored draft of one change to one project. `generation` is the project session's generation when it was
    drafted (for the logs; 0 for a proposal made outside a project); `fold_id` names the fold that proposed it; `title`
    is what the owner called the project then (or will call it, for a new one), so the notice names it as he knows it;
    `payload` is the kind's own data, read by the kind (`_PAYLOADS`): a payload of another kind's shape is refused."""
    model_config = ConfigDict(extra="forbid")
    user_id: str
    slug: str
    kind: ProjectDraftKind
    origin: DraftOrigin
    reason: str
    generation: int
    fold_id: Optional[str] = None
    payload: Payload
    title: Optional[str] = None     # the project's title when drafted, for display only (None: shown by its slug)

    @model_validator(mode="before")
    @classmethod
    def _payload_of_kind(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        try:
            model = _PAYLOADS[ProjectDraftKind(data.get("kind"))]
        except ValueError:
            return data        # the kind's own validation refuses it
        payload = data.get("payload")
        if isinstance(payload, dict):
            return {**data, "payload": model(**payload)}
        if payload is not None and not isinstance(payload, model):
            raise ValueError(f"a {data.get('kind')} draft carries a {type(payload).__name__}")
        return data


@dataclass(frozen=True)
class ProjectDraftStored:
    """A stored draft and the code the owner saves it with."""
    code: str
    draft: ProjectDraft


@dataclass(frozen=True)
class ProjectDraftSaved:
    """A save that wrote, and the draft it wrote; `reply` is the answer of a kind that answers itself (`APPLIED`)."""
    outcome: SaveOutcome
    draft: ProjectDraft
    reply: Optional[ProjectReply] = None
