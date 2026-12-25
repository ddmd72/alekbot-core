<!-- human-doc
about:
  src/domain/prompt_v3/
  src/domain/prompt.py
  src/domain/system_fingerprint.py
  src/ports/prompt_v3/
  src/ports/prompt_builder_port.py
  src/ports/prompt_cache_strategy_port.py
  src/adapters/prompt_v3/
  src/services/prompt_v3/
  src/services/prompt_builder.py
  src/services/prompt_cache_strategy.py
  src/services/caching_llm_proxy.py
  src/composition/prompt_assembly_setup.py
  firestore_utils/
  prompts_snapshot/
-->
# Prompts: instructions as stored data

## What it is for

Every agent in the system runs on instructions, and an agent's instructions are not written in its code. They are stored
as small named fragments of text, and put together at the moment a request is made. This block is the machinery that
does the putting together, and the rules that keep it safe and cheap.

Three ideas carry it.

- **Tokens.** A token is one named fragment: a personality trait, a rule, a procedure, a description of the output.
  Each belongs to a section of the prompt and to a category that says what kind of choice it is.
- **A blueprint and a profile.** A blueprint says how a prompt is laid out: the outer shape and the order of the
  sections. A profile belongs to one agent and says which tokens that agent uses and in which order.
- **Overrides.** The owner, an account or a user may choose a different token of the same kind: another sense of
  humor, another voice, a fixed response language. An override swaps; it never adds a section the agent does not have,
  and an agent can mark a slot as locked.

Agents never build prompt text. They ask the builder for their prompt and get one string back.

The assembly has two phases with different lifetimes. The static template (tokens, blueprint, overrides) is cached
inside the process. The runtime context (biography, standing directives, reminders, and for some agents the date) is
added on every request. A marker in the final text separates what a provider may cache from what changes each time.

What it is not. It does not hold prompt wording; the wording is data in the store. It does not decide which agent
runs. It does not write memory.

### Why a class-shaped prompt

The stored form looks like a class definition with named blocks. Models are trained heavily on code and follow scope,
order and structure more reliably than loose prose. A block delimits where an instruction applies; identity blocks
(personality) are kept apart from functional blocks (policies, procedures, output format), which is what lets a user swap
a personality without touching behaviour. The form is a convention the model reads; nothing executes it. The
reasoning is told in full in [prompts as stored data](../../08_concepts/prompts_as_data.md).

## How it fits

- Every agent in [specialist agents](../specialist_agents/README.md) and the orchestrators in
  [smart orchestrator](../smart_orchestrator/README.md) get their instructions here.
- Biography and standing directives come from [memory](../memory/README.md) and are placed so that the binding rules
  are the last static thing the model reads.
- The marks that let the model recognise real system notes (see [system voice](../system_voice/README.md)) are part of
  the same assembly: a standing rule near the top, the turn's secret in the last uncached block.
- A fixed response language is just an override (see [localization system](../localization_system/README.md)).
- The catalog of skills the agent may load is appended here (see [agent skills workspace](../agent_skills_workspace/README.md)).
- What a provider does with the cache marker belongs to [model providers](../model_providers/README.md).

## How it works

**Where prompts live and how they change.** The store in Firestore is the source of truth. A mirror of tokens,
blueprints and profiles is kept in the repository, so every edit can be reviewed and drift between store and git is
visible. The mirror holds no overrides, because those are personal data. Changes reach the system by an upload that
only the owner runs. That is why a token change does not need a deploy, and a deploy does not change a token. The short
texts that code itself adds to a turn, such as framing notes, live in code and do ship with a deploy.

**A prompt for one turn.**
1. The agent asks the builder for its prompt. The builder loads the account's cached biography and sorts it into three
   groups: standing directives, facts relevant to this query, and the rest.
2. The assembler looks up the static template. On a miss it reads the profile, then the blueprint and the account and
   user overrides, then every token the profile names. Account overrides apply first and user overrides after. Active
   tokens are grouped by section, ordered, rendered in the blueprint's order and wrapped in the outer shape.
3. Runtime context is added, in a deliberate order. Everything that is stable comes first: the knowledge base
   (location, biography, history), the skills catalog, and the standing directives as the last static block. Then
   comes the cache marker. After it come the things that change per request: active reminders, in the owner's main
   chat and on a call the board of his open projects (see [project channels](../project_channels/README.md)),
   relevant facts, and the turn's secret last. A project's request carries neither the reminders nor the relevant
   facts.
   When the history sent with a request holds outside content in a wrapper (another member's message in a bound channel
   or a project channel, a message of a bot that is not ours), the main prompt gets one short static block that explains
   the wrapper, once, and none when the history is plain. A project's request carries it always, because its prompt is
   stored per generation and cannot follow one turn's history.
4. Context first, instructions last, for the agents that reason over the knowledge base: the model reads what it must
   obey most recently. Agents whose payload is the task place context after the instructions.
5. Text that came from the user (biography, directives, query context, history) is checked by the pattern filter at
   this point; see [system voice](../system_voice/README.md).

