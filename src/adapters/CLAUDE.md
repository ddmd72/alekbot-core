# Adapters

Port implementations for every external boundary: LLM providers (Gemini/Claude/Grok/OpenAI),
Firestore repos, Slack/Telegram, Gmail, MicrosoftToDo (GoogleTasks frozen), Node runners
(DOCX/Puppeteer), Unsplash, embeddings, MCP repo.

## Import Rules

`adapters/ → domain/, ports/, config/` only. **No cross-subpackage adapter imports** (REQ-ARCH-23).
See the root `CLAUDE.md` (Import Rules, Layer Semantics) for the full boundary map.

## Why models and providers stay inside adapters (REQ-ARCH-12/13)

Guarded by `tests/unit/test_req_arch_01_hexagonal_isolation.py`. The rules exist because a model or provider name outside
an adapter is knowledge the adapter was meant to own.

- **REQ-ARCH-12 — no model-name literals** (`claude-*`, `gemini-*`, `gpt-*`, `grok-*`) in `agents/`, `services/`, `domain/`,
  `ports/`. A model is replaced every few months; if its name lives only in an adapter's `MODEL_TIERS` and the billing
  price table, a model refresh is a change in those two places. A literal in an agent becomes a hidden second source of
  truth that silently pins one provider's model when the user's tier or provider changes. An agent with no context passes
  `None` and lets the adapter resolve the tier. Exemptions are listed in `MODEL_NAME_WHITELIST_FILES`
  (`tests/unit/arch_tech_debt.py`): the pricing table and agents that are provider-specific on purpose.
- **REQ-ARCH-13 — no provider-name comparisons** (`== "gemini"`, `in ("claude", ...)`) in `agents/` or `services/`.
  A branch on a name makes the agent know every provider, so a new provider means editing every such agent, and a
  forgotten branch fails only at run time on that provider. Differences are expressed as `ProviderCapabilities` fields
  (`native_tools` and the like): the agent builds one request, the adapter translates it to its SDK's format.
- A third case follows from the same idea: a type two ports both need belongs in `domain/`, never re-exported
  from one port, so ports do not depend on each other.

## Adding or Modifying an LLM Adapter

Mandatory protocol: [`docs/how_to/ADAPTER_WIRE_TESTING.md`](../../docs/how_to/ADAPTER_WIRE_TESTING.md).
Every new/modified adapter needs wire tests (**mock at the SDK boundary, not the port** — port-level
mocks cannot detect translation regressions) + contract validators in
`tests/contracts/adapter_contracts.py`.

## Provider Resolution & Capability Gates

- **PerformanceTier** (ECO/BALANCED/PERFORMANCE) — abstraction between agents and concrete models.
  When picking a default tier for a new agent, verify the resolved model accepts every
  parameter the agent sends. Concrete trap (historical): `BALANCED` on Claude was `claude-haiku-4-5-20251001`,
  which rejects `output_config.effort` (HTTP 400). `ClaudeAdapter.MODEL_TIERS` since 2026-10-15:
  ECO and TIER1–3 → `claude-haiku-5-5` (accepts effort; `CLAUDE_SMALL_MODEL` env repoints those, **not**
  BALANCED any more), BALANCED → `claude-sonnet-5-5`, PERFORMANCE → **`claude-opus-5-5`**, ULTRA →
  `claude-fable-5-2` (Fable 5.1 until 2026-11-13: cheaper successor, $8/$40 vs $10/$50; Smart is its only production user). PERFORMANCE resolves to Opus 5.5 unless
  `CLAUDE_PERFORMANCE_MODEL` pins it (instant rollback lever — `make claude-rollback` → Sonnet 5;
  `cloudbuild-dev.yaml` carries no pin since 2026-10-15). Consolidation does not follow it: composition pins it to
  `ConsolidationAgentConfig.claude_model`. See
  `docs/05_building_blocks/model_providers/README.md` (Principles and what must never break) and the gates below.
