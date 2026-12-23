"""`learner_record`'s writes and reads of a Learning project's words and topic blocks (COACHING_PLATFORM_RFC §6.2 row
29; decision `project_catalogue_tool.md`): the learner cases cut out of `WorkspaceService.catalogue_record` in P8,
unchanged. Learning's tool handler reaches it through hook 1 (`RunStart.handlers`), inside the run's workspace session
like every record tool; the host's workspace service no longer knows the tool.

Code builds each line (`learner_record_write`) and writes the registry under the generation it read, re-reading and
rebuilding once on a conflict. `due_today` answers with the round code computes now from the words file, told whether
the project is in its last stage (`project_mode`); `topic_map` the topics with each block's status computed from the
words; `send_sheet` the phrase sheet as a delivery item, on the owner's chat turn only. None of the three writes.

In a project whose course the run is bound to, the lesson's desk (`lesson_desk.py`, one per run, handed in with the
call) takes the op `lesson`, and is told of a word added in a lesson's run and of a lesson's sheet, once each is done:
what it says joins the answer, and its failure costs neither; it says which words the day's lessons hold for that sheet. Without it both behave as before, and the op is refused.
In a project whose type is a registered coaching type the plan of a lesson says how many new phrases it brings, so the
caller lifts the cap of three a block a day (`capped`), which every other Learning project keeps.

The write path, the retry, the file cap and the `[Workspace] op=learner_record` line are the workspace service's
(`WorkspaceService.catalogue_record`), repeated here because a service never imports another (REQ-ARCH-22): one line
per call, `path` the file written or read, `result` as there.

Public interface:
    WordsLedgerService(store, registry_template, project_mode)
        .learner_record(call, slug, tool, args, today, desk=None, capped=True) -> WorkspaceResult     never raises
        .word_ids(user_id, slug) -> the ids of the project's words
"""
import time
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Mapping, Optional, Tuple

from ....domain import project_catalogue_texts as record_texts
from ....domain.coaching_types.learning.learner_record_texts import (
    OP_ADD,
    OP_DUE_TODAY,
    OP_SEND_SHEET,
    OP_TOPIC_MAP,
    SHEET_EMPTY,
    SHEET_NOT_IN_CHAT,
    sheet_sent,
)
from ....domain.coaching_types.learning.learner_record_write import (
    due_today_result,
    learner_kind,
    send_sheet_result,
    topic_map_result,
    word_origin_for,
    write_learner_record,
)
from ....domain.coaching_types.learning.lesson_ops import LESSON_OP
from ....domain.coaching_types.learning.lesson_texts import REASON_NO_COURSE
from ....domain.coaching_types.learning.phrase_sheet import SheetPhrase, read_sheet_phrases, sheet_delivery_item
from ....domain.coaching_types.learning.topic_map import BLOCK_FIELD
from ....domain.coaching_types.learning.word_schedule import ORIGIN_LESSON
from ....domain.exceptions import WorkspaceConflict, WorkspaceRefused
from ....domain.project_catalogue_write import CHAT_ORIGIN, tool_registries
from ....domain.project_fold_inputs import project_file_path
from ....domain.project_registry import read_registry
from ....domain.project_template import LOG_FILE, LedgerFile, RegistryRole, TemplateOf
from ....domain.workspace import WorkspaceCall, WorkspaceResult, WorkspaceWriteMeta, check_file_size
from ....ports.workspace_store_port import WorkspaceStorePort
from ....utils.logger import logger

if TYPE_CHECKING:
    from .lesson_desk import LessonDesk

# A project's current mode, for the user (user_id, slug); None when it has none or there is no such project.
ProjectMode = Callable[[str, str], Awaitable[Optional[str]]]
_INDEPENDENT_MODE = "learning-independent"   # the last stage of a Learning project; due_today is told whether the project is in it
_PROJECTS = "projects"


@dataclass
class _LogFields:
    path: str
    result: str = "ok"
    nbytes: int = 0
    gen: str = "-"


