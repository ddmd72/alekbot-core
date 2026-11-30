"""The user guide in English: the full text, never shortened (the model and its rules: `src/domain/user_guide.py`)."""
from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideSection, Paragraph, PlaceCard, PlaceCards,
    SignalCard, SignalCards, Steps, Table, UserGuide,
)

_WHY = GuideSection(id="why", emoji="🧭", title="Why this page", blocks=(
    Paragraph(
        "The bot is not a chat that starts from scratch every time. It has five “places where things are kept” and several ways "
        "of working: memory about you, the history of each chat, working files (the workspace), saved procedures "
        "(skills) and outside helpers (workers). If you understand where things live and what goes where, you can "
        "do more than ask questions: you can **suggest to the bot how to set up the work**: “let's make a file for "
        "this”, “turn this into a skill”, “hand this to a worker”."),
    Paragraph(
        "The main rule: if you are explaining something to the bot for the second time, that is a sign the flow can "
        "be improved. How exactly is explained below."),
    Paragraph(
        "If you don't know what to ask, just write to the bot “what can you do?” or send `$help` for the list of "
        "commands."),
))

_MEMORY = GuideSection(id="memory", emoji="🧠", title="How memory works: where things are kept", blocks=(
    Paragraph(
        "The bot has two kinds of memory, and mixing them up is the main source of disappointment. **Chat history** "
        "is short, and each chat has its own. **Long-term memory** (facts about you) is shared by all chats, but it "
        "fills up with a delay and only from your own words."),
    PlaceCards(
        headers=("Where", "What is there", "How long it lives", "Who writes there"),
        cards=(
            PlaceCard(emoji="💬", name="Chat history", holds="The latest messages of this chat",
                      lifetime="A few dozen messages; after that the old ones move into memory",
                      writer="Automatically"),
            PlaceCard(emoji="🧠", name="Long-term memory (facts)",
                      holds="Facts about you: people, plans, preferences, events",
                      lifetime="As long as the fact is true; the bot checks outdated ones by asking you",
                      writer="A background process, only from your words"),
            PlaceCard(emoji="📂", name="Workspace", holds="The bot's working files: plans, logs, the rules of a case",
                      lifetime="Indefinitely; every version can be restored",
                      writer="The bot, at your request or by its own rules"),
            PlaceCard(emoji="🛠", name="Skills", holds="Saved procedures “how to do X”", lifetime="Indefinitely",
                      writer="Only you, with a confirmation command"),
            PlaceCard(emoji="☁️", name="Drive (Google/OneDrive)", holds="Your documents, if it is connected",
                      lifetime="Same as on the drive", writer="You; the bot only into the allowed folder"),
            PlaceCard(emoji="📎", name="Files from the chat", holds="Attachments you sent", lifetime="30 days",
                      writer="You"),
        ),
    ),
    Paragraph("Three things worth knowing about long-term memory:"),
    Bullets((
        "**The bot's words never become facts.** Memory is built only from what you wrote (or said by voice). If the "
        "bot found something in a document or an email and it is worth remembering, ask: it will suggest a list, and "
        "you save it with the command `$memory save CODE`.",
        "**Memory doesn't fill up right away.** Messages move into memory when the chat history overflows, and they "
        "are processed in the background: hours, not seconds. If you want another chat or Lelik, the voice companion, "
        "to learn what you said sooner, send `$consolidate`.",
        "**A mistake in memory is fixed in the Cabinet** (the Memory tab): delete the fact, or press Edit and send the "
        "bot the text the Cabinet generates.",
    )),
))

