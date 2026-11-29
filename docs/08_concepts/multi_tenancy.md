<!-- human-doc
about:
  src/domain/billing.py
  src/domain/user.py
  src/services/iam_service.py
  src/services/inactive_user_check.py
-->
# Multi-tenancy: accounts, people and the doors

The exocortex is personal, but it is not built for exactly one person. A family or a small team can share one, and a
second person can have one of their own on the same system. This page explains the unit the system divides itself
into, and the rules that keep those units apart. The mechanics are in
[identity and access](../05_building_blocks/identity_and_access/README.md).

## The idea: the account is the tenant

The system knows two kinds of things about who it serves.

- **A user** is one person. A person can arrive through several doors (the web sign-in, Slack, Telegram, a phone
  call, an outside assistant connected to the system) and every door lands on the same user.
- **An account** is the unit that owns shared data and pays for it. Every user belongs to exactly one account. The
  first person in an account is its owner; others join by an invitation that names their address and the role they
  get (owner, member or viewer).

The account is the tenant. Memory belongs to the account: every member sees the same facts, and a fact written for one
account can never be reached through another. Cost is booked to the account. Settings can be set for the whole account
and, below that, for one person (see [configuration levels](configuration_levels.md)).

Some things stay a person's own even inside an account: the outside accounts a person connects, such as a mailbox, a
drive or a task list, are that person's grant, and one person's connection is never served to another. A chat channel's
history is keyed by the person and the channel, so two people in one account never share a conversation.

Why the account and not the person: the things worth sharing in a household or a team, such as what the bot knows and
what it costs, are naturally shared, while the things that are a person's own, such as consents and conversations, are
naturally kept apart. Drawing the tenant line at the account and keeping personal grants inside it lets both be true.

## Every request carries account and user

Because the account is the tenant, nearly every part of the system takes the account with each request and filters by
it, and takes the person too wherever a person matters. A store that held one person's data without saying whose
account it is in would be one bug away from showing it to the wrong household. So:

- every record the system keeps carries the account it belongs to, and the person where a person matters;
- every read filters by the account, and a pointer that would cross into another account is treated as not found;
- the account is always taken from the stored profile of the person, never guessed from the person's id, because a
  wrong guess would file private data under someone else's key.

## The account comes first

When a new, allowed person signs in on the web for the first time, the system creates the account first and then the
person inside it as its owner. A person is never without an account. Chat can never create anyone: a person who writes
to the bot from an unknown identity is told to register on the web first. Registration is a deliberate act by a person
the owner has allowed in.

Joining another account moves the person. It does not move the data of the account they left; that stays where it
was.

## One access list, checked at every door

Who may enter at all is decided by one access list of allowed addresses and domains. A missing list admits nobody, and
an identity provider having verified an address is not permission: the list decides.

There is deliberately no central gate. Each door checks the list for itself: the web sign-in and every renewal of a
session, every chat message, joining a team, every renewal of an outside assistant's connection, and issuing the token
for a voice call. The same is true of the account lock: a locked person is refused at every door, with the stored
record read fresh each time.

Why no central gate: a gate that a new route can simply bypass is worse than none, because it looks present. Making
every door responsible means a new door must add the list check and the lock check, and a test lists the doors for the
lock check, so that one that forgot it is caught.

## Owner, members and the system owner

Inside an account, the owner may invite, and members and viewers may not. Role and tier are read from the stored
account at every sign-in and renewal, never from an older token, so a change takes effect at the next renewal.

The system owner is a different thing: the one identity allowed into the administration area, where settings for the
whole system, any account and any person are edited. That role is not an account role. Being the owner of an account
grants nothing there, and anyone else who looks for the area finds nothing.

## What must never break

- **Whatever the door, the same person and the same account.** A second way in never creates a parallel user.
- **Nothing crosses an account.** Every read is filtered by account; a cross-account pointer is "not found".
- **The account comes from the stored profile, never from a guess.**
- **One person's connection is never served to another**, even inside one account.
- **Chat cannot create an account.**
- **Every door checks the access list and the lock for itself.**
- **The system owner is an identity, not an account role.**

## Decisions behind it

- [Whitelist gate on sign-in](../04_solution_strategy/decisions/cabinet_oauth_whitelist_gate.md): why the list, not the
  identity provider, decides, and why renewal re-checks it.
- [Cabinet device sessions RFC](../10_rfcs/CABINET_DEVICE_SESSIONS_RFC.md): the account lock that every entry point
  honours.
- [Link a platform identity under a transaction](../04_solution_strategy/decisions/link_platform_identity_transaction_toctou.md).
- [Collection prefix retained](../04_solution_strategy/decisions/collection_prefix_retained.md): the one live data set.
- [Configuration override hierarchy RFC](../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): account and person levels.

## Where to start reading

- `src/domain/billing.py` and `src/ports/iam_port.py`: the account, its members and roles.
- `src/domain/user.py`: the person and their settings.
- `src/services/iam_service.py`: the check on every chat message.
- `src/services/inactive_user_check.py`: the lock check at the doors.
- `tests/unit/test_locked_user_entry_points.py`: the list of doors.
- `docs/05_building_blocks/identity_and_access/README.md`.
