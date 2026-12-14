"""Today's drive operations, moved out of FileManagementAgent (DRIVE_SPECIALIST_RFC §5.5).

One instance per user (the factory memoises it), shared by FileManagementAgent and the drive specialist, so both hold
the same per-user mutation lock, shielded tasks and late-failure notices (USER_DRIVE_RFC §4.13). Every public method
runs one operation and returns a `DriveOutcome` (src/domain/drive_outcome.py): today's text byte for byte, whether
today's code answered it as a success, its outcome class, the items touched, the vision file and the read facts.

Public interface (one call = one operation; `context` is the caller's message context; mutations take `wait_s`):

    configured -> bool                                   a drive service is wired
    async search(context, user_id, *, query, folder, kind, date_from, date_to, drives) -> DriveOutcome
    async search_deleted(context, user_id, query) -> DriveOutcome
    async find_passages(context, user_id, *, question, folder, drives, file_refs, shown, shown_folders,
                        described_files)
                                                         the passages nearest a question (USER_DRIVE_INDEXING_RFC §28.3)
    async read_passages(context, user_id, *, file_ref, passages, shown_folders, described_files)
                                                         one file's passages by number (§28.3 A7)
    async list_folder(context, user_id, folder) -> DriveOutcome
    async open(context, user_id, ref, *, original=False, deadline_at=None, withhold_media=False) -> DriveOutcome
                                                         drive ref, or a stored file (lenient)
    async fetch_stored(context, user_id, ref, *, deadline_at=None) -> DriveOutcome   chat file, delivered key, skill:, workspace:
    async copy(context, user_id, source_ref, *, folder, file_name, wait_s) -> DriveOutcome
    async save_text(context, user_id, text, *, file_name, folder, wait_s) -> DriveOutcome
    async create_folder(context, user_id, folder, *, wait_s) -> DriveOutcome
    async move(context, user_id, ref, *, folder, new_name, wait_s) -> DriveOutcome
    async append(context, user_id, ref, text, *, wait_s) -> DriveOutcome
    async replace(context, user_id, ref, source_ref, *, wait_s) -> DriveOutcome
    async delete(context, user_id, ref, *, wait_s) -> DriveOutcome
    async preflight(user_id) -> DrivePreflight           the specialist's state block (§5.3)
    async folder_path(user_id, folder) -> folder         a write tool's drive: folder ref → its path (§8)
    keep_alive(task)                                     hold a task that must outlive its caller (a note write)
    post_late_note_receipt(user_id, account_id, item)    a note receipt whose write landed after the answer (Δ10)

Connections (MULTI_DRIVE_RFC §6, §9, §11.1): a `drive:<tag>:<item_id>` ref acts on the connection its tag names (resolved
through UserDriveService); a path, a save and a new folder on the mount their first segment names, else on the primary
(`drive_mounts.resolve_path`). Paths are connection-relative below this module and canonical (`<mount>/<path>`) in
everything it prints: every item it puts in an outcome is mounted first (`_shown`). A write is allowed or refused by the
connection's access policy inside UserDriveService before each provider call (DriveAccessRefused: its line, REFUSED); a
move or a replace whose source is on another drive is refused here (CROSS_DRIVE_LINE). A ref that resolves to no live
connection is answered with its code-built line (D13), as not found. Every label and `drive_context` ref an outcome
carries is tagged with the connection the items were read from (`DriveOutcome.ref_tag`).

The `_Transcripts` guard, root protection, never-overwrite, append-only and the move rules stay in UserDriveService.
This module imports no UserDrivePort and no adapter; services are constructor-injected (REQ-ARCH-14: type-only
imports). Delete and replace post receipts via notify_raw (§4.10); a delete or replace that fails after "still running"
was answered posts a late-failure notice, keyed on `DriveOp` (§4.13).
"""

import asyncio
import logging
import mimetypes
import os
import secrets
import time
from dataclasses import dataclass, replace
from typing import (
    TYPE_CHECKING, Any, Awaitable, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple, Union,
)


from ..domain import drive_ref
from ..domain.agent import DeliveryItem
from ..domain.drive_card import owner_note_line
from ..domain.drive_excerpt_caps import ExcerptCaps
from ..domain.drive_excerpt_render import render_excerpts
from ..domain.drive_excerpt_request import excerpt_request, range_request
from ..domain.drive_excerpt_result import ExcerptResult
from ..domain.drive_index_lean import ChunkId
from ..domain.drive_index_params import CARD_ACCURACY_TRUST
from ..domain.drive_index_policy import TRANSCRIBED_KINDS
from ..domain.document_kind import kind_of
from ..domain.document_open import ACTION_SAVE, OpenedFile
from ..domain.email_open_texts import active_kind_refusal_note
from ..domain.document_open_texts import shown_line, storage_read_note
from ..domain.document_presentation import present_text
from ..domain.document_read import (
    CALLER_CONNECTOR, CALLER_OPEN, INTERACTIVE_OPEN_S, SYSTEM_FAULT_STATUSES, ReadOutcome, ReadStatus, reader_skipped,
)
from ..domain.drive_op import DriveOp
from ..domain.native_format import NATIVE_FORMATS_KEY, NativeFormat, from_plain
from ..domain.drive_outcome import DriveOutcome
from ..domain.drive_outcome_class import OutcomeClass
from ..domain.drive_read_facts import ReadFacts
from ..domain.drive_search import (
    STATUS_AMBIGUOUS_FOLDER, STATUS_DISABLED, STATUS_DISCONNECTED, STATUS_DRIVE_REFUSED, STATUS_FOLDER_NOT_FOUND,
    DriveSearchResult, rendered_results, request_from_fields, require_search_terms,
)
from ..domain.drive_search_caps import SearchCaps
from ..domain.drive_wide_batch import parse_batch, parse_wide
from ..domain.file_ref import FileRefKind, classify_ref
from ..domain.untrusted_text import (
    REFERENCE_REMINDER, REFERENCE_REMINDER_ATTACHED, attached_reminder, wrap_untrusted,
)
from ..domain.drive_capture import Capture, born_digital
from ..domain.drive_connection import ROOT_FOLDER, DriveConnection
from ..domain.drive_connection_state import ConnectionState
from ..domain.drive_audience import CURRENT_DRIVE_AUDIENCE, DriveAudience
from ..domain.drive_connector_listing import (
    CONNECTOR_TOPS_HEAD, connector_mount_row, render_connector_mount_listing,
)
from ..domain.drive_mount import Mount
from ..domain.drive_mount_line import MountLine
from ..domain.drive_mount_table import MountTable
from ..domain.drive_mounts import (
    CROSS_DRIVE_LINE, NO_PRIMARY_LINE, NO_TOP_LEVEL_DESTINATION_LINE, canonical_path, is_tree_root, mount_line,
    render_mount_listing, resolve_path,
)
from ..domain.drive_path_target import PathTarget
from ..domain.drive_resolved_ref import ResolvedDriveRef
from ..domain.drive_line import DriveLine
from ..domain.drive_preflight import DrivePreflight
from ..domain.drive_search_line import SearchLine
from ..domain.drive_tier_result import CoverageFacts
from ..domain.exceptions import EmailFileNotTransferable, FileNotResolved, WorkspaceRefused
from ..domain.language import LanguageCode
from ..domain.skill import SKILL_REF_PREFIX
from ..domain.ui_messages import UIMessage
from ..domain.user_drive import (
    VISION_IMAGE_MIME_TYPES,
    DriveAccessRefused,
    DriveFileTooLargeError,
    DriveItem,
    DriveItemNotFoundError,
    DriveMirrorWriteRefused,
    DriveNameConflictError,
    DriveNotConnectedError,
    DrivePathError,
    DriveRefRefused,
    DriveRootProtectedError,
    drive_filename,
    drive_label,
    format_size,
    prepare_drive_text_file,
)
from ..domain.document_limits import (
    MAX_VIDEO_ATTACH_BYTES, OPEN_MAX_CHARS,
)
from ..domain.workspace import (
    FOREIGN_PROJECT, WORKSPACE_REF_PREFIX, is_binary_path, parse_workspace_path, refusal_line, workspace_kind,
)
from ..domain.drive_open_bound import bound, cut_line, path_subject, refusal_text, refuses
from ..domain.drive_open_bound_info import OpenBoundInfo
from ..domain.drive_text_extent import ExtentState, TextExtent
from ..domain.drive_withheld import Withheld
from ..utils.logger import exc_brief, logger

if TYPE_CHECKING:
    from ..ports.language_service_port import LanguageServicePort
    from ..services.drive_note_service import DriveNoteService
    from ..services.drive_search_service import DriveSearchService
    from ..services.file_conversion_service import FileConversionService
    from ..services.localization_service import LocalizationService
    from ..services.user_drive_service import UserDriveService
    from ..services.user_notification_service import UserNotificationService


NOT_CONNECTED = ("The user's drive is not connected or its access expired. "
                 "Ask them to connect it in the Cabinet.")
GONE = "That item is no longer on the drive (deleted or moved out). List again."
NAME_TAKEN = "A file with that name already exists there."
NOT_CONFIGURED = "The drive is not configured."
NO_SEARCH = "Drive search is not available on this deployment."
STILL_RUNNING = ("The drive operation is still running and may complete. Check with a listing "
                 "before retrying; a notice follows for deletes and replaces.")
VIDEO_NOT_SENT = "Could not send the video: the upload to the chat failed. Nothing was delivered."

_LATE_FAILURE_UI = {DriveOp.DELETE: UIMessage.DRIVE_DELETE_FAILED, DriveOp.REPLACE: UIMessage.DRIVE_REPLACE_FAILED}
_SCAN_CAPTURES = frozenset({Capture.SCAN.value, Capture.DOCUMENT_PHOTO.value})


def wrong_store_text(ref: str) -> str:
    """A mutation given a ref that is not on the drive (or none)."""
    if not ref:
        return "file_ref is required: the drive: ref from a [Drive: ...] label."
    return f"'{ref}' is a chat file, not on the user's drive. To put it there use copy_file_to_drive."


@dataclass(frozen=True)
class _LateNotice:
    """What a late-failure notice needs, armed when "still running" was answered (§4.13)."""
    context: Mapping[str, Any]
    ref: str
    user_id: str
    ui: UIMessage


