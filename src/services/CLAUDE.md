# Services — traps

- **Text the bot did not write is sent literally** (a stored fact, a drive path, a translated acknowledgement):
  `notify_raw(literal=True)` / `send_literal`, never through the formatter agent, which would rewrite or link it.
- **`_Transcripts` belongs to the bot:** the indexer overwrites every `.md` in it, so `UserDriveService` refuses chat writes
  into the folder; keep that guard (`docs/05_building_blocks/user_drive/README.md` §4.23).
- **Drive services take a `DriveHandle`, never a user id,** and get one from `DriveConnectionService` (the one owner of
  connections and the primary). Index, chunk, hint, transcript-job and sync-state keys are `{connection_id}:…`; the usage,
  initial build, transcript store, mirror roots/ledger and notes are user- or drive-scoped on purpose
  (`user_drive/README.md` §3, "Keys by scope"). A `drive:` ref without a tag is never resolved ("search again").
- **Parsing goes through the sandbox light service** (`SandboxContentExtractor`, `docs/05_building_blocks/file_conversion/README.md`
  § Parser service); an outage is `ParserUnavailable` (`PARSER_UNAVAILABLE`), never the file's outcome. Never add an
  in-process parser to a deployed composition.
- **A cache filled after an awaited read and cleared by a sync invalidation guards its write-back with a version counter**
  read before the await and compared right before the write (no await between them), not an asyncio.Lock: a lock cannot stop
  a read that began before the invalidation from writing its old value back (`ChannelBindingService._versions`,
  `PromptAssemblyService._cache_epoch`; P15-S2).

## Prompt and provider resolution

- **Caching is decided by the manifest `agent_type`, not the prompt-token key.** `AgentContextBuilder` asks
  `PromptCacheStrategy.resolve` with `web_search`, but `CACHEABLE_AGENTS` lists `websearch` (the key `WebSearchAgent` passes to
  `build_for_agent`), so web search is never cached. `LLMResponse.cache_metadata` is never filled: there are no hit metrics and
  no TTL control.
- **`ValueError` from `SecurityPort.validate` is the injection block signal** and `PromptAssemblyService` does not catch it:
  an injection phrase in history or facts fails the whole prompt build, so a caller of `build_for_agent` needs its own `except`.
  Prompt-token rules: `prompt_v3/CLAUDE.md`.
- **A provider outside `allowed_providers` is silently replaced by the strategy default** (`resolve_provider_name`), an unknown
  agent type silently gets the `quick` strategy (`AgentProviderStrategy.get_strategy`), and a complexity `provider_override`
  (`resolve_for_task`) is not checked against the list at all.
- **The fixed-language rule exists twice:** `LanguagePreferenceService` builds `LANG_FIXED_<code>` inline; the pure
  `domain.language.resolve_lang_token_id` is not used by it. Change both.

## Memory writes

- **Consolidation takes the account from the user's profile only,** never from the user id (`_account_to_lease`); a missing
  profile or account fails the batch. A fallback would write personal facts under the wrong key.
- **The memory-write lease is taken once per run and never re-checked before a write;** the run timeout is its only bound. A new
  memory writer takes the lease (`MemoryWriteLeasePort`), or works under a single-document precondition.
- **A broken batch that is still `pending` must not chain the next task** (`ConsolidationService._has_other_pending`): it would
  be the next run's oldest again and loop at once without end; the hourly sweep retries it.
- **Profile writes after a read are field-level** (`UserRepository.update_user_fields`): a whole-document rewrite undoes a
  concurrent lock or language change.
- **The whitelist-rejection log texts are matched by alert policies** (`OAuth sign-in rejected`, `Registering new user`;
  `docs/07_deployment/ALERTING.md`): keep the wording in `AuthenticationService`.
- **A failed search query counts as empty:** `SearchEnrichmentService._safe_results` drops it and the RRF merge runs on the rest,
  so a broken index looks like fewer facts, not an error.

