"""The Cabinet's Inbox routes (VOICE_NOTES_RFC §9.8) over the real owner inbox service and stores (`ChatWorld`): the
notes list, Process now and Retry. Callers come from the invented cast: usr-1 Alex (acc-1), usr-2 Clara (acc-2)."""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.composition.connector_registry import ConnectorRegistry
from src.domain.owner_inbox import RUN_LOCK_FOR, OwnerInboxState, item_id_for
from src.domain.owner_inbox_cabinet_view import (
    CabinetInboxEntry, CabinetStatus, InboxCard, InboxCardFile, SenderKind)
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.owner_inbox_chat_world import MEMORY, OTHER, OWNER, VOICE, ChatWorld

LIST = "/api/user/inbox"
PROCESS = "/api/user/inbox/process"
# reviewer edit, lesson calls in the owner inbox: a card carries a call's `lines` (empty for any other item) and a box
# whether it is `press_only` (False for both boxes here); the cards and boxes below gain these fields at those values
CALL_DAD_CARD = {"title": "call dad", "text": ["call dad"], "files": [], "sender": None, "sender_kind": None,
                 "duration_s": None, "cut_short": False, "file": None, "lines": []}  # CodeType's card of "call dad"


class LockedPin:
    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return False


class RaisingCabinet:
    async def notes(self, user_id: str):
        raise RuntimeError("store down with a secret detail")

    async def retry(self, *args: Any):
        raise RuntimeError("store down with a secret detail")


class Page:
    def __init__(self, user: str = OWNER, account: str = "acc-1", facts_pin: Any = None, configured: bool = True,
                 cabinet: Optional[Any] = None) -> None:
        self.world = ChatWorld()
        service = cabinet or (OwnerInboxCabinet(self.world.inbox.repo, self.world.types, self.world.service,
                                                 self.world.settings)
                              if configured else None)
        verifier, self.headers = cabinet_session_for(user, account)
        self.app = Quart("test_cabinet_owner_inbox")
        self.app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
            embedding_service=MagicMock(), connectors=ConnectorRegistry(), facts_pin=facts_pin, owner_inbox=service))
        self.client = self.app.test_client()

    async def handed(self, source: str = "n1", **kwargs: Any):
        await self.world.pending("call dad", source, **kwargs)
        await self.world.service.run(kwargs.get("user", OWNER), [VOICE])
        return await self.world.item(source, user=kwargs.get("user", OWNER))

    async def get(self):
        return await self.client.get(LIST, headers=self.headers)

    async def retry(self, item_id: str):
        return await self.client.post(f"{LIST}/{item_id}/retry", headers=self.headers)

    async def process(self, body: Any, headers: Any = None):
        return await self.client.post(PROCESS, json=body, headers=self.headers if headers is None else headers)

    def process_tasks(self):
        return [body for task_type, body in self.world.tasks.worker_tasks() if task_type == "owner_inbox_process"]


async def _discarding(item: Any):
    from src.domain.owner_inbox import PrepareDiscard
    return PrepareDiscard(reason="empty_transcript")


async def test_the_list_has_the_new_and_handed_notes_of_the_session_user_as_json_but_no_discarded_one():
    page = Page()
    handed = await page.handed("n2", occurred=page.world.now - timedelta(minutes=1))
    await page.handed("c1", user=OTHER, account="acc-2")
    new = await page.world.pending("call dad", "n1")
    page.world.voice.prepare = _discarding                  # type: ignore[method-assign]
    await page.world.service.receive(VOICE, OWNER, "acc-1", "n3", {"text": ""}, page.world.now - timedelta(minutes=2),
                                     "h-n3")
    gone = await page.world.service.prepare(item_id_for(OWNER, VOICE, "n3"))

    resp = await page.get()
    body = await resp.get_json()

    assert resp.status_code == 200 and set(body) == {"boxes", "notes"}
    assert gone is not None and gone.state is OwnerInboxState.DISCARDED
    assert [(n["item_id"], n["status"]) for n in body["notes"]] == [(handed.item_id, "handed"), (new.item_id, "new")]
    entry = body["notes"][0]                                    # newest first by recording time: -1 min, then -5 min
    assert entry == {
        "item_id": handed.item_id, "type_id": "voice_note", "status": "handed",
        "occurred_at": handed.occurred_at.isoformat(), "received_at": handed.received_at.isoformat(),
        "status_at": handed.state_at.isoformat(), "card": CALL_DAD_CARD, "read_note": None, "schedule": None,
        "next_run_at": None, "failed_step": None}
    assert entry["received_at"].endswith("+00:00")


async def test_a_locked_facts_pin_refuses_both_routes():
    page = Page(facts_pin=LockedPin())
    item_id = await _failed(page)

    answers = [await page.get(), await page.retry(item_id)]

    assert [r.status_code for r in answers] == [403, 403]
    assert [(await r.get_json())["error"] for r in answers] == ["facts_locked", "facts_locked"]
    assert (await page.world.item("n1")).state is OwnerInboxState.FAILED


