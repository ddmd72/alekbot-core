"""
Agent Runtime Configuration
============================

Central registry of tunable BEHAVIOR parameters for all agents.
Edit values here — agents reference these at class-definition time.

PROVIDER CONFIGURATION IS SEPARATE:
    Default provider, allowed providers, required capabilities, and fallback chain
    are defined per-agent-type in AgentProviderStrategy:
        → src/services/agent_context_builder.py :: AgentProviderStrategy.STRATEGIES

NOTE on BaseAgent.HISTORY_FULL_TURNS:
    BaseAgent cannot import from infrastructure/ (circular import:
    infrastructure/__init__.py → agent_coordinator.py → agents/__init__.py → base_agent.py).
    HISTORY_FULL_TURNS in base_agent.py is assigned as a literal with a comment pointing here.
    Keep BaseAgentConfig.history_full_turns in sync manually.

Extension path (Level 2 — dynamic overrides):
    To support per-user/per-account Firestore overrides without touching agent code,
    replace class-level constant assignments with constructor-injected instance attributes
    and introduce a get_agent_config(agent_type, user_id) function backed by an
    AgentConfigPort adapter that checks Firestore before returning static defaults.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, Optional

from ..domain.drive_index_params import (
    PASSAGES_OUTPUT_TOKENS, PASSAGES_TIMEOUT_S, PROFILER_OUTPUT_TOKENS, PROFILER_TIMEOUT_S, TRIAGE_OUTPUT_TOKENS,
    TRIAGE_TIMEOUT_S,
)
from ..domain.user import PerformanceTier


# ========================================================================
# ARCHITECTURE FIX: Feature flags read from env ONCE at import time.
# Previously agents called os.getenv() inline — violates DI rule
# (agents must not read env vars directly). Now agents import these
# module-level constants instead of calling os.getenv() at runtime.
# ========================================================================
ENABLE_GROUNDING_ATTRIBUTION: bool = os.getenv(
    "ENABLE_GROUNDING_ATTRIBUTION", "false"
).lower() == "true"

DEEP_RESEARCH_SECOND_PASS: bool = os.getenv(
    "DEEP_RESEARCH_SECOND_PASS", "true"
).lower() != "false"


# ---------------------------------------------------------------------------
# BaseAgent (src/agents/base_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class BaseAgentConfig:
    # Most-recent model turns to keep at full text (not summarised).
    # !! Must stay in sync with BaseAgent.HISTORY_FULL_TURNS literal (see NOTE above).
    history_full_turns: int = 5


# ---------------------------------------------------------------------------
# RouterAgent (src/agents/core/router_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class RouterAgentConfig:
    # History turns passed to the triage LLM call
    context_window: int = 5
    # Biographical context fetch limit
    biographical_limit: int = 100
    # complexity_threshold / confidence_threshold removed: RFC TASK_COMPLEXITY_EXECUTION_SETTINGS.
    # Router no longer routes on numeric complexity — all user messages go to Smart; the LLM
    # classifies task_complexity (enum) and TaskExecutionResolver maps it to execution settings.


# ---------------------------------------------------------------------------
# QuickResponseAgent (src/agents/core/quick_response_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class QuickAgentConfig:
    # The history window is the SYSTEM setting `chat_history_window` (setting_registry), not a constant here.
    # Specialist delegation loop limit
    max_delegation_turns: int = 8
    # Retries when a specialist agent call fails
    max_agent_retries: int = 1
    retry_backoff_seconds: float = 0.5
    # AgentConfig field — see RetryPolicy in domain/retry_policy.py for retry behavior.
    # 300 s: covers PDF attachment parsing in the parser child (confirmed >60 s in production)
    timeout_ms: int = 300_000
    # Dispatch-time intent substitution (applied in QuickResponseAgent._delegate_quick).
    intent_remap: Dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# SmartResponseAgent (src/agents/core/smart_response_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class SmartAgentConfig:
    # The history window is the SYSTEM setting `chat_history_window` (setting_registry), not a constant here.
    max_delegation_turns: int = 15
    max_agent_retries: int = 2
    retry_backoff_seconds: float = 1.0
    # 300 s: raised from 120 s to accommodate slower reasoning models (e.g. GPT-5)
    # NOTE: per-call timeout_ms is overridden via AgentMessage.timeout_ms by
    # UserNotificationService (NotificationKind/SLA) — see notification_sla.py.
    # Retry behavior lives in BaseAgent.RETRY_POLICY (RetryPolicy domain object).
    timeout_ms: int = 300_000
    # 64000: increased to accommodate 730-line system prompt + developer_message anchors
    # on OpenAI. Real prompts consume ~10k tokens before answer space.
    # Personality grounding via developer_message is load-bearing; truncation mid-response
    # destroys structured JSON and personality. Providers clamp to model max.
    max_tokens: int = 64_000


# ---------------------------------------------------------------------------
# FactsMemoryAgent (src/agents/memory_search_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class MemorySearchAgentConfig:
    max_tokens: int = 150
    result_limit: int = 10
    timeout_ms: int = 10_000


# ---------------------------------------------------------------------------
# FactQuerySlotsAgent (src/agents/fact_query_slots_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class FactQuerySlotsAgentConfig:
    """The query step: one short JSON object per call. The router's call runs on the router's own cheap model; the
    memory-search call runs on `search_model` with thinking `search_thinking`."""
    max_tokens: int = 2048
    # Used when FACT_QUERY_SLOTS_MODEL is unset (read in composition, never here).
    search_model: str = "claude-haiku-5-5"
    search_thinking: str = "low"


# ---------------------------------------------------------------------------
# PlaybookSelectorAgent (src/agents/playbook_selector_agent.py) — the project pilot
# ---------------------------------------------------------------------------

@dataclass
class PlaybookSelectorAgentConfig:
    """One group's selector: one short JSON object per call (the chosen entries), one retry on invalid output."""
    max_tokens: int = 512
    max_parse_retries: int = 1
    timeout_ms: int = 20_000


