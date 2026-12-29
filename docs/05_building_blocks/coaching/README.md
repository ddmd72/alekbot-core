<!-- human-doc
about:
  src/domain/coaching_hooks.py
  src/domain/coaching/
  src/services/coaching_types/
  src/services/coaching/
  src/infrastructure/coaching/
  src/agents/coaching_plan_checker_agent.py
  src/agents/coaching_call_reader_agent.py
-->
# Coaching platform

**Status: in use by one type, Learning.** The parts a programme needs later (its agenda, the return after a long
absence) are still being built; this page says what the platform is for and why its boundary is where it is. The kernel's rules are in place as plain
rules with no storage behind them: the names everything will be stored under and the shape of every record (a test
keeps those names from changing by accident), what a type must declare and the checks that refuse a type declared
wrong, and the pure rules for a programme's status, its pauses, the silence ladder, sittings and the one daily
message. The store the records will live in is built, and so is the one tool the coach writes them with: each write
names the step it belongs to and its reason, a value the code reads is not written twice by one step on one day unless
it corrects the first, the first two steps cannot end while something a plan needs is missing (the agreed days, a belief the intake places, what only the client can say), and a turn run again on another
provider does not write twice. A sitting left open is closed once its day has ended, when the programme's next run
starts; opening and closing sittings comes with the first type, which is what opens them. Once a day, at the time the client chose, the kernel picks the day's one message (a welcome back after a pause, the one note of a long pause, a small practice the pause allows, every third day of it, a smaller practice after a quiet spell, one comeback line after a week of silence, or the day's practice) and starts it in the project's channel, never more messages a day than the client agreed across all their programmes; a project's reminder made before a pause waits until the pause is over, and the project's status line follows the programme's. A plan saved at a milestone is checked by a second reader that sees the plan and the programme's records but not the conversation, on the same model and thinking level the project is set to; the coach answers each finding before the plan counts, and when the check cannot be made it says so and may ask again. What a type teaches from, its
pack, is content and not code: it is kept in the bot's database, each version whole and never changed, put there by a command of the owner, and the bot reads the packs once, when it starts; a pack it cannot use is left out for an earlier version of the same language, and disturbs no other. A programme works from
its own copy, so a new version reaches it only when it plans its next stage. The tests run all this
on a toy type of their own; Learning is the first type real projects use. The first piece in the code was the seam the bot reaches the kernel through, and all of its hooks
are now called by the bot: what a project's type adds when a run of the project starts, and the tools it brings; the
read-only pages the bot may look at; that a programme's project has such pages; whether a
project's reminder may fire; a project being opened, closed, reopened or given a channel;
and what a voice call is given when it starts. Learning answers four of them with what the bot used to do in its own
code (its record tool, the note on a voice-note turn, releasing the voice tutor when its project closes, the lesson a
tutor call is given); the others answer exactly as the bot did before. The bot also knows a type that its
template marks as coaching: such a type is never a part of another project, a project of it is neither started nor
reopened until its programme is registered, a record file its template keeps for its tool is never edited as text,
and its mode, when the template says so, is changed only by the programme. Learning is the one type marked so.

## What it is for

A coaching programme is a long piece of work with a client: someone wants to reach a goal over weeks or months, and a
coach keeps them moving. Whatever is being taught, the work has the same shape. The coach takes the client in, they
agree goals, the coach makes a plan and has it checked, runs sittings along the plan, checks progress, reviews, handles
pauses and returns, and in the end finishes. Between sittings the coach keeps records and works out every day what is
due.

The platform splits that into two layers:
- **The kernel** does what every programme does, whatever it teaches: the steps above, the records, the daily work of
  deciding what is due, the pauses, the one daily message and the limit on course messages across all of a client's
  programmes. It is written in neutral words (client, coach, programme, unit, sitting, evidence, pause) and never names
  a kind of coaching.
- **A type** is one kind of coaching. It brings its own words, checks, sittings, texts, content and its own tools, and
  plugs them into the kernel through eight declared extension points, nothing else. The first type is **Learning**, a
  language tutor for an unnamed learner; a fitness coach can come later without touching the kernel.