- **Claude sampling / thinking / tool-choice gates — by family and version.** Model ids nest
  (`claude-sonnet-5` is a prefix of every later Sonnet), so a prefix or exact-id gate silently handed a new version an
  older model's parameters. `_model_version` reads an id as family + (major, minor) (an 8-digit snapshot date is not a
  minor; an id of another shape takes no gate). A gate is an exact version (a value valid on that version only) or an
  open-ended threshold (`*_SINCE`, checked by `_since`): a later version behaves like the newest probed one.
  `_THINKING_MODELS` / `_DYNAMIC_SEARCH_MODELS` stay family substrings. Every Sonnet and Opus selection is still 5.5
  (ULTRA is Fable, the small tiers Haiku 5.5); a 5.6 model is reached only through a lever or an override
  (`CLAUDE_PERFORMANCE_MODEL`, `CLAUDE_SMALL_MODEL`, `CLAUDE_DEEP_RESEARCH_MODEL`, `FACT_PROFILER_MODEL`, a user's
  `model_overrides`). Decision: `decisions/claude_5_6_ready_not_switched.md`.
  - **No sampling params are sent, by any adapter** (2026-10-08, `decisions/temperature_removed.md`).
    Sonnet 5+, Opus 4.7+/5+, Fable and Haiku 5.5 **400 on a non-default `temperature`/`top_p`/`top_k`**;
    Gemini and the OpenAI reasoning line deprecate or reject them too. `LLMRequest` has no
    `temperature` field; the old `_NO_SAMPLING_MODELS` gate is gone from `ClaudeAdapter` (the Deep
    Research runner keeps its own copy because the same tuple also gates its `max_tokens`).
  - **No thinking requested** (`thinking=None`) on a model that thinks by default. Exact versions in `_THINKING_OFF`:
    Sonnet 5 → `disabled`; **Sonnet 5.5 → `between_tools`** (`disabled` is a 400 there). From
    `_THINKING_OFF_LOW_EFFORT_SINCE` on (Sonnet and Opus 5.6 and later), thinking cannot be turned off and
    `between_tools` is a 400: the adapter sends adaptive thinking with `output_config.effort` `low`. Any other model
    (Opus 5.5 and older, Fable, Haiku) gets the field omitted: Opus 5.5 / Fable / Haiku 5.5 run adaptive at their
    default effort (Opus 5.5 default = `medium`).
  - **Forced tool use** — `_FORCED_TOOL_REJECTED_SINCE`: Sonnet / Opus 5.5 and later and Fable 5.1 and later **400 on
    `tool_choice` any/tool**; a forced request is sent as `auto`.
  - **`xhigh`** — `_XHIGH_SINCE` (Opus 4.7, Sonnet 5): below it the effort scale stops at `high` and `xhigh` is clamped
    to `high`. `max` is accepted by every thinking-capable Claude model, the 4.6 pair included (probed on 4.6, Sonnet 5,
    Haiku 5.5), so it is sent as-is.
  - All of these are computed in `_model_dependent_params`, which runs again for the same-provider fallback model
    (`_MODEL_FALLBACK`, exact ids: Opus 5.5 → Sonnet 5.5; Sonnet 5.5 → 5 → 4.6; Opus 5.6 → Sonnet 5.6; Sonnet 5.6 has
    none; one retry, on 529/503/5xx, never 4xx) — Sonnet 5 does not know `between_tools`. Each trap was reproduced as a
    live 400 before it was fixed (2026-10-03; the 5.6 ones 2026-12-22).
  - **`stop_reason: "schema_enforcement_failed"`** (models after 5.5; HTTP 200, the output did not match the
    response schema, `content` empty, cut off or absent): the response is discarded whole (no text, no tool calls,
    nothing into history) and the same request is sent once more, logged as `event=schema_enforcement_failed`; a
    second failure logs an ERROR and raises `LLMServerError` (a failover trigger, as the grammar-compilation timeout),
    on both the plain and the grounded path.
  - **Refusals** — the 5.5 / Fable generation runs safety classifiers; a decline is HTTP 200 with
    `stop_reason:"refusal"` and an empty or partial body. `_raise_on_refusal` turns it into
    `LLMClientError` (content-policy class: no failover, Slack-alerted) on both the plain and the
    grounded path; the DR runner raises instead of returning a "partial report".
  - **Account-level 4xx** — "credit balance too low" is HTTP 400 `invalid_request_error`, same as a
    content refusal; `_is_account_error` reads the error body's message (and `billing_error` by type)
    and raises `LLMAccountError` (an `LLMClientError`: no failover, alerted) on both paths. The drive
    indexer reads it as an outage, not a refusal of the file. OpenAI: a billing/quota `code` on a
    non-429 4xx (`_ACCOUNT_ERROR_CODES`).
  New tokenizer (~30% more tokens) — keep `max_tokens` headroom.
  Decisions: `decisions/claude_sonnet_5_adoption.md`, `decisions/model_refresh_2026_10.md`.
- **Per-turn anchors by provider.** `USER_TURN_SYSTEM_ANCHOR` (prepended to the latest user message by
  `BaseAgent`) and `build_persona_anchor` reach OpenAI/Grok in one `developer` item. Claude has no
  `developer` role: the turn anchor stays in the user message and `ClaudeAdapter._add_persona_anchor` puts the
  persona block right after it (same channel, 2026-10-18). Gemini still gets the turn anchor only.
- **Turn-local parts (project turns only, `MessagePart.turn_local`).** A project turn's last user message is the owner's
  own words, then the anchor as a part of its own and the notes, all marked turn-local; the next turn re-sends the own
  words from storage. ClaudeAdapter puts a breakpoint on the last own-words block of the latest marked message (system
  static + own words + previous user + last block: four at most, one TTL), so the next turn's previous-user breakpoint
  reads through the same bytes. OpenAIAdapter lifts the anchor part whole into the developer item, sends the own words
  as one `user` item with `prompt_cache_breakpoint: {"mode": "explicit"}` on its last text block and the other
  turn-local parts as a separate `user` item, and puts a breakpoint on the previous user text item too (OpenAI looks a
  cached prefix up only at the request's own breakpoints); every user item of such a request has list content. On a
  6.2+ model the leading system item adds the third breakpoint and the turn-local parts go to `instructions` (the
  GPT-6.2+ bullet below).
  Breakpoints only with caching on and a model of `_DEPRECATED_RETENTION_PREFIXES`. Grok lifts the anchor part whole and
  keeps the notes as trailing parts; Gemini renders them in order. **`LLMRequest.project_layout`** (Smart's project
  turn, the keep-alive, the fold) lays a request out so with or without turn-local parts: the own words are then the
  latest user message that is neither a tool-results message nor `request_local`, so the three requests lay the shared
  history out alike (a ping without an anchor, a fold with a request-local tail). A request with neither the flag nor a
  mark is laid out as before. `own_words_end` is None for a tool-results message: the engine's turn-local notes there
  (project requests only) never move Claude's breakpoint. `MessagePart.third_party` marks outside text (inbox, email,
  what arrived meanwhile); only the 6.2+ layout reads it.
