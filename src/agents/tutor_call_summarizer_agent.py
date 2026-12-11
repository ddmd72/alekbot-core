"""
TutorCallSummarizerAgent — the summarizer of a tutor call bound to a Learning project (alek-ops
`designs/learning_type_build_plan.md` §4). Built fresh per call by composition/companion_extractor_runner.py under the
companion type TUTOR_PROJECT_SUMMARIZER_TYPE, like LelikSummarizerAgent, and never registered or delegated to.

Its output is one JSON object whose fields `domain/tutor_call_summary.py` names. This agent only returns the object a
model wrote when it is a JSON object (one retry when it is not); whether each field is there and well formed is the
domain's check, which marks an item `incomplete` and drops nothing. The prompt is the Firestore profile
`lelik_summarizer_tutor_project`; a missing one is a failure, never an inline prompt.
"""
import json
from typing import List

from ..domain.agent import AgentConfig, AgentMessage, AgentResponse
from ..domain.companion_extraction import EXTRACTION_TASK
from ..domain.tutor_call_summary import (
    F_COULD_NOT, F_MINUTES, F_STEP_10, F_STEP_2, F_TASK, F_WORDS, TUTOR_SUMMARY_FIELDS, WORD_STATES)
from ..infrastructure.agent_config import VOICE_SUMMARIZER
from ..ports.llm_port import LLMRequest, Message, MessagePart
from ..ports.prompt_builder_port import PromptBuilderPort
from ..utils.logger import logger
from .base_agent import BaseAgent

MAX_PARSE_RETRIES = VOICE_SUMMARIZER.max_parse_retries
TUTOR_PROJECT_PROFILE = "lelik_summarizer_tutor_project"

_RESPONSE_SCHEMA = {
    "type": "object",
    "required": list(TUTOR_SUMMARY_FIELDS),
    "properties": {
        F_MINUTES: {"type": "object"},
        F_WORDS: {"type": "array", "items": {
            "type": "object", "required": ["word", "state"],
            "properties": {"word": {"type": "string"}, "state": {"type": "string", "enum": list(WORD_STATES)}}}},
        F_STEP_2: {"type": "string"},
        F_STEP_10: {"type": "string"},
        F_TASK: {"type": "string"},
        F_COULD_NOT: {"type": "array", "items": {"type": "string"}},
    },
}


class TutorCallSummarizerAgent(BaseAgent):
    MAX_TOKENS = VOICE_SUMMARIZER.max_tokens

    def __init__(self, config: AgentConfig, execution_context, prompt_builder: PromptBuilderPort) -> None:
        super().__init__(config)
        self._set_execution_context(execution_context)
        self._llm = execution_context.provider
        self.model_name = execution_context.model_name
        self.prompt_builder = prompt_builder

    async def can_handle(self, message: AgentMessage) -> bool:
        return message.payload.get("task") == EXTRACTION_TASK and bool(message.payload.get("messages"))

    async def execute(self, message: AgentMessage) -> AgentResponse:
        messages = message.payload.get("messages", [])
        if not messages:
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id,
                                         error="No messages provided in payload")
        self._on_agent_start(f"{len(messages)} turns")
        try:
            system_prompt = await self.prompt_builder.build_for_agent(
                TUTOR_PROJECT_PROFILE, user_id=message.context.get("user_id"),
                account_id=message.context.get("account_id"), include_biographical=False, include_directives=False)
        except Exception as e:
            self._on_agent_error(e, "prompt_builder")
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id,
                                         error=f"PromptBuilder failed: {e}")
        history: List[Message] = [Message(role="user", parts=[MessagePart(text=json.dumps(messages, ensure_ascii=False))])]
        try:
            for attempt in range(1, MAX_PARSE_RETRIES + 2):
                response = await self._call_llm(LLMRequest(
                    model_name=self.model_name, system_instruction=system_prompt, messages=history,
                    max_tokens=self.MAX_TOKENS, response_mime_type="application/json",
                    response_schema=_RESPONSE_SCHEMA), turn=attempt)
                raw = response.text or ""
                try:
                    parsed = self._parse_response(raw)
                except ValueError as parse_err:
                    logger.warning(f"⚠️ tutor_call_summarizer: invalid output (attempt {attempt}/{MAX_PARSE_RETRIES + 1}): {parse_err}")
                    history.append(Message(role="model", parts=[MessagePart(text=raw)]))
                    history.append(Message(role="user", parts=[MessagePart(text=(
                        f"Your previous output was not valid JSON. Error: {parse_err}. "
                        "Output ONLY the JSON object output_format describes."))]))
                    continue
                token_count = response.usage_metadata.total_tokens if response.usage_metadata else 0
                self._on_agent_success(len(raw), token_count)
                return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=parsed)
            logger.error(f"💥 tutor_call_summarizer: parse_error after {MAX_PARSE_RETRIES + 1} attempts")
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error="parse_error")
        except Exception as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))

    @staticmethod
    def _parse_response(text: str) -> dict:
        """The output object as the model wrote it; ValueError when it is not a JSON object. Its fields are checked by
        `domain.tutor_call_summary.check_tutor_summary`, not here."""
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"Non-JSON summarizer output: {e}") from e
        if not isinstance(data, dict):
            raise ValueError("Summarizer output is not a JSON object")
        return data
