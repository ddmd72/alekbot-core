"""How the calls of a course's lessons stand, sent, read or not (`kept_calls.py`): the calls of the real owner inbox store
beside the real course's evidence. Every value is invented."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.boxes import LESSON
from src.domain.coaching_types.learning.lesson_call import LESSON_CALL_TYPE_ID, LessonCall, lesson_call_payload, payload_hash
from src.domain.coaching_types.learning.lesson_sheet import CallStands, HeldCall, OpenedSheet
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from src.domain.coaching_types.learning.vocabulary import CALL_TASK
from src.domain.call_text_markdown import call_project_filename
from src.domain.local_time import local_moment
from src.domain.owner_inbox import handed, prepared, received_item
from src.services.coaching_types.learning.kept_calls import KeptCalls
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.lesson_call_world import turns
from tests.support.owner_inbox_store import owner_inbox_store
from tests.unit.coaching.write_world import DAY, ZONE
from tests.unit.coaching_types.learning.lesson_world import EVENING, LessonWorld
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import SHEET

LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
ONE, TWO = f"2027-03-08:{LESSON}:1", f"2027-03-09:{LESSON}:1"
WEEK = DAY + timedelta(days=7)


class Kept:
    def __init__(self, kit_db):
        self.course = LessonWorld(kit_db)
        self.inbox = owner_inbox_store()
        self.record = TutorCallRecord(self.course.store.evidence_since, self.course.kernel.write, clock=self.course.clock)

    async def call(self, lesson, *, sent=False, start=EVENING, said="Toy words", slug=SLUG, sheet=True, source="toy-1"):
        """A call kept in the inbox; the path its file has once it was sent."""
        opening = LessonOpening(slug, (), sheet=OpenedSheet(lesson, LINE, SHEET) if sheet else None)
        payload = lesson_call_payload(turns(said, start), opening, start, 360.0)
        item = received_item(user_id=USER, account_id="acc-9", type_id=LESSON_CALL_TYPE_ID, source_id=source,
                             body_hash=payload_hash(payload), payload=payload, occurred_at=start, now=start)
        await self.inbox.repo.create_if_absent(item)
        if sent:
            ready = prepared(item, payload, start)
            assert await self.inbox.repo.apply(ready)
            assert await self.inbox.repo.apply(handed(ready.item, None, start, timedelta(days=1)))
        entries = LessonCall.from_payload(payload).request().entries
        return f"projects/{slug}/calls/{call_project_filename(local_moment(start, ZONE), entries)}"

    async def mark(self, path, lesson=ONE, *, until=None, outcome="", day=DAY):
        self.course.clock.now += timedelta(minutes=1)
        assert await self.record.mark(USER, SLUG, ZONE, path, "Toy words", day, LINE, until, outcome, lesson)

    async def went(self, path, lesson=ONE):
        assert await self.record._written(USER, SLUG, ZONE, path, "Toy words", DAY, {
            "kind": CALL_TASK, "fields": {"outcome": "partly"}, "about": [lesson], "why": "toy"})

    async def stand(self, items=None, marks=None):
        async def zone_of(user_id):
            return ZONE
        return await KeptCalls(items or self.inbox.repo, marks or self.course.store.evidence_since, zone_of=zone_of,
                               clock=self.course.clock).of(USER, SLUG)


@pytest.fixture
async def kept(kit_db):
    world = Kept(kit_db)
    await world.course.begin()
    return world


async def test_a_call_not_sent_waits_until_the_day_it_is_dropped(kept):
    await kept.call(ONE)
    assert await kept.stand() == (HeldCall(ONE, CallStands.UNSENT, DAY, WEEK),)


async def test_a_sent_call_is_on_its_way_until_its_review_said_how_it_went(kept):
    path = await kept.call(ONE, sent=True)
    assert await kept.stand() == (HeldCall(ONE, CallStands.SENT, DAY),)
    await kept.went(path)                                                # it was read, and what it was for came up in part
    assert await kept.stand() == (HeldCall(ONE, CallStands.NOT_UP, DAY),)


@pytest.mark.parametrize("until, outcome, later, stands", [
    (DAY + timedelta(days=1), "", 1, HeldCall(ONE, CallStands.UNREAD, DAY, DAY + timedelta(days=1))),
    (DAY + timedelta(days=1), "", 2, HeldCall(ONE, CallStands.GIVEN_UP, DAY)),         # the tries are over, unsaid
    (DAY, "given_up", 0, HeldCall(ONE, CallStands.GIVEN_UP, DAY)),
    (None, "read", 0, HeldCall(ONE, CallStands.READ, DAY))])
@pytest.mark.parametrize("in_inbox", [True, False])
async def test_a_mark_outweighs_the_inbox_and_stands_when_the_inbox_has_the_call_no_more(kept, until, outcome, later, stands,
                                                                                        in_inbox):
    path = await kept.call(ONE, sent=True)
    await kept.mark(path, until=until, outcome=outcome)
    kept.course.night(later)
    found = await kept.stand(None if in_inbox else owner_inbox_store().repo)
    assert found == (stands,)


async def test_the_newest_mark_of_a_call_counts(kept):
    path = await kept.call(ONE, sent=True)
    await kept.mark(path, until=WEEK)
    await kept.mark(path, outcome="read")
    assert await kept.stand() == (HeldCall(ONE, CallStands.READ, DAY),)


async def test_a_call_made_up_is_told_beside_the_one_that_was_read_and_the_oldest_comes_first(kept):
    await kept.call(TWO, start=EVENING + timedelta(days=1), source="toy-2")
    path = await kept.call(ONE, sent=True)
    await kept.went(path)
    await kept.call(ONE, sent=True, start=EVENING + timedelta(hours=2), said="Toy words two", source="toy-3")
    assert [(c.lesson, c.stands) for c in await kept.stand()] == [
        (ONE, CallStands.NOT_UP), (ONE, CallStands.SENT), (TWO, CallStands.UNSENT)]


@pytest.mark.parametrize("other", [{"said": ""}, {"slug": "other-project"}, {"sheet": False}],
                         ids=["silent", "of another project", "no sheet"])
async def test_what_is_no_call_of_a_lesson_of_the_course_is_not_told_of(kept, other):
    await kept.call(ONE, **other)
    assert await kept.stand() == ()


async def test_an_old_mark_that_names_no_lesson_tells_of_none(kept):
    await kept.mark(f"projects/{SLUG}/calls/call-2027-03-08-1800-0a1b2c3d.md", "", until=WEEK)
    assert await kept.stand() == ()


async def test_a_source_that_cannot_be_read_leaves_what_the_other_gave(kept, caplog):
    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    path = await kept.call(ONE)
    await kept.mark(path + "x", TWO, until=WEEK)
    assert [c.lesson for c in await kept.stand(items=SimpleNamespace(list_items=down))] == [TWO]
    assert [c.lesson for c in await kept.stand(marks=down)] == [ONE]
    assert caplog.text.count("could not be read") == 2


async def test_with_no_inbox_the_marks_alone_are_told(kept):
    path = await kept.call(ONE, sent=True)
    await kept.mark(path, until=WEEK)
    found = await KeptCalls(None, kept.course.store.evidence_since, clock=kept.course.clock).of(USER, SLUG)
    assert [c.stands for c in found] == [CallStands.UNREAD]
