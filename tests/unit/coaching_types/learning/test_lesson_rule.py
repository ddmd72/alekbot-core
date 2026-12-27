"""What Learning declares of a lesson's line (COACHING_PLATFORM_RFC §5.5.5; `lesson_rule.py`), judged by the kernel's
rule over it: hand-made views of the lesson's own box. The rule itself is `tests/unit/coaching/test_coaching_line_rule.py`'s."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from src.domain.coaching.api import Flag, Outcome, SittingLine, SittingView, missing_things
from src.domain.coaching_types.learning.boxes import LESSON_BOX
from src.domain.coaching_types.learning.lesson_rule import LESSON_THINGS, CourseThings, LabelOf, beside, counts, is_word
from tests.unit.coaching_types.learning.test_learning_records import LEARNING

DAY = date(2027, 3, 8)
LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
NAMED = {"items": ["G01"], "can_dos": ["CD001"], "check_tasks": ["CHK01"]}
RULE = LESSON_BOX.rule


def seen(kind="verdict", id_="ev", **fields):
    return SimpleNamespace(id=id_, kind=f"learning:{kind}", fields=fields, about=(),
                           at=datetime(2027, 3, 8, tzinfo=timezone.utc))


def view(*evidence, named=None, closer="tutor", before=(), line=LINE, **record):
    return SittingView(box="learning:lesson", origin="chat", performed_on=DAY, line=line,
                       line_fields=NAMED if named is None else named, lines=("u1:l1", "u1:l2"),
                       evidence=tuple(evidence), report={}, record=record, before=tuple(before), closer=closer)


ITEM, CAN_DO, TASK = seen(item="G01", verdict="right"), seen("can_do_attempt", can_do="CD001", help="alone"), seen("check_task", task="CHK01")


@pytest.mark.parametrize("answers, before, lacks", [
    ((ITEM, CAN_DO, TASK), (), ()), ((ITEM,), (), ("CD001", "CHK01")), ((ITEM, TASK), (), ("CD001",)),
    ((CAN_DO,), (ITEM, TASK), ()),                                                  # an evening of the line before this one
    ((seen(item="G01", verdict="wrong"), seen("task_step", can_do="CD001", help="not_done"), TASK), (), ()),
    ((seen("error", item="G01"), CAN_DO, TASK), (), ()),                            # a wrong answer goes through it too
    ((seen(item="G02", verdict="right"),), (), ("G01", "CD001", "CHK01")),
])
def test_a_line_is_done_once_every_item_can_do_and_check_task_it_names_was_tried(answers, before, lacks):
    given = view(*answers, before=before, ran="yes")
    verdict = RULE.judge(given)
    assert missing_things(LESSON_BOX, given) == lacks
    assert (verdict.outcome, verdict.flags) == ((Outcome.PARTIAL, (Flag.YES_KEPT_PARTIAL,)) if lacks else (Outcome.DONE, ()))


@pytest.mark.parametrize("answer, right", [
    (seen(item="G01", verdict="right"), True), (seen(item="G01", verdict="wrong"), False), (seen("error", item="G01"), False),
    (seen("can_do_attempt", can_do="CD001", help="alone"), True), (seen("task_step", can_do="CD001", help="with_help"), True),
    (seen("can_do_attempt", can_do="CD001", help="not_done"), False), (seen("check_task", task="CHK01", score=1), None),
    (seen("sample", skill="writing"), None),
])
def test_what_is_a_success_is_said_by_the_evidences_own_value(answer, right):
    given = [a.success(answer.fields) for a in LESSON_THINGS.answers if a.kind == answer.kind]
    assert given == ([] if answer.kind == "learning:sample" else [right])           # work that names nothing answers none


@pytest.mark.parametrize("closer, record, outcome, ran", [
    ("tutor", {"ran": "yes"}, "done", None), ("tutor", {"ran": "cut_short"}, "partial", None), ("tutor", {}, "partial", None),
    ("tutor", {"ran": "yes", "call": "in"}, "done", None), ("tutor", {"ran": "yes", "call": "owed"}, "partial", None),
    *((closer, record, outcome, "yes") for closer in ("sheet", "fold", "day_end") for record, outcome in (
        ({}, "done"), ({"call": "in"}, "done"), ({"call": "owed"}, "partial"))),
])
def test_the_tutors_word_or_after_a_closer_that_judges_nothing_the_answers_finish_a_line(closer, record, outcome, ran):
    """The phrase sheet is such a closer: code sends it into a silence too. The word it leaves out is the rule's to write."""
    verdict = RULE.judge(view(ITEM, CAN_DO, TASK, closer=closer, **record))
    assert (verdict.outcome.value, verdict.record.get("ran"), verdict.flags) == (outcome, ran, ())
    assert [verdict.record[name] for name in LESSON_THINGS.line_fields] == [["G01"], ["CD001"], ["CHK01"]]
    lacks = RULE.judge(view(ITEM, closer="sheet"))
    assert (lacks.outcome, lacks.flags) == (Outcome.PARTIAL, ())        # it is no yes, so none was kept back


