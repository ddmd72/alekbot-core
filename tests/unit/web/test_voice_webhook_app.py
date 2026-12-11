import pytest
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from unittest.mock import AsyncMock, MagicMock

from quart import Quart

from src.domain.voice_mode import VoiceMode
from src.web.voice_webhook_app import create_voice_webhook_blueprint
from tests.support.voice_callback import callback_ref_for, ticket_of
from tests.support.voice_tickets import open_ticket, seal_ticket, ticket_key as ticket_key_of

# One cipher for every blueprint in this file, so a test can seal or open the pending record's ticket and build the
# callback reference (`ref`) the Twilio callbacks carry instead of the raw ticket (F19).
_CIPHER = AesGcmTestCipher()


async def _ref(ticket: str) -> str:
    """The `ref` query value `/voice/inbound-status` puts in the callback URLs for `ticket`."""
    return await callback_ref_for(_CIPHER, ticket)


def _persona_factory(instructions="you are Lelik.\n<!-- CACHE_BOUNDARY -->\ndynamic"):
    """`lelik_agent_provider(user_id)` -> an agent double whose session_config() returns
    instructions + tools, same shape as LelikAgent.session_config()."""
    agent = AsyncMock()
    agent.session_config.return_value = {"instructions": instructions, "tools": []}
    return AsyncMock(return_value=agent), agent


@pytest.fixture
def deps():
    user_repository = AsyncMock()
    ephemeral_store = AsyncMock()
    alert_sink = AsyncMock()
    notification_service = AsyncMock()
    lelik_agent = AsyncMock()
    lelik_agent_factory = AsyncMock(return_value=lelik_agent)
    return (
        user_repository,
        ephemeral_store,
        alert_sink,
        notification_service,
        lelik_agent,
        lelik_agent_factory,
    )


def _app(deps):
    user_repository, ephemeral_store, alert_sink, notification_service, _, lelik_agent_factory = deps
    app = Quart(__name__)
    app.register_blueprint(create_voice_webhook_blueprint(
        user_repository=user_repository,
        ephemeral_store=ephemeral_store,
        alert_sink=alert_sink,
        notification_service=notification_service,
        lelik_agent_provider=lelik_agent_factory,
        answer_url="https://main.example.com/voice/answer",
        # FIX I3 (final whole-branch review): the Twilio-facing routes now verify
        # the X-Twilio-Signature header via an injected async callable, the same
        # shape voice_control_plane_app injects its OIDC verifier. Mechanical
        # adaptation to a new REQUIRED dependency; no assertion in this file changed.
        signature_verifier=AsyncMock(return_value=True), cipher=_CIPHER, digest_key=b"k" * 32
    ))
    return app


@pytest.mark.asyncio
async def test_unbound_number_rejected_and_alerted_before_any_callback(deps):
    user_repository, ephemeral_store, alert_sink, notification_service, lelik_agent, _ = deps
    user_repository.get_user_by_platform_id.return_value = None

    app = _app(deps)
    client = app.test_client()
    response = await client.post("/voice/auth", form={"From": "+15550101"})

    body = (await response.get_data()).decode()
    assert "<Reject" in body
    user_repository.get_user_by_platform_id.assert_awaited_once_with("phone", "+15550101")
    alert_sink.post.assert_awaited_once()
    ephemeral_store.set.assert_not_called()
    lelik_agent.execute.assert_not_called()
    notification_service.notify_raw.assert_not_called()


