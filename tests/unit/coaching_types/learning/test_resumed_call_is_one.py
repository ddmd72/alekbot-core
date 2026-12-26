"""A lesson's call broken off and gone on with within minutes is one call (`lesson_call.py`, `tutor_call_handoff_service.py`,
`OwnerInboxService.extend`), over the real inbox (`tests/support/lesson_call_world.py`). Every value is invented."""
from datetime import timedelta

import pytest

from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.lesson_call import (MAX_LESSON_CALL_BYTES, LessonCall, joined_payload,
                                                            lesson_call_payload, payload_hash, sources_joined)
from src.domain.coaching_types.learning.lesson_sheet import OpenedSheet, parse_sheet
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.owner_inbox import OwnerInboxState
from src.domain.voice_call_pace import CallPace, PaceChange, PaceOutcome, PaceWish
from src.domain.voice_pace import VoicePace
from src.domain.voice_resume import RESUME_TTL_S
from src.domain.voice_ticket_keys import call_kind_key, lesson_call_source
from tests.support.lesson_call_world import ACCOUNT, NOW, OPENING, USER, LessonCallWorld, turns
from tests.support.voice_tickets import DIGEST_KEY

RAW = {"call_gives": "Toy aim.", "situation": "Toy scene.", "settled": "Toy end.",
       "look_for": [{"id": "G01", "moment": "Toy moment."}]}
LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
FIRST = NOW - timedelta(minutes=30)             # six minutes long
SECOND = FIRST + timedelta(minutes=10)
ONE, TWO, THREE = "Toy half one", "Toy half two", "Toy half three"


def _opened(lesson="2026-12-09:toy:1", slug="vokabeln", **sheet):
    return LessonOpening(slug, (), sheet=OpenedSheet(lesson, LINE, parse_sheet({**RAW, **sheet}, ("G01",))))


def _kind(opening):
    return {"call_kind": "web", "mode": "tutor", OPENING_FIELD: opening.to_record()}


KIND = _kind(_opened())


def _words(request):
    return [e.source for e in request.entries if e.source]


async def _said(world, ticket):
    item = await world.item(ticket)
    return _words(LessonCall.from_payload(item.payload).request()) if item else None


async def _both(world, *, kind=KIND, prepared=True, start=SECOND, **second):
    await world.ended("toy-one", KIND, ONE, start=FIRST)
    if prepared:
        await world.service.prepare(world.item_id("toy-one"))
    await world.ended("toy-two", kind, TWO, start=start, **second)


async def test_the_second_half_goes_into_the_kept_first_one_which_stays_where_it_was():
    world = LessonCallWorld()
    await _both(world)
    item = await world.item("toy-one")
    call = LessonCall.from_payload(item.payload)
    assert await _said(world, "toy-one") == [ONE, TWO] and await world.item("toy-two") is None
    assert (item.state, call.started, call.duration_s) == (OwnerInboxState.PENDING, FIRST, 16 * 60.0)
    assert call.title == world.files.title and call.opening == _opened() and len(world.worker_tasks("owner_inbox_prepare")) == 1


async def test_a_half_that_is_still_to_be_prepared_is_prepared_with_the_whole_call():
    world = LessonCallWorld()
    await _both(world, prepared=False)
    assert (await world.item("toy-one")).state is OwnerInboxState.RECEIVED
    await world.service.prepare(world.item_id("toy-one"))
    assert (await world.item("toy-one")).state is OwnerInboxState.PENDING
    assert await _said(world, "toy-one") == [ONE, TWO] == _words(world.files.titled[-1])


async def test_a_prepare_under_way_when_the_second_half_comes_does_not_put_the_first_one_back():
    world = LessonCallWorld()
    await world.ended("toy-one", KIND, ONE, start=FIRST)

    async def slow(user_id, account_id, request):
        world.now += timedelta(seconds=1)
        await world.ended("toy-two", KIND, TWO, start=SECOND)
        return "Toy title"

    world.files.call_title = slow
    await world.service.prepare(world.item_id("toy-one"))
    assert await _said(world, "toy-one") == [ONE, TWO] and len(world.worker_tasks("owner_inbox_prepare")) == 2


async def test_a_second_report_of_either_half_changes_nothing():
    world = LessonCallWorld()
    await _both(world)
    before = await world.item("toy-one")
    await world.ended("toy-two", KIND, TWO, start=SECOND)
    await world.ended("toy-one", KIND, ONE, start=FIRST)
    assert await world.item("toy-one") == before and await world.item("toy-two") is None


async def test_a_third_part_goes_in_too_counted_from_the_end_of_the_second():
    world = LessonCallWorld()
    await _both(world)
    await world.ended("toy-three", KIND, THREE, start=SECOND + timedelta(minutes=30))
    assert await _said(world, "toy-one") == [ONE, TWO, THREE]
    assert len(sources_joined((await world.item("toy-one")).payload)) == 2


