<!-- human-doc
about: none
-->

# 13 Glossary

The words the human pages use, in alphabetical order. Each entry says in a sentence or two what the word means here,
and links the page that explains it. Product names (Slack, Telegram, Gmail, Firestore, Cloud Run) keep their usual
meaning and are not listed.

## A

- **Access list.** The one list of allowed addresses and domains that decides who may enter the system at all. An empty
  list admits nobody, and every door checks it for itself. See [identity and access](../05_building_blocks/identity_and_access/README.md).
- **Account.** The tenant: the unit that owns shared memory and cost, with one or more people as its members. See
  [multi-tenancy](../08_concepts/multi_tenancy.md).
- **Account lock.** An emergency state, set by the duress code or by repeated wrong PIN entries, in which the whole
  account is refused at every door until it is unlocked by hand. See [account security](../05_building_blocks/account_security/README.md).
- **Administration area.** The part of the Cabinet that only the system owner can see, where settings of the system,
  of any account and of any person are previewed and changed. See [configuration hierarchy](../05_building_blocks/configuration_hierarchy/README.md).
- **Alek.** The owner's name for the text system with all its memory and specialists, as opposed to Lelik, its voice.
  See [voice companion](../05_building_blocks/voice_companion/README.md).
- **Archived.** The state of a fact that was true and no longer is. It stays as history. See
  [fact lifecycle](../05_building_blocks/fact_lifecycle/README.md).
- **Asynchronous delegation.** A delegation whose work runs in the background and is delivered later, instead of
  returning within the turn. See [specialist agents](../05_building_blocks/specialist_agents/README.md).

## B

- **Background turn.** A turn the system starts by itself, with no message from the owner, such as a reminder firing or
  the morning mail review. Once started, its outcome is final. See [background work](../05_building_blocks/background_work/README.md).
- **Background work.** Everything the system does without a chat turn, and the one guarded road it all travels. See
  [background work](../05_building_blocks/background_work/README.md).
- **Baseline.** The small set of the most important facts placed in every prompt. It is chosen when memory changes, not
  when a message arrives. See [memory search](../05_building_blocks/memory_search/README.md).
- **Batch.** The oldest messages of a channel's history, handed over together when the window overflows and
  consolidated by one background task. See [consolidation](../05_building_blocks/consolidation/README.md).
- **Binding (channel binding).** An owner command that hands a chat channel to one agent. In a bound channel the main
  bot is not reachable. See [companion agents](../05_building_blocks/companion_agents/README.md).
- **Biography.** The owner's facts taken together: what the system knows about him and his life, as opposed to a
  companion's memory of a conversation. See [the memory model](../08_concepts/memory_model.md).
- **Blueprint.** The layout of a prompt: its outer shape and the order of its sections. See
  [prompts](../05_building_blocks/prompts/README.md).
- **Built-in default.** The value of a setting written in the code that owns it, used when no stored level sets one.
  See [configuration levels](../08_concepts/configuration_levels.md).

## C

- **Cabinet.** The owner's web page for what chat is poor at: seeing and pruning memory, answering review questions,
  connecting accounts and drives, preferences, reminders, devices and the team. See [user cabinet](../05_building_blocks/user_cabinet/README.md).
- **Cache marker.** The point in a prompt that separates the stable part a vendor may cache from the part that changes
  with every request. See [prompts](../05_building_blocks/prompts/README.md) and
  [providers and tiers](../08_concepts/providers_and_tiers.md).
- **Candidate.** In the memory inbox, one thought condensed from outside assistants' submissions, waiting for the owner
  to confirm or reject it. See [memory inbox](../05_building_blocks/memory_inbox/README.md).
- **Capability link.** A link whose holder may open exactly one thing, for a limited time, such as a delivered file or a
  one-time page. The link itself is the permission. See [trust and untrusted content](../08_concepts/trust_and_untrusted_content.md).
- **Card.** A short description a model wrote of one item in an index: of one mail in the mail index, or of one file in
  the drive index. See [email](../05_building_blocks/email/README.md) and [drive indexing](../05_building_blocks/drive_indexing/README.md).
- **Channel.** One place of conversation in Slack or Telegram, such as a direct message or a group channel. Each channel
  has its own history. See [conversation sessions](../05_building_blocks/conversation_sessions/README.md).
