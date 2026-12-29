"""What only a language course says of how it goes (`domain/coaching_types/learning/strands.py`, COACHING_PLATFORM_RFC
§5.3.4, §5.6.1): the words, the forms, the kinds of work, and what of them touches an open lesson, each section on facts
alone; and the whole block of a course through its real hooks. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.anchors import Anchor, Anchors
from src.domain.coaching.extension.views import PageExtra
from src.domain.coaching.names import ClaimState
from src.domain.coaching.sitting_plan import PlanPart, SittingPlan
from src.domain.coaching.standing import Standing
from src.domain.coaching_types.learning import strands
from src.domain.coaching_types.learning.boxes import BOXES as LEARNING_BOXES
from src.domain.coaching_types.learning.views import SECTIONS
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.domain.project_registry import read_registry
from tests.support.coaching_store_kit import DAY as KIT_DAY
from tests.support.coaching_store_kit import SLUG, USER, at, drill, plan, sitting, value
from tests.support.learning_kit import DAY, WORDS, facts, lesson, word, words_file
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict

FAIL, PASS = WordResult.FAIL, WordResult.PASS
YESTERDAY = lesson(DAY - timedelta(days=1))


def _ago(days):
    return DAY - timedelta(days=days)


def _label(id_, key, days, name="shaky", **more):
    return value(id_, "learning:item_label", {"value": name, "next_check": _ago(-days), **more}, key=key)


def _evidence(kind, days, skill):
    return replace(drill(f"ev-{skill}-{days}", _ago(days)), evidence_kind=kind, fields={"skill": skill})


def _facts(*lines, labels=(), evidence=(), **over):
    rows = tuple({"id": r.record_id, **(r.fields or {})} for r in read_registry(words_file(*lines), WORDS)) if lines else ()
    kinds = {}
    for e in evidence:
        kinds[e.evidence_kind] = kinds.get(e.evidence_kind, ()) + (e,)
    extra = PageExtra(ledgers={"words": rows}, values={"learning:item_label": tuple(labels)}, evidence=kinds)
    return replace(facts(sittings=(YESTERDAY,)), standing=Standing(since=_ago(14), extra=extra, **over))


# ----------------------------------------------------------------------------- each section


def test_the_words_say_how_many_wait_which_way_it_moves_and_what_is_stuck():
    failing = tuple(HistoryEntry(_ago(20 - 2 * n), r) for n, r in enumerate((PASS, FAIL, FAIL, FAIL)))
    text = strands.words(_facts(word("W1", due=_ago(9)), word("W2", due=_ago(1), history=failing),
                                word("W3", due=_ago(-3), history=(HistoryEntry(DAY, FAIL),))))
    head, stuck, due = text.split("\n")
    assert head == ("WORDS → client/words.md · 2 due today · 2 on Thu 2027-03-04 · new in two weeks: 0 · "
                    'answered today: 1, 0 right; missed: W3 "toy W3"')
    assert stuck == '  keep failing, 1: W2 "toy W2", missed 3 times since it was first recalled'
    assert due == '  longest due first: W1 "toy W1" · W2 "toy W2"'


@pytest.mark.parametrize("marks, measure, said", [
    ((FAIL, FAIL, FAIL, PASS, FAIL, FAIL), "", "missed 5 of the last 6"),
    ((FAIL,) * 5 + (PASS,) * 7, "", None),                                      # five of the last ten once, none now
    ((PASS, FAIL, FAIL, FAIL) + (PASS,) * 10, "", None),                        # an old story: no miss among the last ten
    ((PASS, FAIL, FAIL, FAIL, PASS, FAIL, FAIL), str(_ago(5)), "missed 2 times since the last measure"),
])
def test_a_word_that_keeps_failing_shows_the_misses_its_rule_counted_and_an_old_story_is_not_told(marks, measure, said):
    history = tuple(HistoryEntry(_ago(2 * (len(marks) - n)), mark) for n, mark in enumerate(marks))
    measure = f"{measure} toy measure" if measure else ""
    text = strands.words(_facts(word("W1", due=_ago(1), history=history, measure=measure)))
    assert (f'  keep failing, 1: W1 "toy W1", {said}' in text) if said else "keep failing" not in text


def test_a_result_given_past_midnight_is_of_the_courses_day():
    """The course's day ends at 04:00, and a result is dated by the calendar: one summary speaks of one day."""
    text = strands.words(_facts(word("W1", due=_ago(-2), history=(HistoryEntry(_ago(-1), PASS),)),
                                word("W2", due=_ago(-1), history=(HistoryEntry(DAY, FAIL),))))
    assert 'answered today: 2, 1 right; missed: W2 "toy W2"' in text


