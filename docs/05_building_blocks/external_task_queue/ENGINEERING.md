<!-- living-doc
audited: 2026-11-29
covers:
  src/domain/external_task.py
  src/domain/external_task_alert.py
  src/domain/external_task_entry.py
  src/domain/external_task_files.py
  src/domain/external_task_delivery.py
  src/domain/external_task_http.py
  src/domain/external_task_jobs.py
  src/domain/external_task_receipt.py
  src/domain/external_task_refusal.py
  src/domain/external_task_rules.py
  src/domain/external_task_text.py
  src/domain/external_task_texts.py
  src/domain/external_task_views.py
  src/domain/front_matter.py
  src/domain/external_worker.py
  src/domain/external_worker_key.py
  src/domain/external_worker_principal.py
  src/domain/wake_refusal.py
  src/domain/wake_target.py
  src/domain/wake_curl.py
  src/ports/external_task_store.py
  src/ports/external_worker_store.py
  src/ports/window_counter.py
  src/ports/outbound_webhook_port.py
  src/adapters/outbound_webhook/
  src/adapters/firestore_external_task_store.py
  src/adapters/firestore_external_worker_store.py
  src/adapters/firestore_window_counter.py
  src/services/external_task_service.py
  src/services/external_task_files.py
  src/services/external_task_wake_kit.py
  src/services/external_task_send_choice.py
  src/services/external_task_rate_limiter.py
  src/services/external_worker_user_gate.py
  src/infrastructure/external_task_tools.py
  src/agents/external_task_agent.py
  src/composition/external_task_setup.py
  src/composition/external_task_api_setup.py
  src/web/external_task_api.py
  src/web/cabinet_external_workers.py
  scripts/set_external_tasks_flag.py
  src/web/static/workers_help.html
-->
# External task queue (engineering map)

The human page for this block is [README.md](README.md) next to this file; this one is the technical map.

## Purpose

The hand-off from the bot to a worker the owner runs elsewhere (a script, a scheduled agent, an automation service). Smart,
through the task specialist, puts a free-text task into a per-user queue; a registered worker claims it, does the work
outside the bot and submits a text result; the bot stores the result as outside content and tells the owner in the chat
the task came from. The queue does not know what a task is about: the owner's skills decide when and to which worker
work is handed (`agent_skills_workspace`). It never runs the task, and a worker never talks to the owner directly.

Examples use the invented user Alex Doe, the worker labels `research` and `calendar-watch`, and the task "compare three
community-garden irrigation kits for Shelbyville".

## The whole path

```
 owner's chat turn ─┐                                      owner: receipt file (+ `$task send` / «Send» for a held task)
 voice call request ┤  (Lelik → Alek gateway → Router)
 reminder's run ────┴─► Smart ──intent──► ExternalTaskAgent ──create──► queue (held │ queued)
                                                                            │
                     wake ping {"event":"tasks_available"} ◄── wake task ◄──┤ (task became queued, worker idle)
                                    │                                       │
                                    ▼                                       │
          worker (key or OAuth grant) ── MCP /tasks-mcp or REST ──► list / claim / renew / submit / release / fail
                                                                            │
                                         submit / fail / expiry ──► external_task_deliver (Cloud Task)
                                                                            │
      workspace file references/ or projects/<slug>/external_tasks/… ◄───┤
                                                                            ▼
                                      system alert (+ the task's note) ──► Smart, background run in the origin channel
                                                                            ▼
                                                                    owner reads Smart's answer
```

## Task lifecycle

Statuses: `src/domain/external_task.py::ExternalTaskStatus`; every transition is one store transaction applying a pure
rule of `src/domain/external_task_rules.py`; timers are `external_task_timer` Cloud Tasks
(`docs/07_deployment/SCHEDULERS.md`). Limits are the named constants of `src/domain/external_task.py`.

