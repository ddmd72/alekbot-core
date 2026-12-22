"""Contention between the evaluating fake's own transactions (tests/support/firestore_eval.py, module doc): gathered
transactions interleave at their reads, the older one goes first, a landed commit wounds the younger readers (their
next read raises `Aborted`, their commit aborts and the client's decorator re-runs them, five attempts at most), and
transactions on different documents never touch each other. `ABORT_CONTENDING_TRANSACTIONS` switches it off.

The fake-only hooks (`interfere_on_txn_*`, `raise_on_txn_read`) have their own file
(`test_firestore_eval_interference.py`); here every conflict comes from a second real transaction. The conftest
fixture installs the dispatching decorator, so a body is decorated with the plain `firestore.async_transactional`."""
import asyncio

import pytest
from google.api_core.exceptions import Aborted
from google.cloud import firestore

import tests.support.firestore_eval as firestore_eval
from tests.support.firestore_eval import EvalDb


@pytest.fixture
def db():
    db = EvalDb()
    db.collection("c").docs.update({"doc-a": {"n": 0, "g": 1}, "doc-b": {"n": 0, "g": 2}})
    return db


async def _get(tx, col, doc_id):
    return await col.document(doc_id).get(transaction=tx)


async def _query(tx, col, doc_id):
    [snap] = await col.where("g", "==", 1 if doc_id == "doc-a" else 2).get(transaction=tx)
    return snap


async def _get_all(tx, col, doc_id):
    return [s async for s in tx.db.get_all([col.document(doc_id)], transaction=tx)][0]


def increment(db, doc_id="doc-a", read=_get, by=1):
    """A read-modify-write of `n` under the client's decorator; `runs` counts the body's runs."""
    col = db.collection("c")
    runs = []

    @firestore.async_transactional
    async def body(tx):
        runs.append(1)
        snap = await read(tx, col, doc_id)
        tx.update(col.document(doc_id), {"n": snap.to_dict()["n"] + by})
        return snap.to_dict()["n"] + by

    async def call():
        return await body(db.transaction())

    call.runs = runs
    return call


@pytest.mark.parametrize("read", [_get, _query, _get_all])
async def test_two_gathered_read_modify_writes_of_one_document_both_land_and_the_younger_re_runs(db, read):
    first, second = increment(db, read=read), increment(db, read=read)
    assert await asyncio.gather(first(), second()) == [1, 2]
    assert db.collection("c").docs["doc-a"]["n"] == 2                  # no lost update
    assert (len(first.runs), len(second.runs)) == (1, 2)                 # the younger's commit aborted, then re-ran


async def test_contention_past_the_decorators_five_attempts_raises_the_clients_error(db):
    calls = [increment(db) for _ in range(6)]
    results = await asyncio.gather(*(call() for call in calls), return_exceptions=True)
    assert results[:5] == [1, 2, 3, 4, 5]
    assert isinstance(results[5], ValueError) and "5 attempts" in str(results[5])
    assert isinstance(results[5].__cause__, Aborted)
    assert len(calls[5].runs) == 5
    assert db.collection("c").docs["doc-a"]["n"] == 5                  # the loser wrote nothing


async def test_a_read_after_a_contending_commit_raises_aborted_and_the_decorator_does_not_retry_it(db):
    col = db.collection("c")
    older = increment(db)
    older_done = asyncio.Event()
    runs = []

    @firestore.async_transactional
    async def younger(tx):
        runs.append(1)
        await col.document("doc-a").get(transaction=tx)
        await older_done.wait()                                          # the older commits doc-a meanwhile
        await col.document("doc-b").get(transaction=tx)
        tx.update(col.document("doc-b"), {"n": 9})

    async def run_older():
        await older()
        older_done.set()

    _, outcome = await asyncio.gather(run_older(), younger(db.transaction()), return_exceptions=True)
    assert isinstance(outcome, Aborted) and "cross-transaction contention" in str(outcome)
    assert runs == [1]                                                   # a read-side abort is not re-run
    assert col.docs["doc-a"]["n"] == 1 and col.docs["doc-b"]["n"] == 0


