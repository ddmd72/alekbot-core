<!-- human-doc
about:
  relay_main.py
  src/services/voice_session_service.py
  src/services/voice_resume_service.py
  src/services/tutor_pace_service.py
  src/services/call_text_file_service.py
  src/services/coaching_types/learning/tutor_call_handoff_service.py
  src/services/lelik_persona_service.py
  src/services/lelik_manner_service.py
  src/ports/realtime_session_port.py
  src/adapters/openai_realtime_adapter.py
  src/adapters/xai_realtime_adapter.py
  src/domain/voice_speed.py
  src/domain/voice_setting_update.py
  src/agents/lelik_agent.py
  src/agents/lelik_summarizer_agent.py
  src/agents/alek_gateway_agent.py
  src/composition/voice_resume_setup.py
  src/composition/voice_call_summary.py
  src/composition/lelik_manner_setup.py
  src/domain/lelik_context.py
  src/domain/voice_*.py
  src/domain/call_text_*.py
  src/domain/call_local_tool.py
  src/domain/call_handoff.py
  src/domain/remote_tool_server.py
  src/domain/result_links.py
  src/assets/voice/
  scripts/voice/
-->
# Voice Companion (Lelik)

## What it is for

Lelik is the voice of the exocortex. The owner talks to him, by phone or from a web page in the Cabinet, and he talks
back in real time, like a person. He is warm, quick and short, because speech punishes length.

Lelik is deliberately not the whole system. He starts a call knowing a little: the owner's ordinary facts, the recent
conversation in the primary chat, the date and the place. For anything beyond that, such as mail, tasks, documents, the
web or an action, he goes to Alek, which is the owner's name for the text system with all its memory and specialists, and
brings the answer back. This keeps the call fast and the voice light, while the real capability stays in one place.

This block is the call itself: the loop between the audio and a realtime speech provider, what a call is given and may
do, its modes, and what it leaves behind. How the audio and the call's admission reach the loop is another block:
[voice call transport](../voice_call_transport/README.md).

What it is not. Lelik is not a text agent and is never a delegation target for Smart. He has no memory of his own and
writes no facts.

## How it fits

- **Two processes.** The relay is a separate service that holds the audio and the connection to the speech provider and
  keeps nothing beyond the call in flight. The main service holds everything durable and every model call except the
  realtime one: it prepares the call, runs the trips to Alek, bills, summarises and delivers. They meet only on a few
  authenticated routes. See [topology](../../07_deployment/TOPOLOGY.md).
- **Two speech providers behind one port.** The session loop never asks which provider it is talking to. What differs
  is declared by each provider adapter and by a profile, never branched on.
- **Alek.** A trip to Alek goes through a gateway that hands the request to the owner's normal Smart orchestrator, so
  the answer has memory behind it. See [Smart orchestrator](../smart_orchestrator/README.md).
- **Memory and chat.** A companion call in which the caller brought something worth remembering writes one note in the
  primary chat history, which is not posted to the chat itself: the next turn and the next call read it, and the Cabinet shows the call record; a call that was only a lookup or a greeting writes nothing. Memory never learns from that note
  directly: the note and the place the call was made from go to the owner's memory inbox in the Cabinet, where the owner
  marks each claim true or not true. See [memory](../memory/README.md). More can reach the chat afterwards: answers from trips to Alek that the caller never
  heard are posted once after the call ends, and errands the caller asked to send to chat are posted there by Alek. No
  fact is written from a call; whatever reaches memory goes through chat and consolidation. See
  [conversation sessions](../conversation_sessions/README.md) and
  [consolidation](../consolidation/README.md).
- **Drive.** When that feature is switched on, a companion call on the default provider can reach a read-only slice of
  the drive through a per-call token. See
  [remote MCP server](../remote_mcp_server/README.md).
- **Places.** The owner can share a position during a call, or automatically at the start of a plain call by the owner's
  Cabinet switch. See [geo marks](../geo_marks/README.md).

## How it works

