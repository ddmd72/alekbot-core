"""A line of a unit's plan changed alone, and a text over its length (`domain/coaching/outline.py`, `plan_scenes.py`,
COACHING_PLATFORM_RFC §5.3.1, §5.6.2), over the shipped descriptor with its rule of a unit's lines. Every value is a marker."""
from dataclasses import replace

import pytest

from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import Modality, PlanKind
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching.write_rules import within_limits
from src.domain.coaching_types.learning.call_talk import CALL_MAX
from src.domain.coaching_types.learning.plan_scenes import scene_problems
from src.domain.text_arguments import TEXT_ARGUMENTS_KEY, declare_as_text, read_from_text, write_as_text
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import MORNING, ZONE, Clock, item
from tests.unit.coaching_types.learning.test_learning_records import ANSWER, TEXTS
from tests.unit.coaching_types.learning.test_learning_records import course as course  # noqa: F401 - the fixture
from tests.unit.coaching_types.learning.test_plan_scenes import SHIPPED
from tests.unit.coaching_types.learning.test_plan_scenes import judged as judged  # noqa: F401 - the fixture

WAY = {"talk": "Toy way", "pace": "slow"}
CALL = {"what": "Toy call line", "call": "Toy scene", "call_gives": "Toy reason", **WAY}
PRACTICE = {"what": "Toy line", "practice": "Toy scene", **WAY}
FIELDS = SHIPPED.vocabulary.plan_fields.line_fields
WORDS = "toy " * 600                                                                    # 2400 characters


def _plan(outline, **args):
    return item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True, **args)


def _attempt(number):
    """The run of one attempt at the turn `t-2`."""
    return CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=MORNING, origin="chat",
                       modality=Modality.TYPED, turn=TurnRef("t-2", 1, 0, number), turn_text=ANSWER, asked_text="Toy question one?")


async def _versions(course):  # noqa: F811
    return sorted(p.envelope.id for p in (await course.store.plans(USER, SLUG, PlanKind.UNIT_PLAN, "u1")).records)


async def _saved(course, plan="plan-1"):  # noqa: F811
    found = (await course.store.plans(USER, SLUG, PlanKind.UNIT_PLAN, "u1")).records
    return next(p for p in found if p.envelope.id == plan)


# ----------------------------------------------------------------------------- a text over its length


async def test_a_scene_too_long_is_cut_at_a_word_the_plan_stands_and_the_answer_says_how_much(judged):  # noqa: F811
    saved = await judged.write("unit_plan", _plan([PRACTICE, {**PRACTICE, "practice": WORDS}, CALL]))
    assert not saved.failed and "; in force" in saved.text, saved.text
    kept = (await _saved(judged)).outline[1]["practice"]
    assert WORDS.startswith(kept) and kept.endswith("toy") and CALL_MAX - 4 < len(kept) <= CALL_MAX
    assert ("saved with these texts cut to their field's greatest length (lines counted as sent): "
            f"line 2: of the {len(WORDS.strip())} characters of practice the first {len(kept)} fit") in saved.text
    assert "Where what was cut off matters, save a revision derived from plan-1, with in_force true, whose outline names" in saved.text
    assert "correction" not in saved.text and "whole outline" not in saved.text


async def test_a_plan_refused_for_something_else_says_what_would_be_cut_beside_it(judged):  # noqa: F811
    refused = await judged.write("unit_plan", _plan([{"what": "Toy line"}, {**CALL, "talk": WORDS}]))
    assert refused.failed and "line 1: no scene for Lelik" in refused.text and "characters of talk the first 299 fit" in refused.text


async def test_the_phrases_of_the_other_side_are_cut_between_two_of_them(judged):  # noqa: F811
    phrases = "; ".join(f"toy phrase {n:03d}" for n in range(60))
    saved = await judged.write("unit_plan", _plan([{**CALL, "to_understand": phrases}]))
    kept = (await _saved(judged)).outline[0]["to_understand"]
    assert phrases.startswith(kept + ";") and len(kept) <= 600 < len(kept) + 17 and "of to_understand the first" in saved.text


