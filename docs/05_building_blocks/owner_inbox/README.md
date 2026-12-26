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
  src/composition/inbox_intake_mcp_setup.py
  src/services/inbox_intake_service.py
  src/services/envelope_box_item_type.py
  src/services/inbox_secretary_service.py
  src/domain/inbox_secretary.py
  src/domain/money_inbox_skill_texts.py
  src/ports/letter_reader_port.py
  src/agents/inbox_secretary_agent.py
  src/composition/inbox_secretary_runner.py
  src/domain/inbox_intake_texts.py
  src/domain/inbox_envelope.py
  src/domain/attachment_kind.py
  src/domain/prohibited_content.py
  src/domain/money_transaction.py
  src/domain/inbox_key.py
  src/ports/inbox_key_store.py
  src/adapters/firestore_inbox_key_store.py
  src/services/inbox_key_service.py
  src/web/cabinet_inbox_connections.py
  src/web/static/cabinet-inbox-settings.js
  src/web/static/cabinet-inbox.js
  src/web/cabinet_owner_inbox.py
  src/web/cabinet_inbox_schedules.py
  src/services/inbox_schedule_settings_service.py
  src/web/voice_notes_api.py
  src/domain/coaching_types/learning/lesson_call.py
  src/services/coaching_types/learning/lesson_call_item_type.py
-->
# Owner inbox, its intake and voice notes

## What it is for

Some things reach the owner from outside the chat: today, a voice note he recorded on his phone, speaking aloud, often
with the phone locked and in a pocket. The owner inbox is the mailbox where such things wait until a good moment, and
voice notes are the first kind it holds. The point is that nothing the owner said into the phone is lost, and that going
through the notes is a conversation with the bot in his usual chat, not a form to fill in.

Outside apps can also send envelopes into it, through one standard door (see "The intake" below); the first such box
takes anything about money movements. What arrives in such a box is read once a day by the inbox secretary, which writes
it down for the bot (see "The inbox secretary" below).

The calls with Lelik as a language tutor are kept here too, in the Lesson calls box: each call bound to a Learning
project waits a week for the owner to send it to that project, one call at a time (see "Lesson calls" below).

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
  in Settings → Inbox the owner's choice of when each box is handled and who may send into it.
- [configuration_hierarchy](../configuration_hierarchy/README.md) holds those choices.
- [memory_inbox](../memory_inbox/README.md) is a different mailbox with its own confirmation step. It may one day become
  a box here.
- [remote_mcp_server](../remote_mcp_server/ENGINEERING.md): the door is one of its resources, and the consent page
  where the owner picks the box.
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
   or right after recording, or only when he asks. Every box has such a schedule of its own, set in the Cabinet's
   Settings → Inbox; the quiet hours of "at once" are one night for every box. A command in chat, or a button in the Cabinet, starts a run at once.
4. **Handing on.** At the time, the bot is woken in the owner's main chat, the way a reminder wakes it. The wake-up says
   that new notes arrived, names their files and points at the skill. The bot reads the files, tells the owner what came
   in, proposes how to sort the notes and what to do with each, and acts after the owner agrees. If the wake-up could
   not start, the notes stay new and the next tick tries again.
5. **After.** A handed note shows as handed in the Cabinet until it is removed; its file stays. A note that could not be
   prepared after several tries shows as failed with a Retry button, and expires if nobody retries.

### Seeing a run in the Cabinet

A run happens in the background, and the owner should not have to guess whether it started, is going or is over. So
the Cabinet's inbox shows each box's run as the server knows it, and a page reloaded in the middle of a run shows the
same thing.

- **Queued.** Right after the owner presses Process now (or asks in chat), the box says the run is queued. The button
  disappears, so a second press cannot ask for a second run. If the run never starts, the box stops saying "queued"
  after ten minutes.
- **Running.** While the run works, the box says so. The money box counts as it goes, "Processing: 3 of 12" with a bar;
  the voice notes hand everything over in one step, so their box only says it is running.
- **Done.** The box then shows when the last run ended and what it did: how many items were handed over, how many could
  not be read in full (the letters the secretary marked), and how many still wait. The page also says it once in a
  short message, if it was open while the run ended. A run that found nothing to do leaves the last result in place.
- **Interrupted.** If a run stopped without finishing (the server was restarted in the middle), the box says so and
  the owner can start it again.

The page asks the server again every few seconds only while a run is queued or going, the inbox is the open tab and the
page is visible; it stops as soon as the run ends, the owner leaves the tab or the PIN locks it.

### The Inbox tab

