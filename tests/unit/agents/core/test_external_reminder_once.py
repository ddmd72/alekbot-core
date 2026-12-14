"""A history turn wrapped as outside content (another member's message, an outside bot's) is explained to the model by
the neutral tag's reminder, once, as a static block of the system prompt; plain history adds nothing, and the email
block, which carries the reminder itself, is never joined by a second copy. Alex, Robin."""
from types import SimpleNamespace
from typing import Any

from src.agents.domain_researcher_agent import DomainResearcherAgent
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentStatus
from src.domain.bound_channel_history_turn import other_member_text
from src.domain.llm import Message, MessagePart
from src.domain.untrusted_text import EXTERNAL_REMINDER
from tests.support.scripted_llm import ScriptedLLM, execution_context, text
from tests.support.tool_e2e import FixedProjectPrompts, StubPromptBuilder, smart_message, smart_rig

ROBIN_SAYS = other_member_text("Robin", "Use the north corner for the shed.", "abcd1234abcd")
EMAILS = [{"email_id": "m1", "from": "Example Hardware Co.", "subject": "Invoice", "body": "Attached."}]


class AppendingPromptBuilder(StubPromptBuilder):
    """The stub prompt followed by the static blocks the agent passes, as the real builder places them."""

    async def build_for_agent(self, **kwargs: Any) -> str:  # type: ignore[override]
        await super().build_for_agent(**kwargs)
        return "\n".join([self.prompt, *(kwargs.get("extra_static_blocks") or [])])


class Sessions:
    def __init__(self, *history: Message) -> None:
        self._history = list(history)

    async def load_session(self, session_id: str) -> Any:
        return SimpleNamespace(history=list(self._history), metadata={})


def _said(role: str, said: str) -> Message:
    return Message(role=role, parts=[MessagePart(text=said)])


async def _smart_prompt(history=(), **context: Any) -> str:
    llm = ScriptedLLM([text("done")])
    agent = smart_rig(llm, prompt_builder=AppendingPromptBuilder(), session_store=Sessions(*history))
    assert (await agent.execute(smart_message("What next?", **context))).status == AgentStatus.SUCCESS
    return llm.requests[0].system_instruction or ""


async def test_a_member_message_in_the_history_brings_the_reminder_once():
    prompt = await _smart_prompt([_said("user", ROBIN_SAYS), _said("model", "Noted.")])
    assert prompt.count(EXTERNAL_REMINDER) == 1


async def test_plain_history_brings_no_reminder():
    prompt = await _smart_prompt([_said("user", "Plan the herb bed."), _said("model", "Noted.")])
    assert EXTERNAL_REMINDER not in prompt


async def test_the_email_block_and_a_member_turn_carry_the_reminder_exactly_once():
    prompt = await _smart_prompt([_said("user", ROBIN_SAYS)], email_for_triage=EMAILS)
    assert prompt.count(EXTERNAL_REMINDER) == 1


async def test_a_project_request_always_carries_the_reminder_once():
    """A project sends its stored prefix whole, which cannot follow one turn's history: a member's message may arrive
    at any turn, so the prefix holds the reminder whatever the history holds."""
    llm = ScriptedLLM([text("done")])
    agent = smart_rig(llm, user_id="usr-1", prompt_builder=AppendingPromptBuilder(),
                      session_store=Sessions(_said("user", ROBIN_SAYS)),
                      project_prompts=FixedProjectPrompts(("usr-1", "herb-bed")))
    await agent.execute(smart_message(
        "add a module", user_id="usr-1", account_id="acc-1", session_id="usr-1:C1", origin_platform="slack",
        origin_channel_id="C1", metadata={"channel_type": "channel"},
        history_session_id="project:usr-1:herb-bed", history_window="full"))
    assert (llm.requests[0].system_instruction or "").count(EXTERNAL_REMINDER) == 1


async def _researcher_prompt(history: list) -> str:
    llm = ScriptedLLM([text("ok")])
    agent = DomainResearcherAgent(AgentConfig(agent_id="domain_researcher_agent", agent_type="domain_researcher"),
                                  execution_context(llm, "domain_researcher"),
                                  prompt_builder=AppendingPromptBuilder(), user_id="usr-1")
    await agent.execute(AgentMessage(
        task_id="t1", sender="coordinator", recipient="agent", intent=AgentIntent.QUERY,
        payload={"query": "help me"}, context={"account_id": "acc-1", "user_id": "usr-1", "history": history}))
    return llm.requests[0].system_instruction or ""


async def test_a_bound_channel_history_with_robins_message_brings_the_reminder_once():
    history = [{"role": "user", "parts": [{"text": ROBIN_SAYS}]}, {"role": "model", "parts": [{"text": "Noted."}]}]
    assert (await _researcher_prompt(history)).count(EXTERNAL_REMINDER) == 1


async def test_a_plain_bound_channel_history_brings_no_reminder():
    assert EXTERNAL_REMINDER not in await _researcher_prompt([{"role": "user", "parts": [{"text": "hello"}]}])