def test_with_no_word_kept_nothing_is_said_of_the_words():
    opened = replace(sitting(1, DAY, box="learning:lesson"))
    for lines in ((), (word("W1", due=_ago(4), dropped=_ago(1)),)):
        assert strands.words(_facts(*lines)) == "" and strands.lesson(_facts(*lines, sittings=(opened,))) == ""


def test_a_long_list_names_the_first_and_counts_the_rest():
    text = strands.words(_facts(*(word(f"W{n}", due=_ago(n)) for n in range(1, 16))))
    assert "15 due today" in text and text.endswith('W6 "toy W6" · 5 more') and 'first: W15 "toy W15"' in text


def test_the_forms_say_the_checks_that_came_due_and_the_next_one():
    text = strands.forms(_facts(labels=(_label("v1", "G2:writing", -1), _label("v2", "G1", 0, "secure"),
                                        _label("v3", "G3", 4), _label("v4", "G4", 9), _label("v5", "G5", -9, excused=True))))
    assert text == ("FORMS → client/programme-items/ · checks due, 2: G2 (writing) shaky, since Sun 2027-03-07 · "
                    "G1 secure, since Mon 2027-03-08 · next check: G3 shaky, on Fri 2027-03-12")
    assert strands.forms(_facts()) == ""
    many = _facts(labels=tuple(_label(f"v{n}", f"G{n}", -n) for n in range(1, 31)))
    many = replace(many, standing=replace(many.standing, extra=replace(many.standing.extra, cut=("learning:item_label",))))
    assert "checks due, 30 or more: G30 " in strands.forms(many)


def test_the_forms_name_every_check_of_the_nearest_day():
    text = strands.forms(_facts(labels=(_label("v1", "G4:writing", 9), _label("v2", "G3:writing", 4),
                                        _label("v3", "G2:speaking", 4, "secure"))))
    assert text == ("FORMS → client/programme-items/ · no check due · next checks: G2 (speaking) secure, on "
                    "Fri 2027-03-12 · G3 (writing) shaky, on Fri 2027-03-12")
    many = strands.forms(_facts(labels=tuple(_label(f"v{n}", f"G{n}", 4) for n in range(10, 21))))
    assert many.count("on Fri 2027-03-12") == 8 and many.endswith("3 more")          # a long day is cut, and says so


def test_the_forms_of_the_nearest_day_are_said_as_the_least_there_are_when_the_read_ended_in_it():
    def cut(*labels):
        held = _facts(labels=labels)
        return strands.forms(replace(held, standing=replace(held.standing, extra=replace(
            held.standing.extra, cut=("learning:item_label",)))))
    near = (_label("v1", "G2", 4), _label("v2", "G3", 4))
    assert "next checks, 2 or more: G2 " in cut(*near) and "or more" not in cut(*near, _label("v3", "G4", 9))
    assert "next checks, 1 or more: G2 " in cut(near[0])