# ---------------------------------------------------------------------------
# WebSearchAgent (src/agents/web_search_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class WebSearchAgentConfig:
    """Behavior parameters for WebSearchAgent (two intents: search_web, fetch_url)."""

    timeout_ms: int = 90_000

    # Performance tier for the `fetch_url` intent ONLY. `search_web` always uses the
    # agent's resolved tier (UserBotConfig.get_tier_for_agent("web_search")).
    #
    # WHY A SEPARATE TIER: the two intents are different jobs. `search_web` is multi-angle
    # research — plan searches, weigh sources, reconcile contradictions. `fetch_url` opens
    # one known page and extracts the items named in the request. Measured 2026-07-29
    # (scripts/websearch/): on fetch_url the ECO model matched BALANCED on extracted-item
    # count at ~4.7x lower cost, while on search_web it lost ~25% of findings, ran 2x
    # slower, and dropped the required JSON shape on 1 of 7 real user queries.
    #
    # HOW IT IS APPLIED: this is a TIER, not a model. WebSearchAgent hands it to
    # LLMPort.get_model_for_tier(), so each provider maps it to its own cheap model
    # (OpenAI → gpt-6-luna, Gemini → flash-lite, Claude → haiku). The agent never names
    # a model — see the CLAUDE.md rule "the agent does not select the model itself".
    # Only OpenAI (the web_search default provider) was measured; the others are reached
    # on failover only.
    #
    # Set to None to disable the downgrade and run fetch_url on the agent's own tier.
    fetch_url_tier: Optional[PerformanceTier] = PerformanceTier.ECO


# ---------------------------------------------------------------------------
# ConsolidationAgent (src/agents/consolidation_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class ConsolidationAgentConfig:
    max_turns: int = 15          # max deliberation iterations; Stage 2 on large clusters (25+ facts) needs ~12 turns
    review_max_turns: int = 15   # the review pass's turn cap (Facts S4 §3.3); gate G5 wants every review pass within 13
    facts_limit: int = 50        # biographical cache limit passed at construction
    principles_limit: int = 15   # principles cache limit passed at construction
    # Output token limit. On Gemini 3 Pro, thinking_tokens count against
    # max_output_tokens — HIGH thinking on a complex consolidation turn can
    # consume 20K-30K of thoughts before any tool/text output appears.
    # 32K was tight; 64K leaves headroom for both thinking and the JSON report.
    # Claude doesn't approach this limit (~5-10K typical), so the bump is
    # Gemini-driven and safe across providers.
    max_tokens: int = 64_000
    # Thinking effort: None | "low" | "medium" | "high". None = thinking disabled.
    # Adapters gate thinking on this value — None skips the thinking block entirely.
    thinking_effort: Optional[str] = "medium"
    # Inline cluster review (Stage 2) after Stage 1 in the overflow flow.
    # Set to False to disable and rely on the scheduled ClusterReviewService only.
    inline_cluster_review: bool = True
    # Email triage (Stage 3) defaults — used by _handle_consolidate_email when
    # number_of_batches / batch_size are absent from payload.
    email_triage_passes: int = 1
    # Stage 3 reads email cards: a card is several times a header line and the tool loop re-sends the batch every
    # turn, so a small default batch; the payload's batch_size still overrides. Tune from the dry run.
    email_card_batch_size: int = 50
    # 15 min: covers consolidate_full (Stage 1 ~4 min + Stage 2 ~3 min + Stage 3 ~4 min).
    # Cloud Tasks consolidation tasks should have matching or higher deadline.
    timeout_ms: int = 900_000
    # The model consolidation runs on whenever its provider is Claude (owner ruling 2026-11-20;
    # decisions/sonnet55_adaptive_thinking_stall.md). A pin, so neither the PERFORMANCE tier's model nor
    # CLAUDE_PERFORMANCE_MODEL decides it; a user's model_overrides["consolidation"] still wins.
    claude_model: str = "claude-sonnet-5-5"


