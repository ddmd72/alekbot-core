# RFC: Project channels — a chat channel as the workroom of a long piece of work

**Status:** Accepted (2026-12-01); phases A, B, C1–C3 and D (text tutor removal) built (project mode, Firestore
storage, the prompt layout and cache lifetime, the fold, the Goal and Area types with the Catalogue and Learning modules, `$project`, a project's own
reminders, the conversational management of §5.6 and §5.7); a `$project model` command, the Work and Case types, the
last-resort cut, project data deletion and phase E not built. Where the text and the code differ, the code wins: see
the "Delta as built" notes in §5.1, §5.2, §5.3, §5.4, §5.5, §5.6, §5.7, §5.8.
Current shape: `docs/05_building_blocks/project_channels/README.md` and `ENGINEERING.md` next to it.
**History:** a point-in-time design record. Product decisions are the owner's and binding (§2); this RFC turns them
into a design. Open questions: one, switching a project's type (§11). Slices, file anchors and tests: the private delivery plan.

## 1. Problem

A chat channel is a short working memory. Smart sees the last 30 messages of a session
(`SmartAgentConfig.context_window`, `src/infrastructure/agent_config.py`); only the last few answers keep their full
text, older ones are reduced to a retelling of up to 60 words (`BaseAgent._apply_history_tier`,
`src/agents/base_agent.py`; the `response_summary` field of `SmartResponseAgent._RESPONSE_SCHEMA`); what a turn did
with its tools is not stored at all; and what leaves the window goes to consolidation, which keeps one-sentence facts
about the user's life (`OverflowRoutingService.route_overflow`, `src/services/overflow_routing_service.py`). That is
right for everyday talk and wrong for work that lasts weeks — a course of study, a preparation for a competition, a
research topic. Plans, decisions, explanations and the material worked through are neither kept in the conversation
nor turned into facts.

The first answer to this was a separate companion agent (the text tutor, `COMPANION_AGENTS_RFC.md`) with its own
prompt, extractor and record store. Since then Smart gained skills (`AGENT_SKILLS_RFC.md`) and a versioned workspace
of files it keeps between conversations (`AGENT_WORKSPACE_RFC.md`). With those, a second agent with a second memory
is no longer needed. What is missing is the link between a channel and a piece of long work, and a conversation that
is not cut while the work goes on.

## 2. Owner decisions (binding)

- **A project is its files.** A folder `projects/<slug>/` in the user's workspace holds what must outlive any session.
  A channel is bound to a project; the project lives without a channel and never closes by itself. A project can be
  bound to a new channel; a channel never changes its project.
- **The same Smart answers**, with its full prompt, persona, tools, skills and specialists. Nothing about the agent
  changes; what changes is how its conversation is kept.
- **One model per project.** The model and its thinking effort are a setting of the project, fixed for a session: no
  switching by task complexity inside a project session. Answers must be predictable.
- **The conversation is never cut while the user works.** No trimming by message count: a long session is intensive
  work and all of it is needed, tool calls and their results included.
- **A separate step keeps the history.** After about an hour of silence (or on the user's command) the session is
  folded into the project's files, and the next session starts short and in context. A context-window ceiling is
  handled by the same fold with a size trigger, never by a provider's own compaction.
- **Nothing folded away is lost.** Turns that leave the session at a fold move whole, tool results included, into the
  project's transcript archive — the way a coding agent keeps its session transcripts. The archive lives in the
  workspace, in the project's folder, and the agent searches it and opens a place in it with the workspace tool it
  already has. It lives as long as the project and is covered by the user's data export and by data deletion. The
  workspace caps were set arbitrarily and are raised as the archive needs.
- **Tool results can be trimmed later, by the model, behind a switch.** At the end of a turn the model may choose
  which of that turn's tool results stay word for word in the session and write one line for each one it drops; the
  full result is never lost. The switch is turned on only after measurement and tuned by its results.
- **The provenance key is drawn once per generation** (changed 2026-12-01 from once per project). The snapshot already
  changes the prompt at every fold, so a new key at the cut costs no cache, and a key that leaked into a request log
  is valid for one generation only.
- **One idle timer for every provider.** The prompt cache life is chosen per provider to serve the timer, never the
  other way round.
- **The fold is done by the same model that ran the session**, over the same prefix.
- **A fold is silent.** No message at fold time. The next session continues in context without a ritual recap; the
  agent recalls where work stopped only when the user's opening is open-ended or contradicts earlier decisions.
- **A failure is not a flow.** A fold that fails is handled by the system (retry, the previous files stay, the session
  is never lost), not surfaced as a designed outcome.
- **A template is a project type plus attachable modules, not a topic** (2026-12-01). A type says what the project
  mainly holds — **Goal**, **Work**, **Area** or **Case** (§5.7) — and is a preset over one shared core of sections, kept
in a package: the skill (how to work in this kind
  of room), the file skeleton, and the fold instructions (what matters and must survive a fold). A **module** is data,
  not code, universal, and attachable to any type at creation or later by command: its files, rule lines for the agent,
  rule lines for the fold, and the code checks run after the fold. A project's template is one type with the modules
  attached to it. Types and modules are few and are not built ahead of use: the first are **Goal and Area, with the
  Catalogue and Learning modules**; Work and Case come next on the same parts; a further module only when a real project
  needs one. A user can add a few lines of their own for one project.
- **Slack only.** A project is bound by a command in a non-primary channel; the binding is the start point.
- **Other people in the channel.** Messages of other members are kept in the project session as context, labelled
  with their author. The bot answers only the project's owner. The fold reads them as other people's words, never as
  the owner's decisions.
- **Smart in any channel sees the projects' files** and answers about them when asked. Channels are not cross-visible.
- **No life facts from a project channel.** Its conversation does not go to consolidation. An off-topic request is
  answered in place; the fold leaves it out of the project files. A reminder created in a project channel about the
  project fires in that channel; any other reminder fires in the primary channel.
- **Untested assumptions about model behaviour are acceptable** where code checks after a write or a fold enforce what
  must hold. **Workspace caps can be raised**; they inform the structure, they do not constrain it.
- **The text tutor is removed** once project channels work. The voice tutor mode is a different thing and stays.
- **The voice companion is one more entry point into a project** (§9, next phase).

## 3. Current state (verified in code)

**Sessions and history.**
- `FirestoreSessionStore` (`src/adapters/firestore_session_store.py`) keeps one document per session: a `history`
  list of messages, `last_activity`, `expires_at`. Appends run in a transaction (`append_messages_batch`); the window
  and its overflow hand-off run inside it; past `OVERFLOW_CEILING_WINDOWS` windows the oldest batches are cut without a
  hand-off, which is also the only guard against the 1 MiB document limit. Sessions idle for 90 days are deleted
  lazily on read (`ttl_hours`).
- Router and Smart both read the history from the session store by `message.context["session_id"]`
  (`RouterAgent`, `src/agents/core/router_agent.py`; `SmartResponseAgent._load_conversation_context`).
- At turn end the handler persists one user/model pair (`ConversationHandler._save_history_with_retry`,
  `src/handlers/conversation_handler.py`): the user's parts, and the model message as `text` (the retelling) plus
  `full_text` (the answer, with `*_context` blocks appended by `_prepare_history_texts`). The delegation engine's
  history (`DelegationResult.messages`, `src/infrastructure/delegation_engine.py`) — the whole request history plus
  this turn's tool calls and results — is returned and discarded.
- Stored history is provider-neutral: no tool-use ids, no `raw_content`. One delegation transcript is bound to one
  provider (`TranscriptLockedError`, `src/domain/exceptions.py`); provider rotation works between turns because past
  turns carry no tool parts.

**Session modes and binding.**
- `ConversationHandler._resolve_session_mode` maps a `ChannelBinding` (`src/domain/channel_binding.py`: channel,
  agent type, intent, creator, optional `companion_config`) to a `SessionMode` (`src/domain/session_mode.py`). A
  binding with `companion_config` reads and writes the session under `"{platform}:{channel}"` and routes the turn
  directly to the bound intent; a binding without it reads platform history and writes nothing; no binding is the
  default flow (Router → Smart, session `"{user}:{channel}"`, `session_id_for` in `src/domain/messaging.py`).
- `route_intent` set ⇒ `SessionMode.is_bound` ⇒ the turn bypasses Router and Smart, long-running turns are off, and
  review replies are not intercepted.
- `$agent <type>` / `$agent off` (`ConversationHandler._handle_agent_command`) create and delete bindings. Nothing
  happens to the channel's existing session at bind time. `$primary` refuses a bound channel
  (`_handle_primary_command`); `$agent` does not check the primary channel. `$new` takes effect only in a Slack
  channel bound without `companion_config` (`_new_topic_takes_effect`). Binding is wired for Slack only
  (`tests/unit/composition/wiring_none_ledger.txt`). `ChannelBindingService` caches lookups per process for five
  minutes; another instance sees a new binding only when its cache entry expires.

**Prompt layout and cache.**
- `PromptAssemblyService._inject_runtime_context` (`src/services/prompt_v3/prompt_assembly_service.py`) builds the
  system prompt as a static part, then `PROMPT_CACHE_BOUNDARY` (`src/domain/llm.py`), then per-turn parts:
  `active_reminders`, `query_specific_context` (Router-enriched facts tagged `semantic_lens`,
  `PromptBuilder.merge_enriched_context_with_biographical`), the blueprint's `tail_block`, and the turn key
  (`render_session_key`, `src/domain/system_fingerprint.py`; drawn per turn by `draw_turn_key`,
  `src/infrastructure/turn_key.py`). The static part holds the template, knowledge base, the cached biographical
  facts, the user's location, the skills catalog and standing directives.
- Caching is transparent to agents (`HEXAGONAL_PROMPT_CACHING_RFC.md`): `AgentContextBuilder._build`
  (`src/services/agent_context_builder.py`) asks `PromptCacheStrategy.resolve(agent_type, capabilities)`
  (`src/services/prompt_cache_strategy.py`; Smart is cacheable and multi-turn) and wraps the provider in
  `CachingLLMProxy` (`src/services/caching_llm_proxy.py`), which fills an empty `LLMRequest.cache_config`. Agents never
  reference `PromptCacheConfig`; an explicit request config bypasses the proxy and makes `GeminiAdapter` raise.
- Claude (`ClaudeAdapter`, `src/adapters/claude_adapter.py`) sends the static part as a cached system block and the
  per-turn part as an uncached block after it, then the messages with up to two rolling breakpoints
  (`cache_last_message`). Every breakpoint is `{"type": "ephemeral"}` — the 5-minute life; `PromptCacheConfig` has no
  lifetime field. Because the per-turn block sits before the messages, the history cannot be read from cache across
  turns; inside a turn every tool round after the first reads it.
- OpenAI (`OpenAIAdapter`) sends the whole prompt as `instructions`; it lifts the exact `USER_TURN_SYSTEM_ANCHOR`
  string out of the user message into one `developer` item inserted first, before all history, together with the
  persona block; on GPT-5.6+ it sends `prompt_cache_key` and runs on the provider's default 30-minute cache, on older
  models `prompt_cache_retention="24h"`. Grok does the same with automatic caching. Gemini relies on implicit caching.
- With `response_schema` and client tools, Claude answers through a synthesized `deliver_response(response: string)`
  tool appended last, and Grok turns the schema into `deliver_response`'s parameters (`src/adapters/CLAUDE.md` § Agent
  Output Format Standards); OpenAI and Gemini enforce the schema natively.
- In an ordinary channel a longer cache life would not help: the sliding window and the history tier change the start
  of the history every turn. In a project channel the history only grows, so the start is stable.

**Workspace and skills.**
- The workspace (`src/domain/workspace.py`, `src/services/workspace_service.py`, `GcsWorkspaceAdapter`) is a versioned
  GCS bucket: every write is a new object generation under `if_generation_match`, old versions stay restorable
  (`restore`, `history`), each write is stamped with `WorkspaceWriteMeta` (origin, optional `fire`, `restored_from`)
  and a write id the adapter generates. Smart is the only agent with the `workspace` tool
  (`src/infrastructure/workspace_tools.py`), on every path. Caps: `MAX_FILES_PER_USER`, `MAX_TEXT_FILE_BYTES`; a
  whole-file view stops at `VIEW_FULL_MAX_CHARS`, a longer file is shown as an outline of the first
  `OUTLINE_MAX_HEADINGS` headings. The only non-model writer is `WorkspaceService.write_background` (create-only).
- Skills: system skills are loaded from `src/skills/smart/` at startup (`load_system_skill_bundle`); Smart's prompt
  carries a catalog (`render_catalog`, `src/domain/skill.py`) and a body is loaded on demand by the `use_skill` tool.
  Nothing places a skill body in the prompt by code today. Smart's tool list depends on the turn: `use_skill` only when
  the user has skills, `draft_skill` and `propose_memory_facts` only on interactive turns (`interactive_delivery`),
  `cancel_long_turn` only while other jobs run.

**Reminders and other writers.**
- `AgentNote` (`src/domain/agent_note.py`) has no channel. A reminder fires through `UserNotificationService.notify`
  into the channel `resolve_channel` picks (primary, else last active) and runs Smart with that channel's history
  (`src/services/execute_reminder_task.py`). `workspace_file` links a reminder to a file, rendered as one line of the
  alert.
