"""The 24-hour deletion window (decisions/disconnect_purge_24h.md): the pure rule, the drive connection's window, the
tick gate and the search gate that read it."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.data_purge_window import (
    PURGE_WINDOW, PurgeCause, PurgeWindow, alert_due, hours_left, notice_due, open_window, pending_alert, purge_due,
)
from src.domain.drive_connection import DriveConnection
from src.domain.drive_connection_state import ConnectionState
from src.domain.drive_index import DriveSyncState
from src.domain.drive_index_planner import AccessAction, access_action
from src.domain.drive_search import STATUS_DISCONNECTED, search_gate

T0 = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
ACTIVE, NEEDS, GONE = ConnectionState.ACTIVE, ConnectionState.NEEDS_RECONNECT, ConnectionState.DISCONNECTED


def conn(**changes) -> DriveConnection:
    base = DriveConnection(connection_id="conn-1", user_id="usr-1", account_id="acc-1", credential_id="cred-1",
                           kind="google_drive", drive_identity="google_drive:account:p1", ref_tag="a1",
                           mount_name="Work", indexing_enabled=True, created_at=T0)
    return replace(base, **changes)


def state(**changes) -> DriveSyncState:
    return replace(DriveSyncState(user_id="usr-1", connection_id="conn-1", created_at=T0), **changes)


class TestRule:
    def test_a_window_is_set_once(self):
        first = open_window(None, PurgeCause.DISCONNECTED, T0)
        assert first.deletes_at == T0 + PURGE_WINDOW == T0 + timedelta(hours=24)
        assert open_window(first, PurgeCause.ACCESS_LOST, T0 + timedelta(hours=5)) is first

    def test_a_naive_stored_instant_reads_as_utc(self):
        window = PurgeWindow(deletes_at=datetime(2026, 12, 2, 14, 0), cause=PurgeCause.ACCESS_LOST)
        assert hours_left(window, T0) == 24 and not purge_due(window, T0)

    @pytest.mark.parametrize("elapsed,left,due", [(timedelta(0), 24, False), (timedelta(hours=6, minutes=1), 18, False),
                                                  (timedelta(hours=23, minutes=59), 1, False),
                                                  (timedelta(hours=24), 0, True), (timedelta(days=3), 0, True)])
    def test_hours_left_round_up_and_the_end_is_due(self, elapsed, left, due):
        window = open_window(None, PurgeCause.DISCONNECTED, T0)
        assert (hours_left(window, T0 + elapsed), purge_due(window, T0 + elapsed)) == (left, due)

    def test_the_alert_is_hourly_and_stops_once_due(self):
        window = open_window(None, PurgeCause.DISCONNECTED, T0)
        assert alert_due(window, T0)
        sent = window.alerted(T0)
        assert not alert_due(sent, T0 + timedelta(minutes=40))
        assert alert_due(sent, T0 + timedelta(minutes=57))          # an hourly sweep a little early still alerts
        assert not alert_due(sent, T0 + timedelta(hours=24))

    def test_only_a_cabinet_disconnect_owes_the_chat_notice(self):
        assert notice_due(open_window(None, PurgeCause.DISCONNECTED, T0))
        assert not notice_due(open_window(None, PurgeCause.ACCESS_LOST, T0))
        assert not notice_due(replace(open_window(None, PurgeCause.DISCONNECTED, T0), notified=True))

    def test_the_pending_alert_names_no_content(self):
        window = open_window(None, PurgeCause.ACCESS_LOST, T0)
        assert pending_alert("Alex", "usr-1", "Gmail index (alex@example.com)", window, T0 + timedelta(hours=7)) == (
            "⏳ Data deletion pending — Alex (usr-1): Gmail index (alex@example.com) will be deleted in 17 h "
            "(at 2026-12-02 14:00 UTC). Cause: access revoked or expired.")


class TestConnectionWindow:
    @pytest.mark.parametrize("to,cause", [(GONE, PurgeCause.DISCONNECTED), (NEEDS, PurgeCause.ACCESS_LOST)])
    def test_leaving_active_opens_the_window(self, to, cause):
        moved = conn().with_state(to, T0)
        assert moved.purge == PurgeWindow(deletes_at=T0 + PURGE_WINDOW, cause=cause) and moved.pending_purge

    def test_a_disconnect_after_a_lost_grant_keeps_the_first_window(self):
        lost = conn().with_state(NEEDS, T0)
        gone = lost.with_state(GONE, T0 + timedelta(hours=5))
        assert gone.purge == lost.purge and gone.disconnected_at == T0 + timedelta(hours=5)

    def test_back_to_active_closes_it(self):
        assert conn().with_state(NEEDS, T0).with_state(ACTIVE, T0 + timedelta(hours=2)).purge is None

    def test_a_disconnected_connection_reopens_only_inside_its_window_and_before_its_purge(self):
        gone = conn().with_state(GONE, T0)
        reopened = gone.with_state(ACTIVE, T0 + timedelta(hours=23))
        assert (reopened.state, reopened.disconnected_at, reopened.purge) == (ACTIVE, None, None)
        assert not gone.can_move(ACTIVE, T0 + timedelta(hours=24))
        assert not replace(gone, purged_at=T0 + timedelta(hours=1)).can_move(ACTIVE, T0 + timedelta(hours=2))
        assert not replace(gone, purge=None).can_move(ACTIVE, T0)        # a disconnect from before the windows
        with pytest.raises(ValueError):
            gone.with_state(ACTIVE, T0 + timedelta(hours=25))


class TestTickGate:
    def test_a_disconnected_drive_waits_inside_its_window(self):
        gone = conn().with_state(GONE, T0)
        assert access_action(state(), gone, T0 + timedelta(hours=23)) is AccessAction.AWAIT_PURGE
        assert access_action(state(), gone, T0 + timedelta(hours=24)) is AccessAction.PURGE_DISCONNECTED
        assert access_action(None, gone, T0 + timedelta(hours=24)) is AccessAction.NOOP_DISABLED

    def test_a_lost_grant_is_recorded_inside_its_window_and_purged_after_it_even_mid_purge(self):
        lost = conn().with_state(NEEDS, T0)
        assert access_action(state(), lost, T0 + timedelta(hours=23)) is AccessAction.RECORD_LOSS
        assert access_action(state(purging=True), lost, T0 + timedelta(hours=24)) is AccessAction.PURGE_EXPIRED

    def test_a_grant_lost_before_the_windows_keeps_the_30_day_grace(self):
        lost = conn(state=NEEDS)
        assert access_action(state(access_lost_at=T0), lost, T0 + timedelta(days=29)) is AccessAction.RECORD_LOSS
        assert access_action(state(access_lost_at=T0), lost, T0 + timedelta(days=30)) is AccessAction.PURGE_EXPIRED

    def test_a_disconnect_from_before_the_windows_purges_at_once_as_before(self):
        assert access_action(state(), conn(state=GONE, disconnected_at=T0), T0) is AccessAction.PURGE_DISCONNECTED

    def test_a_reconnect_inside_the_window_resumes_even_past_the_old_grace(self):
        lost = conn(state=NEEDS).with_window(T0)                      # the legacy backfill, 40 days after the loss
        back = lost.with_state(ACTIVE, T0 + timedelta(hours=2))
        assert back.purge is None and back.kept_at == T0 + timedelta(hours=2)
        old = state(access_lost_at=T0 - timedelta(days=40))
        assert access_action(old, back, T0 + timedelta(hours=3)) is AccessAction.RESUME_AFTER_REGAIN

    def test_a_reconnect_after_the_window_still_purges(self):
        lost = conn().with_state(NEEDS, T0)
        late = lost.with_state(ACTIVE, T0 + timedelta(hours=25))
        assert late.purge == lost.purge and late.kept_at is None
        assert access_action(state(access_lost_at=T0), late, T0 + timedelta(hours=26)) is AccessAction.PURGE_EXPIRED


class TestSearchGate:
    @pytest.mark.parametrize("to,reconnect", [(GONE, False), (NEEDS, True)])
    def test_a_drive_inside_its_window_is_never_searched(self, to, reconnect):
        gate = search_gate(True, state(root_item_id="root"), conn().with_state(to, T0), T0 + timedelta(hours=1))
        assert (gate.status, gate.reconnect_needed) == (STATUS_DISCONNECTED, reconnect)
