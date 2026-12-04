"""BaseAgent's per-project spend record (PROJECT_CHANNELS_RFC "Delta as built: S6"): an execution whose context reads a
project's history is that project's `turn` work, every execution under it (awaited inline or gathered as Tasks) records
its own cost under the same tag, an execution of the main chat records nothing per project, and a failed project write
never breaks the flush or the account's record.

The recorder is the real `FirestoreProjectStore` on the evaluating Firestore fake; assertions are on the stored spend
document and on what each execution billed the account (a recording `QuotaService`)."""
import asyncio
from datetime import date
from typing import List, Optional, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

import src.agents.base_agent as base_agent_module
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.agents.agent_runtime import AgentRuntime
from src.agents.base_agent import BaseAgent
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse, AgentStatus
from src.domain.project import HISTORY_SESSION_ID_KEY, PROJECT_RUN_SLUG_KEY, project_session_id
from src.domain.project_spend import ProjectBillingTag, ProjectSpendKind
from src.ports.llm_port import LLMRequest, LLMResponse, UsageMetadata
from src.ports.project_spend_recorder import ProjectSpendRecorder
from src.ports.quota_service import QuotaService
from tests.support.clock_instants import UTC_MIDNIGHT, pin_datetime
from tests.support.firestore_eval import EvalDb

USER, ACCOUNT, SLUG = "u1", "acc-1", "garden-shed"
DAY = UTC_MIDNIGHT.utc.date().isoformat()   # the UTC day the pinned clock is in
USAGE = UsageMetadata(prompt_tokens=1000, completion_tokens=500, total_tokens=1500)


class _Quota(QuotaService):
    def __init__(self) -> None:
        self.costs: List[Tuple[str, float]] = []

    async def record_usage(self, account_id: str, model: str, tokens: int, cost: float) -> None:
        self.costs.append((account_id, cost))


class _BrokenRecorder(ProjectSpendRecorder):
    def __init__(self) -> None:
        self.calls = 0

    async def record(self, tag: ProjectBillingTag, cost_usd: float, day: date) -> None:
        self.calls += 1
        raise RuntimeError("firestore down")


class _Agent(BaseAgent):
    """One model call per execution, then its children: awaited one by one (`inline`) or gathered (`gathered`)."""

    def __init__(self, agent_id: str) -> None:
        super().__init__(AgentConfig(agent_id=agent_id, agent_type="mock", llm_model="claude-sonnet-4-6"))
        self.inline: List["_Agent"] = []
        self.gathered: List["_Agent"] = []
        self.child_history: Optional[str] = None     # the history id the children's messages carry

    async def can_handle(self, message: AgentMessage) -> bool:
        return True

    async def execute(self, message: AgentMessage) -> AgentResponse:
        await self._call_llm(LLMRequest(model_name="claude-sonnet-4-6", messages=[]), turn=1)
        for child in self.inline:
            await child.process(_message(self.child_history))
        if self.gathered:
            await asyncio.gather(*(child.process(_message(self.child_history)) for child in self.gathered))
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result="ok")


def _message(history_session_id: Optional[str] = None) -> AgentMessage:
    """A message as a delegated specialist gets it (no history id) or as a turn gets it (with one)."""
    context = {"account_id": ACCOUNT, "user_id": USER}
    if history_session_id is not None:
        context[HISTORY_SESSION_ID_KEY] = history_session_id
    return AgentMessage.create(sender="test", recipient="agent", intent=AgentIntent.QUERY, payload={"query": "q"},
                               context=context)


def _llm() -> MagicMock:
    async def generate(request):
        await asyncio.sleep(0)      # yield, so gathered executions interleave
        return LLMResponse(text="answer", usage_metadata=USAGE)

    llm = MagicMock()
    llm.generate_content = AsyncMock(side_effect=generate)
    return llm


class World:
    def __init__(self, monkeypatch) -> None:
        self.db = EvalDb()
        self.store = FirestoreProjectStore(self.db, "eval_projects")
        self.quota = _Quota()
        pin_datetime(monkeypatch, base_agent_module, UTC_MIDNIGHT)

    def agent(self, agent_id: str, recorder: Optional[ProjectSpendRecorder] = None) -> _Agent:
        agent = _Agent(agent_id)
        agent.llm = _llm()
        agent.bind_runtime(AgentRuntime(quota_service=self.quota,
                                        project_spend=recorder if recorder is not None else self.store))
        return agent

    def spend_doc(self, slug: str = SLUG) -> Optional[dict]:
        return self.db.collection(f"eval_projects/{USER}:{slug}/usage").docs.get("summary")

    def billed(self) -> List[float]:
        costs = [cost for _, cost in self.quota.costs]
        assert costs and all(cost > 0 for cost in costs), "every execution billed a priced cost"
        return costs


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


PROJECT_TURN = project_session_id(USER, SLUG)