- **Circuit breaker.** A switch per vendor that stops calls to it after repeated failures and lets one call test it
  after a pause. When it opens, the owner is alerted. See [model providers](../05_building_blocks/model_providers/README.md).
- **Command.** An owner message that starts with a dollar sign. The system answers it itself and it never reaches a
  model; a few commands, such as the memory save command or a location mark, leave their result in the history. See
  [conversation sessions](../05_building_blocks/conversation_sessions/README.md).
- **Companion.** A bound agent that also keeps a memory of its own conversation, apart from the owner's facts. The
  language tutor is the one companion. See [companion agents](../05_building_blocks/companion_agents/README.md).
- **Compute.** The specialist that runs real code for exact arithmetic, dates and numeric analysis, instead of letting
  a model guess. See [specialist agents](../05_building_blocks/specialist_agents/README.md).
- **Configuration levels.** The person, the account, the system and the built-in default: the levels a setting's value
  is taken from, the most specific first. See [configuration levels](../08_concepts/configuration_levels.md).
- **Connected account.** An outside account at Google or Microsoft that a person has given the system access to. See
  [connected accounts](../05_building_blocks/connected_accounts/README.md).
- **Connection (drive connection).** One attached drive: which drive a grant reads, under what name and with which
  switches. It is distinct from the grant itself. See [drive connections](../05_building_blocks/drive_connections/README.md).
- **Connector.** A set of tools an outside assistant may use through the remote MCP server, each with its own
  permission: facts, drive, tasks and the memory inbox. See [remote MCP server](../05_building_blocks/remote_mcp_server/README.md).
- **Consent.** A person's approval at Google or Microsoft that gives the system a grant to an outside account. See
  [connected accounts](../05_building_blocks/connected_accounts/README.md).
- **Consolidation.** The background process that reads the overflow of a channel's history and decides what becomes
  facts. It is the one regular writer of memory. See [consolidation](../05_building_blocks/consolidation/README.md).
- **Coverage statement.** The line a drive search adds to say what it could not see, so that an empty result is never
  taken as proof of absence. See [drive search](../05_building_blocks/drive_search/README.md).
- **Credential store.** The one store of grants to outside accounts, kept encrypted and bound to their records. See
  [connected accounts](../05_building_blocks/connected_accounts/README.md) and [secrets at rest](../05_building_blocks/secrets_at_rest/README.md).
- **Current.** The one state in which a fact is visible to every reader. See [the memory model](../08_concepts/memory_model.md).

## D

- **Daily cost alert.** An advisory message sent when a day's spend crosses the account's limit. It never refuses
  anything. See [billing and quota](../05_building_blocks/billing_and_quota/README.md).
- **Daily email review.** The morning report of the last day's mail, sorted into what needs action, what is worth
  knowing and what can be ignored. See [daily email review](../05_building_blocks/daily_email_review/README.md).
- **Deep research.** A long autonomous web investigation that ends in one cited report and runs outside the main
  service. It is built but not offered to any model at present. See [deep research](../05_building_blocks/deep_research/README.md).
- **Delegation.** An orchestrator handing a piece of work to a specialist by naming an intent. See
  [specialist agents](../05_building_blocks/specialist_agents/README.md).
- **Delivery item.** An agent's platform-neutral description of something to hand over, such as a file, an image or a
  link, which the delivery routine renders for the platform. See [delivery and notifications](../05_building_blocks/delivery_and_notifications/README.md).
- **Device session.** A sign-in to the Cabinet kept as a record on the server, so it can be listed and revoked. See
  [account security](../05_building_blocks/account_security/README.md).
- **Digest.** A keyed one-way fingerprint kept in place of a secret that only needs to be compared, such as an
  invitation code or a call ticket. See [secrets at rest](../05_building_blocks/secrets_at_rest/README.md). For the
  weekly message, see Weekly digest.
- **Directive (standing directive).** A fact that is an order to the bot and applies to almost every request. Directives
  live in their own small rulebook and are binding. See [memory](../05_building_blocks/memory/README.md).
- **Directive review.** The step at the end of every consolidation run that reads the whole rulebook, rewrites each
  directive to one form, merges overlaps and demotes rules that apply only sometimes. See
  [consolidation](../05_building_blocks/consolidation/README.md).
- **Door.** Any way into the system: the web sign-in, Slack, Telegram, a phone call, an outside assistant. Each door
  checks the access list and the lock for itself. See [multi-tenancy](../08_concepts/multi_tenancy.md) and
  [chat platforms](../05_building_blocks/chat_platforms/README.md).
