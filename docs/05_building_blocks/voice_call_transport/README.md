<!-- human-doc
about:
  relay_main.py
  src/handlers/media_stream_handler.py
  src/handlers/sfu_stream_handler.py
  src/handlers/call_control_handler.py
  src/services/call_control_hub.py
  src/services/voice_call_setup_service.py
  src/domain/voice_control_protocol.py
  src/domain/media_room_*.py
  src/domain/sfu_packet.py
  src/domain/pcm_*.py
  src/domain/paced_audio_outlet.py
  src/domain/inbound_gap_tracker.py
  src/domain/voice_audio_*.py
  src/domain/voice_playback_tracker.py
  src/domain/voice_relay_call_options.py
  src/domain/voice_ticket_keys.py
  src/domain/voice_callback_ref.py
  src/domain/voice_auth_decision.py
  src/domain/voice_amd.py
  src/ports/call_control_plane_port.py
  src/ports/telephony_port.py
  src/ports/media_room_port.py
  src/adapters/http_call_control_plane_adapter.py
  src/adapters/twilio_telephony_adapter.py
  src/adapters/cloudflare_sfu_adapter.py
  src/web/voice_control_plane_app.py
  src/web/voice_webhook_app.py
  src/web/twilio_signature_verifier.py
  src/web/voice_web_call_app.py
  src/web/voice_web_call_media.py
  src/web/static/
  scripts/voice/
-->
# Voice Call Transport

## What it is for

A voice call needs more than a conversation. Somebody has to decide who may start a call and how many can run at once.
Audio has to travel from a phone or a browser to a service that can hold a long connection. And the service holding the
call has to talk to the main system, which keeps everything durable. This block is all of that plumbing; the
conversation itself is [voice companion](../voice_companion/README.md).

