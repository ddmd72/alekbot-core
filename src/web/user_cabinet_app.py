from quart import Blueprint, Response, request, jsonify, g, send_file, redirect, abort, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge
from functools import wraps
from typing import Any, Dict, Optional
from datetime import datetime, timezone
from urllib.parse import urlencode
import base64
import binascii
import json
import asyncio
import os
import re

from ..services.invite_code_service import (InvalidInviteEmailError, InviteCodeService, InviteEmailNotWhitelistedError,
                                            InviteExistsError, InviteForAnotherEmailError)
from ..services.credential_revocation_service import CredentialRevocationService
from ..services.email_indexing_service import REINDEX_DISABLED, EmailIndexingService
from ..services.drive_connection_service import DriveConnectionService
from ..services.drive_disconnect_service import DriveDisconnectService
from ..services.drive_note_service import DriveNoteService
from ..services.drive_search_service import DriveSearchService
from ..services.user_drive_service import UserDriveService
from ..services.cabinet_fact_service import CabinetFactService
from ..services.fact_answer_service import FactAnswerService
from ..services.external_task_service import ExternalTaskService
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.user_guide import guide_to_dict
from ..domain.voice_language_pair import LANGUAGE_NAMES
from ..locales.user_guide import guide_for
from ..services.config_admin_service import ConfigAdminService
from ..services.memory_inbox_service import MemoryInboxService
from ..services.inbox_key_service import InboxKeyService
from ..services.owner_inbox_cabinet import OwnerInboxCabinet
from ..services.inbox_schedule_settings_service import InboxScheduleSettingsService
from ..services.mcp_authorization_service import MCPAuthorizationService
from ..services.facts_pin_service import FactsPinService
from ..services.channel_link_service import ChannelLinkService
from ..services.user_data_export_service import UserDataExportService
from ..services.user_data_import_service import UserDataImportService
from ..domain.user_data_export import PASSPHRASE_MIN_LENGTH
from ..domain.user_data_import import IMPORT_BATCH_CAP_BYTES, MEMORY_PARTS, ImportRefusal, ImportRefused, parse_batch
from ..utils.age_stream import CHUNK_SIZE, SEALED_CHUNK_SIZE, AgeDecryptError, age_decrypt_chunks, age_encrypt, age_open
from ..utils.zip_stream import zip_stream
from ..services.localization_service import LocalizationService
from ..services.language_preference_service import LanguagePreferenceService
from ..services.integration_reconnect_service import IntegrationReconnectService
from ..services.data_purge_window_service import DataPurgeWindowService
from ..domain.channel_link import LinkRefusal
from ..domain.email import GMAIL_INDEX_PROVIDER
from ..domain.data_purge_window import PurgeCause, PurgeWindow, aware, hours_left
from ..domain.integration import Integration
from ..domain.drive_index_params import TICK_DEADLINE_S
from ..domain.drive_indexing_status import DriveIndexingStatus
from ..domain.drive_connection import ROOT_FOLDER, DriveConnection
from ..domain.drive_connector_access import ConnectorAccess
from ..domain.drive_feed_scope import FeedScope
from ..domain.drive_setting_refused import DriveSettingRefused
from ..domain.drive_connection_state import ConnectionState
from ..domain.drive_task_keys import DRIVE_SYNC_TASK, scope_payload, toggle_task_key
from ..domain.drive_ancestry import Ancestry
from ..domain.drive_scope_preview import PreviewBucket
from ..domain.user_drive import DriveItemNotFoundError, DriveNotConnectedError
from ..domain.exceptions import FactResolutionError, FactWriteConflict
from ..domain import fact_domains
from ..domain.fact_review_answers import deciding_answer
from ..domain.fact_review_reasons import last_actor
from ..domain.fact_review_overview import (
    SET_ASIDE_LIMIT, SET_ASIDE_WINDOW, holds_other_users_question, listable_state, set_aside_since,
)
from ..ports.user_repository import UserRepository
from ..ports.repository import FactRepository
from ..ports.fact_review_store import FactReviewStore
from ..ports.embedding_service import EmbeddingService
from ..composition.connector_registry import GMAIL, GOOGLE_TASKS, ConnectorRegistry
from ..domain.oauth_credential import OAuthCredential
from ..ports.oauth_credentials_port import OAuthCredentialsPort
from ..ports.indexed_email_repository import IndexedEmailRepository
from ..ports.email_indexing_job_repository import EmailIndexingJobRepository
from ..ports.task_queue import TaskQueue
from ..ports.language_service_port import LanguageServicePort
from ..ports.agent_note_port import AgentNotePort
from ..ports.recurrence_port import RecurrencePort
from ..ports.quota_service import QuotaService
from ..utils.billed_scope import billed_scope
from ..utils.logger import exc_brief, logger
from .cabinet_auth import CabinetSessionVerifier, make_auth_required
from .cabinet_external_workers import register_external_worker_routes
from .cabinet_admin import register_admin_routes
from .cabinet_consents import register_consent_routes
from .cabinet_inbox_connections import register_inbox_connections_routes
from .cabinet_memory_inbox import register_memory_inbox_routes
from .cabinet_owner_inbox import register_owner_inbox_routes
from .cabinet_voice_note_settings import register_voice_note_settings_routes
from .cabinet_owner import make_owner_only, owner_user_id
from .facts_pin_app import make_facts_unlock_required

# Documentation owner (loaded from environment variable - Secret Manager)
DOCS_OWNER_USER_ID = owner_user_id()

# E.164: '+' + country code (1-9, never 0) + up to 14 more digits (max 15 digits
# total, ITU-T E.164). `startswith("+")` alone is too weak for a security-relevant
# gate ahead of add_platform_id — mirrors the shape of the pre-commit hook's own
# phone-number regex (scripts/git-hooks/pre-commit: `\+[1-9][0-9]{7,14}`).
_E164_PATTERN = re.compile(r"^\+[1-9]\d{6,14}$")

# How many questions one request of answers may name.
# Platforms POST /api/user/link-platform binds directly (the others have their own validating routes).
_LINK_PLATFORM_ALLOWED = frozenset({"slack"})

MAX_BULK_ANSWERS = 50
MALFORMED_ANSWER = "each answer needs a question_id and one of that question's options"

# The Cabinet page's own files (CABINET_REDESIGN_RFC §6), served by /cabinet/assets/<name>: name -> mimetype. The main
# app has no static folder, so only a name listed here is served; anything else is a 404.
CABINET_ASSETS: Dict[str, str] = {
    "cabinet.css": "text/css",
    "cabinet-strings.js": "application/javascript",
    "cabinet-shell.js": "application/javascript",
    "cabinet-sections.js": "application/javascript",
    "cabinet-settings.js": "application/javascript",
    "cabinet-home.js": "application/javascript",
    "cabinet-memory.js": "application/javascript",
    "cabinet-inbox.js": "application/javascript",
    "cabinet-inbox-connections.js": "application/javascript",
    "cabinet-reminders.js": "application/javascript",
    "cabinet-consents.js": "application/javascript",
    "cabinet-zip.js": "application/javascript",
    "cabinet-age.js": "application/javascript",
    "cabinet-admin.js": "application/javascript",
}

# The invite's confirm page (`/join`): its URL carries the code, so it sends no referrer and is never cached; it is
# never framed (the Join button), and it runs only its own inline script and the shared session script.
_JOIN_PAGE_HEADERS: Dict[str, str] = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


async def _json_object_body() -> tuple[Optional[Dict[str, Any]], Optional[tuple]]:
    """The request body as a JSON object, for the Cabinet write routes that call it.

    Returns ``(body, None)``, or ``(None, (response, 400))`` when the body is not valid JSON or not a JSON object: a
    malformed request body is a client error, so it never reaches a route's own ``except Exception`` (which answers 500).
    """
    body = await request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        return None, (jsonify({"error": "request body must be a JSON object"}), 400)
    return body, None


def _domain_fields(fact: Any) -> Dict[str, Optional[str]]:
    """The domain field of a fact in a Cabinet list: the badge shows the registry label of `primary_domain`, none while
    the fact has no profile yet (fact profile RFC §6 row 9)."""
    return {"primary_domain": fact.primary_domain or None}


# Each scrypt run holds about 256 MiB of a 2 GiB instance: at most two run at once (open route, encrypted export).
_SCRYPT_SLOTS = asyncio.Semaphore(2)
_DECRYPT_OPEN_CAP_BYTES = 16 * 1024
_FIRST_INDEX = re.compile(r"^[0-9]{1,27}$")


async def _guarded_first_chunk(encrypted):
    """Re-yields `age_encrypt`'s stream; the scrypt slot is held only until its first chunk exists (the key derivation
    runs before the first yield), not for the download."""
    first = None
    async with _SCRYPT_SLOTS:
        async for chunk in encrypted:
            first = chunk
            break
    if first is None:
        return
    yield first
    async for chunk in encrypted:
        yield chunk


