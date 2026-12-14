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
PROCESS = "/api/user/inbox/process"


class LockedPin:
    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return False


class RaisingCabinet:
    async def waiting_items(self, user_id: str):
        raise RuntimeError("store down with a secret detail")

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

    async def process(self, body: Any, headers: Any = None):
        return await self.client.post(PROCESS, json=body, headers=self.headers if headers is None else headers)

    def process_tasks(self):
        return [body for task_type, body in self.world.tasks.worker_tasks() if task_type == "owner_inbox_process"]


async def test_the_list_has_the_waiting_open_and_decided_items_of_the_session_user_as_json_but_no_discarded_one():
    page = Page()
    first = await page.proposed("n1")
    second = await page.proposed("n2", occurred=page.world.now - timedelta(minutes=1))
    gone = await page.proposed("n3", occurred=page.world.now - timedelta(minutes=2))
    await page.proposed("c1", user=OTHER, account="acc-2")
    await page.world.decisions.decide(second.item_id, 1, "accept", InboxSurface.CHAT, user_id=OWNER)
    await page.world.decisions.decide(gone.item_id, 1, "discard", InboxSurface.CHAT, user_id=OWNER)

    resp = await page.get()
    body = await resp.get_json()

    assert resp.status_code == 200 and set(body) == {"waiting", "open", "decided"}
    assert body["waiting"] == []
    assert (await page.world.item("n3")).state is OwnerInboxState.DISCARDED
    [entry] = body["open"]
    assert entry == {
        "item_id": first.item_id, "type_id": "voice_note", "state": "proposed", "revision": 1,
        "received_at": first.received_at.isoformat(), "occurred_at": first.occurred_at.isoformat(),
        "state_at": first.state_at.isoformat(), "lines": ["call dad", "Keep this note (1)"],
        "controls": ["accept", "discard"], "decision_option": None, "decision_surface": None, "failed_step": None}
    [decided] = body["decided"]
    assert (decided["item_id"], decided["state"], decided["controls"], decided["decision_option"],
            decided["decision_surface"]) == (second.item_id, "done", [], "accept", "chat")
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


# ------------------------------------------------------------------------------------------------ waiting, process now

class RaisingProcess:
    async def process_now(self, user_id: str, type_id: str):
        raise RuntimeError("queue down with a secret detail")


async def test_the_list_has_the_items_not_processed_yet_by_type_with_the_next_run():
    page = Page()
    item = await page.world.pending("call dad", "n1")
    due = page.world.now + timedelta(hours=24)
    await page.world.inbox.repo.set_due(OWNER, VOICE, due)
    await page.world.pending("call dad", "c1", user=OTHER, account="acc-2")

    body = await (await page.get()).get_json()

    assert body["waiting"] == [{
        "type_id": "voice_note", "next_run_at": due.isoformat(),
        "items": [{"item_id": item.item_id, "state": "pending", "received_at": item.received_at.isoformat(),
                   "occurred_at": item.occurred_at.isoformat()}]}]
    assert body["open"] == [] and body["decided"] == []


async def test_a_type_with_no_scheduled_run_has_a_null_next_run():
    page = Page()
    await page.world.pending("call dad", "n1")

    [group] = (await (await page.get()).get_json())["waiting"]

    assert group["next_run_at"] is None


async def test_process_now_queues_exactly_one_run_of_the_type_for_the_session_user():
    page = Page()
    await page.world.pending("call dad", "n1")

    resp = await page.process({"type": "voice_note"})

    assert resp.status_code == 200 and await resp.get_json() == {"status": "started"}
    assert page.process_tasks() == [{"task_type": "owner_inbox_process", "user_id": OWNER, "type_id": VOICE,
                                     "item_ids": []}]


async def test_process_now_with_nothing_waiting_is_a_no_op():
    page = Page()
    await page.world.pending("call dad", "c1", user=OTHER, account="acc-2")

    resp = await page.process({"type": "voice_note"})

    assert resp.status_code == 200 and await resp.get_json() == {"status": "nothing"}
    assert page.process_tasks() == []


async def test_process_now_of_an_unknown_type_is_400():
    page = Page()
    await page.world.pending("call dad", "n1")

    resp = await page.process({"type": "bank_transaction"})

    assert resp.status_code == 400 and await resp.get_json() == {"error": "type"}
    assert page.process_tasks() == []


@pytest.mark.parametrize("body", [[], "voice_note", None, {}, {"type": ""}, {"type": 3}, {"types": ["voice_note"]}])
async def test_a_process_body_without_a_type_is_400_body(body):
    page = Page()
    await page.world.pending("call dad", "n1")

    resp = await page.process(body)

    assert resp.status_code == 400 and await resp.get_json() == {"error": "body"}
    assert page.process_tasks() == []


async def test_process_now_is_refused_without_a_session_and_behind_a_locked_pin():
    page = Page()
    locked = Page(facts_pin=LockedPin())
    for p in (page, locked):
        await p.world.pending("call dad", "n1")

    anonymous = await page.process({"type": "voice_note"}, headers={})
    behind_pin = await locked.process({"type": "voice_note"})

    assert anonymous.status_code == 401
    assert (behind_pin.status_code, (await behind_pin.get_json())["error"]) == (403, "facts_locked")
    assert page.process_tasks() == [] and locked.process_tasks() == []


async def test_a_run_that_cannot_be_queued_answers_503(monkeypatch):
    page = Page()
    await page.world.pending("call dad", "n1")

    async def queue_down(*args, **kwargs):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(page.world.queue, "enqueue_worker_task", queue_down)

    resp = await page.process({"type": "voice_note"})

    assert resp.status_code == 503 and await resp.get_json() == {"error": "not_started"}


async def test_process_now_without_the_service_is_501_and_a_failing_one_a_fixed_500():
    missing = await Page(configured=False).process({"type": "voice_note"})
    failing = await Page(cabinet=RaisingProcess()).process({"type": "voice_note"})

    assert (missing.status_code, await missing.get_json()) == (501, {"error": "Inbox not configured"})
    assert (failing.status_code, await failing.get_json()) == (500, {"error": "Internal server error"})

