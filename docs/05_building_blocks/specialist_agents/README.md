<!-- human-doc
about:
  src/agents/
  src/agents/core/
  src/agents/infrastructure/
  src/infrastructure/agent_registry.py
  src/infrastructure/agent_manifest.py
  src/infrastructure/agent_coordinator.py
  src/infrastructure/agent_config.py
  src/infrastructure/delegation_engine.py
  src/domain/agent.py
  src/domain/delegation_timestamp.py
  src/domain/retry_policy.py
  src/handlers/agent_worker_handler.py
  src/composition/user_agent_factory.py
  src/ports/agent_factory_port.py
  src/services/agent_fallback_service.py
  src/utils/circuit_breaker.py
  src/utils/retry.py
-->
# Specialist agents: who does what, and how work is handed over

## What it is for

The system is not one model that does everything. A conversation is held by one orchestrator, and the orchestrator
hands parts of the work to specialists: one that searches memory, one that reads mail, one that works with the owner's
files, one that makes a document, and so on. Each specialist has its own instructions, its own tools, and its own
failure behaviour.

This block explains the cast, and the single mechanism by which an orchestrator reaches a specialist: delegation by
intent. An orchestrator says "I need this kind of thing done" and names an intent. A registry knows which specialist
owns that intent. The orchestrator never learns how the specialist works, or even where it runs.

It also holds what every agent shares: the way a request and a response look, the wrapper that protects every
execution (a failure counter, a time limit, a careful retry rule), the worker that runs slow work in the background,
and the chain that guarantees the user always gets something displayable.

What it is not. The tool loop that the orchestrator runs is described in [smart orchestrator](../smart_orchestrator/README.md).
Each specialist's own subject has its own page where it deserves one. Which model serves a specialist is in
[model providers](../model_providers/README.md). The step list for adding a specialist is a how-to procedure, not an
idea page.

### The roster

**Finding and remembering**

- **Memory search** looks through what the system knows about the owner and answers from facts. It is available to the
  orchestrators and to the voice companion. See [memory search](../memory_search/README.md).
- **Email** searches the owner's mail, reads a message, and opens its attachments. See [email](../email/README.md).
- **The drive specialist** is the one agent that works with the owner's long-term files: finding, opening, keeping,
  moving, changing and deleting them, and the notes the owner keeps on them. It works through its own tools and hands
  nothing further on. It never retries, because a retry could repeat a write. See [user drive](../user_drive/README.md).
- **File management** looks after the temporary files of a chat: files the owner uploaded, documents delivered. It can
  open one, delete one, or send one to the chat. See [file storage](../file_storage/README.md).
- **Web search** answers from the live internet and can fetch and read a given page. A place or route question is
  paired with the maps specialist automatically, because a web search and a maps lookup together answer questions
  about places better than either alone. The maps specialist (places, distances, weather) is not offered to models
  directly. See [web and maps search](../web_and_maps_search/README.md).
- **The light web lookup** is one fast grounded call, offered only to the voice companion, where speed matters more
  than depth.

**Calculating and managing**

- **Compute** runs real code for precise arithmetic, dates, finance and general numeric analysis, instead of letting a
  model guess. It only computes what it is told; it never looks anything up.
- **Tasks** manages the owner's personal to-do list. See [personal tasks](../personal_tasks/README.md).
- **Self-reminders** creates, changes and deletes the reminders that fire by themselves and start a fresh turn. It may
  call only the compute specialist. See [self reminders](../self_reminders/README.md).
- **The outside task specialist** hands work to the owner's own outside workers, and only after the owner confirms. It
  is hidden by default; the orchestrator adds it under its own conditions. See
  [external task queue](../external_task_queue/README.md).
- **Help** returns an overview of what the system can do. It is used when the owner asks "what can you do?".

**Making things**

- **Documents, PDFs and web pages** each have a specialist that plans and generates the file in the background and
  delivers it straight to the user. The Word document goes through a planner and an internal code generator. See
  [document generation](../document_generation/README.md).
- **Images and video** are generated and edited by their own specialists. Images finish in the background; video is
  accepted at once and delivered when it is ready. See [media generation](../media_generation/README.md).
- **Deep research** is built, but no model is offered it at present, so no run starts from a chat turn. See
  [deep research](../deep_research/README.md).

**Reached some other way**

- **The voice companion and the gateway to the full system.** The voice companion is never delegated to: voice
  webhooks reach it directly. When it needs more than a quick lookup it asks the gateway, which puts the request through
  the same front door as a chat message, so a phone call has all the powers of the chat. See
  [voice companion](../voice_companion/README.md).
- **Agents bound to a channel.** The domain researcher lives only in a channel the owner has bound to it, and is not
  offered to the orchestrators. The text language tutor was removed ([why](../../04_solution_strategy/decisions/text_tutor_removed.md)). See
  [bound channels](../companion_agents/README.md).
- **Workers that nobody delegates to.** Consolidation, the fact profiler, the query-slot planner, the mail card
  writer, the drive indexing readers and the transcriber are addressed by their own id or built by background runners.
  They have no intent and no model ever calls them. See [consolidation](../consolidation/README.md) and
  [drive indexing](../drive_indexing/README.md).

## How it fits

- The orchestrators are the callers; see [smart orchestrator](../smart_orchestrator/README.md).
- Slow specialists deliver through [delivery and notifications](../delivery_and_notifications/README.md) and run on
  [background work](../background_work/README.md).
- Who may use which specialist is a setting at several levels; see
  [configuration hierarchy](../configuration_hierarchy/README.md).
- Prompts for every specialist are stored data, see [prompts](../prompts/README.md).