@pytest.mark.parametrize("name, sent, kept", [
    ("talk", "x" * 301, "x" * 300), ("talk", "a " + "x" * 400, "a"), ("talk", "x" * 300, "x" * 300),
    ("talk", "y" * 299 + "\n" + "x", "y" * 299), ("talk", "  " + "x" * 300, "x" * 300),
    ("to_understand", "x " * 400 + "; toy", ("x " * 300).strip()), ("to_understand", "x" * 600 + ";toy", "x" * 600),
], ids=["one-word", "short-start", "whole", "at-the-limit", "spaces-alone", "first-part-too-long", "part-that-fits"])
def test_a_cut_breaks_no_word_and_no_part_that_could_stay_whole(name, sent, kept):
    fields, cuts = within_limits(FIELDS, {name: sent, "own": sent})
    assert fields == {name: kept, "own": sent}
    assert cuts == (((name, len(kept), len(sent.strip())),) if len(kept) < len(sent.strip()) else ())


# ----------------------------------------------------------------------------- the scene rule over a changed line


async def test_one_scene_is_changed_and_the_rest_stands(judged):  # noqa: F811
    await judged.write("unit_plan", _plan([PRACTICE, PRACTICE, CALL], text="toy prose"))
    saved = await judged.write("unit_plan", _plan([{"line": 1}, {"line": 2, "practice": "Toy other scene"}, {"line": 3}],
                                                  derived_from="plan-1"), turn="t-2")
    assert not saved.failed and "missing" not in saved.text, saved.text
    plan = await _saved(judged, "plan-2")
    assert [dict(line) for line in plan.outline] == [PRACTICE, {**PRACTICE, "practice": "Toy other scene"}, CALL]
    assert plan.text == "toy prose"


async def test_a_line_left_without_a_scene_or_a_run_left_without_a_call_is_refused_as_ever(judged):  # noqa: F811
    await judged.write("unit_plan", _plan([PRACTICE, PRACTICE, CALL, PRACTICE]))
    bare = await judged.write("unit_plan", _plan([{"line": 1, "practice": None}, {"line": 3}], derived_from="plan-1"), turn="t-2")
    assert bare.failed and "line 1: no scene for Lelik" in bare.text
    run = await judged.write("unit_plan", _plan([{"line": 1}, {"line": 2}, {"line": 4}], derived_from="plan-1"), turn="t-3")
    assert run.failed and "lines 1 to 3: no call among them" in run.text


async def test_a_wish_the_base_cites_goes_on_lifting_the_run_however_it_was_cited(judged):  # noqa: F811
    wish = item("add", attribute="how_coached", fields={"text": "Toy: no calls"}, **{"as": "w"})
    first = await judged.write("unit_plan", wish, _plan([PRACTICE] * 4, cites=["$w"]))
    assert not first.failed, first.text
    changed = [{"line": 1, "practice": "Toy other scene"}, {"line": 2}, {"line": 3}, {"line": 4}]
    saved = await judged.write("unit_plan", _plan(changed, derived_from="plan-1", cites=["note-1"]), turn="t-2")
    assert not saved.failed, saved.text
    assert (await _saved(judged, "plan-2")).cites == ("how_coached:wish-1=val-1", "note-1")


async def test_a_wish_taken_back_lifts_nothing_in_the_next_version(judged):  # noqa: F811
    wish = item("add", attribute="how_coached", fields={"text": "Toy: no calls"}, **{"as": "w"})
    await judged.write("unit_plan", wish, _plan([PRACTICE] * 4, cites=["$w"]))
    ended = await judged.write("unit_plan", item("set", attribute="how_coached", key="wish-1",
                                                 fields={"status": "ended"}, why="correction: toy, calls are wanted"), turn="t-2")
    assert not ended.failed, ended.text
    refused = await judged.write("unit_plan", _plan([{"line": n} for n in (1, 2, 3)], derived_from="plan-1"), turn="t-3")
    assert refused.failed and "lines 1 to 3: no call among them" in refused.text


async def test_a_practice_turned_into_a_call_is_told_to_send_the_practice_as_null(judged):  # noqa: F811
    await judged.write("unit_plan", _plan([PRACTICE, PRACTICE]))
    change = {"line": 1, "call": "Toy scene", "call_gives": "Toy reason"}
    refused = await judged.write("unit_plan", _plan([change, {"line": 2}], derived_from="plan-1"), turn="t-2")
    assert refused.failed and "line 1: both call and practice" in refused.text
    assert "a new line is sent without it, and beside line, where the field the line had stays by itself, it is sent as null" in refused.text
    saved = await judged.write("unit_plan", _plan([{**change, "practice": None}, {"line": 2}], derived_from="plan-1"), turn="t-3")
    assert not saved.failed and dict((await _saved(judged, "plan-2")).outline[0]) == CALL | {"what": "Toy line", "call_gives": "Toy reason"}


