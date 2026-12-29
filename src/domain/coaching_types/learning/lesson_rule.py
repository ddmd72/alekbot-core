"""What Learning declares of a lesson's line for the kernel to keep it by (COACHING_PLATFORM_RFC §5.5.5, §5.6.2). Pure.

When a lesson is `done`, what a line takes of the day's answers and which line comes after are the kernel's rule, one for
every coaching type (`line_rule.py`, whose docstring is the table): the tutor's word that the line was run, and an answer
to everything it names. How a plan's parts stand, and what was planned and not reached, are the kernel's too. Here is
only what a language course has to say:

- **What a line names** (`LESSON_THINGS`): course items, can-dos and check tasks. A verdict, an error, an attempt at a
  can-do, a task's step and a check task answer the id they name. An answer that is wrong, or `not_done`, answers it all
  the same: the thing was gone through, and what the learner can do is what the evidence says.
- **A success** is a right verdict, or an attempt managed alone or with help. An error is a miss. A check task has a
  score and no verdict, so an answer to one says that it was answered and never how well.
- **A word of the learner's list** (`is_word`) may stand in a part of a lesson's plan. What was answered to it is in
  `words.md` and never in the evidence, so the kernel asks for none, and `strands.lesson` says it.
- **What a can-do rests on** is the pack's own `uses` (`CourseThings`): the course items the can-do needs. The packs say
  nothing of the kind of an item or of a check task, so those rest on nothing.
- **What a lesson's plan may work on** beside what the unit's plan names: any item, spelling rule, can-do or check task the
  packs teach (`CourseThings.ids`), since a lesson may take up what an earlier unit left open, and the learner's own words.
- **What evidence may name** (`mistakes`, `items_of`, `mistakes_of`) takes in what the packs have retired: a course teaches from
  its own copy, in which the thing may still be taught, and an answer to it must be kept. No plan is asked to take it up.
- **An item is called known** by a label `known_paper`, `said_right` or `known_use` of one skill (`LabelOf`): the first two are whole
  in writing and in speaking, by their own words alone, and settle nothing of each other; the last is the tutor's to give. What went wrong with it is an
  error or a verdict that names the item, or an error that names a typical mistake of it, in that skill or in none named:
  what was typed says nothing of the label of speaking, nor the other way round. So the cards count it too: an error of the
  mistake alone is a miss of its item (`card_facts.by_item`).
- **The day an item is checked on again** stands in its labels, one for each skill (`learning:item_label`). A can-do's
  value and a check task hold no such day.
- **A lesson owes its call** (`CALL_FIELD`). Every lesson of a plan's line has a second part, said aloud to the voice partner,
  which is its homework; the lesson is `done` once its own call is in, and until then it is held and no more. An answer
  given in an earlier lesson of the line counts, a call of one does not. The kernel writes `OWED` on every new lesson of a
  line, whoever opens or reports it, so none closes without one for having been opened by code; the call's desk alone writes
  `IN`. A lesson of before there was the field owes nothing, and the trial, which runs no line, never does.
- **Who closes a lesson and says nothing of its line** (`unsaid_by`): the phrase sheet (`SHEET`), the fold once they fell silent
  (`FOLD`), and the day's end. What is on record then decides alone: the line's answers, and the lesson's call. Only the
  tutor's own `cut_short` is a judgement.
- **A line that names nothing**, and the trial, are covered by one piece of the learner's work in this lesson, or by a
  phrase added in it. Homework is none: it is of the lesson before.

`help` in the evidence (`alone`, `with_help`, `not_done`) says how one attempt went. The kernel's marks of a plan's part
use the same words of the whole part, said by the tutor in the answer key `sitting_state`; neither is read from the other.

Public interface:
    KNOWN, IN_PART                   the values of a label that say known, and the one that says known in part
    WHOLE_IN                         which of the known ones says that an item is whole in a skill, for the two code counts
    LESSON_THINGS, LESSON_RULE       the declarations; `descriptor.py` completes the things with what the packs know
    SHEET, TUTOR                     the closers
    is_word(id), is_check(id) -> bool     whether an id is one of the learner's words, or a check task of a pack
    CALL_FIELD, OWED, IN             the record's field of the lesson's call and its values
    SHEET_FIELD                      the record's field of its sheet (`lesson_sheet.py`)
    YES, CUT_SHORT                   what the tutor says of the line at a close, the kernel's words
    CourseThings(packs)              what the packs of the record layout know of these things: called, it is
                                     `OpenPoints.rests_on`; `.ids`, everything they teach; `.mistakes`,
                                     the typical mistakes; `.mistaken_items(facts)`, the item each of the course's
                                     own language belongs to; `.items_of(facts)`, `.mistakes_of(facts)`, the ids of
                                     that language's packs alone; `.bricks_of(facts)`, its forms and phrase blocks;
                                     `.can_dos_of(facts)`, its can-dos; `.names(facts)`, the words of each thing a line may name;
                                     `.index(facts, level)`, its items up to a level with their words;
                                     `.level_answered(facts, evidence)`, the highest level of an item the evidence names
    LabelOf(things)(key, fields, facts)     whether evidence is of what a label's key names, `<item>:<skill>`; `facts`
                                     holds the course's language
    worked(view) -> bool             whether the lesson holds any work of the learner's
    beside(view, written) -> ids     what the evidence `written` answers that the lesson's line does not name
    counts(view, written) -> bool    whether any of it is work on the lesson's line
    worked_unanswered(lesson, told) -> ids   what the finished parts of its plan work on that has no answer
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Collection, Dict, Final, Iterable, Mapping, Tuple

from ...coaching.api import (RAN, Answer, EvidenceRecord, Facts, LineRule, NamedThings, NamelessLine, Opener, OpenPoints, PartStands,
                             SittingRecord, SittingView)
from .pack import GRAMMAR, LEVELS, PHRASE, CanDo, Pack, PackItem, level_of
from .pages import CAN_DOS_PAGE, ITEMS_FOLDER
from .vocabulary import (CAN_DO_ATTEMPT, CHECK_TASK, ERROR, HOMEWORK_DONE, ITEM_LABEL, LANGUAGE, SENT_CALL_ORIGIN, SKILLS,
                         TASK_STEP, VERDICT)

SHEET: Final[str] = "sheet"
TUTOR: Final[str] = "tutor"
DAY_END: Final[str] = "day_end"             # the kernel's own closer (`names.KernelCloser`)
FOLD: Final[str] = "fold"                   # nobody ended it: the fold of its talk did, once they were quiet (`fold_end.py`)
YES, CUT_SHORT = RAN
SHEET_FIELD: Final[str] = "call_sheet"
CALL_FIELD: Final[str] = "call"
OWED, IN = "owed", "in"
_MANAGED: Final[Tuple[str, ...]] = ("alone", "with_help")
_WORD = re.compile(r"W\d+")
_CHECK = re.compile(r"CHK\d+")             # the pack's own form of a check task's id (`pack.py`)
_SPELLING: Final[str] = "OR"                # of the packs' lists, the one a lesson teaches from: its entries are named in `uses`


def is_word(thing: str) -> bool:
    return _WORD.fullmatch(thing) is not None


def is_check(thing: str) -> bool:
    return _CHECK.fullmatch(thing) is not None


def item_labels(item: str) -> Tuple[str, ...]:
    """The keys of an item's labels, one for each skill (`vocabulary.yaml`)."""
    return tuple(f"{item}:{skill}" for skill in SKILLS)


