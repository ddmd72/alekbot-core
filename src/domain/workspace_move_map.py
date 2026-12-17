"""The `cases/` move map (design `workspace_cases_root`, migration M2): where each old workspace path under `projects/`
goes, and how a text's references to such paths are rewritten. Used by `scripts/migration/workspace_cases_move.py`
for the files it moves, the references it rewrites and the reports it writes.

Pure: no I/O. The caller passes what only the store and the owner's records know: the owner's project slugs (every
project, closed ones included), the files the run moves (`moved`, old path -> new path, which also carries the F9
choice: a top-level file only one project's reminders use goes into that project's folder) and nothing else.

The map, the longest prefix first:
- `projects/cases/<rest>` -> `cases/<rest>`;
- `projects/<x>/<rest>`, x not a project -> `cases/<x>/<rest>`;
- `projects/<name>.<ext>` -> `cases/<name>.<ext>`;
- a binary file (by `workspace_kind`) goes to `binary_files/` instead of `cases/`, its `files/` segment dropped
  (`projects/<x>/files/scan.pdf` -> `binary_files/<x>/scan.pdf`);
- a project's path, and any path outside `projects/`, is not moved (None).
A project named `cases` is not special-cased here: the migration refuses to run while one exists.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import FrozenSet, List, Mapping, Optional, Set, Tuple

from .workspace import (
    MAX_PATH_CHARS,
    MAX_PATH_SEGMENTS,
    WORKSPACE_REF_PREFIX,
    is_fold_owned_path,
    is_owner_only_path,
    workspace_kind,
)

PROJECTS_ROOT = "projects/"
CASES_ROOT = "cases/"
BINARY_ROOT = "binary_files/"
_CASES_FOLDER = "cases"
_FILES_SEGMENT = "files"

# A path token in free text: `workspace:projects/...` or a bare `projects/...`, not preceded by a character that would
# make it part of a longer word or path (`playbook/projects/...`, `drive:projects/...`).
_TOKEN = re.compile(r"(?<![A-Za-z0-9_./:-])(workspace:)?(projects/[a-z0-9._/-]*)")


def _drop_files_segment(rest: str) -> str:
    """`<x>/files/<name>` -> `<x>/<name>`, `files/<name>` -> `<name>`: a binary leaves the `files/` folder it had to
    live in under `projects/`, because `binary_files/` holds binary files only."""
    segments = rest.split("/")
    for index in (1, 0):
        if len(segments) > index + 1 and segments[index] == _FILES_SEGMENT:
            del segments[index]
            break
    return "/".join(segments)


def _moved_rest(path: str, projects: FrozenSet[str]) -> Optional[str]:
    """The part of `path` kept under the new root, or None when the path does not move."""
    if not path.startswith(PROJECTS_ROOT):
        return None
    rest = path[len(PROJECTS_ROOT):]
    if not rest:
        return None
    head, slash, tail = rest.partition("/")
    if not slash:
        return rest                     # a top-level projects/<name>.<ext>
    if head == _CASES_FOLDER:
        return tail or None             # projects/cases/<rest>
    if head in projects:
        return None                     # a project's own folder
    return rest                         # projects/<x>/<rest>, x not a project


def map_old_path(path: str, projects: FrozenSet[str], kind: str,
                 overrides: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """The new path of the file `path`, or None when it stays where it is. `kind` is `workspace_kind(path)` ("text"
    or "binary", amendment F12). `overrides` (old path -> new path) wins over the map: the F9 choice for a top-level
    file one project's reminders use."""
    if overrides and path in overrides:
        return overrides[path]
    rest = _moved_rest(path, projects)
    if rest is None:
        return None
    if kind == "binary":
        return BINARY_ROOT + _drop_files_segment(rest)
    return CASES_ROOT + rest


def map_old_folder(folder: str, projects: FrozenSet[str]) -> Optional[str]:
    """The new folder of a folder reference (`folder` ends with "/"), or None when it stays. `projects/<x>/files/`
    -> `binary_files/<x>/`; any other moved folder -> its `cases/` folder."""
    if folder == f"{PROJECTS_ROOT}{_CASES_FOLDER}/":
        return CASES_ROOT
    rest = _moved_rest(folder, projects)
    if rest is None:
        return None
    segments = rest.rstrip("/").split("/")
    if segments[-1] == _FILES_SEGMENT and len(segments) <= 2:
        return BINARY_ROOT + "".join(segment + "/" for segment in segments[:-1])
    return CASES_ROOT + rest


def reminder_home(path: str, slug: str) -> Optional[str]:
    """F9: where a top-level `projects/<name>` that only project `slug`'s reminders use goes: that project's folder
    (`projects/<slug>/<name>`, a binary under its `files/`). None when that path is one the project's fold or owner
    keeps (its `state.md`, `log.md`, `rules.md`, ...): such a file goes to `cases/` as any other."""
    name = path[len(PROJECTS_ROOT):]
    target = f"{PROJECTS_ROOT}{slug}/{_FILES_SEGMENT + '/' if workspace_kind(path) == 'binary' else ''}{name}"
    if is_fold_owned_path(target) or is_owner_only_path(target):
        return None
    return target


