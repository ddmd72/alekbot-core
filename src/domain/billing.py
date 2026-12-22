from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field as dataclass_field
from enum import Enum
from typing import Dict, Iterator, List, TYPE_CHECKING, Optional, Tuple
from .language import LanguageCode
from .audio_transcript import AudioTranscript
from datetime import date, datetime, timezone
from uuid import uuid4
from pydantic import BaseModel, Field

# Avoid circular import: user.py imports billing.py
if TYPE_CHECKING:
    from .user import UserBotConfig


_OWNER_ROLE = "owner"  # the stored value of ports.iam_port.Role.OWNER (the domain cannot import ports)


class AccountTier(str, Enum):
    FREE = "free"
    FAMILY = "family"
    PRO = "pro"
    ENTERPRISE = "enterprise"
    ADMIN = "admin"


class AccountUsageStats(BaseModel):
    """Account-level usage tracking for billing and quota enforcement."""
    total_requests: int = 0
    total_tokens: int = 0
    total_cost: float = 0.0

    daily_tokens: int = 0
    daily_cost: float = 0.0
    daily_reset_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    prev_daily_tokens: int = 0
    prev_daily_cost: float = 0.0
    # Calendar day (UTC, "YYYY-MM-DD") the prev_daily_* snapshot belongs to.
    # None for accounts that never rotated. Without it a clock-driven report
    # cannot tell "yesterday" from "the last day that had activity".
    prev_daily_date: Optional[str] = None

    monthly_tokens: int = 0
    monthly_cost: float = 0.0
    monthly_reset_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    # The month that ended at the last monthly rotation ("YYYY-MM", UTC), kept so a clock-driven report that runs after
    # the month turned but before a rotation still has the ended month's totals. None until the first rotation.
    prev_monthly_tokens: int = 0
    prev_monthly_cost: float = 0.0
    prev_monthly_month: Optional[str] = None

    def usage_for_month(self, target: date) -> Tuple[int, float]:
        """Tokens/cost of the UTC calendar month of `target`, or (0, 0.0) if it had no activity.

        The monthly counters rotate lazily, on the first request of a new month, so the summary that runs at the start
        of a month must resolve them against an explicit month, like `usage_for_date` does for days: the snapshot of
        the month that ended at the last rotation, else the live counter when it still sits on that month."""
        month = target.strftime("%Y-%m")
        if self.prev_monthly_month == month:
            return self.prev_monthly_tokens, self.prev_monthly_cost
        if self.monthly_reset_at and self.monthly_reset_at.strftime("%Y-%m") == month:
            return self.monthly_tokens, self.monthly_cost
        return 0, 0.0

    def usage_for_date(self, target: date) -> Tuple[int, float]:
        """Tokens/cost for a specific UTC calendar day, or (0, 0.0) if it was idle.

        The daily counters are rotated lazily — only on the first request of a new
        day — so a report that runs on the wall clock (the daily summary) must resolve
        them against an explicit date instead of trusting the raw snapshot:

          - prev_daily belongs to `prev_daily_date` (the day that ended at the last
            rotation). If that equals the target, it IS the target's total.
          - otherwise, if the live counter (`daily_reset_at`) still sits on the target,
            the target was the last active day and no rotation has happened since —
            its total lives in daily_*.
          - otherwise the target had no activity → (0, 0.0).

        This is correct even when the target day was idle but an earlier day was active
        (the bug: that earlier day's value used to be reported as the target's).
        """
        target_str = target.isoformat()
        if self.prev_daily_date == target_str:
            return self.prev_daily_tokens, self.prev_daily_cost
        if self.daily_reset_at and self.daily_reset_at.date() == target:
            return self.daily_tokens, self.daily_cost
        return 0, 0.0


# Daily spend that trips the budget alert. Advisory, NOT a gate: crossing it posts to
# the ops channel and execution continues (the hard monthly cap was dropped 2026-07-26).
# Sized against measured usage — a normal day is ~$3.75, so $5 flags an anomaly, not a
# busy morning. The built-in of the `daily_cost_limit` setting (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S5): the SYSTEM level
# may replace it, an account may set its own (`BillingAccount.daily_cost_limit`).
DEFAULT_DAILY_COST_LIMIT = 5.0


class UsageIncrement(BaseModel):
    """Outcome of one usage increment — enough to detect a budget-limit crossing.

    Returned by the increment so the caller can alert without a second read: the
    lock-free path reads it from the server's post-increment value, the rotation transaction from the
    document it already held.
    """
    daily_cost_before: float
    daily_cost_after: float
    daily_cost_limit: float

    @property
    def crossed_daily_limit(self) -> bool:
        """True only on the increment that took the day from under the limit to over it.

        Crossing, not "is over": this fires exactly once per day, so the alert cannot
        spam every subsequent request. It also means a counter that is already inflated
        above the limit stays quiet until the next daily rotation resets it.
        """
        return self.daily_cost_before < self.daily_cost_limit <= self.daily_cost_after


