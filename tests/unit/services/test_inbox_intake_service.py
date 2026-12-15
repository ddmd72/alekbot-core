"""InboxIntakeService beside the door's end-to-end tests (`tests/unit/composition/test_inbox_intake_mcp_setup.py`): a box
it has no spec for refuses every envelope, a spec registered under another box's id is refused at build, every
envelope accepted is an item of its own at the receipt time, the attachments reach the bucket before the item and the
item keeps their refs, a failed write leaves nothing behind, a `receive` that raises keeps the files, and an
unexpected failure is the `error` answer logged by type only.

Over the real `OwnerInboxService` and store of `test_inbox_intake_mcp_setup.World` and its in-memory media store. Alex
Doe is `u1`; the envelopes carry the hardware shop's invoice `FA-0137` (Ferretería El Tornillo Feliz, 249,00 EUR).
"""
import base64
import logging

import pytest

from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_TYPE_ID
from src.domain.owner_inbox import item_id_for
from src.domain.owner_inbox_intake import IntakeAnswer, IntakeConnection, RefusalReason, Verdict
from src.services import inbox_intake_service
from src.services.inbox_intake_service import InboxIntakeService
from tests.unit.composition.test_inbox_intake_mcp_setup import INVOICE, NOW, SHOP, World
from tests.unit.domain.test_prohibited_content import VISA

MONEY = MONEY_TRANSACTION_TYPE_ID


def _connection(box: str = MONEY) -> IntakeConnection:
    return IntakeConnection(user_id="u1", account_id="a1", grant_id="g1", client_id="cli", client_name="Bank feed",
                            box=box)


async def test_a_box_without_a_spec_refuses_every_envelope_and_stores_nothing():
    # reviewer edit, mailbox: every refusal carries its reason; a box that takes no intake is the connection's
    world = World()
    assert await world.intake.send(_connection("voice_note"), [INVOICE, INVOICE]) == [
        Verdict.refused(RefusalReason.CONNECTION)] * 2
    assert world.items() == []


def test_a_spec_registered_under_another_box_is_refused():
    world = World()
    with pytest.raises(ValueError):
        InboxIntakeService(inbox=world.inbox, specs={"parcel_notice": MONEY_TRANSACTION_INTAKE}, counter=world.counter,
                           media=world.media)


PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"
CSV = b"date;shop;amount\n2026-09-15;Ferreteria El Tornillo Feliz;249,00\n"
ACCEPTED = Verdict(IntakeAnswer.ACCEPTED)
ERROR = Verdict(IntakeAnswer.ERROR)


def _files(*named: tuple) -> dict:
    return {"text": INVOICE["text"],
            "attachments": [{"name": name, "data": base64.b64encode(data).decode()} for name, data in named]}


async def test_the_same_envelope_twice_is_two_items_each_at_the_receipt_time():
    world = World()
    assert await world.intake.send(_connection(), [INVOICE, INVOICE]) == [ACCEPTED] * 2
    items = world.items()
    assert len(items) == 2 and items[0]["source_id"] != items[1]["source_id"]
    assert [i["occurred_at"] for i in items] == [NOW, NOW]
    assert items[0]["payload"] == {"text": INVOICE["text"], "attachments": [], "client_id": "cli",
                                   "client_name": "Bank feed"}


async def test_attachments_reach_the_bucket_before_the_item_and_the_item_keeps_their_refs_only():
    world = World()
    seen_at_receive: list = []
    receive = world.inbox.receive

    async def watching(*args, **kwargs):
        seen_at_receive.append(set(world.media.objects))
        return await receive(*args, **kwargs)

    world.inbox.receive = watching          # type: ignore[method-assign]
    assert await world.intake.send(_connection(), [_files(("FA-0137.pdf", PDF), ("FA-0137.csv", CSV))]) == [ACCEPTED]
    [item] = world.items()
    refs = item["payload"]["attachments"]
    assert [(r["name"], r["kind"], r["size"]) for r in refs] == [("FA-0137.pdf", "pdf", len(PDF)),
                                                              ("FA-0137.csv", "text", len(CSV))]
    item_id = item_id_for("u1", MONEY, item["source_id"])
    assert all(r["path"].startswith(f"owner-inbox/u1/{MONEY}/{item_id}/") for r in refs)
    assert seen_at_receive == [{r["path"] for r in refs}]
    assert {key: blob[0] for key, blob in world.media.objects.items()} == {refs[0]["path"]: PDF, refs[1]["path"]: CSV}
    assert world.media.objects[refs[0]["path"]][1] == "application/pdf"


