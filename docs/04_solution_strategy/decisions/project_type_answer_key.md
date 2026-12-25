# Decision: a project type may ask for a required key of its own in the answer object

**Status:** Adopted
**Date:** 2026-12-23
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 17, the answer keys of a type)
User guide: none — a key's value is never shown to the owner

## Decision

Every reply of a project run carries the three strings of the turn note beside the answer
(`project_turn_note.md`). A project type can now have a key of its own there, which code reads when the run ends. A
type asks for it so because a required key of the answer is the one thing a model writes on every reply: a tool for the
same purpose is a call it may leave out.

- **Declared per type.** `ProjectRunHooks.answer_fields` (`src/domain/coaching_hooks.py`) maps a project type to its
  `AnswerField`s (`src/domain/answer_field.py`): a name and a description. The answer's form is part of the cached
  prefix, one for a whole generation, so nothing of a single project can enter it. The core names no type.
- **Either layer may declare.** The coaching kernel's pair and a type's own both have the table; the kernel fills it
  for the types its registry holds, as it does its tool. `joined_run_hooks` joins the two by type, and Smart sees one
  pair and knows neither. Both `finish` functions hear every key of the run.
- **Refused at startup.** A name in use in the answer object or by its reader (`ANSWER_OBJECT_KEYS`), a name that is no
  plain lower-case key, an empty description, and a name declared twice for one type (the kernel's part and the type's
  own are checked joined) raise where the pair is built, in the composition of the graph.
- **Asked for twice.** The key joins the project schema, required and never empty, and the system prompt gets a block
  after the project block (`render_answer_fields`): what the keys are for, where they belong (in the one answer object,
  beside the note's keys), then each key with its description. Claude with tools returns its answer as one string
  through `deliver_response` and never sees the schema, so for it the block is the only carrier. The answer token is
  not touched: it is one text for all projects, and a token cannot follow a type. The block stands before the prompt
  template, so on that provider the answer form that comes later in the prompt does not list the key. A type that
  declares one therefore also names it in its own per-turn text, and the misses on that provider are measured before
  anything relies on the value.
- **In a room of its own the profile's form carries the key** (2026-12-25, `course_own_room.md`): the output format lists
  the type's keys with the others, so the block is not sent, and a prompt that does not name each key fails the turn. The
  schema, the parsing and the outcomes are the same.
- **The first one** is the coaching kernel's `sitting_state` (`src/domain/coaching/sitting_state.py`), for every type whose
  sittings have a plan (Learning). Its misses are counted by the run line's `state`
  (`docs/07_deployment/LOGGING.md`).
- **Without a key nothing changes.** The schema is the same constant, no block is added, `prefix_key` is the same.
- **Told at the run's end.** `RunEnd.answer(name)` gives an outcome and, when given, the value: `GIVEN`, `MISSING` (a
  reply without it), `NO_REPLY` (the run ended silently, failed, only dispatched work, or its provider was changed for a
  second attempt, which gets its own `finish`), `NOT_ASKED`. The value is the model's text, of any length: the hook cuts
  and checks it.
- **A missing key costs nothing, broken JSON costs all.** The key, the note and the reply are read from the one parsed
  object, so a key that is absent or no string costs neither of the others. A value that breaks the object (an unescaped
  double quote, a value cut off) costs all three: the raw text goes out as the reply, as for any answer that cannot be
  read, and the hook hears `MISSING`. The block asks for a value without double quotes for that reason.
- **The keys alone are an empty reply.** A model that means to stay silent may send only the note's and the type's keys.
  In a project run such an object, when it is the whole answer, is read as a reply with no text (`silent_keys`, logged
  `outcome=keys_only`), and the rule for an empty reply applies: silence where it is allowed, the empty-answer failure
  elsewhere. Before, its raw JSON was sent to the owner. This holds for projects of every type, through the note's keys;
  other chats are read as before.
- **What a run was asked is read from the request it sent.** Declaring a key changes the schema, so the generation's
  prefix is rebuilt at its next run and asks for the key. A run whose account reads failed sends the stored prefix as it
  is, and that one may predate the key. So a run looks at the `required` list of the schema it sends, after the prefix
  is chosen, and a declared key not in it is `NOT_ASKED`, whether or not a reply came.
- **Stored nowhere by the core itself.** The value is scrubbed with the turn's key and handed to the hook, which decides
  what to keep. The plain-text history (the owner's words, the stored `answer`) does not carry it.
- **The model's own answer stays as it was sent.** A turn's native items (`NATIVE_TURN_HISTORY_RFC.md`) hold the whole
  answer object, the key in it as the turn note is, byte for byte; so does the tool activity of a reply held back for a
  refused record. Nothing takes the key out of either, for two reasons. A provider may tie a model's thinking to the
  conversation that produced it and refuse a replayed answer that differs from the one sent, so native history is
  append-only. And a model that sees its own earlier answers without a required key learns to leave it out, which is
  the failure the key is there to prevent.

The fold and the keep-alive resend the stored frame as they did. The fold's model sees the form and may fill the key;
the fold reads only its own text, and no hook hears of it.

## Alternatives rejected

- **A callable `answer_fields(project)` beside `project_tools`.** It could read more than the type and could not be
  checked before the first run. A table by type allows neither.
- **A key in the answer token.** It would reach every project, and need a token upload for every type's wording.
  That holds for the token all projects share; a type with a profile of its own has its own form (above).
- **The schema alone.** One provider never shows it to the model once tools are in play.
- **Raise `PREFIX_VERSION` when a key is declared.** It would rebuild the prefix of every project; the schema's digest
  in the key already rebuilds those of the type.
- **Compare the frame's age with the time of the declaration.** The sent schema states the same without a clock.
- **Report an old prefix as a miss.** A count of misses would then grow with failed reads that the model had no part in.
- **Log a miss in the core.** Only the type knows whether a missing value matters; its hook has the outcome.
- **Take the key out of the native items and of a held reply.** The two reasons above; it also needs a parameter on the
  model port and code in the adapter that edits what a model said.

## Consequences

Declaring, renaming or rewording a key rebuilds the prefix of each running generation of the type once. A change of the
block's own wording is not in the key and needs a raise of `PREFIX_VERSION`. Where turns keep native
items, later requests of the generation show the model its past values, as they show it its past notes.

`finish` hears a value before the reply is stored and delivered, and has no way to learn whether it was. So the key
suits only a state that the next reply restates whole, where one value too many is put right by the next; it does not
suit a change that has to be counted once.