class BillingAccount(BaseModel):
    """
    Billing account entity (tenant in multi-tenant architecture).
    Can contain multiple users with IAM-based role assignments.
    """
    account_id: str = Field(default_factory=lambda: f"account-{uuid4()}")
    tier: AccountTier = AccountTier.FREE
    usage: AccountUsageStats = Field(default_factory=AccountUsageStats)

    daily_token_limit: int = 100_000
    monthly_cost_limit: float = 50.0
    # The account's own budget alert threshold (a registry setting stored on the account entity, SYSTEM + ACCOUNT):
    # None = not set (the account inherits the SYSTEM level, else DEFAULT_DAILY_COST_LIMIT). The usage increment reads
    # it in its own transaction and takes the resolved SYSTEM value for an account without one.
    daily_cost_limit: Optional[float] = None

    # ========================================================================
    # OAuth Multi-Tenant Session 1: IAM Policy & Configuration Inheritance
    # RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
    # Purpose: Role-based access control and shared account configuration
    # ========================================================================
    iam_policy: Dict[str, str] = Field(default_factory=dict)  # user_id → role (owner, member, viewer)

    # ========================================================================
    # OAuth Multi-Tenant Session 2: Account defaults (shared config)
    # RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
    # Circular import resolved via TYPE_CHECKING + Optional
    # ========================================================================
    account_defaults: Optional["UserBotConfig"] = None
    # Note: None means "use default UserBotConfig()" - populated during registration
    # Services should check: config = account.account_defaults or UserBotConfig()
    # Critical for family accounts (99% users don't override, use account defaults)

    # ========================================================================
    # REMOVED OAuth Multi-Tenant Session 1: Replaced by IAM policy
    # RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
    # Reason: Single source of truth via iam_policy, denormalization removed
    # ========================================================================
    # owner_user_id: str = ""  # → Use iam_policy lookup (checked rarely, query OK)
    # member_user_ids: List[str] = []  # → Query UserProfile WHERE account_id = X

    # Account-level default language (RFC: MULTILINGUAL_SUPPORT_RFC.md §5.2)
    # None = use system config default. Set directly in Firestore per account when needed.
    default_language: Optional[LanguageCode] = None

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_active: bool = True

    def owner_user_ids(self) -> List[str]:
        """The users whose IAM role is `owner` (the value of `Role.OWNER`), sorted; empty when there is none."""
        return sorted(user_id for user_id, role in self.iam_policy.items() if role == _OWNER_ROLE)


# ---------------------------------------------------------------------------
# Cost calculation (pure function, no I/O)
# ---------------------------------------------------------------------------

# cache_read: multiplier for cached input tokens vs full input price.
# Claude: 0.1 (90% discount), OpenAI: 0.1 (90% discount), Gemini: 0.25 (75% discount).
# cache_write: multiplier for cache creation tokens. Claude: 1.25 (25% surcharge), others: 0.
# Models that embed or rank rather than generate. They are billed on the same ledger as the LLMs but are not "the model
# that ran the turn": labels built from the ledger's legs (the drive agent's log line and turn-limit alert) leave them out.
EMBEDDING_MODELS = frozenset({"gemini-embedding-2", "gemini-decision-1"})

