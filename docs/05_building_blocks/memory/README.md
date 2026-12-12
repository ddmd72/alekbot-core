<!-- human-doc
about:
  src/domain/fact_*.py
  src/domain/consolidation*.py
  src/domain/memory_*.py
  src/domain/entities.py
  src/domain/stored_fact.py
  src/domain/new_fact_attributes.py
  src/domain/due_fact.py
  src/domain/pass_actor.py
  src/domain/person_cards.py
  src/domain/confirmed_people.py
  src/domain/profile_*.py
  src/domain/rrf.py
  src/domain/interactive_*.py
  src/ports/fact_*.py
  src/ports/consolidation_queue.py
  src/ports/memory_*.py
  src/ports/biographical_cache_port.py
  src/ports/search_enrichment_port.py
  src/ports/session_store.py
  src/adapters/fact_management_adapter.py
  src/adapters/firestore_fact_*.py
  src/adapters/firestore_memory_*.py
  src/adapters/firestore_consolidation_queue.py
  src/adapters/firestore_repo.py
  src/adapters/firestore_session_store.py
  src/adapters/firestore_confirmed_people_repo.py
  src/adapters/firestore_person_card_repo.py
  src/adapters/firestore_profile_answer_repo.py
  src/services/consolidation_service.py
  src/services/consolidation_window_resolver.py
  src/services/biographical_context_service.py
  src/services/cabinet_fact_service.py
  src/services/fact_*.py
  src/services/memory_*.py
  src/services/overflow_routing_service.py
  src/services/search_enrichment_service.py
  src/services/interactive_choice_service.py
  src/services/profile_question_answers.py
  src/agents/consolidation_agent.py
  src/agents/memory_search_agent.py
  src/agents/fact_profiler_agent.py
  src/agents/fact_query_slots_agent.py
  src/composition/memory_*.py
  src/composition/fact_*.py
  src/composition/consolidation_model_setup.py
  src/infrastructure/memory_fact_tools.py
  src/infrastructure/fact_review_scope.py
  src/infrastructure/memory_inbox_triage_scope.py
  src/web/cabinet_memory_inbox.py
-->
# Memory

## What it is for

The exocortex is only worth having if it remembers. Memory is how a conversation today makes the bot better tomorrow:
what the owner says is turned into short, lasting statements called facts, and those facts are put in front of the
bot whenever they help.

The whole system turns on one cycle:

1. The owner talks to the bot in a chat channel. Every message and every reply is kept in that channel's recent
   history.
2. The bot answers from that history, plus the facts it already holds about the owner.
3. When a channel's history grows too long, its oldest part is handed to a background process, consolidation, which
   reads it and writes new facts.
4. The next message already sees the new facts.

Memory is not everything the system stores. The drive index, the mail index and the agent workspace are separate
stores with their own pages. A project channel feeds no facts either. A phone call with Lelik reaches memory only through the note it leaves in the owner's main chat, and it leaves one only
when the owner brought something worth remembering into the call. That note is an AI retelling of the call and may be
wrong, so memory never learns from it directly: it goes, with where the owner called from, to the same Cabinet queue as
what outside assistants send, and only what the owner marks true there is stored.

This page is the umbrella. Each part of memory has its own page, listed under "How it fits".

## How it fits

Memory is built from five parts, each with its own page:

- **Consolidation** ([consolidation](../consolidation/README.md)) turns old conversation into facts. It is the one
  regular writer.
- **Search** ([memory_search](../memory_search/README.md)) brings facts back: the standing baseline, what is looked up
  for each message, and what the bot asks for itself.
- **Fact lifecycle** ([fact_lifecycle](../fact_lifecycle/README.md)) deals with facts that stop being true on their own:
  expiry, hiding, review, and the questions the bot asks the owner.
- **Memory inbox** ([memory_inbox](../memory_inbox/README.md)) is the door for outside assistants. They can report what
  they learned about the owner, but nothing becomes a fact until the owner has checked it.
- **Standing directives**, below, are facts that act as the owner's standing orders to the bot.

Around memory sit neighbours that memory does not own:

- Conversation history and the point at which it overflows belong to
  [conversation_sessions](../conversation_sessions/README.md). Memory only receives the overflow.
- Background tasks, their queues and schedules belong to [background_work](../background_work/README.md).
- The prompts that carry facts to a model are built by [prompts](../prompts/README.md). The orchestrating agent that
  reads them is described in [smart_orchestrator](../smart_orchestrator/README.md).
