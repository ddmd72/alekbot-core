# Decision: Untrusted-content sandbox, slice S1 — a separate zero-role service runs `render.docx`

**Date:** 2026-10-20
**Status:** S1 (`render.docx`): live and accepted 2026-11-04 (the S0 b-f checks ran live
during the rollout, RFC §S0). S2: `render.pdf` live 2026-11-04 (PR #270); `render.png` built and tested, not wired (widgets render
in-process, O16; section "Slice S2" below). **2026-11-05: the in-process DOCX/PDF render path is removed** (owner waived O9's two-week wait): no `SANDBOX_RENDER` knob, no Node/ffmpeg in the main image.
**Context:** [UNTRUSTED_CONTENT_SANDBOX_RFC.md](../../10_rfcs/UNTRUSTED_CONTENT_SANDBOX_RFC.md) §4, §7 (S1), §8, §11, §12;
[worker_oidc_and_docx_sandbox.md](worker_oidc_and_docx_sandbox.md); deploy steps in
[`../../07_deployment/README.md`](../../07_deployment/README.md) § Sandbox render service.

## Decision

The script a model wrote for a DOCX (the least constrained input the product runs) executes in a **separate Cloud Run
service** whose runtime identity holds **no IAM role** and which is given **no secret**. The main service keeps
`DocxRunnerPort`; `SandboxDocxRunner` (`src/adapters/sandbox_client/`) is a second implementation next to
the only DOCX runner of the main service, built once at startup from `SANDBOX_RENDER_URL` (there is no in-process runner and no `SANDBOX_RENDER` knob; owner decisions O9 and O15). The same URL builds `SandboxPuppeteerRunner` (PDF); widget PNGs are not on the sandbox (owner decision O16, 2026-11-04: they render in-process, the cold start in the one-shot sandbox is too slow for widgets; `SandboxHtmlRenderer` and `render.png` stay built, not wired). Wired in `src/composition/sandbox_client_setup.py`; an empty URL degrades the feature (ERROR, everywhere, no raise). There is **no
fallback** to an in-process runner (none exists): a sandbox that is down degrades the render features (DOCX, PDF), nothing else.

Shape of the service (`sandbox_main.py`, `Dockerfile.sandbox` target `render`):

- **Two processes in one file.** `python sandbox_main.py` is the supervisor (PID 1, reaps orphans, imports no payload
  code); `--serve` is the Quart/Hypercorn server (HTTP/2 prior knowledge). One request per instance
  (`concurrency=1`, `SANDBOX_RECYCLE=always`): after the response the supervisor stops the instance.
- **The engine is a child under another uid** (`sandboxengine`, resolved at start). `ChildLauncher` applies rlimits
  (`RLIMIT_AS`, `CPU`, `FSIZE`, `NPROC`, `NOFILE`), a fixed environment allowlist, its own session and a process-group kill.
  The server never opens a path inside the engine-writable work directory: outputs are copied by the engine wrapper into
  a server-owned `0700` directory and streamed from there (ruling R8).
- **Callers are authenticated in-app**: the gate verifies the Google OIDC signature, the audience (the service's own URL,
  `SANDBOX_URL`) and the caller's email against `SANDBOX_CALLERS_RENDER`, per op prefix. On Cloud Run an empty or
  missing caller set refuses the start; with no URL the service starts in `unconfigured` mode (only `/health`, every
  op answers 503) so the first pass of the two-pass deploy can succeed.
- **Contract**: `render.docx` body is `u32-be script_length | script | spec`; the request carries only an opaque
  `request_id`, limits, `kind` and `ext` (a test pins the field set, I3). A script's own failure text travels in the
  response body (capped at 16 KiB), the outcome header carries only the status.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Cloud Run **Job** per render | Cold start per call plus a trigger API call and result channel; the skeleton (auth, contract, launcher, recycle) is needed by later slices as a request/response service anyway (RFC §4.1). |
| **Cloud Function** | Same zero-role goal, but a second packaging and runtime model for Node plus Python children; no gain over a Cloud Run service with the same image family. |
| In-process guard only (today's `NodeDocxRunner` + prelude) | Bounds a script's privileges inside a container that holds the main service's credentials. The service boundary removes the credentials instead of fencing them. |
| Reuse `NodeDocxRunner` as the service engine | It writes into `docx_generator/`, runs `node` as the caller's uid and applies no rlimits. A new `DocxRenderEngine` + child keeps its observable contract (error texts, prelude), pinned by the contract suite. |

## Why

The same argument as the drive parser's decision: the residual risk of running hostile bytes beside credentials is
accepted only until a boundary exists. S1 builds the boundary with the smallest consumer (one op, bytes out, no large
input) so auth, contract, launcher and recycle are proved before the parsers move (S3).

## Parameters taken here (S0 has not run)

RFC §11 initial values, each constant's comment says "revisit after S0-<x>": wall 120 s, `RLIMIT_AS` 1 GiB, `CPU` 90 s,
`FSIZE` 64 MiB, request and response cap 64 MiB, `meta` 8 KiB, error text cap 16 KiB. **`RLIMIT_NPROC` / `RLIMIT_NOFILE`
= 64 / 64 were chosen in this build** (RFC leaves "small fixed values, set at S0-f"). Service: 2 GiB, 2 CPU, concurrency 1,
max 3 instances, timeout 300 s; in-memory work volume at `/work`, **256Mi placeholder**.

## S0 items S1 still waits on

- **Flush barrier (G7 / S0-b):** that the response is fully flushed before the supervisor stops the instance is unproven.
- **`RLIMIT_AS` vs Node's `DATA` mapping (G6 / S0-f) — decided by a live failure: `RLIMIT_DATA`.** On 2026-11-06 every real
  model script ended `rc=-6` with an empty `err.txt`: the scripts read their spec from stdin (a file), which starts libuv's
  threadpool, and under `RLIMIT_AS` 1 GiB its four threads (8 MiB stack each) found no address space left; libuv's
  `init_threads()` then calls `abort()` with no message. A script that blocks `fs` before reading stdin exited 1 with
  its own text in the same window; the 258-byte checks of 2026-11-04 passed (their scripts are not on record). Node reserves address space it never commits (V8 code range, per-thread malloc arenas),
  so the `render.docx` launcher bounds `RLIMIT_DATA` (writable private memory, 1 GiB) instead, like the browser
  (`DOCX_MEMORY_MODE`, `docx_render_engine.py`). Not reproduced on the gen2 host itself (no Linux runtime at diagnosis);
  `test_docx_render_engine_limits.py` has the docker acceptance test against the image.
- **NPROC / NOFILE 64 / 64** may be low for Node; confirm on gen2 (S0-f).
- **`/tmp` and `/dev/shm` (S0-f) — measured, closed at start-up.** On gen2 the engine uid could write both: the platform
  mounts its own world-writable tmpfs over them, so the image's `chmod 0700 /tmp` does not survive (memory outside
  `RLIMIT_AS` and the work volume, shared with the server's own temp files). The supervisor now makes both root-only
  (0700, owned by root) and re-checks them before it starts the server (`close_shared_temp_dirs` in
  `src/composition/sandbox_setup.py`); a directory it cannot close refuses start. Off Cloud Run it touches neither (a
  developer's host `/tmp` is never closed); the image's own `chmod 0700 /tmp` still covers a local docker run. Both families: no engine child needs either (TMPDIR and HOME are the request's workdir, for node too); the
  server keeps writing there as root (its stderr temp files are unlinked and 0600).
  `/var/tmp` is closed the same way; an image without it is not refused (it is skipped, not created).
- **Post-response drain (S0-b):** the service deploys with `--no-cpu-throttling` so the recycle sequence (which runs after
  the response) is not stalled by request-based CPU throttling. Measure the drain time with these exact flags and size the
  client's recycling retry window to it; the client makes one retry (`MAX_RECYCLING_ATTEMPTS` = 2 attempts,
  `src/adapters/sandbox_client/sandbox_http_client.py`), so a call arriving during a longer drain ends as unavailable.
  **The light service runs with `--cpu-throttling` (request-based billing).** Under `abnormal` it recycles only after an
  abnormal request; a normal one ends with `slot.release()` in the handler task's done-callback, a few instructions, and
  the workdir is removed before the response. With CPU always allocated, each warm instance (after every normal request)
  and each deploy-rollout instance was billed for its 15 idle minutes, ~30 min per deploy across both services. A stalled
  drain does not weaken isolation: `slot.drain()` is set before the response, so the instance answers any later request
  with 503 `recycling`; the client retries once, then a parse ends as `ParserUnavailable` (systemic, the file is not
  charged and the next drive tick retries it). The render service keeps `--no-cpu-throttling`: under `always` every
  request drains, and it never idles warm (its only idle cost is the deploy-rollout instance). Trigger to revisit render:
  a measured drain under throttling short enough that back-to-back renders see no added `unavailable`.
- **Work volume size** (256Mi placeholder) against the real 64 MiB file ceilings.
- **Real Cloud Run status for an instance killed mid-request** (OOM or crash): a bare 503 would make a poison input look
  like a systemic outage and be retried; the client's 5xx rule depends on the recorded answer.
- Also unproven without a cloud: the image has never been built (apt `nodejs`/`npm`, the world-writable gate), the zero-role
  checks (S0-c), HTTP/2 end to end (S0-a).

## Slice S2: `render.pdf` and `render.png` (`render.pdf` live 2026-11-04; `render.png` not wired, O16)

Same service, same skeleton; two more ops on the `render` image (RFC §4.2, §4.6, §4.7, §7 S2; author deltas D1-D6 are recorded there).

- **One browser.** Puppeteer drives chrome-headless-shell for both ops; the render image has no Playwright. The shell revision is
  the one the locked Puppeteer expects (`npm ci`, then `puppeteer browsers install`), in a root-owned cache. Alternative rejected:
  a second runtime (Playwright) for PNG would add roughly 300 MB and a second set of flags for no isolation gain; PNG equivalence is
  checked by width and validity, not pixels.
- **`RLIMIT_DATA`, not `RLIMIT_AS`, for the browser child** (NPROC 512, NOFILE 1024): Chromium reserves tens of GiB of address space at
  start and starts tens of threads. The browser has its own launcher; the DOCX and parse children keep theirs. The instance's 2 GiB
  with one request per instance is the real memory wall. The numbers are initial; S0-f confirms them.
- **Chromium's own sandbox is off** (`--no-sandbox`) behind a code constant, `CHROMIUM_OWN_SANDBOX`
  (`src/adapters/sandbox_engine/html_render_engine.py`), not an env knob (no new deploy key). It stays off: the S0-f live check ran with it off and passed (2026-11-04) and the owner accepted that; the claim is the separate uid, the zero-role identity and the closed network.
- **No outbound fetch.** JavaScript off; request interception aborts everything except `data:`, `about:`, `blob:` (public hosts too);
  no host name resolves; a dead proxy; DevTools over a pipe. Each layer alone stops a plain page.
- **Fonts.** The Debian set the in-process Playwright image renders with (Latin, Cyrillic, CJK, Thai, emoji), so widgets and PDFs look alike.
- **No engine text in failures.** A non-ok answer carries a fixed detail code; the browser's stderr is never returned (it can echo
  attacker-chosen URLs) and no repair loop needs it. The clients map statuses to fixed texts and raise the ports' own errors.
- **Framing.** `render.pdf` body is the HTML; `render.png` body is `u32-be width | html` (width in the body, not in `meta`, so the
  `meta` field set stays pinned).
- **Not yet measured:** the `render` image size, the cold-start latency of a widget (a fresh instance plus a browser start; measured at
  acceptance, the owner decides if it is too slow), the Chromium-sandbox outcome, the work volume size against a large page.
- **Main-service choice:** PDF uses the same `SANDBOX_RENDER_URL` as DOCX; widget PNG is always in-process (O16: the measured cold start of the one-shot render sandbox is too slow for widgets). `render.png` stays built, not wired.

## Accepted residuals

- A grandchild that calls `setsid()` leaves the process group and survives the group kill; recycle (`always`) bounds it
  to the one instance.
- `killpg` after the leader is reaped has a pid-reuse window; negligible at concurrency 1 and one request per instance.
- The engine's stderr temp file lives in the server's temp area and counts against instance memory. It is read in full for
  hashing and bounded by `RLIMIT_FSIZE`; the 16 KiB cap applies to `err.txt` (the text handed back), not to the stderr file.
- **One Python for CI and the images.** The suite runs on 3.13 in CI and every image is `python:3.13-slim-trixie`, so a
  feature newer than the image's Python cannot pass CI and fail in production. (Until the bump the images ran 3.11.) The real-node tests skip in CI
  (no `npm install` there), so the Node path is exercised only locally and in the first real deploy.
- `GPG_KEY` (the public id of the Python release key, defined by the base image) is allowlisted in the startup
  self-check; an allowlist entry, not a looser pattern.
- Without any caller configuration and no `SANDBOX_URL`, off Cloud Run, the gate is open for local development; the server then binds
  `127.0.0.1`. On Cloud Run an open gate cannot happen (`K_SERVICE` is inherited by the server child).
- Orphaned grandchildren reparent to PID 1 (the supervisor); reaping is tested with a fake kernel only.
- `bad_request` from a child can be forged by the script (no leak); callers do not treat it as "not the script's fault".

## Rollback and hard stop

Roll the main service back to the previous Cloud Run revision (one that still carries the in-process runners) and revert the removal commit; there is no knob to flip. The render service can stay up unused.
To cut a misbehaving caller off at once, remove its `roles/run.invoker` binding. Do **not** empty
`SANDBOX_RENDER_CALLERS_DEV` for that: an empty caller list on Cloud Run refuses the new revision, so the old revision keeps
serving and nothing is stopped.
