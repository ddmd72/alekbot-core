# Tests

pytest + pytest-asyncio, `asyncio_mode=auto`. Why these rules: `docs/10_rfcs/TEST_COVERAGE_SYSTEMIC_RFC.md`.

## Where tests run

Which commands exist and what they do: the root `CLAUDE.md` "Commands" section. This file keeps the structure of the suite and the rules for writing tests.

- `tests/unit/` is offline and runs on every PR in CI; `slow` and `timing` tests are skipped unless their switch is set (see "Markers").
- `tests/integration/offline/` is offline and runs in `make check` and `make ci` (its `slow` tests are skipped there); e2e tests call real services and are not part of the CI gate.
- Three weekly cloud workflows write artifacts a scheduled routine reads (never Slack, never red for a survivor, a failed scenario or a drift): `Mutation survivors` (`mutation.yml`), `Firestore parity` (`parity.yml`, `main` only, WIF is bound to it) and `Spec drift` (`spec_drift.yml`: re-fetches the providers' published specs and diffs the operations our adapters use against `contracts/spec_drift/`; the script `scripts/contracts/spec_drift.py`, its tests `tests/unit/scripts/test_spec_drift.py`; a baseline is regenerated only by `python -m scripts.contracts.spec_drift --update [--source NAME]`, never edited by hand; read monthly by the provider contract review).
- Provider contracts `contracts/providers/<provider>/openapi.yaml` (requests and the responses the adapter reads; TEST_COVERAGE_SYSTEMIC_RFC §4a, P17) are written only by `make contract-extract PROVIDER=<p> [REF=<sha>]` (`scripts/contracts/extract_subset.py`, its `PROVIDERS` table: fields, variants, open paths, query parameters, ALLOWED gaps, `responses`), never by hand. `tests/unit/contracts/test_provider_subsets.py` checks them; the Anthropic one must equal a fresh extraction from the installed SDK (`slow`), so an SDK pin bump needs a regeneration. Recorded provider exchanges `tests/fixtures/providers/<provider>/` are written only by `make contract-record PROVIDER=<p>` (`scripts/contracts/record.py`: real, paid calls under a cap; `DRY_RUN=1` first), never by hand; no test calls a provider.
- Docs-only PRs skip the CI suite but still run the doc-reading tests listed in `scripts/ci/docs_only.py` (`DOC_READING_TESTS`; the root `CLAUDE.md` "Commands" section and that file's docstring define "docs").

```
tests/
  conftest.py     — fixtures + the plugin in tests/plugins/ (suite lock)
  plugins/        — pytest plugins: the suite lock, `network_guard.py` (the offline integration and G2 runs)
  unit/           — offline, no real service. Fakes and in-memory repositories. conftest.py = the network guard
  integration/    — `offline/` (mocked or scripted, no network: adapter wire contracts, sandbox tunnel, flows; run by `make test-integration` under the network guard, part of `make check` and `make ci`; the offline G2 end-to-end test `offline/test_drive_g2_end_to_end.py` runs in its own `make test-g2-offline`). Nothing here calls a real service: a test that writes to Firestore or GCS belongs in `cloud/`
  support/        — shared fakes (fact_store.py, firestore_eval.py), network_guard.py, plugin_runs.py, semantic_mutants/
  contracts/      — adapter contract rules (adapter_contracts.py); `openapi_contract.py`: `assert_request` checks a request against `contracts/providers/<provider>/openapi.yaml` (its tests: `tests/unit/contracts/`)
  cloud/          — the cloud gate: real writes to the Firestore test database (parity scenarios, `test_prompt_4level_cloud.py`, the store kits) and, with `TEST_GCS_BUCKET` / `TEST_TASKS_QUEUE` set, the GCS test bucket and the paused Cloud Tasks test queue (`make test-cloud`); never in the CI gate, weekly in the cloud (`Firestore parity`: all three)
```

## The convention

- **Fakes with semantics over call assertions.** A test of a store or a service asserts what ends up stored and what a
  reader returns, against a fake that evaluates (`tests/support/firestore_eval.py`, `tests/support/fact_store.py`,
  `tests/unit/adapters/firestore_drive_eval_fakes.py`, the in-memory repositories). `AsyncMock(spec=Port)` plus
  `assert_called_once()` proves the code called the neighbour, never that the neighbour would do the right thing; it
  is how a dropped filter, a flipped sort and a lost field stayed green. Use a mock for a boundary you do not own
  and only to script its answer; assert the outcome, not the call. Same for services above the ports: do not mock an
  internal service without a spec.
- **An adapter needs a behind-port test at its boundary** (SDK, HTTP or database), per
  `docs/how_to/ADAPTER_WIRE_TESTING.md`: mock the SDK object, not the port, and pin the wire format. Line coverage
  produced by a `MagicMock` SDK is not evidence of behaviour: a reviewer does not accept it as the adapter's test, although the
  floor still counts it.
- **The aiohttp boundary has one fake.** A test that needs the HTTP surface the To Do, Gmail and Slack webhook adapters use takes
  `tests/support/http_boundary_fake.py` (`install(monkeypatch)`, exact-path routes, unrouted URLs fail loudly), never a new fake.
  That rule covers stateless wire tests; `tests/support/graph_drive_fake.py` and `tests/support/google_drive_fake.py` are stateful Graph and Drive v3 fakes that serve the drive
  contract suite (`tests/contracts/user_drive_contract.py`) only.
- **Drive fakes** (multi-drive): `tests/support/fake_drive_adapter.py` (a `UserDrivePort` for any kind, registered under
  several kinds in the two-provider tests), `drive_handles.py` (handles), `drive_connection_repo.py` (in-memory
  `DriveConnectionRepository`) and `drive_connections.py` (connection builders). Take these; do not write a per-file drive fake.
- **No test calls a real LLM**, and no unit test touches the network (below). A test that needs a real store writes only to the
  test database or bucket and lives in `tests/cloud/`; a mocked or scripted cross-component test lives in `tests/integration/offline/`.
- One test class per service or agent. `@pytest.mark.requirement("REQ-XXX")` for business requirements.
  Arrange-Act-Assert.

```python
async def test_content_update_writes_a_new_version(store):        # store = FactStore(): real adapter, repo and service on a fake Firestore
    fid = await _create(store)
    res = await store.adapter.update_fact(fid, {"content": "lives in Springfield"}, ACC)
    new = store.docs[res["fact_id"]]                                # assert on the raw stored documents, not on a mock call
    assert new["text"] == "lives in Springfield" and new["version"] == 2
    assert store.docs[fid]["superseded_by"] == res["fact_id"]       # the old document is closed in the same commit
```

## Where a test goes, and what gets no test

Tests here are written by agents faster than anyone prunes them, and every rule of this file adds tests. Without the
rules below the suite keeps a second and third copy of a behaviour: the old test stays where the code used to live, each
delivery step opens its own file, and every refactor then breaks all the copies. These rules keep one home per
behaviour; they never lower what is detected.

- **One primary test file per `src` module** (per behaviour area for a large module). A new assertion goes into it, and
  the same logic on another input becomes a row of the existing `parametrize` table. A new file needs a reason that
  still holds in a year: another harness (a kit, a world, a wire test) or another subject. A delivery slice, a review
  round, a mutation survivor or an added field is not a reason, and neither is the reviewer rule: adding a test to an
  existing file edits no existing test.
- **A new field of a codec or a record** extends the every-field round-trip case; it gets no file and no test of its own.
- **One contract on several subjects** (the same answer contract on several agents, one claim on several task types) is
  one contract module parametrized by subject, the subject's file holding only its builder. Where the code does not
  branch on the subject, one subject is enough.
- **Retire what is superseded** (root `CLAUDE.md` -> "Tests - REVIEWER RULE"): tests move with moved code, and a test
  whose behaviour a stronger test now asserts is deleted in the same PR, listed with its covering test.
- **No test for:** the shape of an ABC (an abstract method exists, a signature, an `AsyncMock(spec=Port)` returning what
  it was told): `mypy --strict` on `src/ports` and the hexagonal test own that; a one-line forward or a piece of wiring
  that the production graph test and the ledgers already walk ("The production graph"); pydantic, dataclass or stdlib
  behaviour; a line executed only to raise coverage, whose assertion is `is not None` or `isinstance` (assert the
  outcome or leave the line to its floor); code with no production caller (delete the code and its tests).
- **A call assertion is kept only where the call is the outcome** (an argument the unit computed, at a boundary we do
  not own), and then over a fake where one exists.
- **Text and value pins.** Exact wording is pinned only where code parses it or it is a contract with a model, once, in
  one place; presentation wording is not pinned. Values that change by decision (tier to model, deploy flags, version
  constants) are pinned as one table per adapter or deploy file, not one test per value.

## Invented cast

The repository is public (root `CLAUDE.md` -> "PERSONAL DATA RULE"). An example about a person's life (a name, a
relative, a place, a document, a number, a contact) uses only the owner's invented universe; its location is given in
the session setup, and nothing from it is copied into this repository. Only elements the universe already holds are
used, as stated there; it grows only with the owner's word, so a missing detail means choosing another element it
holds. Nothing comes from real life, memory, journals, chat history or `get_user_context`, not even with the
names swapped. Contacts use reserved ranges only (`example.com`/`.org`/`.net`, `.test`, `.invalid`, `+1 555 01xx`).

Tests of the personal-data gate use invented markers of their own (`tests/unit/scripts/test_pii_*.py`).

## The network guard and the gRPC tripwire (H3)

Every test under `tests/unit/` (autouse fixture in `tests/unit/conftest.py`, `tests/support/network_guard.py`; it covers test bodies and
function-scoped fixtures, while module/session fixture setup and import-time code are not guarded — keep them fake-only) runs with
`connect()` to anything but `127.0.0.1`/`::1`/a unix socket refused (`pytest-socket`; creating and binding sockets
stays allowed, so asyncio loops and loopback servers work) and with a tripwire on `google.auth.default`,
`grpc.secure_channel` and `grpc.aio.secure_channel` unless the target is localhost (Firestore talks through gRPC's
own sockets, which the socket guard does not see). Since loopback is allowed, the guard also removes every proxy source a client
could tunnel out through: the proxy variables (`HTTP(S)_PROXY`, `ALL_PROXY`, `GRPC_PROXY`, both cases) and urllib's system-proxy lookup
(`getproxies_macosx_sysconf`, the Mac's `scutil --proxy`, e.g. a local intercepting proxy; it holds after a test rewrites `os.environ`). `tests/integration/offline/` and the offline G2 test get the same guard from
`-p tests.plugins.network_guard` in `make test-integration` and `make test-g2-offline`. When it fires: use a fake or a loopback server; a test that
must write to a real store belongs in `tests/cloud/` behind its guards. Do not disable the guard in a unit test. **Out of scope, by decision:** subprocess
children (drive parser, sandbox engine, ffmpeg).

## Fake against the real thing: the parity scenarios (P5)

`tests/support/firestore_parity.py` holds one set of scenarios, each with ONE documented expected value, run on three backends:
H1 in the unit suite (`tests/unit/support/test_firestore_parity.py`),
the Firestore emulator in the same file when `FIRESTORE_EMULATOR_HOST` is set (`npx -y firebase-tools@latest setup:emulators:firestore`,
then `java -jar ~/.cache/firebase/emulators/cloud-firestore-emulator-v*.jar --host=127.0.0.1 --port=8085`; it does not refuse a
query for a missing index, so those scenarios skip), and the test database in `tests/cloud/` (`make test-cloud`). The test database
is the arbiter. A new kit that leans on a Firestore behaviour H1 has not been checked for adds a scenario here first. The cloud
run (switched on by `RUN_CLOUD_TESTS=1`, which `make test-cloud` sets; a bare pytest skips it) reads `TEST_FIRESTORE_DATABASE`, `TEST_SA_EMAIL` and `GOOGLE_CLOUD_PROJECT` from the environment or the repo's dotenv file,
refuses to start unless the database ends in `-test`, is not the live one and the client uses the test service account's
impersonated credentials, and creates the scenarios' indexes once (up to 15 minutes; the Admin API lists every group's indexes under one group's parent, so `ensure_indexes` filters by the group's name: unfiltered, an index of another group with the same fields counted as present and READY, the likely cause of the scenarios once seen failing after READY; after READY it runs a probe query per composite, `probe_query` of `tests/support/cloud_indexes.py`, and retries a "currently building" answer with backoff for up to 10 minutes, since a fresh index can still refuse a query then; one served probe is not a stable signal, so the kits' client also retries that one answer on every query RPC, `BuildingIndexRetry` of `tests/support/kit_backend.py`). The weekly `Firestore parity` workflow (`.github/workflows/parity.yml`, Sunday 03:00 UTC and `workflow_dispatch`) authenticates through Workload
Identity Federation as the test service account and runs `make test-cloud` (artifact `parity`: `parity.xml`, `parity.log` with the 40 slowest test phases; never red for a failed scenario). A hand-started run takes `python`, `pins` (pip pins after the requirements) and `select` (`-k`): an A/B of the run's speed on the same runner when a weekly run slows down.
`tests/cloud/conftest.py` accepts default credentials that already identify as the test service account, otherwise it impersonates as before; every guard
is unchanged. The workflow also passes `TEST_GCS_BUCKET` and `TEST_TASKS_QUEUE` (optional: an empty secret only warns and its tests skip). The parity artifact is redacted (six values are replaced before upload: the three required secrets, the two optional ones and `TEST_WIF_PROVIDER` with the ids inside it); the job is red when a secret is empty, federation fails, zero tests ran, or `parity.xml` is missing or unreadable; when the redaction itself fails both files are deleted and the upload is skipped. The Sunday 03:00 UTC run can collide with a manual `make test-cloud` (no lease yet). One runner at a time: the workflow runs under a `concurrency` group (no lease document).

**GCS has its own set** (`tests/support/gcs_parity.py`, run against the fake in `tests/support/gcs_fake.py`): on the fake in the unit suite (`tests/unit/support/test_gcs_parity.py`), and on a versioned test bucket in `make test-cloud` through `tests/cloud/test_gcs_parity_cloud.py`, which skips without `TEST_GCS_BUCKET` (the weekly workflow passes it; the bucket guards are the `gcs_bucket` fixture of `tests/cloud/conftest.py`, shared with the GCS store kits). A new GCS feature = a new scenario in `tests/support/gcs_parity.py`.

**The paused queue** (`tests/cloud/test_task_queue_cloud.py`): the real `GcpTaskQueue` enqueues onto the Cloud Tasks queue named by `TEST_TASKS_QUEUE` (optional `TEST_TASKS_LOCATION`, default the deploy region); the test asserts the task exists with dispatch count 0 and that a repeated dedup key is refused as ALREADY_EXISTS (worker task: `None`; agent task: the same name). Guards fail, never skip: the name ends in `-test`, is none of the live `agent-tasks-*` / `alek-bot-tasks-*` / `drive-sync-*` names, and the queue is PAUSED before the first enqueue (the test never pauses a queue). Tasks it creates are deleted at the end; it skips without the variable.

**Every composite query has an index in git** (`tests/unit/test_every_indexed_query_has_an_index.py`, offline, in `make check`): a static walk over `src/adapters/` rebuilds each query and asks H1's index model whether `config/firestore.indexes.json` serves it. A new adapter query that needs a composite and has none fails there; `UNRESOLVED_CALLS`, `UNRESOLVED_SITES`, `DOCUMENTED_UNINDEXED` and `KNOWN_MISSING` (strict xfail `P12-D<n>`) only shrink, each line with its reason. Index deploys stay the owner's: the test never edits the JSON.

Extending the fake with a new Firestore feature = a new scenario in `tests/support/firestore_parity.py`, run on the emulator and with `make test-cloud`; an adapter that starts using a feature the fake lacks fails loudly (unsupported operator / no such method) — extend the fake then, never work around it in the test.

**A store whose transactions can meet must survive contention on the fake**, as it must on the test database: run them through `run_transaction` (`src/utils/firestore_transaction.py`). `EvalDb` transactions contend by default and deterministically: each transactional read yields to the event loop once (a `get_all` once per document), so gathered transactions interleave; the older transaction commits first (a younger commit on a document an older one read waits for it, bounded); a younger one that read a document the commit wrote gets `Aborted` on its next read (the client's decorator does not retry it) or on its commit (retried, five attempts, then the client's `ValueError`). A test with no concurrent transaction sees no change, except one that counts event-loop ticks across a transactional read. Hook commits (`interfere_on_txn_*`) wound nothing, so a test whose only contention comes from hooks under-reports read-side aborts. `ABORT_CONTENDING_TRANSACTIONS` in `tests/support/firestore_eval.py` is the one switch (on); the parity scenario `transactions_contended_by_many` compares the outcome with the test database.

## Store kits (P11)

- **The rule.** Every public class of a store module in `src/adapters/` that implements a port (`firestore_*`, `gcs_*`, `gcp_task_queue`,
  `fact_management_adapter`, the `*_queue` modules, `prompt_v3/firestore_*`) is run by a kit over a fake with semantics (`EvalDb`, the GCS
  fake, the Cloud Tasks client fake) or sits on the allowlist with a reason. A second rule goes by import: a module of `src/adapters/` that imports a `google.cloud` firestore, storage, tasks or bigquery client either matches those names or is on `NOT_STORE_MODULES` with a reason. Lines only leave the allowlist; a new line needs the owner's OK.
- **The two files.** `tests/support/store_inventory.py` is the one definition: the discovery (AST, no adapter imported), `KITS` (class -> kit
  files), `CLIENT_FAKES` and `BUILDERS` (how a kit's source is recognised). `tests/unit/adapters/stateful_store_allowlist.txt` holds
  `module.Class  # reason`. `test_every_stateful_store_has_a_kit.py` fails a class in neither or both, a kit that imports the class but builds it
  over no fake, or over a mock (`MagicMock()`, a default `patch`, `adapter._client = MagicMock()`: a mock for a configuration argument next to a fake client is fine), a stale allowlist line and a `KITS` key that names no store.
- **A new store** gets its kit in the same change and one `KITS` line, not an allowlist line (a new line needs the owner's OK).
  A kit that builds its store through a new helper or fake adds its name to `CLIENT_FAKES` or `BUILDERS`, never an edit of the rule.
- **The same kits on the test database (P12).** A kit builds its store over the `kit_db` fixture (`tests/support/kit_backend.py`):
  `kit_db(indexes=..., groups=...)` takes `EvalDb`'s arguments and is `EvalDb` in the unit suite. `make test-cloud` collects every kit
  file of `KITS` again through `tests/cloud/test_kits_cloud.py` (one child per file, from the kit itself) with `kit_db` overridden by the
  real client behind the cloud guards: a name mapped in `groups` to `development_X` runs on `test_X` with the composites of
  `config/firestore.indexes.json` for `development_X` created first (any other name runs on `test_kits_<name>`), and every collection a test
  touches is purged before its first use and after the test. A kit without `kit_db` is one skipped collector.
  A kit whose store runs vector queries passes its test vectors' dimension, `kit_db(..., vector_dimension=2)`: the vector
  indexes are rendered at it on the test database (Firestore finds a vector only through an index of its own dimension), and
  `EvalDb` refuses a query vector of another dimension and does not find a stored one, as Firestore does.
  - **Nothing is silently lost there.** `db.collection(name).docs` is the raw view, written through for documents and top-level fields;
    a nested value is frozen (a nested edit such as `docs["u1"]["config"]["x"] = …` raises: assign the top-level field instead). A
    public attribute set on the database or a collection raises, except `yield_on_get`, which only interleaves the fake's reads: keep
    a test that sets it only when its assertion holds under real concurrency, else mark it; and except a replaced method of the real
    object: a fault injected with `monkeypatch.setattr(<store's collection>, "document", <failing stub>)` runs on the real backend too
    (one wrapper per path, the one the store holds), so such a test is converted as it is, never marked. A replacement the adapter
    never calls fails the test ("never reached on the real backend"): a fault on a subcollection, or on a document reached through
    `db.document(path)`, must be injected where the adapter calls it (the real document reference, not `db.collection("a/d/sub")`),
    or the test is `h1_only`. One database per test: a second `kit_db()` call in a test raises (share the db, or mark it). `collections()`, `recursive_delete()` and an
    `indexes=` other than `None` or the repository file raise. Building an `EvalDb` anywhere in a kit (import time, any fixture scope)
    fails, and every Firestore client a kit test builds must be on the test database.
    A raw write from inside a transaction's body never returns there (the transaction holds what it read, an empty query result
    too, and the body waits for the write: `504 Deadline Exceeded`): race two calls of the store, as
    `test_a_sitting_written_since_the_days_were_read_runs_the_commit_again_over_it` does.
  - **`h1_only`.** A test that drives a fake-only hook (`interfere_on_txn_*`, `raise_on_txn_read`, a patched `EvalDocRef`, `versions`,
    `txn_versions`, `cols`, `commits`, `executed`, `_check_index`, the collection's `fail =` switch, the drive fake's `transactions[...]`
    log and its `contended(...)` stand-in, `EvalDb(`, `indexes=[]`, a naive datetime written raw
    in the test itself) carries `@pytest.mark.h1_only("<why>")` and is skipped there;
    `tests/unit/support/test_h1_only_marks.py` checks each mark names a reason and reaches one of those hooks. `h1_only` is forbidden on
    a test that fails on the real backend: the test database is the arbiter, so the fake is fixed, or an adapter defect is a strict
    xfail `P12-D<n>`. A missing index is a setup gap, never a mark: `render_indexes` renders composites only (a coaching subcollection of the project record, `SUBCOLLECTION_GROUPS`, gets its group's composites under its bare name on its first use, `render_subcollection_indexes`), so a kit whose adapter
    runs a collection-group query with a filter first adds its COLLECTION_GROUP single-field override to the cloud index model
    (Admin API `update_field`); no converted kit reaches one today (`firestore_drive_index_repo.py`'s `_subdoc_refs` is called
    from `scripts/` only, not by `test_drive_index_v2_parity.py`).
  - **GCS kits** take `kit_gcs(buckets=...)` (`tests/support/gcs_kit_backend.py`): `FakeGcs` in the unit suite, the versioned
    test bucket in the cloud gate, each test under its own `kits/<run id>/<n>/` prefix (erased before and after; the client
    adds the prefix and takes it off every name it returns). A bucket declared `plain` is inspected (`versions`, `live`,
    `names`) as its live versions, exact for adapters that never address a generation. `fail_next` and `on` run on the bucket
    too, around the real request; one planned and never reached fails the test. Access changes are refused, any other
    `storage.Client` a GCS kit test builds fails. Fake-only: `signed_urls` and `clock=` (`@pytest.mark.gcs_fake_only("<why>")`,
    checked by `tests/unit/support/test_gcs_fake_only_marks.py`; the same rule as `h1_only`).
  - **Builder-based contracts** keep their drive fake where `kit_db` is H1 and take the real database otherwise: `mirror_db(kit_db)`
    (`firestore_drive_mirror_fakes.py`: H1 does not evaluate a range on `__name__`) and `note_db(kit_db)` (`firestore_drive_note_fakes.py`:
    the notes' `versions` subcollection and the server clock), with `on_the_fake(db)` in place of `eval_transactions()`.
  - **Converting a kit.** The fixture swap is one `test(mechanical): …` commit (no assertion changed); the `h1_only` marks are a separate
    commit; the PR body gives each kit's passed / skipped / failed counts on the test database. One kit by hand:
    `RUN_CLOUD_TESTS=1 python -m pytest tests/cloud/test_kits_cloud.py -k <kit stem> -p no:randomly` (never `-p no:logging`: it
    removes `caplog`, which kits use; `--show-capture=no` trims a failure's captured gRPC debug log instead).

## Coverage floors and never-run files

- `.coveragerc` has `branch = True` and measures `src/` plus the root `*_main.py`; CI fails under the global
  `--cov-fail-under`, the per-file table (`scripts/check_coverage_thresholds.py`) and the **per-layer floors**
  (`scripts/check_coverage_layers.py`, branch-aware percent per layer). Floors rise, or are lowered with a reason line and the reviewer's OK: a floor is read from the CI run's 'Coverage per layer' output, never from a local run, and is raised only to that number − 0.3. The script
  prints "floor can rise to X" when that would be 0.5 above the floor; raise it in the same change. A floor may be lowered in the same PR that needs it, with a one-line reason comment next to the value and the reviewer's OK; the owner reads it in the diff (R9).
- The per-file table holds the auth files (verifiers, sign-in, MCP authorization, the gated webhooks and routes) at 100 % lines (P7):
  a refusal line no test runs fails the CI coverage gate.
- `tests/unit/web/test_every_route_refuses_anonymous.py` probes every route of every deployed blueprint with an anonymous request: a new
  route or blueprint must be refused (nothing touched or written) or listed in its `PUBLIC` with a reason.
- **Never-run files:** the layer script also fails on any measured file (`src/` or a root `*_main.py`) with statements and
  no covered line, naming it. A new module needs a test that runs it (or it is dead code: delete it); there is no allowlist.
  A zero-statement file (an empty `__init__.py`) never trips it.

## The production graph: wiring and reachability (P9)

The main service's non-web objects are built by `build_application_graph(config, db_client)` (`src/composition/application_graph.py`);
`main()` calls the same function, so a test that builds it tests production's wiring, not a copy.

- **The sealed environment** (`tests/support/prod_env.py`): `seal()` empties `os.environ` to a keep-list, then
  `apply_deploy_env()` sets what the `alek-bot-dev` step of `cloudbuild-dev.yaml` sets (its `--set-env-vars`, its `--set-secrets`
  names with shaped fakes, `K_SERVICE`, the build substitutions) and the real `load_settings()` runs. The `.env` file is never read.
  A test that needs the deploy's values uses this, never a hand-made `config` dict.
- **The fixture** (`prod_graph`, imported from `tests/support/prod_graph.py`): the built and started graph over the H1 fake and a recording Cloud Tasks
  client, with one user's eager and lazy agents built. Use it for any "is X wired in production" question.
- **Which tests are slow.** The tests that build the graph (each builds it, starts it and builds one user's
  eager and every lazy agent) or boot `main()` (and send every trigger) are `slow`; most source-reading guards are fast (the execution-context
  test, the main.py construction allowlist, the checker self-tests); a guard that parses all of `src/` is `slow` (the enqueue-site tests of
  `test_worker_triggers.py` and `test_worker_payload_fields.py`). A forgotten dependency shows up as an unledgered `None` only when `slow` tests run (`RUN_SLOW_TESTS=1`); a bare `pytest <file>` skips them silently.
- **Producer and consumer payloads** (`tests/unit/test_worker_payload_fields.py`) tie every `/worker` producer to its consumer's reads: a new task
  type or payload key is added on both sides or listed in the test's allowlist with a reason.
- **The boot test** (`tests/unit/test_main_boots_offline.py`): runs the real `main()` offline, pins the full `url_map`
  (`main_boots_offline_url_map.txt`) and the keywords of every blueprint factory call, and sends every trigger through `/worker`
  against a pinned per-type table. Five rows are seeded in `_probe` (`_seed_rows`); seeding stays in `_probe` because
  `test_worker_redelivery_route.py` replaces it and needs unseeded rows. `tests/unit/test_worker_triggers.py` ties the scheduler script and the enqueue sites to
  `WorkerHandler`'s branches; `tests/unit/test_main_construction_allowlist.py` limits what `main.py` may construct itself.
- **The ledgers** (`tests/unit/composition/wiring_none_ledger.txt`, `wiring_instance_ledger.txt`; checks in `tests/support/wiring_ledger.py`):
  every `None` the walk finds and every instance count is listed with a reason; both fail **both ways** (an unlisted `None` or count,
  and a listed line whose `None` or count is gone). The reason is one of `off-in-prod`, `optional-knob`, `lazy`, `runtime`,
  `by-design`, `defect:D<n>` (the id from the P9 defect list), followed by evidence of at least two words. A count-1 line of `wiring_instance_ledger.txt` is a registration and
  is the implementer's to add; counts above 1 and every line of `wiring_none_ledger.txt` are the reviewer's decision, not a way to make a
  test pass. A `defect:` line is a wiring fault someone owns. The URL-map pin `main_boots_offline_url_map.txt` is rewritten from the booted app (header kept, sorted) by `UPDATE_PINS=1 RUN_SLOW_TESTS=1 pytest tests/unit/test_main_boots_offline.py` (single file, no `-n`); without the variable nothing is written. The implementer commits the rewritten pin and the task reviewer reads its diff (no separate approval); a new route must also be refused or listed in `PUBLIC` of `tests/unit/web/test_every_route_refuses_anonymous.py`. Line forms:
  - `wiring_none_ledger.txt`: `<key>  # <reason> <evidence>`, the key a path from `app` (exact), `Class.attr` (None on every walked
    instance of the class) or `Class.attr*` (any instance may be None; refused on adapter, service, handler and composition classes);
  - `wiring_instance_ledger.txt`: `<module.Class> <count>  # <reason> <evidence>`; a count above 1 names where each instance is built.
- **Mutation** (`wire-drop` replaces one argument or dict value with `None`; `call-skip` drops one `attach_*`, `register_*` or `set_*`
  call). The weekly run covers the builder and `main.py` (registered targets); each mutant runs the graph tests in a child process (about 950 mutants).
  A survivor gets a new assertion in the module's primary test file ("Where a test goes"); the reviewer alone rules a mutant equivalent in `wiring_equivalent_mutants.txt`.
- **Not covered, by decision:** a wrong but non-None object of the right type; producer and consumer payload fields that disagree;
  an enqueue literal in dead code; the rollback env switches; the wiring of `indexer_main`, `job_main`, `relay_main`; a secret that is
  empty in Secret Manager; the four env reads made at import time, before the seal. They are listed in the RFC's "Built (P9)" note.

## Composition ratchets (`tests/unit/architecture/`)

AST checks over `src/` that keep the wiring from regrowing: constructor arity (≤ 12 params in handlers, services,
composition), late wiring (`attach_*`/`set_*`/`register_*` calls in composition and `main.py`, setter methods in services
and handlers), writes to another object's private attribute, injected dependencies stored and never read, composition
function size (≤ 150 lines), deploy literals outside `DeployTopology` (the service URL, queue suffix and regions are read only in
`composition/deploy_topology.py`); plus `tests/unit/composition/test_platform_handler_parity.py`
(Slack and Telegram `ConversationHandler`s differ only in the declared platform-only attributes). Today's offenders sit in
the `*_allowlist.txt` next to each test, and the lists only shrink: a new offender fails, and so does a line whose offence
is gone or whose count fell (lower or delete it in the same change). A new line is never the way to make new code pass —
pass the dependency in the constructor, split the class. Lines marked `permanent` are the Registry pattern or a real cycle.
Several of these checks are `slow` (they parse all of `src/`).

## The coaching wall (`tests/unit/architecture/`)

`test_arch_coaching_wall.py`, `test_arch_coaching_no_type_literal.py` and `test_arch_no_import_cycles.py` (COACHING_PLATFORM_RFC §7.1-7.3)
read imports through `tests/support/arch_imports.py`, the collector REQ-ARCH uses. Where the kernel and the types live, and
the Learning list, is `tests/support/coaching_wall.py`: a PR that deletes a listed module or moves it under `coaching_types/`
deletes its line there (the list only shrinks; a listed module that is gone fails). Rule 3 (no file outside `src/composition/`, its own
type's folders and `tests/` imports a type package; `scripts/` included) has no allowlist: a host file that needs a
type's behaviour gets it through a hook of `src/domain/coaching_hooks.py` that composition fills. The cycle allowlist only shrinks too:
a cycle that is gone or smaller fails until its line is deleted or replaced.

## Mutation check: the weekly run

Mutation testing is the weekly cloud run (owner decision 2026-10-27). The driver below is the tool the run uses. Mutants: a dropped `order_by`/`where`/`select` field/`model_dump` field/dict key of a
written document/write/forwarded keyword, a flipped sort direction, an `except` that returns success.

```bash
python -m tests.support.semantic_mutants --module src.adapters.firestore_repo \
    --tests $(python -m tests.support.mutation_targets --tests-for src.adapters.firestore_repo) [--equivalent FILE]   # one child pytest per mutant; exit 1 if any survives
```

The test list is computed, not hand-written: `python -m tests.support.mutation_targets --tests-for <src.module>` prints every `tests/unit`
test file that reaches the module through imports (it follows imports only through `tests/` modules, never through `src/`). The 22 wiring targets also get the graph group `graph_tests()` (every unit test reaching `prod_graph`, `worker_triggers`, `main` or `application_graph`). `extra` is the escape hatch for a test that reaches the module only through `src` or only through a conftest fixture
(conftests are never followed). For a registered target `--tests-for <m>` prints the full list (computed closure + graph group + `extra`); it exits 2 with a message when no unit test reaches the module.

Statuses: killed, survived, equivalent, and `error` (the selected tests never loaded the module, or the run could not tell; exit 2;
not a pass). `except-success` skips handlers that only log and already return the success value. Slow tests run in the mutant
children (`RUN_SLOW_TESTS=1`).

A survivor means the tests do not notice that defect: write the assertion that does (the Monday routine does it from the weekly
report). Run that new test on the **unmutated** code first: it passes → `test-gap` (the code was right, a check was missing); it
fails → `code-bug` (a real defect in current code; the weekly routine has no `src/` authority, so it pins it as a strict xfail
`MUT-D<n>` and tells the owner). Each survivor's class goes into the owner's mutation ledger (kept outside this repository; the
`delivery` skill names it), so the mutants' yield in real defects is measurable. `--equivalent` takes `key  # reason` lines (the
8-hex key in the report) and is the reviewer's tool, never the implementer's.

Registering a package's modules in `tests/support/mutation_targets.py` (`MutationTarget(module, equivalent, operators="default", graph_group=False, extra=())` in `TARGETS`)
is part of "package done"; a unit test fails when a `*_equivalent_mutants.txt` file has no registered target. The driver takes
`--report PATH` (JSON) and `--no-fail` (exit 0 whatever survived). The `Mutation survivors` workflow (`.github/workflows/mutation.yml`,
Sunday 02:00 UTC and `workflow_dispatch` with an optional `module`) runs one job per registered module with `--report --no-fail` (the matrix only names the jobs, each asks `mutation_targets --driver-args <module>` for its arguments: a job output is capped at 1 MiB) and
uploads `mutation-<slug>` per module and `survivors` (`survivors.md`, `survivors.json`). `survivors.md` lists every registered module: `missing` when a job produced no report (baseline failed, timed out), `partial (N of M)` when the job was cut; the report is rewritten after each mutant. The verdict is also printed as check-run annotations (≤ 10 per step, 4000 chars each) for the cloud reader. Survivors are read by the Monday routine (a
scheduled cloud session), which writes the killing assertion or proposes an `equivalent` line, as a test-only PR.

## Clock tests (P16)

- Instants come from `tests.support.clock_instants` (the 2026 DST transitions, skipped and repeated local hours, month ends, UTC midnight); never
  retype one in a test.
- Pin a clock per module with `pin_datetime(monkeypatch, module, instant)`, and re-pin at every step that moves time. A third-party clock such as
  PyJWT's is pinned in its own module. No freezegun or time-machine.
- Compare a fold-1 value through `.astimezone(timezone.utc)`: aware datetimes with different folds can compare equal.
- Example zones are Europe/Berlin, Europe/Helsinki and America/New_York.
- A new test with a DST or month boundary uses this harness. Open defects are strict xfails with their `P16-D<n>` id
  (`TEST_COVERAGE_SYSTEMIC_RFC.md` -> "Built (P16)").

## Redelivery and interleaving (P15)

- **`tests/support/redelivery_world.py`** is the world for any handler-level redelivery test: the real `WorkerHandler`, claim store, note
  store, `UserNotificationService`, `RemindersService` and `GcpTaskQueue` on one `EvalDb`, a scripted agent turn and recording channels, plus
  `deliver`, `deliver_twice` (two task names the claim does not merge, in sequence or under `asyncio.gather`; `names=None` sends Scheduler
  bodies), `deliver_with_retry` (a retry is delivered only when Cloud Tasks would: a raise, `>= 500` or `429`) and `Rendezvous`. Use it; do not
  build a second one.
- **Inside a strict `xfail(raises=AssertionError)` every precondition uses `require(cond, what)` or `Twice.reraise()`** (they raise
  `PreconditionFailed`, which is not the expected failure), never a bare `assert`: a bare `assert` precondition would turn a broken setup into a
  silent XFAIL. Only the outcome assertion is a bare `assert`. A gathered pin takes `require(rv.met and not rv.stalled, ...)` as its race evidence.
  The exception: when the flipping fix keeps the losing delivery away from the race point (a lease, so it never reads), `rv.met` would flip with the
  fix, and the precondition is `twice.overlapped and rv.reached.is_set() and not rv.stalled` (P15-D5, first test of
  `test_worker_redelivery_chains.py`).
- **A gathered test forces its interleaving and asserts that it happened.** `collection.yield_on_get = True` interleaves document reads only; a
  query never yields, so a race whose read is a query takes a `Rendezvous` (or an `asyncio.Event` gate). A serial run must fail the assertion that
  the interleaving happened.
- **Agent instance state** (`tests/unit/agents/test_agent_request_state_meta.py`): agent instances are per-user singletons serving concurrent
  executions, so a write to shared state outside `__init__` (`self.*`, class state, module-level names) in any class under `src/` that derives from
  `BaseAgent` needs a line in `tests/unit/agents/agent_instance_writes_allowlist.txt` with a reason (`constructor-only`, `lazy-cache`,
  `cross-request-by-design`, `port-call`, `dead-write`, `defect:<id>`) and evidence; `constructor-only`, `lazy-cache` and the lock are checked
  mechanically, and a lock is never a reason alone: it comes only as `cross-request-by-design+lock-guarded` or `lazy-cache+lock-guarded`. A line is
  `<path>::<Class>.<method>::<key>  # <reason> <evidence, at least two words>` (the key is the dotted attribute path up to the first subscript or call,
  no line numbers). It fails both ways (a write with no line; a line whose write is gone).

## Service seams (P13)

- **`tests/support/seam_world.py`** is the world for a test that crosses a service seam from an entry path (`/worker`, `AgentWorkerHandler`,
  `ConversationHandler`): the production services between the handler and the agent (`AgentCoordinator`, `UserNotificationService`,
  `DocumentDeliveryService`, `TaskDispatchService`, `RemindersService`, `WorkerHandler`, the session store), wired as `build_application_graph`
  wires them (the deltas are in the module docstring), with scripted stand-in agents registered in the real coordinator, recording channels,
  media ports and Cloud Tasks client, all on one `EvalDb`. Use it; do not build a second one. Its self-test is `tests/unit/support/test_seam_world.py`.
- **Set the primary channel and make the origin differ from it**, so a dropped `origin_channel_id` / `origin_platform` lands the result
  somewhere else and the test sees it. Assert the outcome the boundary recorded (the channel and text posted, the history pair, the Cloud
  Task body), not a call.
- **A stand-in that runs out of steps is swallowed**: the coordinator turns the `RuntimeError` into a failed turn. Every pin, and every
  control whose pass could come from an exhausted script, starts with `require(not world.unscripted(), ...)`. Strict xfails follow the
  rules of "Redelivery and interleaving (P15)" (`require` for preconditions, the outcome assert last).
- **The PromptBuilder and SearchEnrichment seams** run through the real Smart and Router: `tests/unit/agents/core/test_smart_prompt_enrichment_seam.py`
  (real `PromptBuilder` over a seeded prompt store, `tests/support/prompt_seed.py`; the Smart is built with `tests/support/tool_e2e.py::smart_rig`).
- Files: `tests/unit/handlers/test_seam_worker_notices.py` (worker notices and video), `test_seam_agent_worker_delivery.py`,
  `test_seam_chat_turn.py`, `test_seam_background_runs.py`. Open defects are strict xfails with their `P13-D<n>` id
  (`TEST_COVERAGE_SYSTEMIC_RFC.md` -> "Built (P13)").

## Tool fields (P14)

- **`tests/unit/agents/tool_field_ledger.txt`** has one sorted line per field a model can send to a tool that writes something:
  `<surface>:<tool>.<path>  # <class> <evidence>`. `tests/support/tool_fields.py` `declared()` enumerates the fields from the production tool
  declarations; `tests/unit/agents/test_every_tool_field_is_stored_or_refused.py` fails both ways (a declared field with no line, a line for
  a field no longer declared) and checks every reference.
- **Classes:** `stored <ref>` (the referenced test asserts the stored effect), `refused <ref>`, `noted <ref>` (not used, and named in the tool
  result), `prompt-input <ref>` (reaches the model request and is stored nowhere), `verification <ref>` (checked, never stored),
  `read-only <reason>` (only a tool in `READ_ONLY` or a field in `READ_ONLY_FIELDS` of `tests/support/tool_fields.py`), `defect:P14-D<n> <ref>`
  (the declared field is itself the defect; its test is a strict xfail carrying that id). A `<ref>` is `<repo path>::<test name>`, lives in
  the surface's own e2e file and, except for `defect:`, is not an xfail; the field's leaf name must occur in the test's body or in a module-level
  constant or builder function it loads.
- **Add a field:** send it in a scripted call of the surface's e2e file (a module constant, or a module-level builder when ids exist only
  after seeding), assert its stored effect in a test there, then add the ledger line in sorted order.
- **The harness:** `tests/support/scripted_llm.py` scripts only the model; the agent's tool loop runs for real. A script that runs out raises
  `ScriptExhausted` (a `RuntimeError`, never an `AssertionError`, so a strict xfail does not swallow it) and counts in `unanswered`; **every test
  ends with the two script facts**, `llm.unanswered == 0 and llm.pending() == 0` (`require` them inside a strict xfail); each e2e file has one
  `test_the_scripted_calls_use_every_declared_field` (`unused(surface, tool, calls) == []` per tool), which a new field also fails. `tests/support/tool_e2e.py::smart_rig` builds a real Smart over a scripted
  model; P13 card F uses its keywords.
- Files: `test_consolidation_tool_fields_e2e.py`, `test_notes_agent_tool_fields_e2e.py`, `test_tasks_agent_tool_fields_e2e.py`,
  `test_drive_agent_tool_fields_e2e.py`, `test_projects_agent.py` (`tests/unit/agents/`), `core/test_smart_local_tools_e2e.py`,
  `tests/unit/services/test_fact_review_tool_fields_e2e.py`,
  `tests/unit/coaching_types/learning/test_coaching_tool_fields_e2e.py` (the `coaching` tool as Learning declares it). Open defects are strict xfails with their `P14-D<n>` id
  (`TEST_COVERAGE_SYSTEMIC_RFC.md` -> "Built (P14)").

## Markers and the machine lock (P1, `tests/plugins/`)

- **`@pytest.mark.slow`** — the test takes over 0.5 s with coverage on (setup + call + teardown). Skipped unless
  `RUN_SLOW_TESTS=1` (CI sets it). Put it on the test, or `pytestmark` when the cost is a module- or class-scoped
  fixture (under xdist whichever test uses the fixture first on a worker pays, so mark all its users). Do not mark a test
  slow to get a green run before asking whether it can be fast.
- **Other markers.** `timing`: asserts on wall-clock or CPU time; skipped unless `RUN_TIMING_TESTS=1` (`make test-timing`,
  CI after a merge to main); never in the everyday gate. `docker`: needs the built sandbox image and a daemon; skipped unless
  `SANDBOX_TEST_IMAGE` is set. `requirement("REQ-XXX")`: ties a test to a business requirement. `performance`: manual
  benchmarks against real Firestore.
- **`make test-affected` selects by executed Python lines** (`pytest --testmon`), so it can miss a test whose input is a data file or code run
  in a child process (e.g. `prompts_snapshot/` -> `tests/unit/prompts`). Never combine testmon with coverage. It passes `-n`, so it takes the one-suite lock and waits behind another session's
  full run.
- **One full suite at a time** — a session with `-n`, or with 2000+ tests, takes a `flock` on
  `$TMPDIR/alekbot-pytest-suite.lock` (`tests/plugins/suite_lock.py`), prints the holder every 30 s while it waits and
  gives up after `PYTEST_LOCK_TIMEOUT_S` (1800). `PYTEST_SUITE_LOCK=0` disables it. Tests that run an inner pytest through
  `pytester` start from `tests/support/plugin_runs.py::isolate_switches`, so the outer run's switches and lock do not leak.
- Tests of the machinery: `tests/unit/test_pytest_plugins_*.py`.

## Traps

- **`client.messages.stream(...)` returns an async context manager:** a mock of it is a plain callable that returns one
  (`stream(**kwargs)` returning an async-context object, as in `tests/unit/adapters/test_claude_adapter_deliver_response_wire.py`),
  never an `AsyncMock` that is awaited.
- **Never write an identity cipher** (`encrypt = decrypt = lambda x: x`) for a store test: it hides a missing
  record-bound AAD and a decrypt error turned into "not found". Use `tests/support/aes_gcm_cipher.py::AesGcmTestCipher`
  (real AES-GCM, random nonce) and subclass it to break one direction.
- **What counts as docs is `scripts/ci/docs_only.py`:** `src/skills/**` Markdown (the skill loader bundles it into the
  prompt) and any Markdown under `src/`, `tests/`, `scripts/`, `prompts_snapshot/` other than a `CLAUDE.md` is code
  input, not docs. A test that starts reading `docs/` must join `DOC_READING_TESTS` there
  (`tests/unit/scripts/test_docs_only.py` fails otherwise); a test that reads a root `*.md` or a `CLAUDE.md` is a known
  gap that meta-test cannot see.
- **A bare `MagicMock()` as `execution_context` makes every `_call_llm` raise `ProviderBreakerOpenError`:** its
  `resilience_port.is_provider_open(...)` answers a truthy mock (`base_agent.py`). Use a real `AgentExecutionContext`
  with `InMemoryProviderResilience()`.
- **A scripted LLM fake records `request.model_copy(deep=True)`:** `DelegationEngine` builds every request over one
  growing `history` list (`delegation_engine.py`), so a stored request aliases the final transcript.
- **A test whose only check is `pytest.raises(TypeError)` or `pytest.raises(Exception)` passes on an arity error:** after
  a signature change, grep for these and pin the message or the exact type.
- **Fact expiries in tests are relative to today:** the write path refuses an expiry at or before now + 1 day
  (`resolves_too_soon`, `domain/fact_lifecycle.py`); a fixed date goes stale.
- **A new skip-marked test changes an `x<count>` in `tests/skip_ledger.txt`:** only `tests/unit/test_skip_ledger.py`
  catches it; regenerate with `UPDATE_PINS=1 pytest tests/unit/test_skip_ledger.py`.
- **A constructor change needs `tests/unit/composition/test_worker_tasks_wiring.py` run by name with `RUN_SLOW_TESTS=1`:**
  the module is `slow`, so a bare `pytest` skips the one test that checks the production graph's runner objects.

## Existing tests are not edited to pass

The one who writes the code never edits an existing test to make it pass; a reviewer decides each edit
(root `CLAUDE.md` -> "Tests - REVIEWER RULE"). A failing test is the specification speaking. The network guard may fail
existing tests: record test id, exception and what it connects to, and hand the list to a reviewer.

Mechanical adaptations (R7): a rename or a signature or constructor-argument change that breaks existing tests goes in the implementer's
own commit titled `test(mechanical): ...` (an import path fixed after a module rename you performed needs no reviewer at all). The reviewer
reads that commit as a whole and checks one thing: no assertion changed. An assertion is changed when a different value, condition or count
is asserted; renaming an identifier or keyword inside an assert after a rename is mechanical. Behavioural edits stay per test under the reviewer rule.

Tests of deleted code are deleted in the same PR by the implementer and listed in the PR body; the reviewer checks that each deleted
test's subject is gone (not a weakening).

Tests of moved or superseded behaviour are retired in the same PR, each listed with the test that now covers it; the reviewer checks
that the covering test asserts at least as much and that no coverage floor fell ("Where a test goes").
