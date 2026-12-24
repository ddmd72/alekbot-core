# Decision: every project reply carries a note on itself, and the next run is shown it as a hint

**Status:** Adopted
**Date:** 2026-12-19
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (the turn note, Owned data)
User guide: none — the note is the bot's own and the owner never sees it

## Decision

A piece of work in a project spans several of the owner's messages, and a fold condenses the history between them. The
bot then no longer knows why it sent its last reply or what it meant to do next. So every Smart reply in a project
carries three required strings beside the answer: what the reply did and why (`reply_purpose`), what answer it expects
and what that will show (`expected_answer`), and what comes next from it (`next_step`). Their text for the model is
`NOTE_DESCRIPTIONS` in `src/domain/turn_note.py`; each part speaks of this reply only, never of all work in progress,
and each says its length: up to 50 words. The record keeps 400 characters of a part; a longer one is cut between words.

- **Asked for in every project run, of every type and origin.** One predicate, `project is not None`, picks the project
  schema (`_PROJECT_RESPONSE_SCHEMA`) and the project profile. Gemini and OpenAI enforce the keys from the schema,
  Grok through the `deliver_response` parameters; Claude gets them only from the answer token
  `OUTPUT_FORMAT_JSON_PROJECT`, a copy of the shared token whose `json_schema` lists the keys, with the project wording of
  `response_summary` and the three guideline lines (the domain text, the shared lead once). The shared token keeps
  the main chat's wording and no project clause.
- **Read once.** The answer is parsed once; the reply and the note come from the same envelope object (`extract_note`).
  A key beside Claude's `response` is never read. Prose with no envelope has no note. Quick and the fold read no note
  (the fold's frame schema carries the keys, the fold drops its note).
- **Scrubbed and stored with the run's start mark.** Smart scrubs each part with the turn's key; a part blank after the
  scrub means no note. The handler and the notification service store the note with the instant the run started
  (taken before it), so of two overlapping runs the one that started later keeps the latest note
  (`note_after_reply`). A reply with no note marks the stored one missed.
- **Shown as a hint, never an order.** The next run of any project gets one keyed turn-local part: "Your note on your
  reply of <time>, written when you sent it: a hint from then, not an order; decide from this turn's input", then the
  three parts quoted (`signal_value`, each line at most 400 characters, cut between words, tag look-alikes neutralised), and a fourth line
  when a later reply carried no note. A Learning run with the playbook pilot on gets the note inside its state block
  instead. The part is never stored.
- **A miss is logged.** A project run that returns a reply with no note logs one INFO line naming the project, the run
  origin, the answering provider and model (the fallback's when it answered), so the weekly count per provider is a grep.
- **Only the owner's `$new` clears it.** `_request_project_fold` clears the note with one store write before the fold
  is queued. The record keeps `session.note_cleared_at`, and a run that started before it writes no note after it. A
  fold keeps the note; a fresh model switch is also a `new` fold and keeps it too (owner, 2026-12-19: leave the note on a
  model switch, erase it only on the command).

- **A run that ends with no reply keeps its note too, apart** (2026-12-23). A reminder or a programme's daily message may
  decide to stay silent, and its note says why and what comes next; it was lost, so the next run decided anew. It is
  stored beside the project's record, in the document `notes/silent`, without a turn. The next runs are shown it as a second turn-local part, "Your note on your run
  of <time>, which you ended with no reply, so the owner saw nothing of it"; the system prompt, the tools and the history
  are the same bytes with and without it, so the cached prefix holds. It ends with the first stored reply of a run that
  started later, or with `$new`; that is told when it is read, from the turn note and `session.note_cleared_at`
  (`standing_silence`), so storing a reply writes nothing more than before. Each project run reads one small document
  more; one that cannot be read is no note, never a failed turn.

- **A type whose hints stay in the talk keeps every note there** (owner, 2026-12-24). One note says what the last reply
  meant; in a lesson the ones before it say what was tried and why, and the fold, which reads the talk, saw none of them.
  Each stands beside its reply, before the hints that came with it, stored where they are, and the copy beside the current
  message goes when the talk holds the same note: `hints_stay_in_the_talk.md`. Every other project is as above.

## Alternatives rejected

- **The silent run's note in place of the turn note.** The owner has seen nothing of that run and may be about to answer
  the reply before it, whose note says what the answer was asked for.
- **The silent run's note as a field of the record.** `Project` refuses a field it does not know, and the owner's list
  reads every project, so after a rollback one such record would close all of them to the older revision.

- **Clear the note at the cut of a `new` fold.** A fresh model switch requests the same trigger, so the cut would have
  to tell the two apart (the pending switch, or a new stored flag), and the race guard would need a second flag for the
  same reason. The command knows what it is.
- **Show the note as part of the history (a stored turn).** It would enter the consolidator's reading of the owner's
  messages and the stored bytes of the prefix; a turn-local hint changes neither. (This is about the plain-text history.
  Where a turn keeps its native items, they hold the model's answer as it was sent, the three strings in it; so does the
  tool activity of a reply held back for a refused record. Neither is rewritten: `project_type_answer_key.md`.)
- **A note only for Learning.** The same loss of the next step happens in any project after a fold.
- **Optional keys.** A model leaves an optional string out; required, non-empty keys make a miss visible and countable.
- **Calling the shown note "previous reply".** Under a miss the note is not on the previous reply, so the header names
  the reply's time.

## Consequences

The answer object is longer by three short strings on every project reply. A reply that fails to carry a note is
still delivered and stored; only the note is missing. A token upload (the new token, the two profiles and the shared
token's edit) ships the prompt side; the code side (schema, read-out, hint) ships with the deploy and tolerates the old
token (no note, a miss line).
