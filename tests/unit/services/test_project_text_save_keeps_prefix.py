"""The owner's save of a rules or Brief draft between folds leaves the running session's prompt as it was, and the next
generation's block renders the saved text (owner rule 2026-12-04: a project session's prefix never changes mid-session,
every change reaches it at the fold; decisions/project_prefix_frozen_per_generation.md). The world is
`tests/support/project_text_world.py`: the real `ProjectTextService` behind `ProjectDraftService`, the real project
store, and `ProjectPromptService` over the same stores."""
import pytest

from src.domain.project import PendingFold, SessionCut
from src.domain.project_catalogue import section_text
from src.domain.project_draft import DraftOrigin, SaveOutcome
from src.domain.project_owner_text import OwnerTextTarget
from src.services.project_prompt_service import ProjectPromptService
from tests.support.project_text_world import BRIEF, GOAL_STATE, SLUG, STATE, T0, U, World

RULES_TEXT = "Answer in short lines.\nName the shed's door before its roof."


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.create()
    return w


async def _save(world: World, target: OwnerTextTarget, text: str) -> SaveOutcome:
    code = (await world.texts.draft(U, SLUG, target, text, "You asked for it.", origin=DraftOrigin.MODEL)).code
    return (await world.saves.save(U, code)).outcome


async def _cut_from_the_live_state(world: World) -> None:
    """The fold's cut as `ProjectFoldTask._cut` makes it: the next generation's snapshot is the live `state.md`."""
    generation = (await world.store.get_project(U, SLUG)).session.generation
    fold_id = f"fold-{generation}"
    assert await world.store.save_pending_fold(U, SLUG, PendingFold(
        fold_id=fold_id, generation=generation, active_from_seq=1, kept_seqs=[], output={}, stored_at=T0)) is not None
    assert await world.store.commit_cut(U, SLUG, SessionCut(
        fold_id=fold_id, expected_generation=generation, active_from_seq=1, kept_seqs=[],
        state_snapshot=world.live(STATE)))


@pytest.mark.parametrize("target, text", [(OwnerTextTarget.RULES, RULES_TEXT), (OwnerTextTarget.BRIEF, BRIEF)],
                         ids=["rules", "brief"])
async def test_a_save_mid_generation_leaves_the_block_and_its_stamp_byte_identical(world, target, text):
    before = await world.prompts.load(U, SLUG)
    assert await _save(world, target, text) is SaveOutcome.SAVED
    after = await world.prompts.load(U, SLUG)
    assert (after.block, after.stamp, after.generation) == (before.block, before.stamp, before.generation)
    # Another process (its own block cache) holds the same stamp, so its candidate has the prefix's key.
    fresh = await ProjectPromptService(world.store, world.ws, nonce_key=b"k" * 32).load(U, SLUG)
    assert fresh.stamp == before.stamp
    assert text.split("\n")[0] not in after.block


async def test_a_brief_save_writes_the_live_file_and_leaves_the_generations_snapshot_and_revision(world):
    assert await _save(world, OwnerTextTarget.BRIEF, BRIEF) is SaveOutcome.SAVED
    assert section_text(world.live(STATE), "Brief") == BRIEF
    assert await world.store.get_state_snapshot(U, SLUG) == GOAL_STATE
    assert (await world.store.get_project(U, SLUG)).session.snapshot_revision == 0


async def test_a_brief_saved_while_a_fold_is_pending_is_saved_like_any_other(world):
    assert await world.store.save_pending_fold(U, SLUG, PendingFold(
        fold_id="fold-a", generation=0, active_from_seq=1, kept_seqs=[], output={}, stored_at=T0)) is not None
    assert await _save(world, OwnerTextTarget.BRIEF, BRIEF) is SaveOutcome.SAVED
    assert section_text(world.live(STATE), "Brief") == BRIEF
    assert await world.store.get_state_snapshot(U, SLUG) == GOAL_STATE


async def test_the_next_generations_block_renders_the_saved_rules_and_brief(world):
    first = await world.prompts.load(U, SLUG)
    await _save(world, OwnerTextTarget.RULES, RULES_TEXT)
    await _save(world, OwnerTextTarget.BRIEF, BRIEF)
    await _cut_from_the_live_state(world)
    nxt = await world.prompts.load(U, SLUG)
    assert nxt.generation == first.generation + 1 and nxt.stamp != first.stamp
    assert all(line in nxt.block for line in RULES_TEXT.split("\n"))
    assert all(line in nxt.block for line in BRIEF.split("\n"))
    assert "Purpose: -" not in nxt.block
