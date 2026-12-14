<!-- human-doc
about:
  src/services/authentication_service.py
  src/services/iam_service.py
  src/services/invite_code_service.py
  src/services/auth_provider_registry.py
  src/services/mcp_authorization_service.py
  src/services/voice_mcp_token_service.py
  src/composition/identity_setup.py
  src/adapters/firestore_user_repo.py
  src/adapters/firestore_account_repo.py
  src/adapters/firestore_whitelist_repo.py
  src/adapters/firestore_invite_code_repo.py
  src/adapters/firebase_auth_adapter.py
  src/domain/user.py
  src/domain/billing.py
  src/domain/invite_code.py
  src/domain/whitelist.py
  src/domain/auth.py
  src/ports/account_repository.py
  src/ports/iam_port.py
  src/ports/invite_code_repository.py
  src/ports/platform_auth_port.py
  src/ports/auth_port.py
  src/ports/user_repository.py
  src/ports/whitelist_repository.py
  src/config/auth.py
  src/web/public_rate_limit.py
  src/domain/public_route_limits.py
  src/domain/token_bucket.py
-->
# Identity and access

## What it is for

Every request the system serves starts with two questions: who is this person, and may they be here. This block answers
both. It knows the people (users), the units that own data and pay for it (accounts), the list of who is allowed in at
all, the invitations that bring a second person into an account, and the roles people hold inside it.

It does not decide how a person proves themselves on the web, or how a lost phone is dealt with: that is
[account security](../account_security/README.md). It does not hold the outside accounts a person connects, such as
Gmail: that is [connected accounts](../connected_accounts/README.md). It does not draw the pages: that is the
[Cabinet](../user_cabinet/README.md).

## How it fits

Identity is the same thing seen from every door. A person can arrive by the web sign-in, by Slack, by Telegram, by a
phone call, or through an outside assistant connected over MCP. Each door identifies the person in its own way, by a
Google identity, a platform user id, a phone number or a token. All of them land on the same user and the same account, so
the memory and the settings are the same whichever door was used.

The account is the tenant. Memory and cost belong to the account, and people belong to the account as members; the
outside accounts a person connects (a mailbox, a drive, a task list) stay that person's own grant inside it. Because of
that, nearly every other block takes an account identity with each request and filters by it (see
[multi-tenancy](../../08_concepts/multi_tenancy.md)). The effective value of a setting is also resolved from the person,
then the account (see [configuration hierarchy](../configuration_hierarchy/README.md)).

The iPhone call app is one more door: it signs in with Google through the same access list and account lock, and its
sessions are described in [account security](../account_security/README.md).

## How it works

1. **Account first, person second.** When a new person signs in on the web and is allowed, the system creates a new
   account and then the person inside it as its owner. A person is never without an account.
2. **Only the web can register.** Chat cannot create anyone. A person who writes to the bot from an unknown Slack or
   Telegram identity is told to register in the Cabinet first. The Cabinet is where the platform identities are bound
   afterwards.
3. **One access list, checked at each door.** The list holds allowed emails and allowed domains. A missing list allows
   nobody. Google verifying an email is not permission: the list decides. The web sign-in checks it before reading or
   writing any user, and again every time a session is renewed, so an address taken off the list stops renewing. The chat
   checks it on every message. Joining a team, each renewal of an outside assistant's connector grant, and issuing the
   token a voice call uses check it too. There is no shared gate, so each new door has to add its own check.
4. **A locked person is refused everywhere.** A locked account is refused even when the list would let it in, with a
   fixed reply in chat and a plain "locked" page on the web (see [account security](../account_security/README.md)).
5. **Existing person, new identity.** A sign-in with a Google identity that is not yet known first looks for an existing
   person with the same verified email, and attaches the identity to them instead of making a second person. A person
   can also link a Google identity later from the Cabinet, and a platform identity from the Cabinet, each only if it is
   not already bound to someone else.
