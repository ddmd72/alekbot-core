"""Stores that moved onto `run_transaction` (`src/utils/firestore_transaction.py`) under contention: a transactional read
aborted by another writer, or a commit aborted because a read document changed, no longer fails the request. The body
runs again on a fresh transaction and lands exactly once; contention that outlasts the policy is a
`StoreContentionError` with nothing written.

On the evaluating fake (`EvalDb`): `raise_on_txn_read` queues a read-time `Aborted`; `interfere_on_txn_read(after_read=True)`
lets another writer change a document after the reader's snapshot, so the reader's commit aborts. The retry policy
pauses zero seconds here; the pause arithmetic is `retry_async`'s.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from google.api_core.exceptions import Aborted

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_device_session_repo import FirestoreDeviceSessionRepository
from src.adapters.firestore_project_awaiting_answers import FirestoreProjectAwaitingAnswers
from src.domain.billing import AccountUsageStats, BillingAccount
from src.domain.device_session import DeviceSession, SessionAuthKind
from src.domain.device_session_policy import DeviceSessionPolicy as P
from src.domain.exceptions import StoreContentionError
from src.domain.project_awaiting_answers import AskDraft, Asked
from src.domain.retry_policy import RetryPolicy
from src.utils import firestore_transaction
from tests.support.firestore_eval import EvalDb

CONTENTION = "Aborted due to cross-transaction contention"
T0 = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
ACCOUNTS = "eval_accounts"
SESSIONS, PASSKEYS = "eval_sessions", "eval_passkeys"
PROJECTS = "eval_projects"


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(firestore_transaction, "CONTENTION_RETRY_POLICY",
                        RetryPolicy(transient_max_attempts=3, transient_backoff_base_seconds=0.0,
                                    transient_jitter_seconds=0.0))


# ------------------------------------------------------------------------------------------- account usage roll-over


async def seeded_account(db: EvalDb) -> FirestoreAccountRepository:
    """Account `acct-1` whose day stamp is yesterday's: the next increment rotates the day in a transaction."""
    repo = FirestoreAccountRepository(db, ACCOUNTS)
    usage = AccountUsageStats(daily_tokens=1234, daily_cost=0.07, daily_reset_at=T0 - timedelta(days=1),
                              monthly_tokens=0, monthly_cost=1.0, monthly_reset_at=T0)
    await repo.create_account(BillingAccount(account_id="acct-1", usage=usage, iam_policy={"u1": "owner"},
                                             created_at=T0, updated_at=T0))
    return repo


async def test_a_day_rotation_under_read_aborts_lands_once():
    db = EvalDb()
    repo = await seeded_account(db)
    for _ in range(3):
        db.raise_on_txn_read(ACCOUNTS, "acct-1", Aborted(CONTENTION))
    await repo.increment_account_usage("acct-1", tokens=10, cost=0.5)
    usage = db.collection(ACCOUNTS).docs["acct-1"]["usage"]
    assert usage["total_requests"] == 1 and usage["total_tokens"] == 10
    assert usage["prev_daily_tokens"] == 1234 and usage["daily_tokens"] == 10


async def test_a_day_rotation_whose_commit_is_overtaken_reads_again_and_lands_once():
    db = EvalDb()
    repo = await seeded_account(db)
    db.interfere_on_txn_read(ACCOUNTS, "acct-1", {"usage.total_requests": 5, "usage.total_tokens": 100},
                             after_read=True)
    await repo.increment_account_usage("acct-1", tokens=10, cost=0.5)
    usage = db.collection(ACCOUNTS).docs["acct-1"]["usage"]
    assert (usage["total_requests"], usage["total_tokens"]) == (6, 110)     # the other writer's 5 and 100 kept


async def test_a_day_rotation_contended_past_the_policy_raises_with_nothing_written():
    db = EvalDb()
    repo = await seeded_account(db)
    for _ in range(10):
        db.raise_on_txn_read(ACCOUNTS, "acct-1", Aborted(CONTENTION))
    before = dict(db.collection(ACCOUNTS).docs["acct-1"]["usage"])
    with pytest.raises(StoreContentionError):
        await repo.increment_account_usage("acct-1", tokens=10, cost=0.5)
    assert db.collection(ACCOUNTS).docs["acct-1"]["usage"] == before


# ------------------------------------------------------------------------------------------- device sessions


def device_session(sid: str = "dev-1") -> DeviceSession:
    return DeviceSession(sid=sid, user_id="user-1", account_id="acct-1", label="phone", platform_hint="phone",
                         auth_kind=SessionAuthKind.GOOGLE, auth_at=T0, created_at=T0, last_seen_at=T0,
                         expires_at=P.absolute_end(T0), refresh_hash="hash-1", purge_after=P.purge_after(T0))


async def test_a_device_session_create_under_read_aborts_is_stored_once():
    db = EvalDb()
    repo = FirestoreDeviceSessionRepository(db, SESSIONS, PASSKEYS)
    for _ in range(2):
        db.raise_on_txn_read(SESSIONS, "dev-1", Aborted(CONTENTION))
    assert await repo.create(device_session()) is True
    assert list(db.collection(SESSIONS).docs) == ["dev-1"]
    assert await repo.create(device_session()) is False        # the answer of a taken sid is unchanged


# ------------------------------------------------------------------------------------------- awaiting answers


async def test_a_number_taken_by_a_concurrent_record_is_not_reused():
    """The meta counter changes between this record's read and its commit: the retry reads the new counter."""
    db = EvalDb()
    log = FirestoreProjectAwaitingAnswers(db, PROJECTS)
    meta = f"{PROJECTS}/u1:garden-shed/project_awaiting_answers_meta"
    draft = AskDraft(asked=Asked.OWNER, question="Which felt for the shed roof?", why="order it this week")
    first = await log.record("u1", "garden-shed", draft, date(2026, 12, 7), T0)
    assert first.entry_id == "A1"
    db.interfere_on_txn_read(meta, "ids", {"next": 5}, after_read=True)
    second = await log.record("u1", "garden-shed", draft, date(2026, 12, 7), T0)
    assert second.entry_id == "A5"
    assert db.collection(meta).docs["ids"] == {"next": 6}
