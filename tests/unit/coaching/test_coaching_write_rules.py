"""Typed fields from a tool call (COACHING_PLATFORM_RFC §5.3.1, `write_rules.coerce_fields`): a non-text field sent as
a string parses as its kind, and a string that does not parse is refused with the field's kind. Pure."""
from dataclasses import replace
from datetime import date, time

import pytest

from src.domain.coaching.anchors import Anchor
from src.domain.coaching.api import ChecklistItem, ChecklistKind
from src.domain.coaching.extension.vocabulary import FieldKind, FieldSpec
from src.domain.coaching.id_list import IDS_NAMED
from src.domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY
from src.domain.coaching.projection import DocName, ProjectionDoc, fold_value
from src.domain.coaching.write_rules import coerce_fields, kept_fields, registered_sets, same_day_record, unplaced
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, at, value


@pytest.mark.parametrize("spec, raw, kept, said", [
    (FieldSpec("f", maximum=5), "toy", {"f": "toy"}, ()),
    (FieldSpec("f", maximum=5), "toy one", {}, ("field 'f' takes text to 5 characters, got 7 characters",)),
    (FieldSpec("f"), None, {"f": None}, ()),
    (FieldSpec("f", FieldKind.NUMBER), "x" * 200, {}, (f"field 'f' takes number, got \"{'x' * 80}\"",)),
    (FieldSpec("f", FieldKind.IDS), "a, b", {"f": ("a", "b")}, ()),
    (FieldSpec("f", FieldKind.IDS), 7, {}, ("field 'f' takes ids, got \"7\"",)),
    (FieldSpec("f", FieldKind.IDS, ("a", "b")), ["a", "c"], {}, ("field 'f' takes ids of a, b, got \"['a', 'c']\"",)),
])
def test_a_field_that_is_never_refused_is_kept_or_named_with_its_reason(spec, raw, kept, said):
    assert kept_fields((spec,), {"f": raw, "other": "left to the caller"}, {}) == (kept, said)


@pytest.mark.parametrize("raw, kept", [
    (["a", {"id": "b"}, "c new", "", 4, "d"], {"f": ("a", "d")}),
    ("a, c new", {"f": ("a",)}),
    ([{"id": "b"}], {}),
])
def test_a_list_of_ids_keeps_its_ids_and_names_every_other_entry(raw, kept):
    values, [said] = kept_fields((FieldSpec("f", FieldKind.IDS),), {"f": raw}, {})
    assert values == kept and "one bare id" in said
    for entry in (e for e in (raw if isinstance(raw, list) else ["c new"]) if e not in ("a", "d")):
        assert str(entry) in said


def _one(kind: FieldKind, raw, values=()):
    return coerce_fields((FieldSpec("f", kind, values),), {"f": raw}, {})


@pytest.mark.parametrize("kind, raw, parsed", [
    (FieldKind.NUMBER, "2", 2),
    (FieldKind.NUMBER, " 2.5 ", 2.5),
    (FieldKind.NUMBER, "-0.25", -0.25),
    (FieldKind.INTEGER, "2", 2),
    (FieldKind.INTEGER, "2.0", 2),
    (FieldKind.FLAG, "true", True),
    (FieldKind.FLAG, "False", False),
    (FieldKind.IDS, "monday, thursday", ("monday", "thursday")),
    (FieldKind.IDS, '["monday", "thursday"]', ("monday", "thursday")),
    (FieldKind.IDS, "", ()),
    (FieldKind.DATE, "2027-03-11", date(2027, 3, 11)),
    (FieldKind.TIME, "07:30", time(7, 30)),
])
def test_a_string_for_a_typed_field_parses_as_its_kind(kind, raw, parsed):
    values, problems = _one(kind, raw)
    assert problems == () and values == {"f": parsed}
    assert type(values["f"]) is type(parsed)


@pytest.mark.parametrize("kind, raw", [
    (FieldKind.NUMBER, "a dozen"),
    (FieldKind.NUMBER, "nan"),
    (FieldKind.NUMBER, "inf"),
    (FieldKind.INTEGER, "2.5"),
    (FieldKind.INTEGER, "two"),
    (FieldKind.FLAG, "yes"),
    (FieldKind.FLAG, "1"),
    (FieldKind.IDS, "[monday"),
    (FieldKind.IDS, '["monday", '),
    (FieldKind.DATE, "next tuesday"),
    (FieldKind.TIME, "half past seven"),
])
def test_a_string_that_does_not_parse_as_its_fields_kind_is_refused_with_the_kind(kind, raw):
    _, problems = _one(kind, raw)
    assert problems == (f"field 'f' takes {kind.value}, got {raw!r}",)


