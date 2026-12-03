<!-- human-doc
about: none
-->

# What the system must live with

These are the conditions the design does not get to choose. Each one explains a family of decisions elsewhere in
these pages; when a design looks heavier than it needs to be, one of these is usually the reason.

## One developer

The owner is the only developer, and he works with coding agents that write much of the code. Three things follow.

- **Maintainability beats elegance.** A structure one person can hold in his head wins over a cleverer one. Wiring is
  written by hand in one place rather than by a framework, and a port is added only where there is a real boundary.
- **Tests are the enforcement that keeps up with generated code.** Code is produced faster than one person can read
  it, so the tests are treated as the specification and are protected by a rule of their own (see
  [the solution strategy](../04_solution_strategy/README.md)).
- **Decisions are written down with their reasons.** The developer of next month does not remember why something is
  the way it is; the decision records do.

## A public repository

The code is public. That is a constraint on every line written, not only on secrets.

- **Every example is invented.** Examples in documents, tests, fixtures, prompts, comments and commit messages come
  from an invented cast of people and places. Nothing is taken from the owner's real life, his memory or his
  conversations, even when it would make a better example.
- **A personal-data gate watches every change.** A private list of words that must never appear is checked in CI on
  every pull request, and a developer can turn the same check on locally for commits. Before anything is pushed, a
  review of the meaning is a required step of the working procedure, run by hand; no automation enforces it. The
  private list never enters the repository.
- **Secrets and infrastructure details stay outside.** Keys, service addresses, project and account identifiers live
  in local settings or in the cloud's secret store, never in a tracked file.
- **Personal skills stay private.** Skills shipped with the system are general; anything tailored to the owner's life
  lives in his data, not in the code.

## One live environment

There is no staging copy. The one running system holds the owner's real memory and is used every day.

- **Deploy is a deliberate, manual act.** A green test run does not ship anything. The owner decides when the live
  system changes, because there is no buffer between a merge and the thing he relies on.
- **Live data is not tidied for looks.** The database offers no rename, so stored collections keep their names even
  where a cleaner name exists: a migration of live data is a real risk for a cosmetic gain.
- **Every change reaches the trunk through a review.** Nobody pushes directly, the owner included.

## Data that belongs to Google and Microsoft

The owner's mail, drives and task lists live with Google and Microsoft. The system reaches them only on their terms.

- **Only with his consent.** Each connection is made by the owner granting access to his account, for what the feature
  needs. Each kind of access is connected and removed on its own, and removing one never revokes a provider grant that
  another feature still uses.
- **Consent can end at any time, from outside.** The owner can revoke access at the provider, or the provider can end
  it. The system treats this as a normal state: it notices, tells him once, and offers to reconnect. A drive that
  loses access keeps its index for a grace period, so a reconnect continues where it stopped.
- **Copying is opt-in.** A drive is indexed only after the owner turns indexing on; turning it off removes the index.
  The provider stays the source of truth; the system keeps only what it needs to find things again.
- **Credentials are encrypted.** Stored grants are encrypted with a key held by the cloud, and the service refuses to
  start without that key rather than run unprotected.

## Privacy beyond the code

- **Location is shared, never tracked.** The system knows where the owner is right now only when he shares a position
  on purpose.
- **Model providers see what a request needs.** Every model call sends part of the owner's context to an outside
  provider. That is accepted as the price of the system working at all; what goes into a prompt is chosen with that in
  mind.
- **Outside content is not his voice.** Mail, documents and forwarded messages are other people's text and are kept
  apart from his own words (see [trust and untrusted content](../08_concepts/trust_and_untrusted_content.md)).

## Money

- **Cost is visible.** Model calls are priced and counted per account, and the price table is audited against outside
  price lists, because providers change prices without warning.
- **Cost never gates a request.** There is no hard cap. A spending limit raises an alert and refuses nothing, because a
  wrong counter switching the bot off would be a worse failure than an expensive day.
- **Cost is shaped by choice of model.** The main lever is giving each task as much model as it needs and no more, not
  limiting what the owner may ask.

## The platforms it runs on

The system runs on a serverless cloud and talks through chat platforms. Their rules are not negotiable.

- **A serverless instance slows down once it has answered.** Work started in a request and left running after the
  response dies or stalls. Anything that must happen after the answer is either finished before it, or handed to a
  queue as a task of its own.
- **Instances share nothing in memory.** Several copies of a service may run at once and any may stop at any time, so
  whatever must survive or be shared lives in the database, not in a process.
- **Chat platforms want a fast answer and retry when they do not get one.** A message is acknowledged at once and the
  real work runs later as a named task, so a platform's retry finds the task already there instead of starting a
  second turn.
- **Queues deliver at least once.** A task can arrive twice, so every task is safe to receive twice. A queue's own
  memory of task names is short, so any rhythm longer than that ("once a day") comes from stored state.

## Where to start reading

- `CLAUDE.md` (root): the repository rules, including the secrets and personal-data rules
- `scripts/pii_gate/`
- `docs/04_solution_strategy/decisions/ci_present_cd_deliberately_absent.md`
- `docs/04_solution_strategy/decisions/billing_execution_scoped_ledger.md`
- `docs/04_solution_strategy/decisions/worker_task_dedup.md`
