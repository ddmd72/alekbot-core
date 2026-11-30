"""InviteCodeRepository kit (P6 · T2): the docstring of `src/ports/invite_code_repository.py` checked against
`FirestoreInviteCodeRepository` on the evaluating Firestore fake (H1), with the index refusal ON. Assertions are on the
raw stored documents and on what readers return.

Validity is the caller's: where the docstring says the caller refuses (an expired, used or unreadable invite), the real
`InviteCodeService` runs over the real Firestore user, account, whitelist and invite repositories on the same fake, so
the refusal and its absence of effects are checked on stored documents too.

Since S5 (SECRETS_AT_REST_RFC §2.5) the doc id is the keyed digest of the normalised code and no field holds the code:
`key(code)` addresses a stored document, a lookup returns the presented code normalised (`as_read`), a list carries only
the hint (`code` None). The digest itself and the absence of the code anywhere are `test_invite_code_digest_kit.py`'s.

`store` is the one fixture that selects the backend.
"""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_invite_code_repo import FirestoreInviteCodeRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.adapters.firestore_whitelist_repo import FirestoreWhitelistRepository
from src.domain.billing import BillingAccount
from src.domain.invite_code import InviteCode, InviteType, invite_hint, normalise_invite_code
from src.domain.secret_digest import keyed_digest
from src.domain.user import UserProfile
from src.services.invite_code_service import InviteCodeService

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
INVITES = "eval_invite_codes_v2"
USERS = "eval_domain_users_v1"
ACCOUNTS = "eval_domain_accounts_v2"
WHITELIST = "eval_domain_whitelist_v1"
OWNER, OWNER_ACC = "usr-owner", "acc-owner"
NOW = datetime.now(timezone.utc).replace(microsecond=0)
LATER = NOW + timedelta(days=7)
DROP = object()
DIGEST_KEY = b"k" * 32


class InviteStore:
    """The real invite repository, and the real service with its real neighbours, over one EvalDb with the declared
    indexes, each collection mapped to its index group."""

    def __init__(self, kit_db) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={
            INVITES: "development_invite_codes_v2", USERS: "development_domain_users_v1",
            ACCOUNTS: "development_domain_accounts_v2", WHITELIST: "development_domain_whitelist_v1"})
        env = SimpleNamespace(domain_invite_codes_collection=INVITES, domain_users_collection=USERS,
                              domain_whitelist_collection=WHITELIST, is_production=False)
        self.repo = FirestoreInviteCodeRepository(self.db, env, digest_key=DIGEST_KEY)
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = FirestoreUserRepository(self.db, env, self.accounts)
        self.service = InviteCodeService(self.repo, self.users, self.accounts, FirestoreWhitelistRepository(self.db, env))

    @property
    def docs(self) -> dict:
        return self.db.collection(INVITES).docs

    async def team(self, *members):
        """The owner's account, and one user per member id, each in an account of its own, all whitelisted."""
        await self.accounts.create_account(BillingAccount(account_id=OWNER_ACC, iam_policy={OWNER: "OWNER"}))
        for uid in members:
            await self.accounts.create_account(BillingAccount(account_id=f"acc-{uid}", iam_policy={uid: "OWNER"}))
            await self.users.create_user(UserProfile(user_id=uid, email=f"{uid}@example.com", account_id=f"acc-{uid}"))
        self.db.collection(WHITELIST).docs["config"] = {"allowed_emails": [f"{u}@example.com" for u in members],
                                                       "allowed_domains": []}

    async def account_of(self, uid):
        return (await self.users.get_user(uid)).account_id


@pytest.fixture
def store(kit_db):
    return InviteStore(kit_db)


def invite(code="ABC-DEF-123", **over) -> InviteCode:
    fields = dict(code=code, hint=invite_hint(code), user_id=OWNER, account_id=OWNER_ACC, type=InviteType.TEAM_INVITE,
                  expires_at=LATER, created_at=NOW)
    fields.update(over)
    return InviteCode(**fields)


