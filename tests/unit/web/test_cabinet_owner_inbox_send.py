"""The Cabinet's Send of a press-only item (decisions/lesson_calls_in_owner_inbox.md): `POST /api/user/inbox/<id>/send`
over the real `OwnerInboxCabinet` and `OwnerInboxService` of the lesson call's world (`tests/support/lesson_call_world.py`:
the real store, queue and type, the send to the project scripted). Every answer of `send_one` has its status; the route
sits behind the session and the facts PIN; the send is shielded from a client that goes away; the list carries the
box's `press_only` and a call's lines, Process now refuses the box, and a failed list logs only the error's class.
The cast: Alex Doe (`u1`/`a1`) and the call words of `lesson_call_world`."""
import asyncio
import logging
from datetime import timedelta
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.composition.connector_registry import ConnectorRegistry
from src.domain.call_text_file import CallTextFileOutcome
from src.domain.coaching_types.learning.lesson_call import LESSON_CALL_TYPE_ID
from src.domain.owner_inbox import OwnerInboxState, SendOutcome
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.lesson_call_world import ACCOUNT, NOW, USER, Files, LessonCallWorld

LIST = "/api/user/inbox"


class LockedPin:
    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return False


class Page:
    def __init__(self, files: Optional[Files] = None, facts_pin: Any = None, configured: bool = True,
                 cabinet: Optional[Any] = None) -> None:
        self.world = LessonCallWorld(files=files)
        w = self.world
        service = cabinet or (OwnerInboxCabinet(w.inbox.repo, {LESSON_CALL_TYPE_ID: w.type}, w.service, w.settings,
                                                clock=lambda: w.now) if configured else None)
        verifier, self.headers = cabinet_session_for(USER, ACCOUNT)
        self.app = Quart("test_cabinet_owner_inbox_send")
        self.app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
            embedding_service=MagicMock(), connectors=ConnectorRegistry(), facts_pin=facts_pin, owner_inbox=service))
        self.client = self.app.test_client()

    async def kept(self, ticket: str = "t1") -> str:
        await self.world.ended(ticket)
        return self.world.item_id(ticket)

    async def send(self, item_id: str, headers: Any = None):
        resp = await self.client.post(f"{LIST}/{item_id}/send", headers=self.headers if headers is None else headers)
        return resp.status_code, await resp.get_json()


async def test_a_press_sends_the_call_and_a_second_press_answers_already_sent_with_nothing_sent_again():
    page = Page()
    item_id = await page.kept()

    first, second = await page.send(item_id), await page.send(item_id)

    assert first == (200, {"status": "sent"}) and second == (200, {"status": "already_sent"})
    assert page.world.sent_said() == ["Guten Morgen"]
    assert (await page.world.item("t1")).state is OwnerInboxState.DONE


@pytest.mark.parametrize("outcome, answer", [
    (CallTextFileOutcome(saved=False, reason="no_project"), (409, {"error": "no_project"})),
    (CallTextFileOutcome(saved=False, reason="failed"), (502, {"error": "failed"})),
], ids=["no-project", "failed"])
async def test_a_send_that_did_not_get_through_answers_why_and_the_call_stays_new(outcome, answer):
    page = Page(files=Files(outcome))
    item_id = await page.kept()

    assert await page.send(item_id) == answer
    assert (await page.world.item("t1")).state in (OwnerInboxState.RECEIVED, OwnerInboxState.PENDING)


async def test_a_press_while_another_send_goes_is_409_busy_and_sends_nothing():
    page = Page()
    item_id = await page.kept()
    assert await page.world.inbox.repo.take_run_lock(USER, LESSON_CALL_TYPE_ID, "other", NOW, NOW + timedelta(minutes=5))

    assert await page.send(item_id) == (409, {"error": "busy"})
    assert page.world.files.sent == []


