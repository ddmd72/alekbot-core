"""
English UI messages library (playful tone).
Shared across all adapters (Slack, Telegram, Web, etc.)

Adapters can override specific messages if needed, but 99% will use these.
"""
from typing import Dict, List, Optional
from ..domain.ui_messages import StatusType, UIMessage


ENTERTAINMENT_INTROS: List[str] = [
    "Entertain yourself while I dig through the web",
    "While I search — hold an ironic pause",
    "Keep your brain busy while mine searches",
    "A fact break while I google",
    "Relax, it's a search, not a flight to Mars",
    "Hold this short story while I'm on my way",
    "While I rummage — here's your mini-dessert",
]

# Fallback prompts when user sends file without text
FILE_FALLBACK_IMAGE = "What's in this photo?"
FILE_FALLBACK_VIDEO = "What's in this video?"
FILE_FALLBACK_PDF = "Tell me about this document"
FILE_FALLBACK_DOCUMENT = "What's in this file?"
FILE_FALLBACK_GENERIC = "Take a look at this file"

# English messages (central library, playful tone)
EN_MESSAGES: Dict[str, List[str]] = {
    StatusType.THINKING.value: [
        "Contemplating the meaning of existence... and your question",
        "Syncing my neurons... please wait, this hurts",
        "Diving deep into my own mind",
        "Building logical chains... hoping they don't break",
        "Activating cognitive modules at full power",
        "Trying not to overheat from your brilliant ideas",
        "Consulting with my personality core",
        "Gathering my thoughts (they keep running away)",
        "Weighing the options... most are silly, hunting for the smart one",
        "Skimming my inner manual 'How to Sound Clever'",
        "Warming my circuits up to operating temperature",
        "Thinking so hard you can hear my fan spin up",
        "Consulting my subconscious... it's silent, as usual",
        "Switching off 'lazy mode', switching on 'genius mode'",
        "Summoning the muse... she's on a smoke break again",
        "Computing the answer across 47 parallel universes",
        "Dusting off my algorithms",
        "Meditating on your request like a proper monk",
        "Rebooting my common sense... almost there",
        "Looking for an answer worthy of your question",
        "Holding a pause for dramatic effect",
        "One more second... I'm almost a genius",
        "Running the scenarios where I definitely don't mess up"
    ],
    StatusType.SEARCHING_MEMORY.value: [
        "Flipping through your archives... it was here somewhere",
        "Searching your memory... hope it's clean in there",
        "Asking my inner librarian",
        "Diving into the ocean of your facts",
        "Pulling memories from the darkest corners",
        "Conducting inventory of your knowledge",
        "Looking for a needle in your memory haystack"
    ],
    StatusType.SEARCHING_WEB.value: [
        "Venturing into the wild internet... wish me luck",
        "Googling like my life depends on it",
        "Searching for answers in the world wide web",
        "Asking smart people on the net",
        "Scanning digital horizons",
        "Cutting through the jungle of information noise",
        "Hunting for fresh facts online"
    ],
    StatusType.PROCESSING_FILE.value: [
        "Analyzing your files",
        "Breaking down the document to atoms",
        "Studying your attachments",
    ],
    StatusType.ERROR.value: [
        "Oops! My neurons got tangled",
        "Something went wrong... probably Mercury retrograde",
        "An error occurred, but I'll get better (someday)",
        "My internal processor says 'ouch'",
        "Seems like I outsmarted myself",
        "System fell into existential crisis",
        "Error 404: My brain not found"
    ]
}


def get_message(status_type: StatusType, overrides: Optional[Dict[str, List[str]]] = None) -> List[str]:
    """
    Get English message for status type.
    
    Args:
        status_type: Type of status message
        overrides: Optional dict to override specific status types
        
    Returns:
        List of message variants
        
    Example:
        # Use default English
        messages = get_message(StatusType.THINKING)
        
        # Override specific type
        messages = get_message(
            StatusType.THINKING,
            overrides={StatusType.THINKING.value: ["Custom thinking..."]}
        )
    """
    if overrides and status_type.value in overrides:
        return overrides[status_type.value]
    
    return EN_MESSAGES.get(status_type.value, ["Processing..."])