@pytest.mark.asyncio
async def test_bound_number_mints_ticket_and_parks_callback_without_originating(deps):
    """The callback must not be placed while the caller's line is still on this dial:
    the carrier refuses the second call and the user gets a missed-call SMS. /voice/auth
    only parks it under the inbound CallSid."""
    user_repository, ephemeral_store, alert_sink, notification_service, lelik_agent, lelik_agent_factory = deps
    user_repository.get_user_by_platform_id.return_value = MagicMock(user_id="u1", account_id="a1")
    ephemeral_store.get.return_value = None  # no existing one-call marker
    ephemeral_store.set_if_absent.return_value = True  # so the atomic claim takes it

    app = _app(deps)
    client = app.test_client()
    response = await client.post("/voice/auth", form={"From": "+15550101", "CallSid": "CAin"})

    body = (await response.get_data()).decode()
    assert "<Say>" in body and "<Hangup" in body
    assert "<Reject" not in body

    set_calls = {c.args[0]: (c.args[1], c.kwargs["ttl_s"]) for c in ephemeral_store.set.await_args_list}
    ticket_key = next(key for key in set_calls if key.startswith("voice_ticket:"))
    assert set_calls[ticket_key][0] == {"user_id": "u1", "account_id": "a1"}
    # Marker at the short TTL while only parked, written by the atomic claim (its only write).
    ephemeral_store.set_if_absent.assert_awaited_once()
    claim = ephemeral_store.set_if_absent.await_args
    assert claim.args[0] == "voice_one_call:u1" and claim.kwargs["ttl_s"] == 300
    assert "voice_one_call:u1" not in set_calls
    pending, _ = set_calls["voice_pending_callback:CAin"]
    # The parked record names the same ticket the stored ticket record is keyed by (sealed, never raw).
    parked_ticket = await open_ticket(_CIPHER, "voice_pending_callback:CAin", pending)
    assert ticket_key == ticket_key_of(parked_ticket)
    assert {k: v for k, v in pending.items() if k != "ticket_ct"} == {
        "user_id": "u1", "account_id": "a1", "to_number": "+15550101",
    }

    lelik_agent_factory.assert_not_called()
    lelik_agent.execute.assert_not_called()
    notification_service.notify_raw.assert_not_called()
    alert_sink.post.assert_not_called()


@pytest.mark.asyncio
async def test_dial_without_call_sid_is_rejected(deps):
    user_repository, ephemeral_store, _, _, _, _ = deps
    user_repository.get_user_by_platform_id.return_value = MagicMock(user_id="u1", account_id="a1")
    ephemeral_store.get.return_value = None

    response = await _app(deps).test_client().post("/voice/auth", form={"From": "+15550101"})

    assert "<Reject" in (await response.get_data()).decode()
    ephemeral_store.set.assert_not_called()


async def _pending(ticket: str = "t1"):
    """The record /voice/auth parks under `voice_pending_callback:CAin` for `ticket`."""
    return {"ticket_ct": await seal_ticket(_CIPHER, "voice_pending_callback:CAin", ticket),
            "user_id": "u1", "account_id": "a1", "to_number": "+15550101"}


@pytest.mark.asyncio
async def test_inbound_completed_originates_the_parked_callback(deps):
    _, ephemeral_store, alert_sink, notification_service, lelik_agent, lelik_agent_factory = deps
    # "." is outside the reference's URL-safe base64 alphabet, so this ticket can appear in the reference only by
    # leaking verbatim, never by chance inside the random ciphertext (a bare "t1" sometimes did).
    ticket = "t1.parked"
    ephemeral_store.get_and_delete.return_value = await _pending(ticket)

    response = await _app(deps).test_client().post(
        "/voice/inbound-status", form={"CallSid": "CAin", "CallStatus": "completed"},
    )

    assert response.status_code == 200
    ephemeral_store.get_and_delete.assert_awaited_once_with("voice_pending_callback:CAin")
    # Marker extended to the full call window once the callback is really going out.
    marker = [c for c in ephemeral_store.set.await_args_list if c.args[0] == "voice_one_call:u1"]
    assert marker and marker[-1].kwargs["ttl_s"] == 3600
    lelik_agent_factory.assert_awaited_once_with("u1")
    lelik_agent.execute.assert_awaited_once()
    callback_ref = lelik_agent.execute.await_args.kwargs["callback_ref"]
    assert ticket not in callback_ref
    assert await ticket_of(_CIPHER, callback_ref) == ticket
    assert lelik_agent.execute.await_args.kwargs["answer_url"] == "https://main.example.com/voice/answer"
    assert lelik_agent.execute.await_args.kwargs["to_number"] == "+15550101"
    notification_service.notify_raw.assert_awaited_once()
    assert notification_service.notify_raw.await_args.kwargs["user_id"] == "u1"
    alert_sink.post.assert_not_called()


