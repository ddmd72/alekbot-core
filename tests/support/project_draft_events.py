"""Examples and fakes for the turn after a project draft's save (`domain.project_draft_event`): one draft of every kind
for the owner Alex Doe (`usr-1`, account `acc-1`) and Alex's garden-shed project, worked in the channel `C0SHED1`, with
Alex's main chat the DM `D0ALEX1`; a recorder of the events the save hands over; a notification service that records the
runs it is asked for and answers what a test scripts.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.domain.agent import AgentStatus
from src.domain.exceptions import ProjectDraftRefused
from src.domain.notify_result import NotifyResult
from src.domain.project import AttachedModule, ProjectExecutionSetting
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind, ProjectDraftSaved
from src.domain.project_owner_text import OwnerTextPayload
from src.domain.project_proposal import (
    ArchivePayload,
    BindPayload,
    ModelPayload,
    ModePayload,
    ModulePayload,
    NewProjectPayload,
    ProposalChannel,
    RenamePayload,
    StructurePayload,
    UnbindPayload,
)
from src.domain.ui_messages import UIMessage
from src.domain.user import PerformanceTier

USER, ACCOUNT = "usr-1", "acc-1"
SLUG = "garden-shed"
SHED, DM = "C0SHED1", "D0ALEX1"
HERE = f"slack:{SHED}"
MAIN = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED, thinking_effort="medium")
CHEAP = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
TOOLS = AttachedModule(name="catalogue", params={"kind": "tools"})
BRIEF = "Purpose: a garden shed by June.\nDone when: the shed stands and locks."


def _payload(kind: ProjectDraftKind, *, here: bool = True, reopens: bool = False) -> Any:
    if kind is ProjectDraftKind.CREATE:
        channel = ProposalChannel(platform="slack", channel_id=SHED, channel_type="channel") if here else None
        return NewProjectPayload(project_type="goal", modules=[TOOLS], brief=BRIEF, execution=CHEAP, channel=channel,
                                 origin=HERE if here else f"slack:{DM}", type_reason="It ends once the shed stands.",
                                 modules_reason="The tools keep coming back.", model_reason="Short notes.")
    if kind is ProjectDraftKind.BIND:
        return BindPayload(channel=ProposalChannel(platform="slack", channel_id=SHED, channel_type="channel"),
                           origin=HERE, reopens=reopens)
    if kind in (ProjectDraftKind.ATTACH, ProjectDraftKind.DETACH):
        return ModulePayload(module=TOOLS, expected=[], channel_id=SHED, origin=HERE)
    if kind is ProjectDraftKind.MODEL:
        return ModelPayload(execution=CHEAP, previous=MAIN, channel_id=SHED, origin=HERE, trade_off="Shorter answers.",
                            fresh_offered=True)
    if kind is ProjectDraftKind.UNBIND:
        return UnbindPayload(channel_id=SHED, origin=HERE)
    if kind is ProjectDraftKind.ARCHIVE:
        return ArchivePayload(outcome="reached", channel_id=SHED, origin=HERE)
    if kind is ProjectDraftKind.RENAME:
        return RenamePayload(title="Garden shed", aliases=["shed"], channel_id=SHED, origin=HERE)
    if kind is ProjectDraftKind.MODE:
        return ModePayload(mode="goal-shaping", previous="goal-mapping", channel_id=SHED, origin=HERE)
    if kind in (ProjectDraftKind.SUBPROJECT, ProjectDraftKind.RESTRUCTURE, ProjectDraftKind.CLOSE_SUBPROJECT):
        return StructurePayload(children_digest="0", channel_id=SHED, origin=HERE)
    return OwnerTextPayload(text="Purpose: a garden shed by June.", base="0", heading="Brief")


def draft(kind: ProjectDraftKind, *, here: bool = True, reopens: bool = False, slug: str = SLUG) -> ProjectDraft:
    """A draft of `kind` for Alex's garden shed (`here`: a new project bound to the shed's channel)."""
    return ProjectDraft(user_id=USER, slug=slug, kind=kind, origin=DraftOrigin.MODEL, reason="The shed needs it.",
                        generation=0, payload=_payload(kind, here=here, reopens=reopens))


class RecordingEvents:
    """`ProjectDraftEvents`: every save and final refusal handed over, as `(what, code, value)`; `failing` raises."""

    def __init__(self, failing: bool = False) -> None:
        self.calls: List[tuple] = []
        self.failing = failing

    async def saved(self, code: str, saved: ProjectDraftSaved) -> None:
        self.calls.append(("saved", code, saved))
        if self.failing:
            raise RuntimeError("Cloud Tasks unavailable")

    async def refused(self, code: str, refused: ProjectDraftRefused) -> None:
        self.calls.append(("refused", code, refused))
        if self.failing:
            raise RuntimeError("Cloud Tasks unavailable")


@dataclass
class Run:
    """One `notify` the task asked for: its positional alert and its keywords."""
    alert: str
    kwargs: Dict[str, Any]


@dataclass
class Notifications:
    """The notification service as the event task uses it: `notify` records the run and answers `results` in turn
    (the last one repeats); `notify_ui_notice` records the notice; `raising` makes `notify` raise."""
    results: List[NotifyResult] = field(default_factory=lambda: [delivered()])
    runs: List[Run] = field(default_factory=list)
    notices: List[tuple] = field(default_factory=list)
    raising: Optional[Exception] = None
    notice_sent: bool = True

    async def notify(self, user_id: str, account_id: str, system_alert: str, **kwargs: Any) -> NotifyResult:
        if self.raising is not None:
            raise self.raising
        self.runs.append(Run(system_alert, dict(kwargs, user_id=user_id, account_id=account_id)))
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]

    async def notify_ui_notice(self, user_id: str, account_id: str, message: UIMessage, **kwargs: Any) -> bool:
        self.notices.append((message, kwargs))
        return self.notice_sent


def delivered() -> NotifyResult:
    return NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, sent=True, turn_started=True)


def not_started(error: str = "no_channel") -> NotifyResult:
    return NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error=error)


def failed_after_start(error: str = "boom") -> NotifyResult:
    return NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error=error, turn_started=True)
