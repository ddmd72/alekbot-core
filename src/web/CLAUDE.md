# Web — traps

- **The main Quart app has no static folder:** `/static/*` 404s; a new asset gets an explicit route (see `voice_web_call_app.py`).
- **Every new route is pinned twice:** in `tests/unit/main_boots_offline_url_map.txt` (sorted; the offline-boot and
  Telegram-failure tests read it) and, if anonymous by design, in `PUBLIC` of `test_every_route_refuses_anonymous.py`.
  The boot tests are `slow`: a local run skips them, so a missing pin first shows up red in CI.
- **Who is signed in is asked of `CabinetSessionVerifier` only** (`cabinet_auth.py`): it checks the JWT's `sid` against
  the device-session record, so a route that reads the `__Host-access` cookie (or a Bearer token) and verifies it itself
  lets a revoked device in. `test_access_cookie_one_reader.py` fails the build on such a read. The access cookie outlives
  its 15-minute JWT on purpose: refresh and logout take the sid from the expired token
  (`decisions/cabinet_device_session_lifetimes.md`).
- **The passkey RP ID is the host of `OAUTH_REDIRECT_URI`** (`identity_setup.passkey_relying_party`): a passkey is
  bound to it, so moving the sign-in to another domain kills every passkey (users sign in with Google and enrol again).
- **A passkey ceremony route behind the gate never answers 401 to a refused assertion** (`device_auth_app.py`):
  `authFetch` answers a 401 by refreshing and re-sending, and the re-sent nonce is already spent. Those refusals are 400.
- **Sandbox hard stop:** remove the caller's `roles/run.invoker` binding on the render service; never empty
  `SANDBOX_RENDER_CALLERS_DEV` (an empty caller list refuses the new revision, the old one keeps serving).
- **Every redirect goes through `safe_return_path`** (`domain/safe_redirect.py`); never trust the `auth_next` cookie, a stored
  `return_path` or a `next` body field as it came.
- **`/auth/connect/*` identifies the user from the Cabinet session only** (`_session()` gives user and account); a connector
  credential is never saved under a guessed tenant.
- **Error bodies are fixed texts and details go to the log,** the Cabinet included; the only bodies that name a reason are the
  reminder due-time `ValueError`s, which come from the user's own input.
- **Cabinet reminders: POST snaps the due time to the rule (`first_occurrence`), PUT does not.**
- **A route whose collaborator was not given answers 501 on purpose;** a new route picks its answer and `main.py` passes the
  argument. A facts route takes `@facts_unlock_required`. Owner-only routes (`cabinet_owner.py`) answer 404, not 401. Fact and
  drive text is escaped (`escapeHtml`) before it is rendered.
- **Microsoft Tasks webhook:** `clientState` is one secret for every subscription and says nothing about whose notification it
  is; ownership comes only from `TaskSetupService.owns_subscription`; always answer 202.
- **`mcp_dispatcher._is_mcp_path` claims `/mcp` and `/mcp/` exactly:** `/mcp/consent` must reach Quart, so never widen it to a
  `/mcp/` prefix.
- **A web call's marker release is conditional on the marker still naming that call** (`voice_web_call_app`); a phone call is
  never replaced.
- **The Twilio signature covers the external URL, query included,** rebuilt from the public base (`_external_url`); no request
  header chooses the host. `/voice/delegate` runs its delegation under `asyncio.shield` because Quart cancels a handler when its
  client disconnects.
- **`geo.html` carries exactly one inline script:** `geo_mark_app.script_csp` hashes it (none raises `ValueError`). The page never
  calls the Permissions API (in-app browsers report `denied` while geolocation still works).
