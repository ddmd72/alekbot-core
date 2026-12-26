"""A piece of evidence corrected by later records (`write_ops`, op `amend`; COACHING_PLATFORM_RFC §5.2.7): the real write
service over the store kit, on the toy whose sittings run by their line. What must hold: the correction stands where the old
record stood and says who made it and why, one record may become several, the first correction of a record stands, any can be
undone, the coach has no such op, and what a line of a sitting that is over was answered by does not move. Every value is
invented."""
import asyncio
from dataclasses import replace

import pytest

from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.names import Outcome
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.test_coaching_answers_toward_a_line import BOTH, LineWorld
from tests.unit.coaching.write_world import DAY, MORNING, TURN_TEXT, item

GARDENER = "role_agent:toy_keeper"


class AmendWorld(LineWorld):
    async def amend(self, record="ev-1", why="toy reason", actor=GARDENER, days=3, **args):
        run = replace(self.run(None, text="", days=days), actor=actor)
        return await self.writes.write(run, {"step": "intake", "records": [
            {"op": "amend", "record": record, "why": why, **args}]})

    async def drilled(self, turn="t-1", **fields):
        answer = await self.write("intake", item("observe", kind="toy:drill", fields=fields), run=self.run(turn))
        assert not answer.failed, answer.text
        return answer.written[0]

    async def standing(self):
        return (await self.store.evidence_since(USER, SLUG, DAY)).records


@pytest.fixture
def world(kit_db):
    return AmendWorld(kit_db)


async def test_a_correction_stands_where_the_old_record_stood_and_says_who_made_it_and_why(world):
    await world.drilled(reps=12, side="left")
    [old] = await world.standing()
    done = await world.amend(into=[{"fields": {"side": "right"}, "note": "toy note"}])
    assert not done.failed and done.written == ("ev-2",) and "ev-1 corrected as ev-2" in done.text, done.text
    [new] = await world.standing()
    assert new.fields == {"reps": 12, "side": "right"} and new.note == "toy note" and new.supersedes == "ev-1"
    assert (new.envelope.actor, new.envelope.why) == (GARDENER, "toy reason")
    assert replace(new.envelope, id="ev-1", actor=old.envelope.actor, why=old.envelope.why) == old.envelope
    assert (new.source, new.asked_text, new.answer_text, new.about) == (old.source, old.asked_text, TURN_TEXT, old.about)
    assert new.named_at_first == {"side": "left"} and new.line_fields["side"] == "left"


async def test_one_record_becomes_several_in_one_write_and_a_null_clears_a_field(world):
    await world.drilled(reps=12, side="left")
    done = await world.amend(into=[{"fields": {"reps": 5}}, {"fields": {"side": None, "reps": 7}}])
    assert done.written == ("ev-2", "ev-3")
    assert [r.fields for r in await world.standing()] == [{"reps": 5, "side": "left"}, {"reps": 7}]
    assert [r.named_at_first for r in await world.standing()] == [{}, {"side": "left"}]


async def test_a_withdrawn_record_counts_no_more_and_comes_back_by_one_more_correction(world):
    await world.drilled(reps=12, side="left")
    gone = await world.amend(withdraw=True)
    assert gone.written == ("ev-2",) and "ev-1 withdrawn by ev-2" in gone.text and await world.standing() == ()
    again = await world.amend("ev-2", withdraw=True)
    assert not again.failed and again.written == ()                         # it says so already
    back = await world.amend("ev-2", into=[{"fields": {}}])
    assert back.written == ("ev-3",)
    [record] = await world.standing()
    assert record.fields == {"reps": 12, "side": "left"} and record.named_at_first == {}
    assert len(world.raw("coaching_evidence")) == 3


async def test_the_same_correction_again_writes_nothing_and_another_one_is_told_what_stands(world):
    await world.drilled(reps=12, side="left")
    into = [{"fields": {"reps": 5}}, {"fields": {"reps": 7}}]
    await world.amend(into=into)
    same = await world.amend(into=list(reversed(into)))
    assert not same.failed and same.written == () and "ev-2" in same.text
    other = await world.amend(into=[{"fields": {"reps": 9}}])
    assert other.failed and "ev-1 is already corrected; what stands instead is ev-2, ev-3" in other.text, other.text
    nothing = await world.amend("ev-2", into=[{"fields": {"reps": 5}}])
    assert not nothing.failed and nothing.written == () and len(world.raw("coaching_evidence")) == 3