- Writers into a session besides chat turns: reminder runs, memory-review questions and answers
  (`src/services/fact_review_service.py`), voice call summaries (`notify_call_summary`), long-turn notices and late
  answers (`src/services/long_turn_service.py`), `$memory save` drafts (into the draft's origin session), geo marks,
  skill-save notes. Bound modes never become the last-active channel (`update_notification_channel=False`), so
  channel-resolved writers never pick a bound channel.

**Background work.** `TaskQueue.enqueue_worker_task` (`src/ports/task_queue.py`) takes a delay and a dedup key; a
named task merges only duplicates created close together, so "rhythm comes from stored state"
(`docs/07_deployment/SCHEDULERS.md`, `decisions/worker_task_dedup.md`). `MemoryInboxFinalTask`
(`src/services/memory_inbox_final_task.py`) is the existing pattern for a delayed task that re-reads state on arrival
and quits as `not_due` when a later event moved it. `WorkerHandler` (`src/handlers/worker_handler.py`) claims each
delivery, but the claim fails open on a store error and is released on a 5xx or 429: a task can run twice.

## 4. The model

- **Project** — one record per user and slug (`{prefix}projects`, id `"{user_id}:{slug}"`): slug, type, the attached
  modules with their parameters, created time, the bound channel (or none), the project's execution setting (provider, tier, thinking effort), and
  the state of its session (§5.2). Its files live in the workspace under `projects/<slug>/`. The workspace folder is
  the registry the agent sees; the record is what code needs.
- **Project session** — belongs to the project, not to a channel, so binding the project to another channel continues
  it. Its turns are stored one per object (§5.2). A fold ends one session generation and starts the next.
- **Transcript archive** — everything that left the session at a fold, whole, one workspace file per folded
  generation under `projects/<slug>/archive/` (§5.2).
- **Project binding** — a `ChannelBinding` whose kind is `project`, naming the slug. One channel holds at most one
  binding (the document id is the channel); a project is bound to at most one channel.
- **Type** and **module** — packages in the repo, loaded at startup like the system skills (§5.7). A project's
  **template** is composed by code from its type and its attached modules.

## 5. Design

### 5.1 The project mode of a channel

`_resolve_session_mode` gains a third branch: a project binding resolves to a `SessionMode` that

- keeps `route_intent = None` — the turn goes the default way, Router (enrichment) then Smart, long-running turns
  included. Review-reply interception runs and finds nothing: memory-review questions are only asked in the primary
  or last-active channel;
- carries the project (`project_slug`) and two generic history settings the handler puts on the turn's context
  (§5.2): `history_session_id` (where the history is read and written) and `history_window = "full"` (no cut, no
  tier). `message.context["session_id"]` keeps its meaning — the channel's own session id;
- carries the project's execution setting as a pinned execution override (§5.4; as built it covers owner turns and every
  background run delivered into the workroom, not the Quick fallback, §11): the project's provider, tier and
  thinking effort apply to every turn, whatever complexity Router reports;
- `write_session=True` under the project session, no overflow window, no consolidation hand-off;
- `update_notification_channel=False`, `use_threads=False` (the channel is one flat conversation).

`is_bound` stays false for this mode (it is defined by `route_intent`). The places that test it, or test a binding
directly, are revisited one by one in the delivery plan: file-path stripping, `$new` (§5.5), review replies.

