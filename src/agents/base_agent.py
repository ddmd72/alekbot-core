"""
Base Agent Infrastructure
=========================

Provides abstract base class and utilities for all agents.
"""

import time
import random
import asyncio
import contextlib
from contextlib import contextmanager
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, ClassVar, Dict, Iterator, Optional, List, TYPE_CHECKING
from ..domain.agent import AgentMessage, AgentResponse, AgentConfig
from ..domain.billing import EMBEDDING_MODELS, TokenLedger, current_ledger, ledger_scope
from ..domain.memory_telemetry import SCOPE_AGENT_EXECUTION
from ..domain.request_context import get_current_account_id
from ..domain.exceptions import (
    _ERROR_TYPE_LOG_LABEL,
    BothProvidersUnavailableError,
    FAILOVER_TRIGGER_TYPES,
    LLMAccountError,
    LLMClientError,
    LLMFallbackClientError,
    LLMRateLimitError,
    LLMUnavailableError,
    ProviderBreakerOpenError,
    TranscriptLockedError,
    TRANSIENT_RETRY_TYPES,
    names_unknown_model,
)
from ..domain.retry_policy import DEFAULT_RETRY_POLICY, NO_RETRY_POLICY, RetryPolicy
from ..domain.project import HISTORY_SESSION_ID_KEY, PROJECT_RUN_SLUG_KEY, is_valid_slug, parse_project_session_id
from ..domain.run_project import run_project_of, run_project_scope
from ..domain.project_spend import (
    ProjectBillingTag, ProjectSpendKind, current_project_tag, project_billing_scope,
)
from ..domain.run_deadline import CURRENT_RUN_DEADLINE
from ..domain.turn_clock import CURRENT_TURN_CLOCK
from ..domain.llm import LLMResponse as _LLMResponse
from ..domain.intent_access_texts import no_intents_line, turned_off_intents_note
from ..domain.local_time import local_stamp
from ..ports.llm_port import Message, MessagePart
from ..ports.session_store import SessionStore
from ..utils.logger import logger
from ..utils.memory_scope import memory_scope
from ..utils.retry import retry_async
from ..utils.telemetry import get_tracer, request_user_scope

if TYPE_CHECKING:
    from ..domain.llm import LLMRequest, LLMResponse
    from ..ports.llm_port import LLMPort, AgentExecutionContext
    from .agent_runtime import AgentRuntime

from ..domain.llm import (
    RECITATION_RETRY_DIRECTIVE,
    USER_TURN_SYSTEM_ANCHOR,
    FinishReason,
    append_user_directive,
)

# Per-execution token accounting: the ledger ContextVar, ``current_ledger`` and ``ledger_scope`` live in domain/billing.py
# (shared with the embedding adapter and the background ``billed_scope``). See the TokenLedger docstring for why per execution.


class CircuitBreaker:
    """
    Circuit Breaker pattern implementation.
    
    Prevents cascading failures by temporarily disabling failing agents.
    After threshold failures, circuit "opens" and blocks requests for recovery period.
    """
    
    def __init__(self):
        # agent_id -> (failure_count, last_failure_timestamp)
        self._failures: Dict[str, tuple[int, float]] = {}
    
    def is_open(self, agent_id: str, threshold: int, recovery_ms: int) -> bool:
        """
        Check if circuit breaker is open for this agent.
        
        Args:
            agent_id: Agent identifier
            threshold: Number of failures before opening circuit
            recovery_ms: Recovery timeout in milliseconds
            
        Returns:
            True if circuit is open (agent should not be called)
        """
        if agent_id not in self._failures:
            return False
        
        failure_count, last_failure = self._failures[agent_id]
        
        # Auto-recovery after timeout
        current_time = time.time()
        recovery_seconds = recovery_ms / 1000
        
        if current_time - last_failure > recovery_seconds:
            # Circuit closed - remove from failures
            del self._failures[agent_id]
            logger.info(f"🔓 Circuit breaker CLOSED for {agent_id} (auto-recovery)")
            return False
        
        # Check if threshold exceeded
        is_open = failure_count >= threshold
        if is_open:
            logger.warning(
                f"⚡ Circuit breaker OPEN for {agent_id} "
                f"({failure_count}/{threshold} failures)"
            )
        
        return is_open
    
    def record_failure(self, agent_id: str):
        """Record a failure for this agent."""
        if agent_id in self._failures:
            count, _ = self._failures[agent_id]
            self._failures[agent_id] = (count + 1, time.time())
        else:
            self._failures[agent_id] = (1, time.time())
        
        count, _ = self._failures[agent_id]
        logger.warning(f"❌ Failure recorded for {agent_id} (total: {count})")
    
    def record_success(self, agent_id: str):
        """Record a success - resets failure counter."""
        if agent_id in self._failures:
            del self._failures[agent_id]
            logger.debug(f"✅ Success recorded for {agent_id} - failures reset")
    
    def get_status(self, agent_id: str) -> Dict[str, any]:
        """Get current circuit breaker status for agent."""
        if agent_id not in self._failures:
            return {"status": "closed", "failures": 0}
        
        count, last_failure = self._failures[agent_id]
        return {
            "status": "open" if count >= 3 else "half-open",
            "failures": count,
            "last_failure": last_failure
        }