_PRICING_PER_MILLION_TOKENS: Dict[str, Dict[str, float]] = {
    # --- Gemini ("latest" aliases resolve to current stable generation) ---
    # These two price a MOVING alias, so they go stale whenever Google promotes a new
    # generation behind it — silently UNDER-reporting spend. Corrected 2026-07-29 after
    # `make check-pricing` resolved the aliases live and both catalogs agreed:
    #   gemini-flash-lite-latest → gemini-3.5-flash-lite  ($0.10/$0.40 → $0.30/$2.50)
    #   gemini-flash-latest      → gemini-3.6-flash       ($1.50/$9.00 → $1.50/$7.50)
    # Re-run the audit after any Gemini generation bump; it compares the RESOLVED id.
    # gemini-flash-latest → gemini-3.8-flash since 2026-09: $0.75/$3.75 is PROMOTIONAL until
    # 2026-12-31, then $1.50/$7.50. We deliberately hold the post-promo price so spend is never
    # under-reported (reads 2x high until 2027) — price_consensus.HOLD_FINAL_PRICE.
    # cache_read 0.10: the current Gemini generation bills cached input at 10% of input
    # (3.8-flash $0.075, 3.5-flash-lite $0.03, 3.1-pro $0.20 — verified 2026-10-03 on
    # ai.google.dev pricing + LiteLLM). It was 0.25 for earlier generations.
    "gemini-flash-lite-latest":          {"input": 0.30,  "output": 2.50,  "cache_read": 0.10},
    "gemini-flash-latest":               {"input": 1.50,  "output": 7.50,  "cache_read": 0.10},
    # Explicit generation, priced the same as the alias that currently resolves to it.
    # Needed because `calculate_cost` returns 0.0 for an unknown model — SILENTLY. Pinning
    # a tier to an explicit id without adding it here makes that traffic free on the books,
    # the same defect class as the retired grok-4-1-fast-* ids (grok_revival_2026_08.md).
    "gemini-3.5-flash-lite":             {"input": 0.30,  "output": 2.50,  "cache_read": 0.10},
    # BALANCED pin since 2026-10-03; same hold-final-price policy as the alias that resolves to it.
    "gemini-3.8-flash":                  {"input": 1.50,  "output": 7.50,  "cache_read": 0.10},
    "gemini-pro-latest":                 {"input": 2.00,  "output": 12.00, "cache_read": 0.10},
    "gemini-3-flash-preview":            {"input": 0.50,  "output": 3.00,  "cache_read": 0.10},
    # cache_read 0.10 on both (was 0.25, the pre-3.x rate): ai.google.dev pricing lists 3.1 Pro
    # cached input at $0.20 on $2.00 and bills Deep Research at standard Gemini list rates;
    # LiteLLM agrees (0.10) for both ids. Verified 2026-12-02.
    "deep-research-pro-preview-12-2025": {"input": 1.25,  "output": 10.00, "cache_read": 0.10},
    "models/gemini-3-pro-preview":       {"input": 2.00,  "output": 12.00, "cache_read": 0.10},
    # --- Claude (Opus 4.8 for ULTRA tier from 2026-05-30; same pricing as 4.7) ---
    "claude-haiku-4-5-20251001":         {"input": 1.00,  "output": 5.00,  "cache_read": 0.10, "cache_write": 1.25},
    # Haiku 5.5 (ECO/BALANCED on Claude since 2026-10-08). Base rates for prompts <= 100K tokens;
    # above that Anthropic bills 5x ($0.50 in / $2.50 out). cache_read / cache_write are MULTIPLIERS
    # of the input price (10% read, 125% 5m write), like every other row — not dollars.
    # The long-prompt tier is not modelled (same stance as gpt-6.1-sol) — ECO traffic is far below it.
    "claude-haiku-5-5":                  {"input": 0.10,  "output": 0.50,  "cache_read": 0.10, "cache_write": 1.25},
    "claude-sonnet-4-6":                 {"input": 3.00,  "output": 15.00, "cache_read": 0.10, "cache_write": 1.25},
    # Sonnet 5 (PERFORMANCE tier default from 2026-07): $2/$10. What was introductory pricing
    # became PERMANENT on 2026-08-12 — Anthropic cancelled the $3/$15 reversion that was set for
    # 2026-09-01. Verified against the live model overview, which now lists $2/$10 with no
    # introductory footnote and no end date.
    # This retires the deliberate hold-the-standard-price policy: from 2026-07 until this change
    # we encoded $3/$15 so cost was never under-reported, which made Sonnet spend read 1.5x high
    # (July: $16.19 actual vs $24.28 reported). With no reversion left to guard against, holding
    # the higher price would over-report permanently. Historical Sonnet 5 cost before 2026-08-12
    # is therefore inflated ~1.5x; BigQuery `prompt_content` tokens repriced at $2/$10 give the
    # real figure. See decisions/claude_sonnet_5_intro_pricing_made_permanent.md.
    "claude-sonnet-5":                   {"input": 2.00,  "output": 10.00, "cache_read": 0.10, "cache_write": 1.25},
    "claude-opus-4-6":                   {"input": 5.00,  "output": 25.00, "cache_read": 0.10, "cache_write": 1.25},
    "claude-opus-4-8":                   {"input": 5.00,  "output": 25.00, "cache_read": 0.10, "cache_write": 1.25},
    # Sonnet 5.5 (2026-09-28): input/output same as Sonnet 5, but cache reads are 5% of input
    # ($0.10/M, half the Sonnet 5 rate) per Anthropic's "What's new in Claude Sonnet 5.5" pricing
    # section; corrected 2026-10-20 (was 0.10). Recorded Sonnet 5.5 cost before that date
    # over-reports cache reads 2x. Opus 5.5 (2026-09-22): $4/$20 with cache reads also at 5% of
    # input ($0.20), not the usual 10%. Verified 2026-10-03 on the live model overview.
    "claude-sonnet-5-5":                 {"input": 2.00,  "output": 10.00, "cache_read": 0.05, "cache_write": 1.25},
    # Sonnet 5.6 / Opus 5.6 (BALANCED / PERFORMANCE since 2026-12-22): the 5.5 prices, cache reads at 5% of input.
    # Verified 2026-12-22 on the live model overview (platform.claude.com/docs/en/models/overview).
    "claude-sonnet-5-6":                 {"input": 2.00,  "output": 10.00, "cache_read": 0.05, "cache_write": 1.25},
    # Fable 5.1 (ULTRA since 2026-10-03): $10/$50, cache reads at 2.5% of input ($0.25).
    "claude-fable-5-1":                  {"input": 10.00, "output": 50.00, "cache_read": 0.025, "cache_write": 1.25},
    # Fable 5.2 (ULTRA since 2026-11-13, Smart only): $8/$40, cache reads 0.025x input ($0.20),
    # 5-minute cache write 1.25x input (same interpretation as the 5.1 row above).
    "claude-fable-5-2":                  {"input": 8.00,  "output": 40.00, "cache_read": 0.025, "cache_write": 1.25},
    "claude-opus-5-5":                   {"input": 4.00,  "output": 20.00, "cache_read": 0.05, "cache_write": 1.25},
    "claude-opus-5-6":                   {"input": 4.00,  "output": 20.00, "cache_read": 0.05, "cache_write": 1.25},
    # --- OpenAI GPT-5.6 family (Luna/Terra/Sol, GA 2026-07-09) — active tier defaults ---
    # cache_write 1.25: GPT-5.6 bills cache writes at 1.25x uncached input (new vs 5.4/5.5 = free).
    # The written tokens are a subset of OpenAI's input_tokens; OpenAIAdapter carves them out of
    # prompt_tokens so the legs stay disjoint (decisions/billing_cache_write_and_voice_seconds.md).
    # PRICE CUT 2026-07-30, read off the provider pricing page (developers.openai.com/api/docs/pricing):
    #   luna  $1.00/$6.00  → $0.20/$1.20 (-80%)
    #   terra $2.50/$15.00 → $2.00/$12.00 (-20%)
    #   sol   unchanged
    # Cached input on that page is $0.02/$0.20/$0.50 = 0.1x input, so cache_read stays 0.10.
    # The catalogs behind `make check-pricing` still quoted the pre-cut numbers on 2026-07-31 —
    # price_consensus.PRICE_SCHEDULE carries the dated change so the audit does not push these back.
    # Cost recorded for 2026-07-30..31 is over-reported for luna/terra (BALANCED/PERFORMANCE tiers).
    "gpt-5.6-luna":                      {"input": 0.20,  "output": 1.20,  "cache_read": 0.10, "cache_write": 1.25},
    "gpt-5.6-terra":                     {"input": 2.00,  "output": 12.00, "cache_read": 0.10, "cache_write": 1.25},
    # Sol is on a $4/$20 promo through 2026-11-21; we hold the standard $5/$30 (HOLD_FINAL_PRICE).
    # GPT-5.6 also has a long-context tariff (2x input) that this single-price table does not model.
    "gpt-5.6-sol":                       {"input": 5.00,  "output": 30.00, "cache_read": 0.10, "cache_write": 1.25},
    # --- OpenAI GPT-6 family (Sept 2026) — verified 2026-10-03 on developers.openai.com pricing
    # + LiteLLM. gpt-6.1-sol reads cache at 5% ($0.10 on $2). Long-context tier (2x input) not modelled.
    "gpt-6-luna":                        {"input": 0.10,  "output": 0.50,  "cache_read": 0.10, "cache_write": 1.25},
    "gpt-6-sol":                         {"input": 2.00,  "output": 10.00, "cache_read": 0.10, "cache_write": 1.25},
    "gpt-6.1-sol":                       {"input": 2.00,  "output": 10.00, "cache_read": 0.05, "cache_write": 1.25},
    # gpt-6.2-sol: the 6.1 Sol's tariff (developers.openai.com/api/docs/pricing, read 2026-12-08): $2/$10, cached input
    # $0.10 (0.05x), 30-minute write $2.50 (1.25x). Long-context tier (>272K input, 2x input) not modelled.
    "gpt-6.2-sol":                       {"input": 2.00,  "output": 10.00, "cache_read": 0.05, "cache_write": 1.25},
    "gpt-6.1-terra":                     {"input": 1.00,  "output": 5.00,  "cache_read": 0.05, "cache_write": 1.25},
    "gpt-6-astra":                       {"input": 10.00, "output": 50.00, "cache_read": 0.10, "cache_write": 1.25},
    # --- OpenAI (gpt-5.4 family, Mar 2026; gpt-5.5-pro retained for rollback/history) ---
    "gpt-5.4-nano":                      {"input": 0.20,  "output": 1.25,  "cache_read": 0.10},
    "gpt-5.4-mini":                      {"input": 0.75,  "output": 4.50,  "cache_read": 0.10},
    "gpt-5.4":                           {"input": 2.50,  "output": 15.00, "cache_read": 0.10},
    "gpt-5.5-pro":                       {"input": 30.00, "output": 180.00, "cache_read": 0.10},
    # legacy model IDs (gpt-5 family, Aug–Dec 2025)
    "gpt-5.2":                           {"input": 1.75,  "output": 14.00, "cache_read": 0.10},
    "gpt-5-nano":                        {"input": 0.05,  "output": 0.40,  "cache_read": 0.10},
    "gpt-5-mini":                        {"input": 0.25,  "output": 2.00,  "cache_read": 0.10},
    "gpt-5":                             {"input": 1.25,  "output": 10.00, "cache_read": 0.10},
    # --- Grok (xAI) ---
    # Rates verified against the live rate card 2026-08-14. xAI caches automatically;
    # cache_read is the cached-input price as a multiplier of input, per this table's
    # convention: 4.6 = 0.50/2.00, 4.5 = 0.30/2.00, 4.3 = 0.20/1.25.
    # NOT modelled: xAI doubles BOTH input and output once a prompt reaches 200k tokens.
    # Long-context Grok requests are therefore under-costed by 2x. Acceptable while
    # Grok is not a default provider; revisit if it starts carrying real traffic.
    "grok-4.7":                          {"input": 2.00,  "output": 6.00,  "cache_read": 0.25},
    "grok-4.6":                          {"input": 2.00,  "output": 6.00,  "cache_read": 0.25},
    "grok-4.5":                          {"input": 2.00,  "output": 6.00,  "cache_read": 0.15},
    "grok-4.3":                          {"input": 1.25,  "output": 2.50,  "cache_read": 0.16},
    # Embeddings: input tokens only. $0.20 / 1M input tokens (provider price list). No output tokens, no cache legs.
    "gemini-embedding-2":                {"input": 0.20,  "output": 0.0},
    # Decisions API: input tokens only, $0.10 / 1M; no output, no cache legs.
    "gemini-decision-1":                 {"input": 0.10,  "output": 0.0},
    # Retired IDs, retained for historical rows only — xAI now silently serves
    # grok-4.3 for these, so anything billed at these rates before 2026-08-14 is
    # under-reported ~5-6x. Do not route new traffic here.
    "grok-4-1-fast-non-reasoning":       {"input": 0.20,  "output": 0.50},
    "grok-4-1-fast-reasoning":           {"input": 0.20,  "output": 0.50},
}