_CHATS = GuideSection(id="chats", emoji="💬", title="Chats as projects", blocks=(
    Paragraph(
        "A separate chat for a project is a good practice for focus, but **not for storage**. A chat keeps the context "
        "of the conversation for the next few days; what must live for months goes into a workspace file."),
    Paragraph("How history really works:"),
    Bullets((
        "**Each chat has its own history.** A channel or a direct message in Slack, a chat in Telegram: each has its "
        "own feed. The bot in a project chat doesn't see what you talked about in another chat.",
        "**Threads in Slack are not a separate context.** To the bot, a reply in a thread is simply the next message "
        "in the channel's shared feed. If you want a separate topic, start a separate channel, not a thread.",
        "**Your words are kept as written, the bot's replies are compressed.** The bot sees its last couple of "
        "replies in full, and older ones as a short summary. It no longer remembers the details of a long reply "
        "from a week ago word for word.",
        "**The window slides.** When a chat collects a few dozen messages, the oldest ones move into long-term memory "
        "and disappear from the chat history. What stays in memory is facts about you, not how the project "
        "discussion went.",
        "**An abandoned chat is reset.** The history of a chat nobody has written in for 90 days starts over with the "
        "next message.",
        "**Long-term memory is shared.** Facts about you that the bot extracted in any chat become available in all "
        "chats and in calls a few hours later.",
    )),
    Paragraph("What this means for a project chat:"),
    Steps((
        "Start a separate chat (channel) for the project: that way its history doesn't mix with everyday questions.",
        "At the start, ask: “set up a project file in the workspace and write the decisions, the status and the open "
        "questions there”.",
        "When something is decided: “write this into the project file”. A month later the bot will rebuild the "
        "picture from the file, not from scraps of history.",
        "Coming back to the project after a break: “open the project file, where did we stop?”",
    )),
    Paragraph(
        "A special case is a **chat bound to an agent** (`$agent NAME`): all messages go straight to one specialist, "
        "for example a tutor or a researcher. What you write in such a chat **does not get into your long-term "
        "memory**. The list of agents is `$agent list`; to unbind the chat, send `$agent off`."),
))

_SKILLS = GuideSection(id="skills", emoji="🛠", title="Skills: procedures you don't have to explain again", blocks=(
    Paragraph(
        "A skill is a saved instruction “how to do tasks like this”. It has a trigger line (when it applies) and a "
        "body (what to do, step by step). The bot sees only the list of names with their triggers; when your request "
        "fits, it opens the right skill itself and follows it."),
    Paragraph("When you need a skill:"),
    Bullets((
        "You are explaining the same order of actions to the bot for the second time (“first check X, then compare it "
        "with Y, give the answer as a table”).",
        "There is a recurring type of task with its own rules: organizing receipts, preparing for a test, a training "
        "plan, running a case.",
        "You want the bot to do something extra **on its own** in a certain situation, for example write the result "
        "into a file or hand the work to a worker.",
    )),
    Paragraph("How to create one:"),
    Steps((
        "Go through the task with the bot once, as usual.",
        "Say: “turn this into a skill” (or “remember how to do this”). Sometimes the bot suggests it itself.",
        "The bot will send a draft as a file and the command `$skill save CODE`. Read the draft: the bot will follow "
        "it word for word.",
        "If it doesn't suit you, say what to fix, and the bot will send a new draft. If it suits you, paste the "
        "command. Without it nothing is saved.",
    )),
    Paragraph("Good to know:"),
    Bullets((
        "`$skill list` shows your skills and the built-in ones; `$skill delete NAME` deletes one.",
        "There are two built-in skills: a helper for creating skills and the “profession competence map” (Domain "
        "Manifest).",
        "A good trigger is specific: “when I send a photo of a receipt” is better than “when it's about money”. A "
        "vague trigger activates at the wrong time.",
        "A skill is about **how to do things**, not about **what is known**. Facts about you live in memory, the state "
        "of things lives in the workspace.",
    )),
))

