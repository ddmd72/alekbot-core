<!-- human-doc
about:
  src/services/rich_content_service.py
  src/services/user_notification_service.py
  src/adapters/playwright_html_renderer.py
  src/adapters/notification_channel_factory.py
  src/adapters/firestore_notification_state_adapter.py
  src/ports/html_renderer_port.py
  src/ports/platform_media_port.py
  src/ports/notification_channel_factory_port.py
  src/ports/notification_state_port.py
  src/ports/interactive_message_port.py
  src/services/command_confirmation/
  src/domain/link_previews.py
  src/domain/notification.py
  src/domain/notification_kind.py
  src/domain/notify_result.py
  src/domain/interactive_message.py
  src/infrastructure/notification_sla.py
  src/infrastructure/interactive_message_router.py
  src/composition/notification_setup.py
  src/composition/platform_kit.py
-->
# Delivery and notifications: getting things to the user

## What it is for

The system has to put things in front of the owner in two situations that look different but need the same machinery.

In the first, the owner has just written to the bot and an answer comes back. The answer is more than text: it may
carry a file, an image, a rendered widget, a link to a page the model wrote, or a list of numbered links. In the
second, nobody has written anything. A reminder fires, the morning email review is ready, a document finished in the
background, a research result arrived, a phone call ended with answers the caller never heard. The system itself starts a turn and
must find the owner, wherever they are, and say something.

