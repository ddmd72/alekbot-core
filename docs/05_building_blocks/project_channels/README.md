<!-- human-doc
about:
  src/domain/project.py
  src/domain/project_command.py
  src/domain/project_composition.py
  src/domain/project_fold.py
  src/domain/project_packages.py
  src/domain/project_template.py
  src/domain/chat_channel.py
  src/ports/project_store_port.py
  src/ports/chat_channel_info_port.py
  src/adapters/firestore_project_store.py
  src/adapters/filesystem_project_template_loader.py
  src/adapters/slack/channel_info_adapter.py
  src/agents/project_fold_agent.py
  src/services/project_command_service.py
  src/services/project_session_service.py
  src/services/project_prompt_service.py
  src/services/project_fold_task.py
  src/services/channel_session_handoff.py
  src/services/project_text_service.py
  src/composition/project_setup.py
  src/skills/projects/
  src/skills/playbook/
  src/infrastructure/playbook_pilot.py
  src/domain/subproject.py
  src/services/project_structure_service.py
-->
# Project channels

Engineering reference: [project channels](ENGINEERING.md).

## What it is for

An ordinary chat is a short working memory. The assistant sees the last few dozen messages, older answers shrink to a
one-line retelling, what a turn did with its tools is not kept, and what leaves the window goes to the memory as
short facts about the owner's life. That is right for everyday talk and wrong for work that lasts weeks: a course of
study, a preparation for an exam, a renovation, a research topic. Plans, decisions, explanations and the material
worked through are neither kept in the conversation nor turned into facts.

A project channel is a chat channel bound to one long piece of work. The same assistant answers there, with its whole
persona, tools, skills and specialists; what changes is how the conversation is kept. While the owner works nothing is
cut: every message, every tool call and every tool result stays in view. After a quiet spell, or on the owner's
command, a separate step called the fold condenses the session into the project's own files and starts the next
session short and in context. Nothing folded away is lost: it moves whole into the project's transcript archive, which
the assistant can search.

What it is not. It is not a second agent with a second memory: the text tutor that tried that was removed in its
favour. It is not a place where life facts are learned: a project channel never feeds the memory of facts about the
owner. And it is not a shared assistant: other people may sit in the channel, but the assistant answers the owner only.

## How the owner uses it