- The Cabinet ([user_cabinet](../user_cabinet/README.md)) is where the owner looks at facts, deletes one, answers
  review questions and checks inbox candidates.
- Which model consolidates, and what happens when a provider is down, is part of
  [model_providers](../model_providers/README.md).
- Indexed mail feeds one pass of consolidation; see [email](../email/README.md).
- Lelik sees a filtered slice of memory; see [voice_companion](../voice_companion/README.md). The outside connector
  that lets an assistant search memory is part of [remote_mcp_server](../remote_mcp_server/README.md).
- The levels at which limits and models can be set are in
  [configuration_hierarchy](../configuration_hierarchy/README.md).

## How it works

### A fact

A fact is one self-contained sentence in English: something true about the owner, his people, his plans, or how he
wants the bot to behave. Besides its text it carries what the system needs to use it well: when the owner last said it,
how important it is, how long it is expected to hold, and a handful of labels that say what it is about. Three
meaning-vectors describe it for search.

Facts are never overwritten. A fact is really a line of versions. When the owner's situation changes and the bot
updates a fact, the old wording stays in a closed version and a new version takes over. When several facts are merged
into one, the sources are closed and point to the merged fact. History is kept so that nothing is lost by a wrong
update, and so that anyone can see how a fact came to read as it does.

One field decides whether a fact is visible: its state. Every reader shows only facts that are current. The other
states say why a fact is not visible:

- **Stale**: its expiry passed and it is hidden until the review decides what it is now.
- **Archived**: it was true and no longer is.
- **Invalidated**: it was never true, or the owner removed it.
- **Superseded**: a newer version or a merged fact replaced it.

### Who writes facts

The bot never writes memory itself. This is the most important rule of the whole block. The consolidator reads every
user message as the owner's own words. If the bot could write text into a user message, its own guesses, procedures
and file notes would come back as facts and as standing orders. So the bot may only propose, and only the owner can
make a proposal real.

The paths that change facts are few and each is guarded:

- **Consolidation** reads the conversation after the fact and writes facts. It is the normal path.
- **The owner's save command** ($memory save): the bot proposes a short list of facts and shows it to the owner as a
  file together with a code. Only when the owner pastes the command with that code are the facts written into the
  channel history, as a confirmed note, from where consolidation picks them up like anything else.
- **The memory inbox**: an outside assistant's report becomes a fact only after the owner has confirmed each item in
  the Cabinet.
- **Restoring from the owner's own data export.** In the Cabinet the owner may load an archive downloaded earlier and
  choose to bring its memory facts back. A fact is added only when memory does not hold it now, the live memory always
  wins, and nothing is restored unless the owner ticks it.
- **The Cabinet** lets the owner delete a fact. It refuses to delete a version the owner has not seen: if the fact was
  rewritten after the page was loaded, the delete stops and the page reloads.
- **The lifecycle**: a daily job hides expired facts, a review pass decides what they become, and the owner's answers
  are applied by plain code, not by a model.

### What the bot sees

Three things reach the bot's prompt, each on a different rhythm:

- A **baseline** of the most important facts, in every message, rebuilt after every change to memory.
- A **prefetch** of facts searched for the message in hand, before the main agent answers.
- A **search tool** that the agent can call when it wants to look further.

Lelik gets a narrower, safer slice, and an outside assistant gets search only. The details are in
[memory_search](../memory_search/README.md).

### Standing directives

A standing directive is a fact that is an order to the bot rather than a statement about the owner: "always do this",
"never do that". Where an ordinary fact is offered as context that the bot may weigh, directives are rendered in their
own block in the prompt and are binding on every request.

Why they are a separate thing. Facts about the owner are context: useful when relevant, weighed against the
conversation. Behavioural rules are different. They must be present every time, and the bot must not weigh them away.
Mixing them with ordinary facts would either bury them or force every fact into the prompt.

How a fact becomes a directive. The consolidator decides, and only when two things hold: the rule is about how the
agent behaves, and it applies to most requests. A rule that applies only in some situation is not a directive. It is
an ordinary fact that states its condition, so that it is found by search when the situation arises. A rulebook full of
conditional rules does damage, because a rule meant for one kind of task gets applied to everything. So the
consolidator is told to demote such rules and keep only the universal ones.