def key(code="ABC-DEF-123") -> str:
    """The doc id the store keeps `code` under."""
    return keyed_digest(DIGEST_KEY, "invite", normalise_invite_code(code))


def as_read(inv: InviteCode) -> InviteCode:
    """`inv` as a lookup by its code returns it: every field as saved, the code normalised."""
    return replace(inv, code=normalise_invite_code(inv.code))


def raw(store, code="ABC-DEF-123", **over) -> str:
    """Seed the raw document of `invite(code)` under `key(code)` as the adapter writes it, with `over` on top of the
    stored fields (`DROP` removes a field)."""
    doc = {"hint": invite_hint(code), "user_id": OWNER, "account_id": OWNER_ACC, "type": "team_invite",
           "expires_at": LATER, "created_at": NOW, "role": "MEMBER"}
    for field, value in over.items():
        if value is DROP:
            doc.pop(field)
        else:
            doc[field] = value
    store.docs[key(code)] = doc
    return code


# --------------------------------------------------------------------------------------------------- create

async def test_create_stores_the_invite_under_the_digest_of_its_code_and_returns_it(store):
    inv = invite(role="VIEWER")
    assert await store.repo.create(inv) is inv
    assert store.docs == {key(): {
        "hint": "F123", "user_id": OWNER, "account_id": OWNER_ACC, "type": "team_invite",
        "expires_at": LATER, "created_at": NOW, "role": "VIEWER",
    }}


async def test_create_stores_platform_and_use_when_set(store):
    used = NOW + timedelta(hours=1)
    await store.repo.create(invite("SLF-LNK-001", type=InviteType.SELF_LINK, platform="slack", used_at=used,
                                   used_by_user_id="usr-2"))
    doc = store.docs[key("SLF-LNK-001")]
    assert (doc["type"], doc["platform"], doc["used_at"], doc["used_by_user_id"]) == ("self_link", "slack", used, "usr-2")


async def test_create_through_the_service_stores_a_new_unused_invite(store):
    store.db.collection(WHITELIST).docs["config"] = {"allowed_emails": ["clara@example.com"], "allowed_domains": []}
    inv = await store.service.generate_team_invite(OWNER, OWNER_ACC, "VIEWER", email="clara@example.com")
    doc = store.docs[key(inv.code)]
    assert (doc["user_id"], doc["account_id"], doc["type"], doc["role"]) == (OWNER, OWNER_ACC, "team_invite", "VIEWER")
    assert "used_at" not in doc and "used_by_user_id" not in doc
    assert await store.repo.get_by_code(inv.code) == as_read(inv)


async def test_create_never_replaces_another_invite(store):
    await store.repo.create(invite())
    try:
        await store.repo.create(invite(user_id="usr-intruder", account_id="acc-intruder"))
    except ValueError:      # the port's refusal of a stored code; anything else is a failure
        pass
    assert (store.docs[key()]["user_id"], store.docs[key()]["account_id"]) == (OWNER, OWNER_ACC)


async def test_a_second_create_of_a_stored_code_raises_value_error_and_keeps_the_first(store):
    await store.repo.create(invite(role="VIEWER"))
    before = {k: dict(v) for k, v in store.docs.items()}
    with pytest.raises(ValueError, match="already exists"):
        await store.repo.create(invite("abc def 123", user_id="usr-intruder", account_id="acc-intruder"))
    assert store.docs == before


# ----------------------------------------------------------------------------------------------- get_by_code

async def test_get_returns_the_invite_as_saved_with_utc_datetimes(store):
    plus3 = timezone(timedelta(hours=3))
    saved = invite(type=InviteType.SELF_LINK, platform="telegram", role="VIEWER",
                   expires_at=datetime(2030, 5, 6, 10, 0, tzinfo=plus3), created_at=datetime(2030, 5, 1, 10, 0, tzinfo=plus3))
    await store.repo.create(saved)
    got = await store.repo.get_by_code("ABC-DEF-123")
    assert got == as_read(saved)
    assert got.type is InviteType.SELF_LINK
    for value in (got.expires_at, got.created_at):
        assert value.utcoffset() == timedelta(0)
    assert got.expires_at == datetime(2030, 5, 6, 7, 0, tzinfo=timezone.utc)


