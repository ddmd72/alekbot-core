"""The capability catalog in English: one `Feature` per capability (the model and its renderer:
`src/domain/capability_catalog.py`). Only the model reads it, inside the help agent's answer, so it exists in English
only. A fact lives here only when the model needs it to answer correctly; how the user works with a feature lives in the
user guide (`src/locales/user_guide/`), which a feature names by its `guide` targets.
"""
from src.domain.capability_catalog import CapabilityCatalog, Feature

_MEMORY = Feature(
    id="memory",
    title="Memory",
    what=(
        "I build a knowledge base about you from your own messages (and from your emails, when Gmail is connected) "
        "and use it in every answer; what you say reaches it in the background, hours later, not at once.",
        "A question about what I know about someone or something is answered from it.",
        "Facts from a document, a file, an email or a search result become memory only through you: I propose the "
        "list and a `$memory save` code, and you send the code yourself.",
        "When I cannot tell whether an older fact still holds, I ask you about it, one fact at a time.",
        "Other AI assistants you connect to my memory inbox can send me what they learned about you; nothing they "
        "send becomes memory until you confirm each item in the Cabinet.",
        "Your facts can be browsed, searched, filtered by life area, deleted and corrected in the Cabinet's Memory "
        "tab; Memory can be closed behind a four-digit PIN, which the Cabinet then asks for before showing your "
        "facts.",
    ),
    where=("Memory", "Memory → From your assistants", "Settings → Security → Memory PIN",
           "Settings → Connections → Memory from assistants"),
    commands=("$memory save CODE", "$consolidate"),
    guide=("memory", "memory/questions", "memory/from-assistants"),
    intents=("search_memory",),
)

_YOUR_DATA = Feature(
    id="your-data",
    title="Your data: a copy and its restore",
    what=(
        "Download my data gives one ZIP of JSON files (memory, conversations, reminders, the mail and drive index), "
        "behind the Memory PIN when one is set; Restore from archive gives back memory facts from such an archive.",
    ),
    where=("Settings → More → Data & privacy → Download my data", "Settings → More → Data & privacy → Restore from archive"),
    guide=("memory/your-data",),
)

_WEB = Feature(
    id="web",
    title="Web search, maps and reading a link",
    what=(
        "Real-time search: news, prices, weather, public events, documentation, anything that needs current "
        "information.",
        "Places and routes, with clickable Google Maps links, directions, reviews and opening hours; the City row "
        "sets your city for weather, maps and local tips.",
        "Reading a link you paste: a summary, extracted data, or an answer about its content.",
    ),
    where=("Settings → Profile → City",),
    guide=("search",),
    intents=("search_web", "fetch_url", "maps_query"),
)

_MAIL = Feature(
    id="mail",
    title="Email (Gmail)",
    what=(
        "Connected in the Gmail row (\"Connect Gmail\", then choose the index mode and start indexing; the daily "
        "auto-index takes an hour of its own).",
        "I index your inbox: search by topic, sender, date and content, the full email, and its attachments, scanned "
        "PDFs included. The full email lists each attachment with a reference, so a later turn can open the same file "
        "again.",
        "I can send an attachment to the chat. Attachments of active kinds (HTML, SVG, Office files with macros, "
        "shortcuts, programs, scripts) are neither forwarded here nor saved to the drive; those are opened in Gmail.",
        "Daily email digest: every morning a review of the past 24 hours of your inbox (key emails, action items); "
        "switched on, with its hour, under Daily email review.",
        "Disconnecting deletes the email index built from Gmail after 24 hours, unless the same account is "
        "reconnected before then; \"Delete data\" removes the indexed emails at once.",
    ),
    where=("Settings → Connections → Gmail", "Settings → Connections → Gmail → Daily email review"),
    guide=("search/mail",),
    intents=("search_emails", "get_email_details", "open_email_attachment"),
)

_CALCULATIONS = Feature(
    id="calculations",
    title="Calculations",
    what=(
        "Exact computations in a Python sandbox, no rounding errors or guessing: arithmetic and unit conversions, "
        "dates and time differences, loans and interest, everyday figures.",
    ),
    intents=("compute_math", "compute_datetime", "compute_finance", "compute"),
)