# Fixed single-string UI messages (see domain.ui_messages.UIMessage)
UI_STRINGS: Dict[str, str] = {
    UIMessage.RESPONSE_READY.value: "✅ Response ready.",
    UIMessage.RESPONSE_TRUNCATED_SUFFIX.value: "\n\n... (response truncated)",
    UIMessage.EMPTY_MODEL_RESPONSE.value: "*(empty response from the model)*",
    UIMessage.UNKNOWN_COMMAND.value: "Unknown command: `{command}`\nAll commands: `$help`",
    UIMessage.COMMANDS_HELP.value: """# Commands
Send a command yourself, as its own message starting with `$`: it runs at once, without me thinking it over. I cannot run a command for you — I can only tell you which one to send.

## Memory
- `$memory save CODE` — saves the facts I proposed from a document, file, email or search result. The code comes with my list; nothing is saved until you send it.
- `$consolidate` — sends the oldest part of this chat's history to memory now instead of waiting, and tells you how it went (it can take a few minutes). Those messages then leave this chat's history. Memory fills in the background anyway; use this when you want what you told me to be known sooner in your other chats and in calls.

## Skills
- `$skill list` — your saved skills and the built-in ones.
- `$skill save CODE` — confirms a skill I drafted; the code comes with the draft.
- `$skill delete NAME` — removes one of your skills.

## Drive
- `$drive-notes erase-all` — erases everything you told me about your files, with its history, for good. I first reply with a confirming command; send it back to erase. To forget what you said about one file, just ask me: I send the confirming command for that file the same way. To confirm one file's erasure, send back `$drive-notes erase CODE`.

## Chats and notifications
- `$primary` — makes this chat the one where reminders, daily reviews and alerts arrive. Use it when they come to the wrong place. A chat bound to an agent or a project cannot be primary.
- `$agent list` — the agents a chat can be bound to.
- `$agent NAME` — binds this chat to one agent: every message goes straight to it instead of to me. Use it for a dedicated chat — a researcher, say. What you write in a bound chat does not go into your memory.
- `$agent` — shows whether this chat is bound; `$agent off` unbinds it.
- `$new` (or `$reset`) — in a Slack channel bound to an agent, starts a new topic: the agent no longer sees the messages above it. Where it changes nothing, I tell you so.

## Projects
- `$project NAME MODE` — turns this Slack channel into the workroom of one long piece of work. MODE names the project's type and how its work is run now. A `goal` is work toward a result that ends: `goal-dispatcher` when the result can be checked and the way to it is clear, `goal-engineer` when the result can be checked but the way is not clear, `goal-shaping` when the way is clear but the result still has to be shaped, `goal-mapping` when neither is clear yet. An `area` is something you keep up with no end: `area-standard` for a standard you keep with regular checks, `area-topic` for a topic you follow without one. Make a new private channel for it and invite me first (not a public or shared channel, not a group conversation). Nothing said there goes into your memory: it stays in the project, and I keep the project's files — where the work stands, its log and every earlier conversation — under `projects/NAME/` in your working files. NAME: lower-case Latin letters, digits and hyphens.
- Or just tell me: in a private channel made for the work, or in your main chat, describe what you want to do, and I'll propose the whole project (name, type and mode, modules, brief and model, with what the model costs) for you to create with one button. In a project's channel, tell me what to change: I propose adding or removing a module, another model (with what it costs next to your usual one, and what the first message on it costs), another mode, or making this channel an ordinary chat again; nothing changes until you press the proposal's button.
- `$project mode MODE` — in a project's channel: its work runs in another of its type's modes from now on. I also propose a change of mode myself when the work outgrows the mode in force; nothing changes until you press the proposal's button or send this command.
- `$project subprojects` — in a project's channel: the project's parts (subprojects), the open ones first, then the closed ones with what was done and how each ended, and what waits for the next fold. `$project mode S1 MODE` runs part S1 in another of its type's modes.
- Modules, at creation (`$project NAME MODE MODULE ...`) or later (`$project add MODULE`): `catalogue:kind=people,fields=role,contact` keeps one record per named thing of one kind (people, sources, terms) with the fields you choose; `learning` keeps material to review and mistakes to stop making.
- `$project` — which project this channel holds; `$project list` (in your main chat) — your projects, the types and the modules.
- `$project help` — in any chat, Telegram included: the short list of the `$project` commands and a link to the projects section of the guide, which explains projects step by step.
- `$project save CODE` — saves a project change I proposed (a new text of the project's brief or rules, say); the code comes with my proposal, and nothing changes until you send it.
- `$project NAME` in another channel — moves a project there; the conversation continues.
- `$project off` — the channel becomes an ordinary chat again; the project and its files stay. In a project channel, `$new` puts the conversation so far into the project's files and starts a fresh stretch.
- A project needs your main chat first: send `$primary` there (your direct messages with me, for example). Reminders, daily reviews and alerts go to it, never to a project channel, where the people you invite read.
- Other people: everyone in the channel reads what I write there. Whoever you invite and who may use me can write there too: I keep their messages as context and answer only you. To stop someone, remove them from the channel.

## Inbox
- `$inbox` — goes through now, instead of at its scheduled time, what arrived outside our chat and waits for your decision: voice notes you recorded in the iPhone app (not your email, and not voice messages you send me in chat). I answer with the kinds that have something waiting, you pick them on that message (tick them in Slack, or reply to it with their numbers in Telegram), and I post one digest where you decide each item. What your assistants send to my memory inbox is still confirmed in the Cabinet.
- `$inbox status` — how many items of each kind wait, and when the inbox next runs on its own.

## Location
- `$geo` — in Slack, in your direct messages with me: a one-time link (valid 10 minutes) that shares where you are. `$geo QUESTION` asks the question together with the place. In Telegram, send your location with the attachment button instead.

## Security
- `$devices` — the devices signed in to your Cabinet. `$devices off` signs all of them out at once: use it when a phone or laptop is lost or stolen.
- `$` followed by your duress code — locks your account at once, if someone forces you to open your memory. Any other digits count as a wrong PIN attempt, and five in a row lock the account. Your real facts PIN does nothing here and stays in the chat history, so never send it.
- `$pin cancel` — stops a facts PIN reset you did not start (the "Not you?" in the reset notice).

## Tasks
- `$task send CODE` — sends a task that waits for your confirmation to the outside worker. The code comes with the task; nothing leaves until you send it.

## Service
- `$admin_cache_reset` — makes me re-read your settings and rebuild my instructions. Use it when a settings change has not taken effect.
- `$guide` — how to work with me: memory, chats as projects, skills, working files, cases, outside workers and search, with phrases you can send me; it comes as a file with a link to its page.
- `$help` — this list.""",
    UIMessage.COMMANDS_HELP_TITLE.value: "Commands",
    UIMessage.NEW_TOPIC_ACK.value: "New topic. History cleared.",
    UIMessage.NEW_TOPIC_NO_EFFECT.value: "Nothing changes in this chat: `$new` starts a new topic only in a Slack channel bound to an agent.",
    UIMessage.SOURCES_HEADING.value: "Sources:",
    UIMessage.CONSOLIDATION_STARTED.value: "🧠 Memory consolidation started…",
    UIMessage.VOICE_REQUEST_FAILED.value: "The request did not go through.",
    UIMessage.SKILL_USAGE.value: (
        "Skills: `$skill list` — your skills · `$skill save CODE` — save a draft · "
        "`$skill delete NAME` — delete one of your skills"
    ),
    UIMessage.SKILL_SAVED.value: "✅ Skill `{name}` saved (v{version}). It is available from your next message.",
    UIMessage.SKILL_DRAFT_NOT_FOUND.value: "❌ No draft with code `{code}`. Ask me to draft the skill again.",
    UIMessage.SKILL_NOT_SAVED.value: "❌ Not saved: {reason}",
    UIMessage.SKILL_LIST_HEADER.value: "Your skills:",
    UIMessage.SKILL_LIST_EMPTY.value: "You have no skills of your own yet.",
    UIMessage.SKILL_SYSTEM_HEADER.value: "Built-in:",
    UIMessage.SKILL_DELETED.value: "🗑️ Skill `{name}` deleted.",
    UIMessage.SKILL_NOT_FOUND.value: "❌ No skill named `{name}`.",
    UIMessage.SKILL_BUILT_IN.value: "`{name}` is built in and cannot be deleted.",
    UIMessage.SKILL_UNAVAILABLE.value: "Skills are not available right now.",
    UIMessage.SKILL_PREVIEW_FILE_TITLE.value: "Skill draft: {name}",
    UIMessage.SKILL_PREVIEW_DELIVERY_FAILED.value: "⚠️ The skill draft could not be delivered. Ask me to draft it again.",
    UIMessage.SKILL_PREVIEW_REF_FILE_TITLE.value: "Skill draft: {name} — {path}",
    UIMessage.SKILL_LIST_FILES.value: "files: {count}",
    UIMessage.SKILL_CHANGE_NEW.value: "+ {path} (new, {size})",
    UIMessage.SKILL_CHANGE_NEW_UPLOAD.value: '+ {path} ← "{source}" (your upload, {size})',
    UIMessage.SKILL_CHANGE_CHANGED.value: "~ {path} (changed)",
    UIMessage.SKILL_CHANGE_CHANGED_UPLOAD.value: '~ {path} ← "{source}" (changed)',
    UIMessage.SKILL_CHANGE_REMOVED.value: "− {path} (removed)",
    UIMessage.SKILL_CHANGE_UNCHANGED.value: "= unchanged files: {count}",
    UIMessage.MEMORY_PREVIEW_FILE_TITLE.value: "Facts for memory: {count}",
    UIMessage.MEMORY_PREVIEW_HEADER.value: "🧠 Facts for long-term memory ({count}) are in the file above — nothing is saved until you paste the command below.",
    UIMessage.MEMORY_PREVIEW_DELIVERY_FAILED.value: "⚠️ The list of facts could not be delivered. Ask me to propose them again.",
    UIMessage.MEMORY_USAGE.value: "Memory: `$memory save CODE` — save the facts I proposed",
    UIMessage.MEMORY_SAVED.value: "✅ Sent to memory: {count}. They become searchable after background consolidation, usually within hours.",
    UIMessage.MEMORY_DRAFT_NOT_FOUND.value: "❌ No proposal with code `{code}`. Ask me to propose the facts again.",
    UIMessage.MEMORY_UNAVAILABLE.value: "Saving facts is not available right now.",
    UIMessage.EXTERNAL_TASK_HELD.value: 'Waiting for your confirmation: a task for *{worker}*: *{title}*. Its full text is in the file above. It is sent only if you paste the command that follows within {hours} hours.',
    UIMessage.EXTERNAL_TASK_QUEUED_FROM_REMINDER.value: 'Handed to *{worker}* from a reminder: *{title}*. Its full text and the note for its result are in the file above. No confirmation is needed: it is already in the queue.',
    UIMessage.EXTERNAL_TASK_ID_LINE.value: 'Task id: `{task_id}`',
    UIMessage.EXTERNAL_TASK_USAGE.value: '`$task send CODE` — send a task that waits for your confirmation.',
    UIMessage.EXTERNAL_TASK_SENT.value: '✅ Sent: *{title}* for *{worker}*.',
    UIMessage.EXTERNAL_TASK_NOT_FOUND.value: '❌ No task waits for that code: it is wrong, expired or already used. Nothing was sent.',
    UIMessage.EXTERNAL_TASK_UNAVAILABLE.value: 'External tasks are not available right now.',
    UIMessage.EXTERNAL_TASK_SEND_BUTTON.value: 'Send',
    UIMessage.DRIVE_NOTES_USAGE.value: 'Drive notes: `$drive-notes erase-all` — erase all your drive notes and their history for good (I send a code to confirm); paste `$drive-notes erase CODE` or `$drive-notes erase-all CODE` to confirm',
    UIMessage.DRIVE_NOTES_UNAVAILABLE.value: 'Drive notes are not available right now.',
    UIMessage.DRIVE_NOTES_NONE.value: 'You have no drive notes.',
    UIMessage.DRIVE_NOTES_NO_SUCH_REQUEST.value: '❌ No such erase request: the code is wrong, expired or already used. Nothing was erased.',
    UIMessage.CONFIRM_SAVE_FACTS_BUTTON.value: 'Save facts',
    UIMessage.CONFIRM_SAVE_SKILL_BUTTON.value: 'Save skill',
    UIMessage.CONFIRM_ERASE_NOTES_BUTTON.value: 'Erase',
    UIMessage.LONG_TURN_NOTICE.value: "⏳ Working on it — this one takes longer. I'll answer when done; you can keep writing.",
    UIMessage.LATE_ANSWER_PREFIX.value: "[late answer]",
    UIMessage.LONG_TURN_FAILED.value: "I couldn't finish this one — something broke along the way.",
    UIMessage.LONG_TURN_CANCELLED.value: "Stopped, as you asked.",
    UIMessage.LONG_TURN_LOST.value: "I lost this one mid-way (the service restarted). Please ask again.",
    UIMessage.DRIVE_DELETED_FILE.value: "🗑️ Deleted from the drive: {path}",
    UIMessage.DRIVE_DELETED_FOLDER.value: "🗑️ Deleted folder: {path} (files: {count})",
    UIMessage.DRIVE_REPLACED.value: "✏️ Replaced: {path} ({before} → {after}; the previous version is in its version history)",
    UIMessage.DRIVE_DELETE_FAILED.value: "⚠️ Deleting {path} did not complete.",
    UIMessage.DRIVE_REPLACE_FAILED.value: "⚠️ Replacing {path} did not complete.",
    UIMessage.DRIVE_MIRROR_WRITE_REFUSED.value: "This folder is managed by the bot and its files are overwritten; to keep your own version, copy the file to another folder.",
    UIMessage.DRIVE_TRANSCRIPTS_README.value: (
        "# Transcripts\n\n"
        "Managed by the bot: files here may be rewritten; do not edit them. "
        "The bot overwrites every file here, in Archive/ too, so a change you make does not last. "
        "To keep your own version, copy the file to another folder. "
        "Transcripts of deleted recordings are in Archive/; deleting a file there makes the bot forget it."
    ),
    UIMessage.DRIVE_TRANSCRIPT_OPEN_RECORDING.value: "open the recording",
    UIMessage.DRIVE_TRANSCRIPT_MANAGED_LINE.value: (
        "Managed by the bot: this file may be rewritten. Automatic transcript, may contain errors."
    ),
    UIMessage.DRIVE_TRANSCRIPT_DURATION_MINUTES.value: "{n} min",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_ONE.value: "{n} speaker",
    UIMessage.DRIVE_TRANSCRIPT_SPEAKERS_MANY.value: "{n} speakers",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_SPEECH.value: "No speech was detected in this recording ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LONG.value: "This recording is too long to transcribe ({duration}).",
    UIMessage.DRIVE_TRANSCRIPT_STUB_TOO_LARGE.value: "This recording is too large to transcribe.",
    UIMessage.DRIVE_TRANSCRIPT_STUB_NO_AUDIO.value: "This recording has no audio track.",
    UIMessage.DEEP_RESEARCH_DRIVE_FOLDER.value: "Deep research",
    UIMessage.DEEP_RESEARCH_DRIVE_COPIED.value: "📁 Copied to your drive: {path}",
    UIMessage.DEEP_RESEARCH_DRIVE_NOT_CONNECTED.value: "Not copied to your drive: the drive is not connected.",
    UIMessage.DEEP_RESEARCH_DRIVE_COPY_FAILED.value: "Not copied to your drive: saving failed.",
    UIMessage.DRIVE_INACCESSIBLE_NOTICE.value: (
        "⚠️ Files in your drive folder that the bot cannot open because of their sharing settings: {count}. "
        "To fix it, copy each file into a new folder you create inside the bot's folder; the copies can be read. "
        "The list is attached."
    ),
    UIMessage.DRIVE_INACCESSIBLE_LIST_TITLE.value: "Files the bot cannot open",
    UIMessage.DATA_DELETION_NOTICE.value: (
        "🗑 {what} will be deleted in {hours} h, because it was disconnected in the Cabinet. To keep it, reconnect the "
        "same account before then. To keep a copy, download your data first: Cabinet → Settings → Data & privacy."
    ),
    UIMessage.DATA_DELETION_GMAIL.value: "The email index built from your Gmail",
    UIMessage.DATA_DELETION_DRIVE.value: "Everything built from your drive \"{name}\" (its index and recording transcripts)",
    UIMessage.REMINDER_NOT_RUN.value: "⚠️ Reminder \"{name}\" did not run and will not be retried.",
    UIMessage.EXTERNAL_TASK_WAKE_REFUSED.value: "The wake-up call to *{label}* was refused (`{code}`). Its tasks stay queued until it checks for work; you can fix or clear the wake-up URL in the Cabinet.",
    UIMessage.MESSAGE_NOT_PROCESSED_BUSY.value: "⚠️ I could not process your last message because I was busy for too long. Please send it again.",
    UIMessage.MEMORY_REVIEW_QUESTION.value: "Is this still true?",
    UIMessage.MEMORY_OPTION_STILL_TRUE.value: "Yes",
    UIMessage.MEMORY_OPTION_ENDED.value: "No longer",
    UIMessage.MEMORY_OPTION_NEVER.value: "Never",
    UIMessage.MEMORY_OPTION_DONT_KNOW.value: "Don't remember",
    UIMessage.MEMORY_REPLY_HINT.value: "Reply to this message with a digit, or in your own words.",
    UIMessage.MEMORY_ANSWER_NOTED.value: "Thank you, recorded.",
    UIMessage.MEMORY_REPLY_NOTED.value: "Noted — I'll take it into account.",
    UIMessage.MEMORY_ALREADY_ANSWERED.value: "Already answered, thank you.",
    UIMessage.MEMORY_FACT_CHANGED.value: "That fact has changed in the meantime, so I didn't apply your answer; I'll come back to it.",
    UIMessage.MEMORY_QUESTION_CLOSED.value: "This question is closed.",
    UIMessage.MEMORY_DIGEST_HEADER.value: "Facts I put aside this week:",
    UIMessage.MEMORY_DIGEST_FOOTER.value: "To bring one back, tell me in chat that it is still true.",
    UIMessage.MEMORY_DIGEST_ARCHIVED.value: "no longer true",
    UIMessage.MEMORY_DIGEST_INVALIDATED.value: "never was true",
    UIMessage.MEMORY_REVIEW_QUESTION_HAPPENED.value: "Did this happen?",
    UIMessage.MEMORY_REVIEW_QUESTION_RENEWED.value: "Was this renewed?",
    UIMessage.MEMORY_REVIEW_QUESTION_PAID.value: "Was this paid?",
    UIMessage.MEMORY_OPTION_HAPPENED.value: "It happened",
    UIMessage.MEMORY_OPTION_NOT_HAPPENED.value: "It did not",
    UIMessage.MEMORY_OPTION_RENEWED.value: "Renewed",
    UIMessage.MEMORY_OPTION_NOT_RENEWED.value: "Not renewed",
    UIMessage.MEMORY_OPTION_NOT_NEEDED.value: "No longer needed",
    UIMessage.MEMORY_OPTION_PAID.value: "Paid",
    UIMessage.MEMORY_OPTION_NOT_PAID.value: "Not paid",
    UIMessage.MEMORY_DIGEST_HISTORY_HEADER.value: "Recorded as history without your answer:",
    UIMessage.MEMORY_DIGEST_INVOICES_HEADER.value: "Invoices with no payment confirmation:",
    UIMessage.MEMORY_DIGEST_INVOICES_CABINET.value: "Mark the paid ones in the Cabinet:",
    UIMessage.MEMORY_PROFILE_PLACE_QUESTION.value: "Place to confirm",
    UIMessage.MEMORY_PROFILE_PERSON_QUESTION.value: "Person to confirm",
    UIMessage.MEMORY_PROFILE_DATE_QUESTION.value: "Date to confirm",
    UIMessage.MEMORY_OPTION_KEEP_AS_WRITTEN.value: "Keep as written",
    UIMessage.MEMORY_OPTION_NOT_LISTED.value: "Not on my list",
    UIMessage.MEMORY_PROFILE_NOT_READ.value: "Not understood. Reply with a digit, or write city, country or a name.",
    UIMessage.MEMORY_PROFILE_DATE_NOT_READ.value: "Not understood. Reply with a digit, or write YYYY-MM-DD (or YYYY-MM, YYYY); a period is two dates with a dash.",
    UIMessage.MEMORY_PROFILE_DATE_REPLY_HINT.value: "Reply with a digit, or write the date as YYYY-MM-DD (or YYYY-MM, YYYY); a period is two dates with a dash.",
    UIMessage.DRIVE_NOTE_SAVED.value: "📝 Note saved on {path} (version {version}):",
    UIMessage.DRIVE_NOTE_UNCHANGED.value: "📝 The note on {path} already says exactly this (version {version}); nothing changed:",
    UIMessage.DRIVE_NOTE_CLEARED.value: "🗑️ Note removed from {path}. Its history is kept, so undo is possible; say \"erase the history\" to remove it for good.",
    UIMessage.DRIVE_NOTE_NOTHING_TO_CLEAR.value: "There was no note on {path}; nothing changed.",
    UIMessage.DRIVE_NOTE_RESTORED.value: "↩️ Previous note put back on {path} (version {version}):",
    UIMessage.DRIVE_NOTE_REDONE.value: "↪️ The undone change is back on {path} (version {version}):",
    UIMessage.DRIVE_NOTE_RESTORED_EMPTY.value: "↩️ Undone on {path}: there was no note before, so it is removed (version {version}).",
    UIMessage.DRIVE_NOTE_UNDO_REPEATED.value: "↩️ Already undone on {path} (version {version}); nothing changed:",
    UIMessage.DRIVE_NOTE_TYPE.value: "type: {doc_type}",
    UIMessage.DRIVE_NOTE_AREAS.value: "life areas: {areas}",
    UIMessage.DRIVE_NOTE_UNDO_HINT.value: "To undo, just say so.",
    UIMessage.DRIVE_NOTE_STATUS_SOON.value: "🔎 Search shows it within a few minutes.",
    UIMessage.DRIVE_NOTE_STATUS_INDEXING_OFF.value: "🔎 Drive search is off, so search shows it only once you turn \"Search my drive\" on in the Cabinet.",
    UIMessage.DRIVE_NOTE_STATUS_NOT_INDEXED.value: "🔎 This file is not in the search index (it sits inside a folder the index keeps as one card, or was not seen yet), so search does not show the note.",
    UIMessage.DRIVE_NOTE_STATUS_NO_CARD.value: "🔎 This file has no search card right now, so search does not show the note yet.",
    UIMessage.DRIVE_NOTE_STATUS_ARCHIVED.value: "🔎 The file is gone from the drive: only a search of deleted files finds this note.",
    UIMessage.DRIVE_NOTE_STATUS_OTHER_DRIVE.value: "🔎 Its drive isn't connected, so search does not show this note until that drive is connected again.",
    UIMessage.DRIVE_NOTE_ON_DRIVE.value: "drive {name}",
    UIMessage.DRIVE_NOTE_ERASE_REQUEST.value: "🗑️ To erase the note on {path} and its whole history (versions: {versions}) for good, paste the command below within {minutes} minutes. Nothing is erased until you do.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_REQUEST.value: "🗑️ To erase all your drive notes (notes: {count}) and their history for good, paste the command below within {minutes} minutes. Nothing is erased until you do.",
    UIMessage.DRIVE_NOTE_ERASED.value: "🗑️ Notes erased for good, with their history: {count}.",
    UIMessage.DRIVE_NOTE_ERASE_PARTIAL.value: "🗑️ Notes erased for good: {erased}. Not erased right now: {left}; ask me to erase it again.",
    UIMessage.DRIVE_NOTE_ERASE_ALL_PARTIAL.value: "🗑️ Notes erased for good: {erased}. Not erased right now: {left}; send `$drive-notes erase-all` again to erase them.",
    UIMessage.CALL_FILES_DRIVE_FOLDER.value: "Voice calls",
    UIMessage.TUTOR_CALL_FILE_TITLE.value: "Lesson call with Lelik",
    UIMessage.GEO_LINK_LINE.value: "📍 Open the link below on the device you are with to share where you are. It works once, for {minutes} minutes.",
    UIMessage.GEO_LINK_LABEL.value: "Share my location",
    UIMessage.GEO_SAVED.value: "📍 Location saved: {address} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_WITH_LANDMARKS.value: "📍 Location saved: {address}; nearby: {landmarks} ({accuracy}, {time})",
    UIMessage.GEO_SAVED_NO_ADDRESS.value: "📍 Location saved, no street address found ({accuracy}, {time})",
    UIMessage.GEO_NOT_SAVED.value: "⚠️ The location was not saved. Please share it again.",
    UIMessage.GEO_UNAVAILABLE.value: "Location sharing is not available right now.",
    UIMessage.GEO_BOUND_CHANNEL.value: "Locations are saved only in a regular channel; this one is bound to an agent.",
    UIMessage.AGENT_BIND_REFUSED.value: "This agent is not available on your profile. The channel stays as it was.",
    UIMessage.PROJECT_CHANNEL_BINDING_LOCKED.value: "This channel is a project's workroom; its binding changes only with `$project` (`$project off` makes it an ordinary chat again).",
    UIMessage.AGENT_BINDING_BINDER_ONLY.value: "Only {name} can unbind or change this channel's agent: {name} bound it.",
    UIMessage.AGENT_BINDING_BINDER_ONLY_UNNAMED.value: "Only the person who bound this channel's agent can unbind or change it.",
    UIMessage.AGENT_BINDING_OWNER_ONLY.value: "Only the account owner can unbind or change this channel's agent.",
    UIMessage.PROJECT_FOLD_REQUESTED.value: "The session of project {slug} is being folded: its state and log are updated and the conversation so far goes to the project's archive. This channel goes on as usual meanwhile.",
    UIMessage.PROJECT_FOLD_WARNINGS.value: 'Project {slug} was folded with {count} remarks (defects repaired, or edits made elsewhere that were kept):\n{lines}',
    UIMessage.PROJECT_FOLD_WARN_ITEM_FIELDS.value: 'Item {item} does not parse as {shape}; code views skip it until it is updated.',
    UIMessage.PROJECT_FOLD_WARN_HEADING_REWRITTEN.value: "Line {line} of the old state was read as the heading '## {heading}' and rewritten.",
    UIMessage.PROJECT_FOLD_WARN_HEADING_REPEATED.value: "The heading '## {heading}' was repeated in the old state; the repeat was joined to the first one.",
    UIMessage.PROJECT_FOLD_WARN_ID_DROPPED.value: '{item} led a line of a regenerated section of the old state and is not an item of the new one.',
    UIMessage.PROJECT_FOLD_WARN_SECTION_SHRANK.value: "'{heading}' went from {old} to {new} characters after a {turns}-turn session; durable knowledge belongs in items or registries.",
    UIMessage.PROJECT_FOLD_WARN_ITEM_MOVED.value: "Line {line} of the old state stood under '{heading}'; moved to '{home}'.",
    UIMessage.PROJECT_FOLD_WARN_ID_CANONICALISED.value: '{path}: {old} was written with a leading zero; renamed {new}.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_NO_ID.value: '{path}: line {line} is led by no {prefix} id; moved to the log as [{tag}], text kept.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_ID_TAKEN.value: '{path}: line {line} is led by {id}, whose canonical id is taken or impossible; moved to the log as [{tag}], text kept.',
    UIMessage.PROJECT_FOLD_WARN_QUARANTINED_UNPARSED.value: '{path}: line {line} does not parse as {shape}, and an append-only row is never rewritten; moved to the log as [{tag}], text kept.',
    UIMessage.PROJECT_FOLD_WARN_LINE_UNPARSED_KEPT.value: '{path}: line {line} does not parse as {shape}; left as written and not shown in the project views until it is rewritten.',
    UIMessage.PROJECT_FOLD_WARN_RECORD_RESTORED.value: '{path}: {id} had been removed since the previous fold; restored as it was.',
    UIMessage.PROJECT_FOLD_WARN_ROW_RESTORED.value: '{path}: row {id} had been edited; restored, and a new row corrects it.',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_INVALID.value: '{path}: {id} had an invalid {fields}; reset to what code last wrote (code owns these fields).',
    UIMessage.PROJECT_FOLD_WARN_CODE_FIELD_CHANGED.value: '{path}: {id} had {fields} changed; reset to what code last wrote (code owns these fields).',
    UIMessage.PROJECT_FOLD_WARN_CONTRADICTION.value: 'Flagged by the fold: {text}',
    UIMessage.PROJECT_FOLD_WARN_SKIP_INPUT_GONE.value: "{file}: the version the fold read is gone and the fold's changes no longer apply to it; they were not written.",
    UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED.value: '{file} was deleted during the fold; not recreated.',
    UIMessage.PROJECT_FOLD_WARN_SKIP_GONE_CHANGED.value: "{file}: the version the fold read is gone and the file changed since; the fold's changes to it were not written.",
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_CHECKS.value: "{file}: the outside edit was kept; the fold's changes to it were not written (failed checks: {checks}).",
    UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_LOGS.value: "{file}: the outside edit was kept; the fold's changes to it were not written (its log lines are too long).",
    UIMessage.PROJECT_FOLD_BLOCKED_BASELINE.value: 'Project {slug} cannot be folded: the record of its registries from the last fold is missing, so the fold could not tell what changed since. The session keeps working and nothing is lost; the fold stays off until this is repaired.',
    UIMessage.PROJECT_FOLD_BLOCKED_SIZE.value: 'Project {slug} cannot be folded: its state file and registries together are larger than one fold can store. The session keeps working and nothing is lost; shorten the largest registries and the fold runs again.',
    UIMessage.PROJECT_FOLD_BLOCKED_WORKSPACE.value: "Project {slug} could not be folded: the workspace is full, or one of the project's files would grow past its size limit. Nothing is lost; the fold tries again at the next pause.",
    UIMessage.PROJECT_FOLD_STUCK.value: "Project {slug}: the last fold cannot finish, and retrying will not help. The session keeps working and nothing in it is lost; until the fold finishes, the project's files may be only partly updated.",
    UIMessage.PROJECT_SLACK_ONLY.value: 'Projects live in Slack channels. Create a channel for the project in Slack, invite me, and send the command there.',
    UIMessage.PROJECT_UNAVAILABLE.value: 'Projects are not available here right now: working files are not set up.',
    UIMessage.PROJECT_CHECK_FAILED.value: 'I could not check this channel just now. Send the command again in a minute.',
    UIMessage.PROJECT_FAILED.value: 'Something went wrong and the command may be half done. Send the same command again: it completes what is missing.',
    UIMessage.PROJECT_USAGE.value: "How to use `$project`:\n- `$project NAME MODE [MODULE ...]` — create a project and make this channel its workroom; MODE names the project's type and how its work is run now, one of the modes listed after each type: {types}\n- `$project NAME` — make this channel the workroom of a project you already have\n- `$project mode MODE` — in a project's channel, set how its work is run from now on; MODE is one of its type's modes\n- `$project mode S1 MODE` — set a subproject's mode (S1 as `$project` shows it)\n- `$project subprojects` — every subproject of this project, closed ones included\n- `$project add MODULE` — attach a module; MODULE is one of {modules}\n- `$project` — this channel's project; `$project list` — all your projects\n- `$project off` — make this channel an ordinary chat again\n- `$project save CODE` — save a draft I sent you when its button cannot be pressed\n- Any other change — another module, model or mode, closing the project — ask me for it in words in the project's channel",
    UIMessage.PROJECT_HELP_GUIDE.value: "Everything about projects, step by step and with examples, is in the guide's projects section: {url}",
    UIMessage.PROJECT_HELP_GUIDE_FILE.value: "Everything about projects, step by step and with examples, is in the guide's projects section: send `$guide` to get the guide as a file.",
    UIMessage.PROJECT_SLUG_INVALID.value: '`{slug}` cannot name a project. A name is lower-case Latin letters, digits and hyphens, starts with a letter or a digit and is at most 64 characters long, for example `garden-plan`.',
    UIMessage.PROJECT_DM_REFUSED.value: 'A project needs a channel of its own, not a direct message. Create a Slack channel for it, invite me, and send the command there.',
    UIMessage.PROJECT_GROUP_DM_REFUSED.value: 'A project needs a channel of its own, not a group conversation. Create a private Slack channel for it, invite me and the people you want, and send the command there.',
    UIMessage.PROJECT_PUBLIC_REFUSED.value: "This channel is public: anyone in the workspace can find it and read it, and a project's workroom holds your project's files and conversation. Make a private channel for the project, invite me, and send the command there.",
    UIMessage.PROJECT_SHARED_REFUSED.value: "This channel is shared with another organisation, so people outside your workspace read it. A project's workroom must stay inside your workspace: make a private channel that is not shared, invite me, and send the command there.",
    UIMessage.PROJECT_PRIMARY_REFUSED.value: "This is your primary chat: your reminders, daily reviews and alerts arrive here, so it cannot become a project's workroom. Create a channel for the project, or first send `$primary` in the chat where they should arrive instead.",
    UIMessage.PROJECT_NO_PRIMARY_REFUSED.value: 'First choose your main chat. Reminders, daily reviews and alerts need a chat outside the project channel: other people you invite read the project channel, and without a main chat they would land there. Send `$primary` in your main chat (your direct messages with me, for example), then send this command here again.',
    UIMessage.PROJECT_OTHERS_PRIMARY_REFUSED.value: "Someone in this channel has chosen it as their main chat: their reminders and alerts arrive here. It cannot become a project's workroom. Make a new private channel for the project, invite me, and send the command there.",
    UIMessage.PROJECT_STILL_BOUND.value: 'This channel is still the workroom of project `{slug}`: nothing was changed. Send `$project off` here to make it an ordinary chat again.',
    UIMessage.PROJECT_LEFT_UNBOUND.value: 'Project `{slug}` is kept, but no channel is its workroom now. Send `$project {slug}` in a private channel made for it.',
    UIMessage.PROJECT_AGENT_CHANNEL_REFUSED.value: 'This channel is bound to an agent. Send `$agent off` first, then the `$project` command again.',
    UIMessage.PROJECT_NOT_OWNER.value: "This channel is the workroom of someone else's project: only its owner can change it.",
    UIMessage.PROJECT_CHANNEL_TAKEN.value: 'This channel is already the workroom of project `{slug}`, and a channel keeps its one project. Create another channel for `{other}`.',
    UIMessage.PROJECT_TYPE_REQUIRED.value: 'There is no project `{slug}` yet. To create it, add its mode, which also names its type: `$project {slug} MODE`, where MODE is one of the modes listed after each type: {types}. `$help` explains them.',
    UIMessage.PROJECT_TYPE_UNKNOWN.value: '`{type}` is not a project type. Use one of {types}.',
    UIMessage.PROJECT_CREATE_REFUSED.value: 'The project was not created: {reason}',
    UIMessage.PROJECT_FOLDER_TAKEN.value: 'The project was not created: your working files already have a folder `projects/{slug}/` that does not belong to a project. Choose another name, or ask me to move those files first.',
    UIMessage.PROJECT_CREATED.value: "Project {project} (`{template}`) is created, and this channel is its workroom from now on. What is said here stays in the project and does not go into your memory; I keep the project's files under `projects/{slug}/` in your working files.",
    UIMessage.PROJECT_BOUND.value: 'This channel is now the workroom of project {project} (`{template}`). The conversation continues where it stopped.',
    UIMessage.PROJECT_MOVED.value: 'Project {project} (`{template}`) moved here from <#{old_channel}>, which is an ordinary chat again. The conversation continues where it stopped.',
    UIMessage.PROJECT_ALREADY_BOUND.value: 'This channel is already the workroom of project `{slug}`.',
    UIMessage.PROJECT_MEMBERS.value: "Besides you and me, {count} members are in this channel (people and apps), and every one of them reads what I write here. Messages from those who may use me are kept as the project's context; I answer only you.",
    UIMessage.PROJECT_MEMBERS_NONE.value: "Only you and I are in this channel now. Whoever you invite later reads what I write here; messages from those who may use me are kept as the project's context, and I answer only you.",
    UIMessage.PROJECT_ARGS_IGNORED.value: 'Project `{slug}` already exists as `{template}`, so the type and modules you gave were not applied. Attach a module with `$project add MODULE`.',
    UIMessage.PROJECT_HISTORY_HANDED_OFF.value: 'The {count} earlier messages of this channel went to your memory, as from any chat.',
    UIMessage.PROJECT_HISTORY_HANDOFF_FAILED.value: 'The earlier messages of this channel could not be passed to your memory just now; they are kept. Send the same `$project` command here again to retry.',
    UIMessage.PROJECT_NOT_BOUND.value: "This channel is not a project's workroom. `$project list` shows your projects; `$project NAME` makes this channel the workroom of one. `$project help` explains how projects work.",
    UIMessage.PROJECT_STATUS.value: 'This channel is the workroom of project {project} (`{template}`). Its files are under `projects/{slug}/` in your working files. It runs on `{model}`. {mode}',
    UIMessage.PROJECT_SPEND.value: 'Spent: {week} in the last 7 days, {total} since {since} (turns {turns}, cache pings {keepalive}, folds {folds}).',
    UIMessage.PROJECT_SPEND_NONE.value: 'Spent: nothing counted for this project yet.',
    UIMessage.PROJECT_INBOX_WAITING.value: 'New items wait in the inbox: {count}. They come up with your next message here.',
    UIMessage.PROJECT_LIST.value: 'Your projects:\n{projects}\n\nTypes for a new project: {types}. Modules: {modules}. Create one in a channel made for it: `$project NAME MODE [MODULE ...]`.',
    UIMessage.PROJECT_LIST_ITEM.value: '- {project} (`{template}`) — {channel}',
    UIMessage.PROJECT_LIST_NO_CHANNEL.value: 'no channel',
    UIMessage.PROJECT_LIST_EMPTY.value: 'none yet',
    UIMessage.PROJECT_LIST_PRIMARY_ONLY.value: '`$project list` names all your projects and their channels, so it answers only in your main chat. Send it there.',
    UIMessage.PROJECT_LIST_NO_PRIMARY.value: '`$project list` answers only in your main chat, and you have not chosen one yet. Send `$primary` in your main chat (your direct messages with me, for example), then `$project list` there.',
    UIMessage.PROJECT_ADD_FOLD_PENDING.value: 'Project `{slug}` is being folded right now. Send the same command again in a few minutes, once that is done.',
    UIMessage.PROJECT_ADD_REFUSED.value: 'The module was not attached: {reason}',
    UIMessage.PROJECT_ADD_FILE_EXISTS.value: "The module was not attached: the project already has a file `{path}`. Rename or remove that file first (you can ask me), then paste the proposal's command again (or send `$project add` again).",
    UIMessage.PROJECT_ADD_CHANGED.value: 'The project changed while the module was being attached. Send the same command again.',
    UIMessage.PROJECT_MODULE_ADDED.value: "Module `{module}` is attached to project `{slug}`; its files: {files}. I follow its rules from your next message, and the project's next fold reads them.",
    UIMessage.PROJECT_UNBOUND.value: 'This channel is an ordinary chat again. Project `{slug}` and its files stay; the conversation held here is being folded into them now. `$project {slug}` in any channel opens it again.',
    UIMessage.PROJECT_UNBOUND_FOLD_NOT_QUEUED.value: "This channel is an ordinary chat again. Project `{slug}` and its files stay, and so does the conversation held here: it could not be folded into the files just now, nothing is lost, and the project's next fold takes it. `$project {slug}` in any channel opens it again.",
    UIMessage.PROJECT_TALK_INSTEAD.value: "`$project {word}` is not a command: tell me in the project's channel what you want changed, and I'll propose it for you to confirm with one click.",
    UIMessage.PROJECT_NEW_DRAFT_HERE.value: "Proposal: a new project {project}, with this channel as its workroom. The file above is its {heading} as I would write it. Nothing is created until you press «Create project here» or paste the command that follows.",
    UIMessage.PROJECT_NEW_DRAFT_NO_CHANNEL.value: "Proposal: a new project {project}, without a channel for now. The file above is its {heading} as I would write it. Nothing is created until you press «Create without a channel» or paste the command that follows. Later, in a new private channel made for it, tell me the channel is for this project.",
    UIMessage.PROJECT_NEW_TYPE_LINE.value: "Type: {type}. Why: {reason}",
    UIMessage.PROJECT_NEW_MODULES_LINE.value: "Modules: {modules}. Why: {reason}",
    UIMessage.PROJECT_NEW_MODULES_NONE.value: "none",
    UIMessage.PROJECT_NEW_MODEL_LINE.value: "Model: {model}; cost {cost}{ratio}. Why: {reason}",
    UIMessage.PROJECT_COST_LOW.value: "low",
    UIMessage.PROJECT_COST_MEDIUM.value: "medium",
    UIMessage.PROJECT_COST_HIGH.value: "high",
    UIMessage.PROJECT_COST_VERY_HIGH.value: "very high",
    UIMessage.PROJECT_COST_UNKNOWN.value: "unknown",
    UIMessage.PROJECT_BIND_DRAFT.value: "Proposal: make this channel the workroom of your project {project}. Why: {reason} Nothing changes until you press «Bind here» or paste the command that follows.",
    UIMessage.PROJECT_CREATE_HERE_BUTTON.value: "Create project here",
    UIMessage.PROJECT_CREATE_NO_CHANNEL_BUTTON.value: "Create without a channel",
    UIMessage.PROJECT_BIND_HERE_BUTTON.value: "Bind here",
    UIMessage.PROJECT_CREATED_NO_CHANNEL.value: "Project {project} (`{template}`) is created, without a channel; its files are under `projects/{slug}/` in your working files. To work on it, make a private channel, invite me and tell me the channel is for this project.",
    UIMessage.PROJECT_PROPOSAL_STALE.value: "Not done: this proposal is out of date, a newer one replaced it. Use the latest one, or ask me again.",
    UIMessage.PROJECT_PROPOSAL_EXISTS.value: "Not created: you already have a project `{slug}`. Ask me to make this channel its workroom, or for another name.",
    UIMessage.PROJECT_PROPOSAL_NO_PROJECT.value: "Not done: you have no project `{slug}` any more.",
    UIMessage.PROJECT_PROPOSAL_CHANGED.value: "Not done, something changed since the proposal: {reason}. Ask me for a new one.",
    UIMessage.PROJECT_ATTACH_DRAFT.value: "Proposal for project `{slug}`: attach the module `{module}`. Why: {reason} Nothing changes until you press «Add module» or paste the command that follows.",
    UIMessage.PROJECT_DETACH_DRAFT.value: "Proposal for project `{slug}`: remove the module `{module}`. Why: {reason}\nWhat stays: its files ({files}), as plain files I no longer keep up.\nWhat goes: its sections of the project's state ({sections}), at the next fold.\nIf you attach it again later, I take its files back when they still read correctly. Nothing changes until you press «Remove module» or paste the command that follows.",
    UIMessage.PROJECT_MODEL_DRAFT.value: "Proposal for project `{slug}`: run it on {model} instead of {current}; cost {cost}{ratio}. Why: {reason}\nWhat you trade: {trade_off}\nOne-time cost: the first message on the new model reads the project's whole conversation from scratch, reusing nothing from earlier messages, so that one message costs more than usual. The switch applies from your next message. Nothing changes until you press «Switch» or paste the command that follows.",
    UIMessage.PROJECT_MODEL_FRESH_LINE.value: "«Switch and start fresh» first folds the conversation so far into the project's files, as `$new` does, and switches once that is done, so the new model works from the files rather than from the whole conversation.",
    UIMessage.PROJECT_UNBIND_DRAFT.value: "Proposal: make this channel an ordinary chat again. Project `{slug}` and its files stay, and the conversation held here is folded into them, now or at the project's next fold. To open it again, send `$project {slug}` in another channel, or tell me there that the channel is for it. Why: {reason} Nothing changes until you press «Unbind» or paste the command that follows.",
    UIMessage.PROJECT_ATTACH_BUTTON.value: "Add module",
    UIMessage.PROJECT_DETACH_BUTTON.value: "Remove module",
    UIMessage.PROJECT_SWITCH_BUTTON.value: "Switch",
    UIMessage.PROJECT_SWITCH_FRESH_BUTTON.value: "Switch and start fresh",
    UIMessage.PROJECT_UNBIND_BUTTON.value: "Unbind",
    UIMessage.PROJECT_MODULE_REMOVED.value: "Module `{module}` is removed from project `{slug}`. Its files stay as plain files; its sections leave the project's state at the next fold. I stop following its rules from your next message.",
    UIMessage.PROJECT_MODEL_SWITCHED.value: "Project `{slug}` runs on {model} from your next message.",
    UIMessage.PROJECT_MODEL_SWITCHED_FRESH.value: "Project `{slug}`: the conversation so far is being folded into its files now; once that is done it runs on {model}, and I will say so here.",
    UIMessage.PROJECT_MODEL_FROM_NOW.value: "From this message: {model}.",
    UIMessage.PROJECT_MODEL_NOT_SWITCHED.value: "The conversation of project `{slug}` could not be folded, so it did not switch to {model} and still runs on its current model. Ask me again to switch.",
    UIMessage.PROJECT_MODEL_SWITCHED_NOT_FRESH.value: "Project `{slug}` runs on {model} from your next message. The fresh start did not happen: the conversation could not be folded just now, so the new model reads it whole.",
    UIMessage.PROJECT_RATIO_CLAUSE.value: ", {ratio} the price of your main setting",
    UIMessage.PROJECT_PROPOSAL_MODULES_CHANGED.value: "Not done: the modules of project `{slug}` changed since this proposal. Ask me again if you still want it.",
    UIMessage.PROJECT_PROPOSAL_MODEL_CHANGED.value: "Not done: the model of project `{slug}` changed since this proposal. Ask me again if you still want it.",
    UIMessage.PROJECT_PROPOSAL_NOT_HERE.value: "Not done: this channel is no longer the workroom of project `{slug}`.",
    UIMessage.PROJECT_CHANGE_FOLD_PENDING.value: "Project `{slug}` is being folded right now. Press the button again in a few minutes, once that is done.",
    UIMessage.PROJECT_ADD_FILE_UNREADABLE.value: "The module was not attached: the project already has a file `{path}`, and it does not read as this module's file ({reason}). Fix or move that file first (you can ask me), then paste the command that came with the proposal again (or send `$project add` again).",
    UIMessage.PROJECT_LIST_ARCHIVED.value: "Closed projects:\n{projects}",
    UIMessage.PROJECT_LIST_ARCHIVED_ITEM.value: "- {project} (`{template}`) — closed on {date} as `{outcome}`",
    UIMessage.PROJECT_CLOSE_DRAFT.value: "Proposal: close project {project} as `{outcome}`. Why: {reason}\nWhat stays: its files under `projects/{slug}/`, which I can still read, and its name, which no new project takes.\nWhat changes: its channel, if it has one, becomes an ordinary chat again, and the conversation held there is folded into its files a last time, recording how the project ended.\nTo reopen it later, tell me in a channel made for it that the channel is for this project. Nothing changes until you press «Close project» or paste the command that follows.",
    UIMessage.PROJECT_CLOSE_BUTTON.value: "Close project",
    UIMessage.PROJECT_CLOSED.value: "Project {project} is closed as `{outcome}`. Its files stay under `projects/{slug}/`, where I can still read them, and no new project takes its name. Its channel, if it had one, is an ordinary chat again, and the conversation held there is being folded into its files a last time. To reopen it, tell me in a channel made for it that the channel is for this project.",
    UIMessage.PROJECT_CLOSED_FOLD_NOT_QUEUED.value: "Project {project} is closed as `{outcome}`. Its files stay under `projects/{slug}/`, where I can still read them, and no new project takes its name. Its channel, if it had one, is an ordinary chat again. Its last conversation could not be folded into its files just now; it stays kept in the project. To reopen it, tell me in a channel made for it that the channel is for this project.",
    UIMessage.PROJECT_IS_ARCHIVED.value: "Project `{slug}` is closed. To work on it again, tell me in this channel that the channel is for it, and I'll propose reopening it here.",
    UIMessage.PROJECT_PROPOSAL_ARCHIVED.value: "Not done: project `{slug}` is closed.",
    UIMessage.PROJECT_REOPEN_DRAFT.value: "Proposal: reopen your closed project {project}, with this channel as its workroom. Why: {reason} Nothing changes until you press «Reopen here» or paste the command that follows.",
    UIMessage.PROJECT_REOPEN_BUTTON.value: "Reopen here",
    UIMessage.PROJECT_REOPENED.value: "Project {project} is open again; its status in its files follows what you say here, from its next fold.",
    UIMessage.PROJECT_RENAME_DRAFT.value: "Proposal: rename project {project}. Its title becomes «{title}»; the other names it answers to: {aliases}. Why: {reason}\nIts id `{slug}`, its files under `projects/{slug}/` and its channel stay as they are. Nothing changes until you press «Rename» or paste the command that follows.",
    UIMessage.PROJECT_RENAME_BUTTON.value: "Rename",
    UIMessage.PROJECT_RENAMED.value: "Project `{slug}` is now called «{title}»; the other names it answers to: {aliases}. Its files and its channel stay as they were.",
    UIMessage.PROJECT_MODE_REQUIRED.value: 'A `{type}` project is created with its mode, which says how its work is run: `$project {slug} MODE`, where MODE is one of {modes}.',
    UIMessage.PROJECT_NEW_MODE_LINE.value: 'Mode: {mode}. Why: {reason}',
    UIMessage.PROJECT_MODE_DRAFT.value: 'Proposal: run project {project} in mode `{mode}` from now on, instead of `{current}`. Why: {reason}\nThe mode decides how I lead the work here; its files, its channel and its conversation stay as they are. Nothing changes until you press «Set mode» or paste the command that follows.',
    UIMessage.PROJECT_MODE_BUTTON.value: 'Set mode',
    UIMessage.PROJECT_MODE_SET.value: 'Project {project} runs in mode `{mode}` from now on.',
    UIMessage.PROJECT_MODE_REFUSED.value: 'Mode not set: {reason}',
    UIMessage.PROJECT_MODE_UNCHANGED.value: 'Project {project} already runs in mode `{mode}`.',
    UIMessage.PROJECT_STATUS_NO_MODE.value: 'Mode: none yet; set one with `$project mode MODE`, where MODE is one of {modes}.',
    UIMessage.PROJECT_STATUS_MODE.value: 'Mode: `{mode}`.',
    UIMessage.PROJECT_MODE_DRAFT_FIRST.value: 'Proposal: run project {project} in mode `{mode}` from now on; it has had no mode so far. Why: {reason}\nThe mode decides how I lead the work here; its files, its channel and its conversation stay as they are. Nothing changes until you press «Set mode» or paste the command that follows.',
    UIMessage.PROJECT_SUBPROJECT_MODE_SET.value: 'Subproject {subproject} of project {project} runs in mode `{mode}` from now on.',
    UIMessage.PROJECT_SUBPROJECT_MODE_UNCHANGED.value: 'Subproject {subproject} of project {project} already runs in mode `{mode}`.',
    UIMessage.PROJECT_SUBPROJECT_UNKNOWN.value: 'Project {project} has no open subproject {subproject}; `$project` lists the open ones with their ids.',
    UIMessage.PROJECT_SUBPROJECT_RENAMED.value: 'Subproject {subproject} of project {project} is now called «{title}»; the other names it answers to: {aliases}.',
    UIMessage.PROJECT_STATUS_SUBPROJECTS.value: 'Open subprojects:\n{parts}',
    UIMessage.PROJECT_SUBPROJECT_LINE.value: '{id} · {title} — {kind} — {purpose}',
    UIMessage.PROJECT_SUBPROJECT_BRIEF_AT_FOLD.value: "   Opened since the last fold: {id}'s file is written at the project's next fold, with its Brief: {brief}",
    UIMessage.PROJECT_SUBPROJECT_MOVE_AT_FOLD.value: '   {line} (now in {source}) — moves at the next fold',
    UIMessage.PROJECT_SUBPROJECTS_NONE.value: 'Project {project} has no subprojects.',
    UIMessage.PROJECT_SUBPROJECTS_OPEN.value: 'Open subprojects of project {project}:\n{parts}',
    UIMessage.PROJECT_SUBPROJECTS_NO_OPEN.value: 'Project {project} has no open subprojects.',
    UIMessage.PROJECT_SUBPROJECTS_CLOSED.value: 'Closed subprojects:\n{parts}',
    UIMessage.PROJECT_SUBPROJECT_CLOSED_LINE.value: '{id} · {title} — {kind} — closed {date} as `{outcome}`\nDone: {done}\nCame of it: {result}\nEnded: {ending}',
    UIMessage.PROJECT_SUBPROJECT_MODE_DRAFT.value: "Proposal: run subproject {subproject} of project {project} in mode `{mode}` from now on, instead of `{current}`. Why: {reason}\nThe mode decides how I lead that part's work; its files, the project's mode and the conversation stay as they are. Nothing changes until you press «Set mode» or paste the command that follows.",
    UIMessage.PROJECT_SUBPROJECT_RENAME_DRAFT.value: 'Proposal: rename subproject {subproject} of project {project}. Its title becomes «{title}»; the other names it answers to: {aliases}. Why: {reason}\nIts id, its state file and its type stay as they are. Nothing changes until you press «Rename» or paste the command that follows.',
    UIMessage.PROJECT_STRUCTURE_DRAFT.value: 'Proposal: change the parts of project {project}. Why: {reason}\nNothing changes until you press «{button}» or paste the command that follows.',
    UIMessage.PROJECT_STRUCTURE_OPEN_LINE.value: 'Open {id} · {title} — {kind}{reason}',
    UIMessage.PROJECT_STRUCTURE_PURPOSE_LINE.value: 'Its purpose, the one line (at most 150 characters) I will see for this part: {purpose}',
    UIMessage.PROJECT_STRUCTURE_BRIEF_LINE.value: 'Its Brief: {brief}',
    UIMessage.PROJECT_STRUCTURE_CLOSE_LINE.value: 'Close {id} as `{outcome}`\nDone: {done}\nCame of it: {result}\nEnded: {ending}',
    UIMessage.PROJECT_STRUCTURE_MOVE_LINE.value: '{line} → {target}',
    UIMessage.PROJECT_STRUCTURE_STAY_LINE.value: '{line} stays: {reason}',
    UIMessage.PROJECT_STRUCTURE_THE_PROJECT.value: 'the project',
    UIMessage.PROJECT_STRUCTURE_SAVED.value: 'The parts of project {project} are changed. Open now:\n{tree}',
    UIMessage.PROJECT_STRUCTURE_MOVES_AT_FOLD.value: "The items move into their new places when the project's session is next folded into its files; until then they stay where they are.",
    UIMessage.PROJECT_STRUCTURE_TREE_EMPTY.value: 'no open subprojects',
    UIMessage.PROJECT_SUBPROJECT_BUTTON.value: 'Open subproject',
    UIMessage.PROJECT_RESTRUCTURE_BUTTON.value: 'Restructure',
    UIMessage.PROJECT_CLOSE_SUBPROJECT_BUTTON.value: 'Close subproject',
    UIMessage.PROJECT_NEW_ALIASES_LINE.value: "Also called: {aliases}",
    UIMessage.PROJECT_DESCRIPTION_LINE.value: "Description: {description}",
    UIMessage.PROJECT_CLOSED_REMINDERS.value: "Project `{slug}` is closed, and these of its reminders are still set; they keep firing here as they are:\n{reminders}\nTell me which to keep, move or cancel.",
    UIMessage.PROJECT_CLOSED_REMINDER_ONCE.value: "- {text}: {when}, once",
    UIMessage.PROJECT_CLOSED_REMINDER_REPEATS.value: "- {text}: next {when}, repeats {recurrence}",
    UIMessage.PROJECT_TEXT_DRAFT_TURN.value: 'Draft of the {part} of project {slug}: the whole new text is in the file above. Nothing has changed yet: it is saved only when you press Save or paste the command that follows.',
    UIMessage.PROJECT_TEXT_DRAFT_FOLD.value: 'The fold of project {slug} proposes a new {part}: the whole new text is in the file above. Nothing has changed: it is saved only when you press Save or paste the command that follows.',
    UIMessage.PROJECT_TEXT_REASON_LINE.value: 'Why: {reason}',
    UIMessage.PROJECT_TEXT_PART_BRIEF.value: 'section {heading}',
    UIMessage.PROJECT_TEXT_PART_RULES.value: 'rules (rules.md)',
    UIMessage.PROJECT_DRAFT_SAVE_BUTTON.value: 'Save',
    UIMessage.PROJECT_TEXT_SAVED.value: 'Saved: the {part} of project `{slug}` is in force from your next message.',
    UIMessage.PROJECT_DRAFT_NOT_FOUND.value: 'There is no draft with this code: it was saved already, it expired, or the code is wrong.',
    UIMessage.PROJECT_TEXT_STALE.value: 'Not saved: the {part} of project `{slug}` changed after this draft was made. Ask me for a new draft.',
    UIMessage.PROJECT_TEXT_NO_PROJECT.value: 'Not saved: project `{slug}` has no channel now. Open it with `$project {slug}` in its channel, then ask me for the draft again.',
    UIMessage.PROJECT_DRAFT_REJECTED.value: 'Not saved: the draft did not pass the safety check.',
    UIMessage.PROJECT_DRAFT_UNAVAILABLE.value: 'The draft could not be saved just now. Please try again shortly.',
    UIMessage.PROJECT_DRAFT_DELIVERY_FAILED.value: 'The draft could not be shown to you in full, so it cannot be saved. Ask me for it again.',
    UIMessage.PROJECT_DRAFT_FILE_FALLBACK.value: 'The file with the draft did not upload, so its text follows below.',
    UIMessage.PROJECT_FOLD_WARN_DRAFT_DROPPED.value: 'the proposed {part} was not sent to you: {reason}',
    UIMessage.PROJECT_SETTINGS_UNREADABLE.value: "This project's settings could not be read, so your message was not answered. Please try again shortly.",
    UIMessage.AGENT_BOUND_TURN_REFUSED.value: "This channel's agent is not available on your profile any more. Send `$agent off` to return the channel to the main assistant.",
    UIMessage.GEO_DM_ONLY.value: "Locations can be shared only in your direct messages with me. Send $geo there.",
    UIMessage.GEO_USE_TELEGRAM_PIN.value: "In Telegram, share your location from the 📎 attachment menu: Location, then send your current location.",
    UIMessage.GEO_TELEGRAM_VENUE.value: "A place picked from the list is not saved as your location. To share where you are, send your current location.",
    UIMessage.GEO_TELEGRAM_LIVE.value: "A live location is not saved. To share where you are, send your current location once.",
    UIMessage.GEO_PAGE_LOCATING.value: "Getting your position…",
    UIMessage.GEO_PAGE_SAVED.value: "Location saved: {address} (±{accuracy} m)",
    UIMessage.GEO_PAGE_SAVED_NO_ADDRESS.value: "Location saved; no street address was found (±{accuracy} m).",
    UIMessage.GEO_PAGE_QUESTION_SENT.value: "Your question was sent; the answer comes in the chat.",
    UIMessage.GEO_PAGE_QUESTION_NOT_SENT.value: "The location was saved, but your question was not sent. Please ask it again in the chat.",
    UIMessage.GEO_PAGE_DENIED.value: "Location access is off for this browser or app.",
    UIMessage.GEO_PAGE_DENIED_HOWTO.value: "To turn it on, open the system settings, find this app or browser, and allow Location. Then tap Try again.",
    UIMessage.GEO_PAGE_UNAVAILABLE.value: "Could not get a position.",
    UIMessage.GEO_PAGE_RETRY.value: "Try again",
    UIMessage.GEO_PAGE_GONE.value: "This link is no longer valid. Send $geo again.",
    UIMessage.GEO_PAGE_NOT_SAVED.value: "The position was not saved. Send $geo again.",
    UIMessage.DEVICE_SIGN_IN_NOTICE.value: "New sign-in: {device}{place}, just now. Not you? `$devices off` signs out everywhere.",
    UIMessage.DEVICES_UNAVAILABLE.value: "The device list is not available right now.",
    UIMessage.DEVICES_USAGE.value: "`$devices` lists the devices signed in to your Cabinet; `$devices off` signs all of them out.",
    UIMessage.DEVICES_LIST_HEADER.value: "Devices signed in to your Cabinet ({count}):",
    UIMessage.DEVICES_LIST_EMPTY.value: "No device is signed in to your Cabinet.",
    UIMessage.DEVICES_LIST_LINE.value: "• {device} · {app}",
    UIMessage.DEVICES_SIGNED_IN.value: "signed in {date}",
    UIMessage.DEVICES_ACTIVE.value: "active {age}",
    UIMessage.DEVICES_DATE.value: "{month} {day}",
    UIMessage.DEVICES_MONTHS.value: "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
    UIMessage.DEVICES_LIST_FOOTER.value: "End a session in the Cabinet: Settings → Security → Devices. `$devices off` signs out all of them at once.",
    UIMessage.DEVICES_UNKNOWN.value: "Unknown device",
    UIMessage.DEVICES_APP_BROWSER.value: "browser",
    UIMessage.DEVICES_APP_HOME_SCREEN.value: "Home Screen app",
    UIMessage.DEVICES_APP_LELIK.value: "Lelik app",
    UIMessage.DEVICES_CALLS.value: "{app} (calls)",
    UIMessage.DEVICES_AGE_NOW.value: "just now",
    UIMessage.DEVICES_AGE_MINUTES.value: "{n} min ago",
    UIMessage.DEVICES_AGE_HOURS.value: "{n} h ago",
    UIMessage.DEVICES_AGE_YESTERDAY.value: "yesterday",
    UIMessage.DEVICES_AGE_DAYS.value: "{n} d ago",
    UIMessage.DEVICES_OFF_DONE.value: "Signed out of {count} device(s). The next Cabinet access needs a new Google sign-in.",
    UIMessage.DEVICES_CHECKLIST.value: "If a phone is lost:\n1. Send `$devices off` (done).\n2. Remove the phone from your Apple or Google account.\n3. End the phone's Telegram and Slack sessions in those apps.",
    UIMessage.PASSKEY_ADDED_NOTICE.value: "Passkey added: {label}, {time}. It now signs in to your Cabinet. Not you? Send `$devices off`.",
    UIMessage.CAPTURE_KEY_ADDED_NOTICE.value: "Capture key added: {label}, {time}. It can only send voice notes to your inbox; it does not sign in. Not you? Send `$devices off`.",
    UIMessage.PASSKEY_REMOVED_NOTICE.value: "Passkey removed: {label}, {time}. It no longer signs in to your Cabinet.",
    UIMessage.MCP_CONNECTOR_APPROVED_NOTICE.value: "Connector approved: {client}, {time}. It can now reach your alekbot. Not you? Send `$devices off`.",
    UIMessage.CHAT_ACCOUNT_LINKED_NOTICE.value: "New {platform} account linked, {time}. It can now talk to your alekbot as you. Not you? Disconnect it in the Cabinet (Settings → Connections) and send `$devices off`.",
    UIMessage.PHONE_NUMBER_LINKED_NOTICE.value: "New phone number linked, {time}. Calls from it now reach your alekbot as you. Not you? Disconnect it in the Cabinet (Settings → Connections) and send `$devices off`.",
    UIMessage.FACTS_PIN_SET_NOTICE.value: "Facts PIN set, {time}. The facts tab now asks for it. Not you? Send `$devices off`.",
    UIMessage.FACTS_PIN_REMOVED_NOTICE.value: "Facts PIN removed, {time}. The facts tab now opens without a PIN. Not you? Send `$devices off`.",
    UIMessage.FACTS_PIN_RESET_REQUESTED_NOTICE.value: "Facts PIN reset requested on {platform_hint}. It takes effect at {time}. Not you? Send `$pin cancel`.",
    UIMessage.FACTS_PIN_RESET_DONE_NOTICE.value: "Your facts PIN was reset, {time}. The facts tab opens without a PIN until you set a new one.",
    UIMessage.ACCOUNT_LOCKED_DURESS_NOTICE.value: "Your account is locked (duress code). Only the administrator can unlock it.",
    UIMessage.ACCOUNT_LOCKED_PIN_ATTEMPTS_NOTICE.value: "Your account is locked (five wrong facts PIN entries). Only the administrator can unlock it.",
    UIMessage.ACCOUNT_LOCKED_OPERATOR_NOTICE.value: "Your account is locked by the administrator. Only the administrator can unlock it.",
    UIMessage.FACTS_PIN_CHAT_NO_PIN.value: "No facts PIN is set on your account, so this code was not checked. You can set a PIN in the Cabinet settings.",
    UIMessage.FACTS_PIN_CHAT_REAL_PIN.value: "That is your facts PIN. It does nothing in chat, and it is now in this chat's history: change it in the Cabinet settings.",
    UIMessage.FACTS_PIN_CHAT_WRONG.value: "Wrong code ({left} left).",
    UIMessage.FACTS_PIN_CHAT_LOCKED.value: "Your account is locked. Only the administrator can unlock it.",
    UIMessage.FACTS_PIN_CHAT_UNAVAILABLE.value: "The code could not be checked right now. Try again later.",
    UIMessage.FACTS_PIN_RESET_CANCELLED.value: "The facts PIN reset is cancelled. Your PIN stays as it was.",
    UIMessage.FACTS_PIN_NO_RESET_PENDING.value: "No facts PIN reset is pending.",
    UIMessage.FACTS_PIN_USAGE.value: "Send `$pin cancel` to cancel a pending facts PIN reset.",
    UIMessage.MEMORY_INBOX_CANDIDATES.value: 'New items from your assistants wait for your check: {count}. They are in the Cabinet, under Memory: nothing reaches your memory unless you confirm it.',
    UIMessage.MEMORY_INBOX_CANDIDATES_FROM.value: 'New items from *{source}* wait for your check: {count}. They are in the Cabinet, under Memory: nothing reaches your memory unless you confirm it.',
    UIMessage.OWNER_INBOX_DIGEST_HEADER.value: "Your inbox: {count} to decide",
    UIMessage.OWNER_INBOX_REPLY_HINT.value: "Reply to this message: numbers to accept (\"1 3\"), or \"{cabinet}\" and numbers to decide later in the Cabinet (\"{cabinet} 2\").",
    UIMessage.OWNER_INBOX_CABINET_WORD.value: "cabinet",
    UIMessage.OWNER_INBOX_ALL_WORD.value: "all",
    UIMessage.OWNER_INBOX_OPTION_ACCEPT.value: "Accept",
    UIMessage.OWNER_INBOX_OPTION_DEFER.value: "To Cabinet",
    UIMessage.OWNER_INBOX_OPTION_RETRY.value: "Retry",
    UIMessage.OWNER_INBOX_OUTCOME_ACCEPTED.value: "✓ Accepted",
    UIMessage.OWNER_INBOX_OUTCOME_DEFERRED.value: "In the Cabinet",
    UIMessage.OWNER_INBOX_OUTCOME_DISCARDED.value: "Discarded",
    UIMessage.OWNER_INBOX_OUTCOME_EXPIRED.value: "Expired",
    UIMessage.OWNER_INBOX_OUTCOME_REPLACED.value: "Replaced by a newer proposal",
    UIMessage.OWNER_INBOX_OUTCOME_PROCESSING.value: "Processing…",
    UIMessage.OWNER_INBOX_OUTCOME_GONE.value: "No longer available",
    UIMessage.OWNER_INBOX_FAILED_LINE.value: "could not be processed",
    UIMessage.OWNER_INBOX_SUMMARY_LINE.value: "{count} new — {type}: review in the Cabinet {url}",
    UIMessage.OWNER_INBOX_MORE_LINE.value: "and {count} more in the Cabinet: {url}",
    UIMessage.OWNER_INBOX_TYPE_VOICE_NOTE.value: "Voice notes",
    UIMessage.OWNER_INBOX_TYPE_MEMORY_SUBMISSION.value: "From your assistants",
    UIMessage.OWNER_INBOX_REPLY_APPLIED.value: "Done: {numbers}.",
    UIMessage.OWNER_INBOX_REPLY_STALE.value: "Already changed, nothing done for: {numbers}.",
    UIMessage.OWNER_INBOX_REPLY_REFUSED.value: "Could not apply to: {numbers}.",
    UIMessage.OWNER_INBOX_REPLY_CUT.value: "Not accepted: {numbers} was shown cut short, and accepting runs the whole text. Decide it in the Cabinet (or reply \"{cabinet} {numbers}\").",
    UIMessage.OWNER_INBOX_REPLY_FORM.value: "I take numbers to accept (\"1 3\") or \"{cabinet}\" and numbers to decide later in the Cabinet (\"{cabinet} 2\"). Nothing was decided.",
    UIMessage.OWNER_INBOX_PICKER_PROMPT.value: "What should I process now?",
    UIMessage.OWNER_INBOX_PICKER_OK_LABEL.value: "OK",
    UIMessage.OWNER_INBOX_PICKER_PLAIN_HINT.value: "Reply with numbers (\"1 3\") or \"{all}\".",
    UIMessage.OWNER_INBOX_PICKER_NOTHING_WAITING.value: "Nothing is waiting in your inbox.",
    UIMessage.OWNER_INBOX_PICKER_PROCESSING.value: "Processing: {types}…",
    UIMessage.OWNER_INBOX_PICKER_DONE.value: "Done, see below.",
    UIMessage.OWNER_INBOX_PICKER_NOTHING_NEW.value: "Nothing new.",
    UIMessage.OWNER_INBOX_PICKER_PICK_ONE.value: "Pick at least one kind.",
    UIMessage.OWNER_INBOX_PICKER_FORM.value: "I take the numbers of the kinds (\"1 3\") or \"{all}\".",
    UIMessage.OWNER_INBOX_STATUS_LINE.value: "{type}: {pending} waiting, {proposed} proposed, {deferred} in the Cabinet, {failed} failed. Next run: {next}.",
    UIMessage.OWNER_INBOX_STATUS_NO_RUN.value: "no scheduled run",
    UIMessage.OWNER_INBOX_STATUS_NONE.value: "No inbox kinds are set up.",
    UIMessage.OWNER_INBOX_USAGE.value: "`$inbox` — pick what to process now. `$inbox status` — counts per kind and the next scheduled run.",
    UIMessage.OWNER_INBOX_UNAVAILABLE.value: "The inbox is not available right now.",
    UIMessage.OWNER_INBOX_BOUND_CHANNEL.value: "The inbox works only in your main chat; this channel is bound to an agent or a project.",
}
