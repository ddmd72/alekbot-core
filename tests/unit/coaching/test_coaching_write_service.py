"""The `coaching` tool's writes (COACHING_PLATFORM_RFC §5.3.1, §5.3.7): `CoachingWriteService` over the store kit
(`FirestoreCoachingStore` on `kit_db`) with the toy type. Per op: what is stored (the raw documents and the store's
reads), what each refusal answers and that it writes nothing, I10, I2, the required `step`, intake's exit row, the
re-run keys, and that the type's `after_write` is awaited inside the call."""
from datetime import date, timedelta

import pytest

from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.breaks import registered_break_kinds, spans_of
from src.domain.coaching.names import Modality
from src.domain.coaching.projection import DocName
from src.domain.coaching.status import ProgrammeStatus, programme_status
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, sitting
from tests.unit.coaching.write_world import (DAY, TURN_TEXT, FailingServices, World, findings_in, item, lines,
                                             programme_item)


@pytest.fixture
def world(kit_db):
    return World(kit_db)


async def _bound_for(world: World, value: str, step: str = "start", **run) -> None:
    answer = await world.write(step, item("set", attribute="bound_for", value=value), run=world.run(**run))
    assert not answer.failed, answer.text


# ----------------------------------------------------------------------------- the call


async def test_a_call_without_its_step_is_refused_whole_and_names_the_steps_and_bound_for(world):
    await _bound_for(world, "intake")
    before = world.values()
    answer = await world.write(None, item("note", topic="footing", text="toy note text"))
    assert answer.failed and answer.text.startswith("Tool error: nothing was written: the call names no step")
    assert "toy:retest_check" in answer.text and "intake" in answer.text.split("bound for")[-1]
    assert world.values() == before and world.raw("coaching_notes") == {}


async def test_a_call_naming_a_step_the_programme_does_not_run_is_refused_whole(world):
    answer = await world.write("lesson", item("note", topic="footing", text="toy note text"))
    assert answer.failed and "this programme runs no step 'lesson'" in answer.text
    assert "bound for no step yet" in answer.text and world.raw("coaching_notes") == {}


async def test_every_record_of_a_call_is_written_by_its_step_with_the_runs_provenance(world):
    answer = await world.write("intake", item("note", topic="Footing!", text="toy note text"),
                               item("add", attribute="toy:kit", fields={"item": "foam pad"}))
    assert not answer.failed and answer.written == ("note-1", "val-1")
    note, value = world.raw("coaching_notes")["note-1"], world.values()["val-1"]
    assert (note["by"], note["actor"], note["topic"], note["on"]) == ("intake", "coach_turn", "footing", "2027-03-08")
    assert (value["by"], value["key"], value["status"]) == ("intake", "kit-1", "open")
    assert note["turn"] == {"id": "t-1", "generation": 1, "seq": 0, "attempt": 1}
    assert note["at"] < value["at"]           # same-day order is written order


# ----------------------------------------------------------------------------- I10 and the refusals of one item


async def test_a_write_without_why_is_refused_and_the_next_item_is_still_written(world):
    answer = await world.write("intake", {"op": "note", "topic": "footing", "text": "x"},
                               item("note", topic="footing", text="toy note text"))
    first, second = lines(answer)
    assert first == f"1. note: not written: {texts.WHY_MISSING}"
    assert second.startswith("2. note: note on footing written as note-1")
    assert answer.failed and list(world.raw("coaching_notes")) == ["note-1"]


@pytest.mark.parametrize("record, reason", [
    ({"op": "erase", "why": "w"}, "op is one of"),
    (item("set", attribute="toy:mood", value="calm"), "no attribute 'toy:mood'"),
    (item("set", attribute="unit", fields={"id": "u1"}), "unit is written by code"),
    (item("set", attribute="unit_plan", fields={"plan": "plan-1", "version": 1}), "comes into force through a plan"),
    (item("add", attribute="self_view", value="calm"), "add takes a list attribute"),
    (item("set", attribute="availability", key="evening", value="x"), "availability has the parts"),
    (item("set", attribute="toy:kit", key="kit-9", fields={"item": "x"}), "toy:kit has no open entry 'kit-9'"),
    (item("set", attribute="toy:skill_label", fields={"label": "new"}), "toy:skill_label takes a key"),
    (item("set", attribute="toy:skill_label", key="drill/1", fields={"label": "new"}), "holds a slash"),
    (item("set", attribute="toy:check_result", fields={"score": 1}), "field 'score' is not declared"),
    (item("set", attribute="toy:check_result", fields={"result": "worse"}), "field 'result' takes enum"),
    (item("set", attribute="agreed_dates", key="date-1", fields={"moved_to": "2027-03-11"}), "no open entry"),
    (item("add", attribute="agreed_dates", fields={"moved_to": "next tuesday"}), "field 'moved_to' takes date"),
    (item("set", attribute="bound_for", value="lesson"), "field 'value' takes one of start, intake"),
    (item("set", attribute="toy:level", fields={"grade": 2}, standing="sure"), "toy:level takes a standing of"),
    (item("set", attribute="self_view", value="calm", standing="stated"), "self_view takes a standing of none"),
    (item("set", attribute="pauses", key="brk-1", fields={"ended_on": "2027-03-20"}), "ended_on is written by code"),
    (item("add", attribute="pauses", fields={"start": "2027-03-10", "break_kind": "toy:travel"}), "a span needs"),
    (item("add", attribute="pauses", fields={"start": "2027-03-10", "break_kind": "nap", "practice": "none",
                                              "contact": "unsaid"}), "field 'break_kind' takes one of"),
    (item("observe", kind="toy:hop", fields={}), "no evidence kind 'toy:hop'"),
    (item("observe", kind="toy:remark", fields={"text": "x"}), "toy:remark is not taken from a turn source"),
    (item("observe", kind="toy:drill", fields={"reps": "a dozen"}), "field 'reps' takes number"),
    (item("observe", kind="toy:remark", fields={"text": "x"}, quote="on the moon"), "is not in the client's words"),
    (item("observe", kind="toy:remark", fields={"text": "x"}, quote="toy answer"), "more than once"),
    (item("note", topic="!!", text="x"), "a note gives its topic"),
    (item("note", topic="footing"), "a note gives its text"),
    (item("plan", kind="day_plan", for_="u1"), "a plan's kind is one of"),
    (item("plan", kind="unit_plan"), "a plan names what it is for"),
    (item("plan", kind="programme_plan", for_="toy:sideways"), "a programme plan is for a frame value"),
])
async def test_an_item_the_rules_refuse_writes_nothing_and_says_why(world, record, reason):
    answer = await world.write("intake", record)
    [line] = lines(answer)
    assert answer.failed and "not written" in line and reason in line, line
    assert world.values() == {} and world.raw("coaching_evidence") == {} and world.raw("coaching_plans") == {}


async def test_an_observation_from_spoken_words_is_refused_for_a_kind_that_takes_typed_ones(world):
    answer = await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 12}),
                               run=world.run(modality=Modality.SPOKEN))
    assert "toy:drill is not taken from spoken words" in answer.text and world.raw("coaching_evidence") == {}


async def test_an_observation_in_a_run_without_the_clients_words_is_refused(world):
    answer = await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 12}),
                               run=world.run(text=""))
    assert texts.TURN_TEXT_MISSING in answer.text and world.raw("coaching_evidence") == {}


# ----------------------------------------------------------------------------- set: merge, I2, M3, epochs


async def test_set_merges_the_given_fields_onto_the_value_in_force_and_a_null_clears_one(world):
    await world.write("goals", item("add", attribute="goals", as_="g", fields={"what": "stand a minute",
                                                                              "date": "2027-05-01"}),
                      item("set", attribute="goals", key="$g", fields={"priority": "first", "date": None},
                           why="correction: no date was agreed"))
    current = await world.current("goals", "goal-1")
    assert current is not None and current.envelope.id == "val-2"
    assert dict(current.fields) == {"what": "stand a minute", "priority": "first"}
    assert world.values()["val-1"]["fields"]["date"] == "2027-05-01"        # the old value stays readable (I3)


async def test_i2_refuses_a_second_same_day_value_of_a_code_read_attribute_by_the_same_step(world):
    first = item("set", attribute="toy:check_result", value=None, fields={"result": "flat"})
    await world.write("toy:retest_check", first)
    again = await world.write("toy:retest_check", item("set", attribute="toy:check_result",
                                                         fields={"result": "better"}))
    assert again.failed and "already wrote toy:check_result on this client day (val-1)" in again.text
    assert list(world.values()) == ["val-1"]


async def test_i2_lets_a_correction_through_superseding_the_first(world):
    await world.write("toy:retest_check", item("set", attribute="toy:check_result", fields={"result": "flat"}))
    answer = await world.write("toy:retest_check", item("set", attribute="toy:check_result",
                                                          fields={"result": "better"},
                                                          why="Correction: I misread the count"))
    assert not answer.failed
    assert world.values()["val-2"]["supersedes"] == "val-1"
    assert (await world.current("toy:check_result")).fields == {"result": "better"}


def _stands(phase: str, bound_for: str, why: str = "toy reason"):
    return (item("set", attribute="phase", value=phase, why=why), item("set", attribute="bound_for", value=bound_for, why=why))


async def test_i2_lets_the_steps_of_a_checked_plan_say_once_more_where_the_course_stands_when_the_check_is_answered(world):
    """The map, its check and its mend on one day: the next thing known, no correction of the first."""
    await world.write("plan", *_stands("plan", "plan_check"))
    await world.write("unit_plan", *_stands("unit_plan", "plan_check"))
    early = await world.write("plan", *_stands("plan", "unit_plan"), run=world.run("t-2"))
    assert early.refused == 2                               # another step wrote meanwhile, and nothing was answered
    await world.write("plan_check", *_stands("plan_check", "sitting"), run=world.run("t-3"))
    mended = await world.write("plan", *_stands("plan", "unit_plan"), run=world.run("t-4"))
    unit = await world.write("unit_plan", *_stands("unit_plan", "sitting"), run=world.run("t-4"))
    assert not (mended.refused or unit.refused), (mended.text, unit.text)
    assert (await world.current("phase")).fields == {"value": "unit_plan"}
    assert (await world.current("bound_for")).fields == {"value": "sitting"}
    assert all(not v.get("supersedes") for v in world.values().values()) and len(world.values()) == 10

    again = await world.write("plan", *_stands("plan", "plan"), run=world.run("t-5"))
    answered_twice = await world.write("plan_check", *_stands("plan_check", "plan"), run=world.run("t-5"))
    assert again.refused == 2 and answered_twice.refused == 2 and len(world.values()) == 10


async def test_an_answered_check_opens_no_second_value_of_another_attribute(world):
    frame = item("set", attribute="frame", value="toy:first_stand")
    await world.write("plan", frame)
    await world.write("plan_check", item("set", attribute="frame", value="toy:long_stand"))
    again = await world.write("plan", frame, run=world.run("t-2"))
    assert again.failed and "already wrote frame" in again.text


async def test_i2_lets_another_step_another_day_and_a_text_attribute_write_again(world):
    await world.write("toy:retest_check", item("set", attribute="toy:check_result", fields={"result": "flat"}))
    other_step = await world.write("check", item("set", attribute="toy:check_result", fields={"result": "better"}))
    world.clock.day(1)
    next_day = await world.write("toy:retest_check", item("set", attribute="toy:check_result",
                                                            fields={"result": "flat"}), run=world.run("t-2", days=1))
    await world.write("intake", item("set", attribute="self_view", value="toy view one"))
    text_again = await world.write("intake", item("set", attribute="self_view", value="toy view two"))
    assert not (other_step.failed or next_day.failed or text_again.failed)
    assert len(world.values()) == 5


@pytest.mark.parametrize("attribute, key, noted, outcome", [
    ("events", "evt-1", {"text": "a toy fair", "date": "2027-03-08"}, "it went well"),
    ("situations", "situ-1", {"text": "a talk with a toy coach", "date": "2027-03-08"}, "they were understood"),
    ("goals", "goal-1", {"what": "stand a minute", "outcome": "open"}, "reached"),
])
async def test_i2_takes_the_first_outcome_of_an_entry_noted_the_same_day_and_holds_the_next(
        world, attribute, key, noted, outcome):
    def later(why="toy reason", **fields):
        return item("set", attribute=attribute, key=key, fields=fields, why=why)

    await world.write("sitting", item("add", attribute=attribute, fields=noted))
    before = await world.current(attribute, key)
    first = await world.write("sitting", later(outcome=outcome), run=world.run("t-2"))
    assert not first.failed, first.text
    held = await world.current(attribute, key)
    assert held.envelope.id == "val-2" and held.fields["outcome"] == outcome and held.supersedes is None
    assert dict(held.fields) == {**before.fields, "outcome": outcome}
    other = "past" if attribute == "goals" else "it was put off"
    again = await world.write("sitting", later(outcome=other), run=world.run("t-3"))
    assert again.failed and f"already wrote {attribute} on this client day (val-2)" in again.text
    right = await world.write("sitting", later("correction: toy slip", outcome=other), run=world.run("t-4"))
    held = await world.current(attribute, key)
    assert not right.failed and (held.fields["outcome"], held.supersedes) == (other, "val-2")


