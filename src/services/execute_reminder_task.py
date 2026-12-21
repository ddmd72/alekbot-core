"""The `execute_reminder` `/worker` task: run one claimed reminder fire (Step #8 of NOTIFICATION_DELIVERY_REFACTOR_RFC).

`RemindersService.fire_due_reminders` claims each due note and enqueues one task per fire; `WorkerHandler` dispatches
it here through its task registry (built by `composition/worker_setup.py`).

A project's reminder passes the reminders gate first (`reminder_fire`, the coaching seam's hook 4,
`domain/coaching_hooks.py`; COACHING_PLATFORM_RFC §5.4.7), after the idempotency and user checks and before the
user's agents are built: `HOLD` ends the fire silent (stamped as delivered, a one-time note removed, nothing sent),
`RUN` runs it as before. The default gate runs every fire, and a gate that fails lets the fire run (logged).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional, Tuple

from ..domain.agent_note import AgentNote
from ..domain.coaching_hooks import GateAnswer, ReminderFireHook, run_every_reminder
from ..domain.config_resolution import EffectiveConfig, EffectiveFor
from ..domain.notification_kind import NotificationKind
from ..domain.notify_result import is_empty_answer, is_retryable_failure, is_turn_cap
from ..domain.reminder_alert import REMINDER_FRAMING_SUFFIX, build_reminder_alert, build_reminder_alert_summary
from ..domain.ui_messages import UIMessage
from ..domain.workspace import fire_key as workspace_fire_key
from ..ports.agent_note_port import AgentNotePort
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService


class ExecuteReminderTask:
    """Delivers one reminder fire through `notify()` and stamps it delivered; a `WorkerTask`."""

    def __init__(
        self,
        *,
        notes_port: AgentNotePort,
        user_repo: UserRepository,
        ensure_agents: Callable[[str], Awaitable[Any]],
        notification_service: "UserNotificationService",
        effective_config: Optional[EffectiveFor] = None,
        reminder_fire: ReminderFireHook = run_every_reminder,
    ) -> None:
        self._notes_port = notes_port
        # The reminders gate a project's reminder passes before it runs (module docstring); the default runs every fire.
        self._reminder_fire = reminder_fire
        self._user_repo = user_repo
        # The user's resolved configuration (ConfigurationService.effective_for), for the SLA tier; None (a task built
        # without it) reads the built-in table. Production always wires it (tests/unit/composition/wiring_none_ledger.txt).
        self._effective_config = effective_config
        self._ensure_agents = ensure_agents
        self._notification = notification_service

    async def __call__(self, payload: dict[str, Any], headers: dict[str, Any]) -> Tuple[dict[str, Any], int]:
        """Run a single claimed reminder fire.

        Payload (placed by ``RemindersService.fire_due_reminders``):
            note_id : str          Firestore note id
            user_id : str          owning user (verified via ownership-scoped get_note)
            due_at  : str (ISO)    fire-time this task is delivering — used as
                                   the idempotency token (compared against
                                   ``last_delivered_due``).

        Outcomes (HTTP status drives Cloud Tasks retry policy — 5xx = retry,
        2xx = ack and stop):
            note_gone           note deleted between cron-tick and this run → 200
            no_user             user repo lost the user → 200
            already_delivered   ``last_delivered_due == due_at`` → 200 (Cloud
                                Tasks retry no-op, prevents duplicate Smart run
                                + duplicate user message)
            delivery_failed     not delivered and the turn never started (no channel,
                                no channel adapter, a failed read of a project
                                reminder's project or binding) → 500 (Cloud Tasks queue retries
                                with backoff; nothing ran, so nothing repeats)
            held                a project reminder the reminders gate holds → stamped like ok, a one-time
                                note removed, nothing run or sent, 200
            silent              the turn ended with no answer, which a conditional reminder does on purpose
                                (the framing says so) → stamped like ok, 200, no alert, no notice
            turn_cap_final      the turn reached the agent's turn cap → stamped like ok, 200
            failed_final        any other non-delivery once the turn started (a failed
                                turn, a post that raised) → stamped like ok, 200: a re-run
                                would repeat what the turn already did or posted (P15-D1)
            ok                  delivered + ``mark_fire_delivered`` stamped → 200

        Every final outcome with nothing sent (the two ``*_final`` above, unless a post
        was attempted) also tells the owner once that the reminder did not run.
        """
        note_id = payload.get("note_id")
        user_id = payload.get("user_id")
        due_at_raw = payload.get("due_at")
        if not note_id or not user_id or not due_at_raw:
            return {"error": "missing note_id, user_id, or due_at"}, 400

        try:
            due_at = datetime.fromisoformat(due_at_raw)
        except ValueError:
            logger.warning(
                "[Worker] execute_reminder: bad due_at %r for note=%s",
                due_at_raw, note_id,
            )
            return {"error": "bad due_at"}, 400

        note = await self._notes_port.get_note(user_id=user_id, note_id=note_id)
        if note is None:
            # One-time already delivered-and-deleted by a prior worker run, or
            # a note the user has since removed. Either way: nothing to
            # deliver, ack the task.
            logger.info(
                "[Worker] execute_reminder: note_gone note=%s user=%s",
                note_id, user_id[:8],
            )
            return {"status": "note_gone"}, 200

        # Idempotency guard against Cloud Tasks retries.
        if note.last_delivered_due is not None and note.last_delivered_due == due_at:
            # Clean up a one-time note that was stamped but not yet deleted
            # (prior run crashed between mark_fire_delivered and delete_note).
            if note.recurrence is None:
                await self._notes_port.delete_note(note_id=note_id, user_id=user_id)
            logger.info(
                "[Worker] execute_reminder: already_delivered note=%s due=%s",
                note_id, due_at.isoformat(),
            )
            return {"status": "already_delivered"}, 200

        user_profile = await self._user_repo.get_user(user_id)
        if not user_profile or not getattr(user_profile, "account_id", None):
            logger.warning(
                "[Worker] execute_reminder: no_user user=%s note=%s",
                user_id[:8], note_id,
            )
            return {"status": "no_user"}, 200

        if note.project_slug and await self._gate(note) is GateAnswer.HOLD:
            return await self._hold(note, due_at)

        await self._ensure_agents(user_id)

        task_complexity = note.complexity.value if note.complexity else "simple_analytics"
        # The SLA tier comes from the SAME resolution TaskExecutionResolver applies (EffectiveConfig.complexity_settings):
        # the raw defaults table set the clock for one tier while the work ran at another. ``tier=None`` = the kind's
        # default budget (notify()); only kinds with ``tier_overrides`` consume it.
        sla_tier = None
        if note.complexity is not None:
            resolved = await self._effective_config(user_id) if self._effective_config else EffectiveConfig({})
            settings = resolved.complexity_settings(note.complexity)
            if settings is not None:
                sla_tier = settings.tier

        fire = workspace_fire_key(note_id, due_at)
        result = await self._notification.notify(
            user_id=user_id,
            account_id=user_profile.account_id,
            system_alert=build_reminder_alert(note),
            system_alert_summary=build_reminder_alert_summary(note),
            kind=NotificationKind.REMINDER,
            tier=sla_tier,
            agent_id_override=f"smart_response_agent_{user_id}",
            task_complexity=task_complexity,
            # A whole-execution retry re-runs every tool call of the turn; `_call_llm`'s per-call retry covers a blip.
            suppress_transient_retry=True,
            # Who started the run, for the workspace's origin labels; the same due_at gives the same key on every
            # Cloud Tasks re-run of this fire (AGENT_WORKSPACE_RFC §9, §10 row 1).
            origin_detail="execute_reminder",
            fire_key=fire,
            framing_suffix=REMINDER_FRAMING_SUFFIX,
            # A project's reminder fires in its workroom (PROJECT_CHANNELS_RFC §5.8); an ordinary one passes nothing.
            **({"project_slug": note.project_slug} if note.project_slug else {}),
        )

        status = "ok"
        if is_empty_answer(result):
            # A conditional reminder ("only if there is news") ends empty on purpose, and the framing tells the model
            # it may: the reminder ran, so this is a success (no alert, no "did not run" notice). A retry would
            # repeat the SYNC actions the turn took, so it is final. Take the success path below.
            status = "silent"
        elif is_turn_cap(result):
            status = "turn_cap_final"
        elif is_retryable_failure(result):
            logger.warning(
                "[Worker] execute_reminder: delivery_failed note=%s user=%s "
                "(agent_status=%s, error=%s)",
                note_id, user_id[:8], result.agent_status, result.error,
            )
            return {
                "error": result.error or "delivery_failed",
                "agent_status": result.agent_status.value,
            }, 500
        elif not result.delivered:
            logger.error(
                "[Worker] execute_reminder: failed_final note=%s user=%s (agent_status=%s, error=%s, sent=%s); "
                "the turn started, not retried",
                note_id, user_id[:8], result.agent_status, result.error, result.sent,
            )
            status = "failed_final"

        # Stamp idempotency FIRST: a crash before it re-runs the turn (accepted residual); after it, a Cloud Tasks
        # retry short-circuits (already_delivered). Nothing after the stamp is retryable, so its errors are logged.
        await self._notes_port.mark_fire_delivered(note_id=note_id, due_at=due_at)
        if not result.delivered and not result.sent and status != "silent":
            # Before the delete, so a failing delete never costs the owner the notice; once per fire (the stamp).
            try:
                notice_sent = await self._notification.notify_ui_notice(
                    user_id, user_profile.account_id, UIMessage.REMINDER_NOT_RUN, name=note.text)
                logger.error(
                    "[Worker] execute_reminder: %s note=%s user=%s notice_sent=%s; not retried",
                    status, note_id, user_id[:8], notice_sent,
                )
            except Exception as exc:
                logger.error(
                    "[Worker] execute_reminder: %s note=%s user=%s notice failed: %s; not retried",
                    status, note_id, user_id[:8], exc, exc_info=True,
                )
        if note.recurrence is None:
            # One-time reminder: claimed (not deleted) at fire-time so its
            # content survived for this delivery; remove it now that it fired.
            try:
                await self._notes_port.delete_note(note_id=note_id, user_id=user_id)
            except Exception as exc:
                logger.error(
                    "[Worker] execute_reminder: %s note=%s user=%s delete after the stamp failed: %s",
                    status, note_id, user_id[:8], exc, exc_info=True,
                )
        logger.info(
            "[Worker] execute_reminder: %s note=%s user=%s due=%s%s",
            status, note_id, user_id[:8], due_at.isoformat(),
            f" project={note.project_slug}" if note.project_slug else "",
        )
        return {"status": status}, 200

    async def _gate(self, note: AgentNote) -> GateAnswer:
        """The reminders gate's answer for this fire; a gate that fails lets it run (COACHING_PLATFORM_RFC §5.4.7)."""
        try:
            return await self._reminder_fire(note, datetime.now(timezone.utc))
        except Exception as exc:
            logger.error(
                "[Worker] execute_reminder: the reminders gate failed for note=%s user=%s project=%s: %s; the fire runs",
                note.note_id, note.user_id[:8], note.project_slug, exc, exc_info=True,
            )
            return GateAnswer.RUN

    async def _hold(self, note: AgentNote, due_at: datetime) -> Tuple[dict[str, Any], int]:
        """A held fire ends silent: stamped as delivered (a retry is `already_delivered`), a one-time note removed."""
        await self._notes_port.mark_fire_delivered(note_id=note.note_id, due_at=due_at)
        if note.recurrence is None:
            try:
                await self._notes_port.delete_note(note_id=note.note_id, user_id=note.user_id)
            except Exception as exc:
                logger.error(
                    "[Worker] execute_reminder: held note=%s user=%s delete after the stamp failed: %s",
                    note.note_id, note.user_id[:8], exc, exc_info=True,
                )
        logger.info(
            "[Worker] execute_reminder: held note=%s user=%s due=%s project=%s",
            note.note_id, note.user_id[:8], due_at.isoformat(), note.project_slug,
        )
        return {"status": "held"}, 200
