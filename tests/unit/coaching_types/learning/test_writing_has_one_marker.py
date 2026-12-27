"""While lessons are read once more, the marks of writing have one writer, the reading: what the tutor is told, what the fold is
asked, and which card asks less (`COACHING_TALK_READ=lessons`; COACHING_PLATFORM_RFC §5.7). With any other value nothing of it is
there. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages, load_yaml_text
from src.composition import coaching_setup
from src.domain.coaching.registry import CoachingRegistry, TypeAssets, TypeRegistration
from src.domain.coaching.sitting_plan import PlanPart, SittingPlan
from src.domain.coaching.sitting_state import PartState, SittingState
from src.domain.coaching.day_message import DayMessage
from src.domain.coaching.day_plan import DayRow
from src.domain.coaching.names import FALLBACK, PartStands, SittingStatus
from src.domain.coaching.summary import SUMMARY_MAX, RunKind, SummaryInput, render_summary
from src.domain.coaching.switches import Switches
from src.domain.coaching.type_data import TypeData
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.fold_gaps import Shelf, ToRead, amend_text, lacks
from src.domain.coaching_types.learning.learning_signal import SignalKind
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.domain.coaching_types.learning.pack import PackItem
from src.domain.coaching_types.learning.views import MARKS, MARKS_ALONE, MARKS_BUDGET, MARKS_PLANNING
from src.domain.project_template import ProjectType
from src.infrastructure.project_flags import lessons_read_enabled
from src.services.coaching_types.learning.fold_writes import LearningFold
from tests.support.coaching_store_kit import at, value
from tests.support.fold_talk_kit import evidence, talk
from tests.support.learning_kit import DAY, facts, lesson
from tests.unit.coaching_types.learning import lesson_world
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_acquaintance import WEEK
from tests.unit.coaching_types.learning.test_call_sheet_short_in_the_summary import MOST
from tests.unit.coaching_types.learning.test_learning_counted_cards import ALWAYS, W, Weeks
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, TEXTS

BEFORE = DAY - timedelta(days=1)


def _data():
    package = load_project_packages(PROJECT_PACKAGES_ROOT).types[ProjectType.LEARNING]
    return TypeData(package.coaching_files, package.pack_files, load_yaml_text)


@pytest.fixture(scope="module")
def reading():
    """Learning as a process builds it that has lessons read."""
    return descriptor(_data(), lessons_read=True)


# ----------------------------------------------------------------------------- the switch


@pytest.mark.parametrize("value_, on", [(None, False), ("", False), ("assessments", False), ("off", False), ("1", False),
                                        ("lessons", True), (" Lessons ", True)])
def test_only_the_word_lessons_has_lessons_read_and_composition_builds_the_type_by_it(monkeypatch, value_, on):
    monkeypatch.delenv("COACHING_TALK_READ", raising=False)
    if value_ is not None:
        monkeypatch.setenv("COACHING_TALK_READ", value_)
    assert lessons_read_enabled() is on
    [entry] = [e for e in coaching_setup.COACHING_TYPES if e.package == "learning"]
    assert ("learning:marks" in [s.id for s in entry.descriptor(_data()).views.sections]) is on


def test_which_sittings_are_read_and_which_of_them_a_plan_waits_for():
    async def nothing(*args):
        return ()
    held, trial = lesson(DAY), lesson(DAY, "trial")
    alone = replace(held, origin=FALLBACK, plan=None, closed_by=None)
    assert alone.by_code_alone and not held.by_code_alone
    for on in (False, True):
        half = LearningFold(nothing, nothing, CourseThings(()), shelf=nothing, lessons_read=on)
        assert [half.reads_sitting(s) for s in (trial, held, alone, replace(held, box="learning:other"))] == [True, on, False, False]
        assert half.plan_awaits(trial) and not half.plan_awaits(held)
    assert not LearningFold(nothing, nothing, CourseThings(()), lessons_read=True).reads_sitting(held)      # no shelf, no reading


# ----------------------------------------------------------------------------- what the tutor is told


LANGUAGE = value("v-l", "learning:language", {"value": "es"})
LINES = {RunKind.CHAT: MARKS, RunKind.PLANNING: MARKS_PLANNING}


def _input(of, held, **more):
    return SummaryInput(descriptor=of, switches=Switches(), facts=held, **more)


def _held(*values, **more):
    return facts(*values, words_due=0, **more)


MODES = {"no lesson open": {}, "the unit's last line done": {"unit_in_progress": True},
         "a lesson open": {"open_sittings": (replace(lesson(DAY), status=SittingStatus.OPEN),)},
         "a meeting open": {"open_sittings": (replace(lesson(DAY, "trial"), status=SittingStatus.OPEN),)}}


@pytest.mark.parametrize("mode", list(MODES))
@pytest.mark.parametrize("kind", list(RunKind))
def test_the_rule_stands_in_the_chat_and_in_a_planning_run_and_is_all_that_changes(reading, kind, mode):
    held = replace(_held(LANGUAGE, sittings=(lesson(DAY),)), day_message=DayMessage(DayRow.PRACTICE))
    with_, without = (render_summary(_input(of, held, **MODES[mode]), kind).text.splitlines() for of in (reading, LEARNING))
    line = LINES.get(kind)
    assert [said for said in with_ if said.startswith("MARKS")] == ([line] if line else [])
    assert [said for said in with_ if said != line] == without


@pytest.mark.parametrize("word", [None, "assessments", "off"])
def test_with_any_other_word_every_summary_is_the_one_of_a_course_that_knows_no_such_rule(monkeypatch, word):
    monkeypatch.delenv("COACHING_TALK_READ", raising=False)
    if word:
        monkeypatch.setenv("COACHING_TALK_READ", word)
    [entry] = [e for e in coaching_setup.COACHING_TYPES if e.package == "learning"]
    built, held = entry.descriptor(_data()), replace(_held(LANGUAGE, sittings=(lesson(DAY),)), day_message=DayMessage(DayRow.PRACTICE))
    assert built == LEARNING
    for mode in MODES.values():
        for kind in RunKind:
            for uncut in (False, True):
                said = render_summary(_input(built, held, **mode), kind, uncut).text
                assert said == render_summary(_input(LEARNING, held, **mode), kind, uncut).text and "MARKS" not in said


def test_a_course_whose_language_has_no_pack_keeps_its_labels_to_the_tutor_and_the_fold(reading):
    """Its list of forms and phrases is empty, so no reading marks any: told to write none, nobody would."""
    for held in (_held(), _held(value("v-l", "learning:language", {"value": "other", "name": "Toy"}))):
        assert "MARKS" not in render_summary(_input(reading, held), RunKind.CHAT).text
    of, labels = _course_with_gaps()
    bare = replace(of, facts=replace(of.facts, values={}))
    said = amend_text(bare, THINGS, Shelf(labels, read_apart=True))
    assert "another reading" not in said and "is yours to fill" not in said


def test_where_nothing_is_cut_it_says_what_holds_and_asks_nothing(reading):
    """`client/now.md` and the fold, whose own block says what is wanted of it."""
    said = render_summary(_input(reading, _held(LANGUAGE)), RunKind.CHAT, uncut=True).text
    assert MARKS_ALONE in said.splitlines() and "learning:item_label" not in said


@pytest.mark.parametrize("mode", list(MODES))
@pytest.mark.parametrize("kind", list(LINES))
def test_it_is_whole_and_the_summary_under_its_cap_however_much_the_other_sections_hold(reading, kind, mode):
    sections = tuple(s if s.id == "learning:marks" else replace(s, render=lambda facts, run, n=s.budget: "\u0436" * n)
                     for s in sorted(reading.views.sections, key=lambda s: s.id == "learning:marks"))     # after all that takes room
    full = replace(reading, views=replace(reading.views, sections=sections))
    summary = render_summary(_input(full, _held(LANGUAGE), **MODES[mode]), kind)
    assert LINES[kind] in summary.text.splitlines() and len(summary.text) < SUMMARY_MAX and len(summary.cut) > 3


def test_each_clause_of_the_rule_is_what_the_code_does():
    assert all(id_[0] in "GF" for id_ in _bricks()) and not any(id_[0] in "GF" for id_ in _others())
    assert "(G and F ids)" in MARKS and "spelling and sounds, stay yours" in MARKS and "excusing" in MARKS
    assert len(MARKS.encode()) < MARKS_BUDGET and len(MARKS_PLANNING) < len(MARKS)
    assert "every answer" not in MARKS_PLANNING and "except to excuse it" in MARKS_PLANNING


def _things():
    return coaching_setup._course_things(LEARNING)


def _bricks():
    return [b.id for b in _things().bricks_of(facts(LANGUAGE))]


def _others():
    return set(_things().items_of(facts(LANGUAGE))) - {i.id for pack in _things().packs for i in pack.items if i.part in ("grammar", "phrase")}


@pytest.fixture
def reads_lessons(monkeypatch, reading):
    monkeypatch.setattr(lesson_world, "LEARNING", reading)
    monkeypatch.setattr(lesson_world, "REGISTRY", CoachingRegistry.build([TypeRegistration(reading, TypeAssets(TEXTS, TEXTS))]))


@pytest.mark.parametrize("bound_for, line", [("intake", "trial"), ("unit_plan", None)])
async def test_the_tutor_reads_it_before_and_in_a_meeting_and_in_a_lesson(kit_db, reads_lessons, bound_for, line):
    course = LessonWorld(kit_db)
    await (course.begin((), bound_for=bound_for) if line else course.begin())
    await course.wrote((await course.turn()).coaching("start", *WEEK))
    before = await course.turn()
    await course.wrote(before.lesson("open", **({"line": line} if line else {"call_sheet": MOST})))
    now = await course.turn()
    assert before.note.count(MARKS) == 1 and now.note.count(MARKS) == 1
    assert max(len(before.note), len(now.note)) < SUMMARY_MAX and "was cut" not in now.note


# ----------------------------------------------------------------------------- what the fold is asked


THINGS = CourseThings((SimpleNamespace(
    code="toy", items=(PackItem(id="T1", part="grammar", half="A1", text="toy one"), PackItem(id="S1", part="sound_produce", half="A1", text="toy sound")),
    lists=(SimpleNamespace(id="OR1", half=None, text="toy spelling", retired=""),), errors=(), can_dos=(), checks=()),))


def _course_with_gaps():
    """A form and a spelling rule: each is known in writing and in speech and missed since, and worked on with no answer that day."""
    worked = replace(lesson(DAY), plan=SittingPlan(why="toy", at=at(DAY), parts=(PlanPart(id="1", name="toy", text="toy", ids=("T1", "OR1")),)),
                     state=SittingState(parts=(PartState("1", PartStands.FINISHED),)))
    missed = [evidence(f"ev-{n}", "verdict", "toy", item=i, skill=skill, verdict="wrong") for n, (i, skill) in enumerate(
        ((i, skill) for i in ("T1", "OR1") for skill in ("writing", "speaking")), start=1)]
    missed = [replace(e, envelope=replace(e.envelope, on=BEFORE, at=at(BEFORE))) for e in missed]
    labels = tuple(value(f"v-{i}-{skill}", "learning:item_label", {"value": "known_paper"}, on=BEFORE - timedelta(days=5), key=f"{i}:{skill}")
                   for i in ("T1", "OR1") for skill in ("writing", "speaking"))
    of = replace(talk(("toy uno", "Good.")), evidence=(*missed, evidence("ev-9", "error", "toy lost")))
    language = value("v1", "learning:language", {"value": "toy"})
    return replace(of, facts=replace(facts(language, sittings=(worked,)), standing=of.facts.standing)), labels


def _to_read(of, *bricks):
    """A reading that gets every answer and lesson of `of`, and is asked about `bricks`."""
    return ToRead(frozenset(bricks), frozenset(e.envelope.id for e in of.evidence), frozenset(s.envelope.id for s in of.facts.recent_sittings))


def test_the_fold_is_asked_for_no_mark_the_reading_after_it_makes_and_for_all_else_as_before():
    of, labels = _course_with_gaps()
    before = [(k.gap.kind, k.gap.id) for k in lacks(of, THINGS, Shelf(labels))]
    gone = {("label", "T1:writing"), ("answer", f"{DAY}:T1")}

    def after(to_read):
        return [(k.gap.kind, k.gap.id) for k in lacks(of, THINGS, Shelf(labels, read_apart=True, to_read=to_read))]
    whole = _to_read(of, "T1")
    assert gone < set(before) and after(whole) == [gap for gap in before if gap not in gone]
    assert after(ToRead()) == before and after(_to_read(of)) == before                     # nothing is read; T1 is not on the list
    assert after(replace(whole, records=frozenset())) == [gap for gap in before if gap != ("answer", f"{DAY}:T1")]
    assert after(replace(whole, lessons=frozenset())) == [gap for gap in before if gap != ("label", "T1:writing")]


def test_the_fold_is_told_why_while_a_reading_follows_and_that_a_gap_it_names_is_its_own():
    of, labels = _course_with_gaps()
    why = "verdicts on forms and phrases in writing are not wanted here: another reading makes them"
    yours = "A gap here of a form or a phrase in writing is yours to fill"

    def said(**shelf):
        text = " ".join(amend_text(of, THINGS, Shelf(labels, **shelf)).split())
        return why in text, yours in text
    assert said() == (False, False)
    assert said(read_apart=True, to_read=_to_read(of, "T1")) == (True, False)
    assert said(read_apart=True) == (False, True)
    assert said(read_apart=True, to_read=replace(_to_read(of, "T1"), records=frozenset())) == (True, True)


# ----------------------------------------------------------------------------- the card


@pytest.mark.parametrize("on", [False, True])
async def test_a_thing_no_plan_named_is_not_missed_after_six_weeks_while_lessons_are_read(kit_db, request, on):
    if on:
        request.getfixturevalue("reads_lessons")
    course = await Weeks(kit_db).begin([{"what": "Toy line one", "items": ["G01"]}])
    await course.agree(*ALWAYS)
    await course.answers((1, "G01", W, True), (1, "G05", W, True))
    said = " ".join((await course.chat(43))[SignalKind.LONG_UNSEEN])
    assert "G01 was right" in said and ("G05 was right" in said) is not on
