"""What a type's own records add to a fold (`FoldSideServices.records`, hook 8 of `domain/coaching_hooks.py`;
PROJECT_CHANNELS_RFC §5.5), over `test_project_fold_task.World`: the block the call is given, the moment the hook is asked
at, and Handoff as the type stores it. Assertions are on what the call was given and what ends up stored."""
import json
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_fold_records
from src.domain.coaching_hooks import FoldMoment, FoldRecords
from src.domain.project_catalogue import section_text
from src.domain.project_fold import parse_fold_output
from src.domain.project_fold_request import render_fold_message
from src.domain.ui_messages import UIMessage
from src.services.project_fold_task import FoldSideServices, ProjectFoldTask
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
from tests.unit.services.test_project_fold_task import (
    LOG, NOW, PACKAGES, REVIEW, SECTIONS, SLUG, STATE, U, World, _closed, _crash, _fold, _levels, _quiet, _success,
)

KEY = "lamp-orbit-fern"


def _dated(former: str, written: str) -> str:
    """A type's way with the section: what stood there, then what the fold wrote."""
    return f"{former.strip()} | {written}"


class RecordsWorld(World):
    """The world whose type gives the fold `answer` (one that is an exception is raised)."""

    def __init__(self, kit_db, answer) -> None:
        super().__init__(kit_db)
        self.answer, self.asked = answer, []
        self.task = self.with_side(FoldSideServices(records=self.records))

    def with_side(self, side):
        return ProjectFoldTask(
            store=self.store, files=self.files, packages=PACKAGES, run_fold=self._run_fold, user_repo=self.users,
            notifications=self, agent_budget_s=1320, side=side, clock=lambda: self.now, monotonic=lambda: self.mono,
            nonce=lambda: "n0nce0001")

    async def records(self, user_id, project, moment):
        self.asked.append((user_id, project.slug, moment))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


async def _world(kit_db, answer=FoldRecords("toy records", _dated)):
    world = RecordsWorld(kit_db, answer)
    await world.create()
    await world.turns(2)
    return world


def _handoff(world):
    return section_text(world.live(STATE), "Handoff").strip()