@dataclass(frozen=True)
class CourseThings:
    """What the packs know of the things a line names (module docstring). A class, so that two descriptors built from one
    package are equal."""

    packs: Tuple[Pack, ...]

    def __call__(self, facts: Facts) -> Mapping[str, Tuple[str, ...]]:
        found: Dict[str, Tuple[str, ...]] = {
            can_do.id: can_do.uses for pack in self._taught(facts) for can_do in pack.can_dos if can_do.uses}
        return found

    def _taught(self, facts: Facts) -> Tuple[Pack, ...]:
        """The packs of the course's language."""
        value = facts.value(LANGUAGE)
        code = str(value.fields.get("value") or "") if value is not None else ""
        return tuple(pack for pack in self.packs if pack.code == code)

    def tasks(self, facts: Facts) -> Mapping[str, str]:
        """What each can-do and check task of the course's language asks for, in the pack's words."""
        taught = self._taught(facts)
        return {**{c.id: c.text for pack in taught for c in pack.can_dos}, **{c.id: c.text for pack in taught for c in pack.checks}}

    def names(self, facts: Facts) -> Mapping[str, str]:
        """The pack's own words of everything a line of a course in its language may name."""
        taught = self._taught(facts)
        return {**{e.id: e.text for pack in taught for e in pack.lists if e.half is None and e.id.startswith(_SPELLING)},
                **{r.id: r.text for pack in taught for r in pack.items}, **self.tasks(facts)}

    @property
    def ids(self) -> Tuple[str, ...]:
        """Every item, spelling rule, can-do and check task still taught, of every pack."""
        return tuple(dict.fromkeys(i for pack in self.packs for i in (
            *(r.id for r in pack.items if not r.retired), *(r.id for r in pack.can_dos if not r.retired),
            *(r.id for r in pack.checks if not r.retired), *(e.id for e in pack.lists if e.id.startswith(_SPELLING)))))

    @property
    def mistakes(self) -> Tuple[str, ...]:
        """The typical mistakes of every pack: what the evidence of an error may name (`mistake`)."""
        return tuple(dict.fromkeys(e.id for pack in self.packs for e in pack.errors))

    def items_of(self, facts: Facts) -> Tuple[str, ...]:
        """The items and spelling rules of the packs of the course's language: what a verdict may name."""
        return tuple(dict.fromkeys(i for pack in self._taught(facts) for i in (
            *(r.id for r in pack.items), *(e.id for e in pack.lists if e.id.startswith(_SPELLING)))))

    def bricks_of(self, facts: Facts) -> Tuple[PackItem, ...]:
        """The forms and phrase blocks still taught in the packs of the course's language: what words alone can show whole."""
        return tuple(r for pack in self._taught(facts) for r in pack.items if r.part in (GRAMMAR, PHRASE) and not r.retired)

    def can_dos_of(self, facts: Facts) -> Tuple[CanDo, ...]:
        """The can-dos of the packs of the course's language: what an attempt may name."""
        return tuple(c for pack in self._taught(facts) for c in pack.can_dos)

    def mistakes_of(self, facts: Facts) -> Tuple[str, ...]:
        """The typical mistakes of the packs of the course's language."""
        return tuple(dict.fromkeys(e.id for pack in self._taught(facts) for e in pack.errors))

    def index(self, facts: Facts, level: str) -> Tuple[Tuple[str, str], ...]:
        """The items still taught up to the whole level `level` in the packs of the course's language, by id with the pack's
        words, then the spelling rules the levels up to there place (one that no level places is of every one)."""
        up_to, taught = LEVELS[:LEVELS.index(level) + 1], self._taught(facts)
        placed = {e.id: e.half for pack in taught for e in pack.lists if e.half is not None}
        return (*((r.id, r.text) for pack in taught for r in pack.items if not r.retired and level_of(r.half) in up_to),
                *((e.id, e.text) for pack in taught for e in pack.lists if e.half is None and e.id.startswith(_SPELLING)
                  and (e.id not in placed or level_of(placed[e.id]) in up_to)))

    def level_answered(self, facts: Facts, evidence: Iterable[EvidenceRecord]) -> str:
        """The highest whole level of the course items `evidence` names, by themselves or by a typical mistake of theirs;
        the first when it names none."""
        half, of = {r.id: r.half for pack in self._taught(facts) for r in pack.items}, self.mistaken_items(facts)
        named = {i for e in evidence for i in (e.fields.get("item"), of.get(str(e.fields.get("mistake"))))}
        return max((level_of(half[i]) for i in named if i in half), key=LEVELS.index, default=LEVELS[0])

    def mistaken_items(self, facts: Facts) -> Mapping[str, str]:
        """The course item each typical mistake of the course's language belongs to, of those that belong to one. Two
        packs may give one id to two mistakes, so another language's is never asked."""
        return {e.id: e.item for pack in self._taught(facts) for e in pack.errors if e.item}


