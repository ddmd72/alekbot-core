<!-- living-doc
covers:
  src/web/main_service_routes.py
  src/web/landing_app.py
  src/web/static/landing.html
  src/web/static/alek-logo.png
  src/web/static/alek.jpg
  src/web/static/og.png
-->
# API Reference

The HTTP surface of the services, by route family: which module serves it, who may call it, what is public. None of it
is a public API: callers are the Cabinet, the chat platforms, Google Cloud (Cloud Tasks, Scheduler), Twilio, Microsoft
Graph and the claude.ai connectors. There is no version prefix; a breaking change ships with the deploy.

**Where the exact list lives.** The route list of the main service's Quart app is the sorted file
`tests/unit/main_boots_offline_url_map.txt`; the MCP ASGI paths served before Quart are pinned in `MCP_DISPATCHED` of the probe below. `tests/unit/web/test_every_route_refuses_anonymous.py` builds every
blueprint with its real gate, sends each route without credentials and asserts a refusal and that nothing behind the
gate was touched; a route that is anonymous by design is listed in its `PUBLIC` set. A new route is pinned in both
(`src/web/CLAUDE.md`). This page groups routes by family and module; the route module holds exact paths, bodies and status codes.

## Auth kinds

| Kind | What it is | Refusal |
|---|---|---|
| JWT | Cabinet device session: `__Host-access` HttpOnly cookie (web UI) or `Authorization: Bearer`, checked by the one verifier (`src/web/cabinet_auth.py::CabinetSessionVerifier`: the JWT with its `sid`, then the session record) through `make_auth_required`, shared by every Cabinet blueprint | 401 |
| account owner | JWT whose `role` claim is `owner` (invite codes) | 403 |
| docs owner | The one user id configured as `DOCS_OWNER_USER_ID` (`src/web/user_cabinet_app.py`, `owner_only`) | 404 on every failure, so the page looks absent |
| OIDC | Google-signed ID token of an allowed service account (`src/web/worker_oidc_verifier.py::build_oidc_gate`; `decisions/worker_oidc_and_docx_sandbox.md`) | 401 |
| signature | Slack (`src/adapters/slack/signature.py`), Telegram secret-token header, Twilio (`src/web/twilio_signature_verifier.py`) | 401 / 403 |
| capability | The id or token in the URL is the credential | a refusal that reveals nothing more where the module says so (`/d`, `GET /geo`); `/f` and `/s` answer with different bodies, and `/f` also 403 for a gated link opened by another user |

A login starts a device session: a 15-minute access JWT and a rotating refresh secret; `/auth/refresh` renews it until
14 days without use or 30 days after sign-in, and a revoked session is refused within 30 s
(`decisions/cabinet_device_session_lifetimes.md`).

## Main service (`main.py`)

