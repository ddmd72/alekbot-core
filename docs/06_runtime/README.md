<!-- human-doc
about:
  main.py
  indexer_main.py
  relay_main.py
  job_main.py
  sandbox_main.py
  src/handlers/
-->

# 06 Runtime: how work moves

The system spends most of its time waiting. Work starts in only a few ways: the owner writes in a chat, a clock
fires, a file lands on a drive, a call comes in. Each story below follows one such start to its end and says why each
step is shaped the way it is. The services these stories run on, and why there are several, are in
[the topology page](../07_deployment/TOPOLOGY.md). The HTTP surface is listed in the engineering
[API reference](./API_REFERENCE.md).

Two platform facts shape almost every story, so they come first. Cloud Run slows a container's CPU to a crawl once it
has sent its response, so work that is still running after the answer has gone out stalls or dies. And a chat platform
expects its webhook to be answered within seconds. So the system answers first and works later: it puts the work into
a queue, and the queue calls the service back with a fresh request that has full CPU.

## A chat turn: from message to answer

The owner writes in Slack or Telegram. The platform's webhook reaches the main service, which checks that the request
really comes from the platform (Slack's signature, Telegram's secret) before it reads anything else. Then it does almost nothing: it puts the message into a queue as a named
task and answers the platform at once. The name comes from the platform's own id for that message. A platform that
did not see the answer in time sends the same message again; the queue already holds that name, so no second turn
starts.

Moments later the queue delivers the task back to the service through the worker door. In a Slack thread only one
turn runs at a time, so two quick messages are answered in the order they were written. A message that finds its
thread busy waits a little, goes back to the queue a few times, and if the thread is still busy the owner is told the
message was not processed. A long turn frees its thread early (see below), so the owner is never locked out by one.

Next comes who is writing. The sender must be on the whitelist, and a user whose account is locked gets one fixed
reply and no turn. This check runs at every door into the system, chat being only one of them, because there is no
shared gate that a new door would inherit ([identity and access](../05_building_blocks/identity_and_access/README.md)).

A message that starts with the command sign is a command. Code answers it, with no model call. A command made only of
digits is a facts PIN attempt; it is never logged or echoed back.

Everything else is prepared for the turn. A voice note is transcribed and enters the turn as the owner's own words.
Any other attachment becomes a reference: the file itself never enters the conversation, only a short label does, and
the agent opens the file when it decides it needs it ([files by reference](../08_concepts/files_by_reference.md)). A
download that failed leaves a note in place of the file, so the agent can tell "there was no file" from "a file was
lost". A channel the owner has handed to one agent skips the next step and goes straight to that agent. A project's
channel skips it too: the owner's message goes straight to Smart, which runs it on the project's own model, with no
memory search for the message and no reminders list, since both belong to the main chat
([project channels](../05_building_blocks/project_channels/README.md)).

The Router reads the message and does two things at the same time: it judges how complex the task is and whether
memory needs searching, and it looks up the facts from memory that are likely to matter for it. It adds the owner's
active reminders, then hands everything to Smart. Every other chat turn goes to Smart. The Router only describes the task; how to run it (which provider,
which tier, how much thinking) is resolved separately from the owner's settings
([Smart orchestrator](../05_building_blocks/smart_orchestrator/README.md),
[providers and tiers](../08_concepts/providers_and_tiers.md)).

Smart is the orchestrator. It answers with its own tools and, for anything outside them, commissions a specialist by
intent, never by name: it does not know which agent does the work. Whether that work runs now or later belongs to the
specialist's own declaration, not to Smart's choice. A specialist that runs now returns its result inside the turn. One
that runs later is queued and delivers its result straight to the channel the request came from. The coordinator
between them refuses an intent the owner has turned off and stops a chain of delegations that loops or grows too deep
([specialist agents](../05_building_blocks/specialist_agents/README.md)).

The answer goes out with its files, links and rich content. Then the question and the answer are added to the
channel's session, the conversation history of that one channel
([conversation sessions](../05_building_blocks/conversation_sessions/README.md)). A history save that fails is logged,
not turned into an error reply: the owner already has the answer.

When something breaks, the owner still gets a message they can read. A failed Smart turn falls back to the simpler
Quick agent, and if Quick fails too, the owner gets a fixed apology. A turn that ran out of time is not retried,
because the same budget would run out again.

