"""The sheet of a lesson's call (`lesson_sheet.py`): what a coach may send and what is said of one that does not hold, its
stored form, what Lelik is given of it, which one waits, and how it travels with a call (`kept_call.py`,
`tutor_lesson_opening.py`). Every value is invented."""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.kept_call import (CallTask, learner_lines, opened_from, opened_of, opened_record,
                                                          task_of, with_sheet, with_task)
from src.domain.coaching_types.learning.lesson_ops import LessonCall, parse_lesson
from src.domain.coaching_types.learning.lesson_sheet import (CallStands, HeldCall, LookFor, OpenedSheet, Sheet, Teach, Waiting,
                                                             call_of, left_open, parse_sheet, sheet_block, sheet_of,
                                                             sheet_schema, sheet_text, sheet_waiting)
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_call_review_texts import with_must_say
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from src.domain.voice_pace import VoicePace
from tests.support.coaching_store_kit import sitting

KNOWN = ("W41", "W42", "CD118", "CHK2", "G07")
RAW = {"call_gives": "Alex asks for the exchange with nobody helping.",
       "situation": "You are the woman at the key counter of the toy ironmonger.",
       "settled": "day and hour are agreed",
       "look_for": [{"id": "W41", "moment": "you see nothing wrong and ask what the matter is"},
                    {"id": "cd118", "moment": "the whole scene"}],
       "teach": [{"point": "ya pagué, the weight on the end", "model": "Ya pagué. Ayer pagué.", "cue": "land on the last bit"}],
       "by_ear": "Hoy no, la máquina está rota.", "manner": "short sentences", "pace": "slow"}
SHEET = Sheet(RAW["call_gives"], RAW["situation"], RAW["settled"],
              (LookFor("W41", RAW["look_for"][0]["moment"]), LookFor("CD118", "the whole scene")),
              (Teach("ya pagué, the weight on the end", "Ya pagué. Ayer pagué.", "land on the last bit"),),
              RAW["by_ear"], "short sentences", VoicePace.SLOW)
BARE = {k: RAW[k] for k in ("call_gives", "situation", "settled", "look_for")}
LINE = SittingLine("pln-3", 2, "u1", 1, "u1:l3")
KEY = "2027-03-08:learning:lesson:1"
OPENED = OpenedSheet(KEY, LINE, SHEET)


# ----------------------------------------------------------------------------- what the coach sends


def test_a_whole_sheet_reads_and_takes_an_id_in_any_case():
    assert parse_sheet(RAW, KNOWN) == SHEET
    assert (SHEET.words, SHEET.checks, SHEET.measure) == (("W41",), (), None)


def test_what_a_sheet_may_lack_it_lacks():
    bare = parse_sheet({**BARE, "teach": [], "by_ear": "", "pace": None}, KNOWN)
    assert (bare.teach, bare.by_ear, bare.manner, bare.pace) == ((), "", "", None)


@pytest.mark.parametrize("change, said", [
    ({"call_gives": " "}, "it has no call_gives"),
    ({"situation": None}, "it has no situation"),
    ({"settled": ""}, "it has no settled"),
    ({"situation": "s" * 2001}, "situation has 2001 characters and may have 2000"),
    ({"call_gives": "s" * 301}, "call_gives has 301 characters and may have 300"),
    ({"settled": "s" * 301}, "settled has 301 characters and may have 300"),
    ({"by_ear": "s" * 401}, "by_ear has 401 characters and may have 400"),
    ({"manner": "s" * 301}, "manner has 301 characters and may have 300"),
    ({"look_for": []}, "look_for names at least one thing to hear"),
    ({"look_for": ["W41"]}, "look_for 1 is an object with id and moment"),
    ({"look_for": [{"id": "W99", "moment": "m"}]}, "look_for 1 names 'W99', which is no id"),
    ({"look_for": [{"moment": "m"}]}, "look_for 1 names nothing by its id"),
    ({"look_for": [{"id": "W41"}]}, "look_for 1 has no moment"),
    ({"look_for": [{"id": "W41", "moment": "m" * 301}]}, "the moment of look_for 1 has 301 characters and may have 300"),
    ({"look_for": [{"id": "W41", "moment": "m"}, {"id": "w41", "moment": "n"}]}, "W41 stands in look_for twice"),
    ({"look_for": [{"id": "W41", "moment": "m"}] * 7}, "look_for has 7 entries and may have 6"),
    ({"teach": [{"point": "p"}]}, "teach 1 has no model, no cue"),
    ({"teach": ["p"]}, "teach 1 has no point, no model, no cue"),
    ({"teach": [{"point": "p" * 301, "model": "m", "cue": "c"}]}, "the point of teach 1 has 301 characters and may have 300"),
    ({"teach": RAW["teach"] * 3}, "teach has 3 entries and may have 2"),
    ({"pace": "gently"}, "pace is one of very_slow, slow, unhurried, natural"),
    ({"look_for": [{"id": "CHK2", "moment": "m"}]}, "measures and teaches nothing, so it has no teach"),
    ({"title": "x"}, "a sheet has no field 'title'"),
])
def test_a_sheet_that_does_not_hold_is_refused_with_the_reason_and_never_cut(change, said):
    refused = parse_sheet({**RAW, **change}, KNOWN)
    assert isinstance(refused, str) and said in refused


