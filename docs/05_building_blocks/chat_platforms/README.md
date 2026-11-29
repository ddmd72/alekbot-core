<!-- human-doc
about:
  src/adapters/slack/
  src/adapters/telegram/
  src/composition/slack_adapter_factory.py
  src/composition/telegram_adapter_factory.py
  src/composition/platform_kit.py
  src/utils/circuit_breaker.py
  scripts/admin/add_telegram_secrets.sh
-->
# Chat platforms: the doors into the system

## What it is for

The owner talks to the system in Slack and in Telegram. These two platforms are doors and nothing more. A door turns
whatever the platform sends (a signed webhook, a button press, a slash command, a forwarded message, a voice note) into
one platform-neutral message, hands it to the shared conversation machinery, and later draws the answer back in the
platform's own style: its markup, its length limits, its status bubbles, its file uploads.

Everything that makes the system intelligent happens behind the door and is the same for both: the turn, memory, the
agents. A door holds no business logic. It does not decide who may talk to the bot, it does not choose agents, and it
does not interpret commands.

## How it fits

- Behind the door is the conversation machinery described in [conversation sessions](../conversation_sessions/README.md)
  and the turn itself in [smart orchestrator](../smart_orchestrator/README.md).
- Who may talk is decided by the identity layer ([identity and access](../identity_and_access/README.md)). Both doors
  ask it on every processed message and show the registration instruction to people it refuses.
- Work that must outlive the webhook goes through the queue; see [background work](../background_work/README.md) and
  [long running turns](../long_running_turns/README.md).
- What comes back as files, images, widgets and links is prepared by
  [delivery and notifications](../delivery_and_notifications/README.md); the door only performs the final post.
- Language of fixed phrases comes from [localization system](../localization_system/README.md).
- Location pins arrive through a door and are handled by [geo marks](../geo_marks/README.md).

The boundary sits at the neutral message on purpose. If the door stops at the neutral message, a third platform is a
new door and not a rewrite, and no business rule can accidentally depend on how Slack or Telegram behaves.

## How it works

**Slack, inbound.** Slack posts a signed event to the service. The door first checks the signature on the raw bytes,
and only then reads the content, even for the one-time challenge Slack sends when an app is set up, so a forged
request is never answered. The event is then put on a queue under a name derived from Slack's event id, and the door
answers at once. A worker takes it from the queue, runs the authorization, and starts the turn.

Two facts force this shape. Slack expects an acknowledgement within seconds, and the hosting platform throttles the
processor as soon as a response is sent, so anything started after the answer would stall or die. Hence the door only
verifies and enqueues, and the real work runs in a queued task.

**Slack, retries and busy sessions.** Slack redelivers events it believes were lost. The queue's task name is the only
dedup: a redelivery finds the same name already queued and counts as done. Within one session the turns are ordered by
a lock. If a turn finds the lock busy, it waits a little, then puts itself back on the queue a few times, and if the
session is still busy the owner gets a short notice that the message was not processed. A turn that runs long
releases the lock early so a following message is not held hostage.

**Slack, buttons and slash commands.** A button press and a slash command are thin entries into the same machinery.
A press is verified, queued as an interactive-choice task and applied, and the message is redrawn. A slash command is
treated as the owner's command typed in the bot's own direct message, and always answers there, never in the channel
it was typed in. Adding a command needs only configuration in the Slack app.

**Slack, bound channels.** A channel can be handed to one agent. For such channels the history is read back from Slack
itself, so the channel's own record stays the truth.

**Telegram, inbound.** The webhook carries a shared secret in a header, which is checked before anything is parsed.
Only plain messages are handled. Edits, callbacks and similar updates are acknowledged and ignored. In production
the update is queued and the webhook answers at once; the queued handler always answers success even when the turn
failed, because a retry would run a turn that was already written. Without a queue (local development) the turn runs
inline and a stored mark keeps duplicates out.

**Telegram, differences.** The Bot API gives a file id rather than a link, so files are resolved for each message,
voice messages are marked as voice and named so the transcription service knows the container, and a failed file is
dropped without stopping the rest. There is no channel binding, because the Bot API has none, and no buttons: a
Telegram question is a numbered list answered by replying with the number. A forwarded message is someone else's text:
it is never taken as a command and never as a location mark. A plain location pin is a geo mark; a venue or a live
location gets a one-line notice and is not taken.

**Formatting, both sides.** Answers are cut into chunks that fit the platform. On Telegram, cutting text can break its
markup, so formatting is defensive in three layers: special characters are escaped, unpaired markers are stripped, and
if Telegram still refuses the markup the message is sent again as plain text. Text the bot did not write, and text
that must show markup characters as they are, goes out literally, with the platform's control sequences neutralised so
that a quoted mention or a quoted channel-wide ping is shown and not obeyed.

## Principles and what must never break

- **Verify before parse.** No webhook content is read before its signature or secret is checked. An empty secret
  refuses everything rather than accepting everything.
- **Acknowledge fast, work in the queue.** A route only verifies and enqueues. Work started after the response is
  throttled or killed by the hosting platform.
- **A platform retry must never create a second turn.** The queue task name is the dedup. Re-queued busy copies get
  their own names so they are not mistaken for the original.
- **Authorization is not the door's job.** The identity layer runs on every message and a refusal starts no turn.
- **A command's text is never logged.** Commands can carry a facts PIN or a duress code.
- **The session lock is per process.** It orders turns only because the main service runs as a single instance.
  Allowing more instances silently breaks turn ordering.
- **A mention carries no channel type.** A command given by mention is therefore treated as a channel command and
  checks that need a direct message fail closed. Keep it that way.
- **Telegram is all or nothing.** If the Telegram door cannot be built, the bot runs without Telegram. A malformed
  configuration still stops startup, because it is validated before that guard.
- **The file link on Telegram embeds the bot's token.** It is never logged and travels only inside the attachment.
- **A forwarded message is not the owner's command.** It may be text from anyone.
- **Doors do not translate.** They draw what they are given, in a platform's style, and add no meaning.

## Decisions behind it

- [Slack socket mode removal](../../04_solution_strategy/decisions/slack_socket_mode_removal.md): why events arrive only
  over the signed web endpoint.
- [Slack slash commands](../../04_solution_strategy/decisions/slack_slash_commands.md): commands run as typed commands,
  queued, answered in the bot's own chat.
- [Worker task dedup](../../04_solution_strategy/decisions/worker_task_dedup.md): why the task name is the dedup.
- [Long running turns RFC](../../10_rfcs/LONG_RUNNING_TURNS_RFC.md) and its
  [decision record](../../04_solution_strategy/decisions/long_running_turns.md): why a turn can outlive the request and
  how the late answer arrives.
- [Composition root consumers](../../04_solution_strategy/decisions/composition_root_consumers.md): why Telegram stays
  all or nothing.
- [Geo marks RFC](../../10_rfcs/GEO_MARKS_RFC.md): location pins.

## Where to start reading

- src/adapters/slack/http_adapter.py
- src/adapters/slack/response_channel.py
- src/adapters/telegram/webhook_adapter.py
- src/adapters/telegram/response_channel.py
- src/composition/slack_adapter_factory.py
- src/composition/telegram_adapter_factory.py