async def test_the_records_are_a_block_of_the_call_and_the_hook_is_told_the_fold_before_this_one(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(), _quiet()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.calls[0]["blocks"]["type_records"] == "toy records"
    folded = (await world.project()).session.folded_at
    await world.turns(1)
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.asked == [(U, SLUG, FoldMoment(NOW, None, "UTC")), (U, SLUG, FoldMoment(NOW, folded, "UTC"))]


async def test_a_type_with_nothing_to_say_and_a_hook_that_fails_leave_the_call_as_it_is_without_them(kit_db, caplog):
    plain = World(kit_db)
    await plain.create()
    await plain.turns(2)
    plain.answers = [_fold()]
    await plain.deliver()
    for answer in (FoldRecords(), RuntimeError("toy records down")):
        world = await _world(kit_db, answer)
        world.answers = [_fold()]
        assert (await world.deliver())[0]["status"] == "folded"
        assert world.calls == plain.calls and world.live(STATE) == plain.live(STATE)
    assert _levels(caplog, "folding without them: RuntimeError: toy records down") == {"ERROR"}


async def test_an_ordinary_project_is_folded_as_before_where_a_type_with_records_is_registered(kit_db):
    async def read(*args, **kwargs):
        raise AssertionError("no programme is read for another type")
    worlds = [World(kit_db), RecordsWorld(kit_db, None)]
    worlds[1].task = worlds[1].with_side(FoldSideServices(records=coaching_fold_records(
        REGISTRY, SimpleNamespace(read_projection=read), SimpleNamespace(read=read))))
    for world in worlds:
        await world.create()
        await world.turns(2)
        world.answers = [_fold()]
        assert (await world.deliver())[0]["status"] == "folded"
    without, beside = worlds
    assert beside.calls == without.calls and beside.live(STATE) == without.live(STATE)


def test_the_request_without_records_is_byte_for_byte_the_one_it_was():
    names = ("fold_rules", "template", "session", "turns", "state", "subprojects", "rules", "awaiting_answers",
             "registry_lines", "views")
    given = {name: f"{name} one\n\n{name} two" for name in names}
    text = "Fold.\n\n" + "\n\n".join(f"{n} {{\n    {n} one\n\n    {n} two\n}}" for n in names)
    message = render_fold_message("Fold.", given, KEY)
    assert text in message
    with_records = render_fold_message("Fold.", {**given, "type_records": "toy"}, KEY)
    assert with_records == message.replace(text, text + "\n\ntype_records {\n    toy\n}")


async def test_handoff_is_stored_as_the_type_stores_it_and_a_stored_fold_applied_again_writes_the_same(kit_db):
    """The redelivery is a revision without the hook: nothing new is stored for it to refuse, and the text is the same."""
    world = await _world(kit_db)
    former = _handoff(world)
    world.answers = [_fold()]
    world.before_put(REVIEW, _crash)                                       # state.md landed, the rest did not
    with pytest.raises(RuntimeError):
        await world.deliver()
    stored = (await world.store.get_pending_fold(U, SLUG)).output
    as_stored = f"{former} | {SECTIONS['Handoff']}"
    assert stored == _fold(sections={**SECTIONS, "Handoff": as_stored})    # the answer, and no field beside its own
    assert parse_fold_output(json.dumps(stored)).sections["Handoff"] == as_stored
    assert _handoff(world) == as_stored
    world.task = world.with_side(FoldSideServices())
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    assert _handoff(world) == as_stored and len(world.fold_versions(STATE)) == 1 and len(world.calls) == 1


async def test_the_next_fold_is_given_the_section_as_it_stands(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(), _quiet(sections={**SECTIONS, "Handoff": "Second words."})]
    await world.deliver()
    first = _handoff(world)
    await world.turns(1)
    assert (await world.deliver())[0]["status"] == "folded"
    assert _handoff(world) == f"{first} | Second words."


async def test_the_size_check_counts_what_code_adds_before_the_fold_is_stored(kit_db, caplog):
    """The agent's own check says it too, so the model is asked for a shorter answer; the files stay as they were."""
    world = await _world(kit_db, FoldRecords("toy", lambda former, written: written + "x" * 20_000))
    before = world.live(STATE)
    said = []

    async def run_fold(user_id, account_id, slug, seqs, blocks, live_state, check=None):
        said.append([v.check.value for v in check(parse_fold_output(json.dumps(_fold())))])
        return _success(_fold())
    world.task._run_fold = run_fold
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert len(said) == 1 and len(said[0]) == 1 and said[0][0] in caplog.text
    assert world.live(STATE) == before and world.fold_versions(LOG) == []
    assert await world.store.get_pending_fold(U, SLUG) is None


async def test_the_fold_of_a_close_stores_the_section_the_same_way(kit_db):
    world = await _world(kit_db)
    former = _handoff(world)
    await world.store.archive_project(U, SLUG, _closed())
    world.answers = [_fold()]
    assert (await world.deliver("close"))[0]["status"] == "folded"
    assert _handoff(world) == f"{former} | {SECTIONS['Handoff']}" and "\nstatus: reached\n" in world.live(STATE)


@pytest.mark.parametrize("anew, heading, told", [
    (frozenset({"goal"}), "Handoff", False), (frozenset({"goal"}), "Focus", True),
    (frozenset({"learning"}), "Handoff", True), (frozenset(), "Handoff", True)])
async def test_a_shrinking_handoff_is_not_told_to_the_owner_where_the_type_has_it_written_anew(
        kit_db, anew, heading, told):
    """Also when a revision applies the stored fold again: it goes by the type, not by what the hook said."""
    world = await _world(kit_db, FoldRecords())
    world.task = world.with_side(FoldSideServices(handoff_anew=anew))
    world.answers = [_fold(sections={**SECTIONS, heading: "Toy words. " * 60}), _quiet(sections=SECTIONS)]
    await world.deliver()
    world.notices.clear()
    await world.turns(20)
    world.before_put(LOG, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert (await world.deliver())[0]["status"] == "folded"
    lines = [line for _, fields in world.notices for line in fields.get("lines", "").split("\n")]
    shrank = [line for line in lines if UIMessage.PROJECT_FOLD_WARN_SECTION_SHRANK.value in line]
    assert len(shrank) == told and all(f"heading={heading}" in line for line in shrank)
