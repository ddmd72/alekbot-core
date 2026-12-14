"""
Indexer service entrypoint — the SECOND Cloud Run **service** of the drive index
(docs/10_rfcs/USER_DRIVE_INDEXING_RFC.md §9 "Host: a separate indexer service", §12.5, §13; owner
decision D5). Same image as the main service, its own entry point and its own environment. It runs
the whole `drive_sync` tick, so the main service (2 GiB in `cloudbuild-dev.yaml`; the split was made when it had 1 GiB and ran at 74-90 % memory) never indexes.

Builds only what the tick needs: Firestore (`us-production`), the user repository (the tick's gate
reads the opt-in flag uncached), OAuth credentials + the drive adapter, the drive index repository,
the Gemini embedding adapter, the place table, a task queue bound to the drive queue and to this
service's own `/worker` (continuations and nudge re-queues come back here), and the content side of
Slice 2+4 (§24.2): the sandbox parse adapter (the light service), the document reader and image triage agents over Claude
and OpenAI, the Firestore prompt builder and the quota service that bills their calls to the user's
account (`src/composition/drive_model_setup.py`), and Search v2's profiler and passage-hint runners
(§25.4.4) on the same wiring; with the transcription switch on, the transcript stage and the transcript mirror's
step, whose files are localized (the localization service and the UI-language resolution; §27.9.1), with the
recordings decoded by the same light service over its media tunnel (UNTRUSTED_CONTENT_SANDBOX_RFC §7 S5), while the
mirror's ledger is wired whatever the switch (§27.9.2). No `ServiceContainer`: it would build every agent,
LLM adapter and chat surface for a process that uses none of them. No `load_settings()`: it would
chase every key this service does not have into Secret Manager on each cold start.

HTTP: Quart on hypercorn, the main service's stack. The relay's plain `websockets` server is
built for WebSockets, not POST routes; `aiohttp.web` would add a second HTTP framework idiom to the
codebase. Quart gives the same request semantics and test client as the main `/worker`.

Environment variables (set at deploy time in cloudbuild-dev.yaml):
  GOOGLE_CLOUD_PROJECT          GCP project id (Firestore, Cloud Tasks).
  APP_ENV                       "development" -> `development_` collections, queue `drive-sync-dev`.
  DRIVE_INDEXER_URL             This service's own URL: the drive queue's target. Empty on the first
                                pass of the two-pass first deploy: the service starts, /worker answers 503.
  GEMINI_API_KEY                Secret: card and chunk embeddings, and the drive agents' Gemini Flash fallback.
  ANTHROPIC_API_KEY             Secret: the drive reader and triage agents for a user whose configuration picks Claude.
  OPENAI_API_KEY                Secret: the same agents on OpenAI (the default, §24.2).
  BILLING_SLACK_WEBHOOK_URL     Secret, optional: the advisory daily budget alert of the quota service.
  DRIVE_UPGRADE_PASS            Optional emergency switch (§25.8): "off" stops every version upgrade pass. Deployed
                                from DRIVE_UPGRADE_PASS_DEV in .env (Makefile), so it survives a deploy (XC-7).
  DRIVE_TRANSCRIBE_ENABLED      Optional kill switch (§27.13) of audio/video transcription: "on" (1/on/true/yes) builds
                                the transcript stage; default off, then the object graph is the pre-transcription one.
                                Deployed from DRIVE_TRANSCRIBE_ENABLED_DEV in .env (Makefile), default off.
  DRIVE_TRANSCRIBE_USD_CAP      Optional: a positive number that LOWERS the $20 monthly transcription cap (never raises
                                it; empty = $20). Deployed from DRIVE_TRANSCRIBE_USD_CAP_DEV in .env, on this service and
                                on the main service (the Cabinet shows it).
  SANDBOX_PARSE_URL             The sandbox light service URL, from _SANDBOX_LIGHT_URL: document parsing and, over its
                                media tunnel, the recordings' decoding. Required: empty refuses the start, locally too.
  MICROSOFT_TODO_CLIENT_ID      Secret: the drive app registration (token refresh).
  MICROSOFT_TODO_CLIENT_SECRET  Secret: same.
  SERVICE_ACCOUNT_EMAIL         Secret: the /worker OIDC gate and the OIDC identity of the tasks this
                                service enqueues. Unset locally (gate open); unset on Cloud Run
                                (K_SERVICE set) the gate fails closed (RFC Δ21).
  DRIVE_INVOKER_SA_EMAIL        Secret, optional: the dedicated OIDC identity of the drive queue. When set it is the
                                accepted /worker identity and the identity of the tasks this service enqueues;
                                unset, SERVICE_ACCOUNT_EMAIL plays both roles (today's behaviour).
  OIDC_TRANSITION_SA_EMAILS     Optional comma list of extra accepted /worker identities (migration window).
  K_SERVICE                     Injected by Cloud Run; tells Cloud Run from local dev.
  PORT                          Injected by Cloud Run; 8080 locally.

Routing and the OIDC gate live in `src/web/indexer_worker_app.py` and are tested there;
`tests/unit/test_indexer_main.py` is a wiring smoke test of `build_app()` with Google clients replaced.
"""
import asyncio
import os
import signal
from typing import Any, Awaitable, Callable, Dict

