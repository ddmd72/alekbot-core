"""
FileConversionService — centralized file upload and conversion.

Orchestrates:
  1. Upload to GCS via FileStoragePort (with Finder-style dedup)
  2. Reference-only MessagePart creation (no file content in history)
  3. On-demand content resolution (download + convert) for agents

All handlers (ConversationHandler, WorkerHandler, etc.) call this service
instead of using file_conversion utilities directly.

A `drive:<tag>:<item_id>` ref is resolved to its connection's handle through the injected
DriveConnectionService before any drive call (MULTI_DRIVE_RFC §9); a ref that resolves to no live
connection raises DriveRefRefused with the code-built line (D13).

Access policy (MULTI_DRIVE_RFC §11.3, slice 2b): a drive ref is model-supplied, so its item is read through ONE helper,
`_drive_item`, that runs the READ check of the injected `access` (UserDriveService) after the metadata read and before
any download or any text that prints the item's path. `access` is required: a service without it would skip the check.

An `email:<message id>/<part id>` ref opens through `open_email` (EXTERNAL_FILES_RFC §4.7): the mailbox is reached
through the injected EmailSearchService (a TYPE_CHECKING import, REQ-ARCH-22); without it, email opening is not
configured.

Bytes for an action (U4b, §4.2 "Resolver callers"): `resolve_file(ref, user_id, action=…)` hands over any ref kind's
bytes, name and mime under `action_cap()`, an `email:` ref through one part listing and one `get_part`. `resolve_bytes`
keeps refusing `email:` (its callers edit or copy bytes, not save or send). `active_kind_of` is D13's check for an
email attachment: header bytes compared here, the ZIP macro facts read by the sandbox (`ContainerFactsPort`, owner
decision O2), given at construction with the document service; it fails closed.

The project gate on `workspace:` refs (decision `project_workspace_gate.md`): every read of a workspace ref, whoever
asks for it, goes through `_read_workspace`, which applies the rule of `parse_workspace_path` for the run's project
(`run_project.current_run_project()`, set once per execution; None, a run of no project, reads every folder). The
owner's project list (`project_slugs`, given by composition) is read only for a path in another project's subfolder; a
failed read refuses. The gate's refusal (`WorkspaceRefused`, reason `FOREIGN_PROJECT`) propagates from `open`,
`resolve_file` and `resolve_bytes` for the caller to answer (`workspace.refusal_line`); `prefetch` answers it as its
note.
"""
import mimetypes
import os
import secrets
import tempfile
import unicodedata
import uuid
from typing import TYPE_CHECKING, Awaitable, Callable, Collection, List, NamedTuple, Optional, Tuple

import aiofiles

from ..domain import drive_ref
from ..domain.active_kind import ACTIVE_HEAD_BYTES, active_kind, needs_container_check
from ..domain.container_facts import ContainerFacts
from ..domain.drive_access_op import AccessOp
from ..domain.drive_extraction import ParserUnavailable
from ..domain.drive_handle import DriveHandle
from ..domain.file_ref import FileRefKind, classify_ref
from ..domain.document_kind import export_file_name, mime_decides_kind, mime_kind
from ..domain.document_limits import action_cap
from ..domain.document_open import ACTIONS, EmailOpening, OpenedFile, Prefetched, ResolvedFile
from ..domain.document_open_texts import (
    action_too_large_note, folder_note, open_failed_note, parser_unavailable_note,
)
from ..domain.document_presentation import note_for, present_text
from ..domain.document_read import (
    CALLER_OPEN, CALLER_PREFETCH, SYSTEM_FAULT_STATUSES, ReadOutcome, ReadRequest, ReadStatus,
)
from ..domain.drive_ref_refusal import DriveRefRefusal, stale_ref_line
from ..domain.email import EmailPart
from ..domain.email_open_texts import (
    ATTACHMENT_EMPTY_NOTE, ATTACHMENT_MISSING_NOTE, EMAIL_FILE_NOT_TRANSFERABLE_NOTE, EMAIL_GONE_NOTE,
    EMAIL_NOT_CONNECTED_NOTE, EMAIL_OPEN_NOT_CONFIGURED_NOTE, MAILBOX_UNAVAILABLE_NOTE, NO_ATTACHMENTS_NOTE,
    choose_one_note,
)
from ..domain.email_ref import email_file_label, escape_email_name, format_email_ref, parse_email_ref
from ..domain.exceptions import (
    EmailFileNotTransferable, EmailMessageGone, EmailNotConnected, EmailPartTooLarge, EmailPartUnavailable,
    FileNotResolved, WorkspaceFileTooLarge, WorkspaceRefused,
)
from ..domain.llm import MessagePart
from ..domain.native_format import NativeFormat
from ..domain.skill import SKILL_REF_PREFIX, is_delivered_ref
from ..domain.user_drive import (
    DriveFileTooLarge,
    DriveFileTooLargeError,
    DriveItem,
    DrivePathError,
    DriveRefRefused,
    format_size,
)
from ..domain.document_limits import MAX_DRIVE_DOWNLOAD_BYTES, MAX_FILE_BYTES, MAX_TEXT_EXPORT_BYTES
from ..domain.run_project import current_run_project
from ..domain.workspace import (
    FOREIGN_PROJECT,
    OPEN_FILE_MAX_TEXT_BYTES,
    WORKSPACE_REF_PREFIX,
    foreign_folder,
    parse_workspace_path,
    projects_unread,
    refusal_line,
    workspace_kind,
)
from ..ports.file_storage_port import FileStoragePort
from ..utils.file_conversion import is_native_binary
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..ports.container_facts_port import ContainerFactsPort
    from ..ports.document_read_port import DocumentReadPort
    from ..ports.media_storage_port import MediaStoragePort
    from ..ports.user_drive_port import UserDrivePort
    from ..ports.workspace_store_port import WorkspaceStorePort
    from .drive_connection_service import DriveConnectionService
    from .email_search_service import EmailSearchService
    from .skill_file_resolver import SkillFileResolver
    from .user_drive_service import UserDriveService


