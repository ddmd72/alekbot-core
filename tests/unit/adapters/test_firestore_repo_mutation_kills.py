"""Mutation-survivor kills for FirestoreFactRepository: the nearest-neighbour query projects `account_id` only."""
import asyncio

from tests.support.fact_kit import ACC, make_fact
from tests.support.fact_store import INDEXES_FILE, FactStore, embed
from tests.support.redelivery_world import Rendezvous, require


async def test_nearest_projects_exactly_the_account_id_field():
    store = FactStore(indexes=INDEXES_FILE)
    await store.repo.add_fact(make_fact("car"))
    issued = store.db.collection("eval_domain_facts").executed

    assert await store.repo.nearest_fact_ids(ACC, "vector", embed("car"), 5) == ["f-car"]

    selects = [op[1] for op in issued[-1] if op[0] == "select"]
    assert selects == [("account_id",)]


async def test_create_absent_reads_the_stored_ids_inside_the_transaction_so_a_racing_restore_creates_nothing_twice():
    """Two restores of the same fact meet after both read "absent": the read is part of the transaction, so the second
    commit aborts, the body re-runs, sees the first one's document and creates nothing."""
    store = FactStore(indexes=INDEXES_FILE)
    rendezvous = Rendezvous(parties=2)
    document = store.repo.facts_col.document

    def racing_document(doc_id):
        ref = document(doc_id)
        original = ref.get

        async def get(*args, **kwargs):
            snap = await original(*args, **kwargs)
            await rendezvous.arrive()
            return snap
        ref.get = get
        return ref

    store.repo.facts_col.document = racing_document

    async def restore():
        try:
            return await store.repo.create_absent([make_fact("car")])
        finally:
            rendezvous.done()

    results = await asyncio.gather(restore(), restore())
    require(rendezvous.met and not rendezvous.stalled, "both restores read the fact before either committed")
    assert sorted(results) == [[], ["f-car"]]
    assert list(store.docs) == ["f-car"]
