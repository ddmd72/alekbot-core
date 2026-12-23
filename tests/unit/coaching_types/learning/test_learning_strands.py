"""What only a language course says of how it goes (`domain/coaching_types/learning/strands.py`, COACHING_PLATFORM_RFC
§5.3.4, §5.6.1): the words, the forms, the kinds of work, and what of them touches an open lesson, each section on facts
alone; and the whole block of a course through its real hooks. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.anchors import Anchor, Anchors
from src.domain.coaching.extension.views import PageExtra
from src.domain.coaching.standing import Standing
from src.domain.coaching_types.learning import strands
from src.domain.coaching_types.learning.views import SECTIONS
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.domain.project_registry import read_registry
from tests.support.coaching_store_kit import DAY as KIT_DAY
from tests.support.coaching_store_kit import at, drill, plan, sitting, value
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
    assert stuck == '  keep failing, 1: W2 "toy W2", missed 3 of the last 4'
    assert due == '  longest due first: W1 "toy W1" · W2 "toy W2"'


def test_a_long_list_names_the_first_and_counts_the_rest():
    text = strands.words(_facts(*(word(f"W{n}", due=_ago(n)) for n in range(1, 16))))
    assert "15 due today" in text and text.endswith('W6 "toy W6" · 5 more') and 'first: W15 "toy W15"' in text


def test_the_forms_say_the_checks_that_came_due_and_the_next_one():
    text = strands.forms(_facts(labels=(_label("v1", "G2:writing", -1), _label("v2", "G1", 0, "secure"),
                                        _label("v3", "G3", 4), _label("v4", "G4", 9), _label("v5", "G5", -9, excused=True))))
    assert text == ("FORMS → client/programme-items/ · checks due, 2: G2 (writing) shaky, since Sun 2027-03-07 · "
                    "G1 secure, since Mon 2027-03-08 · next check: G3 shaky, on Fri 2027-03-12")
    assert strands.forms(_facts()) == ""


def test_the_kinds_of_work_name_the_last_day_of_each_skill_and_those_left_out():
    held = _facts(evidence=(_evidence("learning:verdict", 9, "writing"), _evidence("learning:sample", 2, "writing"),
                            _evidence("learning:error", 5, "reading")))
    first = replace(held, anchors=facts().anchors)
    assert strands.kinds_of_work(first) == ""                                       # no lesson was held yet
    begun = replace(held, anchors={"sitting": Anchors(by_step={"sitting": Anchor("s-1", _ago(1), at(_ago(1)))})})
    assert strands.kinds_of_work(begun) == ("KINDS OF WORK · last: writing Sat 2027-03-06, reading Wed 2027-03-03 · "
                                            "nothing in 14 days: listening, speaking · no call yet")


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
    assert strands.lesson(inside) == (
        "FORMS → client/programme-items/ · check due on this line: G1 (writing) shaky, due since Sat 2027-03-06\n"
        'WORDS → client/words.md · added in this lesson: W2 "toy W2" · answered today: none')
    assert strands.lesson(_facts(*lines)) == ""
    unread = replace(inside, standing=replace(inside.standing, extra=None))
    assert strands.lesson(unread) == "WORDS → client/words.md · today: not computed"


# ----------------------------------------------------------------------------- the course as it runs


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
    world.night(1)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G02"), verdict("G03", "wrong")]))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night(2)
    turn = await world.turn()
    note = turn.note
    assert '  done: "Toy line one"' in note and "agreed days with no sitting in 14 days: Wed 2027-03-10" in note
    assert "next line of the unit plan in force: u1:l2" in note and "begun on 1 day: Tue 2027-03-09" in note
    assert "  answered: G02 · tried, not right yet: G03 · no answer yet: CD001" in note
    assert "WORDS → client/words.md · 1 due today" in note and "Toy fair" in note and "Toy wish" in note
    assert "the course now" not in note                                             # nothing of it was written yet
    await world.wrote(turn.lesson("open", evidence=[verdict("G03")]))
    note = (await world.turn()).note
    assert "THIS SITTING" in note and "  right today: G03 · answered on an earlier day: G02 · no answer yet: CD001" in note
    assert "Toy wish" in note and "answered today: none" in note
    assert "Toy fair" not in note and "PROGRAMME" not in note and "the last sittings" not in note


@pytest.mark.parametrize("failing", ["ledger", "evidence"])
async def test_a_failed_read_of_the_strands_leaves_the_turn_its_summary(kit_db, monkeypatch, failing):
    world = await LessonWorld(kit_db).begin()

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "evidence_since", down) if failing == "evidence" else monkeypatch.setattr(
        world.words, "read", down, raising=False)
    note = (await world.turn()).note
    assert "PROGRAMME · unit u1" in note and "next line of the unit plan in force: u1:l1" in note
    if failing == "evidence":
        assert "FORMS · checks: not computed" in note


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
    assert now.render(held, "call_review") == "\n".join([head, stands, "- words due today: 4"])
    inside = replace(held, standing=Standing(since=_ago(14), sittings=(sitting(1, DAY),)))
    assert now.render(inside, "chat") == f"{head}\n{on}" and now.render(facts(), "chat") == ""
    assert all(s.render(held, kind) == "" for s in SECTIONS for kind in ("reminder", "day_message"))
