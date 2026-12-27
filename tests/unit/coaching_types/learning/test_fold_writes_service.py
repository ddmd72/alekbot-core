"""Learning's half of the fold over the course's real ledger and record (`services/coaching_types/learning/fold_writes.py`,
COACHING_PLATFORM_RFC §5.7): what is written, on which day, and that a fold applied again writes nothing twice."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.composition.coaching_setup import ServicesDeps, learning_packs, learning_services
from src.domain.coaching.api import BoundProgramme, CoachingRun
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching_types.learning.fold_writes import Refusal
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.services.coaching_types.learning.fold_writes import LearningFold
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.fold_talk_kit import evidence, item, talk
from tests.support.learning_kit import PACKAGES, facts
from tests.unit.coaching.write_world import DAY, ZONE
from tests.unit.coaching_types.learning.lesson_world import EVENING, LessonWorld

WORDS_FILE = f"projects/{SLUG}/words.md"
SPANISH = facts(value("v1", "learning:language", {"value": "es"}))


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


def _fold(world):
    services = learning_services(ServicesDeps(world.host.projects, world.host.store, world.host.guard))
    return LearningFold(world.words.learner_record, services.ledger, CourseThings(learning_packs(PACKAGES)))


def _asked(world, of, number, kind, quote, **fields):
    turn = of.turns[number - 1]
    run = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=EVENING, turn=TurnRef(turn.id, 1, number, 0),
                      turn_text=turn.words, asked_text="", actor="role_agent:fold", record_day=of.days[number])

    async def write(args):
        return await world.kernel.write(run, args)

    return item(of, number, kind, quote, BoundProgramme(run, write, of.facts), **fields)


def _talk(*turns, **over):
    return talk(*turns, values=SPANISH.values, **over)


async def test_a_phrase_of_the_other_side_is_kept_and_later_passes_each_dated_by_its_message(world):
    fold, first = _fold(world), _talk(("hola", "Toy pregunta?", DAY))
    added = _asked(world, first, 1, "heard", "Toy pregunta?", meaning="toy sense")
    assert (await fold.write(added)).written and (await fold.write(added)).already
    line = world.host.store.live_text(USER, WORDS_FILE)
    assert line.startswith("W1 · Toy pregunta? · toy sense · recognise · - · 2027-03-08") and line.count("\n") == 1
    next_day = DAY + timedelta(days=1)
    later = _talk(("hola", "Toy pregunta?", next_day), ("una caja", "Vale.", next_day))
    passed = _asked(world, later, 2, "result", "una caja", word="W1", result="pass")
    assert (await fold.write(passed)).written == ("W1",) and (await fold.write(passed)).already
    assert world.host.store.live_text(USER, WORDS_FILE).count("2027-03-09 pass") == 1
    turned = _asked(world, later, 2, "result", "una caja", word="W1", result="fail")
    assert (await fold.write(turned)).refused == Refusal.ANSWERED.value


async def test_a_verdict_joins_the_record_as_the_folds_with_the_words_as_they_stand(world):
    fold, of = _fold(world), _talk(("Línea uno, línea dos.", "Vale.", DAY))
    done = await fold.write(_asked(world, of, 1, "verdict", "línea dos.", item="g01", verdict="right"))
    [kept] = [doc for doc in world.kit.raw("coaching_evidence").values()]
    assert done.written and (kept["fields"]["item"], kept["fields"]["skill"], kept["actor"]) == ("G01", "writing", "role_agent:fold")
    assert kept["answer_text"] == "línea dos." and kept["source"]["turn_ids"] == ["t-1"]


async def test_nothing_is_written_of_a_refused_item(world):
    fold, before = _fold(world), dict(world.kit.raw("coaching_evidence"))
    of = _talk(("hola", "Di: línea dos.", DAY), ("línea dos.", "Vale.", DAY), ("línea tres", "Vale.", DAY, False))
    for number, quote in ((2, "línea dos."), (3, "línea tres")):                    # shown that day; a voice note
        assert (await fold.write(_asked(world, of, number, "verdict", quote, item="G01", verdict="right"))).refused
    twice = _talk(("uno y uno", "Vale.", DAY))
    for quote in ("uno", "nowhere"):
        refused = await fold.write(_asked(world, twice, 1, "verdict", quote, item="G01", verdict="right"))
        assert refused.refused == "the record did not take it"
    assert world.kit.raw("coaching_evidence") == before


async def test_the_places_come_from_the_talk(world):
    assert "1-2" in await _fold(world).places(_talk(("uno", "Vale.", DAY), ("dos", "Vale.", DAY)))


async def test_the_typical_mistakes_with_their_ids_stand_before_the_places_and_cost_nothing_without_any(world):
    asked = []

    async def page(programme, given, answered):
        asked.append((programme.slug, given))
        return "# Toy page\n- XL001 G01 · toy error one\n"

    fold = LearningFold(world.words.learner_record, None, CourseThings(()), page)
    of = _talk(("uno", "Vale.", DAY))
    listed, places = (await fold.places(of)).split("\n\n", 1)
    assert listed == "# Toy page\n- XL001 G01 · toy error one" and places == await _fold(world).places(of)
    assert asked == [(SLUG, of.facts)]
    assert await fold.places(_talk(("", "Vale.", DAY))) == "" and len(asked) == 1


async def test_the_page_of_mistakes_is_asked_for_with_the_level_of_what_is_on_record(world):
    asked = []

    async def page(programme, given, answered):
        asked.append(answered)
        return "# Toy page"

    things = CourseThings(learning_packs(PACKAGES))
    of = _talk(("uno", "Vale.", DAY))
    higher = next(r.id for pack in things._taught(of.facts) for r in pack.items if r.half == "B1")
    for held in ((), (evidence("ev-1", "verdict", "uno", item=higher, verdict="right"),)):
        await LearningFold(world.words.learner_record, None, things, page).places(replace(of, evidence=held))
    assert asked == ["A1", "B1"]
