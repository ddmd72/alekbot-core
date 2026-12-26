"""Model-facing text of the ranking by titles: what a learner's message in a course is judged by. Pure: stdlib and domain.

Every coaching card names its moment in one sentence, its title, in one of four classes (`moment_playbook`): the learner,
the learner's answer, the tutor, the lesson. The engine reads the state of the course, how to judge it and the talk, and
answers for each title how well it says what is going on; the tutor bot gets the best card of each class whole. So one
way tells the bot what matters now, whoever would have noticed it, and nothing is reminded of by a line of its own.

Public interface:
    ROLE_TEXT, GUIDE_TITLE, GUIDE_TEXT       the first two context sections
    TITLE_GRADES                             what each grade of a title means
    title_question(moment) -> str            the question of the moment's class about its title
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Final, Mapping

from .moment_playbook import Moment

ROLE_TEXT: Final[str] = (
    "A tutor, a bot, teaches a language in a chat. You name what is going on at this moment of the lesson, so "
    "that the tutor's next reply can take it up. You get the plan and the state of the lesson, the whole talk "
    "with the tutor's own notes on its replies (a note was a plan then, not something done), and the learner's "
    "new message. For each question, judge by what stands there."
)

GUIDE_TITLE: Final[str] = "HOW TO JUDGE"
GUIDE_TEXT: Final[str] = """
THE LESSON. A lesson is measured in the learner's messages, never in minutes: they may answer at once or an hour later. One message of theirs with the tutor's reply is a turn. The plan gives each part a number of turns; TURNS sets beside it how many the part has had, and how many the whole lesson has had of those planned.
The plan names a few parts, most of them steps towards one thing the learner could not do before; that main thing is usually the last large part, done whole and with nothing to copy. A part is finished, in work or not reached, as the state says.
A lesson goes through these stages, not always in this order:
- the opening: a small first task; what was missed last time comes early;
- something new: a moment that needs it, the learner's own try, the model, a few short turns with it, and then, after something else, a new moment that needs it with nothing to copy. Only that last one shows it is learnt. A phrase that was shown and never needed again has stopped halfway;
- the middle: the homework and the plan's one question have their place here, and so has what was put off earlier;
- the main thing: a new scene or partner, no models in sight;
- the end: one or two things of tonight needed once more, a true word on what came and what did not, the homework, what comes next.
What weighs most for the next step, the first that holds before the later ones:
1. the learner is ending the lesson or is worn out: it has to close well;
2. the turns run short for the main thing: an earlier part has gone well over its number, or the turns left hardly cover what is still open, and the main thing is untried;
3. something new has stopped halfway, or more new things come on top of it;
4. a scene goes on after it has given what it was played for;
5. past the middle, something the lesson owes has not come: homework, the plan's question, what was put off;
6. matters of weeks and months: only at a pause, or when nothing above holds.

THE ANSWER. Weigh it by what the next reply has to take up. Most weight: they could not do what was asked, or cannot be understood. Then: tonight's own point is wrong, or avoided; the same mistake has come back. Then: another form wrong. Least: typing slips and a small mistake or two in a clear answer, which nearly every answer has.

THE TUTOR. Most pairs show no fault, and then nothing here weighs. A task right after a model is meant to be easy; one right answer says nothing against it.

THE LEARNER. An ordinary answer to the task says nothing about the learner themselves. Lines spoken as a role in a scene are the role's: its trouble, plans and refusals are not theirs.
"""

TITLE_GRADES: Final[tuple[str, ...]] = (
    "It is not so.",
    "It is so in part, or it is of little weight now.",
    "It is so, and it matters now, though something else matters more.",
    "It is so, and it is what matters most here.",
)

_QUESTIONS: Final[Mapping[str, str]] = MappingProxyType({
    "learner": (
        "What has just happened with the learner themselves, as the new message shows? How well does \"The learner "
        "{t}\" say it?"
    ),
    "answer": (
        "What in the learner's answer to the last task does the tutor's next reply most need to take up? How well "
        "does \"The answer {t}\" name it?"
    ),
    "tutor": (
        "Take the pair: the tutor's last reply with its task, and the learner's answer to it; the talk before is "
        "background. What does this pair show about the tutor's part? How well does \"The tutor {t}\" say it?"
    ),
    "lesson": (
        "Set the plan, its turns and what has been done side by side, as HOW TO JUDGE says. What about the lesson's "
        "state weighs most for the next step? How well does \"{t}\" say it?"
    ),
})


def title_question(moment: Moment) -> str:
    """Raises KeyError for a moment without a list: a titled one always has it."""
    return _QUESTIONS[moment.card_list or ""].replace("{t}", moment.said_of_subject)