**Delta as built (2026-12-04, no Router in a project).** Owner decision: a project's owner turn goes straight to Smart,
not "Router (enrichment) then Smart". The Router only added cost and a step from another domain: its complexity
changes nothing under the pinned setting, and its per-message memory search and the owner's reminders list defocus the
project. The handler addresses `smart_response_agent_{user}`; Smart drops `enriched_context` and `agent_notes` in project
mode, so §5.3's turn note carries neither the reminders nor the query-specific facts. Long-running turns, `$` commands
(the adapter's), attachments and the Quick fallback are unchanged; background runs never went through the Router.

**Other members.** Every Slack entry checks the sender against the access whitelist before the handler sees the
message (`iam_service.authorize` in `SlackHttpAdapter`, `src/adapters/slack/http_adapter.py`); a sender who is not on
it stays dropped — access control comes first — but silently in a project channel: today a rejected sender in a
channel gets the not-registered text posted into it (`decision.message`, `src/services/iam_service.py`), which in a
workroom would answer every message of an outside member in public. A message from another whitelisted user in a project channel
is stored as a member turn — the text, labelled by code with the author's display name — and is not answered: no
Router, no Smart run. It is context for the owner's next turn and for the fold, which reads it as another person's
words. A member turn is not owner activity for the idle timer. The adapter already processes plain `message` events of
channels (`_process_message_event`, the channel type taken from the event), so un-mentioned messages reach the handler
when the Slack app is subscribed to channel message events and the bot is a member of the channel; the app's event
subscriptions live in the Slack app settings, not in the repo, and are checked before phase C.
A member turn carries the member's user id and display name; the project session it is stored in is keyed on the binding's creator, the project's owner,
never on the sender. It is dropped when the owner is inactive or locked: the inactive-user rule is checked on the
owner, as for any entry point.

**Binding lookups on the turn path read fresh.** `ChannelBindingService` caches lookups per process for five minutes.
The main service runs as one instance (`src/adapters/slack/CLAUDE.md`), so its own bind and unbind update that cache;
the fresh read on the turn path (one document read per turn) guards the short overlap of two instances during a deploy
and any future change of that limit. The cache stays for other readers.

### 5.2 Storage

The 1 MiB Firestore document limit rules out the single `history` list for a session that keeps tool results, and a
single turn with several large tool results can exceed it too. A new port, `ProjectStorePort` (`src/ports/`), owns the
project and its session, with two adapters behind it:

- **Firestore** — the project record `{prefix}projects/{user}:{slug}`: the execution setting (provider, tier,
  thinking effort — a tier, not a model id: `AgentContextBuilder._build` resolves the model from a pin or the tier), the
  pending fold output (§5.5), the bound channel, and
  the session state — `generation`, `active_from_seq` (the first turn of the current generation), `kept_seqs` (turns of
  earlier generations kept verbatim), `next_seq`, `last_owner_turn_started_at`, the request frame of the last owner
  turn (§5.5), the state snapshot (§5.3) and the project's provenance key (§5.3); and a small turn index
  `.../turns/{seq}` (kind: owner, member or background; created time; the prompt size of the turn's last LLM call;
  the object's name). `next_seq` is allocated in a Firestore transaction on the project record: owner, member and
  background turns append to one project session concurrently, and the Slack adapter's per-process session lock is
  keyed by the channel's own session id per sender (`_session_locks`), while background runs take no lock — so the
  store, not the adapter lock, orders the turns.
- **GCS** (a private bucket, not the workspace: these are the live session's machine records, not files for the agent)
  — one object per turn: the user's or member's text, the turn's tool activity in full, the answer's full text, and
  the turn's **prompt text** — what goes back into the prompt when the session is sent again. The full tool results and
  the prompt text are kept apart in every turn, so trimming a result (below) changes the prompt text only.

**Two ids, two meanings.** `message.context["session_id"]` keeps naming the channel's own session
(`session_id_for(user, channel)`): about a dozen consumers treat it as "the session of the channel this turn came
from", and some parse the channel out of it. The project's history has its own id, `"project:{user}:{slug}"`, carried
in a new generic context key, `history_session_id`, which the handler sets in project mode. Per consumer:

| Consumer | What it does with the session id | In a project channel |
|---|---|---|
| `RouterAgent` (5-message window), `SmartResponseAgent._load_conversation_context`, `QuickResponseAgent` and `AgentFallbackService` (fallback answer) | read the conversation | read `history_session_id` when set, else `session_id`; Router keeps its own short window |
| `VideoGenerationPollingTask` (`video_generation_polling_task.py`), `DeepResearchFailedTask` (`deep_research_failed_task.py`) | parse the origin channel with `split(":", 1)[1]` | `session_id` is still `"{user}:{channel}"`, so the parsed channel is the project channel — correct |
| `VideoGenerationAgent`, `DeepResearchAgent` | put `session_id` into their task payloads | unchanged; the tasks above parse the channel from it |
| `UserNotificationService.notify` (async deliveries, reminders) | appends the pair to `session_id or session_id_for(user, channel)` | appends to the project session when the target channel is project-bound (it resolves the channel's binding), else as today |
| `UserNotificationService.notify_document_link` (an async document delivered to the chat) | appends its note to `session_id_for(user, channel)` | appends to the project session when the target channel is project-bound, like `notify`, else as today |
| `OverflowRoutingService._resolve_binding`, `CompanionWindowResolver` | parse the channel to find a companion binding | only ordinary ids reach them (a project session has no window, so no overflow); the resolver goes in phase D |
| `LongTurnService.mark` / `save_late_answer`, the skill-save note | append to the current conversation | append to `history_session_id or session_id` (§5.8) |
| `LongTurnService.new_clock` (called with `context.session_id` in `ConversationHandler`) | loads the session to build the note of messages that arrived while a long turn ran | reads `history_session_id or session_id`, or the note is always empty in a project channel |
| `GeoMarkService` (`$geo`) | appends a geo mark to the current conversation, for consolidation to read | not reached: `$geo` is refused in a bound channel today and stays refused in a project channel, whose session never reaches consolidation (pending the owner's confirmation) |
| `DriveNoteService` provenance, `ExternalTaskAgent`, drive note tools | stamp `session_id` as provenance or origin | unchanged — the channel's session id is the right stamp |
| `FactReviewService`, `FactAnswerService` | primary or last-active channel only | never a project channel |
| `$memory save` origin session | `propose_memory_facts` is not offered in project mode | not reached |

The project history is read through `ProjectStorePort` for a `project:` id (all turns of the current generation, in
order: the kept turns, then every turn from `active_from_seq`) and from the session store for any other id, behind one
reader wired in composition. Neither agent learns about projects; they learn two generic context settings.

**Tool activity as text.** In project mode Smart returns this turn's tool calls and results in its response metadata:
only the `tool_call` / `tool_response` parts the delegation engine appended in this turn, never the earlier history,
the turn anchor, the keyed running-jobs note or the provenance key. The handler renders them as plain text
(`Tool call: <name>(<args>)` / `Tool result: …`, results as returned, untrusted-content wrappers as produced). When the
history is sent back, a past turn is one user message and one model message whose text is the tool activity followed
by the answer. No provider tool parts are stored, so provider rotation keeps working, and a past turn reads as a record
of what was done. Results are kept in full (owner rule).

**Trimming tool results (behind a switch, off at launch; never turned on, and the switch and its code were deleted
on 2026-12-04).** With `PROJECT_TOOL_RESULT_SELECTION` on, Smart's answer in
a project turn carries one more field: for each of this turn's tool results, keep it word for word in the session, or
drop it with one line saying what it was and what mattered in it. Code builds the turn's prompt text from that choice;
the full result stays in the turn object and later in the archive, and the agent can open it there. The choice is
made once, at the end of the turn that produced the results: older turns are never re-trimmed, so the cached prefix is
never rewritten. The switch is turned on after measuring how often the size-triggered fold fires (§12), and the
wording that steers the choice is tuned by the results.

**Delta as built (2026-12-02, storage: Firestore only).** Where the text above and the code differ, the code is this
(`src/adapters/firestore_project_store.py`, its module docstring is the layout; `docs/08_concepts/DATABASE_SCHEMA.md`
§ 3.8):
- *No object store.* There is no private bucket and no GCS adapter: every turn's content (text, full tool activity,
  answer, prompt text, kept apart) is a document `turns/{seq}` under the project record, as one JSON string. A turn is
  stored with its seq in one Firestore transaction (record update, idempotency marker, turn document), which a GCS
  write could not join; one store also means one thing for export and deletion to cover. The 1 MiB document limit is met
  by chunking: a text past `CHUNK_BYTES` goes into `<doc>/chunks/{version}.{n}`, written in the same commit; the
  10 MiB commit limit by refusing a text past `MAX_CUT_BYTES` (`ProjectContentTooLarge`) before any write.
- *The record holds no large text.* The state snapshot (`state/snapshot`), the registry baseline (`state/baseline_*`),
  the pending fold (`folds/pending`, its per-path records below it) and the request frame (`frames/last_owner`) are
  documents of their own, not fields of the record; the record keeps `pending_fold_id` and the session state.
- *Idempotent appends.* An append carries the caller's turn id (the chat turn id, a background run's key); a create-only
  marker `turn_ids/{sha256}` makes a retried append return the stored turn. Markers outlive their turns, so project
  data deletion (not built) must remove them with the project.
- *Owner activity marks.* Beside `last_owner_turn_started_at` the state keeps `last_finished_owner_turn_started_at` and
  `last_owner_seq`; an owner turn started more than 30 minutes ago and never stored no longer holds back an idle fold.
- *Unanswered owner turns.* An owner turn whose reply was the fallback's is stored without an assistant part. An owner
  turn whose project record cannot be read runs no model at all (no routing, no Quick fallback, since the project may
  pin its execution): the owner gets the fixed localized `PROJECT_SETTINGS_UNREADABLE` notice and the session keeps
  only the owner's message, unanswered.
- *Export.* The user data export writes each project's record (keys stripped) and the stored turns of its current
  generation; the request frame and the pending fold stay out (the frame holds a generation key inside one JSON string).

**Full text always.** `SmartResponseAgent._load_conversation_context` cuts the history to `context_window` and then
applies the history tier. In `_run`, where it is called, Smart reads `message.context["history_window"]`: `"full"`
skips both, so every stored model turn is sent with its full text; absent, everything is as today. The handler sets
it in project mode next to `history_session_id`; notify sets it for a background turn into a project session.

**The transcript archive.** At a fold commit (§5.5) the turns that leave the session are rendered whole — tool results
included — into one workspace file for that generation, `projects/<slug>/archive/<yyyy-mm>/<generation>.md`, with a
heading per turn (number, time, author) so the file's outline lists the turns. It is written once by the fold with
`WorkspaceService.write_background` (create-only, origin `background:project_fold`) and never edited. The generation in
the path makes the write idempotent: a retry that meets its own file gets `REUSED` and goes on; `TAKEN` (the path
written by another origin) fails the fold. The agent
reaches it with the existing `workspace` tool: `grep` with a path under the archive folder, then `view` with an offset
and limit. The archive is kept while the project exists and goes wherever the project's folder goes; the user's data
export already reads the workspace (`UserDataExportService`, `src/services/user_data_export_service.py`); user data
deletion must cover the workspace, the project records and the live turn objects (checked in the delivery plan).
After the archive file is written, the folded turns' own objects are deleted.

**Workspace caps raised for the archive** (`src/domain/workspace.py`): one archive file per session adds hundreds of
files a year to an active project, so `MAX_FILES_PER_USER` rises (archive files counted with the rest, the cap set for
years of work, not weeks); a session with large tool results can render past `MAX_TEXT_FILE_BYTES`, so the archive
writer splits a generation into numbered parts at that size rather than raising the per-file cap that keeps a text
file viewable; `MAX_BYTES_PER_USER` rises with the file count. The grep scan budget (`GREP_MAX_SCAN_BYTES` per call)
stays: the archive is split into month folders and, inside a month that passes the scan budget, into numbered part
folders, so one grep scoped to a part folder always fits; the skill tells the agent to search the recent folders first
and widen only when nothing is found. Raising the budget instead would let one call read an unbounded archive on the
main service. The new values are set in the delivery plan from
the private estimate of session sizes.

### 5.3 The prompt in project mode

**What stays fixed for a session generation.**
- The project block: one `extra_static_blocks` entry (the existing hook of `PromptAssemblyService.assemble`) holding
  the template skill body, the project's `rules.md` (the user's own lines) and a snapshot of `state.md` taken at the
  start of the generation. A copy is used, not the live file: the agent and other paths may edit project files at any
  time, and a live read would change the prefix on every turn. A change to `rules.md` or to the template skill
  refreshes the snapshot at the next turn (the cache is rebuilt once). (As built, see the delta below: only the fold
  writes `state.md` — the type skeleton is copied at create and a module attach only inserts empty sections — and
  neither the owner nor the model edits it directly; an attach's sections reach the prompt at the next fold.)
- The provenance key (below), the provider, tier and thinking effort (the project setting).

**What may still change between turns** — the parts of Smart's static prompt that come from the user's data: the
cached biographical facts (after a consolidation run), standing directives (a new directive), the user's location, the
skills catalog (a new or edited skill). Each change rebuilds the cache once, as in an ordinary channel. They are not
snapshotted: a new directive or skill must apply at once.

**The per-turn parts move into the last user message on every provider.** Active reminders, the Router's
query-specific facts, the blueprint tail and a one-line project reminder (the project's name, and that the procedure
in force is the project skill in the instructions) form a code-written **turn note**, a keyed part of the last user
message — the way Smart already appends the running-jobs note (`RUNNING_JOBS_HEADER`, `SmartResponseAgent._run`).
`_inject_runtime_context` returns these parts instead of appending them after the boundary when the request is a
project request. The note stays in the user message on OpenAI and Grok too: their adapters lift only the exact
`USER_TURN_SYSTEM_ANCHOR` string into the `developer` item, which they insert first, before the history; that item
must carry only stable text (the constant anchor and the persona block), or the whole history would follow a changed
item. (As built, see the delta below: the note and the anchor are turn-local parts after the owner's own words.)

**The provenance key is drawn once per generation** (owner decision, 2026-12-01): at create and again in the cut's
transaction (`ProjectSessionState.generation_key`; `Project.provenance_key` is generation 0's), and stays where
`SYSTEM_TURN_FINGERPRINT_RFC.md` puts it, at the end of the system prompt; that RFC draws it per turn. A key drawn per
turn would change the system prompt every turn, and everything after it — the whole history — would be written to the
cache again on every turn. The key lets the model tell which text in the current user message was put there by code;
it is never written into stored turns or the archive (anchors and notes are in memory only), it is scrubbed from
replies and tool-call arguments, and tool results are never keyed. Residual risk: a key that ever leaked into stored
text (a request log, a telemetry row) stays valid until the next cut, one generation at most; the scrubbing that guards the per-turn key guards this one too.

**Delta as built (2026-12-02, the key and the prompt).** The key is stricter than "drawn once per project", which the
first revision said: `commit_cut` draws a new `generation_key` in the cut's own transaction, Smart keys a turn
with `Project.current_key`, and the request frame stores the generation and key of the turn it came from, so the fold
keys its final message with the frame's key and scrubs its output of both that key and the record's current one
(`decisions/project_provenance_key_per_generation.md`). The project block holds the procedure and the owner's rules as
the project's own text, and the state snapshot in the untrusted wrapper: it is a workspace file, data with no
authority of the system. Only the fold writes `state.md` (the skeleton copied at create is its starting text, a module
attach only inserts empty sections); a model command is refused (`is_fold_owned_path`) and the owner has no direct
write path. The owner-only Brief stays the owner's text, which the fold never writes; the owner changes it, and
`rules.md`, by saving a draft the bot made (§11, `decisions/project_owner_texts_by_draft.md`), which also replaces the
Brief in the snapshot. The block is rebuilt when the generation, the snapshot's revision, the `rules.md` generation or
the procedure text changes. The project
variant of Smart's response schema makes `response_summary` a label only, since the full answer stays in view.

**Delta as built (2026-12-03, the history across turns).** "The history before the note stays the same between turns"
did not hold: the next turn re-sends the previous owner message from storage, and that message differed from what its
own turn had sent in three places, so every turn wrote the history to the cache again from the previous user message
on. Its own turn had sent it with the turn anchor prepended inside the owner's text, with the turn note (and the
running-jobs and tool-result-choice notes) as further parts of the same message, and with a stamp of the minute the
message was built, while the stored turn was stamped with the minute it was stored (a third of turns differed). As
built now, in project mode only:
- **The stamp.** Smart returns the instant it stamped the live message with (`USER_MESSAGE_AT_METADATA_KEY`); the
  handler stores it on the owner turn (`ProjectTurnDraft.message_at`, rounded to the microsecond as the stamp renderer
  rounds it), and `turns_to_history` stamps the user message with it. A turn stored before the field keeps its
  `created_at`.
- **The layout of the last user message.** The owner's own words are its leading part(s), the same bytes the next turn
  re-sends from storage. The anchor (same wording, now a part of its own), the turn note, the running-jobs note and the
  tool-result-choice note follow as parts marked turn-local (`MessagePart.turn_local`, in memory only, never dumped).
  Nothing turn-local is stored.
- **Claude.** A breakpoint on the last own-words block of the latest marked message; the persona block rides in the
  anchor's part, after the own words. The next turn's previous-user breakpoint then lands on the same bytes and reads
  through them. Breakpoints: system static, own words, previous user message, last block: four at most, one TTL.
- **OpenAI.** The anchor still goes to the leading `developer` item. The own words are one `user` item with
  `prompt_cache_breakpoint: {"mode": "explicit"}` on their last text block, the turn-local parts a separate `user`
  item after it. The previous user text item carries a breakpoint too: OpenAI looks a cached prefix up only at the
  request's own breakpoints, so the next turn needs one where this turn wrote. Every user item of such a request has
  list content (one form for the history in every project request). Breakpoints only on models that take them
  (GPT-5.6+) with caching on; `prompt_cache_key` and the cache options are unchanged.
- **Grok and Gemini.** The turn-local parts are ordinary trailing parts (Grok lifts the anchor part whole).
- **The main chat is unchanged**: the anchor is prepended inside the user's text, no part is marked, and every request
  is the same bytes as before on every provider.
A message with several parts (a geo note, an attachment's label, an alert about a file or a voice message that did not
arrive) keeps them: the turn stores the parts (`ProjectTurnDraft.text_parts`, with `text` their joined form for every
other reader) and the history re-sends them as separate parts, which the adapters send as separate content blocks, so
the prefix holds through that message too (until then the joined text broke the cache one message early on every turn
with an attachment). The fold sends the stored history, so its user messages now carry the live stamps and parts too.
The cache keep-alive (§5.4 delta) re-sends the same history up to the last owner message's own words, so the
prefix it keeps warm is the one this layout makes the next turn read.

**Delta as built (2026-12-23, hints that stay in the talk).** "Nothing turn-local is stored" has one exception, for a
project type that declares it (Learning): the behaviour hints of a run are kept in a document beside the turn and
stand, from the next request until the fold, in a keyed note right after that turn's answer. The turn itself, its layout and
the cached prefix up to its own words stay as above (`decisions/hints_stay_in_the_talk.md`).

**Tool list.** Owner turns are interactive, so their tool list is stable across a session. A background turn (a
reminder run into the project) has no `interactive_delivery` and so a different list: it rebuilds the cache for itself
once. The fold's frame is taken from the last owner turn only (§5.5; as built, from the last turn the talk may go on from: the
delta of 2026-12-25 in §5.4). `propose_memory_facts` is not offered in project
mode (no life facts).

### 5.4 Prompt cache lifetime per provider

The lifetime travels through the existing caching seam, never through the agent or the request:

- `PromptCacheConfig` gains a provider-neutral lifetime class (`standard` | `long`).
- `PromptCacheStrategy.resolve` takes the execution's lifetime class next to the agent type and the capabilities; a
  project execution asks for `long` through its execution override, and `AgentContextBuilder._build` passes it on
  when it wraps the provider. Provider rotation goes through `AgentContextBuilder.resolve_next_provider`, which calls
  `_build` again; it carries the same lifetime class, so a rotated project turn keeps it. `CachingLLMProxy` fills the
  request as today.
- **The project's setting wins.** The project's provider, tier and thinking effort reach Smart as an
  `ExecutionOverride` (`src/infrastructure/task_execution_resolver.py`) marked as pinned. Today
  `SmartResponseAgent._resolve_effective` lets `message.context["thinking_effort"]` beat the override's effort, and
  `UserNotificationService.notify` puts one there for background runs; for a pinned override `_resolve_effective`
  takes the override's effort and ignores the context's, and the complexity resolver is not consulted.
- Each adapter maps the class to what its provider offers. There is no provider branch outside the adapters
  (REQ-ARCH-13).

| Provider | `long` means | Why |
|---|---|---|
| Claude | `ttl: "1h"` on every breakpoint of the request (the API requires a longer life before any shorter one, so all marks of a request share it) | The fold at the idle timer reads a warm cache; a pause of more than five minutes inside a session reads instead of rewriting. A cost estimate found the hour cheaper than five minutes; raising five minutes to an hour after the first turn saved nothing more. |
| OpenAI GPT-5.6+ | the default 30-minute life (no change) | A read refreshes it; the twelve-hour life writes at 2.5× and loses to a cold fold at the timer. |
| OpenAI older models | `prompt_cache_retention="24h"` as today | No write surcharge. |
| Gemini, Grok | nothing | Automatic caching, no life to choose. Gemini receives no enabled config, as today. |

Provider list-price multipliers (input = 1): Claude 5-minute write 1.25, one-hour write 2, read 0.05 on the current
Opus and Sonnet; OpenAI 30-minute write 1.25, 12-hour write 2.5, read 0.05–0.1. The cross-turn read works only with
the per-turn parts out of the system prompt (§5.3), and only because the project's model is fixed (caches are per
model).

**Delta as built (2026-12-03, the cache keep-alive).** A cache read refreshes a prefix's lifetime (Claude's one-hour
entries; OpenAI's 30-minute life on GPT-5.6+, probed on gpt-6.1-sol: a prefix read at 25, 50 and 75 minutes was still
read whole at 75, an unread one was gone by 50), at about 5% of the input price per token. So after each answered owner
turn the main service pings the prefix the next turn will read, shortly before it would expire, for two hours after
the turn (owner decision 2026-12-03). The ping is one request (`/worker` task `project_keepalive`,
`ProjectKeepaliveAgent`) that re-sends the stored request frame and the history up to and including the last owner
message's own words, with the turn anchor as a turn-local part and no turn note: the next turn's previous-user
breakpoint reads exactly that. It generates nothing (Claude `max_tokens` 1; OpenAI its smallest output, 16)
with the turn's thinking setting, and its answer is discarded. Intervals are the adapters' (`LLMPort.cache_keepalive_s`:
Claude 55 minutes for `long`, OpenAI 25 minutes on GPT-5.6+, none for the others). A ping is skipped when the project,
its channel, its generation, its model or the owner turn changed, when a long turn runs, past the two hours, or with
`PROJECT_CACHE_KEEPALIVE=0`; a ping that misses the cache ends the chain. One rule (`domain/project_cache_schedule.py`,
second delta of §5.5) times both the pings and the idle fold: pings go until the cache stays warm to 1 h 50 or later
(Claude one ping, OpenAI four), and the fold runs ten minutes before it cools; `PROJECT_FOLD_IDLE_S` overrides the
fold's delay by hand. Decision record: `docs/04_solution_strategy/decisions/project_cache_keepalive.md`; map:
`docs/05_building_blocks/project_channels/ENGINEERING.md` § 10.

**Delta as built (2026-12-25, the cache follows the talk).** `long` is asked for only by a run the talk may go on from: an
owner turn, or a background run that may post. A run no talk follows (a plan run, a call's review, the fold, the plan
checker) asks for `standard`. The request frame is kept, and pinged, after a background turn that posted too, so the fold
(§5.5) resends the frame of the last such turn, not of the last owner turn only (§5.3, "Tool list"). Decision record:
`decisions/project_cache_follows_the_talk.md`.

### 5.5 The fold

**Triggers.**
Every trigger enqueues the same `project_fold` task type; the payload names the trigger (`idle`, `ceiling`, `new`,
`unbind`), and the dedup key includes it: `"{project}:{generation}:{trigger}:{seq}"`. Only the idle trigger checks
whether it was superseded.
1. *Idle.* At the end of every owner turn the handler enqueues the task delayed by the turn's cache schedule (Claude
   1 h 45, OpenAI 2 h 00, 7500 s for a provider without a keep-alive; `PROJECT_FOLD_IDLE_S`, an `os.getenv` knob,
   overrides it; deltas below). On arrival the task re-reads the project record and returns `superseded` (200)
   when a later owner turn started or an owner turn is in progress, exactly as `MemoryInboxFinalTask` returns
   `not_due`. Activity is the start of an owner turn; member turns and background turns are not activity.
