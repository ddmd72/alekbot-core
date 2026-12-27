"""What the fold of a programme's conversation writes to its records (`services/coaching/fold_writes.py`; COACHING_PLATFORM_RFC
§5.7 hook 9): the hook as composition builds it over the store kit, on the toy whose sittings, called practices, open with a
plan, with a half of the toy's own. What must hold: only what the client is known to have typed proves anything, the quote is
found once, a record carries the moment of its message and lies in the practice of that moment, a closed practice and its line
stay as they were, the same items again write nothing, and nothing raises. Every value is invented."""
import asyncio
import logging
from dataclasses import replace
from datetime import datetime, time, timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import (
    ServicesDeps, TypeEntry, coaching_fold_records, coaching_fold_writes, coaching_folds)
from src.domain.coaching.api import FoldResult, Gap, result_of
from src.domain.coaching.names import KernelCloser, Outcome, SittingStatus
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_calls import SittingChange
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import FoldMoment, FoldTurn, FoldWrite, FoldWritten, no_fold_writes
from src.domain.local_time import known_zone
from src.services.coaching.fold_writes import FOLD_ACTOR, NO_SUCH_TURN, NOT_TYPED, OBSERVES_ONLY
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.test_coaching_sitting_plan_service import KEY, PLANNED, PlannedWorld
from tests.unit.coaching.write_world import DAY, MORNING, ZONE, item

PROJECT = SimpleNamespace(slug=SLUG, template=toy.PACKAGE, session=SimpleNamespace(generation=3))
SAID = "Left side, twelve times. Then the right, twelve times as well."
TOLD = "Good. A toy pivot is the turn on one heel."


class ToyFold:
    """The toy's half: a `drill` is an observation of the whole message, a `remark` one of its quoted words, a `told` one of
    the answer's; `raw` sends the item's own `args` to the write; `broken` raises."""

    answer_kinds = frozenset({"told"})

    def __init__(self) -> None:
        self.items, self.talks = [], []

    async def places(self, talk):
        self.talks.append(talk)
        return f"PLACES TO LOOK\n- {len(talk.turns)} turns, {sum(map(len, talk.on_record.values()))} on record"

    async def write(self, given):
        self.items.append(given)
        write = given.write
        if write.kind == "broken":
            raise RuntimeError("the toy half is down")
        if write.kind == "told":
            return FoldResult(refused="kept nowhere")
        if write.kind == "raw":
            return result_of(await given.programme.write(write.fields["args"]))
        record = (item("observe", kind="toy:remark", quote=given.words, fields={"text": "x"}) if write.kind == "remark"
                  else item("observe", kind="toy:drill", fields=dict(write.fields)))
        return result_of(await given.programme.write({"step": "intake", "records": [record]}))


class FoldWorld(PlannedWorld):
    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        self.half = ToyFold()

    async def fold(self, *writes, turns=None, days=0, hours=6.0, since=None, store=None, write=None, project=PROJECT):
        hook = coaching_fold_writes(PLANNED, store or self.store, self.reader, write or self.writes.write,
                                    {toy.PACKAGE: self.half})
        moment = FoldMoment(MORNING + timedelta(days=days, hours=hours), since, ZONE, turns or (_turn(),))
        return await hook(USER, project, moment, tuple(writes))

    def evidence(self):
        return sorted(self.raw("coaching_evidence").values(), key=lambda e: e["at"])


def _turn(number=4, minutes=5, **over):
    return FoldTurn(**{"number": number, "id": f"t-{number}", "at": MORNING + timedelta(minutes=minutes), "typed": True,
                       "words": SAID, "answer": TOLD, **over})


def _write(kind="drill", quote="Left side, twelve times.", turn=4, place=1, **fields):
    if kind == "drill" and not fields:
        fields = {"side": "left", "reps": 12}
    return FoldWrite(place, turn, kind, quote, "toy reason", fields)


def _reasons(caplog):
    return [r.getMessage().split("not written: ", 1)[1] for r in caplog.records if "not written: " in r.getMessage()]


@pytest.fixture
async def world(kit_db):
    made = FoldWorld(kit_db)
    await made.root()
    await made.unit({"what": "toy stand", "sides": ["left"]}, {"what": "toy hop", "sides": ["right"]})
    return made


# ----------------------------------------------------------------------------- what is written


