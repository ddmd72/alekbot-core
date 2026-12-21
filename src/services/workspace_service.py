"""WorkspaceService — the eight commands of Smart's `workspace` tool (docs/10_rfcs/AGENT_WORKSPACE_RFC.md §6–§7).

Stateless: the per-execution session (generations seen, the lock, the shield) lives in the tool handler
(`infrastructure/workspace_tools.py`), which passes what it knows in a WorkspaceCall and applies the generations the
result reports. `run` never raises for a rule, a conflict, a missing file or a store failure: each becomes a
`Tool note:` result (§7.5). Every command writes exactly one `[Workspace]` line (§16) — a failed mutation at WARNING, a
store error at ERROR, everything else at INFO. Content is never logged.

The project pilot's playbook (`domain/playbook.py`) is served as a read-only `playbook/` root when the service's read
roots (`read_roots`, the coaching seam's hook 3, `domain/coaching_hooks.py`; `with_playbook` adds the pilot's tree)
hold one and the call opts in (`WorkspaceCall.playbook`, the pilot's project turns): `view` of a file shows the entry,
`view` of a folder its listing and its `index.md`, `grep` searches it; any other command naming a `playbook/` path is
refused (`read_only`). Served before the path rule, which stays as it is (`FOLDERS` holds no `playbook/`). A root
under another folder is not served yet (the coaching kernel's `client/` root comes with its pages).

A project's registry (PROJECT_CHANNELS_RFC §5.7) is checked when create, str_replace or insert writes it: every line the
write brings must read as a record by the fold's own reader (`project_registry.check_written_lines`), or the write is
refused naming the lines. Which path is a registry is the project's to say (`registry_ledger`, given by composition:
`ProjectRegistryGuard.ledger_for`); None, nothing is checked.

A catalogue's and Learning's records are written by the run's record tools (`catalogue_record`, decision
`project_catalogue_tool.md`): code builds each line (`project_catalogue_write`) and writes it under the generation it
read, re-reading once on a conflict. A run that declares such a tool (`WorkspaceCall.record_tools`) has create,
str_replace and insert on that registry refused (`reason="registry"`) with a pointer to the tool; a registry whose
template says `writer: tool` has them refused in every run, whatever tools it declares (COACHING_PLATFORM_RFC §5.7). A `delete` of a file of
a project's folder also removes every catalogue record whose ref is `workspace:<that path>`, which the fold keeps removed
(`project_registry.gone_file_ids`). The project's composed template comes from `registry_template`
(`ProjectRegistryGuard.catalogues`); None, no record is written and none is dropped. A Learning project's
`learner_record` goes the same way, its lines built by `learner_record_write`; its `due_today` reads the words file and
answers with the round code computes now, at the silence ladder's cap for the day (`round_cap`, the one the learning
clock's round took), writing nothing. Its `item_state` writes a state line into the project's `course_map.md`
(`course_record_write`), a target is checked against that map, and `course` reads the map's items with their latest
states and the targets, writing nothing. A profile write whose language has a course pack (`course_pack`,
`ProjectPackages.course_pack`) seeds the project from it once, when it holds no `course_map.md` yet: the phrase stages
into `topics.md`, then `targets.md`, then the map last, so a seed cut short is completed by the next profile write
(`course_pack.seed_course` adds only the blocks still missing). A seed that meets another write re-reads and tries once
more; a conflict that persists is a WARNING and a `Tool note:` in the profile's result, any other failure an ERROR.
Neither fails the profile write.

A Learning project's course map is code's alone (invariant 1, `course_record_write`): any model command that would
create, change, move, delete or restore `projects/<slug>/course_map.md` of a project whose template keeps a targets
registry is refused with a `Tool error:` naming learner_record's ops (`_refuse_course_map`, in the path gate every
changing command passes), so a delete can never let the next profile write seed a blank map over the states. A write
the workspace tool makes to the targets registry is held to the same invariant as the record tool's (at most
`MAX_TARGETS` slots, each an item of the map: `course_record_write.targets_write_problems`).

The path gate (`workspace.run_folder_refusal`, applied in `parse_workspace_path`; decision `workspace_cases_root.md`):
`cases/` holds the bot's own work, and `projects/` only the owner's projects, one folder each, created by code. A run of
no project reads every folder and writes none of a project's (it hands things to a project through the project's
inbox); a run bound to a project (the execution's `run_project.current_run_project()`) reads and writes only its own
folder `projects/<slug>/`, and a listing, history or search of the whole workspace or of `projects/` shows only that
folder. Decided by the path and the run alone: no project list is read. Background writes and the owner's save are
never gated. Every refusal is a `Tool note:`.
"""

import asyncio
import secrets
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, FrozenSet, List, Mapping, Optional, Tuple

from ..domain import drive_ref
from ..domain.exceptions import EmailFileNotTransferable, WorkspaceConflict, WorkspaceFileTooLarge, WorkspaceRefused
from ..domain.coaching_hooks import ReadRoot, ReadRootsHook, no_read_roots, with_read_root
from ..domain.playbook import PLAYBOOK_ROOT, Playbook, PlaybookFile, is_playbook_path, playbook_path
from ..domain.run_project import current_run_project
from ..domain import learner_record_texts as texts
from ..domain import project_catalogue_texts as record_texts
from ..domain.course_map import COURSE_MAP_FILE
from ..domain.course_pack import CoursePack, CourseSeed, seed_course
from ..domain.course_record_write import course_result, targets_write_problems, write_item_state
from ..domain.learner_record_texts import (
    LEARNER_RECORD_TOOL,
    OP_COURSE,
    OP_DUE_TODAY,
    OP_ITEM_STATE,
    OP_OPEN,
    OP_SEND_SHEET,
    OP_TOPIC_MAP,
    OUTCOME_MAX_CHARS,
    OUTCOME_PARAM,
    SESSION_KIND,
    SESSION_KIND_PARAM,
    SESSION_OPS,
    SESSION_PLAN_PARAM,
    SHEET_EMPTY,
    SHEET_NOT_IN_CHAT,
    course_map_write_refused,
    course_seed_conflict,
    course_seeded,
    targets_write_refused,
)
from ..domain.learner_record_write import (
    due_today_result,
    learner_kind,
    lesson_block_added,
    lesson_row,
    send_sheet_result,
    topic_map_result,
    word_origin_for,
    write_learner_record,
)
from ..domain.learning_session import (
    LESSON_KIND,
    LearningSession,
    LearningSessionChange,
    OpenDecision,
    new_session,
    open_decision,
    session_text_problem,
)
from ..domain.phrase_sheet import sheet_delivery_item
from ..domain.topic_map import BLOCK_FIELD
from ..domain.word_schedule import ROUND_CAP
from ..domain.project_catalogue_write import (
    CHAT_ORIGIN,
    clean_value,
    drop_records_of,
    kind_of,
    provenance_for,
    record_tool_for,
    tool_registries,
    write_record,
)
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import REF_FIELD, check_written_lines, read_registry
from ..domain.project_template import LOG_FILE, LedgerFile, ProjectTemplate, RegistryRole
from ..domain.untrusted_text import EXTERNAL_REMINDER, EXTERNAL_TAG, wrap_untrusted
from ..domain.user_drive import DriveFileTooLargeError, DriveNotConnectedError, DrivePathError, DriveRefRefused
from ..domain.workspace import (
    COMMANDS,
    FOLDERS,
    GREP_MAX_PATTERN_CHARS,
    GREP_MAX_SCAN_BYTES,
    INSERT_END,
    MAX_FILE_BYTES,
    MUTATING_COMMANDS,
    BackgroundWrite,
    TEXT_EXTENSIONS,
    TEXT_FOLDERS,
    WORKSPACE_REF_PREFIX,
    WorkspaceBlob,
    WorkspaceCall,
    WorkspaceDeleteMeta,
    WorkspaceEntry,
    WorkspaceResult,
    WorkspaceWriteMeta,
    apply_insert,
    apply_str_replace,
    binary_message,
    render_mutation_echo,
    check_caps,
    check_replace_caps,
    check_file_size,
    find_references,
    in_run_folder,
    BINARY_FOLDER,
    folder_of,
    is_binary_path,
    normalize_copy_name,
    format_size,
    is_long_text,
    is_outside_content,
    is_text,
    is_whole_file_request,
    number_lines,
    parse_context,
    parse_flag,
    parse_generation,
    parse_insert_line,
    parse_workspace_path,
    prior_generation_before_fire,
    READ_ONLY,
    read_only_note,
    refusal_line,
    render_grep,
    render_history,
    render_listing,
    render_outline,
    render_missing,
    render_same_fire_line,
    render_view_header,
    window_note,
    workspace_kind,
)
from ..ports.project_store_port import ProjectStorePort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger
from ..utils.safe_regex import InvalidPattern, compile_line_matcher

if TYPE_CHECKING:
    from .learning_journal_writer import LearningJournalWriter
    from .file_conversion_service import FileConversionService

_GREP_READ_CONCURRENCY = 8
_UNAVAILABLE = "Tool note: the workspace is unavailable right now; nothing was changed."
_CONFLICT = (
    "Tool note: {path} changed since you read it (another conversation or run wrote it). "
    "View it again and redo your change."
)


# The registry a workspace path is, for the user (user_id, path); None for any other file.
RegistryLedger = Callable[[str, str], Awaitable[Optional[LedgerFile]]]
# A project's composed template, for the user (user_id, slug); None when there is no such project.
RegistryTemplate = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]
# A project's current mode, for the user (user_id, slug); None when it has none or there is no such project.
ProjectMode = Callable[[str, str], Awaitable[Optional[str]]]
# A Learning project's round cap on the learner's day (user_id, slug, today): the silence ladder's cut
# (`LearningSilenceReader.round_cap`), so due_today lists the words the clock's round counted.
RoundCapOf = Callable[[str, str, date], Awaitable[int]]
# The course pack of a project type serving a profile's language (project type, language); None when none serves it.
CoursePackOf = Callable[[str, str], Optional[CoursePack]]
# (project type, mode) -> the level the mode corrects up to (`ProjectRegistryGuard.stage_level`); None: not known.
StageLevelOf = Callable[[str, str], Optional[str]]
_LANGUAGE_FIELD = "language"                 # the Learning profile's language, which picks the course pack
_INDEPENDENT_MODE = "learning-independent"   # the last stage of a Learning project; due_today is told whether the project is in it
_PROJECTS = "projects"


@dataclass
class _LogFields:
    path: str
    result: str = "ok"
    had_history: str = "-"
    nbytes: int = 0
    gen: str = "-"
    files: Optional[int] = None
    matches: int = 0


def _binary_holder(path: str) -> str:
    """The binary folder `path` is in, as the refusal names it: `binary_files/`, or the project's `files/` folder."""
    return BINARY_FOLDER if folder_of(path) == BINARY_FOLDER else path.rsplit("/", 1)[0] + "/"


def _binary_only_under() -> str:
    """Where binary files go, for the refusal of one that is not headed there: in a project's run only its own
    `files/` folder; in a run of no project `binary_files/` (the path gate refuses it any project's folder first)."""
    room = current_run_project()
    return f"projects/{room}/files/" if room is not None else "binary_files/"


