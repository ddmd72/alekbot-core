<!-- human-doc
about:
  src/web/user_cabinet_app.py
  src/web/cabinet_admin.py
  src/web/cabinet_owner.py
  src/web/cabinet_auth.py
  src/web/cabinet_memory_inbox.py
  src/web/facts_pin_app.py
  src/web/device_auth_app.py
  src/web/static/cabinet*
  src/web/static/join.html
  src/web/static/workers_help.html
  src/services/cabinet_fact_service.py
  src/services/fact_answer_service.py
  src/services/language_preference_service.py
-->
# User Cabinet

## What it is for

The Cabinet is the owner's web page for the things a chat is a poor place for: seeing and pruning what the bot
remembers, answering its memory-review questions, connecting and disconnecting outside accounts and drives, setting
personal preferences, managing reminders, devices and team invitations. For the system owner it also holds the
administration area.

It is one page with a few sections: a home with a status line per area, memory, drives, reminders and settings. It is
built from plain static files with no build step, behind a set of JSON routes that other pages, like the voice call page,
reuse only for their session check.

What it deliberately is not:
- **Not a second way to write memory.** A correction of a fact is written as a message in chat, so it goes through
  consolidation, which owns re-embedding and the history of a fact. The Cabinet can only close a fact, never rewrite it.
- **Not where sign-in is defined.** It only consumes the session that [account security](../account_security/README.md)
  creates.
- **Not the owner of the data it shows.** Each route reads or writes data that another block owns, through that block's
  service.

## How it fits

The Cabinet is the human face of many blocks, and its value is that the boundaries stay where they were. Memory facts and
review answers belong to [memory](../memory/README.md). The connect buttons come from
[connected accounts](../connected_accounts/README.md), mail from [email](../email/README.md), drives from
[drive connections](../drive_connections/README.md), the people and invitations from
[identity and access](../identity_and_access/README.md), the language choice from
[localization](../localization_system/README.md), reminders from [self reminders](../self_reminders/README.md), and the
administration area from the [configuration hierarchy](../configuration_hierarchy/README.md).

Some things can be changed only here, never by the bot in chat. The drive's scope, its indexing switch and its
disconnection are the clear example: they decide what the system may read, so a model talking to the owner is not allowed
to change them.

## How it works

1. **The page and the session.** The page shell and its assets need no session. Every data route does, and the session
   is checked by the one reader of the session, so a revoked session stops working everywhere. The user and the account
   come only from the verified session, never from the request.
2. **Home.** Each tile shows one status line, read from routes the page already uses. A failed read leaves a neutral
   line, never a broken page. Home never reads a fact.
3. **Memory.** The owner browses facts, newest first, filtered by state (current, stale, closed) and by life area, or
   searches them by meaning. A search is billed to the account like any other model call. Closed facts are
   read-only.
4. **Deleting a fact.** The owner closes a fact rather than erasing it. The system refuses a fact of another account,
   follows a fact that has since been superseded to its current version, and refuses to close a version whose text
   differs from what the owner was looking at. Then the fact leaves the prompt at once.
5. **Correcting a fact.** The page prepares a ready message with the current and the correct text and copies it for the
   owner to paste into chat.
6. **Memory-review questions.** The system sometimes asks the owner whether a fact is still true. Answers given in the
   Cabinet take the same path as answers given in chat. Several can be answered at once, and one failing does not stop
   the others.
7. **From your assistants.** Outside assistants can submit things they learned about the owner. They arrive here as
   candidates, one at a time. The owner may edit the text and a few descriptive fields, then say true or not true. The
   Cabinet never writes a fact itself: a confirmed candidate reaches memory through the consolidator's final pass. The
   inbox settings and the list of connected apps, each revocable, sit in Settings next to the other connections.
8. **Connections.** Mail, tasks, chat identities and drives are rows in settings and the drives section. A drive's
   settings are saved and a re-index is nudged at once. Disconnecting mail is recorded as deliberate first, so it does not
   read as a loss, and indexed mail stays unless the owner asks to delete it.
9. **Settings.** A switch or a select saves at once. Preferences that other people never see (language, time zone,
   location, schedules, research switches) are written field by field, so a concurrent change somewhere else survives.
   Reminders are shown in the owner's time zone, and a rule for repeating is phrased by the system, never parsed by the
   page.
10. **Security rows.** Devices, passkeys, the facts PIN and the duress code live in settings. Linking a new chat account
    needs a recent proof (see [account security](../account_security/README.md)). A person with a facts PIN sees the
    memory section only after unlocking it.
11. **Team.** Only an account owner creates an invitation, for a named email. The link opens a confirmation page, and only
    its button joins.
12. **Administration.** Visible only to the system owner. It lets him see and change settings of the system, of accounts
    and of users. Nothing saves at once there: every change is previewed, then confirmed. Other people get "not found".

## Principles and what must never break

- **No route skips the session check.** Only the page shell, its static files and the health route are public, and a
  test probes every route anonymously.
- **Tenancy comes from the session.** Facts are filtered by the session's account, reminders, mail jobs, platform links
  and drives by its user. A drive id of someone else answers "not found".
- **A delete never removes text the owner did not see.** If the fact changed since the page loaded, the delete is
  refused and the list reloads.
- **The Cabinet never writes a fact's text.** Only chat and the owner-confirmed paths do.
- **Safety settings change only here.** Anything that widens what the system reads or sends is the owner's decision made
  at a screen, not something a conversation can do.
- **Rules live in the route layer, and moving them breaks them silently.** For example, only an owner may invite, a drive
  disconnect that leaves no primary drive turns the research copy off, and a mail job is stored before it is queued.
- **A missing collaborator answers "not implemented" on purpose.** A new route must choose its answer, and the main
  program must pass what it needs.
- **Owner-only routes answer "not found", not "not authorized".** The existence of the area is not revealed.
- **Error bodies are fixed texts.** An exception's message may name ids, emails or provider detail, so it stays in the
  log.
- **Text from facts and drives is untrusted.** It is escaped before it is drawn.
- **The facts routes are guarded by the PIN decorator.** A new facts route without it fails a test.
- **Indexes before deploy.** Browsing and counting facts need their composite indexes to exist before the code that
  uses them is deployed.

## Decisions behind it

- [Cabinet redesign](../../10_rfcs/CABINET_REDESIGN_RFC.md): the sections and the shared components.
- [Device sessions, PIN and lock](../../10_rfcs/CABINET_DEVICE_SESSIONS_RFC.md).
- [Whitelist gate](../../04_solution_strategy/decisions/cabinet_oauth_whitelist_gate.md) and
  [session lifetimes](../../04_solution_strategy/decisions/cabinet_device_session_lifetimes.md).
- [Fact review and owner questions](../../04_solution_strategy/decisions/fact_review_and_owner_questions.md).
- [Unreadable drive files are shown only in the Cabinet](../../04_solution_strategy/decisions/drive_unreadable_files_cabinet_only.md).
- [The deep research drive copy](../../04_solution_strategy/decisions/deep_research_drive_copy.md).
- [The memory inbox](../../04_solution_strategy/decisions/memory_inbox_external_submissions.md): why outside submissions
  are confirmed one by one.
- [Configuration override hierarchy](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): the administration area.

## Where to start reading

- `src/web/user_cabinet_app.py`: all the routes in one place.
- `src/web/cabinet_auth.py`: the session guard.
- `src/web/cabinet_admin.py`: the owner-only administration routes.
- `src/services/cabinet_fact_service.py`: closing a fact.
- `src/web/cabinet_memory_inbox.py`: the memory inbox routes.
- `src/web/static/cabinet.html`: the page shell and its sections.