@pytest.mark.asyncio
async def test_duplicate_inbound_status_places_no_second_call(deps):
    _, ephemeral_store, _, notification_service, lelik_agent, _ = deps
    ephemeral_store.get_and_delete.return_value = None  # already claimed

    response = await _app(deps).test_client().post(
        "/voice/inbound-status", form={"CallSid": "CAin", "CallStatus": "completed"},
    )

    assert response.status_code == 200
    lelik_agent.execute.assert_not_called()
    notification_service.notify_raw.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("call_status", ["initiated", "ringing", "in-progress"])
async def test_non_terminal_inbound_status_is_ignored(deps, call_status):
    _, ephemeral_store, _, _, lelik_agent, _ = deps

    await _app(deps).test_client().post(
        "/voice/inbound-status", form={"CallSid": "CAin", "CallStatus": call_status},
    )

    ephemeral_store.get_and_delete.assert_not_called()
    lelik_agent.execute.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("call_status", ["no-answer", "busy", "failed", "canceled"])
async def test_dial_that_never_completed_releases_without_calling_back(deps, call_status):
    _, ephemeral_store, _, _, lelik_agent, _ = deps
    ephemeral_store.get_and_delete.return_value = await _pending()

    await _app(deps).test_client().post(
        "/voice/inbound-status", form={"CallSid": "CAin", "CallStatus": call_status},
    )

    deleted = {c.args[0] for c in ephemeral_store.delete.await_args_list}
    assert deleted == {ticket_key_of("t1"), "voice_one_call:u1"}
    lelik_agent.execute.assert_not_called()


@pytest.mark.asyncio
async def test_origination_failure_releases_ticket_and_marker_and_alerts(deps):
    """If lelik_agent.execute() raises (network blip, agent error, ...), the ticket
    and one-call marker must not be left stuck for up to one_call_ttl_s - the
    mint-side counterpart to submit_transcript's release-on-failure guarantee
    (commit d1dd648). The caller has already hung up, so there is no TwiML to
    apologise with - an alert and a clean 200 to Twilio."""
    _, ephemeral_store, alert_sink, notification_service, lelik_agent, _ = deps
    ephemeral_store.get_and_delete.return_value = await _pending()
    lelik_agent.execute.side_effect = RuntimeError("origination boom")

    response = await _app(deps).test_client().post(
        "/voice/inbound-status", form={"CallSid": "CAin", "CallStatus": "completed"},
    )

    assert response.status_code == 200
    deleted = {c.args[0] for c in ephemeral_store.delete.await_args_list}
    assert deleted == {ticket_key_of("t1"), "voice_one_call:u1"}
    alert_sink.post.assert_awaited_once()
    notification_service.notify_raw.assert_not_called()


@pytest.mark.asyncio
async def test_second_call_refused_while_one_already_in_flight(deps):
    user_repository, ephemeral_store, alert_sink, notification_service, lelik_agent, _ = deps
    user_repository.get_user_by_platform_id.return_value = MagicMock(user_id="u1", account_id="a1")
    ephemeral_store.get.return_value = {"in_flight": True}

    app = _app(deps)
    client = app.test_client()
    response = await client.post("/voice/auth", form={"From": "+15550101"})

    body = (await response.get_data()).decode()
    assert "<Reject" in body
    lelik_agent.execute.assert_not_called()
    notification_service.notify_raw.assert_not_called()


