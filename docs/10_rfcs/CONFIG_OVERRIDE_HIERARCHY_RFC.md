# RFC: Configuration override hierarchy — SYSTEM → ACCOUNT → USER, and the owner's administration area

**Status:** Accepted (2026-11-25); step 1 implemented (2026-11-28); S1 to S6 implemented (2026-11-29), S7 and S8 not built; revised 2026-11-29 (owner decisions §6.2: an
owner-only administration area over three editable levels replaces the "No editor" limit; steps renumbered as slices
S1–S8).
**History:** a point-in-time design record; how it works now: root [CLAUDE.md](../../CLAUDE.md) § Where things live.
Direction and the owner decisions in §6 are the owner's and final. Slices, cards and the test plan: the private
delivery plan.

## 1. Problem

Configuration is resolved bespoke, knob by knob:

- `ConfigurationService.get_effective_config` / `_merge_configs` has no production caller and has the wrong shape:
  "override if different from the default" cannot express "explicitly set to the default", and it returns the whole
  account object.
- The account level is applied through copy-paste per-field getters (search, history and cache limits, the video
  cap). Tiers, providers, thinking and model pins have no account level at all; the video cap is read at the user
  level only; the biographical and principles cache limits are read two different ways (the agent factory reads the
  user's value and hands it to consolidation, every other cache rebuild reads the account's).
- Storage is dense: a user is saved as a full `model_dump()`, and an account gets `account_defaults=UserBotConfig()`
  at creation, so "unset" is lost for every non-empty default (`agent_tiers` freezes the defaults of the save date,
  `external_tasks_enabled` stores `false` on every user).
- The agent factory's cache TTL slides on every hit: an active user never sees a Firestore edit until a restart.
- Dead fields and APIs accumulate (§5, S6).
- Every change is a hand edit in Firestore or a script run by the owner: nothing shows what a setting does, what it
  is now, where its value comes from, or whom a change reaches.

Prompts already resolve SYSTEM → ACCOUNT → USER correctly, and they do so because of three properties, not because of
the number of levels: every override level is **sparse** (absent = inherit), each setting has **one identity key**,
and a higher level can **lock** a key (`non_overridable`). This RFC copies those three properties for all
configuration and puts one owner-only editor over them.

## 2. The rule (one, for everything)

The effective value of a key is taken from the most specific level where it is set: USER, else ACCOUNT, else SYSTEM,
else the **built-in** default in code.

- The built-in is not a level anyone edits: it is the code's default, shown as a hint, and it keeps tests and a fresh
  environment working with no configuration stored.
- Levels store only what they change; removing a key returns it to inherit.
- A lock at a higher level stops lower overrides (added when a writer other than the system owner exists, §7).
- Each setting declares the levels that accept it:
  - **SYSTEM, ACCOUNT, USER** — most settings (§4.2).
  - **SYSTEM, ACCOUNT** — account resources: the biographical and principles cache limits, the cost alert threshold.
  - **SYSTEM only, not inherited** — the access whitelist (§4.5a): one global set, never resolved per user.
  - **USER only, decided by the user** — personal facts and consents: timezone, location, languages, voice
    languages, Gmail schedules, the deep-research switches, the drive copy of reports, memory-inbox triage, drive
    transcription per connection. The administration area shows them and never writes them.
  - **Code only** — the model catalogue (tier → model per provider, with its environment levers), each agent's
    allowed providers, capability gates, kill switches. Shown read-only; never stored in a level.

**Code shape.** One pure domain function walks the levels per key, and one service method,
`ConfigurationService.effective_for(user_id)`, loads the levels through their ports and returns a frozen
`EffectiveConfig` carrying, per key, the value and its source. Every consumer reads through it.

## 3. Step 1 as built: the resolver and intent availability

Terminology: what step 1 calls the SYSTEM level (`SystemConfig`, built from the agent declarations) is, in the terms
of §2, the **built-in** floor of the intent family. S1 renames it accordingly and adds the stored SYSTEM level above it
(§4.3).

### 3.1 Levels and the resolver
- `src/domain/config_resolution.py`: `resolve(system, account, user) -> EffectiveConfig`. Pure (no I/O, no logging).
  Step 1 carries one setting; S1 generalizes it to every registry key (§4.4).
