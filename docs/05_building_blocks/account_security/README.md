<!-- human-doc
about:
  src/services/device_session_service.py
  src/services/passkey_service.py
  src/services/native_sign_in_service.py
  src/services/facts_pin_service.py
  src/services/account_lock_service.py
  src/services/inactive_user_check.py
  src/services/channel_link_service.py
  src/services/session_service.py
  src/domain/device_session*.py
  src/domain/device_label.py
  src/domain/device_line.py
  src/domain/screen_model.py
  src/domain/sign_in_place.py
  src/handlers/device_list_text.py
  src/ports/geo_locator_port.py
  src/adapters/maxmind/
  src/services/geo_database_refresh_task.py
  src/composition/geoip_setup.py
  src/domain/native_handoff.py
  src/domain/passkey*.py
  src/domain/facts_pin*.py
  src/domain/safe_redirect.py
  src/adapters/firestore_device_session_repo.py
  src/adapters/firestore_facts_pin_repo.py
  src/adapters/webauthn_signer_verifier.py
  src/adapters/app_key_signer_verifier.py
  src/web/oauth_app.py
  src/web/device_auth_app.py
  src/web/facts_pin_app.py
  src/web/cabinet_auth.py
  src/config/auth.py
-->
# Account security

## What it is for

This block keeps the right person in and the wrong person out, after identity has been established. It covers how a
person signs in on the web and how that sign-in is remembered, what happens when a phone is lost, how the most sensitive
part of the Cabinet (the facts) is locked behind an optional PIN, how a person can lock their whole account in an
emergency, and the rule that a locked person is refused at every door.

Who may be in the system at all is [identity and access](../identity_and_access/README.md). How secrets are stored is
[secrets at rest](../secrets_at_rest/README.md). Connecting outside accounts is
[connected accounts](../connected_accounts/README.md).

## How it fits

The web side of the system, which is the Cabinet, the voice call page and the page where an outside assistant is
authorized, all rely on one sign-in and one session check. The chat platforms do not use web sessions. They identify the
person by their platform account, so account security reaches them through two things only: the account lock, and the
fresh proof required to link a new chat account.

The block sits between identity and everything that serves data. Identity says who a person is. This block says whether
the current visitor is really that person right now, and it can take that away at once.

## How it works

**Signing in.**
1. The sign-in page offers a passkey first (Face ID or a device lock) and Google second. A person with an invitation, or
   a browser without passkey support, goes straight to Google. Any failure of the passkey path falls back to Google.
2. Google is the root of trust and the way a passkey is first enrolled. After a Google sign-in the person is offered to
   add a passkey so the next entry is quick.
3. Before any person is read or created, the access list is checked. A person not on it gets a plain refusal and no
   session. A locked person gets the "locked" page and no session.
4. A successful sign-in starts a device session. It is a server-side record, with a label such as "iPhone" or "Mac",
   that can be revoked. The browser holds two cookies for it: a short-lived access token and a longer-lived renewal
   secret. A third cookie names the browser itself: a random value set at the first sign-in in that browser, kept for
   about 400 days and reused by every later sign-in there. A new sign-in ends the earlier sessions of the same browser
   at once, with no notice, and nothing else: two Macs of the same model are two browsers with two cookies, so both
   stay signed in. Only a digest of that cookie is stored. The iPhone app's install plays the same part for the app
   once its key exists; the app's first sign-in, which has no key yet, ends nothing.
   Each session also keeps the town and country the sign-in came from, worked out on our own server from a local copy
   of a free city database (GeoLite, by MaxMind) and named in the person's language. The internet address it was worked
   out from is not kept or logged, and a sign-in never waits on it or fails because of it.

The iPhone call app signs in once with Google too. It opens a system browser sheet, the same whitelist and account
lock apply there, and the sheet hands the app a one-time code that only the app's own secret can redeem within a
minute. The code travels to an address on the service's own site that the phone gives only to the real app, never to
another app pretending to be it; if that address is opened in an ordinary browser, the code is destroyed and the page
says to open the app. The app then becomes one more device session, with the label "iPhone — Lelik app", and the
person gets the usual new-sign-in notice.

**Staying signed in.**
5. A page renews its access quietly before login is ever shown. The renewal secret rotates on each use. If an older
   secret is ever presented again, someone has a copy, so the whole session is revoked. A second tab renewing at the same
   moment is tolerated. A device that stays silent for long enough, or that has been signed in for too long in total,
   must sign in again, whatever its activity.
