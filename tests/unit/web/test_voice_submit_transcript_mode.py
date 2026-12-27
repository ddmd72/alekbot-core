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


# decisions/lesson_calls_in_owner_inbox.md: a bound tutor call's report is kept in the owner inbox (the relay's call_id
# is the ticket), and sent to its project at once when the learner asked Lelik to. The real handoff, inbox service and
# store of the lesson call's world; the voice store is the world's.

def _world_app(world, mode="tutor", alerts=None):
    from tests.support.lesson_call_world import BOUND
    world.voice.data[call_kind_key("t1")] = {**BOUND, "mode": mode}
    world.voice.data["voice_one_call:u1"] = {"in_flight": True}
    return _tutor_app(world.voice, world.handoff, alerts or AsyncMock())


@pytest.mark.asyncio
async def test_a_call_lelik_was_asked_to_send_goes_to_its_project_at_once_and_once():
    from src.domain.owner_inbox import OwnerInboxState
    from tests.support.lesson_call_world import LessonCallWorld, turns
    world = LessonCallWorld()
    app = _world_app(world)

    first = await _submit_tutor(app, turns("Guten Morgen"), send_to_project=True)
    again = await _submit_tutor(app, turns("Guten Morgen"), send_to_project=True)        # a redelivered report

    assert first.status_code == 200 and again.status_code == 200
    assert world.sent_said() == ["Guten Morgen"] and world.files.titled == []           # no model call on the way
    assert (await world.item("t1")).state is OwnerInboxState.DONE
    assert "voice_one_call:u1" not in world.voice.data


@pytest.mark.asyncio
async def test_a_call_not_asked_for_is_kept_new_in_the_inbox_and_sends_nothing():
    from src.domain.owner_inbox import OwnerInboxState
    from tests.support.lesson_call_world import LessonCallWorld, turns
    world = LessonCallWorld()

    response = await _submit_tutor(_world_app(world), turns("Guten Morgen"))

    assert response.status_code == 200 and world.files.sent == []
    assert (await world.item("t1")).state is OwnerInboxState.RECEIVED


@pytest.mark.asyncio
async def test_an_interpreter_calls_report_is_not_kept_even_when_a_send_is_asked():
    from tests.support.lesson_call_world import LessonCallWorld, turns
    world = LessonCallWorld()

    response = await _submit_tutor(_world_app(world, mode="interpreter"), turns("Guten Morgen"), send_to_project=True)

    assert response.status_code == 200 and world.files.sent == [] and await world.item("t1") is None


