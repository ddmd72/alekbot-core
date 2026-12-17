"""The learning clock: once per learner day, inside the profile's window, raise the review round into a Learning
project's own run (build plan §2.4). It wakes only for a task, never for a fact alone: the code signals are worked out
at the start of every Learning run, this one among them (`services.learning_signal_reader`), never by the clock.

A `/worker` task (`learning_clock`, hourly, no payload). Code keeps the rhythm in stored state, never in a task's name:
`claim_clock_round` takes the learner's day in one transaction, so a retry raises nothing twice. A claimed round whose
delivery then fails is not raised again that day (one missed round beats a doubled one; the failure is logged).

Per user: the stored user is read fresh and an inactive one is skipped. Per non-archived Learning project: no profile
`window_start` -> skipped and logged; before the window -> skipped; today already claimed -> stopped. The round is
`word_schedule.due_today` over `words.md`; nothing due starts no run.

Public interface:
    LearningClockService(...)                  an instance is a `WorkerTask`
    tick(now_utc) -> dict                      the counts of one pass
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional, Tuple

from ..domain.learning_clock_round import round_day
from ..domain.learning_clock_texts import EVENT_HEADER, alert_frame, round_line
from ..domain.learning_signal import LEARNING_CLOCK_ORIGIN
from ..domain.learning_signal_finders import known_words
from ..domain.notification_kind import NotificationKind
from ..domain.notify_result import is_retryable_failure
from ..domain.project import Project
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import read_registry
from ..domain.project_template import (WINDOW_START_FIELD, LedgerFile, ProjectTemplate, ProjectType,
                                       RegistryRole)
from ..domain.turn_event import TurnEvent
from ..domain.user import UserProfile
from ..domain.word_schedule import DueWord, due_today
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService

TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]


class LearningClockService:
    """Raises the daily round into each Learning project's run; a `WorkerTask`."""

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
        due = await self._due(user.user_id, project, words, day)
        if not due:
            logger.info("[LearningClock] %s: nothing due on %s", who, day.isoformat())
            return False
        await self._ensure_agents(user.user_id)
        result = await self._notifications.notify(
            user_id=user.user_id, account_id=user.account_id or "", system_alert=alert_frame(project.slug),
            kind=NotificationKind.REMINDER, agent_id_override=f"smart_response_agent_{user.user_id}",
            suppress_transient_retry=True, origin_detail=LEARNING_CLOCK_ORIGIN, project_slug=project.slug,
            turn_event=TurnEvent(EVENT_HEADER, (round_line(len(due)),)))
        logger.info("[LearningClock] %s: round %s words=%d delivered=%s", who, day.isoformat(), len(due),
                    result.delivered)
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

    async def _due(self, user_id: str, project: Project, words: LedgerFile, day: date) -> List[DueWord]:
        """The words due on `day`: the round."""
        known = known_words(read_registry(await self._text(user_id, project.slug, words), words))
        due, _later = due_today(known, day)
        return list(due)
