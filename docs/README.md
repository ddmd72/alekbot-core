<!-- human-doc
about: none
-->

# The documentation of the exocortex

## What this folder is

This folder is written for human readers: the owner, and an engineer meeting the system for the first time. It tells
the ideology of the system (what it is, why it exists, on which principles it stands) and how its parts relate and
why they are cut where they are. It does not retell the code. The code says what a class does faster and more
accurately than any page could; these pages say what the code cannot: the purpose, the reasons and the rules that must
never break.

The sections follow the arc42 template, so a reader who knows it finds things where he expects them.

## How to read it

Start with the [introduction](./01_introduction/README.md): what the exocortex is and the cycle it turns around. Then
read the [context](./03_context/README.md), which draws the system boundary, and the
[solution strategy](./04_solution_strategy/README.md), which holds the principles and their reasons. With those three
in mind, the [building blocks](./05_building_blocks/README.md) read as the parts of one design rather than a list of
features; open the ones you need. The [runtime stories](./06_runtime/README.md) show the main flows end to end, and the
[glossary](./13_glossary/README.md) defines the system's own words.

## Two layers

Almost every page here is a **human page**: plain language, no code, no file names, no model names, no prices or
limits. Each human page ends with a short list of where an engineer would start reading the code, and that list is the
only place where code is named.

A few documents are **engineering references**, kept technical on purpose because engineers and coding agents use
them while they work:

- the engineering reference of a building block, next to its human page, for the few blocks whose technical map is
  actually used;
- the deployment procedures: deploy units and settings, schedules and queues, alerting, logging;
- the how-to guides for recurring engineering tasks;
- the database schema and the reference of outside callers;
- the register of risks and technical debt, whose entries code and tests cite by name.

The decision records and the RFCs are history: they say why something was decided and how a larger change was
planned, at the time it was written. They are not rewritten to match the present.

Every page in the required sections starts with a short header that says which layer it belongs to. A human page lists
the parts of the repository it is about; an engineering reference lists the code it owns. A page about no code in
particular, like this one, says so.

## How each layer stays current

The two layers drift in different ways, so each has its own checks.

**Human pages** change rarely, because ideas change rarely. They go stale when the system grows a new part nobody
describes, or when a decision changes a principle and the page is not told.

- **A lint** reads every human page on every change: it refuses code, file names, model names and prices outside the
  final reading list, and it refuses a link that leads nowhere.
- **Decision records name the page they touch.** A new decision record carries a line saying which human page it
  changes, or why it changes none, and the named page must change in the same pull request.
- **Decision records name the user-guide sections they touch.** The same record carries a second line saying which
  sections of the in-product guide "How to work with the bot" change, or why none does; naming a section requires the
  guide's text to change in the same pull request, so what users are told keeps pace with what ships.
- **The system-grew check** computes the major parts of the system from the repository (each service, each agent,
  each adapter and service package, each web app) and fails when a part is named by no human page, so a new part cannot
  arrive without a home in these pages; a mention in an engineering reference does not count.
- **A monthly newcomer audit**: a reader with no prior context tries to answer a set of the owner's questions from the
  human pages alone, the answers are checked against the code, and the pages that failed are rewritten
  ([the procedure](./11_quality/NEWCOMER_AUDIT.md)).

**Engineering references** describe how things work now in technical terms, so they drift with every refactor.

- **Each reference owns its code**, and a file is owned by at most one reference.
- **Every pull request is checked**: a change to code a reference owns must change that reference, or say in the
  pull request why the reference is not affected.
- **An audit every two weeks** takes the references whose code changed most since their last audit, plus the one
  audited longest ago; a writer rewrites each, an independent verifier checks every claim against the code, and the
  owner merges the result.

The reasons for this shape are in [the human docs contract](./04_solution_strategy/decisions/human_docs_contract.md),
which amends [the living docs contract](./04_solution_strategy/decisions/living_docs_contract.md).

## Which part gets a page

A building block gets a human page when it owns stored data, sits on a boundary with an outside service, or runs a
flow across several layers or processes; anything smaller is described by its code. A block gets an engineering
reference as well only when engineers actually use a technical map of it. A trap an agent must know when editing some
code (something that breaks silently) belongs neither here nor there: it goes into the rules file of the narrowest
code folder that holds that code.

## Index

- [Introduction](./01_introduction/README.md): what the exocortex is and is not, the cycle, goals and quality goals.
- [Constraints](./02_constraints/README.md): one developer, a public repository, one live environment, outside data,
  money, the platforms.
- [Context](./03_context/README.md): people, doors, outside services, what is inside and what stays outside.
- [Solution strategy](./04_solution_strategy/README.md): the principles and their reasons;
  [decision records](./04_solution_strategy/decisions/) as the history of why.
- [Building blocks](./05_building_blocks/README.md): one page per part of the system.
- [Runtime](./06_runtime/README.md): the main flows told as stories; engineering:
  [outside callers and their credentials](./06_runtime/API_REFERENCE.md).
- Deployment: [topology](./07_deployment/TOPOLOGY.md), the services and why they are split so; engineering:
  [deploy units and procedures](./07_deployment/README.md), [schedules and queues](./07_deployment/SCHEDULERS.md),
  [alerting](./07_deployment/ALERTING.md), [logging](./07_deployment/LOGGING.md).
- Concepts: [the memory model](./08_concepts/memory_model.md),
  [trust and untrusted content](./08_concepts/trust_and_untrusted_content.md),
  [multi-tenancy](./08_concepts/multi_tenancy.md), [configuration levels](./08_concepts/configuration_levels.md),
  [search by meaning and agreement](./08_concepts/multi_vector_rrf_search.md),
  [prompts as stored data](./08_concepts/prompts_as_data.md), [files by reference](./08_concepts/files_by_reference.md),
  [local-first thin index](./08_concepts/local_first_index.md),
  [providers and tiers](./08_concepts/providers_and_tiers.md); engineering:
  [database schema](./08_concepts/DATABASE_SCHEMA.md).
- [RFCs](./10_rfcs/README.md): the larger designs and their status.
- [Quality](./11_quality/README.md): how quality is kept, and why the tests are the specification; engineering:
  [the monthly newcomer audit](./11_quality/NEWCOMER_AUDIT.md).
- [Risks](./12_risks/README.md): the main risk themes; engineering:
  [risk and technical-debt register](./12_risks/IMPLEMENTATION_ROADMAP.md).
- [Glossary](./13_glossary/README.md): the system's own words.
- How-to (engineering): [adapter wire testing](./how_to/ADAPTER_WIRE_TESTING.md),
  [new agent playbook](./how_to/NEW_AGENT_PLAYBOOK.md), [writing prompt tokens](./how_to/WRITING_PROMPT_TOKENS.md),
  [sending into the owner inbox with an inbox key](./how_to/INBOX_KEY_SENDER.md).

## Where to start reading

- `CLAUDE.md` (root): the rules every coding session loads, and the map of where each subsystem's documents live
- `src/*/CLAUDE.md`: the traps of each code area
- `scripts/ci/living_docs.py`, `scripts/ci/human_docs.py`: the headers and the checks described above
- `scripts/ci/living_docs_pr_check.py`: the per-pull-request check
