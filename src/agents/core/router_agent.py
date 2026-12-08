"""
Router Agent
============

Classifies incoming messages and routes them to appropriate agents.
This is the entry point for all user queries in the agent network.

NO LLM required - uses rule-based classification for speed.
"""

import asyncio
import json
import re
from dataclasses import asdict, replace
from datetime import datetime, timezone
from typing import Optional, Set, List, TYPE_CHECKING
from ..base_agent import BaseAgent
from ...domain.agent_note import AgentNote
from ...domain.retry_policy import NO_RETRY_POLICY
from ...domain.agent import (
    AgentMessage,
    AgentResponse,
    AgentConfig,
    AgentIntent,
    RoutingMetadata
)
from ...domain.tone import UserTone, build_routing_metadata
from ...domain.task_complexity import TaskComplexity
from ...ports.llm_port import Message, MessagePart, LLMRequest
from ...ports.session_store import SessionStore
from ...ports.repository import FactRepository
from ...ports.embedding_service import EmbeddingService
from ...ports.fact_search_port import FactSearchPort
from ...domain.request_context import get_current_account_id
from ...domain.search import EnrichedContext, EnrichedFact
from ...domain.fact_query import FactQuery
from ...domain.search_moment import DEFAULT_DEPTH, Moment, owner_moment
from ...domain.settings import SearchConfig
from ...ports.prompt_builder_port import PromptBuilderPort
from ...ports.llm_port import AgentExecutionContext
from ...ports.agent_note_port import AgentNotePort
from ...utils.logger import logger
from ...infrastructure.agent_config import ROUTER

if TYPE_CHECKING:
    from ...infrastructure.agent_coordinator import AgentCoordinator
    from ..fact_query_slots_agent import FactQuerySlotsAgent