async def test_get_ignores_case_spaces_and_dashes_and_nothing_else(store):
    await store.repo.create(invite("ABC-DEF-123"))
    for typed in ("ABC-DEF-123", "abc-def-123", "ABC DEF 123", "ABCDEF123"):
        assert (await store.repo.get_by_code(typed)).code == "ABCDEF123", typed
    assert await store.repo.get_by_code("ABC-DEF-12") is None
    assert await store.repo.get_by_code("ABC-DEF-1234") is None
    assert await store.repo.get_by_code("ABC-DEF-124") is None


async def test_a_missing_invite_is_none_and_the_service_refuses_it(store):
    assert await store.repo.get_by_code("NOP-NOP-NOP") is None
    with pytest.raises(ValueError, match="Invalid invite code"):
        await store.service.validate_code("NOP-NOP-NOP")
    assert store.docs == {}


async def test_tenancy_none_the_holder_of_another_creators_code_gets_it(store):
    await store.repo.create(invite("AAA-AAA-AAA", user_id="usr-a", account_id="acc-a"))
    await store.repo.create(invite("BBB-BBB-BBB", user_id="usr-b", account_id="acc-b"))
    a, b = await store.repo.get_by_code("AAA-AAA-AAA"), await store.repo.get_by_code("BBB-BBB-BBB")
    assert (a.user_id, a.account_id, b.user_id, b.account_id) == ("usr-a", "acc-a", "usr-b", "acc-b")


async def test_validity_is_never_decided_here_used_and_expired_invites_are_returned_as_saved(store):
    expired_at = NOW - timedelta(seconds=1)
    used_at = NOW - timedelta(hours=2)
    await store.repo.create(invite("EXP-EXP-EXP", expires_at=expired_at))
    await store.repo.create(invite("USD-USD-USD", used_at=used_at, used_by_user_id="usr-2"))
    expired, used = await store.repo.get_by_code("EXP-EXP-EXP"), await store.repo.get_by_code("USD-USD-USD")
    assert (expired.expires_at, expired.used_at) == (expired_at, None)
    assert (used.used_at, used.used_by_user_id) == (used_at, "usr-2")
    assert expired.expires_at.utcoffset() == used.used_at.utcoffset() == timedelta(0)
    assert not expired.is_valid() and not used.is_valid()


@pytest.mark.parametrize("over", [dict(expires_at=NOW - timedelta(seconds=1)),
                                  dict(used_at=NOW, used_by_user_id="usr-2")], ids=["expired", "used"])
async def test_the_service_refuses_an_expired_or_used_invite_and_nothing_changes(store, over):
    await store.team("usr-new")
    await store.repo.create(invite(**over))
    before = {k: dict(v) for k, v in store.docs.items()}
    with pytest.raises(ValueError, match="expired or already used"):
        await store.service.validate_code("ABC-DEF-123")
    with pytest.raises(ValueError, match="expired or already used"):
        await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    assert store.docs == before
    assert await store.account_of("usr-new") == "acc-usr-new"
    assert "usr-new" not in (await store.accounts.get_account(OWNER_ACC)).iam_policy


# ---------------------------------------------------------------------------------------------- legacy documents

async def test_legacy_missing_role_reads_member(store):
    raw(store, role=DROP)
    assert (await store.repo.get_by_code("ABC-DEF-123")).role == "MEMBER"


async def test_legacy_missing_optional_fields_read_none(store):
    raw(store)
    got = await store.repo.get_by_code("ABC-DEF-123")
    assert (got.platform, got.used_at, got.used_by_user_id) == (None, None, None)


