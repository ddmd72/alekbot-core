"""The native sign-in's handoff code (NATIVE_CALL_APP_RFC §5.2) over the real `FirestoreEphemeralStore` on `EvalDb`:
single use, bound to the PKCE verifier, short-lived, stored only as a hash and never logged."""
from datetime import datetime, timedelta, timezone

import pytest

from src.adapters import firestore_ephemeral_store
from src.adapters.firestore_ephemeral_store import FirestoreEphemeralStore
from src.domain.native_handoff import NativeGrant, pkce_s256
from src.services.native_sign_in_service import NativeSignInService
from tests.support.clock_instants import pin_datetime
from tests.support.firestore_eval import EvalDb

T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
STORE = "t_auth_passkey_challenges"
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
CHALLENGE = pkce_s256(VERIFIER)


class World:
    def __init__(self, monkeypatch) -> None:
        self.db = EvalDb()
        self.service = NativeSignInService(FirestoreEphemeralStore(self.db, STORE))
        self._monkeypatch = monkeypatch

    def advance(self, seconds: int) -> None:
        pin_datetime(self._monkeypatch, firestore_ephemeral_store, T0 + timedelta(seconds=seconds))


@pytest.fixture
def world(monkeypatch):
    pin_datetime(monkeypatch, firestore_ephemeral_store, T0)
    return World(monkeypatch)


async def test_a_code_redeems_once_with_its_verifier(world):
    code = await world.service.issue("user-alex", "acct-alex", CHALLENGE)
    assert await world.service.redeem(code, VERIFIER) == NativeGrant("user-alex", "acct-alex")
    assert await world.service.redeem(code, VERIFIER) is None


async def test_a_wrong_verifier_is_refused_and_burns_the_code(world, caplog):
    code = await world.service.issue("user-alex", "acct-alex", CHALLENGE)
    assert await world.service.redeem(code, "x" * 43) is None
    assert await world.service.redeem(code, VERIFIER) is None
    assert code not in caplog.text and VERIFIER not in caplog.text


async def test_a_code_expires_after_its_ttl(world):
    code = await world.service.issue("user-alex", "acct-alex", CHALLENGE)
    world.advance(NativeSignInService.CODE_TTL_S + 1)
    assert await world.service.redeem(code, VERIFIER) is None


async def test_the_store_holds_no_code_and_no_session(world):
    code = await world.service.issue("user-alex", "acct-alex", CHALLENGE)
    [doc] = world.db.collection(STORE).docs.values()
    assert code not in str(doc) and {"user_id", "account_id", "challenge"} <= set(doc["value"])


@pytest.mark.parametrize("challenge", ["short", "A" * 44, ""])
async def test_an_invalid_challenge_is_never_stored(world, challenge):
    with pytest.raises(ValueError):
        await world.service.issue("user-alex", "acct-alex", challenge)
    assert world.db.collection(STORE).docs == {}


@pytest.mark.parametrize("code, verifier", [("", VERIFIER), ("code-0001-invented", "short")])
async def test_a_malformed_redeem_is_none(world, code, verifier):
    assert await world.service.redeem(code, verifier) is None


async def test_an_unknown_code_is_none(world):
    assert await world.service.redeem("code-0001-invented", VERIFIER) is None


async def test_a_burned_code_never_redeems_and_only_a_live_one_counts():       # the callback page in a plain browser
    store = FirestoreEphemeralStore(EvalDb(), "t_native")
    service = NativeSignInService(store)
    code = await service.issue("user-alex", "acct-alex", pkce_s256(VERIFIER))
    assert await service.burn(code) is True
    assert await service.redeem(code, VERIFIER) is None
    assert [await service.burn(c) for c in (code, "code-0001-invented", "", None, 1)] == [False] * 5