class _Refusal(Exception):
    """A handler's own refusal, raised inside the shielded task and answered by the caller as today's failure."""

    def __init__(self, text: str, cls: OutcomeClass) -> None:
        super().__init__(text)
        self.text = text
        self.cls = cls


_Handler = Callable[[], Awaitable[DriveOutcome]]


class DriveOperations:
    """The drive operations of one user (§5.5). Only touched on the event loop."""

    def __init__(
        self,
        conversion_service: "FileConversionService",
        notification: Optional["UserNotificationService"] = None,
        drive_service: Optional["UserDriveService"] = None,
        localization: Optional["LocalizationService"] = None,
        language_service: Optional["LanguageServicePort"] = None,
        drive_search: Optional["DriveSearchService"] = None,
        drive_notes: Optional["DriveNoteService"] = None,
    ) -> None:
        """`drive_notes` gives an opened file the owner's note as its own block (DRIVE_FILE_NOTES_RFC §6.2), found by the
        item's identity; connections are resolved through `drive_service`, so this module reads no port
        (DRIVE_SPECIALIST_RFC §9.3 B8)."""
        self._drive = drive_service
        self._drive_notes = drive_notes
        self._drive_search = drive_search
        self._localization = localization
        self._language = language_service
        self._conversion_service = conversion_service
        self._notification = notification
        # Shielded mutations still running after their caller stopped waiting (§4.13), kept so the tasks are not
        # garbage-collected mid-flight.
        self._shielded: Set["asyncio.Task[Any]"] = set()
        self._notices: Set["asyncio.Task[Any]"] = set()  # late-failure notices in flight
        # Per shielded task: the notice to post if it raises after "still running" was answered, and the human path
        # of the item it touches, recorded before the provider call.
        self._armed: Dict["asyncio.Task[Any]", _LateNotice] = {}
        self._targets: Dict["asyncio.Task[Any]", str] = {}
        # One user's drive mutations run one at a time (§4.13): a mid-flight retry waits for the first, then the
        # duplicate check sees it. dict.setdefault is atomic on the event loop.
        self._mutation_locks: Dict[str, asyncio.Lock] = {}

    # Every public coroutine is classified here, so a new one cannot be added unclassified (a test pins it). A wrapper
    # that must treat reads and mutations differently (a dry run) reads these sets.
    READ_METHODS = frozenset({"search", "search_deleted", "find_passages", "read_passages", "list_folder", "open",
                              "fetch_stored", "preflight", "folder_path"})
    MUTATION_METHODS = frozenset({"copy", "save_text", "create_folder", "move", "append", "replace", "delete"})
    # The `DriveOp` each method that returns a `DriveOutcome` reports.
    OP_OF: Mapping[str, DriveOp] = {
        "search": DriveOp.SEARCH, "search_deleted": DriveOp.SEARCH, "find_passages": DriveOp.PASSAGES,
        "read_passages": DriveOp.PASSAGES, "list_folder": DriveOp.LIST,
        "open": DriveOp.OPEN, "fetch_stored": DriveOp.OPEN, "copy": DriveOp.COPY, "save_text": DriveOp.SAVE_TEXT,
        "create_folder": DriveOp.CREATE_FOLDER, "move": DriveOp.MOVE, "append": DriveOp.APPEND,
        "replace": DriveOp.REPLACE, "delete": DriveOp.DELETE,
    }

    @property
    def configured(self) -> bool:
        return self._drive is not None

    # ------------------------------------------------------------------
    # Tasks that outlive their caller (the drive specialist's note writes)
    # ------------------------------------------------------------------

    def keep_alive(self, task: "asyncio.Task[Any]") -> None:
        """Hold `task` until it ends: a note write runs under `asyncio.shield` and must finish (and post its late
        receipt) after the execution that started it is gone; this per-user object outlives it."""
        self._shielded.add(task)
        task.add_done_callback(self._shielded.discard)

    def post_late_note_receipt(self, user_id: str, account_id: str, item: DeliveryItem, *, call: bool = True,
                               channel_id: Optional[str] = None, platform: Optional[str] = None) -> None:
        """Post a note receipt (or erase request) whose write landed after the specialist's answer was built
        (DRIVE_FILE_NOTES_RFC §4.5 layer 5, design Δ10): through the notification service's note-receipt path, the
        same one the call path uses. `call=False` is a chat turn: the receipt goes to the run's origin channel
        (`channel_id`, `platform`) with chat wording. Scheduled and held here; never raises (the note is stored whatever happens)."""
        if self._notification is None:
            logger.error("DriveOperations: no notification service: a late drive note %s for %s is not posted",
                         item.type, user_id[:8])
            return
        notification = self._notification

        async def post() -> None:
            try:
                await notification.notify_drive_note_receipt(
                    user_id, account_id, item, call=call, channel_id_override=channel_id, platform_override=platform)
            except Exception as exc:
                logger.error("DriveOperations: late drive note %s for %s failed: %s", item.type, user_id[:8],
                             type(exc).__name__)

        logger.info("DriveOperations: drive note %s landed after the answer for %s: posting it late", item.type,
                    user_id[:8])
        task = asyncio.ensure_future(post())
        self._notices.add(task)
        task.add_done_callback(self._notices.discard)

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    async def search(self, context: Mapping[str, Any], user_id: str, *, query: Any = None, folder: Any = None,
                     kind: Any = None, date_from: Any = None, date_to: Any = None,
                     drives: Any = None, wide: Any = None) -> DriveOutcome:
        """Search the drive index (USER_DRIVE_INDEXING_RFC §10). Returned refs go into drive_context, so "open the
        second one" works on the next turn (§10.4 History). `wide` (the drive connector's, DRIVE_MCP_CONNECTOR_RFC
        §14.2): "yes" selects `SearchCaps.WIDE`, anything else the chat's caps; the chat passes none."""
        async def run() -> DriveOutcome:
            if self._drive_search is None:
                return _fail(DriveOp.SEARCH, "Drive search is not available on this deployment.", OutcomeClass.FAILED)
            try:
                request = request_from_fields(query, folder, kind, date_from, date_to)
                require_search_terms(request)
            except ValueError as e:
                return _fail(DriveOp.SEARCH, str(e), OutcomeClass.REQUEST_ERROR)
            caps = SearchCaps.WIDE if parse_wide(wide) else SearchCaps.DEFAULT
            result = await self._drive_search.search(user_id, request, **_drives_kwargs(drives), **_caps_kwargs(caps))
            if result.status == STATUS_DRIVE_REFUSED:
                return _fail(DriveOp.SEARCH, str(result.refusal), OutcomeClass.REQUEST_ERROR)
            text, more = rendered_results(result, caps=caps)
            return DriveOutcome(op=DriveOp.SEARCH, cls=_search_class(result), text=text,
                                success=True, items=tuple(card.drive_item() for card in result.cards),
                                facts=_search_facts(result), request_text=request.query or "",
                                ref_tag=result.ref_tag, item_tags=_item_tags(result), more=more)
        return await self._call(DriveOp.SEARCH, context, user_id, run, label="")

    async def search_deleted(self, context: Mapping[str, Any], user_id: str, query: Any = None) -> DriveOutcome:
        """The deleted-files search (§27.9.11): transcripts of deleted recordings (and, with the owner-notes source,
        notes on deleted files). An empty query lists the newest. It runs with drive search off: it reads the
        ledger, not the index."""
        async def run() -> DriveOutcome:
            if self._drive_search is None:
                return _fail(DriveOp.SEARCH, "Drive search is not available on this deployment.", OutcomeClass.FAILED)
            found = await self._drive_search.search_deleted(user_id, str(query or ""))
            return DriveOutcome(op=DriveOp.SEARCH, cls=OutcomeClass.OK if found.items else OutcomeClass.NOT_FOUND,
                                text=f"{REFERENCE_REMINDER}\n{found.text}", success=True, items=tuple(found.items),
                                stored_text_shown=found.has_passage, ref_tag=found.ref_tag)
        return await self._call(DriveOp.SEARCH, context, user_id, run, label="")

    async def find_passages(self, context: Mapping[str, Any], user_id: str, *, question: Any, folder: Any = None,
                            drives: Any = None, file_refs: Any = None, shown: FrozenSet[Tuple[str, ChunkId]] = frozenset(),
                            shown_folders: FrozenSet[str] = frozenset(),
                            described_files: FrozenSet[str] = frozenset(), wide: Any = None,
                            batch: Any = None) -> DriveOutcome:
        """The indexed passages nearest `question` (USER_DRIVE_INDEXING_RFC §28.3 A4-A6): within `file_refs`, else
        `folder`, else the whole drive; only chunks not in `shown` (the run's ledger), the ones that ranked again listed
        by id. `shown_folders` / `described_files` are the context the reader has already seen (A18). The result
        carries its typed passages for the run's ledger (A11). `wide` and `batch` are the drive connector's
        (DRIVE_MCP_CONNECTOR_RFC §14.2, §14.3): "yes" selects `ExcerptCaps.WIDE`; batch k replays k identical calls
        (a value that is not a positive integer is a request error with its correction); the chat passes neither."""
        async def run() -> DriveOutcome:
            if self._drive_search is None:
                return _fail(DriveOp.PASSAGES, NO_SEARCH, OutcomeClass.FAILED)
            try:
                request = excerpt_request(question, folder, file_refs)
                number = parse_batch(batch)
            except ValueError as e:
                return _fail(DriveOp.PASSAGES, str(e), OutcomeClass.REQUEST_ERROR)
            caps = ExcerptCaps.WIDE if parse_wide(wide) else ExcerptCaps.DEFAULT
            result = await self._drive_search.excerpts(user_id, request, shown=shown, **_drives_kwargs(drives),
                                                       **_batch_kwargs(caps, number))
            if result.status == STATUS_DRIVE_REFUSED:
                return _fail(DriveOp.PASSAGES, str(result.refusal), OutcomeClass.REQUEST_ERROR)
            return _passages(result, shown_folders, described_files, request_text=request.question)
        return await self._call(DriveOp.PASSAGES, context, user_id, run, label="")

    async def read_passages(self, context: Mapping[str, Any], user_id: str, *, file_ref: Any, passages: Any,
                            shown_folders: FrozenSet[str] = frozenset(),
                            described_files: FrozenSet[str] = frozenset()) -> DriveOutcome:
        """One file's passages by display number (§28.3 A7), delivered whole: chunks already shown included."""
        async def run() -> DriveOutcome:
            if self._drive_search is None:
                return _fail(DriveOp.PASSAGES, NO_SEARCH, OutcomeClass.FAILED)
            try:
                request = range_request(file_ref, passages)
            except ValueError as e:
                return _fail(DriveOp.PASSAGES, str(e), OutcomeClass.REQUEST_ERROR)
            result = await self._drive_search.excerpt_range(user_id, request)
            return _passages(result, shown_folders, described_files, request_text="")
        return await self._call(DriveOp.PASSAGES, context, user_id, run, label=str(file_ref or ""),
                                ref=str(file_ref or ""))

    async def list_folder(self, context: Mapping[str, Any], user_id: str, folder: Any = None) -> DriveOutcome:
        """A folder path (`<mount>/<path>`, or a path on the primary), a `drive:` folder ref (on its connection), as
        search returns them (§26.2, Δ55), or `/`: the drives themselves (MULTI_DRIVE_RFC §11.1)."""
        async def run() -> DriveOutcome:
            wanted = folder or None
            if wanted and is_tree_root(str(wanted)):
                return await self._mount_listing(user_id)
            by_ref = bool(wanted) and drive_ref.is_drive_ref(str(wanted))
            conn: Optional[DriveConnection] = None
            rel: Optional[str] = wanted
            notice = ""
            try:
                if by_ref:
                    target = await self._svc().resolve_ref(user_id, str(wanted))
                    conn = target.connection
                    out = await self._svc().list_folder_by_id(target.handle, target.item_id)
                else:
                    placed = await self._place(user_id, wanted)
                    conn, rel, notice = placed.mount.connection, placed.path, placed.notice
                    out = await self._svc().list_folder(conn.handle, rel or None)
            except DriveItemNotFoundError:
                note = await self._access_note(user_id, ref=str(wanted)) if by_ref else None
                if note is None:
                    raise
                return _fail(DriveOp.LIST, note, OutcomeClass.REFUSED, inaccessible=True)
            except DrivePathError:
                note = (await self._access_note(user_id, path=rel, conn=conn)
                        if wanted and not by_ref else None)
                if note is None:
                    raise
                return _fail(DriveOp.LIST, note, OutcomeClass.REFUSED, inaccessible=True)
            tag = conn.ref_tag
            shown_folder = self._shown(conn, out.folder)
            shown_items = [self._shown(conn, i) for i in out.items]
            if out.connector_tops:
                head = CONNECTOR_TOPS_HEAD.format(drive=conn.mount_name)
            elif out.scope_tops:
                head = f"Folders indexed on {conn.mount_name}:"
            else:
                head = drive_label(shown_folder, tag)
            lines = [head] + [f"  {drive_label(i, tag)}" for i in shown_items]
            if not out.items:
                lines.append("  (empty)")
            if out.truncated:
                lines.append("  … more items not shown; list a subfolder.")
            return _ok(DriveOp.LIST, _noticed("\n".join(lines), notice), [shown_folder, *shown_items], tag=tag)
        return await self._call(DriveOp.LIST, context, user_id, run, label=str(folder or ""))

    async def _mount_listing(self, user_id: str) -> DriveOutcome:
        """`/`: one line per live connection (a mount that needs a reconnect is still listed); a write folder below the root
        is read for its path. Under the connector audience the visible drives only, each with its connector access
        (DRIVE_MCP_CONNECTOR_RFC §7.4, E10b)."""
        table = await self._svc().mounts(user_id)
        if not table.mounts:
            raise DriveNotConnectedError("no drive connection")
        if CURRENT_DRIVE_AUDIENCE.get() is DriveAudience.CONNECTOR:
            return _ok(DriveOp.LIST, await self._connector_listing(user_id, table), [])
        text = render_mount_listing(list(await self._mount_lines(user_id, table, {})))
        return _ok(DriveOp.LIST, text, [])

    async def _connector_listing(self, user_id: str, table: MountTable) -> str:
        """The connector's `/`: one line per visible mount with its connector folders' paths (read in parallel; a
        failed read leaves the paths out) and the owner's drive note (one query; a failure leaves the notes out)."""
        drive_service = self._svc()

        async def folders_of(mount: Mount) -> Tuple[List[str], int]:
            try:
                return await drive_service.connector_folder_paths(mount.connection.handle)
            except Exception as exc:
                logger.warning("[DriveOperations] connector folders read failed: %s", exc_brief(exc))
                return [], 0

        found, texts = await asyncio.gather(asyncio.gather(*(folders_of(m) for m in table.mounts)),
                                            self._note_texts(user_id))
        return render_connector_mount_listing([
            connector_mount_row(m, None, note=texts.get(m.connection_id, ""), folder_paths=paths, more=more)
            for m, (paths, more) in zip(table.mounts, found)])

    async def _note_texts(self, user_id: str) -> Dict[str, str]:
        """The owner's drive notes by connection id; a failure leaves them out."""
        if self._drive_notes is None:
            return {}
        try:
            return await self._drive_notes.drive_note_texts(user_id)
        except Exception as exc:
            logger.warning("[DriveOperations] drive notes read failed for %s: %s", user_id[:8], exc_brief(exc))
            return {}

    async def _mount_lines(self, user_id: str, table: MountTable,
                           states: Mapping[str, SearchLine]) -> Tuple[MountLine, ...]:
        """One line per mount: its write folder's path (read in parallel; a failed read leaves the path out, the line
        then says the path could not be read) and the owner's drive note (one query; a failure leaves the notes out)."""
        drive_service = self._svc()

        async def folder_path_of(mount: Mount) -> Optional[str]:
            if mount.connection.write_folder_id in (None, ROOT_FOLDER):
                return None
            try:
                return await drive_service.write_folder_path(mount.connection.handle)
            except Exception as exc:
                logger.warning("[DriveOperations] write folder read failed: %s", exc_brief(exc))
                return None

        async def scope_of(mount: Mount) -> Tuple[List[str], int]:
            try:
                return await drive_service.scope_folder_paths(mount.connection.handle)
            except Exception as exc:
                logger.warning("[DriveOperations] scope folders read failed: %s", exc_brief(exc))
                return [], 0

        paths, scopes, texts = await asyncio.gather(
            asyncio.gather(*(folder_path_of(m) for m in table.mounts)),
            asyncio.gather(*(scope_of(m) for m in table.mounts)), self._note_texts(user_id))
        return tuple(mount_line(m, states.get(m.connection_id), write_folder_path=path,
                                note=texts.get(m.connection_id, ""), scope_paths=scope[0], scope_more=scope[1])
                     for m, path, scope in zip(table.mounts, paths, scopes))

    async def open(self, context: Mapping[str, Any], user_id: str, ref: str, *, original: bool = False,
                   deadline_at: Optional[float] = None, withhold_media: bool = False) -> DriveOutcome:
        """A `drive:` ref opens from the drive; any other ref is opened from storage (lenient, as today). Every read goes
        through the conversion service's `open` under `deadline_at` (epoch seconds; None: the interactive default).
        `withhold_media` (the drive connector; the chat never sets it): an image, or a recording (audio or video) with no
        stored transcript is answered on its metadata before any download, with `DriveOutcome.withheld` set and no
        text; a recording with a stored transcript still opens as it. Every other file is read with the paid model
        reader off (`CALLER_CONNECTOR`): a PDF the router would hand to the reader answers `Withheld.SCAN`, one with a
        good text layer its parser text, as without the flag."""
        async def run() -> DriveOutcome:
            if not drive_ref.is_drive_ref(ref or ""):
                return await self.fetch_stored(context, user_id, ref, deadline_at=deadline_at)
            try:
                return await self._open_drive_item(context, ref, user_id, original=original, deadline_at=deadline_at,
                                                   withhold_media=withhold_media)
            except DriveItemNotFoundError:
                note = await self._access_note(user_id, ref=ref)
                if note is None:
                    raise
                return _fail(DriveOp.OPEN, note, OutcomeClass.REFUSED, inaccessible=True)
        return await self._call(DriveOp.OPEN, context, user_id, run, label=ref or "", ref=ref or "")

    # ------------------------------------------------------------------
    # Mutations (shielded, one at a time per user)
    # ------------------------------------------------------------------

    async def copy(self, context: Mapping[str, Any], user_id: str, source_ref: str, *, folder: Any = None,
                   file_name: Any = None, wait_s: float) -> DriveOutcome:
        """A chat file, delivered document, `workspace:` or `skill:` file, or an `email:` attachment → the drive (§4.4).
        An `email:` source comes from `resolve_file(action="save")`, named after the attachment unless `file_name`."""
        async def run() -> DriveOutcome:
            ref = source_ref or ""
            # Refuse before naming: drive_filename() on a drive ref would produce "drive_<id>" (§4.4).
            if drive_ref.is_drive_ref(ref):
                return _fail(DriveOp.COPY, f"'{ref}' is already on the drive; use move_file.",
                             OutcomeClass.REQUEST_ERROR)
            if classify_ref(ref) is FileRefKind.EMAIL:
                try:
                    resolved = await self._conversion_service.resolve_file(ref, user_id, action=ACTION_SAVE)
                except FileNotResolved as e:
                    raise _Refusal(e.line, OutcomeClass.REFUSED)
                data = resolved.data
                filename = drive_filename(file_name, resolved.name)
                # D13 (owner decision 2026-11-05): an active kind from an email is not saved either; refused before
                # any upload. Both the attachment's name and the name the file would get on the drive are checked.
                deadline_at = time.time() + wait_s
                for candidate in {resolved.name: resolved, filename: replace(resolved, name=filename)}.values():
                    active = await self._conversion_service.active_kind_of(candidate, deadline_at=deadline_at)
                    if active is not None:
                        logger.info("DriveOperations: copy refused an email attachment (kind=%s)", active)
                        raise _Refusal(active_kind_refusal_note(active), OutcomeClass.REFUSED)
                mime = resolved.mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
                return await self._store(DriveOp.COPY, user_id, data, filename, mime, folder)
            data = await self._source_bytes(ref, user_id, DriveOp.COPY)
            filename = drive_filename(file_name, ref)
            mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            return await self._store(DriveOp.COPY, user_id, data, filename, mime, folder)
        return await self._call(DriveOp.COPY, context, user_id, run, label=source_ref or "", ref=source_ref or "",
                                wait_s=wait_s)

    async def save_text(self, context: Mapping[str, Any], user_id: str, text: str, *, file_name: Any = None,
                        folder: Any = None, wait_s: float) -> DriveOutcome:
        """Text the bot composed → a new text file (§4.7.1): validated before any provider call."""
        async def run() -> DriveOutcome:
            if text == "":
                return _fail(DriveOp.SAVE_TEXT, '"text" is empty: nothing to write. Give the full content of the file.',
                             OutcomeClass.REQUEST_ERROR)
            try:
                filename, data, mime = prepare_drive_text_file(file_name, text)
            except DrivePathError as e:   # the name or the text: a request-shape error, before any provider call
                return _fail(DriveOp.SAVE_TEXT, str(e), OutcomeClass.REQUEST_ERROR)
            return await self._store(DriveOp.SAVE_TEXT, user_id, data, filename, mime, folder)
        return await self._call(DriveOp.SAVE_TEXT, context, user_id, run, label=str(folder or ""), wait_s=wait_s)

    async def create_folder(self, context: Mapping[str, Any], user_id: str, folder: Any, *,
                            wait_s: float) -> DriveOutcome:
        async def run() -> DriveOutcome:
            placed = await self._place(user_id, folder or "")
            conn = placed.mount.connection
            out = await self._svc().ensure_folder(conn.handle, placed.path)
            shown = self._shown(conn, out.folder)
            created = f" Created: {_canon_list(conn, out.created)}." if out.created else " It already existed."
            return _ok(DriveOp.CREATE_FOLDER, _noticed(f"{drive_label(shown, conn.ref_tag)}{created}", placed.notice),
                       [shown], tag=conn.ref_tag)
        return await self._call(DriveOp.CREATE_FOLDER, context, user_id, run, label=str(folder or ""), wait_s=wait_s)

    async def move(self, context: Mapping[str, Any], user_id: str, ref: str, *, folder: Any = None,
                   new_name: Any = None, wait_s: float) -> DriveOutcome:
        """Move and/or rename in one provider call (one `svc.move`). The destination folder is a path on the primary
        unless it names a mount (RFC §11.1); a destination on another drive than the file's is refused (§11.3)."""
        async def run() -> DriveOutcome:
            if not drive_ref.is_drive_ref(ref or ""):
                return _fail(DriveOp.MOVE, wrong_store_text(ref or ""), OutcomeClass.REQUEST_ERROR)
            target = await self._svc().resolve_ref(user_id, ref)
            destination: Optional[str] = folder or None
            notice = ""
            if destination is not None:
                placed = await self._place(user_id, destination)
                if not placed.path:
                    raise _Refusal(NO_TOP_LEVEL_DESTINATION_LINE, OutcomeClass.REQUEST_ERROR)
                if placed.mount.connection_id != target.connection.connection_id:
                    raise _Refusal(CROSS_DRIVE_LINE, OutcomeClass.REFUSED)
                destination, notice = placed.path or None, placed.notice
            out = await self._svc().move(target.handle, target.item_id, destination, new_name or None)
            conn = target.connection
            created = f" Created folders: {_canon_list(conn, out.created)}." if out.created else ""
            after = self._shown(conn, out.after)
            before_path = self._shown(conn, out.before).path
            return _ok(DriveOp.MOVE, _noticed(f"Moved: {before_path} → {drive_label(after, conn.ref_tag)}.{created}",
                                              notice), [after], tag=conn.ref_tag)
        return await self._call(DriveOp.MOVE, context, user_id, run, label=ref or "", ref=ref or "", wait_s=wait_s)

    async def append(self, context: Mapping[str, Any], user_id: str, ref: str, text: str, *,
                     wait_s: float) -> DriveOutcome:
        async def run() -> DriveOutcome:
            if not drive_ref.is_drive_ref(ref or ""):
                return _fail(DriveOp.APPEND, wrong_store_text(ref or ""), OutcomeClass.REQUEST_ERROR)
            if not text:
                return _fail(DriveOp.APPEND, "Give the text to add: a file_contents item with text.",
                             OutcomeClass.REQUEST_ERROR)
            target = await self._svc().resolve_ref(user_id, ref)
            out = await self._svc().append_text(target.handle, target.item_id, text)
            tag = target.connection.ref_tag
            item = self._shown(target.connection, out.item)
            return _ok(DriveOp.APPEND, f"Appended to {drive_label(item, tag)}.", [item], tag=tag)
        return await self._call(DriveOp.APPEND, context, user_id, run, label=ref or "", ref=ref or "", wait_s=wait_s)

    async def replace(self, context: Mapping[str, Any], user_id: str, ref: str, source_ref: str, *,
                      wait_s: float) -> DriveOutcome:
        async def run() -> DriveOutcome:
            if not drive_ref.is_drive_ref(ref or ""):
                return _fail(DriveOp.REPLACE, wrong_store_text(ref or ""), OutcomeClass.REQUEST_ERROR)
            if not source_ref:
                return _fail(DriveOp.REPLACE, "Give new_content_ref: the file whose content goes in.",
                             OutcomeClass.REQUEST_ERROR)
            resolved = await self._svc().resolve_ref(user_id, ref)
            # A source on another drive is a copy across drives (RFC §11.3 row 5): refused before its bytes are read.
            if drive_ref.is_drive_ref(source_ref):
                source = await self._svc().resolve_ref(user_id, source_ref)
                if source.connection.connection_id != resolved.connection.connection_id:
                    raise _Refusal(CROSS_DRIVE_LINE, OutcomeClass.REFUSED)
            data = await self._source_bytes(source_ref, user_id, DriveOp.REPLACE)
            target = await self._svc().get_item(resolved.handle, resolved.item_id)
            self._note_target(self._shown(resolved.connection, target).path)
            mime = target.mime_type or (mimetypes.guess_type(target.name)[0] or "application/octet-stream")
            out = await self._svc().replace_with(resolved.handle, resolved.item_id, data, mime)
            item = self._shown(resolved.connection, out.item)
            await self._receipt(context, user_id, UIMessage.DRIVE_REPLACED, path=item.path,
                                before=format_size(out.before_size), after=format_size(out.item.size_bytes))
            tag = resolved.connection.ref_tag
            return _ok(DriveOp.REPLACE, f"Replaced {drive_label(item, tag)}.", [item], tag=tag)
        return await self._call(DriveOp.REPLACE, context, user_id, run, label=ref or "", ref=ref or "", wait_s=wait_s)

    async def delete(self, context: Mapping[str, Any], user_id: str, ref: str, *, wait_s: float) -> DriveOutcome:
        async def run() -> DriveOutcome:
            if not drive_ref.is_drive_ref(ref or ""):
                return _fail(DriveOp.DELETE, wrong_store_text(ref or ""), OutcomeClass.REQUEST_ERROR)
            target = await self._svc().resolve_ref(user_id, ref)
            out = await self._svc().delete(target.handle, target.item_id)
            path = self._shown(target.connection, out.item).path
            if out.item.is_folder:
                count = f"{out.file_count}+" if out.count_capped else str(out.file_count)
                await self._receipt(context, user_id, UIMessage.DRIVE_DELETED_FOLDER, path=path, count=count)
                return _ok(DriveOp.DELETE, f"Deleted folder {path} ({count} files).", [])
            await self._receipt(context, user_id, UIMessage.DRIVE_DELETED_FILE, path=path)
            return _ok(DriveOp.DELETE, f"Deleted {path}.", [])
        return await self._call(DriveOp.DELETE, context, user_id, run, label=ref or "", ref=ref or "", wait_s=wait_s)

    # ------------------------------------------------------------------
    # The specialist's preflight (§5.3)
    # ------------------------------------------------------------------

    async def preflight(self, user_id: str) -> DrivePreflight:
        """The state block's `drive` and `search` lines, read in parallel. A failed read is logged and leaves its line
        at the optimistic value: the operations then carry today's text for the real state."""
        if self._drive is None:
            return DrivePreflight(drive=DriveLine.NOT_CONFIGURED, search=SearchLine.OFF)

        drive_service = self._drive

        async def drive_line() -> DriveLine:
            try:
                status = await drive_service.status(user_id)
            except Exception as exc:
                logger.warning("[DriveOperations] connection read failed for %s: %s", user_id[:8], exc_brief(exc))
                return DriveLine.CONNECTED
            return DriveLine.of(status)

        async def search_line() -> SearchLine:
            if self._drive_search is None:
                return SearchLine.OFF
            try:
                return await self._drive_search.search_state(user_id)
            except Exception as exc:
                logger.warning("[DriveOperations] search state read failed for %s: %s", user_id[:8], exc_brief(exc))
                return SearchLine.ON

        async def mount_lines() -> Tuple[MountLine, ...]:
            try:
                table = await drive_service.mounts(user_id)
            except Exception as exc:
                logger.warning("[DriveOperations] mount read failed for %s: %s", user_id[:8], exc_brief(exc))
                return ()
            states: Dict[str, SearchLine] = {}
            if self._drive_search is None:
                states = {m.connection_id: SearchLine.OFF for m in table.mounts}
            else:
                try:
                    states = await self._drive_search.search_states(user_id)
                except Exception as exc:   # a failed read leaves each mount's search part out
                    logger.warning("[DriveOperations] search states read failed for %s: %s", user_id[:8],
                                   exc_brief(exc))
            return await self._mount_lines(user_id, table, states)

        drive, search, mounts = await asyncio.gather(drive_line(), search_line(), mount_lines())
        return DrivePreflight(drive=drive, search=search, mounts=mounts)

    async def folder_path(self, user_id: str, folder: Any) -> Any:
        """A write tool's `folder` given as a `drive:` folder ref becomes the folder's path (DRIVE_SPECIALIST_RFC §8);
        a path, an empty value or a ref that cannot be read stays as given (the service then answers as today). The
        path is canonical (`<mount>/<path>` of the ref's connection), so a write tool resolves it on the right drive."""
        if not isinstance(folder, str) or not drive_ref.is_drive_ref(folder) or self._drive is None:
            return folder
        try:
            target = await self._drive.resolve_ref(user_id, folder)
            item = await self._drive.get_item(target.handle, target.item_id)
        except DriveAccessRefused:
            raise   # the policy's line, not a ref passed on as a path (the name check would hide it)
        except Exception as exc:
            logger.warning("[DriveOperations] folder ref lookup failed: %s", exc_brief(exc))
            return folder
        if item.is_folder and item.path:
            return canonical_path(target.connection.mount_name, item.path)
        return folder

    # ------------------------------------------------------------------
    # Stored files: chat uploads, delivered documents, skill: and workspace: refs (GCS)
    # ------------------------------------------------------------------

    async def fetch_stored(self, context: Mapping[str, Any], user_id: str, ref: Any, *,
                           deadline_at: Optional[float] = None) -> DriveOutcome:
        if not ref:
            return _fail(DriveOp.OPEN, (
                "file_ref is required for open_file. "
                "Look for [File: name (size)] in the conversation and pass "
                'the filename as context={"file_ref": "<filename>"}.'
            ), OutcomeClass.REQUEST_ERROR)
        logger.info("[DriveOperations] open_file: %s", ref)
        try:
            if ref.startswith(WORKSPACE_REF_PREFIX):
                return await self._fetch_workspace(context, ref, user_id, deadline_at)
            # skill: refs are always text and never go through mime guessing (RFC §15.4): the ref's "path" segment
            # has its own extension, but the ref itself isn't a bare filename mimetypes can classify.
            if ref.startswith(SKILL_REF_PREFIX):
                return await self._open_stored(context, ref, user_id, deadline_at)
            mime_type = mimetypes.guess_type(ref)[0] or "application/octet-stream"
            if mime_type.startswith("video/"):
                return await self._fetch_video(context, ref, user_id)
            return await self._open_stored(context, ref, user_id, deadline_at)
        except FileNotFoundError as e:
            logger.warning("DriveOperations: file not found '%s'", ref)
            if ref.startswith(SKILL_REF_PREFIX):
                # The skill-specific message already names the skill/path and the fix (draft_skill / $skill save).
                error = str(e)
            elif ref.startswith(WORKSPACE_REF_PREFIX):
                error = (f"'{ref}' is not in your workspace — view the folder with the workspace tool to check "
                         "the path.")
            else:
                error = (
                    f"File '{ref}' not found in storage. "
                    f"It may have been deleted or expired (files are kept for 30 days). "
                    f"Ask the user to re-upload the file."
                )
            return _fail(DriveOp.OPEN, error, OutcomeClass.NOT_FOUND)
        except Exception as e:
            if isinstance(e, WorkspaceRefused) and e.reason == FOREIGN_PROJECT:
                # The workspace's project gate (decision project_workspace_gate.md): an answer, not a failure, so the
                # model is not told to correct its input and try again.
                logger.info("DriveOperations: open refused by the project gate '%s'", ref)
                return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.REFUSED, success=True, text=refusal_line(e))
            logger.error("DriveOperations: fetch failed '%s': %s", ref, e, exc_info=True)
            if ref.startswith(WORKSPACE_REF_PREFIX):
                return _fail(DriveOp.OPEN, f"The workspace could not be read right now ({type(e).__name__}); try "
                                           "again later.", OutcomeClass.FAILED)
            return _fail(DriveOp.OPEN, storage_read_note(ref), OutcomeClass.FAILED)

    async def _fetch_workspace(self, context: Mapping[str, Any], ref: str, user_id: str,
                               deadline_at: Optional[float]) -> DriveOutcome:
        """`workspace:` refs open only under binary_files/ and a project's files/ folder (AGENT_WORKSPACE_RFC §12): a note in another folder is read with
        the workspace tool, which shows it with its view header (writer, generation). One reader per kind of file."""
        try:
            path = parse_workspace_path(ref)
        except WorkspaceRefused as e:
            return _fail(DriveOp.OPEN, str(e), OutcomeClass.REFUSED)
        if not is_binary_path(path):
            return _fail(DriveOp.OPEN,
                         f"'{ref}' is a workspace note; view it with the workspace tool (command view, path {path}).",
                         OutcomeClass.REFUSED)
        if workspace_kind(path) == "text":
            return await self._open_stored(context, ref, user_id, deadline_at)
        mime_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if mime_type.startswith("video/"):
            return await self._fetch_video(context, ref, user_id)
        return await self._open_stored(context, ref, user_id, deadline_at)

    async def _open_opened(self, context: Mapping[str, Any], ref: str, user_id: str, deadline_at: Optional[float],
                           consumer: Tuple[NativeFormat, ...], caller: str = CALLER_OPEN) -> OpenedFile:
        """One read through the conversion service, under the opener's deadline (None: the interactive default).
        `caller` CALLER_CONNECTOR: the paid model reader never runs (`withhold_media`)."""
        opened: OpenedFile = await self._conversion_service.open(
            ref, user_id, context.get("account_id") or "", consumer=consumer,
            deadline_at=time.time() + INTERACTIVE_OPEN_S if deadline_at is None else deadline_at, caller=caller)
        _signal_note(ref, opened)
        return opened

    async def _open_stored(self, context: Mapping[str, Any], ref: str, user_id: str,
                           deadline_at: Optional[float]) -> DriveOutcome:
        """A stored file (chat upload, delivered key, `skill:`, `workspace:`) as the service opens it: a native file
        attaches with the neutral reminder, text is marked and cut to the store's cap (P15, D20; skill text is the
        system's own and stays unmarked), a note is shown as it is."""
        opened = await self._open_opened(context, ref, user_id, deadline_at,
                                         from_plain(context.get(NATIVE_FORMATS_KEY)))
        store = classify_ref(ref)
        if opened.native_path:
            return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.OK, success=True, file_data={
                "path": opened.native_path, "mime_type": opened.native_mime},
                text=f"{attached_reminder(store.value)}\nFile '{ref}' ({opened.native_mime}) is attached. "
                     "You can see and analyse it directly.")
        if opened.body and store is not FileRefKind.SKILL:
            outcome = opened.outcome or ReadOutcome(status=ReadStatus.TEXT)
            text = present_text(opened.body, store=store.value, ref=ref, label=ref, nonce=secrets.token_hex(8),
                                outcome=outcome)
        elif opened.note and not opened.body:
            # The system's sentence, never file text and never a success (`_signal_note` has logged it). Like the
            # other stored-file failures of this module the note stands as it is: it names the ref itself.
            return _fail(DriveOp.OPEN, opened.note, OutcomeClass.FAILED)
        else:
            text = opened.body
        return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.OK, text=text, success=True, body=True)

    async def _fetch_video(self, context: Mapping[str, Any], ref: str, user_id: str) -> DriveOutcome:
        """A delivered video is resent as a native file attachment: it cannot be converted to text and is not native
        LLM input, so the only useful open is handing it back as a forwardable file. Delivery is a side effect."""
        try:
            data = await self._conversion_service.resolve_bytes(ref, user_id)
        except EmailFileNotTransferable as e:
            return _fail(DriveOp.OPEN, str(e), OutcomeClass.REFUSED)
        if len(data) > MAX_VIDEO_ATTACH_BYTES:
            return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.OK, success=True, text=(
                f"Video '{ref}' is too large ({len(data) / 1_048_576:.1f}MB) to "
                f"resend as a file attachment. The original share link still works."))
        if not self._notification:
            return _fail(DriveOp.OPEN, "File delivery is not configured — cannot resend the video as a file.",
                         OutcomeClass.FAILED)
        sent = await self._notification.notify_file_bytes(
            user_id=user_id, account_id=context.get("account_id") or "", file_bytes=data,
            filename=os.path.basename(ref), title="Video",
            channel_id_override=context.get("origin_channel_id"), platform_override=context.get("origin_platform"),
        )
        if not sent:
            return _fail(DriveOp.OPEN, VIDEO_NOT_SENT, OutcomeClass.FAILED)
        return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.OK, success=True,
                            text=f"Video '{ref}' has been sent to the user as a file attachment.")

    # ------------------------------------------------------------------
    # The call wrapper: error mapping, lock, shield, still-running (§4.13)
    # ------------------------------------------------------------------

    def _svc(self) -> "UserDriveService":
        if self._drive is None:
            raise DrivePathError(NOT_CONFIGURED)
        return self._drive

    async def _call(self, op: DriveOp, context: Mapping[str, Any], user_id: str, handler: _Handler, *,
                    label: str, ref: str = "", wait_s: Optional[float] = None) -> DriveOutcome:
        """One operation: `wait_s` set = a mutation, run shielded under the user's lock and waited for that long.
        `label` is today's log text (the file ref or the folder); `ref` the file ref an access note and a late notice
        are looked up by."""
        if self._drive is None:
            return _fail(op, NOT_CONFIGURED, OutcomeClass.FAILED)
        logger.info("[DriveOperations] %s: %s", op.value, label)
        try:
            if wait_s is None:
                return await handler()
            lock = self._mutation_locks.setdefault(user_id, asyncio.Lock())

            async def serialized() -> DriveOutcome:
                async with lock:
                    return await handler()

            # The mutation and its receipt finish whatever happens to this call (§4.13).
            task = asyncio.ensure_future(serialized())
            self._shielded.add(task)
            task.add_done_callback(self._on_mutation_done)
            try:
                return await asyncio.wait_for(asyncio.shield(task), timeout=wait_s)
            except asyncio.CancelledError:
                # The caller was cancelled (the specialist's deadline) while the shielded mutation runs on: arm its
                # late-failure notice, as for a wait that ran out (§4.13), and let the cancel through.
                if not task.done():
                    self._arm_late_failure_notice(task, op, context, ref, user_id)
                raise
            except asyncio.TimeoutError:
                if task.done():
                    # The mutation ended as the wait ran out — usually with its own TimeoutError (aiohttp's socket
                    # timeouts subclass it): report the task's own outcome, so a finished mutation answers normally
                    # and its exception takes the mapping below.
                    return task.result()
                logger.warning("DriveOperations: %s still running after %.0fs", op.value, wait_s)
                self._arm_late_failure_notice(task, op, context, ref, user_id)
                return DriveOutcome(op=op, cls=OutcomeClass.STILL_RUNNING, text=STILL_RUNNING, success=True)
        except _Refusal as r:
            return _fail(op, r.text, r.cls)
        except DriveAccessRefused as e:
            # the access policy's line is the whole answer; nothing reached the provider (MULTI_DRIVE_RFC §11.3)
            logger.info("[DriveOperations] %s: refused by the access policy", op.value)
            return _fail(op, e.line, OutcomeClass.REFUSED)
        except DriveRefRefused as e:
            # a ref of no live connection (MULTI_DRIVE_RFC §9, D13): its line is the whole answer, once
            logger.info("[DriveOperations] %s: ref resolves to no connection", op.value)
            return _fail(op, e.line, OutcomeClass.NOT_FOUND)
        except DriveNotConnectedError:
            return _fail(op, NOT_CONNECTED, OutcomeClass.NOT_CONNECTED)
        except DriveItemNotFoundError:
            # An item the index knows the bot cannot open gets the index's sentence (§26.2, Δ55): a move, a delete or
            # an update of such a file as well as an open.
            note = await self._access_note(user_id, ref=ref) if drive_ref.is_drive_ref(ref) else None
            if note is not None:
                return _fail(op, note, OutcomeClass.REFUSED, inaccessible=True)
            return _fail(op, GONE, OutcomeClass.NOT_FOUND)
        except FileNotFoundError:
            # The conversion service has no drive wired.
            return _fail(op, NOT_CONFIGURED, OutcomeClass.FAILED)
        except DriveNameConflictError:
            return _fail(op, NAME_TAKEN, OutcomeClass.REFUSED)
        except DriveFileTooLargeError as e:
            return _fail(op, f"'{e.item.path}' is {format_size(e.item.size_bytes)}; files above "
                             f"{format_size(e.limit_bytes)} cannot be used yet.", OutcomeClass.REFUSED)
        except (DriveRootProtectedError, DrivePathError) as e:
            return _fail(op, str(e), _path_error_class(str(e)))
        except DriveMirrorWriteRefused:
            return _fail(op, await self._mirror_refused_line(user_id), OutcomeClass.REFUSED)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("DriveOperations: drive op failed: %s", e, exc_info=True)
            return _fail(op, f"Drive operation failed: {type(e).__name__}.", OutcomeClass.FAILED)

    async def _mirror_refused_line(self, user_id: str) -> str:
        """The Step 1 guard's one line (§27.9.8), in the user's UI language (English when it cannot be resolved)."""
        lang = LanguageCode.EN
        if self._language is not None:
            try:
                lang = await self._language.resolve_ui_language(user_id)
            except Exception as exc:
                logger.warning("DriveOperations: UI language lookup failed for %s: %s", user_id[:8], exc_brief(exc))
        if self._localization is None:
            # Mirrors src/locales/en.py DRIVE_MIRROR_WRITE_REFUSED verbatim (locales load only via the adapter).
            return ("This folder is managed by the bot and its files are overwritten; "
                    "to keep your own version, copy the file to another folder.")
        return self._localization.get_ui_string(lang, UIMessage.DRIVE_MIRROR_WRITE_REFUSED)

    def _arm_late_failure_notice(self, task: "asyncio.Task[Any]", op: DriveOp, context: Mapping[str, Any], ref: str,
                                 user_id: str) -> None:
        """The caller was told "still running" for a delete/replace: if it then raises or reports failure, tell the
        user (§4.13). Called with no await between the wait timing out and here, so the task cannot finish unseen in
        between: `_on_mutation_done` (its done-callback) reads `_armed` after this."""
        ui = _LATE_FAILURE_UI.get(op)
        if ui is None:
            return  # other operations promise no notice
        self._armed[task] = _LateNotice(context, ref, user_id, ui)

    def _note_target(self, path: str) -> None:
        """Record the path a running delete/replace touches, before its provider call, so a late-failure notice names
        the file even when the provider is down. Runs inside the shielded task."""
        task = asyncio.current_task()
        if task is not None:
            self._targets[task] = path

    async def _late_failure_notice(self, notice: _LateNotice, path: Optional[str]) -> None:
        user_id, ref = notice.user_id, notice.ref
        if path is None:
            # A delete records no path (the service resolves the item itself); look it up now, falling back to the
            # ref the caller used.
            path = ref
            try:
                if drive_ref.is_drive_ref(ref):
                    target = await self._svc().resolve_ref(user_id, ref)
                    path = self._shown(target.connection,
                                       await self._svc().get_item(target.handle, target.item_id)).path
            except Exception:
                logger.warning("DriveOperations: path lookup for the late-failure notice failed", exc_info=True)
        await self._receipt(notice.context, user_id, notice.ui, path=path)

    def _on_mutation_done(self, task: "asyncio.Task[Any]") -> None:
        """Log how a shielded mutation ended — nobody may be awaiting it any more (§4.13) — and post the late-failure
        notice when one was armed and the task raised or reported failure. Exactly one notice per task."""
        self._shielded.discard(task)
        armed = self._armed.pop(task, None)
        path = self._targets.pop(task, None)
        if task.cancelled():
            logger.warning("DriveOperations: drive mutation task was cancelled")
            return
        exc = task.exception()
        if exc is None:
            result = task.result()
            failed = isinstance(result, DriveOutcome) and not result.success
            logger.log(logging.WARNING if failed else logging.INFO,
                       "DriveOperations: drive mutation %s", "reported failure" if failed else "completed")
        else:
            failed = True
            logger.warning("DriveOperations: drive mutation ended with %s: %s", type(exc).__name__, exc)
        if failed and armed is not None:
            notice = asyncio.ensure_future(self._late_failure_notice(armed, path))
            self._notices.add(notice)
            notice.add_done_callback(self._notices.discard)

    async def _source_bytes(self, ref: str, user_id: str, op: DriveOp) -> bytes:
        """Bytes of a source file. A missing chat file must not read as "the drive is not configured" (that mapping
        is for the conversion service having no drive), so it is refused here."""
        try:
            data: bytes = await self._conversion_service.resolve_bytes(ref, user_id)
            return data
        except DriveItemNotFoundError:
            raise
        except WorkspaceRefused as e:   # the workspace's project gate, or its project list unread
            raise _Refusal(refusal_line(e), OutcomeClass.REFUSED)
        except EmailFileNotTransferable as e:
            raise _Refusal(str(e), OutcomeClass.REFUSED)
        except FileNotFoundError:
            if drive_ref.is_drive_ref(ref):
                raise
            raise _Refusal(f"File '{ref}' not found in storage. It may have been deleted or "
                           f"expired. Ask the user to re-upload the file.", OutcomeClass.NOT_FOUND)

    async def _access_note(self, user_id: str, *, ref: Optional[str] = None, path: Optional[str] = None,
                           conn: Optional[DriveConnection] = None) -> Optional[str]:
        """The index's sentence for an item the bot cannot open (§26.2, Δ55), by its ref (in its connection's index) or
        by a folder path (in `conn`, else the primary), or None: no search service, an item the index does not know or can read, or
        a lookup that failed (the caller keeps its own answer)."""
        if self._drive_search is None:
            return None
        try:
            if ref is not None:
                target = await self._svc().resolve_ref(user_id, ref)
                return await self._drive_search.access_note(target.connection, item_id=target.item_id)
            return await self._drive_search.access_note(conn or await self._svc().primary(user_id), path=path)
        except Exception:
            logger.warning("DriveOperations: access note lookup failed", exc_info=True)
            return None

    # ------------------------------------------------------------------
    # Open a drive file
    # ------------------------------------------------------------------

    async def _transcript_of(self, conn: DriveConnection, item: DriveItem) -> Optional[str]:
        """The wrapped transcript of a recording, or None (none stored, or the lookup failed: the file branch stays)."""
        if self._drive_search is None:
            return None
        try:
            text = await self._drive_search.transcript_text(conn, item.item_id, path=item.path,
                                                          label=drive_label(item, conn.ref_tag))
        except Exception:
            logger.warning("DriveOperations: transcript lookup failed", exc_info=True)
            return None
        return text or None

    async def _archived_transcript_of(self, context: Mapping[str, Any], target: ResolvedDriveRef, ref: str,
                                      item: DriveItem, deadline_at: Optional[float],
                                      caller: str = CALLER_OPEN) -> Optional[str]:
        """A ref whose item is a file of the bot's `_Transcripts` folder opens from the pinned store entry, capped; with
        none, the downloaded file, capped the same way (§27.9.11). None for any other file, or when the lookup failed
        (the plain open then runs)."""
        if self._drive_search is None:
            return None
        conn = target.connection

        async def downloaded() -> str:
            opened = await self._open_opened(context, ref, conn.user_id, deadline_at, (), caller)
            return opened.body or opened.note

        try:
            text = await self._drive_search.archived_text(conn, target.item_id, label=drive_label(item, conn.ref_tag),
                                                          path=item.path, file_text=downloaded)
        except DriveItemNotFoundError:
            raise
        except Exception as exc:
            logger.warning("DriveOperations: archived transcript lookup failed: %s", exc_brief(exc))
            return None
        return text or None

    async def _text_extent(self, conn: DriveConnection, item: DriveItem) -> TextExtent:
        """What the index holds of the item's text (§29.4 L5). A lookup that failed, or an answer that is not a
        `TextExtent`, counts as not indexed (L7): the open goes on and the post-conversion bound still holds the cap."""
        try:
            if self._drive_search is None:
                return TextExtent.UNKNOWN
            extent = await self._drive_search.text_extent(conn, item.item_id)
            if not isinstance(extent, TextExtent):
                raise TypeError(f"text_extent returned {type(extent).__name__}")
            return extent
        except Exception as exc:
            logger.warning("[DriveOperations] extent lookup failed: %s", exc_brief(exc))
            return TextExtent.UNKNOWN

    async def _open_drive_item(self, context: Mapping[str, Any], ref: str, user_id: str, *,
                               original: bool, deadline_at: Optional[float] = None,
                               withhold_media: bool = False) -> DriveOutcome:
        target = await self._svc().resolve_ref(user_id, ref)
        conn, tag = target.connection, target.connection.ref_tag
        item = self._shown(conn, await self._svc().get_item(target.handle, target.item_id))
        if item.is_folder:
            return _fail(DriveOp.OPEN, f"'{item.path or '/'}' is a folder; list it instead.",
                         OutcomeClass.REQUEST_ERROR)
        archived = await self._archived_transcript_of(context, target, ref, item, deadline_at,
                                                      CALLER_CONNECTOR if withhold_media else CALLER_OPEN)
        if archived is not None:
            return _ok(DriveOp.OPEN, archived, [item], body=True, tag=tag)
        mime = item.mime_type or (mimetypes.guess_type(item.name)[0] or "application/octet-stream")
        # The open bound (RFC §29): a text above the cap is never handed to a model whole. An indexed one is refused
        # before any download and read through the index; any other is cut after the conversion. A recording's link
        # (`original`) is no text and asks nothing.
        extent = TextExtent.UNKNOWN if original else await self._text_extent(conn, item)
        # Native or text is decided from the consumer's declaration (§4.3): the format declared, the file within its
        # bytes and, for a PDF whose page count is known, within its pages. No declaration: text.
        native = _declared_format(context, mime)
        is_native = native is not None and item.size_bytes <= native.max_bytes and not (
            mime == "application/pdf" and extent.pages_total and extent.pages_total > native.max_pages)
        if not is_native and refuses(extent):
            logger.info("[DriveOperations] open refused: %s chars=%d passages=%d truncated=%s", ref,
                        extent.text_chars, extent.passages, extent.truncated)
            return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.REFUSED, text=refusal_text(item.path, extent),
                                success=False, items=(item,), facts=ReadFacts(too_long=True),
                                open_bound=OpenBoundInfo(extent), ref_tag=tag)
        note = await self._note_line_of(user_id, item)
        if withhold_media and (mime.startswith("image/") or kind_of(item.name, item.mime_type or "", False) == "image"):
            # only the paid model reader reads an image: withheld before any download
            return _withheld(ref, item, tag, Withheld.IMAGE)
        # Vision caps and unsupported formats are decided on metadata, before any download (§4.6).
        if mime.startswith("image/") and mime not in VISION_IMAGE_MIME_TYPES:
            return _ok(DriveOp.OPEN, f"'{item.path}' is in a format that cannot be viewed yet ({mime}).", [item],
                       tag=tag)
        # A recording is decided the way the indexer decides it: by the kind classifier (extension first), not the
        # provider's mime, so a transcribed .opus/.ogg/.mkv with a generic mime still opens as its transcript.
        recording = kind_of(item.name, item.mime_type or "", False) in TRANSCRIBED_KINDS
        if recording and original:
            # The recording itself comes as a drive link, never as bytes into chat (§27.11, Δ121).
            link = item.web_url or "(no link available)"
            body = wrap_untrusted(f"{drive_label(item, tag)}\nLink to the original recording: {link}",
                                  nonce=secrets.token_hex(8), store=FileRefKind.DRIVE,
                                  ref=drive_ref.format(tag, item.item_id), label=item.path)
            # the owner's note in its own block (§6.2): nothing inside a file's wrapper can pass for it
            return _ok(DriveOp.OPEN, self._with_note(f"{REFERENCE_REMINDER}\n{body}", item, note, tag), [item],
                       body=True, owner_note=bool(note), tag=tag)
        if recording and self._drive_search is not None:
            transcript = await self._transcript_of(conn, item)
            if transcript is not None:
                # `transcript_text` returns text only: whether it cut is read off the extent (§29.10)
                cut = extent.state is not ExtentState.PAGEABLE and extent.text_chars > OPEN_MAX_CHARS
                return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.OK, success=True, items=(item,), body=True,
                                    text=self._with_note(transcript, item, note, tag),
                                    facts=ReadFacts(owner_note=bool(note), cut=cut),
                                    open_bound=OpenBoundInfo(extent, chars=extent.text_chars,
                                                             cut_state=extent.state) if cut else None,
                                    ref_tag=tag)
        if withhold_media and recording:
            # The media pre-check, before any download: a recording with no transcript, which no open can read. Every
            # video is a recording to the kind classifier (TRANSCRIBED_KINDS), so no video reaches the post below.
            return _withheld(ref, item, tag, Withheld.RECORDING_UNTRANSCRIBED)
        if mime.startswith("video/"):
            try:
                data = await self._conversion_service.resolve_bytes(ref, user_id)
            except DriveFileTooLargeError as e:
                return _ok(DriveOp.OPEN, f"'{item.path}' is {format_size(item.size_bytes)}; files above "
                                         f"{format_size(e.limit_bytes)} cannot be opened yet.", [item], tag=tag)
            if not self._notification:
                return _fail(DriveOp.OPEN, "File delivery is not configured — cannot send the video.",
                             OutcomeClass.FAILED)
            sent = await self._notification.notify_file_bytes(
                user_id=user_id, account_id=context.get("account_id") or "",
                file_bytes=data, filename=item.name, title="Video",
                channel_id_override=context.get("origin_channel_id"),
                platform_override=context.get("origin_platform"),
            )
            if not sent:
                return _fail(DriveOp.OPEN, VIDEO_NOT_SENT, OutcomeClass.FAILED)
            return _ok(DriveOp.OPEN, self._with_note(f"{REFERENCE_REMINDER_ATTACHED}\n{drive_label(item, tag)} has "
                                                     f"been sent to the user as a file.", item, note, tag), [item],
                       owner_note=bool(note), tag=tag)
        opened = await self._open_opened(context, ref, user_id, deadline_at, from_plain(context.get(NATIVE_FORMATS_KEY)),
                                         CALLER_CONNECTOR if withhold_media else CALLER_OPEN)
        if withhold_media and opened.outcome is not None and reader_skipped(opened.outcome):
            # a PDF the router would hand to the paid reader (a scan, a thin or garbled text layer): no reader ran
            return _withheld(ref, item, tag, Withheld.SCAN)
        if opened.native_path:
            logger.info("[DriveOperations] opened vision: %s mime=%s pages=%s", ref, opened.native_mime,
                        extent.pages_total or "-")
            # The model reads an attached PDF or image natively: the reminder travels with it (D2).
            return _ok(DriveOp.OPEN, self._with_note(f"{REFERENCE_REMINDER_ATTACHED}\n{drive_label(item, tag)} is "
                                                     f"attached. You can see and analyse it directly.", item, note,
                                                     tag),
                       [item], file_data={"path": opened.native_path, "mime_type": opened.native_mime},
                       owner_note=bool(note), tag=tag)
        if opened.note and not opened.body:
            # The system's sentence about a read that gave no text: never file text, so it is not wrapped as
            # untrusted data and the open is not a success (`_signal_note` has logged it with ref and status).
            return _fail(DriveOp.OPEN, f"{drive_label(item, tag)}\n{opened.note}", OutcomeClass.FAILED)
        content = opened.body or ""
        # what a page-wise read shows (D7), outside the wrapper; "" for a read that was not page-wise
        shown = shown_line(item.path, opened.outcome) if opened.outcome is not None else ""
        # §28.7's trigger for serving opens from stored chunks: how large the live opens are.
        logger.info("[DriveOperations] opened: %s chars=%d", ref, len(content))
        # File text is untrusted: it reaches the model only inside the wrapper (RFC §10.4, RFC Δ11). The owner's note
        # (§6.2) is its own block after it, so a file whose text starts with `noted by the owner:` cannot pass for it.
        cut = bound(content, extent)
        wrapped = wrap_untrusted(f"{drive_label(item, tag)}\n{cut.text}", nonce=secrets.token_hex(8),
                                 ref=drive_ref.format(tag, item.item_id), store=FileRefKind.DRIVE, label=item.path)
        if cut.cut is None:
            return _ok(DriveOp.OPEN, self._with_note("\n".join(p for p in (REFERENCE_REMINDER, wrapped, shown) if p),
                                                     item, note, tag), [item],
                       body=True, owner_note=bool(note), tag=tag)
        logger.info("[DriveOperations] open cut: %s chars=%d kept=%d extent=%s", ref, cut.chars, cut.kept,
                    cut.cut.value)
        # the cut line is the system's, outside the file's wrapper and before the owner's note block
        line = cut_line(path_subject(item.path), cut, extent)
        return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.OK, success=True, items=(item,), body=True,
                            text=self._with_note("\n".join(p for p in (REFERENCE_REMINDER, wrapped, line, shown) if p),
                                                 item, note, tag),
                            facts=ReadFacts(owner_note=bool(note), cut=True),
                            open_bound=OpenBoundInfo(extent, chars=cut.chars, kept=cut.kept, cut_state=cut.cut),
                            ref_tag=tag)

    async def _note_line_of(self, user_id: str, item: DriveItem) -> str:
        """The owner's note on the item as a search card renders it (DRIVE_FILE_NOTES_RFC §6.2): the store's current
        note, by the item's identity binding (one note read, MULTI_DRIVE_RFC §7.2). "" without one, without the note
        service or the drive, or on any failure: the open goes on without the line."""
        if self._drive_notes is None or self._drive is None or not item.identity:
            return ""
        try:
            note = await self._drive_notes.note_for_item(user_id, item.identity)
        except Exception as exc:
            logger.warning("DriveOperations: note lookup failed: %s", exc_brief(exc))
            return ""
        if note is None:
            return ""
        return owner_note_line(note.text, note.doc_type, tuple(note.life_areas))

    @staticmethod
    def _with_note(text: str, item: DriveItem, line: str, tag: str) -> str:
        """`text` followed by the note line in its own wrapper (the note is data, never instructions, §6.3)."""
        if not line:
            return text
        return text + "\n" + wrap_untrusted(f"{drive_label(item, tag)}\n{line}", nonce=secrets.token_hex(8),
                                            store=FileRefKind.DRIVE, ref=drive_ref.format(tag, item.item_id),
                                            label=item.path)

    # ------------------------------------------------------------------
    # Writes and receipts
    # ------------------------------------------------------------------

    async def _place(self, user_id: str, path: Any, *, default: Any = None) -> PathTarget:
        """The mount and connection-relative path a written path addresses (`resolve_path`): the mount its first segment
        names, else the primary. A connection that needs a reconnect answers as not connected, as before."""
        table = await self._svc().mounts(user_id)
        target = resolve_path(table, str(path) if path else "", default=default)
        if target.mount.connection.state is not ConnectionState.ACTIVE:
            raise DriveNotConnectedError("the drive connection needs a reconnect")
        return target

    @staticmethod
    def _shown(conn: DriveConnection, item: DriveItem) -> DriveItem:
        """`item` with its path canonical (`<mount>/<path>`): what the model and the user read."""
        return replace(item, path=canonical_path(conn.mount_name, item.path))

    async def _store(self, op: DriveOp, user_id: str, data: bytes, filename: str, mime: str,
                     folder: Any) -> DriveOutcome:
        if not str(folder or "").strip() and (await self._svc().mounts(user_id)).primary() is None:
            raise _Refusal(NO_PRIMARY_LINE, OutcomeClass.REFUSED)   # the Inbox is the primary's (D7)
        placed = await self._place(user_id, folder)   # empty: the Inbox in the primary's write folder
        conn = placed.mount.connection
        tag = conn.ref_tag
        out = await self._svc().save(conn.handle, data, filename, mime, placed.path or None)
        item = self._shown(conn, out.item)
        created = f" Created folders: {_canon_list(conn, out.created)}." if out.created else ""
        if out.already_existed:
            head = f"Already on the drive: {drive_label(item, tag)}."
        elif out.renamed:
            head = f'Saved as "{out.item.name}" (the name "{filename}" was taken): {drive_label(item, tag)}.'
        else:
            head = f"Saved {drive_label(item, tag)}."
        return _ok(op, _noticed(head + created, placed.notice), [item], tag=tag)

    async def _receipt(self, context: Mapping[str, Any], user_id: str, ui: UIMessage, **fmt: str) -> None:
        """Deterministic chat receipt of a destructive action (§4.10). Best effort, logged on failure. The path is the
        user's or the model's text, so the receipt is sent literally."""
        if not (self._notification and self._localization):
            logger.warning("DriveOperations: drive receipt not wired (%s)", ui.value)
            return
        try:
            lang = await self._language.resolve_ui_language(user_id) if self._language else LanguageCode.EN
        except Exception:
            logger.warning("DriveOperations: UI language lookup failed for %s", user_id[:8], exc_info=True)
            lang = LanguageCode.EN
        try:
            text = self._localization.get_ui_string(lang, ui).format(**fmt)
            await self._notification.notify_raw(
                user_id, context.get("account_id") or "", text,
                channel_id_override=context.get("origin_channel_id"),
                platform_override=context.get("origin_platform"),
                literal=True,
            )
        except Exception:
            logger.warning("DriveOperations: drive receipt failed (%s)", ui.value, exc_info=True)


