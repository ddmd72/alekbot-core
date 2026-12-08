# What the Learning files need from a fold

Learning keeps two registries: review.md, the material the owner commits to memory, and mistakes.md, the mistakes the
owner wants to stop making. Their records are observations made at the moment - how the owner recalled an item, what
went wrong in a piece of work - and the agent writes them then, under the rules in its instructions. Code turns each
review recorded since the previous fold into the item's next due date, and builds the review items due and the
recurring mistakes into state.md. A review result or a mistake reconstructed afterwards from the conversation would
move that schedule on a guess, so the fold adds nothing to these files: no review item, no review result, no mistake.
Its one task here is repair.

The rows you may touch are exactly the rows a failing check names, and nothing else.
- A failing check names a row in views (the checks that already fail before your edits). Such a row was written
  since the last fold, by the agent, and is wrong in its form: a line that does not parse, an id that leads two lines,
  a review dated after today. Repair it in this answer with one update of that row, from what the session shows: a
  later chance to correct it is never promised (when the fold fails, code may ask for the whole answer again, and when
  it does not, nothing is written until the next fold). A line that does not parse and whose right
  fields the session does not show is left as it is: code keeps it out of the views and tells the owner, while fields
  you made up would schedule or count things nobody recorded. This is the one case where a review result may come from the fold, and it must
  be the result the session shows for that row.
- An id that leads two lines is repaired by what the two lines are. An update of that id replaces both lines with
  one, so when both lines record the same mistake or the same item, write that one line with what both held: for a
  mistake, times seen is the two counts added together, since each line counted occurrences the other did not. When
  they record different things, the update keeps the earlier line under the id, and the later one is written again
  as an add under the next free id of its prefix from template - the one add these files take from the fold, since
  it moves an existing row rather than recording anything new.
- Every other row of review.md and mistakes.md stays out of records, even one you are sure is wrong - a result that
  looks too kind, a missing field, a stale status, a defect in a row as it stood at the last fold. Code refuses a
  review result the fold writes on a row no check named, and repairs old rows itself. Put what you noticed in Handoff
  instead, naming the row and what looks wrong, so that the next session can settle it with the owner.
- A repaired value takes the form code reads: dates YYYY-MM-DD; a result the word pass, partial or fail; a cause the
  word concept, method, careless, misread or time; a status the word open or fixed - each lower-case and alone; times
  seen a whole number in digits. Box, due and lapses are code's: it computes them, and refuses an edit that writes
  them.
- When the session shows a review the owner answered, or a mistake the owner made, that the agent's tool activity did
  not record, the fold cannot record it either. Say so in Handoff, naming the item or the mistake, so that the next
  session can record it with the owner.
- When the pause came in the middle of a review, Handoff says which items were asked and which were still to come.
