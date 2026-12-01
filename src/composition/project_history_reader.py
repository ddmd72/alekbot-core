"""One history reader for both kinds of session id (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2): a `project:` id is read
through the project session (the current generation's turns), every other id from the session store. Neither agent
learns about projects; they read `history_session_id or session_id` through this reader.
"""
from ..domain.project import parse_project_session_id
from ..domain.session import SessionState
from ..ports.session_store import SessionStore
from ..services.project_session_service import ProjectSessionService
from ..utils.logger import logger


class ProjectHistoryReader:
    """`load_session` with the session store's contract (never raises; an unknown id reads empty), routed by id."""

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
            logger.exception("[ProjectHistory] reading %s failed; read as empty", session_id)
            history = None
        return SessionState(session_id=session_id, owner_id=user_id, history=history or [])
