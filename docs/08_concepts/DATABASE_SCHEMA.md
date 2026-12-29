<!-- living-doc
covers:
  config/
  scripts/_firestore.py
  src/config/environment.py
-->

# Firestore Collections

Which collection belongs to which subsystem, how its document id is built, and the rules every collection shares
(naming, indexes, expiry). Field lists are not copied here: the model or adapter named in each row defines the shape,
and most adapters state the document layout in their module docstring.

## 1. Database and naming

- **One named database, `us-production`.** `EnvironmentConfig.firestore_database_id` reads `FIRESTORE_DATABASE` and
  defaults to it; the `(default)` database is not used. Every Firestore client passes `database=` (scripts get theirs
  from `scripts/_firestore.py`); `tests/unit/test_firestore_database_explicit.py` enforces it by AST scan.
- **Name = `{prefix}{name}`.** `EnvironmentConfig.firestore_collection_prefix` is empty in production and
  `{env}_` otherwise (`development_`, `test_`).
- **The live data is the `development_` collections.** The empty-prefix production path is a kept mechanism, not a
  second dataset; the live collections keep their prefix by decision
  (`../04_solution_strategy/decisions/collection_prefix_retained.md`,
  `../04_solution_strategy/decisions/dead_prod_collections_deletion.md`).
- **Names live in `src/config/environment.py`** (`EnvironmentConfig.*_collection`). Exceptions: three adapters build
  their name from the prefix themselves, with no property (`channel_bindings`, `short_links`, `user_primary_channel`),
  and the prompt token collections get their `_system` / `_user` suffix in `src/composition/prompt_assembly_setup.py`
  (the property returns the base `domain_prompt_tokens_v3`).
- **Only two subcollections are prefixed** (`drive_transcript_windows`, `drive_transcript_parts`, from
  `EnvironmentConfig`), because Firestore collection-group ids are not scoped by parent. The others are unprefixed
  literals: the skills' `versions` and `files`, skill drafts' `draft_files`, drive notes' `versions`, language
  packs' `versions` and `parts`.
  **`draft_files` is a collection group with a TTL policy on `expires_at` across the whole database** (registry entry
  with `prefixed: false`): a subcollection named `draft_files` anywhere, in any environment, expires.
- **Schema versions** appear in the names of the domain collections (`domain_users_v2`, `domain_facts_v2`,
  `domain_prompt_*_v3`, `invite_codes_v2`); infrastructure collections have none. A replaced collection is never
  migrated in place and never read again: `oauth_credentials` (replaced by `credentials`) and `mcp_oauth_clients`
  (replaced by `mcp_clients`) stay in the database unread
  (`../04_solution_strategy/decisions/credential_store_cutover.md`,
  `../04_solution_strategy/decisions/secrets_at_rest_cipher_and_digest.md`).
- **Secret-bearing ids are digests, never the raw value.** Invite codes, MCP authorization codes, `$geo` links, connect
  flows and drive download links use the keyed digest of the secret as document id
  (`../04_solution_strategy/decisions/secrets_at_rest_cipher_and_digest.md`); an MCP refresh token uses its sha256.
  Integration credentials and MCP client secrets are one `CipherPort` ciphertext.

## 2. Indexes and expiry

- **Composite and vector indexes are declared in `config/firestore.indexes.json`**, the only index list. An index a
  new query needs must be `READY` before the code that runs the query is deployed: a missing index fails at query
  time, not at deploy time.
- **Two expiry field names carry meaning.** A Firestore TTL policy deletes every document whose policy field has
  passed, and policies are set on `expires_at` or `purge_after`. A collection whose documents must not be deleted gets no policy, and the janitor's state uses other names (the
  memory-write lease uses `lease_until`). Some collections still write `expires_at` with no policy on them
  (`sessions`, `invite_codes_v2`, `task_config`, `drive_links`): the field is checked in code, and the registry
  says `never`. `invite_codes_v2` also writes `purge_after` (a code's expiry plus the accept-resume grace and the
  7-day list retention, reset to the completed accept plus 7 days), which a TTL policy deletes on; invites stored
  before the field existed carry none and stay.
- **`config/ttl_registry.json` lists every writer of `expires_at` or `purge_after`** and what deletes the document
  (`deleted_by`: a TTL policy, the janitor, a provider, nobody, or not yet verified). The policy runbook in `../07_deployment/README.md` is generated from
  it by `scripts/generate_ttl_runbook.py`; `tests/unit/test_ttl_registry.py` fails when a writer is not registered or
  the runbook is stale.
- **Never a TTL policy on the facts collection** or on the janitor's collections (`fact_lifecycle_*`,
  `memory_write_leases`, `fact_review_state`): a fact's expiry is a decision, the janitor stales the fact and never
  deletes it. `tests/unit/test_facts_have_no_ttl_policy.py` scans the tree for such a command.
- **`sessions` writes `expires_at` but has no policy:** expiry is a lazy check in
  `FirestoreSessionStore.load_session` (`FirestoreSessionStore.ttl_hours`). Do not add a policy on the belief that the field is live.

## 3. Collections

`{p}` is the prefix. Model / code names the class or adapter that defines the stored shape.

### 3.1 Identity, access and billing

