"""
InboxSecretaryRunner — the owner inbox secretary's agent as a `LetterReaderPort` (decisions/inbox_secretary.md).

Per call it reads the user's resolved configuration (`effective_config`), builds the agent through the context builder
(provider, tier and thinking are the user's resolved model settings; the `inbox_secretary` strategy: vision, Gemini
Flash primary, OpenAI Luna at ECO as the fallback), binds the quota service and the prompt-content store (the CompanionExtractorRunner pattern:
built outside the factory, nothing else binds them), and names the user for the call's telemetry
(`request_user_scope`). The owner's UI language travels as the prompt's `owner_language` block. The prompt-content row
is flushed before the read answers: the run task answers soon after, and Cloud Run throttles the CPU then (repo trap).

`read` never raises: a refusal of this letter (`DriveModelCallFailed`: HTTP 400/413/422, a safety stop, an empty
answer) is `LetterReading.refused`; an outage (`DriveModelUnavailable`: 429, 5xx, a timeout, an account error, a
missing prompt, no such user, the deadline) or anything unexpected is `LetterReading.unavailable`.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Optional, Sequence, Tuple

from ..agents.agent_runtime import AgentRuntime
from ..agents.inbox_secretary_agent import AGENT_TYPE, InboxSecretaryAgent
from ..domain.agent import AgentConfig
from ..domain.config_resolution import EffectiveFor
from ..domain.drive_extraction import DriveModelUnavailable
from ..domain.inbox_secretary import LetterPart, LetterReading
from ..domain.native_format import NativeFormat
from ..infrastructure.agent_config import INBOX_SECRETARY
from ..infrastructure.model_call_errors import DriveModelCallFailed
from ..ports.language_service_port import LanguageServicePort
from ..ports.letter_reader_port import LetterReaderPort
from ..ports.prompt_builder_port import PromptBuilderPort
from ..ports.prompt_content_store import PromptContentStore
from ..ports.quota_service import QuotaService
from ..ports.user_repository import UserRepository
from ..utils import telemetry
from ..utils.logger import logger


class InboxSecretaryRunner(LetterReaderPort):

    def __init__(self, context_builder: Any, user_repo: UserRepository, prompt_builder: PromptBuilderPort,
                 language_service: LanguageServicePort, quota_service: Optional[QuotaService] = None,
                 prompt_content_store: Optional[PromptContentStore] = None, *,
                 effective_config: EffectiveFor) -> None:
        self._context_builder = context_builder
        self._user_repo = user_repo
        self._prompt_builder = prompt_builder
        self._language = language_service
        self._quota_service = quota_service
        self._prompt_content_store = prompt_content_store
        self._effective_config = effective_config

    async def native_formats(self, user_id: str) -> Tuple[NativeFormat, ...]:
        context = self._context_builder.build(AGENT_TYPE, await self._effective_config(user_id))
        return tuple(context.provider.native_formats(context.model_name))

    async def read(self, user_id: str, account_id: str, *, profile: str, parts: Sequence[LetterPart], notes: str,
                   deadline_at: float) -> LetterReading:
        try:
            agent = await self._agent(user_id)
            language = await self._language.resolve_ui_language(user_id)
            remaining = deadline_at - time.time()
            if remaining <= 0:
                return LetterReading.unavailable("the run's time was up before the call")
            with telemetry.request_user_scope(user_id):
                reply = await asyncio.wait_for(
                    agent.read(profile=profile, parts=parts, notes=notes, language=language, account_id=account_id),
                    remaining)
        except DriveModelCallFailed as exc:
            return LetterReading.refused(str(exc) or type(exc).__name__)
        except DriveModelUnavailable as exc:
            return LetterReading.unavailable(str(exc) or type(exc).__name__)
        except asyncio.TimeoutError:
            return LetterReading.unavailable("the call ran past the run's deadline")
        except Exception as exc:
            logger.error(f"[InboxSecretary] user={user_id[:8]} the reading failed unexpectedly: "
                         f"{type(exc).__name__}: {exc}", exc_info=exc)
            return LetterReading.unavailable(type(exc).__name__)
        finally:
            await self._flush()
        return LetterReading.ok(reply.markdown, reply.cut)

    async def _agent(self, user_id: str) -> InboxSecretaryAgent:
        """The secretary with this user's provider, tier and thinking; DriveModelUnavailable when it cannot be built."""
        if await self._user_repo.get_user(user_id) is None:
            logger.error(f"[InboxSecretary] user {user_id[:8]} not found")
            raise DriveModelUnavailable("user not found")
        settings = await self._effective_config(user_id)
        try:
            context = self._context_builder.build(AGENT_TYPE, settings)
        except Exception as exc:
            logger.error(f"[InboxSecretary] cannot build the secretary for user {user_id[:8]}: "
                         f"{type(exc).__name__}: {exc}")
            raise DriveModelUnavailable("secretary provider unavailable") from exc
        agent = InboxSecretaryAgent(
            AgentConfig(agent_id=f"{AGENT_TYPE}_{user_id}", agent_type=AGENT_TYPE, capabilities=[AGENT_TYPE],
                        timeout_ms=INBOX_SECRETARY.call_timeout_s * 1000),
            context, self._prompt_builder, thinking=settings.agent_thinking(AGENT_TYPE))
        agent.bind_runtime(AgentRuntime(prompt_content_store=self._prompt_content_store,
                                        quota_service=self._quota_service))
        return agent

    async def _flush(self) -> None:
        if self._prompt_content_store is None:
            return
        try:
            await self._prompt_content_store.flush()
        except Exception:
            logger.warning("[InboxSecretary] prompt content flush failed", exc_info=True)