def output_price(model: str) -> Optional[float]:
    """The output price of `model` in USD per million tokens, or None when the table has no row for it (the projects
    specialist's cost table, `project_cost_table.py`)."""
    row = _PRICING_PER_MILLION_TOKENS.get(model)
    return None if row is None else row["output"]


# Anthropic bills a 1-hour cache write at 2x the base input price (5-minute writes: 1.25x, the rows' cache_write).
CACHE_WRITE_1H_MULT = 2.0


def calculate_cost(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cache_read_tokens: int = 0,
    cache_creation_tokens: int = 0,
    cache_creation_1h_tokens: int = 0,
) -> float:
    """Calculate request cost in USD based on token counts.

    cache_read_tokens:     tokens served from cache — multiplier per provider in pricing dict.
    cache_creation_tokens: tokens written to cache — Claude only (1.25× input for 5-minute writes).
    cache_creation_1h_tokens: the part of cache_creation_tokens written with the 1-hour lifetime, billed at
        CACHE_WRITE_1H_MULT x input. A subset of cache_creation_tokens (clamped to it). When the caller knows only
        the total (0 here) every written token is priced at the row's 5-minute multiplier, the pre-split behaviour.
    """
    pricing = _PRICING_PER_MILLION_TOKENS.get(model)
    if not pricing:
        return 0.0
    input_price = pricing["input"]
    cache_read_mult = pricing.get("cache_read", 0)
    cache_write_mult = pricing.get("cache_write", 0)
    long_writes = min(max(cache_creation_1h_tokens, 0), max(cache_creation_tokens, 0))
    short_writes = cache_creation_tokens - long_writes
    # Only Claude reports a 1-hour split, and only Claude rows carry a cache_write multiplier worth doubling.
    long_write_mult = CACHE_WRITE_1H_MULT if cache_write_mult else 0
    cost = (
        (prompt_tokens / 1_000_000) * input_price
        + (completion_tokens / 1_000_000) * pricing["output"]
        + (cache_read_tokens / 1_000_000) * input_price * cache_read_mult
        + (short_writes / 1_000_000) * input_price * cache_write_mult
        + (long_writes / 1_000_000) * input_price * long_write_mult
    )
    return round(cost, 6)


