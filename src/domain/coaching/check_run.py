"""One plan check being run (COACHING_PLATFORM_RFC §5.3.6 items 2 to 5, §9; kernel concept §3.5, §4.5): which status
record the checker's task may act on, what it writes, and the coach's re-queue. Pure: stdlib and domain. The cycle's
table is `plan_check.py`'s; the task is `src/services/coaching/plan_check_task.py`.

- **Due** (`due`): the status record a task was queued for is run only while it is the latest status of its check, that
  status waits for the checker (`pending`, or `retry`), the check is open and no newer check took its place
  (`superseded`). So a delivery that comes again after its result, an old task beside a retry, and a late result all
  write nothing. The rule is read before the model is called and again inside the commit's log.
- **Superseded**: a newer check whose scope covers the checked version was opened. An open check of another scope
  (another frame's first plan) is no newer check of this version: both get their result.
- **What the result writes**, in one transaction: each finding, then `findings_in`, by `engine`; when the check has no
  finding, a unit plan in force `unchecked` past it loses the mark there (`unchecked_end`). A failure writes `failed`
  with `failures`, the checker's failed deliveries over every round of this check.
- **When** (`Stamps`): never before the latest `plan_check` record (nor the value a mark's end replaces), on the client day or at the instant (a programme
  whose client moved west would otherwise date the result before the check it answers, and the check would stay
  pending). Each record is one microsecond after the one before it.
- **The coach's re-queue** (`retry_target`): the newest open check, not superseded, that failed, or whose result has
  not come since an earlier client day (`overdue`: its task was lost). A check under way today is not queued twice.

This module holds the rules of one concept, a check's run, waiving the one-public-class rule (RFC §4.1).

Public interface:
    CheckFinding(part, criterion, text)
    status_of(log, pending), superseded(log, pending), overdue(status, day)
    due(log, record_id) -> Optional[ValueRecord]           the pending record of the check to run
    retry_target(log, day) -> Optional[ValueRecord]        the status record a retry follows
    Stamps(day, at, after).next() -> (date, datetime)
    status_fields(status, latest, failures) -> fields
    unchecked_end(marked, plans, checked) -> Optional[fields]
    result_writes(...), failed_writes(...) -> CommitWrites
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .envelope import FORM_VERSION, Envelope
from .ids import record_id
from .names import ENGINE, PLAN_CHECK_ATTR, UNCHECKED, UNIT_PLAN_ATTR, Actor, PlanCheckStatus, RecordKind
from .plan_check import CheckLog, passes_check
from .records import PlanFinding, PlanRecord, ValueRecord
from .store_calls import CommitReads, CommitWrites

_WAITING = frozenset({PlanCheckStatus.PENDING.value, PlanCheckStatus.RETRY.value})
_CARRIED = ("plan", "version", "milestone", "held")
FINDING_WHY = "the plan checker found this in the plan it checked"
FINDINGS_IN_WHY = "the plan checker read the plan; its findings are in"
FAILED_WHY = "the plan checker gave no result"
UNCHECKED_END_WHY = "the plan check that had failed is made and asks nothing more of the unit plan in force"


@dataclass(frozen=True)
class CheckFinding:
    """One thing the checker found: the plan's part, the criterion it does not meet, and what is wrong."""

    part: str
    criterion: str
    text: str


def _plan(record: ValueRecord) -> str:
    return str(record.fields.get("plan") or "")


def status_of(log: CheckLog, pending: ValueRecord) -> ValueRecord:
    """The latest status record of `pending`'s check (itself while nothing followed)."""
    return next(r for r in reversed(log.records) if _plan(r) == _plan(pending))


def superseded(log: CheckLog, pending: ValueRecord) -> bool:
    """Whether a newer check took this one's place (module docstring)."""
    kind = log.kind_of(pending)
    checked = log.plans.get(_plan(pending))
    if kind is None or checked is None:
        return True                     # a milestone or a plan this version does not know: nothing to check it by
    pendings = log.pendings()
    later = pendings[pendings.index(pending) + 1:]
    return any(log.in_scope(p, kind, checked.for_) for p in later)


def due(log: CheckLog, record: str) -> Optional[ValueRecord]:
    """The pending record of the check to run for the status record `record`, or None (module docstring)."""
    asked = next((r for r in log.records if r.envelope.id == record), None)
    pending = log.pending_of(_plan(asked)) if asked is not None else None
    if asked is None or pending is None or status_of(log, pending) is not asked:
        return None
    if asked.fields.get("status") not in _WAITING or not log.is_open(pending) or superseded(log, pending):
        return None
    return pending


def awaited(status: Optional[ValueRecord], day: date) -> bool:
    """Whether a check's result is still to come: asked for on this client day."""
    return status is not None and status.fields.get("status") in _WAITING and status.envelope.on >= day


