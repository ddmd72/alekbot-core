"""The project a user's voice binding names (`UserProfile.tutor_project`, `domain/voice_binding.py`: the host knows the
pointer), read for a call's setup: the open project it names, or None (no binding, no such project, a closed one).
Hook 6 (`coaching_hooks.FeedHook`, COACHING_PLATFORM_RFC §5.7 row 6) is asked with it; which types a binding serves
and what a bound call gets is the type's. No type is named here.

Public interface:
    VoiceBoundProject(users, projects)
    await reader(user_id) -> Optional[Project]   store errors propagate (the call setup logs them and goes on)
"""
from typing import Optional

from ..domain.project import Project
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository


class VoiceBoundProject:
    """See the module docstring."""

    def __init__(self, users: UserRepository, projects: ProjectStorePort) -> None:
        self._users = users
        self._projects = projects

    async def __call__(self, user_id: str) -> Optional[Project]:
        user = await self._users.get_user(user_id)
        slug = user.tutor_project if user is not None else None
        if not slug:
            return None
        project = await self._projects.get_project(user_id, slug)
        return project if project is not None and project.archived is None else None
