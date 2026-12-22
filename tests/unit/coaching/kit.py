"""Record builders for the kernel suite (`tests/unit/coaching/`): invented values, the toy type only."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from src.domain.coaching.envelope import Envelope
from src.domain.coaching.names import RecordKind

DAY = date(2027, 3, 8)
NOON = datetime(2027, 3, 8, 12, 0, tzinfo=timezone.utc)


def env(id: str, kind: str = RecordKind.VALUE.value, on: date = DAY, minute: int = 0, by: str = "intake",
        actor: str = "coach_turn", why: str = "said so") -> Envelope:
    at = datetime(on.year, on.month, on.day, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=minute)
    return Envelope(id=id, kind=kind, form_version=1, on=on, at=at, by=by, actor=actor, why=why)

