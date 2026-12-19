"""Agent workspace — Smart's own persistent working files (docs/10_rfcs/AGENT_WORKSPACE_RFC.md).

Pure: the path rule, kinds, caps, reminder-field values, line windows, exact-string replacement and every text the
`workspace` tool shows. No I/O: WorkspaceService (services/) does the work through WorkspaceStorePort.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import (
    TYPE_CHECKING, Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple,
)

from pydantic import BaseModel

from .agent import DeliveryItem
from .drive_ref import REF_PREFIX as DRIVE_REF_PREFIX
from .exceptions import WorkspaceFileTooLarge, WorkspaceRefused
from .project_template import LOG_FILE as PROJECT_LOG_FILE
from .skill import SKILL_FILE_EXTENSIONS

if TYPE_CHECKING:
    from .learning_run_start import RunSession
    from .playbook import Playbook

# The projects folder's name, as `project_fold_inputs.PROJECTS_FOLDER` spells it (not imported: that module pulls in
# the fold's whole vocabulary).
_PROJECTS_FOLDER = "projects"

WORKSPACE_TOOL = "workspace"
WORKSPACE_REF_PREFIX = "workspace:"
COMMANDS: Tuple[str, ...] = (
    "view", "create", "str_replace", "insert", "delete", "rename", "copy", "history", "restore", "grep",
)
MUTATING_COMMANDS = frozenset({"create", "str_replace", "insert", "delete", "rename", "copy", "restore"})

FOLDERS: Tuple[str, ...] = ("cases/", "projects/", "references/", "scratch/", "binary_files/")
TEXT_FOLDERS: Tuple[str, ...] = ("cases/", "projects/", "references/", "scratch/")
CASES_FOLDER = "cases/"
BINARY_FOLDER = "binary_files/"

# The one-time move of the bot's own files out of `projects/` into `cases/` (decision `workspace_cases_root.md`): the
# move's deletions carry MOVE_ORIGIN (a view of an old path then says where the file went), its reverse's
# MOVE_BACK_ORIGIN, and every file it writes is stamped `fire=MOVE_FIRE` (a resumed run knows its own puts).
MOVE_ORIGIN = "background:cases-move"
MOVE_BACK_ORIGIN = "background:cases-move-back"
MOVE_FIRE = "cases-move"
MOVE_REFS_FIRE = "cases-move-refs"  # a file whose links the move rewrote in place
SCRATCH_FOLDER = "scratch/"
# Files under this folder are written by an outside job, not by the bot; their text is read as outside content.
OUTSIDE_JOB_FOLDER = "scratch/inbox/"
# What code wrote about letters from outside (the inbox secretary's batches, one folder per box:
# `references/inbox/<type id>/`); their text is read as outside content.
SECRETARY_RECORDS_FOLDER = "references/inbox/"
TEXT_EXTENSIONS: Tuple[str, ...] = SKILL_FILE_EXTENSIONS

# Caps (D4, §6). Soft: two concurrent creates can land one file over.
MAX_FILES_PER_USER = 10_000
MAX_BYTES_PER_USER = 2 * 1024**3
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_FILE_BYTES = 3 * 1024 * 1024
# open_file inlines a whole text file into the orchestrator's context, so it refuses above this and points to `view`
# windows; the storage cap above is deliberately larger (§6).
OPEN_FILE_MAX_TEXT_BYTES = 512 * 1024
MAX_PATH_CHARS = 200
MAX_PATH_SEGMENTS = 8
VIEW_DEFAULT_LINES = 2000
VIEW_MAX_LINE_CHARS = 2000
VIEW_MAX_BYTES = 100 * 1024
# A view with no offset and no limit of a text longer than this shows an outline, not the text (D18; the memory
# tool's own threshold).
VIEW_FULL_MAX_CHARS = 16_000
OUTLINE_MAX_HEADINGS = 100
INSERT_END = -1
MULTI_MATCH_LINES = 20
LISTING_MAX_ENTRIES = 100
LISTING_DEFAULT_DEPTH = 3
GREP_DEFAULT_CONTEXT = 1
GREP_MAX_CONTEXT = 5
GREP_MAX_MATCHES = 50
GREP_MAX_OUTPUT_BYTES = 20 * 1024
GREP_MAX_SCAN_BYTES = 20 * 1024 * 1024
GREP_MAX_PATTERN_CHARS = 200

# The reminder field workspace_file (§8.3, D15): "remove" clears (the draft_skill vocabulary); fillers a model writes
# into unused fields mean "not provided", so the field is never cleared by accident.
REMOVE_VALUE = "remove"
_NOT_PROVIDED = frozenset({"", "none", "null", "n/a"})

# In the `instruction` parameter description of both NotesAgent tools (§8.3).
BINDING_INSTRUCTION_NOTE = (
    "When a workspace file is attached to the reminder, keep this short and let it refer to the file."
)
BINDING_ONE_REMINDER = "workspace_file applies to one reminder per request; create or update exactly one"
BINDING_NOT_APPLIED = "workspace_file was not applied"

_ALLOWED = re.compile(r"^[a-z0-9/._-]+$")
_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_FILE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*\.[a-z0-9]+$")
_FOLDER_NAMES = frozenset(f.rstrip("/") for f in FOLDERS)
_GENERATION_HINT = "generation must be a version number from history or a view header"


def _invalid(raw: str, rule: str) -> WorkspaceRefused:
    return WorkspaceRefused(f"invalid workspace path '{raw}': {rule}", reason="path")


_OWNER_ONLY = re.compile(r"^projects/[a-z0-9][a-z0-9-]*/rules\.md$")


def is_owner_only_path(path: str) -> bool:
    """True for a project's `rules.md` (PROJECT_CHANNELS_RFC §5.3): the owner's own lines, written only by the owner. No model
    command and no background write changes it, moves it or removes it; the owner's save of a draft writes it
    (`WorkspaceService.replace_owner_file`, decision `project_owner_texts_by_draft.md`)."""
    return _OWNER_ONLY.fullmatch(path) is not None


_PROJECT = r"^projects/[a-z0-9][a-z0-9-]*/"
_FOLD_STATE = re.compile(_PROJECT + r"state\.md$")
_FOLD_LOG = re.compile(_PROJECT + r"log\.md$")
_FOLD_ARCHIVE = re.compile(_PROJECT + r"archive/.+$")   # the transcript archive (`project_archive.archive_paths`)
# A subproject's state file and the list of closed subprojects (`subproject_fold.CLOSED_SUBPROJECTS_FILE`).
_FOLD_SUBPROJECT = re.compile(_PROJECT + r"subprojects/[^/]+\.md$")


def is_fold_owned_path(path: str) -> bool:
    """True for the files of a project the fold owns (PROJECT_CHANNELS_RFC §5.5): its `state.md` (rewritten from the
    session at every fold), its `log.md` (the fold appends the session's lines) and every file of its transcript archive
    `archive/` (written once by the fold, the record of what was said), and every file of its `subprojects/` (a part's
    state file, and the list of closed parts). A model command never changes them; background writes (the fold, the
    module attach, the structure applier) do."""
    return _fold_owned_note(path) is not None


def _fold_owned_note(path: str) -> Optional[str]:
    """Why a model command may not change `path`, for the Tool note; None when it is not fold-owned."""
    if _FOLD_STATE.fullmatch(path):
        return (f"{path} is written by the project's fold: at each fold it is rebuilt from this session, so a change "
                "made here would collide with the fold or be lost. Keep what matters in the conversation and in the "
                "project's registry files; the fold carries it into the state file. You can read it with view")
    if _FOLD_LOG.fullmatch(path):
        return (f"{path} is the project's log, and only the project's fold writes it: at each fold it appends this "
                "session's lines, so a line written here would repeat one or fall out of order. Keep what matters in "
                "the conversation; the fold carries it into the log. You can read it with view")
    if _FOLD_ARCHIVE.fullmatch(path):
        return (f"{path} is in the project's transcript archive: the fold writes each part once, when turns leave the "
                "session, and it stays the record of what was said, so nothing changes it afterwards. You can read "
                "it with view")
    if _FOLD_SUBPROJECT.fullmatch(path):
        return (f"{path} is written by the project's fold: a part of the project keeps its state file here, rebuilt "
                "from the sessions at each fold, and the list of closed parts is rendered from the project's record, "
                "so a change made here would collide with the fold or be lost. You can read it with view")
    return None


# The owner's voice notes, each kept word for word as the transcriber returned it (VOICE_NOTES_RFC §10.2). Only the
# owner inbox's voice-note type writes here (a background write); a model command reads and copies, never changes.
VOICE_NOTES_FOLDER = "references/voice-notes/"


def is_code_owned_path(path: str) -> bool:
    """True for a file under `VOICE_NOTES_FOLDER`: a model command never changes, moves or deletes it; a background
    write (the voice-note type's) creates it, and a `copy` reads it as a source."""
    return path.startswith(VOICE_NOTES_FOLDER) and len(path) > len(VOICE_NOTES_FOLDER)


def _code_owned_note(path: str) -> Optional[str]:
    """Why a model command may not change `path`, for the Tool note; None when it is not code-owned."""
    if not is_code_owned_path(path):
        return None
    return (f"{path} is one of the owner's voice notes: what the owner dictated on the phone, kept word for word as the "
            "transcriber returned it, so that whatever is done with a note, the owner's own words stay as they were said. Only "
            "the code that receives the owner's notes writes this folder; nothing here is edited, moved or deleted. You can "
            "read it with view or grep, and copy it to another path to work on the copy")


FOREIGN_PROJECT = "foreign_project"     # the refusal reason of the path gate (`run_folder_refusal`)


def run_folder_sentence(slug: str) -> str:
    """What a run of project `slug` is told about its workspace where no project block says it (a project's reminder or
    its learning clock when the project has no channel)."""
    return (f"Its folder projects/{slug}/ is this run's whole workspace: it reads and writes only there; what the "
            "project needs from elsewhere comes through its inbox or from the owner.")


def path_project(path: str) -> Optional[str]:
    """The `<x>` of a path inside the subfolder `projects/<x>/` (a file under it, or the folder itself); None for any
    other path, a top-level `projects/<name>.md` and `projects/` included. Only code creates a folder under `projects/`
    (a project's create), so `<x>` is a project by construction (decision `workspace_cases_root.md`)."""
    segments = path.split("/")
    if len(segments) < 3 or segments[0] != _PROJECTS_FOLDER or not segments[1]:
        return None
    return segments[1]


def _is_top_level_project_file(path: str) -> bool:
    """A file directly under `projects/` (`projects/<name>.<ext>`), where every entry is a project's folder."""
    segments = path.split("/")
    return len(segments) == 2 and segments[0] == _PROJECTS_FOLDER and bool(segments[1])


def in_run_folder(path: str, room: str) -> bool:
    """True when a run of project `room` may touch `path`: a path in its own folder `projects/<room>/`."""
    return path_project(path) == room


def _rest_under_projects(path: str) -> str:
    return path[len(_PROJECTS_FOLDER) + 1:]


def _project_write_note(path: str, project: str) -> str:
    """R1: a run of no project writes under a project's folder."""
    return (f"{path} is under projects/{project}/; nothing was written. projects/ holds only the folders of the "
            "owner's projects, each with or without a channel: view projects/ lists them, and open_projects names them "
            f"where it is shown. If {project} is one of his projects, reading its folder stays open to you and is part "
            "of your work, but only that project's own runs write it, because its conversation keeps the folder and "
            "folds into it, so a change written from here is one that conversation would never learn of and could "
            f"overwrite. To give project {project} what you meant to put there, delegate manage_project to put it in "
            f"project {project}'s inbox, where it waits for the owner's next word in the project's channel; if this "
            f"run cannot delegate manage_project, or it refuses, tell the owner what project {project} should get. "
            f"Only if {project} is not one of his projects, this is your own work: write it at "
            f"cases/{_rest_under_projects(path)}")


def _top_level_note(path: str) -> str:
    """R3: a run of no project writes a file directly under `projects/`."""
    return (f"{path} would sit directly under projects/, where every entry is the folder of one of the owner's "
            "projects, each with or without a channel, and none is a file of your own. Your own long-running work — a "
            "plan, a running record, the working file of a recurring job or a reminder — lives in cases/. Nothing was "
            f"written. Write it at cases/{_rest_under_projects(path)}")


def _outside_run_folder_note(path: str, room: str, *, writing: bool) -> str:
    """RP: a run of project `room` touches a path outside its own folder."""
    head = (f"{path} is outside projects/{room}/, and this run belongs to project {room}. A project's run works only "
            "in its own folder, because the project's conversation should carry only the project's own work and "
            f"people other than the owner may read its channel. Nothing was {'written' if writing else 'read'}.")
    other = path_project(path)
    if not writing:
        tail = ("What this project needs from elsewhere reaches it through its inbox: ask the owner to bring it here, "
                "or to send it to this project from his main chat or from the other project's channel.")
    elif other is not None:
        tail = (f"To give project {other} something, delegate manage_project to put it in project {other}'s inbox, "
                "where it waits for the owner in that project's channel; if this run cannot delegate manage_project, "
                f"or it refuses, tell the owner what project {other} should get.")
    else:
        tail = (f"This project's own work goes under projects/{room}/ (a binary file under projects/{room}/files/). "
                "Work that belongs to no project is kept from the owner's main chat: tell him what to keep there.")
    return (f"{head} {tail} If a skill or reminder of this run names {path}, tell the owner it points outside this "
            "project's folder")


def run_folder_refusal(path: str, room: Optional[str], *, writing: bool) -> Optional[WorkspaceRefused]:
    """The path gate (decision `workspace_cases_root.md`): what a run may touch, decided by the path and the run's
    project `room` (code-set, `run_project.current_run_project()`; None for a run of no project). None when allowed.

    - A run of no project reads everything; it writes no file under a project's folder `projects/<x>/` (R1: only that
      project's own runs write it, anything else reaches it through its inbox) and no file directly under `projects/`
      (R3: the bot's own work lives in `cases/`).
    - A run of project `room` reads and writes only its own folder `projects/<room>/`; any other path is refused (RP).
      The whole workspace ("") and `projects/` stay viewable: the caller scopes the listing to the run's folder.

    Every refusal is a `Tool note:` with reason FOREIGN_PROJECT."""
    if room is None:
        if not writing:
            return None
        project = path_project(path)
        if project is not None:
            return WorkspaceRefused(_project_write_note(path, project), reason=FOREIGN_PROJECT)
        if _is_top_level_project_file(path):
            return WorkspaceRefused(_top_level_note(path), reason=FOREIGN_PROJECT)
        return None
    if in_run_folder(path, room):
        return None
    if not writing and path in ("", f"{_PROJECTS_FOLDER}/"):
        return None
    return WorkspaceRefused(_outside_run_folder_note(path, room, writing=writing), reason=FOREIGN_PROJECT)


READ_ONLY = "read_only"                 # a model command tried to change a file that code keeps


def read_only_note(path: str) -> str:
    """The refusal the model reads (a `Tool note:`, so no final full stop: `refusal_line` adds it) when a command
    would change, move or delete a file marked read-only. The mark is set by the code that keeps the file, which adds
    to it or rebuilds it; the text says why the file is closed and what still works."""
    return (f"{path} is read-only: code keeps this file and adds to it, so a change made here would be lost or would "
            "break what the code writes next. Nothing you run changes, moves or deletes it. You can read it with "
            "view or grep, and copy it to another path to work on the copy")


def refusal_line(refused: WorkspaceRefused) -> str:
    """The line a model reads for a workspace refusal: a `Tool note:` naming what happened and the fix, or a
    `Tool error:` when the refusal says so (`WorkspaceRefused.error`)."""
    return f"Tool {'error' if refused.error else 'note'}: {refused}."


def parse_workspace_path(raw: object, *, allow_folder: bool = False, writable: bool = False,
                         by_model: bool = False, by_owner: bool = False, room: Optional[str] = None) -> str:
    """The path without its `workspace:` prefix (§6). `by_owner` is the owner's save of a draft: it writes an
    owner-only file and nothing else.

    The path gate (`run_folder_refusal`, for the run's project `room`) comes first, for a model command (`writable`
    and `by_model`) and for every read (not `writable`); background writes (`writable` without `by_model`) and the
    owner's save are never gated. Then, with `writable`, an owner-only file is refused; with `writable` and `by_model`
    a fold-owned file and a code-owned one (the voice notes) too. The gate goes first so the fold's and the owner's
    notes are reached only by a run of that project inside its own folder, where they are true.

    This is the one place those rules live."""
    path = _parse_workspace_path(raw, allow_folder=allow_folder, room=room)
    if by_owner:
        if not is_owner_only_path(path):
            raise WorkspaceRefused(f"{path} is not an owner's file", reason="path")
        return path
    if by_model or not writable:
        refused = run_folder_refusal(path, room, writing=writable)
        if refused is not None:
            raise refused
    if writable and is_owner_only_path(path):
        raise WorkspaceRefused(
            f"{path} is the owner's file: only the owner changes it; you can read it with view", reason="owner_only")
    if writable and by_model:
        note = _fold_owned_note(path)
        if note is not None:
            raise WorkspaceRefused(note, reason="fold_owned")
        note = _code_owned_note(path)
        if note is not None:
            raise WorkspaceRefused(note, reason="code_owned")
    return path


def _parse_workspace_path(raw: object, *, allow_folder: bool = False, room: Optional[str] = None) -> str:
    """The path without its `workspace:` prefix (§6). `room`, the run's project, picks the hints a refusal names (a
    project's run writes only under its own folder).

    With `allow_folder` (view, history) also "" for the whole workspace, or a folder prefix ending in "/"; a bare
    folder name or an extension-less last segment is read as a folder. Raises WorkspaceRefused naming the rule, or
    the right tool for a ref of another store (§7.3 "Wrong store").
    """
    text = str(raw if raw is not None else "").strip()
    if text.startswith(DRIVE_REF_PREFIX):   # the drive ref codec's prefix (MULTI_DRIVE_RFC §9), tagged or not
        raise WorkspaceRefused(
            f"'{text}' is on the user's drive, not in the workspace; open it through work_with_drive_files",
            reason="wrong_store",
        )
    if text.startswith("skill:"):
        raise WorkspaceRefused(
            f"'{text}' is a skill file, not a workspace file; open it with open_file", reason="wrong_store",
        )
    path = text[len(WORKSPACE_REF_PREFIX):] if text.startswith(WORKSPACE_REF_PREFIX) else text
    if path == "":
        if allow_folder:
            return ""
        raise _invalid(text, f"a path is required under projects/{room}/" if room is not None
                       else "a path is required, such as cases/<name>.md")
    if allow_folder and path.rstrip("/") in _FOLDER_NAMES and path.count("/") <= 1:
        return path.rstrip("/") + "/"
    if "/" not in path:
        where = (f"(a text file: under projects/{room}/; a binary file: under projects/{room}/files/)"
                 if room is not None else "(a text file: cases/, references/ or scratch/; a binary file: under binary_files/)")
        raise WorkspaceRefused(
            f"'{text}' is not a workspace path (paths start with cases/, projects/, references/, scratch/ or "
            f"binary_files/); to keep a chat file, use copy with source \"{text}\" and a destination path {where}",
            reason="wrong_store",
        )
    if len(path) > MAX_PATH_CHARS:
        raise _invalid(text, f"at most {MAX_PATH_CHARS} characters")
    if not _ALLOWED.fullmatch(path):
        raise _invalid(text, "use lowercase letters, digits, '-', '_', '.' and '/' only")
    is_folder = path.endswith("/")
    body = path[:-1] if is_folder else path
    if body.startswith("/") or body.endswith("/") or "//" in body:
        raise _invalid(text, "no leading '/', no trailing '/', no '//'")
    segments = body.split("/")
    if len(segments) > MAX_PATH_SEGMENTS:
        raise _invalid(text, f"at most {MAX_PATH_SEGMENTS} segments")
    if any(not _SEGMENT.fullmatch(s) for s in segments):
        raise _invalid(text, "every segment starts with a letter or digit; '.' and '..' are not allowed")
    if segments[0] + "/" not in FOLDERS:
        raise _invalid(text, "start with cases/, projects/, references/, scratch/ or binary_files/")
    if is_folder:
        if not allow_folder:
            raise _invalid(text, "a file path has no trailing '/'")
        return path
    if not _FILE_NAME.fullmatch(segments[-1]):
        if allow_folder:
            return path + "/"
        raise _invalid(text, "the file name needs an extension, e.g. .md")
    return path


_NAME_JUNK = re.compile(r"[^a-z0-9._-]+")
_NAME_REPEAT = re.compile(r"([-_.])\1+")


def _clean_name_part(text: str) -> str:
    text = _NAME_REPEAT.sub(r"\1", _NAME_JUNK.sub("-", text.lower()))
    text = _NAME_REPEAT.sub(r"\1", re.sub(r"-{2,}", "-", text))
    return text.strip("-_.")


def normalize_copy_name(raw: object) -> str:
    """The destination of a `copy` with its file name (the last segment) turned into what the path rule accepts.

    A chat attachment keeps the name the owner's device gave it (`Shed Plan (1).pdf`); the rule takes lowercase letters,
    digits, '-', '_' and '.', so such a name is lowercased, every other run of characters becomes one '-', repeated
    separators collapse and the extension stays. Only the last segment changes: a bad folder segment, a missing
    extension or an empty result is left as written, so `parse_workspace_path` refuses it as before."""
    text = str(raw if raw is not None else "").strip()
    prefix = WORKSPACE_REF_PREFIX if text.startswith(WORKSPACE_REF_PREFIX) else ""
    path = text[len(prefix):]
    head, sep, name = path.rpartition("/")
    if not sep or not name or "." not in name:
        return text
    stem, _, ext = name.rpartition(".")
    stem, ext = _clean_name_part(stem), _clean_name_part(ext)
    if not stem or not ext:
        return text
    return f"{prefix}{head}/{stem}.{ext}"


def workspace_kind(path: str) -> str:
    """`text` for the skill-file extensions (§6), else `binary`. UTF-8 is checked where the bytes are read."""
    return "text" if path.lower().endswith(TEXT_EXTENSIONS) else "binary"


def is_outside_written(path: str) -> bool:
    """True when the path lies under the folder where an outside job writes. Decided by the path alone."""
    return path.startswith(OUTSIDE_JOB_FOLDER) and len(path) > len(OUTSIDE_JOB_FOLDER)


# A project's copies of outside-content files handed to it through its inbox (`inbox_copy_path`): still outside content.
_PROJECT_INBOX_OUTSIDE = re.compile(r"^projects/[a-z0-9][a-z0-9-]*/inbox/outside/.+$")


def is_outside_content(path: str) -> bool:
    """True when the file's text came from outside the bot and is shown to a model wrapped as outside content: what an
    outside job wrote into its folder, the owner's voice-note transcripts (what a phone's microphone heard, whoever
    spoke; VOICE_NOTES_RFC §10.2), the inbox secretary's records of letters from outside (a model's transcription of
    what a source sent), and a project's copies of such files handed to it through its inbox
    (`projects/<slug>/inbox/outside/`). Decided by the path alone. Narrower uses that mean the outside job's folder only
    (the playbook inputs) keep `is_outside_written`."""
    return (is_outside_written(path) or (path.startswith(VOICE_NOTES_FOLDER) and len(path) > len(VOICE_NOTES_FOLDER))
            or (path.startswith(SECRETARY_RECORDS_FOLDER) and len(path) > len(SECRETARY_RECORDS_FOLDER))
            or _PROJECT_INBOX_OUTSIDE.fullmatch(path) is not None)


# The origin of a copy code keeps for a project inbox item (`:<item id>` follows): a repeat of the send reuses it.
INBOX_HANDOVER_ORIGIN = "background:inbox-handover"


def inbox_copy_path(source: str, target: str, item_id: str) -> str:
    """Where the copy of workspace file `source` handed to project `target`'s inbox is kept (decision
    `workspace_cases_root.md`): a binary file in the project's `files/`, an outside-content file under
    `inbox/outside/` (so it stays marked as such), any other text file under `inbox/`; named `<id8>-<name>`, `id8` the
    item id's first 8 characters, so two items never share a copy."""
    name = f"{item_id[:8]}-{source.rsplit('/', 1)[-1]}"
    if workspace_kind(source) == "binary":
        return f"{_PROJECTS_FOLDER}/{target}/files/{name}"
    if is_outside_content(source):
        return f"{_PROJECTS_FOLDER}/{target}/inbox/outside/{name}"
    return f"{_PROJECTS_FOLDER}/{target}/inbox/{name}"


def folder_of(path: str) -> str:
    return path.split("/", 1)[0] + "/"


_PROJECT_FILES = re.compile(r"^projects/[a-z0-9][a-z0-9-]*/files/[^/]+$")


def is_binary_path(path: str) -> bool:
    """True where only binary files live: the account-wide `binary_files/` and a project's own `files/` folder
    (`projects/<slug>/files/<name>`, that folder exactly). The one predicate every command and the opener ask; a
    project's `files/` cannot collide with the fold-owned `state.md`, `log.md` and `archive/`."""
    return folder_of(path) == BINARY_FOLDER or _PROJECT_FILES.fullmatch(path) is not None


def is_text(path: str, data: bytes) -> bool:
    """A text-kind extension AND valid UTF-8 (§6)."""
    if workspace_kind(path) != "text":
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def fire_key(note_id: str, due_at: datetime) -> str:
    """One reminder fire: the same note and due time on every Cloud Tasks re-run of it (§10 row 1)."""
    return f"reminder:{note_id}@{due_at.isoformat()}"


def parse_generation(raw: object) -> Optional[int]:
    """A version number (§5.3 R6, passed as a string). Fillers and "0" mean "not given"."""
    if isinstance(raw, bool):
        raise WorkspaceRefused(_GENERATION_HINT, reason="generation")
    text = str(raw if raw is not None else "").strip()
    if text.lower() in _NOT_PROVIDED or text == "0":
        return None
    if not (text.isascii() and text.isdigit()):
        raise WorkspaceRefused(_GENERATION_HINT, reason="generation")
    return int(text)


@dataclass(frozen=True)
class ReminderField:
    """The `workspace_file` value from the delegation context (§8.3): a value, "remove", or not provided."""

    value: Optional[str] = None
    clear: bool = False

    @property
    def provided(self) -> bool:
        return self.clear or self.value is not None


def parse_reminder_field(raw: object) -> ReminderField:
    if raw is None:
        return ReminderField()
    text = str(raw).strip()
    lowered = text.lower()
    if lowered == REMOVE_VALUE:
        return ReminderField(clear=True)
    if lowered in _NOT_PROVIDED:
        return ReminderField()
    return ReminderField(value=text)


def validate_workspace_file(raw: str) -> str:
    """The normalised path of a reminder's workspace file: any valid file path but one directly under `projects/` and
    a project's `log.md`; it need not exist yet — a first run may create it (§8.3). Whose reminder may keep its file in
    a project's folder is decided where the reminder's project is known (`reminder_workspace_file_refusal`)."""
    try:
        path = parse_workspace_path(raw)
    except WorkspaceRefused as e:
        raise WorkspaceRefused(f"workspace_file: {e}", reason="workspace_file") from e
    segments = path.split("/")
    if _is_top_level_project_file(path):
        raise WorkspaceRefused(
            f"workspace_file: {path} is refused: directly under projects/ every entry is the folder of one of the "
            "owner's projects, each with or without a channel, so no reminder's file can live there. A reminder's "
            f"working file is your own work and lives in cases/: pass cases/{segments[1]}. Nothing was saved.",
            reason="workspace_file",
        )
    if len(segments) == 3 and segments[0] == _PROJECTS_FOLDER and segments[2] == PROJECT_LOG_FILE:
        # PROJECT_CHANNELS_RFC §5.8: a project's log is the fold's record; no reminder is pointed at it.
        raise WorkspaceRefused(
            f"workspace_file: {path} is refused: under projects/, a folder's log.md is a project's log, which only "
            "the fold appends to after a session, and a reminder's run pointed at it could write into the record of "
            "what was decided and done. A project's own reminder keeps its file elsewhere in that project's folder "
            "(not a file the fold rebuilds); any other reminder's file lives in cases/.",
            reason="workspace_file",
        )
    return path


def reminder_workspace_file_refusal(path: str, reminder_project: Optional[str],
                                    turn_project: Optional[str] = None) -> Optional[str]:
    """Why a reminder whose project is `reminder_project` (None: an ordinary reminder) may not keep its file at `path`
    (a path `validate_workspace_file` passed), or None. A project's own reminder fires as that project's run, which
    works only in its folder; an ordinary reminder's runs could never write a project's folder. `turn_project`, the
    project whose channel the request comes from, picks which fix leads: there, that project's own reminder is one
    flag away and this run could not use cases/."""
    if reminder_project is not None:
        if in_run_folder(path, reminder_project):
            return None
        return (f"workspace_file: {path} is refused: this reminder is project {reminder_project}'s own and fires as "
                f"project {reminder_project}'s run, which works only in projects/{reminder_project}/ and could not "
                f"open that file. Nothing was saved. Pass a path under projects/{reminder_project}/.")
    project = path_project(path)
    if project is None:
        return None
    head = (f"workspace_file: {path} is in project {project}'s folder, and this reminder is not project {project}'s "
            "own: its runs could never change the file, because only that project's own runs write its folder. "
            "Nothing was saved.")
    if turn_project == project:
        return (f"{head} If this reminder is the project's own work, create it with context about_this_project: true "
                "and keep this path; an ordinary reminder keeps its file under cases/, and one that only reads this "
                "file leaves workspace_file empty and names the path in its instruction.")
    return (f"{head} A reminder's working file is your own work: pass a path under cases/. For a file the reminder "
            "only reads, leave workspace_file empty and name the path in its instruction. A file kept in project "
            f"{project}'s folder belongs to a reminder created in project {project}'s channel as that project's own.")


def binding_system_line(field: ReminderField) -> str:
    """The line code appends to NotesAgent's user message when the field is provided (§8.3, B3)."""
    if field.clear:
        return (
            "Tool note: the workspace file will be removed by code from the reminder you update in this request. "
            "Call update_self_reminder with its note_id even if nothing else changes."
        )
    return (
        f"Tool note: workspace_file={field.value} will be attached by code to the reminder you create or update in "
        "this request. Call update_self_reminder with its note_id even if nothing else changes. Keep the "
        "instruction short and let it refer to the file."
    )


# ---------------------------------------------------------------------------------------------------------------------
# Stored objects (§5.2, §13)
# ---------------------------------------------------------------------------------------------------------------------


class WorkspaceEntry(BaseModel):
    """One version of one file. `updated` is when this version was written (GCS timeCreated); `deleted_at` is when it
    stopped being live (GCS timeDeleted, noncurrent versions only). The deletion keys are read only on noncurrent
    versions: a live object can carry them after a delete that failed after its metadata patch (§5.3)."""

    path: str
    generation: int
    size: int
    updated: datetime
    origin: str = ""
    fire: Optional[str] = None
    write_id: Optional[str] = None
    live: bool = True
    deleted_at: Optional[datetime] = None
    deleted_by: Optional[str] = None
    deleted_fire: Optional[str] = None
    delete_id: Optional[str] = None
    renamed_to: Optional[str] = None
    restored_from: Optional[int] = None
    read_only: bool = False


class BackgroundWrite(str, Enum):
    """The outcome of `write_background`: the file was written, an earlier attempt's file (same origin) stays as it
    is, or the path holds a file with another provenance and is left alone."""

    WRITTEN = "written"
    REUSED = "reused"
    TAKEN = "taken"


class WorkspaceBlob(BaseModel):
    data: bytes
    entry: WorkspaceEntry


class WorkspaceWriteMeta(BaseModel):
    """Stamped on every put (§5.2); the adapter adds a fresh `write_id`."""

    origin: str
    fire: Optional[str] = None
    restored_from: Optional[int] = None
    read_only: bool = False


class WorkspaceDeleteMeta(BaseModel):
    """Patched onto the live version just before its delete (§5.2, B4); the adapter adds a fresh `delete_id`."""

    deleted_by: str
    deleted_fire: Optional[str] = None
    renamed_to: Optional[str] = None


# ---------------------------------------------------------------------------------------------------------------------
# Caps (§6)
# ---------------------------------------------------------------------------------------------------------------------


def check_caps(live: Sequence[WorkspaceEntry], adding_bytes: int) -> None:
    """Called only by commands that add a live file (create of a new path, copy, restore of a deleted file)."""
    if len(live) >= MAX_FILES_PER_USER:
        raise WorkspaceRefused(f"workspace full ({MAX_FILES_PER_USER} files); delete or merge first", reason="caps")
    if sum(e.size for e in live) + adding_bytes > MAX_BYTES_PER_USER:
        raise WorkspaceRefused(
            f"workspace full ({MAX_BYTES_PER_USER // (1024 * 1024)} MB); delete or merge first", reason="caps",
        )


def check_replace_caps(live: Sequence[WorkspaceEntry], old_size: int, new_size: int) -> None:
    """Byte cap for an overwrite of a live file (the file count does not change)."""
    if sum(e.size for e in live) - old_size + new_size > MAX_BYTES_PER_USER:
        raise WorkspaceRefused(
            f"workspace full ({MAX_BYTES_PER_USER // (1024 * 1024)} MB); delete or merge first", reason="caps",
        )


def check_file_size(path: str, data: bytes) -> None:
    if len(data) > MAX_FILE_BYTES:
        raise WorkspaceRefused(f"{path}: file over {MAX_FILE_BYTES // (1024 * 1024)} MB", reason="caps")
    if len(data) > MAX_TEXT_FILE_BYTES and is_text(path, data):
        stem, ext = os.path.splitext(path)
        raise WorkspaceRefused(
            f"{path}: text file over {MAX_TEXT_FILE_BYTES // (1024 * 1024)} MB — rename it to an archive name "
            f"(e.g. {stem}-archive-1{ext}) and start a new file",
            reason="caps",
        )


# ---------------------------------------------------------------------------------------------------------------------
# view windows (§6) and str_replace (§7.3)
# ---------------------------------------------------------------------------------------------------------------------


def _positive_int(raw: object) -> Optional[int]:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    text = str(raw).strip()
    if text.isascii() and text.lstrip("-").isdigit():
        n = int(text)
        return n if n > 0 else None
    return None


_HEADING = re.compile(r"^#{1,6}\s")
_INT = re.compile(r"-?\d+")


def _signed_int(raw: object) -> Optional[int]:
    """An integer a model may send as a number or a string; None for empty, zero, a bool or anything unreadable."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw or None
    text = str(raw).strip()
    return (int(text) or None) if _INT.fullmatch(text) else None


def view_window(offset: object, limit: object, total: int = 0) -> Tuple[int, int]:
    """(first line, line count). A negative offset counts from the end (-50 = the last 50 lines of `total`); an empty,
    zero or unreadable offset means 1; limit: empty, zero, negative or unreadable means the default (§6, D18)."""
    n = _signed_int(offset)
    if n is None:
        first = 1
    elif n > 0:
        first = n
    else:
        first = max(1, total + n + 1)
    return first, _positive_int(limit) or VIEW_DEFAULT_LINES


def is_whole_file_request(offset: object, limit: object) -> bool:
    """True when the view names no range at all: offset and limit both empty / 0 / unreadable (D18)."""
    return _signed_int(offset) is None and _positive_int(limit) is None


def is_long_text(text: str) -> bool:
    return len(text) > VIEW_FULL_MAX_CHARS


def render_outline(text: str, size: int) -> str:
    """What a long file shows instead of its text (D18): every markdown heading with its line number (at most
    OUTLINE_MAX_HEADINGS), then the hint on how to read a part."""
    lines = text.splitlines()
    headings = [(n, line) for n, line in enumerate(lines, 1) if _HEADING.match(line)]
    out = [f"{n:6d}\t{_cut_line(line)}" for n, line in headings[:OUTLINE_MAX_HEADINGS]]
    if len(headings) > OUTLINE_MAX_HEADINGS:
        out.append(f"…{len(headings) - OUTLINE_MAX_HEADINGS} more headings")
    out.append(
        f"(long file: {len(lines)} lines, {format_size(size)} — text not shown. Read a part with offset and limit; "
        "a negative offset reads from the end, -50 = the last 50 lines. Find lines with grep.)"
    )
    return "\n".join(out)


@dataclass(frozen=True)
class TextWindow:
    text: str
    first: int
    last: int
    total: int

    @property
    def cut(self) -> bool:
        return self.last < self.total


def number_lines(text: str, offset: object = None, limit: object = None) -> TextWindow:
    """`cat -n` lines (6-wide number, tab), each cut at 2,000 chars, the whole window at most 100 KB (§6)."""
    lines = text.splitlines()
    first, count = view_window(offset, limit, len(lines))
    out: List[str] = []
    used = 0
    for n in range(first, min(len(lines), first + count - 1) + 1):
        line = lines[n - 1]
        if len(line) > VIEW_MAX_LINE_CHARS:
            line = line[:VIEW_MAX_LINE_CHARS] + " …[line cut]"
        rendered = f"{n:6d}\t{line}"
        used += len(rendered.encode("utf-8")) + 1
        if out and used > VIEW_MAX_BYTES:
            break
        out.append(rendered)
    last = first + len(out) - 1 if out else min(first - 1, len(lines))
    return TextWindow(text="\n".join(out), first=first, last=last, total=len(lines))


def window_note(w: TextWindow) -> str:
    if w.total and w.first > w.total:
        return f"(the file has {w.total} lines; offset {w.first} is past the end)"
    if w.cut:
        return f"…lines {w.first}–{w.last} of {w.total}; view with offset={w.last + 1} to read on"
    return ""


@dataclass(frozen=True)
class Replacement:
    text: str
    first_line: int
    line_count: int


def apply_str_replace(path: str, text: str, old: str, new: str) -> Replacement:
    """Replace the one occurrence of `old` (§7.3). Refused when `old` is empty, absent or not unique."""
    if not old:
        raise WorkspaceRefused("old_str is empty; pass the exact text to replace", reason="no_match")
    count = text.count(old)
    if count == 0:
        raise WorkspaceRefused(f"old_str not found in {path}", reason="no_match")
    if count > 1:
        starts: List[int] = []
        at = text.find(old)
        while at != -1:
            starts.append(text.count("\n", 0, at) + 1)
            at = text.find(old, at + len(old))
        shown = ", ".join(str(n) for n in starts[:MULTI_MATCH_LINES])
        more = ", …" if count > MULTI_MATCH_LINES else ""
        raise WorkspaceRefused(
            f"found {count} matches of old_str in {path} at lines {shown}{more}; include more surrounding text",
            reason="multi_match",
        )
    index = text.index(old)
    return Replacement(
        text=text[:index] + new + text[index + len(old):],
        first_line=text.count("\n", 0, index) + 1,
        line_count=new.count("\n") + 1 if new else 0,
    )


def parse_insert_line(raw: object) -> int:
    """`insert_line`: 0 = top, -1 = end, else a line number. Absent or unreadable is refused (0 is a valid value)."""
    if isinstance(raw, bool) or raw is None or not _INT.fullmatch(str(raw).strip()):
        raise WorkspaceRefused(
            "insert needs insert_line: a line number, 0 for the top or -1 for the end", reason="insert_line",
        )
    return int(str(raw).strip())


def _ends_with_newline(text: str) -> bool:
    kept = text.splitlines(keepends=True)
    return bool(kept) and kept[-1] != kept[-1].splitlines()[0]


def apply_insert(path: str, text: str, insert_line: int, insert_text: str) -> Replacement:
    """Insert `insert_text` as whole lines after line `insert_line` (0 = top, -1 = end; D18). Never glues onto an
    existing line, never adds a blank line; the file's own trailing newline is kept; a trailing newline on
    `insert_text` changes nothing. Existing line endings are not rewritten."""
    if not insert_text:
        raise WorkspaceRefused("insert_text is empty; pass the lines to insert", reason="empty")
    parts = text.splitlines(keepends=True)
    total = len(parts)
    if not (-1 <= insert_line <= total):
        raise WorkspaceRefused(
            f"insert_line {insert_line} is out of range: the file has {total} lines; use 0..{total}, or -1 for the end",
            reason="insert_line",
        )
    at = total if insert_line == INSERT_END else insert_line
    before, after = "".join(parts[:at]), "".join(parts[at:])
    if before and not _ends_with_newline(before):
        before += "\n"
    body = insert_text.removesuffix("\n").removesuffix("\r")
    tail = "\n" if (after or _ends_with_newline(text)) else ""
    return Replacement(
        text=before + body + tail + after,
        first_line=at + 1,
        line_count=len((body + "\n").splitlines()),
    )


ECHO_CONTEXT_LINES = 1
ECHO_FULL_MAX_LINES = 10
ECHO_EDGE_LINES = 2


def render_mutation_echo(r: Replacement) -> str:
    """The changed block of the NEW text with one context line each side, in the `number_lines` format. A block over
    ECHO_FULL_MAX_LINES shows its first and last ECHO_EDGE_LINES lines and counts the rest. A deletion
    (`line_count` 0) shows only the lines around the cut: no block."""
    lines = r.text.splitlines()

    def show(n: int) -> str:
        line = lines[n - 1]
        if len(line) > VIEW_MAX_LINE_CHARS:
            line = line[:VIEW_MAX_LINE_CHARS] + " …[line cut]"
        return f"{n:6d}\t{line}"

    first, count = r.first_line, r.line_count
    last = first + count - 1
    out: List[str] = [show(n) for n in range(max(1, first - ECHO_CONTEXT_LINES), min(first, len(lines) + 1))]
    block = [n for n in range(first, last + 1) if n <= len(lines)]
    if len(block) > ECHO_FULL_MAX_LINES:
        hidden = len(block) - 2 * ECHO_EDGE_LINES
        out += [show(n) for n in block[:ECHO_EDGE_LINES]]
        out.append(f"   … {hidden} more lines …")
        out += [show(n) for n in block[-ECHO_EDGE_LINES:]]
    else:
        out += [show(n) for n in block]
    after_from = max(last + 1, first)
    out += [show(n) for n in range(after_from, min(after_from + ECHO_CONTEXT_LINES, len(lines) + 1))]
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------------------------------
# What view and history show (§7.4)
# ---------------------------------------------------------------------------------------------------------------------

def refuse_if_over(path: str, size: int, max_bytes: Optional[int] = None) -> None:
    """The store's read rule: a stored file over `max_bytes` (default MAX_FILE_BYTES) is refused from its size alone,
    before any byte is downloaded."""
    limit = MAX_FILE_BYTES if max_bytes is None else max_bytes
    if size > limit:
        raise WorkspaceFileTooLarge(f"{path}: file over {format_size(limit)}", size, limit)


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _when(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _day(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else ('es' if word.endswith('ch') else 's')}"


def binary_message(path: str) -> str:
    return f"{path} is binary; open it with open_file and file_ref workspace:{path}"


ORIGIN_MAX_CHARS = 80
_ORIGIN_PREFIXES: Tuple[str, ...] = ("background:", "voice:")
_ORIGIN_OUTSIDE = "outside"
_ORIGIN_RE = re.compile(r"[A-Za-z0-9_.:@\-]+")


def display_origin(origin: str) -> str:
    """The writer label shown in views and listings. The bot stamps `chat`, `background:<detail>` or `voice:<detail>`;
    an object stamped any other way (written outside the bot) shows as `outside`, so its metadata never reaches the
    model as free text. A label is one short line of plain token characters."""
    if not origin:
        return "unknown"
    known = origin == "chat" or origin.startswith(_ORIGIN_PREFIXES)
    if not known or len(origin) > ORIGIN_MAX_CHARS or not _ORIGIN_RE.fullmatch(origin):
        return _ORIGIN_OUTSIDE
    return origin


FIRE_MAX_CHARS = 120
_FIRE_RE = re.compile(r"[A-Za-z0-9_.:@+\-]+")


def display_fire(fire: str) -> str:
    """The fire key shown next to a writer: a single short line of token characters, else `outside`."""
    if len(fire) > FIRE_MAX_CHARS or not _FIRE_RE.fullmatch(fire):
        return _ORIGIN_OUTSIDE
    return fire


def _shown_target(renamed_to: Optional[str]) -> Optional[str]:
    """A rename target is shown only when it reads as a workspace path (never raw stored text)."""
    if not renamed_to:
        return None
    try:
        return parse_workspace_path(renamed_to)
    except WorkspaceRefused:
        return None


def render_view_header(entry: WorkspaceEntry, total_lines: int, *, version_view: bool = False) -> str:
    """Path, generation, size, last writer and time, plus a `read-only` mark for a file code keeps. Neutral (D17): it
    informs the model about the file, it is not a defence."""
    where = (
        f"version {entry.generation}, not current" if version_view and not entry.live
        else f"generation {entry.generation}"
    )
    fire = f" (fire {display_fire(entry.fire)})" if entry.fire else ""
    mark = " · read-only" if entry.read_only else ""
    return (
        f"[workspace:{entry.path} · {where}{mark} · {total_lines} lines · {format_size(entry.size)}\n"
        f" last written {_when(entry.updated)} by {display_origin(entry.origin)}{fire}]"
    )


def prior_generation_before_fire(versions: Sequence[WorkspaceEntry], fire: str) -> Optional[int]:
    """The newest version (live or noncurrent) written by anything but this fire (§7.4, B1)."""
    for v in sorted(versions, key=lambda e: e.generation, reverse=True):
        if v.fire != fire:
            return v.generation
    return None


def render_same_fire_line(prior_generation: Optional[int]) -> str:
    """§7.4 (B1): no state section is assumed (D16); the tool description says to work from the earlier version."""
    head = ("(this version was written by an earlier attempt of this same fire; its result may not have reached the "
            "user.\n")
    if prior_generation is None:
        return head + "The file did not exist before this fire.)"
    return head + f"The version before this fire is generation {prior_generation}.)"


@dataclass
class _Node:
    folders: Dict[str, "_Node"] = field(default_factory=dict)
    files: Dict[str, WorkspaceEntry] = field(default_factory=dict)

    def count(self) -> int:
        return len(self.files) + sum(f.count() for f in self.folders.values())

    def size(self) -> int:
        return sum(e.size for e in self.files.values()) + sum(f.size() for f in self.folders.values())


def parse_depth(raw: object) -> int:
    """`depth` of a folder view: empty, zero, negative or unreadable means the default (§7.4)."""
    return _positive_int(raw) or LISTING_DEFAULT_DEPTH


def parse_context(raw: object) -> int:
    """`context` of grep: empty, negative or unreadable means 1; 0 is allowed; above 5 means 5 (§7.4)."""
    if isinstance(raw, bool) or raw is None:
        return GREP_DEFAULT_CONTEXT
    text = str(raw).strip()
    if not (text.isascii() and text.lstrip("-").isdigit()):
        return GREP_DEFAULT_CONTEXT
    n = int(text)
    return GREP_DEFAULT_CONTEXT if n < 0 else min(n, GREP_MAX_CONTEXT)


def parse_flag(raw: object) -> bool:
    """A boolean a model may send as true/false, "true"/"false", "" or null; only an explicit yes is true."""
    if isinstance(raw, bool):
        return raw
    return str(raw if raw is not None else "").strip().lower() in ("true", "yes", "1")


# What each root holds, as a listing of the whole workspace or of one root says it (a run of no project).
ROOT_TAGS: Mapping[str, str] = {
    "cases/": "your own work carried between conversations: one file or folder per case",
    "projects/": ("the owner's projects, each with or without a channel, one folder each: read any; each is written "
                  "only by its own project's runs and receives things from elsewhere through its inbox"),
    "references/": "where things live and how to find them",
    "scratch/": "drafts, deleted 7 days after the last write",
    "binary_files/": "binary files that belong to no project",
}


def _run_folder_header(room: str, total: int) -> str:
    return (f"workspace (project {room}'s folder) — {_count(total, 'file')} — this run belongs to project {room} and "
            f"works only in projects/{room}/: a project's run sees no other folder, and what it needs from elsewhere "
            "comes through its inbox or from the owner")


def render_listing(prefix: str, entries: Sequence[WorkspaceEntry], depth: object = None,
                   room: Optional[str] = None) -> str:
    """A folder `view`: a tree of the live files, folders first then files, both alphabetical; folders deeper than
    `depth` levels below the viewed prefix collapse to a count and size; deleted files counted (§6, §7.4).

    A run of no project (`room` None) viewing the whole workspace sees every root, empty ones included, each with what
    it holds (`ROOT_TAGS`); a view of one root says it in its header. A run of project `room` viewing "" or
    `projects/` (its entries already scoped to its folder) reads a header that says so."""
    live = {e.path: e for e in entries if e.live}
    deleted = {e.path for e in entries if not e.live} - set(live)
    max_depth = parse_depth(depth)
    root = _Node()
    for path, e in live.items():
        rel = path[len(prefix):] if path.startswith(prefix) else path
        *folders, name = rel.split("/")
        node = root
        for part in folders:
            node = node.folders.setdefault(part, _Node())
        node.files[name] = e
    tagged = room is None and prefix == ""
    if tagged:
        for folder in FOLDERS:
            root.folders.setdefault(folder.rstrip("/"), _Node())
    label = f"workspace:{prefix}" if prefix else "workspace (all folders)"
    total = len(live)
    if room is not None and prefix in ("", f"{_PROJECTS_FOLDER}/"):
        lines = [_run_folder_header(room, total)]
    else:
        lines = [f"{label} — {_count(total, 'file')}" if total else f"{label} — empty"]
        if room is None and prefix in ROOT_TAGS:
            lines[0] += f" — {ROOT_TAGS[prefix]}"
    shown = 0
    collapsed = False

    def walk(node: _Node, level: int) -> None:
        nonlocal shown, collapsed
        indent = "  " * (level - 1)
        for name in sorted(node.folders):
            child = node.folders[name]
            if level > max_depth:
                collapsed = True
                lines.append(f"{indent}{name}/ · {_count(child.count(), 'file')} · {format_size(child.size())}")
                continue
            if tagged and level == 1:
                count = child.count()
                lines.append(f"{name}/ · {_count(count, 'file') if count else 'empty'} — {ROOT_TAGS[name + '/']}")
            else:
                lines.append(f"{indent}{name}/ · {_count(child.count(), 'file')}")
            walk(child, level + 1)
        for name in sorted(node.files):
            e = node.files[name]
            if shown >= LISTING_MAX_ENTRIES:
                return
            shown += 1
            lines.append(f"{indent}{name} · {format_size(e.size)} · {_day(e.updated)} · {display_origin(e.origin)}"
                         f"{' · read-only' if e.read_only else ''}")

    walk(root, 1)
    if collapsed:
        lines.append("(deeper folders are collapsed — view that folder to open it)")
    if shown >= LISTING_MAX_ENTRIES and shown < len(live):
        lines.append(f"…{len(live) - shown} more files not shown")
    if deleted:
        where = f"in this folder — history {prefix} lists them" if prefix else "— history with an empty path lists them"
        lines.append(f"({_count(len(deleted), 'deleted file')} {where})")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------
# grep (§7.4): git-grep-style output over the live text files of a scope
# ---------------------------------------------------------------------------------------------------------------------

GREP_TRAILER = "…more matches not shown — narrow path or pattern, or add files_only"
LineMatcher = Callable[[str], bool]


def matching_lines(text: str, matcher: LineMatcher) -> List[int]:
    """1-based numbers of the lines the matcher accepts; numbering is `view`'s (`splitlines`)."""
    return [n for n, line in enumerate(text.splitlines(), 1) if matcher(line)]


def _grep_windows(hits: Sequence[int], context: int, total: int) -> List[Tuple[int, int]]:
    """Context windows around the hits, overlapping or adjacent ones merged."""
    windows: List[Tuple[int, int]] = []
    for n in hits:
        lo, hi = max(1, n - context), min(total, n + context)
        if windows and lo <= windows[-1][1] + 1:
            windows[-1] = (windows[-1][0], max(windows[-1][1], hi))
        else:
            windows.append((lo, hi))
    return windows


def _cut_line(line: str) -> str:
    return line[:VIEW_MAX_LINE_CHARS] + " …[line cut]" if len(line) > VIEW_MAX_LINE_CHARS else line


def _searched_line(scope: str, files: Sequence[Tuple[str, str]]) -> str:
    """Where the grep looked: the file, or the live text files per top-level folder (alphabetical)."""
    word = f"{len(files)} text file{'' if len(files) == 1 else 's'}"
    if scope and not scope.endswith("/") and len(files) == 1:
        return f"searched {word}: {scope}"
    per: Dict[str, int] = {}
    for path, _ in files:
        per[folder_of(path)] = per.get(folder_of(path), 0) + 1
    if not per:
        return f"searched {word}"
    return f"searched {word}: " + ", ".join(f"{k} ({per[k]})" for k in sorted(per))


def render_grep(
    pattern: str,
    scope: str,
    files: Sequence[Tuple[str, str]],
    matcher: LineMatcher,
    *,
    context: int = GREP_DEFAULT_CONTEXT,
    files_only: bool = False,
    mark: Optional[Callable[[str, str], str]] = None,
) -> Tuple[str, int]:
    """(text, number of matches found) of a grep over `files` (path, decoded text), already in the order to show.

    `mark(path, text)`, when given, wraps a file's shown lines (not its path line) — used for outside-written files.

    A match is one matching line. At most GREP_MAX_MATCHES match lines and GREP_MAX_OUTPUT_BYTES are shown, then the
    trailer; the header counts everything found.
    """
    found = [(path, text, matching_lines(text, matcher)) for path, text in files]
    found = [f for f in found if f[2]]
    total = sum(len(f[2]) for f in found)
    where = scope or "workspace"
    if not found:
        head = f'grep "{pattern}" in {where} — no matches in {_count(len(files), "file")} searched'
        return head + "\n" + _searched_line(scope, files), 0
    context = max(0, min(context, GREP_MAX_CONTEXT))
    lines = [f'grep "{pattern}" in {where} — {_count(total, "match")} in {_count(len(found), "file")}']
    lines.append(_searched_line(scope, files))
    used = sum(len(x.encode("utf-8")) + 1 for x in lines)
    capped = False
    budget = GREP_MAX_MATCHES
    for path, text, hits in found:
        if files_only:
            block = [f"{path} · {_count(len(hits), 'match')}"]
        else:
            if budget <= 0:
                capped = True
                break
            taken = hits[:budget]
            if len(taken) < len(hits):
                capped = True
            budget -= len(taken)
            hit_set = set(hits)
            src = text.splitlines()
            block = [path]
            for k, (lo, hi) in enumerate(_grep_windows(taken, context, len(src))):
                if k:
                    block.append("--")
                block += [f"{n}{':' if n in hit_set else '-'}{_cut_line(src[n - 1])}" for n in range(lo, hi + 1)]
            if mark is not None and len(block) > 1:
                block = [path, mark(path, "\n".join(block[1:]))]
        size = sum(len(b.encode("utf-8")) + 1 for b in block)
        if used + size > GREP_MAX_OUTPUT_BYTES:
            capped = True
            break
        used += size
        lines += block
        if capped:
            break
    if capped:
        lines.append(GREP_TRAILER)
    return "\n".join(lines), total


def render_missing(path: str, versions: Sequence[WorkspaceEntry]) -> str:
    """A `view` of a path with no live object: who deleted it or where it went, with its versions (§7.4, D8)."""
    old = sorted((v for v in versions if v.path == path and not v.live), key=lambda v: v.generation, reverse=True)
    if not old:
        return f"workspace:{path} does not exist and never did."
    newest = old[0]
    when = _when(newest.deleted_at) if newest.deleted_at else "at an unknown time"
    by = f" by {display_origin(newest.deleted_by)}" if newest.deleted_by else ""
    target = _shown_target(newest.renamed_to)
    if target and newest.deleted_by == MOVE_ORIGIN:
        # The one-time move into cases/ (decision `workspace_cases_root.md`): the file lives on at its new path.
        return (f"workspace:{path} was moved to {target}; use that path. If a skill or reminder names the old path, "
                "tell the owner it needs updating.")
    if target:
        renamed_when = f"on {_when(newest.deleted_at)}" if newest.deleted_at else "at an unknown time"
        second = (
            f"It was renamed to {target} {renamed_when}{by}; use that path, and tell the owner the skill or reminder "
            "that names the old one needs updating (a reminder: manage_self_reminders, "
            f"context={{\"workspace_file\": \"{target}\"}})."
        )
    else:
        second = f"It was deleted {when}{by}."
    lines = [f"workspace:{path} does not exist.", f"{second} Versions kept:"]
    lines += [
        f"  {v.generation} · {_when(v.updated)} · {display_origin(v.origin)} · {format_size(v.size)}"
        for v in old[:LISTING_MAX_ENTRIES]
    ]
    if len(old) > LISTING_MAX_ENTRIES:
        lines.append(f"  …{len(old) - LISTING_MAX_ENTRIES} more")
    lines.append("Tell the user it is missing and offer `restore` with one of these generations. Do not recreate it.")
    return "\n".join(lines)


def _status(v: WorkspaceEntry) -> str:
    if v.live:
        return "current"
    when = f" {_when(v.deleted_at)}" if v.deleted_at else ""
    by = f" by {display_origin(v.deleted_by)}" if v.deleted_by else ""
    target = _shown_target(v.renamed_to)
    if target and v.deleted_by == MOVE_ORIGIN:
        return f"moved to {target}{when}"
    if target:
        return f"renamed to {target}{by}{when}"
    if v.deleted_by:
        return f"deleted{by}{when}"
    return f"replaced{when}"


def render_history(path: str, entries: Sequence[WorkspaceEntry]) -> str:
    """Versions newest first: generation, time, size, origin, fire, status (§7.3). A folder lists deleted files too."""
    if path == "" or path.endswith("/"):
        return _render_folder_history(path, entries)
    versions = sorted((e for e in entries if e.path == path), key=lambda e: e.generation, reverse=True)
    if not versions:
        return f"workspace:{path} has no history: it never existed."
    lines = [f"history of workspace:{path} — {_count(len(versions), 'version')}"]
    for v in versions[:LISTING_MAX_ENTRIES]:
        fire = f" · fire {display_fire(v.fire)}" if v.fire else ""
        restored = f" · restored from {v.restored_from}" if v.restored_from else ""
        lines.append(
            f"  {v.generation} · {_when(v.updated)} · {format_size(v.size)} · {display_origin(v.origin)}"
            f"{fire}{restored} · {_status(v)}"
        )
    if len(versions) > LISTING_MAX_ENTRIES:
        lines.append(f"  …{len(versions) - LISTING_MAX_ENTRIES} more")
    return "\n".join(lines)


def _render_folder_history(prefix: str, entries: Sequence[WorkspaceEntry]) -> str:
    newest: Dict[str, WorkspaceEntry] = {}
    counts: Dict[str, int] = {}
    for e in entries:
        counts[e.path] = counts.get(e.path, 0) + 1
        if e.path not in newest or e.generation > newest[e.path].generation:
            newest[e.path] = e
    label = f"workspace:{prefix}" if prefix else "workspace (all folders)"
    if not newest:
        return f"history of {label} — no files, now or before"
    rows = sorted(newest.values(), key=lambda e: (e.updated, e.generation), reverse=True)
    lines = [f"history of {label} — {_count(len(rows), 'file')}"]
    for e in rows[:LISTING_MAX_ENTRIES]:
        state = f"current, {format_size(e.size)}" if e.live else _status(e)
        lines.append(
            f"  {e.path} · {_count(counts[e.path], 'version')} · {state} · last written {_when(e.updated)} "
            f"by {display_origin(e.origin)}"
        )
    if len(rows) > LISTING_MAX_ENTRIES:
        lines.append(f"  …{len(rows) - LISTING_MAX_ENTRIES} more")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------
# References (§8.4) and one command's input / output (§7.6)
# ---------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class WorkspaceReferences:
    """What this run can see that may name a workspace path: loaded skills' (name, body) and the Router's
    `agent_notes` dicts (present on Router-routed runs; each carries `workspace_file`). Used only for delete / rename
    warnings (§8.4)."""

    skills: Tuple[Tuple[str, str], ...] = ()
    notes: Tuple[Mapping[str, Any], ...] = ()


def find_references(path: str, refs: WorkspaceReferences, new_path: Optional[str] = None) -> List[str]:
    warnings = [f'Warning: skill "{name}" names this path' for name, body in refs.skills if path in body]
    target = new_path or "<new path>"
    for note in refs.notes:
        named = str(note.get("workspace_file") or "")
        if named and named.removeprefix(WORKSPACE_REF_PREFIX) == path:
            warnings.append(
                f'Warning: reminder "{note.get("text", "")}" [{note.get("note_id", "")}] uses this workspace file; '
                f'update it (manage_self_reminders, context={{"workspace_file": "{target}"}}) or restore the file.'
            )
    return warnings


@dataclass(frozen=True)
class WorkspaceCall:
    """One command's context, built by the per-execution handler: who runs it, which fire, and the generations this
    execution has seen (a `create` over an existing path needs one, §7.3)."""

    user_id: str
    origin: str
    fire_key: Optional[str] = None
    known: Mapping[str, int] = field(default_factory=dict)
    # Generations whose LINE NUMBERS this execution has seen without viewing the file (a grep): they make an `insert`
    # at a middle line valid, and nothing else (D18).
    line_known: Mapping[str, int] = field(default_factory=dict)
    references: WorkspaceReferences = field(default_factory=WorkspaceReferences)
    # The run may read the read-only `playbook/` root (the project pilot's project turns, `domain/playbook.py`); False:
    # a `playbook/` path is refused by the path rule as before.
    playbook: bool = False
    # The call's own playbook tree (the project's slice, `domain/moment_index.py`); None: the service's tree.
    playbook_tree: Optional["Playbook"] = None
    # The record tools this run declares (`project_catalogue_write`: `catalogue`, `learning`): a registry one of them
    # writes is refused to create, str_replace and insert, which point to the tool. Empty: every registry write is
    # checked line by line as before (the main chat, a generation whose prefix predates the tools).
    record_tools: FrozenSet[str] = frozenset()
    # The run's own knowledge of a Learning project's session record (`learning_run_start.RunSession`): the run-start
    # read, moved by each session write the run applied. A mutable holder on purpose, shared by every call of the run.
    # None: the run holds none, and the tutor's session operations are refused.
    run_session: Optional["RunSession"] = None


@dataclass(frozen=True)
class WorkspaceResult:
    """Model-facing text and the session-map updates the handler applies (None removes a path); `delivery_items`: what
    the reply carries out to the user besides (a record tool's phrase sheet), delivered after it by the chat handler."""

    text: str
    failed: bool = False
    generations: Mapping[str, Optional[int]] = field(default_factory=dict)
    line_generations: Mapping[str, int] = field(default_factory=dict)
    delivery_items: Tuple[DeliveryItem, ...] = ()

