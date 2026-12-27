"""
Voice control-plane endpoints — main service.

The Quart routes consumed by the relay side (`CallControlPlanePort` /
`HttpCallControlPlaneAdapter`, Task 6/7):

- `POST /voice/session-config` — relay resolves an opaque call ticket
  (minted by the auth webhook, a later task) into the realtime session
  config (instructions + identity) via `EphemeralStore`. The ticket is
  **atomically consumed on resolution** (`get_and_delete`, one Firestore
  transaction) — single use, so a captured ticket cannot be replayed within
  its TTL to read back the owner's persona and biographical facts, and two
  concurrent redemptions cannot both succeed.
- `POST /voice/submit-transcript` — relay reports end-of-call usage +
  transcript. This records per-model usage/cost, pricing via
  `domain.billing.calculate_realtime_cost` on the already-flattened leg
  counts `OpenAIRealtimeAdapter._flatten_usage` produced (Task 16), hands
  the transcript (plus `user_id`/`account_id`, needed by the real Task 15
  consumer to run extraction and deliver the summary) to the
  injected `summary_consumer`, and releases the one-call-per-user marker
  (`voice_one_call:{user_id}`) written by the auth webhook before dialing
  out — this MUST happen even if usage recording or the summary consumer
  raises, since a stuck marker would permanently lock the user out of ever
  calling again. Released only while it still names this call: a phone dial
  may have taken it over from a replaced web call (`release_one_call_marker`). A tutor call's report then goes to
  the bound type's handoff (`domain/call_handoff.CallHandoff.call_ended`; Learning's `TutorCallHandoff`: a bound call
  kept in the owner inbox for its project, or sent there when the learner asked Lelik to: `send_to_project`), shielded from the handler (a send cut halfway leaves a half-done side effect); a
  failure there is alerted and never holds the marker.
- `POST /voice/delegate` — relay forwards one `delegate_to_specialist` tool
  call raised inside the live realtime session (RFC §4.7). Runs it through
  `LelikAgent.delegate` (the same `DelegationEngine` path a text orchestrator
  uses), inside a `RequestContext` scoped to the call's user/account, and
  returns the specialist's text result for the relay to speak back. No
  retry — a retry would re-run Alek's pipeline (double spend, double chat
  copy). When the body names the delegation (`ticket` + `call_id`), the
  result is also kept for `_LATE_ANSWER_TTL_S` so it can reach chat if the
  relay stopped waiting for it (a failed delegation is kept as a flag, never
  its error text). The delegation runs shielded from the handler: Quart
  cancels a handler whose client disconnects, and the relay disconnects
  exactly when it stops waiting.
- `POST /voice/delegate/abandon` — the relay stopped waiting for one
  delegation (its 300 s timeout, or the call ended while it was pending).
  The answer then goes to the user's chat through the injected
  `late_answer_sink`, exactly once, whichever side gets there first: both
  routes write their own marker first (result / abandoned), then the
  abandoned side is checked, and the post is claimed only by an atomic
  `get_and_delete` on the result key.
- `POST /voice/manner` — after a finished turn of a companion call the relay
  sends the talk and gets Lelik's next tone and role with their persona texts
  (`LelikMannerService`, decisions/lelik_manner.md). A failure answers 502 and
  the call keeps the manner it has. Speech text is never logged.

The account lock (CABINET_DEVICE_SESSIONS_RFC §7.8): `/voice/session-config` refuses a ticket whose user's stored
profile is inactive with 403 before any token is minted or resume handle taken (web and phone calls both pass here),
and `/voice/delegate` and `/voice/manner` refuse an inactive user with 403 (the call itself runs to its end). The user
is read fresh per request (`inactive_users`; a read error answers 500).

All routes are OIDC-protected the same way `/worker` is (see
`src/web/worker_oidc_verifier.py`): the verifier is injected as an async
callable rather than imported directly, so the route is testable without
a real Google token and the local-dev bypass policy stays in main.py's
wiring, not duplicated here.
"""
import asyncio
from datetime import datetime
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional, Set

from quart import Blueprint, Response, jsonify, request

from src.domain.billing import calculate_realtime_cost, realtime_token_count, unpriced_realtime_legs
from src.domain.call_handoff import CallHandoff
from src.domain.exceptions import RankingUnavailable
from src.domain.llm import LLMRequest, LLMResponse, Message, MessagePart
from src.domain.request_context import RequestContext
from src.domain.voice_amd import is_voicemail
from src.domain.voice_call_pace import PACE_CONFIG_FIELD, PACE_REMEMBERED_FIELD, PACE_REPORT_FIELD, CallPace
from src.domain.secret_digest import fingerprint
from src.domain.voice_manner import Manner, MannerSlots, MannerTurn
from src.domain.voice_pause import PAUSE_FIELD, pause_of
from src.domain.voice_course import CALL_PROJECT_FIELD
from src.domain.voice_mode import VOICE_MODES_WITH_CALL_SUMMARY, VoiceMode
from src.domain.voice_text_view import TEXT_VIEW_FIELD, marks_from_record
from src.domain.voice_delegation_outcome import VoiceDelegationOutcome
from src.domain.voice_mcp_servers import VOICE_MCP_TOKENS_FIELD
from src.domain.voice_mcp_token import voice_mcp_eligible
from src.domain.voice_resume import RESUME_CONFIG_FIELD, resume_applies
from src.domain.voice_ticket_keys import (
    abandoned_key, amd_key, button_end_key, call_kind_key, one_call_owner, result_key, ticket_key,
)
from src.services.voice_call_setup_service import ONE_CALL_OWNER_FIELD, release_one_call_marker
from src.utils.logger import logger
from src.utils.telemetry import set_request_context, start_span

