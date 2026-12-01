"""
Quick Response Agent
====================

Primary role: handles complexity 1–5 requests (≈70% of traffic) with specialist delegation.

Emergency fallback role: invoked by AgentFallbackService whenever SmartAgent returns
FAILED or TIMEOUT. Quick has a fixed, conservative provider/model (no dynamic assembly
by the router) so its failure surface is deliberately smaller than Smart's.

Two scenarios where Quick acts as fallback:
1. Smart fails (any reason) → AgentFallbackService.try_quick_fallback() routes here
   with a _SYSTEM_NOTE injected so Quick formulates a graceful apology in the user's
   language instead of surfacing a raw error.
2. Smart times out → same path.

Do not simplify Quick's provider/model config or remove it without considering these
fallback scenarios — it is the last LLM-backed line before a synthetic static apology.
"""

from __future__ import annotations

import re
import asyncio
from typing import TYPE_CHECKING, Optional, Dict, Any, List
from ..base_agent import BaseAgent
from ...infrastructure.agent_config import QUICK
from ...infrastructure.agent_manifest import QUICK_RESPONSE
from ...infrastructure.delegation_engine import DelegationEngine
from ...infrastructure.turn_key import TurnKeySource, draw_turn_key
from ...infrastructure.turn_fingerprint import neutralize_history, scrub_reply
from ...domain.project import HISTORY_SESSION_ID_KEY, parse_project_session_id
from ...domain.system_fingerprint import wrap_system
from ...domain.agent import (
    AgentMessage,
    AgentResponse,
    AgentConfig,
    AgentIntent,
    RoutingMetadata,
)
from ...ports.llm_port import (
    Message,
    MessagePart,
    LLMRequest
)
from ...ports.session_store import SessionStore
from ...ports.prompt_builder_port import PromptBuilderPort
from ...ports.llm_port import AgentExecutionContext
from ...utils.logger import logger
from ...utils.llm_response_parser import extract_structured_response
from ...domain.messaging import SmartResponse
from ...domain.native_format import NATIVE_FORMATS_KEY, to_plain
from ...domain.notify_result import EMPTY_ANSWER_ERROR, TURN_CAP_ERROR, is_empty_turn

if TYPE_CHECKING:
    from ...services.history_summary_service import HistorySummaryService
    from ...infrastructure.agent_coordinator import AgentCoordinator


