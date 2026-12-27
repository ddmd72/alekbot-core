"""What a fold writes to the records of the project's type (`FoldSideServices.writes`, hook 9 of `domain/coaching_hooks.py`;
PROJECT_CHANNELS_RFC §5.5), over `test_project_fold_task.World`: whose items are handed over, when, what the hook is told, and
that nothing it does reaches the fold. Assertions are on what the hook was given and what ends up stored."""
import asyncio
import logging
from datetime import timedelta

import pytest

from src.domain.coaching_hooks import FoldMoment, FoldWritten
from src.domain.project import ProjectTurnDraft, TurnKind
from src.infrastructure.project_flags import fold_type_writes_enabled
from src.services import project_fold_task
from src.services.project_fold_task import FoldSideServices
from tests.unit.services.test_project_fold_task import (
    NOW, SLUG, STATE, T0, U, World, _closed, _fold, _levels, _quiet)
from tests.unit.services.test_project_fold_task_records import RecordsWorld

ITEM = {"turn": 1, "kind": "toy", "quote": "Owner message", "why": "a toy reason", "deep": [[1], [2]]}
SWITCH = "PROJECT_FOLD_TYPE_WRITES"


class WritesWorld(RecordsWorld):
    """The world of a type (`goal`, unless `types` says another) whose fold writes to its records; `outcome` is what the hook
    answers, raises or does."""

    def __init__(self, kit_db, types=frozenset({"goal"})) -> None:
        super().__init__(kit_db, None)
        self.given, self.outcome = [], FoldWritten(written=1)
        self.task = self.with_side(FoldSideServices(writes=self.writes, writes_at_fold=types,
                                                    writes_on=fold_type_writes_enabled))

    async def writes(self, user_id, project, moment, items):
        self.given.append((user_id, project, moment, items, self.live(STATE), project.session.generation))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return await self.outcome() if callable(self.outcome) else self.outcome


async def _world(kit_db, *answers, **kw):
    world = WritesWorld(kit_db, **kw)
    await world.create()
    await world.turns(2)
    world.answers = list(answers)
    return world


def _asking(*items, **over):
    return _fold(type_writes=list(items) or [ITEM], **over)


async def _refuse_the_cut_once(world):
    commit = world.store.commit_cut

    async def down(*args, **kwargs):
        world.store.commit_cut = commit
        raise RuntimeError("the instance died")
    world.store.commit_cut = down


async def test_the_items_are_handed_over_with_the_talk_after_the_files_and_before_the_cut(kit_db):
    world = await _world(kit_db, _asking())
    await world.store.append_turn(U, SLUG, ProjectTurnDraft(
        kind=TurnKind.OWNER, created_at=T0 + timedelta(minutes=9), started_at=T0, message_at=T0 + timedelta(minutes=8),
        text="typed words", answer="Answer", prompt_text="Answer", spoken=False), "turn-9")
    skeleton = world.live(STATE)
    assert (await world.deliver())[0]["status"] == "folded"
    [(user, project, moment, [item], state, generation)] = world.given
    assert (user, project.slug, generation) == (U, SLUG, 0) and state != skeleton and state == world.live(STATE)
    assert (moment.now, moment.since, moment.zone) == (NOW, None, "UTC")
    assert (item.place, item.turn, item.quote, item.fields) == (1, 1, "Owner message", {"deep": [[1], [2]]})
    assert [(t.number, t.id, t.typed, t.words) for t in moment.turns] == [
        (1, "turn-1", False, "Owner message 1 about Q1"), (2, "turn-2", False, "Owner message 2 about Q1"),
        (3, "turn-9", True, "typed words")]
    assert moment.turns[2].at == T0 + timedelta(minutes=8) and (await world.project()).session.generation == 1


async def test_hook_8_of_such_a_type_is_told_the_talk_before_the_call(kit_db):
    world = await _world(kit_db, _fold())
    world.task = world.with_side(FoldSideServices(records=world.records, writes_at_fold=frozenset({"goal"})))
    world.answer = project_fold_task.FoldRecords("toy records")
    await world.deliver()
    [(_, _, moment)] = world.asked
    assert [t.number for t in moment.turns] == [1, 2] and world.given == []