async def test_either_pages_button_sends_the_one_call_and_it_goes_once():
    world = LessonCallWorld()
    for ticket, page in (("toy-one", "page-one"), ("toy-two", "page-two")):
        world.voice.data[call_kind_key(DIGEST_KEY, ticket)] = KIND
        await world.handoff.page_call_ended(USER, page, ticket)
    await _both(world)
    assert (await world.handoff.requested(USER, ACCOUNT, "page-two")).saved
    assert (await world.handoff.requested(USER, ACCOUNT, "page-one")).saved
    [sent] = world.files.sent
    assert _words(sent) == [ONE, TWO]


async def test_a_second_half_asked_to_be_sent_sends_the_whole_call():
    world = LessonCallWorld()
    await _both(world, send=True)
    [sent] = world.files.sent
    assert _words(sent) == [ONE, TWO]


@pytest.mark.parametrize("second", [
    {"start": FIRST + timedelta(minutes=6, seconds=RESUME_TTL_S + 1)}, {"kind": _kind(_opened("2026-12-09:toy:2"))},
    {"kind": _kind(_opened(call_gives="Toy aim two."))}, {"kind": _kind(_opened(slug="other-project"))},
    {"start": FIRST - timedelta(minutes=8)}, {"kind": _kind(OPENING)},
], ids=["too late", "another lesson", "another sheet", "another project", "before it", "no sheet"])
async def test_another_call_stays_a_call_of_its_own(second):
    world = LessonCallWorld()
    await _both(world, **second)
    assert await _said(world, "toy-one") == [ONE] and await _said(world, "toy-two") == [TWO]


async def test_the_last_moment_within_the_time_still_goes_on_with_it():
    world = LessonCallWorld()
    await _both(world, start=FIRST + timedelta(minutes=6, seconds=RESUME_TTL_S))
    assert await world.item("toy-two") is None


async def test_a_first_half_that_was_sent_already_leaves_the_second_on_its_own():
    world = LessonCallWorld()
    await world.ended("toy-one", KIND, ONE, start=FIRST, send=True)
    await world.ended("toy-two", KIND, TWO, start=SECOND)
    assert await _said(world, "toy-one") == [ONE] and await _said(world, "toy-two") == [TWO]


async def test_a_second_half_that_comes_while_the_first_is_being_sent_is_on_its_own():
    world = LessonCallWorld()
    await world.ended("toy-one", KIND, ONE, start=FIRST)
    save = world.files.save

    async def slow(user_id, account_id, request):
        await world.ended("toy-two", KIND, TWO, start=SECOND)
        return await save(user_id, account_id, request)

    world.files.save = slow
    await world.service.send_one(USER, world.item_id("toy-one"))
    assert world.sent_said() == [ONE] and await _said(world, "toy-two") == [TWO] and await _said(world, "toy-one") == [ONE]


async def test_two_halves_too_large_for_one_call_are_kept_apart():
    world = LessonCallWorld()
    half = "x" * (MAX_LESSON_CALL_BYTES * 2 // 3)
    await world.ended("toy-one", KIND, half, start=FIRST)
    await world.ended("toy-two", KIND, half, start=SECOND)
    assert [len(said) for said in (await _said(world, "toy-one"), await _said(world, "toy-two"))] == [1, 1]


async def test_a_list_that_cannot_be_read_keeps_the_call_as_its_own(caplog):
    world = LessonCallWorld()
    await world.ended("toy-one", KIND, ONE, start=FIRST)

    async def down(user_id, type_id):
        raise RuntimeError("toy store down")

    world.service.items_of = down
    await world.ended("toy-two", KIND, TWO, start=SECOND)
    assert await _said(world, "toy-two") == [TWO] and "kept apart" in caplog.text


@pytest.mark.parametrize("sent", [False, True])
async def test_an_item_that_does_not_wait_is_not_extended(sent):
    world = LessonCallWorld()
    if sent:
        await world.ended("toy-one", KIND, ONE, start=FIRST, send=True)
    before = await world.item("toy-one")
    assert not await world.service.extend(world.item_id("toy-one"), {"toy": 1}, "toy-hash")
    assert await world.item("toy-one") == before


def _pace(at):
    return CallPace(VoicePace.NATURAL, (PaceChange(at, PaceWish.SLOWER, VoicePace.NATURAL, VoicePace.UNHURRIED,
                                                   PaceOutcome.NOW, True),))


@pytest.mark.parametrize("one, two, changes", [
    (_pace(FIRST), _pace(SECOND), 2), (_pace(FIRST), None, 1), (None, _pace(SECOND), 1), (None, None, None)])
def test_what_was_asked_of_the_pace_in_either_half_is_kept(one, two, changes):
    kept = lesson_call_payload(turns(ONE, FIRST), _opened(), FIRST, 360.0, one)
    joined = joined_payload(kept, lesson_call_source(DIGEST_KEY, "toy-two"), turns(TWO, SECOND), SECOND, 360.0, two)
    pace = LessonCall.from_payload(joined).pace
    assert (len(pace.changes) if pace else None) == changes and payload_hash(joined) != payload_hash(kept)
