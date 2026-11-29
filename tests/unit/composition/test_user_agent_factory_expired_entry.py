"""A request that finds the user's cache entry expired must replace its agents, not shadow them.

The TTL sweep runs every 5 minutes but lags (Cloud Run throttles CPU between requests), so a
request can arrive after `last_used + ttl` and before the sweep. `ensure_agents_for_user` then
rebuilt the set without evicting the expired one: every registration was refused ("already
registered", 13 ERRORs on 2026-10-16 08:32), the coordinator kept routing to the stale
instances, and the cache held agents the coordinator did not know.
"""
import asyncio
import time
from types import SimpleNamespace

import pytest

from src.composition.user_agent_factory import UserAgentFactory
from src.infrastructure.agent_coordinator import AgentCoordinator

USER = "u1"


def _agent(agent_id, version):
    return SimpleNamespace(
        agent_id=agent_id, agent_type=agent_id.split("_")[0],
        config=SimpleNamespace(capabilities=[]), config_version=version,
    )


def _factory():
    factory = UserAgentFactory.__new__(UserAgentFactory)
    factory.coordinator = AgentCoordinator()
    factory._cache = {}
    factory._cache_ttl = 3600
    factory._creation_locks = {}
    factory._generations = {}
    factory.built = 0

    async def fake_create(user_id):
        # Stands in for _create_and_cache_agents: registers through the real _register_agents.
        factory.built += 1
        agents = {key: _agent(f"{key}_{user_id}", factory.built)
                  for key in UserAgentFactory._EAGER_AGENT_KEYS}
        factory._register_agents(list(agents.values()))
        entry = {"last_used": time.time(), "_lazy_agent_ids": [], **agents}
        factory._cache[user_id] = entry
        return entry

    factory._create_and_cache_agents = fake_create
    return factory


@pytest.mark.asyncio
async def test_expired_entry_is_replaced_and_the_coordinator_routes_to_the_new_agents(caplog):
    factory = _factory()
    entry = await factory.ensure_agents_for_user(USER)
    entry["last_used"] = time.time() - factory._cache_ttl - 60  # expired, sweep has not run yet

    rebuilt = await factory.ensure_agents_for_user(USER)

    assert factory.built == 2
    assert factory.coordinator.get_agent(f"smart_agent_{USER}") is rebuilt["smart_agent"]
    assert factory.coordinator.get_agent(f"router_agent_{USER}").config_version == 2
    assert "already registered" not in caplog.text


@pytest.mark.asyncio
async def test_expired_entry_lazy_agents_are_unregistered_so_they_are_rebuilt():
    factory = _factory()
    entry = await factory.ensure_agents_for_user(USER)
    lazy = _agent(f"lelik_agent_{USER}", 1)
    factory.coordinator.register_agent(lazy)
    entry["_lazy_agent_ids"].append(lazy.agent_id)
    entry["last_used"] = time.time() - factory._cache_ttl - 60

    await factory.ensure_agents_for_user(USER)

    assert factory.coordinator.get_agent(lazy.agent_id) is None


@pytest.mark.asyncio
async def test_fresh_entry_is_reused_without_a_rebuild():
    factory = _factory()
    first = await factory.ensure_agents_for_user(USER)

    second = await factory.ensure_agents_for_user(USER)

    assert second is first
    assert factory.built == 1


@pytest.mark.asyncio
async def test_expiry_of_one_user_leaves_other_users_agents_registered():
    factory = _factory()
    entry = await factory.ensure_agents_for_user(USER)
    await factory.ensure_agents_for_user("u2")
    entry["last_used"] = time.time() - factory._cache_ttl - 60

    await factory.ensure_agents_for_user(USER)

    assert factory.coordinator.get_agent("smart_agent_u2") is not None


# --- The absolute maximum age (CONFIG_OVERRIDE_HIERARCHY_RFC §5, S6) ---------------------------------------------
# A cache entry ages from the start of its build and use does not refresh it: an edit made outside the administration
# area (a console write, a script) reaches a user who writes every minute within the maximum age. The clock is
# injected; nothing sleeps on the wall clock.

MAX_AGE = 3600


class _Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def _clocked_factory(clock, build_gate=None):
    factory = UserAgentFactory.__new__(UserAgentFactory)
    factory.coordinator = AgentCoordinator()
    factory._cache = {}
    factory._cache_ttl = MAX_AGE
    factory._creation_locks = {}
    factory._generations = {}
    factory._clock = clock
    factory.built = 0

    async def fake_create(user_id):
        # Stands in for _create_and_cache_agents: registers through the real _register_agents, writes the entry.
        factory.built += 1
        version = factory.built
        if build_gate is not None:
            await build_gate.wait()
        agents = {key: _agent(f"{key}_{user_id}", version) for key in UserAgentFactory._EAGER_AGENT_KEYS}
        factory._register_agents(list(agents.values()))
        entry = {"_lazy_agent_ids": [], **agents}
        factory._cache[user_id] = entry
        return entry

    factory._create_and_cache_agents = fake_create
    return factory