How the rulebook stays small and clean. Every consolidation run ends with a directive review, even when nothing else
changed. It reads the whole rulebook, not a sample, and treats each directive as a record to curate, never as an order
to itself. It rewrites each one to a single form (imperative, English, terse, one rule), merges overlaps, removes
duplicates and contradictions, and demotes conditional rules. The rulebook has a hard cap, enforced twice: the review
is told to drop the weakest rule, and then plain code removes the lowest-priority ones if the model left too many.
Because a model decides, two runs on the same rulebook can disagree. A directive that disappeared was therefore most
likely demoted, merged or cut by the cap, or the owner told the bot to stop, or removed it in the Cabinet.

Who gets directives. The agents that talk with the owner and carry the baseline receive them. The consolidator does
not, since for it directives are records to curate. Lelik does not either. A directive never expires.

### Tenancy

Memory belongs to an account, not to a single user. Every read filters by account, and every member of an account
sees the same facts. A fact written for one account can never be reached through another: a pointer that would lead
across accounts is treated as not found. Consolidation takes the account from the user's stored profile and never
guesses it from the user id, because a wrong guess would file personal facts under the wrong key.

## Principles and what must never break

- **The bot never writes memory itself.** Only the owner's confirmation turns text that is not his own words into
  facts. Without this the bot would believe its own output.
- **Intelligence decides, code checks.** The model decides whether something is a fact, a directive, or a duplicate.
  Code computes everything that can be computed: expiry dates, the date a fact was last stated, and the application
  of the owner's answers. Every write is validated in full before anything is stored, so a rejected call leaves no
  trace.
- **History over deletion.** A fact that was true is never deleted. It becomes history. Something that happened, and
  something that was merely planned, both remain facts.
- **When unsure, keep the fact and ask.** The system hides and asks before it removes. Hiding is reversible and
  silence never destroys anything silently.
- **One writer per account at a time.** Two runs deciding at once would produce duplicates and contradictory
  decisions. A lease per account serialises them.
- **No fallback to another provider for writes.** A cheaper or different model deciding what to remember is worse than
  waiting. If the provider is down, consolidation waits and retries.
- **Visibility has one switch.** A fact is visible if and only if its state is current. No other field decides.
- **Nothing sensitive in logs.** Logs carry identifiers and counts, never fact text.

## Decisions behind it

- Owner-confirmed writes: [memory_facts_owner_confirmed](../../04_solution_strategy/decisions/memory_facts_owner_confirmed.md)
  and the RFC [MEMORY_FACT_CONFIRMATION_RFC](../../10_rfcs/MEMORY_FACT_CONFIRMATION_RFC.md).
- Versions and one writer: [fact_versions_one_writer](../../04_solution_strategy/decisions/fact_versions_one_writer.md)
  and [fact_s1_defects](../../04_solution_strategy/decisions/fact_s1_defects.md).
- Deliberate fact management, the model behind consolidation:
  [DELIBERATE_FACT_MANAGEMENT_RFC](../../10_rfcs/DELIBERATE_FACT_MANAGEMENT_RFC.md).
- Standing directives: [standing_directives](../../04_solution_strategy/decisions/standing_directives.md),
  [directive_applicability_gate](../../04_solution_strategy/decisions/directive_applicability_gate.md) and the RFC
  [STANDING_DIRECTIVES_RFC](../../10_rfcs/STANDING_DIRECTIVES_RFC.md).
- The fact profile used for retrieval: [FACT_PROFILE_RFC](../../10_rfcs/FACT_PROFILE_RFC.md).
- The wider idea of memory in the system: [04_solution_strategy](../../04_solution_strategy/README.md) and the
  concept of [the memory model](../../08_concepts/memory_model.md); the vocabulary is in the
  [glossary](../../13_glossary/README.md).
- The technical map of this block, for engineers: [ENGINEERING.md](ENGINEERING.md).

## Where to start reading

- `src/domain/entities.py` and `src/domain/fact_lifecycle.py`: what a fact is and how its states change.
- `src/adapters/fact_management_adapter.py`: how facts are created, versioned and merged.
- `src/services/consolidation_service.py` and `src/agents/consolidation_agent.py`: the background writer.
- `src/services/biographical_context_service.py`: how the baseline is chosen.
- `src/services/memory_fact_service.py`: the owner's save command.
- `docs/05_building_blocks/memory/ENGINEERING.md`: the full technical map with a question index.