def test_all_that_is_wrong_is_said_at_once():
    refused = parse_sheet({**RAW, "settled": "", "pace": "gently", "look_for": []}, KNOWN)
    assert refused == ("it has no settled; look_for names at least one thing to hear; "
                       "pace is one of very_slow, slow, unhurried, natural")
    assert parse_sheet("ring them", KNOWN) == ("a call's sheet is an object with call_gives, situation, settled and look_for")


@pytest.mark.parametrize("change, said", [
    ({"situation": {"who": "w"}}, "situation is a text"),
    ({"settled": ["when the ticket is bought"]}, "settled is a text"),
    ({"look_for": [{"id": 41, "moment": "m"}]}, "the id of look_for 1 is a text"),
    ({"look_for": [{"id": "W41", "moment": ["m"]}]}, "the moment of look_for 1 is a text"),
    ({"look_for": [{"id": "W41", "moment": "m" * 301}]}, "the moment of look_for 1 has 301 characters and may have 300"),
    ({"situation": "s" * 2001}, "situation has 2001 characters and may have 2000"),
    ({"teach": [{"point": "p", "model": ["m"], "cue": "c"}]}, "the model of teach 1 is a text"),
])
def test_a_part_refused_by_its_form_is_told_as_that_alone_and_not_as_missing_too(change, said):
    assert parse_sheet({**RAW, **change}, KNOWN) == said


def test_a_sheet_that_looks_for_a_check_task_measures():
    sheet = parse_sheet({**BARE, "look_for": [{"id": "CHK2", "moment": "at the start"}, *RAW["look_for"]]}, KNOWN)
    assert (sheet.checks, sheet.measure) == (("CHK2",), Measure.CHECK)


def test_the_tool_offers_what_the_parse_takes_and_says_every_limit():
    schema = sheet_schema()
    fields = schema["properties"]
    assert set(fields) == set(RAW) and schema["required"] == ["call_gives", "situation", "settled", "look_for"]
    for name, limit in (("call_gives", 300), ("situation", 2000), ("settled", 300), ("by_ear", 400), ("manner", 300)):
        assert f"At most {limit} characters." in fields[name]["description"]
    assert fields["pace"]["enum"] == ["very_slow", "slow", "unhurried", "natural"]
    assert "1 to 6 things" in fields["look_for"]["description"] and "at most 2;" in fields["teach"]["description"]
    for name in ("look_for", "teach"):
        assert set(fields[name]["items"]["properties"]) == set(RAW[name][0])


def test_the_op_hands_the_sheet_on_as_it_came_and_an_empty_one_is_none():
    day = date(2027, 3, 8)
    assert parse_lesson({"action": "open", "call_sheet": RAW}, day).sheet == RAW
    assert parse_lesson({"action": "close", "call_sheet": {"situation": "", "look_for": []}}, day).sheet is None
    wrong = parse_lesson({"action": "open", "call_sheet": "ring them"}, day)
    assert isinstance(wrong, LessonCall) and "a sheet has no field 'call_sheet'" in parse_sheet(wrong.sheet, KNOWN)


# ----------------------------------------------------------------------------- the stored form, and what is read of it


@pytest.mark.parametrize("sheet", [SHEET, parse_sheet(BARE, KNOWN)], ids=["whole", "bare"])
def test_a_stored_sheet_reads_back_whole(sheet):
    assert sheet_of(sheet_text(sheet)) == sheet


def test_a_sheet_stored_under_other_limits_or_with_a_part_added_since_still_reads():
    long = replace(SHEET, situation="s" * 9000, look_for=(LookFor("W999", "m"),))
    assert sheet_of(sheet_text(long)) == long
    assert sheet_of(sheet_text(SHEET)[:-1] + ', "later": "x"}') == SHEET


@pytest.mark.parametrize("text", [None, "", "ring them", "[]", "3", "{}", '{"call_gives": "a", "situation": "b", "settled": "c"}',
                                  '{"call_gives": 1, "situation": "b", "settled": "c", "look_for": [{"id": "W1", "moment": "m"}]}',
                                  '{"call_gives": "a", "situation": "b", "settled": "c", "look_for": []}',
                                  '{"call_gives": "a", "situation": "b", "settled": "c", "look_for": ["W1"]}'])
def test_any_other_text_is_no_sheet(text):
    assert sheet_of(text) is None


def test_lelik_is_given_the_phrase_and_no_part_that_is_not_there():
    named = {"W41": "no gira"}
    whole = sheet_block(SHEET, named)
    assert "- no gira: you see nothing wrong and ask what the matter is\n- CD118: the whole scene" in whole
    assert "The model: Ya pagué. Ayer pagué. The cue: land on the last bit" in whole
    assert whole.endswith("said word for word: Hoy no, la máquina está rota.") and "short sentences" not in whole
    bare = sheet_block(parse_sheet(BARE, KNOWN), named)
    assert whole.startswith(bare) and "teach" not in bare.lower() and "by ear" not in bare