@pytest.mark.parametrize("over,error", [
    (dict(type=DROP), KeyError), (dict(type="admin_invite"), ValueError), (dict(type=None), ValueError),
    (dict(user_id=DROP), KeyError), (dict(account_id=DROP), KeyError),
    (dict(expires_at=DROP), KeyError), (dict(created_at=DROP), KeyError),
], ids=["no-type", "unknown-type", "null-type", "no-user", "no-account", "no-expiry", "no-created"])
async def test_legacy_missing_or_unknown_type_or_another_missing_field_raises(store, over, error):
    raw(store, **over)
    with pytest.raises(error):
        await store.repo.get_by_code("ABC-DEF-123")


async def test_an_unreadable_invite_is_refused_and_nothing_changes(store):
    await store.team("usr-new")
    raw(store, type=DROP)
    before = {k: dict(v) for k, v in store.docs.items()}
    with pytest.raises(KeyError):
        await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    assert store.docs == before
    assert await store.account_of("usr-new") == "acc-usr-new"


# ---------------------------------------------------------------------------------------------------- update

async def test_consuming_marks_the_stored_invite_used_and_a_second_use_is_refused(store):
    await store.team("usr-new", "usr-late")
    await store.repo.create(invite(role="VIEWER"))
    await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    doc = store.docs[key()]
    assert doc["used_by_user_id"] == "usr-new"
    assert NOW <= doc["used_at"] <= datetime.now(timezone.utc)
    assert await store.account_of("usr-new") == OWNER_ACC
    assert "usr-new" in (await store.accounts.get_account(OWNER_ACC)).iam_policy
    with pytest.raises(ValueError, match="expired or already used"):
        await store.service.consume_team_invite("ABC-DEF-123", "usr-late")
    assert await store.account_of("usr-late") == "acc-usr-late"


async def test_a_consumed_invite_grants_its_role_in_lowercase(store):
    await store.team("usr-new")
    await store.repo.create(invite(role="VIEWER"))
    await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    assert (await store.accounts.get_account(OWNER_ACC)).iam_policy["usr-new"] == "viewer"


async def test_update_replaces_the_stored_invite_and_returns_it(store):
    await store.repo.create(invite(type=InviteType.SELF_LINK, platform="slack"))
    used_at = NOW + timedelta(minutes=5)
    new = invite(used_at=used_at, used_by_user_id="usr-2")       # no platform any more: the stored one goes
    assert await store.repo.update(new) is new
    assert store.docs[key()] == {
        "hint": "F123", "user_id": OWNER, "account_id": OWNER_ACC, "type": "team_invite",
        "expires_at": LATER, "created_at": NOW, "role": "MEMBER", "used_at": used_at, "used_by_user_id": "usr-2",
    }
    assert await store.repo.get_by_code("ABC-DEF-123") == as_read(new)


async def test_update_is_a_blind_overwrite_last_writer_wins(store):
    await store.repo.create(invite())
    await store.repo.update(invite(used_at=NOW, used_by_user_id="usr-1"))
    await store.repo.update(invite(role="VIEWER"))
    doc = store.docs[key()]
    assert doc["role"] == "VIEWER" and "used_at" not in doc and "used_by_user_id" not in doc


async def test_update_of_an_absent_code_creates_it(store):
    await store.repo.update(invite("NEW-NEW-NEW"))
    assert (await store.repo.get_by_code("NEW-NEW-NEW")) == as_read(invite("NEW-NEW-NEW"))


async def test_of_two_concurrent_consumers_of_one_code_exactly_one_joins(store):
    await store.team("usr-a", "usr-b")
    await store.repo.create(invite())
    store.db.collection(INVITES).yield_on_get = True      # both consumers read the invite before either writes
    results = await asyncio.gather(store.service.consume_team_invite("ABC-DEF-123", "usr-a"),
                                   store.service.consume_team_invite("ABC-DEF-123", "usr-b"), return_exceptions=True)
    joined = [uid for uid in ("usr-a", "usr-b") if await store.account_of(uid) == OWNER_ACC]
    assert len(joined) == 1, f"joined: {joined}"
    assert sum(isinstance(r, Exception) for r in results) == 1
    assert store.docs[key()]["used_by_user_id"] == joined[0]


