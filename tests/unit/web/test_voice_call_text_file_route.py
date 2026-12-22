"""`POST /api/voice/call-text/file` and the start response's `file_to_drive` flag."""
import asyncio
import json
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from quart import Quart

from src.domain.call_text_file import (
    MAX_CALL_TEXT_BODY_BYTES,
    MAX_CALL_TEXT_ENTRIES,
    CallTextFileOutcome,
)
from src.domain.media_room_caller_leg import CallerLeg
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from src.domain.coaching_types.learning.lesson_call import LESSON_CALL_TYPE_ID
from src.web.voice_web_call_app import create_voice_web_call_blueprint
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.lesson_call_world import ACCOUNT, BOUND, UNBOUND, USER, Files, LessonCallWorld
from tests.support.lesson_call_world import OPENING as WORLD_OPENING
from tests.support.voice_tickets import DIGEST_KEY, call_kind_key, open_ticket
from tests.unit.web.test_voice_web_call_app import MemoryStore, _setup

PAIR = {"source": "We have a booking under RM-55120.", "translation": "Abbiamo una prenotazione con il codice RM-55120."}
BODY = {"target": "drive", "mode": "interpreter", "duration_s": 30, "entries": [PAIR]}

AUTH: dict = {}   # the Bearer header of the app's one signed-in session, set by `_app()`


def _service(outcome=None, available=True):
    service = MagicMock()
    service.save = AsyncMock(return_value=outcome or CallTextFileOutcome(saved=True, path="Acme/Inbox/x.md"))
    service.drive_available = AsyncMock(return_value=available)
    return service


def _app(service, user="u1"):
    cabinet_sessions, _bearer = cabinet_session_for(user, "a1")
    AUTH.update(_bearer)
    room = AsyncMock()
    room.open_caller.return_value = CallerLeg("S1", "ANSWER")
    store = MemoryStore()
    app = Quart(__name__)
    app.register_blueprint(create_voice_web_call_blueprint(
        cabinet_sessions=cabinet_sessions, call_setup=_setup(store), media_room=room, ephemeral_store=store,
        relay_base_url="wss://relay.example.com", cipher=AesGcmTestCipher(), digest_key=b"k" * 32,
        call_text_files=service))
    return app


async def _post(app, body=BODY, headers=AUTH, raw=None):
    data = raw if raw is not None else json.dumps(body)
    resp = await app.test_client().post("/api/voice/call-text/file", data=data, headers=headers)
    return resp, await resp.get_json()


async def test_no_jwt_is_401():
    resp, _ = await _post(_app(_service()), headers={})
    assert resp.status_code == 401


async def test_the_owner_is_the_jwt_user_and_a_saved_file_answers_its_path():
    service = _service()
    resp, body = await _post(_app(service, user="u7"))
    assert resp.status_code == 200 and body == {"ok": True, "path": "Acme/Inbox/x.md"}
    user_id, account_id, request = service.save.await_args.args
    assert (user_id, account_id, request.target) == ("u7", "a1", "drive")


async def test_a_body_with_a_user_id_cannot_change_the_owner():
    service = _service()
    await _post(_app(service, user="u7"), {**BODY, "user_id": "someone-else"})
    assert service.save.await_args.args[0] == "u7"


async def test_no_service_is_503():
    resp, _ = await _post(_app(None))
    assert resp.status_code == 503


async def test_a_content_length_over_the_cap_is_413_and_nothing_is_saved():
    service = _service()
    resp, _ = await _post(_app(service), raw=b"x" * (MAX_CALL_TEXT_BODY_BYTES + 1))
    assert resp.status_code == 413
    service.save.assert_not_awaited()


async def test_a_real_length_over_the_cap_without_a_content_length_is_413():
    service = _service()
    app = _app(service)

    # A body whose Content-Length understates its real size (or has none) is not capped by Quart itself.
    resp = await app.test_client().post("/api/voice/call-text/file", data=b"{" + b" " * (MAX_CALL_TEXT_BODY_BYTES + 1),
                                        headers={**AUTH, "Content-Length": "10"})
    assert resp.status_code == 413
    service.save.assert_not_awaited()


