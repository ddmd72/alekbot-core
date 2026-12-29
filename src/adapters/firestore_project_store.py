"""Firestore ProjectStorePort (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2; Firestore only, no object store).

Layout under the collection `{prefix}projects`:
- the record `{user_id}:{slug}`: `Project` fields with the session state in the map `session`; no large text (a record
  stored before a field was retired keeps it, unread: `Project._drop_retired_fields`); the project's latest turn
  note in the map `turn_note` (written whole by `append_turn`, removed only by `clear_turn_note`, the owner's `$new`);
- `notes/silent`: the note of the latest run that ended with no reply (`keep_silent_note`), as one `TurnNote`. A document
  of its own, since `Project` refuses a field it does not know: a revision before it reads every record as it did. It is
  never removed; whether it still stands is told from the record (`turn_note.standing_silence`);
- `turns/{seq:09d}`: the turn's metadata as fields (seq, kind, created_at, author, prompt_tokens, started_at, turn_id)
  and its content (text, full tool activity, answer, prompt text — kept apart) as one JSON string;
- `turn_hints/{seq:09d}`: the hints the turn's request carried, as the talk keeps them beside it (`domain/turn_hints.py`),
  only for a type that keeps them and a turn that had some. A document of its own and no field of the turn: `ProjectTurn`
  refuses a field it does not know, so a revision before it reads every record and every turn as it did. Written with its
  turn, deleted with it; one that such a revision's fold left behind is never read again, since a seq is given once;
- `turn_ids/{sha256(turn_id)}`: create-only marker of a stored turn (`turn_id`, `seq`), so a retried append is not
  stored twice; markers are never deleted with their turn;
- `state/snapshot` (the generation's `state.md` snapshot; its `baseline` field lists the registry paths of the
  generation's registry baseline), `state/baseline_{sha256(path)[:32]}` (one registry's baseline text, with its `path`
  and the `generation` it belongs to), `folds/pending` (the pending fold's output and base log lines as one JSON text,
  its `run_inputs` and `note_paths`, and `path_docs`: the paths that have a record), `folds/pending/paths/
  {sha256(path)[:32]}` (one small record per path the fold wrote or skipped), `folds/pending/requests/{pass}.{n}` (one
  request of a pass of the fold and its answer, `given` and `answer` as JSON text; `folds/pending` lists them in
  `request_docs`, a field a revision without passes does not read), `folds/blocked` (the "cannot fold"
  notices claimed for one generation: `generation`, `kinds`), `frames/last_owner` (the request frame of the last owner
  turn), `frames/prefix` (the generation's prefix frame, with its `prefix_key`: first writer of a key wins), `state/snapshot_<id>` (one child's snapshot of the generation, with its `generation`, chunked like the parent's; written
by the cut), `usage/summary` (what the project cost, `ProjectSpendRecorder`: `total_usd`, `by_kind.<kind>` and
  `by_day.<YYYY-MM-DD>.total` / `.<kind>`, in USD; days are never trimmed, so the first one is when counting began).

A text is inline in `payload` when it fits in `chunk_bytes` (UTF-8), else split into `<doc>/chunks/{version}.{n}`
(`data`), with `version` and `chunks` = n on the document. The version is fixed for one content (a turn is never
rewritten; a snapshot is per generation, `<generation>r<revision>` once the owner's save of the Brief replaced it, a
frame per owner seq, a fold output per fold id), and the chunks of the
replaced version are deleted in the replacing commit: a reader never mixes two versions; one that finds a chunk gone was
overtaken and reads the document again.

Every read-modify-write of the record runs in one transaction that reads the record first (`_read_record`): a turn
(record update, marker, turn document, its chunks) is one commit, so concurrent appends conflict on the record and the
loser re-runs on the new `next_seq`. One commit holds at most 10 MiB: a text over `MAX_CONTENT_BYTES` is refused with
`ProjectContentTooLarge` before the transaction. The user listing is one equality (no composite index), sorted in code.
"""
import hashlib
import json
import secrets
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from google.cloud import firestore
from google.api_core.exceptions import NotFound
from google.cloud.firestore import FieldFilter
from pydantic import ValidationError

from ..domain.exceptions import ProjectContentTooLarge, ProjectSessionOvertaken
from ..domain.turn_note import TurnNote, ReplyNote, note_after_reply, note_after_silence
from ..domain.moment_vocabulary import MODES
from ..domain.project_fold_pass import AskedRequest, PassRequest
from ..domain.project_mode import ProjectModeEntry
from ..domain.project import (
    MAX_CUT_BYTES,
    AttachedModule,
    FoldBaseline,
    ModuleAttach,
    ModuleDetach,
    FoldPathRecord,
    ModeChange,
    NamesChange,
    PendingFold,
    Project,
    ProjectArchive,
    ProjectArchiving,
    ProjectExecutionSetting,
    ProjectSession,
    ProjectSessionState,
    ProjectTurn,
    ProjectTurnDraft,
    RequestFrame,
    SessionCut,
    SnapshotReplace,
    TurnKind,
    children_digest,
    prefix_key,
    project_record_id,
)
from ..domain.project_spend import DaySpend, ProjectBillingTag, ProjectSpendKind
from ..domain.subproject import StructureChange, StructureOutcome
from ..domain.system_fingerprint import WORDS
from ..ports.project_spend_recorder import ProjectSpendRecorder
from ..ports.project_store_port import ProjectStorePort
from ..utils.logger import logger
from ..utils.firestore_transaction import run_transaction

CHUNK_BYTES = 800_000                 # a document holds at most 1 MiB; the rest of a document stays small
MAX_CONTENT_BYTES = MAX_CUT_BYTES     # one commit holds at most 10 MiB; the record, marker and metadata fit in the rest
_TURNS = "turns"
_TURN_IDS = "turn_ids"
_TURN_HINTS = "turn_hints"
_CHUNKS = "chunks"
_TURN_CONTENT = ("text", "text_parts", "tool_activity", "answer", "prompt_text", "sent_text")
_NATIVE = "native"                    # an owner turn's native items, in the content beside the texts (may be absent)
_FRAME_META = ("owner_seq", "saved_at")
_PREFIX_KEY = "prefix_key"
_FOLD_META = ("fold_id", "generation", "active_from_seq", "kept_seqs", "stored_at", "closing")
_PATHS = "paths"
_REQUESTS = "requests"
_BASELINE_PREFIX = "baseline_"
_TURN_VERSION = "t"                   # a turn's content is written once
_READ_ATTEMPTS = 2                    # a read overtaken by a replace or delete is made again once


def split_utf8(text: str, max_bytes: int) -> List[str]:
    """`text` cut into pieces of at most `max_bytes` UTF-8 bytes, never inside a character; joined they are `text`.
    A `max_bytes` below one character's length yields that character whole."""
    data = text.encode("utf-8")
    pieces: List[str] = []
    start = 0
    while start < len(data):
        end = min(start + max_bytes, len(data))
        while end > start and end < len(data) and (data[end] & 0xC0) == 0x80:   # inside a character: back off
            end -= 1
        if end == start:                                    # one character wider than max_bytes: take it whole
            end += 1
            while end < len(data) and (data[end] & 0xC0) == 0x80:
                end += 1
        pieces.append(data[start:end].decode("utf-8"))
        start = end
    return pieces


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _seq_id(seq: int) -> str:
    return f"{seq:09d}"


def _check_size(what: str, payload: str, *more: str) -> None:
    """Refuse `payload` (with `more`, stored in the same commit) past what one commit holds."""
    size = sum(len(text.encode("utf-8")) for text in (payload, *more))
    if size > MAX_CONTENT_BYTES:
        logger.warning("[ProjectStore] %s refused: %d bytes over %d", what, size, MAX_CONTENT_BYTES)
        raise ProjectContentTooLarge(what, size, MAX_CONTENT_BYTES)


def _draw_key() -> str:
    """The default key source: three words of `WORDS` drawn with `secrets` (composition injects the shared source)."""
    return "-".join(secrets.choice(WORDS) for _ in range(3))


def _record_doc(project: Project) -> Dict[str, Any]:
    data = project.model_dump()
    data["execution"]["tier"] = project.execution.tier.value
    if project.session.cut_by is not None:    # stored as its text, like the tier
        data["session"]["cut_by"] = project.session.cut_by.value
    return data