# ----------------------------------------------------------------------------------------------------- claim

async def test_claim_marks_an_unused_invite_used_and_keeps_every_other_field(store):
    await store.repo.create(invite(type=InviteType.SELF_LINK, platform="slack", role="VIEWER"))
    before = dict(store.docs[key()])
    used_at = NOW + timedelta(minutes=5)
    assert await store.repo.claim(invite(used_at=used_at, used_by_user_id="usr-2")) is True
    assert store.docs[key()] == {**before, "used_at": used_at, "used_by_user_id": "usr-2"}


async def test_claim_of_a_used_invite_is_false_and_writes_nothing(store):
    await store.repo.create(invite(used_at=NOW, used_by_user_id="usr-1"))
    before = dict(store.docs[key()])
    assert await store.repo.claim(invite(used_at=NOW + timedelta(minutes=5), used_by_user_id="usr-2")) is False
    assert store.docs[key()] == before


async def test_claim_of_an_absent_code_is_false_and_creates_nothing(store):
    assert await store.repo.claim(invite(used_at=NOW, used_by_user_id="usr-2")) is False
    assert store.docs == {}


async def test_of_two_concurrent_claims_of_one_code_exactly_one_is_true(store):
    await store.repo.create(invite())
    store.db.collection(INVITES).yield_on_get = True      # both claims read the invite unused before either commits
    results = await asyncio.gather(store.repo.claim(invite(used_at=NOW, used_by_user_id="usr-a")),
                                   store.repo.claim(invite(used_at=NOW, used_by_user_id="usr-b")))
    assert sorted(results) == [False, True]
    winner = "usr-a" if results[0] else "usr-b"
    assert store.docs[key()]["used_by_user_id"] == winner


async def test_a_backend_error_in_claim_propagates_and_writes_nothing(store, monkeypatch):
    await store.repo.create(invite())
    before = {k: dict(v) for k, v in store.docs.items()}
    monkeypatch.setattr(store.repo.collection, "document", lambda _doc_id: _Down())
    with pytest.raises(RuntimeError, match="backend down"):
        await store.repo.claim(invite(used_at=NOW, used_by_user_id="usr-2"))
    assert store.docs == before


# ---------------------------------------------------------------------------------------------- list_by_user

async def test_list_returns_every_invite_of_the_creator_used_and_expired_included(store):
    mine = []
    for i in range(30):
        over = {}
        if i % 3 == 1:
            over = dict(used_at=NOW, used_by_user_id=f"usr-{i}")
        elif i % 3 == 2:
            over = dict(expires_at=NOW - timedelta(days=1))
        inv = invite(f"AAA-MIN-{i:03d}", **over)      # hints N000..N029, one per invite
        mine.append(inv)
        await store.repo.create(inv)
        await store.repo.create(invite(f"OTH-{i:03d}-BBB", user_id="usr-other", account_id="acc-other"))
    listed = await store.repo.list_by_user(OWNER)
    assert len(listed) == 30
    assert sorted(listed, key=lambda x: x.hint) == sorted((replace(m, code=None) for m in mine), key=lambda x: x.hint)


async def test_list_never_returns_another_creators_invites(store):
    await store.repo.create(invite("OTH-OTH-OTH", user_id="usr-other", account_id=OWNER_ACC))
    assert await store.repo.list_by_user(OWNER) == []
    assert [i.hint for i in await store.repo.list_by_user("usr-other")] == [invite_hint("OTH-OTH-OTH")]
    assert await store.repo.list_by_user("usr-nobody") == []