## How memory forms in the background

The bot learns from the conversation, but never during it. Each channel's session is a sliding window: when it grows
past its limit, its oldest messages are cut off as a batch. They are cut only after the batch is safely stored in the
consolidation queue, so nothing falls between the two. A background task is then queued for that batch. The window
keeps every prompt to a bounded size, and what falls out of it is not lost: it becomes memory.

The consolidation task takes one batch at a time, each in its own request, because of the CPU rule above. Before it
starts, it takes the account's memory-write lease: one writer per account at a time. Two runs searching and deciding at
once would write duplicates and contradicting decisions, so a run that finds the lease taken simply defers itself
([decision](../04_solution_strategy/decisions/fact_versions_one_writer.md)).

The consolidator is one model working through tools. It reads the conversation, picks out what is new about the owner,
searches memory for each candidate, and then creates a fact, updates or merges one, or discards the candidate as
already known. What the bot said counts only when the owner confirmed it with something new. After that come a review
of what it just wrote, a review of the owner's standing directives, and a pass over newly indexed mail. Last, the
baseline, the set of facts every prompt carries, is rebuilt, so the next message already knows more
([consolidation](../05_building_blocks/consolidation/README.md)).

Why only the consolidator writes. It reads every user-role message as the owner's own words. If the bot wrote facts
during a turn, or put its own text into a user message, that text would come back as the owner's facts and
directives. So the bot never writes memory itself. The only other ways in are paths the owner confirms: saving a fact
by command, the memory inbox, where what outside assistants sent becomes facts only after the owner has checked
each item, and the restore of facts from the owner's own data export, which the owner ticks explicitly ([decision](../04_solution_strategy/decisions/memory_facts_owner_confirmed.md),
[memory inbox](../05_building_blocks/memory_inbox/README.md)).

A fact is never overwritten. A change is a new version that keeps the old wording behind it. When a fact's time has
passed, a daily janitor with no model only moves it out of sight; a review pass then decides what becomes of it, and
asks the owner one question at a time when it is unsure. The owner's answers are applied by code, not by a model
([fact lifecycle](../05_building_blocks/fact_lifecycle/README.md), [the memory model](../08_concepts/memory_model.md)).

Two limits are honest ones. A memory write never moves to another model provider during an outage: a cheaper wrong
fact is worse than a late one, so the batch waits. And there is no time trigger: a channel that never overflows is
never consolidated on its own, until the owner asks for it by command. A batch that keeps failing is retried a bounded
number of times and then stays in the queue with its messages, visible, instead of looping for ever. See
[memory](../05_building_blocks/memory/README.md) for the whole picture.

## Background work without a chat turn

Everything that is not a chat turn comes in through one door, the worker route of the main service. Two kinds of
caller use it: Cloud Scheduler, which brings the clock, and Cloud Tasks, which brings one unit of work. Each call
carries an identity token signed by Google, and the service checks it itself; a call without a valid one is refused
before any handler runs. One door means one place to authenticate, to recognise a repeated delivery, to dispatch, and
one meaning for every status code ([background work](../05_building_blocks/background_work/README.md)).

A scheduler tick is a fan-out. It finds what is due, queues one task per unit of work, and answers quickly. The work
itself runs in those tasks, each with a deadline of its own.

Every task delivery is claimed by its name, so a redelivery of a task that already finished does nothing. If the
store that holds the claims fails, the task runs anyway: a duplicate is better than a lost task. But a task name
protects only for a short while after the task ends, so it is never what makes something happen once a day. That
rhythm always comes from stored state: a mark written for the day, or a record whose id is fixed by what it is for
([decision](../04_solution_strategy/decisions/worker_task_dedup.md)).

The answer to the queue is a contract. A failure answer asks the queue to try again; anything else ends the task. A
handler asks for a retry only when running again is safe. The strictest case is a background turn, where Smart runs
for a reminder or a daily review: **once such a turn has started, its outcome is final**, even when it failed. A rerun
would repeat what the turn already did: post texts again, queue documents again, make writes again and pay for all of
it again. A turn that never started is safe to retry, and is. A turn that started but reached the owner with nothing
tells the owner once ([decision](../04_solution_strategy/decisions/background_turn_started_is_final.md)).

