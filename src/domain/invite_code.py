from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional


CODE_LENGTH = 26   # 16 random bytes (128 bits) as unpadded base32
GROUP_SIZES = (5, 5, 5, 5, 6)
HINT_LENGTH = 4
MAX_EMAIL_LENGTH = 254
# How long past a code's expiry its claimant may still finish an interrupted accept.
ACCEPT_RESUME_GRACE = timedelta(days=1)
# How long a finished invite (accepted or expired) stays in the owner's list, and its record in storage.
FINISHED_RETENTION = timedelta(days=7)


def normalise_invitee_email(raw: object) -> Optional[str]:
    """The stripped, lowercased address when it is plausible, else None: one `@`, a local part and a domain of at least
    two non-empty dot-separated labels, no whitespace, at most MAX_EMAIL_LENGTH characters."""
    if not isinstance(raw, str):
        return None
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or email.count("@") != 1 or any(ch.isspace() for ch in email):
        return None
    local, _, domain = email.partition("@")
    labels = domain.split(".")
    if not local or len(labels) < 2 or not all(labels):
        return None
    return email


def purge_after_issue(expires_at: datetime) -> datetime:
    """When storage may drop an invite that is never completed: past the resume grace and the list retention."""
    return expires_at + ACCEPT_RESUME_GRACE + FINISHED_RETENTION


def purge_after_complete(completed_at: datetime) -> datetime:
    """When storage may drop an invite whose accept finished."""
    return completed_at + FINISHED_RETENTION


def normalise_invite_code(raw: str) -> str:
    """The form every digest is taken over: upper case, no spaces, no dashes (typed input varies in all three)."""
    return "".join(ch for ch in raw.upper() if not ch.isspace() and ch != "-")


def group_invite_code(code: str) -> str:
    """The display form, e.g. XXXXX-XXXXX-XXXXX-XXXXX-XXXXXX; a code of another length is returned normalised."""
    plain = normalise_invite_code(code)
    if len(plain) != sum(GROUP_SIZES):
        return plain
    parts, start = [], 0
    for size in GROUP_SIZES:
        parts.append(plain[start:start + size])
        start += size
    return "-".join(parts)


def invite_hint(code: str) -> str:
    """The non-secret tail of a code (its last 4 normalised characters) that the list shows."""
    return normalise_invite_code(code)[-HINT_LENGTH:]


class InviteType(str, Enum):
    SELF_LINK = "self_link"      # Link platform to YOUR account
    TEAM_INVITE = "team_invite"  # Invite another OAuth user to YOUR account


class InviteStatus(str, Enum):
    ACTIVE = "active"        # unused and not expired: its code can be redeemed
    ACCEPTED = "accepted"    # claimed by its invitee
    EXPIRED = "expired"      # unused past its expiry


@dataclass
class InviteCode:
    """
    Represents a secure, time-limited code for linking identities or joining teams.
    """
    user_id: str               # The user who created this code (Owner)
    account_id: str            # The account this code is tied to
    type: InviteType           # SELF_LINK or TEAM_INVITE
    expires_at: datetime       # Expiration timestamp (UTC)
    # The raw code exists in memory only: at creation and on a lookup by the presented value. Never stored.
    code: Optional[str] = None
    hint: Optional[str] = None  # Last 4 characters of the normalised code; the only part a list shows
    platform: Optional[str] = None  # Target platform (only for SELF_LINK)
    role: str = "MEMBER"       # Target role (only for TEAM_INVITE)
    # The invitee's email (TEAM_INVITE): only the user signed in with it may redeem the code (compared without case).
    # None on invites stored before the field existed: those keep working for any whitelisted user.
    email: Optional[str] = None

    used_at: Optional[datetime] = None  # When the code was consumed
    used_by_user_id: Optional[str] = None  # Who consumed the code
    # When the accept the claim was made for finished (membership and move written); unset, its claimant may resume it.
    completed_at: Optional[datetime] = None
    # When the storage TTL policy may delete the record (purge_after_issue, then purge_after_complete); None on invites
    # stored before the field existed, which are never purged.
    purge_after: Optional[datetime] = None
    # A non-secret handle the owner's list and routes address the invite by; it cannot redeem the code. Set by the
    # repository; not part of the invite's value.
    invite_id: Optional[str] = field(default=None, compare=False)

    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def is_valid(self) -> bool:
        """Check if code is unused and not expired."""
        now = datetime.now(timezone.utc)
        return self.used_at is None and now < self.expires_at

    def status(self, now: datetime) -> InviteStatus:
        if self.used_at is not None:
            return InviteStatus.ACCEPTED
        return InviteStatus.ACTIVE if now < self.expires_at else InviteStatus.EXPIRED

    def is_listed(self, now: datetime) -> bool:
        """Whether the owner's list shows it: an active invite always, a finished one for FINISHED_RETENTION after it
        was accepted or expired."""
        if self.used_at is not None:
            return now < self.used_at + FINISHED_RETENTION
        return now < self.expires_at + FINISHED_RETENTION

    def mark_used(self, user_id: str) -> None:
        """Mark the code as used by specific user."""
        if not self.is_valid():
            raise ValueError("Cannot consume invalid or expired code")
        
        self.used_at = datetime.now(timezone.utc)
        self.used_by_user_id = user_id