@pytest.mark.parametrize("fields", [
    {"date": "2027-03-09"}, {"outcome": "it went well", "date": "2027-03-09"}, {"outcome": "it went well", "text": "a fair"},
    {"outcome": None}, {"outcome": ""}, {"outcome": "it went well", "status": "ended"},
])
async def test_i2_still_holds_another_change_of_an_entry_noted_the_same_day(world, fields):
    await world.write("sitting", item("add", attribute="events", fields={"text": "a toy fair", "date": "2027-03-08"}))
    answer = await world.write("sitting", item("set", attribute="events", key="evt-1", fields=fields), run=world.run("t-2"))
    assert answer.failed and "already wrote events" in answer.text and list(world.values()) == ["val-1"]


async def test_a_pause_is_completed_the_day_it_was_written_and_changed_only_as_a_correction(world):
    def later(why="toy reason", **fields):
        return item("set", attribute="pauses", key="brk-1", fields=fields, why=why)

    await world.write("sitting", item("add", attribute="pauses", fields={
        "start": "2027-03-09", "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}))
    told = await world.write("sitting", later(contact="may_write", resumes_on="2027-03-15", practice="none"),
                             run=world.run("t-2"))
    assert not told.failed, told.text
    held = await world.current("pauses", "brk-1")
    assert (held.fields["contact"], held.fields["resumes_on"], held.supersedes) == ("may_write", date(2027, 3, 15), None)
    for turn, change in enumerate(({"contact": "unsaid"}, {"resumes_on": "2027-03-16"}, {"practice": "a_little"},
                                   {"contact": "may_write"}), start=3):
        again = await world.write("sitting", later(**change), run=world.run(f"t-{turn}"))
        assert again.failed and "already wrote pauses on this client day (val-2)" in again.text
    right = await world.write("sitting", later("correction: toy slip", resumes_on="2027-03-16"), run=world.run("t-8"))
    assert not right.failed and (await world.current("pauses", "brk-1")).supersedes == "val-2"


async def test_a_refusal_tells_every_reason_it_can_see_and_the_words_that_are_taken(world):
    answer = await world.write(
        "intake",
        {"op": "set", "attribute": "toy:check_result", "fields": {"result": "worse", "score": 1}},
        item("set", attribute="toy:kit", value="x", standing="sure", fields={"nothing": "x"}),
        item("add", attribute="pauses", fields={"practice": "yes", "break_kind": "nap"}),
        item("observe", kind="toy:remark", quote="on the moon", fields={"words": "x"}))
    unreasoned, kit, pause, remark = lines(answer)
    assert world.values() == {} and world.raw("coaching_evidence") == {}
    for said in (texts.WHY_MISSING, "field 'result' takes enum of", "field 'score' is not declared",
                 "toy:check_result takes the field"):
        assert said in unreasoned
    for said in ("toy:kit", "field 'nothing' is not declared", "toy:kit takes a standing of none"):
        assert said in kit
    for said in ("field 'practice' takes enum of none, a_little, got 'yes'", "field 'break_kind' takes one of ordinary",
                 "not given: start, contact"):
        assert said in pause
    for said in ("field 'words' is not declared; toy:remark takes the field", "is not in the client's words"):
        assert said in remark


async def test_a_non_concluders_standing_is_kept_provisional_and_said_so(world):
    await _bound_for(world, "intake")
    answer = await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="tested"))
    assert "kept as val-2 but not applied: " + texts.STANDING_NOT_PROVISIONAL in answer.text
    stored = world.values()["val-2"]
    assert (stored["standing"], stored["epoch"]) == ("provisional", "epoch-1")


async def test_a_weaker_standing_in_the_same_epoch_is_kept_and_not_applied(world):
    await _bound_for(world, "intake")
    await world.write("toy:retest_check", item("set", attribute="toy:level", fields={"grade": 3}, standing="tested"))
    world.clock.day(1)
    answer = await world.write("toy:retest_check", item("set", attribute="toy:level", fields={"grade": 1},
                                                          standing="stated"), run=world.run("t-2", days=1))
    assert texts.STANDING_WEAKER in answer.text and "val-3" in world.values()
    assert (await world.current("toy:level")).fields == {"grade": 3}


async def test_binding_for_intake_opens_an_epoch_and_a_new_intake_another(world):
    await _bound_for(world, "intake")
    await world.write("intake", item("set", attribute="toy:level", standing="not_shown"))
    world.clock.day(1)
    await _bound_for(world, "goals", step="plan", turn="t-2", days=1)        # intake left: a later one is a new one
    await _bound_for(world, "intake", step="review", turn="t-2", days=1)
    epochs = world.raw("coaching_code_epochs")
    assert sorted(epochs) == ["epoch-1", "epoch-2"]
    assert (epochs["epoch-2"]["opened_by"], epochs["epoch-2"]["actor"]) == ("intake", "code")


async def test_a_unit_result_is_stamped_with_the_unit_in_force(world):
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "stand"}],
                                        in_force=True))
    answer = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"}))
    assert not answer.failed
    result = await world.current("unit_result")
    assert dict(result.fields) == {"result": "met", "unit": "u1", "attempt": 1}


# ----------------------------------------------------------------------------- intake's exit row


async def test_intake_does_not_conclude_while_a_placed_belief_has_no_value_in_this_intake(world):
    await _bound_for(world, "intake")
    refused = await world.write("intake", item("set", attribute="bound_for", value="goals"))
    assert refused.failed and texts.intake_open(("toy:level",)) in refused.text
    assert (await world.current("bound_for")).fields == {"value": "intake"}
    interim = await world.write("intake", item("set", attribute="bound_for", value="intake",
                                               why="Correction: still placing"))
    assert not interim.failed                     # staying in intake is no exit
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="stated"))
    done = await world.write("intake", item("set", attribute="bound_for", value="goals",
                                            why="Correction: intake is done"))
    assert not done.failed and (await world.current("bound_for")).fields == {"value": "goals"}


async def test_not_shown_places_a_belief_and_a_value_of_an_earlier_epoch_does_not(world):
    await _bound_for(world, "intake")
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="not_shown"))
    world.clock.day(1)
    await _bound_for(world, "goals", step="plan", turn="t-1b", days=1)
    await _bound_for(world, "intake", step="review", turn="t-2", days=1)     # a re-intake: a new epoch
    refused = await world.write("intake", item("set", attribute="bound_for", value="goals"),
                                run=world.run("t-2", days=1))
    assert refused.failed and "toy:level" in refused.text


async def test_intake_concludes_a_belief_as_not_shown_without_a_value_and_another_step_does_not(world):
    await _bound_for(world, "intake")
    other = await world.write("sitting", item("set", attribute="toy:level", standing="not_shown"))
    assert other.failed and texts.FIELDS_MISSING in other.text         # it would be kept provisional, with no value
    said = await world.write("intake", item("set", attribute="toy:level", standing="not_shown"))
    assert not said.failed and texts.STANDING_NOT_PROVISIONAL not in said.text
    level = await world.current("toy:level")
    assert (level.standing, dict(level.fields), level.epoch) == ("not_shown", {}, "epoch-1")
    firmer = await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="tested",
                                              why="Correction: they stood once"))
    assert texts.STANDING_NOT_PROVISIONAL in firmer.text and (await world.current("toy:level")).standing == "provisional"
    await world.write("intake", item("set", attribute="toy:level", standing="not_shown", why="Correction: held on"),
                      run=world.run("t-2"))
    done = await world.write("intake", item("set", attribute="bound_for", value="goals",
                                            why="Correction: intake is done"))
    assert not done.failed, done.text


# ----------------------------------------------------------------------------- add, spans and sittings


async def test_add_numbers_entries_per_attribute_and_a_label_names_the_entry(world):
    answer = await world.write("intake", item("add", attribute="toy:kit", as_="pad", fields={"item": "foam pad"}),
                               item("add", attribute="toy:kit", fields={"item": "board"}),
                               item("set", attribute="toy:kit", key="$pad", fields={"item": "thick foam pad"}),
                               item("add", attribute="goals", fields={"what": "stand a minute"}))
    assert not answer.failed
    values = world.values()
    assert [values[i]["key"] for i in ("val-1", "val-2", "val-3", "val-4")] == ["kit-1", "kit-2", "kit-1", "goal-1"]
    assert "toy:kit entry kit-1 written as val-1" in answer.text


async def test_a_span_that_overlaps_another_is_refused(world):
    span = {"start": "2027-03-10", "resumes_on": "2027-03-14", "break_kind": "toy:travel", "practice": "none",
            "contact": "unsaid"}
    await world.write("pause", item("add", attribute="pauses", fields=span))
    answer = await world.write("pause", item("add", attribute="pauses", fields={**span, "start": "2027-03-12",
                                                                              "resumes_on": "2027-03-20"}))
    assert answer.failed and texts.span_overlaps("brk-1") in answer.text


async def test_a_span_starting_today_closes_the_days_open_sittings_partial_in_its_transaction(world):
    opened = await world.kit.open(sitting(1, on=DAY))
    answer = await world.write("pause", item("add", attribute="pauses", fields={
        "start": "2027-03-08", "break_kind": "ordinary", "practice": "a_little", "contact": "may_write"}))
    assert f"the day's open sittings closed partial: {opened.envelope.id}" in answer.text
    stored = world.raw("coaching_sittings")[opened.envelope.id]
    assert (stored["status"], stored["outcome"], stored["closed_by"]) == ("closed", "partial", "pause")


# ----------------------------------------------------------------------------- observe, note, plan


async def test_observe_copies_the_turn_and_the_runs_source_and_modality(world):
    answer = await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 12, "side": "left"},
                                              note="toy detail at the end", about=["toy:level"]))
    assert not answer.failed
    ev = world.raw("coaching_evidence")["ev-1"]
    assert (ev["answer_text"], ev["asked_text"]) == (TURN_TEXT, "How many on each side?")
    assert ev["source"] == {"kind": "turn", "modality": "typed", "turn_ids": ["t-1"], "file": None, "span": None}
    assert (ev["fields"], ev["about"], ev["note"]) == ({"reps": 12, "side": "left"}, ["toy:level"],
                                                       "toy detail at the end")


@pytest.mark.parametrize("sent, quote, kept, said", [
    ({"kind": "toy:drill", "fields": {"reps": 12}, "note": "n" * 241}, False, {"note": "n" * 240},
     "your note on it is kept to the first 240 of 241 characters: write what comes after them as a note about ev-1"),
    ({"kind": "toy:drill", "fields": {"reps": 12}}, False, {"answer_text": "w" * 2000},
     "the client's words are kept to the first 2000 of 2001 characters: if the part that matters comes after them, "
     "observe it again with a quote of that part alone"),
    ({"kind": "toy:remark", "fields": {"text": "x"}}, True, {"answer_text": "w" * 2000},
     "the client's words are kept to the first 2000 of 2001 characters"),
])
async def test_words_over_their_maximum_are_kept_to_it_and_the_answer_says_how_much(world, sent, quote, kept, said):
    words = "w" * (2000 if "note" in sent else 2001)
    answer = await world.write("intake", item("observe", **sent, **({"quote": words} if quote else {})),
                               run=world.run(text=words))
    assert not answer.failed and said in answer.text and answer.text.count("is kept to") + answer.text.count(
        "are kept to") == 1
    stored = world.raw("coaching_evidence")["ev-1"]
    assert {name: stored[name] for name in kept} == kept


@pytest.mark.parametrize("length", [1500, 1501])
async def test_a_note_over_its_maximum_says_how_much_of_it_is_kept_and_a_whole_one_says_nothing(world, length):
    answer = await world.write("intake", item("note", topic="footing", text="n" * length))
    assert not answer.failed and world.raw("coaching_notes")["note-1"]["text"] == "n" * 1500
    assert ("its text is kept to the first 1500 of 1501 characters: write what comes after them as a second note"
            in answer.text) is (length > 1500)
    assert ("kept to the first" in answer.text) is (length > 1500)


async def test_a_quote_is_found_folded_and_stored_as_the_client_wrote_it(world):
    answer = await world.write("intake", item("observe", kind="toy:remark", fields={"text": "came quickly"},
                                              quote="toy ANSWER two came, QUICKLY"))
    assert not answer.failed
    ev = world.raw("coaching_evidence")["ev-1"]
    assert ev["answer_text"] == "Toy answer two came quickly."
    assert ev["source"]["kind"] == "turn_quote" and ev["source"]["span"] == [TURN_TEXT.index("Toy answer two"), len(TURN_TEXT)]


