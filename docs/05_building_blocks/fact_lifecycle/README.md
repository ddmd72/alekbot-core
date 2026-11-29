<!-- human-doc
about:
  src/services/fact_lifecycle_sweep_service.py
  src/services/fact_review_service.py
  src/services/fact_answer_service.py
  src/services/fact_review_owner_channel.py
  src/services/fact_question_texts.py
  src/services/interactive_choice_service.py
  src/services/profile_question_answers.py
  src/services/cabinet_fact_service.py
  src/domain/fact_expiry.py
  src/domain/fact_lifecycle*.py
  src/domain/fact_review_*.py
  src/domain/fact_update_lifecycle.py
  src/domain/fact_profile_answer.py
  src/domain/profile_*.py
  src/domain/interactive_*.py
  src/domain/choice_outcome.py
  src/domain/due_fact.py
  src/ports/fact_review_store.py
  src/ports/fact_lifecycle_counters_port.py
  src/ports/interactive_message_port.py
  src/ports/choice_handler_port.py
  src/adapters/firestore_fact_review_store.py
  src/adapters/firestore_fact_lifecycle_counters.py
  src/adapters/plain_text_interactive_message_adapter.py
  src/adapters/slack/interactive_message_adapter.py
  src/adapters/slack/interactivity_route.py
  src/infrastructure/fact_review_scope.py
  src/infrastructure/interactive_message_router.py
  src/composition/fact_*.py
  src/composition/memory_setup.py
-->
# Fact lifecycle

## What it is for

Most facts are true for a long time. Some are not: a trip next week, a document that expires in the summer, a plan, a
phase of life. If memory kept them current for ever, the bot would one day tell the owner about a trip that already
happened as though it were still ahead. The fact lifecycle is how memory notices that a fact's time is up and decides
what it has become.

Three things happen, one after another:

1. When a fact is written, an expectation of its life is stored with it: it ends on a date, or it should be looked at
   again if the owner does not mention it, or it simply stays.
2. A daily job hides facts whose time has come. It decides nothing about their content.
3. A review decides what each hidden fact is now, and when it cannot tell, asks the owner, one question at a time.

What it is not: it is not how facts are written in the first place (see [consolidation](../consolidation/README.md)),
and it never deletes. A fact that was true stays as history.

## How it fits

- [consolidation](../consolidation/README.md) sets the expectation of a fact's life at the moment of writing, and shares
  the per-account lease with the review.
- [memory_search](../memory_search/README.md): a hidden fact leaves the baseline, the prefetch and the search together.
- [background_work](../background_work/README.md) provides the daily schedule, the review task and the deferral when the
  lease is busy.
- [conversation_sessions](../conversation_sessions/README.md): a question to the owner is a pair of messages in his main
  chat, so the owner's reply is read where he already talks.
- [chat_platforms](../chat_platforms/README.md): questions go out through the chat platform, with buttons where the
  platform supports them and with digits where it does not.
- [user_cabinet](../user_cabinet/README.md) shows hidden, waiting and recently closed facts and lets the owner answer
  in bulk.
- [observability](../observability/README.md): the janitor posts one morning line to the operations channel.

## How it works

### Expectation of a fact's life

The consolidator decides, for each fact, one of three things. It ends on a date: the last day on which it holds. Or it
has a horizon: if the owner has not said it again within that span, take a look at it. Or it has no end: the fact is
history, or stable, or a rule. Code turns the decision into a precise moment, counted at the end of the owner's local
day so that daylight saving cannot move it.

A decision that would be due at once is refused, since the fact would be stale on arrival. Directives and principles
never expire.

### The janitor

Once a day a job with no model in it looks for facts whose time has come. It does one thing: it moves them from
current to stale, which hides them from every reader. It never deletes and never archives, and it never reads the
text. A fact with no recorded expectation is skipped and counted, never hidden.

It has two brakes, because hiding too much at once would blank the bot's memory:

- A per-run cap: oldest first, and the rest wait for the next run.
- A circuit breaker. If an account has hidden facts but no review has succeeded for too long, or too many facts are
  already waiting, the janitor hides nothing more for that account and posts an alert. Hiding more would only deepen a
  backlog that nothing is working through.

It posts at most one line a day to the operations channel with what it did, only when there is something to report.
It enqueues the review when something needs one. A hidden fact, a reply the review has not read, a question past its
timeout, an unfinished send, a due digest and a queued question each qualify. A run in log-only mode shows what it
would do and writes nothing.

### The review

The review runs at most once a day per account, under the same lease as consolidation. It does its work in order.

1. It tidies the book: finishes a question whose send was interrupted, marks a question left unanswered across days.
2. It applies timeouts in code. A question left without an answer for long enough is closed by silence, and what silence
   means was decided when the question was written.
3. It selects a limited batch of facts: those with a reply in words that nobody has read yet first, then the longest
   hidden.
4. It asks a model to decide each one. Every selected fact must end with exactly one outcome, chosen by the first rule
   that applies:
   - **Superseded**: another current fact already says the same.
   - **Revived**: the owner's reply or other evidence says it still holds.
   - **History**: its date has passed. It is rewritten as what happened, what was planned and did not happen, or what was
     planned with an unknown outcome.
   - **Archived**: the owner has said it is over.
   - **Invalidated**: it was never true.
   - **Ask**: nothing above applies.

The model does not get free tools. It can update a fact with a stated basis, ask the owner, answer a profile question
and count words. Code refuses what the rules do not permit and says why. Evidence is required for most outcomes: an
invalidation or rewrite needs another current fact, or a quote from the owner's reply. An archive needs the owner's
word, and a revival needs evidence or a reply. A revival without either is never written; the model is told to ask
instead. A fact the pass cannot decide and has already asked about is left alone.

