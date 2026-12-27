<!-- living-doc
covers:
  src/agents/core/
  src/infrastructure/delegation_engine.py
  src/infrastructure/task_execution_resolver.py
  src/infrastructure/owner_only_tools.py
  src/domain/task_complexity.py
  src/domain/complexity_settings.py
  src/domain/tone.py
-->
# Smart Orchestrator: engineering map

The human page for this block is [README.md](README.md) next to this file.

## Purpose

This block is the front door of a chat turn. `RouterAgent` reads the turn, classifies what kind of task it is
(`TaskComplexity`) and the user's tone, starts the memory prefetch, loads the active reminders and hands everything to
`SmartResponseAgent`. The Smart agent then runs the delegation loop (`DelegationEngine`) with an execution context
(provider, model, tier, thinking effort) that `TaskExecutionResolver` derives from the classification and from the
user's own overrides. The router decides *what kind of task*; the resolver decides *how to run it*; neither knows the
other's internals. The router is the main chat's front door only: a project channel's owner turn goes straight to Smart
(Flow 6), since its model is the project's own and its memory search and reminders list belong to the main chat.

Quick is the other orchestrator in the block. It receives no routed traffic: `RouterAgent._apply_routing_rules`
always returns the Smart agent. Quick runs only as the emergency fallback when Smart fails and as the formatter of
background notifications (see Flows). The voice companion's one-call web lookup belongs to
[web and maps search](../web_and_maps_search/README.md), not to this block.

What it is not: it does not choose specialists (the orchestrating LLM does, through the registry, see
[specialist_agents](../specialist_agents/README.md)), it does not own the specialists' behaviour
and it does not own provider and model tables
([model_providers](../model_providers/README.md)).

## Owned data

The block stores nothing. It reads the models group and the chat history window of the user's resolved configuration
and produces these message-context keys.

**Read from the user's resolved configuration** (`EffectiveConfig`, USER → ACCOUNT → SYSTEM → built-in;
`docs/10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md` §5 S4): Smart's tier, thinking effort and provider override per
`TaskComplexity` (`EffectiveConfig.complexity_settings`, stored in `complexity_settings_overrides` as a sparse
`ComplexitySettings` per complexity: a level may set one field and inherit the others), the tier, provider, model pin
and thinking effort per agent type (`agent_tiers`, `agent_providers`, `model_overrides`, `agent_thinking`; built-ins
`_DEFAULT_AGENT_TIERS` and the strategy). Every `TaskComplexity` has an entry in `DEFAULT_COMPLEXITY_SETTINGS`.
There is no global provider preference and no per-complexity intent remap (a stored value of either is
ignored on load).

These are read from the resolution the user's agents took when they were built (`UserAgentFactory`). An edit from the
administration area evicts the affected users' snapshots, so it reaches Smart on the next turn; a Firestore edit made
outside it reaches Smart on the first turn after the snapshot passes its maximum age (one hour from its build), or
at once after `$admin_cache_reset` as a command (see Invariants). A blank `tier`, `thinking_effort` or `provider_override` is coerced to `None` (`ComplexitySettings`
validators), so a blank console field inherits.

**The chat history window** (`chat_history_window`, SYSTEM-only, memory and context group of
`src/domain/setting_registry.py`): how many of the session's latest messages Smart and Quick send with an ordinary
turn (`_load_conversation_context` of each). Unset, its built-in, it sends the whole session: the session itself is cut
at the consolidation threshold, so every message not yet handed to consolidation stays in view
(`decisions/chat_history_window_whole_session.md`). A value N sends the last N. Inside what is sent,
`_apply_history_tier` still sends the model turns older than `history_recent_full_turns` as their summaries. The
factory reads it with the rest of the resolved configuration (`EffectiveConfig.chat_history_window`) and passes it to
both agents; a SYSTEM edit evicts every snapshot. A project turn (`history_window = "full"`) ignores it.

**Written by the router into the routed message's context** (`RouterAgent.execute`): `classification` (the raw triage
dict), `routing` (`RoutingMetadata.to_dict()`), `task_complexity` (the enum's string value, so it survives a Cloud
Tasks hop), `enriched_context` (the prefetched facts, as a dict), `agent_notes` (active reminders, one dict per note,
`RouterAgent._note_context`), `routed_by`.

`RoutingMetadata` (`src/domain/agent.py`) is built from the triage dict by `src/domain/tone.py::build_routing_metadata`.

## Flows

### 1. Routed chat turn

1. `ConversationHandler` sends the message to `router_agent_{user_id}` (a bound channel skips the router and delegates
   straight to the bound intent; a project channel's owner turn skips it too and goes to `smart_response_agent_{user_id}`,
   Flow 6).