class BaseAgent(ABC):
    """
    Abstract base class for all agents.

    Provides common functionality:
    - Circuit breaker for fault tolerance
    - Retry logic with exponential backoff
    - Standardized error handling
    - Logging and telemetry hooks
    - Conversation history composition helper

    Subclasses must implement:
    - can_handle(): Determine if agent can process message
    - execute(): Core agent logic
    """

    # Per-agent retry policy. Subclasses override this class attribute
    # (see e.g. RouterAgent → NO_RETRY_POLICY, DocPlannerAgent →
    # NO_RETRY_POLICY for ASYNC paths). Constructor argument
    # ``retry_policy=`` overrides the class default at instance level.
    # See domain/retry_policy.py and
    # docs/04_solution_strategy/decisions/typed_retry_policy.md.
    RETRY_POLICY: ClassVar[RetryPolicy] = DEFAULT_RETRY_POLICY

    # An orchestrator (Smart, Quick) publishes its own deadline in CURRENT_RUN_DEADLINE for the specialists it runs,
    # and clears it when it runs without a timeout (DRIVE_SPECIALIST_RFC §5.6). Specialists leave it False.
    SETS_RUN_DEADLINE: ClassVar[bool] = False

    # Same-provider retry budget for a transient FAILOVER error hit on a
    # provider-locked multi-turn transcript (see ``_call_llm`` transcript
    # invariant). Kept small: a transient blip clears in a few seconds, and the
    # path is user-facing — on exhaustion we fail cleanly to Smart→Quick.
    _SAME_PROVIDER_RETRY_ATTEMPTS: ClassVar[int] = 2

    def __init__(
        self,
        config: AgentConfig,
        circuit_breaker: Optional[CircuitBreaker] = None,
        retry_policy: Optional[RetryPolicy] = None,
    ):
        """
        Initialize base agent.
        
        Args:
            config: Agent configuration
            circuit_breaker: Shared circuit breaker instance (optional)
        """
        self.config = config
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        # Instance retry policy. None → use class-level RETRY_POLICY.
        # Read via ``self.retry_policy`` property to keep the lookup clear.
        self._retry_policy_override: Optional[RetryPolicy] = retry_policy
        self._agent_execution_context = None  # set via _set_execution_context()
        self.coordinator = None  # set by bind_runtime for all agents the composition root builds
        # Queryable LLM content store (BigQuery). Set by bind_runtime, like coordinator. None → capture skipped. The
        # adapter owns record building + the background-task set (best-effort, non-blocking).
        self._prompt_content_store = None
        # Durable usage sink (QuotaService). Set by bind_runtime, like coordinator. None → billing skipped.
        self._quota_service = None
        # The project spend record (ProjectSpendRecorder). Set by bind_runtime. None → no per-project record.
        self._project_spend = None
        self._user_timezone: str = "UTC"  # overridden by subclasses that receive user_timezone
        # NOTE: token accumulators are deliberately NOT instance state — see
        # domain.billing's ledger ContextVar / _execution_billing_scope.

        logger.info(
            f"🤖 Agent initialized: {config.agent_id} "
            f"(type={config.agent_type}, model={config.llm_model or 'none'})"
        )
    
    def bind_runtime(self, runtime: "AgentRuntime") -> None:
        """Bind the coordinator, the prompt-content store, the quota service and the project spend recorder. The
        composition root calls it before registering the agent: once routable, its calls must be billed and captured.
        Each one left None turns its feature off, as for an agent never bound."""
        self.coordinator = runtime.coordinator
        self._prompt_content_store = runtime.prompt_content_store
        self._quota_service = runtime.quota_service
        self._project_spend = runtime.project_spend

    @property
    def agent_id(self) -> str:
        """Get agent identifier."""
        return self.config.agent_id

    @property
    def agent_type(self) -> str:
        """Get agent type."""
        return self.config.agent_type

    @property
    def retry_policy(self) -> RetryPolicy:
        """Effective retry policy: instance override or class default."""
        return self._retry_policy_override or self.RETRY_POLICY
    
    @abstractmethod
    async def can_handle(self, message: AgentMessage) -> bool:
        """
        Determine if this agent can handle the message.
        
        Args:
            message: Agent message to evaluate
            
        Returns:
            True if agent can process this message
        """
        pass
    
    @abstractmethod
    async def execute(self, message: AgentMessage) -> AgentResponse:
        """
        Execute the agent's core logic.
        
        Args:
            message: Agent message to process
            
        Returns:
            Agent response with result
            
        Raises:
            Exception: If execution fails
        """
        pass
    
    async def _load_conversation_context(
        self,
        session_store: SessionStore,
        session_id: str,
        current_message_parts: List[MessagePart],
        context_window: int
    ) -> List[Message]:
        """
        Load conversation history and build complete LLM context.
        
        This helper ensures consistent history composition across all agents:
        1. Load previous conversation from SessionStore (truncated to context_window)
        2. Append current message from AgentMessage payload
        3. Return ready-to-use history for LLM
        
        Why this pattern exists:
        - ConversationHandler uses batch write optimization (saves user+model messages AFTER response)
        - Therefore, SessionStore history does NOT include the current user message
        - Agents must compose: previous_history + current_message
        
        Args:
            session_store: SessionStore instance
            session_id: Session identifier
            current_message_parts: Current user message parts (from AgentMessage.context)
            context_window: Maximum number of messages to load
            
        Returns:
            Complete conversation history ready for LLM (previous + current)
        """
        if not session_id or not session_store:
            # No history available - return only current message
            result = [Message(role="user", parts=current_message_parts)] if current_message_parts else []
            return self._inject_timestamps(result)

        try:
            # Load previous conversation history
            session = await session_store.load_session(session_id)
            previous_history = session.history if session.history else []

            # Truncate to context window
            if len(previous_history) > context_window:
                previous_history = previous_history[-context_window:]

            # Append current message
            if current_message_parts:
                current_message = Message(role="user", parts=current_message_parts)
                result = previous_history + [current_message]
            else:
                result = previous_history
            return self._inject_timestamps(result)

        except Exception as e:
            if parse_project_session_id(session_id) is not None:
                # A project history that cannot be read fails the turn: no answer on an empty history (PROJECT_CHANNELS_RFC §5.2).
                logger.error(f"❌ Failed to load project history {session_id}: {e}")
                raise
            logger.warning(f"⚠️ Failed to load conversation context: {e}")
            # Fallback: return only current message
            result = [Message(role="user", parts=current_message_parts)] if current_message_parts else []
            return self._inject_timestamps(result)
    
    HISTORY_FULL_TURNS = 2  # edit in src/infrastructure/agent_config.py → BaseAgentConfig.history_full_turns

    def _inject_timestamps(self, history: List[Message]) -> List[Message]:
        """Prepend timestamp in user's local timezone to each user message.

        Allows the model to distinguish a gap of 5 minutes from a gap of 5 days —
        critical for contextual responses (e.g., referencing yesterday's conversation).
        Only user messages are stamped; model responses are always immediate follow-ups.

        Uses self._user_timezone (IANA, e.g. "Europe/Madrid") set by subclass constructors.
        Falls back to UTC when timezone is unavailable or invalid.
        """
        result = []
        for msg in history:
            if msg.role == "user" and msg.created_at:
                ts = f"[{local_stamp(msg.created_at, self._user_timezone or 'UTC')}]"
                new_parts = []
                for i, part in enumerate(msg.parts):
                    if i == 0 and part.text and not part.tool_call and not part.file_data:
                        new_parts.append(MessagePart(text=f"{ts} {part.text}"))
                    else:
                        new_parts.append(part)
                result.append(Message(role=msg.role, parts=new_parts, created_at=msg.created_at))
            else:
                result.append(msg)
        return result

    def _inject_user_turn_anchor(self, history: List[Message]) -> List[Message]:
        """Prepend USER_TURN_SYSTEM_ANCHOR to the LATEST user message only.

        Two-rule procedural gate (information-gap rule + posture rule) injected
        right before LLM generation. Targets only history[-1] so historical user
        messages stay clean — the anchor frames the current turn, not past ones.

        In-memory only — never persisted to session history. ConversationHandler
        saves the original message_parts (see clean_message_parts in
        conversation_handler.py:640-660), not this in-memory copy.

        Used by Quick / Smart orchestrators only. Specialists, Router, and
        background agents do not call this — anchor is for fresh user-turn framing.

        Order relative to _inject_timestamps: anchor goes BEFORE the timestamp
        in the final text-part. Call this AFTER _inject_timestamps so the anchor
        prepends cleanly:
            "<ANCHOR>\\n\\n[Apr 10, 14:30 CEST] <user text>"
        """
        if not history or history[-1].role != "user":
            return history

        last = history[-1]
        new_parts: List[MessagePart] = []
        injected = False
        for part in last.parts:
            if not injected and part.text and not part.tool_call and not part.file_data:
                new_parts.append(MessagePart(
                    text=f"{USER_TURN_SYSTEM_ANCHOR}\n\n{part.text}",
                    full_text=part.full_text,
                    file_data=part.file_data,
                    tool_call=part.tool_call,
                    tool_response=part.tool_response,
                    consolidation_text=part.consolidation_text,
                ))
                injected = True
            else:
                new_parts.append(part)

        return history[:-1] + [Message(
            role=last.role,
            parts=new_parts,
            created_at=last.created_at,
        )]

    def _apply_history_tier(
        self,
        history: List[Message],
        max_full_turns: Optional[int] = None,
    ) -> List[Message]:
        """
        Apply tiered history loading: keep full content for recent turns, stub/summary for older.

        Handles two content types in one pass:
          - model messages: prefer full_text (detailed response) over text (summary)
          - user messages with files: prefer full_text (full file) over text (1 000-char stub)

        Both use the same distance threshold (max_full_turns).
        Agents override HISTORY_FULL_TURNS or pass max_full_turns directly.
        """
        turns = max_full_turns if max_full_turns is not None else self.HISTORY_FULL_TURNS
        result: List[Message] = []
        model_turns_from_end = 0

        for msg in reversed(history):
            use_full = model_turns_from_end <= turns

            if msg.role == "model":
                model_turns_from_end += 1
                if use_full:
                    new_parts = [
                        MessagePart(
                            text=part.full_text if part.full_text else part.text,
                            tool_call=part.tool_call,
                            tool_response=part.tool_response,
                            file_data=part.file_data,
                        )
                        for part in msg.parts
                    ]
                    result.insert(0, Message(role=msg.role, parts=new_parts, created_at=msg.created_at))
                else:
                    result.insert(0, msg)
            else:
                # User messages: apply tiering only to file content parts (have full_text set)
                has_file = any(p.full_text is not None for p in msg.parts)
                if has_file:
                    new_parts = [
                        MessagePart(
                            text=part.full_text if (part.full_text is not None and use_full) else part.text,
                            tool_call=part.tool_call,
                            tool_response=part.tool_response,
                            file_data=part.file_data,
                        )
                        for part in msg.parts
                    ]
                    result.insert(0, Message(role=msg.role, parts=new_parts, created_at=msg.created_at))
                else:
                    result.insert(0, msg)

        return result

    async def process(self, message: AgentMessage) -> AgentResponse:
        """
        Process message with retry logic and circuit breaker.

        This is the main entry point - wraps execute() with:
        - Circuit breaker check
        - can_handle() validation
        - Retry logic
        - Error handling
        
        Args:
            message: Agent message to process
            
        Returns:
            Agent response
        """
        logger.debug(
            f"🔄 [BaseAgent] {self.agent_id} processing message: "
            f"task_id={message.task_id[:8]}..., "
            f"intent={message.intent}, "
            f"payload keys={list(message.payload.keys())}"
        )
        
        # 1. Check circuit breaker
        if self.circuit_breaker.is_open(
            self.agent_id,
            self.config.circuit_breaker_threshold,
            self.config.circuit_breaker_recovery_ms
        ):
            logger.warning(f"⚡ [BaseAgent] {self.agent_id} circuit breaker is OPEN")
            return AgentResponse.failure(
                task_id=message.task_id,
                agent_id=self.agent_id,
                error="Circuit breaker is open - agent temporarily disabled"
            )
        
        # 2. Validate capability
        try:
            logger.debug(f"🔍 [BaseAgent] {self.agent_id} checking can_handle()...")
            can_handle_result = await self.can_handle(message)
            logger.debug(
                f"🔍 [BaseAgent] {self.agent_id} can_handle() returned: {can_handle_result}"
            )
            
            if not can_handle_result:
                logger.debug(f"❌ [BaseAgent] {self.agent_id} cannot handle this message")
                return AgentResponse.cannot_handle(
                    task_id=message.task_id,
                    agent_id=self.agent_id,
                    suggestions=self._get_alternative_agents()
                )
        except Exception as e:
            logger.error(
                f"❌ [BaseAgent] Error in can_handle() for {self.agent_id}: {e}",
                exc_info=True
            )
            return AgentResponse.failure(
                task_id=message.task_id,
                agent_id=self.agent_id,
                error=f"Capability check failed: {str(e)}"
            )
        
        # 3. Execute with typed retry — see domain/retry_policy.py.
        # Only LLMRateLimitError / LLMUnavailableError are retried (with
        # exponential backoff + jitter). asyncio.TimeoutError is fixed-
        # never-retry (structural budget mismatch — same call inside the
        # same budget cannot succeed). asyncio.CancelledError is honored
        # outright. Any other Exception is treated as deterministic and
        # surfaced immediately.
        #
        # The billing scope wraps the whole retry loop: retries of one execution share
        # one ledger (their tokens all belong to this execution), while concurrent
        # executions of this same instance each get their own.
        # The request user scope makes the execution's prompt-content rows carry the user whichever entry point
        # started it (a Cloud Task, a scheduler, a background runner); a message without a user leaves the current one.
        # The message names the account; a run started inside a RequestContext without naming it (consolidation) bills
        # the context's account. Only the account: get_effective_account_id() would fall back to a user id.
        # The project tag is outermost, so the flush inside the retry loop records under it; an execution inside a
        # project's work (a delegated specialist) keeps the tag already current (domain.project_spend).
        # The run's project is the workspace's path gate's binding for every read and write this execution makes,
        # whichever reader makes it; an execution inside a bound run stays bound (domain.run_project).
        with project_billing_scope(self._project_billing_tag(message)), \
                run_project_scope(run_project_of(message.context)), \
                self._execution_billing_scope(message.context.get("account_id") or get_current_account_id()), \
                request_user_scope(message.context.get("user_id")), \
                memory_scope(SCOPE_AGENT_EXECUTION, self.config.agent_type):
            return await self._run_retry_loop(message)

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        """The project whose work this execution is, when no project's work is current yet: a turn read from a
        project) is `turn`, and so is a project's own background run that has no workroom (`project_run_slug`, set
        by `notify` for a project reminder that fires in the main chat, PROJECT_INBOX_RFC §4.2); any other execution is
        no project's (None). Agents that run a project's own work outside a turn (the fold, the keep-alive) override
        it."""
        parsed = parse_project_session_id(message.context.get(HISTORY_SESSION_ID_KEY))
        if parsed is not None:
            return ProjectBillingTag(user_id=parsed[0], slug=parsed[1], kind=ProjectSpendKind.TURN)
        slug, user_id = message.context.get(PROJECT_RUN_SLUG_KEY), message.context.get("user_id")
        if is_valid_slug(slug) and isinstance(user_id, str) and user_id:
            return ProjectBillingTag(user_id=user_id, slug=slug, kind=ProjectSpendKind.TURN)
        return None

    @contextmanager
    def _execution_billing_scope(self, account_id: Optional[str]) -> Iterator[TokenLedger]:
        """Open a fresh TokenLedger for one execution, current for the duration (domain.billing.ledger_scope)."""
        with ledger_scope(account_id) as ledger:
            yield ledger

    def _effective_retry_policy(self, context: Dict[str, Any]):
        """Whole-execution transient retry policy for this message.

        Off when an outer layer already retries (suppress_transient_retry), and off for
        the orchestrator of a clocked chat turn: re-running a long turn re-does every tool
        call, and the per-call retry in _call_llm already covers the 429/503 blip
        (LONG_RUNNING_TURNS plan, delta D2). Specialists inside that turn keep theirs.
        """
        if context.get("suppress_transient_retry"):
            return NO_RETRY_POLICY
        clock = CURRENT_TURN_CLOCK.get()
        if clock is not None and clock.orchestrator_agent_type == self.config.agent_type:
            return NO_RETRY_POLICY
        return self.retry_policy

    async def _run_retry_loop(self, message: AgentMessage) -> AgentResponse:
        """Retry loop + terminal-outcome handling for one execution.

        Split out of ``process()`` so the billing scope can wrap it as a single
        expression; the behavior is unchanged.
        """
        # Typed retry via the shared executor (src/utils/retry.py). Retries only
        # TRANSIENT_RETRY_TYPES (LLMRateLimitError / LLMUnavailableError) with the
        # agent's RetryPolicy; everything else propagates out of retry_async and is
        # turned into a terminal outcome below. The surrounding circuit-breaker,
        # billing flush and timeout/cancelled handling are agent-level concerns and
        # stay here — only the backoff loop + transient classification are shared.
        #
        # Per-message suppression: when this execution is already backed by an outer
        # retry layer (Cloud Tasks re-running the whole /worker task — the reminder
        # and daily-email-review handlers return 5xx on failure), in-process retry
        # would multiply with it (layer1 × layer2). Those callers set
        # context["suppress_transient_retry"] so the same agent that retries on the
        # interactive path stays single-attempt under a Cloud Task. See
        # docs/04_solution_strategy/decisions/typed_retry_policy.md.
        policy = self._effective_retry_policy(message.context)
        last_error: Optional[str] = None
        is_timeout: bool = False

        async def _attempt() -> AgentResponse:
            logger.info(f"🔧 {self.agent_id} executing task {message.task_id[:8]}...")
            return await self._execute_with_timeout(message)

        def _on_retry(e: BaseException, attempt: int, backoff: float) -> None:
            error_type = "rate_limit" if isinstance(e, LLMRateLimitError) else "unavailable"
            logger.warning(
                f"⏳ {self.agent_id} transient error, retrying "
                f"(error_type={error_type}, "
                f"http_status={getattr(e, 'http_status', None)}, "
                f"attempt={attempt}, backoff={backoff:.2f}s): {e}"
            )

        try:
            response = await retry_async(
                _attempt,
                policy=policy,
                retryable=tuple(TRANSIENT_RETRY_TYPES),
                on_retry=_on_retry,
            )
            self.circuit_breaker.record_success(self.agent_id)
            await self._flush_billing()
            logger.info(
                f"✅ {self.agent_id} completed task {message.task_id[:8]} "
                f"(status={response.status}, confidence={response.confidence:.2f})"
            )
            return response

        except asyncio.CancelledError:
            # External cancellation — never swallow, never retry, and never count it as a
            # failure: the caller stopped us (a user cancelling a long turn, a parent's budget,
            # shutdown). Counting it let a few cancels in a row open the breaker and disable
            # the agent for every later request.
            await self._flush_billing()
            raise

        except (LLMRateLimitError, LLMUnavailableError) as e:
            # Transient retries exhausted.
            error_type = "rate_limit" if isinstance(e, LLMRateLimitError) else "unavailable"
            last_error = f"{error_type}: {e}"
            logger.warning(
                f"❌ {self.agent_id} transient error exhausted retries ({error_type}): {e}"
            )

        except asyncio.TimeoutError:
            # Structural budget mismatch — running again inside the same timeout
            # cannot help. Surfaced as failure, never retried.
            last_error = "Task execution timeout"
            is_timeout = True
            logger.warning(
                f"⏱️ {self.agent_id} timeout (no retry — budget mismatch, not transient failure)"
            )

        except Exception as e:
            # Deterministic by assumption — retry would only delay the failure
            # and obscure the bug from logs.
            last_error = str(e)
            logger.warning(
                f"❌ {self.agent_id} failed (no retry — non-transient): {e}"
            )

        # All non-success paths converge here.
        self.circuit_breaker.record_failure(self.agent_id)
        await self._flush_billing()

        error_message = f"Agent failed. Last error: {last_error}"
        if is_timeout:
            return AgentResponse.timeout(
                task_id=message.task_id, agent_id=self.agent_id, error=error_message,
            )
        return AgentResponse.failure(
            task_id=message.task_id, agent_id=self.agent_id, error=error_message,
        )
    
    async def _execute_with_timeout(self, message: AgentMessage) -> AgentResponse:
        """
        Execute with timeout protection.

        Timeout resolution strategy:
        - message.timeout_ms overrides agent config
        - agent config applies when message timeout is None
        - if both None, execute without timeout (routing agents)
        """
        timeout_ms = message.timeout_ms if message.timeout_ms is not None else self.config.timeout_ms
        deadline_token = None
        if self.SETS_RUN_DEADLINE:
            deadline_token = CURRENT_RUN_DEADLINE.set(
                None if timeout_ms is None else time.monotonic() + timeout_ms / 1000)
        try:
            if timeout_ms is None:
                return await self.execute(message)

            timeout_seconds = timeout_ms / 1000

            try:
                return await asyncio.wait_for(
                    self.execute(message),
                    timeout=timeout_seconds
                )
            except asyncio.TimeoutError:
                raise asyncio.TimeoutError(
                    f"Agent {self.agent_id} exceeded timeout of {timeout_seconds}s"
                )
        finally:
            if deadline_token is not None:
                CURRENT_RUN_DEADLINE.reset(deadline_token)
    
    # ---------------------------------------------------------------------- #
    # Lifecycle hooks                                                        #
    # ---------------------------------------------------------------------- #
    #
    # Agents call these at fixed lifecycle points instead of writing
    # logger.info/error directly.  Changing logging infrastructure
    # (format, fields, telemetry) requires editing only these methods.
    #
    # Override any hook in a subclass to add custom behaviour for a specific
    # agent.  The default implementations log via the shared logger.
    # ---------------------------------------------------------------------- #

    def _on_agent_start(self, text: str = "") -> None:
        """Lifecycle hook: called at the top of execute() with the user text."""
        preview = f"'{text[:60]}...'" if len(text) > 60 else f"'{text}'"
        logger.info(f"[{self.agent_id}] start → {preview}")

    def _on_agent_success(self, char_count: int = 0, token_count: int = 0, output_text: str = "") -> None:
        """Lifecycle hook: called before returning a successful AgentResponse.

        output_text: final text shown to the user. Accepted for call-site compatibility;
        it had fed the GCS prompt-dump bucket, which was removed with PromptDebugLogger
        (TD-1, 2026-06-29) — BigQuery is the only content-capture path now.
        """
        if token_count:
            logger.info(f"✅ [{self.agent_id}] done ({char_count} chars, {token_count} tokens)")
        else:
            logger.info(f"✅ [{self.agent_id}] done ({char_count} chars)")

    def _execution_models(self) -> List[str]:
        """The models that served this execution's billed calls, in first-use order: the open TokenLedger's legs.

        Keyed by the model that ran (``_call_llm`` adds under the fallback model after a cross-provider failover),
        so a log line built from it names what ran, not what was configured. Embedding models (billed on the same
        ledger) are left out: the label names LLMs only. Empty outside a billing scope
        (``process()`` opens one) or before any call was billed.
        """
        ledger = current_ledger()
        return [m for m in ledger.by_model if m not in EMBEDDING_MODELS] if ledger is not None else []

    async def _flush_billing(self) -> None:
        """Durably record this execution's usage: the account's counters (skipped if
        quota_service/account_id unset) and, under a project tag, the project's spend
        record. No-op if no billing scope is open or no tokens accrued.

        Awaited, NOT fire-and-forget: the write must land while the request still
        holds CPU. On Cloud Run a task detached after the request returns is starved
        by CPU throttling and lost when the instance recycles (the old path also
        buffered in-memory before writing — doubly lossy). Best-effort: the quota
        service swallows write errors, so billing never breaks the agent response.
        """
        ledger = current_ledger()
        if ledger is None:
            return
        bills_account = bool(self._quota_service and ledger.account_id)
        tag = current_project_tag() if self._project_spend is not None else None
        if not bills_account and tag is None:
            return
        if ledger.is_empty:
            return
        cost = ledger.cost()
        if bills_account:
            # Priced per model by the ledger — NOT by the agent's default model. Smart
            # resolves its tier per request and WebSearch downgrades fetch_url, so the
            # default under-/over-reported whole executions (TD-7). `model` here is only
            # a label for the port's signature; no implementation reads it.
            await self._quota_service.record_usage(
                account_id=ledger.account_id,
                model=ledger.dominant_model or "unknown",
                tokens=ledger.total_tokens,
                cost=cost,
            )
        if tag is not None:
            await self._record_project_spend(tag, cost)

    async def _record_project_spend(self, tag: ProjectBillingTag, cost: float) -> None:
        """Add this execution's cost to the current project's spend record (`domain.project_spend`), beside the
        account counters, whenever tokens accrued (a model with no price row adds 0.0, as on the account). Best-effort
        like the quota service: a failed write is logged and dropped, never breaking the response or the account
        record."""
        try:
            await self._project_spend.record(tag, cost, datetime.now(timezone.utc).date())
        except Exception as e:
            logger.error(f"❌ [{self.agent_id}] project spend of {tag.slug} ({tag.kind.value}) not recorded: {e}",
                         exc_info=True)

    def _on_agent_error(self, error: Exception, context: str = "execute") -> None:
        """Lifecycle hook: called in the except block of execute().

        context: optional label for WHERE the error occurred (default: "execute").
        """
        if isinstance(error, (LLMUnavailableError, LLMRateLimitError)):
            logger.error(f"❌ [{self.agent_id}] error in {context}: {error}")
        else:
            logger.error(f"❌ [{self.agent_id}] error in {context}: {error}", exc_info=True)

    def _on_delegation(self, intent: str, query: str = "") -> None:
        """Lifecycle hook: called before each specialist delegation.

        Used by orchestrator agents (Quick, Smart) that delegate to specialists.
        """
        preview = f"'{query[:60]}...'" if len(query) > 60 else f"'{query}'"
        logger.info(f"[{self.agent_id}] → delegate: intent={intent} query={preview}")

    @staticmethod
    def _build_tool_turn(response, tool_results: list) -> list:
        """Build message history entries from an LLM response with tool calls + results.

        Delegates to domain-level build_tool_turn(). See its docstring for details.
        """
        from ..domain.llm import build_tool_turn
        return build_tool_turn(response, tool_results)

    @staticmethod
    def _build_delegate_tool_declaration(available_intents: list, turned_off: bool = False) -> dict:
        """Build the delegate_to_specialist tool declaration for LLM APIs.

        Collects context_schema fields from all available intents and exposes
        them as typed properties on the context parameter — so Gemini can
        populate them from the conversation instead of generating an empty {}.

        `turned_off`: the user's profile removed at least one intent from the list (never another cause of a shorter
        list). agents_registry in the system prompt still describes those, so the description says so.
        """
        intents_description = "\n".join(
            f"- {i['name']}: {i['description']}" for i in available_intents
        ) or (no_intents_line() if turned_off else "(no specialist agents registered)")

        context_properties: dict = {}
        for intent in available_intents:
            for field_name, field_spec in intent.get("context_schema", {}).items():
                if field_name not in context_properties:
                    # Shorthand string -> plain string param; an already
                    # JSON-schema-shaped dict (e.g. an array param) passes through
                    # verbatim.
                    context_properties[field_name] = (
                        {"type": "string", "description": field_spec}
                        if isinstance(field_spec, str) else field_spec
                    )

        context_param: dict = {
            "type": "object",
            "description": (
                "Structured parameters for intents that require them. "
                "See agents_registry in your system prompt for required fields per intent."
            ),
        }
        if context_properties:
            context_param["properties"] = context_properties

        return {
            "name": "delegate_to_specialist",
            "description": (
                "Commission work from a specialist: another model that works on its own and returns its result to you. "
                "You write the commission in `query`, in words; "
                "`intent` only picks which specialist takes it; "
                "`context` carries the refs and any field the commission's line names for its input. "
                "The names in the list below are commissions, not tools: you never call a name directly, "
                "you call this tool with it in `intent`.\n\n"
                f"Commissions (values for `intent`):\n{intents_description}\n\n"
                "Where your system prompt has an agents_registry, it says how to word `query` for each commission "
                "and which `context` fields it needs."
                + (f" {turned_off_intents_note()}" if turned_off else "")
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "intent": {
                        "type": "string",
                        "description": (
                            "Which specialist takes the commission: a name copied exactly from the list in this "
                            "tool's description (a commission name, not a tool)."
                        ),
                    },
                    "query": {
                        "type": "string",
                        "description": (
                            "The commission itself, in words, worded as agents_registry says for the chosen intent; "
                            "where it says nothing, a self-contained brief of what you need and why. "
                            "Never a JSON object of arguments."
                        ),
                    },
                    "context": context_param,
                },
                "required": ["intent", "query"],
            },
        }

    # ---------------------------------------------------------------------- #
    # Debug logging helpers                                                  #
    # ---------------------------------------------------------------------- #
    # ``_debug_raw_turn`` (below) is the only live debug helper: a summary-only
    # ``logger.info`` line for agents that bypass ``LLMPort`` (e.g.
    # ``ClaudeDeepResearchRunnerAgent``). The legacy GCS prompt-dump
    # (``PromptDebugLogger``) was removed — content capture now goes to the
    # BigQuery store via ``_call_llm`` → ``PromptContentStore.record_turn``.

    def _debug_raw_turn(
        self,
        system_blocks: list[dict],
        user_content: str,
        response_texts: list[str],
        tokens: int,
        turn: int,
        model: str = "",
    ) -> None:
        """Debug logging for agents that call the LLM SDK directly (not via LLMPort).

        Intended as an explicit escape hatch for ClaudeDeepResearchRunnerAgent and any
        future agent that must bypass LLMPort (e.g. native built-in tools) and therefore
        never reaches the BigQuery capture in _call_llm. This is the only debug helper —
        the legacy GCS prompt-dump was removed (TD-1).

        system_blocks: raw system list[dict] as sent to the API (each has "text" key).
        user_content:  user message sent in messages[].
        response_texts: text blocks extracted from the response content.
        tokens:        input + output tokens for this turn.
        turn:          0-based turn index.
        model:         model name for metadata.
        """
        response_chars = sum(len(t) for t in response_texts)
        logger.info(
            "[debug_raw_turn] agent=%s model=%s turn=%d tokens=%d response_chars=%d",
            self.agent_type or self.agent_id, model, turn, tokens, response_chars,
        )

    def _set_execution_context(self, context: "AgentExecutionContext") -> None:
        """Store the AgentExecutionContext for fallback provider access in _call_llm.

        Called by orchestrator agents (Router, Quick, Smart) after receiving their
        execution context. Enables transparent fallback to a secondary provider on
        LLMRateLimitError / LLMUnavailableError without any agent-level awareness.
        """
        self._agent_execution_context = context

    def _provider_call_scope(self) -> "contextlib.AbstractContextManager[Any]":
        """Context the provider calls of `_call_llm` run in. Default: none.

        An agent whose requests carry file contents overrides it to keep the provider SDKs' own spans (which would
        hold those contents) from being created. `_emit_llm_span` and the prompt-content record stay outside it.
        """
        return contextlib.nullcontext()

    def _record_primary_success(self, resilience: Any, primary_name: str) -> None:
        """Record a primary-provider success, unless the breaker is open by now.

        Other calls can trip the breaker while this one was in flight; a success admitted before the trip is older
        evidence than the failures that tripped it, so it must not close the breaker. Used by the first attempt and
        by the same-provider retry, so the rule has one home.
        """
        if resilience.is_provider_open(primary_name):
            logger.info(
                "provider_breaker_stale_success provider=%s agent=%s: the breaker tripped during the call; "
                "it stays open", primary_name, self.config.agent_type,
            )
        else:
            resilience.record_success(primary_name)

    @staticmethod
    def _llm_provider_name(llm: Any) -> str:
        """The provider's own name for the telemetry record; a non-str answer (a test double) is ""."""
        name = llm.provider_name() if hasattr(llm, "provider_name") else ""
        if asyncio.iscoroutine(name):  # an AsyncMock double answers with a coroutine
            name.close()
        return name if isinstance(name, str) else ""

    async def _call_llm(
        self,
        request: "LLMRequest",
        turn: int = 0,
        *,
        llm_override: Optional["LLMPort"] = None,
        fallback_ctx_override: Optional["AgentExecutionContext"] = None,
    ) -> "LLMResponse":
        """Invoke the agent LLM and record the call: an `llm.call` span and, when a content store is wired, a BigQuery row.

        All agents MUST call this instead of self.llm / self._llm directly.
        Changing debug logging = edit this method only.

        Resolves the LLM service via (in priority order):
          1. ``llm_override`` keyword argument (per-call override; used by
             agents that resolve their execution context per-message and
             must not mutate ``self.llm``).
          2. ``self.llm`` (Quick/Smart/Router orchestrators).
          3. ``self._llm`` (specialist agents).

        Resilience flow (when ``ctx.resilience_port`` and ``ctx.provider_name`` set):
          1. **Pre-call check.** If the resilience port reports the primary
             breaker open, raise ``ProviderBreakerOpenError`` (consequence
             of past failures, not a new failure — no ``record_failure``).
          2. **Try primary.** On success, ``record_success(primary)`` — unless the
             breaker is OPEN by now: other calls tripped it while this one was in
             flight, and a success admitted before the trip is older evidence than
             the failures that tripped it, so it must not close the breaker.
          3. **On any FAILOVER_TRIGGER_TYPES.** ``record_failure(primary)``
             unless the error is itself ``ProviderBreakerOpenError`` (already
             accounted for). Then dispatch fallback.
          4. **Pre-fallback check.** If no fallback configured, OR fallback
             breaker is open, raise ``BothProvidersUnavailableError`` carrying
             the primary cause. Log ``event="llm_both_open"``. Terminal: NOT
             a FAILOVER trigger — caller must wait for cooldown.
          5. **Try fallback.** On success, return — but do NOT call
             ``record_success(fallback)``: full-reset semantics on
             ``InMemoryProviderResilience`` (`adapter:72-74`) would erase
             accumulated fallback failures after one lucky call. Asymmetry
             is intentional; see `decisions/provider_resilience_port.md`.
          6. **On fallback failure (FAILOVER_TRIGGER_TYPES).**
             ``record_failure(fallback)``, then raise
             ``BothProvidersUnavailableError`` with primary cause.

        **Transcript-integrity invariant (one transcript = one provider).** Steps
        4–6 (cross-provider failover) run ONLY when ``request.messages`` carries no
        provider-locked turn. If it does (any ``tool_call``/``tool_response`` part,
        or any ``raw_content`` — i.e. a multi-turn delegation transcript), a
        primary FAILOVER error is handled WITHOUT switching providers: retry the
        same provider up to ``_SAME_PROVIDER_RETRY_ATTEMPTS`` times for transient
        errors, else raise the terminal ``TranscriptLockedError`` (caught upstream
        → clean Smart→Quick fallback). Mixing providers mid-transcript corrupts it
        (tool_use ids / thinking / cache). See
        decisions/transcript_integrity_one_provider.md.

        **A model the provider does not know.** A context may name a model in its tier's place, with the tier's own
        behind it (``ctx.tier_model_name``, a project type's model). When the provider refuses the call because of
        that model (``names_unknown_model``), the same call goes to the tier's model of the same provider, with
        everything above as for any call; the refusal is an ERROR line each time, and the alerting proxy's alert.
        """
        llm = llm_override if llm_override is not None else (
            getattr(self, "llm", None) or getattr(self, "_llm", None)
        )
        if llm is None:
            raise RuntimeError(
                f"{self.agent_id}: no LLM service configured "
                f"(set self.llm or self._llm before calling _call_llm, "
                f"or pass llm_override=)"
            )
        ctx = (
            fallback_ctx_override
            if fallback_ctx_override is not None
            else self._agent_execution_context
        )
        primary_name = ctx.provider_name if ctx else ""
        resilience = ctx.resilience_port if ctx else None
        failover_tuple = tuple(FAILOVER_TRIGGER_TYPES)
        # The model that actually served this turn — the billing basis. Rebound below
        # when a cross-provider failover re-serves the turn on the fallback model.
        served_model = request.model_name
        served_request = request          # the request that was actually served (the fallback's after a failover)
        # Agents run without an execution context (ALLOWED_WITHOUT) have no primary_name; the provider that
        # served the call still names itself. Breaker and failover keep reading primary_name.
        served_provider = primary_name or self._llm_provider_name(llm)

        _t0 = time.perf_counter()
        _t0_ns = time.time_ns()
        try:
            if resilience and primary_name and resilience.is_provider_open(primary_name):
                # Short-circuit before primary call. Routes to fallback via the
                # same except path as adapter-translated failures — uniform flow.
                raise ProviderBreakerOpenError(primary_name)
            with self._provider_call_scope():
                response = await llm.generate_content(request=request)
            if resilience and primary_name:
                self._record_primary_success(resilience, primary_name)
        except LLMClientError as e:
            tier_model = ctx.tier_model_name if ctx is not None else None
            if ctx is None or tier_model is None or not names_unknown_model(e, request.model_name):
                raise
            logger.error(
                "llm_model_unknown agent=%s %s refused model=%s http=%s, the tier's model=%s answers: %s",
                self.config.agent_type, primary_name, request.model_name, e.http_status, tier_model, str(e)[:300],
                extra={"event": "llm_model_unknown", "agent_type": self.config.agent_type,
                       "primary_provider": primary_name, "http_status": e.http_status})
            response = await self._call_llm(
                request.model_copy(update={"model_name": tier_model}), turn, llm_override=llm,
                fallback_ctx_override=ctx.model_copy(update={"model_name": tier_model, "tier_model_name": None}))
            return response.model_copy(update={"served_by_tier_model": tier_model})
        except failover_tuple as e:
            # Account real failures only. ProviderBreakerOpenError is the
            # consequence of past record_failure calls; counting it again
            # would create a self-amplifying loop on the open breaker.
            if (
                resilience
                and primary_name
                and not isinstance(e, ProviderBreakerOpenError)
            ):
                resilience.record_failure(primary_name, agent_type=self.config.agent_type)

            # ── Transcript-integrity invariant: one transcript = one provider ──
            # A multi-turn transcript is provider-specific (tool_use ids, thinking
            # blocks, raw_content, cache). Re-serving a turn on the FALLBACK
            # provider mid-loop corrupts the next turn (2026-06-29 orphan
            # tool_use_id → 400). When the transcript is provider-locked we never
            # cross-provider-failover: retry the SAME provider for transient
            # errors, else raise the terminal TranscriptLockedError (which flows
            # to the existing Smart→Quick fallback with a clean transcript).
            # tool-part presence catches the orphan-id bug; raw_content presence
            # independently catches thinking-replay (a model turn can carry
            # raw_content without a tool_call). raw_content is an SDK object never
            # persisted to session history — set in-loop by build_tool_turn — so
            # turn-1 / single-call requests are unlocked and behave as before.
            # See decisions/transcript_integrity_one_provider.md.
            transcript_locked = any(
                part.tool_call or part.tool_response
                for msg in request.messages
                for part in msg.parts
            ) or any(msg.raw_content is not None for msg in request.messages)

            if transcript_locked:
                # Same-provider retry for transient mid-loop errors. Skipped for
                # ProviderBreakerOpenError — the breaker is open, retrying the
                # same provider is pointless; go straight to terminal.
                retry_error = e
                retried_ok = False
                if not isinstance(e, ProviderBreakerOpenError):
                    policy = self.retry_policy
                    for attempt in range(1, self._SAME_PROVIDER_RETRY_ATTEMPTS + 1):
                        clock = CURRENT_TURN_CLOCK.get()
                        if clock is not None and not clock.can_retry():
                            logger.warning(
                                "llm_same_provider_retry skipped: turn budget in wrap-up reserve agent=%s (%s)",
                                self.config.agent_type, primary_name,
                            )
                            break
                        backoff = policy.transient_backoff_base_seconds * (
                            2 ** (attempt - 1)
                        )
                        if policy.transient_jitter_seconds > 0:
                            backoff += random.uniform(0, policy.transient_jitter_seconds)
                        logger.warning(
                            "llm_same_provider_retry agent=%s %s attempt=%d/%d cause=%s http=%s: %s",
                            self.config.agent_type, primary_name, attempt, self._SAME_PROVIDER_RETRY_ATTEMPTS,
                            _ERROR_TYPE_LOG_LABEL[type(retry_error)],
                            retry_error.http_status, str(retry_error)[:300],
                            extra={
                                "event": "llm_same_provider_retry",
                                "agent_type": self.config.agent_type,
                                "primary_provider": primary_name,
                                "attempt": attempt,
                                "error_type": _ERROR_TYPE_LOG_LABEL[type(retry_error)],
                                "http_status": retry_error.http_status,
                            },
                        )
                        await asyncio.sleep(backoff)
                        if clock is not None and not clock.can_retry():
                            # The backoff itself ate the budget: call_timeout() would floor at 1 s,
                            # a call that cannot succeed and reads as "timeout after 1s".
                            logger.warning(
                                "llm_same_provider_retry skipped: backoff used up the turn budget agent=%s (%s)",
                                self.config.agent_type, primary_name,
                            )
                            break
                        retry_request = request
                        if clock is not None:
                            # The original request's timeout (if any) was computed when the
                            # call started; a clock's remaining budget only shrinks, so re-clamp
                            # at retry time rather than reusing the stale value (a call that
                            # started with T=1380s and failed after 1000s must not retry with
                            # T=1380s again — it could run past the wrap-up reserve / hard stop).
                            retry_timeout = (
                                clock.call_timeout()
                                if request.timeout is None
                                else min(request.timeout, clock.call_timeout())
                            )
                            retry_request = request.model_copy(update={"timeout": retry_timeout})
                        try:
                            with self._provider_call_scope():
                                response = await llm.generate_content(request=retry_request)
                            if resilience and primary_name:
                                self._record_primary_success(resilience, primary_name)
                            retried_ok = True
                            break
                        except failover_tuple as retry_e:
                            retry_error = retry_e
                            if (
                                resilience
                                and primary_name
                                and not isinstance(retry_e, ProviderBreakerOpenError)
                            ):
                                resilience.record_failure(
                                    primary_name, agent_type=self.config.agent_type
                                )
                if not retried_ok:
                    logger.warning(
                        # Cause folded into the message (extra fields don't reach Cloud Logging).
                        "llm_transcript_locked agent=%s %s cause=%s http=%s turn=%d: %s",
                        self.config.agent_type, primary_name, _ERROR_TYPE_LOG_LABEL[type(retry_error)],
                        retry_error.http_status, turn, str(retry_error)[:300],
                        extra={
                            "event": "llm_transcript_locked",
                            "agent_type": self.config.agent_type,
                            "primary_provider": primary_name,
                            "error_type": _ERROR_TYPE_LOG_LABEL[type(retry_error)],
                            "http_status": retry_error.http_status,
                            "turn": turn,
                        },
                    )
                    raise TranscriptLockedError(
                        provider_name=primary_name,
                        cause=retry_error,
                        turn=turn,
                    ) from retry_error
                # retried_ok: response is set → fall through to the success tail.
            else:
                fallback_provider = ctx.fallback_provider if ctx else None
                fallback_name = ctx.fallback_provider_name if ctx else None

                # Pre-fallback breaker check + missing-fallback check collapse to
                # the same terminal outcome.
                fallback_open = bool(
                    resilience
                    and fallback_name
                    and resilience.is_provider_open(fallback_name)
                )
                if fallback_provider is None or fallback_open:
                    logger.warning(
                        # Cause folded into the message: StructuredLogHandler only serializes
                        # record.labels, so `extra` fields never reach Cloud Logging.
                        "%s agent=%s %s→%s cause=%s http=%s: %s",
                        "llm_both_open" if fallback_open else "llm_no_fallback",
                        self.config.agent_type, primary_name, fallback_name,
                        _ERROR_TYPE_LOG_LABEL[type(e)], e.http_status, str(e)[:300],
                        extra={
                            "event": "llm_both_open" if fallback_open else "llm_no_fallback",
                            "agent_type": self.config.agent_type,
                            "primary_provider": primary_name,
                            "fallback_provider": fallback_name,
                            "error_type": _ERROR_TYPE_LOG_LABEL[type(e)],
                            "http_status": e.http_status,
                        },
                    )
                    raise BothProvidersUnavailableError(
                        primary_name=primary_name,
                        fallback_name=fallback_name,
                        primary_cause=e,
                    ) from e

                clock = CURRENT_TURN_CLOCK.get()
                if clock is not None and clock.in_reserve():
                    # A failover started in the wrap-up reserve would eat the wrap-up's time.
                    logger.warning(
                        "llm_fallback skipped: turn budget in wrap-up reserve agent=%s (%s→%s)",
                        self.config.agent_type, primary_name, fallback_name,
                    )
                    raise BothProvidersUnavailableError(
                        primary_name=primary_name,
                        fallback_name=fallback_name,
                        primary_cause=e,
                    ) from e

                logger.warning(
                    # Cause folded into the message (extra fields don't reach Cloud Logging).
                    "llm_fallback agent=%s %s→%s cause=%s http=%s: %s",
                    self.config.agent_type, primary_name, fallback_name,
                    _ERROR_TYPE_LOG_LABEL[type(e)], e.http_status, str(e)[:300],
                    extra={
                        "event": "llm_fallback",
                        "agent_type": self.config.agent_type,
                        "primary_provider": primary_name,
                        "fallback_provider": fallback_name,
                        "error_type": _ERROR_TYPE_LOG_LABEL[type(e)],
                        "http_status": e.http_status,
                    },
                )
                fallback_update: Dict[str, Any] = {"model_name": ctx.fallback_model_name}
                if clock is not None:
                    # Same shape as the same-provider retry: the budget only shrinks, so
                    # the fallback call is re-clamped to what is left now.
                    fallback_update["timeout"] = (
                        clock.call_timeout()
                        if request.timeout is None
                        else min(request.timeout, clock.call_timeout())
                    )
                fallback_request = request.model_copy(update=fallback_update)
                try:
                    with self._provider_call_scope():
                        response = await fallback_provider.generate_content(
                            request=fallback_request
                        )
                    served_model = fallback_request.model_name
                    served_request = fallback_request
                    served_provider = fallback_name or primary_name
                    logger.info(
                        "llm_fallback_ok agent=%s %s→%s model=%s",
                        self.config.agent_type, primary_name, fallback_name, served_model,
                    )
                    if isinstance(response, _LLMResponse):   # a copy: the provider's object is not ours to change
                        response = response.model_copy(update={"served_by_fallback": fallback_name or ""})
                    # Asymmetry by design — see method docstring step 5.
                except failover_tuple as fb_e:
                    if resilience and fallback_name:
                        resilience.record_failure(fallback_name, agent_type=self.config.agent_type)
                    logger.warning(
                        # Cause folded into the message (extra fields don't reach Cloud Logging).
                        "llm_fallback_failed agent=%s %s→%s primary=%s fallback=%s: %s",
                        self.config.agent_type, primary_name, fallback_name,
                        _ERROR_TYPE_LOG_LABEL[type(e)], _ERROR_TYPE_LOG_LABEL[type(fb_e)],
                        str(fb_e)[:300],
                        extra={
                            "event": "llm_fallback_failed",
                            "agent_type": self.config.agent_type,
                            "primary_provider": primary_name,
                            "fallback_provider": fallback_name,
                            "primary_error_type": _ERROR_TYPE_LOG_LABEL[type(e)],
                            "fallback_error_type": _ERROR_TYPE_LOG_LABEL[type(fb_e)],
                        },
                    )
                    raise BothProvidersUnavailableError(
                        primary_name=primary_name,
                        fallback_name=fallback_name,
                        primary_cause=e,
                    ) from fb_e
                except LLMClientError as fb_client_e:
                    if isinstance(fb_client_e, LLMAccountError):
                        raise   # the fallback's account: an outage for everyone, not a refusal
                    # A refusal by the fallback is not the primary's refusal: name the provider that raised it
                    # (USER_DRIVE_INDEXING_RFC §25.4.4, N7). Still an LLMClientError for every other caller.
                    logger.warning(
                        "llm_fallback_refused agent=%s %s→%s http=%s: %s",
                        self.config.agent_type, primary_name, fallback_name, fb_client_e.http_status, str(fb_client_e)[:300],
                    )
                    raise LLMFallbackClientError(
                        str(fb_client_e), http_status=fb_client_e.http_status,
                        provider_name=fallback_name or "",
                    ) from fb_client_e
        ledger = current_ledger()
        if response.usage_metadata and ledger is not None:
            m = response.usage_metadata
            try:
                ledger.add(
                    model=served_model,
                    prompt_tokens=m.prompt_tokens,
                    completion_tokens=m.completion_tokens,
                    cache_read_tokens=getattr(m, "cache_read_tokens", 0),
                    cache_creation_tokens=getattr(m, "cache_creation_tokens", 0),
                    cache_creation_1h_tokens=getattr(m, "cache_creation_1h_tokens", 0),
                )
            except (TypeError, AttributeError):
                logger.debug("Non-conforming usage_metadata (e.g. test mock) — skipping billing accumulation")
        elif response.usage_metadata:
            logger.debug(
                "No billing scope open for %s — usage not accumulated "
                "(expected only outside process())", self.agent_id
            )
        latency_ms = (time.perf_counter() - _t0) * 1000.0
        self._emit_llm_span(served_request, response, turn, latency_ms, served_provider, _t0_ns)
        # Best-effort content capture. record_turn builds the record + schedules
        # the write inside the adapter and returns immediately — zero latency,
        # never raises. No-op when no store is configured.
        if self._prompt_content_store is not None:
            await self._prompt_content_store.record_turn(
                request=served_request,   # model/provider columns name what served, not what was asked
                response=response,
                agent_id=self.agent_id,
                agent_type=self.agent_type,
                account_id=ledger.account_id if ledger else None,
                turn=turn,
                latency_ms=latency_ms,
                provider=served_provider,
            )
        return response

    async def _call_llm_recitation_aware(
        self,
        request: "LLMRequest",
        turn: int = 0,
    ) -> "LLMResponse":
        """``_call_llm`` plus one retry when the provider blocks the output as recitation.

        A recitation block is not a model failure — the request asked for something the
        filter reads as reproducing source material (e.g. "build a newspaper page from
        this article copy"). It returns HTTP 200 with zero parts, so it needs handling
        here rather than in the retry policy, which only sees exceptions.

        Single-shot generation agents only. Do NOT use inside a delegation loop: the
        directive is appended to the last user message, which assumes that message is
        the whole assignment.
        """
        response = await self._call_llm(request, turn=turn)
        if response.finish_reason is not FinishReason.RECITATION:
            return response

        logger.warning(
            "🔁 [%s] Provider blocked output as recitation — retrying with a paraphrase "
            "directive (turn=%s)", self.agent_id, turn,
        )
        return await self._call_llm(
            append_user_directive(request, RECITATION_RETRY_DIRECTIVE),
            turn=turn + 1,
        )

    def _emit_llm_span(
        self,
        request: "LLMRequest",
        response: "LLMResponse",
        turn: int,
        latency_ms: float,
        provider: str,
        start_ns: int,
    ) -> None:
        """Emit a leaf ``llm.call`` span (metadata only — never content).

        Nests under the active request span (e.g. ``conversation.agent_response``)
        so the LLM call shows up as a timed node in the trace. Carries token
        counts and latency, but never the prompt/response text — that lives only
        in the content store (PromptContentStore), joined by trace_id. Best-effort.
        """
        try:
            tracer = get_tracer()
            span = tracer.start_span("llm.call", start_time=start_ns)
            try:
                span.set_attribute("llm.model", request.model_name or "")
                span.set_attribute("llm.agent_type", self.agent_type)
                span.set_attribute("llm.turn", turn)
                span.set_attribute("llm.latency_ms", latency_ms)
                if provider:
                    span.set_attribute("llm.provider", provider)
                m = response.usage_metadata
                if m:
                    span.set_attribute("llm.tokens.prompt", getattr(m, "prompt_tokens", 0))
                    span.set_attribute("llm.tokens.completion", getattr(m, "completion_tokens", 0))
                    span.set_attribute("llm.tokens.total", getattr(m, "total_tokens", 0))
                    span.set_attribute("llm.tokens.cache_read", getattr(m, "cache_read_tokens", 0))
                span.set_attribute("llm.tool_calls", len(response.tool_calls))
            finally:
                span.end()
        except Exception as e:  # tracing must never break the LLM path
            logger.debug("llm.call span emission skipped: %s", e)

    def _get_alternative_agents(self) -> Optional[list[str]]:
        """
        Get suggestions for alternative agents.

        Override in subclasses to provide intelligent fallback suggestions.
        """
        return None
    
    def get_status(self) -> Dict[str, any]:
        """
        Get agent status for monitoring.
        
        Returns:
            Status dictionary with agent info and circuit breaker state
        """
        return {
            "agent_id": self.agent_id,
            "agent_type": self.agent_type,
            "model": self.config.llm_model,
            "capabilities": self.config.capabilities,
            "circuit_breaker": self.circuit_breaker.get_status(self.agent_id)
        }
