import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone, timedelta

from src.services.invite_code_service import (InvalidInviteEmailError, InviteCodeService, InviteEmailNotWhitelistedError,
                                              InviteExistsError)
from src.domain.invite_code import InviteCode, InviteStatus, InviteType
from src.domain.user import UserProfile
from src.domain.whitelist import WhitelistEntry
from src.domain.billing import BillingAccount
from tests.unit.adapters.test_invite_code_store_kit import OWNER, OWNER_ACC, WHITELIST, InviteStore, invite, key


@pytest.fixture
def mock_invite_repo():
    repo = AsyncMock()
    repo.create = AsyncMock(side_effect=lambda x: x)
    repo.update = AsyncMock(side_effect=lambda x: x)
    repo.claim = AsyncMock(return_value=True)
    return repo

@pytest.fixture
def mock_user_repo():
    repo = AsyncMock()
    repo.update_user_fields = AsyncMock(side_effect=lambda x, fields: x)
    return repo

@pytest.fixture
def mock_account_repo():
    repo = AsyncMock()
    repo.update_account = AsyncMock(side_effect=lambda x: x)
    return repo

@pytest.fixture
def mock_whitelist_repo():
    return AsyncMock()

@pytest.fixture
def service(mock_invite_repo, mock_user_repo, mock_account_repo, mock_whitelist_repo):
    return InviteCodeService(mock_invite_repo, mock_user_repo, mock_account_repo, mock_whitelist_repo)

@pytest.mark.asyncio
async def test_generate_self_link(service, mock_invite_repo):
    code = await service.generate_self_link("u1", "a1", "slack")
    
    assert code.type == InviteType.SELF_LINK
    assert code.platform == "slack"
    assert code.user_id == "u1"
    mock_invite_repo.create.assert_called_once()
    created = mock_invite_repo.create.call_args[0][0]
    assert created.user_id == "u1"
    assert created.account_id == "a1"
    assert created.platform == "slack"

@pytest.mark.asyncio
async def test_generate_team_invite(service, mock_invite_repo, mock_whitelist_repo):
    mock_invite_repo.list_by_user.return_value = []
    mock_whitelist_repo.get_whitelist.return_value = WhitelistEntry(allowed_emails={"colleague@example.com"},
                                                                    allowed_domains=set())
    code = await service.generate_team_invite("u1", "a1", "MEMBER", email="colleague@example.com")
    
    assert code.type == InviteType.TEAM_INVITE
    assert code.role == "MEMBER"
    mock_invite_repo.create.assert_called_once()
    created = mock_invite_repo.create.call_args[0][0]
    assert created.user_id == "u1"
    assert created.account_id == "a1"
    assert created.role == "MEMBER"

@pytest.mark.asyncio
async def test_validate_code_valid(service, mock_invite_repo):
    invite = InviteCode(
        code="ABC", user_id="u1", account_id="a1", type=InviteType.SELF_LINK,
        expires_at=datetime.now(timezone.utc) + timedelta(days=1)
    )
    mock_invite_repo.get_by_code.return_value = invite
    
    result = await service.validate_code("ABC")
    assert result == invite

@pytest.mark.asyncio
async def test_validate_code_invalid(service, mock_invite_repo):
    mock_invite_repo.get_by_code.return_value = None
    
    with pytest.raises(ValueError, match="Invalid invite code"):
        await service.validate_code("ABC")