async def test_a_record_is_the_message_it_rests_on_by_its_moment_its_turn_and_its_words(world):
    assert await world.fold(_write()) == FoldWritten(written=1)
    [record] = world.evidence()
    assert record["at"] == MORNING + timedelta(minutes=5) and record["on"] == DAY.isoformat()
    assert record["actor"] == FOLD_ACTOR == "role_agent:fold"
    assert (record["turn"]["id"], record["turn"]["generation"], record["turn"]["seq"]) == ("t-4", 3, 4)
    assert record["answer_text"] == SAID and record["fields"]["side"] == "left"


async def test_a_message_of_the_evening_is_of_its_own_day_however_late_the_fold(world):
    await world.fold(_write(), turns=(_turn(at=MORNING + timedelta(hours=14)),), days=2)
    [record] = world.evidence()
    assert record["on"] == DAY.isoformat()


@pytest.mark.parametrize("hours, day", [(3, DAY), (5, DAY + timedelta(days=1))])
async def test_an_answer_after_midnight_is_of_the_evening_before_until_the_day_ends(world, hours, day):
    midnight = datetime.combine(DAY + timedelta(days=1), time(), tzinfo=known_zone(ZONE))
    await world.fold(_write(), turns=(_turn(at=midnight + timedelta(hours=hours)),), days=2)
    [record] = world.evidence()
    assert record["on"] == day.isoformat()


async def test_an_item_sees_what_the_one_before_it_wrote(world):
    turns = (_turn(), _turn(5, 9))
    done = await world.fold(_write(), _write(turn=5, place=2, side="right", reps=9), turns=turns)
    assert done == FoldWritten(written=2)
    first, second = world.half.items
    assert first.talk.on_record == {} and [r.fields["side"] for r in second.talk.on_record[4]] == ["left"]


# ----------------------------------------------------------------------------- what is refused


@pytest.mark.parametrize("turn, write, reason", [
    ({}, {"turn": 9}, NO_SUCH_TURN),
    ({"typed": False}, {}, NOT_TYPED),                                   # a voice note, or a turn nobody knows of
    ({"typed": False, "words": ""}, {}, NOT_TYPED),                      # the day's message
    ({}, {"quote": "on the moon"}, "is not in"),
    ({}, {"quote": "twelve times"}, "more than once"),
    ({}, {"quote": "A toy pivot"}, "is not in"),                         # the coach's words prove nothing of the client
    ({}, {"kind": "told", "quote": "Left side"}, "is not in"),
])
async def test_what_does_not_hold_is_refused_before_the_type_is_asked(world, caplog, turn, write, reason):
    caplog.set_level(logging.INFO)
    assert await world.fold(_write(**write), turns=(_turn(**turn),)) == FoldWritten(refused=1)
    [said] = _reasons(caplog)
    assert reason in said and world.half.items == [] and world.evidence() == []


async def test_a_kind_of_the_answer_is_found_there_whether_or_not_the_client_typed(world):
    await world.fold(_write("told", "A toy pivot is the turn"), turns=(_turn(typed=False, words=""),))
    [given] = world.half.items
    assert given.words == "A toy pivot is the turn" and given.programme.run.turn_text == ""


async def test_words_in_italics_are_found_and_kept_as_they_are_read(world):
    """In a scene the other person speaks in italics; the words are kept, and never half of a pair of marks."""
    told = _turn(answer="_Toy pivot, is that_ *your heel?*", words="My _left side_ then.")
    done = await world.fold(_write("told", "Toy pivot, is that your heel?"), _write("remark", "left side", place=2), turns=(told,))
    first, second = world.half.items
    assert (first.words, second.words) == ("Toy pivot, is that your heel?", "left side") and done.written == 1
    [record] = world.evidence()
    assert record["answer_text"] == "left side" and list(record["source"]["span"]) == [3, 14]


@pytest.mark.parametrize("args", [
    {"step": "intake", "records": [item("set", attribute="toy:level", fields={"value": "x"})]},
    {"step": "intake", "records": [item("observe", kind="toy:drill", fields={}), item("note", text="x")]},
    {"step": "intake", "records": []}, {"step": "intake"}])
async def test_the_write_it_is_given_takes_observations_alone(world, caplog, args):
    caplog.set_level(logging.INFO)
    before = world.values()
    assert await world.fold(_write("raw", args=args)) == FoldWritten(refused=1)
    assert _reasons(caplog) == [OBSERVES_ONLY] and world.values() == before and world.evidence() == []


async def test_an_item_that_raises_is_its_own_refusal_and_the_rest_are_written(world, caplog):
    done = await world.fold(_write("broken"), _write(place=2))
    assert done == FoldWritten(written=1, refused=1, broken=1) and "the toy half is down" in caplog.text