def test_the_kinds_of_work_name_the_last_day_of_each_skill_and_those_left_out():
    held = _facts(evidence=(_evidence("learning:verdict", 9, "writing"), _evidence("learning:sample", 2, "writing"),
                            _evidence("learning:error", 5, "reading")))
    first = replace(held, anchors=facts().anchors)
    assert strands.kinds_of_work(first) == ""                                       # no lesson was held yet
    begun = replace(held, anchors={"sitting": Anchors(by_step={"sitting": Anchor("s-1", _ago(1), at(_ago(1)))})})
    assert strands.kinds_of_work(begun) == ("KINDS OF WORK · last: writing Sat 2027-03-06, reading Wed 2027-03-03 · "
                                            "nothing in 14 days: speaking")
    far = replace(begun, standing=_facts(evidence=(_evidence("learning:verdict", 20, "writing"),)).standing)
    assert "writing Tue" not in strands.kinds_of_work(far)                          # read for its line, not for this


def test_what_was_not_read_is_said_and_never_shown_as_nothing():
    unread = replace(facts(words_due=7), standing=Standing(since=_ago(14)))
    assert strands.words(unread) == "WORDS → client/words.md · 7 due today"          # the day's count is its own read
    assert strands.words(replace(facts(), standing=unread.standing)).endswith("due today: not computed")
    assert strands.forms(unread) == "FORMS · checks: not computed" and strands.kinds_of_work(unread) == ""


def test_an_open_lesson_keeps_its_own_words_and_the_checks_of_its_line():
    unit = replace(plan("plan-1"), plan_kind="unit_plan", for_="u1", outline=({"items": ("G1", "F1")},))
    opened = replace(sitting(1, DAY, box="learning:lesson"), record={"words": ("W2",)})
    lines = (word("W1", due=_ago(3)), word("W2", due=_ago(-1), added=DAY))
    labels = (_label("v1", "G1:writing", -2), _label("v2", "G9", -5))
    inside = _facts(*lines, labels=labels, sittings=(opened,), plan=unit, versions=(unit,), line=opened.line)
    assert strands.lesson_forms(inside) == (
        "FORMS → client/programme-items/ · check due on this line: G1 (writing) shaky, due since Sat 2027-03-06")
    assert strands.lesson(inside) == (
        'WORDS → client/words.md · added in this lesson: W2 "toy W2" · answered today: none')
    assert strands.lesson(_facts(*lines)) == strands.lesson_forms(_facts(*lines, labels=labels)) == ""
    unread = replace(inside, standing=replace(inside.standing, extra=None))
    assert strands.lesson_forms(unread) == "FORMS → client/programme-items/ · checks: not computed"
    assert strands.lesson(unread) == "WORDS → client/words.md · today: not computed"
    ids = [s.id for s in SECTIONS]
    assert ids.index("learning:lesson") == ids.index("learning:lesson_forms") + 1                # shown together, as one was


def test_an_open_lesson_tells_of_the_words_and_the_forms_its_plan_works_on():
    unit = replace(plan("plan-1"), plan_kind="unit_plan", for_="u1", outline=({"items": ("G1",)},))
    parts = tuple(PlanPart(f"p{n}", "toy part", "Toy.", ids) for n, ids in enumerate(
        (("W1", "W2"), ("W3", "G9"), ("W8",)), start=1))
    held = replace(sitting(1, DAY, box="learning:lesson"), record={"words": ("W2", "W4")},
                   plan=SittingPlan(at(DAY), "Toy", parts))
    lines = (word("W1", due=_ago(3), history=(HistoryEntry(DAY, PASS),)), word("W2", due=_ago(0), added=DAY),
             word("W3", due=_ago(1), history=(HistoryEntry(DAY, FAIL),)), word("W4", due=_ago(-1), added=DAY),
             word("W5", due=_ago(1), history=(HistoryEntry(DAY, FAIL),)))
    labels = (_label("v1", "G1:writing", -2), _label("v2", "G9:reading", -5), _label("v3", "G7", -5))
    inside = _facts(*lines, labels=labels, sittings=(held,), plan=unit, versions=(unit,), line=held.line)
    assert strands.lesson_forms(inside) == (
        "FORMS → client/programme-items/ · check due on this line: G1 (writing) shaky, due since Sat 2027-03-06 · "
        "check due on what its plan works on: G9 (reading) shaky, due since Wed 2027-03-03")
    assert strands.lesson(inside) == (
        'WORDS → client/words.md · in its plan: W1 "toy W1", right · W2 "toy W2", no answer today · W3 "toy W3", missed · '
        'added in this lesson: W4 "toy W4" · others answered today: 1, 0 right; missed: W5 "toy W5"')
    assert set(strands.READS[1].plan_keys(("W1", "G9"))) == {f"G9:{s}" for s in ("listening", "reading", "speaking", "writing")}