# ---------------------------------------------------------------------------
# EmailSearchAgent (src/agents/email_search_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class EmailSearchAgentConfig:
    # the query-slots call (email index v2 slice 8): one JSON object of seven short fields
    slots_max_tokens: int = 1024
    # 300 s: PDF attachment parsing in the parser child can be slow (confirmed >30 s in production)
    timeout_ms: int = 300_000


# ---------------------------------------------------------------------------
# EmailClassificationAgent (src/agents/email_classification_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class EmailClassificationAgentConfig:
    max_parse_retries: int = 1   # one LLM retry on invalid JSON before giving up
    max_tokens: int = 65_535     # near Gemini limit; reasoning mode needs headroom


# ---------------------------------------------------------------------------
# DeepResearchAgent (src/agents/deep_research_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class DeepResearchAgentConfig:
    """
    Behavioral parameters for DeepResearchAgent.

    timeout_ms covers the create_interaction() kick-off call only (returns quickly).
    The 5–60 minute research execution runs via Cloud Tasks polling, not within this timeout.
    """
    # kick-off only — not the research execution time
    # Retry behavior: BaseAgent.RETRY_POLICY (default = retry transients).
    timeout_ms: int  = 30_000


# ---------------------------------------------------------------------------
# ClaudeDeepResearchRunnerAgent (src/agents/claude_deep_research_runner_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class ClaudeDeepResearchRunnerConfig:
    """
    Behavioral parameters for ClaudeDeepResearchRunnerAgent.

    timeout_ms covers the full research execution (up to 30 min per Cloud Task deadline).
    Retry: ClaudeDeepResearchRunnerAgent overrides RETRY_POLICY = NO_RETRY_POLICY
    because a retry doubles wall time (10–25 min) and adds significant cost.
    """
    timeout_ms: int = 1_800_000  # 30 min — used only when invoked via coordinator (legacy path)
    #                              In job_main.py the agent is created with timeout_ms=None
    #                              so the Cloud Run Job task-timeout is the ceiling.


# ---------------------------------------------------------------------------
# ComputeAgent (src/agents/compute_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class ComputeAgentConfig:
    timeout_ms: int = 30_000     # single code_execution call


# ---------------------------------------------------------------------------
# WebSearchLightAgent (src/agents/web_search_light_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class WebSearchLightAgentConfig:
    # One grounded call, ~2 s measured; the ceiling only guards a hung provider on a live phone call.
    timeout_ms: int = 20_000


# ---------------------------------------------------------------------------
# MapsSearchAgent (src/agents/maps_search_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class MapsSearchAgentConfig:
    # MCP-backed agent (Google Maps AI Grounding Lite).
    # Provider resolved via AgentProviderStrategy — no model pin needed.
    # Pricing: free during experimental quota phase.
    # Timeout: allows for multi-turn tool loop (up to 4 turns).
    # thinking="low" is the dominant latency lever: every allowed provider
    # (Gemini 3, Claude, gpt-5) reasons at its model default when thinking is
    # unset. Omitting it made the multi-turn synthesis call run 26-52s. "low"
    # forces the minimum reasoning level (the floor on Gemini 3 / gpt-5 — full
    # off is not available on those families). Provider-agnostic: maps to
    # ThinkingLevel.LOW (Gemini) / reasoning.effort="low" (OpenAI).
    thinking: str = "low"
    timeout_ms: int = 90_000


# ---------------------------------------------------------------------------
# LelikSummarizerAgent (src/agents/lelik_summarizer_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class VoiceSummarizerAgentConfig:
    # Single-shot summary call over one call's turns — one small {title, summary}
    # JSON object, no records (RFC §4.9). A phone call's transcript is bounded by
    # call duration, not an accumulating batch window. Confirm this value against
    # real turn counts during Task 20's manual verification.
    timeout_ms: int = 60_000  # 1 min
    max_tokens: int = 2048
    max_parse_retries: int = 1   # one LLM retry on invalid JSON before giving up


# ---------------------------------------------------------------------------
# DriveDocumentReaderAgent / DriveImageTriageAgent (src/agents/drive_*_agent.py), indexer only
# (USER_DRIVE_INDEXING_RFC §24.2). One call per PDF window or thumbnail batch; no history, no tools.
# ---------------------------------------------------------------------------

@dataclass
class DriveReaderAgentConfig:
    # One window of MODEL_PAGES_PER_CALL pages: ≈ 60 s a round (§24.13). A call past this halves a multi-page window
    # once; a half past it again fails the file (`error`, a counted per-file retry, T-M2b); a single-page window
    # past it, never halved, is a model outage (§24.3). Calibrate with the live model check's timing
    # summary (scripts/validation/drive_model_check.py: slowest call, output tokens/s).
    call_timeout_s: int = 180
    # ≈ 8k output tokens for ten dense pages, plus low-effort thinking, which counts toward the cap on Claude.
    max_tokens: int = 16_000
    max_parse_retries: int = 1
    # Transcription needs no deliberation. Haiku 5.5 takes adaptive thinking + effort (it 400s on
    # thinking.type=enabled); gpt-6-luna reasons by default, so "low" bounds it. A user's agent_thinking wins.
    thinking: str = "low"