## Delivery, files and notifications

- **`notify` frames `[System: …]` stay unkeyed; never wrap them** with `wrap_system`: the `[System:` prefix is what fact review
  filters on (`SYSTEM_FRAME_PREFIX`). `NotifyResult.sent` is set just before the first send (a raised send still counts); a retry
  rule uses `turn_started`, never `sent`.
- **`map_image` and `weather_image` are in `MEDIA_CONTENT_TYPES` but `RichContentService.process` has no handler for them,** so
  the user gets nothing.
- **A Slack DM needs a placeholder message before a file upload** (`notify_file_bytes`, `_send_rich_content`): the stored channel
  is a user id (`U…`) and only a send turns it into the DM channel id the upload needs.
- **The `[File: "<ref>"]` label carries the unique deduplicated ref, never the original name** (`FileConversionService`), or the
  bot opens and describes the wrong object. A delivered key's owner is the key's second path segment; gating and TTL come from
  `FileLinkService` and are repeated in `DocumentDeliveryService._TTL_SECONDS`: change both.
- **Every file opener goes through `present_text`** (`domain/document_presentation.py`); a new opener that skips it hands the
  model unmarked file text.
- **Log level feeds alerting:** a status in `SYSTEM_FAULT_STATUSES` is logged ERROR, the rest WARNING; a systemic failure logged as
  WARNING never pages anyone.
- **An email attachment is sent only after `active_kind_of`, which fails closed:** no reader, an outage or an error leaves the
  container `UNCHECKED` and the file is refused.
- **The video poll payload carries no provider:** `origin_platform` must ride every re-enqueue in `VideoGenerationPollingTask`,
  or `resolve_channel` falls through to the last active channel.

## Integrations, connections and reminders

- **Services hold no connector-kind literal and no OAuth parameter name** (`tests/unit/test_req_arch_33_credential_port_shape.py`):
  filter by `spec.kind`, never by integration; one integration has several kinds.
- **Email indexing never re-saves stored mail** (`save_batch` rewrites the whole document and would erase the card; `reindex` is
  refused). Index cursors are written only by `_finalize_cursor` after the job completes. `failed` versus `failed_auth` is chosen
  by keywords in the error text.
- **`TaskSetupService` config writes are read-modify-write:** a `TaskUserConfig` read before `set_primary_list_id_if_absent`
  must carry `primary_list_id` into the next `save_config`, or the save erases it.
- **`DriveConnectionService.set_indexing` only flips `indexing_enabled`:** turning indexing off and on again is not a rebuild.
- **A one-time reminder is claimed with `last_fired >= due` and stays until the worker deletes it,** so `list_due_reminders`
  returns it every tick; that is expected, the claim is what stops a second fire.
- **The skill catalog is not cached:** every Smart request reads all of the user's skill index docs (`SkillService.list_skills`).
- **`ExternalTaskService` is at the constructor arity cap** (12, `test_arch_constructor_arity_cap`): a new collaborator joins
  `WakeKit` or `ExternalTaskFiles`.

## Voice and geo

- **Realtime call order** (`VoiceSessionService`): a barge-in reads what was heard, then clears, cancels only if a response is
  active, then truncates (`_barge_in`); `_start_response` is the only place a response starts (`response.create` during an active
  response ends the call); a tool call of a barged-in response is answered, not run (`_CANCELLED_TOOL_CALL`); a system-note item
  is never deleted (deleting a missing item ends the call). A change of Lelik's voice or of his waiting pause goes out
  between replies, one at a time (`_ask_next_change`; a manner after the caller's wishes, `_send_manner`), and is told only on the provider's answer; under relay ownership the
  relay holds its own reply back instead (`_reply_after_pause`). Tickets are logged only through `fingerprint`.
- **A geo mark with no turn is stored as a user/model pair,** never a lone user message (`GeoMarkService._append_pair`). Logs carry
  no coordinates, addresses or raw link ids.
