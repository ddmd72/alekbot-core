"""A proposal of the projects specialist (alek-ops design `project_conversational_management.md`; the draft kinds
`create`, `bind`, `attach`, `detach`, `model`, `unbind`, `archive` and `rename` of `domain.project_draft`).

Where the owner talks decides what may be proposed (`ProjectPlace`): in his project's channel a change of that project
(a module attached or removed, another model, the channel unbound), in an unbound channel that passes every BIND check
a new project created here or one of his projects bound here, in his primary chat a new project with no channel. The
place is read by code at every proposal and again at the save, never taken from the model.

A proposal is checked by code before it is stored (`new_project_problem`, `execution_problem`; the composition, the
slug's owner and the channel's fitness are the service's) and stored as a project draft whose payload holds everything
the save writes: for a new project its name, type, modules with their parameters, the Brief text, the execution
setting, the channel it binds (none: created without a channel), and the reasons and cost shown to the owner; for a bind
the channel and the reason; for a module change the module and the module list it was checked against (the save is
refused when the list changed), and for a removal what stays and what goes; for a model the new and the current setting,
the cost and the trade-off, and whether a fresh start is offered with it; for an unbind only the channel; for a close
(`archive`, proposed in the project's channel or in the main chat) the outcome and the channel it was proposed in, if
any; for a rename (`rename`, likewise) the new title, aliases and description and the ones they replace; a bind of a
closed project reopens it (`BindPayload.reopens`). A new project carries the title and aliases the owner will call it
by and its one-sentence description. Every draft also carries the place it was proposed
in (`origin`): the latest proposal of a place is the only one its save accepts, so a corrected proposal makes the
earlier one stale.

An identical proposal is refused when it was already made in the same place (`proposal_key`): the owner ignoring a
proposal is a "no", and asking again would be pressure. The key covers what the save would write (not the reasons'
wording); its record lives as long as a draft does.

Public interface:
    ProjectPlaceKind, ProjectPlace        where the owner talks
    ProposalChannel                       a channel a proposal binds
    NewProjectPayload, BindPayload        the payloads of the `create` and `bind` drafts
    ModulePayload, ModelPayload, UnbindPayload   the payloads of `attach`/`detach`, `model` and `unbind`
    ArchivePayload                        the payload of `archive` (the owner's close of a project)
    RenamePayload                         the payload of `rename` (the project's title, aliases and description)
    ModePayload                           the payload of `mode` (a mode appended to the project's or a child's history)
    OpenSpec, CloseSpec, MoveSpec, StaySpec   one child opened, one closed, one item moved, one item that stays
    StructurePayload                      the payload of `subproject`, `restructure` and `close_subproject`
    NewProject                            what the save of a `create` draft hands `$project`'s creation
    SMART_PROVIDERS_FROM                  the agent type whose allowed providers a project may run on
    new_project_problem(...) -> str?      the shape refusal of a new-project proposal, or None
    execution_problem(setting, providers, tier_floors) -> str?
    proposal_key(kind, origin, essentials) -> str
    origin_of(platform, channel_id) -> str

The module holds the small types of one concept (the proposal) on purpose, waiving the one-public-class rule.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict

from .project import AttachedModule, ProjectExecutionSetting, is_valid_slug
from .project_command import RESERVED_WORDS
from .project_cost_table import SMART_AGENT_TYPE, SMART_TIERS
from .project_owner_text import BRIEF_MAX_CHARS, REASON_MAX_CHARS
from .subproject import SubprojectSummary
from .setting_registry import THINKING_EFFORTS
from .user import PerformanceTier, lift_to_floor

SMART_PROVIDERS_FROM = SMART_AGENT_TYPE
_HEADING_LINE = "## "


class ProjectPlaceKind(str, Enum):
    PROJECT = "project"      # the owner's project channel (`slug` names it)
    UNBOUND = "unbound"      # a channel bound to nothing that passes every BIND check
    PRIMARY = "primary"      # the owner's primary chat
    VOICE = "voice"          # the owner's request in a voice call, relayed (PROJECT_INBOX_RFC §4.4): sending only
    BACKGROUND = "background"   # a run `notify` started (a reminder, the daily email review): sending only


@dataclass(frozen=True)
class ProjectPlace:
    """Where the turn is: its kind, the channel, and the project when it is the owner's project channel."""
    kind: ProjectPlaceKind
    platform: str
    channel_id: str
    channel_type: str
    slug: Optional[str] = None

    @property
    def origin(self) -> str:
        return origin_of(self.platform, self.channel_id)


def origin_of(platform: str, channel_id: str) -> str:
    """The place key a draft records: `platform:channel_id`."""
    return f"{platform}:{channel_id}"


class ProposalChannel(BaseModel):
    """The channel a proposal binds, as the BIND checks read it."""
    model_config = ConfigDict(extra="forbid")
    platform: str
    channel_id: str
    channel_type: str