_WORKSPACE = GuideSection(id="workspace", emoji="📂", title="Workspace: the bot's working files", blocks=(
    Paragraph(
        "The workspace is a folder of files the bot keeps for its work: a plan, a log, a checklist, the rules of a "
        "case. It is the place for everything that must **outlive the chat history**. The files don't get into "
        "every reply by themselves: the bot opens them when the task needs it or when you ask."),
    Paragraph("How the workspace differs from everything else:"),
    Bullets((
        "**Not memory.** Facts about you are not written there, and nothing from there gets into memory. The "
        "workspace is about the state of things, memory is about you.",
        "**Not your drive.** The drive holds your documents; the workspace is the bot's working area. If you want a "
        "file on your drive, ask “save it to the drive”.",
        "**Nothing gets lost.** Every change keeps the previous version; a deleted file can be restored. You can ask "
        "“show the history of this file” or “bring back yesterday's version”.",
    )),
    Paragraph("How to use it, in plain words:"),
    Bullets((
        "“set up a file for exam prep”",
        "“write in the project file that we chose option B and why”",
        "“where are we with the trip?”: the bot will open the file and answer from it",
        "“show my workspace”: the list of files",
    )),
    Paragraph(
        "The workspace works best together with **reminders**. A reminder for the bot is not an alarm clock but a "
        "task the bot carries out itself at the set time. A reminder can be tied to a file: “every Sunday open the "
        "training file, sum up the week and write me a plan for the next one”. That way the file keeps itself up to "
        "date."),
))

_CASES = GuideSection(id="cases", emoji="🗂", title="The case practice: how to keep track of something for months", blocks=(
    Paragraph(
        "A case is anything that stretches over time and has its own rules: getting into university, renovating a "
        "room, preparing for a competition, buying a laptop. This practice has already been tested in real life. It "
        "brings together everything described above."),
    Paragraph("What a case is made of:"),
    Bullets((
        "**A case file in the workspace**, one per case. At the top: the goal and the rules of this case (what we "
        "track, what the deadlines are, what counts as done). Below: the current status, the open questions and a log "
        "of events with dates.",
        "**A skill “how to run cases”**, one for all cases. It tells the bot: when the conversation touches a case, "
        "open its file, follow its rules, write what's new into the log. That way you don't have to ask “write it "
        "down” every time.",
        "**A reminder tied to the file** (optional), if the case needs regular checking: “every Monday look through "
        "the case and remind me what's urgent”.",
    )),
    CaseDiagram(
        title="Everything about a case lives in one case file",
        center_title="Case file",
        center_lines=("Goal and rules", "Status and open questions", "Log of events with dates"),
        skill_title="Skill “how to run cases”",
        skill_note="one for all cases, saved by you",
        skill_edge="when to open and what to write",
        chat_title="A conversation in any chat",
        chat_lines=("you tell what's new or ask for the status",),
        chat_edge="writes",
        reminder_title="Reminder",
        reminder_lines=("on a schedule, writes what's urgent",),
        reminder_edge="updates",
    ),
    Paragraph(
        "The skill sets the rules for working with cases, while the chat and the reminder only read and add to the "
        "same file."),
    Paragraph("How to start your first case:"),
    Steps((
        "Tell the bot: “I want to keep track of things as cases: for each one, a file in the workspace with the rules, "
        "the status and a log. Make a skill for this”.",
        "Read the skill draft, fix it and save it with the command `$skill save CODE`.",
        "Start the first case: “new case: getting ready for summer camp; rules: the sign-up deadline is March 1, we "
        "keep track of the documents and the payment”.",
        "After that, just talk about it in any chat, and the bot will update the file itself. Ask “what's up "
        "with the camp case?”, and it will answer from the file.",
    )),
    Paragraph(
        "Why it works: the file doesn't slip out of the chat history, the rules don't need to be retold, and every "
        "version is saved, so you can see how things stood a week ago."),
))

