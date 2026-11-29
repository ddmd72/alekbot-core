"""Delegate args the model put beside `intent`/`query` instead of inside `context` (declared keys fold in)."""
import logging
from unittest.mock import AsyncMock

import pytest

from src.domain.agent import AgentResponse
from src.domain.llm import ToolCall
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS
from src.infrastructure.agent_registry import AgentRegistry
from src.infrastructure.delegation_engine import DelegationEngine

FILE_REF = "drive:synergy:skoda-fabia-insurance-renewal-letter"


def _coordinator() -> AgentCoordinator:
    registry = AgentRegistry()
    for descriptor in ALL_DESCRIPTORS:
        registry.register(descriptor)
    coordinator = AgentCoordinator(registry=registry)
    coordinator.handle_delegation = AsyncMock(
        return_value=AgentResponse.success(task_id="t", agent_id="a", result="ok"),
    )
    return coordinator


async def _params_sent(args):
    coordinator = _coordinator()
    await DelegationEngine(coordinator).dispatch(
        ToolCall(name="delegate_to_specialist", args=args),
        {"user_id": "u1"}, intent_remap={}, intent_fanout={}, calling_agent_id="smart",
    )
    return coordinator.handle_delegation.await_args.kwargs["context"]["params"]


async def test_queries_beside_the_intent_reach_search_memory():
    params = await _params_sent(
        {"intent": "search_memory", "query": "insurance", "queries": ["Skoda Fabia insurance renewal"]},
    )
    assert params == {"queries": ["Skoda Fabia insurance renewal"]}


async def test_url_beside_the_intent_reaches_fetch_url():
    params = await _params_sent({"intent": "fetch_url", "query": "the price", "url": "https://example.com/a"})
    assert params == {"url": "https://example.com/a"}


async def test_file_ref_beside_the_intent_reaches_open_file():
    params = await _params_sent({"intent": "open_file", "query": "read it", "file_ref": FILE_REF})
    assert params == {"file_ref": FILE_REF}


async def test_the_context_copy_wins_over_the_top_level_one():
    params = await _params_sent({
        "intent": "fetch_url", "query": "q", "url": "https://example.com/top",
        "context": {"url": "https://example.com/inside"},
    })
    assert params == {"url": "https://example.com/inside"}


async def test_a_context_key_survives_beside_a_folded_one():
    params = await _params_sent({
        "intent": "search_memory", "query": "q", "queries": ["Skoda Fabia insurance renewal"],
        "context": "free text reasoning",
    })
    assert params == {"reasoning": "free text reasoning", "queries": ["Skoda Fabia insurance renewal"]}


async def test_an_undeclared_top_level_key_is_dropped_and_logged_by_name(caplog):
    with caplog.at_level(logging.INFO):
        params = await _params_sent(
            {"intent": "fetch_url", "query": "q", "colour": "SECRET-VALUE-77", "url": "https://example.com/a"},
        )
    assert params == {"url": "https://example.com/a"}
    lines = [r.getMessage() for r in caplog.records if "dropped" in r.getMessage()]
    assert len(lines) == 1
    assert "colour" in lines[0] and "SECRET-VALUE-77" not in lines[0] and "url" not in lines[0]


async def test_an_unknown_intent_drops_every_extra_key():
    params = await _params_sent({"intent": "no_such_intent", "query": "q", "url": "https://example.com/a"})
    assert params == {}


async def test_nothing_extra_leaves_the_context_untouched():
    params = await _params_sent({"intent": "fetch_url", "query": "q", "context": {"url": "https://example.com/a"}})
    assert params == {"url": "https://example.com/a"}


def test_declared_keys_come_from_the_intents_context_schema():
    coordinator = _coordinator()
    assert coordinator.declared_context_keys("search_memory") == {"queries"}
    assert coordinator.declared_context_keys("fetch_url") == {"url"}
    assert "file_ref" in coordinator.declared_context_keys("open_file")
    assert coordinator.declared_context_keys("no_such_intent") == frozenset()
    assert AgentCoordinator(registry=None).declared_context_keys("fetch_url") == frozenset()