class NewProjectPayload(BaseModel):
    """What a `create` draft writes: the project (`ProjectDraft.slug` is its name), the Brief's body, the execution
    setting, the channel it is bound to (None: created without one), the place it was proposed in, and what the owner
    is shown with it: the reasons and the cost (class and ratio to the main setting, from the cost table at drafting)."""
    model_config = ConfigDict(extra="forbid")
    project_type: str
    modules: List[AttachedModule]
    brief: str
    execution: ProjectExecutionSetting
    channel: Optional[ProposalChannel] = None
    origin: str
    type_reason: str
    modules_reason: str
    model_reason: str                      # "": code put the project on its type's own setting (the receipt says so)
    cost_class: Optional[str] = None
    ratio: Optional[float] = None
    title: Optional[str] = None            # what the owner calls it (`domain.project_names`); None: shown by its slug
    aliases: List[str] = []
    description: Optional[str] = None      # one sentence on what it is about (`domain.project_names`); None: none yet
    # The mode the project starts in and why; Optional so a draft stored before modes still parses (its save is refused).
    mode: Optional[str] = None
    mode_reason: Optional[str] = None


class BindPayload(BaseModel):
    """What a `bind` draft writes: the channel `ProjectDraft.slug` is bound to; the place (the same channel); whether
    the project was closed when proposed (`reopens`: the save reopens it, and the owner is shown a reopen); whether its
    type is led by a programme (`programme`, for the turn after the save)."""
    model_config = ConfigDict(extra="forbid")
    channel: ProposalChannel
    origin: str
    reopens: bool = False
    programme: bool = False


class ModulePayload(BaseModel):
    """What an `attach` or `detach` draft writes: the module with its parameters, the project's modules as the proposal
    read them (`expected`: the save is refused when they changed), the project's channel and the place; for a removal,
    what the owner is shown: the module's files that stay as plain files and the `state.md` sections that leave at
    the next fold."""
    model_config = ConfigDict(extra="forbid")
    module: AttachedModule
    expected: List[AttachedModule]
    channel_id: str
    origin: str
    files: List[str] = []
    sections: List[str] = []


class ModelPayload(BaseModel):
    """What a `model` draft writes: the new execution setting, the one it replaces (`previous`: the save is refused
    when the project's setting changed meanwhile), the project's channel and the place, what the owner is shown (the
    cost class and the ratio to the main setting, from the cost table at drafting, and the trade-off), and whether a
    second button also starts the session fresh (`fresh_offered`)."""
    model_config = ConfigDict(extra="forbid")
    execution: ProjectExecutionSetting
    previous: ProjectExecutionSetting
    channel_id: str
    origin: str
    trade_off: str
    fresh_offered: bool = False
    cost_class: Optional[str] = None
    ratio: Optional[float] = None


class ModePayload(BaseModel):
    """What a `mode` draft writes: the mode appended to the project's history (or to the child's named by
    `subproject`), the mode the proposal read (`previous`: the save is refused when it changed meanwhile), the
    project's channel and the place."""
    model_config = ConfigDict(extra="forbid")
    mode: str
    previous: Optional[str] = None
    channel_id: str
    origin: str
    subproject: Optional[str] = None


class UnbindPayload(BaseModel):
    """What an `unbind` draft writes: nothing but the channel the project leaves, and the place (the same channel)."""
    model_config = ConfigDict(extra="forbid")
    channel_id: str
    origin: str


class ArchivePayload(BaseModel):
    """What an `archive` draft writes: the owner's close of `ProjectDraft.slug` with `outcome` (one of its type's
    `close_statuses`); the project's channel the close was proposed in (None: proposed in the owner's main chat, where
    the project's own channel, if any, is released at the save); the place."""
    model_config = ConfigDict(extra="forbid")
    outcome: str
    channel_id: Optional[str] = None
    origin: str
    # The close of each child open at the proposal, each with its own summary (one press closes the family), and the
    # digest of the children list the proposal read (None: a project without children, or a draft from before them).
    subproject_closes: List[CloseSpec] = []
    children_digest: Optional[str] = None


class RenamePayload(BaseModel):
    """What a `rename` draft writes: the project's new title, aliases and description (the description as it stands
    after the save: the one it had when the proposal leaves it unchanged), the ones the proposal read (`previous_*`:
    the save is refused when they changed meanwhile), the project's channel the rename was proposed in (None: proposed
    in the owner's main chat), and the place. The slug, the files and the channel stay as they are. A draft stored
    before descriptions has None in both description fields and writes None over None."""
    model_config = ConfigDict(extra="forbid")
    title: str
    aliases: List[str] = []
    description: Optional[str] = None
    previous_title: Optional[str] = None
    previous_aliases: List[str] = []
    previous_description: Optional[str] = None
    channel_id: Optional[str] = None
    origin: str
    subproject: Optional[str] = None    # the child renamed (None: the project itself)


class OpenSpec(BaseModel):
    """One child a structure proposal opens: its id (the next free one at the proposal), title, aliases, purpose
    (`description`, one line), type, mode and why, the body of its Brief, and the closed child it replaces (a type
    change)."""
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str
    aliases: List[str]
    description: str
    template: str
    mode: Optional[str]
    mode_reason: Optional[str]
    brief: str
    replaces: Optional[str]


