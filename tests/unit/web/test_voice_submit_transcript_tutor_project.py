"""A tutor call that opened bound to a Learning project gets its own summary delivered before the response; the page's
call file and every other call are untouched."""
from unittest.mock import AsyncMock

import pytest
from quart import Quart

from src.web.voice_control_plane_app import create_voice_control_plane_blueprint
from tests.support.voice_tickets import DIGEST_KEY, call_kind_key

TURNS = [{"request_text": "Hallo", "response_text": "Hallo!"}]


def _app(record, delivered=True):
    store = AsyncMock()

    async def get(key):
        return record if key == call_kind_key("t1") else None

    store.get.side_effect = get
    summary_consumer, tutor_summary, alerts = AsyncMock(), AsyncMock(return_value=delivered), AsyncMock()
    app = Quart(__name__)
    app.register_blueprint(create_voice_control_plane_blueprint(
        ephemeral_store=store, quota_service=AsyncMock(), prompt_content_store=AsyncMock(),
        summary_consumer=summary_consumer, oidc_verifier=AsyncMock(return_value=True), alert_sink=alerts,
        digest_key=DIGEST_KEY, tutor_summary=tutor_summary))
    return app, summary_consumer, tutor_summary, alerts


async def _submit(app, turns=TURNS):
    return await app.test_client().post("/voice/submit-transcript", json={
        "call_id": "t1", "user_id": "u1", "account_id": "a1", "transcript_text": "x", "usage_by_model": {},
        "turns": turns})


@pytest.mark.asyncio
async def test_a_bound_tutor_call_delivers_to_its_project_and_has_no_companion_summary():
    app, summary_consumer, tutor_summary, _ = _app({"call_kind": "web", "mode": "tutor", "tutor_project": "vokabeln"})

    assert (await _submit(app)).status_code == 200

    tutor_summary.assert_awaited_once_with(user_id="u1", account_id="a1", call_id="t1", slug="vokabeln", turns=TURNS)
    summary_consumer.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("record", [{"call_kind": "web", "mode": "tutor"},
                                    {"call_kind": "web", "mode": "interpreter", "tutor_project": "vokabeln"},
                                    {"call_kind": "web", "mode": "lelik"}])
async def test_an_unbound_tutor_call_and_other_modes_deliver_nothing(record):
    app, _, tutor_summary, _ = _app(record)

    await _submit(app)

    tutor_summary.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_or_refused_delivery_alerts_and_the_call_still_ends_ok():
    app, _, tutor_summary, alerts = _app({"call_kind": "web", "mode": "tutor", "tutor_project": "vokabeln"}, delivered=False)
    assert (await _submit(app)).status_code == 200
    assert alerts.post.await_count == 1

    tutor_summary.side_effect = RuntimeError("model down")
    assert (await _submit(app)).status_code == 200
    assert alerts.post.await_count == 2


@pytest.mark.asyncio
async def test_a_failing_alert_after_a_failed_delivery_still_ends_the_call_ok():
    app, _, tutor_summary, alerts = _app({"call_kind": "web", "mode": "tutor", "tutor_project": "vokabeln"})
    tutor_summary.side_effect = RuntimeError("model down")
    alerts.post.side_effect = RuntimeError("alert channel down")

    assert (await _submit(app)).status_code == 200
    assert alerts.post.await_count == 1
