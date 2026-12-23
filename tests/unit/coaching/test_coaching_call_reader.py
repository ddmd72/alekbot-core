"""Where a programme stands when a voice call begins (`src/services/coaching/call_reader.py`, COACHING_PLATFORM_RFC
§5.6.2), on the toy type over the store kit: the lines of the day's and the coming sitting, the pack part a type asks
for, and how many documents each read takes. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.api import EntryStatus
from src.domain.coaching.names import TRIAL_LINE, RecordKind
from src.domain.coaching.records import PackCopy, PackPart, SittingLine
from src.domain.coaching.store_calls import CommitNames, CommitWrites
from src.services.coaching.call_reader import CallReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, env, sitting
from tests.unit.coaching.write_world import DAY, REGISTRY, ZONE, World, item

OUTLINE = [{"drill": "stand"}, {"drill": "heel walk"}]
LEVEL = "toy:level"


@pytest.fixture
async def world(kit_db):
    made = World(kit_db)
    await made.root()
    return made


async def _planned(world, outline=OUTLINE, days=0):
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True,
                                                 why="correction: toy reason"), run=world.run(f"t-plan-{days}", days=days))
    assert not answer.failed, answer.text


def _reader(world):
    return CallReader(world.store, REGISTRY, clock=world.clock)


async def _now(world, attributes=(LEVEL,), package=toy.PACKAGE):
    return await _reader(world).read(USER, SLUG, package, ZONE, toy.SESSION, attributes)


def _at(line, version=1, plan="plan-1"):
    return SittingLine(plan, version, "u1", 1, line)


async def test_a_project_that_is_no_programme_answers_none_after_one_read_and_an_uncoached_type_after_none(kit_db):
    world = World(kit_db)
    world.kit.meter.take()
    assert await _now(world) is None and world.kit.meter.take() <= 1
    assert await _now(world, package="journal") is None and world.kit.meter.take() == 0


async def test_a_programme_without_a_unit_has_no_line_and_its_values_read(world):
    await world.write("toy:retest_check", item("set", attribute=LEVEL, fields={"grade": 3}, standing="tested"))
    now = await _now(world)
    assert (now.active, now.today, now.coming, now.had_today) == (True, None, None, False)
    held = now.facts.value(LEVEL)
    assert held is not None and held.fields["grade"] == 3 and held.status != EntryStatus.ENDED.value


async def test_the_line_that_comes_next_is_stamped_and_has_its_fields(world):
    await _planned(world)
    now = await _now(world)
    assert now.coming.at == _at("u1:l1") and now.coming.fields["drill"] == "stand"
    assert (now.today, now.had_today) == (None, False)


async def test_todays_open_sitting_runs_the_coming_line_or_another_of_its_own_plan(world):
    await _planned(world)
    opened = await world.kit.open(replace(sitting(1, on=DAY), line=_at("u1:l1")))
    now = await _now(world)
    assert now.had_today and now.today is now.coming
    await _planned(world, OUTLINE[1:], days=1)                    # a new version: today's sitting runs the old one's line
    now = await _now(world)
    assert opened.line == now.today.at == _at("u1:l1") and now.today.fields["drill"] == "stand"
    assert now.coming.at.version == 2 and now.coming.fields["drill"] == "heel walk"


async def test_what_the_coach_changed_in_todays_line_since_the_sitting_opened_reaches_a_call(world):
    """The line keeps the stamp its sitting has, by which what comes of the call finds the sitting."""
    planned = [{"what": "Toy one", "drill": "stand"}, {"what": "Toy two", "drill": "run"}]
    changed = [{"what": "Toy new", "drill": "run"}, {"what": "Toy one", "drill": "sit"}, planned[1]]
    await _planned(world, planned)
    opened = await world.kit.open(replace(sitting(1, on=DAY), line=_at("u1:l1")))
    await _planned(world, changed, days=1)
    for _ in range(2):
        now = await _now(world)
        assert now.today.at == _at("u1:l1") and now.today.fields == changed[1]
        if opened is not None:
            await world.kit.close(opened)
            opened = None


@pytest.mark.parametrize("line", [TRIAL_LINE, _at("u1:l9"), _at("u1:l1", plan="plan-9")],
                         ids=["trial", "no-such-line", "no-such-plan"])
async def test_an_open_sitting_whose_line_no_plan_holds_is_open_with_no_running_line(world, line):
    await _planned(world)
    await world.kit.open(replace(sitting(1, on=DAY), line=line))
    now = await _now(world)
    assert now.had_today and now.today is None and now.coming is not None


async def test_todays_closed_sitting_is_still_the_days_and_an_open_one_beside_it_comes_first(world):
    """A sitting that ended stays what the day was about: a call in the evening is no early start of the next one."""
    await _planned(world)
    first = await world.kit.open(replace(sitting(1, on=DAY), line=_at("u1:l1")))
    await world.kit.close(first)
    now = await _now(world)
    assert now.had_today and now.today.at == _at("u1:l1") and now.today.fields["drill"] == "stand"
    second = await world.kit.open(replace(sitting(2, on=DAY), line=_at("u1:l2")))
    assert (await _now(world)).today.at == _at("u1:l2")
    await world.kit.close(second)
    third = await world.kit.open(replace(sitting(3, on=DAY), line=TRIAL_LINE))
    now = await _now(world)
    assert third.line == TRIAL_LINE and now.had_today and now.today is None


async def test_a_sitting_left_open_on_an_earlier_day_is_not_todays(world):
    await _planned(world)
    await world.kit.open(sitting(1, on=DAY - timedelta(days=1)))
    now = await _now(world)
    assert not now.had_today and now.today is None


async def test_a_paused_programme_says_so(world):
    fields = {"start": str(DAY), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}
    answer = await world.write("intake", item("add", attribute="pauses", fields=fields))
    assert not answer.failed, answer.text
    assert (await _now(world)).active is False


async def test_a_call_reads_a_bounded_few_documents(world):
    """The root, one document of each attribute, the open sittings and the unit's plan versions: the count does not
    grow with the course's history."""
    await _planned(world)
    world.kit.meter.take()
    await _now(world)
    first = world.kit.meter.take()
    for day in range(1, 6):
        await world.write("sitting", item("observe", kind="toy:drill", fields={"reps": day}),
                          run=world.run(f"t-{day}", days=day))
    world.kit.meter.take()
    await _now(world)
    assert world.kit.meter.take() == first <= 16


async def test_a_part_of_the_pack_copy_is_read_alone_and_an_absent_one_is_empty(world):
    now = await _now(world)
    assert await _reader(world).part(USER, SLUG, now.facts, "toy") == ()

    def copied(reads):
        rid = f"pc-{reads.allocate('pack_copy')}"
        copy = PackCopy(envelope=env(rid, RecordKind.PACK_COPY, DAY, 0, by="engine"), pack="balance", pack_version=1,
                        serves="start", parts=("toy", "other"))
        return CommitWrites(records=(copy,), pack_parts=(PackPart("toy", ({"id": "T1"},)), PackPart("other", ())))

    await world.store.commit(USER, SLUG, CommitNames(counters=("pack_copy",)), copied)
    await world.write("start", item("set", attribute="frame", fields={"value": "start"}))
    now = await _now(world)
    assert await _reader(world).part(USER, SLUG, now.facts, "none") == ()
    found = await _reader(world).part(USER, SLUG, now.facts, "toy")
    assert [dict(r) for r in found] == [{"id": "T1"}]