class CloseSpec(BaseModel):
    """One child a proposal closes: its id, the outcome and the summary the owner's press writes."""
    model_config = ConfigDict(extra="forbid")
    id: str
    outcome: str
    summary: SubprojectSummary


class MoveSpec(BaseModel):
    """One item a proposal moves between contours (`""` the parent, or a child id; the target may be an `OpenSpec.id`):
    the item's id, where it leaves and lands, the section heading it lands under, and the item line as read at the
    proposal (shown to the owner). The press records the move; the next fold moves the item and decides there the id
    it takes (`subproject_moves.apply_structure`)."""
    model_config = ConfigDict(extra="forbid")
    item: str
    source: str
    target: str
    target_heading: str
    line: str


class StaySpec(BaseModel):
    """One item the proposal leaves where it is: its id, its contour, and code's words for why it has no home."""
    model_config = ConfigDict(extra="forbid")
    item: str
    source: str
    reason: str


class StructurePayload(BaseModel):
    """What a `subproject`, `restructure` or `close_subproject` draft writes: the children it opens and closes, the
    items it moves and those that stay, the digest of the children list the proposal read (the save is refused when it
    changed), the project's channel and the place."""
    model_config = ConfigDict(extra="forbid")
    opens: List[OpenSpec] = []
    closes: List[CloseSpec] = []
    moves: List[MoveSpec] = []
    stays: List[StaySpec] = []
    children_digest: str
    channel_id: str
    origin: str


ArchivePayload.model_rebuild()   # `subproject_closes` names CloseSpec, defined after it


@dataclass(frozen=True)
class NewProject:
    """A project the owner's save of a proposal creates: its type, its modules with their parameters, the body of its
    owner-only section (the Brief), its execution setting, the names the owner calls it by and its description."""
    project_type: str
    modules: Tuple[AttachedModule, ...]
    brief: str
    execution: ProjectExecutionSetting
    title: Optional[str] = None
    aliases: Tuple[str, ...] = ()
    description: Optional[str] = None
    mode: Optional[str] = None             # the mode the project starts in (None: a type without modes)
    proposal: Optional[str] = None         # the draft code a save passes (None: from the `$project` command)


def _text_problem(name: str, text: str, cap: int) -> Optional[str]:
    if not text.strip():
        return f"{name} is empty"
    if len(text) > cap:
        return f"{name} is {len(text)} characters, over the cap of {cap}"
    return None


def new_project_problem(slug: str, brief: str, reasons: Mapping[str, str]) -> Optional[str]:
    """The one-line refusal of a new-project proposal whose shape is wrong, or None: a slug a project can have (lower
    case letters, digits and hyphens, not a word `$project` reserves); a Brief that says something, within its cap,
    with no line starting a section (`## `), which would split `state.md`; every reason saying something, within its
    cap."""
    if not is_valid_slug(slug) or slug in RESERVED_WORDS:
        return (f"name {slug!r} cannot name a project: lower-case letters, digits and hyphens, at most 64, starting "
                f"with a letter or digit, and none of {sorted(RESERVED_WORDS)}")
    problem = _text_problem("brief", brief, BRIEF_MAX_CHARS)
    if problem is not None:
        return problem
    if any(line.startswith(_HEADING_LINE) for line in brief.split("\n")):
        return "a line of the brief starts with '## ', which would start another section of state.md"
    for name, text in reasons.items():
        problem = _text_problem(name, text, REASON_MAX_CHARS)
        if problem is not None:
            return problem
    return None


def execution_problem(setting: ProjectExecutionSetting, providers: Sequence[str],
                      tier_floors: Mapping[str, PerformanceTier] = MappingProxyType({})) -> Optional[str]:
    """The refusal of an execution setting Smart cannot run on, or None: a provider Smart may run on here, one of the
    tiers a project is offered at, at or above the provider's project tier floor (`tier_floors`, the catalogue's), and
    a thinking effort Smart takes (or none)."""
    if setting.provider not in providers:
        return f"provider {setting.provider!r} is not one Smart runs on here; one of {list(providers)}"
    if setting.tier not in SMART_TIERS:
        return f"tier {setting.tier.value!r} is not offered; one of {[t.value for t in SMART_TIERS]}"
    floor = tier_floors.get(setting.provider)
    if floor is not None and lift_to_floor(setting.tier, floor) is not setting.tier:
        return (f"provider {setting.provider!r} runs a project at tier {floor.value!r} or above; "
                f"tier {setting.tier.value!r} is not offered there")
    if setting.thinking_effort is not None and setting.thinking_effort not in THINKING_EFFORTS:
        return f"thinking effort {setting.thinking_effort!r} is not one of {list(THINKING_EFFORTS)}"
    return None


def proposal_key(kind: str, origin: str, essentials: Mapping[str, Any]) -> str:
    """The key of a proposal's identity: its kind, its place and what its save would write (`essentials`, made JSON
    with sorted keys)."""
    blob = json.dumps({"kind": kind, "origin": origin, "essentials": essentials}, sort_keys=True, ensure_ascii=False,
                      default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]
