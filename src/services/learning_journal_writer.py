"""LearningJournalWriter — the journal rows code writes itself on a Learning project (a session the tutor closed, a
session or lesson code closed).

Two services write them (`WorkspaceService` for a close by the tutor, `LearningSignalReader` for the 7-day close at a
run's start). A service imports no other service, so the one write lives in this class, built in composition and
injected into both: the rows go into journal.md in one put under the generation read, re-read and rebuilt once on a
conflict, the way `WorkspaceService._send_sheet` writes a lesson's row.

Public interface:
    LearningJournalWriter(store)
    append_rows(user_id, slug, template, journal, rows, today, origin) -> None
"""
from __future__ import annotations

from datetime import date
from typing import Sequence, Tuple

from ..domain.exceptions import WorkspaceConflict
from ..domain.learner_record_write import code_journal_row
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_template import LOG_FILE, LedgerFile, ProjectTemplate
from ..domain.workspace import WorkspaceWriteMeta, check_file_size
from ..ports.workspace_store_port import WorkspaceStorePort


class LearningJournalWriter:
    """Appends code's own rows to a Learning project's journal (module docstring)."""

    def __init__(self, store: WorkspaceStorePort) -> None:
        self._store = store

    async def _text(self, user_id: str, path: str) -> Tuple[str, int]:
        try:
            blob = await self._store.read(user_id, path)
        except FileNotFoundError:
            return "", 0
        return blob.data.decode("utf-8", errors="replace"), blob.entry.generation

    async def append_rows(self, user_id: str, slug: str, template: ProjectTemplate, journal: LedgerFile,
                          rows: Sequence[Tuple[str, str]], today: date, origin: str) -> None:
        """Append `rows` ((about, entry), in order) to the project's journal as code's own rows, dated `today`, stamped
        with `origin`. Raises when a row is refused by the write rules or the file cannot be written (the caller logs
        it): a partial write never happens, the file is put once."""
        path = project_file_path(slug, journal.path)
        for attempt in (1, 2):
            text, generation = await self._text(user_id, path)
            log_text, _ = await self._text(user_id, project_file_path(slug, LOG_FILE))
            for about, entry in rows:
                outcome = code_journal_row(template, journal, text, log_text, about, entry, today)
                if not outcome.written:
                    raise ValueError(f"journal row refused: {outcome.message}")
                text = outcome.text
            data = text.encode("utf-8")
            check_file_size(path, data)
            try:
                await self._store.put(user_id, path, data, WorkspaceWriteMeta(origin=origin), generation)
            except WorkspaceConflict:
                if attempt == 2:
                    raise
                continue
            return
