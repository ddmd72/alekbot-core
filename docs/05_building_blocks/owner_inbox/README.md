<!-- human-doc
about:
  src/services/owner_inbox_*.py
  src/services/voice_note_*.py
  src/domain/owner_inbox*.py
  src/domain/voice_note*.py
  src/ports/owner_inbox_*.py
  src/adapters/firestore_owner_inbox_*.py
  src/composition/owner_inbox_*.py
  src/composition/voice_notes_setup.py
  src/web/cabinet_owner_inbox.py
  src/web/cabinet_voice_note_settings.py
  src/web/voice_notes_api.py
-->
# Owner inbox and voice notes

## What it is for

Some things reach the owner from outside the chat: today, a voice note he recorded on his phone, speaking aloud, often
with the phone locked and in a pocket. The owner inbox is the mailbox where such things wait until a good moment, and
voice notes are the first kind it holds. The point is that nothing the owner said into the phone is lost, and that going
through the notes is a conversation with the bot in his usual chat, not a form to fill in.

What it is not: it is not the memory inbox, which takes in what outside assistants have learned about him, and it is not
a place where the bot decides things alone.

## How it fits

- [voice_companion](../voice_companion/README.md): the same phone app that makes calls records the notes.
- [agent_skills_workspace](../agent_skills_workspace/README.md): every note is kept as its own file in the owner's
  workspace, and the way notes are handled is a skill of his, which he can read and change.
- [conversation_sessions](../conversation_sessions/README.md): the bot goes through the notes in the owner's main chat.
- [self_reminders](../self_reminders/README.md) and [project_channels](../project_channels/README.md): what the bot
  turns a note into, once the owner agrees.
- [user_cabinet](../user_cabinet/README.md) shows the list of notes with their status, behind the facts PIN, and holds
  the owner's choice of when notes are handled.
- [configuration_hierarchy](../configuration_hierarchy/README.md) holds those choices.
- [memory_inbox](../memory_inbox/README.md) is a different mailbox with its own confirmation step. It may one day become
  a second kind of item here.
- [background_work](../background_work/README.md) provides the schedule that wakes the inbox.

## How it works

The inbox itself knows no kind of item. It receives an item from a source that has proved who it is, asks the kind to
prepare it at once, holds it until the owner's schedule says it is time, and then asks the kind to hand it on. Each kind
decides for itself what handing on means. Finished items are removed after a while, and a record of the removal stops a
late duplicate from making a second item.

For a voice note the steps are these.

1. **Capture.** The phone seals the recording so that only the server can open it, and sends it whenever it can. A
   note recorded without a connection waits on the phone.
2. **Preparing.** The server opens the recording, turns it into text, and keeps that text exactly as spoken in a file of
   its own in the owner's workspace, grouped by month. A recording with nothing said is dropped. The first time, the
   owner also gets a default skill for notes, which he can edit or delete; it is never put back.
3. **Waiting.** The note is new until the owner's schedule says it is time: once a day by default, or every few days,
   or right after recording, or only when he asks. A command in chat, or a button in the Cabinet, starts a run at once.
4. **Handing on.** At the time, the bot is woken in the owner's main chat, the way a reminder wakes it. The wake-up says
   that new notes arrived, names their files and points at the skill. The bot reads the files, tells the owner what came
   in, proposes how to sort the notes and what to do with each, and acts after the owner agrees. If the wake-up could
   not start, the notes stay new and the next tick tries again.
5. **After.** A handed note shows as handed in the Cabinet until it is removed; its file stays. A note that could not be
   prepared after several tries shows as failed with a Retry button, and expires if nobody retries.

## Principles and what must never break

- **Notes are kept as spoken.** Code writes each note's file; the bot may read, copy and quote it, but a model command
  cannot edit, move or delete it.
- **A note's text never becomes a chat message the memory reads as the owner's own words.** The chat shows only a short
  system line with a count; the bot reads the text from the files. Facts from a note reach memory only through the
  owner's own confirmation.
- **The bot proposes, the owner decides.** The skill only describes the notes and asks for that order; the owner adds
  rules to it in his own words.
- **One run at a time per owner and kind,** and a wake-up that did not start costs the notes nothing.
- **A failed hand-over is not the note's failure.** Only preparing can fail a note.
- **Logs carry identifiers and counts, never the text** of a note.
- **Nothing is handed on without the owner's schedule or request,** and an inactive account gets nothing.

## Decisions behind it

- [VOICE_NOTES_RFC](../../10_rfcs/VOICE_NOTES_RFC.md): the whole design, the owner's decisions and the phases.

## Where to start reading

- `src/domain/owner_inbox.py`: the item, its states and the schedule record.
- `src/services/owner_inbox_service.py`: receiving, preparing, running, retrying and the tick.
- `src/services/voice_note_item_type.py` and `src/services/voice_note_wake.py`: the voice kind and its wake-up.
- `src/web/cabinet_owner_inbox.py`: the owner's list in the Cabinet.
- `src/composition/owner_inbox_types.py`: which kinds are registered.
