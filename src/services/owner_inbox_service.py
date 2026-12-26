"""OwnerInboxService: the owner inbox's one service (docs/10_rfcs/VOICE_NOTES_RFC.md §9.3-§9.5, §7.3).

Things that arrive from outside the chat live here as items of a registered type (`InboxItemTypePort`) until their run
hands them on; the service owns their shared life and a type supplies only what differs. What "hand on" means is each
type's own policy behind `hand` (§9.4): this service, its run lock and its tick know no type.

- `receive`: a source adapter's entry. Creates the item `received` by a create-if-absent on its source id (a second upload
  with the same body hash is `duplicate`, with another `conflict`, §7.3), makes sure the `(user, type)` schedule state
  exists and enqueues `owner_inbox_prepare`. It returns only after the item is stored and the task enqueued: a failed
  enqueue raises, so the source answers an error and its sender retries (Cloud Run throttles CPU after the response).
- `items_of(user_id, type_id)`: the user's items of a type that still wait or were handed on, for a source that has to know
  what it brought before.
- `extend(item_id, payload, body_hash)`: a source's later word on an item it brought: the item with `payload` in place of the
  one it had. Only while the item waits (`received`, `pending`), and under the pair's run lock, so that a hand-over under way
  never sends one half and marks both as sent. The item keeps its place; one still `received` is prepared anew, since a
  prepare under way holds the payload of before. False: nothing changed (it moved on, or the lock is held).
- `prepare(item_id)`: the `owner_inbox_prepare` task. The type's `prepare`, then `pending`; an `immediate` type gets its
  `owner_inbox_process` task at once, or at the end of the quiet hours.
- `process_now(user_id, type_id)`: `$inbox` and the Cabinet's Process now. Enqueues the type's `owner_inbox_process` task
  at once (the task the tick enqueues on schedule). The owner started it, so the quiet hours do not apply; the request
  answers before the run, whose hand-over is the type's own and may take long. An enqueued task is recorded as the
  pair's `requested_at` (the Cabinet shows "queued" until a run takes the lock, which clears it).
- `run(user_id, types)`: the `owner_inbox_process` task. Per type: takes the `(user, type)` run lock by a precondition
  write, lists the pending items (at most the type's `run_max_items`) and, when there are any, calls the type's `hand`
  once with them. No pending item, no `hand` call. A started hand-over makes the items it names `done` (their final hook runs); one
  that did not start (or raised) changes no item, counts no attempt and leaves the schedule's anchor where it was, with
  its `failed_runs` one higher, so the next tick retries the run (§9.5). The type may report its progress through the
  context's `progress` (stored on the schedule state). A handed item keeps the type's read note for it
  (`HandOutcome.notes`, `OwnerInboxItem.read_note`); a run that had items ends with its `InboxRunSummary` (handed, not
  read: those with a read note, left) as the pair's `last_result`, also when it raised after handing some.
- `send_one(user_id, item_id)`: the owner's press on one item of a press-only type (`InboxInvariants.press_only`: a
  lesson call; the call page's button, Lelik's flag, the Cabinet's Send). The run above with a one-item selection, inline
  so the press gets its answer (`SendOutcome`): the same run lock (held `SEND_LOCK_FOR`; a held lock is `busy`), the same
  hand-over, transition, final hook and result. It reads the user fresh and refuses a locked account; it takes a
  `received` item as well as a `pending` one (the send never waits for the prepare: the item is made `pending` with its
  payload as it is), answers `already_sent` for a `done` one, once the type has started anew what failed of its work on it
  (`InboxItemTypePort.sent_again`; `failed` when that could not be started), and never records a failed run: a press that did not get
  through is answered and pressed again, never retried by the tick (which would hand items nobody pressed).
  A press-only type is never run otherwise: `run`, `process_now` and the tick's retry refuse it.
- `retry(item_id, user_id)`: the Cabinet's Retry of a failed item: back where its failed step starts, that step enqueued.
- `tick(now)`: the `owner_inbox_tick` job (§9.5). Recomputes every pair's `due_at` from fresh settings and enqueues a run
  for a due one, or for one whose last run did not start (both named by the due time or the retry and the count of failed
  runs: the rhythm is in stored state, names dedupe for an hour only); re-enqueues items stuck in `received` (and
  `pending` of an `immediate` type, which a held run lock can leave behind); expires failed items, and every open item of
  a type with a `pending_keep` that long after it happened; purges.

Failures of `prepare` are counted on the item (`attempts`, at MAX_ATTEMPTS `failed` with the step's name) and logged as
ERROR; the tick's backstop re-enqueues the step. A store or queue error of the service's own propagates, logged first.
Log lines are `[OwnerInbox] type=<t> id=<8 chars> state=<s> ...`: ids, states, counts and exception classes, never a
payload.
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from ..domain.owner_inbox import (
    OPEN_STATES,
    RUN_LOCK_FOR,
    SEND_LOCK_FOR,
    STUCK_AFTER,
    HandOutcome,
    IllegalTransition,
    InboxRunContext,
    InboxRunResult,
    InboxRunSummary,
    InboxScheduleState,
    InboxStep,
    InboxTickReport,
    InboxTransition,
    OwnerInboxItem,
    OwnerInboxState,
    PrepareDiscard,
    ReceiveOutcome,
    RetryOutcome,
    SendOutcome,
    attempt_failed,
    expired,
    handed,
    prepare_discarded,
    prepared,
    received_item,
    retried,
)
from ..domain.owner_inbox_policy import InboxSchedule, InboxSettings, after_quiet_hours, scheduled_due
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_settings_port import InboxSettingsPort
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger

if TYPE_CHECKING:
    from .inactive_user_check import InactiveUserCheck
    from .owner_timezone_resolver import OwnerTimezoneResolver

# The Cloud Tasks dispatch deadline of every owner inbox task: a prepare may transcribe, a run holds the type's hand-over,
# which may be a whole background turn (up to 25 minutes, the `DAILY_DIGEST` budget); the Cloud Tasks maximum, also the
# main service's Cloud Run request timeout (`--timeout=1800`), as the memory inbox's tasks (INBOX_DEADLINE_S).
TASK_DEADLINE_S = 1800


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(at: datetime) -> int:
    return int(at.timestamp())


@dataclass
class _RunTally:
    """One type's run as it goes: how many items it took and which it handed. No items: no summary (the last result
    stays)."""
    items: int = 0
    handed: List[OwnerInboxItem] = field(default_factory=list)

    def summary(self, finished_at: datetime) -> Optional[InboxRunSummary]:
        if not self.items:
            return None
        return InboxRunSummary(finished_at=finished_at, handed=len(self.handed),
                               not_read=sum(1 for item in self.handed if item.read_note is not None),
                               left=self.items - len(self.handed))


class OwnerInboxService:
    def __init__(self, *, store: OwnerInboxRepository, types: Mapping[str, InboxItemTypePort], task_queue: TaskQueue,
                 settings: InboxSettingsPort, owner_zones: "OwnerTimezoneResolver",
                 clock: Callable[[], datetime] = _utcnow,
                 inactive_users: Optional["InactiveUserCheck"] = None) -> None:
        """`inactive_users`: `send_one`'s account-lock check (the user read fresh); None does not check (`main()`
        passes it; the entry-point test pins that)."""
        for type_id, item_type in types.items():
            if item_type.type_id != type_id:
                raise ValueError(f"the owner inbox type registered as {type_id!r} names itself {item_type.type_id!r}")
        self._store = store
        self._types = dict(types)
        self._queue = task_queue
        self._settings = settings
        self._owner_zones = owner_zones
        self._clock = clock
        self._inactive = inactive_users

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

    async def items_of(self, user_id: str, type_id: str) -> List[OwnerInboxItem]:
        """The user's open items of `type_id` and those handed on that are still kept, oldest first."""
        return await self._store.list_items(user_id, {*OPEN_STATES, OwnerInboxState.DONE}, type_id)

    async def extend(self, item_id: str, payload: Mapping[str, Any], body_hash: str) -> bool:
        """The waiting item with `payload` in place of its own (module docstring)."""
        item = await self._store.get(item_id)
        schedule = await self._store.schedule(item.user_id, item.type_id) if item is not None else None
        if item is None or schedule is None:
            return False

        written: List[bool] = []

        async def write(tally: _RunTally) -> bool:      # a run that did its work whatever became of the write
            written.append(await self._extended(item_id, payload, body_hash))
            return True

        await self._under_lock(schedule, SEND_LOCK_FOR, write)
        if written == [True]:
            return True
        logger.info(f"[OwnerInbox] type={item.type_id} id={item.label} not extended: it moved on or is being handed on")
        return False

    async def _extended(self, item_id: str, payload: Mapping[str, Any], body_hash: str) -> bool:
        """The write under the lock, over the item as it is now."""
        item = await self._store.get(item_id)
        if item is None or item.state not in (OwnerInboxState.RECEIVED, OwnerInboxState.PENDING):
            return False
        anew = item.state is OwnerInboxState.RECEIVED
        changed = OwnerInboxItem.model_validate({**item.model_dump(), "payload": dict(payload), "body_hash": body_hash,
                                                 **({"state_at": self._clock(), "attempts": 0} if anew else {})})
        if not await self._apply(InboxTransition(item.item_id, item.state, item.state_at, changed), "extended"):
            return False
        if anew:
            await self._enqueue_prepare(changed)
        return True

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
        if isinstance(answer, PrepareDiscard):
            return await self._discard(item_type, item, answer)
        transition = prepared(item, answer, self._clock())
        if not await self._apply(transition, "prepared"):
            return await self._store.get(item_id)
        pending = transition.item
        settings, zone = await self._effective(item_type, pending.user_id, pending.account_id)
        if settings.schedule is InboxSchedule.IMMEDIATE:
            now = self._clock()
            start = after_quiet_hours(now, settings.quiet_hours, zone)
            await self._enqueue_process(pending.user_id, pending.type_id,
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
        if self._types[type_id].policy.invariants.press_only:
            logger.warning(f"[OwnerInbox] type={type_id} user={user_id[:8]} process now refused: its items go on only "
                           f"on the owner's press")
            return False
        now = self._clock()
        queued = await self._enqueue_process(user_id, type_id, key=f"now:{_stamp(now)}")
        logger.info(f"[OwnerInbox] type={type_id} user={user_id[:8]} process now: queued={queued}")
        if queued:
            try:
                await self._store.mark_requested(user_id, type_id, now)
            except Exception as exc:       # the run is queued all the same; only the Cabinet's "queued" is missing
                logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} process now: the request was not "
                             f"recorded: {type(exc).__name__}")
        return queued

    async def run(self, user_id: str, types: Sequence[str]) -> InboxRunResult:
        """Hand on the user's pending items of `types`, one `hand` call per type that has any."""
        handed_items: List[OwnerInboxItem] = []
        not_started: List[str] = []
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
            if item_type.policy.invariants.press_only:
                logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} run refused: its items go on only on "
                             f"the owner's press")
                errors.append(type_id)
                continue
            ran = await self._under_lock(schedule, RUN_LOCK_FOR, lambda tally, it=item_type, sc=schedule: (
                self._run_type(it, sc, handed_items, tally)))
            if ran is None:
                logger.info(f"[OwnerInbox] type={type_id} user={user_id[:8]} run: the run lock is held; nothing run")
                locked.append(type_id)
            elif not ran:
                not_started.append(type_id)
        logger.info(f"[OwnerInbox] user={user_id[:8]} run types={','.join(types)} handed={len(handed_items)} "
                    f"not_started={len(not_started)} locked={len(locked)} errors={len(errors)}")
        return InboxRunResult(user_id=user_id, handed=tuple(handed_items), not_started=tuple(not_started),
                              locked=tuple(locked), errors=tuple(errors))

    async def _under_lock(self, schedule: InboxScheduleState, lock_for: timedelta,
                          work: Callable[["_RunTally"], Awaitable[bool]]) -> Optional[bool]:
        """`work` under the pair's run lock, its end recorded (`finish_run`, with what `work` answered as `ok` and the
        tally's result); None when another run or send holds the lock (nothing done). A raise is logged and
        propagates, recorded as a run that did not start."""
        user_id, type_id = schedule.user_id, schedule.type_id
        run_id = uuid.uuid4().hex
        now = self._clock()
        if not await self._store.take_run_lock(user_id, type_id, run_id, now, now + lock_for):
            return None
        ok = False
        tally = _RunTally()
        try:
            ok = await work(tally)
            return ok
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} run failed: {type(exc).__name__}")
            raise
        finally:
            ended = self._clock()
            await self._store.finish_run(user_id, type_id, run_id, ended, ok, result=tally.summary(ended))

    async def _run_type(self, item_type: InboxItemTypePort, schedule: InboxScheduleState,
                        handed_items: List[OwnerInboxItem], tally: "_RunTally") -> bool:
        """One type's run under its lock: False when its hand-over did not start (or raised). `tally` counts the
        run's items and the ones it handed, as they happen (a raise keeps what was counted)."""
        user_id, type_id = schedule.user_id, schedule.type_id
        items = await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id,
                                             limit=item_type.policy.invariants.run_max_items)
        if not items:
            return True
        return await self._hand(item_type, schedule, items, handed_items, tally) is not None

    async def _hand(self, item_type: InboxItemTypePort, schedule: InboxScheduleState, items: List[OwnerInboxItem],
                    handed_items: List[OwnerInboxItem], tally: "_RunTally") -> Optional[HandOutcome]:
        """The type's hand-over of `items` (pending) and the transitions it names: the outcome, or None when it did not
        start (or raised; nothing changed)."""
        user_id, type_id = schedule.user_id, schedule.type_id
        tally.items = len(items)
        zone = (await self._owner_zones.resolve(schedule.account_id)).zone
        context = InboxRunContext(user_id=user_id, account_id=schedule.account_id, zone=zone, now=self._clock(),
                                  progress=self._progress_of(user_id, type_id))
        retried = "pressed again" if item_type.policy.invariants.press_only else "retried at the next tick"
        try:
            outcome = await item_type.hand(items, context)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} items={len(items)} hand-over raised "
                         f"{type(exc).__name__}: not started, {retried}")
            return None
        if not outcome.started:
            logger.warning(f"[OwnerInbox] type={type_id} user={user_id[:8]} items={len(items)} hand-over did not "
                           f"start: {retried}")
            return None
        retain = item_type.policy.invariants.purge_after_final
        for item in items:
            if item.item_id not in outcome.refs:
                continue                    # left out by the type: still pending, for the next run
            transition = handed(item, outcome.refs[item.item_id], self._clock(), retain,
                                read_note=outcome.notes.get(item.item_id))
            if await self._apply(transition, "handed"):
                handed_items.append(transition.item)
                tally.handed.append(transition.item)
                await self._on_final(item_type, transition.item)
        return outcome

    def _progress_of(self, user_id: str, type_id: str) -> Callable[[int, int], Awaitable[None]]:
        """The run's `progress` callback: stores `done` of `total` on the pair's schedule state; a failed write is
        logged and never fails the run."""
        async def progress(done: int, total: int) -> None:
            try:
                await self._store.run_progress(user_id, type_id, done, total)
            except Exception as exc:
                logger.warning(f"[OwnerInbox] type={type_id} user={user_id[:8]} run progress {done}/{total} not "
                               f"stored: {type(exc).__name__}")
        return progress

    # ------------------------------------------------------------------------------------------------ send one

    async def send_one(self, user_id: str, item_id: str) -> SendOutcome:
        """The owner's press on one item of a press-only type: hand that item on now, once (module docstring)."""
        item = await self._store.get(item_id)
        item_type = self._types.get(item.type_id) if item is not None else None
        if item is None or item_type is None or item.user_id != user_id or not item_type.policy.invariants.press_only:
            logger.info(f"[OwnerInbox] id={item_id[:8]} user={user_id[:8]} send: no such item of the owner's to send")
            return SendOutcome.NOT_FOUND
        early = self._send_state(item)
        if early is not None and early is not SendOutcome.ALREADY_SENT:
            return early
        if self._inactive is not None and await self._inactive.is_inactive(user_id):
            logger.warning(f"[OwnerInbox] type={item.type_id} id={item.label} user={user_id[:8]} send refused: the "
                           f"account is locked")
            return SendOutcome.LOCKED
        if early is not None:
            return early if await self._sent_again(item_type, item) else SendOutcome.FAILED
        schedule = await self._store.schedule(user_id, item.type_id)
        if schedule is None:                # receive makes it; a missing one is made again, never a refusal
            await self._store.ensure_schedule(user_id, item.account_id, item.type_id, self._clock())
            schedule = await self._store.schedule(user_id, item.type_id)
        if schedule is None:
            logger.error(f"❌ [OwnerInbox] type={item.type_id} id={item.label} send: no schedule state to lock")
            return SendOutcome.FAILED
        answer: List[SendOutcome] = []

        async def send(tally: _RunTally) -> bool:
            # Every end of a press is a run that did its work: a failed press is answered, never retried by the tick.
            try:
                answer.append(await self._send_locked(item_type, schedule, item_id, tally))
            except Exception as exc:
                logger.error(f"❌ [OwnerInbox] type={item_type.type_id} id={item_id[:8]} send failed: "
                             f"{type(exc).__name__}")
                answer.append(SendOutcome.FAILED)
            return True

        if await self._under_lock(schedule, SEND_LOCK_FOR, send) is None:
            logger.info(f"[OwnerInbox] type={item.type_id} id={item.label} send: the run lock is held; busy")
            return SendOutcome.BUSY
        logger.info(f"[OwnerInbox] type={item.type_id} id={item.label} send: {answer[0].value}")
        return answer[0]

    @staticmethod
    async def _sent_again(item_type: InboxItemTypePort, item: OwnerInboxItem) -> bool:
        try:
            again = await item_type.sent_again(item)
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={item.type_id} id={item.label} sent again: {type(exc).__name__}")
            return False
        logger.info(f"[OwnerInbox] type={item.type_id} id={item.label} sent again: {'already sent' if again else 'failed'}")
        return again

    @staticmethod
    def _send_state(item: OwnerInboxItem) -> Optional[SendOutcome]:
        """The answer a press gets from the item's state alone (None: it can be sent)."""
        if item.state is OwnerInboxState.DONE:
            return SendOutcome.ALREADY_SENT
        if item.state not in (OwnerInboxState.RECEIVED, OwnerInboxState.PENDING):
            return SendOutcome.NOT_FOUND
        return None

    async def _send_locked(self, item_type: InboxItemTypePort, schedule: InboxScheduleState, item_id: str,
                           tally: _RunTally) -> SendOutcome:
        """The press under the run lock: the item read again (another press may have sent it meanwhile), made
        `pending` when it is still `received` (its payload as it is), handed on alone."""
        item = await self._store.get(item_id)
        if item is None:
            return SendOutcome.NOT_FOUND
        early = self._send_state(item)
        if early is not None:
            return early
        if item.state is OwnerInboxState.RECEIVED:
            # Lost when the prepare made it pending meanwhile (with its title), or it moved on: read again either way.
            await self._apply(prepared(item, item.payload, self._clock()), "pending (sent before its prepare)")
            item = await self._store.get(item_id)
            if item is None:
                return SendOutcome.NOT_FOUND
            early = self._send_state(item)
            if early is not None:
                return early
            if item.state is not OwnerInboxState.PENDING:
                return SendOutcome.FAILED
        handed_now: List[OwnerInboxItem] = []
        outcome = await self._hand(item_type, schedule, [item], handed_now, tally)
        if outcome is None:
            return SendOutcome.FAILED
        if item.item_id in outcome.refs:
            # Handed on by the type: the send happened, whether or not the `done` write won (it never loses under the
            # lock but to the tick's expiry, logged by `_apply`).
            return SendOutcome.SENT
        return SendOutcome.NO_PROJECT if outcome.left.get(item.item_id) == "no_project" else SendOutcome.FAILED

    # ------------------------------------------------------------------------------------------------ retry

    async def retry(self, item_id: str, *, user_id: str) -> RetryOutcome:
        """The owner's retry of a failed item: back where its failed step starts, and that step enqueued."""
        item = await self._store.get(item_id)
        if item is None or item.type_id not in self._types:
            logger.info(f"[OwnerInbox] id={item_id[:8]} retry: no such item")
            return RetryOutcome.NOT_FOUND
        if item.user_id != user_id:
            logger.info(f"[OwnerInbox] id={item.label} retry: another user's item")
            return RetryOutcome.OTHER_USER
        if item.state is not OwnerInboxState.FAILED:
            logger.info(f"[OwnerInbox] type={item.type_id} id={item.label} state={item.state.value} retry: stale")
            return RetryOutcome.STALE
        transition = retried(item, self._clock())
        if not await self._apply(transition, "retried"):
            return RetryOutcome.STALE
        await self._enqueue_prepare(transition.item)
        return RetryOutcome.RETRIED

    # ------------------------------------------------------------------------------------------------ tick

    async def tick(self, now: datetime) -> InboxTickReport:
        counts = {"runs": 0, "expired": 0, "requeued": 0, "purged": 0, "errors": 0}
        stuck_before = now - STUCK_AFTER
        for item in await self._store.in_state_before(OwnerInboxState.RECEIVED, stuck_before):
            if self._known(item) is not None and await self._enqueue_prepare(item):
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
        logger.info(f"[OwnerInbox] tick runs={report.runs} expired={report.expired} requeued={report.requeued} "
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
        outside_quiet = after_quiet_hours(now, settings.quiet_hours, zone) == now
        immediate = settings.schedule is InboxSchedule.IMMEDIATE
        failed = schedule.failed_runs
        press_only = item_type.policy.invariants.press_only
        if press_only:
            key: Optional[str] = None       # never on a clock, never retried: only the owner's press hands it on
        elif due is not None and due <= now:
            key = f"{_stamp(due)}:{failed}"
        elif failed > 0 and (outside_quiet or not immediate):
            key = f"retry:{failed}"         # a run whose hand-over did not start, on no clock (§9.5)
        else:
            key = None
        if key is not None and await self._enqueue_process(user_id, type_id, key=key):
            counts["runs"] += 1
        if immediate and outside_quiet and key is None:       # a run queued above takes the stuck items too
            stuck = [i for i in await self._store.list_items(user_id, {OwnerInboxState.PENDING}, type_id)
                     if i.state_at < now - STUCK_AFTER]
            if stuck and await self._enqueue_process(user_id, type_id, key=(
                    f"{stuck[0].item_id}:{_stamp(stuck[0].state_at)}:{failed}")):
                counts["requeued"] += 1
        keep = item_type.policy.invariants.pending_keep
        if keep is not None:
            for item in await self._store.list_items(user_id, OPEN_STATES, type_id):
                if item.occurred_at + keep <= now:          # counted from when it happened, whatever its state
                    await self._expire(item_type, item, now, f"expired (kept {keep.days} days)", counts)
        for item in await self._store.list_items(user_id, {OwnerInboxState.FAILED}, type_id):
            if item.state_at + timedelta(days=settings.expire_days) <= now:       # counted from when it failed
                await self._expire(item_type, item, now, "expired (failed)", counts)

    async def _expire(self, item_type: InboxItemTypePort, item: OwnerInboxItem, now: datetime, what: str,
                      counts: Dict[str, int]) -> None:
        transition = expired(item, now, item_type.policy.invariants.purge_after_final)
        if await self._apply(transition, what):
            counts["expired"] += 1
            await self._on_final(item_type, transition.item)

# ------------------------------------------------------------------------------------------------ plumbing

    def _known(self, item: OwnerInboxItem) -> Optional[InboxItemTypePort]:
        item_type = self._types.get(item.type_id)
        if item_type is None:
            logger.error(f"❌ [OwnerInbox] type={item.type_id} id={item.label} state={item.state.value}: "
                         f"the type is not registered; the item is left as it is")
        return item_type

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
                    f"{what}{'' if applied else ': lost the precondition'}")
        return applied

    async def _discard(self, item_type: InboxItemTypePort, item: OwnerInboxItem,
                       discard: PrepareDiscard) -> Optional[OwnerInboxItem]:
        transition = prepare_discarded(item, self._clock(), item_type.policy.invariants.purge_after_final)
        if not await self._apply(transition, f"discarded by the type ({discard.reason})"):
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

    async def _enqueue_process(self, user_id: str, type_id: str, *, key: str, delay_seconds: int = 0) -> bool:
        try:
            await self._queue.enqueue_worker_task(
                "owner_inbox_process", {"user_id": user_id, "type_id": type_id},
                delay_seconds=delay_seconds, deadline_seconds=TASK_DEADLINE_S,
                dedup_key=f"owner-inbox-process:{user_id}:{type_id}:{key}",
            )
            return True
        except Exception as exc:
            logger.error(f"❌ [OwnerInbox] type={type_id} user={user_id[:8]} process task not enqueued: "
                         f"{type(exc).__name__}")
            return False
