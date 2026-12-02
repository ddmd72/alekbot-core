"""Project channels (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2): the project store, the project session service and
the history reader that serves `project:` ids from it and every other id from the session store, and the project type
and module packages (§5.7), read from `src/skills/projects/` once at startup and never added to the skills catalog
(a package that does not compose fails startup), and the fold's trigger scheduler (§5.5; None without a task queue).
Built after the `ServiceContainer` (the reader takes its session store)."""
import os
from dataclasses import dataclass
from typing import Any, Optional

from ..adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from ..adapters.firestore_project_store import FirestoreProjectStore
from ..config.environment import EnvironmentConfig
from ..domain.project_packages import ProjectPackages
from ..infrastructure.turn_key import draw_turn_key
from ..ports.session_store import SessionStore
from ..ports.task_queue import TaskQueue
from ..ports.user_repository import UserRepository
from ..ports.whitelist_repository import WhitelistRepository
from ..services.project_fold_scheduler import DEFAULT_CEILING_TOKENS, DEFAULT_IDLE_S, ProjectFoldScheduler
from ..services.project_owner_access import ProjectOwnerAccess
from ..services.project_session_service import ProjectSessionService
from ..utils.logger import logger
from .project_history_reader import ProjectHistoryReader

FOLD_IDLE_ENV = "PROJECT_FOLD_IDLE_S"
FOLD_CEILING_ENV = "PROJECT_FOLD_CEILING_TOKENS"


def fold_knob(name: str, default: int) -> int:
    """An optional fold knob (`os.getenv`, read once when the graph is built): a whole number of 0 or more; unset,
    empty, unparsable or negative is the default (the last two with one WARNING)."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("[ProjectFold] %s=%r is not a whole number; %d is used", name, raw, default)
        return default
    if value < 0:
        logger.warning("[ProjectFold] %s=%d is negative; %d is used", name, value, default)
        return default
    return value


@dataclass(frozen=True)
class Projects:
    store: FirestoreProjectStore
    sessions: ProjectSessionService
    history_reader: ProjectHistoryReader
    packages: ProjectPackages    # the type and module packages a project's template is composed from
    fold_scheduler: Optional[ProjectFoldScheduler] = None   # the fold's triggers; None without a task queue


def build_projects(db_client: Any, env_config: EnvironmentConfig, *, session_store: SessionStore,
                   users: Optional[UserRepository] = None,
                   whitelist: Optional[WhitelistRepository] = None,
                   task_queue: Optional[TaskQueue] = None) -> Projects:
    store = FirestoreProjectStore(db_client, env_config.projects_collection, draw_key=draw_turn_key)
    # A member's message is stored only while the owner is active and whitelisted (read fresh, §5.1).
    access = ProjectOwnerAccess(users, whitelist) if users is not None and whitelist is not None else None
    sessions = ProjectSessionService(store, draw_key=draw_turn_key,
                                     owner_allowed=access.allowed if access is not None else None)
    return Projects(store=store, sessions=sessions,
                    history_reader=ProjectHistoryReader(session_store, sessions),
                    packages=load_project_packages(PROJECT_PACKAGES_ROOT),
                    fold_scheduler=ProjectFoldScheduler(
                        task_queue, store, idle_s=fold_knob(FOLD_IDLE_ENV, DEFAULT_IDLE_S),
                        ceiling_tokens=fold_knob(FOLD_CEILING_ENV, DEFAULT_CEILING_TOKENS))
                    if task_queue is not None else None)
