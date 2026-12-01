"""
HTTP Mode Adapter
Enterprise-level implementation using platform-agnostic ConversationHandler
Implements Slack Events API with async queue processing via Cloud Tasks
"""
import asyncio
import hashlib
import json
import time
import weakref
from typing import Optional, Dict, Any, Callable, Tuple
from slack_bolt.async_app import AsyncApp
from quart import Blueprint, request, jsonify

from .base import SlackAdapter
from .command_route import SlackCommandRoute
from .interactivity_route import SlackInteractivityRoute
from .request_body import BodyTooLarge, read_capped_body
from .response_channel import SlackResponseChannel
from .signature import verify_slack_signature
from ...domain.cloud_task_delivery import RETRY_COUNT_HEADER
from ...domain.chat_text import unwrapped
from ...domain.language import LanguageCode
from ...domain.messaging import MessageContext, FileAttachment, session_id_for
from ...domain.ui_messages import UIMessage
from ...domain.prompt import ANONYMOUS_ACCOUNT_ID  # SESSION_26
from ...ports.task_queue import TaskQueue
from ...ports.conversation_handler_port import ConversationHandlerPort
from ...ports.platform_auth_port import PlatformAuthPort
from ...ports.session_store import SessionStore
from ...ports.language_service_port import LanguageServicePort
from ...ports.localization_port import LocalizationPort
from ...utils.logger import logger
from ...utils.telemetry import (
    start_span,
    build_trace_id,
    set_request_context,
    inject_trace_headers,
    extract_context,
    get_trace_ids
)
from ...utils.logging_context import set_log_context


BUSY_WAIT_S = 100  # in-process wait for the session lock; above the 90 s long-turn mark that releases it
BUSY_REQUEUE_DELAY_S = 15
# 12 x 15 s of delay, plus BUSY_WAIT_S in-process per step: ~23 min of patience in all, each step holding a request slot
BUSY_MAX_REQUEUES = 12
# Residuals: a third+ message behind two long turns can exhaust the re-queues and gets the notice;
# repeated failed re-queues during a Cloud Tasks outage lose the message (ERROR log); if every in-process
# create retry fails but the task WAS created, the original's Cloud Tasks retry finds the lock free and runs
# the turn while the re-queued copy also runs (duplicate turn).
BUSY_CREATE_BACKOFF_S = (0.5, 1.0, 2.0)


def _task_name(event_id: Optional[str], requeues: int = 0) -> Optional[str]:
    if not event_id:
        return None
    base = f"slack-{hashlib.sha256(event_id.encode()).hexdigest()[:32]}"
    return f"{base}-r{requeues}" if requeues else base


def _retry_count(headers: Dict[str, Any]) -> int:
    for key, value in (headers or {}).items():
        if key.lower() == RETRY_COUNT_HEADER.lower():
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0
    return 0


def _reply_to_metadata(event: Dict[str, Any]) -> Dict[str, str]:
    """`reply_to_message_id` for an event inside a thread: the thread's parent (`thread_ts`). A top-level message has no
    `thread_ts`, and a parent's own `ts` is not a reply to anything; both give no key."""
    parent = event.get("thread_ts")
    if parent and parent != event.get("ts"):
        return {"reply_to_message_id": str(parent)}
    return {}