_IMAGES = Feature(
    id="images",
    title="Images",
    what=(
        "I create and edit images with an image-generation model; for an edit you attach the photo.",
        "Before generating I ask a couple of clarifying questions when they are needed (style, purpose, any text that "
        "must appear).",
    ),
    guide=("workspace/make",),
    intents=("generate_image", "edit_image"),
)

_VIDEO = Feature(
    id="video",
    title="Video",
    what=(
        "I create and edit short videos with a video-generation model: by default a 5-second clip at standard "
        "quality, longer or sharper when you ask; a video takes a few minutes, and I send it here when it is ready.",
    ),
    guide=("workspace/make",),
    intents=("generate_video", "edit_video"),
)

_DOCUMENTS = Feature(
    id="documents",
    title="Documents",
    what=(
        "A Word document (DOCX) as a file; a PDF as a file with an HTML preview link; a one-page HTML layout as a "
        "public link. Each is made in the background: I confirm the request and the file arrives shortly after.",
    ),
    guide=("workspace/make",),
    intents=("create_document", "create_pdf", "create_html_page"),
)

_TASKS = Feature(
    id="tasks",
    title="Tasks (Microsoft To Do)",
    what=(
        "Connected in the Microsoft To Do row with a Microsoft account.",
        "I manage your To Do list in conversation: create, search, update, complete and delete tasks.",
        "Recurrence: daily, weekdays (Mon–Fri), weekly on chosen days, monthly, yearly, each every N periods. A due "
        "date without a reminder time gets a reminder at 20:00 the evening before.",
    ),
    where=("Settings → Connections → Microsoft To Do",),
    intents=("manage_user_tasks",),
)

_REMINDERS = Feature(
    id="reminders",
    title="Reminders",
    what=(
        "A reminder fires on schedule and starts a new conversation that carries out its instruction; it is an "
        "action, not only a notification.",
        "Once, or repeating on a calendar rule (several days or times in one reminder), never more often than every "
        "5 minutes; a repeating reminder runs until it is deleted or its instruction's stop condition is met.",
        "Every create, update and delete is confirmed by a message. I also set, update and delete reminders on my own "
        "initiative, always with the same message.",
        "A reminder can also carry a workspace file — a long instruction or a running record — that its run follows "
        "and keeps up to date.",
        "The Reminders tab lists every reminder (yours and mine) and creates, edits and deletes them.",
    ),
    where=("Reminders",),
    guide=("workspace/reminders", "workspace"),
    intents=("manage_self_reminders",),
)

_CHAT_FILES = Feature(
    id="chat-files",
    title="File attachments",
    what=(
        "Files sent in the chat are stored: I read them on any later turn, use them as material for a document, "
        "delete them, and send any file back as a file (a chat file, a document I made, a drive file or an email "
        "attachment).",
        "Chat attachments are kept for 30 days; the drive keeps files for good. Anything convertible to text (DOCX, "
        "PDF, CSV, TXT, XLSX and similar) is read, and images are looked at.",
    ),
    guide=("search/attachments",),
    intents=("open_file", "delete_file", "send_file_to_user"),
)

_DRIVE = Feature(
    id="drive",
    title="Your drive (long-term files)",
    what=(
        "Google Drive (several Google accounts are fine) or OneDrive, connected on the Drives tab with \"Add a "
        "drive\". Google Docs, Sheets and Slides are read and searched, not edited; folders shared with you can be "
        "chosen.",
        "Several drives: each has a name; I search all of them unless one is marked searched only when named, and a "
        "file on two drives shows once, with \"also on\".",
        "I keep a note on a whole drive, like a file note, and use it to tell your drives apart.",
        "Every drive setting — its name, the folders I index, the folder I may write into, the primary drive, search, "
        "indexing, transcription, connect and disconnect — is set in the Cabinet; in chat I only point you there.",
        "I save files (to the drive's Inbox or a named folder), write text files, browse, open, rename and move, "
        "create folders, add a line to a note, replace a file with a new version, and delete a file or folder to the "
        "drive's recycle bin with a note in chat of what was deleted.",
        "Search by name (typos and transliteration are fine), type, date, folder and where a photo was taken; "
        "\"Search my drive\" must be on in the Cabinet.",
        "I answer from what is written in your documents, and I read scans, screenshots and photographed receipts "
        "too; I tell you which file the answer came from.",
        "Recordings (audio and video), once transcription is on: found by what was said and opened as a transcript; "
        "the recording itself comes as a link. Transcripts of deleted recordings stay in the Archive of the "
        "`_Transcripts` folder, found when you ask me to \"search in deleted files\".",
        "A very long document (over 60,000 characters, about 30 printed pages) is never read whole: I read it in "
        "parts, by what it says or a page at a time.",
    ),
    where=("Drives", "Drives → Add a drive", "Settings → Connections → Drives"),
    guide=("search/drive",),
    intents=("work_with_drive_files",),
)

