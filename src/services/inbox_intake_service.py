"""InboxIntakeService: the one place that decides what a connection's envelopes become in its box (the owner inbox's
intake, `domain/owner_inbox_intake.py`; the envelope's form, `domain/inbox_envelope.py`).

A source door (today the MCP tool `send`, `composition/inbox_intake_mcp_setup.py`) authenticates its caller and hands
over an `IntakeConnection` (user, account, grant, client, box: all from the verified credential) and the envelopes as
sent. Every limit lives here, never in a source: envelopes per call, each envelope's form, size and attachment kinds
(`read_envelope` with the box's accepted kinds; a full card number or IBAN in its text or a text file is masked, and the
envelope answered `accepted_masked`), envelopes per connection per day
and envelopes per box per user per day (a shared `WindowCounter`, UTC day). The connection's cap is counted before the
box's, so one source's flood exhausts its own cap and the box cap only, and other connections keep their room while the
box cap holds.

No deduplication (owner, 2026-12-15: the sorter decides duplicates later): every envelope accepted is an item of its
own, received under a fresh id (`new_id`), at the receipt time. Its attachments go to the media bucket BEFORE the item is
received, so an item never names a missing file; each item's files sit under its own id (`attachment_key`), so no two
calls ever write the same object. When a file write fails, everything this envelope wrote is deleted. When `receive`
raises, nothing is deleted: it can raise after the item is stored (the enqueue of its prepare step failed, which the
tick retries), and an item must never lose its files; an orphan left by a `receive` that stored nothing lives as long
as the media bucket's age rule. An outcome other than `created` (a fresh id already taken, which `uuid4` makes
impossible) is an `error` that deletes nothing either: the names could then be the other item's own files.

Each envelope is answered with one `Verdict`: `accepted` (or `accepted_masked`), `limit`, `refused` with its reason, or
`error` (anything unexpected: logged by exception type only, never its message, which can quote the envelope). Logs
carry ids by 8 characters, counts and answer or reason codes, never a text, a file name or a match.
"""
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Sequence

from ..domain.attachment_kind import KIND_MIME_TYPES
from ..domain.inbox_envelope import (
    Envelope,
    EnvelopeRefused,
    attachment_key,
    attachment_ref,
    envelope_payload,
    read_envelope,
)
from ..domain.owner_inbox import ReceiveOutcome, item_id_for
from ..domain.owner_inbox_intake import (
    DAY_S,
    InboxIntakeSpec,
    IntakeAnswer,
    IntakeConnection,
    RefusalReason,
    Verdict,
)
from ..ports.media_storage_port import MediaStoragePort
from ..ports.window_counter import WindowCounter
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_service import OwnerInboxService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return uuid.uuid4().hex


