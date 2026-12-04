"""`ProjectTextService` (decision project_owner_texts_by_draft.md): the drafts of a project's Brief and rules.md and the
owner's save of them (through `ProjectDraftService`, which dispatches by kind as production wires it), in the world of `tests/support/project_text_world.py`. Assertions are on what ends up stored
(workspace versions, the snapshot, the drafts) and on what the next project block holds (`ProjectPromptService`)."""
import pytest

from src.domain.exceptions import ProjectDraftRefused, ProjectDraftRejected
from src.domain.project import PendingFold, SessionCut
from src.domain.project_catalogue import section_text
from src.domain.project_fold import check_state
from src.domain.project_draft import DraftOrigin, ProjectDraftKind, SaveOutcome, SaveRefusal
from src.domain.project_owner_text import OwnerTextTarget, text_digest
from src.services.project_text_service import OWNER_TEXT_ORIGIN
from tests.support.project_text_world import (
    BRIEF, GOAL_STATE, INJECTION, PACKAGES, RULES, SLUG, STATE, T0, U, World,
)

START_BRIEF = section_text(GOAL_STATE, "Brief")    # the Goal Brief as the shipped skeleton starts it


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.create()
    return w


# ------------------------------------------------------------------------------------------------ drafts

async def test_a_brief_draft_is_stored_against_the_digest_of_the_current_brief(world):
    result = await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, BRIEF, "You set the purpose today.",
                                     origin=DraftOrigin.MODEL)
    assert result.code == "ab12"
    current = START_BRIEF
    assert (result.draft.payload.base, result.draft.payload.heading, result.draft.generation) == (text_digest(current), "Brief", 0)
    stored = world.stored_drafts()[f"{U}:ab12"]
    assert (stored["kind"], stored["payload"]["text"], stored["origin"], stored["slug"]) == ("brief", BRIEF, "model", SLUG)
    assert world.live(STATE) == GOAL_STATE                     # a draft writes nothing


async def test_an_area_names_its_brief_standard(kit_db):
    world = World(kit_db, project_type="area")
    await world.create()
    assert world.texts.brief_heading("area") == "Standard" and world.texts.brief_heading("goal") == "Brief"
    assert world.texts.brief_heading("no-such-type") == "Brief"
    result = await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, "Standard to keep: weekly watering.",
                                     "You said so.", origin=DraftOrigin.FOLD, fold_id="fold-a")
    assert (result.draft.payload.heading, result.draft.fold_id) == ("Standard", "fold-a")


async def test_a_rules_draft_is_stored_against_the_rules_generation(world):
    first = await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "Answer in short lines.", "You asked.",
                                    origin=DraftOrigin.MODEL)
    assert first.draft.payload.base == "0"                             # no rules.md yet
    world.ws.seed(U, RULES, "Answer in short lines.")
    generation = world.ws.versions_of(U, RULES)[-1].generation
    second = await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "Answer in full sentences.", "You asked.",
                                     origin=DraftOrigin.MODEL)
    assert second.draft.payload.base == str(generation)


@pytest.mark.parametrize("target,text,reason,expected", [
    (OwnerTextTarget.BRIEF, "Purpose: x\n## Focus\ny", "r", "starts with '## '"),
    (OwnerTextTarget.RULES, "x" * 8001, "r", "over the cap of 8000"),
    (OwnerTextTarget.BRIEF, START_BRIEF, "r", "the same as the current"),
    (OwnerTextTarget.BRIEF, "Purpose: plan.\n# passport", "r", "would break state.md"),
    (OwnerTextTarget.BRIEF, INJECTION, "r", "text was flagged by the security check"),
    (OwnerTextTarget.RULES, "Answer briefly.", INJECTION, "reason was flagged by the security check"),
])
async def test_a_draft_that_fails_a_check_is_refused_and_nothing_is_stored(world, target, text, reason, expected):
    with pytest.raises(ProjectDraftRejected, match=expected):
        await world.texts.draft(U, SLUG, target, text, reason, origin=DraftOrigin.MODEL)
    assert world.stored_drafts() == {}


async def test_a_draft_of_a_missing_project_or_a_state_without_its_brief_is_refused(world):
    with pytest.raises(ProjectDraftRejected, match="there is no project"):
        await world.texts.draft(U, "other", OwnerTextTarget.RULES, "x", "y", origin=DraftOrigin.MODEL)
    world.ws.seed(U, STATE, GOAL_STATE.replace("## Brief\n", "Brief\n"))
    with pytest.raises(ProjectDraftRejected, match="no section '## Brief'"):
        await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, BRIEF, "y", origin=DraftOrigin.MODEL)


async def test_a_code_already_taken_is_drawn_again_and_five_taken_codes_fail(world):
    world.codes = ["ab12", "ab12", "cd34"]
    await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)
    second = await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "Two.", "y", origin=DraftOrigin.MODEL)
    assert second.code == "cd34"
    world.codes = ["ab12"] * 5
    with pytest.raises(RuntimeError):
        await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "Three.", "y", origin=DraftOrigin.MODEL)


