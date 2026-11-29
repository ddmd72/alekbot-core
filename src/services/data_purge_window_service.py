"""
DataPurgeWindowService — the 24-hour deletion window of a disconnected or lost mailbox or drive
(`docs/04_solution_strategy/decisions/disconnect_purge_24h.md`; the pure rule is `domain/data_purge_window.py`).

Where a window opens (set once, never moved): the Cabinet's Gmail disconnect and `GmailReconnectFlag` (a revoked grant)
on the Gmail indexing state; every move of a drive connection to DISCONNECTED or NEEDS_RECONNECT on the connection
(`DriveConnection.with_state`). From then on nothing reads the data: the read paths check the window themselves.

What this service does:
- `sweep()`, run inside the hourly `reconnect_notice_sweep` (`IntegrationReconnectService.sweep`): per open window, the
  hourly ops alert (`alerted_at`, a stored rhythm), the user's one chat notice of a Cabinet disconnect (a lost grant has
  its reconnect notice, which says the same), and the end of the window. Gmail: `purge_mailbox`, then the deletion
  alert. Drive: the indexer purges on its own tick once the window has passed (`access_action`) and stamps `purged_at`;
  the sweep then posts the deletion alert and closes the window. A drive with no sync state (never indexed, or purged
  by an old disconnect) has nothing for a tick: the sweep deletes the transcripts old disconnects kept (marked
  retained, carried by no record) and stamps it purged itself.
- `mail_consented(credential)`, the mail activation of a consent: the same account inside the window closes it (the
  index resumes, the cancel alert); another account purges the old mailbox first (the deletion alert).
- `drive_reconnected(connection)`, the drive activation after a reopen inside the window: the cancel alert.
- `purge_mailbox(user_id)`: the Cabinet's "delete my email data", and the two paths above.

Safety at the window's end: before the Gmail purge the sweep re-reads the live grant (a usable credential of the same
account closes the window instead), and the purge itself stops before any step once the window is gone or not due
(`MailboxPurgePort.purge_user(due_at=)`). The retained-heads cleanup runs only at the end of a DISCONNECTED drive's
window (retained heads come only from old disconnects; a lost grant's window never removes them) and keeps a head
another drive's mirror ledger pins. A window opened with no known account is closed by any Gmail reconnect.

Alerts are best effort and never stop the work; without an alert sink the purge still runs. A failure for one user is
logged and counted, never stops the rest.

Public interface:
    DataPurgeWindowService(users, *, alert_sink, notices, email_states, mailbox_purge, drive_connections,
                           drive_index, drive_mirror, credentials, mail_connector, clock)
    await sweep() -> Dict[str, int]
    await mail_consented(credential) -> None
    await drive_reconnected(connection) -> None
    await purge_mailbox(user_id) -> Dict[str, int]
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional

from ..domain.data_purge_window import (
    PurgeWindow, alert_due, cancelled_alert, deleted_alert, drive_subject, gmail_subject, hours_left, notice_due,
    pending_alert, purge_due,
)
from ..domain.drive_connection import DriveConnection
from ..domain.email import GMAIL_INDEX_PROVIDER, IndexingState
from ..domain.oauth_credential import OAuthCredential
from ..domain.ui_messages import UIMessage
from ..ports.alert_sink import AlertSinkPort
from ..domain.connector_spec import ConnectorSpec
from ..domain.drive_connection_state import ConnectionState
from ..ports.drive_index_repository import DriveIndexRepository
from ..ports.drive_mirror_repository import DriveMirrorRepository
from ..ports.indexed_email_repository import IndexedEmailRepository
from ..ports.mailbox_purge_port import MailboxPurgePort
from ..ports.oauth_credentials_port import OAuthCredentialsPort
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .deletion_notice_sender import DeletionNoticeSender
    from .drive_connection_service import DriveConnectionService


_RETAINED_PAGE = 500   # a user has a handful of old disconnects; the next window's end takes any rest


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DataPurgeWindowService:
    def __init__(self, users: UserRepository, *, alert_sink: Optional[AlertSinkPort] = None,
                 notices: Optional["DeletionNoticeSender"] = None,
                 email_states: Optional[IndexedEmailRepository] = None,
                 mailbox_purge: Optional[MailboxPurgePort] = None,
                 drive_connections: Optional["DriveConnectionService"] = None,
                 drive_index: Optional[DriveIndexRepository] = None,
                 drive_mirror: Optional[DriveMirrorRepository] = None,
                 credentials: Optional[OAuthCredentialsPort] = None,
                 mail_connector: Optional[ConnectorSpec] = None,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._users = users
        self._alert_sink = alert_sink
        self._notices = notices
        self._email = email_states
        self._mailbox_purge = mailbox_purge
        self._drives = drive_connections
        self._drive_index = drive_index
        self._mirror = drive_mirror
        self._credentials = credentials
        self._mail_kind = mail_connector.kind if mail_connector is not None else ""
        self._clock = clock

    # -- the sweep -----------------------------------------------------------------------------------------------

    async def sweep(self) -> Dict[str, int]:
        summary = {"windows": 0, "alerts": 0, "notices": 0, "purged": 0, "errors": 0}
        if self._email is not None:
            for user_id in await self._email.list_indexing_user_ids(GMAIL_INDEX_PROVIDER):
                try:
                    await self._gmail(user_id, summary)
                except Exception as exc:
                    summary["errors"] += 1
                    logger.error(f"[PurgeWindow] Gmail window of {user_id[:8]} failed: {exc}", exc_info=True)
        if self._drives is not None:
            for connection in await self._drives.pending_purges():
                try:
                    await self._drive(connection, summary)
                except Exception as exc:
                    summary["errors"] += 1
                    logger.error(f"[PurgeWindow] drive window of {connection.user_id[:8]}/"
                                 f"{connection.connection_id[:8]} failed: {exc}", exc_info=True)
        logger.info(f"[PurgeWindow] sweep {summary}")
        return summary

    async def _gmail(self, user_id: str, summary: Dict[str, int]) -> None:
        email = self._email
        if email is None:   # the sweep visits Gmail only when the store is wired
            raise RuntimeError("Gmail window without an indexing-state store")
        state = await email.get_indexing_state(user_id, GMAIL_INDEX_PROVIDER)
        if state is None or state.purge is None:
            return
        summary["windows"] += 1
        window, now = state.purge, self._clock()
        subject = gmail_subject(state.purge_mailbox)
        if purge_due(window, now):
            if await self._grant_back(state):   # the same account is connected again: the index is kept
                await email.close_purge_window(user_id, GMAIL_INDEX_PROVIDER)
                await self._alert(cancelled_alert(await self._who(user_id), user_id, subject))
                return
            counts = await self._purge_mailbox(user_id, due_at=now)
            if counts.get("aborted"):
                return   # the window closed or moved meanwhile: nothing more is deleted
            summary["purged"] += 1
            await self._alert(deleted_alert(await self._who(user_id), user_id, subject))
            return
        if notice_due(window):
            summary["notices"] += await self._notice(
                user_id, window, UIMessage.DATA_DELETION_GMAIL, {},
                lambda value: email.set_purge_marks(user_id, GMAIL_INDEX_PROVIDER, notified=value))
        if alert_due(window, now):
            # the mark first: a sink that raises after delivering must not repeat the alert every run
            await email.set_purge_marks(user_id, GMAIL_INDEX_PROVIDER, alerted_at=now)
            summary["alerts"] += await self._alert(pending_alert(await self._who(user_id), user_id, subject, window, now))

    async def _drive(self, connection: DriveConnection, summary: Dict[str, int]) -> None:
        drives = self._drives
        window = connection.purge
        if drives is None or window is None:
            return
        summary["windows"] += 1
        user_id, connection_id, now = connection.user_id, connection.connection_id, self._clock()
        subject = drive_subject(connection.mount_name)
        if connection.purged_at is None and purge_due(window, now) and self._drive_index is not None \
                and await self._drive_index.get_sync_state(connection.scope) is None:
            # nothing indexed (a drive that never indexed, or one an old disconnect purged): nothing for a tick to purge;
            # a disconnected drive's window end also removes the transcripts old disconnects kept (marked retained)
            if connection.state is ConnectionState.DISCONNECTED:
                summary["purged_transcripts"] = (summary.get("purged_transcripts", 0)
                                                 + await self._drop_retained(user_id, connection.drive_identity))
            connection = await drives.mark_purge(user_id, connection_id, purged_at=now) or connection
        if connection.purged_at is not None:
            await drives.mark_purge(user_id, connection_id, close=True)
            summary["purged"] += 1
            await self._alert(deleted_alert(await self._who(user_id), user_id, subject))
            return
        if purge_due(window, now):
            return   # the indexer's next tick purges it
        if notice_due(window):
            summary["notices"] += await self._notice(
                user_id, window, UIMessage.DATA_DELETION_DRIVE, {"name": connection.mount_name},
                lambda value: drives.mark_purge(user_id, connection_id, notified=value))
        if alert_due(window, now):
            await drives.mark_purge(user_id, connection_id, alerted_at=now)
            summary["alerts"] += await self._alert(pending_alert(await self._who(user_id), user_id, subject, window, now))

    async def _drop_retained(self, user_id: str, drive_identity: str) -> int:
        """Delete the user's heads an old disconnect marked retained (I8) that no record carries and no other drive's
        mirror ledger pins (as the drive purge, `pinned_elsewhere`)."""
        index = self._drive_index
        if index is None:
            return 0
        dropped = 0
        for key in await index.retained_transcripts(user_id, _RETAINED_PAGE):
            if await index.transcript_key_in_use(user_id, key):
                continue
            if self._mirror is not None and await self._mirror.pinned_elsewhere(user_id, key, drive_identity):
                continue
            await index.delete_transcript(user_id, key)
            dropped += 1
        return dropped

    # -- consents ------------------------------------------------------------------------------------------------

    async def mail_consented(self, credential: OAuthCredential) -> None:
        """A Gmail consent was stored. Inside an open window: the same provider account closes it (the kept index
        resumes); another account purges the old mailbox before anything of the new one is indexed."""
        if self._email is None:
            return
        user_id = credential.user_id
        state = await self._email.get_indexing_state(user_id, GMAIL_INDEX_PROVIDER)
        if state is None or state.purge is None:
            return
        subject = gmail_subject(state.purge_mailbox)
        if self._same_account(state, credential) and not purge_due(state.purge, self._clock()):
            await self._email.close_purge_window(user_id, GMAIL_INDEX_PROVIDER)
            logger.info(f"[PurgeWindow] Gmail of {user_id[:8]} reconnected inside its window; index kept")
            await self._alert(cancelled_alert(await self._who(user_id), user_id, subject))
            return
        await self.purge_mailbox(user_id)
        logger.info(f"[PurgeWindow] Gmail of {user_id[:8]} connected with another account (or after the window); "
                    f"the old mailbox's data purged")
        await self._alert(deleted_alert(await self._who(user_id), user_id, subject))

    @staticmethod
    def _same_account(state: IndexingState, credential: OAuthCredential) -> bool:
        """The account the window was opened for; a window opened with none known (the legacy backfill) is closed by
        any Gmail reconnect: it cannot be proved another account."""
        if state.purge_account:
            return state.purge_account == credential.account.subject
        if state.purge_mailbox:
            return state.purge_mailbox.casefold() == credential.account.label.casefold()
        return True

    async def _grant_back(self, state: IndexingState) -> bool:
        """A usable Gmail credential of the window's account is stored now (read live, before a purge)."""
        if self._credentials is None or not self._mail_kind:
            return False
        for key in await self._credentials.list_keys(state.user_id, self._mail_kind):
            credential = await self._credentials.get(state.user_id, key.credential_id)
            if credential is not None and not credential.needs_reconnect and self._same_account(state, credential):
                return True
        return False

    async def drive_reconnected(self, connection: DriveConnection) -> None:
        """The drive activation reopened `connection` inside its window: the cancel alert."""
        await self._alert(cancelled_alert(await self._who(connection.user_id), connection.user_id,
                                          drive_subject(connection.mount_name)))

    # -- the mailbox purge ---------------------------------------------------------------------------------------

    async def purge_mailbox(self, user_id: str) -> Dict[str, int]:
        """Everything derived from the user's mailbox (`MailboxPurgePort`); memory facts and chat history stay."""
        return await self._purge_mailbox(user_id)

    async def _purge_mailbox(self, user_id: str, *, due_at: Optional[datetime] = None) -> Dict[str, int]:
        if self._mailbox_purge is None:
            raise RuntimeError("mailbox purge is not wired")
        return await self._mailbox_purge.purge_user(user_id, GMAIL_INDEX_PROVIDER, due_at=due_at)

    # -- helpers -------------------------------------------------------------------------------------------------

    async def _who(self, user_id: str) -> str:
        try:
            profile = await self._users.get_user(user_id)
        except Exception as exc:
            logger.warning(f"[PurgeWindow] profile of {user_id[:8]} not read: {type(exc).__name__}")
            return ""
        return profile.display_name if profile is not None else ""

    async def _alert(self, text: str) -> int:
        if self._alert_sink is None:
            logger.warning(f"[PurgeWindow] no alert sink: {text}")
            return 0
        try:
            await self._alert_sink.post(text)
            return 1
        except Exception as exc:
            logger.warning(f"[PurgeWindow] ops alert failed: {type(exc).__name__}")
            return 0

    async def _notice(self, user_id: str, window: PurgeWindow, what: UIMessage, fields: Dict[str, str],
                      flag: Callable[[bool], Awaitable[Any]]) -> int:
        if self._notices is None:
            logger.warning(f"[PurgeWindow] deletion notice for {user_id[:8]} not sent: no notice sender")
            return 0
        return await self._notices.send(user_id, hours_left(window, self._clock()), what, fields, flag)
