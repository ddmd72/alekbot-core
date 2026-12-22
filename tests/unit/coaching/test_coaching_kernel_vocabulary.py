"""The kernel's own vocabulary and its exit writes (`src/domain/coaching/{kernel_vocabulary,names}.py`,
`extension/vocabulary.py`; COACHING_PLATFORM_RFC §5.2.3, §5.3.7; kernel concept §3, §4.1)."""
from datetime import date

import pytest

from src.domain.coaching import names as n
from src.domain.coaching.extension.vocabulary import FieldKind, MergeRule, field_problems
from src.domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY

V = KERNEL_VOCABULARY


def _attribute(key):
    attribute = V.attribute(key)
    assert attribute is not None, key
    return attribute


def test_every_kernel_attribute_is_declared_once_with_typed_fields():
    keys = [a.key for a in V.attributes]
    assert sorted(keys) == sorted(n.KERNEL_ATTRIBUTES) and len(keys) == len(set(keys))
    assert all(a.fields for a in V.attributes)


@pytest.mark.parametrize("key, part, values, problems", [
    ("goals", None, {"what": "run the Rome marathon", "priority": "first", "success": "under 3h 45m",
                     "date": date(2026, 10, 18), "outcome": "open"}, ()),
    ("goals", None, {"outcome": "abandoned"}, ("field 'outcome' takes enum of open, reached, past, dropped, "
                                               "got 'abandoned'",)),
    ("unit", None, {"id": "u3", "lineage": "u3", "attempt": 2, "kind": "block"}, ()),
    ("unit_result", None, {"result": "not_met", "part": "the second half"}, ()),
    ("check_progress", None, {"value": "no_gain"}, ()),
    ("check_progress", None, {"text": "no gain"}, ("field 'text' is not declared",)),
    ("last_replan", None, {"mode": "triggered", "triggers": ["trig-1"], "changed": "one sitting fewer"}, ()),
    ("last_replan", None, {"option": "a lighter week"}, ()),                      # the plateau's write
    ("last_return", None, {"entry": "two weeks away", "conclusion": "as left", "exit": "sitting"}, ()),
    ("situations", None, {"text": "the Lisbon PyCon trip", "date": date(2026, 10, 10), "outcome": "done"}, ()),
    ("events", None, {"date": "May"}, ("field 'date' takes date, got 'May'",)),
    ("rhythm", None, {"text": "three evenings a week"}, ()),
    ("availability", "daily_message", {"value": "lighter"}, ()),
    ("availability", "daily_message", {"value": "loud"}, ("field 'value' takes enum of on, lighter, off, "
                                                          "got 'loud'",)),
    ("availability", "window", {"text": "after 18:00"}, ()),
    ("unit_plan", None, {"text": "three sittings", "under_check": 2}, ()),
])
def test_a_value_is_checked_against_its_attributes_fields(key, part, values, problems):
    assert field_problems(_attribute(key).fields_for(part), values) == problems


def test_patterns_is_a_belief_with_standing_provisional_then_confirmed():
    patterns = _attribute("patterns")
    assert patterns.merge is MergeRule.STANDING and patterns.standing.levels == (n.CONFIRMED,)
    assert n.PROVISIONAL not in patterns.standing.levels      # the kernel's lower end, below every level


def test_the_kernel_milestones_are_four_and_none_reuses_a_step_or_due_kind():
    assert n.KERNEL_MILESTONES == ("first_plan", "after_reintake", "setting_change", "plateau_option")
    assert not set(n.KERNEL_MILESTONES) & (set(n.KERNEL_STEPS) | set(n.KERNEL_DUE_KINDS))


def test_every_kernel_step_has_its_exit_write_on_a_kernel_attribute_or_record_kind():
    assert set(n.EXIT_WRITES) == set(n.KERNEL_STEPS)
    for step, exit_write in n.EXIT_WRITES.items():
        if exit_write is None:
            continue
        if exit_write.record_kind is not None:
            assert not exit_write.attribute and exit_write.target == exit_write.record_kind.value
        else:
            assert exit_write.attribute in n.KERNEL_ATTRIBUTES and exit_write.target == exit_write.attribute, step


@pytest.mark.parametrize("step, target", [
    ("intake", "bound_for"), ("plan", "plan"), ("unit_plan", "unit"), ("plateau", "last_replan"),
    ("check", "check_progress"), ("review", "last_replan"), ("unit_end", "unit_result"), ("pause", "pauses"),
    ("return_entry", "last_return"), ("sitting", None), ("client_message", None),
    # the RFC's own (§5.3.7 item 2): plan_check's is every finding answered, return_end's its last_return conclusion;
    # start and goals exit by bound_for (concept §3.1, §3.3), finish by its end span in pauses (§3.16)
    ("plan_check", "finding"), ("return_end", "last_return"), ("start", "bound_for"), ("goals", "bound_for"),
    ("finish", "pauses"),
])
def test_each_steps_exit_is_the_write_its_contract_names(step, target):
    exit_write = n.EXIT_WRITES[step]
    assert (exit_write.target if exit_write else None) == target
    assert n.EXIT_WRITES["plan"].record_kind is n.RecordKind.PLAN and n.EXIT_WRITES["plan_check"].every_entry


def test_only_plan_check_exits_on_every_entry_answered():
    every = {step for step, w in n.EXIT_WRITES.items() if w is not None and w.every_entry}
    assert every == {"plan_check"}


def test_a_field_kind_takes_only_its_values():
    from src.domain.coaching.extension.vocabulary import FieldSpec
    specs = (FieldSpec("ids", FieldKind.IDS), FieldSpec("flag", FieldKind.FLAG))
    assert field_problems(specs, {"ids": ("ev-1",), "flag": False}) == ()
    assert field_problems(specs, {"ids": "ev-1", "flag": 1}) == (
        "field 'ids' takes ids, got 'ev-1'", "field 'flag' takes flag, got 1")
