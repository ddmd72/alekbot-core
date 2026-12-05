"""PlaybookSelectorAgent — one selector of the project pilot (alek-ops design `project_pm_concept.md`, "Pilot"; build
plan U7).

Before the owner's turn in a project, one cheap call per group of the playbook (`common/` and the project's type
folder) answers which of the group's entries apply now, from the owner's message and the bot's last reply. The answer is
pointers only: `{"entries": [<group folder>/<file name>, ...]}`, each one of the files directly in the group folder
(the schema's enum, checked again in code). Any failure (the prompt, the call, an answer still invalid after the retry)
chooses nothing: the turn goes on without the group's pointers, and the model can still read the playbook itself.

RouterAgent's pattern (`router_agent.py`, the LLM triage): the Firestore prompt (profile `playbook_selector`, tokens
`PROTOCOL_PLAYBOOK_SELECTOR` and `OUTPUT_FORMAT_PLAYBOOK_SELECTOR`), the group's block as a static block, a JSON schema,
an ECO model (`_DEFAULT_AGENT_TIERS`, `STRATEGIES["playbook_selector"]`). Internal: not manifest-registered; composition
builds it per user and hands its `select` to Smart inside the pilot (REQ-ARCH-24: Smart never imports it).

The request's user message holds labelled values, each in `'''` quotes: `history` (the generation's earlier turns, only when there are any),
`owner_message` and `last_reply`.
"""
import json
import time
from typing import List, Optional, Sequence

from ..domain.agent import AgentConfig, AgentMessage, AgentResponse
from ..domain.playbook import PlaybookHistoryTurn
from ..domain.project_prompt import own_text
from ..domain.retry_policy import NO_RETRY_POLICY
from ..infrastructure.agent_config import PLAYBOOK_SELECTOR
from ..ports.llm_port import AgentExecutionContext, LLMRequest, Message, MessagePart
from ..ports.prompt_builder_port import PromptBuilderPort
from ..utils.logger import logger
from ..utils.telemetry import request_user_scope
from .base_agent import BaseAgent

AGENT_TYPE = "playbook_selector"


def _schema(choices: Sequence[str]) -> dict:
    return {
        "type": "object",
        "required": ["entries"],
        "properties": {
            "entries": {"type": "array", "items": {"type": "string", "enum": list(choices)}},
        },
    }


def _parse_response(text: str, choices: Sequence[str]) -> List[str]:
    """The chosen entries, in the answer's order without repeats. Raises ValueError on anything else: not JSON, not
    an object with an `entries` list of strings, or a path that is not one of the group's choices."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"not JSON: {e}") from e
    if not isinstance(payload, dict) or not isinstance(payload.get("entries"), list):
        raise ValueError('not an object with an "entries" list')
    chosen: List[str] = []
    for entry in payload["entries"]:
        if not isinstance(entry, str) or entry not in choices:
            raise ValueError(f"{entry!r} is not one of the group's entries")
        if entry not in chosen:
            chosen.append(entry)
    return chosen


class PlaybookSelectorAgent(BaseAgent):
    """Public interface: `select(...)`, returning the chosen entries (never raising for a model failure)."""

    RETRY_POLICY = NO_RETRY_POLICY
    MAX_TOKENS = PLAYBOOK_SELECTOR.max_tokens
    MAX_PARSE_RETRIES = PLAYBOOK_SELECTOR.max_parse_retries

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 prompt_builder: PromptBuilderPort) -> None:
        super().__init__(config)
        self._set_execution_context(execution_context)
        self._llm = execution_context.provider
        self.model_name = execution_context.model_name
        self.prompt_builder = prompt_builder

    async def can_handle(self, message: AgentMessage) -> bool:
        return isinstance(message.payload.get("group_block"), str)

    async def execute(self, message: AgentMessage) -> AgentResponse:
        payload = message.payload
        entries = await self.select(
            group_block=str(payload.get("group_block") or ""), choices=list(payload.get("choices") or []),
            owner_message=str(payload.get("owner_message") or ""), last_reply=str(payload.get("last_reply") or ""),
            user_id=message.context.get("user_id"), account_id=message.context.get("account_id"))
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result={"entries": entries})

    async def select(self, *, group_block: str, choices: Sequence[str], owner_message: str, last_reply: str,
                     user_id: Optional[str], account_id: Optional[str],
                     history: Sequence[PlaybookHistoryTurn] = ()) -> List[str]:
        """The entries of one group that apply now (`<group folder>/<file name>`); [] on any failure (logged)."""
        started = time.perf_counter()
        if not choices:
            return []
        try:
            system = await self.prompt_builder.build_for_agent(
                AGENT_TYPE, user_id=user_id, account_id=account_id, include_biographical=False,
                include_directives=False, include_location=False, extra_static_blocks=[group_block])
        except Exception as e:
            logger.error("[PlaybookSelector] prompt build failed; nothing chosen: %s: %s", type(e).__name__, e)
            return []
        messages = [Message(role="user", parts=[MessagePart(text=self._input(owner_message, last_reply, history))])]
        for attempt in range(1 + self.MAX_PARSE_RETRIES):
            try:
                with request_user_scope(user_id):   # called without process(): the prompt-content row names the user
                    response = await self._call_llm(self._request(system, messages, choices), turn=attempt)
            except Exception as e:
                logger.warning("[PlaybookSelector] call failed; nothing chosen: %s: %s", type(e).__name__, e)
                return []
            text = response.text or ""
            try:
                chosen = _parse_response(text, choices)
            except ValueError as e:
                logger.warning("[PlaybookSelector] invalid output on attempt %d/%d: %s",
                               attempt + 1, 1 + self.MAX_PARSE_RETRIES, e)
                messages.append(Message(role="model", parts=[MessagePart(text=text)]))
                messages.append(Message(role="user", parts=[MessagePart(text=(
                    f"Your previous output was not valid ({e}). Output only the JSON object the output format "
                    "describes: no markdown, no explanation."))]))
                continue
            logger.info("[PlaybookSelector] chosen=%s of %d ms=%d", ",".join(chosen) or "-", len(choices),
                        round((time.perf_counter() - started) * 1000))
            return chosen
        logger.error("[PlaybookSelector] parse_error after %d attempts; nothing chosen", 1 + self.MAX_PARSE_RETRIES)
        return []

    @staticmethod
    def _input(owner_message: str, last_reply: str, history: Sequence[PlaybookHistoryTurn] = ()) -> str:
        lines: List[str] = []
        for turn in history:
            if turn.owner_text:
                lines.append(f"owner: {own_text(turn.owner_text)}")
            if turn.answer:
                label = "main model" if turn.owner_text else "main model, on an event"
                lines.append(f"{label}: {own_text(turn.answer)}")
            lines.append("")
        block = "history: '''\n" + "\n".join(lines) + "'''\n\n" if lines else ""
        return f"{block}owner_message: '''\n{own_text(owner_message)}\n'''\n\nlast_reply: '''\n{own_text(last_reply)}\n'''"

    def _request(self, system: str, history: List[Message], choices: Sequence[str]) -> LLMRequest:
        return LLMRequest(
            model_name=self.model_name, system_instruction=system, messages=list(history), tools=[],
            max_tokens=self.MAX_TOKENS, disable_safety=True,
            response_mime_type="application/json", response_schema=_schema(choices),
        )
