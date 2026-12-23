"""`learner_record`'s op `lesson`, parsed (COACHING_PLATFORM_RFC §5.6.2; `lesson_ops.py`)."""
from datetime import date, timedelta

import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.lesson_ops import LessonCall, lesson_evidence, parse_lesson

TODAY = date(2027, 3, 9)
BEFORE = TODAY - timedelta(days=1)


def test_a_call_keeps_only_the_fields_it_was_given():
    assert parse_lesson({"action": " Close ", "line_ran": "YES", "homework": " ", "next_line": "U1:L3"}, TODAY) == \
        LessonCall("close", "", TODAY, {"ran": "yes", "next_line": "u1:l3"})
    assert parse_lesson({"action": "report", "day": "2027-03-08", "line": "U1:L1", "homework": "Toy homework",
                         "why": "told of it"}, TODAY) == \
        LessonCall("report", "u1:l1", BEFORE, {"homework": "Toy homework"}, "told of it")


@pytest.mark.parametrize("args, reason", [
    ({}, texts.REASON_ACTION), ({"action": "start"}, texts.REASON_ACTION),
    ({"action": "close", "line_ran": "no"}, texts.REASON_LINE_RAN),
    ({"action": "report", "day": "yesterday"}, texts.REASON_DAY), ({"action": "report", "day": "2027-03-10"}, texts.REASON_DAY),
    ({"action": "open", "day": "2027-03-08"}, texts.REASON_DAY),
])
def test_what_does_not_read_is_told_why(args, reason):
    assert parse_lesson(args, TODAY) == reason


def test_why_a_lesson_stopped_is_a_known_word_or_words_of_ones_own():
    assert parse_lesson({"action": "close", "stopped": " Stuck ", "stopped_words": "toy form"}, TODAY).fields == {
        "stopped": "stuck", "stopped_words": "toy form"}
    assert parse_lesson({"action": "close", "stopped": "toy reason"}, TODAY) == texts.REASON_STOPPED


@pytest.mark.parametrize("sent, plan", [
    ({}, None), ({"lesson_plan": None}, None), ({"lesson_plan": {}}, None), ({"lesson_plan": ""}, None),
    ({"lesson_plan": {"why": "", "parts": [], "leave_out": []}}, None),             # an optional parameter filled in empty
    ({"lesson_plan": {"why": "toy"}}, {"why": "toy"}),
    ({"lesson_plan": "toy text"}, {"lesson_plan": "toy text"}),                     # no object: the kernel says what a plan is
    ({"plan": "B1 done"}, None),                                                    # the tool's own plan is a block's
])
def test_a_plan_is_handed_on_as_it_came_and_an_empty_one_is_none(sent, plan):
    assert parse_lesson({"action": "open", **sent}, TODAY).plan == plan


def test_an_answer_becomes_an_observe_about_what_it_names():
    [item] = lesson_evidence({"evidence": [{"kind": "verdict", "quote": "Línea uno", "note": "",
                                            "fields": {"item": "G01", "verdict": "right", "level": ""}}]})
    assert item == {"op": "observe", "kind": "learning:verdict", "fields": {"item": "G01", "verdict": "right"},
                    "about": ["G01"], "why": texts.EVIDENCE_WHY, "quote": "Línea uno"}


def test_fields_sent_beside_the_kind_are_read_and_one_answer_needs_no_list():
    [item] = lesson_evidence({"evidence": {"kind": "learning:can_do_attempt", "can_do": "CD1", "help": "not_done",
                                           "why": "tried it", "about": ["x"]}})
    assert item["fields"] == {"can_do": "CD1", "help": "not_done"}
    assert (item["about"], item["why"]) == (["x"], "tried it")


@pytest.mark.parametrize("before, about", [("2027-03-08:learning:lesson:1", ["2027-03-08:learning:lesson:1"]), (None, [])])
def test_homework_is_about_the_lesson_before(before, about):
    [item] = lesson_evidence({"evidence": [{"kind": "homework_done", "fields": {"outcome": "done"}}]}, before)
    assert item["about"] == about


def test_no_evidence_is_none_and_a_broken_item_is_left_for_the_write_to_refuse():
    assert lesson_evidence({}) == lesson_evidence({"evidence": []}) == ()
    assert lesson_evidence({"evidence": ["G01 right"]}) == ("G01 right",)


def test_an_id_of_the_plan_in_another_case_is_written_as_the_plan_has_it_and_any_other_as_it_came():
    items = [{"kind": "verdict", "fields": {"item": "g01"}}, {"kind": "verdict", "fields": {"item": "z99"}},
             {"kind": "can_do_attempt", "fields": {"can_do": "Cd001", "prompt": "g01"}}]
    first, other, tried = lesson_evidence({"evidence": items}, known=("G01", "CD001"))
    assert (first["fields"], first["about"]) == ({"item": "G01"}, ["G01"])
    assert (other["fields"], other["about"]) == ({"item": "z99"}, ["z99"])
    assert (tried["fields"], tried["about"]) == ({"can_do": "CD001", "prompt": "g01"}, ["CD001"])
