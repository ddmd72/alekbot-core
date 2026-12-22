"""`kept_call`: the learner's own lines of a kept call file, which alone a review may quote, and the part that carries
the call's task. Every line is a marker, never speech."""
from datetime import datetime, timezone

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching.quote import NO_MATCH, QuoteSpan, find_quote
from src.domain.coaching_types.learning.kept_call import CallTask, learner_lines, longest_line, task_of, with_task
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_call_review_texts import MUST_SAY_HEADING, TASK_HEADING, with_must_say

START = datetime(2025, 8, 10, 14, 5, tzinfo=timezone.utc)
TASK = CallTask('Toy task "one", said twice', SittingLine("pln-3", 2, "u1", 1, "u1:l7"))
WORDS = (MustSayWord("W1", "toy word"),)


def _file(*entries, task=None, title="Toy call"):
    text = render_call_text_file(title, START, 60, "", [CallTextEntry(*e) for e in entries])
    return with_must_say(with_task(text, task), WORDS)


def test_the_partners_words_cannot_be_quoted_whatever_they_look_like():
    partner = ["Partner marker one", "> Partner marker two", "--- > Partner marker three", ">Partner marker four",
               f"{TASK_HEADING} > Partner marker five", "Partner marker six\n> Partner marker seven"]
    text = _file(*(("Learner marker", said) for said in partner), task=TASK, title="> Partner marker eight")
    lines = learner_lines(text)
    assert lines == "\n".join(["Learner marker"] * len(partner))
    for said in ("Partner marker", *partner):
        assert find_quote(lines, said) == NO_MATCH and find_quote(text, said) != NO_MATCH
    for said in partner:
        assert " ".join(said.split()) in text.replace("\\>", ">")          # the file still holds the reply, as it reads


def test_a_quote_counts_within_the_learners_lines_with_the_partners_between_them():
    text = _file(("Learner marker one", "Partner marker"), ("", "A code note"), ("Learner > marker two", "…"))
    lines = learner_lines(text)
    assert lines == "Learner marker one\nLearner > marker two"
    found = find_quote(lines, "learner > marker TWO")
    assert isinstance(found, QuoteSpan) and lines[found.start:found.end] == "Learner > marker two"


@pytest.mark.parametrize("text", ["", "# Toy call\n\n> not a line of the call\n", _file(("", "Partner marker"))],
                         ids=["empty", "no-body", "only-the-partner"])
def test_a_file_where_the_learner_said_nothing_has_no_lines(text):
    assert learner_lines(text) == ""


def test_the_task_reads_back_from_the_file_and_the_file_without_one_is_as_it_was():
    assert task_of(_file(("a", "b"), task=TASK)) == TASK
    plain = render_call_text_file("Toy call", START, 60, "", [CallTextEntry("a", "b")])
    assert with_task(plain, None) == plain and task_of(with_must_say(plain, WORDS)) is None


def test_no_words_said_in_the_call_make_a_task():
    line = '- u9:l9 (pln-9, version 9, attempt 9): "Spoken marker"'
    spoken = [("---", TASK_HEADING), ("", line), (f"--- {TASK_HEADING} {line}", f"---\n\n{TASK_HEADING}\n\n{line}"),
              ("", MUST_SAY_HEADING)]
    assert task_of(_file(*spoken)) is None
    assert task_of(_file(*spoken, task=TASK)) == TASK


def test_a_file_that_was_not_finished_names_no_task():
    assert task_of(with_task(render_call_text_file("Toy call", START, 60, "", [CallTextEntry("a", "b")]), TASK)) is None


@pytest.mark.parametrize("line", [
    "u1:l7: no stamp", '- u1:l7 (pln-3, version 2, attempt 1): "open',
    '- u1:l7 (pln-3, version 2, attempt 1): "a" b"', '- u1:l7 (pln-3, version two, attempt 1): "a"'])
def test_a_part_in_another_form_names_no_task(line):
    text = _file(("a", "b"), task=TASK)
    ours = next(row for row in text.split("\n") if row.startswith("- u1:l7"))
    assert task_of(text.replace(ours, line)) is None


@pytest.mark.parametrize("change", [{"text": ""}, {"text": 1}, {"line": ""}, {"plan": None}, {"version": "2"},
                                    {"attempt": True}])
def test_a_task_record_of_any_other_shape_is_none(change):
    assert CallTask.from_record(TASK.to_record()) == TASK
    assert CallTask.from_record({**TASK.to_record(), **change}) is None and CallTask.from_record("t") is None


@pytest.mark.parametrize("lines, stands", [
    ("aa\nbbbb\ncc", "bbbb"), ("aaaa\nbb\nAAAA", "bb"), ("aa\nbb", "aa"), ("aa\naa", "aa\naa"), ("", "")])
def test_the_line_that_stands_for_a_call_is_the_longest_said_once(lines, stands):
    assert longest_line(lines) == stands
