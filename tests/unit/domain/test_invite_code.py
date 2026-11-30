import pytest
from datetime import datetime, timedelta, timezone
from src.domain.invite_code import (ACCEPT_RESUME_GRACE, FINISHED_RETENTION, InviteCode, InviteStatus, InviteType,
                                    normalise_invitee_email, purge_after_complete, purge_after_issue)


class TestInviteCode:
    def test_create_invite_code(self):
        """Test creating a valid InviteCode."""
        code = "ABC-123"
        user_id = "user-1"
        account_id = "acc-1"
        expires_at = datetime.now(timezone.utc) + timedelta(days=7)
        
        invite = InviteCode(
            code=code,
            user_id=user_id,
            account_id=account_id,
            type=InviteType.SELF_LINK,
            expires_at=expires_at,
            platform="slack"
        )
        
        assert invite.code == code
        assert invite.user_id == user_id
        assert invite.type == InviteType.SELF_LINK
        assert invite.is_valid() is True
        assert invite.used_at is None

    def test_invite_code_expiration(self):
        """Test that expired codes are invalid."""
        expired_time = datetime.now(timezone.utc) - timedelta(hours=1)
        invite = InviteCode(
            code="EXPIRED",
            user_id="user-1",
            account_id="acc-1",
            type=InviteType.TEAM_INVITE,
            expires_at=expired_time
        )
        
        assert invite.is_valid() is False

    def test_mark_used(self):
        """Test marking code as used."""
        expires_at = datetime.now(timezone.utc) + timedelta(days=1)
        invite = InviteCode(
            code="VALID",
            user_id="user-1",
            account_id="acc-1",
            type=InviteType.TEAM_INVITE,
            expires_at=expires_at
        )
        
        consumer_id = "new-user-1"
        invite.mark_used(consumer_id)
        
        assert invite.used_at is not None
        assert invite.used_by_user_id == consumer_id
        assert invite.is_valid() is False

    def test_cannot_consume_expired_code(self):
        """Test that consuming an expired code raises ValueError."""
        expired_time = datetime.now(timezone.utc) - timedelta(hours=1)
        invite = InviteCode(
            code="EXPIRED",
            user_id="user-1",
            account_id="acc-1",
            type=InviteType.TEAM_INVITE,
            expires_at=expired_time
        )
        
        with pytest.raises(ValueError, match="Cannot consume invalid or expired code"):
            invite.mark_used("user-2")
            
    def test_cannot_consume_used_code(self):
        """Test that consuming an already used code raises ValueError."""
        expires_at = datetime.now(timezone.utc) + timedelta(days=1)
        invite = InviteCode(
            code="USED",
            user_id="user-1",
            account_id="acc-1",
            type=InviteType.TEAM_INVITE,
            expires_at=expires_at
        )
        
        invite.mark_used("user-2")
        
        with pytest.raises(ValueError, match="Cannot consume invalid or expired code"):
            invite.mark_used("user-3")


# ------------------------------------------------------------------------------- the team-invite lifecycle rules

T0 = datetime(2030, 5, 1, 12, 0, tzinfo=timezone.utc)
TICK = timedelta(microseconds=1)


def _team(**over) -> InviteCode:
    fields = dict(user_id="user-1", account_id="acc-1", type=InviteType.TEAM_INVITE, expires_at=T0 + timedelta(days=7),
                  created_at=T0, email="clara@example.com")
    fields.update(over)
    return InviteCode(**fields)


@pytest.mark.parametrize("raw, expected", [
    ("clara@example.com", "clara@example.com"),
    ("  Clara@Example.COM\n", "clara@example.com"),
    ("hanna@example.org", "hanna@example.org"),
    ("robin@example.net", "robin@example.net"),
    ("c" * 242 + "@example.com", "c" * 242 + "@example.com"),        # 254 characters, the longest accepted
    ("c" * 243 + "@example.com", None),                              # 255
    ("clara@", None),
    ("@example.com", None),
    ("clara example.com", None),
    ("clara@@example.com", None),
    ("clara@example.com@example.org", None),
    ("cla ra@example.com", None),
    ("clara@exam ple.com", None),
    ("clara\t@example.com", None),
    ("clara@example", None),
    ("clara@example.", None),
    ("clara@.example.com", None),
    ("clara@example..com", None),
    ("", None),
    ("   ", None),
    (None, None),
    (42, None),
])
def test_an_invitee_address_is_normalised_or_refused(raw, expected):
    assert normalise_invitee_email(raw) == expected


def test_the_lifecycle_periods():
    assert (ACCEPT_RESUME_GRACE, FINISHED_RETENTION) == (timedelta(days=1), timedelta(days=7))


@pytest.mark.parametrize("over, now, status", [
    ({}, T0 + timedelta(days=7) - TICK, InviteStatus.ACTIVE),
    ({}, T0 + timedelta(days=7), InviteStatus.EXPIRED),
    ({"used_at": T0 + timedelta(days=1)}, T0 + timedelta(days=2), InviteStatus.ACCEPTED),
    ({"used_at": T0 + timedelta(days=1)}, T0 + timedelta(days=30), InviteStatus.ACCEPTED),   # used stays used past expiry
])
def test_the_status_of_an_invite(over, now, status):
    assert _team(**over).status(now) is status


@pytest.mark.parametrize("over, now, listed", [
    ({}, T0, True),
    ({}, T0 + timedelta(days=7) - TICK, True),                                  # active to the last instant
    ({}, T0 + timedelta(days=14) - TICK, True),                                 # expired, inside the retention
    ({}, T0 + timedelta(days=14), False),                                       # expired, retention over
    ({"used_at": T0 + timedelta(days=2)}, T0 + timedelta(days=9) - TICK, True),
    ({"used_at": T0 + timedelta(days=2)}, T0 + timedelta(days=9), False),       # accepted: counted from the accept
], ids=["active", "active-last-instant", "expired-kept", "expired-gone", "accepted-kept", "accepted-gone"])
def test_a_finished_invite_is_listed_for_the_retention_period(over, now, listed):
    assert _team(**over).is_listed(now) is listed


def test_the_purge_times():
    assert purge_after_issue(T0) == T0 + timedelta(days=8)
    assert purge_after_complete(T0) == T0 + timedelta(days=7)


def test_the_handle_is_not_part_of_the_invites_value():
    assert _team(invite_id="a" * 64) == _team(invite_id=None)
