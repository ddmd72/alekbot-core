# Decision: one line of a coaching plan is changed alone, a text too long is cut, and a plan asks for no "correction"

**Status:** Accepted (owner); built
**Date:** 2026-12-25
Human docs: none — how the coach writes its plan is not seen by the user
User guide: none — how the coach writes its plan is not seen by the user
Technical map: docs/05_building_blocks/coaching/ENGINEERING.md (§ "The write tool and sittings")
Amends: `docs/10_rfcs/COACHING_PLATFORM_RFC.md` §5.3.1 (I2, the plan's answer) and §5.3.6 item 4

## Context

A coach writes the plan of a unit in one call: every line, with a scene for the voice partner, the phrases and the reasons.
It is the longest thing the model writes in a course. Three rules made it write the whole of it again for a trifle:

- a scene over its length was left out; the line then had no scene, and the rule that every line has one refused the plan;
- a second version on the same day was refused unless its reason began with the word "correction";
- a change of one line had no form of its own: a revision was every line once more, and a plan whose check found nothing was
  sent again word for word only to bring it into force.

A plan that is refused leaves the learner without a next lesson, or waiting for one, so a refusal has to be worth it.

## Decision

1. **A text over its field's length is cut, never dropped.** It is kept to the last whole word, and a field that is a list
   written in one text to its last whole part. The plan is saved, the rules judge the text as cut, and the answer names the line,
   the field and how much stayed of how much. A scene may hold 2,000 characters; the other lengths stay.
2. **A plan is never refused for a second version that day.** A version has a number and names what it derives from, so the
   word told code nothing. Code sets `supersedes` when the earlier value of that day is for the same unit or frame. Invariant
   I2 stays for every other record: there the word is the only sign that a second value is meant.
3. **An entry of `outline` may point at a line of the version in `derived_from`**, by its number: alone it keeps the line, with
   fields beside it it changes them. Order and absence say the rest, so moving, dropping and adding need nothing more. Code
   expands the entries before any rule runs and stores a whole new version. Storage and readers do not change.

What follows from the third:

- **A base with a newer version made from it is refused**, and the newest is named. Two changes made from one base would each
  be right alone, and the second would undo the first with nobody seeing it.
- **`derived_from` is required and never guessed.** The newest version may stand out of force, so either guess is wrong for
  somebody. A first plan has nothing to point into: numbers it gives its own lines are dropped, not refused.
- **The prose and the cites of the version revised stay**, for a whole outline too: a revision that lost them would say nothing
  of it. The learner's own word that they want no calls is held by being cited; dropped, the next change would be refused for
  it. An entry ended since is not taken over, or a wish taken back would go on lifting the rule. An entry cited by a label of the same call is therefore stored by its name too.
- **A line taken over unchanged from the plan in force is not judged again for what it lacks.** It was judged when it was saved,
  or is older than the rule; else a course begun before the rule could change nothing. One with a `practice` still counts in a
  run of lines without a `call`.
- **"Derived from the checked version" holds through versions in between.** A version kept out of force for a finding it does not
  cite is mended from itself, since the refusal above forbids going back to its base. A version with a check of its own still
  answers for itself.
- **The close of a lesson moves the course on over a revision** when the new version's next line is the very line it ran.
  Before, the same line came again after every change made while its lesson was open. A line the close names is looked up in the
  new version by its words and gone to under the same conditions as without a revision.

## Alternatives

- **Save a plan with real faults, out of force, and mend it there.** Rejected: such a version would have to be hidden from the
  check, the step at work and the pages, for a refusal that guards a real rule. To be reopened if such refusals cost whole plans.
- **An argument of its own for changed lines, beside `outline`.** Rejected: two ways to say one thing, a rule for both at once,
  and still no way to move or drop a line without writing all.
- **Each line a record of its own.** Rejected: every reader of a plan would change, stored plans would need a migration, and
  coming into force must stay one step for the lesson, the pointer and the unit.
- **Keep the refused call in memory and take a patch to it.** Rejected: new state with an expiry, lost at a restart, for what
  a saved version already is.
- **Only raise the limit.** Rejected: any limit is passed one day, and the harm was the loss of the whole plan, not the number.
- **Move the pointer by code when lines already held are listed again.** Not built: the coach lists the lines still to run.

## Consequences

- A change of one scene costs one line, and so does the mending of anything the answer to a plan names.
- A plan with a real fault in what was sent is still refused whole, by the owner's word.
- A map's unit that is pointed at under another number does not get its old number as `lineage` by itself: whether it carries on
  the old unit is the coach's to say. The answer names such units and the lineage each had.
- A longer scene takes more of the summary's room on the day of its line, since the line at hand is never cut.