@pytest.mark.parametrize("name, section", [("words", "WORDS"), ("learning:item_label", "FORMS"),
                                           ("learning:verdict", "KINDS OF WORK")])
def test_a_read_that_failed_is_said_by_its_own_section_and_the_others_stand(name, section):
    held = _facts(word("W1", due=_ago(1)), labels=(_label("v1", "G2", -1),), evidence=(_evidence("learning:sample", 2, "writing"),))
    held = replace(held, anchors={"sitting": Anchors(by_step={"sitting": Anchor("s-1", _ago(1), at(_ago(1)))})})
    held = replace(held, standing=replace(held.standing, extra=replace(held.standing.extra, unread=(name,))))
    shown = {text.split(" ·")[0].split(" →")[0]: text for text in (strands.words(held), strands.forms(held),
                                                                   strands.kinds_of_work(held))}
    assert [title for title, text in shown.items() if "not computed" in text] == [section] and len(shown) == 3


def test_nothing_is_said_of_the_last_homework_when_the_answers_were_not_read_and_the_newest_is_of_another_lesson():
    """With the answers read it waits, whatever was recorded of an earlier one."""
    set_ = lesson(_ago(1), homework="toy task")
    earlier = replace(drill("ev-9", DAY), evidence_kind="learning:homework_done", about=("toy-earlier-lesson",),
                      fields={"outcome": "partly"})
    held = replace(_facts(evidence=(earlier,)), recent_sittings=(set_,), latest_evidence={"learning:homework_done": earlier})
    assert "nothing recorded of it yet" in strands.homework(held)
    extra = replace(held.standing.extra, evidence={}, unread=("learning:homework_done",))
    unread = replace(held, standing=replace(held.standing, extra=extra))
    assert strands.homework(unread) == ""
    same_evening = replace(earlier, envelope=replace(earlier.envelope, at=set_.closed_at))
    assert "nothing recorded" in strands.homework(replace(unread, latest_evidence={"learning:homework_done": same_evening}))


def test_a_check_task_answered_badly_is_answered_and_never_called_right():
    [rule] = [a for b in LEARNING_BOXES for a in b.named.answers if a.kind == "learning:check_task"]
    assert rule.success({"task": "T1", "score": 0, "max": 10}) is None


# ----------------------------------------------------------------------------- the course as it runs


def _check_set(key, on):
    return item("set", attribute="learning:item_label", key=key, fields={"value": "shaky", "next_check": str(on)})


