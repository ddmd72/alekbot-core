"""DataPurgeWindowService (decisions/disconnect_purge_24h.md): the hourly sweep of the 24-hour deletion windows, the
consents that close or purge them, and the Cabinet's whole-mailbox delete.

Real stores on one evaluating Firestore fake (the indexing state, the mailbox purge over the four Gmail collections and
an untouched memory collection), the real `DriveConnectionService` on the in-memory connection store, the in-memory
drive index for sync states, the file-backed localization; the alert sink and the chat channel record what they got."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import List, Tuple

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_indexed_email_repo import FirestoreIndexedEmailRepository
from src.adapters.firestore_mailbox_purge import FirestoreMailboxPurge
from src.adapters.in_memory_drive_index_repo import InMemoryDriveIndexRepository
from src.domain.data_purge_window import PurgeCause
from src.domain.drive_connection import DriveConnection
from src.domain.drive_connection_state import ConnectionState
from src.domain.drive_index import DriveSyncState
from src.domain.email import GMAIL_INDEX_PROVIDER, IndexingState
from src.domain.oauth_credential import OAuthCredential
from src.domain.provider_account import ProviderAccount
from src.services.data_purge_window_service import DataPurgeWindowService
from src.services.deletion_notice_sender import DeletionNoticeSender
from src.services.drive_connection_service import DriveConnectionService
from src.services.localization_service import LocalizationService
from tests.support.drive_connection_repo import FakeDriveConnectionRepository
from tests.support.firestore_eval import EvalDb

USER, ACC = "usr-1", "acc-1"
T0 = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
MAIL, JOBS, PAGES, STATE, MEMORY = "eval_mail", "eval_jobs", "eval_pages", "eval_state", "eval_memory_facts"


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class Users:
    async def get_user(self, user_id: str):
        return SimpleNamespace(display_name="Alex", account_id=ACC) if user_id == USER else None


class Sink:
    def __init__(self) -> None:
        self.texts: List[str] = []

    async def post(self, text: str) -> None:
        self.texts.append(text)


class Chat:
    def __init__(self, deliver: bool = True) -> None:
        self.sent: List[Tuple[str, str]] = []
        self.deliver = deliver

    async def notify_raw(self, user_id, account_id, text, literal=False, **_):
        assert literal is True   # a fixed UI string: never through the formatter
        self.sent.append((user_id, text))
        return self.deliver


class NoCredentials:
    async def list_keys(self, user_id, kind):
        return []


def credential(address: str, subject: str) -> OAuthCredential:
    return OAuthCredential(credential_id="cred-g", user_id=USER, account_id=ACC, kind="gmail", integration=None,
                           access_token="a", refresh_token="r", token_expiry=T0, scopes=["gmail.readonly"],
                           account=ProviderAccount(realm="google", subject=subject, label=address))


class World:
    def __init__(self, *, sink: bool = True, deliver: bool = True, credentials=None, mail_connector=None,
                 mirror=None) -> None:
        self.clock = Clock()
        self.db = EvalDb()
        env = SimpleNamespace(domain_email_facts_collection=MAIL, email_indexing_jobs_collection=JOBS,
                              email_reader_pages_collection=PAGES, email_indexing_state_collection=STATE)
        self.email = FirestoreIndexedEmailRepository(self.db, env)
        self.sink = Sink() if sink else None
        self.chat = Chat(deliver)
        self.drive_repo = FakeDriveConnectionRepository()
        self.drives = DriveConnectionService(self.drive_repo, NoCredentials(), clock=self.clock)
        self.index = InMemoryDriveIndexRepository()
        self.service = DataPurgeWindowService(
            Users(), alert_sink=self.sink,
            notices=DeletionNoticeSender(Users(), self.chat, LocalizationService(FileLocalizationAdapter())),  # type: ignore[arg-type]
            email_states=self.email, mailbox_purge=FirestoreMailboxPurge(self.db, env),
            drive_connections=self.drives, drive_index=self.index, drive_mirror=mirror, credentials=credentials,
            mail_connector=mail_connector, clock=self.clock)

    async def mailbox(self, other_user: str = "usr-2") -> None:
        for user in (USER, other_user):
            for n in range(3):
                await self.db.collection(MAIL).document(f"{user}_m{n}").set({"user_id": user, "subject": "Invoice"})
            await self.db.collection(JOBS).document(f"job-{user}").set({"user_id": user, "status": "completed"})
            await self.db.collection(PAGES).document(user).set({"user_id": user, "day": "2026-12-01", "pages": 2})
            await self.db.collection(MEMORY).document(f"fact-{user}").set({"user_id": user, "text": "kept"})
        await self.email.update_indexing_state(IndexingState(user_id=USER, provider=GMAIL_INDEX_PROVIDER,
                                                             indexed_through=datetime(2026, 11, 30)))

    async def open_gmail(self, cause: PurgeCause = PurgeCause.DISCONNECTED) -> None:
        await self.email.open_purge_window(USER, GMAIL_INDEX_PROVIDER, cause, self.clock(),
                                           mailbox="alex@example.com", account="sub-alex")

    def users_docs(self, name: str, user: str = USER) -> List[str]:
        return sorted(k for k, v in self.db.collection(name).docs.items() if v.get("user_id") == user)

    async def drive(self, to: ConnectionState, *, conn_id: str = "conn-1", state: bool = True) -> DriveConnection:
        connection = DriveConnection(connection_id=conn_id, user_id=USER, account_id=ACC, credential_id="cred-d",
                                     kind="google_drive", drive_identity="google_drive:account:p1", ref_tag="a1",
                                     mount_name="Work", created_at=T0)
        await self.drive_repo.create(connection)
        if state:
            await self.index.save_sync_state(DriveSyncState(user_id=USER, connection_id=conn_id, created_at=T0))
        await self.drive_repo.transition(USER, conn_id, to, self.clock())
        return await self.drive_repo.get(USER, conn_id)


class TestGmailWindow:
    async def test_the_first_sweep_alerts_once_and_tells_the_user_once(self):
        w = World()
        await w.mailbox()
        await w.open_gmail()
        w.clock.advance(hours=7)
        await w.service.sweep()
        assert w.sink.texts == ["⏳ Data deletion pending — Alex (usr-1): Gmail index (alex@example.com) will be "
                                "deleted in 17 h (at 2026-12-02 14:00 UTC). Cause: disconnected in the Cabinet."]
        assert len(w.chat.sent) == 1 and "17 h" in w.chat.sent[0][1] and "Data & privacy" in w.chat.sent[0][1]
        w.clock.advance(minutes=30)
        await w.service.sweep()
        assert len(w.sink.texts) == 1 and len(w.chat.sent) == 1   # within the hour: nothing again
        w.clock.advance(minutes=31)
        await w.service.sweep()
        assert len(w.sink.texts) == 2 and "in 16 h" in w.sink.texts[1] and len(w.chat.sent) == 1

    async def test_a_revoked_grant_gets_the_alert_but_no_second_chat_notice(self):
        w = World()
        await w.mailbox()
        await w.open_gmail(PurgeCause.ACCESS_LOST)
        await w.service.sweep()
        assert w.sink.texts[0].endswith("Cause: access revoked or expired.") and w.chat.sent == []

    async def test_a_notice_not_delivered_is_tried_again_by_the_next_sweep(self):
        w = World(deliver=False)
        await w.mailbox()
        await w.open_gmail()
        await w.service.sweep()
        await w.service.sweep()
        assert len(w.chat.sent) == 2
        assert (await w.email.get_indexing_state(USER, GMAIL_INDEX_PROVIDER)).purge.notified is False

    async def test_past_the_window_everything_derived_from_the_mailbox_goes_and_memory_stays(self):
        w = World()
        await w.mailbox()
        await w.open_gmail()
        w.clock.advance(hours=24)
        summary = await w.service.sweep()
        assert summary["purged"] == 1
        assert [w.users_docs(c) for c in (MAIL, JOBS, PAGES, STATE)] == [[], [], [], []]
        assert await w.email.get_indexing_state(USER, GMAIL_INDEX_PROVIDER) is None
        assert w.users_docs(MEMORY) == ["fact-usr-1"]                       # memory facts are not purged
        assert len(w.users_docs(MAIL, "usr-2")) == 3 and w.users_docs(PAGES, "usr-2") == ["usr-2"]
        assert w.sink.texts[-1] == "🗑 Deleted — Alex (usr-1): Gmail index (alex@example.com)."

    async def test_without_an_alert_sink_the_purge_still_runs(self):
        w = World(sink=False)
        await w.mailbox()
        await w.open_gmail()
        w.clock.advance(hours=25)
        await w.service.sweep()
        assert w.users_docs(MAIL) == []

    async def test_a_state_without_a_window_is_left_alone(self):
        w = World()
        await w.mailbox()
        await w.service.sweep()
        assert len(w.users_docs(MAIL)) == 3 and w.sink.texts == [] and w.chat.sent == []


class TestGmailConsent:
    async def test_the_same_account_inside_the_window_keeps_the_index(self):
        w = World()
        await w.mailbox()
        await w.open_gmail()
        w.clock.advance(hours=3)
        await w.service.mail_consented(credential("alex@example.com", "sub-alex"))
        state = await w.email.get_indexing_state(USER, GMAIL_INDEX_PROVIDER)
        assert state.purge is None and state.indexed_through == datetime(2026, 11, 30)   # resumes, no re-index
        assert len(w.users_docs(MAIL)) == 3
        assert w.sink.texts == ["✅ Deletion cancelled — reconnected — Alex (usr-1): Gmail index (alex@example.com) is kept."]
        w.clock.advance(hours=30)
        await w.service.sweep()
        assert len(w.users_docs(MAIL)) == 3

    async def test_another_account_purges_the_old_mailbox_first(self):
        w = World()
        await w.mailbox()
        await w.open_gmail()
        await w.service.mail_consented(credential("clara@example.com", "sub-clara"))
        assert [w.users_docs(c) for c in (MAIL, JOBS, PAGES, STATE)] == [[], [], [], []]
        assert w.sink.texts == ["🗑 Deleted — Alex (usr-1): Gmail index (alex@example.com)."]

    async def test_the_same_account_after_the_window_purges(self):
        w = World()
        await w.mailbox()
        await w.open_gmail()
        w.clock.advance(hours=24, seconds=1)
        await w.service.mail_consented(credential("alex@example.com", "sub-alex"))
        assert w.users_docs(MAIL) == []

    async def test_a_consent_with_no_window_changes_nothing(self):
        w = World()
        await w.mailbox()
        await w.service.mail_consented(credential("clara@example.com", "sub-clara"))
        assert len(w.users_docs(MAIL)) == 3 and w.sink.texts == []


class TestCabinetDelete:
    async def test_the_manual_delete_removes_all_four_stores(self):
        w = World()
        await w.mailbox()
        counts = await w.service.purge_mailbox(USER)
        assert counts == {"mail": 3, "jobs": 1, "reader_pages": 1, "state": 1}
        assert [w.users_docs(c) for c in (MAIL, JOBS, PAGES, STATE)] == [[], [], [], []]
        assert await w.service.purge_mailbox(USER) == {"mail": 0, "jobs": 0, "reader_pages": 0, "state": 0}


class TestDriveWindow:
    async def test_a_disconnected_drive_alerts_hourly_and_tells_the_user_once(self):
        w = World()
        await w.drive(ConnectionState.DISCONNECTED)
        w.clock.advance(hours=1)
        await w.service.sweep()
        assert w.sink.texts == ['⏳ Data deletion pending — Alex (usr-1): drive "Work" index and transcripts will be '
                                'deleted in 23 h (at 2026-12-02 14:00 UTC). Cause: disconnected in the Cabinet.']
        assert len(w.chat.sent) == 1 and '"Work"' in w.chat.sent[0][1]
        await w.service.sweep()
        assert len(w.sink.texts) == 1 and len(w.chat.sent) == 1

    async def test_a_lost_grant_alerts_with_its_cause_and_leaves_the_notice_to_the_reconnect_notice(self):
        w = World()
        await w.drive(ConnectionState.NEEDS_RECONNECT)
        await w.service.sweep()
        assert w.sink.texts[0].endswith("Cause: access revoked or expired.") and w.chat.sent == []

    async def test_past_the_window_the_sweep_waits_for_the_indexer_then_alerts_the_deletion_once(self):
        w = World()
        await w.drive(ConnectionState.DISCONNECTED)
        w.clock.advance(hours=24)
        await w.service.sweep()
        assert w.sink.texts == []                                 # the indexer's tick purges; nothing to say yet
        await w.drives.mark_purge(USER, "conn-1", purged_at=w.clock())   # what the indexer stamps when done
        await w.service.sweep()
        await w.service.sweep()
        assert w.sink.texts == ['🗑 Deleted — Alex (usr-1): drive "Work" index and transcripts.']
        stored = await w.drive_repo.get(USER, "conn-1")
        assert stored.purge is None and stored.purged_at is not None
        assert stored.can_move(ConnectionState.ACTIVE, w.clock()) is False   # terminal again

    async def test_a_drive_that_never_indexed_is_stamped_purged_by_the_sweep(self):
        w = World()
        await w.drive(ConnectionState.DISCONNECTED, state=False)
        w.clock.advance(hours=25)
        await w.service.sweep()
        assert w.sink.texts == ['🗑 Deleted — Alex (usr-1): drive "Work" index and transcripts.']

    async def test_the_reconnect_alert(self):
        w = World()
        connection = await w.drive(ConnectionState.ACTIVE)
        await w.service.drive_reconnected(connection)
        assert w.sink.texts == ['✅ Deletion cancelled — reconnected — Alex (usr-1): drive "Work" index and '
                                'transcripts is kept.']


@pytest.mark.parametrize("cause,expected", [(ConnectionState.DISCONNECTED, PurgeCause.DISCONNECTED),
                                            (ConnectionState.NEEDS_RECONNECT, PurgeCause.ACCESS_LOST)])
async def test_every_move_away_from_active_opens_a_window_of_its_cause(cause, expected):
    w = World()
    stored = await w.drive(cause)
    assert stored.purge.cause is expected and stored.purge.deletes_at == T0 + timedelta(hours=24)


async def test_the_end_of_a_window_with_nothing_indexed_deletes_the_transcripts_old_disconnects_retained():
    """A drive an old disconnect already purged has no sync state: its window's end deletes the heads that disconnect
    marked retained, unless a record still carries one; an unmarked head is not this window's."""
    from dataclasses import replace

    from src.domain.drive_transcript import RETAINED_DISCONNECT, StoredTranscript
    from tests.unit.services.drive_transcript_fakes import record

    w = World()
    await w.drive(ConnectionState.DISCONNECTED, state=False)
    for key, retained in (("old", True), ("carried", True), ("plain", False)):
        await w.index.put_transcript(USER, StoredTranscript(
            content_key=key, transcript=None, last_used_at=T0, retained_at=T0 if retained else None,
            retained_reason=RETAINED_DISCONNECT if retained else ""))
    await w.index.upsert_records([replace(record("item-1"), user_id=USER, connection_id="conn-2",
                                          transcript_key="carried")])
    w.clock.advance(hours=25)
    summary = await w.service.sweep()
    assert summary["purged_transcripts"] == 1
    assert sorted(k for (_, k) in w.index.transcripts) == ["carried", "plain"]