- SYSTEM level: `SystemConfig.intent_access` — every **gated** intent and its default availability, built in
  composition from the agent manifest. Its key set *is* the set of gated intents: an entry at a lower level for a key
  the SYSTEM level does not declare is not a setting and is ignored.
- ACCOUNT and USER levels: `UserBotConfig.intent_access: Dict[str, bool]` on `BillingAccount.account_defaults` and on
  `UserProfile.config`. Stored sparse: only differences from the inherited value.
- `EffectiveConfig.is_intent_available(intent)`: the resolved value; an ungated intent is always available.

### 3.2 The SYSTEM default lives on the agent
- `AgentDescriptor.available_by_default: bool = True` — the default for all of the agent's intents.
- `AgentDescriptor.access_gated: bool = True` — `False` for plumbing agents that another agent calls as a step of its
  own work, whose denial would break the caller rather than remove a feature: the DOCX generator (called by the
  document planner) and the Alek gateway (called by Lelik). Their intents are never gated. The existing `internal`
  flag means "not offered to models" and is a different thing: bound-channel companions are internal and gated.

### 3.3 The service method
`ConfigurationService.effective_for(user_id)` reads the user, then the user's account, fresh on every call (no cache:
a Firestore edit applies to the next delegation).
- No account doc, no `account_id`, or no `account_defaults` → no account level.
- A read error → SYSTEM defaults and a logged warning (owner decision: not fail-closed).

### 3.4 The gate
The enforcement point is `AgentCoordinator.handle_delegation`: before dispatch it asks a fresh `effective_for` (injected
from composition) whether the intent is available, and refuses with a typed marker (`AgentResponse.error_code =
INTENT_UNAVAILABLE`, status failed). Every delegation path goes through it:

| Path | How it reaches the gate |
|---|---|
| Orchestrator tool calls (Smart, Quick, Tutor, DomainResearcher) | the delegation engine's dispatch |
| Lelik (voice) | `LelikAgent.delegate_outcome` → the delegation engine |
| Notes | its direct `handle_delegation` call |
| Bound channels | the conversation handler's direct call for a bound turn |
| ASYNC intents | at enqueue (the queued task later runs without a second check) |

Rendering of a refusal:
- The delegation engine returns a tool result `Tool error: <intent> is turned off for this user; calling it again gets
  the same answer.` — without the "correct your input and try again" line it adds to other specialist failures, since
  retrying cannot help. It names no level, so it holds whether the user, the account or a SYSTEM default turned it off.
- Notes shows the failure's error text to its model (`Tool error: <error>`) instead of "No result".
- Fan-out: the engine checks the primary intent before dispatching secondaries; a denied primary dispatches nothing.
  Denied secondaries are dropped before dispatch, so the merged answer never claims a specialist answered that was not
  asked; with none left, the primary runs as a plain single dispatch.
- Lelik checks availability itself before dispatching and returns a voice-safe note with no intent id in it (`Tool
  error: this request is turned off for this caller; asking again gets the same answer.`), the same way it refuses
  intents a voice call does not permit.
- Bound channels: a bound turn to a denied agent tells the user the agent is not available on their profile; binding
  a channel to a denied agent (`$agent`) is refused.

### 3.5 The declaration filter
Each orchestrator (Smart, Quick, Notes, Tutor, DomainResearcher, Lelik) builds its delegate tool from the intents the
coordinator returns for the current user (`AgentCoordinator.available_intents_for`), so a denied intent is not offered.
The filter is a courtesy; the gate stays the enforcement: the shared agent-selection prompt token still names every
agent. Because that token keeps describing the turned-off intents, the declaration says so when, and only when, the
profile filter removed one (a sentence telling the model not to call the intents missing from the list and to tell the
user they are turned off); other removals (Lelik's native search, Smart's external-tasks offer) do not add it. When the
filter removes every intent, Smart and Quick still declare the tool, with "none: every specialist is turned off for this
user" as its list; Tutor, DomainResearcher and Notes omit an empty tool as before.

## 4. The design: registry, levels, resolver, write service, administration area