@pytest.mark.parametrize("line", [LINE, "trial"])
@pytest.mark.parametrize("answers, record, done", [
    ((seen("sample", skill="writing"),), {}, True), ((ITEM,), {}, True), ((), {"words": ("W1",)}, True),
    ((), {"phrases": "toy phrase"}, True), ((seen("homework_done", outcome="done"),), {}, False),   # of the lesson before
    ((), {"homework": "toy task"}, False), ((), {}, False),
])
def test_a_line_that_names_nothing_and_the_trial_need_one_piece_of_the_learners_work(line, answers, record, done):
    assert (RULE.judge(view(*answers, named={}, line=line, ran="yes", **record)).outcome is Outcome.DONE) is done


def test_what_a_call_answered_beside_the_line_is_told_and_only_work_on_the_line_counts():
    given = view(seen(id_="a", item="G01"), seen(id_="b", item="G07"), seen("homework_done", id_="c", outcome="done"),
                 seen("sample", id_="d", skill="writing"))
    assert beside(given, ("a", "b", "c", "d")) == ("G07",) and beside(given, ("a",)) == ()
    assert [counts(given, (i,)) for i in "abcd"] == [True, False, False, True] and not counts(given, ())
    free = view(seen(id_="b", item="G07"), named={})
    assert beside(free, ("b",)) == () and counts(free, ("b",))                  # any answer is work on a line of no names


@pytest.mark.parametrize("language, known", [("es", ("G28", "G29", "F37", "F01")), ("other", None), (None, None)])
def test_a_can_do_rests_on_the_items_the_courses_own_pack_says_it_uses(language, known):
    things = LEARNING.sitting_box.named.open_points.rests_on
    value = SimpleNamespace(fields={"value": language}) if language else None
    rests = things(SimpleNamespace(value=lambda name: value if name == "learning:language" else None))
    assert rests.get("CD001") == known
    assert not {i for i in rests if not i.startswith("CD")}         # the packs say it of can-dos alone


def test_every_id_a_can_do_uses_is_vouched_for_its_spelling_rules_too():
    things = LEARNING.sitting_box.named.open_points.rests_on
    used = {i for pack in things.packs for c in pack.can_dos if not c.retired for i in c.uses}
    assert used <= set(things.ids) and {i for i in used if i.startswith("OR")}
    assert not any(i.startswith(("FN", "NE", "NG", "TG", "XL")) for i in things.ids)     # lists nobody teaches from


def test_a_typical_mistake_withdrawn_from_the_pack_may_still_be_named():
    """A running course teaches from its own copy, which may still hold it; its list is made from that copy alone."""
    kept, gone = (SimpleNamespace(id=i, retired=why) for i, why in (("XL001", ""), ("XL002", "toy reason")))
    assert CourseThings((SimpleNamespace(errors=(kept, gone)),)).mistakes == ("XL001", "XL002")


def test_the_ids_vouched_for_are_what_the_packs_teach_and_a_word_is_the_ledgers():
    things = LEARNING.sitting_box.named.open_points.rests_on
    assert {"G01", "CD001", "CHK01"} <= set(things.ids) and not any(is_word(i) for i in things.ids)
    retired = {r.id for pack in things.packs for r in (*pack.items, *pack.can_dos, *pack.checks) if r.retired}
    assert not retired & set(things.ids)
    assert [is_word(i) for i in ("W1", "W12", "w1", "W", "G01", "W1x")] == [True, True, False, False, False, False]


def _spoken(language):
    value = SimpleNamespace(fields={"value": language})
    return SimpleNamespace(value=lambda name: value if name == "learning:language" else None)


def test_two_packs_may_give_one_id_to_two_mistakes_and_only_the_courses_own_is_asked():
    things = CourseThings(tuple(SimpleNamespace(code=code, errors=(SimpleNamespace(id="XL001", item=item, retired=""),))
                                for code, item in (("es", "G01"), ("other", "G07"))))
    assert [things.mistaken_items(_spoken(code)) for code in ("es", "other", "third")] == [
        {"XL001": "G01"}, {"XL001": "G07"}, {}]
    of, made = LabelOf(things), {"mistake": "XL001", "skill": "writing"}
    assert of("G01:writing", made, _spoken("es")) and not of("G07:writing", made, _spoken("es"))
    assert of("G07:writing", made, _spoken("other")) and not of("G01:writing", made, _spoken("other"))
    assert of("G01:writing", {"item": "G01", "skill": "writing"}, _spoken("third"))         # an item needs no pack
