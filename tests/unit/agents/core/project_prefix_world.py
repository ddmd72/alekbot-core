"""The world of the one-prefix-per-generation tests (PROJECT_CHANNELS_RFC §5.3;
decisions/project_prefix_frozen_per_generation.md).

Real below the model: `FirestoreProjectStore` and the session store on one evaluating Firestore fake,
`ProjectSessionService`, `ProjectPromptService` with the real `ProjectPrefixService`, the real `ProjectHistoryReader`,
and the real `UserNotificationService` with the real `ProjectSessionTarget` over in-memory channel bindings. Every run
is a real Smart over a scripted model, resolved the way a project run resolves it (the project's setting through the
"smart" strategy entry, behind the real caching proxy; `Resolver` of the keep-alive tests), for Claude or OpenAI.

The owner's turn is delivered and stored as the chat handler does it (`owner_turn`): the context the handler builds
(the history ids, the project's setting, the turn id, `interactive_delivery`), then the stored owner turn with the
instant, the history mark and the frame Smart returned. Every other run goes through `notify` exactly as its producer
calls it (`run`), and notify stores it. The prompt builder renders what an account holds now into the system prompt
(facts, standing directives, location, the skills catalog) and the per-turn parts into `turn_parts_out`, as the real
assembly does for a project request, so a drift of the account mid-generation shows in the bytes.

`Process` is one process's view of the same database: its own prompt service (its own block cache) and its own agents.
"""
from __future__ import annotations

import inspect
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.firestore_session_store import FirestoreSessionStore
from src.composition.project_history_reader import ProjectHistoryReader
from src.domain.agent import AgentStatus
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.learning_clock_texts import ALERT_FRAME, EVENT_HEADER, round_line
from src.domain.learning_signal import LEARNING_CLOCK_ORIGIN
from src.domain.llm import PROMPT_CACHE_BOUNDARY, LLMRequest
from src.domain.notification_kind import NotificationKind
from src.domain.project import (
    HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, PendingFold, ProjectExecutionSetting, SessionCut,
    message_instant, project_session_id,
)
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DRAFT_EVENT_ORIGIN, DraftEventResult, draft_event_frame, draft_event_label
from src.domain.project_draft_event_texts import render_event_header
from src.domain.project_turn_keys import (
    HISTORY_MARK_METADATA_KEY, PROJECT_EXECUTION_KEY, REQUEST_FRAME_METADATA_KEY, TOOL_ACTIVITY_METADATA_KEY,
    USER_MESSAGE_AT_METADATA_KEY,
)
from src.domain.system_fingerprint import render_session_key
from src.domain.turn_event import TurnEvent
from src.domain.tutor_call_review_texts import TUTOR_CALL_ORIGIN, alert_frame, event_header
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.user import PerformanceTier, UserBotConfig
from src.domain.voice_note import voice_note_path
from src.domain.voice_note_wake_texts import VOICE_NOTES_WAKE_ORIGIN
from src.domain.voice_note_wake_texts import alert_frame as wake_alert_frame
from src.domain.voice_note_wake_texts import event_header as wake_event_header
from src.domain.voice_note_wake_texts import history_line as wake_history_line
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.services.execute_reminder_task import REMINDER_FRAMING_SUFFIX
from src.services.project_draft_event_task import DRAFT_EVENT_KIND
from src.services.project_prefix_service import ProjectPrefixService
from src.services.project_prompt_service import ProjectPromptService
from src.services.project_session_service import ProjectSessionService
from src.services.project_session_target import ProjectSessionTarget
from src.services.tutor_call_review_task import CALL_REVIEW_KIND as TUTOR_CALL_KIND
from src.services.user_notification_service import UserNotificationService
from src.services.voice_note_wake import WAKE_KIND as VOICE_NOTES_WAKE_KIND
from tests.support.denied_profile import coordinator_denying
from tests.support.fact_review_world import FakeChannelBindings, FakeNotificationState
from tests.support.firestore_eval import EvalDb
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.support.tool_e2e import StubPromptBuilder, smart_message, smart_rig
from tests.unit.agents.core.turn_key_world import KEY
from tests.unit.agents.test_project_keepalive_agent import PROVIDERS, Resolver
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER, ACCOUNT, SLUG, ROOM, ZONE = "usr-1", "acc-1", "garden-shed", "C0SHED", "Europe/Lisbon"
CHANNEL = f"{USER}:{ROOM}"
DIGEST_KEY = b"k" * 32
OWN = ("Alex wants a plan for the garden shed at 12 Oak Street in Springfield",
       "Alex wants the shed roof fixed before the rain",
       "Alex wants the roofing felt ordered for the shed")