**Preparing.** Before audio starts, the main service assembles what the call needs: the persona prompt, the owner's
ordinary facts for the fact domains the owner's settings allow, no standing directives, the recent history of the primary
chat, the provider and the tools. If the persona cannot be built, the call does not open, because a call with an empty
prompt is worse than no call. Which provider is used follows the usual setting levels, so an administrator's change
applies from the next call.

**The loop.** The relay opens the provider session and then listens to two streams: audio from the caller and events from
the provider. The main design question is who decides when Lelik speaks. Some providers reply by themselves and stop when
talked over; the others only reply when told. The loop supports both by a declared turn-ownership property of the
adapter, so a provider decides who speaks, not an if-statement.

**Lelik speaks first.** Every call starts with him. Until he has been asked for his greeting, the caller's audio is simply
dropped so the provider does not treat the silent line before it as the first thing the caller said. A fresh call opens
with a short keyed opening note so that the model reads the silence correctly instead of reading old summaries as the
topic. A resumed call gets neither the greeting note nor a pick-up note.

**Trips to Alek.** Lelik has two tools. One delegates a question to a specialist: memory search, a light web lookup, or
the full Alek. The other sends a request to the chat as an errand: Alek works asynchronously and posts the whole answer in
chat, while Lelik hears only that it was sent. If the caller has spoken again while a trip was running, the late answer is
delivered in whatever way the provider can accept. If the relay stops waiting, the answer still reaches chat, exactly
once, whichever side finishes second. A late failure never reaches chat.

**A manner that follows the talk.** For the users the owner lists, Lelik's tone and role in a companion call on the
default provider move with the conversation, as a living person's do. After each finished turn in which the caller spoke,
the relay sends the talk to the main service, which has a ranker judge every tone and role against it and answers with
the best pair and the persona texts of that pair. The relay puts those texts in place of the old ones, so they hold from
the next reply. It all happens in the background: the voice never waits, and when anything fails Lelik simply stays as he
was. Every call starts in the caller's own persona, word for word.

**Modes.** The ordinary mode is the companion call. Two more modes start from their own web page. The interpreter
translates between two languages and is given nothing that acts, on purpose: no trip to Alek, no chat, no drive, because
a tool that only translates must have nothing that a mistranslated phrase could act on. It has two
exceptions. One is offered only while the owner is setting the language pair, and it changes that pair and nothing else.
The other is his own manner of speaking, its speed and the pause before he answers, below. A call opens with a
default pair that code resolves: the owner's language from the Cabinet (else the conversation language), and the
language to translate into from the place the caller is in, then the Cabinet, then English; saying a pair by voice
replaces it for that call. The tutor is the same session with another persona. Both are limited to one
provider, produce no summary note and are not changed by the owner's language setting.

**How fast he speaks.** Asked to slow down, a speech model only shortens its sentences, while the voice runs on as before.
So in every mode Lelik has a tool that changes the speed of his own voice: a step slower or faster, or all the way at
once. The provider makes the change between two replies, and he tells the caller only what the provider confirmed; if it
could not be done, he says so, and the call goes on. While he interprets, either side may ask, since both hear his voice;
the request is translated as well, because it may have been meant for the other person.
Where a call starts depends on who knows best. A course names the pace for its learner. An ordinary tutor call starts
the way the owner last asked for. Every other call starts at the usual speed. What was asked for during a call goes into
the call's record, so a course can take it into account. More: [voice modes](../../04_solution_strategy/decisions/lelik_voice_modes.md).

**How long he waits.** A short silence is what ends the caller's turn, so somebody looking for a word gets an answer in the
middle of a sentence, and a promise not to interrupt cannot help. A second tool lets Lelik wait longer in this call when he
is asked to hear the caller out, one step or the longest at once, and go back to the usual when asked. The price is that
every answer then comes later by as much, so he never does it unasked. Every call starts with the usual pause and nothing
is remembered, except that a dropped line dialled again is the same talk. Where the provider starts the replies it is told
to wait; where our relay does, the relay waits.

