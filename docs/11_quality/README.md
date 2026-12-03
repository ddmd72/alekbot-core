<!-- human-doc
about:
  .github/workflows/
  scripts/ci/
  scripts/check_coverage_layers.py
  scripts/check_coverage_thresholds.py
  scripts/quality/
  scripts/seed_testmondata.py
  scripts/pii_gate/
  scripts/contracts/
  .githooks/
  contracts/
  tests/contracts/
  tests/support/semantic_mutants/
  tests/plugins/
  .coveragerc
  pytest.ini
  ruff.toml
  mypy.ini
  mypy-adapters.ini
-->

# 11 Quality: gates that run

Quality here is not a promise written in a document. It is a set of checks that run and go red. The reason is the way
the system is built: one developer, with most of the code written together with AI assistants. Generated code arrives
faster than anyone can read it line by line, and the only enforcement that keeps up with it is a check that runs on
every change. So a rule that matters is written as a test or a gate, and the documents explain why it exists.

## Tests are the specification

What the system must do is written down as tests. They are the specification, and they carry weight: a failing test
is a signal about the code, not an obstacle in the way of a change.

From this follows the reviewer rule, a standing rule of the owner: **the one who writes the code never edits an
existing test to make that code pass.** When a change turns a test red, the implementer stops, records which test
failed and why, and hands it to a reviewer. The reviewer decides each test on its own. Either the test encodes
behaviour the specification intentionally changes, and the reviewer edits that test and justifies it; or the code is
wrong, and the implementer fixes the code. A test is never weakened to let code through: no deleted assertions, no
loosened checks, no skips. New behaviour gets new tests. Purely mechanical adaptations, such as a rename, go in a
commit of their own that the reviewer checks for one thing: that no assertion changed. Tests of deleted code are
deleted with it, and tests of behaviour that moved or got a stronger test are retired with the covering test named.

Tests check results, not conversations between objects. A test of a store or a service asserts what ends up stored
and what a reader gets back, against a fake that really evaluates what it is given, rather than asserting which
method was called with which arguments. The fakes are held to the real thing too: one set of scenarios, each with one
expected answer, runs against the fake, against an emulator and, every week, against a real test database, so a fake
that drifts from the real service is caught.

The main test suite is offline: a network guard fails any test that tries to reach a real service. Architecture tests
hold the layering rules of the hexagonal design and check that the production wiring is complete.

## One definition of green

CI runs the same full check on every pull request and every push to the trunk, and that check is what "green" means.
The check is split into parallel jobs to keep the wait short, and nothing is dropped: lint, types and the offline
integration tests in one job; the unit suite split by file into four shards, balanced by the previous trunk run's per-file
durations; and one last job that combines the shards' coverage data and enforces the coverage floors. A developer can
still run the same checks on one machine.
A change that touches only documentation skips it but still runs the tests that read documentation. Tests with a
wall-clock threshold are kept off the pull-request gate, because they fail on a busy runner for reasons that have
nothing to do with the change; they run after a merge instead. Tests that need a real browser or document toolchain
run in a workflow of their own, which goes red when such a test was skipped for a missing prerequisite: a skipped test
must never pass for a green one.

## Floors only rise

Coverage has floors: one for the whole tree, one per layer, and one per file for the files whose coverage is load
bearing. One number for the whole tree would let a well-covered layer hide a poorly covered one, and a file that no
test runs at all fails on its own. When measured coverage stands clearly above a floor, the floor is raised in the same
change. A floor may be lowered only in the pull request that needs it, with a one-line reason next to the value and
the reviewer's agreement, so the owner sees the lowering in the diff. The same holds for every list of known
exceptions the tests carry: lines only leave such a list.

## Mutation testing proves the tests bite

Coverage says that a line ran, not that a test would notice if the line were wrong. Mutation testing answers the
second question. It plants small faults in the code that change its meaning, one at a time, and runs the tests
against each; a fault the tests do not catch survives. A package is done when every such fault is caught or a
reviewer has ruled it equivalent to the original. A weekly run in the cloud mutates the registered modules, and each
survivor becomes a new assertion.

## Contract checks against providers

The adapters to model providers and other outside services are tested at the boundary of each provider's own SDK,
never by mocking the system's own interfaces: that proves our requests are translated correctly. Named contract rules
per provider then check that a request matches what the provider documents; when a rule fails, the adapter is wrong
until the owner says otherwise. Mocks cannot notice a provider changing under us, so every week a check fetches the
providers' published specifications again and compares them with saved copies, and a monthly provider-contract review
reads that result together with the providers' changelogs and notices.

## The personal-data gate on a public repository

The repository is public, and the system is a personal exocortex. So every example in code, tests, prompts and
documents is invented, taken from an invented cast of people and places. CI checks every pull request for personal data
against a private denylist that never enters the repository and prints only counts. On commits the same check runs
only as an optional local hook that a developer turns on. A model-based review of the meaning is a required step of the
working procedure before every push; it is run by hand locally, no hook enforces it, and its findings stay local.
Nothing is pushed until it is clean.

## Documentation kept current

There are two kinds of documentation, and each has its own checks.

Engineering documents name the code they cover. A pull request that changes covered code must change the document or
state in its description why the document is not affected; a CI job enforces it. A test checks that every path and
symbol such a document names exists. Every two weeks an audit picks the engineering documents whose code changed most
since their last audit, plus the one audited longest ago; a writer rewrites each and an independent verifier checks
every claim against the code ([decision](../04_solution_strategy/decisions/living_docs_contract.md)).

Human pages, like this one, name what they are about, but a code change is not required to change them, because the
ideas they carry change more slowly than code. Other checks run on every pull request, docs-only ones included, and keep
them honest. A lint keeps them human: no code, file paths, model ids or prices outside the final reading list. Their
links must resolve. A "the system grew" check computes the major units of the code (entry points, agents, adapter and
service packages, web apps) and fails when one of them is named by no human page, so a new part of the system cannot
arrive without a page that explains it; a mention in an engineering reference does not count. And a new decision record
must name the human page it changes, changed in the same pull request, or say that it touches none and why. Last, the
meaning of the pages can drift while every word still passes these checks, so once a month a reader who knows only the
human pages answers a fixed set of the owner's questions, an independent verifier checks each answer against the code,
and the sentences that misled are rewritten ([the procedure](NEWCOMER_AUDIT.md)).

## Where to start reading

- tests/CLAUDE.md: the test layout, the fakes, the guards, the coverage gates and the mutation rules.
- docs/how_to/ADAPTER_WIRE_TESTING.md: how adapters are tested at the SDK boundary and how contract rules work.
- .github/workflows/ci.yml: what CI runs on every pull request (the parallel jobs; scripts/ci/shard.py splits the unit files).
- tests/contracts/adapter_contracts.py: the per-provider contract rules.
- scripts/ci/: the docs-only rule and the documentation checks.
