"""Typed fields from a tool call (COACHING_PLATFORM_RFC §5.3.1, `write_rules.coerce_fields`): a non-text field sent as
a string parses as its kind, and a string that does not parse is refused with the field's kind. Pure."""
from datetime import date, time

import pytest

from src.domain.coaching.extension.vocabulary import FieldKind, FieldSpec
from src.domain.coaching.write_rules import coerce_fields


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
