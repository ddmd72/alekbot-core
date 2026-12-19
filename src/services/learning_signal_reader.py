"""LearningSignalReader — what is pending at the start of a Learning project's run
(`decisions/learning_run_start_signals.md`).

At the start of every Learning run (the owner's turn, the learning clock's run, a reminder's, a draft press), the
playbook pilot asks this reader (`PlaybookPilot.read_run_start`), and the result reaches the pilot as a typed value, never
as text. The reader reads the learner's files the finders need (today the words ledger, `words.md`) and runs the finders
(`learning_signal_finders.find_signals`) for the learner's day. Nothing is stored for the signals: a fact is pending
while its cause is in the files. A kind whose finder needs another file adds that read here.

The same read gives the session (alek-ops `designs/learning_state_layer.md` §4.3): the project record's open session is
read at the run's start, and one whose last learner turn is `SESSION_EXPIRY` or more old is closed by code here, once,
conditionally on what was read (`close_learning_session`): only on `APPLIED` the journal rows are written (a note row
about the session, and for a lesson its own closing row), in one put under the generation read, with one conflict retry.
A failed row write after the close is logged at ERROR and never raised. A record that cannot be read leaves the session
"not read" (`LearningRunStart.session_read` False), never "none open": the tutor's session operations are then refused.

Public interface:
    LearningSignalReader(template_of, workspace, sessions=None, journal_writer=None)
    run_start(user_id, slug, day, now) -> LearningRunStart
    pending(user_id, slug, day, now) -> tuple[CodeSignal, ...]
"""
from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Awaitable, Callable, Optional, Protocol, Tuple

from ..domain import learner_record_texts as texts
from ..domain.learner_record_write import LESSON_ABOUT
from ..domain.learning_run_start import LearningRunStart
from ..domain.learning_session import (
    LESSON_KIND,
    LearningSession,
    LearningSessionChange,
    days_since_last_learner_turn,
    session_expired,
)
from ..domain.learning_signal import CodeSignal
from ..domain.learning_signal_finders import find_signals
from ..domain.project import Project
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import read_registry
from ..domain.project_template import LedgerFile, ProjectTemplate, RegistryRole
from ..domain.topic_map import latest_lesson, read_blocks, read_phrases
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .learning_journal_writer import LearningJournalWriter

CLOSE_ORIGIN = "code:session_close"      # the origin stamped on the journal rows code writes when it closes a session
NOTE_ABOUT = "note"


class SessionRecords(Protocol):
    """The project record's reads and conditional close the reader uses (`ProjectSessionService`)."""

    async def get_project(self, user_id: str, slug: str) -> Optional[Project]: ...

    async def close_learning_session(self, user_id: str, slug: str, *,
                                     expected: LearningSession) -> LearningSessionChange: ...


# (user_id, slug) -> the project's composed template (the registry guard's `catalogues`); None: none.
TemplateOf = Callable[[str, str], Awaitable[Optional[ProjectTemplate]]]


