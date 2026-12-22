"""`run_transaction` (`src/utils/firestore_transaction.py`) on the evaluating Firestore fake: contention (an aborted
read, commits aborted past the client's five attempts) is retried in rounds and commits exactly once; contention that
outlasts the policy is a `StoreContentionError` with nothing written; any other error propagates at once. Under the
client's real decorator (a scripted transaction): a commit of unknown outcome whose rollback the server answers with
`Aborted` is never repeated, while plain aborts are. Then the one contract on the stores that use it: a read-time
`Aborted` on the hot document no longer reaches the caller, and a PIN attempt that cannot be recorded raises, never
passes.

The fake aborts a commit when a document it read changed (`interfere_on_txn_read(after_read=True)`) and raises a queued
read error (`raise_on_txn_read`); under concurrent transactions it also aborts contending ones on its own (`ABORT_CONTENDING_TRANSACTIONS` in
`tests/support/firestore_eval.py`), as the real service does. The
policies here pause zero seconds; the pause arithmetic is `retry_async`'s (`src/utils/retry.py`).
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from google.api_core.exceptions import Aborted, DeadlineExceeded, NotFound, RetryError, ServiceUnavailable

from src.adapters.firestore_facts_pin_repo import FirestoreFactsPinRepository
from src.adapters.firestore_invite_code_repo import FirestoreInviteCodeRepository
from src.adapters.firestore_window_counter import FirestoreWindowCounter
from src.domain.exceptions import StoreContentionError
from src.domain.facts_pin_policy import PinOutcome, PinVerdict
from src.domain.invite_code import InviteCode, InviteType, invite_hint, normalise_invite_code
from src.domain.retry_policy import RetryPolicy
from src.domain.secret_digest import keyed_digest
from src.utils import firestore_transaction
from src.utils.firestore_transaction import (CONTENTION_RETRY_POLICY, is_contention, max_contention_pause_s,
                                             run_transaction)
from tests.support.firestore_eval import EvalDb

COL = "eval_hot"
DOC = "doc-a"
T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
CONTENTION = "Aborted due to cross-transaction contention"


def no_pause(retries: int) -> RetryPolicy:
    return RetryPolicy(transient_max_attempts=retries, transient_backoff_base_seconds=0.0, transient_jitter_seconds=0.0)


def seeded() -> EvalDb:
    db = EvalDb()
    db.collection(COL).docs[DOC] = {"count": 0}
    return db


def bump(db: EvalDb):
    """A read-modify-write body: one more on `count`; returns the new count. `body.runs` counts its runs."""
    ref = db.collection(COL).document(DOC)
    runs = []

    async def body(transaction):
        runs.append(1)
        snap = await ref.get(transaction=transaction)
        count = snap.to_dict()["count"] + 1
        transaction.update(ref, {"count": count})
        return count

    body.runs = runs
    return body


# ------------------------------------------------------------------------------------------- the runner


async def test_commits_aborted_past_the_clients_five_attempts_are_retried_and_commit_once():
    db = seeded()
    for n in range(7):      # the first round's five commits abort (the client's ValueError), then two more
        db.interfere_on_txn_read(COL, DOC, {"other": n}, after_read=True)
    body = bump(db)
    assert await run_transaction(db, body, what="test", policy=no_pause(1)) == 1
    assert db.collection(COL).docs[DOC] == {"count": 1, "other": 6}
    assert len(body.runs) == 8


async def test_an_aborted_read_is_retried_and_commits_once():
    db = seeded()
    for _ in range(3):
        db.raise_on_txn_read(COL, DOC, Aborted(CONTENTION))
    body = bump(db)
    assert await run_transaction(db, body, what="test", policy=no_pause(3)) == 1
    assert db.collection(COL).docs[DOC] == {"count": 1}
    assert len(body.runs) == 4


async def test_contention_past_the_policy_raises_with_nothing_written():
    db = seeded()
    for _ in range(10):
        db.raise_on_txn_read(COL, DOC, Aborted(CONTENTION))
    body = bump(db)
    with pytest.raises(StoreContentionError) as raised:
        await run_transaction(db, body, what="test", policy=no_pause(3))
    assert isinstance(raised.value.__cause__, Aborted)
    assert len(body.runs) == 4              # one round and three retries, no more
    assert db.collection(COL).docs[DOC] == {"count": 0}


async def test_an_error_raised_while_an_aborted_round_unwinds_is_contention_too():
    """The client rolls an aborted transaction back; an error of the rollback carries the `Aborted` as its context."""
    db = seeded()
    inner = bump(db)
    calls = []

    async def body(transaction):
        calls.append(1)
        if len(calls) == 1:
            try:
                raise Aborted(CONTENTION)
            except Aborted:
                raise RuntimeError("rollback failed")
        return await inner(transaction)

    assert await run_transaction(db, body, what="test", policy=no_pause(1)) == 1
    assert len(calls) == 2


@pytest.mark.parametrize("error", [NotFound("gone"), RuntimeError("backend down"), ValueError("bad input")])
async def test_any_other_error_propagates_at_once_unchanged(error):
    db = seeded()
    calls = []

    async def body(transaction):
        calls.append(1)
        raise error

    with pytest.raises(type(error)) as raised:
        await run_transaction(db, body, what="test", policy=no_pause(3))
    assert raised.value is error
    assert len(calls) == 1


def test_the_default_policy_gives_up_within_four_seconds_of_pauses():
    assert CONTENTION_RETRY_POLICY.transient_max_attempts == 6
    assert max_contention_pause_s() == pytest.approx(3.75)    # 50 ms doubling six times, plus 100 ms of jitter each


# --------------------------------------------------------------------------- unknown commit outcomes, real decorator

EXPIRED = "The referenced transaction has expired or is no longer valid"


class ScriptedTransaction:
    """The part of the client's `AsyncTransaction` its real decorator drives (`_clean_up`, `_begin`, `_commit`,
    `_rollback`), answering from a script shared by every transaction of one `ScriptedDb`: each commit takes the next
    entry (None commits; a callable raises what it builds), each rollback raises `rollback()` when it is set."""

    _read_only = False
    _max_attempts = 5

    def __init__(self, db: "ScriptedDb") -> None:
        self._db = db
        self._id = None

    def _clean_up(self) -> None:
        self._id = None

    async def _begin(self, retry_id=None) -> None:
        self._id = b"txn-a"

    async def _commit(self) -> None:
        step = self._db.commits.pop(0) if self._db.commits else None
        if step is not None:
            step()
        self._db.committed += 1
        self._id = None

    async def _rollback(self) -> None:
        self._id = None
        if self._db.rollback is not None:
            raise self._db.rollback()


class ScriptedDb:
    def __init__(self, commits=(), rollback=None) -> None:
        self.commits = list(commits)
        self.rollback = rollback
        self.committed = 0

    def transaction(self) -> ScriptedTransaction:
        return ScriptedTransaction(self)


def counted(reads=()):
    """A body that counts its runs; each run first raises the next of `reads` (callables), while any are left."""
    pending = list(reads)
    runs = []

    async def body(transaction):
        runs.append(1)
        if pending:
            pending.pop(0)()
        return "done"

    body.runs = runs
    return body


def deadline_exceeded():
    raise DeadlineExceeded("Deadline Exceeded")


def unavailable_until_the_retry_deadline():
    try:
        raise ServiceUnavailable("unavailable")
    except ServiceUnavailable as exc:
        raise RetryError("Timeout of 60.0s exceeded", exc) from exc


def aborted_commit():
    raise Aborted("Aborted due to cross-transaction contention")


def aborted_read():
    try:
        raise RuntimeError("AioRpcError: ABORTED")      # stands in for the gRPC error the client wraps
    except RuntimeError as exc:
        raise Aborted(CONTENTION) from exc


@pytest.mark.parametrize("commit_error", [deadline_exceeded, unavailable_until_the_retry_deadline],
                         ids=["deadline", "retry-error-over-unavailable"])
async def test_a_commit_of_unknown_outcome_whose_rollback_answers_aborted_is_never_repeated(commit_error):
    """The commit may have been applied; the server then answers the rollback with `Aborted`. Not contention."""
    db = ScriptedDb(commits=[commit_error], rollback=lambda: Aborted(EXPIRED))
    body = counted()
    with pytest.raises(Aborted) as raised:
        await run_transaction(db, body, what="test", policy=no_pause(3))
    assert not isinstance(raised.value, StoreContentionError)
    assert isinstance(raised.value.__context__, (DeadlineExceeded, RetryError))
    assert len(body.runs) == 1


async def test_an_aborted_read_under_the_real_decorator_is_retried_and_commits_once():
    db = ScriptedDb()
    body = counted(reads=[aborted_read])
    assert await run_transaction(db, body, what="test", policy=no_pause(3)) == "done"
    assert len(body.runs) == 2 and db.committed == 1


async def test_commits_aborted_past_the_real_decorators_attempts_are_retried_and_commit_once():
    db = ScriptedDb(commits=[aborted_commit] * 5)
    body = counted()
    assert await run_transaction(db, body, what="test", policy=no_pause(3)) == "done"
    assert len(body.runs) == 6 and db.committed == 1


def test_a_cyclic_chain_is_read_once():
    first, second = ValueError("outer"), Aborted(CONTENTION)
    first.__context__, second.__context__ = second, first
    assert is_contention(first) is True


# ------------------------------------------------------------------------------------------- the stores


PINS, USERS, INVITES, DEDUP = "eval_facts_pin_v1", "eval_domain_users_v2", "eval_invite_codes_v2", "eval_dedup"
PIN_KEY, INVITE_KEY = bytes(range(32)), b"k" * 32
CODE = "ABC-DEF-123"


@pytest.fixture
def quick(monkeypatch):
    """The stores' default policy, with its rounds and no pauses."""
    monkeypatch.setattr(firestore_transaction, "CONTENTION_RETRY_POLICY",
                        no_pause(CONTENTION_RETRY_POLICY.transient_max_attempts))


