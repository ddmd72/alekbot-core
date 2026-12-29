"""
CoachingCallReaderAgent — the model call that reads the whole text of a learner's call with the voice partner and marks each
of the learner's answers.

Public interface:
    AGENT_TYPE = "coaching_call_reader"
    CoachingCallReaderAgent(config, execution_context, resolver, user_config, reading)
        .process(call_message(...)) -> AgentResponse      # success: result is what `reading.read_answer` returned
    CallReading(instruction, read_answer, response_schema, in_a_hurry)      what the caller gives for one reading
    call_message(user_id, account_id, slug, setting, talk, project_type) -> AgentMessage
    create_coaching_call_reader_agent(...) -> CoachingCallReaderAgent

In: one user message, the numbered talk as the caller wrote it. What is asked, how the answer is read and its schema are the
coaching type's own (`CallReading`, a value object of this agent alone, so it lives here), handed in by composition as the
plan checker's are, because an agent imports no type. The instruction is a text of the domain that ships with the code;
there is no Firestore prompt for this agent.

**The call** is `CoachingOneCall`'s (`infrastructure/coaching_one_call.py`): the execution setting of the message
(composition's: `BACKGROUND_EXECUTION` in a hurry, the project's own on a later try), no other
model, the cost recorded as the project's `talk_read`, an answer that cannot be read asked for again and then failed.
`in_a_hurry`: the review of the call waits for this reading, so it gets the short bounds (`COACHING_CALL_READER`).

Never routed: no intent, no manifest entry, not registered with the coordinator;
`UserAgentFactory.build_coaching_call_reader_agent` builds one per call.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Final, Mapping, Optional

from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.project import ProjectExecutionSetting
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..infrastructure.agent_config import COACHING_CALL_READER
from ..infrastructure.coaching_one_call import CoachingOneCall, OneCallFailure, project_billing_tag
from ..ports.llm_port import AgentExecutionContext
from .base_agent import BaseAgent

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from ..infrastructure.task_execution_resolver import TaskExecutionResolver

AGENT_TYPE = "coaching_call_reader"
CALL_READER_NO_INSTRUCTION: Final[str] = "CALL_READER_NO_INSTRUCTION"
CALL_READER_INVALID_OUTPUT: Final[str] = "CALL_READER_INVALID_OUTPUT"


@dataclass(frozen=True)
class CallReading:
    """See the module docstring."""

    instruction: str
    read_answer: Callable[[Any], Any]
    response_schema: Mapping[str, Any]
    in_a_hurry: bool = False


class CoachingCallReaderAgent(BaseAgent):
    """The reading's call; see the module docstring."""

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext, resolver: "TaskExecutionResolver",
                 user_config: "EffectiveConfig", reading: CallReading) -> None:
        super().__init__(config)
        bounds = COACHING_CALL_READER
        self._call = CoachingOneCall(
            resolver=resolver, user_config=user_config, log_name="CoachingCallReader",
            prompt_unavailable=CALL_READER_NO_INSTRUCTION, invalid_output=CALL_READER_INVALID_OUTPUT,
            max_tokens=bounds.max_tokens,
            call_timeout_s=bounds.first_call_timeout_s if reading.in_a_hurry else bounds.call_timeout_s,
            max_parse_retries=bounds.max_parse_retries, read_answer=reading.read_answer,
            response_schema=reading.response_schema, instruction=reading.instruction)
        self._set_execution_context(execution_context)   # breaker accounting

    async def can_handle(self, message: AgentMessage) -> bool:
        return bool(message.payload.get("text")) and bool(message.context.get("user_id"))

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """One reading. An answer that cannot be used returns a failure whose error starts with a `CALL_READER_*` code; a
        provider error propagates to `process()`."""
        slug = str(message.payload.get("slug"))
        self._on_agent_start(f"call read {slug}")
        try:
            found, tokens = await self._call.ask(
                self._call_llm, slug, message.payload["setting"], message.payload["project_type"],
                str(message.payload["text"]))
        except OneCallFailure as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))
        self._on_agent_success(len(found), tokens)
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=found,
                                     metadata={"tokens": tokens})

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        return project_billing_tag(message, ProjectSpendKind.TALK_READ)


def call_message(user_id: str, account_id: str, slug: str, setting: ProjectExecutionSetting, talk: str,
                 project_type: Optional[str] = None) -> AgentMessage:
    """The message the reading task sends: the project, the execution setting of this try, the project's type, and the talk.
    The task asks again by itself, so the call makes no transient retry of its own."""
    return AgentMessage.create(
        sender="coaching_call_read_task", recipient=f"{AGENT_TYPE}_agent_{user_id}", intent=AgentIntent.QUERY,
        payload={"slug": slug, "setting": setting, "project_type": project_type, "text": talk},
        context={"user_id": user_id, "account_id": account_id, "suppress_transient_retry": True})


def create_coaching_call_reader_agent(*, user_id: str, execution_context: AgentExecutionContext,
                                      resolver: "TaskExecutionResolver", user_config: "EffectiveConfig",
                                      reading: CallReading) -> CoachingCallReaderAgent:
    """A reader for one reading, billed under its own id."""
    config = AgentConfig(
        agent_id=f"{AGENT_TYPE}_agent_{user_id}", agent_type=AGENT_TYPE, llm_model=execution_context.model_name,
        timeout_ms=COACHING_CALL_READER.first_timeout_ms if reading.in_a_hurry else COACHING_CALL_READER.timeout_ms,
        capabilities=["coaching_call_read"],
        metadata={"description": "The reading of a call with the voice partner", "user_id": user_id})
    return CoachingCallReaderAgent(config=config, execution_context=execution_context, resolver=resolver,
                                   user_config=user_config, reading=reading)