async def test_too_many_entries_is_413():
    service = _service()
    resp, _ = await _post(_app(service), {**BODY, "entries": [PAIR] * (MAX_CALL_TEXT_ENTRIES + 1)})
    assert resp.status_code == 413
    service.save.assert_not_awaited()


@pytest.mark.parametrize("raw", [b"not json", b"[]", b'{"target": "drive"}'])
async def test_a_malformed_body_is_400(raw):
    service = _service()
    resp, _ = await _post(_app(service), raw=raw)
    assert resp.status_code == 400
    service.save.assert_not_awaited()


async def test_a_mode_without_a_call_file_is_400():
    resp, _ = await _post(_app(_service()), {**BODY, "mode": "lelik"})
    assert resp.status_code == 400


@pytest.mark.parametrize("reason,status", [("not_connected", 409), ("refused", 409), ("no_chat", 409),
                                           ("failed", 502)])
async def test_a_failed_save_answers_its_reason(reason, status):
    resp, body = await _post(_app(_service(CallTextFileOutcome(saved=False, reason=reason))))
    assert resp.status_code == status and body == {"ok": False, "reason": reason}


PROJECT_BODY = {"target": "project", "mode": "tutor", "duration_s": 30,
                "entries": [{"source": "Hola", "translation": "¡Hola!"}, {"note": "Said without help."}]}

OPENING = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),))


def _app_with_handoff(handoff, service):
    """`_app` with the tutor call's handoff, as `main()` wires it."""
    cabinet_sessions, _bearer = cabinet_session_for("u1", "a1")
    AUTH.update(_bearer)
    app = Quart(__name__)
    app.register_blueprint(create_voice_web_call_blueprint(
        cabinet_sessions=cabinet_sessions, call_setup=_setup(MemoryStore()), media_room=AsyncMock(),
        ephemeral_store=MemoryStore(), relay_base_url="wss://relay.example.com", cipher=AesGcmTestCipher(),
        digest_key=b"k" * 32, call_text_files=service, tutor_handoff=handoff))
    return app


APP_BODY = {"target": "project", "mode": "tutor", "duration_s": 30, "entries": [PAIR]}   # the iOS app's old body


async def test_a_project_send_with_no_call_kept_is_409_no_call():
    from src.services.coaching_types.learning.tutor_call_handoff_service import TutorCallHandoff
    service = _service()
    handoff = TutorCallHandoff(MemoryStore(), service, digest_key=b"k" * 32, wait_s=0.0)

    resp, body = await _post(_app_with_handoff(handoff, service), APP_BODY)

    assert resp.status_code == 409 and body == {"ok": False, "reason": "no_call"}
    service.save.assert_not_awaited()


async def test_a_note_for_the_drive_is_400():
    service = _service()
    resp, _ = await _post(_app(service), {**PROJECT_BODY, "target": "drive"})
    assert resp.status_code == 400
    service.save.assert_not_awaited()


# ---------------------------------------------------------------------------------------------- the page's own call
# decisions/lesson_calls_in_owner_inbox.md: a tutor call bound to a project is kept in the owner inbox from the relay's
# report; the page's "To project" names its call by `call_id` (written down at its hangup, while the ticket is known) and
# sends that call, never another one, through `OwnerInboxService.send_one`. The real handoff, inbox service and store of
# the lesson call's world; the web call app's start and hangup over the same voice store.

