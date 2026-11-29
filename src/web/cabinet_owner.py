"""The system owner's gate for the Cabinet's owner-only routes: the internal docs and the administration area
(`cabinet_admin.py`).

The owner is one user id, read by `config/system_owner.owner_user_id()`, the same reader composition uses for
`ConfigAdminService`, so the gate and the service never disagree.

The gate pretends the page does not exist: no owner configured, no live Cabinet session (the one verifier, Bearer
header or cookie), or another user, all answer 404. An account-level role (`BillingAccount.iam_policy` owner) grants
nothing here: only the user id counts.
"""
from functools import wraps
from typing import Callable, Optional

from quart import abort, g

from ..config.system_owner import OWNER_ENV_KEY, owner_user_id  # noqa: F401  (re-exported for the web layer)
from .cabinet_auth import CabinetSessionVerifier


def make_owner_only(verifier: CabinetSessionVerifier,
                    owner_id: Callable[[], Optional[str]] = owner_user_id) -> Callable:
    """The decorator for a route only the system owner may reach. `owner_id` is read on every request. On success
    `g.user_id`, `g.account_id` and `g.session_id` (the session that carries the proof of a step-up) are set."""

    def owner_only(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            owner = owner_id()
            if not owner:
                abort(404)
            identity = await verifier.identify()
            if identity is None or identity.user_id != owner:
                abort(404)
            g.user_id = identity.user_id
            g.account_id = identity.account_id
            g.session_id = identity.sid
            return await func(*args, **kwargs)
        return wrapper

    return owner_only
