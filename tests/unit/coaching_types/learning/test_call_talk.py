"""How Lelik talks in a call of a course (COACHING_PLATFORM_RFC §5.6.2; `call_talk.py`): the coach writes it beside the
line's `call`, code fills in what is missing, and the block and the feed carry it. Every value is invented."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import learning_call_course, learning_feed
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching_types.learning.call_course import CallCourse, call_course
from src.domain.coaching_types.learning.call_measure import MEASURE_FRAMING, Measure
from src.domain.coaching_types.learning.call_talk import (CALL_MAX, LEVEL_PACE, PACES, STAGE_TALK, TALK_MAX,
                                                          UNKNOWN_STAGE_TALK, CallTalk, call_talk, level_pace)
from src.domain.coaching_types.learning.kept_call import TASK_MAX
from src.domain.coaching_types.learning.tutor_call_block import (COURSE_BLOCK_FRAMING, COURSE_MEASURE_FRAMING,
                                                                 TUTOR_BLOCK_FRAMING, LessonLists, render_course_block)
from src.domain.voice_mode import VoiceMode
from src.domain.voice_pace import VoicePace
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_call_course import _at
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY, TEXTS, course  # noqa: F401
from tests.unit.coaching_types.learning.test_tutor_call_service import OPEN, _course_service

PLAN = LEARNING.vocabulary.plan_fields
FIELDS = {spec.name: spec for spec in PLAN.line_fields}
STAGES = next(a for a in LEARNING.attributes if a.key == "learning:stage").fields[0].values
LEVELS = LEARNING.vocabulary.attribute("learning:level").fields[0].values
BRIEFED = {"call": "Toy task", "talk": "Toy  way of talking", "pace": "natural"}
REPO = Path(__file__).resolve().parents[4]
OURS = CallTalk("Toy way of talking", VoicePace.NATURAL)


# ----------------------------------------------------------------------------- one number, one set of names


def test_the_lengths_and_the_paces_the_plan_takes_are_the_codes():
    assert (FIELDS["call"].maximum, FIELDS["talk"].maximum) == (CALL_MAX, TALK_MAX) and TASK_MAX == CALL_MAX
    assert FIELDS["pace"].values == tuple(pace.value for pace in PACES)
    [asked_for] = [f for f in LEARNING.vocabulary.evidence_kind("learning:call_pace").fields if f.name == "value"]
    assert asked_for.values == FIELDS["pace"].values
    assert dict(PLAN.line_needs) == {"call": ("talk", "pace"), "practice": ("talk", "pace")}


def test_every_stage_a_course_may_have_has_its_own_way_of_talking():
    assert set(STAGE_TALK) == set(STAGES)
    assert len({talk.words for talk in (*STAGE_TALK.values(), UNKNOWN_STAGE_TALK)}) == len(STAGES) + 1
    assert [STAGE_TALK[stage].pace.value for stage in STAGES] == ["very_slow", "very_slow", "slow", "unhurried"]
    assert UNKNOWN_STAGE_TALK.pace is VoicePace.VERY_SLOW


def test_no_words_of_codes_are_longer_than_a_coachs_nor_name_a_pace():
    for talk in (*STAGE_TALK.values(), UNKNOWN_STAGE_TALK):
        assert len(talk.words) <= TALK_MAX and not {p.value for p in VoicePace} & set(talk.words.split())


# ----------------------------------------------------------------------------- the pace code goes by


def test_every_level_has_the_pace_it_starts_at():
    """The owner's table, a product rule."""
    assert list(LEVEL_PACE) == list(LEVELS)
    assert {level: pace.value for level, pace in LEVEL_PACE.items()} == {
        "pre_A1": "very_slow", "A0": "very_slow", "A1": "very_slow", "A1+": "slow", "A2": "slow", "A2+": "slow",
        "B1": "unhurried", "B1+": "unhurried", "B2": "natural", "B2+": "natural", "C1": "natural", "C2": "natural",
        "C2+": "natural", "beyond": "natural"}


