"""User-facing guide — what the system can do for the end user.

Returned by the user_guide intent (HelpAgent). SmartAgent re-presents
this in the user's language via LANG_MIRROR/LANG_FIXED.

Update this file when adding new agents or cabinet features.
Referenced from: CLAUDE.md, README.md
"""
from ..domain.ui_messages import UIMessage
from ..locales.en import UI_STRINGS as _EN_UI_STRINGS


_GUIDE = """
*What I can do for you*

---

*Memory*
I build a personal knowledge base about you over time — automatically from our conversations and from your emails (if connected). I use this context in every response.

How to use:
- What you tell me in your own messages is remembered automatically by background consolidation
- To remember facts from a document, file, email or search result, ask me: I show you the list, and you save it by pasting the `$memory save` code I send. Saved facts appear in memory after background consolidation
- Other AI assistants you connect to my memory inbox (a separate connector, added by you) can send me things they learned about you in their own conversations. Nothing they send becomes memory by itself: I sort it once a day, and what is worth keeping waits in Cabinet → Memory → From your assistants, where you check each item and press "True" or "Not true". About an hour after your last "True" the confirmed items are added to memory like any other fact
- Search what I know: "what do you know about my car?", "find everything about my apartment renovation"
- I automatically pick up important facts from conversations — you don't need to instruct me to remember everything
- When I cannot tell whether an older fact is still true, I ask you one question at a time, quoting the fact. Answer with one digit by replying to my question (1 yes, 2 no longer, 3 never, 4 don't remember), press a button under it in Slack, or answer in Cabinet → Memory. Your own words in a reply work too. Once a week I list what I put aside; to bring a fact back, tell me in chat that it is still true

Your facts are visible in Cabinet → Memory, where you can browse, search, filter by category, and delete individual entries. You can close Memory behind a four-digit PIN (Cabinet → Settings → Security → "Memory PIN"): the Cabinet then asks for it before showing your facts.

---

*Web search, maps, and URL reading*
- Real-time search: news, prices, weather, public events, documentation — anything requiring current information
- Places and routes: "pharmacy near Main Square open now", "best sushi in Springfield city center", "distance from Springfield to Shelbyville by car" — results include clickable Google Maps links with directions, reviews, and hours
- Reading a URL: paste a link and ask me to summarise, extract data, or answer a specific question about its content

---

*Email* (requires a Gmail connection: Cabinet → Settings → Connections → Gmail)
I index your inbox and make it fully searchable. Three levels of access:
1. Search: "find emails from my accountant about the 2024 tax return" — I search by topic, sender, date, content
2. Full email: "show me the full text of that email" — I fetch the complete body
3. Attachment: "read the PDF attached to that invoice" — I open it and read the content, including scanned PDFs. The full email lists each attachment with a reference, so a later turn can open the same file again

4. Send an attachment to the chat: "send me that invoice PDF" — I upload the file here. Attachments of active kinds (HTML, SVG, Office files with macros, shortcuts, programs, scripts) are neither forwarded here nor saved to the drive; open those in Gmail

These steps can chain in one conversation — search → read full email → read attachment → send it.

*Daily email digest* — every morning I send you a structured review of the past 24 hours in your inbox: key emails, action items, things requiring attention. Switch it on and set the time in Cabinet → Settings → Connections → Gmail → "Daily email review".

---

*Calculations*
I run exact computations in a Python sandbox — no rounding errors, no guessing.
- Math and conversions: "what is 17% of €4,380?", "convert 180 cm to feet and inches"
- Dates and time: "how many days until 15 August?", "what day of the week was I born if my birthday is 1 January 1980?", "time difference between Springfield and Tokyo right now"
- Finance: "monthly payment on a €250,000 mortgage at 3.5% over 25 years", "compound interest on €10,000 at 4.5% over 10 years"
- General: "calculate my BMI — 64 kg, 168 cm", "average of these numbers: 14, 27, 33, 8"

---

*Images*
I can create and edit images using a dedicated image-generation model.
- Create: "draw me a cozy reading nook with warm lighting", "make an icon for a weather app"
- Edit: attach a photo and ask, e.g. "remove the person in the background", "change the sky to sunset"

Tell me what you want in your own words — I'll ask a couple of clarifying questions if needed (style, purpose, any text that must appear) before generating.

---

*Video*
I can create and edit short videos using a dedicated video-generation model.
- Create: "make a video of a paper airplane gliding through a sunlit office", "animate this photo of my dog running"
- Edit: attach a video and ask, e.g. "change the sky to a sunset", "make the lighting warmer"

By default I make a short 5-second clip at standard quality — tell me explicitly if you want it longer or higher-resolution. Video takes a few minutes to render; I'll let you know it's on the way and send it to you here once it's ready.

---

*Tasks* (requires a Microsoft To Do connection: Cabinet → Settings → Connections → Microsoft To Do)
I manage your task list through natural conversation — create, search, update, complete, and delete tasks.

Examples:
- "Add a task: call the insurance company before Friday"
- "What tasks do I have this week?"
- "Complete the budget review task"
- "Remind me every weekday to check emails at 9am" — creates a recurring task

Recurrence options: daily, weekdays (Mon–Fri), weekly on specific days, monthly, yearly.
If you set a due date without specifying a reminder time, I automatically set a reminder for the evening before.

---

*Self-reminders*
I can set reminders that fire on schedule and start a new conversation automatically — not just a notification, but an actual action executed on your behalf.

Examples:
- "Remind me every Monday morning to review my weekly goals"
- "In 3 hours, remind me to check on the delivery"
- "Every first of the month, remind me to reconcile my expenses"

Recurrence options: one-time, hourly, daily, weekly, monthly.
When a reminder fires, I act on the instruction you wrote — I don't just ping you, I execute the task in a new conversation.
After every create/update/delete you receive an immediate confirmation message.
A reminder can also carry a workspace file — a long instruction or a running record — that its run follows and keeps up to date.

⚠️ I also use this mechanism for myself. I may set, update, or delete reminders on my own initiative — for example, to follow up on something we discussed, to check on a task I delegated, or to remind myself about something time-sensitive. This is intentional proactive behaviour, not a bug. You will always receive a notification when I do this, so you can delete or modify the reminder if you don't want it.

---

*File attachments*
Send me files directly in the chat — documents, images, PDFs, spreadsheets. I store them securely and can:
- Read and analyse the content on any subsequent turn (no need to re-upload)
- Use files as source material for document generation (PDF, DOCX, HTML page) — e.g. "create a PDF from this file"
- Delete files when you no longer need them
- Send any file back to the chat as a file — a chat file, a document I made, a drive file or an email attachment

Chat attachments are kept for 30 days; to keep a file, ask me to remember it on your drive. Supported: anything that can be converted to text (DOCX, PDF, CSV, TXT, XLSX, etc.) plus images for visual analysis.

---

*Your drive (long-term files)*
Connect your drive in the Cabinet. Then:
- Connect a Google account (several are fine) or OneDrive in the Cabinet. Google Docs, Sheets and Slides are read and searched, not edited; folders shared with you can be chosen in the Cabinet
- Several drives: connect more than one in the Cabinet and name each; I search all of them unless you mark one "searched only when named", and a file on two drives shows once, with "also on"
- "My work drive is Acme files" — I keep a note on a whole drive, like a file note, and use it to tell your drives apart
- Every drive setting — its name, the folders I index, the folder I may write into, the primary drive, search, indexing, transcription, connect and disconnect — is set in the Cabinet; in chat I only point you there
- "Remember this file" — I keep it in your drive's Inbox, or in the folder you name, under a clear name
- "Write this down as a note" — I create a text file (md, txt, csv, json, html and similar) in your drive
- "What's in Meetings?" — I browse your folders
- "Find the lease contract", "photos from Rome last August", "all my spreadsheets" — I search your drive by name (typos and transliteration are fine), type, date, folder and where a photo was taken. Turn on "Search my drive" in the Cabinet first
- "This one is the bathroom repair invoice from Reformas Exemplo", "it's an invoice, not a receipt" — I keep what you tell me about that file or folder with it (never on the drive itself, never in memory) and search then finds the file by it; you see exactly what was kept, and "add the IVA amount", "undo that", "forget what I said about it" or "erase its history" work too. What you said about a file you deleted is kept: ask me to "search in deleted files" to find it; to erase everything you told me about all your files (present and deleted) with its history, type `$drive-notes erase-all`; I reply with a confirming command to send back
- "What's the notice period in my lease?", "how much was the March electricity bill?", "find invoice INV-2024-417" — I answer from what is written in your documents, and I read scans, screenshots and photographed receipts too; I tell you which file the answer came from
- Recordings (audio and video) on your drive, once transcription is on for you: I find them by what was said and open their transcript; the recording itself comes as a link when you ask for it
- Once transcription is on, transcripts of recordings that were deleted stay in the Archive of the `_Transcripts` folder on your drive: ask me to "search in deleted files" and I find them by what was said
- A very long document (over 60,000 characters, about 30 printed pages) is never read whole: I read it in parts, by what it says or a page at a time
- Open, rename, move, create folders; add a line to a note; replace a file with a new version
- Delete a file or a whole folder — I post a note in chat with what was deleted; it stays in your drive's recycle bin
Chat attachments are temporary; the drive is where files are kept.

---

*Voice messages*
Record a voice message in Slack or Telegram instead of typing — I transcribe it and treat it as
if you had written it. That means it works with everything else: memory, mail, tasks, documents,
and it goes into long-term memory the same way typed messages do.

You can set which languages you speak in Cabinet → Settings → Profile → "Voice message languages" — several at once, so switching languages
mid-sentence is fine. If I cannot make out a recording I will say so rather than guess.

An audio *file* you upload is different: that stays an attachment, and I read it as file content.

*Phone calls*
Dial my number from your bound phone. I say "calling you back" and hang up, then call you back
within seconds. The callback is what proves it is you, so there is no PIN. On the phone you talk to
Lelik, my voice partner. He knows what I know about you, including our recent chat, and he answers
from that. You can interrupt him the way you would a person. When you hang up, a short note about
the call lands here, and I remember it from then on. During a call he checks your memory and quick
facts on the web himself, and brings me anything bigger. A question he asks me he waits for and
answers aloud; an errand ("remind me…", "send me the links") he hands me and carries on talking,
and I report the outcome here. Nothing lands in chat unless you ask for it or I answer something
for him with links or a table.

You can also call from your browser instead of your phone: a one-button call page in the Cabinet
(no dialing, no callback) reaches the same Lelik, in clearer audio, over the same summary and
memory pipeline as a phone call. How the call screen opens (in the Cabinet or on a separate screen) is set in Cabinet → Settings → Voice → "Call modes".

---

*Sharing where you are*
Tell me your position on purpose, and I keep it in our conversation so I can relate to it later ("if you are still at the gym").

How to use:
- Slack, in your direct messages with me: send `$geo`. I reply with a one-time link (valid for 10 minutes). Open it on your phone or computer, and the page shares your position with me. `$geo is the Iron Temple gym still open?` asks that question together with the place
- Telegram: send a location pin (the attachment menu → Location). I note the point, its accuracy and the nearest address, and answer if you wrote text with it
- Lelik: during a web call, press the geo button on the call page to share where you are
- Your home location is not changed by any of this

---

*Documents*
I create formatted documents delivered directly in the chat.

- *Word document (DOCX)*: "write a formal complaint letter to my landlord about the broken heating and send it as a Word file" — I generate the document and deliver it as a file
- *PDF*: "create a professional invoice PDF for €2,400 consulting services in March" — I generate and deliver both an HTML preview link and a PDF file
- *HTML page*: "make a visual one-page summary of my investment portfolio with charts" — delivered as a public link; I automatically source real photos for visual content when relevant

All three are generated asynchronously — I confirm the request and the file arrives shortly after.

---

*Skills*
A skill is a saved procedure — a set of steps I follow every time a particular kind of request
comes up, instead of being re-explained from scratch. A few generic ones come built in; the rest
are yours, built from how you actually work.

How to get one:
- Just ask: "remember how to do this" or "turn that into a skill"
- I'll also offer on my own, when you've walked me through a multi-step procedure I'll need again

How saving works: I draft the skill and send it to you as a file (so you can read exactly what
you're approving), plus a short command below it. Paste that command back to me and it's saved —
nothing is active until you do that.

All chat commands, with when to use each: `$help`.

Built-in skills everyone has: one that walks you through creating your own skill, and one that
maps the competencies of a profession into a Domain Manifest (e.g. to design an agent or a
learning plan).

---

*Project channels*
For long work — preparing for an exam, a research topic, an area you keep up — make a private Slack channel, invite me and tell me there what the work is: I propose the whole project (its name, type, modules, brief and the model it runs on, with what that model costs next to your usual one) and you create it with one button. When your main chat is in Slack, I can propose one there without a channel, and tell you what projects you have. Inside a project's channel, tell me what to change: I propose adding or removing a module (its files stay), switching the project's model (with the cost next to your usual one; it applies from your next message), or making the channel an ordinary chat again (the project and its files stay); each takes effect only when you press its button. You can also send `$project NAME goal` (or `area`) yourself.
In the project's channel I lead the work, not only answer: we start from the finish line (what "done" looks like; for an area you keep up, the standard you want to keep) and work back to milestones and the next step; once a week I go over with you where things stand, and when a stage ends I suggest a short look back at what worked and what to change.
In the project's channel I keep the whole conversation, everything we did included, and between sessions I write it down in the project's files: where the work stands, the decisions, the next step and the full transcript. The project also keeps its notes, a list of the materials you use for it, and a folder of its own files. Nothing from that channel goes into your memory. The project's brief and rules are yours: I only draft them, and a draft changes nothing until you press Save or send the `$project save` command that comes with it.
Each project has a short id for its folder and a title in your own words, which I show first; you can call a project by either, or by another name you gave it, from any chat ("bind this channel to the garden shed"). If your words could mean more than one project, I ask which. To call it differently, say so ("call this project the tool shed"): I propose the new name with a button, and only the name changes, not its files or its channel.
When the work is done, or you drop it, say so in the project's channel or in your main chat ("close this project, it's done"): I propose closing it with a button. A closed project goes to the archive: its files stay and you can still read them, and you can open it again by telling me in a free channel that the channel is for it. If the project still had reminders, I list them in your main chat so you decide which to keep. `$help` lists the project commands.
How projects work, step by step and with examples (where each thing is kept, the two types, the modules, the brief and the rules, the model and its cost, finishing, other people in the channel, what to tell me), is the guide's Projects section. `$project help` answers in any chat, Telegram included, with the short list of the `$project` commands and a link to that section; `$guide` sends the whole guide as a file.

---

*Working files*
For a long task or a recurring job I can keep my own working files — a plan, a running record, a long instruction a reminder follows — and show them to you when you ask: "keep a file for the garden shed", "where are we with the summer trip?", "show me your workspace". Every change keeps the previous version, so anything can be brought back.

---

*How to work with me*
A guide to getting the most out of me: how memory, chats as projects, skills, working files, cases, outside workers and search fit together, and when to change how you work with me, with phrases you can send me.
Send `$guide` and I deliver it as a file; it is also a page in the Cabinet.

---

*Cabinet — what you can configure at your personal dashboard*

*Settings → Connections*

Telegram, Slack, phone: the "Telegram, Slack, phone" row links your chat accounts and your phone number for calls. Linking a new chat account needs your Memory PIN if you set one. External workers: the "External workers" row (shown only when outside workers are enabled for you) issues the keys for programs of yours that pick up tasks I hand them; a key is shown once.

Gmail (Settings → Connections → Gmail):
1. Click "Connect Gmail" → authorise via Google → you'll return to Cabinet with confirmation
2. Index emails: choose the index mode — "New mail only" (fastest, only new emails) or "History back to a date" (index backward to the date you choose) — then click "Start indexing"; indexing runs in background, you can leave the page
3. Auto-index: switch on "Daily auto-index" → select the hour ("Run at", in your timezone); it runs daily at that time
4. Daily review: switch on "Daily email review" → select the hour → I send you an inbox digest each morning at that time
5. Disconnect: "Disconnect" → confirm in the dialog → the email index built from Gmail is deleted after 24 hours unless you reconnect the same account before then; to keep a copy, download your data first (Settings → Data & privacy)
6. Delete indexed data: the "Delete data" link → permanently removes the indexed emails

Drives (the Drives tab; more than one can be connected):
1. Click "Add a drive" → authorise → the drive appears as a card; give it a name
2. Choose what I index: the whole drive or only the folders you pick
3. Choose the one folder I may write into (everything else stays read-only) and which drive is the primary
4. Set "searched by default" (off: searched only when you name the drive), indexing and transcription per drive
5. Disconnect: the drive's "Disconnect" button → confirm; if it was the primary you choose the next one; your notes on its files are kept as deleted-file notes

Microsoft To Do (Settings → Connections → Microsoft To Do):
1. Click "Connect Microsoft To Do" → authorise via Microsoft account → return to Cabinet
2. I can now read and manage your tasks from Slack/Telegram
3. Disconnect: "Disconnect Account" → confirm in dialog

*Memory tab*
- Browse all facts I know about you — displayed as cards, each labelled with its life area (Sport, Travel, Money, etc.) in your interface language
- Filter by life area: click a chip to show only the facts filed under that area (a fact I have not sorted yet shows its old category and appears under no chip)
- Search: type in the search bar and press Enter — semantic search across your entire knowledge base
- Switch the list between current facts, facts waiting for review, and facts set aside in the last 30 days (read-only)
- From your assistants: the items other AI assistants sent that I found worth keeping, one card at a time — edit the wording or the dates if needed, then "True" or "Not true"; an item you leave unanswered for 30 days expires
- Answer my memory questions: each fact I am unsure about is shown in full with buttons (yes / no longer / never); mark several at once with the checkboxes
- Delete a fact: click "Delete" on any card → confirm → fact is permanently removed
- Correct a fact: click "Edit" → enter the correction → copy the generated message → paste it to me in chat and I'll update the fact

*Home tab* (the first screen of the Cabinet): a status overview (memory open or closed, questions waiting, drives, the next reminder, connections), the call button for Lelik and a link to the guide "How to work with me".

*Settings tab* (groups: Account, Profile, Connections, Security, Voice, More)

Memory from assistants (Settings → Connections → "Memory from assistants"): the AI assistants connected to my memory inbox, how often I sort what they sent (every day, 2 days, 3 days, a week) and "Revoke" to cut an app off at once; the items themselves wait in Cabinet → Memory → From your assistants.

Security rows (Settings → Security): "Memory PIN" (above); "Devices" lists where you are signed in to the Cabinet and lets you log out all other devices or all devices; "Face ID and passkeys" adds a passkey that signs you in without Google and confirms a call to Lelik; "If a phone is lost" gives the steps to cut a lost phone off (send `$devices off`, remove it from your Apple or Google account, end its Telegram and Slack sessions).

Timezone (Settings → Profile → Timezone):
Pick from the list (organised by region: Europe, Americas, Asia & Pacific, UTC); it is saved as soon as you pick. Used for scheduling reminders, auto-indexing times, and interpreting time expressions. The "City" row (Profile) sets your city for weather, maps and local tips.

Language (Settings → Profile):
1. "Interface language" — the language of the Cabinet itself (Ukrainian, English, French, Spanish, or system default); it is also the language I answer in when the reply language is fixed
2. "Reply language":
   - "As I write" — I respond in the same language you write in (default)
   - "Always in …" — I always respond in the interface language, regardless of your input language

*Reminders tab* (its own tab in the Cabinet menu, not under Settings):
- View all your scheduled reminders (both self-set and bot-created)
- Create new reminders: set a label, instruction (what the bot should do), due date/time, and optionally a recurrence (hourly, daily, weekly, monthly)
- Edit existing reminders: change any field
- Delete reminders you no longer need

*Settings → Team* (account owner only)
1. Enter the person's email and click "Create invite" → an invite link is generated (it works once)
2. Click "Copy link" and send it to them
3. They open the link, complete signup, and join your account
4. Monitor invite status in the list below (Active / Accepted / Expired)

Deep research in two passes (Settings → More): when on, a critic checks the result of a deep research and improves it.

Download my data: Cabinet → Settings → More → "Data & privacy" → "Download my data" gives one ZIP of JSON files (memory, conversations, reminders, mail and drive index), protected by your Memory PIN; "Restore from archive" in the same place gives back memory facts from an archive you downloaded.
""".strip()

_COMMANDS_HELP_EN = _EN_UI_STRINGS[UIMessage.COMMANDS_HELP.value]
CAPABILITIES_TEXT = _GUIDE + "\n---\n\n" + _COMMANDS_HELP_EN
