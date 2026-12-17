"""The Cabinet Inbox's one status rule (VOICE_NOTES_RFC §9.8): an item's state maps to the status the tab shows; a
discarded or an expired item is listed nowhere; and a box's run as the tab shows it (`box_run`), derived from the stored
schedule state."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.owner_inbox import RUN_LOCK_FOR, InboxRunSummary, InboxScheduleState, OwnerInboxState
from src.domain.owner_inbox_cabinet_view import TITLE_MAX, card_title
from src.domain.owner_inbox_cabinet_view import (
    LISTED_STATES,
    QUEUED_FOR,
    BoxRun,
    BoxRunState,
    CabinetStatus,
    box_run,
    status_of,
)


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


# ------------------------------------------------------------------------------------------------ a box's run

NOW = datetime(2026, 12, 16, 9, 5, tzinfo=timezone.utc)
STARTED = NOW - timedelta(minutes=4)                       # a run that took its lock 4 minutes ago
HELD = STARTED + RUN_LOCK_FOR


def _schedule(**fields) -> InboxScheduleState:
    return InboxScheduleState(user_id="usr-1", account_id="acc-1", type_id="money_transaction",
                              created_at=NOW - timedelta(days=30), **fields)


def _result(at: datetime) -> InboxRunSummary:
    return InboxRunSummary(finished_at=at, handed=20, not_read=1, left=0)


@pytest.mark.parametrize("schedule, expected", [
    (None, BoxRun(BoxRunState.IDLE)),
    (_schedule(), BoxRun(BoxRunState.IDLE)),
    (_schedule(requested_at=NOW - timedelta(seconds=30)),
     BoxRun(BoxRunState.QUEUED, requested_at=NOW - timedelta(seconds=30))),
    (_schedule(requested_at=NOW - QUEUED_FOR), BoxRun(BoxRunState.IDLE)),               # a task that never started
    (_schedule(run_id="r1", lock_until=HELD, run_done=12, run_total=45),
     BoxRun(BoxRunState.RUNNING, started_at=STARTED, done=12, total=45)),
    (_schedule(run_id="r1", lock_until=HELD, requested_at=NOW - timedelta(seconds=5)),   # pressed again while it runs
     BoxRun(BoxRunState.RUNNING, started_at=STARTED)),
    (_schedule(run_id="r1", lock_until=NOW, run_done=0, run_total=3),                    # its last instant still holds
     BoxRun(BoxRunState.RUNNING, started_at=NOW - RUN_LOCK_FOR, done=0, total=3)),
    (_schedule(run_id="r1", lock_until=NOW - timedelta(seconds=1), run_done=7, run_total=45),
     BoxRun(BoxRunState.INTERRUPTED, started_at=NOW - timedelta(seconds=1) - RUN_LOCK_FOR, done=7, total=45)),
    (_schedule(run_id="r1", lock_until=NOW - timedelta(minutes=1),
               last_result=_result(NOW - timedelta(days=1))),                            # an older result: still cut off
     BoxRun(BoxRunState.INTERRUPTED, started_at=NOW - timedelta(minutes=1) - RUN_LOCK_FOR)),
    (_schedule(run_id="r1", lock_until=NOW - timedelta(minutes=1),
               last_result=_result(NOW - timedelta(minutes=2))),                         # it ended after its start
     BoxRun(BoxRunState.IDLE)),
    (_schedule(run_id="r1", lock_until=NOW - timedelta(minutes=1), requested_at=NOW - timedelta(minutes=1)),
     BoxRun(BoxRunState.QUEUED, requested_at=NOW - timedelta(minutes=1))),              # asked again after it died
    (_schedule(last_run_at=NOW - timedelta(hours=3), last_result=_result(NOW - timedelta(hours=3))),
     BoxRun(BoxRunState.IDLE)),
])
def test_a_boxs_run_is_derived_from_its_lock_its_request_and_its_last_result(schedule, expected):
    assert box_run(schedule, NOW) == expected


@pytest.mark.parametrize("line, title", [
    ("Invoice FA-0137, Ferretería El Tornillo Feliz", "Invoice FA-0137, Ferretería El Tornillo Feliz"),
    ("  Café   Andorinha,  receipt No. 0412  ", "Café Andorinha, receipt No. 0412"),
    ("Lock cylinder and two key copies for the front door, total 249,00 EUR IVA incluido, paid by card",
     "Lock cylinder and two key copies for the front door, total 249,00 EUR IVA…"),
    ("x" * 100, "x" * TITLE_MAX + "…"),
])
def test_a_card_title_is_the_first_line_whole_or_cut_at_a_word_with_an_ellipsis(line, title):
    assert card_title(line) == title and len(card_title(line)) <= TITLE_MAX + 1