# `VOICE_MCP_TOKENS_FIELD` (re-exported from the domain): the session-config response field that carries a call's two
# voice MCP token, `{"drive": <jwt>}` (LELIK_VOICE_MCP_RFC §5.2). The relay pairs them with the
# ticket's `mcp_servers` descriptors into the session's `mcp` tools (slice S3); nothing logs it.
__all__ = ["VOICE_MCP_TOKENS_FIELD", "create_voice_control_plane_blueprint"]

# Long enough to cover the relay's 300 s wait plus a slow delegation finishing after it.
_LATE_ANSWER_TTL_S = 900


# Strong references to shielded delegations whose handler may already be gone (asyncio keeps
# only weak ones; RUF006).
_IN_FLIGHT_DELEGATIONS: Set[asyncio.Task] = set()
# The same for shielded tutor call handoffs (`_hand_off_tutor_call`).
_IN_FLIGHT_HANDOFFS: Set["asyncio.Future[None]"] = set()


class _LelikNotConfigured(Exception):
    """No voice companion for this user: the relay gets a 503, nothing is kept."""


def _manner_talk(body: Any) -> tuple[list[MannerTurn], Manner, MannerSlots]:
    """The talk, the manner in force and the prompt's slots of a `/voice/manner` body; ValueError when it is not one."""
    if not isinstance(body, dict) or not all(isinstance(body.get(key), str) and body[key]
                                             for key in ("ticket", "user_id", "account_id")):
        raise ValueError("ticket, user_id and account_id are required")
    slots, turns = MannerSlots.from_dict(body.get("slots")), body.get("turns")
    if slots is None or not isinstance(turns, list) or not turns:
        raise ValueError("slots and turns are required")
    talk = []
    for turn in turns:
        if not isinstance(turn, dict) or not isinstance(turn.get("caller"), str) or not isinstance(turn.get("reply"), str):
            raise ValueError("a turn holds the caller's words and the reply")
        talk.append(MannerTurn(turn["caller"], turn["reply"], _manner(turn)))
    if not talk[-1].caller:
        raise ValueError("the last turn holds words of the caller")
    return talk, _manner(body), slots


def _manner(data: dict) -> Manner:
    tone, role = data.get("tone"), data.get("role")
    if not isinstance(tone, str) or not isinstance(role, str):
        raise ValueError("a manner is a tone and a role")
    return Manner(tone, role)


def _forget_delegation(task: asyncio.Task) -> None:
    _IN_FLIGHT_DELEGATIONS.discard(task)
    # Retrieved so a delegation that failed after its handler was cancelled does not log
    # "exception was never retrieved"; the failure itself is logged inside the task.
    if not task.cancelled():
        task.exception()


if TYPE_CHECKING:  # type-only: web/ must not import agents/ at runtime (REQ-ARCH-15)
    from src.agents.lelik_agent import LelikAgent
    from src.services.inactive_user_check import InactiveUserCheck
    from src.services.lelik_manner_service import LelikMannerService
    from src.services.tutor_pace_service import TutorPaceService
    from src.services.voice_mcp_token_service import VoiceMcpTokenService
    from src.services.voice_resume_service import VoiceResumeService


