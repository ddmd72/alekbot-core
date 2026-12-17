"""LearningSignalReader — the code signals pending at the start of a Learning project's run
(`decisions/learning_run_start_signals.md`).

At the start of every Learning run (the owner's turn, the learning clock's run, a reminder's, a draft press), the
playbook pilot asks this reader (`PlaybookPilot.read_signals`), and the signals reach the pilot as a typed argument,
never as text. The reader reads the learner's files the finders need (today the words ledger, `words.md`) and runs the
finders (`learning_signal_finders.find_signals`) for the learner's day. Nothing is stored: a fact is pending while its
cause is in the files. A kind whose finder needs another file adds that read here.

Public interface:
    LearningSignalReader(template_of, workspace)
    pending(user_id, slug, day) -> tuple[CodeSignal, ...]
"""
from __future__ import annotations

from datetime import date
from typing import Awaitable, Callable, Optional, Tuple

from ..domain.learning_signal import CodeSignal
from ..domain.learning_signal_finders import find_signals
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import read_registry
from ..domain.project_template import LedgerFile, ProjectTemplate, RegistryRole
from ..ports.workspace_store_port import WorkspaceStorePort

# (user_id, slug) -> the project's composed template (the registry guard's `catalogues`); None: none.
TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]


class LearningSignalReader:
    """Works out a Learning project's pending code signals from its files (module docstring)."""

    def __init__(self, template_of: TemplateOf, workspace: WorkspaceStorePort) -> None:
        self._template_of = template_of
        self._workspace = workspace

    async def pending(self, user_id: str, slug: str, day: date) -> Tuple[CodeSignal, ...]:
        """Every signal pending in project `slug`'s files on the learner's `day`; none for a project whose template has
        no words ledger or whose words file is missing."""
        template = await self._template_of(user_id, slug)
        words = self._ledger(template, RegistryRole.WORDS) if template is not None else None
        if words is None:
            return ()
        text = await self._text(user_id, slug, words)
        if not text.strip():
            return ()
        return tuple(find_signals(read_registry(text, words), day))

    @staticmethod
    def _ledger(template: ProjectTemplate, role: RegistryRole) -> Optional[LedgerFile]:
        found = template.ledgers_with_role(role)
        return found[0] if found else None

    async def _text(self, user_id: str, slug: str, ledger: LedgerFile) -> str:
        try:
            blob = await self._workspace.read(user_id, project_file_path(slug, ledger.path))
        except FileNotFoundError:
            return ""
        return blob.data.decode("utf-8", errors="replace")
