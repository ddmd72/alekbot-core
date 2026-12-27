"""The `coaching` tool's writes (COACHING_PLATFORM_RFC §5.3.1, §5.3.7): one call, its items each in its own
transaction, in the order written, each answered on its own.

A call is parsed against the steps the programme runs (`write_call.parse_call`); one without its step, or naming a step
the programme does not run, is refused whole, and the refusal names the steps and the programme's `bound_for` (one
read). Each item's pre-read is made (`WriteReads`: the plan check, the type milestones, a named plan, references by
name, the gate windows, the sittings a pause closes, each only for an item that needs it), then it is prepared
(`write_ops.prepare`), checked against the turn's earlier writes (the re-run keys, below), committed (`CoachingStorePort.commit`, where `apply` checks what needs the reads and builds the
records), and its committed value records are handed to the type's `after_write`, awaited after the commit and outside
its transaction (§5.5.8). A store failure (the pre-read's or the commit's) ends the call there: that item and every later one answer
`STORE_FAILED`, and nothing after it is written, so the written order holds.

**No writes in a day run** (§5.3.1): a call in a run whose origin is `COACHING_DAY_RUN_ORIGIN` (the client's daily
message, started by code with the client away) is refused whole with a `Tool note:` before anything is parsed or read.

**After a span write** (§5.4.5): when a committed item wrote a `pauses` value, `on_spans(run)` is awaited after the
commit (the status mirror: the Passport's status line follows the new spans); a failure there is logged and the write
stands.

**After a plan check is queued** (§5.3.6 item 2): when a committed item wrote a `plan_check` value the checker is to
run (`pending` at a milestone, or the coach's `retry`), `on_check(run, record)` is awaited after the commit (the
checker's task). A failure there is logged and the write stands: the check's result does not come, and from the next
client day the summary says so and the coach's `retry` queues it again (`check_run.overdue`).

**The re-run keys (HR M14).** Smart re-runs a whole turn on another provider in the same process; the turn keeps its
id and counts its attempt. This service keeps, per turn, what each committed item wrote under its keys: an identical
item of the same step (any attempt) is a no-op answered with the first id, and in a later attempt a `plan` of the same kind and `for`,
or an `observe` of the same kind and `about`, answers with the first attempt's id whatever its wording, and an `add`
of the same attribute and normalised value whatever its cites, standing and reason (a `note` already keys on its topic
and normalised text alone). The ledger is
in-process, bounded to the latest `TURNS_KEPT` turns and guarded by an asyncio.Lock, since one service serves every
run; a run with no turn id keys on nothing.

**A run for an earlier message** (`CoachingRun.as_of`: the fold's): its records carry that message's instant in place of the
clock's, and an observation of the same message, kind, fields and words that stands on record, whoever wrote it, is
answered as already written (`PreRead.filed`), in any process and after any restart.

Public interface:
    CoachingWriteService(store, registry, after_write, clock, on_spans, on_check)
    write(run, args) -> WriteAnswer
    recorded(run) -> tuple of ids          what the turn's earlier attempts recorded
"""
import asyncio
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Set, Tuple

from ...domain.coaching import coaching_tool_texts as texts
from ...domain.coaching.envelope import FORM_VERSION, Envelope, envelope_problem
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.day_message_texts import DAY_RUN_REFUSED
from ...domain.coaching.names import BOUND_FOR, PAUSES, PLAN_CHECK_ATTR, REPLAN_TRIGGER
from ...domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN
from ...domain.coaching.projection import DocName
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.store_calls import CommitReads, CommitWrites
from ...domain.coaching.write_call import CallRefusal, ItemAnswer, WriteAnswer, WriteItem, parse_call
from ...domain.coaching.write_ops import Applied, Label, Prepared, WriteContext, prepare
from ...domain.coaching.records import ValueRecord
from ...domain.coaching.write_rules import is_correction, steps_run
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .write_reads import WriteReads

STALE_ATTEMPTS = 3                  # a plan write whose plan check, or a pause whose sittings, changed after its read (§9)
AfterWrite = Callable[[str, ProgrammeRef, Tuple[Any, ...]], Awaitable[None]]    # the package, the programme, the records
OnSpans = Callable[[CoachingRun], Awaitable[None]]
OnCheck = Callable[[CoachingRun, ValueRecord], Awaitable[None]]
TURNS_KEPT = 256


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class _Kept:
    attempt: int
    exact: Tuple[Any, ...]
    loose: Optional[Tuple[Any, ...]]
    written: Tuple[str, ...]
    label: Optional[Label]