**The lesson.** A tutor bound to an open Learning project does not just talk: Lelik takes a third persona, the teacher
leading a short lesson. Every lesson of a course has such a call, and it is the lesson's homework: the lesson counts
once its own call has come in. The coach writes a sheet for it on the same evening, from what the learner really met:
who Lelik plays and what that person wants, what to look for, and what may be taught. The lesson role plays the scene
first and leaves the first try to the learner. After a real try it helps, then teaches what the sheet gives it, and
plays the scene again with one thing changed. It guards Lelik's own words: the learner's screen shows what he says, so a
phrase he says first can no longer count as recalled. The role is one text for every language: the course says which
language the lesson is held in. An unbound tutor call keeps the free-conversation tutor. The lesson exists on the one
provider that has the tutor mode.

**Which course.** The tutor is one button for every language. With two open courses or more it opens a choice screen with a
card per course, and the second tap on a card starts that course's call: the first only arms it, for three seconds, so a stray touch
calls nobody. With one course the call starts at once. The course called last is
where a call that names none goes, an older app's included; when that one was closed and a single course is left, the call
goes to it. A course that was closed meanwhile is refused with no call
started, never replaced by another, and a dropped lesson goes on only in a call of the same course
([NATIVE_CALL_APP_RFC §5.8](../../10_rfcs/NATIVE_CALL_APP_RFC.md)).

A lesson has two tools: the trip to Alek, and sending the call to the learner's Learning project, in place of the
errand to the chat. The learner may ask Lelik for it at any point in the call, in any words; Lelik answers at once that
the call goes when it ends, and the call goes on. A lesson never reaches the project as Lelik's retelling: the
project's review judges who said a phrase first, which only the call's own text shows. An unbound tutor call keeps
the errand to the chat.

What the call plays depends on where the course stands: the scene of the lesson that still waits for its call; before
the first lesson a talk to hear how the learner speaks; at the end of a unit its final task. The last lesson's call
comes first, then one an earlier lesson still waits for. A call that broke off goes on with its own scene when the
learner rings again within 25 minutes, even if the first half was already sent. When nothing waits, the
learner gets the last scene once more with one thing changed, as practice. Lelik can also tell apart what the learner
has learnt, what is still being learnt and what comes next. The project's review judges the call by the sheet it began
with, and stores only what the learner said themselves as theirs. A weak answer still counts; what the call was for has
to come up.

**Tools the relay answers itself.** Some tools of a call never leave the relay: going over the phrases the learner has
already learnt, and the notebook below. The main service puts everything such a tool needs into the call's setup when
the call starts: what the tool is, the list it serves with its filters, how many items one answer gives, and every
sentence an answer can say. The relay knows only two kinds of such tool, a list it serves a few items at a time and a
note it keeps, and answers both from the call's setup alone, so it never needs to know what a Learning project is.
The move to this shape is finished: the main service writes the setup only the new way and the relay reads only the
new way. A relay must therefore be updated before a main service that no longer writes the old way, or a lesson call
started in between would have no list of learnt phrases.

**How a lesson reaches its project.** A tutor call bound to a Learning project is kept in the owner inbox, in its Lesson
calls box, for a week, and goes to the project only when the owner sends it: by asking Lelik during the call, with the
"To project" button on the call page after it, or with Send on the call in the Cabinet's Inbox tab. All three take one
path on the main service. When a tutor call ends, the relay's end report carries the call's turns, and the main service
keeps them with the sheet the call began with and the call's start time. A call dropped and dialled again within 25
minutes joins the one still waiting unsent, so it stays one call. If the learner asked Lelik, the call is sent right
then. The page's button sends the call that page made, never another one, waiting a few seconds when it is pressed
before the report has arrived. The call goes to the project it opened with, even if another project is bound by the time
it is sent. Either way the project receives the call once: a second press, or the button after asking Lelik, is answered
as done and sends nothing again. A call never sent is dropped after the week, silently. The text sent is the server's
own record of the call, never the lines the page or the app holds, so a reply the caller cut off shows only what was
heard up to the cut.

