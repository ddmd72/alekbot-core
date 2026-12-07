"""ProjectStructureService (cards SP7): the proposals that open, restructure and close subprojects and the owner's save of
them, in the world of `tests/support/project_structure_world.py` over the Area "Home at 12 Oak Street" with its goals,
the Garden shed (S1) and the Kitchen garden (S2). Assertions are on what is stored."""
import pytest

from src.domain.exceptions import ProjectDraftRefused, ProjectDraftRejected
from src.domain.project_draft import ProjectDraftKind, SaveRefusal
from src.domain.project_draft_event import DraftEventResult, draft_event
from src.domain.project_fold import item_lines
from src.domain.project_proposal import StructurePayload
from src.domain.subproject import StructureEventKind
from src.domain.ui_messages import UIMessage as M
from tests.support.project_management_world import P1, PACKAGES, U, ManagementWorld
from tests.support.project_structure_world import PLACE, S1_FILE, SHED, STATE, Oak


@pytest.fixture
async def oak(kit_db):
    return await Oak(await ManagementWorld(kit_db).start()).start()


async def test_a_proposal_is_stored_with_its_id_its_stay_and_the_digest(oak):
    stored = await oak.propose(moves=[{"item": "T3", "to": "new"}, {"item": "RC1", "to": "new"}])
    payload = stored.draft.payload
    assert isinstance(payload, StructurePayload) and stored.draft.kind is ProjectDraftKind.SUBPROJECT
    assert [(o.id, o.title, o.template, o.mode) for o in payload.opens] == [("S1", "Garden shed", "goal",
                                                                             "goal-dispatcher")]
    assert [(m.item, m.target, m.target_heading, m.new_item) for m in payload.moves] == [("T3", "S1", "Notes", "N1")]
    assert [(s.item, s.source) for s in payload.stays] == [("RC1", "")]
    assert "goal has no place for recurring checks" in payload.stays[0].reason
    assert payload.children_digest and payload.channel_id == P1


@pytest.mark.parametrize("purpose, said", [
    ("x" * 151, "151 characters, over the cap of 150"), ("one\ntwo", "line break"), ("  ", "empty")])
async def test_a_purpose_that_is_not_one_short_line_is_refused_naming_the_cap(oak, purpose, said):
    with pytest.raises(ProjectDraftRejected, match=said):
        await oak.propose(description=purpose)
    with pytest.raises(ProjectDraftRejected, match=said):
        await oak.service.propose_restructure(U, PLACE, opens=[{
            "key": "a", "title": "Garden shed", "description": purpose, "type": "goal", "mode": "goal-dispatcher",
            "mode_reason": "Clear.", "brief": "Purpose: a shed."}], closes=[], moves=[], reason="Split it.")
    assert oak.world.stored_drafts() == {}


async def test_a_sixth_open_subproject_is_refused(oak):
    opens = [{"key": f"k{i}", "title": f"Part {chr(97 + i)}", "description": "A part", "type": "goal",
              "mode": "goal-dispatcher", "mode_reason": "Clear.", "brief": "Purpose: a part."} for i in range(6)]
    with pytest.raises(ProjectDraftRejected, match="6 subprojects would be open, over the cap of 5"):
        await oak.service.propose_restructure(U, PLACE, opens=opens, closes=[], moves=[], reason="Split it all.")


async def test_a_refused_move_refuses_the_proposal_listing_each(oak):
    with pytest.raises(ProjectDraftRejected) as refused:
        await oak.propose(moves=[{"item": "T99", "to": "new"}, {"item": "OQ9", "to": "new"}])
    assert "- T99 leads no line" in str(refused.value) and "- OQ9 leads no line" in str(refused.value)
    with pytest.raises(ProjectDraftRejected, match="'S9' names no place"):
        await oak.propose(moves=[{"item": "T3", "to": "S9"}])


async def test_a_proposal_outside_the_projects_channel_is_refused(oak):
    from tests.support.project_management_world import primary
    with pytest.raises(ProjectDraftRejected, match="only in that project's own channel"):
        await oak.service.propose_subproject(U, primary(), **SHED)


async def test_the_save_writes_the_file_then_the_record_then_the_source(oak):
    stored = await oak.propose(moves=[{"item": "T3", "to": "new"}, {"item": "RC1", "to": "new"}])
    saved = await oak.press(stored)
    assert saved.reply.messages() == (M.PROJECT_STRUCTURE_SAVED,)
    assert "S1 · Garden shed — goal, goal-dispatcher" in saved.reply.lines[0][1]["tree"]
    child = oak.world.ws.live_text(U, S1_FILE)
    assert "Purpose: a dry shed." in child
    assert item_lines(child, PACKAGES.compose_child("oak-street-s1", "goal"), "Notes") == [
        ("N1", "N1 · garden shed · topics/garden-shed.md")]
    assert oak.topics() == ["T4"]
    record = await oak.record()
    [child_entry] = record.subprojects
    assert (child_entry.id, child_entry.mode, child_entry.proposal) == ("S1", "goal-dispatcher", stored.code)
    assert [(e.kind, e.subproject, e.item) for e in record.structure] == [
        (StructureEventKind.OPENED, "S1", None), (StructureEventKind.MOVED, "S1", "T3")]
    assert record.structure[1].new_item == "N1" and record.structure[1].source == ""
    assert "RC1" in oak.world.ws.live_text(U, STATE)       # the item with no home stays


