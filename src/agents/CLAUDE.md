# Agents

Multi-agent system with ActorModel-like coordination — specialists, not one LLM for everything.
Tiers: ECO/BALANCED/PERFORMANCE (tier→model resolution + capability gates live in
[`src/adapters/CLAUDE.md`](../adapters/CLAUDE.md)). This file holds what any edit in `src/agents/` needs: rules,
conventions and per-agent traps. What an agent does lives in `docs/` (map below); intents and tiers live in code (below).

## Structure

- `base_agent.py` — ABC. All agents inherit `BaseAgent`.
- `core/` — orchestrators: `RouterAgent`, `SmartResponseAgent`, `QuickResponseAgent` (fallback/formatter).
- `infrastructure/` — system agents: `BillingAgent`.
- All other files — specialist agents (map below).

## Rules for every agent

- Agents do NOT access the database directly — only through services/ports.
- Prompts live in Firestore (token + blueprint via PromptBuilder). NO inline or fallback prompts in code — if
  `build_for_agent()` fails, return `AgentResponse.failure()`. Fail fast.
- `AgentExecutionContext` holds model_name, tier, provider — the agent does not select the model itself
  (see `AgentProviderStrategy`).
- `_call_llm(request, turn)` from BaseAgent is the single billing + debug-logging + capture point. Never call the
  provider port directly. Changing capture = edit that method only. Agents bypassing `LLMPort` (native SDK tools, e.g.
  `ClaudeDeepResearchRunnerAgent`) call `_debug_raw_turn(...)`. BigQuery is the only content-capture path.
- **A model call made outside `BaseAgent.process` names its user itself** with `telemetry.request_user_scope(user_id)`
  (as `consolidation_service.py`, `email_classifier_runner.py` and `fact_query_slots_agent.py` do); `process()` enters
  that scope for every agent turn, and without it the `prompt_content` row's `user_id` is NULL.
- CircuitBreaker is built into BaseAgent — do not duplicate.
- Every LLM agent constructor calls `_set_execution_context()`; without it `_call_llm`'s cross-provider failover is
  structurally unreachable (guard: `test_agents_set_execution_context.py`; `decisions/html_page_fallback_context_wiring.md`).
- Multi-turn tool loops: use `infrastructure/delegation_engine.py`, do not hand-roll.
- Log through the lifecycle hooks (`_on_agent_start`, `_on_agent_success(char_count, token_count, output_text)`,
  `_on_agent_error`, `_on_delegation`), not direct `logger.*`; changing infrastructure logging = edit BaseAgent only.
- Tool history: `build_tool_turn(response, tool_results)` (`src/domain/llm.py`; `BaseAgent._build_tool_turn` wraps it).
- Structured-output agents follow the Agent Output Format Standards in [`src/adapters/CLAUDE.md`](../adapters/CLAUDE.md)
  (OUTPUT_FORMAT token, `_parse_response`, retry).
- Tunables live in `src/infrastructure/agent_config.py` as typed dataclasses read as class constants
  (`MAX_DELEGATION_TURNS = QUICK.max_delegation_turns`); the chat history window is not one of them but the SYSTEM
  setting `chat_history_window`, passed by the factory; provider selection is separate (`AgentProviderStrategy` in
  `src/services/agent_context_builder.py`).
- **The breaker counts raises, not failure answers:** `BaseAgent._run_retry_loop` calls `record_success` whenever
  `execute` returns, an `AgentResponse.failure` included. An agent that turns its own errors into a failure response
  never opens its breaker; let the error propagate when it should count.
- **A fallback success never calls `record_success(fallback)`** (`_call_llm` failover, deliberate): the in-memory
  resilience adapter resets fully on one success and would erase the fallback's accumulated failures
  (`decisions/provider_resilience_port.md`).
- **An agent that builds its own prompt places `PROMPT_CACHE_BOUNDARY` itself** (`ExternalTaskAgent`,
  `EmailClassificationAgent` do); `PromptBuilder` adds it only to prompts it assembles.
- **The turn key is a local of the executing method** (`turn_key = self._turn_key_source()` in Smart, Quick, Lelik),
  never `self.*`, `message.context` or the engine context: a per-user singleton runs concurrent turns, and a key that
  reaches stored or forwarded context stops being secret.