What it is not. It is not a second way of running projects: a coaching programme lives in a project channel like any
other long piece of work, and the project's files stay the working memory the fold keeps. It is not the general
learning module that any project can attach for spaced review: that module stays as it is. And it is not a store of
the client's life: it keeps the programme's own records, which are never erased.

A tutor also needs judgement in the moment. For that Learning has short hints, written from what experienced tutors know:
about the learner, about the answer just given, about the tutor's own work, and about where the lesson stands. Each hint
names its moment in one sentence. On each message a quick pass asks how well each sentence says what is going on, leaving
out those that cannot be true now, such as one about an open lesson when none is open, and picks the strongest: at most one of each kind, a second only when it lies close behind the first, and often none. The
tutor weighs them against the talk. They are never a list of steps to carry out. Some moments are worth a word and no
more, such as slips of typing: they never take the place of a hint, and the tutor is told just that they were there. Each stays in the talk beside the message it came with until the session is folded away, so
the tutor can come back to one it set aside earlier; the newest ones say that they are for the message at hand.
What the tutor noted for itself on each reply, why it wrote it and what it expected, stays there in the same way.

A lesson is measured in the client's messages, not in minutes. Each part of its plan says how many it is meant to take,
code counts how many it has had, and the coach sees both at every message. So one that has gone on too long is
noticed while there is still room for the rest.

Some moments nobody could read from the message, such as a word that has kept failing for days, or a free day with
nothing to repeat. There code counts the fact, and only while it stands is its hint among those to pick from. In this way a hint can also
reach the one message a day that the programme sends first. That message is now written from the same picture of the
course a conversation has: what comes next and what was left, what is due, the homework, the dates ahead. And between
sittings the coach sees what the client asked to work on, so that the next plan can take it up. Each such wish stands on
its own, until it is met or taken back. And on a day agreed for a sitting the message comes even when there is nothing to
practise: the invitation is reason enough, also between two units, when no next step is planned yet.

What the client is to do after a sitting does not depend on how the goodbye went. The coach writes it as the sitting ends,
and it comes as a message of its own once the client has been quiet for a few minutes. If they go on instead, or begin another
sitting, it waits, or the coach gives it in the talk.

In Learning the client also talks with a voice partner. For a call that finds out how they speak, the coach writes in
steps what to ask. A call the client sends in is first read whole, to mark where the client did not follow the partner, and then
reviewed; if that reading fails, the review goes ahead without it. The call that
finds out how they speak is read in the same minutes for every form and phrase the client used, so the course's map shows what they can say beside
what they can write, and less of it has to be shown again.

The larger plans, the way to a goal and the next unit, take minutes to think through. Nobody waits for them: the reply goes
out, and the coach makes the plan on its own right after, as it also answers what an independent check found in one; with
a sitting open, once that has ended. The client
is not told of it. Who writes in those minutes is met with recall and talk, or with the unit already under way, and learns what
matters about the plan when the next sitting begins. If the plan does not come about in three tries, the coach makes it in
the conversation, as before.

A goal can fall away in the middle of a unit, and then the steps still ahead were made for something that no longer counts. The
coach asks once what takes its place and by when, and with the answer the steps ahead are redrawn the same way, after the
reply or after the sitting that is open. The next sitting is already of the new goal. Until the answer comes, no sitting begins
with a step made only for the old goal, and the daily message does not name one: a step that serves anyway takes its place,
and if there is none, the steps are redrawn for the goals that still stand. What the client should hear of all
this, how long the way is, where a new unit leads and what changes for them, is not lost if they write about something else first: until the next
sitting opens, the coach is reminded that it has not been told.

The message is for a client who is not there. While a sitting is open or the two are still talking, it waits (as it does for a plan being made) and is tried
again an hour later, but never late in the evening: then the day passes without it. After a sitting held that day it does not come at all, and what is due waits for the next day. A day
on which nobody was invited is never held against the client as a missed one.

## What the coach has in front of it, and what it opens