The tab is work, not settings. At the top, one row per box: its run as above, how many items are new, its schedule in
the words of its Settings row, its last result,
a Process now button of its own while it has new items, and a link to the box's own settings (its schedule and who may
send into it, in Settings → Inbox); a box's failed items sit right under its row. A box never used has no row yet. Below, the
records: a search field, a switch between all boxes and each box, and the items grouped by when they arrived (today,
yesterday, earlier this week, last week, earlier this month, then month by month), ten at a time with "Show more".
The search runs in the page itself: every word typed must be found in an item's title, its text, a file's name, who
sent it, or its date (a month's name in the page's language narrows to that month); accents do not matter.

An item is one row: its title, when it came, its files or the step it stopped at, and a mark (new, being prepared,
handed, not read, failed). It opens in place to its text, its files, who sent it (an app by name, a program by the name
the owner gave its key, a voice note as recorded by the owner) and where it stands. A failed item's Retry is inside it.
When the secretary could not read all of a letter (the model declined it, nothing in it could be read, or a file was
password-protected, too large, gone, in a format it cannot read), the item is marked "not read" and says why; an item
handed before the secretary kept these reasons simply shows as handed.

### Lesson calls

A call with Lelik as the tutor, bound to a Learning project, becomes an item of the Lesson calls box when it ends. Its
project learns from it only if the owner sends it there, so the box is different from the others: nothing in it is
ever handed on by a schedule, a run, Process now or a retry. Each call goes on its own, when the owner presses for it:
by asking Lelik during the call, with the call page's "To project" button, or with Send on the opened call in the
Inbox tab. All three take the same path, so a call is sent once whatever is pressed twice.

- **The row.** A call shows a short title the tutor's summarizer writes after the call ends; until then, or if it
  fails, the row says "Lesson call", its time and its length. The title is only for the list: the project receives
  the call word for word. The row also names the call's course: its language and the project's title.
- **Opened,** the call shows who said what, in order, and, while it is new, "Send to project". While the press is on
  the button says "Sending…" and cannot be pressed again. Sent, a short message says so and the call stays in the list
  marked "Sent" for a day. If it did not go, the button comes back with one line under it: another call is being sent
  (try again in a moment), the project is closed or has no channel, or it was not sent (try again).
- **The box's row** says how many calls are new and that they go only on the owner's press; it has no Process now and
  no schedule to set.
- **A call that broke off.** When the line drops and the learner rings again within 25 minutes, the voice partner goes
  on where they were, and the inbox keeps one call: the second part joins the first while that still waits to be sent.
  If the first part had been sent already, the second is a call of its own.
- **What it counts for.** In a course a lesson has a talk and its own call, and it counts once the call was sent and
  read. The call keeps what it was held for, so it counts for the right lesson also when it is sent days later.
- **A week.** A call never sent is dropped a week after it happened, silently, whatever state it is in. The project
  it goes to is the one the call opened with; if that project has been closed since, the call cannot be sent.

## The intake: one door for outside apps

Every outside source used to need its own entry, its own way to prove who it is and its own limits. Now there is one
door, and a new kind of inbox is a kind of item plus an instruction, not a new entry.

The owner's model: the inbox is a mailbox. A mailbox sets no rules for how an envelope is labelled; it receives
envelopes, sometimes parcels, and it has a limit. So only the form of what is sent is fixed, never what it says.

- **A box and a connection.** A kind of item that takes outside envelopes declares what it is for, which kinds of file
  it accepts, which formats it recommends and why, how many envelopes it takes, and one line saying what a connection to
  it may do; it is then a *box*. An app is connected the way a chat assistant is connected to a tool: the owner approves
  it on a consent page and picks the one box it may send into. That choice stays with the connection for life. Two
  boxes mean two connections, each listed in the Cabinet and revoked on its own; a revoked app is refused at its next
  call. A program that cannot open a consent page gets an inbox key instead (see "Connecting a program" below).
- **An envelope.** Some text, any files, or both. Nothing in it is a field to fill: no date, amount or id. The item's
  time is when it arrived. The inbox does not look for duplicates: every envelope is an item of its own, and the bot
  that sorts the box later recognises what came twice.
- **Files are told by what they are, not by their names.** A file's kind is read from its bytes, so a picture named as
  a text file is a picture. Each box accepts some kinds; anything else is refused. A box also recommends formats, with
  the reason, so that an assistant sending into it prepares the right one: for money, the envelope's text for one
  operation, a Markdown or CSV file for several, and a PDF or a picture only when there is nothing else, because those
  need recognition first.
