"""InboxSecretaryService: the hand-over of every envelope box of the owner inbox (decisions/inbox_secretary.md).

`session(items, context, box, title=, keep=)` is one run's hand-over (`EnvelopeBoxItemType.hand`), under the run lock the
inbox holds for it:

1. The box's batches older than `keep` (the box's `purge_after_final`) are pruned, so the folder holds what the
   identity window still names (a failure is logged and the session goes on).
2. The batch's name is chosen before any letter is read: the owner-local start minute, or the next free minute when a
   file already holds it, up to `BATCH_NAME_TRIES` (none free: the session raises before reading; the inbox retries
   the run). Notes that name the batch being written are therefore never stale.
3. The letters are taken in order of receipt while the deadline allows (`inbox_secretary.may_start_letter`: the run
   lock must still cover one model call and the margin), so the task is never cut mid-way and no letter is read twice.
   The run's progress (`context.progress`) is 0 of the session's letters before the first and one more after each
   letter, whatever its answer (the Cabinet shows "N of M").
4. Per letter: identity notes against the box's handed letters and the letters recorded before it in this session;
   every attachment opened by the standard open path (`FileConversionService.open`, the reader's native formats), each
   given to the model after a text part `Attachment <n>: <name>`; a text body cut by the secretary itself at
   `ATTACHMENT_TEXT_MAX` (the header then says so) and marked as outside content (`present_text`, which then cuts
   nothing); a native file staged and removed in `finally`; then ONE tool-less model call (`LetterReaderPort.read`). A
   file the open path cannot read is noted "not read" on its line with the secretary's own short reason
   (`unread_reason`: the open path's chat notes never reach the batch) and the rest still goes to the model; a letter
   with nothing readable is recorded as not read without a call.
5. The answer: OK is recorded; REFUSED is recorded as "Letter not read" and closed; UNAVAILABLE (the model, the parser,
   anything unexpected) leaves the letter pending and logs ERROR (the ERROR policy alerts), and two in a row end the
   session.
6. The batch is written ONCE, at the end, read-only (`write_background(read_only=True)`), under the chosen name; a file
   that took the name meanwhile makes the session raise (nothing is handed; the inbox retries the run).
7. The letters written are handed (`done`, their reference the batch name), each that was not (fully) read with its
   read note (`inbox_secretary.read_note`: the letter's own code, else its first unread attachment's), which the
   Cabinet shows; the others stay pending.

Dependencies by constructor injection: the inbox store (the handed letters), the file opener, the workspace, the letter
reader and a clock; `call_timeout` is the reader's call budget (composition passes the agent config's). Services import
no other service at runtime (REQ-ARCH-22): the opener and the workspace are typed under TYPE_CHECKING. Log lines are
`[InboxSecretary] type=<t> user=<8> ...`: labels, counts and reasons, never a letter's text.
"""
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Callable, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo

from ..domain.document_open import OpenedFile
from ..domain.document_presentation import present_text
from ..domain.document_read import ReadOutcome, ReadStatus
from ..domain.drive_open_cut import head_at_paragraph
from ..domain.file_ref import FileRefKind
from ..domain.inbox_secretary import (
    ATTACHMENT_TEXT_MAX,
    GONE_CODE,
    NOT_OWNED_CODE,
    SECRETARY_ORIGIN,
    Letter,
    LetterNotes,
    LetterPart,
    LetterReading,
    ReadingStatus,
    RecordedLetter,
    SecretaryBox,
    attachment_label,
    batch_names,
    batch_path,
    box_folder,
    identity_notes,
    letter_header,
    letter_of,
    may_start_letter,
    read_note,
    render_batch,
    unread_code,
    unread_text,
)
from ..domain.native_format import NativeFormat
from ..domain.owner_inbox import RUN_LOCK_FOR, HandOutcome, InboxRunContext, OwnerInboxItem, OwnerInboxState
from ..domain.workspace import BackgroundWrite
from ..ports.letter_reader_port import LetterReaderPort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .file_conversion_service import FileConversionService
    from .workspace_service import WorkspaceService

_STORE = FileRefKind.DELIVERED.value         # an envelope's attachment opens as a delivered document
_UNAVAILABLE_IN_A_ROW = 2
# An open answered with one of these (or with no read at all: no document service) is the system's outage, not the
# file's: the letter waits for the next session.
_OUTAGE_STATUSES = frozenset({ReadStatus.MODEL_UNAVAILABLE, ReadStatus.PARSER_UNAVAILABLE})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class _Outage(Exception):
    """An open that failed for the system's sake: the letter is not read now."""