### 4.1 Who may use it
The administration area is visible and usable only by the **system owner**: the identity the Cabinet's existing
owner-only check compares against (the docs routes' check; anyone else gets a 404, as if the page did not exist).
Account roles (`BillingAccount.iam_policy` owner / member) grant nothing here: the owner of another account is a user
like any other. An "account admin" role may enter the data model later; no UI serves it now.

### 4.2 The setting registry
One pure domain table declares every setting the area knows. A declaration holds:
- **key** — the field path in the level shape; a **family** is one declaration keyed by a member set: per agent type
  (tier, provider, thinking, model pin), per `TaskComplexity` (Smart's tier, thinking and provider by router
  complexity), per gated intent (availability);
- **value type and allowed values** — enums, ranges; a provider from that agent's allowed set; a model from the
  catalogue of the chosen provider (§4.9);
- **levels** that accept it (§2) and **where it is stored** at each: the level map (`UserProfile.config`,
  `BillingAccount.account_defaults`, the SYSTEM document) or the account entity itself (the cost alert threshold is a
  field of the account, SYSTEM + ACCOUNT only);
- **built-in source** — the code constant or function the default comes from (no copy of the value);
- **UI group, title key and hint key** — strings live in the Cabinet's string table in every UI language;
- **effect of a change** — none / evict the agent snapshot of the affected users / rebuild the biographical cache of
  the affected accounts;
- **when it applies** — next turn (read fresh), next agent build (snapshot; made "next turn" by the eviction), next
  consolidation check, next scheduled run, next call, immediately.

The area's API and screens are generated from the registry: a new setting is one declaration, never a new route or
screen. The registry also drives validation, the preview text (§4.7) and the strip tool (§4.3). A key the registry
does not declare is not a setting: the resolver ignores it at every level and the area does not show it.

### 4.3 Storage: three sparse levels of one shape
- **SYSTEM** — one new Firestore document (env-prefixed collection, `database=` like every client) behind a new port.
  Each key records its value and the built-in value it was set over (§4.6). Cached per process: the main service runs
  one instance and its write service invalidates the cache on every write; other processes that resolve
  configuration (the drive indexer, jobs) re-read it after a bounded maximum age.
- **ACCOUNT** — `BillingAccount.account_defaults`, plus the account-entity settings the registry places on the account.
- **USER** — `UserProfile.config`.

Invariants:
- Only differences are stored; removing a key is inheriting. The model default of every inheritable field is "unset"
  (`None` or an empty map), never the built-in value: `agent_tiers` defaults to `{}`, `external_tasks_enabled` to
  `None`.
- Creation paths store nothing inherited: a new account has no `account_defaults`, a new user's config holds no
  inheritable value (it stores the model defaults, which are "unset": null, an empty map).
- A write touches one target document (the SYSTEM document, one account, or one user) and only the changed keys, in
  one transaction that compares each key's stored value with the value the preview saw (§4.7).
- **Dense residue** is removed by one registry-driven strip tool (`scripts/config/strip_inherited.py --group <g>`): per
  key, a stored value equal to what the key would inherit without it is removed (an account's: the SYSTEM level, else
  the built-in; a user's: the account after its own strip, else SYSTEM, else the built-in; accounts run first), so a
  strip changes no resolved value (`--only` limits it to the keys the owner approved). A stored value that differs is
  a real override: the tool keeps it and lists it per user / account for the owner, who keeps it or removes it in the
  administration area (a differing tier is often a default frozen on the save date).
  The tool runs as a dry run with that diff first, and strips a key only after the key's readers resolve absence to
  the built-in (so each group runs it in its own slice).

### 4.4 The resolver
`resolve` walks, per registry key, USER → ACCOUNT → SYSTEM → built-in and returns `EffectiveConfig` with the value and
the source (`user`, `account`, `system`, `built-in`) of every key. Consumers read typed accessors (per group: access,
memory and context, models per agent, Smart by complexity, voice and limits), never string keys.
`ConfigurationService.effective_for(user_id)` stays the one entry point:
- A read error skips only the level that failed, with a logged warning (the step-1 decision, extended: not
  fail-closed). A failed SYSTEM read resolves USER → ACCOUNT → built-in, so an outage of the system document never
  undoes a user's or an account's own value (a denied intent stays denied); a failed user or account read resolves
  SYSTEM over the built-in, as step 1 did.
- Fresh consumers (the intent gate, the external task service, the consolidation check, the review and triage runs)
  call it per use; snapshot consumers (the agent factory and its builders) call it once per agent build.
- The model layer (`AgentContextBuilder` and its callers) takes the resolved per-agent model settings instead of a
  raw `UserBotConfig`, so provider, tier, thinking and pin are resolved in one place for every agent.

Readings the generalization settles:
- The biographical and principles limits are ACCOUNT-level: every cache rebuild, the consolidator's included, reads the
  same resolved value.
- The consolidation threshold and batch size are SYSTEM-only (built-in: the environment's global consolidation
  settings): the sliding window of every session (the session store's threshold resolver) and `$consolidate` read the
  resolved SYSTEM level from the process's cache, so a message costs no read of its own. A per-user value never reached
  the sliding window; values stored on accounts or users are reported by the strip tool as "not a setting at this
  level" and removed only with `--only`. A value below 1 is no setting (today's `or` reading of 0), the editor accepts
  only values of at least 1, and the strip tool removes a stored 0.
- The fact review interval keeps "below 1 is no setting".
- The video cap gains its account level.
- The memory-inbox triage interval is USER-only (§2); its account fallback goes.

### 4.5 What is not a setting here
Prompts and system skills keep their own steps after this work (S7, S8). The model catalogue and allowed providers stay
in code (§2). The external task flag, intent availability and the whitelist are settings.

### 4.5a Access to the system: the whitelist
The system page has a group "Access to the system" editing the email whitelist (`WhitelistEntry.allowed_emails` /
`allowed_domains`; one global set read by the chat gate, the Cabinet sign-in and refresh, and team invites). It is a
SYSTEM-only registry entry of kind "set" (members added and removed, no inheritance, no built-in beyond "empty"), so it
goes through the same preview, confirm and apply; the whitelist port gains a write.
- **An add needs a fresh proof on the owner's session**, the one channel linking requires (a passkey assertion or a
  Google sign-in within the grace window; refusal `PROOF_REQUIRED`, and the page runs the step-up it already has). An
  added email or domain admits a person who then spends the system's keys (calls, Gmail, SMS codes); a stolen owner
  session must not be enough to do that. The preview of an add says so.
- **A removal needs only the confirmation**: it narrows access. Its explanation states the revocation latency of the
  whitelist gate decision record: chat refuses on the next message; a Cabinet session keeps the access token it holds
  until that token expires (the refresh re-checks the list).

### 4.6 Built-in drift
When the code's built-in changes while the SYSTEM level overrides the key, the system page shows a banner on that key
with the old and new built-in and two actions: keep the override (it is re-recorded over the new built-in) or take
the code's value (the override is removed). Drift = the built-in recorded with the override differs from the current
one. ACCOUNT and USER overrides carry no record: they are deliberate deviations from whatever they inherit.

### 4.7 The write service, preview and confirmation
A service in the services layer, over ports only, with three operations on one target (system, one account, one user):
- **view** — per key: built-in, SYSTEM, ACCOUNT, USER, effective value and source; plus the read-only blocks (§4.9).
- **preview** — for a pending change set, per change: what the setting does, the old → new effective value, **who is
  affected** (SYSTEM: the users whose effective value actually changes, i.e. those not overriding the key below;
  ACCOUNT: its members not overriding; USER: that user), **when** it applies (the registry class), **side effects**
  (agent snapshots evicted for N users, biographical caches rebuilt for N accounts), **how to revert**. The server
  computes it from the registry and live data; the client renders it in the UI language.
- **apply** — validated against the registry, refused with `PROOF_REQUIRED` when an entry demands a fresh proof the
  session lacks (a registry flag on the entry and direction: a whitelist add, the external task flag turned on; §4.5a), written field-level (§4.3), refused as a whole when any stored value
  differs from what the preview saw (an optimistic check: the owner previews again), then the effects run, then one log
  line per change: `level/key: old → new`, the owner's user id as a prefix only.

Effects reach the running system through existing seams: the agent snapshot eviction and the prompt cache reset are
the agent factory's existing methods, exposed on its existing port (the service layer may not import composition);
the biographical rebuild is `BiographicalCacheRefresher.refresh_cache` without explicit limits, so it re-resolves.

**Confirmation for everything.** Edits on a page collect into a pending change set; one "Review and apply" opens a
modal listing every change with its explanation; nothing is written before that confirmation. This deliberately
overrides the Cabinet rule "switches and selects save at once" (CABINET_REDESIGN_RFC §3 rule 4) for the
administration area only: there, a change reaches other people. Actions go through the same modal.

### 4.8 Actions
- **Lock / unlock a user.** `UserProfile.is_active` and `inactive_reason`. Locking writes a new `InactiveReason`
  value for an operator lock and runs the lock's follow-up (`AccountLockService`: sessions, connector grants, the
  notice — which needs its own notice text for the new reason). Unlocking clears both fields and, in the same action,
  resets the facts PIN's wrong-attempt counter (an unlock that leaves the account one typo from re-locking is not an
  unlock); the PIN and the duress code stay, and the confirmation says both. Revoked sessions stay revoked: the user
  signs in again. The system owner cannot lock himself, and when locked cannot unlock himself from
  the UI: every entry point refuses an inactive user and the lock revokes his sessions, so his unlock stays a hand edit.
  This replaces, for the system owner only, the device-sessions RFC's non-goal "an unlock path inside the product"
  and the "never a route" rule of the account lock; the external task queue's D12 ("never a Cabinet switch") becomes
  "set only by the operator, through the owner-only administration area or a direct write; never self-service";
  turning it ON needs a fresh proof, as a whitelist add does (§4.5a): it starts sending a user's tasks, quotes and files
  to outside workers. Both supersessions are confirmed by the owner (§6.2 item 12); the S1 pull request amends those
  texts.