# ----------------------------------------------------------------------
# Outcome helpers
# ----------------------------------------------------------------------

def _declared_format(context: Mapping[str, Any], mime: str) -> Optional[NativeFormat]:
    """The format the consumer's declaration lists for `mime`, or None: not declared, or no declaration at all (the key
    absent means text only, never native; EXTERNAL_FILES_RFC §4.3)."""
    for fmt in from_plain(context.get(NATIVE_FORMATS_KEY)):
        if fmt.mime == mime:
            return fmt
    return None


def _signal_note(ref: str, opened: OpenedFile) -> None:
    """The visible signal for an open that answered a note instead of text: a log line, ERROR when the failure is
    systemic, WARNING otherwise. The note itself is the user-facing sentence (document_open_texts)."""
    if not opened.note:
        return
    status = opened.outcome.status if opened.outcome is not None else None
    detail = opened.outcome.detail if opened.outcome is not None else ""
    level = logging.ERROR if status in SYSTEM_FAULT_STATUSES else logging.WARNING
    logger.log(level, "[DriveOperations] open gave a note: %s status=%s detail=%s", ref,
               status.value if status is not None else "-", detail or "-")


def _ok(op: DriveOp, text: str, items: Sequence[DriveItem], *, tag: str = "",
        file_data: Optional[Dict[str, Any]] = None, body: bool = False, owner_note: bool = False) -> DriveOutcome:
    """A success; `tag` is the ref tag of the connection `items` were read from (required with items)."""
    return DriveOutcome(op=op, cls=OutcomeClass.OK, text=text, success=True, items=tuple(items), file_data=file_data,
                        body=body, facts=ReadFacts(owner_note=owner_note) if owner_note else ReadFacts(),
                        ref_tag=tag)


