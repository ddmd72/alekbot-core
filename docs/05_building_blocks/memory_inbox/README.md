<!-- human-doc
about:
  src/services/memory_inbox_*.py
  src/domain/memory_inbox*.py
  src/ports/memory_inbox_repository.py
  src/adapters/firestore_memory_inbox_repository.py
  src/infrastructure/memory_inbox_triage_scope.py
  src/composition/memory_inbox_setup.py
  src/composition/memory_inbox_mcp_setup.py
  src/web/cabinet_memory_inbox.py
-->
# Memory inbox

## What it is for

The owner talks to more than one assistant. Claude in a browser, Claude Code in a terminal and others learn things
about him in their own conversations, and none of it reaches this bot. The memory inbox is the door through which such
an outside assistant can say "here is what I have learned about the owner", so that the bot can know it too.

The door is deliberately narrow. An outside assistant can only drop a note in. It cannot read memory through this door,
and nothing it sends is treated as true. Everything it sends waits for the owner, who checks each item by hand. Only
then does it become a fact.

What it is not: it is not a second chat, it is not the bot's own memory writing, and it is not a way for an outside
tool to edit or delete facts.

## How it fits

- [remote_mcp_server](../remote_mcp_server/README.md) provides the connection. The inbox is one of its resources, with
  its own permission that is never granted by default. The assistant's own search of memory is a different resource.
- [identity_and_access](../identity_and_access/README.md) and [connected_accounts](../connected_accounts/README.md): the
  account is taken from the credential the assistant connected with, and the owner can see and revoke the connected
  apps in the Cabinet. A revoked app is refused at its next call.
- [consolidation](../consolidation/README.md): the final step is a consolidator pass, which is the only thing that
  writes facts from the inbox, under the same lease as every other memory writer.
- [user_cabinet](../user_cabinet/README.md) is where the owner confirms or rejects each item.
- [memory](../memory/README.md) is the umbrella: facts, and why the bot never writes memory itself.
- [background_work](../background_work/README.md) provides the daily schedule and the tasks.

## How it works

The path of a submission has five stops.

1. **Intake.** The outside assistant sends a list of items. Each is a plain statement about the owner, with how the
   assistant knows it (the owner said it, a document showed it, or the assistant inferred it) and, optionally, when it
   was said and when it will happen. Intake is generous: it cuts what is too long and ignores what is over the daily
   limits rather than failing. There are limits per day for the owner and for each connected app. A new submission is
   stored as received. At that point it is not searchable and not in any prompt.
2. **Triage.** A daily job, at a rhythm the owner chooses, looks at what has arrived. A model, under the account's
   lease, condenses the worthwhile items into candidates: one thought each, in short form, and each marked as new,
   refining, contradicting or duplicating a fact already in memory. It discards the rest, with a reason: already known,
   already waiting, answered before, not about the owner, trivial, or unclear. Triage writes no fact and never changes a
   waiting candidate. A submission that triage keeps failing to decide is eventually discarded as undecided, so a
   poisonous batch ends. When candidates are created, the owner gets one notice with the count and the name of the app,
   never the text.
3. **The owner's check.** In the Cabinet the owner sees one candidate at a time, behind the facts PIN. He can edit the
   text and the times, then say that it is true or not true. Saying it is true attests that it is authentic. It is not
   an order to save. There is no batch approval. A candidate left unanswered for long enough expires.
4. **The wait.** A confirmation starts a short wait. Each new confirmation moves it, so a burst of confirmations is one
   run.
5. **The final pass.** A consolidator pass reads the confirmed candidates as the owner's own statements and applies every
   normal fact rule: it searches, avoids duplicates, makes versions, handles conflicts, sets expiry. It may still
   discard one. The date of the fact is when the owner said it, or else when the assistant sent it, never when he
   confirmed it. When the pass wrote, the retrieval profiles of the account's facts are brought up to date. The new
   facts are searchable once the pass ends.

If the final pass fails, the candidates stay confirmed and are tried again a limited number of times, after which a
candidate is closed as given up and an alert is raised. Closed records are purged after a retention period, and an
open record has none.

## Principles and what must never break

- **External text never enters a chat session.** If it did, the consolidator would read it as the owner's own words
  before he had confirmed it. The inbox is its own store for this reason.
- **Nothing is the owner's word until the owner says so.** Confirmation is per item, by the owner, and attests
  authenticity only.
- **The door is write-only.** No tool lets an outside assistant read memory through the inbox. What it may search is
  governed separately, and what memory returns must never be sent back in.
- **The inbox does not write facts; the final pass does,** under the same one-writer rule as everything else.
- **A decision is a precondition write.** An expiry and a confirmation on the same candidate cannot overwrite each
  other, so one wins.
- **Logs carry identifiers and counts, never the text** of a submission or a candidate.
- **Revocation is immediate.** The grant is checked on every call.

## Decisions behind it

- [memory_inbox_external_submissions](../../04_solution_strategy/decisions/memory_inbox_external_submissions.md)
- [memory_facts_owner_confirmed](../../04_solution_strategy/decisions/memory_facts_owner_confirmed.md)
- [MCP_MEMORY_SUBMISSIONS_RFC](../../10_rfcs/MCP_MEMORY_SUBMISSIONS_RFC.md)
- The full technical map: [ENGINEERING.md](../memory/ENGINEERING.md).

## Where to start reading

- `src/services/memory_inbox_service.py`: intake and the owner's answers.
- `src/services/memory_inbox_triage_pass.py` and `src/infrastructure/memory_inbox_triage_scope.py`: triage.
- `src/services/memory_inbox_final_pass.py`: the final pass.
- `src/domain/memory_inbox.py`: the two kinds of record and their statuses.
- `src/web/cabinet_memory_inbox.py`: the owner's check in the Cabinet.
- `src/composition/memory_inbox_mcp_setup.py`: the connection for outside assistants.