async def test_what_the_write_itself_refuses_is_a_refusal_with_its_words(world, caplog):
    caplog.set_level(logging.INFO)
    assert await world.fold(_write(side="left", reps="a dozen")) == FoldWritten(refused=1)
    assert "field 'reps' takes number" in _reasons(caplog)[0]


async def test_a_store_that_cannot_be_read_refuses_all_and_raises_nothing(world, caplog):
    class Down:
        async def read_root(self, *args):
            raise RuntimeError("toy store down")
    assert await world.fold(_write(), _write(place=2), store=Down()) == FoldWritten(refused=2, broken=2)
    assert "toy store down" in caplog.text


async def test_a_project_with_no_programme_and_another_type_write_nothing(kit_db):
    bare = FoldWorld(kit_db)
    assert await bare.fold(_write()) == FoldWritten(refused=1)
    other = SimpleNamespace(slug=SLUG, template="journal", session=PROJECT.session)
    bare.kit.meter.take()
    assert await bare.fold(_write(), project=other) == FoldWritten() and bare.kit.meter.take() == 0


# ----------------------------------------------------------------------------- again


async def test_the_same_items_again_write_nothing_in_another_process_too(world):
    items = (_write(), _write("remark", "Left side", place=2))
    assert await world.fold(*items) == FoldWritten(written=2)
    stored = world.evidence()
    fresh = CoachingWriteService(world.store, PLANNED, world.dispatch.dispatch, clock=world.clock)
    assert await world.fold(*items, write=fresh.write) == FoldWritten(already=2)
    assert await world.fold(*items) == FoldWritten(already=2) and world.evidence() == stored


async def test_what_the_coach_noted_at_that_message_is_not_written_again_and_another_side_is(world):
    await world.write("intake", item("observe", kind="toy:drill", fields={"side": "left", "reps": 12}),
                      run=world.run("t-4", text=SAID))
    done = await world.fold(_write(), _write(place=2, side="right", reps=12))
    assert done == FoldWritten(written=1, already=1) and len(world.evidence()) == 2


async def test_two_processes_that_apply_one_stored_fold_at_the_same_time_write_it_once(world):
    """Both have read the record before either writes: the commit looks once more."""
    waiting = []

    class Together:
        """The store, whose commits start only once both processes have come to theirs."""
        def __getattr__(self, name):
            return getattr(world.store, name)

        async def commit(self, *args):
            waiting.append(1)
            for _ in range(200):
                if len(waiting) >= 2:
                    break
                await asyncio.sleep(0)
            return await world.store.commit(*args)
    first, second = (CoachingWriteService(Together(), PLANNED, world.dispatch.dispatch, clock=world.clock) for _ in (1, 2))
    done = await asyncio.gather(world.fold(_write(), write=first.write), world.fold(_write(), write=second.write))
    assert len(waiting) == 2 and sorted((d.written, d.already) for d in done) == [(0, 1), (1, 0)]
    assert len(world.evidence()) == 1


async def test_the_coach_writing_at_the_same_time_loses_nothing(world):
    """The client goes on in a new session while the last one is folded."""
    coach = [world.write("intake", item("observe", kind="toy:drill", fields={"side": "right", "reps": n}),
                         run=world.run(f"t-new-{n}", days=1)) for n in (1, 2, 3)]
    done, *answers = await asyncio.gather(world.fold(_write(), _write("remark", "Left side", place=2), days=1), *coach)
    assert done == FoldWritten(written=2) and not any(a.failed for a in answers) and len(world.evidence()) == 5


# ----------------------------------------------------------------------------- a practice that is over


async def test_a_verdict_that_comes_late_lies_in_its_practice_and_moves_neither_its_outcome_nor_the_line(world):
    await world.begin()
    closed_at = MORNING + timedelta(hours=2)
    await world.store.sitting_conditional(USER, SLUG, KEY, SittingStatus.OPEN, lambda stored, _: SittingChange(replace(
        stored, status=SittingStatus.CLOSED, closed_at=closed_at, closed_by=KernelCloser.DAY_END,
        outcome=Outcome.PARTIAL)))
    sittings, values, pointer = world.raw("coaching_sittings"), world.values(), world.raw("coaching_current")["_pointer"]
    assert await world.fold(_write(), turns=(_turn(minutes=30),), hours=20) == FoldWritten(written=1)
    assert world.raw("coaching_sittings") == sittings and world.values() == values
    assert world.raw("coaching_current")["_pointer"] == pointer and pointer["line"] == "u1:l1"
    [record] = world.evidence()
    [sitting] = sittings.values()
    assert sitting["opened_at"] < record["at"] < sitting["closed_at"] and sitting["outcome"] == "partial"


