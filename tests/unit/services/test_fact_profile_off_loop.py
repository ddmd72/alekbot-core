"""Whole-account CPU in the profile pass runs in a worker thread (a pass over a large account held the one event loop for a
long time and every other request hung): the per-fact planning, the open points and the people cards run off the loop,
through the real `FactProfileService` on the service rig. The domain functions are wrapped only to record the thread they
run in; each still computes the real answer. Invented cast."""
import threading
from typing import Dict, List

import pytest

from src.services import fact_profile_service as service_module
from tests.support.fact_kit import ACC
from tests.unit.services.test_fact_profile_answers_step import Answers
from tests.unit.services.test_fact_profile_cards_step import Cards, maria
from tests.unit.services.test_fact_profile_service import World, fid, ok

FACTS = ["Maria Doe likes tea", "Taras Melnyk works in Lviv"]


@pytest.fixture
def threads(monkeypatch) -> Dict[str, List[int]]:
    seen: Dict[str, List[int]] = {}

    def record(name: str):
        real = getattr(service_module, name)

        def wrapper(*args, **kwargs):
            seen.setdefault(name, []).append(threading.get_ident())
            return real(*args, **kwargs)
        monkeypatch.setattr(service_module, name, wrapper)

    for name in ("named_people", "classify_profile", "open_points", "build_person_cards_counted", "derive_profile"):
        record(name)
    return seen


async def test_planning_open_points_and_cards_run_in_a_worker_thread(threads):
    world = World(profile_answers=Answers())
    world.service._person_cards = Cards()
    for text in FACTS:
        await world.seed(text)
        world.profiler.replies[text] = ok(maria())
    loop_thread = threading.get_ident()

    run = await world.service.run(ACC, world.until, collect_points=True)

    assert not run.error and run.written == 2
    for name in ("named_people", "classify_profile", "open_points", "build_person_cards_counted"):
        assert threads[name], f"{name} never ran"
        assert loop_thread not in threads[name], f"{name} ran on the event loop"


async def test_a_rederivation_of_stored_answers_runs_in_a_worker_thread(threads):
    world = World()
    for text in FACTS:
        await world.seed(text)
        world.profiler.replies[text] = ok(maria())
    await world.profile_everything()
    for text in FACTS:
        world.docs[fid(text)]["profile_derivation"] = "old"
    threads.clear()
    loop_thread = threading.get_ident()

    run = await world.run()

    assert (run.rederived, run.written, run.called) == (2, 2, 0) and not run.error
    assert threads["derive_profile"] and loop_thread not in threads["derive_profile"]
    assert all(world.docs[fid(text)]["profile_derivation"] == world.derivation() for text in FACTS)
