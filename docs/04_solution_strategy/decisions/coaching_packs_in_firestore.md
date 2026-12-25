# Decision: a coaching type's packs are kept in Firestore, one immutable version at a time

**Status:** Accepted (owner, 2026-12-25). Built so far: the store, the upload command, and the bot reading its packs from
the store at start, and packs from A0 to C2+ (layout 2). The folder with the Spanish pack is still in the repository and in the image; the bot does not teach
from it.
**Date:** 2026-12-25
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching_learning/ENGINEERING.md ("The course's pack"), docs/08_concepts/DATABASE_SCHEMA.md (§3.8b)
User guide: none — nothing a person can use changes
**Scope:** `src/domain/coaching/stored_pack.py`, `src/ports/coaching_pack_store_port.py`,
`src/adapters/firestore_coaching_pack_store.py`, `src/domain/coaching_types/learning/pack_stored.py`, `pack_upload.py`, `pack.py`,
`value_rule.py`,
`src/composition/language_pack_setup.py`, `language_pack_start.py`, `scripts/coaching/language_pack.py`, `main.py`.

## Context

A language pack is what a course teaches from: well over a thousand records. It lay in this public repository and reached the
bot in the image, so every corrected line was a new version of the bot, and every pack was public.

## Decision

- **A pack is the bot's data**: `{p}language_packs/{code}`, its versions and their parts below it. It belongs to no user, so
  no export and no account deletion touches it.
- **Typed parts, not the source text.** A version holds the records as a course's own copy does. The bot needs no parser
  at run time, and a text its parser refuses can never be the version in force. `ids` beside them keeps the order the parts
  lose and is what the next upload is held against. `pack_of(stored_of(pack)) == pack` is tested on the shipped pack and
  checked again at every upload.
- **A version never changes.** One transaction creates it with its parts and puts it in force; going back moves a pointer.
- **The pointer is per layout.** `PACK_LAYOUT` numbers the stored shape. Code takes the version of the highest layout it
  knows, so neither the order of a deploy and an upload nor a rollback of the code shows it a pack it cannot read. A test
  pins the shape to the number.
- **The store compares and sets, the type judges.** `add` takes the highest version the caller judged against; an upload made
  meanwhile is a conflict and is judged again. Which ids may go is Learning's rule and never enters the adapter.
- **The owner uploads from his machine**, dry run first: `python -m scripts.coaching.language_pack upload <folder>`. The
  command proves the folder first: the bot's parser, then a descriptor that builds and validates.
- **The bot reads its packs once, at start.** `main()` awaits `load_language_packs` and hands the packs to
  `build_application_graph`; the registry stays immutable. A version uploaded meanwhile is taken at the next start.
- **One bad pack stops neither the bot nor another language.** Each code is loaded and checked by itself. When the version
  in force does not load or the type refuses it, the log says why at ERROR and the newest earlier version that loads is
  taken. A pack with no version in a layout this code reads is skipped with one line. The start is refused only when a
  language `vocabulary.yaml` declares has no version that loads; at a deploy the old revision then goes on serving. A read
  that fails is no bad pack: the start fails with it.
- **A language is there once its pack is.** `learning:language` keeps the values `vocabulary.yaml` declares and adds the
  codes held, so a new language needs an upload and no deploy.
- **One line says which content runs**: code, version, number of parts, digest. The start logs it and the command prints
  it, so the two can be held side by side.

- **A pack has its own half-levels** (layout 2). The scale is A0 to C2+, twelve rungs; a pack teaches at those it has a file
  for, and "next" is the next one it has, so a pack may leave out B2+ or begin with A0. A0 is the first part of A1: no
  course aims at it, and the lists by whole level count it as A1. A course aims and plans no further than the last level of its pack,
  and a skill stands at a half-level the pack has.
  Ids have two to four digits. A version stored in layout 1 is still read, and what a course on it is shown is unchanged.
- **`other` is for a language there is no pack for.** With the name of a held one it is refused and names the code: the
  course would run with no pack, and nobody would see it.
- **Evidence may name what a pack has retired.** The bot holds the newest version, a running course teaches from its own
  copy; without this an answer about a thing its copy still teaches was refused. No plan draws from what is retired.

## What was rejected

- **A list of half-levels in `pack.yaml`.** The files already say it, and two places can disagree.
- **Every pack on the full scale, with empty rungs.** The check of a plan would be given an empty half-level as the next one.
- **The level limit in the coach's text alone.** An aim past the pack's end gives a course with nothing to teach from.

- **The text files as they are.** Less code and equal bytes, but the bot would parse at every start, and a text a later
  parser refuses could be in force.
- **One document per pack.** A pack grows with its levels, and Firestore holds a document to 1 MiB.
- **A place in `CoachingStorePort`.** Each of its methods is about one user's programme.
- **A `check` command and a list of reworded lines.** A dry run of a stored version already says "equal, in force" or "NOT in
  force"; the rewording is read in the drafts' own history.
- **Falling back to the folder in the image** when the store has no pack. It would hide a missing upload behind a second
  source of truth.
- **Renewing the packs while the bot runs.** The service runs one instance and scales to zero, so the next start is never
  far; a registry that changes under a run is a unit of its own.
- **Deleting old versions.** At their size there is no reason, and a course's records name the version they were judged by.

## Consequences

- **The Spanish pack must be in the store before the bot that reads it is deployed**, and before a local run or an emulator
  starts the main service: an empty store refuses the start and names the language.
- A start reads one document per language, and per language the passport, the version and its parts: 42 reads for Spanish.
- `build_application_graph` without packs takes the folder's, for tests, while the folder is there. `main()` always hands
  them over.
- That every first language a learner may name has a layer is asked of the folder at the upload, not at the start, where
  nobody can mend it; a layer for a language that has no value makes a pack refused at both.
- `use <code> <version>` is for an emergency: a course that copied the later version keeps its copy, while what is looked up
  in the loaded pack knows only the earlier one's ids. The usual way back is the earlier content under a higher number.
