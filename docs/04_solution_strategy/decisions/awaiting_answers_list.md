# The awaiting-answers list: the bot's short-term memory of what it asked and waits on

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-07
**Status:** Live in project channels, except those of a type with a room of its own (a course, 2026-12-25): its records say
what is open, so its runs have neither the tool nor the part (`course_own_room.md`). The fold still sweeps older entries
**Scope:** `src/domain/project_awaiting_answers.py`, `src/domain/project_awaiting_answers_texts.py`,
`src/services/project_awaiting_answers_service.py`, `src/adapters/firestore_project_awaiting_answers.py`,
`src/infrastructure/project_awaiting_answers_tools.py`, the sweep in `src/services/project_fold_task.py` and
`src/domain/project_fold.py`, the part in `SmartResponseAgent`, the export.

## Problem

Between turns the leading model keeps nothing in mind. A question it put to the owner, or an async call it started
(a task for a worker, a deep research, a video), is answered or delivered runs later, in a long conversation, often after a
fold has condensed it. By then the model has lost why it asked and what it meant to do with the answer: it asks again,
chases what is already settled, or misreads a delivered result. The project's files cannot carry this: they are the
owner's long-term record, written by the fold from what the conversation plainly says, and a question to the owner or
a pending call is not a fact of the project.

Owner, 2026-12-07: the list is memory in the sense of RAM against HDD, and the one who asks writes the entry, because only the asker knows at that moment why it asked.

## Decision

1. **A list the bot writes and the fold sweeps.** In a project run Smart has the tool `awaiting_answers`. Each question
   put to the owner and waited on, and each async call whose result comes later, is recorded by the model itself at the
   moment it asks or starts: `asked` (owner or async-call), `question`, `why`, optional `check_on`. Only the author knows
   the purpose, so only the author writes it.
2. **Every project run shows the open entries**, as a turn-local part "What you asked and are waiting on" (never stored).
   The sentence "record first" is in it only when the tool is declared in that run; an unreadable list gets its own text.
3. **The bot never closes an entry.** The fold is shown the open entries and returns `awaiting_answers_outcomes`
   (`answered` / `not-needed`, with a short note). Code settles only ids the fold was shown, after the files landed and
   before the cut, best effort: an error there never holds the cut back, the next fold sweeps again. A close fold closes
   the rest. Settling is idempotent per fold and cancels the entry's reminder.
4. **A check day is code's job.** With `check_on` code sets a project reminder at 09:00 owner-local that names the entry
   id, and links it to the entry. The model sets no second reminder.
5. **Storage apart from the record.** A subcollection under the project record, ids from a counter, at most 20 open
   entries and 200 characters per text. Closed entries stay; the whole list is in the owner's data export.
6. **Nothing is copied into the project's files.** The fold writes `state.md`, the log and the registries from the
   conversation as before; the list only informs it which questions were open.

## Alternatives

- **A reminder as the record.** The project reminder already brings a thing back on a date. Rejected: a reminder is
  about a date, the entry is about a purpose and an addressee. Many entries have no date at all (a question to the owner
  has no due day), a reminder is cancelled or fired and gone, and the reminders list is the owner's, shown to him, with
  his rules; the bot's working notes do not belong in it. The reminder stays what it is: the optional wake-up of an entry.
- **Fold-only extraction.** Let the fold read the session and write the open questions into `state.md` or a registry.
  Rejected on two counts. The fold sees the session after the fact, and only the author knows why a question was asked,
  so a fold would guess the purpose. And it makes the bot's private bookkeeping a project record, which the owner then has
  to read, correct and own: the very mix the RAM and HDD split is meant to prevent. The fold still has a part, the
  judgement that an entry is settled, because it sees the whole conversation after the answer.
- **A close action for the bot.** A tool call to cross an entry off. Rejected: the model closes too early (a half answer),
  too late (never) or forgets, and a model that closes its own entries would need the rule how to judge an answer in every
  turn's prompt. One sweep with the whole session in view, by a call that cannot be skipped by an unrelated turn, is simpler
  and keeps the cost out of the turns. The price is that an answered entry stays listed until the next fold; the standing
  rules say so, and the model reads the conversation before it chases.
- **The name.** The first names, a "question log" or "pending questions", fit only the questions to the owner and
  invite using the list as a task list. `awaiting_answers` names the one thing that holds for both kinds: the bot has
  started something and an answer is on its way. It is a list, not a log: entries leave it.

## Consequences

- The list is short-lived by design; the cap of 20 open entries is a symptom guard: a model that fills it records
  what is not an awaited answer, and the refusal says why.
- Two token texts ship by upload after the deploy: the standing rules (the why of the list) and the fold token (the outcomes).
  Until the fold token is uploaded the sweep finds no outcomes and entries stay open; nothing breaks.
- A generation whose stored prefix predates the tool has no tool until its next fold; the part still shows the open
  entries, without the record-first sentence.
- The export carries the list (`projects/awaiting_answers.jsonl`), so the owner's data copy is complete.
- A change to the boundary (what may be recorded) is a change to the tool description and the standing rules text, not
  to the storage.
