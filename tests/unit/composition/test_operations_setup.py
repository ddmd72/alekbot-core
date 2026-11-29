"""`build_operations`: the agent-task queue only with a GCP project, the ops alert sink only with its webhook knob; the
one quota service (posting to that sink) and the billing agent over it are built by the container and the graph."""
import importlib.util

import pytest

from src.adapters.slack.webhook_adapter import SlackWebhookAdapter
from src.composition import operations_setup
from src.composition.deploy_topology import DeployTopology
from src.composition.operations_setup import build_operations

TOPOLOGY = DeployTopology(service_url="https://svc.example.test", queue_suffix="dev", region="region-1",
                          slack_intake_region="region-2")


class _Recorded:
    def __init__(self, *args, **kwargs):
        self.args, self.kwargs = args, kwargs


@pytest.fixture
def ops(monkeypatch):
    monkeypatch.setattr(operations_setup, "GcpTaskQueue", _Recorded)
    monkeypatch.delenv("BILLING_SLACK_WEBHOOK_URL", raising=False)

    def build(config=None):
        return build_operations(config or {}, topology=TOPOLOGY)
    return build


async def test_with_a_project_the_queue_names_the_deploy_region_suffix_and_service(ops):
    built = ops({"GOOGLE_CLOUD_PROJECT": "project-1", "SERVICE_ACCOUNT_EMAIL": "worker@example.test"})

    assert built.task_queue.kwargs == {"project_id": "project-1", "location": "region-1", "queue_name": "agent-tasks-dev",
                                       "service_url": "https://svc.example.test",
                                       "service_account_email": "worker@example.test"}


async def test_without_a_project_there_is_no_queue(ops):
    assert ops({}).task_queue is None


async def test_the_webhook_knob_gives_one_alert_sink(ops, monkeypatch):
    # S5: the quota service and the billing agent left the bundle; that the graph's quota service posts to this one
    # sink is asserted on the graph (test_application_graph_wiring), the builders' own wiring below
    monkeypatch.setenv("BILLING_SLACK_WEBHOOK_URL", "https://hooks.example.test/ops")

    built = ops()

    assert isinstance(built.alert_sink, SlackWebhookAdapter)
    assert built.alert_sink._webhook_url == "https://hooks.example.test/ops"


async def test_without_the_webhook_knob_there_is_no_alert_sink(ops):
    assert ops().alert_sink is None


async def test_operations_build_no_logging_agent(ops):
    assert not hasattr(ops(), "logger_agent")
    assert importlib.util.find_spec("src.adapters.gcp_log_sink") is None


# The quota service and the billing agent: the container builds the one quota service right after its configuration
# service (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S5), the graph the billing agent over it.

class _Configuration:
    async def effective_for_system(self):
        return "SYSTEM LEVEL"


async def test_the_quota_service_posts_to_the_sink_and_reads_the_system_level_of_the_configuration_service():
    from src.composition.operations_setup import build_quota_service
    sink, configuration = SlackWebhookAdapter("https://hooks.example.test/ops"), _Configuration()
    quota = build_quota_service("ACCOUNTS", sink, configuration)  # type: ignore[arg-type]
    assert quota.account_repo == "ACCOUNTS" and quota.alert_sink is sink
    assert await quota._system_config() == "SYSTEM LEVEL"
    assert build_quota_service("ACCOUNTS", None, configuration).alert_sink is None  # type: ignore[arg-type]


def test_the_billing_agent_records_through_the_quota_service_it_is_given_and_needs_one():
    from src.composition.operations_setup import build_billing_agent
    quota = object()
    agent = build_billing_agent(quota)  # type: ignore[arg-type]
    assert agent.quota_service is quota and agent.config.agent_id == "billing_agent"
    with pytest.raises(RuntimeError, match="bill_usage=True"):
        build_billing_agent(None)