_FILE_NOTES = Feature(
    id="file-notes",
    title="What you tell me about a file",
    what=(
        "What you tell me about a file or folder is kept with it (never on the drive itself, never in memory), and "
        "search finds the file by it; you see exactly what was kept, and you can add to it, undo it or drop it.",
        "What you said about a file you deleted is kept: ask me to \"search in deleted files\" to find it; to erase "
        "everything you told me about all your files (present and deleted) with its history, type "
        "`$drive-notes erase-all`; I reply with a confirming command to send back.",
    ),
    commands=("$drive-notes erase CODE", "$drive-notes erase-all"),
    guide=("search/file-notes",),
    intents=("work_with_drive_files",),
)

_VOICE_MESSAGES = Feature(
    id="voice-messages",
    title="Voice messages",
    what=(
        "A voice message in Slack or Telegram is transcribed and treated exactly as typed text, memory included; an "
        "uploaded audio file stays an attachment.",
        "The languages you speak are chosen in the Voice message languages row, several at once.",
    ),
    where=("Settings → Profile → Voice message languages",),
    guide=("chats/voice",),
)

_CALLS = Feature(
    id="calls",
    title="Calls with Lelik",
    what=(
        "Calling my number from your linked phone: I hang up and call back within seconds, and the callback proves it "
        "is you (no PIN). You talk to Lelik, my voice partner, who knows what I know about you and our recent chat.",
        "A browser call: the call button on the Cabinet's Home tab (no dialing, no callback); how the call screen opens "
        "is set in the Call modes row.",
        "During a call Lelik checks memory and quick facts on the web himself and hands bigger errands to me; a short "
        "note about the call lands in chat and joins memory.",
        "Tell Lelik to speak slower, clearer or faster, in any words and at any moment of any call, interpreter calls "
        "included: the speed of his voice changes, not only his words. The tutor remembers it for your next call.",
        "In a language course each lesson has a part in the chat and a call with Lelik, which is its homework, about ten "
        "minutes. You send the call to the course with one press when it is over, on the call page or for a week from the "
        "Cabinet, or ask Lelik to send it; the lesson counts once I have read it.",
        "Ask Lelik not to interrupt or to hear you out, in any call: he waits longer after you fall silent, and each of "
        "his answers comes later by as much. It lasts for that call; ask for the usual pause to go back.",
    ),
    where=("Home", "Settings → Voice → Call modes", "Settings → Connections → \"Telegram, Slack, phone\""),
    guide=("chats/calls", "iphone/calls"),
)

_GEO = Feature(
    id="geo",
    title="Sharing where you are",
    what=(
        "`$geo` in your Slack direct messages with me gives a one-time link (valid for 10 minutes) that shares your "
        "position; in Telegram a location pin; in a browser call with Lelik the geo button. Your home location is "
        "never changed by it.",
        "Send my location to Lelik when a call starts in the app: with this switch on, every plain or interpreter call "
        "with Lelik started from the iPhone app begins by sending your current position, if the app may use location, "
        "so Lelik knows where you were when the call started without asking. Browser calls, phone calls and the tutor "
        "never get it; in a browser call the geo button shares your position on demand. The position itself stays in "
        "that call and is not saved to chat or memory.",
        "Interpreter languages: your language and the language the interpreter translates into when it does not know "
        "where you are. An interpreter call translates into the main language of the country you are in when the call "
        "learns your position, otherwise into the language set here, otherwise into English; your language is the one "
        "set here or, if none, your conversation language. Asking Lelik during the call changes the pair for that call.",
    ),
    where=("Settings → Voice",),
    commands=("$geo",),
    guide=("chats/geo", "iphone/calls"),
)