# The user's project slugs, closed projects included (user_id): what the project gate checks a folder against.
ProjectSlugs = Callable[[str], Awaitable[Collection[str]]]

_KIND_SUFFIX = {"docx": ".docx", "xlsx": ".xlsx", "pptx": ".pptx", "pdf": ".pdf", "markdown": ".md",
                "text": ".txt", "csv": ".csv"}


def _too_large_line(path: str, size_bytes: int, limit_bytes: int = MAX_FILE_BYTES) -> str:
    """The size line, naming the limit that applied (the export cap for a text file, MAX_FILE_BYTES otherwise)."""
    return (f"[Tool note: '{path}' is {format_size(size_bytes)}; files above "
            f"{format_size(limit_bytes)} cannot be read as text yet. Long audio and video "
            f"processing is not available yet.]")


def _workspace_text_note(ref: str, size_bytes: int) -> str:
    """The note for a workspace text file over what open_file inlines: it points to `view` windows."""
    return (f"[Tool note: '{ref}' is {format_size(size_bytes)}; open_file reads a workspace text file only "
            f"up to {format_size(OPEN_FILE_MAX_TEXT_BYTES)}. Read it in parts with the workspace tool: "
            f"command view, path {parse_workspace_path(ref)}, offset and limit (lines).]")


class _Opening(NamedTuple):
    """An open's answer with what its presenter needs: the name shown and the bare text (no `[File:]` wrapper)."""
    opened: OpenedFile
    display: str
    text: str = ""


def _email_answer(opening: EmailOpening, ref: str) -> _Opening:
    """`open`'s answer for an `email:` ref: the part's name is shown (the ref when no part was found); a note when
    nothing was read; the bare text of a read that gave text, for the prefetch's presenter."""
    display = opening.name or ref
    if opening.opened is None:
        return _Opening(OpenedFile(None, note=opening.note), display)
    outcome = opening.opened.outcome
    text = outcome.text if outcome is not None and outcome.status is ReadStatus.TEXT else ""
    return _Opening(opening.opened, display, text)


def _part_label(message_id: str, part: EmailPart) -> str:
    return email_file_label(part.filename, part.size, part.mime, format_email_ref(message_id, part.part_id))


def _email_error_note(error: Exception) -> str:
    """The note of an expected mailbox failure (`email_open_texts`)."""
    if isinstance(error, EmailNotConnected):
        return EMAIL_NOT_CONNECTED_NOTE
    if isinstance(error, EmailMessageGone):
        return EMAIL_GONE_NOTE
    return MAILBOX_UNAVAILABLE_NOTE


def _fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _match_email_part(parts: List[EmailPart], part_id: Optional[str],
                      name: Optional[str]) -> Tuple[Optional[EmailPart], List[EmailPart]]:
    """The one part to open, else (None, the parts to choose from; empty when nothing matches). By part id; else by
    name, exact then NFC + casefold; with neither, the only attachment."""
    if part_id:
        return next((p for p in parts if p.part_id == part_id), None), []
    if name:
        found = [p for p in parts if p.filename == name] or [p for p in parts if _fold(p.filename) == _fold(name)]
    else:
        found = list(parts)
    return (found[0], []) if len(found) == 1 else (None, found)


def _staged_name(path: str, name: str, item_mime: str) -> str:
    """The name a drive file is read under: its path, with the suffix the mime decides (a native Google Sheet has none)."""
    ext = os.path.splitext(name)[1]
    if item_mime and (not ext or mime_decides_kind(name, item_mime)):
        ext = _KIND_SUFFIX.get(mime_kind(item_mime) or "") or ext
    base, current = os.path.splitext(path)
    return path if current == ext else (base if current else path) + ext


def _drive_cap(mime: str, consumer: Tuple[NativeFormat, ...]) -> int:
    """The byte cap of a drive file that is not text: MAX_FILE_BYTES, or the consumer's declared `max_bytes` for the
    item's mime when that is larger (a native-eligible PDF up to 20 MiB must still download)."""
    bare = mime.split(";")[0].strip().lower()
    return max([MAX_FILE_BYTES] + [f.max_bytes for f in consumer if f.mime == bare])


def _native_file(outcome: ReadOutcome, content: bytes, declared_mime: str, name: str) -> OpenedFile:
    """Write the bytes of a NATIVE outcome outside any staging directory: the adapter reads the file later in the turn.
    The consumer that attaches `native_path` owns the file; `DelegationEngine.execute` removes it when the run ends.
    A failed write removes it here."""
    native_mime = outcome.native_mime or declared_mime
    suffix = os.path.splitext(name)[1] or mimetypes.guess_extension(native_mime) or ".bin"
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
    except BaseException:
        os.unlink(path)
        raise
    return OpenedFile(outcome, native_path=path, native_mime=native_mime)


