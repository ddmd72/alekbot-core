"""
Agent Registry
==============

Central registry for dynamic agent discovery.
Maps intents to agent descriptors with per-intent execution modes.

Enables adding new specialist agents without modifying orchestrator agents (Quick/Smart).

AgentDescriptor has two parts:
  A) capabilities   — what this agent offers to others (intents dict, descriptions, internal flag)
  B) requirements   — what this agent needs to function (allowed_intents filter, intent_remap)

Orchestrators (Quick, Smart) construct their own descriptor at init time to declare B.
Specialists register their descriptor in agent_manifest.py (registered by build_application_graph) to publish A.
"""

from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from ..domain.result_nature import ResultNature
from ..utils.logger import logger


class ExecutionMode(str, Enum):
    """Execution mode for an agent intent."""
    SYNC = "sync"    # Execute immediately, return result
    ASYNC = "async"  # Enqueue to Cloud Tasks, return ack


@dataclass
class FanoutSpec:
    """Configuration for intent fan-out (1:N parallel dispatch).

    intents:  secondary intents dispatched alongside the primary.
    hint:     optional instruction for the orchestrator on how to reconcile
              results from primary and secondary specialists (e.g. conflict
              resolution, trust ranking).
    """
    intents: List[str]
    hint: str = ""


@dataclass
class AgentDescriptor:
    """
    Unified agent capability and requirement declaration.

    Part A — what this agent offers to others:
        capabilities:             intent → execution mode mapping
        capability_descriptions:  per-intent human-readable descriptions
        internal:                 if True, intents are NOT shown to LLMs;
                                  used for implementation-level agents
                                  dispatched only by other agents internally.
        description:              agent-level fallback description

    Part B — what this agent needs (for orchestrators that delegate):
        allowed_intents:  frozenset of intent names this agent may call (may
                          name internal intents), or None to allow all
                          non-internal intents.
        intent_remap:     dispatch-time substitution applied AFTER intent
                          selection. Empty by default; reserved for routing
                          variants that need to map LLM-visible intents to
                          internal equivalents without exposing the swap.
        intent_fanout:    dispatch-time 1:N expansion. e.g.
                          {"search_web": FanoutSpec(intents=["maps_query"],
                          hint="...")} means: when LLM picks search_web,
                          engine also dispatches maps_query in parallel and
                          merges results into one tool response with the hint.

    Example — specialist (only Part A):
        AgentDescriptor(
            agent_id="memory_search_agent",
            agent_type="memory_search",
            capabilities={"search_memory": ExecutionMode.SYNC},
            capability_descriptions={"search_memory": "Semantic knowledge base search"},
        )

    Example — orchestrator (only Part B):
        AgentDescriptor(
            agent_id="quick_response_agent",
            agent_type="quick_response",
            capabilities={},
            allowed_intents=None,        # all non-internal
            intent_remap={},             # currently empty; mechanism kept for future routing variants
        )
    """
    # Identity
    agent_id: str
    agent_type: str = ""

    # Part A: What I offer
    capabilities: Dict[str, ExecutionMode] = field(default_factory=dict)
    capability_descriptions: Dict[str, str] = field(default_factory=dict)
    # A field value is normally a plain description string (shorthand for a
    # string-typed param), but may instead be an already-JSON-schema-shaped
    # dict (e.g. {"type": "array", "items": {...}, "description": "..."})
    # for a non-string param — see _build_delegate_tool_declaration.
    context_schemas: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    internal: bool = False
    description: str = ""
    requires_auth: bool = False
    # What the result of each intent IS (domain/result_nature.py). Keys are exactly `capabilities`' keys for a
    # descriptor in ALL_DESCRIPTORS (a guard test fails an intent without one); the default {} lets a test build a
    # descriptor without it. Consumers map a nature to their own use of it.
    result_nature: Dict[str, ResultNature] = field(default_factory=dict)

    # Part B: What I need (orchestrators only)
    allowed_intents: Optional[frozenset] = None
    intent_remap: Dict[str, str] = field(default_factory=dict)
    intent_fanout: Dict[str, "FanoutSpec"] = field(default_factory=dict)

    # Cloud Tasks dispatch deadline for ASYNC intents (seconds). None = Cloud Tasks default (600s).
    dispatch_deadline_s: Optional[int] = None

    # Lifecycle: eager agents are created at session start; lazy agents are
    # instantiated on first delegation.  Default True preserves existing behavior.
    eager: bool = True

    # Pre-fetch: AgentCoordinator downloads and converts any `file_ref` before dispatch and puts the
    # text into `file_content`. An agent that reads files itself (FileManagement) opts out — otherwise
    # a delete would first download the file it deletes (USER_DRIVE_RFC §4.4).
    prefetch_file_ref: bool = True

    # Per-intent availability (domain/config_resolution.py): the built-in default of every intent of this agent.
    available_by_default: bool = True
    # False only for plumbing another agent calls as a step of its own work (denying it breaks the caller rather than
    # removing a feature); `internal` (not shown to models) is not this rule.
    access_gated: bool = True