- **Request-local messages (the project fold only, `Message.request_local`).** A message no later request re-sends
  (the fold's final message): ClaudeAdapter leaves it out of the multi-turn breakpoints, which then go on the last two
  user messages before it (positions the owner's turns already wrote: read, never written). A write on it would be
  read by nothing. The other adapters place no breakpoint on an unmarked request, so they ignore it.
- **`LLMRequest.no_model_fallback`** (the coaching plan check): ClaudeAdapter skips `_MODEL_FALLBACK` and raises the
  server error; nothing sent changes. The other adapters have no step to a sibling model, so they ignore it; one that
  gains such a step must honour it.
- **Prefill-only requests and keep-alive intervals (the project cache keep-alive,
  `decisions/project_cache_keepalive.md`).** `LLMRequest.prefill_only`: ClaudeAdapter sends `max_tokens` 1 on its one call site,
  `messages.stream` (0, the API's pre-warm form, is refused with `stream`; 1 with adaptive thinking was probed live,
  2026-12-03) and skips `_MODEL_FALLBACK`; OpenAIAdapter sends
  `max_output_tokens` 16 (its minimum). Both keep the request's thinking setting: a change of it is a change of the
  cached prefix. A prefill-only OpenAI request that ends with a model message (the keep-alive after a native turn)
  sends that message's native items only through their last `function_call_output`, the input of the turn's last call
  (`_through_last_output`); a last model message it does not replay natively is left out whole. `cache_keepalive_s(model, lifetime)`: Claude 3300 s for `long`, OpenAI 1500 s for
  `_deprecates_retention` models, None elsewhere (the port default); proxies forward it. Each interval is the cache
  lifetime less `PING_LEAD_S` (`domain/project_cache_schedule.py`), which reads the lifetime back from it to time the
  ping chain and the idle fold: a new interval must keep that form.
- **GPT-6.2+ puts top-level `instructions` after `input`**, beyond every cache breakpoint, billed uncached on every
  request (OpenAI prompt-caching guide; probed 2026-12-08 on gpt-6.2-sol and gpt-6.2-astra). On a model of
  `_INSTRUCTIONS_AFTER_INPUT_PREFIXES` (gpt-6.2-sol, the PERFORMANCE model) OpenAIAdapter sends no `instructions`: the
  system prompt is the first `input` item, a `developer` item whose static part (before `PROMPT_CACHE_BOUNDARY`) is one
  `input_text` block with `prompt_cache_breakpoint` (caching on) and whose dynamic part is a second block; the anchor
  item and "Respond in JSON." follow it. The breakpoint lets the next turn read the static part although the dynamic
  part changed. A project turn then carries three explicit breakpoints (static prompt, previous user, own words), the
  most a request takes next to the implicit one. Every other model keeps `instructions` and today's bytes
  (`tests/unit/adapters/openai_pre_6_2_layout_payloads.json` pins them). A new model with the rule joins the tuple
  (gpt-6.2-astra follows it and is in no tier). Moving the prompt would help the 6.1 Sol too (its turn 2 read nothing
  in the probe: the dynamic part sits inside `instructions`), left as it is by owner decision.
  **On these models `instructions` is the per-turn channel** (rendered after `input`, never kept in history;
  NATIVE_TURN_HISTORY_RFC §4.1): a project request (`project_layout` or a turn-local mark) sends there, in order, the
  anchor and persona block (no developer anchor item), the turn-local parts after the own words, the turn-local notes of
  a tool-results message and each result's `guidance` field opened by `_GUIDANCE_LABEL` with its call id (the
  `function_call_output` holds `str(response)` without `guidance`); outside text (`third_party`) stays a user item.
  `input` then holds only what the next turn re-sends. **Native replay:** `native_items(run, model)` returns the run's
  output items dumped as the SDK sends them (`exclude_unset=True`; `exclude_none` would drop explicit nulls the run
  sent) plus the outputs as converted, or None (not 6.2+, a non-Responses model message, a file in a tool result, an
  unpaired call); `_convert_input` sends a history model message's `Message.native.items` verbatim when its model is the
  request's and the model has the channel, else the text. A `function_call` is never replayed without its reasoning item
  (400 with the id kept): the items are stored and sent whole, in order. Main-chat requests on 6.2 keep the developer
  anchor item; older models keep today's bytes whatever the markers.
- **Project tier floor** (`ProviderCapabilities.project_tier_floor`). OpenAIAdapter declares PERFORMANCE: its ECO,
  BALANCED and TIER2/3 serve Luna, which the owner ruled out for project work (2026-12-08). `AgentContextBuilder._build`
  lifts a project run's tier to the floor (`project=True`: the project setting, a rotation, a fallback), the provider
  catalogue carries the floors, and the cost table and `execution_problem` leave out or refuse a tier below them. A tier
  map change that moves Luna to another tier moves the floor with it.
- **ProviderRegistry** — runtime LLM provider selection (gemini/claude/grok).
- **Adapter capability gates** — each adapter silently drops/clamps parameters the resolved model
  doesn't accept instead of forwarding and crashing on 400. ClaudeAdapter gates `thinking`,
  `output_config.effort`, and `web_search_20260209` on `_THINKING_MODELS` / `_DYNAMIC_SEARCH_MODELS`
  substring checks (`ClaudeAdapter.takes_adaptive_thinking` is the thinking gate's public form; the deep-research runner uses it); verify against `client.models.retrieve(<model>).capabilities` when adding
  a new gate. SDK pin: `anthropic >= 0.97.0`.
  - **`max` effort (the top of the scale `none`…`xhigh`, `max`).** Sent as-is by Claude, Grok (grok-4.3/4.6/4.7, an
    invalid value is a 400 there) and every `gpt-6*` model (`_MAX_EFFORT_PREFIXES`); a non-gpt-6 OpenAI model clamps it to
    `xhigh`, Gemini maps it to `HIGH` like `xhigh`. A new provider or model that lacks it clamps it down in its adapter.
  - **OpenAIAdapter reasoning.effort floor** — `gpt-5.5-pro` (ULTRA) rejects `reasoning.effort="low"`
    (min `medium`; `400 Unsupported value: 'low'`). `_MIN_MEDIUM_EFFORT_PREFIXES = ("gpt-5.5-pro",)`
    clamps `low→medium` (prefix match, after effort is resolved → covers both explicit `thinking=low`
    and grounding-forced `low`). The 5.4 family (nano/mini/5.4) accepts `low` — **live-probed 2026-07-13,
    don't infer a new model's floor, probe it** (see memory `reference_openai_reasoning_effort_floor`).
    `_MIN_LOW_EFFORT_PREFIXES` clamps `none→low` for gpt-6.1-sol and gpt-6.2-sol (6.2 Sol and 6.2 Astra take `low`,
    `medium`, `high`, `xhigh`, `max`, probed 2026-12-08; both reason at `medium` when `reasoning` is omitted).
    Surfaced via the Smart provider-rotation landing ULTRA on OpenAI. `_REASONING_PREFIXES` now only
    selects the `reasoning.effort` path; no sampling param is sent.
  - **`native_formats(model_name)`** — each adapter declares the files its model reads natively (`NativeFormat(mime,
    max_bytes, max_pages)`, one module-level constant per adapter, EXTERNAL_FILES_RFC §4.3); an unknown model name
    declares `()`. Claude images are capped at 3.75 MiB raw (5 MB limit applies to the base64), Grok declares images
    only and never a PDF (its adapter sends no file part). `max_pages` are provider-documented values (URL in a comment
    on each constant) until the U0-e spike measures them.
  - **GeminiAdapter sends no `temperature` / `top_p` / `top_k` / `thinking_budget`** (deprecated by
    Google 2026-10, hard 400 announced) — thinking is `thinking_level` only. See
    `decisions/gemini_sampling_params_removed.md`.
  - **GeminiAdapter file parts:** `uri` (already uploaded), `path` (uploaded via the Files API), `base64` (sent inline
    as `inline_data` bytes, `types.Part.from_bytes`; added 2026-10-13 for the drive agents' Gemini fallback — before,
    a base64 part was dropped with an "Unsupported file_data format" warning and the model answered blind), `ref`
    (label only). Gemini caps an inline request at 20 MB. Wire tests:
    `tests/unit/adapters/test_gemini_adapter_inline_bytes_wire.py`.
- **GeminiEmbeddingAdapter** — `gemini-embedding-2`, dim 768 (Matryoshka from native 3072; migrated
  from `-001` 2026-05-29). Legacy `task_type` → inline instruction prefix inside the adapter
  (`RETRIEVAL_DOCUMENT`→`"title: | text: …"`, `RETRIEVAL_QUERY`→`"task: search result | query: …"`,
  `SEMANTIC_SIMILARITY`→passthrough; unknown→`ValueError`). No true batch — `get_embeddings_batch`
  fans out N parallel single-content calls via `asyncio.gather`. Throttle: process-local
  `asyncio.Semaphore` (`GEMINI_EMBED_CONCURRENCY=20`). Transient 429/503 mapped to typed `LLMError`
  and retried via the shared `retry_async` executor (see `decisions/typed_retry_policy.md`); any other
  4xx → `LLMClientError(http_status=code)`, other 5xx → `LLMServerError`, neither retried. The client has a 30 s
  HTTP timeout (`HttpOptions(timeout=30_000)`, milliseconds); a timeout maps to `LLMUnavailableError`, like a 503.
  `EMBEDDING_SPACE` (`"gemini-embedding-2/768"`) is a class attribute composition injects into the drive index, which
  re-embeds cards when it changes (USER_DRIVE_INDEXING_RFC Δ1, Δ25).
  A change of model, dimension or task prefix changes every vector and must change `EMBEDDING_SPACE`. Only drive cards carry
  the stamp and re-embed by themselves; facts, email cards and tasks need an explicit re-embed, or old and new vectors
  are compared silently.
  See `docs/05_building_blocks/model_providers/README.md`.
- **Microsoft Graph (`src/adapters/microsoft/`)** — the token POST in `graph_auth.py` has its own 30 s
  `ClientTimeout` (aiohttp's default is 300 s); `invalid_grant`, `interaction_required` and `consent_required` raise
  `GraphReauthRequired` (a `ValueError` subclass, so To Do is unchanged; the drive maps it to `DriveReauthRequired`).
  `OneDriveAdapter.get_changes`: a 404 on a stored delta cursor is `DriveResyncRequired` like a 410; the cursor is
  bound to the drive and App Folder that served it. Every Graph call is bounded by `GRAPH_CALL_TIMEOUT_S` (60 s).
- **Firestore vector queries with a projection** — `select([...])` before `find_nearest(...)` silently drops the
  distance result field unless its name is in the select list (verified live 2026-10-12;
  `FirestoreDriveIndexRepository.find_nearest_cards`).
- **`GcpTaskQueue`** — `CloudTasksClient` is synchronous gRPC (20 s default timeout): every enqueue runs
  `create_task` in `asyncio.to_thread`, never on the event loop.
- **PromptCacheStrategy** — transparent prompt caching via proxy pattern. Agents declare their
  type; strategy resolves cache config; `CachingLLMProxy` wraps the provider. Agents never
  import or reference `PromptCacheConfig`. See `docs/10_rfcs/HEXAGONAL_PROMPT_CACHING_RFC.md`.
  An explicit `LLMRequest.cache_config` bypasses the proxy (`CachingLLMProxy` only fills an empty one). An enabled one
  makes `GeminiAdapter` raise `ValueError`; `GrokAdapter` ignores it (xAI caches automatically, `context_caching=False`
  means "automatic", not "none").
- **Complexity overrides on load** (`_sanitize_user_doc`, `firestore_user_repo.py`): an entry that is not a map, or whose `tier`
  is a string naming no tier, is dropped with a warning. A missing or null `tier` keeps the entry (a sparse override of the
  provider or thinking effort only).
- **OpenAIAdapter exact-id gates.** `_THINKING_OFF_EFFORT` is keyed by exact model id: a new model that must run with
  thinking off needs its own entry. `reasoning.summary` is sent only for the PERFORMANCE and ULTRA tier models of
  `MODEL_TIERS` (so gpt-6.1-sol, off the tiers since 2026-12-08, gets it back only through the rollback lever
  `OPENAI_TIER_OVERRIDES=performance=gpt-6.1-sol`). `CAPABILITIES.context_caching=True` while `supports_caching()` returns `False` is deliberate (the
  Responses API caches prefixes by itself, with no marker from the caller): do not "fix" the flag. The turn anchor is
  searched backwards through every user message, not only the last. `_find_call_id` raises `ValueError` for a history
  whose model turn is gone.
- **GrokAdapter.** The API key is stripped (`api_key.strip()`): a trailing newline from Secret Manager is rejected by httpx and
  surfaces as `LLMNetworkError`, which reads as "xAI blocks us". The client timeout multiplies with `max_retries`, so one
  call without `request.timeout` can last several times the ceiling. The branch that converts a pre-migration Chat
  Completions `raw_content` must stay while stored sessions carry it. A retired model id answers 200 and serves another
  model: every id in `MODEL_TIERS` must be listed by `GET /v1/models`.
- **A model without a price row bills 0.0, silently** (`calculate_cost` in `src/domain/billing.py`): add the row before any
  tier, pin or realtime model id (`_MODEL` of the xAI and OpenAI realtime adapters) points at the model.
- **xAI media.** `GrokImageAdapter` and `GrokVideoAdapter` never use the SDK's typed `images.edit` or `videos.*` (they send
  OpenAI's shapes and xAI rejects or mis-parses them); they use `AsyncOpenAI.post()`/`.get()`. Image edit takes `image` for
  one reference and `images` for two or three, never an array under `image`. Video edit has its own model id
  (`_EDIT_MODEL`); do not align it with `_MODEL`. A lost poll chain is a lost paid video: the logged request id is all that
  remains, so `create_video` logs it before it enqueues the first poll.

## Agent Output Format Standards

Every agent that produces structured LLM output MUST follow these rules — no exceptions. These
mechanisms are enforced HERE, in the adapters; the agent side (OUTPUT_FORMAT token, `_parse_response`,
retry) lives with each agent (see `src/agents/CLAUDE.md`).

- **OUTPUT_FORMAT token is mandatory.** Every agent with structured output must have a dedicated
  `OUTPUT_FORMAT_{AGENT}` token in its blueprint. Never embed format instructions inside
  `cognitive_process` or any other token.

- **No regex fallbacks.** `_parse_response()` calls `json.loads()` directly on the raw LLM output.
  On `JSONDecodeError` → raise `ValueError`. Never extract partial output via `re.search`.

- **Retry on invalid output, not silent degradation.** When `_parse_response()` raises `ValueError`:
  append the bad model response + a user correction message to history, then continue the loop.
  After `MAX_PARSE_RETRIES` exhausted → `_all_failed(..., "parse_error")` + log error.
  Never post-process malformed output in Python.

- **JSON output enforcement — three mechanisms, provider-specific:**

  **`response_mime_type="application/json"`** — forces model to return raw JSON (no markdown).
  Gemini: natively supported, but **cannot combine with function calling** (API error).
  OpenAI/Grok: mapped to `text.format={"type":"json_object"}` (Responses API).
  Claude: **no equivalent in API — silently ignored**. Claude has no native json_object mode.

  **`response_schema`** — JSON Schema for the output. Describe **every** field: a provider with
  native constrained decoding returns `{}` for an under-specified `{"type":"object"}` and `[]`
  for a bare array (Gemini drops widgets/links this way, worst on Flash) — see `_RESPONSE_SCHEMA`.
  Gemini: natively enforced. Dict schemas route to `responseJsonSchema` (not the stricter
  `responseSchema`), which accepts deep nesting. **Known issue:** schema + Groovy DSL prompt →
  Flash Lite returns empty responses (session 7, confirmed by 22+ tests). This is why MemorySearch
  uses `response_mime_type` without `response_schema`.
  **Function tools always carry `"strict": false` (OpenAI + Grok).** Omitted, OpenAI's Responses
  API defaults it to `true` and rewrites the schema (all-required, `additionalProperties:false`);
  a masked key then becomes a whitespace loop to `max_output_tokens`. See
  `decisions/delegate_tool_contract_and_strict.md`.
  OpenAI: forwarded as `text.format={"type":"json_schema","strict":false}` — the schema IS sent
  and natively enforced (`OpenAIAdapter._to_openai_json_schema` lowercases Gemini-style uppercase
  types; suppressed when `use_grounding` is set — Web Search + JSON mode → 400). Grok: same
  mechanism since 2026-08-14 — `text.format={"type":"json_schema","strict":false}` with
  `GrokAdapter._to_json_schema` (a deliberate duplicate of the OpenAI helper; REQ-ARCH-23
  forbids adapter→adapter imports), also suppressed under grounding.
  Claude has **two paths** (2026-10-23, `decisions/claude_deliver_response_string_tool.md`):
  - *Schema, no client tools* (and any grounded request): `response_schema` is forwarded natively via
    **`output_config.format`** (`{"type":"json_schema","schema":…}`) — the model emits schema-valid JSON as
    **text**, mirroring Gemini's `response_json_schema`.
  - *Schema + client tools, not under grounding* (Smart, Quick): `output_config.format` is **not**
    sent; the adapter appends a synthesized `deliver_response` tool with one required string parameter
    `response`, returns `ToolCall("deliver_response", {"response": <string>})` unparsed, and
    `extract_structured_response` parses it with the shared `parse_llm_response`. Why: on Sonnet 5.x the
    grammar + adaptive thinking + tools triple (anthropic-sdk-python#1204) ended tool turns in filler calls
    instead of the answer; a legitimate tool to end the turn removed them (probes in the decision record).
    `_drop_document_citations` runs only when `output_config.format` is sent, so PDF citations are kept on
    this path. A same-provider fallback request keeps no format. Under `max_tokens` the SDK drops an
    unfinished tool-input string, so a cut `response` arrives as `{}` and the adapter drops every tool call
    (an orphan `tool_use` would 400 the next request); a complete string with broken JSON is not a
    truncation (parser `unparseable source=deliver`). Cloud Logging drops `extra=` fields: grep the message
    text `event=llm_response_parse source=deliver outcome=truncated` and `[LlmResponseParse] source=deliver`.

- **Claude and a list or object argument:** the next request shows a tool call's list or object with every non-Latin
  letter escaped, several times the tokens of a string. A declaration that carries `"text_arguments": [names]` (top-level
  properties) is sent with those as strings and read back by `ClaudeAdapter`; the other adapters ignore the key
  (`src/domain/text_arguments.py`, `decisions/claude_list_arguments_as_text.md`).

  The native path has no synthesized `respond` tool. Its schema is shaped
  for Anthropic's grammar compiler first: `_nullable_to_union` (`nullable:True` → `["<type>","null"]`
  union) then `_make_strict` (`additionalProperties:false` on every object; drop unsupported keywords
  like `maxLength`; NO `required` injection so optional/variant keys stay optional).
  **History (2026-07-02):** the earlier synthesized `respond` tool was removed because on Sonnet 5
  the model leaked its internal `<parameter>` tool-call serialization into the output — verified
  exhaustively: `tool_choice=auto` (bypass→leaky retry), `=any` (leaky respond), and `strict+anyOf`
  (structure OK but fields corrupted/stubbed) all failed. `output_config.format` produces JSON text,
  so no tool-call format exists to leak. The `output_config.format` path had itself been reverted
  2026-07-01 over anthropic-sdk-python#1204 (reasoning leak / empty-text-block on multi-turn+thinking);
  that bug is outdated on Sonnet 5 (re-verified live 2026-07-02). **Grammar limit:** `output_config.format`
  uses the same grammar compiler as strict tool use, so a complex schema 400s with "Schema is too
  complex" — `rich_content` is therefore a discriminated `anyOf` (null | widget | table | file), not a
  flat bag of optional keys. See `docs/04_solution_strategy/decisions/claude_schema_respond_tool.md`.

  > **Note — `deliver_response` IS this mechanism on Grok and on Claude (with tools).** Smart and Quick
  > pass `terminal_tool="deliver_response"` to the DelegationEngine. On Gemini/OpenAI the
  > branch stays cold (native JSON). On **Grok** constrained JSON and function calling compete, so
  > `GrokAdapter` synthesizes `deliver_response` as a real function whose parameters are the
  > response schema — its args are the answer fields. On **Claude** with tools the schema is not in
  > the tool at all: the parameter is one `response` string and the schema reaches the model only
  > through the prompt. In both cases the terminal-tool branch is the reply path. The earlier
  > "vestigial" note is retracted and TD-3 is closed as invalid: **do not delete this machinery.**
  > A terminal tool may also arrive in the same batch as real work (`create_html_page` +
  > `deliver_response`); the engine dispatches the siblings before returning — see
  > `decisions/terminal_tool_co_emitted_calls.md`.

  **OUTPUT_FORMAT token** — prompt-level instruction in Firestore blueprint. The authoritative
  source of truth for output structure. All JSON agents must have one. `response_schema` and
  `response_mime_type` are provider hints to enforce the format at API level; the token
  defines the actual schema the LLM follows.

  **What agents should pass:**
  - JSON agents WITHOUT tools: `response_mime_type` + `response_schema` (both).
    Gemini uses both natively. OpenAI enforces `response_schema` via json_schema (strict:false);
    Grok enforces `response_schema` the same way. Claude: `response_mime_type` is silently ignored;
    `response_schema` is forwarded via `output_config.format` (see above).
  - JSON agents WITH tools: `response_schema` only (no `response_mime_type`).
    Gemini cannot combine mime_type + tools. On Claude with tools the schema is **not enforced on
    the wire** (it triggers the string `deliver_response` tool instead); the OUTPUT_FORMAT token is
    the schema's only carrier there.
  - Non-JSON agents: neither. OUTPUT_FORMAT token handles everything.

  **Guard:** agents requiring JSON output must be locked to providers that support it
  in `AgentProviderStrategy.STRATEGIES` (`allowed_providers`). If an agent uses
  `response_mime_type` without `response_schema`, it **must not** run on Claude
  (`response_mime_type` is still silently ignored by Claude — only `response_schema` is
  honoured, via `output_config.format`).

- **`_RESPONSE_SCHEMA` on Quick/Smart.** Both orchestrators pass
  `response_schema=_RESPONSE_SCHEMA` to `LLMRequest` even when tools are active. It now
  **fully describes every field.** `rich_content` is a discriminated `anyOf` (null | widget |
  table | file) — each typed variant declares its own `data` keys (widget: html/alt_text; table:
  title/headers/rows[{cells}]/footer; file: filename/title/content). `anyOf` (not a flat bag of
  optional keys) is mandatory on two fronts: a flat `{"type":"object"}` data field comes back as
  `{}` on Gemini Flash (widget dropped), AND on Claude the flat bag's `2^N` optional-key grammar
  400s with "Schema is too complex" under `output_config.format`. `link_list` is required
  `array<object{anchor,title,url}>`. Structure is enforced from code where the provider allows
  (Gemini responseJsonSchema, Claude output_config.format without tools, OpenAI json_schema, Grok's
  `deliver_response` parameters). The OUTPUT_FORMAT_JSON token also carries the schema
  (`prompts_snapshot/tokens/system/OUTPUT_FORMAT_JSON.groovy`), and on Claude with tools it is the only
  carrier (Quick and Smart's main chat: OUTPUT_FORMAT_JSON; Smart project runs: OUTPUT_FORMAT_JSON_PROJECT, the
  same schema plus the three turn-note keys). A project type's own answer keys (`domain/answer_field.py`) follow the
  same rule from code: in the project schema, and in a system-prompt block, their only carrier on Claude with tools.

- **`rich_content.data.rows` format: `[{"cells": [...]}, ...]`.** Each table row is an object with
  a `cells` key (array of strings). Never use `[[...], [...]]` (Gemini hangs on
  `array<array<string>>` in `response_schema`) or duplicate `rows` keys (JSON parse drops all but
  last). The Slack adapter normalizes all row variants: `{cells}` objects, plain arrays, flat lists.
  It also makes every row the same width (the widest of header and rows — nothing is dropped) and
  never sends an empty cell (`SLACK_EMPTY_CELL`): Slack rejects uneven rows and empty `raw_text`
  with `invalid_blocks`. If Slack rejects the blocks anyway (row/column/10k-char limits), the table
  is re-sent as plain text via `send_long_text` — the reply is never lost to a block schema error.

## Traps from the root CLAUDE.md

- **Usage legs never overlap:** `prompt_tokens` is always uncached input; `calculate_cost` bills it, `cache_read_tokens` and
  `cache_creation_tokens` as disjoint legs. OpenAI/Gemini report cached inside the input total, so the adapter subtracts both cache legs.
  `total_tokens` is the sum of all four legs on every provider; Gemini's `tool_use_prompt_token_count` (code execution) goes into `prompt_tokens`.
  `LLMPort.provider_name()` is overridden by every adapter (its registry name) and forwarded by the proxies; `BaseAgent` records it when the agent has no execution context.
  `completion_tokens` is the billed output: Gemini's `candidates_token_count` + `thoughts_token_count` (the SDK reports them apart); OpenAI/Claude counts already include reasoning.
- **Claude counts a non-ASCII string nested in a tool call's `input` at ~7× its plain size.** Measured with `count_tokens`
  (20 000 Ukrainian characters): 8 750 tokens as a top-level parameter, 61 054 inside an object or a list (~3 tokens per
  character, as if `\uXXXX`-escaped); ASCII text is unaffected. The call sits in history, so it is re-sent on every later turn
  (a 132 000-character report in `context.file_content` was a 348K-token cache write). A tool that carries a large text takes it as a
  top-level string parameter, never inside `context`-style objects or arrays; the coordinator's `file_content` stays out of the
  model's own call (`normalize_delegate_context` returns a copy).
- **Turn anchors and the key:** Claude and Gemini key the turn/persona anchor from `LLMRequest.turn_key`, only in a text part that starts with it; OpenAI/Grok find the anchor by exact string, so never wrap it before the adapter.
- **An `error` event ends a realtime call, except the answer to a change of pace or pause** (`SettingUpdate` in
  `domain/voice_setting_update.py`; the speeds are in `domain/voice_speed.py`, the pauses in `domain/voice_pause.py`): that
  one becomes `pace_refused` or `pause_refused` (`instructions_refused` for instructions sent with `answered`) and the call goes on. Send a speed between replies only, and xAI's
  `turn_detection` always whole: a partial object was never tried.
- **No realtime provider speaks a tool result by itself:** after a `function_call_output`, and after remote MCP calls
  (xAI ends the response before they finish), nothing is said until `response.create`. `XaiRealtimeAdapter` reports MCP
  calls as `remote_tools` on `response_done` and `remote_tool_done`; `VoiceSessionService` sends the reply. xAI's MCP
  calls are `function_call` items named `<label>.<tool>` keyed by `call_id`, never `mcp_call` items (probe in
  `LELIK_VOICE_MCP_RFC.md` §4 step 4): read event shapes from a probe, not from OpenAI's docs.
- **xAI realtime `billable_audio_seconds`** on `response.done` is the session's running total: `XaiRealtimeAdapter` emits the
  increment (`decisions/billing_cache_write_and_voice_seconds.md`).
- **Workspace bucket (versioned):** `GcsWorkspaceAdapter` deletes by metadata patch + delete of the live object under
  `if_generation_match`, never a generation-addressed delete (that erases the version).
- **Slack voice memo** is detected by the file name `audio_message.*`, never by mimetype (seen as `audio/mp4` and `video/mp4`).
- **Slack `chat.update` never unfurls links** (probed; it has no unfurl parameters), `chat.postMessage` unfurls every link by default. Link previews are decided per answer in the Slack and Telegram response channels via `src/domain/link_previews.py` (`decisions/link_previews_threshold.md`).

## Storage, secrets and boundary traps

Each line is a silent failure at one adapter; the symbol named is where to look.

**Secrets and credentials**
- **Never turn a decrypt or cipher error into `None` or a state** (`FirestoreCredentialStore`, `FirestoreMCPClientRepository`):
  a failure raises, it is never "not connected". Existence and listing methods (`list_keys`, `list_by_account`,
  `list_user_ids`) read plaintext fields only and never decrypt, so keep every field they filter on plaintext.
- **A new secret picks its class first.** Sent onward: a cipher with AAD `<store>/<record key>`, identity taken from the key,
  never from the body. Only compared: a keyed digest with its own `purpose` string (`keyed_digest`). New-format data never
  reuses an old collection name.
- **`FirestoreCredentialStore.update` is unconditional**: a refresh written from a stale copy restores old tokens.
- **`iam_policy` role values are stored lowercase** (`Role.OWNER.value`, `ports/iam_port.py`), and `set_member_role` is a
  field-path update of one member; a whole-map write drops a member another writer added.
- **`FirestoreAccountRepository.increment_account_usage` is lock-free by decision** (server-side increments,
  `decisions/billing_usage_increment_lock_free.md`): the repo-wide `asyncio.Lock` rule for shared state does not apply here;
  do not add a lock or a read-modify-write.

**Firestore and GCS**
- **`sessions.expires_at` is written and never read**; expiry is the lazy 90-day check in `load_session`. No TTL policy covers
  the collection (`config/ttl_registry.json`); do not add one, the field is not the expiry.
- **`draft_files` is a TTL collection group across the whole database** (`FirestoreSkillRepository`, `_DRAFT_FILES`;
  `config/ttl_registry.json`): a policy on a collection-group name covers every collection of that name, whatever its parent.
  The staged draft contents therefore carry their own name, so the policy never reaches a skill's real `files/`
  subcollection: never name the drafts subcollection `files`, and never reuse `draft_files` for data that must live.
- **Workspace writes** (`GcsWorkspaceAdapter`): a client retry of a write that landed meets its own write and gets 412; the
  adapter reads back its `write_id` and reports success, not `WorkspaceConflict` (deletes do the same with `delete_id`). The adapter has no copy operation on
  purpose: `WorkspaceService` renames by read, put, delete, because a server-side copy would carry a scratch file's old
  `customTime` into the new name.
- **A fact update or merge whose retry resolves to another version is refused** (`FactManagementAdapter`,
  `concurrent_update_refusal`): `content` and `tags` replace whole, so writing them over a version the model never saw would
  drop that version's change. Every check (enums, expiry, tags) runs before any embedding or write; a failed call stores
  nothing.
- **A card write is compare-and-set on the card fields only** (`FirestoreEmailCardStore`): one transaction reads
  `card_version` and `people_digest`, compares them with what the writer read, and updates only the card fields; it never
  creates the document and names no v1 field. The reverse is the danger: a whole-document re-save of stored mail
  (the v1 mail repository's `save_batch`) erases the card.
- **`FirestoreAgentNoteAdapter.list_active_notes` means `due > as_of`**: a one-time note whose due has passed (claimed to fire)
  is neither listed nor counted against `MAX_NOTES_PER_USER`.
- **The minute floor of `DateutilRecurrenceAdapter` (`_MIN_MINUTELY_INTERVAL`) is a contract with the `fire_due_reminders`
  scheduler cadence** (5 minutes, `docs/07_deployment/SCHEDULERS.md`): change both together, or a note's due falls behind
  real time and fires on every tick.

**Providers and platforms**
- **Every LLM adapter's part loop is "text, else file", and a `ref` part is a label only**: it sends nothing (the model opens
  the file through a tool). Emitting a file part next to the label breaks the blind-upload design.
- **`sanitize_filename` (`gcs_file_storage_adapter.py`)** NFC-normalises the name and replaces `:`: Slack sends NFD names, and a
  colon collides with the `skill:` ref prefix. Skipping it breaks Cyrillic names and skill refs.
- **A `prompt_content` row never shows whether an image was sent**: `_render_messages` (`bigquery_prompt_content_adapter.py`)
  renders text and tool calls only, never `file_data`.
- **`markitdown` is imported only in the parser child** (`drive_parser/readers.py`), through `build_markitdown` and
  `MARKITDOWN_ALLOWED_CONVERTERS` (`src/utils/document_hardening.py`); a converter outside the list is never loaded.
- **Media and renderer adapters never convert or render** (`PlatformMediaPort`, `HtmlRendererPort` implementations): they call
  the platform API or the renderer; conversion belongs to `RichContentService`.
- **`GmailProviderAdapter.refresh_token` persists nothing**: the indexing path refreshes in memory on every page; the search
  service and the review persist their own. A refresh there does not clear `needs_reconnect` in storage.
- **`MicrosoftToDoAdapter`**: a webhook subscription renewal can answer 204 with no body (`renew_subscription`), so there is
  no JSON to decode. A task's checklist is diffed (`_sync_checklist`: PATCH changed, DELETE removed, POST new), never
  replaced, or the items' ids and checked state are lost.
- **MCP / Maps** (`src/adapters/mcp/`): `MCPMapsAdapter._normalize_arguments` is keyed on the tool names `_WEATHER_TOOL` and
  `_ROUTES_TOOL`; a renamed server tool skips the zero-placeholder clean-up silently. `MCPClient._deref_schema` (inlined
  `$ref`, stripped unsupported fields) is load-bearing for Gemini (`MALFORMED_FUNCTION_CALL`). `MCPClient` hardcodes the
  `X-Goog-Api-Key` header. A model turn keeps both `raw_content` and `parts`: `GeminiAdapter` replays `raw_content` (thought
  signatures), the others read `parts`.
- **Cloudflare SFU** (`CloudflareSfuAdapter`): per-track failures arrive inside a 2xx body; `_adapter_track` turns a missing
  adapter into `MediaRoomError`, and `attach_agent` is all-or-nothing (it closes the adapters already made). The
  `tracks/new` pull response is not checked per track.

**Security and outbound**
- **`CompositeAdapter` strategy `majority_vote` can outvote a block** (a blocking adapter is overruled unless the majority is
  CRITICAL); only `worst_case` is wired. Never switch a wiring to another strategy without a test that a block still raises.
- **`GuardedWebhookAdapter` is the only sender to a user-entered URL**, and its address rules assume the main service has no
  VPC egress: they do not know a private network's ranges. A VPC connector on the main service reopens the hole. Never
  send to a user-entered URL through another client.

**Localization**
- **Language fallbacks differ by layer.** `FileLocalizationAdapter._DEFAULT` falls back to English for an unknown code; a
  `ResponseChannel` built without `localization` (and a Slack adapter without a language service) falls back to the
  Ukrainian module. `LanguageCode.from_str(..., default=None)` never returns `None` either: validate with `is_supported`.
