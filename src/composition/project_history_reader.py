"""One history reader for both kinds of session id (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2): a `project:` id is read
through the project session (the current generation's turns), every other id from the session store. Neither agent
learns about projects; they read `history_session_id or session_id` through this reader.

A project history that cannot be read raises: the turn fails, it is never answered on an empty history and stored on
top of the real one. Every other id keeps the session store's own contract.
"""
from ..domain.project import parse_project_session_id
from ..domain.session import SessionState
from ..ports.session_store import SessionStore
from ..services.project_session_service import ProjectSessionService
from ..utils.logger import logger


class ProjectHistoryReader:
    """`load_session` routed by id. An unknown id reads empty; an unreadable project session raises."""

    def __init__(self, sessions: SessionStore, projects: ProjectSessionService) -> None:
        self._sessions = sessions
        self._projects = projects

    async def load_session(self, session_id: str) -> SessionState:
        parsed = parse_project_session_id(session_id)
        if parsed is None:
            return await self._sessions.load_session(session_id)
        user_id, _ = parsed
        try:
            history = await self._projects.load_history(session_id)
        except Exception:
            logger.exception("[ProjectHistory] reading %s failed; the turn fails", session_id)
            raise
        return SessionState(session_id=session_id, owner_id=user_id, history=history or [])