def create_user_cabinet_blueprint(
    invite_service: InviteCodeService,
    cabinet_sessions: CabinetSessionVerifier,
    user_repo: UserRepository,
    fact_repo: FactRepository,
    embedding_service: EmbeddingService,
    oauth_credentials_port: Optional[OAuthCredentialsPort] = None,
    credential_revocation: Optional[CredentialRevocationService] = None,
    indexed_email_repo: Optional[IndexedEmailRepository] = None,
    email_indexing_service: Optional[EmailIndexingService] = None,
    email_job_repo: Optional[EmailIndexingJobRepository] = None,
    task_queue: Optional[TaskQueue] = None,
    task_setup=None,
    tasks_provider=None,
    language_service: Optional[LanguageServicePort] = None,
    language_preferences: Optional[LanguagePreferenceService] = None,
    agent_note_port: Optional[AgentNotePort] = None,
    recurrence_port: Optional[RecurrencePort] = None,
    twilio_verify_client: Optional[Any] = None,
    user_drive_service: Optional[UserDriveService] = None,
    drive_search_service: Optional[DriveSearchService] = None,
    drive_task_queue: Optional[TaskQueue] = None,
    drive_transcribe_switch_on: bool = False,
    cabinet_facts: Optional[CabinetFactService] = None,
    fact_review_store: Optional[FactReviewStore] = None,
    fact_answer_service: Optional[FactAnswerService] = None,
    localization: Optional[LocalizationService] = None,
    reconnect: Optional[IntegrationReconnectService] = None,
    purge_windows: Optional[DataPurgeWindowService] = None,
    connectors: Optional[ConnectorRegistry] = None,
    drive_connections: Optional[DriveConnectionService] = None,
    drive_notes: Optional[DriveNoteService] = None,
    quota_service: Optional[QuotaService] = None,
    drive_disconnect: Optional[DriveDisconnectService] = None,
    facts_pin: Optional[FactsPinService] = None,
    external_tasks: Optional[ExternalTaskService] = None,
    mcp_authorization: Optional[MCPAuthorizationService] = None,
    memory_inbox: Optional[MemoryInboxService] = None,
    owner_inbox: Optional[OwnerInboxCabinet] = None,
    inbox_keys: Optional[InboxKeyService] = None,
    voice_note_settings: Optional[InboxScheduleSettingsService] = None,
    config_admin: Optional[ConfigAdminService] = None,
    provider_catalogue: Optional[ProviderCatalogue] = None,
    channel_links: Optional[ChannelLinkService] = None,
    user_data_export: Optional[UserDataExportService] = None,
    user_data_import: Optional[UserDataImportService] = None,
) -> Blueprint:
    """
    Create and configure the User Cabinet Blueprint.

    `credential_revocation` removes a stored grant under the revoke rule (MULTI_DRIVE_RFC §4.3): the Gmail, Google
    Tasks and drive disconnects go through it (501 without it). `connectors` is the connector registry: the cards' kinds
    and `GET /api/connectors`. `drive_connections` owns the drive connections (§4.4) and `user_drive_service` reads the
    folders the pickers show and the chains `set_scope` / `set_write_folder` need; `drive_notes` gives each drive's note;
    `drive_disconnect` runs a disconnect (the Cabinet is its only caller, REQ-ARCH-34). `language_service` reads the
    language settings and `language_preferences` writes them. `facts_pin` is the opt-in facts PIN: the eight facts routes
    carry `facts_unlock_required` (a user with a PIN and a session not unlocked gets 403 `facts_locked`).
    `external_tasks` serves the External workers routes (`cabinet_external_workers.py`); without it they answer as a user
    without the flag. `mcp_authorization` lists and revokes the workers' OAuth grants there; without it they have none.
    `memory_inbox` serves the memory-inbox routes (`cabinet_memory_inbox.py`, MCP_MEMORY_SUBMISSIONS_RFC §8.2).
    `owner_inbox` serves the Inbox tab's routes (`cabinet_owner_inbox.py`, VOICE_NOTES_RFC §9.8), behind the facts PIN; 501
    without it. `inbox_keys` serves the inbox keys of the Connections block (`cabinet_inbox_connections.py`: mint, list,
    revoke); without it there are none and a mint answers 501.
    `voice_note_settings` serves the "Voice notes" row of Settings → Voice (`cabinet_voice_note_settings.py`, the voice-note
    type's schedule at the user's own level, VOICE_NOTES_RFC §9.10); 501 without it.
    `config_admin` serves the owner's administration area (`cabinet_admin.py`, owner gate `cabinet_owner.py`; 501
    without it); `provider_catalogue` is the read-only data its system view adds.
    `channel_links` guards the routes that link a new chat account or phone number (Slack, Telegram, the phone code
    check): a fresh proof on this session, plus open facts for a user with a facts PIN, and a chat notice on success;
    without it the routes add no proof or PIN check. `user_data_export` serves `GET /api/user/export` (the GDPR export,
    closed by the facts PIN like the facts routes; 501 without it); `user_data_import` serves
    `POST /api/user/import/batch` (the index restore from such an archive, read in the browser and sent in batches;
    same gates; 501 without it). `purge_windows` deletes a mailbox's derived data whole (`DELETE /api/gmail/data`); without it only the mail documents go.
    """
    bp = Blueprint("cabinet", __name__)

    def _deletion_json(window: Optional[PurgeWindow]) -> Optional[dict]:
        """The pending-deletion chip of a mailbox or a drive (`decisions/disconnect_purge_24h.md`); None: no window."""
        if window is None:
            return None
        return {"at": aware(window.deletes_at).isoformat(),
                "hours_left": hours_left(window, datetime.now(timezone.utc)), "cause": window.cause.value}

    async def _gmail_deletion(user_id: str) -> Optional[dict]:
        if indexed_email_repo is None:
            return None
        try:
            state = await indexed_email_repo.get_indexing_state(user_id, GMAIL_INDEX_PROVIDER)
        except Exception as exc:
            logger.warning(f"Gmail status: reading the deletion window failed: {exc_brief(exc)}")
            return None
        window = getattr(state, "purge", None)
        return _deletion_json(window if isinstance(window, PurgeWindow) else None)

    async def _reconnect_needed(user_id: str, integration: Integration) -> bool:
        """R1 (SECRETS_AT_REST_RFC §6.2): a "not connected" integration with a past connection shows Reconnect.
        Best effort: the status card must not depend on this read."""
        if reconnect is None:
            return False
        try:
            return (await reconnect.status(user_id, (integration,)))[integration.value] is True
        except Exception as exc:
            logger.warning(f"{integration.value} status: reading the reconnect state failed: {exc_brief(exc)}")
            return False

    async def _credential(user_id: str, kind_name: str) -> Optional[OAuthCredential]:
        """The user's credential of the registry kind `kind_name` (the oldest when several), or None. Callers check
        that the port and the registry are wired."""
        if oauth_credentials_port is None or connectors is None:
            raise RuntimeError("credential store or connector registry not wired")
        keys = await oauth_credentials_port.list_keys(user_id, connectors.get(kind_name).kind)
        return await oauth_credentials_port.get(user_id, keys[0].credential_id) if keys else None

    async def _remove_all(user_id: str, kind_name: str) -> None:
        """Remove every record of the user of that kind through the revocation service: each is deleted, and Google is
        revoked only when no stored credential of that account remains (the revoke rule, §4.3)."""
        if oauth_credentials_port is None or connectors is None or credential_revocation is None:
            raise RuntimeError("credential store, connector registry or revocation service not wired")
        for key in await oauth_credentials_port.list_keys(user_id, connectors.get(kind_name).kind):   # no decrypt
            await credential_revocation.remove(user_id, key.credential_id)

    # Calculate absolute paths
    current_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(os.path.dirname(current_dir))
    SITE_DIR = os.path.join(project_root, 'site')

    # Authentication Middleware
    auth_required = make_auth_required(cabinet_sessions)

    async def _link_refused() -> Optional[tuple]:
        """The answer when this session may not link a new chat account or phone number now, None when it may
        (CABINET_DEVICE_SESSIONS_RFC §7.3, §7.7). No fresh proof: 400 `passkey_required`, the passkey routes' answer
        (never 401: `authFetch` would refresh and re-send); a facts PIN and closed facts: 403 `facts_locked`, the facts
        guard's answer. A session store error propagates to the route's own handler."""
        if channel_links is None:
            return None
        refusal = await channel_links.refusal(g.user_id, g.account_id, g.session_id)
        if refusal is LinkRefusal.PROOF_REQUIRED:
            return jsonify({"error": refusal.value}), 400
        if refusal is LinkRefusal.FACTS_LOCKED:
            return jsonify({"error": refusal.value}), 403
        return None

    facts_unlock_required = make_facts_unlock_required(facts_pin)

    # Owner-only gate (the internal docs, the administration area): one shared decorator, `cabinet_owner.py`. The id is
    # read per request from this module's constant, so a deployment (and a test) sets it in one place.
    owner_only = make_owner_only(cabinet_sessions, lambda: DOCS_OWNER_USER_ID)

    @bp.route("/health", methods=["GET"])
    async def health():
        return jsonify({"status": "ok"}), 200

    # ========================================================================
    # UI Routes
    # ========================================================================
    @bp.route("/cabinet")
    async def serve_cabinet():
        """Serve the cabinet HTML page."""
        # Use absolute path relative to this file
        current_dir = os.path.dirname(os.path.abspath(__file__))
        static_file = os.path.join(current_dir, "static", "cabinet.html")
        response = await send_file(static_file)
        # Revalidate on every load: send_file's 12 h max-age served a stale page after deploys.
        response.headers["Cache-Control"] = "no-cache"
        return response

    @bp.route("/cabinet/assets/<name>")
    async def serve_cabinet_asset(name: str):
        """Serve one file of the Cabinet page from the CABINET_ASSETS allowlist; any other name is a 404."""
        mimetype = CABINET_ASSETS.get(name)
        if mimetype is None:
            abort(404)
        static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        response = await send_file(os.path.join(static_dir, name), mimetype=mimetype)
        # Revalidated on every load, like the page: a deploy must not pair a new shell with a stale asset.
        response.headers["Cache-Control"] = "no-cache"
        return response

    @bp.route("/cabinet/help/workers")
    async def serve_workers_help():
        """The External workers explainer: static, public like the Cabinet shell, and it holds nothing of the user's.
        The page picks its language from `?lang=` (the Cabinet's link passes its own), else the phone's, else English."""
        static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        response = await send_file(os.path.join(static_dir, "workers_help.html"))
        response.headers["Cache-Control"] = "no-cache"
        return response

    @bp.route("/cabinet/help/guide")
    async def serve_user_guide():
        """The user guide page ("How to work with the bot"): static, public like the workers explainer; it reads no
        session and calls no authenticated API. The page picks its language from `?lang=` and fetches the content."""
        static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        response = await send_file(os.path.join(static_dir, "user_guide.html"))
        response.headers["Cache-Control"] = "no-cache"
        return response

    @bp.route("/cabinet/help/guide/content")
    async def serve_user_guide_content():
        """The guide of `?lang=` as JSON (English for an unknown code; the dict carries the language served). Public:
        the text is the same for everyone and holds nothing of the user's."""
        response = jsonify(guide_to_dict(guide_for(request.args.get("lang", ""))))
        response.headers["Cache-Control"] = "no-cache"
        return response

    @bp.route("/join")
    async def join_team_page():
        """The team invite's deep link (`?code=`). It never redeems the code itself: a signed-in user gets the confirm
        page (`static/join.html`, which reads the code from its own URL and redeems it with `POST /api/user/join-team`
        when the user presses Join); a visitor without a live session goes to the sign-in with the code, and the
        sign-in brings them back here."""
        code = request.args.get("code")
        if not code:
            return "Invalid link: missing code", 400

        if await cabinet_sessions.identify() is None:
            return redirect(f"/auth/login?next=/cabinet&{urlencode({'code': code})}")

        static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        response = await send_file(os.path.join(static_dir, "join.html"), mimetype="text/html")
        response.headers.update(_JOIN_PAGE_HEADERS)
        return response

    # ========================================================================
    # Internal Documentation Routes (Owner-only, Hidden URL)
    # ========================================================================
    @bp.route("/cabinet/docs")
    @bp.route("/cabinet/docs/")
    @owner_only
    async def serve_docs_index():
        """
        Serve Arc42 documentation index (owner-only).
        Security: user_id checked via Secret Manager (not in git).
        """
        try:
            return await send_from_directory(SITE_DIR, 'index.html')
        except FileNotFoundError:
            logger.error("Documentation not found - MkDocs build may have failed")
            abort(404)

    @bp.route("/cabinet/docs/<path:filename>")
    @owner_only
    async def serve_docs_file(filename):
        """
        Serve Arc42 documentation files (owner-only).
        Security: user_id checked via Secret Manager (not in git).
        """
        try:
            return await send_from_directory(SITE_DIR, filename)
        except FileNotFoundError:
            logger.debug(f"Documentation file not found: {filename}")
            abort(404)

    # ========================================================================
    # API Routes
    # ========================================================================

    @bp.route("/api/user/link-platform", methods=["POST"])
    @auth_required
    async def link_platform():
        """
        Link user account to platform (Slack, Telegram, etc).
        Body:
            platform: "slack" | "telegram"
            platform_user_id: "U0123456789" (Slack) or "@username" (Telegram)
        """
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            platform = body.get("platform")
            platform_user_id = body.get("platform_user_id")
            
            if not platform or not platform_user_id:
                return jsonify({"error": "platform and platform_user_id are required"}), 400
            if platform not in _LINK_PLATFORM_ALLOWED:
                # Allow-list: telegram has its own validated route, a phone is bound only through the OTP routes.
                if platform == "telegram":
                    hint = "use /api/user/link-telegram for Telegram"
                elif platform == "phone":
                    hint = "a phone number is linked only through the OTP verification"
                else:
                    hint = "unsupported platform"
                return jsonify({"error": hint}), 400
            refused = await _link_refused()
            if refused is not None:
                return refused

            # Link platform ID to user (uses user_repo from closure)
            await user_repo.add_platform_id(g.user_id, platform, platform_user_id)

            logger.info(f"✅ Linked {platform}:{platform_user_id} to user {g.user_id}")
            return jsonify({"success": True}), 200
            
        except ValueError as e:
            # Business logic errors (duplicate ID, user not found, etc)
            error_msg = str(e)
            if "already linked" in error_msg:
                return jsonify({"error": "This Slack ID is already linked to another account"}), 409
            logger.warning(f"Slack link refused for user {g.user_id}: {error_msg}")
            return jsonify({"error": "The Slack ID could not be linked"}), 400
        except Exception as e:
            logger.error(f"Error linking platform: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/link-platform", methods=["DELETE"])
    @auth_required
    async def unlink_platform():
        """
        Unlink platform from user account.
        Query params:
            platform: "slack" | "telegram"
        """
        try:
            platform = request.args.get("platform")
            if not platform:
                return jsonify({"error": "platform parameter is required"}), 400
            
            # Remove platform ID from user (uses user_repo from closure)
            await user_repo.remove_platform_id(g.user_id, platform)
            
            logger.info(f"🗑️ Unlinked {platform} from user {g.user_id}")
            return jsonify({"success": True}), 200
            
        except Exception as e:
            logger.error(f"Error unlinking platform: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/link-telegram", methods=["POST"])
    @auth_required
    async def link_telegram():
        """
        Link Telegram ID to user account.
        Body:
            telegram_user_id: "123456789" (numeric Telegram user ID)
        """
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            telegram_user_id = body.get("telegram_user_id")
            
            if not telegram_user_id:
                return jsonify({"error": "telegram_user_id is required"}), 400
            
            # Validate format (Telegram user IDs are numeric)
            telegram_user_id = str(telegram_user_id).strip()
            if not telegram_user_id.isdigit():
                return jsonify({"error": "Telegram ID must be numeric"}), 400
            refused = await _link_refused()
            if refused is not None:
                return refused

            # Link Telegram ID to user
            await user_repo.add_platform_id(g.user_id, "telegram", telegram_user_id)

            logger.info(f"✅ Linked telegram:{telegram_user_id} to user {g.user_id}")
            return jsonify({"success": True}), 200
            
        except ValueError as e:
            # Business logic errors (duplicate ID, user not found, etc)
            error_msg = str(e)
            if "already linked" in error_msg:
                return jsonify({"error": "This Telegram ID is already linked to another account"}), 409
            logger.warning(f"Telegram link refused for user {g.user_id}: {error_msg}")
            return jsonify({"error": "The Telegram ID could not be linked"}), 400
        except Exception as e:
            logger.error(f"Error linking Telegram: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/request-phone-otp", methods=["POST"])
    @auth_required
    async def request_phone_otp():
        """
        Start Twilio Verify OTP for a phone number, the proof-of-ownership step
        `link_telegram` never had (RFC §4.6 — inheriting that trust model for a
        phone number would permit squatting).
        Body:
            phone_number: E.164, digits only (e.g. +1 555 0112 written without the spaces)
        """
        if not twilio_verify_client:
            return jsonify({"error": "Phone verification not configured"}), 501
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            phone_number = (body.get("phone_number") or "").strip()
            if not _E164_PATTERN.match(phone_number):
                return jsonify({"error": "phone_number must be E.164: a plus sign, the country code and the number, digits only"}), 400

            # twilio.rest.Client is synchronous (requests under the hood) — offload
            # to a thread so it doesn't stall the event loop (see
            # TwilioTelephonyAdapter for the same pattern on call origination).
            verification = await asyncio.to_thread(
                twilio_verify_client.verifications.create, to=phone_number, channel="sms"
            )
            logger.info(f"📱 Phone OTP requested for user {g.user_id}: status={verification.status}")
            return jsonify({"status": verification.status}), 200
        except Exception as e:
            logger.error(f"Error requesting phone OTP: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/verify-phone-otp", methods=["POST"])
    @auth_required
    async def verify_phone_otp():
        """
        Check the Twilio Verify OTP code and, on approval, link the phone number
        to the authenticated user account.
        Body:
            phone_number: E.164, digits only (e.g. +1 555 0112 written without the spaces)
            code: the code the user received via SMS
        """
        if not twilio_verify_client:
            return jsonify({"error": "Phone verification not configured"}), 501
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            phone_number = (body.get("phone_number") or "").strip()
            code = (body.get("code") or "").strip()
            if not _E164_PATTERN.match(phone_number):
                return jsonify({"error": "phone_number must be E.164: a plus sign, the country code and the number, digits only"}), 400
            if not code:
                return jsonify({"error": "code is required"}), 400
            # Before the code check, so a refused link does not spend the code: the code proves the number is the
            # caller's, not that the caller is the account's owner.
            refused = await _link_refused()
            if refused is not None:
                return refused

            check = await asyncio.to_thread(
                twilio_verify_client.verification_checks.create, to=phone_number, code=code
            )
            if check.status != "approved":
                return jsonify({"error": "invalid or expired code"}), 400

            await user_repo.add_platform_id(g.user_id, "phone", phone_number)

            logger.info(f"✅ Linked phone:{phone_number} to user {g.user_id}")
            return jsonify({"success": True}), 200

        except ValueError as e:
            # Business logic errors (duplicate ID, user not found, etc)
            error_msg = str(e)
            if "already linked" in error_msg:
                return jsonify({"error": "This phone number is already linked to another account"}), 409
            logger.warning(f"Phone link refused for user {g.user_id}: {error_msg}")
            return jsonify({"error": "The phone number could not be linked"}), 400
        except Exception as e:
            logger.error(f"Error verifying phone OTP: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    def _created_invite(invite):
        return jsonify({
            "code": invite.code,  # shown once; later reads carry only the hint
            "hint": invite.hint,
            "type": invite.type.value,
            "id": invite.invite_id,
            "email": invite.email,
            "role": invite.role,
            "expires_at": invite.expires_at.isoformat(),
        }), 201

    def _invite_refusal(e: ValueError):
        """A create or regenerate refusal as its fixed error code; the reason stays in the log."""
        logger.warning(f"Invite not created for user {g.user_id}: {type(e).__name__}: {e}")
        if isinstance(e, InvalidInviteEmailError):
            return jsonify({"error": "invalid_email"}), 400
        if isinstance(e, InviteEmailNotWhitelistedError):
            return jsonify({"error": "email_not_whitelisted"}), 400
        if isinstance(e, InviteExistsError):
            return jsonify({"error": "invite_exists"}), 409
        return jsonify({"error": "The invite could not be created"}), 400

    @bp.route("/api/user/invite-codes", methods=["POST"])
    @auth_required
    async def create_invite():
        """
        Generate a new team invite code (account owners only).
        Body:
            type: "team_invite" (optional, the only type created here)
            email: "colleague@example.com" (required)
            role: "MEMBER" (optional, default MEMBER)
        Refusals: 400 invalid_email / email_not_whitelisted, 409 invite_exists.
        """
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            if g.role != "owner":
                return jsonify({"error": "Only account owners can invite members"}), 403
            if body.get("type", "team_invite") != "team_invite":
                return jsonify({"error": "Invalid invite type"}), 400
            # The invite stores the invitee's email: only the user signed in with it may redeem the code.
            invite = await invite_service.generate_team_invite(
                user_id=g.user_id,
                account_id=g.account_id,
                role=body.get("role", "MEMBER"),
                email=body.get("email"),
            )
            return _created_invite(invite)
        except ValueError as e:
            return _invite_refusal(e)
        except Exception as e:
            logger.error(f"Error creating invite: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/invite-codes", methods=["GET"])
    @auth_required
    async def list_invites():
        """The caller's team invites the list shows (active ones, finished ones for the retention period)."""
        try:
            now = datetime.now(timezone.utc)
            invites = await invite_service.list_team_invites(g.user_id, g.account_id)
            return jsonify({"invites": [{
                "id": invite.invite_id,
                "email": invite.email,
                "role": invite.role,
                "hint": invite.hint,
                "status": invite.status(now).value,
                "created_at": invite.created_at.isoformat(),
                "expires_at": invite.expires_at.isoformat(),
                "used_at": invite.used_at.isoformat() if invite.used_at else None,
            } for invite in invites]}), 200
        except Exception as e:
            logger.error(f"Error listing invites: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/invite-codes/<invite_id>", methods=["DELETE"])
    @auth_required
    async def revoke_invite(invite_id: str):
        """Revoke (delete) the caller's unused invite: 204, or 404 when there is none (absent, used, another's)."""
        if g.role != "owner":
            return jsonify({"error": "Only account owners can manage invites"}), 403
        try:
            if not await invite_service.revoke_team_invite(g.user_id, g.account_id, invite_id):
                return jsonify({"error": "Invite not found"}), 404
            return Response(status=204)
        except Exception as e:
            logger.error(f"Error revoking invite: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/invite-codes/<invite_id>/regenerate", methods=["POST"])
    @auth_required
    async def regenerate_invite(invite_id: str):
        """Replace the caller's unused invite with a new code for the same email and role: 201 as create, 404 when
        there is none to replace, or a create refusal."""
        if g.role != "owner":
            return jsonify({"error": "Only account owners can manage invites"}), 403
        try:
            invite = await invite_service.regenerate_team_invite(g.user_id, g.account_id, invite_id)
            if invite is None:
                return jsonify({"error": "Invite not found"}), 404
            return _created_invite(invite)
        except ValueError as e:
            return _invite_refusal(e)
        except Exception as e:
            logger.error(f"Error regenerating invite: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/platforms", methods=["GET"])
    @auth_required
    async def get_platforms():
        """Return current platform link state for the authenticated user."""
        try:
            user = await user_repo.get_user(g.user_id)
            platforms = user.platform_identities if user else {}
            return jsonify({"platforms": platforms}), 200
        except Exception as e:
            logger.error(f"Error fetching platforms: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/timezone", methods=["GET"])
    @auth_required
    async def get_timezone():
        """Return the user's current timezone setting."""
        try:
            user = await user_repo.get_user(g.user_id)
            tz = user.config.timezone if user else "UTC"
            return jsonify({"timezone": tz}), 200
        except Exception as e:
            logger.error(f"Error fetching timezone: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/timezone", methods=["PUT"])
    @auth_required
    async def set_timezone():
        """Update the user's timezone. Body: {\"timezone\": \"Europe/Lisbon\"}"""
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            tz_name = body.get("timezone", "").strip()
            if not tz_name:
                return jsonify({"error": "timezone field is required"}), 400
            try:
                ZoneInfo(tz_name)  # validate IANA name
            except (ZoneInfoNotFoundError, KeyError):
                return jsonify({"error": f"Unknown timezone: {tz_name!r}"}), 400

            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            user.config.timezone = tz_name
            await user_repo.update_user_fields(user, ("config.timezone",))
            return jsonify({"timezone": tz_name}), 200
        except Exception as e:
            logger.error(f"Error updating timezone: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/location", methods=["GET"])
    @auth_required
    async def get_location():
        """Return the user's current location setting."""
        try:
            user = await user_repo.get_user(g.user_id)
            loc = user.config.location if user else None
            return jsonify({"location": loc or ""}), 200
        except Exception as e:
            logger.error(f"Error fetching location: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/location", methods=["PUT"])
    @auth_required
    async def set_location():
        """Update the user's location. Body: {"location": "Springfield"}"""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            location = body.get("location", "").strip()
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            user.config.location = location or None
            await user_repo.update_user_fields(user, ("config.location",))
            return jsonify({"location": location}), 200
        except Exception as e:
            logger.error(f"Error updating location: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/voice-languages", methods=["GET"])
    @auth_required
    async def get_voice_languages():
        """Return the languages the user may speak in voice messages (ISO-639-1)."""
        try:
            user = await user_repo.get_user(g.user_id)
            codes = user.config.voice_languages if user else None
            return jsonify({"voice_languages": codes or []}), 200
        except Exception as e:
            logger.error(f"Error fetching voice languages: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/voice-languages", methods=["PUT"])
    @auth_required
    async def set_voice_languages():
        """Update spoken languages. Body: {"voice_languages": ["ru", "uk", "en"]}

        Order is preserved but means nothing to the recogniser (the provider calls them
        *possible* languages). Empty list clears the setting and returns it to
        auto-detection. Membership is NOT validated against a
        closed set: the provider decides which ISO-639-1 codes it supports, and this list
        is deliberately wider than the bot's translated UI languages.
        """
        try:
            from ..domain.language import normalize_voice_languages
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            try:
                codes = normalize_voice_languages(body.get("voice_languages", []))
            except ValueError as e:
                logger.warning(f"Voice languages refused for user {g.user_id}: {e}")
                return jsonify({"error": "voice_languages must be a list of ISO-639-1 language codes"}), 400

            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            user.config.voice_languages = codes or None
            await user_repo.update_user_fields(user, ("config.voice_languages",))
            return jsonify({"voice_languages": codes}), 200
        except Exception as e:
            logger.error(f"Error updating voice languages: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/language", methods=["GET"])
    @auth_required
    async def get_language():
        """Return the user's current language preference."""
        try:
            if language_service:
                preferred, mirror = await language_service.get_preference(g.user_id)
            else:
                preferred, mirror = None, True
            return jsonify({
                "preferred_language": preferred.value if preferred else None,
                "agent_mirror": mirror,
            }), 200
        except Exception as e:
            logger.error(f"Error fetching language preference: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/language", methods=["POST"])
    @auth_required
    async def set_language():
        """Update language preference. Body: {\"preferred_language\": \"en\"|null, \"agent_mirror\": bool}"""
        from ..domain.language import LanguageCode
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            lang_raw = body.get("preferred_language")
            mirror = body.get("agent_mirror", True)

            if not isinstance(mirror, bool):
                return jsonify({"error": "agent_mirror must be a boolean"}), 400

            preferred: Optional[LanguageCode] = None
            if lang_raw is not None:
                # from_str never returns None (it falls back to Ukrainian), so validate explicitly.
                if not isinstance(lang_raw, str) or not LanguageCode.is_supported(lang_raw.lower()):
                    return jsonify({"error": f"Unsupported language: {lang_raw!r}"}), 400
                preferred = LanguageCode(lang_raw.lower())

            if language_preferences:
                await language_preferences.set_preference(g.user_id, preferred, mirror)

            return jsonify({
                "preferred_language": preferred.value if preferred else None,
                "agent_mirror": mirror,
            }), 200
        except Exception as e:
            logger.error(f"Error updating language preference: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # ------------------------------------------------------------------
    # Bot Reminders (self-reminders / orchestrator notes)
    # ------------------------------------------------------------------

    def _normalize_rule(raw) -> Optional[str]:
        """Request body value → canonical RRULE. ValueError surfaces as 400."""
        text = str(raw or "").strip()
        if not text:
            return None
        if not recurrence_port:
            raise ValueError("Recurrence is not configured on this deployment")
        return recurrence_port.normalize(text)

    @bp.route("/api/user/reminders", methods=["GET"])
    @auth_required
    async def list_reminders():
        """Return all reminders for the user."""
        if not agent_note_port:
            return jsonify({"error": "Reminders not configured"}), 501
        try:
            from datetime import timezone as tz
            notes = await agent_note_port.list_active_notes(
                g.user_id, datetime(1970, 1, 1, tzinfo=tz.utc),
            )
            user = await user_repo.get_user(g.user_id)
            user_tz_name = user.config.timezone if user else "UTC"
            from ..domain.local_time import known_zone
            try:
                user_tz = known_zone(user_tz_name)
            except ValueError:
                # A read must not fail on a bad stored zone: show the times in UTC and say so.
                logger.warning("⚠️ [Cabinet] Unknown stored timezone %r for user %s — listing reminders in UTC",
                               user_tz_name, g.user_id[:8])
                user_tz_name = "UTC"
                user_tz = known_zone(user_tz_name)
            return jsonify({
                "reminders": [
                    {
                        "note_id": n.note_id,
                        "text": n.text,
                        "instruction": n.instruction,
                        "due": n.due.astimezone(user_tz).isoformat() if n.due else None,
                        "recurrence": n.recurrence,
                        # Phrased server-side: the rule grammar lives behind the port,
                        # the UI must not learn to parse RRULE.
                        "recurrence_label": (
                            recurrence_port.describe(n.recurrence)
                            if (n.recurrence and recurrence_port) else None
                        ),
                        "complexity": n.complexity.value if n.complexity else None,
                        "last_fired": (
                            n.last_fired.astimezone(user_tz).isoformat() if n.last_fired else None
                        ),
                        "created_at": n.created_at.isoformat() if n.created_at else None,
                        # AGENT_WORKSPACE_RFC §8.3 — shown read-only; edited through chat.
                        "workspace_file": n.workspace_file,
                    }
                    for n in notes
                ],
                "timezone": user_tz_name,
            }), 200
        except Exception as e:
            logger.error(f"Error listing reminders: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/reminders", methods=["POST"])
    @auth_required
    async def create_reminder():
        """Create a new reminder. Body: {text, instruction, due (ISO), recurrence?}"""
        if not agent_note_port:
            return jsonify({"error": "Reminders not configured"}), 501
        from ..domain.agent_note import NoteCreate
        from ..domain.local_time import known_zone, wall_time_instant
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            text = (body.get("text") or "").strip()
            instruction = (body.get("instruction") or "").strip()
            due_raw = body.get("due")
            if not text or not instruction or not due_raw:
                return jsonify({"error": "text, instruction, and due are required"}), 400

            user = await user_repo.get_user(g.user_id)
            try:
                user_tz = known_zone(user.config.timezone if user else "UTC")
                due_utc = wall_time_instant(due_raw, user_tz)
            except ValueError as e:
                # A refusal that names its reason from the user's own input only (an unknown stored zone, a wall
                # time the zone skips, an unreadable time); any other refusal below answers a fixed text.
                return jsonify({"error": str(e)}), 400

            recurrence = _normalize_rule(body.get("recurrence"))
            if recurrence:
                first = recurrence_port.first_occurrence(
                    recurrence, not_before=due_utc, tz=str(user_tz)
                )
                if first is None:
                    return jsonify({"error": "Recurrence yields no occurrence"}), 400
                due_utc = first

            note = await agent_note_port.create_note(NoteCreate(
                user_id=g.user_id,
                text=text,
                instruction=instruction,
                due=due_utc,
                recurrence=recurrence,
            ))
            return jsonify({"note_id": note.note_id, "status": "created"}), 201
        except ValueError as e:
            logger.warning(f"Reminder not created for user {g.user_id}: {e}")
            return jsonify({"error": "The reminder could not be created: check its fields"}), 400
        except Exception as e:
            logger.error(f"Error creating reminder: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/reminders/<note_id>", methods=["PUT"])
    @auth_required
    async def update_reminder(note_id: str):
        """Update a reminder. Body: {text?, instruction?, due?, recurrence?}"""
        if not agent_note_port:
            return jsonify({"error": "Reminders not configured"}), 501
        from ..domain.agent_note import NoteUpdate
        from ..domain.local_time import known_zone, wall_time_instant
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body

            due_utc = None
            due_raw = body.get("due")
            if due_raw:
                user = await user_repo.get_user(g.user_id)
                try:
                    due_utc = wall_time_instant(due_raw, known_zone(user.config.timezone if user else "UTC"))
                except ValueError as e:
                    # Names its reason from the user's own input only, as on create.
                    return jsonify({"error": str(e)}), 400

            recurrence = _normalize_rule(body.get("recurrence"))
            # An explicitly empty recurrence means "stop repeating" — None alone
            # cannot say it, PATCH reads None as "leave unchanged".
            clear_recurrence = "recurrence" in body and not recurrence

            update = NoteUpdate(
                note_id=note_id,
                user_id=g.user_id,
                text=body.get("text"),
                instruction=body.get("instruction"),
                due=due_utc,
                recurrence=recurrence,
                clear_recurrence=clear_recurrence,
            )
            note = await agent_note_port.update_note(update)
            return jsonify({"note_id": note.note_id, "status": "updated"}), 200
        except ValueError as e:
            logger.warning(f"Reminder {note_id} not updated for user {g.user_id}: {e}")
            return jsonify({"error": "The reminder could not be updated: check its fields"}), 400
        except Exception as e:
            logger.error(f"Error updating reminder: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/reminders/<note_id>", methods=["DELETE"])
    @auth_required
    async def delete_reminder(note_id: str):
        """Delete a reminder."""
        if not agent_note_port:
            return jsonify({"error": "Reminders not configured"}), 501
        try:
            deleted = await agent_note_port.delete_note(note_id, g.user_id)
            if not deleted:
                return jsonify({"error": "Reminder not found"}), 404
            return jsonify({"note_id": note_id, "status": "deleted"}), 200
        except Exception as e:
            logger.error(f"Error deleting reminder: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/facts", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def get_facts():
        """Return active facts for the user's account (read-only)."""
        try:
            facts = await fact_repo.get_active_facts(owner_id=g.account_id)
            items = [
                {
                    "text": f.text,
                    **_domain_fields(f),
                    "type": f.type.value if f.type else None,
                    "created_at": f.created_at.isoformat() if f.created_at else None,
                }
                for f in facts
            ]
            items.sort(key=lambda x: x["created_at"] or "", reverse=True)
            return jsonify({"facts": items, "total": len(items)}), 200
        except Exception as e:
            logger.error(f"Error fetching facts: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    def _export_parts(user_id: str, account_id: str):
        """The archive's (name, bytes) parts, shared by the plain and the encrypted export."""
        async def parts():
            try:
                async for chunk in user_data_export.export(user_id, account_id):
                    yield chunk.name, chunk.data
            except Exception as exc:
                logger.error(f"💥 Data export failed mid-stream: user={user_id[:8]}: {exc}", exc_info=True)
                raise
        return parts

    @bp.route("/api/user/export", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def export_user_data():
        """All of the caller's own data as one ZIP of JSON files, streamed while it is built (docs: user_cabinet
        "Data export"). The work runs inside this response, so Cloud Run does not throttle it. A failure after the first
        byte aborts the transfer: the archive then has no central directory and no tool opens it."""
        if user_data_export is None:
            return jsonify({"error": "Export not configured"}), 501
        parts = _export_parts(g.user_id, g.account_id)

        filename = f"alek-export-{datetime.now(timezone.utc).date().isoformat()}.zip"
        return Response(zip_stream(parts()), mimetype="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})

    @bp.route("/api/user/export/encrypted", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def export_user_data_encrypted():
        """The same archive as the plain export, encrypted in the age format with the passphrase of the JSON body
        `{"passphrase": str}`. Every refusal is a JSON `{"error": code}` answered before the stream starts."""
        if user_data_export is None:
            return jsonify({"error": "Export not configured"}), 501
        body = await request.get_json(silent=True)
        passphrase = body.get("passphrase") if isinstance(body, dict) else None
        if not isinstance(passphrase, str):
            return jsonify({"error": "bad_request"}), 400
        if len(passphrase) < PASSPHRASE_MIN_LENGTH:
            return jsonify({"error": "weak_passphrase", "min_length": PASSPHRASE_MIN_LENGTH}), 400
        valid_text = True
        try:
            passphrase.encode("utf-8")
        except UnicodeEncodeError:
            valid_text = False
        if not valid_text:
            return jsonify({"error": "bad_passphrase"}), 400
        parts = _export_parts(g.user_id, g.account_id)
        filename = f"alek-export-{datetime.now(timezone.utc).date().isoformat()}.zip.age"
        stream = _guarded_first_chunk(age_encrypt(zip_stream(parts()), passphrase))
        return Response(stream, mimetype="application/octet-stream", headers={
            "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})

    @bp.route("/api/user/import/decrypt/open", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def import_decrypt_open():
        """Opens the head of an age file: multipart `passphrase` (text) and `head` (file part). Answers the payload key
        and where the sealed chunks start; the browser then sends the chunks to `/import/decrypt/chunks`."""
        too_large = jsonify({"error": ImportRefusal.TOO_LARGE.value, "limit_bytes": _DECRYPT_OPEN_CAP_BYTES}), 413
        if (request.content_length or 0) > _DECRYPT_OPEN_CAP_BYTES:
            return too_large
        request.max_content_length = _DECRYPT_OPEN_CAP_BYTES
        try:
            form, files = await request.form, await request.files
        except RequestEntityTooLarge:
            return too_large
        passphrase, head_part = form.get("passphrase"), files.get("head")
        if passphrase is None or head_part is None:
            return jsonify({"error": "bad_request"}), 400
        head = head_part.read()
        try:
            opened = await _open_under_slot(head, passphrase)
        except AgeDecryptError:
            return jsonify({"error": "cannot_decrypt"}), 400
        except Exception as exc:
            logger.error(f"💥 Import decrypt open failed: user={g.user_id[:8]}: {type(exc).__name__}")
            return jsonify({"error": "Internal server error"}), 500
        return jsonify({
            "payload_key": base64.b64encode(opened.payload_key).decode("ascii"),
            "payload_offset": opened.payload_offset,
            "chunk_size": CHUNK_SIZE,
            "sealed_chunk_size": SEALED_CHUNK_SIZE,
        }), 200, {"Cache-Control": "no-store"}

    async def _open_under_slot(head: bytes, passphrase: str):
        async with _SCRYPT_SLOTS:
            return await asyncio.to_thread(age_open, head, passphrase)

    @bp.route("/api/user/import/decrypt/chunks", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def import_decrypt_chunks():
        """Opens a run of whole sealed chunks: multipart `key` (base64), `first_index` (decimal), `final` ("0"/"1") and
        `sealed` (file part). Stateless: the key comes with every call. Answers the plaintext bytes."""
        too_large = jsonify({"error": ImportRefusal.TOO_LARGE.value, "limit_bytes": IMPORT_BATCH_CAP_BYTES}), 413
        if (request.content_length or 0) > IMPORT_BATCH_CAP_BYTES:
            return too_large
        request.max_content_length = IMPORT_BATCH_CAP_BYTES
        try:
            form, files = await request.form, await request.files
        except RequestEntityTooLarge:
            return too_large
        key_text, index_text, final_text = form.get("key"), form.get("first_index"), form.get("final")
        sealed_part = files.get("sealed")
        try:
            key = base64.b64decode(key_text or "", validate=True)
        except (binascii.Error, ValueError):
            key = None
        if (sealed_part is None or key is None or len(key) != 32 or index_text is None
                or not _FIRST_INDEX.fullmatch(index_text) or final_text not in ("0", "1")):
            return jsonify({"error": "bad_request"}), 400
        sealed = sealed_part.read()
        try:
            plain = await asyncio.to_thread(age_decrypt_chunks, key, int(index_text), sealed, final=final_text == "1")
        except AgeDecryptError:
            return jsonify({"error": "cannot_decrypt"}), 400
        except Exception as exc:
            logger.error(f"💥 Import decrypt chunks failed: user={g.user_id[:8]}: {type(exc).__name__}")
            return jsonify({"error": "Internal server error"}), 500
        return Response(plain, mimetype="application/octet-stream", headers={"Cache-Control": "no-store"})

    @bp.route("/api/user/import/batch", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def import_user_data_batch():
        """One batch of the index restore (docs: user_cabinet "Data export", "Import"): the browser reads the export
        ZIP and sends JSON `{manifest, part, lines, state?, mapping?}`, at most IMPORT_BATCH_CAP_BYTES (413 over it).
        Each batch is checked on its own (no server state); mail documents, the mail cursors and drive
        transcripts are written, never over what the live index holds; the memory parts (facts, confirmed people,
        profile answers) only for the account's owner (403 owner_only). The answer is the batch's counts."""
        if user_data_import is None:
            return jsonify({"error": "Import not configured"}), 501
        too_large = jsonify({"error": ImportRefusal.TOO_LARGE.value, "limit_bytes": IMPORT_BATCH_CAP_BYTES}), 413
        if (request.content_length or 0) > IMPORT_BATCH_CAP_BYTES:
            return too_large
        request.max_content_length = IMPORT_BATCH_CAP_BYTES
        try:
            raw = await request.get_data()
        except RequestEntityTooLarge:
            return too_large
        if len(raw) > IMPORT_BATCH_CAP_BYTES:
            return too_large
        try:
            try:
                body = json.loads(raw)
            except ValueError as exc:     # JSONDecodeError and UnicodeDecodeError are ValueErrors
                raise ImportRefused(ImportRefusal.BAD_FORMAT, "not JSON") from exc
            batch = parse_batch(body)
            if batch.part in MEMORY_PARTS and g.role != "owner":
                raise ImportRefused(ImportRefusal.OWNER_ONLY, "memory is restored by the account owner")
            report = await user_data_import.import_batch(g.user_id, g.account_id, batch)
        except ImportRefused as exc:
            status = {ImportRefusal.TOO_LARGE: 413, ImportRefusal.INACTIVE: 403, ImportRefusal.OWNER_ONLY: 403,
                                                         ImportRefusal.EMBEDDING_UNAVAILABLE: 503}.get(exc.reason, 400)
            logger.warning(f"📥 Data import batch refused: user={g.user_id[:8]} reason={exc.reason.value}")
            return jsonify({"error": exc.reason.value}), status
        except Exception as exc:
            logger.error(f"💥 Data import batch failed: user={g.user_id[:8]}: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500
        return jsonify(report.to_json()), 200

    @bp.route("/api/user/fact-domains", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def fact_domain_list():
        """The life areas of the fact registry for the Cabinet's filter and badges: `{key, label, order}` in Cabinet
        order, labelled in `?lang=` (the page's UI language; English when absent or not translated)."""
        lang = (request.args.get("lang") or "en").strip().lower()
        items = [
            {"key": entry.key, "label": fact_domains.label(entry.key, lang), "order": entry.cabinet_order}
            for entry in (fact_domains.domain_entry(key) for key in fact_domains.cabinet_keys())
            if entry is not None
        ]
        return jsonify({"domains": items}), 200

    @bp.route("/api/user/facts/browse", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def browse_facts():
        """Paginated facts for the Cabinet browser: state filter (current | stale), cursor, and `domain` = one registry key
        (facts whose profile `domain_keys` hold it; any other value is a 400)."""
        state = listable_state(request.args.get("state"))
        if state is None:
            return jsonify({"error": "state must be current or stale"}), 400
        try:
            limit = min(int(request.args.get("limit", 100)), 500)
            cursor = request.args.get("cursor") or None
            domain_key = request.args.get("domain") or None
            if domain_key is not None and not fact_domains.is_known(domain_key):
                return jsonify({"error": "domain must be a key of /api/user/fact-domains"}), 400

            facts, next_cursor = await fact_repo.get_paginated_facts(
                owner_id=g.account_id,
                limit=limit,
                cursor_doc_id=cursor,
                state=state,
                domain_key=domain_key,
            )
            items = [
                {
                    "id": f.id,
                    "text": f.text,
                    **_domain_fields(f),
                    "type": f.type.value if f.type else None,
                    "state": f.state.value,
                    "created_at": f.created_at.isoformat() if f.created_at else None,
                    "stale_since": f.stale_since.isoformat() if f.stale_since else None,
                }
                for f in facts
            ]
            return jsonify({"facts": items, "next_cursor": next_cursor}), 200
        except Exception as e:
            logger.error(f"Error browsing facts: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/facts/domain-counts", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def fact_domain_counts():
        """The numbers behind the Cabinet's life-area select (CABINET_REDESIGN_RFC §5.2): how many `state` facts
        (current | stale, read as browse reads it) the account has, `total`, and per registry key, `counts`, areas
        with none left out. Each number is what browse lists for that filter: a fact in two areas counts in both, an
        unprofiled one in the total only. Behind the unlock guard: counts are facts metadata."""
        state = listable_state(request.args.get("state"))
        if state is None:
            return jsonify({"error": "state must be current or stale"}), 400
        try:
            total, counts = await fact_repo.count_facts_by_domain(g.account_id, state, fact_domains.cabinet_keys())
            return jsonify({"total": total, "counts": {key: n for key, n in counts.items() if n > 0}}), 200
        except Exception as e:
            logger.error(f"Error counting facts by domain: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/facts/recently-closed", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def recently_closed_facts():
        """Everything closed (archived or invalidated) in the last 30 days, newest closure first, each with the actor of
        its last trail entry. Read-only."""
        try:
            closed = await fact_repo.get_recently_closed(
                g.account_id, since=set_aside_since(datetime.now(timezone.utc)), limit=SET_ASIDE_LIMIT,
            )
            items = [
                {
                    "id": f.id,
                    "text": f.text,
                    **_domain_fields(f),
                    "state": f.state.value,
                    "closed_at": f.valid_to.isoformat() if f.valid_to else None,
                    "actor": last_actor(f),
                }
                for f in closed
            ]
            return jsonify({"facts": items, "window_days": SET_ASIDE_WINDOW.days}), 200
        except Exception as e:
            logger.error(f"Error listing recently closed facts: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/facts/review-queue", methods=["GET"])
    @auth_required
    @facts_unlock_required
    async def review_queue():
        """The user's open memory-review questions: the one out now, those sent and unanswered, then the queue."""
        if fact_answer_service is None:
            return jsonify({"error": "Memory review not configured"}), 501
        try:
            entries = await fact_answer_service.review_queue(g.account_id, g.user_id)
            options = await fact_answer_service.answer_options(g.user_id, {e.question for e in entries})
            return jsonify({
                "questions": [
                    {
                        "question_id": e.question_id,
                        "text": e.text,
                        "primary_domain": e.primary_domain,
                        "reported_date": e.reported_date.isoformat() if e.reported_date else None,
                        "waiting_since": e.waiting_since.isoformat(),
                        "asked_at": e.asked_at.isoformat() if e.asked_at else None,
                        "status": e.place,
                        "kind": e.question,
                        "group": "invoices" if e.delivery == "digest" else "questions",
                        "options": [{"answer": kind.value, "label": label} for kind, label in options[e.question]],
                    }
                    for e in entries
                ],
            }), 200
        except Exception as e:
            logger.error(f"Error listing review questions: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/facts/review-answers", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def review_answers():
        """Answer 1-50 open memory-review questions at once: {"answers": [{"question_id", "answer"}]}."""
        if fact_answer_service is None or fact_review_store is None:
            return jsonify({"error": "Memory review not configured"}), 501
        body = await request.get_json(silent=True)
        raw_items = body.get("answers") if isinstance(body, dict) else None
        if not isinstance(raw_items, list) or not 1 <= len(raw_items) <= MAX_BULK_ANSWERS:
            return jsonify({"error": f"answers must be a list of 1 to {MAX_BULK_ANSWERS} items"}), 400
        for raw in raw_items:
            if not (isinstance(raw, dict) and isinstance(raw.get("question_id"), str) and raw["question_id"]
                    and isinstance(raw.get("answer"), str)):
                return jsonify({"error": MALFORMED_ANSWER}), 400
        items = [(raw["question_id"], raw["answer"]) for raw in raw_items]
        if len({question_id for question_id, _ in items}) != len(items):
            return jsonify({"error": "a question may be answered once per request"}), 400
        try:
            named = await fact_review_store.get_questions([question_id for question_id, _ in items])
            if holds_other_users_question(named, g.account_id, g.user_id):
                return jsonify({"error": "Not authorized"}), 403
            by_id = {q.question_id: q for q in named}
            kinds = [deciding_answer(answer, by_id.get(question_id)) for question_id, answer in items]
            if any(kind is None for kind in kinds):
                return jsonify({"error": MALFORMED_ANSWER}), 400
            results = []
            for (question_id, _), kind in zip(items, kinds):
                try:
                    outcome = (await fact_answer_service.apply(
                        g.account_id, g.user_id, question_id, kind, "cabinet", datetime.now(timezone.utc),
                    )).value
                except Exception as e:
                    logger.error(f"Answer to question {question_id} failed: {e}", exc_info=True)
                    outcome = "error"
                results.append({"question_id": question_id, "result": outcome})
            return jsonify({"results": results}), 200
        except Exception as e:
            logger.error(f"Error answering review questions: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/facts/search", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def search_facts():
        """Semantic vector search over the user's facts."""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            query = body.get("query", "").strip()
            if not query:
                return jsonify({"error": "query is required"}), 400

            async with billed_scope(quota_service, g.account_id, "cabinet fact search"):
                vector = await embedding_service.get_embedding(query, task_type="RETRIEVAL_QUERY")
            facts = await fact_repo.search_facts(
                query_vector=vector,
                limit=50,
                user_id=g.user_id,
                account_id=g.account_id,
            )
            items = [
                {
                    "id": f.id,
                    "text": f.text,
                    **_domain_fields(f),
                    "type": f.type.value if f.type else None,
                    "created_at": f.created_at.isoformat() if f.created_at else None,
                }
                for f in facts
            ]
            return jsonify({"facts": items, "query": query}), 200
        except Exception as e:
            logger.error(f"Error searching facts: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/facts/<fact_id>/invalidate", methods=["POST"])
    @auth_required
    @facts_unlock_required
    async def invalidate_fact(fact_id: str):
        """Mark a specific fact as invalidated. User Cabinet write path."""
        if cabinet_facts is None:
            return jsonify({"error": "unavailable"}), 503
        try:
            # The service also refreshes the baseline (user_context cache, read on every request, otherwise rebuilt
            # only by consolidation) so the fact leaves the prompt; the repository logs and swallows a refresh failure.
            await cabinet_facts.invalidate(fact_id=fact_id, account_id=g.account_id)
            logger.info(f"🗑️ Fact {fact_id} invalidated by user {g.user_id}")
            return jsonify({"status": "invalidated"}), 200
        except PermissionError:
            return jsonify({"error": "Not authorized"}), 403
        except (FactResolutionError, FactWriteConflict) as e:
            # before ValueError -> 404: neither is a ValueError, but the order is what keeps a 409 from turning into one
            logger.warning(f"Fact {fact_id} not invalidated: {type(e).__name__}: {e}")
            return jsonify({"error": "The fact changed meanwhile; reload"}), 409
        except ValueError as e:
            logger.warning(f"Fact {fact_id} not invalidated: {e}")
            return jsonify({"error": "Fact not found"}), 404
        except Exception as e:
            logger.error(f"Error invalidating fact {fact_id}: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/join-team", methods=["POST"])
    @auth_required
    async def join_team():
        """
        Consume a team invite code to join an account.
        Body:
            code: "INV-123..."
        """
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            code = body.get("code")
            if not code:
                return jsonify({"error": "code is required"}), 400

            await invite_service.consume_team_invite(code, g.user_id)

            return jsonify({"success": True, "message": "Joined team successfully"}), 200

        except InviteForAnotherEmailError as e:
            logger.warning(f"Team join refused for user {g.user_id}: {e}")
            return jsonify({"error": "invite_other_email"}), 400
        except ValueError as e:
            # The reason (unknown, used, expired, not whitelisted) stays in the log.
            logger.warning(f"Team join refused for user {g.user_id}: {e}")
            return jsonify({"error": "This invite cannot be used"}), 400
        except Exception as e:
            logger.error(f"Error joining team: {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # ========================================================================
    # Gmail integration API
    # ========================================================================

    @bp.route("/api/connectors", methods=["GET"])
    @auth_required
    async def list_connectors():
        """The connectors the Cabinet offers a connect button for (MULTI_DRIVE_RFC §14 row 1a): kind, integration and
        label, in the registry's order; a kind whose realm has no OAuth edge on this deployment is left out (its
        connect would answer 501). The Cabinet builds its connect links (`/auth/connect/<kind>`) from these and holds
        no kind of its own."""
        if connectors is None:
            return jsonify({"connectors": []}), 200
        edges = connectors.edges()
        return jsonify({"connectors": [
            {"kind": spec.kind, "integration": spec.integration.value, "label": spec.label}
            for spec in connectors.offered() if spec.realm in edges
        ]}), 200

    @bp.route("/api/gmail/status", methods=["GET"])
    @auth_required
    async def gmail_status():
        """Return Gmail connection state for the authenticated user."""
        if not oauth_credentials_port or connectors is None:
            return jsonify({"connected": False}), 200
        try:
            creds = await _credential(g.user_id, GMAIL)
            if not creds:
                body: dict = {"connected": False}
                deletion = await _gmail_deletion(g.user_id)
                if deletion is not None:   # the index waits for its deletion: the Cabinet shows "Deletion in N h"
                    body["deletion"] = deletion
                if reconnect is not None:
                    body["reconnect_needed"] = await _reconnect_needed(g.user_id, Integration.MAIL)
                return jsonify(body), 200

            indexed_through = None
            oldest_indexed_through = None
            deletion = None
            if indexed_email_repo:
                state = await indexed_email_repo.get_indexing_state(g.user_id, GMAIL_INDEX_PROVIDER)
                if state:
                    indexed_through = state.indexed_through.isoformat() if state.indexed_through else None
                    oldest_indexed_through = state.oldest_indexed_through.isoformat() if state.oldest_indexed_through else None
                    window = getattr(state, "purge", None)
                    deletion = _deletion_json(window if isinstance(window, PurgeWindow) else None)

            indexing_active = False
            active_job_id = None
            if email_job_repo:
                latest_job = await email_job_repo.get_latest_job(g.user_id, GMAIL_INDEX_PROVIDER)
                if latest_job and latest_job.status == "running":
                    indexing_active = True
                    active_job_id = latest_job.job_id

            body = {
                "connected": True,
                # the Cabinet's Reconnect link names it (`/auth/connect/<kind>?credential=<id>`)
                "credential_id": creds.credential_id,
                "email_address": creds.account.label or None,
                "indexed_through": indexed_through,
                "oldest_indexed_through": oldest_indexed_through,
                "indexing_active": indexing_active,
                "active_job_id": active_job_id,
                # Google rejected the refresh token: still "connected" (credentials
                # stored), but nothing Gmail-backed runs until the user reconnects.
                "needs_reconnect": creds.needs_reconnect,
            }
            if deletion is not None:   # a revoked grant: the index waits for its deletion
                body["deletion"] = deletion
            return jsonify(body), 200
        except Exception as exc:
            logger.error(f"Error fetching Gmail status: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/index", methods=["POST"])
    @auth_required
    async def gmail_index():
        """
        Trigger Gmail indexing for the current user.

        Request body (optional JSON):
          mode:           "incremental" | "backfill"  (default: "incremental"); "reindex" is refused (400)
          backfill_until: str  — "YYYY-MM-DD" stop date for backfill mode.
          max_pages:      int  — sync-only; ignored in async (Cloud Tasks) mode.

        Async path (production): returns 202 immediately with job_id.
        Sync fallback (local dev): runs one page, returns job summary.
        """
        if not email_indexing_service or not oauth_credentials_port or connectors is None:
            return jsonify({"error": "Gmail indexing not configured"}), 501

        body = await request.get_json(silent=True) or {}

        mode = body.get("mode", "incremental")
        if mode == "reindex":
            return jsonify({
                "error": REINDEX_DISABLED,
                "detail": (
                    "The re-index mode is off: it would erase the email cards. New mail is indexed "
                    "incrementally; stored mail is re-carded by a separate job."
                ),
            }), 400
        if mode not in ("incremental", "backfill"):
            return jsonify({"error": f"Invalid mode '{mode}'. Must be incremental or backfill"}), 400

        backfill_until = None
        if raw_until := body.get("backfill_until"):
            try:
                backfill_until = datetime.strptime(raw_until, "%Y-%m-%d")
            except ValueError:
                return jsonify({"error": "Invalid backfill_until format, expected YYYY-MM-DD"}), 400

        try:
            creds = await _credential(g.user_id, GMAIL)
            if not creds:
                return jsonify({"error": "Gmail not connected"}), 404

            # Async path: Cloud Tasks (production)
            if task_queue and email_job_repo:
                job = email_indexing_service.create_job(
                    user_id=g.user_id,
                    provider=GMAIL_INDEX_PROVIDER,
                    triggered_by="cabinet",
                    mode=mode,
                    account_id=g.account_id,
                    backfill_until=backfill_until,
                )
                # Persist before enqueuing — Cloud Tasks can dispatch to /worker
                # faster than the reverse order commits, so the worker's
                # load_job_for_execution() 404s on "not found".
                await email_job_repo.create_job(job)
                await task_queue.enqueue_email_indexing_task(job.job_id)
                logger.info(
                    f"📧 Cabinet async indexing enqueued: user={g.user_id[:8]} "
                    f"mode={mode} job={job.job_id[:8]}"
                )
                return jsonify({"job_id": job.job_id, "status": "running"}), 202

            # Sync fallback: local dev (no task_queue configured)
            server_cap = int(os.getenv("GMAIL_INDEX_MAX_PAGES", "50"))
            if mode == "backfill" and "max_pages" not in body:
                max_pages = None
            else:
                max_pages = min(int(body.get("max_pages", 1)), server_cap)

            logger.info(
                f"📧 Cabinet sync indexing: user={g.user_id[:8]} "
                f"mode={mode} max_pages={max_pages}"
            )
            job = await email_indexing_service.start_job(
                user_id=g.user_id,
                account_id=g.account_id,
                credentials=creds,
                triggered_by="cabinet",
                max_pages=max_pages,
                mode=mode,
                backfill_until=backfill_until,
            )
            return jsonify({
                "job_id": job.job_id,
                "status": job.status,
                "emails_fetched": job.emails_fetched,
                "emails_stored": job.emails_stored,
                "emails_failed": job.emails_failed,
                "has_more": bool(job.next_page_token),
            }), 200

        except Exception as exc:
            logger.error(f"Error running Gmail indexing: {exc}", exc_info=True)
            return jsonify({"error": "Indexing failed"}), 500

    @bp.route("/api/gmail/jobs/<job_id>", methods=["GET"])
    @auth_required
    async def gmail_job_status(job_id: str):
        """Return current status and progress counters for a specific indexing job."""
        if not email_job_repo:
            return jsonify({"error": "Gmail integration not configured"}), 501
        try:
            job = await email_job_repo.get_job(job_id)
            if not job or job.user_id != g.user_id:
                return jsonify({"error": "Job not found"}), 404
            return jsonify({
                "job_id": job.job_id,
                "status": job.status,
                "mode": job.mode,
                "emails_fetched": job.emails_fetched,
                "emails_stored": job.emails_stored,
                "emails_failed": job.emails_failed,
                "has_more": bool(job.next_page_token),
                "started_at": job.started_at.isoformat(),
                "updated_at": job.updated_at.isoformat(),
                "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            }), 200
        except Exception as exc:
            logger.error(f"Error fetching job {job_id}: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/jobs/<job_id>/cancel", methods=["POST"])
    @auth_required
    async def gmail_cancel_job(job_id: str):
        """Cancel a running indexing job. Worker will stop chaining on the next task."""
        if not email_job_repo:
            return jsonify({"error": "Gmail integration not configured"}), 501
        try:
            job = await email_job_repo.get_job(job_id)
            if not job or job.user_id != g.user_id:
                return jsonify({"error": "Job not found"}), 404
            if job.status != "running":
                return jsonify({"error": f"Job is not running (status: {job.status})"}), 409
            await email_job_repo.update_job(job_id, {
                "status": "cancelled",
                "updated_at": datetime.now(timezone.utc),
            })
            logger.info(f"📧 Job {job_id[:8]} cancelled by user {g.user_id[:8]}")
            return jsonify({"status": "cancelled"}), 200
        except Exception as exc:
            logger.error(f"Error cancelling job {job_id}: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/disconnect", methods=["DELETE"])
    @auth_required
    async def gmail_disconnect():
        """Remove the Gmail credential (Google revoked only when no other credential of the account remains, §4.3).
        Opens the mailbox's 24-hour deletion window first (`decisions/disconnect_purge_24h.md`): from now on the index
        is not read, and it is deleted when the window ends unless the same account reconnects."""
        if not oauth_credentials_port or connectors is None or credential_revocation is None:
            return jsonify({"error": "Gmail integration not configured"}), 501
        try:
            creds = await _credential(g.user_id, GMAIL)
            if not creds:
                return jsonify({"error": "Gmail not connected"}), 404

            # A deliberate disconnect is not a loss (R1, F1): marked before the credential goes, so no sweep in
            # between reads a past connection without a credential and no mark; a failed mark deletes nothing.
            if reconnect is not None:
                await reconnect.mark_disconnected(g.user_id, Integration.MAIL)

            # Before the credential goes: a failed open deletes nothing and keeps the connection.
            if indexed_email_repo is not None:
                await indexed_email_repo.open_purge_window(
                    g.user_id, GMAIL_INDEX_PROVIDER, PurgeCause.DISCONNECTED, datetime.now(timezone.utc),
                    mailbox=creds.account.label, account=creds.account.subject)

            await _remove_all(g.user_id, GMAIL)

            logger.info(f"🔌 Gmail disconnected for user={g.user_id[:8]} (index deleted in 24 h unless reconnected)")
            return jsonify({"success": True}), 200
        except Exception as exc:
            logger.error(f"Error disconnecting Gmail: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/auto-index", methods=["GET"])
    @auth_required
    async def gmail_auto_index_get():
        """Return current auto-index schedule settings for the authenticated user."""
        try:
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            return jsonify({
                "enabled": user.config.gmail_auto_index,
                "hour": user.config.gmail_auto_index_hour,
            }), 200
        except Exception as exc:
            logger.error(f"Error fetching auto-index settings: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/auto-index", methods=["PUT"])
    @auth_required
    async def gmail_auto_index_set():
        """Update auto-index schedule. Body: {\"enabled\": bool, \"hour\": 0-23}"""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            enabled = body.get("enabled")
            hour = body.get("hour")

            if enabled is None or not isinstance(enabled, bool):
                return jsonify({"error": "enabled (bool) required"}), 400
            if hour is None or isinstance(hour, bool) or not isinstance(hour, int) or not (0 <= hour <= 23):
                return jsonify({"error": "hour must be integer 0-23"}), 400

            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404

            user.config.gmail_auto_index = enabled
            user.config.gmail_auto_index_hour = hour
            await user_repo.update_user_fields(user, ("config.gmail_auto_index", "config.gmail_auto_index_hour"))
            return jsonify({"enabled": enabled, "hour": hour}), 200
        except Exception as exc:
            logger.error(f"Error updating auto-index settings: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/daily-review", methods=["GET"])
    @auth_required
    async def gmail_daily_review_get():
        """Return current daily review schedule settings for the authenticated user."""
        try:
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            return jsonify({
                "enabled": user.config.gmail_daily_review,
                "hour": user.config.gmail_daily_review_hour,
            }), 200
        except Exception as exc:
            logger.error(f"Error fetching daily-review settings: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/daily-review", methods=["PUT"])
    @auth_required
    async def gmail_daily_review_set():
        """Update daily review schedule. Body: {\"enabled\": bool, \"hour\": 0-23}"""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            enabled = body.get("enabled")
            hour = body.get("hour")

            if enabled is None or not isinstance(enabled, bool):
                return jsonify({"error": "enabled (bool) required"}), 400
            if hour is None or isinstance(hour, bool) or not isinstance(hour, int) or not (0 <= hour <= 23):
                return jsonify({"error": "hour must be integer 0-23"}), 400

            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404

            user.config.gmail_daily_review = enabled
            user.config.gmail_daily_review_hour = hour
            await user_repo.update_user_fields(user, ("config.gmail_daily_review", "config.gmail_daily_review_hour"))
            return jsonify({"enabled": enabled, "hour": hour}), 200
        except Exception as exc:
            logger.error(f"Error updating daily-review settings: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # =========================================================================
    # Deep Research settings
    # =========================================================================

    @bp.route("/api/user/deep-research", methods=["GET"])
    @auth_required
    async def deep_research_get():
        """Return deep research settings for the authenticated user."""
        try:
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            return jsonify({
                "second_pass": user.config.deep_research_second_pass,
            }), 200
        except Exception as exc:
            logger.error(f"Error fetching deep-research settings: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/deep-research", methods=["PUT"])
    @auth_required
    async def deep_research_set():
        """Update deep research settings. Body: {\"second_pass\": bool}"""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            second_pass = body.get("second_pass")

            if second_pass is None or not isinstance(second_pass, bool):
                return jsonify({"error": "second_pass (bool) required"}), 400

            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404

            user.config.deep_research_second_pass = second_pass
            await user_repo.update_user_fields(user, ("config.deep_research_second_pass",))
            return jsonify({"second_pass": second_pass}), 200
        except Exception as exc:
            logger.error(f"Error updating deep-research settings: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # =========================================================================
    # Location at call start (NATIVE_CALL_APP_RFC §5.6)
    # =========================================================================

    @bp.route("/api/user/call-location", methods=["GET"])
    @auth_required
    async def call_location_get():
        """Return whether a plain Lelik call starts with the caller's position."""
        try:
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            return jsonify({"send_location_at_start": user.config.send_location_at_call_start}), 200
        except Exception as exc:
            logger.error(f"Error fetching call-location setting: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/call-location", methods=["PUT"])
    @auth_required
    async def call_location_set():
        """Update the switch. Body: {\"send_location_at_start\": bool}"""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            enabled = body.get("send_location_at_start")
            if not isinstance(enabled, bool):
                return jsonify({"error": "send_location_at_start (bool) required"}), 400

            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404

            user.config.send_location_at_call_start = enabled
            await user_repo.update_user_fields(user, ("config.send_location_at_call_start",))
            return jsonify({"send_location_at_start": enabled}), 200
        except Exception as exc:
            logger.error(f"Error updating call-location setting: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # =========================================================================
    # Interpreter default language pair
    # =========================================================================

    @bp.route("/api/user/interpreter-languages", methods=["GET"])
    @auth_required
    async def interpreter_languages_get():
        """Return the interpreter's default pair (null = unset) and the codes the pickers offer."""
        try:
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            return jsonify({"my_language": user.config.interpreter_my_language,
                            "target_language": user.config.interpreter_target_language,
                            "languages": list(LANGUAGE_NAMES)}), 200
        except Exception as exc:
            logger.error(f"Error fetching interpreter languages: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/user/interpreter-languages", methods=["PUT"])
    @auth_required
    async def interpreter_languages_set():
        """Set the pair. Body: {"my_language": code | null, "target_language": code | null}; null clears."""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            if "my_language" not in body or "target_language" not in body:
                return jsonify({"error": "my_language and target_language required"}), 400
            mine, target = body["my_language"], body["target_language"]
            for value in (mine, target):
                if value is not None and not (isinstance(value, str) and value in LANGUAGE_NAMES):
                    return jsonify({"error": "my_language and target_language must be a supported language code or null"}), 400

            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            user.config.interpreter_my_language = mine
            user.config.interpreter_target_language = target
            await user_repo.update_user_fields(
                user, ("config.interpreter_my_language", "config.interpreter_target_language"))
            return jsonify({"my_language": mine, "target_language": target}), 200
        except Exception as exc:
            logger.error(f"Error updating interpreter languages: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # =========================================================================
    # Tasks integration endpoints
    # =========================================================================

    @bp.route("/api/tasks/status", methods=["GET"])
    @auth_required
    async def tasks_status():
        """Return task list connection state for the authenticated user."""
        if not oauth_credentials_port or connectors is None:
            return jsonify({"connected": False}), 200
        try:
            creds = await _credential(g.user_id, GOOGLE_TASKS)
            if not creds:
                return jsonify({"connected": False}), 200
            return jsonify({
                "connected": True,
                "email_address": creds.account.label or None,
            }), 200
        except Exception as exc:
            logger.error(f"Error fetching Tasks status: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/tasks/disconnect", methods=["DELETE"])
    @auth_required
    async def tasks_disconnect():
        """Remove the Google Tasks credential (Google revoked only when no other credential of the account remains)."""
        if not oauth_credentials_port or connectors is None or credential_revocation is None:
            return jsonify({"error": "Tasks integration not configured"}), 501
        try:
            creds = await _credential(g.user_id, GOOGLE_TASKS)
            if not creds:
                return jsonify({"error": "Tasks not connected"}), 404
            await _remove_all(g.user_id, GOOGLE_TASKS)
            logger.info(f"🔌 Tasks disconnected for user={g.user_id[:8]}")
            return jsonify({"success": True}), 200
        except Exception as exc:
            logger.error(f"Error disconnecting Tasks: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # =========================================================================
    # User drive (USER_DRIVE_RFC §4.1)
    # =========================================================================

    def _iso(value: Optional[datetime]) -> Optional[str]:
        return value.isoformat() if value else None

    def _indexing_json(status: DriveIndexingStatus) -> dict:
        """The index block of the drive card (USER_DRIVE_INDEXING_RFC §6): an error is a category, never
        a raw message. `available` is false on a deployment with no drive queue (the first deploy pass),
        where turning search on would show "building" forever; `index_kept` gates the "search still answers" line
        and "search still answers" lines (§7.7)."""
        return {
            "enabled": status.enabled,
            "available": drive_task_queue is not None,
            "counters": dict(status.counters),
            "last_success_at": _iso(status.last_success_at),
            "last_error": status.last_error,
            "index_as_of": _iso(status.index_as_of),
            "index_full": status.index_full,
            "building": status.building,
            "awaiting_rebuild": status.awaiting_rebuild,   # D30: a v1 index waits for its v2 rebuild (XC-8)
            "access_lost_at": _iso(status.access_lost_at),
            "index_kept": status.index_kept(datetime.now(timezone.utc)),
            # Slice 2+4 (§6): readable chunks. Search v2 (§25.4.5): what this month's cap of each class has paid (the
            # initial build's dollars are its own line, XC-4) and the initial build's progress (the §24.7 page and
            # image counters are retired)
            "readable_chunks": status.readable_chunks,
            "model_usd_month": {cls: round(float(usd), 4) for cls, usd in status.usd_month.items()},
            "model_usd_caps": dict(status.usd_caps),
            "initial_build": {"spent_usd": round(status.initial_build_spent_usd, 4),
                              "allowance_usd": status.initial_build_allowance_usd,
                              "closed": status.initial_build_closed},
            # the files the index could not read: the owner's information, never the bot's (decisions/drive_unreadable_files_cabinet_only.md)
            "unreadable": {"files": [{"name": f.name, "reason": f.reason, "web_url": f.web_url}
                                     for f in status.unreadable],
                           "total": status.unreadable_total},
            # the scope change's progress (DRIVE_SCOPE_WALK_RFC §8): one line per drive in the Cabinet
            "scope_progress": {"removing": status.scope_removing, "removing_outside": status.scope_removing_outside,
                               "walking": status.scope_walking, "listed": status.scope_listed,
                               "blocked": status.scope_blocked},
        }

    async def _has_credential(connection: DriveConnection) -> bool:
        """The connection's grant is stored (plaintext keys only, never a decrypt, E28)."""
        if oauth_credentials_port is None:
            return True
        keys = await oauth_credentials_port.list_keys(connection.user_id, connection.kind)
        return any(key.credential_id == connection.credential_id for key in keys)

    def _transcribe_enabled(connection: Optional[DriveConnection]) -> bool:
        # The disclosure says "transcription on": true only when the kill switch is on too (the indexer's
        # DRIVE_TRANSCRIBE_ENABLED) and the connection's own switch is on (MULTI_DRIVE_RFC §4.4).
        return bool(drive_transcribe_switch_on and connection is not None and connection.transcribe_enabled)

    async def _false() -> bool:
        return False

    async def _mirror_root(user_id: str) -> bool:
        try:
            return (await drive_search_service.has_mirror_root(user_id)) is True
        except Exception as exc:
            logger.warning(f"Drive status: reading the transcript folder failed: {exc_brief(exc)}")
            return False

    async def _nudge(connection: DriveConnection) -> bool:
        """A `drive_sync` task for the connection under a toggle key (RFC Δ2), so the indexer acts without waiting for
        the scheduler round. False (logged) when no drive queue is wired or the enqueue failed."""
        if drive_task_queue is None:
            # main.py builds the scheduler fan-out only with a drive queue, so nothing picks this up.
            logger.warning("Drive change saved with no drive queue wired; no sync task will run until the drive "
                           "queue is configured (DRIVE_INDEXER_URL)")
            return False
        try:
            await drive_task_queue.enqueue_worker_task(
                DRIVE_SYNC_TASK, scope_payload(connection.scope), deadline_seconds=TICK_DEADLINE_S,
                dedup_key=toggle_task_key(connection.scope, datetime.now(timezone.utc)))
            return True
        except Exception as exc:
            # The change is saved; the scheduler fan-out reaches the connection within TICK_INTERVAL.
            logger.error(f"Drive change saved but the sync task was not queued: {exc}", exc_info=True)
            return False

    @bp.route("/api/drive/deep-research-copy", methods=["GET"])
    @auth_required
    async def drive_deep_research_copy_get():
        """Whether finished deep research reports are copied to the user's drive
        (decisions/deep_research_drive_copy.md)."""
        try:
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            return jsonify({"enabled": user.config.drive_copy_deep_research}), 200
        except Exception as exc:
            logger.error(f"Error fetching deep research drive copy setting: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/drive/deep-research-copy", methods=["PUT"])
    @auth_required
    async def drive_deep_research_copy_set():
        """Turn the deep research drive copy on or off. Body: {"enabled": bool}.

        The toggle is the user's explicit consent to the copy; it is read uncached at each delivery, so
        it applies from the next report. Turning it off leaves copies already made on the drive."""
        try:
            body, bad_body = await _json_object_body()
            if bad_body is not None:
                return bad_body
            enabled = body.get("enabled")
            if not isinstance(enabled, bool):
                return jsonify({"error": "enabled (bool) required"}), 400
            user = await user_repo.get_user(g.user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            user.config.drive_copy_deep_research = enabled
            await user_repo.update_user_fields(user, ("config.drive_copy_deep_research",))
        except Exception as exc:
            logger.error(f"Error updating deep research drive copy setting: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500
        logger.info(f"📁 Deep research drive copy {'on' if enabled else 'off'} for user={g.user_id[:8]}")
        return jsonify({"enabled": enabled}), 200

    # ---- connection list and per-connection settings (MULTI_DRIVE_RFC §11.7-§11.9) ------------------------------
    # Every route below sits behind `auth_required` and acts only on the caller's own connections: a connection id
    # of another user (or an unknown / disconnected one) answers 404, as the user's own lookup finds nothing.

    def drive_route(handler):
        """Map the drive services' refusals to the Cabinet's answers: a rule's line → 400 `{error: line}`, a missing
        connection → 404, anything else → 500 (logged)."""
        @wraps(handler)
        async def wrapper(*args, **kwargs):
            if drive_connections is None:
                return jsonify({"error": "Drive integration not configured"}), 501
            try:
                return await handler(*args, **kwargs)
            except DriveSettingRefused as refused:
                return jsonify({"error": refused.line}), 400
            except DriveNotConnectedError:
                return jsonify({"error": "Drive not connected"}), 404
            except DriveItemNotFoundError:
                return jsonify({"error": "Folder not found"}), 404
            except Exception as exc:
                logger.error(f"Error in drive route {handler.__name__}: {exc}", exc_info=True)
                return jsonify({"error": "Internal server error"}), 500
        return wrapper

    async def _own_connection(user_id: str, connection_id: str) -> DriveConnection:
        """The caller's live connection `connection_id`; DriveNotConnectedError for an unknown, another user's or
        DISCONNECTED one (the lookup is scoped by the caller's user id)."""
        connection = await drive_connections.get(user_id, connection_id)
        if connection is None or connection.state is ConnectionState.DISCONNECTED:
            raise DriveNotConnectedError("The drive connection is absent")
        return connection

    async def _new_scope_roots(service: UserDriveService, handle: Any, connection: DriveConnection,
                               ids: list) -> list:
        """The requested folders the saved scope does not already cover, without those inside another requested one:
        the roots whose files would newly enter the index. A folder the drive no longer has is not new."""
        memo: dict = {}
        saved = list(connection.scope_folder_ids)
        chains: dict = {}
        for i in ids:
            try:
                chains[i] = await service.ancestry(handle, i, memo=memo)
            except DriveItemNotFoundError:
                continue
        fresh = [i for i, chain in chains.items() if not any(chain.contains(old) for old in saved)]
        return [i for i in fresh if not any(chains[i].contains(other) for other in fresh if other != i)]

    async def _json_body() -> dict:
        body = await request.get_json(force=True, silent=True)
        return body if isinstance(body, dict) else {}

    async def _item_path(connection: DriveConnection, item_id: str) -> str:
        """An item's connection-relative path for the pickers' display; "" when unreadable (best effort)."""
        if user_drive_service is None:
            return ""
        try:
            return (await user_drive_service.get_item(connection.handle, item_id)).path
        except Exception as exc:
            logger.warning(f"Drive card: reading a folder path failed: {exc_brief(exc)}")
            return ""

    async def _scope_folder_json(connection: DriveConnection, folder: str) -> dict:
        """A saved scope folder for the Cabinet: id and path; `missing: true` (key only then) when the drive no longer has
        it (DRIVE_SCOPE_WALK_RFC W21); path "" when unreadable for another reason."""
        if user_drive_service is None:
            return {"id": folder, "path": ""}
        try:
            return {"id": folder, "path": (await user_drive_service.get_item(connection.handle, folder)).path}
        except DriveItemNotFoundError:
            return {"id": folder, "path": "", "missing": True}
        except Exception as exc:
            logger.warning(f"Drive card: reading a folder path failed: {exc_brief(exc)}")
            return {"id": folder, "path": ""}

    async def _write_folder_json(connection: DriveConnection) -> Optional[dict]:
        if connection.write_folder_id is None:
            return None
        if connection.write_folder_id == ROOT_FOLDER:
            return {"id": ROOT_FOLDER, "path": ""}
        return {"id": connection.write_folder_id, "path": await _item_path(connection, connection.write_folder_id)}

    async def _connector_access_json(connection: DriveConnection) -> dict:
        """The connector access as the Cabinet shows it (DRIVE_MCP_CONNECTOR_RFC §7.6): `mode` nothing | whole |
        folders, and each folder with its path (best effort)."""
        access = connection.connector_access
        if access is None:
            return {"mode": "nothing", "folders": []}
        if access.whole:
            return {"mode": "whole", "folders": []}
        paths = await asyncio.gather(*(_item_path(connection, folder) for folder in access.folder_ids))
        return {"mode": "folders", "folders": [{"id": folder, "path": path}
                                               for folder, path in zip(access.folder_ids, paths)]}

    async def _account_label(connection: DriveConnection) -> str:
        """The grant's account label (one decrypt per row), best effort."""
        if oauth_credentials_port is None:
            return ""
        try:
            credential = await oauth_credentials_port.get(connection.user_id, connection.credential_id)
            return credential.account.label if credential is not None else ""
        except Exception as exc:
            logger.warning(f"Drive card: reading the account label failed: {exc_brief(exc)}")
            return ""

    async def _empty_scope_meaning(connection: DriveConnection) -> Optional[str]:
        """What a connection with no folders chosen sees, by its drive's `feed_scope`: "area" (the area root, e.g. an
        App Folder) or "nothing" (an account-wide drive). None when the capabilities cannot be read (best effort)."""
        if user_drive_service is None:
            return None
        try:
            capabilities = (await user_drive_service.access(connection.handle))[1]
        except Exception as exc:
            logger.warning(f"Drive card: reading the drive capabilities failed: {exc_brief(exc)}")
            return None
        return "area" if capabilities.feed_scope is FeedScope.AREA else "nothing"

    async def _indexing_block(connection: DriveConnection) -> Optional[dict]:
        """The row's indexing block; None when there is no search service or the read fails (the list must not depend
        on the index read)."""
        if drive_search_service is None:
            return None
        try:
            status = await drive_search_service.indexing_status(connection.user_id,
                                                                connection_id=connection.connection_id)
            return _indexing_json(status)
        except Exception as exc:
            logger.error(f"Error fetching drive indexing status: {exc}", exc_info=True)
            return None

    async def _connection_row(connection: DriveConnection, primary_id: Optional[str], note: str) -> dict:
        # the row's parts are independent reads (Firestore, the drive, KMS): run them together; a part that used to
        # raise still raises (plain gather re-raises the first error), a best-effort part still catches its own
        (grant_present, account_label, write_folder, empty_means, scope_folders, connector_access,
         indexing) = await asyncio.gather(
            _has_credential(connection),
            _account_label(connection),
            _write_folder_json(connection),
            _empty_scope_meaning(connection),
            asyncio.gather(*(_scope_folder_json(connection, folder) for folder in connection.scope_folder_ids)),
            _connector_access_json(connection),
            _indexing_block(connection),
        )
        needs_reconnect = connection.state is ConnectionState.NEEDS_RECONNECT or not grant_present
        row = {
            "connection_id": connection.connection_id,
            "mount_name": connection.mount_name,
            "kind": connection.kind,
            "provider_label": connectors.get(connection.kind).label if connectors is not None else "",
            "account_label": account_label,
            "state": connection.state.value,
            "primary": connection.connection_id == primary_id,
            "write_folder": write_folder,
            "scope": {"whole_drive": connection.scope_whole_drive,
                      "empty_means": empty_means,
                      "folders": list(scope_folders)},
            "connector_access": connector_access,
            "searched_by_default": connection.searched_by_default,
            "indexing_enabled": connection.indexing_enabled,
            "transcribe_enabled": _transcribe_enabled(connection),
            "note": note,
            "indexing": indexing,
            "reconnect": {"credential_id": connection.credential_id} if needs_reconnect else None,
        }
        if connection.purge is not None:   # a lost grant: the drive's data waits for its deletion
            row["deletion"] = _deletion_json(connection.purge)
        return row

    async def _drive_notes_for(user_id: str) -> dict:
        if drive_notes is None:
            return {}
        try:
            return await drive_notes.drive_note_texts(user_id)
        except Exception as exc:
            logger.warning(f"Drive card: reading the drive notes failed: {exc_brief(exc)}")
            return {}

    @bp.route("/api/drive/connections", methods=["GET"])
    @auth_required
    @drive_route
    async def drive_connections_list():
        """The drive card: one row per live connection, the default name "Add a drive" prefills, the primary's id.
        A row whose grant is rejected or gone carries its own `reconnect` (and, inside its deletion window, `deletion`);
        there is no drive-level reconnect flag. `pending_deletion` lists the disconnected drives inside theirs."""
        user_id = g.user_id
        # the independent reads run together; the rows follow once the list, the primary and the notes are known
        live, primary, notes, default_name, mirror_root = await asyncio.gather(
            drive_connections.list_for_user(user_id),
            drive_connections.primary(user_id),
            _drive_notes_for(user_id),
            drive_connections.default_name(user_id),
            _mirror_root(user_id) if drive_search_service is not None else _false(),
        )
        primary_id = primary.connection_id if primary is not None else None
        rows = await asyncio.gather(*(_connection_row(c, primary_id, notes.get(c.connection_id, "")) for c in live))
        body: dict = {
            "connections": list(rows),
            "default_name": default_name,
            "primary_connection_id": primary_id,
            "mirror_root": mirror_root,
        }
        # disconnected drives whose data waits for its deletion (decisions/disconnect_purge_24h.md): a reconnect of
        # the same drive within the window keeps it
        pending = [c for c in await drive_connections.list_for_user(user_id, include_disconnected=True)
                   if c.state is ConnectionState.DISCONNECTED and c.purge is not None]
        if pending:
            body["pending_deletion"] = [
                {"connection_id": c.connection_id, "mount_name": c.mount_name, "kind": c.kind,
                 "provider_label": connectors.get(c.kind).label if connectors is not None else "",
                 "deletion": _deletion_json(c.purge)} for c in pending]
        return jsonify(body), 200

    @bp.route("/api/drive/connections/<connection_id>/name", methods=["PUT"])
    @auth_required
    @drive_route
    async def drive_connection_rename(connection_id: str):
        """Rename a drive. Body: {"name": str}. A refused name → 400 `{error}`; a valid one → `{name, warning}`."""
        name = (await _json_body()).get("name")
        if not isinstance(name, str):
            return jsonify({"error": "name (string) required"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        top: list = []
        primary = await drive_connections.primary(g.user_id)
        if primary is not None and user_drive_service is not None:
            try:
                top = await user_drive_service.top_folder_names(primary.handle)
            except Exception as exc:
                logger.warning(f"Drive rename: reading the primary's folders failed: {exc_brief(exc)}")
        check = await drive_connections.rename(g.user_id, connection.connection_id, name, primary_top_folders=top)
        if not check.ok:
            return jsonify({"error": check.error}), 400
        return jsonify({"name": check.name, "warning": check.warning}), 200

    @bp.route("/api/drive/connections/<connection_id>/scope", methods=["PUT"])
    @auth_required
    @drive_route
    async def drive_connection_scope(connection_id: str):
        """Set the indexed scope. Body: {"whole_drive": bool, "folder_ids": [str]}. The chains of the write folder and
        of each selected folder are read first (the service makes no provider call); the change nudges the indexer."""
        body = await _json_body()
        whole, ids = body.get("whole_drive"), body.get("folder_ids", [])
        if not isinstance(whole, bool) or not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids):
            return jsonify({"error": "whole_drive (bool) and folder_ids (list of ids) required"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        if user_drive_service is None:
            return jsonify({"error": "Drive integration not configured"}), 501
        handle = connection.handle
        capabilities = (await user_drive_service.access(handle))[1]
        memo: dict = {}
        write = connection.write_folder_id
        write_ancestry = (await user_drive_service.ancestry(handle, write, memo=memo)
                          if write not in (None, ROOT_FOLDER) else None)
        ancestries: dict = {}
        for i in dict.fromkeys(ids):
            try:
                ancestries[i] = await user_drive_service.ancestry(handle, i, memo=memo)
            except DriveItemNotFoundError:
                if i not in connection.scope_folder_ids:
                    raise
                # a saved folder the drive no longer has stays savable so it can be removed (W21)
                ancestries[i] = Ancestry(ids=(i,), reached_root=False)
        connector = connection.connector_access
        connector_ids = connector.folder_ids if connector is not None else ()
        connector_ancestries = {i: await user_drive_service.ancestry(handle, i, memo=memo) for i in connector_ids}
        stored = await drive_connections.set_scope(
            g.user_id, connection.connection_id, folder_ids=ids, whole_drive=whole, capabilities=capabilities,
            write_folder_ancestry=write_ancestry, folder_ancestries=ancestries,
            connector_ancestries=connector_ancestries)
        queued = await _nudge(stored)
        return jsonify({"whole_drive": stored.scope_whole_drive, "folder_ids": list(stored.scope_folder_ids),
                        "queued": queued}), 200

    @bp.route("/api/drive/connections/<connection_id>/scope/preview", methods=["POST"])
    @auth_required
    @drive_route
    async def drive_connection_scope_preview(connection_id: str):
        """What saving this scope would newly bring into the index, counted before the owner commits (nothing is
        written). Same body as PUT /scope. Only what the saved scope does not already cover counts: `{"new": false}`
        when nothing is new, else `{"new": true, "files": {documents, images, recordings, other}, "total", "folders",
        "capped", "large"}`. Folders the walk skips as the indexer does (dot names, generated, repository) are not read."""
        body = await _json_body()
        whole, ids = body.get("whole_drive"), body.get("folder_ids", [])
        if not isinstance(whole, bool) or not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids):
            return jsonify({"error": "whole_drive (bool) and folder_ids (list of ids) required"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        if user_drive_service is None:
            return jsonify({"error": "Drive integration not configured"}), 501
        handle = connection.handle
        if whole:
            roots = [] if connection.scope_whole_drive else [(await user_drive_service.access(handle))[0].root_item_id]
        else:
            roots = await _new_scope_roots(user_drive_service, handle, connection, list(dict.fromkeys(ids)))
        if not roots:
            return jsonify({"new": False}), 200
        preview = await user_drive_service.scope_preview(handle, roots)
        return jsonify({"new": True,
                        "files": {"documents": preview.counts.get(PreviewBucket.DOCUMENT, 0),
                                  "images": preview.counts.get(PreviewBucket.IMAGE, 0),
                                  "recordings": preview.counts.get(PreviewBucket.RECORDING, 0),
                                  "other": preview.counts.get(PreviewBucket.OTHER, 0)},
                        "total": preview.total, "folders": preview.folders,
                        "capped": preview.capped, "large": preview.large}), 200

    @bp.route("/api/drive/connections/<connection_id>/connector-access", methods=["PUT"])
    @auth_required
    @drive_route
    async def drive_connection_connector_access(connection_id: str):
        """Set what the drive MCP connector reads on this drive (DRIVE_MCP_CONNECTOR_RFC §7.6). Body: {"mode":
        "nothing" | "whole" | "folders", "folder_ids": [str] (folders only, non-empty)}. A folder outside the scope or
        the drive's root → 400 with its line. The index is unaffected: no nudge."""
        body = await _json_body()
        mode, ids = body.get("mode"), body.get("folder_ids", [])
        valid_ids = isinstance(ids, list) and all(isinstance(i, str) and i for i in ids)
        if mode not in ("nothing", "whole", "folders") or not valid_ids or (mode == "folders") != bool(ids):
            return jsonify({"error": "mode (nothing, whole or folders) and, for folders, folder_ids (list of ids) "
                                     "required"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        if user_drive_service is None:
            return jsonify({"error": "Drive integration not configured"}), 501
        handle = connection.handle
        access, capabilities = await user_drive_service.access(handle)
        memo: dict = {}
        ancestries = {i: await user_drive_service.ancestry(handle, i, memo=memo) for i in dict.fromkeys(ids)}
        chosen = (None if mode == "nothing" else ConnectorAccess.whole_drive() if mode == "whole"
                  else ConnectorAccess.folders(ids))
        stored = await drive_connections.set_connector_access(
            g.user_id, connection.connection_id, chosen, capabilities=capabilities,
            root_item_id=access.root_item_id, folder_ancestries=ancestries)
        return jsonify({"connector_access": await _connector_access_json(stored)}), 200

    @bp.route("/api/drive/connections/<connection_id>/write-folder", methods=["PUT"])
    @auth_required
    @drive_route
    async def drive_connection_write_folder(connection_id: str):
        """Set the write folder. Body: {"folder_id": id | "" (the drive's root) | null (read-only)}."""
        body = await _json_body()
        if "folder_id" not in body or not (body["folder_id"] is None or isinstance(body["folder_id"], str)):
            return jsonify({"error": "folder_id (string or null) required"}), 400
        folder_id = body["folder_id"]
        connection = await _own_connection(g.user_id, connection_id)
        if user_drive_service is None:
            return jsonify({"error": "Drive integration not configured"}), 501
        capabilities = (await user_drive_service.access(connection.handle))[1]
        ancestry = (await user_drive_service.ancestry(connection.handle, folder_id)
                    if folder_id not in (None, ROOT_FOLDER) else None)
        stored = await drive_connections.set_write_folder(g.user_id, connection.connection_id, folder_id,
                                                          capabilities=capabilities, ancestry=ancestry)
        return jsonify({"write_folder": await _write_folder_json(stored)}), 200

    @bp.route("/api/drive/connections/<connection_id>/searched-by-default", methods=["PUT"])
    @auth_required
    @drive_route
    async def drive_connection_searched_by_default(connection_id: str):
        """Whether an unnamed search reads this drive. Body: {"enabled": bool}."""
        enabled = (await _json_body()).get("enabled")
        if not isinstance(enabled, bool):
            return jsonify({"error": "enabled (bool) required"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        stored = await drive_connections.set_searched_by_default(g.user_id, connection.connection_id, enabled)
        return jsonify({"enabled": stored.searched_by_default}), 200

    @bp.route("/api/drive/connections/<connection_id>/indexing", methods=["PUT"])
    @auth_required
    @drive_route
    async def drive_connection_indexing(connection_id: str):
        """Turn indexing (search over the drive) on or off for one connection. Body: {"enabled": bool}.

        Off purges the connection's index (an explicit request, §6); search reads the switch uncached, so the index is
        hidden at once. With a drive queue wired, a `drive_sync` task for the connection is enqueued under a toggle key
        (RFC Δ2): the tick's gate purges or starts onboarding without waiting for the next scheduler round. With no
        queue the switch is saved, a WARNING is logged and nothing runs (`queued` false)."""
        enabled = (await _json_body()).get("enabled")
        if not isinstance(enabled, bool):
            return jsonify({"error": "enabled (bool) required"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        stored = await drive_connections.set_indexing(g.user_id, connection.connection_id, enabled)
        queued = await _nudge(stored)
        logger.info(f"🗂️ Drive indexing {'on' if enabled else 'off'} for user={g.user_id[:8]} "
                    f"connection={connection.connection_id[:8]} (queued={queued})")
        return jsonify({"enabled": enabled, "queued": queued}), 200

    @bp.route("/api/drive/primary", methods=["PUT"])
    @auth_required
    @drive_route
    async def drive_primary_set():
        """Make a connection the primary. Body: {"connection_id": str}."""
        connection_id = (await _json_body()).get("connection_id")
        if not isinstance(connection_id, str) or not connection_id:
            return jsonify({"error": "connection_id (string) required"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        await drive_connections.set_primary(g.user_id, connection.connection_id)
        return jsonify({"primary_connection_id": connection.connection_id}), 200

    @bp.route("/api/drive/connections/<connection_id>/folders", methods=["GET"])
    @auth_required
    @drive_route
    async def drive_connection_folders(connection_id: str):
        """The folder picker: the folder children of `?parent=<item id>` -> {"folders": [...]}. Without `?parent` (the
        root) the body also carries `"outer"`: the folders outside the drive's root (tops of shared chains, shared-drive
        roots), `[]` for a drive with one area."""
        connection = await _own_connection(g.user_id, connection_id)
        if user_drive_service is None:
            return jsonify({"error": "Drive integration not configured"}), 501
        parent = request.args.get("parent") or None
        folders = await user_drive_service.picker_folders(connection.handle, parent)
        body: Dict[str, Any] = {"folders": [{"id": f.item_id, "name": f.name, "path": f.path} for f in folders]}
        if parent is None:
            outer = await user_drive_service.picker_outer_folders(connection.handle)
            body["outer"] = [{"id": f.item_id, "name": f.name, "path": f.path} for f in outer]
        return jsonify(body), 200

    @bp.route("/api/drive/connections/<connection_id>", methods=["DELETE"])
    @auth_required
    @drive_route
    async def drive_connection_disconnect(connection_id: str):
        """Disconnect one drive (MULTI_DRIVE_RFC §4.3, §4.4, D9, I2). Body (optional): {"heir_id": str}, the connection
        that becomes the primary when this one was. `DriveDisconnectService` ends it, archives its notes, removes its
        grant under the revoke rule, drops the caches and queues the purge; a bad heir → 400 with the line, nothing
        written. A disconnect that leaves no primary turns the deep research copy off."""
        if drive_disconnect is None:
            return jsonify({"error": "Drive integration not configured"}), 501
        heir = (await _json_body()).get("heir_id")
        if heir is not None and not isinstance(heir, str):
            return jsonify({"error": "heir_id must be a string"}), 400
        connection = await _own_connection(g.user_id, connection_id)
        await drive_disconnect.disconnect(g.user_id, connection.connection_id, heir_id=heir or None)
        logger.info(f"🔌 Drive disconnected for user={g.user_id[:8]} connection={connection.connection_id[:8]}")
        # The deep research copy needs a drive: a disconnect that leaves no primary turns it off, so the switch the
        # Cabinet hides while no drive is linked is never left on (owner, 2026-10-14). Best effort: the disconnect
        # already happened.
        try:
            if await drive_connections.primary(g.user_id) is None:
                user = await user_repo.get_user(g.user_id)
                if user and user.config.drive_copy_deep_research:
                    user.config.drive_copy_deep_research = False
                    await user_repo.update_user_fields(user, ("config.drive_copy_deep_research",))
                    logger.info(f"📁 Deep research drive copy turned off by the disconnect for user={g.user_id[:8]}")
        except Exception as exc:
            logger.error(f"Error turning the deep research drive copy off on disconnect: {exc}", exc_info=True)
        return jsonify({"success": True}), 200

    # =========================================================================
    # Microsoft To Do task endpoints
    # =========================================================================

    @bp.route("/api/tasks/microsoft/status", methods=["GET"])
    @auth_required
    async def ms_tasks_status():
        """Return MS To Do connection state and active subscriptions."""
        if not task_setup:
            return jsonify({"connected": False}), 200
        try:
            status = await task_setup.get_status(g.user_id)
            if reconnect is not None and not status.get("connected"):
                status["reconnect_needed"] = await _reconnect_needed(g.user_id, Integration.TASKS)
            return jsonify(status), 200
        except Exception as exc:
            logger.error(f"Error fetching MS Tasks status: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/tasks/microsoft/reindex", methods=["POST"])
    @auth_required
    async def ms_tasks_reindex():
        """Trigger full re-index of all MS To Do task lists."""
        if not task_setup:
            return jsonify({"error": "MS Tasks integration not configured"}), 501
        try:
            await task_setup.reindex_all(g.user_id)
            return jsonify({"status": "ok"}), 200
        except Exception as exc:
            logger.error(f"Error triggering MS Tasks reindex: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/tasks/microsoft/lists", methods=["GET"])
    @auth_required
    async def ms_tasks_lists():
        """Return all MS To Do task lists for the authenticated user."""
        if not tasks_provider:
            return jsonify({"error": "MS Tasks integration not configured"}), 501
        try:
            lists = await tasks_provider.list_task_lists(g.user_id)
            return jsonify({"lists": [{"id": tl.list_id, "name": tl.name} for tl in lists]}), 200
        except Exception as exc:
            logger.error(f"Error fetching MS task lists: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/tasks/microsoft/disconnect", methods=["DELETE"])
    @auth_required
    async def ms_tasks_disconnect():
        """Disconnect MS To Do: delete subscriptions, revoke token, clear index."""
        if not task_setup:
            return jsonify({"error": "MS Tasks integration not configured"}), 501
        try:
            await task_setup.disconnect(g.user_id)
            logger.info(f"🔌 MS Tasks disconnected for user={g.user_id[:8]}")
            return jsonify({"success": True}), 200
        except Exception as exc:
            logger.error(f"Error disconnecting MS Tasks: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    @bp.route("/api/gmail/data", methods=["DELETE"])
    @auth_required
    async def gmail_delete_data():
        """Delete everything derived from the mailbox: mail documents, indexing jobs, reader pages, indexing state
        (`purge_windows.purge_mailbox`). Irreversible — requires re-indexing. Without `purge_windows`, mail documents only."""
        if not indexed_email_repo:
            return jsonify({"error": "Gmail integration not configured"}), 501
        try:
            if purge_windows is not None:
                await purge_windows.purge_mailbox(g.user_id)
            else:
                await indexed_email_repo.delete_by_user(g.user_id)
            logger.info(f"🗑️ Gmail indexed data deleted for user={g.user_id[:8]}")
            return jsonify({"success": True}), 200
        except Exception as exc:
            logger.error(f"Error deleting Gmail data: {exc}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    register_external_worker_routes(bp, auth_required, external_tasks, mcp_authorization)
    register_memory_inbox_routes(bp, auth_required, facts_unlock_required, memory_inbox, user_repo, mcp_authorization)
    register_owner_inbox_routes(bp, auth_required, facts_unlock_required, owner_inbox)
    register_inbox_connections_routes(bp, auth_required, facts_unlock_required, mcp_authorization, language_service,
                                      localization, inbox_keys)
    register_voice_note_settings_routes(bp, auth_required, voice_note_settings)
    register_consent_routes(bp, auth_required, user_repo,
                            lambda: connectors.specs().values() if connectors is not None else ())
    register_admin_routes(bp, owner_only, config_admin, provider_catalogue)
    return bp