6. Every renewal re-reads the stored person and account. It re-checks the access list and the lock. Role and tier are
   taken fresh from storage, never from the old token. Removing an address from the list or locking an account stops the
   next renewal.
7. Every route that asks "who is signed in" goes through one reader of the session, and that reader also asks whether
   the session record is still live. A revoked session is refused soon after, on every route.

**When a phone is lost.**
8. The Cabinet lists the live devices, two plain lines each. The first names the device and the app on it
   ("iPhone · Safari", "Mac · Chrome", "iPhone · Lelik app"); where the screen's size matches an Apple model the device
   is that model ("MacBook Pro 14″ · Chrome"), and a Mac of no listed size shows its screen size. The second tells two
   devices of one model apart: where it signed in, the day it signed in and when it was last active ("Springfield,
   Portugal · signed in Dec 3 · active 2 h ago"); a part that is not known is left out, and the way it signed in is not
   shown. A "This device" mark sits on the session the person is looking from. Nothing the browser sent is shown as
   text: the sign-in only picks words from a fixed list, the model only from a fixed table of screen sizes (the page
   sends four numbers once, and the server keeps only the model it maps them to), and a device or app it cannot name
   reads "Unknown device" or "Browser". The line under the list credits the city database, as its licence asks. The
   same lines can be asked for in chat, most recently active first, and says that a single session is ended in the
   Cabinet. A session nobody has used for 14 days counts as ended: the list ends it and leaves it out, and it cannot be
   renewed. A browser that lost its cookie leaves such a session behind, and this is how it goes. In the Cabinet a person can sign one out, sign out
   all others, or sign out all. Signing out everything is also one chat message away: the chat command that ends all sessions revokes every
   session, every passkey and any pending PIN reset, and cuts the outside-assistant grants as well. A checklist of what else to do (remove the phone from the Apple
   or Google account, end the chat apps) is shown at the same place.
9. A sign-in from a browser the person never signed in from before sends one notice to the person's chat. It names
   the device and the place ("New sign-in: Mac · Chrome, Springfield, Portugal, just now") and points to the chat
   command that signs out everywhere. This holds
   whether the sign-in was Google or a passkey (a passkey can travel to a new device with the person's Apple or Google
   account). A known browser, the replacement of its old session and a sign-in of the app with its key send nothing;
   the app's first sign-in with Google is announced, as there is no install to recognise yet. Removing a row from the
   devices list or signing out everywhere makes every browser whose session had already ended, or was ended by it,
   count as new again, so each one's next sign-in is announced once more.
10. Adding or removing a passkey, once the person has one, needs a recent proof on the current session, either a passkey
    assertion or a Google sign-in. Linking a new Slack, Telegram or phone identity needs the same recent proof, even for
    a person with no passkey, and also an unlocked facts area if a PIN exists. Each link sends a chat notice. Unlinking
    needs none of this, since it only narrows reach.

**The facts PIN and the account lock.**
11. A person may set a PIN together with a second code, the duress code. Without a PIN, nothing is locked and nothing
    can lock the person through it. With one, the facts routes of the Cabinet answer "locked" until the PIN is entered on
    that session, and the unlock lasts a short while, ending also when the tab is left.
12. The duress code, in the Cabinet or in chat, and a run of wrong PIN entries both lock the whole account. A locked
    account is refused by sign-in, renewal, every chat message, every background task, every notification, voice calls,
    the drive indexer and the outside-assistant connector. All sessions and grants are revoked, a notice goes to the
    person's primary and last active chat channels, and the bot says plainly that the account is locked. No data is
    deleted.
13. The system owner can unlock another person from the administration area (see
    [configuration hierarchy](../configuration_hierarchy/README.md)). That also resets the wrong-attempt counter.
    Sessions stay revoked, so the person signs in again. A locked person cannot unlock themselves, and the owner can
    neither lock nor unlock his own account from the area.
14. The PIN is never stored, only a keyed digest of it, and it is never logged, echoed or shown in an answer. A wrong
    code is answered with how many attempts are left, never with an authentication error that a client might retry.

**The iPhone app key.**
15. The iPhone app proves a call start with a key of its own, held in the phone and unlocked by one Face ID of the
    current Face ID set, never by the passcode. The key is a pair of two different kinds, one of the established kind
    and one built to withstand future quantum computers; every proof needs both, so the key holds while either does. It is registered once, right after the app's first Google sign-in, and is
    listed in Settings with the passkeys and removed the same way. It also signs the app back in without Google. A new
    key from the same app install replaces that install's older ones, and nobody else's. The chat command that ends all
    sessions ends the app keys too. The app's session starts a call only after that Face ID, and a signature made for
    one step, one session or one kind of key never passes another.
16. The app holds a second key pair of the same make, the capture key, for voice notes. It can do one thing: sign the
    upload of a recorded note. It cannot sign in, start a call or open the Cabinet, so a stolen session cannot upload
    notes, and a stolen capture key cannot do anything else. It is registered from the app after a fresh Face ID, listed in Settings as the
    iPhone capture key, replaced by the same install's next one (never touching the app key), and ended by the chat
    command that ends all sessions.

## Principles and what must never break

- **A session is a server-side record, so it can be killed.** A signed token alone cannot be revoked, and a stolen phone
  must be stoppable.
- **Passkeys are the fast way back in, not the only way.** Google remains the recovery path. A passkey is bound to the
  host that serves the sign-in, so moving the sign-in to another domain makes every passkey useless.
- **Each client proves a call start with its own kind of key.** A web session needs a passkey assertion when the person
  has one; an app session always needs the app key. Neither answers on the other's routes.
- **Every sign-in and renewal asks the stored truth.** The old token only names the person and the session.
- **One reader of the session.** A route that reads the cookie by itself would skip the revocation check. A test fails on
  such a route.
- **Every redirect target is checked.** A return address is accepted only as a path on this site, whether it comes from
  a query or a cookie.
- **The sign-in state is tied to the browser.** The check that the answer from Google belongs to this browser's request
  must pass before anything is exchanged.
- **A new entry point adds the lock check.** The stored user is read fresh each time, never from a cache that could keep a
  locked person served. A test lists the entry points and fails on one that is not classified.
- **A change that widens reach needs a fresh proof.** Linking a chat account or adding a passkey is how an intruder who
  has stolen a session would make the theft permanent.
- **Short codes are never the secret.** A short human-typed PIN can be guessed whatever the hash, so the real protection is the
  attempt limit and the lock, not the hashing.
- **No concealment.** A locked person is told they are locked.
- **The system refuses unsafe configuration at startup.** A weak session secret, a development placeholder in the cloud
  or a local redirect address stops the service from starting.
- **A session that could not reach the server is not an ended session.** The page ends a session only when the server
  says so, never because the network dropped.

## Decisions behind it

- [Cabinet device sessions, a facts PIN and the account lock](../../10_rfcs/CABINET_DEVICE_SESSIONS_RFC.md): the whole
  design and its threat model.
- [Session lifetimes](../../04_solution_strategy/decisions/cabinet_device_session_lifetimes.md): why the lifetimes
  deliberately differ from the strict standards, and what makes up for it.
- [Sign-in place from a local GeoLite database](../../04_solution_strategy/decisions/signin_location_geolite.md): why the
  town and country are looked up on our own server, and how the database's licence duties are met.
- [Whitelist gate on sign-in](../../04_solution_strategy/decisions/cabinet_oauth_whitelist_gate.md).
- [Platform identity linking under a transaction](../../04_solution_strategy/decisions/link_platform_identity_transaction_toctou.md).
- [Configuration override hierarchy](../../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): the owner's unlock.

## Where to start reading

- `src/web/oauth_app.py`: the sign-in, callback, renewal and sign-out routes.
- `src/services/device_session_service.py`: starting, rotating and revoking a session.
- `src/web/cabinet_auth.py`: the one session reader and the route guard.
- `src/web/device_auth_app.py`: passkey routes and the devices list.
- `src/domain/device_line.py` and `src/handlers/device_list_text.py`: the plain line of a session, in the Cabinet and in `$devices`.
- `src/domain/screen_model.py`: the table of Apple screen sizes behind the model shown on line 1.
- `src/adapters/maxmind/maxmind_geo_adapter.py`: the sign-in place lookup; `src/services/geo_database_refresh_task.py`
  its weekly database refresh.
- `src/services/facts_pin_service.py` and `src/services/account_lock_service.py`: the PIN, the duress code and the lock.
- `src/services/channel_link_service.py`: the fresh proof for linking a chat account.
- `src/services/inactive_user_check.py`: the check each entry point uses.