- **Drive.** The owner's cloud storage at Google or Microsoft; several can be attached. It is the source of truth for
  his long-term files. See [user drive](../05_building_blocks/user_drive/README.md).
- **Drive specialist.** The one agent that works with the owner's drives: finding, opening, keeping, moving, changing
  and deleting files, and the owner's notes on them. See [drive search](../05_building_blocks/drive_search/README.md).
- **Duress code.** A second code set beside the facts PIN. Entering it locks the whole account. See
  [account security](../05_building_blocks/account_security/README.md).

## E

- **Echo trap.** The risk that a fact the bot recalled, and the owner merely agreed with, becomes a second copy of
  itself. See [the memory model](../08_concepts/memory_model.md).
- **Effort (thinking effort).** How much reasoning a model is asked to do on a request. It is set per kind of task,
  together with the tier. See [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md).
- **Embedding.** A list of numbers, a vector, that stands for the meaning of a text. Texts with similar meaning have
  nearby embeddings. See [search by meaning and agreement](../08_concepts/multi_vector_rrf_search.md).
- **Embedding space.** The one model and size that every stored and query vector must share, so that their distances
  mean something. See [model providers](../05_building_blocks/model_providers/README.md).
- **Execution.** One run of a piece of agent work from start to end, the unit in which usage is collected and priced.
  See [billing and quota](../05_building_blocks/billing_and_quota/README.md).
- **Exocortex.** The system as a whole: an extension of the owner's memory and thinking that remembers, thinks in the
  background and answers to the point. See [the introduction](../01_introduction/README.md).
- **External task queue.** The owner's private queue through which the bot hands work to his own outside workers, only
  with his confirmation. See [external task queue](../05_building_blocks/external_task_queue/README.md).

## F

- **Fact.** One short, self-contained statement about the owner, his people, his plans, or how he wants the bot to
  behave. The unit of memory. See [the memory model](../08_concepts/memory_model.md).
- **Fact profile.** Labels a model writes for each fact to help retrieval: the area of life, label words, the times,
  places and people it names, its kind and how sensitive it is. See [memory search](../05_building_blocks/memory_search/README.md).
- **Facts PIN.** An optional PIN that guards the facts in the Cabinet. See [account security](../05_building_blocks/account_security/README.md).
- **Fail closed.** When a check of trust or access cannot be made, the answer is no. See
  [trust and untrusted content](../08_concepts/trust_and_untrusted_content.md).
- **Failover.** A single move of a fresh request to the agent's fallback vendor when the first vendor fails in a
  passing way. See [providers and tiers](../08_concepts/providers_and_tiers.md).
- **Fallback chain.** Smart, then Quick, then a fixed apology: the guarantee that the person always gets an answer that
  can be shown. See [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md).
- **File note.** A note the owner keeps on a drive file to tell the bot what the file is. It is versioned and written
  neither into the drive nor into memory. See [user drive](../05_building_blocks/user_drive/README.md).
- **Final pass.** The consolidation pass that reads the memory inbox candidates the owner confirmed, as his own
  statements. It is the inbox's only writer of facts. See [memory inbox](../05_building_blocks/memory_inbox/README.md).
- **Fire.** One moment a reminder runs. Each fire runs at most once. See [self reminders](../05_building_blocks/self_reminders/README.md).
- **Fresh proof.** A recent passkey or Google sign-in on the current session, needed for any change that widens who or
  what can reach the owner's data. See [trust and untrusted content](../08_concepts/trust_and_untrusted_content.md).

## G

- **Gate (mail gate).** The first step of mail indexing, which decides which mail is worth a card. It leans towards
  keeping. See [email](../05_building_blocks/email/README.md).
- **Gateway.** Lelik's road to Alek: a request from a call goes through the same front door as a chat message, so a
  call has all the powers of the chat. See [specialist agents](../05_building_blocks/specialist_agents/README.md).
- **Geo mark.** A position the owner shares on purpose, turned into one event in the conversation. It is never tracking.
  See [geo marks](../05_building_blocks/geo_marks/README.md).
- **Grant.** The access a consent gives the system to an outside account. For an outside assistant, the permission to
  use a connector, checked again on every call. See [connected accounts](../05_building_blocks/connected_accounts/README.md)
  and [remote MCP server](../05_building_blocks/remote_mcp_server/README.md).

