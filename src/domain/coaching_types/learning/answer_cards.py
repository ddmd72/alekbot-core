"""The cards of what a learner's answers show over days and weeks (`cards.py` has the table: when each stands, and when it
is over). Pure.

Everything here is counted from the answers a chat's start reads already, at most `LOOKBACK_DAYS` back, so no card costs a
read. A card says what was recorded, never what it means: code knows of an answer that it was right or wrong, of an
attempt how much help it took, and of a day whether anything spoken or written came of it.

**One thing, one pattern** (`_pattern`). Of the ways in which one thing can fail to settle, the first that holds and
stands is the thing's, so two cards never say two things of one:

| Pattern | What holds |
|---|---|
| right in writing, gone in speech | written right on `RIGHT_WRITTEN` days or more, last time too; missed in speech on `LOST_SPOKEN` days or more within `RECENT`, last time too |
| it does not come | missed on `NOT_COME` days or more over at least `WEEKS_OF_WORK`, last time too, and on more days than it was right |
| now right, now wrong | in one skill, within `ALTERNATES`, answered on `TURN_DAYS` days or more, the result turned `TURNS` times or more, and it was not right the last two times |
| seen only in a transcript | missed in speech on one day alone and not said right since, and in writing right and never missed |

It began on the day of the last miss; of the third, on the day of the last turn. A sound (an `S` or `H` item) has its own card.

Public interface: each takes the `Facts` and gives what `CardKind.evaluate` may give, of its own `SignalKind`
    right_on_paper, does_not_come, now_and_then, only_in_transcript, sound_stays_wrong, standing_still, came_out_worse,
    less_help, long_unseen, planned_unseen, does_not_speak
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Callable, Collection, Dict, Final, List, Mapping, NamedTuple, Optional, Tuple

from ...coaching.api import LOOKBACK_DAYS, EvidenceRecord, Facts, RankedCard
from .card_facts import (COMES_BACK, Track, back_on, broken_since, counted, course_start, evidence, fresh, lesson_day, returning,
                         round_day, said_day, stands, times, tracks)
from .learning_signal import MAX_FACTS_PER_KIND, SignalKind
from .steps import level_moved
from .vocabulary import CALL_RESULT, CAN_DO_ATTEMPT, CHECK_TASK, ERROR, SAMPLE, TASK_STEP, VERDICT

RECENT: Final[int] = 56                 # the weeks in which speech misses what writing has
RIGHT_WRITTEN: Final[int] = 2           # the days it was right in writing
LOST_SPOKEN: Final[int] = 2             # the days it was missed in speech
NOT_COME: Final[int] = 4                # the days on which it was missed
WEEKS_OF_WORK: Final[int] = 21
ALTERNATES: Final[int] = 28
TURN_DAYS: Final[int] = 3               # the days with an answer in them
TURNS: Final[int] = 2                   # how often the result turned
SOUND_DAYS: Final[int] = 3              # the calls a sound was missed in
OLD: Final[int] = 60                    # two months of the same mistake
OLD_THINGS: Final[int] = 3              # how many such make a standstill
NOTHING_NEW: Final[int] = 28            # the weeks without a new item
CHECK_FALL: Final[float] = 0.3          # of a check task's points: at bands of 0 to 3, one whole band
WORSE_TONIGHT: Final[int] = 3           # things right last time and missed today
HELP_WEEKS: Final[int] = 14             # between not managed at all and managed with help
UNSEEN: Final[int] = 42                 # six weeks without an answer
SILENT: Final[int] = 21                 # three weeks with nothing spoken
WRITTEN_DAYS: Final[int] = 3

_SOUND = re.compile(r"[SH]\d+[a-z]?")
_WRITING, _SPEAKING = "writing", "speaking"
_ANSWERS: Final[Tuple[str, ...]] = (VERDICT, ERROR, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, SAMPLE)


def _latest(cards: List[RankedCard]) -> Tuple[RankedCard, ...]:
    """Those that began last, at most `MAX_FACTS_PER_KIND`."""
    return tuple(sorted(cards, key=lambda c: c.since or date.min, reverse=True)[:MAX_FACTS_PER_KIND])


def _days(count: int) -> str:
    return times(count, "day")


# ----------------------------------------------------------------------------- one thing, one pattern


class _Pattern(NamedTuple):
    kind: SignalKind
    since: date
    fields: Mapping[str, object]


def _by_thing(facts: Facts) -> Dict[str, Dict[str, Track]]:
    found: Dict[str, Dict[str, Track]] = {}
    for track in tracks(facts):
        if not _SOUND.fullmatch(track.thing):
            found.setdefault(track.thing, {})[track.skill] = track
    return found


def _paper(facts: Facts, skills: Mapping[str, Track]) -> Optional[_Pattern]:
    typed, spoken = skills.get(_WRITING), skills.get(_SPEAKING)
    if typed is None or spoken is None or typed.missed_last or not spoken.missed_last or len(typed.right) < RIGHT_WRITTEN:
        return None
    lost = [d for d in spoken.wrong if d > facts.day - timedelta(days=RECENT)]
    return _Pattern(SignalKind.RIGHT_ON_PAPER, lost[-1], {"right": _days(len(typed.right)), "wrong": _days(len(lost))}
                    ) if len(lost) >= LOST_SPOKEN else None


def _not_come(facts: Facts, skills: Mapping[str, Track]) -> Optional[_Pattern]:
    results: Dict[date, bool] = {}
    for track in skills.values():
        for day, well in track.days:
            results[day] = results.get(day, True) and well
    wrong = sorted(d for d, well in results.items() if not well)
    if len(wrong) < NOT_COME or wrong[-1] != max(results) or (wrong[-1] - wrong[0]).days < WEEKS_OF_WORK:
        return None
    if len(wrong) <= len(results) - len(wrong):
        return None
    return _Pattern(SignalKind.DOES_NOT_COME, wrong[-1], {
        "wrong": _days(len(wrong)), "since": said_day(wrong[0]), "right": _days(len(results) - len(wrong))})


def _turns(facts: Facts, skills: Mapping[str, Track]) -> Optional[_Pattern]:
    found = []
    for skill, track in skills.items():
        late = [r for r in track.days if r[0] > facts.day - timedelta(days=ALTERNATES)]
        turned = [day for (_, before), (day, well) in zip(late, late[1:]) if well != before]
        if len(late) >= TURN_DAYS and len(turned) >= TURNS and not all(well for _, well in late[-2:]):
            wrong = sum(1 for _, well in late if not well)
            found.append(_Pattern(SignalKind.NOW_AND_THEN, turned[-1], {
                "skill": skill, "right": _days(len(late) - wrong), "wrong": _days(wrong)}))
    return max(found, key=lambda p: p.since, default=None)


def _transcript(facts: Facts, skills: Mapping[str, Track]) -> Optional[_Pattern]:
    typed, spoken = skills.get(_WRITING), skills.get(_SPEAKING)
    if typed is None or spoken is None or typed.wrong or len(spoken.wrong) != 1 or not spoken.missed_last:
        return None
    return _Pattern(SignalKind.ONLY_IN_TRANSCRIPT, spoken.wrong[0], {
        "on": said_day(spoken.wrong[0]), "right": _days(len(typed.right))})


_PATTERNS: Final[Tuple[Callable[[Facts, Mapping[str, Track]], Optional[_Pattern]], ...]] = (
    _paper, _not_come, _turns, _transcript)


def _pattern(facts: Facts, skills: Mapping[str, Track]) -> Optional[_Pattern]:
    held = (found for rule in _PATTERNS if (found := rule(facts, skills)) is not None)
    return next((found for found in held if stands(facts, found.since)), None)


def _of_pattern(kind: SignalKind, facts: Facts) -> Tuple[RankedCard, ...]:
    if returning(facts):
        return ()
    found = [(thing, p) for thing, skills in _by_thing(facts).items()
             if (p := _pattern(facts, skills)) is not None and p.kind is kind]
    return _latest([counted(kind, p.since, thing, item=thing, **p.fields) for thing, p in found])


def right_on_paper(facts: Facts) -> Tuple[RankedCard, ...]:
    return _of_pattern(SignalKind.RIGHT_ON_PAPER, facts)


def does_not_come(facts: Facts) -> Tuple[RankedCard, ...]:
    return _of_pattern(SignalKind.DOES_NOT_COME, facts)


def now_and_then(facts: Facts) -> Tuple[RankedCard, ...]:
    return _of_pattern(SignalKind.NOW_AND_THEN, facts)


def only_in_transcript(facts: Facts) -> Tuple[RankedCard, ...]:
    return _of_pattern(SignalKind.ONLY_IN_TRANSCRIPT, facts)


# ----------------------------------------------------------------------------- the course's answers together


def sound_stays_wrong(facts: Facts) -> Tuple[RankedCard, ...]:
    """Over when it is said right, or no call missed it for two weeks."""
    found = []
    for track in () if returning(facts) else tracks(facts):
        lost = [d for d in track.wrong if d > facts.day - timedelta(days=RECENT)]
        if (_SOUND.fullmatch(track.thing) and track.skill == _SPEAKING and track.missed_last
                and len(lost) >= SOUND_DAYS and stands(facts, lost[-1])):
            found.append(counted(SignalKind.SOUND, lost[-1], track.thing, item=track.thing, calls=len(lost)))
    return _latest(found)


def standing_still(facts: Facts) -> Optional[RankedCard]:
    """Counted from the day the last of `OLD_THINGS` mistakes was two months old and made again. Not after a break, nor in
    the weeks in which a level moved: nothing new was given then, and the course did not stand still."""
    answers = tracks(facts)
    first: Dict[str, date] = {}
    wrong: Dict[str, List[date]] = {}
    for track in answers:
        first[track.thing] = min(first.get(track.thing, facts.day), track.days[0][0])
        wrong.setdefault(track.thing, []).extend(track.wrong)
    month, moved = facts.day - timedelta(days=NOTHING_NEW), level_moved(facts)
    if returning(facts) or broken_since(facts, month) or moved is not None and moved[0] > month or any(
            day > month for day in first.values()):
        return None
    old: List[Tuple[date, str]] = []
    for thing, days in wrong.items():
        again = sorted(d for d in days if d >= min(days) + timedelta(days=OLD)) if days else []
        if again and max(days) > facts.day - timedelta(days=NOTHING_NEW):
            old.append((again[0], thing))
    if len(old) < OLD_THINGS:
        return None
    since = sorted(old)[OLD_THINGS - 1][0]
    return counted(SignalKind.STANDING_STILL, since, items=", ".join(sorted(t for _, t in old)[:5])
                 ) if stands(facts, since) else None


def _score(e: EvidenceRecord) -> Optional[float]:
    score, most = e.fields.get("score"), e.fields.get("max")
    return float(score) / float(most) if isinstance(score, (int, float)) and isinstance(most, (int, float)) and most else None


def came_out_worse(facts: Facts) -> Optional[RankedCard]:
    """A check task's last result against the one before; else, today alone, the things missed that were right last time.
    Never across a break."""
    if returning(facts):
        return None
    tasks: Dict[Tuple[str, str], List[Tuple[float, EvidenceRecord]]] = {}
    for e in evidence(facts, CHECK_TASK) or ():
        if (share := _score(e)) is not None:
            tasks.setdefault((str(e.fields.get("task")), str(e.fields.get("skill"))), []).append((share, e))
    fallen = [(task, skill, results[-2][1], results[-1][1]) for (task, skill), results in tasks.items()
              if len(results) > 1 and results[-2][0] - results[-1][0] >= CHECK_FALL
              and results[-2][1].envelope.on < results[-1][1].envelope.on and stands(facts, results[-1][1].envelope.on)
              and not broken_since(facts, results[-2][1].envelope.on)]
    if fallen:
        task, skill, before, now = max(fallen, key=lambda f: f[3].envelope.at)
        return counted(SignalKind.CAME_OUT_WORSE, now.envelope.on, task, what=(
            f"check task {task} ({skill}) gave {now.fields['score']:g} of {now.fields['max']:g} on {said_day(now.envelope.on)}, "
            f"after {before.fields['score']:g} of {before.fields['max']:g} on {said_day(before.envelope.on)}"))
    lost = [t.thing for t in tracks(facts) if t.last == facts.day and t.missed_last and len(t.days) > 1 and t.days[-2][1]
            and not broken_since(facts, t.days[-2][0])]
    named = list(dict.fromkeys(lost))
    return counted(SignalKind.CAME_OUT_WORSE, facts.day, what=(
        f"{len(named)} items that were right the time before were missed today: {', '.join(named[:5])}")
                 ) if len(named) >= WORSE_TONIGHT else None


def less_help(facts: Facts) -> Tuple[RankedCard, ...]:
    """Over when it is managed alone or not at all, or a new attempt was made."""
    tries: Dict[Tuple[str, str], List[EvidenceRecord]] = {}
    for e in evidence(facts, CAN_DO_ATTEMPT, TASK_STEP) or ():
        if e.fields.get("can_do"):
            tries.setdefault((str(e.fields["can_do"]), str(e.fields.get("skill"))), []).append(e)
    found = []
    for (can_do, skill), made in tries.items():
        now, helps = made[-1], [str(e.fields.get("help")) for e in made]
        before = [e.envelope.on for e, help_ in zip(made, helps) if help_ == "not_done"]
        steady = helps == ["not_done"] * len(before) + ["with_help"] * (len(made) - len(before))    # it never went back
        if before and steady and helps[-1] == "with_help" and (now.envelope.on - before[0]).days >= HELP_WEEKS and (
                stands(facts, now.envelope.on)):
            found.append(counted(SignalKind.LESS_HELP, now.envelope.on, can_do, can_do=can_do, skill=skill,
                                 before=said_day(before[0]), now=said_day(now.envelope.on)))
    return _latest(found)


def long_unseen(facts: Facts, among: Optional[Collection[str]] = None) -> Tuple[RankedCard, ...]:
    """On the lesson days of its sixth week's end alone, so that each thing comes once; over when it is answered. `among`: the
    things that may come, None: any."""
    if not lesson_day(facts) or returning(facts):
        return ()
    last: Dict[str, Track] = {}
    for track in tracks(facts):
        if not _SOUND.fullmatch(track.thing) and (track.thing not in last or track.last > last[track.thing].last):
            last[track.thing] = track
    found = [counted(SignalKind.LONG_UNSEEN, t.last + timedelta(days=UNSEEN), thing, item=thing, on=said_day(t.last))
             for thing, t in last.items() if not t.missed_last and fresh(facts, t.last + timedelta(days=UNSEEN))
             and (among is None or thing in among)]
    return _latest(found)


def planned_unseen(facts: Facts) -> Tuple[RankedCard, ...]:
    """`long_unseen` of a course whose lessons are read once more. Such a reading notes everything the learner's words show, a plain
    form they never had to work on too, and to ask for each of those six weeks later would be a drill in what they can do. So only
    what a saved plan of a unit names comes: the course set out to teach it."""
    points = facts.standing.points if facts.standing is not None else None
    return long_unseen(facts, {str(i) for plan in (points.plans if points is not None else ())
                               for line in plan.outline for i in line.get("items") or ()})


def does_not_speak(facts: Facts) -> Optional[RankedCard]:
    """Counted from the last answer or call that was heard, else from the course's start. A silence longer than the
    look-back is counted from the start too, a day that stays, so the card comes round for as long as it lasts; its fact
    then names no day, since what was heard before was not read."""
    given, start = evidence(facts, *_ANSWERS), course_start(facts)
    if given is None or start is None or returning(facts):
        return None
    call = facts.latest_evidence.get(CALL_RESULT)
    floor = facts.day - timedelta(days=LOOKBACK_DAYS)
    heard = max((on for on in (*(e.envelope.on for e in given if e.fields.get("skill") == _SPEAKING),
                               *([call.envelope.on] if call is not None else [])) if on > floor), default=None)
    begun = heard or start
    since = round_day(facts, max(begun, back_on(facts) or begun), SILENT)
    if since is None or not stands(facts, since, COMES_BACK):
        return None
    written = {e.envelope.on for e in given if e.fields.get("skill") == _WRITING
               and e.envelope.on > facts.day - timedelta(days=SILENT)}
    start_said = f"since {said_day(begun)}" if begun > floor else f"for {LOOKBACK_DAYS // 7} weeks and more"
    return counted(SignalKind.DOES_NOT_SPEAK, since, start=start_said, days=_days(len(written))
                   ) if len(written) >= WRITTEN_DAYS else None
