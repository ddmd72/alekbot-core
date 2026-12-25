# Decision: a coaching type's packs are kept in Firestore, one immutable version at a time

**Status:** Accepted (owner, 2026-12-25). Built so far: the store and the upload command. The bot still reads the pack in
its image.
**Date:** 2026-12-25
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/coaching_learning/ENGINEERING.md ("The course's pack"), docs/08_concepts/DATABASE_SCHEMA.md (§3.8b)
User guide: none — nothing a person can use changes
**Scope:** `src/domain/coaching/stored_pack.py`, `src/ports/coaching_pack_store_port.py`,
`src/adapters/firestore_coaching_pack_store.py`, `src/domain/coaching_types/learning/pack_stored.py`, `pack_upload.py`,
`src/composition/language_pack_setup.py`, `scripts/coaching/language_pack.py`.

## Context

A language pack is what a course teaches from: well over a thousand records. It lay in this public repository and reached the
bot in the image, so every corrected line was a new version of the bot, and every pack was public.

## Decision

- **A pack is the bot's data**: `{p}language_packs/{code}`, its versions and their parts below it. It belongs to no user, so
  no export and no account deletion touches it.
- **Typed parts, not the source text.** A version holds the records as a course's own copy does. The bot will need no parser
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
  command proves the folder as the start does: the bot's parser, then a descriptor that builds and validates.

## What was rejected

- **The text files as they are.** Less code and equal bytes, but the bot would parse at every start, and a text a later
  parser refuses could be in force.
- **One document per pack.** A pack grows with its levels, and Firestore holds a document to 1 MiB.
- **A place in `CoachingStorePort`.** Each of its methods is about one user's programme.
- **A `check` command and a list of reworded lines.** A dry run of a stored version already says "equal, in force" or "NOT in
  force"; the rewording is read in the drafts' own history.
- **Deleting old versions.** At their size there is no reason, and a course's records name the version they were judged by.

## Consequences

- An upload of a language `vocabulary.yaml` does not declare is refused, as the start would refuse it.
- `use <code> <version>` is for an emergency: a course that copied the later version keeps its copy, while what is looked up
  in the loaded pack knows only the earlier one's ids. The usual way back is the earlier content under a higher number.
