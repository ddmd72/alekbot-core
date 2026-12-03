<!-- human-doc
about:
  src/adapters/google/
  src/adapters/microsoft/onedrive_adapter.py
  src/adapters/microsoft/graph_auth.py
  src/adapters/firestore_drive_connection_repo.py
  src/adapters/firestore_drive_link_store.py
  src/ports/drive_connection_repository.py
  src/ports/user_drive_port.py
  src/ports/drive_link_store.py
  src/services/drive_connection_service.py
  src/services/drive_disconnect_service.py
  src/services/user_drive_service.py
  src/services/drive_link_service.py
  src/web/drive_link_app.py
  src/domain/drive_connection*.py
  src/domain/drive_ref*.py
  src/domain/drive_mount*.py
  src/domain/drive_handle.py
  src/domain/drive_access*.py
  src/domain/drive_item_access.py
  src/domain/drive_connector_*.py
  src/domain/drive_setting_refused.py
  src/domain/drive_untagged_ref.py
  src/domain/user_drive.py
  src/composition/drive_connection_setup.py
  src/composition/drive_provider_router.py
  src/composition/drive_link_setup.py
-->
# Drive Connections

This page is about how a person's drives are attached to the system. What the drive is for is on the
[user drive](../user_drive/README.md) page, how files get indexed is in [indexing](../drive_indexing/README.md), and
how they are found is in [search](../drive_search/README.md).

## What it is for

A person can attach more than one drive: a Google Drive and a OneDrive, or two accounts of the same kind. This block
keeps track of which drives are attached, what the bot may see and do in each, how a file in a particular drive is
named so that nothing ever points to the wrong one, and what happens when a drive is detached.

It is also the place where the drive's safety rules are enforced. Every call to a provider passes through a policy
here first.

## How it fits

- **Connected accounts.** The consent and the tokens belong to the person's [connected accounts](../connected_accounts/README.md).
  A drive connection sits on top of a grant and adds what is specific to a drive: its name, its scope, its write rules.
- **Providers.** Google Drive and OneDrive are two adapters behind one neutral interface. The rest of the system speaks
  that interface and never names a provider. A router forwards each call to the adapter for that connection's kind.
- **The Cabinet** is the only place where settings change. The drive specialist has no tool for scope, write folder,
  primary or disconnect, so a model can never widen its own access.
- **Indexing and search** read the connection fresh before each tick and each search, so a change in the Cabinet takes
  effect without a deploy.
- **The remote MCP server** reads drives only where the person allowed it per drive, and a one-time download link is
  issued only inside that same permission.

## How it works

**A drive is a connection, not a property of the person.** The grant, meaning the tokens and the provider account, is
one thing. The connection is another: it says which drive that grant reads, under what name, with what switches. A
reconnect of the same account finds the same connection again, with the same identity, instead of starting a new one.

**Adding a drive.** Before the provider's own consent, the Cabinet shows the person a sheet that says what the system
will read and keep, links the privacy policy and asks for agreement; without a recorded agreement the connect does not
start. The sheet also asks whether recordings may be transcribed, off by default. Then the person consents to the
provider, the system reads the drive's identity, and a connection is
created. A new connection is read-only, unindexed, and has no write folder. The first time the person chooses a write
folder for a drive and has no primary yet, that drive becomes the primary. A read-only drive cannot be primary. If the
drive's identity cannot be read, the connection fails and the grant that was just saved is removed.

**Names and references.** Every file the model or the history sees is named by a reference that carries the
connection's short tag and the provider's item id. The tag is never reused: even after a drive is detached, its tag
stays reserved, so an old reference can never resolve to a later, different drive. A reference without a tag, from
before connections existed, is never resolved. The answer is "search for the file again". Paths shown to people start
with the drive's name. A path with no drive name means the primary, or the only drive if there is just one.

**What the person controls.** In the Cabinet: whether the drive is searched by default; its scope, which is a chosen
set of folders or the whole drive; the one write folder inside which the bot may change things; which drive is primary;
the drive's name; whether outside assistants may read it. Before a scope change is saved, the person can preview how
much it would newly bring into the index.

**The access policy.** Before every provider call the current connection is read and a pure rule decides. Reads stay
inside the scope. Writes need a write folder, stay inside it and inside the scope, never rename, move or delete the
scope folders or the write folder, and respect the file's own permissions. Nothing moves or copies across two
drives. A refusal is a plain sentence built in code. It never prints a path and never says whether the item exists, so
a probing model learns nothing.

