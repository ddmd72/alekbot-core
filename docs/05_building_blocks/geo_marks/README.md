<!-- human-doc
about:
  src/domain/geo_mark.py
  src/services/geo_mark_service.py
  src/services/geo_mark_turn_task.py
  src/composition/geo_mark_setup.py
  src/web/geo_mark_app.py
  src/web/static/geo.html
  src/ports/reverse_geocoding_port.py
  src/adapters/google_geocoding_adapter.py
-->
# Geo Marks

## What it is for

Sometimes the owner wants the assistant to know where they are right now: to answer "what is near me", to plan a route,
to explain a street. A geo mark is a position the owner shares on purpose, turned into one event in the conversation that
the model can read. It is the owner's act, every time. Nothing is collected in the background.

There are three doors. In a Slack direct message the owner asks for a mark and receives a one-time link to a small
browser page that reads the device's position. In Telegram the owner simply sends a location pin. On Lelik's call page
there is a share button. Each door produces a fix from the owner's device; the block looks up the nearest address and
the landmarks and areas around it, and the result reaches the model as text.

What it is not. It is not tracking. There is no movement journal, no stored collection of marks, and the bot never asks
for one; with no recent mark it works from the owner's home. A mark is also not evidence of where the owner is later: the
text itself says so, and the model judges age for itself. The fixed home location used elsewhere in prompts is a
separate, deliberately deferred privacy question.

## How it fits

- **Conversation sessions.** The mark lives only as history text in the session of the channel it was shared in; each
  channel has its own session. See [conversation sessions](../conversation_sessions/README.md). Because the consolidator
  reads every user-role message as the owner's words, a mark can be extracted from like any other message. See
  [consolidation](../consolidation/README.md).
- **Chat platforms.** The Slack and Telegram doors enter through the usual platform adapters. See
  [chat platforms](../chat_platforms/README.md).
- **Voice.** The call page's door sends the mark over the call's control channel as one note in that call only. See
  [voice companion](../voice_companion/README.md) and [voice call transport](../voice_call_transport/README.md).
- **Background work.** A Slack mark with a question attached is run later as a background turn. See
  [background work](../background_work/README.md).
- **Google.** The address lookup goes to Google's geocoding service.

## How it works

**Slack.** The owner writes the geo command in a direct message, optionally with a question. The system issues a link with
a random identifier and stores only a digest of it for a short time, together with where the answer must land. The owner
opens the link; opening it consumes nothing, so a link preview or a reload is harmless. The page asks the browser for a
fresh high-accuracy position and posts it back. Only then is the link redeemed, exactly once. The system looks up the
place, posts a one-line confirmation, and either saves the mark to the session as a user and model pair, or, when a
question came with it, queues a normal chat turn in which the mark is placed in front of the question.

**Telegram.** A plain location pin becomes a mark at once, recorded in the chat's session. A pin cannot carry text, so
there is never a turn; the owner's next message is an ordinary turn that sees the mark in history. Venues, live locations
and forwarded locations are not taken as marks.

**Lelik.** The share button sends the position to the relay, which looks up the address and inserts one note into the
running call. The note exists only inside that call.

**Lelik, at call start.** The owner may turn on a switch in the Cabinet that sends the position once at the start of
Lelik or interpreter call started from the native app (never a tutor call, and never a call from the web
page: it would add a permission prompt at every call, and the page has the share button). The app sends it by itself,
once per call, when the control channel opens; the relay holds it until the call's session is open and takes at most one. The note says the
position was sent by the setting and is background, not something the owner asked to be used. Like every call note it is
never stored. The switch is off by default and applies from the next call. On an interpreter call the position also
picks the language to translate into (the country's main language), unless the caller already set the pair.

**Where a call was made from.** When a companion call leaves a note, the place of the call goes with it to the owner's
memory inbox: the address and areas of the call-start position, else of the last position the owner shared on the call,
in words and never as coordinates. It is not a mark and never reaches the chat; it becomes memory only if the owner
confirms it. See [voice companion](../voice_companion/README.md).

**The lookup.** A reverse geocoding service returns the nearest address plus nearby landmarks and areas, nearest first.
Any failure gives an empty place, and an empty place is a valid mark: the text just says the lookup found nothing.

## Principles and what must never break

- **Sharing is opt-in, always.** No mark exists unless the owner pressed, sent or tapped.
- **A position the owner did not press for is never described as shared on purpose.** The automatic share at call start
  has its own source and note, which say it came from the owner's setting.
- **Almost nothing is stored.** The only stored thing is a short-lived link record. The mark itself is history text.
- **The mark text describes, never commands.** It is saved in a user message, and the consolidator reads those as the
  owner's own words, so a rule written there would become a standing directive. Only the note inside a running call, which
  is never saved, may state a rule.
- **Roles alternate.** A mark without a turn is always a pair of a user and a model message, never a lone user message,
  because some providers reject two user messages in a row.
- **The owner's own text is never rendered into the mark.** It stays its own message part, word for word.
- **A failed lookup never fails a mark.**
- **No coordinates, addresses, place names or raw link identifiers in logs.** Logs carry only the source, a coarse accuracy
  band and a yes or no for the address.
- **A link is a capability, so every refusal looks the same.** Unknown, expired and used links are indistinguishable.
- **Direct message only.** In a shared channel any member could post forged coordinates into the owner's session, and
  the resulting address would be posted publicly.
- **The page never asks the browser about permissions first.** Some in-app browsers report a denial while positioning still
  works, so the page simply asks for the position.
- **The queued turn re-authorises the user.** A link can outlive revoked access.
- **A geocoding setup that is missing is silent.** If the service is not enabled for the key, marks lose their address and
  only a warning log shows it. The voice relay needs the same key.
- **Place descriptions are reference points.** The wording says the position is beside a landmark, never that the owner is
  at it.

## Decisions behind it

- [Geo marks RFC](../../10_rfcs/GEO_MARKS_RFC.md): the design and the owner's rulings, now a point-in-time record.
- [Home location tradeoff](../../04_solution_strategy/decisions/user_location_pii_tradeoff.md).
- [System turn fingerprint RFC](../../10_rfcs/SYSTEM_TURN_FINGERPRINT_RFC.md): how code text in user turns is marked.
- [Voice control channel RFC](../../10_rfcs/VOICE_CALL_CONTROL_CHANNEL_RFC.md): the call page's door.
- The queued turn's task is listed in the [schedulers procedure](../../07_deployment/SCHEDULERS.md).

## Where to start reading

- `src/domain/geo_mark.py`: what a mark is and what the model reads.
- `src/services/geo_mark_service.py`: issuing, redeeming and saving, the Slack flow in one place.
- `src/web/geo_mark_app.py`: the page, its headers and the checks on the position post.
- `src/adapters/google_geocoding_adapter.py`: the lookup and its failure modes.
- `src/handlers/conversation_handler.py`: the command and the pin handlers.
