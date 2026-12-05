"""The pilot's playbook tree (alek-ops design `project_pm_concept.md`, "Pilot"): read-only Markdown shipped in git, loaded
once at startup when the pilot is on (`composition/playbook_pilot_setup.py`), never shown in the skills catalog.

Layout under the root (`domain/playbook.py` holds the rules): every folder has an `index.md` listing each other child
on its own line, `- `<child>` — <what it is and when it applies>`, a folder with a trailing slash (`stall/`); a file's
path below the root has at most `MAX_DEPTH` segments; every file is `.md`, UTF-8, named in the workspace path alphabet.

A tree that breaks a rule fails startup, naming the path and the rule (`PlaybookError`): a missing root or `index.md`, a
child its folder's index does not list, a listed child that does not exist, a path too deep, a non-Markdown file, a
name outside the alphabet, a symlink, a file that is not UTF-8. Dot files (`.DS_Store`) are skipped.
"""
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Set

from ..domain.exceptions import PlaybookError
from ..domain.playbook import (
    ENTRY_EXTENSION, INDEX_FILE, MAX_DEPTH, PLAYBOOK_ROOT, SEGMENT, Playbook, PlaybookFile, index_children,
)
from ..domain.skill import sha256_text

PLAYBOOK_PACKAGE_ROOT = Path(__file__).resolve().parent.parent / "skills" / "playbook"


def load_playbook(root: Path) -> Playbook:
    """Every file under `root`, validated; raises PlaybookError naming the path at fault."""
    if not root.is_dir():
        raise PlaybookError(f"{root}: the playbook root is not a directory")
    files: Dict[str, PlaybookFile] = {}
    newest = 0.0
    for folder in [root, *sorted(p for p in root.rglob("*") if p.is_dir() and not _hidden(p, root))]:
        if folder.is_symlink():
            raise PlaybookError(f"{folder}: symlinks are not allowed in the playbook")
        rel_folder = folder.relative_to(root).as_posix()
        depth = 0 if rel_folder == "." else len(rel_folder.split("/"))
        if depth >= MAX_DEPTH:
            raise PlaybookError(f"{folder}: deeper than {MAX_DEPTH} levels below the playbook root")
        index = folder / INDEX_FILE
        if not index.is_file():
            raise PlaybookError(f"{folder}: missing {INDEX_FILE}")
        children = {p.name + ("/" if p.is_dir() else "") for p in folder.iterdir() if not p.name.startswith(".")}
        listed = index_children(_read(index))
        _check_listing(index, children - {INDEX_FILE}, set(listed))
        for child in sorted(folder.iterdir()):
            if child.name.startswith(".") or child.is_dir():
                continue
            if child.is_symlink():
                raise PlaybookError(f"{child}: symlinks are not allowed in the playbook")
            if not child.name.endswith(ENTRY_EXTENSION):
                raise PlaybookError(f"{child}: only {ENTRY_EXTENSION} files belong in the playbook")
            if not SEGMENT.fullmatch(child.name):
                raise PlaybookError(f"{child}: names use lowercase letters, digits, '-', '_' and '.' only")
            text = _read(child)
            path = PLAYBOOK_ROOT + child.relative_to(root).as_posix()
            files[path] = PlaybookFile(path=path, text=text, sha256=sha256_text(text))
            newest = max(newest, child.stat().st_mtime)
        if depth and not SEGMENT.fullmatch(folder.name):
            raise PlaybookError(f"{folder}: names use lowercase letters, digits, '-', '_' and '.' only")
    seen: dict = {}
    for f in (files.values() if isinstance(files, dict) else files):
        if f.is_index:
            continue
        if f.tag in seen:
            raise PlaybookError(f"{f.path}: its tag <{f.tag}> is already {seen[f.tag]}'s; entry names are unique")
        seen[f.tag] = f.path
    return Playbook(files=files, updated=datetime.fromtimestamp(newest, tz=timezone.utc))


def _hidden(path: Path, root: Path) -> bool:
    return any(part.startswith(".") for part in path.relative_to(root).parts)


def _check_listing(index: Path, children: Set[str], listed: Set[str]) -> None:
    unlisted = sorted(children - listed)
    if unlisted:
        raise PlaybookError(f"{index}: does not list {', '.join(unlisted)} (one line per child: - `<child>` — <what>)")
    missing = sorted(listed - children - {INDEX_FILE})
    if missing:
        raise PlaybookError(f"{index}: lists {', '.join(missing)}, which is not in the folder")


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        raise PlaybookError(f"{path}: not UTF-8 text: {e}") from e
