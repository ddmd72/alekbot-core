<!-- human-doc
about:
  main.py
  indexer_main.py
  relay_main.py
  job_main.py
  sandbox_main.py
  src/composition/deploy_topology.py
-->

# Topology: what runs where, and why

The system runs on Google Cloud: Cloud Run for the code, Firestore and Cloud Storage for everything it keeps, Cloud
Tasks and Cloud Scheduler for work that is not a chat turn. The code is one repository and mostly one image, but it is
deployed as several units. Each unit exists because some kind of work would harm the rest if it ran in the same
process: it needs much more memory, it lasts far longer than a request, it holds a socket open, or it touches bytes
nobody here wrote. This page names the units and gives the reason for each. How to deploy them is the engineering
[deployment guide](./README.md); what happens inside them is told in the [runtime stories](../06_runtime/README.md).

## The units

**The main service** is the bot. It serves the chat platforms' webhooks, the web pages (sign-in, the Cabinet, the
landing page), the worker door through which all background work arrives, the voice control plane, and the server
that outside assistants connect to. It holds the agents and makes almost every model call. Everything it keeps lives
in Firestore and Cloud Storage, never on the instance. Two things it never does: it never parses a file and it never
indexes a drive. Both need a lot of memory and run on bytes from outside, and a main service that runs out of memory
takes the chat down with it. So parsing goes to a sandbox and indexing goes to the indexer.

**The drive indexer** runs the drive index ticks and nothing else. A tick downloads files, parses them through the
sandbox, calls model readers and computes embeddings; that needs its own memory and works best one tick per instance.
It can only be reached from inside Google's network, and it still checks the caller's identity itself. It is deployed
after the main service, so a failing drive step never blocks a fix of the bot
([decision](../04_solution_strategy/decisions/drive_indexer_lease_queue_service.md)).

**The voice relay** holds the live audio of calls. An open audio socket is one long request for as long as the call
lasts, which needs a request limit of its own and should not compete with chat turns for a process. The relay keeps no
state beyond the call: it asks the main service for each call's setup and hands back the transcript at the end. All
sockets of one call must reach the same process, so the relay runs as one instance; more calls at once would need more
relay shards, never a raised instance cap
([decision](../04_solution_strategy/decisions/voice_web_transport_cloudflare_sfu.md)).

**The deep-research job** is a Cloud Run Job, not a service. A research run lasts far longer than any request or
queued task may live, so it gets a container of its own that runs to the end. It is never retried, because a retry
would pay for the whole run again. It cannot talk to the owner: it hands its result, or its failure, back to the main
service as a queued task, and the main service delivers it
([decision](../04_solution_strategy/decisions/cloud_tasks_vs_jobs.md),
[deep research](../05_building_blocks/deep_research/README.md)).

**The untrusted-content sandboxes** are two services that handle bytes nobody here wrote. The render sandbox runs the
code a model wrote to build a document and turns model-written HTML into PDF. The light sandbox parses files the owner
uploaded or keeps on a drive, and decodes recordings. They are split because their engines, their callers and their
recycling differ: the light one also serves the indexer, and the render one is replaced after every request. Both hold
nothing worth stealing: no secret, no permissions, no route to the internet, no knowledge of which user a request
belongs to, and no data kept after the request. Only the services that call them may reach them. A hostile file can
at worst spoil its own result
([untrusted-content sandbox](../05_building_blocks/untrusted_content_sandbox/README.md),
[decision](../04_solution_strategy/decisions/sandbox_render_service.md)).

The first four units share one image and one build; they differ by entry point, identity, settings and limits. The
sandboxes have an image of their own, which carries the parsing and rendering tools. The main image leaves the parsing
libraries out, so no code path there can quietly parse a file in-process.

## One live environment

There is one live environment and no staging. The live data sits in one Firestore database, in collections that keep a
historical name prefix by decision ([decision](../04_solution_strategy/decisions/collection_prefix_retained.md)). The
owner uses the system every day, so whatever is deployed is what is relied on.

## Deploy is manual by choice

Every change reaches the trunk through a pull request and CI, but nothing deploys on its own. One command builds and
deploys every unit, at a moment the owner picks. Green tests do not prove that a model-driven system behaves well with
real providers and real prompts, and with no staging there is nothing between an automatic deploy and the system the
owner relies on ([decision](../04_solution_strategy/decisions/ci_present_cd_deliberately_absent.md)). The deploy reads
the working copy, not what was committed, so what is on disk is what ships.

Prompts do not ship with a deploy. They are stored data, uploaded by the owner on their own path, so a prompt can
change without a deploy and code that needs a new prompt waits for its upload
([prompts as stored data](../08_concepts/prompts_as_data.md)).

## Keep-alive pings instead of a minimum instance

The main service scales to zero when idle. That costs nothing, but the next request then pays a cold start and rebuilds
what the process keeps in memory. A scheduler job that pings the health route every few minutes keeps one instance
warm for almost nothing; asking Cloud Run for a minimum of one instance does the same for a real monthly bill. The owner
chose the ping. A warm instance does not cure CPU throttling, though: work started after a response still stalls, which
is why background work always goes through a queue. The voice relay has its own warm-up, run through the main service,
because a cold relay starts more slowly than a call's connection is willing to wait. The procedure is in
[the scheduler guide](./SCHEDULERS.md).

## Platform limits the design works around

- **A request has a time limit.** Work longer than a request goes to a queued task with its own deadline, or, when even
  that is too short, to a job.
- **CPU slows down once a response is sent.** Anything still running after the answer stalls, so work is queued as a
  task, and pending writes are flushed before the service answers.
- **A chat platform wants its answer within seconds.** The door acknowledges at once and the turn runs in a queued
  task; the task is named after the platform's message, so a platform retry never makes a second turn.
- **An instance has no disk of its own.** Its file system lives in memory and vanishes with it, so all state is in
  Firestore or Cloud Storage.
- **A stored document has a size limit.** Anything that can keep growing is split over several documents.
- **A queued task's name protects against duplicates only for a while.** Rhythm, such as once a day, comes from stored
  state, never from a task name.
- **A database index must be ready before the code that queries it.** A missing one fails at query time, not at deploy,
  so indexes go first.
- **Some guarantees assume one instance.** The main service, the indexer and the relay each run as a single instance,
  and per-process locks and liveness checks rely on that; growing past it is a redesign, not a setting (see
  [risks](../12_risks/README.md)).

## Where to start reading

- main.py, indexer_main.py, relay_main.py, job_main.py, sandbox_main.py: the entry point of each unit.
- src/composition/deploy_topology.py: where the main service's own address, queue names and regions are derived.
- cloudbuild-dev.yaml: every unit's deploy step, identity, limits and order.
- Dockerfile and Dockerfile.sandbox: the two images.
- docs/07_deployment/README.md: the deploy procedure per unit.