class LearningSignalReader:
    """Works out a Learning project's pending code signals and its open session at a run's start (module docstring)."""

    def __init__(self, template_of: TemplateOf, workspace: WorkspaceStorePort,
                 sessions: Optional[SessionRecords] = None,
                 journal_writer: Optional["LearningJournalWriter"] = None) -> None:
        self._template_of = template_of
        self._workspace = workspace
        self._sessions = sessions
        self._journal_writer = journal_writer

    async def run_start(self, user_id: str, slug: str, day: date, now: datetime) -> LearningRunStart:
        """Every signal pending in project `slug`'s files on the learner's `day`, and the open session at `now` (an
        expired one closed first); nothing known for a project whose template has no words ledger, and no signal when
        its words file is missing or empty."""
        template = await self._template_of(user_id, slug)
        words = self._ledger(template, RegistryRole.WORDS) if template is not None else None
        if template is None or words is None:
            return LearningRunStart(at=now)
        text = await self._text(user_id, slug, words)
        signals = tuple(find_signals(read_registry(text, words), day)) if text.strip() else ()
        session, read = await self._session(user_id, slug, template, words, text, day, now)
        return LearningRunStart(signals=signals, session=session, session_read=read, at=now)

    async def pending(self, user_id: str, slug: str, day: date, now: datetime) -> Tuple[CodeSignal, ...]:
        """The signals of `run_start` alone."""
        return (await self.run_start(user_id, slug, day, now)).signals

    async def _session(self, user_id: str, slug: str, template: ProjectTemplate, words: LedgerFile, words_text: str,
                       day: date, now: datetime) -> Tuple[Optional[LearningSession], bool]:
        """(the open session, whether the record was read). An expired session is closed by code; a record that cannot
        be read, or a project that is gone or closed, is not read: never "none open"."""
        if self._sessions is None:           # no project record given: the session is never read
            return None, False
        try:
            project = await self._sessions.get_project(user_id, slug)
            if project is None:
                return None, False
            session = project.learning_session
            if session is None or not session_expired(session, now):
                return session, True
            change = await self._sessions.close_learning_session(user_id, slug, expected=session)
            if change is LearningSessionChange.CHANGED:       # moved since the read (a learner turn, a tutor's write)
                again = await self._sessions.get_project(user_id, slug)
                return (again.learning_session if again is not None else None), again is not None
            if change is not LearningSessionChange.APPLIED:
                return None, False
        except Exception as e:
            logger.warning("[LearningSignalReader] session record not read project=%s; session operations are refused "
                           "on this run: %s: %s", slug, type(e).__name__, e)
            return None, False
        await self._journal_close(user_id, slug, template, words, words_text, session, day, now)
        return None, True

    async def _journal_close(self, user_id: str, slug: str, template: ProjectTemplate, words: LedgerFile,
                             words_text: str, session: LearningSession, day: date, now: datetime) -> None:
        """The rows of a close by code, after it applied: a note row about the session, and for a lesson its own row.
        Never raises: a failed write is logged at ERROR (the session is closed, its rows are missing)."""
        journal = self._ledger(template, RegistryRole.JOURNAL)
        if journal is None or self._journal_writer is None:
            logger.warning("[LearningSignalReader] session closed by code with no journal row project=%s: %s", slug,
                           "the template has no journal" if journal is None else "no journal writer is wired")
            return
        days = days_since_last_learner_turn(session, now)
        rows = [(NOTE_ABOUT, texts.session_closed_by_code_entry(session.kind, session.item, days))]
        try:
            if session.kind == LESSON_KIND:
                lesson_row = await self._lesson_row(user_id, slug, template, words, words_text, session, days)
                if lesson_row is not None:
                    rows.append(lesson_row)
            await self._journal_writer.append_rows(user_id, slug, template, journal, rows, day, CLOSE_ORIGIN)
        except Exception as e:
            logger.error("[LearningSignalReader] session closed by code but its journal rows were not written "
                         "project=%s: %s: %s", slug, type(e).__name__, e, exc_info=True)

    async def _lesson_row(self, user_id: str, slug: str, template: ProjectTemplate, words: LedgerFile, words_text: str,
                          session: LearningSession, days: int) -> Optional[Tuple[str, str]]:
        """The lesson's own closing row: its block's name from topics.md and the day of the block's latest lesson;
        None (logged) when either is not found."""
        lesson = latest_lesson(read_phrases(words, words_text))
        blocks = self._ledger(template, RegistryRole.BLOCKS)
        if lesson is None or lesson.block_id != session.item or blocks is None:
            logger.warning("[LearningSignalReader] lesson session closed by code has no lesson row project=%s: its "
                           "block's latest lesson was not found", slug)
            return None
        blocks_text = await self._text(user_id, slug, blocks)
        name = next((b.name for b in read_blocks(blocks, blocks_text) if b.record_id == lesson.block_id), "")
        return (LESSON_ABOUT, texts.lesson_closed_by_code_entry(lesson.block_id, name, lesson.day.isoformat(), days))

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
