<!-- human-doc
about:
  src/domain/entities.py
  src/domain/fact_lifecycle.py
  src/adapters/firestore_memory_write_lease.py
  src/services/memory_fact_service.py
-->
# The memory model

What the system means when it says it "remembers", and the few rules that keep that memory trustworthy. The blocks
that do the work are described in [memory](../05_building_blocks/memory/README.md) and its sub-pages; this page holds
the ideas they share.

## The idea

The exocortex keeps two very different things in mind about a conversation.

The first is the **recent history** of a chat channel: the last messages, in order, so that the bot can follow a
thread. It is short-term and deliberately small. Anything worth keeping for longer is handed on and forgotten here.

The second is **memory proper**: short, lasting statements called facts. A fact is one self-contained sentence about
the owner, his people, his plans, or how he wants the bot to behave. Facts are what make the bot better tomorrow than
today. They are written in the background, after the fact, by a process called consolidation, which reads the part of
a channel's history that no longer fits and decides what is worth keeping.

Everything else the system stores, such as the drive index, the mail index or the bot's own workspace, is not memory.
It is a view of something that lives elsewhere, and it has its own rules (see
[the local-first index](local_first_index.md)).

## A fact is a line of versions

A fact is never edited in place. When the owner's situation changes and a fact must say something new, the old wording
is closed and a new version takes its place. When several facts are merged into one, the sources are closed and point
to the result. A fact is therefore a lineage: a chain of versions, of which at most one is current.

Why this matters:

- **Nothing is lost by a wrong update.** A model that rewrote a fact badly has not destroyed the old text. It can be
  seen, and the change can be undone by the same process that made it.
- **The story of a fact is visible.** Anyone can see how a fact came to read as it does, and when each change was made.
- **One switch decides visibility.** A fact is shown if and only if its state is current. The other states say why it
  is not shown: it went stale and waits for review, it was true and is no longer, it was never true or the owner removed
  it, or a newer version replaced it. No other field decides, so every reader agrees on what the bot knows.

## History over deletion

Something that happened stays a fact, and so does something that was only intended. A trip that is over becomes
history, not a hole. A fact whose expected life has passed is hidden first, and a review decides what it has become;
when the review cannot tell, the bot asks the owner, one question at a time. Hiding is reversible. Deleting is
reserved for the owner, and even the owner's delete refuses a version he has not seen.

The reason is an asymmetry of harm. A fact kept too long costs a little noise and a question. A fact lost is gone, and
the bot will not even know to ask about it. So the system leans towards keeping, everywhere: in expiry, in review, and
in search, where a near-duplicate is kept rather than risk losing a detail (see
[search by meaning and agreement](multi_vector_rrf_search.md)).

## One writer per account

Memory belongs to an account, not to a single person in it (see [multi-tenancy](multi_tenancy.md)). Within one account,
only one memory-writing run may work at a time. A consolidation run and a review run take the same lease, and a run that
finds the lease taken waits its turn. The owner's own answers and deletes do not take the lease; instead each writes a
single fact under the condition that it is still the version that was read, so a concurrent run can never be silently
overwritten.

Why not let runs work in parallel: two runs deciding at once over the same facts produce duplicates and contradictory
decisions, and both look correct on their own. Serialising the writers is cheaper than reconciling them.

## Only the owner's words become memory

The consolidator reads every user message in a chat history as the owner's own words. That is what makes it work, and
it is also its weak point: anything that ends up in a user message is believed. If the bot could put text there, its
own guesses, procedures and file notes would come back as facts and as standing orders, and the bot would end up
believing its own output.

So the rule is absolute: **the bot never writes memory itself.** It may propose, and only the owner can make a proposal
real. There are exactly three paths by which text that is not the owner's own chat becomes memory, and all pass through
the owner:

- **The owner's save command.** The bot proposes a short list of facts and shows it to the owner. Only when the owner
  pastes the command back are the facts placed in the channel's history as his confirmed words, from where
  consolidation picks them up like anything else.
- **The memory inbox.** Outside assistants may report what they learned about the owner, but nothing they send enters a
  chat history. It waits until the owner has checked each item by hand, and then a final consolidation pass reads the
  confirmed items as the owner's statements.
