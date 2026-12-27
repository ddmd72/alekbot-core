"""The user guide in English: the full text, never shortened (the model and its rules: `src/domain/user_guide.py`)."""
from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideGroup, GuideLink, GuideSection, GuideSubsection,
    ModeCell, ModeGrid, Paragraph, PlaceCard, PlaceCards, QuickAnswer, SignalCard, SignalCards, Steps, Table, UserGuide,
)

_WHY = GuideSection(id="why", emoji="🧭", title="Why this page", summary=(
    "The bot does not start from zero each time: it remembers you and keeps your work in a few places. Once you "
    "know what lives where, you can do more than ask questions — you can suggest how to organise the work. If "
    "you explain something to the bot a second time, that is the sign the flow can be improved."), blocks=(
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

_CONNECT_SLACK_DM = GuideSubsection(id="slack-dm", title="Direct messages in Slack", blocks=(
    Paragraph(
        "This is your main conversation with the bot. There is nothing to add here: direct messages work at once."),
    Steps((
        "In Slack, find the bot by its name: through the search, or in the apps list of the sidebar.",
        "Open your direct messages with it and write anything.",
        "If the bot answers (in English) that you need to register first, open the Cabinet, sign in with Google and "
        "link your Slack account in Cabinet → Settings → Connections, the row “Telegram, Slack, phone”. The Cabinet "
        "asks for your Slack member ID: the bot's answer already shows it.",
    )),
    Paragraph("How the history of this chat works: see Chats."),
))

_CONNECT_SLACK_CHANNELS = GuideSubsection(id="slack-channels", title="Slack channels", blocks=(
    Paragraph(
        "The bot hears a Slack channel only once it is a member of it, and you bring it in yourself. You need this "
        "for a project's private channel, for example (see Projects)."),
    Steps((
        "Open the channel, or create one: for example a private channel “garden-shed”.",
        "Add the bot in one of two ways. Either send `/invite @BOTNAME` in the channel (BOTNAME is the bot's name in "
        "your Slack), or open the channel's settings (click its name), go to the **Integrations** tab, press **Add "
        "apps** and pick the bot.",
        "Check the channel header: the bot must now be among the members. If the header still shows **1** member, "
        "that member is you, and the bot is not in yet.",
        "Write in the channel. The bot answers.",
    )),
    Paragraph(
        "**An @mention does not add the bot.** Writing `@BOTNAME` in a channel the bot is not in does not reach it: "
        "Slack does not pass it the message, and the bot stays silent. Add it first, then write."),
))

_CONNECT_SLASH = GuideSubsection(id="slash-commands", title="Slash commands in Slack", blocks=(
    Paragraph(
        "Commands such as `/geo` work from any Slack chat, even from a channel the bot is not in. But the answer "
        "**always arrives in your direct messages with the bot**, not where you typed the command. That way no "
        "answer meant for you lands in front of other people."),
    Paragraph(
        "So a working `/geo` does not mean the bot is in that channel: an ordinary message there can still go "
        "unanswered."),
    Paragraph(
        "Not every command has a slash form: only the ones Slack suggests when you type `/`. Write every other "
        "command with `$` (the list: `$help`)."),
))

_CONNECT_PRIMARY = GuideSubsection(id="primary", title="The main chat", blocks=(
    Paragraph(
        "The main chat is where the bot writes when you did not ask it anything: reminders, morning summaries, "
        "alerts. There is one main chat for both messengers."),
    Steps((
        "Open the chat where you want the notifications. Usually it is your direct messages with the bot in Slack, or "
        "your chat with it in Telegram.",
        "Send `$primary`.",
        "The bot confirms that notifications now arrive here.",
    )),
    Paragraph(
        "Until you choose a main chat, the bot writes where you last wrote to it. A channel bound to an agent or to a "
        "project cannot be the main chat. Without a main chat a project cannot be created."),
))

_CONNECT_TELEGRAM = GuideSubsection(id="telegram", title="Telegram", blocks=(
    Paragraph(
        "In Telegram the bot works in your **private chat** with it. Memory, reminders, files, voice messages and the "
        "`$` commands work as in Slack."),
    Steps((
        "Find the bot in Telegram by its name and open the chat.",
        "Write any message.",
        "If the bot answers (in English) that you need to register first, its answer carries your Telegram ID. Link "
        "it in Cabinet → Settings → Connections, the row “Telegram, Slack, phone”, then write to the bot again.",
    )),
    Paragraph("Group chats are not supported: talk to the bot only in your private chat."),
    Paragraph(
        "Projects and slash commands exist only in Slack (see Projects). In Telegram write commands with `$`, for "
        "example `$primary` or `$help`. Instead of `$geo`, send your location: the 📎 menu, then Location."),
))

_CONNECT_PROBLEMS = GuideSubsection(id="problems", title="If something is wrong", blocks=(
    Table(
        headers=("Signal", "What to do"),
        rows=(
            ("The bot is silent in a channel",
             "Check the channel's members. If the bot is not there, add it: `/invite @BOTNAME`, or the channel's "
             "settings, the **Integrations** tab, **Add apps**"),
            ("I mentioned the bot, and it is silent",
             "A mention does not add the bot to a channel. Add it first"),
            ("The answer came to my direct messages, not to the channel",
             "That was a slash command (`/geo`): it always answers in your direct messages with the bot"),
            ("The bot answered that I need to register first",
             "Sign in to the Cabinet and link this account: Cabinet → Settings → Connections"),
            ("A reminder came to the wrong chat", "Send `$primary` in the chat where you want them"),
            ("`$project` does not work in Telegram", "Projects exist only in Slack"),
        ),
    ),
))

_CONNECT = GuideSection(id="connect", emoji="🔌", title="Connecting the bot: Slack and Telegram", summary=(
    "The bot hears only the chats it is a member of. Direct messages with it work at once. Into a Slack channel you "
    "add it yourself: an @mention does not add it. In Telegram, only the private chat."), blocks=(
    Paragraph(
        "**The main rule.** The bot does not read the whole of Slack. It sees only the chats it was added to. If the "
        "bot is not among a channel's members, it stays silent, whatever you write there."),
), more=(
    Paragraph(
        "**Who can talk to the bot.** Only a person whose email address is on the access list and who has signed in "
        "to the Cabinet with Google once. There, in Cabinet → Settings → Connections, the row “Telegram, Slack, "
        "phone”, your Slack and Telegram accounts are linked to you, and that is how the bot recognises you. To "
        "anyone else, in Slack and in Telegram alike, the bot only answers (in English) that they need to register "
        "first, with a link to the Cabinet and their own Slack or Telegram ID, the one to give whoever adds them in "
        "the Cabinet. A new person "
        "gets access this way: the administrator adds their email to the list, then they sign in to the Cabinet and "
        "link their Slack or Telegram."),
), parts=(
    _CONNECT_SLACK_DM,
    _CONNECT_SLACK_CHANNELS,
    _CONNECT_SLASH,
    _CONNECT_PRIMARY,
    _CONNECT_TELEGRAM,
    _CONNECT_PROBLEMS,
))

_MEMORY_QUESTIONS = GuideSubsection(id="questions", title="When the bot asks whether a fact is still true", blocks=(
    Paragraph(
        "Facts get old: a phone number changes, a plan is called off. When the bot cannot tell whether an older fact "
        "still holds, it asks you. That way memory stays true without you checking it yourself."),
    Bullets((
        "The bot asks **one question at a time** and quotes the fact.",
        "Answer with one digit, as a reply to its question: **1** yes, still true; **2** no longer; **3** never was; "
        "**4** I don't remember. Your own words in a reply work too.",
        "In Slack you can press a button under the question instead.",
        "The waiting questions are also in Cabinet → Memory, each fact in full with its buttons.",
        "Once a week the bot lists the facts it put aside. To bring one back, tell the bot in chat that it is still "
        "true.",
    )),
))

_MEMORY_ASSISTANTS = GuideSubsection(id="from-assistants", title="Memory from your other AI assistants", blocks=(
    Paragraph(
        "You may talk to other AI assistants too. If you connect them to the bot's memory inbox (a separate connector "
        "that you add yourself), they can send the bot what they learned about you, so you don't have to tell the "
        "same thing twice. Nothing they send becomes memory by itself: you confirm each item."),
    Steps((
        "The assistants send what they learned. Once a day the bot sorts it and keeps only what is worth "
        "remembering.",
        "Each item waits for you in Cabinet → Memory → From your assistants. Fix the wording or the dates if "
        "needed, then press “True” or “Not true”.",
        "About an hour after your last “True”, the confirmed items are added to memory like any other fact.",
    )),
), more=(
    Bullets((
        "An item you leave unanswered for 30 days expires.",
        "Which assistants are connected, how often the bot sorts what they send (every day, every 2 or 3 days, once "
        "a week) and “Revoke”, which cuts an assistant off at once: Cabinet → Settings → Connections → Memory from "
        "assistants.",
    )),
))

_MEMORY_DATA = GuideSubsection(id="your-data", title="A copy of your data", blocks=(
    Paragraph(
        "Your data is yours. You can download a copy of it at any time, and bring your facts back from such a copy."),
    Bullets((
        "In Cabinet → Settings → More → Data & privacy, the button “Download my data” gives one ZIP archive: memory, "
        "conversations, reminders, and the index of your mail and drive. If you set a Memory PIN, the Cabinet asks "
        "for it first. You can also lock the file with a password of your own.",
        "“Restore from archive”, in the same place, brings back memory facts from an archive you downloaded. It "
        "asks what to restore, and memory is restored only if you choose it. It adds back the facts that are "
        "missing, and the facts already in memory stay as they are.",
    )),
))

_MEMORY = GuideSection(id="memory", emoji="🧠", title="How memory works: where things are kept", summary=(
    "The bot has two kinds of memory. **Chat history** is short, and every chat has its own. **Long memory** "
    "(facts about you) is shared by all chats, but it fills only from your own words and only after a few hours. "
    "A wrong fact is fixed in the Cabinet."), blocks=(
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
), more=(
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
), parts=(
    _MEMORY_QUESTIONS,
    _MEMORY_ASSISTANTS,
    _MEMORY_DATA,
))

_CHATS_VOICE = GuideSubsection(id="voice", title="Voice messages", blocks=(
    Paragraph(
        "When typing is awkward, record a voice message in Slack or Telegram. The bot turns it into text and treats "
        "it exactly as if you had written it: it works with everything else, and it goes into memory the same way."),
    Bullets((
        "Tell the bot which languages you speak in Cabinet → Settings → Profile → Voice message languages. You can "
        "pick several, so switching languages in the middle of a sentence is fine.",
        "If the bot cannot make out a recording, it says so rather than guess.",
        "An audio file you upload is different: it stays an attachment, and the bot reads it as a file.",
    )),
))

_CHATS_LANGUAGE = GuideSubsection(id="language", title="Which language the bot answers in", blocks=(
    Paragraph("Two settings decide it, both in Cabinet → Settings → Profile."),
    Bullets((
        "**Interface language** is the language of the Cabinet itself.",
        "**Reply language** is the language of the bot's answers. “As I write” (the default): the bot answers in the "
        "language you wrote in. “Always in …”: the bot always answers in the interface language, whatever language "
        "you write in.",
    )),
))

_CHATS_GEO = GuideSubsection(id="geo", title="Sharing where you are", blocks=(
    Paragraph(
        "Sometimes the answer depends on where you are: the nearest pharmacy, whether you will make it in time. You "
        "can tell the bot your position on purpose. It keeps it in the conversation and can relate to it later "
        "(“if you are still at the gym”)."),
    Bullets((
        "**Slack**, in your direct messages with the bot: send `$geo`. The bot replies with a one-time link that "
        "works for 10 minutes. Open it on your phone or computer, and the page shares your position. `$geo is the "
        "Iron Temple gym still open?` asks the question together with the place.",
        "**Telegram**: send a location pin (the 📎 menu, then Location). The bot notes the point and the nearest "
        "address, and answers if you wrote text with it.",
        "**A call with Lelik** from the browser: press the geo button on the call page.",
        "Your home location does not change because of any of this.",
        "**From the iPhone app**: during a call press “Where am I”, or let the app send your position at the start "
        "of a call (see iPhone app › Calling Lelik).",
    )),
))

_CHATS_CALLS = GuideSubsection(id="calls", title="Calls with Lelik", blocks=(
    Paragraph(
        "Sometimes talking is easier than writing. On a call you talk to Lelik, the bot's voice partner. He knows what "
        "the bot knows about you, your recent chat included, and you can interrupt him as you would a person."),
    Bullets((
        "**By phone**: dial the bot's number from your linked phone (Cabinet → Settings → Connections, the row "
        "“Telegram, Slack, phone”). The bot hangs up and calls you back within seconds. The callback proves it is "
        "you, so there is no PIN.",
        "**From the browser**: the call button on the Cabinet's first screen. No dialing and no callback, and the "
        "sound is clearer. How the call screen opens is set in Cabinet → Settings → Voice → Call modes.",
        "**Language courses**: a lesson has two parts, one in the chat and then a call with Lelik, about ten minutes, "
        "that evening or when it suits you. When you hang up, send the call to the course with one press; the lesson "
        "counts once the bot has read it. One button, “Tutor”, is for every language. If you have two courses or more, "
        "it first asks which lesson; tap the one you want, then tap it again, and the call starts.",
        "**The text of the call**: in the browser and in the iPhone app, the interpreter and the tutor show the words on "
        "the screen. “Hide the text” puts them away and “Show the text” brings them back, with all that was said "
        "meanwhile. In a lesson this lets you understand by ear first.",
        "During the call Lelik checks your memory and quick facts on the web himself. An errand (“remind me…”, "
        "“send me the links”) he hands to the bot and goes on talking; the bot reports the result in chat.",
        "When you hang up, a short note lands in chat if you told Lelik something worth remembering: about your "
        "life, a decision or plan, or a request still open. The note also waits in Cabinet → Memory → From your "
        "assistants, and it becomes memory only once you press “True” on what it got right. A call that was only a "
        "quick question, like the weather, leaves no note.",
        "**From the iPhone app**: one tap, and the call goes on with the screen off (see iPhone app › Calling "
        "Lelik).",
    )),
))

_CHATS = GuideSection(id="chats", emoji="💬", title="Chats: how a chat's history works", summary=(
    "Each chat sees only its own messages, and a Slack thread is not a separate topic. The bot keeps your words "
    "as written and its own old replies only as a retelling. What must live for months goes into a "
    "working file."), blocks=(
    Paragraph(
        "A chat keeps the context of the conversation for the next few days; what must live for months goes into a "
        "workspace file."),
    Paragraph("How history really works:"),
    Bullets((
        "**Each chat has its own history.** A channel or a direct message in Slack, a chat in Telegram: each has "
        "its own feed. The bot in a project chat doesn't see what you talked about in another chat.",
        "**Threads in Slack are not a separate context.** To the bot, a reply in a thread is simply the next "
        "message in the channel's shared feed. If you want a separate topic, start a separate channel, not a "
        "thread.",
        "**Your words are kept as written, the bot's replies are compressed.** The bot sees its last couple of "
        "replies in full, and older ones as a short summary. It no longer remembers the details of a long reply "
        "from a week ago word for word.",
        "**The window slides.** When a chat collects a few dozen messages, the oldest ones move into long-term "
        "memory and disappear from the chat history. What stays in memory is facts about you, not how the project "
        "discussion went.",
        "**An abandoned chat is reset.** The history of a chat nobody has written in for 90 days starts over with "
        "the next message.",
        "**Long-term memory is shared.** Facts about you that the bot extracted in any chat become available in "
        "all chats and in calls a few hours later.",
    )),
), more=(
    Paragraph(
        "A special case is a **chat bound to an agent** (`$agent NAME`): all messages go straight to one "
        "specialist, for example a researcher. What you write in such a chat **does not get into your long-term "
        "memory**. The list of agents is `$agent list`; to unbind the chat, send `$agent off`."),
), parts=(
    _CHATS_VOICE,
    _CHATS_LANGUAGE,
    _CHATS_GEO,
    _CHATS_CALLS,
))

_IPHONE_INSTALL = GuideSubsection(id="install", title="Setting it up for the first time", blocks=(
    Paragraph("You do this once. It takes an invitation, a Google account and an iPhone with iOS 26 or newer."),
    Steps((
        "Ask the administrator for two things: an invitation to the app, and your Google email on the access list. If "
        "you already use the bot, your email is on the list.",
        "Install the free app **TestFlight** from the App Store. Our app is installed through it.",
        "Open the invitation on your iPhone, tap **Accept**, then **Install**.",
        "Open the new app, **Alek**, and tap “Sign in with Google”. Choose the account that is on the access list.",
        "When the iPhone asks, allow Face ID and the microphone. Face ID confirms that it is you before a call. "
        "Without the microphone neither calls nor notes work.",
        "Wait until you see the home screen with Lelik. Now calls and voice notes are ready.",
    )),
    Paragraph(
        "**Open the app once before your first voice note**, with the internet on. This is when the phone gets what it "
        "needs to lock your notes so that only the bot can open them. Until then a recording is refused."),
    Paragraph(
        "**Location is asked later**, the first time a call needs it. Allow it if you want Lelik to know where you "
        "are. Everything else works without it."),
))

_IPHONE_CALLS = GuideSubsection(id="calls", title="Calling Lelik", blocks=(
    Paragraph(
        "The app is the quickest way to call. There is no number to dial, and the call goes on when the screen is off "
        "and the phone is in your pocket."),
    Bullets((
        "**Lelik**: tap him on the home screen. The call starts at once.",
        "**Interpreter** and **Tutor**: two taps, so that an accidental touch does not call. After the first "
        "tap the row says “Tap again to call”. Tap it again within three seconds.",
        "**Tutor, if you have two language courses or more**: the first tap opens the page “Which lesson?” with your "
        "courses. Tap the one you want, then tap it again within three seconds. The call goes to that course.",
        "**From the app's icon**: touch and hold the icon, then choose “Call Lelik”, “Interpreter” or “Tutor”. "
        "The app opens and calls; no second tap is needed. If you have two language courses or more, “Tutor” opens the "
        "page “Which lesson?” first.",
        "**By voice**: ask Siri (see Siri phrases).",
        "**Telling Lelik where you are**: press “Where am I” during the call. On a call with the interpreter or the tutor, "
        "press the button with three dots first.",
        "**Listening without reading**: calls with the interpreter and the tutor show the words on the screen. “Hide the "
        "text”, right under them, puts them away; “Show the text” brings them back, with all that was said meanwhile.",
    )),
    Paragraph("If you have not confirmed with Face ID in the last few minutes, the app asks for it before the call."),
), more=(
    Paragraph("Two settings for these calls are in Cabinet → Settings → Voice:"),
    Bullets((
        "**Send my location to Lelik when a call starts in the app**: Lelik then knows where you are from the first "
        "word. It works for calls with Lelik and with the interpreter, not with the tutor. It is off until you turn it "
        "on, and the app must be allowed to use your location.",
        "**Interpreter languages**: your language and the one to translate into when the app does not know where you "
        "are. When it knows, the language of that country comes first.",
    )),
))

_IPHONE_NOTES = GuideSubsection(id="notes", title="Voice notes", blocks=(
    Paragraph(
        "A thought often comes when your hands are busy: on a walk, in the kitchen. Say it aloud, and the bot keeps it "
        "word for word and comes back to it with you later. You don't have to decide anything while you speak."),
    Bullets((
        "**In the app**: the row “Voice note” on the home screen. The first tap gets it ready and the row says “Tap "
        "again to record”; the second, within three seconds, starts the recording. Lelik grows out of his icon and "
        "writes on a clipboard. This is only an animation, not your words: the text appears later in Cabinet → Inbox.",
        "**Without opening the app**: the Action button, a button in Control Center or on the Lock Screen (see The "
        "Action button), or Siri (see Siri phrases). These start recording at once, even when the phone is locked.",
    )),
    Paragraph("How a recording goes:"),
    Steps((
        "Wait for the starting sound, then speak. A short tick every 10 seconds means the phone is still recording.",
        "When you have finished, just stop talking: after about 10 seconds of silence the recording ends by itself. To "
        "end it sooner, press “Stop recording” in the app, “Stop” on the Lock Screen, or the same Action button again.",
        "The closing sound means the note is kept. The phone sends it by itself.",
    )),
    Paragraph(
        "**Where the note goes.** When the phone has sent it, its text appears in Cabinet → Inbox. Once a day, in the "
        "morning unless you change it, the bot goes through the new notes with you in the main chat. For each one it "
        "proposes what to do: a reminder, something for a project, a fact to remember, or nothing. It does nothing "
        "until you answer."),
), more=(
    Paragraph("Good to know:"),
    Bullets((
        "One note is up to 5 minutes long. Then the recording ends by itself, and the note is kept.",
        "If you say nothing for the first 10 seconds, nothing is kept, and you hear a different sound.",
        "An incoming call ends the recording. What you said before it is kept. During a call you cannot record a note.",
        "**Without the internet** you can still open the app and record. The notes wait on the phone and go out by "
        "themselves later. Up to 100 notes can wait, or about 35 if each one is 5 minutes long. Calls need the internet: "
        "instead of the interpreter and the tutor you see “No connection. Try again”. The rows come back by themselves "
        "when the connection does; the app may ask for Face ID.",
        "A note cannot be played on the phone: it is locked so that only the bot can open it.",
        "Don't want to wait for the morning? Send `$inbox` in the main chat, or press “Process now” in Cabinet → "
        "Inbox.",
        "When the bot goes through the notes is set in Cabinet → Settings, in the “Voice notes” row of the “Inbox” group.",
        "If you set a Memory PIN, the Cabinet asks for it before showing the Inbox.",
    )),
))

_IPHONE_ACTION_BUTTON = GuideSubsection(id="action-button", title="The Action button", blocks=(
    Paragraph(
        "The Action button is the small button on the side of the iPhone, above the volume buttons. Give it to voice "
        "notes, and you can record without unlocking the phone or looking at it. Not every iPhone has this button; if "
        "yours does not, use Control Center or the Lock Screen below."),
    Steps((
        "Open the iPhone's **Settings** → **Action Button**.",
        "Swipe sideways to **Controls**.",
        "Tap the button under the picture and find **Capture**, the control of the app Alek.",
        "Try it: press and hold the Action button. You hear the starting sound. Speak, then press and hold it again to "
        "stop.",
    )),
    Paragraph("The same **Capture** control can also be placed here:"),
    Bullets((
        "**Control Center**: swipe down from the top right corner, tap **+** at the top left, then **Add a Control**, "
        "and choose **Capture**.",
        "**Lock Screen**: touch and hold the Lock Screen, tap **Customize**, then **Lock Screen**. Remove the "
        "flashlight or the camera with the minus sign, tap the plus sign, choose **Capture**, then **Done**.",
    )),
))

_IPHONE_SIRI = GuideSubsection(id="siri", title="Siri phrases", blocks=(
    Paragraph(
        "With Siri you need no hands at all. Call Siri as usual and say a phrase: first the beginning, then any one of "
        "the endings. For example: “Ask Alek to write this down”."),
    Paragraph(
        "The phrases work in the language Siri is set to: the iPhone's **Settings** → **Siri** → **Language**. There "
        "are no phrases in Ukrainian."),
    Paragraph("To record a voice note (works on a locked phone too):"),
    Table(
        headers=("Siri's language", "Beginning", "Any one ending"),
        rows=(
            ("English", "Ask Alek",
             "to write this down; to write it down; to take this down; to jot this down; to note this down; to capture; "
             "to capture this; to remember; to remember this"),
            ("Russian", "Попроси Алека", "записать; записать это; запомнить; запомнить это"),
            ("French", "Demande à Alek", "de noter ça; de retenir ça; d'écrire ça; de prendre note"),
            ("Spanish", "Pídele a Alek", "que lo apunte; que lo anote; que lo recuerde; que tome nota"),
        ),
    ),
    Paragraph("To call Lelik (the app opens, and Face ID confirms that it is you):"),
    Table(
        headers=("Siri's language", "Beginning", "Any one ending"),
        rows=(
            ("English", "Ask Alek",
             "to pick up; to hop on; to chat; for a chat; for a quick chat; to talk; to talk to me; for a catch-up"),
            ("Russian", "Попроси Алека", "поговорить; поболтать; выйти на связь"),
            ("French", "Demande à Alek", "de discuter; de parler; de faire un point; de papoter"),
            ("Spanish", "Pídele a Alek", "que hablemos; que charlemos; una charla; ponernos al día"),
        ),
    ),
    Paragraph(
        "For a note, say only the phrase, wait for the starting sound, and then say your thought. The interpreter and "
        "the tutor have no phrases of their own: start them from the app or its icon."),
))

_IPHONE_PROBLEMS = GuideSubsection(id="problems", title="If something is wrong", blocks=(
    Table(
        headers=("Signal", "What to do"),
        rows=(
            ("Siri says the app has no such commands, or **Capture** has vanished from the Action button, after the "
             "update to iOS 27.3", "The new Siri does not see the app's commands. Go back to the classic Siri: the "
             "steps are below"),
            ("Siri offers the Notes app, or asks which app to use", "Say “Ask Alek to write it down”"),
            ("“Could not sign in, try again”", "Check that you chose the Google account that is on the access list. If "
             "you did, check the internet, then ask the administrator"),
            ("“Microphone blocked”", "The iPhone's **Settings** → **Privacy & Security** → **Microphone**: turn on Alek"),
        ),
    ),
    Paragraph("How to go back to the classic Siri. This brings the commands back:"),
    Steps((
        "Open the iPhone's **Settings** → **Siri**.",
        "Tap **Turn Off Siri** and confirm.",
        "Tap **Turn On Siri**, then **Use Siri Classic**.",
        "Try a phrase. If the Action button was empty, choose **Capture** for it again.",
    )),
    Paragraph("When a note cannot be recorded, the phone shows the reason. On a locked phone it stays only for a few "
              "seconds:"),
    Table(
        headers=("What the phone says", "What to do"),
        rows=(
            ("“Not recorded: open the app once to set up notes”",
             "Open Alek with the internet on, sign in, and wait until you see the home screen. Then record again"),
            ("“Not recorded: unlock the phone once after a restart”",
             "Unlock the phone once. After that you can record on a locked phone again"),
            ("“Not recorded: the microphone is blocked”",
             "The iPhone's **Settings** → **Privacy & Security** → **Microphone**: turn on Alek"),
            ("“Not recorded: a call is in progress”", "Finish the call, then record. Any call counts, not only one with "
             "Lelik"),
            ("“Not recorded: too many notes are waiting to be sent”",
             "Connect to the internet, open Alek and let the notes go out. If the home screen says “Notes not sent”, "
             "see below: those notes take up room too"),
        ),
    ),
    Paragraph("A line at the top of the app's home screen appears only when a note has not gone out yet:"),
    Table(
        headers=("The line in the app", "What to do"),
        rows=(
            ("“Notes waiting: 3”, sometimes with “offline”",
             "Nothing is lost. The notes go out by themselves when there is internet. Opening the app helps"),
            ("“Notes are waiting: sign in needed”",
             "Open the app and confirm with Face ID; if it asks, sign in with Google. The notes then go out by "
             "themselves. If the line stays, ask the administrator"),
            ("“Notes not sent: 1”",
             "The bot could not accept these notes, and the phone will not try again. Tap the line, then “Send report”: "
             "it sends a technical record of what happened, without your words. “Delete” removes all such notes for "
             "good"),
        ),
    ),
))

_IPHONE = GuideSection(id="iphone", emoji="📱", title="iPhone app: calls and voice notes", summary=(
    "The app **Alek** does two things: it calls Lelik in one tap, and it records your thought for the bot, even on a "
    "locked phone. Set it up once and open it before your first note. If Siri or the Action button stops working, see "
    "If something is wrong."), blocks=(
    Paragraph(
        "The app is for the moments when typing is awkward. There are two such moments, and it has a tool for each:"),
    Bullets((
        "**You want to talk.** Call Lelik in one tap and speak as on an ordinary call.",
        "**A thought came, and you don't want to lose it.** Record it in a few seconds, without unlocking the phone. The "
        "bot comes back to it later.",
    )),
), parts=(
    _IPHONE_INSTALL,
    _IPHONE_CALLS,
    _IPHONE_NOTES,
    _IPHONE_ACTION_BUTTON,
    _IPHONE_SIRI,
    _IPHONE_PROBLEMS,
))

_PROJECTS_RULE = (
    Paragraph(
        "**There is one way to change something in a project: say it in words in the project's channel.** The bot "
        "will send a proposal with a button. Until you press it, nothing changes. The `$project` commands themselves "
        "are needed only for a few things: to create, bind, unbind and look, to add a module, to save a draft and to set "
        "the mode."),
)

_PROJECTS_MANAGER = GuideSubsection(id="manager", title="How a project works: the bot is its manager", blocks=(
    Paragraph(
        "In a project the bot does more than answer: it is the project's manager and leads the work according to the "
        "project's settings. You are its client: you say what you want and you decide. You are also the main doer: "
        "most of the steps are yours."),
    Bullets((
        "It works out what you want and breaks the work into steps.",
        "It plans, keeps track of where things stand and reminds you. For what stays open it sets its own reminders.",
        "It has its own view: it names risks when it sees them and proposes changes to the plan, with its reason.",
        "It does not simply agree, or pass on what a specialist or a worker brings back: it weighs it against the "
        "goal and tells you what it means for the project.",
    )),
), more=(
    Paragraph(
        "**What it decides, and what it asks you.** Its own work is its to decide: searches, its notes and records, "
        "which specialist or worker to ask. What changes what you get or what you must do (the result, the dates, "
        "your time or money) comes to you as its proposal, with the reason. Anything done in your name, such as "
        "sending an email, booking or filing something, waits for your “yes”, and so does deleting or cancelling "
        "anything of yours."),
    Paragraph(
        "**What it leads by.** The project's settings: the type (the shape of the work), the mode (how the work is "
        "run now), the modules (the extra records it keeps) and the model; the first three are explained below. And "
        "your own words for this project: the brief (what the project is for and when it is done) and your rules."),
    Paragraph(
        "**By default** the bot leads the way it is built to for that type and mode. It also has built-in guidance "
        "for common situations in project work: new work arriving, a question about where things stand, a result "
        "coming back from a specialist or a worker, the first message after a summing-up."),
    Paragraph("**You can shape how it leads**, in words in the project's channel:"),
    Bullets((
        "your rules for this project: “add a rule: ask about the budget first”. Where your rules differ from the "
        "bot's usual behaviour, the rules win;",
        "the brief: “write this into the brief”;",
        "the mode: “let's switch this to shaping”;",
        "the model: “suggest a stronger model and tell me what it costs”.",
    )),
    Paragraph(
        "Each of these comes back as a draft or a proposal with a button, and nothing changes until you press it."),
    Paragraph(
        "**Your skills work here too.** In a project the same bot answers, with your skills, its tools and its "
        "specialists. Where a skill and the project pull different ways, the project comes first: your rules for it, "
        "then the way the bot leads projects. A skill or a fact you add in another chat reaches the project after its "
        "next summing-up (see Why you need a project)."),
    Paragraph(
        "What it does from the first conversation on: see What to tell the bot › What the bot does as the project's "
        "lead."),
))

_PROJECTS_WHY = GuideSubsection(id="why", title="Why you need a project", blocks=(
    Paragraph(
        "An ordinary chat is a short memory. The bot sees the last few dozen messages, remembers its own old replies "
        "only as a retelling, and what has left the window turns into short facts about you. For “what's the weather "
        "tomorrow” that is enough. For work that takes weeks it is not: plans, decisions, explanations and materials "
        "get lost along the way."),
    Paragraph(
        "A project is a separate Slack channel for one long piece of work. For example: putting up a shed in the "
        "garden, getting ready for an exam, running a community garden with the neighbours. In this channel:"),
    Bullets((
        "**nothing is cut** while you work: the bot sees the whole conversation and everything it has done;",
        "**after a pause the bot sums things up by itself** and writes them into the project's files. The next "
        "conversation starts where you stopped;",
        "**the bot leads the work**, not only answers: it knows what comes next and suggests concrete steps;",
        "**nothing goes into the shared memory about you.** Everything said in the channel stays in the project.",
    )),
), more=(
    Paragraph(
        "When you don't need a project: a one-off question, a short task for one evening, small talk. An ordinary "
        "chat is enough for that."),
    Paragraph(
        "**What a project's channel does not do.** There the bot does not search your personal memory for every "
        "message and does not see your list of reminders: both belong to the main chat, and in a project they would "
        "only cost money and pull the conversation away from the work. What the main chat learns about you (a new "
        "fact, a standing wish, a new skill, where you are) reaches the project after its next summing-up; until then "
        "the project works with what it knew when its conversation began. The same holds for what you delete from "
        "your memory: it leaves the project at its next summing-up."),
))

_PROJECTS_STORAGE = GuideSubsection(id="storage", title="Where things are kept and how long they live", blocks=(
    Table(
        headers=("Where", "What is there", "How long it lives", "Who writes"),
        rows=(
            ("The project's channel in Slack", "The whole current conversation",
             "Until the next summing-up, then it goes to the archive", "You, the bot and the people you invited"),
            ("“Where we are now” (the file `state.md`)",
             "The brief, the current focus, decisions, open questions, the next step, milestones or checks",
             "As long as the project lives; updated at every summing-up",
             "Only the summing-up (neither the bot itself nor you write there by hand)"),
            ("The log (`log.md`)", "What was decided, measured or changed, with dates and reasons", "Forever",
             "Only the summing-up"),
            ("Notes (`notes/` in a goal, `topics/` in an area)",
             "What is already understood on each topic, with the date and the source",
             "Forever; old notes are not erased, a correction is written next to them", "The bot, as the work goes on"),
            ("Materials (`materials/`, `files/`, the list `materials.md`)",
             "Texts, files, links to the drive and to pages, with a note “what it is for”", "Forever",
             "The bot, when you ask it to save"),
            ("Your rules (`rules.md`) and the brief", "How you want this project run; what counts as “done”",
             "Until you change them", "Only you, with the “Save” button"),
            ("The conversation archive (`archive/`)", "Every past conversation word for word, by month", "Forever",
             "The summing-up"),
            ("Where a subproject stands (`subprojects/s1.md`, `s2.md`…)",
             "One part of the project: its brief, its focus, its next step", "As long as the project lives; updated "
             "at every summing-up", "Only the summing-up"),
            ("Closed subprojects (`subprojects/closed.md`)",
             "Every closed part with what was done, what came of it and how it ended", "Forever",
             "Only the summing-up"),
        ),
    ),
    Paragraph(
        "All of this lies in the bot's working files, in the folder `projects/NAME/`. The bot can open these files "
        "from the main chat too, if you ask: “open the garden-shed project, what about the next step?”. A project's "
        "channel works only with its own files; anything else it needs, you hand over to it (see Handing something "
        "to a project from another chat)."),
), more=(
    Paragraph(
        "To add something to a project from another chat, hand it over instead: the project takes it up in its own "
        "channel (see Handing something to a project from another chat)."),
    Paragraph(
        "**Summing up** (inside the system it is called the fold) is when the bot rereads the whole conversation and "
        "updates the project's files. The conversation itself goes to the archive in full, and in the channel the "
        "work goes on, short and in context. This happens by itself:"),
    Bullets((
        "when you are silent in the channel for about two hours;",
        "when you send `$new` in the project's channel;",
        "when the channel is unbound from the project;",
        "when the conversation gets too long.",
    )),
    Paragraph(
        "If everything went fine, the bot writes nothing. It tells you only about what did not fix itself."),
))

_PROJECTS_TYPES = GuideSubsection(id="types", title="Types of project", blocks=(
    Paragraph("The type is chosen by the shape of the work, not by its topic."),
    Table(
        headers=("Type", "What for", "What the bot keeps there", "Example"),
        rows=(
            ("**Goal** (`goal`)", "Work toward a result that has an end",
             "The “done” criterion, milestones with deadlines, the pace, risks, what we are waiting for from others, "
             "ideas put aside, lessons",
             "A shed in the garden: dry, standing and locking by June"),
            ("**Area** (`area`)", "Something you keep up with no end, or a subject you want to understand",
             "The standard (what “in order” means), regular checks with their period, notes by topic, ideas, goals "
             "that grew out of it",
             "The community garden with Kim and Jordan: the season plan, the north bed, roses in March"),
            ("**Language course** (`learning`)", "A language you want to learn to speak",
             "What you can already say, your words and their reviews, the plan of the lessons; the bot leads and teaches. "
             "Each lesson has a part in the chat and a call with Lelik",
             "Order a coffee and ask the way on the next trip"),
        ),
    ),
    Paragraph(
        "If work with an end appears inside an area (for example, “rebuild the north bed by spring”), the bot will "
        "suggest making it a separate goal, or a subproject of the area when the work needs the area's files and "
        "history (see Subprojects)."),
))

_PROJECTS_MODES = GuideSubsection(id="modes", title="Modes: how the work is run now", blocks=(
    Paragraph(
        "A goal or an area also has a mode: how its work is run right now. The bot leads the work the way the mode "
        "calls for. In one mode it plans milestones and dates and tracks the steps; in another it first helps you "
        "work out what you want and plans no dates yet. So a mode the work has outgrown leads it the wrong way."),
    ModeGrid(
        title="The four modes of a goal",
        rows=("The result is clear", "The result is not clear yet"),
        columns=("The way is clear", "The way is not clear yet"),
        cells=(
            ModeCell(mode="goal-dispatcher", title="Dates and steps",
                     text="The bot plans milestones and dates and tracks the steps."),
            ModeCell(mode="goal-engineer", title="Finding the way",
                     text="The result can be checked; the way to it is not found yet."),
            ModeCell(mode="goal-shaping", title="Working out what you want",
                     text="The bot plans no dates yet: it lays out options."),
            ModeCell(mode="goal-mapping", title="Exploring both",
                     text="Neither the result nor the way to it is clear yet."),
        ),
        note=(
            "An area has two modes of its own: `area-standard`, when you keep a standard with regular checks, and "
            "`area-topic`, when you follow a topic with no standard to keep."),
    ),
), more=(
    Table(
        headers=("Mode", "When it fits"),
        rows=(
            ("`goal-dispatcher`", "The result can be checked, and the way to it is clear"),
            ("`goal-engineer`", "The result can be checked, but the way to it is not found yet"),
            ("`goal-shaping`", "The way to work is clear, but the result still has to be shaped: you can't yet say "
                               "what “done” will look like"),
            ("`goal-mapping`", "Neither is clear yet: not the result, not the way to it"),
            ("`area-standard`", "You keep a standard, with regular checks"),
            ("`area-topic`", "You follow a topic, with no standard to keep"),
        ),
    ),
    Paragraph(
        "For example: the shed, with the permit in hand and a dry shed that locks by June, is `goal-dispatcher`. The "
        "community garden, kept in order all season with regular checks, is `area-standard`. A kitchen garden on "
        "about 40 m² of lawn, where three options are still open (raised beds, strips along the south fence, or two "
        "beds and a strawberry tub), is `goal-shaping`: there the bot plans no dates, it lays out the options and "
        "what each would mean."),
    Paragraph(
        "**How the mode is chosen.** When you create a project by talking, the bot proposes the mode together with "
        "the rest, with its “why”. By command you type the mode in place of the type: `$project garden-shed "
        "goal-dispatcher` (the mode's name starts with its type). When you can't yet say what the finished result "
        "looks like, the bot starts a goal in `goal-shaping`; when it is not clear whether you keep a standard in an "
        "area, it starts it in `area-topic`."),
    Paragraph(
        "**How the mode changes.** When the work shows that the mode no longer fits, the bot proposes another one, "
        "with the reason and a “Set mode” button. You can also ask in words (“let's switch this to shaping”) or send "
        "`$project mode MODE` in the project's channel. Your press or your command is the confirmation. Nothing else "
        "changes: the files, the channel and the conversation stay as they are."),
    Paragraph(
        "A project created before modes existed shows “none yet” in `$project` until you set one. Every change is "
        "kept: the project remembers which modes it has been in, and the next summing-up writes a line about each "
        "change into the log."),
))

_PROJECTS_MODULES = GuideSubsection(id="modules", title="Modules: what you can add to any type", blocks=(
    Paragraph("A module is one more kind of record the project keeps between conversations."),
    Table(
        headers=("Module", "What for", "When to ask for it"),
        rows=(
            ("**Catalogue** (`catalogue`)",
             "One line for each named thing of one kind: people, places, sources, terms. Each record has its own "
             "number, other names and the fields you chose",
             "The same people or things come up again and again, and the bot gets confused about who is who"),
            ("**Learning** (`learning`)",
             "What needs to be remembered (the bot runs the reviews itself and sets the dates) and mistakes you want "
             "to stop making",
             "The work has material to learn by heart, or the same mistakes keep coming back"),
        ),
    ),
), more=(
    Paragraph(
        "Every new project already has a catalogue of materials: what each one is, where it lies, what it is for. "
        "That way you won't have to bring the same file twice."),
    Paragraph(
        "The bot will notice by itself when the work needs a module and will suggest it once. If you stay silent, "
        "that is an answer too, and it won't suggest it again."),
))

_PROJECTS_SUBPROJECTS = GuideSubsection(id="subprojects", title="Subprojects: a part of the work led its own way", blocks=(
    Paragraph(
        "Sometimes work of another kind appears inside a project. It needs the project's channel, files, rules and "
        "history, but it has to be led differently. For example, inside the garden-shed goal: a rain tank beside the "
        "shed, up to 300 L and removable. Such a piece is a subproject: a part of the project with its own type, "
        "mode, brief and state. All parts are led in the project's own channel, in the same conversation."),
), more=(
    Bullets((
        "**The bot proposes, your press decides.** When work of another kind arrives, the bot does it, says it is a "
        "different kind of task and proposes a subproject with an “Open subproject” button. You can also ask "
        "yourself: “make the rain tank a subproject”. If you say no, the bot remembers it and does not propose it "
        "again.",
        "The bot can also propose to restructure the parts (open, close or regroup them, move items between them; "
        "the “Restructure” button) and to close a part with a short summary: what was done, what came of it and how "
        "it ended (the “Close subproject” button).",
        "A new part's file, and the items moved into it, appear at the project's next summing-up; until then they "
        "stay where they were.",
        "Up to five parts are open at once, and a part has no parts of its own.",
        "`$project` lists the open parts with their ids: S1, S2 and so on. `$project subprojects` lists every part, "
        "the closed ones with their summaries, and what waits for the next summing-up. `$project mode S1 MODE` runs "
        "part S1 in another mode.",
        "Closing the project closes its open parts too, each with its own summary.",
    )),
))

_PROJECTS_BEFORE = GuideSubsection(id="before", title="Before the first project: once", blocks=(
    Steps((
        "Choose the main chat where reminders, morning summaries and alerts will arrive. Usually it is your direct "
        "messages with the bot. Send `$primary` there. Without it a project won't be created: other people can come "
        "into a project's channel, and your personal notifications must not land there.",
        "Projects live only in Slack. There are none in Telegram.",
    )),
))

_PROJECTS_BY_TALKING = GuideSubsection(id="by-talking", title="By talking (the simplest way)", blocks=(
    Steps((
        "Create a new **private** channel in Slack for this work. Not a public one, not one shared with another "
        "organisation, and not a group conversation.",
        "Invite the bot there (see Connecting the bot › Slack channels).",
        "Write in your own words what the work is: “by June I want to put up a dry shed in the garden that locks; "
        "I already have the permit”.",
        "The bot will send the whole proposal: a short name, the type and its mode, the modules, the brief and the "
        "model with its price. Each point will come with a “why”.",
        "If something is not right, say so: “call it garden-shed”, “no modules needed”, “take a cheaper model”. The "
        "bot will send a new proposal.",
        "Press “Create project here”. From this moment the channel is the project's workroom.",
    )),
    Paragraph(
        "You can also do it in the main chat: “I want to start a project about the shed”. Then the bot will offer "
        "“Create without a channel”. You create the channel yourself later and say in it: “this channel is for the "
        "shed project”."),
))

_PROJECTS_BY_COMMAND = GuideSubsection(id="by-command", title="By command (if you know what you want)", blocks=(
    Paragraph("In a new private channel the bot is invited to:"),
    Bullets((
        "`$project garden-shed goal-dispatcher`: a goal whose result and way are both clear;",
        "`$project community-garden area-standard`: an area kept to a standard;",
        "`$project community-garden area-standard catalogue:kind=people,fields=role,contact`: such an area with a "
        "catalogue of people right away.",
    )),
), more=(
    Paragraph(
        "The word after the name is the mode, and the mode names the type: `goal-…` or `area-…` (see Modes). A bare "
        "`goal` or `area` is not enough: the bot answers with the list of modes."),
    Paragraph(
        "A project's name is written in small Latin letters, digits and hyphens, up to 64 characters. It is the "
        "folder's name, and it never changes. But the title in your own words (“Shed in the garden”) and the other "
        "names can be changed at any time: “call this project ‘Tool shed’”."),
    Paragraph("A project also has a one-sentence description that tells it apart in the list of your projects; to "
              "change it, tell the bot: “describe this project as ‘a dry garden shed, standing and locking by June’”."),
    Paragraph(
        "If the channel already had messages before the project, they will go into your ordinary memory, as from any "
        "chat. Everything you write after the binding stays in the project."),
))

_PROJECTS_LEAD = GuideSubsection(id="lead", title="What the bot does as the project's lead", blocks=(
    Paragraph("You come with an intention, not with a plan. The plan is the bot's job."),
), more=(
    Paragraph(
        "**The first conversation.** The bot will suggest how to set up the work itself and will ask only what you "
        "alone know. Usually in this order:"),
    Bullets((
        "the result in one sentence, and what is not part of it;",
        "a “done” criterion that can be checked (an area has a standard instead: what “in order” means);",
        "where you are now: the starting measurement;",
        "how much time, money and people you have;",
        "milestones with deadlines (an area has regular checks), the weekly cycle and the day of the weekly review;",
        "the two or three most likely obstacles and what to do about each;",
        "the first concrete step and when you will take it.",
    )),
    Paragraph(
        "The bot asks one question at a time and suggests options itself, and you correct them. If you want to get "
        "straight to work, say so: the bot will follow you and finish the setup along the way."),
    Paragraph(
        "**The frame comes first.** The result, the “done” criterion and who has the final say are settled before "
        "anything else, and the bot drafts them into the brief. Milestones, dates and the review day come only after "
        "you accept that frame, by saving the brief or by a plain “yes”. In `goal-shaping` and `goal-mapping` the "
        "result is not clear yet, so the bot plans no dates at all: it lays out options for you to react to, and once "
        "the result is clear it proposes the mode that now fits."),
    Paragraph("**After that, every time.**"),
    Bullets((
        "It starts from where you stopped, not with a retelling.",
        "It keeps the work within the week's goal.",
        "If the pace won't make the deadline, it says so in advance and gives three ways out: cut the scope, move "
        "the deadline or add time. You choose.",
        "It writes down who took on what and when to check it.",
        "It ends every piece of work with an agreed next step.",
        "Once a week it holds a review. At each milestone it suggests a short look back: what helped, what got in "
        "the way, what to change.",
    )),
    Paragraph(
        "**Decisions are written down only on your word.** When something is decided, the bot will say it in one "
        "sentence so you can answer “yes”. A suggestion of its own that you did not answer stays a suggestion."),
    Paragraph(
        "**What stays open is the bot's to carry.** When something cannot be finished now, the bot sets itself a "
        "reminder in the project, so the item comes back on its date instead of waiting for you to ask."),
    Paragraph(
        "**It remembers why it asked.** When the bot asks you something and waits, or starts a piece of work whose "
        "result comes back later (a helper's task, a long research), it writes itself a short note: who has to "
        "answer, what it asked and what it meant to do with the answer. So your “yes” days later still finds its "
        "question, even after a summing-up. The summing-up reads these notes against the conversation and closes "
        "the ones that were answered or are no longer needed."),
    Paragraph(
        "**An unrelated question in the project's channel** (“what's the weather in Porto?”) the bot simply handles "
        "and does not write into the project."),
    Paragraph(
        "**A reminder from the project's channel** about this work fires in the project's channel and continues its "
        "conversation. For example: “every Sunday at 10 hold a project review with me”. Other reminders arrive in the "
        "main chat."),
))

_PROJECTS_FROM_OTHER_CHATS = GuideSubsection(id="from-other-chats", title="Handing something to a project from another chat", blocks=(
    Paragraph(
        "Something for a project often comes up elsewhere: in the main chat, on a call. Hand it to the project. It "
        "waits in the project's inbox, a short list of what was handed over, and the project takes it up the next "
        "time you write in its channel. That way the project's own conversation hears of it, and the summing-up "
        "records it."),
    Steps((
        "In the main chat, or on a call with the bot, say: “pass this to the garden-shed project: Peter can fit the "
        "lock on 6 February”. Name the project by any of its names; if the words fit no project exactly, the bot "
        "asks which one you mean.",
        "The bot confirms in one line that the item is waiting. Nothing in the project changes yet, and nothing is "
        "posted in its channel.",
        "`$project` in the project's channel shows how many new items wait.",
        "With your next message in the project's channel, the bot says briefly what came and deals with it. If many "
        "have piled up, it takes a few at a time, and the rest come with your next message.",
    )),
), more=(
    Paragraph("What is important to know:"),
    Bullets((
        "it works from the main chat (Telegram too, if it is your main chat), from a call, and from another "
        "project's channel, where you name the project exactly;",
        "your own words go over as your request: the project carries it out and says what was done. What the bot "
        "adds on its own judgement, or hands over on its own because the project's work needs it, goes over as its "
        "suggestion, and the project asks you before acting on it;",
        "a working file of the bot's goes over as a copy kept in the project's folder; a drive or chat file goes as "
        "its link, and if the link has expired by then, the bot says the file is no longer available;",
        "changed your mind before you got to the project? Say in the same chat: “don't pass that to the garden-shed "
        "project after all”;",
        "a project without a channel keeps the items until it has one again. A closed project takes nothing, and "
        "closing a project clears what was waiting;",
        "the bot in the main chat and on a call sees the list of your open projects with their one-sentence "
        "descriptions, so it knows which project you mean.",
    )),
))

_PROJECTS_BRIEF = GuideSubsection(id="brief", title="The brief and the rules: the “Save” button", blocks=(
    Paragraph(
        "The **brief** (in an area it is called the “Standard”) is what the bot checks every next conversation "
        "against: the result, the “done” criterion, the starting point, the resources. The **rules** (`rules.md`) "
        "are your own lines for this project: “answer briefly”, “prices always with delivery”. Where the rules "
        "differ from the bot's usual behaviour, the rules win."),
    Paragraph("The bot never writes them itself, it only sends a draft:"),
    Steps((
        "Say: “fix the brief: the deadline is the end of June” or “add a rule: ask about the budget first”. The bot "
        "can also suggest a draft itself when something like that was settled in the conversation. The summing-up "
        "sometimes suggests a draft too.",
        "The channel receives a file with the full new text, a “why” line and the command `$project save CODE` with "
        "the “Save” button.",
        "Read the file. The bot will follow it word for word.",
        "Press “Save” or paste the command. The new text applies from your next message.",
    )),
), more=(
    Paragraph("What is important to know:"),
    Bullets((
        "a draft lives for a week;",
        "if the text changed after the draft was made, the save will be refused. Ask for a new draft;",
        "the brief is up to 4000 characters, the rules up to 8000;",
        "everyone in the channel sees the draft, but only you can save it.",
    )),
))

_PROJECTS_MODEL = GuideSubsection(id="model", title="The model and what it costs", blocks=(
    Paragraph(
        "A project has one model for its whole life. When it is created by talking, the bot names the model in the "
        "proposal together with its price. When it is created by command, it takes the setting your main bot has at "
        "that moment. Unlike an ordinary chat, a project does not jump between models depending on how hard the "
        "question is. That is why the answers are predictable, and the price depends on your choice."),
), more=(
    Paragraph(
        "To change the model, say in the channel “suggest a stronger model” or “let's go cheaper”. The proposal "
        "will have:"),
    Bullets((
        "**the price class**: low, medium, high or very high;",
        "how many times more or less expensive this is than your usual setting;",
        "what you gain and what you lose;",
        "**a one-time surcharge**: the first message on the new model rereads the whole conversation from scratch, "
        "so it costs more than usual.",
    )),
    Paragraph(
        "There are two buttons. “Switch” switches from the next message. “Switch and start fresh” appears when the "
        "conversation is long: the bot first sums up into the files and then switches. That way the new model reads "
        "short files, not the whole conversation. In the first reply after the switch the bot will say which model "
        "it now works on."),
    Paragraph(
        "About the price in general: every reply of the bot rereads the whole current conversation of the project. "
        "The longer the conversation, the more each reply costs. `$new` sums up and makes the conversation short "
        "again."),
))

_PROJECTS_STATUS = GuideSubsection(id="status", title="Status: where we are now", blocks=(
    Bullets((
        "`$project` in the project's channel shows which project it is, its type and modules, where the files are "
        "and which model it works on.",
        "Below that `$project` shows the mode (or “none yet”), the open subprojects with their ids, what the project "
        "has spent (in the last 7 days and since counting began, split into its replies, keeping its conversation "
        "ready between messages, and summing-ups) and, when there are any, how many items handed over from other "
        "chats wait. You can also ask the bot in words what a project costs, in its channel or in the main chat.",
        "`$project list` **in the main chat**: all your projects with their channels, the closed ones separately "
        "(with the date and the outcome), and also the available types and modules. In other chats this command does "
        "not answer, because it shows the names of all your projects, and other people could read them.",
        "Ask about the content in words in the project's channel: “where did we stop?”, “what's next?”, “what have "
        "you planned for the project?”, “what's urgent this week?”.",
    )),
))

_PROJECTS_COMMANDS = GuideSubsection(id="commands", title="All the commands", blocks=(
    Paragraph(
        "A command is a separate message that starts with `$`. Only you can send it; the bot can only tell you "
        "which one."),
    Table(
        headers=("Command", "Where", "What it does"),
        rows=(
            ("`$primary`", "In the main chat",
             "Makes this chat the main one: reminders and notifications arrive there. Needed before the first project"),
            ("`$project NAME MODE`", "In a new private channel",
             "Creates a project and makes the channel its workroom. MODE names the type and how the work is run: "
             "`goal-dispatcher`, `goal-engineer`, `goal-shaping`, `goal-mapping`, `area-standard` or `area-topic`"),
            ("`$project NAME MODE MODULE …`", "In the same place", "The same, with modules right away"),
            ("`$project NAME`", "In any suitable channel",
             "Binds to the channel a project you already have. If it was in another channel, moves it here; the "
             "conversation continues"),
            ("`$project add MODULE`", "In the project's channel",
             "Adds a module: `learning` or `catalogue:kind=people,fields=role,contact`"),
            ("`$project mode MODE`", "In the project's channel",
             "Runs the project in another mode of its type from now on; nothing else changes"),
            ("`$project mode S1 MODE`", "In the project's channel", "The same for subproject S1"),
            ("`$project subprojects`", "In the project's channel",
             "Every subproject, the closed ones with their summaries, and what waits for the next summing-up"),
            ("`$project`", "Anywhere in Slack",
             "Which project is in this channel, on which model, where the files are; in the project's channel also "
             "its mode, open subprojects, spending and the items waiting from other chats"),
            ("`$project list`", "Only in the main chat", "All the projects, types and modules"),
            ("`$project off`", "In the project's channel",
             "The channel becomes an ordinary chat again. The project and its files stay"),
            ("`$project save CODE`", "Anywhere",
             "Saves a draft (the brief, the rules, a proposal) when the button cannot be pressed"),
            ("`$project help`", "In any chat, Telegram too",
             "The short list of the `$project` commands and a link to this section"),
            ("`$new`", "In the project's channel", "Sum up now and start the conversation short"),
            ("`$help`", "Anywhere", "All the bot's commands as a file"),
        ),
    ),
), more=(
    Paragraph(
        "**Not** done by command, only in words: removing a module, changing the model, the brief or the rules, "
        "renaming, closing or reopening a project. To `$project model`, `$project brief` or `$project rules` the bot "
        "will answer that this is not a command and will ask you to say it in words."),
    Paragraph(
        "The mode changes both ways: by the bot's proposal or by `$project mode`. Subprojects are opened, regrouped "
        "and closed only in words, with the bot's button."),
))

_PROJECTS_FINISH = GuideSubsection(id="finish", title="How to finish", blocks=(
    Table(
        headers=("What you want", "What to do", "What happens"),
        rows=(
            ("Free the channel and keep the project",
             "`$project off` or “make this channel an ordinary one” (the “Unbind” button)",
             "The conversation is saved into the project's files, the channel becomes ordinary. To bring it back: "
             "`$project NAME` in any channel"),
            ("Move it to another channel", "`$project NAME` in the new channel",
             "The old channel becomes ordinary, the conversation continues in the new one"),
            ("Put it on pause", "“we're putting the project on pause”",
             "The bot marks the pause. For a goal it is “paused”, for an area “dormant”. Nothing is closed"),
            ("The goal is reached", "“close the project, the goal is reached” (the “Close project” button)",
             "The project goes to the archive as “reached”"),
            ("Drop a goal", "“close the project, I'm dropping it”", "To the archive as “dropped”"),
            ("You no longer keep up an area", "“close this area”", "To the archive as “closed”"),
        ),
    ),
), more=(
    Paragraph("What happens when a project is closed:"),
    Bullets((
        "the channel becomes an ordinary chat;",
        "the bot sums up for the last time. For a goal it once more goes through the lessons in full, for an area it "
        "writes down what is left to finish;",
        "the files stay, and the bot can still read them. The name stays taken;",
        "if the project had reminders, the bot will list them in the main chat and ask which ones to keep, move or "
        "cancel;",
        "its open subprojects close with it, each with its own summary, and the items still waiting from other "
        "chats are cleared.",
    )),
    Paragraph(
        "To open it again: create a channel, invite the bot (see Connecting the bot › Slack channels) and say “this channel is for the shed project”. The bot "
        "will offer the “Reopen here” button. A closed project cannot be deleted."),
))

_PROJECTS_PEOPLE = GuideSubsection(id="people", title="Other people in the channel", blocks=(
    Paragraph(
        "You can invite a helper, a neighbour or a family member to the channel. What you need to know:"),
    Bullets((
        "**they read everything the bot writes in the channel**, the drafts of the brief and the rules included;",
        "the bot sees their messages as context, signed with the author's name, but **answers only you**. Other "
        "people's words are information for it, not your decision;",
        "to stop a person from writing to the project, remove them from the channel.",
    )),
))

_PROJECTS_PHRASES = GuideSubsection(id="phrases", title="What to tell the bot", blocks=(
    SignalCards(
        headers=("Signal", "What to suggest to the bot"),
        cards=(
            SignalCard(signal="We have been talking about something for a week, and the bot loses the thread",
                       suggestion="“Let's make this a project” (in a new private channel)",
                       phrase="Let's make this a project", to="projects/by-talking"),
            SignalCard(signal="The work will end when there is a result",
                       suggestion="“It's a goal: the shed must stand and lock by June”",
                       phrase="It's a goal: the shed must stand and lock by June", to="projects/types"),
            SignalCard(signal="The work does not end, it has to be kept up",
                       suggestion="“It's an area: I want the garden in order the whole season”",
                       phrase="It's an area: I want the garden in order the whole season", to="projects/types"),
            SignalCard(signal="The bot plans dates, but I don't know yet what exactly I want",
                       suggestion="“Let's switch this to shaping”", phrase="Let's switch this to shaping",
                       to="projects/modes"),
            SignalCard(signal="A different kind of task has appeared inside the project",
                       suggestion="“Make this a subproject”", phrase="Make this a subproject",
                       to="projects/subprojects"),
            SignalCard(signal="The same people, places or materials come up again and again",
                       suggestion="“Set up a catalogue of people: role and contact”",
                       phrase="Set up a catalogue of people: role and contact", to="projects/modules"),
            SignalCard(signal="There is something to learn by heart, or the same mistakes keep coming back",
                       suggestion="“Turn on the learning module”", phrase="Turn on the learning module",
                       to="projects/modules"),
            SignalCard(signal="The bot asks again about what was already decided",
                       suggestion="“Write this into the brief”", phrase="Write this into the brief",
                       to="projects/brief"),
            SignalCard(signal="I want the bot in this project to always do it my way",
                       suggestion="“Add a rule: …”", phrase="Add a rule: …", to="projects/brief"),
            SignalCard(signal="The answers are too weak for this task",
                       suggestion="“Suggest a stronger model and tell me what it costs”",
                       phrase="Suggest a stronger model and tell me what it costs", to="projects/model"),
            SignalCard(signal="The project costs too much",
                       suggestion="“Suggest a cheaper model”, or `$new` after a big piece of work",
                       to="projects/model"),
            SignalCard(signal="The conversation got very long, or we are starting a new topic inside the project",
                       suggestion="`$new`", to="projects/storage"),
            SignalCard(signal="I came back after a break",
                       suggestion="“Where did we stop and what's next?”", phrase="Where did we stop and what's next?",
                       to="projects/recipe-return"),
            SignalCard(signal="I want to know what the bot is going to do by itself",
                       suggestion="“What have you planned for the project?”",
                       phrase="What have you planned for the project?", to="projects/lead"),
            SignalCard(signal="I brought a document or a link for the work",
                       suggestion="“Save this to the project's materials”",
                       phrase="Save this to the project's materials", to="projects/storage"),
            SignalCard(signal="I'm in the main chat and remember something for a project",
                       suggestion="“Pass this to the garden-shed project: …”",
                       phrase="Pass this to the garden-shed project: …", to="projects/from-other-chats"),
            SignalCard(signal="I need to check in regularly",
                       suggestion="“Every Sunday at 10 hold a project review with me”",
                       phrase="Every Sunday at 10 hold a project review with me", to="projects/lead"),
            SignalCard(signal="I don't remember which projects I have",
                       suggestion="`$project list` in the main chat", to="projects/status"),
            SignalCard(signal="The work is done or dropped",
                       suggestion="“Close the project, the goal is reached” / “…, I'm dropping it”",
                       to="projects/finish"),
        ),
    ),
))

_PROJECTS_RECIPE_SHED = GuideSubsection(id="recipe-shed", title="A shed in the garden: a goal from zero to the first step", blocks=(
    Steps((
        "In the main chat send `$primary`, if you haven't yet.",
        "Create a private channel “garden-shed” and invite the bot (see Connecting the bot › Slack channels).",
        "Write: “I got the permit for the shed. By June I want a dry shed that stands and locks; the roof must be "
        "done before the rains”.",
        "Check the proposal (the type “goal” and its mode, the brief, the model, the price) and press “Create "
        "project here”.",
        "Answer the bot's questions: how many hours a week, who helps, whether there is a budget. The rest it will "
        "suggest itself: milestones, for example “the roof before the rains” and “the lock and the door by June”, "
        "the weekly cycle, the review day.",
        "When the bot sends a draft of the brief, read it and press “Save”.",
        "Agree on the first step: “on Saturday morning check the prices of roofing felt, 10 m²”.",
    )),
))

_PROJECTS_RECIPE_RETURN = GuideSubsection(id="recipe-return", title="Coming back after a break", blocks=(
    Steps((
        "Write in the project's channel: “where did we stop?”.",
        "The bot will answer from the files: the next step, what is urgent, what we are waiting for from others.",
        "If something has changed (“the roofing felt is already ordered”), just say so. The bot will write it down "
        "at the next summing-up.",
    )),
))

_PROJECTS_RECIPE_GARDEN = GuideSubsection(id="recipe-garden", title="The community garden: an area with the neighbours", blocks=(
    Steps((
        "Create a private channel “community-garden”, invite the bot (see Connecting the bot › Slack channels) and "
        "send `$project community-garden area-standard`.",
        "Say: “this is our community garden with Kim and Jordan. Here is the plan for the 2026/27 season: the north "
        "bed, roses in March”.",
        "The bot will suggest a standard (what “the garden is in order” means) and regular checks. Correct them and "
        "save the draft with the “Save” button.",
        "Say: “set up a catalogue of people: role and contact”, and press “Add module”.",
        "Invite Kim and Jordan to the channel. The bot will take their messages into account, and it will answer "
        "you.",
        "Say: “every Monday at 9 check with me what needs doing in the garden”.",
    )),
))

_PROJECTS_RECIPE_MODEL = GuideSubsection(id="recipe-model", title="Changing the model", blocks=(
    Steps((
        "In the project's channel say: “suggest a stronger model for this project”.",
        "Compare the price class and how many times it differs from your usual setting.",
        "If the conversation is long, press “Switch and start fresh”, otherwise “Switch”.",
    )),
))

_PROJECTS_RECIPE_CLOSE = GuideSubsection(id="recipe-close", title="Closing and opening again", blocks=(
    Steps((
        "In the project's channel say: “close the project, the goal is reached”, and press “Close project”.",
        "In the main chat answer what to do with the project's remaining reminders.",
        "A year later you want to come back: create a channel, invite the bot (see Connecting the bot › Slack "
        "channels), say “this channel is for the shed "
        "project” and press “Reopen here”.",
    )),
))

_PROJECTS = GuideSection(id="projects", emoji="📌", title="Projects: how to run long work with the bot", summary=(
    "A project is a private Slack channel for one long piece of work. Nothing is cut there: the bot sees the "
    "whole conversation, sums it up into the project's files by itself and leads the work. To change anything, "
    "say it in words in the channel and press the button the bot sends."), blocks=_PROJECTS_RULE, parts=(
    GuideGroup(id="how", title="How it works",
               summary=(
                   "How the bot leads a project, why a project, where things are kept, the types, the modes, the "
                   "modules and the subprojects."),
               subsections=(
        _PROJECTS_MANAGER,
        _PROJECTS_WHY,
        _PROJECTS_STORAGE,
        _PROJECTS_TYPES,
        _PROJECTS_MODES,
        _PROJECTS_MODULES,
        _PROJECTS_SUBPROJECTS,
    )),
    GuideGroup(id="start", title="Start",
               summary="Set up the main chat once, then create a project by talking or by command.",
               subsections=(
        _PROJECTS_BEFORE,
        _PROJECTS_BY_TALKING,
        _PROJECTS_BY_COMMAND,
        _PROJECTS_RECIPE_SHED,
        _PROJECTS_RECIPE_GARDEN,
    )),
    GuideGroup(id="say", title="What to tell the bot",
               summary=(
                   "Everyday work in the channel: the phrases to use, the brief, the model and what the bot does "
                   "as the lead."),
               subsections=(
        _PROJECTS_PHRASES,
        _PROJECTS_LEAD,
        _PROJECTS_FROM_OTHER_CHATS,
        _PROJECTS_BRIEF,
        _PROJECTS_MODEL,
        _PROJECTS_STATUS,
        _PROJECTS_PEOPLE,
        _PROJECTS_RECIPE_RETURN,
        _PROJECTS_RECIPE_MODEL,
    )),
    GuideGroup(id="reference", title="Reference",
               summary="Every command, how to finish a project and how to open it again.",
               subsections=(
        _PROJECTS_COMMANDS,
        _PROJECTS_FINISH,
        _PROJECTS_RECIPE_CLOSE,
    )),
))


_SKILLS = GuideSection(id="skills", emoji="🛠", title="Skills: procedures you don't have to explain again", summary=(
    "A skill is a saved instruction for one kind of task. When you explain the same steps a second time, say "
    "“make this a skill”, read the draft and save it with `$skill save CODE`."), blocks=(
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
), more=(
    Paragraph("Good to know:"),
    Bullets((
        "`$skill list` shows your skills and the built-in ones; `$skill NAME` sends one as files to read; `$skill delete NAME` deletes one.",
        "There are two built-in skills: a helper for creating skills and the “profession competence map” (Domain "
        "Manifest).",
        "A good trigger is specific: “when I send a photo of a receipt” is better than “when it's about money”. A "
        "vague trigger activates at the wrong time.",
        "A skill is about **how to do things**, not about **what is known**. Facts about you live in memory, the state "
        "of things lives in the workspace.",
    )),
))

_WORKSPACE_REMINDERS = GuideSubsection(id="reminders", title="Reminders: what they can do", blocks=(
    Paragraph(
        "A reminder is a task with a time. When the time comes, the bot starts a new conversation and does what the "
        "reminder says: it looks things up, writes, sums up, and sends you the result. It is not just a ping."),
    Bullets((
        "**Any schedule.** Once, or again and again: every day, on chosen days of the week, on a day of the month, "
        "every few hours. Several days or times fit into one reminder: “every Tuesday and Friday at 8”. The "
        "shortest step is 5 minutes.",
        "**When it stops.** A repeating reminder runs until it is deleted. You can also write the end into it: "
        "“every 10 minutes check the flight until it departs”.",
        "**Every change is confirmed.** Each time a reminder is created, changed or deleted, a message comes right "
        "away.",
        "**All reminders in one place.** The Reminders tab of the Cabinet shows them all, the bot's own included; "
        "there you can also create, change and delete them.",
    )),
), more=(
    Paragraph(
        "**The bot also sets reminders for itself.** On its own it may set, change or delete a reminder: to come back "
        "to something you discussed, to check on a task it handed over, or not to miss something urgent. This is on "
        "purpose, not a mistake. Each time you get the same message as for your own reminders, so you can delete or "
        "change it if you don't want it."),
))

_WORKSPACE_MAKE = GuideSubsection(id="make", title="What the bot can make", blocks=(
    Paragraph(
        "Besides answers, the bot can make finished things and send them to the chat. Say in your own words what you "
        "need and what it is for."),
    Bullets((
        "**A Word document (DOCX)**: “write a complaint letter to the landlord about the broken heating, as a Word "
        "file”.",
        "**A PDF**: “make an invoice as a PDF”. You get the file and a link to look at it in the browser.",
        "**A web page**: “make a one-page summary of my savings with charts”. It comes as a link, and anyone who "
        "has the link can open the page.",
        "**A picture**: describe it, or attach a photo and say what to change. First the bot may ask a couple of "
        "questions: the style, what it is for, the text that must be on it.",
        "**A short video**: describe it, or attach a photo or a video and say what to do. By default the clip is 5 "
        "seconds long at standard quality; ask if you want it longer or sharper. A video takes a few minutes: the "
        "bot says it is on the way and sends it here when it is ready.",
    )),
), more=(
    Paragraph(
        "Documents are made in the background too: the bot confirms the request, and the file arrives a little "
        "later. A file from the chat can be the material: “make a PDF from this file”."),
))

_WORKSPACE = GuideSection(id="workspace", emoji="📂", title="Workspace: the bot's working files", summary=(
    "The workspace is the bot's folder of working files: plans, logs, checklists — everything that must outlive "
    "the chat history. Every version is kept. Paired with a reminder, a file keeps itself up to date."), blocks=(
    Paragraph(
        "The workspace is a folder of files the bot keeps for its work: a plan, a log, a checklist, the rules of a "
        "case. It is the place for everything that must **outlive the chat history**. The files don't get into "
        "every reply by themselves: the bot opens them when the task needs it or when you ask."),
), more=(
    Paragraph("How the workspace differs from everything else:"),
    Bullets((
        "**Not memory.** Facts about you are not written there, and nothing from there gets into memory. The "
        "workspace is about the state of things, memory is about you.",
        "**Not your drive.** The drive holds your documents; the workspace is the bot's working area. If you want a "
        "file on your drive, ask “save it to the drive”.",
        "**Nothing gets lost.** Every change keeps the previous version; a deleted file can be restored. You can ask "
        "“show the history of this file” or “bring back yesterday's version”.",
        "**Your own things and your projects.** The bot keeps your own matters in its cases folder; a project's files "
        "live in the project's folder and change only from the project's channel.",
    )),
    Paragraph("How to use it, in plain words:"),
    Bullets((
        "“set up a file for exam prep”",
        "“write in the trip file that we chose option B and why”",
        "“where are we with the trip?”: the bot will open the file and answer from it",
        "“show my workspace”: the list of files",
    )),
    Paragraph(
        "The workspace works best together with **reminders**. A reminder for the bot is not an alarm clock but a "
        "task the bot carries out itself at the set time. A reminder can be tied to a file: “every Sunday open the "
        "training file, sum up the week and write me a plan for the next one”. That way the file keeps itself up to "
        "date."),
), parts=(
    _WORKSPACE_REMINDERS,
    _WORKSPACE_MAKE,
))

_CASES = GuideSection(id="cases", emoji="🗂", title="The case practice: how to keep track of something for months", summary=(
    "A matter that lasts months runs on three things: a case file with its rules, status and log; one skill “how "
    "to run cases”; and, if you like, a reminder. After that you just talk about the matter in the main chat or "
    "any chat that is not a project's channel (a project's channel works only with its own files)."), blocks=(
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
), more=(
    Paragraph("How to start your first case:"),
    Steps((
        "Tell the bot: “I want to keep track of things as cases: for each one, a file in the workspace with the rules, "
        "the status and a log. Make a skill for this”.",
        "Read the skill draft, fix it and save it with the command `$skill save CODE`.",
        "Start the first case: “new case: getting ready for summer camp; rules: the sign-up deadline is March 1, we "
        "keep track of the documents and the payment”.",
        "After that, just talk about it in the main chat or any chat that is not a project's channel (a project's "
        "channel works only with its own files), and the bot will update the file itself. Ask “what's up "
        "with the camp case?”, and it will answer from the file.",
    )),
    Paragraph(
        "Why it works: the file doesn't slip out of the chat history, the rules don't need to be retold, and every "
        "version is saved, so you can see how things stood a week ago."),
))

_WORKERS = GuideSection(
    id="workers", emoji="🤝", title="External workers: when the work is done by someone other than the bot", summary=(
        "A long task (hours, many sources) goes to an external worker, for example deep research. You see the "
        "exact text before it leaves and confirm it; the result comes back as a file in the same chat."), blocks=(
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
    ), more=(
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

_SEARCH_MAIL = GuideSubsection(id="mail", title="Your mail", blocks=(
    Paragraph(
        "When Gmail is connected (Cabinet → Settings → Connections → Gmail), the bot indexes your inbox, and you "
        "can work with your mail in conversation. There are three levels, and they follow one another in the same "
        "conversation:"),
    Steps((
        "**Find**: “find the emails from the school about the field trip”. By topic, sender, date or content.",
        "**Read the whole email**: “show me the full text of that email”.",
        "**Read an attachment**: “read the PDF attached to that invoice”, scans included.",
    )),
    Paragraph(
        "After that the bot can send the attachment here as a file: “send me that invoice PDF”."),
))

_SEARCH_ATTACHMENTS = GuideSubsection(id="attachments", title="Files you send in the chat", blocks=(
    Paragraph(
        "Send the bot files right in the chat: documents, PDFs, spreadsheets, pictures. It keeps them, so you don't "
        "have to send a file again:"),
    Bullets((
        "it reads a file on any later turn: “what was the total in the table I sent yesterday?”;",
        "it uses a file as material for a new document: “make a PDF from this file”;",
        "it deletes a file you no longer need;",
        "it sends any file back to the chat: a file you sent, a document it made, a file from your drive or an email "
        "attachment.",
    )),
    Paragraph(
        "Files from the chat are kept for 30 days. To keep one for good, ask: “save this file to my drive”. The bot "
        "reads anything that can be turned into text (DOCX, PDF, CSV, TXT, XLSX and similar) and looks at "
        "pictures."),
))

_SEARCH_DRIVE = GuideSubsection(id="drive", title="Your drive", blocks=(
    Paragraph(
        "The drive is where your files are kept for good, unlike the files from the chat. Connect Google Drive or "
        "OneDrive in the Cabinet, on the Drives tab; several drives are fine. Then you work with your files in "
        "conversation:"),
    Bullets((
        "**Find**: “find the lease contract”, “photos from the trip last August”, “all my spreadsheets”. By name "
        "(typos are fine), type, date, folder, and where a photo was taken.",
        "**Answer from the content**: “what is the notice period in my lease?”. The bot reads scans and photographed "
        "receipts too, and says which file the answer came from.",
        "**Recordings**: once transcription is on, the bot finds audio and video by what was said and opens the "
        "transcript; the recording itself comes as a link.",
        "**Keep and tidy**: “remember this file” (it goes to the drive's Inbox folder, or to the folder you name), "
        "“write this down as a note”, “what's in Meetings?”, rename, move, create folders.",
        "**Delete**: a file or a whole folder goes to the drive's recycle bin, and the bot posts in chat what it "
        "deleted.",
        "**Deleted files**: ask the bot to “search in deleted files”. Transcripts of deleted recordings and what you "
        "said about deleted files are kept.",
    )),
), more=(
    Paragraph("Good to know:"),
    Bullets((
        "Google Docs, Sheets and Slides are read and searched, but not edited.",
        "The bot writes only into the one folder you allowed; everything else stays read-only.",
        "With several drives, give each a name. The bot searches all of them, except a drive you marked to be "
        "searched only when you name it: then say “on my work drive”.",
        "Tell the bot what a whole drive is: “my work drive is the Acme files”. It keeps that note and uses it to "
        "tell your drives apart.",
        "Every drive setting (its name, the folders, indexing, transcription, disconnecting) is in the Cabinet. In "
        "chat the bot only tells you where.",
    )),
))

_SEARCH_FILE_NOTES = GuideSubsection(id="file-notes", title="What you tell the bot about a file", blocks=(
    Paragraph(
        "A file's name often says little. Tell the bot what a file or a folder is: “this is the bathroom repair "
        "invoice”, “it's an invoice, not a receipt”. The bot keeps your words with that file, and search then finds "
        "the file by them. They are kept neither on the drive itself nor in memory."),
    Bullets((
        "You see exactly what was kept. You can add to it (“add the VAT amount”), take back the last change (“undo "
        "that”), or drop it (“forget what I said about it”). For a file's note to be erased for good, with its "
        "history, the bot sends a confirming command, `$drive-notes erase CODE`: send it back.",
        "What you said about a file you later deleted is kept too: ask the bot to “search in deleted files” to find "
        "it.",
        "To erase everything you told the bot about **all** your files, present and deleted, with its history, send "
        "`$drive-notes erase-all`. The bot replies with a confirming command: send it back, and it is erased for "
        "good.",
    )),
))

_SEARCH = GuideSection(id="search", emoji="🔎", title="Search: where the bot looks and how to steer it", summary=(
    "The bot chooses where to look: memory, the chat, the workspace, your drive, your mail or the web. Name the "
    "place and give a clue — who, when, which folder — and the answer gets sharper."), blocks=(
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
), more=(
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
), parts=(
    _SEARCH_MAIL,
    _SEARCH_ATTACHMENTS,
    _SEARCH_DRIVE,
    _SEARCH_FILE_NOTES,
))

_IMPROVE = GuideSection(id="improve", emoji="✨", title="How to notice it's time to improve your flow", summary=(
    "When something annoys you, that is a signal. Below, each signal comes with the phrase to say to the bot: a "
    "skill, a file, a case or a reminder."), blocks=(
    Paragraph(
        "The best moment to improve something is when it annoys you. The bot sometimes suggests making a skill "
        "itself, but mostly it doesn't rebuild its own work: a skill or a file appears when you ask for it. That's why "
        "it helps to know what each signal means."),
    SignalCards(
        headers=("Signal", "What to suggest to the bot"),
        cards=(
            SignalCard(signal="I'm explaining the same order of actions for the second time",
                       suggestion="“Turn this into a skill”", phrase="Turn this into a skill", to="skills"),
            SignalCard(signal="The bot doesn't remember what we agreed on a week ago",
                       suggestion="“Set up a file in the workspace and write the decisions there”",
                       phrase="Set up a file in the workspace and write the decisions there", to="workspace"),
            SignalCard(signal="Something drags on for weeks and has its own rules",
                       suggestion="“Start a case” (see the case practice)", phrase="Start a case", to="cases"),
            SignalCard(signal="I keep having to remember to ask the same thing myself",
                       suggestion="“Every Saturday do X and send it to me”: a reminder task",
                       phrase="Every Saturday do X and send it to me", to="workspace/reminders"),
            SignalCard(signal="Topics got mixed up in one chat, and the bot confuses the context",
                       suggestion="A separate channel for the topic + a project file", to="chats"),
            SignalCard(signal="I said something important in one chat, and in another the bot doesn't know it",
                       suggestion="Wait a few hours or send `$consolidate`", to="memory"),
            SignalCard(signal="The question is too big, and the answer is shallow",
                       suggestion="“Send this to deep research” (a worker)", phrase="Send this to deep research",
                       to="workers"),
            SignalCard(signal="The bot looks in the wrong place",
                       suggestion="Name the source; if it keeps happening, a skill “for questions about X, look in Y "
                                  "first”", to="search"),
            SignalCard(signal="The bot remembered something untrue about me",
                       suggestion="Cabinet → Memory: delete or correct the fact", to="memory"),
            SignalCard(signal="A skill activates at the wrong time or doesn't activate at all",
                       suggestion="“Show skill X and suggest how to fix the trigger”",
                       phrase="Show skill X and suggest how to fix the trigger", to="skills"),
        ),
    ),
    Paragraph(
        "A good way is to ask the bot itself: “this is the third time we're doing this by hand: how can we make it "
        "simpler: a skill, a file or a reminder?”. The bot knows its tools and will suggest an option, and the "
        "decision stays yours."),
))

_COMMANDS = GuideSection(id="commands", emoji="⌨️", title="Command cheat sheet", summary=(
    "A command is a separate message that starts with `$`. It runs at once, without the model, and only you can "
    "send it. Settings live in the Cabinet."), blocks=(
    Paragraph(
        "A command is a separate message that starts with `$`. It runs immediately, without the model; the bot can't "
        "send a command for you, it can only tell you which one."),
    CommandList(
        headers=("Command", "What it does"),
        commands=(
            Command("$help", "The full list of commands"),
            Command("$guide", "This guide as a file, with a link to its page"),
            Command("$skill list", "My skills and the built-in ones"),
            Command("$skill NAME", "Read a skill: its SKILL.md and its files"),
            Command("$skill save CODE", "Save the skill draft the bot sent"),
            Command("$skill delete NAME", "Delete your own skill"),
            Command("$memory save CODE",
                    "Save to memory the facts the bot suggested (from a document, an email, a search)"),
            Command("$consolidate", "Send the old part of this chat's history to memory now, instead of waiting"),
            Command("$task send CODE", "Send a task to an external worker"),
            Command("$primary", "Make this chat the main one: reminders and notifications arrive here"),
            Command("$agent list / $agent NAME / $agent off", "Bind the chat to one agent and unbind it"),
            Command("$new", "A new topic in a Slack channel bound to an agent; in a project's channel: sum up now and "
                            "start the conversation short"),
            Command("$project NAME MODE", "In a new private Slack channel: create a project and make the channel its "
                                          "workroom; MODE names its type and how its work is run, e.g. "
                                          "`goal-dispatcher` or `area-standard`"),
            Command("$project NAME", "Bind a project you already have to this channel"),
            Command("$project add MODULE", "In the project's channel: add a module (`learning` or `catalogue`)"),
            Command("$project mode MODE", "In the project's channel: run it in another mode of its type"),
            Command("$project subprojects", "In the project's channel: its subprojects, the closed ones too"),
            Command("$project / $project list",
                    "Which project this channel holds; all your projects (only in the main chat)"),
            Command("$project off",
                    "The project's channel becomes an ordinary chat again; the project and its files stay"),
            Command("$project save CODE",
                    "Save a project draft (the brief, the rules) when its button cannot be pressed"),
            Command("$project help", "In any chat: the short list of the `$project` commands and a link to the "
                                     "projects section of this guide"),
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
    sections=(_WHY, _CONNECT, _MEMORY, _CHATS, _IPHONE, _PROJECTS, _SKILLS, _WORKSPACE, _CASES, _WORKERS, _SEARCH, _IMPROVE, _COMMANDS),
    chrome=GuideChrome(
        back_to_cabinet="Back to the Cabinet",
        contents="Contents",
        copy="Copy",
        copied="Copied",
        file_link_line="The same guide as a page, easier to read: {url}",
        home="Home",
        search="Search the guide",
        lead="Answers on how to use the bot. Start with five steps, or find your case below or with the search.",
        start_here="Start here",
        i_want="I want…",
        all_sections="All sections",
        in_short="In short",
        on_this_page="On this page",
        common_commands="Common commands",
        expand_all="Expand all",
        collapse_all="Collapse all",
        previous="Previous",
        next="Next",
        found="Found: {n}",
        quick_answer="quick answer",
        nothing_found="Nothing found for “{q}”.",
        ask_bot="Ask the bot: it knows this guide and understands a question by its meaning, not by its words.",
        copy_question="Copy the question for the bot",
        try_shorter="Or try a shorter word.",
        more="More",
        less="Less",
    ),
    start=(
        GuideLink(to="why", title="What this bot is",
                  text="Not a chat that starts from zero: it remembers you and keeps your work going."),
        GuideLink(to="memory", title="Two kinds of memory",
                  text="A chat remembers briefly; long memory fills only from your words, and not at once."),
        GuideLink(to="workspace", title="Ask it to keep things",
                  text="“Write this in a file”, “every Sunday, remind me…” — in plain words."),
        GuideLink(to="connect", title="Connect the bot to your chats",
                  text="Direct messages work at once; into a Slack channel you add the bot yourself."),
        GuideLink(to="commands", title="Set it up in the Cabinet",
                  text="Language, time zone, mail, drive, and a look at what the bot remembers."),
    ),
    quick_answers=(
        QuickAnswer(to="memory", question="The bot to remember something about me",
                    answer=("Just say it in your own words. It reaches long memory within a few hours; in a hurry, "
                            "send `$consolidate`.")),
        QuickAnswer(to="memory", question="To fix what the bot remembered",
                    answer="Open the Cabinet, the Memory tab: delete the fact or correct it."),
        QuickAnswer(to="projects/why", question="To run a long piece of work for weeks",
                    answer="Start a project: a private Slack channel and “I want a project about…”."),
        QuickAnswer(to="projects/manager", question="To understand how the bot runs my project",
                    answer=("It is the project's manager: it plans, keeps track and reminds you. You shape how it "
                            "leads with your rules, the brief, the mode and the model.")),
        QuickAnswer(to="connect/slack-channels", question="To add the bot to a Slack channel",
                    answer="Send `/invite @BOTNAME` in the channel. An @mention does not add it."),
        QuickAnswer(to="iphone/install", question="To call Lelik from my iPhone",
                    answer="Set up the app Alek once, then tap Lelik on its home screen."),
        QuickAnswer(to="iphone/notes", question="To record a thought without unlocking the phone",
                    answer="Put **Capture** on the Action button, or tell Siri “Ask Alek to write this down”."),
        QuickAnswer(to="iphone/problems", question="To get Siri to see the app again",
                    answer="After the update to iOS 27.3, go back to the classic Siri: four steps in the iPhone's "
                           "Settings."),
        QuickAnswer(to="skills", question="To stop explaining the same thing",
                    answer="After the first time, say “make this a skill”."),
        QuickAnswer(to="workspace", question="A reminder that does the work",
                    answer=("“Every Sunday open my training file and write me a plan”: a reminder runs a task, it is "
                            "not just an alarm.")),
        QuickAnswer(to="search", question="To find a document, an email or a photo",
                    answer="Say where to look — “on my drive”, “in my mail” — and give a clue."),
        QuickAnswer(to="workers", question="Research that takes hours",
                    answer="“Send this to deep research: …”, then confirm the text."),
        QuickAnswer(to="projects/recipe-return", question="To pick a project up after a break",
                    answer="Write “where did we stop?” in the project's channel."),
        QuickAnswer(to="projects/from-other-chats", question="To pass something to a project from another chat",
                    answer=("In the main chat say “pass this to the garden-shed project: …”; it comes up with your "
                            "next message in the project's channel.")),
        QuickAnswer(to="improve", question="To understand why the bot annoys me",
                    answer="The list of signals: what to say to the bot for each one."),
    ),
    common_commands=("$help", "$guide", "$consolidate", "$skill list", "$new", "$primary"),
)