@dataclass(frozen=True)
class LabelOf:
    """Whether evidence with these fields is of the item and skill a label's key names (module docstring). A class for
    the reason `CourseThings` is one."""

    things: CourseThings

    def __call__(self, key: str, fields: Mapping[str, Any], facts: Facts) -> bool:
        item, _, skill = key.partition(":")
        if not item or skill and fields.get("skill") not in (None, "", skill):
            return False
        mistake = fields.get("mistake")
        return fields.get("item") == item or bool(mistake) and self.things.mistaken_items(facts).get(str(mistake)) == item


KNOWN: Final[Tuple[str, ...]] = ("known_paper", "said_right", "known_use")
WHOLE_IN: Final[Mapping[str, str]] = {"writing": "known_paper", "speaking": "said_right"}
IN_PART: Final[str] = "in_part"            # used right, with a main corner not seen yet; below known, and no gap to fill
LESSON_THINGS: Final[NamedThings] = NamedThings(
    line_fields=("items", "can_dos", "check_tasks"), evidence_fields=("item", "can_do", "task"),
    answers=(Answer(VERDICT, "verdict", ("right",)), Answer(CAN_DO_ATTEMPT, "help", _MANAGED),
             Answer(TASK_STEP, "help", _MANAGED), Answer(CHECK_TASK), Answer(ERROR, right=())),
    pages=(ITEMS_FOLDER, CAN_DOS_PAGE), own_ledger=is_word, other_names=("mistake",),
    open_points=OpenPoints(checks=ITEM_LABEL, check_keys=item_labels))


