<!-- human-doc
about:
  src/web/user_cabinet_app.py
  src/web/cabinet_admin.py
  src/web/cabinet_owner.py
  src/web/cabinet_auth.py
  src/web/cabinet_memory_inbox.py
  src/web/facts_pin_app.py
  src/web/cabinet_consents.py
  src/web/device_auth_app.py
  src/web/static/cabinet*
  src/web/static/join.html
  src/web/static/workers_help.html
  src/web/static/user_guide.html
  src/domain/capability_catalog.py
  src/locales/capability_catalog_en.py
  src/utils/capabilities.py
  src/services/cabinet_fact_service.py
  src/services/fact_answer_service.py
  src/services/language_preference_service.py
  src/domain/consent.py
  src/domain/user_data_export.py
  src/domain/user_data_import.py
  src/services/user_data_export_service.py
  src/services/user_data_import_service.py
  src/services/memory_restore_service.py
  src/adapters/firestore_user_data_export_source.py
  src/adapters/firestore_mail_index_restore.py
  src/ports/user_data_export_source.py
  src/ports/user_file_listing_port.py
  src/ports/mail_index_restore_port.py
  src/composition/user_data_export_setup.py
  src/utils/zip_stream.py
  src/utils/age_stream.py
  src/web/static/cabinet-age.js
  src/web/static/privacy.html
  src/web/static/terms.html
  src/web/landing_app.py
-->
# User Cabinet

## What it is for

The Cabinet is the owner's web page for the things a chat is a poor place for: seeing and pruning what the bot
remembers, answering its memory-review questions, connecting and disconnecting outside accounts and drives, setting
personal preferences, managing reminders, devices and team invitations. For the system owner it also holds the
administration area.

It is one page with a few sections: a home with a status line per area, memory, drives, reminders and settings. It is
built from plain static files with no build step, behind a set of JSON routes that other pages, like the voice call page,
reuse only for their session check. Home also links a public guide page, "How to work with the bot", which needs no session;
it shows the same guide the bot sends when asked for the guide, in the reader's language, as a small docs centre with sections (a long one split into parts, each its own page), subsections and search. Every
page reads the same way: each subsection is an open card whose first lines say what it is for, and the longer rest of a
text folds under "More".

When the bot is asked what it can do, it answers from two texts: a catalog and that same guide. The catalog is a list of
features, each saying in a few lines what exists, where in the Cabinet it is switched on, which chat commands belong to it
and which part of the guide explains it. How to work with a feature is written only in the guide; the catalog never
repeats it. Tests check every place, command and guide part the catalog names, and fail when a new agent or Cabinet row
is in neither, so the answer cannot drift from the product ([decision](../../04_solution_strategy/decisions/capability_catalog_structured.md)).

The site's root address is the public front door. A visitor without a session sees a static page about the project,
with the privacy and terms pages beside it; an owner who is signed in goes straight to the Cabinet. Nothing on the
front door reads anyone's data, so all of it is public on purpose.

What it deliberately is not:
- **Not a second way to write memory.** A correction of a fact is written as a message in chat, so it goes through
  consolidation, which owns re-embedding and the history of a fact. The Cabinet can only close a fact, never rewrite it.
- **Not where sign-in is defined.** It only consumes the session that [account security](../account_security/README.md)
  creates.
- **Not the owner of the data it shows.** Each route reads or writes data that another block owns, through that block's
  service.
- **Not a place to hide what the system does with data.** Before the owner connects mail or a drive, and on first
  entry, the Cabinet shows what will be read and kept and records the owner's agreement. It also lets the owner take
  all their data out.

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
   read as a loss. Disconnecting mail or a drive, or losing access to one, opens a 24-hour deletion window: the row shows
   "Deletion in N h", the index is not read meanwhile, and a reconnect of the same account inside it keeps everything.
   The owner may also delete the indexed mail at once.
9. **Settings.** A switch or a select saves at once. Preferences that other people never see (language, time zone,
   location, schedules, research switches) are written field by field, so a concurrent change somewhere else survives.
   Reminders are shown in the owner's time zone, and a rule for repeating is phrased by the system, never parsed by the
   page.
   The **Inbox** group has one row per inbox box (voice notes, money transactions), closed to its schedule and who puts
   records into it. Opened, a row shows the schedule as four choices (every day, every few days, at once, on request)
   with only the chosen one's own fields, saved at once and put back if the server refuses; then the box's connections:
   the apps and inbox keys that send into it, each revocable, and for a box that takes keys a "New key" whose key is
   shown once. The voice-notes row shows the iPhone capture key instead, with a link to the device rows where it is
   removed. These rows are settings, not the inbox's content, so they need no facts PIN, except creating a key: a
   session taken without the PIN must not make a lasting credential, so a refused create says so and offers the PIN.
   Each box's status row on the Inbox tab links to the box's row here.
10. **Security rows.** Devices, passkeys, the facts PIN and the duress code live in settings. Linking a new chat account
    needs a recent proof (see [account security](../account_security/README.md)). A person with a facts PIN sees the
    memory section only after unlocking it.
11. **Agreement and data.** The first time in, the owner accepts the terms and privacy policy, and before every mail or
    drive connect a short sheet says what will be read and kept and asks for agreement; the drive sheet also asks, off
    by default, whether recordings may be transcribed. A connect without a current agreement does not start. A page
    for the privacy policy and one for the terms are public. Any change to either page, down to a single character, is
    a new version: on the next visit the agreement sheet opens again, until it is accepted; it holds nothing else back.
    The privacy page also tells the owner they can download their data here. Settings has a row, "Data & privacy", that shows the
    dates of agreement, the contact for deleting the account, and two buttons (the next two steps).