# Gemini Batch API (drive transcripts, USER_DRIVE_INDEXING_RFC §27, Δ105/Δ131/Δ132): every token of a batch job is
# billed at half the interactive rate. The price rows are NOT touched (G7): `gemini-3.8-flash` stays at the held final
# $1.50/$7.50 (price_consensus.HOLD_FINAL_PRICE), so a batch hour books at the held price, not the promotional one.
BATCH_DISCOUNT = 0.5


@dataclass(frozen=True)
class BatchUsage:
    """Tokens one batch request used, priced as the batch bills them: one input rate for every modality (audio is
    not dearer than text), thought tokens in the output leg, the whole at `BATCH_DISCOUNT`. An unknown model prices
    at 0.0, as `calculate_cost` does; callers flag it (`is_priced`).

    At the held $1.50/$7.50 a 30-minute window of 45 000 audio tokens plus ~12 000 output tokens (T0 measured about
    400 per audio minute, thoughts included) books 45 000 x $0.75/M + 12 000 x $3.75/M = ~$0.079, about $0.16 per
    audio hour at that density (G7); a runaway window is bounded by its per-window output cap and the reservation."""
    model: str
    audio_input_tokens: int = 0
    text_input_tokens: int = 0
    output_tokens: int = 0
    thought_tokens: int = 0

    def is_priced(self) -> bool:
        return self.model in _PRICING_PER_MILLION_TOKENS

    def cost(self) -> float:
        interactive = calculate_cost(self.model, self.audio_input_tokens + self.text_input_tokens,
                                     self.output_tokens + self.thought_tokens)
        return round(interactive * BATCH_DISCOUNT, 6)


def batch_transcription_input_usd(tokens: int) -> float:
    """What `tokens` of input cost in a transcription batch job: the held `gemini-3.8-flash` input rate at
    `BATCH_DISCOUNT`. Planning only (a window's fixed text-input allowance, drive transcripts T-R19)."""
    return tokens * _PRICING_PER_MILLION_TOKENS["gemini-3.8-flash"]["input"] / 1e6 * BATCH_DISCOUNT


def batch_transcription_output_usd(tokens: int) -> float:
    """What `tokens` of output (thoughts included) cost in a transcription batch job: the held `gemini-3.8-flash`
    output rate at `BATCH_DISCOUNT`. Planning only (a window's output cap, drive transcripts T-R26)."""
    return tokens * _PRICING_PER_MILLION_TOKENS["gemini-3.8-flash"]["output"] / 1e6 * BATCH_DISCOUNT


# Non-token (flat-rate or per-second REST API) service pricing — companion to
# _PRICING_PER_MILLION_TOKENS. Prices can change under you (see CLAUDE.md
# Economics section) — this is the one place to update them.
#   grok-imagine-image-2.0       — generate()/edit(). NOT flat — tiered by
#                                   (resolution, quality), live-verified against
#                                   the real API 2026-08-24 (two direct calls to
#                                   /v1/images/generations, compared against
#                                   response.usage.cost_in_usd_ticks): (1k,low)=
#                                   $0.04, (2k,low)=$0.06, (1k,medium)=$0.06,
#                                   (2k,medium)=$0.08. `quality` is NOT in xAI's
#                                   published REST schema for either endpoint —
#                                   confirmed live-functional and price-affecting
#                                   anyway; docs lag the real API on this vendor
#                                   (same pattern as the Sora-shape trap in
#                                   VIDEO_GENERATION_RFC.md). Earlier "$0.04 flat"
#                                   belief (shipped in this same PR) was wrong —
#                                   it read the pricing page's single headline
#                                   number as the whole price, not the cheapest
#                                   of four tiers.
#   grok-imagine-image-2.0-edit  — edit(), same per-tier price as generate() for
#                                   the requested (resolution, quality), PLUS a
#                                   flat per-input-image surcharge (confirmed in
#                                   xAI's own pricing catalog: pricePerInputImage
#                                   = 100_000_000 ticks = $0.01). Applied once per
#                                   edit call regardless of 1-3 reference images —
#                                   a known simplification (per-image scaling for
#                                   multi-reference edits is not modeled here).
#   grok-imagine-video-1.5       — per SECOND of output, confirmed directly on
#                                   docs.x.ai (VIDEO_GENERATION_RFC.md §2). Callers
#                                   must pass duration_s; omitting it returns 0.0
#                                   rather than silently pricing one second.
# REQ-ARCH-12 requires provider-model-shaped string literals to live only in
# adapters/config/ or a whitelisted file — this file is whitelisted (pricing
# data). Exported as named constants so callers in agents/ reference the
# constant instead of duplicating the literal (which would violate REQ-ARCH-12
# in the calling file).
IMAGE_GENERATE_MODEL = "grok-imagine-image-2.0"
IMAGE_EDIT_MODEL = "grok-imagine-image-2.0-edit"
VIDEO_GENERATE_MODEL = "grok-imagine-video-1.5"