async def test_without_the_service_both_routes_answer_501():
    page = Page(configured=False)

    answers = [await page.get(), await page.retry("i1")]

    assert [r.status_code for r in answers] == [501, 501]
    assert await answers[0].get_json() == {"error": "Inbox not configured"}


async def test_a_failing_service_answers_a_fixed_500_without_its_detail():
    page = Page(cabinet=RaisingCabinet())

    answers = [await page.get(), await page.retry("i1")]

    assert [r.status_code for r in answers] == [500, 500]
    assert [await r.get_json() for r in answers] == [{"error": "Internal server error"}] * 2


# ------------------------------------------------------------------------------------------------ waiting, process now

class RaisingProcess:
    async def process_now(self, user_id: str, type_id: str):
        raise RuntimeError("queue down with a secret detail")


async def test_a_new_note_of_a_type_with_no_scheduled_run_has_a_null_next_run():
    page = Page()
    await page.world.pending("call dad", "n1")

    [entry] = (await (await page.get()).get_json())["notes"]

    assert (entry["status"], entry["schedule"], entry["next_run_at"]) == ("new", "daily", None)


async def test_process_now_queues_exactly_one_run_of_the_type_for_the_session_user():
    page = Page()
    await page.world.pending("call dad", "n1")

    resp = await page.process({"type": "voice_note"})

    assert resp.status_code == 200 and await resp.get_json() == {"status": "started"}
    assert page.process_tasks() == [{"task_type": "owner_inbox_process", "user_id": OWNER, "type_id": VOICE}]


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



# ------------------------------------------------------------------------------------------------ the notes list and Retry

async def _failed(page: Page, source: str = "n1", user: str = OWNER) -> str:
    from src.domain.owner_inbox import MAX_ATTEMPTS, InboxStep, attempt_failed, item_id_for
    world = page.world
    await world.service.receive(VOICE, user, f"acc-{user[-1]}", source, {"text": "call dad"},
                                world.now - timedelta(minutes=3), f"h-{source}")
    for _ in range(MAX_ATTEMPTS):
        item = await world.item(source, user=user)
        assert await world.inbox.repo.apply(attempt_failed(item, InboxStep.PREPARE, "prepare: RuntimeError", world.now))
    return item_id_for(user, VOICE, source)


async def retry(page: Page, item_id: str):
    return await page.client.post(f"{LIST}/{item_id}/retry", headers=page.headers)


async def test_the_list_is_the_session_users_notes_with_their_status_as_json():
    page = Page()
    new = await page.world.pending("call dad", "n1")
    due = page.world.now + timedelta(hours=20)
    await page.world.inbox.repo.set_due(OWNER, VOICE, due)
    await page.world.pending("call dad", "c1", user=OTHER, account="acc-2")

    resp = await page.get()

    idle = {"state": "idle", "requested_at": None, "started_at": None, "done": None, "total": None}
    assert resp.status_code == 200
    assert await resp.get_json() == {
        "boxes": [{"box": VOICE, "run": idle, "last_result": None, "last_run_at": None, "press_only": False},
                  {"box": MEMORY, "run": idle, "last_result": None, "last_run_at": None, "press_only": False}],
        "notes": [{
            "item_id": new.item_id, "type_id": "voice_note", "status": "new",
            "occurred_at": new.occurred_at.isoformat(), "received_at": new.received_at.isoformat(),
            "status_at": new.state_at.isoformat(), "card": CALL_DAD_CARD, "read_note": None, "schedule": "daily",
            "next_run_at": due.isoformat(), "failed_step": None}]}


async def test_a_failed_note_is_listed_with_its_step_and_retry_puts_it_back():
    page = Page()
    item_id = await _failed(page)

    [entry] = (await (await page.get()).get_json())["notes"]
    resp = await retry(page, item_id)

    assert (entry["status"], entry["failed_step"], entry["schedule"]) == ("failed", "prepare", None)
    assert resp.status_code == 200 and await resp.get_json() == {"status": "retried"}
    assert (await page.world.item("n1")).state is OwnerInboxState.RECEIVED


async def test_retry_answers_409_for_a_note_that_did_not_fail_403_for_another_users_and_404_for_an_unknown_one():
    page = Page()
    pending = await page.world.pending("call dad", "n1")
    claras = await _failed(page, "c1", user=OTHER)

    answers = [await retry(page, pending.item_id), await retry(page, claras), await retry(page, "i-unknown")]

    assert [(r.status_code, await r.get_json()) for r in answers] == [
        (409, {"error": "stale"}), (403, {"error": "other_user"}), (404, {"error": "not_found"})]
    assert (await page.world.item("c1", user=OTHER)).state is OwnerInboxState.FAILED


