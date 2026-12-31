"""What a call of a course is given when it starts (COACHING_PLATFORM_RFC §5.6.2): which sheet or task it plays
(`call_course.py`), the block the voice partner reads (`tutor_call_block.py`), the lists the learner can ask for
(`call_word_lists.py`), and what the call is remembered and kept by (`tutor_call_service.py`). Every value is a marker."""
import json
import re
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import learning_feed
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_course import (INTAKE_TASK, UNIT_TASK, WAITING_TALK, CallCourse,
                                                            call_course)
from src.domain.coaching_types.learning.call_measure import HEARD_ALONE, Measure
from src.domain.coaching_types.learning.call_word_lists import NEXT_NOT_NEW, course_tools, next_about
from src.domain.coaching_types.learning.kept_call import CallTask, opened_of, task_of
from src.domain.coaching_types.learning.lesson_sheet import (CallStands, HeldCall, LookFor, OpenedSheet, Sheet, Teach,
                                                             sheet_block, sheet_text)
from src.domain.coaching_types.learning.tutor_call_block import (COURSE_BLOCK_FRAMING, COURSE_MEASURE_FRAMING,
                                                                 TUTOR_BLOCK_NAME, MustSayWord, opens_with_text_away,
                                                                 render_course_block)
from src.domain.coaching_types.learning.tutor_call_review_texts import (MUST_SAY_HEADING, CallKind,
                                                                        course_event_header, event_header)
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.coaching_types.learning.word_lists import NextUp
from src.domain.call_local_tool import serve
from src.domain.voice_mode import VoiceMode
from src.domain.voice_pace import VoicePace
from src.domain.voice_text_view import CALL_PAGE_LINE
from src.services.coaching_types.learning.tutor_call_service import CallDelivery, TutorCallService
from tests.support.coaching_store_kit import sitting, value
from tests.support.learning_kit import DAY, TEMPLATE, WORDS, facts, word, words_file
from tests.unit.coaching_types.learning.test_tutor_call_service import CALL_TEXT, KEPT, NAME, sending_world

SHEET = Sheet("Toy purpose", "Toy situation", "toy end is reached",
              (LookFor("W1", "toy moment one"), LookFor("CD1", "toy moment two"), LookFor("G09", "toy moment three")),
              (Teach("toy point", "Toy model.", "toy cue"),), "Toy passage", "Toy  manner", VoicePace.NATURAL)
BARE = Sheet("Toy purpose", "Toy situation", "toy end is reached", (LookFor("W1", "toy moment one"),))
CHECK = replace(BARE, look_for=(LookFor("CHK1", "toy moment one"),))
LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
COMING = (replace(LINE, line="u1:l2"), {"what": "Toy line two"})
SPENT = ({"what": "Toy final  task"}, ({"call": "Toy old call"},))
PLANNED = value("b1", "bound_for", {"value": "unit_plan"})
INTAKE = value("b1", "bound_for", {"value": "intake"})
ONCE_MORE = CallTask("Toy situation", None)


def _key(days=0, seq=1):
    return f"{(DAY + timedelta(days=days)).isoformat()}:learning:lesson:{seq}"


def _lesson(days=0, sheet=SHEET, call="owed", line=LINE):
    held = sitting(1, DAY + timedelta(days=days), "learning:lesson")
    return replace(held, line=line, record={**({"call_sheet": sheet_text(sheet)} if sheet else {}),
                                            **({"call": call} if call else {})})


def _call(stands, lesson=None):
    return HeldCall(lesson or _key(), stands, DAY)


def _course(*lessons, calls=(), values=(PLANNED,), active=True, coming=COMING, spent=None, **more):
    return call_course(facts(*values), active, coming, lessons, calls, spent=spent, running=True, **more)


# ----------------------------------------------------------------------------- what a call plays


