"""The one way a store runs a Firestore read-write transaction on a document that concurrent requests write.

Why this exists: the client's `firestore.async_transactional` retries only an `Aborted` commit, at most five times in a
row with no pause, and lets an `Aborted` raised by a read inside the transaction propagate as it is. Read-write
transactions on the real database take locks, and under contention both happen: a read that loses a lock contest is
aborted ("cross-transaction contention"), and a handful of requests on one hot document can use up five back-to-back
commit attempts. The evaluating fake aborts a contending transaction too (`ABORT_CONTENDING_TRANSACTIONS` in `tests/support/firestore_eval.py`),
so the unit suite shows it as well as the test database.

What it does: `run_transaction(db, body, what=...)` runs `body` under the client decorator, so an aborted commit is
still retried there with the client's retry id (the transaction keeps its place in the lock queue), in rounds driven by
the shared executor `retry_async` (`retry.py`). A round is repeated on a fresh transaction, after an exponential,
jittered pause, only when its error chain (`__cause__` and `__context__`, followed to the end) holds an `Aborted` and no
other Google API error: an `Aborted` read or commit, the client's "Failed to commit transaction in N attempts" (a
`ValueError` raised from an `Aborted`), a rollback refused after such an abort. Then the transaction committed nothing
and the next round reads again.

Why the whole chain: the server also answers `Aborted` ("the referenced transaction has expired or is no longer
valid") to a Commit or a Rollback of a transaction that already committed. When a Commit is applied but the client sees
`DeadlineExceeded`, or a `RetryError` after `ServiceUnavailable`, the decorator rolls back, the rollback answers
`Aborted`, and that `Aborted` carries the unknown-outcome error in its context. Such a chain holds another Google API
error (or a `RetryError`), so it propagates unchanged after one round, as before this helper: a commit whose outcome
this helper cannot see is never repeated by it. Every other error propagates unchanged too.

The hole this helper does not close, in the client library itself: the commit RPC's own retry (gapic, up to 60 s)
re-sends Commit with the same transaction id after `UNAVAILABLE` or `RESOURCE_EXHAUSTED`; when the first send was
applied, the server answers the re-send with `Aborted`, the client's decorator takes it for an aborted commit and
re-runs the body in the same call, and the write can land twice. Nothing in the error reaching this helper shows it.
Closing it needs our own begin, body and commit loop in place of the decorator (a structural choice, not made here).

The bound: `CONTENTION_RETRY_POLICY` allows a fixed number of rounds, so the pauses add up to at most
`max_contention_pause_s()` (3.75 s); then the caller gets `StoreContentionError`, chained to the last contention error.
Contention ends in a defined failure, never in a silent success and never in an unbounded wait; each round's own time
is bounded by the client's RPC timeouts.

The body must be a function of the transaction alone (reads through it, writes buffered on it, no effect outside it):
it may run many times. The decorator is looked up on `google.cloud.firestore` at call time, so the test suite's
evaluating decorator applies. Lives in `utils/` because the stores that use it are top-level adapter modules, which may
not import each other (REQ-ARCH-08).
"""
from typing import Any, Awaitable, Callable, Optional, TypeVar

from google.api_core.exceptions import Aborted, GoogleAPICallError, RetryError
from google.cloud import firestore

from ..domain.exceptions import StoreContentionError
from ..domain.retry_policy import RetryPolicy
from .logger import logger
from .retry import retry_async

T = TypeVar("T")

# Seven rounds (one and six retries), each up to the client's five commit attempts. A hot document here is written by a
# few requests at once (a worker's rate window, one user's PIN record, one invite), whose commits drain in well under a
# second; the pauses (50 ms doubling, plus up to 100 ms of jitter each, which spreads contenders that collided) sum to
# at most 3.75 s, far below the timeouts of the request paths that wait on it (MCP and HTTP clients, the Cabinet).
# Past it the request fails and its caller can try again.
CONTENTION_RETRY_POLICY = RetryPolicy(transient_max_attempts=6, transient_backoff_base_seconds=0.05,
                                      transient_jitter_seconds=0.1)


def max_contention_pause_s(policy: RetryPolicy = CONTENTION_RETRY_POLICY) -> float:
    """The most a contended transaction pauses in total under `policy` before it gives up."""
    retries = policy.transient_max_attempts
    return policy.transient_backoff_base_seconds * (2 ** retries - 1) + retries * policy.transient_jitter_seconds


def is_contention(exc: BaseException) -> bool:
    """The round aborted on contention and committed nothing: its error chain (`__cause__` and `__context__`, every
    link) holds an `Aborted` and no other Google API error or `RetryError`. An `Aborted` over a deadline or an
    unavailable backend may answer a commit that was applied (module doc), so it is not contention."""
    seen = set()
    stack = [exc]
    aborted = False
    while stack:
        link = stack.pop()
        if id(link) in seen:
            continue
        seen.add(id(link))
        if isinstance(link, Aborted):
            aborted = True
        elif isinstance(link, (GoogleAPICallError, RetryError)):
            return False
        stack.extend(nxt for nxt in (link.__cause__, link.__context__) if nxt is not None)
    return aborted


async def run_transaction(db: Any, body: Callable[[Any], Awaitable[T]], *, what: str,
                          policy: Optional[RetryPolicy] = None) -> T:
    """`body`'s result once its transaction commits in `db`. Raises `StoreContentionError` when contention outlasts
    `policy` (default `CONTENTION_RETRY_POLICY`, read at call time), and any other error of a round as it is. `what`
    names the operation in logs (no ids)."""
    rounds = policy or CONTENTION_RETRY_POLICY
    transactional = firestore.async_transactional(body)

    async def round_() -> T:
        try:
            result: T = await transactional(db.transaction())
            return result
        except Exception as exc:
            if is_contention(exc):
                raise StoreContentionError(what) from exc
            logger.warning(f"⚠️ Firestore transaction {what} failed: {type(exc).__name__}")
            raise

    def on_retry(_: BaseException, attempt: int, pause: float) -> None:
        logger.info(f"🔁 Firestore transaction {what}: contended (round {attempt}), again in {pause:.2f}s")

    try:
        return await retry_async(round_, policy=rounds, retryable=(StoreContentionError,), on_retry=on_retry)
    except StoreContentionError:
        logger.error(f"💥 Firestore transaction {what}: still contended after "
                     f"{rounds.transient_max_attempts + 1} rounds; given up")
        raise