def test_the_coachs_text_says_the_same_table():
    text = (REPO / "src/skills/smart/coach-call-brief/SKILL.md").read_text(encoding="utf-8")
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in text.splitlines() if line.startswith("| ")]
    assert [(row[0], row[1].strip("`")) for row in rows[1:]] == [
        ("A1 and below", LEVEL_PACE["A1"].value), ("A1+, A2 and A2+", LEVEL_PACE["A2"].value),
        ("B1 and B1+", LEVEL_PACE["B1"].value), ("B2 and above", LEVEL_PACE["B2"].value)]


def test_the_lowest_known_level_decides_and_none_known_says_nothing():
    assert level_pace(("B2", "A1+")) is VoicePace.SLOW and level_pace(("", "B1")) is VoicePace.UNHURRIED
    assert level_pace(("", "")) is None and level_pace(("toy",)) is None


def _level(skill, level, n):
    return value(f"v{n}", "learning:level", {"value": level} if level else {}, key=skill)


def _own(*held, wish=None):
    known = facts(value("v1", "learning:stage", {"value": "learning-independent"}), *held)
    if wish is not None:
        known = replace(known, latest_evidence={"learning:call_pace": SimpleNamespace(fields=wish)})
    return call_course(known, True, None, None, False).way("").pace


@pytest.mark.parametrize("levels, pace", [
    ({"listening": "B1", "speaking": "A1"}, VoicePace.VERY_SLOW),
    ({"listening": "A2", "speaking": "B2"}, VoicePace.SLOW),
    ({"listening": "", "speaking": "B2"}, VoicePace.NATURAL),
    ({"listening": "A1+"}, VoicePace.SLOW),
    ({"reading": "A1", "writing": "A1"}, VoicePace.UNHURRIED),
    ({}, VoicePace.UNHURRIED),
], ids=["lower-speaking", "lower-listening", "not-shown", "one-known", "neither-of-the-two", "none"])
def test_with_no_pace_of_the_coachs_the_level_in_listening_and_speaking_decides_and_then_the_stage(levels, pace):
    assert _own(*(_level(skill, level, n) for n, (skill, level) in enumerate(levels.items(), 2))) is pace


def test_the_pace_they_asked_for_themselves_goes_before_their_level_and_after_the_coachs():
    a1 = _level("listening", "A1", 2)
    assert _own(a1, wish={"text": "Toy", "value": "slow"}) is VoicePace.SLOW
    assert _own(a1, wish={"text": "Toy"}) is VoicePace.VERY_SLOW                     # told, and not known to be their wish
    known = replace(facts(a1), latest_evidence={
        "learning:call_pace": SimpleNamespace(fields={"text": "Toy", "value": "slow"})})
    assert call_course(known, True, None, (_at("u1:l1"), BRIEFED), False).way("") == OURS


def test_a_course_that_knows_nothing_of_the_learner_begins_very_slowly():
    assert call_course(facts(), True, None, None, False).way("").pace is VoicePace.VERY_SLOW


# ----------------------------------------------------------------------------- what is missing is filled in


@pytest.mark.parametrize("words, pace, given", [
    ("Toy way of talking", VoicePace.NATURAL, OURS),
    ("Toy way of talking", None, CallTalk(OURS.words, VoicePace.VERY_SLOW)),
    ("", VoicePace.NATURAL, CallTalk(STAGE_TALK["learning-words"].words, VoicePace.NATURAL)),
    ("", None, STAGE_TALK["learning-words"]),
], ids=["both", "no-pace", "no-words", "neither"])
def test_code_fills_in_only_the_part_the_coach_left_out(words, pace, given):
    assert call_talk("learning-words", words, pace) == given


def test_with_no_stage_he_starts_easy_and_goes_by_what_he_hears():
    assert call_talk("") == call_talk("toy-stage") == UNKNOWN_STAGE_TALK


def test_the_learners_wishes_come_before_codes_words_and_are_not_put_into_the_coachs():
    filled = call_talk("learning-grammar", wishes=True).words
    assert filled.startswith("their own wishes first; ") and filled.endswith(STAGE_TALK["learning-grammar"].words)
    assert call_talk("learning-grammar", "Toy way", wishes=True).words == "Toy way"


