<!-- human-doc
about:
  src/agents/tasks_agent.py
  src/domain/task.py
  src/ports/task_config_port.py
  src/ports/task_lifecycle_port.py
  src/ports/task_search_index.py
  src/ports/tasks_provider_port.py
  src/adapters/microsoft/todo_adapter.py
  src/adapters/google_tasks_adapter.py
  src/adapters/firestore_task_config_repository.py
  src/adapters/firestore_task_search_index.py
  src/services/task_indexing_service.py
  src/services/task_setup_service.py
  src/web/microsoft_tasks_webhook.py
  scripts/infrastructure/create_task_search_vector_indexes.sh
  scripts/debug_task_index.py
-->
# Personal tasks

## What it is for

This block lets the owner manage a personal task list in chat: add a task, see what is due, change or complete one,
find one by meaning on a long list. A specialist agent turns a plain-language request into calls against the owner's
**Microsoft To Do** account.

The central idea is that the task list stays **local-first**: To Do is the only source of truth for a task. We keep a thin
search index beside it and the owner's connection settings, but never a copy of the content. A task's full content is read
from Microsoft on demand, so the two systems cannot disagree about what a task says.

What it is not:
- It does not write memory.
- It does not mirror tasks.
- It works on one list only: the primary list that the bot creates for itself in the owner's account.
- It is not the bot's own reminders. A reminder is an instruction the bot gives itself; see
  [self-reminders](../self_reminders/README.md).
- Google Tasks is frozen. Its adapter still exists, but it is not wired, and connecting a Google account runs no task setup.

## How it fits

- The owner connects a Microsoft account through [connected accounts](../connected_accounts/README.md). The grant is
  kept in the shared credential store, and a lost grant produces one reconnect notice.
- The agent is one of the specialists in [specialist agents](../specialist_agents/README.md); the orchestrator delegates
  task requests to it in natural language.
- The agent runs on Claude Haiku 5.5, a small and fast model, with its reasoning set to "low": task requests are short
  and mostly mechanical, so speed matters more than deep thought. If Claude fails, the agent falls back to Gemini Flash.
- The search index is built from [embeddings](../model_providers/README.md) and searched by meaning; see
  [search by meaning and agreement](../../08_concepts/multi_vector_rrf_search.md) and
  [the local-first thin index](../../08_concepts/local_first_index.md).
- Microsoft tells us about changes through a webhook, and a daily scheduled job, with the notifications themselves,
  keeps that subscription alive. See
  [background work](../background_work/README.md).
- The owner sees and manages the connection in the [Cabinet](../user_cabinet/README.md).

## How it works

1. **Connect.** After consent, a background task finds or creates the primary list, remembers it, and registers for
   change notifications. Because a consent is a new grant, setup always starts fresh: it drops stored subscriptions,
   registers a new one, and re-reads the whole list so changes made while the grant was gone are picked up.
2. **A request.** The agent runs a short tool loop. It can list tasks, search them, create, update and delete.
3. **Listing.** Microsoft is read in full, then filtered, ordered and paged in the agent. Dated tasks come first, soonest
   first, then undated ones. The result says whether the model has seen every task.
4. **Searching.** Used only for lists longer than one page. The query is embedded and matched by meaning against two
   views of each task, its content and its context. The hits are loaded fresh from Microsoft.
5. **Changing.** A change goes to Microsoft first, then the index is updated. A new due date gets an automatic reminder the
   evening before in the owner's zone. A time without a zone is the owner's wall time.
6. **Staying fresh.** Microsoft sends a notification when a task changes, and the handler updates the index. Subscriptions
   are short-lived, so three layers keep them alive: every notification can renew one near expiry, a re-read re-registers a
   missing one, and a daily job renews the rest.
7. **Disconnect.** The subscriptions, stored credentials and every index entry of that owner are removed, and the
   config is reset.

## Principles and what must never break

- **To Do is the truth.** The index may be stale; the content never is, because the content is read on demand.
- **The model never sees a provider identifier.** Provider identifiers are very long, so the model works with a short
  reference taken from an earlier list or search result. An unknown reference is refused.
- **A run that already has tool results never ends as a timeout.** The orchestrator could repeat a write it never saw
  succeed. So the answer is composed from the tool results instead.
- **A run is never retried as a whole.** A retry after a write would repeat the write, so a failed run stays failed and
  the orchestrator decides what to do.
- **A shortened list keeps its counts.** When the tool results are too long for the answer, whole tasks are left out
  from the end, and the answer still says how many tasks the list has and how many were left out, so "not in the list"
  is never read from a cut.
- **The webhook never blocks Microsoft.** Errors are logged and the reply stays an acknowledgement. A failed index update
  is repaired by the next notification or re-read.
- **A notification is trusted only through its subscription.** One shared secret proves the sender is Microsoft; it does
  not say whose notification it is. Ownership comes only from checking that the subscription belongs to that owner.
- **Configuration writes are read-modify-write.** A careless save would erase the primary list. Only a few narrow updates
  are safe against a concurrent writer.
- **Checklists are diffed, never replaced.** A full replace destroys each item's checked time.
- **Some recurrences are left out on purpose.** Microsoft turns the relative monthly and yearly patterns into daily ones
  for personal accounts, so exposing them would silently misbehave.
- **Attachments are not read.**
- **A missing search index fails at query time, not at deploy.**

## Decisions behind it

- [Tasks local-first RFC](../../10_rfcs/TASKS_LOCAL_FIRST_RFC.md) and [tasks agent RFC](../../10_rfcs/TASKS_AGENT_RFC.md).
- [Local-first thin search index](../../04_solution_strategy/decisions/local_first_thin_search_index.md).
- [Reconnect notice](../../04_solution_strategy/decisions/reconnect_notice_r1.md): the one notice of a lost grant.

## Where to start reading

1. `src/agents/tasks_agent.py`: the tool loop and its time budget.
2. `src/services/task_setup_service.py`: setup, subscriptions and disconnect.
3. `src/services/task_indexing_service.py`: embedding, indexing, search and short references.
4. `src/web/microsoft_tasks_webhook.py`: change notifications.
5. `src/adapters/microsoft/todo_adapter.py`: the calls to Microsoft and the subscriptions.
6. `src/adapters/firestore_task_search_index.py`: the vector search.