async def test_a_unit_plan_in_force_opens_its_unit_by_unit_plan_and_points_at_its_first_line(world):
    outline = [{"drill": "stand"}, {"drill": "heel walk"}, {"drill": "hop", "size": 2}]
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline,
                                                 text="three sittings", in_force=True, as_="p"),
                               item("note", topic="plan", text="short first unit", about=["$p"]))
    assert not answer.failed and "unit u1 opened, attempt 1, next line u1:l1" in answer.text
    plan = world.raw("coaching_plans")["plan-1"]
    assert (plan["version"], plan["for"], plan["outline"][2]) == (1, "u1", {"drill": "hop", "size": 2})
    unit = await world.current("unit")
    assert (unit.envelope.by, unit.envelope.actor, dict(unit.fields)) == ("unit_plan", "code",
                                                                          {"id": "u1", "lineage": "u1", "attempt": 1})
    assert (await world.current("unit_plan")).fields == {"plan": "plan-1", "version": 1}
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l1", "plan": "plan-1", "version": 1, "attempt": 1}
    assert world.raw("coaching_notes")["note-1"]["about"] == ["plan-1"]


async def test_plan_versions_count_per_kind_and_for_and_a_closed_attempt_opens_the_next(world):
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "stand"}],
                                        in_force=True))
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u2", outline=[{"drill": "hop"}]))
    await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "not_met", "part": "hold"}))
    world.clock.day(1)
    again = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "stand"}],
                                                in_force=True), run=world.run("t-2", days=1))
    plans = world.raw("coaching_plans")
    assert [(p["for"], p["version"]) for p in plans.values()] == [("u1", 1), ("u2", 1), ("u1", 2)]
    assert "attempt 2" in again.text and (await world.current("unit")).fields["attempt"] == 2


# ----------------------------------------------------------------------------- the re-run keys (HR M14)


async def test_an_identical_item_in_the_same_turn_is_a_no_op_in_any_attempt(world):
    call = item("add", attribute="toy:kit", fields={"item": "Foam  pad"})
    await world.write("intake", call)
    same = await world.write("intake", item("add", attribute="toy:kit", fields={"item": "foam pad"}))
    retry = await world.write("intake", call, run=world.run(attempt=2))
    assert texts.no_op("val-1") in same.text and texts.no_op("val-1") in retry.text
    other_turn = await world.write("intake", call, run=world.run(turn="t-2"))
    assert list(world.values()) == ["val-1", "val-2"] and not other_turn.failed


async def test_a_later_attempt_answers_a_plan_and_an_observation_with_the_first_attempts_ids(world):
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "stand"}]),
                      item("observe", kind="toy:remark", fields={"text": "quick"}, quote="came quickly",
                           about=["u1"]))
    retry = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", text="reworded",
                                                outline=[{"drill": "stand still"}]),
                              item("observe", kind="toy:remark", fields={"text": "quick!"}, quote="Toy answer two",
                                   about=["u1"]), run=world.run(attempt=2))
    assert [line.split(": ", 1)[1] for line in lines(retry)] == [texts.no_op("plan-1"), texts.no_op("ev-1")]
    same_attempt = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", text="a second draft",
                                                       outline=[{"drill": "stand"}]))
    assert "version 2" in same_attempt.text and len(world.raw("coaching_plans")) == 2


async def test_a_run_with_no_turn_keys_on_nothing(world):
    call = item("note", topic="footing", text="toy note text")
    await world.write("intake", call, run=world.run(turn=None))
    await world.write("intake", call, run=world.run(turn=None))
    assert list(world.raw("coaching_notes")) == ["note-1", "note-2"]


# ----------------------------------------------------------------------------- after_write


async def test_after_write_is_awaited_inside_the_call_for_the_subscribed_attributes_only(world):
    await _bound_for(world, "intake")
    assert world.services.mirrored == []
    answer = await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}))
    assert world.services.mirrored == [("val-2",)] and not answer.failed


async def test_a_failing_after_write_is_logged_and_the_write_stands(kit_db, caplog):
    world = World(kit_db, services=FailingServices())
    answer = await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}))
    assert not answer.failed and "val-1" in world.values()
    assert "after_write failed for val-1" in caplog.text


async def test_a_store_failure_ends_the_call_and_writes_nothing_after_it(world, monkeypatch):
    calls = []
    commit = world.store.commit

    async def failing(user_id, slug, names, apply):
        calls.append(names)
        if len(calls) == 2:
            raise RuntimeError("the database is away")
        return await commit(user_id, slug, names, apply)

    monkeypatch.setattr(world.store, "commit", failing)
    answer = await world.write("intake", *(item("note", topic="footing", text=f"note {n}") for n in range(3)))
    assert [line.split(": ", 1)[1] for line in lines(answer)][1:] == [texts.item_refused(texts.STORE_FAILED)] * 2
    assert list(world.raw("coaching_notes")) == ["note-1"] and len(calls) == 2


async def test_the_store_reads_typed_fields_back_typed(world):
    await world.write("intake", item("add", attribute="agreed_dates", fields={"moved_to": "2027-03-11"}),
                      item("set", attribute="availability", key="sittings", value=["monday", "thursday"]),
                      item("set", attribute="availability", key="limit", value=2.0))
    read = await world.store.read_projection(USER, SLUG, ("agreed_dates", "availability"))
    moved = read.docs[DocName("agreed_dates")].value("date-1").fields["moved_to"]
    availability = read.docs[DocName("availability")]
    assert moved == date(2027, 3, 11)
    assert availability.value("sittings").fields["value"] == ("monday", "thursday")
    assert availability.value("limit").fields["value"] == 2 and isinstance(availability.value("limit").fields["value"],
                                                                            int)


# ----------------------------------------------------------------------------- review additions


async def test_i2_holds_for_a_list_entry_an_add_then_a_set_of_it_by_the_same_step_on_the_same_day(world):
    answer = await world.write("goals", item("add", attribute="goals", as_="g", fields={"what": "stand a minute"}),
                               item("set", attribute="goals", key="$g", fields={"priority": "first"}))
    added, again = lines(answer)
    assert "goals entry goal-1 written as val-1" in added
    assert "not written" in again and "already wrote goals on this client day (val-1)" in again
    assert list(world.values()) == ["val-1"]
    assert dict((await world.current("goals", "goal-1")).fields) == {"what": "stand a minute"}


async def test_same_day_order_is_written_order_when_the_clock_does_not_move(kit_db):
    from datetime import datetime, timezone

    from src.services.coaching.write_service import CoachingWriteService
    from tests.unit.coaching.write_world import MORNING, REGISTRY

    frozen = World(kit_db)
    frozen.writes = CoachingWriteService(frozen.store, REGISTRY, frozen.dispatch.dispatch, clock=lambda: MORNING)
    answer = await frozen.write("intake", item("note", topic="footing", text="first"),
                                item("note", topic="footing", text="second"), item("note", topic="footing", text="third"))
    assert not answer.failed
    notes = frozen.raw("coaching_notes")
    stamps = [notes[f"note-{n}"]["at"] for n in (1, 2, 3)]
    assert stamps[0] < stamps[1] < stamps[2] and all(isinstance(s, datetime) and s.tzinfo is not None for s in stamps)
    assert stamps[0] >= MORNING.astimezone(timezone.utc)


# ----------------------------------------------------------------------------- fix round


async def test_a_value_sent_as_a_string_is_stored_as_its_fields_kind(world):
    answer = await world.write("intake", item("set", attribute="toy:level", value="2", standing="stated"),
                               item("set", attribute="availability", key="limit", value="3"),
                               item("set", attribute="availability", key="sittings", value="monday, thursday"),
                               item("observe", kind="toy:drill", fields={"reps": "12"}))
    assert not answer.failed, answer.text
    assert (await world.current("toy:level")).fields == {"grade": 2}
    read = await world.store.read_projection(USER, SLUG, ("availability",))
    availability = read.docs[DocName("availability")]
    assert availability.value("limit").fields == {"value": 3}
    assert availability.value("sittings").fields == {"value": ("monday", "thursday")}
    assert world.raw("coaching_evidence")["ev-1"]["fields"] == {"reps": 12}


async def test_a_value_string_that_does_not_parse_is_refused_with_its_kind(world):
    answer = await world.write("intake", item("set", attribute="availability", key="limit", value="two"))
    assert answer.failed and "field 'value' takes integer, got 'two'" in answer.text and world.values() == {}


async def test_a_later_attempt_answers_an_add_of_the_same_value_whatever_its_cites_with_the_first_entry(world):
    first = await world.write("goals", item("add", attribute="goals", fields={"what": "Stand a minute"},
                                            cites=["ev-3"], why="they asked for it"))
    assert "goals entry goal-1 written as val-1" in first.text
    retry = await world.write("goals", item("add", attribute="goals", fields={"what": "stand a  minute"},
                                            why="the client wants this"), run=world.run(attempt=2))
    assert texts.no_op("val-1") in retry.text and list(world.values()) == ["val-1"]
    same_attempt = await world.write("goals", item("add", attribute="goals", fields={"what": "stand a minute"}))
    assert "goal-2" in same_attempt.text            # within one attempt only an identical item is a no-op


async def test_a_refused_span_uses_up_no_entry_id(world):
    span = {"start": "2027-03-10", "resumes_on": "2027-03-14", "break_kind": "toy:travel", "practice": "none",
            "contact": "unsaid"}
    await world.write("pause", item("add", attribute="pauses", fields=span))
    refused = await world.write("pause", item("add", attribute="pauses", fields={**span, "start": "2027-03-12"}),
                                run=world.run("t-2"))
    assert refused.failed and texts.span_overlaps("brk-1") in refused.text
    later = await world.write("pause", item("add", attribute="pauses", fields={
        **span, "start": "2027-03-20", "resumes_on": "2027-03-22"}), run=world.run("t-3"))
    assert not later.failed and "pauses entry brk-2 written as val-2" in later.text
    assert sorted(v["key"] for v in world.values().values()) == ["brk-1", "brk-2"]


async def test_binding_for_a_step_the_type_names_as_opening_an_epoch_opens_one_opened_by_that_step(kit_db):
    from dataclasses import replace

    from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
    from src.domain.coaching.validation import TypeAssets
    from src.services.coaching.write_service import CoachingWriteService

    descriptor = toy.descriptor()
    attributes = tuple(replace(a, standing=replace(a.standing, epoch_steps=("toy:retest_check",)))
                       if a.standing is not None else a for a in descriptor.vocabulary.attributes)
    retest = replace(descriptor, vocabulary=replace(descriptor.vocabulary, attributes=attributes))
    registry = CoachingRegistry.build([TypeRegistration(retest, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    world = World(kit_db)
    world.writes = CoachingWriteService(world.store, registry, world.dispatch.dispatch, clock=world.clock)
    await _bound_for(world, "toy:retest_check", step="review", days=1)
    [epoch] = world.raw("coaching_code_epochs").values()
    assert (epoch["opened_by"], epoch["by"], epoch["actor"]) == ("toy:retest_check", "review", "code")


async def test_binding_for_a_step_that_opens_no_epoch_opens_none(world):
    await _bound_for(world, "goals", step="review")
    assert world.raw("coaching_code_epochs") == {}


async def test_a_second_plan_in_force_the_same_day_is_asked_for_no_correction_and_supersedes_the_first(world):
    """I2 as amended (§5.3.1): a version says itself what it replaces; a saved version `set` in force is still held to I2."""
    first = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "stand"}],
                                                in_force=True))
    assert not first.failed and (await world.current("unit_plan")).envelope.id == "val-1"
    again = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "hop"}],
                                                in_force=True), run=world.run("t-2"))
    assert not again.failed and "correction" not in again.text, again.text
    assert [p["outline"] for p in world.raw("coaching_plans").values()] == [[{"drill": "stand"}], [{"drill": "hop"}]]
    in_force = await world.current("unit_plan")
    assert dict(in_force.fields) == {"plan": "plan-2", "version": 2} and in_force.supersedes == "val-1"


async def test_intakes_interim_stay_opens_no_epoch_so_a_belief_placed_before_it_counts_at_the_exit(world):
    await _bound_for(world, "intake")
    placed = await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="stated"))
    assert not placed.failed, placed.text
    stay = await world.write("intake", item("set", attribute="bound_for", value="intake", why="still placing"),
                             run=world.run("t-2"))
    assert not stay.failed and "written as" in stay.text, stay.text
    done = await world.write("intake", item("set", attribute="bound_for", value="goals",
                                            why="Correction: intake is done"), run=world.run("t-3"))
    assert not done.failed, done.text
    assert list(world.raw("coaching_code_epochs")) == ["epoch-1"]