def create_voice_control_plane_blueprint(
    ephemeral_store,
    quota_service,
    prompt_content_store,
    summary_consumer,
    oidc_verifier,
    alert_sink,
    lelik_agent_provider: Callable[[str], Awaitable[Optional["LelikAgent"]]] = None,
    one_call_ttl_s: int = 3600,
    late_answer_sink: Optional[Callable[..., Awaitable[None]]] = None,
    relay_warmup: Optional[Callable[[], Awaitable[int]]] = None,
    *,
    digest_key: bytes,
    voice_mcp_tokens: Optional["VoiceMcpTokenService"] = None,
    voice_mcp_minting: bool = False,
    resume_service: Optional["VoiceResumeService"] = None,
    inactive_users: Optional["InactiveUserCheck"] = None,
    tutor_handoff: Optional[CallHandoff] = None,
    manner_service: Optional["LelikMannerService"] = None,
    tutor_pace: Optional["TutorPaceService"] = None,
) -> Blueprint:
    """`late_answer_sink(user_id=, account_id=, request=, output=, failed=)` posts an answer the
    relay stopped waiting for to the user's chat; `failed` means the delegation failed and `output`
    is empty (its error text is never kept). Without a sink such answers are kept, never posted.

    `voice_mcp_tokens` (LELIK_VOICE_MCP_RFC §5): the voice MCP token kind. With `voice_mcp_minting`
    (the VOICE_MCP_TOOLS knob) on, `/voice/session-config` mints a plain companion call's token
    on xAI and returns them under `VOICE_MCP_TOKENS_FIELD`; `/voice/submit-transcript` deletes the
    call's live-call record whatever the knob, so every token of the call stops verifying.

    `resume_service` (VOICE_CALL_CONTROL_CHANNEL_RFC §6.2): without it no call resumes. `/voice/submit-transcript` keeps
    the handle a finished call reports (never after a button hangup); `/voice/session-config` hands a matching handle
    to the next call of the same user, mode, provider and project and consumes it.

    `inactive_users`: the account-lock check of `/voice/session-config`, `/voice/delegate` and `/voice/manner`; None does not check
    (`main()` always passes it; the entry-point test pins that).

    `tutor_handoff`: where `/voice/submit-transcript` hands a tutor call's turns (`CallHandoff`: kept for its project, or
    sent there when the report carries `send_to_project`); None keeps nothing.

    `manner_service`: ranks Lelik's next tone and role for `/voice/manner`; None answers 503.

    `tutor_pace`: where a pace the caller asked for in an ordinary tutor call is kept for the next one; None keeps none."""
    bp = Blueprint("voice_control_plane", __name__)

    async def _voice_mcp_tokens_for(ticket: str, config: dict) -> Optional[dict]:
        """The call's tokens on the wire (`{"drive"}`), or None: the knob off, no key, a call
        other than the plain companion call on xAI (O6, O7), or a user the whitelist now refuses (the
        service alerts). A store error propagates: the session-config fails, closed."""
        if voice_mcp_tokens is None or not voice_mcp_minting:
            return None
        if not voice_mcp_eligible(config.get("mode"), (config.get("voice") or {}).get("provider")):
            return None
        try:
            tokens = await voice_mcp_tokens.mint(ticket, config["user_id"], config["account_id"])
        except Exception as exc:
            logger.error(f"voice session-config: voice MCP token mint failed for ticket {fingerprint(ticket)}: "
                         f"{type(exc).__name__}")
            raise
        return tokens.to_wire() if tokens is not None else None

    async def _resume_handle_for(config: dict) -> Optional[str]:
        mode, provider = config.get("mode"), (config.get("voice") or {}).get("provider")
        if resume_service is None or not resume_applies(mode, provider):
            return None
        try:
            project = config.get(CALL_PROJECT_FIELD)
            return await resume_service.take(config["user_id"], mode, provider,
                                             **({"project": project} if project is not None else {}))
        except Exception:
            logger.error(f"voice session-config: reading the resume record failed for {config.get('user_id')}, "
                         f"call opens fresh", exc_info=True)
            return None

    async def _voice_of_dropped_call(config: dict) -> dict:
        """What the call that is about to resume adds to the config: the pace and the pause the caller had asked for."""
        try:
            pace, pause = await resume_service.kept_voice(config["user_id"]) if resume_service is not None else (None, None)
        except Exception:
            logger.warning(f"voice session-config: the dropped call's pace is unreadable for {config.get('user_id')}",
                           exc_info=True)
            return {}
        return {**({PACE_CONFIG_FIELD: {**(config.get(PACE_CONFIG_FIELD) or {"remembered": False}), "start": pace.value}}
                   if pace else {}),
                **({PAUSE_FIELD: pause.value} if pause else {})}

    async def _remember_pace(user_id: str, kind_record: Optional[dict], pace: Optional[CallPace]) -> None:
        """An ordinary tutor call in which the caller changed the pace: the next one starts there. Never raises."""
        if tutor_pace is None or pace is None or not pace.changes or not (kind_record or {}).get(PACE_REMEMBERED_FIELD):
            return
        try:
            await tutor_pace.remember(user_id, pace.last)
        except Exception:
            logger.error(f"voice: the tutor's pace was not kept for {user_id}", exc_info=True)

    async def _keep_resume_handle(call_id: str, user_id: str, call_mode: VoiceMode, mode_known: bool, body: dict,
                                  pace: Optional[CallPace], project: Optional[str]) -> None:
        """Keep the handle of an ended call for a re-dial, unless the caller hung up with the button; with it the pace
        and the pause the call ended with, since the re-dial is the same call going on."""
        handle = body.get("resume_handle")
        if resume_service is None or not isinstance(handle, str) or not handle:
            return
        provider = body.get("resume_provider")
        try:
            if not mode_known or not resume_applies(call_mode.value, provider):
                return
            if await ephemeral_store.get(button_end_key(digest_key, call_id)) is not None:
                logger.info(f"voice call {fingerprint(call_id)}: ended by the button, no resume handle kept")
                return
            await resume_service.keep(user_id, handle, call_mode.value, provider,
                                      **({"pace": pace.last} if pace is not None else {}),
                                      **({"pause": pause} if (pause := pause_of(body.get(PAUSE_FIELD))) else {}),
                                      **({"project": project} if project is not None else {}))
            logger.info(f"voice call {fingerprint(call_id)}: resume handle kept")
        except Exception:
            logger.error(f"voice call {fingerprint(call_id)}: keeping the resume handle failed", exc_info=True)

    async def _post_claimed(ticket: str, call_id: str) -> None:
        # The only claim: two racing callers cannot both get the record back.
        claimed = await ephemeral_store.get_and_delete(result_key(digest_key, ticket, call_id))
        if claimed is None:
            return
        if claimed.get("mode") == VoiceMode.INTERPRETER.value:
            # Owner rule: an interpreter call is a tool and never reports to the chat, an answer or a failure alike.
            logger.info(f"voice call {fingerprint(ticket)}: late answer to {call_id} dropped: interpreter mode")
            return
        if claimed.get("failed"):
            # Owner rule: a late failure never reaches the chat, in any mode.
            logger.info(f"voice call {fingerprint(ticket)}: late answer to {call_id} dropped: failed")
            return
        if late_answer_sink is None:
            logger.warning(f"voice call {fingerprint(ticket)}: late answer to {call_id} dropped, no sink configured")
            return
        await late_answer_sink(
            user_id=claimed["user_id"], account_id=claimed["account_id"],
            request=claimed.get("request", ""), output=claimed.get("output", ""),
            failed=bool(claimed.get("failed")),
        )
        logger.info(f"voice call {fingerprint(ticket)}: late answer to {call_id} posted to chat")

    async def _inactive(user_id: object) -> bool:
        return inactive_users is not None and isinstance(user_id, str) and await inactive_users.is_inactive(user_id)

    async def _verify_or_401() -> Response | None:
        auth_header = request.headers.get("Authorization", "")
        if not await oidc_verifier(auth_header):
            return jsonify({"error": "unauthorized"}), 401
        return None

    @bp.route("/voice/session-config", methods=["POST"])
    async def session_config():
        unauthorized = await _verify_or_401()
        if unauthorized:
            return unauthorized
        body = await request.get_json()
        ticket = body["ticket"]
        # Single use, and atomically so. Until the ticket was consumed here it
        # stayed redeemable for its whole TTL (`voice_webhook_app.
        # _TICKET_TTL_S`, 300s) — a replayable bearer credential for an
        # endpoint that hands back the owner's assembled persona, biographical
        # facts and standing directives. `get_and_delete` rather than
        # `get()` + `delete()` because the latter is two round trips: two
        # concurrent requests for the same ticket could both read it before
        # either delete landed, and both be served. The relay fetches the
        # config exactly once per call
        # (`HttpCallControlPlaneAdapter.fetch_session_config`), so single use
        # costs the legitimate caller nothing.
        config = await ephemeral_store.get_and_delete(ticket_key(digest_key, ticket))
        if config is None:
            return jsonify({"error": "unknown or expired ticket"}), 404
        if await _inactive(config.get("user_id")):
            logger.warning(f"🔒 voice session-config: ticket {fingerprint(ticket)} refused, the user is inactive "
                           f"(account lock)")
            return jsonify({"error": "account locked"}), 403
        # The one-call marker, read once: checked here, extended last (below). A marker naming another call means this
        # call was replaced before the relay redeemed it (a phone dial took the marker over from this web call,
        # VOICE_CALL_CONTROL_CHANNEL_RFC §7.5.4): refused, with no tokens minted, no resume handle taken and the other
        # call's marker untouched. A marker without an owner (written before the field) or one that cannot be read
        # leaves the call as before.
        marker_key = f"voice_one_call:{config.get('user_id')}"
        try:
            marker = await ephemeral_store.get(marker_key)
        except Exception:
            logger.error(f"voice session-config: reading the one-call marker failed for ticket {fingerprint(ticket)}",
                         exc_info=True)
            marker = None
        owner = marker.get(ONE_CALL_OWNER_FIELD) if isinstance(marker, dict) else None
        if isinstance(owner, str) and owner != one_call_owner(digest_key, ticket):
            logger.warning(f"voice session-config: ticket {fingerprint(ticket)} belongs to a replaced call, refused")
            return jsonify({"error": "the call was replaced"}), 404
        # Minted here, at redemption, never at prepare (O1): the ticket record in the store never
        # holds a token, and the tokens leave only in this OIDC-authenticated response.
        mcp_tokens = await _voice_mcp_tokens_for(ticket, config)
        if mcp_tokens is not None:
            config = {**config, VOICE_MCP_TOKENS_FIELD: mcp_tokens}
        # Read here, at redemption (not at prepare): the stored ticket never holds a handle, and a ticket that is never
        # redeemed does not burn it. A failure only means a fresh call.
        dropped_voice = await _voice_of_dropped_call(config)      # before the handle's record is consumed
        resume_handle = await _resume_handle_for(config)
        if resume_handle is not None:
            config = {**config, RESUME_CONFIG_FIELD: {"handle": resume_handle}, **dropped_voice}
        # The one-call-per-user marker was written at the short setup-window TTL
        # (`VoiceCallSetupService.claim`, e.g. 300s) so a caller who never gets this far never
        # locks themselves out for an hour. The call is *actually* live only once the relay
        # redeems the ticket here, so this is where the marker earns its full-call TTL. Best
        # effort: a failure here must never turn a working call into a failed session-config
        # response — the marker just keeps its short TTL and, worst case, expires mid-call
        # (recoverable by the user; a stuck long-lived marker from a bug here would not be).
        # It sits last, right before the success response: a failed token mint answers 500, the relay then
        # sends no end-of-call report and the ticket is gone, so nothing would release a full-TTL marker
        # (an hour of "busy"). A failed session-config must leave the marker its short setup TTL.
        try:
            if marker is not None:
                await ephemeral_store.set(marker_key, marker, ttl_s=one_call_ttl_s)
        except Exception:
            logger.error(f"voice session-config: extending the one-call marker failed for ticket {fingerprint(ticket)}",
                        exc_info=True)
        return jsonify(config), 200

    @bp.route("/voice/submit-transcript", methods=["POST"])
    async def submit_transcript():
        unauthorized = await _verify_or_401()
        if unauthorized:
            return unauthorized
        body = await request.get_json()
        call_id = body["call_id"]
        user_id = body["user_id"]
        account_id = body["account_id"]
        marker_released = False

        try:
            for model, tokens in body.get("usage_by_model", {}).items():
                try:
                    cost = calculate_realtime_cost(model, tokens) if isinstance(tokens, dict) else 0.0
                    logger.info(f"voice call {fingerprint(call_id)}: model={model} tokens={tokens} cost={cost}")
                    unpriced = unpriced_realtime_legs(model, tokens) if isinstance(tokens, dict) else []
                    if unpriced:
                        logger.error(f"voice call {fingerprint(call_id)}: model={model} has no price for "
                                     f"{', '.join(unpriced)}; those calls were billed at $0")
                    total_tokens = realtime_token_count(tokens) if isinstance(tokens, dict) else tokens
                    await quota_service.record_usage(account_id, model, total_tokens, cost)
                except Exception:
                    logger.error(
                        f"voice call {fingerprint(call_id)}: usage recording failed for model={model}",
                        exc_info=True,
                    )

            answered_by = None
            try:
                amd = await ephemeral_store.get(amd_key(digest_key, call_id))
                answered_by = amd.get("answered_by") if isinstance(amd, dict) else None
            except Exception:
                # Unknown verdict = live call: losing a real summary is worse than keeping voicemail's.
                logger.error(f"voice call {fingerprint(call_id)}: AMD verdict lookup failed", exc_info=True)
            caller_texts = [turn.get("request_text", "") for turn in body.get("turns", [])]
            voicemail = is_voicemail(answered_by, caller_texts)
            if voicemail:
                # RFC §4.6: a voicemail greeting must never become a memory.
                logger.info(f"voice call {fingerprint(call_id)}: voicemail ({answered_by}), summary skipped")
            call_mode = VoiceMode.LELIK
            mode_known = False
            kind_record = None
            try:
                # The relay's call_id is the ticket, so the record `prepare` wrote is reachable from here.
                # Missing, expired or unknown = the companion call (summary as before).
                kind_record = await ephemeral_store.get(call_kind_key(digest_key, call_id))
                call_mode = VoiceMode((kind_record or {}).get("mode", VoiceMode.LELIK.value))
                mode_known = kind_record is not None
            except Exception:
                logger.warning(f"voice call {fingerprint(call_id)}: call mode lookup failed, treated as lelik", exc_info=True)
            pace = CallPace.from_record(body.get(PACE_REPORT_FIELD))
            if not voicemail:
                await _keep_resume_handle(call_id, user_id, call_mode, mode_known, body, pace,
                                          (kind_record or {}).get(CALL_PROJECT_FIELD))
            # Before the marker goes: the next call may be dialled at once.
            await _remember_pace(user_id, kind_record, pace)
            # The call is over: release the one-call marker before the summary's LLM call, so a caller who rings
            # straight back is not refused while the summary is written. The `finally` below retries a failed release.
            try:
                await release_one_call_marker(ephemeral_store, digest_key, user_id, call_id)
                marker_released = True
            except Exception:
                logger.error(f"voice call {fingerprint(call_id)}: one-call marker release failed, retried at the end",
                             exc_info=True)
            if call_mode is VoiceMode.TUTOR and tutor_handoff is not None and not voicemail:
                await _hand_off_tutor_call(call_id, user_id, account_id, kind_record, body)
            summarised = call_mode in VOICE_MODES_WITH_CALL_SUMMARY
            if not summarised:
                logger.info(f"[Voice] call summary skipped: mode={call_mode.value}")
            # Where the call was made from, in words (the relay never sends coordinates): only for the memory-inbox
            # text of a kept note (decisions/lelik_call_summary_keep.md). Never logged.
            call_place = body.get("call_place")
            try:
                if not voicemail and summarised:
                    await summary_consumer(
                        call_id=call_id,
                        user_id=user_id,
                        account_id=account_id,
                        transcript_text=body["transcript_text"],
                        turns=body.get("turns", []),
                        # Only a call with a known place adds it (other calls are consumed exactly as before).
                        **({"call_place": call_place.strip()}
                           if isinstance(call_place, str) and call_place.strip() else {}),
                    )
            except Exception as exc:
                # An alert, not just a log line. This `except` is the last stop
                # for the entire end-of-call summary pipeline
                # (CompanionExtractorRunner -> LelikSummarizerAgent ->
                # record_call_summary), and its silent-failure mode is
                # invisible from the outside: the call completes normally, the
                # usage is billed, and simply nothing ever reaches chat or
                # memory. That is exactly what a missing Firestore prompt
                # artefact for `lelik_summarizer` produced (build_for_agent
                # fails closed by repo convention -> AgentResponse.failure ->
                # runner raises -> here). The artefacts are fixed, but the
                # failure CLASS is permanent — any future missing/broken prompt
                # lands in this same block.
                logger.error(f"voice call {fingerprint(call_id)}: summary consumer failed", exc_info=True)
                try:
                    await alert_sink.post(
                        f"Voice: end-of-call summary failed for call {fingerprint(call_id)} "
                        f"(user {user_id}) — nothing delivered to chat or memory: {exc}"
                    )
                except Exception:
                    logger.error(f"voice call {fingerprint(call_id)}: summary failure alert failed", exc_info=True)

            try:
                turns = body.get("turns", [])
                if turns:
                    provider = body.get("provider") or "unknown"
                    model = next(iter(body.get("usage_by_model", {})), "")
                    # BigQueryPromptContentAdapter._build_record reads user_id via
                    # src.utils.telemetry.get_request_context(), not from a
                    # parameter — a separate ContextVar system from
                    # src.domain.request_context.RequestContext (which only
                    # backs Firestore tenancy resolution). No reset afterward:
                    # each Quart request runs its own asyncio Task, matching
                    # the only other real call site (slack/http_adapter.py).
                    set_request_context(user_id=user_id)
                    for turn_index, turn_segment in enumerate(turns):
                        started = datetime.fromisoformat(turn_segment["started_at"])
                        ended = datetime.fromisoformat(turn_segment["ended_at"])
                        latency_ms = (ended - started).total_seconds() * 1000
                        request_obj = LLMRequest(
                            model_name=model,
                            messages=[
                                Message(
                                    role="user",
                                    parts=[MessagePart(text=turn_segment["request_text"])],
                                )
                            ],
                        )
                        response_obj = LLMResponse(text=turn_segment["response_text"])
                        await prompt_content_store.record_turn(
                            request=request_obj,
                            response=response_obj,
                            agent_id=f"lelik_agent_{user_id}",
                            agent_type="lelik",
                            account_id=account_id,
                            turn=turn_index,
                            latency_ms=latency_ms,
                            provider=provider,
                        )
            except Exception:
                logger.error(f"voice call {fingerprint(call_id)}: turn content recording failed", exc_info=True)
        finally:
            # Every write above (turns, and the summarizer's own LLM turn) is scheduled in
            # the background. Cloud Run throttles the CPU once this response is sent, and
            # writes left pending starved for minutes, then failed with SSL EOF (2026-09-23).
            try:
                await prompt_content_store.flush()
            except Exception:
                logger.error(f"voice call {fingerprint(call_id)}: prompt content flush failed", exc_info=True)
            # The call ended: delete its voice MCP live-call record (the relay's call_id is the
            # ticket), so both of its tokens stop verifying now, not at their exp (LELIK_VOICE_MCP_RFC
            # §5.3). Whatever the knob: a token minted while it was on must still die with the call.
            if voice_mcp_tokens is not None:
                try:
                    await voice_mcp_tokens.revoke(call_id)
                except Exception:
                    logger.error(f"voice call {fingerprint(call_id)}: voice MCP call record not deleted, "
                                 f"its tokens live to their exp", exc_info=True)
            # Release the one-call-per-user marker (written by the auth webhook
            # before dialing out) if the body did not get to it: a stuck marker
            # would permanently lock the user out of ever calling again. Covers
            # the whole post-authentication body, so e.g. a malformed
            # usage_by_model payload or a future QuotaService that raises can
            # never leave the marker stuck either. Only while the marker is still
            # this call's (the relay's call_id is the ticket): a phone dial may
            # have taken it over from this web call
            # (VOICE_CALL_CONTROL_CHANNEL_RFC §7.5.4).
            if not marker_released:
                await release_one_call_marker(ephemeral_store, digest_key, user_id, call_id)
            # voice_amd:{call_id} is left to its TTL: nothing reads it after this point.

        return jsonify({"ok": True}), 200

    async def _hand_off_tutor_call(call_id: str, user_id: str, account_id: str, kind_record: Optional[dict],
                                   body: dict) -> None:
        """The tutor call's turns to its handoff (the relay's call_id is the ticket), shielded from the handler: the
        handoff and its alert run to their end even when the relay disconnects. Never raises."""
        task = asyncio.ensure_future(_tutor_call_ended(call_id, user_id, account_id, kind_record, body))
        _IN_FLIGHT_HANDOFFS.add(task)
        task.add_done_callback(_IN_FLIGHT_HANDOFFS.discard)
        await asyncio.shield(task)

    async def _tutor_call_ended(call_id: str, user_id: str, account_id: str, kind_record: Optional[dict],
                                body: dict) -> None:
        """`call_ended`; a failure is alerted (the learner's call would otherwise never reach the project, with nothing
        said) and never raised."""
        pace = CallPace.from_record(body.get(PACE_REPORT_FIELD))
        marks = marks_from_record(body.get(TEXT_VIEW_FIELD))
        try:
            await tutor_handoff.call_ended(user_id, account_id, call_id, kind_record, body.get("turns", []),
                                           body.get("send_to_project") is True,
                                           **({"pace": pace} if pace is not None else {}),
                                           **({"text_marks": marks} if marks else {}))
        except Exception as exc:
            logger.error(f"voice call {fingerprint(call_id)}: the tutor call's handoff failed", exc_info=True)
            try:
                await alert_sink.post(f"Voice: tutor call {fingerprint(call_id)} (user {user_id}) was not kept for "
                                      f"its project: {type(exc).__name__}")
            except Exception:
                logger.error(f"voice call {fingerprint(call_id)}: tutor handoff failure alert failed", exc_info=True)

    async def _keep_for_chat(body: dict, user_id: str, account_id: str, outcome: VoiceDelegationOutcome,
                             call_mode: VoiceMode) -> None:
        ticket, call_id = body.get("ticket"), body.get("call_id")
        if not (ticket and call_id):
            return
        # A failure is kept as a flag, never as its text: an error string must not reach chat.
        if outcome.failed:
            record = {"failed": True}
        elif outcome.text:
            record = {"output": outcome.text}
        else:
            return  # Nothing to post.
        record.update(request=body.get("request", ""), user_id=user_id, account_id=account_id)
        # The call's mode rides along so the late post can honour the interpreter rule. It is the mode the delegation
        # already read, whatever the VOICE_MCP_TOOLS knob says. The companion mode is the default a record
        # without `mode` already means, so it is left out.
        if call_mode is not VoiceMode.LELIK:
            record["mode"] = call_mode.value
        # Result first, abandoned check second — the abandon route writes and reads in the
        # opposite order, so whichever lands second always sees the other's marker.
        try:
            await ephemeral_store.set(result_key(digest_key, ticket, call_id), record, ttl_s=_LATE_ANSWER_TTL_S)
            if await ephemeral_store.get(abandoned_key(digest_key, ticket, call_id)) is not None:
                await _post_claimed(ticket, call_id)
        except Exception:
            # The relay may still be waiting: its answer must not turn into an error.
            logger.error(f"voice call {fingerprint(ticket)}: keeping/posting the answer to {call_id} failed", exc_info=True)

    async def _call_mode(ticket: Optional[str]) -> VoiceMode:
        """The call's mode from the record `prepare` wrote (the allowlist depends on it, LELIK_VOICE_MCP_RFC §8, O4).
        Read for every delegation, whatever the VOICE_MCP_TOOLS knob says (the knob gates minting, not the mode rule);
        the delegation uses it for the allowlist and for the late answer's record (interpreter rule). Missing, unreadable or unknown = the companion call."""
        if not ticket:
            return VoiceMode.LELIK
        try:
            record = await ephemeral_store.get(call_kind_key(digest_key, ticket))
        except Exception as exc:
            logger.warning(f"voice call {fingerprint(ticket)}: call mode lookup for a delegation failed "
                           f"({type(exc).__name__}), treated as lelik")
            return VoiceMode.LELIK
        mode = record.get("mode") if isinstance(record, dict) else None
        return VoiceMode(mode) if mode in {m.value for m in VoiceMode} else VoiceMode.LELIK

    async def _run_delegation(body: dict, user_id: str, account_id: str) -> str:
        arguments = body.get("arguments") or {}
        # Groups one phone-call tool call's delegation spans under a named root in Logfire.
        with start_span("voice.delegate", {
            "voice.delegate.user_id": user_id,
            "voice.delegate.intent": arguments.get("intent"),
        }):
            try:
                async with RequestContext(user_id=user_id, account_id=account_id):
                    agent = await lelik_agent_provider(user_id) if lelik_agent_provider else None
                    if agent is None:
                        raise _LelikNotConfigured()
                    delegation_mode = await _call_mode(body.get("ticket"))
                    outcome = await agent.delegate_outcome(
                        user_id=user_id, account_id=account_id,
                        arguments=arguments, call_context=body.get("call_context") or [],
                        mode=delegation_mode,
                    )
            except _LelikNotConfigured:
                raise
            except Exception:
                logger.error(f"voice delegate failed for user {user_id}", exc_info=True)
                raise
            finally:
                # Same throttled-CPU-after-response hazard submit_transcript's flush guards
                # against (see its comment above) — this path schedules background BigQuery
                # writes too (every specialist LLM call the delegation reaches).
                try:
                    await prompt_content_store.flush()
                except Exception:
                    logger.error(f"voice delegate for user {user_id}: prompt content flush failed", exc_info=True)
            await _keep_for_chat(body, user_id, account_id, outcome, delegation_mode)
        return outcome.text

    @bp.route("/voice/delegate", methods=["POST"])
    async def delegate():
        unauthorized = await _verify_or_401()
        if unauthorized:
            return unauthorized
        body = await request.get_json()
        user_id, account_id = body["user_id"], body["account_id"]
        set_request_context(user_id=user_id)
        if await _inactive(user_id):
            logger.warning(f"🔒 voice delegate: refused, user {str(user_id)[:8]} is inactive (account lock)")
            return jsonify({"error": "account locked"}), 403
        # Shielded: Quart cancels a handler when its client disconnects, and the relay does
        # disconnect when it stops waiting (its 300 s timeout, or the call ended). The delegation
        # must still finish, so its answer can be kept and posted to chat.
        task = asyncio.ensure_future(_run_delegation(body, user_id, account_id))
        _IN_FLIGHT_DELEGATIONS.add(task)
        task.add_done_callback(_forget_delegation)
        try:
            output = await asyncio.shield(task)
        except _LelikNotConfigured:
            return jsonify({"error": "voice companion not configured"}), 503
        except Exception:
            # Logged inside _run_delegation.
            return jsonify({"error": "delegation failed"}), 500
        return jsonify({"output": output}), 200

    @bp.route("/voice/manner", methods=["POST"])
    async def manner():
        unauthorized = await _verify_or_401()
        if unauthorized:
            return unauthorized
        body = await request.get_json()
        try:
            turns, current, slots = _manner_talk(body)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        ticket, user_id = body["ticket"], body["user_id"]
        set_request_context(user_id=user_id)
        if await _inactive(user_id):
            logger.warning(f"🔒 voice manner: refused, user {user_id[:8]} is inactive (account lock)")
            return jsonify({"error": "account locked"}), 403
        if manner_service is None:
            return jsonify({"error": "manner ranking not configured"}), 503
        try:
            chosen, texts = await manner_service.next_manner(user_id, body["account_id"], turns, current, slots)
        except RankingUnavailable:
            # Logged by the ranker, with the cause.
            return jsonify({"error": "manner ranking failed"}), 502
        except Exception:
            logger.error(f"voice call {fingerprint(ticket)}: manner ranking failed", exc_info=True)
            return jsonify({"error": "manner ranking failed"}), 502
        finally:
            # The ranking's prompt_content row is written in the background; Cloud Run throttles the CPU after the response.
            try:
                await prompt_content_store.flush()
            except Exception:
                logger.error(f"voice call {fingerprint(ticket)}: prompt content flush failed", exc_info=True)
        logger.info(f"voice call {fingerprint(ticket)}: manner ({current.tone}; {current.role}) -> "
                    f"({chosen.tone}; {chosen.role})")
        return jsonify({"tone": chosen.tone, "role": chosen.role,
                        "identity": texts.identity, "voice": texts.voice}), 200

    @bp.route("/voice/relay-warmup", methods=["POST"])
    async def warm_relay():
        """Cloud Scheduler keeps the relay warm through here. Its cold start (up to ~67 s seen on
        2026-09-29) outlasts Cloudflare's ~8 s WebSocket handshake, so a web call after idle
        failed. Scheduler cannot hit the relay directly: its request carries a Content-Length,
        which the relay's websockets parser rejects before any handler runs. Awaited, not fired:
        Cloud Run throttles the CPU once this response is sent."""
        unauthorized = await _verify_or_401()
        if unauthorized:
            return unauthorized
        if relay_warmup is None:
            return jsonify({"warmed": False, "reason": "relay not configured"}), 200
        try:
            relay_status = await relay_warmup()
        except Exception as exc:
            logger.warning(f"voice relay warm-up failed: {exc!r}")
            return jsonify({"warmed": False}), 502
        return jsonify({"warmed": True, "relay_status": relay_status}), 200

    @bp.route("/voice/delegate/abandon", methods=["POST"])
    async def abandon_delegation():
        unauthorized = await _verify_or_401()
        if unauthorized:
            return unauthorized
        body = await request.get_json()
        ticket, call_id = body["ticket"], body["call_id"]
        logger.info(f"voice call {fingerprint(ticket)}: relay abandoned delegation {call_id}")
        try:
            await ephemeral_store.set(abandoned_key(digest_key, ticket, call_id), {"abandoned": True},
                                      ttl_s=_LATE_ANSWER_TTL_S)
            await _post_claimed(ticket, call_id)
        except Exception:
            logger.error(f"voice call {fingerprint(ticket)}: posting the abandoned answer to {call_id} failed", exc_info=True)
        return jsonify({"ok": True}), 200

    return bp