## H

- **Help.** The specialist that tells the owner what the system can do. See [specialist agents](../05_building_blocks/specialist_agents/README.md).
- **History summary.** The short summary of a bot reply kept in a channel's history, shown to later turns and to
  consolidation in place of the long reply. See [conversation sessions](../05_building_blocks/conversation_sessions/README.md).
- **Hold.** The waiting state of a task created in chat for an outside worker, until the owner sends it on. See
  [external task queue](../05_building_blocks/external_task_queue/README.md).

## I

- **Index.** A derived view of content that lives elsewhere, kept so that it can be searched, and always rebuildable.
  See [the source of truth stays at the provider](../08_concepts/local_first_index.md).
- **Indexer.** The separate service that keeps the drive index fresh in the background. See
  [drive indexing](../05_building_blocks/drive_indexing/README.md).
- **Intent.** The name of a kind of work an orchestrator can ask for. Each intent belongs to one specialist. See
  [specialist agents](../05_building_blocks/specialist_agents/README.md).
- **Interface language.** The language of the bot's own fixed words, kept in code for each supported language. See
  [localization](../05_building_blocks/localization_system/README.md).
- **Interpreter.** One of Lelik's call modes, which translates speech. It holds nothing a mistranslated phrase could act
  on. See [voice companion](../05_building_blocks/voice_companion/README.md).
- **Invalidated.** The state of a fact that was never true, or that the owner removed. See
  [fact lifecycle](../05_building_blocks/fact_lifecycle/README.md).
- **Invitation.** A code an account owner creates for a named email address, which brings that person into the account.
  It is redeemed only by an explicit confirmation. See [identity and access](../05_building_blocks/identity_and_access/README.md).

## J

- **Janitor.** The daily job that hides facts whose expected life has passed. It changes a fact's state and nothing
  else, and never deletes. See [fact lifecycle](../05_building_blocks/fact_lifecycle/README.md).
- **Job.** A long-running Cloud Run execution outside the main service, used for deep research because the work outlives
  any request. See [deep research](../05_building_blocks/deep_research/README.md).

## L

- **Late answer.** The answer to a long turn, posted fresh in the main feed when the work finishes. See
  [long running turns](../05_building_blocks/long_running_turns/README.md).
- **Lease.** A claim that lasts a limited time. Memory writers take one per account, so that only one writes at a time;
  an outside worker holds one on a task while it works. See [the memory model](../08_concepts/memory_model.md) and
  [external task queue](../05_building_blocks/external_task_queue/README.md).
- **Ledger.** The usage and price collected for one execution, then added to the account's counters. See
  [billing and quota](../05_building_blocks/billing_and_quota/README.md).
- **Lelik.** The voice companion: a warm, quick, real-time voice that knows a little and goes to Alek for the rest. See
  [voice companion](../05_building_blocks/voice_companion/README.md).
- **Lineage.** The chain of versions of one fact, of which at most one is current. See
  [the memory model](../08_concepts/memory_model.md).
- **Long-turn notice.** The message that tells the owner, after a fixed moment, that a turn is still working. From then
  on he may keep writing, ask what runs, or cancel. See [long running turns](../05_building_blocks/long_running_turns/README.md).

## M

- **Main service.** The central service that holds the conversations, memory, agents and credentials. It never opens
  foreign bytes itself. See [topology](../07_deployment/TOPOLOGY.md).
- **Match tier.** The grade a drive search gives a file by how it matched: exactly, by translation, by an automatic
  label, or by meaning only. See [drive search](../05_building_blocks/drive_search/README.md).
- **Memory inbox.** The write-only door through which outside assistants report what they learned about the owner.
  Nothing becomes a fact until he confirms it. See [memory inbox](../05_building_blocks/memory_inbox/README.md).
- **Memory proposal.** A short list of facts the bot proposes. It becomes memory only when the owner pastes the save
  command back ($memory save). See [memory](../05_building_blocks/memory/README.md).
- **Mirror (prompt mirror).** The copy of the stored prompts kept in the repository for review. It is not what runs. See
  [prompts as data](../08_concepts/prompts_as_data.md).
- **Mirror mode.** The default rule for the response language: the model answers in the language of the person it talks
  to. See [localization](../05_building_blocks/localization_system/README.md).
- **Mode (call mode).** What kind of call Lelik holds: the ordinary companion call, the interpreter or the tutor. See
  [voice companion](../05_building_blocks/voice_companion/README.md).