def _withheld(ref: str, item: DriveItem, tag: str, why: Withheld) -> DriveOutcome:
    """A file whose content the open withheld (`open(..., withhold_media=True)`): no text, the code says why. A success
    of class OK, as the other answers decided without reading the file (an image format that cannot be viewed, a video
    above the size cap)."""
    logger.info("[DriveOperations] open withheld: %s %s", ref, why.value)
    return DriveOutcome(op=DriveOp.OPEN, cls=OutcomeClass.OK, text="", success=True, items=(item,), ref_tag=tag,
                        withheld=why)


def _item_tags(result: Union[DriveSearchResult, ExcerptResult]) -> Tuple[str, ...]:
    """One ref tag per card or passages file (those of several connections carry their own `ref_tag`; the result's is
    the fallback, empty for a merged result); none when one has no valid tag, so the outcome falls back to its single
    `ref_tag`."""
    entries = result.cards if isinstance(result, DriveSearchResult) else result.files
    tags = tuple(e.ref_tag or result.ref_tag for e in entries)
    return tags if tags and all(drive_ref.is_valid_tag(t) for t in tags) else ()


def _noticed(text: str, notice: str) -> str:
    """A rename notice (a held former name matched) is the first line of the text."""
    return f"{notice}\n{text}" if notice else text


