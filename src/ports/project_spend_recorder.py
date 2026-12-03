"""Port: where an execution's cost is recorded for the project it was work of (PROJECT_CHANNELS_RFC, "Delta as built:
S6"). `BaseAgent._flush_billing` calls it beside the account's usage counters; the project store reads it back
(`ProjectStorePort.get_spend`)."""
from abc import ABC, abstractmethod
from datetime import date

from ..domain.project_spend import ProjectBillingTag


class ProjectSpendRecorder(ABC):
    """Adds one execution's cost to its project's spend record."""

    @abstractmethod
    async def record(self, tag: ProjectBillingTag, cost_usd: float, day: date) -> None:
        """Add `cost_usd` to the project's total, to `tag.kind`'s total, and to `day`'s total and `day`'s part of
        `tag.kind`, without a read (concurrent executions of one project add up, none is lost). Backend errors
        propagate; the caller logs and drops them (billing never breaks a response)."""
