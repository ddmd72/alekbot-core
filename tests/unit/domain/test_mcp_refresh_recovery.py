"""`refresh_recovery_refusal`: when a revoked refresh token may be exchanged once more
(decisions/mcp_refresh_reuse_recovery.md). The full chain over the real store: `test_mcp_client_store_kit.py`."""

from datetime import datetime, timedelta, timezone

import pytest

from src.domain.mcp import MCPRefreshToken, RefreshRevocation, refresh_recovery_refusal

NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
LATER = NOW + timedelta(days=30)


def token(token_hash: str, **over) -> MCPRefreshToken:
    fields = dict(token_hash=token_hash, client_id="cli-a", user_id="usr-1", account_id="acc-1",
                  scopes=["user_context"], expires_at=LATER)
    fields.update(over)
    return MCPRefreshToken(**fields)


ROTATED = dict(revoked_at=NOW, replaced_by="h-s", revoked_reason=RefreshRevocation.ROTATED)


@pytest.mark.parametrize("presented,successor,reason", [
    (token("h-r", **ROTATED), token("h-s"), None),
    (token("h-r"), token("h-s"), "not_revoked"),
    (token("h-r", revoked_at=NOW), token("h-s"), "not_rotated"),
    (token("h-r", **{**ROTATED, "expires_at": NOW}), token("h-s"), "expired"),
    (token("h-r", **ROTATED), None, "no_successor"),
    (token("h-r", **ROTATED), token("h-other"), "no_successor"),
    (token("h-r", **ROTATED), token("h-s", client_id="cli-b"), "other_grant"),
    (token("h-r", **ROTATED), token("h-s", user_id="usr-2"), "other_grant"),
    (token("h-r", **ROTATED), token("h-s", account_id="acc-2"), "other_grant"),
    (token("h-r", **ROTATED), token("h-s", revoked_at=NOW, replaced_by="h-t",
                                     revoked_reason=RefreshRevocation.ROTATED), "successor_used"),
    (token("h-r", **ROTATED), token("h-s", revoked_at=NOW), "successor_revoked"),
    (token("h-r", **ROTATED), token("h-s", revoked_at=NOW,
                                     revoked_reason=RefreshRevocation.SUPERSEDED_BY_RECOVERY), "successor_revoked"),
    (token("h-r", **ROTATED), token("h-s", expires_at=NOW), "successor_expired"),
])
def test_a_revoked_token_is_recoverable_only_while_its_successor_is_unused(presented, successor, reason):
    assert refresh_recovery_refusal(presented, successor, NOW) == reason