It covers four things: admission (a one-time ticket and a rule of one live call per user), the two ways audio arrives
(a phone call through Twilio, and a web call from the Cabinet through Cloudflare's media network), the relay service that
ends both and bridges them to the speech provider, and two small channels: one from the page to the relay for buttons and
live text, and one from the relay to the main service for configuration, transcripts and delegations.

## How it fits

- **The relay is its own service.** An open audio socket is one very long request, which does not suit the main service,
  so calls live in a separate service that holds nothing but the call in flight. All stored state stays with the main
  service. See [topology](../../07_deployment/TOPOLOGY.md).
- **The conversation is handed over.** Both transports give the voice companion the same three things: a ticket, an
  inbound audio stream and a way to send audio back.
- **The Cabinet** starts web calls and shows the call page, and it applies the passkey rule for starting them. See
  [account security](../account_security/README.md) and [user Cabinet](../user_cabinet/README.md).
- **Twilio** supplies the phone number, the webhooks and the media stream. **Cloudflare** supplies the web call's media
  room.
- **Secrets at rest.** Tickets are never stored raw. See [secrets at rest](../secrets_at_rest/README.md).

## How it works

**A call is a one-time ticket.** The main service creates a random ticket and prepares everything the call needs. The
relay learns the ticket from the phone stream's first message or from the media room's connection address, and trades it,
once, for the call's configuration. An unknown or already used ticket ends the call before any provider session opens.
Next to the ticket sits the one-call marker: one live call per user, whether phone or web. Every failure path releases it
so a user is never locked out by a broken start.

**Phone: we always call back.** Caller ID is only a claim; ringing the real subscriber is the test. So the incoming dial
is never the call. The system checks the signature, resolves the number to a user, says it is calling back and hangs up.
When the incoming leg ends, it dials the user back through Twilio, and the answered callback connects to the relay. The
callback goes out only after the first leg ended, because doing it earlier raced the caller's own line. A voicemail
verdict is recorded so an answering machine is not treated as the owner.

**Web: wideband audio over a media network.** A phone call is narrow and costs per minute; the same model hears much
better over wideband audio, at negligible transport cost. A web call starts from the Cabinet, which creates a room, and
the media network itself dials the relay with the microphone on one connection and Lelik's voice on another; the relay
pairs the two and starts the conversation. The browser never sees the ticket; it holds a separate control token. The page
must stay on screen, because a browser cannot hold a call with the screen off, so the phone path remains the hands-free
option. A user with a passkey must have shown it recently before a web call starts.

**Replacing calls.** A new call may replace a running web call, from the web or from a phone dial. Nothing replaces a
running phone call.

**Outgoing audio is paced.** The provider sends audio faster than real time, so the relay releases it at the speed of
speech. "Played" means handed to the other side, which is what interruptions measure against, so the phone and the web
behave alike. An idle web track is fed silence, because the media network drops a track that gets no packets.

**The relay talks to the main service over an authenticated line.** It redeems the ticket, submits the transcript at the
end, and asks the main service to run each trip to Alek. A locked account is refused at redemption.

**The control channel.** The call page opens a socket to the same relay process that runs its call. Over it travel the
Ask and position buttons, the one automatic position at the start of a plain call (offered only when the call asks for
it), live call text, and a signal that the page has started listening to Lelik. The web greeting waits
for that signal, with a limit, so it is not over before the browser can hear it.

**The relay needs a warm start.** Its cold start is slower than the media network's patience, and the scheduler cannot
call it directly, so a scheduler job calls the main service, which pokes the relay.

## Principles and what must never break

- **A ticket is a bearer credential for one redemption.** It is never stored raw: stored keys are digests, handed-out
  records are encrypted, logs carry fingerprints. One known exception, accepted by the owner and not to be raised again:
  the media network's connection address carries the ticket, so a ticket read from a log during a live call could be used
  to speak into that call, though not to hear it.
- **The callback is the proof.** Never trust the incoming number to mean the caller.
- **One live call per user, and a stuck marker locks the user out.** So every failure releases it, and a marker is
  released only by the call that holds it, except on the phone path, where nothing can replace the call, so a release
  there is always the holder's own.
- **On the web, the full marker lifetime is earned only when the relay arrives.** Otherwise a call that never connects
  would block the user for as long as a whole call may last.
- **Twilio signatures are checked over the public address.** The address is rebuilt from the configured public base; no
  request header chooses the host.
- **The relay stays at one instance.** The media network's two connections and the page's control connection must land on
  the same process, and the pairing lives in memory. Scaling means shards, not more instances.
- **The public sockets are defensive.** They bound how many unauthenticated connections wait, how long a first message may
  take, the shape of a ticket, and the size and rate of frames.
- **Attaching the web agent is all or nothing.** A partial success is a failure, and anything already made is closed.
- **A web call exists only when it is configured.** It needs the media network's credentials, a relay address and Twilio
  too, because Lelik exists only with telephony.
- **The call page is never cached.**

## Decisions behind it

- [Voice web transport RFC](../../10_rfcs/VOICE_WEB_TRANSPORT_RFC.md) and the
  [decision to use a media network](../../04_solution_strategy/decisions/voice_web_transport_cloudflare_sfu.md).
- [Control channel RFC](../../10_rfcs/VOICE_CALL_CONTROL_CHANNEL_RFC.md): the channel, the dead-peer watchdog,
  replacing a call.
- [Voice companion RFC](../../10_rfcs/VOICE_COMPANION_RFC.md): the callback identity and the relay as its own service.
- [Secrets at rest RFC](../../10_rfcs/SECRETS_AT_REST_RFC.md): tickets as digests and ciphertext.
- Evidence: [phone audio](../../04_solution_strategy/decisions/voice_spike_02_mulaw_e2e.md),
  [latency](../../04_solution_strategy/decisions/voice_spike_03_latency.md).
- [Service identities](../../04_solution_strategy/decisions/runtime_service_accounts.md) and
  [session lifetimes](../../04_solution_strategy/decisions/cabinet_device_session_lifetimes.md).
- Operations: the [schedulers procedure](../../07_deployment/SCHEDULERS.md) holds the warm-up job.

## Where to start reading

- `src/handlers/sfu_stream_handler.py`: pairing, pacing, re-attach, dead peer.
- `src/web/voice_web_call_app.py`: web start, connect, hangup, replacement.
- `src/web/voice_webhook_app.py`: the phone path from dial to stream.
- `src/services/voice_call_setup_service.py`: ticket, marker, release on failure.
- `src/web/voice_control_plane_app.py`: what the relay asks of the main service.
