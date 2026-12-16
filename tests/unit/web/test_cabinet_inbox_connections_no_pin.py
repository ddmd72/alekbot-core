"""The inbox connections in Settings → Inbox (owner, 2026-12-17): listing and revoking are settings and answer under a
set and locked facts PIN, while minting a key keeps the PIN (a session taken without it must not make a lasting
credential) and stores nothing. Over the connections test's `KeyPage` (the real key service and store, the real
authorization service); the labels are neutral technical words."""
from tests.unit.web.test_cabinet_inbox_connections import MONEY, KeyPage, LockedPin


async def test_with_the_pin_locked_the_list_and_a_revoke_answer_by_their_own_logic():
    page = KeyPage(facts_pin=LockedPin())
    await page.world.grant(box=MONEY)
    minted = await page.world.keys.mint("u1", "a1", MONEY, "bank-sync")

    listed = await page.list()
    body = await listed.get_json()
    assert listed.status_code == 200
    assert [c["kind"] for c in body["connections"]] == ["oauth", "key"]
    assert body["key_boxes"] == [{"box": MONEY, "box_name": "Money transactions"}]

    assert (await page.revoke("no-such-grant")).status_code == 404
    revoked = await page.revoke(minted.record.connection_id)
    assert revoked.status_code == 200 and await revoked.get_json() == {"revoked": True}
    assert page.world.stored_keys() == {}


async def test_with_the_pin_locked_a_mint_answers_facts_locked_and_stores_nothing():
    page = KeyPage(facts_pin=LockedPin())

    resp = await page.mint({"box": MONEY, "label": "sms-forward"})

    assert resp.status_code == 403 and await resp.get_json() == {"error": "facts_locked"}
    assert page.world.stored_keys() == {}


async def test_the_list_and_revoke_still_refuse_an_anonymous_caller():
    page = KeyPage(facts_pin=LockedPin())
    minted = await page.world.keys.mint("u1", "a1", MONEY, "bank-sync")

    assert (await page.client.get("/api/user/inbox/connections")).status_code == 401
    resp = await page.client.delete(f"/api/user/inbox/connections/{minted.record.connection_id}")
    assert resp.status_code == 401
    assert len(page.world.stored_keys()) == 1
