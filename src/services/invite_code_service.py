import base64
import secrets
from typing import List, Optional
from datetime import datetime, timezone, timedelta

from ..domain.invite_code import (ACCEPT_RESUME_GRACE, InviteCode, InviteStatus, InviteType, group_invite_code,
                                  invite_hint, normalise_invitee_email, purge_after_complete, purge_after_issue)
from ..ports.iam_port import Role
from ..ports.invite_code_repository import InviteCodeRepository
from ..ports.user_repository import UserRepository
from ..ports.account_repository import AccountRepository
from ..ports.whitelist_repository import WhitelistRepository
from ..utils.logger import logger


_TEAM_ROLES = ("OWNER", "MEMBER", "VIEWER")


class InviteForAnotherEmailError(ValueError):
    """The invite names an email other than the signed-in user's."""


class InvalidInviteEmailError(ValueError):
    """The invitee's address is not a plausible email address."""


class InviteEmailNotWhitelistedError(ValueError):
    """The whitelist does not allow the invitee's address; nothing adds it there from an invite."""


class InviteExistsError(ValueError):
    """The creator already holds an active team invite for this address."""


class InviteCodeService:
    """
    Service for managing invite codes (generation, validation, consumption).
    
    Updated (2026-02-05): Added whitelist enforcement for Team Invites.
    """

    def __init__(
        self,
        invite_repo: InviteCodeRepository,
        user_repo: UserRepository,
        account_repo: AccountRepository,
        whitelist_repo: WhitelistRepository,
        code_ttl_days: int = 7
    ):
        self.repo = invite_repo
        self.user_repo = user_repo
        self.account_repo = account_repo
        self.whitelist_repo = whitelist_repo
        self.code_ttl_days = code_ttl_days

    def _new_invite(
        self,
        user_id: str,
        account_id: str,
        invite_type: InviteType,
        platform: Optional[str] = None,
        role: str = "MEMBER",
        email: Optional[str] = None,
    ) -> InviteCode:
        """A new invite with a fresh code and expiry, not yet stored."""
        # 128 bits, 26 base32 characters (unpadded), grouped for display; shown once, stored only as a digest.
        plain = base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")
        code = group_invite_code(plain)
        expires_at = datetime.now(timezone.utc) + timedelta(days=self.code_ttl_days)
        return InviteCode(
            code=code,
            hint=invite_hint(code),
            user_id=user_id,
            account_id=account_id,
            type=invite_type,
            expires_at=expires_at,
            platform=platform,
            role=role,
            email=email,
            purge_after=purge_after_issue(expires_at),
        )

    async def _create_code(
        self,
        user_id: str,
        account_id: str,
        invite_type: InviteType,
        platform: Optional[str] = None,
        role: str = "MEMBER",
        email: Optional[str] = None,
    ) -> InviteCode:
        """Internal helper to create and save an invite code."""
        invite = self._new_invite(user_id, account_id, invite_type, platform=platform, role=role, email=email)
        await self.repo.create(invite)
        logger.info(f"Generated {invite_type.value} code for user {user_id}")
        return invite

    async def generate_self_link(self, user_id: str, account_id: str, platform: str) -> InviteCode:
        """Generate a code to link a platform (Slack, etc) to the user's account."""
        if not platform:
            raise ValueError("Platform is required for self-link")
            
        return await self._create_code(
            user_id, account_id, InviteType.SELF_LINK, platform=platform
        )

    async def generate_team_invite(self, user_id: str, account_id: str, role: str = "MEMBER",
                                   email: Optional[str] = None) -> InviteCode:
        """Generate a code to invite the user signed in with `email` to join the team (`consume_team_invite`).

        Refused: an unknown role (ValueError), an implausible address (InvalidInviteEmailError), one the whitelist
        does not allow (InviteEmailNotWhitelistedError), one this creator already holds an active invite for in this
        account (InviteExistsError).
        """
        invitee = await self._checked_invitee(role, email)
        await self._refuse_active_duplicate(user_id, account_id, invitee)
        return await self._create_code(user_id, account_id, InviteType.TEAM_INVITE, role=role, email=invitee)

    async def list_team_invites(self, user_id: str, account_id: str) -> List[InviteCode]:
        """The creator's team invites in this account that the list shows (InviteCode.is_listed), newest first."""
        now = datetime.now(timezone.utc)
        listed = [i for i in await self._team_invites(user_id, account_id) if i.is_listed(now)]
        return sorted(listed, key=lambda i: i.created_at, reverse=True)

    async def revoke_team_invite(self, user_id: str, account_id: str, invite_id: str) -> bool:
        """Delete the creator's unused invite; False when there is none to delete (absent, used, another's)."""
        revoked = await self.repo.delete_unused(invite_id, user_id, account_id)
        logger.info(f"[InviteCodeService] Revoke by {user_id}: {'deleted' if revoked else 'nothing to delete'}")
        return revoked

    async def regenerate_team_invite(self, user_id: str, account_id: str, invite_id: str) -> Optional[InviteCode]:
        """Replace the creator's unused invite (active or expired) with a new code for the same address and role and
        a fresh expiry, in one repository transaction. None when there is none to replace; the generate refusals
        (role, address, whitelist, another active invite for the address) are raised before anything is written."""
        old = await self.repo.get_by_id(invite_id)
        if (old is None or old.type != InviteType.TEAM_INVITE or old.user_id != user_id
                or old.account_id != account_id or old.used_at is not None):
            return None
        invitee = await self._checked_invitee(old.role, old.email)
        await self._refuse_active_duplicate(user_id, account_id, invitee, replacing=invite_id)
        new = self._new_invite(user_id, account_id, InviteType.TEAM_INVITE, role=old.role, email=invitee)
        if not await self.repo.replace_unused(invite_id, user_id, account_id, new):
            return None
        logger.info(f"Regenerated a team invite for user {user_id}")
        return new

    async def _refuse_active_duplicate(self, user_id: str, account_id: str, invitee: str,
                                       replacing: Optional[str] = None) -> None:
        """InviteExistsError when the creator holds another active invite for `invitee` in the account. A read before
        the write by decision: two simultaneous creates may both pass (decisions/team_invite_lifecycle.md)."""
        now = datetime.now(timezone.utc)
        for held in await self._team_invites(user_id, account_id):
            if (held.invite_id != replacing and held.status(now) is InviteStatus.ACTIVE
                    and normalise_invitee_email(held.email) == invitee):
                raise InviteExistsError("An active invite for this address exists")

    async def _checked_invitee(self, role: str, email: Optional[str]) -> str:
        """The normalised invitee address, once role, address and whitelist pass."""
        if role not in _TEAM_ROLES:
            raise ValueError(f"Invalid role: {role}")
        invitee = normalise_invitee_email(email)
        if invitee is None:
            raise InvalidInviteEmailError("Not a plausible email address")
        if not (await self.whitelist_repo.get_whitelist()).is_allowed(invitee):
            logger.warning("⛔ [InviteCodeService] Invitee address not in the whitelist; invite not created")
            raise InviteEmailNotWhitelistedError("The whitelist does not allow this address")
        return invitee

    async def _team_invites(self, user_id: str, account_id: str) -> List[InviteCode]:
        return [i for i in await self.repo.list_by_user(user_id)
                if i.type == InviteType.TEAM_INVITE and i.account_id == account_id]

    async def validate_code(self, code: str) -> InviteCode:
        """Validate if a code exists and is active."""
        invite = await self.repo.get_by_code(code)
        if not invite:
            raise ValueError("Invalid invite code")
            
        if not invite.is_valid():
            raise ValueError("Invite code expired or already used")
            
        return invite

    async def consume_team_invite(self, code: str, new_member_user_id: str) -> None:
        """
        Consume a team invite code to join a user to an account.

        The writes run claim, membership, the user's move, then the code's completion stamp. A failure after the
        claim leaves the code claimed by this user and not completed: the same user's retry with the same code
        finishes the accept (each write repeats harmlessly) until a day past the code's expiry; anyone else is
        refused. A completed code is refused to everyone, its claimant included, wherever that user is now; so is an
        unstamped one past that day (codes claimed before the stamp existed carry none).
        """
        logger.info(f"User {new_member_user_id} attempting to consume an invite")
        
        # 1. Validate code
        invite = await self.repo.get_by_code(code)
        if not invite:
            raise ValueError("Invalid invite code")
        resuming = (invite.used_at is not None and invite.completed_at is None
                    and invite.used_by_user_id == new_member_user_id
                    and datetime.now(timezone.utc) < invite.expires_at + ACCEPT_RESUME_GRACE)
        if not resuming and not invite.is_valid():
            raise ValueError("Invite code expired or already used")
        
        if invite.type != InviteType.TEAM_INVITE:
            raise ValueError("This code is not for team invites")
            
        # Prevent self-invite (if user is already in this account)
        # We need to fetch the user to check their current account
        new_member = await self.user_repo.get_user(new_member_user_id)
        if not new_member:
            raise ValueError(f"User {new_member_user_id} not found")
            
        if new_member.account_id == invite.account_id and not resuming:
            raise ValueError("User is already a member of this account")

        # An invite names its invitee's email: only the user signed in with it redeems the code (case aside). An invite
        # without the field names no invitee.
        if invite.email and (new_member.email or "").strip().casefold() != invite.email.strip().casefold():
            logger.warning(f"⛔ [InviteCodeService] Invite names another email; {new_member_user_id} not joined")
            raise InviteForAnotherEmailError("This invite is for another email address")

        # 2. WHITELIST CHECK (NEW - 2026-02-05)
        # Enforce: ONLY whitelisted emails can join teams
        whitelist = await self.whitelist_repo.get_whitelist()
        
        if not whitelist.is_allowed(new_member.email):
            logger.warning(
                f"⛔ [InviteCodeService] User {new_member.email} NOT in whitelist "
                f"- team invite rejected"
            )
            raise ValueError(
                f"Your email ({new_member.email}) is not authorized to join teams. "
                "Contact admin for access."
            )
        
        logger.info(f"✅ [InviteCodeService] Whitelist check passed for {new_member.email}")

        # 3. Get Owner Account
        account = await self.account_repo.get_account(invite.account_id)
        if not account:
            raise ValueError(f"Target account {invite.account_id} not found")

        # The invite keeps its role uppercase ("OWNER"/"MEMBER"/"VIEWER"); iam_policy holds the Role value
        # (lowercase), which every access check compares. Resolved before anything is written.
        iam_role = Role(invite.role.lower()).value

        # Claim the code before anything is written: of concurrent consumers exactly one passes, the others join
        # nothing. A resumed accept holds its claim already.
        if resuming:
            logger.info(f"[InviteCodeService] Resuming the accept of {new_member_user_id}, whose code is already claimed")
        else:
            invite.mark_used(new_member_user_id)
            if not await self.repo.claim(invite):
                logger.warning(f"⛔ [InviteCodeService] Invite already used; {new_member_user_id} not joined")
                raise ValueError("Invite code expired or already used")

        # The membership before the move: a user moved into the account always holds a role there.
        await self.account_repo.set_member_role(invite.account_id, new_member_user_id, iam_role)

        # Note: In MVP we overwrite the user's account.
        # If user had their own account with data, that data becomes "orphaned" or inaccessible
        # unless we migrate it. For MVP, we assume joining a team switches context.
        new_member.account_id = invite.account_id
        # Field-level: a concurrent change of another field (a language switch, a Cabinet setting) is kept.
        await self.user_repo.update_user_fields(new_member, ("account_id",))

        # Written last and durable: once stamped, the code resumes nothing, whatever account the user is in later.
        invite.completed_at = datetime.now(timezone.utc)
        invite.purge_after = purge_after_complete(invite.completed_at)
        await self.repo.complete(invite)

        logger.info(f"User {new_member_user_id} joined account {invite.account_id} as {invite.role}")