def _call_app(world: LessonCallWorld):
    """The web call app as `main()` wires it, over the world's voice store and handoff."""
    from tests.unit.web.test_voice_web_call_app import CIPHER, _room
    cabinet_sessions, bearer = cabinet_session_for(USER, ACCOUNT)
    AUTH.update(bearer)
    app = Quart(__name__)
    app.register_blueprint(create_voice_web_call_blueprint(
        cabinet_sessions=cabinet_sessions, call_setup=_setup(world.voice), media_room=_room(),
        ephemeral_store=world.voice, relay_base_url="wss://relay.example.com", cipher=CIPHER, digest_key=DIGEST_KEY,
        call_text_files=_service(), tutor_handoff=world.handoff))
    return app


async def _a_call(world: LessonCallWorld, app, said: str, kind=None) -> str:
    """One tutor call on the page: started, opened bound to its project, hung up, then reported by the relay with what
    the learner `said`; its `call_id`."""
    from tests.unit.web.test_voice_web_call_app import CIPHER
    client = app.test_client()
    started = await client.post("/api/voice/web-call", json={"sdp": "OFFER", "mid": "0", "mode": "tutor"},
                                headers=AUTH)
    call_id = (await started.get_json())["call_id"]
    record_key = f"voice_web_call:{call_id}"
    ticket = await open_ticket(CIPHER, record_key, world.voice.data[record_key])
    world.voice.data[call_kind_key(ticket)] = BOUND if kind is None else kind
    await client.post(f"/api/voice/web-call/{call_id}/hangup", headers=AUTH)
    await world.ended(ticket, kind, said=said)
    return call_id


def _press(call_id) -> dict:
    return {**PROJECT_BODY, "call_id": call_id}


async def test_the_button_sends_its_pages_call_even_when_an_older_unsent_one_waits_and_a_second_press_sends_nothing():
    # Red first: on main the button sent the user's last kept call, whichever page pressed it.
    world = LessonCallWorld()
    app = _call_app(world)
    morning = await _a_call(world, app, "Guten Morgen")
    evening = await _a_call(world, app, "Guten Abend")

    first, body = await _post(app, _press(morning))
    second, again = await _post(app, _press(morning))

    assert (first.status_code, body["ok"]) == (200, True) and (second.status_code, again["ok"]) == (200, True)
    assert world.sent_said() == ["Guten Morgen"]
    later, _ = await _post(app, _press(evening))
    assert later.status_code == 200 and world.sent_said() == ["Guten Morgen", "Guten Abend"]


@pytest.mark.parametrize("body", [
    {"target": "project", "mode": "tutor", "duration_s": 30},               # no call named
    {"target": "project", "mode": "tutor", "duration_s": 30, "call_id": "a-call-of-no-page"},
], ids=["no-call-id", "unknown-call-id"])
async def test_a_press_that_names_no_call_of_the_users_is_409_no_call_and_sends_nothing(body):
    world = LessonCallWorld()
    app = _call_app(world)
    await _a_call(world, app, "Guten Morgen")

    resp, answer = await _post(app, body)

    assert (resp.status_code, answer) == (409, {"ok": False, "reason": "no_call"}) and world.files.sent == []


async def test_a_call_that_opened_unbound_is_409_no_project_at_once():
    world = LessonCallWorld()
    app = _call_app(world)
    call_id = await _a_call(world, app, "Guten Morgen", kind=UNBOUND)

    resp, answer = await _post(app, _press(call_id))

    assert (resp.status_code, answer) == (409, {"ok": False, "reason": "no_project"}) and world.files.sent == []


@pytest.mark.parametrize("outcome, status, reason", [
    (CallTextFileOutcome(saved=False, reason="no_project"), 409, "no_project"),   # its project closed since
    (CallTextFileOutcome(saved=False, reason="failed"), 502, "failed"),
], ids=["project-closed", "failed"])
async def test_a_send_that_did_not_get_through_answers_its_reason(outcome, status, reason):
    world = LessonCallWorld(files=Files(outcome))
    app = _call_app(world)
    call_id = await _a_call(world, app, "Guten Morgen")

    resp, answer = await _post(app, _press(call_id))

    assert (resp.status_code, answer) == (status, {"ok": False, "reason": reason})