@dataclass
class InboxSecretaryAgentConfig:
    """The owner inbox's secretary (decisions/inbox_secretary.md): one tool-less call per letter, free Markdown out."""
    # The largest envelope (5 files, 2.5 MiB together, about 30 statement pages at about 1.2k tokens a page) is about
    # 40k output tokens, plus low thinking. 64k stays within Gemini Flash's 65,536 output-token limit (the default
    # primary); to confirm for gpt-6-luna and claude-haiku-5-5 on the providers' model pages: the repo records no
    # output limits for them. An answer stopped at it is recorded with the "record cut" line. The timeout scales with it: 64k at about 110 tokens/s.
    # Calibrate with the drive reader's live check (scripts/validation/drive_model_check.py).
    call_timeout_s: int = 600
    max_tokens: int = 64_000
    max_empty_retries: int = 1        # an empty answer is asked once more, then the letter is recorded as not read
    # Transcription needs no deliberation (the drive reader's reason); a user's agent_thinking wins. On Gemini Flash
    # "low" is ThinkingLevel.LOW; on gpt-6-luna it is reasoning effort "low", sent as is (the adapter clamps only
    # gpt-5.5-pro up to medium and the sol models' "none" up to low).
    thinking: str = "low"


@dataclass
class DriveTriageAgentConfig:
    call_timeout_s: int = TRIAGE_TIMEOUT_S
    # Triage v2 (USER_DRIVE_INDEXING_RFC §25.4.3, §25.4.4): TRIAGE_BATCH photo descriptions (description, objects with
    # forms, scene, visible text) — the schema's worst case plus a reasoning allowance.
    max_tokens: int = TRIAGE_OUTPUT_TOKENS
    max_parse_retries: int = 1
    thinking: str = "low"


# DriveProfilerAgent / DrivePassageAgent (Search v2, USER_DRIVE_INDEXING_RFC §25.4.1, §25.4.2, §25.4.4): one call per
# file profile or per PASSAGE_CHUNKS_PER_CALL chunks; the caps are the schemas' worst case plus a "low" reasoning
# allowance (unit-tested); a reply stopped at the cap is halved by the runner.
@dataclass
class DriveProfilerAgentConfig:
    call_timeout_s: int = PROFILER_TIMEOUT_S
    max_tokens: int = PROFILER_OUTPUT_TOKENS
    max_parse_retries: int = 1
    thinking: str = "low"


# FactProfilerAgent (FACT_PROFILE_RFC §4.1): one structured call per fact. The probe measured output <= 308 tokens; the
# cap leaves room for adaptive thinking at effort "high", which counts toward it.
@dataclass
class FactProfilerAgentConfig:
    call_timeout_s: int = 60
    max_tokens: int = 16_000
    max_parse_retries: int = 1
    thinking: str = "high"
    # Used when FACT_PROFILER_MODEL is unset (read in composition, never here).
    default_model: str = "claude-sonnet-5-5"


# EmailCardAgent (email index v2): one structured call per mail. The probe measured the lean card on flash-lite (output
# ~0.6 k tokens). `default_model` is used when EMAIL_CARD_MODEL is unset (read in composition and scripts, never here).
@dataclass
class EmailCardAgentConfig:
    call_timeout_s: int = 60
    max_tokens: int = 6_000
    max_parse_retries: int = 1
    thinking: str = "low"
    default_model: str = "gemini-3.5-flash-lite"


# ProjectFoldAgent (PROJECT_CHANNELS_RFC §5.5): one call over a whole project session, at most one retry on an invalid
# answer, run by the project_fold worker task (never on the chat path), so the budget is generous.
@dataclass
class ProjectFoldAgentConfig:
    # One model call: a full session read back from cache plus the whole fold object written out.
    call_timeout_s: int = 600
    # The whole agent run (the prompt-token read, the call and any corrected retries); under the Cloud Tasks 30-minute
    # ceiling. A retry starts only while this budget still holds one `call_timeout_s`.
    timeout_ms: int = 1_320_000
    # Up to two corrected retries of an answer that cannot be applied (not a fold object, or one the checks refuse),
    # in the same request: the first request + the rejected answer + a correction, so a retry reads the session from
    # the cache the first call read (decisions/project_fold_cached_retry.md). Gated on the FIRST call: no retry when
    # it was served by the fallback provider, reported no usage, or read less than `retry_min_cached_share` of its
    # input from cache (a retry would then re-pay the whole session, blind); and every retry starts only while the
    # agent's own budget (`timeout_ms`) still holds one `call_timeout_s`. A refused or exhausted retry ends the
    # delivery `failed` with an ops alert; the next trigger folds afresh.
    max_parse_retries: int = 2
    # A cache hit re-pays about a tenth of the session's input (the cache read) plus the fold's tail; below this share
    # the retry would pay most of the session again at full price, so the fold fails instead.
    retry_min_cached_share: float = 0.80
    # The fold's own output ceiling, never Smart's: the answer is the whole fold object (every regenerated section of
    # state.md rewritten, item and record edits, log lines) as JSON text inside the full_response string, so its
    # quotes and line breaks are escaped twice; on Claude the adaptive thinking spends from the same budget. Not part
    # of the cached prefix: changing it never costs the cache.
    max_tokens: int = 32_000


