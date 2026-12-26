"""Where the record may lack something of a folded talk, as code tells the fold (`fold_places.py`, COACHING_PLATFORM_RFC
§5.7): each place with the number of its turn, and nothing named that could not be written."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.extension.views import PageExtra
from src.domain.coaching.standing import Standing
from src.domain.coaching_types.learning.fold_gaps import MISTAKE_GAP, Shelf, lacks
from src.domain.coaching_types.learning.fold_places import fold_places, phrases_of
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from tests.support.coaching_store_kit import plan
from tests.support.fold_talk_kit import evidence, row, talk
from tests.support.learning_kit import DAY, lesson, word

SAY = row(word("W1", text="toy uno"))
HEAR = row(word("W2", text="what is toy"), use="recognise", meaning="meaning two")
OLD = DAY - timedelta(days=3)


def _of_line(line, held, *turns, rows=(), open_=False):
    unit = replace(plan("plan-1"), plan_kind="unit_plan", for_="u1", outline=(line,))
    standing = Standing(since=OLD, sittings=(held,), plan=unit, versions=(unit,), extra=PageExtra())
    return fold_places(talk(*(turns or [("hi", "Hello.")]), rows=rows, standing=standing,
                            recent_sittings=() if open_ else (held,)))


def _place(text, start):
    return next((line[2:] for line in text.split("\n") if line.startswith(f"- {start}")), None)


def test_a_due_phrase_in_their_words_is_named_with_its_turn():
    said = fold_places(talk(("hi", "What is toy?"), ("a toy uno", "Yes."), rows=(SAY, HEAR)))
    assert _place(said, "kept phrases") == (
        'kept phrases that were due, with no result of that day, and what they wrote may show them known: '
        'W1 "toy uno" (turn 2), W2 "what is toy", to recognise (turn 2)')


@pytest.mark.parametrize("line, turns", [
    (word("W1", text="toy uno", due=DAY + timedelta(days=1)), [("toy uno", "")]),
    (word("W1", text="toy uno", history=(HistoryEntry(DAY, WordResult.FAIL),)), [("toy uno", "")]),
    (word("W1", text="toy uno", parked_until=DAY + timedelta(days=9)), [("toy uno", "")]),
    (word("W1", text="toy uno"), [("hi", "Say toy uno."), ("toy uno", "")]),
    (word("W1", text="toy uno"), [("toy uno", "", DAY, False)])])
def test_a_phrase_with_nothing_to_write_is_not_named(line, turns):
    assert _place(fold_places(talk(*turns, rows=(row(line),))), "kept phrases") is None


def test_the_typed_messages_with_no_evidence_are_given_by_number_and_a_mistake_without_an_id_is_left_to_the_gaps():
    held = {2: (evidence("ev-4", "error", "two", 2),), 5: (evidence("ev-5", "error", "five", 5, mistake="TX1"),)}
    of = talk(("one", ""), ("two", ""), ("three", ""), ("four", ""), ("five", ""), ("", "Day."),
              ("seven", "", DAY, False), ("eight", ""), held=held)
    said = fold_places(of)
    assert _place(said, "typed messages") == "typed messages of theirs from which no evidence was taken: 1, 3-4, 8"
    # A mistake without an id is put right now, not only passed by (decisions/fold_puts_the_record_right.md)
    assert _place(said, "mistakes") is None and "ev-4" not in said and "ev-5" not in said
    of = replace(of, evidence=tuple(e for some in held.values() for e in some))
    assert [lack.gap.id for lack in lacks(of, CourseThings(()), Shelf()) if lack.gap.kind == MISTAKE_GAP] == ["ev-4"]


def test_what_the_other_side_says_on_the_line_is_held_against_what_is_kept():
    added = [row(word(f"W{n}", added=DAY), use=use) for n, use in ((3, "say"), (4, "say"), (5, "recognise"))]
    said = _of_line({"to_understand": "What is toy?; Which toy;Which toy; "}, lesson(DAY), rows=(HEAR, *added))
    assert _place(said, "phrases added") == f"phrases added on Mon {DAY}: 3, of them to recognise: 1"
    assert _place(said, "what the other side") == 'what the other side says on the lesson\'s line and is not kept: "Which toy"'
    bare = _of_line({"what": "Toy line"}, lesson(DAY))
    assert _place(bare, "what the other side") is None and _place(bare, "phrases added").endswith("0, of them to recognise: 0")


def test_homework_the_line_names_and_no_record_holds_is_told_though_the_line_is_done():
    line = {"homework": "Write two\n toy lines."}
    assert _place(_of_line(line, lesson(DAY)), "the lesson of") == (
        f'the lesson of Mon {DAY} has no homework on record, and its line names some, "Write two toy lines.": no record '
        'to write, since they may not have been told of it')
    assert _place(_of_line(line, replace(lesson(DAY), status=lesson(DAY).status.OPEN), open_=True), "the lesson of")
    assert _place(_of_line(line, lesson(DAY, homework="toy")), "the lesson of") is None
    assert _place(_of_line({"what": "Toy line"}, lesson(DAY)), "the lesson of") is None
    assert _place(_of_line(line, lesson(OLD)), "the lesson of") is None                      # an earlier fold told it


@pytest.mark.parametrize("named, record", [
    ("none", {}), ("None: a toy evening is long enough", {}), ("no homework", {}),
    ("Write two toy lines.", {"homework": "none"}), ("Write two toy lines.", {"homework": "None wanted tonight"})])
def test_a_line_that_names_none_and_a_record_that_says_none_was_wanted_lack_no_homework(named, record):
    assert _place(_of_line({"homework": named}, lesson(DAY, **record)), "the lesson of") is None


def test_a_talk_without_a_word_of_theirs_has_no_list_and_one_with_nothing_found_says_so():
    assert fold_places(talk(("", "Good morning."), rows=(SAY,))) == ""
    assert fold_places(talk(("hi", "Hello.", DAY, False))).endswith("Code found no such place; what stands in other words it cannot see.")


@pytest.mark.parametrize("value, found", [
    ("one; two\ntwo ;", ("one", "two")), (["one", " two  x "], ("one", "two x")), (None, ()), (7, ()), ("", ())])
def test_the_phrases_of_a_line_read_from_a_text_or_a_list(value, found):
    assert phrases_of(value) == found
