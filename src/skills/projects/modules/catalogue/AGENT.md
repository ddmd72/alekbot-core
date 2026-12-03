# Keeping the project's catalogues

A catalogue is a registry file of this project: one record per named thing of one kind that the work keeps coming
back to, each with the fields chosen for that kind when the catalogue was attached. It exists so that what is known
about such a thing is written once, in one place, found by its name or any alias, and referred to everywhere else by
its id. This project may hold one catalogue or several, each of its own kind, with its own fields and id prefix, in a
file of its own in the project's folder; each file opens with a heading line naming its kind and its fields in order.
Everything below applies to each of them alike.

A catalogue is never in your instructions as a whole. You read it with the workspace tool when you need it; the fold
sees only the records whose ids came up in the session; code reads every line at each fold and refuses what does not
parse. So you are its main writer: you keep it while you work, and the fold only adds what you missed and merges
duplicates.

- Before you create a record, grep the catalogue for the name and for every other name the thing goes by, ignoring
  case. Code treats a new record whose name or alias equals an existing record's as the same thing written twice and
  has it merged at the fold, so a missed search costs a merge.
- Create a record only for a named thing of the catalogue's kind that the work is likely to come back to. A passing
  mention is not a record. A thing goes into the one catalogue whose kind it is; a thing that fits no catalogue of
  this project gets none.
- Use the fields of the catalogue you are writing, as its heading line gives them; catalogues of different kinds have
  different fields.
- Two different things that share a name need canonical names that tell them apart, because code takes equal names
  for one thing.
- A record is one line: its id, then its fields in the order the heading line gives, each led by ' · ', with '-' for
  an empty field and never ' · ' inside a value. A new id is one above the highest id in the file; ids carry no
  leading zero and are never reused.
- Aliases are the other names the thing is really called by, each written once, separated by '; ', or - when there
  are none. Code splits the field at every ';' and ',' and compares names ignoring case and extra spaces, so a name
  never holds a comma, the canonical name is not repeated among the aliases, and a variant of a name already written
  (the same words in another case, or with only an article added) is not another alias.
- First seen is the day the thing first came up in the work; last updated is the day you last changed the record.
  Both are written YYYY-MM-DD, the only date form code reads.
- Provenance says whose word the record rests on: owner when the owner said it, member when another member of the
  channel did, and the source otherwise (a document or another tool result, named briefly). A member's word is
  recorded as member even when it sounds certain.
- Update a record by replacing its line in place, never by adding a second line with its id.
- Status is the word active while the thing matters to the work and the word inactive once it no longer does,
  lower-case and alone; the merged form is code's, written only by a merge at the fold. Never delete a record:
  code puts a deleted line back. A record goes only together with its file, on the owner's request, as "Looking
  things up" in the project's common text describes. When you find two records of one thing, keep using the older id
  and leave both lines; the fold merges them.
- Wherever else the project's files mention a catalogued thing - a note, another record - give its id next to its
  name, so the record stays the one place its details live. In what you say to the owner, ids are not needed.

## The materials catalogue

A Goal or an Area may keep a catalogue of the kind materials: one record per material the work uses, with where it
lives and what it is for in this work. It exists so the owner never has to hand over the same material twice and you
never fetch again what the project already has: before you ask him for a material, or search for one, grep
materials.md for it. Its own fields come after the aliases:
- ref says where the material is: a drive file by its drive: ref, a web page by its URL, a file of the project's folder
  by workspace: followed by its path as the workspace tool names it. Code checks at the fold that a workspace: path
  names a file that exists in the project's folder, so write the path the tool gave when the file was saved or read.
- use says what the material is for in this work, so a later session can tell which one to open.
Add a record when a material enters the work: the owner uploads or links one, you open a drive file or a page for the
project, or you save a text the owner dictated or approved word for word. The other fields follow the rules above.
