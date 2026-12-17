"""LearningSignalReader — the code signals pending at the start of a Learning project's run
(`decisions/learning_run_start_signals.md`).

At the start of every Learning run (the owner's turn, the learning clock's run, a reminder's, a draft press), the
playbook pilot asks this reader (`PlaybookPilot.read_signals`), and the signals reach the pilot as a typed argument,
never as text. The reader reads the learner's files the finders need (today the words ledger, `words.md`) and runs the
finders (`learning_signal_finders.find_signals`) for the learner's day. Nothing is stored: a fact is pending while its
cause is in the files. A kind whose finder needs another file adds that read here.

The same read gives the lesson's state (`run_start`, owner 2026-12-17): with words.md it reads journal.md, and the
latest lesson is open while the journal holds no closing row for it (`learning_run_start.lesson_open`). A journal
that cannot be read leaves the lesson's state unknown (logged), never guessed; the signals still come.

Public interface:
    LearningSignalReader(template_of, workspace)
    run_start(user_id, slug, day) -> LearningRunStart
    pending(user_id, slug, day) -> tuple[CodeSignal, ...]
"""
from __future__ import annotations

from datetime import date
from typing import Awaitable, Callable, Optional, Tuple

from ..domain.learning_run_start import LearningRunStart, lesson_open
from ..domain.learning_signal import CodeSignal
from ..domain.learning_signal_finders import find_signals
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import read_registry
from ..domain.project_template import LedgerFile, ProjectTemplate, RegistryRole
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

# (user_id, slug) -> the project's composed template (the registry guard's `catalogues`); None: none.
TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]


class LearningSignalReader:
    """Works out a Learning project's pending code signals from its files (module docstring)."""

    def __init__(self, template_of: TemplateOf, workspace: WorkspaceStorePort) -> None:
        self._template_of = template_of
        self._workspace = workspace

    async def run_start(self, user_id: str, slug: str, day: date) -> LearningRunStart:
        """Every signal pending in project `slug`'s files on the learner's `day`, and whether its latest lesson is open;
        nothing known for a project whose template has no words ledger, and no signal and no open lesson when its words
        file is missing or empty."""
        template = await self._template_of(user_id, slug)
        words = self._ledger(template, RegistryRole.WORDS) if template is not None else None
        if template is None or words is None:
            return LearningRunStart()
        text = await self._text(user_id, slug, words)
        if not text.strip():
            return LearningRunStart(lesson_open=False)
        signals = tuple(find_signals(read_registry(text, words), day))
        return LearningRunStart(signals=signals, lesson_open=await self._lesson_open(user_id, slug, template, words, text))

    async def pending(self, user_id: str, slug: str, day: date) -> Tuple[CodeSignal, ...]:
        """The signals of `run_start` alone."""
        return (await self.run_start(user_id, slug, day)).signals

    async def _lesson_open(self, user_id: str, slug: str, template: ProjectTemplate, words: LedgerFile,
                           words_text: str) -> Optional[bool]:
        """Whether the latest lesson is open, journal.md read beside words.md (a template without a journal: no closing
        row can exist). None when the journal read fails (logged): no lesson card is placed on a guess."""
        journal = self._ledger(template, RegistryRole.JOURNAL)
        try:
            journal_text = await self._text(user_id, slug, journal) if journal is not None else ""
        except Exception as e:
            logger.warning("[LearningSignalReader] journal not read project=%s; the lesson's state is not known: %s: %s",
                           slug, type(e).__name__, e)
            return None
        return lesson_open(words, words_text, journal, journal_text)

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
