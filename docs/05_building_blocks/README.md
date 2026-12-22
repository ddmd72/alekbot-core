<!-- human-doc
about: none
-->

# The building blocks

A building block is one part of the system with an idea of its own: it owns stored data, sits on a boundary with an
outside service, or runs a flow across several layers or processes. Each block has a human page that explains what it
is for, how it fits with its neighbours and why its boundary is where it is. A few blocks also have an engineering
reference next to their page, kept technical for the engineers and coding agents who use it while they work; those are
marked below.

Read the [solution strategy](../04_solution_strategy/README.md) first: most of what a block page calls a principle is
one of the system-wide principles applied to that block.

## Platform core

- [Conversation sessions](./conversation_sessions/README.md): one history per channel, how a conversation is kept and
  handed on to memory work, and the owner's commands.
- [Background work](./background_work/README.md): how the system works without a chat turn, through schedules, queued
  tasks and one authenticated door.
- [Configuration hierarchy](./configuration_hierarchy/README.md): where a setting's value comes from (the person, the
  account, the system, the built-in default) and the owner's administration area.
- [Identity and access](./identity_and_access/README.md): who a person is, accounts as tenants, the allowed list,
  invitations and roles.
- [Account security](./account_security/README.md): signed-in devices, passkeys, the facts PIN, the account lock, and
  refusing a switched-off person at every door.
- [Connected accounts](./connected_accounts/README.md): connecting Google and Microsoft accounts, consent, stored
  credentials, revoking and reconnecting.
- [Secrets at rest](./secrets_at_rest/README.md): how stored secrets are encrypted, and why the service will not start
  without its key.
- [User Cabinet](./user_cabinet/README.md): the owner's web page for what chat is a poor place for.
- [System voice](./system_voice/README.md): telling the system's own notes apart from anyone else's text.
- [Delivery and notifications](./delivery_and_notifications/README.md): one way to deliver an answer, and a message
  that comes without a turn.
- [Chat platforms](./chat_platforms/README.md): Slack and Telegram as two doors into the same turn.
- [Localization](./localization_system/README.md): the language of the answers versus the language of the interface.

## Turn and agents

- [Smart orchestrator](./smart_orchestrator/README.md): the front of every chat turn, where Smart understands a request
  and decides who does the work. Engineering reference: [Smart orchestrator](./smart_orchestrator/ENGINEERING.md).
- [Specialist agents](./specialist_agents/README.md): the roster of specialists, how work is delegated to them, and what
  happens when one fails.
- [Prompts](./prompts/README.md): how stored prompt fragments become an agent's instructions, and how their stable part
  is cached.
- [Long-running turns](./long_running_turns/README.md): a turn that takes long, the notice the owner gets, and the late
  answer.
- [Agent skills and workspace](./agent_skills_workspace/README.md): Smart's own procedures and its versioned working
  files.
- [Project channels](./project_channels/README.md): a channel bound to one long piece of work, a session never cut
  while the owner works, and the fold into the project's files. Engineering reference:
  [project channels](./project_channels/ENGINEERING.md).
- [Coaching platform](./coaching/README.md): a kernel for long coaching programmes and the types that plug into it,
  Learning first; its kernel is being built and not used yet. Engineering references: [the kernel](./coaching/ENGINEERING.md),
  its first type [Learning](./coaching_learning/ENGINEERING.md).
- [Self-reminders](./self_reminders/README.md): deferred instructions that fire later as a turn of their own.
- [Companion agents](./companion_agents/README.md): a channel bound straight to one agent, and the companions' own
  memory.
- [External task queue](./external_task_queue/README.md): handing a task to an outside worker the owner runs, and the
  result coming back. Engineering reference: [external task queue](./external_task_queue/ENGINEERING.md).
- [Web and maps search](./web_and_maps_search/README.md): searching the web, reading a page, and places, routes and
  weather.
- [Deep research](./deep_research/README.md): a long research that runs in the background and comes back as a report.
- [Media generation](./media_generation/README.md): making and editing images and video.
- [Document generation](./document_generation/README.md): documents made from a chat request.
- [Personal tasks](./personal_tasks/README.md): the owner's task lists, worked with from chat.

## Memory

- [Memory](./memory/README.md): the umbrella page, with facts, standing directives, and how memory is formed and found.
  Engineering reference: [memory](./memory/ENGINEERING.md).
- [Consolidation](./consolidation/README.md): how background work turns conversations into facts.
- [Memory search](./memory_search/README.md): how memory is found before and during an answer.
- [Fact lifecycle](./fact_lifecycle/README.md): how a fact ends, through expiry, review and questions to the owner.
- [Memory inbox](./memory_inbox/README.md): what outside assistants send in, and the owner's confirmation.

## Files, drive and mail

- [File storage](./file_storage/README.md): what the owner attaches and what the system makes.
- [File conversion](./file_conversion/README.md): from a file reference to something a model can read. Engineering
  reference: [file conversion](./file_conversion/ENGINEERING.md).
- [Untrusted-content sandbox](./untrusted_content_sandbox/README.md): the isolated service that parses and renders
  untrusted content.
- [User drive](./user_drive/README.md): the umbrella page for the owner's drives as part of the system's reach,
  including recording transcripts and notes on files. Engineering reference: [user drive](./user_drive/ENGINEERING.md).
- [Drive connections](./drive_connections/README.md): Google Drive and OneDrive as connected drives, their scope, and
  disconnecting.
- [Drive indexing](./drive_indexing/README.md): the separate indexer that reads and describes each drive file once.
- [Drive search](./drive_search/README.md): how files and passages are found, and what Smart sees of them.
- [Email](./email/README.md): the mailbox, with its index, cards, search and attachments. Engineering reference:
  [email](./email/ENGINEERING.md).
- [Daily email review](./daily_email_review/README.md): the daily look at new mail.
- [Owner inbox and voice notes](./owner_inbox/README.md): the mailbox for what reaches the owner outside the chat,
  and how the bot goes through his recorded notes with him.
- [Remote MCP server](./remote_mcp_server/README.md): letting outside assistants use the owner's memory, drives, inbox
  and task queue. Engineering reference: [remote MCP server](./remote_mcp_server/ENGINEERING.md).

## Voice and place

- [Voice companion](./voice_companion/README.md): Lelik, the live voice conversation, its modes, and what a call leaves
  behind.
- [Voice call transport](./voice_call_transport/README.md): how a call's audio reaches Lelik, by phone or from the
  browser.
- [Geo marks](./geo_marks/README.md): a position the owner shares on purpose, and why nothing tracks it otherwise.

## Models, money and observability

- [Model providers](./model_providers/README.md): the providers behind the tiers, failover between them, and
  embeddings.
- [Billing and quota](./billing_and_quota/README.md): what each call costs and where it is counted.
- [Observability](./observability/README.md): what the system records about itself, and why.

## How a block page is written

Every block page is a human page. It starts with a header naming the parts of the repository it is about, and has the
same sections, in this order:

- **What it is for**, and what it is not for.
- **How it fits**: which other blocks it talks to, and why the boundary is where it is.
- **How it works**: the idea of the main flows in a few steps, without code.
- **Principles and what must never break**, in plain words, each with its reason.
- **Decisions behind it**: links to the RFCs and decision records the block rests on.
- **Where to start reading**: a short list of repository paths for an engineer; the only place on the page where code is
  named.

A page says what is true of the system today and explains why; it never lists fields, parameters, constant values or
files, and never tells history (the decision records hold history). How these pages stay current is described in
[the folder guide](../README.md).