@pytest.mark.asyncio
async def test_answer_webhook_hangs_up_on_machine_without_opening_session():
    user_repository = AsyncMock()
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}
    persona_factory, _ = _persona_factory()

    app = Quart(__name__)
    app.register_blueprint(create_voice_webhook_blueprint(
        user_repository=user_repository,
        ephemeral_store=ephemeral_store,
        alert_sink=AsyncMock(),
        notification_service=AsyncMock(),
        lelik_agent_provider=persona_factory,
        answer_url="https://main.example.com/voice/answer",
        signature_verifier=AsyncMock(return_value=True),
        relay_stream_url="wss://relay.example.com/", cipher=_CIPHER, digest_key=b"k" * 32
    ))
    client = app.test_client()

    response = await client.post(f"/voice/answer?ref={await _ref('t1')}", form={"CallSid": "CA1", "AnsweredBy": "machine_end_beep"})

    body = (await response.get_data()).decode()
    assert "<Hangup" in body
    assert "<Connect" not in body
    persona_factory.assert_not_called()


@pytest.mark.asyncio
async def test_answer_webhook_assembles_persona_and_streams_on_human_pickup():
    user_repository = AsyncMock()
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}
    persona_factory, agent = _persona_factory()

    app = Quart(__name__)
    app.register_blueprint(create_voice_webhook_blueprint(
        user_repository=user_repository,
        ephemeral_store=ephemeral_store,
        alert_sink=AsyncMock(),
        notification_service=AsyncMock(),
        lelik_agent_provider=persona_factory,
        answer_url="https://main.example.com/voice/answer",
        signature_verifier=AsyncMock(return_value=True),
        relay_stream_url="wss://relay.example.com/", cipher=_CIPHER, digest_key=b"k" * 32
    ))
    client = app.test_client()

    response = await client.post(f"/voice/answer?ref={await _ref('t1')}", form={"CallSid": "CA1", "AnsweredBy": "human"})

    body = (await response.get_data()).decode()
    assert "<Connect>" in body
    assert "wss://relay.example.com/" in body
    assert "t1" in body
    persona_factory.assert_awaited_once_with("u1")
    agent.session_config.assert_awaited_once_with(user_id="u1", account_id="a1", mode=VoiceMode.LELIK, lesson=False)
    set_calls = {c.args[0]: c.args[1] for c in ephemeral_store.set.await_args_list}
    assert set_calls[ticket_key_of("t1")]["instructions"] == "you are Lelik.\n<!-- CACHE_BOUNDARY -->\ndynamic"


@pytest.mark.asyncio
async def test_answer_webhook_rejects_when_ticket_not_found():
    """A redeemed/expired/forged ticket has no identity behind it in the
    EphemeralStore - reject the call rather than opening a session with no
    known user_id/account_id."""
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = None
    persona_factory, _ = _persona_factory()

    app = Quart(__name__)
    app.register_blueprint(create_voice_webhook_blueprint(
        user_repository=AsyncMock(),
        ephemeral_store=ephemeral_store,
        alert_sink=AsyncMock(),
        notification_service=AsyncMock(),
        lelik_agent_provider=persona_factory,
        answer_url="https://main.example.com/voice/answer",
        signature_verifier=AsyncMock(return_value=True),
        relay_stream_url="wss://relay.example.com/", cipher=_CIPHER, digest_key=b"k" * 32
    ))
    client = app.test_client()

    response = await client.post(f"/voice/answer?ref={await _ref('unknown')}", form={"CallSid": "CA1", "AnsweredBy": "human"})

    body = (await response.get_data()).decode()
    assert "<Reject" in body
    # Rejected for the missing record, not for an unreadable reference: the ticket behind the ref was looked up.
    ephemeral_store.get.assert_awaited_once_with(ticket_key_of("unknown"))
    persona_factory.assert_not_called()


# =============================================================================
# Final whole-branch review — FIX C1 / I1 / I3
# =============================================================================


def _signed_app(*, ephemeral_store, signature_verifier=None, public_base_url=""):
    """Blueprint wired the way main.py wires it, for the Twilio-facing seams."""
    app = Quart(__name__)
    app.register_blueprint(create_voice_webhook_blueprint(
        user_repository=AsyncMock(),
        ephemeral_store=ephemeral_store,
        alert_sink=AsyncMock(),
        notification_service=AsyncMock(),
        lelik_agent_provider=_persona_factory()[0],
        answer_url="https://main.example.com/voice/answer",
        signature_verifier=signature_verifier or AsyncMock(return_value=True),
        relay_stream_url="wss://relay.example.com/", cipher=_CIPHER, digest_key=b"k" * 32,
        public_base_url=public_base_url,
    ))
    return app