2. `RouterAgent.execute` loads the last `RouterAgentConfig.context_window` messages and starts the memory prefetch
   (`RouterAgent._start_prefetch`): the slots agent (`FactQuerySlotsAgent.query_for_messages`, `path="router"`) reads
   the same messages as triage, in parallel with it (`FACT_PROFILE_RFC` §5.4).
3. Triage (`RouterAgent._classify_with_llm`): one JSON call on the router's own context (tier from
   `_DEFAULT_AGENT_TIERS["router"]`, provider from `AgentProviderStrategy.STRATEGIES["router"]`), prompt from `PromptBuilderPort.build_for_agent(agent_type="router")`, schema
   `RouterAgent.TRIAGE_RESPONSE_SCHEMA`, text parts only (an image would make the model answer instead of classify).
   The triage dict also carries `search_intent`, read in step 6.
4. `build_routing_metadata` turns the dict into `RoutingMetadata`. An unknown or empty complexity becomes
   `simple_analytics` (`src/domain/tone.py::_safe_complexity`, mirrored by `src/domain/agent.py::_coerce_task_complexity`).
5. Vision override: a native binary image in the current message forces `deep_reasoning`. A `file_data` entry that
   has only a storage `ref` and a non-image type is a file label, not vision.
6. Prefetch gate: `search_intent == "none"` cancels the prefetch; any other value (a missing one reads as `"topic"`)
   awaits it (`RouterAgent._finish_prefetch`: scored search of the slots query, minus the biographical baseline,
   ordered for the turn's moment, capped at the user's semantic search limit). The moment
   (`RouterAgent._prefetch_moment`, `MEMORY_SEARCH_RANKING_RFC.md`) is the turn's text, the messages triage read less
   the newest as finished turns, and the user's `memory_search_subject_confidence` (`subject_confidence`, passed by the
   factory like `prefetch_limit`); a turn without text has none. Any failure returns no facts and the turn goes on; a
   failed ranking alone returns the search's own order.
7. Active reminders come from `AgentNotePort.list_active_notes`; a failure is logged and the list is empty.
8. The routed message goes to the Smart agent through `AgentCoordinator.route_message`.

If the router has no LLM, or the triage call raises, `RouterAgent._classify_request_with_fallback` uses the keyword
classifier `RouterAgent._classify_request`: the dict has no `metadata`, so `build_routing_metadata` derives
`small_talk` (simple phrase) or `simple_analytics` (everything else) and the tone `friendly`.

### 2. Resolving the execution context

1. `SmartResponseAgent.execute` calls `_resolve_effective`, once per call, with no mutation of `self`
   (`decisions/per_call_execution_context.md`). Priority: an `ExecutionOverride` object already in
   `message.context["execution_override"]`, else a run's own or the project's setting (§ 6), else
   `TaskExecutionResolver.resolve` on `context["task_complexity"]`, else the agent's own context.
2. `TaskExecutionResolver.resolve` parses the string (an invalid one logs `invalid_task_complexity` and returns
   `None`), takes `config.complexity_settings(complexity)`, and asks
   `AgentContextBuilder.resolve_for_task` to build the context for `settings.tier`, with
   `settings.provider_override` winning over the per-agent provider (`decisions/two_layer_provider_override.md`).
3. Thinking effort: `message.context["thinking_effort"]`, else the override's `thinking_effort` when it is not `None`,
   else `agent_thinking["smart"]`.
4. `SmartResponseAgent._run` runs `DelegationEngine.execute` with that context for every turn of the loop.

Background work reaches step 1 without the router: `UserNotificationService.notify` and the reminder and daily email
review tasks put `task_complexity` into the context themselves, and reminders address the
Smart agent directly (`src/services/execute_reminder_task.py`).

### 3. The delegation loop

`DelegationEngine.execute` (Quick and Smart share it; Lelik and bound agents use it or `dispatch`):