async def test_a_paused_programme_takes_the_record_of_a_message_sent_before_the_pause(world):
    paused = await world.write("pause", item("add", attribute="pauses", fields={
        "start": str(DAY + timedelta(days=1)), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}),
        run=world.run("t-pause", days=1))
    assert not paused.failed, paused.text
    before = world.values()
    assert await world.fold(_write(), days=1) == FoldWritten(written=1) and world.values() == before


async def test_how_many_came_after_the_plan_of_the_same_day_is_logged(world, caplog):
    caplog.set_level(logging.INFO)

    class Planned:
        def __getattr__(self, name):
            return getattr(world.store, name)

        async def plan_run(self, user_id, slug):
            return SimpleNamespace(state="done", at=MORNING + timedelta(hours=3))
    await world.fold(_write(), store=Planned())
    assert "1 record(s) of the fold came after that day's plan run" in caplog.text


# ----------------------------------------------------------------------------- the places to look


async def _text(world, turns, folds):
    moment = FoldMoment(MORNING + timedelta(hours=6), None, ZONE, turns)
    return (await coaching_fold_records(PLANNED, world.store, world.reader, folds)(USER, PROJECT, moment)).text


async def test_the_places_stand_before_the_counted_facts_and_nothing_else_of_the_block_changes(world):
    plain, folds = await _text(world, (_turn(),), None), {toy.PACKAGE: world.half}
    text = await _text(world, (_turn(),), folds)
    places = "PLACES TO LOOK\n- 1 turns, 0 on record\n\n"
    at = text.index(places)
    assert text[:at] + text[at + len(places):] == plain and text[at + len(places):].startswith("EVERY FACT CODE COUNTS")
    [talk] = world.half.talks
    assert talk.days == {4: DAY} and talk.programme.slug == SLUG
    assert await _text(world, (), folds) == plain and await _text(world, (_turn(words=""),), folds) == plain


async def test_places_that_cannot_be_found_out_leave_the_block_as_it_is(world, caplog):
    async def places(talk):
        raise RuntimeError("toy places down")
    plain, world.half.places = await _text(world, (_turn(),), None), places
    assert await _text(world, (_turn(),), {toy.PACKAGE: world.half}) == plain and "toy places down" in caplog.text


# ----------------------------------------------------------------------------- the wiring


def _registry(writes_at_fold):
    return CoachingRegistry.build([TypeRegistration(replace(toy.descriptor(), writes_at_fold=writes_at_fold),
                                                    assets=TypeAssets(toy.SKILLS, toy.TEXTS))])


def test_a_type_writes_at_the_fold_when_its_descriptor_and_its_entry_both_say_so(caplog):
    deps, half = ServicesDeps(None, None, None), ToyFold()
    entry = TypeEntry(toy.PACKAGE, lambda data: toy.descriptor(), fold=lambda given, descriptor: half)
    assert _registry(True).writes_at_fold() == {toy.PACKAGE} and _registry(False).writes_at_fold() == frozenset()
    assert coaching_folds(_registry(True), deps, (entry,)) == {toy.PACKAGE: half} and caplog.text == ""
    assert coaching_folds(_registry(True), deps, (replace(entry, fold=lambda given, descriptor: None),)) == {}
    for registry, types in ((_registry(True), (replace(entry, fold=None),)), (_registry(False), (entry,))):
        caplog.clear()
        assert coaching_folds(registry, deps, types) == {} and "writes nothing at the fold" in caplog.text
    assert coaching_folds(CoachingRegistry.build([]), deps) == {}
    assert coaching_fold_writes(PLANNED, None, SimpleNamespace(read=None), None, {}) is no_fold_writes


# ----------------------------------------------------------------------------- what is on record put right


