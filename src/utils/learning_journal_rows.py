"""Journal rows code writes itself on a Learning project (a session the tutor closed, a session or lesson code closed).

Two services write them (`WorkspaceService` for a close by the tutor, `LearningSignalReader` for the 7-day close at a
run's start), and a service imports no other service, so the one write lives here: the rows go into journal.md in one
put under the generation read, re-read and rebuilt once on a conflict, the way `WorkspaceService._send_sheet` writes a
lesson's row.

Public interface:
    append_code_rows(store, user_id, slug, template, journal, rows, today, origin) -> None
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


async def _text(store: WorkspaceStorePort, user_id: str, path: str) -> Tuple[str, int]:
    try:
        blob = await store.read(user_id, path)
    except FileNotFoundError:
        return "", 0
    return blob.data.decode("utf-8", errors="replace"), blob.entry.generation


async def append_code_rows(store: WorkspaceStorePort, user_id: str, slug: str, template: ProjectTemplate,
                           journal: LedgerFile, rows: Sequence[Tuple[str, str]], today: date, origin: str) -> None:
    """Append `rows` ((about, entry), in order) to the project's journal as code's own rows, dated `today`, stamped with
    `origin`. Raises when a row is refused by the write rules or the file cannot be written (the caller logs it): a
    partial write never happens, the file is put once."""
    path = project_file_path(slug, journal.path)
    for attempt in (1, 2):
        text, generation = await _text(store, user_id, path)
        log_text, _ = await _text(store, user_id, project_file_path(slug, LOG_FILE))
        for about, entry in rows:
            outcome = code_journal_row(template, journal, text, log_text, about, entry, today)
            if not outcome.written:
                raise ValueError(f"journal row refused: {outcome.message}")
            text = outcome.text
        data = text.encode("utf-8")
        check_file_size(path, data)
        try:
            await store.put(user_id, path, data, WorkspaceWriteMeta(origin=origin), generation)
        except WorkspaceConflict:
            if attempt == 2:
                raise
            continue
        return
