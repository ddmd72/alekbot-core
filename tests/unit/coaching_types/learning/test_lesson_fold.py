"""What a Learning course gives the fold of its conversation (COACHING_PLATFORM_RFC §5.7 hook 8): whole evenings of a
course through `learner_record`, and the hook composition builds, over the store kit. What the kernel does in every case is
`tests/unit/coaching/test_coaching_fold_records.py`; here is that Learning's own facts and words reach the fold, and that
its `FOLD.md` speaks of what the fold is given. Every value is a marker."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.coaching_setup import ServicesDeps, coaching_fold_records, learning_services
from src.domain.coaching_hooks import FoldMoment
from src.domain.coaching_types.learning.learning_signal import SignalKind as Kind
from src.domain.project_fold_request import FOLD_BLOCK_ORDER
from src.services.coaching.programme_reader import ProgrammeReader
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import ZONE
from tests.unit.coaching_types.learning.test_learning_counted_cards import Weeks
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
from tests.unit.coaching_types.learning.test_lesson_plan import part, stands

FACTS = "EVERY FACT CODE COUNTS FOR A HINT AND THAT HOLDS NOW"


@pytest.fixture
async def course(kit_db):
    return await Weeks(kit_db).begin()


async def _fold(course, since=None):
    services = learning_services(ServicesDeps(course.host.projects, course.host.store, course.host.guard))
    reader = ProgrammeReader(course.store, REGISTRY, {"learning": services})
    hook = coaching_fold_records(REGISTRY, course.store, reader)
    return await hook(USER, SimpleNamespace(slug=SLUG, template="learning"), FoldMoment(course.clock.now, since, ZONE))


def _facts(text):
    return {line[2:].partition(": ")[0].partition(":")[2] for line in text.split(FACTS)[1].split("\n")[1:]}


async def test_a_lesson_cut_in_the_middle_gives_its_parts_as_they_stand_and_what_is_counted(course):
    await course.open(part("toy first", "G01"), part("toy second", "G02"))
    await stands(await course.turn(), "p1 finished with_help; p2 in work")
    found = await _fold(course)
    assert "The record has a lesson held in this session." in found.text
    assert "finished: p1 toy first, with help" in found.text and "in work: p2 toy second" in found.text
    assert Kind.NEW_FORM.value in _facts(found.text)
    status = found.handoff("Toy skeleton.", "Toy status of the lesson.")
    assert status.startswith("Status of the lesson as of 2027-03-08 (Mon)") and status.endswith("\nToy status of the lesson.")


async def test_the_fact_of_the_first_weeks_reaches_the_fold_for_as_long_as_it_holds(course):
    await course.held(0, 1, 2)
    await course.chat(2)
    assert Kind.FIRST_WEEKS.value in _facts((await _fold(course)).text)
    await course.values((2, "engagement", {"text": "Toy word"}, None))
    assert Kind.FIRST_WEEKS.value not in _facts((await _fold(course)).text)


async def test_a_day_with_no_lesson_keeps_the_last_lessons_status_under_its_own_day(course):
    await course.held(0)
    kept = (await _fold(course)).handoff("", "Toy status of the lesson.")
    folded = course.clock.now + timedelta(hours=1)
    await course.chat(1)
    found = await _fold(course, since=folded)
    assert "The record has no lesson held in this session" in found.text and "THE LAST LESSON" in found.text
    stored = found.handoff(kept, "Toy words of the day.")
    assert stored.startswith(kept + "\n\n") and stored.count("2027-03-08") == 1
    assert stored.endswith("as of 2027-03-09 (Tue):\nToy words of the day.")


def test_the_fold_rules_of_the_type_speak_of_the_block_the_fold_is_given():
    rules = load_project_packages(PROJECT_PACKAGES_ROOT).type_package("learning").fold_text
    assert "type_records" in FOLD_BLOCK_ORDER and "`type_records`" in rules
