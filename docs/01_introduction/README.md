<!-- human-doc
about: none
-->

# What the exocortex is

## In one paragraph

Alek is a personal exocortex: an extension of one person's memory and thinking that he reaches by chat (Slack,
Telegram), by voice (a call with Lelik, the voice companion) and through a web page of his own (the Cabinet). It is not
a chatbot that starts every conversation from zero. It remembers what the owner has told it, keeps working on that
knowledge in the background, and answers to the point because it already knows the context of his life, his files and
his mail.

## What it is not

- **Not a general assistant with a memory bolted on.** Memory is the centre of the system, not a feature. Most of the
  design is about what may become memory, how it stays true over time, and how it is found again.
- **Not a product for the public.** It is built for one owner and the few people he lets in. There is no open sign-up:
  a person can register only while the owner's list of allowed people names them, and joins the owner's own account
  only by his invitation.
- **Not a copy of the owner's other services.** His drive, his mail and his task lists stay with their providers. The
  system keeps what it needs to find and understand them, and reads the rest from the source when it is needed.
- **Not an agent that acts on its own.** It does not decide by itself what becomes part of the owner's memory, and it
  does not hand work to outside workers without the owner's word. Where an action leaves the system or changes what the
  system believes about him, the owner confirms it.

## The cycle

The whole system turns around one loop.

- **The owner speaks.** He writes in a chat, talks on a call, shares a file or connects a mailbox or a drive.
- **The bot answers from what it knows.** Before it answers, it looks up the facts, standing rules and files that bear
  on the question, so the answer starts from the owner's own context, not from general knowledge alone.
- **Background work turns the conversation into facts.** Later, without the owner waiting, a background process reads
  what he said and decides what is worth keeping: new facts, changed facts, rules he wants the bot to follow. It keeps
  the history of each fact instead of overwriting it, and when it is unsure it keeps the fact and asks him.
- **The bot knows more.** The next conversation starts from a richer memory. Nothing in this loop needs the owner to
  file, tag or organise anything.

The loop has one strict rule. Memory is formed from the owner's own words and, where he connected it, his mail. Text
the bot wrote, and text an outside
assistant sends in, reach memory only after the owner confirms them. The reason is in
[the solution strategy](../04_solution_strategy/README.md).

## Who it is for

- **The owner.** One person, who is also the only developer. The system is shaped around his life and his habits; every
  default is chosen for him first.
- **The people he lets in.** His list of allowed people names them; each gets an account of their own, or joins his
  account by an invitation, and uses the same doors. They pass the same checks at every entry point as the owner does,
  and a person whose account is locked is refused everywhere at once.

## Goals

- **Remember for him.** What the owner said once should not need to be said again, in any channel.
- **Think in the background.** Work that takes time (forming memory, reading a drive, a long research, a reminder that
  fires later) happens without him waiting, and comes back to him when it is done.
- **Answer to the point.** A short, grounded answer that uses what is known, rather than a long generic one.
- **One mind behind every door.** Chat, voice and the outside assistants he connects see the same memory and the same
  files, each through a door suited to it.

## Quality goals

These are what the owner values most, in order of how often they decide a design question.

- **Memory he can trust.** A fact in memory comes from his own words, his mail or something he confirmed, and
  its history is kept. A wrong fact is
  worse than a missing one, so the system prefers keeping a near duplicate to losing a detail, and asks him rather than
  guessing when a fact may have ended.
- **Privacy.** His data is his. The code is public, so nothing personal ever enters it; his accounts at outside
  services are reached only with his consent; where he is right now is known only when he shares it on purpose; stored secrets are
  encrypted.
- **Honesty about what it does not know.** When a tool fails, it hands the model a plain note instead of a result, and
  when a reminder or other background work did not run, he is told so. The system does not invent an answer to cover a
  gap, and a tool's note never pretends to be his words or a system command.
- **Cost visible.** Model calls are priced and counted against the account, and a day that spends more than expected
  raises an alert, so the owner can see what the system costs him. Cost is controlled by choosing how much model a
  task needs, never by refusing him an answer.
- **Maintainable by one developer.** The structure must stay understandable to one person working with coding agents.
  Clear boundaries, tests that act as the specification and decisions written down with their reasons matter more
  than elegance.

## Where to go next

- [Constraints](../02_constraints/README.md): what the system must live with.
- [Context](../03_context/README.md): who and what is outside the system, and how they meet it.
- [Solution strategy](../04_solution_strategy/README.md): the principles the system stands on, with their reasons.
- [Building blocks](../05_building_blocks/README.md): the parts, one page each.
- [Runtime](../06_runtime/README.md): the main flows told as stories.
- [Glossary](../13_glossary/README.md): the system's own words.