Under every message the coach gets a summary of where the programme stands: the next sitting whole, what is due, what
waits. A type can add how each thing the next sitting names stands with the client, in whatever sitting that showed: a
Learning tutor reads there how a phrase was marked and on which days it came right or wrong, in writing and in speech.
Everything longer stands on a page the coach opens when the step it is at calls for it: the plan of the unit under
way, and any reference text of the type. Learning's is the page of the mistakes people of the learner's first language
usually make up to the learner's level, each group with how loudly to correct it. The instructions of a course say that
these pages exist and what each is for, and the text of each step says which of them to read first. So a page is read
fresh, with a plan changed an hour ago or a level found today already in it, and nothing is carried through every
conversation in case it might be needed.

What the coach means to do in the sitting that is open is a smaller plan of its own. A type can ask for it when a sitting
opens: a reason and up to eight parts. It then stands whole in the summary under every message until the sitting closes,
with whatever the coach changed on the way, so a later reply sees what was decided at the start and nobody has to
remember it. It binds nobody: the order stays free, and the plan can change. Learning asks for it in a lesson.

A plan does not say what became of it. So with every answer the coach also says how each part stands: not reached, in
work, or finished, and then whether the client did it alone, with help, or it did not come right. The client never sees
this. Code keeps it with the sitting and shows it under the next message, next to what was answered and what still has no
answer. If one reply forgets it, the last known state stays, the next message says so, and the next reply puts it right.
A part called finished with no answer on record is shown as just that: code points at the gap and changes nothing. After
the sitting closes, one line remains: how many parts were finished, and what the others came to. If the state cannot be
stored for a moment, the client gets the answer all the same.

A long conversation is condensed from time to time, at a pause or when it grows too long, sometimes in the middle of a
sitting. The coach who answers next has read none of it. The records say what is planned and what was answered, but not
how the talk went: what the client was just asked and how much of the answer they had been given, what came by itself and
what only with help, which way of explaining is used up, what the coach meant to do and did not. So the step that condenses
writes a status of the sitting. For that code gives it what the records hold at that moment: the last sitting with its plan
and how each part stands, and every fact code counts for a hint, those never shown included. The coach then sees the status
at every message until the next sitting has been condensed. Code writes the day on it. A stretch with no sitting in it
leaves the old status as it stands, under its own day, and adds beneath it what came since, so an old status is neither
lost nor made to look new. If the records cannot be read just then, the conversation is condensed all the same, and the
coach is told nothing false.

The same step may also note what the coach left out. In a sitting the coach leads and notes at once, and an answer can
stay off the record. Where a type allows it, the step names such an answer and quotes the client's own words. Code writes
it down only when it can tell that they stand in that message once and were typed, not dictated, and when the type's own
rules let it through; anything else is dropped. What is noted so belongs to the moment of the message: a sitting already
closed is not judged a second time.

Sittings end before everything is done, and plans change. What was planned and not reached used to live in the coach's
memory only. Now code works it out from the records, for a type that asks for it: which things the plans named and no
sitting settled, why each is open (never taught, never tried, tried without success, missed since it last went well,
or answered only outside a sitting), and on how many days a sitting passed it on. What once went well stays settled
after a break; whether it held is asked another way. The coach sees the short form under the first message of a talk
and the whole list on a page. It is a hint for the next plan and not a debt, so the client is never shown it and
nothing is refused because of it. For a thing that comes back a third time the coach is told what the next plan can
do: take it another way, put it into the unit's closing line, or let it go with a reason. Units begun too long ago to
be read whole are counted and not judged, and when it is the unit in progress, the coach is pointed to its plan. Code
only refuses to let go of what the plan still needs. Learning asks for it.

## Why the boundary is where it is

The Learning proof of concept showed what a tutor needs, but its code is woven into general files: the general project
record, the project store, the workspace service and Smart all carry Learning parts. A second kind of coaching built the
same way would weave in a second set. So the platform is built the other way round: the general parts are cleaned
first, then the kernel and Learning are built in their own folders, and a type can only plug in through the declared
points.