- **Reset a user's agent snapshot**, **reset the prompt cache** (what `$admin_cache_reset` does; per process),
  **rebuild an account's biographical cache**.

### 4.9 The administration area in the Cabinet
- **Placement:** Settings → a group "Administration", shown only to the system owner (the client learns it from an
  owner-only probe answering 404 to anyone else, never from the account role the Team row uses) → one row "Admin" →
  its own view with a segmented control System · Accounts · Users. Lists open cards, the drive-card pattern; inside a
  card, groups are rows collapsed to title and value (§3 of the Cabinet RFC: shared components only, no inline styles).
- **Every row** shows the value, its source, and the inherited default as a hint ("without own value: X · from
  system / account / built-in"). Inherited values are grey with their source; own values carry a reset (= inherit).
- **Models** appear as one dense table at all three levels: agent | tier | provider | thinking | model, grouped by
  area, the same inherited/own marking per cell; Smart by complexity as a second table.
- **Read-only blocks:** the model catalogue and each agent's allowed providers (system page; a pin chooses only from
  the catalogue of the agent's provider); the user-decided settings (user card); account spend, members and the stored
  but unapplied account fields — `tier`, `daily_token_limit`, `monthly_cost_limit`, shown as "stored, not applied" and
  kept untouched, since accounts are to be revived (account card).
- **Routes:** one module registered like the memory-inbox routes, every route behind the Cabinet session gate and the
  system-owner check; generic over targets and registry keys (view, preview, apply, actions, the user and account
  lists). Each new route is classified in the locked-user entry-point test and probed by the anonymous-refusal and
  owner-refusal tests.

## 5. Steps (one pull request each; each ships a usable part of the area)

- **S1 Foundation + Access.** The shared system-owner check, the area's shell (Settings row, three tabs, user and
  account lists), the registry, the generalized resolver, the SYSTEM store, the write service with preview, apply and
  effects, the drift mechanism; the Access group at all three levels (intent availability, the external task flag);
  the whitelist on the system page (§4.5a); lock / unlock; the service actions; the read-only blocks.