## How it works

**What a model sees.** Each orchestrator gets one delegation tool. Its list of possible intents is built from the
registry: every intent that is not marked internal, minus the intents the owner has switched off for this user. An
internal intent is not unreachable; it is only not offered by default, so a specialist like the light web lookup can be
named in one agent's allowlist and be invisible to the rest.

**A synchronous delegation.**
1. The orchestrator calls the coordinator with an intent, a query and some context.
2. The registry resolves the intent. An unknown intent is refused with the names that do exist.
3. The availability gate checks that this user may use this intent. The list shown to the model is only a courtesy; this
   check is the real enforcement.
4. A cycle guard refuses a target that is already in the chain of callers, or a chain that has become too deep. It also
   raises an alert, because it should never happen.
5. A specialist that is built lazily is built now.
6. The query gets a date and time prefix, so that "tomorrow" is resolved against the right year. A file reference is
   resolved into content unless the specialist opts out.
7. The specialist runs inside the standard wrapper and answers.

**An asynchronous delegation.** Whether work runs now or later is declared by the specialist and never chosen by the
caller. For slow work the coordinator puts a task in a queue and returns "started" at once; the orchestrator tells the
user that the result will arrive separately. A worker later runs the specialist and delivers the result straight to the
user. The same availability gate runs first, so a switched-off specialist is refused before anything is queued.

**One execution.** Every agent's work is wrapped. A failure counter opens after repeated exceptions and then answers
"failed" without running the agent. The agent's own "can I handle this?" is asked. Then it runs under a time limit.
Only transient provider errors are retried: rate limiting and unavailability. A timeout is never
retried, and neither is any other error. Agents whose retry would repeat paid or long work, such as generators and
the router, opt out of retrying entirely. Retry is also off when an outer layer already retries, and for the
orchestrator of a chat turn that runs on the turn clock, because a re-run would repeat every tool call.

**Per-user agents.** Specialists are built for each user, some at the start of their session and some only when first
used. A user's agents are rebuilt within a bounded time after a configuration change, and at once when the owner's
administration area or the cache reset asks. A turn that is delegating while this happens finds its agents rebuilt
rather than failing.

**What a specialist hands back.** Text, plus optionally a block of context that later turns may see, plus typed
delivery items such as files or images that the orchestrator passes along without looking inside, plus, from the
orchestrator, a short summary of the exchange for the history.

**The fallback chain.** If the main orchestrator does not succeed, the lightweight one answers. If that fails too, the
user gets a fixed apology. A user never sees an error status.

## Principles and what must never break

- **Orchestrators never change for a new specialist.** A specialist is one declaration. The one exception is a
  specialist offered under a gate of its own, which the orchestrator adds itself.
- **Mode belongs to the specialist.** The caller cannot ask for "now" or "later".
- **Access is enforced at dispatch.** What the model is shown is not a security boundary.
- **A delegation chain can never loop or go too deep.**
- **Only transient provider errors are retried.** Never timeouts, never paid or long work, never a write.
- **The user always gets a displayable answer.**
- **An intent belongs to one agent.** A duplicate is only logged, and the later one wins; there is no error to warn you.
- **The declarations are the registry.** An agent that is built but missing from the list has no intent, and no
  delegation can reach it.
- **An agent that is routable must already be wired to its runtime.** Otherwise it would run unbilled and unrecorded.
- **A new asynchronous specialist that returns deliverable items needs its delivery branch in the worker.** Without it
  the task succeeds and nothing arrives.
- **A failure converted into an ordinary response never opens the failure counter.** Only an exception or a timeout
  counts.
- **Bot-written text is never the owner's words.** The history serializer reads model text as the bot's. Facts from a
  document go through the owner-confirmed path.

## Decisions behind it

- [ACP v2 simplified RFC](../../10_rfcs/ACP_V2_SIMPLIFIED_RFC.md): the registry design.
- [Config override hierarchy RFC](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): per-intent availability and its gate.
- [Delivery items RFC](../../10_rfcs/DELIVERY_ITEMS_RFC.md): typed artifacts handed back by specialists.
- [Compute agent RFC](../../10_rfcs/COMPUTE_AGENT_RFC.md) and
  [Drive specialist RFC](../../10_rfcs/DRIVE_SPECIALIST_RFC.md).
- [Allowlist names internal intent](../../04_solution_strategy/decisions/allowlist_names_internal_intent.md).
- [Delegation cycle guard](../../04_solution_strategy/decisions/delegation_cycle_guard.md).
- [Delegate mode parameter removed](../../04_solution_strategy/decisions/delegate_mode_parameter_removed.md).
- [Delegate tool contract](../../04_solution_strategy/decisions/delegate_tool_contract_and_strict.md).
- [Typed retry policy](../../04_solution_strategy/decisions/typed_retry_policy.md).
- [Transcript integrity, one provider](../../04_solution_strategy/decisions/transcript_integrity_one_provider.md).
- [Deep research specialist hidden](../../04_solution_strategy/decisions/deep_research_specialist_hidden.md).
- [Memory facts are owner-confirmed](../../04_solution_strategy/decisions/memory_facts_owner_confirmed.md).
- [How to add an agent](../../how_to/NEW_AGENT_PLAYBOOK.md): the mandatory procedure.

## Where to start reading

- src/infrastructure/agent_manifest.py
- src/infrastructure/agent_registry.py
- src/infrastructure/agent_coordinator.py
- src/composition/user_agent_factory.py
- src/agents/base_agent.py
- src/handlers/agent_worker_handler.py
- src/services/agent_fallback_service.py
