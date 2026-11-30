"""The connector's `/` lines (DRIVE_MCP_CONNECTOR_RFC §7.4, E10b; slice 3 DELTA 2): each visible drive shows its
connector access, never its write folder, scope or a writable / read-only part; the owner's note ends the line."""
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.drive_connection import DriveConnection
from src.domain.drive_connection_state import ConnectionState
from src.domain.drive_connector_access import ConnectorAccess
from src.domain.drive_connector_listing import (
    CONNECTOR_STAND_IN_HEADING, CONNECTOR_TOPS_HEAD, PRIMARY_STAND_IN_LABEL, STAND_IN_LABEL, connector_mount_row, render_connector_mount_listing,
)
from src.domain.drive_mount import Mount
from src.domain.drive_mounts import MOUNT_LISTING_HEADING
from src.domain.drive_search_line import SearchLine

T0 = datetime(2026, 11, 3, tzinfo=timezone.utc)
DRIVE = DriveConnection(connection_id="conn-1", user_id="usr-alex", account_id="acc-alex", credential_id="cred-1",
                        kind="fake_a", drive_identity="fake_a:alex", ref_tag="a1", created_at=T0,
                        write_folder_id="f-rd", scope_folder_ids=("f-rd",))


def line(connection, *, primary=True, note="", paths=(), more=0) -> str:
    row = connector_mount_row(Mount(connection=connection, primary=primary), None, note=note, folder_paths=paths,
                              more=more)
    return render_connector_mount_listing([row]).split("\n")[1]


def test_whole_access_reads_everything_the_bot_sees():
    assert line(replace(DRIVE, connector_access=ConnectorAccess.whole_drive())) == (
        "- Drive: primary; connected; connector reads everything the bot sees on it; searched by default")


def test_folders_print_their_canonical_paths_and_the_rest_as_a_count():
    text = line(replace(DRIVE, connector_access=ConnectorAccess.folders(("f-rd", "f-oak", "f-x"))), primary=False,
                paths=("R&D", "12 Oak Street"), more=1)
    assert text == "- Drive: connected; connector reads only Drive/R&D, Drive/12 Oak Street +1 more; searched by default"
    assert "writable" not in text and "read-only" not in text and "indexes only" not in text


def test_folders_whose_paths_could_not_be_read_say_so():
    text = line(replace(DRIVE, connector_access=ConnectorAccess.folders(("f-rd",))))
    assert "connector reads chosen folders (their paths could not be read)" in text


def test_the_owner_note_ends_the_line_and_a_reconnect_shows():
    flagged = replace(DRIVE, connector_access=ConnectorAccess.whole_drive(), state=ConnectionState.NEEDS_RECONNECT,
                      searched_by_default=False)
    text = line(flagged, note='Alex Doe\'s "work" drive')
    assert text.endswith("; searched only when named; owner's note: \"Alex Doe's 'work' drive\"")
    assert "reconnect needed" in text


def test_the_listing_heading_and_the_tops_head():
    rows = [connector_mount_row(Mount(connection=replace(DRIVE, connector_access=ConnectorAccess.whole_drive()),
                                      primary=True), None, note="", folder_paths=(), more=0)]
    assert render_connector_mount_listing(rows).split("\n")[0] == MOUNT_LISTING_HEADING
    assert CONNECTOR_TOPS_HEAD.format(drive="Drive") == "Folders shared with this connector on Drive:"


def test_a_search_line_prints_after_the_drive_line():
    row = connector_mount_row(Mount(connection=replace(DRIVE, connector_access=ConnectorAccess.whole_drive()),
                                    primary=False), SearchLine.ON, note="", folder_paths=(), more=0)
    assert render_connector_mount_listing([row]).split("\n")[1] == (
        "- Drive: connected; search on; connector reads everything the bot sees on it; searched by default")


def test_a_real_primary_prints_as_primary():
    text = line(replace(DRIVE, connector_access=ConnectorAccess.whole_drive()))
    assert text.startswith("- Drive: primary; connected;")
    assert "not shared" not in text


def test_a_stand_in_primary_is_the_default_for_unprefixed_paths_not_the_users_primary():
    mount = Mount(connection=replace(DRIVE, connector_access=ConnectorAccess.whole_drive()), primary=True,
                  primary_stand_in=True, primary_hidden=True)
    text = render_connector_mount_listing([connector_mount_row(mount, None, note="", folder_paths=(), more=0)]
                                          ).split("\n")[1]
    assert text.startswith(f"- Drive: {PRIMARY_STAND_IN_LABEL}; connected;")
    assert "; primary;" not in text and not text.startswith("- Drive: primary")
    assert "without a drive name" in text and "primary drive is not shared" in text


def test_the_heading_follows_the_primary_case_and_never_contradicts_the_row():
    whole = replace(DRIVE, connector_access=ConnectorAccess.whole_drive())
    real = render_connector_mount_listing([connector_mount_row(Mount(connection=whole, primary=True), None, note="",
                                                               folder_paths=(), more=0)]).split("\n")
    assert real[0] == MOUNT_LISTING_HEADING and real[1].startswith("- Drive: primary;")
    stand = render_connector_mount_listing([connector_mount_row(
        Mount(connection=whole, primary=True, primary_stand_in=True, primary_hidden=True), None, note="", folder_paths=(), more=0)]
    ).split("\n")
    assert stand[0] == CONNECTOR_STAND_IN_HEADING
    assert "primary" not in stand[0] and "marked default" in stand[0]
    assert stand[1].startswith(f"- Drive: {PRIMARY_STAND_IN_LABEL};") and stand[1].split(";")[0].count("default") == 1


def test_a_stand_in_without_a_hidden_primary_claims_nothing_about_a_primary():
    whole = replace(DRIVE, connector_access=ConnectorAccess.whole_drive())
    mount = Mount(connection=whole, primary=True, primary_stand_in=True)
    head, row = render_connector_mount_listing(
        [connector_mount_row(mount, None, note="", folder_paths=(), more=0)]).split("\n")
    assert head == CONNECTOR_STAND_IN_HEADING
    assert row.startswith(f"- Drive: {STAND_IN_LABEL}; connected;") and "primary" not in row