async def test_in_any_other_project_the_request_the_answer_and_the_store_are_as_they_were(kit_db):
    """Even one whose answer carries items: they leave it before it is stored, so what is stored is what a revision without
    them reads."""
    stored = []
    for world, answer in ((World(kit_db), _fold()), (await _world(kit_db, types=frozenset({"case"})), _asking())):
        if not isinstance(world, WritesWorld):
            await world.create()
            await world.turns(2)
        world.answers = [answer]
        await _refuse_the_cut_once(world)
        assert (await world.deliver())[1] == 503
        pending = (await world.store.get_pending_fold(U, SLUG)).model_dump(exclude={"fold_id"})
        turns = [t.model_dump() for t in await world.store.load_turns(U, SLUG, [1, 2])]
        assert (await world.deliver())[0]["status"] == "folded"
        stored.append((world.calls, pending, turns, world.live(STATE)))
        assert "type_writes" not in pending["output"] and all("spoken" not in t for t in turns)
        assert getattr(world, "given", []) == []
    assert stored[0] == stored[1]


async def test_a_crash_between_the_records_and_the_cut_hands_the_same_items_over_again_and_folds(kit_db):
    world = await _world(kit_db, _asking())
    await _refuse_the_cut_once(world)
    assert (await world.deliver())[1] == 503
    world.now = NOW + timedelta(hours=30)
    world.outcome = FoldWritten(already=1)
    assert (await world.deliver())[0]["status"] == "folded"
    first, second = world.given
    assert first[2:4] == second[2:4] and second[2].now == NOW       # the moment of the fold, not of the delivery
    assert len(world.calls) == 1


@pytest.mark.parametrize("raw", ["toy", {"turn": 1}, [7], [{**ITEM, "quote": ""}], [{**ITEM, "turn": "1"}]])
async def test_a_wrong_shape_is_logged_and_the_fold_is_the_same(kit_db, caplog, raw):
    world = await _world(kit_db, _fold(type_writes=raw))
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.given == [] and _levels(caplog, "1 item(s) for the type's records have no shape of one") == {"WARNING"}
    assert len(world.calls) == 1 and world.notices == []


async def _slow():
    await asyncio.sleep(5)


@pytest.mark.parametrize("outcome", [RuntimeError("toy records down"), _slow])
async def test_a_hook_that_raises_or_hangs_never_holds_the_fold(kit_db, caplog, monkeypatch, outcome):
    monkeypatch.setattr(project_fold_task, "TYPE_WRITES_TIMEOUT_S", 0.01)
    world = await _world(kit_db, _asking())
    world.outcome = outcome
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert _levels(caplog, "the type's records not written, or not all") == {"ERROR"}
    assert (await world.project()).session.generation == 1 and len(world.given) == len(world.calls) == 1


async def test_what_came_of_the_items_is_one_line_of_the_log(kit_db, caplog):
    caplog.set_level(logging.INFO)
    world = await _world(kit_db, _asking(ITEM, ITEM, ITEM))
    world.outcome = FoldWritten(1, 1, 1)
    await world.deliver()
    assert f"[ProjectFold] {SLUG}: type records asked=3 written=1 already=1 refused=1" in caplog.text


async def test_an_item_a_failure_kept_from_the_records_ends_the_fold_as_a_refused_one_does(kit_db, caplog):
    """`broken` is for the talk read once more; the fold neither waits for the store nor asks again."""
    caplog.set_level(logging.INFO)
    left = []
    for broken in (0, 2):
        caplog.clear()
        world = await _world(kit_db, _asking(ITEM, ITEM))
        world.outcome = FoldWritten(refused=2, broken=broken)
        assert await world.deliver() == ({"status": "folded"}, 200)
        assert f"[ProjectFold] {SLUG}: type records asked=2 written=0 already=0 refused=2" in caplog.text
        session = (await world.project()).session
        assert session.generation == 1 and len(world.given) == len(world.calls) == 1
        left.append((session.model_dump(exclude={"generation_key"}), world.calls, world.live(STATE), world.notices))
    assert left[0] == left[1]


@pytest.mark.parametrize("value, written", [("off", False), (" OFF ", False), ("0", False), ("on", True), ("", True)])
async def test_the_switch_keeps_the_writing_off_and_touches_nothing_else(kit_db, monkeypatch, value, written):
    monkeypatch.setenv(SWITCH, value)
    world, plain = await _world(kit_db, _asking()), await _world(kit_db, _asking())
    assert (await world.deliver())[0]["status"] == "folded"
    monkeypatch.delenv(SWITCH)
    await plain.deliver()
    assert len(world.given) == written and len(plain.given) == 1
    assert world.calls == plain.calls and world.live(STATE) == plain.live(STATE)