async def test_the_older_transaction_commits_first_and_the_younger_re_runs_on_its_result(db):
    col = db.collection("c")
    younger_tried = asyncio.Event()
    older_runs, younger_runs = [], []

    @firestore.async_transactional
    async def older(tx):
        older_runs.append(1)
        snap = await col.document("doc-a").get(transaction=tx)
        await younger_tried.wait()                                       # holds its read while the younger commits
        tx.update(col.document("doc-a"), {"n": snap.to_dict()["n"] + 1})

    @firestore.async_transactional
    async def younger(tx):
        younger_runs.append(1)
        snap = await col.document("doc-a").get(transaction=tx)
        younger_tried.set()
        tx.update(col.document("doc-a"), {"n": snap.to_dict()["n"] * 10})

    await asyncio.gather(older(db.transaction()), younger(db.transaction()))
    assert col.docs["doc-a"]["n"] == 10                                  # (0 + 1) * 10: the older one landed first
    assert len(older_runs) == 1 and len(younger_runs) == 2              # waited while the older held, wounded, re-ran once


async def test_a_gathered_pair_on_two_documents_never_aborts_and_runs_each_body_once(db):
    on_a, on_b = increment(db, "doc-a"), increment(db, "doc-b")
    assert await asyncio.gather(on_a(), on_b()) == [1, 1]
    assert (len(on_a.runs), len(on_b.runs)) == (1, 1)


async def test_switched_off_gathered_transactions_do_not_interleave(db, monkeypatch):
    monkeypatch.setattr(firestore_eval, "ABORT_CONTENDING_TRANSACTIONS", False)
    calls = [increment(db) for _ in range(6)]
    assert await asyncio.gather(*(call() for call in calls)) == [1, 2, 3, 4, 5, 6]
    assert [len(call.runs) for call in calls] == [1] * 6                 # each ran alone: no contention at all


async def test_a_younger_commit_on_a_document_an_older_one_read_waits_and_commits_once(db):
    col = db.collection("c")
    col.docs.update({f"doc-{n}": {"n": n} for n in range(1, 7)})
    older_runs = []

    @firestore.async_transactional
    async def older(tx):
        older_runs.append(1)
        for doc_id in ["doc-a"] + [f"doc-{n}" for n in range(1, 7)]:     # the younger commits while these run
            await col.document(doc_id).get(transaction=tx)
        tx.update(col.document("doc-b"), {"n": 7})

    younger = increment(db)
    _, landed = await asyncio.gather(older(db.transaction()), younger())
    assert landed == 1 and len(younger.runs) == 1 and len(older_runs) == 1     # it waited, it never aborted
    assert col.docs["doc-a"]["n"] == 1 and col.docs["doc-b"]["n"] == 7


async def test_a_wounded_older_transaction_stops_blocking_a_younger_commit(db, monkeypatch):
    monkeypatch.setattr(firestore_eval, "_LOCK_WAIT_S", 0.5)
    col = db.collection("c")
    held, younger_done = asyncio.Event(), asyncio.Event()

    @firestore.async_transactional
    async def oldest(tx):                                                # wounds the middle one through doc-b
        snap = await col.document("doc-b").get(transaction=tx)
        await held.wait()
        tx.update(col.document("doc-b"), {"n": snap.to_dict()["n"] + 1})

    @firestore.async_transactional
    async def middle(tx):                                                # holds doc-a until the younger is done
        await col.document("doc-b").get(transaction=tx)
        await col.document("doc-a").get(transaction=tx)
        held.set()
        await younger_done.wait()
        tx.update(col.document("doc-b"), {"n": 10})

    younger = increment(db)

    async def run_younger():
        try:
            return await younger()
        finally:
            younger_done.set()

    await asyncio.gather(oldest(db.transaction()), middle(db.transaction()), run_younger())
    assert len(younger.runs) == 1 and col.docs["doc-a"]["n"] == 1      # no wait for the wounded one's locks


async def test_a_commit_that_waits_on_a_deadlock_aborts_after_the_bound(db, monkeypatch):
    monkeypatch.setattr(firestore_eval, "_LOCK_WAIT_S", 0.02)
    col = db.collection("c")
    younger_done = asyncio.Event()

    @firestore.async_transactional
    async def older(tx):
        await col.document("doc-a").get(transaction=tx)
        await younger_done.wait()                                        # waits for the younger: a deadlock

    younger = increment(db)

    async def run_younger():
        try:
            return await younger()
        finally:
            younger_done.set()

    _, outcome = await asyncio.gather(older(db.transaction()), run_younger(), return_exceptions=True)
    assert isinstance(outcome, ValueError) and isinstance(outcome.__cause__, Aborted)
    assert "lock wait" in str(outcome.__cause__) and len(younger.runs) == 5
    assert col.docs["doc-a"]["n"] == 0