def _state(snap: Any) -> ProjectSessionState:
    return ProjectSessionState(**(snap.to_dict() or {}).get("session", {}))


def _turn_meta(turn: ProjectTurn) -> Dict[str, Any]:
    meta = turn.model_dump(exclude={*_TURN_CONTENT, _NATIVE})
    meta["kind"] = turn.kind.value
    return meta


class FirestoreProjectStore(ProjectStorePort, ProjectSpendRecorder):
    """`ProjectStorePort` on Firestore (module docstring), and the project's spend record (`ProjectSpendRecorder`):
    the one owner of everything under a project's record. `chunk_bytes` is the inline limit of one text."""

    def __init__(self, db_client: Any, collection: str, chunk_bytes: int = CHUNK_BYTES,
                 draw_key: Callable[[], str] = _draw_key) -> None:
        self._db = db_client
        self._collection = collection
        self._draw_key = draw_key
        self._chunk_bytes = chunk_bytes

    # ------------------------------------------------------------------------------------------------ references

    def _ref(self, user_id: str, slug: str) -> Any:
        return self._db.collection(self._collection).document(project_record_id(user_id, slug))

    def _turn_ref(self, record: Any, seq: int) -> Any:
        return record.collection(_TURNS).document(_seq_id(seq))

    @staticmethod
    def _hints_ref(record: Any, seq: int) -> Any:
        return record.collection(_TURN_HINTS).document(_seq_id(seq))

    @staticmethod
    def _snapshot_ref(record: Any) -> Any:
        return record.collection("state").document("snapshot")

    @staticmethod
    def _child_snapshot_ref(record: Any, sid: str) -> Any:
        return record.collection("state").document(f"snapshot_{sid}")

    @staticmethod
    def _fold_ref(record: Any) -> Any:
        return record.collection("folds").document("pending")

    @staticmethod
    def _silent_note_ref(record: Any) -> Any:
        return record.collection("notes").document("silent")

    @staticmethod
    def _blocked_ref(record: Any) -> Any:
        return record.collection("folds").document("blocked")

    @staticmethod
    def _path_ref(record: Any, path: str) -> Any:
        return record.collection("folds").document("pending").collection(_PATHS).document(_digest(path)[:32])

    @staticmethod
    def _request_ref(record: Any, name: str) -> Any:
        return record.collection("folds").document("pending").collection(_REQUESTS).document(name)

    @staticmethod
    def _baseline_ref(record: Any, path: str) -> Any:
        return record.collection("state").document(_BASELINE_PREFIX + _digest(path)[:32])

    @staticmethod
    def _frame_ref(record: Any) -> Any:
        return record.collection("frames").document("last_owner")

    @staticmethod
    def _prefix_ref(record: Any) -> Any:
        return record.collection("frames").document("prefix")

    @staticmethod
    def _spend_ref(record: Any) -> Any:
        return record.collection("usage").document("summary")

    async def _read_record(self, ref: Any, transaction: Any) -> Any:
        """The record read inside a transaction: every read-modify-write of the record starts here."""
        return await ref.get(transaction=transaction)

    # ------------------------------------------------------------------------------------------------ chunked texts

    @staticmethod
    def _chunk_ref(ref: Any, version: str, n: int) -> Any:
        return ref.collection(_CHUNKS).document(f"{version}.{n}")

    def _put_text(self, transaction: Any, ref: Any, meta: Dict[str, Any], text: str, version: str,
                  old: Optional[Dict[str, Any]], create: bool = False) -> None:
        """Write the document and its chunks under `version`; delete the chunks of `old` (the document it replaces)."""
        pieces = split_utf8(text, self._chunk_bytes) if len(text.encode("utf-8")) > self._chunk_bytes else []
        doc = {**meta, "version": version, "chunks": len(pieces), "payload": None if pieces else text}
        if create:
            transaction.create(ref, doc)
        else:
            transaction.set(ref, doc)
        new_ids = set()
        for n, piece in enumerate(pieces):
            chunk = self._chunk_ref(ref, version, n)
            new_ids.add(chunk.id)
            transaction.set(chunk, {"data": piece})
        self._delete_chunks(transaction, ref, old, keep=new_ids)

    def _delete_chunks(self, writer: Any, ref: Any, data: Optional[Dict[str, Any]], keep: frozenset = frozenset()) -> None:
        if not data:
            return
        for n in range(int(data.get("chunks") or 0)):
            chunk = self._chunk_ref(ref, str(data.get("version")), n)
            if chunk.id not in keep:
                writer.delete(chunk)

    async def _text_of(self, ref: Any, data: Dict[str, Any]) -> Optional[str]:
        """The document's text, or None when one of its chunks is gone (the text was replaced or deleted meanwhile)."""
        count = int(data.get("chunks") or 0)
        if count == 0:
            return str(data.get("payload") or "")
        refs = [self._chunk_ref(ref, str(data.get("version")), n) for n in range(count)]
        pieces: Dict[str, str] = {}
        async for snap in self._db.get_all(refs):
            if snap.exists:
                pieces[snap.id] = snap.to_dict()["data"]
        if len(pieces) != count:
            return None
        return "".join(pieces[r.id] for r in refs)

    def _delete_frame(self, writer: Any, ref: Any, snap: Any) -> None:
        """Delete a frame document read in this transaction, with its chunks; nothing when it does not exist."""
        if snap.exists:
            self._delete_chunks(writer, ref, snap.to_dict())
            writer.delete(ref)

    async def _read_text(self, ref: Any) -> Optional[Tuple[Dict[str, Any], Optional[str]]]:
        """`(document, text)` of a single text document, read again when a replace overtook the read; None when the
        document does not exist; text None when its chunks kept vanishing."""
        for _ in range(_READ_ATTEMPTS):
            snap = await ref.get()
            if not snap.exists:
                return None
            data = snap.to_dict()
            text = await self._text_of(ref, data)
            if text is not None:
                return data, text
        logger.warning("[ProjectStore] %s: overtaken on every read", ref.id)
        return data, None

    # ------------------------------------------------------------------------------------------------ the record

    async def create_project(self, project: Project, state_snapshot: str = "") -> bool:
        _check_size("state snapshot", state_snapshot)
        ref = self._ref(project.user_id, project.slug)
        generation = project.session.generation

        async def _create(transaction: Any) -> bool:
            if (await self._read_record(ref, transaction)).exists:
                return False
            transaction.create(ref, _record_doc(project))
            self._put_text(transaction, self._snapshot_ref(ref), {"generation": generation, "baseline": []},
                           state_snapshot, str(generation), old=None)
            return True

        created: bool = await run_transaction(self._db, _create, what="project create project")
        if not created:
            logger.info("[ProjectStore] %s exists; create refused", project.record_id)
        return created

    async def get_project(self, user_id: str, slug: str) -> Optional[Project]:
        snap = await self._ref(user_id, slug).get()
        return Project(**snap.to_dict()) if snap.exists else None

    async def list_projects(self, user_id: str) -> List[Project]:
        query = self._db.collection(self._collection).where(filter=FieldFilter("user_id", "==", user_id))
        projects = [Project(**snap.to_dict()) async for snap in query.stream()]
        return sorted(projects, key=lambda p: (p.created_at, p.slug))

    async def attach_module(self, user_id: str, slug: str, module: AttachedModule, *,
                            expected_count: int) -> ModuleAttach:
        ref = self._ref(user_id, slug)

        async def _attach(transaction: Any) -> ModuleAttach:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return ModuleAttach.NO_PROJECT
            data = snap.to_dict()
            if data.get("pending_fold_id") is not None:
                return ModuleAttach.FOLD_PENDING
            modules = list(data.get("modules") or [])
            if len(modules) != expected_count:
                return ModuleAttach.CHANGED
            transaction.update(ref, {"modules": modules + [module.model_dump()]})
            return ModuleAttach.ATTACHED

        outcome: ModuleAttach = await run_transaction(self._db, _attach, what="project attach module")
        logger.info("[ProjectStore] %s attach %s: %s", project_record_id(user_id, slug), module.name, outcome.value)
        return outcome

    async def _update(self, user_id: str, slug: str, changes: Dict[str, Any]) -> bool:
        try:
            await self._ref(user_id, slug).update(changes)
        except NotFound:
            return False
        return True

    async def set_bound_channel(self, user_id: str, slug: str, channel_id: Optional[str]) -> bool:
        return await self._update(user_id, slug, {"bound_channel": channel_id})

    async def detach_module(self, user_id: str, slug: str, module: AttachedModule, *,
                            expected: Sequence[AttachedModule]) -> ModuleDetach:
        ref = self._ref(user_id, slug)
        wanted = [m.model_dump() for m in expected]
        target = module.model_dump()

        async def _detach(transaction: Any) -> ModuleDetach:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return ModuleDetach.NO_PROJECT
            data = snap.to_dict()
            if data.get("pending_fold_id") is not None:
                return ModuleDetach.FOLD_PENDING
            modules = [AttachedModule(**m).model_dump() for m in data.get("modules") or []]
            if modules != wanted or target not in modules:
                return ModuleDetach.CHANGED
            modules.remove(target)
            transaction.update(ref, {"modules": modules})
            return ModuleDetach.DETACHED

        outcome: ModuleDetach = await run_transaction(self._db, _detach, what="project detach module")
        logger.info("[ProjectStore] %s detach %s: %s", project_record_id(user_id, slug), module.name, outcome.value)
        return outcome

    async def archive_project(self, user_id: str, slug: str, archive: ProjectArchive) -> ProjectArchiving:
        ref = self._ref(user_id, slug)

        async def _archive(transaction: Any) -> ProjectArchiving:
            snap = await self._read_record(ref, transaction)
            prefix_ref = self._prefix_ref(ref)
            prefix = await prefix_ref.get(transaction=transaction)
            if not snap.exists:
                return ProjectArchiving.NO_PROJECT
            data = snap.to_dict()
            if data.get("archived"):
                return ProjectArchiving.ALREADY_ARCHIVED
            if data.get("pending_fold_id") is not None:
                return ProjectArchiving.FOLD_PENDING
            transaction.update(ref, {"archived": archive.model_dump()})
            # A closed project runs no Smart request: its prefix (it holds the generation key) goes with the close; a
            # reopened project builds a new one on its first request. The owner frame stays for the closing fold,
            # which re-sends it; that fold's cut deletes it (`commit_cut`).
            self._delete_frame(transaction, prefix_ref, prefix)
            return ProjectArchiving.ARCHIVED

        outcome: ProjectArchiving = await run_transaction(self._db, _archive, what="project archive project")
        logger.info("[ProjectStore] %s close as %s: %s", project_record_id(user_id, slug), archive.outcome,
                    outcome.value)
        return outcome

    async def reopen_project(self, user_id: str, slug: str) -> Optional[ProjectArchive]:
        ref = self._ref(user_id, slug)

        async def _reopen(transaction: Any) -> Optional[ProjectArchive]:
            snap = await self._read_record(ref, transaction)
            stored = snap.to_dict().get("archived") if snap.exists else None
            if not stored:
                return None
            transaction.update(ref, {"archived": None})
            return ProjectArchive(**stored)

        cleared: Optional[ProjectArchive] = await run_transaction(self._db, _reopen, what="project reopen project")
        logger.info("[ProjectStore] %s reopen: %s", project_record_id(user_id, slug),
                    "reopened" if cleared is not None else "not closed")
        return cleared

    async def set_names(self, user_id: str, slug: str, title: str, aliases: Sequence[str], *,
                        expected_title: Optional[str], expected_aliases: Sequence[str],
                        description: Optional[str] = None, expected_description: Optional[str] = None) -> NamesChange:
        ref = self._ref(user_id, slug)

        async def _set(transaction: Any) -> NamesChange:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return NamesChange.NO_PROJECT
            data = snap.to_dict()
            if data.get("archived"):
                return NamesChange.ARCHIVED
            stored = (data.get("title"), list(data.get("aliases") or []), data.get("description"))
            if stored != (expected_title, list(expected_aliases), expected_description):
                return NamesChange.CHANGED
            transaction.update(ref, {"title": title, "aliases": list(aliases), "description": description})
            return NamesChange.SET

        outcome: NamesChange = await run_transaction(self._db, _set, what="project set names")
        logger.info("[ProjectStore] %s names: %s", project_record_id(user_id, slug), outcome.value)
        return outcome

    async def append_mode(self, user_id: str, slug: str, entry: ProjectModeEntry, *,
                          expected_current: Optional[str]) -> ModeChange:
        ref = self._ref(user_id, slug)

        async def _append(transaction: Any) -> ModeChange:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return ModeChange.NO_PROJECT
            data = snap.to_dict()
            if data.get("archived"):
                return ModeChange.ARCHIVED
            if MODES[entry.mode].type.value != data.get("template"):
                return ModeChange.WRONG_TYPE
            stored = list(data.get("modes") or [])
            if (stored[-1]["mode"] if stored else None) != expected_current:
                return ModeChange.CHANGED
            transaction.update(ref, {"modes": [*stored, entry.model_dump(mode="python")]})
            return ModeChange.SET

        outcome: ModeChange = await run_transaction(self._db, _append, what="project append mode")
        logger.info("[ProjectStore] %s mode %s: %s", project_record_id(user_id, slug), entry.mode, outcome.value)
        return outcome

    async def change_structure(self, user_id: str, slug: str, change: StructureChange) -> StructureOutcome:
        ref = self._ref(user_id, slug)
        record_id = project_record_id(user_id, slug)
        who = change.proposal or "command"

        async def _change(transaction: Any) -> StructureOutcome:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return StructureOutcome.NO_PROJECT
            data = snap.to_dict()
            if data.get("archived"):
                return StructureOutcome.ARCHIVED
            project = Project(**data)
            if change.proposal is not None and any(e.proposal == change.proposal for e in project.structure):
                return StructureOutcome.ALREADY
            if change.expected_digest is not None and change.expected_digest != children_digest(project):
                return StructureOutcome.CHANGED
            for sid, expected in change.expected_modes.items():
                child = project.subproject(sid)
                if child is None or child.mode != expected:
                    return StructureOutcome.CHANGED
            try:
                children = [child.model_dump() for child in project.subprojects]
                by_id = {child["id"]: child for child in children}
                children.extend(child.model_dump() for child in change.opens)
                by_id.update({child["id"]: child for child in children})
                for sid, close in change.closes.items():
                    by_id[sid]["closed"] = close.model_dump()
                for sid, entry in change.modes.items():
                    by_id[sid]["modes"] = [*by_id[sid]["modes"], entry.model_dump()]
                for sid, (title, aliases, description) in change.names.items():
                    by_id[sid].update(title=title, aliases=list(aliases), description=description)
                events = [*(event.model_dump() for event in project.structure),
                          *(event.model_dump() for event in change.events)]
                rebuilt = Project(**{**data, "subprojects": children, "structure": events})
            except (ValueError, KeyError) as exc:
                logger.warning("[ProjectStore] %s structure %s: refused: %s", record_id, who, exc)
                return StructureOutcome.REFUSED
            transaction.update(ref, {"subprojects": [c.model_dump(mode="python") for c in rebuilt.subprojects],
                                     "structure": [{**e.model_dump(mode="python"), "kind": e.kind.value}
                                                   for e in rebuilt.structure]})
            return StructureOutcome.APPLIED

        outcome: StructureOutcome = await run_transaction(self._db, _change, what="project change structure")
        logger.info("[ProjectStore] %s structure %s: %s", record_id, who, outcome.value)
        return outcome

    async def set_execution(self, user_id: str, slug: str, setting: ProjectExecutionSetting) -> bool:
        return await self._update(user_id, slug, {"execution": _execution_doc(setting), "pending_execution": None})

    async def set_pending_execution(self, user_id: str, slug: str, setting: ProjectExecutionSetting) -> bool:
        return await self._update(user_id, slug, {"pending_execution": _execution_doc(setting)})

    async def apply_pending_execution(self, user_id: str, slug: str) -> Optional[ProjectExecutionSetting]:
        return await self._take_pending_execution(user_id, slug, apply=True)

    async def drop_pending_execution(self, user_id: str, slug: str) -> Optional[ProjectExecutionSetting]:
        return await self._take_pending_execution(user_id, slug, apply=False)

    async def _take_pending_execution(self, user_id: str, slug: str, *,
                                      apply: bool) -> Optional[ProjectExecutionSetting]:
        ref = self._ref(user_id, slug)

        async def _take(transaction: Any) -> Optional[ProjectExecutionSetting]:
            snap = await self._read_record(ref, transaction)
            pending = snap.to_dict().get("pending_execution") if snap.exists else None
            if not pending:
                return None
            setting = ProjectExecutionSetting(**pending)
            changes: Dict[str, Any] = {"pending_execution": None}
            if apply:
                changes["execution"] = _execution_doc(setting)
            transaction.update(ref, changes)
            return setting

        taken: Optional[ProjectExecutionSetting] = await run_transaction(self._db, _take, what="project take pending execution")
        return taken

    async def clear_turn_note(self, user_id: str, slug: str, cleared_at: datetime) -> bool:
        ref = self._ref(user_id, slug)

        async def _clear(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return False
            transaction.update(ref, {"turn_note": None, "session.note_cleared_at": cleared_at})
            return True

        cleared: bool = await run_transaction(self._db, _clear, what="project clear turn note")
        return cleared

    async def keep_silent_note(self, user_id: str, slug: str, note: ReplyNote, run_started_at: datetime) -> bool:
        ref = self._ref(user_id, slug)
        kept_at = self._silent_note_ref(ref)

        async def _keep(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            held = await kept_at.get(transaction=transaction)
            if not snap.exists or _before_clear(snap.to_dict(), run_started_at):
                return False
            kept = note_after_silence(_stored_note(snap.to_dict().get("turn_note")), _stored_note(held.to_dict()), note,
                                      run_started_at)
            if kept is None:
                return False
            transaction.set(kept_at, kept.model_dump())
            return True

        written: bool = await run_transaction(self._db, _keep, what="project keep silent note")
        return written

    async def silent_note(self, user_id: str, slug: str) -> Optional[TurnNote]:
        return _stored_note((await self._silent_note_ref(self._ref(user_id, slug)).get()).to_dict())

    async def mark_owner_turn_started(self, user_id: str, slug: str, started_at: datetime) -> bool:
        ref = self._ref(user_id, slug)

        async def _mark(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return False
            stored = _state(snap).last_owner_turn_started_at
            if stored is None or started_at > stored:
                transaction.update(ref, {"session.last_owner_turn_started_at": started_at})
            return True

        marked: bool = await run_transaction(self._db, _mark, what="project mark owner turn started")
        return marked

    # ------------------------------------------------------------------------------------------------ turns

    async def append_turn(self, user_id: str, slug: str, draft: ProjectTurnDraft,
                          turn_id: str, note: Optional[ReplyNote] = None,
                          run_started_at: Optional[datetime] = None, hints: str = "") -> Optional[ProjectTurn]:
        if not turn_id or not turn_id.strip():
            raise ValueError("a project turn needs the caller's turn id (an empty id would merge every later append)")
        if (note is not None and run_started_at is None) or (run_started_at is not None
                                                             and draft.kind is TurnKind.MEMBER):
            # The note is never a reason to fail the turn: a caller's slip stores the turn and leaves the note alone.
            logger.warning("[ProjectStore] turn %s: note %s, run start %s on a %s turn; the turn note is left as it is",
                           _digest(turn_id)[:8], "given" if note is not None else "none",
                           "given" if run_started_at is not None else "none", draft.kind.value)
            note, run_started_at = None, None
        content = self._turn_content(draft)
        if draft.native is not None and len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
            # The native items are a cache optimisation, never a reason to refuse the turn: it is stored as text, and the
            # history replays it as text (NATIVE_TURN_HISTORY_RFC §4.2).
            logger.warning("[ProjectStore] turn %s: %d bytes with its native items, over %d; stored as text only",
                           _digest(turn_id)[:8], len(content.encode("utf-8")), MAX_CONTENT_BYTES)
            draft = draft.model_copy(update={"native": None})
            content = self._turn_content(draft)
        _check_size("turn", content)
        if hints and len(content.encode("utf-8")) + len(hints.encode("utf-8")) > MAX_CONTENT_BYTES:
            logger.warning("[ProjectStore] turn %s: no room for its hints beside it; stored without them",
                           _digest(turn_id)[:8])
            hints = ""
        ref = self._ref(user_id, slug)
        marker = ref.collection(_TURN_IDS).document(_digest(turn_id))

        async def _append(transaction: Any) -> Tuple[Optional[ProjectTurn], Optional[int]]:
            snap = await self._read_record(ref, transaction)
            seen = await marker.get(transaction=transaction)
            if not snap.exists:
                return None, None
            if seen.exists:
                return None, int(seen.to_dict()["seq"])
            state = _state(snap)
            fields = draft.model_dump()
            if draft.history_mark is not None and draft.history_mark < state.active_from_seq:
                # The owner's request read an earlier generation's history: a fold cut ran meanwhile. Its mark would
                # sort it before the turns the cut kept, so it keeps its seq's place, after every current turn.
                fields["history_mark"] = None
            turn = ProjectTurn(**fields, seq=state.next_seq, turn_id=turn_id)
            changes: Dict[str, Any] = {"session.next_seq": turn.seq + 1}
            finished = state.last_finished_owner_turn_started_at
            if turn.kind is TurnKind.OWNER and turn.started_at is not None and (
                    finished is None or turn.started_at > finished):
                changes["session.last_finished_owner_turn_started_at"] = turn.started_at
                changes["session.last_owner_seq"] = turn.seq
            if run_started_at is not None:
                changes.update(_note_changes(snap.to_dict(), turn, note, run_started_at))
            transaction.update(ref, changes)
            transaction.create(marker, {"turn_id": turn_id, "seq": turn.seq})
            self._put_text(transaction, self._turn_ref(ref, turn.seq), _turn_meta(turn), content, _TURN_VERSION,
                           old=None, create=True)
            if hints:
                self._put_text(transaction, self._hints_ref(ref, turn.seq), {"seq": turn.seq}, hints, _TURN_VERSION,
                               old=None)
            return turn, None

        turn, stored_seq = await run_transaction(self._db, _append, what="project append turn")
        if stored_seq is not None:
            logger.info("[ProjectStore] %s: turn %s already stored as %d", ref.id, _digest(turn_id)[:8], stored_seq)
            found = await self.load_turns(user_id, slug, [stored_seq])
            return found[0] if found else ProjectTurn(**draft.model_dump(), seq=stored_seq, turn_id=turn_id)
        if turn is None:
            logger.error("[ProjectStore] append to missing project %s refused", project_record_id(user_id, slug))
        return turn

    @staticmethod
    def _turn_content(draft: ProjectTurnDraft) -> str:
        """The turn's content document: its texts, and its native items when it keeps them."""
        fields: Dict[str, Any] = {k: getattr(draft, k) for k in _TURN_CONTENT}
        if draft.native is not None:
            fields[_NATIVE] = draft.native.model_dump(mode="json")
        return json.dumps(fields, ensure_ascii=False)

    async def load_turns(self, user_id: str, slug: str, seqs: Sequence[int]) -> List[ProjectTurn]:
        if not seqs:
            return []
        ref = self._ref(user_id, slug)
        refs = [self._turn_ref(ref, seq) for seq in sorted(set(seqs))]
        turns: List[ProjectTurn] = []
        async for snap in self._db.get_all(refs):
            if not snap.exists:
                continue
            data = snap.to_dict()
            text = await self._text_of(snap.reference, data)
            if text is None:        # its chunks went with a delete that is under way: the turn is leaving
                logger.info("[ProjectStore] %s: turn %s is being deleted; skipped", ref.id, snap.id)
                continue
            meta = {k: v for k, v in data.items() if k not in ("chunks", "payload", "version")}
            turns.append(ProjectTurn(**meta, **json.loads(text)))
        return sorted(turns, key=lambda t: t.seq)

    async def load_turn_hints(self, user_id: str, slug: str, seqs: Sequence[int]) -> Dict[int, str]:
        if not seqs:
            return {}
        ref = self._ref(user_id, slug)
        found: Dict[int, str] = {}
        async for snap in self._db.get_all([self._hints_ref(ref, seq) for seq in sorted(set(seqs))]):
            if not snap.exists:
                continue
            data = snap.to_dict()
            text = await self._text_of(snap.reference, data)
            if text:                # None: its chunks went with a delete that is under way, the turn is leaving
                found[int(data["seq"])] = text
        return found

    async def load_session(self, user_id: str, slug: str) -> Optional[ProjectSession]:
        ref = self._ref(user_id, slug)
        whole = False
        for attempt in range(1, _READ_ATTEMPTS + 1):
            project = await self.get_project(user_id, slug)
            if project is None:
                return None
            seqs = project.session.current_seqs()
            turns = await self.load_turns(user_id, slug, seqs)
            snapshot = await self._read_text(self._snapshot_ref(ref))
            snapshot_ok = snapshot is not None and snapshot[1] is not None \
                and snapshot[0].get("generation") == project.session.generation
            whole = len(turns) == len(seqs) and snapshot_ok
            if whole:
                break
            # A fold committed between the record read and these reads: its folded turns or its snapshot moved on.
            logger.warning("[ProjectStore] %s: read %d overtaken (%d of %d turns, snapshot %s)", ref.id, attempt,
                           len(turns), len(seqs), "current" if snapshot_ok else "stale")
        if not whole:
            logger.error("[ProjectStore] %s: every session read was overtaken by a fold", ref.id)
            raise ProjectSessionOvertaken(f"project session {ref.id} kept changing while it was read")
        text = snapshot[1] if snapshot is not None else ""
        children: Dict[str, str] = {}
        for child in project.subprojects:
            read = await self._read_text(self._child_snapshot_ref(ref, child.id))
            if read is not None and read[1] is not None and read[0].get("generation") == project.session.generation:
                children[child.id] = read[1]
        return ProjectSession(project=project, turns=turns, state_snapshot=text or "", subproject_snapshots=children)

    async def get_state_snapshot(self, user_id: str, slug: str) -> Optional[str]:
        read = await self._read_text(self._snapshot_ref(self._ref(user_id, slug)))
        if read is None:
            return None if await self.get_project(user_id, slug) is None else ""
        return read[1] or ""

    async def replace_state_snapshot(self, user_id: str, slug: str,
                                     edit: Callable[[str], Optional[str]]) -> SnapshotReplace:
        ref = self._ref(user_id, slug)
        snapshot_ref = self._snapshot_ref(ref)

        async def _replace(transaction: Any) -> SnapshotReplace:
            snap = await self._read_record(ref, transaction)
            if not snap.exists:
                return SnapshotReplace.NO_PROJECT
            if snap.to_dict().get("pending_fold_id") is not None:
                return SnapshotReplace.FOLD_PENDING
            state = _state(snap)
            doc = await snapshot_ref.get(transaction=transaction)
            old = doc.to_dict() if doc.exists else None
            if old is None or old.get("generation") != state.generation:
                return SnapshotReplace.NOT_APPLIED
            text = await self._text_of(snapshot_ref, old)     # a version's chunks never change: read outside it
            new = edit(text) if text is not None else None
            if new is None:
                return SnapshotReplace.NOT_APPLIED
            _check_size("state snapshot", new)
            revision = state.snapshot_revision + 1
            transaction.update(ref, {"session.snapshot_revision": revision})
            self._put_text(transaction, snapshot_ref, {"generation": state.generation,
                                                       "baseline": list(old.get("baseline") or [])},
                           new, f"{state.generation}r{revision}", old=old)
            return SnapshotReplace.REPLACED

        outcome: SnapshotReplace = await run_transaction(self._db, _replace, what="project replace state snapshot")
        logger.info("[ProjectStore] %s snapshot replace: %s", project_record_id(user_id, slug), outcome.value)
        return outcome

    async def delete_turns(self, user_id: str, slug: str, seqs: Sequence[int], *, hints: bool = False) -> List[int]:
        """Not transactional, and safe without it: a seq below the `next_seq` read and outside the current generation
        read has left the session for good (`active_from_seq` only moves forward, a cut keeps only current turns, and an
        append only allocates at or past `next_seq`), so no later commit can make it live again."""
        project = await self.get_project(user_id, slug)
        if project is None or not seqs:
            return []
        current = set(project.session.current_seqs())
        allowed = sorted(s for s in set(seqs) if s < project.session.next_seq and s not in current)
        refused = sorted(set(seqs) - set(allowed))
        if refused:
            logger.warning("[ProjectStore] %s: delete of live or unallocated turns %s refused", project.record_id,
                           refused)
        if not allowed:
            return []
        ref = self._ref(user_id, slug)
        found = [snap async for snap in self._db.get_all([self._turn_ref(ref, s) for s in allowed]) if snap.exists]
        deleted: List[int] = []
        beside = {snap.id: snap async for snap in self._db.get_all([self._hints_ref(ref, s) for s in allowed])
                  if snap.exists} if hints else {}
        for snap in found:      # one batch per turn: a turn, its hints and their chunks go together, within the batch write limit
            data = snap.to_dict()
            batch = self._db.batch()
            for doc in (snap, beside.get(snap.id)):
                if doc is not None:
                    self._delete_chunks(batch, doc.reference, doc.to_dict())
                    batch.delete(doc.reference)
            await batch.commit()
            deleted.append(int(data["seq"]))
        return sorted(deleted)

    # ------------------------------------------------------------------------------------------------ fold

    async def save_pending_fold(self, user_id: str, slug: str, fold: PendingFold) -> Optional[PendingFold]:
        content = json.dumps({"output": fold.output, "log_lines": list(fold.log_lines),
                              "awaiting_answers_shown": list(fold.awaiting_answers_shown),
                              "modes_through": fold.modes_through,
                              "structure_through": fold.structure_through,
                              "subprojects_folded": dict(fold.subprojects_folded)}, ensure_ascii=False)
        _check_size("fold output", content)
        ref = self._ref(user_id, slug)
        fold_ref = self._fold_ref(ref)
        meta = {**fold.model_dump(include=set(_FOLD_META)),
                "run_inputs": [{"path": p, "generation": g} for p, g in sorted(fold.run_inputs.items())],
                "note_paths": sorted(set(fold.note_paths)), "path_docs": []}

        async def _save(transaction: Any) -> str:
            snap = await self._read_record(ref, transaction)
            old = await fold_ref.get(transaction=transaction)
            if not snap.exists:
                return "missing"
            if _state(snap).generation != fold.generation:
                return "generation"
            if snap.to_dict().get("archived") and not fold.closing:
                return "archived"       # a fold whose call began before the owner's close; the close's fold folds
            if snap.to_dict().get("pending_fold_id") is not None:
                return "lost"
            # An impossible range would win the generation and make every cut of it raise; refused before it is stored.
            # A range valid now stays valid for the generation: next_seq and the current turns only grow until the cut.
            _check_cut(_state(snap), fold.active_from_seq, fold.kept_seqs)
            old_data = old.to_dict() if old.exists else None
            transaction.update(ref, {"pending_fold_id": fold.fold_id})
            self._put_text(transaction, fold_ref, meta, content, _digest(fold.fold_id), old=old_data)
            for path in (old_data or {}).get("path_docs") or []:     # records a removed fold left behind
                transaction.delete(self._path_ref(ref, path))
            for name in (old_data or {}).get("request_docs") or []:
                transaction.delete(self._request_ref(ref, name))
            return "stored"

        outcome: str = await run_transaction(self._db, _save, what="project save pending fold")
        if outcome == "stored":
            return fold.model_copy(update={"paths": {}})
        if outcome == "lost":
            stored = await self.get_pending_fold(user_id, slug)
            if stored is not None and stored.generation == fold.generation:
                logger.info("[ProjectStore] %s: fold %s yields to the stored fold %s", ref.id, fold.fold_id,
                            stored.fold_id)
                return stored
            outcome = "generation"      # the stored fold committed its cut meanwhile
        logger.info("[ProjectStore] %s: pending fold %s refused (%s)", ref.id, fold.fold_id, outcome)
        return None

    async def get_pending_fold(self, user_id: str, slug: str) -> Optional[PendingFold]:
        ref = self._ref(user_id, slug)
        read = await self._read_text(self._fold_ref(ref))
        if read is None or read[1] is None:     # none, or removed by a cut while it was read
            return None
        data, text = read
        body = json.loads(text)
        paths: Dict[str, FoldPathRecord] = {}
        listed = list(data.get("path_docs") or [])
        if listed:
            async for snap in self._db.get_all([self._path_ref(ref, p) for p in listed]):
                if snap.exists:
                    record = snap.to_dict()
                    paths[record["path"]] = _path_record(record)
        return PendingFold(**{k: data[k] for k in _FOLD_META if k in data}, output=body["output"],
                           log_lines=list(body.get("log_lines") or []),
                           awaiting_answers_shown=list(body.get("awaiting_answers_shown") or []),
                           modes_through=body.get("modes_through"),
                           structure_through=body.get("structure_through"),
                           subprojects_folded=dict(body.get("subprojects_folded") or {}),
                           run_inputs={i["path"]: int(i["generation"]) for i in data.get("run_inputs") or []},
                           note_paths=list(data.get("note_paths") or []), paths=paths)

    async def record_fold_path(self, user_id: str, slug: str, fold_id: str, path: str, *,
                               landed_generation: Optional[int] = None, skipped: bool = False,
                               extra_log_lines: Optional[List[str]] = None,
                               warning: Optional[str] = None) -> bool:
        ref = self._ref(user_id, slug)
        fold_ref, path_ref = self._fold_ref(ref), self._path_ref(ref, path)
        changes: Dict[str, Any] = {}
        if landed_generation is not None:
            changes["landed_generation"] = landed_generation
        if skipped:
            changes["skipped"] = True
        if extra_log_lines is not None:
            changes["extra_log_lines"] = list(extra_log_lines)
        if warning is not None:
            changes["warning"] = warning

        async def _record(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            fold = await fold_ref.get(transaction=transaction)
            old = await path_ref.get(transaction=transaction)
            if not snap.exists or snap.to_dict().get("pending_fold_id") != fold_id or not fold.exists \
                    or fold.to_dict().get("fold_id") != fold_id:
                return False
            stored = _path_record(old.to_dict()) if old.exists else FoldPathRecord()
            transaction.set(path_ref, {**stored.model_dump(), **changes, "path": path})
            listed = list(fold.to_dict().get("path_docs") or [])
            if path not in listed:
                transaction.update(fold_ref, {"path_docs": sorted({*listed, path})})
            return True

        recorded: bool = await run_transaction(self._db, _record, what="project record fold path")
        if not recorded:
            logger.info("[ProjectStore] %s: path record of fold %s refused (not the pending fold)", ref.id, fold_id)
        return recorded

    async def _pending_in(self, transaction: Any, ref: Any, fold_id: str) -> Optional[Dict[str, Any]]:
        """The document of the pending fold, read in the transaction; None when `fold_id` is not the pending one."""
        snap = await self._read_record(ref, transaction)
        fold = await self._fold_ref(ref).get(transaction=transaction)
        if not snap.exists or snap.to_dict().get("pending_fold_id") != fold_id or not fold.exists:
            return None
        data: Dict[str, Any] = fold.to_dict()
        return data if data.get("fold_id") == fold_id else None

    async def fold_requests(self, user_id: str, slug: str, fold_id: str, name: str) -> Tuple[AskedRequest, ...]:
        ref = self._ref(user_id, slug)
        fold = await self._fold_ref(ref).get()
        data = fold.to_dict() if fold.exists else {}
        listed = [doc for doc in data.get("request_docs") or [] if doc.rpartition(".")[0] == name]
        if data.get("fold_id") != fold_id or not listed:
            return ()
        found: Dict[int, AskedRequest] = {}
        async for snap in self._db.get_all([self._request_ref(ref, doc) for doc in listed]):
            if snap.exists:
                held = snap.to_dict()
                answer = held.get("answer")
                found[int(snap.id.rpartition(".")[2])] = AskedRequest(
                    PassRequest(held["text"], held["name"], json.loads(held["given"])), bool(held["settled"]),
                    json.loads(answer) if answer is not None else None)
        return tuple(found[place] for place in sorted(found))

    async def save_fold_requests(self, user_id: str, slug: str, fold_id: str, name: str,
                                 requests: Sequence[PassRequest]) -> bool:
        ref = self._ref(user_id, slug)
        docs = [f"{name}.{place}" for place in range(len(requests))]

        async def _save(transaction: Any) -> bool:
            data = await self._pending_in(transaction, ref, fold_id)
            if data is None:
                return False
            listed = list(data.get("request_docs") or [])
            if any(doc.rpartition(".")[0] == name for doc in listed):
                return True
            for doc, request in zip(docs, requests):
                transaction.set(self._request_ref(ref, doc), {
                    "text": request.text, "name": request.name, "given": json.dumps(dict(request.given), ensure_ascii=False),
                    "settled": False, "answer": None})
            transaction.update(self._fold_ref(ref), {"request_docs": [*listed, *docs]})
            return True

        saved: bool = await run_transaction(self._db, _save, what="project save fold requests")
        return saved

    async def settle_fold_request(self, user_id: str, slug: str, fold_id: str, name: str, place: int,
                                  answer: Optional[Mapping[str, Any]]) -> bool:
        ref = self._ref(user_id, slug)

        async def _settle(transaction: Any) -> bool:
            data = await self._pending_in(transaction, ref, fold_id)
            if data is None or f"{name}.{place}" not in (data.get("request_docs") or []):
                return False
            transaction.update(self._request_ref(ref, f"{name}.{place}"), {
                "settled": True, "answer": json.dumps(dict(answer), ensure_ascii=False) if answer is not None else None})
            return True

        settled: bool = await run_transaction(self._db, _settle, what="project settle fold request")
        return settled

    async def claim_fold_notice(self, user_id: str, slug: str, fold_id: str, kind: str) -> bool:
        ref = self._ref(user_id, slug)
        fold_ref = self._fold_ref(ref)

        async def _claim(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            fold = await fold_ref.get(transaction=transaction)
            if not snap.exists or snap.to_dict().get("pending_fold_id") != fold_id or not fold.exists \
                    or fold.to_dict().get("fold_id") != fold_id:
                return False
            claimed = list(fold.to_dict().get("notices") or [])
            if kind in claimed:
                return False
            transaction.update(fold_ref, {"notices": sorted({*claimed, kind})})
            return True

        claimed_now: bool = await run_transaction(self._db, _claim, what="project claim fold notice")
        return claimed_now

    async def claim_blocked_notice(self, user_id: str, slug: str, generation: int, kind: str) -> bool:
        ref = self._ref(user_id, slug)
        notices_ref = self._blocked_ref(ref)

        async def _claim(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            notices = await notices_ref.get(transaction=transaction)
            if not snap.exists or _state(snap).generation != generation:
                return False
            stored = notices.to_dict() if notices.exists else {}
            claimed = list(stored.get("kinds") or []) if stored.get("generation") == generation else []
            if kind in claimed:
                return False
            transaction.set(notices_ref, {"generation": generation, "kinds": sorted({*claimed, kind})})
            return True

        claimed_now: bool = await run_transaction(self._db, _claim, what="project claim blocked notice")
        return claimed_now

    async def abandon_pending_fold(self, user_id: str, slug: str, fold_id: str) -> bool:
        ref = self._ref(user_id, slug)
        fold_ref = self._fold_ref(ref)

        async def _abandon(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            fold = await fold_ref.get(transaction=transaction)
            listed = list((fold.to_dict() or {}).get("path_docs") or []) if fold.exists else []
            records = [await self._path_ref(ref, p).get(transaction=transaction) for p in listed]
            if not snap.exists or snap.to_dict().get("pending_fold_id") != fold_id or not fold.exists:
                return False
            if any(r.exists and _path_record(r.to_dict()).applied for r in records):
                return False
            transaction.update(ref, {"pending_fold_id": None})
            self._delete_fold(transaction, ref, fold_ref, fold.to_dict())
            return True

        abandoned: bool = await run_transaction(self._db, _abandon, what="project abandon pending fold")
        logger.info("[ProjectStore] %s: abandon of fold %s %s", ref.id, fold_id, "done" if abandoned else "refused")
        return abandoned

    def _delete_fold(self, writer: Any, ref: Any, fold_ref: Any, data: Dict[str, Any]) -> None:
        """The pending fold's document, its chunks, its path records and its passes' requests (by its manifests: no query in
        a transaction)."""
        for path in data.get("path_docs") or []:
            writer.delete(self._path_ref(ref, path))
        for name in data.get("request_docs") or []:
            writer.delete(self._request_ref(ref, name))
        self._delete_chunks(writer, fold_ref, data)
        writer.delete(fold_ref)

    async def get_fold_baseline(self, user_id: str, slug: str) -> Optional[FoldBaseline]:
        ref = self._ref(user_id, slug)
        for attempt in range(1, _READ_ATTEMPTS + 1):
            project = await self.get_project(user_id, slug)
            if project is None:
                return None
            generation = project.session.generation
            snapshot = await self._snapshot_ref(ref).get()
            data = snapshot.to_dict() if snapshot.exists else {}
            if not snapshot.exists or data.get("generation") != generation:
                logger.warning("[ProjectStore] %s: baseline read %d overtaken (snapshot of another generation)",
                               ref.id, attempt)
                continue
            manifest = data.get("baseline")
            if manifest is None:
                if generation == 0:
                    return FoldBaseline(generation=0)
                logger.error("[ProjectStore] %s: generation %d has no registry baseline", ref.id, generation)
                return None
            texts = await self._baseline_texts(ref, manifest, generation)
            if texts is not None:
                return FoldBaseline(generation=generation, texts=texts)
            logger.warning("[ProjectStore] %s: baseline read %d overtaken or partial", ref.id, attempt)
        logger.error("[ProjectStore] %s: no complete registry baseline on any read", ref.id)
        return None

    async def _baseline_texts(self, ref: Any, manifest: Sequence[str], generation: int) -> Optional[Dict[str, str]]:
        """Every text of the manifest, each of `generation`; None when one is missing, of another generation, or kept
        vanishing while it was read."""
        texts: Dict[str, str] = {}
        for path in manifest:
            read = await self._read_text(self._baseline_ref(ref, path))
            if read is None or read[1] is None or read[0].get("generation") != generation \
                    or read[0].get("path") != path:
                return None
            texts[path] = read[1]
        return texts

    async def commit_cut(self, user_id: str, slug: str, cut: SessionCut) -> bool:
        child_snapshots = cut.subproject_snapshots
        _check_size("state snapshot and registry baseline", cut.state_snapshot, *cut.registry_baseline.values(),
                    *(child_snapshots or {}).values())
        ref = self._ref(user_id, slug)
        fold_ref, snapshot_ref = self._fold_ref(ref), self._snapshot_ref(ref)

        async def _commit(transaction: Any) -> bool:
            snap = await self._read_record(ref, transaction)
            child_ids = [c["id"] for c in (snap.to_dict() or {}).get("subprojects") or []] if snap.exists else []
            for sid in (child_snapshots or {}):
                if sid not in child_ids:
                    child_ids.append(sid)
            old_children = {sid: await self._child_snapshot_ref(ref, sid).get(transaction=transaction)
                            for sid in child_ids}
            fold = await fold_ref.get(transaction=transaction)
            snapshot = await snapshot_ref.get(transaction=transaction)
            old_manifest = list((snapshot.to_dict() or {}).get("baseline") or []) if snapshot.exists else []
            old_baseline = {p: await self._baseline_ref(ref, p).get(transaction=transaction) for p in old_manifest}
            frames = [(r, await r.get(transaction=transaction)) for r in (self._frame_ref(ref), self._prefix_ref(ref))]
            if not snap.exists:
                return False
            state = _state(snap)
            pending = snap.to_dict().get("pending_fold_id")
            if state.generation != cut.expected_generation or pending != cut.fold_id:
                logger.info("[ProjectStore] %s: cut of fold %s at generation %d refused (generation %d, pending %s)",
                            ref.id, cut.fold_id, cut.expected_generation, state.generation, pending)
                return False
            stored = fold.to_dict() if fold.exists else {}
            planned = (stored.get("active_from_seq"), sorted(set(stored.get("kept_seqs") or [])))
            if (cut.active_from_seq, sorted(set(cut.kept_seqs))) != planned:
                logger.warning("[ProjectStore] %s: cut of fold %s refused: range %s, %s differs from the stored %s, %s",
                               ref.id, cut.fold_id, cut.active_from_seq, sorted(set(cut.kept_seqs)), *planned)
                return False
            _check_cut(state, cut.active_from_seq, cut.kept_seqs)
            generation = state.generation + 1
            record: Dict[str, Any] = {
                "session.generation": generation,
                "session.generation_key": self._draw_key(),    # a new generation, a new provenance key (§5.3)
                "session.active_from_seq": cut.active_from_seq,
                "session.kept_seqs": sorted(set(cut.kept_seqs)),
                # Written by every cut, "" included, so a note never outlives the generation it was written for.
                "session.thread": cut.thread,
                "session.folded_at": cut.folded_at,
                # What raised the fold that cuts (`ProjectSessionState.cut_by`; None: not known), every cut writes it.
                "session.cut_by": cut.cut_by.value if cut.cut_by is not None else None,
                "pending_fold_id": None,
            }
            if cut.modes_logged is not None:
                record["session.modes_logged"] = cut.modes_logged
            if cut.structure_logged is not None:
                record["session.structure_logged"] = cut.structure_logged
            if cut.closed_folded:
                folded = set(cut.closed_folded)
                children = list(snap.to_dict().get("subprojects") or [])
                for child in children:
                    if child["id"] in folded and child.get("closed"):
                        child["closed"] = {**child["closed"], "folded": True}
                record["subprojects"] = children
            switch = snap.to_dict().get("pending_execution")
            if switch:          # a fresh model switch waited for this fold: the next generation runs on it
                record.update({"execution": _execution_doc(ProjectExecutionSetting(**switch)),
                               "pending_execution": None})
            transaction.update(ref, record)
            if fold.exists:
                self._delete_fold(transaction, ref, fold_ref, stored)
            if stored.get("closing"):
                # The closed project's last fold: no request re-sends a frame after it (a reopen stores new ones),
                # so both frames, which hold the generation key, go with its cut.
                for frame_ref, frame in frames:
                    self._delete_frame(transaction, frame_ref, frame)
            manifest = sorted(cut.registry_baseline)
            self._put_text(transaction, snapshot_ref, {"generation": generation, "baseline": manifest},
                           cut.state_snapshot, str(generation), old=snapshot.to_dict() if snapshot.exists else None)
            for path in manifest:
                old = old_baseline.get(path)
                self._put_text(transaction, self._baseline_ref(ref, path), {"path": path, "generation": generation},
                               cut.registry_baseline[path], str(generation),
                               old=old.to_dict() if old is not None and old.exists else None)
            for path, old in old_baseline.items():      # a registry the new baseline leaves out
                if path not in cut.registry_baseline and old.exists:
                    self._delete_chunks(transaction, self._baseline_ref(ref, path), old.to_dict())
                    transaction.delete(self._baseline_ref(ref, path))
            if child_snapshots is not None:
                for sid, old_doc in old_children.items():
                    old_data = old_doc.to_dict() if old_doc.exists else None
                    child_ref = self._child_snapshot_ref(ref, sid)
                    if sid in child_snapshots:
                        self._put_text(transaction, child_ref, {"generation": generation}, child_snapshots[sid],
                                       str(generation), old=old_data)
                    elif old_data is not None:
                        self._delete_chunks(transaction, child_ref, old_data)
                        transaction.delete(child_ref)
            return True

        committed: bool = await run_transaction(self._db, _commit, what="project commit cut")
        return committed

    async def save_request_frame(self, user_id: str, slug: str, frame: RequestFrame) -> bool:
        # The frame (its generation key included) is one JSON string: the export's strip_secrets cannot reach a key
        # inside it, so the frame must stay out of the user data export.
        content = json.dumps(frame.model_dump(exclude=set(_FRAME_META)), ensure_ascii=False)
        _check_size("request frame", content)
        ref = self._ref(user_id, slug)
        frame_ref = self._frame_ref(ref)

        async def _save(transaction: Any) -> bool:
            record = await self._read_record(ref, transaction)
            stored = await frame_ref.get(transaction=transaction)
            if not record.exists:
                return False
            old = stored.to_dict() if stored.exists else None
            if old is not None and int(old["owner_seq"]) >= frame.owner_seq:
                return False      # chunks are keyed by owner seq: one owner turn's frame is written once
            self._put_text(transaction, frame_ref, frame.model_dump(include=set(_FRAME_META)), content,
                           str(frame.owner_seq), old=old)
            return True

        saved: bool = await run_transaction(self._db, _save, what="project save request frame")
        return saved

    async def get_request_frame(self, user_id: str, slug: str) -> Optional[RequestFrame]:
        """Chunks are keyed by the frame's owner seq, written once and deleted by the next frame's save: a read sees
        one frame whole, or finds a chunk gone and reads the newer frame. No transaction: a read-write transaction
        would hold the frame against the turn path's save, and the fake models no read-only one."""
        frame_ref = self._frame_ref(self._ref(user_id, slug))
        read = await self._read_text(frame_ref)
        if read is None:
            return None
        data, text = read
        if text is None:
            logger.error("[ProjectStore] %s: frame replaced on every read", frame_ref.id)
            raise RuntimeError("the request frame kept changing while it was read")
        return RequestFrame(**{k: data[k] for k in _FRAME_META}, **json.loads(text))

    async def claim_prefix_frame(self, user_id: str, slug: str, frame: RequestFrame) -> Optional[RequestFrame]:
        # One JSON string, as the owner turn's frame: it stays out of the user data export (the generation key is in it).
        key = prefix_key(frame)
        content = json.dumps(frame.model_dump(exclude=set(_FRAME_META)), ensure_ascii=False)
        _check_size("prefix frame", content)
        ref = self._ref(user_id, slug)
        prefix_ref = self._prefix_ref(ref)

        async def _claim(transaction: Any) -> Optional[bool]:
            record = await self._read_record(ref, transaction)
            stored = await prefix_ref.get(transaction=transaction)
            if not record.exists:
                return None
            old = stored.to_dict() if stored.exists else None
            if old is not None and old.get(_PREFIX_KEY) == key:
                return False      # an earlier writer's prefix with this key: it stays, and the caller uses it
            # The chunks are keyed by the prefix key, so one key's text is written once per key change.
            self._put_text(transaction, prefix_ref, {**frame.model_dump(include=set(_FRAME_META)), _PREFIX_KEY: key},
                           content, "p" + _digest(key)[:16], old=old)
            return True

        written: Optional[bool] = await run_transaction(self._db, _claim, what="project claim prefix frame")
        if written is None:
            return None
        if written:
            return frame
        stored = await self.get_prefix_frame(user_id, slug)
        if stored is not None and prefix_key(stored) == key:
            return stored
        # Replaced by a writer of another key between the two reads: this request's own frame is its prefix.
        logger.info("[ProjectStore] %s: prefix replaced while it was read; the built one is used", ref.id)
        return frame

    async def get_prefix_frame(self, user_id: str, slug: str) -> Optional[RequestFrame]:
        read = await self._read_text(self._prefix_ref(self._ref(user_id, slug)))
        if read is None:
            return None
        data, text = read
        if text is None:
            logger.warning("[ProjectStore] prefix of %s:%s replaced on every read", user_id[:8], slug)
            return None
        return RequestFrame(**{k: data[k] for k in _FRAME_META}, **json.loads(text))

    # ------------------------------------------------------------------------------------------------ spend

    async def record(self, tag: ProjectBillingTag, cost_usd: float, day: date) -> None:
        """Lock-free, as the account's usage counters (`FirestoreAccountRepository.increment_account_usage`): every
        execution of a project turn flushes at once (a gathered batch of specialists), and a read-modify-write
        transaction would make them abort each other. Server-side increments in one merge write, no read; the
        document is created by the first one."""
        kind = tag.kind.value
        await self._spend_ref(self._ref(tag.user_id, tag.slug)).set({
            "total_usd": firestore.Increment(cost_usd),
            "by_kind": {kind: firestore.Increment(cost_usd)},
            "by_day": {day.isoformat(): {"total": firestore.Increment(cost_usd), kind: firestore.Increment(cost_usd)}},
        }, merge=True)

    async def get_spend(self, user_id: str, slug: str) -> Dict[date, DaySpend]:
        snap = await self._spend_ref(self._ref(user_id, slug)).get()
        if not snap.exists:
            return {}
        known = {kind.value: kind for kind in ProjectSpendKind}
        days: Dict[date, DaySpend] = {}
        for key, bucket in ((snap.to_dict() or {}).get("by_day") or {}).items():
            try:
                day = date.fromisoformat(key)
            except ValueError:
                logger.warning("[ProjectStore] %s:%s spend: day key %r is not a day; left out", user_id[:8], slug, key)
                continue
            bucket = bucket or {}
            days[day] = DaySpend(total=float(bucket.get("total") or 0.0),
                                 by_kind={known[k]: float(v or 0.0) for k, v in bucket.items() if k in known})
        return days


def _note_changes(record: Dict[str, Any], turn: ProjectTurn, note: Optional[ReplyNote],
                  run_started_at: datetime) -> Dict[str, Any]:
    """The record fields a run's stored turn changes (`ProjectStorePort.append_turn`), from the record read in the
    append's transaction: the latest note written whole (never for an unanswered owner turn: no reply was stored, so
    nothing was missed)."""
    changes: Dict[str, Any] = {}
    try:
        stored_note = TurnNote(**record["turn_note"]) if record.get("turn_note") else None
    except (ValidationError, TypeError) as e:
        # The note is never a reason to fail the turn: a stored value that does not read is left as it is.
        logger.warning("[ProjectStore] turn %d: the stored turn note does not read; left as it is: %s", turn.seq, e)
        return changes
    # A run that started before `$new` cleared the note writes none.
    if turn.unanswered is None and not _before_clear(record, run_started_at):
        updated = note_after_reply(stored_note, note, run_started_at)
        if updated is not None:
            changes["turn_note"] = updated.model_dump()
    return changes


def _stored_note(value: Optional[Dict[str, Any]]) -> Optional[TurnNote]:
    """A stored note, or None when there is none or it does not read: a note is a hint, never a reason to fail."""
    try:
        return TurnNote(**value) if value else None
    except (ValidationError, TypeError) as e:
        logger.warning("[ProjectStore] a stored note does not read; taken as none: %s", e)
        return None


def _before_clear(record: Dict[str, Any], run_started_at: datetime) -> bool:
    """Whether the run started before the owner's `$new` last cleared the project's notes."""
    cleared_at = (record.get("session") or {}).get("note_cleared_at")
    return isinstance(cleared_at, datetime) and _aware(run_started_at) < _aware(cleared_at)


def _aware(at: datetime) -> datetime:
    """A naive instant read as UTC (a stored mark is UTC)."""
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at


def _path_record(data: Dict[str, Any]) -> FoldPathRecord:
    """A stored path record (its `path` field aside)."""
    return FoldPathRecord(**{k: v for k, v in data.items() if k != "path"})


def _check_cut(state: ProjectSessionState, active_from_seq: int, kept_seqs: Sequence[int]) -> None:
    """A cut moves the start forward within the allocated seqs and keeps only turns of the current generation that
    fall before the new start; anything else is a fold defect, raised (nothing written). Checked when a fold's range
    is stored and again when it is cut."""
    if not state.active_from_seq <= active_from_seq <= state.next_seq:
        raise ValueError(f"cut start {active_from_seq} outside {state.active_from_seq}..{state.next_seq}")
    current = set(state.current_seqs())
    stray = sorted(s for s in kept_seqs if s not in current or s >= active_from_seq)
    if stray:
        raise ValueError(f"cut keeps turns outside the folded range: {stray}")


def _execution_doc(setting: ProjectExecutionSetting) -> Dict[str, Any]:
    """An execution setting as the record stores it (the tier by its value)."""
    return {**setting.model_dump(), "tier": setting.tier.value}
