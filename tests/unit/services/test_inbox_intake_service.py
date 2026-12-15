"""InboxIntakeService's own refusals, beside the door's end-to-end tests (`tests/unit/composition/
test_inbox_intake_mcp_setup.py`): a box it has no spec for refuses every record, and a spec registered under another
box's id is refused at build.

Over the real `OwnerInboxService` and store of `test_inbox_intake_mcp_setup.World`. Alex Doe is `u1`.
"""
import pytest

from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_TYPE_ID
from src.domain.owner_inbox_intake import IntakeAnswer, IntakeConnection
from src.services.inbox_intake_service import InboxIntakeService
from tests.unit.composition.test_inbox_intake_mcp_setup import INVOICE, World

MONEY = MONEY_TRANSACTION_TYPE_ID


def _connection(box: str = MONEY) -> IntakeConnection:
    return IntakeConnection(user_id="u1", account_id="a1", grant_id="g1", client_id="cli", client_name="Bank feed",
                            box=box)


async def test_a_box_without_a_spec_refuses_every_record_and_stores_nothing():
    world = World()
    assert await world.intake.send(_connection("voice_note"), [INVOICE, INVOICE]) == [IntakeAnswer.REFUSED] * 2
    assert world.items() == []


def test_a_spec_registered_under_another_box_is_refused():
    world = World()
    with pytest.raises(ValueError):
        InboxIntakeService(inbox=world.inbox, specs={"parcel_notice": MONEY_TRANSACTION_INTAKE}, counter=world.counter,
                           media=world.media)
