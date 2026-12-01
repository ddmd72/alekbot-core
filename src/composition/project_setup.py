"""Project channels (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2): the project store, the project session service and
the history reader that serves `project:` ids from it and every other id from the session store. Built after the
`ServiceContainer` (the reader takes its session store); nothing consumes the bundle yet."""
from dataclasses import dataclass
from typing import Any

from ..adapters.firestore_project_store import FirestoreProjectStore
from ..config.environment import EnvironmentConfig
from ..infrastructure.turn_key import draw_turn_key
from ..ports.session_store import SessionStore
from ..services.project_session_service import ProjectSessionService
from .project_history_reader import ProjectHistoryReader


@dataclass(frozen=True)
class Projects:
    store: FirestoreProjectStore
    sessions: ProjectSessionService
    history_reader: ProjectHistoryReader


def build_projects(db_client: Any, env_config: EnvironmentConfig, *, session_store: SessionStore) -> Projects:
    store = FirestoreProjectStore(db_client, env_config.projects_collection)
    sessions = ProjectSessionService(store, draw_key=draw_turn_key)
    return Projects(store=store, sessions=sessions,
                    history_reader=ProjectHistoryReader(session_store, sessions))
