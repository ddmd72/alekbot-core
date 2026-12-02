# Binding a channel to a project: checks before any write, conditional writes, refusals that write nothing

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-02
**Status:** Built (project channels, phase C2)
**Scope:** `src/services/project_command_service.py` (`ProjectCommandService`), `src/ports/chat_channel_info_port.py`
and `src/adapters/slack/channel_info_adapter.py`, `src/ports/notification_state_port.py` (`primary_users_of`),
`src/adapters/firestore_channel_binding_adapter.py` (`bind_if_absent`, `unbind_if`),
`src/services/user_notification_service.py` (`resolve_channel`). RFC: `docs/10_rfcs/PROJECT_CHANNELS_RFC.md` §5.6 and
its "Delta as built".

## Context

A project channel is a room other people may sit in, and everything the assistant writes there is read by every
member. The assistant also delivers things that are the owner's alone (reminders, daily email reviews, memory review
questions, alerts) to a channel the system picks: the owner's primary chat, else the last active one. A workroom must
never become that channel, for its owner or for anyone else. And `$project` writes into two stores with no shared
transaction (the channel binding and the project record), while `$agent` writes bindings too: two commands racing on
one channel must not leave routing wrong.

## Decision

Every BIND (create, bind an existing project, move one, already bound; typed or as a mention) runs these checks before
anything is written, and a refusal writes nothing:
1. **Visibility — built but OFF by default.** Owner decision 2026-12-02: the channel-visibility check is out of
   project scope; a general channel-visibility feature for the bot in every channel will be designed separately. The
   code stays: with `PROJECT_CHANNEL_VISIBILITY_CHECK=1` the composition wires `ChatChannelInfoPort`
   (`conversations.info`) into `ProjectCommandService`, which then refuses a group conversation, a channel shared
   outside the workspace and a public channel (a failed lookup refuses, fail closed) and the reply states the member
   count. Without the knob the port is `None`: no lookup, no refusal, no member count, and the reply claims nothing
   about who reads the channel. What stays always on: a DM or group DM by the event's channel type, and rules 2-5.
2. **`$primary` required.** The owner must have chosen a primary chat, so reminders and alerts have a home outside the
   workroom; without it the bind is refused with how to set one.
3. **Not the owner's primary.** The reverse of `$primary`'s refusal of a bound channel.
4. **Nobody else's primary.** `NotificationStatePort.primary_users_of` is the one cross-tenant read: it returns which
   users chose this channel as their primary, and any user other than the owner refuses the bind. The reply never names
   them.
5. **Free channel.** No agent binding and no other project, read fresh, never from the five-minute cache.

A channel already bound that fails the checks stays bound, and the reply says so.

Writes, in order, each conditional:
- a move first unbinds the old channel with `unbind_if` (only while it still holds this owner's project), so a crash
  between the two leaves the project with no channel, never two;
- the new binding is written with `bind_if_absent` in a transaction: a binding that appeared after the check wins.
  Whenever `bind_if_absent` loses, the record's channel is cleared (`set_bound_channel(..., None)`), the reply names
  what the channel holds now, and when the command created the project or unbound the old channel it adds that the
  project is left with no channel. A lost `unbind_if` writes nothing: in a move it means the old channel no longer
  holds the project and the bind goes on; `$project off` answers that the channel is not bound;
- the binding is written before the record (`set_bound_channel`); the binding is the source of truth for routing, and
  a record pointing at a channel with no binding reads as "no channel" until the next `$project` repairs it.
`$agent`'s writes are conditional too (`bind_if_absent` replacing only an agent binding, `unbind_if` on an agent
binding), and `$agent` refuses a project channel. `$project off` never runs the checks: leaving is never refused.

Safety net: `UserNotificationService.resolve_channel`'s last-active fallback skips any project's workroom (any owner's),
reachable only when a stored primary is gone, and it fails closed: a failed read of the primary or of the last active
channel's binding posts nothing. Only a project's own reminder fires into its workroom (RFC §5.8 delta C3), and only
while the channel's binding still names that project. With the visibility check on, the bind reply tells the owner how many others are in the channel and
that the assistant answers only the owner; `$project list` answers only in the owner's primary chat, since it names
every project and its channel.

## Alternatives rejected

- **Allow public channels and warn.** Everything the assistant writes from the owner's files would be readable by the
  whole workspace; a warning does not undo a post.
- **Fall back to the workroom when there is no primary.** The exact leak the `$primary` requirement prevents.
- **Check another user's primary only for the owner.** A member who uses the channel as their primary would get their
  own reminders in a room the owner and others read; the cross-tenant read is the price of refusing that.
- **One transaction over binding and record.** Two stores with no shared transaction; ordering plus conditional writes
  gives a state that every reader treats correctly.
- **Unconditional binding writes.** A concurrent `$agent` and `$project` could overwrite each other's binding.

## Triggers to revisit

- Project channels on another platform: the visibility checks read Slack only and would need that platform's own.
- A cache in front of `primary_users_of` or the binding read on the bind path.
- A need to bind a channel shared with another workspace (a client project): it needs its own design, not a flag.