# ------------------------------------------------------------------------------------------------ saves

async def _next_generation(world) -> str:
    """The fold's cut as `ProjectFoldTask._cut` makes it (the next snapshot is the live `state.md`), then the block of
    the generation it starts."""
    generation = (await world.store.get_project(U, SLUG)).session.generation
    fold_id = f"fold-{generation}"
    assert await world.store.save_pending_fold(U, SLUG, PendingFold(
        fold_id=fold_id, generation=generation, active_from_seq=1, kept_seqs=[], output={}, stored_at=T0)) is not None
    assert await world.store.commit_cut(U, SLUG, SessionCut(
        fold_id=fold_id, expected_generation=generation, active_from_seq=1, kept_seqs=[],
        state_snapshot=world.live(STATE)))
    return (await world.prompts.load(U, SLUG)).block


async def test_a_saved_rules_draft_writes_rules_md_and_the_next_generations_block_carries_it(world):
    before = await world.prompts.load(U, SLUG)
    assert "Answer in short lines." not in before.block
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "Answer in short lines.", "You asked.",
                                    origin=DraftOrigin.MODEL)).code
    result = await world.saves.save(U, code)
    assert result.outcome is SaveOutcome.SAVED and result.draft.kind is ProjectDraftKind.RULES
    assert world.live(RULES) == "Answer in short lines."
    assert world.ws.versions_of(U, RULES)[-1].origin == OWNER_TEXT_ORIGIN
    assert world.stored_drafts() == {}
    assert (await world.prompts.load(U, SLUG)).block is before.block     # the running session's block holds
    assert "Answer in short lines." in await _next_generation(world)


async def test_a_saved_brief_replaces_only_that_section_and_the_next_generations_block_carries_it(world):
    before = await world.prompts.load(U, SLUG)
    assert "Purpose: plan the community garden." not in before.block
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, BRIEF, "You set the purpose.",
                                    origin=DraftOrigin.MODEL)).code
    result = await world.saves.save(U, code)
    assert result.outcome is SaveOutcome.SAVED
    expected = GOAL_STATE.replace(START_BRIEF + "\n", BRIEF + "\n")
    assert world.live(STATE) == expected
    assert await world.store.get_state_snapshot(U, SLUG) == GOAL_STATE          # the generation's snapshot holds
    assert (await world.store.get_project(U, SLUG)).session.snapshot_revision == 0
    assert (await world.prompts.load(U, SLUG)).block is before.block
    assert world.stored_drafts() == {}
    block = await _next_generation(world)                   # the block indents the snapshot's lines
    assert await world.store.get_state_snapshot(U, SLUG) == expected
    assert all(line in block for line in BRIEF.split("\n")) and "Purpose: -" not in block


# A Brief in the owner's response language, each field on its own line, several items listed under a field and a blank
# line between two fields: the draft file, the saved section and the next block keep it byte for byte.
LISTED_BRIEF = ("Purpose: спільний город на подвір'ї\n"
                "Done when:\n- план грядок погоджено\n- перший посів зроблено до травня\n"
                "Starting point: -\n\n"
                "Resources:\n- насіння з минулого року\n- дві лопати\n"
                "Out of scope: сарай\nConstraints: -")


async def test_a_listed_multi_line_brief_survives_the_draft_the_save_and_the_next_generations_block_unchanged(world):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, LISTED_BRIEF, "Пропозиції: Resources.",
                                    origin=DraftOrigin.MODEL)).code
    assert world.stored_drafts()[f"{U}:{code}"]["payload"]["text"] == LISTED_BRIEF      # what the file shows
    assert (await world.saves.save(U, code)).outcome is SaveOutcome.SAVED
    state = world.live(STATE)
    assert section_text(state, "Brief") == LISTED_BRIEF
    assert state == GOAL_STATE.replace(START_BRIEF + "\n", LISTED_BRIEF + "\n")
    assert check_state(state, PACKAGES.compose(SLUG, "goal", [])) == []
    block = await _next_generation(world)                   # the block indents the snapshot's lines
    assert section_text(await world.store.get_state_snapshot(U, SLUG), "Brief") == LISTED_BRIEF
    assert all(line in block for line in LISTED_BRIEF.split("\n") if line)


async def test_a_brief_save_retries_once_when_another_writer_lands_between_its_read_and_its_write(world):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, BRIEF, "y", origin=DraftOrigin.MODEL)).code
    focus = GOAL_STATE.replace("## Focus\nNot set yet.", "## Focus\nTopic alpha.")
    real_read = world.ws.read
    calls = []

    async def read_then_fold_writes(user_id, path, *args, **kwargs):
        blob = await real_read(user_id, path, *args, **kwargs)
        if path == STATE and not calls:
            calls.append(1)
            world.ws.seed(U, STATE, focus, origin="background:project_fold")    # the fold's write lands
        return blob

    world.ws.read = read_then_fold_writes
    assert (await world.saves.save(U, code)).outcome is SaveOutcome.SAVED
    assert world.live(STATE) == focus.replace(START_BRIEF + "\n", BRIEF + "\n")