@pytest.mark.asyncio
async def test_an_oversized_call_is_refused_alerted_by_its_class_and_the_marker_is_still_released():
    from src.domain.call_text_file import MAX_CALL_TEXT_BODY_BYTES
    from tests.support.lesson_call_world import LessonCallWorld, turns
    world, alerts = LessonCallWorld(), AsyncMock()
    long = turns("Guten Morgen")
    long[1]["response_text"] = "Sehr gut. " * (MAX_CALL_TEXT_BODY_BYTES // 10 + 1)

    response = await _submit_tutor(_world_app(world, alerts=alerts), long, send_to_project=True)

    assert response.status_code == 200 and "voice_one_call:u1" not in world.voice.data
    assert await world.item("t1") is None and world.files.sent == []
    assert "LessonCallTooLarge" in alerts.post.await_args.args[0]
    assert "Sehr gut" not in alerts.post.await_args.args[0]


@pytest.mark.asyncio
async def test_a_send_asked_during_the_call_is_not_cut_when_the_relay_goes_away():
    import asyncio
    import json

    from tests.support.lesson_call_world import Files, LessonCallWorld, turns
    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class SlowFiles(Files):
        async def save(self, user_id, account_id, request):
            started.set()
            await release.wait()
            out = await super().save(user_id, account_id, request)
            finished.set()
            return out

    world = LessonCallWorld(files=SlowFiles())
    app = _world_app(world)
    body = {"call_id": "t1", "user_id": "u1", "account_id": "a1", "transcript_text": "hello", "usage_by_model": {},
            "turns": turns("Guten Morgen"), "send_to_project": True}
    messages = [{"type": "http.request", "body": json.dumps(body).encode(), "more_body": False}]

    async def receive():
        if messages:
            return messages.pop(0)
        await started.wait()
        return {"type": "http.disconnect"}          # the relay goes away while the send runs

    async def send(message):
        pass
    scope = {"type": "http", "http_version": "1.1", "asgi": {"spec_version": "2.1"}, "method": "POST",
             "scheme": "https", "path": "/voice/submit-transcript", "raw_path": b"/voice/submit-transcript",
             "query_string": b"", "root_path": "", "client": ("127.0.0.1", 1), "server": ("localhost", 443),
             "headers": [(b"content-type", b"application/json"), (b"authorization", b"Bearer oidc")],
             "extensions": {}}

    await asyncio.wait_for(app(scope, receive, send), 5)    # Quart cancels the handler on the disconnect
    release.set()
    await asyncio.wait_for(finished.wait(), 5)
    assert world.sent_said() == ["Guten Morgen"]


@pytest.mark.asyncio
async def test_a_failed_tutor_handoff_is_alerted_and_the_marker_is_still_released():
    from src.services.coaching_types.learning.tutor_call_handoff_service import TutorCallHandoff
    store, alerts = _Store({"call_kind": "web", "mode": "tutor", "tutor_opening": _OPENING}), AsyncMock()
    handoff = TutorCallHandoff(store, _Files(), digest_key=DIGEST_KEY, wait_s=0.0)

    response = await _submit_tutor(_tutor_app(store, handoff, alerts), [{"request_text": 1}])   # a malformed turn

    assert response.status_code == 200 and "voice_one_call:u1" not in store.data
    assert "tutor call" in alerts.post.await_args.args[0]


@pytest.mark.asyncio
async def test_a_failed_tutor_handoff_whose_alert_fails_too_is_logged_and_the_marker_is_still_released(caplog):
    import logging

    from src.services.coaching_types.learning.tutor_call_handoff_service import TutorCallHandoff
    caplog.set_level(logging.ERROR)
    store = _Store({"call_kind": "web", "mode": "tutor", "tutor_opening": _OPENING})
    handoff = TutorCallHandoff(store, _Files(), digest_key=DIGEST_KEY, wait_s=0.0)
    alerts = AsyncMock()
    alerts.post.side_effect = RuntimeError("alert webhook down")

    response = await _submit_tutor(_tutor_app(store, handoff, alerts), [{"request_text": 1}])   # a malformed turn

    assert response.status_code == 200 and (await response.get_json()) == {"ok": True}
    assert "voice_one_call:u1" not in store.data
    assert any("tutor handoff failure alert failed" in r.getMessage() for r in caplog.records)


# decisions/lelik_voice_modes.md § The speed of his voice: the pace the caller asked for is kept for the next ordinary
# tutor call (its kind record says so), and a bound call's pace goes on with the call.

_ASKED_SLOWER = {"started": "natural", "changes": [{"at": "2026-03-02T09:52:00+00:00", "wish": "slower",
                                                    "before": "natural", "after": "unhurried", "outcome": "next_call",
                                                    "by_caller": True}]}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind, pace, kept", [
    ({"mode": "tutor", "pace_remembered": True}, _ASKED_SLOWER, "unhurried"),
    ({"mode": "tutor", "pace_remembered": True}, {"started": "slow", "changes": []}, "very_slow"),   # nothing asked
    ({"mode": "tutor", "pace_remembered": True}, None, "very_slow"),                                 # an older relay
    ({"mode": "tutor"}, _ASKED_SLOWER, "very_slow"),                                                 # a course's call
    ({"mode": "interpreter"}, _ASKED_SLOWER, "very_slow"),
    ({"mode": "lelik"}, _ASKED_SLOWER, "very_slow"),
])
async def test_only_a_wish_in_an_ordinary_tutor_call_is_kept_for_the_next_one(kind, pace, kept):
    from src.services.tutor_pace_service import TutorPaceService
    from tests.unit.services.test_tutor_pace_service import users
    repo = await users("very_slow")
    store = _Store({"call_kind": "web", **kind})
    app = Quart(__name__)
    app.register_blueprint(create_voice_control_plane_blueprint(
        ephemeral_store=store, quota_service=AsyncMock(), prompt_content_store=AsyncMock(),
        summary_consumer=AsyncMock(), oidc_verifier=AsyncMock(return_value=True), alert_sink=AsyncMock(),
        digest_key=DIGEST_KEY, tutor_pace=TutorPaceService(repo)))

    response = await _submit_tutor(app, [], **({"pace": pace} if pace else {}))

    assert response.status_code == 200 and "voice_one_call:u1" not in store.data
    assert (await repo.get_user("u1")).config.tutor_pace == kept


@pytest.mark.asyncio
async def test_a_pace_that_cannot_be_kept_does_not_lose_the_call(caplog):
    pace_service = AsyncMock()
    pace_service.remember.side_effect = RuntimeError("the store is down")
    store = _Store({"call_kind": "web", "mode": "tutor", "pace_remembered": True})
    app = Quart(__name__)
    app.register_blueprint(create_voice_control_plane_blueprint(
        ephemeral_store=store, quota_service=AsyncMock(), prompt_content_store=AsyncMock(),
        summary_consumer=AsyncMock(), oidc_verifier=AsyncMock(return_value=True), alert_sink=AsyncMock(),
        digest_key=DIGEST_KEY, tutor_pace=pace_service))

    response = await _submit_tutor(app, [], pace=_ASKED_SLOWER)

    assert response.status_code == 200 and "voice_one_call:u1" not in store.data
    assert "the tutor's pace was not kept for u1" in caplog.text


@pytest.mark.asyncio
async def test_a_bound_calls_pace_is_kept_with_the_call():
    from tests.support.lesson_call_world import LessonCallWorld, turns
    world = LessonCallWorld()

    await _submit_tutor(_world_app(world), turns("Guten Morgen"), pace=_ASKED_SLOWER)

    assert (await world.item("t1")).payload["pace"] == _ASKED_SLOWER


@pytest.mark.asyncio
@pytest.mark.parametrize("reported, kept", [
    ([{"turn": 1, "during": False, "away": True}], [{"turn": 1, "during": False, "away": True}]), ("another shape", None)])
async def test_where_the_calls_text_was_away_is_kept_with_the_call_and_never_costs_it(reported, kept):
    from tests.support.lesson_call_world import LessonCallWorld, turns
    world = LessonCallWorld()

    await _submit_tutor(_world_app(world), turns("Guten Morgen"), text_view=reported)

    assert (await world.item("t1")).payload.get("text_view") == kept