@pytest.fixture
async def before(judged):  # noqa: F811
    """A plan in force from before the rule: five lines and no scene."""
    older = CoachingRegistry.build([TypeRegistration(replace(SHIPPED, unit_plan_rule=None), TypeAssets(TEXTS, TEXTS))])
    new, judged.writes = judged.writes, CoachingWriteService(judged.store, older, AfterWriteDispatch({}).dispatch, clock=Clock())
    assert not (await judged.write("unit_plan", _plan([{"what": f"Toy line {n}"} for n in range(1, 6)]))).failed
    judged.writes = new
    return judged


async def test_the_lines_of_a_plan_older_than_the_rule_do_not_block_the_change_of_another(before):
    entries = [{"line": 1}, {"line": 2, "practice": "Toy scene", **WAY}, {"line": 3}, {"line": 4}, {"line": 5}]
    saved = await before.write("unit_plan", _plan(entries, derived_from="plan-1"), turn="t-2")
    assert not saved.failed and "; in force" in saved.text, saved.text
    again = await before.write("unit_plan", _plan([{"line": 2}, {"line": 4}, {"line": 5}], derived_from="plan-2"), turn="t-3")
    assert not again.failed, again.text                         # so it is with the version made from it


async def test_a_turn_run_again_is_answered_with_the_version_its_first_attempt_made_from_such_a_plan(before):
    change = _plan([{"line": 1}, {"line": 2, "practice": "Toy scene", **WAY}, {"line": 3}], derived_from="plan-1")
    first, second = [await before.writes.write(_attempt(n), {"step": "unit_plan", "records": [change]}) for n in (1, 2)]
    assert "written as" in first.text and "plan-2" in first.written, first.text
    assert not second.failed and "plan-2" in second.text and second.written == (), second.text
    assert (await _versions(before)) == ["plan-1", "plan-2"]


async def test_a_line_changed_without_getting_a_scene_is_judged(before):
    refused = await before.write("unit_plan", _plan([{"line": 1}, {"line": 2, "items": ["G01"]}], derived_from="plan-1"), turn="t-2")
    assert refused.failed and "line 2: no scene for Lelik" in refused.text and "line 1" not in refused.text


async def test_the_lines_of_a_plan_not_in_force_are_judged(before):
    other = await before.write("unit_plan", _plan([PRACTICE]), turn="t-2")
    assert not other.failed
    refused = await before.write("unit_plan", _plan([{"line": 1}], derived_from="plan-1"), turn="t-3")
    assert refused.failed and "line 1: no scene for Lelik" in refused.text


def test_standing_lines_without_a_scene_end_a_run_and_those_with_one_count_in_it():
    bare, short, call = {"what": "Toy"}, {"practice": "Toy"}, {"call": "Toy", "call_gives": "Toy"}
    assert scene_problems([bare, short, bare, short, short], (), {1, 3}) == ()
    assert scene_problems([short, short, short, call], (), {1, 2, 3})[0].startswith("lines 1 to 3: no call among them")
    assert scene_problems([bare, short, short, short], (), {1})[0].startswith("lines 2 to 4: no call among them")


# ----------------------------------------------------------------------------- the declaration, and arguments sent as text


async def test_the_entries_survive_a_call_whose_list_came_as_text(judged):  # noqa: F811
    declared = build_coaching_declaration(SHIPPED)
    names = declared[TEXT_ARGUMENTS_KEY]
    assert '"line": {"type": "integer"' in declare_as_text(declared["parameters"], names)["properties"]["records"]["description"]
    await judged.write("unit_plan", _plan([PRACTICE, {**CALL, "to_understand": "toy one; toy two"}]))
    sent = _plan([{"line": 2, "to_understand": None, "call": "Toy other"}, {"line": 1}], derived_from="plan-1")
    text = write_as_text({"records": [sent]}, names)
    assert isinstance(text["records"], str)
    read, unread = read_from_text(text, names)
    saved = await judged.write("unit_plan", *read["records"], turn="t-2")
    assert unread == () and not saved.failed, saved.text
    assert [dict(line) for line in (await _saved(judged, "plan-2")).outline] == [{**CALL, "call": "Toy other"}, PRACTICE]