- **S2 Sparse storage.** The strip tool, sparse creation paths, and the strip of the Access group. Moved ahead of the
  groups because the external task flag is stored as `false` on every user and account: until it is stripped a SYSTEM
  or ACCOUNT edit of it reaches nobody (the preview says so truthfully in the meantime).
- **S3 Memory & context** onto the resolver and editable: semantic search limit, biographical and principles limits
  (ACCOUNT-level), recent full turns, consolidation threshold and batch (SYSTEM-only), fact review interval.
- **S4 Models** onto the resolver and editable: tiers, providers, thinking, model pins per agent, Smart by complexity;
  the account level for all of them; `agent_tiers` stripped (the owner's diff first).
  As built: seven families in one group (`setting_registry.MODEL_SETTINGS`): per agent type `agent_tiers`,
  `agent_providers`, `agent_thinking`, `model_overrides`; per `TaskComplexity` `complexity_tier`,
  `complexity_thinking`, `complexity_provider` (fields of the sparse `ComplexitySettings` entry; `intent_remap` is no
  setting). The built-ins come from composition (`composition/built_in_config.py`): the strategy's default and allowed
  providers, `_DEFAULT_AGENT_TIERS` with ECO for an agent type without one; when no level sets that type's tier, the
  user's stored `default_tier` still applies (owner decision 2026-11-29: S4 changes no user's behaviour), the agent types
  whose wiring reads a thinking effort or applies a pin (a member nobody reads is no setting; the card writer and the
  fact profiler, built with no user's settings, are no member), the catalogue of the registered adapters' tier models,
  and consolidation's Claude pin shown as a built-in. Consumers read `EffectiveConfig` accessors; the context builder
  takes the resolved configuration, and `provider_preference` is unread (the strip tool reports stored values; the field
  goes in S6). A pin is written only from the catalogue of the provider the agent runs on at the target (after the
  change set's provider change); a stored one outside it is applied and shown with a warning. The view carries the two
  tables (`AdminView.models`, `.complexity`) instead of the group's flat rows. The strip tool's models group also strips
  a dense tier map's entries for agent types no family has when they equal that type's default tier, and reports a
  stored `default_tier` other than ECO and every stored `intent_remap`. The deploy's only live write is the account-level
  `--never-effective` strip (no code read an account's models values before S4); user-level values stay as stored.
- **S5 Voice & limits:** voice provider, voice fact domains, the video cap (gains ACCOUNT), the cost alert threshold
  (an account-entity setting).
  As built: four declarations in one group (`setting_registry.VOICE_AND_LIMITS`): `voice_provider` (a choice of the
  voice profiles; built-in `DEFAULT_VOICE_PROVIDER`; a stored name no profile has is still read and runs on the default,
  logged, as before), `voice_fact_domains` (a list of registry life areas, inherited as a whole, the standing directives
  never offered; built-in the voice-open set; the declaration's `reads_as` keeps the old reading, so a stored old default
  list or an old fact-domain value reads as before and the area shows what Lelik reads), `max_video_duration_s` (at
  least 1; built-in 10), all three SYSTEM/ACCOUNT/USER, read when the user's agents are built (the eviction makes it the
  next call or turn); and `daily_cost_limit` (an amount of at least one cent; built-in `DEFAULT_DAILY_COST_LIMIT`), SYSTEM
  and ACCOUNT, stored on the account entity (`BillingAccount.daily_cost_limit`, now None unless set). The resolver reads
  the account level as `account_defaults` plus the entity's settings (`domain/account_level.py`); one change set of an
  account card may write both, one document. The usage increment reads the account's own threshold in its read and takes
  the resolved SYSTEM level for an account without one (the quota service's `system_config`: in the main service the
  container builds the one quota service right after its configuration service; the indexer's, the research job's own
  over the same database). The getter
  `get_max_video_duration` is retired; the persona service and the factory read `EffectiveConfig` accessors. No user's
  behaviour changes (a golden test runs the retired readings against the resolver over every live stored shape); a stored
  video cap below 1 or a threshold under one cent now inherits, and the dry run found none. The model default of
  `voice_fact_domains` is None (a new user stores none); the users' stored lists stay as stored (owner rule: no
  user-level strip), and no account stored a value of the group, so there was nothing never effective to remove. The
  view carries each choice row's allowed values, labels and reading (`AdminView.options`).
- **S6 Freshness and dead configuration.** An absolute maximum age for the agent snapshot instead of the sliding TTL
  (edits made outside the area reach a cached user); deletion of the `UserBotConfig` fields with no reader at any level
  and of the merge API, the list shown to the owner before the deleting pull request. Two fields still read are
  retired by rule, not by the list: `default_tier` (the fallback tier of an agent type without a built-in one) becomes
  the built-in ECO of the tier family, and the field goes once no stored value differs from it; `provider_preference`
  (a global provider between the per-agent one and the strategy default) is reported by a dry run, each stored value
  is moved to per-agent providers or dropped with the owner, then the field goes. Freshness implemented
  (2026-11-29): an entry older than the maximum age (the former TTL's hour, unchanged) from the start of its build
  is rebuilt on its next use through the one eviction path; the sweep still evicts only an entry idle for the TTL, so
  nothing in use (a call, a long turn) is torn down. Dead configuration
  deleted (2026-11-29, owner's list): `temperature`, `tools_enabled`, `is_paranoid_mode`, `memory_search_limit`,
  `prompt_preferences` with `PromptPreferences`, `bio_keywords_query1..3` with their getters and the
  `SearchConfig` defaults (`DEFAULT_BIO_KEYWORDS_QUERY1..3`, the unread `DEFAULT_BIOGRAPHICAL_QUERIES`), `provider_preference`,
  the merge API of `ConfigurationService`, and `ComplexitySettings.intent_remap` with its plumbing into
  `ExecutionOverride` (the delegation engine's own remap, fed by the agent descriptors, stays). `default_tier` stays
  (two users store BALANCED). Stored values of the deleted fields stay in Firestore; a load ignores them.
- **S7 System skills:** the availability default in the skill's own description (built-in), `skill_access` at
  SYSTEM, ACCOUNT and USER through the registry, checked by the skill service when listing and when opening.
- **S8 Prompts onto the same primitive**, keeping their own storage. First a check that the prompt semantics (an
  override replaces only an existing token, the class + category key, order, the 24 h cache, the epoch guard) fit the
  primitive; anything that does not fit goes to the owner, not bent silently.

## 6. Owner decisions (binding)

### 6.1 2026-11-25
- A read error resolves with SYSTEM defaults and logs a warning; it does not fail closed.
- A user whose account has no account doc has no account level.
- Bound channels obey the gate, and binding a channel to a denied agent is refused.

### 6.2 2026-11-29
1. Three editable levels — SYSTEM, ACCOUNT, USER — over the built-in default in code, which is not editable, is shown
   as a hint, and keeps tests and fresh environments working without the database.
2. The whole area is visible and usable only by the system owner; account roles grant nothing. An "account admin" role
   may exist in the data model later, with no UI for anyone but the system owner now.
3. No override lock now: only the owner writes every level. The account-level lock set (§7) stays possible and is
   built when a writer other than the owner exists.
4. Every database change from the area is confirmed with an explanation (what, old → new, who, when, side effects,
   revert), through one pending change set and a server-computed preview, refused when a value changed since the
   preview; this overrides "switches save at once" for the area only; actions use the same modal (§4.7).
5. Model settings are one dense table at all three levels, inherited cells grey with their source, own ones with a
   reset (§4.9).
6. Every row shows the inherited default as a hint.
7. The model catalogue and allowed providers stay in code, shown read-only; a pin picks from the catalogue only.
8. `BillingAccount.tier`, `daily_token_limit` and `monthly_cost_limit` are kept untouched (accounts are to be revived)
   and shown as "stored, not applied". Dead-configuration deletion covers only `UserBotConfig` fields with no reader at
   any level; the list goes to the owner before the deleting pull request.
9. Personal settings and consents are USER-only and decided by the user; the area shows them read-only.
10. The owner judges usability live after deploy; the private sketch is accepted as the structure.
11. (2026-11-28/29) The system page edits the email whitelist; every add needs a fresh proof on the session, a
    removal only the confirmation (§4.5a).

12. Two earlier rules are superseded for the system owner only (§4.8): the in-product unlock replaces
    CABINET_DEVICE_SESSIONS_RFC's non-goal "an unlock path inside the product" and the account lock's "never a route";
    the external task flag is written from the area, replacing EXTERNAL_TASK_QUEUE_RFC D12's "never a Cabinet switch" —
    still operator-only and never self-service, and turning it on needs a fresh proof. Every change that widens
    access or sends data outside needs that proof (whitelist add, external task flag on); everything else the
    confirmation only.

## 7. Limits (stated, not built)
- **Override lock.** A lower level can re-enable what a higher level turned off. A lock comes with a second writer, as
  a separate account-level `locked_*` set (like `non_overridable`); no stored value needs a migration for it.
- **An intent is not a feature.** Denying the email intent does not stop the daily email review, the drive MCP
  connector or `$` commands. A "feature off" need gets its own gate at that entry point.
- **ASYNC tasks queued before a deny still run.**
- **No biographical search keywords.** The three keyword lists of the biographical search existed as configuration
  but were never wired, and were deleted in S6; if they are needed again they come back as a registry setting.
- **A step another feature takes internally is not gated by the step's own intent.** Deep research delivers its report
  by enqueueing the HTML page generator directly, so denying `create_html_page` does not stop the report page of an
  allowed deep research.
- **Edits outside the area** (a console write, a script) reach fresh consumers at once and a cached agent snapshot only
  after the maximum age (S6) or a reset; the SYSTEM cache of a process other than the main service lags by its maximum
  age.
- **No change history beyond the log lines.** Reverting is a new change through the same modal.
- **The prompt cache reset is per process**, as `$admin_cache_reset` is.