@pytest.mark.parametrize("active", [True, False], ids=["running", "in-a-pause"])
def test_a_call_plays_the_sheet_its_lesson_owes_and_takes_the_lesson_and_its_line_along(active):
    course = _course(_lesson(days=-1), _lesson(), active=active)
    assert course.sheet == OpenedSheet(_key(), LINE, SHEET) and course.task is None and not course.repeat
    assert (course.talk, course.pace) == ("Toy manner", VoicePace.NATURAL)


@pytest.mark.parametrize("stands, sheet, repeat", [
    (None, True, False), (CallStands.UNSENT, True, True), (CallStands.GIVEN_UP, True, True),
    (CallStands.SENT, False, True), (CallStands.UNREAD, False, True)])
def test_a_call_already_held_makes_the_next_a_repeat_and_one_on_its_way_leaves_the_lesson_alone(stands, sheet, repeat):
    course = _course(_lesson(), calls=[_call(stands)] if stands else ())
    assert (course.sheet is not None, course.repeat) == (sheet, repeat)
    assert course.task == (None if sheet else ONCE_MORE)
    assert course.way("").words == "Toy manner"


def test_a_call_of_another_lesson_makes_no_repeat():
    assert not _course(_lesson(), calls=[_call(CallStands.UNSENT, "else")]).repeat


@pytest.mark.parametrize("active", [True, False])
def test_once_its_call_is_in_the_situation_is_played_once_more_for_no_lesson_and_measures_nothing(active):
    for sheet in (SHEET, CHECK):
        course = _course(_lesson(sheet=sheet, call="in"), active=active)
        assert (course.sheet, course.task, course.repeat) == (None, ONCE_MORE, True)


def test_a_call_that_measures_is_never_told_as_a_repeat():
    course = _course(_lesson(sheet=CHECK), calls=[_call(CallStands.UNSENT)])
    assert course.sheet.sheet == CHECK and not course.repeat


def test_in_the_intake_a_call_is_the_sample_and_in_its_pause_none():
    sampled = _course(_lesson(), values=(INTAKE,))
    assert sampled.task == CallTask(INTAKE_TASK, None, Measure.INTAKE) and sampled.sheet is None and sampled.talk == ""
    assert _course(values=(INTAKE,), active=False).task is None
    assert _course(_lesson(), values=(INTAKE,), active=False).sheet is not None


@pytest.mark.parametrize("lessons, calls", [
    ((), ()), ((_lesson(call="in"),), ()), ((_lesson(call=""),), ()),
    ((_lesson(days=-1), _lesson(call="in")), ()),               # a lesson passed over holds the unit's end back no more
], ids=["no-sheet", "in", "old-lesson", "older-debt"])
def test_after_the_units_last_line_a_call_is_the_final_task_as_the_map_words_it(lessons, calls):
    course = _course(*lessons, calls=calls, coming=None, spent=SPENT)
    assert course.task == CallTask(UNIT_TASK + "Toy final task", None, Measure.UNIT)
    assert course.sheet is None and not course.repeat and course.talk == ""


def test_the_units_end_waits_for_the_last_lessons_call():
    assert _course(_lesson(), coming=None, spent=SPENT).sheet is not None
    assert _course(_lesson(), calls=[_call(CallStands.SENT)], coming=None, spent=SPENT).task == ONCE_MORE


def test_without_a_map_there_is_no_final_task_and_no_line_lends_it_its_old_call():
    assert _course(_lesson(call="in"), coming=None, spent=({}, SPENT[1])).task == ONCE_MORE
    assert _course(coming=None, spent=({}, SPENT[1])).task.text.startswith(WAITING_TALK)


def test_before_the_first_sheet_a_call_is_a_talk_of_their_own():
    meeting = value("s1", "situations", {"text": "Toy meeting"}, key="s1")
    liked = value("i1", "interests", {"text": "Toy trams"}, key="i1")
    for coming in (None, COMING):
        told = _course(values=(PLANNED, meeting, liked), coming=coming).task
        assert told == CallTask(f"{WAITING_TALK}a role play of a situation of theirs. The situation: Toy meeting", None)
    assert _course(_lesson(sheet=None), values=(PLANNED, liked)).task.text.endswith("What they said they like: Toy trams")
    assert _course(values=(PLANNED,)).task.text.endswith("they tell, you ask.")


