<!-- human-doc
about:
  src/ports/task_search_index.py
  src/services/task_indexing_service.py
-->
# The source of truth stays at the provider

The owner's tasks live in Microsoft To Do, his files on his drives, his mail in Gmail. The exocortex has to search all of
them by meaning, which those services do not offer in the way it needs. This page explains why the system answers that
need with an index beside each service and never with a copy of it.

## The idea: keep a thin, rebuildable index

For every outside service the owner works in directly, the rule is the same:

- **The service is the source of truth.** The full content of a task, a file or a mail is read from the provider when
  it is needed, and every change is written to the provider first.
- **We keep only an index.** It holds what search needs: meaning-vectors, a few fields to show a result, pointers back
  to the provider, and the keys for exact matching. It is a derived thing.
- **The index can always be thrown away and rebuilt** from the provider. Nothing the owner cares about lives only in
  it.

How thin the index is depends on what search needs. For tasks it is the thinnest: two vectors, a title and a few display
fields per task, never its body, dates or checklist. For mail it is a card, a short description a model wrote of each
message, while the body itself is never stored and is fetched live when the owner wants it. For the drive it is the
richest, because answering from inside documents needs it: a description of each file, its text cut into passages, and
the keys search matches on. Even there, opening a file reads it from the drive, and the index is a mirror that can be
rebuilt.

## Why not a mirror

A full copy looks convenient and is a trap.

- **Two copies must agree, and they will not.** The owner edits his tasks in the To Do app and his files in the drive's
  own apps. A mirror is always behind, and every missed change notification leaves a stale record with no way to
  correct it but a full re-copy.
- **Sync logic buys nothing** when the provider is the authority. Conflicts, freshness and merge rules are all cost
  with no benefit.
- **Storage and reads grow with every field copied**, and every copied field is one more piece of the owner's data
  held in one more place.

An index, by contrast, may be a little behind without doing harm. The content shown is never stale, because it is read
from the provider; only what search can find may lag until the next notification or re-read.

## Degrading safely

Because the index is not the truth, the two can fail independently. When a provider is down, search over its index
can still answer with titles and references, and only opening the content fails, with a message the agent can pass on. When the index is
missing or broken, search fails loudly instead of answering "nothing found", because a silent empty answer would be
mistaken for the truth.

## Kept on purpose

A few records are not rebuildable cheaply, and they are kept deliberately, apart from the disposable index: the paid
transcripts of recordings, the notes the owner keeps on his files, and the usage budgets. A rebuild of the drive index
keeps them. Detaching a drive removes its index and its grant, and keeps the paid transcripts.

## How the index stays fresh

Each provider is followed in the way it allows. To Do sends change notifications, and three layers keep those
subscriptions alive. The drive is walked by a regular tick in a separate indexing service. Mail is read page by page in
background tasks, and the saved position moves only when an indexing job completes. For tasks, a change the bot makes
goes to the provider first and to the index after, so the index never claims something the provider does not hold.

## What must never break

- **The provider holds the content.** A full read or a write always goes to the provider.
- **The index is derived.** It can be deleted and rebuilt without losing anything the owner cares about.
- **Content shown is read live**, so the index may lag but never lies about what a task, a file or a mail says.
- **A missing index is an outage, not an empty result.**
- **What is kept on purpose is kept apart** and survives a rebuild.

## Decisions behind it

- [The external service is the source of truth; we hold a thin search index](../04_solution_strategy/decisions/local_first_thin_search_index.md):
  the pattern, written for To Do and meant for every later integration.
- [The tasks local-first RFC](../10_rfcs/TASKS_LOCAL_FIRST_RFC.md).
- [The user drive indexing RFC](../10_rfcs/USER_DRIVE_INDEXING_RFC.md) and
  [multi-drive: wipe and rebuild, do not migrate](../04_solution_strategy/decisions/multi_drive_wipe_not_migrate.md):
  the index rebuilt from the drive, the records kept on purpose surviving.
- [The email index RFC](../10_rfcs/EMAIL_INDEX_V2_RFC.md).

## Where to start reading

- `src/ports/task_search_index.py` and `src/services/task_indexing_service.py`: the pattern in its thinnest form.
- `docs/05_building_blocks/personal_tasks/README.md`: tasks.
- `docs/05_building_blocks/user_drive/README.md`: the drive and its rebuildable index.
- `docs/05_building_blocks/email/README.md`: mail cards.
