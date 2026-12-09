"""`build_memory_search`: the fact search over the container's repository and embedding adapter reads the bundle's people
cards and the bundle's one place atlas (never a load of its own)."""
import dataclasses
from types import SimpleNamespace

import pytest

from src.composition.application_graph import ApplicationGraph
from src.composition.fact_profile_setup import LazyAtlas
from src.composition.memory_search_setup import build_memory_search
from src.config.environment import EnvironmentConfig
from tests.support.firestore_eval import EvalDb

CONTAINER = SimpleNamespace(repository=object(), embedding_service=object())


@pytest.fixture
def search(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    return build_memory_search(EvalDb(), EnvironmentConfig(), container=CONTAINER)


def test_the_search_reads_the_bundles_cards_and_atlas(search):
    service = search.fact_search

    assert service._repository is CONTAINER.repository and service._embedder is CONTAINER.embedding_service
    assert service._person_cards is search.person_cards
    assert isinstance(search.place_atlas, LazyAtlas)
    assert service._place_loader == search.place_atlas.names


def test_the_bundle_is_frozen(search):
    with pytest.raises(dataclasses.FrozenInstanceError):
        search.fact_search = None  # type: ignore[misc]


# ------------------------------------------------------------------------------------------------ the search's ranker
# (MEMORY_SEARCH_RANKING_RFC §3.6) One Decisions client for every memory search, warmed at start.

def test_with_a_gemini_key_the_search_is_ranked_by_one_labelled_decisions_client(monkeypatch):
    from src.adapters.gemini_decision_ranker_adapter import GeminiDecisionRankerAdapter
    monkeypatch.setenv("APP_ENV", "test")
    container = SimpleNamespace(repository=object(), embedding_service=object(), prompt_content_store=object())
    bundle = build_memory_search(EvalDb(), EnvironmentConfig(), container=container, gemini_api_key="test-key")
    assert isinstance(bundle.ranker, GeminiDecisionRankerAdapter)
    assert bundle.fact_search._ranker is bundle.ranker
    assert (bundle.ranker._agent, bundle.ranker._store) == ("memory_search_ranker", container.prompt_content_store)


async def test_the_memory_search_ranker_logs_under_its_own_label(monkeypatch, caplog):
    import logging
    from google.genai._gaos.google_genai import AsyncGeminiNextGenDecisions

    async def refused(self, *args, **kwargs):
        raise ConnectionError("offline")

    monkeypatch.setattr(AsyncGeminiNextGenDecisions, "create", refused)
    monkeypatch.setenv("APP_ENV", "test")
    container = SimpleNamespace(repository=object(), embedding_service=object(), prompt_content_store=object())
    bundle = build_memory_search(EvalDb(), EnvironmentConfig(), container=container, gemini_api_key="test-key")
    with caplog.at_level(logging.WARNING):
        await bundle.ranker.warm()
    (line,) = [r.getMessage() for r in caplog.records if "warm-up" in r.getMessage()]
    assert line.startswith("[MemoryRanker] warm-up call failed (memory_search_ranker)")


def test_without_a_gemini_key_there_is_no_ranker_and_one_warning(monkeypatch, caplog):
    import logging
    monkeypatch.setenv("APP_ENV", "test")
    with caplog.at_level(logging.WARNING):
        bundle = build_memory_search(EvalDb(), EnvironmentConfig(), container=CONTAINER)
    assert bundle.ranker is None and bundle.fact_search._ranker is None
    assert [r.getMessage() for r in caplog.records if "not ranked" in r.getMessage()]


async def test_start_warms_the_ranker_beside_the_place_atlas():
    import asyncio
    from unittest.mock import AsyncMock
    both = asyncio.Event()
    started = []

    async def warm(name):
        started.append(name)
        if len(started) == 2:
            both.set()
        await asyncio.wait_for(both.wait(), 1)          # a serial start would wait here and time out

    graph = SimpleNamespace(place_atlas=SimpleNamespace(warm=lambda: warm("atlas")),
                            search_ranker=SimpleNamespace(warm=lambda: warm("ranker")), agent_task_queue=None,
                            billing_agent=SimpleNamespace(start=AsyncMock()), agent_factory=SimpleNamespace(start=AsyncMock()))
    await ApplicationGraph.start(graph)                 # type: ignore[arg-type]
    assert sorted(started) == ["atlas", "ranker"]