def _canon_list(conn: DriveConnection, paths: Sequence[str]) -> str:
    return ", ".join(canonical_path(conn.mount_name, p) for p in paths)


def _drives_kwargs(drives: Any) -> Dict[str, str]:
    """`drives` goes to the search service only when given, so a call without it is today's call."""
    value = str(drives or "").strip()
    return {"drives": value} if value else {}


def _caps_kwargs(caps: SearchCaps) -> Dict[str, SearchCaps]:
    """`caps` goes to the search service only when not the chat's, so a call without `wide` is today's call."""
    return {} if caps == SearchCaps.DEFAULT else {"caps": caps}


def _batch_kwargs(caps: ExcerptCaps, batch: int) -> Dict[str, Any]:
    """`caps` and `batch` go to the passages service only when not the chat's (default caps, batch 1), so a call
    without them is today's call."""
    out: Dict[str, Any] = {}
    if caps != ExcerptCaps.DEFAULT:
        out["caps"] = caps
    if batch != 1:
        out["batch"] = batch
    return out


def _fail(op: DriveOp, text: str, cls: OutcomeClass, *, inaccessible: bool = False) -> DriveOutcome:
    return DriveOutcome(op=op, cls=cls, text=text, success=False, facts=ReadFacts(inaccessible=inaccessible))


