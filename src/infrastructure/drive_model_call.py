"""
What the drive indexer's model agents share beyond the error split and the prompt loading (docs/10_rfcs/
USER_DRIVE_INDEXING_RFC.md §24.2, §24.8). The error split (`classify_model_error`, the `Drive*` exceptions) and
`build_drive_prompt` live in `model_call_errors.py` (the owner inbox's secretary sorts its failures the same way) and are
re-exported here, so every drive importer reads them from this module as before.

Search v2 (§25.4.4, §25.4.6): the profiler, passages and triage v2 runners report every outcome as a
`ModelReplyStatus` (`reply_status`), never as an exception. A refusal raised by the FALLBACK
(`LLMFallbackClientError`) is a charged outage, retried on the primary after the backoff, never a refusal of the input;
output still invalid after the parse retry is `DriveOutputInvalid` (charged, no backoff). `ledger_spend` splits an
execution's cost into the model that served, the whole cost and the fallback's share in dollars.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..domain.billing import TokenLedger
from ..domain.drive_enrichment_calls import ModelReplyStatus
from ..domain.drive_extraction import DriveModelUnavailable
from ..domain.llm import LLMResponse
from ..utils.logger import logger
from .model_call_errors import (  # noqa: F401  (re-exported: the drive modules import them from here)
    DriveInputRefused, DriveInputTooLarge, DriveModelCallFailed, DriveModelTimedOut, DriveOutputInvalid,
    build_drive_prompt, classify_model_error,
)


def safety_stop(response: LLMResponse, agent_type: str) -> Exception:
    """What a Search v2 agent raises for an answer the provider's safety filter stopped: the primary's refusal of the
    input (DriveInputRefused), or — when the fallback served the call (Gemini returns its block as a response, so
    LLMFallbackClientError never sees it) — a charged outage retried on the primary after the backoff
    (§25.4.4 N7, §25.4.6; review M2)."""
    if response.served_by_fallback:
        logger.warning(f"[{agent_type}] fallback {response.served_by_fallback} blocked the answer (safety); "
                       f"a charged attempt, retried on the primary")
        return DriveModelUnavailable("fallback safety block", charges_file=True)
    return DriveInputRefused("the provider's safety filter stopped the answer")


@dataclass
class CallCounter:
    """LLM calls one agent method made, parse retries and correction turns included (§24.9 tick summary)."""
    calls: int = 0


def with_usage(exc: Exception, counter: CallCounter, cost: float, *, fallback_cost: float = 0.0,
               model: str = "") -> Exception:
    """`exc` (DriveModelCallFailed or DriveModelUnavailable) with the calls made and their cost from the ledger, so
    the runner counts what a failed read or batch spent; Search v2 agents add the fallback's share and the model that
    served (`model_fallback_cost`, `model_name`)."""
    setattr(exc, "model_calls", counter.calls)
    setattr(exc, "model_cost", cost)
    setattr(exc, "model_fallback_cost", fallback_cost)
    setattr(exc, "model_name", model)
    return exc


def reply_status(exc: BaseException) -> ModelReplyStatus:
    """The §25.4.6 outcome of a Search v2 agent failure (after `classify_model_error` and `with_usage`):
    - a refusal of the input by the primary (HTTP 400/413/422, a safety stop): `refused`;
    - output still invalid after the parse retry, or another per-input failure (a refusal raised before any HTTP
      exchange): `invalid` — charged, no backoff;
    - an outage that may be this input's (a 5xx, a timeout, an unexpected error, the fallback's refusal) after a call
      was made: `failed` — charged, and a backoff for the agent type;
    - every other outage (429, network, breaker, account 4xx, missing key or prompt, nothing sent): `unavailable`."""
    if isinstance(exc, (DriveInputRefused, DriveInputTooLarge)):
        return ModelReplyStatus.REFUSED
    if isinstance(exc, DriveModelCallFailed):
        return ModelReplyStatus.INVALID
    if isinstance(exc, DriveModelUnavailable):
        return (ModelReplyStatus.FAILED if exc.charges_file and getattr(exc, "model_calls", 0) > 0
                else ModelReplyStatus.UNAVAILABLE)
    return ModelReplyStatus.FAILED if getattr(exc, "model_calls", 0) > 0 else ModelReplyStatus.UNAVAILABLE


@dataclass(frozen=True)
class ModelSpend:
    """One execution's cost: the model that served (the primary when it answered any call, else the fallback), the
    whole cost and the fallback's share, in USD as the ledger prices each model (§25.4.4, §25.4.5)."""
    model: str
    usd: float
    fallback_usd: float


def ledger_spend(ledger: TokenLedger, *, primary_model: str, fallback_model: Optional[str]) -> ModelSpend:
    fallback_usd = 0.0
    primary_served = False
    for model, leg in ledger.by_model.items():
        if fallback_model and model == fallback_model:
            fallback_usd += leg.cost(model)
        elif leg.total_tokens:
            primary_served = True
    served = primary_model if primary_served or not fallback_usd else (fallback_model or primary_model)
    return ModelSpend(model=served, usd=ledger.cost(), fallback_usd=round(fallback_usd, 6))