def _text_folders_hint() -> str:
    """Where a text file may be copied, for this run: a project's run writes only its own folder."""
    room = current_run_project()
    return f"projects/{room}/" if room is not None else "cases/, references/ or scratch/"


def _decode(data: bytes) -> Optional[str]:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _lines(text: str) -> str:
    n = len(text.splitlines())
    return f"{n} line{'' if n == 1 else 's'}"


def _nonce() -> str:
    return secrets.token_hex(8)


def _now(text: str, data: bytes) -> str:
    """The tail of a write result: how big the file is now, so the model never views it just to find out (D18)."""
    return f" · file now {_lines(text)} · {format_size(len(data))}"


class WorkspaceService:

    def __init__(
        self,
        store: WorkspaceStorePort,
        file_conversion: Optional["FileConversionService"] = None,
        nonce: Callable[[], str] = _nonce,
        registry_ledger: Optional[RegistryLedger] = None,
        read_roots: ReadRootsHook = no_read_roots,
        registry_template: Optional[RegistryTemplate] = None,
        project_mode: Optional[ProjectMode] = None,
        round_cap: Optional[RoundCapOf] = None,
        course_pack: Optional[CoursePackOf] = None,
        learning_sessions: Optional[ProjectStorePort] = None,
        journal_writer: Optional["LearningJournalWriter"] = None,
        stage_level: Optional[StageLevelOf] = None,
    ) -> None:
        self._store = store
        # The read-only roots (module docstring): the pilot's `playbook/` root among them, or none.
        self._read_roots = read_roots
        self._nonce = nonce
        # Copy sources from chat uploads and delivered documents (§7.3 copy). None → such copies are refused.
        self._file_conversion = file_conversion
        # Which path is a project's registry (module docstring). None → no write is checked.
        self._registry_ledger = registry_ledger
        # A project's composed template, for the record tools and a delete's records. None → neither.
        self._registry_template = registry_template
        # A project's current mode, read for a learning round's direction of asking. None → the default direction.
        self._project_mode = project_mode
        # A Learning project's round cap for due_today (the silence ladder's cut). None → the full round.
        self._round_cap = round_cap
        # The course pack serving a Learning profile's language, seeded on a profile write. None → no project is seeded.
        self._course_pack = course_pack
        # The level a Learning project's mode corrects up to, printed by `course`. None → `course` prints no stage.
        self._stage_level = stage_level
        # The project record a Learning project's session lives on (`learning_session`). None → no session is read or
        # written: the tutor's session operations are refused, a lesson phrase opens nothing, topic_map shows every
        # lesson closed.
        self._learning_sessions = learning_sessions
        # Writes the journal rows code writes itself (a session the tutor closed). None → no such row is written.
        self._journal_writer = journal_writer

    def with_playbook(self, playbook: Playbook) -> "WorkspaceService":
        """The same service (store, copy sources, nonce, registry ledger, its other read roots) that also serves
        `playbook` as its `playbook/` root (composition, when the project pilot is on)."""
        return WorkspaceService(self._store, self._file_conversion, self._nonce, self._registry_ledger,
                                read_roots=with_read_root(self._read_roots, ReadRoot(PLAYBOOK_ROOT, playbook)),
                                registry_template=self._registry_template,
                                project_mode=self._project_mode, round_cap=self._round_cap,
                                course_pack=self._course_pack, learning_sessions=self._learning_sessions,
                                journal_writer=self._journal_writer, stage_level=self._stage_level)

    async def run(self, call: WorkspaceCall, command: str, args: Mapping[str, Any]) -> WorkspaceResult:
        started = time.monotonic()
        log = _LogFields(path=str(args.get("path") or ""))
        try:
            result = await self._dispatch(call, command, args, log)
        except WorkspaceRefused as e:
            log.result = f"refused:{e.reason}"
            result = WorkspaceResult(text=refusal_line(e), failed=True)
        except WorkspaceConflict:
            log.result = "conflict"
            result = WorkspaceResult(text=_CONFLICT.format(path=log.path), failed=True)
        except FileNotFoundError:
            log.result = "not_found"
            result = WorkspaceResult(
                text=f"Tool note: {log.path} does not exist; view it to see its history.", failed=True,
            )
        except Exception as e:
            log.result = "error"
            logger.error("❌ [Workspace] store failure op=%s user=%s: %s", command, call.user_id[:8], e,
                         exc_info=True)
            result = WorkspaceResult(text=_UNAVAILABLE, failed=True)
        self._log(command, call, log, started)
        return result

    async def _dispatch(
        self, call: WorkspaceCall, command: str, args: Mapping[str, Any], log: _LogFields,
    ) -> WorkspaceResult:
        tree = call.playbook_tree or self._playbook_tree()
        if call.playbook and tree is not None:
            served = self._playbook_command(tree, command, args, log)
            if served is not None:
                return served
        if command == "view":
            return await self._view(call, args, log)
        if command == "history":
            return await self._history(call, args, log)
        if command == "grep":
            return await self._grep(call, args, log)
        if command == "create":
            return await self._create(call, args, log)
        if command == "str_replace":
            return await self._str_replace(call, args, log)
        if command == "insert":
            return await self._insert(call, args, log)
        if command == "delete":
            return await self._delete(call, args, log)
        if command == "rename":
            return await self._rename(call, args, log)
        if command == "restore":
            return await self._restore(call, args, log)
        if command == "copy":
            return await self._copy(call, args, log)
        raise WorkspaceRefused(f"unknown command '{command}'; use one of: {', '.join(COMMANDS)}", reason="command")

    def _playbook_tree(self) -> Optional[Playbook]:
        """The tree of the service's `playbook/` read root; None when it has none."""
        return next((root.tree for root in self._read_roots() if root.folder == PLAYBOOK_ROOT), None)

    @staticmethod
    def _log(command: str, call: WorkspaceCall, f: _LogFields, started: float) -> None:
        if f.result == "error":
            emit = logger.error
        elif f.result != "ok" and command in MUTATING_COMMANDS:
            emit = logger.warning
        else:
            emit = logger.info
        # §16 form: one token per field (a raw path may hold spaces or newlines; capped), fire=<note_id>@<due_at>.
        grep_fields = f" files={f.files} matches={f.matches}" if f.files is not None else ""
        emit(
            "[Workspace] op=%s user=%s path=%s origin=%s fire=%s had_history=%s bytes=%d gen=%s result=%s ms=%d"
            + grep_fields,
            command, call.user_id[:8], "_".join(f.path.split())[:120] or '""', call.origin,
            (call.fire_key or "-").removeprefix("reminder:"), f.had_history, f.nbytes, f.gen, f.result,
            int((time.monotonic() - started) * 1000),
        )

    def _mark(self, path: str, text: str) -> str:
        """The text of an outside-content file (`is_outside_content`) wrapped as such; any other path is returned as is."""
        if not is_outside_content(path):
            return text
        return wrap_untrusted(text, nonce=self._nonce(), store="workspace", ref=f"{WORKSPACE_REF_PREFIX}{path}",
                              label=path)

    # -- the path gate (decision workspace_cases_root.md) -----------------------------------------------------------

    async def _path(self, call: WorkspaceCall, raw: object, *, allow_folder: bool = False,
                    writable: bool = False) -> str:
        """A path a model command names (`writable`: one it changes), through `parse_workspace_path` with the path
        gate for the run's project. A `writable` path whose live file is read-only (kept by code) is refused here, so
        every model command that changes a file honours the mark."""
        path = parse_workspace_path(raw, allow_folder=allow_folder, writable=writable, by_model=writable,
                                    room=current_run_project())
        if writable and not (allow_folder and path.endswith("/")):
            await self._refuse_read_only(call, path)
            await self._refuse_course_map(call, path)
        return path

    async def _refuse_course_map(self, call: WorkspaceCall, path: str) -> None:
        """Raise the course map's refusal (a `Tool error:`) when `path` is `projects/<slug>/course_map.md` of a project
        whose composed template keeps a targets registry: only code writes that file (module docstring). Any other path,
        and a service with no project templates, passes."""
        parts = path.split("/")
        if self._registry_template is None or len(parts) != 3 or parts[0] != _PROJECTS or parts[2] != COURSE_MAP_FILE:
            return
        template = await self._registry_template(call.user_id, parts[1])
        if template is not None and template.ledgers_with_role(RegistryRole.TARGETS):
            raise WorkspaceRefused(course_map_write_refused(path), reason="course_map", error=True)

    async def _refuse_read_only(self, call: WorkspaceCall, path: str) -> None:
        """Raise the read-only refusal when the live file at `path` carries the mark."""
        live = await self._store.list(call.user_id, path)
        if any(e.path == path and e.read_only for e in live):
            raise WorkspaceRefused(read_only_note(path), reason=READ_ONLY)

    @staticmethod
    def _visible(entries: List[WorkspaceEntry]) -> List[WorkspaceEntry]:
        """A listing's, a history's or a search's entries as the run may read them: a run bound to a project sees only
        its own folder (the gate lets it name "" and `projects/`); a run of no project sees them all."""
        room = current_run_project()
        if room is None:
            return entries
        return [e for e in entries if in_run_folder(e.path, room)]

    # -- the read-only playbook root ---------------------------------------------------------------------------

    def _playbook_command(self, playbook: Playbook, command: str, args: Mapping[str, Any],
                          log: _LogFields) -> Optional[WorkspaceResult]:
        """The answer to a command that names a `playbook/` path; None when it names none (the usual commands run)."""
        if command == "view" and is_playbook_path(args.get("path")):
            return self._view_playbook(playbook, playbook_path(args.get("path")), args, log)
        if command == "grep" and is_playbook_path(args.get("path")):
            return self._grep_playbook(playbook, args, log)
        named = [args.get(key) for key in ("path", "new_path") if is_playbook_path(args.get(key))]
        if not named:
            return None
        log.path = playbook_path(named[0])
        if command == "history":
            raise WorkspaceRefused(f"{log.path} is in the read-only playbook, which keeps no versions; view it",
                                   reason="read_only")
        raise WorkspaceRefused(f"{log.path} is in the read-only playbook: view and grep read it, nothing changes it",
                               reason="read_only")

    def _view_playbook(self, playbook: Playbook, path: str, args: Mapping[str, Any],
                       log: _LogFields) -> WorkspaceResult:
        log.path = path
        if path.endswith("/"):
            if not playbook.is_folder(path):
                raise WorkspaceRefused(f"{path} is not a folder of the playbook; view playbook/ lists it",
                                       reason="not_found")
            entries = [WorkspaceEntry(path=f.path, generation=0, size=len(f.text.encode("utf-8")),
                                      updated=playbook.updated, origin="background:playbook")
                       for f in playbook.files_under(path)]
            parts = [render_listing(path, entries, args.get("depth"))]
            index = playbook.index_of(path)
            if index is not None:
                parts += ["", *self._playbook_file_view(index, {})]
            return WorkspaceResult(text="\n".join(parts))
        entry = playbook.get(path)
        if entry is None:
            raise WorkspaceRefused(f"{path} is not in the playbook; view playbook/ lists its entries",
                                   reason="not_found")
        log.nbytes = len(entry.text.encode("utf-8"))
        return WorkspaceResult(text="\n".join(self._playbook_file_view(entry, args)))

    def _playbook_file_view(self, entry: PlaybookFile, args: Mapping[str, Any]) -> List[str]:
        """A playbook file as `view` shows it: a neutral header (path, version, lines, size, read-only), then the text
        window (or a long file's outline) as any workspace file's."""
        if not entry.is_index:
            # An entry always reads as its named tag around its text (owner's form, 2026-12-05).
            return [f"<{entry.tag}>", entry.text.rstrip("\n"), f"</{entry.tag}>"]
        size = len(entry.text.encode("utf-8"))
        header = (f"[workspace:{entry.path} · version {entry.version} · {_lines(entry.text)} · {format_size(size)}"
                  " · read-only]")
        return [header, *self._body(entry.path, entry.text, size, args)]

    def _grep_playbook(self, playbook: Playbook, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        pattern = str(args.get("pattern") if args.get("pattern") is not None else "")
        if not pattern:
            raise WorkspaceRefused("grep needs a pattern: the text to search for", reason="pattern")
        if len(pattern) > GREP_MAX_PATTERN_CHARS:
            raise WorkspaceRefused(
                f"pattern is {len(pattern)} characters; at most {GREP_MAX_PATTERN_CHARS}. Search for a shorter part of it",
                reason="pattern",
            )
        path = playbook_path(args.get("path"))
        log.path = path
        try:
            matcher = compile_line_matcher(
                pattern, regex=parse_flag(args.get("regex")), ignore_case=parse_flag(args.get("ignore_case")),
            )
        except InvalidPattern as e:
            raise WorkspaceRefused(str(e), reason="pattern") from e
        scope = playbook.files_under(path)
        if not scope:
            raise WorkspaceRefused(f"{path} is not in the playbook; view playbook/ lists its entries",
                                   reason="not_found")
        files = [(f.path, f.text) for f in scope]
        text, matches = render_grep(pattern, path, files, matcher, context=parse_context(args.get("context")),
                                    files_only=parse_flag(args.get("files_only")))
        log.files, log.matches = len(files), matches
        return WorkspaceResult(text=text)

    # -- view / history ----------------------------------------------------------------------------------------

    async def _view(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        path = await self._path(call, args.get("path"), allow_folder=True)
        log.path = path
        if path == "" or path.endswith("/"):
            entries = self._visible(await self._store.list(call.user_id, path, include_versions=True))
            return WorkspaceResult(text=render_listing(path, entries, args.get("depth"), room=current_run_project()))
        generation = parse_generation(args.get("generation"))
        if generation is not None:
            return await self._view_version(call, path, generation, args, log)
        if workspace_kind(path) == "binary":
            live = await self._store.list(call.user_id, path)
            if not live:
                return await self._missing(call, path, log)
            return self._binary(path, live[0].generation, log)
        try:
            blob = await self._store.read(call.user_id, path)
        except FileNotFoundError:
            return await self._missing(call, path, log)
        entry = blob.entry
        log.gen, log.nbytes = str(entry.generation), entry.size
        text = _decode(blob.data)
        if text is None:
            return self._binary(path, entry.generation, log)
        parts = [render_view_header(entry, len(text.splitlines()))]
        if call.fire_key and entry.fire == call.fire_key and call.known.get(path) != entry.generation:
            # B1: an earlier attempt of this same fire wrote it; name the version from before the fire.
            versions = await self._store.list(call.user_id, path, include_versions=True)
            parts.append(render_same_fire_line(prior_generation_before_fire(versions, call.fire_key)))
        parts += self._body(path, text, entry.size, args)
        return WorkspaceResult(text="\n".join(parts), generations={path: entry.generation})

    def _body(self, path: str, text: str, size: int, args: Mapping[str, Any]) -> List[str]:
        """The text window, or for a long file viewed without a range its outline (D18). For an outside-written
        file the shown file text is wrapped; the notes the code adds stay outside the wrapper."""
        outside = is_outside_content(path)
        lead = [EXTERNAL_REMINDER] if outside else []
        if is_long_text(text) and is_whole_file_request(args.get("offset"), args.get("limit")):
            return lead + [self._mark(path, render_outline(text, size))]
        window = number_lines(text, args.get("offset"), args.get("limit"))
        shown = self._mark(path, window.text) if window.text else window.text
        return lead + [p for p in (shown, window_note(window)) if p]

    @staticmethod
    def _binary(path: str, generation: int, log: _LogFields) -> WorkspaceResult:
        log.result, log.gen = "refused:binary", str(generation)
        # Recorded: `copy` may overwrite a binary_files/ copy this execution has looked at (§7.3 copy).
        return WorkspaceResult(text=f"Tool note: {binary_message(path)}.", failed=True, generations={path: generation})

    async def _view_version(
        self, call: WorkspaceCall, path: str, generation: int, args: Mapping[str, Any], log: _LogFields,
    ) -> WorkspaceResult:
        blob = await self._read_version(call, path, generation)
        log.gen, log.nbytes = str(generation), blob.entry.size
        text = _decode(blob.data) if workspace_kind(path) == "text" else None
        if text is None:
            raise WorkspaceRefused(binary_message(path), reason="binary")
        parts = [render_view_header(blob.entry, len(text.splitlines()), version_view=True)]
        parts += self._body(path, text, blob.entry.size, args)
        # Read-only: not recorded, so no later create can overwrite on the strength of an old version (§7.3).
        return WorkspaceResult(text="\n".join(parts))

    async def _read_version(self, call: WorkspaceCall, path: str, generation: int) -> WorkspaceBlob:
        try:
            return await self._store.read(call.user_id, path, generation=generation)
        except FileNotFoundError:
            raise WorkspaceRefused(
                f"{path} has no version {generation}; history lists them", reason="no_version",
            ) from None

    async def _missing(self, call: WorkspaceCall, path: str, log: _LogFields) -> WorkspaceResult:
        """D8: who deleted it or where it went, with its versions — reported, never recreated (§7.4)."""
        log.result = "not_found"
        versions = await self._store.list(call.user_id, path, include_versions=True)
        return WorkspaceResult(text=render_missing(path, versions))

    async def _history(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        path = await self._path(call, args.get("path"), allow_folder=True)
        log.path = path
        entries = self._visible(await self._store.list(call.user_id, path, include_versions=True))
        return WorkspaceResult(text=render_history(path, entries))

    # -- grep ----------------------------------------------------------------------------------------------------

    async def _grep(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        pattern = str(args.get("pattern") if args.get("pattern") is not None else "")
        if not pattern:
            raise WorkspaceRefused("grep needs a pattern: the text to search for", reason="pattern")
        if len(pattern) > GREP_MAX_PATTERN_CHARS:
            raise WorkspaceRefused(
                f"pattern is {len(pattern)} characters; at most {GREP_MAX_PATTERN_CHARS}. Search for a shorter part of it",
                reason="pattern",
            )
        path = await self._path(call, args.get("path"), allow_folder=True)
        log.path = path
        try:
            matcher = compile_line_matcher(
                pattern, regex=parse_flag(args.get("regex")), ignore_case=parse_flag(args.get("ignore_case")),
            )
        except InvalidPattern as e:
            raise WorkspaceRefused(str(e), reason="pattern") from e
        # One call: scope and sizes before any read; a bound run's scope is its own folder.
        entries = self._visible(await self._store.list(call.user_id, path))
        in_path = [e for e in entries if e.path == path or path == "" or path.endswith("/")]
        text_files = [e for e in in_path if e.live and workspace_kind(e.path) == "text"]
        scope = [e for e in text_files if e.size <= MAX_FILE_BYTES]
        skipped = sorted(e.path for e in text_files if e.size > MAX_FILE_BYTES)
        if path and not path.endswith("/") and not scope:
            if skipped:
                raise WorkspaceRefused(f"{path}: file over {format_size(MAX_FILE_BYTES)}", reason="caps")
            if any(e.live for e in in_path):
                raise WorkspaceRefused(f"{path} is not a text file; grep searches text files only", reason="binary")
            raise FileNotFoundError(path)
        scope_bytes = sum(e.size for e in scope)
        log.nbytes = scope_bytes
        if scope_bytes > GREP_MAX_SCAN_BYTES:
            raise WorkspaceRefused(
                f"{scope_bytes / (1024 * 1024):.1f} MB of text in scope, over the "
                f"{GREP_MAX_SCAN_BYTES // (1024 * 1024)} MB search limit; narrow path",
                reason="scan_size",
            )
        gate = asyncio.Semaphore(_GREP_READ_CONCURRENCY)

        seen: Dict[str, int] = {}

        async def fetch(entry: WorkspaceEntry) -> Optional[Tuple[str, str]]:
            async with gate:
                try:
                    blob = await self._store.read(call.user_id, entry.path)
                except FileNotFoundError:   # deleted since the list
                    return None
                except WorkspaceFileTooLarge:   # grew past the cap since the list
                    skipped.append(entry.path)
                    return None
            text = _decode(blob.data)
            if text is None:
                return None
            seen[entry.path] = blob.entry.generation
            return entry.path, text

        fetched = await asyncio.gather(*(fetch(e) for e in sorted(scope, key=lambda e: e.path)))
        files = [f for f in fetched if f is not None]

        text, matches = await asyncio.to_thread(
            render_grep, pattern, path, files, matcher,
            context=parse_context(args.get("context")), files_only=parse_flag(args.get("files_only")),
            mark=self._mark,
        )
        if skipped:
            shown = ", ".join(skipped[:5]) + (f" and {len(skipped) - 5} more" if len(skipped) > 5 else "")
            text += f"\n(skipped, over the {format_size(MAX_FILE_BYTES)} file cap: {shown})"
        if any(is_outside_content(p) for p, _ in files) and "\n" in text and f"<{EXTERNAL_TAG} " in text:
            head, _, rest = text.partition("\n")
            text = f"{head}\n{EXTERNAL_REMINDER}\n{rest}"
        log.files = len(files)
        log.matches = matches
        # Line numbers only: an insert at a line taken from this grep passes the staleness guard, but a grep is not a
        # view (it neither lets `create` overwrite nor silences the same-fire note) (D18).
        return WorkspaceResult(text=text, line_generations=seen)

    # -- text writes ---------------------------------------------------------------------------------------------

    @staticmethod
    def _meta(call: WorkspaceCall, restored_from: Optional[int] = None) -> WorkspaceWriteMeta:
        return WorkspaceWriteMeta(origin=call.origin, fire=call.fire_key, restored_from=restored_from)

    async def _text_path(self, call: WorkspaceCall, raw: object, command: str) -> str:
        """create / str_replace write text, and only under cases/, projects/, references/, scratch/ (§6)."""
        path = await self._path(call, raw, writable=True)
        if is_binary_path(path) or folder_of(path) not in TEXT_FOLDERS:
            raise WorkspaceRefused(
                f"invalid workspace path '{path}': {_binary_holder(path)} holds binary files only; use copy",
                reason="folder",
            )
        if workspace_kind(path) != "text":
            raise WorkspaceRefused(
                f"invalid workspace path '{path}': {command} writes text files only ({' '.join(TEXT_EXTENSIONS)})",
                reason="kind",
            )
        return path

    async def _ledger(self, call: WorkspaceCall, path: str) -> Optional[LedgerFile]:
        return await self._registry_ledger(call.user_id, path) if self._registry_ledger is not None else None

    @staticmethod
    def _refuse_tool_registry(call: WorkspaceCall, path: str, ledger: Optional[LedgerFile]) -> None:
        """Refuse a text write to a registry the run's record tool writes, or to one only a tool writes in any run
        (`writer: tool`, module docstring)."""
        tool = record_tool_for(ledger) if ledger is not None else None
        if tool is not None and tool in call.record_tools:
            raise WorkspaceRefused(record_texts.registry_write_refused(path, tool), reason="registry")
        if ledger is not None and ledger.tool_written:
            raise WorkspaceRefused(record_texts.tool_registry_write_refused(path), reason="registry")

    @staticmethod
    def _check_registry(path: str, ledger: Optional[LedgerFile], old_text: str, new_text: str) -> None:
        """Refuse a write that brings a line the fold cannot read as a record of `ledger` (module docstring)."""
        if ledger is None:
            return
        problems = check_written_lines(old_text, new_text, ledger)
        if problems:
            raise WorkspaceRefused(
                f"nothing was written: {path} is a project registry, which the fold and the project's views read "
                "record by record, and this write brings lines they cannot read. Rewrite those lines and write "
                "again:\n" + "\n".join(f"- {problem}" for problem in problems),
                reason="registry",
            )

    async def _check_targets(self, call: WorkspaceCall, path: str, ledger: Optional[LedgerFile], old_text: str,
                             new_text: str) -> None:
        """Refuse (a `Tool error:`) a write to a Learning project's targets registry that breaks invariant 1: more than
        `MAX_TARGETS` slots, or a slot line naming no item of the project's course map in its own spelling
        (`course_record_write.targets_write_problems`, the project's `course_map.md` read now)."""
        if ledger is None or ledger.role is not RegistryRole.TARGETS:
            return
        map_text, _ = await self._registry_text(call.user_id, project_file_path(path.split("/")[1], COURSE_MAP_FILE))
        problems = targets_write_problems(old_text, new_text, ledger, map_text or None)
        if problems:
            raise WorkspaceRefused(targets_write_refused(path, problems), reason="targets", error=True)

    async def _create(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        path = await self._text_path(call, args.get("path"), "create")
        log.path = path
        content = args.get("content")
        text = "" if content is None else str(content)
        data = text.encode("utf-8")
        check_file_size(path, data)
        log.nbytes = len(data)
        known = call.known.get(path)
        ledger = await self._ledger(call, path)
        self._refuse_tool_registry(call, path, ledger)
        if ledger is not None:
            # An overwrite is judged against the file it replaces, so a line written before is never refused here.
            old = _decode((await self._store.read(call.user_id, path)).data) if known is not None else ""
            self._check_registry(path, ledger, old or "", text)
            await self._check_targets(call, path, ledger, old or "", text)
        if known is not None:
            # This execution viewed the current version: overwrite it, guarded by that generation.
            entry = await self._store.put(call.user_id, path, data, self._meta(call), known)
            log.gen = str(entry.generation)
            return WorkspaceResult(
                text=f"overwritten workspace:{path} · generation {entry.generation} · {_lines(text)} · {format_size(len(data))}",
                generations={path: entry.generation},
            )
        live = await self._store.list(call.user_id, "")
        if any(e.path == path for e in live):
            raise WorkspaceRefused(
                f"{path} exists. View it first and use str_replace, or view it and create again to overwrite",
                reason="exists",
            )
        check_caps(live, len(data))
        history = await self._store.list(call.user_id, path, include_versions=True)
        log.had_history = "1" if history else "0"
        entry = await self._store.put(call.user_id, path, data, self._meta(call), 0)
        log.gen = str(entry.generation)
        return WorkspaceResult(
            text=f"created workspace:{path} · generation {entry.generation} · {_lines(text)} · {format_size(len(data))}",
            generations={path: entry.generation},
        )

    async def _str_replace(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        path = await self._text_path(call, args.get("path"), "str_replace")
        log.path = path
        old = str(args.get("old_str") or "")
        new_raw = args.get("new_str")
        new = "" if new_raw is None else str(new_raw)
        ledger = await self._ledger(call, path)
        self._refuse_tool_registry(call, path, ledger)
        for attempt in (1, 2):
            # Self-guarding (D13): read the current generation, write under it; on 412 re-read and re-apply once.
            blob = await self._store.read(call.user_id, path)
            if blob.entry.read_only:              # the mark may have been set since the guard in `_path`
                raise WorkspaceRefused(read_only_note(path), reason=READ_ONLY)
            text = _decode(blob.data)
            if text is None:
                raise WorkspaceRefused(f"{path} is not UTF-8 text; str_replace cannot edit it", reason="kind")
            replaced = apply_str_replace(path, text, old, new)
            self._check_registry(path, ledger, text, replaced.text)
            await self._check_targets(call, path, ledger, text, replaced.text)
            data = replaced.text.encode("utf-8")
            check_file_size(path, data)
            try:
                entry = await self._store.put(call.user_id, path, data, self._meta(call), blob.entry.generation)
            except WorkspaceConflict:
                if attempt == 2:
                    raise
                continue
            log.gen, log.nbytes = str(entry.generation), len(data)
            return WorkspaceResult(
                text=(
                    f"replaced in workspace:{path} · generation {entry.generation}{_now(replaced.text, data)}\n"
                    f"{render_mutation_echo(replaced)}"
                ),
                generations={path: entry.generation},
            )
        raise WorkspaceConflict(path)  # unreachable: the second attempt returns or raises

    async def _insert(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        path = await self._text_path(call, args.get("path"), "insert")
        log.path = path
        insert_line = parse_insert_line(args.get("insert_line"))
        raw_text = args.get("insert_text")
        insert_text = "" if raw_text is None else str(raw_text)
        middle = insert_line not in (0, INSERT_END)
        stale = WorkspaceRefused(
            f"{path} changed since you last read it in this run (or you have not read it): "
            f"view the lines around {insert_line} again, then insert",
            reason="stale",
        )
        ledger = await self._ledger(call, path)
        self._refuse_tool_registry(call, path, ledger)
        for attempt in (1, 2):
            # Self-guarding like str_replace; a middle line number is only valid for the generation the model saw.
            blob = await self._store.read(call.user_id, path)
            if blob.entry.read_only:              # the mark may have been set since the guard in `_path`
                raise WorkspaceRefused(read_only_note(path), reason=READ_ONLY)
            text = _decode(blob.data)
            if text is None:
                raise WorkspaceRefused(f"{path} is not UTF-8 text; insert cannot edit it", reason="kind")
            if middle and blob.entry.generation not in (call.known.get(path), call.line_known.get(path)):
                raise stale
            inserted = apply_insert(path, text, insert_line, insert_text)
            self._check_registry(path, ledger, text, inserted.text)
            await self._check_targets(call, path, ledger, text, inserted.text)
            data = inserted.text.encode("utf-8")
            check_file_size(path, data)
            try:
                entry = await self._store.put(call.user_id, path, data, self._meta(call), blob.entry.generation)
            except WorkspaceConflict:
                if middle:
                    raise stale from None
                if attempt == 2:
                    raise
                continue
            log.gen, log.nbytes = str(entry.generation), len(data)
            last = inserted.first_line + inserted.line_count - 1
            where = f"line {last}" if inserted.line_count == 1 else f"lines {inserted.first_line}–{last}"
            return WorkspaceResult(
                text=(
                    f"inserted {inserted.line_count} line{'' if inserted.line_count == 1 else 's'} at {where} of workspace:{path} · "
                    f"generation {entry.generation}{_now(inserted.text, data)}\n"
                    f"{render_mutation_echo(inserted)}"
                ),
                generations={path: entry.generation},
            )
        raise WorkspaceConflict(path)  # unreachable

    # -- delete / rename / restore -------------------------------------------------------------------------------

    @staticmethod
    def _delete_meta(call: WorkspaceCall, renamed_to: Optional[str] = None) -> WorkspaceDeleteMeta:
        return WorkspaceDeleteMeta(deleted_by=call.origin, deleted_fire=call.fire_key, renamed_to=renamed_to)

    async def _delete(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        path = await self._path(call, args.get("path"), writable=True)
        log.path = path
        generation = call.known.get(path)
        if generation is None:
            live = await self._store.list(call.user_id, path)
            if not live:
                raise FileNotFoundError(path)
            generation = live[0].generation
        log.gen = str(generation)
        await self._store.delete(call.user_id, path, generation, self._delete_meta(call))
        lines = [f"deleted workspace:{path}; restorable from history (generation {generation})"]
        dropped, updates = await self._drop_records(call, path)
        lines += dropped
        lines += find_references(path, call.references)
        return WorkspaceResult(text="\n".join(lines), generations={**updates, path: None})

    async def _rename(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        src = await self._path(call, args.get("path"), writable=True)
        dst = await self._path(call, args.get("new_path"), writable=True)
        log.path = src
        if dst == src:
            raise WorkspaceRefused(f"new_path is the same as path ({src})", reason="path")
        src_copy, dst_copy = is_binary_path(src), is_binary_path(dst)
        if src_copy and not dst_copy:
            raise WorkspaceRefused(
                f"invalid workspace path '{dst}': a file in {_binary_holder(src)} stays in {_binary_holder(src)}",
                reason="folder")
        if dst_copy and not src_copy:
            raise WorkspaceRefused(
                f"invalid workspace path '{dst}': a file may not move into {_binary_holder(dst)} "
                "(it holds binary files only)",
                reason="folder",
            )
        if not dst_copy and workspace_kind(dst) != "text":
            raise WorkspaceRefused(
                f"invalid workspace path '{dst}': cases/, projects/, references/ and scratch/ hold text files only "
                f"({' '.join(TEXT_EXTENSIONS)})",
                reason="kind",
            )
        # R5: read + put + delete, never a server-side copy (a copy would carry the old customTime).
        blob = await self._store.read(call.user_id, src)
        log.nbytes = blob.entry.size
        try:
            created = await self._store.put(call.user_id, dst, blob.data, self._meta(call), 0)
        except WorkspaceConflict:
            raise WorkspaceRefused(
                f"{dst} already exists; pick another new_path, or view and delete it first", reason="exists",
            ) from None
        try:
            await self._store.delete(
                call.user_id, src, blob.entry.generation, self._delete_meta(call, renamed_to=dst),
            )
        except Exception:
            # §5.3: undo the copy so a failed rename leaves only the source.
            try:
                await self._store.delete(call.user_id, dst, created.generation, self._delete_meta(call))
            except Exception as rollback_error:
                logger.error(
                    "❌ [Workspace] rename rollback failed user=%s src=%s dst=%s: %s",
                    call.user_id[:8], src, dst, rollback_error, exc_info=True,
                )
                log.result, log.gen = "error", str(created.generation)
                return WorkspaceResult(
                    text=(f"Tool note: the rename was interrupted and both workspace:{src} and workspace:{dst} exist "
                          "now. View both and delete the one that is not needed."),
                    failed=True,
                    generations={dst: created.generation},
                )
            raise
        log.gen = str(created.generation)
        lines = [f"renamed workspace:{src} to workspace:{dst} · generation {created.generation}"]
        lines += find_references(src, call.references, new_path=dst)
        return WorkspaceResult(text="\n".join(lines), generations={src: None, dst: created.generation})

    async def _restore(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        path = await self._path(call, args.get("path"), writable=True)
        log.path = path
        generation = parse_generation(args.get("generation"))
        if generation is None:
            raise WorkspaceRefused("restore needs a generation; history lists them", reason="generation")
        blob = await self._read_version(call, path, generation)
        log.nbytes = blob.entry.size
        if blob.entry.read_only:
            # Whatever code removed stays removed: a model command never brings a read-only file back.
            raise WorkspaceRefused(read_only_note(path), reason=READ_ONLY)
        if blob.entry.live:
            log.gen = str(generation)
            return WorkspaceResult(
                text=f"generation {generation} is already the current version of workspace:{path}; nothing to restore",
                generations={path: generation},
            )
        live = await self._store.list(call.user_id, "")
        current = next((e for e in live if e.path == path), None)
        if current is None:
            check_caps(live, len(blob.data))  # restoring a deleted file adds a live file
        else:
            check_replace_caps(live, current.size, len(blob.data))
        entry = await self._store.put(
            call.user_id, path, blob.data, self._meta(call, restored_from=generation),
            current.generation if current else 0,
        )
        log.gen = str(entry.generation)
        return WorkspaceResult(
            text=f"restored generation {generation} as generation {entry.generation} of workspace:{path}",
            generations={path: entry.generation},
        )

    # -- copy ----------------------------------------------------------------------------------------------------

    async def _copy(self, call: WorkspaceCall, args: Mapping[str, Any], log: _LogFields) -> WorkspaceResult:
        # A chat attachment's own name (`Shed Plan (1).pdf`) is normalised to the path rule instead of refused; the
        # result names the path actually written, and that path is what the session records.
        asked = str(args.get("path") or "").strip()
        dst = await self._path(call, normalize_copy_name(asked), writable=True)
        adjusted = dst != asked.removeprefix(WORKSPACE_REF_PREFIX)
        log.path = dst
        source = str(args.get("source") or "").strip().strip('"')
        data = await self._copy_source(call, source, dst)
        check_file_size(dst, data)
        log.nbytes = len(data)
        known = call.known.get(dst)
        if known is not None:
            live = await self._store.list(call.user_id, "")
            current = next((e for e in live if e.path == dst), None)
            if current is not None:
                check_replace_caps(live, current.size, len(data))
            entry = await self._store.put(call.user_id, dst, data, self._meta(call), known)
        else:
            live = await self._store.list(call.user_id, "")
            if any(e.path == dst for e in live):
                raise WorkspaceRefused(
                    f"{dst} exists. View it first to overwrite it with copy, or pick another path", reason="exists",
                )
            check_caps(live, len(data))
            entry = await self._store.put(call.user_id, dst, data, self._meta(call), 0)
        log.gen = str(entry.generation)
        return WorkspaceResult(
            text=f"copied {source} to workspace:{dst} · {format_size(len(data))} · generation {entry.generation}"
            + (" · the file name was adjusted to the path rule; use this path" if adjusted else ""),
            generations={dst: entry.generation},
        )

    async def _copy_source(self, call: WorkspaceCall, source: str, dst: str) -> bytes:
        if not source:
            raise WorkspaceRefused(
                "copy needs a source: a chat file name, a delivered-document key or a workspace path", reason="source",
            )
        if source.startswith("skill:"):
            raise WorkspaceRefused(
                f"'{source}' is a skill file; read it with open_file instead of copying it", reason="wrong_store",
            )
        data = await self._read_source(call, source)
        # §6: binary_files/ holds binary files only; a text file lands in cases/, projects/, references/ or scratch/.
        text = is_text(dst, data)
        if is_binary_path(dst) and text:
            raise WorkspaceRefused(
                f"invalid workspace path '{dst}': {_binary_holder(dst)} holds binary files only; copy a text file "
                f"into {_text_folders_hint()}",
                reason="kind",
            )
        if not is_binary_path(dst) and not text:
            raise WorkspaceRefused(
                f"invalid workspace path '{dst}': binary files go only under {_binary_only_under()}",
                reason="kind",
            )
        return data

    async def _read_source(self, call: WorkspaceCall, source: str) -> bytes:
        if source.startswith(WORKSPACE_REF_PREFIX) or source.startswith(FOLDERS):
            src = await self._path(call, source)
            try:
                return (await self._store.read(call.user_id, src)).data
            except FileNotFoundError:
                raise WorkspaceRefused(
                    f"workspace:{src} does not exist; view it to see its history", reason="not_found",
                ) from None
        if self._file_conversion is None:
            raise WorkspaceRefused("copying chat files and delivered documents is unavailable here", reason="source")
        is_drive = drive_ref.is_drive_ref(source)   # tagged or not (MULTI_DRIVE_RFC §9)
        try:
            return await self._file_conversion.resolve_bytes(source, call.user_id)
        except EmailFileNotTransferable as e:
            raise WorkspaceRefused(str(e), reason="source") from None
        except DriveRefRefused as e:
            raise WorkspaceRefused(e.line, reason="source") from None
        except DriveNotConnectedError:
            raise WorkspaceRefused(
                "the user's drive is not connected (or needs reconnecting); tell the user, then copy again",
                reason="source",
            ) from None
        except DriveFileTooLargeError:
            raise WorkspaceRefused(
                f"'{source}' is too large to copy into the workspace "
                f"(file cap {MAX_FILE_BYTES // (1024 * 1024)} MB); open it with work_with_drive_files instead",
                reason="caps",
            ) from None
        except DrivePathError as e:
            raise WorkspaceRefused(
                f"'{source}' cannot be copied: {e}. Pass the ref of a file, exactly as the drive tool returned it",
                reason="source",
            ) from None
        except FileNotFoundError:
            if is_drive:
                raise WorkspaceRefused(
                    f"'{source}' not found on the user's drive — pass the file ref exactly as the drive tool "
                    "returned it", reason="not_found",
                ) from None
            raise WorkspaceRefused(
                f"'{source}' not found — pass the file name from its [File: …] label, or the delivered-document key",
                reason="source",
            ) from None
        except PermissionError:
            raise WorkspaceRefused(f"'{source}' does not belong to this user", reason="source") from None

    # -- the record tools (decision project_catalogue_tool.md) ----------------------------------------------------

    async def catalogue_record(self, call: WorkspaceCall, slug: str, tool: str, args: Mapping[str, Any],
                               today: date) -> WorkspaceResult:
        """One `catalogue` or `learning` call (`tool`) on the project `slug`: code builds the record's line from the
        arguments (`project_catalogue_write.write_record`, `today` the owner's day, the provenance from `call.origin`)
        and writes the registry under the generation it read, re-reading and rebuilding once on a conflict. Never
        raises: a refusal, a conflict twice and a store failure are results with nothing written. One `[Workspace]`
        line, `op=<tool>`, as every command."""
        started = time.monotonic()
        log = _LogFields(path=f"{_PROJECTS}/{slug}/")
        try:
            result = await self._record(call, slug, tool, args, today, log)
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
        self._log(tool, call, log, started)
        return result

    async def _record(self, call: WorkspaceCall, slug: str, tool: str, args: Mapping[str, Any], today: date,
                      log: _LogFields) -> WorkspaceResult:
        """A record written to a project's registry file. It writes with `_meta(call)`, which never sets `read_only`,
        so it never targets a file code keeps (a registry is the bot's own file)."""
        template = await self._registry_template(call.user_id, slug) if self._registry_template else None
        registries = tool_registries(template.registries(), tool) if template is not None else ()
        if template is None or not registries:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        learner = tool == LEARNER_RECORD_TOOL
        name_of = learner_kind if learner else kind_of
        if learner and str(args.get("op") or "").strip().lower() == OP_DUE_TODAY:
            return await self._due_today(call, slug, registries, today, log)
        if learner and str(args.get("op") or "").strip().lower() == OP_TOPIC_MAP:
            return await self._topic_map(call, slug, registries, today, log)
        if learner and str(args.get("op") or "").strip().lower() == OP_SEND_SHEET:
            return await self._send_sheet(call, slug, template, registries, args, today, log)
        if learner and str(args.get("op") or "").strip().lower() == OP_ITEM_STATE:
            return await self._item_state(call, slug, args, today, log)
        if learner and str(args.get("op") or "").strip().lower() == OP_COURSE:
            return await self._course(call, slug, template, registries, log)
        if learner and str(args.get("op") or "").strip().lower() in SESSION_OPS:
            return await self._session_op(call, slug, template, registries, args, today, log)
        kinds = [name_of(ledger) for ledger in registries]
        kind = str(args.get("kind") or "").strip().lower()
        ledger = next((r for r in registries if name_of(r) == kind), None)
        if ledger is None:
            log.result = "refused:kind"
            return WorkspaceResult(text=record_texts.refused(record_texts.reason_unknown_kind(kind, kinds)),
                                   failed=True)
        path = project_file_path(slug, ledger.path)
        log.path = path
        for attempt in (1, 2):
            text, generation = await self._registry_text(call.user_id, path)
            log_text, _ = await self._registry_text(call.user_id, project_file_path(slug, LOG_FILE))
            live = await self._project_files(call.user_id, slug) if ledger.field(REF_FIELD) is not None else None
            blocks_text = await self._blocks_text(call.user_id, slug, registries, ledger, args) if learner else None
            map_text = ((await self._registry_text(call.user_id, project_file_path(slug, COURSE_MAP_FILE)))[0]
                        if learner and ledger.role is RegistryRole.TARGETS else None)
            outcome = (write_learner_record(template, ledger, text, log_text, args, today=today,
                                            blocks_text=blocks_text, origin=word_origin_for(call.origin),
                                            map_text=map_text) if learner
                       else write_record(template, ledger, text, log_text, args, today=today,
                                         provenance=provenance_for(call.origin), live_paths=live))
            if not outcome.written:
                log.result = "refused:record"
                return WorkspaceResult(text=outcome.message, failed=True)
            data = outcome.text.encode("utf-8")
            check_file_size(path, data)
            try:
                entry = await self._store.put(call.user_id, path, data, self._meta(call), generation)
            except WorkspaceConflict:
                if attempt == 2:
                    raise
                continue
            log.gen, log.nbytes = str(entry.generation), len(data)
            generations: Dict[str, Optional[int]] = {path: entry.generation}
            message = outcome.message
            if learner and ledger.role is RegistryRole.PROFILE:
                note, seeded = await self._seed_course(call, slug, template, ledger, outcome.text, today)
                generations.update(seeded)
                if note:
                    message = f"{message}\n{note}"
            block = lesson_block_added(ledger, args, word_origin_for(call.origin)) if learner else ""
            if block:
                note = await self._open_lesson(call, slug, block)
                if note:
                    message = f"{message} {note}"      # one line: a records call answers one line per item
            return WorkspaceResult(text=message, generations=generations)
        raise WorkspaceConflict(path)  # unreachable: the second attempt returns or raises

    async def _item_state(self, call: WorkspaceCall, slug: str, args: Mapping[str, Any], today: date,
                          log: _LogFields) -> WorkspaceResult:
        """`learner_record`'s `item_state`: one state line written into the project's `course_map.md`
        (`course_record_write.write_item_state`) under the generation it read, re-read once on a conflict. A project
        with no map is refused with a `Tool error:`; the same line again on the same day writes nothing."""
        path = project_file_path(slug, COURSE_MAP_FILE)
        log.path = path
        for attempt in (1, 2):
            text, generation = await self._registry_text(call.user_id, path)
            outcome = write_item_state(text or None, args, today)
            if not outcome.written:
                log.result = "refused:record"
                return WorkspaceResult(text=outcome.message, failed=True)
            if outcome.text == text:
                return WorkspaceResult(text=outcome.message)
            data = outcome.text.encode("utf-8")
            check_file_size(path, data)
            try:
                entry = await self._store.put(call.user_id, path, data, self._meta(call), generation)
            except WorkspaceConflict:
                if attempt == 2:
                    raise
                continue
            log.gen, log.nbytes = str(entry.generation), len(data)
            return WorkspaceResult(text=outcome.message, generations={path: entry.generation})
        raise WorkspaceConflict(path)  # unreachable: the second attempt returns or raises

    async def _course(self, call: WorkspaceCall, slug: str, template: ProjectTemplate,
                      registries: Tuple[LedgerFile, ...], log: _LogFields) -> WorkspaceResult:
        """`learner_record`'s `course`: the project's course map, each part's items in order with their latest state,
        the target slots and the level the project's mode corrects up to (`course_record_write.course_result`); a note
        when the project holds no map. Writes nothing."""
        path = project_file_path(slug, COURSE_MAP_FILE)
        log.path = path
        map_text, _ = await self._registry_text(call.user_id, path)
        targets = next((r for r in registries if r.role is RegistryRole.TARGETS), None)
        targets_text = ((await self._registry_text(call.user_id, project_file_path(slug, targets.path)))[0]
                        if targets is not None and map_text.strip() else "")
        mode = await self._project_mode(call.user_id, slug) if self._project_mode is not None else None
        stage = (self._stage_level(template.project_type, mode)
                 if self._stage_level is not None and mode and template.project_type else None)
        return WorkspaceResult(text=course_result(map_text, targets, targets_text, stage))

    async def _seed_course(self, call: WorkspaceCall, slug: str, template: ProjectTemplate, profile: LedgerFile,
                           profile_text: str, today: date) -> Tuple[Optional[str], Dict[str, Optional[int]]]:
        """After a profile write: when the profile's language has a course pack and the project holds no course map,
        the seed's files written (`course_pack.seed_course`), each under the generation it read, the map last. Returns
        the tool's note (None when nothing is said) and the generations written. A conflict with another write re-reads
        every file and seeds again once (`seed_course` adds only what is still missing); a conflict that persists is a
        WARNING and a note saying the next profile write adds the map; any other failure is an ERROR. Never raises."""
        generations: Dict[str, Optional[int]] = {}
        if self._course_pack is None or template.project_type is None:
            return None, generations
        record = next((r for r in read_registry(profile_text, profile) if r.fields is not None), None)
        language = (record.fields or {}).get(_LANGUAGE_FIELD, "") if record is not None else ""
        pack = self._course_pack(template.project_type.value, language) if language else None
        if pack is None:
            return None, generations
        for attempt in (1, 2):
            try:
                seed = await self._seed_once(call, slug, template, pack, today, generations)
            except WorkspaceConflict as e:
                if attempt == 1:
                    continue
                logger.warning("[Workspace] course map not seeded project=%s user=%s: %s changed twice under the "
                               "seed; the next profile write seeds it", slug, call.user_id[:8], e)
                return course_seed_conflict(pack.language), generations
            except Exception as e:
                logger.error("❌ [Workspace] course map not seeded project=%s user=%s: %s: %s", slug, call.user_id[:8],
                             type(e).__name__, e, exc_info=True)
                return None, generations
            if seed is None:
                return None, generations
            logger.info("[Workspace] course map seeded project=%s user=%s pack=%s blocks=%d attempt=%d", slug,
                        call.user_id[:8], pack.code, seed.blocks_added, attempt)
            return course_seeded(pack.language, seed.blocks_added), generations
        return None, generations  # unreachable: the second attempt returns

    async def _seed_once(self, call: WorkspaceCall, slug: str, template: ProjectTemplate, pack: CoursePack, today: date,
                         generations: Dict[str, Optional[int]]) -> Optional[CourseSeed]:
        """One pass of the seed: every file it touches read with its generation, then written under it, the map last;
        each write's generation is added to `generations`. None when the project already holds a map. Raises
        WorkspaceConflict when a file changed since it was read."""
        texts: Dict[str, str] = {}
        held: Dict[str, int] = {}
        for relative in (COURSE_MAP_FILE, *(r.path for r in template.ledgers_with_role(RegistryRole.BLOCKS)),
                         *(r.path for r in template.ledgers_with_role(RegistryRole.TARGETS))):
            texts[relative], held[relative] = await self._registry_text(call.user_id, project_file_path(slug, relative))
        if texts[COURSE_MAP_FILE].strip():
            return None
        log_text, _ = await self._registry_text(call.user_id, project_file_path(slug, LOG_FILE))
        seed = seed_course(pack, template, texts, log_text, today)
        for relative in sorted(seed.files, key=lambda r: r == COURSE_MAP_FILE):   # the map last
            path = project_file_path(slug, relative)
            data = seed.files[relative].encode("utf-8")
            check_file_size(path, data)
            entry = await self._store.put(call.user_id, path, data, self._meta(call), held[relative])
            generations[path] = entry.generation
        return seed

    async def _due_today(self, call: WorkspaceCall, slug: str, registries: Tuple[LedgerFile, ...], today: date,
                         log: _LogFields) -> WorkspaceResult:
        """`learner_record`'s `due_today`: the round code composes now from the project's words file; nothing is
        written."""
        words = next((r for r in registries if r.role is RegistryRole.WORDS), None)
        if words is None:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        path = project_file_path(slug, words.path)
        log.path = path
        text, _ = await self._registry_text(call.user_id, path)
        mode = await self._project_mode(call.user_id, slug) if self._project_mode else None
        cap = await self._round_cap(call.user_id, slug, today) if self._round_cap else ROUND_CAP
        return WorkspaceResult(text=due_today_result(words, text, today, independent=mode == _INDEPENDENT_MODE,
                                                     cap=cap))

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
        """`learner_record`'s `topic_map`: the topics, each block's status computed now from the words, and the
        latest lesson, open while the project's open session is that block's lesson; nothing is written."""
        words = next((r for r in registries if r.role is RegistryRole.WORDS), None)
        blocks = next((r for r in registries if r.role is RegistryRole.BLOCKS), None)
        if words is None or blocks is None:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        path = project_file_path(slug, blocks.path)
        log.path = path
        words_text, _ = await self._registry_text(call.user_id, project_file_path(slug, words.path))
        blocks_text, _ = await self._registry_text(call.user_id, path)
        session, known = await self._session_now(call, slug)
        return WorkspaceResult(text=topic_map_result(words, words_text, blocks, blocks_text, today, session, known))

    async def _send_sheet(self, call: WorkspaceCall, slug: str, template: ProjectTemplate,
                          registries: Tuple[LedgerFile, ...], args: Mapping[str, Any], today: date,
                          log: _LogFields) -> WorkspaceResult:
        """`learner_record`'s `send_sheet`: the phrase sheet code renders from words.md as stored now (so an earlier item
        of the same records call is on it), returned as a delivery item the reply carries out. A lesson's sheet first
        writes the lesson's journal row (`lesson_row`), under the generation it read and re-read once on a conflict: the
        sheet goes out only once the row is written, since the row is how code knows the lesson closed. Only the owner's
        chat turn (`CHAT_ORIGIN`) sends a sheet: the chat handler delivers the reply's items there and nowhere else, so
        on any other run the file would be lost while the lesson counted as closed."""
        if call.origin != CHAT_ORIGIN:
            log.result = "refused:not_chat"
            return WorkspaceResult(text=SHEET_NOT_IN_CHAT, failed=True)
        words = next((r for r in registries if r.role is RegistryRole.WORDS), None)
        blocks = next((r for r in registries if r.role is RegistryRole.BLOCKS), None)
        journal = next((r for r in registries if r.role is RegistryRole.JOURNAL), None)
        if words is None:
            log.result = "refused:no_registry"
            return WorkspaceResult(text=record_texts.refused(record_texts.REASON_NO_REGISTRY), failed=True)
        log.path = project_file_path(slug, words.path)
        words_text, _ = await self._registry_text(call.user_id, log.path)
        blocks_text = (await self._registry_text(call.user_id, project_file_path(slug, blocks.path)))[0] if blocks else ""
        text, sheet = send_sheet_result(words, words_text, blocks, blocks_text, args, today)
        if sheet is None:
            # Nothing to send is an answer, not a refusal: a refused item of records is sent again, and would be empty
            # again.
            log.result = "empty" if text == SHEET_EMPTY else "refused:sheet"
            return WorkspaceResult(text=text, failed=text != SHEET_EMPTY)
        generations: Dict[str, Optional[int]] = {}
        if sheet.lesson is not None and journal is not None:
            path = project_file_path(slug, journal.path)
            for attempt in (1, 2):
                journal_text, generation = await self._registry_text(call.user_id, path)
                log_text, _ = await self._registry_text(call.user_id, project_file_path(slug, LOG_FILE))
                row = lesson_row(template, journal, journal_text, log_text, sheet, blocks, blocks_text, today)
                if row is None:          # the row is already there: the sheet sent again
                    break
                if not row.written:
                    log.result = "refused:record"
                    return WorkspaceResult(text=row.message, failed=True)
                data = row.text.encode("utf-8")
                check_file_size(path, data)
                try:
                    entry = await self._store.put(call.user_id, path, data, self._meta(call), generation)
                except WorkspaceConflict:
                    if attempt == 2:
                        raise
                    continue
                generations[path] = entry.generation
                log.gen, log.nbytes = str(entry.generation), len(data)
                break
        if sheet.lesson is not None:
            closing = await self._close_lesson_session(call, slug, sheet.lesson.block_id,
                                                       sheet.lesson.day.isoformat())
            text = texts.sheet_sent(sheet.title, len(sheet.phrases), closing)
        return WorkspaceResult(text=text, generations=generations, delivery_items=(sheet_delivery_item(sheet),))

    # --- the session record (`learning_session`) -------------------------------------------------------------------

    async def _fresh_session(self, call: WorkspaceCall, slug: str) -> Tuple[Optional[LearningSession], bool]:
        """The open session as the record holds it now, and whether it could be read; the run's own copy takes it
        (`read` True), so every later session read of this run sees the same one. (None, False): no record source, a
        failed read or no such project: not known, never "none open"."""
        if self._learning_sessions is None:
            return None, False
        try:
            project = await self._learning_sessions.get_project(call.user_id, slug)
        except Exception as e:
            logger.warning("[Workspace] session record not read project=%s: %s: %s", slug, type(e).__name__, e)
            return None, False
        if project is None:
            return None, False
        if call.run_session is not None:
            call.run_session.read, call.run_session.session = True, project.learning_session
        return project.learning_session, True

    async def _session_now(self, call: WorkspaceCall, slug: str) -> Tuple[Optional[LearningSession], bool]:
        """The open session this run knows and whether it is known: the run's copy (the run-start read as the run's
        own writes moved it), else the record read now, which then fills the copy (a run with no run-start read)."""
        known = call.run_session
        if known is not None and known.read:
            return known.session, True
        return await self._fresh_session(call, slug)

    @staticmethod
    def _session_applied(call: WorkspaceCall, session: Optional[LearningSession]) -> None:
        """After a session write this run applied: the run's own copy now holds `session` (None: closed)."""
        if call.run_session is not None and call.run_session.read:
            call.run_session.session = session

    async def _open_lesson(self, call: WorkspaceCall, slug: str, block: str) -> str:
        """The lesson phrase just recorded for `block` opens its lesson (`open_decision` by code); the note to append to
        the record's answer (a sentence, on the same line), "" when nothing is to be said. Never raises: the phrase is
        written whatever comes."""
        try:
            current, known = await self._session_now(call, slug)
            if not known or self._learning_sessions is None:
                return ""
            decision = open_decision(current, LESSON_KIND, block, by_code=True)
            if decision is OpenDecision.REFUSED_ANOTHER_OPEN and current is not None:
                return texts.lesson_not_opened(block, current.kind, current.item)
            if decision is not OpenDecision.OPEN:
                return ""
            started = call.run_session.started_at if call.run_session is not None else None
            opened = new_session(LESSON_KIND, "", [], block, started or datetime.now(timezone.utc))
            change = await self._learning_sessions.open_learning_session(call.user_id, slug, opened)
            if change is LearningSessionChange.APPLIED:
                self._session_applied(call, opened)
                return texts.lesson_opened_by_code(block)
            logger.warning("[Workspace] lesson not opened project=%s: the record answered %s", slug, change.value)
            await self._fresh_session(call, slug)
        except Exception as e:
            logger.error("[Workspace] lesson not opened project=%s: %s: %s", slug, type(e).__name__, e, exc_info=True)
        return ""

    async def _close_lesson_session(self, call: WorkspaceCall, slug: str, block: str, day: str) -> str:
        """The lesson's sheet was sent: the open session, when it is that block's lesson, closes, conditional on the
        session this run knows; when the record moved since, it is read again and the close tried once more on what is
        open now. Returns the sentence for the sheet's tool note, built after the close was tried ("" with no record
        source). Never raises: the sheet goes out whatever comes."""
        if self._learning_sessions is None:
            return ""
        try:
            current, known = await self._session_now(call, slug)
            for attempt in (1, 2):
                if not known:
                    break
                if current is None:
                    return texts.lesson_sheet_no_session(block, day)
                if current.kind != LESSON_KIND or current.item != block:
                    return texts.lesson_sheet_left_open(block, day, current.kind, current.item)
                change = await self._learning_sessions.close_learning_session(call.user_id, slug, expected=current)
                if change is LearningSessionChange.APPLIED:
                    self._session_applied(call, None)
                    return texts.lesson_sheet_closed(block, day)
                logger.warning("[Workspace] lesson session not closed project=%s: the record answered %s", slug,
                               change.value)
                if change is not LearningSessionChange.CHANGED or attempt == 2:
                    break
                current, known = await self._fresh_session(call, slug)
        except Exception as e:
            logger.error("[Workspace] lesson session not closed project=%s: %s: %s", slug, type(e).__name__, e,
                         exc_info=True)
        return texts.lesson_sheet_not_closed(block, day)

    async def _session_op(self, call: WorkspaceCall, slug: str, template: ProjectTemplate,
                          registries: Tuple[LedgerFile, ...], args: Mapping[str, Any], today: date,
                          log: _LogFields) -> WorkspaceResult:
        """`learner_record`'s `open` and `close` (kind session): the tutor's own session operations. Learner-run only
        (the `send_sheet` rule: `CHAT_ORIGIN`), and only when the session is known: the run's copy of the record (the
        run-start read, or the record read now by a run with none), against which every write is conditional
        (`expected`). A write the record moved under is refused with what is open now. Every refusal writes nothing and
        names its cause."""
        op = str(args.get("op") or "").strip().lower()
        kind_arg = str(args.get("kind") or "").strip().lower()

        def refuse(reason: str, result: str) -> WorkspaceResult:
            log.result = result
            return WorkspaceResult(text=record_texts.refused(reason), failed=True)

        if kind_arg not in ("", SESSION_KIND):
            return refuse(texts.REASON_SESSION_KIND_ONLY, "refused:session_kind")
        if call.origin != CHAT_ORIGIN:
            return refuse(texts.REASON_SESSION_NOT_LEARNER_RUN, "refused:not_chat")
        current, known = await self._session_now(call, slug)
        store = self._learning_sessions
        if not known or store is None:
            return refuse(texts.REASON_SESSION_NOT_READ, "refused:session_not_read")

        async def changed() -> WorkspaceResult:
            fresh, ok = await self._fresh_session(call, slug)
            if not ok:
                return refuse(texts.REASON_SESSION_NOT_READ, "refused:session_not_read")
            return refuse(texts.reason_session_changed(fresh.kind if fresh else None, fresh.item if fresh else None),
                          "refused:session_changed")

        if op == OP_OPEN:
            return await self._session_open(call, slug, current, store, args, refuse, changed)
        if current is None:
            return refuse(texts.REASON_SESSION_NOT_OPEN, "refused:no_session")
        outcome = clean_value(args.get(OUTCOME_PARAM) or "")
        if not outcome or len(outcome) > OUTCOME_MAX_CHARS:
            return refuse(texts.REASON_OUTCOME, "refused:outcome")
        change = await store.close_learning_session(call.user_id, slug, expected=current)
        if change is LearningSessionChange.CHANGED:
            return await changed()
        if change is not LearningSessionChange.APPLIED:
            return refuse(texts.REASON_SESSION_UNAVAILABLE, "refused:session_unavailable")
        self._session_applied(call, None)
        row = await self._session_close_row(call, slug, template, registries, current, outcome, today)
        return WorkspaceResult(text=texts.session_closed(current.kind, current.item, row))

    async def _session_open(self, call: WorkspaceCall, slug: str, current: Optional[LearningSession],
                            store: ProjectStorePort, args: Mapping[str, Any],
                            refuse: Callable[[str, str], WorkspaceResult],
                            changed: Callable[[], Awaitable[WorkspaceResult]]) -> WorkspaceResult:
        kind = clean_value(args.get(SESSION_KIND_PARAM) or "")
        item = clean_value(args.get("item") or "") or None
        why = clean_value(args.get("why") or "")
        raw_plan = args.get(SESSION_PLAN_PARAM)
        plan = [clean_value(step) for step in raw_plan] if isinstance(raw_plan, list) else []
        decision = open_decision(current, LESSON_KIND if kind.strip().lower() == LESSON_KIND else kind, item)
        if decision is OpenDecision.REFUSED_LESSON_KIND:
            if current is not None and current.kind == LESSON_KIND:
                return refuse(texts.reason_session_lesson_kind_open(current.item), "refused:lesson_kind")
            return refuse(texts.REASON_SESSION_LESSON_KIND_NONE_OPEN, "refused:lesson_kind")
        if decision is OpenDecision.REFUSED_ANOTHER_OPEN and current is not None:
            return refuse(texts.reason_another_session_open(current.kind, current.item), "refused:another_open")
        replace = decision is OpenDecision.REPLACE
        problem = session_text_problem(kind, why, plan, replace=replace)
        if problem is not None:
            return refuse(problem, "refused:session_text")
        if replace and current is not None:
            done = current.model_copy(update={"why": why, "plan": plan})
            change = await store.update_learning_session(call.user_id, slug, done, expected=current)
            text = texts.session_replaced(done.kind, done.item)
        else:
            started = call.run_session.started_at if call.run_session is not None else None
            done = new_session(kind, why, plan, item, started or datetime.now(timezone.utc))
            change = await store.open_learning_session(call.user_id, slug, done)
            text = texts.session_opened(kind, item)
        if change is LearningSessionChange.CHANGED:
            return await changed()
        if change is not LearningSessionChange.APPLIED:
            return refuse(texts.REASON_SESSION_UNAVAILABLE, "refused:session_unavailable")
        self._session_applied(call, done)
        return WorkspaceResult(text=text)

    async def _session_close_row(self, call: WorkspaceCall, slug: str, template: ProjectTemplate,
                                 registries: Tuple[LedgerFile, ...], closed: LearningSession,
                                 outcome: str, today: date) -> Optional[bool]:
        """The journal row of a close by the tutor (about note): True written; False, logged at ERROR, when it was not
        (the session is closed whatever comes); None, logged, when the project has no journal. Never raises."""
        journal = next((r for r in registries if r.role is RegistryRole.JOURNAL), None)
        if journal is None:
            logger.warning("[Workspace] session closed with no journal row project=%s: the template has no journal", slug)
            return None
        try:
            if self._journal_writer is None:
                raise RuntimeError("no journal writer is wired")
            await self._journal_writer.append_rows(
                call.user_id, slug, template, journal,
                [("note", texts.session_closed_entry(closed.kind, closed.item, outcome))], today, call.origin)
            return True
        except Exception as e:
            logger.error("[Workspace] session closed but its journal row was not written project=%s: %s: %s", slug,
                         type(e).__name__, e, exc_info=True)
            return False

    async def _registry_text(self, user_id: str, path: str) -> Tuple[str, int]:
        """A project file's text and generation; ("", 0) when it does not exist (a write then creates it)."""
        try:
            blob = await self._store.read(user_id, path)
        except FileNotFoundError:
            return "", 0
        return blob.data.decode("utf-8", errors="replace"), blob.entry.generation

    async def _project_files(self, user_id: str, slug: str) -> List[str]:
        """The live files of the project's folder, as workspace paths."""
        return [e.path for e in await self._store.list(user_id, f"{_PROJECTS}/{slug}/") if e.live]

    async def _drop_records(self, call: WorkspaceCall, path: str) -> Tuple[List[str], Dict[str, Optional[int]]]:
        """After `path` was deleted: remove every catalogue record of its project whose ref names it, each registry
        under the generation it read, re-read once on a conflict. Returns the result's lines and the registries'
        generations. A failure is logged and said, never raised: the file is deleted either way."""
        parts = path.split("/")
        if self._registry_template is None or len(parts) < 3 or parts[0] != _PROJECTS:
            return [], {}
        lines: List[str] = []
        updates: Dict[str, Optional[int]] = {}
        try:
            template = await self._registry_template(call.user_id, parts[1])
        except Exception as e:
            logger.error("❌ [Workspace] records of a deleted file not read user=%s: %s", call.user_id[:8], e)
            return [], {}
        ledgers = [r for r in (template.registries() if template is not None else ())
                   if r.role is RegistryRole.CATALOGUE and r.field(REF_FIELD) is not None]
        for ledger in ledgers:
            registry = project_file_path(parts[1], ledger.path)
            try:
                dropped = await self._drop_from(call, registry, ledger, path, updates)
            except Exception as e:
                logger.error("❌ [Workspace] records of a deleted file not removed user=%s registry=%s: %s",
                             call.user_id[:8], registry, e)
                lines.append(record_texts.records_not_dropped(ledger.path))
                continue
            if dropped:
                logger.info("[Workspace] records of a deleted file removed user=%s registry=%s ids=%s",
                            call.user_id[:8], registry, ",".join(dropped))
                lines.append(record_texts.records_dropped(ledger.path, dropped))
        return lines, updates

    async def _drop_from(self, call: WorkspaceCall, registry: str, ledger: LedgerFile, path: str,
                         updates: Dict[str, Optional[int]]) -> List[str]:
        """Drop the records of a deleted file from a registry. Written with `_meta(call)` like `_record`: it never
        targets a file code keeps."""
        for attempt in (1, 2):
            text, generation = await self._registry_text(call.user_id, registry)
            kept, dropped = drop_records_of(text, ledger, path)
            if not dropped:
                return []
            try:
                entry = await self._store.put(call.user_id, registry, kept.encode("utf-8"), self._meta(call),
                                              generation)
            except WorkspaceConflict:
                if attempt == 2:
                    raise
                continue
            updates[registry] = entry.generation
            return dropped
        raise WorkspaceConflict(registry)  # unreachable

    # -- background writes ------------------------------------------------------------------------------------------

    async def write_background(self, user_id: str, path: str, text: str, *, origin: str,
                               read_only: Optional[bool] = None) -> BackgroundWrite:
        """Create `path` with `text`, for code that stores a file without a model turn (the external task delivery).
        Not a model command: nothing is overwritten. A live file with the same origin is an earlier attempt of the
        same write and stays (REUSED); a live file with another origin is left alone (TAKEN). `read_only=True` marks the
        file it creates as kept by code (model commands then refuse to change it). Refusals
        (caps, size, path) raise WorkspaceRefused; a store failure propagates."""
        path = parse_workspace_path(path, writable=True)
        data = text.encode("utf-8")
        check_file_size(path, data)
        for _ in range(2):
            live = await self._store.list(user_id, "")
            existing = next((e for e in live if e.path == path), None)
            if existing is not None:
                return BackgroundWrite.REUSED if existing.origin == origin else BackgroundWrite.TAKEN
            check_caps(live, len(data))
            try:
                await self._store.put(user_id, path, data, WorkspaceWriteMeta(origin=origin, read_only=bool(read_only)), 0)
            except WorkspaceConflict:
                continue      # a concurrent writer took the path: look again
            return BackgroundWrite.WRITTEN
        return BackgroundWrite.TAKEN

    async def keep_copy_background(self, user_id: str, src: str, dst: str, *, origin: str) -> BackgroundWrite:
        """Copy the live file at workspace path `src` to `dst` byte for byte, for code that hands a file over without a
        model turn (a project inbox item's copy, decision `workspace_cases_root.md`). Not a model command: no gate,
        nothing is overwritten. A live file at `dst` with the same origin is an earlier attempt of the same copy and
        stays (REUSED); one with another origin is left alone (TAKEN). A missing source raises FileNotFoundError;
        refusals (caps, size, path) raise WorkspaceRefused; a store failure propagates."""
        src = parse_workspace_path(src)
        dst = parse_workspace_path(dst, writable=True)
        for _ in range(2):
            live = await self._store.list(user_id, "")
            existing = next((e for e in live if e.path == dst), None)
            if existing is not None:
                return BackgroundWrite.REUSED if existing.origin == origin else BackgroundWrite.TAKEN
            data = (await self._store.read(user_id, src)).data
            check_file_size(dst, data)
            check_caps(live, len(data))
            try:
                await self._store.put(user_id, dst, data, WorkspaceWriteMeta(origin=origin), 0)
            except WorkspaceConflict:
                continue      # a concurrent writer took the path: look again
            return BackgroundWrite.WRITTEN
        return BackgroundWrite.TAKEN

    async def live_paths(self, user_id: str, folder: str) -> FrozenSet[str]:
        """The paths of the live files in `folder` (a folder path ending in "/"), for code that picks a free name before
        it writes (the inbox secretary's batch). A store failure propagates."""
        folder = parse_workspace_path(folder, allow_folder=True, writable=True)
        if not folder.endswith("/"):
            raise WorkspaceRefused(f"live_paths needs a folder, got '{folder}'", reason="path")
        return frozenset(entry.path for entry in await self._store.list(user_id, folder))

    async def delete_background(self, user_id: str, path: str, *, origin: str) -> bool:
        """Delete the live file at `path` when code wrote it with `origin`, for code that takes back its own write (a
        lesson call kept for a post that failed). A file of another origin is never touched. The delete is conditional
        on the generation listed, so a file written again meanwhile stays. True when it was deleted; False when there is
        no such file, it has another origin, or it changed meanwhile. The deleted version stays in history; a store
        failure propagates."""
        path = parse_workspace_path(path, writable=True)
        entry = next((e for e in await self._store.list(user_id, path) if e.path == path), None)
        if entry is None or entry.origin != origin:
            return False
        try:
            await self._store.delete(user_id, path, entry.generation, WorkspaceDeleteMeta(deleted_by=origin))
        except (WorkspaceConflict, FileNotFoundError):
            logger.info("[Workspace] delete skipped %s: written or deleted meanwhile", path)
            return False
        return True

    async def prune_background(self, user_id: str, folder: str, *, origin: str, older_than: datetime) -> int:
        """Delete the live files in `folder` (a folder path ending in "/") that code wrote with `origin` and whose last
        write is before `older_than`, for code that keeps its own records for a set time (the inbox secretary's
        batches). A file of another origin is never touched. Each delete is conditional on the generation listed, so a
        file written again meanwhile stays; such a race and a file already gone are skipped. The deleted versions stay in
        history (restorable). Returns how many files were deleted; a store failure propagates."""
        folder = parse_workspace_path(folder, allow_folder=True, writable=True)
        if not folder.endswith("/"):
            raise WorkspaceRefused(f"prune needs a folder, got '{folder}'", reason="path")
        deleted = 0
        for entry in await self._store.list(user_id, folder):
            if entry.origin != origin or entry.updated >= older_than:
                continue
            try:
                await self._store.delete(user_id, entry.path, entry.generation, WorkspaceDeleteMeta(deleted_by=origin))
            except (WorkspaceConflict, FileNotFoundError):
                logger.info("[Workspace] prune skipped %s: written or deleted meanwhile", entry.path)
                continue
            deleted += 1
        return deleted

    async def replace_background(
        self, user_id: str, path: str, text: str, *, origin: str, fold_id: str,
        expected_generation: Optional[int] = None, read_only: Optional[bool] = None,
    ) -> WorkspaceEntry:
        """Set `path` to `text` (created when absent), for code that rewrites a file without a model turn (the project
        fold). The write is stamped `fire=fold_id`: a live file already stamped with it is the same fold applied
        earlier and is returned untouched. Written under the generation just read, or under `expected_generation` when
        the caller read the file earlier (0 = the file must be absent); a mismatch raises WorkspaceConflict, nothing is
        overwritten silently. Refusals (caps, size, path) raise WorkspaceRefused.

        Retry contract: the `fire` stamp only shows that the LIVE version is this fold's own write. If another write
        landed after it, a retry of the same fold re-applies (overwrites the newer write). A caller that may retry tracks the paths it
        already applied (the fold records them in its pending-fold record) and does not call again for one. One fold
        writes one path at most once: a second write to the same path under the same fold id is taken as already
        applied and dropped, so a fold composes all its edits to one path into a single write.

        `read_only`: None keeps the live version's flag (a new file is ordinary), True or False sets it, the way an
        OS sets a file's read-only bit."""
        return await self._write_guarded(user_id, path, text, origin, fold_id, expected_generation, append=False,
                                          read_only=read_only)

    async def append_background(
        self, user_id: str, path: str, text: str, *, origin: str, fold_id: str,
        expected_generation: Optional[int] = None, read_only: Optional[bool] = None,
    ) -> WorkspaceEntry:
        """Append `text` to `path` (created when absent); same stamp, idempotency and generation guard as
        `replace_background`. The appended text is added to the stored text as is: the caller supplies its own line
        breaks.

        Retry contract: the `fire` stamp only shows that the LIVE version is this fold's own write. If another write
        landed after it, a retry of the same fold re-applies (duplicates the appended text). A caller that may retry tracks the paths it
        already applied (the fold records them in its pending-fold record) and does not call again for one. One fold
        writes one path at most once: a second write to the same path under the same fold id is taken as already
        applied and dropped, so a fold composes all its edits to one path into a single write.

        `read_only`: None keeps the live version's flag (a new file is ordinary), True or False sets it, the way an
        OS sets a file's read-only bit."""
        return await self._write_guarded(user_id, path, text, origin, fold_id, expected_generation, append=True,
                                          read_only=read_only)

    async def replace_owner_file(self, user_id: str, path: str, text: str, *, origin: str,
                                 expected_generation: int) -> WorkspaceEntry:
        """Set an owner-only file (a project's `rules.md`) to `text`: the owner's save of a draft, the one write such a
        file takes (`parse_workspace_path(by_owner=True)`; any other path is refused). Written under
        `expected_generation` (0 = the file must be absent); another generation raises WorkspaceConflict and nothing is
        written. Refusals (caps, size, path) raise WorkspaceRefused."""
        path = parse_workspace_path(path, writable=True, by_owner=True)
        data = text.encode("utf-8")
        check_file_size(path, data)
        live = await self._store.list(user_id, "")
        existing = next((e for e in live if e.path == path), None)
        generation = existing.generation if existing is not None else 0
        if generation != expected_generation:
            raise WorkspaceConflict(path)
        if existing is None:
            check_caps(live, len(data))
        else:
            check_replace_caps(live, existing.size, len(data))
        return await self._store.put(user_id, path, data, WorkspaceWriteMeta(origin=origin), generation)

    async def _write_guarded(
        self, user_id: str, path: str, text: str, origin: str, fold_id: str, expected: Optional[int], *, append: bool,
        read_only: Optional[bool] = None,
    ) -> WorkspaceEntry:
        path = parse_workspace_path(path, writable=True)
        live = await self._store.list(user_id, "")
        existing = next((e for e in live if e.path == path), None)
        if existing is not None and existing.fire == fold_id:
            return existing                       # this fold's write already landed
        old = b""
        generation = 0
        if existing is not None:
            generation = existing.generation
            if append:
                blob = await self._store.read(user_id, path)
                old, generation = blob.data, blob.entry.generation
        if expected is not None and expected != generation:
            raise WorkspaceConflict(path)
        data = old + text.encode("utf-8")
        check_file_size(path, data)
        if existing is None:
            check_caps(live, len(data))
        else:
            check_replace_caps(live, existing.size, len(data))
        flag = read_only if read_only is not None else (existing.read_only if existing is not None else False)
        return await self._store.put(
            user_id, path, data, WorkspaceWriteMeta(origin=origin, fire=fold_id, read_only=flag), generation,
        )
