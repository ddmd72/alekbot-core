"""A project type's policy (`project_policy.py`, decisions/project_type_policy.md): what a piece of background work runs on,
the strict reading of the `policy:` section, and what the shipped types say."""
import copy
from pathlib import Path

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.domain.project import ProjectExecutionSetting
from src.domain.project_composition import parse_type_pack
from src.domain.project_policy import BackgroundWork, Gardener, ProjectPolicy, default_policy, parse_project_policy
from src.domain.project_template import ProjectType, TemplateError
from src.domain.user import PerformanceTier
from tests.unit.domain.project_type_fixtures import GOAL

OWN = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED, thinking_effort="low")
OTHER = ProjectExecutionSetting(provider="grok", tier=PerformanceTier.ECO, thinking_effort="medium")
NAMED = {"provider": "grok", "tier": "eco", "thinking_effort": "medium"}
SHIPPED = load_project_packages(Path(__file__).resolve().parents[3] / "src" / "skills" / "projects")


@pytest.mark.parametrize("policy", [ProjectPolicy(), default_policy("toy"), parse_project_policy({}, "pack.policy"),
                                    parse_project_policy({"first_try": {}}, "pack.policy")])
@pytest.mark.parametrize("work", BackgroundWork)
@pytest.mark.parametrize("first_try", [True, False])
def test_by_default_every_work_runs_on_the_projects_own_setting(policy, work, first_try):
    assert policy.execution(work, first_try, OWN) == OWN


def test_a_named_work_runs_elsewhere_on_its_first_try_alone_and_no_other_work_does():
    policy = parse_project_policy({"first_try": {"plan_check": NAMED}}, "pack.policy")
    assert policy.execution(BackgroundWork.PLAN_CHECK, True, OWN) == OTHER
    assert policy.execution(BackgroundWork.PLAN_CHECK, False, OWN) == OWN
    assert policy.execution(BackgroundWork.CALL_REVIEW, True, OWN) == OWN


def test_a_setting_without_an_effort_leaves_it_open():
    policy = parse_project_policy({"first_try": {"call_review": {"provider": "grok", "tier": "eco"}}}, "pack.policy")
    assert policy.execution(BackgroundWork.CALL_REVIEW, True, OWN).thinking_effort is None


def _named(**changes):
    return {"first_try": {"call_review": {**NAMED, **changes}}}


@pytest.mark.parametrize("raw, message", [
    (None, "pack.policy: must be a mapping"),
    ({"every_try": {}}, "pack.policy.every_try: unknown field"),
    ({"first_try": ["call_review"]}, "pack.policy.first_try: must be a mapping"),
    ({"first_try": {"project_fold": NAMED}}, "pack.policy.first_try.project_fold: must be one of"),
    ({"first_try": {1: NAMED}}, "pack.policy.first_try.1: must be one of"),
    ({"first_try": {"call_review": "grok"}}, "pack.policy.first_try.call_review: must be a mapping"),
    ({"first_try": {"call_review": {"tier": "eco"}}}, "pack.policy.first_try.call_review.provider: required"),
    ({"first_try": {"call_review": {"provider": "grok"}}}, "pack.policy.first_try.call_review.tier: required"),
    (_named(model="toy-model"), "pack.policy.first_try.call_review.model: unknown field"),
    (_named(provider="Grok 5"), "pack.policy.first_try.call_review.provider: must be a provider's name"),
    (_named(provider=5), "pack.policy.first_try.call_review.provider: must be a provider's name"),
    (_named(tier="best"), "pack.policy.first_try.call_review.tier: must be one of"),
    (_named(tier=["eco"]), "pack.policy.first_try.call_review.tier: must be one of"),
    (_named(thinking_effort="much"), "pack.policy.first_try.call_review.thinking_effort: must be one of"),
    (_named(thinking_effort=None), "pack.policy.first_try.call_review.thinking_effort: must be one of"),
])
def test_a_malformed_policy_is_refused_by_field_as_part_of_its_pack(raw, message):
    with pytest.raises(TemplateError) as caught:
        parse_type_pack({**copy.deepcopy(GOAL), "policy": raw})
    assert str(caught.value).startswith(message), str(caught.value)


def test_the_shipped_learning_type_tries_a_calls_review_and_reading_on_openai_first():
    first = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
    policy = SHIPPED.policy("learning")
    assert policy == ProjectPolicy({BackgroundWork.CALL_REVIEW: first, BackgroundWork.CALL_READING: first},
                                   Gardener(passes=("lesson_marks",), writes_records=True))
    assert policy.execution(BackgroundWork.PLAN_CHECK, True, OWN) == OWN


@pytest.mark.parametrize("project_type", [t.value for t in SHIPPED.types if t is not ProjectType.LEARNING] + ["", "toy"])
def test_any_other_type_and_an_unknown_one_have_the_default(project_type):
    assert SHIPPED.policy(project_type) == ProjectPolicy()


# ----------------------------------------------------------------------------- what the fold does beside its own answer


def test_a_type_names_the_folds_passes_in_order_and_whether_it_writes_to_the_records():
    raw = {"gardener": {"passes": ["toy_marks", "toy_notes"], "writes_records": True}}
    assert parse_project_policy(raw, "pack.policy").gardener == Gardener(("toy_marks", "toy_notes"), True)
    assert parse_project_policy({"gardener": {}}, "pack.policy").gardener == ProjectPolicy().gardener == Gardener((), False)


@pytest.mark.parametrize("raw, message", [
    (None, "pack.policy.gardener: must be a mapping"),
    ({"model": "toy"}, "pack.policy.gardener.model: unknown field"),
    ({"passes": "toy_marks"}, "pack.policy.gardener.passes: must be a list of names, each once"),
    ({"passes": [5]}, "pack.policy.gardener.passes: must be a list of names, each once"),
    ({"passes": ["toy_marks", "toy_marks"]}, "pack.policy.gardener.passes: must be a list of names, each once"),
    ({"writes_records": "yes"}, "pack.policy.gardener.writes_records: must be true or false"),
])
def test_a_malformed_gardener_is_refused_by_field(raw, message):
    with pytest.raises(TemplateError) as caught:
        parse_type_pack({**copy.deepcopy(GOAL), "policy": {"gardener": raw}})
    assert str(caught.value) == message


def test_the_shipped_learning_type_has_its_lessons_marked_and_its_records_written_at_the_fold():
    assert SHIPPED.policy("learning").gardener == Gardener(("lesson_marks",), True)
