# Decision: the target-stuck code signal counts rounds of forms and sounds from the course map

**Status:** Superseded 2026-12-21: the target-stuck signal, its threshold module and its card were deleted with the learning clock (COACHING_PLATFORM_RFC §6.3 P5a); the record stays as history.
**Date:** 2026-12-19
Human docs: docs/05_building_blocks/project_channels/README.md
Technical map: docs/05_building_blocks/project_channels/ENGINEERING.md (§ "The code signals")
User guide: none — the user guide does not describe when a stuck form is brought up

## Decision

A grammar form or a sound of the learner's course map that has gone through its rounds without passing is a second kind
of Learning code signal, `target-stuck` (`decisions/learning_run_start_signals.md` holds the shape: worked out at the
start of every run, never stored, carried to the model only by a ranked card). Its rule is
`domain/target_stuck.py`, its fact `learning_signal_texts.target_stuck_fact`, its card
`target-stuck_by_code-signal_for_learning.md`.

- **Input.** The parsed `course_map.md`, which the run-start state already holds (`LearningStateInputs.course_map`).
  `LearningSignalReader.run_start` builds the state first and gives its map to `find_signals(course_map=...)`. A
  project with no map has no such fact; a map not read or not parsing gives none and is already named unread in the
  state.
- **Which items.** By the letters of the item id, the map's own spelling: `G` is a form (threshold 2, the method's
  "not appeared after two cycles", P7 item 7), `S` a sound (threshold 4, "about four practice cycles", P11 on failure). `H` (hearing
  only, never corrected), `F` and any other letters are never counted.
- **A round and an amendment.** The run is the item's states after its last state that is not `another_round`
  (`passed`, `too_early`, `assumed` end it). The run's first state is a counted round; each later state is a counted
  round when it is written 14 or more days after the last counted round, and otherwise an amendment of the round before
  it. The method puts the check two to four weeks after the first meeting (P7 item 5), so two real rounds lie at least two
  weeks apart; a state written sooner is the tutor refining the round's record, not a new check.
- **Pending.** The item's latest state is a counted round's own and the count n is N, or n > N with (n - N) % N == 0.
- **Closure by the files.** Any state written on the item after the counting round closes the fact: `too_early` (earlier
  steps missing, the run resets), `passed`, or an `another_round` amendment naming the changed practice. The card asks
  for that state in the run it acts on. The fact comes back after N further counted rounds.
- **Fact text.** One line: the item's id (code-checked by the map's id pattern, unquoted), its name quoted through
  `signal_value`, its kind, the rounds counted, the first and last day, and that nothing was recorded after the last.
  Items go in map order, at most three per run (`MAX_FACTS_PER_KIND`); the leech's lines come first.

## Owner parameters, as answered

The recommended answers of the design were taken:

| Parameter | Value |
|---|---|
| OP1: least days between two counted rounds | 14 (`ROUND_GAP_DAYS`) |
| OP2: rounds after a recorded change before the fact comes back | N again (2 forms, 4 sounds) |
| OP3: how code knows a form from a sound | the id letters `G` / `S` |
| OP4: "about four cycles" for sounds | 4 |

If the owner answers otherwise, the constants in `target_stuck.py` change, with the one sentence of the card that states
the gap.

## Left out, on purpose

- **Phrases.** A phrase is a word of `words.md` here (the map's phrase stages are topics of `topics.md`; lessons add
  phrases as words), so a failing phrase is already a word-leech by P5's thresholds. The method's phrase half (P11) is
  covered by that count, not by this one.
- **Fluency (P14, three measurements in a row without improvement).** No record holds Lelik's rough fluency rating per
  measurement; the tutor call has no structured summary. It waits for a typed rating on the call's journal row, which
  is part of the tutor-call summary build.

## The pack sentence

The pack's `course_map.md` said "Code counts no rounds: the item's history shows them." That is no longer true:
the sentence now says that code counts the rounds from the item's history and brings the item back as a fact, and that a
state written within two weeks of a round belongs to that round. A project's copy of `course_map.md` is made from the
pack when the project is created, so an existing project keeps the earlier sentence until its copy is refreshed. The
card is right either way: it states the counting itself.

## Alternatives

- **Count every `another_round` state as a round.** Rejected: the card asks for a state on the item in the run that acts
  on it, and a state written soon after a round is meant as its amendment; counting them would raise the fact again at once.
- **Store a raise and its closing.** Rejected with the leech's design: the files show the cause, so nothing is carried.
- **A per-part line in the pack to say form or sound.** Rejected for now: the id letters are already parsed and other
  packs follow the same letters.
