"""scripts/gdpr/open_legacy_purge_windows.py over the evaluating Firestore fake: the dry run lists, by ids and counts
only, what was disconnected or lost before the deletion windows and writes nothing; `--apply` opens each window once,
and a second survey finds nothing left (decisions/disconnect_purge_24h.md)."""
from datetime import datetime, timedelta, timezone

from scripts.gdpr.open_legacy_purge_windows import run, survey
from src.adapters.firestore_drive_connection_repo import FirestoreDriveConnectionRepository
from src.adapters.firestore_drive_index_repo import FirestoreDriveIndexRepository
from src.adapters.firestore_indexed_email_repo import FirestoreIndexedEmailRepository
from src.config.environment import EnvironmentConfig
from src.domain.data_purge_window import PurgeCause
from src.domain.drive_connection import DriveConnection
from src.domain.drive_connection_state import ConnectionState
from src.domain.drive_transcript import RETAINED_DISCONNECT, StoredTranscript
from src.domain.email import IndexingState
from tests.support.firestore_eval import EvalDb

NOW = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
OLD = NOW - timedelta(days=40)


async def world():
    db, env = EvalDb(), EnvironmentConfig()
    email = FirestoreIndexedEmailRepository(db, env)
    conns = FirestoreDriveConnectionRepository(db, env.drive_connections_collection, env.drive_user_settings_collection)
    index = FirestoreDriveIndexRepository(db, env)
    for user in ("usr-1", "usr-2", "usr-3", "usr-4"):
        await email.update_indexing_state(IndexingState(user_id=user, provider="gmail"))
    await email.set_reconnect_flags("usr-1", "gmail", disconnected_by_user_at=OLD)            # disconnected, no credential
    creds = db.collection(env.credentials_collection)
    await creds.document("usr-2:c2").set({"user_id": "usr-2", "kind": "gmail", "needs_reconnect": True,
                                          "account": {"realm": "google", "subject": "sub-2"}})  # revoked before windows
    await creds.document("usr-3:c3").set({"user_id": "usr-3", "kind": "gmail", "needs_reconnect": False,
                                          "account": {"realm": "google", "subject": "sub-3"}})  # healthy: no window
    await email.open_purge_window("usr-4", "gmail", PurgeCause.DISCONNECTED, NOW, mailbox="", account="")  # has one

    def conn(cid, user="usr-1"):
        return DriveConnection(connection_id=cid, user_id=user, account_id="acc-1", credential_id=f"cred-{cid}",
                               kind="google_drive", drive_identity=f"google_drive:account:{cid}", ref_tag="a1",
                               mount_name="Work", created_at=OLD)
    for cid in ("gone", "lost", "live", "done"):
        await conns.create(conn(cid))
    await conns.transition("usr-1", "gone", ConnectionState.DISCONNECTED, OLD)
    await conns.update_purge("usr-1", "gone", close=True)          # a disconnect from before the windows: no window
    await conns.transition("usr-1", "lost", ConnectionState.NEEDS_RECONNECT, OLD)
    await conns.update_purge("usr-1", "lost", close=True)
    await conns.transition("usr-1", "done", ConnectionState.DISCONNECTED, OLD)
    await conns.update_purge("usr-1", "done", purged_at=OLD, close=True)   # purged already: never again
    await index.put_transcript("usr-1", StoredTranscript(content_key="fam:d:1", transcript=None, last_used_at=OLD,
                                                         retained_at=OLD, retained_reason=RETAINED_DISCONNECT))
    await index.put_transcript("usr-1", StoredTranscript(content_key="fam:d:2", transcript=None, last_used_at=OLD))
    return db, env, email, conns


async def test_the_dry_run_lists_ids_and_counts_and_writes_nothing():
    db, env, email, conns = await world()
    before = {name: dict(db.collection(name).docs) for name in (env.email_indexing_state_collection,
                                                                env.drive_connections_collection)}
    out = await run(db, env, write=False, now=NOW)
    assert out.splitlines() == [
        "gmail usr-1 cause=disconnected",
        "gmail usr-2 cause=access_lost",
        "drive usr-1 gone state=disconnected",
        "drive usr-1 lost state=needs_reconnect",
        "retained usr-1 heads=1",
        "total gmail=2 drives=2 retained_users=1 retained_heads=1",
        "dry run: nothing written",
    ]
    after = {name: dict(db.collection(name).docs) for name in before}
    assert after == before
    assert "@" not in out and "Work" not in out                    # no address, no name


async def test_apply_opens_each_window_once_and_the_next_survey_is_empty():
    db, env, email, conns = await world()
    out = await run(db, env, write=True, now=NOW)
    assert out.endswith("opened gmail=2 drives=2")
    first = await email.get_indexing_state("usr-1", "gmail")
    second = await email.get_indexing_state("usr-2", "gmail")
    assert (first.purge.cause, second.purge.cause, second.purge_account) == (PurgeCause.DISCONNECTED,
                                                                            PurgeCause.ACCESS_LOST, "sub-2")
    assert (await email.get_indexing_state("usr-3", "gmail")).purge is None
    gone, lost, done = [await conns.get("usr-1", c) for c in ("gone", "lost", "done")]
    assert (gone.purge.cause, lost.purge.cause) == (PurgeCause.DISCONNECTED, PurgeCause.ACCESS_LOST)
    assert gone.purge.deletes_at == NOW + timedelta(hours=24) and done.purge is None
    again = await survey(db, env)
    assert (again.gmail, again.drives) == ([], []) and again.retained == {"usr-1": 1}


async def test_apply_re_checks_each_gmail_candidate_right_before_its_window():
    from scripts.gdpr.open_legacy_purge_windows import apply
    db, env, email, conns = await world()
    found = await survey(db, env)
    creds = db.collection(env.credentials_collection)
    await creds.document("usr-1:c9").set({"user_id": "usr-1", "kind": "gmail", "needs_reconnect": False,
                                          "account": {"realm": "google", "subject": "sub-1"}})   # reconnected since
    opened = await apply(db, env, found, NOW)
    assert opened["gmail"] == 1 and (await email.get_indexing_state("usr-1", "gmail")).purge is None
    assert (await email.get_indexing_state("usr-2", "gmail")).purge is not None