class InboxSecretaryService:
    def __init__(self, *, store: OwnerInboxRepository, files: "FileConversionService", workspace: "WorkspaceService",
                 reader: LetterReaderPort, call_timeout: timedelta,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._store = store
        self._files = files
        self._workspace = workspace
        self._reader = reader
        self._call_timeout = call_timeout
        self._clock = clock

    async def session(self, items: Sequence[OwnerInboxItem], context: InboxRunContext, box: SecretaryBox, *,
                      title: str, keep: timedelta) -> HandOutcome:
        """One run's hand-over of a box's pending `items` (module docstring). Raises only when the handed letters
        cannot be listed, no batch name is free or the batch cannot be written: nothing is handed then."""
        if not items:
            return HandOutcome.handed({})
        type_id, user_id = items[0].type_id, context.user_id
        await self._prune(user_id, type_id, context.now - keep)
        earlier = [letter_of(item) for item in await self._store.list_items(user_id, {OwnerInboxState.DONE}, type_id)]
        try:
            formats = await self._reader.native_formats(user_id)
        except Exception as exc:
            logger.error(f"❌ [InboxSecretary] type={type_id} user={user_id[:8]} the reader cannot be resolved: "
                         f"{type(exc).__name__}; {len(items)} letters wait for the next session")
            return HandOutcome.handed({})
        name = await self._free_name(user_id, type_id, context)
        recorded: List[RecordedLetter] = []
        notes_of: Dict[str, str] = {}
        in_a_row = 0
        total = len(items)
        await context.progress(0, total)
        for done, item in enumerate(sorted(items, key=lambda i: (i.received_at, i.item_id)), start=1):
            if not may_start_letter(self._clock() - context.now, self._call_timeout, RUN_LOCK_FOR):
                logger.info(f"[InboxSecretary] type={type_id} user={user_id[:8]} the run's time is up after "
                            f"{len(recorded)} letters; the rest wait for the next session")
                break
            letter = letter_of(item)
            notes = identity_notes(letter, earlier + [r.letter for r in recorded])
            reading, unread, cut, nothing = await self._read(letter, notes, box, context, formats, name)
            await context.progress(done, total)
            if reading.status is ReadingStatus.UNAVAILABLE:
                logger.error(f"❌ [InboxSecretary] type={type_id} letter={letter.label} received="
                             f"{letter.received_at:%Y-%m-%d} unread: {reading.reason}")
                in_a_row += 1
                if in_a_row >= _UNAVAILABLE_IN_A_ROW:
                    logger.error(f"❌ [InboxSecretary] type={type_id} user={user_id[:8]} {in_a_row} letters in a row "
                                 f"could not be read; the session ends")
                    break
                continue
            in_a_row = 0
            recorded.append(RecordedLetter(letter=letter, notes=notes, reading=reading, cut=cut,
                                           unread={number: unread_text(code) for number, code in unread.items()}))
            note = read_note(reading, unread, nothing_readable=nothing)
            if note is not None:
                notes_of[letter.item_id] = note
        if not recorded:
            return HandOutcome.handed({})
        await self._write(user_id, type_id, name, recorded, title=title, context=context, keep=keep)
        logger.info(f"[InboxSecretary] type={type_id} user={user_id[:8]} batch {name}: {len(recorded)} of "
                    f"{len(items)} letters recorded")
        return HandOutcome.handed({r.letter.item_id: name for r in recorded}, notes_of)

    # ------------------------------------------------------------------------------------------------ one letter

    async def _read(self, letter: Letter, notes: LetterNotes, box: SecretaryBox, context: InboxRunContext,
                    formats: Tuple[NativeFormat, ...],
                    batch: str) -> Tuple[LetterReading, Dict[int, str], FrozenSet[int], bool]:
        """The letter's reading, its unread attachments (number -> read-note code), the attachments whose text was cut,
        and whether nothing in it could be read (then refused without a call)."""
        deadline_at = self._clock().timestamp() + self._call_timeout.total_seconds()
        parts: List[LetterPart] = []
        unread: Dict[int, str] = {}
        cut: Set[int] = set()
        staged: List[str] = []
        try:
            if letter.text.strip():
                parts.append(LetterPart(text=present_text(
                    letter.text, store=_STORE, ref=f"letter {letter.label}", label="the letter's text",
                    nonce=secrets.token_hex(8), outcome=ReadOutcome(status=ReadStatus.TEXT))))
            for attachment in letter.attachments:
                try:
                    opened = await self._files.open(attachment.path, context.user_id, context.account_id,
                                                    consumer=formats, deadline_at=deadline_at)
                except FileNotFoundError:
                    unread[attachment.number] = GONE_CODE
                    continue
                except PermissionError:
                    unread[attachment.number] = NOT_OWNED_CODE
                    continue
                except Exception as exc:
                    raise _Outage(f"opening attachment {attachment.number} failed: {type(exc).__name__}") from exc
                if opened.native_path:
                    staged.append(opened.native_path)
                part, why, was_cut = self._part(opened, attachment.path,
                                                attachment.name or f"attachment {attachment.number}")
                if part is None:
                    unread[attachment.number] = why
                    continue
                parts.append(LetterPart(text=attachment_label(attachment.number, attachment.name)))
                parts.append(part)
                if was_cut:
                    cut.add(attachment.number)
            if not parts:
                return LetterReading.refused("nothing in it could be read"), unread, frozenset(cut), True
            header = letter_header(letter, notes, {number: unread_text(code) for number, code in unread.items()},
                                   batch=batch, zone=context.zone, cut=cut)
            try:
                reading = await self._reader.read(context.user_id, context.account_id, profile=box.profile,
                                                  parts=parts, notes=header, deadline_at=deadline_at)
            except Exception as exc:          # the port answers, never raises; a raise is still an outage
                reading = LetterReading.unavailable(f"the reader raised {type(exc).__name__}")
            return reading, unread, frozenset(cut), False
        except _Outage as outage:
            return LetterReading.unavailable(str(outage)), unread, frozenset(cut), False
        finally:
            for path in staged:
                try:
                    os.remove(path)
                except FileNotFoundError:
                    logger.debug(f"[InboxSecretary] staged file already removed: {os.path.basename(path)}")

    @staticmethod
    def _part(opened: OpenedFile, ref: str, name: str) -> Tuple[Optional[LetterPart], str, bool]:
        """The model's part of one opened attachment and whether its text was cut, or (None, the read-note code of why
        it was not read, False). The open path's note is never passed on: the reason is the secretary's (`unread_code`,
        its batch words `unread_text`). An outage of the open path raises `_Outage`."""
        if opened.native_path:
            return LetterPart(path=opened.native_path, mime=opened.native_mime, name=name), "", False
        if opened.body:
            outcome = opened.outcome or ReadOutcome(status=ReadStatus.TEXT)
            body = opened.body
            cut = len(body) > ATTACHMENT_TEXT_MAX or bool(outcome.cut_within_pages)
            if len(body) > ATTACHMENT_TEXT_MAX:
                body = head_at_paragraph(body, ATTACHMENT_TEXT_MAX)
            return LetterPart(text=present_text(body, store=_STORE, ref=ref, label=name,
                                                nonce=secrets.token_hex(8), outcome=outcome)), "", cut
        if opened.outcome is None or opened.outcome.status in _OUTAGE_STATUSES:
            status = "no read" if opened.outcome is None else opened.outcome.status.value
            raise _Outage(f"the open path is unavailable ({status})")
        return None, unread_code(opened.outcome.status), False

    # ------------------------------------------------------------------------------------------------ the batch

    async def _prune(self, user_id: str, type_id: str, older_than: datetime) -> None:
        try:
            pruned = await self._workspace.prune_background(user_id, box_folder(type_id), origin=SECRETARY_ORIGIN,
                                                            older_than=older_than)
        except Exception as exc:
            logger.error(f"❌ [InboxSecretary] type={type_id} user={user_id[:8]} old batches not pruned: "
                         f"{type(exc).__name__}")
            return
        if pruned:
            logger.info(f"[InboxSecretary] type={type_id} user={user_id[:8]} pruned {pruned} old batches")

    async def _free_name(self, user_id: str, type_id: str, context: InboxRunContext) -> str:
        """The batch's name, chosen before any letter is read: the first of `batch_names` no live file holds.
        RuntimeError when all are taken (nothing is read or handed; the run is retried)."""
        names = batch_names(context.now.astimezone(ZoneInfo(context.zone)))
        taken = await self._workspace.live_paths(user_id, box_folder(type_id))
        for name in names:
            if batch_path(type_id, name) not in taken:
                return name
            logger.warning(f"[InboxSecretary] type={type_id} user={user_id[:8]} batch name {name} is taken; "
                           f"trying the next minute")
        logger.error(f"❌ [InboxSecretary] type={type_id} user={user_id[:8]} no free batch name among {len(names)}; "
                     f"nothing is read or handed and the run is retried")
        raise RuntimeError("no free batch name")

    async def _write(self, user_id: str, type_id: str, name: str, recorded: List[RecordedLetter], *,
                     title: str, context: InboxRunContext, keep: timedelta) -> None:
        """Write the batch under its chosen name; RuntimeError when a file took the name meanwhile (the notes name
        this batch, so it is never written under another name)."""
        text = render_batch(title=title, name=name, started_at=context.now, delete_after=context.now + keep,
                            zone=context.zone, letters=recorded)
        outcome = await self._workspace.write_background(user_id, batch_path(type_id, name), text,
                                                         origin=SECRETARY_ORIGIN, read_only=True)
        if outcome is not BackgroundWrite.WRITTEN:
            logger.error(f"❌ [InboxSecretary] type={type_id} user={user_id[:8]} batch name {name} was "
                         f"{outcome.value} during the session; nothing is handed and the run is retried")
            raise RuntimeError("the batch's name was taken during the session")
