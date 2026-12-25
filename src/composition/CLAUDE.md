# Composition — traps

- **A new subsystem gets one `*_setup.py` returning one frozen bundle; a service is built where its bundle is built;
  nothing is attached after construction** (the named exceptions are listed in
  `tests/unit/architecture/late_wiring_calls_allowlist.txt` as `permanent`).
- **Five helpers stay private in `application_graph.py`** (`_build_coordinator`, `_build_generation_registries`,
  `_build_slack`, `_build_worker_handler`, `_build_telegram`): tests patch those names there and the allowlists key on the
  path, so moving one breaks them. `coordinator.set_agent_factory` stays in `build_application_graph` (the one real cycle).
- **Agents get their runtime through `BaseAgent.bind_runtime(AgentRuntime)`,** never by writing `_quota_service` /
  `_prompt_content_store` on an instance; the factory takes `AgentServices`, not a dict.
- **A new `/worker` task is a runner in `services/` (a `WorkerTask`), registered in `build_worker_tasks` (`worker_setup.py`);**
  `DisabledTask` stands in only where an absent feature's honest answer is a refusal.

- **MCP tool schema: accept liberally, advertise strictly.** FastMCP builds the schema from type hints and validates with
  pydantic: `Optional[T]` emits `anyOf:[T,null]`, and any advertised constraint turns bad input into an `isError` round-trip.
  Optionality through defaults, a `description` per param, constraints in `BeforeValidator` normalizers (`domain/mcp.py`).
- **claude.ai caches `tools/list` at registration:** an MCP schema change needs the connector removed and re-added
  (`decisions/mcp_tool_schema_liberal_input.md`).
- **MCP endpoints sit at the server root**, routed by the plain ASGI dispatcher in `src/web/mcp_dispatcher.py`, never a Starlette `Mount`
  (it strips the prefix). `main.py` swallows MCP build errors, so anything that must fail closed is checked in `build_application_graph`.
- **Every eviction goes through `UserAgentFactory._evict_user`** (it takes no lock and advances the user's generation; the
  locked build redoes a build an eviction overtook). A new eviction path that pops `_cache` directly reopens P15-S1b.
- **A lazy agent is found by the descriptor's `agent_type`:** it must equal its `UserAgentFactory._LAZY_BUILDERS` key
  (and `_LAZY_AGENT_IDS`), else `create_agent_on_demand` logs "No lazy builder" and the delegation fails at routing.
- **A new eager agent joins `UserAgentFactory._EAGER_AGENT_KEYS`:** `_evict_user` unregisters only the keys listed
  there, so a missing one stays registered after a cache reset and serves the old config.
- **Language readers never depend on the writer:** `language_setup.Languages` (UI strings, resolver) is built before the
  agents; `LanguagePreferenceService` (the writer) is built with them. A reader takes `Languages`, never the writer.
- **A new companion type** needs a tier entry and rows in `_EXTRACTORS` and `_TIMEOUTS_MS`
  (`companion_extractor_runner.py`); a missing row fails at the first extraction.
- **Long-turn collaborators default to `None` and a missing one silently turns the feature off:**
  `ConversationHandler(long_turn_service=...)` and `UserAgentFactory(long_turn_registry=...)` are passed from
  `agents_setup.py`; a new construction path that omits them runs every turn without a notice, registry or cancel.
- **Deadlines derived from `NOTIFICATION_SLA` are injected here** (services cannot import `infrastructure/`):
  `RemindersService(dispatch_deadline_s=...)`. Unset, it falls back to the Cloud Tasks default (600 s), shorter than a
  reminder turn, which cuts and retries the whole turn.
- **A web call exists only when `build_voice_media_room` (`main.py`) gets `CLOUDFLARE_SFU_APP_ID`,
  `CLOUDFLARE_SFU_APP_SECRET` and `VOICE_RELAY_STREAM_URL` together;** with any missing the web-call blueprint is
  skipped without an error and the phone path runs alone.
- **Sandbox caller sets are `:`-separated and disjoint** (`sandbox_callers.py`; a comma or a shared caller raises, and on
  Cloud Run an empty group raises too): one identity in two groups would reach both services.
- **MCP DNS-rebinding protection must name the public host** (`mcp_setup.build_transport_security`, from the resource
  URI): FastMCP's default allowlist is loopback only and rejects every real request with "Invalid Host header".
- **A model setting nobody reads is no setting:** a new reader of `agent_thinking` adds its agent type to
  `THINKING_AGENTS` in `built_in_config.py`, and an agent type resolved without a user's settings goes in
  `NOT_USER_RESOLVED` / `NOT_PINNABLE` (the member lists name what the wiring reads).
- **Under the playbook pilot only a type in `OWN_CARDS_ONLY` keeps its type SKILL.md** (`playbook_skill_source` in
  `playbook_pilot_setup.py`): any other type gets no skill text, so its SKILL.md is dead text. Joining the list also
  restricts the type to its own moment cards (`moment_cut.py`).
- **The drive transcriber reads `GeminiAdapter.MODEL_TIERS[BALANCED]`** (`drive_model_setup.py`): a BALANCED model switch
  moves transcription with it.
- **The language packs are read once, before the graph** (`language_pack_start.py`, awaited by `main()`): a store with no
  loadable version of a language `vocabulary.yaml` declares refuses the start, and a graph built without `packs` takes the
  folder's silently, so a new entry point that builds the graph passes them.