class CoachingWriteService:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, after_write: AfterWrite,
                 clock: Callable[[], datetime] = _utc_now, on_spans: Optional[OnSpans] = None,
                 on_check: Optional[OnCheck] = None) -> None:
        self._store = store
        self._reads = WriteReads(store, registry)
        self._on_spans = on_spans
        self._on_check = on_check
        self._registry = registry
        self._after_write = after_write
        self._clock = clock
        self._turns: "OrderedDict[Tuple[str, str, str], List[_Kept]]" = OrderedDict()
        self._lock = asyncio.Lock()
        self._last = datetime.min.replace(tzinfo=timezone.utc)   # the latest item's instant

    async def write(self, run: CoachingRun, args: Mapping[str, Any]) -> WriteAnswer:
        """One call of the tool (module docstring)."""
        if run.origin == COACHING_DAY_RUN_ORIGIN:
            return WriteAnswer(DAY_RUN_REFUSED, failed=True, refused=1)
        entry = self._registry.entry(run.package)
        steps = steps_run(entry.descriptor)
        call = parse_call(args, steps)
        if isinstance(call, CallRefusal):
            return WriteAnswer(texts.call_refused(await self._call_refusal(run, call, steps)), failed=True)
        day = run.day(entry.switches.day_cutoff_hour)
        labels: Dict[str, Label] = {}
        lost: Set[str] = set()          # the labels of the items refused so far
        lines: List[str] = []
        written: List[str] = []
        refused = 0
        counts = [0, 0, 0, 0]           # flagged, corrected, unresolved (the run line's), bindings and triggers written
        broken = False
        for item in call.items:
            op = item.op.value if item.op is not None else "?"
            if broken:
                answer = ItemAnswer(item.index, op, texts.item_refused(texts.STORE_FAILED), refused=True)
            else:
                ctx = WriteContext(entry.descriptor, run, call.step, day, run.as_of or self._instant(), labels, lost)
                answer, label, broken = await self._item(run, item, ctx, steps, counts)
                if label is not None and item.label:
                    labels[item.label] = label
                elif answer.refused and item.label:
                    lost.add(item.label)
            lines.append(texts.item_line(answer.index, answer.op, answer.text))
            written.extend(answer.written)
            refused += answer.refused
        done = len(lines) - refused
        return WriteAnswer(texts.call_answer(call.step, lines, done, refused), failed=refused > 0,
                           written=tuple(written), refused=refused, flagged=counts[0], corrected=counts[1],
                           unresolved=counts[2], bound=counts[3] > 0, broken=broken)

    async def recorded(self, run: CoachingRun) -> Tuple[str, ...]:
        """What the turn's earlier attempts recorded (the re-run note's ids, §5.3.1), in written order."""
        key = self._turn_key(run)
        if key is None or run.turn is None:
            return ()
        async with self._lock:
            return tuple(i for kept in self._turns.get(key, ()) if kept.attempt < run.turn.attempt
                         for i in kept.written)

    # ------------------------------------------------------------------------- one item

    async def _item(self, run: CoachingRun, item: WriteItem, ctx: WriteContext, steps: Tuple[str, ...],
                    counts: List[int]) -> Tuple[ItemAnswer, Optional[Label], bool]:
        op = item.op.value if item.op is not None else "?"
        stale: Optional[Applied] = None
        for attempt in range(STALE_ATTEMPTS):
            if attempt:                 # what the item rests on changed: read and commit again, at a new instant
                ctx = replace(ctx, at=run.as_of or self._instant())
            try:
                pre, unresolved = await self._reads.read(run, item, ctx.descriptor, ctx.day, ctx.step)
            except Exception as e:
                logger.error("[CoachingWrite] %s:%s item %d (%s) not read: %s: %s", run.user_id[:8], run.slug,
                             item.index, op, type(e).__name__, e, exc_info=True)
                text = stale.text if stale is not None else texts.item_refused(texts.STORE_FAILED)
                return ItemAnswer(item.index, op, text, refused=True), None, True
            ctx = replace(ctx, pre=pre)
            got = prepare(item, ctx)
            if isinstance(got, str):
                return ItemAnswer(item.index, op, texts.item_refused(got), refused=True), None, False
            prepared = got
            problem = self._envelope_problem(run, item, ctx, steps)
            if problem:
                return ItemAnswer(item.index, op, texts.item_refused(problem), refused=True), None, False
            if prepared.already is not None:
                said = texts.no_op_file if run.file_text else texts.no_op
                return (ItemAnswer(item.index, op, said(prepared.already)), Label(prepared.already), False)
            kept = await self._kept(run, prepared)
            if kept is not None:
                return ItemAnswer(item.index, op, texts.no_op(kept.written[0])), kept.label, False
            try:
                committed = await self._store.commit(run.user_id, run.slug, prepared.names,
                                                     self._guarded(prepared, steps))
            except Exception as e:
                logger.error("[CoachingWrite] %s:%s item %d (%s) not written: %s: %s", run.user_id[:8], run.slug,
                             item.index, op, type(e).__name__, e, exc_info=True)
                return ItemAnswer(item.index, op, texts.item_refused(texts.STORE_FAILED), refused=True), None, True
            applied: Applied = committed.answer
            if not applied.stale:
                break
            stale = applied
            logger.info("[CoachingWrite] %s:%s item %d (%s): what it rests on changed after its read (attempt %d)",
                        run.user_id[:8], run.slug, item.index, op, attempt + 1)
        if applied.refused:
            return ItemAnswer(item.index, op, applied.text, refused=True), None, False
        await self._keep(run, prepared, applied)
        counts[2] += unresolved
        counts[3] += sum(1 for r in committed.written if isinstance(r, ValueRecord)
                         and r.attribute in (BOUND_FOR, REPLAN_TRIGGER))
        counts[0] += sum(1 for r in committed.written if r.envelope.flags)
        counts[1] += sum(1 for r in committed.written if isinstance(r, ValueRecord) and r.supersedes
                         and is_correction(r.envelope.why))
        await self._after_write(run.package, ProgrammeRef(run.user_id, run.slug), tuple(committed.written))
        if self._on_spans is not None and any(isinstance(r, ValueRecord) and r.attribute == PAUSES
                                              for r in committed.written):
            try:
                await self._on_spans(run)
            except Exception as e:      # the next run's start mirrors it
                logger.error("[CoachingWrite] %s:%s the status mirror failed: %s: %s", run.user_id[:8], run.slug,
                             type(e).__name__, e)
        for record in committed.written:
            if isinstance(record, ValueRecord) and record.attribute == PLAN_CHECK_ATTR:
                await self._queue_check(run, record)
        return ItemAnswer(item.index, op, applied.text, written=applied.written), applied.label, False

    async def _queue_check(self, run: CoachingRun, record: ValueRecord) -> None:
        if self._on_check is None:
            return
        try:
            await self._on_check(run, record)
        except Exception as e:
            logger.error("[CoachingWrite] %s:%s the plan check %s is not queued: %s: %s", run.user_id[:8], run.slug,
                         record.envelope.id, type(e).__name__, e)

    @staticmethod
    def _envelope_problem(run: CoachingRun, item: WriteItem, ctx: WriteContext,
                          steps: Tuple[str, ...]) -> Optional[str]:
        """The envelope the item's coach records will carry, checked before the commit, so a refused envelope takes no
        id; the code records' envelopes (`by` a kernel step, actor `code`) cannot fail it."""
        probe = Envelope(id="", kind="", form_version=FORM_VERSION, on=ctx.day, at=ctx.at, by=ctx.step,
                         actor=run.actor, why=str(item.args.get("why") or "").strip(), turn=run.turn)
        return envelope_problem(probe, steps)

    @staticmethod
    def _guarded(prepared: Prepared, steps: Tuple[str, ...]) -> Callable[[CommitReads], CommitWrites]:
        """`apply` with every record's envelope checked (I10 among them) before anything is written: a backstop, as
        `_envelope_problem` has refused a bad envelope before the commit."""

        def apply(reads: CommitReads) -> CommitWrites:
            writes = prepared.apply(reads)
            for record in writes.records:
                problem = envelope_problem(record.envelope, steps)
                if problem:
                    return CommitWrites(answer=Applied(texts.item_refused(problem), refused=True))
            return writes

        return apply

    def _instant(self) -> datetime:
        """The item's instant: the clock, made later than the previous item's, so same-day order is written order."""
        now = self._clock()
        if now <= self._last:
            now = self._last + timedelta(microseconds=1)
        self._last = now
        return now

    async def _call_refusal(self, run: CoachingRun, call: CallRefusal, steps: Tuple[str, ...]) -> str:
        if call.reason:
            return call.reason
        bound_for = await self._bound_for(run)
        return texts.step_missing(steps, bound_for) if call.step_missing else texts.step_unknown(call.step, steps,
                                                                                                   bound_for)

    async def _bound_for(self, run: CoachingRun) -> str:
        try:
            read = await self._store.read_projection(run.user_id, run.slug, (BOUND_FOR,))
        except Exception as e:
            logger.error("[CoachingWrite] %s:%s bound_for not read: %s: %s", run.user_id[:8], run.slug,
                         type(e).__name__, e)
            return ""
        doc = read.docs.get(DocName(BOUND_FOR))
        value = doc.value() if doc is not None else None
        return str(value.fields.get("value") or "") if value is not None else ""

    # ------------------------------------------------------------------------- the re-run ledger

    @staticmethod
    def _turn_key(run: CoachingRun) -> Optional[Tuple[str, str, str]]:
        return (run.user_id, run.slug, run.turn.id) if run.turn is not None and run.turn.id else None

    async def _kept(self, run: CoachingRun, prepared: Prepared) -> Optional[_Kept]:
        key = self._turn_key(run)
        if key is None or run.turn is None:
            return None
        attempt = run.turn.attempt
        async with self._lock:
            for kept in self._turns.get(key, ()):
                if kept.exact == prepared.exact:
                    return kept
                if prepared.loose is not None and kept.loose == prepared.loose and kept.attempt < attempt:
                    return kept
        return None

    async def _keep(self, run: CoachingRun, prepared: Prepared, applied: Applied) -> None:
        key = self._turn_key(run)
        if key is None or run.turn is None or not applied.written:
            return
        async with self._lock:
            self._turns.setdefault(key, []).append(
                _Kept(run.turn.attempt, prepared.exact, prepared.loose, applied.written, applied.label))
            self._turns.move_to_end(key)
            while len(self._turns) > TURNS_KEPT:
                self._turns.popitem(last=False)