@pytest.mark.asyncio
async def test_answer_reads_ticket_from_query_string_as_lelik_agent_actually_sends_it():
    """FIX C1 — the producer/consumer seam neither side's tests crossed.

    `LelikAgent.execute` builds the callback URL as
    `f"{answer_url}?{urlencode({'ref': callback_ref})}"` (F19: the ticket's
    ciphertext, never the raw ticket); Twilio POSTs its own fields (CallSid,
    AnsweredBy, ...) in the BODY and leaves that query string untouched.
    Reading the ticket from `await request.form` therefore resolved an empty
    ticket on every real call and rejected all of them. This test constructs
    the request exactly as Twilio delivers it: the reference in the query
    string ONLY, never in the form body.
    """
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}

    client = _signed_app(ephemeral_store=ephemeral_store).test_client()
    response = await client.post(
        f"/voice/answer?ref={await _ref('real-ticket')}",
        form={"CallSid": "CA1", "AnsweredBy": "human", "From": "+15550101"},
    )

    body = (await response.get_data()).decode()
    assert "<Connect>" in body
    ephemeral_store.get.assert_awaited_once_with(ticket_key_of("real-ticket"))


@pytest.mark.asyncio
async def test_answer_does_not_read_the_ticket_from_the_form_body():
    """The other half of FIX C1's seam: a ticket or reference that arrives ONLY
    in the POST body (the shape the route used to read) must not resolve. This
    is what keeps a future edit from quietly reverting to a form read — with
    both readers in place the bug would be invisible again. With no reference
    in the query the call is refused before any ticket is looked up (F19)."""
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = None

    client = _signed_app(ephemeral_store=ephemeral_store).test_client()
    response = await client.post(
        "/voice/answer",
        form={"CallSid": "CA1", "AnsweredBy": "human", "ticket": "body-only", "ref": await _ref("body-only")},
    )

    body = (await response.get_data()).decode()
    assert "<Reject" in body
    ephemeral_store.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_machine_detection_releases_ticket_and_one_call_marker():
    """FIX I1(a) — voicemail ends the call, so it must end the one-call window.

    The AMD branch used to hang up without deleting either key, stranding the
    caller behind `voice_one_call:{user_id}` for up to `one_call_ttl_s`
    (default 3600s) with no way to know why. Same two keys, same release
    pattern as the persona-assembly failure handler.
    """
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}

    client = _signed_app(ephemeral_store=ephemeral_store).test_client()
    response = await client.post(
        f"/voice/answer?ref={await _ref('t1')}", form={"CallSid": "CA1", "AnsweredBy": "machine_end_beep"},
    )

    body = (await response.get_data()).decode()
    assert "<Hangup" in body
    assert "<Connect" not in body

    deleted = {c.args[0] for c in ephemeral_store.delete.await_args_list}
    assert deleted == {ticket_key_of("t1"), "voice_one_call:u1"}


@pytest.mark.asyncio
@pytest.mark.parametrize("call_status", ["completed", "no-answer", "busy", "failed", "canceled"])
async def test_status_callback_releases_both_keys_on_terminal_status(call_status):
    """FIX I1(b) — `/voice/status` did not exist at all.

    `TwilioTelephonyAdapter` subscribes to the status callbacks and
    `_build_lelik` points at this URL, so every one of them 404'd. The case
    this route exists for is a callback that is dialed but never answered
    (rings out / busy / carrier failure): it reaches neither `/voice/answer`
    nor `/voice/submit-transcript`, so nothing else can release the marker.
    """
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}

    client = _signed_app(ephemeral_store=ephemeral_store).test_client()
    response = await client.post(
        f"/voice/status?ref={await _ref('t1')}", form={"CallSid": "CA1", "CallStatus": call_status},
    )

    # Twilio does not parse TwiML from a status callback — a bare 200 is the contract.
    assert response.status_code == 200
    deleted = {c.args[0] for c in ephemeral_store.delete.await_args_list}
    assert deleted == {ticket_key_of("t1"), "voice_one_call:u1"}


