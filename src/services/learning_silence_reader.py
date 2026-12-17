"""LearningSilenceReader — a Learning project's silence on the learner's day, as the silence ladder computes it
(`domain.learning_silence`), for the two readers outside the learning clock:
- `learner_record`'s `due_today` takes `round_cap`: the words the tool lists are the ones the clock's round counted
  that day, so the tool and the clock agree;
- the playbook pilot takes `quiet_days` at a Learning run's start: the learner's return (`run_events`) is measured by
  the same activity the ladder counts, so a learner who kept calling is not met as returning.

Nothing is stored for it. The learner's last active day is read as the clock reads it
(`learning_silence.project_last_active_day`): the project's last stored owner turn (in the learner's zone, the stored
user read fresh), the calls kept in the project's `calls/` folder and the bound call day on its clock. No such project,
no user: the full round (`word_schedule.ROUND_CAP`) and no known silence (None).

Public interface:
    LearningSilenceReader(projects, workspace, users)
    round_cap(user_id, slug, today) -> int
    quiet_days(user_id, slug, now) -> Optional[int]
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional, Tuple

from ..domain.learning_silence import project_last_active_day, quiet_days, round_cap
from ..domain.local_time import local_date
from ..domain.tutor_call_review_texts import call_file_path
from ..domain.word_schedule import ROUND_CAP
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort


class LearningSilenceReader:
    """A Learning project's silence on the learner's day (module docstring)."""

    def __init__(self, *, projects: ProjectStorePort, workspace: WorkspaceStorePort, users: UserRepository) -> None:
        self._projects = projects
        self._workspace = workspace
        self._users = users

    async def round_cap(self, user_id: str, slug: str, today: date) -> int:
        """How many words the round of `today` takes in the user's project `slug` (`learning_silence.round_cap`)."""
        activity = await self._activity(user_id, slug)
        if activity is None:
            return ROUND_CAP
        return round_cap(activity[1], today)

    async def quiet_days(self, user_id: str, slug: str, now: datetime) -> Optional[int]:
        """The learner days from the last active day to `now`'s day in the learner's zone (`learning_silence.quiet_days`:
        0 with no known activity); None when there is no such project or user."""
        activity = await self._activity(user_id, slug)
        if activity is None:
            return None
        zone, last = activity
        return quiet_days(last, local_date(now, zone))

    async def _activity(self, user_id: str, slug: str) -> Optional[Tuple[str, Optional[date]]]:
        """The learner's zone and last active day in `slug`; None when there is no such project or user."""
        project = await self._projects.get_project(user_id, slug)
        user = await self._users.get_user(user_id)
        if project is None or user is None:
            return None
        entries = await self._workspace.list(user_id, call_file_path(slug, ""))
        return user.config.timezone, project_last_active_day(project, user.config.timezone, entries)