async def test_list_raises_on_a_legacy_invite_without_type(store):
    raw(store, "LEG-LEG-LEG", type=DROP)
    await store.repo.create(invite())
    with pytest.raises(KeyError):
        await store.repo.list_by_user(OWNER)


async def test_list_reads_a_legacy_invite_without_role_as_member(store):
    raw(store, "LEG-LEG-LEG", role=DROP)
    assert [(i.code, i.hint, i.role) for i in await store.repo.list_by_user(OWNER)] == [(None, "GLEG", "MEMBER")]


# ---------------------------------------------------------------------------------------------------- errors

class _Down:
    async def get(self, *a, **kw):
        raise RuntimeError("backend down")

    async def set(self, *a, **kw):
        raise RuntimeError("backend down")


@pytest.mark.parametrize("call", [
    lambda repo: repo.get_by_code("ABC-DEF-123"),
    lambda repo: repo.create(invite("NEW-NEW-NEW")),
    lambda repo: repo.update(invite()),
])
async def test_a_backend_error_propagates(store, monkeypatch, call):
    await store.repo.create(invite())
    monkeypatch.setattr(store.repo.collection, "document", lambda _doc_id: _Down())
    with pytest.raises(RuntimeError, match="backend down"):
        await call(store.repo)


@pytest.mark.h1_only("uses the fake collection's query-failure switch (fail =)")
async def test_a_backend_error_in_list_propagates(store):
    await store.repo.create(invite())
    store.db.collection(INVITES).fail = RuntimeError("backend down")
    with pytest.raises(RuntimeError, match="backend down"):
        await store.repo.list_by_user(OWNER)


# ---------------------------------------------------------------------------------------------- invitee email

async def test_a_team_invite_stores_its_invitees_email_and_reads_it_back(store):
    store.db.collection(WHITELIST).docs["config"] = {"allowed_emails": ["usr-new@example.com"], "allowed_domains": []}
    inv = await store.service.generate_team_invite(OWNER, OWNER_ACC, "MEMBER", email=" usr-new@example.com ")
    assert store.docs[key(inv.code)]["email"] == "usr-new@example.com"
    assert (await store.repo.get_by_code(inv.code)).email == "usr-new@example.com"


async def test_an_invite_for_another_email_is_refused_and_nothing_changes(store):
    await store.team("usr-new")
    await store.repo.create(invite(email="usr-late@example.com"))
    before = {k: dict(v) for k, v in store.docs.items()}
    with pytest.raises(ValueError, match="another email"):
        await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    assert store.docs == before
    assert await store.account_of("usr-new") == "acc-usr-new"
    assert "usr-new" not in (await store.accounts.get_account(OWNER_ACC)).iam_policy


async def test_an_invite_for_the_same_email_in_another_case_joins(store):
    await store.team("usr-new")
    await store.repo.create(invite(email="USR-NEW@Example.com"))
    await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    assert await store.account_of("usr-new") == OWNER_ACC
    assert store.docs[key()]["used_by_user_id"] == "usr-new"


async def test_a_legacy_invite_without_an_email_still_joins_a_whitelisted_user(store):
    await store.team("usr-new")
    raw(store)                                                  # stored before the email field existed
    assert (await store.repo.get_by_code("ABC-DEF-123")).email is None
    await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    assert await store.account_of("usr-new") == OWNER_ACC


# ------------------------------------------------------------------------------------------ handle and clean-up

async def test_create_and_every_read_carry_the_records_handle(store):
    inv = invite()
    await store.repo.create(inv)
    assert inv.invite_id == key()
    assert (await store.repo.get_by_code("abc-def-123")).invite_id == key()
    assert [i.invite_id for i in await store.repo.list_by_user(OWNER)] == [key()]
    assert (await store.repo.get_by_id(key())).invite_id == key()


async def test_a_legacy_record_has_a_handle_too(store):
    raw(store)
    assert [i.invite_id for i in await store.repo.list_by_user(OWNER)] == [key()]


