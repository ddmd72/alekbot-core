"""Mutation survivors of `firestore_mcp_client_repository` (MUT-D1..D5 range): the query filters really reach the
backend (not only the Python post-filter) and the transactional reads really run inside their transaction.

Kills: 1c4534b0 (user_id filter of `revoke_user_refresh_tokens`), 9d4240c1 / 67319f3d (field and user_id filters of
`_unrevoked`), 1059a4c6 (`transaction=` of `revoke_user_refresh_tokens`), 5fa58bd4 (`transaction=` of `_revoke_matching`).
"""
import pytest

from tests.unit.adapters.test_mcp_client_store_kit import (  # noqa: F401  (store is the kit's fixture)
    NOW, PAST, REFRESH, refresh, sha, store,
)


def _wheres(store) -> list:
    """Every `where` op of every query the store ran on the refresh collection, one set per query."""
    return [{op for op in ops if op[0] == "where"} for ops in store.db.collection(REFRESH).executed]


@pytest.mark.h1_only("executed: the fake's query log")
async def test_revoke_user_tokens_queries_by_user_id(store):
    """Kills 1c4534b0: the user_id equality filter is sent to the backend."""
    await store.repo.save_refresh_token(refresh("rt-a", user_id="usr-1"))
    await store.repo.revoke_user_refresh_tokens("usr-1", NOW)
    assert any(("where", "user_id", "==", "usr-1") in ops for ops in _wheres(store))


@pytest.mark.h1_only("executed: the fake's query log")
async def test_grant_queries_filter_by_user_and_field(store):
    """Kills 9d4240c1 and 67319f3d: `_unrevoked` filters by user_id and by the named field in the backend."""
    await store.repo.save_refresh_token(refresh("rt-a", user_id="usr-1", worker_id="w-1", resource="res-1"))
    await store.repo.list_worker_grants("usr-1", "w-1", NOW)
    await store.repo.list_resource_grants("usr-1", "res-1", NOW)
    wheres = _wheres(store)
    for field, value in (("worker_id", "w-1"), ("resource", "res-1")):
        assert any({("where", "user_id", "==", "usr-1"), ("where", field, "==", value)} <= ops for ops in wheres)


@pytest.mark.h1_only("interfere_on_txn_read: a commit after a transactional read exists only on the fake")
async def test_revoke_refresh_token_reads_inside_its_transaction(store):
    """Kills 95f21ba0 (`transaction=` of `revoke_refresh_token`): a revoke by another transaction after the read aborts this one, whose re-run sees it revoked."""
    await store.repo.save_refresh_token(refresh("rt-a"))
    store.db.interfere_on_txn_read(REFRESH, sha("rt-a"), {"revoked_at": PAST}, after_read=True)
    assert await store.repo.revoke_refresh_token(sha("rt-a")) is False


@pytest.mark.h1_only("interfere_on_txn_query: a commit after a transactional query exists only on the fake")
async def test_revoke_user_tokens_reads_inside_its_transaction(store):
    """Kills 1059a4c6: a commit to a matched token after the query aborts the revoke, whose re-run keeps that change."""
    await store.repo.save_refresh_token(refresh("rt-a", user_id="usr-1"))
    store.db.interfere_on_txn_query(REFRESH, sha("rt-a"), {"scopes": ["changed"]})
    assert await store.repo.revoke_user_refresh_tokens("usr-1", NOW) == 1
    doc = store.db.collection(REFRESH).docs[sha("rt-a")]
    assert doc["scopes"] == ["changed"] and doc["revoked_at"] == NOW


@pytest.mark.h1_only("interfere_on_txn_query: a commit after a transactional query exists only on the fake")
async def test_revoke_matching_reads_inside_its_transaction(store):
    """Kills 5fa58bd4: a commit to a matched token after the query aborts the revoke, whose re-run keeps that change."""
    await store.repo.save_refresh_token(refresh("rt-a", user_id="usr-1", grant_id="g-1"))
    store.db.interfere_on_txn_query(REFRESH, sha("rt-a"), {"scopes": ["changed"]})
    assert await store.repo.revoke_grant("usr-1", "g-1", NOW) == 1
    doc = store.db.collection(REFRESH).docs[sha("rt-a")]
    assert doc["scopes"] == ["changed"] and doc["revoked_at"] == NOW