# Backward-compatible alias — existing callers using AgentManifest continue to work.
AgentManifest = AgentDescriptor


def system_intent_defaults(descriptors: Iterable[AgentDescriptor]) -> Dict[str, bool]:
    """The built-in floor of per-intent availability (`BuiltInConfig.intent_access`): every intent of every gated
    descriptor → its default."""
    return {
        intent: descriptor.available_by_default
        for descriptor in descriptors if descriptor.access_gated
        for intent in descriptor.capabilities
    }


class AgentRegistry:
    """
    Central registry for agent discovery.

    Stores AgentDescriptor entries and maps intent names to descriptors.
    Used by AgentCoordinator.handle_delegation() to route
    delegate_to_specialist calls without hardcoded maps in orchestrators.
    """

    def __init__(self) -> None:
        self._agents: Dict[str, AgentDescriptor] = {}
        self._intent_to_agent: Dict[str, str] = {}  # intent → agent_id

    def register(self, descriptor: AgentDescriptor) -> None:
        """
        Register an agent descriptor.

        Overwrites existing registration for the same agent_id.
        Logs a warning if an intent is already claimed by another agent.
        """
        self._agents[descriptor.agent_id] = descriptor

        for intent in descriptor.capabilities:
            existing = self._intent_to_agent.get(intent)
            if existing and existing != descriptor.agent_id:
                logger.warning(
                    f"Intent '{intent}' was registered by '{existing}', "
                    f"overwriting with '{descriptor.agent_id}'"
                )
            self._intent_to_agent[intent] = descriptor.agent_id

        logger.info(
            f"Registered agent descriptor: {descriptor.agent_id} "
            f"(intents={list(descriptor.capabilities.keys())}, internal={descriptor.internal})"
        )

    def get_descriptor(self, agent_id: str) -> Optional[AgentDescriptor]:
        """Return the descriptor for the given agent_id, or None."""
        return self._agents.get(agent_id)

    def get_agent_for_intent(self, intent: str) -> Optional[AgentDescriptor]:
        """Return the descriptor for the agent that handles this intent, or None."""
        agent_id = self._intent_to_agent.get(intent)
        if agent_id:
            return self._agents[agent_id]
        return None

    def get_execution_mode(self, intent: str) -> Optional[ExecutionMode]:
        """Return the execution mode for this intent, or None if unknown."""
        descriptor = self.get_agent_for_intent(intent)
        if descriptor:
            return descriptor.capabilities[intent]
        return None

    def _describe(self, include_internal: bool) -> List[Dict[str, Any]]:
        """Build tool-declaration items, optionally including internal agents' intents."""
        result = []
        for agent_id, descriptor in self._agents.items():
            if descriptor.internal and not include_internal:
                continue
            for intent in descriptor.capabilities:
                description = (
                    descriptor.capability_descriptions.get(intent)
                    or descriptor.description
                )
                item: Dict[str, Any] = {"name": intent, "description": description}
                schema = descriptor.context_schemas.get(intent)
                if schema:
                    item["context_schema"] = schema
                result.append(item)
        return result

    def get_available_intents(self) -> List[Dict[str, str]]:
        """
        Return all non-internal intents formatted for agent tool declarations.

        Format: [{"name": "search_memory", "description": "..."}, ...]
        Uses per-intent description when available, falls back to agent description.
        Auto-updates whenever new agents are registered.

        Internal agents (internal=True) are excluded — their intents are
        implementation details not shown to LLMs.
        """
        return self._describe(include_internal=False)

    def get_available_intents_for(self, descriptor: AgentDescriptor) -> List[Dict[str, str]]:
        """None → every non-internal intent. A frozenset → exactly the registered intents it
        names. Internal means "not offered by default", so an explicit allowlist may name one
        (VOICE_COMPANION_RFC §4.7: Lelik names ask_alek). Remapping is applied at dispatch."""
        if descriptor.allowed_intents is None:
            return self._describe(include_internal=False)
        return [i for i in self._describe(include_internal=True) if i["name"] in descriptor.allowed_intents]

    def list_agents(self) -> List[AgentDescriptor]:
        """Return all registered descriptors."""
        return list(self._agents.values())