async def test_get_by_id_returns_the_invite_without_its_code(store):
    await store.repo.create(invite(email="clara@example.com", role="VIEWER"))
    got = await store.repo.get_by_id(key())
    assert got == replace(invite(email="clara@example.com", role="VIEWER"), code=None)


@pytest.mark.parametrize("invite_id", ["0" * 64, "", "ABC-DEF-123", "../x", "a" * 63, "g" * 64, key().upper(), None])
async def test_get_by_id_of_an_absent_or_malformed_handle_is_none(store, invite_id):
    await store.repo.create(invite())
    assert await store.repo.get_by_id(invite_id) is None


async def test_purge_after_is_stored_as_given_and_read_back(store):
    purge = LATER + timedelta(days=8)
    await store.repo.create(invite(purge_after=purge))
    assert store.docs[key()]["purge_after"] == purge
    assert (await store.repo.get_by_code("ABC-DEF-123")).purge_after == purge


async def test_complete_stores_the_stamp_and_the_new_purge_time_and_keeps_the_rest(store):
    await store.repo.create(invite(used_at=NOW, used_by_user_id="usr-2", purge_after=LATER + timedelta(days=8)))
    before = dict(store.docs[key()])
    done = NOW + timedelta(minutes=1)
    await store.repo.complete(invite(completed_at=done, purge_after=done + timedelta(days=7)))
    assert store.docs[key()] == {**before, "completed_at": done, "purge_after": done + timedelta(days=7)}


# ----------------------------------------------------------------------------------------------- delete_unused

async def test_delete_unused_deletes_the_creators_unused_invite(store):
    await store.repo.create(invite())
    await store.repo.create(invite("OTH-OTH-OTH"))
    assert await store.repo.delete_unused(key(), OWNER, OWNER_ACC) is True
    assert list(store.docs) == [key("OTH-OTH-OTH")]
    assert await store.repo.get_by_code("ABC-DEF-123") is None


async def test_delete_unused_deletes_an_expired_unused_invite(store):
    await store.repo.create(invite(expires_at=NOW - timedelta(days=1)))
    assert await store.repo.delete_unused(key(), OWNER, OWNER_ACC) is True
    assert store.docs == {}


@pytest.mark.parametrize("over, user_id, account_id", [
    (dict(used_at=NOW, used_by_user_id="usr-2"), OWNER, OWNER_ACC),
    ({}, "usr-other", OWNER_ACC),
    ({}, OWNER, "acc-other"),
], ids=["used", "another-creator", "another-account"])
async def test_delete_unused_refuses_a_used_or_foreign_invite_and_writes_nothing(store, over, user_id, account_id):
    await store.repo.create(invite(**over))
    before = {k: dict(v) for k, v in store.docs.items()}
    assert await store.repo.delete_unused(key(), user_id, account_id) is False
    assert store.docs == before


@pytest.mark.parametrize("invite_id", ["0" * 64, "../x", ""])
async def test_delete_unused_of_an_absent_or_malformed_handle_is_false(store, invite_id):
    await store.repo.create(invite())
    assert await store.repo.delete_unused(invite_id, OWNER, OWNER_ACC) is False
    assert list(store.docs) == [key()]


async def test_of_a_concurrent_claim_and_delete_exactly_one_takes_effect(store):
    await store.repo.create(invite())
    store.db.collection(INVITES).yield_on_get = True      # both read the invite unused before either commits
    claimed, deleted = await asyncio.gather(store.repo.claim(invite(used_at=NOW, used_by_user_id="usr-a")),
                                            store.repo.delete_unused(key(), OWNER, OWNER_ACC))
    assert [claimed, deleted].count(True) == 1
    if claimed:
        assert store.docs[key()]["used_by_user_id"] == "usr-a"
    else:
        assert store.docs == {}


