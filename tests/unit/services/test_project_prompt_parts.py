"""What the project's type puts into the project block (hook 7, COACHING_PLATFORM_RFC §5.7), at the host's side: where
its keys stand in the block, when the hook is asked, what is held beside the bytes, and that a project whose type gives
nothing keeps its block byte for byte (a changed byte would rebuild the cached prefix of every live project)."""
import hashlib
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from src.domain.coaching_hooks import PromptPart, PromptParts, no_prompt_parts
from src.domain.project_prompt import project_rules_path, render_project_block
from src.domain.subproject import Subproject
from src.services.project_prompt_service import ProjectPromptService
from tests.unit.services.test_project_prompt_service import SLUG, World, _cut

PARTS = PromptParts((PromptPart("toy_plan", "what the toy plans", "line one\nline '''two'''"),
                     PromptPart("toy_list", "what to expect", "- one")), ("toy_plan=plan-1", "toy_list=A1"))
SHED = Subproject(id="S1", title="Garden shed", template="journal", description="The shed by the fence",
                  created_at=datetime(2026, 11, 2, tzinfo=timezone.utc), generation=0, proposal=None)


class Hook:
    def __init__(self, answer=PARTS) -> None:
        self.answer, self.asked = answer, []

    async def __call__(self, user_id, project):
        self.asked.append((user_id, project.slug, project.session.generation))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


async def _world(hook):
    world = World()
    await world.create()
    world.workspace.seed("u1", project_rules_path(SLUG), "Rule one.")
    world.service = ProjectPromptService(world.store, world.workspace, nonce_source=lambda: "n0nce1234",
                                         prompt_parts=hook)
    return world


@pytest.mark.parametrize("block, length, digest", [
    (render_project_block("demo-project", "Keep the log.\n\n## The first session\n\nSet up the frame.",
                          "Answer in short lines.", "Topic alpha: open", "n0nce1234", generation=0,
                          recent_log="## Session 2026-11-01\n\n- line", title="Demo", aliases=("the demo",),
                          subprojects=[SHED]),
     2676, "fe063926235cc8ac5a4a496c589a336f45a80158ced1cbdf7dc39f6efd45bdf0"),
    (render_project_block("demo-project", "", "", "", "n0nce1234", generation=1),
     385, "a7018c48c8f926e6b9bfcd52d7acba7e9990489f59b9c6f8a274b87182e63f72")], ids=["full", "bare"])
def test_a_block_with_no_part_of_a_type_has_the_bytes_it_had_before_types_gave_any(block, length, digest):
    # Taken from the renderer as it was before `parts`. A wanted change of the block's text changes them, and then
    # PREFIX_VERSION is due too (decisions/project_prefix_frozen_per_generation.md).
    assert (len(block), hashlib.sha256(block.encode()).hexdigest()) == (length, digest)


def _folder_line(block):
    return next(line for line in block.split("\n") if "// folder: " in line)


async def test_the_folder_line_names_the_types_own_root_beside_the_folder_and_nothing_else_changes():
    plain, pages = await _world(Hook()), await _world(Hook(replace(PARTS, read_root="client/")))
    before, after = (await plain.service.load("u1", SLUG)).block, (await pages.service.load("u1", SLUG)).block
    assert _folder_line(after) == _folder_line(before).replace(
        "only here;", "only here, and reads client/, which stands beside this folder and not in it;")
    assert "client/" not in before and after.replace(_folder_line(after), _folder_line(before)) == before


async def test_a_hook_that_gives_nothing_leaves_the_block_as_without_a_hook():
    plain, asked = await _world(no_prompt_parts), await _world(Hook(PromptParts()))
    plain.service = ProjectPromptService(plain.store, plain.workspace, nonce_source=lambda: "n0nce1234")
    ctx = await asked.service.load("u1", SLUG)
    assert ctx.block == (await plain.service.load("u1", SLUG)).block and ctx.block_holds == ()


async def test_the_parts_stand_after_the_rules_and_before_the_state_each_with_its_comment():
    ctx = await (await _world(Hook())).service.load("u1", SLUG)
    order = [ctx.block.index(text) for text in (
        "// rules: ", "// toy_plan: what the toy plans", "// toy_list: what to expect", "// state_snapshot: ",
        "rules: '''", "toy_plan: '''", "line one", "toy_list: '''", "state_snapshot:\n")]
    assert order == sorted(order)
    assert "line '''two'''" not in ctx.block                              # a part cannot close its own quotes
    assert ctx.block_holds == PARTS.holds


async def test_the_hook_is_asked_once_a_generation_and_what_is_held_goes_with_the_bytes():
    hook = Hook()
    world = await _world(hook)
    first = await world.service.load("u1", SLUG)
    hook.answer = PromptParts((PromptPart("toy_plan", "what the toy plans", "line three"),), ("toy_plan=plan-2",))
    again = await world.service.load("u1", SLUG)
    assert again.block is first.block and again.block_holds == PARTS.holds and len(hook.asked) == 1
    await _cut(world)
    folded = await world.service.load("u1", SLUG)
    assert "line three" in folded.block and "line one" not in folded.block and folded.block_holds == ("toy_plan=plan-2",)
    assert hook.asked == [("u1", SLUG, 0), ("u1", SLUG, 1)]


async def test_a_failed_read_of_the_types_records_gives_a_block_without_them_that_is_not_held():
    hook = Hook(RuntimeError("the store is down"))
    world = await _world(hook)
    for asked in (1, 2):                                         # a lasting fault: every turn gets a block and asks again
        ctx = await world.service.load("u1", SLUG)
        assert "Rule one." in ctx.block and "toy_plan" not in ctx.block
        assert ctx.incomplete and ctx.block_holds == () and len(hook.asked) == asked
    hook.answer = PARTS
    ctx = await world.service.load("u1", SLUG)
    assert "line one" in ctx.block and ctx.block_holds == PARTS.holds and not ctx.incomplete and len(hook.asked) == 3


async def test_a_failed_read_of_the_rules_still_raises(monkeypatch):
    world = await _world(Hook())

    async def down(*args, **kwargs):
        raise RuntimeError("the drive is down")
    monkeypatch.setattr(world.workspace, "read", down)
    with pytest.raises(RuntimeError, match="the drive is down"):
        await world.service.load("u1", SLUG)
