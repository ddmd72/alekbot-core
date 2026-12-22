"""The reminders gate (COACHING_PLATFORM_RFC §5.4.7, hook 4; ruling 15, PP-43): for a note whose `project_slug` names
a project of a registered coaching type, `decide(note, now)` answers HOLD in two cases only:
1. the project is closed (archived) or unbound: a closed project sends nothing, into any chat, and one with no workroom
   has no day run either;
2. the programme is paused or stopped on today's client day and the note was created before the current span's start
   (both client days, in the user's zone, cut at `day.cutoff_hour`): reminders made before the pause are held, those
   made during it (their own, or a check-on they agreed in the pause) fire.
Every other fire runs, and with no registered coaching type it reads nothing: a note of no project, a project of another type, a project gone or a programme with no root.
The gate never asks who made a note. It writes nothing, so a retry cannot double anything; a failed read raises, and
`ExecuteReminderTask` then lets the fire run (logged).

Public interface:
    ReminderGate(projects, users, store, registry)
    decide(note, now) -> GateAnswer
"""
from datetime import date, datetime, timezone
from typing import Iterable, Optional

from ...domain.agent_note import AgentNote
from ...domain.coaching.breaks import PauseSpan, registered_break_kinds, spans_of
from ...domain.coaching.client_day import client_day
from ...domain.coaching.names import PAUSES, SpanKind
from ...domain.coaching.projection import DocName
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.status import ProgrammeStatus, current_span, programme_status
from ...domain.coaching_hooks import GateAnswer
from ...ports.coaching_store_port import CoachingStorePort
from ...ports.project_store_port import ProjectStorePort
from ...ports.user_repository import UserRepository
from ...utils.logger import logger


def _held_by(spans: Iterable[PauseSpan], day: date) -> Optional[PauseSpan]:
    """The span that makes `day` paused or stopped (the latest started), or None while active."""
    spans = tuple(spans)
    status = programme_status(spans, day)
    if status is ProgrammeStatus.PAUSED:
        return current_span(spans, day)
    if status is ProgrammeStatus.STOPPED:
        ends = [s for s in spans if s.span_kind is SpanKind.END and s.start <= day
                and (s.ended_on is None or day < s.ended_on)]
        return max(ends, key=lambda s: s.start) if ends else None
    return None


class ReminderGate:
    def __init__(self, projects: ProjectStorePort, users: UserRepository, store: CoachingStorePort,
                 registry: CoachingRegistry) -> None:
        self._projects = projects
        self._users = users
        self._store = store
        self._registry = registry

    async def decide(self, note: AgentNote, now: datetime) -> GateAnswer:
        if not note.project_slug or not self._registry.descriptors():     # no coaching type: nothing to read
            return GateAnswer.RUN
        project = await self._projects.get_project(note.user_id, note.project_slug)
        if project is None or not self._registry.is_coaching(project.template):
            return GateAnswer.RUN
        who = f"{note.user_id[:8]}:{project.slug}"
        if project.archived is not None or not project.bound_channel:
            logger.info("[CoachingGate] %s note %s held: the project is %s", who, note.note_id,
                        "closed" if project.archived is not None else "unbound")
            return GateAnswer.HOLD
        user = await self._users.get_user(note.user_id)
        zone = user.config.timezone if user is not None else "UTC"
        entry = self._registry.entry(project.template)
        cutoff = entry.switches.day_cutoff_hour
        read = await self._store.read_projection(note.user_id, project.slug, (PAUSES,))
        doc = read.docs.get(DocName(PAUSES))
        spans = spans_of(doc.values if doc is not None else (), registered_break_kinds(entry.descriptor.vocabulary))
        span = _held_by(spans, client_day(now, zone, cutoff))
        created = note.created_at if note.created_at.tzinfo is not None else note.created_at.replace(tzinfo=timezone.utc)
        if span is not None and client_day(created, zone, cutoff) < span.start:
            logger.info("[CoachingGate] %s note %s held: made before the span %s", who, note.note_id, span.id)
            return GateAnswer.HOLD
        return GateAnswer.RUN
