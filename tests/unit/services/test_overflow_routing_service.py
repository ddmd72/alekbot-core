from unittest.mock import AsyncMock

import pytest

from src.domain.consolidation import ConsolidationBatch
from src.domain.llm import Message, MessagePart
from src.services.overflow_routing_service import OverflowRoutingService

_SESSION_ID_ALEK = "user-1:C1"


def _make_messages():
    return [Message(role="user", parts=[MessagePart(text="hola")], created_at=1000.0)]


@pytest.fixture
def consolidation_queue():
    q = AsyncMock()
    q.enqueue_batch.return_value = "batch-1"
    return q


@pytest.fixture
def task_queue():
    return AsyncMock()


@pytest.fixture
def service(consolidation_queue, task_queue):
    return OverflowRoutingService(
        consolidation_queue=consolidation_queue,
        task_queue=task_queue,
    )


async def test_overflow_routes_to_alek(service, consolidation_queue, task_queue):
    await service.route_overflow("user-1", _SESSION_ID_ALEK, _make_messages())
    consolidation_queue.enqueue_batch.assert_called_once()
    batch = consolidation_queue.enqueue_batch.call_args[0][0]
    assert isinstance(batch, ConsolidationBatch)
    assert batch.user_id == "user-1"
    assert batch.session_id == _SESSION_ID_ALEK
    task_queue.enqueue_consolidation_task.assert_called_once_with(user_id="user-1")


async def test_missing_consolidation_queue_logs_and_does_not_raise(task_queue):
    service = OverflowRoutingService(consolidation_queue=None, task_queue=task_queue)
    await service.route_overflow("user-1", _SESSION_ID_ALEK, _make_messages())  # must not raise
