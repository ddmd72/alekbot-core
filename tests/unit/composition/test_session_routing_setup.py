"""`build_session_routing`: the overflow callback routes over the same queue the bundle hands on."""
import dataclasses

import pytest

from src.composition.session_routing_setup import build_session_routing
from src.config.environment import EnvironmentConfig
from src.services.overflow_routing_service import OverflowRoutingService
from tests.support.firestore_eval import EvalDb


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    return EnvironmentConfig()


@pytest.mark.parametrize("task_queue", [object(), None])
def test_the_callback_runs_over_the_bundles_queue(env, task_queue):
    routing = build_session_routing(EvalDb(), env, task_queue=task_queue)  # type: ignore[arg-type]

    router = routing.overflow_callback.__self__
    assert isinstance(router, OverflowRoutingService) and routing.overflow_callback == router.route_overflow
    assert router._consolidation_queue is routing.consolidation_queue
    assert router._task_queue is task_queue
    assert routing.channel_binding_service._port is routing.channel_binding_adapter


def test_the_bundle_is_frozen(env):
    routing = build_session_routing(EvalDb(), env, task_queue=None)  # type: ignore[arg-type]

    with pytest.raises(dataclasses.FrozenInstanceError):
        routing.consolidation_queue = None  # type: ignore[misc]
