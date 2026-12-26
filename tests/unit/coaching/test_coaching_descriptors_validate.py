"""Startup validation and the registry (`src/domain/coaching/{validation,registry,switches}.py`, COACHING_PLATFORM_RFC
§5.5.10, §5.5.6, §7.5): the toy validates clean; one negative fixture per refusal. No type ships a descriptor yet
(Learning's lands in P16), so the toy is the one clean case."""
from dataclasses import replace

import pytest

from src.domain.coaching.descriptor import TypeDescriptor
from src.domain.coaching.extension.boxes import Answer
from src.domain.coaching.extension.dues import DueKind
from src.domain.coaching.extension.steps import ChecklistItem, ChecklistKind, ClientWait, ExitWrite, Milestone, StepUse
from src.domain.coaching.extension.views import Views
from src.domain.coaching.extension.vocabulary import (FROM_STEPS, Attribute, BreakKind, EvidenceKind, FieldSpec, Layer,
                                                      Origin)
from src.domain.coaching.names import Practice
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.switches import Switches, resolve
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from tests.fixtures.coaching_types import toy

ASSETS = TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)
CLEAN = toy.descriptor()


def _vocab(**change):
    return replace(CLEAN, vocabulary=replace(CLEAN.vocabulary, **change))


def _steps(**change):
    return replace(CLEAN, steps=replace(CLEAN.steps, **change))


def _plus(field, item, of="vocabulary"):
    part = getattr(CLEAN, of)
    return replace(CLEAN, **{of: replace(part, **{field: getattr(part, field) + (item,)})})


def test_the_toy_validates_clean():
    assert descriptor_problems(CLEAN, ASSETS) == ()