1. The orchestrating LLM sees one delegation tool, `delegate_to_specialist` (`DELEGATE_TOOL_NAME`), with an intent
   argument, the terminal tool `deliver_response`, and, for Smart, local tools (skills, workspace, memory proposals;
   `SmartResponseAgent._run`). The intents offered are `AgentCoordinator.available_intents_for(descriptor, user_id)`:
   `AgentRegistry.get_available_intents_for(descriptor)` (every non-internal intent when `allowed_intents is None`,
   Quick and Smart both) minus the intents turned off on the user's profile. When that removed one, the tool
   declaration ends with a sentence saying the intents missing from the list are turned off; when it removed all of
   them, the list reads "none: every specialist is turned off for this user" and the tool is still declared
   (`src/domain/intent_access_texts.py`). Smart adds two internal intents
   itself. The projects specialist's `manage_project` only on the owner's own interactive Slack turn with no call chain,
   in his project's channel or in a place `ProjectManagementService.place` accepts (an unbound channel that passes every
   BIND check, or his primary chat; a failed read offers nothing), and, for the project inbox, decided first, on the
   owner's request in a voice call (`_entry_chain_holds`), in a run `notify` started with no call chain, and in his
   primary chat on any platform, `_offer_projects`
   (`docs/05_building_blocks/project_channels/ENGINEERING.md` § 8, § 12). The place is read once per turn, before the
   prompt (`_chat_place`), because in the owner's primary chat and on a call Smart's prompt also carries the board of
   his open projects after the cache marker, next to the reminders (`_place_and_board`, `open_projects`; § 12, item 8
   there). The task specialist's `work_with_external_tasks`, only on the owner's own interactive turn, the owner's
   request in a voice call (reached through Lelik and the Alek gateway, `VOICE_CALL_CHAIN` in
   `src/infrastructure/agent_manifest.py`) or a run of one of the owner's reminders (`task_entry`,
   `src/domain/external_task_entry.py`), never when Smart is reached by any other delegation, and only for a user with
   the external task queue switched on
   (`docs/05_building_blocks/external_task_queue/README.md`). A project run (project mode with a loaded project) drops
   the run-type part of both gates and offers each intent whenever the user has it (the projects service wired; the
   queue flag on): the tool list is part of the generation's one cached prefix (step 5 of the project-mode list below),
   and both specialists repeat the entry gate in code and refuse any other run.
2. All tool calls of one turn run in a single `asyncio.gather` (`DelegationEngine._execute_tool_calls`). There is no
   memory-first ordering; a specialist that needs another's result is called in a later turn.
3. `DelegationEngine.dispatch` applies `intent_remap`, then `intent_fanout`, then the coordinator. Both descriptors have
   an empty remap and the same fan-out: `search_web` also dispatches `maps_query` in parallel
   (`src/infrastructure/agent_manifest.py::SEARCH_WEB_MAPS_FANOUT`). The merged tool result labels each section. The
   reconciliation hint ("Two specialists answered …") is added only when every dispatched specialist produced a
   section; a secondary that failed, timed out or returned nothing gets a `Tool note:` line saying it did not answer
   and that this says nothing about what was asked. The first intent is primary: its failure is shown to the LLM, and
   when it timed out the hint is dropped. A turned-off primary dispatches nothing; a turned-off secondary is dropped
   before dispatch, and with none left the primary runs as a plain single dispatch.
4. A failed single delegation returns `Tool note: ...` to the LLM so it can correct its input; a refusal for a turned-off
   intent returns `Tool error: <intent> is turned off for this user; ...` without that line, since retrying cannot
   help (`CONFIG_OVERRIDE_HIERARCHY_RFC.md` §3.4). A specialist that timed out (`AgentStatus.TIMEOUT`) returns a
   `Tool error:` saying its result is unknown — not empty, and for a change not known either way — with no retry
   instruction: each orchestrator's own protocol decides retries. A call to a name the engine never declared returns
   `Tool error: unknown tool '<name>'` with the declared tools; when the name is an intent this caller's delegate tool
   offers (Smart passes its offered set), it also says to call `delegate_to_specialist` with that intent. An intent
   that exists but was not offered gets no such line, so the error never widens the offer
   (`DelegationEngine._unknown_tool`). Delegate arguments the model puts beside
   `intent`/`query` move into `context` when the intent declares them in its `context_schemas`; a context copy wins,
   undeclared keys are dropped and logged by name. The loop is bounded by
   `QUICK.max_delegation_turns` / `SMART.max_delegation_turns` (`src/infrastructure/agent_config.py`); under a turn
   clock Smart is bounded by `clock.max_loop_turns` instead (`src/domain/turn_clock.py`). Exhausting the turns returns
   `DelegationResult(failed=True)`; both agents turn that into `TURN_CAP_ERROR`.
5. A turn that calls `deliver_response` ends the loop. Calls emitted beside it are still dispatched, their results are
   not read when all of them went through. When one is refused or fails, Smart's reply is held back once per run
   (`repair_refused_siblings`): the round goes into history as a normal tool turn, the `deliver_response` call answered
   by a `Tool note:` that the reply was not sent, and the model fixes what the results say and replies again; a second
   refusal returns the reply as it came. Only Claude and Grok reach this branch (the reply is a tool there). The
   returned round's siblings and their results travel in `DelegationResult.terminal_round`, which Smart adds to a
   project turn's `tool_activity`, never to `messages` (`decisions/terminal_tool_co_emitted_calls.md`). The wrap-up
   call dispatches the calls sent beside its answer (a terminal call's siblings, or calls beside a text answer) the
   same way, with no repair round, and keeps them in `terminal_round`; one with neither answer dispatches nothing.
   Both dispatches are bounded by the turn clock; a call still running at the bound is recorded as not confirmed. Once
   a reply was held, it is the turn's answer of last resort: a repair round that raises (a transcript lock included),
   reaches the turn cap or ends with no answer returns the held draft, so Smart never rotates or falls back after it.
6. `DelegationResult.last_input_tokens` is the input size of the loop's last model call, every input leg (uncached
   input plus cache read plus cache creation), on every way the loop ends; None when that call reported no usage. In a
   project turn Smart puts it on the response metadata (`LAST_PROMPT_TOKENS_METADATA_KEY`), the stored turn keeps it,
   and the fold's ceiling trigger compares it with `PROJECT_FOLD_CEILING_TOKENS` (`PROJECT_CHANNELS_RFC.md` §5.5).