async def test_of_two_corrections_at_the_same_moment_the_first_one_stands(world):
    await world.drilled(reps=12, side="left")
    answers = await asyncio.gather(*(world.amend(into=[{"fields": {"reps": n}}]) for n in (5, 7)))
    assert sorted(a.failed for a in answers) == [False, True]
    [stands] = await world.standing()
    assert stands.envelope.id == next(a for a in answers if not a.failed).written[0]


@pytest.mark.parametrize("record, args, said", [
    ("ev-9", {"withdraw": True}, "ev-9 is no piece of evidence on record"),
    ("", {"withdraw": True}, "the record named is no piece of evidence on record"),
    ("ev-1", {}, texts.AMEND_WHAT),
    ("ev-1", {"withdraw": True, "into": [{"fields": {}}]}, texts.AMEND_WHAT),
    ("ev-1", {"into": ["toy"]}, texts.AMEND_WHAT),
    ("ev-1", {"into": [{"note": "toy"}]}, texts.AMEND_WHAT),
    ("ev-1", {"into": [{"fields": {"reps": "a dozen"}}]}, "field 'reps' takes number"),
    ("ev-1", {"into": [{"fields": {"reps": 5}}, {"fields": {"reps": 5}}]}, texts.AMEND_SAME),
    ("ev-1", {"withdraw": True, "why": ""}, texts.WHY_MISSING),
    ("ev-1", {"withdraw": True, "actor": "coach_turn"}, texts.OP_UNKNOWN),
])
async def test_a_correction_that_does_not_hold_is_refused_and_writes_nothing(world, record, args, said):
    await world.drilled(reps=12, side="left")
    answer = await world.amend(record, **args)
    assert answer.failed and said in answer.text, answer.text
    assert list(world.raw("coaching_evidence")) == ["ev-1"]


async def test_a_correction_keeps_to_what_its_kind_takes_from_such_words(world):
    swung = await world.write("intake", item("observe", kind="toy:swing", fields={"side": "right", "reps": 2}))
    refused = await world.amend(swung.written[0], into=[{"fields": {"side": "left"}}])
    assert refused.failed and "toy:swing with side left is not taken from a turn source" in refused.text, refused.text


async def test_a_name_given_afterwards_neither_finishes_a_line_that_is_over_nor_opens_it(world):
    await world.plan(BOTH, {"what": "toy hop", "sides": ["left"]})
    await world.open(line=world.line("u1:l1"))
    await world.side("left")
    await world.drilled("t-loose", reps=4)
    closed = await world.close({"ran": "yes"})
    assert closed.record.outcome is Outcome.PARTIAL
    before = await world.says()
    loose = next(r.envelope.id for r in await world.standing() if "side" not in r.fields)
    named = next(r.envelope.id for r in await world.standing() if r.fields.get("side") == "left")
    assert not (await world.amend(loose, into=[{"fields": {"side": "right"}}])).failed
    assert await world.says() == before
    assert not (await world.amend(named, into=[{"fields": {"side": "right"}}])).failed
    assert await world.says() == before


async def test_what_a_message_gave_is_not_written_again_after_it_was_corrected(world):
    """The fold's stored answer, or the same call read again, meets a record corrected since."""
    again = replace(world.run("t-4"), as_of=MORNING, actor=GARDENER)
    told = item("observe", kind="toy:drill", fields={"reps": 12, "side": "left"})
    read = replace(world.run(None, text=""), file_id="toy-file", file_text=TURN_TEXT, record_day=DAY)
    quoted = item("observe", kind="toy:swing", quote="Toy answer two came quickly", fields={"side": "left"})
    for run, record in ((again, told), (read, quoted)):
        first = (await world.write("intake", record, run=run)).written
        assert len(first) == 1
        assert not (await world.amend(first[0], withdraw=True)).failed
        once_more = await world.write("intake", record, run=run)
        assert not once_more.failed and once_more.written == () and first[0] in once_more.text, once_more.text


async def test_a_correction_that_changes_the_fields_says_since_when_they_count_and_another_keeps_it(world):
    await world.drilled(reps=12, side="left")
    [old] = await world.standing()
    assert old.corrected_at is None and old.counts_from == old.envelope.at
    await world.amend(into=[{"fields": {}, "note": "toy note"}])
    assert [r.corrected_at for r in await world.standing()] == [None]
    await world.amend("ev-2", into=[{"fields": {"side": "right"}}])
    [named] = await world.standing()
    assert named.counts_from == named.corrected_at > old.envelope.at == named.envelope.at
    await world.amend("ev-3", into=[{"fields": {}, "note": "toy other"}])
    assert [r.corrected_at for r in await world.standing()] == [named.corrected_at]