ANSWER = json.dumps({"full_response": "Roof first, then the door.", "response_summary": "Roof first.",
                     "rich_content": None, "link_list": []})
EMAIL = [{"id": "m-1", "from": "Kim <kim@example.com>", "subject": "Garden plan 2026/27",
          "snippet": "The north bed goes in first; roses in March."}]
TASK_ALERT = "External task t-1 for «price the roofing felt» ended. Note for this moment: tell Alex the felt price."
TASK_HISTORY = "External task t-1 for «price the roofing felt» ended."
# notify's default framing suffix (every kind but the reminder and the draft event keeps it).
_FRAMING = inspect.signature(UserNotificationService.notify).parameters["framing_suffix"].default


@dataclass
class Account:
    """What the main chat knows about the owner now: it changes between runs in the drift tests."""
    facts: List[str] = field(default_factory=lambda: ["Alex lives at 12 Oak Street in Springfield"])
    directives: List[str] = field(default_factory=lambda: ["Answer in short paragraphs"])
    location: str = "Springfield"
    skills: List[Tuple[str, str]] = field(default_factory=lambda: [("shed-check", "When the shed is checked")])
    parts: List[str] = field(default_factory=lambda: ["active_reminders { shed check }"])
    tokens: str = "SYSTEM"          # the prompt tokens' text (the assembly's static template)