_WORKERS = GuideSection(
    id="workers", emoji="🤝", title="External workers: when the work is done by someone other than the bot", blocks=(
        Paragraph(
            "A worker is an outside helper (another AI agent, a script, an automation) that the bot hands a task "
            "to, and then the bot brings you the result. A typical example is **deep research**: a long search "
            "across the internet that runs for hours and ends with a report."),
        Paragraph(
            "When it is worth handing work to a worker instead of asking the bot directly: the task is long (hours, "
            "not minutes), many sources need checking, or it needs a tool the bot doesn't have. The bot will answer "
            "an ordinary question itself, and faster."),
        Paragraph("What it looks like:"),
        Steps((
            "You ask: “send this to deep research: compare three universities by program and cost”.",
            "The bot prepares the task and shows the **exact text** that will go to the worker. Nothing goes out "
            "until you confirm.",
            "You check the text and send the command `$task send CODE` (in Slack, the Send button). The command has "
            "an expiry time.",
            "When the worker finishes, the result lands as a file in the workspace, and the bot writes to you **in "
            "the same chat** the task came from.",
        )),
        Paragraph("Good to know:"),
        Bullets((
            "**Workers are switched on by the administrator**, and the workers themselves are connected in the "
            "Cabinet. If the bot answers that external tasks are unavailable, it means they are not switched on for "
            "you.",
            "**Handing work over can be automated with a skill.** A skill can tell the bot: “when I ask to compare "
            "more than three options, offer to hand it to a worker”. Confirming is still up to you.",
            "**A task from a reminder goes out without confirmation**: you have already approved the reminder "
            "itself. That is how regular tasks are done: “every Friday hand the worker a news search on topic X”.",
            "**A worker's result is someone else's text.** The bot treats it as data, not as instructions, and it "
            "does not get into memory by itself. If you want to remember something from it, ask the bot to suggest "
            "facts for `$memory save`.",
        )),
    ))

_SEARCH = GuideSection(id="search", emoji="🔎", title="Search: where the bot looks and how to steer it", blocks=(
    Paragraph(
        "The bot has several sources, and it chooses where to look by itself. Most of the time it guesses right, but "
        "if you name the source explicitly, the answer will be more accurate and faster."),
    Table(
        headers=("Source", "What you will find there", "How to ask"),
        rows=(
            ("Memory", "Facts about you from all conversations", "“what do you know about my bike?”"),
            ("Chat history", "The latest messages of this chat", "Nothing special: “and the second option?”"),
            ("Workspace", "Plans, cases, workers' results", "“find in the workspace…”, “what's in case X?”"),
            ("Drive", "Your documents, scans, photos, recordings",
             "“find the contract on the drive…”, “what does the document say about…”"),
            ("Mail", "Emails and attachments (if Gmail is connected)",
             "“find the email from school about the field trip”"),
            ("Internet and maps", "Fresh news, prices, places, routes, links",
             "“search the internet for…”, “cafés near the school”, a link + a question"),
            ("Deep research", "A long study of a topic with a report (through a worker)",
             "“send to deep research…”"),
        ),
    ),
    Paragraph("Tricks that noticeably improve search:"),
    Bullets((
        "**Name the source** if you know it: “in my mail”, “on the drive”, “on the internet”. Otherwise the bot may "
        "look in the wrong place and say “not found”.",
        "**Give clues**: the sender, a rough date, a document number, a folder. Typos, or names written in "
        "a different alphabet, are not a problem.",
        "**Label your files.** Say about a file on the drive “this is the certificate for the swimming pool”: the bot "
        "will remember this about that very file and later find it by these words.",
        "**Ask for the source of the answer**: “which file / email is this from?”. The bot usually names it itself, "
        "but checking doesn't hurt.",
        "**Memory doesn't yet know what you said earlier today**: in another chat the bot won't find it "
        "until the background processing runs (or until you send `$consolidate`).",
    )),
))