Tests hold that boundary, so it does not depend on care:
- **An import wall.** The kernel never imports a type; a type reaches the kernel only through one public door and never
  imports another type; the rest of the bot reaches the kernel only through a small set of hooks it calls, and no part
  of the bot imports a type at all, except the wiring that plugs the types in at startup.
- **No type-certain names in the kernel.** The kernel may not name a type's project kind, its prefixed names or its
  package. A bare word that a type shares with something general is not banned.
- **No new import cycles.** The cycles that exist in the code today are listed, and the list may only shrink.
- **Stored names frozen.** Every name the platform stores is listed, by namespace; once the first programme runs, a name
  may be added but never changed or removed, because records are kept for ever.
- **The kernel's own tests run on a toy type only**, so a change inside Learning can never break them.

## How it fits

- **The types' own folders.** A type's code lives in folders of its own, apart from the rest of the bot. Learning's
  code was gathered there step by step: its pure rules first, then its services (the voice tutor's binding, the
  call sent to the project and its review, the lesson call kept in the inbox) and its record tool, and last what the
  bot still did for it in general code (writing its words ledger, offering its record tool, the voice tutor's lesson
  setup). A type also says in its own template which record files its tools write, so the bot keeps no list of a
  type's tools. Each step moved code without changing what it does, so nothing a person uses changed.
- **Project channels.** A programme is a project of a coaching type; the channel, the session and the fold are the
  project channel's. See [project channels](../project_channels/README.md).
- **Background work.** The daily run is an hourly tick that claims each programme's day once and hands it to a queued
  task. See [background work](../background_work/README.md).
- **Self-reminders.** The client's own reminders keep firing during a pause; the course's own messages go quiet. See
  [self-reminders](../self_reminders/README.md).
- **Voice companion.** Learning's calls with the voice partner keep running in the voice service, which never meets the
  kernel. See [voice companion](../voice_companion/README.md).

## Scope and the start

The Learning proof of concept is not kept running beside the new type (no dual mode), and a new Learning project starts
clean: nothing is imported from proof-of-concept projects. Those projects stay closed: one of them cannot be reopened,
and one left open without a channel cannot be given one, because it has no programme to go on with; its files stay
readable.
The safety hold for injuries stays out until a fitness project needs it; its place in the design is kept.

## Where to start reading

- The design: [COACHING_PLATFORM_RFC.md](../../10_rfcs/COACHING_PLATFORM_RFC.md) (§0 in plain words, §4.1 where every
  piece lives, §7 the enforcement tests, §13 the build plan).
- The decisions D1–D7: [coaching_platform_no_dual_mode.md](../../04_solution_strategy/decisions/coaching_platform_no_dual_mode.md).
- Why the unit's plan and the reference texts are pages and not part of the instructions: [coaching_texts_read_from_pages.md](../../04_solution_strategy/decisions/coaching_texts_read_from_pages.md).
- Why the hints stay in the talk: [hints_stay_in_the_talk.md](../../04_solution_strategy/decisions/hints_stay_in_the_talk.md).
- What the fold may write to the records, and why code decides: [fold_writes_type_records.md](../../04_solution_strategy/decisions/fold_writes_type_records.md).
- Why the fold also has to put wrong records right, and how nothing is lost by it: [fold_puts_the_record_right.md](../../04_solution_strategy/decisions/fold_puts_the_record_right.md).
- How the hints are chosen, and why so few: [learning_cards_one_cut_by_title.md](../../04_solution_strategy/decisions/learning_cards_one_cut_by_title.md).
- The Learning type's code, what lives where: [its engineering map](../coaching_learning/ENGINEERING.md).
- The wall's tests: `tests/unit/architecture/test_arch_coaching_wall.py`,
  `tests/unit/architecture/test_arch_coaching_no_type_literal.py`, `tests/unit/architecture/test_arch_no_import_cycles.py`;
  where the kernel and the types live, and the Learning list: `tests/support/coaching_wall.py`.
- The kernel's code, what lives where: [its engineering map](ENGINEERING.md).
- The stored-names file: `tests/unit/coaching/stored_names.golden`; the toy type: `tests/fixtures/coaching_types/toy/`.