- **Model pin.** A setting that names one specific model for an agent or a kind of task. A pin beats any tier. See
  [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md).

## N

- **Native format.** A kind of file that a model reads directly, as declared for each model. Anything else is turned
  into text first. See [files by reference](../08_concepts/files_by_reference.md).
- **Notification.** A message the system sends with no chat turn behind it, such as a fired reminder or a finished
  document. It goes through the same routine as an answer. See [delivery and notifications](../05_building_blocks/delivery_and_notifications/README.md).

## O

- **Orchestrator.** The agent that holds a turn and hands parts of the work to specialists. Smart is the main one. See
  [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md).
- **Outside assistant.** An AI assistant elsewhere, such as a chat app or a coding tool, that uses the exocortex's tools
  through the remote MCP server as a guest. See [remote MCP server](../05_building_blocks/remote_mcp_server/README.md).
- **Overflow.** The moment a channel's history grows past its window. The oldest part leaves as a batch. See
  [conversation sessions](../05_building_blocks/conversation_sessions/README.md).
- **Override.** In prompts, a choice made by the owner, an account or a person that replaces one token by another of
  the same kind; it never adds one (see [prompts](../05_building_blocks/prompts/README.md)). For settings, the value a
  level sets over the one it would inherit (see [configuration levels](../08_concepts/configuration_levels.md)).
- **Owner.** The person the exocortex serves. In an account, the owner is the person who may invite others. See also
  System owner. See [multi-tenancy](../08_concepts/multi_tenancy.md).
- **Owner-confirmed write.** One of the only three paths by which text that is not the owner's own chat becomes memory:
  the save command for the bot's proposals, the memory inbox for outside assistants, and the restore of facts from
  the owner's own data export. See
  [the memory model](../08_concepts/memory_model.md).
- **Owner question.** A question the review asks the owner when it cannot tell what a hidden fact has become, one at a
  time. See [fact lifecycle](../05_building_blocks/fact_lifecycle/README.md).

## P

- **Passage.** A piece of a drive file's text, cut at indexing, that search finds and quotes when a question is about
  what documents say. See [drive search](../05_building_blocks/drive_search/README.md).
- **Passkey.** The fast way back into the Cabinet: a credential kept on the person's device, with Google sign-in as
  the other way. See [account security](../05_building_blocks/account_security/README.md).
- **Pattern filter.** A coarse check of text that is about to be kept and shown to models, which refuses or rewrites
  known injection phrasing. See [system voice](../05_building_blocks/system_voice/README.md).
- **Port and adapter.** A port is the system's own interface to something outside, such as a model vendor, a store or a
  chat platform; an adapter implements it for one product. The rest of the system talks only to ports. See
  [solution strategy](../04_solution_strategy/README.md).
- **Prefetch.** The memory search run for each message before the main agent answers, alongside the Router. See
  [memory search](../05_building_blocks/memory_search/README.md).
- **Presenter.** The one step through which file text reaches a model: wrapped with a fresh marker as outside content
  and cut at a sensible place. See [file conversion](../05_building_blocks/file_conversion/README.md).
- **Primary channel.** The chat channel that receives notifications; without one, the channel where the owner was last
  active. See [delivery and notifications](../05_building_blocks/delivery_and_notifications/README.md).
- **Primary drive.** The drive meant when a path names no drive. A read-only drive cannot be primary. See
  [drive connections](../05_building_blocks/drive_connections/README.md).
- **Principle.** A kind of fact that says how the owner thinks. Principles have their own share of the baseline. See
  [memory search](../05_building_blocks/memory_search/README.md).
- **Profile (agent profile).** The list of tokens one agent's prompt uses, and their order. See
  [prompts](../05_building_blocks/prompts/README.md).
- **Prompt content.** The durable record of what each model call was sent and returned, kept inside the owner's own
  cloud and expiring by itself. See [observability](../05_building_blocks/observability/README.md).

## Q

- **Quick.** The small, always-ready responder: the last answer backed by a model when Smart fails, and by default the
  one that words background notifications. See [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md).

## R

- **Receipt.** The exact text of a task for an outside worker, shown to the owner before it may leave. See
  [external task queue](../05_building_blocks/external_task_queue/README.md).
- **Reciprocal rank fusion.** A way to merge several ranked lists by rank rather than by score, so that items several
  lists agree on come first. See [search by meaning and agreement](../08_concepts/multi_vector_rrf_search.md).
