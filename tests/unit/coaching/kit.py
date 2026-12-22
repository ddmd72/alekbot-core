"""Record builders for the kernel suite (`tests/unit/coaching/`): invented values, the toy type only."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping, Optional

from src.domain.coaching.envelope import Envelope
from src.domain.coaching.names import RecordKind, SittingStatus
from src.domain.coaching.records import SittingRecord, ValueRecord

DAY = date(2027, 3, 8)
NOON = datetime(2027, 3, 8, 12, 0, tzinfo=timezone.utc)


def env(id: str, kind: str = RecordKind.VALUE.value, on: date = DAY, minute: int = 0, by: str = "intake",
        actor: str = "coach_turn", why: str = "said so") -> Envelope:
    at = datetime(on.year, on.month, on.day, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=minute)
    return Envelope(id=id, kind=kind, form_version=1, on=on, at=at, by=by, actor=actor, why=why)


def value(id: str, attribute: str, fields: Mapping[str, Any], on: date = DAY, minute: int = 0, by: str = "intake",
          key: Optional[str] = None, supersedes: Optional[str] = None) -> ValueRecord:
    return ValueRecord(envelope=env(id, on=on, minute=minute, by=by), attribute=attribute, fields=dict(fields),
                       key=key, supersedes=supersedes)


def sitting(box: str, seq: int, on: date = DAY, status: SittingStatus = SittingStatus.OPEN,
            line: Any = "u1:l1") -> SittingRecord:
    key = f"{on.isoformat()}:{box}:{seq}"
    return SittingRecord(envelope=env(key, RecordKind.SITTING.value, on=on, by="sitting", actor="code", why=""),
                         box=box, seq=seq, line=line, origin="chat", performed_on=on, recorded_on=on,
                         opened_at=NOON, status=status)