@pytest.mark.asyncio
@pytest.mark.parametrize("call_status", ["initiated", "ringing", "in-progress"])
async def test_status_callback_ignores_non_terminal_statuses(call_status):
    """Releasing on `ringing` would free the one-call marker while the call is
    still live, which is the opposite of what the marker is for."""
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}

    client = _signed_app(ephemeral_store=ephemeral_store).test_client()
    response = await client.post(
        f"/voice/status?ref={await _ref('t1')}", form={"CallSid": "CA1", "CallStatus": call_status},
    )

    assert response.status_code == 200
    ephemeral_store.delete.assert_not_called()


@pytest.mark.asyncio
async def test_status_callback_is_idempotent_when_ticket_already_released():
    """`/voice/answer` (AMD), the persona-failure handler and
    `/voice/session-config` all consume the ticket too, and Twilio retries
    callbacks — arriving after the release must be a no-op, not a crash."""
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = None

    client = _signed_app(ephemeral_store=ephemeral_store).test_client()
    response = await client.post(
        f"/voice/status?ref={await _ref('t1')}", form={"CallSid": "CA1", "CallStatus": "completed"},
    )

    assert response.status_code == 200
    ephemeral_store.delete.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path,form",
    [
        ("/voice/auth", {"From": "+15550101"}),
        ("/voice/answer?ref=r1", {"CallSid": "CA1", "AnsweredBy": "human"}),
        ("/voice/status?ref=r1", {"CallSid": "CA1", "CallStatus": "completed"}),
        ("/voice/inbound-status", {"CallSid": "CA1", "CallStatus": "completed"}),
    ],
)
async def test_every_twilio_route_rejects_an_invalid_signature(path, form):
    """FIX I3 — all three routes accepted any POST from anyone before this.

    Every other external entry point in the repo authenticates its caller
    (Slack signature, Telegram webhook secret, /worker OIDC); these did not.
    """
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}

    client = _signed_app(
        ephemeral_store=ephemeral_store,
        signature_verifier=AsyncMock(return_value=False),
    ).test_client()
    response = await client.post(path, form=form)

    assert response.status_code == 403
    # Rejected before any state was read or written.
    ephemeral_store.get.assert_not_called()
    ephemeral_store.set.assert_not_called()
    ephemeral_store.delete.assert_not_called()


@pytest.mark.asyncio
async def test_signature_verifier_receives_the_full_external_url_including_query_string():
    """Twilio's HMAC covers the URL it POSTed to, and the callback reference
    lives in that query string — so the verifier must be handed the external `https://`
    URL with the query intact, not Cloud Run's internal `http://` view of it.
    The scheme and host come from the service's public base (main.py passes it);
    a forwarded host is never trusted (`test_voice_webhook_trusted_url.py`).
    """
    ephemeral_store = AsyncMock()
    ephemeral_store.get.return_value = {"user_id": "u1", "account_id": "a1"}
    verifier = AsyncMock(return_value=True)
    ref = await _ref("t1")

    client = _signed_app(
        ephemeral_store=ephemeral_store, signature_verifier=verifier,
        public_base_url="https://main.example.com",
    ).test_client()
    await client.post(
        f"/voice/answer?ref={ref}",
        form={"CallSid": "CA1", "AnsweredBy": "human"},
        headers={"X-Twilio-Signature": "sig-abc"},
    )

    url, form_params, signature = verifier.await_args.args
    assert url == f"https://main.example.com/voice/answer?ref={ref}"
    assert form_params == {"CallSid": "CA1", "AnsweredBy": "human"}
    assert signature == "sig-abc"
