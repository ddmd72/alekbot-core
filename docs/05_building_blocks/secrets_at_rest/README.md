<!-- human-doc
about:
  src/ports/cipher_port.py
  src/adapters/gcp_kms_cipher_adapter.py
  src/composition/cipher_setup.py
  src/composition/boot_setup.py
  src/domain/secret_digest.py
  src/domain/voice_ticket_keys.py
  src/domain/invite_code.py
  src/adapters/firestore_credential_store.py
-->
# Secrets at rest

## What it is for

The system keeps some secrets of its own in its database: the access the owner granted to Google and Microsoft, the
client secrets of outside assistants' connectors, one-time codes, tickets and invitation codes. The database's own disk
encryption does not help against anyone who is allowed to read the database: a leaked key, an over-broad permission, an
export, a bug that dumps a collection. This block makes such a read useless on its own.

It protects secrets, not content. Facts, sessions, the drive index and files are not encrypted by this block. It also
does not replace the cloud's secret manager for the application's own configuration secrets, and it does not narrow what
a compromised running service can reach. A person who can only read the database sees scrambled values. A person who
wants a usable token needs the database and the permission to use the encryption key.

## How it fits

Every secret the system stores is put into one of two classes by what the system must do with it.

- **Must send it onward.** A refresh token goes back to Google or Microsoft, a client secret goes to the connector
  library, a voice ticket goes into a callback address. Such a secret has to be recoverable, so it is stored encrypted by
  the cloud's key service, and bound to the record it belongs to.
- **Only compare it.** An authorization code, an invitation code, the state of an attempt to connect an outside
  account, a one-time ticket: the system only checks that a presented value matches. Such a secret is never recoverable. Only a keyed digest of it is
  stored, and the raw value exists in no field and no key.

The stores that hold these secrets belong to other blocks: [connected accounts](../connected_accounts/README.md) for
provider grants, the [remote MCP server](../remote_mcp_server/README.md) for client secrets and authorization codes,
[identity and access](../identity_and_access/README.md) for invitations, the [voice call transport](../voice_call_transport/README.md)
for tickets. This block supplies the two tools and the rule for choosing between them.

## How it works

1. **At start, both keys are required.** The service builds the encryption tool and the digest key before it builds any
   store. A missing, empty or too short key stops the start, on a developer's machine as well as in the cloud. The check
   sits outside the optional connector set-up on purpose: that part swallows its own errors and carries on without the
   connector, which would turn a missing key into a silently absent feature.
2. **No call to the key service at start.** The check only looks at the configuration. A temporary outage of the key
   service at a cold start must not take the bot down. A wrong key shows itself on the first real use.
3. **Encrypting.** A value is encrypted by one call to the key service, with the identity of the record it belongs to
   mixed in. Ciphertext copied to another record or another store does not decrypt. The identity always comes from the
   record's key, never from the record's body, so a forged body cannot claim to be someone else.
4. **Digesting.** A digest is computed from a purpose label and the value under a secret key. The label keeps uses apart:
   the same value digested for two purposes gives two unrelated results. Presented codes are digested the same way and
   looked up by the result.
5. **A credential is mostly plain, and only the token part is secret.** The fields that the system queries and lists stay
   readable. The tokens sit in one encrypted blob. So listing and checking "is it connected" never touches the key.
6. **Voice tickets and invitation codes** follow the same split. Where a ticket must be handed back to someone building a
   web address it is kept encrypted. Everywhere else it is only a digest. An invitation code is long and random, is shown
   once at creation, and only its digest and a short hint are stored. The digest also names the invitation in its
   owner's list: being long and random, the code cannot be found from it.

## Principles and what must never break

- **A failure to decrypt is an error, never a state.** A wrong key, a damaged value or a key service outage must never
  read as "not connected", trigger a deletion, a flag or a reconnect notice. That is why existence checks look only at
  plain fields. The single exception is the one-use verifier of a connect attempt that has already been consumed, where
  the attempt simply fails.
- **There is exactly one way to encrypt, and it is the real one.** No pass-through, no do-nothing version, in any
  runtime. Tests use a real cipher with a test key, so a test that passes proves no plaintext reached a field.
- **Stores cannot be built without their tools.** A store without a cipher or a digest key simply cannot exist.
- **The deployment must carry the keys.** A missing mount is a failed start, not a degraded one.
- **No legacy path.** No dual reading, no plaintext fallback, no copy migration. A new format gets a new collection
  name, and old plaintext collections are never read.
- **A digest is only as strong as the value it hides.** The digest key is configuration, not a separate trust domain from
  those who read the database. A short or guessable value could be found by trial. This is why invitation codes are long
  and random, and why a short code typed by a human is never protected by its digest alone. A short PIN is stored as a
  digest too, but what protects it is the attempt limit and the lock (see
  [account security](../account_security/README.md)).
- **Fingerprints are for logs only.** A short unkeyed fingerprint of a long random value helps correlate log lines. It
  is never a lookup key and never applied to something guessable.
- **Changing the digest key is not routine.** It orphans every outstanding code, ticket and invitation at once.
- **A new secret chooses its class first.** Must be sent onward: encrypt, with an identity that names its store and
  record. Only compared: digest, with its own purpose label. Either way, never in a log line.
- **Only the main service and the drive indexer use the cipher.** The relay, the sandbox and the research job build
  neither tool, and wiring one in is an owner decision.

## Decisions behind it

- [Secrets at rest RFC](../../10_rfcs/SECRETS_AT_REST_RFC.md): the threat model and the migration contract.
- [Cipher and digest](../../04_solution_strategy/decisions/secrets_at_rest_cipher_and_digest.md): the choice of
  primitives, voice tickets, invitation codes and the fail-closed start.
- [The credential store](../../04_solution_strategy/decisions/credential_store_cutover.md): the first and largest
  consumer.
- [The reconnect notice](../../04_solution_strategy/decisions/reconnect_notice_r1.md): what the owner sees when a
  connection exists in feature state but has no credential.

## Where to start reading

- `src/ports/cipher_port.py`: the contract and its promise about errors.
- `src/adapters/gcp_kms_cipher_adapter.py`: the one implementation.
- `src/domain/secret_digest.py`: the keyed digest and the fingerprint.
- `src/composition/cipher_setup.py`: the fail-closed checks.
- `src/composition/boot_setup.py`: where they run.
- `src/adapters/firestore_credential_store.py`: the biggest consumer.
- `tests/unit/test_secrets_at_rest_architecture.py`: the guards that keep these rules true.
