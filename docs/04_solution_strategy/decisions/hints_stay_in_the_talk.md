# Decision: the hints of a run stay in the talk beside their turn until the fold, for a type that asks for it

**Status:** Accepted (owner); built, not reachable until a Learning project can be created (COACHING_PLATFORM_RFC §13, P18)
**Date:** 2026-12-23
**Changed by:** [learning_cards_one_cut_by_title.md](learning_cards_one_cut_by_title.md) (2026-12-26): what code counts has no list of its own
on the learner's message; its cards are of the list `lesson` and are cut with the others
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 2, "The hints that stay in the talk"; § 16, "Learning's hints")
User guide: none — no user can have a Learning project yet, and the guide does not describe how the assistant picks its hints

## Context

A hint was in the request of one run and gone with it. For a goal or an area that is right: the moment has passed, and
old guidance should not weigh on later turns. In a lesson it loses something. Many hints come with the first message (a
lesson that begins, a word that keeps failing); the tutor may rightly put one aside there, and at the next message it no
longer knows that there was one. The fold, which reads the whole session, never saw a hint either, so it could not say
which had been acted on.

## Decision

- **All of them stay, as they were sent.** Every hint a run's request carried, on the client's message, on the event of
  the run or on a tool result, with the facts counted for it. Nothing is sorted into "for the lesson" and "for the
  turn", judged old, removed or rewritten. A lesson is ten to twenty turns, and the talk itself shows what was done since.
- **The current ones say so.** Their heading names the current turn, and one line says that they are hints and not
  orders, to be weighed from the talk so far. The earlier ones stand under a plain heading: they came with the turn
  above, their facts are as code counted them then, and the line above the facts names the run and the day by the hint,
  so "today" in an old fact is not read as today. It does not say "for that turn only": coming back later to a hint
  that was put aside is what they stay for.
- **After the answer of their turn, not beside the client's words.** The next request must repeat what the turn's own
  request sent up to the client's words, or the provider's cache is lost from there on. The hints of a run stood after
  those words, among parts that are not repeated. Standing after the answer they change nothing that was sent before,
  and from then on they are the same bytes in every request until the fold.
- **A document of their own beside the turn, in the same transaction.** Neither the project's record nor a turn takes an
  unknown field, so a new field on either would make every project of the owner unreadable to an older revision after a
  rollback. That revision never opens the new document. A sequence number is not used twice, so one it leaves
  behind is never read.
- **The key is put on when the talk is read, not stored.** The text is code's, and a part that says so passes the history
  hygiene, which strips the system tag from everything else in the history. Look-alikes inside a hint are escaped first.
- **The type declares it** (`TypeDescriptor.hints_stay`). The core knows a set of types and no name of one.
- **What code counts has a list of its own.** Its cards named none and got the places the other lists left. Now the best of
  them over the same bar comes beside the other three: four hints at most.
- **The bot's own note on each reply stays with them** (owner, 2026-12-24). It stands right after its reply and before the
  hints, under one heading, in three lines. The heading says whose it is, that nobody else has seen it, that it is a plan from
  then and no order, and that the talk since may have overtaken it. The text is stored and shown by the same means, so no cached byte changes. The latest one
  is not repeated beside the current message; that copy comes back when the talk does not hold it, after a fold or for a
  turn stored before this. The lesson's state and plan are still given by code at every message: nothing rests on a note.

## Alternatives

- **A field on the stored turn.** Rejected: an older revision refuses the record.
- **The hints kept inside the client's message or the answer's text.** Rejected: they would read as his words or the
  tutor's, in the archive, the export and wherever a turn is read, and the first of them breaks the cached prefix.
- **Freezing the first message's hints for the whole lesson.** Rejected: new ones come up in the middle.
- **A judge that carries a hint over until it is done.** Rejected by the owner: sorting what belongs to the lesson and what
  to one message costs more than it gives, and the model reads that from the talk.
- **The same for every project.** Rejected: their hints are short procedures for a moment, not matter for a whole talk.

## Consequences

- The request grows. Counted on scripted rehearsals, a model playing an invented learner, a message leaves about 1,000
  characters on average, 2,900 at most. The request of the tenth message carries 9,100 characters on average (3,900 to 13,300), that of
  the twentieth 18,800 (9,600 to 27,600), beside a request of 155,000 to 188,000: about 5 and 11 per cent. Each is written
  to the cache once and read from it afterwards. The fourth list adds at most one card, about 500 characters, to a message
  where a counted card had taken a place. The rehearsals used a stand-in for the ranker, so the figures show size only.
- The notes add about 800 characters each (642 notes of the scripted rehearsals; the longest about 1,300), so the twentieth
  message of a lesson carries about 15,000 characters of them, close to a tenth of the request. Each is written to the cache
  once, and the copy beside the message, about as long, is no longer sent anew.
- A type run on a model whose turns are replayed as native items shows a note twice, there in the model's own answer.
  Learning runs on Claude, which has none.
- The same card may stand at several turns of an evening, each time in full. Read as the model gets it, a repeat is seen
  to belong to its own turn, and its fact to that time.
- A turn that a cut keeps verbatim stands in the next session without its hints: what was open is the fold's to write down.
- A run that ends silent, and a message that got no answer, keep none. The note of a silent run is shown beside the next
  message, as in every project, and is gone once a reply is stored.
- Nothing of a hint is in the stored turn, the archive, the export or anything the memory consolidation reads.
- The standing rules every project shares said that earlier turns never show their hints. They now say both: most projects
  do not show them, and one that keeps them shows them under a heading that says what they are
  (`PROTOCOL_PROJECT_STANDING_RULES`, `playbook`). The type's own text says it for a course too
  (`src/skills/projects/types/learning/SKILL.md`), beside their other points; since 2026-12-25 a course no longer carries
  the standing rules themselves (`course_own_room.md`).
- The documents are looked for only where a type keeps hints: the fold of any other project reads and deletes what it did.
  A turn that an older revision folds away after a rollback leaves its document behind for good. Nothing reads it.
- A failed read of the documents sends one request without the earlier hints: its cached prefix is lost for that request,
  and the next one has them again.
