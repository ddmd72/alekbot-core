"""The Cabinet Inbox's one status rule (VOICE_NOTES_RFC §9.8): an item's state maps to the status the tab shows; a
discarded or an expired item is listed nowhere."""
import pytest

from src.domain.owner_inbox import OwnerInboxState
from src.domain.owner_inbox_cabinet_view import LISTED_STATES, CabinetStatus, status_of


@pytest.mark.parametrize("state, status", [
    (OwnerInboxState.PENDING, CabinetStatus.NEW),
    (OwnerInboxState.RECEIVED, CabinetStatus.PROCESSING),
    (OwnerInboxState.DONE, CabinetStatus.HANDED),
    (OwnerInboxState.FAILED, CabinetStatus.FAILED),
    (OwnerInboxState.DISCARDED, None),
    (OwnerInboxState.EXPIRED, None),
])
def test_each_state_has_its_status_and_a_discarded_or_expired_item_none(state, status):
    assert status_of(state) is status
    assert (state in LISTED_STATES) is (status is not None)


def test_every_state_is_classified():
    assert {s for s in OwnerInboxState if status_of(s) is None} == {OwnerInboxState.DISCARDED, OwnerInboxState.EXPIRED}