The owner makes a private channel for the work, invites the assistant and names the project there with the project
command: a short name for the project, its type, and optionally modules. That one command creates the project (its
folder of files in the assistant's workspace and its record) and makes the channel its workroom. Naming an existing
project instead binds it to the channel; naming it in another channel moves it, which is also how a project whose
channel was archived gets a new one. The project command alone shows what the channel is bound to; with the word for
listing it shows every project, the types and the modules; with the word for attaching it adds a module to the bound
project; with the word for leaving it folds the session and makes the channel an ordinary chat again. The project and
its files stay: a project never closes by itself, only when the owner closes it (below).

The owner can also just say what the work is, in a private channel made for it or in the main chat. A projects
specialist then proposes the whole setup at once: a name, the type, the modules, the brief, and the model it runs on,
each with a reason, and the model's cost as a class (low, medium, high, very high) and as a multiple of the owner's usual
setting. Nothing exists until the owner presses the proposal's button: "Create project here" in a channel, "Create
without a channel" in the main chat. In a channel that the owner says is for an existing project, it proposes to bind
that project there instead ("Bind here"). Every check runs again on the click, so a proposal made stale by a newer one
or by a project created meanwhile changes nothing. In the main chat the specialist can also say which projects the
owner has; in a channel bound to nothing it says only whether a project exists and its type, since others may read it.

In a project's channel the owner says what to change, and the specialist proposes it the same way, one button each:
adding a module ("Add module"), removing one ("Remove module": its files stay as plain files, its sections of the
project's state go at the next fold, and attaching it again later takes back the files that still read correctly;
the assistant's answer to either press quotes the module's working rules as now in force or no longer followed, so
the change holds at once, and the project's standing instructions take it in at the next fold; a module the owner
adds with the project command gets the same answer),
running the project on another model ("Switch", with the cost next to the current model and to the usual setting, and
the one-time cost of the first message, which reads the whole conversation again without the cache), and making the
channel an ordinary chat again ("Unbind": the conversation is folded first; the project and its files stay). When the
conversation is long, the model proposal also offers "Switch and start fresh", which folds it into the files first and switches once that
is done; if the fold fails, the project keeps its model and the assistant says so in the channel. On
the first message after a switch the assistant says which model it now runs on. A module is offered once, when the work
keeps returning to something a module would keep.

A project has a fixed id, the short Latin name of its folder, and a title in the owner's own words, which he reads
first wherever the project is named (the title, then the id in brackets), plus a few other names he uses for it. He can name
a project by any of these from any chat; when his words fit no project exactly, the assistant asks which one he means
instead of guessing. No two of his projects share a name, closed ones included. In the project's channel or the main
chat he can ask for a new title or other names ("Rename"): only the names change, never the id, the files or the
channel. Projects made before titles keep showing their id until he renames them. Each project also has a one-sentence
description, so his list of projects reads one line per project; the assistant proposes one for an older project once,
and he changes it the same way as a title.

When the work is done, given up or no longer kept, the owner says so in the project's channel, or names the project in
the main chat, and the specialist proposes to close it ("Close project"). A goal closes as reached or dropped, an area
as closed; when the owner's words do not say which, the specialist asks. The click moves the project to the archive:
its channel becomes an ordinary chat again, the conversation is folded into its files a last time (for a goal with its
lessons reviewed as a whole; for an area with what is left to tidy up), and the status in its passport says how it ended. A closed
project's files stay and the assistant can still read them, its name stays taken, the list of projects shows it apart
with the day and the outcome, and nothing of it changes. Its reminders are left as they are: when it still has some,
the assistant lists them in the main chat, with when each fires next and how it repeats, and asks which to keep, move
or cancel, so that the owner's answer there settles them. To take it up again, the
owner says in a channel made for it that the channel is for this project, and the specialist proposes to reopen it
there ("Reopen here"). Deleting an archived project is not built.

The project keeps the model setting the owner had for the main assistant when it was created: one provider, one tier
and one thinking effort for the whole project. The owner's turns and every background run delivered into the channel (the
project's own reminders, a finished outside task, a research notice) run on it, and a project does not switch models by
the difficulty of a message, so its answers stay predictable and its cost follows the model the owner chose, until he
switches it by a proposal. The model, the brief and the rules are not changed by a command: the owner says in the project's channel what he wants, and the assistant proposes it.

A message in a project's channel goes straight to the project's assistant. It skips the quick first look the main
chat gives every message, so the assistant does not search the owner's memory for each message and does not see his
list of reminders there: both belong to the main chat, and in a project they only cost money and pull the conversation
away from the work.

What the main chat learns about the owner (a new fact, a standing wish, a new skill, where he is) reaches a project
after its next fold; until then the project keeps what it knew when its session began, so that the conversation stays
cheap to continue. The same holds for what the owner deletes himself (a fact removed in the Cabinet, or one he says in a
memory review is no longer or never true): it leaves a project at its next fold.

What a project costs is counted apart from the rest of the owner's usage. The project command's status line in the
workroom says how much the project spent in the last 7 days (today and the six days before, by the UTC calendar), how
much since counting began, and how that splits into the work of its turns (the owner's and members' messages, its own
reminders and other background runs in the channel, with everything they asked other specialists to do), the cache
pings that keep its conversation warm between messages, its folds and, in a project whose plans were checked, those
checks. When nothing was counted yet it says so. The
owner can also ask the assistant what a project costs, in its channel or in the main chat. Counting began when this was
deployed: work done before was never counted, so for an older project "since" is that day, not its creation. The numbers
only inform; nothing stops or slows a project for what it spends.

Asking for a new topic in a project channel folds the session at once instead of starting a fresh history.

A reminder the owner sets in the workroom about the project's work belongs to the project: it fires in the project's
channel, looked up when it fires, and its run continues the project's conversation on the project's model; the post
mentions you, so it makes a sound. Any other
reminder fires in the owner's main chat. A project's reminder whose project has no channel when it fires goes to the
main chat too, and says so. A workroom cannot change another project's reminders, and a project's log can never be the
file a reminder works from. The note that a reminder was set, changed or deleted from a project's channel is posted in
that channel, never in the main chat.

If the project's own record cannot be read when the owner writes, no model answers at all, because the turn might
otherwise run on a model other than the one the project fixes. The owner gets a short fixed notice to try again, and
the session keeps the message, unanswered. When a turn fails for any other reason, the ordinary emergency answer of
the main assistant still runs, on its own model rather than the project's and over a short window of the project's
history; whether that should change is an open question for the owner.

Help for the owner lives in the user guide's Projects section, step by step with recipes, in every UI language. The
project command with the word for help answers in any chat, Telegram included, with the short list of the commands and
a link to that section on the guide's page; asked in words, in a project's channel too, the assistant answers from the
same guide.

## How the assistant leads the project (playbook pilot)

In a pilot, the assistant leads the project from a small playbook: short guidance notes, one for each kind of moment
that comes up in project work, such as new work being added, a choice being handed over, a step being reported, a
question about where things stand, a result coming back from a helper, or the first turn after a fold. On each of the
owner's messages a quick, cheap pass picks the notes that fit the message, none, one or several, and the assistant reads
them before it answers, as guidance and not as a script. The aim is that each turn takes what the owner brought as far
as it can go now. What stays open is the assistant's to carry, and it sets a reminder so the item comes back on its
date instead of waiting for the owner to ask. The notes are shown to the assistant only for the run they were picked for and are never kept in the conversation, so
they add nothing to what the fold has to condense and earlier guidance does not weigh on later turns. A moment that comes
up again gets its note again. The pilot is a switch for the whole service, not for one project. The deployed service
runs with it on, and the owner can turn it off with a deploy setting that lasts across deploys (see the deployment
guide); a local instance started without that setting runs without it.

## What the assistant keeps in mind between turns

Between two turns the assistant remembers nothing of its own: each run starts from the conversation and the project's
files. So when it asks you something and waits for the answer, or starts a piece of work whose result comes back later
(a helper's task, a long research), it writes a short note to itself: who has to answer, what it asked and what it meant
to do with the answer. A note may carry a check day, and the assistant is then reminded on that day. Every run of the
project shows the assistant its open notes, so a question does not get lost in a long conversation or after a fold has
condensed it, and the assistant remembers why it asked.

The notes are working memory, not the project's record. Plan steps, what people promised to deliver, deadlines and your
decisions are written to the project's files by the fold, from what the conversation says plainly; none of that goes into
the notes, and nothing from the notes is copied into the files. The assistant never crosses a note off itself. After a
session the fold reads the open notes against the conversation and marks each one answered, or no longer needed; code
then closes it and cancels its reminder. Until then a note can show something you have already answered, so the assistant
reads the conversation before it asks again. A project holds at most twenty open notes. Closed notes stay stored and
come with the export of your data.

Besides those notes, every reply in a project carries a short note of the assistant on that reply alone: what the
reply did and why, what answer it expects, and what it means to do next. You never see it. Only the latest one is kept,
and the next run shows it to the assistant as a hint from then, not an order, so a reply stays tied to the one before
it when a fold has condensed the conversation or a reminder, not you, started the run. A reply sent without its note
is marked, and the next run knows the hint it sees is older. Starting the project afresh erases the note;
switching the model keeps it.

## Handing something to a project from elsewhere

Something for a project often comes up outside its channel: in the main chat, on a call. The owner hands it over ("pass
this to the garden-shed project: Peter can fit the lock on 6 February"), and the projects specialist puts it in the
project's inbox, a short list of what was handed over. Nothing runs in the project then and nothing is posted in its
channel; the project status shows how many new items wait. With the owner's next message in the project's channel the
assistant says briefly what came and deals with it, a few items at a time when many have piled up, so the project's own
conversation hears of it and the fold records it. Items can be handed over from the main chat (Telegram too, when it is
the main chat), from a call and from another project's channel, where the project is named exactly; a reminder that
runs without the owner can hand something over as well. The owner's own words go over as his request, which the
project carries out; what the assistant adds on its own judgement, or hands over on its own because the project's work
needs it, goes over as its suggestion, which the project puts to him before acting. A working file of the bot's goes
over as a copy kept in the project's folder; a drive or chat file goes over as its link and may have expired by the
time the project reads it. An item
can be taken back while it still waits. A project without a channel keeps its items until it has one again, a closed
project takes nothing, and closing a project clears what was waiting. So that the assistant in the main chat and on a
call knows which project the owner means, it sees the list of his open projects with their one-sentence descriptions.

The inbox is the only way in: a project's files are changed only by the project's own work, its conversation, its
fold and its own reminders. The assistant in the main chat, on a call, in another project's channel or in an ordinary
background run is refused when it tries to change them, and is told to hand the project the thing through its inbox,
or to keep its own work in its cases folder. Reading has a matching rule. Work bound to a project reads and writes only
that project's own files, however it asks for them: with the workspace tool, by opening a file, by handing a file to a
specialist or by attaching it to other work. A project channel may have members, and the project's conversation
should carry only the project's work, so anything else it needs reaches it through its inbox or from the owner. The
main chat and a call belong to no project and read every project's files.

## Types and modules

What a project needs from its files follows from the shape of the work, not from its subject, so a project is created
as one of a few types, each a preset over one shared core of sections:

- a **Goal** holds progress toward a result: milestones, risks, what it waits for (from others and from the owner's own
  commitments), notes on what the work has taught, and lessons learned as the work goes;
- an **Area** holds an ongoing zone with no end: topics with their own notes, recurring checks, ideas, and goals it
  spawned. It may also be a topic of interest with no standard to keep.

A third type, **Learning**, is for learning a language with the assistant as the tutor. It is being rebuilt as the
first type of the coaching platform ([coaching](../coaching/README.md)): until the new type is switched on, no Learning
project can be created and a closed one cannot be reopened, and the daily messages described below (the round, the
lesson offer, the message a week into a silence) are no longer sent; nor are the reminders that brought a lesson back
on every message, the sessions the assistant named and closed, the state read at the start of every run, or the
welcome after a week's silence, all described below; the journal, the profile, the targets, the course map's item
states and the copy of the map into a project, and the start assessment, are gone too, and the tutor call no longer
knows the learner's profile. The rest of this section describes the proof of concept as it ran. It keeps the learner's words,
a map of the topics the learner works through (each area of life split into blocks, one moment of it each), a journal
of the work and a profile (the language, the minutes a day, the time of day the practice starts), and it runs
in four modes by what the learner can already say: separate words, simple sentences, grammar, and independent speech.
It takes only guidance written for those modes, none borrowed from other kinds of project. The review schedule of each
word is kept by code, not by the assistant: the assistant says how the learner answered, and code decides when the word
comes back, which way it is asked, and when a word that keeps failing needs another approach (set aside for a while,
dropped, or started over). A lesson in the chat brings three new phrases of one block, and code refuses a fourth the
same day unless the learner asked for more; each block's status on the map (not started, in progress, held, dropped)
is computed by code from the words, never written by the assistant. A lesson ends with a file of its phrases, each
phrase with its meaning under it, that the learner keeps and rereads; code makes the file from the words themselves, so
the assistant never retypes a phrase, and the same file of a whole block or topic comes when the learner asks for it.
A lesson is meant for one sitting: until its file is sent, every message of the learner reminds the assistant to bring
the lesson back to its next step. After a pause of about two hours, or once the learner starts the conversation afresh,
the assistant follows the same rule as for any piece of work that took several messages: it answers what the learner
just wrote, asks one question that recalls what the work was on, and goes on from there. A lesson, a first meeting
with a form of the language or a check of an item is such a piece of work, a session: the assistant names it, plans it
in a few steps, and closes it when it is done, and code closes one that has had no step from the learner for a week.
Every run of a Learning project starts with a short state of the learning that code reads from the learner's files
at that moment, so the assistant never has to go and read files to find out where it stands: the level the current
stage corrects, where the learner stands in each part of the course, the checks that fall due in the next two days,
the targets, the topic block that comes next and the latest lesson, today's words, the open session with its plan, and
the assistant's own note on its last reply (why it sent it, what answer it expects, what comes next). The state lists
what is there and ranks nothing; choosing is the assistant's. A file code could not read is named as unread, never
shown as empty, and the state is fresher than the condensed summary of earlier sessions, so it wins where they differ.
Once a day, at the learner's chosen time, the
project starts a round of its own with the words due, and names the lesson it proposes next. On a day with no words
due, a learner who was active in the last three days and had no lesson that day gets one line offering the next lesson
(a learner with no topics yet, still in the first assessment, gets none); the lesson itself starts only when the
learner answers, and after a message the learner has not answered no lesson is proposed again, by an offer or by a
round, until they are back. Topics
left untouched for a week or more are named beside the offer, and the assistant may propose one of them instead, never
both. A word that keeps failing is not pushed into a fixed slot: code
counts it, and the assistant brings it up when the conversation makes that fitting. The same holds for a grammar form
or a sound of the course map that comes out not yet learnt round after round (two rounds of a form, four of a sound):
code noticed it (this check went with the daily messages), and the assistant decided whether an earlier step was
missing or another kind of practice was needed, rather than running the same round again. When the learner goes quiet (no
message in the project and no call with the tutor sent to the project), the reminders get smaller,
not more: after two silent days the daily round brings only the fifteen most overdue words; a week into the silence
the project sends one short message about what is realistic now instead of a round, and then nothing at all until the
learner is back. A learner who returns after a week or more is welcomed without comment on the gap and starts again
with one small task; the assistant notes a return mode in the profile and asks for less until the learner has been
answering again for about two weeks. A paused Learning project sends nothing. The learner can also bind the voice tutor to one Learning project: the
call then knows the learner's profile, the words to practise and how to train them live. When the learner wants, the
call page sends the whole call, word for word with the tutor's own notes and no summary, to the project's channel as a
file; the project then reviews it, records the results itself and answers the learner there.

Some languages come with a course pack (Spanish as spoken in Spain is the first): the course of that language, part by
part (grammar, sounds, phrases), each part's items in the order they are taught. When a Learning project's profile
names such a language, code copies the pack's course map into the project as a file the assistant reads, adds the
pack's phrase stages to the topic map (repairing a conversation first), and gives the learner a list of at most three
targets, each an item of the map. The course follows the map: the learner's mistakes never add goals or reorder it;
they decide only whether a mistake is corrected now (by the item's level against the learner's stage), whether an item
is done or needs another round, and a real situation with a date may bring its phrases forward. The assistant records
each item's state (passed, another round, too early, assumed after the start assessment) with its reason; code refuses
a state or a target that is not an item of the project's map, and a fourth target. A language without a pack gets no
map, and its project works as before.

Two more types, Work (a body of created work kept consistent with its own canon) and Case (an open matter driven by
outside events, with a chronology), are designed on the same parts and come next.

The shared core is the same in every type: a passport written by code (status, last fold, counts, the nearest date),
the owner's brief, the current focus, what is due, the decisions in force, the open questions, the next step (never
empty) and a handoff note of what was in flight at the pause. A decision is recorded with the day it was taken and
what it rests on: the owner's own words, which code finds in his messages, or his yes to the assistant's proposal. A
proposal he did not answer stays a proposal.

What the work teaches is kept as knowledge, not as a diary: each point of a note carries its day and what it rests on
(the owner, another member, a source, or the assistant's own conclusion and what it drew it from), and a correction is
added beside what it corrects instead of erasing it. Every new Goal and Area starts with a register of its
materials: what each one is, where it lives (a drive file, a web page, a file in the project's folder) and what it is
for, so the owner never hands over the same material twice. A text the owner dictated or approved word for word is
saved as a file in the project's folder.

A **module** is data attached to any type, at creation or later: its files, a few rule lines for the assistant, a few
rule lines for the fold and the checks the fold must pass. There are two:

- **Catalogue**: a register of named things that recur (people, places, sources, terms), one record per line with a
  stable number, aliases and a status; duplicates are merged, never deleted. A project may hold several catalogues.
- **Learning**: material to commit to memory and mistakes to learn from. The assistant records each review's result;
  code moves the item between review boxes, sets its next date and counts lapses, and an item that keeps failing is
  set aside for rework.

The assistant never writes these registers' lines itself. It says what a record is about (its name, what it is for,
where it lives, how a review went) through a tool, and code builds the line: the number, the dates, the status and
whose run it came from. A record of something the register already holds is not added twice; the assistant gets the
existing one back to update.

Types and modules are not built ahead of use; a further one is added only when a real project needs it.

## Modes

A goal or an area also has a mode: how the work on it is run right now. A goal is in one of four modes: shaping (its
result cannot yet be stated as something you could check, so the work is making it clear), mapping (neither the
result nor the way to it is clear yet), engineer (the result is clear and could be checked, but the way to it is not
found yet) and dispatcher (the work hands out the pieces and tracks them). An area is in standard mode when you keep a standard there that can be checked, or in
topic mode when you follow a subject with no standard to keep. The assistant leads the project by guidance written for
the mode in force, so a mode the work has outgrown leads it the wrong way.

A project is created with a mode: you type the mode in place of the type (the mode's name starts with the type's), or
the assistant proposes one with the rest of the setup. When you cannot yet say what the finished result looks like, the
goal starts in shaping. Later the assistant proposes a change when the work shows the mode no longer fits, with a
reason and a button, and you can also type the project command with the word for the mode and the new mode in the
project's channel. Your press or your command is the confirmation. A change keeps everything else: the files, the
conversation and the other settings stay, and no new session generation starts. The projects before modes existed show
"none yet" until you set one. The project's status, its view and the help page show the mode in force.

Every change is kept, never overwritten: the project holds the list of modes it has been in, and the next fold writes
one line about each change into the project's log.

## Subprojects

A project can hold parts, its subprojects: a piece of the work that needs the project's channel, files, rules and
history but is led another way, with its own type, mode, brief and state. A one-off job inside a home you keep, or a
question that still needs shaping inside a goal, is such a part. When work of another kind arrives, the assistant does
the work, says it is a different kind of task and proposes a subproject with a button; your press opens it, and a no you
say is remembered so it is not proposed again. The assistant can also propose a restructure (parts opened, closed or
regrouped, items moved between them, one press) and the close of a part with a summary of what was done, what came of
it and how it ended. Parts open and close at your press; items move into their new places, and a new part's state file
is written, at the project's next fold. A project holds at most five open parts, and a part has no parts of its own.
The project command lists the open parts; the subprojects word lists every part, closed ones with their summaries, and
what waits for the next fold. Closing the project closes its open parts with it, each with its own summary.

## The fold

The fold runs after up to about two hours of the owner's silence (just before the provider's cache of the last turn
would go cold: a quarter to two on Claude, two hours on OpenAI), when the owner asks for a new topic, when the owner leaves
the channel, or at once when the session grows close to the size where long prompts get expensive. It is one call to
the same model that ran the session, over the same prompt, so the provider's cache from the last turn is read instead
of paid again. The model proposes edits: new short text for the sections that are rewritten each time, additions,
changes and retirements of numbered items, new records for the registers, log lines, and which few turns to keep
word for word into the next session, and two or three sentences on where the conversation stopped, which open the
next session as a reminder (not as a message of the owner's) so the first answer after a pause picks up the thread.
Code applies the edits, rebuilds the state file from the template's section
list and checks the result before anything is written: every heading present in order, nothing lost by accident, the
size within its cap, every item number accounted for. An answer that cannot be read or fails a check is shown back to
the model with what was wrong, at most twice, in the same request, so the next try reads the conversation from the
same cache at about a tenth of its full price; when the first call did not read most of its input from the cache,
there is no second try, since it would pay for the whole conversation again without knowing it would help.

A fold that succeeds with nothing to report posts nothing, and the next session simply continues in context. A
failure is first the system's problem: the fold is retried, the previous files stay, and the session keeps growing
until a fold succeeds. The owner is told only what retrying cannot fix, in the project's own channel (the main chat
only for a project that no longer has one), and never once per attempt: when the project cannot fold at all (a
missing baseline of its registers, files grown past what one save holds, the workspace refusing a write), once for
each reason in each session generation; when one stored fold answer can no longer finish, once for that answer and
reason; and, after a fold that repaired a defect or left a file as someone else had just changed it, one note listing
what it did. A fold whose answer still could not be applied writes nothing and alerts the operator, not the owner;
the next trigger folds afresh. A fold may also propose a new brief or rules (below).

Why it is built this way. A model asked to rewrite a whole document shrinks it and loses detail; edits by stable
number, checked by code, do not. Anything derived from dates or counts (the passport, what is due, review dates) is
computed by code, never left to the model's text.

## Who writes which file

- **The state file** is written by the fold only. Creation copies the type's starting skeleton, and attaching a
  module only inserts the module's empty sections; everything else in it is the last fold's work. Neither the
  assistant nor the owner edits it directly: whatever should change in it goes into the conversation or the registers,
  and the next fold carries it in. Its brief is the owner's own text and the fold never writes it; the owner changes
  it by saving a draft (below).
- **The log and the transcript archive** are the fold's too. The fold appends each session's dated, tagged lines to
  the log and writes each archive part once; the assistant can read both but may not write either.
- **The owner's rules file** holds the owner's own lines for the project, and only the owner changes it: no model and
  no background step writes it. A project without it simply has no rules of its own.
- **The registers and notes** are written by the assistant while it works; the fold adds what was missed and repairs
  what a check flagged, by record number, never deleting.

## How the owner changes the brief and the rules

The brief and the rules steer every later session, so the assistant never writes them; it only drafts. When the owner
asks for a change, or settles in the project channel something the brief or the rules should say, the assistant
prepares the whole new text; the fold may propose one too after reading the session. The owner gets, in the project's
channel, the new text as a file, a line saying why, and a save command with a Save button. Nothing
changes until the owner presses Save or sends the command; the new text then holds at once: the assistant's answer to
the press quotes it, and that answer stays in the conversation, so the assistant follows the new text for the rest of
the session. The project's standing instructions take it in at the next fold, so the save does not make the rest of the
session more expensive. A draft is refused before it reaches the owner
when it is empty, too long (the brief 4,000 characters, the rules 8,000), the same as the current text, would break
the state file, or fails the safety check; a save is refused when the text was changed after the draft was made, and
an unused draft expires after a week. Why it is built this way: the decision record listed at the end of this page.

## What other people in the channel see

Other people may be members of a project channel: a tutor, a colleague, a family member. Everyone in the channel reads
what the assistant writes there, so the bind refuses a direct message, a group conversation, the owner's main chat
and a channel that anyone else uses as their main chat. The owner must have chosen a main chat first, so reminders,
daily reviews and alerts always land outside the workroom. What concerns the project itself (the fold's notices,
the drafts of the brief and the rules) is posted in the workroom, so its members see it too; only the owner's own
click or command saves a draft. A check of the channel itself (public, shared outside the
owner's workspace; the bind reply then says how many others are in it) is built but off by default: the owner ruled it
out of project scope, and a general channel-visibility feature for every channel will be designed separately. The
owner switches it on with a deploy setting (see the deployment guide); until then the assistant makes no claim about who
reads the channel, so choose a private one.

A message from another member who may use the assistant is kept in the project's session as context, labelled with
the author's name, and is never answered. The fold reads it as another person's words, never as the owner's decision.
Such messages are kept only while the project's owner is active and allowed in.

## Limits

- Slack only; a project channel is bound by a command in a channel that is not the owner's main chat.
- No life facts are learned in a project channel, and the assistant does not offer to save memories there.
- A sharing of the owner's position is refused in a project channel, as in any bound channel.
- The assistant in the main chat or on a call can read a project's files when asked, and the archive too; another
  project's work cannot, and nothing is pushed from one channel into another.
- Not built yet: the owner typing the rules or the brief directly (they change only by
  saving a draft), the Work and Case types, a mechanical cut if folds keep failing, removing a project's
  data on account deletion.

## Where to start reading

- The design and its deltas as built: `docs/10_rfcs/PROJECT_CHANNELS_RFC.md`.
- The record, the session and its generations: `src/domain/project.py`; the store: `src/adapters/firestore_project_store.py`.
- The command: `src/domain/project_command.py`, `src/services/project_command_service.py`.
- The fold: `src/services/project_fold_task.py`, `src/agents/project_fold_agent.py`, `src/domain/project_fold.py`.
- Types and modules: `src/skills/projects/`, `src/domain/project_composition.py`.
- Decisions: `docs/04_solution_strategy/decisions/project_provenance_key_per_generation.md`,
  `prompt_cache_lifetime_class.md`, `project_fold_data_safety.md`, `project_owner_only_files.md`,
  `project_binding_safety.md`, `project_owner_texts_by_draft.md`, `project_workspace_gate.md`, `workspace_cases_root.md`.
- The awaiting-answers list: `src/domain/project_awaiting_answers.py`, `src/services/project_awaiting_answers_service.py`,
  `docs/04_solution_strategy/decisions/awaiting_answers_list.md`.
- The owner's texts: `src/services/project_text_service.py`, `src/infrastructure/project_text_tools.py`.