@pytest.mark.asyncio
async def test_consume_team_invite_success(service, mock_invite_repo, mock_user_repo, mock_account_repo):
    # Setup Invite
    invite = InviteCode(
        code="INV-123", user_id="owner", account_id="acc-target", 
        type=InviteType.TEAM_INVITE, role="MEMBER",
        expires_at=datetime.now(timezone.utc) + timedelta(days=1)
    )
    mock_invite_repo.get_by_code.return_value = invite
    
    # Setup User (New Member)
    user = UserProfile(user_id="new-member", account_id="acc-old")
    mock_user_repo.get_user.return_value = user
    
    # Setup Account (Target)
    account = BillingAccount(account_id="acc-target", iam_policy={"owner": "OWNER"})
    mock_account_repo.get_account.return_value = account
    
    # Execute
    await service.consume_team_invite("INV-123", "new-member")
    
    # Verify User Updated: only its account field, never a whole-profile rewrite
    mock_user_repo.update_user_fields.assert_called_once()
    updated_user, fields = mock_user_repo.update_user_fields.call_args[0]
    assert updated_user.account_id == "acc-target"
    assert tuple(fields) == ("account_id",)
    mock_user_repo.create_user.assert_not_called()
    
    # Verify Account IAM Updated: the one member entry by its field path, never a whole-map rewrite
    mock_account_repo.set_member_role.assert_called_once_with(
        "acc-target", "new-member", "member"                        # the Role value every access check compares
    )
    mock_account_repo.update_account.assert_not_called()
    
    # Verify Invite Marked Used (one-shot claim, not a blind update)
    mock_invite_repo.claim.assert_called_once()
    updated_invite = mock_invite_repo.claim.call_args[0][0]
    assert updated_invite.used_by_user_id == "new-member"
    mock_invite_repo.update.assert_not_called()

@pytest.mark.asyncio
async def test_consume_team_invite_already_member(service, mock_invite_repo, mock_user_repo):
    invite = InviteCode(
        code="INV-123", user_id="owner", account_id="acc-target", 
        type=InviteType.TEAM_INVITE,
        expires_at=datetime.now(timezone.utc) + timedelta(days=1)
    )
    mock_invite_repo.get_by_code.return_value = invite
    
    user = UserProfile(user_id="member", account_id="acc-target") # Already in account
    mock_user_repo.get_user.return_value = user
    
    with pytest.raises(ValueError, match="User is already a member"):
        await service.consume_team_invite("INV-123", "member")


# ---------------------------------------------------------------- the team-invite lifecycle, over the invite kit's world
# The real service over the real Firestore repositories on the evaluating fake (tests/unit/adapters/
# test_invite_code_store_kit.py builds them); the assertions are on the stored records.


async def _clara_joins_later(world) -> None:
    """The owner's account, and usr-new signed in as clara@example.com in an account of its own."""
    await world.accounts.create_account(BillingAccount(account_id=OWNER_ACC, iam_policy={OWNER: "OWNER"}))
    await world.accounts.create_account(BillingAccount(account_id="acc-usr-new", iam_policy={"usr-new": "OWNER"}))
    await world.users.create_user(UserProfile(user_id="usr-new", email="clara@example.com", account_id="acc-usr-new"))


@pytest.fixture
def world(kit_db):
    store = InviteStore(kit_db)
    store.db.collection(WHITELIST).docs["config"] = {"allowed_emails": ["clara@example.com", "robin@example.net"],
                                                    "allowed_domains": ["example.org"]}
    return store


async def test_a_team_invite_stores_the_normalised_address_and_a_purge_time_past_grace_and_retention(world):
    inv = await world.service.generate_team_invite(OWNER, OWNER_ACC, "VIEWER", email="  Clara@Example.com ")
    doc = world.docs[key(inv.code)]
    assert (doc["email"], doc["role"]) == ("clara@example.com", "VIEWER")
    assert doc["purge_after"] == doc["expires_at"] + timedelta(days=8)
    assert inv.invite_id == key(inv.code)


async def test_a_domain_on_the_whitelist_is_enough(world):
    inv = await world.service.generate_team_invite(OWNER, OWNER_ACC, email="hanna@example.org")
    assert world.docs[key(inv.code)]["email"] == "hanna@example.org"