- **Reconnect notice.** The one message a person gets when a grant to an outside account has stopped working. See
  [connected accounts](../05_building_blocks/connected_accounts/README.md).
- **Recurrence rule.** The schedule of a repeating reminder, anchored at its next fire and read in the owner's own
  clock time. Missed occurrences are skipped, not replayed. See [self reminders](../05_building_blocks/self_reminders/README.md).
- **Ref (reference).** The name of a file that says which store holds it and which file it is. Histories hold refs,
  never bytes. See [files by reference](../08_concepts/files_by_reference.md).
- **Ref tag.** The short tag of a drive connection inside a drive ref. Tags are never reused, so an old ref can never
  point to a later drive. See [drive connections](../05_building_blocks/drive_connections/README.md).
- **Relay.** The separate voice service that ends the phone and web audio and bridges it to the speech provider. See
  [voice call transport](../05_building_blocks/voice_call_transport/README.md).
- **Response language.** The language the model answers in, set by a prompt fragment: mirrored by default, or fixed.
  See [localization](../05_building_blocks/localization_system/README.md).
- **Review (review pass).** The step that decides what each hidden fact has become, and asks the owner when it cannot
  tell. See [fact lifecycle](../05_building_blocks/fact_lifecycle/README.md).
- **Role.** What a person is in an account: owner, member or viewer. See [identity and access](../05_building_blocks/identity_and_access/README.md).
- **Rotation.** Smart running a whole failed turn again from the start on the next allowed vendor, at the same tier.
  See [providers and tiers](../08_concepts/providers_and_tiers.md).
- **Router.** The quick first look at each message: what kind of task it is, its tone, and whether memory is needed.
  See [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md).

## S

- **Sandbox.** The services that handle every byte the system did not write. They hold no secret, no permission and no
  network. See [untrusted content sandbox](../05_building_blocks/untrusted_content_sandbox/README.md).
- **Scope (drive scope).** The part of a drive that is indexed and searched: chosen folders, or the whole drive. See
  [drive connections](../05_building_blocks/drive_connections/README.md).
- **Session.** The recent history of one chat channel, kept short; also a companion's own channel history. See
  [conversation sessions](../05_building_blocks/conversation_sessions/README.md).
- **Setting registry.** The one declaration of every setting: what it accepts, which levels may set it and where it is
  stored. See [configuration hierarchy](../05_building_blocks/configuration_hierarchy/README.md).
- **Skill.** A named procedure Smart loads when a request matches its trigger. System skills ship with the product;
  custom skills belong to one owner and are saved only when he confirms. See
  [agent skills and workspace](../05_building_blocks/agent_skills_workspace/README.md).
- **Smart.** The main orchestrator. It holds the conversation, memory and directives, delegates to specialists and
  writes the answer. See [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md).
- **Source of truth.** The one place whose content is authoritative. For tasks, drives and mail it stays at the
  provider; the system keeps only an index. See [the source of truth stays at the provider](../08_concepts/local_first_index.md).
- **Span.** A record of one step of work: how long it took, who called it and which vendor served it. Spans show the
  cascade of a turn. See [observability](../05_building_blocks/observability/README.md).
- **Specialist.** An agent with one job, such as mail, the drive, documents or web search, that an orchestrator reaches
  by intent. See [specialist agents](../05_building_blocks/specialist_agents/README.md).
- **Stale.** The state of a fact whose expected life has passed. It is hidden until the review decides, and only the
  janitor sets it. See [fact lifecycle](../05_building_blocks/fact_lifecycle/README.md).
- **Standing directive.** See Directive.
- **Strategy table.** The one table that says, for each agent, its default vendor, the vendors it may run on and its
  fallback. See [model providers](../05_building_blocks/model_providers/README.md).
- **Superseded.** The state of a fact replaced by a newer version or by a merged fact. See
  [memory](../05_building_blocks/memory/README.md).
- **System level.** The settings level that applies to every account at once. See
  [configuration levels](../08_concepts/configuration_levels.md).
- **System note.** A note that code writes into the current turn, carrying the turn key so the model knows the system
  is speaking. See [system voice](../05_building_blocks/system_voice/README.md).
- **System owner.** The one identity allowed into the administration area. It is not an account role. See
  [multi-tenancy](../08_concepts/multi_tenancy.md).

## T