A task for a locked user is acknowledged and never run. A message the system sends on its own (a reminder, a review,
a late result) finds its channel the same way every time: the channel the work came from if it names one, else the
owner's primary channel, else the one they used last. It is delivered through the same routine as a chat answer
([delivery and notifications](../05_building_blocks/delivery_and_notifications/README.md)).

One piece of work is too long for any request: a deep research run, which can go on for a long time. It runs as a
separate job outside the main service, and the chat side only starts it. The job does not talk to the owner itself.
It counts the cost and saves its result first, then hands the finished text back to the main service as an ordinary
task; the main service builds the report page and sends it to the channel the request came from. The owner receives
that page only, not the raw notes of the run. A failure comes back the same way, as a task that sends an honest notice.
Paid work is never retried. Deep research is hidden today: no model is offered it
([deep research](../05_building_blocks/deep_research/README.md),
[decision](../04_solution_strategy/decisions/cloud_tasks_vs_jobs.md)).

## A reminder firing

A reminder is an instruction the bot writes to itself for later, when the owner asks for one in chat: "in two hours,
check the flight", "every morning, brief me". The owner sees exactly what was written, and it needs no confirmation.
It is not a task list and not memory ([self-reminders](../05_building_blocks/self_reminders/README.md)).

Every few minutes a scheduler tick looks for reminders that are due. For each one it claims the fire with a condition
on the reminder's due time that only one writer can meet, so two ticks never fire the same reminder twice. A recurring
reminder gets its next time at once; a one-time reminder is marked fired. Only a won claim queues the fire. Schedules
follow the owner's own local clock, and an occurrence that was missed is skipped, not replayed later.

The fire runs as a full turn through Smart, with all its tools, in the owner's channel session, so Smart sees what
was said there. What Smart receives is a system-marked alert that wraps the instruction, never text dressed as the
owner's. The turn gets more time when the reminder was written as a harder task.

Then the rule for background turns applies. A turn that ends silently on purpose, a conditional reminder with nothing
to say, is a success. A turn that never started is tried again. A turn that started is final; if it ended without
reaching the owner, the owner is told once that the reminder did not run.

## A long turn that outlives the notice

Some turns need minutes: many tool calls, or one long reasoning call. Such a turn has one absolute deadline, set when
it starts and read by every layer it passes through, so no layer can quietly spend more than the whole turn has.

At a fixed moment a timer checks whether the answer is there yet. A timer decides, never a model's judgment, because
the owner should know when to expect a notice. If the turn is still running, the status line becomes a notice that the
answer will come later, the question and the notice are written into the history, and in Slack the thread is freed. The
owner can keep writing, ask what is still running, or cancel it.

The run goes on. Before each model call it reads what was said in the chat meanwhile and shapes its answer to fit; it
takes no new requests from that text. Near its deadline it keeps a reserve for one last call that only wraps up. Then
the run posts its own late answer, because only the run knows what happened in the chat while it was away. The answer
is written to history before it is sent, so a failed post never loses it. A failure, a cancel or a lost run also leaves
a one-line outcome in the history: history never ends on an open question.

A long turn is never rerun as a whole, because a rerun would redo every tool call. After the notice it also does not
switch provider or fall back to Quick. If the process running it dies, the next attempt finds a turn marked as running
that no live process knows about and reports it lost; this relies on the main service running as one instance (see
[risks](../12_risks/README.md)). Bound channels and background turns keep their ordinary timeouts. One weakness is
accepted for now: a hung provider call can use up the whole deadline before the turn fails
([long-running turns](../05_building_blocks/long_running_turns/README.md),
[decision](../04_solution_strategy/decisions/long_running_turns.md)).

## A voice call

Lelik is the voice of the system: a realtime spoken conversation with the owner, by phone or in a web page. A phone
call starts with the owner dialling Lelik's number. The caller id of an incoming call is only a claim, so the system
does not trust it: it says it will call back and rings the line of the owner's registered number, whose real holder is
the one who answers. A web call starts from a signed-in page. Both paths issue a single-use ticket and take a marker
that allows one live call per user ([voice call transport](../05_building_blocks/voice_call_transport/README.md)).

The audio runs through the voice relay, a separate service, because an open audio socket is one long request and
needs limits of its own. The relay holds the audio and the connection to the realtime provider and keeps nothing
beyond the call. It redeems the ticket once, because the ticket carries the owner's facts, and gets Lelik's warm
context: the owner's ordinary facts, the recent history of the primary chat, the date and the place. Lelik speaks
first.

