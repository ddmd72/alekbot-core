"""The kernel's own vocabulary and its exit writes (`src/domain/coaching/{kernel_vocabulary,names}.py`,
`extension/vocabulary.py`; COACHING_PLATFORM_RFC §5.2.3, §5.3.7; kernel concept §3, §4.1)."""
from datetime import date, datetime, time

import pytest

from src.domain.coaching import names as n
from src.domain.coaching.extension.vocabulary import FieldKind, KeyKind, MergeRule, field_problems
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
    ("availability", "window", {"value": time(18, 0)}, ()),
    ("unit_plan", None, {"plan": "plan-7", "version": 2, "under_check": 2}, ()),
])
def test_a_value_is_checked_against_its_attributes_fields(key, part, values, problems):
    assert field_problems(_attribute(key).fields_for(part), values) == problems


# What code reads is typed, so a typed read refuses the wrong kind (§5.2.1: no code reads `text`).
@pytest.mark.parametrize("key, part, values, problems", [
    ("bound_for", None, {"text": "plan next"}, ("field 'text' is not declared",)),
    ("phase", None, {"value": 3}, ("field 'value' takes enum, got 3",)),
    ("availability", "limit", {"value": 1.5}, ("field 'value' takes integer, got 1.5",)),
    ("availability", "limit", {"value": True}, ("field 'value' takes integer, got True",)),
    ("availability", "window", {"value": "18:00"}, ("field 'value' takes time, got '18:00'",)),
    ("availability", "sittings", {"value": ["monday", "funday"]},
     ("field 'value' takes ids of monday, tuesday, wednesday, thursday, friday, saturday, sunday, "
      "got ['monday', 'funday']",)),
    ("agreed_dates", None, {"moved_from": datetime(2027, 4, 5, 18, 0)},
     ("field 'moved_from' takes date, got datetime.datetime(2027, 4, 5, 18, 0)",)),
    ("plan_check", None, {"status": "failed", "version": 2, "failures": 2.0},
     ("field 'failures' takes integer, got 2.0",)),
    ("unit_result", None, {"result": "met", "unit": "u3", "attempt": "2"}, ("field 'attempt' takes integer, got '2'",)),
    ("programme_plan", None, {"plan": "plan-7", "version": 3}, ()),
    ("events", None, {"text": "the Rome marathon", "date": date(2026, 10, 18), "outcome": "ran"}, ()),
])
def test_a_typed_read_refuses_the_wrong_kind(key, part, values, problems):
    assert field_problems(_attribute(key).fields_for(part), values) == problems


def test_events_are_a_list_of_entries_like_goals_and_situations():
    events = _attribute("events")
    assert events.key_kind is KeyKind.LIST and events.merge is MergeRule.ACCUMULATE and events.id_prefix == "evt"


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
    ("return_entry", "last_return"), ("sitting", "sitting"), ("client_message", None),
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


def test_a_date_field_refuses_an_instant_and_an_integer_field_a_fraction():
    from src.domain.coaching.extension.vocabulary import FieldSpec
    specs = (FieldSpec("day", FieldKind.DATE), FieldSpec("count", FieldKind.INTEGER),
             FieldSpec("weight", FieldKind.NUMBER))
    assert field_problems(specs, {"day": date(2027, 3, 8), "count": 3, "weight": 2.5}) == ()
    assert field_problems(specs, {"day": datetime(2027, 3, 8, 9, 0), "count": 3.0}) == (
        "field 'day' takes date, got datetime.datetime(2027, 3, 8, 9, 0)", "field 'count' takes integer, got 3.0")
