<!-- human-doc
about:
  src/domain/long_turn.py
  src/domain/turn_clock.py
  src/ports/long_turn_registry.py
  src/adapters/firestore_long_turn_registry.py
  src/services/long_turn_service.py
  src/infrastructure/long_turn_tools.py
  src/infrastructure/delegation_engine.py
  src/handlers/conversation_handler.py
-->
# Long-running turns

## What it is for

Most chat turns end in seconds. Some need minutes: a long chain of tool calls, a slow reasoning step, a search across
many sources. If such a turn were cut by an ordinary short timeout, the owner would get an error for work that was
nearly done. This block lets the turn finish, tells the owner honestly that the answer will come later, and delivers it
as a **late answer** in the main feed.

The owner is never left guessing. After a fixed moment the chat shows a notice that the work is still going. From then
on the owner may keep writing, ask what is running, or cancel the job.

What it is not for:
- Channels bound to a companion agent and background turns. They keep their ordinary timeouts.
- The voice companion's hand-offs to Alek and background notifications. The owner decided not to put those on a clock.
- Detecting a hung model call. A provider call that hangs can use up the whole budget before the failure is reported.
  That cost is accepted until a real hang is seen.

## How it fits

- The turn belongs to [Smart](../smart_orchestrator/README.md), the main chat agent. Only Smart starts the clock and
  only Smart is told how to wrap up. Nested delegation loops inside a specialist get no clock of their own.
- The chat entry point and the [chat platforms](../chat_platforms/README.md) carry the plumbing: the platform hands the
  event to a background worker, the handler watches the clock, and the platform's response channel knows how to post a
  late answer in that platform's own style.
- The [conversation session](../conversation_sessions/README.md) holds the history. This block writes into it in
  matched pairs so that history never ends on an unanswered question.
- A small registry of running turns lets the owner and Smart see what is in flight. It is an aid, not a gate: if the
  registry cannot be read, the turn simply proceeds.
- How the model should behave around these notes (a running job owns its own question, what the wrap-up note means) is
  prompt text, stored as data and uploaded separately from code. See [prompts](../prompts/README.md).

## How it works

1. **One deadline.** When an owner's chat turn starts, a single absolute deadline is fixed. Every layer reads the same
   clock: the delegation loop, the base agent, Smart, and the drive specialist. Model adapters never read it; they are
   handed the time that remains as a plain timeout for each call.
2. **The notice.** A timer, never a model's judgment, fires at a fixed moment. If the agent is still working, the timer
   replaces the status line with the long-turn notice, stores the owner's message and the notice in the session, and
   records the turn in the registry. From then on the turn is marked as long.
3. **Heartbeat and cancel.** While the turn runs, it reports that it is alive and what step it is on. The same beat
   notices a cancel request and stops the work. Smart can list the owner's other running jobs and cancel one on request.
4. **Chat in the meantime.** Before each model call after the notice, the run is shown what the owner said in the
   meanwhile. It shapes its answer from that, but it takes on no new request from it.
5. **Wrap-up.** When the budget runs low, the run is told to finish. It makes one last call that is not allowed to start
   more tool work. If that call yields an answer, the answer is delivered; if not, the turn fails honestly.
6. **The late answer.** The run that did the work posts its own result, because only it knows what was said in the
   chat while it was away. There is no separate "result turn". History is written before delivery, so a failed post never
   loses the answer. Every outcome, whether success, failure, cancel or a lost instance, writes a closing pair.
7. **Retry and dead instances.** A redelivered event is checked against the registry. A running turn is left alone, a
   finished one is ignored, and one whose instance has died is closed with a short "lost" line.

On Telegram the webhook cannot hold a long turn, so the update is handed to a background worker first, and that worker
always reports success to the queue, even on an error, so a turn that already ran is never retried.

## Principles and what must never break

- **A started turn is never run again.** A rerun would repeat every tool call, including writes and paid work. So the
  whole turn is not retried, and after the notice there is no switching of provider and no fallback to the fast agent.
  The decision is the same one background turns follow.
- **The trigger is a timer.** Whether to warn the owner is not a question for a model; a model could hesitate or
  forget.
- **The notice and the end of the turn must not race.** Whichever takes the turn's lock first decides whether the
  answer goes the normal way or as a late answer.
- **History never ends on an open question.** Every non-answer outcome still writes a closing line, so the next turn is
  not confused by a dangling request.
- **Code-written notes are data, not a voice.** The meanwhile note and the wrap-up note are marked as system notes, and
  the owner's chat text inside them is neutralised so it cannot forge one. See [system voice](../system_voice/README.md).
- **A cancelled job is not a cancelled handler.** Cancelling the work must not take down the request that carries it.
- **If the feature is not wired, it is silently off.** The turn then behaves as an ordinary one. That is a deliberate
  fail-open, but it means a missing dependency is invisible.
- **The late answer is a fresh post.** On Slack it is never edited after posting; on Telegram it is posted and then
  edited, because the platforms differ.

## Decisions behind it

- [Long-running turns RFC](../../10_rfcs/LONG_RUNNING_TURNS_RFC.md): the design and the reasoning behind the notice, the
  record and the late answer.
- [Long-running turns decision](../../04_solution_strategy/decisions/long_running_turns.md): what was changed from the
  RFC and the accepted regression.
- [A started background turn is final](../../04_solution_strategy/decisions/background_turn_started_is_final.md): the
  rule this block shares with reminders and other background work.
- [System turn fingerprint RFC](../../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md): how system notes are marked so chat text
  cannot forge them.
- The story of one long turn from start to late answer is told in [runtime flows](../../06_runtime/README.md).

## Where to start reading

1. `src/domain/turn_clock.py`: the deadline, the reserve, and the shape of the notes.
2. `src/handlers/conversation_handler.py`: where the turn runs as a child task and where every outcome is finished.
3. `src/infrastructure/delegation_engine.py`: the meanwhile note, the wrap-up and the budget bound.
4. `src/services/long_turn_service.py`: what the notice writes and how a redelivered event is judged.
5. `src/infrastructure/long_turn_tools.py`: Smart's running-jobs view and cancel tool.
