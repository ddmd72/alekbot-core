"""GmailReconnectFlag: the branches the worker-path tests do not reach (composition-root refactor S5ef).

The grant-revoked paths through the daily review and the email indexing are pinned by
`tests/unit/handlers/test_worker_handler_gmail_reconnect*.py` and `tests/unit/test_refresh_after_disconnect.py`.
"""
import logging
from unittest.mock import AsyncMock

from src.composition.connector_registry import ConnectorRegistry
from src.domain.notification_kind import NotificationKind
from src.services.gmail_reconnect_flag import GmailReconnectFlag
from tests.support.oauth_credentials_store import CredentialsStore, creds


def _flag(oauth, connector, notify):
    notification = AsyncMock()
    notification.notify = notify
    return GmailReconnectFlag(oauth_credentials=oauth, mail_connector=connector, ensure_agents=AsyncMock(),
                              notification_service=notification)


async def test_without_a_credential_port_or_a_mail_connector_it_warns_and_changes_nothing(caplog):
    notify = AsyncMock()
    store = CredentialsStore()
    for oauth, connector in ((None, ConnectorRegistry().get("gmail")), (store.repo, None)):
        with caplog.at_level(logging.WARNING):
            await _flag(oauth, connector, notify).flag("user-1", "acct-1")

    warned = [m for m in caplog.messages if m.startswith("[Worker]")]
    assert warned == ["[Worker] Gmail grant revoked but oauth_credentials not configured"] * 2
    notify.assert_not_awaited()


async def test_a_user_with_no_gmail_credential_is_not_notified():
    store = CredentialsStore()
    notify = AsyncMock()

    await _flag(store.repo, ConnectorRegistry().get("gmail"), notify).flag("user-1", "acct-1")

    notify.assert_not_awaited()


async def test_it_flags_the_stored_credential_and_notifies_the_user_once_with_the_reconnect_instruction():
    store = CredentialsStore()
    await store.repo.save(creds("user-1", "gmail"))
    notify = AsyncMock()
    flag = _flag(store.repo, ConnectorRegistry().get("gmail"), notify)

    await flag.flag("user-1", "acct-1")
    await flag.flag("user-1", "acct-1")

    notify.assert_awaited_once()
    kwargs = notify.await_args.kwargs
    assert (kwargs["kind"], kwargs["user_id"], kwargs["account_id"]) == (NotificationKind.DOCUMENT_DELIVERY, "user-1", "acct-1")
    assert "Cabinet → Gmail → Reconnect" in kwargs["system_alert"]
    [stored] = [c for c in store.docs.values()]
    assert stored["needs_reconnect"] is True



async def test_the_transition_opens_the_mailboxs_deletion_window_once_before_the_notice():
    """decisions/disconnect_purge_24h.md: a revoked grant starts the 24-hour window (cause access lost); a later
    rejected refresh does not move it, and the notice says the index goes in 24 hours."""
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from src.adapters.firestore_indexed_email_repo import FirestoreIndexedEmailRepository
    from src.domain.data_purge_window import PurgeCause
    from tests.support.firestore_eval import EvalDb

    states = FirestoreIndexedEmailRepository(EvalDb(), SimpleNamespace(domain_email_facts_collection="eval_mail",
                                                                       email_indexing_state_collection="eval_state"))
    now = [datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)]
    store = CredentialsStore()
    await store.repo.save(creds("user-1", "gmail"))
    notify = AsyncMock()
    notification = AsyncMock()
    notification.notify = notify
    flag = GmailReconnectFlag(oauth_credentials=store.repo, mail_connector=ConnectorRegistry().get("gmail"),
                              ensure_agents=AsyncMock(), notification_service=notification, email_states=states,
                              clock=lambda: now[0])
    await flag.flag("user-1", "acct-1")
    now[0] += timedelta(hours=5)
    await flag.flag("user-1", "acct-1")
    window = (await states.get_indexing_state("user-1", "gmail")).purge
    assert (window.cause, window.deletes_at) == (PurgeCause.ACCESS_LOST, datetime(2026, 12, 2, 14, 0))
    assert "24 hours" in notify.await_args.kwargs["system_alert"] and notify.await_count == 1


async def test_a_grant_renewed_after_the_rejected_one_is_neither_flagged_nor_windowed():
    from types import SimpleNamespace

    from src.adapters.firestore_indexed_email_repo import FirestoreIndexedEmailRepository
    from tests.support.firestore_eval import EvalDb

    states = FirestoreIndexedEmailRepository(EvalDb(), SimpleNamespace(domain_email_facts_collection="eval_mail",
                                                                       email_indexing_state_collection="eval_state"))
    store = CredentialsStore()
    await store.repo.save(creds("user-1", "gmail", refresh_token="rt-new"))
    notify = AsyncMock()
    notification = AsyncMock()
    notification.notify = notify
    flag = GmailReconnectFlag(oauth_credentials=store.repo, mail_connector=ConnectorRegistry().get("gmail"),
                              ensure_agents=AsyncMock(), notification_service=notification, email_states=states)
    await flag.flag("user-1", "acct-1", failed_refresh_token="rt-old")
    notify.assert_not_awaited()
    assert await states.get_indexing_state("user-1", "gmail") is None
    [stored] = list(store.docs.values())
    assert stored["needs_reconnect"] is False
    await flag.flag("user-1", "acct-1", failed_refresh_token="rt-new")    # the stored grant itself failed
    assert notify.await_count == 1 and (await states.get_indexing_state("user-1", "gmail")).purge is not None
