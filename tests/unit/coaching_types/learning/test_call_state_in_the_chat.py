"""What the coach sees of a lesson's call (`strands.py`, `views.py`, `course_cards.py`, COACHING_PLATFORM_RFC §5.6.2): how it
stands, the sheet of the open lesson, the sheet of the last one with what it left open, the phrases on hold, and that the
homework of such a lesson is its call. Evenings over the store kit, and facts built by hand. Every value is invented."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.domain.coaching.api import FoldTalk, KeptState
from src.domain.coaching_types.learning.course_cards import homework_waits
from src.domain.coaching_types.learning.fold_places import fold_places
from src.domain.coaching_types.learning.homework_kept import answered_of, goes_by_itself
from src.domain.coaching_types.learning.lesson_sheet import CallStands, HeldCall, parse_sheet, sheet_text
from src.domain.coaching_types.learning.lesson_size import lesson_size
from src.domain.coaching_types.learning.strands import (_WORD_CAP, _sheet_lines, _sheet_short, call_sheet, on_hold_words,
                                                        voice_tutor, whole_call_sheet)
from src.domain.coaching_types.learning.views import SHEET_BUDGET, SHEET_SECTION
from src.services.coaching.kept_texts import KeptTexts
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.learning_kit import lesson
from tests.unit.coaching.day_world import RecordingDispatch
from tests.unit.coaching.write_world import DAY, ZONE
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, LessonWorld, verdict

TASK = "Toy task: ring the toy shop."
TWO = {**ANY_SHEET, "look_for": [{"id": "G01", "moment": "Toy moment one."}, {"id": "G02", "moment": "Toy moment two."}],
       "manner": "Toy manner.", "pace": "slow"}
ENDED = {"line_ran": "cut_short", "stopped": "outside", "homework": TASK}
UNTIL = DAY + timedelta(days=7)


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


async def _evening(world, sheet=TWO, **args):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", call_sheet=sheet, **{**ENDED, **args}))
    return world.lessons()[-1]["id"]


async def _facts(world):
    return (await world.turn()).start.programme.facts


# ----------------------------------------------------------------------------- how it stands


@pytest.mark.parametrize("stands, until, said", [
    (None, None, "nobody has rung for it yet"),
    (CallStands.UNSENT, UNTIL, "held on Mon 2027-03-08 and not sent: it lies with them until Mon 2027-03-15; one press sends it"),
    (CallStands.SENT, None, "held on Mon 2027-03-08, sent, and being read now"),
    (CallStands.UNREAD, UNTIL, "code tries again by itself until Mon 2027-03-15"),
    (CallStands.GIVEN_UP, None, "when they send it once more, new tries begin")])
async def test_the_state_of_the_last_lessons_call_is_said_in_words(world, stands, until, said):
    key = await _evening(world)
    calls = (HeldCall(key, stands, DAY, until),) if stands is not None else ()
    first, *_ = voice_tutor(await _facts(world), calls)
    assert first.startswith("the call of the lesson of Mon 2027-03-08: ") and said in first and "None" not in first and "{" not in first


async def test_a_lesson_whose_call_is_in_and_one_without_a_call_say_nothing_of_it(world):
    key = await _evening(world)
    facts = await _facts(world)
    for call in ("in", None):
        [held] = facts.recent_sittings
        record = {k: v for k, v in held.record.items() if k != "call"} | ({"call": call} if call else {})
        said = voice_tutor(replace(facts, recent_sittings=(replace(held, record=record),)), (HeldCall(key, CallStands.SENT, DAY),))
        assert not any("the call of the lesson" in part for part in said)


async def test_the_open_lessons_call_is_spoken_of_once_it_was_rung_for(world):
    await world.wrote((await world.turn()).lesson("open"))
    key, facts = world.lessons()[0]["id"], await _facts(world)
    assert voice_tutor(facts) == ()
    [said] = voice_tutor(facts, (HeldCall(key, CallStands.SENT, DAY),))
    assert "being read now" in said


# ----------------------------------------------------------------------------- the sheet


async def test_the_open_lesson_shows_its_sheet_and_whole_it_has_how_he_talks(world):
    """Which of the two stands where: `test_call_sheet_short_in_the_summary.py`."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", call_sheet=TWO))
    assert "SHEET OF THE CALL OF THE OPEN LESSON" in (await world.turn()).note
    whole = whole_call_sheet(await _facts(world))
    assert "SHEET OF THE CALL OF THE OPEN LESSON" in whole
    assert all(part in whole for part in ('situation: "Toy scene."', 'look_for: G02: "Toy moment two."', 'manner: "Toy manner."',
                                         'pace: "slow"'))