- **What must never be sent.** Full card numbers, full account numbers or IBANs, card security codes, PINs, passwords
  and one-time codes. What the inbox holds may be shown back to the owner in a chat, and a full number there is an
  accidental leak; the last four digits are enough to recognise a card or an account. The door's description says so
  first, and the door checks the text and the text files itself: a full card number or a valid IBAN found there is
  masked to its last four characters before the envelope is stored, and the answer says so. It is masked rather than
  refused because many senders send and never read the answer, so a refusal would lose the envelope without anyone
  knowing. PDFs, pictures and spreadsheets are not read for this; codes, PINs and passwords cannot be told from other
  text, so for them the description is the only guard.
- **Write only.** The app has one action: send envelopes. It reads nothing, cannot name another box and learns nothing
  about what is stored. Each envelope gets one fixed answer: accepted (saying so when a full number was masked), limit,
  refused with its reason, or error. A reason is about that envelope only (empty, text too long, too many files, files
  too large, a file that cannot be decoded, a kind the box does not accept). An answer never carries what was sent, an id or an error
  text.
- **Limits in one place.** Envelopes per call, the size of the text and of the files, envelopes per connection a day
  and per box a day are decided by one service, not by each source.
- **Files stay out of the item.** Each file is kept in the bot's private file storage before the item is created, under
  that item, and the item holds only where it is and what it is. A file stays 30 days, the storage's own rule, whatever
  happens to the item: the secretary's records point at it until then.
- **Outside data.** What arrives this way is never the owner's words. The box's kind must say so, and the memory never
  reads it as something the owner said.
- **The money box.** Anything a source knows about a movement of money, in the source's own shape: a bank or card
  notice, a statement, an invoice, a receipt, a screenshot. Once a day, at 07:00 by default, the inbox secretary reads
  what came and writes it down for the bot; the bot keeps the owner's money records from that, with a skill of its own.
  The box never wakes the bot and is not offered in the inbox command. The owner sees its items in the Cabinet's inbox
  (the first lines of the text, the files, who sent it), and changes its schedule in the Cabinet, Settings → Inbox,
  Money transactions; until he does, it follows the default the system owner keeps in Admin, Inbox.
- **Not built yet.** The voice-note upload keeps its own route, and the memory inbox stays separate; moving either onto
  this door is a decision of its own.

### Connecting a program

A script that runs on a server, or a shortcut on the phone that forwards a card notice, cannot open a consent page.
Such a program gets an **inbox key**: a long secret it sends with every call, through the same door, under the same
rules and limits as a connected app.

1. In the Cabinet, Settings → Inbox, the box's row has a "New key" button under Connections. The key is for that box;
   the owner gives it a name he will recognise later. Creating a key needs the facts PIN, when the owner has one: a
   session taken without the PIN must not make a credential that outlives it. Listing and revoking need no PIN.
2. The key is shown once, with a Copy button. It is stored nowhere: the bot keeps only a fingerprint it can check a key
   against, so a lost key cannot be shown again; the owner makes a new one.
3. The owner puts the key into the program. How a program sends, with placeholders only, is in the
   [sender how-to](../../how_to/INBOX_KEY_SENDER.md).
4. The key is listed beside the connected apps, with its box, when it was made and the day it was last used. Revoke
   deletes it, and the program's next call is refused at once. A key does not expire by itself: a program that sends now
   and then would otherwise fail on the day it lapsed, and nobody would notice.

Only a box that never wakes the bot takes keys: what a program sent is read by the secretary, which has no tools at
all, and the bot meets only the secretary's written record, marked as outside content. Today that is the money box. The
memory inbox never takes keys.

The name the owner gives a key stays in the Cabinet. What arrives is marked as sent with an inbox key and that key's
number, never with the name: a name such as a bank's would make a planted envelope look like it came from the bank. Only
the Cabinet, which the owner alone sees, shows the key's name beside an item it sent; a deleted key's items say only
that a key sent them.

## The inbox secretary

A box of outside envelopes needs someone to open the post. Letters come in every shape: a forwarded notice, a scanned
statement, a photo of a receipt, sometimes the same file twice. The bot should not read raw post in the middle of a
conversation, and a model with tools should never read what an outside program sent. So a separate reader, the
secretary, opens each box's letters on the box's schedule and writes them down, and the bot later reads only what the
secretary wrote.

1. **A session.** At the box's time (or when the owner presses Process now in the Cabinet) the secretary takes the
   box's new letters, oldest first, at most 20 for money.
2. **Each letter, one reading.** Every file of the letter is opened the way the bot opens any file, and the letter's
   text and files go to a model together, with no tools. The model writes down what the letter is and everything in it;
   for money, every operation and every statement row exactly as printed, never a total or a summary.
3. **Code adds the facts.** Before each record, code writes when the letter arrived, who sent it, each file with a link
   that opens the original until its 30 days are over, and a note when a file or the text is exactly the same as in an
   earlier letter. It never drops such a letter: the same statement sent again "for the tax return" says something new.
   When a file could not be read, or its text was too long and was cut, code says so in its own words, so the bot
   knows the original is then the only full source. Full card and account numbers are masked in everything written.
