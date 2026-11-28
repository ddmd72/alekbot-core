import base64
import secrets
from typing import Optional
from datetime import datetime, timezone, timedelta

from ..domain.invite_code import InviteCode, InviteType, group_invite_code, invite_hint
from ..ports.iam_port import Role
from ..ports.invite_code_repository import InviteCodeRepository
from ..ports.user_repository import UserRepository
from ..ports.account_repository import AccountRepository
from ..ports.whitelist_repository import WhitelistRepository
from ..utils.logger import logger


# How long past a code's expiry its claimant may still finish an interrupted accept.
_RESUME_GRACE = timedelta(days=1)


class InviteForAnotherEmailError(ValueError):
    """The invite names an email other than the signed-in user's."""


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
        # 128 bits, 26 base32 characters (unpadded), grouped for display; shown once, stored only as a digest.
        plain = base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")
        code = group_invite_code(plain)

        expires_at = datetime.now(timezone.utc) + timedelta(days=self.code_ttl_days)
        
        invite = InviteCode(
            code=code,
            hint=invite_hint(code),
            user_id=user_id,
            account_id=account_id,
            type=invite_type,
            expires_at=expires_at,
            platform=platform,
            role=role,
            email=email,
        )
        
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
        """Generate a code to invite another user to join the team. With `email`, only the user signed in with that
        address may redeem it (`consume_team_invite`)."""
        # Validate role (simple check for MVP)
        if role not in ["OWNER", "MEMBER", "VIEWER"]:
            raise ValueError(f"Invalid role: {role}")

        return await self._create_code(
            user_id, account_id, InviteType.TEAM_INVITE, role=role, email=(email or "").strip() or None
        )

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
                    and datetime.now(timezone.utc) < invite.expires_at + _RESUME_GRACE)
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
        await self.repo.complete(invite)

        logger.info(f"User {new_member_user_id} joined account {invite.account_id} as {invite.role}")
