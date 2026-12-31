<!-- living-doc
covers:
  src/domain/coaching_types/learning/
  src/services/coaching_types/
  src/infrastructure/coaching_types/
-->
# Coaching type Learning (engineering map)

The human page for the platform this type belongs to is [coaching/README.md](../coaching/README.md); this page is the
technical map of the Learning type's own code. The design is
[`COACHING_PLATFORM_RFC.md`](../../10_rfcs/COACHING_PLATFORM_RFC.md): §4.1 says where every piece of a type lives,
§5.6 what Learning holds, §6 the cleanup that takes Learning out of the general files, §13 the build plan. How a Learning
project behaves today (its modes, its ledgers, the word clock, the tutor calls) is told in
[project channels](../project_channels/ENGINEERING.md) § 16; this page does not repeat it.

## Purpose

Learning is the first coaching type. Its code is being gathered out of the general folders into the type's own
package, so that the host ends up naming no type (COACHING_PLATFORM_RFC §6, wall rule 3 in §7.1). That happens in
steps: the type's ledger rules were its first file (P5b2), its domain modules moved in P6, its services and its record
tool `learner_record` in P7, and P8 moved the last Learning code out of the host (the learner cases of the workspace
service, Smart's wiring of the tool, the tool's registry roles, the voice call's feed) and turned on the wall rule that
forbids host files to import the package. The host now reaches Learning only through the hooks of
`src/domain/coaching_hooks.py`, which `src/composition/coaching_setup.py` fills with Learning's parts. None of the moves
changed behaviour.

## What lives where

**Pure code, `src/domain/coaching_types/learning/`.** Moved here in P6 unchanged in content (names, signatures, values),
except for their import paths, but for the first group (P16a):
- **What the kernel runs a course by:** `descriptor.py` (`descriptor(data)`, the one value composition
  registers), `vocabulary.py` over the data `src/skills/projects/types/learning/coaching/vocabulary.yaml` (every stored
  name and value; the languages are those it declares and those of the packs held beside them, and it refuses a declared one
  with no pack; the descriptor refuses a pack whose layers serve a first language with no value), `steps.py` (the four checks and decisions of
  a level and the homework sub-step, the text and exit write of each step, the checklists of `start` and `intake`, the
  two milestones, what the plan checker reads (whatever the texts of the two plans ask the coach to plan from: the requests, the lesson's
  length and what they like among them), the client
  waits) and `boxes.py` (lesson, sent call, daily practice).
  Registered in `COACHING_TYPES` (`src/composition/coaching_setup.py`) since the switch (P18). Not filled yet: the
  dues (P19–P22).
- **The lesson** (P16f): `lesson_rule.py` (declarations only: what a line names and what answers it, a success, what a
  lesson still owes when everything is answered, a line that names nothing, the words' own ledger, what a can-do rests
  on; what a close decides and the line after it are the kernel's `line_rule.py`), `lesson_ops.py` (`learner_record`'s
  op `lesson`, parsed, and its answers made evidence) and `lesson_texts.py` (everything the tutor's model reads of it).
  The service half is `lesson_desk.py`, below.
- **The lesson's call** (P16g;
  [`every_lesson_has_its_call.md`](../../04_solution_strategy/decisions/every_lesson_has_its_call.md)):
  `lesson_sheet.py` (the sheet: its parts and limits, how it is read, stored and shown, and `sheet_waiting`, the only
  place that decides which one waits), `call_course.py` (what a call takes from its course), `tutor_call_block.py` (the
  block and what it says of each part), `call_word_lists.py` (the three lists the learner can ask for), `kept_call.py`
  (the kept file: the learner's own lines, the sheet the call opened with, the task of a call with no sheet),
  `call_desk_texts.py` (what its review is answered), `call_measure.py` (a call that measures), `call_talk.py` (how
  Lelik talks in it: words and a pace, the coach's or code's), `call_pace.py` (how fast he spoke in the end, told to the
  coach), `call_evidence.py` (what is on record of a call read again), `call_found.py` (what the last reviewed call left
  for the next lesson, and what happened in it), `call_tries.py` (when a failed review is tried again),
  `call_unread.py` (code's marks of a call nobody has read, and what the coach is told of it), `call_steps.py` (the task
  of an intake's call, as the coach wrote it), and for the reading of a call before its review `call_marks.py` (the
  marks of the learner's answers) and `call_reading_texts.py` (what the reader is asked), and for its bricks
  `call_talk_read.py` (the call as a talk) and `call_brick_texts.py` (what that reader is asked). The service half is
  `call_read_task.py`, `call_bricks.py` and `call_desk.py`, below.
- **What a course computes and shows** (P16e): `word_lists.py` (the learner's three lists, learnt, under review and
  next, each defined once; the words of a day: the round, the one easy word of a quiet day, another each day (with none
  due, `practice.py` gives one phrase of a recent lesson), the stuck ones; how the words go: due, due some days ago,
  new, failing, answered on the last day any was), `homework_kept.py` (whose homework an answer is about, for a lesson
  from before every one had its call and for a meeting of the intake), `lesson_size.py` (how much the last lessons held, beside the
  length agreed), `ask_once.py` (the one-time question of a line, until it is marked asked), `practice.py` (what the
  daily message practises, by the day plan's row: the words with the way each is asked and the page of their meanings,
  and on an ordinary day how they go), `views.py` (the summary's sections and the runs each stands in; the plan run has
  the chat's), `strands.py` (what they say: the words, the checks of forms (those due, and all of the nearest day to
  come), the kinds of work, the voice partner's line with how the last lesson's call stands, its sheet, and what of them touches
  its line or its plan; how the course goes, the lesson's plan and how its parts stand, what was planned and not
  reached, the last lessons, the learner's dates and wishes are the kernel's strands), `line_state.py` (under the next line, in a
  chat with no lesson open: of each thing it names, by its id and the pack's name, the label with its day and the days it came right and
  wrong, writing and speaking apart, from any lesson or call, with the words of the last miss; at most `LINE_STATE_MAX` characters;
  silent in an intake and without a pack; `decisions/learning_line_state.md`) and `pages.py` (`levels.md`,
  `words.md`, `can-dos.md` and `programme-items/<part>.md`, a page per part of the course's own pack copy, and for a
  part that only another held pack has a line that this copy lacks it; a course item has its labels there, a shaky one
  with the reason its last write gave, cut to 160 characters, one held in part with the corner not seen, and after each the days the
  item came right or wrong since the label was written, `answers_since.py`: of the last two weeks, and said to be that when the label is
  older). `typical_mistakes.py` renders one page more,
  `typical-mistakes.md`: the mistakes usual for the learner's first language up to their level (A1 while none is placed,
  so the first evenings have it), from the course's pack copy, grouped by how to correct them (its docstring says which
  records and why). The tutor reads it before a lesson and before it mends or records sentences of the learner's own, as
  the type's page and the step texts say; it gives the id an error is recorded by. With no first language on record, or
  one no pack covers, it says so in one line. The fold opens no page, so `LearningFold.places` puts the page's text
  before the places.
