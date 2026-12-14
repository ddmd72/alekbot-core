"""The Cabinet's Inbox routes (VOICE_NOTES_RFC §9.8) over the real owner inbox service, stores, digest and decisions seam
(`ChatWorld`). Callers come from the invented cast: usr-1 Alex (acc-1), usr-2 Clara (acc-2)."""
from datetime import timedelta
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.composition.connector_registry import ConnectorRegistry
from src.domain.owner_inbox import MAX_ATTEMPTS, OwnerInboxState
from src.domain.owner_inbox_proposal import InboxSurface
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.owner_inbox_chat_world import OTHER, OWNER, VOICE, ChatWorld

LIST = "/api/user/inbox"


class LockedPin:
    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return False


class RaisingCabinet:
    async def open_items(self, user_id: str):
        raise RuntimeError("store down with a secret detail")

    async def decided_items(self, user_id: str):
        raise RuntimeError("store down with a secret detail")

    async def decide(self, *args: Any):
        raise RuntimeError("store down with a secret detail")


class Page:
    def __init__(self, user: str = OWNER, account: str = "acc-1", facts_pin: Any = None, configured: bool = True,
                 cabinet: Optional[Any] = None) -> None:
        self.world = ChatWorld()
        service = cabinet or (OwnerInboxCabinet(self.world.inbox.repo, self.world.types, self.world.decisions,
                                                 self.world.service)
                              if configured else None)
        verifier, self.headers = cabinet_session_for(user, account)
        self.app = Quart("test_cabinet_owner_inbox")
        self.app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
            embedding_service=MagicMock(), connectors=ConnectorRegistry(), facts_pin=facts_pin, owner_inbox=service))
        self.client = self.app.test_client()

    async def proposed(self, source: str = "n1", **kwargs: Any):
        await self.world.pending("call dad", source, **kwargs)
        await self.world.service.run(kwargs.get("user", OWNER), [VOICE])
        return await self.world.item(source, user=kwargs.get("user", OWNER))

    async def get(self):
        return await self.client.get(LIST, headers=self.headers)

    async def decide(self, item_id: str, body: Any):
        return await self.client.post(f"{LIST}/{item_id}/decide", json=body, headers=self.headers)


async def test_the_list_has_the_open_and_the_decided_items_of_the_session_user_as_json():
    page = Page()
    first = await page.proposed("n1")
    second = await page.proposed("n2", occurred=page.world.now - timedelta(minutes=1))
    await page.proposed("c1", user=OTHER, account="acc-2")
    await page.world.decisions.decide(second.item_id, 1, "discard", InboxSurface.CHAT, user_id=OWNER)

    resp = await page.get()
    body = await resp.get_json()

    assert resp.status_code == 200 and set(body) == {"open", "decided"}
    [entry] = body["open"]
    assert entry == {
        "item_id": first.item_id, "type_id": "voice_note", "state": "proposed", "revision": 1,
        "received_at": first.received_at.isoformat(), "occurred_at": first.occurred_at.isoformat(),
        "state_at": first.state_at.isoformat(), "lines": ["call dad", "Keep this note (1)"],
        "controls": ["accept", "discard"], "decision_option": None, "decision_surface": None, "failed_step": None}
    [decided] = body["decided"]
    assert (decided["item_id"], decided["state"], decided["controls"], decided["decision_option"],
            decided["decision_surface"]) == (second.item_id, "discarded", [], "discard", "chat")
    assert entry["received_at"].endswith("+00:00")


async def test_accept_answers_applied_with_the_new_state_and_the_item_is_done():
    page = Page()
    item = await page.proposed()

    resp = await page.decide(item.item_id, {"revision": item.revision, "option": "accept"})

    assert resp.status_code == 200 and await resp.get_json() == {"status": "applied", "state": "done"}
    assert (await page.world.item("n1")).state is OwnerInboxState.DONE


async def test_retry_on_a_failed_item_is_a_decision_with_the_retry_option():
    page = Page()
    await page.world.pending("call dad", "n1")
    page.world.voice.process_fails = True
    for _ in range(MAX_ATTEMPTS):
        await page.world.service.run(OWNER, [VOICE])
    item = await page.world.item("n1")

    resp = await page.decide(item.item_id, {"revision": item.revision, "option": "retry"})

    assert resp.status_code == 200 and (await resp.get_json())["state"] == "pending"


async def test_a_stale_revision_is_409():
    page = Page()
    item = await page.proposed()

    resp = await page.decide(item.item_id, {"revision": 9, "option": "accept"})

    assert resp.status_code == 409 and await resp.get_json() == {"error": "stale"}
    assert (await page.world.item("n1")).state is OwnerInboxState.PROPOSED


async def test_another_users_item_is_403_an_unknown_id_404():
    page = Page()
    clara = await page.proposed("c1", user=OTHER, account="acc-2")

    other = await page.decide(clara.item_id, {"revision": 1, "option": "discard"})
    unknown = await page.decide("i-unknown", {"revision": 1, "option": "discard"})

    assert (other.status_code, await other.get_json()) == (403, {"error": "other_user"})
    assert (unknown.status_code, await unknown.get_json()) == (404, {"error": "not_found"})
    assert (await page.world.item("c1", user=OTHER)).state is OwnerInboxState.PROPOSED


@pytest.mark.parametrize("option", ["defer", "edit", "approve"])
async def test_an_option_the_item_does_not_carry_in_the_cabinet_is_400(option):
    page = Page()
    item = await page.proposed()

    resp = await page.decide(item.item_id, {"revision": item.revision, "option": option})

    assert resp.status_code == 400 and await resp.get_json() == {"error": "option"}


@pytest.mark.parametrize("body", [[], "accept", None, {}, {"revision": 1}, {"option": "accept"},
                                  {"revision": "1", "option": "accept"}, {"revision": True, "option": "accept"},
                                  {"revision": 1, "option": ""}, {"revision": 1, "option": 3}])
async def test_a_body_that_is_not_a_revision_and_an_option_is_400_body(body):
    page = Page()
    item = await page.proposed()

    resp = await page.decide(item.item_id, body)

    assert resp.status_code == 400 and await resp.get_json() == {"error": "body"}
    assert (await page.world.item("n1")).state is OwnerInboxState.PROPOSED


async def test_a_locked_facts_pin_refuses_both_routes():
    page = Page(facts_pin=LockedPin())
    item = await page.proposed()

    answers = [await page.get(), await page.decide(item.item_id, {"revision": 1, "option": "accept"})]

    assert [r.status_code for r in answers] == [403, 403]
    assert [(await r.get_json())["error"] for r in answers] == ["facts_locked", "facts_locked"]
    assert (await page.world.item("n1")).state is OwnerInboxState.PROPOSED


async def test_without_the_service_both_routes_answer_501():
    page = Page(configured=False)

    answers = [await page.get(), await page.decide("i1", {"revision": 1, "option": "accept"})]

    assert [r.status_code for r in answers] == [501, 501]
    assert await answers[0].get_json() == {"error": "Inbox not configured"}


async def test_a_failing_service_answers_a_fixed_500_without_its_detail():
    page = Page(cabinet=RaisingCabinet())

    answers = [await page.get(), await page.decide("i1", {"revision": 1, "option": "accept"})]

    assert [r.status_code for r in answers] == [500, 500]
    assert [await r.get_json() for r in answers] == [{"error": "Internal server error"}] * 2
