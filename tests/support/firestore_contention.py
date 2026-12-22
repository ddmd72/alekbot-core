"""Contention that never ends, without its pauses, for store tests over `run_transaction`
(`src/utils/firestore_transaction.py`).

A store whose transaction runs through `run_transaction` retries contention in bounded rounds, pausing between them,
and gives up with `StoreContentionError`, which the store maps to its own error. A test of that give-up injects
contention on every attempt, more than the rounds, and keeps the stores' default number of rounds with zero pauses so
it stays fast. The helper reads the rounds from the policy itself, so a test never re-types the number.
"""
import pytest

from src.domain.retry_policy import RetryPolicy
from src.utils import firestore_transaction
from tests.support.firestore_eval import _MAX_ATTEMPTS

# The commit attempts of one round: the client decorator retries an aborted commit this many times in a row, and so
# does the evaluating fake. A commit-time abort on every attempt of every round takes rounds x COMMIT_ATTEMPTS.
COMMIT_ATTEMPTS = _MAX_ATTEMPTS


def contention_rounds_without_pauses(monkeypatch: pytest.MonkeyPatch) -> int:
    """Patch the stores' default policy to its own number of rounds with no pause between them; return how many rounds
    one `run_transaction` call makes (the first and its retries)."""
    policy = firestore_transaction.CONTENTION_RETRY_POLICY
    monkeypatch.setattr(firestore_transaction, "CONTENTION_RETRY_POLICY",
                        RetryPolicy(transient_max_attempts=policy.transient_max_attempts,
                                    transient_backoff_base_seconds=0.0, transient_jitter_seconds=0.0))
    return policy.transient_max_attempts + 1
