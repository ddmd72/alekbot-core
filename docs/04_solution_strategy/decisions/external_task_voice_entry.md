# External tasks: a request from a voice call is held like a chat task

**Date:** 2026-11-29
**Status:** Accepted, owner decision. Reverses `EXTERNAL_TASK_QUEUE_RFC.md` D11 ("No voice hand-off"). Owner's map:
`docs/05_building_blocks/external_task_queue/README.md`.

## Decision

When the owner asks Lelik during a call for something Smart hands to the queue (through `ask_alek` or `send_to_chat`),
the task is created exactly as from a chat turn: the same specialist and skills, `held`, and nothing leaves until the
owner sends `$task send <code>` or presses «Send». The entry is `TaskEntry.VOICE`, read in code from the gateway's run
origin; the specialist accepts it only with the call chain Lelik → Alek gateway → itself (`VOICE_CALL_CHAIN`), and
Smart is offered the intent only when its chain is exactly that. The create posts the literal receipt, the command and
the button to the owner's chat itself, because the voice answer path drops delivery items and the relay may stop
waiting; the chat turn and the create share one posting implementation. Nothing else about the queue changes.

## Rejected

- **Confirmation by a spoken "yes".** The owner never sees the text that leaves; a transcription error confirms the
  wrong thing; outside content Lelik read on the call could steer the exchange.
- **Queueing at once, like a reminder's task.** The same three reasons: nobody approved this text in advance.
- **Lelik dropping a note into the chat for a later chat turn to hand over.** It needs one more owner message for every
  task, and the task is prepared without the call's context.

## Revisit when

A voice surface can show the owner the exact text, the owner asks to confirm without the chat, or a voice request is
seen creating tasks the owner did not ask for.