class WordsLedgerService:
    """See the module docstring."""

    def __init__(self, store: WorkspaceStorePort, registry_template: TemplateOf,
                 project_mode: Optional[ProjectMode] = None) -> None:
        self._store = store
        # A project's composed template: the registries `learner_record` writes (its ledgers carry the tool).
        self._registry_template = registry_template
        # A project's current mode, read for a learning round's direction of asking. None → the default direction.
        self._project_mode = project_mode

    async def learner_record(self, call: WorkspaceCall, slug: str, tool: str, args: Mapping[str, Any],
                             today: date, desk: Optional["LessonDesk"] = None,
                             capped: bool = True) -> WorkspaceResult:
        """One `learner_record` call (`tool`) on the project `slug`, `today` the owner's day (or the day the run's
        records belong to), `desk` the run's lesson desk (None: no course is bound to it), `capped` whether a day brings
        at most three new phrases of a block. Never raises: a refusal, a
        conflict twice and a store failure are results with nothing written. One `[Workspace]` line, `op=<tool>`."""
        started = time.monotonic()
        log = _LogFields(path=f"{_PROJECTS}/{slug}/")
        try:
            result = await self._record(call, slug, tool, args, today, log, desk, capped)
        except WorkspaceRefused as e:      # the file cap
            log.result = f"refused:{e.reason}"
            result = WorkspaceResult(text=record_texts.refused(str(e)), failed=True)
        except WorkspaceConflict:
            log.result = "conflict"
            result = WorkspaceResult(text=record_texts.refused(record_texts.REASON_UNAVAILABLE), failed=True)
        except Exception as e:
            log.result = "error"
            logger.error("❌ [Workspace] store failure op=%s user=%s: %s", tool, call.user_id[:8], e, exc_info=True)
            result = WorkspaceResult(text=record_texts.refused(record_texts.REASON_UNAVAILABLE), failed=True)
        _log(tool, call, log, started)
        return result

    async def word_ids(self, user_id: str, slug: str) -> Tuple[str, ...]:
        """The ids of the project's words, dropped ones too; none when its template keeps no words. Raises what the store
        raises."""
        template = await self._registry_template(user_id, slug)
        words = next((r for r in template.registries() if r.role is RegistryRole.WORDS), None) if template else None
        if words is None:
            return ()
        text, _ = await self._registry_text(user_id, project_file_path(slug, words.path))
        return tuple(record.record_id for record in read_registry(text, words))

    async def _record(self, call: WorkspaceCall, slug: str, tool: str, args: Mapping[str, Any], today: date,
                      log: _LogFields, desk: Optional["LessonDesk"], capped: bool) -> WorkspaceResult:
        template = await self._registry_template(call.user_id, slug)
        registries = tool_registries(template.registries(), tool) if template is not None else ()
        if template is None or not registries:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        op = str(args.get("op") or "").strip().lower()
        if op == LESSON_OP:
            return await self._lesson(args, desk, log)
        if op == OP_DUE_TODAY:
            return await self._due_today(call, slug, registries, today, log)
        if op == OP_TOPIC_MAP:
            return await self._topic_map(call, slug, registries, today, log)
        if op == OP_SEND_SHEET:
            return await self._send_sheet(call, slug, registries, args, today, log, desk)
        kinds = [learner_kind(ledger) for ledger in registries]
        kind = str(args.get("kind") or "").strip().lower()
        ledger = next((r for r in registries if learner_kind(r) == kind), None)
        if ledger is None:
            log.result = "refused:kind"
            return WorkspaceResult(text=record_texts.refused(record_texts.reason_unknown_kind(kind, kinds)),
                                   failed=True)
        path = project_file_path(slug, ledger.path)
        log.path = path
        for attempt in (1, 2):
            text, generation = await self._registry_text(call.user_id, path)
            log_text, _ = await self._registry_text(call.user_id, project_file_path(slug, LOG_FILE))
            blocks_text = await self._blocks_text(call.user_id, slug, registries, ledger, args)
            outcome = write_learner_record(template, ledger, text, log_text, args, today=today,
                                           blocks_text=blocks_text, origin=word_origin_for(call.origin),
                                           capped=capped)
            if not outcome.written:
                log.result = "refused:record"
                return WorkspaceResult(text=outcome.message, failed=True)
            data = outcome.text.encode("utf-8")
            check_file_size(path, data)
            try:
                entry = await self._store.put(call.user_id, path, data,
                                              WorkspaceWriteMeta(origin=call.origin, fire=call.fire_key), generation)
            except WorkspaceConflict:
                if attempt == 2:
                    raise
                continue
            log.gen, log.nbytes = str(entry.generation), len(data)
            message = outcome.message
            if (desk is not None and op == OP_ADD and ledger.role is RegistryRole.WORDS
                    and word_origin_for(call.origin) == ORIGIN_LESSON):
                added = next(p for p in read_sheet_phrases(ledger, outcome.text) if p.record_id == outcome.record_id)
                said = await desk.phrase_added(added.record_id, _shown(added), of_block=blocks_text is not None)
                message = " ".join(filter(None, (message, said)))
            return WorkspaceResult(text=message, generations={path: entry.generation})
        raise WorkspaceConflict(path)  # unreachable: the second attempt returns or raises

    @staticmethod
    async def _lesson(args: Mapping[str, Any], desk: Optional["LessonDesk"], log: _LogFields) -> WorkspaceResult:
        """The op `lesson`, the desk's; refused in a run no course is bound to."""
        if desk is None:
            log.result = "refused:no_course"
            return WorkspaceResult(text=record_texts.refused(REASON_NO_COURSE), failed=True)
        answer = await desk.op(args)
        if answer.failed:
            log.result = "refused:lesson"
        return WorkspaceResult(text=answer.text, failed=answer.failed)

    async def _due_today(self, call: WorkspaceCall, slug: str, registries: Tuple[LedgerFile, ...], today: date,
                         log: _LogFields) -> WorkspaceResult:
        """`due_today`: the round code composes now from the project's words file; nothing is written."""
        words = next((r for r in registries if r.role is RegistryRole.WORDS), None)
        if words is None:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        path = project_file_path(slug, words.path)
        log.path = path
        text, _ = await self._registry_text(call.user_id, path)
        mode = await self._project_mode(call.user_id, slug) if self._project_mode else None
        return WorkspaceResult(text=due_today_result(words, text, today, independent=mode == _INDEPENDENT_MODE))

    async def _blocks_text(self, user_id: str, slug: str, registries: Tuple[LedgerFile, ...], ledger: LedgerFile,
                           args: Mapping[str, Any]) -> Optional[str]:
        """topics.md's text, read only for a word that names a block (the record checks the block exists and holds
        the lesson's cap); None otherwise."""
        blocks = next((r for r in registries if r.role is RegistryRole.BLOCKS), None)
        if blocks is None or ledger.role is not RegistryRole.WORDS or not str(args.get(BLOCK_FIELD) or "").strip():
            return None
        text, _ = await self._registry_text(user_id, project_file_path(slug, blocks.path))
        return text

    async def _topic_map(self, call: WorkspaceCall, slug: str, registries: Tuple[LedgerFile, ...], today: date,
                         log: _LogFields) -> WorkspaceResult:
        """`topic_map`: the topics, each block's status computed now from the words, and the latest lesson; nothing
        is written."""
        words = next((r for r in registries if r.role is RegistryRole.WORDS), None)
        blocks = next((r for r in registries if r.role is RegistryRole.BLOCKS), None)
        if words is None or blocks is None:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        path = project_file_path(slug, blocks.path)
        log.path = path
        words_text, _ = await self._registry_text(call.user_id, project_file_path(slug, words.path))
        blocks_text, _ = await self._registry_text(call.user_id, path)
        return WorkspaceResult(text=topic_map_result(words, words_text, blocks, blocks_text, today))

    async def _send_sheet(self, call: WorkspaceCall, slug: str, registries: Tuple[LedgerFile, ...],
                          args: Mapping[str, Any], today: date, log: _LogFields,
                          desk: Optional["LessonDesk"]) -> WorkspaceResult:
        """`send_sheet`: the phrase sheet code renders from words.md as stored now (so an earlier item of the same
        records call is on it), returned as a delivery item the reply carries out; nothing is written. Only the owner's
        chat turn (`CHAT_ORIGIN`) sends a sheet: the chat handler delivers the reply's items there and nowhere else, so
        on any other run the file would be lost while the lesson counted as closed."""
        if call.origin != CHAT_ORIGIN:
            log.result = "refused:not_chat"
            return WorkspaceResult(text=SHEET_NOT_IN_CHAT, failed=True)
        words = next((r for r in registries if r.role is RegistryRole.WORDS), None)
        blocks = next((r for r in registries if r.role is RegistryRole.BLOCKS), None)
        if words is None:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        log.path = project_file_path(slug, words.path)
        words_text, _ = await self._registry_text(call.user_id, log.path)
        blocks_text = (await self._registry_text(call.user_id, project_file_path(slug, blocks.path)))[0] if blocks else ""
        held = await desk.words_held() if desk is not None else ()
        text, sheet = send_sheet_result(words, words_text, blocks, blocks_text, args, today, held)
        if sheet is None:
            # Nothing to send is an answer, not a refusal: a refused item of records is sent again, and would be empty
            # again.
            log.result = "empty" if text == SHEET_EMPTY else "refused:sheet"
            return WorkspaceResult(text=text, failed=text != SHEET_EMPTY)
        if desk is not None and sheet.lesson is not None:       # what the sheet did to the lesson is on its record
            shown = tuple((p.record_id, _shown(p)) for p in sheet.phrases)
            closing = await desk.sheet_sent(sheet.lesson.day, shown, today)
            text = sheet_sent(sheet.title, len(sheet.phrases), closing)
        return WorkspaceResult(text=text, delivery_items=(sheet_delivery_item(sheet),))

    async def _registry_text(self, user_id: str, path: str) -> Tuple[str, int]:
        """A project file's text and generation; ("", 0) when it does not exist (a write then creates it)."""
        try:
            blob = await self._store.read(user_id, path)
        except FileNotFoundError:
            return "", 0
        return blob.data.decode("utf-8", errors="replace"), blob.entry.generation


def _shown(phrase: SheetPhrase) -> str:
    """A phrase as the lesson's record holds it: its text and, when words.md has one, its meaning."""
    return f"{phrase.word} ({phrase.meaning})" if phrase.meaning else phrase.word


def _log(command: str, call: WorkspaceCall, f: _LogFields, started: float) -> None:
    """The workspace service's line for a record call (`WorkspaceService._log`, a non-mutating command): ERROR on a
    store failure, INFO otherwise."""
    emit = logger.error if f.result == "error" else logger.info
    emit(
        "[Workspace] op=%s user=%s path=%s origin=%s fire=%s had_history=%s bytes=%d gen=%s result=%s ms=%d",
        command, call.user_id[:8], "_".join(f.path.split())[:120] or '""', call.origin,
        (call.fire_key or "-").removeprefix("reminder:"), "-", f.nbytes, f.gen, f.result,
        int((time.monotonic() - started) * 1000),
    )
