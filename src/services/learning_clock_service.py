"""The learning clock: once per learner day, inside the profile's window, raise the review round and up to three code
signals into a Learning project's own run (build plan §2.4; `domain.learning_signal`).

A `/worker` task (`learning_clock`, hourly, no payload). Code keeps the rhythm in stored state, never in a task's name:
`claim_clock_round` takes the learner's day in one transaction, and every signal is recorded (`record_signal_raise`)
before the run is started, so a retry raises nothing twice. A claimed round whose delivery then fails is not raised again
that day (one missed round beats a doubled one; the failure is logged).

Per user: the stored user is read fresh and an inactive one is skipped. Per non-archived Learning project: no profile
`window_start` -> skipped and logged; before the window -> skipped; today already claimed -> stopped. The round is
`word_schedule.due_today` over `words.md`; the signals are `word_leech.leech_finding` over every readable word, cut by
`take_signals` (the rest wait for a later day: only a taken signal is recorded).

Public interface:
    LearningClockService(...)                  an instance is a `WorkerTask`
    tick(now_utc) -> dict                      the counts of one pass
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional, Tuple

from ..domain.learning_clock_round import round_day
from ..domain.learning_clock_state import RaisedSignal
from ..domain.learning_clock_texts import EVENT_HEADER, alert_frame, leech_fact, round_line
from ..domain.learning_signal import LEARNING_CLOCK_ORIGIN, CodeSignal, SignalKind, take_signals
from ..domain.notification_kind import NotificationKind
from ..domain.notify_result import is_retryable_failure
from ..domain.project import Project
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import read_registry
from ..domain.project_template import (WINDOW_START_FIELD, LedgerFile, ProjectTemplate, ProjectType,
                                       RegistryRole)
from ..domain.turn_event import TurnEvent
from ..domain.user import UserProfile
from ..domain.word_leech import leech_finding
from ..domain.word_schedule import DueWord, clock_from_fields, due_today, out_of_rounds
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService

_WORD_FIELD = "word"
TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]


class LearningClockService:
    """Raises the daily round and the code signals into each Learning project's run; a `WorkerTask`."""

    def __init__(self, *, users: UserRepository, projects: ProjectStorePort, workspace: WorkspaceStorePort,
                 template_of: TemplateOf, notifications: "UserNotificationService",
                 ensure_agents: Callable[[str], Awaitable[Any]],
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._users = users
        self._projects = projects
        self._workspace = workspace
        self._template_of = template_of
        self._notifications = notifications
        self._ensure_agents = ensure_agents
        self._now = now

    async def __call__(self, payload: dict[str, Any], headers: dict[str, Any]) -> Tuple[dict[str, Any], int]:
        return await self.tick(self._now()), 200

    async def tick(self, now_utc: datetime) -> Dict[str, int]:
        """One pass over every user's Learning projects; a failure of one project is logged and the rest go on."""
        counts = {"projects": 0, "raised": 0, "skipped": 0, "errors": 0}
        for listed in await self._users.list_users():
            user = await self._users.get_user(listed.user_id)       # fresh: the lock may have landed since the list
            if user is None or not user.is_active or not user.account_id:
                continue
            for project in await self._projects.list_projects(user.user_id):
                if project.template != ProjectType.LEARNING.value or project.archived is not None:
                    continue
                counts["projects"] += 1
                try:
                    raised = await self._tick_project(user, project, now_utc)
                except Exception as exc:
                    counts["errors"] += 1
                    logger.error("[LearningClock] %s/%s failed: %s", user.user_id[:8], project.slug, exc,
                                 exc_info=True)
                    continue
                counts["raised" if raised else "skipped"] += 1
        logger.info("[LearningClock] pass %s", counts)
        return counts

    async def _tick_project(self, user: UserProfile, project: Project, now_utc: datetime) -> bool:
        who = f"{user.user_id[:8]}/{project.slug}"
        template = await self._template_of(user.user_id, project.slug)
        if template is None:
            logger.warning("[LearningClock] %s: no template, skipped", who)
            return False
        profile, words = (self._ledger(template, RegistryRole.PROFILE), self._ledger(template, RegistryRole.WORDS))
        if profile is None or words is None:
            logger.warning("[LearningClock] %s: the template has no profile or words file, skipped", who)
            return False
        window = await self._window_start(user.user_id, project.slug, profile)
        if not window:
            logger.info("[LearningClock] %s: no window_start in profile.md, skipped", who)
            return False
        day = round_day(now_utc, user.config.timezone, window)
        if day is None:
            return False
        if not await self._projects.claim_clock_round(user.user_id, project.slug, day):
            logger.info("[LearningClock] %s: round of %s already raised", who, day.isoformat())
            return False
        due, leeches = await self._compute(user.user_id, project, words, day)
        taken, _rest = take_signals(list(leeches))
        recorded = [s for s in taken if await self._projects.record_signal_raise(
            user.user_id, project.slug, RaisedSignal(kind=s.kind.value, subject=leeches[s], raised_on=day))]
        if not due and not recorded:
            logger.info("[LearningClock] %s: nothing due and no signal on %s", who, day.isoformat())
            return False
        lines = [s.line() for s in recorded] + ([round_line(len(due))] if due else [])
        await self._ensure_agents(user.user_id)
        result = await self._notifications.notify(
            user_id=user.user_id, account_id=user.account_id or "", system_alert=alert_frame(project.slug),
            kind=NotificationKind.REMINDER, agent_id_override=f"smart_response_agent_{user.user_id}",
            suppress_transient_retry=True, origin_detail=LEARNING_CLOCK_ORIGIN, project_slug=project.slug,
            turn_event=TurnEvent(EVENT_HEADER, tuple(lines)))
        logger.info("[LearningClock] %s: round %s words=%d signals=%d delivered=%s", who, day.isoformat(), len(due),
                    len(recorded), result.delivered)
        if is_retryable_failure(result):
            logger.error("[LearningClock] %s: the round of %s was claimed but not delivered (%s)", who,
                         day.isoformat(), result.error)
        return True

    @staticmethod
    def _ledger(template: ProjectTemplate, role: RegistryRole) -> Optional[LedgerFile]:
        found = template.ledgers_with_role(role)
        return found[0] if found else None

    async def _text(self, user_id: str, slug: str, ledger: LedgerFile) -> str:
        try:
            blob = await self._workspace.read(user_id, project_file_path(slug, ledger.path))
        except FileNotFoundError:
            return ""
        return blob.data.decode("utf-8", errors="replace")

    async def _window_start(self, user_id: str, slug: str, profile: LedgerFile) -> str:
        records = read_registry(await self._text(user_id, slug, profile), profile)
        fields = next((r.fields for r in records if r.fields is not None), None)
        return (fields or {}).get(WINDOW_START_FIELD, "")

    async def _compute(self, user_id: str, project: Project, words: LedgerFile, day: date
                       ) -> Tuple[List[DueWord], Dict[CodeSignal, str]]:
        """The words due on `day` (the round) and the leech signals of every readable word, each with the record id
        it is about."""
        known: List[DueWord] = []
        for record in read_registry(await self._text(user_id, project.slug, words), words):
            clock = clock_from_fields(record.fields) if record.fields is not None else None
            if clock is not None and record.fields is not None:
                known.append(DueWord(record.record_id, record.fields.get(_WORD_FIELD, ""), clock))
        due, _later = due_today(known, day)
        signals: Dict[CodeSignal, str] = {}
        for word in known:
            if out_of_rounds(word.clock, day):
                continue  # a parked or dropped word: its measure is in force, no signal about it
            last = project.clock.last_raise(SignalKind.WORD_LEECH.value, word.record_id) if project.clock else None
            finding = leech_finding(word.clock.added, word.clock.history, last_raised_on=last)
            if finding is not None:
                signals[CodeSignal(SignalKind.WORD_LEECH,
                                   leech_fact(word.record_id, word.word, finding.reason, finding.fails))] = word.record_id
        return list(due), signals