@pytest.mark.parametrize("email, error", [
    ("clara@", InvalidInviteEmailError), ("clara example.com", InvalidInviteEmailError), (None, InvalidInviteEmailError),
    ("colleague@example.com", InviteEmailNotWhitelistedError), ("user@example.invalid", InviteEmailNotWhitelistedError),
])
async def test_an_implausible_or_unlisted_address_is_refused_and_nothing_is_stored(world, email, error):
    with pytest.raises(error):
        await world.service.generate_team_invite(OWNER, OWNER_ACC, email=email)
    assert world.docs == {}
    assert world.db.collection(WHITELIST).docs["config"]["allowed_emails"] == ["clara@example.com", "robin@example.net"]


async def test_a_second_active_invite_for_the_same_address_is_refused(world):
    await world.service.generate_team_invite(OWNER, OWNER_ACC, email="clara@example.com")
    with pytest.raises(InviteExistsError):
        await world.service.generate_team_invite(OWNER, OWNER_ACC, "VIEWER", email="CLARA@example.com")
    assert len(world.docs) == 1


@pytest.mark.parametrize("held", [
    dict(email="clara@example.com", expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)),
    dict(email="clara@example.com", used_at=datetime.now(timezone.utc), used_by_user_id="usr-2"),
    dict(email="robin@example.net"),
    dict(email="clara@example.com", account_id="acc-other"),
    dict(email="clara@example.com", user_id="usr-other"),
], ids=["expired", "accepted", "another-address", "another-account", "another-creator"])
async def test_a_finished_or_unrelated_invite_does_not_block_a_new_one(world, held):
    await world.repo.create(invite(**held))
    await world.service.generate_team_invite(OWNER, OWNER_ACC, email="clara@example.com")
    assert len(world.docs) == 2


async def test_the_list_shows_the_creators_team_invites_in_the_account_newest_first_within_retention(world):
    now = datetime.now(timezone.utc)
    await world.repo.create(invite("AAA-AAA-AAA", created_at=now - timedelta(days=1)))
    await world.repo.create(invite("BBB-BBB-BBB", created_at=now))
    await world.repo.create(invite("CCC-CCC-CCC", created_at=now - timedelta(days=13),
                                   expires_at=now - timedelta(days=6)))                                # expired, kept
    await world.repo.create(invite("DDD-DDD-DDD", expires_at=now - timedelta(days=8)))                # expired, gone
    await world.repo.create(invite("EEE-EEE-EEE", used_at=now - timedelta(days=8), used_by_user_id="u"))  # gone
    await world.repo.create(invite("FFF-FFF-FFF", account_id="acc-other"))
    await world.repo.create(invite("GGG-GGG-GGG", type=InviteType.SELF_LINK, platform="slack"))
    listed = await world.service.list_team_invites(OWNER, OWNER_ACC)
    assert [i.invite_id for i in listed] == [key("BBB-BBB-BBB"), key("AAA-AAA-AAA"), key("CCC-CCC-CCC")]
    assert [i.status(now) for i in listed] == [InviteStatus.ACTIVE, InviteStatus.ACTIVE, InviteStatus.EXPIRED]


async def test_revoke_deletes_the_unused_invite_and_its_code_no_longer_joins(world):
    await _clara_joins_later(world)
    inv = await world.service.generate_team_invite(OWNER, OWNER_ACC, email="clara@example.com")
    assert await world.service.revoke_team_invite(OWNER, OWNER_ACC, inv.invite_id) is True
    assert world.docs == {}
    with pytest.raises(ValueError, match="Invalid invite code"):
        await world.service.consume_team_invite(inv.code, "usr-new")
    assert (await world.users.get_user("usr-new")).account_id == "acc-usr-new"


@pytest.mark.parametrize("over, user_id, account_id", [
    (dict(used_at=datetime.now(timezone.utc), used_by_user_id="usr-2"), OWNER, OWNER_ACC),
    ({}, "usr-other", OWNER_ACC),
    ({}, OWNER, "acc-other"),
], ids=["used", "another-creator", "another-account"])
async def test_revoke_of_a_used_or_foreign_invite_is_false_and_keeps_it(world, over, user_id, account_id):
    await world.repo.create(invite(email="clara@example.com", **over))
    assert await world.service.revoke_team_invite(user_id, account_id, key()) is False
    assert list(world.docs) == [key()]