async def test_the_fold_of_a_close_and_of_new_write_too_and_an_answer_with_no_item_asks_nothing(kit_db):
    closing = await _world(kit_db, _asking())
    await closing.store.archive_project(U, SLUG, _closed())
    assert (await closing.deliver("close"))[0]["status"] == "folded" and len(closing.given) == 1
    anew = await _world(kit_db, _asking(), _quiet())
    assert (await anew.deliver("new"))[0]["status"] == "folded" and len(anew.given) == 1
    folded = (await anew.project()).session.folded_at
    await anew.turns(1)
    assert (await anew.deliver("new"))[0]["status"] == "folded" and len(anew.given) == 1
    assert folded is not None


async def test_the_owner_writing_while_it_runs_is_a_turn_of_the_next_session(kit_db):
    world = await _world(kit_db, _asking())

    async def goes_on():
        await world.turns(1)
        return FoldWritten(written=1)
    world.outcome = goes_on
    assert (await world.deliver())[0]["status"] == "folded"
    [(_, _, moment, *_)] = world.given
    session = await world.store.load_session(U, SLUG)
    assert [t.number for t in moment.turns] == [1, 2] and [t.seq for t in session.turns] == [3]


async def test_turns_stored_before_this_change_are_read_and_told_as_not_typed(kit_db):
    world = await _world(kit_db, _asking())
    await world.deliver()
    [(_, _, moment, *_)] = world.given
    assert isinstance(moment, FoldMoment) and not any(t.typed for t in moment.turns)


# ----------------------------------------------------------------------------- hook 10: who deletes the folded turns


async def _leaving(kit_db, answer, *answers, types=frozenset({"goal"}), turns=12):
    """A world whose type is offered the talk; `given` is what the hook was told and the generation it was asked in."""
    world = WritesWorld(kit_db)
    given = []

    async def talk_leaves(user_id, project, moment, numbers):
        generation = (await world.project()).session.generation
        given.append((user_id, project.slug, [t.number for t in moment.turns], numbers, generation))
        if isinstance(answer, Exception):
            raise answer
        return await answer() if callable(answer) else answer
    world.task = world.with_side(FoldSideServices(writes_at_fold=types, talk_leaves=talk_leaves))
    await world.create()
    await world.turns(turns)
    world.answers = list(answers) or [_fold(keep=[12])]
    return world, given


async def _stored(world, turns=12):
    return [t.seq for t in await world.store.load_turns(U, SLUG, range(1, turns + 1))]


async def test_the_talk_is_offered_once_before_the_cut_with_the_kept_turns_and_the_numbers_that_leave(kit_db):
    world, given = await _leaving(kit_db, True)
    assert (await world.deliver())[0]["status"] == "folded"
    kept = (await world.project()).session.kept_seqs
    leaving = tuple(n for n in range(1, 13) if n not in kept)
    assert kept and given == [(U, SLUG, list(range(1, 13)), leaving, 0)]
    assert await _stored(world) == list(range(1, 13)) and (await world.project()).session.generation == 1


async def _late():
    await asyncio.sleep(60)
    return True


@pytest.mark.parametrize("answer", [False, RuntimeError("toy hook down"), _late])
async def test_a_type_that_does_not_keep_the_talk_fails_or_is_late_has_its_turns_deleted_and_the_fold_stands(
        kit_db, monkeypatch, answer):
    monkeypatch.setattr(project_fold_task, "TALK_LEAVES_TIMEOUT_S", 0.01)
    world, given = await _leaving(kit_db, answer)
    assert (await world.deliver())[0]["status"] == "folded"
    assert len(given) == 1 and await _stored(world) == (await world.project()).session.kept_seqs


async def test_any_other_type_is_not_asked(kit_db):
    world, given = await _leaving(kit_db, True, types=frozenset({"case"}))
    assert (await world.deliver())[0]["status"] == "folded"
    assert given == [] and await _stored(world) == (await world.project()).session.kept_seqs


async def test_a_fold_whose_cut_failed_offers_the_same_talk_again(kit_db):
    world, given = await _leaving(kit_db, True)
    await _refuse_the_cut_once(world)
    assert (await world.deliver())[1] == 503 and await _stored(world) == list(range(1, 13))
    assert (await world.deliver())[0]["status"] == "folded"
    assert len(given) == 2 and given[0] == given[1] and len(world.calls) == 1