NEGATIVE = [
    ("page", _plus("attributes", Attribute("toy:mood", Layer.GIVEN, page="mood.md")), "page 'mood.md' does not exist"),
    ("ends_with", replace(CLEAN, dues=replace(CLEAN.dues, due_kinds=(DueKind("toy:nag", lambda f: None, "toy:x"),))),
     "ends_with 'toy:x' is no known attribute or kind"),
    ("card file", replace(CLEAN, dues=replace(CLEAN.dues, cards=(replace(CLEAN.dues.cards[0], card_file=""),))),
     "card toy:streak: names no card file"),
    ("card runs", replace(CLEAN, dues=replace(CLEAN.dues, cards=(replace(CLEAN.dues.cards[0], runs=()),))), "names no run"),
    ("card fact", replace(CLEAN, dues=replace(CLEAN.dues, cards=(replace(CLEAN.dues.cards[0], fact="a\nb"),))),
     "its fact is one line"),
    ("step text", _steps(type_steps=(replace(CLEAN.steps.type_steps[0], text="resources/gone.md"),)),
     "text 'resources/gone.md' does not exist"),
    ("box text", replace(CLEAN, boxes=(replace(CLEAN.boxes[0], texts=("toy-gone",)),)), "text 'toy-gone' does not exist"),
    ("skill", _plus("uses", StepUse("goals", "toy-goals"), of="steps"), "skill 'toy-goals' is not in the catalog"),
    ("checklist attribute", _plus("uses", StepUse("goals", "common", checklist=(
        ChecklistItem(ChecklistKind.ATTRIBUTE, "toy:mood"),)), of="steps"), "undeclared attribute 'toy:mood'"),
    ("checklist key", _plus("uses", StepUse("goals", "common", checklist=(
        ChecklistItem(ChecklistKind.ATTRIBUTE, "availability", key="weekends"),)), of="steps"), "no part 'weekends'"),
    ("checklist evidence", _plus("uses", StepUse("goals", "common", checklist=(
        ChecklistItem(ChecklistKind.EVIDENCE, "toy:jump"),)), of="steps"), "undeclared evidence kind 'toy:jump'"),
    ("checklist fact", _plus("uses", StepUse("goals", "common", checklist=(
        ChecklistItem(ChecklistKind.TYPE_FACT, "toy:mood"),)), of="steps"), "undeclared type fact 'toy:mood'"),
    ("checklist entries", _plus("uses", StepUse("goals", "common", checklist=(
        ChecklistItem(ChecklistKind.ENTRIES, "rhythm"),)), of="steps"), "'rhythm' is no attribute of open keys"),
    ("prefix", _plus("evidence_kinds", EvidenceKind("jump", (), ("turn",))), "does not carry the package id 'toy:'"),
    ("client wait", _steps(client_waits=(ClientWait("intake", "toy:jump"),)), "unknown evidence kind 'toy:jump'"),
    ("milestone input", _steps(milestones=(replace(CLEAN.steps.milestones[0], checker_input=("toy:mood",)),)),
     "checker input names undeclared attribute 'toy:mood'"),
    ("kernel milestone", _steps(milestones_off=("first_unit",)), "unknown kernel milestone 'first_unit'"),
    ("kernel milestone input", _steps(checker_inputs={"first_plan": ("toy:mood",)}),
     "milestone first_plan: checker input names undeclared attribute 'toy:mood'"),
    ("input to an off milestone", _steps(checker_inputs={"setting_change": ("toy:level",)}),
     "milestone setting_change: a checker input for a kernel milestone the type turned off"),
    ("predicate", _steps(milestones=(Milestone("toy:m2", "toy.never", "programme_plan"),)),
     "predicate 'toy.never' has no function"),
    ("intake fact", _steps(intake_complete="toy:ready"), "intake-complete fact 'toy:ready'"),
    ("origin", replace(CLEAN, boxes=(replace(CLEAN.boxes[0], origins=("toy:radio",)),)),
     "origin 'toy:radio' is not registered"),
    ("collision", _plus("break_kinds", BreakKind("ordinary", Practice.NONE, False, False)),
     "break kind 'ordinary' collides with the kernel's"),
    ("own break kind", _plus("break_kinds", BreakKind("holiday", Practice.NONE, False, False)),
     "break kind 'holiday' does not carry the package id"),
    ("twice", _plus("origins", Origin("toy:phone")), "origin 'toy:phone' is declared twice"),
    ("exit write", _plus("uses", StepUse("toy:regoal", "common", exit_write=ExitWrite("toy:mood")), of="steps"),
     "exit write names undeclared attribute 'toy:mood'"),
    ("kernel exit", _plus("uses", StepUse("goals", "common", exit_write=ExitWrite("goals")), of="steps"),
     "a kernel step's exit write is the kernel's"),
    ("fold sets", replace(CLEAN, fold_sets=("toy:mood",)), "fold_sets: undeclared attribute 'toy:mood'"),
    # The refusals validation adds beside §5.5.10's list, each with its fixture (review).
    ("within", _steps(type_steps=(replace(CLEAN.steps.type_steps[0], within="toy:shift"),)),
     "within 'toy:shift' is no kernel step"),
    ("concludes", _steps(type_steps=(replace(CLEAN.steps.type_steps[0], concludes=("toy:mood",)),)),
     "concludes undeclared attribute 'toy:mood'"),
    ("held without text", replace(CLEAN, boxes=(replace(CLEAN.boxes[0], texts=()),)), "a held box names its text"),
    ("box evidence", replace(CLEAN, boxes=(replace(CLEAN.boxes[0], evidence_kinds=("toy:jump",)),)),
     "box toy:session: undeclared evidence kind 'toy:jump'"),
    ("step not run", _plus("uses", StepUse("toy:nap", "common"), of="steps"), "the type runs no such step"),
    ("evidence source", _plus("evidence_kinds", EvidenceKind("toy:jump", (), ("radio",))),
     "source 'radio' is not registered"),
    ("modality", _plus("evidence_kinds", EvidenceKind("toy:jump", (), ("turn",), modalities=("sung",))),
     "unknown modality 'sung'"),
    ("client wait step", _steps(client_waits=(ClientWait("toy:nap", "toy:drill"),)), "unknown step 'toy:nap'"),
    ("milestone checks", _steps(milestones=(replace(CLEAN.steps.milestones[0], checks="toy:kit"),)),
     "neither the programme plan nor a unit plan"),
    ("step collision", _steps(type_steps=CLEAN.steps.type_steps + (replace(CLEAN.steps.type_steps[1], id="review"),)),
     "step 'review' collides with the kernel's"),
]


@pytest.mark.parametrize("name, descriptor, problem", NEGATIVE, ids=[n for n, _, _ in NEGATIVE])
def test_each_refusal_names_the_piece(name, descriptor, problem):
    problems = descriptor_problems(descriptor, ASSETS)
    assert any(problem in p for p in problems), problems


def test_startup_refuses_a_set_of_values_nobody_hands_in_and_one_named_as_the_kernels():
    drawn = _plus("evidence_kinds", EvidenceKind("toy:jump", (FieldSpec("slip", values_from="toy_slips"),), ("turn",)))
    assert descriptor_problems(replace(drawn, value_sets={"toy_slips": ("T1",)}), ASSETS) == ()
    [problem] = descriptor_problems(drawn, ASSETS)
    assert problem == "evidence kind toy:jump: field 'slip' takes its values from 'toy_slips', which is no set handed in"
    [problem] = descriptor_problems(replace(CLEAN, value_sets={FROM_STEPS: ("T1",)}), ASSETS)
    assert "'steps' has the name of a set of the kernel's" in problem


