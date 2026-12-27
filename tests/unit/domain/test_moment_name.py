"""The moment-name grammar (`domain/moment_name.py`): every accepted form, every refusal, and the round trip
`render(parse(n)) == n` over every accepted example."""
import re

import pytest

from src.domain.exceptions import PlaybookError
from src.domain.moment_name import (
    MomentName, Restriction, RestrictionKind, parse_moment_name, render_moment_name,
)
from src.domain.moment_vocabulary import INPUTS, MODE_DIMENSION

ANY = Restriction()
GOAL_MODES = frozenset({"goal-dispatcher", "goal-engineer", "goal-shaping", "goal-mapping"})
AREA_MODES = frozenset({"area-standard", "area-topic"})
# Every input value in vocabulary order, read from the vocabulary so a new value keeps the "every value" names whole.
EVERY_INPUT = "-or-".join(INPUTS)
LEARNING_STAGES = frozenset({"learning-words", "learning-sentences", "learning-grammar", "learning-independent"})
# Every mode value as a list of the types that hold modes and of the modes no type's name stands for, in vocabulary order (a
# type sits where its first mode would), read from the vocabulary so a new value keeps the "every mode value" names whole.
EVERY_MODE = "-or-".join(dict.fromkeys(
    next((t for t, modes in MODE_DIMENSION.groups.items() if value in modes), value) for value in MODE_DIMENSION.values))


def only(*values: str) -> Restriction:
    return Restriction(RestrictionKind.ONLY, frozenset(values))


def not_(*values: str) -> Restriction:
    return Restriction(RestrictionKind.NOT, frozenset(values))


ACCEPTED = [
    ("step-reported.md", MomentName("step-reported")),
    ("step-reported_by_web-search.md", MomentName("step-reported", input=only("web-search"))),
    ("step-reported_not-by_owner-message.md", MomentName("step-reported", input=not_("owner-message"))),
    ("step-reported_for_goal-shaping.md", MomentName("step-reported", mode=only("goal-shaping"))),
    ("step-reported_not-for_area.md", MomentName("step-reported", mode=not_(*AREA_MODES))),
    ("new-work_for_goal.md", MomentName("new-work", mode=only(*GOAL_MODES))),
    ("step-reported_by_web-search_for_goal-shaping.md",
     MomentName("step-reported", input=only("web-search"), mode=only("goal-shaping"))),
    ("item-entered_by_owner-message-or-file-read-or-specialist-answer_not-for_goal-dispatcher-or-area.md",
     MomentName("item-entered", input=only("owner-message", "file-read", "specialist-answer"),
                mode=not_("goal-dispatcher", *AREA_MODES))),
    ("item-entered_not-by_worker-result-or-web-search_for_goal-engineer-or-goal-mapping-or-area-topic.md",
     MomentName("item-entered", input=not_("worker-result", "web-search"),
                mode=only("goal-engineer", "goal-mapping", "area-topic"))),
    ("spawn-or-absorb-goal.md", MomentName("spawn-or-absorb-goal")),
    ("spawn-or-absorb-goal_by_file-read_for_area-standard.md",
     MomentName("spawn-or-absorb-goal", input=only("file-read"), mode=only("area-standard"))),
    ("step2-reported_for_goal-or-area-topic.md", MomentName("step2-reported", mode=only(*GOAL_MODES, "area-topic"))),
    # Goal and area no longer cover every mode (Learning has its own): naming both is a real restriction.
    ("step-reported_for_goal-or-area.md", MomentName("step-reported", mode=only(*GOAL_MODES, *AREA_MODES))),
    ("step-reported_not-for_goal-or-area.md", MomentName("step-reported", mode=not_(*GOAL_MODES, *AREA_MODES))),
    # Nor do the three types: a learning project's name stands for its stages, and an assessment is named beside it.
    ("step-reported_for_goal-or-area-or-learning.md",
     MomentName("step-reported", mode=only(*GOAL_MODES, *AREA_MODES, *LEARNING_STAGES))),
    ("step-reported_not-for_goal-or-area-or-learning.md",
     MomentName("step-reported", mode=not_(*GOAL_MODES, *AREA_MODES, *LEARNING_STAGES))),
    ("step-reported_for_learning-or-learning-assessment.md",
     MomentName("step-reported", mode=only(*LEARNING_STAGES, "learning-assessment"))),
]