_CHATS = Feature(
    id="chats",
    title="Chats, the main chat and agents",
    what=(
        "Slack (direct messages and the channels I was added to) and the private Telegram chat; the chat accounts and "
        "the phone for calls are linked in the \"Telegram, Slack, phone\" row, which needs the Memory PIN for a new "
        "chat account when one is set.",
        "The main chat receives reminders, daily reviews and alerts; a chat can be bound to one agent, and what is "
        "written there does not go into memory.",
    ),
    where=("Settings → Connections → \"Telegram, Slack, phone\"",),
    commands=("$primary", "$agent list", "$agent NAME", "$agent off", "$new"),
    guide=("connect", "chats"),
)

_LANGUAGE = Feature(
    id="language",
    title="Time zone and languages",
    what=(
        "The time zone is used for reminders, auto-index times and time expressions; it is saved as soon as it is "
        "picked.",
        "Interface language is the Cabinet's language (Ukrainian, English, French, Spanish or the system's); Reply "
        "language is \"As I write\" (the default) or \"Always in …\", the interface language.",
    ),
    where=("Settings → Profile → Timezone", "Settings → Profile → Interface language",
           "Settings → Profile → Reply language"),
    guide=("chats/language",),
)

_SKILLS = Feature(
    id="skills",
    title="Skills",
    what=(
        "A skill is a saved procedure I follow every time a kind of request comes up; I draft it as a file with a "
        "save command, and nothing is active until you send the command.",
        "Two skills are built in for everyone: one walks you through creating your own skill, and one maps the "
        "competencies of a profession into a Domain Manifest.",
    ),
    commands=("$skill list", "$skill NAME", "$skill save CODE", "$skill delete NAME"),
    guide=("skills",),
    intents=("domain_research",),
)

_WORKING_FILES = Feature(
    id="working-files",
    title="Working files",
    what=(
        "For a long task or a recurring job I keep my own working files — a plan, a running record, a long "
        "instruction a reminder follows — and show them to you when you ask. Every change keeps the previous "
        "version, so anything can be brought back.",
    ),
    guide=("workspace", "cases"),
)

_PROJECTS = Feature(
    id="projects",
    title="Project channels",
    what=(
        "A project is a private Slack channel for one long piece of work, a goal or an area: I propose it whole (name, "
        "type, modules, brief, and the model with its cost next to your usual one) and you create it with one button; "
        "in a project's channel every change is a proposal with a button. Slack only.",
        "A language course is one kind of project: tell me which language you want to speak, and I teach you over weeks.",
        "`$project help` answers in any chat, Telegram included, with the short list of the `$project` commands and a "
        "link to the guide's Projects section.",
    ),
    commands=("$project NAME MODE", "$project NAME", "$project add MODULE", "$project mode MODE",
              "$project subprojects", "$project list", "$project off", "$project save CODE", "$project help"),
    guide=("projects",),
    intents=("manage_project",),
)

_WORKERS = Feature(
    id="workers",
    title="Outside workers and deep research",
    what=(
        "A long task (deep research, another outside worker) leaves only after you confirm its exact text; the result "
        "comes back as a file in the same chat. Workers are switched on by the administrator; the External workers row "
        "(shown only then) issues the keys for programs of yours, each key shown once.",
        "Deep research in two passes: when on, a critic checks the result of a deep research and improves it.",
    ),
    where=("Settings → Connections → External workers", "Settings → More → Deep research in two passes"),
    commands=("$task send CODE",),
    guide=("workers",),
    intents=("deep_research", "work_with_external_tasks"),
)