async def test_retry_is_refused_without_a_session_behind_a_locked_pin_and_answers_501_and_500():
    page = Page()
    item_id = await _failed(page)
    locked = Page(facts_pin=LockedPin())

    class Raising:
        async def retry(self, user_id, item_id):
            raise RuntimeError("store down with a secret detail")

    anonymous = await page.client.post(f"{LIST}/{item_id}/retry", headers={})
    behind_pin = await retry(locked, item_id)
    missing = await retry(Page(configured=False), item_id)
    failing = await retry(Page(cabinet=Raising()), item_id)

    assert anonymous.status_code == 401
    assert (behind_pin.status_code, (await behind_pin.get_json())["error"]) == (403, "facts_locked")
    assert (missing.status_code, await missing.get_json()) == (501, {"error": "Inbox not configured"})
    assert (failing.status_code, await failing.get_json()) == (500, {"error": "Internal server error"})
    assert (await page.world.item("n1")).state is OwnerInboxState.FAILED


async def test_the_list_is_refused_behind_a_locked_pin_and_answers_501_and_a_fixed_500():
    class Raising:
        async def notes(self, user_id):
            raise RuntimeError("store down with a secret detail")

    answers = [await Page(facts_pin=LockedPin()).get(), await Page(configured=False).get(),
               await Page(cabinet=Raising()).get()]

    assert [(r.status_code, await r.get_json()) for r in answers][1:] == [
        (501, {"error": "Inbox not configured"}), (500, {"error": "Internal server error"})]
    assert (answers[0].status_code, (await answers[0].get_json())["error"]) == (403, "facts_locked")


# ------------------------------------------------------------------------------------------------ the boxes' runs

async def test_the_list_gives_every_box_its_run_with_progress_and_its_last_result_as_json():
    page = Page()
    await page.handed("n1")                                    # a run at the world's clock: handed 1
    await page.world.pending("call dad", "n2")
    started = datetime.now(timezone.utc).replace(microsecond=0)
    await page.world.inbox.repo.take_run_lock(OWNER, VOICE, "r1", started, started + RUN_LOCK_FOR)
    await page.world.inbox.repo.run_progress(OWNER, VOICE, 3, 12)

    body = await (await page.get()).get_json()

    ran = page.world.now.isoformat()
    assert body["boxes"] == [
        {"box": VOICE, "run": {"state": "running", "requested_at": None, "started_at": started.isoformat(),
                               "done": 3, "total": 12},
         "last_result": {"finished_at": ran, "handed": 1, "not_read": 0, "left": 0}, "last_run_at": ran,
         "press_only": False},
        {"box": MEMORY, "run": {"state": "idle", "requested_at": None, "started_at": None, "done": None, "total": None},
         "last_result": None, "last_run_at": None, "press_only": False}]


async def test_process_now_shows_the_box_queued_in_the_next_list():
    page = Page()
    await page.world.pending("call dad", "n1")
    page.world.now = datetime.now(timezone.utc).replace(microsecond=0)

    resp = await page.process({"type": VOICE})
    [voice, _] = (await (await page.get()).get_json())["boxes"]

    assert resp.status_code == 200 and voice["run"]["state"] == "queued"
    assert voice["run"]["requested_at"] == page.world.now.isoformat()


# ------------------------------------------------------------------------------------------------ the card

async def test_an_entry_carries_its_card_and_read_note_as_json_and_a_keys_connection_never_leaves_the_server():
    at = datetime(2026, 12, 16, 8, 30, tzinfo=timezone.utc)
    card = InboxCard(title="Invoice FA-0137", text=("Invoice FA-0137", "249,00 EUR"),
                     files=(InboxCardFile("FA-0137.pdf", "pdf", 188416),), sender="bank-sync",
                     sender_kind=SenderKind.KEY, key_connection="c0ffee12")
    voice = InboxCard(title="call dad", text=("call dad",), duration_s=3.0, cut_short=True,
                      file="references/voice-notes/2026-12-16-0930.md")

    class Fixed:
        async def notes(self, user_id: str):
            return [CabinetInboxEntry("i1", "money_transaction", CabinetStatus.HANDED, at, at, at, card=card,
                                      read_note="encrypted"),
                    CabinetInboxEntry("i2", VOICE, CabinetStatus.NEW, at, at, at, card=voice),
                    CabinetInboxEntry("i3", VOICE, CabinetStatus.FAILED, at, at, at, failed_step="prepare")]

        async def boxes(self, user_id: str):
            return []

    notes = (await (await Page(cabinet=Fixed()).get()).get_json())["notes"]

    assert notes[0]["card"] == {
        "title": "Invoice FA-0137", "text": ["Invoice FA-0137", "249,00 EUR"],
        "files": [{"name": "FA-0137.pdf", "kind": "pdf", "size": 188416}], "sender": "bank-sync", "sender_kind": "key",
        "duration_s": None, "cut_short": False, "file": None, "lines": []}
    assert notes[0]["read_note"] == "encrypted" and "lines" not in notes[0] and "c0ffee12" not in str(notes)
    assert notes[1]["card"] == {"title": "call dad", "text": ["call dad"], "files": [], "sender": None,
                                "sender_kind": None, "duration_s": 3.0, "cut_short": True,
                                "file": "references/voice-notes/2026-12-16-0930.md", "lines": []}
    assert notes[1]["read_note"] is None and (notes[2]["card"], notes[2]["failed_step"]) == (None, "prepare")