def _log_unread(outcome: ReadOutcome, store: str, ref: str) -> None:
    """One structured line for a read that gave no text: ERROR when the system failed, WARNING when the file is at fault."""
    line = "[FileOpen] %s store=%s ref=%s kind=%s detail=%s"
    level = logger.error if outcome.status in SYSTEM_FAULT_STATUSES else logger.warning
    level(line, outcome.status.value, store, ref, outcome.kind, outcome.detail)


def _is_workspace_ref(ref: str) -> bool:
    """`workspace:<path>` — Smart's own working files (AGENT_WORKSPACE_RFC §12)."""
    return ref.startswith(WORKSPACE_REF_PREFIX)


def _is_drive_ref(ref: str) -> bool:
    """True if ref addresses the user's drive (USER_DRIVE_RFC §4.3), tagged or not (MULTI_DRIVE_RFC §9).

    `drive_ref.is_drive_ref` searches anywhere in the string (label punctuation tolerance), so a
    skill ref, a workspace ref or a delivered-document key whose *filename* contains `drive:` must keep its
    own store: those shapes are decided by prefix first.
    """
    if ref.startswith(SKILL_REF_PREFIX) or _is_workspace_ref(ref) or is_delivered_ref(ref):
        return False
    return drive_ref.is_drive_ref(ref)


def _format_size(size_bytes: int) -> str:
    """Human-readable file size: 1.2MB, 340KB, 512B."""
    if size_bytes >= 1_048_576:
        return f"{size_bytes / 1_048_576:.1f}MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.0f}KB"
    return f"{size_bytes}B"


