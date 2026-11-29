"""The main service's operations backbone: the agent-task queue and the ops alert sink (`build_operations`), and the
builders of the quota service and of the billing agent the coordinator registers over it: the container builds the
quota service right after its configuration service, whose SYSTEM level the budget alert reads
(CONFIG_OVERRIDE_HIERARCHY_RFC §5 S5), and the graph builds the billing agent over the container's quota service."""
import os
from dataclasses import dataclass
from typing import Optional

from ..adapters.firestore_quota_service import FirestoreQuotaService
from ..adapters.gcp_task_queue import GcpTaskQueue
from ..adapters.slack.webhook_adapter import SlackWebhookAdapter
from ..agents.infrastructure.billing_agent import BillingAgent
from ..domain.agent import AgentConfig
from ..ports.account_repository import AccountRepository
from ..ports.alert_sink import AlertSinkPort
from ..ports.quota_service import QuotaService
from ..services.configuration_service import ConfigurationService
from ..utils.logger import logger
from .deploy_topology import DeployTopology


@dataclass(frozen=True)
class Operations:
    """`task_queue` None: no GCP project (local run). `alert_sink` None: no ops webhook; its consumers then stay quiet."""

    task_queue: Optional[GcpTaskQueue]
    alert_sink: Optional[SlackWebhookAdapter]


def build_operations(config: dict, *, topology: DeployTopology) -> Operations:
    """The queue on the deploy's region and suffix; the alert sink from the optional BILLING_SLACK_WEBHOOK_URL (read
    with os.getenv)."""
    task_queue = None
    if config.get("GOOGLE_CLOUD_PROJECT"):
        task_queue = GcpTaskQueue(
            project_id=config["GOOGLE_CLOUD_PROJECT"],
            location=topology.region,
            queue_name=f"agent-tasks-{topology.queue_suffix}",
            service_url=topology.service_url,
            service_account_email=config.get("SERVICE_ACCOUNT_EMAIL"),
        )
    else:
        logger.info("📬 Agent task queue: disabled (no GCP project)")

    # Shared by the coordinator (delegation-loop alerts), the LLM 4xx proxy, the billing summary and the budget alert.
    alert_sink = None
    alert_url = os.getenv("BILLING_SLACK_WEBHOOK_URL")
    if alert_url:
        alert_sink = SlackWebhookAdapter(alert_url)
        logger.info("✅ Ops Slack webhook configured (billing + LLM client-error alerts)")

    return Operations(task_queue=task_queue, alert_sink=alert_sink)


def build_quota_service(account_repo: AccountRepository, alert_sink: Optional[AlertSinkPort],
                        configuration: ConfigurationService) -> FirestoreQuotaService:
    """The one quota service: usage written to the account, the daily budget alert posted to `alert_sink` at the
    account's own threshold, else the SYSTEM level `configuration` resolves (cached, dropped by the admin's writes)."""
    return FirestoreQuotaService(account_repo, alert_sink=alert_sink, system_config=configuration.effective_for_system)


def build_billing_agent(quota_service: Optional[QuotaService]) -> BillingAgent:
    """The billing agent over the main service's quota service; refuses a container built without billing."""
    if quota_service is None:
        raise RuntimeError("The billing agent needs the container's quota service: build it with bill_usage=True")
    logger.info("💳 Initializing Billing Agent...")
    return BillingAgent(
        config=AgentConfig(agent_id="billing_agent", agent_type="billing", timeout_ms=None,
                           capabilities=["usage_tracking", "quota_management"]),
        quota_service=quota_service,
    )