6. **Team invitations.** Only an account owner can create an invitation, and it names the email of the person it is for.
   The code is shown once and only a digest is stored. Opening the invitation link shows a confirmation page and redeems
   nothing. Only pressing the button does. The redeemer must be the named person, still on the access list, and
   not already a member. Redemption claims the code, writes the role, moves the person's account and marks the code
   complete. If it fails halfway, the same person can try again for a while, and a completed code is never usable again.
   Creating one checks the address first: it must look like an email address, it must already be on the access list
   (an invitation never adds anyone to the list; that stays with the administration area), and the owner must not
   already hold an active invitation for it. The owner's list shows each invitation's email, role and state (active,
   accepted or expired). An unused invitation can be revoked, which deletes it so its code stops working at once, or
   regenerated, which replaces it with a new code for the same email and role and a fresh expiry; an accepted one
   cannot be touched. A finished invitation leaves the list seven days after it was accepted or expired, and storage
   drops the record shortly after that.
7. **Roles.** An account member is an owner, a member or a viewer. The owner may invite. Role and tier shown in a session
   come from the stored account at each sign-in and renewal, never from an older token.
8. **Strangers are slowed at the open doors.** The doors anyone can knock on before proving who they are (the sign-in
   steps, registering an outside assistant, its token exchange, the one-time and file links, the invitation and consent
   pages) each allow a client address a short burst and then a few calls a minute; past that the answer is "too many
   requests, try again in a moment". Provider callbacks, signed-in calls and plain pages are never slowed. The count is
   kept in each running copy of the service, not shared between copies.
9. **The system owner is a different thing.** The one identity that may open the owner-only administration area is not an
   account role. Being the owner of an account grants nothing there.

## Principles and what must never break

- **Whoever the door, the same person.** A second way in must resolve to the existing user and account, never create a
  parallel one.
- **The access list, not the identity provider, decides who enters.** And it is checked again whenever access is renewed,
  so revoking an address has a bounded delay and no more.
- **Every entry point checks for itself.** There is deliberately no central gate that could be bypassed by a new route.
  The cost is discipline: a new door adds the list check and the lock check, and a test lists the doors.
- **Chat can never create an account.** Registration is a deliberate web act by a listed person.
- **An invitation is for a named person and redeemed by an explicit act.** Following a link must never change who a
  person belongs to.
- **Writes to a person after reading are field by field.** A whole-record rewrite from an older copy would undo a lock or
  a language change made in the meantime.
- **Joining a team moves the person; it does not move their old data.** What they owned in their previous account stays
  there.
- **Errors do not leak.** A refusal says what is safe to say; ids, emails and provider details go to the log only.
- **One person's connection is never served to another.** See [connected accounts](../connected_accounts/README.md).

## Decisions behind it

- [Whitelist gate on sign-in](../../04_solution_strategy/decisions/cabinet_oauth_whitelist_gate.md): why the list, not
  Google, decides, and why renewal re-checks it.
- [Cabinet device sessions](../../10_rfcs/CABINET_DEVICE_SESSIONS_RFC.md): the sign-in as a revocable session and the
  account lock.
- [Team invite lifecycle](../../04_solution_strategy/decisions/team_invite_lifecycle.md): why revoking deletes, why an
  address off the access list is refused rather than added, and how long finished invitations are kept.
- [Link platform identity under a transaction](../../04_solution_strategy/decisions/link_platform_identity_transaction_toctou.md):
  what binding a platform identity protects against, and what it still does not.
- [Per-client limit on public routes](../../04_solution_strategy/decisions/public_route_rate_limit.md): why the open
  doors are limited in memory per client address, and why not at a load balancer or in a shared counter.
- [Configuration override hierarchy](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): where account-level settings
  live.

## Where to start reading

- `src/services/authentication_service.py`: web sign-in, registration, renewal.
- `src/services/iam_service.py`: chat authorization.
- `src/services/invite_code_service.py`: creating and redeeming invitations.
- `src/adapters/firestore_user_repo.py`: users and platform identities.
- `src/adapters/firestore_whitelist_repo.py`: the access list.
- `src/composition/identity_setup.py`: how it is all wired.