### 4. Quick: fallback and notifications

- Fallback: `ConversationHandler._route_with_fallback` calls `AgentFallbackService.try_quick_fallback` when the routed
  turn did not succeed (and a long turn has not passed its mark). Quick gets the user's text plus a `fallback_note`
  so it apologises in the user's language; if Quick fails too, the caller gets a static apology.
- Notifications: `UserNotificationService.notify` addresses `quick_response_agent_{user_id}` unless
  `agent_id_override` names another agent.
- Quick's context is the fixed one `AgentContextBuilder.build("quick", ...)` gives (tier from `_DEFAULT_AGENT_TIERS["quick"]`,
  provider from `AgentProviderStrategy.STRATEGIES["quick"]`), never the complexity-resolved one. Its prompt is `agent_type="quick"`.

### 5. Provider rotation (Smart)

A terminal `TranscriptLockedError` (a provider outage in the middle of a locked tool transcript, after the same-provider
retry) re-runs the whole turn on the next allowed provider at the same tier
(`TaskExecutionResolver.next_provider_override`, `AgentContextBuilder.resolve_next_provider`). When the list is
exhausted the failure goes to the Quick fallback. A run on a setting of its own (§ 6) does not rotate either: it returns
the failure. A long-running turn does not rotate: its budget is one clock
(`decisions/cross_provider_execution_retry.md`).

### 6. A project turn (pinned execution, project prompt layout)

A turn in a project channel (`docs/05_building_blocks/project_channels/ENGINEERING.md`) reaches Smart directly:
`ConversationHandler._handle_message` addresses `smart_response_agent_{user_id}`, not the router (owner decision
2026-12-04). There is no triage (the pinned execution below ignores a complexity), no memory prefetch and no reminders
list; the message keeps the handler's context, the long turn's clock and hard stop, and the attachments as parts. It
carries `history_session_id` (`project:{user}:{slug}`), `history_window = "full"` and `project_execution` (the project's stored
provider, tier and thinking effort) on its context; `session_id` stays the channel's own. A background run into a
project session (`UserNotificationService.notify`: a project reminder, an external-task delivery, a deep-research
notice) sets the same two history keys and also carries `project_execution`, read fresh from the project record (an
unreadable record runs no model). Only the Quick fallback of a failed owner turn runs unpinned. Smart is in project mode when
either history key is set.

