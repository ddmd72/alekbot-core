"""Where a session's overflow goes: a batch that leaves the sliding window goes to Alek's consolidation pipeline. Built
before the `ServiceContainer`, whose session store takes the overflow callback at construction."""
from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..adapters.firestore_channel_binding_adapter import FirestoreChannelBindingAdapter
from ..adapters.firestore_consolidation_queue import FirestoreConsolidationQueue
from ..config.environment import EnvironmentConfig
from ..ports.task_queue import TaskQueue
from ..services.channel_binding_service import ChannelBindingService
from ..services.overflow_routing_service import OverflowRoutingService
from ..utils.logger import logger


@dataclass(frozen=True)
class SessionRouting:
    """The consolidation queue an overflow lands in, the channel bindings, and the session store's overflow callback."""

    consolidation_queue: FirestoreConsolidationQueue
    channel_binding_adapter: FirestoreChannelBindingAdapter
    channel_binding_service: ChannelBindingService
    overflow_callback: Callable[..., Any]


def build_session_routing(db_client: Any, env_config: EnvironmentConfig, *,
                          task_queue: Optional[TaskQueue]) -> SessionRouting:
    logger.info("🌊 Initializing session routing: consolidation queue, channel bindings, overflow routing...")
    consolidation_queue = FirestoreConsolidationQueue(db_client=db_client, env_config=env_config)
    channel_binding_adapter = FirestoreChannelBindingAdapter(db_client=db_client, env_config=env_config)
    channel_binding_service = ChannelBindingService(port=channel_binding_adapter)
    overflow_routing_service = OverflowRoutingService(
        consolidation_queue=consolidation_queue,
        task_queue=task_queue,
    )
    return SessionRouting(
        consolidation_queue=consolidation_queue,
        channel_binding_adapter=channel_binding_adapter,
        channel_binding_service=channel_binding_service,
        overflow_callback=overflow_routing_service.route_overflow,
    )