async def test_a_deleted_invite_is_refused_to_its_invitee_and_nothing_changes(store):
    await store.team("usr-new")
    await store.repo.create(invite(email="usr-new@example.com"))
    await store.repo.delete_unused(key(), OWNER, OWNER_ACC)
    with pytest.raises(ValueError, match="Invalid invite code"):
        await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    assert await store.account_of("usr-new") == "acc-usr-new"
    assert store.docs == {}


# ---------------------------------------------------------------------------------------------- replace_unused

NEW_CODE = "NEW-NEW-NEW"


async def test_replace_unused_deletes_the_old_and_stores_the_new_in_one_go(store):
    await store.team("usr-new")
    await store.repo.create(invite(email="usr-new@example.com"))
    new = invite(NEW_CODE, email="usr-new@example.com")
    assert await store.repo.replace_unused(key(), OWNER, OWNER_ACC, new) is True
    assert list(store.docs) == [key(NEW_CODE)] and new.invite_id == key(NEW_CODE)
    with pytest.raises(ValueError, match="Invalid invite code"):
        await store.service.consume_team_invite("ABC-DEF-123", "usr-new")
    await store.service.consume_team_invite(NEW_CODE, "usr-new")
    assert await store.account_of("usr-new") == OWNER_ACC


@pytest.mark.parametrize("over, user_id, account_id", [
    (dict(used_at=NOW, used_by_user_id="usr-2"), OWNER, OWNER_ACC),
    ({}, "usr-other", OWNER_ACC),
    ({}, OWNER, "acc-other"),
], ids=["used", "another-creator", "another-account"])
async def test_replace_unused_of_a_used_or_foreign_invite_is_false_and_writes_nothing(store, over, user_id, account_id):
    await store.repo.create(invite(**over))
    before = {k: dict(v) for k, v in store.docs.items()}
    new = invite(NEW_CODE)
    assert await store.repo.replace_unused(key(), user_id, account_id, new) is False
    assert store.docs == before and new.invite_id is None


@pytest.mark.parametrize("invite_id", ["0" * 64, "../x", ""])
async def test_replace_unused_of_an_absent_or_malformed_handle_is_false(store, invite_id):
    await store.repo.create(invite())
    assert await store.repo.replace_unused(invite_id, OWNER, OWNER_ACC, invite(NEW_CODE)) is False
    assert list(store.docs) == [key()]


async def test_a_refused_replace_keeps_the_old_invite_intact(store):
    """The new code's document already exists: nothing is written, so the old invite cannot be lost."""
    await store.repo.create(invite())
    await store.repo.create(invite(NEW_CODE, user_id="usr-other", account_id="acc-other"))
    before = {k: dict(v) for k, v in store.docs.items()}
    assert await store.repo.replace_unused(key(), OWNER, OWNER_ACC, invite(NEW_CODE)) is False
    assert store.docs == before


async def test_a_backend_error_in_replace_writes_nothing(store, monkeypatch):
    await store.repo.create(invite())
    before = {k: dict(v) for k, v in store.docs.items()}
    real = store.repo.collection.document
    monkeypatch.setattr(store.repo.collection, "document",
                        lambda doc_id: _Down() if doc_id == key(NEW_CODE) else real(doc_id))
    with pytest.raises(RuntimeError, match="backend down"):
        await store.repo.replace_unused(key(), OWNER, OWNER_ACC, invite(NEW_CODE))
    assert store.docs == before


async def test_of_a_concurrent_claim_and_replace_exactly_one_takes_effect(store):
    await store.repo.create(invite())
    store.db.collection(INVITES).yield_on_get = True      # both read the invite unused before either commits
    claimed, replaced = await asyncio.gather(store.repo.claim(invite(used_at=NOW, used_by_user_id="usr-a")),
                                             store.repo.replace_unused(key(), OWNER, OWNER_ACC, invite(NEW_CODE)))
    assert [claimed, replaced].count(True) == 1
    if claimed:
        assert list(store.docs) == [key()] and store.docs[key()]["used_by_user_id"] == "usr-a"
    else:
        assert list(store.docs) == [key(NEW_CODE)]