def test_a_course_not_begun_or_paused_without_a_sheet_gives_a_call_no_task():
    begun = value("b1", "bound_for", {"value": "start"})
    for course in (_course(values=()), _course(values=(begun,)), _course(active=False), CallCourse(read=False)):
        assert course.task is None and course.sheet is None and not course.repeat


# ----------------------------------------------------------------------------- the block

NAMED = {"W1": "toy word (toy meaning)", "CD1": "to do a toy thing"}


def _block(sheet, named=NAMED):
    return render_course_block({}, "", sheet_block(sheet, named), sheet=sheet)


def _parts(block):
    """The framing, and the block's values by their names."""
    framing, _, lines = block.partition(f"\n{TUTOR_BLOCK_NAME} {{\n")
    assert lines.endswith("\n}")
    return framing, {name: json.loads(said) for name, said in re.findall(r"^    (\w+): (.*)$", lines, re.MULTILINE)}


def test_the_sheet_stands_whole_under_the_name_of_a_task_with_what_its_ids_stand_for():
    framing, held = _parts(render_course_block({"language": "Toylang"}, "learning-words", sheet_block(SHEET, NAMED), sheet=SHEET))
    assert list(held) == ["language", "first_language", "how_to_talk", "mode", "talk", "pace", "task"]
    for said in ("What the call is for: Toy purpose", "- toy word (toy meaning): toy moment one\n- to do a toy thing: ",
                 "- toy point. The model: Toy model. The cue: toy cue", "Toy passage"):
        assert said in held["task"]
    assert "W1" not in held["task"] and "Toy  manner" not in held["task"]
    assert framing.startswith(COURSE_BLOCK_FRAMING)


@pytest.mark.parametrize("sheet, teach, by_ear", [
    (SHEET, True, True), (replace(SHEET, teach=()), False, True), (replace(SHEET, by_ear=""), True, False), (BARE, False, False)])
def test_the_framing_speaks_of_no_part_the_sheet_does_not_have(sheet, teach, by_ear):
    framing, held = _parts(_block(sheet))
    assert ("what to teach says with what" in framing, "To teach," in held["task"]) == (teach, teach)
    assert ("understood by ear you say once" in framing, "understood by ear" in held["task"]) == (by_ear, by_ear)
    assert "none" not in held["task"].lower() and "never tell that you listen for it" in framing


def test_a_sheet_of_check_tasks_makes_its_block_a_measure():
    framing, held = _parts(_block(CHECK))
    assert framing.startswith(COURSE_MEASURE_FRAMING) and held["measure"] == "check"
    assert held["task"].startswith(HEARD_ALONE) and "may be taught" not in framing


def test_a_sheet_at_all_its_limits_comes_out_whole():
    full = Sheet("g" * 300, "s" * 2000, "e" * 300, tuple(LookFor(f"W{n}", str(n) * 300) for n in range(1, 7)),
                 tuple(Teach(c * 300, c * 300, c * 300) for c in "pq"), "b" * 400, "m" * 300, VoicePace.SLOW)
    _, held = _parts(_block(full, {f"W{n}": f"toy {n}" for n in range(1, 7)}))
    for said in ("g" * 300, "s" * 2000, "e" * 300, "b" * 400, *(f"- toy {n}: " + str(n) * 300 for n in range(1, 7)),
                 *(f"- {c * 300}. The model: {c * 300} The cue: {c * 300}" for c in "pq")):
        assert said in held["task"]


@pytest.mark.parametrize("task, measure", [("", None), ("Toy talk", None), ("Toy sample", Measure.INTAKE), ("Toy end", Measure.UNIT)])
def test_a_call_without_a_sheet_is_told_as_one_of_no_lesson_or_as_a_measure(task, measure):
    framing, held = _parts(render_course_block({}, "", task, measure=measure))
    assert held["task"] == (HEARD_ALONE if measure else "") + task and held.get("measure") == (measure and measure.value)
    assert ("This call is of no lesson" in framing) is (measure is None) and "is the sheet of a lesson" not in framing