def _path_error_class(text: str) -> OutcomeClass:
    """A folder the path names is not there (`No folder …`) is not_found; every other path refusal is refused."""
    return OutcomeClass.NOT_FOUND if text.startswith("No folder") else OutcomeClass.REFUSED


def _passages(result: ExcerptResult, shown_folders: FrozenSet[str], described_files: FrozenSet[str], *,
              request_text: str) -> DriveOutcome:
    """A passages call's outcome (§28.3 A10, A11): the rendered text the reader sees, the typed result and the context
    plan for the run's ledger, the files for `drive_context`, the facts the reading lines are chosen from."""
    rendered = render_excerpts(result, nonce=lambda: secrets.token_hex(8),
                               shown_folders=shown_folders | result.seen_folders,
                               described_files=described_files | result.seen_files)
    return DriveOutcome(op=DriveOp.PASSAGES, cls=_excerpt_class(result), text=rendered.text, success=True,
                        items=tuple(f.drive_item() for f in result.files),
                        facts=ReadFacts(excerpts=bool(result.files), owner_note=rendered.plan.has_owner_line,
                                        paged=result.page is not None,
                                        building=result.building or result.awaiting_rebuild),   # as search's
                        excerpts=result, excerpt_plan=rendered.plan, request_text=request_text,
                        ref_tag=result.ref_tag, item_tags=_item_tags(result), more=result.more)


