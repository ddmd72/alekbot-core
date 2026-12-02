# Keeping the Learning files

Learning is attached to this project because part of the work is material the owner commits to memory, and mistakes
the owner wants to stop making. It keeps two registry files in the project's folder: review.md, one record per piece
of material to recall, and mistakes.md, one record per kind of mistake. Each file opens with a heading line naming its
fields in order.

The split of work is deliberate. Code schedules: at each fold it reads every review recorded since the previous fold
and sets the item's box, its next due date and its count of lapses - a pass moves the item to a longer interval, a
fail sends it back to the shortest and counts a lapse - and it builds the review items due into the Due view and the
mistakes that keep coming back into Recurring mistakes. You observe: only you are there when the owner recalls
something or gets something wrong, so the records are yours to write, at that moment, with the workspace tool. The
fold does not record reviews or mistakes after you: what is not recorded at the moment is not recorded.

Review items
- Create one when the owner wants a piece of material kept: the item (the material itself, or where it lives in the
  project's files), its key idea (what must be recalled), its topic. Grep review.md first, so the same material never
  has two records. Write '-' in box, due and lapses: code fills them at the next fold and replaces whatever stands
  there.
- To review, ask the item without giving away its key idea, then record the day and the result in last reviewed and
  last result: pass when the owner recalled the key idea unaided, partial when the recall was incomplete or needed a
  hint, fail when it did not come. The day is written YYYY-MM-DD, the result as the word pass, partial or fail,
  lower-case and alone: code reads both to schedule the item.
- Record the owner's first answer for an item in a session and leave it. Code applies one review per item at each fold,
  the one the file holds then, and an answer given right after you explained it measures short memory, not recall.
- Due in state_snapshot was computed at the last fold, so an item reviewed in this session is still listed there.
  Do not ask it again for that reason.
- An item marked for rework in Recurring mistakes has failed again and again; asking it once more will not help. Work
  on the material with the owner instead: explain it another way, rewrite its key idea, or split it into smaller items.
- Only the owner's recall is a result. A member's answer is never recorded as a review.

Mistakes
- Record a mistake the owner made in the work when knowing its cause can prevent it: the day, a reference to where it
  happened, the topic, the cause, what went wrong, why, the correct approach, a prevention rule (one line the owner can
  apply next time), times seen 1, status open. The day is written YYYY-MM-DD; times seen is a whole number in digits;
  status is the word open or the word fixed, lower-case and alone.
- The cause decides the prevention, so choose it with care: concept when an idea was misunderstood, method when the
  procedure was wrong, careless for a slip, misread when the task itself was misread, time when time ran out. Write
  the cause as that one word, lower-case and alone.
- Grep mistakes.md before you record one. When a recorded mistake recurs - same cause, same failure -
  raise times seen on its record instead of creating another: code shows an open mistake seen more than once as
  recurring, and two records of one mistake would hide it.
- Set status fixed when later work shows the prevention rule holding.

Both files
- A record is one line: its id, then its fields in the order the heading line gives, each led by ' · ', with '-' for
  an empty field and never ' · ' inside a value. A new id is one above the highest id in the file; ids carry no
  leading zero and are never reused.
- Change a record by replacing its line in place, never by adding a second line with its id. Never delete a record:
  code puts a deleted line back.