| Collection | Doc id | Model / code |
| :--- | :--- | :--- |
| `{p}domain_users_v2` | `user_id` | `UserProfile`, `src/domain/user.py`; the optional `tutor_project` is the slug of the one Learning project the voice tutor is bound to (`TutorBinding`, `src/domain/coaching_types/learning/tutor_binding.py`; written by one transaction in `src/adapters/firestore_user_repo.py`, deleted when the project closes; absent: no binding); `config.tutor_pace` is how fast Lelik starts an ordinary tutor call, as last asked for in one (`src/services/tutor_pace_service.py`; absent: his usual speed) |
| `{p}domain_accounts_v2` | `account_id` | `BillingAccount`, `src/domain/billing.py` |
| `{p}domain_whitelist_v1` | `config` (one document: the emails and domains allowed in, chat and Cabinet) | `src/adapters/firestore_whitelist_repo.py` |
| `{p}system_config_v1` | `system` (one document: `entries` by setting path, each `{value, set_over}`: the SYSTEM level of configuration the owner set over the built-in defaults) | `src/adapters/firestore_system_config_store.py` |
| `{p}invite_codes_v2` | keyed digest of the normalised code (also the invite's non-secret `invite_id`) | `InviteCode`, `src/domain/invite_code.py`; `src/adapters/firestore_invite_code_repo.py` |
| `{p}credentials` | `{user_id}:{credential_id}` | `OAuthCredential`, `src/domain/oauth_credential.py`; `FirestoreCredentialStore` |
| `{p}oauth_flows` | `oauth_flow:<keyed digest of the state>`; single use | `src/services/oauth_connect_service.py` |
| `{p}auth_device_sessions_v1` (a Cabinet device session; expires on `purge_after`; stores the SHA-256 of the refresh secret, never the secret) | the random `sid` | `DeviceSession`, `src/domain/device_session.py`; `src/adapters/firestore_device_session_repo.py`; `../10_rfcs/CABINET_DEVICE_SESSIONS_RFC.md` §7.1 |
| `{p}channel_bindings` (`kind` agent or project; a project binding names `project_slug`, § 3.8) | `channel_id` | `ChannelBinding`, `src/domain/channel_binding.py` |
| `{p}auth_passkeys_v1` | SHA-256 hex of the credential id | `Passkey`, `src/domain/passkey.py`; same adapter (its `revoke_all` covers sessions and passkeys in one transaction); RFC §7.3 |
| `{p}auth_passkey_challenges` | `passkey_challenge:<SHA-256 of the nonce>`; single use, 5 minutes | `src/services/passkey_service.py` |
| `{p}facts_pin_v1` (an opt-in facts PIN; keyed digests of the PIN and the duress code, never a code; no TTL) | `user_id` | `FactsPin`, `src/domain/facts_pin.py`; `src/adapters/firestore_facts_pin_repo.py` (its attempt transaction also writes `is_active` and `inactive_reason` on the user's `{p}domain_users_v2` document); RFC §7.7, §7.8 |

Old account usage counters are unreliable; for historical cost use BigQuery `prompt_content`, not `usage.*` (`../04_solution_strategy/decisions/billing_execution_scoped_ledger.md`).

### 3.2 Memory

What the fact fields mean (versions, `lineage_id`, `state`, expiry) is in `../05_building_blocks/memory/README.md`.

| Collection | Doc id | Model / code |
| :--- | :--- | :--- |
| `{p}domain_facts_v2` (one document per fact **version**) | fact id | `FactEntity`, `src/domain/entities.py` |
| `{p}user_context` (cached biographical context) | account id | `FirestoreFactRepository`, `src/adapters/firestore_repo.py` |
| `{p}memory_write_leases` | `account_id` | `src/adapters/firestore_memory_write_lease.py` |
| `{p}memory_fact_drafts` (awaiting `$memory save`) | `{user_id}:{code}` | `src/adapters/firestore_memory_fact_draft_repository.py` |
| `{p}fact_lifecycle_daily` | `{account_id}:{YYYY-MM-DD}` | `EnvironmentConfig.fact_lifecycle_daily_collection` |
| `{p}fact_lifecycle_lines` | `{YYYY-MM-DD}` | `EnvironmentConfig.fact_lifecycle_lines_collection` |
| `{p}fact_lifecycle_run` (the janitor's run guard) | `sweep` | `EnvironmentConfig.fact_lifecycle_run_collection` |
| `{p}fact_review_questions` | question id | `src/adapters/firestore_fact_review_store.py` |
| `{p}fact_review_messages` | `{user_id}:digest:{iso_week}`, `{account_id}:quote:{language}:{source_digest}` | same |
| `{p}fact_review_state` | `account_id` | same |
| `{p}memory_inbox` (the memory inbox: two document kinds under one `status`, submissions `received`/`triaged`/`discarded` and candidates `candidate`/`confirmed`/`consolidated`/`rejected`/`expired`; a closed record expires on `purge_after`, an open one never, no field named `expires_at`) | submission or candidate id | `Submission`, `Candidate`, `src/domain/memory_inbox.py`; `src/adapters/firestore_memory_inbox_repository.py`; `../10_rfcs/MCP_MEMORY_SUBMISSIONS_RFC.md` §6; mechanism in `../05_building_blocks/memory/README.md` §5.7 |
| `{p}memory_inbox_state` (the inbox rhythm, no TTL: `last_triage_at`, `last_triage_failed_at`, `final_due_at`, `final_attempts`, `last_final_at`, `received_day` as `{day, count}`) | `user_id` | `InboxState`, `src/domain/memory_inbox.py`; same adapter |
| `{p}person_cards` (retrieval index, never a fact) | `{account_id}:{card_key}` | `PersonCard`, `src/domain/person_cards.py` |
| `{p}confirmed_people` | `account_id` | `ConfirmedPeople`, `src/domain/confirmed_people.py` |
| `{p}profile_answers` | `account_id` | `ProfileAnswers`, `src/domain/profile_answers.py` |
| `{p}domain_email_facts_v1` (indexed emails, searched like facts) | `{user_id}_{email_id}` | `IndexedEmail`, `src/domain/email.py`; `src/adapters/firestore_indexed_email_repo.py` |

### 3.3 Conversation and background work

| Collection | Doc id | Model / code |
| :--- | :--- | :--- |
| `{p}sessions` | `session_id` | `Session`, `src/domain/session.py`; `FirestoreSessionStore` |
| `{p}consolidation_queue` | `batch_id` | `ConsolidationBatch`, `src/domain/consolidation.py` |
| `{p}event_dedup` (Slack/Telegram event idempotency) | platform event id | `src/adapters/firestore_dedup_store.py` |
| `{p}worker_task_dedup` | task name or mark key | `TaskClaimStore`, `src/ports/task_claim_store.py` |
| `{p}long_turns` | `turn_id` | `src/adapters/firestore_long_turn_registry.py` |
| `{p}user_notification_state` (last active channel) | `user_id` | `NotificationChannel`, `src/domain/notification.py` |
| `{p}user_primary_channel` | `user_id` | `src/adapters/firestore_notification_state_adapter.py` |
| `{p}audio_transcripts` (expires on `purge_after`) | `{account_id}:{key}` | `FirestoreTranscriptCache`, `src/adapters/firestore_transcript_cache.py` |
| `{p}short_links` | the code | `src/adapters/firestore_short_link_repository.py` |
| `{p}external_workers` | `worker_id` | `ExternalWorker`, `src/domain/external_worker.py`; `FirestoreExternalWorkerStore`; life cycle: `../05_building_blocks/external_task_queue/README.md` |
| `{p}external_worker_keys` (a key is stored as a keyed digest, never the raw key) | key digest | `ExternalWorkerKey`, `src/domain/external_worker_key.py`; same adapter |
| `{p}external_tasks` (expires on `purge_after`, set only once final) | `task_id` | `ExternalTask`, `src/domain/external_task.py`; `FirestoreExternalTaskStore` |
| `{p}external_task_results` (expires on `purge_after`) | `task_id` | the submitted result text; same adapter |

**Sessions per channel.** `session_id = f"{user_id}:{channel_id}"` (`src/domain/messaging.py::session_id_for`) is
deterministic: each channel (a Slack channel or DM, a Telegram chat) has its own session, history and consolidation
stream. History is a sliding window; batches past it are handed to `{p}consolidation_queue`
(`src/services/overflow_routing_service.py`; every session routes the same way).

**Retired collections, data awaiting deletion.** `{p}companion_extraction_queue`, `{p}companion_records` and
`{p}companion_context_cache` belonged to the removed text tutor (`decisions/text_tutor_removed.md`). No code reads or
writes them; the documents stay until the owner deletes them, together with their live composite indexes.

### 3.4 Prompts

How these combine into a prompt: `../05_building_blocks/prompts/README.md`.

| Collection | Doc id | Model / code |
| :--- | :--- | :--- |
| `{p}domain_prompt_tokens_v3_system` (looked up first) | `token_id` | `src/domain/prompt_v3/token.py` |
| `{p}domain_prompt_tokens_v3_user` (when the system collection has no match) | `token_id` | `src/adapters/prompt_v3/firestore_token_repository.py` |
| `{p}domain_prompt_blueprints_v3` | `blueprint_id` | `src/domain/prompt_v3/blueprint.py` |
| `{p}domain_prompt_profiles_v3` | `agent_id` | `src/domain/prompt_v3/agent_profile.py` |
| `{p}domain_prompt_overrides_v3` | `{OWNER_TYPE}_{owner_id}` | `src/adapters/prompt_v3/firestore_agent_profile_repository.py` |

### 3.5 Email, tasks, reminders and skills

| Collection | Doc id | Model / code |
| :--- | :--- | :--- |
| `{p}email_indexing_state` | `{user_id}_{provider}` | `IndexingState`, `src/domain/email.py` |
| `{p}email_indexing_jobs_v1` | `job_id` | `IndexingJob`, `src/domain/email.py` |
| `{p}email_reader_pages` (one document per user, overwritten each UTC day) | `user_id` | `src/adapters/firestore_email_reader_budget.py` |
| `{p}email_exclusions` | truncated sha256 of `{user_id}|{pattern_type}|{pattern}` | `EmailExclusion`, `src/domain/email.py` |
| `{p}task_search_index` (To Do is the source of truth) | `{user_id}_{task_id}` | `TaskSearchEntry`, `src/domain/task.py` |
| `{p}task_config` | `user_id` | `TaskUserConfig`, `src/domain/task.py` |
| `{p}orchestrator_notes` | `{epoch_ms}-{uuid4 hex}` | `AgentNote`, `src/domain/agent_note.py` |
| `{p}skills` (`versions/v<n>`, `files/{sha256}` below each) | `{user_id}:{name}` | `src/adapters/firestore_skill_repository.py` |
| `{p}skill_drafts` (awaiting `$skill save`) | `{user_id}:{code}` | same |

### 3.6 Voice and the MCP server

| Collection | Doc id | Model / code |
| :--- | :--- | :--- |
| `{p}voice_tickets` | ticket or marker key | `src/adapters/firestore_ephemeral_store.py` |
| `{p}geo_mark_links` (one-time `$geo` links) | `geo_link:<keyed digest of the link id>` | `src/services/geo_mark_service.py`; `../10_rfcs/GEO_MARKS_RFC.md` |
| `{p}mcp_clients` | `client_id` | `src/adapters/firestore_mcp_client_repository.py` |
| `{p}mcp_auth_codes` | keyed digest of the code | same |
| `{p}mcp_refresh_tokens` | sha256 of the token | same |

`{p}voice_tickets`, `{p}geo_mark_links`, `{p}oauth_flows`, `{p}auth_passkey_challenges` and `{p}drive_note_erase_requests` are
written through `FirestoreEphemeralStore` (`src/adapters/firestore_ephemeral_store.py`), whose read re-checks the
expiry: a document the TTL sweep has not yet deleted still reads as absent.

### 3.7 User drive

Meaning, lifecycles and what each purge keeps: `../05_building_blocks/user_drive/README.md`. Index, usage and transcript collections are written by
`FirestoreDriveIndexRepository` (`src/adapters/firestore_drive_index_repo.py`, module docstring); the mirror roots and
ledger by `FirestoreDriveMirrorRepository` (`src/adapters/firestore_drive_mirror_repo.py`); the doc-id builders are in
`src/domain/drive_index.py`, `drive_usage.py`, `drive_transcript.py`, `drive_mirror.py`, `drive_note.py` and
`drive_connection.py`. Records, chunks, hints, transcript jobs and batches and the
sync state are keyed by connection scope; usage, initial build, transcript store, mirror roots and ledger are user- or
drive-scoped on purpose (drive map, "Keys by scope").

| Collection | Doc id | Notes |
| :--- | :--- | :--- |
| `{p}drive_connections` | `{user_id}:{connection_id}` | never deleted: a DISCONNECTED one keeps its ref tag reserved; `FirestoreDriveConnectionRepository` |
| `{p}drive_user_settings` | `{user_id}` | the primary-connection pointer; same repository |
| `{p}drive_index_records`, `drive_index_chunks`, `drive_index_hints` | per-scope builders | |
| `{p}drive_sync_state` | the connection id | |
| `{p}drive_model_usage` | `usage_doc_id` | a purge keeps it |
| `{p}drive_transcript_jobs` (+ `drive_transcript_windows`), `drive_transcript_batches`, `drive_transcripts` (+ `drive_transcript_parts`) | per-scope builders | |
| `{p}drive_mirror_roots` | `{user_id}:{drive_identity}` | no purge deletes it |
| `{p}drive_transcript_mirror` | per mirrored file or folder | no purge deletes it |
| `{p}drive_notes` (`versions` below each) | `{user_id}:{note_id}` | durable: no purge deletes it, an account deletion must |
| `{p}drive_note_erase_requests` | `{user_id}:{code}` | short-lived |
| `{p}drive_links` | keyed digest of the link id | one-time download links, short-lived; `src/adapters/firestore_drive_link_store.py` |

### 3.8 Project channels

Meaning, flows and invariants: `../05_building_blocks/project_channels/ENGINEERING.md`. One collection,
`{p}projects` (`EnvironmentConfig.projects_collection`), written by `FirestoreProjectStore`
(`src/adapters/firestore_project_store.py`, whose module docstring is the layout's definition) and, for the
`project_inbox` subcollection only, by `FirestoreProjectInbox` (`src/adapters/firestore_project_inbox.py`). One TTL
policy, on the `project_inbox` collection group's `purge_after`; no composite index (the user listing is one equality on `user_id`, sorted in code). The project's files live in the
workspace bucket, not here; the channel binding lives in `{p}channel_bindings` (`kind: "project"`, `project_slug`,
`created_by` = the owner). Project drafts awaiting the owner's save (every kind; today a project's Brief and `rules.md`) live in
`{p}project_drafts` (`EnvironmentConfig.project_drafts_collection`, id `{user_id}:{code}`, a `ProjectDraft` with its
`kind` and `payload` map, written only by `src/adapters/firestore_project_draft_repository.py`; TTL on `expires_at`,
7 days, `config/ttl_registry.json`).

| Document | Id | What it holds |
| :--- | :--- | :--- |
| the record | `{user_id}:{slug}` | `Project` (`src/domain/project.py`): `user_id`, `slug`, `template` (the type), `modules` (`{name, params}` in attach order), `created_at`, `bound_channel`, `execution` (`provider`, `tier`, `thinking_effort`), `provenance_key` (generation 0's key), `pending_fold_id`, `archived` (the owner's close: the map `{outcome, archived_at}`, absent while the project is open), `title` and `aliases` (what the owner calls the project; absent on a record made before them, read as none), `modes` (the mode history, oldest first, append-only: `{mode, since, generation, proposal}`, the current mode is the last; `[]` or absent on a record made before modes, shown as "none yet" until the owner sets one), and the map `session` (`ProjectSessionState`: `generation`, `generation_key`, `active_from_seq`, `kept_seqs`, `next_seq`, `last_owner_turn_started_at`, `last_finished_owner_turn_started_at` (the start mark of the latest-started stored owner turn: only an owner turn's append moves it, forward only, and no cut resets it, so it is the owner's last message across generations, which the playbook pilot reads for its owner-returns event), `last_owner_seq`, `folded_at`: when the fold that opened the generation was stored, written by its cut; absent on generation 0; `modes_logged`: how many `modes` entries the folds have written a `[mode]` log line for, set by a cut, 0 when absent; `structure_logged`: how many `structure` events the folds have applied and logged, set by a cut, 0 when absent; `note_cleared_at`: when the owner's `$new` last cleared `turn_note`, null when never, a model switch never sets it), `subprojects` (the children, `Subproject`, `src/domain/subproject.py`: `{id, title, aliases, description, template, modes, created_at, generation, proposal, closed, replaces}`, `closed` the map `{outcome, summary {done, result, ending}, closed_at, generation, proposal, folded}`; never removed; `[]` or absent on a record before subprojects) and `structure` (the confirmed changes of the children, append-only: `{kind opened / closed / mode / renamed / moved, subproject, at, proposal, value, previous, title, template, replaces, brief, item, source}`, the fields of its kind set, the rest null). `clock` (retired with the Learning PoC's clock, COACHING_PLATFORM_RFC §6.3 P5a: a record the clock wrote keeps the map, `last_round_on`, `last_call_on`, `last_sent_on` and `signals`; `Project._drop_retired_fields` drops it on read and nothing writes it). `turn_note` (the project's latest note on the bot's own reply, `TurnNote`, `src/domain/turn_note.py`: `reply_purpose`, `expected_answer`, `next_step`, `run_started_at` (the start mark of the run that wrote it), `missed_at` (the start mark of a later run whose reply carried no note; null once a newer note is stored); written whole in a reply's append transaction, and only when no later-started run's reply is recorded (and not by a run that started before `session.note_cleared_at`); removed only by the owner's `$new` (`clear_turn_note`), each part cut to 400 characters (`NOTE_PART_MAX_CHARS`); absent until a reply carries a note). `learning_session` (retired with the Learning PoC's session, COACHING_PLATFORM_RFC §6.3 P5b1: a record that held an open session keeps the map, `kind`, `item`, `why`, `plan` and `last_learner_turn_at`; `Project._drop_retired_fields` drops it on read and nothing writes it). No large text. |
| `turns/{seq:09d}` | the seq, zero-padded | the turn's metadata as fields (`seq`, `kind` owner / member / background, `created_at`, `started_at`, `message_at`, `prompt_tokens`, `author_user_id`, `author_display_name`, `unanswered`, `history_mark` (an owner turn: the next seq when its request read the history), `spoken` (an owner turn of a type that writes to its records at the fold: true a voice note's transcript, false typed words and nothing beside them; the field is absent when not known and in every other project), `turn_id`) and its content (`text`, `text_parts`, `tool_activity`, `answer`, `prompt_text`, `sent_text` (a background turn: its message as its run sent it), `native` (an answered owner turn served by an OpenAI GPT-6.2+ model alone: `{provider, model, items}`, the run's wire items after the owner's words; absent when the turn keeps only text, or would pass the commit limit with them; NATIVE_TURN_HISTORY_RFC §4.2)) as one JSON string; written once, deleted after the fold that archived it |
| `turn_hints/{seq:09d}` | the turn's seq | the note of that turn's reply and the hints its request carried, as later requests show them beside it until the fold (`{seq}` and the text; `src/domain/turn_hints.py`): written in the turn's transaction, only for a project type that asks for it, deleted with the turn; apart from the turn and the record so that an older revision never meets it; never exported |
| `turn_ids/{sha256(turn_id)}` | digest of the caller's turn id | `{turn_id, seq}`: create-only marker that makes a retried append idempotent; outlives its turn on purpose |
| `state/snapshot` | fixed | the generation's `state.md` snapshot, with `generation` and `baseline` (the registry paths of the generation's registry baseline) |
| `state/snapshot_<id>` | `snapshot_` and the child's id (`S1`) | one open subproject's state snapshot of the generation, with its `generation`, chunked like the parent's; written by the cut of the fold that folded the child, dropped when the child closes |
| `state/baseline_{sha256(path)[:32]}` | digest of the registry path | one registry's baseline text, with its `path` and `generation` |
| `folds/pending` | fixed | the pending fold: `fold_id`, `generation`, `active_from_seq`, `kept_seqs`, `stored_at`, `run_inputs` (`{path, generation}` list), `note_paths`, `path_docs`, `notices`, `closing` (the closed project's last fold: the only output stored while `archived` is set), `modes_through` (`len(modes)` as the fold read it; absent on a fold stored before modes: it writes no `[mode]` line), `structure_through` (`len(structure)` as the fold read it: the events it applies and logs) and `subprojects_folded` (`{id: folded as closing}`, the children it folds), and the output with its base log lines and `awaiting_answers_shown` (the ids of the awaiting-answers entries the fold was shown; its outcomes naming any other id are dropped) as one JSON string |
| `folds/pending/paths/{sha256(path)[:32]}` | digest of the workspace path | `FoldPathRecord`: `path`, `landed_generation`, `skipped`, `extra_log_lines`, `warning` |
| `folds/pending/requests/{pass}.{n}` | the pass's name and the request's place | one request of a pass of the pending fold (`AskedRequest`): its text, name and what the pass reads the answer by, whether it is settled, and the answer; gone with the pending fold (`../04_solution_strategy/decisions/project_fold_passes.md`) |
| `notes/silent` | fixed | the note of the latest run that ended with no reply on purpose, one `TurnNote` (the shape of `turn_note`); written by `keep_silent_note` with no turn, never removed: a later reply (`turn_note`) or the owner's `$new` (`session.note_cleared_at`) tells the reader that it no longer stands; absent until such a run |
| `folds/blocked` | fixed | the "cannot fold" notices claimed for one generation: `generation`, `kinds` (the owner is told once per generation and reason) |
| `frames/last_owner` | fixed | the request frame of the last turn, by seq, that the talk may go on from (the owner's, or a background turn that posted): `owner_seq` (that turn's), `saved_at`, and the rest of `RequestFrame` (provider, model, thinking effort, system prompt, tools, response schema, generation, generation key) as one JSON string; deleted by the closing fold's cut; never exported |
| `frames/prefix` | fixed | the generation's prefix (`ProjectPrefixService`, `../04_solution_strategy/decisions/project_prefix_frozen_per_generation.md`): `prefix_key` (generation, block stamp, provider, model, thinking effort, prefix version, the owner's removal count, a digest of the token template, tools and schema; no key), `owner_seq` 0, `saved_at`, and the `RequestFrame` as one JSON string (with `block_holds`, the names of what its project block shows of a type's records), chunks versioned by the prefix key's digest; the first writer of a key wins, another key replaces it; deleted by the close (`archive_project`); never exported |
| `project_inbox/{item_id}` | a hash of the sending turn, the slug and the checked quote (or the item's normalised text) | `InboxItem` (`src/domain/project_inbox.py`, `../10_rfcs/PROJECT_INBOX_RFC.md` §4.3): what another place handed to the project — `user_id`, `account_id`, `addressee`, `source` (`kind`, `ref`, `turn_id`), `whose`, `quoted_owner_words`, `text`, `file_ref`, `created_at`, `state` (`new` → `taken` / `dropped`), `held_by` / `held_at`, `taken_seq` / `taken_generation` / `taken_at`, `dropped_at` / `drop_reason`, `purge_after` (set once the item leaves `new`, then + 30 days; the TTL policy's field; never `expires_at`). Queried by one equality on `state`. The open items are exported |
| `project_awaiting_answers/{A<n>}` | `A1`, `A2`… from the counter, never reused | `AskEntry` (`src/domain/project_awaiting_answers.py`, `../05_building_blocks/project_channels/ENGINEERING.md` § 14): the bot's own list of what it asked and waits on — `user_id`, `slug`, `entry_id`, `number`, `asked` (`owner` / `async-call`), `question`, `why` (each at most 200 characters), `since`, `check_on`, `reminder_note_id`, `state` (`open` / `closed`), `created_at`, and on a close `outcome` (`answered` / `not-needed`), `note`, `closed_at`, `closed_by_fold`. At most 20 open per project; no TTL, no `purge_after`, no composite index (one equality on `state`). Every entry is exported |
| `project_awaiting_answers_meta/ids` | fixed | `{next}`: the number the next entry gets; kept apart so the entry queries never see it |

**Text documents** (a turn, its hints, the snapshot, a baseline, the pending fold, the two frames) carry `version`, `chunks` and
`payload`: the text is inline in `payload` up to `CHUNK_BYTES`, else split into `<doc>/chunks/{version}.{n}` (`data`).
The version is fixed per content, and the replaced version's chunks are deleted in the replacing commit. A text past
`MAX_CUT_BYTES` is refused before any write. The subcollection names (`turns`, `turn_ids`, `state`, `folds`, `paths`,
`frames`, `chunks`) are unprefixed literals: never put a TTL policy or a collection-group query on one of them.
`project_awaiting_answers` and its meta collection are distinctive on purpose too: no TTL policy is set on either. `project_inbox` is the one exception, named apart from a bare `inbox` on purpose: its policy covers every collection of
that name in the database.

### 3.8a Coaching programmes

Meaning and flows: `../05_building_blocks/coaching/ENGINEERING.md`, `../10_rfcs/COACHING_PLATFORM_RFC.md` §5.2. A
programme lives under its project record `{p}projects/{user_id}:{slug}`, written only by `FirestoreCoachingStore`
(`src/adapters/firestore_coaching_store.py`, whose module docstring is the layout's definition); its stored names are
`src/domain/coaching/names.py`, pinned in `tests/unit/coaching/stored_names.golden`. Nothing is ever deleted: no TTL
policy and no `purge_after` on any of these collections. One composite index, `coaching_values` (`attribute` asc,
`on` desc, `at` desc, for `history` and the rebuild only); the large text fields are exempt from single-field indexing
(`answer_text`, `asked_text`, `note`, `fields.text` on `coaching_evidence`, `text` on `coaching_notes` and
`coaching_code_findings`, `outline` and `text` on `coaching_plans`, `fields.text` on `coaching_values`). A
subcollection's group is its own unprefixed name, so these entries carry no `development_` prefix. The plans listing
(`plan_versions`, the plans pages) reads `coaching_plans` whole or by one equality on `plan_kind`; it needs no composite.

| Under the project record | Id | What it holds |
| :--- | :--- | :--- |
| `coaching_programme/root` | fixed | `ProgrammeRoot`: `package`, `form_version`, `created_at`, `start_on`; create-once |
| `coaching_values`, `coaching_evidence`, `coaching_notes`, `coaching_plans` | `val-N`, `ev-N`, `note-N`, `plan-N` | the log, create-only: the envelope's fields and the record's at the top level (`src/domain/coaching/records.py`) |
| `coaching_sittings` | `{yyyy-mm-dd}:{box}:{seq}` | a sitting: open, closed once (`closed_turn`: the turn that closed it), then only amendments added (each with its `turn`), its outcome, record and flags judged again; `kept_text`: a text for the client that code is to give (`field`, `text`, `state` `waiting` · `posting` · `left`, `at`, `by_day`), null when there is none or it was given; `plan`: what the coach meant to do in it (`why`, `parts`, `leave_out_first`, `changes`), as first written, changes appended while it is open, null when it has none; `state`: how the plan's parts stand, as the coach last said it (`parts`: `id`, `stands`, `mark`; `at`, `started`, `missed`, `unread`), written at a run's end, after the close too, null until a run owed one; `messages`: how many messages of the client's it holds, counted as they come, null when nobody counted; `last_message`: the turn counted last; `message_parts`: for each message counted after the opening one, the part of the plan it came to ("" for none) |
| `coaching_code_findings`, `coaching_code_pack_copies`, `coaching_code_epochs` | `find-N`, `pc-N`, `epoch-N` | code records, create-only |
| `coaching_code_pack_copies/{pc-N}/parts/{part}` | the part's name (`grammar-a1`, `lists-a1`, `registers`, `order-a1`: the steps a half-level is taught in, by `ST103` ids code makes; the copy's `parts` lists them) | `part`, `records`: the pack's records of that part as the type gave them, maps; written in the copy's own transaction, create-only |
| `coaching_code_return_marks`, `coaching_code_contacts_in` | `brk-N` / `silence:<day>` / `sittings:<day>`; `{yyyy-mm-dd}:{origin}` | code records, create-only by key |
| `coaching_code_day_claims` | `{yyyy-mm-dd}` | the day claim: `state` claimed → started → sent, released retaken with `attempt` + 1; `invited`: the message reached the client and offered the sitting |
| `coaching_current/{attribute}` and `coaching_current/{attribute}/keys/{key}` (`keyed: open`) | the attribute, the key | the projection: `attribute`, `key`, `values` (the records in force; a list keeps its open entries and 50 closed; `let_go`, of a type that declares open points, is such a list: `thing`, with the reason in `why`), `anchors` (`by_step`, `by_value`); the coach's answer to a plan finding is `finding/keys/{find-N}`, and `plan_check` (`status`, `plan`, `version`, `milestone`, `held`: the other milestones that held at the save, when any, `failures`) anchors its latest pending record by value; its history holds each version's check, a later record of a plan being that check's status |
| `coaching_current/_latest_evidence`, `_pointer`, `_claims`, `_mirror`, `_plan_run`, `_exit_plan`, `_exit_sitting`, `_last_note` | fixed | the newest evidence per kind, the next plan line with its `plan`, `version` and `attempt` (`line` null once the unit's last line is done), the day tick's guard (`last_claimed_on`), the mode mirror's mark (`mode`, `generation`, `day`), the plan run's mark (`state`, `at`, `task`, `cause`; operational, it lapses by itself), the record-kind exits' anchors, the newest note per step (the step at work follows a note-only call); `_talk_read` is a retired name, written by nothing (`../04_solution_strategy/decisions/project_fold_passes.md`) |
| `coaching_current/_ids/counters/{counter}` | a record kind's value or a list attribute's key | `next`: the number the next id gets |

One collection per client, `{p}coaching_client_days` (`EnvironmentConfig.coaching_client_days_collection`), id
`{user_id}:{yyyy-mm-dd}`: `sent`, the slugs whose daily message that client day counted across the client's
programmes. A calendar day is stored as its ISO string, a wall time as `hh:mm:ss`, an instant as a timestamp, an
integer as a 64-bit integer.

### 3.8b Language packs

What Learning's courses teach from (`../04_solution_strategy/decisions/coaching_packs_in_firestore.md`). Written only by
`python -m scripts.coaching.language_pack` through `FirestoreCoachingPackStore` (its module docstring defines the layout);
the main service reads it once, at start (`src/composition/language_pack_start.py`). No user's data, so in no export and in no account deletion. Versions are create-only and
nothing is deleted: no TTL policy. No composite index.

| Path | Id | What it holds |
| :--- | :--- | :--- |
| `{p}language_packs` (`EnvironmentConfig.language_packs_collection`) | the language code | the passport: `code`, `names`, `highest` (the highest version ever stored), `in_force` (the version by layout number), `updated_at` |
| `versions` below it | the version number | `version`, `layout`, `about` (the first-language layers), `ids` (every record id, in the pack's order), `parts` (the parts' names, in order), `created_at` |
| `parts` below a version | the part's name | `part`, `records`, as in a course's own copy (§3.8a) |

### 3.9 Owner inbox

| Collection | Doc id | Model / code |
| :--- | :--- | :--- |
| `{p}owner_inbox` (one item of any registered type: `state` one of `received`, `pending`, `done`, `discarded`, `expired`, `failed` (a failed item names its `failed_step`), the type-owned `payload` (a voice note: header fields, transcript, `file_path` of its verbatim workspace file; an envelope from the intake `/inbox-mcp`, the money transaction: `text`, `attachments` (a list of refs `{path, kind, size, name, sha256}`, never the bytes: each file is a media-bucket object at `owner-inbox/<user>/<type>/<item_id>/<n>-<sha16>.<ext>`, kept until the bucket's 30-day rule, since the inbox secretary's batches name it), `client_id`, `client_name`; its `source_id` is a fresh random id, every envelope its own item), `effect_ref` (what the hand-over made; for an envelope box, the inbox secretary's batch name), `attempts`, `read_note` (why a handed item was not fully read, a code the Cabinet localises, written at the hand-over from the type's `HandOutcome.notes`: the inbox secretary's `letter_refused`, `nothing_readable`, or the first unread attachment's `gone`, `not_owned`, a read status or `conversion`; null: read or unknown); a final item (`done`, `discarded`, `expired`) carries `purge_after`, an open one never, no field named `expires_at`; phase-1 documents may still hold the removed proposal fields, which a read drops) | `item_id`, derived from user, type and source id | `OwnerInboxItem`, `src/domain/owner_inbox.py`; `src/adapters/firestore_owner_inbox_repository.py`; `../10_rfcs/VOICE_NOTES_RFC.md` §9 |
| `{p}owner_inbox_tombstones` (the id, user, type, source id and body hash of a purged item, so a late duplicate never makes a second item) | `item_id` | same adapter; RFC §7.3 |
| `{p}owner_inbox_schedules` (per user and type: next due run `due_at`, `last_run_at`, the run lock, `failed_runs` (runs in a row whose hand-over did not start), the Cabinet's run display (`requested_at`: a Process now whose task has not taken the lock yet; `run_done`/`run_total`: the holding run's progress, both cleared when a run takes the lock; `last_result` `{finished_at, handed, not_read, left}`: the last run that had items; the schedule never reads them), and for a type with a default skill (`voice-notes`, an envelope box's own, e.g. `money-inbox`) `skill_seeded_at` and `skill_seed_refusal`, the marker that it was seeded once for the user; the core stores them and never reads them) | user and type | `InboxScheduleState`, `src/domain/owner_inbox.py`; same adapter; RFC §9.5 |
| `{p}owner_inbox_deliveries` (the delivery ledger: one record per posted `$inbox` picker, with its rows (one per item type) and the message ref to redraw; expires on `purge_after`, 30 days after it was shown) | `showing_id` | `src/domain/owner_inbox_delivery.py`; `src/adapters/firestore_owner_inbox_delivery_ledger.py`; RFC §9.7 |
| `{p}owner_inbox_keys` (the intake's inbox keys, a program's credential for `/inbox-mcp`: `connection_id`, `user_id`, `account_id`, `box`, the owner's `label`, `created_at`, `last_used_at` (at most once a day); no raw key and no digest in any field; a revoked key is deleted, so no revocation field and no TTL; queried by single equalities on `user_id` and `connection_id`) | the key's keyed digest (`SECRET_DIGEST_KEY`, purpose `inbox_key`) | `InboxKey`, `src/domain/inbox_key.py`; `src/adapters/firestore_inbox_key_store.py`; `../04_solution_strategy/decisions/owner_inbox_single_intake.md` |

No TTL policy on the first three: a purge deletes an item and writes its tombstone in one step, so the inbox tick
deletes in code (`config/ttl_registry.json` rows marked `janitor`). The delivery ledger expires by a TTL policy on
`purge_after`.

## 4. Adding a collection

1. Add a property to `EnvironmentConfig` returning `f"{self.firestore_collection_prefix}<name>"`, with a docstring
   saying what the collection holds and its document id.
2. Declare every index it needs in `config/firestore.indexes.json` and have it `READY` before the code ships.
3. Decide on expiry. A field a TTL policy should act on is named `expires_at` or `purge_after` and registered in
   `config/ttl_registry.json`; any other field gets another name.
4. Add a row here.