12. **Download my data.** One button gives the owner all their own data as a single archive of readable files: profile,
    settings, agreements, memory, conversations, reminders, tasks, skills, workspace files, the mail index and the
    drive's index records, transcripts and notes. An uploaded file is listed, never copied. It is built while it is
    sent, so it is never held whole in memory, and an archive cut short is visibly broken rather than looking complete.
    Secrets and anything about other people never go in: credentials and tokens, encrypted fields, PIN and passkey
    data, device sessions, outside-assistant clients and worker keys, and the account's member list. A user whose
    memory is PIN-locked must unlock it first, because the archive holds the facts. The dialog offers two choices: an
    archive protected with a password the owner picks (a minimum length applies), or the plain archive. The protected
    file is in a public, standard format (age), so the standard tool of that name opens it without this system. The
    password is used for that one download and is never stored or logged; if it is lost, nobody can open the file.
13. **Restore from an archive.** The owner loads an archive back; a protected one asks for its password first. The
    archive is read in the browser and sent in small pieces, and a protected file is opened on the server one slice at
    a time, so neither side holds it whole; a file that was cut short is refused before anything is read. Then the
    dialog asks what to restore. For an archive of the same user and account the mail index and the drive transcripts are ticked at the start;
    memory never is.
    - **Mail index and transcripts** serve the case where a disconnect deleted them: once the same mailbox or drive is
      connected again, the long and costly part of indexing is not redone. They are accepted only for the same user
      and account, only for a mailbox or drive that is connected now and not in a deletion window, and never overwrite
      what already exists.
    - **Memory** is the facts together with the list of confirmed people and the profile answers, one row of the
      dialog. The list and the answers come first, each as a whole, and only into an account that has none yet; one
      that exists is kept as it is. Without them a new account would ask the profile questions again and work out
      again by model who a listed person is. Facts are added only where the fact is not in memory now; one that exists is never changed, and the
      live memory always wins. The archive may come from another account of the owner, so a new account can start with
      the old memory. A private fact of another member is left out, and so is a fact whose identity already belongs to
      another account. The search data of a restored fact is computed again, never taken from the archive; if that
      fails, the batch is refused whole and can be sent again. The dialog states four consequences before the owner
      ticks it: it cannot be undone, and anything unwanted must be removed by hand; duplicates appear when memory
      already holds the same information written again later; the search data is computed again, which takes time and
      counts as use on the account; the list of confirmed people and the profile answers come back only if this account
      has none yet. The summary at the end says, next to the facts, whether the list and the answers were restored or
      were already there. Cards of people and the summary of the owner's life are derived, and are rebuilt from the
      restored facts.

    Conversations and everything else in an archive are for the owner to keep, not to import.
14. **Team.** Only an account owner creates an invitation, for a named email typed into the row; a refusal (not an email
    address, not on the access list, already invited) is shown under the field. The link opens a confirmation page, and
    only its button joins. Each invitation in the list shows who it is for and whether it is active, accepted or expired;
    an active one can be regenerated or revoked (after a confirmation), an expired one regenerated.
15. **Administration.** Visible only to the system owner. It lets him see and change settings of the system, of accounts
    and of users. Nothing saves at once there: every change is previewed, then confirmed. Other people get "not found".
    The inbox settings are edited there at the system level only, as the defaults for everyone: each user sets his own
    boxes' schedules in Settings → Inbox.

## Principles and what must never break

- **No route skips the session check.** Only the page shell, its static files and the health route are public, and a
  test probes every route anonymously.
- **Tenancy comes from the session.** Facts are filtered by the session's account, reminders, mail jobs, platform links
  and drives by its user. A drive id of someone else answers "not found".
- **A delete never removes text the owner did not see.** If the fact changed since the page loaded, the delete is
  refused and the list reloads.
- **The Cabinet never writes a fact's text.** Only chat and the owner-confirmed paths do; a restore adds the owner's own
  archived facts, never edits one.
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
- **A connect needs a current agreement, and the agreement is recorded with its version.** The server refuses the
  connect, not just the page.
- **An export never contains a secret, and a partial export never looks whole.**
- **An import only restores what was thrown away, and never over live data.** Mail and transcripts only for the same user
  and account; memory (facts, the people list, the profile answers) also from another account of the owner, and only
  when the owner ticked it.
- **A password is never kept.** It is used for one export or one restore and leaves no trace on the server.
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
- [Consent records and the legal pages](../../04_solution_strategy/decisions/consent_records_and_legal_pages.md).
- [The 24-hour deletion window](../../04_solution_strategy/decisions/disconnect_purge_24h.md): why a disconnect deletes
  after a day and not at once, and why the data export exists.
- [Encrypted export and restore of facts](../../04_solution_strategy/decisions/encrypted_export_and_fact_restore.md): why
  the file is in a standard format, why the server opens it, and why facts are restored only when chosen.
- [Configuration override hierarchy](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): the administration area.

## Where to start reading

- `src/web/user_cabinet_app.py`: all the routes in one place.
- `src/web/cabinet_auth.py`: the session guard.
- `src/web/cabinet_admin.py`: the owner-only administration routes.
- `src/services/cabinet_fact_service.py`: closing a fact.
- `src/web/cabinet_memory_inbox.py`: the memory inbox routes.
- `src/web/static/cabinet-inbox-settings.js`: Settings → Inbox, the boxes' schedules and connections.
- `src/web/cabinet_consents.py` and `src/web/static/cabinet-consents.js`: the agreement sheets and the Data & privacy row.
- `src/services/user_data_export_service.py` and `src/services/user_data_import_service.py`: the export and the restore.
- `src/utils/age_stream.py` and `src/web/static/cabinet-age.js`: the protected file, written and opened in slices.
- `src/web/static/cabinet.html`: the page shell and its sections.
