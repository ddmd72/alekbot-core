"""Facts S2 · T7: Cabinet invalidate over versions, through the real route, repository and adapter on the evaluating
Firestore fake. A stale id follows to the current version when its text is unchanged (200); an id that cannot be
followed, or whose current version has another text (owner, 2026-10-23), is a 409 with a fixed text, its reason in the
log, and nothing written (not a 404: neither error is a ValueError, and the clause order keeps it so)."""
import copy
from unittest.mock import AsyncMock, MagicMock

import pytest
from quart import Quart

from src.adapters.firestore_repo import FirestoreFactRepository
from src.domain.exceptions import FactResolutionError, FactWriteConflict
from src.domain.stored_fact import StoredFact
from src.ports.biographical_cache_port import BiographicalCacheRefresher
from src.services.cabinet_fact_service import CabinetFactService
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.fact_kit import ACC, USER, make_fact
from tests.support.fact_store import INDEXES_FILE, FactStore, NoCacheRefresh, make_env_config
from tests.support.fact_write import EXPIRY_NONE, ctx
from src.composition.connector_registry import ConnectorRegistry

_AUTH: dict = {}   # the Bearer header of the app's one signed-in session, set by `_app()`

_META = {"account_id": ACC, "user_id": USER, "domain": "biographical", "temporal_class": "stable",
         "context_priority": "medium", "tags": ["tea"], "metadata": {}, "type": "event", "expiry": EXPIRY_NONE}


def _app(fact_repo, bio_cache=None):
    cabinet_sessions, _bearer = cabinet_session_for(USER, ACC)
    _AUTH.update(_bearer)
    app = Quart("test_cabinet_invalidate_versions")
    # Reviewer edit (facts S4, T2c): the route delegates to CabinetFactService, which the blueprint now takes.
    app.register_blueprint(create_user_cabinet_blueprint(
        invite_service=MagicMock(), cabinet_sessions=cabinet_sessions, user_repo=MagicMock(),
        fact_repo=fact_repo, embedding_service=MagicMock(), cabinet_facts=CabinetFactService(fact_repo, bio_cache=bio_cache or NoCacheRefresh()), connectors=ConnectorRegistry(),
    ))
    return app


async def _invalidate(fact_repo, fact_id, bio_cache=None):
    async with _app(fact_repo, bio_cache).test_client() as client:
        resp = await client.post(f"/api/user/facts/{fact_id}/invalidate", headers=_AUTH)
        return resp.status_code, await resp.get_json()


@pytest.fixture
def store():
    return FactStore(indexes=INDEXES_FILE)


@pytest.fixture
def repo(store):
    return FirestoreFactRepository(store.db, make_env_config(), embedding_service=store.embedder)


async def test_a_stale_id_whose_text_is_unchanged_invalidates_the_current_version(store, repo):
    # a tags-only version keeps the text the page showed (owner, 2026-10-23); a newer text is refused,
    # test_fact_invalidate_shown_text.py
    old = (await store.adapter.create_fact("likes tea", _META, context=ctx()))["fact_id"]
    new = (await store.adapter.update_fact(
        old, {"tags": ["tea", "black"], "expiry": EXPIRY_NONE}, ACC, context=ctx()))["fact_id"]
    assert new != old and store.docs[new]["text"] == store.docs[old]["text"] == "likes tea"

    status, body = await _invalidate(repo, old)

    assert (status, body) == (200, {"status": "invalidated"})
    assert store.docs[new]["state"] == "invalidated"
    assert store.docs[old]["state"] == "superseded" and store.docs[old]["superseded_by"] == new


async def test_a_merged_source_is_a_409_naming_the_merge_in_the_log_and_nothing_written(store, repo, caplog):
    source = (await store.adapter.create_fact("likes tea", _META, context=ctx()))["fact_id"]
    merged = (await store.adapter.merge_facts([source], "likes tea daily", _META, context=ctx()))["new_fact_id"]
    before = copy.deepcopy(store.docs)

    with caplog.at_level("WARNING"):
        status, body = await _invalidate(repo, source)

    assert (status, body) == (409, {"error": "The fact changed meanwhile; reload"})
    assert any("merged" in r.getMessage() for r in caplog.records if "not invalidated" in r.getMessage())
    assert store.docs == before and store.docs[merged]["state"] == "current"


async def test_an_unknown_id_is_still_a_404(repo):
    status, _ = await _invalidate(repo, "no-such-fact")

    assert status == 404


def _failing_repo(error):
    """Reviewer edit (facts S4, T2c): the route calls CabinetFactService, so the error comes from the port call that raises
    it in production: the walk for FactResolutionError, the in-place write (both attempts) for FactWriteConflict."""
    fact = make_fact("x")
    walk = AsyncMock(side_effect=error) if isinstance(error, FactResolutionError) else AsyncMock(
        return_value=StoredFact(fact, "token"))
    return MagicMock(get_fact_by_id=AsyncMock(return_value=fact), resolve_current=walk,
                     update_fact_fields=AsyncMock(side_effect=error))


@pytest.mark.parametrize("error", [FactResolutionError("fact x was merged into y"), FactWriteConflict("x")])
async def test_both_errors_are_a_409_with_the_fixed_text_and_their_message_in_the_log(error, caplog):
    fact_repo = _failing_repo(error)
    bio_cache = AsyncMock(spec=BiographicalCacheRefresher)

    with caplog.at_level("WARNING"):
        status, body = await _invalidate(fact_repo, "x", bio_cache)

    assert (status, body) == (409, {"error": "The fact changed meanwhile; reload"})
    assert any(f"{type(error).__name__}: {error}" in r.getMessage() for r in caplog.records)
    bio_cache.refresh_cache.assert_not_awaited()


async def test_the_technical_message_is_logged_for_the_operator(caplog):
    fact_repo = _failing_repo(FactResolutionError("fact x was merged into y"))

    with caplog.at_level("WARNING"):
        await _invalidate(fact_repo, "x")

    assert any("FactResolutionError: fact x was merged into y" in r.getMessage() for r in caplog.records)