| Status | Entered by | Leaves to | Timer |
|---|---|---|---|
| `held` | a create in a chat turn or at the owner's request in a voice call: a confirmation code returned once (stored as a keyed digest), `hold_until` = now + `HOLD_S` | `queued` by `$task send` or the «Send» button; `cancelled`; `expired` by the hold timer, silently (no alert) | hold |
| `queued` | a create in a reminder's run; a confirm; a release; a lease timer on a lapsed lease | `leased` by a claim; `cancelled`; `expired`; `failed` (`claim_loop`) | deadline (enqueued at the reminder create or at the confirm) |
| `leased` | a claim: a fresh lease id, `until` = now + `LEASE_S`; a renew extends it by `LEASE_S` while the lease is live, at most `MAX_RENEWALS_PER_TASK` times | `done` (submit), `failed` (fail), `queued` (release, lease timer), re-claimed when lapsed, `cancelled`, `expired` | lease (one per claim and per renewal) |
| `done` `failed` `cancelled` `expired` | final; `purge_after` = now + `RETENTION_S` | nothing: only the `delivery` fields still change | — |

- **Deadline.** `deadline_at` = `created_at` + `TASK_MAX_AGE_S` for every task (a held task's clock starts at its
  creation, not at the confirm). The deadline timer expires any non-final task; a claim that meets a candidate past its
  deadline expires it instead of leasing it. A timer further out than `TIMER_MAX_DELAY_S` re-enqueues itself.
- **Claim.** The worker's oldest `queued` task, else its oldest lapsed lease (lazy recovery of a lost lease timer). A
  candidate whose `claims` reached `MAX_CLAIMS_PER_TASK` fails with `claim_loop`; a release counts through the claim
  before it. A held task is invisible to every worker operation (`WORKER_VISIBLE_STATUSES`).
- **Worker precondition** for renew, submit, release, fail: status `leased` and the presented lease id. A lapsed lease
  nobody re-claimed still accepts a submit; a renew of a lapsed lease is `lease_expired`. A second submit of the same
  body (same sha256) is an idempotent replay; another body after `done` is `already_submitted`.
- **Caps.** `MAX_OPEN_TASKS_PER_USER` (held tasks count), `MAX_WORKERS_PER_USER`, `MAX_KEYS_PER_WORKER`.
- **Files** (`EXTERNAL_TASK_QUEUE_RFC.md` §5.12). A task may carry up to `MAX_FILES_PER_TASK` files,
  `TASK_FILES_MAX_BYTES` together. They are copied at create, before the record is written, and never change after; a
  held task's files are as invisible to workers as the task. The lease is the right to them: only the worker holding a
  live lease gets a link, and once the task is final the link answer is the missing task's. The copies are not deleted
  with the record: the media bucket's age rule deletes them (Traps).
- **Which end gets an alert.** `done` (on submit and on every replay, dedup `deliver:<task_id>`), `failed` (a worker's
  fail, `claim_loop`), `expired` by the deadline. A cancelled task and an expired hold get none.

## The three entries

`task_entry` (`src/domain/external_task_entry.py`) reads the entry from the run's context in code, never from a model:
`CHAT` on the owner's interactive turn, `VOICE` on the owner's request in a voice call (the Alek gateway's `run_origin`
`voice:ask_alek` or `voice:send_to_chat`, `src/domain/voice_errand.py`), `REMINDER` while one of the owner's reminders
runs (`run_origin` `background:execute_reminder`), otherwise none and no queue at all (Lelik's own `/voice/delegate`
included). `HELD_ENTRIES` (chat, voice) are the entries the service holds (decision record
`external_task_voice_entry.md`).

| | Chat turn (`TaskEntry.CHAT`) | Voice request (`TaskEntry.VOICE`) | Reminder's run (`TaskEntry.REMINDER`) |
|---|---|---|---|
| Created as | `held`, hold timer only | as a chat create | `queued`, deadline timer, a wake-up when due |
| Why | nothing leaves without the owner's confirmation, whatever the turn read | the same: the owner cannot read the task on the line | the owner approved the reminder when it was set |
| Owner sees | the receipt file `task-<id>.txt`, a literal line (worker, title, id), then the command `$task send <code>` as its own message; on Slack that message carries a «Send» button | the same file, line, command and button | nothing: a task queued inside a reminder run posts no receipt (`decisions/chat_carries_conversation_only.md`); no command, no button |
| Posted by | `ConversationHandler` after the answer | the create itself, the moment the task is stored, to the task's origin (the owner's primary chat, which Lelik puts in the context): the voice answer path drops delivery items and the relay may stop waiting | nobody; the create returns only the tool note |
| Model reads | a tool note with the task id and the hold; never the code | a tool note that the task waits for the owner's confirmation in the chat; never the code | a tool note that the task is queued |

