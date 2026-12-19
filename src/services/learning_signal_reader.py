"""LearningSignalReader — what is pending at the start of a Learning project's run
(`decisions/learning_run_start_signals.md`).

At the start of every Learning run (the owner's turn, the learning clock's run, a reminder's, a draft press), the
playbook pilot asks this reader (`PlaybookPilot.read_run_start`), and the result reaches the pilot as a typed value, never
as text. The reader reads the learner's files the finders need (the words ledger, `words.md`, and the course map the state
parses, `course_map.md`: a map not read or not parsing gives no target-stuck fact, it is named unread in the state) and
runs the finders (`learning_signal_finders.find_signals`) for the learner's day. Nothing is stored for the signals: a fact is pending
while its cause is in the files. A kind whose finder needs another file adds that read here.

The same read gives the session (alek-ops `designs/learning_state_layer.md` §4.3): the project record's open session is
read at the run's start, and one whose last learner turn is `SESSION_EXPIRY` or more old is closed by code here, once,
conditionally on what was read (`close_learning_session`): only on `APPLIED` the journal rows are written (a note row
about the session, and for a lesson its own closing row), in one put under the generation read, with one conflict retry.
A failed row write after the close is logged at ERROR and never raised. A record that cannot be read leaves the session
"not read" (`LearningRunStart.session_read` False), never "none open": the tutor's session operations are then refused.

The same read gathers what the Learning state block shows (§2): the course map, targets, topics, profile and words
files are read in parallel, each failure (a read that raises, a map that does not parse) being its own `unread` entry
of `LearningRunStart.state` and a WARNING, never "none"; the record gives the session and the clock's `last_sent_on`.
A file the project simply has not got is empty, not unread. The stage's level, the pause and the note are the pilot's.

Public interface:
    LearningSignalReader(template_of, workspace, sessions=None, journal_writer=None)
    run_start(user_id, slug, day, now) -> LearningRunStart
    pending(user_id, slug, day, now) -> tuple[CodeSignal, ...]
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional, Protocol, Tuple

from ..domain import learner_record_texts as texts
from ..domain.course_map import COURSE_MAP_FILE, CourseMap, parse_course_map
from ..domain.learner_record_write import LESSON_ABOUT, MODES_FIELD, dated_entries
from ..domain.learning_run_start import LearningRunStart
from ..domain.learning_session import (
    LESSON_KIND,
    LearningSession,
    LearningSessionChange,
    days_since_last_learner_turn,
    session_expired,
)
from ..domain.learning_signal import CodeSignal
from ..domain.learning_signal_finders import find_signals, known_words
from ..domain.learning_state_inputs import LearningStateInputs, LearningStateSource
from ..domain.project import Project
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_registry import RegistryRecord, read_registry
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
        """Every signal pending in project `slug`'s files on the learner's `day`, the open session at `now` (an
        expired one closed first) and the state's inputs the files and the record give; nothing known for a project
        whose template has no words ledger, and no signal when its words file is missing, empty or not read."""
        try:
            template = await self._template_of(user_id, slug)
        except Exception as e:
            logger.warning("[LearningSignalReader] the project's template was not read project=%s; the state names "
                           "every source unread: %s: %s", slug, type(e).__name__, e)
            return LearningRunStart(at=now, state=LearningStateInputs(now=now, today=day,
                                                                      unread=frozenset(LearningStateSource)))
        words = self._ledger(template, RegistryRole.WORDS) if template is not None else None
        if template is None or words is None:
            return LearningRunStart(at=now)
        files, unread = await self._files(user_id, slug, template, words)
        text = files.get(LearningStateSource.WORDS, "")
        session, read, last_sent_on = await self._session(user_id, slug, template, words, files, unread, day, now)
        if not read:
            unread.add(LearningStateSource.RECORD)
        state = self._state(template, files, unread, day, now, session, last_sent_on)
        signals = tuple(find_signals(read_registry(text, words) if text.strip() else [], day,
                                     course_map=state.course_map))
        return LearningRunStart(signals=signals, session=session, session_read=read, at=now, state=state)

    async def pending(self, user_id: str, slug: str, day: date, now: datetime) -> Tuple[CodeSignal, ...]:
        """The signals of `run_start` alone."""
        return (await self.run_start(user_id, slug, day, now)).signals

    async def _session(self, user_id: str, slug: str, template: ProjectTemplate, words: LedgerFile,
                       files: Dict[LearningStateSource, str], unread: set, day: date, now: datetime
                       ) -> Tuple[Optional[LearningSession], bool, Optional[date]]:
        """(the open session, whether the record was read, the day the clock's message last went out). An expired
        session is closed by code, except on a run whose words.md was not read: the lesson's closing row needs it, so
        the session stays open and the next run closes it with its rows. A record that cannot be read, or a project
        that is gone or closed, is not read: never "none open"."""
        if self._sessions is None:           # no project record given: the session is never read
            return None, False, None
        try:
            project = await self._sessions.get_project(user_id, slug)
            if project is None:
                return None, False, None
            sent = project.clock.last_sent_on if project.clock is not None else None
            session = project.learning_session
            if session is None or not session_expired(session, now):
                return session, True, sent
            if LearningStateSource.WORDS in unread:
                logger.warning("[LearningSignalReader] expired session not closed project=%s: words.md was not read, "
                               "the next run closes it", slug)
                return session, True, sent
            change = await self._sessions.close_learning_session(user_id, slug, expected=session)
            if change is LearningSessionChange.CHANGED:       # moved since the read (a learner turn, a tutor's write)
                again = await self._sessions.get_project(user_id, slug)
                return (again.learning_session if again is not None else None), again is not None, sent
            if change is not LearningSessionChange.APPLIED:
                return None, False, None
        except Exception as e:
            logger.warning("[LearningSignalReader] session record not read project=%s; session operations are refused "
                           "on this run: %s: %s", slug, type(e).__name__, e)
            return None, False, None
        await self._journal_close(user_id, slug, template, words, files, unread, session, day, now)
        return None, True, sent

    async def _files(self, user_id: str, slug: str, template: ProjectTemplate, words: LedgerFile
                     ) -> Tuple[Dict[LearningStateSource, str], set]:
        """The state's files' texts, read in parallel: (text by source, the sources whose read raised). A file a
        project has not got is "", and so is a source whose ledger the template does not keep."""
        paths: Dict[LearningStateSource, Optional[LedgerFile]] = {
            LearningStateSource.WORDS: words,
            LearningStateSource.TARGETS: self._ledger(template, RegistryRole.TARGETS),
            LearningStateSource.TOPICS: self._ledger(template, RegistryRole.BLOCKS),
            LearningStateSource.PROFILE: self._ledger(template, RegistryRole.PROFILE),
        }
        wanted: List[Tuple[LearningStateSource, str]] = [(LearningStateSource.COURSE_MAP, COURSE_MAP_FILE)]
        wanted += [(source, ledger.path) for source, ledger in paths.items() if ledger is not None]
        results = await asyncio.gather(
            *(self._file(user_id, slug, path) for _, path in wanted), return_exceptions=True)
        files: Dict[LearningStateSource, str] = {}
        unread: set = set()
        for (source, path), result in zip(wanted, results):
            if isinstance(result, BaseException):
                logger.warning("[LearningSignalReader] %s not read project=%s; the state names it unread: %s: %s",
                               path, slug, type(result).__name__, result)
                unread.add(source)
            else:
                files[source] = result
        return files, unread

    async def _file(self, user_id: str, slug: str, path: str) -> str:
        try:
            blob = await self._workspace.read(user_id, project_file_path(slug, path))
        except FileNotFoundError:
            return ""
        return blob.data.decode("utf-8", errors="replace")

    def _state(self, template: ProjectTemplate, files: Dict[LearningStateSource, str], unread: set, day: date,
               now: datetime, session: Optional[LearningSession], last_sent_on: Optional[date]) -> LearningStateInputs:
        """The renderer's inputs from the texts read; a source whose text does not parse joins `unread` (logged)."""
        def ledger(role: RegistryRole) -> Optional[LedgerFile]:
            return self._ledger(template, role)

        def parsed(source: LearningStateSource, build: Callable[[], Any], empty: Any) -> Any:
            if source in unread:
                return empty
            try:
                return build()
            except Exception as e:
                logger.warning("[LearningSignalReader] %s does not parse; the state names it unread: %s: %s",
                               source.value, type(e).__name__, e)
                unread.add(source)
                return empty

        def course_map() -> Optional[CourseMap]:
            text = files.get(LearningStateSource.COURSE_MAP, "")
            return parse_course_map(text) if text.strip() else None

        def targets() -> Tuple[RegistryRecord, ...]:
            found = ledger(RegistryRole.TARGETS)
            return tuple(r for r in read_registry(files.get(LearningStateSource.TARGETS, ""), found)
                         if r.fields is not None) if found is not None else ()

        def modes() -> Tuple[str, ...]:
            found = ledger(RegistryRole.PROFILE)
            records = [r for r in read_registry(files.get(LearningStateSource.PROFILE, ""), found)
                       if r.fields is not None] if found is not None else []
            return dated_entries(records[0].fields.get(MODES_FIELD, "")) if records and records[0].fields else ()

        words_ledger, blocks_ledger = ledger(RegistryRole.WORDS), ledger(RegistryRole.BLOCKS)
        words_text, blocks_text = files.get(LearningStateSource.WORDS, ""), files.get(LearningStateSource.TOPICS, "")
        return LearningStateInputs(
            now=now, today=day,
            modes_in_force=parsed(LearningStateSource.PROFILE, modes, ()),
            course_map=parsed(LearningStateSource.COURSE_MAP, course_map, None),
            targets=parsed(LearningStateSource.TARGETS, targets, ()),
            blocks=parsed(LearningStateSource.TOPICS, lambda: read_blocks(blocks_ledger, blocks_text)
                          if blocks_ledger is not None else (), ()),
            phrases=parsed(LearningStateSource.WORDS, lambda: read_phrases(words_ledger, words_text)
                           if words_ledger is not None else (), ()),
            words=parsed(LearningStateSource.WORDS, lambda: tuple(known_words(read_registry(words_text, words_ledger)))
                         if words_ledger is not None else (), ()),
            round_sent_today=last_sent_on == day, session=session, unread=frozenset(unread))

    async def _journal_close(self, user_id: str, slug: str, template: ProjectTemplate, words: LedgerFile,
                             files: Dict[LearningStateSource, str], unread: set, session: LearningSession, day: date,
                             now: datetime) -> None:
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
                lesson_row = self._lesson_row(slug, template, words, files, unread, session, days)
                if lesson_row is not None:
                    rows.append(lesson_row)
            await self._journal_writer.append_rows(user_id, slug, template, journal, rows, day, CLOSE_ORIGIN)
        except Exception as e:
            logger.error("[LearningSignalReader] session closed by code but its journal rows were not written "
                         "project=%s: %s: %s", slug, type(e).__name__, e, exc_info=True)

    def _lesson_row(self, slug: str, template: ProjectTemplate, words: LedgerFile, files: Dict[LearningStateSource, str],
                    unread: set, session: LearningSession, days: int) -> Optional[Tuple[str, str]]:
        """The lesson's own closing row: its block's name from topics.md and the day of the block's latest lesson, both
        from the texts this run already read; None (logged) when either is not found or topics.md was not read."""
        lesson = latest_lesson(read_phrases(words, files.get(LearningStateSource.WORDS, "")))
        blocks = self._ledger(template, RegistryRole.BLOCKS)
        if (lesson is None or lesson.block_id != session.item or blocks is None
                or LearningStateSource.TOPICS in unread):
            logger.warning("[LearningSignalReader] lesson session closed by code has no lesson row project=%s: its "
                           "block's latest lesson was not found", slug)
            return None
        blocks_text = files.get(LearningStateSource.TOPICS, "")
        name = next((b.name for b in read_blocks(blocks, blocks_text) if b.record_id == lesson.block_id), "")
        return (LESSON_ABOUT, texts.lesson_closed_by_code_entry(lesson.block_id, name, lesson.day.isoformat(), days))

    @staticmethod
    def _ledger(template: ProjectTemplate, role: RegistryRole) -> Optional[LedgerFile]:
        found = template.ledgers_with_role(role)
        return found[0] if found else None