# (resolution, quality) -> USD per image. Live-verified 2026-08-24 — see comment
# above. xAI's only valid values are resolution "1k"|"2k", quality "low"|"medium".
_IMAGE_TIER_PRICING_USD: Dict[Tuple[str, str], float] = {
    ("1k", "low"): 0.04,
    ("2k", "low"): 0.06,
    ("1k", "medium"): 0.06,
    ("2k", "medium"): 0.08,
}

# Flat per-reference-image surcharge on edit(), confirmed via xAI's pricing
# catalog (pricePerInputImage). Same simplification note as above.
IMAGE_EDIT_INPUT_SURCHARGE_USD = 0.01

_EXTERNAL_COST_PER_UNIT: Dict[str, float] = {
    VIDEO_GENERATE_MODEL: 0.08,
}

_PER_SECOND_SERVICES = {VIDEO_GENERATE_MODEL}
_IMAGE_SERVICES = {IMAGE_GENERATE_MODEL, IMAGE_EDIT_MODEL}


def calculate_external_cost(
    service: str,
    *,
    duration_s: Optional[float] = None,
    resolution: Optional[str] = None,
    quality: Optional[str] = None,
) -> float:
    """Calculate cost in USD for a non-token, flat-rate, tiered, or per-second REST API call.

    Args:
        service: pricing-table key (IMAGE_GENERATE_MODEL, IMAGE_EDIT_MODEL, or
                 VIDEO_GENERATE_MODEL).
        duration_s: seconds of output — required for per-second-priced services
                    (video), ignored for image services.
        resolution: "1k" | "2k" — only meaningful for image services. Defaults to
                    "1k" when omitted, matching ImageGenerationAgent's own default.
        quality: "low" | "medium" — only meaningful for image services. Defaults
                 to "medium" when omitted, matching ImageGenerationAgent's own
                 default.

    Returns:
        Cost in USD, rounded to 6 decimals. 0.0 for an unpriced service, an
        unknown (resolution, quality) combination, or a per-second service
        called without duration_s — same fail-open contract as calculate_cost()
        for an unknown model.
    """
    if service in _IMAGE_SERVICES:
        tier_price = _IMAGE_TIER_PRICING_USD.get((resolution or "1k", quality or "medium"))
        if tier_price is None:
            return 0.0
        if service == IMAGE_EDIT_MODEL:
            return round(tier_price + IMAGE_EDIT_INPUT_SURCHARGE_USD, 6)
        return round(tier_price, 6)

    per_unit = _EXTERNAL_COST_PER_UNIT.get(service)
    if per_unit is None:
        return 0.0
    if service in _PER_SECOND_SERVICES:
        if duration_s is None:
            return 0.0
        return round(per_unit * duration_s, 6)
    return round(per_unit, 6)


# OpenAI Realtime API pricing (RFC §6, VOICE_COMPANION_RFC.md) — a dedicated table rather
# than a fourth shape forced into _PRICING_PER_MILLION_TOKENS (one input/output pair per
# model) or _PER_SECOND_SERVICES (one flat per-unit rate): a realtime call bills FOUR
# independent token pools on one call (audio in/out, text in/out) plus a cached-token
# discount, not one input/output pair. `usage` here is the already-flattened shape produced
# by OpenAIRealtimeAdapter._flatten_usage — cached_tokens is a non-overlapping leg (the
# adapter subtracts it out of the audio/text input counts before this function ever sees
# them), so straight per-leg multiplication is correct and does not double-bill the cached
# portion.
# Dated per this repo's PRICE_SCHEDULE convention (CLAUDE.md "Prices change under you") —
# this entry outranks `make check-pricing`'s LiteLLM/models.dev catalogs, which do not carry
# realtime per-leg rates at all (RFC §9 item 12's pricing-audit gap; a dated comment was
# chosen over extending the script for this narrow, single-model table). Confirmed against
# the live OpenAI Realtime pricing table 2026-09-21.
_REALTIME_PRICING_PER_MILLION_TOKENS: Dict[str, Dict[str, float]] = {
    "gpt-realtime-2.1": {
        "audio_input_tokens": 32.0,
        "audio_output_tokens": 64.0,
        "text_input_tokens": 4.0,
        "text_output_tokens": 24.0,
        "cached_tokens": 0.40,
    },
    # xAI prices only text input per token; its audio is per second (below). Rate card
    # "$0.08 / min + $0.004 / text input", same for 3.0, docs.x.ai/developers/models, checked 2026-10-20.
    "grok-voice-3.0": {
        "text_input_tokens": 0.004,
    },
    # Deprecated by xAI; kept while the relay and main service may run different revisions - remove after rollout.
    "grok-voice-think-fast-2.0": {
        "text_input_tokens": 0.004,
    },
}
# Per-second realtime legs: xAI bills audio by the minute and reports the billable seconds
# itself on every response.done (`billable_audio_seconds`, XaiRealtimeAdapter._flatten_usage).
_REALTIME_PRICING_PER_SECOND: Dict[str, Dict[str, float]] = {
    "grok-voice-3.0": {
        "billable_audio_seconds": 0.08 / 60,
    },
    # Deprecated by xAI; kept while the relay and main service may run different revisions - remove after rollout.
    "grok-voice-think-fast-2.0": {
        "billable_audio_seconds": 0.08 / 60,
    },
}
# Per-call realtime legs: xAI's server-side search tools in a voice session. XaiRealtimeAdapter counts the
# function_call items named web_search / x_search in each response.done's output (live probe 2026-11-08).
REALTIME_WEB_SEARCH_CALLS = "web_search_calls"
REALTIME_X_SEARCH_CALLS = "x_search_calls"
# Rate card docs.x.ai/developers/pricing, checked 2026-11-08: web_search $5 / 1k calls; x_search $5 / 1k posts and
# $10 / 1k profiles, billed per item fetched, not per call. The voice section does not say whether tool prices apply
# to voice sessions; they are treated as applying. APPROXIMATION: the response carries no item count, so an x_search
# call is priced as this many items at the profile rate, the higher of the two (an upper estimate, not a measurement).
_XAI_X_SEARCH_ASSUMED_ITEMS_PER_CALL = 10
_REALTIME_PRICING_PER_CALL: Dict[str, Dict[str, float]] = {
    "grok-voice-3.0": {
        REALTIME_WEB_SEARCH_CALLS: 5.0 / 1000,
        REALTIME_X_SEARCH_CALLS: _XAI_X_SEARCH_ASSUMED_ITEMS_PER_CALL * 10.0 / 1000,
    },
}
_PER_CALL_LEG_SUFFIX = "_calls"