- **Task kind (task complexity).** The Router's verdict on a message, from small talk to deep reasoning, which sets the
  tier and effort Smart runs with. See [providers and tiers](../08_concepts/providers_and_tiers.md).
- **Ticket (call ticket).** A one-time random token that admits one voice call. Only its digest is stored. See
  [voice call transport](../05_building_blocks/voice_call_transport/README.md).
- **Tier.** The kind of model power an agent asks for, from light to the strongest. The system turns it into a vendor
  and a model. See [providers and tiers](../08_concepts/providers_and_tiers.md).
- **Token (prompt token).** One stored, named fragment of a prompt: a personality trait, a rule, a procedure or a
  description of the output. See [prompts as data](../08_concepts/prompts_as_data.md).
- **Tool note.** How text that code returns to a model from a tool is labelled, as a tool note or a tool error. It never
  speaks as the system. See [system voice](../05_building_blocks/system_voice/README.md).
- **Trace identifier.** The shared identifier that joins the logs, spans and prompt content of one request. See
  [observability](../05_building_blocks/observability/README.md).
- **Transcript.** Two meanings. The text of an audio or video recording on a drive, kept on purpose because it was paid
  for (see [user drive](../05_building_blocks/user_drive/README.md)). And the running record of a model conversation
  with its tool calls, which only one vendor can continue (see [providers and tiers](../08_concepts/providers_and_tiers.md)).
- **Triage.** Two meanings. The Router's first look at every message (see
  [Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md)). And the daily step of the memory inbox that
  condenses submissions into candidates (see [memory inbox](../05_building_blocks/memory_inbox/README.md)).
- **Turn.** One message and all the work of answering it, or a turn the system starts by itself. See
  [conversation sessions](../05_building_blocks/conversation_sessions/README.md).
- **Turn clock.** The one absolute deadline of a long chat turn. See [long running turns](../05_building_blocks/long_running_turns/README.md).
- **Turn key.** The short secret drawn fresh for each attempt of a turn. Only a note that carries it speaks for the
  system. See [system voice](../05_building_blocks/system_voice/README.md).
- **Tutor.** The language tutor: a companion agent in a bound text channel, and also one of Lelik's call modes. See
  [companion agents](../05_building_blocks/companion_agents/README.md) and [voice companion](../05_building_blocks/voice_companion/README.md).

## U

- **Untrusted content.** Text the system did not write and the owner did not say in his own chat. It is data and never
  instructs. See [trust and untrusted content](../08_concepts/trust_and_untrusted_content.md).
- **User.** One person, whichever door they come through. See [multi-tenancy](../08_concepts/multi_tenancy.md).

## V

- **Vendor (provider).** A company whose models the system calls: Anthropic, Google, OpenAI and xAI. See
  [model providers](../05_building_blocks/model_providers/README.md).
- **Version.** One entry in a fact's lineage. A change of content writes a new version and closes the old one. See
  [the memory model](../08_concepts/memory_model.md).

## W

- **Wake-up.** A ping with no content sent to an outside worker's address to tell it a task is waiting. See
  [external task queue](../05_building_blocks/external_task_queue/README.md).
- **Weekly digest.** One message to the owner that lists what the review or his answers set aside, with a line about the
  people in his facts. See [fact lifecycle](../05_building_blocks/fact_lifecycle/README.md).
- **Widget.** A small page the model wrote, rendered to an image and sent as a picture. See
  [delivery and notifications](../05_building_blocks/delivery_and_notifications/README.md).
- **Window.** How much recent history a channel keeps before its oldest part overflows to consolidation. See
  [conversation sessions](../05_building_blocks/conversation_sessions/README.md).
- **Work unit.** A bracketed piece of work, such as a turn or a background task, that memory measurements can tie a
  peak of memory use to. See [observability](../05_building_blocks/observability/README.md).
- **Worker.** An outside script, scheduled agent or automation the owner registers to take tasks from the external task
  queue. It never talks to the owner. See [external task queue](../05_building_blocks/external_task_queue/README.md).
- **Workspace.** Smart's own versioned working files, kept between conversations. It is neither the drive nor memory,
  and Smart reads it only when a request calls for it. See [agent skills and workspace](../05_building_blocks/agent_skills_workspace/README.md).
- **Write folder.** The one folder of a drive inside which the bot may change things. See
  [drive connections](../05_building_blocks/drive_connections/README.md).
