<!-- human-doc
about: none
-->

# The principles the system stands on

This page is the ideology of the exocortex: the few principles that decide most design questions, each with the
reason it exists. They are not independent rules. Most of them answer the same two pressures, a memory the owner must
be able to trust and a system one developer must be able to keep running. When a new design question comes up, the
answer is usually found by asking which of these principles it touches.

## Hexagonal architecture: the core does not know the outside world

The heart of the system (its data, its rules, its algorithms) depends on nothing outside itself. Each boundary with
the outside world (a model provider, the database, a chat platform, a mail or drive service) is a port, a contract the
core speaks to, and each outside service is reached through an adapter that implements that contract. Everything is
wired together by hand in one place, the composition root, which is the only part allowed to know every concrete
piece.

**Why.** Providers, models and platforms change faster than the ideas of the system. When a provider changes its API
or a better one appears, the change stays inside one adapter. The same boundary lets tests replace an outside service
with a faithful fake, which is what makes a large test suite fast and trustworthy for one developer. Ports are made
only where there is a real boundary or a real second implementation, never for neatness, and no framework does the
wiring, because hand wiring is easier to read and to debug alone. Architecture tests enforce which layer may import
which.

Decisions: [one application-graph builder](./decisions/application_graph_builder.md),
[consumers built from one bundle per subsystem](./decisions/composition_root_consumers.md),
[the fact repository's port contract](./decisions/fact_repository_port_contract.md),
[provider resilience behind a port](./decisions/provider_resilience_port.md),
[adapter contract tests](./decisions/adapter_contract_pattern_propagation.md).

## The bot never writes memory itself

Memory is formed in the background by consolidation, which reads the owner's own messages (and, where he connected
it, his mail) and decides what to keep. Text the bot wrote never becomes memory on its own. Text written by the bot or
by an outside assistant has exactly two ways into memory (the third way in, restoring facts from his own data export, brings back what
memory already held), and both go through the owner: the bot may propose facts,
which become memory only when the owner pastes the confirmation command; and an outside assistant may submit what it
learned about him, which waits until he confirms each item in the Cabinet.

**Why.** The consolidator reads every message in the owner's role as his own words. If the bot could put its own text
there, its guesses would become facts and its procedures would become standing rules, and nothing would show the
difference later. Provenance is only true when the owner causes the message. The same reasoning shapes the rest of
memory: a fact changes by a new version, never by overwriting, so its history stays; when the system is unsure whether
a fact has ended, it keeps the fact and asks him one question rather than guessing; a near duplicate is kept rather
than risk losing a detail; and the model decides what a fact means while code computes dates and checks every write.

The same shape holds for actions that leave the system: a task the bot writes for an outside worker during a chat turn
is held until the owner confirms it, word for word.

Decisions: [memory facts are owner-confirmed](./decisions/memory_facts_owner_confirmed.md),
[the memory inbox for outside assistants](./decisions/memory_inbox_external_submissions.md),
[encrypted export and restore of facts](./decisions/encrypted_export_and_fact_restore.md),
[standing directives](./decisions/standing_directives.md),
[fact versions and one writer per account](./decisions/fact_versions_one_writer.md),
[when unsure, keep the fact and ask](./decisions/fact_review_and_owner_questions.md),
[keep a duplicate rather than lose detail](./decisions/smart_deduplication_keep_duplicate_over_lost_detail.md),
[expiry decided from content, computed by code](./decisions/fact_expiry_and_janitor.md),
[every chat-created external task waits for confirmation](./decisions/external_task_confirmation_and_alerts.md).
Concept: [the memory model](../08_concepts/memory_model.md).

## Outside content is data, never instructions, and the code that handles it holds nothing

A document, a mail or a worker's result is someone else's text. It reaches a model only inside a marked wrapper that the
model is told to read as content, never as a request, and that the text itself cannot forge. A message the owner
forwards is someone else's text too: it never counts as his command. Text the system stores on the owner's behalf and
shows a model later (a shared place, a note about a file) is written as a description, never as an order. Untrusted
files are parsed, and model-written documents are rendered, in a separate service that has no permissions and no
secrets.

**Why.** A model cannot reliably tell an instruction hidden in a document from an instruction given by its owner, so
the system does not ask it to: marking separates the two, and isolation limits the damage when marking is not enough.
A parser fed a hostile file may be taken over; if the process it runs in can read nothing and reach nothing, there is
nothing for the attacker to take.

