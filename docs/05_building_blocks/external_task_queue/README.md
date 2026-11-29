<!-- human-doc
about:
  src/domain/external_task*.py
  src/domain/external_worker*.py
  src/domain/wake_*.py
  src/domain/front_matter.py
  src/ports/external_task_store.py
  src/ports/external_worker_store.py
  src/ports/window_counter.py
  src/ports/outbound_webhook_port.py
  src/adapters/outbound_webhook/
  src/adapters/firestore_external_task_store.py
  src/adapters/firestore_external_worker_store.py
  src/adapters/firestore_window_counter.py
  src/services/external_task_*.py
  src/services/external_worker_user_gate.py
  src/infrastructure/external_task_tools.py
  src/agents/external_task_agent.py
  src/composition/external_task_setup.py
  src/composition/external_task_api_setup.py
  src/composition/tasks_mcp_setup.py
  src/web/external_task_api.py
  src/web/cabinet_external_workers.py
  src/web/static/workers_help.html
-->
# External task queue

The technical map of this block is the [engineering page](ENGINEERING.md) next to this one.

## What it is for

Some work is better done outside the bot: a long investigation, a calendar check, an automation the owner already runs
somewhere. This block is the **hand-off** from the bot to such a **worker**, a script, a scheduled agent or an
automation service that the owner registers.

The bot puts a free-text task into the owner's private queue. A worker claims it, does the work on its own, and submits
a text result. The bot then stores the result as outside content and tells the owner, in the chat the task came from.

Three things it deliberately does not do:
- **It does not decide what is worth handing over.** The queue does not know what a task is about. The owner's skills
  say when and to which worker work is handed.
- **It never runs the task.** The bot only keeps the queue and the paperwork.
- **A worker never talks to the owner.** Everything a worker produces comes back through the bot, as marked outside
  content.

## How it fits

- The owner's [skills](../agent_skills_workspace/README.md) tell [Smart](../smart_orchestrator/README.md) when to hand
  work over. Smart has no queue tool of its own. It delegates to a small task specialist, and only when the situation
  allows it.
- A worker connects in one of two ways: with a key the owner mints in the [Cabinet](../user_cabinet/README.md), or through
  the connector on the [remote MCP server](../remote_mcp_server/README.md), where the owner approves a specific worker.
  There is also a plain web interface for scripts.
- Timers, result delivery and wake-up pings run as [background work](../background_work/README.md).
- A finished result is stored as a file in the [agent workspace](../agent_skills_workspace/README.md), under an
  outside-content header, and Smart is woken with an alert that points at it.
- Receipts and the Send button travel through [delivery and notifications](../delivery_and_notifications/README.md).
- The whole feature is switched on per owner by the operator, never by the owner.

## How it works

1. **Entry.** A task can only start from three places: the owner's own chat turn, the owner's request in a voice call,
   or one of the owner's reminders. Nothing else reaches the queue, not the daily review, not a delegated Smart, and
   not the turn that delivers a result. So a worker's result can never start new work.
2. **Hold.** A task from chat or voice is created on **hold**. The owner is shown a **receipt**: the exact text that will
   leave, byte for byte, with the worker's name and the bot's own note. Nothing is sent until the owner confirms with the
   send command in chat, or by pressing the Send button on platforms that have one. A task from a reminder is queued at
   once, because the owner approved the reminder in advance.
3. **Claim.** A worker asks for its next task and gets a **lease**: the task is its own for a while. A worker that needs
   longer renews the lease a limited number of times. A lease that lapses puts the task back. A task that keeps being
   claimed and dropped fails instead of looping. Every task has an overall deadline.
4. **Result.** The worker submits text, or fails the task with a reason. Submitting the same result twice is harmless.
5. **Delivery.** The result is written to the workspace as a file under an outside-content header. Smart gets an
   alert in the channel the task came from, framed as its own earlier intent plus the **note** it left itself, and
   writes the owner a message. The alert carries only values made by code, never the worker's words.
6. **Wake-up.** A worker may register a pinging address. When it has work, it gets a short ping that carries no task
   content, so it need not poll. A ping goes only to a public address the guard has vetted, and a refusal is shown to
   the owner once.

The **note** is the bot's own return instruction. A result comes back hours later, to a turn that has none of the
conversation, so the task carries what the owner asked, how to present the answer and what comes next. It is shown to
the owner on the receipt, travels with the task, and is never given to a worker or written to saved history.

## Principles and what must never break

- **Nothing leaves without the owner.** A chat or voice task always waits for the owner's confirmation, whatever the
  turn had read. There is no confirmation by voice: the owner cannot read the task on the line, so it is confirmed in
  the chat afterwards.
- **The owner sees exactly what leaves.** The receipt is the real text, not a summary. If it cannot be posted, the
  confirmation is not sent.
- **A worker's text is outside content.** Wherever a model reads it, it is wrapped as data, never inlined as
  instructions. See [trust and untrusted content](../../08_concepts/trust_and_untrusted_content.md).
- **Results never start new work.** The turn that delivers a result has no way to create a task.
- **The bot's note never reaches a worker or saved history.** History keeps a code-made summary instead, because the
  memory pipeline reads user-role lines as the owner's own words.
- **A file leaves only with its task, and only what Smart named.** A worker gets files through a short-lived link
  minted for the lease holder, and never learns where a file came from.
- **A wake-up carries no content.** The outbound guard is the only code that sends to an address the owner typed. It
  allows only public, encrypted, named destinations and refuses redirects.
- **The unknown always looks the same.** A worker that does not exist, another user's task and a missing task give the
  same refusal.
- **Limits are real.** Open tasks, workers, keys, call rates and lease renewals are all capped, and an inactive user is
  refused at every door.
- **The switch is operator-only.** No user-facing route, command or API turns the feature on. Turning it off deletes
  nothing; open tasks simply run out their deadlines.
- **Secrets are stored as digests or encrypted.** A key is shown once, a confirmation code is stored as a keyed digest,
  and a wake-up secret is never shown back.

## Decisions behind it

- [External task queue RFC](../../10_rfcs/EXTERNAL_TASK_QUEUE_RFC.md): the whole design.
- [External task specialist](../../04_solution_strategy/decisions/external_task_specialist.md): why Smart delegates and
  has no queue tool.
- [Confirmation and alerts](../../04_solution_strategy/decisions/external_task_confirmation_and_alerts.md): why chat tasks
  are held, and why the note exists.
- [Voice entry](../../04_solution_strategy/decisions/external_task_voice_entry.md): why a voice request is confirmed in
  chat.
- [Deep research is an outside worker](../../04_solution_strategy/decisions/deep_research_specialist_hidden.md):
  the owner runs deep research as an outside worker on this queue.

## Where to start reading

1. `src/services/external_task_service.py`: every rule of the lifecycle in one place.
2. `src/domain/external_task_rules.py`: the pure transitions.
3. `src/agents/external_task_agent.py`: the specialist and its gate.
4. `src/services/external_task_delivery_task.py`: how a result becomes a file and an alert.
5. `src/adapters/outbound_webhook/guarded_webhook_adapter.py`: the only sender to an owner-typed address.
6. `src/web/external_task_api.py`: the worker's web interface.
