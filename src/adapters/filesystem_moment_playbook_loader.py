"""The moment playbook's files (`src/skills/playbook_moments/`): read once at startup, never shown in the skills
catalog (system skills are read from `src/skills/smart/` only). The tree is its own root, beside the old playbook tree,
which stays for the off path.

`load_moment_files` returns the raw text of every file by its path relative to the root; the grammar and the layout are
checked by `load_moment_playbook` (`domain/moment_playbook.py`), called once here so a broken tree fails startup.
Refused (PlaybookError naming the path): a missing root, a symlink, a file that is not UTF-8. Dot files are skipped.
"""
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Tuple

from ..domain.exceptions import PlaybookError
from ..domain.moment_playbook import load_moment_playbook

MOMENT_PLAYBOOK_PACKAGE_ROOT = Path(__file__).resolve().parent.parent / "skills" / "playbook_moments"


def load_moment_files(root: Path) -> Tuple[Dict[str, str], datetime]:
    """Every file under `root` (path relative to it, posix -> text) and the newest modification time."""
    if not root.is_dir():
        raise PlaybookError(f"{root}: the playbook root is not a directory")
    files: Dict[str, str] = {}
    newest = 0.0
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if path.is_symlink():
            raise PlaybookError(f"{path}: symlinks are not allowed in the playbook")
        if path.is_dir():
            continue
        try:
            files[relative.as_posix()] = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as e:
            raise PlaybookError(f"{path}: not UTF-8 text: {e}") from e
        newest = max(newest, path.stat().st_mtime)
    load_moment_playbook(files)
    return files, datetime.fromtimestamp(newest, tz=timezone.utc)
