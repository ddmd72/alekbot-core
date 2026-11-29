<!-- human-doc
about:
  src/services/prompt_v3/
  src/domain/prompt_v3/
  prompts_snapshot/
-->
# Prompts as data

Why the instructions every agent runs on are stored data rather than code, why they are shaped like code anyway, and
how they are written. The machinery that assembles them is [prompts](../05_building_blocks/prompts/README.md); the
practical guide for writing a fragment is [writing prompt tokens](../how_to/WRITING_PROMPT_TOKENS.md).

## The idea: instructions are data

No agent carries its instructions in its code. They are stored as small named fragments, called tokens, each one a
personality trait, a rule, a procedure or a description of the output. A profile per agent says which tokens it uses,
a blueprint says how the prompt is laid out, and the prompt is put together when a request is made.

Why data and not code:

- **A prompt changes far more often than code**, and for different reasons: wording is tuned against real
  conversations, not against tests. Shipping a new sentence should not need a deploy, and a deploy should never change
  a prompt by accident. Tokens reach the running system by an upload that only the owner runs.
- **Every change is still reviewable.** A mirror of the stored prompts is kept in the repository, so an edit can be read
  as a diff and drift between the store and the mirror is visible. The store stays the source of truth; nothing in the
  running system reads the mirror. Personal choices are never mirrored, because they are personal data.
- **Choices swap fragments, they do not add them.** The owner, an account or a person may choose another token of the
  same kind: another sense of humour, another voice, a fixed response language. A choice replaces a fragment in a slot
  the agent already has; it can never add a section, and an agent can lock a slot.
- **There is no fallback prompt.** If an agent's prompt cannot be built, the agent fails. A prompt written inline "just
  in case" would hide a broken store behind plausible answers. One step of web search still carries its only prompt in
  code; it is recorded as technical debt to remove, not a pattern to follow.

Runtime material, such as the owner's biography, the standing directives, reminders, history and the date, is never
written into a token. Code adds it after the static part is assembled. A token is static text; a variable inside one
would either be dead text or break caching.

## Shaped like code

The stored form of a prompt looks like a class definition with named blocks, not like a letter. Models are trained
heavily on code, and they follow scope, order and structure more reliably than loose prose. The shape buys:

- **Scope.** A block marks where an instruction applies. A sentence outside any block applies everywhere, and leaks into
  every agent that uses the fragment.
- **Steps.** A procedure written as an ordered list of concrete actions makes the model plan, act, check and only then
  answer.
- **Modularity.** Each block is a separately stored token, so one block can change without rewriting the prompt.

The form is a convention the model reads. Nothing executes it, and nothing parses it.

## Personality apart from function

Identity blocks, such as the archetype, the voice and the sense of humour, are kept apart from functional blocks, such
as policies, procedures, the thinking process and the output format. That separation is what lets a person swap the
personality without touching behaviour, and lets an engineer fix a procedure without changing who the bot is. A
functional token never redefines the personality.

## Explain, then rule

A prompt fragment first explains: what its output is for, how it is used afterwards, what is already covered elsewhere
and which gap it has to close. Only then does it give the rules.

The reason is how models follow text. A dry instruction is followed literally and fits only the cases its author
imagined. An instruction whose purpose is understood carries over to cases nobody listed. The explanation is what lets a
model do the right thing on the hundredth unusual request.

Two companions of that rule:

- **No examples.** Models copy examples literally: their wording, their length, their details. A good
  explanation does what an example was meant to do, without the copying.
- **What must hold is enforced in code, not in wording.** A prompt can ask; only code can guarantee. Whatever would be
  harmful if the model ignored it, such as a limit, a permission or a format, is checked by code.

Each fragment also decides, case by case, between a rule and a judgement. A default for a known kind of data gives
steady behaviour; a quality question leaves new cases to the model. Usually a fragment gives defaults and lets the model
override them where it has a reason.

## Placement carries meaning

Where a block stands in the prompt matters, because a model weighs what it read last most strongly. Agents that reason
over the knowledge base read the context first and their instructions last. The standing directives are the last static
block, so the owner's binding rules are the most recent rules the model has read. Everything stable comes before the
cache marker and everything that changes per request after it (see [providers and tiers](providers_and_tiers.md)).

## What must never break

- **Wording lives in the store**, changes by an owner-run upload, and is reviewable in the mirror.
- **There is no fallback prompt.** A missing prompt fails the agent.
- **Tokens are static.** Runtime data is added by code.
- **A choice replaces a fragment of the same kind and never adds one.**
- **Personality and function stay in separate blocks.**
- **A fragment explains before it rules, has no examples, and relies on code for what must hold.**

## Decisions behind it

- [Prompt builder RFC](../10_rfcs/PROMPT_BUILDER_V4_RFC.md): fragments, blueprints, profiles and overrides.
- [Prompt token snapshot RFC](../10_rfcs/PROMPT_TOKEN_SNAPSHOT_RFC.md): the reviewable mirror and the owner-only upload.
- [Prompt mirror drift and personal data](../04_solution_strategy/decisions/prompt_mirror_drift_and_pii.md): why
  personal choices are never mirrored.
- [Standing directives RFC](../10_rfcs/STANDING_DIRECTIVES_RFC.md): why the binding rules come last.
- [Hexagonal prompt caching RFC](../10_rfcs/HEXAGONAL_PROMPT_CACHING_RFC.md): the cache marker.

## Where to start reading

- `src/services/prompt_v3/prompt_assembly_service.py`: how a prompt is put together.
- `src/domain/prompt_v3/`: tokens, slots and overrides.
- `prompts_snapshot/README.md`: the mirror and how an edit reaches the store.
- `docs/how_to/WRITING_PROMPT_TOKENS.md`: how to write a fragment.
