"""The `coaching_day` `/worker` task (COACHING_PLATFORM_RFC §5.4.1 steps 1-5): one programme's client day, enqueued by
the tick under its claim. The `/worker` blueprint refuses an inactive user for a payload that names one; the task reads
the user fresh too.

1. moves the claim `claimed → started`; a task that finds it `started` or `sent` ends 200 (a re-delivered task never
   posts twice); a project that is no longer a registered coaching programme, closed or unbound, a locked user, or a
   programme with no root ends `sent` with nothing posted;
2. runs `settle` (a failure is logged and the day goes on, as at a run's start: the next settle closes what is left)
   and reads the facts (`EngineReader`); **a failed read answers 500 before any turn starts** and moves the claim back
   to `claimed`, so the queue retries: the facts, and every other read or call before `notify` (the user, the project,
   the root, the client's programmes for the limit, `ensure_agents`); then mirrors the status (`StatusMirror`);
3. looks again whether something holds the message (`day_hold.py`), since the talk or a sitting may have begun after the
   tick, or while the queue retried, and once more after all that takes time, the agents included (`ensure_agents`), right
   before the day is counted; each look reads the project and the open sittings fresh (`_waits`). When something does, the
   claim goes to `released` and the next tick of the same client day takes it;
   from the day's latest hour on (`client_day.message_until`) nothing is posted and the day ends `sent`;
   while a run of the coach's own makes the course's next plan (`plan_first`, §5.4.8, which also starts one that was
   lost) and there is no line to offer without it, or it redraws the lines (`PlanDue.lines_move`), the claim goes to
   `released` too, as long as another tick comes before the day's latest hour (`NEXT_TICK`);
4. plans the day (`plan_day`, with the sitting day, the client's `daily_message` and `limit`, and in a pause with the
   daily message set to `on` the pause's first record, `_first_told`) and composes the row
   through the type's box (`day_message.composed`); `nothing`, or a row no box composes and no sitting offer
   rides on (`DayPlan.invites`), ends `sent` with nothing posted, logged;
5. counts the day (`count_client_day`) under the lowest `availability:limit` among the client's open coaching
   programmes (not closed, not stopped); with no limit set anywhere the count only records the day (the limit is the
   number of open programmes); a refused count turns the row into `nothing`, a failed one sends nothing (§9: the next
   day is unaffected); both end `sent`, logged;
6. starts the run through `notify` (origin `COACHING_DAY_RUN_ORIGIN`, the project's own run, the day's event) and moves
   the claim to `sent`. A turn that never started (`is_retryable_failure`) moves the claim back to `claimed` and
   answers 500; a started turn's outcome is final (one lost beats one doubled). The claim keeps whether the message
   reached the client with the sitting offer (`DayClaim.invited`): only such a day can be a missed one.

Public interface:
    DayTask(users, projects, store, registry, reader, settle, mirror, notify, ensure_agents, clock, plan_first)
    __call__(payload, headers) -> (answer, status)
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple, Union

from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.client_day import client_day, message_until
from ...domain.coaching.day_hold import holds
from ...domain.coaching.day_message import composed, day_event
from ...domain.coaching.day_message_texts import DAY_FRAME
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.day_plan import DayPlan, DayRow, SittingDay, plan_day
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import AVAILABILITY, PAUSES, ClaimState, DailyMessage
from ...domain.coaching.plan_due import plan_due
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import ValueRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.sitting_day import sitting_day
from ...domain.coaching.status import ProgrammeStatus, current_span, programme_status
from ...domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN
from ...domain.notification_kind import NotificationKind
from ...domain.notify_result import NotifyResult, is_retryable_failure
from ...domain.turn_event import TurnEvent
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger
from .engine_reader import EngineReader
from .status_mirror import StatusMirror

ORIGIN_DETAIL = COACHING_DAY_RUN_ORIGIN.removeprefix("background:")
DAILY_MESSAGE_PART, LIMIT_PART, WINDOW_PART = "daily_message", "limit", "window"

Settle = Callable[[CoachingRun], Awaitable[Any]]
Notify = Callable[..., Awaitable[NotifyResult]]
PlanFirst = Callable[[str, str, Facts, TypeDescriptor], Awaitable[bool]]     # whether the message waits for a plan run
NEXT_TICK = timedelta(minutes=70)       # the hourly tick after this one, and its task's start
_Answer = Tuple[Dict[str, Any], int, ClaimState]        # the body, the status, where the claim goes


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _part(facts: Facts, part: str) -> Any:
    value = facts.value(AVAILABILITY, part)
    return value.fields.get("value") if value is not None else None


@dataclass(frozen=True)
class _Day:
    user_id: str
    account_id: str
    slug: str
    day: date

    @property
    def who(self) -> str:
        return f"{self.user_id[:8]}:{self.slug}:{self.day.isoformat()}"


@dataclass(frozen=True)
class _Ready:
    """What the day's post needs, once every read is done and the day is counted."""

    plan: DayPlan
    lines: Tuple[str, ...]
    sitting: SittingDay
    account_id: str


