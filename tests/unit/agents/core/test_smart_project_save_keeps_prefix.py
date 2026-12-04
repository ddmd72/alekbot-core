"""What the owner saves between folds — `rules.md`, the Brief in `state.md`, a rename — leaves every Smart request of the
generation on the prefix it started with: the same system prompt and tools at the provider's wire, from the stored
prefix and from a process that builds its own block; the next generation's request renders the saved text (owner rule
2026-12-04: a project session's prefix never changes mid-session; decisions/project_prefix_frozen_per_generation.md).

The world is `project_prefix_world.py` (real below the model). The saves' writes are made as their writers make them:
`rules.md` and `state.md` in the workspace (`ProjectTextService`, which no longer touches the generation's snapshot),
the names on the record (`set_names`)."""
from tests.unit.agents.core.project_prefix_world import OWN, SLUG, USER, PrefixWorld, Process
from tests.unit.agents.core.test_smart_project_prefix import _assert_same_prefix

RULES = f"projects/{SLUG}/rules.md"
STATE = f"projects/{SLUG}/state.md"
SAVED_RULES = "Name the shed's door before its roof."
SAVED_STATE = "## Brief\nPurpose: a dry shed by the first rain."


async def test_a_rules_and_a_brief_save_mid_generation_leave_the_prefix_byte_identical():
    world = await PrefixWorld().create()
    first = await world.owner_turn(OWN[0])
    stored = await world.store.get_prefix_frame(USER, SLUG)

    world.workspace.seed(USER, RULES, SAVED_RULES)
    world.workspace.seed(USER, STATE, SAVED_STATE)
    await world.store.set_names(USER, SLUG, "Garden shed", ["shed"], expected_title=None, expected_aliases=[])

    # A new process (a restart, a second instance) builds its block from the files as they are now; the stored
    # prefix of the same key answers it.
    same = [await world.run("project_reminder"), await world.owner_turn(OWN[1]),
            await world.owner_turn(OWN[2], Process(world))]
    for request in same:
        await _assert_same_prefix("claude", first, request)
        assert SAVED_RULES not in request.system_instruction and "Purpose: a dry shed" not in request.system_instruction
    assert await world.store.get_prefix_frame(USER, SLUG) == stored          # the key never moved: nothing rebuilt


async def test_the_next_generation_renders_what_was_saved():
    world = await PrefixWorld().create()
    first = await world.owner_turn(OWN[0])
    world.workspace.seed(USER, RULES, SAVED_RULES)
    await world.store.set_names(USER, SLUG, "Garden shed", [], expected_title=None, expected_aliases=[])
    await world.cut()
    nxt = await world.owner_turn(OWN[1])
    assert SAVED_RULES in nxt.system_instruction and "title: Garden shed" in nxt.system_instruction
    assert nxt.system_instruction != first.system_instruction