def pin_digests(code: str):
    return (keyed_digest(PIN_KEY, "facts_pin", f"user-a:{code}"), keyed_digest(PIN_KEY, "duress_pin", f"user-a:{code}"))


async def pin_store(db: EvalDb):
    db.collection(USERS).docs["user-a"] = {"user_id": "user-a", "is_active": True}
    repo = FirestoreFactsPinRepository(db, PINS, USERS)
    assert await repo.set_codes("user-a", pin_digests("0001")[0], pin_digests("0002")[1], T0, replace=False)
    return repo


async def counter_hit(db: EvalDb):
    counter = FirestoreWindowCounter(db, SimpleNamespace(worker_task_dedup_collection=DEDUP))
    doc_id = f"xtrate:calls:usr-1:{int(T0.timestamp()) // 3600 * 3600}"
    db.collection(DEDUP).docs[doc_id] = {"count": 2, "expires_at": T0 + timedelta(hours=2)}
    return DEDUP, doc_id, lambda: counter.increment("calls:usr-1", 3600, T0), 3, \
        lambda: db.collection(DEDUP).docs[doc_id]["count"] == 3


async def pin_check(db: EvalDb):
    repo = await pin_store(db)
    return PINS, "user-a", lambda: repo.check("user-a", *pin_digests("0000"), T0), \
        PinOutcome(PinVerdict.WRONG, attempts_left=4), lambda: db.collection(PINS).docs["user-a"]["wrong_in_row"] == 1