### A fact is current while it waits

When the review decides to ask, the fact goes back to current. The janitor ignores it while its question is open. The
question never hides a fact, and an unanswered one never silently revives it. The cost is that hidden facts plus waiting
facts are bounded together, and that bound is what the janitor's cap protects.

### Questions, one at a time

There is at most one open question per owner. The next goes out only when the current one is closed or, if the owner
does not answer, on the next local day. There is a daily maximum, and none on a day a delivery failed. Questions go
only to the owner's main chat. If there is none, or it is bound to a companion, the queue waits, and the Cabinet can
still answer it.

A question has a kind that decides its options:

- Whether it is still true, with the options: yes, no longer, never, don't remember.
- Whether a plan or event happened.
- Whether a document, permit or membership was renewed.
- Whether a fine or a debt was paid.

A routine invoice is never asked in chat. It is rewritten as history with "payment not confirmed" and listed for a tick
in the Cabinet.

A question is a pair of messages in the chat history. The message names the fact as the owner is shown it, offers the
options as numbered choices, and says that a reply in words works too. The message is in the owner's response language;
for languages without prepared texts, the review model provides the wording, and code keeps it only if its checks pass.
The stored fact stays in English.

### How the owner answers

Only a reply to the question message counts, or a click, or the Cabinet. Any other message is ordinary conversation.

- **A digit as a reply.** Taken before any model sees the message, and applied at once by code.
- **A button** in Slack. The click is verified by signature, acknowledged at once and applied by the background worker.
  It must come from the right person on the right message. The same click mechanism also carries the send button on a
  held outside task.
- **Words.** Recorded and acknowledged. The review reads them on its next run and decides.
- **The Cabinet.** A list of waiting facts, one button per deciding option, and a bulk action for one kind at a time.

An answer is applied against the fact exactly as the owner saw it. If it has changed in the meantime, nothing is written
and the owner is told. Applying an answer needs no lease, because every write is a precondition write, and the loser of
a race reports a conflict instead of overwriting.

What an answer does: still true confirms the fact with a new expectation. No longer archives a standing fact and adds a
separate lasting fact that says it ended, in the owner's words; noise is only archived. Never invalidates. It happened,
it did not, paid and not paid are written as history. Renewed rewrites the fact with a new expectation. Don't
remember applies the question's fallback.

### What silence does

Every question carries its fallback, decided when it was written. A question about whether something is still true
revives the fact, with a longer expectation each time silence repeats. A question that is only noise archives it. A
question about a plan, a renewal or a payment writes the "unknown" version as history, so the fact is never asked about
again and shows up in the weekly digest. A profile question has no fallback: silence changes nothing.

### History, not archive

A fact whose date has passed becomes history, a new version at the lowest priority: out of the baseline and still found
by every search. The text is in English, past tense, short, with the date at the precision of the original. Archive is
kept for noise, for an end the owner states, and for the Cabinet.

### The weekly digest

When the review or an answer sets a fact aside, it is remembered. The next time the digest is due, the owner gets one
message that lists them, with the state of each in words, followed by facts that silence wrote as history and open
invoices with a link to the Cabinet. It ends with a line of the people cards and a reminder that to bring a fact back
the owner only has to say in chat that it is still true. A fact set aside by the review can be brought back only by
chat. The Cabinet cannot do it.

### Profile questions

When the retrieval profile is unsure about a place, a person or a date, it asks through the same channel, with the same
one-at-a-time rule and the same ways to answer. Words that code cannot read are passed to the review model, which can
decide the fact from them and resolve the question's point. The answer then flows into the profile.

## Principles and what must never break

- **When unsure, keep the fact and ask.** The system never removes on a hunch.
- **Anything that happened is a fact, and so is an intention.** Past plans become history. They are not archived, and
  they are not forgotten.
- **Hiding is not deleting.** The janitor changes one field, and a hidden fact keeps its text. There is no automatic
  expiry on stored facts, because the deadline is a decision to hide, not a deletion time. Records meant to vanish carry
  their own purge field.
- **Only the system hides.** The model is refused that state.
- **The model proposes, evidence permits.** Each outcome has a required basis, and an unsupported write is refused.
- **Answers are applied by code**, against the version the owner saw, and are never lost to a race.
- **One question at a time**, to one place, with a daily maximum. The owner is not flooded.
- **A reply that cannot be taken falls through to conversation.** Nothing the owner wrote is dropped.
- **Brakes on the janitor.** A cap and a breaker keep a stuck review from turning into mass hiding.

## Decisions behind it

- [FACT_LIFECYCLE_RFC](../../10_rfcs/FACT_LIFECYCLE_RFC.md): the design.
- [fact_expiry_and_janitor](../../04_solution_strategy/decisions/fact_expiry_and_janitor.md)
- [fact_review_and_owner_questions](../../04_solution_strategy/decisions/fact_review_and_owner_questions.md)
- [profile_question_free_replies](../../04_solution_strategy/decisions/profile_question_free_replies.md)
- [fact_versions_one_writer](../../04_solution_strategy/decisions/fact_versions_one_writer.md)
- The full technical map: [ENGINEERING.md](../memory/ENGINEERING.md).

## Where to start reading

- `src/services/fact_lifecycle_sweep_service.py` and `src/domain/fact_lifecycle_sweep.py`: the janitor.
- `src/services/fact_review_service.py`: the review run and its questions.
- `src/domain/fact_review_rules.py` and `src/infrastructure/fact_review_scope.py`: what the review may and may not write.
- `src/services/fact_answer_service.py` and `src/domain/fact_review_answers.py`: applying the owner's answers.
- `src/domain/fact_review_options.py`: the kinds of question and their options.
- `src/services/interactive_choice_service.py`: buttons.