async def test_an_open_lesson_without_a_sheet_says_so(world):
    await world.wrote(world.phrase(await world.turn(), "Toy phrase one"))
    assert "none on record, so Lelik knows nothing of this lesson" in (await world.turn()).note


async def test_with_none_open_the_last_ones_sheet_says_what_has_nothing_on_record_since(world):
    await _evening(world)
    note = (await world.turn()).note
    assert "SHEET OF THE CALL OF the lesson of Mon 2027-03-08" in note
    assert "with nothing on record since its day: G02" in note


async def test_a_word_is_named_by_what_it_is_and_answered_in_the_words_file(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    [word] = world.lessons()[0]["record"]["words"]
    sheet = {**ANY_SHEET, "look_for": [{"id": word, "moment": "Toy moment."}]}
    await world.wrote(turn.lesson("close", call_sheet=sheet, **ENDED))
    assert f'look_for: {word} "Toy phrase one"\n' in call_sheet(await _facts(world))
    assert f'look_for: {word} "Toy phrase one": "Toy moment."' in whole_call_sheet(await _facts(world))
    assert f"since its day: {word}" in call_sheet(await _facts(world))
    world.night()
    await world.wrote((await world.turn()).tool(kind="word", op="update", id=word, result="pass"))
    assert "each thing it was to show has something on record" in call_sheet(await _facts(world))


async def test_of_a_sheet_at_every_limit_the_short_form_fits_the_sections_budget_and_the_whole_one_cuts_nothing():
    wide = "ж"
    most = {"call_gives": wide * 300, "situation": wide * 2000, "settled": wide * 300, "by_ear": wide * 400, "manner": wide * 300,
            "pace": "slow", "look_for": [{"id": f"G0{n}", "moment": wide * 300} for n in range(1, 7)],
            "teach": [{"point": wide * 300, "model": wide * 300, "cue": wide * 300}] * 2}
    sheet = parse_sheet(most, [f"G0{n}" for n in range(1, 7)])
    lines = _sheet_lines(sheet, {})
    assert "\n".join(lines).count(wide) == sheet_text(sheet).count(wide)
    words = parse_sheet({**most, "look_for": [{"id": f"W{n}", "moment": wide * 300} for n in range(1, 7)]},
                        [f"W{n}" for n in range(1, 7)])
    short = "\n".join(_sheet_short(words, {f"W{n}": f'"{wide * _WORD_CAP}"' for n in range(1, 7)}))
    assert short.count(wide) == 300 + 6 * _WORD_CAP and all(f"W{n} " in short for n in range(1, 7))
    assert len(short.encode()) < SHEET_BUDGET - 400 and SHEET_SECTION.inside        # 400: its title and how the call stands


# ----------------------------------------------------------------------------- the phrases on hold


async def test_a_phrase_put_right_in_a_talk_waits_for_a_call_and_is_named(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    assert on_hold_words(await _facts(world)) == ""
    [word] = world.lessons()[0]["record"]["words"]
    await world.wrote(turn.tool(kind="word", op="update", id=word, is_correction=True))
    assert f'{word} "Toy phrase one"' in on_hold_words(await _facts(world))


# ----------------------------------------------------------------------------- its homework


async def test_the_card_of_waiting_homework_names_the_call_that_is_owed(world):
    await _evening(world)
    assert homework_waits(await _facts(world)) is None                          # the same evening
    world.night()
    await world.wrote((await world.turn()).lesson("open"))
    card = homework_waits(await _facts(world))
    assert card.fields == {"what": "the call of the lesson of Mon 2027-03-08, its homework, is not in yet"}


async def test_the_size_says_what_part_of_a_lesson_the_chat_takes(world):
    await _evening(world)
    said = lesson_size(await _facts(world))
    assert "has its call" in said and "about two thirds of the messages of a lesson above without a call" in said
    assert "held as a call" not in said and "Three or four new phrases" in said


# ----------------------------------------------------------------------------- a task the fold wrote and code gives


class World(LessonWorld):
    """With the writer of kept texts, as the fold uses it (`fold_ends.py`)."""

    def __init__(self, kit_db):
        super().__init__(kit_db)
        self.texts = KeptTexts(RecordingDispatch(), self.store, clock=self.clock)

    async def kept(self, by_day=True):
        """A lesson over, with its task written and not given."""
        turn = await self.turn()
        await self.wrote(turn.lesson("open", evidence=[verdict("G01")]))
        await self.wrote(turn.lesson("close", line_ran="cut_short", stopped="outside"))
        assert await self.texts.keep(USER, SLUG, self.lessons()[-1]["id"], "homework", TASK, by_day=by_day)

    async def moved(self, state):
        [stored] = [s for s in (await self.store.sittings_since(USER, SLUG, DAY)).records if s.kept_text is not None]
        taken = replace(stored.kept_text, state=KeptState.POSTING)
        assert await self.texts.move(USER, SLUG, stored.envelope.id, stored.kept_text, taken)
        if state is not KeptState.POSTING:
            assert await self.texts.move(USER, SLUG, stored.envelope.id, taken, replace(taken, state=state))


@pytest.fixture
async def folded(kit_db):
    return await World(kit_db).begin()


async def test_the_state_says_who_gives_a_task_not_given_yet_and_nothing_of_it_once_it_is_on_record(folded):
    await folded.kept()
    note = (await folded.turn()).note
    assert "HOMEWORK · of the lesson of Mon 2027-03-08, written, not given yet: code posts it" in note and TASK in note
    turn = await folded.turn()
    await folded.wrote(turn.lesson("open", line="u1:l2"))
    assert "written, never given" in (await folded.turn()).note                  # a lesson open holds it back
    await folded.moved(KeptState.LEFT)
    assert "written, never given" in (await folded.turn()).note
    await folded.wrote(turn.lesson("report", line="u1:l1", homework=TASK))
    assert not folded.lessons()[0].get("kept_text") and "HOMEWORK" not in (await folded.turn()).note


async def test_a_post_that_broke_off_is_never_called_set_and_the_fold_hears_of_it(folded):
    async def places():
        facts = (await folded.turn()).start.programme.facts
        turns = (SimpleNamespace(number=1, words="toy", typed=False),)
        return fold_places(FoldTalk(programme=None, zone=ZONE, turns=turns, days={1: DAY}, on_record={}, facts=facts))
    await folded.kept()
    assert "written and not given yet; code gives it" in await places()
    await folded.moved(KeptState.POSTING)
    assert "nobody knows whether they have it" in (await folded.turn()).note
    assert "nobody knows whether they have it" in await places()


async def test_a_text_is_waited_for_for_a_day_and_one_kept_for_the_days_hours_a_day_longer(folded):
    await folded.kept(by_day=False)
    facts = (await folded.turn()).start.programme.facts
    kept = facts.recent_sittings[-1].kept_text
    for days, by_day, goes in ((1, False, True), (2, False, False), (2, True, True), (3, True, False)):
        assert goes_by_itself(replace(kept, by_day=by_day), replace(facts, day=DAY + timedelta(days=days))) is goes
    folded.night(2)
    assert "written, never given" in (await folded.turn()).note


def test_of_the_lessons_without_a_call_the_last_one_waiting_is_the_one_an_answer_is_of():
    first, second = lesson(DAY, homework=TASK), lesson(DAY + timedelta(days=1), homework="Toy task two")
    called = lesson(DAY + timedelta(days=2), homework=TASK, call="owed")
    today = DAY + timedelta(days=3)
    ids = first.envelope.id, second.envelope.id
    assert answered_of((first, second, called), today, ()) == ids[1]
    assert answered_of((first, second, called), today, (ids[1],)) == ids[0]
    assert answered_of((first, second, called), today, ids) == ids[1]
    assert answered_of((called,), today, ()) is None