- **What the fold may write** (the kernel's `TypeFold`, `extension/fold.py`): `fold_writes.py` says for each kind of
  item (`result`, `heard`, `verdict`, `sample`, `error`) what it means, what must hold and why it is refused. Nobody
  sees these writes, so where code cannot tell, it refuses: what the learner had been sent that day, or in the answer
  they replied to, proves nothing; a miss counts only when the phrase is named afterwards; what an earlier fold took
  away, or was said in a call earlier that day, is not known, and after a phrase sheet any kept phrase may have been
  read; a phrase the tutor took out of the rounds takes no result, which would put it back; at most three phrases of the
  other side are added a day. `said_words.py` finds words in what was said: exactly where a pass rests on the find,
  widely where the find forbids one, and in both without the marks of italics and bold. `fold_places.py` lists for the
  fold's request the places where the record may lack something, by the numbers of the turns: due phrases in the
  learner's own words, messages with no evidence, the phrases added and how many are to recognise, the phrases of
  `to_understand` not kept, and a task written at a close and not given yet: whether code still gives it or it is an
  errand. `to_understand` is a declared field of a plan's line (`vocabulary.yaml`); a line may lack it. The service half
  is `services/coaching_types/learning/fold_writes.py` (`LearningFold`): a phrase goes by
  `WordsLedgerService.learner_record`, dated its message's day and of no block, so it joins no lesson, sheet or call;
  evidence by the run of its message. words.md is read anew for each item, so a fold applied again writes nothing twice.
  The type's policy says `writes_records` (`template.yaml`, `gardener`); the half is built by `coaching_setup.learning_fold`, the `fold` of its
  `TypeEntry`. The whole way from a fold's answer to the record is `test_fold_writes_whole_path.py`, and
  `test_fold_text_type_writes.py` holds the table in `FOLD.md` to the kinds and keys the code takes.
- **What the fold must put right** (`decisions/fold_puts_the_record_right.md`). `fold_gaps.py` counts what is wrong or unfinished
  (mistakes without an id of any day, a known label with a miss that was recorded or got its id since, items of a finished part with no answer of that day) and
  writes the block behind the places: the forms of the objects, the gaps, the answers of the talk's days, the labels, the
  items up to `typical_mistakes.index_level` (never below the level of an item already on record), where the list of typical mistakes ends for the fold too (`for_the_fold`). `fold_amends.py` judges `correct`, `split`, `withdraw`, `label`, `leave` and `fact`. A
  reason for leaving a gap is a value of `learning:gap_answer` under the gap's key; a label's key holds its newest miss, so another miss
  asks anew. Both read `Shelf`, which `coaching_setup._shelf` reads for each item. A new kind is a function in `_JUDGES` and a line of
  the block's text; one that sets a value also needs its attribute in `FOLD_SETS`.
- **A finished sitting read for its bricks**, the forms and phrase blocks of the pack. The pure half: `talk_list.py` parts the list a
  reader is asked about into calls (in an assessment every half-level, without what is whole in writing; a line brings the earlier mark,
  words and corner); `talk_brick_texts.py` is what is asked, whole, in one function; `brick_answer.py` is the answer's shape and its strict reader, `talk_answer.py` makes one item of the kind `brick` of each quote; `fold_bricks.py` judges
  it (registered with `fold_writes.py`, and not among `KINDS`, which `FOLD.md` offers the fold); `brick_label.py` sets the label
  by rule from the mark and all answers on record. Its docstring is the table: a right answer never lowers a label. The
  label value `in_part` says right in their own words with a main corner not seen yet, and `check` holds that corner. It is
  not among `KNOWN`; the map's count takes it for not new and still in need of a place, while what is whole in writing (`known_paper`) needs none,
  unless speaking holds the brick as `unknown` or `shaky`. The learner hears of `in_part` as "one side shown" (the line MARKS says so to the tutor).
  Whole has a name in each skill (`lesson_rule.WHOLE_IN`): `known_paper` in writing, `said_right` in speaking, which settles nothing for
  writing. The count and the fold's judge keep each to its skill; the tutor's `coaching` tool does not, since the kernel's `ValueRule` is not given the key. The judges take the skill as a parameter, writing unless said.
  With a lesson open the summary names the corner of what its line or its plan works on (`strands.lesson_forms`), so that a task can call for it. What the judges share is
  `fold_judging.py`. The records count for the cards as any answer does: a brick read as right in writing and missed in
  one call brings `mistake-only-in-the-transcript`, in an assessment too. The path over the store is `test_assessment_read.py`.
  `LearningFold` joins it to the kernel (`ReadsTalk`; `coaching/ENGINEERING.md`, "A talk gone over once more"): it reads the sittings of the
  intake (`TRIAL_LINE`) and the lessons (next point). The session itself is in the model's view, so each request brings an index of the messages that
  can be quoted, by number (`talk_shown.messages_index`), and with none there is nothing to ask. The labels come from every request's answer. From the
  fold to the labels: `test_assessment_read_whole_path.py`.
- **Lessons read too.** Every lesson somebody held is read at its fold, not one that
  code alone opened to keep a phrase. Its list is shorter (`talk_list.py`): the half-level writing is placed at and the next, what
  is held below them as `unknown`, `shaky` or `in_part` or has a check that is due, and what has an answer on record in these turns, whatever its level. What was
  missed gets a `next_check` four days after the lesson (`brick_label.CHECK_AFTER`), or the day after a reading that came later; the sitting the words are
  from decides, so a lesson read together with an assessment has it too. A right answer takes away a check that was due, of a known brick as well. The request names the messages that
  are of a lesson and says that an exercise followed is no evidence for `right` (`talk_shown.of_lessons`); in an assessment it is, so the general text does not say it. No plan
  waits for a lesson's reading (`plan_awaits`), since what one lesson shows changes no map.
  **The labels of forms and phrases in writing have one writer**, the reading, so all who else would write one are told, each where
  it works: the tutor by the line MARKS of the summary, which holds the whole rule, since code prints it only while it is true and the step
  texts know nothing of it (`views.MARKS` in the chat, before and in a sitting alike; `MARKS_PLANNING` in a planning run, which records no answers and may
  excuse an item; none in a call's review, which is asked for no label); the line is never cut (`SummarySection.kept`). The fold by a paragraph of its block, when a reading follows its writes.
  **What a fold leaves to that reading** is one rule (`fold_gaps.ToRead`, found by `LearningFold._to_read` from the records and the turns): a gap
  of a brick in writing whose answer, or whose lesson, stands on turns the reading gets, when the brick is on its list. Every other gap is named, and as the
  fold's own to fill: of a miss outside a sitting, of a form the lesson worked on that the list has not, of a talk whose reading said nothing of it. A brick missed since the lesson
  before with no label at all is such a gap too, since the tutor writes none. A turn kept from the fold before is taken for one still to be read, so a gap on it may come one fold late.
  Such a reading puts on record what a learner writes right without ever having worked on it, so the card `long-unseen` comes only for what a unit's
  plan names (`answer_cards.long_unseen`). Tests: `test_lesson_read_list_and_dates.py`, `test_writing_has_one_marker.py`, `test_writing_marker_leaves_nobody_out.py`,
  `test_what_is_left_to_the_reading.py`, `test_lesson_read_whole_path.py`.
- **The end nobody made** (`fold_end.py`; `decisions/homework_written_at_the_close.md`). At a quiet fold the last
  lesson, still open, or over and owing its call without a task or a sheet written at its end, is the first gap,
  answered by `lesson_end`: `why` is what stopped it, `homework_message` the learner's task for the call, and
  `call_sheet` the sheet. A silence judges nothing: that the learner stopped is kept as the reason, and what of the line
  is answered is counted, so such a lesson too is done once its call is in; of a line that names no ids the review's word
  that the call showed what it was for decides (`LineRule.unsaid_by`: this fold, the day's
  end, the phrase sheet). A lesson whose call is in already is asked for no homework. The task goes out only together with a sheet that holds; one that does not is refused by
  itself and the next fold is asked again. The gap says whether the lesson counts with the call or what it still lacks, by
  the judge of its close (`Standing.ended`, `owes_alone`), and the message promises no more. The half calls `FoldItem.end` with the closer `fold`; `lesson_size` says of
  such a lesson that they fell silent. The way from the fold to the message the learner gets is `test_fold_end.py`.
- **A typical mistake counts under its item** on the cards that follow one thing (`cards.ByItem`, `card_facts.by_item`).
- The words ledger: `ledger_rules.py` (the format of a words line, named by `template.yaml`'s `rules: words`),
  `word_schedule.py` (the word clock, which reads that format), `item_clock.py` (the clock's whole table, and the hold: a
  phrase corrected in a lesson comes back at least every 25 days until it is said right in a call), `word_leech.py`
  (the leech threshold).
- The learner record tool's pure side: `learner_record_write.py` (the lines code builds) and `learner_record_texts.py`
  (its declaration and answer texts).
- **The course's pack** (P16b). The bot reads the packs from Firestore at start, each language by itself, and gives them to
  the type's descriptor (`../../04_solution_strategy/decisions/coaching_packs_in_firestore.md`). What an author writes is a
  folder of text, one per language; the upload command parses it, and a folder that cannot be parsed whole is refused:
  - `course_pack.py`: `parse_packs`, which reads each folder in the one of two layouts it is in. The first
    (`pack.yaml` with `language` and `stages`, and `course_map.md`, read by `course_map.py`) gives a `CoursePack`; no
    shipped pack is in it any more, and nothing uses it. Any file or manifest key of the second makes the folder a pack of
    records, which then needs all its files.
  - `pack_parse.py`: the second layout, one record a line. A line that starts with `- ` and a pack id is a record or a
    refusal naming the file and line, never skipped. Its docstring lists the refusals. `ids.lock` holds every id the
    pack ever had: a record is retired, never removed. A pack has a file for each half-level it teaches at, any of
    the scale `A0` to `C2+` (`HALVES` in `pack.py`).
  - `pack.py`: the frozen records, and `parts_of`, the records as a course's copy stores them, by part (the lists are
    `registers`, a register's own lines, and `lists-<half>`, what a half-level says of them; `order-<half>` the steps a
    half-level is taught in, read from its numbered list: items, can-dos, words and reason: the unit's map and plan texts read them, a lesson does not). The
    files' other prose is in no part. `Pack.halves` and `halves_of(part names)` say which half-levels a pack or a copy has:
    what comes next is the next of those, never of the scale. A0 is part of level A1 (`level_of`).
  - `value_rule.py`: what is refused of a value because of the packs held: `other` as the language with the name of one
    there is a pack for, a `frame`, or a programme plan, past the last level of the course's pack, and a skill placed at a
    half-level that pack lacks. `CourseThings` (`lesson_rule.py`) lets evidence name what a pack has retired, since a course's own copy may still teach it; `ids`, from which a lesson's plan
    draws, leaves it out.
  - `packs/es/` under `src/skills/projects/types/learning/`: Spanish as spoken in Spain, A1 to B2 in the second layout. `test_pack_spanish_content.py` checks what the
    parser lets through: the counts, every id named anywhere, a check task for every can-do, room in every part.
  - `pack_use.py`: `pack_spec`, the kernel's pack point: the pack by `learning:language`, what a copy holds, and the
    content a plan is checked against, built from the course's own copy, the order inside each half-level in question
    last, with its reasons: `part_reads` names the copy's parts it needs.
  - `map_count.py`: what the answer to every write of a map says of it (`PackSpec.plan_count`): the points of the level, from
    where each skill stands to the frame's end, that have no unit and no label that settles them (known in use, known on paper in writing, too early, excused), and the new points beside
    each unit's lessons. Its docstring is the rule. `pack_records.py`: what it shares with `pack_use.py`.
  - `pack_stored.py`, `pack_upload.py`: the pack as Firestore keeps it and back, with `PACK_LAYOUT`, the number of that
    shape; and what an upload may not do (lose an id, take another pack's name) and changes. The command is
    `python -m scripts.coaching.language_pack`, put together in `src/composition/language_pack_setup.py`. What the bot does
    at start is `src/composition/language_pack_start.py`: which version it takes, and what a bad one costs. Before
    it takes a pack it builds the type over that pack alone (`descriptor_alone`) and validates it as the start does.
- The course's words:
  `topic_map.py` (a block's status from `words.md`), `phrase_sheet.py`.
- The cards whose moment code counts: `cards.py` (each kind with the runs it is counted in, when it is pending and when
  it is over: its docstring is the table), `learning_signal.py` (the kinds and their card files),
  `learning_signal_finders.py` (the word that keeps failing), `learning_signal_texts.py`. A new kind is a value, a card
  file and a row of `cards.py`. The silence ladder
  (`learning_silence.py`) was deleted in P9: the kernel's ladder replaced it (`src/domain/coaching/ladder.py`).
- The voice tutor's pure side: `tutor_binding.py`, `tutor_call_block.py`, `tutor_call_review_texts.py`,
  `tutor_lesson_opening.py`, `voice_lesson_note.py`, `lesson_call.py`.

**How a lesson is kept.** The tutor's model sends `learner_record` with `op: lesson` and an `action`: `open`, `record`,
`close`, or `report` for a lesson told of later. `src/services/coaching_types/learning/lesson_desk.py` answers it, one
desk per run; its docstring is the table of every action in every state of the evening. What to know before changing it:
- **The evidence of a call is written first, whatever becomes of the rest**, through the kernel's write path (so it takes
  the pack version in force), and the answer says so: no refusal asks for an answer the learner already gave. Every
  action takes evidence, and the op goes into the same `records` call as the evening's phrases and sheet, so a turn
  needs one call.
- **The end is one call.** The close of today's lesson (the tutor's, or a report that writes one whole) brings the last
  answers, why the line stopped, `homework`, the learner's task as the goodbye gives it, and `call_sheet`, written anew
  from what was really met; of a meeting of the intake it brings `call_steps` in its place, unless its record has one
  already or `homework` says that they want no calls. The first in a run that leaves one of them out comes back with what is missing and why; the
  next is taken as it comes. That it was asked lives on the desk, one a run, so a turn run again is asked anew. The phrase
  sheet sent after a close that came back goes out and closes nothing: one answer says one thing of the lesson. When no
  second close comes, the fold ends the lesson once they are quiet. A sheet that does not hold is refused by itself and the lesson closes all the same. A lesson
  whose call is in already owes neither, and an old lesson never does; a meeting of the intake owes neither, only its
  `call_steps`.
- **The task stands in the goodbye.** The learner may ring the moment the talk is over, so nothing of it waits five
  minutes any more. What it says is one text for the tutor and the fold (`call_task_texts.py`): how to ring and to send as
  fact, and no phrase to have ready that the sheet looks for. Whether the lesson counts with the call is not in it: the
  answer to the close says it, and the goodbye repeats that. Only the task the fold writes for a lesson nobody ended is given by code, in the programme's hours
  (`SittingRecord.kept_text`; `coaching/ENGINEERING.md`, "The text a closed sitting keeps").
- **The homework is the call, and only the call answers it.** `homework` holds the task as it was given, `call` whether
  it is done. A lesson with the field `call` is left out of what a typed answer to homework may be about
  (`homework_kept.answered_of`): "I did it" settles nothing. Once the call is in the homework is done
  (`homework_kept.homework_is_in`): a task still kept for the morning is not posted, and none is asked for or taken,
  whoever ends the lesson. A lesson from before, and a meeting of the intake, go on as they were.
- **A lesson is planned by what the last ones held.** While none is open the chat and the plan run show, for the last
  three, the learner's messages, the parts finished of those planned, the new phrases and who ended it, beside
  `learning:lesson_length` (`lesson_size.py`; the count is the kernel's `SittingRecord.messages`, the opening message
  included). Facts alone: no pace is computed from them and nothing is refused by them. The texts say what follows: the
  call is taken out of the evening and not added to it, so the chat part gets about two thirds of those messages, with
  three or four new phrases; every scene, mending and extra costs messages, and what stands last falls out.
- **A lesson's plan is counted in turns.** `LESSON_BOX` asks for them (`Planned.turns`): each part of a new plan says how
  many of the learner's messages it is meant to take, and an opening without that is refused. The open lesson's state then
  shows planned and had, part by part, and what is left ([coaching](../coaching/ENGINEERING.md), "The turns of a plan").
  A generation whose tools predate the field learns of it from the refusal.
- **A line's one-time question waits until it is marked asked.** `ask_once` is a field of the line (`vocabulary.yaml`).
  The open lesson's line shows it with
  whether it is recorded as asked, and one an earlier lesson left stays in sight there; a lesson that ends without it hands it, quoted, to the planning of the
  next, unless a line still to come holds the same words. The mark is `asked_once` of the op `lesson`, with any action,
  and goes on the open lesson's record, else on the last one's, as the question's words: they outlive the line's id
  when the unit is planned again (`ask_once.py`). A name that tells no question marks none, and the rest of the call is done.
- **The close says the next line with its `what`**, whole and quoted, when the plan gives one: the lesson's text has the
  tutor tell the learner what comes next, and the run's summary was written before the close moved the course.
- **A line is taught when** the tutor says it was run to its end, everything it names, items, can-dos and check tasks,
  has an answer, right or wrong, in this lesson or an earlier partial one of the same line, also one held under an
  earlier version of the unit's plan (the kernel's rule, `line_rule.py`), and **this lesson's own call is in**. Answers
  add up over the lessons of a line; a call does not, since a line could else close on an evening that was never said
  aloud. Until then the lesson is `partial` with no flag: held, and only its call missing. Sending the lesson's phrase
  sheet closes the lesson and says nothing of the line, since code may send it into a silence: the answers and the call
  decide, as after any end nobody spoke. The coach's own `cut_short` is a judgement, and holds the line. A line that names
  nothing, and a meeting of the intake, are covered by any answer or phrase of the lesson.
- **`call` is written by code alone.** The kernel writes `owed` with the first write of every new lesson of a plan line,
  whoever opens or reports it (`LineRule.owes`), so a lesson opened for one saved phrase is no way round the need; the
  call's desk writes `in`. A record without the field is of before there was one and owes nothing: that is the only
  switch between old and new.
- **A lesson of a line is opened with the tutor's plan and the sheet of its call** (`lesson_plan`, the kernel's piece;
  `coaching/ENGINEERING.md`, "A sitting's plan"; `call_sheet`, `lesson_sheet.sheet_schema`): refused without either, in
  one sentence for both. So a call rung in the middle of the evening has its matter already. A meeting of the intake takes no sheet but
  `call_steps` (below). A
  lesson code opened, by a phrase or a sheet, takes both with a later action; the same fields change them, and the sheet
  before is not kept. One reported whole keeps no plan, and the answer says so. The desk checks nothing of it: it hands
  it on with the ids Learning vouches for (`known`: the learner's words, read only when a plan came, and what the packs
  teach: items, spelling rules, can-dos, check tasks). A change of the plan sent with a close is kept also when the
  close is refused, and the answer says both.
- **The task of an intake's call is `call_steps`** (`call_steps.py`): one text in steps, in the form
  `coach-call-brief` gives, on the record of its meeting (a field written by code alone). It is no sheet: no lesson
  waits for its call or owes one. Any action of the op takes it, only for a meeting of an intake that is going on; code
  holds it to being there and to its length (`STEPS_MAX`), and a longer one is refused whole. Every call of that intake
  plays the one written last until a newer one is written (`steps_in_force`, by the instant of writing, not by the
  meeting's day); one of an earlier intake is never played. So a text sent for another meeting while the open one has
  its own takes that one's place. While such a meeting is open the chat's summary says whether it is written.
- **The lists of `learner_record` are text arguments** (`records`, `evidence`, `lesson_plan`, `call_sheet`;
  `decisions/claude_list_arguments_as_text.md`). One that does not read as JSON is refused (`records`) or named beside
  the desk's answer (the others), and the call is failed.
- **An answer does not repeat the summary**: the plan, what is answered and what is not, and the days a line was begun on
  stand in the next turn's summary. Only a close names what is missing, since that is why the line stays.
- **A line one of whose things nobody reached is left by `next_line`** at a close, naming the line that follows too; what was
  not reached stands among the open points. `leave_out` changes the lesson's plan alone.
- **An error may name the typical mistake it is a case of** (`mistake`, an id of the pack's `XL` records), so that one that
  returns can be followed. The kernel's write holds it to the ids the descriptor hands in (`CourseThings.mistakes`).
  Such an error is followed as that mistake and is not counted as a miss of the item the mistake belongs to: the coach
  leaves `item` out on purpose, on a point taught that evening. One that names neither is kept, and the answer to its
  write says that it counts against nothing (`NamedThings.unnamed`).
- **A label that says known is answered with what speaks against it** (`LabelOf`, the kernel's `known_marks.py`): the wrong
  verdicts and the errors of that item, and the errors of a typical mistake of it, in the label's skill, since the label
  before (one that a correction replaces is none). Told, never refused. Which item a mistake belongs to is asked of the
  pack of the course's own language (`CourseThings.mistaken_items`), for this and for the hint `new-form-begins`: two
  packs may give one id to two mistakes.
- **A card of a code fact is ranked only while its fact is handed over**, on a learner's message as in the day's own run:
  what the next two points say of a kind's beginning and end decides when its card is asked at all.
- **`lesson-begins` and `picks-up-after-breaking-off` do not stand together where a record tells them apart.** Only the
  first is counted by code; the other is ranked on the learner's message. So the first is over once the open lesson has
  an answer or a finished part, and never stands on a line whose last lesson broke off, by the tutor's word or because
  code closed it at the day's end or for a pause with a part of its plan not finished. Left: a learner who falls silent in an open lesson before any answer is
  recorded, since no record tells an absence from a slow reply.
- **`new-form-begins` comes once a lesson.** Practice leaves no answer on the form, and a part's state does not say since
  when it is in work, so no record tells that the form was taught. The card stays in the talk beside its turn
  (`hints_stay`), so once it came in the open lesson it is not counted again (`Facts.hints_given`); a fold in mid-lesson
  takes it from the talk, and then it may come once more. A form that a part of an earlier lesson worked on, by the state
  the tutor gave, is not new either.
- **A phrase sheet is headed by its block's topic and name.** An `update` of the block renames both. A
  course's `learner_record` says when, and which phrases are only to `recognise` (`lesson_texts.OP_WITH_LESSON`); the
  tool of a project without a course is unchanged.
- **A phrase to recognise in the day's message.** In a round it is asked from the word to its meaning
  (`word_schedule.direction_for`). A lesson's record holds its phrases as one text, so the line of a lesson's phrases names
  after them those kept to `recognise` (`practice.LESSON_HEARD`): they are shown, and not asked for.
- **Every phrase added while a lesson is open is that lesson's**, on its record, in the summary's list and on its sheet,
  with a block or without: one that mends a mistake carries none. Only a phrase of a block opens a lesson or joins one
  already closed, since nothing says of the other that it was taught. The hint `new-words-begin` ends with a phrase of a
  block alone.
- **No cap on new phrases in a course**: the plan decides. The refusal of a fourth phrase of a block a day and the field
  `asked_for_more` hold in a project without a course (`learner_record_write.py`, `capped`).
- **The day's answers find their lesson in any order.** Answers written before the lesson is opened or reported, by this
  tool or by `coaching`, are its own (the kernel's `_evidence`), and an answer goes to the line that names its item,
  whichever lesson was open: a closed lesson keeps from a later one of that day only what its line takes
  (`LESSON_BOX.rule.takes`, the kernel's), by the plan version that line ran; a meeting of the intake and a lesson of another unit keep
  everything. An answer written after a lesson's close counts for it only by a `record`, a
  `close` or a `report` in the same turn.
- **A call about a line touches that line only.** A report that names one is of that day's lesson on it, or writes one; a
  record or a close of another line than the open one is refused, its answers kept. An id in another case is
  the plan's own; one the line does not name is said to be beside it, with the line that does.
- **A phrase added for a lesson, and tonight's sheet, open a lesson nobody opened** (origin `fallback`, flag
  `fallback_open`), but in the intake: a meeting of it opens by the tutor's `open` alone, and the phrase is kept on no
  lesson. A phrase is on one lesson's record, also when a day has two. Neither is ever lost to a failure of the
  lesson: it is logged and said.
- **A lesson closed today is judged again** by a `record`, a `close` or a `report`; an amendment never moves the course
  back, so a line that was done and is then said to be cut short is taken up by opening it by name, and the answer says
  so.
- **The op is declared only once Learning is a registered coaching type** (`learning_lessons` in
  `src/composition/coaching_setup.py`), and bound only in a run the kernel bound to a course (`ProjectRun.programme`).
  Until then the tool, its note on a spoken turn and its answers are what they were.
- **Each parameter is described once**, at the declaration's top level; inside `records` a course's parameters keep types
  and enums, and the item's own description says where the words are. A project with no course keeps the longer form.
- A spoken turn's note says what of it is stored; a spoken answer is refused once and never asked for again, so a course's
  note leaves out the older one's advice to have it typed (`SPOKEN_TURN_ASK`).

The tests run whole evenings over the real hooks, kernel and ledger: `test_lesson_desk.py` on `lesson_world.py`.

**How a call of a course goes** (P16g). Everything here is reached only once Learning is a registered coaching type and
the project has a programme; before that a call, its file and its review are what
[project channels](../project_channels/ENGINEERING.md) § 16 says. What to know before changing it:
- **At the call's start** `TutorCallService` asks its optional `course` reader (`coaching_setup.learning_call_course`
  over the kernel's `call_reader.py`) beside the reads of the word files. A course gives the languages (the lesson role
  is one text for all of them and takes the one it teaches from the block's `language`), the learner's wishes (the
  newest first, whole ones up to `COURSE_WISHES_MAX`, the room the chat's summary has for them) and what the call plays.
  The block is `render_course_block`, and the call has three lists to ask for: `learnt_phrases`, `phrases_under_review`
  and `next_phrases`, each `word_lists.py`'s, without the words of the sheet that waits, which he must not say first. A
  course that cannot be read is logged; the call runs without a task, and `next_phrases` says that it does not know. A
  Learning project that is no course gets no block: none can exist (`coaching_platform_no_dual_mode.md`).
- **What a call plays** is the first of these that holds (`call_course.py`):

  | The course | The call |
  |---|---|
  | in the intake | how they speak: the steps the coach wrote last in this intake (`call_steps`), played as they are; with none written, code's three things to do, others in each call of this intake (`INTAKE_TASKS`), counted by the calls' results since the intake began, a call still being read not counted |
  | a lesson owes its call, or a call broke off within the last 25 minutes | that lesson's sheet, in a pause too |
  | the unit's lines are run and its last lesson owes no call | the unit's final task, as the course's map words it; of no lesson |
  | the call of the last sheet is in, or on its way | the same situation once more with one thing changed; practice, of no lesson |
  | no lesson has a sheet yet | a talk of their own |

- **Which sheet waits is decided in one place** (`lesson_sheet.sheet_waiting`), for the voice block, the chat and the
  review, and exactly one does. First the sheet a call opened with that broke off, sent or not, while a redial resumes
  it, nobody has read it and its lesson still has that very sheet; then the latest lesson's, while it owes its call; then the latest
  earlier lesson's that owes one, as homework not done; else the last situation once more, of no lesson. A later lesson
  that did the same line, or has a sheet for it, takes the older one's place for good, so no line is judged by two debts; the
  line is told by its words over the plan's versions (`line_versions.same_line`), as everywhere. A call sent
  and being read, or tried again after a failed review, is on its way, so that lesson's sheet does not wait; one given
  up unread is owed again. A line that is all answered and stays for its call alone says so wherever the summary names
  it (`strands.beside_line`).
- **What a sheet holds** is the table of `lesson_sheet.py`'s docstring: what the call is for (`call_gives`), the
  situation, when it is settled, what to look for by id with the moment that needs it, what may be taught, one passage
  to understand by ear, and how he talks. A sheet over a limit is refused with everything that is wrong in it (a
  required part sent in a wrong form is named for its form, not as missing), and nothing is cut: half a text would send him
  into half a scene. The coach planning an evening or ending it writes it by
  `coach-call-brief`. The quiet fold and the review writing a smaller sheet for what is missing do not open that skill:
  `FOLD.md` and `lang-call-review` themselves ask of them plainer words in `situation` for the hardest lines, and in
  each `moment` how Lelik nudges when the thing does not come.
- **In the block the sheet is the `task`**, the name the role text has always gone by. Of what is looked for he gets the
  words and not the ids. An empty part is left out whole. One principle keeps teaching and measuring apart: the first
  try is the learner's, and what comes after it may be taught, from the sheet's words and from no rule of his own.
- **A sheet that names check tasks makes its call a measure**: nothing is taught in it, and `teach` beside a check task
  is refused.
- **How Lelik talks is always given** (`call_talk.py`): the block's `talk` (sentence length, new words, their own
  language, how hard to press) and `pace` (`VoicePace`: `very_slow`, `slow`, `unhurried`, `natural`), from the sheet's
  `manner` and `pace`, written from the learner as heard so far and not from the stage. Code fills in whichever is
  missing, the words by the stage, with the learner's wishes named first, the pace by the table below; so it does for a
  call with no sheet. `Feed.pace` hands the same pace to the call setup, and the opening keeps it. The block's framing
  gives the order: what the learner asks for in the call, to its end; for the speed then `pace` alone, which the coach
  chose with the wishes in mind; for the rest `how_to_talk`, `talk`, and what the stage or the role would have him do. A
  call that measures is run once. It says too that a mood in the task is the played person's, and that he steps out of
  the part when it hurts or they are lost. It is written as directions and says once that he speaks of how he talks and
  plays only when they do, since a voice model tends to tell people what it was told.
- **Where the pace starts** (`LEVEL_PACE`; the coach's text has the same table, a test compares them), by the lower of the
  levels in listening and speaking: `very_slow` up to A1 (`A0` too), `slow` from A1+ to A2+, `unhurried` at B1 and B1+, `natural` from
  B2. The coach moves from it for the learner's wishes, for what earlier calls told, for the load asked for and for the
  scene. Where the coach named none, code takes the first of these it knows: the pace the learner last asked for in a call
  themselves; the level's; the stage's, which spans several levels and takes the slowest (`learning-words` and
  `learning-sentences` `very_slow`, `learning-grammar` `slow`, `learning-independent` `unhurried`); `very_slow`.
- **How fast he spoke comes back to the coach** (`call_pace.py`). The pace may change in the call, for that call alone.
  What the voice side reported is put into words once, when the call is sent (`LessonCall.request`), against the pace
  the block named, a wish that was not met included; it stands in the kept file above the task; and once the review is
  over code writes it as `learning:call_pace`, whatever the review recorded, so the summary's line on the last call
  tells it even when the call brought nothing else. It is no mark against the learner. Nothing reported is nothing told,
  never "as asked". A pace known to be the learner's own wish is kept by its name too (`value`), and the summary shows
  it ("pace in calls") until they ask for another, so that one wish is enough. The review itself is given the paces as
  values (`CallPaces`): the one the call began at (the one the block named, when nothing was reported) and each one
  asked for, with its minute, in a part of the kept file of their own, and its header names the paces from the slowest
  up, since "slower" means a pace only against the one it was said at. It never overrules a pace the coach wrote on a
  sheet since.
- **The stage a call is told** (the block's `mode`, `CallCourse.mode`) is the learner's as soon as the course has it, in the
  intake first of all, when the project has no mode yet. While a unit runs it is the project's mode, which a new stage
  reaches with the next unit, unless a later intake broke into that unit: what it found holds at once.
- **`next_phrases` holds only what can be said in the course's language, and nothing the learner was given before**: the
  phrases the line words itself (`to_say`), else those that stand in double quotes in the text of the pack's phrase
  items the line names. The rest of an item's text describes it in English, and nothing marks a text without quotes as a
  phrase, so an item with none gives nothing. When no item gives any, the tool says what the line is about. A phrase the
  learner's list holds, a dropped one too, is left out. A new phrase in a pack goes in double quotes, or no call names
  it.
- **A value too long for its place is cut between words** (`code_signal.cut_at_word`): in the three lists, in a course's
  block, in the call's task and on the day's message.
- **What the call is judged on is its sheet**, and nothing beside it. A phrase on hold, which only a call sets free,
  comes up when the writer of the sheet takes it; they are shown the phrases on hold for that.
- **The sheet travels with the call**: on its opening record beside the key of the lesson and its plan line (`sheet`; an
  older revision drops a key it does not know and still sends the call), then in the kept file under a heading of its
  own. The copy posted in the channel has neither it nor the pace's part: the learner never reads the scene, and may
  play it again. A call with no sheet keeps its `task` there, line breaks and all, so a task in steps comes back as
  written. A file from before may hold a list of phrases
  (`must_say`); it is still read by it.
- **Whether a passage was heard or read** (`decisions/call_text_put_away.md`): the learner may put the call's text away.
  A call that measures, and one whose sheet has `by_ear`, opens with it away (`opens_with_text_away`): the page does it at the
  first `welcome`, and the block tells Lelik to say nothing of it.
  Every block says what the text on the screen does to listening and how Lelik may ask for it, tied to the relay's note that
  this page has the button. The marks of where it went away and came back are kept with the call (`lesson_call.py`,
  `text_view`) and stand in the kept file as lines beginning `[Call page:`, not in the channel's copy. The header of
  every call review, in a course or not, says what they mean: "understood by ear" only where the text was away from before
  the passage until the answer, else that it cannot be told. Nothing is computed from them.
- **A call may measure** (`call_measure.py`'s table): the intake's, one whose sheet names check tasks, and the unit's
  final task. In the block it is a field `measure` beside `task`, the task opens with the words that this call is to
  hear how the learner speaks, and the framing says why no help is given; the block of any other call is as it was. A
  question not followed is said again in simpler words (the step's, when it gives some), then once in easier words of
  Lelik's own, and never translated, whatever the learner's wishes about their own language. In the intake's the framing
  also has Lelik tell the learner their whole side of a scene before he plays it, and again when asked
  (`tutor_call_block._THEIR_SIDE`), and the review judges by what he really told them. The
  review's header then names the text the chat judges the same sample by (`coach-intake`, `coach-block-check`,
  `coach-unit-end`), for its scale alone: the step's decision stays with the coach. A call of the intake is judged as a whole
  in the note of its sample; the can-dos of its task are recorded beside it, for the lessons, and no phrase is kept from it.
- **A sent call of a course is read whole before its review** (`call_read_task.py`, the `/worker` task
  `coaching_call_read`; its docstring is the table of every outcome). One model
  call, the first try on OpenAI as the type's policy says (below) and a later one on the project's own execution setting
  (`src/agents/coaching_call_reader_agent.py`; its instruction is the domain
  text `call_reading_texts.py`, no Firestore prompt) marks each of the learner's answers: followed Lelik or not, what
  helped, how it was said, its mistakes. The reader is given the talk alone, never the sheet or the task. Code writes
  `learning:not_followed` for each answer marked not followed, quoting the learner's line by its place in the file, then
  queues `tutor_call_review` with all the marks in its body: the review's header shows them as one reader's opinion, and
  marks too long to send are left out. A reading that fails, or a record not written, never costs the review: it is
  queued anyway (with no marks when the reading gave none) and the reading tries again by itself after `READ_WAITS_S`,
  writing records only. What is on record of a call is not written again. These records come before the review, so they
  show no review and no answer of an open lesson, and are not what an earlier review left (`call_evidence.before_review`,
  the verdicts of the next point too).
- **A call of the intake is read for its bricks beside the marks** (`call_bricks.py`;
  [`decisions/call_bricks_read_from_the_call.md`](../../04_solution_strategy/decisions/call_bricks_read_from_the_call.md)): the same
  list, judge and label rule as for a finished sitting, over the call as a talk of its own (`call_talk_read.py`), with the skill
  `speaking`. Each part of the list is a request to the same agent, all at once. The verdicts quote the call's file by place, dated by
  the call's day; the labels are `<item>:speaking`. A form Lelik said earlier in the call, or the coach wrote in the chat that day
  before it, is copied, and so is what he said in an earlier call of that day that is on record by then: the chat is read from the session and the fold archives (`services/coaching/day_talk.py`), and a day whose
  beginning is not found is no day to judge by, so nothing is asked and the next try comes. Neither reading's failure costs the other
  or the review; the next try's body says what is `left`. Code refuses a right quote as shown only when nearly all of it stands in one
  earlier line (`said_words.taken_over`; writing keeps `copied`, any run of three words), and of less the reader's own `copied` decides.
  A brick shown whole over one free quote is `in_part` with the corner "a second sentence of their own". A reading that comes through only on a late try fills the map after the plan
  of the course may have been made. One slip is one miss: an error the review records over words the reading called wrong for the same brick
  counts once (`fold_gaps.each_slip_once`), and a slip with no id blocks no right brick of the same spoken sentence.
- **The review of a lesson's call counts the labels in speaking anew** (`brick_label.recounted`, `CallBricks.recount`), those that are
  there and only from what it wrote: it makes no label, and never `said_right`, since nobody saw the corners; `known_use` is
  left to the tutor. Right answers from before a miss of a later day move no label in speaking, there or in a late reading.
- **A review that fails is tried again**, three tries, the later ones about 2 and 15 minutes after the first
  (`call_tries.py`), so it may come while a lesson runs or after one. What it writes is dated by the call's day and
  belongs to the lesson the kept file names; a lesson open in the chat stays open. The kernel drops a quote it holds
  word for word; `call_evidence.py` drops what a second model run judged or quoted otherwise, and only against what
  stood when the run began. It guards `learner_record`'s op `lesson`; evidence sent through the `coaching` tool in a
  review has the kernel's rule alone. When all three failed, the bot **goes on by itself**: three late tries, at the
  next of 08:00, 13:00 and 18:00 on the learner's clock that is an hour away or more, so for about a day. They are the
  same `tutor_call_review` task with its number and a schedule time, no scheduler and no task type of their own; the
  hours are waking ones, since a review that comes through answers in the channel. Its header says that it is late, for
  the learner to be told so, and its records are of the call's day like those of a first review.
- **The first try of the reading and the first run of the review's first try go on OpenAI** (`policy:` of the type's
  `template.yaml`, works `call_reading` and `call_review`: tier `performance`, thinking `high`;
  [`decisions/project_type_policy.md`](../../04_solution_strategy/decisions/project_type_policy.md)), not on the project's
  setting; a redelivery, every later try and a call sent again run on the project's. The review's
  task hands it to `notify(run_execution=)`; what Smart does with such a run is in the smart orchestrator's map, § 6
  ([`decisions/course_call_review_on_openai.md`](../../04_solution_strategy/decisions/course_call_review_on_openai.md)).
  The call's text is outside material, so its event says so (`TurnEvent.outside`) and stays a user item there.
- **How a call stands whose review failed is `learning:call_unread`**, written by code through `tutor_call_record.py`
  (`Actor.CODE`, so no step counts as at work) and by code alone (`EvidenceKind.by_code`: the coach's tool neither
  declares its fields nor takes it, so no review can call its own call read). The log is never changed, so the newest
  mark of a file counts: `until`, the day of the last late try; `outcome` `given_up` or `read`; `line`, the plan line it
  was held for; the lesson's key in `about`. A mark without them, from an older revision, is an unread call that is not
  tried again by itself. A try of a call marked `read` runs nothing.
- **While it is unread every run that speaks to the learner knows it** (`call_unread.py`): the chat, the day's message,
  a small one too, a reminder, another call's review and the planning run read that the call was not read, how much of
  it is on record, and that nothing may be said or planned as if something was not said there. Beside its plan line the
  summary says "not judged yet" (`Views.beside_line`). Only the chat is told what to tell the learner, once, and that
  the call was not read in part. This stands for 14 days; once a call of a later day was read after the mark, a short
  line for the coach alone is left (one read before it does not count, since a call may be sent days after it was held).
- **A call sent again while it is unread gets a new try at once** (`TutorCallService.send_call_again`), from the call page and
  from an inbox item that was sent already: one for all the presses of five minutes, posted no second time. If it fails while the
  late tries are still to come, those stand; else they begin anew. A try that meets a run of the same call reads nothing beside it
  (`TutorCallReviewTask` knows its own runs; one instance), so two presses, or a press and a late try, are one reading. A call that was read, or whose first tries are still going on, stays as it is.
- **Whose words they are.** The review's run gets `RUN_FILE_KEY` with the learner's lines alone (`learner_lines`), so the
  kernel's quote check cannot find what the voice partner said, and `span` counts within those lines. A partner's reply
  that begins with `>` is written with a backslash before it in every call file, so it never reads as the learner's.
  The run's model reads the whole file inside the wrapper of outside text, under a header that says it is no request,
  and that the form asked for, repeated after the partner said it, is no recall: no right verdict, no sample, an attempt
  with help.
- **What the review writes** is `call_desk.py`'s table: evidence always, and first, whatever becomes of the rest. The
  lesson is found by the key the call opened with, whatever the day: open in the chat it is fed, closed it is judged
  again (`SittingInterface.amend`) with the evidence of this run. In that run `line_ran` answers one question, whether
  what the call was for came up: `yes` brings the call `in`, and with everything answered the lesson is done; else the
  lesson goes on owing it, and the review may write a smaller sheet for what is missing, or the same one waits again.
  That smaller sheet replaces only the one the call opened with: a sheet written since, at the goodbye, stands, for the
  learner has its task. What the lesson holds is read in the write itself, so a call that is in is never owed again.
  The answer to the review's close says each time how the lesson stands, and the review tells the learner so.
  How well it went is no part of that: weak answers count. A call of no lesson, and an old file, leave evidence only. A
  call that was never sent starts no review and is no failure.
- **A word missed in a call on a day it was answered right** gets the miss (`item_clock.missed_in_call`): its clock as
  if the pass had not been, then missed, so it is asked again the next day. A phrase that comes back in a round is not
  yet one they have when they need it. The miss always wins: where the clock of before the pass cannot be told from the
  line, it counts from the lower of the possible steps (`item_clock.py` names the cases).
- **A call resumed is one call.** Dialled again within the 25 minutes in which Lelik still remembers it, a call with the
  same lesson and sheet joins the item still unsent (`OwnerInboxService.extend`). Sent in between, or past the size a
  call may have, it is one of its own, opened with the same sheet and judged by it for the same lesson; the first of
  the two to bring the call in moves the course, and the other adds what was heard.
- **How a lesson's call stands** is decided by `kept_calls.py` alone (`HeldCall`), from the inbox, code's marks and what
  the reviews said: unsent until a day; sent and being read; unread and tried again until a day; given up, which a
  review that could not even be queued is from the start (`TutorCallService`, `unread`); read, and what it was for did
  not come up; read, and not judged. A lesson with none of these was not rung for as far as anything shows, and after a
  week the note allows for a call that was held and dropped unsent. The chat says it (`strands.py` only words it), so
  that no call made looks like one not made; while one is being read no lesson is opened, which is a sentence
  of the texts and not a refusal of code.
- **Under each message a sheet stands short** (`strands.call_sheet`): the open lesson's, else the one `sheet_waiting` gives, a debt
  of an earlier lesson named as that. The sections do not know the calls, so where a call on its way or broken off makes Lelik play
  another one, the line on the voice tutor says which (`strands.voice_tutor`). The sheet says what the call is for, the ids it looks for, and, once
  its lesson is over, which of them have nothing on record since. The whole one is as long as the rest of the summary and
  whoever is in the talk wrote it, so it stands where nothing is cut: on `client/now.md` and in the fold's record
  (`strands.whole_call_sheet`, given as `SummarySection.whole`).
- **`learning:call_result` is written once a call**, by code, beside the first sample of speech; the client wait for a
  sample of speech ends by it, so a call without one leaves the wait standing.
- **How the call went is `learning:call_task`**, the call's own record, written by code as soon as a close of the review
  says it (`outcome`: `done`, what it was for came up; `partly`, it did not or the call was broken off), with the
  lesson's key in `about`. The first word stands when a call is read again.
- **What the call found reaches the next lesson** by the chat's summary, `learning:call_found`
  (`call_found.py`'s table): whether the task was held, how fast Lelik spoke when it was not as asked, what went wrong
  with the learner's words, and the phrases missed that day, by their ids, four of each at most. It stands until a lesson is opened after the review, the next call is
  reviewed, or 14 days are over, so of two calls between two lessons it tells of the later alone. The words file does not
  say that an answer was given in a call, so the line speaks of the day and says that the miss may be from outside the
  call. The "last call reviewed" of the line on Lelik goes by the same record (`strands.last_call`), since a call may leave no sample
  of speech and so no `learning:call_result`. A note the review leaves is on `client/notes.md` and not in the line.
  The places of that call the learner did not follow stand in a line of their own, the last few by Lelik's words and
  theirs, with the count of the recent days, until a lesson is opened after both the review and the records. It is no
  level of listening, and a call without such a record has no line, which does not say that all was followed. An unread
  call's line counts these places too.
- **What happened in the call's scene** goes on in the lessons, so it stays longer: who Lelik was, what was settled, what the learner
  told of themselves. The review writes it into the `note` of a sample (`lang-call-review`), no record of its own, and the same section shows it as
  `WHAT HAPPENED IN THE LAST CALL`: in the chat, in an open lesson too, in an ordinary day's message and in the planning run, until the
  next call is reviewed or 14 days are over. A mistake's note holds the right form and is never told as the story.
- **Its day.** The course's records take the client's day of the call's start (a call at half past midnight is of the
  evening before), its word results the calendar day, as the words ledger counts.

`learning_signal_finders.py` and `voice_lesson_note.py` have no production importer left (only
their tests import them); the RFC keeps them for the type's later steps (§5.6.1), so they
moved with the rest.

**Services, `src/services/coaching_types/learning/`.** Two are the kernel's calls into the type (P16e): `type_services.py`
(`LearningServices`, the type's `TypeServices`, built by `coaching_setup.learning_services`; its after-write hands the
stage to the kernel's mode mirror when a unit plan comes into force) and `fact_provider.py` (`LearningFacts`: the words
due, the round, the stuck ones and whether the intake is complete, over one read of `words.md`, never the log; the
rows the page `words.md` shows). The rest moved here in P7 unchanged in content, except for their import
paths (a host service they name is imported under `TYPE_CHECKING` only, as before):
- The voice tutor: `tutor_binding_service.py` (the one binding on the user's record), `tutor_call_service.py` (a call's
  block from the bound project, and the call sent to that project), `tutor_call_review_task.py` (the `tutor_call_review`
  worker task), `call_desk.py` (P16g: what that run's op `lesson` does), `tutor_call_handoff_service.py` (a bound call
  kept in the owner inbox), `kept_calls.py` (how the lessons' calls stand).
- `course_choice_service.py` (`CourseChoiceService`, the type's `VoiceCourses`, `domain/voice_course.py`): the open courses a
  tutor call can name (the list, the check of a named one, the choice moving the binding, and `course_of_call`, where a call that names none goes) and a kept call's course name. What
  a course's records say of it comes from `coaching_setup.learning_course_summary` (`learning:language` and `frame` over the
  store; None for a project with no programme, which is then no course); `domain/coaching_types/learning/course_name.py` names
  it. The contract: [NATIVE_CALL_APP_RFC §5.8](../../10_rfcs/NATIVE_CALL_APP_RFC.md).
- `lesson_call_item_type.py`: the owner inbox's `lesson_call` item type; its card names the course. Its call carries `pace` (`CallPace`): how fast Lelik
  spoke and what the learner asked for; absent when nothing departed from the usual speed.
- `words_ledger_service.py` (P8): `learner_record`'s writes and reads (`WordsLedgerService.learner_record`: a word or a
  block written by kind, `due_today` with each word's asking direction from the project's mode, `topic_map`,
  `send_sheet` on a chat turn only), cut unchanged from `WorkspaceService`. It repeats the workspace's registry write
  loop (read, build, write under the generation read, one re-read on a conflict) and its `[Workspace] op=` log line,
  since a service imports no other service (REQ-ARCH-22).

**Tools, `src/infrastructure/coaching_types/learning/learner_tool.py`.** The `learner_record` tool, moved here in P7
from `src/infrastructure/project_catalogue_tools.py` (which keeps `catalogue`, `learning` and the record handler, and
imports no Learning module): its declaration (`build_learner_record_declaration`, texts unchanged), its handler
(`make_learner_record_handler`: `bind_tutor`, a turn's `records`, the spoken refusal) and the spoken-turn rule
(`spoken_learning_turn`, moved whole from Smart: a Learning project's owner turn that came as a voice note gets a note
and gives no word result unless a voice tutor call's account is shown), and `tutor_bind` (P8: the `bind_tutor` answer
over the binding service). Smart no longer names the tool: since P8 it asks the `ProjectRunHooks` pair, and Learning's
part (`coaching_setup.learning_run_hooks`) declares the tool for a project with Learning's registries (hook 2) and, at
the run's start (hook 1), binds its handler to the run's record write and workspace session, with the tutor binding on
the owner's turn and the spoken turn's note as the run's summary.

**What the package declares as data.** `template.yaml`'s `tools:` names the type's own record tools and the registry
roles each writes (`learner_record: [words, blocks]`). The loader carries it as `TypePackage.tool_roles`,
`ProjectPackages.type_tool_roles()` merges every loaded type's and refuses at startup a type tool that takes a general
tool's name or role or a role another tool claims, and `compose` stamps the tool on each such ledger (`LedgerFile.tool`),
so `project_catalogue_write` names no type tool (its `GENERAL_TOOL_ROLES` holds `catalogue` and `learning`). The
`coaching/` folder reaches composition as plain text (`TypePackage.coaching_files`), and so does `packs/` (`pack_files`),
which only the upload command and a graph built without the store parse (`coaching_setup.learning_packs`).

**Composition.** `src/composition/coaching_setup.py` holds Learning's adapters to the hooks, each built where its host
service is built (its docstring's table): the packs, hook 5 (a close releases the tutor binding), hooks 1 and 2, the
words-ledger service and hook 6 (a tutor call's block, opening and lists, for the open project the host's
voice-binding read hands over). Gathering them and the files below in one place waits for a second coaching type
(COACHING_PLATFORM_RFC §6.2 ratchet note). The other composition files that
build Learning's services (`project_setup`, `tutor_call_setup`, `companion_setup`, `companion_inbox_setup`, `owner_inbox_types`, `worker_setup`,
`voice_call_end_setup`, `playbook_pilot_setup`) keep that wiring: composition may import the package (wall rule 3).

**Data and texts:** `src/skills/projects/types/learning/` (`template.yaml`, the packs, `SKILL.md`, `FOLD.md`, the
skeleton, `coaching/vocabulary.yaml`) and the box skills `src/skills/smart/lang-*`. **The type's own page and fold rules
say only what no other text a course reads says.** `SKILL.md` stands before the kernel's common text in every run's
prompt: who is who (the owner, the client and the learner are one person), what the tutor has in front of it and where
the rest is (the step texts, the unit's plan, the typical mistakes, the other pages, the assistant's memory), what is
never shown to the learner, who decides what, how a matter is carried through and what goes before what, what a learner
hears who asks what they have learnt and what comes next, and what Lelik is. `FOLD.md` makes the fold the evening's
analyst first and its clerk second. It starts from what only the fold can do (read the evening whole, with the hints and
the kept notes beside their turns, against `type_records`) and from its reader, the tutor who comes in from nothing at
the next message or at the next daily message, acts on Handoff and cannot check it. Then come the questions to sort the
talk by, of the lesson's place and of what the answers mean together, and how a finding (it quotes the learner; "in
common" needs two different messages) is kept apart from a guess (it says what would settle it; what the learner went
round is always one). Handoff then holds where the talk stopped, three findings and guesses at most, the errands and
what else it takes to go on, and nothing else; in a lesson cut in the middle the open scene comes before the analysis.
**An errand** is what the learner has still to be told or asked; the task for the call is one only where no gap asks the
fold to write it. Nothing carries it but Handoff: the daily message's run has `state.md` in its prompt as every run of
the project does (`ProjectPromptService.load`), and its event does not mention errands, so the errand's own sentence
says when it is due. Its last part says what the fold may write to the records, by the key `type_writes` of its one
answer: the text explains when an answer proves something and when to leave it alone, code checks each entry and drops
what does not hold. The text stands in the fold's request alone, so its length is paid for once a fold; it holds no
example. How `thread` and Handoff share the last exchange is said there too. The two box skills left are
`lang-word-review` (how a first answer to a word is judged) and `lang-call-review` (how a call is, beside its event
header). `lang-local-contacts` belongs to no box: it says what a talk with a real person is worth and how it is noted
(`situations`, `events`, `requests`). The older ones are deleted: `lang-lesson` and `lang-writing-feedback` gave way to
`coach-lesson`, `lang-comeback` to the day plan's comeback row, the hints and `coach-pause-return`, `lang-word-leech` to
the card `word-keeps-failing` and the measures of `learner_record`. The type's page names the three texts no step or box
names in the summary: the round's, the one on such talks, and `coach-lesson` for a text sent outside a lesson. Whether
Lelik is bound to the project stands in the summary of the learner's own turn (`tutor_binding_line`, one read of the
user's record): the page asks the tutor to offer it early, since every lesson has a call with him. Once a lesson was
held the same line says what the course's records know beside that, each part only while it is true
(`strands.voice_tutor`, over the facts the run's start read, `BoundProgramme.facts`): how the last lesson's call stands;
the day of the last call reviewed, or that none was and how many lessons were held; and the day of the nearest
situation. It gives facts and offers nothing. The kinds of work do not repeat the call. **None of them sets a tone**:
how the tutor sounds comes from the owner's persona tokens, and what they want different in a course is a `how_coached`
wish, which the summary shows in the chat, in the day's message and in a call's review, and `call_course.py` gives to
the call. The eight step texts are the skills `src/skills/smart/coach-*`, scoped to `learning`: `coach-intake` (`start`,
`intake`, `goals`, the early check), `coach-unit-map` (`plan`), `coach-plan-check`, `coach-unit-plan` (`unit_plan`, the
homework load), `coach-unit-end`, `coach-block-check` (the skill and level checks, the level change, `plateau`),
`coach-review` (`review`, `finish`) and `coach-pause-return` (both ends of a return). Each says what its step is for,
what a good result looks like and which writes end it; what code computes, refuses or shows is left to code. The ninth,
`coach-lesson`, is the lesson box's text (`boxes.py`). The tenth, `coach-call-brief`, is the same box's second text,
named by no anchor: how what Lelik plays in a call is written. It says what Lelik knows and
what the review judges by, whom he plays, in what mood and why, what may be looked for and taught by kind of thing, how
he talks to this learner, and that the learner's task and the sheet are one decision; `coach-unit-plan` and `coach-lesson`
point to it; `FOLD.md` and `lang-call-review` do not, and state themselves what they need of it for a sheet. Its last
part says how the task of a call of the intake is written (`call_steps`), and `coach-intake` points there. A unit's plan writes no scene: `coach-unit-plan` says what the lessons
bring to their calls and in what order, and a line may say in `call_gives` what its call is to show; `coach-unit-map`
has each unit name what of its task is said aloud. `coach-lesson` has each evening begin with a plan of the lesson's own
(`lesson_plan`): the unit's plan does not know who came, so the text says what to weigh (how the learner comes, the
line, how the last lessons ended, what waits), what makes a plan good and that an answer may change it. It fixes when a
line is done (everything it names has had its try, over as many evenings as that takes) and says what the three marks of
a part mean; the way there is the coach's, who reads each answer and picks the next move. The road for new things is the
usual one, less what the answers make needless. It asks for what only the learner can tell, since a sentence handed over
to be put into the language shows the form alone; so a line of the unit's plan says what is to be reached, who needs
what from whom and which phrases it brings, and never the learner's answers. It says what may become of a call still
owed, and has a way out for an evening of voice messages and a learner who has had enough. What the summary, a
parameter's description or a tool's answer already says is not said again: the reasons a lesson stopped, `next_line`,
`mistake`, a lesson without a plan. What the coach does with the learner stands before what is written down. Before its
final task the unit's plan pictures how the talk goes in life, both sides of it, and draws from it what the learner says
and what they understand, so a theme wider than the pack is worked out there; the map only gives it lessons enough.
People go on through a unit's lines where life would have it so, and the lesson goes on with whoever was there. A longer
text of the learner's comes back whole, the changed words in bold, when it will be sent, and else once it is finished;
below A2 one full of mistakes, and at any level one to be done again, gets a few points first (the lesson's text; the
cards `many-mistakes` and `text-to-send` offer the same as options). The task for the call stands in the goodbye, which
takes no question, offer or news. The plan gives each line a shape and says which items are thought known; both are
proposals and stand in fields of the line in free words, since no declared line field holds them. Step `sitting` has no
text of its own: an open lesson's anchor names `coach-lesson`, and before one opens the summary's line after the next
line does. A meeting of the intake (the stored line `trial`) is run by `coach-intake`: open or not, the state names no other text for it. What every step shares (how the learner is spoken to and
what they are never told, where the record is silent, a refused write, what goes first, a request, a pause) is not
repeated in the nine: it is the kernel's common text, `src/skills/projects/coaching/SKILL.md`, which a registered
coaching type's procedure carries (RFC §5.5.6). **The nine are marked `programme: true`**: were Learning not registered,
no list of skills would hold them, since they name a tool no run would have. **Can-dos of listening are left for
later**: the texts were written when the call page printed every word Lelik says, so nothing showed that a learner
understood by ear. The learner can now put a call's text away (VOICE_CALL_LIVE_TEXT_RFC §4.13), which can show that one
passage was understood by ear but no level: the map, the unit plan, the intake and the checks each still say in one
sentence that listening stays `not_shown`, its can-dos stay open, and no level is certified whole; the learner hears it
once, with the length of the course, in the first lesson after the map is in force (nothing records that it was said).
The code says the same in one place, `vocabulary.LATER_SKILLS`: the chat's kinds of work never name such a skill as left
out, and the intake's checklist waits for a level or `not_shown` of it but for no sample; what is recorded of it is
still shown. The day a text asks for listening, the skill leaves that tuple (`test_skills_left_for_later.py` holds the
two together). Five rules the texts share:

- **The exit write is the call's last item**, since a step is over once its exit is its latest write (RFC §5.3.7). So a
  plan revised on a check's findings is written by `plan` or `unit_plan` in a second call: written by `plan_check` after
  the answers it would leave that step at work.
- **`bound_for` stays `plan_check` while a level's first map is checked**, so that the summary shows the findings when
  they arrive (with a lesson open they wait for the plan run after it, RFC §5.4.8); the first unit is planned and run meanwhile.
- **The map and a unit's plan are made after the reply** (RFC §5.4.8): the texts that end the intake and a unit bind the
  course for the next step and leave the plan to the plan run, which loads the map's or the unit plan's text itself.
- **A reason that is gone** (a goal or situation the plan rests on) is a `replan_trigger` with `bound_for` review: the
  kernel's text has the coach ask once what takes its place (the same evening, or at the next message when it was told
  with a goodbye) and bind with the answer. The plan run (RFC §5.4.8) then makes the review and redraws the lines
  still to run, that evening and once no lesson is open; a check still awaited keeps `bound_for` until its findings are answered.
  `coach-review` and `coach-unit-end` say that this review is made after the reply, and `coach-unit-plan` that the success and the `cites` move with the reason. The goal or situation a unit is for stands in its plan's
  `cites`.
- **A name in code font is a name of the code.** `test_learning_step_texts.py` looks each up in the registry and holds
  each text to a size, because a loaded text stays in the conversation until the next fold. The same file's table
  `NUMBERS` ties a number that stands in a text and in code; a PR that gives code such a number adds its row.
- **`help` has three meanings**, explained once in `coach-block-check`: `alone`, `with_help`, and `not_done` for tried
  and not managed.

**Tests:** the moved modules' own tests are in `tests/unit/coaching_types/learning/` (the services' four files and
`test_learner_tool.py` among them); the host tests that import a Learning module stay next to the host code they test
(the Smart-level spoken-turn test is `tests/unit/agents/core/test_smart_learning_spoken_turn.py`). The words ledger's
cases are `tests/unit/coaching_types/learning/test_words_ledger_service.py`; Smart's hook call sites are tested with a
toy type in `tests/unit/agents/core/test_smart_project_run_hooks.py`. The ledger rules' test is
`tests/unit/domain/test_ledger_rules.py`. The descriptor's are `test_learning_descriptor.py` (the declarations, and that
a missing step text refuses the start), `test_learning_steps.py` (the milestones, the exit writes and the checker's
input over records), `test_learning_records.py` (a course's first records through the write service and the store) and
`test_learning_step_texts.py` (the step texts and the lesson's: scope, size, names, and the numbers that also stand in
code). The kernel's common text is held by `tests/unit/coaching/test_coaching_common_text.py`. The pages are opened
through the kernel's page service in `test_learning_pages.py`. A call's review is run whole, from the kept file to the
store, in `test_call_desk.py` and at the end of `test_tutor_call_review_task.py`.

**The hints, `src/skills/playbook_moments/moments/*_for_learning.md`.** Short texts on what tutors
know about a moment of a course, in four lists (`List: learner | answer | tutor | lesson`), chosen by the ranker on the
learner's message by their titles, and kept in the talk beside that message until the fold (`hints_stay` in the type's descriptor). They are files of the host's moment tree, not of this package: the name's
`_for_learning` keeps them to this type. How they are ranked, cut and introduced:
[project channels](../project_channels/ENGINEERING.md) § 16, "Learning's hints". Among those of the list
`lesson` are the ones whose moment code counts (`*_by_code-signal_for_learning.md`): they are ranked
only while their fact stands and is handed over: by their conditions in a run without a message of the learner's, by their titles on such a message (those of the day's message alone have no title). The ones on the state of the open lesson (`*_by_lesson-state_for_learning.md`) are asked while a lesson is open. While an assessment goes on only those named `_for_learning-or-learning-assessment` are asked;
what counts as one is said in `assessment.assessment_going_on` alone (today the intake, its sittings included), and `mode_now`
gives a run the mode (`TypeDescriptor.mode_now`). 35 kinds, on the unit and what is to be planned, the lesson, the checks, the
learner's own days, what the answers show over weeks, and the daily message. The table in `cards.py` says of each in which
runs it is counted, when it begins, how long it stands and when it is over; `course_cards.py` counts those of the
course's own records, `answer_cards.py` those of the evidence, and `card_facts.py` holds the rule of how long a fact
stands. A chat's start reads all they need already, so none of them costs a read. A word keeps failing while it fails now
(`learning_signal_finders.failing_now`: a miss among its last two answers); one card shows three at most, those missed
last, and they stand first in the chat's line.

The runs a course starts itself have theirs too: four `events/*_for_learning.md`, each certain and alone in its run (the
comeback, a pause's note, the welcome back, a call's report), and one card ranked on the ordinary day's message beside the
counted ones (`*_by_day-message_for_learning.md`); same section, "The runs a course starts itself". The pause's note waits:
`practice.compose` gives its row no line, so the day task sends none.

**The numbers of the counted cards** are first guesses, to be judged together after the first ten to twenty real lessons.

| Constant | Value | Decides | Cards |
|---|---|---|---|
| `card_facts.STANDS` | 14 days | how long a fact stands on lesson days | all "lesson days" rows of `cards.py` |
| `card_facts.COMES_BACK` | 7 days | how long one counted in whole weeks stands each time | the "weekly" rows |
| `card_facts.FRESH` | 3 days | how long the learner's own date, or a second lesson missed in a row, stands; and a talk ahead with no lesson agreed | the "three days" rows, `long-unseen`, `real-talk-ahead` |
| `coaching/cards.MOST_KINDS` | 6 kinds | how many kinds of a run reach the ranker | all |
| `learning_signal.MAX_FACTS_PER_KIND` | 3 facts | how many facts one kind brings | all that can name several things |
| `course_cards.FIRST_LESSONS` | lessons 3 to 5 | when to ask how the course suits them; to the first of the two, when a missing rhythm is said | `first-weeks-over`, `rhythm-not-agreed` |
| `course_cards.UNITS_TO_REVIEW` | 2 units | units closed since the last review | `looking-back-together` |
| `course_cards.DAYS_TO_REVIEW` | 56 days | days since the last review | `looking-back-together` |
| `course_cards.QUIET_LIFE` | 21 days | nothing of the learner's own life recorded | `life-goes-quiet` |
| `course_cards.TALK_NEAR` | 14 and 7 days | before the day of a situation: from each on the card comes up once | `real-talk-ahead` |
| `course_cards.TALK_APART` | 4 days | the least the first of the two times lasts; with less the card comes up in the last week alone | `real-talk-ahead` |
| `course_cards.MISSED` | 2 lessons | agreed lessons missed in a row | `words-but-no-lessons` |
| `card_facts.GONE` | 28 days | longer without a lesson is an absence: a break for every count, and no last lesson to speak of | all that judge or count weeks; `lesson-begins`, `words-but-no-lessons` |
| `card_facts.LESSONS_BACK` | 2 lessons | the first evenings back, on which no card judges | all that judge |
| `course_cards.RIGHT_BEFORE` | 2 rounds | right in the rounds before a talk put it right | `knows-it-only-there` |
| `answer_cards.RECENT` | 56 days | how far back misses in speech count | `right-on-paper-not-in-speech`, `sound-stays-wrong` |
| `answer_cards.RIGHT_WRITTEN`, `LOST_SPOKEN` | 2 and 2 days | right in writing, and missed in speech | `right-on-paper-not-in-speech` |
| `answer_cards.NOT_COME`, `WEEKS_OF_WORK` | 4 days, over 21 days | the days it was missed, and the time between the first and the last | `form-does-not-come` |
| `answer_cards.ALTERNATES` | 28 days | how far back the turns are looked for | `now-right-now-wrong` |
| `answer_cards.TURN_DAYS`, `TURNS` | 3 days, 2 turns | the days with an answer, and the turns of the result | `now-right-now-wrong` |
| `answer_cards.SOUND_DAYS` | 3 days | days a sound was missed on | `sound-stays-wrong` |
| `answer_cards.OLD`, `OLD_THINGS`, `NOTHING_NEW` | 60 days, 3 things, 28 days | a mistake's age, how many such, and the time with nothing new | `stuck-at-getting-by` |
| `answer_cards.CHECK_FALL` | 0.3 of the points | a check task's fall | `check-came-out-worse` |
| `answer_cards.WORSE_TONIGHT` | 3 things | right last time and missed today | `check-came-out-worse` |
| `answer_cards.HELP_WEEKS` | 14 days | between not managed even with help and managed with it | `needs-less-help-than-before` |
| `answer_cards.UNSEEN` | 42 days | without an answer (of what a unit's plan names) | `long-unseen` |
| `answer_cards.SILENT`, `WRITTEN_DAYS` | 21 days, 3 days | with nothing spoken, and the days with writing in them | `writes-but-does-not-speak` |
| `course_cards.LESSONS_GO_ON` | 2 lessons in 2 weeks | that lessons go on | `life-goes-quiet` |
| `course_cards.PARTS_TO_END`, `PARTS_LEFT` | 2 parts, 1 left | a plan's least size, and what may be left | `lesson-ends`; the second, `new-form-begins`, `new-words-begin` |

The smaller day's message (`nudge-unanswered`) and the rule of a word that keeps failing have their numbers in the kernel's
ladder and in `word_leech.py`.

## Invariants and traps

- **A hint suggests, a step text rules.** A hint names no file, tool, skill or step, so it cannot contradict where the
  course stands; a procedure belongs in a step text or a box's skill, never in a hint.
- **What a skill's evidence may come from** is declared per kind in `vocabulary.yaml` (`sources_by`, P16d): speaking only as a
  quote of a call's text, writing only from the learner's typed turns, reading and listening from either. Every kind with
  a `skill` also takes typed turns alone (`modalities`): a spoken chat turn is a request, never evidence. Whether the
  homework was done may be said aloud.
- **A counted card says when it is over.** A record holds for months, a card must not: an old fact would stand in every
  chat and take the place of tonight's. So a fact stands on the day it began and then on lesson days alone (a lesson is
  open, or agreed for today and not held yet), for `STANDS` days; one counted in whole weeks stands for `COMES_BACK` days
  and comes again when the weeks are full once more. A chat between two lessons, about the words say, brings none of the
  course's cards. The exceptions: `word-keeps-failing`, which stands until something is done about the word, and what is
  over within three days by itself. `real-talk-ahead` has two times of its own, from `TALK_NEAR` on, and each is over with
  the first lesson held in it; with no lesson agreed before a time ends, it stands on that time's first three days. In a pause
  it is silent, and a time the pause ran into begins, or goes on, when the pause ends. A day inside a pause is no lesson day. After a break (a pause, or `GONE` days without a
  lesson: all that a project closed and opened again leaves in the records) weeks of silence are counted anew, and until
  `LESSONS_BACK` lessons were held no card judges: `coach-pause-return` lets checks and the review wait too. A new kind gives its first day (`card_facts.counted`, `since`), because the kernel
  hands over the few that began last. `test_learning_counted_cards.py` holds each kind's beginning and end.
- **One thing shows one pattern.** An item's answers may fit several cards; `answer_cards.py` takes the first that fits
  (right on paper and not in speech, does not come, now right and now wrong, only in the transcript).
- **A plan's line keeps what holds and says what it lost** (P16h). `items`, `can_dos` and `check_tasks` hold bare ids:
  an object, or words beside an id, is left out and named in the answer, with the ids beside it kept. A `call_gives`
  over 300 characters is cut at its last whole word, a `to_understand` over 600 after its last whole phrase, and the
  answer says how much stayed; lengths the tool's declaration states from `vocabulary.yaml`. What is said about an id
  goes in a field of the line's own; a course with no pack writes its short names without spaces.
- **A line of an older plan may hold a scene** in `call`, `practice`, `talk` and `pace`. The four are `kept`
  (`PlanFields.kept`): readable, shown with the line at hand as material for its call's sheet, carried into a new
  version with the line, offered to none and left out with a word when sent.
- **A new course's first turn names `coach-intake`** and shows the checklist of `start`: before any write the kernel
  takes `start` as the step at work.
- **The acquaintance has an end code holds** (`steps.py`, `_START`, `_INTAKE`): `start` ends with the language, the week in
  words, its days and hour and a lesson's length; `intake` with a level or `not_shown` of each skill, the first language,
  and four things only the learner can say, which a plan is built from: `goals` (why, and why now), `situations`,
  `self_view` (what they learnt before) and `interests`. One list serves the summary, the refusal of the step's last write
  and the text; "I would rather not say" is written in its place and counts; on a situation it goes with an `outcome`, which keeps it
  out of the summary's list and of the intake call's task. No other step takes the course past an open intake. The order and the way of asking are the coach's.
  The intake also ends with what they did, counted since it began: `READING_TASKS`, `WRITING_TASKS` and `CALLS_READ`. A skill short
  of its count is closed by its `learning:level` written on a later day than the last task of any skill: a level where any evidence of the
  skill is on record since the intake began (a sample or a verdict too, which are not counted), `not_shown` always. A beginner ends by the same rule.
- **A reading task of the intake asks for the language, not for a puzzle.** `coach-intake`, meeting 2: the question asks for what the
  can-do names and nothing beyond it, since a decision or advice asked on top can be missed by a good reader. An answer that leaves
  the reading open is asked about once, with no pointer, and the reply is judged; a missed conclusion after a right reading is
  `not_done` in no case. The reply
  is counted, for dropped failures would leave only the successes and the level would drift up. Two cases leave no attempt: a reply
  that does not take up the question, and a can-do that itself names the conclusion where only that was off. The second is a
  known limit: there a success is recorded and such a miss is not. This is a judgement of the tutor, held by the text alone; code counts what is recorded.
- **What the intake's tasks add up to is counted** (`level_count.py`, the section `learning:level_count`): of reading and of writing the
  half-level the unaided attempts at can-dos since the intake began (`Facts.epoch_began`) give, or why they give none, and how many were managed
  at each half-level. The rule is that of `coach-intake`, "The level"; a test holds the two together. One condition is added and said in
  the section: one of the tasks managed lies at the half-level or higher, or who managed two and failed the only one a half-level up would be placed there.
  A text is taken for a message, since an attempt names no text. One can-do on one message is one task however often it was recorded, and one
  whose marks disagree is not managed; a can-do of another skill is none of this one's; the line tells what it leaves out. The tutor writes the level; the count stores nothing and refuses nothing.
  It stands for the moment the levels are written: in the chat of an intake, once `READING_TASKS` and `WRITING_TASKS` are in and no
  meeting is open, and by the same condition on `client/now.md` and in the fold, without the words on its use. Its limit: for a learner who will do no more
  tasks nothing is counted, and the tutor judges by the tasks themselves. That the tasks are in goes by the checklist's number, which is of records: the summary
  shows it, and a second number beside it would contradict it. Once both levels are written in this intake the section is gone. Out of an intake nobody would use it: a lesson
  decides no level, and the checks move one by a rule of their own (`coach-block-check`), which it would contradict. A course with no pack has none.
- **While a course is in its intake, practice rests** (`StepUse.rests`, declared in `steps.py`): the state shows no words due, no
  checks of forms and no phrases on hold (`learning:words`, `learning:words_due`, `learning:forms`, `learning:lesson_forms`,
  `learning:on_hold`), nor how much the last lessons held (`learning:size`, which speaks of a lesson's new phrases), and the
  morning message holds no practice: on a day with an invitation or a question,
  and on a welcome or a comeback, `practice.ASSESSMENT_LINE` says so and the message goes out; on any other none does.
- **The domain folder is domain code.** Its modules import only stdlib and `src/domain/` (`make typecheck` runs
  mypy strict over them). The services folder keeps the services' rules (domain and ports; another service only by
  constructor injection, typed under `TYPE_CHECKING`); the tool folder imports no service, as all of
  `src/infrastructure/`. They reach the general domain modules they build on (`project_registry`, `project_template`,
  `project_catalogue_write` and the like) with three-dot relative imports, and each other with one dot.
- **What a run's start may read.** The facts come from the records every run reads and one
  read of `words.md`. A chat's start also performs `strands.READS`: the words, which come with the facts; the 30 labels
  whose check is due first (`due_field: next_check`), however long ago it was set, or with a lesson open those of the
  line's items in the four skills; and the evidence of two weeks; no
  other run does. All the labels and the can-dos (220) are read by a page alone, when it is opened. A search of
  `client/` opens the pages of the root, not those of `programme-items/`; a search of that folder opens every one, and reads what they share once.
- **One day in the summary.** It speaks of the course's day, which ends at 04:00, while a word's result is dated by the
  learner's calendar: a result given past midnight is counted with the evening it closes (`word_lists.words_going`).
- **Only the lesson box makes sittings.** The kernel's line on a last lesson older than two weeks takes its day from
  `Facts.last_sitting_on`, the newest closed sitting of any box; a second box with sittings needs a day of its own there.
- **A text's version is the copy's.** The pages and the plan's check read the programme's own pack copy; only making a
  copy reads the loaded pack.
- **A name in `vocabulary.yaml` is stored data.** The golden file `tests/unit/coaching/stored_names.golden` lists each;
  a line may be added, never changed or removed (`stored_names.frozen`). YAML reads a bare `on` as true, so that value is quoted.
- **The ledger rules are loaded by name.** The template loader computes
  `src.domain.coaching_types.<code>.ledger_rules` from `template.yaml`'s `code:` (the host's one computed import, wall
  rule 7; `src/adapters/filesystem_project_template_loader.py`), and `ledger_rules.py` imports only stdlib and
  `src.domain.project_template`. Renaming the package or that file breaks startup, not an import.
- **No old paths.** Nothing is re-exported from the modules' old places in `src/domain/`, `src/services/` or
  `project_catalogue_tools`: an import of an old path fails at once. The wiring ledger
  (`tests/unit/composition/wiring_instance_ledger.txt`) names the moved service classes by their new module paths.
- **The wall.** The kernel never imports this package (`tests/unit/architecture/test_arch_coaching_wall.py`, rule 1,
  through its ban on `coaching_types`; the Learning list of `tests/support/coaching_wall.py` is empty since P7); the
  package imports from the kernel only `src.domain.coaching.api` (rule 2); no file outside `src/composition/`, the
  package's own folders and `tests/` imports it (rule 3, P8, with nothing allowed). A host file that needs Learning's
  behaviour gets it through a hook composition fills, never by an import.
- **A tool the type declares must have a handler.** Smart declares hook 2's tools on every run of the project and
  answers a call with hook 1's handler for that name; a tool hook 1 gave no handler is answered by the engine as an
  unknown tool. The words-ledger service is built only with the workspace store, which is also what gives Smart its
  record binding, so the two are absent together.

## Where to start reading

- `src/domain/coaching_types/learning/descriptor.py` and `coaching/vocabulary.yaml` — what a course is to the kernel.
- `src/domain/coaching_types/learning/word_schedule.py` and `src/domain/coaching_types/learning/ledger_rules.py` — the
  word clock and the words line.
- `src/domain/coaching_types/learning/learner_record_write.py` — what the learner record tool writes.
- `src/domain/coaching_types/learning/tutor_call_block.py` and
  `src/services/coaching_types/learning/tutor_call_service.py` — what a tutor call is given at its start, and the call
  sent to its project.
- `src/infrastructure/coaching_types/learning/learner_tool.py` — the `learner_record` tool and the spoken-turn rule.
- `src/composition/coaching_setup.py` — what Learning gives each hook.
- `tests/support/coaching_wall.py` — where the kernel and the types live.
