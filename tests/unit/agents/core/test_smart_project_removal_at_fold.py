"""A fact the owner removed himself leaves a project at its next fold, like every other change (owner rule 2026-12-04:
a project session's prefix never changes mid-session; decisions/project_prefix_frozen_per_generation.md). The count of
his removals is still recorded on the frame, and is no part of the prefix's key."""
from src.domain.project import RequestFrame, prefix_key
from tests.unit.agents.core.project_prefix_world import OWN, SLUG, USER, PrefixWorld
from tests.unit.agents.core.test_smart_project_prefix import _assert_same_prefix


async def test_a_removed_fact_stays_in_the_prefix_until_the_fold_and_leaves_it_there():
    world = await PrefixWorld().create()
    first = await world.owner_turn(OWN[0])
    removed = world.account.facts[0]
    assert removed in first.system_instruction
    world.account.facts.remove(removed)
    world.account.removals += 1                                          # the owner's removal, counted on the account
    same = [await world.run("project_reminder"), await world.owner_turn(OWN[1])]
    for request in same:
        await _assert_same_prefix("claude", first, request)
    stored = await world.store.get_prefix_frame(USER, SLUG)
    assert stored is not None and stored.owner_removals == 0              # the frame of before the removal stands

    await world.cut()
    nxt = await world.owner_turn(OWN[2])
    assert removed not in nxt.system_instruction
    rebuilt = await world.store.get_prefix_frame(USER, SLUG)
    assert rebuilt is not None and rebuilt.owner_removals == 1            # recorded on the next generation's frame


def test_the_removal_count_is_no_part_of_the_prefix_key():
    frame = RequestFrame(owner_seq=0, provider="claude", model="claude-model", system_prompt="SYSTEM",
                         saved_at="2026-12-04T09:00:00Z", generation=1, block_stamp="[1]", prefix_version=1)
    assert prefix_key(frame.model_copy(update={"owner_removals": 3})) == prefix_key(frame)
