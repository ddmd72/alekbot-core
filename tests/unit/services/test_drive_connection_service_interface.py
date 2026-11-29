"""DriveConnectionService's frozen interface (MULTI_DRIVE_RFC §4.4, §9; slice 1b C1b-3): the members and parameters the
parts call, and the domain types `resolve_ref` answers with. The behaviour is P1b-1's, tested with its implementation."""
import inspect
from datetime import datetime, timezone

import pytest

from src.domain.drive_connection import DriveConnection
from src.domain.drive_ref_refusal import (
    DriveRefRefusal, disconnected_ref_line, stale_ref_line,
)
from src.domain.drive_resolved_ref import ResolvedDriveRef
from src.services.drive_connection_service import DriveConnectionService
from tests.support.drive_connection_repo import FakeDriveConnectionRepository

SIGNATURES = {
    "activate": ["credential", "drive_identity", "transcribe_enabled"],   # the drive consent's choice (consent unit)
    "get": ["user_id", "connection_id"],
    "list_for_user": ["user_id", "include_disconnected"],
    "handle_for": ["user_id", "connection_id"],
    "primary": ["user_id"],
    "primary_handle": ["user_id"],
    "set_primary": ["user_id", "connection_id"],
    "status": ["user_id"],
    "resolve_ref": ["user_id", "text"],
    "set_indexing": ["user_id", "connection_id", "enabled"],
    "set_transcribe": ["user_id", "connection_id", "enabled"],
    "flag_reconnect": ["handle"],
    "disconnect": ["user_id", "connection_id", "heir_id"],   # 2b: the primary passes to the heir (I2, E73)
    "reconnect_needed": ["user_id"],
    "mounts": ["user_id"],
    "connection_of_tag": ["user_id", "tag"],
    "mount_name_of_tag": ["user_id", "tag"],   # the owner-notes source of the deleted-files search reads it (§9 tags)
    # slice 2b, the Cabinet's settings (RFC §11.3, §11.4, §11.8, §11.9; design §1.6; E85 adds the folder ancestries)
    "default_name": ["user_id"],
    "rename": ["user_id", "connection_id", "name", "primary_top_folders"],
    "set_searched_by_default": ["user_id", "connection_id", "enabled"],
    "set_scope": ["user_id", "connection_id", "folder_ids", "whole_drive", "capabilities", "write_folder_ancestry",
                  "folder_ancestries", "connector_ancestries"],   # drive MCP slice 3: the strand check (§7.6)
    "set_write_folder": ["user_id", "connection_id", "folder_id", "capabilities", "ancestry"],
    # drive MCP connector slice 3 (DRIVE_MCP_CONNECTOR_RFC §7.1, §7.6): what the connector reads on this drive
    "set_connector_access": ["user_id", "connection_id", "access", "capabilities", "root_item_id", "folder_ancestries"],
    # the 24-hour deletion window (decisions/disconnect_purge_24h.md): the sweep's reads and the window's marks
    "pending_purges": [],
    "mark_purge": ["user_id", "connection_id", "alerted_at", "notified", "purged_at", "close", "open_at"],
}


@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_async_members_with_pinned_parameters(name):
    method = getattr(DriveConnectionService, name)
    assert inspect.iscoroutinefunction(method)
    assert list(inspect.signature(method).parameters)[1:] == SIGNATURES[name]


def test_the_public_members_are_exactly_the_frozen_set():
    public = {n for n, v in vars(DriveConnectionService).items() if not n.startswith("_") and callable(v)}
    assert public == set(SIGNATURES)


def test_it_builds_over_the_port():
    service = DriveConnectionService(FakeDriveConnectionRepository(), credentials=None)   # type: ignore[arg-type]
    assert isinstance(service, DriveConnectionService)


class TestRefAnswers:
    def test_the_two_lines(self):
        assert stale_ref_line("drive:01ABC") == (
            "Ref drive:01ABC is from before the drives were reorganised; search for the file again.")
        assert disconnected_ref_line("drive:a1:item-1") == (
            "Ref drive:a1:item-1 belongs to a drive that is no longer connected.")
        assert DriveRefRefusal(line="x").line == "x"

    def test_a_resolved_ref_carries_the_connection_handle(self):
        conn = DriveConnection(connection_id="conn-1", user_id="usr-1", account_id="acc-1", credential_id="cred-1",
                               kind="fake_a", drive_identity="fake_a:drive-1", ref_tag="a1",
                               created_at=datetime(2026, 10, 30, tzinfo=timezone.utc))
        resolved = ResolvedDriveRef(connection=conn, item_id="item-1")
        assert resolved.handle == conn.handle
        with pytest.raises(ValueError):
            ResolvedDriveRef(connection=conn, item_id="")
