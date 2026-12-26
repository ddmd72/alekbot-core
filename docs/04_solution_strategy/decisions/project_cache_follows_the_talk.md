# A project's prompt is kept in the cache only while the talk may go on

Human docs: docs/05_building_blocks/project_channels/README.md
User guide: none — nothing the owner does changes; an answer costs less

**Date:** 2026-12-25
**Status:** Built. Extends `project_cache_keepalive.md` and `prompt_cache_lifetime_class.md`
**Scope:** `src/domain/project_cache_schedule.py` (`project_cache_lifetime`), `src/domain/project_turn_keys.py`
(`TALK_FOLLOWS_KEY`), `src/infrastructure/task_execution_resolver.py`, `UserNotificationService.notify(talk_follows=)`,
`ProjectSessionTarget.keep_warm`, `ProjectKeepaliveScheduler.after_turn`

## Context

Every run of a project wrote its prompt to the one-hour cache, and only the owner's own turns were followed by the pings
that keep it for two hours. Both were wrong for runs that code starts:

- **A message the project sends first** (a course's daily message) invites an answer, but no ping followed it. An answer
  after more than an hour wrote the whole prompt again.
- **A run nobody answers** (a plan made in the background, a call's review, the fold) paid the one-hour price for text no
  later request reads. On Claude a one-hour write costs 2 times the input price, a five-minute one 1.25.

## Decision

One question decides both: may the talk go on from this run?

- **Yes:** the owner's turn, and a background run that posted something. Long cache writes, the turn's request frame is
  kept, and the pings run for the same two hours after either.
- **No:** a run started to post nothing (`post=False`), a call's review, the fold, the plan checker. Short cache writes, no
  frame, no ping. A reminder that ends silent was started as one that may post: it writes long, but keeps no frame and
  gets no ping.

Whoever starts a run knows the answer and says it (`notify(talk_follows=False)`); the default is yes, so a new background
run behaves as an owner's turn does. The domain turns the answer into a lifetime class, the resolver puts that on the
execution, the adapter maps it. No agent names a lifetime and nothing outside the adapter names a provider.

The frame's keep-alive interval is the run's own, no longer the one of the run that built the generation's prefix: a plan
run may build it, and on Claude its interval is none.

A frame of a background turn takes the place of the last owner turn's. The fold resends it as well: within a generation
both hold the same prefix. A background run rotated as a whole to another provider keeps no frame: the fold could not
resend it, and the owner's would be lost.

**Known limit.** The idle fold is timed from the owner's last turn alone. A message posted within that time is folded with
the talk, its ping ends (`stale_generation`), and the answer starts on the new generation's cold prompt. It was so before;
moving the fold is a choice of its own.

## How the two lifetimes meet (Claude, probed 2026-12-25 on synthetic text)

- A five-minute request read a one-hour entry whole, and wrote only its own tail for five minutes. So a short run after a
  lesson still reads the lesson's cache.
- A one-hour request read nothing of a five-minute entry and wrote everything again. The documentation says so too ("Mixing
  different TTLs"). So a short run that starts cold and is followed by the owner within five minutes costs more than
  before; the runs above come after a pause or stand apart from the talk, and there it does not happen as a rule.
- A one-hour entry read by a five-minute request was still read whole eight minutes later: the short reader does not
  shorten its life.

## Alternatives

- **Choose by the notification's kind.** A daily message and a plan run share one kind, a call's review shares another with
  a delivered task.
- **One hour for the prompt's start, five minutes for its tail in one request.** The API allows it, but no code knows in a
  talk where the part begins that will not be read again.
- **Ping after every background run.** It keeps warm what nobody will read.
- **Five minutes for every background run.** The daily message is the one run whose prompt is read again an hour later.