async def test_intake_opens_an_epoch_for_a_type_whose_epoch_steps_leave_it_out(kit_db):
    from dataclasses import replace

    from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
    from src.domain.coaching.validation import TypeAssets
    from src.services.coaching.write_service import CoachingWriteService

    descriptor = toy.descriptor()
    attributes = tuple(replace(a, standing=replace(a.standing, epoch_steps=("toy:retest_check",)))
                       if a.standing is not None else a for a in descriptor.vocabulary.attributes)
    retest = replace(descriptor, vocabulary=replace(descriptor.vocabulary, attributes=attributes))
    registry = CoachingRegistry.build([TypeRegistration(retest, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    world = World(kit_db)
    world.writes = CoachingWriteService(world.store, registry, world.dispatch.dispatch, clock=world.clock)
    await _bound_for(world, "intake")
    [epoch] = world.raw("coaching_code_epochs").values()
    assert (epoch["opened_by"], epoch["by"]) == ("intake", "start")


async def test_the_same_item_by_two_steps_in_one_turn_is_two_writes(world):
    start = await world.write("start", item("set", attribute="bound_for", value="intake"))
    intake = await world.write("intake", item("set", attribute="bound_for", value="intake"))
    assert not (start.failed or intake.failed) and "written as val-2" in intake.text
    assert [v["by"] for v in world.values().values()] == ["start", "intake"]


async def test_a_refused_envelope_takes_no_id(world):
    from dataclasses import replace

    refused = await world.write("intake", item("note", topic="footing", text="toy note text"),
                                run=replace(world.run(), actor="stranger"))
    assert refused.failed and "unknown actor 'stranger'" in refused.text and world.raw("coaching_notes") == {}
    answer = await world.write("intake", item("note", topic="footing", text="toy note text"))
    assert not answer.failed and answer.written == ("note-1",)


# ----------------------------------------------------------------------------- the engine's two (P13)

async def test_a_commit_that_writes_a_span_calls_on_spans_after_it_and_other_commits_do_not(world):
    from src.services.coaching.write_service import CoachingWriteService
    from tests.unit.coaching.write_world import REGISTRY
    seen = []

    async def on_spans(run):
        seen.append(run.slug)

    async def failing(run):
        raise RuntimeError("toy mirror down")

    world.writes = CoachingWriteService(world.store, REGISTRY, world.dispatch.dispatch, on_spans=on_spans,
                                        clock=world.clock)
    assert not (await world.write("intake", item("note", topic="footing", text="toy note"))).failed
    assert seen == []
    span = {"start": "2027-03-10", "resumes_on": "2027-03-14", "break_kind": "toy:travel", "practice": "none",
            "contact": "unsaid"}
    assert not (await world.write("pause", item("add", attribute="pauses", fields=span))).failed
    assert seen == [SLUG]
    world.writes = CoachingWriteService(world.store, REGISTRY, world.dispatch.dispatch, on_spans=failing,
                                        clock=world.clock)
    later = await world.write("pause", item("add", attribute="pauses", fields={**span, "start": "2027-03-20",
                                                                             "resumes_on": "2027-03-22"}))
    assert not later.failed                                           # written; the mirror's failure only logged
    assert sorted(v["key"] for v in world.values().values() if v["attribute"] == "pauses") == ["brk-1", "brk-2"]


async def test_the_day_runs_calls_are_refused_and_write_nothing(world):
    from dataclasses import replace
    from src.domain.coaching.day_message_texts import DAY_RUN_REFUSED
    from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN
    answer = await world.write("intake", item("note", topic="footing", text="toy note"),
                               run=replace(world.run(), origin=COACHING_DAY_RUN_ORIGIN))
    assert answer.failed and answer.text == DAY_RUN_REFUSED and world.raw("coaching_notes") == {}


# ----------------------------------------------------------------------------- plans and I7 (P14)

FRAME_A, FRAME_B = "toy:first_stand", "toy:long_stand"


def _checks(world: World):
    return [v for v in world.values().values() if v["attribute"] == "plan_check"]


async def test_programme_plan_versions_count_per_kind_and_for(world):
    await world.write("plan", programme_item(), programme_item(text="toy revision"), programme_item(FRAME_B),
                      item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}]))
    plans = world.raw("coaching_plans")
    assert [(p["plan_kind"], p["for"], p["version"]) for p in plans.values()] == [
        ("programme_plan", FRAME_A, 1), ("programme_plan", FRAME_A, 2), ("programme_plan", FRAME_B, 1),
        ("unit_plan", "u1", 1)]


async def test_a_frames_first_plan_writes_its_check_pending_and_a_revision_queues_none(world):
    first = await world.write("plan", programme_item())
    [pending] = _checks(world)
    assert (pending["by"], pending["actor"], dict(pending["fields"])) == (
        "plan", "code", {"status": "pending", "plan": "plan-1", "version": 1, "milestone": "first_plan"})
    assert first.written == ("plan-1", pending["id"]) and "plan check is pending" in first.text
    assert "milestone first_plan" in pending["why"]
    revised = await world.write("plan", programme_item(derived_from="plan-1"), run=world.run("t-2"))
    assert revised.written == ("plan-2",) and len(_checks(world)) == 1      # the first version serves the milestone
    other = await world.write("plan", programme_item(FRAME_B), run=world.run("t-3"))
    assert other.written[0] == "plan-3" and _checks(world)[-1]["fields"]["plan"] == "plan-3"   # another frame's first


async def test_a_version_saved_in_force_at_its_milestone_is_kept_out_of_force_and_says_why(world):
    answer = await world.write("plan", programme_item(in_force=True))
    assert not answer.failed and "kept out of force" in answer.text and "findings are not in" in answer.text
    assert await world.current("programme_plan") is None and "plan-1" in world.raw("coaching_plans")


async def test_i7_every_finding_answered_and_every_accepted_one_cited_before_a_version_comes_into_force(world):
    await world.write("plan", programme_item())
    await findings_in(world, "find-1", "find-2")
    early = await world.write("plan", item("set", attribute="programme_plan", fields={"plan": "plan-1"}))
    assert not early.failed and texts.i7_unanswered(("find-1", "find-2")) in early.text
    unknown = await world.write("plan_check", item("set", attribute="finding", key="find-9", value="accepted"))
    assert unknown.failed and "no finding 'find-9'" in unknown.text
    answered = await world.write("plan_check", item("set", attribute="finding", key="find-1", value="accepted"),
                                 item("set", attribute="finding", key="find-2", value="rejected",
                                      why="the toy block already covers it"))
    assert not answered.failed
    uncited = await world.write("plan", item("set", attribute="programme_plan", fields={"plan": "plan-1"}),
                                run=world.run("t-2"))
    assert not uncited.failed and texts.i7_uncited(("find-1",)) in uncited.text
    assert await world.current("programme_plan") is None
    revision = await world.write("plan", programme_item(derived_from="plan-1", cites=["find-1"], in_force=True),
                                 run=world.run("t-3"))
    assert not revision.failed and "kept out of force" not in revision.text
    in_force = await world.current("programme_plan")
    assert dict(in_force.fields) == {"plan": "plan-2", "version": 2} and len(_checks(world)) == 2


async def test_set_programme_plan_names_a_saved_version_and_code_fills_its_version(world):
    await world.write("plan", programme_item())
    await findings_in(world)                                        # a check that found nothing
    wrong = await world.write("plan", item("set", attribute="programme_plan", fields={"plan": "plan-7"}))
    assert wrong.failed and texts.plan_unknown("plan-7") in wrong.text
    coded = await world.write("plan", item("set", attribute="programme_plan", fields={"plan": "plan-1",
                                                                                     "version": 3}))
    assert coded.failed and "version" in coded.text
    done = await world.write("plan", item("set", attribute="programme_plan", value="plan-1"))
    assert not done.failed and dict((await world.current("programme_plan")).fields) == {"plan": "plan-1",
                                                                                        "version": 1}


async def test_the_first_unit_plan_runs_under_check_with_no_second_unit_until_the_programme_plan_binds(world):
    await world.write("plan", programme_item())
    unit = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}],
                                               in_force=True))
    assert "under the check of the programme plan's version 1" in unit.text
    assert dict((await world.current("unit_plan")).fields) == {"plan": "plan-2", "version": 1, "under_check": 1}
    assert len(_checks(world)) == 1                                  # checked by the programme plan's check only
    world.clock.day(1)
    second = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u2", outline=[{"drill": "toy hop"}],
                                                 in_force=True), run=world.run("t-2", days=1))
    assert "kept out of force" in second.text and texts.second_unit("u1") in second.text
    assert (await world.current("unit")).fields["id"] == "u1"
    await findings_in(world)
    bound = await world.write("plan", item("set", attribute="programme_plan", value="plan-1"),
                              run=world.run("t-3", days=1))
    assert not bound.failed and "no longer under check" in bound.text
    unmarked = await world.current("unit_plan")
    assert dict(unmarked.fields) == {"plan": "plan-2", "version": 1}
    assert (unmarked.envelope.by, unmarked.envelope.actor) == ("engine", "code")       # no value of the plan step (I2)


async def _first_in_force(world: World) -> None:
    await world.write("plan", programme_item())
    await findings_in(world)
    await world.write("plan", item("set", attribute="programme_plan", value="plan-1"))


async def test_a_plan_after_a_reintake_is_checked_at_that_milestone(world):
    await _first_in_force(world)
    world.clock.day(1)
    await _bound_for(world, "intake", step="review", turn="t-2", days=1)
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="stated"),
                      run=world.run("t-2", days=1))
    await world.write("intake", item("set", attribute="bound_for", value="plan"), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    assert _checks(world)[-1]["fields"]["milestone"] == "after_reintake"


async def test_a_types_milestone_holds_by_its_predicate_and_a_milestone_it_turns_off_never_does(world):
    await _first_in_force(world)
    world.clock.day(1)
    moved = await world.write("review", item("set", attribute="setting", value="toy:park"),
                              run=world.run("t-2", days=1))
    assert not moved.failed, moved.text
    await world.write("plan", programme_item(), run=world.run("t-2", days=1))
    assert len(_checks(world)) == 2                                  # setting_change is off for the toy
    await world.write("goals", item("set", attribute="frame", value=FRAME_A), run=world.run("t-3", days=1))
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    assert _checks(world)[-1]["fields"]["milestone"] == "toy:after_shift"


# ----------------------------------------------------------------------------- references and uncited conclusions


async def test_a_reference_by_name_is_stored_with_the_record_it_resolved_to_and_an_unresolved_one_is_counted(world):
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="stated"))
    opened = await world.kit.open(sitting(1, on=DAY))
    answer = await world.write("intake", item("note", topic="footing", text="toy note text",
                                              about=["toy:level", "sitting:today", "toy:skill_label:toy balance"]))
    assert not answer.failed and answer.unresolved == 1
    assert world.raw("coaching_notes")["note-1"]["about"] == [
        "toy:level=val-1", f"sitting:today={opened.envelope.id}", "toy:skill_label:toy balance"]


async def test_a_unit_result_that_cites_no_evidence_of_a_gate_window_is_kept_and_flagged(world):
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}],
                                        in_force=True))
    await world.write("sitting", item("observe", kind="toy:drill", fields={"reps": 4, "side": "left"}))
    bare = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"}))
    assert not bare.failed and "uncited_conclusion" in bare.text and bare.flagged == 1
    flagged = world.values()[bare.written[0]]
    assert flagged["flags"] == ["uncited_conclusion"]
    cited = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"},
                                               cites=["ev-1"], why="Correction: cite the evidence"))
    assert not cited.failed and cited.flagged == 0 and world.values()[cited.written[0]]["flags"] == []


@pytest.mark.parametrize("sent, why", [
    (item("set", attribute="programme_plan", key="toy:first_stand", value="plan-1"), "takes no key"),
    (item("set", attribute="programme_plan", fields={}), texts.PLAN_ID_MISSING),
])
async def test_set_programme_plan_without_a_plan_id_or_with_a_key_is_refused(world, sent, why):
    await world.write("plan", programme_item())
    answer = await world.write("plan", sent)
    assert answer.failed and why in answer.text and await world.current("programme_plan") is None


async def test_i2_holds_for_set_programme_plan_by_the_same_step_on_the_same_day(world):
    await world.write("plan", programme_item(), programme_item(text="toy second version"))
    await findings_in(world)
    await world.write("plan", item("set", attribute="programme_plan", value="plan-1"))
    again = await world.write("plan", item("set", attribute="programme_plan", value="plan-2"), run=world.run("t-2"))
    assert again.failed and "already wrote programme_plan on this client day" in again.text
    assert (await world.current("programme_plan")).fields["plan"] == "plan-1"


@pytest.mark.parametrize("sent", [
    item("set", attribute="programme_plan", value="plan-1"),
    programme_item(derived_from="plan-1", in_force=True),
])
async def test_a_coming_into_force_whose_check_changed_after_its_read_is_refused_to_be_sent_again(world, monkeypatch,
                                                                                              sent):
    from tests.support.coaching_store_kit import value
    await world.write("plan", programme_item())
    await findings_in(world)
    read = world.writes._reads.read

    async def a_check_lands_in_between(*args, **kwargs):
        pre = await read(*args, **kwargs)
        await world.kit.append(value("val-c9", "plan_check", {"status": "pending", "plan": "plan-1", "version": 1,
                                                              "milestone": "first_plan"}, minute=-40, by="plan"))
        return pre

    monkeypatch.setattr(world.writes._reads, "read", a_check_lands_in_between)
    answer = await world.write("plan", sent, run=world.run("t-2"))
    assert answer.failed and texts.CHECK_CHANGED in answer.text and await world.current("programme_plan") is None