class AccountPromptBuilder(StubPromptBuilder):
    """A project request's assembly as the prefix sees it: the static part (before the boundary) holds the account's
    facts, directives, location and the skills catalog Smart rendered, then the extra static blocks (the project
    block); the per-turn parts go to `turn_parts_out`; the session key is last."""

    def __init__(self, account: Account) -> None:
        super().__init__()
        self.account = account

    async def build_for_agent(self, **kwargs: Any) -> str:  # type: ignore[override]
        self.calls.append(kwargs)
        a = self.account
        if kwargs.get("template_out") is not None:
            kwargs["template_out"].append(a.tokens)
        out = (a.tokens + "\n" + f"user_location: {a.location}\nfacts: {'; '.join(a.facts)}\n"
               + f"standing_directives: {'; '.join(a.directives)}\n" + (kwargs.get("skills_catalog") or "") + "\n"
               + "\n\n".join(kwargs.get("extra_static_blocks") or []) + "\n" + PROMPT_CACHE_BOUNDARY + "\n")
        parts = [*a.parts, "current_datetime: " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")]
        if kwargs.get("turn_parts_out") is not None:
            kwargs["turn_parts_out"].extend(parts)
        else:
            out += "\n".join(parts) + "\n"
        if kwargs.get("session_key"):
            out += render_session_key(kwargs["session_key"])
        return out


class _Skills:
    def __init__(self, account: Account) -> None:
        self.account = account

    async def list_skills(self, user_id, project_type=None):
        from src.domain.skill import Skill
        return [Skill(name=n, description=d, body="Look at the roof first.", version=1) for n, d in self.account.skills]

    async def draft(self, user_id, skill, changes):    # pragma: no cover - no run here drafts
        raise AssertionError("no draft in these runs")


class _ProjectTexts:
    def brief_heading(self, project_type: str) -> str:
        return "Brief"

    async def draft(self, *args, **kwargs):            # pragma: no cover - no run here drafts
        raise AssertionError("no draft in these runs")


class _NoPlace:
    async def place(self, *args):
        return None


class _NoJobs:
    async def list_running(self, user_id):
        return []


class _Facts:
    """The biographical read Smart makes (`get_biographical_context_cached`): the account's facts now."""

    def __init__(self, account: Account) -> None:
        self.account = account

    async def get_biographical_context_cached(self, owner_id: str, limit: int = 100):
        return [{"content": fact} for fact in self.account.facts]


class _Channel:
    def __init__(self) -> None:
        self.texts: List[str] = []

    async def send_long_text(self, text: str, **kwargs) -> dict:
        self.texts.append(text)
        return {"ts": "1"}


class _Channels:
    def __init__(self) -> None:
        self.channels: Dict[tuple, _Channel] = {}

    def create(self, platform: str, channel_id: str) -> _Channel:
        return self.channels.setdefault((platform, channel_id), _Channel())


class Process:
    """One process: its own project prompt service (its own block cache) over the shared store; its own agents."""

    def __init__(self, world: "PrefixWorld", digest_key: bytes = DIGEST_KEY, *, sees_stored_prefix: bool = True) -> None:
        """`sees_stored_prefix=False`: the process's prefix service has a store of its own, empty, so it builds every
        prefix itself and stores none (what a process does before any prefix of the generation is stored)."""
        self.world = world
        prefix_store = world.store if sees_stored_prefix else FirestoreProjectStore(EvalDb(), "eval_projects")
        self.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=digest_key,
                                            prefixes=ProjectPrefixService(prefix_store))

    def smart(self, llm):
        w = self.world
        return smart_rig(
            llm, user_id=USER, prompt_builder=AccountPromptBuilder(w.account), session_store=w.reader,
            resolver=Resolver(llm, w.provider, w.model, w.capabilities), user_timezone=w.zone,
            coordinator=coordinator_denying({}), user_config=UserBotConfig(external_tasks_enabled=True),
            repository=_Facts(w.account), skill_service=_Skills(w.account), project_texts=_ProjectTexts(),
            project_management=_NoPlace(), long_turn_registry=_NoJobs(), project_prompts=self.prompts,
            turn_key_source=lambda: KEY)


