"""The Gmail reconnect flag: what happens when Google rejects the user's refresh token.

Held by `WorkerHandler` (email indexing) and by the daily email review runner, the two background Gmail paths. The
transition also opens the mailbox's 24-hour deletion window (`decisions/disconnect_purge_24h.md`), cause "access
revoked or expired", before the one notice that announces it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional

from ..domain.connector_spec import ConnectorSpec
from ..domain.data_purge_window import PurgeCause
from ..domain.email import GMAIL_INDEX_PROVIDER
from ..domain.notification_kind import NotificationKind
from ..ports.indexed_email_repository import IndexedEmailRepository
from ..ports.oauth_credentials_port import OAuthCredentialsPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService


class GmailReconnectFlag:
    """Marks the Gmail credentials `needs_reconnect` and tells the user, once per breakage."""

    def __init__(
        self,
        *,
        oauth_credentials: Optional[OAuthCredentialsPort],
        # the mail kind's spec: the Gmail credential flagged is the one of its kind
        mail_connector: Optional[ConnectorSpec],
        ensure_agents: Callable[[str], Awaitable[Any]],
        notification_service: "UserNotificationService",
        email_states: Optional[IndexedEmailRepository] = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        """`email_states` holds the deletion window (None: no window opens, the notice still goes)."""
        self._email_states = email_states
        self._clock = clock
        self._oauth_credentials = oauth_credentials
        self._mail_connector = mail_connector
        self._ensure_agents = ensure_agents
        self._notification = notification_service

    async def flag(self, user_id: str, account_id: str, *, failed_refresh_token: Optional[str] = None) -> None:
        """Google rejected the user's Gmail refresh token: mark the credentials
        `needs_reconnect` (Cabinet shows it) and tell the user once per breakage.

        Only the transition notifies — the daily review and the auto-index keep
        hitting the dead token every day until the user reconnects, and that must
        not become a daily message. A reconnect saves fresh credentials, which
        clears the flag, so the next breakage notifies again. Best-effort: a
        failure here is logged, never raised into the task.

        `failed_refresh_token` is the refresh token of the grant Google rejected, when the caller holds it: a stored
        credential with another one is a newer consent made meanwhile, so nothing is flagged and no deletion window
        opens (the daily review does not hold it and keeps the old rule).
        """
        if not self._oauth_credentials or self._mail_connector is None:
            logger.warning("[Worker] Gmail grant revoked but oauth_credentials not configured")
            return
        try:
            keys = await self._oauth_credentials.list_keys(user_id, self._mail_connector.kind)
            creds = await self._oauth_credentials.get(user_id, keys[0].credential_id) if keys else None
            if creds is None or creds.needs_reconnect:
                return
            if failed_refresh_token is not None and creds.refresh_token != failed_refresh_token:
                logger.info(f"[Worker] Gmail grant of {user_id[:8]} was renewed after the rejected one; nothing flagged")
                return
            # Before the save: a failure here must leave the flag down so the next run retries the notice.
            await self._ensure_agents(user_id)
            # Before the save too: a failed open leaves the flag down, so the next run opens it (set once) and notifies.
            if self._email_states is not None:
                window = await self._email_states.open_purge_window(
                    user_id, GMAIL_INDEX_PROVIDER, PurgeCause.ACCESS_LOST, self._clock(),
                    mailbox=creds.account.label, account=creds.account.subject)
                logger.warning(f"[Worker] Gmail index of {user_id[:8]} is deleted at {window.deletes_at} "
                               f"unless the same account reconnects")
            creds.needs_reconnect = True
            if not await self._oauth_credentials.update(creds):
                logger.info(f"[Worker] Gmail disconnected meanwhile for {user_id[:8]}, nothing to flag")
                return
            logger.warning(f"[Worker] Gmail marked needs_reconnect for {user_id[:8]}")
            await self._notification.notify(
                kind=NotificationKind.DOCUMENT_DELIVERY,
                user_id=user_id,
                account_id=account_id,
                system_alert=(
                    "Google revoked Alek's access to the user's Gmail (refresh token "
                    "rejected — usually a Google password change or access removed in "
                    "the Google account settings). From now on the daily email review, "
                    "email auto-indexing and email search do not run, and 24 hours after "
                    "the access was lost Alek deletes the email index it built from this "
                    "mailbox (the mail itself stays in Gmail). Tell them that reconnecting "
                    "the same Google account within those 24 hours (Cabinet → Gmail → "
                    "Reconnect) keeps the index, and that they can download their data "
                    "first in the Cabinet (Settings → Data & privacy)."
                ),
            )
        except Exception as exc:
            logger.error(f"[Worker] Gmail reconnect flag/notice failed for {user_id[:8]}: {exc}", exc_info=True)
