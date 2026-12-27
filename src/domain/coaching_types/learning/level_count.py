"""What the tasks of an intake add up to: the half-level of reading and of writing (COACHING_PLATFORM_RFC §5.6.1). Pure.

The tutor places both at the end of the intake's meetings, by a rule its text gives (`coach-intake`, "The level"): the highest
half-level where the learner managed most of at least three tasks tried at it or next to it, from two texts or more. The marks
of the tasks lie apart, over several meetings, some of them behind a fold; here they are added up by that rule, so that the level
rests on all of them. It is a count and no level: nothing is stored, refused or concluded by it.

| What | How |
|---|---|
| a task | a `learning:can_do_attempt` of the skill, recorded since the intake began (`Facts.epoch_began`), so a second intake starts anew |
| managed | `alone`; `not_done` is tried and not managed; `with_help` is told apart and counted as neither: what had a hint does not say what they can do unaided |
| once | one can-do on one message is one task, however often it was written down; marks of it that disagree make it tried and not managed, and the line says so |
| its half-level | the can-do's, by the packs of the course's language, retired ones too; an id no pack knows, and a can-do of another skill, are told and not counted |
| next to it | the half-level before and the one after, of those the packs have can-dos for |
| most | more than half |
| a text | one message of the learner's: a record names the message it was written on and not the text the task was about |
| one at it or higher | of the tasks managed; else a learner who managed two and failed the only one a half-level up would be placed at what they failed |

The last row is not in the step's text. The section says so where it gives the rule.

**When it stands.** For the one moment the levels are written: in the chat of an intake, once the tasks it waits for are in for both
skills (`steps.READING_TASKS`, `WRITING_TASKS`, the numbers of its checklist) and no meeting
is open (`SummarySection.inside`, `views.py`). The checklist counts records, and so does this condition: a tutor who reads there
that all is in finds the count beside it, and the count tells which records it leaves out. Once both levels are written in this
intake it is gone, whatever comes after, since it would invite writing them again. A figure before the tasks are in could only steer the next task or pass for a level. So for a learner who will do no more tasks
nothing is counted: the tutor judges by the tasks themselves, as the step's text says. Out of an intake nobody would use it: a lesson decides no level, a planning
run has none to write, and the later checks move one by another rule (`coach-block-check`: eight samples, a second occasion, scores
beside the attempts), which this count would contradict. A course with no pack has no can-do with a half-level, so nothing is
counted there. Where the tasks could not be read nothing is said either, since nobody can tell whether they are in.

Public interface:
    LevelCount(half, managed, tried, texts, lacks)      `half` None: no count, and `lacks` says why
    count_level(tries, scale) -> LevelCount             `tries`: (half-level, managed, text) of each unaided task
    LevelSection(things)(facts) -> str                  the summary's section
    LevelSection(things, whole=True)(facts) -> str      what `client/now.md` and the fold hold: the count, no word on its use
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Final, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple

from ...coaching.api import EvidenceRecord, Facts
from .assessment import assessment_going_on
from .lesson_rule import CourseThings
from .pack import HALVES, CanDo
from .steps import READING_TASKS, WRITING_TASKS
from .vocabulary import CAN_DO_ATTEMPT, LEVEL

TASKS_NEEDED, TEXTS_NEEDED = 3, 2
_SKILLS: Final[Mapping[str, int]] = {"reading": READING_TASKS, "writing": WRITING_TASKS}
_ALONE, _WITH_HELP = "alone", "with_help"
_Try = Tuple[str, bool, str]

_TITLE: Final[str] = "LEVEL COUNTED"
HEAD: Final[str] = (
    f"{_TITLE}, for you and not for them: what the unaided tasks of reading and writing recorded in this intake add up to, by the "
    "rule of `coach-intake`: the highest half-level where most of at least three tasks at it or next to it were managed, from two "
    "texts or more, and here one of those managed lies at it or higher. The meetings may still go on with the tasks in: the levels are "
    "written when that text says so. Then write what it says, unless something you saw speaks against it, and say so in `why`; where it finds "
    "no half-level, judge by the tasks themselves. Speaking is judged from the calls.")
HEAD_WHOLE: Final[str] = (
    f"{_TITLE}: what the unaided tasks of reading and writing recorded in this intake add up to. It is a count of records and no "
    "level: the levels in force are those of `learning:level`.")


@dataclass(frozen=True)
class LevelCount:
    half: Optional[str] = None
    managed: int = 0
    tried: int = 0
    texts: int = 0
    lacks: str = ""


def count_level(tries: Sequence[_Try], scale: Sequence[str]) -> LevelCount:
    """The rule of the module docstring over the unaided tasks of one skill; `scale`: the half-levels, in order."""
    if len(tries) < TASKS_NEEDED:
        return LevelCount(lacks=f"it takes {TASKS_NEEDED} unaided tasks and there {'is' if len(tries) == 1 else 'are'} {len(tries)}")
    enough = one_text = False
    for at in range(len(scale) - 1, -1, -1):
        near = [t for t in tries if abs(scale.index(t[0]) - at) <= 1]
        if len(near) < TASKS_NEEDED:
            continue
        enough = True
        managed, texts = [t for t in near if t[1]], len({text for _, _, text in near})
        most = 2 * len(managed) > len(near) and any(scale.index(half) >= at for half, _, _ in managed)
        if most and texts >= TEXTS_NEEDED:
            return LevelCount(scale[at], len(managed), len(near), texts)
        one_text = one_text or most
    return LevelCount(lacks=(
        f"the tasks that would give one were recorded on one message, and it takes {TEXTS_NEEDED} texts" if one_text else
        "at no half-level were most of the tasks at it or next to it managed, one of them at it or higher" if enough else
        f"no {TASKS_NEEDED} of the tasks lie at one half-level or next to it"))


def _text_of(attempt: EvidenceRecord) -> str:
    """The message a task was recorded on (a call's text for one that came from a file)."""
    source, turn = attempt.source, attempt.envelope.turn
    return source.file or "/".join(source.turn_ids) or (turn.id if turn is not None else attempt.envelope.id)


@dataclass(frozen=True)
class LevelSection:
    """A class, so that two descriptors built from one package are equal."""

    things: CourseThings
    whole: bool = False

    def __call__(self, facts: Facts) -> str:
        began, standing = facts.epoch_began, facts.standing
        can_dos = self.things.can_dos_of(facts)
        if not assessment_going_on(facts) or began is None or standing is None or standing.extra is None or not can_dos:
            return ""
        levels = [facts.value(LEVEL, skill) for skill in _SKILLS]
        if all(v is not None and (v.envelope.on, v.envelope.at) > (began.on, began.at) for v in levels):
            return ""
        tasks: Dict[str, List[EvidenceRecord]] = {skill: [] for skill in _SKILLS}
        for e in standing.extra.evidence.get(CAN_DO_ATTEMPT, ()):
            skill = str(e.fields.get("skill") or "")
            if skill in tasks and (e.envelope.on, e.envelope.at) > (began.on, began.at):
                tasks[skill].append(e)
        if any(len(tasks[skill]) < need for skill, need in _SKILLS.items()):
            return ""
        return "\n".join([HEAD_WHOLE if self.whole else HEAD, *(_line(skill, tasks[skill], can_dos) for skill in _SKILLS)])


@dataclass(frozen=True)
class _Task:
    """One can-do on one message, of all the records of it."""

    half: Optional[str]             # None: `foreign` or unknown
    foreign: bool                   # a can-do of another skill
    text: str
    marks: FrozenSet[str]           # the values of `help` on record
    records: int

    @property
    def disagrees(self) -> bool:
        return len(self.marks) > 1

    @property
    def counts(self) -> bool:
        return self.half is not None and bool(self.marks) and self.marks != {_WITH_HELP}


def _once(skill: str, records: Sequence[EvidenceRecord], can_dos: Sequence[CanDo]) -> List[_Task]:
    known = {c.id: c for c in can_dos}
    of: Dict[Tuple[str, str], List[EvidenceRecord]] = {}
    for e in records:
        of.setdefault((str(e.fields.get("can_do") or e.envelope.id), _text_of(e)), []).append(e)
    tasks = []
    for (named, text), same in of.items():
        can_do = known.get(named)
        own = can_do is not None and can_do.skill == skill
        tasks.append(_Task(can_do.half if can_do is not None and own else None, can_do is not None and not own, text,
                           frozenset(str(e.fields["help"]) for e in same if e.fields.get("help")), len(same)))
    return tasks


def _line(skill: str, records: Sequence[EvidenceRecord], can_dos: Sequence[CanDo]) -> str:
    halves = {c.half for c in can_dos}
    scale = tuple(half for half in HALVES if half in halves)
    tasks = _once(skill, records, can_dos)
    tries = [(t.half, t.marks == {_ALONE}, t.text) for t in tasks if t.half is not None and t.counts]
    count = count_level(tries, scale)
    said = [f"{count.half}, {count.managed} managed of {count.tried} tried at it or next to it, over {count.texts} messages of theirs"
            if count.half is not None else f"no half-level: {count.lacks}"]
    if count.half is not None and count.half == max((c.half for c in can_dos if c.skill == skill), key=HALVES.index, default=None):
        said.append(f"the pack has no task of {skill} above {count.half}, so this cannot show whether they can do more")
    if tries:
        said.append(f"managed of tried: {_by_half(tries, scale)}")
    twice = sum(t.disagrees and t.counts for t in tasks)
    if twice:
        said.append(f"{twice} recorded with marks that disagree, taken as not managed")
    said += _left_out(tasks)
    return f"- {skill}: {'; '.join(said)}"


def _by_half(tries: Sequence[_Try], scale: Iterable[str]) -> str:
    of = {half: [managed for at, managed, _ in tries if at == half] for half in scale}
    return ", ".join(f"{half} {sum(marks)} of {len(marks)}" for half, marks in of.items() if marks)


def _left_out(tasks: Sequence[_Task]) -> List[str]:
    placed = [t for t in tasks if t.half is not None]
    said = [f"{n} {words}" for n, words in (
        (sum(t.records - 1 for t in tasks), "written down again for the same answer"),
        (sum(t.marks == {_WITH_HELP} for t in placed), "done with help"),
        (sum(not t.marks for t in placed), "with no `help` on record"),
        (sum(t.foreign for t in tasks), "whose can-do is of another skill"),
        (sum(t.half is None and not t.foreign for t in tasks), "whose can-do is not one of the pack's")) if n]
    return [f"not counted: {', '.join(said)}"] if said else []