1. **Pinned execution.** With no explicit `execution_override`, `SmartResponseAgent._resolve_effective` turns
   `project_execution` into an `ExecutionOverride` with `pinned=True` (`SmartResponseAgent._project_override`), built by
   `AgentContextBuilder.resolve_for_task` through the `smart` strategy entry with `project_cache_lifetime(talk_follows)`. A project
   whose type has a model of its own (`AgentContextBuilder.type_model`, asked at every run) runs on it instead of the tier's;
   the tier, its fallback and a rotation to another provider stay the tier's. The complexity
   resolver is not consulted, and the override's thinking effort beats `context["thinking_effort"]` (an unpinned
   override loses to it). An unreadable setting fails the turn rather than run on another model. A provider rotation
   rebuilds the context with the same lifetime (`AgentContextBuilder.resolve_next_provider`). The pin covers Smart
   only: the Quick fallback of a failed project turn runs on Quick's own fixed context over the project history cut to
   the chat history window (the whole history unless the SYSTEM setting sets a count) and tiered (an open question in
   the RFC, §11). A turn whose project record the handler cannot read never reaches
   Smart or the fallback (`ConversationHandler._unreadable_project_notice`).
   **A run's own setting.** `notify(run_execution=)` puts `run_execution` beside `project_execution` (only there). Smart
   reads it first; one equal to the project's is ignored. Otherwise the run is pinned to it
   (`run_execution_override`: as the project's, with no type model and no cross-provider fallback), never rotates,
   sends the prefix it assembled without claiming the generation's, and returns no request frame. Its only caller is
   the first try of a course's call review (`decisions/course_call_review_on_openai.md`).
2. **History.** `_load_conversation_context` reads `history_session_id or session_id`; with `"full"` it skips the
   chat history window's cut and `_apply_history_tier`, so every stored model turn is sent with its full text. A past turn
   is one user message and one model message whose text is that turn's tool activity followed by its answer: no
   provider tool parts, so rotation between turns keeps working. The history comes in `history_order` (project
   channels ENGINEERING § 2): Smart returns the session's next seq as the history mark
   (`HISTORY_MARK_METADATA_KEY`), which the stored owner turn keeps.
3. **Static prompt.** `ProjectPromptService.load` gives the project block, appended as one `extra_static_blocks` entry
   (the procedure, the owner's `rules.md`, the generation's `state.md` snapshot) followed by `EXTERNAL_REMINDER` (on an
   ordinary turn the reminder is added only when the history holds wrapped content), and the generation's provenance key,
   used as the turn key instead of `draw_turn_key`, so the end of the system prompt is stable for the generation
   (`decisions/project_provenance_key_per_generation.md`). The prompt is built from the profile `smart_project`, not
   `smart`: the same slots without `PROTOCOL_VOICE_PARTNER` and `PROTOCOL_MEMORY_REVIEW_MARKERS` (Lelik's commissions
   and memory-review questions reach the primary chat only) and without `POLICY_NO_OPEN_LOOPS` (the project procedure
   has the bot lead by one decisive question at a time and by settlements put for a yes), plus `PROTOCOL_PROJECT_LEAD`,
   which says the voice's brevity does not cut the method's explanations the procedure asks for. User and account
   overrides are keyed per user and land in it as in `smart`. A missing `smart_project` profile fails the project turn
   (no blueprint `smart_project_agent_v1`): the profile and the token are uploaded before the code that names it
   deploys. **The generation's prefix:** once the tools and the schema are built, Smart hands the candidate frame to
   `ProjectPrefixService.prefix_for` (through `ProjectPromptContext.prefixes`) and sends the frame it returns: the
   generation's stored prefix while its key (generation, block stamp, provider, model, thinking effort, prefix
   version, a digest of the tokens' text, the tools and the schema) matches, so account parts of the system prompt
   (facts, directives, location, skills) stay as the generation's first request read them (project channels
   ENGINEERING § 3). In project mode Smart takes the tokens' text through `build_for_agent(template_out=…)`, and
   passes `degraded` when the facts or the skills could not be read. Without the service (a test's context) the
   built frame is sent as before.
4. **Per-turn parts move into the last user message.** Smart passes `turn_parts_out` to the prompt build, and
   `PromptAssemblyService` returns the per-turn parts in that list instead of after the cache boundary. In project mode
   Smart reads neither `enriched_context` nor `agent_notes` from the context, whoever set them, so the list holds no
   query-specific facts and no active reminders, only the blueprint tail (none in `universal_agent_v1`); the time
   reaches the model as the stamp on the owner's own words (`_inject_timestamps`), since Smart builds its prompt
   without `include_datetime`. Smart renders them as a keyed turn note
   (`project_turn_note_header` + `keyed_header`) appended to the last user message, in memory only; with the playbook
   pilot the header names project_skill alone, without the clause on module procedures quoted since
   (`type_text_only`: the pilot's block never composes a module's text). The anchor is not
   prepended to the owner's text in project mode: it is the first part after the owner's own words, and it, the turn
   note, a run's TurnEvent part, `email_for_triage` (a static block on an ordinary turn), the project inbox's items
   (the handler held them for this owner turn, `PROJECT_INBOX_KEY`; at most `SHOW_MAX`,
   keyed `INBOX_HEADER`, the sender's text in the untrusted wrapper; project channels ENGINEERING § 12), the project's
   awaiting-answers part (every project run, after the inbox part; project channels ENGINEERING § 14), the project's mode in force (read fresh each run and handed to the playbook pilot's contour; the cached block shows the mode as of the generation start), the
   running-jobs note and the tool-result-choice note are marked `turn_local`; a note the delegation engine joins to a
   user message that holds a turn-local part (the chat-since note, the wrap-up note: `_append_user_note`) is marked
   too, and so is, in a project request (`LLMRequest.project_layout`, which Smart sets in project mode), a wrap-up or
   pilot note on a tool-results message; the inbox, an email under review and what arrived meanwhile are marked
   outside text (`third_party`). On an ordinary turn nothing is. In project mode Smart also returns the turn's native
   items when one model served the run (`NATIVE_ITEMS_METADATA_KEY`; project channels ENGINEERING § 2 "Native turn
   history"). The own words are the bytes the
   next turn re-sends from storage (Smart returns their stamp's instant, `USER_MESSAGE_AT_METADATA_KEY`, and the stored
   turn keeps it), so the system prompt and the history up to the previous owner message stay identical between turns
   and the provider cache reads through them; the adapters put a breakpoint on the own words (Claude, OpenAI). On
   OpenAI and Grok only the anchor part is lifted into the developer item; the notes stay user parts. An ordinary turn
   prepends the anchor and marks nothing, as before.
5. **Tools and schema.** One tool list per project generation, whoever runs the request (an owner turn, a background
   run, the keep-alive, a late answer): no gate on the run type changes it. `propose_memory_facts` is not offered.
   `propose_project_text` (`src/infrastructure/project_text_tools.py`; it drafts the turn's project's Brief or
   `rules.md` as a project draft the owner saves, `decisions/project_owner_texts_by_draft.md`) and `draft_skill` (when
   the user has skills) are declared on every project run; a run without the owner (`interactive_delivery` unset)
   serves them with `owner_only_refusal` (`src/infrastructure/owner_only_tools.py`): a `Tool error:` line saying the
   tool works only in a turn the owner is in, nothing stored. `cancel_long_turn` is declared whether or not a long turn
   runs (the running-jobs note stays turn-local; with none running a call finds no job). The internal intents: step 1
   of the loop above. Gates left as they are, being equal across runs: `use_skill` and `draft_skill` follow the user's
   skills (a skills-store failure means none that request), `workspace` the wired service (declared on every run; the workspace's project gate checks folders against the execution's project, which `BaseAgent.process` sets from the context: project channels ENGINEERING § 12 item 9). A system skill scoped by `project_types` is listed only in a run whose project is of one of those types (Smart passes the project's type to `SkillService.list_skills`; the main chat and a project-less run pass none). A project type's own tools come through the `ProjectRunHooks` pair (`project_run_hooks`, the one parameter Smart and `UserAgentFactory` take for the coaching types; project channels ENGINEERING § 17): hook 2 (`project_tools`, from the project's template alone) gives the declarations, appended after the general record tools on every run of the project and never filtered by the host (RFC §5.7 row 2: from the type and template only; a type gives none it cannot serve), and hook 1 (`run_start`, asked after the run's history is read and neutralised and before the pilot's turn, with the project's view and the run: user, owner present, context, the skills whose body that history shows (`visible_skill_names`) and its next `seq`, and `record`, Smart's binding of a record write to the run's call, day and workspace session, None when the run writes no record; and the user's zone, the run's origin, the project's generation and `serial`, `workspace_tools.serialized` over the run's workspace session, which a handler that writes no workspace record is bound through) gives a handler per name, the run's summary lines (each keyed with `wrap_system` at the end of the owner's words), its code signals, its owner-return gap for `pilot.begin`, and a `finish` Smart awaits once however the run ends (in `_run`'s `finally`: a failed prompt build included), with the skills the run's own `use_skill` results showed when the engine returned (`RunEnd`; a failure there is logged and changes nothing). The tool loop runs in the owner's zone (`run_project.run_zone_scope(user_timezone)`), so a tool's reader that dates by the client's day (the coaching `client/` pages) dates as the summary does. Smart names no type: `learner_record` (a Learning project's record tool; project channels ENGINEERING § 16) is Learning's part of the pair (`composition/coaching_setup.learning_run_hooks`), which binds `bind_tutor` only in a run with the owner present and hands the spoken-turn note back as the summary. The project's record tools write with the owner's day in their zone, or with the run context's `RECORD_DAY_KEY` when it carries a day (`project_turn_keys.record_day_of`: a tutor call's review dates its records by the call's day). The response schema is the project variant
   (`_PROJECT_RESPONSE_SCHEMA`: `response_summary` is only a label, the full answer stays in view, and the three turn-note
   keys are required, `minLength` 1; the predicate is `project is not None`, and the project profiles carry the token
   `OUTPUT_FORMAT_JSON_PROJECT`). The reply's note is read from the same parsed object as the reply (`extract_note`),
   scrubbed with the turn's key and returned in the metadata (`TURN_NOTE_METADATA_KEY`); the stored note comes back as a
   turn-local hint part (project channels ENGINEERING, the turn note). An empty reply of a run that may be silent carries its note in
  the failure's metadata, and the note comes back as a part of its own. A type's own answer keys
   (`ProjectRunHooks.answer_fields`; Learning has one) join that schema and add one static block after the project
   block; their values come from the same object and go to the type's `finish` alone (`RunEnd.answers`; project channels
   ENGINEERING § 17). An answer that is an object of the note's and those keys alone is an empty reply
   (`extract_note(silent_keys=)`, logged `outcome=keys_only`), never text to send.
6. **Metadata out.** This turn's tool calls and results as text, the last call's prompt size (step 6 of the loop
   above), the history mark, and the request frame (the generation's prefix frame when the service is wired, else
   `SmartResponseAgent._request_frame`: provider, model, thinking effort, system prompt,
   tools, response schema, generation and its key, and the provider's cache keep-alive interval for the model and
   lifetime), which the handler stores after an owner turn, and `notify` after a background
   turn the talk may go on from, for the fold and the cache keep-alive to resend. When the
   turn showed inbox items, their `Inbox note:` record heads the tool activity (so it heads the stored model message,
   never the own words) and `INBOX_SHOWN_METADATA_KEY` carries the shown ids, which the handler takes once the turn is
   stored.

**Under the playbook pilot** (`PROJECT_PLAYBOOK_PILOT`; `project_channels/ENGINEERING.md` § 13; the knob is read once in
composition, off by default). Smart then holds a `PlaybookPilot` and a project turn differs in four points:
- The prompt profile is `smart_project_pilot`: `PROTOCOL_PROJECT_STANDING_RULES` replaces `PROTOCOL_PROJECT_LEAD`, and
  the project block carries no template skill (the playbook replaces it; an own-cards-only type such as Learning keeps its type text).
- On an owner turn the selector call (`pilot.select`, one call over the `common/` and project-type groups) runs among
  the pre-turn work, before the delegation loop starts; the pilot's `begin` has already recorded the run's code events.
  Smart hands `begin` hook 1's cards as its code signals (`signals=run_start.cards`) and its owner-return gap
  (`return_gap_days=`, None: the knob); no shipped part gives either yet. In a run with a coaching programme
  (`run_start.programme`) it also hands over hook 1's summary (`begin(learning_state=)`), which the ranker reads as
  where the course stands (as hook 1 gave it, not the summary beside the block the turn sends later;
  `project_channels/ENGINEERING.md` § 16, "Learning's hints"); any other run hands none. The mode it hands over is hook 1's (`run_start.mode`) when the
  programme gives one for what is going on in the course now, else the project's stored mode. With `PROJECT_PLAYBOOK_RANKING`
  on, the same step is the chain ranking instead, and it runs at the start of every deciding run, not only an owner turn
  (`PlaybookPilot.rank_run_start`: the run's new pieces derived from its context, each ranked by its own parallel call,
  no selector agent; `project_channels/ENGINEERING.md` § 13, ranked mode); a failure places nothing.
- Placement: each chosen or event-pointed entry's text is placed as a keyed turn-local part after the turn note and
  event header (with `PLACED_ENTRIES_HEADER` in the selector mode; ranked: one Markdown behaviour hints block, event cards
  then ranked cards with their relevance, and no pointer in the turn note or the event header), once per run and never stored; the delegation engine's `result_guidance` hook adds a `guidance` field to a delegated
  specialist's result and returns the notes of bodies not yet placed in the run; the engine appends them as text parts to the user message that carries the batch's tool results (`_append_user_note`), so they ride this run only. Ranked, the same hook also ranks a tool
  result that is a decision input, and points the cards it picks (When line and path) without placing them; the engine runs the hooks of one batch concurrently and under the turn clock (past
  only the hooks still running are cut and their results go back unguided; a hook that finished keeps its guidance).
- In a project whose type's hints stay in the talk (`ProjectRunHooks.hints_stay`), `begin(keeps_hints=)` tells the pilot,
  whose blocks then say that they are the current turn's, and the answer's metadata carries the reply's note
  (`turn_note_render.kept_note`) and every hint the request held (`pilot.turn_hints`), under `TURN_HINTS_METADATA_KEY`, to be
  stored beside the turn (`project_channels/ENGINEERING.md` § 2). The latest note is then no part of the current message
  when the history shows it already (`note_stands_in`).
- In a project whose type writes to its records at the fold (`ProjectRunHooks.writes_at_fold`), the answer to a turn with
  words of the owner's says how they came, as a voice note or typed (`TURN_SPOKEN_METADATA_KEY`), for the stored turn.
- The turn note carries the pointers (the anchor, turn-local, never stored); the workspace tool is declared with the
  read-only `playbook/` root. A success calls `pilot.commit`, any other end `pilot.end`.

**A room of its own** (`ProjectRunHooks.own_room`; Learning; `decisions/course_own_room.md`). For a project of such a type,
whoever starts the run and with the pilot or without it, a project turn differs in these points:
- The profile is `smart_course`. Its output format names the type's answer keys, so `render_answer_fields` is not sent; the
  schema still has them. `_check_own_room_prompt` fails the turn, and drops the cached template, when the assembled prompt
  has no output format or lacks a key. A missing profile fails it at the blueprint.
- Of the biographical read only the standing directives go in; the location stays.
- `delegate_to_specialist` is `hand_over_tool.build_hand_over_tool_declaration` over the offered intents, without the
  pilot's guidance sentence. An intent new to Smart's offer needs a line there, or a course cannot use it
  (`tests/unit/infrastructure/test_hand_over_tool.py`).
- The catalogue is `render_course_catalog`: the skills scoped to project types, without the hand-over texts the tool names.
  `use_skill` still serves every skill of the run.
- No `draft_skill` and no `awaiting_answers` (tool, part, read). The workspace tool always names `playbook/`.

## Invariants and traps

- **Router always routes to Smart.** `RouterAgent._apply_routing_rules` ignores the metadata. Reviving a cheap Quick
  path means model-tier rework, not a routing flip (`decisions/quick_agent_deferred_deletion.md`).
- **The router never fails the turn on enrichment.** Slots, search, baseline and reminder loads each catch and log;
  the turn goes on without that part. The router has `NO_RETRY_POLICY` on purpose: triage latency is paid on every
  message.
- **The triage prompt is cached on the `RouterAgent` instance** (`_cached_triage_prompt`). A changed router token
  reaches a user only after the agent is rebuilt: `$admin_cache_reset` as a command
  (`ConversationHandler.handle_command`) clears the prompt cache and evicts the user's agents. The text reaching
  `RouterAgent._handle_admin_cache_reset` clears the prompt cache only. Without a reset the agents are rebuilt on the
  first use after their snapshot is older than `UserAgentFactory._max_age` (one hour from its build, not refreshed by
  use), so a changed router token or config reaches an active user within the hour.
- **A complexity default always applies when `task_complexity` is present.** `agent_tiers["smart"]` is the tier only
  when the context carries no (valid) complexity. A `model_overrides` pin beats any tier in both cases
  (`AgentContextBuilder._build`), except on a project turn: the project's execution setting (and its provider rotation)
  builds with `apply_model_pin=False`, so the owner's main pin never replaces the project's provider and tier.
- **Merge is per field, one reading.** `EffectiveConfig.complexity_settings` is the only merge of the levels onto the
  defaults; the reminder SLA clock uses it too (the task takes the resolver), so the clock and the work agree
  (`src/services/execute_reminder_task.py`; the split reading killed a reminder at the wrong budget). A partial
  override keeps the inherited `thinking_effort`; a field of `None` at a level inherits
  (`tests/unit/domain/test_config_resolution.py::TestComplexitySettings`).
- **An override entry without `tier` is dropped on load** (`src/adapters/firestore_user_repo.py::_sanitize_user_doc`),
  so one blank console edit cannot block the user's messages.
- **`provider_override` is a `ProviderRegistry` key, not a vendor name** (the Claude provider is `claude`), and
  `resolve_for_task` does not check it against the strategy's allowed providers; an unknown name raises `ValueError`
  from `ProviderRegistry.get`.
- **Only Quick passes its descriptor's `intent_remap` to the engine.** `SmartResponseAgent` passes none, so a remap
  added to `SMART_RESPONSE` would be dead.
- **Thinking effort means different things per adapter, and some models skip it.** The mapping lives in the adapters
  (`src/adapters/CLAUDE.md`), not here.
- **Engine text to the model says `Tool note:`/`Tool error:`**, never `SYSTEM:` (the fan-out preamble, the
  unknown-tool result); current-turn system text goes through `wrap_system` with the turn key. Quick's own inputs do not
  all follow this yet: the notification frame in `UserNotificationService` is a bare `[System: ...]`.
- **`task_complexity` travels as a string** in `message.context`, never the enum, so it survives serialisation.
- **Quick's fallback role is why its config is fixed.** Do not make it depend on the complexity resolver: it is the last
  LLM-backed line before the static apology.

## Links

- RFC: [`TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC.md`](../../10_rfcs/TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC.md),
  `FACT_PROFILE_RFC.md` §5.4 (the prefetch).
- Decisions (`docs/04_solution_strategy/decisions/`): `per_call_execution_context.md`, `two_layer_provider_override.md`,
  `cross_provider_execution_retry.md`, `quick_agent_deferred_deletion.md`, `terminal_tool_co_emitted_calls.md`,
  `project_provenance_key_per_generation.md`, `prompt_cache_lifetime_class.md`.
- Project channels: [project_channels](../project_channels/ENGINEERING.md).
- Neighbours: [specialist_agents](../specialist_agents/README.md),
  [model_providers](../model_providers/README.md), [memory](../memory/README.md),
  [prompts](../prompts/README.md).

## Where to start reading

- `src/agents/core/router_agent.py::RouterAgent.execute` — the whole routed turn.
- `src/domain/tone.py::build_routing_metadata` — triage dict to `RoutingMetadata`.
- `src/domain/config_resolution.py::EffectiveConfig.complexity_settings` — the defaults under the levels.
- `src/infrastructure/task_execution_resolver.py::TaskExecutionResolver` — complexity string to `ExecutionOverride`.
- `src/agents/core/smart_response_agent.py::SmartResponseAgent._resolve_effective` — the per-call context.
- `src/infrastructure/delegation_engine.py::DelegationEngine.execute` — the loop; `DelegationEngine.dispatch` for one call.
- `src/agents/core/quick_response_agent.py::QuickResponseAgent.execute` — the fallback and notification path.