async def test_a_failed_pre_read_ends_the_call_as_a_store_failure(world, monkeypatch):
    await world.write("plan", programme_item())

    async def down(*args, **kwargs):
        raise RuntimeError("the store is down")

    monkeypatch.setattr(world.store, "plan_versions", down)
    answer = await world.write("plan", item("set", attribute="programme_plan", value="plan-1"),
                               item("note", topic="plan", text="toy note after it"), run=world.run("t-2"))
    assert answer.refused == 2 and texts.STORE_FAILED in answer.text and world.raw("coaching_notes") == {}


async def test_a_types_milestone_predicate_that_raises_is_logged_and_queues_the_check(world, monkeypatch, caplog):
    from tests.unit.coaching.write_world import REGISTRY
    await _first_in_force(world)

    def broken(facts):
        raise ValueError("toy predicate broke")

    monkeypatch.setitem(REGISTRY.entry(toy.PACKAGE).descriptor.predicates, "toy.shifted", broken)
    world.clock.day(1)
    answer = await world.write("plan", programme_item(), run=world.run("t-2", days=1))
    assert not answer.failed and _checks(world)[-1]["fields"]["milestone"] == "toy:after_shift"     # fails closed (I7)
    assert "milestone toy:after_shift not evaluated" in caplog.text


async def test_a_sitting_reference_resolves_to_the_named_box_and_a_unit_result_with_no_unit_reads_no_window(world):
    opened = await world.kit.open(sitting(1, on=DAY))
    noted = await world.write("intake", item("note", topic="footing", text="toy note text",
                                             about=[f"sitting:today:{toy.SESSION}", f"sitting:today:{toy.CHECKIN}"]))
    assert world.raw("coaching_notes")["note-1"]["about"] == [f"sitting:today:{toy.SESSION}={opened.envelope.id}",
                                                             f"sitting:today:{toy.CHECKIN}"]
    assert noted.unresolved == 1
    result = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"}))
    assert "uncited_conclusion" not in result.text                       # no unit attempt: no gate window


# ----------------------------------------------------------------------------- plans and I7, the reviewer's cases (P14)


def _toy_steps(monkeypatch, **steps) -> None:
    """The toy registered with other milestones for one test (`toy.always` is a predicate that always holds)."""
    from dataclasses import replace
    from tests.unit.coaching.write_world import REGISTRY
    entry = REGISTRY.entry(toy.PACKAGE)
    d = entry.descriptor
    changed = replace(d, steps=replace(d.steps, **steps), predicates={**d.predicates, "toy.always": lambda facts: True})
    monkeypatch.setitem(REGISTRY._entries, toy.PACKAGE, replace(entry, descriptor=changed))


async def test_a_version_not_derived_from_the_checked_one_stays_out_of_force_whatever_its_answers(world):
    """§5.3.6 item 4: the finding set is the version's own or that of the version it derives from."""
    await world.write("plan", programme_item())
    await findings_in(world)
    loose = await world.write("plan", programme_item(text="toy other version", in_force=True), run=world.run("t-2"))
    assert "kept out of force" in loose.text and texts.i7_no_findings("plan-1", 1, "plan-2") in loose.text
    assert await world.current("programme_plan") is None


async def test_versions_of_two_kinds_with_the_same_for_count_apart(world):
    await world.write("plan", programme_item(), item("plan", kind="unit_plan", for_=FRAME_A,
                                                     outline=[{"drill": "toy stand"}]))
    assert [(p["plan_kind"], p["version"]) for p in world.raw("coaching_plans").values()] == [
        ("programme_plan", 1), ("unit_plan", 1)]


async def test_the_unit_under_check_may_be_replanned_while_the_check_is_open(world):
    """§5.3.6 item 5 stops a second unit, never a new version of the unit that runs."""
    await world.write("plan", programme_item())
    unit = {"kind": "unit_plan", "for_": "u1", "in_force": True}
    await world.write("unit_plan", item("plan", outline=[{"drill": "toy stand"}], **unit))
    world.clock.day(1)
    again = await world.write("unit_plan", item("plan", outline=[{"drill": "toy hop"}], **unit),
                              run=world.run("t-2", days=1))
    assert "kept out of force" not in again.text
    assert dict((await world.current("unit_plan")).fields) == {"plan": "plan-3", "version": 2, "under_check": 1}


async def test_a_setting_change_is_a_milestone_served_by_its_first_version_and_marks_no_unit(world, monkeypatch):
    """§5.3.6 item 2: the first version saved after the trigger is queued, a revision is not; item 5's mark belongs to a
    frame's first plan alone."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _first_in_force(world)
    world.clock.day(1)
    moved = await world.write("review", item("set", attribute="setting", value="toy:park"),
                              run=world.run("t-2", days=1))
    assert not moved.failed, moved.text
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    assert _checks(world)[-1]["fields"]["milestone"] == "setting_change" and len(_checks(world)) == 3
    await world.write("plan", programme_item(derived_from="plan-2"), run=world.run("t-4", days=1))
    assert len(_checks(world)) == 3
    unit = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}],
                                               in_force=True), run=world.run("t-5", days=1))
    assert "kept out of force" not in unit.text and "under_check" not in (await world.current("unit_plan")).fields


async def test_the_plateaus_option_is_a_milestone_and_a_reviews_replan_is_not(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _first_in_force(world)
    world.clock.day(1)
    for step, checks in (("review", 2), ("plateau", 3)):
        replan = await world.write(step, item("set", attribute="last_replan", fields={"mode": "review"}),
                                   run=world.run(f"t-{step}", days=1))
        assert not replan.failed, replan.text
        await world.write("plan", programme_item(), run=world.run(f"t-plan-{step}", days=1))
        assert len(_checks(world)) == checks
    assert _checks(world)[-1]["fields"]["milestone"] == "plateau_option"


async def test_a_types_milestone_still_holding_is_served_by_the_first_version_saved_at_it(world):
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("goals", item("set", attribute="frame", value=FRAME_A), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    await world.write("plan", programme_item(derived_from="plan-2"), run=world.run("t-4", days=1))
    assert len(_checks(world)) == 3 and _checks(world)[-1]["fields"]["plan"] == "plan-2"


async def test_a_types_unit_plan_milestone_is_checked_but_never_beside_a_frames_first_check(world, monkeypatch):
    """§5.3.6 item 5: the first unit plan runs under the programme plan's check without its own; a unit plan at a type's
    unit-plan milestone otherwise comes into force only past its check."""
    from src.domain.coaching.api import Milestone
    _toy_steps(monkeypatch, milestones=(Milestone("toy:first_block", when="toy.always", checks="unit_plan"),))
    await world.write("plan", programme_item())
    unit = {"kind": "unit_plan", "outline": [{"drill": "toy stand"}], "in_force": True}
    first = await world.write("unit_plan", item("plan", for_="u1", **unit))
    assert "kept out of force" not in first.text and len(_checks(world)) == 1
    await findings_in(world)
    await world.write("plan", item("set", attribute="programme_plan", value="plan-1"), run=world.run("t-2"))
    world.clock.day(1)
    second = await world.write("unit_plan", item("plan", for_="u2", **unit), run=world.run("t-3", days=1))
    assert "kept out of force" in second.text and (await world.current("unit")).fields["id"] == "u1"
    assert _checks(world)[-1]["fields"]["milestone"] == "toy:first_block"


async def test_an_older_checks_findings_neither_hold_nor_open_a_newer_ones_i7(world):
    """Two frames' first plans checked on one day: each version waits for the answers to its own findings only."""
    await world.write("plan", programme_item())
    await findings_in(world, "find-1")
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    await findings_in(world, "find-2", plan="plan-2")
    held = await world.write("plan", _bind("plan-2"), run=world.run("t-3"))
    assert texts.i7_unanswered(("find-2",)) in held.text and await world.current("programme_plan") is None
    await world.write("plan_check", item("set", attribute="finding", key="find-2", value="rejected"),
                      run=world.run("t-4"))
    bound = await world.write("plan", _bind("plan-2"), run=world.run("t-5"))
    assert not bound.failed and (await world.current("programme_plan")).fields["plan"] == "plan-2"


async def test_a_unit_result_is_flagged_for_each_gate_window_it_leaves_uncited(world):
    """§5.3.3: a window none of whose ids is cited flags the write, though another window is cited."""
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}],
                                        in_force=True))
    await world.write("sitting", item("observe", kind="toy:drill", fields={"reps": 4, "side": "left"}),
                      item("observe", kind="toy:drill", fields={"reps": 5, "side": "right"}))
    half = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"}, cites=["ev-1"]))
    assert half.flagged == 1 and "/right-1.md" in half.text and "/left-1.md" not in half.text
    whole = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "met"},
                                               cites=["ev-1", "ev-2"], why="Correction: cite both sides"))
    assert whole.flagged == 0


# ----------------------------------------------------------------------------- the mark's end, plan lines, re-reads

_UNIT = {"kind": "unit_plan", "outline": [{"drill": "toy stand"}], "in_force": True}


def _bind(plan: str):
    return item("set", attribute="programme_plan", value=plan)


async def _unit_under_check(world: World) -> None:
    """The frame's first plan saved (plan-1, its check pending) and the first unit plan (plan-2) in force under it."""
    await world.write("plan", programme_item())
    await world.write("unit_plan", item("plan", for_="u1", **_UNIT))
    marked = await world.current("unit_plan")
    assert marked.fields["under_check"] == 1 and marked.cites == ("plan-2", "plan-1")


def _replan_triggers(world: World):
    return [v for v in world.values().values() if v["attribute"] == "replan_trigger"]


# ----------------------------------------------------------------------------- the end of the mark (§5.3.6 item 5)


async def test_a_version_neither_checked_nor_derived_from_the_checked_one_ends_the_mark_with_a_replan_trigger(
        world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _unit_under_check(world)
    world.clock.day(1)
    await world.write("review", item("set", attribute="setting", value="toy:park"), run=world.run("t-2", days=1))
    saved = await world.write("plan", programme_item(), run=world.run("t-3", days=1))      # plan-3, not derived
    assert _checks(world)[-1]["fields"]["milestone"] == "setting_change" and "plan-3" in saved.written
    await findings_in(world, plan="plan-3", version=2, milestone="setting_change")
    bound = await world.write("plan", _bind("plan-3"), run=world.run("t-4", days=1))
    assert not bound.failed and (await world.current("programme_plan")).fields["plan"] == "plan-3"
    assert "under_check" not in (await world.current("unit_plan")).fields
    [trigger] = _replan_triggers(world)
    assert (trigger["by"], trigger["actor"], trigger["status"]) == ("engine", "code", "open")
    assert trigger["key"] in bound.text and list(trigger["cites"]) == ["plan-3", "plan-1"]
    assert trigger["fields"]["text"] == texts.replan_trigger_text("plan-3", "plan-1")


async def test_the_checked_version_coming_into_force_ends_the_mark_and_the_unit_continues(world):
    await _unit_under_check(world)
    await findings_in(world)
    bound = await world.write("plan", _bind("plan-1"), run=world.run("t-2"))
    assert not bound.failed and "under_check" not in (await world.current("unit_plan")).fields
    assert _replan_triggers(world) == [] and (await world.current("unit")).fields["id"] == "u1"


async def test_another_frames_plan_coming_into_force_leaves_the_mark(world):
    await _unit_under_check(world)
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))           # plan-3, its own first check
    await findings_in(world, plan="plan-3")
    bound = await world.write("plan", _bind("plan-3"), run=world.run("t-3"))
    assert not bound.failed and (await world.current("programme_plan")).fields["plan"] == "plan-3"
    assert (await world.current("unit_plan")).fields["under_check"] == 1 and _replan_triggers(world) == []


# ----------------------------------------------------------------------------- plan-line references (§5.3.1)


async def test_plan_lines_resolve_against_the_newest_saved_plan_for_the_frame_while_none_is_in_force(world):
    await world.write("goals", item("set", attribute="frame", value=FRAME_A))
    await _unit_under_check(world)
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u2", outline=[{"drill": "toy hop"}]))
    answer = await world.write("unit_plan", item("note", topic="lines", text="toy note on the lines",
                                                 about=["u1", "u1:l1", "u2:l1", "u3", "u1:l5", "u4:l1"]))
    assert not answer.failed and answer.unresolved == 3
    assert world.raw("coaching_notes")["note-1"]["about"] == [
        "u1@v1.a1=plan-1", "u1:l1@v1.a1=plan-2", "u2:l1@v1=plan-3", "u3", "u1:l5", "u4:l1"]


async def test_plan_lines_resolve_against_the_programme_plan_in_force_and_no_frame_means_none(world):
    await world.write("plan", programme_item(FRAME_B))
    unread = await world.write("plan", item("note", topic="lines", text="toy note before a frame", about=["u1"]))
    assert unread.unresolved == 1                    # no plan in force and no frame: nothing to read it against
    await findings_in(world)
    await world.write("plan", _bind("plan-1"), run=world.run("t-2"))
    answer = await world.write("plan", item("note", topic="lines", text="toy note on the plan", about=["u1"]),
                               run=world.run("t-3"))
    assert answer.unresolved == 0 and world.raw("coaching_notes")["note-2"]["about"] == ["u1@v1=plan-1"]


# ----------------------------------------------------------------------------- a check that keeps changing (§9)