class HTTPModeAdapter(SlackAdapter):
    """
    HTTP Events API adapter for Slack integration.
    Stateless, suitable for Cloud Run scale-to-zero deployment.

    Translates Slack events into platform-agnostic MessageContext and
    delegates processing to ConversationHandler.
    """

    # Set by __init__; read (fresh) only for a rejected sender in a project channel.
    _channel_bindings: Optional[Any] = None

    def __init__(
        self,
        app: AsyncApp,
        config: dict,
        task_service: TaskQueue,
        session_store: SessionStore,
        conversation_handler: ConversationHandlerPort,
        iam_service: PlatformAuthPort,
        audio_service: Optional[Any] = None,
        language_service: Optional[LanguageServicePort] = None,
        localization: Optional[LocalizationPort] = None,
        worker_queue: Optional[TaskQueue] = None,
        channel_bindings: Optional[Any] = None,
    ):
        super().__init__(
            app,
            config,
            conversation_handler=conversation_handler,
            iam_service=iam_service,
            audio_service=audio_service,
        )

        signing_secret = config.get("SLACK_SIGNING_SECRET")
        if not signing_secret:
            raise ValueError("SLACK_SIGNING_SECRET is required for HTTP Mode")
        self.slack_signing_secret: str = signing_secret
        self.slack_bot_token: str = config.get("SLACK_BOT_TOKEN") or ""
        self.task_service = task_service
        self.session_store = session_store
        self._language_service = language_service
        # Read (fresh, `get_fresh`) only to keep a rejected sender silent in a project channel (PROJECT_CHANNELS_RFC §5.1).
        self._channel_bindings = channel_bindings
        self._localization = localization
        self._session_locks: weakref.WeakValueDictionary = weakref.WeakValueDictionary()
        # Button presses are queued as `/worker` tasks on the main task queue (not the Slack events queue).
        self._interactivity = SlackInteractivityRoute(self.slack_signing_secret, worker_queue)
        # Slash commands are queued on the Slack events queue, like events.
        self._commands = SlackCommandRoute(self.slack_signing_secret, task_service)

        # ✅ Create Blueprint instead of Quart app
        self.blueprint = Blueprint('slack', __name__)
        self._setup_routes()

        logger.info("🌐 HTTP Mode adapter initialized (Multi-Tenant)")

    async def _resolve_language(self, user_id: str):
        """Return the UI language of a user; the response language comes only from the USER override."""
        from ...domain.language import LanguageCode
        if self._language_service:
            return await self._language_service.resolve_ui_language(user_id)
        return LanguageCode.UK

    def _translate_files(self, slack_files: list) -> list:
        attachments = []
        for f in slack_files:
            url = f.get("url_private") or f.get("url_private_download")
            if not url:
                logger.warning(f"⚠️ Skipping file without URL: {f.get('name', 'unknown')}")
                continue

            # Slack names voice memos `audio_message.*` and marks them `slack_audio`.
            # Both are Slack-generated; the mimetype is not a reliable marker (voice
            # memos have been observed as both audio/mp4 and video/mp4).
            name = f.get("name", "unknown")
            is_voice = f.get("subtype") == "slack_audio" or name.startswith("audio_message.")

            attachments.append(FileAttachment(
                url=url,
                mime_type=f.get("mimetype", "application/octet-stream"),
                filename=name,
                size_bytes=f.get("size"),
                is_voice_message=is_voice,
            ))
        return attachments

    def _setup_routes(self) -> None:
        @self.blueprint.route("/events", methods=["POST"])
        async def slack_events():
            return await self._handle_slack_event()

        @self.blueprint.route("/interactivity", methods=["POST"])
        async def slack_interactivity():
            try:
                body = await read_capped_body(request)  # raw body: the signature is checked on these bytes
            except BodyTooLarge as exc:
                logger.warning(f"⚠️ Slack interactivity body refused: {exc}")
                return jsonify({"error": "Payload too large"}), 413
            result, status = await self._interactivity.handle(body, dict(request.headers))
            return jsonify(result), status

        @self.blueprint.route("/commands", methods=["POST"])
        async def slack_commands():
            try:
                body = await read_capped_body(request)  # raw body: the signature is checked on these bytes
            except BodyTooLarge as exc:
                logger.warning(f"⚠️ Slack command body refused: {exc}")
                return jsonify({"error": "Payload too large"}), 413
            text, status = await self._commands.handle(body, dict(request.headers))
            return text, status  # an empty body: Slack would show a JSON body as a message

    def get_blueprint(self):
        """Return blueprint for registration in main app."""
        return self.blueprint

    async def _handle_slack_event(self):
        """The order is the security: read the raw bytes (capped), verify the signature on them for EVERY request (Slack
        signs `url_verification` too), and only then parse. An unsigned body is never parsed, and a forged
        `url_verification` never gets its challenge echoed."""
        try:
            try:
                body = await read_capped_body(request)  # raw body: signature check needs bytes
            except BodyTooLarge as exc:
                logger.warning(f"⚠️ Slack event body refused: {exc}")
                return jsonify({"error": "Payload too large"}), 413
            headers = dict(request.headers)

            if not self._verify_signature(body, headers):
                logger.warning("⚠️ Invalid Slack signature")
                return jsonify({"error": "Invalid signature"}), 401

            try:
                event_data = json.loads(body)
            except ValueError:  # JSONDecodeError and UnicodeDecodeError
                event_data = None
            if not isinstance(event_data, dict):
                logger.warning("⚠️ Signed Slack event body is not a JSON object")
                return jsonify({"error": "Invalid payload"}), 400

            if event_data.get("type") == "url_verification":
                challenge = event_data.get("challenge", "")
                logger.info(f"✅ URL verification received, challenge: {str(challenge)[:16]}...")
                return challenge, 200, {"Content-Type": "text/plain"}

            event = event_data.get("event", {})
            event_id = event_data.get("event_id")
            event_type = event.get("type", "unknown")

            trace_id = build_trace_id(event_id)
            set_request_context(trace_id=trace_id, event_id=event_id)
            set_log_context(trace_id=trace_id, event_id=event_id)

            with start_span("slack.event.received", {
                "slack.event_id": event_id or "unknown",
                "slack.event_type": event_type,
                "slack.team_id": event_data.get("team_id", "unknown")
            }):
                logger.info(f"📨 Event received: type={event_type}")

            session_id = (
                event.get("thread_ts") or
                event.get("ts") or
                event.get("channel") or
                event.get("item", {}).get("ts") or
                event.get("file_id")
            )

            if not session_id:
                logger.warning(f"⚠️ Cannot determine session_id from event type={event_type}, event keys: {list(event.keys())}")
                return jsonify({"ok": True}), 200

            trace_headers: Dict[str, str] = {}
            inject_trace_headers(trace_headers)
            trace_ids = get_trace_ids()
            current_trace_id = trace_ids.get("trace_id")
            if current_trace_id:
                trace_headers["x-trace-id"] = current_trace_id
            logger.info("📬 Event enqueued to Cloud Tasks")

            await self.task_service.enqueue_slack_event(
                event_data=event_data,
                session_id=session_id,
                trace_headers=trace_headers,
                # Named task: Slack's retry of the same event_id is ALREADY_EXISTS (success), not a duplicate turn.
                # Slack retries land within minutes, inside Cloud Tasks' name-reuse hold (>= ~1 h after completion).
                task_name=_task_name(event_id),
            )

            return jsonify({"ok": True}), 200

        except Exception as e:
            logger.error(f"❌ Error handling Slack event: {e}", exc_info=True)
            return jsonify({"error": str(e)}), 500

    async def handle_queued_event(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        try:
            if not payload:
                logger.warning("⚠️ Empty payload in worker task")
                return {"ok": False, "error": "Empty payload"}, 400

            ctx = extract_context(headers)
            header_trace_id = headers.get("x-trace-id") or headers.get("X-Trace-Id")
            if header_trace_id:
                set_request_context(trace_id=header_trace_id)
                set_log_context(trace_id=header_trace_id)
            else:
                trace_ids = get_trace_ids()
                if trace_ids.get("trace_id"):
                    set_request_context(trace_id=trace_ids.get("trace_id"))
                    set_log_context(trace_id=trace_ids.get("trace_id"))

            event_data = payload.get("event")
            session_id = payload.get("session_id")

            if not event_data or not session_id:
                logger.warning("⚠️ Missing event_data or session_id in worker task")
                return {"ok": False, "error": "Missing required fields"}, 400

            # Events the processing path ignores must not wait on the lock, re-queue, or post the busy notice.
            if self._ignored_before_lock(event_data.get("event") or {}):
                return {"ok": True}, 200

            # Per-session lock: serialize concurrent workers for the same session.
            # Strong local ref keeps the lock alive in WeakValueDictionary until function returns.
            lock = self._session_locks.get(session_id)
            if lock is None:
                lock = asyncio.Lock()
                self._session_locks[session_id] = lock

            if lock.locked() and _retry_count(headers) > 0:
                # A redelivery may follow a re-queue whose create timed out: hand off at once, so the
                # same-name create answers ALREADY_EXISTS if the copy exists.
                return await self._requeue_busy(payload, event_data, session_id, headers)
            if lock.locked():
                # asyncio.Lock is FIFO, so waiters on one instance keep arrival order.
                try:
                    await asyncio.wait_for(lock.acquire(), BUSY_WAIT_S)
                except asyncio.TimeoutError:
                    return await self._requeue_busy(payload, event_data, session_id, headers)
            else:
                await lock.acquire()
            released = False

            def release_lock() -> None:
                # Called at the long-turn mark (LONG_RUNNING_TURNS_RFC §5.3.5) and in
                # finally below; idempotent so either order is safe.
                nonlocal released
                if not released:
                    released = True
                    lock.release()

            try:
                turn_id = f"slack:{event_data.get('event_id')}" if event_data.get("event_id") else None
                with start_span("worker.process_event", {
                    "session_id": session_id,
                    "trace_id": get_trace_ids().get("trace_id")
                }, ctx=ctx):
                    set_request_context(session_id=session_id)
                    set_log_context(session_id=session_id)
                    logger.info(f"🔧 Processing worker task for session {session_id[:8]}...")

                    event = event_data.get("event", {})
                    event_type = event.get("type")

                    if event_type == "message":
                        await self._process_message_event(event, session_id, turn_id=turn_id,
                                                           release_lock=release_lock)
                    elif event_type == "app_mention":
                        await self._process_mention_event(event, session_id, turn_id=turn_id,
                                                           release_lock=release_lock)
                    elif event_type == "slash_command":
                        await self._process_slash_command(event, session_id, turn_id=turn_id,
                                                          release_lock=release_lock)
                    else:
                        logger.info(f"⏭️ Skipping unsupported event type: {event_type}")

                    return {"ok": True}, 200
            finally:
                release_lock()

        except Exception as e:
            logger.error(f"❌ Error in worker task: {e}", exc_info=True)
            return {"error": str(e)}, 500

    async def handle_geo_mark_turn(self, turn: Dict[str, Any], headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        """The `geo_mark_turn` worker task (GEO_MARKS_RFC §4.5): the owner's `$geo <text>` question as one chat turn
        with the mark in front of it. `turn` is the payload `GeoMarkTurnTask` validated. The Slack user is
        re-authorized (the link may outlive a revoked access); the turn runs under the session lock. A lock still
        held after BUSY_WAIT_S answers 503 so the queue retries the task later."""
        try:
            ctx = extract_context(headers)
            session_id = turn["session_id"]
            with start_span("worker.geo_mark_turn", {"session_id": session_id}, ctx=ctx):
                decision = await self.iam_service.authorize("slack", platform_user_id=turn["platform_user_id"])
                if decision.action == "reject" or decision.user is None:
                    logger.warning("⛔ geo_mark_turn: Slack user not authorized, no turn")
                    return {"ok": True, "dropped": "unauthorized"}, 200
                if decision.user.user_id != turn["user_id"]:
                    logger.error("❌ geo_mark_turn: the authorized user is not the link's owner, no turn")
                    return {"ok": True, "dropped": "user_mismatch"}, 200
                lock = self._session_locks.get(session_id)
                if lock is None:
                    lock = asyncio.Lock()
                    self._session_locks[session_id] = lock
                try:
                    await asyncio.wait_for(lock.acquire(), BUSY_WAIT_S)
                except asyncio.TimeoutError:
                    logger.info(f"⏭️ geo_mark_turn: session {session_id[:8]} busy, left to the queue's retry")
                    return {"error": "session busy"}, 503
                released = False

                def release_lock() -> None:
                    nonlocal released
                    if not released:
                        released = True
                        lock.release()

                try:
                    await self._run_authorized_turn(
                        decision.user, decision.action, slack_user_id=turn["platform_user_id"],
                        channel=turn["channel_id"], text=turn["text"], turn_id=f"geo:{turn['link_fp']}",
                        release_lock=release_lock, session_id=session_id, geo_mark_note=turn["mark_text"],
                    )
                finally:
                    release_lock()
            return {"ok": True}, 200
        except Exception as e:
            logger.error(f"❌ Error in geo_mark_turn: {e}", exc_info=True)
            return {"error": str(e)}, 500

    @staticmethod
    def _ignored_before_lock(event: Dict[str, Any]) -> bool:
        # Mirrors _process_message_event: only plain and file_share messages are handled.
        if event.get("bot_id") or not event.get("user"):
            return True
        if event.get("type") == "slash_command":
            return False
        if event.get("type") not in ("message", "app_mention"):
            return True
        return event.get("type") == "message" and event.get("subtype") not in (None, "file_share")

    async def _requeue_busy(
        self, payload: Dict[str, Any], event_data: Dict[str, Any], session_id: str, headers: Dict[str, Any],
    ) -> Tuple[Dict[str, Any], int]:
        # The queue's quick retries would burn out inside one running turn; a delayed new task waits it out.
        requeues = int(payload.get("busy_requeues") or 0)
        if requeues >= BUSY_MAX_REQUEUES:
            logger.error(f"❌ Session {session_id[:8]} still busy after {requeues} re-queues, dropping the message")
            await self._notify_busy_drop(event_data.get("event") or {})
            return {"ok": True, "dropped": "session_busy"}, 200
        logger.info(f"⏭️ Session {session_id[:8]} busy, re-queueing in {BUSY_REQUEUE_DELAY_S}s ({requeues + 1}/{BUSY_MAX_REQUEUES})")
        trace_headers = {k: v for k, v in headers.items() if k.lower() in ("traceparent", "tracestate", "x-trace-id")}
        # Same-name retries: a create that timed out may have made the task; ALREADY_EXISTS counts as handed off.
        for attempt in range(len(BUSY_CREATE_BACKOFF_S) + 1):
            try:
                await self.task_service.enqueue_slack_event(
                    event_data=event_data,
                    session_id=session_id,
                    delay_seconds=BUSY_REQUEUE_DELAY_S,
                    trace_headers=trace_headers or None,
                    busy_requeues=requeues + 1,
                    task_name=_task_name(event_data.get("event_id"), requeues + 1),
                )
                break
            except Exception as e:
                logger.error(f"❌ Busy re-queue failed (attempt {attempt + 1}): {e}", exc_info=True)
                if attempt == len(BUSY_CREATE_BACKOFF_S):
                    return {"error": str(e)}, 500
                await asyncio.sleep(BUSY_CREATE_BACKOFF_S[attempt])
        return {"ok": True, "requeued": requeues + 1}, 200

    async def _notify_busy_drop(self, event: Dict[str, Any]) -> None:
        # Best effort: the message is already lost, a failed notice must not turn the answer into a retry.
        channel = event.get("channel")
        if not channel:
            return
        try:
            ui_lang = await self._busy_notice_language(event.get("user"))
            response_channel = SlackResponseChannel(
                self.app.client, channel, self.slack_bot_token, language=ui_lang, localization=self._localization,
            )
            await response_channel.send_message(
                response_channel._ui_string(UIMessage.MESSAGE_NOT_PROCESSED_BUSY),
                thread_id=event.get("thread_ts"),
            )
        except Exception as e:
            logger.error(f"❌ Could not post the busy-drop notice: {e}", exc_info=True)

    async def _busy_notice_language(self, slack_user_id: Optional[str]):
        from ...domain.language import LanguageCode
        if slack_user_id:
            try:
                decision = await self.iam_service.authorize("slack", platform_user_id=slack_user_id)
                if decision.user is not None:
                    return await self._resolve_language(decision.user.user_id)
            except Exception as e:
                logger.warning(f"⚠️ Busy notice language lookup failed, using default: {e}")
        return LanguageCode.UK

    async def _handle_worker_task(self):
        # Quart wrapper kept for callers that still go through the request object.
        try:
            payload = await request.get_json()
        except Exception as e:
            logger.error(f"❌ Error in worker task: {e}", exc_info=True)
            return jsonify({"error": str(e)}), 500
        body, status = await self.handle_queued_event(payload, dict(request.headers))
        return jsonify(body), status

    def _resolve_session_id(self, user_id: str, channel_id: str) -> str:
        return session_id_for(user_id, channel_id)

    async def _run_authorized_turn(
        self,
        user_profile: Any,
        action: str,
        *,
        slack_user_id: str,
        channel: str,
        text: str,
        attachments: Optional[list] = None,
        thread_id: Optional[str] = None,
        event_metadata: Optional[Dict[str, Any]] = None,
        turn_id: Optional[str] = None,
        release_lock: Optional[Callable[[], None]] = None,
        session_id: Optional[str] = None,
        geo_mark_note: Optional[str] = None,
    ) -> None:
        """The turn tail every message entry shares (IAM already passed): language, response channel, `$` command or
        chat turn. `session_id` None: the channel's default session. `geo_mark_note` (a queued `$geo` question): the
        text is the owner's question, never a command, and the mark rides on the context."""
        if user_profile is None:
            logger.error(f"❌ IAM decision '{action}' for {slack_user_id} carries no user, skipping")
            return
        user_id = user_profile.user_id
        account_id = user_profile.account_id or ANONYMOUS_ACCOUNT_ID  # SESSION_26
        session_id = session_id or self._resolve_session_id(user_id, channel)
        set_request_context(user_id=user_id, session_id=session_id)
        set_log_context(user_id=user_id, session_id=session_id)
        logger.info(f"👤 Processing message for user {user_id} ({user_profile.display_name})")

        ui_lang = await self._resolve_language(user_id)

        response_channel = SlackResponseChannel(
            self.app.client,
            channel,
            self.slack_bot_token,
            language=ui_lang,
            localization=self._localization,
            on_long_turn=release_lock,
        )

        if geo_mark_note is None and await self._dispatch_command(
            text, session_id=session_id, user_id=user_id, account_id=account_id, ui_lang=ui_lang,
            slack_user_id=slack_user_id, channel=channel, channel_type=(event_metadata or {}).get("channel_type", "im"),
            response_channel=response_channel,
        ):
            return

        context = MessageContext(
            text=text,
            session_id=session_id,
            user_id=user_id,
            account_id=account_id,  # SESSION_26
            language=ui_lang.value,
            attachments=attachments or [],
            thread_id=thread_id,
            geo_mark_note=geo_mark_note,
            metadata={
                "event_type": "message",
                "channel_type": "im",
                "channel": channel,
                "slack_user_id": slack_user_id,
                "turn_id": turn_id,
                **(event_metadata or {}),
            }
        )

        await self.conversation_handler.handle_message(context, response_channel)

    async def _process_message_event(
        self,
        event: Dict[str, Any],
        session_id: str,
        turn_id: Optional[str] = None,
        release_lock: Optional[Callable[[], None]] = None,
    ):
        try:
            subtype = event.get("subtype")
            if subtype and subtype != "file_share":
                logger.debug(f"⏭️ Skipping message subtype: {subtype}")
                return

            text = event.get("text", "")
            channel = event.get("channel")
            if not channel:
                logger.warning("⚠️ Slack event without a channel, skipping")
                return
            files = event.get("files", [])
            slack_user_id = event.get("user", "unknown")

            if files:
                # A `$` command's text is never logged: it may be a facts PIN or the duress code (CABINET §7.9).
                preview = "<command>" if unwrapped(text).startswith("$") else repr(text[:100])
                logger.info(
                    f"📎 Message contains {len(files)} file(s), subtype={subtype}, "
                    f"text_len={len(text)}, text_preview={preview}"
                )

            if (not text or not text.strip()) and not files:
                logger.warning("⚠️ Empty text and no files in message event, skipping")
                return

            # IAM Authorization
            decision = await self.iam_service.authorize("slack", platform_user_id=slack_user_id)

            if decision.action == "reject":
                logger.warning(f"⛔ Unauthorized Slack user: {slack_user_id}")
                response_channel = SlackResponseChannel(
                    self.app.client,
                    channel,
                    self.slack_bot_token
                )
                # In a project channel the rejection text would answer every message of an outside member in public.
                if decision.message and not await self._is_project_channel(channel):
                    await response_channel.send_message(decision.message)
                return

            await self._run_authorized_turn(
                decision.user, decision.action, slack_user_id=slack_user_id, channel=channel, text=text,
                attachments=self._translate_files(event.get("files", [])), thread_id=event.get("thread_ts"),
                event_metadata={"channel_type": event.get("channel_type", "im"), "origin_message_id": event.get("ts"),
                                "event_time": float(event["ts"]) if event.get("ts") else None,
                                **_reply_to_metadata(event)},
                turn_id=turn_id, release_lock=release_lock,
            )

        except Exception as e:
            logger.error(f"❌ Error processing message: {e}", exc_info=True)

    async def _process_slash_command(
        self,
        event: Dict[str, Any],
        session_id: str,
        turn_id: Optional[str] = None,
        release_lock: Optional[Callable[[], None]] = None,
    ):
        """`/geo look here` runs as `$geo look here`. The answer always goes to the bot's own DM with the user, never to
        the invoking channel: a slash command can be typed in a DM between two humans (its id also starts with `D`, the
        bot is not in it), and `$geo`'s DM-only check would pass for it."""
        try:
            slack_user_id = event.get("user", "unknown")
            command = str(event.get("command") or "")
            text = f"${command.lstrip('/')} {event.get('text') or ''}".strip()

            decision = await self.iam_service.authorize("slack", platform_user_id=slack_user_id)
            try:
                opened = await self.app.client.conversations_open(users=slack_user_id)
                dm_channel = opened["channel"]["id"]
            except Exception as e:
                logger.error(f"❌ Cannot open the DM for slash command {command}: {e}", exc_info=True)
                return

            if decision.action == "reject":
                logger.warning(f"⛔ Unauthorized Slack user: {slack_user_id}")
                if decision.message:
                    await SlackResponseChannel(self.app.client, dm_channel, self.slack_bot_token).send_message(
                        decision.message)
                return

            await self._run_authorized_turn(
                decision.user, decision.action, slack_user_id=slack_user_id, channel=dm_channel, text=text,
                event_metadata={"channel_type": "im"}, turn_id=turn_id, release_lock=release_lock,
            )
        except Exception as e:
            logger.error(f"❌ Error processing slash command: {e}", exc_info=True)

    async def _dispatch_command(
        self,
        text: str,
        *,
        session_id: str,
        user_id: str,
        account_id: str,
        ui_lang: LanguageCode,
        slack_user_id: str,
        channel: str,
        channel_type: str,
        response_channel: SlackResponseChannel,
        thread_id: Optional[str] = None,
    ) -> bool:
        """Hand a `$` command to the conversation handler; True when `text` was one.

        A copied `` `$skill save CODE` `` must still dispatch as a command (`unwrapped`)."""
        stripped = unwrapped(text)
        if not stripped.startswith("$"):
            return False
        command = stripped.lstrip("$").strip().lower()
        context = MessageContext(
            text=text,
            session_id=session_id,
            user_id=user_id,
            account_id=account_id,  # SESSION_26
            language=ui_lang.value,
            thread_id=thread_id,
            metadata={"event_type": "command", "platform": "slack", "slack_user_id": slack_user_id, "channel": channel,
                      "channel_type": channel_type},
        )
        await self.conversation_handler.handle_command(command, context, response_channel)
        return True

    async def _process_mention_event(
        self,
        event: Dict[str, Any],
        session_id: str,
        turn_id: Optional[str] = None,
        release_lock: Optional[Callable[[], None]] = None,
    ):
        try:
            text = event.get("text", "").split(">", 1)[-1].strip()
            channel = event.get("channel")
            if not channel:
                logger.warning("⚠️ Slack event without a channel, skipping")
                return
            thread_ts = event.get("ts")
            slack_user_id = event.get("user", "unknown")

            # IAM Authorization
            decision = await self.iam_service.authorize("slack", platform_user_id=slack_user_id)

            if decision.action == "reject":
                logger.warning(f"⛔ Unauthorized Slack user: {slack_user_id}")
                response_channel = SlackResponseChannel(
                    self.app.client,
                    channel,
                    self.slack_bot_token
                )
                if decision.message and not await self._is_project_channel(channel):
                    await response_channel.send_message(decision.message)
                return

            # User authorized → continue
            user_profile = decision.user
            if user_profile is None:
                logger.error(f"❌ IAM decision '{decision.action}' for {slack_user_id} carries no user, skipping")
                return
            user_id = user_profile.user_id
            account_id = user_profile.account_id or ANONYMOUS_ACCOUNT_ID  # SESSION_26
            session_id = self._resolve_session_id(user_id, channel)
            set_request_context(user_id=user_id, session_id=session_id)
            set_log_context(user_id=user_id, session_id=session_id)
            logger.info(f"👤 Processing mention for user {user_id} ({user_profile.display_name})")

            ui_lang = await self._resolve_language(user_id)

            response_channel = SlackResponseChannel(
                self.app.client,
                channel,
                self.slack_bot_token,
                language=ui_lang,
                localization=self._localization,
                on_long_turn=release_lock,
            )

            # An app_mention event carries no channel_type: "channel" keeps the `$geo` DM-only check closed.
            if await self._dispatch_command(
                text, session_id=session_id, user_id=user_id, account_id=account_id, ui_lang=ui_lang,
                slack_user_id=slack_user_id, channel=channel, channel_type=event.get("channel_type") or "channel",
                response_channel=response_channel, thread_id=event.get("ts"),
            ):
                return

            context = MessageContext(
                text=text,
                session_id=session_id,
                user_id=user_id,
                account_id=account_id,  # SESSION_26
                language=ui_lang.value,
                attachments=self._translate_files(event.get("files", [])),
                thread_id=thread_ts,
                metadata={
                    "event_type": "app_mention",
                    # Not `channel`: that key would put the mention into bound and project modes it never had; the
                    # handler uses this one only to drop a mention in a project channel (delivered as a message too).
                    "mention_channel": channel,
                    "slack_user_id": slack_user_id,
                    "turn_id": turn_id,
                    "origin_message_id": event.get("ts"),
                    "event_time": float(event["ts"]) if event.get("ts") else None,
                    **_reply_to_metadata(event),
                }
            )

            await self.conversation_handler.handle_message(context, response_channel)

        except Exception as e:
            logger.error(f"❌ Error processing mention: {e}", exc_info=True)

    async def _is_project_channel(self, channel: str) -> bool:
        """True when the channel is a project's workroom; no binding source or a failed read is False (the rejection
        then goes out as before)."""
        if self._channel_bindings is None:
            return False
        try:
            binding = await self._channel_bindings.get_fresh(channel)
        except Exception:
            logger.error("❌ Channel binding lookup failed for a rejected sender", exc_info=True)
            return False
        return binding is not None and bool(getattr(binding, "is_project", False))

    def _verify_signature(self, body: bytes, headers: Dict[str, str]) -> bool:
        return verify_slack_signature(body, headers, self.slack_signing_secret, time.time())

    def register_handlers(self) -> None:
        logger.info("✅ HTTP Mode handlers ready (implicit via routes)")

    async def start(self) -> None:
        # Blueprint pattern: server lifecycle managed by main.py shared app
        logger.info("✅ Slack HTTP adapter ready (blueprint registered)")

    async def stop(self) -> None:
        logger.info("✅ HTTP server stopping (handled by Cloud Run)")

    def get_mode_name(self) -> str:
        return "HTTPMode"