class Gapped(ToyFold):
    """The toy's half that counts gaps: a drill with no side is one, and so is a side nothing was done on (`about`); `amend`
    corrects the record it names, `leave` marks its gap as left."""

    def __init__(self, broken=False) -> None:
        super().__init__()
        self.left, self.broken = set(), broken

    async def gaps(self, talk):
        if self.broken:
            raise RuntimeError("toy gaps are down")
        loose = [Gap(e.envelope.id, "drill") for e in talk.evidence if not e.fields.get("side")]
        done = {e.fields.get("side") for e in talk.evidence}
        sides = [Gap(f"side:{side}", "side", about=side) for side in ("left", "right") if side not in done]
        return tuple(g for g in (*loose, *sides) if g.id not in self.left)

    async def write(self, given):
        if given.write.kind == "leave":
            self.left.add(given.write.record)
            return FoldResult(written=("toy",), left=True)
        if given.write.kind == "amend":
            self.items.append(given)
            return result_of(await given.programme.write({"step": "intake", "records": [
                {"op": "amend", "record": given.write.record, "why": given.write.why, **given.write.fields}]}))
        return await super().write(given)


def _named(record, kind="amend", place=1, **fields):
    return FoldWrite(place, 0, kind, "", "toy reason", fields, record)


async def _loose(world, count):
    """`count` drills on record without a side, of the turns 4 and on."""
    turns = tuple(_turn(4 + n, 5 + n) for n in range(count))
    await world.fold(*(_write(turn=t.number, place=t.number, reps=n + 1) for n, t in enumerate(turns)), turns=turns)
    return [e["id"] for e in world.evidence()], turns


async def test_what_rests_on_the_talk_is_written_first_and_an_amendment_may_be_of_any_day(world, caplog):
    caplog.set_level(logging.INFO)
    world.half = Gapped()
    [old], _ = await _loose(world, 1)
    done = await world.fold(_named(old, into=[{"fields": {"side": "left"}}]), _write(turn=9, place=2, side="right", reps=9),
                            turns=(_turn(9, 5 + 24 * 60),), days=1)
    assert done == FoldWritten(written=2)
    assert [given.write.record for given in world.half.items[-2:]] == ["", old]
    [mended] = [e for e in world.evidence() if e.get("supersedes") == old]
    assert (mended["fields"]["side"], mended["actor"], mended["on"]) == ("left", FOLD_ACTOR, DAY.isoformat())
    assert "gaps asked=3 (drill 1, side 2) written=3 (drill 1, side 2) left=0 refused=0 skipped=0" in caplog.text
    assert (await world.fold(_named(old, into=[{"fields": {"side": "left"}}]), days=1)).already == 1


async def test_what_became_of_each_gap_is_logged_and_the_open_ones_are_named(world, caplog):
    caplog.set_level(logging.INFO)
    world.half = Gapped()
    (one, two, three), turns = await _loose(world, 3)
    await world.fold(_named(one, "leave"), _named(two, into=[{"fields": {"side": 7}}], place=2), turns=turns)
    said = [r.getMessage() for r in caplog.records if "gaps asked=" in r.getMessage()][-1]
    assert "asked=5 (drill 3, side 2) written=0 left=1 (drill 1) refused=1 (drill 1) skipped=3 (drill 1, side 2)" in said
    assert said.endswith(f"asked again at the next fold: {two}, {three}, side:left, side:right")
    assert f"item 2 (amend, {two}) not written: " in caplog.text


async def test_gaps_that_cannot_be_counted_stop_no_item(world, caplog):
    world.half = Gapped(broken=True)
    assert await world.fold(_write()) == FoldWritten(written=1) and "toy gaps are down" in caplog.text


async def test_the_gaps_shown_to_the_fold_are_counted_in_the_log(world, caplog):
    caplog.set_level(logging.INFO)
    world.half = Gapped()
    await _loose(world, 1)
    await _text(world, (_turn(),), {toy.PACKAGE: world.half})
    assert "gaps shown to the fold: 3 (drill 1, side 2)" in caplog.text


async def test_a_value_is_written_only_where_the_type_lets_its_fold_set_it(world, caplog):
    """Every other value stays refused (`test_the_write_it_is_given_takes_observations_alone`)."""
    caplog.set_level(logging.INFO)
    lets = CoachingRegistry.build([TypeRegistration(replace(toy.planned_descriptor(), fold_sets=("toy:level",)),
                                                    assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    hook = coaching_fold_writes(lets, world.store, world.reader, world.writes.write, {toy.PACKAGE: world.half})
    moment = FoldMoment(MORNING + timedelta(hours=6), None, ZONE, (_turn(),))
    for attribute, refused in (("toy:level", False), ("goals", True)):
        caplog.clear()
        args = {"step": "intake", "records": [item("set", attribute=attribute, fields={"value": "x"})]}
        await hook(USER, PROJECT, moment, (_write("raw", args=args),))
        assert (OBSERVES_ONLY in _reasons(caplog)) is refused
