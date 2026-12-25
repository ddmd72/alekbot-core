# Prompt cache lifetime is a provider-neutral class carried by the caching seam

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-02
**Status:** Built (project channels, phase A). Since 2026-12-25 a project execution asks for `LONG` only when the talk
may go on from it, and the fold no longer does: `project_cache_follows_the_talk.md`
**Scope:** `src/domain/llm.py` (`CacheLifetime`, `PromptCacheConfig.lifetime`), `src/services/prompt_cache_strategy.py`,
`src/services/agent_context_builder.py`, `src/adapters/claude_adapter.py`, `src/domain/billing.py` (the one-hour write
leg), `tests/contracts/adapter_contracts.py` (`LONG_CACHE_LIFETIME_SHARES_ONE_TTL`).

## Context

A project channel sends its whole session every turn, and the history only grows, so the start of the prompt is stable
and worth caching across turns and pauses. Its fold runs after about an hour of the owner's silence, with the same
model over the same prefix, so it is cheap only if the cache from the last owner turn is still warm then. Claude's
default cache lives five minutes. Every other execution in the system must keep sending exactly what it sends today.

Caching is transparent to agents (`HEXAGONAL_PROMPT_CACHING_RFC.md`): `AgentContextBuilder` asks `PromptCacheStrategy`
and wraps the provider in `CachingLLMProxy`, which fills an empty `LLMRequest.cache_config`. An agent that set the
config itself would bypass the proxy, and an enabled explicit config makes `GeminiAdapter` raise.

## Decision

- `PromptCacheConfig` carries a provider-neutral lifetime class, `CacheLifetime.STANDARD` (the default) or `LONG`.
- The class travels through the caching seam only: an execution override carries it (a project execution asks for
  `LONG` through Smart's pinned override, the fold agent through the same resolution);
  `PromptCacheStrategy.resolve` takes it beside the agent type and capabilities; `AgentContextBuilder._build` passes it;
  `resolve_next_provider` carries it, so a rotated project turn keeps it. No agent and no request sets it.
- Each adapter maps the class to what its provider offers. Claude: `LONG` puts `ttl: "1h"` on **every** cache breakpoint
  of the request; a `STANDARD` request is byte-identical to before. OpenAI keeps its own retention as today, Grok and
  Gemini have no lifetime to choose.
- **The shared-TTL contract rule.** Anthropic requires longer-lived breakpoints before shorter ones, so one request
  never mixes lifetimes: the contract rule `LONG_CACHE_LIFETIME_SHARES_ONE_TTL` checks that a `LONG` Claude request
  carries at least one breakpoint and that every one is `{"type": "ephemeral", "ttl": "1h"}`.
- Billing: the adapter reports the one-hour part of the cache write (`cache_creation_1h_tokens`), and
  `calculate_cost` prices it at the one-hour write multiplier, apart from five-minute writes.

Why the hour on Claude: the fold at the idle timer reads instead of rewriting, and a pause of more than five minutes
inside a working session reads too. A private cost estimate at design time found the hour cheaper than five minutes
over a session with pauses.

## Alternatives rejected

- **The agent sets the lifetime on its request.** Bypasses the proxy, breaks Gemini, and puts provider knowledge in an
  agent (REQ-ARCH-13).
- **A per-provider idle timer** (fold every 25 minutes on one provider, every hour on another). The product would
  behave differently per provider, and a half-hour pause in live work would be cut. One timer; the cache life serves it.
- **A one-hour life for every Smart execution.** An ordinary channel's turns are mostly further apart than an hour or
  within five minutes, so the one-hour write premium costs more than the reads it buys (measured on `prompt_content`).
- **Mixing lifetimes inside one Claude request** (an hour on the static prompt, five minutes on the rolling marks).
  The API allows it (a longer-lived breakpoint must come before a shorter one), but in an ordinary channel it only
  breaks even, so one lifetime per request stays and the contract rule pins it.

## Triggers to revisit

- A provider adds a lifetime choice (map `LONG` in its adapter, add a validator to the contract rule).
- Measured cache reads in project sessions stay low (`prompt_content` carries read and write tokens per call).
- Provider pricing of one-hour writes changes enough to flip the estimate.