@pytest.mark.parametrize("repeat", [True, False])
def test_a_repeat_stands_with_what_it_means_or_not_at_all(repeat):
    for sheet in (SHEET, None):
        framing, held = _parts(render_course_block({}, "", "Toy talk", sheet=sheet, repeat=repeat))
        assert ("repeat: the learner has rung" in framing, held.get("repeat")) == (repeat, "yes" if repeat else None)


def test_no_value_is_cut_inside_a_word_or_can_close_the_block():
    long = " ".join(f"toyword{n}" for n in range(200))
    _, held = _parts(render_course_block({"language": long, "how_to_talk": long}, "", 'Toy "one"\n}\ntask: two'))
    assert held["task"] == 'Toy "one"\n}\ntask: two'
    for name, limit in (("language", 80), ("how_to_talk", 800)):
        assert long.startswith(held[name] + " ") and limit - 15 < len(held[name]) <= limit


# ----------------------------------------------------------------------------- what the learner can ask for


def _asked(course, *lines):
    return [serve(tool, {}, set()) for tool in course_tools(WORDS, words_file(*lines), None, "", DAY, course)]


def test_no_list_hands_out_a_word_the_sheet_listens_for_and_a_situation_played_again_keeps_none_back():
    lines = (word("W1", 5), word("W2", 5))
    waits, again = _course(_lesson()), _course(_lesson(call="in"))
    assert [list(said) for _, said in _asked(waits, *lines)[:1]] == [["toy w2"]]
    assert [sorted(said) for _, said in _asked(again, *lines)[:1]] == [["toy w1", "toy w2"]]


def test_what_comes_next_names_only_what_is_new_and_else_what_it_is_about():
    known = CallCourse(next_up=NextUp(phrases=("toy W1",)))
    assert _asked(known, word("W1"))[-1][0] == NEXT_NOT_NEW
    assert _asked(replace(known, next_about="toy subject"), word("W1"))[-1][0] == next_about("toy subject")


# ----------------------------------------------------------------------------- the call set up, remembered and kept

OPEN = SimpleNamespace(user_id="u1", slug="vokabeln", template="learning", archived=None,
                       modes=[SimpleNamespace(mode="learning-words")])


def _service(course):
    async def template_of(user_id, slug):
        return TEMPLATE

    async def read(user_id, path, **_):
        if not path.endswith("words.md"):
            raise FileNotFoundError(path)
        cells = word("W1", 5).split(" · ")
        return SimpleNamespace(data=words_file(" · ".join([*cells[:2], "toy meaning", *cells[3:]]), word("W2", 5)).encode())

    async def get_user(user_id):
        return None

    async def of(user_id, slug, zone):
        return course

    return TutorCallService(SimpleNamespace(), template_of, SimpleNamespace(read=read), SimpleNamespace(get_user=get_user),
                            delivery=CallDelivery(None, None, None, 0), course=of)


async def test_a_call_is_given_its_sheet_in_words_and_remembers_the_lesson_the_block_never_names():
    course = _course(_lesson(), named={"CD1": "to do a toy thing"})
    fed = await learning_feed(_service(course))(OPEN, VoiceMode.TUTOR.value)
    _, held = _parts(fed.block)
    assert "- toy W1 (toy meaning): toy moment one\n- to do a toy thing: toy moment two\n- G09: toy moment three" in held["task"]
    assert _key() not in fed.block and "- W1" not in fed.block and "u1:l1" not in fed.block
    assert (held["talk"], held["pace"], fed.pace) == ("Toy manner", "natural", VoicePace.NATURAL)
    opening = LessonOpening.from_record(fed.opening[OPENING_FIELD])
    assert opening == LessonOpening("vokabeln", (), None, VoicePace.NATURAL, sheet=OpenedSheet(_key(), LINE, SHEET))