**The time of day** is by default not in the prompt. It is stamped on the user's message instead, so that the cached
prefix stays identical between requests.

**Caching.** Whether a request asks its provider for prompt caching is decided by the system, per kind of agent and per
provider capability, and the agent never knows. A proxy around the provider attaches the decision to every request.
The provider adapters do the provider-specific work: split at the marker, mark the stable part, strip the marker for
those that cache automatically. Only a stable prefix is cached, so anything that varies must sit after the marker.

Caching is switched on only where it pays. The stable system part is worth caching for agents whose long prompt is
reused from call to call. Marking the conversation messages as well pays only inside a multi-turn loop, which reads
that cache again and again; a single call would write it once and never read it. So looping agents get their messages
marked too, and the other cached agents get only the system part. Nothing is cached across a provider switch, and
a prompt shorter than the provider's minimum is not cached whatever is asked. Which provider an agent uses by default,
and not the strategy, decides what is cached out of the box.

**Project channels move the per-turn parts.** In a project channel the whole session is sent every turn, so the
cache pays only if everything before the latest message stays the same. There the parts that change per request
(reminders, relevant facts, the time) leave the system prompt and travel as a marked note at the end of the latest
message; the project's own block (its procedure, the owner's rules, where the work stood at the start of the session)
joins the stable part; the turn's secret is drawn once per session generation instead of per turn; and the cache is
asked to live long enough to outlast a pause and serve the fold (see [project channels](../project_channels/README.md)).

**Cache lifetime inside the process.** The static template is held in memory for a while. An uploaded token reaches a
running instance when that time passes, or when the cache is cleared by a restart, the owner's reset, or a language
change. A reset clears only the instance that handled it.

## Principles and what must never break

- **Prompts are data, not code.** Wording lives in the store. A change is a token edit and an owner-run upload.
- **There is no fallback prompt.** If an agent's prompt cannot be built, the agent fails. It never degrades to inline
  text. Silent degradation would hide a broken prompt behind plausible answers.
- **Prompt text explains, then rules.** A token first says what its output is for and which gap it bridges, then gives
  the rules. It contains no examples, because models copy examples literally, and anything that must hold is enforced in
  code and not in wording.
- **Static before the marker, dynamic after.** A date, a per-query fact or a per-attempt key placed before the marker
  changes the prefix on every call and silently kills the cache. An agent that builds its own prompt must place the
  marker itself.
- **An override replaces and never adds.** It swaps a token of the same section and category. A new selectable choice
  must share both with its default, or the switch silently does nothing. A locked slot ignores overrides.
- **A missing token is only a warning.** If a token cannot be loaded, the section simply renders without it. After
  every upload, check the logs for missing tokens. An agent that cannot work without a section checks the finished
  prompt for it and refuses to run (the fold, the plan checker, a course's turn). A missing profile degrades to an empty one; a missing blueprint is an
  error.
- **Placement follows recency.** Binding rules last, context before instructions for reasoning agents, the output
  language rule at the very end for voice.
- **The cache key holds no runtime data.** Anything specific to a user or a request belongs in runtime context.
- **Agents never ask for caching, except to opt out.**
- **Open question: the blueprint layer.** Every agent already has its own profile, and sharing a blueprint is the only
  benefit. The owner has said it may be dropped. Until that is decided, new agents use existing blueprints and no new
  mechanism should depend on blueprint ids.
- **The mirror is not the store.** What the repository shows is not necessarily what runs. Nothing in the application
  reads the mirror.

## Decisions behind it

- [Prompt builder v4 RFC](../../10_rfcs/PROMPT_BUILDER_V4_RFC.md): the class-collection model that replaced placeholder
  substitution.
- [Prompt token snapshot RFC](../../10_rfcs/PROMPT_TOKEN_SNAPSHOT_RFC.md): the reviewable mirror and the owner-only
  apply gate.
- [Hexagonal prompt caching RFC](../../10_rfcs/HEXAGONAL_PROMPT_CACHING_RFC.md): the cache marker and who acts on it.
- [System-turn fingerprint RFC](../../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md): the standing rule and the turn secret.
- [Standing directives RFC](../../10_rfcs/STANDING_DIRECTIVES_RFC.md) and its
  [decision record](../../04_solution_strategy/decisions/standing_directives.md): why binding rules come last.
- [Prompt mirror drift and PII](../../04_solution_strategy/decisions/prompt_mirror_drift_and_pii.md): why overrides
  are never mirrored.
- [Billing: cache write cost](../../04_solution_strategy/decisions/billing_cache_write_and_voice_seconds.md): how
  cache writes are priced in.

## Where to start reading

- src/services/prompt_builder.py
- src/services/prompt_v3/prompt_assembly_service.py
- src/services/prompt_cache_strategy.py
- src/composition/prompt_assembly_setup.py
- prompts_snapshot/README.md
- docs/10_rfcs/PROMPT_BUILDER_V4_RFC.md
