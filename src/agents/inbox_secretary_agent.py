"""
InboxSecretaryAgent — reads one letter of an owner inbox envelope box for the owner's assistant
(decisions/inbox_secretary.md, docs/05_building_blocks/owner_inbox/README.md).

Public interface:
    AGENT_TYPE = "inbox_secretary"
    SecretaryReply(markdown, cut)
    InboxSecretaryAgent(config, execution_context, prompt_builder, thinking=None)
        .read(profile=, parts=, notes=, language=, account_id=) -> SecretaryReply
            raises DriveModelCallFailed (this letter cannot be read) or DriveModelUnavailable (the model, now),
            sorted by `model_call_errors.classify_model_error`

The letter goes in as the code-written notes (received time, sender, refs, identity notes), its text and files (text
already marked as outside content, native files by path); out comes free Markdown, the record the owner's assistant
reads. An answer stopped at the output limit is kept and marked `cut` (the batch then says to open the original); an
empty answer is asked once more, then raised as unusable. A safety stop is a refusal of this letter.

Not a delegation agent (no manifest descriptor, can_handle False), like the drive document reader; built per call by
`InboxSecretaryRunner` (composition) with the user's configuration. No tools, no history, no biographical context, no
user prompt overrides: the prompt is the box's profile (`build_drive_prompt`, a missing prompt is an outage) plus the
owner's language as data (`owner_language` block). The provider's SDK spans are suppressed (the letter's files would
land on them); `_call_llm` still records the call in `prompt_content`.
"""
from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence

from ..domain.agent import AgentConfig, AgentMessage, AgentResponse
from ..domain.inbox_secretary import LetterPart
from ..domain.language import LanguageCode
from ..domain.llm import FinishReason
from ..domain.owner_language_block import render_owner_language_block
from ..infrastructure.agent_config import INBOX_SECRETARY
from ..infrastructure.model_call_errors import (
    DriveInputRefused, DriveOutputInvalid, build_drive_prompt, classify_model_error,
)
from ..ports.llm_port import AgentExecutionContext, LLMRequest, Message, MessagePart
from ..ports.prompt_builder_port import PromptBuilderPort
from ..utils.logger import logger
from ..utils.telemetry import sdk_spans_suppressed
from .base_agent import BaseAgent

AGENT_TYPE = "inbox_secretary"

_TASK = "Write the record of this letter."


@dataclass(frozen=True)
class SecretaryReply:
    markdown: str
    cut: bool = False             # stopped at the output limit: the record is incomplete


class InboxSecretaryAgent(BaseAgent):

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 prompt_builder: PromptBuilderPort, thinking: Optional[str] = None) -> None:
        super().__init__(config)
        self._llm = execution_context.provider
        self._model_name = execution_context.model_name
        self._prompt_builder = prompt_builder
        self._thinking = thinking or INBOX_SECRETARY.thinking
        # Breaker accounting and the strategy's Gemini Flash fallback (the drive reader's).
        self._set_execution_context(execution_context)

    def _provider_call_scope(self) -> AbstractContextManager[Any]:
        """The SDK instrumentation would put the letter's files on a span; our own `llm.call` span still exports."""
        return sdk_spans_suppressed()

    async def can_handle(self, message: AgentMessage) -> bool:
        return False

    async def execute(self, message: AgentMessage) -> AgentResponse:
        return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id,
                                     error="InboxSecretaryAgent is not part of the delegation chain; use read()")

    async def read(self, *, profile: str, parts: Sequence[LetterPart], notes: str, language: LanguageCode,
                   account_id: str) -> SecretaryReply:
        """One letter, billed to `account_id` as its own execution."""
        with self._execution_billing_scope(account_id):
            try:
                return await self._read(profile, parts, notes, language)
            except Exception as exc:
                mapped = classify_model_error(exc, AGENT_TYPE)
                if mapped is exc:
                    raise
                raise mapped from exc
            finally:
                await self._flush_billing()

    async def _read(self, profile: str, parts: Sequence[LetterPart], notes: str,
                    language: LanguageCode) -> SecretaryReply:
        system = await build_drive_prompt(self._prompt_builder, profile,
                                          extra_static_blocks=[render_owner_language_block(language)])
        content: List[MessagePart] = [MessagePart(text=notes)]
        for part in parts:
            if part.path:
                content.append(MessagePart(file_data={"path": part.path, "mime_type": part.mime, "name": part.name}))
            else:
                content.append(MessagePart(text=part.text))
        content.append(MessagePart(text=_TASK))
        history = [Message(role="user", parts=content)]
        for attempt in range(INBOX_SECRETARY.max_empty_retries + 1):
            response = await self._call_llm(LLMRequest(
                model_name=self._model_name,
                system_instruction=system,
                messages=history,
                max_tokens=INBOX_SECRETARY.max_tokens,
                thinking=self._thinking,
                allow_provider_storage=False,   # the owner's letters: verbatim outside content
                timeout=INBOX_SECRETARY.call_timeout_s,
            ), turn=attempt + 1)
            if response.finish_reason is FinishReason.SAFETY:
                raise DriveInputRefused("the provider's safety filter stopped the answer")
            text = (response.text or "").strip()
            if text:
                return SecretaryReply(markdown=text, cut=response.finish_reason is FinishReason.MAX_TOKENS)
            logger.warning(f"[{AGENT_TYPE}] empty answer (attempt {attempt + 1})")
        raise DriveOutputInvalid("the model answered nothing")
