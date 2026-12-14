"""The HTTP face of the external task queue's refusals (EXTERNAL_TASK_QUEUE_RFC §5.5).

`status_for` states the status table of §5.5 for every `TaskRefusal` a worker surface can see. The caller whose
unknown-key guesses are counted (§5.6) is named by `client_address` (`src/domain/client_address.py`).
"""
from .external_task_refusal import TaskRefusal

_STATUS = {
    TaskRefusal.KEY_INVALID: 401,
    TaskRefusal.NOT_ENABLED: 403,
    TaskRefusal.ACCOUNT_LOCKED: 403,
    TaskRefusal.WORKER_REVOKED: 403,
    TaskRefusal.NOT_FOUND: 404,
    TaskRefusal.STALE_LEASE: 409,
    TaskRefusal.LEASE_EXPIRED: 409,
    TaskRefusal.RENEW_CAP: 409,
    TaskRefusal.ALREADY_SUBMITTED: 409,
    TaskRefusal.ALREADY_FINAL: 409,
    TaskRefusal.TOO_LARGE: 413,
    TaskRefusal.INVALID_TEXT: 400,
    TaskRefusal.NO_SUCH_FILE: 404,
    TaskRefusal.FILE_GONE: 410,
    TaskRefusal.LINK_UNAVAILABLE: 503,
}


def status_for(reason: TaskRefusal) -> int:
    """The HTTP status of a refusal. A reason a worker never meets (owner side, registry) is a plain 400."""
    return _STATUS.get(reason, 400)