def destination_problem(path: str) -> Optional[str]:
    """Why `path` cannot be a workspace path (the path rule's length and depth caps), or None."""
    if len(path) > MAX_PATH_CHARS:
        return f"longer than {MAX_PATH_CHARS} characters"
    if len(path.split("/")) > MAX_PATH_SEGMENTS:
        return f"deeper than {MAX_PATH_SEGMENTS} segments"
    return None


def _is_folder_token(path: str) -> bool:
    """A token names a folder when it ends with "/" or its last segment has no extension (a file name always has one,
    by the path rule)."""
    return path.endswith("/") or "." not in path.rsplit("/", 1)[-1]


def _map_token(path: str, projects: FrozenSet[str], moved: Mapping[str, str]) -> Optional[str]:
    """The new form of a `workspace:` token's path (through the map), or None when it stays."""
    if _is_folder_token(path):
        trailing = path.endswith("/")
        mapped = map_old_folder(path if trailing else path + "/", projects)
        return None if mapped is None else (mapped if trailing else mapped.rstrip("/"))
    return map_old_path(path, projects, workspace_kind(path), moved)


def _classify_bare(path: str, projects: FrozenSet[str], moved: Mapping[str, str]) -> Tuple[Optional[str], bool]:
    """A bare `projects/...` token: (its new form or None, whether it is reported as unknown). A project's path stays;
    a moved file, or a token naming a folder some moved file was in (or a path inside one), maps; anything else is
    left as it is and reported."""
    rest = path[len(PROJECTS_ROOT):]
    head = rest.split("/", 1)[0]
    if head in projects and head != _CASES_FOLDER:
        return None, False
    if path in moved:
        return moved[path], False
    top_folder = PROJECTS_ROOT + head + "/"
    folder = path.rstrip("/") + "/"
    inside_moved_folder = "/" in rest.rstrip("/") and any(src.startswith(top_folder) for src in moved)
    names_moved_folder = _is_folder_token(path) and any(src.startswith(folder) for src in moved)
    if inside_moved_folder or names_moved_folder:
        return _map_token(path, projects, moved), False
    return None, True


@dataclass(frozen=True)
class Rewrite:
    """A text with its references rewritten: the new text, each (old token, new token) replaced in order, and the
    bare tokens left alone because they name neither a project nor a moved file or folder."""

    text: str
    changes: Tuple[Tuple[str, str], ...] = ()
    unknown: Tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.changes)


def _split_token(raw: str) -> Tuple[str, str]:
    """A matched path without the trailing full stops of the sentence it ends (`projects/a.md.` -> `projects/a.md`)."""
    path = raw.rstrip(".")
    return path, raw[len(path):]


def rewrite_references(text: str, projects: FrozenSet[str], moved: Mapping[str, str]) -> Rewrite:
    """Rewrite every `workspace:projects/...` token through the map (the `moved` choice first) and every bare
    `projects/<x>...` token as `_classify_bare` decides; the `workspace:` prefix is kept."""
    changes: List[Tuple[str, str]] = []
    unknown: List[str] = []

    def replace(match: "re.Match[str]") -> str:
        prefix = match.group(1) or ""
        path, tail = _split_token(match.group(2))
        if path in ("projects", "projects/") or not path.startswith(PROJECTS_ROOT):
            return match.group(0)
        if prefix:
            new = _map_token(path, projects, moved)
        else:
            new, is_unknown = _classify_bare(path, projects, moved)
            if is_unknown:
                unknown.append(path)
        if new is None or new == path:
            return match.group(0)
        changes.append((prefix + path, prefix + new))
        return prefix + new + tail

    rewritten = _TOKEN.sub(replace, text)
    return Rewrite(text=rewritten, changes=tuple(changes), unknown=tuple(unknown))


def rewrite_path_value(value: str, projects: FrozenSet[str], moved: Mapping[str, str]) -> Optional[str]:
    """A stored path field (a reminder's `workspace_file`, an inbox item's `file_ref`), with or without its
    `workspace:` prefix: its new value, or None when it stays."""
    prefix = WORKSPACE_REF_PREFIX if value.startswith(WORKSPACE_REF_PREFIX) else ""
    path = value[len(prefix):]
    if not path.startswith(PROJECTS_ROOT):
        return None
    new = _map_token(path, projects, moved)
    return None if new is None or new == path else prefix + new


def referenced_paths(text: str) -> Set[str]:
    """Every `projects/...` path a text names, with or without the `workspace:` prefix."""
    found: Set[str] = set()
    for match in _TOKEN.finditer(text):
        path, _ = _split_token(match.group(2))
        if path.startswith(PROJECTS_ROOT) and path != PROJECTS_ROOT:
            found.add(path)
    return found