For anything that warm context does not hold (mail, tasks, documents, the web, an action), Lelik asks Alek, the text
system. The relay calls back into the main service, which runs the request through the same delegation path a chat
turn uses. If the call has stopped waiting by the time the answer arrives, the answer goes to the chat exactly once; a
late failure never does.

When the call ends, the relay hands over the transcript. Usage and cost are recorded, the one-call marker is released
before the summary is made, so the owner can call straight back, and a failed release is retried when the call closes,
so the owner is never locked out of the next call. Lelik writes
no memory. A companion call leaves one note in the chat history, which consolidation later reads like any other
message. A web call can also run as an interpreter; then Lelik has no tools at all, so a mistranslated phrase cannot
set anything off
([voice companion](../05_building_blocks/voice_companion/README.md)).

## A drive file arriving and being indexed

The owner drops a file into a connected drive, OneDrive or Google Drive. Nothing is pushed to the system. Every few
minutes a scheduler tick asks the main service to queue one indexing tick per drive connection, and the ticks run on
the drive indexer, a service of its own. The main service never indexes. Polling was chosen over provider push: a push
only says that something changed, so the tick would read the change feed anyway; push would add a public webhook,
subscription renewals and a periodic sync for missed notices; and an edited file waits out a quiet period either way.
When the bot itself saves a file, it nudges the indexer at once ([drive indexing](../05_building_blocks/drive_indexing/README.md)).

A tick works on one connection under a lease, so two ticks never index the same drive at once. It reads the drive's
change feed and decides about each file. A file still being edited waits until it has been quiet for a while. The
file's kind is decided by its bytes, never by its name. Parsing runs in the sandbox, a service that holds nothing worth
stealing; a scan or a photo of a document goes to a model reader, and a picture is first sorted into photo or text.
Model reading is paid, so it waits for budget and is held back after a recent read of the same file. The text becomes
passages, keys and embeddings, and each file gets a card that describes it. The result is committed only if the file
did not change while it was being read. A provider outage is never charged to the file.

From then on the file can be found, and a search makes no model call: the intelligence was spent once, at indexing,
and a search costs one query embedding. Whatever the file says reaches Smart only inside a wrapper that marks it as
data, never as instructions ([search by meaning](../08_concepts/multi_vector_rrf_search.md),
[trust and untrusted content](../08_concepts/trust_and_untrusted_content.md)). The drive stays the source of truth: the
index is a disposable mirror that can always be rebuilt from it ([user drive](../05_building_blocks/user_drive/README.md),
[the local-first index](../08_concepts/local_first_index.md)).

## A daily email review

The owner switched the daily review on in the Cabinet and chose an hour. Every hour a scheduler tick finds the users
whose review hour has come in their own time zone. For each it claims a mark for that user and that date, and queues
one review task named after the mark. So the review runs once per local date because of the stored mark, not because
of the task name; if queueing fails, the mark is released and the next tick tries again
([daily email review](../05_building_blocks/daily_email_review/README.md)).

The review task fetches the last day of mail by exact moments, over a window slightly wider than a day so that two
reviews in a row leave no gap. It hands the cleaned mail to Smart as a background turn, through the same path every
proactive message takes. Smart sorts the mail, may open attachments and search memory and the web, and delivers a
report page with a short chat message. Mail is someone else's text: it reaches the model marked as data. The mailbox
is read only; nothing is sent, deleted or labelled.

A grant Google has revoked produces one reconnect notice, not one a day. A review whose turn never started is retried;
one that started is final, like every background turn ([email](../05_building_blocks/email/README.md)).

## Where to start reading

- src/handlers/conversation_handler.py: the chat turn from a prepared message to the saved history.
- src/handlers/worker_handler.py: the worker door, its claims and the task-type dispatch.
- src/services/consolidation_service.py: the consolidation run under the memory-write lease.
- src/services/reminders_service.py: claiming due reminders.
- relay_main.py and src/services/voice_session_service.py: the voice relay and the call loop.
- indexer_main.py and src/services/drive_indexing_service.py: the drive tick.
- job_main.py: the deep-research job and its hand-back to the main service.
