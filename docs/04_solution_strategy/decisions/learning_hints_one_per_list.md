# Decision: Learning's hints come by the playbook pilot, for one run, the best one of each list

**Status:** Superseded in its rule by [learning_cards_one_cut_by_title.md](learning_cards_one_cut_by_title.md): on the learner's message the
cards are ranked by title in four lists and cut once across them. What stands here: the one road, the hints introduced as hints,
and the experimental hints' record. A run without the learner's message still takes the best card of each list at 0.70
**Date:** 2026-12-23
**Changed by:** [hints_stay_in_the_talk.md](hints_stay_in_the_talk.md) (2026-12-23): a hint stays beside its turn until the fold, and the cards of what code counts have a list of their own
Human docs: docs/05_building_blocks/coaching/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ 16, "Learning's hints")
User guide: none — no user can have a Learning project yet, and the guide does not describe how the assistant picks its hints

## Context

A tutor meets hundreds of small moments a course's procedures say nothing about: an answer right in one half, a learner
back after a pause, a tutor who has been talking too much. Short hints (162 in the first set) describe such moments,
most of them from what experienced tutors know about them. The five cards Learning had before were small procedures over files the new
course no longer has.

The project channels already have a way to bring a card to a run: a ranker judges every card of the project's type against
the message, code cuts the result, and the full text of what is left stands beside the message for that run only. Its cut
was made for goal and area projects: the first card at 0.70 or more, the second and third only when they are close behind
the first, because there two cards close together answer the same question.

## Decision

- **One road, the project channels' own.** One ranking call on the learner's message, full text, for that run only,
  never stored. The RFC had meant the cards to come from hook 1, stored once per generation; that stays an option for
  the step texts, which hold for a whole step, while a hint holds for one reply. No hook, summary section or type writes
  a card, or a text that does a card's work. Learning's own part is the cut, by a mark the cards carry.
- **Three lists.** A card names one in its header: `learner`, `answer` or `tutor`. The three are different questions about
  the same message, and each can have an answer of its own.
- **The best card of each list, at 0.70 or more; three at most.** A list is cut on its own, so a strong card about the
  answer never pushes out one about the learner, and no list is filled for the sake of it. The fallback engine gives a
  point and no shares: its best card of each list at 2.0 or more. A card raised by a counted fact competed for the same
  three places; it now has a list beside them (Changed by, above).
- **The lists stay out of the request.** The ranker judges each card alone, in one table, and is not told the lists; the
  selection is code. So a list can be recut without changing what is asked.
- **The hints are introduced as hints.** The standing rules call a behaviour hint the project's guidance for the moment,
  which is right for a project's method. The block with a tutors' hint says instead that these are to be weighed against
  the talk and not carried out. Projects of other types keep their wording.
- **The ranker reads where the course stands**: the summary the tutor gets, without its lines on an older project
  block, which the ranker never sees. "Again", "for the first time" and "back after a pause" cannot be judged from a few
  turns of talk.
- **Other projects are not touched**, byte for byte: their cards name no list, and a ranking without a listed card never
  meets the new rule. A golden copy of a goal project's requests, choices and placed text holds it.

## Alternatives

- **The ordinary rank cut for these cards too.** Rejected: a clear card about the answer would drop one about the learner
  that is 0.11 behind it, though nothing about the first makes the second less true.
- **Three ranking calls, one per list.** Rejected: three times the shared input, for judgements that are made card by card
  anyway.
- **One best card over all.** Rejected: the answer's card would win most turns, since a message always holds an answer,
  and the tutor would seldom hear about the learner or about itself.
- **The list written in the file name.** Rejected: the name says where a card applies (its input and its type), and the
  tree is cut by it; a list says nothing about that.
- **All cards in the prompt, the tutor choosing.** Rejected: about 25,000 tokens in every run, and earlier hints would
  weigh on later turns.
- **A second path for Learning's cards, or a cut changed for every project.** Rejected by the owner: two paths drift
  apart, and the ordinary projects' selection is right for them.
- **A class of cards for every coaching type.** Not now: these are about teaching a language. A second type brings its own.

## Consequences

- A card's text is content: it can be rewritten, added or dropped without code. A test holds that every Learning card on
  the learner's message names a list, and the loader refuses a list it does not know, so a broken card stops the start and
  not a turn.
- A Learning run on the learner's message asks the ranker about 162 cards in one call. An offline check on 60
  invented moments put a call of about that size at a second, and at the 0.70 bar 59 of the 63 judged hints were true
  and one would have done harm (`ranker_gemini_decision_2.md`). It did not run through the bot or with a course's real
  summary, so which hints come, and how often three at once, is looked at again in the rehearsal before the switch.
- Cards are held to what the tutoring research describes and name no one language. A case no research describes is left
  out, unless the owner takes it in as an experiment (below).
- Hints that depend on something code must count (a word that keeps failing, a list that has piled up) are not in this
  set; they need the fact and come with their own cards. They are declared to the coaching kernel
  (`src/domain/coaching_types/learning/cards.py`: when each is counted, and when it is over). They named no list, so the
  ordinary rank cut chose among them and they competed for the same three places; they now name `counted`, whose best
  comes beside the other three. At most six
  kinds reach one ranking request, those whose facts began last, so an evening on which much has gathered neither fills
  the request nor lets an old fact stand before tonight's.
- Five hints wait for a record that does not exist: `fading-for-weeks` (the length and the delay of each message),
  `never-asks` (that the learner asked something in the language), `never-uses-it` (that an occasion called for a thing
  and it was avoided), `urgent-overruns` (that a lesson went to something urgent instead of its line),
  `one-kind-of-work-for-weeks` (what kind of work an evening held: the records hold the answers that were kept, and an
  evening of talk that left only verdicts on forms would read as an evening of drill).

## Experimental hints

Most of the set rests on the tutoring research. The hints below do not: no report describes their case. They are an
additional recommendation, which the owner chose to try (2026-12-23), and not a conclusion of the research. The card files
do not say so, since the tutor reads them; this list is the record.

| Hint | Moment | In the tree |
|---|---|---|
| `says-too-much-new` | the learner says a lesson brings too much that is new | yes |
| `asks-if-right-during-a-check` | a word or a verdict is asked for in the middle of a check | yes |
| `call-went-badly` | a call with the voice partner broke off or was mostly silence | yes |
| `some-day-soon` | a promise to go on that names no day | yes |
| `asks-for-an-area` | the learner asks for a whole area of life | yes |
| `message-lands-in-unfinished-talk` | the bot writes first and the last talk ended open | yes |
| `lesson-offer` | the invitation on an agreed lesson day | yes |
| `nothing-due-today` | the daily message on a day with no words due | yes |
| `never-asks` | the learner has long asked nothing in the language | no: nothing records a question of theirs |

They are the first to be judged when real lessons are read after the switch: whether each came at the right moment and
helped. One that did not is dropped without further proof; a new hint with no research behind it joins this table.
