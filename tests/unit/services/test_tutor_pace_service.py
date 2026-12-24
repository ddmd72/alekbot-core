"""The pace remembered for the next ordinary tutor call (decisions/lelik_voice_modes.md § The speed of his voice), over the
real user repository on the evaluating fake."""
from types import SimpleNamespace
from typing import Optional
from unittest.mock import AsyncMock

import pytest

from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.user import UserBotConfig, UserProfile
from src.domain.voice_pace import VoicePace
from src.services.tutor_pace_service import TutorPaceService
from tests.support.firestore_eval import EvalDb


async def users(stored: Optional[str]) -> FirestoreUserRepository:
    repo = FirestoreUserRepository(EvalDb(), SimpleNamespace(domain_users_collection="eval_users"), AsyncMock())
    await repo.create_user(UserProfile(user_id="u1", config=UserBotConfig(tutor_pace=stored)))
    return repo


async def test_what_was_asked_last_is_where_the_next_call_starts():
    service = TutorPaceService(await users(None))
    assert await service.remembered("u1") is None
    await service.remember("u1", VoicePace.SLOW)
    assert await service.remembered("u1") is VoicePace.SLOW


async def test_the_usual_speed_leaves_nothing_stored():
    repo = await users("slow")
    await TutorPaceService(repo).remember("u1", VoicePace.NATURAL)
    assert (await repo.get_user("u1")).config.tutor_pace is None


async def test_a_name_this_revision_does_not_know_is_the_usual_speed():
    assert await TutorPaceService(await users("warp")).remembered("u1") is None


async def test_nobody_is_remembered_for_and_nothing_breaks():
    service = TutorPaceService(await users(None))
    assert await service.remembered("u2") is None
    await service.remember("u2", VoicePace.SLOW)


@pytest.mark.parametrize("error", [RuntimeError("store down")])
async def test_a_store_that_fails_opens_the_call_at_the_usual_speed(error):
    assert await TutorPaceService(AsyncMock(get_user=AsyncMock(side_effect=error))).remembered("u1") is None