What the chat carries. Only three things: the conversation, results the owner asked for (a document, a report, a
research answer, a reminder's firing) and calls to action (a question waiting for the owner, a command to confirm, a
problem the owner must fix). The bot does not post reports of what it just did, receipts, or "was this you?" notices.
So nothing is posted when a reminder is set, changed or deleted, a task is queued inside a reminder run, a call ends
and its note is written, a drive note or file is written, replaced or deleted, a deep-research report is copied to the
drive, a project's model is set, someone signs in, a passkey, connector, chat account or phone number is added, a
facts PIN is set or removed, or on a weekly schedule for the fact review. The same information lives elsewhere: in the
answer to the owner's own request, in the Cabinet's pages (reminders, tasks, devices, passkeys, connectors, links,
Memory, the call record, the item's card), in the session history where the next turn reads it, and in the log. If
the owner misses one message, that single notice is restored at its source; there is no quiet switch and no
per-notice setting.

This block is that single delivery routine. Agents describe what they want to hand over in a platform-neutral way.
The block turns that description into a Slack upload, a Telegram photo, a private link, or plain words. Agents and the
domain never learn which platform is on the other end.

What it is not. It does not decide what an agent returns; the output format of each agent does. It does not keep files
for the user; the file storage block mints the links. It does not write memory.

## How it fits

- The chat platforms (see [chat platforms](../chat_platforms/README.md)) own the last metre: the actual post, upload
  and formatting on each side. This block decides what goes and where, and hands it to them through narrow contracts
  for media, for chat replies and for interactive messages.
- The orchestrators and specialists (see [smart orchestrator](../smart_orchestrator/README.md) and
  [specialist agents](../specialist_agents/README.md)) produce the structured items that are delivered. Slow
  specialists deliver their results in the background through this same routine.
- Background work (reminders, reviews, calls) calls this block to start a turn without a chat message. See
  [self reminders](../self_reminders/README.md), [daily email review](../daily_email_review/README.md) and
  [voice companion](../voice_companion/README.md) for the callers.
- File storage (see [file storage](../file_storage/README.md)) holds the pages and files that the user reaches by link.
- Model-written web pages are untrusted; see [system voice](../system_voice/README.md) and
  [untrusted content sandbox](../untrusted_content_sandbox/README.md) for how that distrust is carried.

The boundary is drawn so that there is exactly one place that knows how a rich item becomes a delivered thing. A
reminder and a chat answer must behave the same for the same item, and the only way to guarantee that is to have one
routine rather than two that drift.

## How it works

**A rich item in an answer.** An answer can carry a structured item next to its text. The delivery routine looks at the
kind of item. Media kinds go through processing. Everything else goes straight to the channel, which knows how to show
it or falls back to the text the agent supplied. Processing depends on the kind:

- A file is converted if needed (spreadsheets and Word documents are built from the text the model wrote; if the
  conversion fails, the user gets a plain text file instead) and uploaded to the platform.
- A web page is stored privately and the user receives a link that carries its own access token. If anything needed
  for that is missing, the page is uploaded as a file instead. It is never posted by its storage name.
- A widget is a small page the model wrote. It is rendered to an image by a headless browser and uploaded as a picture.

**A notification with no chat turn.**

1. A caller names the kind of notification (reminder, review, document result, research result and so on).
2. The routine picks the destination: an explicit one if the caller has it, otherwise the channel the owner marked as
   primary, otherwise the channel where the owner was last active. A locked account has no destination at all, with one
   exception: the notice that tells the owner their account is locked.
3. A time budget is taken from the kind, with room for a tier override. Every kind must have a budget.
4. The alert is given to the agent as if it were the current message. The agent writes the answer in the owner's
   language, the text is sent, the exchange is saved into the channel's history, and any rich item in the answer goes
   through the rich-content path above.
5. The caller gets a report of how far things went: whether the user received a message and whether the turn ever
   started. Callers use this to decide their own retry. A reminder retries only if the turn never started, so that
   the owner is not told twice; a research notice retries whenever nothing was sent.

Some notifications skip the agent entirely and post fixed or given text, a file or a link. Text that the bot did not
write, such as a quoted outside message, can be posted literally so that nothing in it is obeyed or formatted.

**Interactive messages.** Sometimes the system asks the owner to pick one of a few options: a memory review question,
a profile question, the button that releases a held task to an outside worker, or the confirm button on a command the
owner would otherwise paste back with its code (saving proposed facts, saving a drafted skill, erasing drive notes): a
press does what the pasted command does, only the owner's press counts, and the command text stays in the message so it
can still be pasted. The question is described once,
without a platform. A thin router picks the adapter for the platform. Slack shows buttons; a press comes back as a
queued task, is applied, and the message is redrawn. Telegram shows a plain numbered list. A reply to the message that is
just the option's number works on every platform, so a platform without buttons loses nothing.

**Links in answers.** The model puts numbered anchors in the text and the matching list of links beside it. Each
platform turns anchors into its own link syntax at the right moment (Slack before formatting, Telegram after,
because Telegram's escaping would otherwise destroy them). If links exist but the text has no anchors for them, the
chat handler appends a short sources block, once, so that no link is silently lost. An answer with many links is sent
without previews, as a wall of preview cards would bury the answer; the decision is made once for the whole answer.

## Principles and what must never break

- **One routine.** A chat turn and a background notification deliver rich items through the same code. A copied routing
  drifts, and the user would see different behaviour for the same item depending on how it was triggered.
- **Agents never know the platform.** Platform differences live in the adapters. Adapters only call the platform or the
  browser; they never convert or render. Conversion and rendering stay in the delivery routine.
- **A stored page is never reachable by its storage name.** Only a link minted for it, with its own access token and
  an expiry, reaches it. The pages of the daily email review, the most sensitive ones, also need the Cabinet session.
- **Model-written HTML is untrusted.** The renderer runs it with scripts off and every network request blocked.
- **The destination is the owner's choice, then recent activity, and never a locked account.** The last-active channel
  is not updated by bound channels, so an agent bound to a side channel does not steal notifications. A project's
  channel is never a fallback destination, whoever owns it, because other people read it; a notification its own owner
  aims at it is kept in the project's session (see [project channels](../project_channels/README.md)).
- **The report of how far delivery went must be truthful.** "Sent" is marked before the first attempt, so a failed
  send still counts; a caller that wants to retry only when nothing happened must look at whether the turn started.
- **Some frames are unmarked on purpose.** The frame that introduces a background alert to the agent is bare, not
  keyed. See [system voice](../system_voice/README.md) for why this is deliberate and must not be repaired.
- **Known gaps are silent.** Some media kinds are defined but skipped by processing, and a widget with no renderer is
  skipped with only a log line. A table is shown by Slack and reduced to its fallback text on Telegram. A link list
  with no anchors is rescued in the chat handler only; the notification paths drop it.

## Decisions behind it

- [Rich content RFC](../../10_rfcs/RICH_CONTENT_RFC.md) and [Widget Playwright RFC](../../10_rfcs/WIDGET_PLAYWRIGHT_RFC.md):
  the original designs of items and of widget rendering.
- [Rich content, one delivery path](../../04_solution_strategy/decisions/rich_content_one_delivery_path.md): why there
  is only one routine.
- [Unanchored links become a sources block](../../04_solution_strategy/decisions/unanchored_links_sources_block.md).
- [Link previews threshold](../../04_solution_strategy/decisions/link_previews_threshold.md): why a threshold and not
  "first link only".
- [Notification delivery refactor RFC](../../10_rfcs/NOTIFICATION_DELIVERY_REFACTOR_RFC.md): the reasoning behind
  kinds and budgets (the RFC itself is obsolete).
- [System-turn fingerprint RFC](../../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md): the framing rule for background alerts.

## Where to start reading

- src/services/rich_content_service.py
- src/services/user_notification_service.py
- src/infrastructure/notification_sla.py
- src/infrastructure/interactive_message_router.py
- src/adapters/playwright_html_renderer.py
- src/composition/notification_setup.py