async def test_a_press_while_another_send_goes_is_409_busy():
    world = LessonCallWorld()
    app = _call_app(world)
    call_id = await _a_call(world, app, "Guten Morgen")
    assert await world.inbox.repo.take_run_lock(USER, LESSON_CALL_TYPE_ID, "other", world.now,
                                                world.now + timedelta(minutes=5))

    resp, answer = await _post(app, _press(call_id))

    assert (resp.status_code, answer) == (409, {"ok": False, "reason": "busy"}) and world.files.sent == []


async def test_the_lines_and_list_in_the_body_are_never_the_calls():
    world = LessonCallWorld()
    app = _call_app(world)
    call_id = await _a_call(world, app, "Guten Morgen")
    other = LessonOpening("other", (MustSayWord("W9", "der Baum"),))

    resp, _ = await _post(app, {**_press(call_id), "opening": other.to_record(),
                                "entries": [{"source": "Gute Nacht", "translation": "Schlaf gut."}]})

    assert resp.status_code == 200
    (request,) = world.files.sent
    assert request.opening == WORLD_OPENING and [e.source for e in request.entries] == ["", "Guten Morgen"]


async def test_a_page_that_goes_away_does_not_cut_the_send():
    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class SlowFiles(Files):
        async def save(self, user_id, account_id, request):
            started.set()
            await release.wait()
            out = await super().save(user_id, account_id, request)
            finished.set()
            return out

    world = LessonCallWorld(files=SlowFiles())
    app = _call_app(world)
    call_id = await _a_call(world, app, "Guten Morgen")
    messages = [{"type": "http.request", "body": json.dumps(_press(call_id)).encode(), "more_body": False}]

    async def receive():
        if messages:
            return messages.pop(0)
        await started.wait()
        return {"type": "http.disconnect"}          # the client goes away while the send runs

    async def send(message):
        pass
    scope = {"type": "http", "http_version": "1.1", "asgi": {"spec_version": "2.1"}, "method": "POST",
             "scheme": "https", "path": "/api/voice/call-text/file", "raw_path": b"/api/voice/call-text/file",
             "query_string": b"", "root_path": "", "client": ("127.0.0.1", 1), "server": ("localhost", 443),
             "headers": [(k.lower().encode(), v.encode()) for k, v in AUTH.items()]
             + [(b"content-type", b"application/json")], "extensions": {}}

    await asyncio.wait_for(app(scope, receive, send), 5)    # Quart cancels the handler on the disconnect
    release.set()
    await asyncio.wait_for(finished.wait(), 5)
    assert world.sent_said() == ["Guten Morgen"]


async def _start(app, mode=None):
    payload = {"sdp": "OFFER", "mid": "0", **({"mode": mode} if mode else {})}
    resp = await app.test_client().post("/api/voice/web-call", json=payload, headers=AUTH)
    return resp, await resp.get_json()


@pytest.mark.parametrize("mode,available,flag", [("interpreter", True, True), ("tutor", True, True),
                                                 ("interpreter", False, False), ("lelik", True, False),
                                                 (None, True, False)])
async def test_the_start_flag_follows_the_mode_and_the_drive(mode, available, flag):
    service = _service(available=available)
    resp, body = await _start(_app(service), mode)
    assert resp.status_code == 201 and body["file_to_drive"] is flag
    if mode not in ("interpreter", "tutor"):
        service.drive_available.assert_not_awaited()


async def test_a_raising_service_still_starts_the_call_with_the_flag_false():
    service = _service()
    service.drive_available.side_effect = RuntimeError("boom")
    resp, body = await _start(_app(service), "interpreter")
    assert resp.status_code == 201 and body["file_to_drive"] is False


async def test_with_no_service_the_flag_is_false():
    resp, body = await _start(_app(None), "interpreter")
    assert resp.status_code == 201 and body["file_to_drive"] is False
