"""POST /voice/manner (decisions/lelik_manner.md): the talk in, the next tone and role with their persona texts out, over
the real LelikMannerService with the fake ranker; the ranking's tokens land on the caller's account."""
import logging
from unittest.mock import AsyncMock

import pytest
from quart import Quart

from src.domain.billing import current_ledger
from src.domain.ranking import Judgement
from src.domain.request_context import get_current_account_id, get_current_user_id
from src.domain.voice_manner import DEFAULT_MANNER, MannerSlots, Manner, manner_texts
from src.domain.voice_manner_texts import DEFAULT_ROLE, DEFAULT_TONE
from src.services.lelik_manner_service import LelikMannerService
from src.web.voice_control_plane_app import create_voice_control_plane_blueprint
from tests.support.fake_ranker import FakeRanker

SLOTS = MannerSlots("identity {\n    Someone.\n}", "## Voice & Communication Style\nSomehow.")
BEST = Judgement((0.0, 0.0, 0.0, 1.0))
AUTH = {"Authorization": "Bearer x"}


def _body(**changes) -> dict:
    turn = {"tone": DEFAULT_TONE, "role": DEFAULT_ROLE}
    return {"ticket": "ticket-1", "user_id": "user-1", "account_id": "account-1", **turn, "slots": SLOTS.to_dict(),
            "turns": [{"caller": "", "reply": "Hello there.", **turn},
                      {"caller": "My bicycle squeaks.", "reply": "Oil the chain.", **turn}], **changes}


class _MeteredRanker(FakeRanker):
    """Meters its tokens on the ledger in scope, as the Decisions adapter does."""

    async def rank(self, user_id, account_id, request):
        self.scope = (get_current_user_id(), get_current_account_id())
        current_ledger().add("gemini-decision-2", prompt_tokens=1000)
        return await super().rank(user_id, account_id, request)


class _World:
    def __init__(self, ranker=None, oidc: bool = True) -> None:
        self.ranker, self.quota, self.store = ranker, AsyncMock(), AsyncMock()
        app = Quart(__name__)
        app.register_blueprint(create_voice_control_plane_blueprint(
            ephemeral_store=AsyncMock(), quota_service=self.quota, prompt_content_store=self.store,
            summary_consumer=AsyncMock(), oidc_verifier=AsyncMock(return_value=oidc), alert_sink=AsyncMock(),
            digest_key=b"k" * 32,
            manner_service=LelikMannerService(ranker, self.quota) if ranker is not None else None))
        self.client = app.test_client()

    async def post(self, body) -> tuple:
        response = await self.client.post("/voice/manner", json=body, headers=AUTH)
        return response.status_code, await response.get_json()


async def test_the_best_pair_comes_back_with_its_texts():
    world = _World(_MeteredRanker({("tone", "serious"): BEST}))

    status, answer = await world.post(_body())

    texts = manner_texts(Manner("serious", DEFAULT_ROLE), SLOTS)
    assert (status, answer) == (200, {"tone": "serious", "role": DEFAULT_ROLE,
                                      "identity": texts.identity, "voice": texts.voice})
    [(user_id, account_id, request)] = world.ranker.calls
    assert (user_id, account_id) == world.ranker.scope == ("user-1", "account-1")
    assert request.input.text == "My bicycle squeaks."
    world.store.flush.assert_awaited_once()


async def test_the_default_manner_comes_back_with_no_texts():
    status, answer = await _World(_MeteredRanker()).post(_body())
    assert (status, answer) == (200, {"tone": DEFAULT_MANNER.tone, "role": DEFAULT_MANNER.role,
                                      "identity": None, "voice": None})


@pytest.mark.parametrize("fail", [False, True])
async def test_the_rankings_tokens_are_billed_to_the_account_whatever_the_outcome(fail):
    world = _World(_MeteredRanker(fail=fail))
    await world.post(_body())
    (billed,) = [call.kwargs for call in world.quota.record_usage.await_args_list]
    assert (billed["account_id"], billed["model"], billed["tokens"]) == ("account-1", "gemini-decision-2", 1000)
    assert billed["cost"] > 0


async def test_the_answer_is_logged_without_any_speech(caplog):
    with caplog.at_level(logging.INFO):
        await _World(_MeteredRanker({("tone", "serious"): BEST})).post(_body())
    (line,) = [r.getMessage() for r in caplog.records if ": manner (" in r.getMessage()]
    assert DEFAULT_TONE in line and "serious" in line and "ticket-1" not in line
    assert not [r for r in caplog.records if "bicycle" in r.getMessage() or "chain." in r.getMessage()]


async def test_a_failed_ranking_answers_502_and_still_flushes():
    world = _World(_MeteredRanker(fail=True))
    status, _ = await world.post(_body())
    assert status == 502
    world.store.flush.assert_awaited_once()


async def test_an_unexpected_failure_answers_502_and_is_logged_once(caplog):
    ranker = AsyncMock()
    ranker.rank.side_effect = RuntimeError("boom")
    with caplog.at_level(logging.ERROR):
        status, _ = await _World(ranker).post(_body())
    assert status == 502
    assert len([r for r in caplog.records if "manner ranking failed" in r.getMessage()]) == 1


async def test_a_failed_flush_keeps_the_answer_and_is_logged(caplog):
    world = _World(_MeteredRanker({("tone", "serious"): BEST}))
    world.store.flush.side_effect = RuntimeError("store down")
    with caplog.at_level(logging.ERROR):
        status, answer = await world.post(_body())

    assert (status, answer["tone"]) == (200, "serious")
    assert [r.getMessage() for r in caplog.records if "prompt content flush failed" in r.getMessage()]


async def test_without_a_ranker_it_answers_503():
    assert (await _World().post(_body()))[0] == 503


async def test_it_requires_oidc():
    assert (await _World(_MeteredRanker(), oidc=False).post(_body()))[0] == 401


@pytest.mark.parametrize("body", [
    [], {}, _body(ticket=""), _body(user_id=None), _body(account_id=7), _body(tone="no such tone"), _body(role=[]),
    _body(slots={"identity": "a"}), _body(turns=[]), _body(turns="talk"), _body(turns=["turn"]),
    _body(turns=[{"caller": "Hi.", "reply": None, "tone": DEFAULT_TONE, "role": DEFAULT_ROLE}]),
    _body(turns=[{"caller": "Hi.", "reply": "Hello.", "tone": DEFAULT_TONE}]),
    _body(turns=[{"caller": "", "reply": "Hello.", "tone": DEFAULT_TONE, "role": DEFAULT_ROLE}]),
])
async def test_an_invalid_body_answers_400_and_ranks_nothing(body):
    world = _World(_MeteredRanker())
    assert (await world.post(body))[0] == 400
    assert world.ranker.calls == []