_SECURITY = Feature(
    id="security",
    title="Security",
    what=(
        "Devices lists where you are signed in to the Cabinet, one plain line each (device, app, how it signed in, "
        "last active), and signs out all other devices or all of them; Face ID "
        "and passkeys adds a passkey that signs you in without Google and confirms a call to Lelik; If a phone is lost "
        "gives the steps to cut a lost phone off.",
    ),
    where=("Settings → Security → Devices", "Settings → Security → Face ID and passkeys",
           "Settings → Security → If a phone is lost"),
    commands=("$devices", "$devices off"),
)

_TEAM = Feature(
    id="team",
    title="Team (account owner only)",
    what=(
        "The account owner invites a person by email: the invite link works once, and its status shows as Active, "
        "Accepted or Expired.",
    ),
    where=("Settings → More → Team",),
)

_VOICE_NOTES = Feature(
    id="voice-notes",
    title="Voice notes and the inbox",
    what=(
        "In the iPhone app you can record a voice note for me even on a locked phone (once it has been unlocked since "
        "it was switched on), by asking Siri (\"Ask Alek to write this down\") or from the app's control; it is "
        "encrypted on the phone and sent when there is a network, so a note recorded offline waits in the app and "
        "goes out later.",
        "I transcribe each note and keep it word for word in your workspace, one file per note under "
        "references/voice-notes/, which I read and copy but never change; then it waits in your inbox for its run. "
        "Today the inbox holds only voice notes from the iPhone app. It is not my memory inbox, whose items from "
        "other assistants you confirm in the Cabinet's Memory tab, and not the drive's Inbox folder. A voice message "
        "you send me in chat is not a voice note and does not go there.",
        "At the time you chose in Settings, in the Inbox group's Voice notes row (once a day by default), I go "
        "through your new notes in our main chat by "
        "your own protocol for them, a skill you can change by telling me how to do it next time, and propose what "
        "each should become: a reminder, a project item, a fact to remember, or nothing. I do nothing before you "
        "answer. `$inbox` hands me the new notes now and `$inbox status` says what waits and when it next runs.",
        "The Cabinet's Inbox tab lists your notes with their status (new, handed to me, or could not be processed, "
        "with Retry) and a Process now button; when Memory is closed behind its PIN, the same PIN closes this tab. A "
        "note becomes a memory fact only when you confirm the fact I propose.",
    ),
    where=("Inbox",),
    commands=("$inbox", "$inbox status"),
    guide=("iphone/notes", "iphone/siri", "iphone/action-button"),
)

_CABINET = Feature(
    id="cabinet",
    title="The Cabinet and the guide",
    what=(
        "The Home tab, the Cabinet's first screen: a status overview (memory open or closed, questions waiting, "
        "drives, the next reminder, connections), the call button for Lelik and a link to the guide.",
        "The guide \"How to work with me\" comes as a file with `$guide` and is also a page in the Cabinet; `$help` "
        "lists every command.",
    ),
    where=("Home",),
    commands=("$help", "$guide"),
    guide=("why",),
    intents=("user_guide",),
)

CATALOG = CapabilityCatalog(
    title="What I can do for you",
    intro=(
        "This catalog lists everything I can do for you, one feature at a time: what it is, where it is switched on "
        "in the Cabinet, which chat commands belong to it, and which part of the guide explains how to work with it. "
        "It answers whether something exists and where to turn it on; how to work with a feature is in that part of "
        "the guide, which this catalog does not repeat. Every setting is made by you in the Cabinet: in chat I can "
        "only point you there."
    ),
    cabinet="Cabinet",
    where_label="Where",
    commands_label="Commands",
    guide_label="How to work with it: guide →",
    features=(
        _MEMORY, _YOUR_DATA, _WEB, _MAIL, _CALCULATIONS, _IMAGES, _VIDEO, _DOCUMENTS, _TASKS, _REMINDERS, _CHAT_FILES,
        _DRIVE, _FILE_NOTES, _VOICE_MESSAGES, _CALLS, _GEO, _CHATS, _LANGUAGE, _SKILLS, _WORKING_FILES, _PROJECTS,
        _WORKERS, _SECURITY, _TEAM, _VOICE_NOTES, _CABINET,
    ),
)