@pytest.mark.parametrize("today, coming, had_today, spent, given", [
    ((_at("u1:l1"), BRIEFED), (_at("u1:l2"), {"call": "Toy other"}), True, None, OURS),
    (None, (_at("u1:l2"), BRIEFED), False, None, OURS),
    (None, (_at("u1:l2"), {"call": "Toy task"}), False, None, STAGE_TALK["learning-independent"]),          # an older plan
    (None, (_at("u1:l2"), {**BRIEFED, "pace": "toy"}), False, None, CallTalk(OURS.words, VoicePace.UNHURRIED)),
    (None, (_at("u1:l2"), {"talk": "Toy way", "pace": "slow"}), False, None, STAGE_TALK["learning-independent"]),
    (None, None, False, ({"what": "Toy final"}, ({"call": "Toy", "pace": "slow"}, BRIEFED, {"what": "Toy"})), OURS),
    (None, None, False, ({"what": "Toy final"}, ({"what": "Toy line"},)), STAGE_TALK["learning-independent"]),
    (None, None, False, None, STAGE_TALK["learning-independent"]),
], ids=["today", "next", "older-plan", "strange-pace", "no-call", "unit-end", "unit-end-no-call", "no-line"])
def test_a_call_talks_as_the_line_its_task_is_of_says(today, coming, had_today, spent, given):
    held = facts(value("v1", "learning:stage", {"value": "learning-independent"}))
    assert call_course(held, True, today, coming, had_today, spent=spent).way("") == given


def test_an_intakes_call_and_one_in_a_pause_take_no_lines_way():
    line = (_at("u1:l1"), BRIEFED)
    intake = facts(value("v1", "bound_for", {"value": "intake"}))
    assert call_course(intake, True, line, None, True).way("") == UNKNOWN_STAGE_TALK
    assert call_course(facts(), False, None, line, False).way("learning-words") == STAGE_TALK["learning-words"]
    assert CallCourse(read=False).way("learning-grammar") == STAGE_TALK["learning-grammar"]


# ----------------------------------------------------------------------------- the block


def test_the_block_says_how_to_talk_whole_beside_the_whole_scene():
    scene, way = "s" * CALL_MAX, CallTalk("w" * TALK_MAX, VoicePace.UNHURRIED)
    block = render_course_block({}, "learning-words", LessonLists(), scene, talk=way)
    assert f'    mode: "learning-words"\n    talk: "{way.words}"\n    pace: "unhurried"\n    task: "{scene}"\n' in block


@pytest.mark.parametrize("measure", [None, Measure.UNIT])
def test_no_courses_block_is_without_a_way_of_talking(measure):
    for mode in ("", *STAGES):
        way = call_talk(mode)
        block = render_course_block({}, mode, LessonLists(), "", measure)
        assert f'    talk: "{way.words}"\n    pace: "{way.pace.value}"\n' in block


def test_a_measure_keeps_its_rule_beside_the_mood_and_a_project_that_is_no_course_hears_of_neither():
    assert MEASURE_FRAMING in COURSE_MEASURE_FRAMING and "Keep the mood, talk and pace in such a call too" in COURSE_MEASURE_FRAMING
    assert "Keep the mood, talk and pace in such a call too" not in COURSE_BLOCK_FRAMING
    for framing in (COURSE_BLOCK_FRAMING, COURSE_MEASURE_FRAMING):
        assert "Speak the language they are learning as fast as pace has it" in framing
        assert all(f"{pace.value}, " in framing for pace in PACES)
        assert "step out of it" in framing
        order = [framing.index(said) for said in (
            "Go first by what they ask for in the call itself", "pace alone decides how fast you speak", "For the rest go by how_to_talk",
            "then by talk", "only then by their stage")]
        assert order == sorted(order)
        assert ("once and do not run it again" in framing) is (framing is COURSE_MEASURE_FRAMING)
        assert framing.count("speak of it only when they do") == 1
    assert "pace" not in TUTOR_BLOCK_FRAMING and "step out" not in TUTOR_BLOCK_FRAMING


# ----------------------------------------------------------------------------- over a stored course, and to the feed


async def test_what_the_coach_plans_reaches_the_call_and_an_older_line_gets_codes(kit_db):
    world = await LessonWorld(kit_db).begin((BRIEFED, {"call": "Toy task two"}))
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:stage", fields={"value": "learning-sentences"})))
    of = learning_call_course(REGISTRY, world.store)
    assert (await of(USER, SLUG, ZONE)).way("learning-sentences") == OURS
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.lesson("close", line_ran="yes", evidence=[{"kind": "sample", "fields": {
        "skill": "writing", "help": "alone"}}]))
    world.night()
    assert (await of(USER, SLUG, ZONE)).way("learning-sentences") == STAGE_TALK["learning-sentences"]