| Family | Module | Auth |
|---|---|---|
| `/` landing, `/og.png`, `/alek.jpg`, `/robots.txt`, `/privacy`, `/terms` | `src/web/landing_app.py` | public. `/` redirects a holder of a valid login cookie to `/cabinet`; `robots.txt` allows only the exact root and the two legal pages; the legal pages are static HTML, `no-cache` |
| `GET /api/consents`, `POST /api/consents/<kind>` | `src/web/cabinet_consents.py` | Cabinet gate. Per kind (`terms`, `mail`, `drive`) the current version and the accepted one; the POST records `{version}` (409 when it is not the current one, 404 for an unknown kind) |
| `GET /api/user/export` | `src/web/user_cabinet_app.py` (`export_user_data`), `src/services/user_data_export_service.py` | Cabinet gate + `facts_unlock_required` (403 `facts_locked`). One streamed ZIP, `alek-export-<date>.zip` (`application/zip`, attachment, `no-store`): JSON/JSON-Lines files record by record (`utils/zip_stream.py`, zip64 entries, `manifest.json` last; a failed read aborts the transfer, no central directory). Files: `profile`, `settings`, `consents`, `manifest`, `memory/`, `conversations/`, `reminders`, `tasks/`, `skills/`, `workspace/files`, `uploads/files` (metadata only, via `UserFileListingPort`), `mail/`, `drive/`. Never exported: credentials and tokens, KMS fields, PIN digests, passkeys, device sessions, MCP clients, worker keys, one-time tokens, the account's `iam_policy`; derived stores (queues, counters, drive chunks, sync state) are skipped. Reads: `FirestoreUserDataExportSource`; wiring `composition/user_data_export_setup.py` |
| `POST /api/user/export/encrypted` | `src/web/user_cabinet_app.py` (`export_user_data_encrypted`), `src/utils/age_stream.py` (`age_encrypt`) | Cabinet gate + `facts_unlock_required`. JSON `{passphrase}`: shorter than `PASSPHRASE_MIN_LENGTH` (`src/domain/user_data_export.py`) 400 `weak_passphrase`, not a string 400 `bad_request`, not UTF-8 text 400 `bad_passphrase`; all answered before the stream. The same archive as `GET /api/user/export`, wrapped in the age v1 passphrase format (scrypt work factor 18, ChaCha20-Poly1305 in 64 KiB chunks), `alek-export-<date>.zip.age` (`application/octet-stream`, attachment, `no-store`). The passphrase is never stored or logged; the standard `age -d` opens the file |
| `POST /api/user/import/decrypt/open` | `src/web/user_cabinet_app.py` (`import_decrypt_open`), `src/utils/age_stream.py` (`age_open`) | Cabinet gate + `facts_unlock_required`. Multipart `passphrase` and `head` (the file's first bytes; over 16 KiB: 413 `too_large`). Answers `{payload_key (base64), payload_offset, chunk_size, sealed_chunk_size}`; a wrong passphrase, a damaged or non-age header: 400 `cannot_decrypt`. One scrypt run (up to 256 MiB), under a semaphore of 2 concurrent runs. Stateless |
| `POST /api/user/import/decrypt/chunks` | `src/web/user_cabinet_app.py` (`import_decrypt_chunks`), `src/utils/age_stream.py` (`age_decrypt_chunks`) | Cabinet gate + `facts_unlock_required`. Multipart `key` (base64, 32 bytes), `first_index` (decimal chunk counter), `final` (`0`/`1`) and `sealed` (whole sealed chunks; body over the import batch cap: 413 `too_large`). Answers the plaintext bytes (`application/octet-stream`, `no-store`); 400 `bad_request` for a malformed form, 400 `cannot_decrypt` when a chunk fails. The browser (`cabinet-age.js`) sends the file's last chunk alone first with `final=1`, so a truncated file is refused before anything is read. Stateless: the key comes with every call |
| `POST /api/user/import/batch` | `src/web/user_cabinet_app.py` (`import_user_data_batch`), `src/services/user_data_import_service.py` | Cabinet gate + `facts_unlock_required`; refuses a locked user; the memory parts (`facts`, `confirmed_people`, `profile_answers`) only for the account's owner (403 `owner_only`). JSON `{manifest, part, lines, state?, mapping?}` (body over 8 MiB or 500 lines: 413 `too_large`); the browser reads the archive (`cabinet-zip.js`, also a protected one through the two decrypt routes) and sends only the parts the owner chose: memory (never pre-selected: first `part: "confirmed_people"` and `part: "profile_answers"`, one line each, then `part: "facts"`, at most `IMPORT_FACTS_BATCH_LINES` records), mail index, indexing state and drive transcripts. For mail and transcripts the manifest must be an `alek-export` v1 of the same user and account (400 `bad_format` / `wrong_user` / `wrong_account`); for the memory parts any `alek-export` v1, also another account's (the account and the creating user rewritten to the caller's, ids kept). The people list and the profile answers: whole, create-only under the caller's account when it has none (`create_absent` on each port), else `present`; a record that is not the archive account's document is `invalid`. Facts: create-only by id (`FactRepository.stored_account_ids`, `create_absent`); an id stored under another account and a user-private fact of another member are skipped; vectors in the archive are ignored and computed again in the request, one embedding call per batch (a failure: 503 `embedding_unavailable`, nothing written, the batch can be sent again); the biographical cache is refreshed after a batch that created a fact. Mail only while a Gmail with an archived address is connected and no window is open, create-only (`MailIndexRestorePort`); cursors only with no state; a transcript only for a connected ACTIVE drive of the manifest, with no window, and only where the store has none. Answer counts `imported`, `present`, `invalid` and the reasons a part was left out. Stateless between batches |
| `GET`/`POST /api/user/invite-codes`, `DELETE /api/user/invite-codes/<invite_id>`, `POST /api/user/invite-codes/<invite_id>/regenerate` | `src/web/user_cabinet_app.py`, `src/services/invite_code_service.py` | Cabinet gate; create, revoke and regenerate are account-owner only (403). Create `{email, role?}` answers 201 `{code, hint, type, id, email, role, expires_at}` (the code only here) or 400 `invalid_email` / `email_not_whitelisted`, 409 `invite_exists`; the list holds the caller's own team invites in the account, each `{id, email, role, hint, status, created_at, expires_at, used_at}` (`status` `active`/`accepted`/`expired`; a finished invite drops out 7 days after it was accepted or expired). Revoke deletes an unused invite of the caller (204, else 404); regenerate replaces one with a new code for the same email and role (201 as create, 404, or a create refusal). `id` is the record's doc id, which cannot redeem the code (`decisions/team_invite_lifecycle.md`) |
| `/health`, `/favicon.ico`, `/worker` | `src/web/main_service_routes.py` | `/worker` OIDC; the others public |
| `/auth/*` sign-in and connect | `src/web/oauth_app.py` | see below |
| `/cabinet`, `/cabinet/help/workers`, `/cabinet/help/guide`, `/cabinet/help/guide/content`, `/join`, `/cabinet/docs`, `/api/user/*`, `/api/gmail/*`, `/api/tasks/*`, `/api/drive/*`, `/api/connectors`, `/api/external-workers*` | `src/web/user_cabinet_app.py` | JWT on every `/api/*` route; `/cabinet`, `/cabinet/help/workers` and `/cabinet/help/guide` (static help pages; `/cabinet/help/guide/content?lang=` is their JSON, the user guide in `uk`/`en`/`fr`/`es`, English for any other value), and `/join` are not gated (the SPA calls the API with its cookie; `/join` consumes the invite when the cookie is valid, else redirects to sign-in); `/cabinet/docs` is docs owner |
| `/external-tasks/v1/tasks`, `/claim`, `/tasks/<task_id>/renew`, `/result`, `/release`, `/fail`, `GET /tasks/<task_id>/files/<n>` | `src/web/external_task_api.py` | worker key in `Authorization: Bearer` (not the Cabinet cookie, not OAuth); one `401` for a missing, malformed, unknown or revoked key; `403` locked, flag off, not whitelisted or revoked worker; per-worker and `401` rate limits answer `429` with `Retry-After` (`EXTERNAL_TASK_QUEUE_RFC.md` §5.5). A claim of a task with files adds `files` (number, name, mime, size; no key for a task without files). The file route takes the lease id in `X-Lease-Id` and answers `{code, task_id, file, name, mime, size, url, expires_in}`: a signed GET link valid `FILE_LINK_TTL_S`, fresh per call (§5.12); `400` without the header, `404 not_found` for another worker's, a held, a final or a missing task, `409 stale_lease` / `lease_expired`, `404 no_such_file`, `410 file_gone`, `503 link_unavailable` (ask again). Registered only when the task queue exists |
| `POST /voice-notes/v1/notes` | `src/web/voice_notes_api.py`, `src/services/voice_note_intake_service.py` | the capture key's two signatures (P-256 and ML-DSA-65) over the note id, the body hash and the sealing time; no cookie, outside `/api/`. Headers `X-Alek-Key-Id`, `X-Alek-Note-Id`, `X-Alek-Sealed-At`, `X-Alek-Signature`, `X-Alek-Mldsa-Signature`; body the sealed note (at most `MAX_UPLOAD_BYTES`, 15,448,576 bytes: 5 minutes at 24 kHz plus 1 MiB; `Content-Length` required). the key is looked up before the body is read (`401` without buffering it). `200` accepted or duplicate; `400` malformed or stale; `401` unknown or revoked key; `403` locked account; `410 key_retired` (the note's header names a KMS key version other than the configured one, nothing stored); `409` note id with another body; `411`, `413`, `422` bad signature, `429` with `Retry-After`, `501` not configured, `503` unavailable |
| `GET /api/voice-notes/key`, `POST /api/voice-notes/report` | `src/web/voice_notes_api.py` | Cabinet gate, an app session (a browser session is `400 wrong_client`). The key: `{key_version, kem, public_key}`, cacheable for a day; the report: the phone's delivery diagnostics, at most 200 events, logged as one line; `501` without the feature |
| `GET /api/user/inbox`, `POST /api/user/inbox/process`, `POST /api/user/inbox/<item_id>/retry` | `src/web/cabinet_owner_inbox.py` | Cabinet gate + `facts_unlock_required`; `501` without the inbox. The list: `{"notes": [{item_id, type_id, status (`new`, `processing`, `handed`, `failed`), occurred_at, received_at, status_at, lines, schedule, next_run_at, failed_step}]}`, newest recording first; a discarded or expired note is not listed. Process: body `{"type"}`, queues the run `$inbox` queues, `200 {"status": "started"}` or `{"status": "nothing"}`, `400` (`body`, `type`), `503 not_started`. Retry: no body, `200 {"status": "retried"}`, `409 stale`, `403 other_user`, `404 not_found`. There is no decide route (`VOICE_NOTES_RFC.md` §9.8) |
| `GET /api/user/inbox/connections`, `POST /api/user/inbox/connections`, `DELETE /api/user/inbox/connections/<grant_id>` | `src/web/cabinet_inbox_connections.py` | Cabinet gate; the mint also `facts_unlock_required` (`403 facts_locked`), the list and the revoke not (settings, as the memory inbox's apps). The list: `{"connections": [...]}`, the user's live intake grants (`{kind: "oauth", grant_id, client_name, box, box_name, granted_at, last_active}`) then their inbox keys (`{kind: "key", grant_id (the key's connection id), label, box, box_name, granted_at (created), last_active (last used)}`), oldest first within each kind (`box` the item type id, `box_name` its name in the owner's UI language); with the key service also `key_boxes: [{box, box_name}]`, the boxes a key may be minted for. Mint: body `{box, label}`, `201 {key, grant_id, label, box, box_name}` (the raw key in this one answer only), `400` `box_not_allowed` / `label_invalid` / `invalid_body`, `501 not_available` without the key service. Revoke (either kind; a key is deleted, scoped to the caller's user and account): `200 {"revoked": true}`, `404 not_found` unless it is one of the caller's own live grants or keys; its next `send` is refused. A failure answers `500` with a fixed body |
| `GET /api/user/inbox/schedules`, `PUT /api/user/inbox/schedules/<box>` | `src/web/cabinet_inbox_schedules.py`, `src/services/inbox_schedule_settings_service.py` | Cabinet gate, no facts PIN (settings). The list: `{"boxes": [{box, name, schedule, run_times, interval_days, quiet_hours}]}`, one per box this process serves in registration order, the schedule that applies to the caller now and the box's name in the owner's UI language. The write: body one schedule's whole state (`schedule` and that schedule's own fields; `quiet_hours` is one value for every box), stored at the caller's USER level of the per-type inbox families; `200` the box's new state, `400` `body` / `schedule` / `field` / `run_times` / `interval_days` / `quiet_hours`, `404 not_found` (a box not served, or no profile), `409 stale`; `501` without the inbox |
| `POST /api/user/capture-key/register/options`, `/verify` | `src/web/device_auth_app.py` | Cabinet gate, an app session; the app key's ceremony for the capture key (own cookie), `201 {passkey, key_id}`; needs a fresh app-key step-up on the session (`400 passkey_required` otherwise) |
| `/cabinet/call*` pages, `/api/voice/web-call*`, `/api/voice/ui-language`, `/api/voice/call-text/file` | `src/web/voice_web_call_app.py` | call pages and their manifests and icons are public static HTML; every `/api/voice/*` route is JWT |
| `/voice/auth`, `/voice/inbound-status`, `/voice/answer`, `/voice/status` | `src/web/voice_webhook_app.py` | Twilio signature (403) |
| `/voice/session-config`, `/voice/submit-transcript`, `/voice/delegate`, `/voice/delegate/abandon`, `/voice/relay-warmup` | `src/web/voice_control_plane_app.py` | OIDC: the voice relay's control plane |
| `/slack/events`, `/slack/interactivity`, `/slack/commands` (slash commands, queued, empty 200) | `src/adapters/slack/http_adapter.py` | Slack signature, checked on the raw capped body before it is parsed |
| `/telegram/webhook` | `src/adapters/telegram/webhook_adapter.py` | secret-token header |
| `/webhook/microsoft-tasks/<user_id>` | `src/web/microsoft_tasks_webhook.py` | `clientState` plus a subscription stored for that user |
| `/f/<token>`, `/f/<token>/raw` | `src/web/file_access_app.py` | capability token; a gated token also needs the Cabinet cookie of the file's owner |
| `/s/<code>` | `src/web/short_link_app.py` | capability; redirects to the target URL |
| `/d/<link_id>` | `src/web/drive_link_app.py` | capability; one-time drive download link |
| `/geo/<link_id>` | `src/web/geo_mark_app.py` | one-time link id (`GEO_MARKS_RFC`) |
| `/mcp/consent` | `src/web/mcp_consent_app.py` | Cabinet cookie; anonymous is sent to `/auth/login` |
| `/mcp`, `/drive-mcp`, `/tasks-mcp`, `/memory-inbox-mcp`, `/inbox-mcp`, `/authorize`, `/token`, `/register`, `/revoke`, `/.well-known/oauth-*` | `src/web/mcp_dispatcher.py` to the `mcp` SDK apps | `/mcp` and `/drive-mcp` take a bearer token; `/tasks-mcp` (the external task queue's worker tools, `src/composition/tasks_mcp_setup.py`) takes a worker key as its bearer and answers 401 to anything else; `/memory-inbox-mcp` (`src/composition/memory_inbox_mcp_setup.py`, scope `memory_submit`) and `/inbox-mcp` (the owner inbox's intake, `src/composition/inbox_intake_mcp_setup.py`, scope `inbox_put`: one write-only tool, `send` (envelopes of text and/or attachments); the box is bound to the grant at consent, or to the inbox key, `alekik_…`, minted in the Cabinet) take an OAuth access token of their own audience (the intake also an inbox key) and answer 401 to anything else; each answers 404 when its app is not built; `/authorize`, `/token`, `/register`, `/revoke` are the OAuth protocol endpoints; `/.well-known/oauth-*` is public by design (`MCP_PUBLIC` in the probe); see `docs/05_building_blocks/remote_mcp_server/README.md` |

Sign-in (`src/web/oauth_app.py`): `/auth/login` and `/auth/callback` are public (the callback is protected by its OAuth
state cookie and applies the whitelist gate, `decisions/cabinet_oauth_whitelist_gate.md`); `/auth/refresh` takes the
sid from the access cookie (expired accepted), re-checks the user and the whitelist and presents the `__Host-refresh`
secret (rotate / grace / replay → revoked); `/auth/logout` revokes the session; `/auth/me` (with `expires_at`) and
`/auth/link-oauth` need a live session;
`/auth/connect/<kind>` starts an integration connect (the kinds are the offered entries of `src/composition/connector_registry.py`; an unknown or not offered kind 404, a kind with no
OAuth client on this deployment 501) and `/auth/connect/callback` is the one callback of every integration, its flow
stored server-side (`docs/10_rfcs/MULTI_DRIVE_RFC.md` §5.2).

## Other services

| Service | Entry | Routes | Auth |
|---|---|---|---|
| Drive indexer | `indexer_main.py`, `src/web/indexer_worker_app.py` | `POST /worker` (`drive_sync` only, a payload without `connection_id` is refused), `GET /health` | OIDC with its own audiences (`indexer_audiences`); the service also runs with `--ingress=internal` (comment in `src/web/indexer_worker_app.py`) |
| Sandbox render service | `sandbox_main.py`, `src/web/sandbox_app.py` | `POST /v1/<op>`, `GET /health` | OIDC; `src/web/sandbox_caller_gate.py::SandboxCallerGate` lets each caller email use only the op prefixes it is configured for (403 otherwise) |
| Voice relay | `relay_main.py` | WebSocket: Twilio media streams, `/sfu/*` legs, `/ctl` control socket; plain HTTP gets 200 for health | not Quart; a phone call's ticket is minted by `/voice/auth`, a web call's by `/api/voice/web-call`; `/voice/session-config` only redeems them |

## Traps

- **`/worker` is not reachable unauthenticated.** A plain `curl` against a live service returns 401; manual triggers are
  in `CLAUDE.md` (Manual Triggers). Locally, with no OIDC identity and `K_SERVICE` unset, the gate is open; on Cloud
  Run an empty identity set refuses every call.
- **A task for a locked user is acknowledged, never run.** Both `/worker` routes answer 200 `{"skipped": "user_inactive"}`
  for a payload naming (`user_id`, or `context.user_id`) a user whose stored profile is inactive
  (`CABINET_DEVICE_SESSIONS_RFC.md` §7.8); so do `/voice/session-config` and `/voice/delegate` with 403.
- **The main Quart app has no static folder.** `/static/*` returns 404; an asset gets an explicit route (the call pages
  and the landing do this).
- **`/health` is registered twice** (the Cabinet's and `main_service_routes`); the Cabinet's shadows the other
  (`tests/unit/main_boots_offline_url_map.txt`, first comment line).
- **Logout revokes the device session.** `POST /auth/logout` revokes the session named by the access cookie (expired
  accepted), then clears both cookies, so a token already issued for it is refused like any revoked session. A failed
  revocation still clears the cookies and answers 500; that record stays live until its idle end
  (`src/web/oauth_app.py::create_oauth_blueprint`, `logout`).
- **The landing page is one self-contained file** (`src/web/static/landing.html`): no external requests, numbers
  maintained by hand.
- **A hub-path trap in the dispatcher:** tasks and drive MCP paths are matched before the facts MCP's prefix match
  (`src/web/mcp_dispatcher.py::mcp_owner`); with the drive connector not built, `/drive-mcp` falls through to the Quart
  app and answers 404, and so does `/tasks-mcp` without a task queue or with its texts not loaded; `/memory-inbox-mcp` and `/inbox-mcp` likewise
  when their apps are not built. The intake path is matched before the facts prefix test (`mcp_owner` answers `intake`).
- **Facts are written over HTTP only from the Cabinet:** invalidation and `POST /api/user/facts/review-answers` (`src/services/fact_answer_service.py`); everything else is created and corrected through
  consolidation and `$memory save` (`docs/05_building_blocks/memory/README.md`).
