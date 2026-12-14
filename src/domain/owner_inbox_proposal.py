"""What the owner inbox shows and what the owner answers (docs/10_rfcs/VOICE_NOTES_RFC.md §9.2, §9.3).

Waived on purpose (one concept, several small types): `InboxProposal` is what an item type proposes for one item,
`InboxDecision` is the answer stored on the item (by the owner from a surface, or by the type itself where its rules
allow), and `DecisionOutcome` (`DecisionKind`) is what a surface gets back from a decision; `InboxSurface` names where a
decision came from.

A proposal's `action` is a type-defined kind with typed fields (`action_fields`); `action_line` is the line the type's code
renders from those fields, never a model's text, so the owner reads exactly what would run. `options` are the decisions
this item offers on its surfaces (the type's invariants say what each does). `revision` counts the item's proposals: the
inbox sets it when it stores one (a type leaves it 0), and every surface quotes it back, so a press on an old proposal
is `stale`, never applied to a newer one.

Outcomes: `applied` (the decision was written; `state` is the item's new state), `stale` (the item moved since the
surface showed it: another surface decided, a correction made a new proposal, a sweep expired it), `refused` (the
decision can never apply: no such item, another user's item, an option the type does not offer, an option the state
does not take; `reason` names which).

Public interface:
    InboxSurface, InboxProposal, InboxDecision, DecisionKind, DecisionOutcome
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from .owner_inbox import OwnerInboxItem, OwnerInboxState


class InboxSurface(str, Enum):
    CHAT = "chat"           # a digest's button or a reply to it
    CABINET = "cabinet"     # the Cabinet's inbox
    TYPE = "type"           # taken by the item type itself (a triage discard, an empty transcript)


class InboxProposal(BaseModel):
    """One proposal for one item (§9.2)."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    revision: int = Field(default=0, ge=0)
    summary: str = ""
    action: str = Field(min_length=1)
    action_fields: Dict[str, Any] = Field(default_factory=dict)
    action_line: str = ""
    options: Tuple[str, ...] = Field(min_length=1)


class InboxDecision(BaseModel):
    """A decision stored on the item: the option, the surface it came from, when, and the type's reason for a decision
    it took itself."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    option: str = Field(min_length=1)
    surface: InboxSurface
    at: datetime
    reason: Optional[str] = None


class DecisionKind(str, Enum):
    APPLIED = "applied"
    STALE = "stale"
    REFUSED = "refused"


@dataclass(frozen=True)
class DecisionOutcome:
    """The answer to a decision or a correction: its kind, the item's state after it (None: no such item), the item as
    stored after it, and the refusal's reason."""
    kind: DecisionKind
    state: Optional["OwnerInboxState"] = None
    item: Optional["OwnerInboxItem"] = None
    reason: str = ""
