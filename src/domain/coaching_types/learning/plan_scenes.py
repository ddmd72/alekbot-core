"""What a unit's plan is refused for: a line with no scene for the voice partner, and a unit in which nobody is called
(COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain.

Every line of a unit has one scene for him, in one of two fields. `call`: the lesson itself is held as a call; beside it
`call_gives` says what this call shows or trains that the chat cannot. `practice`: a short call beside the lesson, at the
learner's will. So whenever they ring there is something to talk about, and what only speech shows is heard in time.

| A plan is refused when | Because |
|---|---|
| a line has neither `call` nor `practice`, or both | the one leaves him with nothing to talk about, the other does not say whether the call is the lesson |
| a `call` has no `call_gives` | a call planned with no reason of its own is an extra the course drops first |
| `RUN_WITHOUT_CALL` lines running have no `call` | a call only at the unit's end finds the trouble when no line is left to mend it |

The last row alone gives way, and to one thing: the learner's own word that they want no calls or can take none, an entry of
`how_coached` that the plan cites. Code cannot read what an entry says, so it holds the plan to the citing and the coach's
text to the meaning. That the voice partner is not bound yet is no such word: binding him is the coach's own act.

Only a plan being saved is judged (`TypeDescriptor.unit_plan_rule`); one in force from before stands as it is, and its
lines without either field give a call what they gave before (`call_scene.py`). Such a line that a new version takes over
unchanged (`standing`) still stands: it is not judged for what it lacks, and a run of lines without a call ends at it, so that
another line can be changed. The changed line is judged as any new one.

Public interface:
    RUN_WITHOUT_CALL
    scene_problems(outline, cited, standing) -> tuple of sentences, each with the line and what to write; empty: the plan holds
"""
from __future__ import annotations

from itertools import groupby
from typing import AbstractSet, Any, Final, List, Mapping, Sequence, Tuple

RUN_WITHOUT_CALL: Final[int] = 3
_CALL, _GIVES, _PRACTICE = "call", "call_gives", "practice"
_WISHES: Final[str] = "how_coached:"


def _has(line: Mapping[str, Any], name: str) -> bool:
    return bool(str(line.get(name) or "").strip())


def _lines(numbers: Sequence[int]) -> str:
    return f"line {numbers[0]}" if len(numbers) == 1 else f"lines {', '.join(map(str, numbers[:-1]))} and {numbers[-1]}"


def _runs(numbered: Sequence[Tuple[int, Mapping[str, Any]]], ends: AbstractSet[int]) -> List[Tuple[int, int]]:
    """The first and the last line of each run without a `call` that is too long; the lines `ends` are in none."""
    found = []
    for apart, group in groupby(numbered, key=lambda of: _has(of[1], _CALL) or of[0] in ends):
        numbers = [n for n, _ in group]
        if not apart and len(numbers) >= RUN_WITHOUT_CALL:
            found.append((numbers[0], numbers[-1]))
    return found


def scene_problems(outline: Sequence[Mapping[str, Any]], cited: Sequence[str],
                   standing: AbstractSet[int] = frozenset()) -> Tuple[str, ...]:
    """`standing`: the numbers of the lines taken over unchanged from the plan in force."""
    numbered = list(enumerate(outline, start=1))
    written = [(n, line) for n, line in numbered if n not in standing]
    neither = [n for n, line in written if not _has(line, _CALL) and not _has(line, _PRACTICE)]
    both = [n for n, line in written if _has(line, _CALL) and _has(line, _PRACTICE)]
    unsaid = [n for n, line in written if _has(line, _CALL) and not _has(line, _GIVES)]
    bare = {n for n, line in numbered if n in standing and not _has(line, _CALL) and not _has(line, _PRACTICE)}
    free = any(name.startswith(_WISHES) for name in cited)
    # Mended by turning the call into a practice, such a line may leave a run that is too long: said at once, not on the next try.
    still = "" if free else f"; of any {RUN_WITHOUT_CALL} lines running one stays a call"
    problems = []
    if neither:
        problems.append(f"{_lines(neither)}: no scene for Lelik. Every line has one: practice, a short call beside the lesson "
                        "at the learner's will, or, where the lesson itself is to be held as a call, call with call_gives; "
                        "coach-call-brief says how a scene is written, and talk and pace beside it")
    if both:
        problems.append(f"{_lines(both)}: both call and practice. Keep call where the lesson itself is held as a call, else "
                        "practice, and do not leave the other in: a new line is sent without it, and beside line, where the "
                        f"field the line had stays by itself, it is sent as null{still}")
    if unsaid:
        problems.append(f"{_lines(unsaid)}: a call without call_gives. Say in one sentence what this call will show or train "
                        "that the chat cannot give, about these phrases or this skill; where there is nothing to say, the "
                        f"line is a practice{still}")
    if not free:
        problems.extend(
            f"lines {first} to {last}: no call among them, and of any {RUN_WITHOUT_CALL} lines running one is held as a call. "
            "Make it the line whose matter has to be said aloud to somebody who waits. Only the learner's own recorded word "
            "that they want no calls, or can take none, lifts this: name it in cites, as how_coached:<its id>"
            for first, last in _runs(numbered, bare))
    return tuple(problems)