async def test_a_brief_save_that_keeps_meeting_another_writer_is_unavailable_and_keeps_the_draft(world):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, BRIEF, "y", origin=DraftOrigin.MODEL)).code
    real_read = world.ws.read

    async def always_overtaken(user_id, path, *args, **kwargs):
        blob = await real_read(user_id, path, *args, **kwargs)
        if path == STATE:
            world.ws.seed(U, STATE, blob.data.decode() + "\n", origin="background:project_fold")
        return blob

    world.ws.read = always_overtaken
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, code)
    assert refused.value.reason is SaveRefusal.UNAVAILABLE
    assert f"{U}:{code}" in world.stored_drafts()


async def test_a_draft_whose_target_changed_since_is_stale_and_writes_nothing(world):
    rules = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code
    brief = (await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, BRIEF, "y", origin=DraftOrigin.MODEL)).code
    other = (await world.texts.draft(U, SLUG, OwnerTextTarget.BRIEF, "Purpose: a newer one.", "y",
                                     origin=DraftOrigin.FOLD)).code
    world.ws.seed(U, RULES, "Written meanwhile.")
    assert (await world.saves.save(U, other)).outcome is SaveOutcome.SAVED   # the newer draft is saved first
    state_after = world.live(STATE)
    for code in (rules, brief):
        with pytest.raises(ProjectDraftRefused) as refused:
            await world.saves.save(U, code)
        assert refused.value.reason is SaveRefusal.STALE and refused.value.draft is not None
    assert world.live(RULES) == "Written meanwhile." and world.live(STATE) == state_after


async def test_a_rules_write_that_meets_another_generation_is_stale(world):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code
    real_list = world.ws.list

    async def list_after_a_write(user_id, prefix, *args, **kwargs):
        entries = await real_list(user_id, prefix, *args, **kwargs)
        if prefix == "" and world.live(RULES) is None:
            world.ws.seed(U, RULES, "Written meanwhile.")      # lands between the generation read and the write
        return entries

    world.ws.list = list_after_a_write
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, code)
    assert refused.value.reason is SaveRefusal.STALE
    assert world.live(RULES) == "Written meanwhile."


async def test_a_save_without_a_draft_or_by_another_user_is_not_found(world):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code
    for user, wanted in (("u2", code), (U, "zz99")):
        with pytest.raises(ProjectDraftRefused) as refused:
            await world.saves.save(user, wanted)
        assert refused.value.reason is SaveRefusal.NOT_FOUND and refused.value.draft is None
    assert world.live(RULES) is None


async def test_a_save_for_an_unbound_or_missing_project_is_refused(world):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code
    await world.store.set_bound_channel(U, SLUG, None)
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, code)
    assert refused.value.reason is SaveRefusal.NO_PROJECT and refused.value.draft.slug == SLUG
    assert world.live(RULES) is None and f"{U}:{code}" in world.stored_drafts()


async def test_a_draft_flagged_at_the_save_is_rejected_and_writes_nothing(world):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code
    stored = world.stored_drafts()[f"{U}:{code}"]
    world.stored_drafts()[f"{U}:{code}"] = {**stored, "payload": {**stored["payload"], "text": INJECTION}}
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, code)
    assert refused.value.reason is SaveRefusal.REJECTED
    assert world.live(RULES) is None


async def test_a_failed_draft_delete_after_the_save_is_logged_and_the_save_stands(world, caplog):
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code

    async def broken_delete(user_id, code):
        raise RuntimeError("backend down")

    world.drafts.delete_draft = broken_delete
    assert (await world.saves.save(U, code)).outcome is SaveOutcome.SAVED
    assert world.live(RULES) == "One." and "not deleted after the save" in caplog.text


# ------------------------------------------------------------------------------------------------ the one save


async def test_a_kind_with_no_applier_is_refused_as_unavailable_and_the_draft_stays(world, caplog):
    from src.services.project_draft_service import ProjectDraftService
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code
    only_brief = ProjectDraftService(world.drafts, {ProjectDraftKind.BRIEF: world.texts})
    with pytest.raises(ProjectDraftRefused) as refused:
        await only_brief.save(U, code)
    assert refused.value.reason is SaveRefusal.UNAVAILABLE and refused.value.draft.kind is ProjectDraftKind.RULES
    assert world.live(RULES) is None and f"{U}:{code}" in world.stored_drafts()
    assert "which no applier serves" in caplog.text


async def test_a_save_for_a_closed_project_is_refused_and_writes_nothing(world):
    from src.domain.project import ProjectArchive
    code = (await world.texts.draft(U, SLUG, OwnerTextTarget.RULES, "One.", "y", origin=DraftOrigin.MODEL)).code
    await world.store.archive_project(U, SLUG, ProjectArchive(outcome="reached", archived_at=T0))
    assert (await world.store.get_project(U, SLUG)).bound_channel is not None     # still bound: the close refuses
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, code)
    assert refused.value.reason is SaveRefusal.NO_PROJECT
    assert world.live(RULES) is None
