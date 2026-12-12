# Lelik: a call leaves a note only for what the caller brought into it

Human docs: docs/05_building_blocks/voice_companion/README.md, docs/05_building_blocks/memory/README.md, docs/05_building_blocks/geo_marks/README.md
User guide: chats

**Date:** 2026-12-12 · **Decided by:** owner · **RFC:** `docs/10_rfcs/VOICE_COMPANION_RFC.md` §4.9

## Context

Every companion call used to end in a note: the summarizer wrote one even for a dropped line or a few seconds of
greeting ("write one short line saying so"), and the note was posted to the chat and written to the history as the
`[System: … call with Lelik …]` event and the note. Four readers take that note as something that happened: the owner
in the chat, Alek in every later turn, the memory consolidator, and Lelik's next call, which opens with the recent chat.
A call that was only a lookup (the weather, a price, a rule, answered aloud) left a note about nothing. Worse, Lelik's
own lines that come from memory (his opening reminder, a fact he recalled) were retold in the note, so the next call
read them as fresh news and brought them up again: an echo that grew with every call.

## Decision

**A call leaves a trace only for what the caller brought into it:** something they said about themselves or their
life, a decision or plan, or a request left open. When there is none, nothing is posted to the chat and nothing is
written to the history (no event/note pair). A call that was only a lookup leaves no trace. When the summarizer is in
doubt, it keeps.

- **Guard in code.** A call in which no turn holds a word of the caller (`caller_spoke`, `domain/voice_call_note.py`)
  never reaches the summarizer: no model call, one info line with the call's fingerprint.
- **The summarizer decides.** The companion profile has its own output format, `OUTPUT_FORMAT_LELIK_SUMMARIZER_COMPANION`:
  `{keep, title, summary}`. The parser requires `keep` as a bool, and `keep=true` with an empty summary is invalid output
  (retried once, then `parse_error`, per the output-format standard). `keep=false` logs the fingerprint and the title,
  never the summary text. The cognitive text (`COGNITIVE_PROCESS_LELIK_SUMMARIZER`) explains the four readers, the echo
  and why an answer given aloud needs no retelling, then states the rule; it no longer asks for a line about nothing.
- **Unchanged.** A kept note is delivered to the chat and written to the history exactly as before. Interpreter and tutor calls kept as files use the shared `OUTPUT_FORMAT_LELIK_SUMMARIZER` and
  always get a note. Voicemail and mode calls are skipped as before.

The consumer moved from `main.py` into `src/composition/voice_call_summary.py` so that these decisions are tested.

## The note and memory: the memory inbox (owner, 2026-12-12)

A kept note is a model's retelling of the call, and the summarizer can invent (an analysis of past notes found
exchanges described that never happened). So memory never learns from it directly. The owner: "Through the inbox queue
in the Cabinet. The summary, together with the call's place, goes where the facts from outside assistants arrive. For
each fact you press True or Not true."

A call note is one more ordinary inbox source, with the same rules as an outside assistant; nothing is built for it
alone (the owner: "why not the same rules as the inbox has for outside workers? It is the same situation. Do not build
a parallel pipeline.").

- **Submission.** After the note is posted to the chat, the call consumer submits it to the owner's memory inbox as one
  item: a code-written head (`CALL_NOTE_SUBMISSION_HEAD`: an AI-written summary of the owner's call with Lelik, made
  right after it and addressed to the owner as "you", which may misremember or merge what was said), then the note,
  then `Where you called from: <place>` when the relay knew the place (the call-start position, else the last one the
  caller shared; words only), basis `said`, `said_when` the call's start. Triage learns the source from the item itself
  and makes candidates as from any submission; the owner answers each card True or Not true; only the final pass writes.
- **Source.** A plain client constant, `LELIK_CALL_CLIENT` (`system:lelik_call`, `Lelik call`), since code, not an MCP
  grant, is the submitter. It counts against the same day caps under its own key, so a call never takes an outside
  app's share; a refusal past the cap is a WARNING, never bypassed. The card shows its name as it shows any client's.
- **Failure.** A failed or refused submit is logged with the call's fingerprint and never touches the chat delivery;
  without a task queue there is no inbox and the note's facts are not offered.
- **No consolidation policy for the chat pair** (one was drafted): the note is a model message after a system-written
  marker, and the consolidator's existing echo rule already takes no facts from model messages.
- **No call label on the Cabinet card** (one was drafted): the owner wanted no parallel pipeline, and the item's head
  already says what it is.

## Alternatives considered

- **A threshold (call length, number of caller turns, words).** Rejected: a ten-second call can carry a decision and a
  ten-minute call can be a weather and news lookup. Length measures talk, not what the caller brought. The only threshold
  kept is the degenerate one, no caller word at all, which needs no model.
- **Post to the chat but keep it out of the history, or ask with a button.** Rejected: a button turns every call into a
  chore for the owner, and a chat-only note still feeds Lelik's next call through the chat it reads. The point is fewer
  notes about nothing, not more decisions for the owner.
- **Merge the legs of a resumed call into one note.** Rejected for now: each leg is its own report from the relay, and a
  merge needs state across reports for a rare case. Each leg now decides keep on its own, so an empty leg leaves nothing.
- **The kept note as trusted owner text** (a first variant: a consolidation text on the event, read as the owner's
  words). Rejected by the owner: a retelling can be wrong.
- **The consolidator marks the note's facts unverified.** Not possible without a new mechanism: it writes `current`
  facts only, `create_fact` names no source message, and the review asks only about facts the janitor staled.
- **`propose_memory_facts` then `$memory save`.** The owner chose the inbox: one Cabinet queue with a card per claim,
  where facts from outside assistants already arrive.

## Consequences

- Fewer notes; a lookup call leaves nothing to scroll past and nothing for the next call to echo.
- A summarizer error that drops something worth keeping loses it from chat and memory; the in-doubt-keep rule and the
  owner's review of the chat are the mitigation.
- Facts from a call now wait for the owner's check: the next triage (daily by default), then his True.
- Accepted: the inbox tokens frame every submitter as an outside assistant; a recalled fact that leaks into a note and
  gets the owner's True is his own attestation, and triage's covered check drops what memory already holds.
- Rollout order: upload the tokens (`OUTPUT_FORMAT_LELIK_SUMMARIZER_COMPANION`, `COGNITIVE_PROCESS_LELIK_SUMMARIZER`,
  the `lelik_summarizer` profile) before the main-service deploy, then deploy the relay. Old code reading the new
  prompt ignores `keep` and drops an empty summary as before; new code reading the old prompt would fail every call
  with `parse_error`. An old control plane ignores the relay's `call_place`.