async def test_an_entry_used_constantly_past_the_maximum_age_is_rebuilt_once():
    clock = _Clock()
    factory = _clocked_factory(clock)
    first = await factory.ensure_agents_for_user(USER)

    for _ in range(MAX_AGE // 60 - 1):  # one use a minute, up to just before the maximum age
        clock.now += 60
        assert await factory.ensure_agents_for_user(USER) is first
    assert factory.built == 1

    clock.now += 60  # exactly the maximum age since the build started
    rebuilt = await factory.ensure_agents_for_user(USER)
    clock.now += 1
    again = await factory.ensure_agents_for_user(USER)

    assert factory.built == 2
    assert rebuilt is not first and again is rebuilt
    assert factory.coordinator.get_agent(f"smart_agent_{USER}") is rebuilt["smart_agent"]
    assert {agent.config_version for agent in factory.coordinator.agents.values()} == {2}


async def test_the_age_counts_from_the_start_of_the_build():
    clock = _Clock()
    gate = asyncio.Event()
    factory = _clocked_factory(clock, build_gate=gate)
    started_at = clock.now

    build = asyncio.create_task(factory.ensure_agents_for_user(USER))
    await asyncio.sleep(0)
    clock.now += 600  # a slow build
    gate.set()
    entry = await build

    assert entry["built_at"] == started_at
    clock.now = started_at + MAX_AGE
    await factory.ensure_agents_for_user(USER)
    assert factory.built == 2


async def test_an_unused_entry_is_swept_after_the_maximum_age_and_a_fresh_one_is_kept():
    clock = _Clock()
    factory = _clocked_factory(clock)
    await factory.ensure_agents_for_user(USER)
    clock.now += MAX_AGE - 10
    await factory.ensure_agents_for_user("u2")
    clock.now += 10

    factory._sweep_expired()

    assert USER not in factory._cache
    assert factory.coordinator.get_agent(f"smart_agent_{USER}") is None
    assert "u2" in factory._cache
    assert factory.coordinator.get_agent("smart_agent_u2") is not None


async def test_a_sweep_before_the_maximum_age_keeps_the_entry():
    clock = _Clock()
    factory = _clocked_factory(clock)
    entry = await factory.ensure_agents_for_user(USER)
    clock.now += MAX_AGE - 1

    factory._sweep_expired()

    assert factory._cache[USER] is entry


async def test_the_sweep_evicts_through_the_single_eviction_path():
    clock = _Clock()
    factory = _clocked_factory(clock)
    await factory.ensure_agents_for_user(USER)
    generation = factory._generation(USER)
    clock.now += MAX_AGE

    factory._sweep_expired()

    assert factory._generation(USER) == generation + 1


async def test_concurrent_uses_of_an_expired_entry_rebuild_it_once():
    clock = _Clock()
    gate = asyncio.Event()
    factory = _clocked_factory(clock)
    await factory.ensure_agents_for_user(USER)
    clock.now += MAX_AGE + 1

    async def gated_create(user_id, _inner=factory._create_and_cache_agents):
        await gate.wait()
        return await _inner(user_id)

    factory._create_and_cache_agents = gated_create
    calls = [asyncio.create_task(factory.ensure_agents_for_user(USER)) for _ in range(3)]
    await asyncio.sleep(0)
    gate.set()
    results = await asyncio.gather(*calls)

    assert factory.built == 2
    assert results[0] is results[1] is results[2] is factory._cache[USER]


async def test_an_entry_without_a_build_stamp_is_never_fresh():
    clock = _Clock()
    factory = _clocked_factory(clock)
    factory._cache[USER] = {"_lazy_agent_ids": []}

    await factory.ensure_agents_for_user(USER)

    assert factory.built == 1
    assert factory._cache[USER]["built_at"] == clock.now


async def test_an_entry_in_use_past_the_maximum_age_is_not_swept_and_is_rebuilt_on_its_next_use():
    clock = _Clock()
    factory = _clocked_factory(clock)
    first = await factory.ensure_agents_for_user(USER)
    clock.now += MAX_AGE - 30
    await factory.ensure_agents_for_user(USER)          # a turn uses it
    clock.now += 60                                       # past the maximum age, used 60 s ago (a call in progress)

    factory._sweep_expired()

    assert factory._cache[USER] is first
    assert factory.coordinator.get_agent(f"smart_agent_{USER}") is first["smart_agent"]
    rebuilt = await factory.ensure_agents_for_user(USER)  # the next use
    assert factory.built == 2 and rebuilt is not first
    assert factory.coordinator.get_agent(f"smart_agent_{USER}") is rebuilt["smart_agent"]


async def test_an_entry_idle_for_the_ttl_is_swept_and_one_used_within_it_is_kept():
    clock = _Clock()
    factory = _clocked_factory(clock)
    await factory.ensure_agents_for_user(USER)
    clock.now += 1800
    await factory.ensure_agents_for_user(USER)            # last use at +1800

    clock.now += MAX_AGE - 1800 + 1                       # past the maximum age, idle 1801 s
    factory._sweep_expired()
    assert USER in factory._cache

    clock.now += 1800                                     # idle for the TTL
    factory._sweep_expired()
    assert USER not in factory._cache
    assert factory.coordinator.get_agent(f"smart_agent_{USER}") is None