**A text for the ear.** The page of a tutor call prints what Lelik says, which would turn a listening task into a
reading one. So before he reads such a text Lelik closes it: the page shows a "Listen" mark where the words would stand,
his questions on the text are printed as usual, and when the learner has answered he opens it and the text appears in
that place; if that place is out of view, a small button leads there and the page itself does not jump. He closes the
text again before every further reading. If he forgets, the relay, which knows the words, still keeps back a repeat of
several sentences, but one long sentence said again is printed. A text he forgets to open opens when the call ends. The
call's record holds it all along. Only a tutor call with text on its page has this; an app or page that does not know the
mark shows nothing there until the text opens. It is switched off until the lesson texts tell
Lelik how to use it. The details are in the live text RFC, §4.12.

**Listening without the text.** A button under the text of a call hides it and brings it back, on the tutor's and on the
interpreter's page. It is the learner's own switch, so that something can be heard and not read. Whatever is said meanwhile
stands in its place when the text is back, and copying and saving always have all of it. In a tutor call the page tells
the relay, and Lelik knows it without saying anything to it. In a lesson he may ask the learner to put the text away before a passage
for the ear, and they are free to refuse. The call's record says where the text was away, so the review can tell what was
understood by ear from what may have been read. Nothing else depends on it
([decision](../../04_solution_strategy/decisions/call_text_put_away.md)).

**The tutor's lesson notes — switched off.** The owner switched the notebook off: the notes Lelik wrote were few and
terse and added nothing to the project's review, so a tutor call no longer offers the tool. The path below stays in place
should a richer note come back. The notebook was Lelik's private tool, where he wrote in a sentence or two what he
concluded about the learner and why, in the same reply he spoke. The relay answers it at once, never sends
it to Alek and never asks for a reply because of it, since the owner wants the voice uninterrupted; only a reply that
wrote a note and said nothing gets a reply started, so the learner never sits in silence. The notes stay in the
provider's conversation, so Lelik sees his own earlier ones, and they travel to the page with the call text, hidden from
the live view. The call sent to the project no longer carries them: it is built from the call's reported turns, which
hold no notes; the chat and drive files and the copied text leave the notes out.

**An idle line hangs up.** Calls go on in the background on purpose, and the speech provider bills every minute of an
open session, a silent one too. So the relay ends any call, in every mode and on every transport, after five minutes in
which nobody on the line started to speak and Lelik played no reply audio. It says no goodbye: the call ends exactly as
if the relay had hung up, with the usual summary and billing, and the phone or the page sees an ordinary end.

**Ending.** When a call ends, usage is billed per model, a voicemail verdict is weighed so an answering machine is not
summarised, and, for a companion call only, a separate cheap model decides whether the call leaves a note and writes it.
A call leaves a note only for what the caller brought into it: something about their life, a decision or plan, or a
request left open; when in doubt, it keeps. A call where the caller said nothing never reaches that model, and a call
that was only a lookup answered aloud leaves nothing in the chat or the history. After a kept note is written to the
history, it goes to the owner's memory inbox together with the place the call was made from (the automatic call-start
position, else the last one the caller shared, in words only), headed by a line saying it is an AI-written summary of
the owner's call. A failure there is logged and never touches the chat. If the summary fails, operators are alerted,
because otherwise the failure would be silent. A short-lived handle lets a quick re-dial resume the provider's
conversation, unless the caller ended the call with the hang-up button. Interpreter and tutor web pages can also keep
the call's text as a file. A tutor call bound to a Learning project is kept for a week so the learner can send it to
that project (see "How a lesson reaches its project" above): the whole call, word for word and with no summary, and the
sheet the call began with, by which the project then reviews it (the project channels page tells the rest).

## Principles and what must never break

