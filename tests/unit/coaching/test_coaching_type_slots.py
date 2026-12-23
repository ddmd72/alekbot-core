"""What a type declares beside its steps and boxes, checked at startup (COACHING_PLATFORM_RFC §5.5.10): the closers of a
box, the parts of a pack, the facts its services may return and the attributes they subscribe to; and the bounds of a
typed field (§5.5.2), checked at every write. On the toy alone."""
from dataclasses import replace

import pytest

from src.domain.coaching.api import Facts, FieldKind, FieldSpec, PackSpec, PlanCount, parse_vocabulary
from src.domain.coaching.extension.vocabulary import field_problems
from src.domain.coaching.validation import TypeAssets, descriptor_problems, services_problems
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY

CLEAN = toy.descriptor()
ASSETS = TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)


def _closers(*closers):
    return replace(CLEAN, boxes=(replace(CLEAN.box(toy.SESSION), closers=closers),) + CLEAN.boxes[1:])


def _pack(**changes):
    return replace(CLEAN, pack=replace(CLEAN.pack, **changes))


def test_the_toys_closer_and_pack_part_are_declared_and_clean():
    assert CLEAN.box(toy.SESSION).closers == ("toy:close",) and CLEAN.pack.parts == ("drills-<side>",)
    assert descriptor_problems(CLEAN, ASSETS) == ()


@pytest.mark.parametrize("descriptor, problem", [
    (_closers("toy:close", "day_end"), "box toy:session: closer 'day_end' is the kernel's"),
    (_closers("toy:close", "toy:close"), "box toy:session: closer 'toy:close' is named twice"),
    (_pack(parts=(), copy_points=("start",)), "pack: a pack that is copied names the parts of a copy"),
    (_pack(parts=("drills/left",)), "pack: part 'drills/left' is no document id"),
    (_pack(parts=("",)), "pack: part '' is no document id"),
    (_pack(parts=("drills", "drills")), "pack: part 'drills' is named twice"),
    (_pack(copy_points=("start", "finish")), "pack: 'finish' is no copy point"),
    (_pack(select_by=("toy:tempo",)), "pack: select_by 'toy:tempo' is no attribute with one document"),
    (_pack(select_by=("toy:skill_label",)), "pack: select_by 'toy:skill_label' is no attribute with one document"),
])
def test_a_bad_closer_or_part_is_the_one_problem_named(descriptor, problem):
    assert descriptor_problems(descriptor, ASSETS) == (problem,)


def test_a_count_of_a_plan_reads_whole_only_attributes_with_a_key_for_each_entry():
    def counting(*values):
        return _pack(plan_count=PlanCount(say=lambda frame, facts, parts, outline: "", values=values))

    assert descriptor_problems(counting("toy:skill_label"), ASSETS) == ()
    assert descriptor_problems(counting("toy:mood", "toy:skill_label"), ASSETS) == (
        "pack: plan_count reads 'toy:mood', no attribute with a key for each entry",)


def test_a_pack_that_is_copied_and_names_its_parts_is_clean():
    assert descriptor_problems(_pack(copy_points=("start",)), ASSETS) == ()
    assert descriptor_problems(replace(CLEAN, pack=PackSpec()), ASSETS) == ()


def test_a_type_that_says_nothing_of_copies_has_none():
    assert PackSpec().copy("toy-pack") is None and PackSpec().select_by == ()


def test_a_type_that_names_no_parts_for_a_plans_check_has_none_read():
    spec = PackSpec(part_for=lambda frame, facts, parts: sorted(parts))
    assert spec.part_reads("toy:first_stand", Facts(DAY), ("drills-left",)) == ()


def test_the_services_of_a_type_return_only_declared_facts_and_subscribe_to_known_attributes():
    services = toy.ToyServices()
    assert services_problems(CLEAN, services) == ()
    services.after_write_kinds = ("toy:level", "bound_for")               # the kernel's attributes count too
    assert services_problems(CLEAN, services) == ()
    services.fact_names, services.after_write_kinds = ("toy:due_count", "toy:tempo"), ("toy:levle",)
    assert services_problems(CLEAN, services) == (
        "type fact 'toy:tempo' is not declared in the vocabulary", "after_write: 'toy:levle' is no declared attribute")


BOUNDED = (FieldSpec("reps", FieldKind.INTEGER, minimum=2, maximum=20), FieldSpec("tempo", FieldKind.NUMBER, minimum=0.5),
           FieldSpec("cue", maximum=5))


@pytest.mark.parametrize("fields", [{"reps": 2, "tempo": 0.5, "cue": "heels"}, {"reps": 20, "tempo": 90, "cue": ""},
                                    {"reps": None, "cue": None}])
def test_a_value_on_or_within_its_bounds_is_taken(fields):
    assert field_problems(BOUNDED, fields) == ()


@pytest.mark.parametrize("fields, problem", [
    ({"reps": 1}, "field 'reps' takes integer from 2 to 20, got 1"),
    ({"reps": 21}, "field 'reps' takes integer from 2 to 20, got 21"),
    ({"tempo": 0.4}, "field 'tempo' takes number from 0.5, got 0.4"),
    ({"cue": "heel up"}, "field 'cue' takes text to 5 characters, got 'heel up'"),
])
def test_a_value_outside_its_bounds_is_refused_with_the_bounds(fields, problem):
    assert field_problems(BOUNDED, fields) == (problem,)


def test_bounds_come_from_the_vocabularys_data_and_are_numbers():
    def parsed(**bounds):
        return parse_vocabulary({"plan_fields": {"line_fields": [{"name": "reps", "kind": "integer", **bounds}]}})
    assert parsed(minimum=2, maximum=20).plan_fields.line_fields == BOUNDED[:1]
    for bad in ("2", True, [2]):
        with pytest.raises(ValueError, match=r"line_fields\[0\]\.minimum: a number"):
            parsed(minimum=bad)