class InboxIntakeService:
    def __init__(self, *, inbox: "OwnerInboxService", specs: Mapping[str, InboxIntakeSpec], counter: WindowCounter,
                 media: MediaStoragePort, clock: Callable[[], datetime] = _utcnow,
                 new_id: Callable[[], str] = _new_id) -> None:
        for box, spec in specs.items():
            if spec.box.box != box:
                raise ValueError(f"the intake box registered as {box!r} names itself {spec.box.box!r}")
        self._inbox = inbox
        self._specs = dict(specs)
        self._counter = counter
        self._media = media
        self._clock = clock
        self._new_id = new_id

    async def send(self, connection: IntakeConnection, envelopes: Sequence[Any]) -> List[Verdict]:
        """One verdict per envelope, in order. Never raises."""
        spec = self._specs.get(connection.box)
        who = f"user={connection.user_id[:8]} grant={connection.grant_id[:8]} box={connection.box[:40]}"
        if spec is None:
            logger.warning(f"[InboxIntake] send {who}: the box takes no intake; {len(envelopes)} envelopes refused")
            return [Verdict.refused(RefusalReason.CONNECTION)] * len(envelopes)
        verdicts: List[Verdict] = []
        for position, raw in enumerate(envelopes):
            if position >= spec.caps.per_call:
                verdicts.append(Verdict(IntakeAnswer.LIMIT))
                continue
            verdicts.append(await self._one(spec, connection, raw, who))
        tally: Dict[str, int] = {}
        for verdict in verdicts:
            name = verdict.reason.value if verdict.reason is not None else verdict.answer.value
            tally[name] = tally.get(name, 0) + 1
        counts = " ".join(f"{name}={tally[name]}" for name in sorted(tally))
        logger.info(f"[InboxIntake] send {who} envelopes={len(envelopes)} {counts}")
        return verdicts

    async def _one(self, spec: InboxIntakeSpec, connection: IntakeConnection, raw: Any, who: str) -> Verdict:
        try:
            envelope = read_envelope(raw, spec.accepted)
        except EnvelopeRefused as refused:
            logger.info(f"[InboxIntake] send {who}: an envelope refused ({refused.reason.value})")
            return Verdict.refused(refused.reason)
        except Exception as exc:
            logger.error(f"❌ [InboxIntake] send {who}: reading an envelope failed: {type(exc).__name__}")
            return Verdict(IntakeAnswer.ERROR)
        try:
            now = self._clock()
            if await self._counter.increment(f"inbox_c:{connection.grant_id}", DAY_S,
                                             now) > spec.caps.per_connection_per_day:
                return Verdict(IntakeAnswer.LIMIT)
            if await self._counter.increment(f"inbox_b:{connection.user_id}:{connection.box}", DAY_S,
                                             now) > spec.caps.per_box_per_day:
                return Verdict(IntakeAnswer.LIMIT)
        except Exception as exc:
            logger.error(f"❌ [InboxIntake] send {who}: an envelope was not stored: {type(exc).__name__}")
            return Verdict(IntakeAnswer.ERROR)
        return await self._store(connection, envelope, now, who)

    async def _store(self, connection: IntakeConnection, envelope: Envelope, now: datetime, who: str) -> Verdict:
        source_id = self._new_id()
        item_id = item_id_for(connection.user_id, connection.box, source_id)
        written: List[str] = []
        try:
            refs = []
            for number, attachment in enumerate(envelope.attachments, start=1):
                key = attachment_key(connection.user_id, connection.box, item_id, number, attachment)
                written.append(key)       # before the write: a write that fails half-way is deleted too
                await self._media.store(attachment.data, key, KIND_MIME_TYPES[attachment.kind])
                refs.append(attachment_ref(key, attachment))
        except Exception as exc:
            # the type only: an exception's message can quote the envelope
            logger.error(f"❌ [InboxIntake] send {who}: an envelope was not stored: {type(exc).__name__}")
            await self._drop(written, who)
            return Verdict(IntakeAnswer.ERROR)
        try:
            payload = envelope_payload(envelope, refs, connection.client_id, connection.client_name)
            outcome = await self._inbox.receive(connection.box, connection.user_id, connection.account_id, source_id,
                                                payload, now, envelope.body_hash)
        except Exception as exc:
            # `receive` can raise after the item is stored (its prepare step not enqueued: the tick retries it), so
            # the files stay: an item never loses its files, and an orphan lives only as long as the bucket's rule
            logger.error(f"❌ [InboxIntake] send {who}: an envelope was not stored: {type(exc).__name__}")
            return Verdict(IntakeAnswer.ERROR)
        if outcome is not ReceiveOutcome.CREATED:
            # A fresh id already taken: its files may be the other item's own (same name), so nothing is deleted.
            logger.error(f"❌ [InboxIntake] send {who}: a fresh item id was already taken ({outcome.value})")
            return Verdict(IntakeAnswer.ERROR)
        if written:
            logger.info(f"[InboxIntake] send {who} id={item_id[:8]} attachments={len(written)} "
                        f"bytes={sum(len(a.data) for a in envelope.attachments)}")
        return Verdict(IntakeAnswer.ACCEPTED_MASKED if envelope.masked else IntakeAnswer.ACCEPTED)

    async def _drop(self, keys: Sequence[str], who: str) -> None:
        """Delete what one envelope wrote: its keys are under its own fresh item id, so no other item's file is
        touched."""
        for key in keys:
            try:
                await self._media.delete(key)
            except Exception as exc:
                logger.warning(f"[InboxIntake] send {who}: an orphan attachment was not deleted: "
                               f"{type(exc).__name__}")