def overdue(status: Optional[ValueRecord], day: date) -> bool:
    """Whether a check waits for a result since an earlier client day: its task was lost."""
    return status is not None and status.fields.get("status") in _WAITING and status.envelope.on < day


def retry_target(log: CheckLog, day: date) -> Optional[ValueRecord]:
    for pending in reversed(log.open_checks()):
        status = status_of(log, pending)
        failed = status.fields.get("status") == PlanCheckStatus.FAILED.value
        if (failed or overdue(status, day)) and not superseded(log, pending):
            return status
    return None


class Stamps:
    """The day and instant of each record written after the ones in `after` (module docstring)."""

    def __init__(self, day: date, at: datetime, after: Iterable[Optional[ValueRecord]]) -> None:
        self._step = timedelta(microseconds=1)
        self._on, self._at = day, at
        for record in after:
            if record is not None:
                self._on = max(self._on, record.envelope.on)
                self._at = max(self._at, record.envelope.at + self._step)

    def next(self) -> Tuple[date, datetime]:
        at, self._at = self._at, self._at + self._step
        return self._on, at


def status_fields(status: PlanCheckStatus, latest: ValueRecord, failures: int = 0) -> Dict[str, Any]:
    """The fields of a check's next status: the check it is of, and its failures so far when there are any."""
    fields = {k: latest.fields[k] for k in _CARRIED if latest.fields.get(k) is not None}
    return {"status": status.value, **fields, **({"failures": failures} if failures else {})}


def failures_of(status: ValueRecord) -> int:
    count = status.fields.get("failures")
    return count if isinstance(count, int) else 0


def unchecked_end(marked: Optional[ValueRecord], plans: Mapping[str, PlanRecord],
                  checked: str) -> Optional[Dict[str, Any]]:
    """The fields of the unit plan in force once `checked`'s check asks nothing more of it: `marked`'s without the
    mark, or None when no `unchecked` value of that check's version is in force."""
    if marked is None or not marked.fields.get(UNCHECKED) or not passes_check(marked, plans, checked):
        return None
    return {k: v for k, v in marked.fields.items() if k != UNCHECKED}


def _env(id: str, kind: RecordKind, stamp: Tuple[date, datetime], why: str) -> Envelope:
    return Envelope(id=id, kind=kind.value, form_version=FORM_VERSION, on=stamp[0], at=stamp[1], by=ENGINE,
                    actor=Actor.CODE.value, why=why)


def _value(reads: CommitReads, stamps: Stamps, attribute: str, fields: Dict[str, Any], why: str,
           cites: Tuple[str, ...]) -> ValueRecord:
    rid = record_id(RecordKind.VALUE, reads.allocate(RecordKind.VALUE.value))
    return ValueRecord(envelope=_env(rid, RecordKind.VALUE, stamps.next(), why), attribute=attribute, fields=fields,
                       cites=cites)


def result_writes(reads: CommitReads, log: CheckLog, status: ValueRecord, found: Sequence[CheckFinding],
                  marked: Optional[ValueRecord], stamps: Stamps) -> CommitWrites:
    """The check's result: its findings, then `findings_in`, and the mark's end when there is no finding."""
    checked = _plan(status)
    records: List[Any] = []
    for finding in found:
        fid = record_id(RecordKind.PLAN_FINDING, reads.allocate(RecordKind.PLAN_FINDING.value))
        records.append(PlanFinding(
            envelope=_env(fid, RecordKind.PLAN_FINDING, stamps.next(), FINDING_WHY), plan=checked,
            version=log.plans[checked].version, milestone=str(status.fields.get("milestone") or ""),
            part=finding.part, criterion=finding.criterion, text=finding.text))
    records.append(_value(reads, stamps, PLAN_CHECK_ATTR, status_fields(PlanCheckStatus.FINDINGS_IN, status),
                          FINDINGS_IN_WHY, (checked,)))
    ended = unchecked_end(marked, log.by_check, checked) if not found else None
    if ended is not None:
        records.append(_value(reads, stamps, UNIT_PLAN_ATTR, ended, UNCHECKED_END_WHY, (str(ended.get("plan")),)))
    return CommitWrites(records=tuple(records), answer=tuple(r.envelope.id for r in records))


def failed_writes(reads: CommitReads, status: ValueRecord, deliveries: int, stamps: Stamps) -> CommitWrites:
    """The check's failure once the queue's deliveries are spent."""
    fields = status_fields(PlanCheckStatus.FAILED, status, failures_of(status) + deliveries)
    record = _value(reads, stamps, PLAN_CHECK_ATTR, fields, FAILED_WHY, (_plan(status),))
    return CommitWrites(records=(record,), answer=(record.envelope.id,))
