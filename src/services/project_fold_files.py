"""The workspace side of the project fold (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5): what `ProjectFoldTask` reads and
writes in `projects/<slug>/`, and nothing it decides.

Reads: the live text and generation of a file, a file at a given generation (the input a pending fold was computed
from), the notes listing, the listing of the whole project folder (what a `workspace:` ref may name), the versions of a
file since a generation (to tell the fold's own landed write from someone else's). Writes: one path stamped with the
fold id under a generation guard (`replace_background` / `append_background`), and the archive (`write_background`,
create-only). Every write carries the fold's origin.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Dict, List, Optional, Sequence, Tuple

from ..domain.project_fold_task_keys import FOLD_ORIGIN
from ..domain.workspace import BackgroundWrite, WorkspaceEntry
from ..ports.workspace_store_port import WorkspaceStorePort

if TYPE_CHECKING:
    from .workspace_service import WorkspaceService


@dataclass
class LiveFiles:
    """Files as the fold found them: workspace path -> text ("" when absent) and generation (0 when absent)."""
    texts: Dict[str, str] = field(default_factory=dict)
    generations: Dict[str, int] = field(default_factory=dict)


class ProjectFoldFiles:
    """Reads and writes the fold's files; see the module docstring."""

    def __init__(self, workspace: "WorkspaceService", store: WorkspaceStorePort) -> None:
        self._workspace = workspace
        self._store = store

    async def read_live(self, user_id: str, paths: Sequence[str]) -> LiveFiles:
        """The live text and generation of each path (absent: "" and 0)."""
        files = LiveFiles()
        for path in paths:
            live = await self.live(user_id, path)
            files.texts[path], files.generations[path] = live if live is not None else ("", 0)
        return files

    async def live(self, user_id: str, path: str) -> Optional[Tuple[str, int]]:
        """`(text, generation)` of the live version, or None when there is none."""
        try:
            blob = await self._store.read(user_id, path)
        except FileNotFoundError:
            return None
        return blob.data.decode("utf-8", errors="replace"), blob.entry.generation

    async def read_at(self, user_id: str, path: str, generation: int) -> Optional[str]:
        """The text of that generation ("" for 0: the file was absent), or None when that version is gone."""
        if generation == 0:
            return ""
        try:
            blob = await self._store.read(user_id, path, generation=generation)
        except FileNotFoundError:
            return None
        return blob.data.decode("utf-8", errors="replace")

    async def note_paths(self, user_id: str, folder: str) -> List[str]:
        """The live files directly under `folder` (a path ending in "/"), sorted."""
        entries = await self._store.list(user_id, folder)
        return sorted(e.path for e in entries if e.live and "/" not in e.path[len(folder):])

    async def live_paths(self, user_id: str, folder: str) -> List[str]:
        """The live files anywhere under `folder` (a path ending in "/"), sorted."""
        entries = await self._store.list(user_id, folder)
        return sorted(e.path for e in entries if e.live)

    async def versions_after(self, user_id: str, path: str, generation: int) -> List[WorkspaceEntry]:
        """Every version of the path written after `generation`, oldest first."""
        entries = await self._store.list(user_id, path, include_versions=True)
        return sorted((e for e in entries if e.path == path and e.generation > generation),
                      key=lambda e: e.generation)

    async def own_version(self, user_id: str, path: str, fold_id: str, after: int) -> Optional[int]:
        """The generation of a version of the path stamped with `fold_id` written after `after`, or None."""
        own = [e.generation for e in await self.versions_after(user_id, path, after) if e.fire == fold_id]
        return max(own) if own else None

    async def write(self, user_id: str, path: str, text: str, *, fold_id: str, expected: int,
                    append: bool) -> WorkspaceEntry:
        """One stamped write under the generation guard; WorkspaceConflict when the live generation is not
        `expected`, WorkspaceRefused for caps and size."""
        write = self._workspace.append_background if append else self._workspace.replace_background
        return await write(user_id, path, text, origin=FOLD_ORIGIN, fold_id=fold_id, expected_generation=expected)

    async def write_archive(self, user_id: str, path: str, text: str) -> BackgroundWrite:
        """The archive part, create-only: REUSED when an earlier attempt of the fold wrote it, TAKEN when another
        origin holds the path."""
        return await self._workspace.write_background(user_id, path, text, origin=FOLD_ORIGIN)