class QuickResponseAgent(BaseAgent):
    """
    Handles complexity 1–5 requests. Functionally identical to SmartResponseAgent
    except for the absence of a refinement loop.
    """

    _descriptor = QUICK_RESPONSE
    # The specialists it runs (the drive specialist) finish inside its own timeout (DRIVE_SPECIALIST_RFC §5.6).
    SETS_RUN_DEADLINE = True

    CONTEXT_WINDOW = QUICK.context_window
    MAX_DELEGATION_TURNS = QUICK.max_delegation_turns
    MAX_AGENT_RETRIES = QUICK.max_agent_retries
    RETRY_BACKOFF_SECONDS = QUICK.retry_backoff_seconds
    TIMEOUT_MS = QUICK.timeout_ms

    # Mirrors SmartResponseAgent._RESPONSE_SCHEMA. See its inline comment for the per-provider
    # enforcement matrix; CLAUDE.md "Agent Output Format Standards" is the authoritative source.
    _RESPONSE_SCHEMA = {
        "type": "object",
        "required": ["full_response", "response_summary", "rich_content"],
        "properties": {
            "full_response":    {"type": "string"},
            "response_summary": {"type": "string"},
            "rich_content": {
                "type": "object",
                "nullable": True,  # prompt: "type": ["object", "null"]
                "properties": {
                    "type":     {"type": "string", "enum": ["widget", "file", "table"]},
                    "fallback": {"type": "string"},
                    "data":     {"type": "object"},  # no deeper structure — Gemini nesting limit
                },
            },
            "link_list": {"type": "array"},  # flat — Gemini nesting limit; structure enforced by OUTPUT_FORMAT token
        },
    }

    def __init__(
        self,
        config: AgentConfig,
        execution_context: AgentExecutionContext,
        session_store: SessionStore,
        prompt_builder: PromptBuilderPort,
        repository: Optional[Any] = None,
        embedding_service: Optional[Any] = None,
        coordinator: "AgentCoordinator" = None,  # type: ignore
        model_name: Optional[str] = None,
        history_recent_full_turns: int = 2,
        history_summary_service: Optional[HistorySummaryService] = None,
        user_timezone: str = "UTC",
        turn_key_source: Optional[TurnKeySource] = None,
    ):
        """
        Initialize Quick Response Agent.

        Args:
            config: Agent configuration
            execution_context: Resolved provider/model context
            session_store: Session store for history management
            prompt_builder: Prompt builder for system prompts
            repository: FactRepository for semantic search
            embedding_service: EmbeddingService for semantic search
            coordinator: AgentCoordinator for billing/logging (optional)
            model_name: Model override; defaults to execution_context.model_name.
            history_recent_full_turns: Number of recent model turns to keep at full text.
            history_summary_service: Optional service for generating compact history summaries
            user_timezone: IANA timezone for message timestamps (e.g. "Europe/Madrid")
            turn_key_source: Draws the key of each execution (SYSTEM_TURN_FINGERPRINT_RFC §4.8);
                defaults to `draw_turn_key`; drawn once per `execute`.
        """
        super().__init__(config)
        self.execution_context = execution_context
        self.llm = execution_context.provider
        self._set_execution_context(execution_context)
        self.session_store = session_store
        self.prompt_builder = prompt_builder
        self.repository = repository
        self.embedding_service = embedding_service
        self.coordinator = coordinator
        self.model_name = model_name or execution_context.model_name
        self.history_recent_full_turns = history_recent_full_turns
        self.history_summary_service = history_summary_service
        self._user_timezone = user_timezone
        self._turn_key_source: TurnKeySource = turn_key_source or draw_turn_key

        # Extract user_id from config metadata
        self.user_id = config.metadata.get("user_id")

        logger.info(
            f"⚡ QuickResponseAgent initialized (model={self.model_name}, user={self.user_id[:8] if self.user_id else 'NONE'})"
        )
    
    async def can_handle(self, message: AgentMessage) -> bool:
        """
        QuickResponseAgent handles QUERY intents routed as simple.
        
        Args:
            message: Agent message to evaluate
            
        Returns:
            True if this is a simple query
        """
        if message.intent != AgentIntent.QUERY:
            return False

        text = message.payload.get("text", "")
        parts = message.context.get("current_message_parts", [])
        return bool(text) or bool(parts)
    
    async def execute(self, message: AgentMessage) -> AgentResponse:
        """
        Generate quick response using flash LLM model.
        
        Args:
            message: Agent message containing text query
            
        Returns:
            AgentResponse with LLM response
        """
        text = message.payload.get("text", "")
        session_id = message.context.get(HISTORY_SESSION_ID_KEY) or message.context.get("session_id")
        user_id = message.context.get("user_id")
        account_id = message.context.get("account_id")
        routing_metadata = RoutingMetadata.from_dict(message.context.get("routing", {}))
        self.config.metadata["user_tone"] = routing_metadata.user_tone

        self._on_agent_start(text)

        try:
            turn_key = self._turn_key_source()  # local only: never self.*, never message.context
            enriched_context = message.context.get("enriched_context")

            cached_biographical = []
            if account_id and self.repository:
                try:
                    cached_biographical = await self.repository.get_biographical_context_cached(
                        owner_id=account_id,
                        limit=100
                    )
                except Exception as e:
                    logger.warning(f"⚡ [QuickResponseAgent] Failed to load biographical: {e}")

            biographical_facts = self.prompt_builder.merge_enriched_context_with_biographical(
                enriched_context=enriched_context,
                cached_biographical=cached_biographical
            )
            
            if enriched_context and enriched_context.get("facts"):
                logger.info(
                    "⚡ [QuickResponseAgent] Merged context: %s biographical + %s semantic = %s total",
                    len(cached_biographical),
                    len(enriched_context.get("facts", [])),
                    len(biographical_facts)
                )

            agent_notes = message.context.get("agent_notes") or []
            prompt_user_id = self.user_id or user_id
            system_prompt = await self.prompt_builder.build_for_agent(
                agent_type="quick",
                user_id=prompt_user_id,
                account_id=account_id,
                routing_metadata=routing_metadata,
                capabilities=self.execution_context.capabilities,
                biographical_facts=biographical_facts,  # Enriched with semantic context
                kb_preamble=True,
                agent_notes=agent_notes,
                session_key=turn_key,
            )
            
            current_message_parts = message.context.get("current_message_parts", [])
            conversation_history = await self._load_conversation_context(
                session_store=self.session_store,
                session_id=session_id,
                current_message_parts=current_message_parts,
                context_window=self.CONTEXT_WINDOW
            )
            conversation_history, neutralised = neutralize_history(conversation_history)
            if neutralised:
                logger.warning("[QuickResponseAgent] neutralised %d system-tag look-alikes in history", neutralised)
            # Inject behavioral anchor (information-gap + posture rules) into the
            # latest user message — in-memory only, never persisted to history.
            conversation_history = self._inject_user_turn_anchor(conversation_history)
            fallback_note = message.context.get("fallback_note")
            if isinstance(fallback_note, str) and fallback_note and conversation_history:
                last = conversation_history[-1]
                keyed = MessagePart(text=wrap_system(fallback_note, turn_key))
                conversation_history[-1] = last.model_copy(update={"parts": [*last.parts, keyed]})

            logger.debug(
                f"⚡ [QuickResponseAgent] Context: {len(conversation_history)} messages, "
                f"prompt size: {len(system_prompt)} chars"
            )

            engine = DelegationEngine(self.coordinator)
            base_request = LLMRequest(
                model_name=self.model_name,
                system_instruction=system_prompt,
                messages=conversation_history,
                tools=await self._get_quick_tool_declarations(prompt_user_id),
                response_schema=self._RESPONSE_SCHEMA,
                turn_key=turn_key,
            )
            delegation_result = await engine.execute(
                call_llm=self._call_llm,
                base_request=base_request,
                context={
                    **message.context,
                    NATIVE_FORMATS_KEY: to_plain(self.llm.native_formats(self.model_name)),
                },
                max_turns=self.MAX_DELEGATION_TURNS,
                intent_remap=dict(self._descriptor.intent_remap),
                intent_fanout=dict(self._descriptor.intent_fanout),
                calling_agent_id=self.agent_id,
                max_retries=self.MAX_AGENT_RETRIES,
                retry_backoff=self.RETRY_BACKOFF_SECONDS,
                terminal_tool="deliver_response",
                turn_key=turn_key,
            )

            if delegation_result.failed:
                return AgentResponse.failure(
                    task_id=message.task_id,
                    agent_id=self.agent_id,
                    error=TURN_CAP_ERROR,
                )

            # Parse response text into SmartResponse
            user_text, history_summary, rich, link_list = extract_structured_response(
                delegation_result.terminal_tool_args, delegation_result.text
            )
            final_rich = rich if rich else delegation_result.structured_data
            smart_response = SmartResponse(text=user_text or "", structured_data=final_rich, link_list=link_list)
            smart_response, history_summary, scrubbed = scrub_reply(smart_response, history_summary, turn_key)
            if scrubbed:
                logger.warning("[QuickResponseAgent] scrubbed %d key/tag spellings from the reply", scrubbed)
            final_rich = smart_response.structured_data
            total_tokens = delegation_result.total_tokens
            delivery_items = delegation_result.delivery_items

            if smart_response.text:
                smart_response.text = self._sanitize_response(smart_response.text)

            # An answer the user would see as nothing is a failure, not a silent success.
            if (not smart_response.text.strip() and delegation_result.async_dispatches):
                logger.info("empty_text_after_async agent=%s intents=%s",
                            self.agent_id, delegation_result.async_dispatches)
            if is_empty_turn(smart_response.text, final_rich, delegation_result.delivery_items,
                             delegation_result.async_dispatches):
                logger.error(
                    "empty_answer agent=%s model=%s terminal=%s",
                    self.agent_id, self.model_name, delegation_result.terminal_tool_args is not None,
                    extra={"event": "empty_answer", "agent_id": self.agent_id,
                           "via_terminal_tool": delegation_result.terminal_tool_args is not None},
                )
                return AgentResponse.failure(
                    task_id=message.task_id, agent_id=self.agent_id, error=EMPTY_ANSWER_ERROR,
                )

            # Post-processing: fire-and-forget history summary (plain-text path).
            summary_task = None
            if not history_summary and smart_response.text and self.history_summary_service:
                summary_task = asyncio.create_task(
                    self.history_summary_service.summarize_model_response(smart_response.text)
                )

            self._on_agent_success(len(smart_response.text), total_tokens, output_text=smart_response.text)

            metadata = {
                "model": self.model_name,
                "tokens": total_tokens,
                "response_length": len(smart_response.text)
            }
            if history_summary:
                metadata["response_summary"] = history_summary
            if summary_task:
                metadata["response_summary_task"] = summary_task
            if delegation_result.history_contexts:
                metadata.update(delegation_result.history_contexts)
                logger.info(
                    "💾 [QuickResponseAgent] history_contexts set: %s",
                    {k: len(v) for k, v in delegation_result.history_contexts.items()}
                )

            return AgentResponse.success(
                task_id=message.task_id,
                agent_id=self.agent_id,
                result=smart_response,
                confidence=1.0,
                metadata=metadata,
                delivery_items=delivery_items,
            )
            
        except Exception as e:
            self._on_agent_error(e)
            return AgentResponse.failure(
                task_id=message.task_id,
                agent_id=self.agent_id,
                error=f"Quick response failed: {str(e)}"
            )
    
    async def _load_conversation_context(
        self,
        session_store: SessionStore,
        session_id: str,
        current_message_parts: List[MessagePart],
        context_window: int
    ) -> List[Message]:
        """Load and prepare conversation context. A failed session load answers without history."""
        try:
            session = await session_store.load_session(session_id)
        except Exception as e:
            if parse_project_session_id(session_id) is not None:
                # A project history that cannot be read fails the turn: no answer on an empty history (PROJECT_CHANNELS_RFC §5.2).
                logger.error(f"❌ [QuickResponseAgent] project history {session_id} unreadable: {e}")
                raise
            logger.warning(f"⚠️ [QuickResponseAgent] session load failed, answering without history: {e}")
            session = None
        history = session.history[-context_window:] if session and session.history else []

        # Apply tiered loading: recent turns use full_text, older turns use summary
        history = self._apply_history_tier(history, self.history_recent_full_turns)

        # Add current message
        current_msg = Message(role="user", parts=current_message_parts)
        history.append(current_msg)

        return self._inject_timestamps(history)

    async def _load_history(self, session_id: str) -> List[Message]:
        """
        Load session history from store.
        
        Args:
            session_id: Session identifier
            
        Returns:
            List of messages (truncated to context window)
        """
        if not session_id or not self.session_store:
            return []
        
        try:
            session = await self.session_store.load_session(session_id)
            history = session.history if session else []
            
            # Truncate to context window
            return history[-self.CONTEXT_WINDOW:]
            
        except Exception as e:
            logger.warning(f"⚠️ Failed to load session history: {e}")
            return []
    

    async def _get_quick_tool_declarations(self, user_id: Optional[str]) -> List[Dict[str, Any]]:
        """Build tool declarations from AgentRegistry (all non-internal intents the user's profile has on). The
        declaration says so when the profile removed an intent."""
        if not self.coordinator:
            return [self._build_delegate_tool_declaration([])]
        available_intents = await self.coordinator.available_intents_for(self._descriptor, user_id)
        turned_off = len(available_intents) < len(self.coordinator.get_available_intents_for(self._descriptor))
        return [self._build_delegate_tool_declaration(available_intents, turned_off)]

    def _sanitize_response(self, text: str) -> str:
        """Remove tool_code blocks, API references, and empty lines from LLM output."""
        if not text:
            return text
        
        stripped_text = text.strip()
        
        # Reject if just "tool_code"
        if stripped_text.lower() == "tool_code":
            return ""
        
        # Remove tool_code print statements
        text = re.sub(
            r"tool_code\s*\n\s*print\([^\n]+\)", 
            "", 
            text, 
            flags=re.IGNORECASE
        )
        
        # Remove API references
        text = re.sub(
            r"\bdefault_api\.\w+\b", 
            "", 
            text, 
            flags=re.IGNORECASE
        )
        
        # Remove tool references
        text = re.sub(
            r"ask_web_search_agent", 
            "", 
            text, 
            flags=re.IGNORECASE
        )
        
        return text.strip()
    