async def test_a_check_that_changes_under_every_read_is_answered_send_again_once_the_bound_is_spent(
        world, monkeypatch):
    from tests.support.coaching_store_kit import value
    await world.write("plan", programme_item())
    await findings_in(world)
    read, reads = world.writes._reads.read, []

    async def a_check_lands_after_every_read(*args, **kwargs):
        pre = await read(*args, **kwargs)
        reads.append(True)
        await world.kit.append(value(f"val-x{len(reads)}", "plan_check", {
            "status": "findings_in", "plan": "plan-1", "version": 1, "milestone": "first_plan"}, by="plan_check"))
        return pre

    monkeypatch.setattr(world.writes._reads, "read", a_check_lands_after_every_read)
    answer = await world.write("plan", _bind("plan-1"), run=world.run("t-2"))
    assert answer.failed and texts.CHECK_CHANGED in answer.text and len(reads) == 3
    assert await world.current("programme_plan") is None


# ----------------------------------------------------------------------------- the reviewer's second round (P14)


async def test_the_pending_record_keeps_every_milestone_that_held_and_none_of_them_fires_again(world, monkeypatch):
    """§5.3.6 item 2: a setting change and a re-intake before one plan are one check, and the next version is a
    revision at both."""
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await _first_in_force(world)
    world.clock.day(1)
    await world.write("review", item("set", attribute="setting", value="toy:park"), run=world.run("t-2", days=1))
    await _bound_for(world, "intake", step="review", turn="t-3", days=1)
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="stated"),
                      run=world.run("t-3", days=1))
    await world.write("intake", item("set", attribute="bound_for", value="plan"), run=world.run("t-3", days=1))
    await world.write("plan", programme_item(), run=world.run("t-4", days=1))
    pending = _checks(world)[-1]["fields"]
    assert (pending["plan"], pending["milestone"], list(pending["held"])) == (
        "plan-2", "after_reintake", ["setting_change"])
    queued = len(_checks(world))
    await world.write("plan", programme_item(derived_from="plan-2"), run=world.run("t-5", days=1))
    assert len(_checks(world)) == queued


async def test_a_types_milestone_that_held_beside_a_kernel_one_is_kept_and_does_not_fire_again(world, monkeypatch):
    from src.domain.coaching.api import Milestone
    _toy_steps(monkeypatch, milestones=(Milestone("toy:moved", when="toy.always", checks="programme_plan"),))
    await world.write("plan", programme_item())
    [pending] = _checks(world)
    assert (pending["fields"]["milestone"], list(pending["fields"]["held"])) == ("first_plan", ["toy:moved"])
    await world.write("plan", programme_item(derived_from="plan-1"), run=world.run("t-2"))
    assert len(_checks(world)) == 1


async def test_a_setting_written_before_the_first_plan_is_no_milestone_and_first_plan_can_be_off(world, monkeypatch):
    _toy_steps(monkeypatch, milestones=(), milestones_off=())
    await world.write("goals", item("set", attribute="setting", value="toy:home"))
    await world.write("plan", programme_item())
    [pending] = _checks(world)
    assert pending["fields"]["milestone"] == "first_plan" and "held" not in pending["fields"]
    _toy_steps(monkeypatch, milestones=(), milestones_off=("first_plan",))
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    assert len(_checks(world)) == 1


async def test_a_version_derived_from_the_checked_one_ends_the_mark_and_the_unit_continues(world):
    """§5.3.6 item 5: by the revision's `derived_from`, the unit goes on under it with no re-plan trigger."""
    await _unit_under_check(world)
    await findings_in(world)
    bound = await world.write("plan", programme_item(derived_from="plan-1", in_force=True), run=world.run("t-2"))
    assert not bound.failed and (await world.current("programme_plan")).fields["plan"] == "plan-3"
    assert "under_check" not in (await world.current("unit_plan")).fields and _replan_triggers(world) == []


async def test_an_item_committed_again_is_dated_after_the_check_it_read_again(world, monkeypatch):
    """§9: the loser re-reads. Its record carries a new instant, later than the record it lost to, so same-day order
    stays written order."""
    await world.write("plan", programme_item())
    read, landed = world.writes._reads.read, []

    async def the_findings_land_after_the_first_read(*args, **kwargs):
        pre = await read(*args, **kwargs)
        if not landed:
            await findings_in(world)
            landed.append((await world.current("plan_check")).envelope.at)
        return pre

    monkeypatch.setattr(world.writes._reads, "read", the_findings_land_after_the_first_read)
    answer = await world.write("plan", _bind("plan-1"), run=world.run("t-2"))
    bound = await world.current("programme_plan")
    assert not answer.failed and bound.fields["plan"] == "plan-1" and bound.envelope.at > landed[0]
    assert len([v for v in world.values().values() if v["attribute"] == "programme_plan"]) == 1


async def test_a_kernel_milestone_names_the_types_milestones_an_open_check_already_holds(world, monkeypatch):
    """§5.3.6 item 2: the checker reads every milestone that held at the save, so a type's milestone still holding
    beside a new kernel trigger is named on the new pending record too, and fires no third check."""
    from src.domain.coaching.api import Milestone
    _toy_steps(monkeypatch, milestones=(Milestone("toy:moved", when="toy.always", checks="programme_plan"),),
               milestones_off=())
    await world.write("plan", programme_item())
    world.clock.day(1)
    await world.write("review", item("set", attribute="setting", value="toy:park"), run=world.run("t-2", days=1))
    await world.write("plan", programme_item(), run=world.run("t-3", days=1))
    pending = _checks(world)[-1]["fields"]
    assert (pending["plan"], pending["milestone"], list(pending["held"])) == ("plan-2", "setting_change", ["toy:moved"])
    await world.write("plan", programme_item(derived_from="plan-2"), run=world.run("t-4", days=1))
    assert len(_checks(world)) == 2


async def test_a_version_derived_from_another_frames_unchecked_plan_waits_for_that_plans_check(world):
    """§5.3.6 item 4: outside its own check and its scope's, a version is gated by the check of the version it derives
    from while that one has not passed."""
    await world.write("plan", programme_item(FRAME_A))
    await world.write("plan", programme_item(FRAME_B), run=world.run("t-2"))
    await findings_in(world, plan="plan-2")
    await world.write("plan", _bind("plan-2"), run=world.run("t-3"))
    world.clock.day(1)
    held = await world.write("plan", programme_item(FRAME_B, derived_from="plan-1", in_force=True),
                             run=world.run("t-4", days=1))
    assert texts.i7_no_findings("plan-1", 1, "plan-3") in held.text
    assert (await world.current("programme_plan")).fields["plan"] == "plan-2"
    await findings_in(world, plan="plan-1")
    world.clock.day(1)
    bound = await world.write("plan", _bind("plan-3"), run=world.run("t-5", days=2))
    assert not bound.failed and (await world.current("programme_plan")).fields["plan"] == "plan-3"


# ----------------------------------------------------------------------------- the end of a unit (P15, PP-28)


async def _unit_attempt(world: World, attempt: int, **fields) -> str:
    """Attempt `attempt` of u1 on its own day: the unit planned in force, then its result; the result's answer."""
    days = attempt - 1
    if days:
        world.clock.day(1)
    planned = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True,
                                                  outline=[{"drill": f"toy stand {attempt}"}]),
                                run=world.run(f"t-p{attempt}", days=days))
    assert not planned.failed, planned.text
    ended = await world.write("unit_end", item("set", attribute="unit_result", fields=fields),
                              run=world.run(f"t-e{attempt}", days=days))
    assert not ended.failed, ended.text
    return ended.text


async def test_each_miss_in_a_row_sends_the_unit_further_and_names_its_failing_part(world):
    first = await _unit_attempt(world, 1, result="not_met", part="toy hold")
    second = await _unit_attempt(world, 2, result="not_met", part="toy turn")
    unscored = await _unit_attempt(world, 3, result="unscored", part="toy turn")
    third = await _unit_attempt(world, 4, result="not_met", part="toy turn")
    met = await _unit_attempt(world, 5, result="met")
    assert "plan the unit again, carrying that part" in first and "toy hold" in first
    assert "this goes to review" in second and "toy turn" in second and "toy hold" not in second
    assert "run it once more" in unscored
    assert "3 times in a row" in third and "add a replan_trigger" in third
    assert "gate" not in met
    assert (await world.current("unit_result")).fields == {"result": "met", "unit": "u1", "attempt": 5}


async def test_only_the_first_unscored_attempt_is_run_again_the_second_is_decided_on_the_evidence(world):
    first = await _unit_attempt(world, 1, result="unscored", part="toy hold")
    second = await _unit_attempt(world, 2, result="unscored", part="toy turn")
    assert "run it once more" in first and "never sent" in first and "carry it into the next unit" in first
    assert "run it once more" not in second and "do not run it again" in second and "toy turn" in second
    assert "decide on the evidence there is" in second
    decided = await world.write("unit_end", item("set", "Correction: what they wrote decides it", attribute="unit_result",
                                                 fields={"result": "not_met"}), run=world.run("t-e3", days=1))
    assert not decided.failed, decided.text                 # what the answer asks for is a write that holds
    assert "missed its gate on toy turn" in decided.text


@pytest.mark.parametrize("earlier, said", [
    ((("u1", "not_met"), ("u1", "met"), ("u2", "met")), "plan the unit again, carrying that part"),
    ((("u1", "not_met"), ("u1", "not_met"), ("u2", "met")), "3 times in a row"),
])
async def test_a_unit_opened_again_after_another_one_keeps_its_own_row_of_misses(world, earlier, said):
    """PP-28 counts the unit's misses since its last `met`, in the order they came: a unit left for another one and
    opened again still ends in the next step of its row."""
    for n, (unit, outcome) in enumerate((*earlier, ("u1", "not_met"))):
        if n:
            world.clock.day(1)
        planned = await world.write("unit_plan", item("plan", kind="unit_plan", for_=unit, in_force=True,
                                                      outline=[{"drill": f"toy stand {n}"}]),
                                    run=world.run(f"t-p{n}", days=n))
        assert not planned.failed, planned.text
        part = {} if outcome == "met" else {"part": "toy hold"}
        ended = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": outcome, **part}),
                                  run=world.run(f"t-e{n}", days=n))
        assert not ended.failed, ended.text
    assert said in ended.text


async def test_a_gate_not_met_without_its_part_is_refused_and_never_takes_an_earlier_attempts(world):
    await _unit_attempt(world, 1, result="not_met", part="toy hold")
    world.clock.day(1)
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand two"}],
                                        in_force=True), run=world.run("t-p2", days=1))
    refused = await world.write("unit_end", item("set", attribute="unit_result", fields={"result": "not_met"}),
                                run=world.run("t-e2", days=1))
    assert refused.failed and texts.unit_part_missing("not_met") in refused.text
    assert (await world.current("unit_result")).fields["attempt"] == 1


# ----------------------------------------------------------------------------- forms of a call the coach may send


@pytest.mark.parametrize("record, reason", [
    (item("set", attribute="toy:kit", key="$gone", fields={"item": "x"}), "toy:kit has no open entry"),
    (item("set", attribute="toy:level"), texts.FIELDS_MISSING),
    (item("plan", kind="unit_plan", for_="u1/u2", outline=[{"drill": "x"}]), texts.key_invalid("u1/u2")),
])
async def test_a_write_with_no_place_or_no_fields_is_refused(world, record, reason):
    answer = await world.write("intake", record)
    assert answer.failed and reason in answer.text and world.values() == {}


async def test_a_label_used_twice_and_records_that_are_no_list_are_refused(world):
    twice = await world.write("intake", item("add", attribute="toy:kit", fields={"item": "foam pad"}, as_="pad"),
                              item("add", attribute="toy:kit", fields={"item": "toy beam"}, as_="pad"))
    assert twice.refused == 1 and texts.label_taken("pad") in twice.text and list(world.values()) == ["val-1"]
    whole = await world.writes.write(world.run("t-2"), {"step": "intake", "records": "toy words"})
    assert whole.failed and texts.RECORDS_NOT_LIST in whole.text


async def test_a_plan_keeps_the_outline_lines_that_are_objects_and_drops_a_mistyped_declared_field(world):
    saved = await world.write("plan", item("plan", kind="programme_plan", for_=FRAME_A,
                                           outline=["toy words", {"drill": {"no": "text"}, "note": "kept"}]))
    assert not saved.failed, saved.text
    assert world.raw("coaching_plans")["plan-1"]["outline"] == [{"note": "kept"}]


async def test_what_of_an_outline_is_left_out_is_named_by_line_and_the_plan_stands(world):
    outline = [{"drill": "toy block one"}, "toy words", {"drill": {"no": "text"}, "note": "kept"}]
    saved = await world.write("plan", item("plan", kind="programme_plan", for_=FRAME_A, outline=outline, in_force=True))
    assert not saved.failed and "written as plan-1" in saved.text
    assert "saved without these parts of the outline (lines counted as sent): line 2: it is no object" in saved.text
    assert "line 3: field 'drill' takes text, got" in saved.text and "line 1" not in saved.text
    assert "derived from plan-1" in saved.text
    assert world.raw("coaching_plans")["plan-1"]["outline"] == [{"drill": "toy block one"}, {"note": "kept"}]


