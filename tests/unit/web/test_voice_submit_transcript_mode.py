"""An interpreter or tutor call ends without a summary; usage is recorded either way."""
from unittest.mock import AsyncMock

import pytest
from quart import Quart

from src.web.voice_control_plane_app import create_voice_control_plane_blueprint
from tests.support.voice_tickets import DIGEST_KEY, call_kind_key


def _app(record):
    ephemeral_store = AsyncMock()

    async def get(key):
        return record if key == call_kind_key("t1") else None

    ephemeral_store.get.side_effect = get
    summary_consumer, quota = AsyncMock(), AsyncMock()
    app = Quart(__name__)
    app.register_blueprint(create_voice_control_plane_blueprint(
        ephemeral_store=ephemeral_store, quota_service=quota, prompt_content_store=AsyncMock(),
        summary_consumer=summary_consumer, oidc_verifier=AsyncMock(return_value=True), alert_sink=AsyncMock(),
        digest_key=DIGEST_KEY))
    return app, summary_consumer, quota


async def _submit(app):
    return await app.test_client().post("/voice/submit-transcript", json={
        "call_id": "t1", "user_id": "u1", "account_id": "a1", "transcript_text": "hello",
        "usage_by_model": {"m": 10}, "turns": [],
    })


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["interpreter", "tutor"])
async def test_mode_calls_skip_the_summary_but_record_usage(mode):
    app, summary_consumer, quota = _app({"call_kind": "web", "mode": mode})

    response = await _submit(app)

    assert response.status_code == 200
    summary_consumer.assert_not_awaited()
    quota.record_usage.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("record", [{"call_kind": "web", "mode": "lelik"}, {"call_kind": "phone"}, None,
                                    {"call_kind": "web", "mode": "something-new"}])
async def test_lelik_missing_or_unknown_mode_keeps_the_summary(record):
    app, summary_consumer, _ = _app(record)

    await _submit(app)

    summary_consumer.assert_awaited_once()


class _Store:
    """The voice store with the port's semantics (`get_and_delete` claims), seeded with the call's kind record and
    the user's one-call marker."""

    def __init__(self, record):
        self.data = {call_kind_key("t1"): record, "voice_one_call:u1": {"in_flight": True}}

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ttl_s):
        self.data[key] = value

    async def delete(self, key):
        self.data.pop(key, None)

    async def get_and_delete(self, key):
        return self.data.pop(key, None)


class _Files:
    def __init__(self):
        self.sent: list = []

    async def save(self, user_id, account_id, request):
        from src.domain.call_text_file import CallTextFileOutcome
        self.sent.append(request)
        return CallTextFileOutcome(saved=True)


_OPENING = {"slug": "vokabeln", "words": [{"id": "W1", "word": "das Haus"}]}
_TURN = {"request_text": "Sí, vamos", "response_text": "Muy bien", "started_at": "2026-03-02T09:50:00+00:00",
         "ended_at": "2026-03-02T09:51:00+00:00", "finish_reason": "completed"}


def _tutor_app(store, handoff, alerts):
    app = Quart(__name__)
    app.register_blueprint(create_voice_control_plane_blueprint(
        ephemeral_store=store, quota_service=AsyncMock(), prompt_content_store=AsyncMock(),
        summary_consumer=AsyncMock(), oidc_verifier=AsyncMock(return_value=True), alert_sink=alerts,
        digest_key=DIGEST_KEY, tutor_handoff=handoff))
    return app


async def _submit_tutor(app, turns, **extra):
    return await app.test_client().post("/voice/submit-transcript", json={
        "call_id": "t1", "user_id": "u1", "account_id": "a1", "transcript_text": "hello", "usage_by_model": {},
        "turns": turns, **extra})


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,flag,sent", [("tutor", True, 1), ("tutor", False, 0), ("interpreter", True, 0)],
                         ids=["asked-lelik", "kept-for-the-button", "not-a-tutor-call"])
async def test_a_tutor_calls_report_reaches_its_handoff_and_a_send_asked_during_the_call_goes_at_once(mode, flag, sent):
    from src.services.tutor_call_handoff_service import TutorCallHandoff
    store, files = _Store({"call_kind": "web", "mode": mode, "tutor_opening": _OPENING}), _Files()
    handoff = TutorCallHandoff(store, files, digest_key=DIGEST_KEY, wait_s=0.0)

    response = await _submit_tutor(_tutor_app(store, handoff, AsyncMock()), [_TURN],
                                   **({"send_to_project": True} if flag else {}))

    assert response.status_code == 200 and len(files.sent) == sent
    kept = await handoff.requested("u1", "a1")                       # the button after the call
    assert (kept.saved, len(files.sent)) == ((True, 1) if mode == "tutor" else (False, 0))


@pytest.mark.asyncio
async def test_a_failed_tutor_handoff_is_alerted_and_the_marker_is_still_released():
    from src.services.tutor_call_handoff_service import TutorCallHandoff
    store, alerts = _Store({"call_kind": "web", "mode": "tutor", "tutor_opening": _OPENING}), AsyncMock()
    handoff = TutorCallHandoff(store, _Files(), digest_key=DIGEST_KEY, wait_s=0.0)

    response = await _submit_tutor(_tutor_app(store, handoff, alerts), [{"request_text": 1}])   # a malformed turn

    assert response.status_code == 200 and "voice_one_call:u1" not in store.data
    assert "tutor call" in alerts.post.await_args.args[0]


@pytest.mark.asyncio
async def test_a_failed_tutor_handoff_whose_alert_fails_too_is_logged_and_the_marker_is_still_released(caplog):
    import logging

    from src.services.tutor_call_handoff_service import TutorCallHandoff
    caplog.set_level(logging.ERROR)
    store = _Store({"call_kind": "web", "mode": "tutor", "tutor_opening": _OPENING})
    handoff = TutorCallHandoff(store, _Files(), digest_key=DIGEST_KEY, wait_s=0.0)
    alerts = AsyncMock()
    alerts.post.side_effect = RuntimeError("alert webhook down")

    response = await _submit_tutor(_tutor_app(store, handoff, alerts), [{"request_text": 1}])   # a malformed turn

    assert response.status_code == 200 and (await response.get_json()) == {"ok": True}
    assert "voice_one_call:u1" not in store.data
    assert any("tutor handoff failure alert failed" in r.getMessage() for r in caplog.records)