- **The restore from the owner's own data export.** In the Cabinet the owner may load an archive downloaded earlier and
  tick its memory facts. They are added only where memory does not hold them now, never over live facts, and nothing is
  restored unless the owner chooses it.

A related trap has a name, the echo trap: the bot recalls a fact, the owner merely agrees, and the agreement would
become a second copy of the fact. To avoid it, the consolidator is told to discard what the bot recalled and the owner
only confirmed (it also reads the bot's replies only in the short form the bot wrote for its history), and an outside
assistant that searches memory is told that what it gets back is already known and must never be sent back in.

## Facts and directives

Most facts are context: the bot weighs them against the conversation and uses them when they help. A standing
directive is a fact of a different nature: an order to the bot that applies to almost every request. Directives are
kept in their own small rulebook, shown in their own block of the prompt, and are binding. A rule that applies only in
some situation is not a directive but an ordinary fact that names its condition, so it is found when the situation
arises instead of being applied to everything.

## Two kinds of memory

The owner's facts are a biography: they describe a person and his life, and they belong to his account.

A companion agent, such as the language tutor living in a channel bound to it, needs a memory too, but of a different
kind: what was covered, which mistakes recur, where the conversation stands. That memory is about a conversation, not
about the owner. It is kept separately, keyed by the companion's channel session, built by its own extractor, and it
never reads from or writes into the owner's biography. The separation is closed in code, not left to a setting, because
a drill exercise should never become a fact about the owner, and a tutor has no business reading his life.

The two kinds share only the means of search by meaning, never data. See
[companion agents](../05_building_blocks/companion_agents/README.md).

## What must never break

- **The bot never writes memory itself.** Every path that turns text into facts passes through the owner's
  confirmation or the owner's own words.
- **A fact is never overwritten.** A change is a new version; the old one stays.
- **Visibility has one switch.** Every reader filters by the current state, and only by it.
- **When unsure, keep and ask.** No automatic step deletes a fact.
- **One writer per account at a time.** A new writer takes the lease or writes one fact under a version check.
- **The account comes from the stored profile.** A guessed account would file personal facts under the wrong key.
- **Companion memory and the biography never mix.**
- **Memory writes do not move to another provider during an outage.** A different model deciding what to remember is
  worse than waiting (see [providers and tiers](providers_and_tiers.md)).

## Decisions behind it

- [Memory facts: the bot proposes, the owner confirms](../04_solution_strategy/decisions/memory_facts_owner_confirmed.md)
  and [the confirmation RFC](../10_rfcs/MEMORY_FACT_CONFIRMATION_RFC.md).
- [Memory inbox: outside assistants submit, the owner confirms](../04_solution_strategy/decisions/memory_inbox_external_submissions.md)
  and [its RFC](../10_rfcs/MCP_MEMORY_SUBMISSIONS_RFC.md).
- [Encrypted export and restore of facts](../04_solution_strategy/decisions/encrypted_export_and_fact_restore.md).
- [Fact versions and one writer per account](../04_solution_strategy/decisions/fact_versions_one_writer.md) and
  [the fact lifecycle RFC](../10_rfcs/FACT_LIFECYCLE_RFC.md).
- [Fact expiry and the janitor](../04_solution_strategy/decisions/fact_expiry_and_janitor.md).
- [Standing directives](../04_solution_strategy/decisions/standing_directives.md) and
  [the applicability gate](../04_solution_strategy/decisions/directive_applicability_gate.md).
- [Companion write path](../04_solution_strategy/decisions/companion_write_path.md) and
  [the companion agents RFC](../10_rfcs/COMPANION_AGENTS_RFC.md).

## Where to start reading

- `src/domain/entities.py`: what a fact carries.
- `src/domain/fact_lifecycle.py`: versions, states and how they change.
- `src/adapters/firestore_memory_write_lease.py`: the one-writer lease.
- `src/services/memory_fact_service.py`: the owner's save command.
- `docs/05_building_blocks/memory/README.md`: the memory blocks, one by one.