async def test_a_plan_sent_in_force_that_waits_for_its_check_is_put_right_out_of_force_too(world):
    """Nothing came into force, so the answer asks for no in_force on the revision either, and for no correction as ever."""
    sent = item("plan", kind="programme_plan", for_=FRAME_A, outline=["toy words"], in_force=True)
    saved = await world.write("plan", sent)
    assert "derived from plan-1 with the whole outline" in saved.text and await world.current("programme_plan") is None
    assert "the word correction" not in saved.text and "with in_force true" not in saved.text


async def test_a_revision_that_puts_a_dropped_line_back_the_same_day_needs_no_correction(world):
    sent = {"kind": "unit_plan", "for_": "u1", "in_force": True}
    first = await world.write("unit_plan", item("plan", outline=["toy words"], **sent))
    assert "save a revision derived from plan-1, with in_force true, with the whole outline" in first.text
    assert "correction" not in first.text
    whole = await world.write("unit_plan", item("plan", "The line is an object now", derived_from="plan-1",
                                                outline=[{"drill": "toy stand one"}], **sent), run=world.run("t-2"))
    assert not whole.failed and "saved without" not in whole.text and "; in force" in whole.text
    assert dict((await world.current("unit_plan")).fields) == {"plan": "plan-2", "version": 2}


@pytest.mark.parametrize("fields, said", [
    ({"outline": {"drill": "toy block one"}}, "the whole outline, since it is no list of lines"),
    ({"outline": [], "derived_from": "$gone"}, "saved without derived_from: no earlier item of this call has the label $gone"),
    ({"outline": [], "in_force": "true"}, "saved out of force: in_force takes true or false"),
])
async def test_a_part_of_a_plan_write_that_is_not_used_is_said(world, fields, said):
    saved = await world.write("plan", item("plan", kind="programme_plan", for_=FRAME_A, **fields))
    assert not saved.failed and said in saved.text
    plan = world.raw("coaching_plans")["plan-1"]
    assert plan["outline"] == [] and plan.get("derived_from") is None
    assert await world.current("programme_plan") is None


async def test_a_plan_derived_from_no_saved_plan_says_so_and_one_from_a_saved_plan_or_a_label_does_not(world):
    said = "and no plan is saved under that id, so this version counts as a revision of none"
    stray = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}],
                                                derived_from="plan-9", in_force=True))
    assert not stray.failed and f'derived_from names "plan-9", {said}' in stray.text
    assert "save it again with that plan's id in derived_from" in stray.text and "correction" not in stray.text
    assert world.raw("coaching_plans")["plan-1"]["derived_from"] == "plan-9"                # kept as written
    fine = await world.write("plan", item("plan", kind="unit_plan", for_="u1", derived_from="plan-1", as_="p"),
                             item("note", topic="footing", text="toy note text", as_="n"),
                             item("plan", kind="unit_plan", for_="u2", derived_from="$p"),
                             item("plan", kind="unit_plan", for_="u3", derived_from="$n"), run=world.run("t-2"))
    assert not fine.failed and "derived_from" not in fine.text


async def test_a_step_unknown_while_the_store_is_down_still_names_the_steps(world, monkeypatch):
    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "read_projection", down)
    answer = await world.write("lesson", item("note", topic="footing", text="toy note text"))
    assert answer.failed and "this programme runs no step 'lesson'" in answer.text


async def test_only_the_last_turns_are_kept_for_a_re_run_and_a_run_with_no_turn_recorded_nothing(world, monkeypatch):
    from src.services.coaching import write_service
    monkeypatch.setattr(write_service, "TURNS_KEPT", 1)
    for turn in ("t-1", "t-2"):
        await world.write("intake", item("note", topic="footing", text=f"toy note of {turn}"), run=world.run(turn))
    assert await world.writes.recorded(world.run("t-1", attempt=2)) == ()
    assert await world.writes.recorded(world.run("t-2", attempt=2)) == ("note-2",)
    assert await world.writes.recorded(world.run(None)) == ()


def test_a_record_whose_envelope_is_not_valid_stops_the_whole_item():
    """The backstop inside the commit: nothing of the item is written when one of its records has no valid step."""
    from src.domain.coaching.store_calls import CommitNames, CommitWrites
    from src.domain.coaching.write_ops import Prepared
    from src.services.coaching.write_service import CoachingWriteService
    from tests.support.coaching_store_kit import value
    prepared = Prepared(CommitNames(), lambda reads: CommitWrites(records=(value("val-1", "unit", {}, by="nap"),)), ())
    writes = CoachingWriteService._guarded(prepared, ("intake",))(None)
    assert writes.records == () and writes.answer.refused


# ----------------------------------------------------------------------------- a unit's attempts and its lineage


async def _programme_in_force(world: World, plan: str, frame: str, day: int, *outline, **fields) -> None:
    """Version `plan` of `frame`'s programme plan, checked with no finding and brought into force."""
    saved = await world.write("plan", item("plan", kind="programme_plan", for_=frame, outline=list(outline), **fields),
                              run=world.run(f"t-s{plan}", days=day))
    assert not saved.failed, saved.text
    if any(v["attribute"] == "plan_check" and v["fields"]["plan"] == plan for v in world.values().values()):
        version = world.raw("coaching_plans")[plan]["version"]
        await findings_in(world, plan=plan, version=version)
    bound = await world.write("plan", _bind(plan), run=world.run(f"t-b{plan}", days=day))
    assert not bound.failed, bound.text


async def _ran(world: World, unit: str, outcome: str, day: int) -> str:
    """The unit planned in force and ended with `outcome`, on a day of its own; the result's answer."""
    world.clock.day(1)
    planned = await world.write("unit_plan", item("plan", kind="unit_plan", for_=unit, in_force=True,
                                                  outline=[{"drill": f"toy stand {day}"}]),
                                run=world.run(f"t-p{day}", days=day))
    assert not planned.failed, planned.text
    ended = await world.write("unit_end", item("set", attribute="unit_result", fields={
        "result": outcome, **({} if outcome == "met" else {"part": "toy hold"})}), run=world.run(f"t-e{day}", days=day))
    assert not ended.failed, ended.text
    return ended.text


async def test_the_same_unit_id_in_another_frame_is_another_unit(world):
    """§5.2.3: a programme plan is `for` one frame value, so an outline's `u1` is that frame's."""
    await _programme_in_force(world, "plan-1", FRAME_A, 0, {"drill": "toy block one"})
    await _ran(world, "u1", "not_met", 1)
    await _ran(world, "u1", "not_met", 2)
    await _programme_in_force(world, "plan-4", FRAME_B, 2, {"drill": "toy block two"})
    said = await _ran(world, "u1", "not_met", 3)
    assert "plan the unit again, carrying that part" in said and "in a row" not in said
    unit = await world.current("unit")
    assert dict(unit.fields) == {"id": "u1", "lineage": "u1", "attempt": 3} and unit.cites == ("plan-5", "plan-4")


async def test_a_unit_that_goes_on_under_another_id_keeps_its_lineages_misses(world):
    """§5.3.6 item 6: the lineage comes from the outline, so a re-plan that numbers the unit anew loses no miss."""
    await _programme_in_force(world, "plan-1", FRAME_A, 0, {"drill": "toy block one", "lineage": "toy hold work"})
    await _ran(world, "u1", "not_met", 1)
    await _ran(world, "u1", "not_met", 2)
    await _programme_in_force(world, "plan-4", FRAME_A, 2, {"drill": "toy warm up"},
                              {"drill": "toy block one again", "lineage": "toy hold work"}, derived_from="plan-1")
    assert "3 times in a row" in await _ran(world, "u2", "not_met", 3)
    assert dict((await world.current("unit")).fields) == {"id": "u2", "lineage": "toy hold work", "attempt": 1}


async def test_a_unit_that_goes_on_under_another_id_has_had_its_one_run_again(world):
    await _programme_in_force(world, "plan-1", FRAME_A, 0, {"drill": "toy block one", "lineage": "toy hold work"})
    assert "run it once more" in await _ran(world, "u1", "unscored", 1)
    await _programme_in_force(world, "plan-3", FRAME_A, 1, {"drill": "toy warm up"},
                              {"drill": "toy block one again", "lineage": "toy hold work"}, derived_from="plan-1")
    assert "again not scored" in await _ran(world, "u2", "unscored", 2)


async def test_a_new_unit_under_an_earlier_units_number_starts_afresh_once_it_names_a_lineage_of_its_own(world):
    """A re-plan that puts another unit first gives it the number of the one that kept missing. Named apart, it takes
    none of those misses, and the earlier unit goes on with all of them under its new number."""
    await _programme_in_force(world, "plan-1", FRAME_A, 0, {"drill": "toy block one"})
    for day in (1, 2, 3):
        said = await _ran(world, "u1", "not_met", day)
    assert "3 times in a row" in said and "replan_trigger" in said
    await _programme_in_force(world, "plan-5", FRAME_A, 3, {"drill": "toy warm up", "lineage": "toy warm up"},
                              {"drill": "toy block one again", "lineage": "u1"}, derived_from="plan-1")
    first = await _ran(world, "u1", "not_met", 4)
    assert "plan the unit again, carrying that part" in first and "in a row" not in first
    assert dict((await world.current("unit")).fields) == {"id": "u1", "lineage": "toy warm up", "attempt": 4}
    assert "4 times in a row" in await _ran(world, "u2", "not_met", 5)


async def test_a_unit_planned_anew_while_it_runs_keeps_its_attempt(world):
    """§5.3.6 item 6: an attempt ends with its result; a second plan of the running unit opens none."""
    await _programme_in_force(world, "plan-1", FRAME_A, 0, {"drill": "toy block one"})
    for day in (1, 2):
        answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True,
                                                     outline=[{"drill": f"toy stand {day}"}]),
                                   run=world.run(f"t-{day}", days=day))
        assert "unit u1 opened, attempt 1" in answer.text
    assert (await world.current("unit")).cites == ("plan-3", "plan-1")


async def test_the_log_of_units_is_read_for_a_units_plan_and_its_result_only(world, monkeypatch):
    """§5.2.5: the attempts are counted on the coach's write; no other write and no summary reads that log."""
    read, history = [], world.store.history

    async def spied(user_id, slug, attribute, *args, **kwargs):
        read.append(attribute)
        return await history(user_id, slug, attribute, *args, **kwargs)

    monkeypatch.setattr(world.store, "history", spied)
    await world.write("plan", programme_item())
    await world.write("intake", item("note", topic="footing", text="toy note text"), run=world.run("t-2"))
    await world.write("plan", programme_item(in_force=True, derived_from="plan-1"), run=world.run("t-3"))
    kept = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "toy stand"}]),
                             run=world.run("t-4"))
    assert not kept.failed and "unit" not in read                       # a version not in force opens no unit
    await _ran(world, "u1", "met", 1)
    assert read.count("unit") == 2


# ----------------------------------------------------------------------------- an entry's end, a trigger taken (§5.3.1)