2. *Ceiling.* At turn end, if the prompt size of the turn's last LLM call exceeds `PROJECT_FOLD_CEILING_TOKENS`
   (default 250,000; delta 2026-12-27 below), the task is enqueued with no delay
   and trigger `ceiling`. It never checks supersession: under dense work a newer turn always exists, and the fold must
   run anyway. Its own dedup key keeps it from merging with that turn's idle task.
3. *Command.* `$new` in a project channel folds now (trigger `new`): `_new_topic_takes_effect` returns false for a
   project binding, and the command enqueues the fold instead of writing a new-topic marker. `$project off` folds
   before unbinding (trigger `unbind`).

**Delta (2026-12-03, the idle delay).** The idle delay was 55 minutes (3300 s); owner decision 2026-12-03 moves it to
2 h 05 min (7500 s). The cut starts a new generation, whose first turn writes a new prefix, so a fold at 55 minutes
made the two-hour cache keep-alive (§5.4 delta) nearly useless: it ended every chain before its first Claude ping
mattered and after OpenAI's second. At 2 h 05 min the fold comes after the chain's last ping, every pause up to two
hours stays in one generation with a warm prefix, and the fold itself reads the prefix the last ping refreshed. The
cost is that a session grows longer between idle folds; the ceiling fold (below) still bounds its size.

**Delta (2026-12-27, the ceiling).** The ceiling was 150,000 tokens, set below every provider's price step. By the list prices a cached read of 150,000
tokens on Claude Opus is about $0.03, far less than a fold, and the turn after a fold writes a new prefix. Owner decision
2026-12-27: 250,000, still below the step at 272,000 where OpenAI doubles its input price. Grok doubles its prices from
200,000, so a long Grok project pays that before the ceiling is reached; `PROJECT_FOLD_CEILING_TOKENS` lowers it.

