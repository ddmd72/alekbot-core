"""The learning clock: once per learner day, inside the profile's window, raise the review round into a Learning
project's own run (build plan §2.4). It wakes only for a task, never for a fact alone: the code signals are worked out
at the start of every Learning run, this one among them (`services.learning_signal_reader`), never by the clock.

A `/worker` task (`learning_clock`, hourly, no payload). Code keeps the rhythm in stored state, never in a task's name:
`claim_clock_round` takes the learner's day in one transaction, so a retry raises nothing twice. A claimed round whose
delivery then fails is not raised again that day (one missed round beats a doubled one; the failure is logged).

Per user: the stored user is read fresh and an inactive one is skipped. Per non-archived Learning project: a project
whose Passport says `paused` (`state.md`, the status the folds write) -> skipped, nothing sent; no profile
`window_start` -> skipped and logged; before the window -> skipped; today already claimed -> stopped.

The silence ladder (`domain.learning_silence`, method P18), computed on the claimed day from what is stored, nothing
kept for it: the learner's last active day is the latest of the last owner turn stored in the project (in the learner's
zone), the last call with the voice tutor kept in its `calls/` folder and the day of the last call bound to it, sent or
not, recorded on its clock (`learning_silence.project_last_active_day`). By the days since (`clock_step`): the round,
`word_schedule.due_today` over `words.md` at `round_cap` (cut after two full silent days); on the day the silence reaches
a week, the comeback line instead of the round; past that day, nothing until the learner is active again.

The round's day with nothing due (`domain.learning_lesson_offer`): when the next lesson can be offered (none added
today, the learner active within three days, a block a lesson may be for: `topic_map.next_block`) and the clock's last
message was answered (`LearningClockState.last_sent_on`), one lesson offer naming that block; otherwise no run. A
project with no topic map gets no offer: it is in its start assessment, whose plan waits for the learner. A day with
words due runs the round; while the last message was answered its line names the next block as the next step, and an
unanswered message leaves the plain round line. A named next block (offer or round) carries the topics left waiting
(`learning_lesson_offer.waiting_topics`) as counted facts the model may choose one from. A round or an offer that went
out (delivered, or a send that may have left) records its day (`ProjectStorePort.record_clock_sent`); the comeback line
records nothing.

Public interface:
    LearningClockService(...)                  an instance is a `WorkerTask`
    tick(now_utc) -> dict                      the counts of one pass
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional, Sequence, Tuple

from ..domain.learning_clock_round import round_day
from ..domain.learning_clock_texts import EVENT_HEADER, alert_frame, comeback_line, lesson_offer_line, round_line
from ..domain.learning_lesson_offer import WaitingTopic, lesson_owed, offer_allowed, waiting_topics
from ..domain.learning_signal import LEARNING_CLOCK_ORIGIN
from ..domain.learning_signal_finders import known_words
from ..domain.learning_silence import ClockStep, clock_step, project_last_active_day, quiet_days, round_cap
from ..domain.notification_kind import NotificationKind
from ..domain.notify_result import is_retryable_failure
from ..domain.project import Project
from ..domain.project_fold import passport_status
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import read_registry
from ..domain.project_template import (STATE_FILE, WINDOW_START_FIELD, LedgerFile, ProjectTemplate, ProjectType,
                                       RegistryRole)
from ..domain.topic_map import Block, Phrase, next_block, read_blocks, read_phrases
from ..domain.turn_event import TurnEvent
from ..domain.tutor_call_review_texts import call_file_path
from ..domain.user import UserProfile
from ..domain.word_schedule import due_today
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService

TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]

_PAUSED = "paused"   # the Learning type's status (template.yaml `status_values`) that stops the clock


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
        if passport_status(await self._file(user.user_id, project.slug, STATE_FILE), template) == _PAUSED:
            logger.info("[LearningClock] %s: paused, skipped", who)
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
        last_active = await self._last_active_day(user, project)
        step = clock_step(last_active, day)
        quiet = quiet_days(last_active, day)
        if step is ClockStep.NONE:
            logger.info("[LearningClock] %s: quiet for %d days on %s, past the comeback day; nothing sent", who, quiet,
                        day.isoformat())
            return False
        kind = step.value
        if step is ClockStep.COMEBACK and last_active is not None:
            line, words_due = comeback_line(last_active, quiet), 0
        else:
            words_text = await self._file(user.user_id, project.slug, words.path)
            phrases = read_phrases(words, words_text)
            blocks = await self._blocks(user.user_id, project.slug, template)
            last_sent = project.clock.last_sent_on if project.clock is not None else None
            upcoming = next_block(blocks, phrases) if offer_allowed(last_sent, last_active) else None
            waiting = waiting_topics(blocks, phrases, day, upcoming.topic) if upcoming is not None else ()
            words_due = self._due_count(words, words_text, day, round_cap(last_active, day))
            if words_due:
                line = round_line(words_due, (upcoming.name, upcoming.topic) if upcoming is not None else None,
                                  waiting)
            else:
                offer = self._offer_line(who, day, last_active, last_sent, phrases, upcoming, waiting)
                if offer is None:
                    return False
                line, kind = offer, "lesson offer"
        await self._ensure_agents(user.user_id)
        result = await self._notifications.notify(
            user_id=user.user_id, account_id=user.account_id or "", system_alert=alert_frame(project.slug),
            kind=NotificationKind.REMINDER, agent_id_override=f"smart_response_agent_{user.user_id}",
            suppress_transient_retry=True, origin_detail=LEARNING_CLOCK_ORIGIN, project_slug=project.slug,
            turn_event=TurnEvent(EVENT_HEADER, (line,)))
        logger.info("[LearningClock] %s: %s %s words=%d quiet=%d delivered=%s", who, kind, day.isoformat(),
                    words_due, quiet, result.delivered)
        if is_retryable_failure(result):
            logger.error("[LearningClock] %s: the round of %s was claimed but not delivered (%s)", who,
                         day.isoformat(), result.error)
        if step is ClockStep.ROUND and (result.delivered or result.sent):
            await self._projects.record_clock_sent(user.user_id, project.slug, day)
        return True

    @staticmethod
    def _offer_line(who: str, day: date, last_active: Optional[date], last_sent: Optional[date],
                    phrases: Sequence[Phrase], upcoming: Optional[Block],
                    waiting: Sequence[WaitingTopic]) -> Optional[str]:
        """The lesson offer of a day with nothing due (`domain.learning_lesson_offer`), or None (logged) when the
        clock's last message is unanswered (`upcoming` is then None too), or no lesson is owed: none added today with
        recent activity, or no block a lesson may be for (no topic map: the start assessment, whose plan waits for the
        learner; or every block closed)."""
        if not offer_allowed(last_sent, last_active):
            logger.info("[LearningClock] %s: lesson offer held on %s: the message of %s is unanswered (last active %s)",
                        who, day.isoformat(), last_sent, last_active)
            return None
        if upcoming is None or not lesson_owed(phrases, last_active, day):
            logger.info("[LearningClock] %s: nothing due and no lesson owed on %s", who, day.isoformat())
            return None
        return lesson_offer_line(upcoming.name, upcoming.topic, waiting)

    @staticmethod
    def _ledger(template: ProjectTemplate, role: RegistryRole) -> Optional[LedgerFile]:
        found = template.ledgers_with_role(role)
        return found[0] if found else None

    async def _file(self, user_id: str, slug: str, path: str) -> str:
        """A project file's text ("" when it does not exist)."""
        try:
            blob = await self._workspace.read(user_id, project_file_path(slug, path))
        except FileNotFoundError:
            return ""
        return blob.data.decode("utf-8", errors="replace")

    async def _window_start(self, user_id: str, slug: str, profile: LedgerFile) -> str:
        records = read_registry(await self._file(user_id, slug, profile.path), profile)
        fields = next((r.fields for r in records if r.fields is not None), None)
        return (fields or {}).get(WINDOW_START_FIELD, "")

    async def _last_active_day(self, user: UserProfile, project: Project) -> Optional[date]:
        """The learner's last active day (`learning_silence.project_last_active_day`): the stored owner turn, the calls
        kept in the project's `calls/` folder and the bound call day on its clock."""
        entries = await self._workspace.list(user.user_id, call_file_path(project.slug, ""))
        return project_last_active_day(project, user.config.timezone, entries)

    @staticmethod
    def _due_count(words: LedgerFile, words_text: str, day: date, cap: int) -> int:
        """How many words are due on `day`, at most `cap`: the round."""
        due, _later = due_today(known_words(read_registry(words_text, words)), day, cap)
        return len(due)

    async def _blocks(self, user_id: str, slug: str, template: ProjectTemplate) -> Tuple[Block, ...]:
        """The topic map's blocks (none when the template has no map file or the file holds none)."""
        ledger = self._ledger(template, RegistryRole.BLOCKS)
        if ledger is None:
            return ()
        return read_blocks(ledger, await self._file(user_id, slug, ledger.path))