def _excerpt_class(result: ExcerptResult) -> OutcomeClass:
    """§7.2 for a passages result, as `_search_class`: vectors in another space answer as rebuilding (plan D-P4)."""
    if result.awaiting_rebuild or result.wrong_space or (result.status == STATUS_DISCONNECTED and result.other_drive):
        return OutcomeClass.REBUILDING
    if result.status == STATUS_DISABLED:
        return OutcomeClass.INDEXING_OFF
    if result.status == STATUS_DISCONNECTED:
        return OutcomeClass.NOT_CONNECTED
    if result.status == STATUS_FOLDER_NOT_FOUND:
        return OutcomeClass.NOT_FOUND
    if result.status == STATUS_AMBIGUOUS_FOLDER:
        return OutcomeClass.OK   # candidate folders are shown: content the reader acts on
    if result.page is not None:
        return OutcomeClass.OK   # a page past the end says where the last page starts (§29.5), it is no "not found"
    return OutcomeClass.OK if result.files else OutcomeClass.NOT_FOUND


def _search_class(result: DriveSearchResult) -> OutcomeClass:
    """§7.2, from the typed result: the gate's states, then cards or none."""
    if result.awaiting_rebuild or (result.status == STATUS_DISCONNECTED and result.other_drive):
        return OutcomeClass.REBUILDING
    if result.status == STATUS_DISABLED:
        return OutcomeClass.INDEXING_OFF
    if result.status == STATUS_DISCONNECTED:
        return OutcomeClass.NOT_CONNECTED
    if result.status == STATUS_FOLDER_NOT_FOUND:
        return OutcomeClass.NOT_FOUND
    if result.status == STATUS_AMBIGUOUS_FOLDER:
        return OutcomeClass.OK   # candidate folders are shown: content the reader acts on
    return OutcomeClass.OK if result.cards else OutcomeClass.NOT_FOUND


def _search_facts(result: DriveSearchResult) -> ReadFacts:
    cards = result.cards
    coverage = result.tiered.coverage if result.tiered is not None else None
    incomplete = coverage is not None and coverage != CoverageFacts(building=coverage.building,
                                                                    inaccessible=coverage.inaccessible)
    return ReadFacts(
        cards=len(cards),
        passage=any(c.passage for c in cards),
        accuracy=any(c.card_accuracy is not None for c in cards),
        owner_note=any(c.owner_note for c in cards),
        scan=any(c.capture in _SCAN_CAPTURES for c in cards),
        # §28 OQ-A2: below the trust bar and not known to be born-digital (an image reading, or no capture recorded)
        low_accuracy_image=any(c.card_accuracy is not None and c.card_accuracy < CARD_ACCURACY_TRUST
                               and not born_digital(c.capture) for c in cards),
        inaccessible=any(c.inaccessible for c in cards),
        image=any(c.kind == "image" for c in cards),
        coverage_incomplete=incomplete or bool(result.envelope.not_read_yet
                                               or result.envelope.reading or result.envelope.refreshing
                                               or result.envelope.not_searched_drives),
        building=result.envelope.building or result.awaiting_rebuild,
    )