# CoachingPlanCheckerAgent (COACHING_PLATFORM_RFC §5.3.6): one call over a code-chosen input, run by the
# coaching_plan_check worker task (never on the chat path): the first delivery on `BACKGROUND_EXECUTION`, a redelivery on
# the project's own execution setting.
@dataclass
class CoachingPlanCheckerConfig:
    # One model call: a plan and what it is checked against, read once, at the thinking effort of its setting.
    # Long like a project turn's own call, since the check may think at the same level.
    call_timeout_s: int = 1_200
    # The whole agent run (the prompt read, the call and its retries): one call at its full length, and re-asks in the
    # time left; under the task's 30-minute deadline, which leaves 480 s for its reads and commits.
    timeout_ms: int = 1_320_000
    # Retries of an answer that is no list of findings: the request again with the answer and what is wrong with it.
    max_parse_retries: int = 2
    # The output ceiling, Smart's own: the check thinks at its setting's level, and the thinking spends from the same
    # budget, so a lower one would cut a long reasoning run on every paid delivery. All of it fits one call on a
    # model that writes about 53 tokens/s or faster; on a slower one `call_timeout_s` ends the call first.
    max_tokens: int = 64_000


# CoachingTalkReaderAgent: one call over a finished sitting's talk and a list of the programme's bricks, run by the
# coaching_talk_read worker task (never on the chat path), on the project's own execution setting. The bounds are the
# plan checker's, for the same kind of call.
@dataclass
class CoachingTalkReaderConfig:
    # One model call, at the project's thinking effort.
    call_timeout_s: int = 1_200
    # The whole agent run: one call at its full length, and re-asks in the time left.
    timeout_ms: int = 1_320_000
    # Retries of an answer that is not the shape: the request again with the answer and what is wrong with it.
    max_parse_retries: int = 2
    # The output ceiling, Smart's own: the thinking spends from the same budget.
    max_tokens: int = 64_000


# CoachingCallReaderAgent: one call over the whole text of a call with the voice partner, run by the coaching_call_read worker
# task (never on the chat path): the first try on `BACKGROUND_EXECUTION`, a later one on the project's own execution setting.
# The first try is bounded far below the talk reader: the review of the call waits for it, and the learner for the review.
# A later try has nobody waiting, so its bounds are the talk reader's.
@dataclass
class CoachingCallReaderConfig:
    # One model call of the first try, and the whole agent run of it: the re-asks get only the time left.
    first_call_timeout_s: int = 300
    first_timeout_ms: int = 300_000
    call_timeout_s: int = 1_200
    timeout_ms: int = 1_320_000
    # Retries of an answer that is not the shape: the request again with the answer and what is wrong with it.
    max_parse_retries: int = 2
    # The output ceiling, Smart's own: the thinking spends from the same budget.
    max_tokens: int = 64_000


# ProjectKeepaliveAgent (decisions/project_cache_keepalive.md): one request that reads a project's cached prefix and
# generates nothing (`LLMRequest.prefill_only`), run by the project_keepalive worker task (never on the chat path).
@dataclass
class ProjectKeepaliveAgentConfig:
    # A read of the cached prefix with no output: seconds. Under the task's own deadline (KEEPALIVE_DEADLINE_S).
    call_timeout_s: int = 120
    timeout_ms: int = 150_000
    # The output ceiling for an adapter that ignores `prefill_only` (Claude sends 0, OpenAI its minimum, 16). Not part
    # of the cached prefix.
    max_tokens: int = 16


@dataclass
class DriveTranscriberAgentConfig:
    """Batch transcription of one audio window (USER_DRIVE_INDEXING_RFC §27.5). Not a `_call_llm` agent: no timeout or
    parse retry here (a batch is hours; the stage resubmits). `max_tokens` is the provider's output ceiling; each
    window's own cap is min(this, ceil(1000 x seconds / 60)) (T-R19). T0 measured about 400-450 output tokens per
    audio minute, and the thought tokens count toward the cap."""
    max_tokens: int = 65_536
    thinking: str = "low"


@dataclass
class DrivePassageAgentConfig:
    call_timeout_s: int = PASSAGES_TIMEOUT_S
    max_tokens: int = PASSAGES_OUTPUT_TOKENS
    max_parse_retries: int = 1
    thinking: str = "low"


# ---------------------------------------------------------------------------
# Module-level instances — agents import and reference these at class-definition time
# ---------------------------------------------------------------------------

