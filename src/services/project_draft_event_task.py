"""The `project_draft_event` `/worker` task: the turn that follows the owner's save of a project draft
(`domain.project_draft_event`; ENGINEERING § 7 "The turn after a save").

The owner pressed Save (or sent `$project save CODE`); the save wrote, or refused for good, and queued this task; or
he attached a module with `$project add`, and the command queued it (`command_event`). It
starts one background Smart turn through `UserNotificationService.notify`, the way a fired reminder or a delivered
external task does, in the place the proposal was made in (`ProjectDraftEvent.place()`; an owner text's in the
project's workroom, `project_slug`). The turn's user part is the frame `draft_event_frame` (with a saved owner text, or
an attached or removed module's procedure, quoted in it), which history keeps as sent; the keyed header (`render_event_header`) and the change lines and reply
reach the model as a turn-local `TurnEvent`.
The run is not the owner's interactive turn, so Smart offers no proposal tool in it: the event approves nothing new.

A done model switch first posts the one-time line naming the model this turn runs on (`PROJECT_MODEL_FROM_NOW`,
claimed with `claim_model_notice`, so the owner's next turn does not post it again); a failure there is logged and the
turn goes on.

Once per draft and outcome: a mark (`DedupStore`, `ProjectDraftEvent.key`, 7 days) is taken before the turn. A turn
that never started (no channel, the project not read) releases it and answers 503, so Cloud Tasks retries; once the
turn started every outcome is final and the mark stays, as for a reminder fire (a re-run would repeat what the turn
did). A redelivery, or the same outcome queued again, finds the mark and runs nothing. A profile that is gone or
inactive, or without an account, runs nothing (the route's own gate refuses a locked user before this).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Awaitable, Callable, Tuple

from pydantic import ValidationError

from ..domain.notification_kind import NotificationKind
from ..domain.notify_result import NotifyResult, is_empty_answer, is_retryable_failure, is_turn_cap
from ..domain.project_draft import ProjectDraftKind
from ..domain.project_draft_event import (
    DRAFT_EVENT_ORIGIN,
    DraftEventResult,
    ProjectDraftEvent,
)
from ..domain.project_draft_event_texts import render_event_header
from ..domain.run_inputs import draft_press_input
from ..domain.turn_event import TurnEvent
from ..domain.ui_messages import UIMessage
from ..ports.dedup_store import DedupStore
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .background_empty_answer_reporter import BackgroundEmptyAnswerReporter
    from .user_notification_service import UserNotificationService

# The SLA of the turn: one Smart run that reads the event, may take the agreed step with a tool or a delegation, and
# answers; the external task's budget (EXTERNAL_TASK) fits it, and no kind of its own changes how `notify` runs it.
DRAFT_EVENT_KIND = NotificationKind.EXTERNAL_TASK


class ProjectDraftEventTask:
    """Runs one event; a `WorkerTask`."""

    def __init__(self, *, store: ProjectStorePort, marks: DedupStore, users: UserRepository,
                 notification_service: "UserNotificationService", ensure_agents: Callable[[str], Awaitable[Any]],
                 empty_answer_reporter: "BackgroundEmptyAnswerReporter") -> None:
        self._store = store
        self._marks = marks
        self._users = users
        self._notification = notification_service
        self._ensure_agents = ensure_agents
        self._empty_answer_reporter = empty_answer_reporter

    async def __call__(self, payload: dict[str, Any], headers: dict[str, Any]) -> Tuple[dict[str, Any], int]:
        """Outcomes: 400 a body that is not an event; `already` (200) the event's turn ran before; `skipped` (200) no
        active profile with an account; 503 the turn never started (the mark released, Cloud Tasks retries);
        `told` (200) whatever the started turn did, logged. A store error raises (the mark is released first when
        it was taken), so Cloud Tasks retries."""
        try:
            event = ProjectDraftEvent.model_validate({
                "user_id": payload.get("user_id"), "code": payload.get("code"), "kind": payload.get("kind"),
                "slug": payload.get("slug"), "result": payload.get("result"), "outcome": payload.get("outcome"),
                "channel": payload.get("channel"), "changes": payload.get("changes") or [],
                "reply": payload.get("reply") or "", "model": payload.get("model"),
                "saved_text": payload.get("saved_text"), "heading": payload.get("heading") or "",
                "module": payload.get("module") or "", "module_text": payload.get("module_text"),
                "command": payload.get("command") or ""})
        except ValidationError as exc:
            logger.warning("[ProjectDraft] event payload refused: %d problems", exc.error_count())
            return {"error": "not a project draft event"}, 400
        if not await self._marks.try_mark_processed(event.key):
            logger.info("[ProjectDraft] event of %s (%s) already told; skipped", event.code, event.result.value)
            return {"status": "already"}, 200
        try:
            profile = await self._users.get_user(event.user_id)
            if profile is None or not profile.is_active or not profile.account_id:
                logger.info("[ProjectDraft] event of %s: no active profile with an account; nothing run", event.code)
                return {"status": "skipped"}, 200
            await self._ensure_agents(event.user_id)
            await self._model_notice(event, profile.account_id)
            result = await self._turn(event, profile.account_id)
        except Exception:
            await self._marks.release(event.key)
            raise
        if is_retryable_failure(result):
            await self._marks.release(event.key)
            logger.warning("[ProjectDraft] event of %s not told, the turn never started: %s; retried", event.code,
                           result.error or "no channel")
            return {"error": "not delivered"}, 503
        outcome = await self._outcome(result, event)
        logger.info("[ProjectDraft] event told: %s of %s for %s (%s) outcome=%s", event.kind.value, event.slug,
                    event.user_id[:8], event.result.value, outcome)
        return {"status": "told"}, 200

    async def _turn(self, event: ProjectDraftEvent, account_id: str) -> NotifyResult:
        lines = (*event.changes, *((f"The reply the owner was shown: {event.reply}",) if event.reply else ()))
        header = render_event_header(event.kind, event.slug, event.code, event.result, event.command)
        turn_event = TurnEvent(header=header, lines=tuple(lines))
        place = event.place()
        where: dict[str, Any] = ({"channel_id_override": place[1], "platform_override": place[0]} if place is not None
                                 else {"project_slug": event.slug})
        return await self._notification.notify(
            event.user_id, account_id, event.label(), system_alert_history=event.frame(),
            framing_suffix="", turn_event=turn_event,
            kind=DRAFT_EVENT_KIND, agent_id_override=f"smart_response_agent_{event.user_id}",
            # A whole-execution retry re-runs every tool call of the turn; `_call_llm`'s per-call retry covers a blip.
            suppress_transient_retry=True, origin_detail=DRAFT_EVENT_ORIGIN,
            fire_key=f"draft:{event.code}:{event.result.value}", **where,
            # The press is a decision point (owner rule): this one line is its switch.
            run_inputs=(draft_press_input(event.label(), lines),))

    async def _model_notice(self, event: ProjectDraftEvent, account_id: str) -> None:
        """A done model switch: the one-time line naming the model this turn runs on, posted where the turn runs."""
        if event.kind is not ProjectDraftKind.MODEL or event.result is not DraftEventResult.DONE or not event.model:
            return
        place = event.place()
        if place is None:
            return
        try:
            if not await self._store.claim_model_notice(event.user_id, event.slug):
                return
            sent = await self._notification.notify_ui_notice(
                event.user_id, account_id, UIMessage.PROJECT_MODEL_FROM_NOW, channel_id_override=place[1],
                platform_override=place[0], model=event.model)
            if not sent:
                logger.warning("[ProjectDraft] model notice of %s was not delivered", event.slug)
        except Exception:
            logger.error("[ProjectDraft] model notice of %s not posted", event.slug, exc_info=True)

    async def _outcome(self, result: NotifyResult, event: ProjectDraftEvent) -> str:
        """Name and log what the started turn did; none of it is retried."""
        if result.delivered:
            return "ok"
        if is_empty_answer(result):
            await self._empty_answer_reporter.report(DRAFT_EVENT_ORIGIN, event.user_id, event.code)
            return "empty_answer_final"
        if is_turn_cap(result):
            return "turn_cap_final"
        logger.error("[ProjectDraft] the turn after the save of %s failed (agent_status=%s, error=%s, sent=%s); the "
                     "turn started, not retried", event.code, result.agent_status, result.error, result.sent)
        return "failed_final"
