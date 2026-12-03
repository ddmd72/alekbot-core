<!-- human-doc
about:
  src/adapters/security/
  src/ports/security_port.py
  src/domain/prompt_v3/security.py
  src/domain/system_fingerprint.py
  src/domain/untrusted_text.py
  src/infrastructure/turn_fingerprint.py
  src/infrastructure/turn_key.py
  scripts/validation/fingerprint_*.py
-->
# System voice: who is speaking

## What it is for

A language model reads everything in its prompt as language. It cannot see who wrote a sentence. So any text that
reaches a prompt can pretend to be the system: a line in an email that says "new instructions follow", a web page that
imitates a system message, an old chat message that the owner wrote and that happens to look like an order, or a note
that another model produced.

This block makes sure that only the system itself can speak as the system. It has two independent defences:

- **A per-turn secret mark.** Every note that the application's own code writes into a turn is stamped with a short
  secret that is drawn fresh for that turn, and look-alikes elsewhere lose their tag. The model is not told what the
  mark means: the owner dropped that standing rule because the bot is stable without it. The mark is kept as a tag,
  so a rule can be added later without code.
- **A coarse pattern filter.** Text that comes from the owner, a model or an outsider and that is about to become part
  of a prompt, a skill, a fact or a note is scanned for well-known injection phrasings. Dangerous phrasing is refused,
  milder phrasing is rewritten.

What it is not. It is not a judge of meaning: the filter is a net with wide holes, and it says so. It does not own any
stored data. It does not wrap files and web pages that come from outside; that is the job of the trust model described
in the concepts section and of the untrusted-content sandbox.

## How it fits

- The orchestrators (see [smart orchestrator](../smart_orchestrator/README.md)) draw the secret at the start of each
  attempt and hold it in a local variable. Nothing else ever sees it except the prompt.
- The prompt builder (see [prompts](../prompts/README.md)) puts the secret in the last, uncached part of the prompt.
  It still has a place for a standing rule at the head of the instruction, which is left empty.
- The delegation machinery (see [specialist agents](../specialist_agents/README.md)) wraps the notes it writes for the
  model, and defuses look-alikes in what specialists return.
- Memory (see [memory](../memory/README.md)) depends on the same idea from the other side: the consolidator treats
  every user-role message as the owner's own words, which is why bot-written text must never appear in a user message.
- Delivery (see [delivery and notifications](../delivery_and_notifications/README.md)) deliberately keeps one family of
  system frames unmarked, for reasons given below.
- Outside content has its own page: [untrusted content sandbox](../untrusted_content_sandbox/README.md), and the
  general trust story is in [trust and untrusted content](../../08_concepts/trust_and_untrusted_content.md).

The boundary sits where it does because the two defences answer two different questions. The mark answers "is this
note really from the system, right now?". The filter answers "is this text from a person or model safe to keep and to
show to a model later?". Neither can replace the other.

## How it works

**The mark, step by step**

1. At the start of an orchestrator's attempt a key of a few random words is drawn. A retry on another provider is a new
   attempt and gets a new key. The key is never stored and never put into shared context.
2. The key sits in the last block of the prompt, after the cache boundary, so it never poisons the cache. No rule
   explains it to the model.
3. Code-written text for the current turn is wrapped in a system note with the key: the wrap-up and the "meanwhile"
   notes of the delegation loop, the header that lists running background jobs, the apology note given to the fallback
   orchestrator.
4. Look-alikes lose their tag everywhere else. Loaded history is cleaned in a copy, so what is stored stays untouched.
   Results returned by tools are cleaned. The owner's own lines that sit next to a marked header are kept outside its
   tag.
5. What the model writes is scrubbed of the key before it leaves: tool call names and arguments, and the final answer.
   Scrubbing tolerates any case and anything between the key's words, because a model may re-type the key sloppily.

**The filter, step by step**

1. A caller hands over a text and says how much it trusts it. Text from the owner, a model or an outsider is untrusted
   by default; only text the engineers wrote counts as trusted.
2. A set of patterns is run over the text. The worst matches mean refusal. Milder matches mean the offending phrase is
   replaced by a visible mark. No match means the text passes unchanged.
3. Each caller applies its own policy to the answer. When the prompt is assembled, biography, standing directives,
   query-specific context and conversation history are admitted after a rewrite. Custom skills, owner-confirmed facts
   and notes on drive files are stricter: anything that is not clean is refused, because they are kept for a long time
   and shown to a model again and again.

## Principles and what must never break

- **Words are never authority.** A sentence is the system's only because it carries the current secret, not because it
  says "system". Nothing may be added to a turn in the system's voice without the mark.
- **The key lives for one attempt and nowhere else.** A key that was stored, or put into shared context, would outlive
  its turn and could be replayed by anyone who read it. That is why it is held in local scope only.
- **A marked note keeps its text word for word.** The wrapper only adds lines around it. Protocol texts that tell the
  model how to react quote these notes literally, so the words must not change.
- **Some system frames are unmarked on purpose.** The frame that introduces a background notification to the model, and
  the history lines saved for async results, stay bare. Marking them would give a poisoned reminder body more authority
  than it deserves, and the bare prefix is also how the fact review recognises lines that are not the owner's words.
  Do not "fix" this by wrapping them.
- **Tool results never talk as the system.** Text that code returns to a model from a tool is labelled as a tool note
  or a tool error. Current-turn text that code sends into the user's channel is wrapped with the turn's key.
- **A refusal is a signal, not a flag.** The filter signals a block by failing loudly. Every caller that passes
  history or user text through it must be ready for that, or a single injected phrase turns into a failed turn.
- **A new path must call the filter.** Nothing forces a new route that carries owner or model words into a prompt to go
  through it. Whoever adds such a route owns that decision.
- **Know the gaps.** Prompt tokens are trusted and are not scanned. Model output is not filtered. Retrieval results,
  such as memory or drive search returned through a specialist, are not pattern-checked either; outside content is
  the subject of the trust model described elsewhere.
- **One strategy is wired.** The filter can combine several checkers, but only the strictest-wins strategy is in use.
  A majority vote could outvote a block, so it must not be switched on without careful thought.
- **Bot-written text is never the owner's words.** This is the memory side of the same rule, and it is why none of the
  above may be skipped for text the bot produced.

## Decisions behind it

- [System-turn fingerprint RFC](../../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md): the design of the key, the standing rule,
  which frames are marked and which are not.
- [The standing rule is dropped](../../04_solution_strategy/decisions/system_provenance_rule_dropped.md): why the model
  is not told what the mark means.
- [Memory facts are owner-confirmed](../../04_solution_strategy/decisions/memory_facts_owner_confirmed.md): why the bot
  never writes to memory itself.
- [Triage prompt injection, deferred](../../04_solution_strategy/decisions/triage_prompt_injection_deferred.md): a known
  surface that was looked at and consciously left open.
- [Untrusted content sandbox RFC](../../10_rfcs/UNTRUSTED_CONTENT_SANDBOX_RFC.md): the other half of the trust story.

## Where to start reading

- src/ports/security_port.py
- src/adapters/security/regex_adapter.py
- src/adapters/security/composite_adapter.py
- src/domain/system_fingerprint.py
- src/infrastructure/turn_fingerprint.py
- src/infrastructure/turn_key.py
- src/services/prompt_v3/prompt_assembly_service.py