BASE = BaseAgentConfig()
ROUTER = RouterAgentConfig()
QUICK = QuickAgentConfig()
SMART = SmartAgentConfig()
MEMORY_SEARCH = MemorySearchAgentConfig()
FACT_QUERY_SLOTS = FactQuerySlotsAgentConfig()
PLAYBOOK_SELECTOR = PlaybookSelectorAgentConfig()
WEB_SEARCH = WebSearchAgentConfig()
CONSOLIDATION = ConsolidationAgentConfig()
VOICE_SUMMARIZER = VoiceSummarizerAgentConfig()
EMAIL_SEARCH = EmailSearchAgentConfig()
EMAIL_CLASSIFICATION = EmailClassificationAgentConfig()
DEEP_RESEARCH = DeepResearchAgentConfig()
CLAUDE_DEEP_RESEARCH_RUNNER = ClaudeDeepResearchRunnerConfig()
MAPS_SEARCH = MapsSearchAgentConfig()
COMPUTE = ComputeAgentConfig()
WEB_SEARCH_LIGHT = WebSearchLightAgentConfig()
DRIVE_READER = DriveReaderAgentConfig()
INBOX_SECRETARY = InboxSecretaryAgentConfig()
DRIVE_TRIAGE = DriveTriageAgentConfig()
DRIVE_PROFILER = DriveProfilerAgentConfig()
DRIVE_PASSAGES = DrivePassageAgentConfig()
FACT_PROFILER = FactProfilerAgentConfig()
EMAIL_CARD = EmailCardAgentConfig()
PROJECT_FOLD = ProjectFoldAgentConfig()
COACHING_PLAN_CHECKER = CoachingPlanCheckerConfig()
COACHING_TALK_READER = CoachingTalkReaderConfig()
COACHING_CALL_READER = CoachingCallReaderConfig()
PROJECT_KEEPALIVE = ProjectKeepaliveAgentConfig()
DRIVE_TRANSCRIBER = DriveTranscriberAgentConfig()


# ---------------------------------------------------------------------------
# NotesAgent (src/agents/notes_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class NotesAgentConfig:
    max_tokens: int = 4096        # Reasoning models eat budget before output; CRUD tool args
                                  # (text + instruction + due + recurrence) need headroom or
                                  # OpenAI truncates JSON mid-string → JSONDecodeError → args={}
    max_turns: int = 5            # delegation → CRUD → a retry after a tool error → the closing text, one spare
    timeout_ms: int = 30_000      # Multi-turn with chain delegation
    # The loop stops this many seconds before the hard timeout (or the caller's run deadline) and answers from the
    # record of writes, so a run with a stored write always returns its receipt.
    deadline_margin_s: float = 1.0


NOTES = NotesAgentConfig()


# ---------------------------------------------------------------------------
# TasksAgent (src/agents/tasks_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class TasksAgentConfig:
    max_tokens: int = 4096        # Reasoning models eat budget before output; tool args + final text need headroom
    timeout_ms: int = 30_000      # The run's budget: tool turns stop 8 s before it, then one answer turn (tasks_agent.py)
    # thinking="low" on every request, the tool turns and the final answer alike. Claude Haiku 5.5 reasons adaptively
    # at its default effort when no level is sent, which costs seconds on a CRUD turn that needs little reasoning.
    # "low" maps to output_config.effort=low on Claude and ThinkingLevel.LOW on Gemini (the same lever as
    # MapsSearchAgentConfig.thinking).
    thinking: str = "low"


TASKS = TasksAgentConfig()


# ---------------------------------------------------------------------------
# DriveAgent (src/agents/drive_agent.py) — the drive specialist (DRIVE_SPECIALIST_RFC §5.1, §5.6)
# ---------------------------------------------------------------------------

@dataclass
class DriveAgentConfig:
    max_tokens: int = 4096            # tool calls and a short report; thinking counts toward it on Claude
    max_turns: int = 6                # one commission: read, read, write, answer (§2.3.7)
    # The hard timeout around execute() is a backstop only: the soft deadline ends every run first and returns the
    # answer from the collector (§5.6).
    timeout_ms: int = 180_000
    soft_deadline_s: float = 150.0
    turn_clock_margin_s: float = 15.0   # under the caller's turn clock: now + clock.call_timeout() − this
    run_deadline_margin_s: float = 20.0  # under the caller's own timeout (CURRENT_RUN_DEADLINE) − this
    call_timeout_s: int = 120         # one LLM call at most; clamped to the time left (§5.6)
    # claude-sonnet-5-5 adaptive thinking, effort medium (owner decision 2026-10-22). A user's agent_thinking wins.
    thinking_effort: str = "medium"


DRIVE = DriveAgentConfig()


# ---------------------------------------------------------------------------
# ExternalTaskAgent (src/agents/external_task_agent.py) — the task specialist (EXTERNAL_TASK_QUEUE_RFC §5.3)
# ---------------------------------------------------------------------------