def create_quick_response_agent(
    execution_context: AgentExecutionContext,
    session_store: SessionStore,
    prompt_builder: PromptBuilderPort,
    repository: Optional[Any] = None,
    embedding_service: Optional[Any] = None,
    coordinator: "AgentCoordinator" = None,  # type: ignore
    user_id: Optional[str] = None,
    model_name: Optional[str] = None,
    history_recent_full_turns: int = 2,
    history_summary_service: Optional[HistorySummaryService] = None,
    user_timezone: str = "UTC",
) -> QuickResponseAgent:
    """
    Factory function to create QuickResponseAgent.
    
    Args:
        execution_context: Resolved provider/model context
        session_store: Session store for history
        prompt_builder: Prompt builder for system prompts
        repository: FactRepository for semantic search
        embedding_service: EmbeddingService for semantic search
        coordinator: AgentCoordinator (optional)
        user_id: User ID for agent naming (optional)
        model_name: Model override (optional).
    """
    agent_id = f"quick_response_agent_{user_id}" if user_id else "quick_response_agent"
    
    config = AgentConfig(
        agent_id=agent_id,
        agent_type="quick_response",
        llm_model=model_name or execution_context.model_name,
        timeout_ms=QuickResponseAgent.TIMEOUT_MS,
        capabilities=["fast_response", "simple_queries"],
        metadata={
            "description": "Fast LLM responses for simple queries",
            "user_id": user_id
        }
    )
    
    return QuickResponseAgent(
        config=config,
        execution_context=execution_context,
        session_store=session_store,
        prompt_builder=prompt_builder,
        repository=repository,
        embedding_service=embedding_service,
        coordinator=coordinator,
        model_name=model_name,
        history_recent_full_turns=history_recent_full_turns,
        history_summary_service=history_summary_service,
        user_timezone=user_timezone,
    )