class TestWindowEndSafety:
    """The safety review's cases: what must survive at a window's end."""

    async def test_a_usable_grant_of_the_same_account_at_the_end_closes_the_window_instead_of_purging(self):
        from src.composition.connector_registry import ConnectorRegistry
        from tests.support.oauth_credentials_store import CredentialsStore, creds

        store = CredentialsStore()
        await store.repo.save(creds(USER, "gmail", account=ProviderAccount(realm="google", subject="sub-alex",
                                                                          label="alex@example.com")))
        w = World(credentials=store.repo, mail_connector=ConnectorRegistry().get("gmail"))
        await w.mailbox()
        await w.open_gmail()
        w.clock.advance(hours=24)
        await w.service.sweep()
        assert len(w.users_docs(MAIL)) == 3 and (await w.email.get_indexing_state(USER, GMAIL_INDEX_PROVIDER)).purge is None
        assert w.sink.texts[-1].startswith("✅ Deletion cancelled")

    async def test_a_window_with_no_known_account_is_closed_by_any_gmail_reconnect(self):
        w = World()
        await w.mailbox()
        await w.email.open_purge_window(USER, GMAIL_INDEX_PROVIDER, PurgeCause.ACCESS_LOST, w.clock(), mailbox="",
                                        account="")
        await w.service.mail_consented(credential("clara@example.com", "sub-clara"))
        assert len(w.users_docs(MAIL)) == 3
        assert (await w.email.get_indexing_state(USER, GMAIL_INDEX_PROVIDER)).purge is None

    async def test_retained_leftovers_honour_another_drive_s_pin_and_a_lost_grant_s_window_never_drops_them(self):
        from src.adapters.in_memory_drive_mirror_repo import InMemoryDriveMirrorRepository
        from src.domain.drive_mirror import KIND_FILE, MIRROR_ARCHIVED, MirrorDoc
        from src.domain.drive_transcript import RETAINED_DISCONNECT, StoredTranscript

        mirror = InMemoryDriveMirrorRepository()
        w = World(mirror=mirror)
        for key in ("pinned", "loose"):
            await w.index.put_transcript(USER, StoredTranscript(content_key=key, transcript=None, last_used_at=T0,
                                                                retained_at=T0, retained_reason=RETAINED_DISCONNECT))
        await mirror.save_doc(MirrorDoc(user_id=USER, drive_identity="google_drive:account:other", kind=KIND_FILE,
                                        source_item_id="s1", source_identity="other/s1", content_key="pinned",
                                        state=MIRROR_ARCHIVED))
        await w.drive(ConnectionState.NEEDS_RECONNECT, conn_id="conn-2", state=False)
        w.clock.advance(hours=25)
        await w.service.sweep()
        assert sorted(k for (_, k) in w.index.transcripts) == ["loose", "pinned"]   # a lost grant's end: kept
        await w.drive(ConnectionState.DISCONNECTED, state=False)
        w.clock.advance(hours=25)
        await w.service.sweep()
        assert sorted(k for (_, k) in w.index.transcripts) == ["pinned"]