**Providers differ.** A Google connection sees one account's whole Drive, and the scope narrows it. Google's own
document formats have no bytes, so they are exported for reading and searching, and are never edited. Folders shared
with the account hang outside My Drive, so the folder picker lists them separately. A OneDrive connection is limited
to a folder the app owns, and the provider's own search does not work inside it, which is one reason finding files
goes through our index.

**A scope change is a difference.** The index remembers the set of folders it was built under. When the set changes,
the indexer walks only the folders that were added and removes only the ones that were removed, under guards. Changing
to the whole drive restarts the enumeration.

**Detaching.** The connection ends first. The primary passes to a drive the person names as heir, or becomes empty;
the system never picks one. Then the drive's notes are archived, the grant is removed, but only if no other live
connection uses it. The indexer deletes the index when the 24-hour window ends. Every step after the first can be
repeated, so an interrupted detach finishes on the next run. **Removed at once:** the grant.
**Archived, not deleted:** the
notes, which stay findable through the deleted-files search. **Kept for 24 hours, then deleted:** the index and the
transcripts that belong to the drive (see the next paragraph). **Kept:** the note history, and of course everything on
the drive itself.

**The 24-hour deletion window.** A disconnect does not delete the index at once. It opens a 24-hour window in which the
index is not searched, not served and not updated. If the person connects the same drive again inside the window, the
same connection comes back and the kept index is used with no new indexing. When the window ends, the indexer deletes
everything derived from the drive: the index and the transcripts of its recordings. The person can download their data
before that, and after reconnecting the same drive restore its transcripts from the download, so audio is not
transcribed twice.

**Losing access.** If the provider rejects the grant, the connection is marked as needing a reconnect and the person is
told once. The same 24-hour window opens: the index waits unread, a reconnect of the same account inside it keeps
everything, and when it ends without a reconnect the drive's index and transcripts are deleted.

## Principles and what must never break

- **A reference never points to a different drive than it did.** Tags are never reused. Untagged references are
  refused rather than guessed.
- **Every provider call passes the access policy first, fail closed.** Conversion and note services take the access
  check as a required dependency; they cannot be built without it.
- **A refusal never reveals whether a file exists.**
- **A new drive starts read-only.** Writing is opt-in, per drive, to one folder.
- **Settings change only from the Cabinet.** The model can ask, never set.
- **Caches are keyed by the connection, never by the user alone.** Two drives of one person must not share a token or
  a listing.
- **Purge is decided from facts, never from an exception.** A rejected token marks "needs reconnect" and opens the
  deletion window; it does not delete anything by itself. A decrypt error is never read as "no credentials".
- **The drive's own credentials stay outside the sandbox.** Media is read by the indexer, and the sandbox is only
  given byte ranges.

## Decisions behind it

- [Several drives per person](../../10_rfcs/MULTI_DRIVE_RFC.md).
- [The Google Drive provider](../../10_rfcs/GOOGLE_DRIVE_RFC.md).
- [Scope changes as a walk](../../10_rfcs/DRIVE_SCOPE_WALK_RFC.md) and [the add-scope preview](../../04_solution_strategy/decisions/drive_scope_add_preview.md).
- [Multi-drive was a wipe, not a migration](../../04_solution_strategy/decisions/multi_drive_wipe_not_migrate.md).
- [The grace period after access is lost](../../04_solution_strategy/decisions/drive_index_opt_in_access_loss_grace.md),
  replaced by [the 24-hour deletion window](../../04_solution_strategy/decisions/disconnect_purge_24h.md).
- [Consent records and the legal pages](../../04_solution_strategy/decisions/consent_records_and_legal_pages.md).
- [The drive as an outside connector](../../10_rfcs/DRIVE_MCP_CONNECTOR_RFC.md).

## Where to start reading

- `src/services/drive_connection_service.py` (add, reconnect, settings)
- `src/domain/drive_connection.py` (what a connection holds)
- `src/domain/drive_access_policy.py` (the pure access rules)
- `src/services/user_drive_service.py` (the policy applied before each provider call)
- `src/services/drive_disconnect_service.py` (what a detach removes and keeps)
- `src/adapters/google/google_drive_adapter.py` and `src/adapters/microsoft/onedrive_adapter.py` (the two providers)