class DayTask:
    def __init__(self, users: UserRepository, projects: ProjectStorePort, store: CoachingStorePort,
                 registry: CoachingRegistry, reader: EngineReader, settle: Settle, mirror: Optional[StatusMirror],
                 notify: Notify, ensure_agents: Callable[[str], Awaitable[Any]],
                 clock: Callable[[], datetime] = _utc_now, plan_first: Optional[PlanFirst] = None) -> None:
        self._users = users
        self._projects = projects
        self._store = store
        self._registry = registry
        self._reader = reader
        self._settle = settle
        self._mirror = mirror
        self._notify = notify
        self._ensure_agents = ensure_agents
        self._clock = clock
        self._plan_first = plan_first

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        try:
            run = _Day(str(payload["user_id"]), str(payload.get("account_id") or ""), str(payload["slug"]),
                       date.fromisoformat(str(payload["day"])))
        except (KeyError, ValueError) as e:
            logger.error("[CoachingDay] malformed payload: %s: %s", type(e).__name__, e)
            return {"error": "malformed payload"}, 400
        if not self._registry.descriptors():
            return {"skipped": "no_coaching_type"}, 200
        if not await self._store.mark_day(run.user_id, run.slug, run.day, ClaimState.CLAIMED, ClaimState.STARTED):
            logger.info("[CoachingDay] %s: the claim is not waiting, nothing done", run.who)
            return {"skipped": "claim_not_waiting"}, 200
        try:
            prepared = await self._prepare(run)
        except Exception as e:      # §5.4.1 step 2: no turn started, so the queue retries the day
            logger.error("[CoachingDay] %s not prepared: %s: %s; the queue retries", run.who, type(e).__name__, e,
                         exc_info=True)
            prepared = ({"error": "not_prepared"}, 500, ClaimState.CLAIMED)
        answer, status, state = prepared if isinstance(prepared, tuple) else await self._post(run, prepared)
        invited = isinstance(prepared, _Ready) and prepared.plan.invites and bool(answer.get("delivered"))
        await self._store.mark_day(run.user_id, run.slug, run.day, ClaimState.STARTED, state, invited=invited)
        return answer, status

    async def _prepare(self, run: _Day) -> Union[_Answer, _Ready]:
        """Everything before the turn: the answer when nothing is posted now, else what the post needs. Any
        read here that raises is answered 500 with the claim back to `claimed` (the caller)."""
        user = await self._users.get_user(run.user_id)
        project = await self._projects.get_project(run.user_id, run.slug)
        if user is None or not user.is_active:
            return self._nothing(run, "user_inactive")
        if (project is None or not self._registry.is_coaching(project.template) or project.archived is not None
                or not project.bound_channel):
            return self._nothing(run, "not_a_running_programme")
        root = await self._store.read_root(run.user_id, run.slug)
        if root is None:
            return self._nothing(run, "no_programme")
        entry = self._registry.entry(project.template)
        coaching = CoachingRun(user_id=run.user_id, slug=run.slug, package=project.template,
                               zone=user.config.timezone, now=self._clock(), origin=COACHING_DAY_RUN_ORIGIN,
                               record_day=run.day)
        try:
            await self._settle(coaching)
        except Exception as e:      # the next settle closes what is left open
            logger.error("[CoachingDay] %s settle failed: %s: %s", run.who, type(e).__name__, e, exc_info=True)
        try:
            read = await self._reader.read(run.user_id, run.slug, project.template, run.day, root.start_on)
        except Exception as e:
            logger.error("[CoachingDay] %s facts not read: %s: %s; the queue retries", run.who, type(e).__name__, e,
                         exc_info=True)
            return {"error": "facts_not_read"}, 500, ClaimState.CLAIMED
        facts = read.facts
        if self._mirror is not None:
            await self._mirror.mirror(run.user_id, run.slug, facts.spans, run.day)
        window = _part(facts, WINDOW_PART)
        until = message_until(run.day, window if isinstance(window, time) else None, user.config.timezone,
                              entry.switches.day_latest_hour, entry.switches.day_cutoff_hour)
        waits = await self._waits(run, until, entry.switches.day_quiet_minutes)
        if waits is not None:
            return waits
        planning = self._plan_first is not None and await self._plan_first(run.user_id, run.slug, facts, entry.descriptor)
        due = plan_due(facts, entry.descriptor) if planning else None       # what it makes: the old line is not offered then
        if planning and (read.next_what is None or due is not None and due.lines_move) and until - self._clock() > NEXT_TICK:
            logger.info("[CoachingDay] %s: left to a later tick, the next plan is being made", run.who)
            return {"skipped": "held"}, 200, ClaimState.RELEASED
        sitting = sitting_day(facts, root.start_on, read.next_what, read.floor, read.instead)
        limit = _part(facts, LIMIT_PART)
        plan = plan_day(facts, entry.switches, registered_break_kinds(entry.descriptor.vocabulary), root.start_on,
                        _part(facts, DAILY_MESSAGE_PART), sitting, limit if isinstance(limit, int) else None,
                        await self._first_told(run, facts))
        lines = composed(entry.descriptor, facts, plan) if plan.row is not DayRow.NOTHING else ()
        if not lines and not plan.invites:
            return self._nothing(run, f"row {plan.row.value}" + ("" if plan.row is DayRow.NOTHING else ", no box"))
        lowest = await self._lowest_limit(run, user.config.timezone)
        await self._ensure_agents(run.user_id)
        waits = await self._waits(run, until, entry.switches.day_quiet_minutes)      # those may have taken a while
        if waits is not None:
            return waits
        try:
            counted = await self._store.count_client_day(run.user_id, run.day, run.slug, lowest)
        except Exception as e:      # §9: the daily message is not sent; the next day is unaffected
            logger.error("[CoachingDay] %s the day was not counted: %s: %s; nothing sent", run.who, type(e).__name__,
                         e, exc_info=True)
            return {"skipped": "count_failed"}, 200, ClaimState.SENT
        if not counted:
            return self._nothing(run, f"row {plan.row.value} over the contact limit")
        return _Ready(plan, lines, sitting, run.account_id or user.account_id or "")

    async def _first_told(self, run: _Day, facts: Facts) -> Optional[ValueRecord]:
        """The record that first told of the pause under way, read only where the daily message is set to `on`: whether
        that was meant for this pause is by which came first (`day_plan.py`)."""
        span = current_span(facts.spans, run.day)
        if span is None or _part(facts, DAILY_MESSAGE_PART) != DailyMessage.ON.value:
            return None
        records = (await self._store.history(run.user_id, run.slug, PAUSES, span.id)).records
        return records[-1] if records else None

    async def _waits(self, run: _Day, until: datetime, quiet_minutes: int) -> Optional[_Answer]:
        """Why the message does not go now, looked up afresh: the project closed, the day's latest hour, or a talk."""
        project = await self._projects.get_project(run.user_id, run.slug)
        if project is None or project.archived is not None or not project.bound_channel:
            return self._nothing(run, "not_a_running_programme")
        sittings = (await self._store.open_sittings(run.user_id, run.slug)).records
        now = self._clock()
        if now >= until:
            return self._nothing(run, "too_late")
        held = holds(run.day, now, project.session.last_owner_turn_started_at, sittings, quiet_minutes)
        if held is None:
            return None
        logger.info("[CoachingDay] %s: left to a later tick, %s", run.who, held.value)
        return {"skipped": "held"}, 200, ClaimState.RELEASED

    async def _post(self, run: _Day, ready: _Ready) -> _Answer:
        """The day's run through `notify`; from here a failure is final (one lost beats one doubled)."""
        header, event_lines = day_event(ready.plan, ready.lines, ready.sitting)
        result = await self._notify(
            user_id=run.user_id, account_id=ready.account_id, system_alert=DAY_FRAME,
            kind=NotificationKind.REMINDER, agent_id_override=f"smart_response_agent_{run.user_id}",
            suppress_transient_retry=True, origin_detail=ORIGIN_DETAIL, project_slug=run.slug, framing_suffix="",
            turn_event=TurnEvent(header, event_lines))
        plan = ready.plan
        logger.info("[CoachingDay] %s: row %s lines %s smaller %s delivered %s", run.who, plan.row.value,
                    ",".join(line.value for line in plan.lines) or "-", plan.smaller, result.delivered)
        if is_retryable_failure(result):
            logger.error("[CoachingDay] %s the turn never started (%s); the queue retries", run.who, result.error)
            return {"error": "not_delivered"}, 500, ClaimState.CLAIMED
        return {"row": plan.row.value, "delivered": result.delivered}, 200, ClaimState.SENT

    @staticmethod
    def _nothing(run: _Day, why: str) -> _Answer:
        logger.info("[CoachingDay] %s: nothing sent (%s)", run.who, why)
        return {"skipped": why}, 200, ClaimState.SENT

    async def _lowest_limit(self, run: _Day, zone: str) -> int:
        """The lowest `limit` among the client's open coaching programmes (not closed, not stopped today); a programme
        whose read fails counts as open with no limit. No limit anywhere: the number of open programmes."""
        limits = []
        open_programmes = 0
        for project in await self._projects.list_projects(run.user_id):
            if not self._registry.is_coaching(project.template) or project.archived is not None:
                continue
            entry = self._registry.entry(project.template)
            try:
                read = await self._store.read_projection(run.user_id, project.slug, (AVAILABILITY, PAUSES))
            except Exception as e:
                logger.error("[CoachingDay] %s limit of %s not read: %s: %s", run.who, project.slug,
                             type(e).__name__, e)
                open_programmes += 1
                continue
            pauses = read.docs.get(DocName(PAUSES))
            spans = spans_of(pauses.values if pauses is not None else (),
                             registered_break_kinds(entry.descriptor.vocabulary))
            day = client_day(self._clock(), zone, entry.switches.day_cutoff_hour)
            if project.slug != run.slug and programme_status(spans, day) is ProgrammeStatus.STOPPED:
                continue
            open_programmes += 1
            doc = read.docs.get(DocName(AVAILABILITY))
            value = doc.value(LIMIT_PART) if doc is not None else None
            limit = value.fields.get("value") if value is not None else None
            if isinstance(limit, int) and not isinstance(limit, bool):
                limits.append(limit)
        return min(limits) if limits else max(open_programmes, 1)
