"""A fact the owner removed himself leaves a project at its next fold, like every other change (owner rule 2026-12-04:
a project session's prefix never changes mid-session; decisions/project_prefix_frozen_per_generation.md)."""
from tests.unit.agents.core.project_prefix_world import OWN, SLUG, USER, PrefixWorld
from tests.unit.agents.core.test_smart_project_prefix import _assert_same_prefix


async def test_a_removed_fact_stays_in_the_prefix_until_the_fold_and_leaves_it_there():
    world = await PrefixWorld().create()
    first = await world.owner_turn(OWN[0])
    removed = world.account.facts[0]
    assert removed in first.system_instruction
    stored = await world.store.get_prefix_frame(USER, SLUG)
    world.account.facts.remove(removed)                                  # the owner's removal, the baseline refreshed
    same = [await world.run("project_reminder"), await world.owner_turn(OWN[1])]
    for request in same:
        await _assert_same_prefix("claude", first, request)
    assert await world.store.get_prefix_frame(USER, SLUG) == stored     # the frame of before the removal stands

    await world.cut()
    nxt = await world.owner_turn(OWN[2])
    assert removed not in nxt.system_instruction
