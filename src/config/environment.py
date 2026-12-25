from enum import Enum
import os


class Environment(Enum):
    """Environment types for Alek-Core."""
    DEVELOPMENT = "development"
    PRODUCTION = "production"
    TEST = "test"


class EnvironmentConfig:
    """
    Central environment configuration manager.

    Provides environment detection and environment-specific settings
    to ensure proper isolation between development and production.
    """

    def __init__(self):
        self.env = self._detect_environment()

    def _detect_environment(self) -> Environment:
        """
        Detect current environment from APP_ENV variable.

        Returns:
            Environment enum value
        """
        env_str = os.getenv("APP_ENV", "development").lower()

        # Map string to enum
        env_map = {e.value: e for e in Environment}
        return env_map.get(env_str, Environment.DEVELOPMENT)

    @property
    def is_production(self) -> bool:
        """Check if running in production environment."""
        return self.env == Environment.PRODUCTION

    @property
    def is_development(self) -> bool:
        """Check if running in development environment."""
        return self.env == Environment.DEVELOPMENT

    @property
    def is_test(self) -> bool:
        """Check if running in test environment."""
        return self.env == Environment.TEST

    @property
    def firestore_collection_prefix(self) -> str:
        """
        Get Firestore collection prefix for environment isolation.

        Returns:
            Empty string for production, prefixed for others (e.g., "dev_")
        """
        return "" if self.is_production else f"{self.env.value}_"

    @property
    def firestore_database_id(self) -> str:
        """
        Get Firestore database ID.

        Both dev and prod use the 'us-production' named database.
        The '(default)' database is not used.

        Returns:
            Database ID from FIRESTORE_DATABASE env var, default 'us-production'
        """
        return os.getenv("FIRESTORE_DATABASE", "us-production")

    @property
    def use_oauth_collections(self) -> bool:
        """
        Check if OAuth collections should be used (_oauth suffix).

        Set USE_OAUTH_COLLECTIONS=true to use OAuth schema collections.
        Default: False (use original collections)

        Returns:
            True if OAuth collections should be used
        """
        return os.getenv("USE_OAUTH_COLLECTIONS", "false").lower() == "true"

    # =========================================================================
    # Semantic Collection Names (decisions/collection_prefix_retained.md)
    # =========================================================================

    # --- Domain Collections (Versioned) ---

    @property
    def domain_users_collection(self) -> str:
        """
        Get domain users collection (v2 schema).
        Dev: development_domain_users_v2
        Prod: domain_users_v2
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_users_v2"

    @property
    def domain_accounts_collection(self) -> str:
        """
        Get domain accounts collection (v2 schema).
        Dev: development_domain_accounts_v2
        Prod: domain_accounts_v2
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_accounts_v2"

    @property
    def domain_facts_collection(self) -> str:
        """
        Get domain facts collection (v2 schema).
        Dev: development_domain_facts_v2
        Prod: domain_facts_v2
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_facts_v2"

    @property
    def domain_prompt_tokens_collection(self) -> str:
        """
        Get domain prompt tokens collection base (v3 schema).
        Actual collections will have _system and _user suffixes.
        Dev: development_domain_prompt_tokens_v3
        Prod: domain_prompt_tokens_v3
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_prompt_tokens_v3"

    @property
    def domain_prompt_blueprints_collection(self) -> str:
        """
        Get domain prompt blueprints collection (v3 schema).
        Dev: development_domain_prompt_blueprints_v3
        Prod: domain_prompt_blueprints_v3
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_prompt_blueprints_v3"

    @property
    def domain_prompt_profiles_collection(self) -> str:
        """
        Get domain prompt agent profiles collection (v3 schema).
        Dev: development_domain_prompt_profiles_v3
        Prod: domain_prompt_profiles_v3
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_prompt_profiles_v3"

    @property
    def domain_prompt_overrides_collection(self) -> str:
        """
        Get domain prompt user overrides collection (v3 schema).
        Dev: development_domain_prompt_overrides_v3
        Prod: domain_prompt_overrides_v3
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_prompt_overrides_v3"

    @property
    def domain_invite_codes_collection(self) -> str:
        """
        Get invite codes collection (v2: doc id = keyed digest of the code; the v1 collection is never read).
        Dev: development_invite_codes_v2
        Prod: invite_codes_v2
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}invite_codes_v2"

    @property
    def domain_whitelist_collection(self) -> str:
        """
        Get domain whitelist collection (v1 schema).
        Dev: development_domain_whitelist_v1
        Prod: domain_whitelist_v1
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_whitelist_v1"

    @property
    def system_config_collection(self) -> str:
        """
        Get the system configuration collection: one document holding the SYSTEM level of configuration
        (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3).
        Dev: development_system_config_v1
        Prod: system_config_v1
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}system_config_v1"

    # --- Email Indexing Collections ---

    @property
    def domain_email_facts_collection(self) -> str:
        """
        Get domain email facts collection (v1 schema).
        Dev: development_domain_email_facts_v1
        Prod: domain_email_facts_v1
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}domain_email_facts_v1"

    # --- Voice Companion Collections ---

    @property
    def voice_tickets_collection(self) -> str:
        """
        Voice-call tickets and the one-call-per-user marker, both short-TTL
        (FirestoreEphemeralStore). RFC: docs/10_rfcs/VOICE_COMPANION_RFC.md §3, §4.6.
        Dev: development_voice_tickets
        Prod: voice_tickets
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}voice_tickets"

    @property
    def credentials_collection(self) -> str:
        """
        Integration credentials (Gmail, Google Tasks, Microsoft To Do, OneDrive). Doc id = {user_id}:{credential_id};
        tokens and the account label are one CipherPort ciphertext (SECRETS_AT_REST_RFC §2.3). A new collection: the
        old plaintext `oauth_credentials` is never read (§2.7).
        Dev: development_credentials
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}credentials"

    @property
    def mcp_oauth_clients_collection(self) -> str:
        """
        MCP OAuth clients (RFC 7591 DCR-registered clients). Doc id = client_id; client_secret is CipherPort
        ciphertext (SECRETS_AT_REST_RFC §2.2). A new collection: the old plaintext `mcp_oauth_clients` is never read.
        Dev: development_mcp_clients
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}mcp_clients"

    @property
    def mcp_auth_codes_collection(self) -> str:
        """
        MCP short-lived authorization codes. Doc id = keyed digest of the code (SECRETS_AT_REST_RFC §2.5). TTL ~10min.
        Dev: development_mcp_auth_codes
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}mcp_auth_codes"

    @property
    def mcp_refresh_tokens_collection(self) -> str:
        """
        MCP refresh tokens (rotated on use). Doc id = sha256(token).
        Dev: development_mcp_refresh_tokens
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}mcp_refresh_tokens"

    @property
    def email_indexing_state_collection(self) -> str:
        """
        Get email indexing state collection (cursor tracking per user/provider).
        Dev: development_email_indexing_state
        Prod: email_indexing_state
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}email_indexing_state"

    @property
    def email_exclusions_collection(self) -> str:
        """
        Get email exclusions collection (sender/domain/subject skip patterns).
        Dev: development_email_exclusions
        Prod: email_exclusions
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}email_exclusions"

    @property
    def email_indexing_jobs_collection(self) -> str:
        """
        Get email indexing jobs collection (job journal per indexing run).
        Dev: development_email_indexing_jobs_v1
        Prod: email_indexing_jobs_v1
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}email_indexing_jobs_v1"

    @property
    def email_reader_pages_collection(self) -> str:
        """
        Get the email scan reader's daily page counter (one document per user, overwritten each UTC day).
        Dev: development_email_reader_pages
        Prod: email_reader_pages
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}email_reader_pages"

    @property
    def task_search_index_collection(self) -> str:
        """
        Task search index (thin vector index; source of truth is MS To Do).
        Dev: development_task_search_index
        Prod: task_search_index
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}task_search_index"

    @property
    def task_config_collection(self) -> str:
        """
        Per-user tasks integration config (primary list ID + subscriptions).
        Dev: development_task_config
        Prod: task_config
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}task_config"

    @property
    def user_notification_state_collection(self) -> str:
        """
        Last active messaging channel per user (platform + channel_id).
        Dev: development_user_notification_state
        Prod: user_notification_state
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}user_notification_state"

    @property
    def orchestrator_notes_collection(self) -> str:
        """
        Orchestrator notepad — short-lived cross-turn notes written by Quick/Smart.
        Dev: development_orchestrator_notes
        Prod: orchestrator_notes
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}orchestrator_notes"

    @property
    def external_tasks_collection(self) -> str:
        """
        External task queue: one document per task (EXTERNAL_TASK_QUEUE_RFC §5.1). Dev: development_external_tasks
        """
        return f"{self.firestore_collection_prefix}external_tasks"

    @property
    def external_task_results_collection(self) -> str:
        """
        External task results, create-only, apart from the task (§5.1). Dev: development_external_task_results
        """
        return f"{self.firestore_collection_prefix}external_task_results"

    @property
    def external_workers_collection(self) -> str:
        """
        Registered external workers, doc id `{user_id}:{worker_id}` (§5.1). Dev: development_external_workers
        """
        return f"{self.firestore_collection_prefix}external_workers"

    @property
    def external_worker_keys_collection(self) -> str:
        """
        External worker keys, doc id = the key's keyed digest (§5.1, §5.6). Dev: development_external_worker_keys
        """
        return f"{self.firestore_collection_prefix}external_worker_keys"

    @property
    def skills_collection(self) -> str:
        """
        Custom agent skills. Dev: development_skills
        """
        return f"{self.firestore_collection_prefix}skills"

    @property
    def skill_drafts_collection(self) -> str:
        """
        Draft skills awaiting the owner's `$skill save` confirmation. Dev: development_skill_drafts
        """
        return f"{self.firestore_collection_prefix}skill_drafts"

    @property
    def memory_fact_drafts_collection(self) -> str:
        """
        Proposed memory facts awaiting the owner's `$memory save`. Dev: development_memory_fact_drafts
        """
        return f"{self.firestore_collection_prefix}memory_fact_drafts"

    @property
    def project_drafts_collection(self) -> str:
        """
        Project drafts awaiting the owner's Save or `$project save` (one store for every kind: today the Brief and
        `rules.md`). Dev: development_project_drafts
        """
        return f"{self.firestore_collection_prefix}project_drafts"

    @property
    def drive_index_records_collection(self) -> str:
        """
        User-drive index records, one per drive item (USER_DRIVE_INDEXING_RFC §3.2).
        Dev: development_drive_index_records
        """
        return f"{self.firestore_collection_prefix}drive_index_records"

    @property
    def drive_index_chunks_collection(self) -> str:
        """
        User-drive index chunks, children of a record (USER_DRIVE_INDEXING_RFC §3.3, §24.6).
        Dev: development_drive_index_chunks
        """
        return f"{self.firestore_collection_prefix}drive_index_chunks"

    @property
    def drive_index_hints_collection(self) -> str:
        """
        User-drive passage-hint documents, one per chunk with hints (USER_DRIVE_INDEXING_RFC §25.2.2).
        Dev: development_drive_index_hints
        """
        return f"{self.firestore_collection_prefix}drive_index_hints"

    @property
    def drive_model_usage_collection(self) -> str:
        """
        User-drive model usage per month and the initial-build allowance; a purge keeps them
        (USER_DRIVE_INDEXING_RFC §25.4.5). Dev: development_drive_model_usage
        """
        return f"{self.firestore_collection_prefix}drive_model_usage"

    @property
    def drive_transcript_jobs_collection(self) -> str:
        """
        Transcript job documents, one per media file in flight, with a `windows` subcollection of window results
        (USER_DRIVE_INDEXING_RFC §27.3, §27.5). Dev: development_drive_transcript_jobs
        """
        return f"{self.firestore_collection_prefix}drive_transcript_jobs"

    @property
    def drive_transcript_batches_collection(self) -> str:
        """
        Provider batch documents, one per submitted batch (USER_DRIVE_INDEXING_RFC §27.5, G10).
        Dev: development_drive_transcript_batches
        """
        return f"{self.firestore_collection_prefix}drive_transcript_batches"

    @property
    def drive_transcripts_collection(self) -> str:
        """
        The transcript store under the content key, sharded into a `parts` subcollection when large
        (USER_DRIVE_INDEXING_RFC §27.4, §27.8 b). Dev: development_drive_transcripts
        """
        return f"{self.firestore_collection_prefix}drive_transcripts"

    @property
    def drive_transcript_windows_subcollection(self) -> str:
        """
        Window results under a transcript job (`{jobs}/{id}/windows/{index}`, plan G11). Env-prefixed because
        Firestore collection-group ids are not scoped by parent. Dev: development_drive_transcript_windows
        """
        return f"{self.firestore_collection_prefix}drive_transcript_windows"

    @property
    def drive_transcript_parts_subcollection(self) -> str:
        """
        Shards of a large stored transcript (`{store}/{id}/parts/{token}-{n}`, USER_DRIVE_INDEXING_RFC §27.4).
        Env-prefixed for the same reason as the windows. Dev: development_drive_transcript_parts
        """
        return f"{self.firestore_collection_prefix}drive_transcript_parts"

    @property
    def drive_sync_state_collection(self) -> str:
        """
        User-drive sync state, one per user (USER_DRIVE_INDEXING_RFC §3.5).
        Dev: development_drive_sync_state
        """
        return f"{self.firestore_collection_prefix}drive_sync_state"

    @property
    def drive_mirror_roots_collection(self) -> str:
        """
        The transcript mirror's root documents, one per user and drive (`{user_id}:{drive_id}`); no purge deletes them
        (USER_DRIVE_INDEXING_RFC §27.9.2). Dev: development_drive_mirror_roots
        """
        return f"{self.firestore_collection_prefix}drive_mirror_roots"

    @property
    def drive_transcript_mirror_collection(self) -> str:
        """
        The transcript mirror's ledger, one document per mirrored file, source folder and archive folder; no purge
        deletes it (USER_DRIVE_INDEXING_RFC §27.9.3). Dev: development_drive_transcript_mirror
        """
        return f"{self.firestore_collection_prefix}drive_transcript_mirror"

    @property
    def drive_notes_collection(self) -> str:
        """
        The owner's notes on drive items, one document per noted item with a `versions` subcollection
        (DRIVE_FILE_NOTES_RFC §3.1, §3.2). Durable: no purge deletes it; an account deletion must.
        Dev: development_drive_notes
        """
        return f"{self.firestore_collection_prefix}drive_notes"

    @property
    def drive_note_erase_requests_collection(self) -> str:
        """
        Pending drive-note erase requests under `{user_id}:{code}`, short-lived (a TTL policy on `expires_at`;
        DRIVE_FILE_NOTES_RFC §4.8). Dev: development_drive_note_erase_requests
        """
        return f"{self.firestore_collection_prefix}drive_note_erase_requests"

    @property
    def drive_links_collection(self) -> str:
        """
        The drive connector's one-time download links, one document per link under the keyed digest of its id
        (DRIVE_MCP_CONNECTOR_RFC §8); short-lived (a TTL policy on `purge_after`). Dev: development_drive_links
        """
        return f"{self.firestore_collection_prefix}drive_links"

    @property
    def drive_connections_collection(self) -> str:
        """
        Drive connections, one document per mounted drive under `{user_id}:{connection_id}`; never deleted (a
        DISCONNECTED document keeps its ref tag reserved; MULTI_DRIVE_RFC §4.4). Dev: development_drive_connections
        """
        return f"{self.firestore_collection_prefix}drive_connections"

    @property
    def drive_user_settings_collection(self) -> str:
        """
        The user's drive settings that are not one connection's (the primary pointer), under `{user_id}`
        (MULTI_DRIVE_RFC §4.4, E2). Dev: development_drive_user_settings
        """
        return f"{self.firestore_collection_prefix}drive_user_settings"

    @property
    def oauth_flows_collection(self) -> str:
        """
        Pending integration connect flows under `oauth_flow:<keyed digest of the state>`, single use, ten minutes
        (MULTI_DRIVE_RFC §5.2; a TTL policy on `expires_at` sweeps the abandoned ones). Dev: development_oauth_flows
        """
        return f"{self.firestore_collection_prefix}oauth_flows"

    @property
    def device_sessions_collection(self) -> str:
        """
        Cabinet device sessions, doc id = the random `sid` (CABINET_DEVICE_SESSIONS_RFC §7.1): the rotating refresh
        secret's SHA-256, never the secret; queried by `user_id` equality only. A TTL policy on `purge_after` sweeps the
        unused ones. Dev: development_auth_device_sessions_v1
        """
        return f"{self.firestore_collection_prefix}auth_device_sessions_v1"

    @property
    def passkeys_collection(self) -> str:
        """
        Cabinet passkeys, doc id = the SHA-256 hex of the credential id (CABINET_DEVICE_SESSIONS_RFC §7.3): the public
        key and its signature counter, never a secret; queried by `user_id` equality only; no TTL (a revoked passkey
        stays as a record). Dev: development_auth_passkeys_v1
        """
        return f"{self.firestore_collection_prefix}auth_passkeys_v1"

    @property
    def passkey_challenges_collection(self) -> str:
        """
        Pending passkey ceremonies under `passkey_challenge:<SHA-256 of the nonce>`, single use, five minutes
        (CABINET_DEVICE_SESSIONS_RFC §7.3; a TTL policy on `expires_at` sweeps the abandoned ones).
        Dev: development_auth_passkey_challenges
        """
        return f"{self.firestore_collection_prefix}auth_passkey_challenges"

    @property
    def facts_pin_collection(self) -> str:
        """
        Opt-in facts PIN records, doc id = user_id (CABINET_DEVICE_SESSIONS_RFC §7.7): the keyed digests of the PIN and
        the duress code (never a code), the wrong-attempt counter and a pending reset; no TTL.
        Dev: development_facts_pin_v1
        """
        return f"{self.firestore_collection_prefix}facts_pin_v1"

    @property
    def geo_mark_links_collection(self) -> str:
        """
        Pending `$geo` links under `geo_link:<keyed digest of the link id>`, single use, ten minutes (GEO_MARKS_RFC
        §4.5; a TTL policy on `expires_at` sweeps the unused ones). Dev: development_geo_mark_links
        """
        return f"{self.firestore_collection_prefix}geo_mark_links"

    # --- Infrastructure Collections (Stable) ---

    @property
    def sessions_collection(self) -> str:
        """
        Get sessions collection (infrastructure).
        Dev: development_sessions
        Prod: sessions
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}sessions"

    @property
    def consolidation_queue_collection(self) -> str:
        """
        Get consolidation queue collection (infrastructure).
        Dev: development_consolidation_queue
        Prod: consolidation_queue
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}consolidation_queue"

    @property
    def event_dedup_collection(self) -> str:
        """
        Get event deduplication collection (infrastructure).
        Dev: development_event_dedup
        Prod: event_dedup
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}event_dedup"

    @property
    def worker_task_dedup_collection(self) -> str:
        """
        Claims on Cloud Tasks agent_execution deliveries, keyed by task name, so a
        redelivered task is not executed twice (Cloud Tasks is at-least-once).
        Dev: development_worker_task_dedup
        Prod: worker_task_dedup
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}worker_task_dedup"

    @property
    def memory_write_leases_collection(self) -> str:
        """
        Per-account memory-write lease, doc id = account id (FACT_LIFECYCLE_RFC D9). No TTL policy:
        the field is `lease_until`, never `expires_at`. Dev: development_memory_write_leases
        """
        return f"{self.firestore_collection_prefix}memory_write_leases"

    @property
    def fact_lifecycle_daily_collection(self) -> str:
        """
        Per-account, per-UTC-day fact lifecycle numbers, doc id `<account_id>:<YYYY-MM-DD>` (FACT_LIFECYCLE_RFC D10).
        No TTL policy: no field is named `expires_at`. Dev: development_fact_lifecycle_daily
        """
        return f"{self.firestore_collection_prefix}fact_lifecycle_daily"

    @property
    def fact_lifecycle_lines_collection(self) -> str:
        """
        One mark per UTC day, doc id `<YYYY-MM-DD>`: the daily ops line was claimed. Kept apart from the daily
        collection so a mark is never read as an account row. No TTL policy. Dev: development_fact_lifecycle_lines
        """
        return f"{self.firestore_collection_prefix}fact_lifecycle_lines"

    @property
    def fact_lifecycle_run_collection(self) -> str:
        """
        The janitor's run guard: one document, doc id `sweep`, fields `run_owner`, `run_until`, `acquired_at`. No TTL
        policy: no field is named `expires_at`; an expired guard stays until the next run takes it over.
        Dev: development_fact_lifecycle_run
        """
        return f"{self.firestore_collection_prefix}fact_lifecycle_run"

    @property
    def fact_review_questions_collection(self) -> str:
        """
        The memory review's questions, one per fact, doc id = question id (Facts S4 plan §2.2). A closed question expires
        (`FirestoreFactReviewStore` says how); no field is named `expires_at`. Dev: development_fact_review_questions
        """
        return f"{self.firestore_collection_prefix}fact_review_questions"

    @property
    def person_cards_collection(self) -> str:
        """
        People cards (fact profile RFC §7): one document per person the facts mention often, doc id `<account_id>:<card_key>`.
        A retrieval index entry rebuilt by code at the end of every profile step; never a fact, never in a prompt.
        Dev: development_person_cards
        """
        return f"{self.firestore_collection_prefix}person_cards"

    @property
    def confirmed_people_collection(self) -> str:
        """
        The owner-confirmed people list (fact profile RFC §4.5): one document per account, doc id `<account_id>`. Written only
        from the owner's confirmation; read by the profiler. Dev: development_confirmed_people
        """
        return f"{self.firestore_collection_prefix}confirmed_people"

    @property
    def profile_answers_collection(self) -> str:
        """
        The owner's answers to profile questions (fact profile RFC §4.7): one document per account, doc id `<account_id>`.
        Written only from the owner's answer; read by the profile step. Dev: development_profile_answers
        """
        return f"{self.firestore_collection_prefix}profile_answers"

    @property
    def fact_review_messages_collection(self) -> str:
        """
        The memory review's message records (Facts S4 plan §2.2): the weekly digest's claim, doc id `<user_id>:digest:<iso_week>`
        (once per ISO week), and the quote translations, doc id `<account_id>:quote:<language>:<source_digest>`. A record expires (`FirestoreFactReviewStore` says how); no field is named
        `expires_at`. Dev: development_fact_review_messages
        """
        return f"{self.firestore_collection_prefix}fact_review_messages"

    @property
    def audio_transcripts_collection(self) -> str:
        """
        Transcripts of opened chat audio, doc id `<account_id>:<key>` (the key: content hash + transcriber model;
        EXTERNAL_FILES_RFC §4.4 P21). Fields `text`, `account_id`, `written_at`, `purge_after`; the collection's TTL
        policy is on `purge_after` (90 days; the chat upload itself is deleted by the bucket lifecycle after 30 days). Dev: development_audio_transcripts
        """
        return f"{self.firestore_collection_prefix}audio_transcripts"

    @property
    def fact_review_state_collection(self) -> str:
        """
        The memory review's state, one per account, doc id = account id (Facts S4 plan §2.2). No TTL policy and no field
        named `expires_at`. Dev: development_fact_review_state
        """
        return f"{self.firestore_collection_prefix}fact_review_state"

    @property
    def memory_inbox_collection(self) -> str:
        """
        The memory inbox (MCP_MEMORY_SUBMISSIONS_RFC §6.1): the submissions outside assistants sent and the candidates triage
        made of them, two kinds under one `status` field. A closed record carries `purge_after`, the collection's TTL
        policy field; no field is named `expires_at`. Dev: development_memory_inbox
        """
        return f"{self.firestore_collection_prefix}memory_inbox"

    @property
    def memory_inbox_state_collection(self) -> str:
        """
        The memory inbox's state, one per user, doc id = user id (MCP_MEMORY_SUBMISSIONS_RFC §6.2): the triage and final
        rhythm and the day's received count. No TTL policy and no field named `expires_at`. Dev: development_memory_inbox_state
        """
        return f"{self.firestore_collection_prefix}memory_inbox_state"

    @property
    def owner_inbox_collection(self) -> str:
        """
        The owner inbox's items (VOICE_NOTES_RFC §9.2), doc id derived from (user, type, source id). A final item carries
        `purge_after`; the inbox's tick deletes it in code (leaving a tombstone), so there is NO TTL policy here and no
        field named `expires_at`. Dev: development_owner_inbox
        """
        return f"{self.firestore_collection_prefix}owner_inbox"

    @property
    def owner_inbox_tombstone_collection(self) -> str:
        """
        Ids of purged owner inbox items, kept with their body hash until 90 days after receipt so a late duplicate is
        recognised (VOICE_NOTES_RFC §7.3, §15); same doc id as the item. Deleted by the tick past `purge_after`; no TTL
        policy. Dev: development_owner_inbox_tombstones
        """
        return f"{self.firestore_collection_prefix}owner_inbox_tombstones"

    @property
    def owner_inbox_schedule_collection(self) -> str:
        """
        The owner inbox's schedule state, one per (user, type), doc id `<user_id>:<type_id>` (VOICE_NOTES_RFC §9.5):
        `due_at`, the last run, the run lock, the count of runs in a row whose hand-over did not start. No TTL policy and no field named
        `expires_at`. Dev: development_owner_inbox_schedules
        """
        return f"{self.firestore_collection_prefix}owner_inbox_schedules"

    @property
    def owner_inbox_delivery_collection(self) -> str:
        """
        The owner inbox's delivery ledger, one record per posted `$inbox` picker, doc id = `showing_id` (VOICE_NOTES_RFC
        §9.7, §14). `purge_after` is the picker's from the start (30 days after it was shown); a TTL policy on `purge_after` deletes the record (created by the owner at deploy, see the TTL
        registry). No field named `expires_at`. Dev: development_owner_inbox_deliveries
        """
        return f"{self.firestore_collection_prefix}owner_inbox_deliveries"

    @property
    def inbox_keys_collection(self) -> str:
        """
        The owner inbox intake's keys (`domain/inbox_key.py`), doc id = the key's keyed digest. A revoked key is deleted;
        no TTL policy and no field named `expires_at`. Dev: development_owner_inbox_keys
        """
        return f"{self.firestore_collection_prefix}owner_inbox_keys"

    @property
    def long_turns_collection(self) -> str:
        """
        Long chat turns (LONG_RUNNING_TURNS_RFC §5.4). Dev: development_long_turns
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}long_turns"

    @property
    def projects_collection(self) -> str:
        """
        Project channels (PROJECT_CHANNELS_RFC §5.2): one record per user and project, doc id `{user_id}:{slug}`, with
        the subcollections `turns/{seq:09d}`, `turn_ids/{sha256(turn_id)}`, `state/snapshot` and
        `state/baseline_{digest}`, `folds/pending` (with `folds/pending/paths/{digest}`) and `folds/blocked`, and
        `frames/last_owner` and `frames/prefix`; a text past the inline limit is split under its document's `chunks/{version}.{n}`. The
        layout: `FirestoreProjectStore`'s module docstring. No TTL policy.
        Dev: development_projects
        """
        return f"{self.firestore_collection_prefix}projects"

    @property
    def coaching_client_days_collection(self) -> str:
        """
        The coaching platform's one per-client collection (COACHING_PLATFORM_RFC §5.2.2, §5.4.7): doc id
        `{user_id}:{yyyy-mm-dd}`, `sent` (the slugs whose daily message that client day counted, across all the
        client's programmes). Every other coaching collection is a subcollection of the project record
        (`FirestoreCoachingStore`'s module docstring). No TTL policy.
        Dev: development_coaching_client_days
        """
        return f"{self.firestore_collection_prefix}coaching_client_days"

    @property
    def language_packs_collection(self) -> str:
        """
        The language packs the Learning type teaches from (decisions/coaching_packs_in_firestore.md): doc id the language
        code, the versions and their parts under it (`FirestoreCoachingPackStore`'s module docstring). No user's data.
        No TTL policy.
        Dev: development_language_packs
        """
        return f"{self.firestore_collection_prefix}language_packs"

    @property
    def user_context_collection(self) -> str:
        """
        Get user context cache collection (infrastructure).
        Dev: development_user_context
        Prod: user_context
        """
        prefix = self.firestore_collection_prefix
        return f"{prefix}user_context"

    # --- Legacy Compatibility (Deprecated) ---
    # TODO: Remove after full migration to Semantic Names

    @property
    def user_collection_name(self) -> str:
        return self.domain_users_collection

    @property
    def account_collection_name(self) -> str:
        return self.domain_accounts_collection

    @property
    def fact_collection_name(self) -> str:
        return self.domain_facts_collection

    @property
    def use_emulator(self) -> bool:
        """
        Check if Firestore emulator should be used.

        Returns:
            True if FIRESTORE_EMULATOR_HOST is set
        """
        return os.getenv("FIRESTORE_EMULATOR_HOST") is not None

    def get_emulator_host(self) -> str:
        """
        Get Firestore emulator host if emulator is enabled.

        Returns:
            Emulator host string or empty string
        """
        return os.getenv("FIRESTORE_EMULATOR_HOST", "")

    def __str__(self) -> str:
        """String representation for logging."""
        parts = [self.env.value]
        if self.use_emulator:
            parts.append("emulator")
        return f"{parts[0]} ({', '.join(parts[1:])})" if len(parts) > 1 else parts[0]

    def __repr__(self) -> str:
        """Detailed representation."""
        return f"EnvironmentConfig(env={self.env.value}, emulator={self.use_emulator})"


def validate_telegram_config():
    """
    Validate Telegram configuration at startup.
    
    Returns:
        Dict with token and webhook_secret if valid, None if not configured
        
    Raises:
        ValueError: If configuration is invalid
    """
    import re
    
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        return None  # Telegram not configured
    
    # Validate token format: {bot_id}:{secret}
    # Example: 1234567890:ABCdefGHIjklMNOpqrsTUVwxyz1234567
    if not re.match(r'^\d+:[A-Za-z0-9_-]{35}$', token):
        raise ValueError(
            "Invalid TELEGRAM_BOT_TOKEN format. "
            "Expected format: <bot_id>:<secret> (e.g., 1234567890:ABCdefGHIjklMNOpqrsTUVwxyz1234567)"
        )
    
    webhook_secret = os.getenv("TELEGRAM_WEBHOOK_SECRET")
    if not webhook_secret:
        raise ValueError("TELEGRAM_WEBHOOK_SECRET is required when TELEGRAM_BOT_TOKEN is set")
    
    if len(webhook_secret) < 32:
        raise ValueError(
            f"TELEGRAM_WEBHOOK_SECRET must be at least 32 characters (current: {len(webhook_secret)})"
        )
    
    return {
        "token": token,
        "webhook_secret": webhook_secret
    }
