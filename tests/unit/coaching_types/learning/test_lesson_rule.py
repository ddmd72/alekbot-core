"""The lesson's rule (COACHING_PLATFORM_RFC §5.5.5; `lesson_rule.py`): the rows of its table, over hand-made views."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from src.domain.coaching.api import Flag, Outcome, SittingLine, SittingView
from src.domain.coaching_types.learning.lesson_rule import LESSON_RULE, missing

DAY = date(2027, 3, 8)
LINES = ("u1:l1", "u1:l2", "u1:l3")
LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")


def seen(kind="learning:verdict", **fields):
    return SimpleNamespace(id="ev", kind=kind, fields=fields, about=(), at=datetime(2027, 3, 8, tzinfo=timezone.utc))


def view(*evidence, items=("A", "B"), ran=None, closer="tutor", earlier=(), line=LINE, **record):
    held = {**record, **({"ran": ran} if ran else {})}
    return SittingView(box="learning:lesson", origin="chat", performed_on=DAY, line=line,
                       line_fields={"items": list(items)} if items else {}, lines=LINES, evidence=tuple(evidence),
                       report={}, record=held, closer=closer,
                       earlier=tuple(SimpleNamespace(record={"items": taught}) for taught in earlier))


A, B = seen(item="A", verdict="right"), seen(item="B", verdict="wrong")


@pytest.mark.parametrize("given, outcome, items, flags", [
    (view(A, B, ran="yes"), "done", ("A", "B"), ()),                                    # wrong is taught too
    (view(A, ran="yes"), "partial", ("A",), (Flag.YES_KEPT_PARTIAL,)),
    (view(A, ran="yes", earlier=[("B",)]), "done", ("A",), ()),
    (view(ran="yes", earlier=[("A",), ("B",)]), "partial", None, (Flag.YES_KEPT_PARTIAL,)),     # nothing tonight
    (view(seen(item="Z"), ran="yes", earlier=[("A", "B")]), "partial", None, (Flag.YES_KEPT_PARTIAL,)),
    (view(A, B, ran="cut_short"), "partial", ("A", "B"), ()),
    (view(A, B), "partial", ("A", "B"), ()),                                            # nothing said is no yes
    (view(A, ran="yes", closer=None), "partial", ("A",), (Flag.YES_KEPT_PARTIAL,)),     # an amendment
    (view(A, B, ran="yes", closer=None), "done", ("A", "B"), ()),
])
def test_the_tutors_close_is_done_only_with_a_yes_and_an_answer_for_every_item(given, outcome, items, flags):
    verdict = LESSON_RULE.judge(given)
    assert (verdict.outcome.value, verdict.record["items"], tuple(verdict.flags)) == (outcome, items, flags)


@pytest.mark.parametrize("answer", [
    seen("learning:can_do_attempt", can_do="A", help="not_done"), seen("learning:task_step", can_do="A", help="alone"),
    seen("learning:error", item="A"), seen("learning:check_task", task="A"),
])
def test_an_attempt_at_the_items_can_do_or_task_answers_it_managed_or_not(answer):
    assert missing(view(answer)) == ("B",)
    assert LESSON_RULE.judge(view(answer, items=("A",), ran="yes")).outcome is Outcome.DONE


@pytest.mark.parametrize("line", [LINE, "trial"])
def test_a_line_that_names_no_item_needs_one_piece_of_the_learners_work_and_homework_is_none(line):
    done = LESSON_RULE.judge(view(seen("learning:sample", skill="writing"), items=(), ran="yes", line=line))
    named = LESSON_RULE.judge(view(A, items=(), ran="yes", line=line))
    homework = LESSON_RULE.judge(view(seen("learning:homework_done", outcome="done"), items=(), ran="yes", line=line))
    assert (done.outcome, done.record["items"]) == (Outcome.DONE, None)
    assert named.record["items"] == ("A",)          # what was answered is on the record
    assert (homework.outcome, homework.flags) == (Outcome.PARTIAL, (Flag.YES_KEPT_PARTIAL,))


@pytest.mark.parametrize("given, outcome, ran", [
    (view(A, B, closer="sheet"), "done", "yes"), (view(A, B, closer=None, ran="yes"), "done", "yes"),
    (view(A, B, closer=None, ran="cut_short"), "partial", "cut_short"),
])
def test_the_sheet_ends_an_answered_line_until_an_amendment_says_it_was_cut_short(given, outcome, ran):
    verdict = LESSON_RULE.judge(given)
    assert verdict.outcome.value == outcome and {**given.record, **verdict.record}["ran"] == ran
    assert verdict.record["items"] == ("A", "B")


@pytest.mark.parametrize("given, outcome, ran", [
    (view(A, B, ran="yes", closer="day_end"), "partial", "cut_short"), (view(closer="day_end"), "unknown", None),
    (view(closer="day_end", words=("W1",)), "partial", "cut_short"), (view(closer="pause"), "partial", "cut_short"),
])
def test_a_days_end_and_a_pause_never_finish_a_line_and_keep_what_it_holds(given, outcome, ran):
    verdict = LESSON_RULE.judge(given)
    assert (verdict.outcome.value, verdict.record.get("ran")) == (outcome, ran)
    assert verdict.record["items"] == (("A", "B") if given.evidence else None)


@pytest.mark.parametrize("given, after", [
    (view(), "u1:l2"), (view(next_line="u1:l3"), "u1:l3"), (view(next_line="u9:l1"), "u1:l2"),
    (view(line=SittingLine("plan-1", 1, "u1", 1, "u1:l3")), None), (view(line="trial"), None),
    (view(line=SittingLine("plan-0", 1, "u0", 1, "u0:l1")), None),
])
def test_the_line_after_is_the_named_one_else_the_plans_next(given, after):
    assert LESSON_RULE.advance(given, LESSON_RULE.judge(given)) == after


def test_the_can_dos_taught_are_the_ones_answered_and_cleared_when_none_was():
    assert LESSON_RULE.judge(view(seen("learning:can_do_attempt", can_do="CD1"))).record["can_dos"] == ("CD1",)
    assert LESSON_RULE.judge(view(A, can_dos=("CD1",))).record["can_dos"] is None


@pytest.mark.parametrize("given, outcome, items, flags", [
    (view(A, B, closer="sheet"), "done", ("A", "B"), ()), (view(A, closer="sheet", earlier=[("B",)]), "done", ("A",), ()),
    (view(A, closer="sheet"), "partial", ("A",), (Flag.YES_KEPT_PARTIAL,)),
    (view(closer="sheet", words=("W1",)), "partial", None, (Flag.YES_KEPT_PARTIAL,)),     # a phrase answers no item
    (view(items=(), closer="sheet", words=("W1",)), "done", None, ()),
    (view(items=(), ran="yes", words=("W1",)), "done", None, ()),
    (view(items=(), closer="sheet"), "partial", None, (Flag.YES_KEPT_PARTIAL,)),
])
def test_the_sheet_says_the_line_was_run_and_nothing_more_and_a_phrase_covers_a_line_without_items(
        given, outcome, items, flags):
    verdict = LESSON_RULE.judge(given)
    assert (verdict.outcome.value, verdict.record["items"], tuple(verdict.flags)) == (outcome, items, flags)
    assert {**given.record, **verdict.record}["ran"] == "yes"


@pytest.mark.parametrize("fields, answer, taken", [
    ({"items": ["A"]}, A, True), ({"items": ["A"]}, B, False), ({"can_dos": ["CD1"]}, seen(can_do="CD1"), True),
    ({"items": ["A"], "check_tasks": ["T1"]}, seen(task="T1"), True), ({"items": ["A"]}, seen(skill="writing"), True),
    ({"what": "Toy line"}, A, False), ({"what": "Toy line"}, seen(skill="writing"), True),
])
def test_a_line_takes_what_it_names_and_what_names_nothing(fields, answer, taken):
    assert LESSON_RULE.takes(fields, answer) is taken
