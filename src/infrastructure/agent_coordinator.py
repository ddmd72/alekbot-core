"""
Agent Coordinator
=================

Central routing and coordination service for multi-agent architecture.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Mapping, Optional, Protocol
from ..domain.agent import AgentMessage, AgentResponse, AgentIntent
from ..domain.config_resolution import EffectiveConfig
from ..domain.document_open import Prefetched
from ..domain.document_open_texts import conversion_alert, open_failed_note
from ..domain.document_read import INTERACTIVE_OPEN_S
from ..domain.native_format import NATIVE_FORMATS_KEY
from ..domain.project_inbox import PROJECT_INBOX_KEY
from ..domain.project_turn_keys import RUN_FILE_KEY
from ..domain.turn_event import TURN_EVENT_KEY
from ..domain.user_drive import DriveNotConnectedError
from ..utils.logger import logger
from ..utils.telemetry import start_span
from .agent_manifest import NATIVE_OPENING_INTENTS
from .agent_registry import AgentRegistry, AgentDescriptor, ExecutionMode
from ..ports.task_queue import TaskQueue
from ..ports.agent_factory_port import AgentFactoryPort
from ..ports.alert_sink import AlertSinkPort

if TYPE_CHECKING:
    from ..agents.base_agent import BaseAgent


class FileRefResolver(Protocol):
    """The prefetch seam (FileConversionService.prefetch): `deadline_at` is keyword-only."""

    async def __call__(self, ref: str, user_id: str, account_id: str, *, deadline_at: float) -> Prefetched: ...


def _specialist_context(intent: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """The context a specialist message or a Cloud Task body carries. The caller's native-format declaration is its own
    provider's: only the opening intents keep it, every other specialist gets none (EXTERNAL_FILES_RFC §4.3). The items
    a project turn holds from its inbox are that turn's alone: no specialist and no Cloud Task body gets them
    (PROJECT_INBOX_RFC §4.6), and neither do the text of the file a run quotes (`RUN_FILE_KEY`) and the event a
    code-started run reports (`TURN_EVENT_KEY`: a call's lines, which only the run itself reads)."""
    dropped = {PROJECT_INBOX_KEY, RUN_FILE_KEY, TURN_EVENT_KEY}
    if intent not in NATIVE_OPENING_INTENTS:
        dropped.add(NATIVE_FORMATS_KEY)
    if not dropped & context.keys():
        return context
    return {k: v for k, v in context.items() if k not in dropped}


class AgentCoordinator:
    """
    Coordinator for agent communication and routing.

    Responsibilities:
    - Register and manage agents
    - Route messages to appropriate agents (ACP v1: route_message)
    - Handle delegate_to_specialist calls from SmartAgent (ACP v2: handle_delegation)
    - Execute agents in parallel
    - Provide agent discovery
    """

    # Ceiling on a single delegation chain. Generous: the deepest legitimate path today
    # is Smart → notes → compute. It exists to catch runaway chains of all-DISTINCT
    # agents, which the cycle check by construction never trips.
    MAX_DELEGATION_DEPTH = 8

    # Context key carrying the chain of agents already entered in this delegation.
    # Underscore-prefixed to mark it as infrastructure bookkeeping, not agent-visible
    # data — it rides in AgentMessage.context and must never be rendered into a prompt.
    CALL_CHAIN_KEY = "_call_chain"

    def __init__(
        self,
        registry: Optional[AgentRegistry] = None,
        task_queue: Optional[TaskQueue] = None,
        file_ref_resolver: Optional[FileRefResolver] = None,
        agent_factory: Optional[AgentFactoryPort] = None,
        alert_sink: Optional[AlertSinkPort] = None,
        effective_config: Optional[Callable[[str], Awaitable[EffectiveConfig]]] = None,
    ):
        """
        Initialize coordinator.

        Args:
            registry: AgentRegistry for v2 intent-based routing.
                      If None, handle_delegation() will always return failure.
            task_queue: TaskQueue port for async intent execution.
                        Required when any registered intent uses ExecutionMode.ASYNC.
            file_ref_resolver: Optional async callable(ref, user_id, account_id, deadline_at) -> Prefetched.
                               Reads a file reference before the specialist runs (the specialist's prefetch,
                               EXTERNAL_FILES_RFC P18): its text as `content`, or a `note` when the file could
                               not be read. Never raises by contract; the coordinator also contains a raise.
            agent_factory: Optional factory port for lazy agent instantiation.
                           When set, non-eager agents are created on first delegation
                           instead of at session start.
            alert_sink: Optional ops sink for delegation-loop alerts. Without it a
                        refused cycle is still refused, but only to the logs — and a
                        loop is exactly the failure nobody notices in logs.
            effective_config: Optional async callable(user_id) -> EffectiveConfig (ConfigurationService.effective_for):
                              the user's per-intent availability. Without it every intent is available.
        """
        self.agents: Dict[str, BaseAgent] = {}
        self._registry = registry
        self._task_queue = task_queue
        self._file_ref_resolver = file_ref_resolver
        self._agent_factory = agent_factory
        self._alert_sink = alert_sink
        self._effective_config = effective_config
        logger.info("🎯 AgentCoordinator initialized")

    def set_agent_factory(self, factory: AgentFactoryPort) -> None:
        """Wire the factory port post-construction (composition bootstrapping)."""
        self._agent_factory = factory

    def register_agent(self, agent: BaseAgent) -> None:
        """
        Register an agent with the coordinator.
        
        Args:
            agent: Agent instance to register
            
        Raises:
            ValueError: If agent_id already registered
        """
        if agent.agent_id in self.agents:
            raise ValueError(
                f"Agent {agent.agent_id} is already registered. "
                "Use different agent_id or unregister first."
            )
        
        self.agents[agent.agent_id] = agent
        logger.info(
            f"✅ Registered agent: {agent.agent_id} "
            f"(type={agent.agent_type}, capabilities={agent.config.capabilities})"
        )
    
    def unregister_agent(self, agent_id: str) -> bool:
        """
        Unregister an agent.
        
        Args:
            agent_id: ID of agent to unregister
            
        Returns:
            True if agent was unregistered, False if not found
        """
        if agent_id in self.agents:
            del self.agents[agent_id]
            logger.info(f"↩️ Unregistered agent: {agent_id}")
            return True
        return False
    
    def get_agent(self, agent_id: str) -> Optional[BaseAgent]:
        """
        Get agent by ID.
        
        Args:
            agent_id: Agent identifier
            
        Returns:
            Agent instance or None if not found
        """
        return self.agents.get(agent_id)
    
    def list_agents(self) -> List[str]:
        """
        List all registered agent IDs.
        
        Returns:
            List of agent identifiers
        """
        return list(self.agents.keys())
    
    def get_agents_by_capability(self, capability: str) -> List[BaseAgent]:
        """
        Find agents with specific capability.
        
        Args:
            capability: Capability to search for
            
        Returns:
            List of agents with this capability
        """
        return [
            agent for agent in self.agents.values()
            if capability in agent.config.capabilities
        ]
    
    async def route_message(self, message: AgentMessage) -> AgentResponse:
        """
        Route message to appropriate agent.
        
        Routing strategies:
        1. Explicit routing: If recipient is specific agent_id
        2. Broadcast routing: If recipient is "broadcast", find capable agents
        3. Fallback: Return error if no route found
        
        Args:
            message: Agent message to route
            
        Returns:
            Agent response
        """
        logger.info(
            f"📨 Routing message {message.task_id[:8]} "
            f"from {message.sender} to {message.recipient} "
            f"(intent={message.intent})"
        )
        
        # Lazy loading: if recipient is unknown, try to instantiate on demand.
        # Covers ASYNC Cloud Tasks callbacks where the agent hasn't been created yet.
        if message.recipient not in self.agents:
            await self._try_lazy_load(message.recipient, message.context)

        # Strategy 1: Explicit routing
        if message.recipient in self.agents:
            agent = self.agents[message.recipient]
            logger.info(
                f"🎯 [AgentCoordinator] Found agent {agent.agent_id} in registry, "
                f"calling process()..."
            )
            
            try:
                response = await agent.process(message)
                logger.info(
                    f"✅ [AgentCoordinator] Agent {agent.agent_id} returned: "
                    f"status={response.status}, confidence={response.confidence:.2f}"
                )
                return response
            except Exception as e:
                logger.error(
                    f"❌ [AgentCoordinator] Agent {agent.agent_id} raised exception: {e}",
                    exc_info=True
                )
                return AgentResponse.failure(
                    task_id=message.task_id,
                    agent_id=agent.agent_id,
                    error=f"Agent execution failed: {str(e)}"
                )
        
        # Strategy 2: Broadcast routing (intent-based)
        if message.recipient == "broadcast":
            return await self._broadcast_route(message)
        
        # Strategy 3: No route found
        logger.error(f"❌ No route found for recipient: {message.recipient}")
        return AgentResponse.failure(
            task_id=message.task_id,
            agent_id="coordinator",
            error=f"Unknown recipient: {message.recipient}",
            suggestions=self.list_agents()
        )
    
    async def _broadcast_route(self, message: AgentMessage) -> AgentResponse:
        """
        Find and route to capable agent via broadcast.
        
        Args:
            message: Agent message
            
        Returns:
            Agent response from first capable agent
        """
        logger.debug("🔍 Searching for capable agents...")
        
        # Find all agents that can handle this message
        capable_agents = []
        
        for agent in self.agents.values():
            try:
                if await agent.can_handle(message):
                    capable_agents.append(agent)
                    logger.debug(f"✓ {agent.agent_id} can handle this message")
            except Exception as e:
                logger.warning(f"Error checking {agent.agent_id}.can_handle(): {e}")
        
        if not capable_agents:
            logger.warning("⚠️ No capable agents found for broadcast")
            return AgentResponse.failure(
                task_id=message.task_id,
                agent_id="coordinator",
                error="No agent can handle this task",
                suggestions=self._suggest_agents(message)
            )
        
        # Select best agent (for now, just take first)
        # TODO: Implement smarter selection (priority, load balancing, etc.)
        selected_agent = capable_agents[0]
        
        if len(capable_agents) > 1:
            logger.info(
                f"🎯 Multiple capable agents found. Selected: {selected_agent.agent_id} "
                f"(alternatives: {[a.agent_id for a in capable_agents[1:]]})"
            )
        else:
            logger.info(f"🎯 Selected agent: {selected_agent.agent_id}")
        
        return await selected_agent.process(message)
    
    async def parallel_execute(
        self, 
        messages: List[AgentMessage],
        return_exceptions: bool = True
    ) -> List[AgentResponse]:
        """
        Execute multiple agent tasks in parallel.
        
        Args:
            messages: List of agent messages to process
            return_exceptions: If True, exceptions are returned as AgentResponse.failure
            
        Returns:
            List of agent responses (same order as messages)
        """
        logger.info(f"⚡ Parallel execution of {len(messages)} tasks")
        
        # Create tasks for all messages
        tasks = [self.route_message(msg) for msg in messages]
        
        # Execute in parallel
        start_time = asyncio.get_event_loop().time()
        results = await asyncio.gather(*tasks, return_exceptions=return_exceptions)
        elapsed = asyncio.get_event_loop().time() - start_time
        
        logger.info(f"✅ Parallel execution completed in {elapsed:.2f}s")
        
        # Convert exceptions to failure responses if needed
        if return_exceptions:
            processed_results = []
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    processed_results.append(
                        AgentResponse.failure(
                            task_id=messages[i].task_id,
                            agent_id="coordinator",
                            error=f"Parallel execution exception: {str(result)}"
                        )
                    )
                else:
                    processed_results.append(result)
            return processed_results
        
        return results
    
    def _suggest_agents(self, message: AgentMessage) -> List[str]:
        """
        Suggest alternative agents based on message intent.
        
        Args:
            message: Agent message
            
        Returns:
            List of suggested agent IDs
        """
        # Simple heuristic: suggest agents based on intent
        intent_to_agent_type = {
            AgentIntent.QUERY: ["facts_memory", "web_search"],
            AgentIntent.DELEGATE: ["observation", "consolidation"],
        }
        
        target_types = intent_to_agent_type.get(message.intent, [])
        
        suggestions = [
            agent.agent_id for agent in self.agents.values()
            if agent.agent_type in target_types
        ]
        
        return suggestions if suggestions else self.list_agents()
    
    # ------------------------------------------------------------------ #
    # ACP v2: Intent-based delegation (used by SmartResponseAgent)        #
    # ------------------------------------------------------------------ #

    async def handle_delegation(
        self,
        intent: str,
        query: str,
        context: Dict[str, Any],
        calling_agent_id: str = "unknown",
    ) -> AgentResponse:
        """
        Handle a delegate_to_specialist call from SmartResponseAgent.

        Intent→agent resolution (RUNTIME — invisible to static call graphs):
        the intent string is matched to an agent by
        ``AgentRegistry.get_agent_for_intent(intent)``, which scans the
        ``AgentDescriptor``s registered from ``ALL_DESCRIPTORS`` in
        ``infrastructure/agent_manifest.py`` — each descriptor's ``capabilities``
        dict declares the intents that agent owns. ``agent_manifest.py`` is the
        single source of truth for which agent handles which intent; this method
        hardcodes no mapping. Then routes by the intent's declared ExecutionMode —
        the caller cannot choose it (see decisions/delegate_mode_parameter_removed.md):
        - SYNC  → _execute_sync (immediate, returns result)
        - ASYNC → _execute_async (enqueue Cloud Tasks, returns ack)

        Every delegation passes the cycle guard first — see ``_refuse_if_looping``.

        Args:
            intent:           Intent name (e.g. "search_memory", "index_gmail")
            query:            User query or command string
            context:          Must contain user_id. May contain extra params
                              under "params" key that are spread into AgentMessage.payload.
            calling_agent_id: For logging only.
        """
        if self._registry is None:
            logger.error("handle_delegation called but no AgentRegistry configured")
            return AgentResponse.failure(
                task_id="delegation",
                agent_id="coordinator",
                error="AgentRegistry not configured"
            )

        manifest = self._registry.get_agent_for_intent(intent)
        if not manifest:
            logger.warning(f"Unknown intent '{intent}' requested by {calling_agent_id}")
            return AgentResponse.failure(
                task_id="delegation",
                agent_id="coordinator",
                error=f"No agent registered for intent: {intent}",
                suggestions=[i["name"] for i in self._registry.get_available_intents()]
            )

        user_id = context.get("user_id", "")
        if not await self.is_intent_available(intent, user_id):
            logger.info(f"Intent '{intent}' is turned off on the profile of user {user_id[:8]}; refused (from {calling_agent_id})")
            return AgentResponse.intent_unavailable(intent, task_id="delegation", agent_id="coordinator")

        chain: List[str] = list(context.get(self.CALL_CHAIN_KEY) or [])
        refusal = await self._refuse_if_looping(manifest.agent_id, chain, calling_agent_id)
        if refusal is not None:
            return refusal
        # New dict, never append in place: one caller fans a tool batch out through
        # asyncio.gather, and a shared list would let siblings write each other's chain.
        context = {**context, self.CALL_CHAIN_KEY: [*chain, manifest.agent_id]}

        mode = manifest.capabilities[intent]
        logger.info(
            f"Delegating intent='{intent}' to agent='{manifest.agent_id}' mode={mode} "
            f"depth={len(chain) + 1} (from {calling_agent_id})"
        )

        # Lazy agents: instantiate on first delegation
        if not manifest.eager:
            await self._ensure_lazy_agent(manifest.agent_type, context)

        # Inject current datetime into query so specialists have temporal context.
        # Analogous to _inject_timestamps for user messages. Specialists resolve relative
        # dates ("in October", "last week", "next Friday") against this stamp, so it must
        # carry the year and weekday — without them they guess the year.
        # Format is mirrored by domain/delegation_timestamp.py (the strip regex).
        ts = datetime.now(timezone.utc).strftime("[%a %d %b %Y, %H:%M UTC]")
        query = f"{ts} {query}"

        # Span wraps the actual specialist dispatch — the specialist's llm.call
        # spans nest under this `delegation` node, giving orchestrator→specialist
        # hierarchy in the trace.
        with start_span("delegation", {
            "delegation.intent": intent,
            "delegation.agent_id": manifest.agent_id,
            "delegation.mode": str(mode),
            "delegation.calling_agent": calling_agent_id,
        }):
            if mode == ExecutionMode.SYNC:
                return await self._execute_sync(manifest.agent_id, intent, query, context)
            else:
                return await self._execute_async(manifest.agent_id, intent, query, context, manifest.dispatch_deadline_s)

    async def _refuse_if_looping(
        self, target_agent_id: str, chain: List[str], calling_agent_id: str,
    ) -> Optional[AgentResponse]:
        """Refuse a delegation that would loop or run away. None means proceed.

        Two checks, because neither covers the other: the chain catches a true cycle and
        can name it, while the depth cap catches a runaway of all-distinct agents that
        by construction never repeats.
        """
        if target_agent_id in chain:
            path = " → ".join([*chain, target_agent_id])
            reason = f"Delegation cycle refused: {path}"
        elif len(chain) >= self.MAX_DELEGATION_DEPTH:
            path = " → ".join([*chain, target_agent_id])
            reason = (
                f"Delegation depth {len(chain)} exceeds "
                f"{self.MAX_DELEGATION_DEPTH}: {path}"
            )
        else:
            return None

        logger.error("🔁 [Coordinator] %s (from %s)", reason, calling_agent_id)
        if self._alert_sink is not None:
            try:
                await self._alert_sink.post(f"🔁 {reason}")
            except Exception as exc:
                # Alerting must never be the thing that breaks the refusal.
                logger.warning("[Coordinator] Loop alert failed: %s", exc)

        return AgentResponse.failure(
            task_id="delegation",
            agent_id="coordinator",
            error=reason,
        )

    async def _ensure_lazy_agent(
        self, agent_type: str, context: Dict[str, Any],
    ) -> None:
        """Instantiate a lazy agent via the factory port if not yet registered."""
        if self._agent_factory is None:
            return
        user_id = context.get("user_id", "")
        if not user_id:
            return
        try:
            await self._agent_factory.create_agent_on_demand(agent_type, user_id)
        except Exception as e:
            logger.error(
                "❌ Lazy instantiation failed for %s (user=%s): %s",
                agent_type, user_id[:8], e, exc_info=True,
            )

    async def _try_lazy_load(
        self, recipient: str, context: Dict[str, Any],
    ) -> None:
        """
        Attempt lazy loading for a recipient not yet in self.agents.

        Extracts the base agent_id by stripping the _{user_id} suffix,
        looks up the descriptor in the registry, and creates the agent
        if it is non-eager. Used by route_message() to cover ASYNC
        Cloud Tasks callbacks. An eager recipient is missing only after an
        eviction (a cache reset, the TTL sweep) unregistered the user's
        agents, possibly mid-turn: the factory rebuilds the user's eager set.
        """
        if self._agent_factory is None or self._registry is None:
            return
        user_id = context.get("user_id", "")
        if not user_id:
            return
        suffix = f"_{user_id}"
        if not recipient.endswith(suffix):
            return
        base_id = recipient[: -len(suffix)]
        descriptor = self._registry.get_descriptor(base_id)
        if descriptor is None:
            return
        if descriptor.eager:
            await self._restore_eager_agents(self._agent_factory, user_id)
            return
        await self._ensure_lazy_agent(descriptor.agent_type, context)

    @staticmethod
    async def _restore_eager_agents(factory: AgentFactoryPort, user_id: str) -> None:
        """Rebuild the user's evicted eager agents via the factory port."""
        try:
            await factory.restore_agents_for_user(user_id)
        except Exception as e:
            logger.error(
                "❌ Eager agents rebuild failed (user=%s): %s",
                user_id[:8], e, exc_info=True,
            )

    async def _execute_sync(
        self,
        base_agent_id: str,
        intent: str,
        query: str,
        context: Dict[str, Any],
    ) -> AgentResponse:
        """Route SYNC intent to the per-user agent instance via route_message."""
        user_id = context.get("user_id", "")
        agent_id = f"{base_agent_id}_{user_id}" if user_id else base_agent_id

        # Extra params from SmartAgent's delegate_to_specialist context.params field
        extra_payload = context.get("params", {})

        # Resolve file_ref in context before dispatching to specialist.
        # Specialist receives resolved text content, never knows about GCS.
        await self.prefetch_file_ref(
            base_agent_id, extra_payload, context, deadline_at=time.time() + INTERACTIVE_OPEN_S,
        )

        message = AgentMessage.create(
            sender="coordinator",
            recipient=agent_id,
            intent=AgentIntent.QUERY,
            payload={"query": query, "intent": intent, **extra_payload},
            context={k: v for k, v in _specialist_context(intent, context).items() if k != "params"},
        )
        return await self.route_message(message)

    async def _execute_async(
        self,
        base_agent_id: str,
        intent: str,
        query: str,
        context: Dict[str, Any],
        deadline_seconds: Optional[int] = None,
    ) -> AgentResponse:
        """Enqueue ASYNC intent to Cloud Tasks, return immediate ack."""
        # The file_ref rides the Cloud Task as it is: the worker opens it just before the specialist runs
        # (P18); no file text goes into a task body.
        if self._task_queue is None:
            logger.error(
                f"ASYNC intent '{intent}' requested but no TaskQueue configured"
            )
            return AgentResponse.failure(
                task_id="delegation",
                agent_id="coordinator",
                error="TaskQueue not configured for async execution"
            )

        task_name = await self._task_queue.enqueue_agent_task(
            agent_id=base_agent_id,
            intent=intent,
            query=query,
            context=_specialist_context(intent, context),
            deadline_seconds=deadline_seconds,
        )

        return AgentResponse.success(
            task_id="delegation",
            agent_id="coordinator",
            result={
                "status": "started",
                "task_name": task_name,
                "message": "Task started in background. You will be notified when complete.",
            },
        )

    async def prefetch_file_ref(
        self,
        base_agent_id: str,
        params: Dict[str, Any],
        context: Mapping[str, Any],
        *,
        deadline_at: float,
    ) -> None:
        """Prefetch params["file_ref"] into params["file_content"] (or params["file_note"]) unless the target agent
        opted out (AgentDescriptor.prefetch_file_ref). Called by the SYNC path with the interactive deadline and by
        the worker with the prefetch deadline, inside the request context. Never raises."""
        descriptor = self._registry.get_descriptor(base_agent_id) if self._registry else None
        if descriptor is not None and not descriptor.prefetch_file_ref:
            return
        await self._resolve_file_refs(
            params, context.get("user_id", ""), context.get("account_id") or "", deadline_at,
        )

    async def _resolve_file_refs(
        self, params: Dict[str, Any], user_id: str, account_id: str, deadline_at: float,
    ) -> None:
        """Resolve file_ref in delegation params before the specialist runs.

        A readable file gives params["file_content"]; an unreadable one gives params["file_note"] (the specialist
        reports it, never guesses the content). A resolver that raises is contained: the same note and an ERROR line.
        """
        if not self._file_ref_resolver:
            return
        file_ref = params.get("file_ref")
        if not file_ref or not user_id:
            return
        if isinstance(file_ref, str) and file_ref.startswith(("http://", "https://")):
            logger.warning(
                "⚠️ [Coordinator] file_ref looks like a URL, skipping GCS resolve: %s",
                file_ref,
            )
            return
        try:
            got = await self._file_ref_resolver(file_ref, user_id, account_id, deadline_at=deadline_at)
        except DriveNotConnectedError as e:
            # An expected state (drive not connected / access expired), not a fault to page on.
            logger.warning(
                "⚠️ [Coordinator] file_ref '%s' not resolved, drive not connected: %s",
                file_ref, e,
            )
            params["file_note"] = conversion_alert(str(file_ref))
            return
        except Exception as e:
            logger.error(
                "❌ [Coordinator] Failed to resolve file_ref '%s': %s",
                file_ref, e, exc_info=True,
            )
            params["file_note"] = open_failed_note(str(file_ref))
            return
        if got.content:
            params["file_content"] = got.content
            logger.info(
                "📎 [Coordinator] Resolved file_ref '%s' → %d chars",
                file_ref, len(got.content),
            )
        elif got.note:
            params["file_note"] = got.note
            logger.warning("⚠️ [Coordinator] file_ref '%s' not readable, the specialist gets a note", file_ref)

    def get_available_intents(self) -> List[Dict[str, str]]:
        """
        Return available intents from AgentRegistry for agent tool declarations.
        Returns [] if registry is not configured.
        """
        if self._registry is None:
            return []
        return self._registry.get_available_intents()

    def get_available_intents_for(self, descriptor: AgentDescriptor) -> List[Dict[str, str]]:
        """
        Return intents available to a specific orchestrator agent.

        Filters by descriptor.allowed_intents (None = all non-internal).
        Intent remapping is NOT applied here — handled at dispatch time.
        Returns [] if registry is not configured.
        """
        if self._registry is None:
            return []
        return self._registry.get_available_intents_for(descriptor)

    def declared_context_keys(self, intent: str) -> frozenset:
        """The `context` keys the intent's `context_schemas` declares (empty when none or the intent is unknown)."""
        if self._registry is None:
            return frozenset()
        descriptor = self._registry.get_agent_for_intent(intent)
        if descriptor is None:
            return frozenset()
        return frozenset(descriptor.context_schemas.get(intent) or {})

    async def is_intent_available(self, intent: str, user_id: str) -> bool:
        """Whether `intent` is available on the user's profile; True when no effective configuration is wired."""
        if self._effective_config is None:
            return True
        return (await self._effective_config(user_id)).is_intent_available(intent)

    async def available_intents_for(self, descriptor: AgentDescriptor, user_id: str) -> List[Dict[str, str]]:
        """get_available_intents_for(descriptor) without the intents turned off on the user's profile (one read)."""
        intents = self.get_available_intents_for(descriptor)
        if self._effective_config is None:
            return intents
        effective = await self._effective_config(user_id)
        return [item for item in intents if effective.is_intent_available(item["name"])]

    def get_execution_mode(self, intent: str) -> Optional[ExecutionMode]:
        """
        Return the registry's execution mode for an intent (SYNC/ASYNC), or None.

        Used by the DelegationEngine for logging only. None when no registry is
        configured or the intent is unknown.
        """
        if self._registry is None:
            return None
        return self._registry.get_execution_mode(intent)

    # ------------------------------------------------------------------ #
    # Monitoring                                                           #
    # ------------------------------------------------------------------ #

    def get_status(self) -> Dict[str, any]:
        """
        Get coordinator status for monitoring.
        
        Returns:
            Status dictionary with all agents
        """
        return {
            "total_agents": len(self.agents),
            "agents": {
                agent_id: agent.get_status()
                for agent_id, agent in self.agents.items()
            }
        }