4. **One file per session.** The records go into one file in the owner's workspace, in a folder of the box's own among
   his reference files, named by the session's start time. The file is read-only: the bot can read it but never change it. Each
   letter written is then marked handed in the Cabinet.
5. **The bot reads it later.** The bot has a skill for the box (given once, which the owner can change) and a daily
   reminder of its own. It reads the files after the last one it read, keeps its records, and tells the owner only when
   something needs him.

When the model cannot be reached, the letter stays new and the error alerts the developer; after two such letters in a
row the session stops and the next one tries again. A letter the model refuses, or one with nothing readable, is
written down as not read, with the reason. Each handed letter that was not read in full also keeps one short reason
for the Cabinet (the letter's own, else its first unread file's); the bot never sees it. A session also stops starting new letters before its time runs out, and
writes what it has. The secretary's files are deleted after 60 days, the same time the handed letters are kept for
comparing a new file with an earlier one; a file the bot put in that folder is never touched.

## Principles and what must never break

- **A write credential gives only write into its own box,** and nothing else. This is the invariant of the intake; one
  test pins it over every route and tool.
- **No full card or account number is stored from the intake's text or text files.** The masking is code, not a
  request.
- **An inbox key is shown once and stored nowhere,** and the name the owner gives it never reaches the bot.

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
- **What an outside program sent is read only by a model without tools,** and the bot sees only that record, masked and
  marked as outside content. The secretary's files are read-only to every model command.
- **A letter is never lost to an outage:** it stays new until a reading succeeds or its files are gone.
- **Nothing is handed on without the owner's schedule or request,** and an inactive account gets nothing.
- **A lesson call goes to its project only on the owner's press,** one call per press: no schedule, run or retry
  ever sends one, and a press that failed sends nothing later by itself.

## Decisions behind it

- [owner_inbox_single_intake](../../04_solution_strategy/decisions/owner_inbox_single_intake.md): the one door, the
  binding of a connection to one box, the mailbox model and why.
- [VOICE_NOTES_RFC](../../10_rfcs/VOICE_NOTES_RFC.md): the whole design, the owner's decisions and the phases.
- [inbox_secretary](../../04_solution_strategy/decisions/inbox_secretary.md): the secretary, why a tool-less reader,
  and why what a program sent may reach the bot this way.
- [lesson_calls_in_owner_inbox](../../04_solution_strategy/decisions/lesson_calls_in_owner_inbox.md): why lesson calls
  wait here for the owner's press, and why one at a time.

## Where to start reading

- `src/domain/owner_inbox.py`: the item, its states and the schedule record.
- `src/services/owner_inbox_service.py`: receiving, preparing, running, retrying and the tick.
- `src/services/voice_note_item_type.py` and `src/services/voice_note_wake.py`: the voice kind and its wake-up.
- `src/web/cabinet_owner_inbox.py`: the owner's list in the Cabinet.
- `src/composition/owner_inbox_types.py`: which kinds are registered, and which of them are boxes.
- `src/domain/owner_inbox_intake.py`: the box, its caps, the closed set of answers and refusal reasons.
- `src/domain/inbox_envelope.py`: the envelope's form and limits, where its files go and what the item keeps.
- `src/domain/attachment_kind.py`: a file's kind from its bytes. `src/domain/prohibited_content.py`: the full-number
  masking.
- `src/services/inbox_intake_service.py`: every limit, the files before the item, and the answer to each envelope.
- `src/composition/inbox_intake_mcp_setup.py`: the door and its one tool.
- `src/domain/money_transaction.py`: the money box. `src/services/envelope_box_item_type.py`: the one kind of every
  envelope box.
- `src/services/inbox_secretary_service.py` and `src/domain/inbox_secretary.py`: the secretary's session, the notes on
  repeated files and the file it writes; `src/agents/inbox_secretary_agent.py`: the reading of one letter.
- `src/web/cabinet_inbox_connections.py`: the owner's list of connections and keys in the Cabinet.
- `src/web/cabinet_inbox_schedules.py` and `src/services/inbox_schedule_settings_service.py`: each box's schedule as
  the owner sets it.
- `src/domain/inbox_key.py` and `src/services/inbox_key_service.py`: an inbox key, its shape, mint, lookup and delete.
- `src/domain/coaching_types/learning/lesson_call.py` and
  `src/services/coaching_types/learning/lesson_call_item_type.py`: the lesson call, its week and its send;
  `src/services/coaching_types/learning/tutor_call_handoff_service.py`: how a call reaches the box and how the call
  page names its call.