def calculate_realtime_cost(model: str, usage: Dict[str, int]) -> float:
    """Prices a realtime call's independent legs (RFC §4.12, §6): per-token legs,
    plus per-second legs for providers that bill audio by time (xAI).

    ``usage`` is expected in the already-flattened shape produced by the realtime
    adapter's ``_flatten_usage``. For OpenAI: keys ``audio_input_tokens``,
    ``audio_output_tokens``, ``text_input_tokens``, ``text_output_tokens``,
    ``cached_tokens`` (any subset; missing keys default to 0). Reasoning
    tokens are already folded into ``text_output_tokens`` by that flattening
    step (RFC §4.3/§6: reasoning bills as text output) — this function has no
    reasoning-specific logic of its own.

    Per-call legs (``web_search_calls``, ``x_search_calls``: xAI's server-side
    search tools) are priced per call; ``unpriced_realtime_legs`` names a
    non-zero per-call leg this function would bill at $0.

    Returns 0.0 for an unpriced model, same fail-open contract as
    ``calculate_cost``/``calculate_external_cost``.
    """
    token_rates = _REALTIME_PRICING_PER_MILLION_TOKENS.get(model)
    second_rates = _REALTIME_PRICING_PER_SECOND.get(model, {})
    call_rates = _REALTIME_PRICING_PER_CALL.get(model, {})
    if token_rates is None and not second_rates and not call_rates:
        return 0.0
    total = sum(usage.get(leg, 0) * rate_per_million / 1_000_000 for leg, rate_per_million in (token_rates or {}).items())
    total += sum(usage.get(leg, 0) * rate_per_second for leg, rate_per_second in second_rates.items())
    total += sum(usage.get(leg, 0) * rate_per_call for leg, rate_per_call in call_rates.items())
    return round(total, 6)


def unpriced_realtime_legs(model: str, usage: Dict[str, float]) -> List[str]:
    """The per-call legs (``*_calls``) with a non-zero count that ``model`` has no price for, sorted.

    ``calculate_realtime_cost`` bills such a leg at $0 without a word (its fail-open
    contract); the caller reports a non-empty answer, so a new built-in tool or a model
    bump without a price shows up in the logs instead of as a free call.
    """
    call_rates = _REALTIME_PRICING_PER_CALL.get(model, {})
    return sorted(leg for leg, value in usage.items()
                  if leg.endswith(_PER_CALL_LEG_SUFFIX) and value and leg not in call_rates)


def realtime_token_count(usage: Dict[str, float]) -> int:
    """The token legs of a flattened realtime usage, for the account's token counter.

    Per-second legs (xAI's ``billable_audio_seconds``) are a duration, not tokens:
    they are priced by ``calculate_realtime_cost`` and kept out of this count.
    """
    return int(sum(value for leg, value in usage.items() if leg.endswith("_tokens")))


