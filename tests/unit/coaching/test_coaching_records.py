"""The kernel's ids, envelope and records (`src/domain/coaching/{ids,envelope,records}.py`, COACHING_PLATFORM_RFC
§5.2.3, §5.6.4)."""
import random
import re
from dataclasses import replace
from datetime import date, datetime

import pytest

from src.domain.coaching.envelope import envelope_problem
from src.domain.coaching.ids import RECORD_PREFIXES, contact_key, day_key, entry_id, is_kernel_id, record_id, sitting_key
from src.domain.coaching.extension.vocabulary import FieldKind, FieldSpec
from src.domain.coaching.names import KERNEL_STEPS, LIST_PREFIXES, Actor, RecordKind
from src.domain.coaching.records import Amendment, PlanRecord, SittingRecord, amendment_problems, stored_fields

from .kit import env

# The pack's item ids (Learning's `course_map`) and cell tags: the kernel's ids must never parse as either.
PACK_ID = re.compile(r"[A-Z]{1,3}\d{2,3}[a-z]?")
CELL_TAG = re.compile(r"FG\d+\.[A-Za-z0-9+]+")


def test_no_id_the_kernel_makes_parses_as_a_pack_item():
    rng = random.Random(20270308)
    made = []
    for _ in range(2000):
        n = rng.randint(1, 99999)
        made.append(record_id(rng.choice(list(RECORD_PREFIXES)), n))
        made.append(entry_id(rng.choice(list(LIST_PREFIXES.values())), n))
        day = date(2027, 1, 1).fromordinal(date(2027, 1, 1).toordinal() + rng.randint(0, 2000))
        made.append(sitting_key(day, rng.choice(["toy:session", "lesson", "checkin"]), rng.randint(1, 9)))
        made.append(day_key(day))
        made.append(contact_key(day, rng.choice(["chat", "toy:phone"])))
    for made_id in made:
        assert is_kernel_id(made_id), made_id
        assert not PACK_ID.match(made_id) and not CELL_TAG.match(made_id), made_id


def test_ids_have_their_stored_shapes():
    assert record_id(RecordKind.VALUE, 231) == "val-231"
    assert record_id(RecordKind.PACK_COPY, 1) == "pc-1"
    assert entry_id("goal", 3) == "goal-3"
    assert sitting_key(date(2027, 3, 8), "toy:session", 2) == "2027-03-08:toy:session:2"
    assert contact_key(date(2027, 3, 8), "chat") == "2027-03-08:chat"


@pytest.mark.parametrize("call", [
    lambda: entry_id("Goal", 1), lambda: entry_id("goal", 0), lambda: sitting_key(date(2027, 3, 8), "a/b", 1),
    lambda: sitting_key(date(2027, 3, 8), "box", 0), lambda: contact_key(date(2027, 3, 8), "Chat"),
])
def test_an_id_that_could_clash_is_refused(call):
    with pytest.raises(ValueError):
        call()


def test_is_kernel_id_tells_a_kernel_id_from_a_pack_reference():
    assert is_kernel_id("u1:l3") and is_kernel_id("2027-03-08")
    assert not is_kernel_id("G06:writing") and not is_kernel_id("") and not is_kernel_id("val-1/x")


@pytest.mark.parametrize("change, problem", [
    ({"actor": "tutor"}, "unknown actor"),
    ({"actor": "role_agent:"}, "unknown actor"),
    ({"by": "lesson_open"}, "unknown step"),
    ({"flags": ("viewed",)}, "unknown flags"),
    ({"at": datetime(2027, 3, 8, 12, 0)}, "no zone"),
    ({"why": "  "}, "needs a reason"),
])
def test_an_envelope_is_refused_with_its_reason(change, problem):
    assert problem in envelope_problem(replace(env("val-1"), **change), KERNEL_STEPS)


def test_a_valid_envelope_passes_and_code_writes_need_no_reason():
    assert envelope_problem(env("val-1"), KERNEL_STEPS) is None
    assert envelope_problem(env("ev-1", by="engine", actor="code", why=""), KERNEL_STEPS) is None
    assert envelope_problem(env("ev-2", actor="role_agent:plan_check"), KERNEL_STEPS) is None
    assert envelope_problem(env("val-2", by="toy:shift"), KERNEL_STEPS + ("toy:shift",)) is None


def test_a_keyword_field_is_stored_under_its_name():
    assert "for" in stored_fields(PlanRecord) and "for_" not in stored_fields(PlanRecord)
    assert "envelope" not in stored_fields(SittingRecord)


DRILLS = (FieldSpec("drills", FieldKind.NUMBER), FieldSpec("side", FieldKind.ENUM, ("left", "right")))


@pytest.mark.parametrize("record, problems", [
    ({"drills": 2, "side": "left"}, ()),
    ({"side": None}, ()),                                                   # None clears a field
    ({}, ("an amendment adds at least one field",)),
    ({"laps": 2}, ("field 'laps' is not declared",)),
    ({"drills": "two"}, ("field 'drills' takes number, got 'two'",)),
    ({"drills": True}, ("field 'drills' takes number, got True",)),
    ({"side": "up"}, ("field 'side' takes enum of left, right, got 'up'",)),
])
def test_an_amendment_is_checked_against_its_boxs_record_fields(record, problems):
    assert amendment_problems(Amendment(date(2027, 3, 9), Actor.COACH_TURN, record), DRILLS) == problems


def test_a_sitting_keeps_its_amendments_dated_and_typed():
    later = Amendment(date(2027, 3, 9), Actor.COACH_TURN, {"drills": 3})
    record = replace(SittingRecord(envelope=env("2027-03-08:toy:session:1", "sitting", by="sitting", actor="code",
                                                why=""), box="toy:session", seq=1, line="u1:l1", origin="chat",
                                   performed_on=date(2027, 3, 8), recorded_on=date(2027, 3, 8),
                                   opened_at=datetime(2027, 3, 8, 12, 0)), amendments=(later,))
    assert record.amendments[0].on == date(2027, 3, 9) and record.amendments[0].record == {"drills": 3}