class PrefixWorld:
    """See the module docstring."""

    def __init__(self, provider: str = "claude", db: Optional[EvalDb] = None,
                 digest_key: bytes = DIGEST_KEY, zone: str = ZONE) -> None:
        self.provider = provider
        self.zone = zone
        self.model, self.capabilities = PROVIDERS[provider]
        self.setting = ProjectExecutionSetting(provider=provider, tier=PerformanceTier.PERFORMANCE,
                                               thinking_effort="high")
        self.db = db if db is not None else EvalDb()
        self.store = FirestoreProjectStore(self.db, "eval_projects")
        self.workspace = InMemoryWorkspaceStore()
        self.sessions = ProjectSessionService(self.store, draw_key=lambda: KEY)
        self.chat = FirestoreSessionStore(self.db, collection_prefix="eval_")
        self.reader = ProjectHistoryReader(self.chat, self.sessions)
        self.account = Account()
        self.process = Process(self, digest_key)
        self.state = FakeNotificationState(datetime(2026, 11, 2, tzinfo=timezone.utc))
        self.bindings = FakeChannelBindings()
        self.channels = _Channels()
        self.notifier = UserNotificationService(
            state_repo=self.state, channel_factory=self.channels, coordinator=self,
            notification_sla=NOTIFICATION_SLA, session_store=self.chat,
            project_target=ProjectSessionTarget(self.bindings, self.sessions))
        self.requests: List[LLMRequest] = []
        self.turns = 0

    async def create(self) -> "PrefixWorld":
        await self.sessions.create_project(USER, SLUG, "demo-template", self.setting, state_snapshot="Roof: open")
        await self.store.set_bound_channel(USER, SLUG, ROOM)
        await self.bindings.save(ChannelBinding(channel_id=ROOM, agent_type="project", intent="project",
                                                created_by=USER, kind=BINDING_KIND_PROJECT, project_slug=SLUG))
        await self.state.save_primary(USER, "slack", "D0PRIMARY")
        return self

    async def cut(self) -> None:
        """The fold's cut through the store (a pending fold, then the commit): the next generation starts after every
        stored turn, with a new snapshot."""
        project = await self.store.get_project(USER, SLUG)
        assert project is not None
        state = project.session
        fold = PendingFold(fold_id=f"fold-{state.generation}", generation=state.generation,
                           active_from_seq=state.next_seq, kept_seqs=[], output={"keep": []},
                           stored_at=datetime(2026, 11, 2, tzinfo=timezone.utc))
        assert await self.store.save_pending_fold(USER, SLUG, fold) is not None
        assert await self.store.commit_cut(USER, SLUG, SessionCut(
            fold_id=fold.fold_id, expected_generation=state.generation, active_from_seq=state.next_seq, kept_seqs=[],
            state_snapshot="Roof: done"))

    # -- the runs ------------------------------------------------------------------------------------------------

    async def route_message(self, message, process: Optional[Process] = None):
        """notify's coordinator: one real Smart over a one-answer script."""
        llm = ScriptedLLM([tools(("deliver_response", {"response": ANSWER}))])
        response = await (process or self.process).smart(llm).execute(message)
        assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
        self.requests.append(llm.requests[0])
        return response

    async def owner_turn(self, own: str, process: Optional[Process] = None) -> LLMRequest:
        """The owner's turn as the chat handler delivers it and stores it (`_save_project_owner_turn`)."""
        self.turns += 1
        turn_id = f"{ROOM}:{self.turns}"
        message = smart_message(
            own, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL, origin_platform="slack",
            origin_channel_id=ROOM, metadata={"channel_type": "channel"},
            **{HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
               PROJECT_EXECUTION_KEY: self.setting.model_dump(mode="json"), TURN_ID_CONTEXT_KEY: turn_id})
        response = await self.route_message(message, process)
        meta = response.metadata
        started = await self.sessions.mark_owner_turn_start(USER, SLUG)
        turn = await self.sessions.append_owner_turn(
            USER, SLUG, turn_id=turn_id, started_at=started, text=own,
            tool_activity=meta.get(TOOL_ACTIVITY_METADATA_KEY) or "", answer=response.result.text, prompt_tokens=None,
            message_at=message_instant(meta[USER_MESSAGE_AT_METADATA_KEY]),
            history_mark=meta.get(HISTORY_MARK_METADATA_KEY))
        assert turn is not None
        frame = meta[REQUEST_FRAME_METADATA_KEY]
        await self.sessions.save_request_frame(USER, SLUG, frame.model_copy(update={"owner_seq": turn.seq}))
        return self.requests[-1]

    async def run(self, kind: str, process: Optional[Process] = None) -> LLMRequest:
        """One run of `kind` (a Smart run kind of the registry), as its producer starts it."""
        if kind in ("owner_turn", "late_answer"):
            # A late answer is the same Smart run as the owner's turn; the handler stores it as the owner turn too.
            return await self.owner_turn(OWN[1], process)
        before = len(self.requests)
        call: Callable[..., Any] = self.notifier.notify
        if process is not None:
            self.notifier._coordinator = _Bound(self, process)
        try:
            result = await call(USER, ACCOUNT, agent_id_override=f"smart_response_agent_{USER}", **_NOTIFY[kind])
        finally:
            self.notifier._coordinator = self
        assert result.delivered is True, result
        assert len(self.requests) == before + 1
        return self.requests[-1]


