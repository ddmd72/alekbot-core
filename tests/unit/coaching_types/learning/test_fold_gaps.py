"""What a course's record holds wrong or unfinished, as the fold is told of it, and what it may put right
(`fold_gaps.py`, `fold_amends.py`; COACHING_PLATFORM_RFC §5.7). Every value is a marker."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.domain.coaching.api import FoldItem, FoldTurn, FoldWrite, Gap
from src.domain.coaching.names import PartStands
from src.domain.coaching.sitting_plan import PlanPart, SittingPlan
from src.domain.coaching.sitting_state import PartState, SittingState
from src.domain.coaching_types.learning.fold_amends import amended
from src.domain.coaching_types.learning.fold_gaps import GAPS_SHOWN, Shelf, amend_text, each_slip_once, lacks
from src.domain.coaching_types.learning.fold_writes import ALREADY, Observation, Refusal
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from tests.support.coaching_store_kit import at, value
from tests.support.fold_talk_kit import evidence, talk
from tests.support.learning_kit import DAY, facts, lesson


def _entry(id_, half, text, retired=""):
    return SimpleNamespace(id=id_, half=half, text=text, retired=retired, part="")


THINGS = CourseThings((SimpleNamespace(
    code="toy", items=(_entry("T1", "A1", "toy form one"), _entry("T2", "A1", "toy gone", "gone"), _entry("T3", "A1+", "long " * 60),
                       _entry("T4", "B1", "toy form four")),
    lists=(_entry("OR1", None, "toy spelling"), _entry("ZZ1", None, "toy sound")),
    errors=(SimpleNamespace(id="TX1", item="T1", retired=""),), can_dos=(), checks=()),))
BEFORE = DAY - timedelta(days=1)
LANGUAGE = value("v1", "learning:language", {"value": "toy"})


def _e(id_, kind="error", words="toy words", on=DAY, minute=0, note="", file="", **fields):
    made = evidence(id_, kind, words, **fields)
    source = replace(made.source, kind="file_quote", file=file, turn_ids=()) if file else made.source
    return replace(made, envelope=replace(made.envelope, at=at(on, minute), on=on), note=note, source=source)


def _talk(*held, **over):
    return replace(talk(("toy uno", "Good."), **over), evidence=tuple(held))


def _label(mark, on=BEFORE, key="T1:writing", id_="v9", **fields):
    return value(id_, "learning:item_label", {"value": mark, **fields}, on=on, key=key)


def _left(key):
    return value("v8", "learning:gap_answer", {"value": "not_sure"}, key=key)


def _names(of, shelf=Shelf()):
    return [(lack.gap.kind, lack.gap.id) for lack in lacks(of, THINGS, shelf)]


# ----------------------------------------------------------------------------- the gaps


def test_a_mistake_of_any_day_without_an_id_is_a_gap_the_newest_first_with_its_words_and_note():
    of = _talk(_e("ev-1", on=BEFORE - timedelta(days=40), words="toy old", file="calls/toy.md", note="toy note"),
               _e("ev-2", item="T1"), _e("ev-3", mistake="TX1"), _e("ev-4", kind="verdict", item="T1", verdict="right"), _e("ev-5"))
    assert _names(of) == [("mistake", "ev-5"), ("mistake", "ev-1")]
    said = amend_text(of, THINGS, Shelf())
    assert "GAPS, 2." in said and "2. a mistake without an id · ev-1 · " in said
    assert 'in a call · "toy old" · note: "toy note"' in said


def test_a_label_that_calls_known_what_was_missed_later_is_a_gap_and_another_miss_asks_anew():
    known = Shelf((_label("known_use"), _label("shaky", key="T3:writing", id_="v7")))
    missed = _e("ev-2", kind="verdict", item="T1", skill="writing", verdict="wrong", minute=5)
    earlier = _e("ev-0", item="T1", skill="writing", on=BEFORE - timedelta(days=1))
    other = _e("ev-3", item="T1", skill="speaking")
    assert _names(_talk(earlier, other), known) == []
    of = _talk(earlier, missed)
    assert _names(of, known) == [("label", "T1:writing")]
    assert "called known_use since" in amend_text(of, THINGS, known)
    left = replace(known, answers=(_left("T1:writing:ev-2"),))
    assert _names(of, left) == []
    again = _talk(missed, _e("ev-9", mistake="TX1", skill="writing", minute=9))
    assert _names(again, left) == [("label", "T1:writing")]


def _held(on, parts, items, stands=PartStands.FINISHED):
    return replace(lesson(on), plan=SittingPlan(why="toy", at=at(on), parts=tuple(PlanPart(id=p, name="toy", text="toy", ids=items) for p in parts)),
                   state=SittingState(parts=tuple(PartState(p, stands) for p in parts)))


def _with(of, *lessons):
    return replace(of, facts=replace(facts(LANGUAGE, sittings=lessons), standing=of.facts.standing))


def test_an_item_of_a_finished_part_without_an_answer_of_that_day_is_a_gap():
    old, last = _held(BEFORE - timedelta(days=3), ("1",), ("T3",)), _held(BEFORE, ("1",), ("T4", "W1"))
    of = _with(_talk(_e("ev-1", mistake="TX1")), _held(DAY, ("1", "2"), ("T1", "T3")), last, old)
    assert _names(of) == [("answer", f"{DAY}:T3"), ("answer", f"{BEFORE}:T4")]
    assert lacks(of, THINGS, Shelf())[0].gap == Gap(f"{DAY}:T3", "answer", about="T3")
    assert _names(_with(of, _held(DAY, ("1",), ("T1", "T3"), PartStands.IN_WORK), lesson(BEFORE))) == []


def test_no_more_are_named_at_once_than_can_be_answered_and_the_rest_are_counted():
    of = _talk(*(_e(f"ev-{n}") for n in range(GAPS_SHOWN + 3)))
    assert len(_names(of)) == GAPS_SHOWN and "3 older ones" in amend_text(of, THINGS, Shelf())


def test_the_block_holds_the_answers_of_the_days_the_labels_and_the_items_up_to_the_level():
    of = _talk(_e("ev-1", kind="verdict", item="T1", skill="writing", verdict="right", words="toy uno"), _e("ev-0", item="T3", on=BEFORE))
    said = amend_text(of, THINGS, Shelf((_label("shaky"),)))
    assert "GAPS: code counts none." in said
    assert "- ev-1 · right · T1 · writing · " in said and "ev-0" not in said and "T1:writing shaky since" in said
    assert "T1 toy form one" in said and "OR1 toy spelling" in said
    assert all(gone not in said for gone in ("T2 ", "T4 ", "ZZ1"))
    [long] = [line for line in said.splitlines() if line.startswith("T3 ")]
    assert len(long) <= 124
    aimed = replace(of, facts=facts(LANGUAGE, value("v2", "frame", {"value": "B1"})))
    assert "T4 toy form four" in amend_text(aimed, THINGS, Shelf())


def test_a_talk_without_a_word_of_theirs_has_no_block():
    assert amend_text(replace(talk(("", "toy day")), evidence=(_e("ev-1"),)), THINGS, Shelf()) == ""


# ----------------------------------------------------------------------------- what puts it right


def _judged(of, kind, record="", shelf=Shelf(), words="", why="toy reason", **fields):
    write = FoldWrite(1, 0 if record else 1, kind, words, why, fields, record)
    return amended(FoldItem(write, FoldTurn(0, "", at(DAY)), words, DAY, of, None), THINGS, shelf)


HELD = _talk(_e("ev-1"), _e("ev-2", kind="verdict", item="T1", skill="writing", verdict="right"),
             _e("ev-3", kind="sample"), _e("ev-4", item="T1", skill="writing", on=BEFORE),
             _e("ev-5", item="T3", skill="writing"))


@pytest.mark.parametrize("record, fields, into", [
    ("ev-1", {"item": "t1"}, {"item": "T1"}), ("ev-1", {"mistake": "TX1", "item": None}, {"item": None, "mistake": "TX1"}),
    ("ev-2", {"verdict": "Wrong"}, {"verdict": "wrong"}), ("ev-2", {"item": "T3"}, {"item": "T3"}),
    ("ev-77", {"item": "T1"}, {"item": "T1"})])                      # replaced already: the write knows by what
def test_a_correction_changes_what_it_names(record, fields, into):
    assert _judged(HELD, "correct", record, **fields) == Observation(
        {"op": "amend", "record": record, "why": "toy reason", "into": [{"fields": into}]})


@pytest.mark.parametrize("kind, record, fields, why", [
    ("correct", "ev-1", {}, Refusal.FIELDS), ("correct", "ev-1", {"item": 7}, Refusal.FIELDS),
    ("correct", "ev-1", {"item": "T9"}, Refusal.UNKNOWN_ID), ("correct", "ev-1", {"verdict": "right"}, Refusal.FIELDS),
    ("correct", "ev-2", {"verdict": "maybe"}, Refusal.FIELDS), ("correct", "ev-2", {"item": None}, Refusal.FIELDS),
    ("correct", "ev-2", {"mistake": "TX1"}, Refusal.FIELDS), ("correct", "ev-3", {"item": "T1"}, Refusal.NO_ANSWER),
    ("split", "ev-2", {"into": [{"item": "T1"}, {"item": "T3"}]}, Refusal.NO_ANSWER),
    ("split", "ev-1", {"into": [{"item": "T1"}]}, Refusal.FIELDS), ("split", "ev-1", {"into": "toy"}, Refusal.FIELDS),
    ("split", "ev-1", {"into": [{"item": "T1"}, "toy"]}, Refusal.FIELDS),
    ("split", "ev-1", {"into": [{"item": "T1"}, {}]}, Refusal.FIELDS),
    ("split", "ev-1", {"into": [{"item": "T1"}, {"item": "T9"}]}, Refusal.UNKNOWN_ID),
    ("withdraw", "ev-3", {}, Refusal.NO_ANSWER), ("plan", "ev-1", {}, Refusal.KIND), ("verdict", "ev-1", {}, Refusal.KIND),
    ("fact", "ev-1", {"about": "events"}, Refusal.KIND), ("correct", "", {"item": "T1"}, Refusal.KIND)])
def test_what_code_can_know_to_be_wrong_is_refused(kind, record, fields, why):
    assert _judged(HELD, kind, record, **fields) is why


def test_a_mistake_is_split_and_an_answer_withdrawn():
    parts = _judged(HELD, "split", "ev-1", into=[{"item": "T1", "note": " toy  one "}, {"note": "toy two"}])
    assert parts.record["into"] == [{"fields": {"item": "T1", "mistake": None}, "note": "toy one"},
                                    {"fields": {"item": None, "mistake": None}, "note": "toy two"}]
    assert _judged(HELD, "withdraw", "ev-2").record == {"op": "amend", "record": "ev-2", "why": "toy reason", "withdraw": True}


@pytest.mark.parametrize("record, fields, why", [
    ("T9:writing", {"value": "shaky", "cites": ["ev-4"]}, Refusal.UNKNOWN_ID),
    ("T1:toy", {"value": "shaky", "cites": ["ev-4"]}, Refusal.UNKNOWN_ID),
    ("T1:writing", {"value": "assumed", "cites": ["ev-4"]}, Refusal.FIELDS),
    ("T1:writing", {"value": "shaky"}, Refusal.NOT_CITED), ("T1:writing", {"value": "shaky", "cites": ["ev-5"]}, Refusal.NOT_CITED),
    ("T1:writing", {"value": "shaky", "cites": ["ev-4", "ev-5"]}, Refusal.NOT_CITED),
    ("T1:writing", {"value": "known_use", "cites": ["ev-4"]}, Refusal.MISSED_SINCE),
    ("T1:writing", {"value": "shaky", "cites": ["ev-4"], "next_check": DAY.isoformat()}, Refusal.FIELDS),
    ("T1:writing", {"value": "shaky", "cites": ["ev-4"], "next_check": "soon"}, Refusal.FIELDS)])
def test_a_label_is_refused(record, fields, why):
    assert _judged(HELD, "label", record, **fields) is why


def test_a_label_rests_on_answers_and_known_on_a_right_one_no_miss_follows():
    check = (DAY + timedelta(days=7)).isoformat()
    first = _judged(HELD, "label", "t1:Writing", value="known_paper", cites=["ev-2"], next_check=check)
    assert first.record == {"op": "set", "attribute": "learning:item_label", "key": "T1:writing", "why": "toy reason",
                            "fields": {"value": "known_paper", "next_check": check}, "cites": ["ev-2"]}
    lowered = _judged(HELD, "label", "T1:writing", Shelf((_label("known_use"),)), value="shaky", cites=["ev-4"])
    assert lowered.record["why"] == "correction: toy reason" and lowered.record["fields"] == {"value": "shaky"}
    missed = replace(HELD, evidence=(*HELD.evidence, _e("ev-9", mistake="TX1", minute=9, skill="writing")))
    assert _judged(missed, "label", "T1:writing", value="known_paper", cites=["ev-2"]) is Refusal.MISSED_SINCE
    stands = Shelf((_label("known_paper", on=DAY + timedelta(days=1), next_check=check),))
    assert _judged(HELD, "label", "T1:writing", stands, value="known_paper", cites=["ev-2"], next_check=check) is ALREADY


@pytest.mark.parametrize("sent, fields", [
    ({"check": " toy  corner "}, {"value": "in_part", "check": "toy corner"}),
    ({"check": None, "next_check": None}, {"value": "in_part", "check": None, "next_check": None}),
    ({"check": "toy old"}, ALREADY), ({}, ALREADY), ({"check": 7}, Refusal.FIELDS), ({"check": " "}, Refusal.FIELDS)])
def test_a_label_takes_its_check_or_clears_it_and_stands_only_when_all_of_it_is_the_same(sent, fields):
    held = Shelf((_label("in_part", on=DAY + timedelta(days=1), check="toy old", next_check=DAY + timedelta(days=7)),))
    done = _judged(HELD, "label", "T1:writing", held, value="in_part", cites=["ev-2"], **sent)
    assert done is fields if isinstance(fields, Refusal) or fields is ALREADY else done.record["fields"] == fields
    bare = Shelf((_label("in_part", on=DAY + timedelta(days=1)),))
    nothing = _judged(HELD, "label", "T1:writing", bare, value="in_part", cites=["ev-2"], check=None, next_check=None)
    assert nothing is ALREADY


def test_a_gap_is_left_with_a_reason_under_its_own_key_and_not_twice():
    left = _judged(HELD, "leave", "ev-1", answer="no_id_fits")
    assert left.record == {"op": "set", "attribute": "learning:gap_answer", "key": "ev-1", "why": "toy reason", "value": "no_id_fits"}
    assert _judged(HELD, "leave", "ev-1", Shelf(answers=(_left("ev-1"),)), answer="not_sure") is ALREADY
    assert _judged(HELD, "leave", "ev-1", answer="later") is Refusal.FIELDS
    assert _judged(HELD, "leave", "ev-2", Shelf(answers=(_left("ev-22"),)), answer="not_sure") is Refusal.NO_GAP


def test_a_fact_of_their_life_is_their_own_words_and_not_kept_twice():
    of = replace(HELD, facts=facts(LANGUAGE, value("v3", "interests", {"text": "Toy like"}, key="like-1")))
    kept = _judged(of, "fact", words="toy trip", about="events", date="2027-04-01")
    assert kept.record == {"op": "add", "attribute": "events", "fields": {"text": "toy trip", "date": "2027-04-01"}, "why": "toy reason"}
    assert _judged(of, "fact", words="toy like", about="interests") is ALREADY
    for fields in ({"about": "goals"}, {"about": "interests", "date": "2027-04-01"}, {"about": "events", "date": "soon"}):
        assert _judged(of, "fact", words="toy trip", **fields) is Refusal.FIELDS


# ----------------------------------------------------------------------------- what an id given late brings with it


def _named_since(e, minute):
    """`e` as a correction of `minute` left it: its day is the old one."""
    return replace(e, corrected_at=at(DAY, minute))


def test_a_miss_counts_against_a_known_label_from_when_it_got_its_id_whatever_its_day():
    known = Shelf((_label("known_use", on=DAY),))
    old = _e("ev-1", item="T1", skill="writing", on=BEFORE)
    assert _names(_talk(old), known) == []
    of = _talk(_named_since(old, 5), _e("ev-2", item="T1", skill="writing", on=BEFORE))
    assert _names(of, known) == [("label", "T1:writing")]
    assert lacks(of, THINGS, known)[0].key == "T1:writing:ev-1" and "no right answer on record" in amend_text(of, THINGS, known)


def test_a_known_label_that_holds_is_written_again_over_the_miss_it_could_not_count():
    right = _e("ev-3", kind="verdict", item="T1", skill="writing", verdict="right")
    of, known = _talk(_named_since(_e("ev-1", item="T1", skill="writing", on=BEFORE), 5), right), Shelf((_label("known_use", on=DAY),))
    assert f"last right {DAY:%a} {DAY}, ev-3" in amend_text(of, THINGS, known)
    again = _judged(of, "label", "T1:writing", known, value="known_use", cites=["ev-3"])
    assert again.record["fields"] == {"value": "known_use"} and again.record["cites"] == ["ev-3"]
    now = Shelf((replace(known.labels[0], envelope=replace(known.labels[0].envelope, at=at(DAY, 5))),))
    assert _names(of, now) == [] and _judged(of, "label", "T1:writing", now, value="known_use", cites=["ev-3"]) is ALREADY


def test_how_every_known_item_is_held_is_shown_since_an_old_mistake_may_be_any_items():
    said = amend_text(_talk(_e("ev-1")), THINGS, Shelf((_label("known_paper"), _label("shaky", key="T3:writing", id_="v7"))))
    assert "T1:writing known_paper since" in said and "T3:writing" not in said and "ANSWERS ON RECORD" not in said


def test_one_id_may_fill_two_gaps_and_the_text_says_so_where_there_are_two():
    of = _with(_talk(_e("ev-1", on=BEFORE), _e("ev-2")), _held(DAY, ("1",), ("T3",)))
    said = amend_text(of, THINGS, Shelf())
    [worked] = [line for line in said.splitlines() if f"{DAY}:T3" in line]
    assert "of that day without an id: ev-2;" in worked and "ev-1" not in worked and "fills both gaps" in said
    given = replace(of, evidence=(of.evidence[0], _named_since(_e("ev-3", item="T3"), 5)))
    assert _names(given) == [("mistake", "ev-1")]
    alone = amend_text(replace(of, evidence=()), THINGS, Shelf())
    assert "without an id:" not in alone and "fills both gaps" not in alone


def test_a_spelling_rule_goes_with_the_level_that_places_it_and_a_long_line_ends_at_a_word():
    placed = CourseThings((SimpleNamespace(**{**vars(THINGS.packs[0]), "lists": (
        _entry("OR1", None, "toy one"), _entry("OR1", "A1+", "x"), _entry("OR2", None, "toy two"), _entry("OR2", "B1", "x"))}),))
    said = amend_text(_talk(), placed, Shelf())
    assert "OR1 toy one" in said and "OR2" not in said
    [long] = [line for line in said.splitlines() if line.startswith("T3 ")]
    assert long.endswith("long \u2026")


def test_the_items_go_to_the_level_of_the_highest_one_on_record_while_no_level_is_placed():
    b1 = CourseThings((SimpleNamespace(**{**vars(THINGS.packs[0]), "items": (*THINGS.packs[0].items, _entry("T5", "A2+", "toy form five")),
                                          "errors": (SimpleNamespace(id="TX4", item="T4", retired=""),)}),))
    assert "T5 " not in amend_text(_talk(_e("ev-1", item="T1")), b1, Shelf())
    half = amend_text(_talk(_e("ev-1", item="T5", on=BEFORE - timedelta(days=40)), _e("ev-2", item="T1")), b1, Shelf())
    assert "UP TO A2," in half and "T5 toy form five" in half and "T4 " not in half
    for on_record in ({"item": "T4"}, {"mistake": "TX4"}):
        assert "T4 toy form four" in amend_text(_talk(_e("ev-1", **on_record)), b1, Shelf())
    unknown = amend_text(_talk(_e("ev-1", item="Z9")), b1, Shelf())
    assert "UP TO A1," in unknown


# ----------------------------------------------------------------------------- speaking


def _in_call(id_, words, span, minute=0, kind="verdict", **fields):
    e = _e(id_, kind, words, minute=minute, file="calls/toy.md", **{"skill": "speaking", **fields})
    return replace(e, source=replace(e.source, span=span))


@pytest.mark.parametrize("slip, seen", [
    (dict(words="toy long words", span=(0, 14), item="T1"), 1), (dict(words="toy long words", span=(0, 14), mistake="TX1"), 1),
    (dict(words="toy long words", span=(0, 14), item="T4"), 2), (dict(words="toy long", span=(20, 28), item="T1"), 2),
    (dict(words="toy long", span=(0, 8)), 2)])
def test_a_slip_the_review_writes_over_words_the_reading_called_wrong_is_the_same_miss(slip, seen):
    read = _in_call("ev-1", "toy long", (0, 8), item="T1", verdict="wrong")
    review = _in_call("ev-2", slip.pop("words"), slip.pop("span"), 5, "error", **slip)
    assert len(each_slip_once((review, read), {"TX1": "T1"})) == seen
    assert len(each_slip_once((replace(read, source=replace(read.source, file=None)),
                               replace(review, source=replace(review.source, file=None))), {"TX1": "T1"})) == 2     # in the chat each counts


@pytest.mark.parametrize("key, taken", [("T1:speaking", True), ("T1:writing", False), ("T1:listening", False)])
def test_said_right_is_a_label_of_speaking_alone(key, taken):
    skill = key.partition(":")[2]
    of = _talk(_e("ev-1", "verdict", item="T1", verdict="right", skill=skill))
    write = FoldWrite(1, 0, "label", "", "toy", {"value": "said_right", "cites": ["ev-1"]}, record=key)
    done = amended(FoldItem(write, FoldTurn(0, "", at(DAY)), "", DAY, of, None), THINGS, Shelf())
    assert isinstance(done, Observation) if taken else done is Refusal.FIELDS