Every receipt is posted once and never written to history. One function posts the notice and the command with its
button, falling back to the plain command (`post_task_receipt_to`, `src/services/user_notification_service.py`):
`ConversationHandler` calls it with the turn's channel, `UserNotificationService.post_task_receipt` (the voice create) with the resolved one. The notification service's button port is the one interactive-message router
built with the notifications (`src/composition/notification_setup.py`), the same the click path answers.

**The receipt** (`src/domain/external_task_receipt.py`) is a literal notice (`src/domain/literal_notice.py`): YAML front
matter with the title, the worker label and the note, each one double-quoted line (`src/domain/front_matter.py`, so no
note text can end the block or add a key), a `---` line, then the task text byte for byte. It is what leaves the system,
shown before it leaves. If the receipt cannot be posted, the command is not sent.

**The Send button.** On Slack (`SEND_BUTTON_PLATFORMS`) the command message is an interactive message of the shared
mechanism, posted in the receipt's thread when it has one: binding `external_task_send:<task_id>`, the option id is the
code. A press goes `POST /slack/interactivity` → `interactive_choice` task → `InteractiveChoiceService` (IAM read fresh:
an unknown or locked user stops there) → `ExternalTaskSendChoice`: the task must be the clicker's (`is_owner`; another
user's press does and shows nothing), then the command's own `confirm(user_id, code)`, and its answer replaces the
button (`send_refusal_reply`, shared with the command). Not found (a second press, already sent, a lapsed hold) removes
the button; unavailable (flag off, account locked) keeps it. `confirm` is one transaction on the hold, so no number of
presses sends a task twice. Telegram has the command only.

**The brief, word for word.** The create handler refuses a text that is not a part of the specialist's instruction after
whitespace is normalised (`ERROR_NOT_THE_BRIEF`): the brief is Smart's; the specialist picks the title and the worker
label only.

**Task files.** Smart names the owner's files by their file references in its instruction; the specialist passes them
in the optional `files` argument of `create_external_task`, and the handler refuses a reference that does not appear in
the instruction (`ERROR_FILE_NOT_NAMED`) before anything is read. `ExternalTaskFiles`
(`src/services/external_task_files.py`) resolves every reference with `FileConversionService.resolve_file(ref, user_id,
action="send")`, the bytes and refusals of sending the file to the owner's chat, an email attachment also through the
send's active-kind check; nothing is parsed. All of them are resolved before any is stored: one that does not resolve
refuses the whole create with one tool error naming it (`ERROR_FILE_UNRESOLVED`, with the resolver's own line when it
gave one), and the count and total caps refuse it too. Then each is copied once to the private media bucket at
`external_tasks/{user_id}/{task_id}/{n}-{name}` (the name made safe by `src/domain/external_task_files.py`: last path
segment, NFC, controls and reserved characters replaced, cut with the extension kept), and the record keeps each copy's
number, name, type, size and key. The receipt lists each file by name and size after the note (`file_<n>` lines of the
front matter), for every entry; the tool note tells the models which files the task carries.

## The note

A result returns hours later to a turn that has none of the conversation, so every task carries the bot's own return
instructions (decision record `external_task_confirmation_and_alerts.md`).