**Delta (2026-12-03, the fold at the cache's end).** 2 h 05 min was a second number beside the chain's two hours, and
the two drifted: Claude's second ping (1 h 50) kept the cache to 2 h 50 for a fold already run at 2 h 05, and OpenAI's
fold had five minutes before the cache cooled at 2 h 10. Owner decision 2026-12-03: one rule computes both
(`domain/project_cache_schedule.py`; window 2 h, margin 10 min): ping while the cache would cool before 1 h 50, and run
the fold 10 minutes before the last read's cache cools. Claude: one ping at 0:55, the fold at 1:45; OpenAI: pings at
0:25, 0:50, 1:15, 1:40, the fold at 2:00; keep-alive off: the fold at 0:50 / 0:20; a provider without a keep-alive
interval: 7500 s. The delay is chosen from the turn's stored request frame when the turn schedules the fold.
`PROJECT_FOLD_IDLE_S` stays as a manual override. Decision record: `decisions/project_cache_keepalive.md`.

**Correctness does not rest on the task queue.** A fold can be delivered twice (the worker claim fails open and is
released on a 5xx or 429). Every fold carries a fold id (`"{project}:{generation}"`); every write it makes is stamped
with it (the state and log writes through `WorkspaceWriteMeta.fire`, the archive through its path), the output is
stored before the first write, and the session cut is a compare-and-set on `generation` (below). A second delivery
finds the cut done and returns.

**The call.** The fold is one LLM call by an internal `ProjectFoldAgent` (a `BaseAgent`, not routed, so billing,
telemetry and `prompt_content` recording come from `BaseAgent._call_llm`). (As built, the lifetime is `standard` and the frame
may be a background turn's: the delta of 2026-12-25 in §5.4.) Its provider is resolved like Smart's —
the same strategy entry (cacheable, multi-turn breakpoints) and the `long` lifetime — so its wrapper is the one Smart
used; it is billed under its own agent id. It sends the request frame of the session's last owner turn — provider,
the resolved model, thinking effort, the system prompt text, the tool declarations and the response schema, stored on the project
record at the end of each owner turn — with the session's history, and appends one final user message: the fold
instruction, wrapped as code text with the project's provenance key (`wrap_system`). Nothing else in the request
changes. On Claude a change to `tool_choice`, to the thinking setting or to the tool list invalidates the cached messages; on Grok the
schema is the parameter list of `deliver_response`. Sending the stored frame rather than rebuilding it keeps the prefix
identical even when the user's facts or skills changed since the last turn. If the frame's provider is unavailable the
task retries; after its retries it rebuilds the frame from the project's setting (the cache is lost, nothing else).

**Delta (a type's own records).** A type may keep records beside the project's files (a coaching programme). The fold task
asks it what they hold at the fold and shows that as the message's last block, `type_records`; the type also says how the
section Handoff is stored, because its day must be code's. No other project's request changes
(COACHING_PLATFORM_RFC §5.7 hook 8; `decisions/coaching_status_at_the_fold.md`). A type may also let the fold write to those
records: its answer's optional `type_writes` is handed to the type after the files and before the cut, and a refused or
failed record never touches the fold (hook 9; `decisions/fold_writes_type_records.md`, `decisions/fold_puts_the_record_right.md`).

**The output travels through the normal answer.** The request keeps Smart's `_RESPONSE_SCHEMA` and tools, so on every
provider the model answers the way it answers a turn: on Claude through `deliver_response`, on Grok through its
schema parameters, on OpenAI and Gemini as schema-valid JSON. The fold's own JSON is a string inside the answer's
`full_response` field; code takes it through `extract_structured_response` and parses it with `json.loads`. A reply
that calls any working tool instead of answering is invalid and retried (one retry, as for invalid JSON). The cost is
one level of JSON inside a string, which the `OUTPUT_FORMAT_PROJECT_FOLD` token spells out; the gain is a request that
differs from the last turn only by its final message, on every provider.

**The instruction** is the template's fold instructions plus the output-format token `OUTPUT_FORMAT_PROJECT_FOLD`
(Firestore, per the output-format standard in `src/adapters/CLAUDE.md`). Like every model-facing text it first says
what the fold is for: the next session starts from the state file and a few kept turns only, and everything else goes
to the archive, out of the agent's direct view; state is what is true now and needed next; the log is what happened;
the handoff is what was in flight at the pause; member turns are other people's words, never the owner's decisions;
off-topic turns belong to neither.

**The fold JSON:**
- `sections` — new text for the regenerated sections of `state.md` that the model writes (§5.7; never the views
  code writes: Passport, Due, Case's Gaps, Recurring mistakes);
- `status` — the project's status as the fold proposes it, one of its type's values (§5.7); code writes it into the
  Passport;
- `items` — edits to the itemised sections: `add`, `update` or `retire`, each by a stable id; a retire carries a reason;
- `records` — edits to the registries (§5.7): `add`, `update` or `deactivate`, each by id; a record is never deleted,
  an append-only registry takes `add` only, and the fold never writes a field code owns (Learning's box, due and
  lapses — the effect of a review result is code's);
- `appends` — lines appended to the type's append-only notes (the Area type's topic notes, §5.7), per note;
- `log` — dated, tagged lines for `log.md`;
- `keep` — the turn numbers to keep verbatim (selected, never rewritten);
- `off_topic` — the turn numbers left out of the project files.

**The output is stored before anything is written.** Once the fold JSON passes its checks (below), it is saved on the
project record with its fold id (`pending_fold`). A retry of a fold that has a pending output re-applies that same
output and makes no new LLM call, so `state.md`, `log.md`, the archive and the kept turns always come from one answer.
The commit clears `pending_fold`.

**Apply and check.** Code builds the new `state.md` from the template's section list: regenerated sections replaced,
itemised sections merged by id, retired items removed and recorded as `[retired]` log lines. Before any write the
result is checked: every required heading present in the template's order, size under the template's cap, the id set
of the itemised sections not smaller except by ids retired in this fold, every log line in the template's line format,
every `keep` and `off_topic` number a turn of this session, and the core's, the type's and every attached module's
checks (§5.7). A failed check is fed back once to the model; a second
failure fails the task (5xx, Cloud Tasks retries), nothing is written, and the session stays as it is.

**Write.** `WorkspaceService` gains two service-level (non-model) writes beside `write_background`:
`replace_background(user, path, text, expected_generation, origin, fire)` and
`append_background(user, path, lines, expected_generation, origin, fire)`, both under `if_generation_match` and stamped
with `WorkspaceWriteMeta.fire` = the fold id (the adapter's write id is per put and cannot serve as the fold's key).
1. Write `state.md` under the generation the fold read.
2. Append the log lines under a session heading to `log.md` under the generation read.
3. Write each registry the fold edited (`replace_background`) and append to each note it extended
   (`append_background`), each under the generation read.
4. Write the archive file of the folded turns (§5.2) with `write_background`; the generation in its path makes a
   retry `REUSED`.
5. Commit the cut on the project record by compare-and-set on `generation`: `generation + 1`, `active_from_seq` = the
   first turn after the folded range, `kept_seqs`, the new state snapshot. Then delete the folded
   turns' own objects.

On a generation conflict in steps 1 to 3 the fold reads the file's versions since the generation it read
(`history`): a version stamped with its own fold id means the write already landed (a retry) and the step is skipped;
a foreign write means someone edited the file meanwhile — the fold applies the same output to the new version (item
and record edits are by id, so they re-apply; appends append), checks again and writes. The cut in step 5 happens only
after the files and the archive are written. A turn that arrived while the fold ran is after the folded range and stays in the new generation.
A fold that never succeeds loses nothing: the session keeps growing and keeps working.

**Last resort.** If folds keep failing and a session nears the model's window, the turn path cuts mechanically: it
moves the oldest turns to the archive until the session fits, leaves `state.md` and `log.md` untouched and logs the
event at error level. Nothing is shown to the user, and nothing is lost.

**Entry point.** `project_fold` is a new `/worker` task type (a runner in `src/services/`, registered by
`build_worker_tasks`, listed in `docs/07_deployment/SCHEDULERS.md`) and a new entry point: it reads the stored user
fresh and skips an inactive user (`tests/unit/test_locked_user_entry_points.py`).

**Delta as built (2026-12-02, slice B4).** Where the text above and the code differ, the code is this:
- *Fold id.* One random id per stored output (`PendingFold.fold_id`), not `"{project}:{generation}"`: a fold abandoned
  in a generation and called again must not meet its predecessor's stamped writes.
- *Stale frame (D10).* No rebuild from the project's setting: a frame the agent cannot use (`fold_stale_frame`,
  `fold_no_frame`) answers 200 `stale_frame` with nothing called, stored or written; the next owner turn saves a frame
  that resolves, and its own trigger folds.
- *One heavy call per delivery (2026-12-04).* An answer that fails a check, or is no fold object (a tool call
  included), stores and writes nothing and answers 200 `failed` at once; it is never asked for again, in the delivery
  or by a redelivery, since either pays the whole session's input again, blind to what was wrong. 503 under the
  delivery cap (`MAX_FOLD_DELIVERIES`) is left to a provider error or a timeout. There is no `check_failures` block
  any more: nothing asks the model again. *Superseded (owner decision 2026-12-08):* a rejected answer is asked for
  again in the same request, at most twice, when the first call read at least 80% of its input from cache
  (`decisions/project_fold_cached_retry.md`).
- *Code writes the strict lines (variant B).* The model gives an item as `fields` (`{name: value}`) and code writes its
  line; a decision's `basis` may point at the owner turn (`{"turn", "quote"}`) and code copies the owner's own words
  from it (the closest window of the turn, no similarity threshold, refused only when the quote shares no word with
  the turn); code writes the `[decision]` log line of each decision added; a log entry may be `{date, tag, text}`.
- *Registry lines checked when written.* The agent's workspace writes to a registry are refused when they bring a line
  the fold's reader cannot read; a line already in the file that the fold leaves as it is no longer fails the fold
  (one owner warning, on the fold that first finds it).
- *No cache write on the fold's tail.* The fold message is request-local: on Claude it carries no breakpoint, and the
  request reads the cached history at the breakpoints the owner's turns wrote; nothing after them is written (§5.4).
- *Inputs and re-apply.* The pending fold stores the generation of every file it read (`run_inputs`) and the log lines
  of its base computation; a redelivery recomputes from those versions, never from the live files, and keeps a record
  per path (`landed`, `skipped`, extra log lines). Order: `state.md`, the registries, the notes, then `log.md` last
  (its lines include what a conflict recompute added, e.g. `[quarantined]`), then the archive, then the cut. A path
  deleted during the fold is skipped and never recreated.
- *Conflicts.* A foreign version of a path the fold replaces is met by applying the stored output to it (no three-way
  merge). When that recompute fails, or the version the fold read is gone from the history, the fold is abandoned
  while nothing of it landed (200 `abandoned`; the next trigger calls afresh); after a path landed the outside edit
  wins: the path is skipped and the owner gets one warning notice after the cut. An append path appends onto the live
  version.
- *The registry baseline.* The cut stores each live registry (`registry_baseline`, same commit as the snapshot): as
  written; a skipped one with the previous baseline, so the next fold applies this session's changes to it once; an
  untouched one as read, or, that version gone, the previous baseline or the live text. The next fold reads `seen` from
  it, never from version history (the bucket deletes noncurrent versions). Only a deleted registry is left out, and a
  recreated one is folded as new. A stored output that fails its checks on the inputs found now is abandoned while
  nothing landed; after a path landed, the files whose input is gone are skipped when every violation is about them,
  else the fold fails and the owner is told once per stored output (as when leaving turns are still missing at the
  delivery cap). `log.md` carries no line about a skipped file and is composed from the path records as stored then. A later generation without a baseline
  fails closed (200 `failed`, owner notice). The snapshot plus the baseline must fit one commit (`MAX_CUT_BYTES`,
  9 MiB): past it the fold stores nothing and the owner is told.
- *The archive guard.* The fold loads every leaving turn before any write; a missing one answers 503 with nothing
  written, archived or cut.
- *Who writes `state.md`, `log.md` and the archive.* Only the fold writes `state.md` (the create copies the type
  skeleton, the module attach of C2 inserts empty sections) and appends to `log.md`, and it writes each archive part
  once. A model command is refused on all three (`parse_workspace_path(..., by_model=True)`, `is_fold_owned_path`,
  with a `Tool note:` saying why); neither the owner nor the model edits them directly (the owner's Brief save
  replaces only the owner-only section of `state.md`, §11).
- *Owner notices.* A successful fold is silent in the workroom unless it has something to tell. The owner is told in
  the project's bound channel (owner decision 2026-12-02: every project message goes there; a project with no channel
  falls back to the primary, else the last active channel, never a workroom) what retrying cannot fix: that the project cannot fold, once per
  generation and reason (`claim_blocked_notice`); that a stored output cannot finish, once per stored output and
  kind (`claim_fold_notice`); and, after the cut, the defects the fold repaired or the paths it left to an outside edit.
- The module attach (C2) is refused while a pending fold exists (`pending_fold_id`), since the fold re-applies its
  stored output over the attach's version.
- *Last resort* (above) is not built in B4.
- *Where the pending fold lives.* "Saved on the project record" above is, as built, the record's `pending_fold_id` plus
  the document `folds/pending` (the output and its inputs) and one record per path below it (§5.2 delta, Firestore
  only). The first fold stored for a generation wins; every other fold of that generation re-applies the winner's
  output, and only the winner's id may commit the cut, with exactly the range it stored
  (`decisions/project_fold_data_safety.md`).

**Delta as built (2026-12-03, where the conversation stopped).** A new generation starts with no turn of the folded
one but the kept ones, and Handoff sits at the end of the project block, read as project state: after an idle fold the
first answer lost the thread of the last exchange. The fold now writes an optional `thread` (two or three sentences:
the last subject, what the owner last asked, what the bot answered or did, what was left open); the cut stores it on
the session record of the generation it starts (`ProjectSessionState.thread`, "" on a closing fold or when none was
written), and every request of that generation (Smart, the fold, the keep-alive) renders it as the first message of
the history, in a code-written frame that calls it a reminder, not the owner's message, and points to Handoff: stable
bytes inside the cached prefix, no turn-local part. It is no turn (no seq, no owner mark, never quoted as the owner's
words). Optional in the parser because the token ships after the code. Map: `ENGINEERING.md` § 2.

### 5.6 Binding: `$project`

- `$project <slug> <type> [module[:param=value,...] ...]` in a Slack channel: binds the channel to the user's project `<slug>`; if no
  such project exists, creates it as that type with those modules (§5.7; the type and modules are ignored for an
  existing project). Creating copies the type's and the modules' skeletons into `projects/<slug>/` (refused, with the
  reason, when the workspace caps refuse or the composed template is invalid) and sets the execution setting
  (provider, tier, thinking effort) from the user's current main-agent setting.
- `$project add <module> [params]` attaches a module to the bound project (§5.7).
- `$project` alone shows the bound project; `$project list` lists the user's projects, the types and the modules;
  `$project model <tier> [thinking]` changes the project's setting, effective from the next session generation, so a
  session never changes model midway.
- `$project off` folds the session and unbinds; the project and its files stay.
- Refused in the user's primary channel (the reverse of `$primary`'s existing refusal) and in a channel bound to an
  agent; `$agent <type>` and `$agent off` refuse a channel bound to a project. Binding a project that is bound
  elsewhere moves it; this is also how a project whose channel was archived or deleted gets a new one.
- **Two stores, no shared transaction.** The binding lives in the channel-binding store and the bound channel in the
  project record. The binding is the source of truth for routing; the project's `bound_channel` follows it. Bind
  writes the binding, then the project record; unbind deletes the binding, then clears the record. A crash between the
  two leaves a record pointing at a channel with no binding (or at an old channel), which every reader treats as "no
  channel" and the next `$project` repairs.
- **The binding is the start point.** The channel's ordinary session (`"{user}:{channel}"`) is handed to consolidation
  whole through the existing overflow path and closed, so it does not sit unread until its 90-day expiry. Order does
  not matter for routing: `OverflowRoutingService` reroutes only companion bindings, and a project binding routes to
  the main consolidation like an unbound channel.
- The slug follows the workspace path rules (`parse_workspace_path`): lower-case letters, digits and hyphens.

**Delta as built (2026-12-02, slice C2).** Where the text above and the code differ, the code is this:
- *Grammar* (`src/domain/project_command.py`): `$project` (status), `$project list`, `$project off`, `$project add
  <module>`, `$project <slug> [<type> [<module> ...]]`; a module is `name` or `name:k=v,v2,k2=v3` (split at the first
  `:`; a bare item adds a value to the current key; `prefix` is upper-cased). `add`, `list`, `off`, `save`, `brief`,
  `rules` and `model` are reserved and never name a project; `brief`, `rules` and `model` answer "not available yet";
  `$project save <code>` is the owner's save of a draft (§11).
- *Modes (2026-12-07, `decisions/project_mode_history.md`).* A goal or an area is created with a mode, as a mode word in
  the type position: `$project <slug> goal-shaping`, the parser unchanged (a mode value carries its type). `$project mode
  <value>` sets the mode of the bound project (the typed command is the owner's confirmation); `mode` joins the
  reserved words. The history is append-only on the record (`Project.modes`); a change starts no generation.
- *Subprojects (2026-12-08, `decisions/project_subprojects.md`).* `$project mode Sn <value>` sets the mode of the
  channel's project's subproject `Sn` (its id, any case), checked against the subproject's own type; `$project
  subprojects` lists every subproject, open ones first, closed ones with their summaries; `subprojects` joins the
  reserved words.
- *Placement:* parsing is pure domain, the flows are `ProjectCommandService` (`src/services/`), the handler only
  dispatches and renders (it gets the service through `CommandServices.project_commands`, no new constructor argument).
- *Not built:* `$project model` (Smart reads the record's setting on every turn and nothing applies a pending one at
  the cut: it needs a record field and a `commit_cut` change); how the owner writes `rules.md` and the Brief (parked by
  the owner). Creation never creates `rules.md` (no background write may: `is_owner_only_path`); a missing `rules.md`
  reads as no rules. A catalogue of kind `rules` is refused by the composition (`parse_ledger`).
- *Every BIND* (create, bind existing, move, already bound; typed or as a mention) is checked before anything is
  written, and a refusal writes nothing: not a DM or group conversation, not public, not shared outside the workspace
  (Slack `conversations.info` through the new `ChatChannelInfoPort`; a failed lookup refuses, fail closed); the owner
  has a `$primary`, it is not this channel, and this channel is no other user's primary
  (`NotificationStatePort.primary_users_of`, the one cross-tenant read, never named in a reply); the channel holds no
  agent binding and no other project. A channel already bound that fails the checks stays bound and the reply says so.
  The visibility part (public, shared, group conversation by lookup, a failed lookup) and the member count are built
  but **off by default** (owner decision 2026-12-02: out of project scope; a general channel-visibility feature will be
  designed for every channel); `PROJECT_CHANNEL_VISIBILITY_CHECK=1` switches them on (`docs/07_deployment/README.md`).
  With the check on, the reply names the members besides the owner and the bot, read at bind time. (As built it gives their number, people
  and apps together, from the platform's member count, not their names: `ChannelInfo.others`.)
- *Order:* a move unbinds the old channel (`unbind_if`, only while it still holds this project) before the new binding
  is written; the binding (`bind_if_absent`, conditional and transactional) is written before the record. A binding
  that appeared after the check wins: the record's channel is cleared whenever `bind_if_absent` loses, and the reply
  names what the channel holds now, adding that the project is left with no channel when the command created it or
  unbound its old channel. A lost `unbind_if` writes nothing: in a move the old channel no longer holds the project
  and the bind goes on; `$project off` answers that the channel is not bound. `$agent`'s two writes are
  conditional too (`bind_if_absent` replacing only an agent binding, `unbind_if` on an agent binding).
- *Files:* creation copies the type skeleton (minus `rules.md`), inserts the modules' `state.md` sections before
  Handoff, adds the module skeletons (placeholders filled), checks `state.md` against the composed template, then
  writes every file stamped `background:project_create` (an earlier attempt's files are reused) and only then the
  record. ADD writes the module's files (`background:project_attach`), records the module (`attach_module`, refused
  while a fold's output is stored or when another attach landed), then inserts its sections into the live `state.md`
  under the generation read (a failure is logged; the next fold re-creates missing sections). The project block's
  procedure is the type's `SKILL.md` followed by each distinct module's `AGENT.md`; an attach rebuilds it at the next
  turn.
- *Hand-off:* every BIND hands the channel's ordinary session to the main consolidation through the overflow route in
  chunks of the consolidation batch size, each cut only after its hand-off; a failure keeps the rest and the same
  command retries it. The same hand-off runs for every other user's session in the channel, through their own user id.
- *OFF* requests the unbind fold, then unbinds conditionally; it runs no visibility or primary check. *LIST* answers
  only in the owner's primary chat (any platform), since it names every project and its channel.
- *Safety net:* the last-active fallback of `UserNotificationService.resolve_channel` skips a project's workroom (any
  owner's); reachable only when a stored primary is gone. The lock notice to every stored channel is unchanged.
- *No index:* `primary_users_of` and `list_projects` are one-field equalities on Firestore's automatic indexes; the
  attach and the conditional binding writes are document transactions.

**Delta as built (2026-12-02, conversational management, slice S1).** The owner no longer has to remember a type, a
module or a tier: a projects specialist behind the internal intent `manage_project` (offered by Smart only on the
owner's interactive Slack turn in his project's channel, an unbound channel that passes every BIND check, or his
primary chat) proposes a new project (name, type, modules, Brief, provider, tier and effort, each with a reason, the
model's cost class and ratio to the main setting) or the bind of an existing one, as a project draft of kind `create`
or `bind`; the owner's click re-runs every check and writes through the `$project` create and bind code, the Brief
inserted into the skeleton and the chosen execution stored instead of a copy of the main setting. `$project
model|brief|rules` answer "tell me in the project's channel; I'll propose it". The catalogue and the cost table are
built by code (built packages only; `MODEL_TIERS` and `billing.py` prices with fixed class thresholds). Map:
`docs/05_building_blocks/project_channels/ENGINEERING.md` § 8.

**Delta as built (2026-12-02, the lead rails).** The bot leads a project instead of mirroring the owner (alek-ops
design `project_lead_rails.md`). The type skills open with that role and state the code-kept gates once (Save on a
draft, status on the owner's word, `state.md`/`log.md` refused to the agent's tool, setup changes through the projects
specialist) in place of the fences that repeated them; a first-session section sets the project up from the owner's
opening message, and a later-session section holds the plan against the milestones. The Brief (and an Area's
Standard) is drafted whole, the owner's settled points in his words and every open part a proposal named in the
reason; the specialist proposes the Brief the same way. The project block says when the project was never folded
(generation 0), so the first-session setup keys on code, not on the skeleton's placeholders. The Goal Brief gains a
`Resources` line. The type `FOLD.md` texts follow the fold token's `owner_drafts`: the fold proposes, never writes,
the owner-only section. The rails also carry the ways of working (alek-ops design `project_ways_of_working.md`): the
type skills name the terms of the craft (finish line, milestone with what counts as reached, backward plan, pace and
re-estimate, slip options, cycle and cycle goal, next step, Now list with a work-in-progress limit of three, Waiting
for, parked, measurement, weekly review, retrospective, timebox, fresh start; for an Area the standard and cadence
checks in place of the milestone terms), choose the way of working at setup from the shape of the work, and give each
later session its moves; no board is replicated, a connected one is read at reviews. Template and code: the core's
Next step holds at most three lines (a regenerated section's `max_lines`, checked at the fold); a Goal gains `Parked`
(`PK`, cap 3; the Area's `Ideas` is its parked list); Goal and Area gain the agent's own `Agenda` (`AG`, cap 5,
`move · trigger · since`, a retire needs a reason); the Goal Due view also lists Waiting for entries from their chase
day on, so the owner's own commitments surface on their day; Focus carries the cycle goal and its end date (fold
text). States written before gain the new sections at their next fold. The fold token's opening says precisely what
the next session has in view: `state.md`, the newest part of the log (`recent_log`), the kept turns.

**Delta as built (2026-12-02, knowledge kept across sessions).** What the project knows outlasts the session the way a
careful lead's notes do (alek-ops design `project_lead_rails.md` §6, holes H1, H3-H9, H13; H2 and the binary folder
are a parallel slice). A decision item is `decision · since:date · basis`: the basis is the owner's words quoted,
each quote found by code in an owner turn of the folded session, or `accepted your proposal: <wording>`, his yes to
a proposal; silence or a change of topic is no agreement; every added decision has a `[decision]` log line; a
field-less decision line from before stays valid as the decision alone (no migration). A Goal gets notes
(`notes/<subject>.md`, a `Notes` hub, the hub-link check generalised from Area's Topics); every note point is dated
and marked by what it rests on, a correction is added beside what it corrects, and code leads each fold's batch with a
dated line. Goal lessons may be written at any fold and are reviewed whole when the status becomes reached or dropped.
The Goal Brief gains `Starting point`; later measurements go into progress log lines with their number. A dictated
or approved text is saved as a file in the project's folder and linked by the fold. The owner's own commitment with a
day goes into Waiting for with him as who; the agreed rhythm is a decision. Every new Goal and Area starts with a
`materials` catalogue (`ref · use`; the type pack's `start_modules`, added at creation in one place), a `workspace:`
ref must name a file of the project's folder (fold check), texts live under `materials/` and binaries under `files/`;
the Area's suggested `sources` gave way to `materials` and keeps its prefix for projects that have one. Existing
projects keep their modules. Map: `docs/05_building_blocks/project_channels/ENGINEERING.md` § 4 and § 6.

**Delta as built (2026-12-02, close and reopen).** The text above has no end for a project; the code is this. The
owner closes a project through the projects specialist (draft kind `archive`, button "Close project"), in its channel
or by name in his primary chat, with an outcome from the type's `close_statuses` (a Goal: `reached` or `dropped`; an
Area: `closed`, a final status added for it). The click records the close on the record (`archived`; refused while a
fold's output is stored), writes the outcome into the Passport's status line, requests the `close` fold (the last one:
its status is the outcome, it proposes no owner text, and a fold begun before the close stores nothing) and releases
the channel as OFF does. A closed project keeps its files and its name, is listed apart, and is changed by nothing
until it is reopened by a bind proposal of it (`BindPayload.reopens`). `$project` gains no word: a BIND of a closed
project is refused. Reminders tied to the project are left as they are; when it has open ones, they are listed in the
owner's primary chat with the question what to keep, move or cancel, stored in that session as a bare `[System: …]`
frame plus the message (the memory-review pair; the consolidator discards it by its own rule), so Smart works the
owner's answer. Deleting a closed project's data is not built.
Map: `docs/05_building_blocks/project_channels/ENGINEERING.md` § 9.

**Delta as built (2026-12-03, the turn after a save).** The owner's press of a draft's Save button (or `$project save
CODE`) used to change the project and re-draw the button while Smart heard of it only on his next message, so a step
agreed before the press waited. Now, after the save has written or been refused for good, one worker task starts one
background Smart turn in the place the proposal was made; it carries his choice, its result and what changed, and Smart
answers once and goes on with the agreed step. History keeps a bare `[System: …]` frame naming the press (the
consolidator discards the pair by its own rule; the fold reads it as the owner's yes to that proposal); the details
reach the model keyed and turn-local. A redelivered event runs nothing (a mark per draft and outcome). The turn is not
interactive, so it can propose nothing. No turn follows an unbind, a close, a switch that starts fresh, or a refusal
that keeps the button. Cost: one Smart turn per such press. Map: `ENGINEERING.md` § 7, "The turn after a save".

**Delta as built (2026-12-03, a project's title and aliases).** The slug was the project's only name, so the owner had
to repeat an id the bot made up, in Latin, and a project he named his own way from another channel was not found. The
slug stays the immutable id (record, folder, session, links); the record gains an editable `title`, shown first in
lists, status, proposals and their replies ("Title (`slug`)"), and optional `aliases`. The specialist's lookups take
any of these names; words that name no project exactly are never resolved: the owner is asked (the near projects are
listed only in his main chat). The names of all his projects, closed ones included, are one namespace, so a name
always leads to one project and a closed project is reopened by its name. A new draft kind `rename` changes only the
names, never the id, files or binding, and is frozen while the project is closed. Existing projects are not offered a
title: they keep showing their slug until the owner asks for a rename. Map: `ENGINEERING.md` § 8, "Names".

**Delta as built (2026-12-04, a project's description).** With several projects the list named them but did not say
which work each was. The record gains an optional one-sentence `description`, proposed with every new project and
changed through the `rename` draft (its payload carries it beside the names), written only by the owner's save, never by
the fold; the specialist's list shows it on each project's line. A project made before it reads "no description yet"
and is offered one once, the first time it matters to the owner (the same-proposal refusal per place and generation is
the code guard). Map: `ENGINEERING.md` § 8, "Names".

**Delta as built (2026-12-03, per-project spend, S6).** The RFC counts a project's cost only as the model it runs on;
the owner could not see what one cost. Every execution that is a project's work now also adds its cost to the
project's own spend record, beside the account's counters: by kind (`turn`: the turns in the project's history with
every specialist they call, owner, member and background; `fold`; `keepalive`), per UTC day. The kind is a tag the
outermost execution sets (from its `history_session_id`, or the fold and keep-alive agents' own) and every execution
under it keeps. `$project` status adds the last 7 days, the total since counting began and the split by kind, and the
projects specialist's `get_project` carries the same facts. Owner decisions: the breakdown by kind; "since" is the
deploy of this slice (no backfill); the week rolls (today and the 6 days before); display only, no caps. Map:
`ENGINEERING.md` § 11. A fourth kind, `plan_check`, is a coaching programme's plan check
(`COACHING_PLATFORM_RFC.md` §5.3.6), shown only in a project that paid for one.

### 5.7 Templates: project types and modules

**Why types, not topics.** A template named after a topic (an olympiad, a novel) fits one project and is rebuilt for
the next. What a project needs from its files follows from the shape of the work, not from its subject, and
established classifications already separate those shapes. PARA (Projects / Areas / Resources / Archives) and GTD
(projects, areas of focus, reference) separate work aimed at an outcome that ends from a zone kept up with no end, and
both from reference material. Case management (OMG CMMN) describes knowledge-intensive work driven by outside events,
whose path is not known ahead and which can reopen. Writers keep a story bible so that a long body of work stays
consistent with itself. The four types follow those lines. What PARA calls resources is held by an Area (one with no
standard to keep) or a Catalogue; archives are not a type, since a project never closes by itself (§2). Research is not
a type either: a Goal with a Catalogue of sources covers it until a real project shows otherwise. What cuts across
types — a register of people or events, material to be learned and reviewed — is a module, defined once and attached
wherever it is needed: work toward a result that also needs material committed to memory is a Goal with Learning, plus the
owner's few lines.

**Grounding.** The structure below follows published practice:
- PARA (https://fortelabs.com/blog/para) and the GTD weekly review checklist (https://gettingthingsdone.com): the
  types; Waiting for and Recurring checks; a next step that is never empty while the work is live.
- Architecture decision records (https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions): one short
  entry per decision, replaced by a newer one that names it, never edited away.
- The PRINCE2 project log (https://prince2.wiki/management-products/project-log): an append-only log beside the state.
- A litigation chronology skill
  (https://raw.githubusercontent.com/anthropics/claude-for-legal/main/litigation-legal/skills/chronology/SKILL.md): the
  event date apart from the entry date, a source and a provenance per event, a correction as a new entry, a
  contradiction kept and flagged rather than resolved.
- Series bibles of long fiction: each canon fact with where it was established; open threads with their intended
  resolution.
- Agent memory files (Cline's memory bank, https://docs.cline.bot/features/memory-bank; Claude Code's memory files): a
  short current-context file read at every start, durable knowledge kept in separate files.
- ACE, agentic context engineering (https://arxiv.org/abs/2510.04618): whole rewrites of a context by a model shrink
  it and lose accuracy ("context collapse", "brevity bias"); incremental edits by item keep it. Recursive
  summarisation of long dialogue (https://arxiv.org/abs/2308.15022): a summary rewritten at each step carries a long
  conversation forward — the role this RFC gives only to the short regenerated sections.
- Anki leeches (https://docs.ankiweb.net/leeches.html): an item that keeps lapsing is taken out for rework instead of
  being shown again.

**Storage classes.** Every piece of a project's files is one of four classes; the class says who writes it and how.
- *Regenerated* — a `state.md` section rewritten whole at each fold. It holds only short current-status text (Passport,
  Focus, Due, Next step, Handoff, Goal's Progress, Case's Current status and Gaps, Learning's Recurring mistakes).
  Durable knowledge never lives in a regenerated section: per ACE, a model's whole rewrite shrinks what it rewrites. A
  regenerated section whose content is derived — from dates, counts or other files — is a code view, written by code,
  never by the model: Passport, Due, Case's Gaps, Recurring mistakes. A view with nothing to show holds one line saying
  so.
- *Itemised* — a `state.md` section of lines, each led by a stable id, merged by id (`add`, `update`, `retire`); a
  retired item leaves a `[retired]` log line written by code.
- *Owner-only* — a `state.md` section the fold never writes. When the session clearly set what it should say, the fold
  may write a `[proposal]` log line with suggested text; in a chat-only flow these sections would otherwise stay empty.
- *Registry* — a keyed file outside `state.md`, one record per line led by its id, updated in place by id (a Catalogue,
  Learning's review and mistake files, Case's chronology). It is read on demand with the workspace tool and never
  loaded whole into a prompt: the fold instruction carries only the lines whose ids appear in the session (in its text
  or its tool activity on that file) and the views code computes from it (Due, Recurring mistakes). Code reads the whole file for its
  checks. A registry can be declared append-only (the chronology): its rows are never edited.

Besides these, `log.md` and the Area topic notes are append-only files: the fold appends to them and never rewrites
them. `rules.md` holds the user's own lines; the fold never edits it.

**Rules for every type** (checked by code where marked):
- Anything derived from dates is computed by code, never carried as model text: the Passport (the status the fold
  proposed, last fold, counts of open items and of what is due, the nearest date and its distance), the Due view, Case's
  date gaps, Learning's due dates.
- Due is one code view per type: Goal — milestones near or past their target date; Case — deadlines; Area — recurring
  checks due or overdue; with Learning attached, the review items due as well. Work has no Due view of its own and gets
  the section only with Learning.
- Status values are fixed per type in its `template.yaml`: Goal active / paused / reached / dropped; Work active /
  paused / done; Area active / dormant; Case open / waiting / resolved — a resolved Case reopens by a fold setting it
  open. The fold proposes the status in `status`; code shows it in the Passport.
- A regenerated section that shrinks sharply after a long session is flagged as a warning, not a violation (code). Handoff
  is not, where the type gives the fold its records (hook 8): there it is written anew at every fold by design.
- Next step is never empty (the core already refuses an empty regenerated section).
- A decision is one line; longer reasoning goes to a topic file or the log. Retiring a `D` item requires a reason, and
  when a newer decision replaces it the reason names it (`superseded by D12`), which must exist (code).
- Members' words are context, never the owner's decisions, canon, or owner-sourced events; where a record carries a
  provenance (Case chronology, Catalogue), a member's message is recorded as `member`.

**One core, four presets.** Code holds one shared core of `state.md` sections; a type is a preset over it: a pack of
sections placed inside the core, its log tags, its `SKILL.md` and `FOLD.md`. The core, in order:

| Section | Class | Holds |
|---|---|---|
| Passport | regenerated, by code | name, type, status, last fold, counts, the nearest date |
| Brief (titled Standard in an Area) | owner-only | the purpose; the done criteria, or for an Area the standard to maintain; what is out of scope; constraints |
| Focus | regenerated | what the work is on now |
| Due | regenerated, by code (absent in a Work without Learning) | what is near or past its date, per type |
| *the type's pack* | | |
| Decisions in force | itemised, `D` | one line per decision |
| Open questions | itemised, `OQ` | one line per question |
| Next step | regenerated, never empty | the next concrete action |
| *the modules' sections, in attach order* | | |
| Handoff | regenerated, always last | what was in flight at the pause |

**The four types.**

| Type | What it mainly holds | The skill's focus | The fold's focus | Status values |
|---|---|---|---|---|
| Goal | progress toward a result | the next step toward the result; the plan kept honest against progress | moves milestones and progress, records decisions, sets the next step; writes Lessons when the work shows one, and the closing fold reviews them whole | active / paused / reached / dropped |
| Work | a created or produced body of work (a novel, a design) | new material consistent with the canon; the work's own text written into its files | keeps new material consistent with the canon, moves unit statuses, opens and closes threads; flags a contradiction with the canon (a warning and a log line), never edits the canon silently; never rewrites the work's own files | active / paused / done |
| Area | an ongoing zone with no end — a standard kept, or a topic of interest with no standard | understanding built up; checks kept on cadence | distils new material into topic notes and the topic hub; never records "progress" | active / dormant |
| Case | an open matter driven by outside events | the current status and the next deadline | adds events to the chronology, recomputes status and deadlines, keeps the missing documents; keeps contradictions, never resolves them | open / waiting / resolved; reopens to open |

| Type | The pack (class; id prefix: fields) | Other files | Catalogue instances it expects | Log tags beside the core's |
|---|---|---|---|---|
| Goal | Milestones (itemised; `MS`: milestone · target date · status) · Progress (regenerated) · Risks (itemised; `RK`; at most 7) · Waiting for (itemised; `WF`: who · what · since · next check) · Lessons (itemised; `LS`; written by the fold at any fold where the session shows a change to how the work is done, and reviewed whole by the closing fold — the owner's close, §5.6 delta, ends the project; it never closes by itself) | — | — | `progress`, `milestone`, `risk`, `waiting`, `lesson` |
| Work | Voice and rules (owner-only) · Canon (itemised; `C`: fact · where it was established) · Outline (itemised; `PT`: unit · draft / revision / done) · Open threads (itemised; `TH`: thread · introduced where · intended resolution · status) | the work's own text, files the agent writes; the fold never rewrites them | characters (`CH`), places (`PL`), terms (`GL`) | `draft`, `revision`, `canon`, `thread`, `contradiction` |
| Area | Topics (itemised; `T`: one line · link to `topics/<topic>.md` — a hub) · Recurring checks (itemised; `RC`: what · cadence · last done) · Ideas (itemised; `ID`; capped: over the cap the fold retires the oldest itself, code only enforces the cap) · Spawned goals (itemised; `SG`: pointer to a Goal project) | `topics/<topic>.md`: the agent writes it while working; the fold appends distilled points (creating it for a new topic), never rewrites it | glossary (`GL`), sources (`SR`) | `note`, `check`, `idea`, `spawn` |
| Case | Current status (regenerated) · Deadlines (itemised; `DL`: date · what · source of the deadline · consequence · status) · Issues (itemised; `IS`) · Waiting for (itemised; `WF`) · Missing documents (itemised; `MD`: documents expected but not yet in hand, kept by the model) · Gaps (regenerated, by code: date ranges of the chronology with no events) | `chronology.md`, an append-only registry apart from `log.md`: `EV` id · event date · entry date · event · source · provenance (owner / document / member / inferred) · significance | parties (`PA`), documents (`DC`) | `event`, `deadline`, `issue`, `waiting`, `status`, `contradiction` |

The core's log tags are `decision`, `question`, `proposal`, `retired`. A catalogue instance a type expects is
suggested at creation, not attached by force, under the prefix shown.

Type checks after the fold, beside the core's: Area — every Topics item links a note file that exists; Work — no
fold output touches the work's own files, and a canon contradiction is a warning and a log line; Case — no
chronology row changed or vanished since the previous fold; a correction is a new row naming the row it corrects, and
two rows that contradict each other both stay, the newer marked `contradicts EV7` with a log line. Case reminders are
set by code, not by the model's text: after the commit, one reminder per open deadline, with `project_slug` (§5.8),
keyed by the deadline's id so a retried fold does not duplicate it — the one fold effect outside the workspace; its
exact shape is settled when Case is built.

**The two modules.**

| Module | Parameters at attach | Files (registry; record fields) | Adds to `state.md` | The agent, while working | The fold | Checks after the fold |
|---|---|---|---|---|---|---|
| Catalogue | the entity kind, its own fields, an optional id prefix; several catalogues per project, each under its own prefix | `<kind>.md`: id · canonical name · aliases · the kind's fields · one-line description · status (active / inactive / merged→id) · first seen · last updated · provenance | — | searches name and aliases before creating; creates a record only for a named entity expected to recur; updates by id | adds records the session shows and the agent missed, under the same rules; merges duplicates: keeps the older id, adds the other's name to its aliases, marks the other `merged→` the kept id; never deletes | ids unique; every line parses in the declared fields; no id the previous fold saw has vanished; `merged→` names an existing id; a new record whose name or alias equals an existing record's name or alias is refused as a likely duplicate |
| Learning | — | `review.md` (`Q`): id · item or ref · key idea · topic · box · due · last reviewed · last result (pass / partial / fail) · lapses; `mistakes.md` (`M`): id · date · ref · topic · cause (concept / method / careless / misread / time) · what · why · correct approach · prevention rule · times seen · status (open / fixed) | its review items due within the module's window, in the core Due view (in a Work, Learning brings the Due section at its core place, after Focus) · Recurring mistakes (regenerated, by code: open mistakes seen twice or more, and review items past the module's lapse count, marked for rework) | records each review's date and result only; records mistakes and raises their times seen | repairs records only where a check flagged them | as for Catalogue, on both files; box, due and lapses are code's: at each fold code applies each review recorded since the previous fold — Leitner boxes with fixed intervals, a pass moves the item up a box, a fail back to the first, a lapse counted — and sets the due date |

A catalogue's prefix is at least two letters: the expected instances have fixed ones (above); any other is derived
from its kind (its first two letters, upper-case) unless given. A prefix that collides with a core, pack or other
registry prefix is refused; the fixed ones clash with none (core `D`, `OQ`; packs `MS`, `RK`, `WF`, `LS`, `C`, `PT`,
`TH`, `T`, `RC`, `ID`, `SG`, `DL`, `IS`, `MD`; registries `EV`, `Q`, `M`).

**Delta (2026-12-08, decision `project_catalogue_tool.md`): the agent's records are built by code.** The agent no longer
writes a Catalogue's or Learning's record line with the workspace tool: Smart's `catalogue` and `learning` tools take
what the record is about (a name, aliases, a description, the kind's fields; a review item, its key idea, a review's
result; a mistake's cause, what, why, approach and rule, that it recurred) and code builds the line: the id the fold
would give, today's dates, the starting status, box, due and lapses, times seen, and a catalogue record's provenance
from the run. "Searches name and aliases before creating" in the table above is code's now: an add whose name or alias
equals a live record's writes nothing and returns that record. A `workspace:` ref is checked against the project's
folder when written; a workspace `delete` of a project file removes the catalogue records naming it. In a run that
declares the tools, the workspace tool refuses a text write to those registries. The fold's rules and checks are
unchanged.

**Composition.** The project record names the type and the attached modules with their parameters (§4). Code composes
the project's template: the core with the type's pack, then each module's sections before Handoff; the core's and the
type's log tags with the modules'; the modules' and the type's registries. The result has the shape the template spec
reads (`parse_project_template`, `src/domain/project_template.py`), which already refuses an id prefix used twice
across sections and ledgers, so a colliding composition is refused at creation or attach with the reason. The project
block (§5.3) holds the type's `SKILL.md`, then the procedure every type shares (`src/skills/projects/common/SKILL.md`),
then each module's agent rule lines; the fold instruction (§5.5) holds
the type's `FOLD.md`, each module's fold rule lines, and the registry lines and computed views described above. Where
this RFC says the template's skill, fold instructions, section list or cap, it means these composed ones. Every rule
line follows the prompt rule in `CLAUDE.md`: it says what the file is for and who reads it downstream before it says
what to do.

**Packages.** Both kinds are loaded at startup next to the system skills and never shown in the skills catalog.
- A type: `src/skills/projects/types/<type>/` —
  - `SKILL.md` — how to work in this kind of room (it explains first, then rules), including: answer off-topic
    requests in place; recall where work stopped only when the opening is open-ended or contradicts earlier decisions;
    members' messages are context, answer the owner; write registry rows while working; never rewrite `state.md` (the
    fold owns it); look in the transcript archive before asking the owner to repeat something. The Area skill says
    that an Area may also be a topic of interest with no standard to keep.
  - `FOLD.md` — what this kind of work must keep through a fold.
  - `template.yaml` — the type's pack (sections, classes, prefixes, caps), its status values, its Due view, its log
    tags, its registries.
  - `skeleton/` — the starting files.
  - `VOICE.md` — how to work on this kind of project in a call; added in the next phase (§9).
- A module: `src/skills/projects/modules/<module>/` — `module.yaml` (its parameters, its registries and their record
  fields, the `state.md` sections it adds, its log tags, which checks apply), `AGENT.md` (rule lines for the agent:
  how to fill the module's files while working), `FOLD.md` (rule lines for the fold: what to repair), `skeleton/`. A
  module brings no code: its checks are chosen from the generic set the fold core runs. A module that needed a new kind
  of check would be a code change and is designed as one.

**What the fold core must grow (C1).** The pure fold core on main (`src/domain/project_template.py`,
`src/domain/project_fold.py`) covers the three `state.md` classes, prefix uniqueness, item caps and the refusal of an
empty regenerated section. Phase C's first slice extends it, without changing what it already checks:
- the fold JSON keys `status`, `records` and `appends` (today `_FOLD_KEYS` and `parse_fold_output` refuse any key
  they do not know);
- `LedgerFile(path, id_prefix)` becomes the registry entry: the field list, the record format, the status vocabulary
  (active / inactive / merged→id), whether rows may be edited (the chronology's may not), and the fields code owns;
- the status values per type in `template.yaml`, and `status` checked against them;
- a regenerated section marked as a code view, so the model's `sections` may not carry it; the views themselves
  (Passport, Due per type, Case's Gaps, Recurring mistakes);
- a retire edit carries a reason (today it carries no text); the core decision rules: a `D` retire requires one, and
  `superseded by D<n>` must name an existing decision;
- the shrink warning (the core already returns warnings beside violations);
- the module checks — Catalogue: ids unique, every line parses, no id vanished, `merged→` names an existing id, a new
  name or alias equal to an existing one refused; Learning: the same on both files, and the Leitner step (each review
  recorded since the previous fold moves its item's box, sets its due date, counts a lapse; past the lapse count the
  item surfaces for rework);
- the type checks — Area: every Topics item links an existing note; Work: no fold output touches the work's own files,
  a canon contradiction is a warning and a log line; Case: the chronology append-only, corrections and contradictions
  marked;
- the shared core and the type packs, composed by code, with catalogue prefixes of two letters or more;
- outside the pure core, in the fold runner: the Case reminders from open deadlines after the commit, keyed by the
  deadline's id.

**Attaching.** `$project <slug> <type> [module[:param=value,...] ...]` names the modules at creation, a parameter
written like `catalogue:kind=characters`; `$project add <module> [params]` attaches one later, for example a catalogue
of people with a role and a contact, or a catalogue of events. The exact parsing is settled in slice C2 of the delivery
plan. Attaching to an existing project validates the new composition,
copies the module's skeleton (refused when a file of that name exists), inserts the module's empty sections into
`state.md` before Handoff by a background write — the only writer of `state.md` besides the fold, and a structural one
— and adds the module's rule lines to the project block, which refreshes at the next turn like a change to `rules.md`
(§5.3). The next fold uses the new composition. Detaching is not offered; switching a project's type is an open
question (§11).

**Delivery order.** Goal and Area with both modules first (phase C); Work and Case next, on the same parts — packs of
data, the chronology registry and the Case reminders. Further modules only when a real project needs one.

Structure is ASCII English (headings, ids, tags, keys, dates); content is in the language of the work.

**Delta as built (2026-12-02, conversational management, slices S2-S5).** Where the text above and the code differ,
the code is this. In a project's channel the projects specialist (§5.6 delta) proposes four changes, each a project
draft with its own button whose click re-runs every check:
- *Attach* (`attach`): today's ADD. Refused while a fold is pending or when the project's modules changed since the
  proposal. The type packs tell the specialist to offer a fitting module once, when the work keeps returning to a kind
  of named thing or to material to recall.
- *Detach* (`detach`), which the text above does not offer: the module leaves the record only (`detach_module`, a
  transaction, refused while a fold is pending or when the modules changed). Its files stay as plain files nobody
  keeps up; its `state.md` sections leave at the next fold (`apply_fold(dropped_headings=...)`, which also skips their
  ids in the vanished-id check). The proposal tells the owner what stays and what goes.
- *Re-attach*: a module file already in the folder is adopted, not refused as the text above says, when it is one of
  the module's registries and still parses (`check_registry`); a registry that does not parse refuses the attach with
  the first problem, and any other file of that name still refuses it.
- *Model* (`model`): another provider, tier and effort, with the cost class, the ratio to the main setting, the
  trade-off and the one-time cost (the first message on the new model reads the history without the cache). The click
  sets the execution at once (`set_execution(announce=True)`), and the next owner turn posts "from this message:
  <model>" in the channel (`model_notice`, claimed once). An optional second button, "Switch and start fresh", records
  the setting as pending and requests the `new` fold, as `$new`: the fold runs on the current model (its request frame
  is that model's) and its cut applies the new one; a fold that fails drops it and the owner is told the model did not
  switch; a plain switch meanwhile replaces it. No `$project model` command: the reserved word points to the proposal.
- *Unbind* (`unbind`): the click folds the session, then runs OFF; the project and its files stay, nothing is deleted.
`$project` keeps ADD and OFF as the fallback and gains nothing.
Map: `docs/05_building_blocks/project_channels/ENGINEERING.md` § 8.

### 5.8 Reminders and other writers

- `AgentNote` gains `project_slug`. The reminders intent's delegation context gains one field telling whether the
  reminder is about the current project; Smart fills it in a project channel, and code attaches the slug only when it
  is true and the turn is a project turn. Default: not about the project — the reminder fires in the primary channel,
  which is the safe side (it is delivered, just elsewhere).
- A reminder with `project_slug` fires into the project's bound channel and runs Smart on the project session with the
  project's setting; the run is stored as a background turn. If the project has no channel at fire time, it fires in
  the primary channel as today. `workspace_file` binds reminders to `state.md` or a registry (§5.7), never to `log.md`.
- Every other writer keeps resolving the primary or last-active channel and so never reaches a project session
  (memory-review questions, call summaries, reminder notices, daily reviews). Writers that use the platform session id
  of the current channel (skill-save notes, long-turn notices) are switched to the mode's session in the delivery
  plan. `$geo` stays refused in a project channel (pending the owner's confirmation).

**Delta as built (2026-12-02, slice C3).** Where the text above and the code differ, the code is this:
- *The flag.* The reminders intent's delegation context declares `about_this_project` (boolean). `NotesAgent` reads it
  by code, never through its model, and only on create: true in a project turn of the user's own project (its
  `history_session_id`) stores that project's slug on every reminder the commission creates
  (`reminder_project_slug`); the receipt adds "fires in project <slug>". Outside a project turn the flag changes
  nothing (logged). An update never changes `project_slug`.
- *Notices in the workroom (2026-12-03).* The set, updated and deleted notices of a project turn (an owner turn or a
  background run in the workroom) go to the turn's origin channel, the workroom; before they followed the service's
  chain and landed in the primary DM. Any other turn is unchanged.
- *Cross-project changes refused.* In a project's workroom an update or delete of a reminder of ANOTHER project is
  refused with a `Tool note:` (its runs continue that project's conversation, which this room's members do not read);
  the request's other changes stand. Ordinary reminders and this project's own stay changeable.
- *Firing.* `execute_reminder` passes the note's `project_slug` to `UserNotificationService.notify`, which looks the
  workroom up at fire time (`ProjectSessionTarget.workroom`: the record's bound channel, only while that channel's
  binding still names this owner and project). There the run goes on the project session, pinned to the project's
  setting (whose tier also sets its clock), and is stored as a background turn. The channel is checked again just
  before the post (`holds`); one that stopped being the project's gets the post in the owner's primary, the turn still
  stored in the project's session. A failed read of the project or its binding runs nothing (`project_read_failed`,
  500, Cloud Tasks retries).
- *Unbound project.* With no workroom the reminder fires in the owner's main channel; the alert carries a line saying
  whose reminder it is, where the project's files are, and that without a project block the project has no workroom
  now and the run is in the main channel.
- *`log.md` refused.* A `workspace_file` of `projects/<folder>/log.md` is refused at set time with the reason (only the
  fold appends to a project's log).
- *Fail closed.* `resolve_channel` answers None (nothing posted, logged at ERROR) when the primary or the last active
  channel's binding cannot be read, and `is_workroom` raises on a failed read, so no read error turns into a post in a
  channel members read. The set, updated and deleted notices stay in the main channel.

### 5.9 Memory and visibility

- Nothing in a project session reaches consolidation: there is no window, so no overflow hand-off, and the session
  never becomes the last-active channel. `propose_memory_facts` is not offered there.
- Smart reaches project files with the `workspace` tool it already has; the passport at the top of `state.md` answers
  "how is project X going" with a short view. The transcript archive is a set of workspace files like any other.
  Nothing is pushed into other channels.
- **Who reads which project's files** (delta 2026-12-14, the owner's decision of that day; built with
  `PROJECT_INBOX_RFC.md` §5 S5): a run of no project (the main chat, a call, an ordinary background run) reads every
  project's files; a run bound to a project (a turn or background run of its workroom, or its own reminder) reads its
  own project's files and everything that belongs to no project, never another project's folder. Writes follow
  `PROJECT_INBOX_RFC.md` §4.2: only the project's own runs write its folder. Both rules live in `parse_workspace_path`.

### 5.10 Placement (to be checked against `tests/unit/test_req_arch_01_hexagonal_isolation.py`)

| Piece | Layer |
|---|---|
| `Project`, `ProjectTurn`, the fold output model, the template composition from a type and modules, the state merge and the post-fold checks (pure), the cache lifetime class | `src/domain/` |
| `ProjectStorePort` | `src/ports/` |
| Firestore adapter (record, turns, folds, frames; Firestore only, §5.2 delta) | `src/adapters/` |
| `ProjectSessionService` (bind, load, append turn), `ProjectFoldTask` (the worker runner), the two background workspace writes | `src/services/` |
| `ProjectFoldAgent` | `src/agents/` |
| the type and module loader, the history reader that serves `project:` ids, wiring | `src/composition/` |
| `$project`, the project mode | `src/handlers/conversation_handler.py` |

## 6. Phases

- **A — project mode, storage, prompt.** `ProjectStorePort` and adapters, the `history_session_id` and
  `history_window` context settings and their consumers (§5.2), the project mode with its pinned execution setting,
  per-turn storage with tool activity and the prompt text kept apart, member turns, full-text history, the turn note
  and the provenance key per generation, the tool-result selection behind its switch, the cache lifetime class.
- **B — the fold.** Idle, ceiling and `$new` triggers, `ProjectFoldAgent`, the output through the answer, apply and
  checks, the two background writes, the archive files and the raised workspace caps, the commit, the last resort.
- **C — types, modules and binding.** The fold core's growth (C1, §5.7); the first types, Goal and Area, with the
  Catalogue and Learning modules and their composition; `$project` and `$project add`, closing the ordinary session at
  bind, reminders. Work and Case follow in later slices of C on the same parts, with the Case deadline reminders.
- **D — text tutor removal** (§8).
- **E — voice entry point** (§9): agreed, built after A–C.

A user can start using a project channel after A–C.

## 7. Alternatives rejected

- **A provider's server-side compaction** (Anthropic context management and compaction, OpenAI Responses
  compaction): the compacted block is signed or opaque and tied to one provider, which breaks provider rotation and
  the provider-neutral stored history.
- **A separate cheap summarizer model for the fold:** it would read the whole history uncached at full price, and the
  model that did the work knows best what mattered.
- **A fold output schema of its own:** it changes the request (on Claude the tool list, on Grok the tool's parameters)
  and loses the cache; the fold JSON rides inside the normal answer instead.
- **Setting the cache lifetime on the request from the agent:** it bypasses the caching proxy, breaks Gemini, and puts
  provider knowledge in an agent.
- **Fold timing per provider** (e.g. every 25 minutes on OpenAI): the product would behave differently per provider,
  and a half-hour pause inside live work would be cut.
- **A twelve-hour OpenAI cache:** more expensive than a cold fold at the timer.
- **Model by task complexity inside a project:** answers become less predictable, and every switch rebuilds the cache.
- **A free-form prose summary** instead of section edits by id: whole-document rewrites by a model lose detail
  abruptly (measured outside, "context collapse"); edits by stable id with a code check do not.
- **The live `state.md` in every prompt:** other writers would break the cache on every turn.
- **Deleting folded-away turns after a while:** the archive keeps them for as long as the project lives.
- **A separate archive store with its own search tool:** the workspace already versions, searches, views, exports
  and deletes files; its caps were arbitrary and are raised instead.
- **Keeping the companion agent:** a second agent with a second memory duplicates what skills and the workspace now do.

## 8. Text tutor removal (phase D)

Removed: `TutorAgent`, `TutorExtractorAgent`, their configs and manifest entries (`Intent.TUTOR_CHAT`, the `TUTOR`
descriptor), `CompanionRecord` and its memory and cache repositories (ports and adapters), the companion extraction
queue, batch and service, the companion context assembler, `CompanionConfig` and `ChannelBinding.companion_config`,
the companion branch of `OverflowRoutingService`, the companion window resolver, the two worker task types and the
hourly sweep job, three collections and the two companion indexes of the index config, the tutor prompt profiles and tokens, and their tests. The
`companion_channel` refusal in the fact-review rules goes with the field.

Built as described, with one deviation: the two worker task types are retired, not removed (they answer 200 and do
nothing while the live scheduler job exists; its lines are removed from the scheduler script). What is left for the owner, and why: `decisions/text_tutor_removed.md`.

Stays (shared with the voice companion): `CompanionExtractorRunner` minus its tutor entries, `CompanionExtractorPort`,
`EXTRACTION_TASK`, `LelikSummarizerAgent`, `CallTextFileService`, `CompanionTextMode` (used by consolidation
serialisation), and the voice tutor mode (`VoiceMode.TUTOR`, its profiles and persona) — a different thing that
shares a name.

The delivery plan holds the full inventory (files, tests, docs, collections, prompts, scheduler job). No live tutor
channel holds data worth migrating; the collections are deleted after the code.

## 9. Next phase: the voice entry point (agreed, not in the first delivery)

The voice companion becomes one more way into a project, with no channel of its own.

- **Opening a project by voice.** Lelik gets a local tool to open a project by name (a list when the name is
  unclear). Code, not a model, builds the answer: the type's voice skill (`VOICE.md` in the type package —
  how to work on this kind of project in a call) and a brief from `state.md`: the passport and focus, then by type —
  Goal: next step and Due; Work: open threads; Area: recent topics; Case: current status and the next deadline — plus
  Due and Recurring mistakes when Learning is attached. It answers in well under a second, unlike a delegation to Smart. Setup stays voice-first: no
  picker on the call page.
- **After the call.** The call summary (`LelikSummarizerAgent` through `CompanionExtractorRunner`) runs for a call
  that opened a project and appends an event to the project's `log.md`: a voice session took place, what was done, and
  the voice model's own conclusions, through `append_background`. The call never edits `state.md`: the next fold reads
  the event from the log, so the state keeps one content writer (attaching a module writes only structure, §5.7).
- **What it changes.** The language and manner of a lesson come from the project's voice skill instead of a persona
  fixed to one language; in time the separate voice tutor mode can become the plain voice companion with a project
  open.

## 10. Deltas from the concept

- The handoff note is the last section of `state.md`, not its own file (from the file-structure research).
- The concept, and the first revision of this RFC, had one template per topic (olympiad preparation first); the owner
  replaced it with four project types and attachable modules (§2, §5.7), so the first delivery builds Goal and Area
  with the Catalogue and Learning modules.
- The agent writes the registries while working. The research had the fold fix missed ledger rows; the first
  revision left that out to keep one writer per file. A module now brings it back where it asks for it (Catalogue:
  missed records and duplicates; Learning: what a check flagged), by id, never deleting, checked by code; the Area
  type's topic notes are appended to by the fold, never rewritten.
- Types are presets over one shared core of `state.md` sections (Passport, Brief, Focus, Due, Decisions in force,
  Open questions, Next step, Handoff), not four separate layouts (§5.7).
- Regenerated sections hold short current-status text only; durable knowledge is itemised or in registries, and a
  sharp shrink of a regenerated section is a warning (ACE's context collapse, §5.7).
- Everything derived from dates or counts — the Passport, Due, Case's Gaps, Recurring mistakes, Learning's boxes — is written by
  code; the model reports only results and status.
- A fourth storage class, the registry: keyed files read on demand, never loaded whole into a prompt; the fold sees
  only the lines the session touched.
- A retired decision carries a reason, and a superseding one names its successor (ADR practice).
- The fold proposes text for owner-only sections as `[proposal]` log lines instead of leaving them empty or writing
  them.
- A Case keeps its own append-only chronology apart from `log.md`, with event and entry dates, source and provenance;
  corrections are new rows, contradictions are kept and flagged.
- The concept's set-aside-and-confirm path for life facts is dropped (owner ruling); `propose_memory_facts` is off in
  project mode.
- The concept let the model follow task complexity; the owner fixed one model (a provider and tier) and thinking effort per project.
- The concept relied on the chat platform for the raw transcript; the owner added the project's own transcript
  archive, searchable by the agent.
- The skill's full text sits in the cached static prompt and the turn note near the end of the context points at it;
  the concept left open which of the two carries the text.
- The provenance key is drawn once per generation (§5.3, owner decision) — a delta to `SYSTEM_TURN_FINGERPRINT_RFC.md`.
- "Keep the previous version on failure" is met by checking before any write: a failing fold writes nothing, so no
  restore is needed.
- The session belongs to the project, so a rebound project continues its session.
- The critique's requirements are met as follows: tool results stored as text (§5.2); per-turn storage (§5.2); the
  idle timer counts owner turn starts only and a fold commits by compare-and-set (§5.5); other writers of project files
  do not reach the prompt (§5.3); a new channel mode (§5.1); other writers kept out (§5.8); the fold is a plain
  background task (§5.5); cross-turn cache by moving the per-turn parts (§5.3, §5.4).

## 11. Open questions

- **Switching a project's type** (a Goal that turns out to be an Area, a Case that becomes a Goal): not designed;
  the owner decides whether it is offered and what happens to the old pack's sections.
- **How the owner writes `rules.md` and the Brief: closed (owner decision 2026-12-02).** The bot drafts (Smart's
  `propose_project_text` on the owner's interactive turn in the project channel, the fold's `owner_drafts`), code
  checks, the owner saves by the Save button or `$project save CODE`; the save holds from the next message, a draft
  whose target changed since is refused as stale, and every project message (drafts and fold notices) goes to the
  project's channel. Caps: Brief 4,000 characters, `rules.md` 8,000, reason 400.
  `decisions/project_owner_texts_by_draft.md`.
One run reads a project session without the project's pinned execution (decided by the owner: left as is):
- **Other background runs delivered into a workroom: closed (owner decision 2026-12-02).** Every run `notify` routes into
  a project session (a project reminder, an external-task delivery, a deep-research notice) carries the project's
  execution setting, read fresh from the project record, so per-project budgets follow the pinned model; an unreadable
  record runs no model.
- **The Quick fallback of a failed project turn**: when Smart fails a
  project owner turn, the ordinary Quick fallback answers on Quick's own model, not the project's pinned execution,
  over the project history cut to Quick's window. Only a turn whose project record cannot be read runs no model at all
  (the owner gets a fixed localized notice and the message is stored unanswered).

Every other question raised while writing this RFC was decided by the owner (§2). Engineering choices left to the
build (the raised cap values, the turn-note wording, the fold instruction text) are settled in the
delivery plan.

## 12. Rollout and observation

The Firestore indexes for the new collections are created before the code that queries them deploys; the
`OUTPUT_FORMAT_PROJECT_FOLD` token is uploaded before phase B deploys; the bucket for live turn objects is
created with phase A. The first project types are Goal and Area with the Catalogue and Learning modules; Work and
Case follow (§6). After launch the things to watch are how often the ceiling fold fires (the measure for
switching on the tool-result selection, §5.2) and the share of cache reads in project sessions (`prompt_content`
carries cache read and write tokens per
call). For the project files: the shrink warnings on regenerated sections, the canon and chronology contradiction
flags, and `[proposal]` lines the owner never takes up.

Docs to update at implementation: `docs/05_building_blocks/conversation_sessions/README.md`,
`docs/05_building_blocks/agent_skills_workspace/README.md`, `docs/05_building_blocks/smart_orchestrator/ENGINEERING.md`,
`docs/07_deployment/SCHEDULERS.md`, `docs/08_concepts/DATABASE_SCHEMA.md`, the data export and deletion pages; the
companion pages and RFCs are marked obsolete in phase D; a decision record for the provenance key per generation and
one for the cache lifetime class.
