"""InboxIntakeService: the one place that decides what a connection's records become in its box (the owner inbox's
intake, `domain/owner_inbox_intake.py`).

A source door (today the MCP tool `put_record`, `composition/inbox_intake_mcp_setup.py`) authenticates its caller and
hands over an `IntakeConnection` (user, account, grant, client, box: all from the verified credential) and the records as
sent. Every limit lives here, never in a source: records per call, each record's format and size (the box's `parse`),
records per connection per day and records per box per user per day (a shared `WindowCounter`, UTC day). The connection's
cap is counted before the box's, so one source's flood exhausts its own cap and the box cap only, and other connections
keep their room while the box cap holds. A duplicate is the connection's own: the source's record id is namespaced by the
grant (`connection_source_id`) before `OwnerInboxService.receive` derives the item id from it.

Each record is answered with one `IntakeAnswer` of the closed set: `accepted` (created), `duplicate` (the connection
already sent that id, with the same or another body), `limit`, `refused` (not a record of the box, or a box this service
has no spec for) and `error` (anything unexpected: logged by exception type only, never its message, which can quote
the record). Logs carry ids by 8 characters and counts, never record content.
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Sequence

from ..domain.owner_inbox import ReceiveOutcome
from ..domain.owner_inbox_intake import (
    DAY_S,
    InboxIntakeSpec,
    IntakeAnswer,
    IntakeConnection,
    RecordRefused,
    connection_source_id,
)
from ..ports.window_counter import WindowCounter
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_service import OwnerInboxService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class InboxIntakeService:
    def __init__(self, *, inbox: "OwnerInboxService", specs: Mapping[str, InboxIntakeSpec], counter: WindowCounter,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        for box, spec in specs.items():
            if spec.box.box != box:
                raise ValueError(f"the intake box registered as {box!r} names itself {spec.box.box!r}")
        self._inbox = inbox
        self._specs = dict(specs)
        self._counter = counter
        self._clock = clock

    @property
    def boxes(self) -> Sequence[str]:
        return tuple(self._specs)

    async def put(self, connection: IntakeConnection, records: Sequence[Any]) -> List[IntakeAnswer]:
        """One answer per record, in order. Never raises."""
        spec = self._specs.get(connection.box)
        who = f"user={connection.user_id[:8]} grant={connection.grant_id[:8]} box={connection.box[:40]}"
        if spec is None:
            logger.warning(f"[InboxIntake] put {who}: the box takes no intake; {len(records)} records refused")
            return [IntakeAnswer.REFUSED] * len(records)
        answers: List[IntakeAnswer] = []
        for position, raw in enumerate(records):
            if position >= spec.caps.per_call:
                answers.append(IntakeAnswer.LIMIT)
                continue
            answers.append(await self._one(spec, connection, raw, who))
        tally: Dict[str, int] = {}
        for answer in answers:
            tally[answer.value] = tally.get(answer.value, 0) + 1
        counts = " ".join(f"{name}={tally[name]}" for name in sorted(tally))
        logger.info(f"[InboxIntake] put {who} records={len(records)} {counts}")
        return answers

    async def _one(self, spec: InboxIntakeSpec, connection: IntakeConnection, raw: Any, who: str) -> IntakeAnswer:
        try:
            record = spec.parse(raw)
        except RecordRefused as refused:
            logger.info(f"[InboxIntake] put {who}: a record refused ({refused.reason})")
            return IntakeAnswer.REFUSED
        except Exception as exc:
            logger.error(f"❌ [InboxIntake] put {who}: parsing a record failed: {type(exc).__name__}")
            return IntakeAnswer.ERROR
        try:
            now = self._clock()
            if await self._counter.increment(f"inbox_c:{connection.grant_id}", DAY_S,
                                             now) > spec.caps.per_connection_per_day:
                return IntakeAnswer.LIMIT
            if await self._counter.increment(f"inbox_b:{connection.user_id}:{connection.box}", DAY_S,
                                             now) > spec.caps.per_box_per_day:
                return IntakeAnswer.LIMIT
            payload = {**record.payload, "client_id": connection.client_id, "client_name": connection.client_name}
            outcome = await self._inbox.receive(
                connection.box, connection.user_id, connection.account_id,
                connection_source_id(connection.grant_id, record.source_id), payload, record.occurred_at,
                record.body_hash)
        except Exception as exc:
            # the type only: an exception's message can quote the record
            logger.error(f"❌ [InboxIntake] put {who}: a record was not stored: {type(exc).__name__}")
            return IntakeAnswer.ERROR
        return IntakeAnswer.ACCEPTED if outcome is ReceiveOutcome.CREATED else IntakeAnswer.DUPLICATE