@dataclass
class ExternalTaskAgentConfig:
    max_tokens: int = 4096            # tool calls and a short note
    max_turns: int = 6                # find, read up to three, act, note
    # The hard timeout around execute() is a backstop only: the soft deadline ends every run first and the answer is
    # built from what ran, so a create's receipt is never lost to a slow last turn.
    timeout_ms: int = 90_000
    soft_deadline_s: float = 60.0
    # Earlier under the caller's turn clock or its own timeout (CURRENT_RUN_DEADLINE), by this much: the answer must
    # reach the orchestrator before the orchestrator gives up on it.
    caller_margin_s: float = 10.0
    call_timeout_s: int = 45          # one LLM call at most; clamped to the time left
    # A mid model with low effort: the risky part (the brief, word for word) is enforced in code. A user's
    # agent_thinking["external_tasks"] wins.
    thinking_effort: str = "low"


EXTERNAL_TASKS = ExternalTaskAgentConfig()


# ---------------------------------------------------------------------------
# ProjectsAgent (src/agents/projects_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class ProjectsAgentConfig:
    max_tokens: int = 8192            # one proposal carries a Brief of up to 4000 characters and its reasons
    max_turns: int = 6                # read, propose, correct a refused proposal, note
    # The hard timeout around execute() is a backstop only: the soft deadline ends every run first and the answer is
    # built from what ran, so a stored proposal is never lost to a slow last turn.
    timeout_ms: int = 120_000
    soft_deadline_s: float = 90.0
    caller_margin_s: float = 10.0     # earlier under the caller's turn clock or its own timeout, by this much
    call_timeout_s: int = 60          # one LLM call at most; clamped to the time left
    # Choosing a type, modules and a model and writing the Brief is judgement; what must hold is checked in code. A
    # user's agent_thinking["projects"] wins.
    thinking_effort: str = "medium"


PROJECTS = ProjectsAgentConfig()


# ---------------------------------------------------------------------------
# DocPlannerAgent (src/agents/doc_planner_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class DocPlannerAgentConfig:
    max_tokens: int = 54_000      # JSON spec for a full document can be large
    timeout_ms: int = 1_100_000   # Background async task — allow ~18 min for spec generation
    thinking_effort: Optional[str] = "high"
    # Per-LLM-request timeout (seconds), passed as LLMRequest.timeout. Heavy
    # layout-spec generation on reasoning models can run several minutes, exceeding the
    # OpenAI client's 300s default; set below timeout_ms so the request completes before
    # the Cloud Task deadline rather than being clamped/retried. Raised 540s→900s 2026-10-07
    # alongside HtmlPageGenerator/PdfGenerator — same owner-accepted ASYNC ceiling, see
    # decisions/html_page_fallback_context_wiring.md.
    request_timeout_s: int = 900


DOC_PLANNER = DocPlannerAgentConfig()


# ---------------------------------------------------------------------------
# DocGeneratorAgent (src/agents/doc_generator_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class DocGeneratorAgentConfig:
    max_tokens: int = 64_000      # Full Node.js script can be large
    # Background async task — allow ~18 min total across the MAX_TURNS=5 tool-calling loop.
    # Raised 600s→1100s 2026-10-07 alongside the other ASYNC generators (see
    # decisions/html_page_fallback_context_wiring.md). No per-call request_timeout_s here:
    # unlike HtmlPageGenerator/PdfGenerator/DocPlanner this agent is a multi-turn loop, not a
    # single LLM call, so a flat per-call budget doesn't transfer — each turn still falls back
    # to the provider SDK's own default (e.g. Claude ~120s), bounded in aggregate by timeout_ms.
    timeout_ms: int = 1_100_000
    node_timeout_s: int = 60      # Subprocess timeout
    thinking_effort: Optional[str] = None


DOC_GENERATOR = DocGeneratorAgentConfig()


# ---------------------------------------------------------------------------
# PdfGeneratorAgent (src/agents/pdf_generator_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class PdfGeneratorAgentConfig:
    max_tokens: int = 64_000      # Full HTML+CSS document can be large
    timeout_ms: int = 1_100_000   # Background async task — allow ~18 min for generation
    node_timeout_s: int = 60  # Subprocess timeout
    thinking_effort: Optional[str] = None
    # Per-LLM-request timeout (seconds), passed as LLMRequest.timeout. Previously unset (SDK
    # default only — e.g. OpenAI's 300s client ceiling), which on a slow turn risks the SDK's
    # own internal retries silently paying for multiple generations before timeout_ms kills the
    # agent anyway (the same waste HtmlPageGenerator's ceiling exists to avoid). Added 2026-10-07
    # alongside the other single-call ASYNC generators, see
    # decisions/html_page_fallback_context_wiring.md.
    request_timeout_s: int = 900


PDF_GENERATOR = PdfGeneratorAgentConfig()