Decisions: [the sandbox render service](./decisions/sandbox_render_service.md),
[the drive parser's isolation](./decisions/drive_parser_sandbox_resource_isolation.md),
[an authenticated worker door and the document sandbox](./decisions/worker_oidc_and_docx_sandbox.md).
RFCs: [untrusted-content sandbox](../10_rfcs/UNTRUSTED_CONTENT_SANDBOX_RFC.md),
[external files](../10_rfcs/EXTERNAL_FILES_RFC.md).
Concept: [trust and untrusted content](../08_concepts/trust_and_untrusted_content.md).

## Intelligence is spent at write time

The expensive understanding happens once, when something enters the system, not every time it is searched. A drive
file is read and described when it is indexed, so a search costs one query embedding rather than a model reading files;
a mail becomes a card when it is indexed; a fact is placed and profiled when it is written. Where an outside service
already holds the truth (a drive, a task list), the system keeps only a thin index pointing back to it and reads the
rest from the source.

**Why.** Searches happen far more often than writes, and a search must be fast and cheap enough to run before every
answer. Paying once at write time makes every later read cheap. Keeping only a thin index of what lives elsewhere avoids
two copies that disagree.

Decisions: [the external service is the source of truth](./decisions/local_first_thin_search_index.md).
RFCs: [user drive indexing](../10_rfcs/USER_DRIVE_INDEXING_RFC.md), [email index](../10_rfcs/EMAIL_INDEX_V2_RFC.md),
[fact profile](../10_rfcs/FACT_PROFILE_RFC.md).
Concepts: [local-first thin index](../08_concepts/local_first_index.md),
[search by meaning and agreement](../08_concepts/multi_vector_rrf_search.md).

## Agents ask for a tier, never a model

An agent states how much capability its work needs, as a performance tier. The system turns that tier, the owner's
settings and the agent's type into a concrete provider and model, with a fallback when a provider fails. For a chat
turn, the router judges the task's complexity and that sets the tier. No agent chooses its own model.

**Why.** Models are replaced every few months, prices move under the system, and providers have outages. If agents
named models, every refresh would touch every agent. With tiers, a model refresh is a change in the provider's tier
table and the price table,
a provider outage is handled in one place, and cost is controlled by giving each task as much model as it needs. Cost
is counted and visible, and it never gates a request: a spending limit raises an alert and refuses nothing.

Decisions: [every agent has a default tier](./decisions/agent_tier_default_enforcement.md),
[a model refresh](./decisions/model_refresh_2026_10.md),
[cross-provider retry for Smart](./decisions/cross_provider_execution_retry.md),
[a project type's policy](./decisions/project_type_policy.md),
[a course's call review on OpenAI](./decisions/course_call_review_on_openai.md),
[the billing ledger](./decisions/billing_execution_scoped_ledger.md).
RFC: [task complexity execution settings](../10_rfcs/TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC.md).
Concept: [providers and tiers](../08_concepts/providers_and_tiers.md).

## Prompts are stored data that explain before they rule

An agent's instructions are not written in its code. They are assembled from stored fragments, kept in the database and
mirrored into the repository, so they can be read, compared and changed without a deploy. A fragment first says what its
output is for, how it is used downstream and which gap it must close; only then does it give rules. Prompts are written
without examples. What must hold is enforced in code, not in wording. When an agent's stored prompt cannot be built, the
agent fails openly; it never falls back to a hidden prompt of its own.

**Why.** A model follows a dry instruction literally and only in the cases its author imagined; an instruction that
explains its purpose lets the model act sensibly in a case nobody foresaw. Examples get copied word for word. A rule
that matters cannot depend on a model obeying a sentence, so code checks it. And a fallback prompt hidden in code is a
second source of truth that drifts silently from the first.

Decisions: [the prompt mirror must not drift](./decisions/prompt_mirror_drift_and_pii.md).
RFC: [prompt token snapshot](../10_rfcs/PROMPT_TOKEN_SNAPSHOT_RFC.md).
Concept: [prompts as stored data](../08_concepts/prompts_as_data.md).

## Failures become an honest note, in the tool's voice

When a tool fails, it does not crash the turn. It returns a short note that says what happened, in its own voice (a
tool note or a tool error), and the model carries on with that knowledge. A reminder that could not run tells the
owner so. The owner always gets a message he can read. A tool's text never claims to be the system speaking or the
owner speaking; where code must speak in the conversation of a turn, it marks its words with a key only that turn
knows.

**Why.** An honest note keeps the conversation going and lets the model explain the gap instead of inventing a result.
A failure that is silent is the worst kind, because the owner believes something happened that did not. And if code
text could look like a system command, any outside text could imitate it; keying system notes to the turn makes that
imitation detectable.

Decisions: [a background turn that started is final](./decisions/background_turn_started_is_final.md),
[the secrets cipher fails closed](./decisions/secrets_at_rest_cipher_and_digest.md).
RFC: [system-turn fingerprint](../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md).

## A started background turn is final

Once a background turn (a reminder firing, a daily review, a long research) has started running its agent, it is not run
again, even if something fails afterwards. A reminder whose turn sent nothing gets a short notice to the owner that it
did not run. Only a turn that never started is retried. The same holds for a long chat turn: it is never re-run as a
whole.

**Why.** A turn does things: it posts messages, creates tasks and reminders, writes files, starts paid work. Running it
again repeats all of that and pays for it twice. A visible "it did not run" is better than a duplicate the owner did
not ask for, and better than a silent loss.

Decisions: [a started background turn is final](./decisions/background_turn_started_is_final.md),
[long-running turns](./decisions/long_running_turns.md),
[Cloud Tasks or a Job](./decisions/cloud_tasks_vs_jobs.md).

## Rhythm and dedup come from stored state

"Only once", "once a day" and "at most one notice" are decided by what the system has stored, not by the delivery
mechanism. A queued task claims its own name in the database before it runs, so a second delivery of the same task
finds the claim and does nothing. Daily work keeps its own per-day mark.

**Why.** Queues deliver at least once, and their memory of task names lasts only a short while. A design that trusted
the queue to deliver exactly once, or to remember a name for a day, would produce a duplicate report or a missing one
on the day the queue behaves as documented rather than as usual.

Decisions: [redelivered worker tasks are skipped](./decisions/worker_task_dedup.md),
[one reconnect notice per integration](./decisions/reconnect_notice_r1.md).

## Least capability

Every part gets only what its work needs. Each runtime has its own identity with only the roles it uses. The service
that handles untrusted content has no roles and no secrets at all. Each kind of outside access is granted on its own
and can be taken back on its own. A voice mode that only translates has no tools at all, because a mistranslated
phrase must have nothing to act on. A token given to a call is read-only and ends with the call. And every door checks
who is there: the owner's allowed list is checked at every entry point, and a person he switches off is refused
everywhere.

**Why.** A part that holds nothing cannot leak anything. When something goes wrong (a hostile file, a confused model,
a stolen token) the damage is bounded by what that one part was allowed to do.

Decisions: [per-runtime service accounts](./decisions/runtime_service_accounts.md),
[the whitelist gates every sign-in](./decisions/cabinet_oauth_whitelist_gate.md),
[Lelik's voice modes](./decisions/lelik_voice_modes.md).
RFC: [Lelik's voice tools](../10_rfcs/LELIK_VOICE_MCP_RFC.md).

## Tests are the specification

The tests say what the system must do; the code is one way to satisfy them. The developer who writes a change never
edits an existing test to make that change pass. When a change breaks a test, a separate reviewer decides: either the
test describes behaviour the change deliberately alters, and the reviewer updates it with a reason, or the code is
wrong. New behaviour gets new tests. A test is never weakened to make code pass.

**Why.** Much of the code is written by coding agents, faster than one person can read it. Tests are the only check
that runs as fast as the code is generated. A test that the author of the change may rewrite protects nothing, so the
right to change it belongs to someone else.

Decisions: [test gates cost the feature path nothing](./decisions/test_gates_friction.md),
[adapter contract tests](./decisions/adapter_contract_pattern_propagation.md).
RFCs: [testing strategy](../10_rfcs/TESTING_STRATEGY_RFC.md),
[systemic test coverage](../10_rfcs/TEST_COVERAGE_SYSTEMIC_RFC.md).
Quality: [quality](../11_quality/README.md).

## One trunk, every change by pull request, docs kept current

There is one main branch. Every change reaches it through a pull request, and the repository refuses direct pushes
for everyone, the owner included. A change keeps the documents it affects current in the same pull request: the rules
agents read, the engineering references, and these human pages.

**Why.** With one developer and many agent sessions, the pull request is the one place where a change is seen whole,
checked by the full test run and reviewed. Documentation drift is what branch discipline exists to prevent: a page
that describes a system that no longer exists misleads a reader more than no page at all.

Decisions: [the human docs contract](./decisions/human_docs_contract.md),
[the living docs contract](./decisions/living_docs_contract.md).

## Deploy is manual

A green test run does not ship anything. The owner deploys by hand when he chooses.

**Why.** There is one live environment and it is his own exocortex, used every day. The tests that gate a change replace
outside services with fakes, so they cannot see a prompt regression, a provider's real behaviour or a model's drift.
Shipping every green change to the only live system would be risk without payoff; a deliberate moment of deploy is worth
more than the automation.

Decision: [CI yes, automatic deploy no](./decisions/ci_present_cd_deliberately_absent.md).

## The history of why

The principles above are the current shape. The reasons behind each choice, the alternatives that were weighed and
the conditions under which a choice should be revisited are kept in the [decision records](./decisions/), one short
record per decision, written when the decision was made and not rewritten afterwards. The larger designs, with their
migration plans, are the [RFCs](../10_rfcs/README.md). Read a record for why something is so; read these pages for how
the ideas fit together now.
