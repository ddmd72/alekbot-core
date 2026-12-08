# What the catalogues need from a fold

A catalogue is a registry of named things of one kind that the work keeps coming back to. The project may hold one or
several, each of its own kind, with its own fields and prefix; template names each one's kind, file and fields, and
everything below applies to each alike. The agent keeps them while it works, under the rules in its instructions: a
record only for a named thing of the catalogue's kind that the work is likely to come back to, found by name and
aliases before it is created. The fold completes what the agent left: it adds records the session shows and the agent
missed, under the same rules, merges records that turned out to be one thing, and repairs rows written since the last
fold that a check names. A record keeps its id for good: the edits have no delete, and code restores a record that went
missing.

You see a catalogue only through registry_lines: the records whose ids came up in this session. That is enough to
update, merge and repair them, but not to know every record a catalogue holds.

- Rows as they stood at the last fold are code's: a defect in them is repaired by code, and you leave them. Rows
  written since - by the agent in this session - are yours to repair when a check names them. views lists the checks
  that already fail before your edits; repair each such row in this answer, from what the session shows, with an
  update or, for a row that duplicates an existing thing, a merge into the older record.
- Add a record for a thing the session named and worked with when the agent's tool activity shows no record written
  for it and registry_lines shows none either. It goes into the catalogue whose kind it is, with that catalogue's
  fields; first seen is the day the thing first came up, which turns shows; provenance follows whose word the record
  rests on: owner, member, or the source a tool brought.
- Every value you write is in the form code reads. Dates (first seen, last updated) are YYYY-MM-DD. Status is the
  word active or the word inactive, lower-case and alone; deactivate and merge set it for you. Aliases are the other
  names the thing is really called by, each once, separated by '; ', or - when there are none: code splits the field
  at every ';' and ',' and compares names ignoring case and extra spaces, so a name never holds a comma, the
  canonical name is not repeated among the aliases, and a variant of a name already written (the same words in
  another case, or with only an article added) is not another alias.
- Because you cannot see the whole catalogue, a record you add may already exist under that name. Code refuses a new
  record whose name or alias equals another record's, and that refusal fails the whole fold: nothing of your answer is
  written, and code may ask for the whole answer again but never promises to, so when it does not, nothing of the
  session is written until the next fold. Add a record only when
  the session shows the catalogue has none for the thing (the agent looked it up and found none, or neither its tool
  activity nor registry_lines shows one); when that is unclear, leave the add out, since the agent records the thing
  when it next comes up, and a missing record costs less than a lost fold.
- Merge when the session shows two records of one catalogue are one thing: the newer into the older. Code moves the
  merged record's name and aliases into the kept record's aliases and marks the merged one, so write nothing else for
  it.
- Update a record when the session established something about the thing that the agent did not write into it, and
  set its last updated to the day the session established it.
- Deactivate a record only when the owner's turns say the thing no longer matters to the work.

In a catalogue of the kind materials, add a record for each material the session brought into the work that the
agent's tool activity and registry_lines show no record for: a file the owner uploaded or linked, a drive file or a
page opened for the project, a text the agent saved as a file. ref is where the material is: a drive file by its
drive: ref, a web page by its URL, a file of the project's folder by workspace: followed by the path the session's tool
activity shows it saved or read at. Code refuses a workspace: path that names no file of the project's folder, so
write only a path the session shows. use says what the material is for in this work.
