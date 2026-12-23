"""What a Learning course shows of itself (COACHING_PLATFORM_RFC §5.3.4, §5.5.5, §5.6.1): its pages (`pages.py`) and
its sections of the turn summary. Pure.

How the course goes is the kernel's to say (its strands: the lines, the last lessons, the learner's dates and wishes;
what a line lacks an answer to, by the lesson box's named things). What is only of the language are these sections, which
the kernel sets among its strands:

| Section | Runs | What it says |
|---|---|---|
| `learning:now` | the chat, a call's review | the stage; in the chat the levels held and the slower pace after a break, the pace alone with a lesson open; in a call's review how many words are due today, or that it was not computed |
| `learning:words`, `learning:forms`, `learning:kinds` | the chat, no lesson open | the words, the checks of forms, the kinds of work (`strands.py`) |
| `learning:lesson` | the chat, a lesson open | the words of today, a check due on one of the line's forms |

The daily message has none: its event already carries the day's words and the phrases of the last two lessons, and a
second list beside a small round would say how much waits. What the chat reads for them beside the facts, on every turn
(`strands.READS`): the words file, the labels whose check falls due first, or those of the open line's items, and the evidence
of two weeks; a call's review
reads nothing more. The budgets are bytes, room for the fullest ordinary case; the kernel cuts what exceeds one and says
so. Text that a learner or the tutor wrote is quoted as data.

What the course shows in the project block, with the unit's plan, is `typical_mistakes.py`'s.

Public interface:
    SECTIONS
    views(layers, covers) -> Views                   layers: the names of the packs' first-language layers;
                                                     covers: `typical_mistakes.Cover` of each language they serve
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Final, Iterable, Tuple

from ...coaching.api import Facts, StateView, SummarySection, Views
from . import strands
from .pages import pages
from .typical_mistakes import Cover, prompt_view
from .vocabulary import LEVEL, RETURN_PACE, STAGE

WORDS_BUDGET: Final[int] = 1300
FORMS_BUDGET: Final[int] = 600
KINDS_BUDGET: Final[int] = 400
LESSON_BUDGET: Final[int] = 700
NOW_BUDGET: Final[int] = 400
_CHAT, _CALL_REVIEW = "chat", "call_review"         # the kernel's run kinds, as `render` receives them


@dataclass(frozen=True)
class _Chat:
    """A section of the chat alone. Compared by what it renders, so that two descriptors of one package are equal."""

    render: Callable[[Facts], str]

    def __call__(self, facts: Facts, run_kind: str) -> str:
        return self.render(facts) if run_kind == _CHAT else ""


def _now(facts: Facts, run_kind: str) -> str:
    if run_kind not in (_CHAT, _CALL_REVIEW):
        return ""
    lines = []
    stage, pace = facts.value(STAGE), facts.value(RETURN_PACE)
    in_lesson = facts.standing is not None and facts.standing.open_sitting is not None
    if stage is not None and not in_lesson:
        lines.append(f"- stage: {stage.fields.get('value')} (since {stage.envelope.on.isoformat()})")
    if run_kind == _CALL_REVIEW:
        due = facts.type_facts.typed.get("words_due")
        lines.append(f"- words due today: {'not computed' if due is None else due}")
    else:
        levels = [f"{v.key} {v.fields.get('value')}" for v in facts.values.get(LEVEL, ()) if v.fields.get("value")]
        if levels and not in_lesson:
            lines.append(f"- levels: {', '.join(levels)}")
        if pace is not None and pace.fields.get("value") == "on":
            lines.append(f"- return pace: on since {pace.envelope.on.isoformat()}")
    return "\n".join(["the course now:", *lines]) if lines else ""


SECTIONS: Final[Tuple[SummarySection, ...]] = (
    SummarySection("learning:now", NOW_BUDGET, _now, inside=True),
    SummarySection("learning:words", WORDS_BUDGET, _Chat(strands.words)),
    SummarySection("learning:forms", FORMS_BUDGET, _Chat(strands.forms)),
    SummarySection("learning:kinds", KINDS_BUDGET, _Chat(strands.kinds_of_work)),
    SummarySection("learning:lesson", LESSON_BUDGET, _Chat(strands.lesson), outside=False, inside=True),
)


def views(layers: Iterable[str], covers: Iterable[Cover] = ()) -> Views:
    return Views(pages=pages(layers), sections=SECTIONS, page_by="skill", state=StateView(reads=strands.READS),
                 prompt=prompt_view(covers))