@dataclass
class ModelUsage:
    """Usage accumulated on ONE model within an execution."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_creation_1h_tokens: int = 0  # subset of cache_creation_tokens written with the 1-hour lifetime

    @property
    def total_tokens(self) -> int:
        """Billable token count: uncached input + output + both cache legs.

        Mirrors what the account counters track — cache reads and writes are billed
        (at a multiplier), so they belong in the total even though providers report
        them outside ``prompt_tokens``.
        """
        return (
            self.prompt_tokens
            + self.completion_tokens
            + self.cache_read_tokens
            + self.cache_creation_tokens
        )

    def cost(self, model: str) -> float:
        """Cost in USD for this usage priced on ``model``."""
        return calculate_cost(
            model=model,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            cache_read_tokens=self.cache_read_tokens,
            cache_creation_tokens=self.cache_creation_tokens,
            cache_creation_1h_tokens=self.cache_creation_1h_tokens,
        )


@dataclass
class TokenLedger:
    """Token accumulator for exactly ONE agent execution, keyed by model.

    Scoped per execution on purpose. An agent instance is a per-user singleton in the
    AgentCoordinator registry, and DelegationEngine dispatches a tool batch through
    ``asyncio.gather`` — so several executions of the same instance run concurrently.
    Accumulating on the instance therefore pooled unrelated executions and billed each
    one the running total (a 22-way fetch_url batch inflated the daily counter ~3.6x;
    found 2026-07-28). The ledger is held in a ContextVar by ``BaseAgent.process()``,
    which gives each execution — and each ``asyncio.gather`` child — its own instance.

    Per-model legs, not one bucket: an execution legitimately spans several models
    (Smart resolves its tier per request, WebSearch downgrades ``fetch_url`` to ECO,
    a provider failover re-serves the turn on the fallback model). Pricing the whole
    execution with the agent's default model under-reported Smart and over-reported
    ``fetch_url`` (TD-7, found 2026-07-30) — the price belongs to the model that ran.

    Mutable by design: ``_call_llm`` adds every turn's usage to the live ledger.
    """

    account_id: Optional[str] = None
    by_model: Dict[str, ModelUsage] = dataclass_field(default_factory=dict)

    def add(
        self,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
        cache_creation_1h_tokens: int = 0,
    ) -> None:
        """Add one LLM turn's usage under the model that actually served it."""
        leg = self.by_model.setdefault(model, ModelUsage())
        leg.prompt_tokens += prompt_tokens
        leg.completion_tokens += completion_tokens
        leg.cache_read_tokens += cache_read_tokens
        leg.cache_creation_tokens += cache_creation_tokens
        leg.cache_creation_1h_tokens += cache_creation_1h_tokens

    @property
    def total_tokens(self) -> int:
        """Billable token count across every model this execution touched."""
        return sum(leg.total_tokens for leg in self.by_model.values())

    @property
    def is_empty(self) -> bool:
        """True when no usage accrued — nothing to bill."""
        return self.total_tokens == 0

    def cost(self) -> float:
        """Cost in USD: each model's usage priced at that model's rates, summed."""
        return round(
            sum(leg.cost(model) for model, leg in self.by_model.items()), 6
        )

    @property
    def dominant_model(self) -> Optional[str]:
        """The costliest model of the execution — a label, not the price basis.

        ``cost()`` already sums every leg; this only names the execution for the
        ``model`` argument of ``QuotaService.record_usage`` (which no implementation
        reads). Ties resolve to the first model added.
        """
        if not self.by_model:
            return None
        return max(self.by_model, key=lambda m: self.by_model[m].cost(m))



# ---------------------------------------------------------------------------
# The ledger in scope: one TokenLedger per unit of work, held in a ContextVar
# ---------------------------------------------------------------------------
# ``asyncio.gather`` wraps each coroutine in a Task and a Task copies the context, so a ``set()`` inside one unit is
# invisible to its siblings. ``None`` means "no unit in scope": accumulation is skipped (LLM) or counted as unbilled
# (embeddings) rather than banked into a ledger nothing would flush. A nested scope REPLACES the current ledger for its
# block and resets after, so an inner scope bills its own tokens and the outer unit bills the rest, never twice.
_EXECUTION_LEDGER: ContextVar[Optional[TokenLedger]] = ContextVar("agent_execution_ledger", default=None)


def current_ledger() -> Optional[TokenLedger]:
    """The TokenLedger of the unit of work in scope, or None."""
    return _EXECUTION_LEDGER.get()


@contextmanager
def ledger_scope(account_id: Optional[str]) -> Iterator[TokenLedger]:
    """Open a fresh TokenLedger, current for the block, and reset on exit.

    ``reset(token)`` is mandatory, not hygiene: a unit awaited *inline* by another (no intervening Task, so no context
    copy) would otherwise leave its own ledger current and the outer unit's later usage and flush would land on it.
    """
    ledger = TokenLedger(account_id=account_id)
    token = _EXECUTION_LEDGER.set(ledger)
    try:
        yield ledger
    finally:
        _EXECUTION_LEDGER.reset(token)

# ---------------------------------------------------------------------------
# Audio transcription of an opened file (EXTERNAL_FILES_RFC §4.4 P21)
# ---------------------------------------------------------------------------

# OpenAI's pricing page (developers.openai.com/api/docs/pricing), read 2026-11-03: `gpt-transcribe` lists no
# per-token input or output price (both "-"), only an estimate of "$0.0045 / minute". So a duration-shaped usage is
# priced exactly; a token-shaped usage has no published rate and is priced 0.0 (callers flag it with
# `is_transcription_priced` / `transcription_cost_known`). Add "input"/"output" per-million rates here when OpenAI
# publishes them; `transcription_cost` then prices the token legs first.
_TRANSCRIPTION_PRICING: Dict[str, Dict[str, float]] = {
    "gpt-transcribe": {"per_minute": 0.0045},
}


def is_transcription_priced(model: str) -> bool:
    return model in _TRANSCRIPTION_PRICING


def transcription_cost_known(t: AudioTranscript) -> bool:
    """False when `transcription_cost` cannot price this usage (unknown model, or tokens with no published rate)."""
    rates = _TRANSCRIPTION_PRICING.get(t.model)
    if rates is None:
        return False
    if t.input_tokens or t.output_tokens:
        return "input" in rates and "output" in rates
    return True


def transcription_cost(t: AudioTranscript) -> float:
    """USD of one transcription: the token legs when the usage has them and the model has token rates, else the
    seconds. Unknown model, or a usage with no priced leg, is 0.0 (fail-open, as `calculate_cost`); the domain cannot
    log, so the service warns through `transcription_cost_known`."""
    rates = _TRANSCRIPTION_PRICING.get(t.model)
    if rates is None:
        return 0.0
    if (t.input_tokens or t.output_tokens) and "input" in rates and "output" in rates:
        return round((t.input_tokens * rates["input"] + t.output_tokens * rates["output"]) / 1_000_000, 6)
    if t.seconds and "per_minute" in rates:
        return round(t.seconds / 60 * rates["per_minute"], 6)
    return 0.0
