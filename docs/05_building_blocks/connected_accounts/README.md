<!-- human-doc
about:
  src/services/oauth_connect_service.py
  src/services/integration_reconnect_service.py
  src/services/credential_revocation_service.py
  src/adapters/firestore_credential_store.py
  src/adapters/google/google_oauth_provider.py
  src/adapters/microsoft/
  src/ports/oauth_credentials_port.py
  src/ports/oauth_provider_port.py
  src/composition/connector_registry.py
  src/composition/oauth_connect_setup.py
  src/domain/connector_spec.py
  src/domain/oauth_credential.py
  src/domain/oauth_flow.py
  src/domain/oauth_grant.py
  src/domain/credential_key.py
  src/domain/connect_outcome.py
  src/domain/flow_intent.py
  src/domain/revocation_scope.py
  src/domain/provider_account.py
  src/domain/integration.py
  src/domain/reconnect_policy.py
-->
# Connected accounts

## What it is for

The system becomes useful when it can read the owner's mail, keep their task list, and index their drives. Those all live
in outside accounts, at Google or Microsoft. This block is how a person gives the system access to such an account, how
that permission is kept, how it is taken back, and how the person is told when it has quietly stopped working.

It does not sign anybody in to the system itself (see [account security](../account_security/README.md)). It does not
do anything with the mail or files once connected: [email](../email/README.md),
[drive connections](../drive_connections/README.md) and [personal tasks](../personal_tasks/README.md) own that.

## How it fits

Each kind of connection is described as data: which provider it belongs to, which permissions it must be granted,
which part of the Cabinet shows it, and whether a person may hold several of the kind (a person may have more than one
drive but one mailbox). The Cabinet reads this list to decide which connect buttons to draw, so adding a kind does not
change any page.

The block sits on the boundary to the providers' consent pages. Everything the provider returns is kept in the credential
store, whose values are encrypted (see [secrets at rest](../secrets_at_rest/README.md)). What each feature does after a
connection is made is the feature's own business: this block only calls the feature's activation step at the end.

Tenancy matters: a credential belongs to a user and carries the account it was created under. The connect routes need a
signed-in session, and a credential is never saved under a guessed account.

## How it works

1. **Starting.** The signed-in person asks to connect a kind. The system stores a one-time record of the attempt, keyed
   by a digest of the state value that will come back, with a sealed secret of its own, and sends the person to the
   provider. The attempt is a first connection, an added account or a reconnect of a credential the person already holds.
   For mail and drives the start also needs the person's recorded agreement to what will be read and kept; without it
   the person is sent back to the Cabinet's agreement sheet and no attempt is stored. A drive's start carries the sheet's
   choice about transcribing recordings, which is applied to a new connection only.
2. **One callback for all.** The provider sends the person back to a single return address shared by every kind and
   provider. The record is consumed exactly once. Then the system refuses, in this order: an unknown or expired attempt,
   a session user other than the one who started it, a failed exchange, a missing required permission, and, on a
   reconnect, a different provider account than the one being reconnected.
3. **Storing.** A credential is identified by the provider account behind it, not by the attempt. Connecting the same
   Google account again updates the same record, keeps its identity, clears the "needs reconnect" mark and keeps the old
   refresh token if the provider sent no new one. A different account creates a new record. For a kind that allows only
   one, the new connection replaces the person's old one.
4. **Activation.** The feature then does its own set-up: mail clears its reconnect state, a Microsoft To Do list
   clears it too and queues its set-up (its primary list and change subscriptions), a drive creates or revives its
   connection. Mail and drives also settle a 24-hour deletion window first: the same account closes it and keeps the
   index, another account deletes the old index. If activation fails in a way that makes the connection
   useless, the credential just saved is removed and the person is told.
5. **Removing.** Our own record is always deleted. The provider's grant is revoked only when it is safe: if another
   connected feature of any user still uses the same provider account, the grant is left alone, so removing the mail
   connection never silently breaks the drive that shares the same Google permission. Where the provider offers no
   revocation, nothing is revoked. A failed revocation is logged and the removal still counts.
6. **Noticing a loss.** A connection can die without anyone choosing it: the person revokes it at the provider, or the
   provider invalidates it. The system keeps feature state, not just the credential, as the memory that a connection once
   existed. A past connection with no credential that was not a deliberate disconnect shows "Reconnect" in the Cabinet,
   and a regular sweep sends one notice to the person's chat per integration. For mail and drives a loss, like a
   deliberate disconnect, also opens the 24-hour deletion window, and the same sweep deletes what the window guarded
   once it has passed. The flag that prevents repeats is raised
   before sending and lowered again only if nothing could have been sent. A new consent clears it.
7. **Disconnecting on purpose** is recorded as such, so it never reads as a loss and never produces a notice.

## Principles and what must never break

- **One person's credential is never served to another.** Reading a credential checks the owner. Only the small set of
  cross-user questions, such as "does anyone still use this provider account", read across users, and those read no
  secrets.
- **Asking whether something is connected never decrypts anything.** A broken key must never look like "not connected",
  because that would trigger notices and cleanups for working connections. A failure to decrypt is an error, never a
  state.
- **The store chooses identities.** A caller can neither pick a credential's id nor change which provider account it
  belongs to when updating.
- **Revoking is never wider than intended.** A grant is revoked at the provider only when nothing else still depends on
  it.
- **A consent that grants more than asked is stored as it is, and only the count is logged.** Permission names are never
  written to logs.
- **A deliberate disconnect is not a loss, and a loss gives exactly one notice.** Repeated nagging would train the
  owner to ignore it.
- **A reconnect must not rebuild what exists.** Reconnecting mail must not trigger a reindex of mail already indexed.
- **Services do not know which provider they talk to.** They work from the kind's description and filter by kind, never
  by integration, because one integration can have several kinds. Provider specifics belong to the thin adapters.
- **A stale write can restore old tokens.** Updating a credential is still unconditional, so a write from an old copy
  overwrites a newer consent. Writers must read just before they write.

## Decisions behind it

- [Multi-drive RFC](../../10_rfcs/MULTI_DRIVE_RFC.md): the connector kinds, the one callback and the revocation rule.
- [Secrets at rest RFC](../../10_rfcs/SECRETS_AT_REST_RFC.md): the credential store and the reconnect notice.
- [The credential store](../../04_solution_strategy/decisions/credential_store_cutover.md).
- [Credential writes are unconditional](../../04_solution_strategy/decisions/oauth_credential_writes_unconditional.md).
- [The reconnect notice](../../04_solution_strategy/decisions/reconnect_notice_r1.md).
- [The 24-hour deletion window](../../04_solution_strategy/decisions/disconnect_purge_24h.md) and
  [consent records and the legal pages](../../04_solution_strategy/decisions/consent_records_and_legal_pages.md).
- [A revoked Gmail grant asks for reconnection](../../04_solution_strategy/decisions/gmail_grant_revoked_reconnect.md).
- [The Gmail reconnect notice is sent at most once](../../04_solution_strategy/decisions/gmail_reconnect_notice_at_most_once.md).

## Where to start reading

- `src/services/oauth_connect_service.py`: the whole connect flow, start and complete.
- `src/composition/connector_registry.py`: the kinds and their descriptions.
- `src/adapters/firestore_credential_store.py`: how a credential is kept.
- `src/services/credential_revocation_service.py`: the revoke rule.
- `src/services/integration_reconnect_service.py`: lost-credential state and the one notice.
- `src/adapters/google/google_oauth_provider.py`: one provider's edge.