class FileConversionService:
    """Centralized file upload to GCS + on-demand content resolution."""

    def __init__(
        self,
        storage: FileStoragePort,
        media_storage: Optional["MediaStoragePort"] = None,
        skill_files: Optional["SkillFileResolver"] = None,
        drive: Optional["UserDrivePort"] = None,
        workspace: Optional["WorkspaceStorePort"] = None,
        connections: Optional["DriveConnectionService"] = None,
        *,
        access: "UserDriveService",
        email: Optional["EmailSearchService"] = None,
        documents: Optional["DocumentReadPort"] = None,
        containers: Optional["ContainerFactsPort"] = None,
        project_slugs: Optional[ProjectSlugs] = None,
    ) -> None:
        self._storage = storage
        # MediaStoragePort serves system-delivered documents (docs/, email_review/,
        # deep_research/) so agents can re-read them via open_file without an external
        # URL fetch. None → delivered-document re-read is unavailable.
        self._media_storage = media_storage
        # Resolves `skill:<name>/<path>` refs (RFC §15.4). None → skill files unavailable.
        self._skill_files = skill_files
        # drive:<tag>:<id> refs — the user's drives (USER_DRIVE_RFC §4.6): the router over every drive kind and the
        # connections a ref's tag resolves to (MULTI_DRIVE_RFC §6, §9). Both or neither: without them drive refs are
        # unavailable.
        self._drive = drive
        self._connections = connections
        # workspace:<path> refs (AGENT_WORKSPACE_RFC §12) — the port, not WorkspaceService, so there is no
        # service-to-service import and no cycle (REQ-ARCH-22). None → workspace refs are unavailable.
        self._workspace = workspace
        # The access policy of the user's drives (MULTI_DRIVE_RFC §11.3): required, so an unwired service cannot skip it.
        self._access = access
        # `email:` refs (EXTERNAL_FILES_RFC §4.7): the user's mailbox, listed and fetched part by part. None → email
        # attachment opening is not configured.
        self._email = email
        # The document service `open` and `prefetch` read through (EXTERNAL_FILES_RFC §4.4,
        # `composition/document_service_setup.py`). None → every open is a parser-unavailable note.
        self._documents = documents
        # The ZIP macro facts of D13 (`parse.container_facts`), read by the sandbox's light service. None → every email
        # attachment that needs the check reads as unchecked and is not sent (fail closed).
        self._containers = containers
        # The owner's project slugs, for the project gate on workspace refs (module docstring). None → no folder gated.
        self._project_slugs = project_slugs

    async def open(self, ref: str, user_id: str, account_id: str, *, consumer: Tuple[NativeFormat, ...] = (),
                   deadline_at: float, caller: str = CALLER_OPEN) -> OpenedFile:
        """Open a ref for a model (EXTERNAL_FILES_RFC §4.2): classify and resolve it in its store (the ownership
        check on delivered keys), check its size on metadata before download, stage its bytes for this call only,
        read them through the document service with the consumer's native declaration and the one absolute
        `deadline_at` (epoch seconds), and answer an `OpenedFile`: today's `[File: <name>]` body (raw, unmarked,
        uncut; the store's presenter marks and cuts it), a `[Tool note: …]` note, or a native file for the consumer to
        attach. `consumer` empty means text only. `caller` is `CALLER_OPEN`, `CALLER_PREFETCH` or
        `CALLER_CONNECTOR` (the drive connector: the paid reader never runs, `document_read.reader_skipped`).
        Store-specific branches (folders, recordings, the drive's §29 decision, video) stay with the callers (`DriveOperations`).
        An `email:` ref opens through `open_email` with its part id (its notes come back as the note); a ref of the
        wrong shape raises FileNotFoundError.
        Store errors (FileNotFoundError, PermissionError, DriveRefRefused, DriveItemNotFoundError, the project gate's
        WorkspaceRefused) propagate; the callers map them. Every failed read is logged at WARNING (the file's) or ERROR (the system's)."""
        return (await self._open(ref, user_id, account_id, consumer, deadline_at, caller)).opened

    async def _open(self, ref: str, user_id: str, account_id: str, consumer: Tuple[NativeFormat, ...],
                    deadline_at: float, caller: str) -> "_Opening":
        kind = classify_ref(ref)
        if kind is FileRefKind.SKILL:
            text = await self._read_skill(ref, user_id)
            return _Opening(OpenedFile(None, body=f"[File: {ref}]\n{text}\n[/File: {ref}]"), ref, text)
        if kind is FileRefKind.EMAIL:
            try:
                message_id, part_id = parse_email_ref(ref)
            except ValueError as e:
                raise FileNotFoundError(f"{ref!r} is not an email attachment ref (email:<message id>/<part id>); "
                                        f"email attachments open through the email tool") from e
            opening = await self.open_email(user_id, account_id, message_id=message_id, part_id=part_id,
                                            consumer=consumer, deadline_at=deadline_at, caller=caller)
            return _email_answer(opening, ref)

        display, declared_mime, name = ref, "", ref
        if kind is FileRefKind.DRIVE:
            handle, item = await self._drive_item(ref, user_id)
            if item.is_folder:
                return _Opening(OpenedFile(None, note=(
                    f"[Tool note: '{item.path or '/'}' is a folder, not a file. "
                    f"List the folder to see what is inside.]")), item.path)
            display = item.path
            declared_mime = item.mime_type or (mimetypes.guess_type(item.name)[0] or "application/octet-stream")
            name = _staged_name(item.path, item.name, item.mime_type)
            if declared_mime.startswith("text/"):
                # a text file's size is not the text it holds once inline images are dropped (G1b): stream it up to
                # the export cap and let the reader apply the 5 MB cap to what is left
                with tempfile.TemporaryDirectory() as staging:
                    staged = os.path.join(staging, "staged" + (os.path.splitext(name)[1] or ".bin"))
                    try:
                        await self._require_drive().download_to_file(handle, item.item_id, staged,
                                                                     MAX_TEXT_EXPORT_BYTES)
                    except DriveFileTooLarge:
                        logger.warning("[FileOpen] too_large store=drive ref=%s limit=%d", ref, MAX_TEXT_EXPORT_BYTES)
                        return _Opening(OpenedFile(None, note=_too_large_line(
                            item.path, max(item.size_bytes, MAX_TEXT_EXPORT_BYTES), MAX_TEXT_EXPORT_BYTES)), display)
                    async with aiofiles.open(staged, "rb") as f:
                        content = await f.read()
            else:
                cap = _drive_cap(declared_mime, consumer)
                if item.size_bytes > cap:
                    logger.warning("[FileOpen] too_large store=drive ref=%s size=%d limit=%d", ref, item.size_bytes, cap)
                    return _Opening(OpenedFile(None, note=_too_large_line(item.path, item.size_bytes, cap)), display)
                content = await self._require_drive().download(handle, item.item_id)
        elif kind is FileRefKind.WORKSPACE:
            try:
                path, content = await self._read_workspace(ref, user_id, for_open=True)
            except WorkspaceFileTooLarge as e:  # over the cap for this kind of file: nothing was downloaded
                logger.warning("[FileOpen] too_large store=workspace ref=%s size=%d limit=%d", ref, e.size, e.limit)
                if e.limit == OPEN_FILE_MAX_TEXT_BYTES:
                    return _Opening(OpenedFile(None, note=_workspace_text_note(ref, e.size)), display)
                return _Opening(OpenedFile(None, note=_too_large_line(ref, e.size, e.limit)), display)
            except WorkspaceRefused as e:
                logger.warning("[FileOpen] refused store=workspace ref=%s reason=%s: %s", ref, e.reason, e)
                if e.reason == FOREIGN_PROJECT:
                    raise          # the project gate's refusal: the caller answers it (module docstring)
                return _Opening(OpenedFile(None, note=f"[Tool note: {e}.]"), display)
            declared_mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
            name = path
            if workspace_kind(path) == "text":
                if len(content) > OPEN_FILE_MAX_TEXT_BYTES:
                    logger.warning("[FileOpen] too_large store=workspace ref=%s size=%d limit=%d",
                                   ref, len(content), OPEN_FILE_MAX_TEXT_BYTES)
                    return _Opening(OpenedFile(None, note=_workspace_text_note(ref, len(content))), display)
                try:
                    # The skill: rule — text kinds are decoded, never mime-guessed (§12).
                    text = content.decode("utf-8")
                    return _Opening(OpenedFile(None, body=f"[File: {ref}]\n{text}\n[/File: {ref}]"), display, text)
                except UnicodeDecodeError:
                    logger.info("FileConversionService: %s is not UTF-8; reading it as a file", ref)
        else:
            content = await self._download_by_ref(ref, user_id)
            declared_mime = mimetypes.guess_type(ref)[0] or "application/octet-stream"

        if self._documents is None:
            logger.error("[FileOpen] parser_unavailable store=%s ref=%s: no document service attached", kind.value, ref)
            return _Opening(OpenedFile(None, note=parser_unavailable_note(display)), display)
        request = ReadRequest(
            content=content, name=name, declared_mime=declared_mime, store=kind.value, caller=caller,
            native_formats=consumer, user_id=user_id, account_id=account_id, deadline_at=deadline_at,
            request_id=uuid.uuid4().hex)
        try:
            outcome = await self._documents.read(request)
        except Exception:
            logger.error("[FileOpen] read raised store=%s ref=%s", kind.value, ref, exc_info=True)
            raise
        if outcome.status is ReadStatus.NATIVE:
            return _Opening(_native_file(outcome, content, declared_mime, name), display)
        if outcome.status is ReadStatus.TEXT:
            body = f"[File: {display}]\n{outcome.text}\n[/File: {display}]"
            return _Opening(OpenedFile(outcome, body=body), display, outcome.text)
        _log_unread(outcome, kind.value, ref)
        return _Opening(OpenedFile(outcome, note=note_for(outcome, display, declared_mime, size_bytes=len(content))),
                        display)

    async def open_email(self, user_id: str, account_id: str, *, message_id: str, part_id: Optional[str] = None,
                         name: Optional[str] = None, consumer: Tuple[NativeFormat, ...] = (), deadline_at: float,
                         caller: str = CALLER_OPEN) -> EmailOpening:
        """Open one attachment of `message_id` for a model (EXTERNAL_FILES_RFC §4.7, D12; plan U4 §2 A3 and §6).
        One part listing per call; the part is the one `part_id` names, else the one whose name equals `name`
        (exactly, then NFC + casefold), else, with neither given, the email's only attachment. Several matches (a
        shared name, or no `part_id` and no `name` for an email with several attachments) open nothing: the answer
        carries `candidates` (`(label, ref)` per part) and the choose-one note, and `needs_choice` is True; this is a
        successful answer, not an error. The size is checked on the listing before download, the bytes are read
        through the document service (`store="email"`) as `open` reads any file (`[File: <name>]` body, a note, or a
        native file), and every expected failure is a note (`email_open_texts`): not configured, not connected, the
        message gone, the part missing or empty, the mailbox not answering, no attachments. Never raises for those.

        A `part_id` that matches no part is a missing attachment (the ref is authoritative: no fall back to the name)."""
        if self._email is None:
            return EmailOpening(note=EMAIL_OPEN_NOT_CONFIGURED_NOTE)
        try:
            parts = await self._email.list_attachment_parts(user_id, message_id)
        except (EmailNotConnected, EmailMessageGone, EmailPartUnavailable) as e:
            return EmailOpening(note=_email_error_note(e))
        part, others = _match_email_part(parts, part_id, name)
        if part is None:
            if others:
                labels = tuple((_part_label(message_id, p), format_email_ref(message_id, p.part_id)) for p in others)
                return EmailOpening(candidates=labels, note=choose_one_note([lab for lab, _ in labels], name or ""))
            return EmailOpening(note=NO_ATTACHMENTS_NOTE if not parts and not part_id else ATTACHMENT_MISSING_NOTE)

        ref = format_email_ref(message_id, part.part_id)
        shown = escape_email_name(part.filename)
        declared_mime = (part.mime.split(";")[0].strip().lower() if part.mime else "") or (
            mimetypes.guess_type(part.filename)[0] or "application/octet-stream")

        def answer(**kw) -> EmailOpening:
            return EmailOpening(ref=ref, name=part.filename, size=part.size, mime=declared_mime, **kw)

        cap = _drive_cap(declared_mime, consumer)
        if part.size > cap:
            logger.warning("[FileOpen] too_large store=email ref=%s size=%d limit=%d", ref, part.size, cap)
            return answer(note=_too_large_line(shown, part.size, cap))
        if self._documents is None:
            logger.error("[FileOpen] parser_unavailable store=email ref=%s: no document service attached", ref)
            return answer(note=parser_unavailable_note(shown))
        try:
            content = await self._email.get_attachment_part(user_id, message_id, part, cap)
        except EmailPartTooLarge:
            logger.warning("[FileOpen] too_large store=email ref=%s size=%d limit=%d (past the listing)",
                           ref, part.size, cap)
            return answer(note=_too_large_line(shown, max(part.size, cap), cap))
        except (EmailNotConnected, EmailMessageGone, EmailPartUnavailable) as e:
            return answer(note=_email_error_note(e))
        if not content:
            return answer(note=ATTACHMENT_EMPTY_NOTE)
        request = ReadRequest(
            content=content, name=part.filename, declared_mime=declared_mime, store=FileRefKind.EMAIL.value,
            caller=caller, native_formats=consumer, user_id=user_id, account_id=account_id,
            deadline_at=deadline_at, request_id=uuid.uuid4().hex)
        try:
            outcome = await self._documents.read(request)
        except Exception:
            logger.error("[FileOpen] read raised store=email ref=%s", ref, exc_info=True)
            raise
        if outcome.status is ReadStatus.NATIVE:
            return answer(opened=_native_file(outcome, content, declared_mime, part.filename))
        if outcome.status is ReadStatus.TEXT:
            body = f"[File: {shown}]\n{outcome.text}\n[/File: {shown}]"
            return answer(opened=OpenedFile(outcome, body=body))
        _log_unread(outcome, "email", ref)
        return answer(opened=OpenedFile(
            outcome, note=note_for(outcome, shown, declared_mime, size_bytes=len(content), limit_bytes=cap)))

    async def prefetch(self, ref: str, user_id: str, account_id: str, *, deadline_at: float) -> Prefetched:
        """A specialist's prefetch of a ref (EXTERNAL_FILES_RFC §4.2 P18): `open` as text only, under the worker's
        `deadline_at`, answering the text as `content` (marked, cut at D20's 60 000), or a `note` the specialist
        reports when the file could not be read (a recording, a folder or a video ref gets a note too). Never
        transcribes (P21) and never raises: a store error becomes a one-line note, logged at WARNING. A skill ref's
        body is the system's own text and comes back unmarked. The project gate's refusal is the note, a `Tool error:`."""
        try:
            opening = await self._open(ref, user_id, account_id, (), deadline_at, CALLER_PREFETCH)
        except Exception as e:
            if isinstance(e, WorkspaceRefused) and e.reason == FOREIGN_PROJECT:
                return Prefetched(note=refusal_line(e))
            logger.warning("[FileOpen] prefetch could not open ref=%s: %s: %s", ref, type(e).__name__, e)
            return Prefetched(note=open_failed_note(ref))
        opened = opening.opened
        if opened.note:
            return Prefetched(note=opened.note)
        kind = classify_ref(ref)
        if kind is FileRefKind.SKILL:
            return Prefetched(content=opened.body)
        # The presenter marks the bare text, not today's `[File:]` body.
        return Prefetched(content=present_text(opening.text, store=kind.value, ref=ref, label=opening.display,
                                               nonce=secrets.token_hex(8),
                                               outcome=opened.outcome or ReadOutcome(status=ReadStatus.TEXT)))

    async def _read_skill(self, ref: str, user_id: str) -> str:
        if self._skill_files is None:
            raise FileNotFoundError("Skill files are unavailable")
        return await self._skill_files.read(user_id, ref)

    async def get_drive_item(self, ref: str, user_id: str) -> DriveItem:
        """Metadata of a `drive:` ref. FileNotFoundError when it is not one or no drive is wired; DriveRefRefused
        (with its line) when it resolves to no live connection of the user."""
        return (await self._drive_item(ref, user_id))[1]

    async def _drive_item(self, ref: str, user_id: str) -> Tuple[DriveHandle, DriveItem]:
        """The handle and metadata of a drive ref's item, once the access policy allows READ of it (checked right after
        the metadata read, before any download or any text that prints the path)."""
        handle, item_id = await self._drive_target(ref, user_id)
        item = await self._require_drive().get_item(handle, item_id)
        await self._access.check_access(handle, AccessOp.READ, item=item)
        return handle, item

    async def _drive_target(self, ref: str, user_id: str) -> Tuple[DriveHandle, str]:
        """The handle of the connection a `drive:<tag>:<item_id>` ref names, and the item id (MULTI_DRIVE_RFC §9)."""
        if self._drive is None or self._connections is None or not drive_ref.is_drive_ref(ref):
            raise FileNotFoundError(f"{ref!r} is not available on the user's drive")
        found = await self._connections.resolve_ref(user_id, ref)
        if found is None:
            raise DriveRefRefused(stale_ref_line(ref))
        if isinstance(found, DriveRefRefusal):
            raise DriveRefRefused(found.line)
        return found.handle, found.item_id

    def _require_drive(self) -> "UserDrivePort":
        if self._drive is None:
            raise FileNotFoundError("The user's drive is unavailable")
        return self._drive

    async def _resolve_drive_bytes(self, ref: str, user_id: str) -> bytes:
        handle, item = await self._drive_item(ref, user_id)
        if item.is_folder:
            raise DrivePathError(f"'{item.path or '/'}' is a folder, not a file")
        if item.size_bytes > MAX_DRIVE_DOWNLOAD_BYTES:
            raise DriveFileTooLargeError(item, MAX_DRIVE_DOWNLOAD_BYTES)
        return await self._require_drive().download(handle, item.item_id)

    async def _read_workspace(self, ref: str, user_id: str, *, for_open: bool = False) -> Tuple[str, bytes]:
        """The live bytes of a `workspace:` ref, for the requesting user. Any folder: draft_skill's from_file reads
        scratch/; open_file's files/-only rule lives in FileManagementAgent (§12). The one place every workspace-ref
        read passes: the project gate for the run's project (module docstring) raises WorkspaceRefused before any read."""
        if self._workspace is None:
            raise FileNotFoundError("The workspace is unavailable")
        try:
            path = parse_workspace_path(ref)
        except WorkspaceRefused as e:
            raise FileNotFoundError(str(e)) from e
        room = current_run_project()
        if self._project_slugs is not None and foreign_folder(path, room, writing=False) is not None:
            try:
                projects = await self._project_slugs(user_id)
            except Exception as e:
                logger.error("❌ [FileOpen] project list not read user=%s: %s", user_id[:8], e, exc_info=True)
                raise projects_unread(path, writing=False) from e
            parse_workspace_path(path, room=room, projects=projects)
        limit: Optional[int] = None
        if for_open:  # open_file's caps, decided from the stored size before the download
            limit = OPEN_FILE_MAX_TEXT_BYTES if workspace_kind(path) == "text" else MAX_FILE_BYTES
        blob = await self._workspace.read(user_id, path, max_bytes=limit)
        return path, blob.data

    async def _download_by_ref(self, ref: str, user_id: str) -> bytes:
        """Fetch bytes for a ref, dispatching by ref shape (no LLM decision).

        - `workspace:<path>` ref → WorkspaceStorePort.read for the requesting user (AGENT_WORKSPACE_RFC §12).
        - `skill:<name>/<path>` ref → SkillFileResolver, encoded as UTF-8 (RFC §15.4).
        - Delivered-document key ("{prefix}/{user_id}/...") → MediaStoragePort.fetch,
          gated by an ownership check on the user_id path segment.
        - Bare filename → user upload via FileStoragePort.download.
        """
        if _is_workspace_ref(ref):
            return (await self._read_workspace(ref, user_id))[1]
        if ref.startswith(SKILL_REF_PREFIX):
            return (await self._read_skill(ref, user_id)).encode("utf-8")
        if is_delivered_ref(ref):
            if not self._media_storage:
                raise FileNotFoundError(ref)
            # Ownership: the second path segment must be the requesting user.
            parts = ref.split("/")
            if len(parts) < 3 or parts[1] != user_id:
                logger.warning(
                    "FileConversionService: ownership check failed for ref=%r user=%s",
                    ref, user_id[:8] if user_id else "?",
                )
                raise PermissionError(f"ref {ref!r} does not belong to the requesting user")
            return await self._media_storage.fetch(ref)
        return await self._storage.download(ref, user_id)

    async def process_attachment(
        self,
        local_path: str,
        filename: str,
        mime_type: str,
        user_id: str,
    ) -> MessagePart:
        """
        Upload file to GCS and return a reference-only MessagePart.

        For native binary (image/*, PDF): keeps local path for current turn's LLM call.
        For all types: uploads to GCS and returns reference metadata in file_data.
        No file content is stored in the MessagePart.
        """
        async with aiofiles.open(local_path, "rb") as f:
            data = await f.read()

        ref = await self._storage.upload(data, filename, user_id, mime_type)
        size_bytes = len(data)

        # Label carries the unique GCS ref (NOT the original filename): the orchestrator
        # addresses files by this name when it calls open_file / forwards to a specialist.
        # Slack names every pasted image 'image.png' → dedup gives a unique ref; showing
        # the original name would make the exact-key download land on a stale object that
        # squats the un-suffixed slot.
        label = f'[File: "{ref}" ({_format_size(size_bytes)})]'

        file_data = {
            "ref": ref,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
        }

        if filename != ref:
            file_data["original_name"] = filename

        if is_native_binary(mime_type):
            file_data["path"] = local_path

        logger.info(
            "FileConversionService: processed '%s' → ref='%s' (%s)",
            filename, ref, _format_size(size_bytes),
        )
        return MessagePart(text=label, file_data=file_data)

    async def resolve_file(self, ref: str, user_id: str, *, action: str) -> ResolvedFile:
        """The bytes, name and declared mime of any ref for an action, `"save"` or `"send"` (EXTERNAL_FILES_RFC §4.2
        "Resolver callers", §4.5 "Bytes for an action"), under `action_cap()`. No model reads them, so nothing is
        parsed, marked or cut.

        - `email:` — one part listing and one `get_part` (the U4a path), the part found by its id only (the ref is
          authoritative); name and mime are the part's (the mime falls back to the name's guess).
        - `drive:` — the item through the access policy's READ check; name and mime are the item's (for a provider
          export, `DriveItem.exported`, the mime is the export's and the name gets its extension: `export_file_name`);
          a folder and an item above the cap are refused on metadata, before download.
        - workspace, skill, delivered and chat refs — today's download paths; name = the ref's last path segment, mime
          guessed from it; the cap is checked on the bytes.

        Raises FileNotResolved (its `line` is the honest note) for what it decides itself: the cap, a folder, every
        email note (not configured, not connected, gone, missing, empty, the mailbox did not answer). Store errors
        propagate as from `open` (FileNotFoundError for a ref of a wrong shape, PermissionError, DriveRefRefused,
        DriveAccessRefused, DriveItemNotFoundError). ValueError for an unknown `action`."""
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}; expected one of {sorted(ACTIONS)}")
        cap = action_cap()
        kind = classify_ref(ref)
        if kind is FileRefKind.EMAIL:
            return await self._resolve_email(ref, user_id, cap, action)
        if kind is FileRefKind.DRIVE:
            handle, item = await self._drive_item(ref, user_id)
            if item.is_folder:
                raise FileNotResolved(folder_note(item.path))
            if item.size_bytes > cap:
                logger.warning("[FileResolve] too_large store=drive action=%s ref=%s size=%d limit=%d",
                               action, ref, item.size_bytes, cap)
                raise FileNotResolved(action_too_large_note(item.path, item.size_bytes, cap, action))
            data = await self._require_drive().download(handle, item.item_id)
            mime = item.mime_type or (mimetypes.guess_type(item.name)[0] or "application/octet-stream")
            # A provider export (a Google native): the bytes are `mime_type`'s, the name gets that type's extension.
            name = export_file_name(item.name, mime) if item.exported else item.name
            return self._capped(ResolvedFile(data=data, name=name, mime=mime), ref, kind, action, cap)
        data = await self._download_by_ref(ref, user_id)
        name = ref.rstrip("/").rsplit("/", 1)[-1]
        if kind is FileRefKind.WORKSPACE:
            name = os.path.basename(parse_workspace_path(ref)) or name
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        return self._capped(ResolvedFile(data=data, name=name, mime=mime), ref, kind, action, cap)

    @staticmethod
    def _capped(resolved: ResolvedFile, ref: str, kind: FileRefKind, action: str, cap: int) -> ResolvedFile:
        if len(resolved.data) > cap:
            logger.warning("[FileResolve] too_large store=%s action=%s ref=%s size=%d limit=%d",
                           kind.value, action, ref, len(resolved.data), cap)
            raise FileNotResolved(action_too_large_note(resolved.name, len(resolved.data), cap, action))
        return resolved

    async def _resolve_email(self, ref: str, user_id: str, cap: int, action: str) -> ResolvedFile:
        """`resolve_file`'s email branch: the notes of `open_email`, one listing, one download."""
        try:
            message_id, part_id = parse_email_ref(ref)
        except ValueError as e:
            raise FileNotFoundError(f"{ref!r} is not an email attachment ref (email:<message id>/<part id>)") from e
        if self._email is None:
            raise FileNotResolved(EMAIL_OPEN_NOT_CONFIGURED_NOTE)
        try:
            parts = await self._email.list_attachment_parts(user_id, message_id)
        except (EmailNotConnected, EmailMessageGone, EmailPartUnavailable) as e:
            raise FileNotResolved(_email_error_note(e)) from e
        part = next((p for p in parts if p.part_id == part_id), None)
        if part is None:
            raise FileNotResolved(ATTACHMENT_MISSING_NOTE)
        shown = escape_email_name(part.filename)
        if part.size > cap:
            logger.warning("[FileResolve] too_large store=email action=%s ref=%s size=%d limit=%d",
                           action, ref, part.size, cap)
            raise FileNotResolved(action_too_large_note(shown, part.size, cap, action))
        try:
            data = await self._email.get_attachment_part(user_id, message_id, part, cap)
        except EmailPartTooLarge as e:
            logger.warning("[FileResolve] too_large store=email action=%s ref=%s size=%d limit=%d (past the listing)",
                           action, ref, part.size, cap)
            raise FileNotResolved(action_too_large_note(shown, max(part.size, cap + 1), cap, action)) from e
        except (EmailNotConnected, EmailMessageGone, EmailPartUnavailable) as e:
            raise FileNotResolved(_email_error_note(e)) from e
        if not data:
            raise FileNotResolved(ATTACHMENT_EMPTY_NOTE)
        mime = (part.mime.split(";")[0].strip().lower() if part.mime else "") or (
            mimetypes.guess_type(part.filename)[0] or "application/octet-stream")
        return ResolvedFile(data=data, name=part.filename, mime=mime)

    async def active_kind_of(self, resolved: ResolvedFile, *, deadline_at: float) -> Optional[str]:
        """D13's check of an email attachment before it is sent (EXTERNAL_FILES_RFC §4.2): the `active_kind` id, or None
        when it may be sent. The header bytes are compared here; when the file needs the macro check
        (`needs_container_check`) the sandbox lists the ZIP (`ContainerFactsPort`, owner decision O2). No reader, an
        outage, a run failure or an unexpected error leaves the container unchecked, which `active_kind` answers as
        `UNCHECKED` (fail closed): never sent unchecked. Drive and chat files are not checked (D13): the caller calls
        this for `email:` refs only."""
        head = resolved.data[:ACTIVE_HEAD_BYTES]
        container: Optional[ContainerFacts] = None
        if needs_container_check(resolved.name, resolved.mime, head):
            container = await self._container_facts(resolved.data, deadline_at)
        return active_kind(resolved.name, resolved.mime, head, container)

    async def _container_facts(self, data: bytes, deadline_at: float) -> Optional[ContainerFacts]:
        if self._containers is None:
            logger.error("[FileResolve] container check unavailable: no container-facts reader attached")
            return None
        try:
            facts = await self._containers.container_facts(data, deadline_at=deadline_at)
        except ParserUnavailable as e:
            logger.warning("[FileResolve] container check unavailable: parser %s", e.reason)
            return None
        except Exception:
            logger.error("[FileResolve] container check raised", exc_info=True)
            return None
        if not facts.checked:
            logger.warning("[FileResolve] container not checked status=%s detail=%s", facts.status.value, facts.detail)
        return facts

    async def resolve_bytes(self, ref: str, user_id: str) -> bytes:
        """Download raw bytes. For specialists that need the original.

        An `email:` ref is refused (EmailFileNotTransferable, carrying the honest line) until save and send are built.
        Dispatches by ref shape: delivered-document key → MediaStoragePort (with
        ownership check); bare filename → user-upload FileStoragePort.
        """
        if classify_ref(ref) is FileRefKind.EMAIL:
            raise EmailFileNotTransferable(EMAIL_FILE_NOT_TRANSFERABLE_NOTE)
        if _is_drive_ref(ref):
            return await self._resolve_drive_bytes(ref, user_id)
        return await self._download_by_ref(ref, user_id)