def test_a_set_nobody_hands_in_is_refused_in_a_lines_fields_and_in_those_of_one_part_too():
    strange = (FieldSpec("slip", values_from="toy_slips"),)
    lines = replace(CLEAN.vocabulary.plan_fields, line_fields=CLEAN.vocabulary.plan_fields.line_fields + strange)
    of_lines = replace(CLEAN, vocabulary=replace(CLEAN.vocabulary, plan_fields=lines))
    of_part = _plus("attributes", Attribute("toy:mood", Layer.GIVEN, parts=("day",), part_fields=(("day", strange),)))
    for d, owner in ((of_lines, "the plan's lines"), (of_part, "attribute toy:mood.day")):
        says = f"{owner}: field 'slip' takes its values from 'toy_slips', which is no set handed in"
        assert says in descriptor_problems(d, ASSETS)
        assert says not in descriptor_problems(replace(d, value_sets={"toy_slips": ("T1",)}), ASSETS)


def test_a_type_turns_a_kernel_milestone_off_and_feeds_another_by_its_name():
    assert CLEAN.steps.milestones_off == ("setting_change",)
    fed = _steps(checker_inputs={"plateau_option": ("toy:level",)})
    assert descriptor_problems(fed, ASSETS) == ()


def test_the_registry_resolves_a_types_switches_and_maps_by_package_id():
    registry = CoachingRegistry.build([TypeRegistration(CLEAN, ASSETS)])
    assert registry.problems() == ()
    assert registry.is_coaching("toy") and not registry.is_coaching("learning")
    entry = registry.entry("toy")
    assert entry.switches.day_ladder == (3, 9) and entry.switches.day_cutoff_hour == Switches().day_cutoff_hour
    assert entry.descriptor is CLEAN


def test_the_registry_collects_every_problem_with_its_package():
    bad = replace(CLEAN, policies={"day.ladder": (1, 2)}, views=Views())
    registry = CoachingRegistry.build([TypeRegistration(bad, assets=ASSETS), TypeRegistration(CLEAN, assets=ASSETS)])
    problems = registry.problems()
    assert any(p.startswith("toy: policy override refused") for p in problems)
    assert any("page 'gear.md' does not exist" in p for p in problems)
    assert "toy: registered twice" in problems


def test_an_unknown_switch_is_refused_by_name():
    with pytest.raises(TypeError):
        resolve({"review_due": 3})
    assert resolve({}) == Switches()


def test_a_descriptor_exports_its_boxes_by_id():
    assert CLEAN.box(toy.SESSION).held and not CLEAN.box(toy.CHECKIN).presence
    with pytest.raises(KeyError):
        TypeDescriptor.box(CLEAN, "toy:none")


def _naming(**fields):
    named = toy.named_descriptor()
    box = replace(named.boxes[0], named=replace(toy.NAMED, **fields))
    return replace(named, boxes=(box, *named.boxes[1:]))


@pytest.mark.parametrize("fields, problem", [
    ({"line_fields": ("arms",)}, "box toy:session: named: 'arms' is no field of a plan line"),
    ({"pages": ("arms.md",)}, "box toy:session: named: no page 'arms.md'"),
    ({"pages": ("arms/",)}, "box toy:session: named: no page 'arms/'"),
    ({"answers": (Answer("toy:drill", "side", ("up",)),)},
     "box toy:session: named: 'side' of 'toy:drill' does not take up"),
    ({"evidence_fields": ("side", "arm")}, "box toy:session: named: 'arm' is no field of an evidence kind that answers"),
    ({"other_names": ("leg",)}, "box toy:session: named: 'leg' is no field of an evidence kind that answers"),
    ({"answers": (Answer("toy:hop"),)}, "state: reads: undeclared evidence kind 'toy:hop'"),
])
def test_startup_refuses_named_things_the_type_does_not_declare(fields, problem):
    assert descriptor_problems(toy.named_descriptor(), ASSETS) == ()
    assert descriptor_problems(_naming(**fields), ASSETS) == (problem,)


@pytest.mark.parametrize("change, problem", [
    ({"due_field": "label"}, "attribute toy:skill_label: due: 'label' is no date of it"),
    ({"due_field": "again", "due_unless": "again"}, "attribute toy:skill_label: due: 'again' is no flag of it"),
    ({"due_field": ""}, "attribute toy:skill_label: due: only a value of an open key falls due, on a date of it"),
])
def test_startup_refuses_a_falling_due_the_attribute_does_not_hold(change, problem):
    attributes = CLEAN.vocabulary.attributes
    changed = tuple(replace(a, **change) if a.key == "toy:skill_label" else a for a in attributes)
    assert descriptor_problems(_vocab(attributes=changed), ASSETS) == (problem,)


def test_startup_refuses_an_ending_field_the_record_does_not_hold():
    boxes = (replace(CLEAN.boxes[0], ending_field="toy ending"), *CLEAN.boxes[1:])
    assert descriptor_problems(replace(CLEAN, boxes=boxes), ASSETS) == (
        "box toy:session: ending field 'toy ending' is no field of its record",)