async def test_a_course_shows_how_it_goes_outside_a_lesson_and_only_the_line_inside_one(kit_db):
    """Through the hooks composition joins: the line begun on one evening, what it still lacks, its words and checks."""
    world = await LessonWorld(kit_db).begin([
        {"what": "Toy line one", "items": ["G01"]}, {"what": "Toy line two", "items": ["G02", "G03"], "can_dos": ["CD001"]}])
    turn = await world.turn()
    await world.wrote(turn.coaching(
        "start", item("set", attribute="availability", key="sittings", fields={"value": ["monday", "wednesday"]}),
        item("add", attribute="events", fields={"text": "Toy fair", "date": str(KIT_DAY + timedelta(days=9))}),
        item("add", attribute="how_coached", fields={"text": "Toy wish"})))
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    await world.call_in()
    world.night(1)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G02"), verdict("G03", "wrong")]))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night(2)
    invited = KIT_DAY + timedelta(days=2)                                         # its message offered the lesson
    assert await world.store.claim_day(USER, SLUG, invited, world.clock(), task="toy")
    assert await world.store.mark_day(USER, SLUG, invited, ClaimState.CLAIMED, ClaimState.STARTED)
    assert await world.store.mark_day(USER, SLUG, invited, ClaimState.STARTED, ClaimState.SENT, invited=True)
    turn = await world.turn()
    note = turn.note
    assert '  done: "Toy line one"' in note and "agreed days with no sitting in 14 days: Wed 2027-03-10" in note
    assert "next line of the unit plan in force: u1:l2" in note and "begun on 1 day: Tue 2027-03-09" in note
    assert "  toward finishing this line: right: G02 · missed: G03 · still to come: CD001" in note
    assert "WORDS → client/words.md · 1 due today" in note and "Toy fair" in note and "Toy wish" in note
    assert "the course now" not in note                                             # nothing of it was written yet
    await world.wrote(turn.lesson("open", evidence=[verdict("G03")]))
    note = (await world.turn()).note
    assert "THIS SITTING" in note
    assert "  toward finishing this line: right today: G03 · right on an earlier day: G02 · still to come: CD001" in note
    assert "Toy wish" in note and "answered today: none" in note
    assert "Toy fair" not in note and "PROGRAMME" not in note and "the last sittings" not in note


@pytest.mark.parametrize("failing", ["ledger", "evidence"])
async def test_a_failed_read_of_the_strands_leaves_the_turn_its_summary(kit_db, monkeypatch, failing):
    world = await LessonWorld(kit_db).begin()
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    await world.wrote(turn.coaching("sitting", _check_set("G01:writing", KIT_DAY)))

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(*((world.store, "evidence_since") if failing == "evidence" else (world.host.store, "read")), down)
    note = (await world.turn()).note
    assert "PROGRAMME · unit u1" in note and "next line of the unit plan in force: u1:l1" in note
    assert "checks due, 1: G01 (writing) shaky" in note                             # its own read, which did not fail
    assert ("answers: not computed" in note, "KINDS OF WORK · not computed" in note) == (failing == "evidence",) * 2
    assert ("due today: not computed" in note) == (failing == "ledger")


async def test_a_check_long_overdue_is_still_due_after_a_break(kit_db):
    """The check matters most when the learner comes back, however long ago it was set."""
    world = await LessonWorld(kit_db).begin()
    await world.wrote((await world.turn()).coaching(
        "sitting", _check_set("G01:writing", KIT_DAY + timedelta(days=5)), _check_set("G02:writing", KIT_DAY + timedelta(days=80))))
    world.night(43)
    note = (await world.turn()).note
    assert "checks due, 1: G01 (writing) shaky, since Sat 2027-03-13 · next check: G02 (writing)" in note


async def test_a_check_due_on_the_open_line_shows_however_many_were_due_before_it(kit_db):
    """After a long break more checks are overdue than the chat reads, and the open lesson is where one of them can run."""
    world = await LessonWorld(kit_db).begin()
    for first in (10, 24, 38):
        await world.wrote((await world.turn()).coaching("sitting", *(
            _check_set(f"G{n}:writing", KIT_DAY + timedelta(days=1)) for n in range(first, first + 14))))
    await world.wrote((await world.turn()).coaching("sitting", _check_set("G02:speaking", KIT_DAY + timedelta(days=9))))
    world.night(43)
    assert "checks due, 30 or more" in (await world.turn()).note
    await world.wrote((await world.turn()).lesson("open"))
    note = (await world.turn()).note
    assert "THIS SITTING" in note and "check due on this line: G02 (speaking) shaky, due since Wed 2027-03-17" in note


async def test_an_excused_item_does_not_fall_due(kit_db):
    """Excused items keep their old check dates; read, they would take the place of the checks that wait."""
    world = await LessonWorld(kit_db).begin()
    excused = item("set", attribute="learning:item_label", key="G01:writing",
                   fields={"value": "shaky", "next_check": str(KIT_DAY + timedelta(days=1)), "excused": True})
    await world.wrote((await world.turn()).coaching("sitting", excused, _check_set("G02:writing", KIT_DAY + timedelta(days=2))))
    due = await world.store.values_due(USER, SLUG, "learning:item_label", 9)
    assert [v.key for v in due.records] == ["G02:writing"]
    world.night(3)
    assert "checks due, 1: G02 (writing)" in (await world.turn()).note