class _Bound:
    def __init__(self, world: PrefixWorld, process: Process) -> None:
        self.world, self.process = world, process

    async def route_message(self, message):
        return await self.world.route_message(message, self.process)


_ROOM = {"channel_id_override": ROOM, "platform_override": "slack"}
# Each background run kind as its producer calls notify (execute_reminder_task, external_task_delivery_task,
# project_draft_event_task, daily_email_review_task, learning_clock_service, tutor_call_review_task, voice_note_wake):
# the same keywords, invented values. The daily review and the voice-notes wake-up name no channel in production (they
# land in the primary); `_ROOM` stands for a primary that is the project's workroom.
_NOTIFY: Dict[str, Dict[str, Any]] = {
    "project_reminder": dict(
        system_alert="The reminder «check the shed roof» is due now.", kind=NotificationKind.REMINDER,
        framing_suffix=REMINDER_FRAMING_SUFFIX, origin_detail="execute_reminder", suppress_transient_retry=True,
        fire_key="reminder:n1@2026-11-02T09:00:00+00:00", project_slug=SLUG),
    "external_task_delivery": dict(
        system_alert=TASK_ALERT, kind=NotificationKind.EXTERNAL_TASK,
        system_alert_summary="External task t-1 for price the roofing felt ended", system_alert_history=TASK_HISTORY,
        origin_detail="external_task_deliver", suppress_transient_retry=True, **_ROOM),
    "draft_event": dict(
        system_alert=draft_event_label(SLUG, "d-1", ProjectDraftKind.RULES, DraftEventResult.DONE),
        system_alert_history=draft_event_frame(SLUG, "d-1", ProjectDraftKind.RULES, DraftEventResult.DONE),
        framing_suffix="", kind=DRAFT_EVENT_KIND, origin_detail=DRAFT_EVENT_ORIGIN, suppress_transient_retry=True,
        fire_key="draft:d-1:done", project_slug=SLUG,
        turn_event=TurnEvent(header=render_event_header(ProjectDraftKind.RULES, SLUG, "d-1", DraftEventResult.DONE),
                             lines=("rules.md: the roof comes first",))),
    "daily_email_review": dict(
        system_alert="Daily email review: one new email.", kind=NotificationKind.DAILY_DIGEST,
        email_for_triage=EMAIL, origin_detail="daily_email_review", suppress_transient_retry=True, **_ROOM),
    "learning_clock": dict(
        system_alert=ALERT_FRAME, kind=NotificationKind.REMINDER, suppress_transient_retry=True,
        origin_detail=LEARNING_CLOCK_ORIGIN, project_slug=SLUG, turn_event=TurnEvent(EVENT_HEADER, (round_line(3),))),
    "tutor_call": dict(
        system_alert=alert_frame(f"projects/{SLUG}/calls/call-2026-11-02-090000.md"), kind=TUTOR_CALL_KIND,
        suppress_transient_retry=True, origin_detail=TUTOR_CALL_ORIGIN, project_slug=SLUG,
        turn_event=TurnEvent(event_header(f"projects/{SLUG}/calls/call-2026-11-02-090000.md"),
                             ("# Lesson call", "", "> Hola", "", "¡Hola!"))),
    "voice_notes_wake": dict(
        system_alert=wake_alert_frame(1), kind=VOICE_NOTES_WAKE_KIND, suppress_transient_retry=True,
        origin_detail=VOICE_NOTES_WAKE_ORIGIN, fire_key=f"{VOICE_NOTES_WAKE_ORIGIN}:n1",
        framing_suffix="", system_alert_summary=wake_history_line(1), system_alert_history=wake_history_line(1),
        turn_event=TurnEvent(wake_event_header(True),
                             (voice_note_path(datetime(2026, 11, 2, 9, 0), "5f0c2a7e-note-one"),)),
        **_ROOM),
}