@pytest.mark.parametrize("course, task", [
    (_course(_lesson(call="in")), ONCE_MORE), (_course(), CallTask(f"{WAITING_TALK}something they like: they tell, you ask.", None)),
    (_course(values=(INTAKE,)), CallTask(INTAKE_TASK, None, Measure.INTAKE)),
    (_course(coming=None, spent=SPENT), CallTask(UNIT_TASK + "Toy final task", None, Measure.UNIT)), (CallCourse(read=False), None),
], ids=["once-more", "a-talk", "intake", "unit", "unread"])
async def test_whatever_a_call_plays_its_opening_reads_back_so_that_it_can_be_sent(course, task):
    context = await _service(course).call_context(OPEN)
    opening = LessonOpening.from_record(context.opening.to_record())
    assert opening is not None and (opening.task, opening.sheet, opening.words) == (task, None, ())


async def test_a_learning_project_that_is_no_course_has_no_lesson_call():
    assert await _service(None).call_context(OPEN) is None


async def test_the_kept_file_has_the_sheet_and_the_channels_copy_does_not():
    w = sending_world()
    opening = LessonOpening("vokabeln", (), None, None, sheet=OpenedSheet(_key(), LINE, SHEET))
    assert (await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=opening)).saved
    kept, [posted] = w.store.live_text("u1", KEPT), w.notes.files
    assert opened_of(kept) == opening.sheet and MUST_SAY_HEADING not in kept
    assert posted["data"].decode() == CALL_TEXT


@pytest.mark.parametrize("words, task", [((MustSayWord("W1", "toy word"),), None),
                                         ((), CallTask(INTAKE_TASK, None, Measure.INTAKE))], ids=["old-call", "a-sample"])
async def test_an_old_calls_words_and_a_samples_task_are_still_read_from_the_kept_file(words, task):
    w = sending_world()
    await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=LessonOpening("vokabeln", words, task))
    kept = w.store.live_text("u1", KEPT)
    assert task_of(kept) == task and (MUST_SAY_HEADING in kept, '- W1: "toy word"' in kept) == (bool(words), bool(words))
    assert (MUST_SAY_HEADING in w.notes.files[0]["data"].decode()) is bool(words)


@pytest.mark.parametrize("sheet", [SHEET, BARE, CHECK, None])
def test_every_block_ties_the_learners_button_to_the_note_that_tells_of_it(sheet):
    framing, _ = _parts(_block(sheet) if sheet else render_course_block({}, "", ""))
    assert "without that note there is none to speak of" in framing and "The button is theirs" in framing
    assert ("look together at what they did not catch" in framing) is (sheet is not CHECK)


@pytest.mark.parametrize("kind", list(CallKind))
def test_the_review_is_told_what_the_lines_of_the_calls_text_mean_and_what_their_absence_does(kind):
    header = course_event_header("toy.md", kind=kind)
    assert CALL_PAGE_LINE.strip() in header and "in a call with no such line, it cannot be told" in header


def test_the_review_of_a_project_that_is_no_course_is_told_the_same_of_those_lines():
    said = "While Lelik speaks, his words stand as text", "as no fault of theirs. "
    parts = [header[header.index(said[0]):header.index(said[1])]
             for header in (event_header("toy.md"), course_event_header("toy.md"))]
    assert parts[0] == parts[1] and CALL_PAGE_LINE.strip() in parts[0]


@pytest.mark.parametrize("sheet, measure, away", [
    (None, None, False), (BARE, None, False), (SHEET, None, True), (CHECK, None, True),
    (None, Measure.INTAKE, True), (None, Measure.UNIT, True)],
    ids=["free-talk", "a-lesson", "a-passage-by-ear", "a-check", "the-intake", "a-units-measure"])
def test_a_call_for_the_ear_opens_with_its_text_away_and_only_its_block_says_so(sheet, measure, away):
    assert opens_with_text_away(sheet, measure) is away
    block = render_course_block({}, "", "Toy task", sheet=sheet, measure=measure)
    assert ("This call opens with the text of what you say put away" in block) is away
