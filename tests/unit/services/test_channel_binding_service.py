"""
Unit tests for ChannelBindingService.

Tests caching behaviour, CRUD operations, and cache invalidation.
"""

import pytest
import time
from unittest.mock import AsyncMock

from src.domain.channel_binding import ChannelBinding
from src.ports.channel_binding_port import ChannelBindingPort
from src.services.channel_binding_service import ChannelBindingService


@pytest.fixture
def mock_port():
    port = AsyncMock(spec=ChannelBindingPort)
    port.get.return_value = None
    return port


@pytest.fixture
def service(mock_port):
    return ChannelBindingService(port=mock_port)


def _make_binding(channel_id="C123", agent_type="translator", intent="translate"):
    return ChannelBinding(
        channel_id=channel_id,
        agent_type=agent_type,
        intent=intent,
        created_by="user_abc",
    )


class TestGet:
    async def test_returns_none_when_not_bound(self, service, mock_port):
        result = await service.get("C123")
        assert result is None
        mock_port.get.assert_awaited_once_with("C123")

    async def test_returns_binding_from_port(self, service, mock_port):
        binding = _make_binding()
        mock_port.get.return_value = binding
        result = await service.get("C123")
        assert result is binding

    async def test_caches_result(self, service, mock_port):
        binding = _make_binding()
        mock_port.get.return_value = binding

        await service.get("C123")
        await service.get("C123")

        # Port called only once — second call served from cache
        assert mock_port.get.await_count == 1

    async def test_caches_none_result(self, service, mock_port):
        mock_port.get.return_value = None

        await service.get("C123")
        await service.get("C123")

        assert mock_port.get.await_count == 1

    async def test_cache_expires(self, service, mock_port):
        mock_port.get.return_value = _make_binding()
        await service.get("C123")

        # Expire cache entry
        service._cache["C123"] = (service._cache["C123"][0], time.time() - 400)

        await service.get("C123")
        assert mock_port.get.await_count == 2


class TestBind:
    async def test_saves_to_port(self, service, mock_port):
        binding = _make_binding()
        await service.bind(binding)
        mock_port.save.assert_awaited_once_with(binding)

    async def test_updates_cache(self, service, mock_port):
        binding = _make_binding()
        await service.bind(binding)

        # Should serve from cache without port call
        result = await service.get("C123")
        assert result is binding
        mock_port.get.assert_not_awaited()


class TestUnbind:
    async def test_deletes_from_port(self, service, mock_port):
        await service.unbind("C123")
        mock_port.delete.assert_awaited_once_with("C123")

    async def test_caches_none_after_unbind(self, service, mock_port):
        # First bind
        binding = _make_binding()
        await service.bind(binding)

        # Then unbind
        await service.unbind("C123")

        # get() should return None from cache, not call port
        result = await service.get("C123")
        assert result is None
        mock_port.get.assert_not_awaited()


class TestInvalidate:
    async def test_invalidate_forces_port_call(self, service, mock_port):
        mock_port.get.return_value = _make_binding()
        await service.get("C123")

        service.invalidate("C123")

        await service.get("C123")
        assert mock_port.get.await_count == 2


class TestChannelBindingPortContract:
    def test_is_abstract(self):
        with pytest.raises(TypeError):
            ChannelBindingPort()

    def test_has_required_methods(self):
        assert hasattr(ChannelBindingPort, "get")
        assert hasattr(ChannelBindingPort, "save")
        assert hasattr(ChannelBindingPort, "delete")


class TestChannelBindingDomain:
    def test_frozen(self):
        binding = _make_binding()
        with pytest.raises(AttributeError):
            binding.agent_type = "other"

    def test_fields(self):
        binding = _make_binding()
        assert binding.channel_id == "C123"
        assert binding.agent_type == "translator"
        assert binding.intent == "translate"
        assert binding.created_by == "user_abc"


class TestConditionalWrites:
    """`bind_if_absent` / `unbind_if` over a binding fake with semantics: the cache holds what was written, and a
    write that lost drops the cached entry, so the next `get` reads the store."""

    @staticmethod
    def _counted():
        from tests.support.fact_review_world import FakeChannelBindings

        class Counted(FakeChannelBindings):
            reads = 0

            async def get(self, channel_id):
                Counted.reads += 1
                return await super().get(channel_id)
        Counted.reads = 0
        return Counted()

    async def test_a_written_bind_is_cached(self):
        port = self._counted()
        service = ChannelBindingService(port=port)
        assert await service.bind_if_absent(_make_binding()) is True
        assert await service.get("C123") == _make_binding() and port.reads == 0

    async def test_a_lost_bind_drops_the_cache_and_the_next_get_reads_the_store(self):
        port = self._counted()
        service = ChannelBindingService(port=port)
        await service.get("C123")                                   # caches "unbound"
        port.bindings["C123"] = _make_binding(agent_type="tutor")   # another writer
        assert await service.bind_if_absent(_make_binding()) is False
        assert (await service.get("C123")).agent_type == "tutor" and port.reads == 2

    async def test_a_written_unbind_is_cached_and_a_lost_one_drops_the_cache(self):
        port = self._counted()
        service = ChannelBindingService(port=port)
        port.bindings["C123"] = _make_binding()
        assert await service.unbind_if("C123", kind="agent") is True
        assert await service.get("C123") is None and port.reads == 0
        port.bindings["C123"] = _make_binding(agent_type="tutor")
        assert await service.unbind_if("C123", kind="project") is False
        assert (await service.get("C123")).agent_type == "tutor" and port.reads == 1
