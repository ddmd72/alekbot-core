# Lelik's tone and role follow the talk

Human docs: docs/05_building_blocks/voice_companion/README.md
User guide: none — off until the owner lists users in a deploy knob

**Date:** 2026-12-24 · **Decided by:** owner · **RFC:** `docs/10_rfcs/VOICE_COMPANION_RFC.md`

## Context

Lelik has one character, written into his prompt: an old friend and sparring partner with dark, paradoxical humour. A
living person does not stay in one register for a whole talk: they turn serious, explain, rehearse a scene or fool around
as the talk asks for it. The owner wants Lelik to do the same.

## Decision

In a plain companion call on xAI Lelik's **manner**, one of 20 tones and one of 20 roles, is chosen again after every
finished turn that has words of the caller, and holds from the next reply.

- **Who chooses.** The relay sends the talk to `POST /voice/manner` in the background. The main service has the Gemini
  Decisions ranker grade every tone and every role against the talk (`LelikMannerService`), and the best of each wins. On an
  equal grade the one in force stays.
- **What changes.** The answer carries persona texts for the two places of the prompt that hold the character: the
  `identity` block and the `## Voice & Communication Style` section. The relay puts them in place of the originals with
  one `session.update`. It always starts from the call's own instructions, never from an already changed text.
- **The default manner is the caller's own prompt, word for word.** It has no text of its own: users may have replaced those
  prompt tokens, and a call in which nothing moves must be the call they had before.
- **What never changes.** The rest of the prompt, including the sentence that drops the jokes when the caller is in real
  trouble, and the spoken delivery rules.
- **One queue with the caller's own wishes.** A session takes one change at a time, and the provider's answer to one must
  never be read as the answer to another. So a manner goes out through the queue of the speed and the pause
  (`lelik_voice_modes.md`): between replies, after any wish that waits, and only the newest one waits. It holds a wish back by
  one round trip at most, no reply waits for it, and it is in force, and labels the replies, once the provider confirmed it.
- **The live audio never waits.** A newer turn replaces an unfinished ask, and the end of the call cancels it. Any failure
  is one warning, and the manner in force stays.
- **After a refusal or no answer the next choice is always sent,** also when it is the manner in force: the provider's error may
  have been about something else, so what the session holds is not known until it confirms a change.

The texts and the lines that say when each fits are in `src/domain/voice_manner_texts.py`, the rules of choosing and
swapping in `src/domain/voice_manner.py`.

## Why this way

Every number below comes from scripted probes on invented talks.

- **A ranker after each turn, not a tool Lelik calls.** With a plain skill Lelik called a tool on 10 of 17 scripted
  wishes for another manner; with a stronger skill, on 15 of 21. The rest were answered in the old character. A choice made
  outside the voice model does not depend on it noticing, and costs the caller no pause for a tool call.
- **Whole texts swapped in place, not a line appended.** An added line leaves the old character standing beside it, and the two
  argue. The realtime model also voices lines that read like instructions, so the texts describe a person and never
  mention a mode or a switch.
- **Labels in the history.** Each earlier reply is sent with the tone and role it was said in. Without the labels the tone
  changed 22 times in 40 turns; with them, 6. The label is the manner in force when that reply started, since a change
  that lands during a reply does not touch it.
- **The ranker is told what the caller prefers in general.** The default manner is named as the caller's preference, which the
  talk leaves for a reason and comes back to when the reason is gone. On 15 invented talks (120 turns) this cut the changes
  nobody asked for from 9 to 5, and Lelik returned to himself by himself. The price: on 3 of 19 scripted wishes instead of 1
  the default role stays (a request to weigh things up is answered by the old friend, not by an analyst).
- **The ranker reads one short line per tone and role.** Titles alone and the full persona texts met as many wishes; the full
  texts cost 1.6 times as much.
- **The last reply is left out of the ranking.** The question is how to go on from what the caller said, and that reply was
  already given.

## Alternatives refused

- **A tool Lelik calls, or a skill that tells him to change by himself.** See the numbers above.
- **A system note before each reply.** It stands beside the persona instead of replacing it, and piles up in the context.
- **Waiting for the ranking before the reply.** On xAI the provider starts the reply itself, and a pause on every turn costs
  more than a manner that arrives one reply later.

## Limits

- The change arrives one reply late: the reply to "be serious" is still said in the old manner unless Lelik follows the
  words himself.
- The interpreter and the tutor have personas of their own and never carry the field. OpenAI calls do not either.
- A prompt that does not hold each place exactly once (a rewritten blueprint) keeps one manner, with one warning.
- A call resumed by a quick re-dial starts from the default manner again.
- xAI confirmed three such updates in a silent probe session, each within 0.2 s (`grok-voice-3.0`). How the texts sound in a
  real call has not been heard yet.
- When a newer turn cancels an ask already at the provider, that ranking may be charged without being recorded on the
  ledger.

## Knob, cost and rollback

`LELIK_MANNER_USERS` on the main service (`docs/07_deployment/README.md`): `;`-separated user ids, empty = nobody. Without it
the ticket carries no slots and the relay does nothing new. A relay without this code ignores the field, so the two
services deploy in any order. The ranking's tokens are billed to the caller's account; its rows and spans are named
`lelik_manner`, and its log lines start with `[LelikManner]`.
