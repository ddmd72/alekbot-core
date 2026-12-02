<!-- human-doc
about:
  src/handlers/conversation_handler.py
  src/handlers/command_services.py
  src/domain/session.py
  src/domain/messaging.py
  src/domain/consolidation_window.py
  src/adapters/firestore_session_store.py
  src/adapters/firestore_dedup_store.py
  src/services/history_summary_service.py
  src/services/overflow_routing_service.py
  src/services/consolidation_window_resolver.py
  src/services/companion_window_resolver.py
  src/ports/session_store.py
  src/ports/dedup_store.py
  src/ports/conversation_handler_port.py
-->
# Conversation sessions

## What it is for

A session is the short-term memory of one chat channel: the most recent messages, in the order they arrived. It is what
lets the bot answer "and what about the second one?" without the user repeating themselves. It is deliberately small.
Anything worth keeping for longer is not kept here; it is handed on to memory and the session forgets it.

This block also owns the front door of a chat turn: the conversation handler that receives a platform-neutral message,
prepares it, runs it through the orchestrator and delivers the answer. It owns the owner's commands that start with a
dollar sign, which the system answers itself and which never reach a model. And it owns the guard against processing the
same platform event twice.

It does not decide what is worth remembering (that is [memory](../memory/README.md) and
[consolidation](../consolidation/README.md)), and it does not choose who answers (that is the
[Smart orchestrator](../smart_orchestrator/README.md)).

## How it fits

The Slack and Telegram adapters (see [chat platforms](../chat_platforms/README.md)) turn each platform event into one
neutral message and hand it to the conversation handler, after the sender has been checked against the access list (see
[identity and access](../identity_and_access/README.md)). The handler calls the orchestrator, delivers what comes back,
and writes the turn to the session store.

On the other side, the session store is the only producer of work for the memory pipeline. When a window overflows, the
oldest messages leave the session as a batch and are queued for consolidation, or, for a companion channel, for that
companion's own extraction (see [companion agents](../companion_agents/README.md)). Queued work is then run by
[background work](../background_work/README.md).

The boundary sits here because the session is the one place that sees every message in arrival order. The memory
pipeline must never have to know about platforms, threads or retries.

## How it works

1. **One history per channel.** The session key combines the user and the channel. Two channels of the same user, even
   on the same platform, have separate histories. Platforms cannot collide, because their channel ids never overlap. A
   thread inside a channel is not modelled: a thread reply is simply the next message in the feed.
2. **A turn is saved as a pair.** The user's words are kept as written. The bot's answer is kept twice: in full, and as
   a short summary written for the purpose. Recent turns are shown to the model in full and older ones as summaries, so
   the window stays cheap and still useful. If the summary cannot be made, the full text is kept instead.
3. **Everything the bot says in a channel counts.** Reminders, the morning mail review, call summaries and saved memory
   notes are messages in the same session, because the user will refer to them in their next sentence.
4. **The window slides.** When a session grows past its threshold, the oldest messages form a batch. The batch is queued
   first and removed from the session only after the queue accepted it. If queueing fails, the messages stay and are
   offered again at the next message. A batch keeps the boundaries it was formed with even if the window settings change
   meanwhile, so the same messages are never queued twice under different shapes. The window size is a setting of the
   whole system (see [configuration hierarchy](../configuration_hierarchy/README.md)); a companion channel has its own.
5. **A safety valve exists.** If hand-offs fail every time, the session would grow without limit. Past a ceiling the
   oldest messages are cut without a hand-off and the cut is logged loudly. This is the only path on which messages are
   lost to memory. It exists so one broken queue cannot make a chat unusable.
6. **No clock.** A channel that never fills its window is never consolidated by time. A session idle for a very long
   time is dropped on its next load. The owner has a command to force consolidation by hand.
7. **Channels bound to an agent** behave differently on purpose. A channel bound to a companion keeps its own session
   and its own window and routes overflow to that companion. A channel bound to some other specialist skips the
   orchestrator, writes no session and reads its context from the platform's own channel history.
   A channel bound to a project is the exception to one history per channel: its history is the project's session,
   which belongs to the project and follows it to a new channel. It has no window and is never cut while the owner
   works, nothing in it goes to consolidation, other members' messages are kept as context and not answered, and asking
   for a new topic folds the session into the project's files instead (see
   [project channels](../project_channels/README.md)). Binding a channel to a project hands the channel's
   ordinary history to memory, as an overflow would.
8. **Commands.** A message that starts with a dollar sign is answered by the handler directly: manual consolidation,
   saving a memory, device sign-out, sending a task, location marks, choosing an agent, and a few more. A command made
   only of digits is treated first as a facts PIN attempt and is never logged or echoed. A command whose
   service is not wired answers that it is unavailable.
9. **Duplicates.** Platforms deliver events at least once. The platform's event or update id names the queued work, so a
   retry meets an existing name and produces no second turn. A small store of recently seen ids covers the inline path
   that has no queue.

## Principles and what must never break

- **A failed history save never becomes an error for the user.** The answer is already delivered. The save is retried
  and, if it still fails, logged. Losing a line of history is better than telling the user that a delivered answer
  failed.
- **A message leaves the session only after it is safely queued.** Otherwise a crash between the two steps would erase
  it from memory for good.
- **The session never writes memory.** It only hands messages over. Facts are made by the consolidator from the user's
  own words, and the bot's own text must never be taken for the owner's.
- **Slow turns do not block the channel.** A long turn posts a status note, frees the session and answers later, so the
  user can keep talking (see [long-running turns](../long_running_turns/README.md)).
- **Commands never reach a model or the history.** What the owner types as a command, especially a code, must not end up
  in a prompt, in consolidation or in a log.
- **Each channel is isolated.** Context from one platform never leaks into another by accident.

## Decisions behind it

- [Bound thread agents](../../10_rfcs/BOUND_THREAD_AGENTS_RFC.md): why a session is per channel and how bound channels
  behave.
- [Conversation threads are not modelled](../../04_solution_strategy/decisions/conversation_threads_not_modelled.md): a
  thread stays a flat feed until a real need appears.
- [Companion history depth is per channel](../../04_solution_strategy/decisions/companion_history_recent_full_turns_per_channel.md):
  how much recent history a companion sees depends on the channel, not on the user.
- [Platform session isolation](../../10_rfcs/PLATFORM_SESSION_ISOLATION_RFC.md): the problem of shared context between
  platforms, solved by the per-channel key.
- [Worker task dedup](../../04_solution_strategy/decisions/worker_task_dedup.md): how repeated deliveries are made
  harmless.

## Where to start reading

- `src/handlers/conversation_handler.py`: the turn from intake to saved history, and the commands.
- `src/adapters/firestore_session_store.py`: the window, the hand-off and the safety valve.
- `src/services/overflow_routing_service.py`: where an overflow batch goes.
- `src/services/history_summary_service.py`: the short form of a reply.
- `src/handlers/command_services.py`: the services behind the commands.
- `src/adapters/firestore_dedup_store.py`: seen-event marks.