async def test_an_execution_in_a_project_history_records_its_cost_under_turn(world):
    response = await world.agent("smart").process(_message(PROJECT_TURN))
    assert response.status == AgentStatus.SUCCESS
    [cost] = world.billed()
    assert world.spend_doc() == {"total_usd": cost, "by_kind": {"turn": cost},
                                 "by_day": {DAY: {"total": cost, "turn": cost}}}


@pytest.mark.parametrize("how", ["inline", "gathered"])
async def test_specialists_inside_a_project_turn_record_their_own_cost_under_turn_once(world, how):
    smart = world.agent("smart")
    children = [world.agent("search"), world.agent("drive")]
    setattr(smart, how, children)
    await smart.process(_message(PROJECT_TURN))
    costs = world.billed()
    assert len(costs) == 3                          # Smart and both specialists, each billed its own execution once
    doc = world.spend_doc()
    assert doc["total_usd"] == pytest.approx(sum(costs))      # no execution counted twice, none lost
    assert doc["by_kind"] == {"turn": pytest.approx(sum(costs))}
    assert doc["by_day"][DAY]["turn"] == pytest.approx(sum(costs))


async def test_a_specialist_whose_own_context_names_another_project_stays_on_the_outer_turn(world):
    smart = world.agent("smart")
    smart.inline = [world.agent("search")]
    smart.child_history = project_session_id(USER, "herb-bed")
    await smart.process(_message(PROJECT_TURN))
    assert world.spend_doc()["total_usd"] == pytest.approx(sum(world.billed()))
    assert world.spend_doc("herb-bed") is None


async def test_a_main_chat_execution_records_nothing_per_project(world):
    smart = world.agent("smart")
    smart.gathered = [world.agent("search")]
    await smart.process(_message(f"{USER}:D0DM1"))      # a channel session id, not a project's
    await world.agent("quick").process(_message())
    assert len(world.billed()) == 3                     # the account is billed as before
    assert world.db.collection(f"eval_projects/{USER}:{SLUG}/usage").docs == {}


async def test_a_recorder_failure_breaks_neither_the_response_nor_the_account_record(world, caplog):
    broken = _BrokenRecorder()
    smart = world.agent("smart", recorder=broken)
    smart.inline = [world.agent("search", recorder=broken)]
    response = await smart.process(_message(PROJECT_TURN))
    assert response.status == AgentStatus.SUCCESS
    assert len(world.billed()) == 2 and broken.calls == 2
    assert "project spend of garden-shed (turn) not recorded" in caplog.text


async def test_an_execution_with_no_tokens_records_nothing(world):
    agent = world.agent("smart")
    agent.llm.generate_content = AsyncMock(return_value=LLMResponse(text="", usage_metadata=UsageMetadata()))
    await agent.process(_message(PROJECT_TURN))
    assert world.quota.costs == [] and world.spend_doc() is None


def _reminder_run(slug: Optional[str], history_session_id: Optional[str] = None) -> AgentMessage:
    """A run `notify` started for a project's own reminder (PROJECT_INBOX_RFC §4.2): `project_run_slug` names the
    project; with no workroom the history is the main chat's."""
    message = _message(history_session_id if history_session_id is not None else f"{USER}:D0DM1")
    message.context["run_origin"] = "background:execute_reminder"
    if slug is not None:
        message.context[PROJECT_RUN_SLUG_KEY] = slug
    return message


async def test_a_project_reminder_fired_in_the_main_chat_is_that_projects_turn_spend(world):
    smart = world.agent("smart")
    smart.inline = [world.agent("projects")]             # a send to another project's inbox, made inside the run
    await smart.process(_reminder_run(SLUG))
    costs = world.billed()
    assert world.spend_doc()["by_kind"] == {"turn": pytest.approx(sum(costs))}
    assert world.spend_doc("community-garden") is None


async def test_a_send_from_a_workroom_is_the_sending_projects_turn_spend_never_the_addressees(world):
    smart = world.agent("smart")
    smart.inline = [world.agent("projects")]             # the projects specialist, delegated from the garden-shed turn
    await smart.process(_message(PROJECT_TURN))
    assert world.spend_doc()["total_usd"] == pytest.approx(sum(world.billed()))
    assert world.spend_doc("community-garden") is None


def test_the_tag_of_a_project_run_names_its_project_and_the_history_id_wins():
    agent = _Agent("smart")
    tag = ProjectBillingTag(user_id=USER, slug=SLUG, kind=ProjectSpendKind.TURN)
    assert agent._project_billing_tag(_reminder_run(SLUG)) == tag
    assert agent._project_billing_tag(_reminder_run("herb-bed", PROJECT_TURN)) == tag
    assert agent._project_billing_tag(_reminder_run("Not A Slug")) is None
    assert agent._project_billing_tag(_reminder_run(None)) is None


def test_the_default_tag_is_read_from_the_project_history_id():
    agent = _Agent("smart")
    assert agent._project_billing_tag(_message(PROJECT_TURN)) == ProjectBillingTag(
        user_id=USER, slug=SLUG, kind=ProjectSpendKind.TURN)
    assert agent._project_billing_tag(_message(f"{USER}:C0SHED")) is None
    assert agent._project_billing_tag(_message()) is None