class TestParse:
    @pytest.mark.parametrize("file_name, name", ACCEPTED)
    def test_an_accepted_name_states_its_attributes(self, file_name, name):
        assert parse_moment_name(file_name) == name

    @pytest.mark.parametrize("file_name, name", ACCEPTED)
    def test_render_gives_the_same_name_back(self, file_name, name):
        assert render_moment_name(parse_moment_name(file_name)) == file_name
        assert render_moment_name(name) == file_name

    @pytest.mark.parametrize("file_name, reason", [
        ("step-reported.txt", "a moment is a .md file"),
        ("step-reported", "a moment is a .md file"),
        ("Step-reported.md", "the moment part 'Step-reported' is not"),
        ("step--reported.md", "the moment part 'step--reported' is not"),
        ("_by_web-search.md", "the moment part '' is not"),
        ("step-reported_on_web-search.md", "'on' is not a role word"),
        ("step-reported_web-search.md", "'web-search' is not a role word"),
        ("step-reported_for_goal_by_web-search.md", "'by' comes after a later role word"),
        ("step-reported_by_web-search_not-by_file-read.md", "the input dimension is restricted twice"),
        ("step-reported_for_goal_for_area-topic.md", "the mode dimension is restricted twice"),
        ("step-reported_by_rumour.md", "'rumour' is not a value of the input dimension"),
        ("step-reported_by_goal.md", "'goal' is not a value of the input dimension"),
        ("step-reported_for_web-search.md", "'web-search' is not a value of the mode dimension"),
        ("step-reported_by_web-search-or-web-search.md", "a value is repeated"),
        ("step-reported_for_area-or-area.md", "a value is repeated"),
        ("step-reported_by_web-search-or-file-read.md", "out of vocabulary order"),
        ("step-reported_for_area-topic-or-goal-shaping.md", "out of vocabulary order"),
        ("step-reported_for_area-or-goal-shaping.md", "out of vocabulary order"),
        ("step-reported_for_area-standard-or-area-topic.md", "every area mode is listed: write 'area'"),
        ("step-reported_not-for_goal-dispatcher-or-goal-engineer-or-goal-shaping-or-goal-mapping.md",
         "every goal mode is listed: write 'goal'"),
        ("step-reported_for_goal-or-goal-shaping.md", "a goal mode is listed beside 'goal'"),
        ("step-reported_for_learning-assessment-or-learning.md", "out of vocabulary order"),
        (f"step-reported_not-for_{EVERY_MODE}.md",
         "the not list excludes every mode value: the moment never applies"),
        (f"step-reported_not-by_{EVERY_INPUT}.md",
         "the not list excludes every input value"),
        (f"step-reported_for_{EVERY_MODE}.md", "the only list names every mode value: leave the mode out"),
        (f"step-reported_by_{EVERY_INPUT}.md",
         "the only list names every input value"),
        ("step-reported_by_.md", "'by': the value list is empty"),
        ("step-reported_by.md", "'by': the value list is empty"),
        ("step-reported_for_goal_.md", "'' is not a role word"),
        ("step-reported_by_-or-web-search.md", "'' is not a value of the input dimension"),
    ])
    def test_a_name_outside_the_grammar_is_refused(self, file_name, reason):
        with pytest.raises(PlaybookError, match=re.escape(f"moment name '{file_name}': ")) as refused:
            parse_moment_name(file_name)
        assert reason in str(refused.value)


class TestNameAndRestriction:
    @pytest.mark.parametrize("kind, values, value, allowed", [
        (RestrictionKind.ANY, frozenset(), "web-search", True),
        (RestrictionKind.ONLY, frozenset({"web-search"}), "web-search", True),
        (RestrictionKind.ONLY, frozenset({"web-search"}), "file-read", False),
        (RestrictionKind.NOT, frozenset({"web-search"}), "web-search", False),
        (RestrictionKind.NOT, frozenset({"web-search"}), "file-read", True),
    ])
    def test_allows(self, kind, values, value, allowed):
        assert Restriction(kind, values).allows(value) is allowed

    @pytest.mark.parametrize("kind, values", [
        (RestrictionKind.ANY, frozenset({"web-search"})),
        (RestrictionKind.ONLY, frozenset()),
        (RestrictionKind.NOT, frozenset()),
    ])
    def test_a_restriction_has_values_exactly_when_it_restricts(self, kind, values):
        with pytest.raises(ValueError, match="restriction with values"):
            Restriction(kind, values)

    def test_a_name_refuses_a_moment_part_outside_the_alphabet(self):
        with pytest.raises(PlaybookError, match="the moment part 'step_reported' is not"):
            MomentName("step_reported")

    def test_a_name_holds_concrete_values_only(self):
        with pytest.raises(PlaybookError, match=r"\['goal'\] are not values of the mode dimension"):
            MomentName("step-reported", mode=only("goal"))
