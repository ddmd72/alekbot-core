"""`VoiceBoundProject`: the open project a user's voice binding names (COACHING_PLATFORM_RFC §5.7 row 6, P8), over the
real project store on the evaluating Firestore fake and a user store answering the pointer."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.project import ProjectArchive, ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.services.project_session_service import ProjectSessionService
from src.services.voice_bound_project import VoiceBoundProject
from tests.support.firestore_eval import EvalDb

SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")


class _Users:
    def __init__(self, pointer=None, *, user=True, fail=False):
        self.pointer, self.user, self.fail = pointer, user, fail

    async def get_user(self, user_id):
        if self.fail:
            raise RuntimeError("users down")
        return SimpleNamespace(tutor_project=self.pointer) if self.user else None


async def _store():
    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
    await sessions.create_project("u1", "vokabeln", "learning", SETTING)
    await sessions.create_project("u1", "garden-shed", "goal", SETTING)
    await store.archive_project("u1", "garden-shed", ProjectArchive(
        outcome="reached", archived_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))
    return store


async def test_the_open_project_the_pointer_names_is_answered_whatever_its_type():
    store = await _store()
    project = await VoiceBoundProject(_Users("vokabeln"), store)("u1")
    assert project is not None and (project.user_id, project.slug, project.template) == ("u1", "vokabeln", "learning")


@pytest.mark.parametrize("users", [_Users(None), _Users(""), _Users(user=False), _Users("no-such-project"),
                                   _Users("garden-shed")], ids=["no-pointer", "empty", "no-user", "missing", "closed"])
async def test_no_binding_a_missing_or_a_closed_project_is_none(users):
    assert await VoiceBoundProject(users, await _store())("u1") is None


async def test_a_store_failure_propagates_to_the_caller():
    with pytest.raises(RuntimeError, match="users down"):
        await VoiceBoundProject(_Users(fail=True), await _store())("u1")