from google.cloud import firestore
from hypercorn.asyncio import serve
from hypercorn.config import Config as HypercornConfig
from quart import Quart

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_credential_store import FirestoreCredentialStore
from src.adapters.firestore_system_config_store import FirestoreSystemConfigStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.adapters.gemini_embedding_adapter import GeminiEmbeddingAdapter
from src.adapters.google.google_drive_adapter import GoogleDriveAdapter
from src.adapters.microsoft import OneDriveAdapter
from src.adapters.slack.webhook_adapter import SlackWebhookAdapter
from src.composition.cipher_setup import build_cipher
from src.composition.connector_registry import GOOGLE_DRIVE, MICROSOFT_ONEDRIVE, ConnectorRegistry
from src.composition.deploy_topology import build_deploy_topology
from src.composition.drive_connection_setup import build_drive_connection_service
from src.composition.drive_provider_router import DriveProviderRouter
from src.composition.drive_indexing_setup import (
    build_drive_index_repository, build_drive_mirror_repository, build_drive_task_queue,
    build_place_lookup,
)
from src.composition.built_in_config import build_built_in_config
from src.composition.drive_model_setup import build_drive_mirror, build_drive_models, build_drive_transcription
from src.composition.drive_note_setup import (
    DRIVE_NOTES_ENABLED_ENV, build_drive_note_lifecycle, build_drive_note_repository, drive_notes_switch_on,
)
from src.composition.memory_telemetry_setup import build_memory_telemetry
from src.composition.prompt_assembly_setup import build_prompt_assembly_service
from src.composition.public_rate_limit_setup import build_all_clients_route_limiter, build_public_route_limiter
from src.composition.sandbox_media_setup import build_sandbox_media
from src.composition.sandbox_parse_setup import build_sandbox_parser
from src.config.environment import EnvironmentConfig
from src.domain.drive_transcript_plan import effective_monthly_cap
from src.services.configuration_service import ConfigurationService
from src.services.drive_indexing_service import DriveIndexingService
from src.utils.logger import logger, quiet_third_party_loggers

quiet_third_party_loggers()
from src.web.worker_oidc_verifier import parse_sa_emails, transition_only_emails  # noqa: E402  # quiet_third_party_loggers() must run first
from src.services.inactive_user_check import InactiveUserCheck  # noqa: E402  # quiet_third_party_loggers() must run first
from src.web.indexer_worker_app import create_indexer_worker_blueprint, indexer_audiences, worker_oidc_gate  # noqa: E402  # quiet_third_party_loggers() must run first
from src.web.public_rate_limit import install_public_rate_limit  # noqa: E402  # quiet_third_party_loggers() must run first

# Cloud Run allows ~10 s between SIGTERM and SIGKILL (a revision rollout on every deploy).
# `serve_until_shutdown` waits this long for an in-flight tick, then cancels it and waits for its
# `finally` to release the lease, so the next tick is not refused as `busy` for the lease's 31 minutes.
_GRACEFUL_TIMEOUT_S = 8


