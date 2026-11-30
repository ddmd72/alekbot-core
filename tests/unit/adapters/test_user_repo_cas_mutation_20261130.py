"""Kills firestore_user_repo mutant 95f21ba0 (kwarg-drop): `compare_and_set_fields` must read the user INSIDE its
transaction, so a commit landing after that read aborts the write and the re-run compares against the new data."""
import pytest

from tests.unit.adapters.test_user_store_kit import USERS, alex, docs, repo  # noqa: F401  (fixture)


@pytest.mark.h1_only("interfere_on_txn_read: a commit between the transaction's read and its write exists only on the fake")
async def test_cas_reads_the_user_inside_its_transaction(repo):  # noqa: F811
    await repo.create_user(alex())
    repo.db.interfere_on_txn_read(USERS, "u1", {"display_name": "Hanna"}, after_read=True)

    written = await repo.compare_and_set_fields("u1", {"display_name": ("Alex Doe", "Alex")})

    assert written is False
    assert docs(repo)["u1"]["display_name"] == "Hanna"