- **A specialist reads a declared context field from `message.payload`, not `message.context`:** the coordinator
  spreads the intent's `context_schemas` fields into the payload (`ImageGenerationAgent` reads
  `payload["image_refs"]`).
- **`BillingAgent` (`agents/infrastructure/`) receives no work:** it is constructed, started and registered, but no
  intent routes to it. Usage is written by `BaseAgent._flush_billing` through `QuotaService.record_usage`; do not add
  a billing path through the agent.

## Creating a New Agent

Follow [`docs/how_to/NEW_AGENT_PLAYBOOK.md`](../../docs/how_to/NEW_AGENT_PLAYBOOK.md) — mandatory protocol (manifest
`Intent` + `AgentDescriptor` in `ALL_DESCRIPTORS`, `user_agent_factory.py` wiring, eager or lazy,
a feature in `src/locales/capability_catalog_en.py`).

## Agent Roster

Map: agent → where it is documented (intents: `src/infrastructure/agent_manifest.py`; default tiers:
`_DEFAULT_AGENT_TIERS` in `src/domain/user.py`). Code is in the same-named
`*_agent.py` unless noted.

| Agent | Documentation |
|---|---|
| Router, Smart | `docs/05_building_blocks/smart_orchestrator/ENGINEERING.md`, `decisions/two_layer_provider_override.md` |
| Quick | `docs/05_building_blocks/smart_orchestrator/ENGINEERING.md`, `decisions/quick_agent_deferred_deletion.md` |
| WebSearch | `decisions/websearch_per_intent_tier.md` |
| Memory, Consolidation, review pass | `docs/05_building_blocks/memory/README.md` (§5.6 review, §2.7 expiry), `decisions/standing_directives.md`, `decisions/directive_applicability_gate.md`, `docs/10_rfcs/MEMORY_FACT_CONFIRMATION_RFC.md`, `docs/10_rfcs/FACT_LIFECYCLE_RFC.md` |
| FactProfiler (internal, never delegated; `agents/fact_profiler_agent.py`, pinned Claude, no fallback) | `docs/10_rfcs/FACT_PROFILE_RFC.md` §4 |
| EmailCard (internal, never delegated; `agents/email_card_agent.py`, pinned Gemini Flash-Lite, no fallback, no prompt_content) | alek-ops RFC draft; public doc: `docs/05_building_blocks/email/ENGINEERING.md` § Flows, Cards |
| EmailSearch, EmailClassification | `docs/05_building_blocks/email/ENGINEERING.md` |
| Drive model agents (reader, triage, profiler, passages), DriveTranscriber | `docs/05_building_blocks/user_drive/README.md` §4.16, §4.17, §4.23; `decisions/drive_model_extractor_agents.md`, `decisions/drive_model_outage_defers_model_work.md` |
| Drive (`DriveAgent`), FileManagement | `docs/10_rfcs/DRIVE_SPECIALIST_RFC.md`, `decisions/drive_specialist.md`, `docs/05_building_blocks/user_drive/README.md` §6.7, `docs/05_building_blocks/file_storage/README.md` § Flows (open_file, delete_file, send_file_to_user), `decisions/drive_content_write_gate.md`, `decisions/drive_open_bound.md`, `docs/10_rfcs/DRIVE_FILE_NOTES_RFC.md` |
| ExternalTask (`external_task_agent.py`), the task specialist | `docs/05_building_blocks/external_task_queue/README.md`, `docs/10_rfcs/EXTERNAL_TASK_QUEUE_RFC.md` §5.3, `decisions/external_task_specialist.md` |
| Projects (`projects_agent.py`), the projects specialist (internal `manage_project`) | `docs/05_building_blocks/project_channels/ENGINEERING.md` § 8, `docs/10_rfcs/PROJECT_CHANNELS_RFC.md` §5.6 |
| DocPlanner, DocGenerator, PdfGenerator, HtmlPageGenerator | `docs/05_building_blocks/document_generation/README.md`, `decisions/html_page_grok_default.md` |
| Notes / Self-Reminders | `docs/10_rfcs/PROACTIVE_SELF_REMINDERS_RFC.md`, `decisions/reminder_rrule_schedules.md`, `docs/10_rfcs/AGENT_WORKSPACE_RFC.md` §8.3 |
| Tasks | `docs/05_building_blocks/personal_tasks/README.md` |
| DeepResearch | `docs/10_rfcs/DEEP_RESEARCH_RFC.md`, `decisions/deep_research_drive_copy.md` |
| MapsSearch | `docs/10_rfcs/MAPS_SEARCH_RFC.md` |
| Compute | `docs/10_rfcs/COMPUTE_AGENT_RFC.md` |
| ImageGeneration | `docs/10_rfcs/IMAGE_GENERATION_RFC.md`, `decisions/image_edit_multi_reference.md` |
| Lelik, LelikSummarizer, AlekGateway | `docs/10_rfcs/VOICE_COMPANION_RFC.md` (§4.7, §4.8, §4.10, §4.15), `decisions/lelik_send_to_chat.md` |
| InboxSecretary (internal, never delegated; built per call by `composition/inbox_secretary_runner.py`, Gemini Flash at BALANCED, OpenAI Luna ECO fallback, thinking low, no tools) | `docs/05_building_blocks/owner_inbox/README.md` § The inbox secretary, `decisions/inbox_secretary.md` |
| CoachingPlanChecker (internal, never delegated; `agents/coaching_plan_checker_agent.py`, built per check by `composition/coaching_checker_setup.py`; first delivery on `BACKGROUND_EXECUTION`, a redelivery on the project's own execution setting; no fallback inside a run, no tools) | `docs/05_building_blocks/coaching/ENGINEERING.md` § The plan checker and the unit's end |
| CoachingTalkReader (internal, never delegated; `agents/coaching_talk_reader_agent.py`, built per call by `composition/coaching_checker_setup.py`; same call shape as the plan checker, `infrastructure/coaching_one_call.py`) | `docs/05_building_blocks/coaching/ENGINEERING.md` § The plan checker and the unit's end |
| CoachingCallReader (internal, never delegated; `agents/coaching_call_reader_agent.py`, built per call by `composition/coaching_checker_setup.py`; the talk reader's call shape, the first try on `BACKGROUND_EXECUTION` and later ones on the project's setting, but its instruction is a domain text, `domain/coaching_types/learning/call_reading_texts.py` or, for the bricks of a call of the intake, `call_brick_texts.py`, with no Firestore prompt) | the module docstring; `domain/coaching_types/learning/call_marks.py` |

| FactQuerySlots | `docs/10_rfcs/FACT_PROFILE_RFC.md` §5.1. Internal and unregistered, degrades to one semantic list. The memory-search path runs it on `claude-haiku-5-5` with thinking low (knob `FACT_QUERY_SLOTS_MODEL`, Claude-only `fact_query_slots` provider entry); the router path keeps the router's model and no thinking. The LIFE AREAS block is code (the domain registry); the `OUTPUT_FORMAT_FACT_QUERY_SLOTS` token is the P1 head with its `latest` clause and home paragraph rewritten (draft2, measured 2026-11-11) |

### Traps by agent

- **WebSearch:** JSON output is prompt-only (`WEBSEARCH_OUTPUT_FORMAT`); `use_grounding` makes the OpenAI adapter drop
  `text.format`, and there is no `_parse_response`, so malformed JSON never raises. `confidence` is `len(text)/500`.
- **WebSearch `fetch_url`:** its system prompt is the inline `_FALLBACK_FETCH_SYSTEM` (tracked exception, TD-6); the
  wording is tuned and load-bearing, read the comment before editing.
- **Drive model agents** (`drive_reader`/`drive_triage`/`drive_profiler`/`drive_passages`): their `STRATEGIES` entries need
  `fallback: "gemini"` with `fallback_tier: BALANCED`, else the fallback resolves to flash-lite; Gemini is not in
  `allowed_providers`. They run on the indexer only and are built per call by `composition/` runners (services/ cannot
  import agents/).
- **DriveTranscriber** is not a `_call_llm` agent (a Gemini Batch request is not a call): no retry, failover, ledger scope,
  `prompt_content` row or span. The agent builds the request and parses the answer; `DriveTranscriptRunner` submits and bills.
- **Task specialist** (`ExternalTaskAgent`): `internal=True` by design: Smart adds the intent itself, under its own
  gate; an orchestrator with `allowed_intents=None` never sees it. `NO_RETRY_POLICY` (a retry would create the task
  twice). It answers success whenever a tool ran: a failure drops the receipts in the engine's rejection branch. It
  refuses, with no model call, any run whose call chain is not exactly its entry's: itself alone, or on a voice request
  `VOICE_CALL_CHAIN` (Lelik, the Alek gateway) then itself (the coordinator checks no allowlist).
- **Projects specialist** (`ProjectsAgent`): `internal=True`, offered by Smart under `_offer_projects` (owner's
  interactive Slack turn, no call chain, a place from `ProjectManagementService.place`; for the project inbox also a
  voice request through exactly `VOICE_CALL_CHAIN`, a `notify` run, and the primary chat on any platform, without
  proposals off Slack); the agent repeats the gate and reads the place itself. `NO_RETRY_POLICY` (a retry would
  propose twice). Its answer and delivery items come from the tool record, so a cut run still posts what it proposed.
  An inbox item's source and whose words are read from the run's context and the payload's `quoted_owner_words`,
  never from a tool argument.
- **HtmlPageGenerator:** `_call_llm_recitation_aware` retries only on Gemini; a Grok refusal is non-empty text, passes the
  `if not html_code` guard and would be published as the page.
- **Drive specialist:** a `still_running` mutation ends the commission (a later change is `not started`); the status is set
  by code, the model can only lower it. Evals stub drive writes at the `DriveOperations` class
  (`scripts/validation/drive_eval/dry_run_drive.py`), never at `DelegationEngine.dispatch` (the specialist's tools do not
  pass through it). A `drive` provider of `openai` (at any level) moves it to the rejected `gpt-6-luna`.
  `DriveAgent` is `NO_RETRY_POLICY` (a retry would repeat a write).
- **Drive refs are tagged:** the model and the history see `drive:<tag>:<item_id>` (the tag names the connection); a ref
  written before the connections has no tag and answers "search for the file again". Prompt examples use the tagged form.
  Settings (indexing, transcription, primary, searched by default, scope, write folder, rename, disconnect) are
  Cabinet-only (REQ-ARCH-34); no chat tool sets them.
- **Drive policy refusals:** every provider call passes `drive_access_policy.decide` first (outside the scope, no write
  folder, outside the write folder, read-only drive, protected folder, cross-drive move or copy). The refusal is one
  code-built English line returned by the tool layer; relay it, never retry or work around it. A refusal prints no
  path and never says whether the item exists.
- **Drive search reads every searched-by-default drive:** an empty `drives` searches all of them (none flagged: the
  primary); a comma list names some. A note on a whole drive uses `whole_drive_name` (never a file ref; exactly one of
  the two targets).
- **Drive paths are canonical:** every path the specialist prints or receives is `<mount>/<path>` (`Drive/R&D/Tom's plan.docx`);
  an unprefixed path is on the primary; `list_folder("/")` lists the drives. Below the producers (`DriveOperations`, the
  search service, `DriveNoteService`) paths stay connection-relative: never put a mount into stored data. `drive_state`
  carries a `drives` block; the two drive tokens ship by upload with the code (`docs/10_rfcs/MULTI_DRIVE_RFC.md` §11.1).
- **Drive open bound:** a refusal is `REFUSED` and never settled by a later open, and arms no content gate (a page does).
- **FileManagement:** `prefetch_file_ref=False`; `delete_file` on a `drive:` ref is refused (route through
  `work_with_drive_files`).
- **Consolidation:** history restarts per stage (Stage 1, 2a, 2b), so Stage 2b cannot see Stage 1.
- **Consolidation `expiry`:** the schema is the module constant `_EXPIRY_SCHEMA`, never read through `self` (tests call
  `_get_tool_declarations` unbound); a new field or example must land in the token and the code schema together
  (`test_consolidation_vocabulary.py`, `test_consolidation_expiry_prompt.py`).
- **Consolidation time:** use `domain/local_time.local_stamp` and `_message_time`; never format a time inline.
- **Echo-trap exception:** `Domain_Scope.memory_review_reply` in `CONSOLIDATION_POLICIES` is the one definition; other
  lines refer to it, do not restate it in a token.
- **ImageGeneration:** `NO_RETRY_POLICY` and `max_retries=0` on the adapter's client: a transient 5xx after xAI rendered
  (and billed) must not trigger a second paid render. `edit_image` takes `context_schemas["image_refs"]` (array), not `file_ref`.
- **Lelik `execute()`** must not catch `originate_call` failures: the webhook's own except deletes the ticket and releases
  the one-call marker; swallowing strands both.
- **LelikSummarizer** is not manifest-registered: its ECO tier is pinned in `domain/user.py::_DEFAULT_AGENT_TIERS`
  because `test_every_llm_agent_has_a_default_tier` cannot see it. Its provider has no fallback by decision.
- **AlekGateway:** routes to the Router (not Smart) so `enrich_context` runs; Smart reads only
  `context["current_message_parts"]`, so the commission goes there; cancel `response_summary_task` (nothing writes history
  on this path); `NO_RETRY_POLICY`.
- **Router:** the triage prompt is cached on the instance (`_cached_triage_prompt`), so a token change reaches a live
  router only after its rebuild or a user cache reset.
- **`intent_remap` only works where the caller passes it to the engine:** Quick and Lelik do
  (`descriptor.intent_remap`); Smart passes none, so a remap set on `SMART_RESPONSE` is never applied.
- **Notes / self-reminders:** the 60-note cap is `FirestoreAgentNoteAdapter.create_note` (read the active notes, then
  write: not atomic) and it raises `ValueError`; the write tool's handler (`NotesAgent._write_handler`) turns it into a
  tool error the model reads and a refused line of the answer. The soft alert at 50 is a hint in the tool result and a
  suffix of the created line. The answer to the orchestrator is composed from the run's record of writes, never from
  the model's prose; a run with a stored write answers success even when the engine raises after it. `NO_RETRY_POLICY`
  (a retry would repeat the writes). The loop stops `deadline_margin_s` before the hard timeout (or the caller's run
  deadline) and answers from the record; a write still running then is reported as unknown, never as not done.
- **Tasks:** a run that already holds tool results never ends as a timeout: the final tool-less turn answers from them,
  because the orchestrator could repeat a write it never saw succeed (`TasksAgent` module docstring).
- **Document generators:** `DocGeneratorAgent.execute` strips the delegation timestamp from `payload["query"]`
  (`strip_delegation_timestamp`); without it the JSON spec does not parse and every DOCX fails. `SandboxUnavailable` /
  `SandboxMisconfigured` end the run and never enter the model's repair loop. All four generators are
  `NO_RETRY_POLICY` on purpose; the manifest `dispatch_deadline_s` of each stays above its agent timeout.
- **Deep research runner:** `ClaudeDeepResearchRunnerAgent` takes `adaptive_thinking` (composition passes
  `ClaudeAdapter.takes_adaptive_thinking`) as a required argument, never copied here; the bill prices
  `prompt_tokens` and `completion_tokens` separately.
- **MapsSearch** is `internal=True` and runs only through `SEARCH_WEB_MAPS_FANOUT` on a `search_web` call. The routing
  lever is the fan-out declaration, not the intent description.

## Drive — Logs

`make fetch-logs`, then `grep '\[DriveAgent\]\|\[DriveOperations\]\|\[DriveSearch\]' alek_debug.log`:

- One `[DriveAgent] user=<8> status=<status> model=<model> ops=<op>:<class>,… turns=N ms=…` line per commission;
  `model=` is the model that ran (from the execution's billing ledger, models joined by `+`; a cross-provider failover is
  the `llm_fallback claude→openai` WARNING). `prompt_content` records the model and provider that served (the fallback's after a failover).
  Failovers per agent: `grep 'llm_fallback\|llm_no_fallback\|llm_both_open' alek_debug.log | grep 'agent=drive'`; every such line
  and `provider_breaker_open provider=<p> agent=<tripping agent>` carry `agent=<type>` and `<from>→<to>` in the message text.
- One `[DriveOperations] <op>: <ref or folder>` line per operation; `opened: <ref> chars=<n>` per whole-file open (before
  the bound), then `open refused: <ref> chars=… passages=… truncated=…`, `open cut: <ref> chars=… kept=… extent=…`, or
  for a PDF or image `opened vision: <ref> mime=… bytes=… pages=…`.
- One `[DriveSearch] user=<8> status=… mode=excerpts|excerpt_range scope=… files=… repeated=… no_text=…` line per
  passages call (counts, no text), next to the search's `mode=query|filter` line.
- A turn-cap exit: `ERROR [DriveAgent] user=<8> hit the turn limit (6) without a report; tools per turn: …`.
- A change refused after passages were read: INFO `[DriveAgent] <kind> refused: passages were read in step N of this run`.
- Indexer lines (`[DriveIndex]`, model agents): `make fetch-logs-indexer`. More: `docs/05_building_blocks/user_drive/README.md` §7.

## Orchestration Patterns

- **AgentDescriptor** (`agent_registry.py`; instances in `agent_manifest.py`) — one per agent. Parts: (A) `capabilities`
  (`internal=True` hides it from LLM tool declarations); (B) `requirements`: `allowed_intents` (`None` = all non-internal)
  and `intent_remap`; (C) `context_schemas`: per-intent typed param contracts. `eager` (default True) creates the agent in
  `ensure_agents_for_user()`, `eager=False` on first delegation via `AgentFactoryPort.create_agent_on_demand()`.
  Specialists register via `ALL_DESCRIPTORS` in `build_application_graph`; orchestrators set a class-level `_descriptor`
  (the coordinator never routes TO them via the registry). Registry rule: an explicit `allowed_intents` may name an
  internal intent for that caller only (Lelik names `ask_alek`; `decisions/allowlist_names_internal_intent.md`).
  Building block: `docs/05_building_blocks/specialist_agents/README.md`.
- **Every field a `capability_descriptions` prose names in `payload: {…}` / `context={…}` must be declared in
  `context_schemas`:** `context` is generated from the schemas only, and an undeclared key the prose asks for caused
  64k-token whitespace runaways on OpenAI (`test_manifest_prose_matches_tool_schema.py`,
  `decisions/delegate_tool_contract_and_strict.md`).
- **Intent** — typed string constants (`class Intent` in `agent_manifest.py`). Import `Intent.X`, never a raw string.
- **Specialist delegation** — the LLM has one tool, `delegate_to_specialist(intent, query, context?)`, which works as
  commissioning: the LLM matches purpose to the manifest `capability_descriptions`. Intent names must reflect the
  operation being commissioned (the name is the primary matching signal). `query` is natural language, self-contained and
  goal-oriented — never JSON; structured inputs go in `context` (fields declared in `context_schemas`).
- **Sync/async is the manifest's.** `handle_delegation` dispatches by `manifest.capabilities[intent]` only; the per-call
  `mode` argument is gone and ignored (`decisions/delegate_mode_parameter_removed.md`).
- **DelegationEngine** (`src/infrastructure/delegation_engine.py`) owns the multi-turn loop, tool dispatch via
  AgentCoordinator, memory-first parallel execution and history via `build_tool_turn()`. It does not own LLM parameters
  (the agent builds `LLMRequest`) or response parsing. `dispatch()` is public for a caller with no loop of its own
  (Lelik). Fan-out: `FanoutSpec` on the descriptor. Details: `docs/05_building_blocks/specialist_agents/README.md`.
- **Pass `context=message.context` whole** to `engine.execute` and to any downstream message. Rebuilding the context
  loses `origin_channel_id`, `session_id` and `_call_chain`, and an agent that does so silently resets the cycle guard
  (that was `notes_agent`'s bug). `AgentCoordinator._refuse_if_looping` refuses re-entering an agent in `_call_chain`;
  `MAX_DELEGATION_DEPTH=8` (`decisions/delegation_cycle_guard.md`). Lelik seeds `_call_chain=[lelik_agent]`.
- **Local tools** (`local_tools`: `use_skill`, `propose_memory_facts`, `workspace`) are built per execution and never
  stored on the agent (concurrent executions, provider rotation); their builders live in `src/infrastructure/`, since
  REQ-ARCH-24 forbids an agent importing a sibling `agents/` module.
- **Terminal tool `deliver_response`** (Smart, Quick) is live and provider-dependent (Grok: synthesized function
  with `_RESPONSE_SCHEMA`; Claude with schema + tools: `deliver_response(response: string)`; Gemini/OpenAI: native JSON).
  It is NOT vestigial: TD-3 is closed as invalid, do not "clean up" the machinery
  (`decisions/claude_deliver_response_string_tool.md`). Failure semantics (`empty_answer`) and the log greps are in that
  decision.
- **A terminal tool can arrive with real work in the same batch:** the engine must dispatch every co-emitted
  non-terminal call and fold its `delivery_items`/`history_context` before returning the terminal answer; for Smart a
  refused one holds the reply back for one repair round (`decisions/terminal_tool_co_emitted_calls.md`).
- **Provider blocks are 200s, not exceptions** (`LLMResponse.finish_reason`). Single-shot generation agents use
  `_call_llm_recitation_aware()`; **never in delegation loops** (the directive assumes the last user message is the
  whole assignment). Only `GeminiAdapter` maps the reason (`decisions/gemini_finish_reason_surfaced.md`).
- **Transcript integrity — one delegation transcript = one provider.** `_call_llm` fails over across providers only when
  `request.messages` is not provider-locked (no `tool_call`/`tool_response` part, no `raw_content`); once locked it retries
  the same provider and otherwise raises `TranscriptLockedError`, never a mixed transcript
  (`decisions/transcript_integrity_one_provider.md`).
- **Native-format declaration — one provider's, never carried across.** Smart (per attempt, so a rotation re-declares), Quick,
  and DomainResearcher set `context[NATIVE_FORMATS_KEY] = to_plain(provider.native_formats(model))` on a COPY of the
  context handed to the engine, always overwriting. `AgentCoordinator` drops the key from every specialist message and every
  Cloud Task body except for `NATIVE_OPENING_INTENTS`; the drive specialist hands the key it received to its open calls
  unchanged (EXTERNAL_FILES_RFC §4.3).
- **Cross-provider execution retry (provider rotation) — Smart.** `SmartResponseAgent.execute()` catches
  `TranscriptLockedError` and rotates: rebuilds the run on the next `allowed_provider` at the same tier
  (`resolve_next_provider`, `next_provider_override`), only then falls to the Quick rung. `_run` re-raises the lock,
  `execute` owns the loop. **Read `decisions/cross_provider_execution_retry.md` before touching
  `smart_response_agent.execute` / `_run` / `resolve_next_provider` / `next_provider_override`.**

## Traps from the root CLAUDE.md

- **Token accounting is per execution:** usage goes into the `TokenLedger` of `_execution_billing_scope()` (a `ContextVar`),
  never onto the instance (per-user singletons, `asyncio.gather` fan-out); its `reset(token)` is load-bearing (`decisions/billing_execution_scoped_ledger.md`). The ContextVar and `ledger_scope` live in `domain/billing.py`; embeddings land on the same ledger (`decisions/billing_embeddings.md`).
- **Consolidator input:** model parts serialize as `p.text`, never `p.full_text` (verbose + web search context); user parts as
  `p.consolidation_text or p.text` (`domain/consolidation_serialization.py`).
- **Time:** `include_datetime=False` by default; time reaches the model via `_inject_timestamps()` in user messages and a UTC
  prefix on delegation queries. A date in the system prompt changes the cached static prefix.
- **Large static payloads** (a triage batch, a corpus) go through `extra_static_blocks` on `build_for_agent()`, never into the
  user message (pollutes history, bypasses caching; `docs/05_building_blocks/prompts/README.md`).
- **Drive notes:** Smart has no note tool; a note's words go in the `work_with_drive_files` query, never in `file_contents`.
- **The voice allowlist is enforced in `LelikAgent.delegate_outcome`** (`permitted_intents(mode)`), not in `DelegationEngine`;
  `/voice/delegate` treats a failed call-mode lookup as the Lelik call (`_call_mode`, `voice_control_plane_app.py`), so it
  gets the Lelik allowlist.
- **A new path that runs a model on a project session needs a row in `tests/unit/test_project_run_kinds.py`:** the test scans
  `src/` for such paths and fails on an unclassified one.
