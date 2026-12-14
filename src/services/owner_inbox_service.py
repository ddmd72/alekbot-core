"""OwnerInboxService: the owner inbox's one service (docs/10_rfcs/VOICE_NOTES_RFC.md §9.3-§9.5, §7.3).

Things that arrive from outside the chat and wait for the owner's decision live here as items of a registered type
(`InboxItemTypePort`); the service owns their shared life and a type supplies only what differs.

- `receive`: a source adapter's entry. Creates the item `received` by a create-if-absent on its source id (a second upload
  with the same body hash is `duplicate`, with another `conflict`, §7.3), makes sure the `(user, type)` schedule state
  exists and enqueues `owner_inbox_prepare`. It returns only after the item is stored and the task enqueued: a failed
  enqueue raises, so the source answers an error and its sender retries (Cloud Run throttles CPU after the response).
- `prepare(item_id)`: the `owner_inbox_prepare` task. The type's `prepare`, then `pending`; an `immediate` type gets its
  `owner_inbox_process` task at once, or at the end of the quiet hours.
- `process_now(user_id, type_id)`: the Cabinet's "process now". Enqueues the type's `owner_inbox_process` task at once (the
  task the tick enqueues on schedule; its runner calls `run` and delivers the digest, as `$inbox` does). The owner started
  it, so the quiet hours do not apply; the request answers before the run, which may call a model over a batch.
- `run(user_id, types, item_ids)`: the `owner_inbox_process` task and `$inbox`. Per type: takes the `(user, type)` run
  lock by a precondition write, hands the pending items to the type's `process`, stores each proposal (next revision) or
  the type's own decision. **Delivery seam:** the `InboxRunResult` it returns names the items proposed in this run; the
  caller hands it to the digest (a later unit). Nothing here posts.
- `decide(item_id, revision, decision, surface, user_id)`: an option from a surface (§9.6, §9.8). A precondition write on
  `(state, revision)`, then, for an accepting option, `execute` at once (`immediate`) or the batch's due time moved
  (`batched`); `retry` on a failed item puts it back where its step starts and enqueues that step.
- `correct(item_id, revision, text, user_id)`: the owner's words appended, back to `pending`, processed at once (he is
  present, so the quiet hours do not apply).
- `execute(user_id, type_id, item_ids)`: the `owner_inbox_execute` task (a batched type's debounced batch, a retried or
  stuck acceptance).
- `tick(now)`: the `owner_inbox_tick` job (§9.5). Recomputes every pair's `due_at` from fresh settings and enqueues a
  process task for a due one (named by `due_at`: the rhythm is in stored state, names dedupe for an hour only); moves
  undecided proposals to the Cabinet and expires deferred items; re-enqueues items stuck in `received` or `accepted`
  (and `pending` of an `immediate` type, which a held run lock can leave behind); fires due batched executions; purges.

Failures of a type's step are counted on the item (`attempts`, at MAX_ATTEMPTS `failed` with the step's name) and logged
as ERROR; the tick's backstop re-enqueues the step. A store or queue error of the service's own propagates, logged first.
Log lines are `[OwnerInbox] type=<t> id=<8 chars> state=<s> ...`: ids, states, counts and exception classes, never a
payload, a proposal or a correction.
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    Optional,
    Sequence,
    Tuple,
    Union,
)

from ..domain.owner_inbox import (
    DECIDABLE_STATES,
    RUN_LOCK_FOR,
    RUN_MAX_ITEMS,
    STUCK_AFTER,
    IllegalTransition,
    InboxRunContext,
    InboxRunResult,
    InboxScheduleState,
    InboxStep,
    InboxTickReport,
    InboxTransition,
    OwnerInboxItem,
    OwnerInboxState,
    ReceiveOutcome,
    attempt_failed,
    corrected,
    decided,
    executed,
    expired,
    moved_to_cabinet,
    prepared,
    proposed,
    received_item,
    retried,
    type_decided,
)
from ..domain.owner_inbox_policy import (
    RETRY_OPTION,
    ExecutionMode,
    InboxSchedule,
    InboxSettings,
    OptionEffect,
    after_quiet_hours,
    expires_at,
    scheduled_due,
    to_cabinet_at,
)
from ..domain.owner_inbox_proposal import (
    DecisionKind,
    DecisionOutcome,
    InboxDecision,
    InboxProposal,
    InboxSurface,
)
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_settings_port import InboxSettingsPort
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_timezone_resolver import OwnerTimezoneResolver

# The Cloud Tasks dispatch deadline of every owner inbox task: a prepare transcribes, a process may call a model over a
# batch, an execute may run a final pass; the Cloud Tasks maximum, as the memory inbox's tasks (INBOX_DEADLINE_S).
TASK_DEADLINE_S = 1800


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(at: datetime) -> int:
    return int(at.timestamp())


class OwnerInboxService:
    def __init__(self, *, store: OwnerInboxRepository, types: Mapping[str, InboxItemTypePort], task_queue: TaskQueue,
                 settings: InboxSettingsPort, owner_zones: "OwnerTimezoneResolver",
                 clock: Callable[[], datetime] = _utcnow) -> None:
        for type_id, item_type in types.items():
            if item_type.type_id != type_id:
                raise ValueError(f"the owner inbox type registered as {type_id!r} names itself {item_type.type_id!r}")
        self._store = store
        self._types = dict(types)
        self._queue = task_queue
        self._settings = settings
        self._owner_zones = owner_zones
        self._clock = clock

    # ------------------------------------------------------------------------------------------------ receive, prepare

    async def receive(self, type_id: str, user_id: str, account_id: str, source_id: str, payload: Mapping[str, Any],
                      occurred_at: datetime, body_hash: str) -> ReceiveOutcome:
        if type_id not in self._types:
            logger.error(f"❌ [OwnerInbox] type={type_id} is not registered; the item is refused")
            raise ValueError(f"unknown owner inbox type {type_id!r}")
        now = self._clock()
        item = received_item(user_id=user_id, account_id=account_id, type_id=type_id, source_id=source_id,
                             body_hash=body_hash, payload=payload, occurred_at=occurred_at, now=now)
        outcome = await self._store.create_if_absent(item)
        logger.info(f"[OwnerInbox] type={type_id} id={item.label} state=received receive={outcome.value}")
        if outcome is ReceiveOutcome.CONFLICT:
            return outcome
        await self._store.ensure_schedule(user_id, account_id, type_id, now)
        stored = item if outcome is ReceiveOutcome.CREATED else await self._store.get(item.item_id)
        if stored is not None and stored.state is OwnerInboxState.RECEIVED:
            # A duplicate still `received`: the first upload's enqueue may have failed after the item was stored.
            await self._enqueue_prepare(stored, raise_on_failure=True)
        return outcome

    async def prepare(self, item_id: str) -> Optional[OwnerInboxItem]:
        """The item after its prepare step (None: no such item). Not `received` any more: nothing is done."""
        item = await self._store.get(item_id)
        if item is None:
            logger.warning(f"[OwnerInbox] id={item_id[:8]} prepare: no such item")
            return None
        item_type = self._known(item)
        if item.state is not OwnerInboxState.RECEIVED or item_type is None:
            return item
        try:
            answer = await item_type.prepare(item)
        except Exception as exc:
            return await self._count_attempt(item, InboxStep.PREPARE, exc)
        if isinstance(answer, InboxDecision):
            return await self._type_decided(item_type, item, answer)
        transition = prepared(item, answer, self._clock())
        if not await self._apply(transition, "prepared"):
            return await self._store.get(item_id)
        pending = transition.item
        settings, zone = await self._effective(item_type, pending.user_id, pending.account_id)
        if settings.schedule is InboxSchedule.IMMEDIATE:
            now = self._clock()
            start = after_quiet_hours(now, settings.quiet_hours, zone)
            await self._enqueue_process(pending.user_id, pending.type_id, [],
                                        key=f"{pending.item_id}:{_stamp(pending.state_at)}",
                                        delay_seconds=max(0, int((start - now).total_seconds())))
        return pending

    # ------------------------------------------------------------------------------------------------ run

    async def process_now(self, user_id: str, type_id: str) -> bool:
        """Queue one run of the user's pending items of `type_id` now (the `owner_inbox_process` task). False when the
        type is not registered or the task was not enqueued (logged). Two presses in one second are one task (its name);
        a run already going holds the run lock, so a second one runs nothing."""
        if type_id not in self._types:
            logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} process now: the type is not registered")
            return False
        queued = await self._enqueue_process(user_id, type_id, [], key=f"now:{_stamp(self._clock())}")
        logger.info(f"[OwnerInbox] type={type_id} user={user_id[:8]} process now: queued={queued}")
        return queued

    async def run(self, user_id: str, types: Sequence[str], item_ids: Sequence[str] = ()) -> InboxRunResult:
        """Process the user's pending items of `types` (only `item_ids`, when given: a correction's or a retry's run).
        The result is the delivery seam: the digest unit delivers its `proposed` items."""
        proposed_items: List[OwnerInboxItem] = []
        decided_items: List[OwnerInboxItem] = []
        failed_items: List[OwnerInboxItem] = []
        locked: List[str] = []
        errors: List[str] = []
        for type_id in dict.fromkeys(types):
            item_type = self._types.get(type_id)
            schedule = await self._store.schedule(user_id, type_id) if item_type is not None else None
            if item_type is None or schedule is None:
                if item_type is None:
                    logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} run: the type is not registered")
                    errors.append(type_id)
                continue
            run_id = uuid.uuid4().hex
            now = self._clock()
            if not await self._store.take_run_lock(user_id, type_id, run_id, now, now + RUN_LOCK_FOR):
                logger.info(f"[OwnerInbox] type={type_id} user={user_id[:8]} run: the run lock is held; nothing run")
                locked.append(type_id)
                continue
            ok = False
            try:
                ok = await self._run_type(item_type, schedule, item_ids, proposed_items, decided_items, failed_items)
                if not ok:
                    errors.append(type_id)
            except Exception as exc:
                logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} run failed: {type(exc).__name__}")
                raise
            finally:
                # A correction's or a retry's run is not the scheduled one: it does not move the schedule's anchor.
                await self._store.finish_run(user_id, type_id, run_id, self._clock(), ok and not item_ids)
        logger.info(f"[OwnerInbox] user={user_id[:8]} run types={','.join(types)} proposed={len(proposed_items)} "
                    f"decided={len(decided_items)} failed={len(failed_items)} locked={len(locked)} errors={len(errors)}")
        return InboxRunResult(user_id=user_id, proposed=tuple(proposed_items), decided=tuple(decided_items),
                              failed=tuple(failed_items), locked=tuple(locked), errors=tuple(errors))

    async def _run_type(self, item_type: InboxItemTypePort, schedule: InboxScheduleState, item_ids: Sequence[str],
                        proposed_items: List[OwnerInboxItem], decided_items: List[OwnerInboxItem],
                        failed_items: List[OwnerInboxItem]) -> bool:
        """One type's run under its lock: False when the type's `process` raised."""
        user_id, type_id = schedule.user_id, schedule.type_id
        if item_ids:
            wanted = set(item_ids)
            items = [i for i in await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id)
                     if i.item_id in wanted]
        else:
            items = await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id, limit=RUN_MAX_ITEMS)
        if not items:
            return True
        zone = (await self._owner_zones.resolve(schedule.account_id)).zone
        context = InboxRunContext(user_id=user_id, account_id=schedule.account_id, zone=zone, now=self._clock())
        try:
            answers = await item_type.process(items, context)
        except Exception as exc:
            for item in items:
                after = await self._count_attempt(item, InboxStep.PROCESS, exc)
                if after is not None and after.state is OwnerInboxState.FAILED:
                    failed_items.append(after)
            return False
        offered = {o.name for o in item_type.policy.invariants.options}
        for item in items:
            answer = answers.get(item.item_id)
            if isinstance(answer, InboxDecision):
                done = await self._type_decided(item_type, item, answer)
                if done is not None and done.state is OwnerInboxState.DISCARDED:
                    decided_items.append(done)
                continue
            if not isinstance(answer, InboxProposal) or not set(answer.options) <= offered:
                reason = "no proposal" if answer is None else "an option the type does not offer"
                after = await self._count_attempt(item, InboxStep.PROCESS, reason)
                if after is not None and after.state is OwnerInboxState.FAILED:
                    failed_items.append(after)
                continue
            transition = proposed(item, answer, self._clock())
            if await self._apply(transition, "proposed"):
                proposed_items.append(transition.item)
        return True

    # ------------------------------------------------------------------------------------------------ decide, correct

    async def decide(self, item_id: str, revision: int, decision: str, surface: InboxSurface, *,
                     user_id: str) -> DecisionOutcome:
        """Apply the option `decision` the owner `user_id` chose on `surface` for the item shown at `revision`."""
        item = await self._store.get(item_id)
        refusal = self._refusal(item, user_id)
        if item is None or refusal is not None:
            return self._refused(item_id, decision, refusal or "no such item")
        item_type = self._types[item.type_id]
        now = self._clock()
        answer = InboxDecision(option=decision, surface=surface, at=now)
        if decision == RETRY_OPTION:
            return await self._retry(item_type, item, revision)
        option = item_type.policy.invariants.option(decision)
        if option is None:
            return self._refused(item_id, decision, "an option the type does not offer")
        if item.revision != revision:
            return self._stale(item, decision)
        if item.state is OwnerInboxState.FAILED and option.effect is not OptionEffect.DISCARD:
            return self._refused(item_id, decision, "a failed item takes retry or a discard")
        if item.state not in DECIDABLE_STATES | {OwnerInboxState.FAILED}:
            return self._stale(item, decision)
        if option.effect is OptionEffect.DEFER and item.state is OwnerInboxState.DEFERRED:
            return DecisionOutcome(DecisionKind.APPLIED, item.state, item)       # already in the Cabinet
        retain = item_type.policy.invariants.purge_after_final
        transition = decided(item, answer, option.effect, now, retain)
        if not await self._apply(transition, f"decided {decision} on {surface.value}"):
            current = await self._store.get(item_id)
            return self._stale(current, decision) if current is not None else self._refused(item_id, decision, "gone")
        after = transition.item
        if option.effect is OptionEffect.DISCARD:
            await self._on_final(item_type, after)
        elif option.effect is OptionEffect.ACCEPT:
            after = await self._after_accept(item_type, after)
        return DecisionOutcome(DecisionKind.APPLIED, after.state, after)

    async def correct(self, item_id: str, revision: int, text: str, *, user_id: str) -> DecisionOutcome:
        """The owner's words on the item shown at `revision`: appended, back to `pending`, processed at once. The
        outcome's item is the item after that run (`proposed` with the next revision, or still `pending` when the
        run could not take it now: a task is enqueued for it)."""
        item = await self._store.get(item_id)
        refusal = self._refusal(item, user_id)
        if item is None or refusal is not None:
            return self._refused(item_id, "correction", refusal or "no such item")
        if not text.strip():
            return self._refused(item_id, "correction", "an empty correction")
        if item.revision != revision or item.state not in DECIDABLE_STATES:
            return self._stale(item, "correction")
        transition = corrected(item, text, self._clock())
        if not await self._apply(transition, "corrected"):
            current = await self._store.get(item_id)
            return self._stale(current, "correction") if current is not None else self._refused(item_id, "correction",
                                                                                                  "gone")
        result = await self.run(item.user_id, [item.type_id], [item_id])
        if item.type_id in result.locked:
            await self._enqueue_process(item.user_id, item.type_id, [item_id],
                                        key=f"{item_id}:{_stamp(transition.item.state_at)}")
        after = await self._store.get(item_id) or transition.item
        return DecisionOutcome(DecisionKind.APPLIED, after.state, after)

    async def _retry(self, item_type: InboxItemTypePort, item: OwnerInboxItem, revision: int) -> DecisionOutcome:
        if item.state is not OwnerInboxState.FAILED or item.revision != revision:
            return self._stale(item, RETRY_OPTION)
        step = item.failed_step
        transition = retried(item, self._clock())
        if not await self._apply(transition, "retried"):
            current = await self._store.get(item.item_id)
            return self._stale(current or item, RETRY_OPTION)
        after = transition.item
        await self._enqueue_step(item_type, after, step)
        return DecisionOutcome(DecisionKind.APPLIED, after.state, after)

    async def _after_accept(self, item_type: InboxItemTypePort, item: OwnerInboxItem) -> OwnerInboxItem:
        execution = item_type.policy.invariants.execution
        if execution.mode is ExecutionMode.BATCHED and execution.debounce is not None:
            await self._store.set_execute_due(item.user_id, item.type_id, item.state_at + execution.debounce)
            return item
        await self._execute(item_type, [item])
        return await self._store.get(item.item_id) or item

    # ------------------------------------------------------------------------------------------------ execute

    async def execute(self, user_id: str, type_id: str, item_ids: Sequence[str] = ()) -> List[OwnerInboxItem]:
        """Execute the user's accepted items of `type_id` (only `item_ids`, when given); the items done."""
        item_type = self._types.get(type_id)
        if item_type is None:
            logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} execute: the type is not registered")
            return []
        batch = not item_ids and item_type.policy.invariants.execution.mode is ExecutionMode.BATCHED
        schedule = await self._store.schedule(user_id, type_id) if batch else None
        accepted = await self._store.list_items(user_id, {OwnerInboxState.ACCEPTED}, type_id)
        wanted = set(item_ids)
        items = [i for i in accepted if not wanted or i.item_id in wanted]
        done = await self._execute(item_type, items) if items else []
        if schedule is not None and schedule.execute_due_at is not None:
            await self._store.clear_execute_due(user_id, type_id, schedule.execute_due_at)
        return done

    async def _execute(self, item_type: InboxItemTypePort, items: Sequence[OwnerInboxItem]) -> List[OwnerInboxItem]:
        # One call per option; an accepted item always carries its decision (the item's validator), the batch the last.
        groups: Dict[str, List[OwnerInboxItem]] = {}
        decisions: Dict[str, InboxDecision] = {}
        for item in items:
            if item.decision is not None:
                groups.setdefault(item.decision.option, []).append(item)
                decisions[item.decision.option] = item.decision
        done: List[OwnerInboxItem] = []
        retain = item_type.policy.invariants.purge_after_final
        for option, group in groups.items():
            decision = decisions[option]
            try:
                refs = await item_type.execute(group, decision)
            except Exception as exc:
                for item in group:
                    await self._count_attempt(item, InboxStep.EXECUTE, exc)
                continue
            for item in group:
                if item.item_id not in refs:
                    await self._count_attempt(item, InboxStep.EXECUTE, "not executed")
                    continue
                transition = executed(item, refs[item.item_id], self._clock(), retain)
                if await self._apply(transition, "executed"):
                    done.append(transition.item)
                    await self._on_final(item_type, transition.item)
        return done

    # ------------------------------------------------------------------------------------------------ tick

    async def tick(self, now: datetime) -> InboxTickReport:
        counts = {"runs": 0, "executions": 0, "to_cabinet": 0, "expired": 0, "requeued": 0, "purged": 0, "errors": 0}
        stuck_before = now - STUCK_AFTER
        for item in await self._store.in_state_before(OwnerInboxState.RECEIVED, stuck_before):
            if self._known(item) is not None and await self._enqueue_prepare(item):
                counts["requeued"] += 1
        for item in await self._store.in_state_before(OwnerInboxState.ACCEPTED, stuck_before):
            item_type = self._known(item)
            if item_type is None:
                continue
            if item_type.policy.invariants.execution.mode is ExecutionMode.BATCHED:
                schedule = await self._store.schedule(item.user_id, item.type_id)
                if schedule is not None and schedule.execute_due_at is None:
                    await self._store.set_execute_due(item.user_id, item.type_id, now)
                    counts["requeued"] += 1
            elif await self._enqueue_execute(item.user_id, item.type_id, [item.item_id],
                                             key=f"{item.item_id}:{_stamp(item.state_at)}:{item.attempts}"):
                counts["requeued"] += 1
        for schedule in await self._store.schedules():
            try:
                await self._tick_pair(schedule, now, counts)
            except Exception as exc:
                logger.error(f"❌ [OwnerInbox] type={schedule.type_id} user={schedule.user_id[:8]} tick failed: "
                             f"{type(exc).__name__}")
                counts["errors"] += 1
        counts["purged"] = await self._store.purge(now)
        report = InboxTickReport(**counts)
        logger.info(f"[OwnerInbox] tick runs={report.runs} executions={report.executions} "
                    f"to_cabinet={report.to_cabinet} expired={report.expired} requeued={report.requeued} "
                    f"purged={report.purged} errors={report.errors}")
        return report

    async def _tick_pair(self, schedule: InboxScheduleState, now: datetime, counts: Dict[str, int]) -> None:
        item_type = self._types.get(schedule.type_id)
        if item_type is None:
            logger.warning(f"[OwnerInbox] type={schedule.type_id} user={schedule.user_id[:8]} tick: not registered")
            return
        user_id, type_id = schedule.user_id, schedule.type_id
        settings, zone = await self._effective(item_type, user_id, schedule.account_id)
        due = scheduled_due(settings, zone, schedule.anchor)
        if due != schedule.due_at:
            await self._store.set_due(user_id, type_id, due)
        if due is not None and due <= now and await self._enqueue_process(user_id, type_id, [], key=str(_stamp(due))):
            counts["runs"] += 1
        if settings.schedule is InboxSchedule.IMMEDIATE and after_quiet_hours(now, settings.quiet_hours, zone) == now:
            stuck = [i for i in await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id)
                     if i.state_at < now - STUCK_AFTER]
            if stuck and await self._enqueue_process(user_id, type_id, [], key=(
                    f"{stuck[0].item_id}:{_stamp(stuck[0].state_at)}:{stuck[0].attempts}")):
                counts["requeued"] += 1
        retain = item_type.policy.invariants.purge_after_final
        cabinet_before = now - timedelta(days=settings.to_cabinet_days)
        for item in await self._store.proposed_before(user_id, type_id, OwnerInboxState.PROPOSED, cabinet_before):
            if item.proposed_at is not None and to_cabinet_at(item.proposed_at, settings) <= now:
                if await self._apply(moved_to_cabinet(item, now), "moved to the Cabinet"):
                    counts["to_cabinet"] += 1
        expiry_before = now - timedelta(days=settings.expire_days)
        for item in await self._store.proposed_before(user_id, type_id, OwnerInboxState.DEFERRED, expiry_before):
            if item.proposed_at is not None and expires_at(item.proposed_at, settings) <= now:
                transition = expired(item, now, retain)
                if await self._apply(transition, "expired"):
                    counts["expired"] += 1
                    await self._on_final(item_type, transition.item)
        for item in await self._store.list_items(user_id, {OwnerInboxState.FAILED}, type_id):
            if item.state_at + timedelta(days=settings.expire_days) <= now:       # counted from when it failed
                transition = expired(item, now, retain)
                if await self._apply(transition, "expired (failed)"):
                    counts["expired"] += 1
                    await self._on_final(item_type, transition.item)
        due_execution = schedule.execute_due_at
        if due_execution is not None and due_execution <= now and await self._enqueue_execute(
                user_id, type_id, [], key=str(_stamp(due_execution))):
            counts["executions"] += 1

    # ------------------------------------------------------------------------------------------------ plumbing

    def _known(self, item: OwnerInboxItem) -> Optional[InboxItemTypePort]:
        item_type = self._types.get(item.type_id)
        if item_type is None:
            logger.error(f"❌ [OwnerInbox] type={item.type_id} id={item.label} state={item.state.value}: "
                         f"the type is not registered; the item is left as it is")
        return item_type

    def _refusal(self, item: Optional[OwnerInboxItem], user_id: str) -> Optional[str]:
        if item is None:
            return "no such item"
        if item.user_id != user_id:
            return "another user's item"
        if item.type_id not in self._types:
            return "an unregistered type"
        return None

    @staticmethod
    def _refused(item_id: str, what: str, reason: str) -> DecisionOutcome:
        logger.info(f"[OwnerInbox] id={item_id[:8]} {what}: refused ({reason})")
        return DecisionOutcome(DecisionKind.REFUSED, reason=reason)

    @staticmethod
    def _stale(item: OwnerInboxItem, what: str) -> DecisionOutcome:
        logger.info(f"[OwnerInbox] type={item.type_id} id={item.label} state={item.state.value} revision={item.revision} "
                    f"{what}: stale")
        return DecisionOutcome(DecisionKind.STALE, item.state, item)

    async def _effective(self, item_type: InboxItemTypePort, user_id: str,
                         account_id: str) -> Tuple[InboxSettings, str]:
        """The type's settings for the user after the cross-field check (§9.10), and the owner's zone."""
        resolved = await self._settings.resolve(user_id, item_type.type_id)
        settings = item_type.policy.effective(resolved)
        if settings != resolved:
            logger.warning(f"[OwnerInbox] type={item_type.type_id} user={user_id[:8]} settings do not hold together; "
                           f"the built-in values of the broken group apply")
        return settings, (await self._owner_zones.resolve(account_id)).zone

    async def _apply(self, transition: InboxTransition, what: str) -> bool:
        applied = await self._store.apply(transition)
        item = transition.item
        logger.info(f"[OwnerInbox] type={item.type_id} id={item.label} state={item.state.value} "
                    f"revision={item.revision} {what}{'' if applied else ': lost the precondition'}")
        return applied

    async def _type_decided(self, item_type: InboxItemTypePort, item: OwnerInboxItem,
                            decision: InboxDecision) -> Optional[OwnerInboxItem]:
        answer = decision.model_copy(update={"surface": InboxSurface.TYPE})
        transition = type_decided(item, answer, self._clock(), item_type.policy.invariants.purge_after_final)
        if not await self._apply(transition, f"decided {answer.option} by the type"):
            return await self._store.get(item.item_id)
        await self._on_final(item_type, transition.item)
        return transition.item

    async def _count_attempt(self, item: OwnerInboxItem, step: InboxStep,
                             cause: Union[Exception, str]) -> Optional[OwnerInboxItem]:
        """One failed attempt of `step` on `item`, logged ERROR (the exception's class, never its text, which may quote
        the payload); the item after it (None: it moved meanwhile)."""
        error = f"{step.value}: {cause if isinstance(cause, str) else type(cause).__name__}"
        logger.error(f"❌ [OwnerInbox] type={item.type_id} id={item.label} state={item.state.value} "
                     f"attempt={item.attempts + 1} {error}")
        try:
            transition = attempt_failed(item, step, error, self._clock())
        except IllegalTransition:
            return None
        return transition.item if await self._apply(transition, f"{step.value} failed") else None

    async def _on_final(self, item_type: InboxItemTypePort, item: OwnerInboxItem) -> None:
        try:
            await item_type.on_final(item)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={item.type_id} id={item.label} state={item.state.value} on_final "
                         f"failed: {type(exc).__name__}")

    async def _enqueue_step(self, item_type: InboxItemTypePort, item: OwnerInboxItem,
                            step: Optional[InboxStep]) -> None:
        key = f"{item.item_id}:{_stamp(item.state_at)}:retry"
        if step is InboxStep.PREPARE:
            await self._enqueue_prepare(item)
        elif step is InboxStep.PROCESS:
            await self._enqueue_process(item.user_id, item.type_id, [item.item_id], key=key)
        elif step is InboxStep.EXECUTE:
            await self._enqueue_execute(item.user_id, item.type_id, [item.item_id], key=key)

    async def _enqueue_prepare(self, item: OwnerInboxItem, raise_on_failure: bool = False) -> bool:
        try:
            await self._queue.enqueue_worker_task(
                "owner_inbox_prepare", {"user_id": item.user_id, "item_id": item.item_id},
                deadline_seconds=TASK_DEADLINE_S,
                dedup_key=f"owner-inbox-prepare:{item.item_id}:{_stamp(item.state_at)}:{item.attempts}",
            )
            return True
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={item.type_id} id={item.label} state={item.state.value} prepare task "
                         f"not enqueued: {type(exc).__name__}")
            if raise_on_failure:
                raise
            return False

    async def _enqueue_process(self, user_id: str, type_id: str, item_ids: Sequence[str], *, key: str,
                               delay_seconds: int = 0) -> bool:
        try:
            await self._queue.enqueue_worker_task(
                "owner_inbox_process", {"user_id": user_id, "type_id": type_id, "item_ids": list(item_ids)},
                delay_seconds=delay_seconds, deadline_seconds=TASK_DEADLINE_S,
                dedup_key=f"owner-inbox-process:{user_id}:{type_id}:{key}",
            )
            return True
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} process task not enqueued: "
                         f"{type(exc).__name__}")
            return False

    async def _enqueue_execute(self, user_id: str, type_id: str, item_ids: Sequence[str], *, key: str) -> bool:
        try:
            await self._queue.enqueue_worker_task(
                "owner_inbox_execute", {"user_id": user_id, "type_id": type_id, "item_ids": list(item_ids)},
                deadline_seconds=TASK_DEADLINE_S, dedup_key=f"owner-inbox-execute:{user_id}:{type_id}:{key}",
            )
            return True
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} execute task not enqueued: "
                         f"{type(exc).__name__}")
            return False