def test_what_a_sheet_left_open_is_what_nothing_answered():
    assert left_open(SHEET, ()) == ("W41", "CD118") and left_open(SHEET, {"CD118", "G07"}) == ("W41",)


# ----------------------------------------------------------------------------- which one waits


DAY = date(2027, 3, 8)


def _lesson(days=0, seq=1, call="owed", sheet=SHEET, line=LINE):
    held = sitting(seq, DAY + timedelta(days=days), "learning:lesson")
    record = {**({"call_sheet": sheet_text(sheet)} if sheet is not None else {}), **({"call": call} if call else {})}
    return replace(held, line=line, record=record)


def _held(stands, lesson=KEY, on=DAY, until=None):
    return HeldCall(lesson, stands, on, until)


@pytest.mark.parametrize("call, held, of_lesson", [
    ("owed", (), True),
    ("owed", (CallStands.UNSENT,), True),
    ("owed", (CallStands.GIVEN_UP,), True),
    ("owed", (CallStands.SENT,), False),
    ("owed", (CallStands.UNREAD,), False),
    ("owed", (CallStands.SENT, CallStands.UNSENT), False),
    ("in", (), False),
])
def test_the_sheet_of_the_latest_lesson_waits_and_is_the_lessons_while_its_call_is_owed(call, held, of_lesson):
    calls = [_held(stands) for stands in held]
    assert sheet_waiting([_lesson(call=call)], calls) == Waiting(OPENED, of_lesson)


def test_a_new_lessons_sheet_takes_the_place_of_the_one_before_and_a_lesson_with_none_does_not():
    newer = replace(SHEET, settled="the key is fetched")
    lessons = [_lesson(), _lesson(days=1, sheet=newer), _lesson(days=2, sheet=None), _lesson(days=3, line="trial")]
    waits = sheet_waiting(lessons, [_held(CallStands.SENT)])                    # the call sent is the older lesson's
    assert (waits.opened.lesson, waits.opened.sheet, waits.of_lesson) == ("2027-03-09:learning:lesson:1", newer, True)
    assert sheet_waiting([_lesson(sheet=None)], ()) is None and sheet_waiting((), ()) is None
    twice = [_lesson(seq=2, sheet=newer), _lesson()]
    assert sheet_waiting(twice, ()).opened.lesson == "2027-03-08:learning:lesson:2"


def test_how_a_lessons_call_stands_is_its_own_and_one_on_its_way_comes_first():
    sent, unsent, other = _held(CallStands.SENT), _held(CallStands.UNSENT, until=DAY), _held(CallStands.SENT, "else")
    assert call_of([sent, unsent, other], KEY) == sent and call_of([unsent, other], KEY) == unsent
    assert call_of([other], KEY) is None


# ----------------------------------------------------------------------------- it travels with the call


def _file(*entries):
    start = datetime(2027, 3, 8, 21, 10, tzinfo=timezone.utc)
    return render_call_text_file("Toy call", start, 60, "", [CallTextEntry(*e) for e in entries])


def test_a_kept_file_gives_the_sheet_back_beside_the_other_parts():
    said, words = _file(("no gira", "¿Qué pasa?")), (MustSayWord("W1", "toy word"),)
    task = CallTask("Toy task", LINE)
    for text in (with_sheet(said, OPENED), with_must_say(with_sheet(said, OPENED), words),
                 with_must_say(with_task(with_sheet(said, OPENED), task), words)):
        assert opened_of(text) == OPENED and learner_lines(text) == "no gira"
    assert task_of(with_must_say(with_task(with_sheet(said, OPENED), task), words)) == task
    assert task_of(with_must_say(with_sheet(said, OPENED), words)) is None


def test_a_file_without_a_sheet_is_as_it_was_and_names_none():
    said = _file(("no gira", "¿Qué pasa?"))
    assert with_sheet(said, None) == said
    assert opened_of(said) is None and opened_of(with_must_say(with_task(said, CallTask("Toy task", LINE)), ())) is None
    broken = with_sheet(said, OPENED).replace('"look_for"', '"look"')
    assert opened_of(broken) is None


@pytest.mark.parametrize("change", [{"lesson": ""}, {"lesson": None}, {"of": "u1:l3"}, {"sheet": "{}"}])
def test_an_opened_sheet_of_any_other_shape_is_none(change):
    held = opened_record(OPENED)
    assert opened_from(held) == OPENED and opened_from({**held, **change}) is None and opened_from("x") is None


def test_an_opening_carries_the_sheet_beside_what_an_older_revision_reads():
    opening = LessonOpening("toy-course", (), sheet=OPENED)
    held = opening.to_record()
    assert LessonOpening.from_record(held) == opening
    assert {k: v for k, v in held.items() if k != "sheet"} == LessonOpening("toy-course", ()).to_record()
    assert LessonOpening.from_record({**held, "sheet": {"lesson": KEY}}) is None
