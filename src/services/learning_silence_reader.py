"""LearningSilenceReader — the round cap of a Learning project on the learner's day, as the silence ladder computes it
(`domain.learning_silence`), for `learner_record`'s `due_today`: the words the tool lists are the ones the learning
clock's round counted that day, so the tool and the clock agree.

Nothing is stored for it. The learner's last active day is read as the clock reads it: the project's last stored owner
turn (in the learner's zone, the stored user read fresh) and the calls kept in the project's `calls/` folder. No such
project, no user: the full round (`word_schedule.ROUND_CAP`).

Public interface:
    LearningSilenceReader(projects, workspace, users)
    round_cap(user_id, slug, today) -> int
"""
from __future__ import annotations

from datetime import date

from ..domain.learning_silence import call_days, last_active_day, round_cap
from ..domain.tutor_call_review_texts import call_file_path
from ..domain.word_schedule import ROUND_CAP
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort


class LearningSilenceReader:
    """The silence ladder's round cap of a Learning project on the learner's day (module docstring)."""

    def __init__(self, *, projects: ProjectStorePort, workspace: WorkspaceStorePort, users: UserRepository) -> None:
        self._projects = projects
        self._workspace = workspace
        self._users = users

    async def round_cap(self, user_id: str, slug: str, today: date) -> int:
        """How many words the round of `today` takes in the user's project `slug` (`learning_silence.round_cap`)."""
        project = await self._projects.get_project(user_id, slug)
        user = await self._users.get_user(user_id)
        if project is None or user is None:
            return ROUND_CAP
        entries = await self._workspace.list(user_id, call_file_path(slug, ""))
        last = last_active_day(project.session.last_finished_owner_turn_started_at, user.config.timezone,
                               call_days(slug, entries))
        return round_cap(last, today)