- **Who writes it.** Smart says what the owner asked and why, how to present the result and what comes next (the
  intent's capability line in `agent_manifest.py`); the specialist writes the required `note` argument of
  `create_external_task` from it. Capped at `NOTE_MAX_CHARS`, refused over it and never cut, normalised like every
  stored text; not checked against the instruction (it is the specialist's own text). Stored with the task's `entry`.
- **Where it is shown.** To the owner in the receipt's front matter, at creation, for every entry.
- **How the alert frames it.** A task with a note and an entry gets the alert framed like a fired reminder's
  (`src/domain/reminder_alert.py`): you handed this over earlier and wrote this note as your own instructions for now
  (per entry: the owner confirmed it with the brief, in a chat turn or in the chat after a voice request / was shown it
  as the reminder handed the task over); the note as plain lines; after a `---` line, what happened, the worker's file marked as data only, what the note may drive for
  this outcome (done: act on it; done without a file: what waits for a chat turn; no result: only what the outcome
  means for the owner's request), and the turn's limits (no task queue, no memory proposal).
- **Never to a worker.** No worker surface carries it: not `ClaimedTask`, not `WorkerTaskSummary`, not REST, not MCP.
- **Never in saved history.** The history pair keeps the code-made `alert_summary` and the alert rendered without the
  note (`notify(..., system_alert_history=...)`), because the consolidator reads a user-role line as the owner's words.
- A task stored before the note existed has `note` and `entry` None and gets the plain alert.

## Surfaces

**The specialist** (`src/agents/external_task_agent.py`, intent `work_with_external_tasks`,
`decisions/external_task_specialist.md`). Smart has no queue tool. It offers the internal intent only when
`task_entry` gives an entry, the Smart is the one that entry reaches first (no call chain on a chat turn or a
reminder's run; exactly `VOICE_CALL_CHAIN`, Lelik then the Alek gateway, in `agent_manifest.py`, on a voice request)
and the snapshot's resolved flag is on (`smart_response_agent.py`); Quick never sees it. The specialist repeats the gate
in code before any model call (an entry, the call chain of that entry exactly: itself alone, or `VOICE_CALL_CHAIN` then
itself; a service, a user; then the service's fresh flag and lock check) and answers a refusal with one code-written
line, so a nested Smart, a voice origin with another chain or the voice delegate naming the intent gets no model call. It
runs its own engine loop, delegates nothing, and its prompt carries no memory facts, directives or location; the
system prompt ends, after the cache boundary, with a `queue_state` block of worker labels. Its five tools
(`src/infrastructure/external_task_tools.py`): `create_external_task` (left out when no worker exists; the `worker`
enum is the labels), `list_external_tasks`, `get_external_task`, `cancel_external_task`, `list_external_workers`.
Its answer is composed by code from a record of every tool call (each result verbatim, then the model's short note,
then a line when the run was cut), so a run cut by its soft deadline, the turn cap or an exception after a chat create
still posts the receipt (a voice create has posted its own already, shielded from a cut while it posts); it answers
success whenever it got past the prompt build (no whole-run retry: it would create twice).

**Worker MCP** `/tasks-mcp` (`src/composition/tasks_mcp_setup.py`; beside the facts and drive connectors:
[`remote_mcp_server`](../remote_mcp_server/README.md)). Seven tools over the same service operations as REST:
`list_tasks`, `claim_task`, `renew_lease`, `submit_task_result`, `release_task`, `fail_task`, `get_task_file`; none takes
a user, worker or label. Two credentials:
- a worker key as the bearer: `resolve_key` then `ExternalWorkerUserGate`, as REST, but every refusal is `401` (the
  SDK's verifier returns a token or nothing). The verifier sees no client address, so only the global `401` bucket
  applies: a key that resolves to nothing counts in it; while it is over its limit a key is refused before any
  key-store read, unless that key resolved in the last `RATE_WINDOW_S`; a prefixed credential with no key shape is
  refused unread and not counted;
- an OAuth access token of the tasks resource. A client must register the scope `external_tasks` (never a default, so an
  existing connector never gains it); the consent page (`src/web/mcp_consent_app.py`) lists the owner's active workers
  and Approve needs one, and the grant is bound to it (`worker_id` on the code and refresh token, `wid` in the access
  token). The flag is checked at consent, code exchange and every refresh; each tool call re-checks the grant, so a
  grant revoked in the Cabinet is refused on its next call.
Each call: the lock, the grant (OAuth), the worker's limits (the REST buckets, shared by keys and grants of one
worker), then the service. Answers are text from the tokens `MCP_TASK_TOOL_TEXTS` and `MCP_TASK_RESULT_TEXTS`; a claim
prints the task id, created time and lease and a "written by the user's assistant" line before the title and the brief;
a task with files adds one line per file (number, name, type, size; never a link or a key) between the title and the
brief. `get_task_file(task_id, lease_id, file)` answers a fresh signed GET link (`FILE_LINK_TTL_S`) for one copy on every
call, after the lease check of `renew` (`file_refusal`: a final task `not_found`, a lapsed lease `lease_expired`); a
number the task does not carry (or no number) is `no_such_file`, a copy no longer stored `file_gone`, a failed signing
`link_unavailable` (asking again works). A refusal is an `isError` result; no task is a success.

**Worker REST** `/external-tasks/v1/*` (`src/web/external_task_api.py`; routes in `docs/06_runtime/API_REFERENCE.md`).
Not under `/api/`, not behind the Cabinet cookie; a worker key in `Authorization: Bearer` only. The address is the
rightmost `X-Forwarded-For` entry, every header line joined in order (`src/domain/client_address.py`, the same reading as
the public-route limit). Per request: the key's
shape (a credential with no key shape is `401`, or `429` while its address is over the limit, and counts under its
address only, never in the global bucket, since it costs no read); the `401` limits (`429` + `Retry-After`, the key
store not read): the address's, and the global one unless the key resolved in the last `RATE_WINDOW_S` (it is still
looked up, so a revocation is never delayed); `resolve_key` (`401` for a bad key, counted under the address and
globally; `403` for locked, flag off or a revoked worker), `ExternalWorkerUserGate` (stored user active, with an email, whitelisted), the
worker's limits (`CALLS_PER_WINDOW`, plus `CLAIMS_PER_WINDOW` / `SUBMITS_PER_WINDOW`), then the body. Answers are
JSON codes; another worker's task, a held task and a missing task are one `404`. A claimed task with files carries
`files` (number, name, type, size); `GET /tasks/<task_id>/files/<n>` with the lease id in `X-Lease-Id` (a GET: never in
the logged URL) answers the link, `404 no_such_file`, `410 file_gone` or `503 link_unavailable`.

**Cabinet card** "External workers" (`src/web/cabinet_external_workers.py`, UI in `cabinet-settings.js`; hidden for a
user without the flag). Register a worker (label + one-line description) and remove it (revokes its keys and OAuth
grants, cancels its open tasks); mint a key (shown once, stored as a keyed digest) and revoke one; list each worker's
OAuth grants (client name, granted, last refresh) with Revoke; set a wake-up target by pasting a provider's `curl`
command plus a separate secret, or clear it (the worker then polls). Labels and descriptions are not editable.

**Help page** `/cabinet/help/workers` (`src/web/static/workers_help.html`, linked from the card): the task's journey,
keys and the connector, the wake-up, several connections, recipes, troubleshooting, in plain language.

**`$task send <code>`** (`ConversationHandler`, the `task` command): a wrong, used or expired code gets one neutral line;
the service re-checks flag and lock.

## Wake-up

A worker with a target is pinged when it has work, instead of polling. `ExternalTaskService._wake_if_due` and
`_wake_for_next` decide; the ping is an `external_task_wake` Cloud Task; `on_wake` sends it.

| Pings | Does not ping |
|---|---|
| a reminder create, when the task is the worker's oldest queued one | a held task (a chat or voice create), ever |
| a confirm (`$task send` or «Send»), when the task is the worker's oldest queued one | a create or confirm of a task that is not the worker's oldest queued one (an earlier task already pinged) |
| a lease timer that re-queues a lapsed task (oldest or not) | any task of the worker holding an unexpired lease (the worker is draining) |
| a submit, fail or release while the worker still has queued tasks: a ping for the oldest (a released task may be it) | a replayed submit |
| | a worker with no target, or not active; a lapsed lease recovered by a claim |

- **Generation.** Each ping moves the worker's `wake_generation` on (its own worker transaction, after the task write)
  and enqueues the task under dedup `external_task_wake:<worker_id>:<generation>`. `on_wake` re-reads the worker: a
  changed generation, another account, a cleared target, a removed worker or no queued work sends nothing. A crash
  between the two writes loses one ping; the task stays queued. A failed check or enqueue is logged, never raised.
- **What is sent.** The target is decrypted (AAD `external_workers/{user_id}:{worker_id}`) and POSTed
  `{"event": "tasks_available", "worker": <worker id>}`: no task text, title, label or count.
- **Outbound-request guard** (`src/adapters/outbound_webhook/guarded_webhook_adapter.py`, rules in
  `src/domain/wake_target.py`), the only code that sends to a user-entered URL, all within `WAKE_TIMEOUT_S`. Before any
  DNS query: `https`, port 443, no userinfo, a DNS name of two labels or more (no IP literal, no numeric form), not under
  `.internal`, `.localhost`, `.local` or `.arpa`, not one of the bot's own hosts (`wake_own_hosts`, built at boot from
  every deploy unit's configured URL) and not under `run.app`; header names are tokens, values printable ASCII, framing,
  hop-by-hop, `Content-Type` and `Accept-Encoding` refused, count and size capped. Then every resolved address must be
  public (no private, loopback, link-local or metadata, CGNAT, multicast, reserved, documentation, ULA, site-local, nor
  NAT64, 6to4 or Teredo ranges); the connection goes to the vetted address with the name as `Host` and SNI (no second
  resolution), no redirect is followed, no proxy is read from the environment, and the answer is asked uncompressed and
  read as raw bytes up to `WAKE_RESPONSE_READ_MAX`, then dropped. The Cabinet save runs the name-level rules; every send
  runs them all again.
- **Retries vs refusal** (`src/services/external_task_wake_task.py`). A 5xx or no answer in time (`server_error`,
  `unreachable`) answers 503 and Cloud Tasks retries, until the attempt count reaches `WAKE_MAX_ATTEMPTS`, which gives up
  silently. Any other `WakeRefusal` (a guard rule, a 3xx, a 4xx) is final: one literal notice to the origin channel of
  the worker's oldest queued task naming the label and the closed code; no agent turn, no history. The task stays
  queued either way, for polling or the next ping.
- **The form.** `src/domain/wake_curl.py` reads the pasted command: it starts with `curl`; only `-X POST`, `-H`, the data
  options (their value is ignored: the bot writes its own body), `--url` and a few output flags are read, and any other
  option is refused (`curl_option`), never skipped; a `Content-Type` header is dropped. A `$NAME` or `${NAME}`
  placeholder in the URL or a header is replaced by the secret: one name only, a placeholder needs a secret and a secret
  needs a placeholder. `PUT /api/external-workers/<id>/wake` also takes the older `{url, headers}` body.

## Delivery of results

`ExternalTaskDeliveryTask` (`src/services/external_task_delivery_task.py`) runs the `external_task_deliver` Cloud Task,
enqueued with the dispatch deadline `DELIVER_DEADLINE_S` (the alert is a Smart run).

1. **File.** A done task's result, or the reason a worker gave when it failed the task, is written as an ordinary
   workspace file `references/external_tasks/<date>-<short id>.md` (the full id when the short name holds a file of
   another provenance) below a code-written outside-content header naming the task, title, worker and time
   (`src/domain/external_task_delivery.py`). A task a project's run created carries that project in its origin
   (`TaskOrigin.project`, set by code from `current_run_project()` when the task is created), and its file goes to
   `projects/<slug>/external_tasks/` instead: the alert's run is the project's, which reads only its own folder. A task
   stored before the field has none and keeps `references/` (decision `workspace_cases_root.md`); past results are not
   moved. A workspace refusal (caps, size) or no workspace means no file; the text
   stays in the task record.
2. **Alert** (`src/domain/external_task_alert.py`). `UserNotificationService.notify` with kind `EXTERNAL_TASK`, Smart as
   the recipient, the task's origin channel, origin `external_task_deliver`: the alert is the user turn of a background
   Smart run and Smart's answer is what the owner reads. Alert kinds: `done` (file), `done_no_copy`, `failed_file`,
   `failed_no_file`, `claim_loop`, `expired`. It carries code-made values only (task id, label, file path, failure code,
   counts) plus the note; never the title, the result or a reason.
3. **History.** The pair is kept in that channel: the user line is `alert_summary` (`External task <id> for <label>
   ended: <outcome>; workspace:<path>`), its full text the alert without the note.
4. **Record.** `delivery.state` = `delivered`, so a second Cloud Tasks run is `already`. Every outcome of the turn is
   final, as for a reminder: no channel is logged, an empty answer is reported to ops, a failed turn is not run again.

## Owned data

Four collections (names from `EnvironmentConfig`, env-prefixed, `us-production`); their fields and keys are in
`docs/08_concepts/DATABASE_SCHEMA.md`. What that table does not say:

- A worker's wake-up target is stored as one `CipherPort` ciphertext of `{url, headers}` plus the host in clear
  (`wake_host`); `wake_generation` is the ping counter.
- A key's document id is the key's keyed digest; `last_used_at` is written at most every `KEY_TOUCH_S`.
- The submitted result text lives in `external_task_results`, apart from the task, so a listing never reads it.

Task files are objects of the private media bucket (`GCS_MEDIA_BUCKET`) at `external_tasks/{user_id}/{task_id}/{n}-{name}`,
written once at create and deleted only by the bucket's age rule for the prefix (Traps).

Tasks and results carry `purge_after` (`RETENTION_S` after the final state) and are deleted by TTL policy
(`config/ttl_registry.json`); an open task has none. Per-worker rate windows are `WindowCounter` documents
(`xtrate:<key>:<window>`) in the `worker_task_dedup` collection, shared by every instance; the `401` counters and the
memo of recently resolved keys are in each instance's memory only.

## Security rules enforced in code

- **A chat or voice create always waits** for the owner's `$task send` or «Send» in the chat, whatever the turn read;
  only a reminder's run queues at once. There is no per-turn taint tracking (`external_task_confirmation_and_alerts.md`)
  and no confirmation by voice (`external_task_voice_entry.md`).
- **Only the owner's own chat turn, the owner's request in a voice call and the owner's reminders reach the queue.**
  The daily review, Lelik's own `/voice/delegate`, a delegated Smart and the delivery's alert turn
  (`background:external_task_deliver`) have no entry, so a worker's result never starts new work. The service re-checks flag and lock on every owner, worker and registry call.
- **A worker's text is wrapped wherever a model reads it.** `get_external_task` returns a result or reason inside an
  outside-content wrapper after the reminder; a delivered one is a workspace file under the outside-content header,
  named by the alert, never inlined.
- **The note never reaches a worker or saved history** (see The note).
- **A file leaves only with its task and only what Smart named.** The specialist cannot attach a reference its
  instruction does not contain; the receipt names every file; a worker reaches a file only through a link minted for the
  lease holder and never learns where the file came from. Logs name the task and the file number, never the link, the
  name, the key or the reference.
- **A worker's description never reaches a model.** It is free text from the Cabinet, and a tool or parameter
  description reads with the schema's authority, so the specialist's tools carry labels only.
- **One refusal for the unknown.** A label that does not exist, another user's task and a missing task give the same
  tool error or `404`.
- **Inactive user** refused at the Cabinet routes (`423`), REST, MCP (every call), `$task send`, the Send button (IAM at
  the click, then `confirm`) and `/worker` (timer, delivery and wake bodies name the user).
- **Keys and codes are stored as keyed digests**; a raw key is shown once. Logs name a worker by
  `fingerprint(worker_id)`, a user by 8 characters; never a key, code, text, title, note, result, reason, URL or header.
- **Wake-up secrets are never shown back or logged.** The Cabinet gets the host only; httpx's request log line is
  dropped while a send runs.

## Traps

- **Indexes first.** The queue's composite indexes in `config/firestore.indexes.json` must be `READY` before the code
  deploys; a missing one fails at claim or list time.
- **The flag is operator-only.** `config.external_tasks_enabled` is set by `scripts/set_external_tasks_flag.py` (dry run
  unless `--apply`), the console, or the system owner's administration area (turning it on needs a fresh proof); never a
  user-facing route, command or API (`docs/10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md` §6.2 item 12). Every reader takes the value from the resolver
  (`ConfigurationService.effective_for`: USER, else ACCOUNT, else SYSTEM, else off), not from the stored user config alone.
  Smart's offer reads it once when the factory builds the agent snapshot, and a change of the flag evicts the snapshot;
  the specialist, the service and OAuth read it fresh. Switching off deletes
  nothing: open tasks are not served and run to their deadlines.
- **Upload before the deploy.** The specialist's profile `external_tasks`, blueprint `external_task_agent_v1`,
  `COGNITIVE_PROCESS_EXTERNAL_TASKS` (it says how to write the note), `OUTPUT_FORMAT_EXTERNAL_TASKS` and the
  `PROTOCOL_AGENT_SELECTION` clause ship by token upload, as do `MCP_TASK_TOOL_TEXTS` and `MCP_TASK_RESULT_TEXTS`
  (`prompts_snapshot/tokens/system/`, `firestore_utils/snapshot_upload.py`). Without the MCP texts `/tasks-mcp` is not
  built and answers 404 (one ops alert); without the prompt the specialist runs on an empty profile. The tool texts in
  `src/domain/external_task_texts.py` ship by code deploy.
- **A skill names the hand-off, not a tool.** Smart has no `create_external_task`.
- **A new collection of this block needs a TTL registry entry**; a test scans for `purge_after` writers.
- **Limits are placeholders** set at implementation review, none measured: change the constant, and the help page's
  numbers with it.
- **The guard assumes no VPC egress** on the main service; a VPC connector would let a wake-up URL reach a private
  network (`docs/07_deployment/README.md`, "Main service egress").
- **A worker on the platform's default domain cannot be woken** (every name under `run.app` is refused); it needs a
  custom domain, or polls.
- **Not a place for a worker's secrets.** A task text is plain stored text, capped to fit one receipt.
- **The task files' age rule is set by hand.** The media bucket needs a lifecycle rule deleting `external_tasks/` at
  `TASK_MAX_AGE_S` plus one day (`docs/07_deployment/README.md`, "Media bucket: the task files' age rule"); until it is
  set the bucket's 30-day rule applies. A change of `TASK_MAX_AGE_S` changes the rule with it.
- **The service is at the constructor arity cap.** The wake-up's three collaborators travel as one `WakeKit`
  (`src/services/external_task_wake_kit.py`) and the files as one `ExternalTaskFiles`; a new collaborator joins a bundle.
- **Not built:** the drive Inbox destination (`WorkerDestination.DRIVE` is a placeholder; a worker registered with it is refused).

## Where things live

| File | Responsibility |
|---|---|
| `src/services/external_task_service.py` | every rule applied: create, confirm, claim, renew, submit, release, fail, cancel, file links, timers, wake decisions, `on_wake`, worker registry |
| `src/services/external_task_files.py`, `src/domain/external_task_files.py` | task files: resolve, copy, sign; safe names and keys |
| `src/domain/external_task.py`, `src/domain/external_task_rules.py` | the record, statuses, limits; the pure transitions |
| `src/domain/external_task_entry.py` | the chat, voice and reminder entries |
| `src/domain/external_task_jobs.py` | timer, deliver and wake payloads and dedup keys |
| `src/domain/external_task_text.py` | normalisation and caps of every stored text |
| `src/agents/external_task_agent.py`, `src/infrastructure/external_task_tools.py`, `src/domain/external_task_texts.py` | the specialist, its five tools, their texts |
| `src/domain/external_task_receipt.py`, `src/services/external_task_send_choice.py` | the receipt, the command and the Send button |
| `src/services/external_task_delivery_task.py`, `src/domain/external_task_delivery.py`, `src/domain/external_task_alert.py` | delivery: file, alert, history label |
| `src/services/external_task_timer_task.py`, `src/services/external_task_wake_task.py` | `/worker` runners of timers and wake-ups |
| `src/domain/wake_target.py`, `src/domain/wake_curl.py`, `src/adapters/outbound_webhook/guarded_webhook_adapter.py` | target rules, the pasted command, the guarded send |
| `src/web/external_task_api.py`, `src/services/external_task_rate_limiter.py`, `src/services/external_worker_user_gate.py` | REST, limits, whitelist gate |
| `src/composition/tasks_mcp_setup.py` | the MCP resource and its credentials |
| `src/web/cabinet_external_workers.py`, `src/web/static/workers_help.html` | Cabinet card routes, help page |
| `src/composition/external_task_setup.py`, `src/composition/external_task_api_setup.py` | wiring, own hosts, limiter |

## Links

`docs/10_rfcs/EXTERNAL_TASK_QUEUE_RFC.md`; decision records `external_task_specialist.md`,
`external_task_confirmation_and_alerts.md`, `external_task_voice_entry.md` (in `docs/04_solution_strategy/decisions/`);
`docs/07_deployment/SCHEDULERS.md` (timer, deliver and wake task types); `docs/06_runtime/API_REFERENCE.md` (worker
routes); [`remote_mcp_server`](../remote_mcp_server/README.md) (OAuth and `/tasks-mcp`);
`docs/05_building_blocks/agent_skills_workspace/README.md` (the workspace results land in); help page
`src/web/static/workers_help.html`.