SPAN_TODAY = {"start": "2027-03-08", "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}


@pytest.mark.parametrize("attribute, prefix, fields", [
    ("how_coached", "wish", {"text": "toy wish one"}),
    ("agreed_dates", "date", {"moved_from": "2027-03-10", "moved_to": "2027-03-11"}),
])
async def test_a_list_entry_is_ended_by_its_status_and_keeps_its_fields(world, attribute, prefix, fields):
    key = f"{prefix}-1"
    added = await world.write("start", item("add", attribute=attribute, fields=fields))
    assert not added.failed, added.text
    ended = await world.write("start", item("set", attribute=attribute, key=key, fields={"status": "ended"},
                                            why="correction: they took it back"), run=world.run("t-2"))
    assert not ended.failed and texts.ENTRY_ENDED in ended.text
    record = world.values()["val-2"]
    assert (record["status"], record["key"], record["fields"]) == ("ended", key, world.values()["val-1"]["fields"])
    again = await world.write("start", item("set", attribute=attribute, key=key, fields={"status": "ended"},
                                            why="correction: once more"), run=world.run("t-3"))
    assert again.failed and texts.entry_closed(attribute, key, "ended") in again.text and len(world.values()) == 2


async def test_a_status_the_coach_may_not_set_is_refused(world):
    await world.write("start", item("add", attribute="replan_trigger", fields={"text": "toy trigger one"}))
    await world.write("start", item("add", attribute="pauses", fields=SPAN_TODAY))
    before = world.values()
    taken = await world.write("start", item("set", attribute="replan_trigger", key="trig-1", fields={"status": "taken"}),
                              run=world.run("t-2"))
    assert taken.failed and texts.entry_status("replan_trigger") in taken.text and "last_replan" in taken.text
    pause = await world.write("start", item("set", attribute="pauses", key="brk-1", fields={"status": "ended"}),
                              run=world.run("t-3"))
    assert pause.failed and texts.PAUSE_ENDS_BY_DAY in pause.text and world.values() == before


async def test_a_replan_marks_the_triggers_it_names_taken_in_its_transaction(world):
    added = await world.write("start", *(item("add", attribute="replan_trigger", fields={"text": f"toy trigger {n}"})
                                         for n in (1, 2, 3)))
    assert not added.failed, added.text
    unknown = await world.write("review", item("set", attribute="last_replan", fields={
        "mode": "review", "triggers": ["trig-1", "trig-9"]}), run=world.run("t-2"))
    assert unknown.failed and texts.entry_unknown("replan_trigger", "trig-9") in unknown.text
    done = await world.write("review", item("add", attribute="replan_trigger", fields={"text": "toy trigger 4"}, as_="new"),
                             item("set", attribute="last_replan", fields={
                                 "mode": "review", "triggers": ["trig-1", "trig-1", "$new"]}), run=world.run("t-3"))
    assert not done.failed and texts.triggers_taken(("trig-1", "trig-4")) in done.text
    held = {k: (await world.current("replan_trigger", k)) for k in ("trig-1", "trig-2", "trig-3", "trig-4")}
    assert [held[k].status for k in held] == ["taken", "open", "open", "taken"]
    replan = await world.current("last_replan")
    assert replan.fields["triggers"] == ("trig-1", "trig-4") and held["trig-1"].cites == (replan.envelope.id,)
    assert (held["trig-1"].envelope.by, held["trig-1"].envelope.actor, held["trig-1"].fields["text"]) == (
        "engine", "code", "toy trigger 1")
    count = len(world.values())
    world.clock.day(1)
    later = await world.write("review", item("set", attribute="last_replan", fields={
        "mode": "review", "triggers": ["trig-1", "trig-2"]}), run=world.run("t-4", days=1))
    assert texts.triggers_taken(("trig-2",)) in later.text and len(world.values()) == count + 2     # taken once


async def test_a_revision_says_its_lines_are_offered_again_and_a_first_plan_does_not(world):
    first = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True,
                                                outline=[{"drill": "stand"}, {"drill": "hop"}]))
    assert "offered again" not in first.text
    second = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True,
                                                 outline=[{"drill": "hop"}], why="correction: one line is left"),
                               run=world.run("t-2"))
    assert "next line u1:l1" in second.text and "is offered again" in second.text
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l1", "plan": "plan-2", "version": 2, "attempt": 1}


async def test_not_shown_keeps_the_level_last_known_and_says_nothing_showed_it_now(world):
    """The level and its standing are two things: a check or a new intake that saw nothing of a skill leaves the last
    level where it was, unsure again, and a level given with it is the one kept."""
    await _bound_for(world, "intake")
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}))
    await world.write("intake", item("set", attribute="bound_for", value="goals", why="Correction: intake is done"))
    await world.write("sitting", item("set", attribute="bound_for", value="intake"), run=world.run("t-2", days=40))
    said = await world.write("intake", item("set", attribute="toy:level", standing="not_shown"),
                             run=world.run("t-3", days=41))
    assert not said.failed, said.text
    level = await world.current("toy:level")
    assert (level.standing, dict(level.fields), level.epoch) == ("not_shown", {"grade": 2}, "epoch-2")
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 1}, standing="not_shown",
                                     why="Correction: the grade was read wrong"), run=world.run("t-4", days=41))
    level = await world.current("toy:level")
    assert (level.standing, dict(level.fields)) == ("not_shown", {"grade": 1})


async def test_an_open_pause_is_ended_by_its_resumes_on_from_the_day_after_it_began(world):
    """What the tool's description and the refusals tell the coach to send (§5.3.1): today's date, and tomorrow's on the
    pause's own first day."""
    begun = {"start": "2027-03-08", "break_kind": "toy:travel", "practice": "none", "contact": "unsaid"}
    await world.write("intake", item("add", attribute="pauses", fields=begun))
    correction = "Correction: they said they are back"
    today = await world.write("intake", item("set", correction, attribute="pauses", key="brk-1",
                                             fields={"resumes_on": "2027-03-08"}), run=world.run("t-2"))
    assert today.failed and "a pause that began today ends tomorrow at the earliest" in today.text
    tomorrow = await world.write("intake", item("set", correction, attribute="pauses", key="brk-1",
                                                fields={"resumes_on": "2027-03-09"}), run=world.run("t-3"))
    assert not tomorrow.failed, tomorrow.text
    later = {**begun, "start": "2027-03-10"}
    await world.write("intake", item("add", attribute="pauses", fields=later), run=world.run("t-4", days=2))
    back = await world.write("intake", item("set", attribute="pauses", key="brk-2", fields={"resumes_on": "2027-03-13"}),
                             run=world.run("t-5", days=5))
    assert not back.failed, back.text
    for text in (texts.PAUSE_ENDS_BY_DAY, texts.PARAMS["fields"]):
        assert "resumes_on" in text and "tomorrow's on the day the pause itself began" in text
        assert "a stopped programme is opened again this way too" in text


async def test_a_stopped_programme_is_opened_again_by_the_resumes_on_of_its_end(world):
    """What the tool's description and the summary's line tell the coach to send, through the real write (§5.3.1)."""
    end = {"start": "2027-03-08", "break_kind": "ordinary", "practice": "none", "contact": "do_not_write",
           "span_kind": "end"}
    await world.write("finish", item("add", attribute="pauses", fields=end))
    kinds = registered_break_kinds(toy.descriptor().vocabulary)
    stopped = spans_of([await world.current("pauses", "brk-1")], kinds)
    assert programme_status(stopped, DAY + timedelta(days=30)) is ProgrammeStatus.STOPPED
    back = await world.write("return_entry", item("set", attribute="pauses", key="brk-1",
                                                  fields={"resumes_on": "2027-04-07"}), run=world.run("t-2", days=30))
    assert not back.failed, back.text
    opened = spans_of([await world.current("pauses", "brk-1")], kinds)
    assert programme_status(opened, DAY + timedelta(days=30)) is ProgrammeStatus.ACTIVE
    assert programme_status(opened, DAY + timedelta(days=29)) is ProgrammeStatus.STOPPED
    for text in (texts.PAUSE_ENDS_BY_DAY, texts.PARAMS["fields"]):
        assert "a stopped programme is opened again this way too" in text


async def test_a_pause_reads_again_when_a_sitting_opens_after_its_read(world, monkeypatch):
    read, opened = world.store.open_sittings, sitting(1, on=DAY)

    async def nothing_yet(user_id, slug):
        page = await read(user_id, slug)
        if not world.raw("coaching_sittings"):
            await world.kit.open(opened)
        return page

    monkeypatch.setattr(world.store, "open_sittings", nothing_yet)
    answer = await world.write("start", item("add", attribute="pauses", fields=SPAN_TODAY))
    assert not answer.failed and opened.envelope.id in answer.text and len(world.values()) == 1
    assert world.raw("coaching_sittings")[opened.envelope.id]["closed_by"] == "pause"


async def test_a_pause_whose_open_sittings_change_under_every_read_is_answered_send_again(world, monkeypatch):
    from src.domain.coaching.store_calls import Page
    await world.kit.open(sitting(1, on=DAY))

    async def never(user_id, slug):
        return Page(())

    monkeypatch.setattr(world.store, "open_sittings", never)
    answer = await world.write("start", item("add", attribute="pauses", fields=SPAN_TODAY))
    assert answer.failed and texts.SITTING_CHANGED in answer.text and world.values() == {}
    later = await world.write("start", item("add", attribute="pauses", fields={**SPAN_TODAY, "start": "2027-03-10"}),
                              run=world.run("t-2"))
    assert not later.failed                                     # a pause of a later day closes no sitting


async def test_a_new_attempt_stamps_its_pointer_and_offers_nothing_again(world):
    outline = [{"drill": "stand"}, {"drill": "hop"}]
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True, outline=outline))
    ended = await world.write("unit_end", item("set", attribute="unit_result", fields={
        "result": "not_met", "part": "hold"}), run=world.run("t-2"))
    assert not ended.failed, ended.text
    world.clock.day(1)
    again = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True, outline=outline,
                                                why="once more"), run=world.run("t-3", days=1))
    assert "attempt 2" in again.text and "offered again" not in again.text
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l1", "plan": "plan-2", "version": 2, "attempt": 2}


async def test_a_pause_is_not_held_up_by_a_sitting_of_a_box_with_no_rule(world):
    opened = await world.kit.open(sitting(1, on=DAY, box=toy.CHECKIN))
    answer = await world.write("start", item("add", attribute="pauses", fields=SPAN_TODAY))
    assert not answer.failed, answer.text
    assert world.raw("coaching_sittings")[opened.envelope.id]["outcome"] == "partial"


async def test_an_entry_is_ended_in_the_turn_that_changed_it_too(world):
    await world.write("start", item("add", attribute="how_coached", fields={"text": "toy wish one"}))
    fields, run = {"text": "toy wish two"}, world.run("t-2")
    both = await world.write("start", item("set", attribute="how_coached", key="wish-1", fields=fields,
                                           why="correction: in their words"),
                             item("set", attribute="how_coached", key="wish-1", fields={**fields, "status": "ended"},
                                  why="correction: they took it back"), run=run)
    assert not both.failed, both.text
    held = await world.current("how_coached", "wish-1")
    assert (held.status, held.fields["text"]) == ("ended", "toy wish two")


# ----------------------------------------------------------------------------- what an answer says to send instead


@pytest.mark.parametrize("record, told", [
    (item("add", attribute="situations", fields={"what": "a toy fair"}),
     "field 'what' is not declared; situations takes the fields text, date, outcome"),
    (item("add", attribute="requests", fields={"what": "more hops"}),
     "field 'what' is not declared; requests takes the field text"),
    (item("set", attribute="pauses", key="brk-1", fields={"until": "2027-03-20"}),
     "pauses takes the fields start, resumes_on, break_kind, practice, contact, span_kind"),          # code's own left out
    (item("observe", kind="toy:swing", fields={"arm": "left"}), "toy:swing takes the fields side, reps"),
    (item("set", attribute="kit", fields={"item": "x"}), "no attribute 'kit'; name it as it is stored: toy:kit"),
    (item("set", attribute="learning:level", fields={"grade": 1}), "name it as it is stored: toy:level"),
    (item("set", attribute="situation", fields={"text": "x"}), "the closest the programme declares are situations, "),
    (item("set", attribute="toy:check_result"), "toy:check_result takes the field result"),
    (item("observe", kind="toy:remark", fields={"text": "x"}), "it takes turn_quote; send it with a quote of their words"),
])
async def test_a_refusal_names_what_the_write_takes(world, record, told):
    answer = await world.write("intake", record)
    assert answer.failed and told in answer.text, answer.text
    assert world.values() == {} and world.raw("coaching_evidence") == {}


async def test_a_kind_whose_sources_hang_on_no_field_is_refused_for_its_source_alone(world):
    answer = await world.write("intake", item("observe", kind="toy:remark", fields={"text": "x"}))
    assert answer.failed and "it takes turn_quote" in answer.text and "depends on it" not in answer.text, answer.text


async def test_a_quote_for_a_kind_kept_whole_is_left_out_and_said_and_the_rest_is_written(world):
    answer = await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 12}, note="toy remark",
                                              quote="came quickly"))
    assert not answer.failed, answer.text
    assert "toy:drill written as ev-1; the quote is left out: toy:drill is kept with the words of the whole turn" in answer.text
    kept = world.raw("coaching_evidence")["ev-1"]
    assert (kept["source"]["kind"], kept["answer_text"], kept["note"]) == ("turn", TURN_TEXT, "toy remark")


async def test_a_reference_to_an_item_the_call_refused_is_said_in_the_answer(world):
    lost = item("observe", kind="toy:drill", as_="seen", fields={"reps": "a dozen"})
    answer = await world.write(
        "intake", lost, item("set", attribute="toy:level", fields={"grade": 2}, cites=["$seen"]),
        item("note", topic="footing", text="toy note", about=["$seen", "$never"]))
    level, note = lines(answer)[1:]
    assert answer.refused == 1 and list(world.values()) == ["val-1"]
    assert "the item labelled $seen was refused; once that record is written, set this again naming it" in level
    assert "the item labelled $seen was refused and no earlier item of this call has the label $never" in note
    assert "set this again" not in note                       # a second note would stand beside the first
    again = await world.write("intake", item("observe", kind="toy:drill", as_="seen", fields={"reps": 12}), item(
        "set", attribute="toy:level", fields={"grade": 2}, cites=["$seen"], why="correction: it rests on this drill"))
    assert not again.failed and "points at no record" not in again.text, again.text
    assert tuple((await world.current("toy:level")).cites) == ("ev-1",)


async def test_a_later_evening_of_an_intake_that_saw_nothing_leaves_what_an_earlier_one_found(world):
    await _bound_for(world, "intake")
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}))
    said = await world.write("intake", item("set", attribute="toy:level", standing="not_shown"),
                             run=world.run("t-2", days=1))
    assert not said.failed and texts.STANDING_WEAKER in said.text
    level = await world.current("toy:level")
    assert (level.standing, dict(level.fields), level.epoch) == ("provisional", {"grade": 2}, "epoch-1")
