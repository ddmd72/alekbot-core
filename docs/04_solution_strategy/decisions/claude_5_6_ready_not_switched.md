# Claude 5.6: the code is ready, no tier switches to it

**Date:** 2026-12-22
**Status:** Accepted. Every Sonnet and Opus selection (tiers and pins) is still 5.5; 5.6 runs only through a lever or
an override.
Human docs: docs/05_building_blocks/model_providers/README.md
User guide: none — no user-facing feature changes; the models that answer stay the same

## Decision

`ClaudeAdapter` accepts Claude Sonnet 5.6 and Opus 5.6 (`claude-sonnet-5-6`, `claude-opus-5-6`), and no tier
switches to them. The tier maps (`ClaudeAdapter.MODEL_TIERS`: BALANCED `claude-sonnet-5-5`, PERFORMANCE
`claude-opus-5-5`; `ClaudeDeepResearchAdapter.MODEL_TIERS`), the consolidation pin
(`ConsolidationAgentConfig.claude_model`) and the fact profiler's default (`FactProfilerAgentConfig.default_model`)
stay on 5.5 (ULTRA stays on Fable, the small tiers on Haiku 5.5). A 5.6 model is reached only when a lever or an
override names it: `CLAUDE_PERFORMANCE_MODEL`, `CLAUDE_SMALL_MODEL` (repoints ECO and TIER1-3),
`CLAUDE_DEEP_RESEARCH_MODEL`, `FACT_PROFILER_MODEL`, or a user's `model_overrides`.

What ships is readiness:

- the request gates read a model by family and version, so 5.6 and any later version gets parameters it accepts;
- price rows for both 5.6 models in `src/domain/billing.py` (a model without a row bills nothing, silently);
- the `schema_enforcement_failed` handling below;
- one same-provider fallback link, `claude-opus-5-6` → `claude-sonnet-5-6`; Sonnet 5.6 has none, the cross-provider
  failover covers it.

## Why not switch

Sonnet runs the background memory work: consolidation and the fact profiler among it. There, a worse judgement does
not fail a request; it accumulates silently in the stored facts and profiles.
Sonnet 5.6's judgement on that work is unverified, so the switch waits until it is.

## What a switch takes later

- The tier map entries (`ClaudeAdapter.MODEL_TIERS`, `ClaudeDeepResearchAdapter.MODEL_TIERS`) and the pins
  (`ConsolidationAgentConfig.claude_model`, `FactProfilerAgentConfig.default_model`).
- Nothing new for rollback: the existing levers (`make claude-rollback`, `CLAUDE_PERFORMANCE_MODEL`,
  `CLAUDE_SMALL_MODEL`, `make dr-rollback`, a user's `model_overrides`) already pin any model live.
- The tests that pin a tier or a default to an id follow the map in the same change.

## The 5.6 API changes and where each is handled

Sources: the model pages (https://platform.claude.com/docs/en/models/sonnet-5-6/overview,
https://platform.claude.com/docs/en/models/opus-5-6/overview), what's new
(https://platform.claude.com/docs/en/models/sonnet-5-6/whats-new-sonnet-5-6) and the migration guide's request
requirements (https://platform.claude.com/docs/en/models/sonnet-5-6/migration-guide#request-requirements).

- **Thinking cannot be turned off.** Both models think adaptively, always
  (https://platform.claude.com/docs/en/build-with-claude/thinking/turn-off); Sonnet 5.6 rejects `between_tools`, the
  off-setting Sonnet 5.5 takes. A request with no thinking effort is sent as adaptive thinking at
  `output_config.effort` `low`, the lowest setting and the closest to the caller's intent
  (`_THINKING_OFF_LOW_EFFORT_SINCE`, Sonnet and Opus 5.6 and later). The older exact versions keep theirs
  (`_THINKING_OFF`: Sonnet 5 `disabled`, Sonnet 5.5 `between_tools`; Opus 5.5 omits the field).
- **Sonnet's default effort is `medium`** (https://platform.claude.com/docs/en/build-with-claude/effort). Every
  request to a 5.6 model carries an explicit effort: the caller's, or `low` above, so the default never decides.
- **The prefix check on replayed thinking.** A request that sends earlier thinking blocks back is refused when the tool
  list, the system prompt or an earlier message changed since the model wrote them
  (https://platform.claude.com/docs/en/build-with-claude/preserved-thinking). Two final rounds drop the tools over
  such a history: the tasks agent's final answer and the maps search cap path. They are handled in a separate change.
- **`stop_reason: "schema_enforcement_failed"`.** A structured-output response that did not match its schema arrives
  as HTTP 200 with empty, cut or absent content
  (https://platform.claude.com/docs/en/build-with-claude/structured-outputs/output-that-never-matches). The adapter
  discards it whole (no text, no tool calls, nothing into history), sends the same request once more and logs it; a
  second failure logs an error and raises `LLMServerError`, as the grammar-compilation timeout does, so the agent's
  failover path takes over. Plain and grounded path alike.
- **Forced `tool_choice`** (`any` / `tool`) is a 400, as on the 5.5 generation. `_FORCED_TOOL_REJECTED_SINCE`
  (Sonnet and Opus 5.5 and later, Fable 5.1 and later) sends such a request as `auto`.
- **`xhigh`** is accepted by both; `_XHIGH_SINCE` clamps it only below Opus 4.7 and Sonnet 5.

The gates were exact ids and longest prefixes before (`_NO_FORCED_TOOL_MODELS`, `_NO_XHIGH_MODELS`, a prefix-keyed
`_THINKING_OFF`). `claude-sonnet-5` is a prefix of every later Sonnet, so a new version silently inherited an older
model's off-setting. `_model_version` now reads an id as family and version; a gate is either an exact version or an
open-ended threshold where a later version behaves like the newest one known. Every id the tiers select gets the same
parameters as before.

## Alternatives considered

- **Switch everything to 5.6.** Rejected for now: it moves the background memory work onto a model whose judgement
  there is unverified, and its errors there are silent.
- **Switch Opus only** (the PERFORMANCE tier). Not taken: the decision keeps both models on 5.5; with the readiness
  in place, switching Opus alone later is one map entry.

## Consequences

- No production behaviour changes: the selected models and their requests are main's.
- A lever or an override that names a 5.6 model works on the first request, with valid parameters.
- `src/adapters/CLAUDE.md` (Provider Resolution & Capability Gates) describes the gates; the tests are the version-gate
  and `schema_enforcement_failed` wire tests in `tests/unit/adapters/test_claude_adapter.py`.