async def test_the_feed_carries_the_pace_the_block_names_and_none_for_a_project_that_is_no_course():
    briefed = replace(CallCourse(), talk="Toy way", pace=VoicePace.NATURAL)
    for given, pace in ((briefed, VoicePace.NATURAL), (CallCourse(), VoicePace.VERY_SLOW),
                        (RuntimeError("down"), VoicePace.VERY_SLOW)):
        fed = await learning_feed(_course_service(given))(OPEN, VoiceMode.TUTOR.value)
        assert fed.pace is pace and f'    pace: "{pace.value}"\n' in fed.block
    assert (await learning_feed(_course_service(None))(OPEN, VoiceMode.TUTOR.value)).pace is None


# ----------------------------------------------------------------------------- the plan names the gap


async def _saved(course, *lines):  # noqa: F811
    return await course.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=list(lines), in_force=True))


async def test_a_call_line_without_its_way_of_talking_is_saved_and_the_answer_names_what_is_missing(course):  # noqa: F811
    saved = await _saved(course, BRIEFED, {"what": "Toy line"}, {"call": "Toy two"}, {"call": "Toy three", "pace": "slow"})
    assert not saved.failed
    assert "line 3 has call and no talk and no pace; line 4 has call and no talk." in saved.text
    assert "line 1" not in saved.text and "line 2" not in saved.text
    assert ("save a revision derived from plan-1, with in_force true, whose outline names each of its lines by its number "
            "there, in line, and beside it gives only the fields to mend") in saved.text and "correction" not in saved.text


async def test_a_plan_with_nothing_missing_is_answered_without_a_word_of_it(course):  # noqa: F811
    assert "missing" not in (await _saved(course, BRIEFED, {"what": "Toy line"})).text


async def test_a_field_that_was_sent_and_not_kept_is_named_once(course):  # noqa: F811
    saved = await _saved(course, {**BRIEFED, "pace": "toyfast"}, {**BRIEFED, "call": {"no": "text"}, "talk": ""})
    assert "line 1: field 'pace'" in saved.text and "line 2: field 'call' takes text" in saved.text
    assert "missing" not in saved.text


async def test_a_call_that_was_cut_is_still_a_call_and_needs_its_way_of_talking(course):  # noqa: F811
    saved = await _saved(course, {**BRIEFED, "call": "x" * (CALL_MAX + 1), "talk": ""})
    assert f"line 1: of the {CALL_MAX + 1} characters of call the first {CALL_MAX} fit" in saved.text
    assert "with this missing in the outline (lines counted as sent): line 1 has call and no talk." in saved.text


def test_a_need_of_a_field_nobody_declares_fails_at_the_start():
    plan = replace(PLAN, line_needs=(("call", ("talk", "toy")),))
    strange = replace(LEARNING, vocabulary=replace(LEARNING.vocabulary, plan_fields=plan))
    assert any("'toy' is no declared line field" in p for p in descriptor_problems(strange, TypeAssets(TEXTS, TEXTS)))


def test_the_tool_says_of_each_what_it_takes_and_that_a_call_has_it():
    line = build_coaching_declaration(LEARNING)["parameters"]["properties"]["records"]["items"]["properties"]["outline"][
        "items"]["properties"]
    assert line["talk"]["description"] == f"up to {TALK_MAX} characters; a line with call has it too; a line with practice has it too"
    assert line["pace"] == {"type": "string", "description": "one of: very_slow, slow, unhurried, natural; a line with call has it too; " \
        "a line with practice has it too"}


@pytest.mark.parametrize("level, pace", [("A0", VoicePace.VERY_SLOW), ("B2+", VoicePace.NATURAL), ("C1", VoicePace.NATURAL),
                                         ("C2", VoicePace.NATURAL), ("C2+", VoicePace.NATURAL)])
def test_a_start_from_nothing_is_as_slow_as_a1_and_all_above_b2_is_as_people_talk(level, pace):
    assert LEVEL_PACE[level] is pace and level_pace((level,)) is pace