def worked(view: SittingView) -> bool:
    """Whether the lesson holds work on a line that names nothing (module docstring)."""
    return bool(view.record.get("words") or view.record.get("phrases")) or any(
        e.kind != HOMEWORK_DONE for e in view.evidence)


def worked_unanswered(lesson: SittingRecord, told: Collection[str]) -> Tuple[str, ...]:
    """The things a finished part of the lesson's plan works on that are not in `told`, what has an answer: what the close
    asks the tutor for (`lesson_desk.py`) and, of what was still left out, the fold (`fold_gaps.py`)."""
    done = {p.id for p in lesson.state.parts if p.stands is PartStands.FINISHED} if lesson.state is not None else set()
    return tuple(dict.fromkeys(i for p in (lesson.plan.parts_now if lesson.plan is not None else ()) if p.id in done
                               for i in p.ids if i not in told))


LESSON_RULE: Final[LineRule] = LineRule(
    opens_on=(Opener("lesson", "chat"), Opener("lesson", "intake"), Opener("phrase_or_sheet", "fallback"),
              Opener("call_review", SENT_CALL_ORIGIN)),
    nameless=NamelessLine(worked=worked), owes=(CALL_FIELD, OWED), unsaid_by=(SHEET, FOLD, DAY_END))


def beside(view: SittingView, written: Collection[str]) -> Tuple[str, ...]:
    """The ids answered in the evidence `written` (its ids) that the line does not name; none for a line that names
    nothing, which any answer is part of."""
    named = LESSON_THINGS.ids(view.line_fields)
    told = (i for e in view.evidence if e.id in written for i in LESSON_THINGS.told(e.fields))
    return tuple(i for i in dict.fromkeys(told) if i not in named) if named else ()


def counts(view: SittingView, written: Collection[str]) -> bool:
    """Whether any of the evidence `written` (its ids) is work on the lesson's line: all but the homework, which is of the
    lesson before, when it names nothing that is not on the line."""
    return any(e.id in written and e.kind != HOMEWORK_DONE and not beside(view, (e.id,)) for e in view.evidence)