class RouterAgent(BaseAgent):
    """
    Router Agent - classifies and routes messages to specialized agents.

    Retry: NO_RETRY_POLICY (router must stay fast — a transient retry
    here would push triage latency into territory that defeats the
    whole "fast triage" point of having Router at all).
    
    Responsibilities:
    - Classify messages as simple vs complex
    - Detect personal data queries (need memory search)
    - Detect external data queries (need web search)
    - Route to QuickResponseAgent or SmartResponseAgent
    
    Does NOT require LLM - pure rule-based classification.
    
    Classification Logic:
    - Simple requests → QuickResponseAgent (fast, cheap)
    - Complex requests → SmartResponseAgent (reasoning, tools)
    
    Example simple requests:
    - Greetings: "Hi", "Hello"
    - Acknowledgments: "Ok", "Thanks"
    - Simple questions with quick answers

    Example complex requests:
    - Personal data queries: "What coffee do I usually order?"
    - External data queries: "What's the weather in Springfield?"
    - Multi-step reasoning: "Compare these two options..."
    """

    RETRY_POLICY = NO_RETRY_POLICY


    CONTEXT_WINDOW = ROUTER.context_window
    BIOGRAPHICAL_LIMIT = ROUTER.biographical_limit

    # Simple phrases that don't require complex processing
    SIMPLE_PHRASES: Set[str] = {
        # Ukrainian
        "привіт", "привет", "прив", 
        "ок", "окей", "добре", "гаразд",
        "дякую", "спасибі", "спасибо",
        "бувай", "до побачення", "пока",
        "доброго ранку", "добрий ранок", "добрий вечір", "добрий день",
        "як справи", "як справи?",
        "ага", "угу", "ясно", "зрозуміло",
        # Russian
        "привет", "приветик",
        "спасибо", "благодарю",
        "до свидания", "пока",
        "доброе утро", "добрый день", "добрый вечер",
        "как дела", "как дела?",
        # English
        "hello", "hi", "hey",
        "ok", "okay",
        "thanks", "thank you",
        "bye", "goodbye",
        "good morning", "good evening",
        "how are you", "what's up"
    }
    
    # Short acknowledgment phrases
    SHORT_ACKNOWLEDGMENTS: Set[str] = {
        "ок", "ага", "угу", "да", "так", 
        "ні", "нет", "no", "yes", "ok",
        "добре", "хорошо", "fine"
    }
    
    # Keywords indicating personal data queries (need memory search)
    PERSONAL_KEYWORDS: Set[str] = {
        # Ukrainian
        "мій", "моя", "моє", "мої", "мене", "мені",
        "у мене", "в мене",
        # Russian  
        "мой", "моя", "моё", "мои", "меня", "мне",
        "у меня",
        # English
        "my", "mine", "me"
    }
    
    # Keywords indicating external search needed
    EXTERNAL_SEARCH_KEYWORDS: Set[str] = {
        # Commands
        "поищи", "найди", "пошукай", "пошук", "поиск",
        "гугл", "гугли", "погугли", "search", "find", "look up",
        # Topics requiring external data
        "погода", "прогноз", "weather", "forecast",
        "новости", "news", "новини",
        "курс", "rate", "price", "ціна", "цена", "стоимость", "вартість",
        "купить", "заказать", "delivery", "доставка",
        "рейс", "flight", "отель", "hotel", "готель",
        "ресторан", "restaurant",
        "затмение", "eclipse", "солнечное", "лунное"
    }

    TRIAGE_RESPONSE_SCHEMA = {
        "type": "OBJECT",
        "properties": {
            "needs_memory_search": {"type": "BOOLEAN"},
            "reasoning": {"type": "STRING"},
            "search_intent": {"type": "STRING"},
            "metadata": {
                "type": "OBJECT",
                "properties": {
                    "user_tone": {"type": "STRING"},
                    "task_complexity": {"type": "STRING"}
                },
                "required": ["user_tone", "task_complexity"]
            }
        },
        "required": [
            "needs_memory_search",
            "search_intent",
            "metadata"
        ]
    }
    
    def __init__(
        self,
        config: AgentConfig,
        execution_context: Optional[AgentExecutionContext] = None,
        coordinator: "AgentCoordinator" = None,  # type: ignore
        quick_agent_id: str = "quick_response_agent",
        smart_agent_id: str = "smart_response_agent",
        user_id: Optional[str] = None,
        session_store: Optional[SessionStore] = None,
        repository: Optional[FactRepository] = None,
        embedding_service: Optional[EmbeddingService] = None,
        fact_search: Optional[FactSearchPort] = None,
        slots: Optional["FactQuerySlotsAgent"] = None,
        user_location: str = "",
        prompt_builder: Optional[PromptBuilderPort] = None,
        notes_port: Optional[AgentNotePort] = None,
        prefetch_limit: Optional[int] = None,
        subject_confidence: Optional[int] = None,
    ):
        """
        Initialize Router Agent.

        Args:
            config: Agent configuration
            execution_context: Agent execution context with provider and model
            coordinator: AgentCoordinator for routing messages
            quick_agent_id: ID of the quick response agent
            smart_agent_id: ID of the smart response agent
            user_id: Optional user id for per-user router naming
            session_store: Session store for conversation history
        """
        super().__init__(config)
        self.execution_context = execution_context
        self.coordinator = coordinator
        self.quick_agent_id = quick_agent_id
        self.smart_agent_id = smart_agent_id

        self.user_id = user_id
        self.llm = execution_context.provider if execution_context else None
        self.model_name = execution_context.model_name if execution_context else None
        if execution_context:
            self._set_execution_context(execution_context)
        self.session_store = session_store
        self.repository = repository
        self.embedding_service = embedding_service
        self.fact_search = fact_search
        self.slots = slots
        self.user_location = user_location
        self.prompt_builder = prompt_builder
        self.notes_port = notes_port
        # The user's resolved semantic_search_limit; None = the system default the config service falls back to.
        self.prefetch_limit = prefetch_limit if prefetch_limit is not None else SearchConfig.DEFAULT_SEMANTIC_SEARCH_LIMIT
        # The user's resolved memory_search_subject_confidence: the prefetch moment's depth (MEMORY_SEARCH_RANKING_RFC
        # §3.4); None = the built-in.
        self.subject_confidence = subject_confidence if subject_confidence is not None else DEFAULT_DEPTH
        self._cached_triage_prompt: Optional[str] = None

        logger.info(
            "🎯 RouterAgent initialized "
            "(quick=%s, smart=%s, llm=%s, history=%s, prompt_builder=%s, prefetch=%s)",
            quick_agent_id,
            smart_agent_id,
            "enabled" if self.llm else "disabled",
            "enabled" if self.session_store else "disabled",
            "enabled" if self.prompt_builder else "disabled",
            "enabled" if self._prefetch_enabled() else "disabled"
        )
    
    async def can_handle(self, message: AgentMessage) -> bool:
        """
        RouterAgent can handle QUERY intents with text or attachments.
        
        Args:
            message: Agent message to evaluate
            
        Returns:
            True if this is a query with text content or attachments
        """
        if message.intent != AgentIntent.QUERY:
            return False
        
        # Must have text or attachments in payload
        has_text = "text" in message.payload and bool(message.payload["text"])
        has_attachments = bool(message.payload.get("attachments"))
        
        return has_text or has_attachments
    
    async def execute(self, message: AgentMessage) -> AgentResponse:
        """
        Classify and route message to appropriate agent.
        
        Args:
            message: Agent message to process
            
        Returns:
            AgentResponse from the target agent
        """
        text = message.payload.get("text", "")
        # The main chat's session: a project's owner turn never reaches the Router (PROJECT_CHANNELS_RFC §5.1).
        session_id = message.context.get("session_id")
        current_parts = message.context.get("current_message_parts", [])
        
        # ====================================================================
        # ADMIN COMMAND: $admin_cache_reset
        # RFC: docs/10_rfcs/PROMPT_ASSEMBLY_CACHING_RFC.md
        # Purpose: Clear all prompt assembly caches for debugging
        # ====================================================================
        if text.strip() == "$admin_cache_reset":
            return await self._handle_admin_cache_reset()

        self._on_agent_start(text)

        # Load conversation history for context-aware triage (last 5 messages)
        history = []
        if self.session_store and session_id:
            history = await self._load_conversation_context(
                self.session_store,
                session_id,
                current_parts,
                context_window=self.CONTEXT_WINDOW
            )
        
        # The memory prefetch reads the same messages as triage and runs beside it (fact profile RFC §5.4); triage
        # then decides whether its result is wanted.
        prefetch_task = self._start_prefetch(text, message, history)

        # Classify the request (LLM triage preferred)
        try:
            classification = await self._classify_request_with_fallback(text, message, history)
        except BaseException:
            if prefetch_task is not None:
                prefetch_task.cancel()
            raise
        routing_metadata = build_routing_metadata(classification)
        
        # Vision override: native binary images need Smart agent for vision capabilities.
        # file_data with "ref" only (GCS reference without binary) is NOT vision — just a file label.
        has_vision = any(
            p.file_data and (
                p.file_data.get("mime_type", "").startswith("image/")
                if "ref" in p.file_data
                else True  # legacy file_data with path/base64 = native binary
            )
            for p in current_parts if p.file_data
        )
        if has_vision:
            logger.info("📸 [RouterAgent] Vision detected, forcing task_complexity=deep_reasoning")
            routing_metadata.task_complexity = TaskComplexity.DEEP_REASONING

        logger.info(
            "🎯 [RouterAgent] Triage result: complexity=%s, tone=%s",
            routing_metadata.task_complexity.value,
            routing_metadata.user_tone,
        )

        target_agent = self._apply_routing_rules(routing_metadata)

        # Session 2026-02-17: Router v3 - Check search_intent before enriching
        enriched_context = None
        search_intent = classification.get("search_intent", "topic")
        
        if prefetch_task is None:
            pass
        elif search_intent == "none":
            prefetch_task.cancel()
            logger.info("🎯 [RouterAgent] search_intent=none, prefetch=skipped")
        else:
            enriched_context = await self._finish_prefetch(prefetch_task, message, self._prefetch_moment(text, history))

        # Load active orchestrator notes for injection into downstream prompt
        agent_notes = []
        if self.notes_port and self.user_id:
            try:
                raw_notes = await self.notes_port.list_active_notes(
                    user_id=self.user_id,
                    as_of=datetime.now(timezone.utc),
                )
                agent_notes = [self._note_context(n) for n in raw_notes]
            except Exception as exc:
                logger.warning("⚠️ [RouterAgent] Failed to load agent notes: %s", exc)

        # If no coordinator, return classification result
        # (for testing without full agent network)
        if self.coordinator is None:
            is_simple = classification.get("is_simple")
            if is_simple is None:
                is_simple = target_agent == self.quick_agent_id
            return AgentResponse.success(
                task_id=message.task_id,
                agent_id=self.agent_id,
                result={
                    "routed_to": target_agent,
                    "classification": classification
                },
                confidence=1.0,
                metadata={
                    "target_agent": target_agent,
                    "is_simple": is_simple,
                    "is_personal": classification.get("is_personal"),
                    "needs_external": classification.get("needs_external")
                }
            )
        
        # Create message for target agent
        routed_message = AgentMessage.create(
            sender=self.agent_id,
            recipient=target_agent,
            intent=AgentIntent.QUERY,
            payload=message.payload,
            context={
                **message.context,
                "classification": classification,
                "routing": routing_metadata.to_dict(),
                "task_complexity": routing_metadata.task_complexity.value,
                "enriched_context": asdict(enriched_context) if enriched_context else None,
                "agent_notes": agent_notes,
                "routed_by": self.agent_id
            },
            priority=message.priority,
            timeout_ms=message.timeout_ms
        )
        
        logger.info(f"🎯 [RouterAgent] Routing to {target_agent}")
        
        # Route to target agent
        response = await self.coordinator.route_message(routed_message)
        
        return response
    
    def _prefetch_enabled(self) -> bool:
        return bool(self.fact_search and self.slots and self.user_id)

    @staticmethod
    def _triage_messages(text: str, history: Optional[List[Message]]) -> List[Message]:
        """The messages triage reads: the recent conversation (else the text), text parts only — images would make
        the model answer instead of classify."""
        source = history if history else [Message(role="user", parts=[MessagePart(text=text)])]
        clean: List[Message] = []
        for msg in source:
            text_parts = [p for p in msg.parts if p.text]
            if text_parts:
                clean.append(Message(role=msg.role, parts=text_parts))
        return clean

    @staticmethod
    def _account_id(message: AgentMessage) -> Optional[str]:
        """The account the baseline cache reads (RequestContext), else the one the message carries."""
        return get_current_account_id() or message.context.get("account_id")

    def _start_prefetch(
        self, text: str, message: AgentMessage, history: Optional[List[Message]],
    ) -> Optional["asyncio.Task[Optional[FactQuery]]"]:
        """Start reading the query slots of the turn; None when the prefetch is not wired or has no account."""
        if not self._prefetch_enabled():
            return None
        account_id = self._account_id(message)
        if not account_id:
            logger.warning("⚠️ [RouterAgent] No account id, memory prefetch skipped")
            return None
        messages = self._triage_messages(text, history)
        if not messages:
            return None
        return asyncio.create_task(self._read_slots(messages, account_id))

    async def _read_slots(self, messages: List[Message], account_id: str) -> Optional[FactQuery]:
        if self.slots is None:
            return None
        try:
            return await self.slots.query_for_messages(
                messages, path="router", account_id=account_id, user_id=self.user_id,
            )
        except Exception as exc:
            logger.error(f"[RouterAgent] Query slots failed, no memory prefetch this turn: {type(exc).__name__}: {exc}")
            return None

    def _prefetch_moment(self, text: str, history: Optional[List[Message]]) -> Optional[Moment]:
        """The moment the prefetch serves (MEMORY_SEARCH_RANKING_RFC §3.1): the owner's message of the turn, the
        conversation before it (the messages triage reads, less the newest, which is this turn's), the user's depth.
        Owner text the bot never answered joins the message (`owner_moment`). None for a turn without text (nothing
        for the ranker to read)."""
        if not text.strip():
            return None
        messages = self._triage_messages(text, history)
        if messages and messages[-1].role == "user":
            messages = messages[:-1]
        return owner_moment(text, messages, self.subject_confidence)

    async def _finish_prefetch(
        self, task: "asyncio.Task[Optional[FactQuery]]", message: AgentMessage, moment: Optional[Moment] = None,
    ) -> Optional[EnrichedContext]:
        """The scored search of the slots query, outside the baseline, ordered for `moment` when there is one; None on
        any failure (the turn goes on)."""
        if self.fact_search is None:
            task.cancel()
            return None
        try:
            query = await task
            if query is None:
                return None
            baseline_ids: Set[str] = set()
            if self.repository:
                try:
                    biographical = await self.repository.get_biographical_context_cached(
                        limit=self.BIOGRAPHICAL_LIMIT
                    )
                    baseline_ids = {f["id"] for f in biographical or [] if f.get("id")}
                except Exception as exc:
                    logger.warning("⚠️ [RouterAgent] Failed to load biographical cache: %s", exc)
            facts = await self.fact_search.search(
                self._account_id(message) or "", replace(query, home=self.user_location),
                exclude=baseline_ids, moment=moment,
            )
        except Exception as exc:
            logger.error(f"[RouterAgent] Memory prefetch failed, turn goes on without it: {type(exc).__name__}: {exc}")
            return None
        return EnrichedContext(
            # scope=all makes the search return its whole list; the prefetch holds at most the user's semantic_search_limit facts (RFC §5.4).
            facts=[EnrichedFact.from_fact(f, "fact_search", None) for f in list(facts)[:self.prefetch_limit]],
            total_sources=1, dedup_count=0, biographical_dedup_count=0,
        )

    @staticmethod
    def _note_context(n: AgentNote) -> dict:
        """One active reminder as the orchestrator sees it. The orchestrator edits reminders by delegation, so it
        needs every field a delegation can change — a schedule it cannot see is a schedule it can only overwrite
        blindly. workspace_file: AGENT_WORKSPACE_RFC §8.3; project_slug (where it fires): PROJECT_CHANNELS_RFC §5.8."""
        return {
            "note_id": n.note_id,
            "text": n.text,
            "due": n.due.isoformat() if n.due else None,
            "recurrence": n.recurrence,
            "complexity": n.complexity.value if n.complexity else None,
            "last_fired": n.last_fired.isoformat() if n.last_fired else None,
            "workspace_file": n.workspace_file,
            "project_slug": n.project_slug,
        }

    async def _classify_request_with_fallback(self, text: str, message: AgentMessage, history: List[Message] = None) -> dict:
        """Run LLM triage when available; fallback to rule-based logic."""
        if not self.llm:
            return self._classify_request(text)

        try:
            return await self._classify_with_llm(text, message, history)
        except Exception as exc:
            logger.warning(
                "⚠️ [RouterAgent] LLM triage failed: %s. Falling back to rule-based.",
                exc
            )
            return self._classify_request(text)

    async def _load_triage_prompt(self, message: AgentMessage) -> str:
        if self._cached_triage_prompt is None:
            if not self.prompt_builder:
                raise RuntimeError("RouterAgent requires prompt_builder for LLM triage")
            account_id = message.context.get("account_id")
            self._cached_triage_prompt = await self.prompt_builder.build_for_agent(
                agent_type="router",
                user_id=self.user_id,
                account_id=account_id,
                routing_metadata=None,
                include_biographical=False,
                kb_preamble=True,
            )
        return self._cached_triage_prompt

    async def _classify_with_llm(self, text: str, message: AgentMessage, history: List[Message] = None) -> dict:
        """Use LLM triage to classify tone/complexity/tool needs."""
        prompt = await self._load_triage_prompt(message)

        # IMPORTANT: Triage agent should NOT see file_data (images) to avoid 
        # trying to answer the user's question instead of classifying.
        # We only send text parts.
        clean_messages = self._triage_messages(text, history)

        # Ensure we don't send empty messages to LLM
        if not clean_messages:
             return self._classify_request(text)


        # ============================================================================
        # NEW Provider Refactor Session 20: Use LLMRequest for unified interface
        # Plan: docs/architecture/provider_refactor/POST_AUDIT_EXECUTION_PLAN.md
        # ============================================================================
        request = LLMRequest(
            model_name=self.model_name,
            system_instruction=prompt,
            messages=clean_messages,
            max_tokens=300,
            disable_safety=True,
            response_mime_type="application/json",
            response_schema=self.TRIAGE_RESPONSE_SCHEMA
        )
        
        response = await self._call_llm(request)

        raw_text = (response.text or "").strip()

        # Documented exception to the "no regex fallbacks" rule: response_schema +
        # response_mime_type already force raw JSON here; the regex only strips accidental
        # provider wrapping before the strict json.loads below (triage runs on every
        # message — a parse-retry turn would double per-request latency).
        json_match = re.search(r"(\{.*\})", raw_text, re.DOTALL)
        if json_match:
            clean_json = json_match.group(1)
            try:
                classification = json.loads(clean_json)
                metadata = classification.get("metadata", {})
                metadata["user_tone"] = UserTone.validate(metadata.get("user_tone", "friendly"))
                classification["metadata"] = metadata
                return classification
            except json.JSONDecodeError as e:
                raise e

        raise ValueError("No valid JSON found in triage response")

    def _apply_routing_rules(self, routing_metadata: RoutingMetadata) -> str:
        """Route to target agent. Deprecating Quick, routing to Smart."""
        return self.smart_agent_id

    def _classify_request(self, text: str) -> dict:
        """
        Classify the request into categories.
        
        Returns:
            dict with classification results:
            - is_simple: Simple greeting/acknowledgment
            - is_personal: References user's personal data
            - needs_external: Requires external search
        """
        is_simple = self._is_simple_request(text)
        is_personal = self._is_personal_request(text)
        needs_external = self._requires_external_search(text)
        
        # Override: if it needs personal or external data, it's NOT simple
        if is_personal or needs_external:
            is_simple = False
        
        return {
            "is_simple": is_simple,
            "is_personal": is_personal,
            "needs_external": needs_external,
        }
    
    def _is_simple_request(self, text: str) -> bool:
        """
        Check if request is simple (greeting, acknowledgment, etc.)
        
        Ported from BrainService.is_simple_request()
        
        Simple requests:
        - Greetings: "Hi", "Hello"
        - Acknowledgments: "Ok", "Thanks"
        - Very short phrases (1-2 words)
        
        Args:
            text: User message text
            
        Returns:
            True if request is simple
        """
        # Normalize text
        normalized = re.sub(r'[^\w\s]', '', text).lower().strip()
        
        if not normalized:
            return True
        
        # Check exact match with simple phrases
        if normalized in self.SIMPLE_PHRASES:
            return True
        
        # Check short acknowledgments
        if normalized in self.SHORT_ACKNOWLEDGMENTS:
            return True
        
        # Check if very short (1-3 tokens) with acknowledgment words
        tokens = normalized.split()
        if len(tokens) <= 3:
            if any(t in self.SHORT_ACKNOWLEDGMENTS for t in tokens):
                return True
        
        return False
    
    def _is_personal_request(self, text: str) -> bool:
        """
        Check if request references user's personal data.
        
        Ported from BrainService.is_personal_request()
        
        Personal requests need memory search to retrieve facts.
        
        Examples:
        - "What's my usual coffee order?"
        - "Remind me about the meeting"
        - "What's my car model?"
        
        Args:
            text: User message text
            
        Returns:
            True if request is about personal data
        """
        normalized = re.sub(r"[^\w\s]", " ", text.lower()).strip()
        
        if not normalized:
            return False
        
        return any(keyword in normalized for keyword in self.PERSONAL_KEYWORDS)
    
    def _requires_external_search(self, text: str) -> bool:
        """
        Check if request requires external (web) search.
        
        Ported from BrainService.requires_external_search()
        
        External search needed for:
        - Current events (news, weather)
        - Real-time data (prices, flights)
        - General knowledge not in memory
        
        Args:
            text: User message text
            
        Returns:
            True if external search is needed
        """
        normalized = re.sub(r"[^\w\s]", " ", text.lower()).strip()
        
        if not normalized:
            return False
        
        # Personal requests don't need external search
        if self._is_personal_request(text):
            return False
        
        return any(keyword in normalized for keyword in self.EXTERNAL_SEARCH_KEYWORDS)
    
    async def _handle_admin_cache_reset(self) -> AgentResponse:
        """
        Handle $admin_cache_reset admin command.
        
        RFC: docs/10_rfcs/PROMPT_ASSEMBLY_CACHING_RFC.md
        
        Clears all prompt assembly caches in the system.
        Used for debugging and after prompt/token updates.
        
        Returns:
            AgentResponse with confirmation message
        """
        logger.info("🔥 ADMIN: Cache reset command received")
        
        # Access assembly service via prompt_builder
        if self.prompt_builder and hasattr(self.prompt_builder, 'assembly_service'):
            assembly_service = self.prompt_builder.assembly_service
            
            if assembly_service and hasattr(assembly_service, 'invalidate_cache'):
                try:
                    assembly_service.invalidate_cache()
                    
                    return AgentResponse.success(
                        task_id="admin_cache_reset",
                        agent_id=self.agent_id,
                        result=(
                            "✅ **Cache reset complete**\n\n"
                            "All prompt assembly caches have been cleared. "
                            "Next requests will rebuild prompts from Firestore.\n\n"
                            "_Note: This is a global operation affecting all users in this worker process._"
                        ),
                        confidence=1.0,
                        metadata={"command": "admin_cache_reset", "cache_cleared": True}
                    )
                except Exception as e:
                    logger.error(f"❌ ADMIN: Cache reset failed: {e}")
                    return AgentResponse.failure(
                        task_id="admin_cache_reset",
                        agent_id=self.agent_id,
                        error=f"Cache reset failed: {str(e)}",
                    )
        
        # Assembly service not available
        return AgentResponse.success(
            task_id="admin_cache_reset",
            agent_id=self.agent_id,
            result=(
                "⚠️ **Assembly service not available**\n\n"
                "Prompt assembly caching is not enabled in this environment."
            ),
            confidence=1.0,
            metadata={"command": "admin_cache_reset", "cache_cleared": False}
        )
    
    def _get_alternative_agents(self) -> Optional[list[str]]:
        """RouterAgent has no alternatives - it's the entry point."""
        return None