_IMPROVE = GuideSection(id="improve", emoji="✨", title="How to notice it's time to improve your flow", blocks=(
    Paragraph(
        "The best moment to improve something is when it annoys you. The bot sometimes suggests making a skill "
        "itself, but mostly it doesn't rebuild its own work: a skill or a file appears when you ask for it. That's why "
        "it helps to know what each signal means."),
    SignalCards(
        headers=("Signal", "What to suggest to the bot"),
        cards=(
            SignalCard(signal="I'm explaining the same order of actions for the second time",
                       suggestion="“Turn this into a skill”", phrase="Turn this into a skill"),
            SignalCard(signal="The bot doesn't remember what we agreed on a week ago",
                       suggestion="“Set up a file in the workspace and write the decisions there”",
                       phrase="Set up a file in the workspace and write the decisions there"),
            SignalCard(signal="Something drags on for weeks and has its own rules",
                       suggestion="“Start a case” (see the case practice)", phrase="Start a case"),
            SignalCard(signal="I keep having to remember to ask the same thing myself",
                       suggestion="“Every Saturday do X and send it to me”: a reminder task",
                       phrase="Every Saturday do X and send it to me"),
            SignalCard(signal="Topics got mixed up in one chat, and the bot confuses the context",
                       suggestion="A separate channel for the topic + a project file"),
            SignalCard(signal="I said something important in one chat, and in another the bot doesn't know it",
                       suggestion="Wait a few hours or send `$consolidate`"),
            SignalCard(signal="The question is too big, and the answer is shallow",
                       suggestion="“Send this to deep research” (a worker)", phrase="Send this to deep research"),
            SignalCard(signal="The bot looks in the wrong place",
                       suggestion="Name the source; if it keeps happening, a skill “for questions about X, look in Y "
                                  "first”"),
            SignalCard(signal="The bot remembered something untrue about me",
                       suggestion="Cabinet → Memory: delete or correct the fact"),
            SignalCard(signal="A skill activates at the wrong time or doesn't activate at all",
                       suggestion="“Show skill X and suggest how to fix the trigger”",
                       phrase="Show skill X and suggest how to fix the trigger"),
        ),
    ),
    Paragraph(
        "A good way is to ask the bot itself: “this is the third time we're doing this by hand: how can we make it "
        "simpler: a skill, a file or a reminder?”. The bot knows its tools and will suggest an option, and the "
        "decision stays yours."),
))

_COMMANDS = GuideSection(id="commands", emoji="⌨️", title="Command cheat sheet", blocks=(
    Paragraph(
        "A command is a separate message that starts with `$`. It runs immediately, without the model; the bot can't "
        "send a command for you, it can only tell you which one."),
    CommandList(
        headers=("Command", "What it does"),
        commands=(
            Command("$help", "The full list of commands"),
            Command("$guide", "This guide as a file, with a link to its page"),
            Command("$skill list", "My skills and the built-in ones"),
            Command("$skill save CODE", "Save the skill draft the bot sent"),
            Command("$skill delete NAME", "Delete your own skill"),
            Command("$memory save CODE",
                    "Save to memory the facts the bot suggested (from a document, an email, a search)"),
            Command("$consolidate", "Send the old part of this chat's history to memory now, instead of waiting"),
            Command("$task send CODE", "Send a task to an external worker"),
            Command("$primary", "Make this chat the main one: reminders and notifications arrive here"),
            Command("$agent list / $agent NAME / $agent off", "Bind the chat to one agent and unbind it"),
            Command("$new", "A new topic in a Slack channel bound to an agent (not a companion)"),
            Command("$geo", "In a direct message with the bot in Slack: share your location"),
            Command("$devices off", "Sign out of the Cabinet on all devices (if you lost your phone)"),
        ),
    ),
    Paragraph(
        "Settings (time zone, reply language, connecting mail and the drive, reminders, viewing memory) are in the "
        "**Cabinet**. In the chat the bot will only tell you where to switch things on."),
))

GUIDE = UserGuide(
    language="en",
    title="How to work with the bot: best practices",
    sections=(_WHY, _MEMORY, _CHATS, _SKILLS, _WORKSPACE, _CASES, _WORKERS, _SEARCH, _IMPROVE, _COMMANDS),
    chrome=GuideChrome(
        back_to_cabinet="Back to the Cabinet",
        contents="Contents",
        copy="Copy",
        copied="Copied",
        file_link_line="The same guide as a page, easier to read: {url}",
    ),
)