@pytest.mark.parametrize("expires_in", [timedelta(days=3), timedelta(days=-2)], ids=["active", "expired"])
async def test_regenerate_replaces_an_unused_invite_with_a_new_code_for_the_same_address_and_role(world, expires_in):
    await world.repo.create(invite(email="clara@example.com", role="VIEWER",
                                   expires_at=datetime.now(timezone.utc) + expires_in))
    new = await world.service.regenerate_team_invite(OWNER, OWNER_ACC, key())
    assert key() not in world.docs and list(world.docs) == [key(new.code)]
    doc = world.docs[key(new.code)]
    assert (doc["email"], doc["role"], doc["user_id"], doc["account_id"]) == (
        "clara@example.com", "VIEWER", OWNER, OWNER_ACC)
    assert doc["expires_at"] > datetime.now(timezone.utc) + timedelta(days=6)
    assert new.invite_id == key(new.code) and new.code


@pytest.mark.parametrize("over, user_id, account_id", [
    (dict(used_at=datetime.now(timezone.utc), used_by_user_id="usr-2"), OWNER, OWNER_ACC),
    ({}, "usr-other", OWNER_ACC),
    ({}, OWNER, "acc-other"),
    (dict(type=InviteType.SELF_LINK, platform="slack"), OWNER, OWNER_ACC),
], ids=["used", "another-creator", "another-account", "self-link"])
async def test_regenerate_of_a_used_or_foreign_invite_creates_nothing(world, over, user_id, account_id):
    await world.repo.create(invite(email="clara@example.com", **over))
    before = {k: dict(v) for k, v in world.docs.items()}
    assert await world.service.regenerate_team_invite(user_id, account_id, key()) is None
    assert world.docs == before


async def test_regenerate_of_an_absent_handle_is_none(world):
    assert await world.service.regenerate_team_invite(OWNER, OWNER_ACC, "0" * 64) is None
    assert world.docs == {}


@pytest.mark.parametrize("email, error", [("colleague@example.com", InviteEmailNotWhitelistedError),
                                          (None, InvalidInviteEmailError)], ids=["unlisted-now", "legacy-no-email"])
async def test_regenerate_rechecks_the_address_and_keeps_the_old_invite_when_refused(world, email, error):
    await world.repo.create(invite(email=email))
    with pytest.raises(error):
        await world.service.regenerate_team_invite(OWNER, OWNER_ACC, key())
    assert list(world.docs) == [key()]


async def test_a_completed_accept_moves_the_purge_time_to_the_retention_after_it(world):
    await _clara_joins_later(world)
    inv = await world.service.generate_team_invite(OWNER, OWNER_ACC, email="clara@example.com")
    await world.service.consume_team_invite(inv.code, "usr-new")
    doc = world.docs[key(inv.code)]
    assert doc["purge_after"] == doc["completed_at"] + timedelta(days=7)


async def test_regenerating_an_expired_invite_while_another_is_active_for_the_address_is_refused(world):
    await world.repo.create(invite(email="clara@example.com", expires_at=datetime.now(timezone.utc) - timedelta(days=1)))
    active = await world.service.generate_team_invite(OWNER, OWNER_ACC, email="clara@example.com")
    before = {k: dict(v) for k, v in world.docs.items()}
    with pytest.raises(InviteExistsError):
        await world.service.regenerate_team_invite(OWNER, OWNER_ACC, key())
    assert world.docs == before and set(world.docs) == {key(), key(active.code)}


async def test_a_refused_replace_creates_nothing_and_keeps_the_old_invite(world, monkeypatch):
    await world.repo.create(invite(email="clara@example.com"))

    async def refused(*args):
        return False

    monkeypatch.setattr(world.repo, "replace_unused", refused)
    assert await world.service.regenerate_team_invite(OWNER, OWNER_ACC, key()) is None
    assert list(world.docs) == [key()]
