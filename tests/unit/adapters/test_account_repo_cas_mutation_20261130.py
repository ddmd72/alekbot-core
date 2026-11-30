"""Kills firestore_account_repo mutant 0a0efec6 (kwarg-drop): `compare_and_set_fields` must read the account INSIDE
its transaction, so a commit landing after that read aborts the write and the re-run compares against the new data."""
import pytest

from tests.unit.adapters.test_account_store_kit import accounts  # noqa: F401  (fixture)


@pytest.mark.h1_only("interfere_on_txn_read: a commit between the transaction's read and its write exists only on the fake")
async def test_cas_reads_the_account_inside_its_transaction(accounts):  # noqa: F811
    await accounts.seed()
    accounts.db.interfere_on_txn_read(
        "eval_domain_accounts_v2", "a1", {"account_defaults.external_tasks_enabled": False}, after_read=True)

    written = await accounts.repo.compare_and_set_fields("a1", {"account_defaults.external_tasks_enabled": (None, True)})

    assert written is False
    assert accounts.docs["a1"]["account_defaults"]["external_tasks_enabled"] is False