# ---------------------------------------------------------------------------
# HtmlPageGeneratorAgent (src/agents/html_page_generator_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class HtmlPageGeneratorAgentConfig:
    max_tokens: int = 64_000      # Full HTML+CSS+JS document can be large
    timeout_ms: int = 1_100_000   # Background async task — allow ~18 min for generation
    thinking_effort: Optional[str] = "medium"
    # Per-LLM-request timeout (seconds), passed as LLMRequest.timeout. Bounds TOTAL
    # wall time including any SDK retries (adapters wrap the call in asyncio.wait_for),
    # which is the point: without it a call that overruns the provider's client ceiling
    # is retried twice more, and three generations are paid for and thrown away before
    # timeout_ms kills the agent anyway. Originally 420s (measured 2026-08-15: grok-4.6
    # took 229s, gemini-pro-latest 120s). Raised to 900s on 2026-10-07 after grok-4.7
    # (default since 2026-10-03) overran 420s on a live request and killed the whole
    # generation with no fallback (see decisions/html_page_fallback_context_wiring.md —
    # the Gemini fallback was also dead at the time, fixed in the same incident). 900s
    # is an owner-accepted ceiling for an ASYNC intent nobody blocks on; timeout_ms keeps
    # ~200s of headroom above it for Unsplash resolution + GCS upload.
    request_timeout_s: int = 900


HTML_PAGE_GENERATOR = HtmlPageGeneratorAgentConfig()


# ---------------------------------------------------------------------------
# DomainResearcherAgent (src/agents/domain_researcher_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class DomainResearcherAgentConfig:
    max_tokens: int = 32_000      # Complex analytical output — domain decomposition + scoring
    timeout_ms: int = 120_000     # Reasoning models take longer (high effort)
    context_window: int = 30      # Bound channel history messages to fetch
    thinking_effort: Optional[str] = "high"  # Deep analytical reasoning
    max_delegation_turns: int = 5  # Multi-turn tool calling loop


DOMAIN_RESEARCHER = DomainResearcherAgentConfig()


# ---------------------------------------------------------------------------
# ImageGenerationAgent (src/agents/image_generation_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class ImageGenerationAgentConfig:
    max_tokens: int = 2_000       # Output is a single prompt string, not a document
    # Hard wall-clock budget around the entire execute() call (prompt-builder read +
    # LLM prompt-crafting call + image render + encoding). Deliberately BELOW
    # AgentDescriptor.dispatch_deadline_s=520 (agent_manifest.py IMAGE_GENERATION) —
    # a 120s gap, same "agent timeout + 2 min overhead" slack every sibling async
    # agent keeps (see HTML_PAGE_GENERATOR etc.). This lets the agent's own timeout
    # fire and go through the normal failure-notification path (AgentWorkerHandler
    # -> _notify_docx_failure) BEFORE Cloud Tasks kills the task externally —
    # an external kill triggers a Cloud Tasks retry, re-running (and re-billing)
    # the xAI call. Do NOT set this equal to dispatch_deadline_s.
    # 400_000 = request_timeout_s (60s, prompt-crafting) + GrokImageAdapter's SDK
    # timeout (300s, image render, raised 2026-08-21 after a real generate() call
    # exceeded the previous 120s) + ~40s margin for encoding/GCS upload/network
    # jitter. Still not a fully measured ceiling (RFC §10 open question #3), but
    # sized from one real production timeout instead of a guess.
    timeout_ms: int = 400_000
    thinking_effort: Optional[str] = None
    # Per-LLM-request timeout (seconds) for the prompt-crafting call, passed as
    # LLMRequest.timeout. Conservative starting value — no latency data yet for
    # grok-imagine-image-2.0 (RFC §10 open question #3). Do NOT copy
    # HTML_PAGE_GENERATOR's 420s — that's sized for long text/HTML generation,
    # not a short prompt-translation call. Revisit after first live measurements.
    request_timeout_s: int = 60


IMAGE_GENERATION = ImageGenerationAgentConfig()


# ---------------------------------------------------------------------------
# VideoGenerationAgent (src/agents/video_generation_agent.py)
# ---------------------------------------------------------------------------

@dataclass
class VideoGenerationAgentConfig:
    # Output is {video_prompt, aspect_ratio} JSON, but a detailed second-by-second brief
    # yields a long video_prompt. 500 truncated one mid-string on 2026-10-10 (grok-4.7,
    # ~2.4k chars visible) — the request failed as "invalid JSON". Sized for long briefs.
    max_tokens: int = 16_000
    # Hard wall-clock budget around the entire execute() call (prompt-builder read +
    # LLM crafting call + xAI submit-only POST). Unlike ImageGenerationAgentConfig,
    # this does NOT need to cover a full render — VideoGenerationAgent is
    # ExecutionMode.SYNC and returns an ACK once submitted; the multi-minute wait lives
    # entirely in WorkerHandler's polling loop, outside this budget. Sized as
    # request_timeout_s (crafting call) + GrokVideoAdapter's submit timeout (60s) +
    # margin.
    timeout_ms: int = 900_000
    # Per-LLM-request timeout (seconds) for the crafting call. The PERFORMANCE-tier
    # crafting model reasons before answering; on a ~1.5k-token brief (2026-10-10,
    # grok-4.7) it took over 60s and the request failed with LLMTimeoutError.
    request_timeout_s: int = 600


VIDEO_GENERATION = VideoGenerationAgentConfig()