def build_app() -> Quart:
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    sa_email = (os.environ.get("SERVICE_ACCOUNT_EMAIL") or "").strip() or None
    drive_invoker = (os.environ.get("DRIVE_INVOKER_SA_EMAIL") or "").strip() or None
    # Accepted: the drive invoker (falls back to the single legacy identity) plus the optional transition list.
    accepted = parse_sa_emails(drive_invoker or sa_email, os.environ.get("OIDC_TRANSITION_SA_EMAILS"))
    gate = worker_oidc_gate(accepted, indexer_audiences(os.environ.get("DRIVE_INDEXER_URL")),
                            on_cloud_run=bool(os.environ.get("K_SERVICE")),
                            transition_emails=transition_only_emails(
                                os.environ.get("OIDC_TRANSITION_SA_EMAILS"), drive_invoker or sa_email))
    # The credential store's cipher (SECRETS_AT_REST_RFC §2.6, I6): the indexer has no load_settings(), so the key
    # name comes from its environment; an empty one refuses the start, before any client is built.
    cipher = build_cipher(os.environ.get("KMS_CRYPTO_KEY"))
    # Every document is parsed and every recording decoded by the sandbox's light service (one required URL, no in-process
    # path, no knob: rollback is a revision rollback): no URL refuses the start, before any client is built.
    light_url = os.environ.get("SANDBOX_PARSE_URL") or ""
    parser = build_sandbox_parser(light_url)
    media = build_sandbox_media(light_url)
    env_config = EnvironmentConfig()
    db = firestore.AsyncClient(project=project, database=env_config.firestore_database_id)

    app = Quart(__name__)
    # The per-client limit of pre-authentication routes (decisions/public_route_rate_limit.md): none here today, so a
    # route added later is limited by its class the day it is served.
    install_public_rate_limit(app, build_public_route_limiter(), build_all_clients_route_limiter(),
                              on_cloud_run=bool(os.environ.get("K_SERVICE")))
    queue_config = {"GOOGLE_CLOUD_PROJECT": project, "SERVICE_ACCOUNT_EMAIL": sa_email, "DRIVE_INVOKER_SA_EMAIL": drive_invoker}
    queue = build_drive_task_queue(queue_config, build_deploy_topology(queue_config, env_config))
    if queue is None:
        # First pass of the two-pass first deploy (Makefile, _INDEXER_URL): start anyway so the deploy
        # step succeeds; /worker answers 503 and nothing is enqueued to it until the second pass.
        logger.warning("[Indexer] DRIVE_INDEXER_URL is not set: /worker disabled until the next deploy")
        app.register_blueprint(create_indexer_worker_blueprint(None, gate))
        return app
    oauth_credentials = FirestoreCredentialStore(db, env_config, cipher=cipher)
    account_repo = FirestoreAccountRepository(db_client=db, collection_name=env_config.account_collection_name)
    embeddings = GeminiEmbeddingAdapter(api_key=os.environ["GEMINI_API_KEY"])
    users = FirestoreUserRepository(db, env_config, account_repo)
    # The reader and triage prompts live in Firestore (§24.2); a failure here fails the start, never a fallback prompt.
    assembly_service, profile_repo = build_prompt_assembly_service(db, env_config)
    billing_webhook = (os.environ.get("BILLING_SLACK_WEBHOOK_URL") or "").strip()
    # The drive agents' model settings resolve USER → ACCOUNT → SYSTEM → built-in per call; this process never sees the
    # main service's admin writes, so its SYSTEM level is re-read after the bounded maximum age (RFC §4.3).
    configuration = ConfigurationService(
        user_repo=users, account_repo=account_repo, built_in=build_built_in_config(),
        system_store=FirestoreSystemConfigStore(db, env_config.system_config_collection))
    models = build_drive_models(
        parser=parser,
        users=users,
        account_repo=account_repo,
        assembly_service=assembly_service,
        keys={key: os.environ.get(key) for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY")},
        effective_config=configuration.effective_for,
        alert_sink=SlackWebhookAdapter(billing_webhook) if billing_webhook else None,
        system_config=configuration.effective_for_system,
    )
    onedrive = OneDriveAdapter(
        oauth_credentials=oauth_credentials,
        client_id=os.environ["MICROSOFT_TODO_CLIENT_ID"],
        client_secret=os.environ["MICROSOFT_TODO_CLIENT_SECRET"],
        connector=ConnectorRegistry().get(MICROSOFT_ONEDRIVE),
    )
    # Every drive call goes through the router by the handle's kind (MULTI_DRIVE_RFC §6); each tick loads its
    # connection through the connection service (§8), and reads its grant's provider account for the initial build.
    # The Google kind is built only when its OAuth client is mounted (GOOGLE_DRIVE_RFC GE-31): `.get`, never `[...]`,
    # so an indexer without the pair starts with OneDrive only.
    drive_adapters: Dict[str, Any] = {MICROSOFT_ONEDRIVE: onedrive}
    google_id = (os.environ.get("GOOGLE_OAUTH_CLIENT_ID") or "").strip()
    google_secret = (os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET") or "").strip()
    if google_id and google_secret:
        drive_adapters[GOOGLE_DRIVE] = GoogleDriveAdapter(
            oauth_credentials=oauth_credentials,
            client_id=google_id,
            client_secret=google_secret,
            connector=ConnectorRegistry().get(GOOGLE_DRIVE),
        )
    drive = DriveProviderRouter(ConnectorRegistry(drive_adapters=drive_adapters).drive_adapters())
    connections = build_drive_connection_service(db, env_config, credentials=oauth_credentials)
    index_repo = build_drive_index_repository(db, env_config)
    # The transcript mirror's roots and ledger (§27.9.2-§27.9.4): ALWAYS built, whatever the kill switch — the bot's
    # folder stays opaque to classification, deletions leave their marks and the purge keeps the pinned transcripts
    # even while transcription is off (§27.9.12). The mirror step itself is built only with the switch on (below).
    mirror_repo = build_drive_mirror_repository(db, env_config)
    # Transcription (§27.13): the kill switch and the optional cap knob are read ONCE, here. The cap only lowers
    # $20 (T-R3) and the same value goes to the stage and to the tick's cap math. Switch off: no stage is built.
    transcribe_on = transcribe_enabled(os.environ.get("DRIVE_TRANSCRIBE_ENABLED"))
    transcribe_cap = effective_monthly_cap(os.environ.get("DRIVE_TRANSCRIBE_USD_CAP"))
    transcripts = build_drive_transcription(
        enabled=transcribe_on, repo=index_repo, drive=drive, models=models,
        keys={"GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY")}, media=media,
        monthly_cap_usd=transcribe_cap, mirror=mirror_repo,
    )
    # The mirror step (§27.9.5) with its localization (the read-me and the file headers in the user's UI language),
    # only while transcription runs; switch off: none of it, and the object graph keeps only the ledger.
    mirror = build_drive_mirror(
        enabled=transcribe_on and transcripts is not None, repo=index_repo, mirror_repo=mirror_repo, drive=drive,
        users=users, account_repo=account_repo,
    )
    # The owner's notes (DRIVE_FILE_NOTES_RFC §5.1, §7): the tick merges them into the records, makes the archive checks
    # and runs the daily audit. DRIVE_NOTES_ENABLED (part A's optional kill switch, os.getenv, default on) off gives the
    # tick no store and no lifecycle: it does no notes work and saves a zero notes merge version, so turning it on again
    # re-reads every note (§3.6, §5.5). One store instance for the tick's `notes=` and the lifecycle.
    notes_on = drive_notes_switch_on(os.environ.get(DRIVE_NOTES_ENABLED_ENV))
    note_repo = build_drive_note_repository(db, env_config) if notes_on else None
    note_lifecycle = build_drive_note_lifecycle(enabled=notes_on, notes=note_repo, index=index_repo, drive=drive)
    indexing = DriveIndexingService(
        drive=drive,
        repo=index_repo,
        embeddings=embeddings,
        queue=queue,
        users=users,
        place_of=build_place_lookup(),
        embedding_space=GeminiEmbeddingAdapter.EMBEDDING_SPACE,
        extractors=models.extractors,
        triage=models.triage,
        # Search v2 (§25.4.4): the profiler and the passage-hint runners, over the same context builder, prompt
        # builder and quota service as the reader and triage
        profiler=models.profiler,
        passages=models.passages,
        upgrade_pass=upgrade_pass_enabled(os.environ.get("DRIVE_UPGRADE_PASS")),
        transcripts=transcripts,
        transcribe_enabled=transcribe_on and transcripts is not None,
        transcribe_cap_usd=transcribe_cap,
        mirror_repo=mirror_repo,
        mirror=mirror.mirror,
        localization=mirror.localization,
        language=mirror.language,
        notes=note_repo,
        note_lifecycle=note_lifecycle,
        connections=connections,
        quota=models.quota,
    )

    # The account lock (CABINET_DEVICE_SESSIONS_RFC §7.8): a tick for a locked user is skipped, the user read fresh.
    app.register_blueprint(create_indexer_worker_blueprint(indexing, gate, inactive_users=InactiveUserCheck(users)))
    logger.info(f"[Indexer] ready (OIDC gate {'on' if sa_email else 'off'})")
    return app


def upgrade_pass_enabled(value: Any) -> bool:
    """DRIVE_UPGRADE_PASS (§25.8): an optional emergency switch, on unless set to 0/off/false/no."""
    return (str(value or "on")).strip().lower() not in ("0", "off", "false", "no")


def transcribe_enabled(value: Any) -> bool:
    """DRIVE_TRANSCRIBE_ENABLED (§27.13): the transcription kill switch, OFF unless set to 1/on/true/yes."""
    return (str(value or "off")).strip().lower() in ("1", "on", "true", "yes")


async def serve_until_shutdown(app: Any, config: Any, shutdown: asyncio.Event, *,
                               serve_fn: Callable[..., Awaitable[None]] = serve) -> None:
    """Serve until `shutdown` is set, then wait at most `config.graceful_timeout` for in-flight requests,
    cancel what is left and wait for it to unwind. Hypercorn's own graceful timeout does not cancel an
    in-flight request on Python >= 3.12.1, and its request tasks are not children of `serve`, so
    cancelling `serve` alone would leave the tick running into SIGKILL with its lease held."""
    serve_task = asyncio.create_task(serve_fn(app, config, shutdown_trigger=shutdown.wait))
    signalled = asyncio.create_task(shutdown.wait())
    await asyncio.wait({serve_task, signalled}, return_when=asyncio.FIRST_COMPLETED)
    if serve_task.done():
        signalled.cancel()
        serve_task.result()   # a server that stopped on its own (bind failure) raises here
        return
    await asyncio.wait({serve_task}, timeout=config.graceful_timeout)
    current = asyncio.current_task()
    leftover = [t for t in asyncio.all_tasks() if t is not current and not t.done()]
    if leftover:
        logger.warning(f"[Indexer] graceful timeout ({config.graceful_timeout} s) passed; cancelling "
                       f"{len(leftover)} task(s)")
    for task in leftover:
        task.cancel()
    await asyncio.gather(*leftover, return_exceptions=True)


async def main() -> None:
    memory_telemetry = build_memory_telemetry("alek-indexer")
    if memory_telemetry:
        await memory_telemetry.start()
    app = build_app()
    config = HypercornConfig()
    config.bind = [f"0.0.0.0:{int(os.environ.get('PORT', '8080'))}"]
    config.accesslog = None
    config.errorlog = "-"
    config.graceful_timeout = _GRACEFUL_TIMEOUT_S

    shutdown = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown.set)
    await serve_until_shutdown(app, config, shutdown)
    if memory_telemetry:
        await memory_telemetry.stop()
    logger.info("[Indexer] shut down")


if __name__ == "__main__":
    asyncio.run(main())