async def test_a_line_begun_before_the_plan_was_revised_is_still_begun_and_named_by_its_words(kit_db):
    one, two = {"what": "Toy line one", "items": ["G01"]}, {"what": "Toy line two", "items": ["G02", "G03"]}
    world = await LessonWorld(kit_db).begin([two])
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G02")]))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night(1)
    await world.plan([one, two])
    turn = await world.turn()
    assert 'Mon 2027-03-08 · u1:l2 "Toy line two" · partial' in turn.note
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    await world.call_in()
    note = (await world.turn()).note
    assert "in force: u1:l2 " in note and "begun on 1 day: Mon 2027-03-08" in note
    assert "  toward finishing this line: right: G02 · still to come: G03" in note


async def test_a_unit_concluded_with_none_begun_is_said_and_its_lessons_keep_their_lines(kit_db):
    world = await LessonWorld(kit_db).begin([{"what": "Toy line one", "items": ["G01"]}])
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    await world.call_in()
    await world.wrote(turn.coaching("unit_end", item("set", attribute="unit_result", fields={"result": "met"}, why="toy")))
    world.night(1)
    note = (await world.turn()).note
    assert "no unit is running: unit u1 was concluded on Mon 2027-03-08, met" in note and "next line" not in note
    assert 'u1:l1 "Toy line one" · done' in note


async def test_past_midnight_the_words_and_the_course_speak_of_one_day(kit_db):
    world = await LessonWorld(kit_db).begin()
    await world.wrote(world.phrase(await world.turn(), "Toy phrase one"))
    world.clock.now += timedelta(hours=7)                                           # 01:00 of the next calendar day
    await world.wrote((await world.turn()).tool(kind="word", op="update", id="W1", result="pass"))
    note = (await world.turn()).note
    assert "today: 2027-03-08" in note and "answered today: 1, 1 right" in note


async def test_a_run_reads_the_words_file_once(kit_db, monkeypatch):
    world = await LessonWorld(kit_db).begin()
    read, seen = world.host.store.read, []

    async def counted(user_id, path):
        seen.append(path)
        return await read(user_id, path)

    monkeypatch.setattr(world.host.store, "read", counted)
    assert "PROGRAMME" in (await world.turn()).note
    assert len([path for path in seen if path.endswith("words.md")]) == 1


# ----------------------------------------------------------------------------- the stage, the levels, the pace


def test_the_course_now_is_short_and_a_lesson_keeps_of_it_only_the_slower_pace():
    [now] = [s for s in SECTIONS if s.id == "learning:now"]
    stage = value("val-1", "learning:stage", {"value": "learning-sentences"}, _ago(9))
    level = value("val-2", "learning:level", {"value": "A2"}, _ago(9), key="reading")
    pace = value("val-3", "learning:return_pace", {"value": "on"}, _ago(2))
    held = facts(stage, level, pace, words_due=4)
    head, on = "the course now:", "- return pace: on since 2027-03-06"
    stands = "- stage: learning-sentences (since 2027-02-27)"
    assert now.render(held, "chat") == "\n".join([head, stands, "- levels: reading A2", on])
    assert now.render(held, "call_review") == "\n".join([head, stands])
    assert [(s.id, s.render(held, "call_review")) for s in SECTIONS if s.render(held, "call_review")][:2] == [
        ("learning:now", f"{head}\n{stands}"), ("learning:words_due", "- words due today: 4")]       # one after the other
    inside = replace(held, standing=Standing(since=_ago(14), sittings=(sitting(1, DAY),)))
    assert now.render(inside, "chat") == f"{head}\n{on}" and now.render(facts(), "chat") == ""
    assert all(s.render(held, kind) == "" for s in SECTIONS for kind in ("reminder", "day_message"))