async def test_a_failed_write_deletes_what_the_envelope_wrote_and_stores_no_item(caplog):
    world = World()
    store = world.media.store

    async def second_fails(data, key, content_type):
        if world.media.objects:
            raise ConnectionError(f"bucket down while writing {SHOP}")
        return await store(data, key, content_type)

    world.media.store = second_fails        # type: ignore[method-assign]
    caplog.set_level(logging.INFO)
    assert await world.intake.send(_connection(), [_files(("a.pdf", PDF), ("b.csv", CSV))]) == [ERROR]
    assert world.media.objects == {} and world.items() == []
    assert "not stored: ConnectionError" in caplog.text and SHOP not in caplog.text


async def test_a_receive_that_raises_keeps_the_files_it_may_already_name(monkeypatch):
    world = World()

    async def boom(*args, **kwargs):
        raise RuntimeError("the prepare step was not enqueued")

    monkeypatch.setattr(world.inbox, "receive", boom)
    assert await world.intake.send(_connection(), [_files(("a.pdf", PDF))]) == [ERROR]
    assert len(world.media.objects) == 1


async def test_an_item_id_already_taken_is_an_error_that_deletes_nothing():
    world = World()
    intake = InboxIntakeService(inbox=world.inbox, specs={MONEY: MONEY_TRANSACTION_INTAKE}, counter=world.counter,
                                media=world.media, new_id=lambda: "same-id")
    assert await intake.send(_connection(), [_files(("a.pdf", PDF))]) == [ACCEPTED]
    first = set(world.media.objects)
    assert await intake.send(_connection(), [_files(("a.pdf", PDF), ("b.csv", CSV))]) == [ERROR]
    assert first <= set(world.media.objects) and len(world.items()) == 1


@pytest.mark.parametrize("envelope,reason", [
    ({}, RefusalReason.EMPTY),
    # reviewer edit, masking (owner 2026-12-15): a full number is masked, never refused (covered by
    # test_a_full_number_is_masked_stored_and_answered_as_masked_and_the_log_names_only_the_code); the refused
    # envelope below carries one, so its log line is still shown to quote no number
    ({"text": f"card {VISA}",
      "attachments": [{"name": "FA-0137.pdf", "data": base64.b64encode(b"GIF89a\x01\x00\x01\x00\x00").decode()}]},
     RefusalReason.KIND_NOT_ACCEPTED),
])
async def test_a_refusal_names_its_reason_and_writes_nothing(envelope, reason, caplog):
    world = World()
    caplog.set_level(logging.INFO)
    assert await world.intake.send(_connection(), [envelope]) == [Verdict.refused(reason)]
    assert world.items() == [] and world.media.objects == {}
    assert f"({reason.value})" in caplog.text and VISA not in caplog.text


async def test_an_unexpected_failure_reading_an_envelope_is_the_error_logged_by_type_only(monkeypatch, caplog):
    def broken(raw, accepted):
        raise KeyError(f"{SHOP} FA-0137")

    monkeypatch.setattr(inbox_intake_service, "read_envelope", broken)
    world = World()
    caplog.set_level(logging.INFO)
    assert await world.intake.send(_connection(), [INVOICE]) == [ERROR]
    assert "reading an envelope failed: KeyError" in caplog.text and SHOP not in caplog.text
    assert world.items() == []


# ------------------------------------------------------------------------------------------------ masking (owner, 2026-12-15)


async def test_a_full_number_is_masked_stored_and_answered_as_masked_and_the_log_names_only_the_code(caplog):
    from tests.unit.domain.test_prohibited_content import IBAN, _masked_like
    world = World()
    caplog.set_level(logging.INFO)
    csv = f"2026-09-15;{SHOP};{IBAN};249,00\n".encode("utf-8")
    envelope = {"text": f"{INVOICE['text']} card {VISA}",
                "attachments": [{"name": "statement.csv", "data": base64.b64encode(csv).decode()}]}

    assert await world.intake.send(_connection(), [envelope, INVOICE]) == [
        Verdict(IntakeAnswer.ACCEPTED_MASKED), ACCEPTED]

    masked_item = next(i for i in world.items() if i["payload"]["attachments"])
    assert masked_item["payload"]["text"] == f"{INVOICE['text']} card {_masked_like(VISA)}"
    [ref] = masked_item["payload"]["attachments"]
    stored = world.media.objects[ref["path"]][0]
    assert stored == f"2026-09-15;{SHOP};{_masked_like(IBAN)};249,00\n".encode("utf-8")
    assert ref["size"] == len(stored)
    import hashlib
    assert ref["sha256"] == hashlib.sha256(stored).hexdigest() and ref["path"].split("/")[-1].startswith(
        f"1-{ref['sha256'][:16]}")
    assert "accepted=1 accepted_masked=1" in caplog.text
    assert VISA not in caplog.text and IBAN not in caplog.text and VISA[-4:] not in caplog.text