async def invite_claim(db: EvalDb):
    repo = FirestoreInviteCodeRepository(db, SimpleNamespace(domain_invite_codes_collection=INVITES),
                                         digest_key=INVITE_KEY)
    await repo.create(InviteCode(code=CODE, hint=invite_hint(CODE), user_id="usr-owner", account_id="acc-1",
                                 type=InviteType.TEAM_INVITE, expires_at=T0 + timedelta(days=7), created_at=T0))
    doc_id = keyed_digest(INVITE_KEY, "invite", normalise_invite_code(CODE))
    used = InviteCode(code=CODE, user_id="usr-owner", account_id="acc-1", type=InviteType.TEAM_INVITE,
                      expires_at=T0 + timedelta(days=7), created_at=T0, used_at=T0, used_by_user_id="usr-a")
    return INVITES, doc_id, lambda: repo.claim(used), True, \
        lambda: db.collection(INVITES).docs[doc_id]["used_by_user_id"] == "usr-a"


@pytest.mark.parametrize("subject", [counter_hit, pin_check, invite_claim], ids=lambda s: s.__name__)
async def test_an_aborted_read_on_the_hot_document_is_retried_and_the_operation_lands_once(quick, subject):
    db = EvalDb()
    col, doc_id, call, expected, landed_once = await subject(db)
    db.raise_on_txn_read(col, doc_id, Aborted(CONTENTION))
    assert await call() == expected
    assert landed_once()


async def test_a_pin_attempt_that_cannot_be_recorded_raises_and_never_passes(quick):
    db = EvalDb()
    repo = await pin_store(db)
    for _ in range(10):
        db.raise_on_txn_read(PINS, "user-a", Aborted(CONTENTION))
    with pytest.raises(StoreContentionError):
        await repo.check("user-a", *pin_digests("0001"), T0)      # the right PIN: no OK without a recorded attempt
    assert db.collection(PINS).docs["user-a"]["wrong_in_row"] == 0
