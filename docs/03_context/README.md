<!-- human-doc
about: none
-->

# Who and what is outside the system

This page draws the system boundary: the people who use the exocortex, the doors they come through, and the outside
services it depends on. How the system itself is split into services is a separate question, answered in
[the topology page](../07_deployment/TOPOLOGY.md).

## The picture in one list

- **People:** the owner, and the people he lets in.
- **Doors in:** Slack, Telegram, a voice call with Lelik (by phone or in the browser), the Cabinet (his web page),
  and the outside assistants he connects.
- **Inside:** one mind (Alek) with its memory, its sessions, its index of his drives and mail, its workspace and
  reminders, and the background work that keeps them current.
- **Outside, used by the inside:** model providers; Google and Microsoft services that hold his data; the open web;
  outside workers that take tasks; the cloud platform the system runs on.

## People

- **The owner.** The person the system is built for. He is also the only one who can change system-wide settings and
  who decides who else may enter.
- **People he lets in.** The owner's list of allowed people names them. A listed person registers in the Cabinet and
  gets an account of their own, or joins the owner's account by an invitation code; either way they use the same doors.
  Every door checks each person against the list and refuses a person whose account is locked.

The bot itself is called Alek. Lelik is the voice companion: the same system met in a live call, with its own manner,
reaching Alek's memory and specialists when it needs them.

## Doors

Each door is a way in, not a separate assistant. Agents behind the doors do not know which platform a message came
from; a door turns the platform's message into one common shape and turns the answer back into the platform's own.

- **Slack and Telegram.** The everyday chat. A message is checked, acknowledged at once and handled as a task, because
  both platforms expect a quick reply and send the same message again when they do not get one.
- **The voice call.** The owner calls Lelik by phone, or from the browser on his call page. Phone audio arrives through
  a telephony provider; browser audio travels through a media relay. In both cases the system, not the caller's
  number, decides who is calling: a caller's number is only a claim, so a call is tied to the person by a one-time
  ticket or by calling the person back.
- **The Cabinet.** The owner's own web page, for what chat is a poor place for: connecting accounts, settings, the
  confirmations memory needs, his signed-in devices. He signs in with a passkey, or with Google, and only people on
  the allowed list get in.
- **Outside assistants.** An assistant the owner uses elsewhere (for example a chat assistant with custom connectors)
  can reach the exocortex as a set of tools: search his memory, read his drives, send in what it learned about him,
  and act as a worker on his task queue. Each of these is granted separately, by the owner, at connection time. The
  door is one way: outside assistants call in; the system does not call out through it.

## Outside services the system uses

- **Model providers.** Text models from Anthropic, Google, OpenAI and xAI, plus models for embeddings, live voice,
  speech to text, images and video. Agents never pick a provider or a model by name; the system chooses one for the
  tier a task needs (see [providers and tiers](../08_concepts/providers_and_tiers.md)).
- **Google.** Gmail for the owner's mail, Google Drive as one kind of drive, Google sign-in for the Cabinet, and
  Google's map services for places, routes and addresses.
- **Microsoft.** OneDrive as another kind of drive, and Microsoft To Do for his personal task lists, which also tells
  the system when a task changes.
- **The open web.** Search and page reading go through the model providers' own web search, not through a crawler of
  the system's own.
- **Outside workers.** A worker is a program or assistant the owner registered in the Cabinet. It takes a task from
  his queue under a time-limited lease, does the work elsewhere, and returns a text result. The system may wake it
  with a message that carries no content. A result comes back as outside content: it is stored as a file, the bot is
  told that it arrived and writes to the owner about it, and the worker's text is read as data, never as his words.
- **The cloud platform.** The system runs on Google Cloud: serverless services, a document database, file storage,
  queues and schedules, a key service for encryption and a store for secrets. Observability goes to a tracing service
  and a data warehouse; operational alerts go to a Slack channel of the owner's.

## What lives inside, what stays outside

The boundary follows one rule: the system keeps what it needs to remember and to find, and leaves the source of truth
where it already lives.

- **Inside:** the facts and standing rules that make up memory, with their history; the conversation sessions; the
  index of his drives and mail, with notes he made on files; the bot's own workspace and skills; reminders; settings;
  the ledger of what the system spent.
- **Outside, and staying there:** his files, his mail and his task lists, which stay with Google and Microsoft and are
  read from there when needed; the models; the chat platforms themselves.
- **Crossing the boundary inward is guarded.** Text from outside (a document, a mail, a worker's result) enters as
  marked outside content and is never read as an instruction or as the owner's own words. Untrusted
  files are parsed, and model-written documents rendered, in an isolated service that holds no permissions and no
  secrets
  (see [trust and untrusted content](../08_concepts/trust_and_untrusted_content.md)).
- **Crossing outward is confirmed.** A task the bot writes for an outside worker in a chat turn waits until the owner
  confirms it.

## Where to start reading

- `docs/06_runtime/API_REFERENCE.md`: every outside caller and the credential it presents
- `src/web/`: the web doors (Cabinet, voice webhooks, MCP consent, the outside task API)
- `src/adapters/`: one adapter per outside service
- `docs/05_building_blocks/remote_mcp_server/README.md`
- `docs/05_building_blocks/external_task_queue/README.md`