- **Lelik is light, Alek is deep.** Capability lives in one place; the voice only delegates to it.
- **The interpreter holds nothing dangerous.** The rule does not depend on any switch.
- **The system never writes memory from a call.** A call writes at most one note in chat, and late answers and
  errands may add their own messages there; consolidation decides what becomes memory. The note is a model's retelling
  of the call and may be wrong, so consolidation ignores it and its facts reach memory only when the owner confirms them
  in the memory inbox. Only the companion call leaves
  a note, and only when the caller brought something worth remembering into it; interpreter and tutor are tools, not conversations to remember.
- **A note about nothing is noise.** It is carried by Alek in every later turn and read by the next call, so Lelik's
  own lines that came from memory are never retold as news.
- **A late answer reaches chat once; a late failure never.** This is an owner rule.
- **Never end a call by accident.** Several provider events end the call if they arrive wrongly: asking for a reply while
  one is already running, cancelling when nothing is running, deleting an item that is not there. The loop keeps a single
  place that starts replies, keeps notes it has placed, and answers a tool call from an interrupted reply without running it.
- **When the caller talks over Lelik, order matters.** Read what was actually heard first, then clear the queued audio,
  cancel only if a reply is active, then trim what was said to the heard part. Doing it in another order records unheard
  speech as heard.
- **Teardown has a fixed order.** The final report, which also releases the one-call marker and revokes the call's
  tokens, must always run last and always run.
- **Tokens never reach a log.** Call tokens live only in the session object and are redacted from every error.
- **Unpriced models bill nothing, silently.** A new realtime model must come with its price, and the main service must be
  deployed before the relay.
- **No made-up prompt.** If the summariser's prompt is missing it fails closed rather than improvising.
- **One deliberate exception to the voice rule.** The call event line written into chat history claims the system's voice,
  so that Alek does not mistake it for his own reply. It is not a pattern to copy.

## Decisions behind it

- [Voice companion RFC](../../10_rfcs/VOICE_COMPANION_RFC.md): the loop, delegation, the tools.
- [Multi-provider RFC](../../10_rfcs/VOICE_MULTI_PROVIDER_RFC.md): turn ownership and profiles.
- [Live text RFC](../../10_rfcs/VOICE_CALL_LIVE_TEXT_RFC.md), [voice MCP RFC](../../10_rfcs/LELIK_VOICE_MCP_RFC.md),
  [control channel RFC](../../10_rfcs/VOICE_CALL_CONTROL_CHANNEL_RFC.md).
- [Voice modes](../../04_solution_strategy/decisions/lelik_voice_modes.md),
  [warm context](../../04_solution_strategy/decisions/lelik_warm_context.md),
  [send to chat](../../04_solution_strategy/decisions/lelik_send_to_chat.md),
  [a call leaves a note only for what the caller brought](../../04_solution_strategy/decisions/lelik_call_summary_keep.md),
  [one source for spoken delivery](../../04_solution_strategy/decisions/lelik_delivery_single_source.md),
  [call opening](../../04_solution_strategy/decisions/lelik_call_opening.md),
  [a manner that follows the talk](../../04_solution_strategy/decisions/lelik_manner.md),
  [greeting holds caller audio](../../04_solution_strategy/decisions/voice_greeting_holds_caller_audio.md).
- [The second provider](../../04_solution_strategy/decisions/voice_xai_grok_voice_3.md) and its
  [protocol probe](../../04_solution_strategy/decisions/voice_xai_protocol_probe.md).
- [Voice billing](../../04_solution_strategy/decisions/billing_cache_write_and_voice_seconds.md).

## Where to start reading

- `src/services/voice_session_service.py`: the call loop, from opening to teardown.
- `src/ports/realtime_session_port.py`: what a speech provider must be.
- `src/agents/lelik_agent.py`: what a call is given.
- `src/web/voice_control_plane_app.py`: the main service's half of a call.
- `src/domain/voice_manner.py`: Lelik's tones and roles, how they are chosen and how they enter the prompt.
- `scripts/voice/`: the probes behind the protocol facts; read one before changing an adapter.