def test_ids_parsed_from_a_string_are_still_held_to_the_fields_values():
    _, problems = _one(FieldKind.IDS, "monday, someday", values=("monday", "thursday"))
    assert len(problems) == 1 and "field 'f' takes ids of monday, thursday" in problems[0]


@pytest.mark.parametrize("kind", [FieldKind.TEXT, FieldKind.ENUM])
def test_a_text_or_enum_field_keeps_its_string_as_sent(kind):
    values, problems = _one(kind, " 2 ")
    assert problems == () and values == {"f": " 2 "}


def test_a_non_string_value_of_its_kind_passes_unchanged():
    specs = (FieldSpec("n", FieldKind.NUMBER), FieldSpec("b", FieldKind.FLAG), FieldSpec("i", FieldKind.INTEGER))
    values, problems = coerce_fields(specs, {"n": 1.5, "b": False, "i": 3.0}, {})
    assert problems == () and values == {"n": 1.5, "b": False, "i": 3}


# ----------------------------------------------------------------------------- the steps that open an epoch


def test_a_field_drawn_from_a_set_the_type_hands_in_takes_its_ids_alone_and_a_refusal_names_the_closest():
    few, many = ("T1", "T2"), tuple(f"T{n}" for n in range(100, 200))
    assert registered_sets(replace(toy.descriptor(), value_sets={"toy_slips": few}))["toy_slips"] == few
    spec = (FieldSpec("slip", values_from="toy_slips"),)
    assert coerce_fields(spec, {"slip": "T2"}, {"toy_slips": few}) == ({"slip": "T2"}, ())
    assert coerce_fields(spec, {"slip": "T9"}, {"toy_slips": few})[1] == ("field 'slip' takes one of T1, T2, got T9",)
    [said] = coerce_fields(spec, {"slip": "T1555"}, {"toy_slips": many})[1]
    assert said.startswith("field 'slip' takes one of T155, ") and said.endswith(" or another of the 100, got T1555")
    assert said.count("T1") == IDS_NAMED + 1


def _with_epoch_steps(*steps: str):
    from dataclasses import replace

    from tests.fixtures.coaching_types import toy

    descriptor = toy.descriptor()
    attributes = tuple(replace(a, standing=replace(a.standing, epoch_steps=steps)) if a.standing is not None else a
                       for a in descriptor.vocabulary.attributes)
    return replace(descriptor, vocabulary=replace(descriptor.vocabulary, attributes=attributes))


def test_the_steps_that_open_an_epoch_are_intake_then_the_standing_schemes_steps():
    from src.domain.coaching.write_rules import epoch_steps

    assert epoch_steps(_with_epoch_steps("intake")) == ("intake",)
    assert epoch_steps(_with_epoch_steps("toy:retest_check", "intake")) == ("intake", "toy:retest_check")
    assert epoch_steps(_with_epoch_steps()) == ("intake",)


def test_a_steps_value_of_the_day_is_found_after_another_step_took_its_place():
    first, second = (value(f"val-{n}", "self_view", {"value": "toy view one"}, minute=n, by=by)
                     for n, by in ((1, "intake"), (2, "review")))
    self_view = next(a for a in KERNEL_VOCABULARY.attributes if a.key == "self_view")
    doc = fold_value(fold_value(ProjectionDoc(DocName("self_view")), first, self_view), second, self_view)
    assert same_day_record(doc, None, "review", DAY) == "val-2"
    assert same_day_record(doc, None, "intake", DAY) == "val-1"         # no longer in force: the step's anchor
    assert same_day_record(doc, None, "goals", DAY) is None


def test_a_belief_with_no_standing_is_placed_once_written_after_the_intake_opened():
    items = tuple(ChecklistItem(ChecklistKind.ATTRIBUTE, name) for name in ("self_view", "toy:gone"))
    since = Anchor("val-0", DAY, at(DAY, 5))
    attributes = {a.key: a for a in KERNEL_VOCABULARY.attributes}

    def missing(minute):
        doc = ProjectionDoc(DocName("self_view"), (value("val-1", "self_view", {"value": "toy view one"}, minute=minute),))
        return unplaced(items, lambda item: doc, attributes.get, None, since)

    assert missing(9) == () and missing(1) == ("self_view",)