async def test_a_crash_after_the_record_is_finished_by_a_repeated_press_without_a_second_event(oak, monkeypatch):
    stored = await oak.propose(moves=[{"item": "T3", "to": "new"}])
    real = oak.service._workspace.replace_background
    state = {"fail": True}

    async def crashing(user_id, path, *args, **kwargs):
        if path == STATE and state["fail"]:
            raise RuntimeError("the machine went away")
        return await real(user_id, path, *args, **kwargs)

    monkeypatch.setattr(oak.service._workspace, "replace_background", crashing)
    with pytest.raises(RuntimeError):
        await oak.press(stored)
    assert len((await oak.record()).structure) == 2 and "T3" in oak.topics()      # record done, source not edited
    state["fail"] = False
    await oak.press(stored)
    assert oak.topics() == ["T4"]
    record = await oak.record()
    assert len(record.structure) == 2 and len(record.subprojects) == 1


async def test_an_item_edited_since_the_proposal_refuses_the_save(oak):
    stored = await oak.propose(moves=[{"item": "T3", "to": "new"}])
    text = oak.world.ws.live_text(U, STATE).replace("garden shed · topics/garden-shed.md", "shed · topics/shed.md")
    oak.world.ws.seed(U, STATE, text)
    with pytest.raises(ProjectDraftRefused) as refused:
        await oak.press(stored)
    assert refused.value.reason is SaveRefusal.STALE
    assert refused.value.reply.messages() == (M.PROJECT_PROPOSAL_CHANGED,)
    assert (await oak.record()).subprojects == [] and oak.world.ws.live_text(U, S1_FILE) is None


async def test_a_pending_fold_keeps_the_button_when_items_move(oak):
    stored = await oak.propose(moves=[{"item": "T3", "to": "new"}])
    record = await oak.record()
    oak.world.db.collection("eval_projects").docs[record.record_id]["pending_fold_id"] = "f1"
    with pytest.raises(ProjectDraftRefused) as refused:
        await oak.press(stored)
    assert refused.value.reason is SaveRefusal.UNAVAILABLE
    assert refused.value.reply.messages() == (M.PROJECT_CHANGE_FOLD_PENDING,)
    assert oak.world.ws.live_text(U, S1_FILE) is None and "T3" in oak.topics()
    assert await oak.world.drafts.get_draft(U, stored.code) is not None


async def test_a_second_proposal_makes_the_first_stale(oak):
    first = await oak.propose()
    await oak.propose(title="Shed", aliases=[], description="A different purpose")
    with pytest.raises(ProjectDraftRefused) as refused:
        await oak.press(first)
    assert refused.value.reason is SaveRefusal.STALE


async def test_a_restructure_opens_closes_with_a_summary_and_replaces_a_part(oak):
    await oak.press(await oak.propose())
    summary = dict(done="The frame stands.", result="A shed with a roof.", ending="Given up for a cheaper kit.")
    stored = await oak.service.propose_restructure(U, PLACE, opens=[{
        "key": "kit", "title": "Shed kit", "description": "A bought shed kit", "type": "goal",
        "mode": "goal-engineer", "mode_reason": "The way is not known.", "brief": "Purpose: a kit shed.",
        "replaces": "S1"}], closes=[{"subproject": "S1", "outcome": "dropped", **summary}],
        moves=[{"item": "T4", "to": "kit"}], reason="A kit is cheaper.")
    [close] = stored.draft.payload.closes
    assert close.outcome == "replaced" and close.summary.ending == "Given up for a cheaper kit."
    await oak.press(stored)
    record = await oak.record()
    s1, s2 = record.subprojects
    assert s1.closed.outcome == "replaced" and s2.id == "S2" and s2.replaces == "S1" and s2.is_open
    assert [e.kind for e in record.structure[-3:]] == [StructureEventKind.OPENED, StructureEventKind.MOVED,
                                                       StructureEventKind.CLOSED]
    assert "T4" not in oak.topics()


async def test_the_close_of_a_part_needs_an_outcome_of_its_type_and_a_whole_summary(oak):
    await oak.press(await oak.propose())
    args = dict(subproject="S1", outcome="reached", summary=dict(done="Built.", result="A shed.", ending="Done."),
                reason="It stands.")
    with pytest.raises(ProjectDraftRejected, match="outcome 'finished' does not close a goal"):
        await oak.service.propose_close_subproject(U, PLACE, **{**args, "outcome": "finished"})
    with pytest.raises(ProjectDraftRejected, match="not an open subproject"):
        await oak.service.propose_close_subproject(U, PLACE, **{**args, "subproject": "S7"})
    with pytest.raises(ProjectDraftRejected, match="summary field is empty"):
        await oak.service.propose_close_subproject(U, PLACE, **{**args, "summary": {**args["summary"], "done": " "}})
    stored = await oak.service.propose_close_subproject(U, PLACE, **args)
    await oak.press(stored)
    [child] = (await oak.record()).subprojects
    assert child.closed.outcome == "reached" and child.closed.summary.result == "A shed." and not child.is_open


async def test_the_event_of_a_done_save_carries_the_tree_note(oak):
    stored = await oak.propose(moves=[{"item": "T3", "to": "new"}, {"item": "RC1", "to": "new"}])
    saved = await oak.press(stored)
    event = draft_event(saved.draft, stored.code, DraftEventResult.DONE, saved.outcome.value, "", PACKAGES)
    note = event.structure_note
    assert "Opened S1 · Garden shed (goal, goal-dispatcher): A dry garden shed, felt 10 m2" in note
    assert f"Its state file is {S1_FILE}." in note
    assert "Moved T3 from the project to S1 as N1." in note
    assert "RC1 stays in the project: a goal has no place for recurring checks" in note
    assert "the tree in force" in event.frame()
