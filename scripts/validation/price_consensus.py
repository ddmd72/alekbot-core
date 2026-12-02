"""
Price consensus: decide whether a billing.py price is trustworthy.

Pure logic, no I/O and no import-time side effects, so it is unit-testable
(tests/unit/validation/test_price_consensus.py). The fetching lives in check_pricing.py.

WHY THIS EXISTS
---------------
The audit used to compare billing.py against **OpenRouter**, which is a reseller quoting
its own rates — not the price we are billed. On 2026-07-29 that produced 6 wrong verdicts
out of 8: it called `gpt-5.6-luna` ($1.00/$6.00) a mismatch because OpenRouter sells it at
$0.50/$3.00, and it flagged the `gpt-5.6-*` cache-write multiplier as wrong because
OpenRouter simply does not publish one. Meanwhile a stale hardcoded alias map produced
false ✅ verdicts for the Gemini `*-latest` entries.

The replacement rule, per owner decision:

    two independent catalogs agree  → CONFIRMED
    they disagree                   → REVIEW (never silently pick one)
    only one covers the model       → REVIEW (a single source is a lead, not a fact)
    nobody covers it                → UNCOVERED (must NOT read as "fine")
    a dated schedule entry exists   → the schedule wins over consensus

Sources are LiteLLM's `model_prices_and_context_window.json` and models.dev's `api.json`.
Both track provider list prices, which is what we are actually charged.

INDEPENDENCE CAVEAT: both are community catalogs curated from provider pricing pages, so
they share a failure mode — each carries the *currently posted* price with no expiry, and
neither knows about an announced future change. Hence PRICE_SCHEDULE: agreement answers
"what does it cost today", not "what should our table encode". The motivating case was
Claude Sonnet 5's introductory $2/$10, which both catalogs quoted while a reversion to
$3/$15 was scheduled for 2026-09-01 — that reversion was cancelled on 2026-08-12 (the rate
is now permanent), but the failure mode it illustrates is unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Tuple

# (input_per_1M, output_per_1M)
Price = Tuple[float, float]

CONFIRMED = "confirmed"            # >=2 sources agree and match billing.py
CONSENSUS_DIFFERS = "consensus_differs"   # >=2 sources agree and contradict billing.py
SOURCES_DISAGREE = "sources_disagree"     # sources contradict each other
SINGLE_SOURCE = "single_source"           # only one source covers it
UNCOVERED = "uncovered"                   # no source covers it
SCHEDULE_DRIFT = "schedule_drift"         # a scheduled change is due and we did not apply it
SCHEDULE_STALE = "schedule_stale"         # consensus contradicts our own schedule

NEEDS_REVIEW = frozenset({
    CONSENSUS_DIFFERS, SOURCES_DISAGREE, SINGLE_SOURCE, UNCOVERED,
    SCHEDULE_DRIFT, SCHEDULE_STALE,
})


@dataclass(frozen=True)
class Verdict:
    status: str
    detail: str
    consensus: Optional[Price] = None
    # Next known change, when the schedule declares one in the future.
    upcoming: Optional[Tuple[date, Price]] = None

    @property
    def needs_review(self) -> bool:
        return self.status in NEEDS_REVIEW


# ---------------------------------------------------------------------------
# Known dated price changes — these OVERRIDE catalog consensus.
#
# Add an entry whenever a provider announces a promotional or scheduled rate: the catalogs
# publish today's number with no expiry, so without this the audit would push us onto a
# promo price and then silently rot the day it ends.
#
# Each list is (effective_from, input, output), ascending. The entry in force today is the
# last one whose date has arrived; billing.py is expected to hold THAT price, so cost
# reports match the invoice.
# ---------------------------------------------------------------------------
PRICE_SCHEDULE: Dict[str, List[Tuple[date, Price]]] = {
    # `claude-sonnet-5` was here with a (2026-09-01, $3/$15) reversion behind its $2/$10
    # introductory rate. Anthropic made the introductory rate PERMANENT on 2026-08-12 and
    # cancelled that reversion, so there is no future change left to override consensus with —
    # both catalogs already quote $2/$10, which is now simply correct. Removed with the matching
    # HOLD_FINAL_PRICE membership below.
    # OpenAI cut GPT-5.6 prices on 2026-07-30 (Luna -80%, Terra -20%, Sol unchanged), read off
    # developers.openai.com/api/docs/pricing. The catalogs still quoted the pre-cut numbers a day
    # later — without these entries the audit would report the corrected billing.py as
    # `consensus_differs` and invite an "obvious" revert to the stale price. Drop them once both
    # catalogs carry the cut (the verdict becomes plain `confirmed` either way).
    "gpt-5.6-luna": [(date(2026, 7, 30), (0.20, 1.20))],
    "gpt-5.6-terra": [(date(2026, 7, 30), (2.00, 12.00))],
    # Promotional rates with a published end date (verified 2026-10-03 on the provider pricing
    # pages). Both are HOLD_FINAL_PRICE members: billing.py keeps the standard price.
    # gpt-5.6-sol: $4/$20 "through November 21, 2026"; the standard $5/$30 is assumed to return.
    "gpt-5.6-sol": [(date(2026, 8, 21), (4.00, 20.00)), (date(2026, 11, 22), (5.00, 30.00))],
    # gemini-3.8-flash (what gemini-flash-latest resolves to): $0.75/$3.75 through 2026-12-31,
    # $1.50/$7.50 from 2027-01-01.
    "gemini-3.8-flash": [(date(2026, 9, 2), (0.75, 3.75)), (date(2027, 1, 1), (1.50, 7.50))],
}

# Models where billing.py DELIBERATELY holds the final scheduled price rather than the one
# in force today: track the standard list price so cost is never UNDER-reported, accepting
# that spend reads high while an introductory rate lasts, and that no edit is needed when it
# expires. Without this set, the audit would report the deliberate choice as `schedule_drift`
# and invite someone to "fix" a decision that was made on purpose; the trade-off is stated in
# the verdict instead, so the over-reporting stays visible.
#
# `claude-sonnet-5` was the first member (removed 2026-08-12, when its introductory rate became
# permanent). Since 2026-10-03: the gpt-5.6-sol and gemini-3.8-flash promos.
# A member here MUST also have a PRICE_SCHEDULE entry: the verdict path indexes
# PRICE_SCHEDULE[model] directly.
HOLD_FINAL_PRICE: frozenset = frozenset({"gpt-5.6-sol", "gemini-3.8-flash"})


def scheduled_price(model: str, today: date) -> Optional[Price]:
    """Price the schedule says is in force on ``today``, or None if unscheduled."""
    entries = PRICE_SCHEDULE.get(model)
    if not entries:
        return None
    in_force = [p for d, p in sorted(entries) if d <= today]
    return in_force[-1] if in_force else None


def next_scheduled_change(model: str, today: date) -> Optional[Tuple[date, Price]]:
    """The next future change the schedule declares, or None."""
    entries = PRICE_SCHEDULE.get(model)
    if not entries:
        return None
    future = [(d, p) for d, p in sorted(entries) if d > today]
    return future[0] if future else None


def resolve_verdict(
    model: str,
    ours: Price,
    quotes: Dict[str, Optional[Price]],
    today: date,
) -> Verdict:
    """Judge one billing.py entry.

    model:  the key to judge. Callers MUST pass the *resolved* concrete model id for
            ``*-latest`` aliases — catalogs key on concrete models, and an alias has no
            stable price (each catalog resolves it to a different generation, which is
            precisely why the three Gemini alias entries came back as SOURCES_DISAGREE).
    ours:   the price currently in billing.py.
    quotes: {source_name: price or None}. None means "this source does not cover it".
    """
    covered = {src: p for src, p in quotes.items() if p is not None}
    upcoming = next_scheduled_change(model, today)
    consensus = _consensus(covered)
    due = scheduled_price(model, today)

    # A dated entry is a price we verified at the provider ourselves, so it outranks the
    # catalogs — including when they cover the model badly or not at all. Judging coverage
    # first would strand a just-announced change: on 2026-07-31 the two catalogs still quoted
    # gpt-5.6-luna at the pre-cut $1/$6 and $0.1/$0.6 respectively, i.e. no consensus to reach
    # the schedule at all.
    if due is not None:
        return _judge_against_schedule(model, ours, due, consensus, covered, upcoming)

    if not covered:
        return Verdict(UNCOVERED,
                       "no catalog covers this model — verify at the provider by hand",
                       upcoming=upcoming)
    if len(covered) == 1:
        src, price = next(iter(covered.items()))
        return Verdict(SINGLE_SOURCE,
                       f"only {src} covers it ({_fmt(price)}) — a lead, not a fact",
                       upcoming=upcoming)

    if consensus is None:
        return Verdict(SOURCES_DISAGREE,
                       f"catalogs contradict each other ({_quoted(covered)}) — for a *-latest "
                       f"key this usually means the alias was not resolved first",
                       upcoming=upcoming)

    if consensus != ours:
        return Verdict(CONSENSUS_DIFFERS,
                       f"catalogs agree on {_fmt(consensus)}, billing.py holds {_fmt(ours)}",
                       consensus=consensus, upcoming=upcoming)
    return Verdict(CONFIRMED, "both catalogs agree with billing.py",
                   consensus=consensus, upcoming=upcoming)


def _judge_against_schedule(
    model: str,
    ours: Price,
    due: Price,
    consensus: Optional[Price],
    covered: Dict[str, Price],
    upcoming: Optional[Tuple[date, Price]],
) -> Verdict:
    """Judge a model whose price the schedule declares. billing.py is checked first, then
    the catalogs are used to sanity-check the schedule itself."""
    if model in HOLD_FINAL_PRICE:
        final = sorted(PRICE_SCHEDULE[model])[-1][1]
        expected, drift = final, (
            f"policy is to hold the final scheduled price {_fmt(final)} but "
            f"billing.py holds {_fmt(ours)}")
    else:
        final, expected, drift = due, due, (
            f"scheduled price is {_fmt(due)} as of today but billing.py "
            f"holds {_fmt(ours)} — update billing.py")

    if ours != expected:
        return Verdict(SCHEDULE_DRIFT, drift, consensus=consensus, upcoming=upcoming)

    if consensus is not None and consensus != due:
        return Verdict(SCHEDULE_STALE,
                       f"our schedule says {_fmt(due)} is in force but the catalogs "
                       f"agree on {_fmt(consensus)} — either the schedule is wrong, or they "
                       f"have not caught up with a change we verified at the provider",
                       consensus=consensus, upcoming=upcoming)

    if model in HOLD_FINAL_PRICE:
        note = (f"deliberately holds the final scheduled price {_fmt(final)}"
                if final == due else
                f"deliberately holds the final scheduled price {_fmt(final)}; "
                f"today's actual is {_fmt(due)}, so this model's spend reads "
                f"{final[1] / due[1]:.2f}x high until then (documented policy)")
    elif consensus is None:
        note = (f"matches the scheduled price {_fmt(due)}; no catalog consensus to check it "
                f"against ({_quoted(covered) or 'no coverage'})")
    else:
        note = f"matches the scheduled price {_fmt(due)}"
    return Verdict(CONFIRMED, note, consensus=consensus, upcoming=upcoming)


def _consensus(covered: Dict[str, Price]) -> Optional[Price]:
    """The price at least two catalogs agree on, or None when they cannot deliver one."""
    distinct = set(covered.values())
    return distinct.pop() if len(covered) >= 2 and len(distinct) == 1 else None


def _quoted(covered: Dict[str, Price]) -> str:
    return ", ".join(f"{s}={_fmt(p)}" for s, p in sorted(covered.items()))


def _fmt(p: Price) -> str:
    return f"${p[0]:g}/${p[1]:g}"


CACHE_FALLBACK = "generic multiplier (no catalog has a cache-read price)"


def resolve_cache_read(
    billed: float,
    catalog_multipliers: Dict[str, Optional[float]],
    generic: float,
    tolerance: float = 0.001,
) -> Tuple[float, str, bool]:
    """Judge billing.py's cache-read multiplier: (expected, source, matches).

    A catalog that quotes a cache-read price for the model decides (its cache_read / input);
    billing.py matches when ANY quoting catalog agrees with it. Only when no catalog quotes
    one does the generic per-provider multiplier apply, and the source says it fell back.
    """
    quoted = {s: m for s, m in catalog_multipliers.items() if m is not None}
    if not quoted:
        return generic, CACHE_FALLBACK, abs(billed - generic) < tolerance
    for source, mult in sorted(quoted.items()):
        if abs(billed - mult) < tolerance:
            return mult, source, True
    source, mult = sorted(quoted.items())[0]
    return mult, ", ".join(f"{s}={m:g}" for s, m in sorted(quoted.items())), False