async def test_an_unknown_item_is_404_and_a_locked_account_403_and_neither_sends():
    page = Page()
    item_id = await page.kept()

    unknown = await page.send("0" * 32)
    page.world.users.active = False
    locked = await page.send(item_id)

    assert unknown == (404, {"error": "not_found"}) and locked == (403, {"error": "locked"})
    assert page.world.files.sent == []


async def test_the_send_is_refused_without_a_session_and_behind_a_locked_pin_and_answers_501_unconfigured():
    page, behind = Page(), Page(facts_pin=LockedPin())
    item_id, behind_id = await page.kept(), await behind.kept()

    anonymous = await page.send(item_id, headers={})
    locked = await behind.send(behind_id)
    missing = await Page(configured=False).send(item_id)

    assert anonymous[0] == 401 and locked == (403, {"error": "facts_locked"})
    assert missing == (501, {"error": "Inbox not configured"})
    assert page.world.files.sent == [] and behind.world.files.sent == []


class Raising:
    """A cabinet whose every call raises an error quoting a call's words."""

    async def notes(self, user_id: str):
        raise ValueError("payload turns: 'Guten Morgen'")

    async def send(self, user_id: str, item_id: str):
        raise ValueError("payload turns: 'Guten Morgen'")


async def test_a_failing_list_or_send_answers_a_fixed_500_and_logs_the_errors_class_never_its_text(caplog):
    page = Page(cabinet=Raising())
    caplog.set_level(logging.INFO)

    listed = await page.client.get(LIST, headers=page.headers)
    sent = await page.send("i1")

    assert (listed.status_code, await listed.get_json()) == (500, {"error": "Internal server error"})
    assert sent == (500, {"error": "Internal server error"})
    assert "ValueError" in caplog.text and "Guten Morgen" not in caplog.text


class Slow:
    """A cabinet whose send waits for `go`, then records that it finished."""

    def __init__(self) -> None:
        self.started, self.go, self.done = asyncio.Event(), asyncio.Event(), False

    async def send(self, user_id: str, item_id: str) -> SendOutcome:
        self.started.set()
        await self.go.wait()
        self.done = True
        return SendOutcome.SENT


async def test_a_send_whose_client_went_away_still_finishes():
    slow = Slow()
    page = Page(cabinet=slow)
    path = f"{LIST}/i1/send"
    messages = [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive():
        if messages:
            return messages.pop(0)
        await slow.started.wait()
        return {"type": "http.disconnect"}          # the client goes away while the send runs

    async def send(message):
        pass
    scope = {"type": "http", "http_version": "1.1", "asgi": {"spec_version": "2.1"}, "method": "POST",
             "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "client": ("127.0.0.1", 1), "server": ("localhost", 443),
             "headers": [(k.lower().encode(), v.encode()) for k, v in page.headers.items()], "extensions": {}}

    await asyncio.wait_for(page.app(scope, receive, send), 5)    # Quart cancels the handler on the disconnect
    slow.go.set()
    for _ in range(20):
        await asyncio.sleep(0)

    assert slow.done is True


async def test_the_list_marks_the_box_press_only_and_gives_a_calls_lines_and_process_now_refuses_it():
    page = Page()
    await page.kept()

    body = await (await page.client.get(LIST, headers=page.headers)).get_json()
    process = await page.client.post(f"{LIST}/process", json={"type": LESSON_CALL_TYPE_ID}, headers=page.headers)

    [box] = body["boxes"]
    assert box["box"] == LESSON_CALL_TYPE_ID and box["press_only"] is True
    [entry] = body["notes"]
    assert entry["card"]["lines"] == [{"who": "lelik", "text": "Hallo Alex!"}, {"who": "owner", "text": "Guten Morgen"},
                                      {"who": "lelik", "text": "Sehr gut."}]
    assert entry["card"]["title"] == "" and entry["card"]["duration_s"] == 360.0
    assert (process.status_code, await process.get_json()) == (409, {"error": "press_only"})
    assert page.world.worker_tasks("owner_inbox_process") == []