def create_router_agent(
    execution_context: Optional[AgentExecutionContext] = None,
    coordinator: "AgentCoordinator" = None,  # type: ignore
    quick_agent_id: str = "quick_response_agent",
    smart_agent_id: str = "smart_response_agent",
    user_id: Optional[str] = None,
    session_store: Optional[SessionStore] = None,
    repository: Optional[FactRepository] = None,
    embedding_service: Optional[EmbeddingService] = None,
    fact_search: Optional[FactSearchPort] = None,
    slots: Optional["FactQuerySlotsAgent"] = None,
    user_location: str = "",
    prompt_builder: Optional[PromptBuilderPort] = None,
    notes_port: Optional[AgentNotePort] = None,
    prefetch_limit: Optional[int] = None,
    subject_confidence: Optional[int] = None,
) -> RouterAgent:
    """
    Factory function to create RouterAgent with default config.

    Args:
        execution_context: Agent execution context with provider and model
        coordinator: AgentCoordinator for routing
        quick_agent_id: ID of quick response agent
        smart_agent_id: ID of smart response agent
        user_id: Optional user id
        session_store: Session store for history
        prompt_builder: PromptBuilderPort (required for LLM triage)

    Returns:
        Configured RouterAgent instance
    """
    agent_id = f"router_agent_{user_id}" if user_id else "router_agent"
    config = AgentConfig(
        agent_id=agent_id,
        agent_type="router",
        llm_model=None,  # Model managed by execution_context
        # Retry behavior: NO_RETRY_POLICY (class-level) — router must stay fast.
        timeout_ms=None,  # Routing only, no timeout ownership
        capabilities=["classification", "routing"],
        metadata={
            "description": "Classifies and routes messages to specialized agents"
        }
    )
    
    return RouterAgent(
        config=config,
        execution_context=execution_context,
        coordinator=coordinator,
        quick_agent_id=quick_agent_id,
        smart_agent_id=smart_agent_id,
        user_id=user_id,
        session_store=session_store,
        repository=repository,
        embedding_service=embedding_service,
        fact_search=fact_search,
        slots=slots,
        user_location=user_location,
        prompt_builder=prompt_builder,
        notes_port=notes_port,
        prefetch_limit=prefetch_limit,
        subject_confidence=subject_confidence,
    )
