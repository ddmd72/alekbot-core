"""The changes of a subproject and what shows it (cards SP8), over the Area "Home at 12 Oak Street" with its goals, the
Garden shed (S1), the Kitchen garden (S2) and the closed Fence (S3), in the world of
`tests/support/project_structure_world.py`: names that may not clash, a part's mode and names, the close of the project
with its parts, `get_project`'s views, the board, and `$project`'s status, mode and subprojects commands. Assertions
are on what is stored and what the owner or the model is told."""
import pytest

from src.domain.exceptions import InboxSendRefused, ProjectDraftRejected
from src.domain.project_command import parse_project_command
from src.domain.project_inbox_sending import inbox_sender
from src.domain.project_proposal import ProjectPlaceKind
from src.domain.subproject import StructureEventKind, subproject_state_path
from src.domain.ui_messages import UIMessage as M
from tests.support.project_management_world import DM, P1, P2, U, ManagementWorld, primary, unbound
from tests.support.project_structure_world import PLACE, SHED, Oak, three_parts

SLUG = "oak-street"


@pytest.fixture
async def oak(kit_db):
    return await Oak(await ManagementWorld(kit_db).start()).start()


@pytest.fixture
async def family(oak):
    await three_parts(oak)
    return oak


class _Events:
    """The recorder of the turns a `$project` command queues."""

    def __init__(self) -> None:
        self.modes = []

    async def module_added(self, *args, **kwargs):
        raise AssertionError("no module is added here")

    async def mode_set(self, user_id, code, slug, channel, mode, previous, command, reply, subproject=""):
        self.modes.append((slug, channel, mode, previous, command, subproject))


async def run(oak: Oak, command: str, channel: str = P1, channel_type: str = "channel"):
    return await oak.world.commands.run(U, "slack", channel, channel_type, parse_project_command(command))


# ------------------------------------------------------------------------------------------------ names

async def test_a_part_may_not_take_a_name_of_another_project_of_the_project_or_of_a_sibling(family):
    await family.world.existing("herb-bed")
    await family.world.store.set_names(U, "herb-bed", "Herb bed", ["herbs"], expected_title=None, expected_aliases=[])
    for title, aliases, said in (("Herb bed", [], "already a name of project herb-bed"),
                                 ("Home at 12 Oak Street", [], "already a name of the project itself"),
                                 ("Garden shed", [], "already a name of subproject S1"),
                                 ("Fence", [], "already a name of subproject S3"),
                                 ("A new part", ["herbs"], "already a name of project herb-bed"),
                                 ("A new part", ["Kitchen garden"], "already a name of subproject S2")):
        with pytest.raises(ProjectDraftRejected, match=said):
            await family.propose(title=title, aliases=aliases)


async def test_two_parts_of_one_proposal_may_not_share_a_name_and_a_replacing_part_may_keep_its_predecessors(family):
    opens = [{"key": k, "title": "Orchard", "description": "Trees", "type": "goal", "mode": "goal-dispatcher",
              "mode_reason": "Clear.", "brief": "Purpose: trees."} for k in ("a", "b")]
    with pytest.raises(ProjectDraftRejected, match="a name of two subprojects of this proposal"):
        await family.service.propose_restructure(U, PLACE, opens=opens, closes=[], moves=[], reason="Two parts.")
    kit = {**opens[0], "title": "Garden shed", "replaces": "S1"}
    stored = await family.service.propose_restructure(
        U, PLACE, opens=[kit], moves=[], reason="A kit.", closes=[{
            "subproject": "S1", "outcome": "dropped", "done": "Frame.", "result": "Nothing.", "ending": "Replaced."}])
    assert stored.draft.payload.closes[0].outcome == "replaced"


async def test_a_part_is_renamed_only_in_its_projects_channel_by_names_nothing_else_has(family):
    manager = family.world.service
    with pytest.raises(ProjectDraftRejected, match="already a name of subproject S2"):
        await manager.propose_rename(U, PLACE, title="Kitchen garden", aliases=[], reason="Same name.",
                                     subproject="S1")
    with pytest.raises(ProjectDraftRejected, match="no open subproject 'S3'"):
        await manager.propose_rename(U, PLACE, title="Fence two", aliases=[], reason="Closed.", subproject="S3")
    with pytest.raises(ProjectDraftRejected, match="only in that project's own channel"):
        await manager.propose_rename(U, primary(), title="Tool shed", aliases=[], reason="Elsewhere.",
                                     subproject="S1")
    stored = await manager.propose_rename(U, PLACE, title="Tool shed", aliases=["shed"], reason="He says so.",
                                          subproject="S1", description="A dry tool shed")
    saved = await family.manage.save(U, stored.code)
    assert saved.reply.messages()[0] is M.PROJECT_SUBPROJECT_RENAMED
    child = (await family.record()).subproject("S1")
    assert (child.title, child.aliases, child.description) == ("Tool shed", ["shed"], "A dry tool shed")
    assert [e.kind for e in (await family.record()).structure][-1] is StructureEventKind.RENAMED
    event = (await family.record()).structure[-1]
    assert (event.subproject, event.previous, event.value) == ("S1", "Garden shed", "Tool shed")


async def test_a_purpose_over_the_cap_is_refused_on_a_rename_too(family):
    with pytest.raises(ProjectDraftRejected, match="purpose is 151 characters, over the cap of 150"):
        await family.world.service.propose_rename(U, PLACE, title="Tool shed", aliases=None, reason="Long.",
                                                  subproject="S1", description="x" * 151)


# ------------------------------------------------------------------------------------------------ a part's mode

async def test_a_parts_mode_is_proposed_in_its_type_and_saved_as_one_event(family):
    manager = family.world.service
    before = await family.record()
    with pytest.raises(ProjectDraftRejected, match="area-topic is a mode of an area, not of a goal"):
        await manager.propose_mode(U, PLACE, mode="area-topic", reason="Wrong type.", subproject="S1")
    with pytest.raises(ProjectDraftRejected, match="already runs in mode goal-dispatcher"):
        await manager.propose_mode(U, PLACE, mode="goal-dispatcher", reason="Same.", subproject="S1")
    stored = await manager.propose_mode(U, PLACE, mode="goal-engineer", reason="The way is not known.",
                                        subproject="S1")
    saved = await family.manage.save(U, stored.code)
    assert saved.reply.messages() == (M.PROJECT_SUBPROJECT_MODE_SET,)
    record = await family.record()
    assert [m.mode for m in record.subproject("S1").modes] == ["goal-dispatcher", "goal-engineer"]
    assert len(record.structure) == len(before.structure) + 1
    event = record.structure[-1]
    assert (event.kind, event.subproject, event.value, event.previous, event.proposal) == (
        StructureEventKind.MODE, "S1", "goal-engineer", "goal-dispatcher", stored.code)
    assert record.mode == before.mode and [m.mode for m in record.subproject("S2").modes] == ["goal-shaping"]


async def test_a_parts_mode_that_changed_since_the_proposal_refuses_the_save(family):
    stored = await family.world.service.propose_mode(U, PLACE, mode="goal-engineer", reason="Now.", subproject="S1")
    other = await run(family, "project mode s1 goal-mapping")
    assert other.messages() == (M.PROJECT_SUBPROJECT_MODE_SET,)
    with pytest.raises(Exception) as refused:
        await family.manage.save(U, stored.code)
    assert refused.value.reply.messages() == (M.PROJECT_PROPOSAL_CHANGED,)


# ------------------------------------------------------------------------------------------------ the close of the project

def _closes(*ids):
    return [{"subproject": i, "outcome": "reached", "done": f"{i} done.", "result": f"{i} result.",
             "ending": f"{i} ended."} for i in ids]


async def test_the_close_of_a_project_names_the_open_parts_it_leaves_out(family):
    manager = family.world.service
    with pytest.raises(ProjectDraftRejected, match="subproject_closes lacks S1, S2"):
        await manager.propose_close(U, PLACE, outcome="closed", reason="He is done.")
    with pytest.raises(ProjectDraftRejected, match="subproject_closes lacks S2"):
        await manager.propose_close(U, PLACE, outcome="closed", reason="He is done.", subproject_closes=_closes("S1"))
    with pytest.raises(ProjectDraftRejected, match="not an open subproject"):
        await manager.propose_close(U, PLACE, outcome="closed", reason="He is done.",
                                    subproject_closes=_closes("S1", "S2", "S3"))
    with pytest.raises(ProjectDraftRejected, match="does not close a goal"):
        await manager.propose_close(U, PLACE, outcome="closed", reason="He is done.", subproject_closes=[
            {**_closes("S1")[0], "outcome": "closed"}, *_closes("S2")])


async def test_one_press_closes_every_part_with_its_summary_and_then_the_project_and_a_repress_changes_nothing(family):
    manager = family.world.service
    stored = await manager.propose_close(U, primary(), outcome="closed", reason="He is done.",
                                         slug="Home at 12 Oak Street", subproject_closes=_closes("S1", "S2"))
    draft = await family.world.drafts.get_draft(U, stored.code)
    reply = await manager.apply(draft, stored.code)
    record = await family.record()
    assert record.archived is not None and record.archived.outcome == "closed"
    s1, s2 = record.subproject("S1"), record.subproject("S2")
    assert (s1.closed.outcome, s1.closed.summary.done, s2.closed.summary.ending) == ("reached", "S1 done.", "S2 ended.")
    assert (s1.closed.proposal, s2.closed.proposal) == (stored.code, stored.code)
    closed_events = [e for e in record.structure if e.kind is StructureEventKind.CLOSED and e.proposal == stored.code]
    assert [e.subproject for e in closed_events] == ["S1", "S2"]
    again = await manager.apply(draft, stored.code)
    assert len((await family.record()).structure) == len(record.structure)
    assert again.messages() == reply.messages()          # done again, and nothing more is written


# ------------------------------------------------------------------------------------------------ what get_project shows

async def test_get_project_shows_the_open_parts_as_an_index_and_a_part_or_the_closed_ones_on_request(family):
    service = family.world.service
    view = await service.project_view(U, PLACE, None)
    assert "Subprojects (open):" in view
    assert "S1 Garden shed — goal, goal-dispatcher — A dry garden shed, felt 10 m2" in view
    assert "S2 Kitchen garden — goal, goal-shaping — Raised beds by the south fence" in view
    assert "Fence" not in view and "Milestones" not in view
    assert "get_project with the part's `subproject`" in view
    one = await service.project_view(U, PLACE, None, subproject="s1")
    assert one.startswith("Subproject S1 of project") and "Mode history: goal-dispatcher since" in one
    # The press writes the record only (owner decision 2026-12-07): before a fold, S1 is read from its opening.
    assert "S1 was opened since the last fold" in one and "Brief (as it was opened):\nPurpose: a dry shed." in one
    # As the next fold leaves it: S1's file started from its type's skeleton and the Brief it was opened with.
    from src.domain.subproject_moves import child_skeleton
    from tests.support.project_management_world import PACKAGES
    family.world.ws.seed(U, subproject_state_path(SLUG, "S1"), child_skeleton(
        PACKAGES.type_package("goal").skeleton["state.md"], PACKAGES.compose_child(f"{SLUG}-s1", "goal"),
        SHED["brief"]))
    one = await service.project_view(U, PLACE, None, subproject="s1")
    assert "Milestones (S1's state file as it stands now" in one and "Purpose: a dry shed." in one
    assert "was opened since the last fold" not in one
    by_name = await service.project_view(U, primary(), "garden shed")
    assert by_name.startswith("Subproject S1 of project")
    closed = await service.project_view(U, PLACE, None, subproject="S3")
    assert "Closed on 2026-12-08 as reached. Done: The posts are set. Came of it: A fence on the north side. " \
           "Ended: Finished in autumn." in closed
    assert subproject_state_path(SLUG, "S3").lower() in closed
    listed = await service.project_view(U, PLACE, None, closed_subprojects=True)
    assert "## S3 · Fence · goal, goal-dispatcher · closed 2026-12-08 as reached" in listed
    assert "Done: The posts are set." in listed and "S1 Garden shed — goal" in listed
    assert "no open subproject" not in listed
    missing = await service.project_view(U, PLACE, None, subproject="S9")
    assert missing.startswith("Tool note: project oak-street has no subproject 'S9'")


async def test_a_project_without_closed_parts_says_so_when_they_are_asked_for(oak):
    await oak.press(await oak.propose())
    listed = await oak.world.service.project_view(U, PLACE, None, closed_subprojects=True)
    assert "Closed subprojects: none" in listed


async def test_the_board_and_the_list_carry_the_open_parts_inside_the_projects_line(family):
    board = await family.world.service.open_projects_board(U)
    assert ("Home at 12 Oak Street (oak-street): no description yet; subprojects: S1 Garden shed (goal, dispatcher), "
            "S2 Kitchen garden (goal, shaping)") in board
    assert "Fence" not in board
    listing = await family.world.service.projects_view(U, primary())
    assert "subprojects: S1 Garden shed (goal, dispatcher), S2 Kitchen garden (goal, shaping)" in listing
    assert "Fence" not in listing


# ------------------------------------------------------------------------------------------------ the main chat

async def test_a_part_is_closed_or_renamed_in_its_projects_channel_not_by_its_name_in_the_main_chat(family):
    for call in (family.world.service.propose_close(U, primary(), outcome="reached", reason="Done.", slug="Garden shed"),
                 family.world.service.propose_rename(U, primary(), title="Tool shed", aliases=None, reason="x",
                                                     slug="Garden shed")):
        with pytest.raises(ProjectDraftRejected, match="S1 Garden shed is a subproject of Home at 12 Oak Street"):
            await call


async def test_an_item_sent_to_a_part_lands_in_its_projects_inbox_labelled_with_the_part(family):
    sender = inbox_sender(ProjectPlaceKind.PRIMARY, {"turn_id": "slack:Ev1"}, U, "f")
    result = await family.world.service.send_to_inbox(U, "a1", primary(), sender, project="Garden shed",
                                                      text="The felt came.", file_ref=None, quoted="")
    assert "inbox of project Home at 12 Oak Street (oak-street)" in result
    assert "(for its subproject S1)" in result
    [item] = await family.world.inbox.list_open(U, SLUG)
    assert (item.addressee.ref, item.addressee.subproject) == (SLUG, "S1")
    with pytest.raises(InboxSendRefused, match="no project named exactly"):
        await family.world.service.send_to_inbox(U, "a1", primary(), sender, project="S9 nothing", text="x",
                                                 file_ref=None, quoted="")


# ------------------------------------------------------------------------------------------------ $project

async def test_the_status_lists_the_open_parts_and_never_a_closed_one(family):
    reply = await run(family, "project")
    [tree] = [fields for message, fields in reply.lines if message is M.PROJECT_STATUS_SUBPROJECTS]
    assert [(m, f["id"], f["title"], f["kind"], f["purpose"]) for m, f in tree["parts"].lines] == [
        (M.PROJECT_SUBPROJECT_LINE, "S1", "Garden shed", "goal, goal-dispatcher", SHED["description"]),
        (M.PROJECT_SUBPROJECT_LINE, "S2", "Kitchen garden", "goal, goal-shaping", "Raised beds by the south fence")]


async def test_the_mode_of_a_part_is_set_by_its_id_and_queues_the_turn_that_names_it(family):
    events = _Events()
    family.world.commands._events = events
    reply = await run(family, "project mode s1 goal-engineer")
    assert reply.lines == ((M.PROJECT_SUBPROJECT_MODE_SET, {
        "subproject": "S1", "project": "Home at 12 Oak Street (`oak-street`)", "mode": "goal-engineer"}),)
    record = await family.record()
    assert [m.mode for m in record.subproject("S1").modes] == ["goal-dispatcher", "goal-engineer"]
    assert record.subproject("S1").modes[-1].proposal is None
    assert (record.structure[-1].kind, record.structure[-1].proposal) == (StructureEventKind.MODE, None)
    assert events.modes == [(SLUG, f"slack:{P1}", "goal-engineer", "goal-dispatcher", "`$project mode S1 goal-engineer`",
                             "S1")]
    again = await run(family, "project mode S1 goal-engineer")
    assert again.messages() == (M.PROJECT_SUBPROJECT_MODE_UNCHANGED,)
    refused = await run(family, "project mode S1 area-topic")
    assert refused.messages() == (M.PROJECT_MODE_REFUSED,)
    assert (await run(family, "project mode s7 goal-engineer")).messages() == (M.PROJECT_SUBPROJECT_UNKNOWN,)
    assert (await run(family, "project mode s3 goal-engineer")).messages() == (M.PROJECT_SUBPROJECT_UNKNOWN,)


async def test_the_command_for_the_project_s_own_mode_is_not_taken_for_a_part(family):
    reply = await run(family, "project mode area-standard")
    assert reply.messages() == (M.PROJECT_MODE_SET,)


async def test_subprojects_lists_the_open_ones_first_then_the_closed_with_their_summaries(family):
    reply = await run(family, "project subprojects")
    assert reply.messages() == (M.PROJECT_SUBPROJECTS_OPEN, M.PROJECT_SUBPROJECTS_CLOSED)
    opened, closed = (fields for _, fields in reply.lines)
    # No fold has run since the parts opened (the press writes the record only): each open line is followed by the
    # Brief its file is written with at the next fold.
    assert [(m, f["id"]) for m, f in opened["parts"].lines] == [
        (M.PROJECT_SUBPROJECT_LINE, "S1"), (M.PROJECT_SUBPROJECT_BRIEF_AT_FOLD, "S1"),
        (M.PROJECT_SUBPROJECT_LINE, "S2"), (M.PROJECT_SUBPROJECT_BRIEF_AT_FOLD, "S2")]
    [(message, line)] = closed["parts"].lines
    assert message is M.PROJECT_SUBPROJECT_CLOSED_LINE
    assert (line["id"], line["title"], line["kind"], line["date"], line["outcome"], line["done"], line["result"],
            line["ending"]) == ("S3", "Fence", "goal, goal-dispatcher", "2026-12-08", "reached",
                                "The posts are set.", "A fence on the north side.", "Finished in autumn.")


async def test_subprojects_in_a_project_with_none_or_with_none_open_or_in_no_projects_channel(oak):
    assert (await run(oak, "project subprojects")).messages() == (M.PROJECT_SUBPROJECTS_NONE,)
    for channel, channel_type in ((P2, "channel"), (DM, "im")):
        assert (await run(oak, "project subprojects", channel, channel_type)).messages() == (M.PROJECT_USAGE,)
    assert unbound(P2).kind is ProjectPlaceKind.UNBOUND


async def test_subprojects_says_when_every_part_is_closed(oak):
    await oak.press(await oak.propose())
    await oak.press(await oak.service.propose_close_subproject(
        U, PLACE, subproject="S1", outcome="reached", summary=dict(done="a.", result="b.", ending="c."), reason="x"))
    reply = await run(oak, "project subprojects")
    assert reply.messages() == (M.PROJECT_SUBPROJECTS_NO_OPEN, M.PROJECT_SUBPROJECTS_CLOSED)
    status = await run(oak, "project")
    assert M.PROJECT_STATUS_SUBPROJECTS not in status.messages()


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
async def test_the_replies_of_the_parts_render_in_every_language(family, lang):
    from src.locales import en, es, fr, uk
    strings = {"en": en, "uk": uk, "fr": fr, "es": es}[lang].UI_STRINGS

    def text(message, fields):
        return strings[message.value].format(**fields)

    listing = (await run(family, "project subprojects")).render(text)
    assert "S1 · Garden shed" in listing and "S3 · Fence" in listing and "The posts are set." in listing
    assert "S2 · Kitchen garden" in (await run(family, "project")).render(text)
    assert "S1" in (await run(family, "project mode s1 goal-engineer")).render(text)
    assert "`$project subprojects`" in strings[M.PROJECT_USAGE.value].format(types="t", modules="m")


# ------------------------------------------------------------------- what waits for the next fold (the press records)
# The owner's press writes the record only; the next fold writes a new part's file and moves the items. Until then
# the views show the part from its OPENED event and each item to move into it as moving at the next fold.

async def _folded(oak: Oak) -> None:
    """As the fold leaves it: the part's file written and every structure event past the watermark."""
    record = await oak.record()
    oak.world.ws.seed(U, subproject_state_path(SLUG, "S1"),
                      "## Brief\nPurpose: a dry shed.\n\n## Next step\nOrder the felt.\n")
    docs = oak.world.db.collection("eval_projects").docs
    docs[record.record_id]["session"] = {**docs[record.record_id]["session"], "structure_logged": len(record.structure)}


async def test_a_part_opened_since_the_last_fold_is_read_from_its_opening_until_the_fold_writes_its_file(oak):
    await oak.press(await oak.propose(moves=[{"item": "T3", "to": "new"}]))
    view = await oak.world.service.project_view(U, PLACE, None, subproject="S1")
    assert "Purpose: A dry garden shed, felt 10 m2." in view and "type goal; mode: goal-dispatcher" in view
    assert (f"S1 was opened since the last fold, so its state file {subproject_state_path(SLUG, 'S1')} is not written "
            "yet") in view
    assert f"Brief (as it was opened):\n{SHED['brief']}" in view
    assert "- T3 · garden shed · topics/garden-shed.md (now in the project) — moves at the next fold" in view
    assert "state file as it stands now" not in view
    await _folded(oak)
    after = await oak.world.service.project_view(U, PLACE, None, subproject="S1")
    assert "Next step (S1's state file as it stands now, as of the last fold):\nOrder the felt." in after
    assert "was opened since the last fold" not in after and "moves at the next fold" not in after


async def test_subprojects_shows_the_brief_and_the_items_that_wait_for_the_next_fold(oak):
    from src.locales import en
    await oak.press(await oak.propose(moves=[{"item": "T3", "to": "new"}]))
    reply = await run(oak, "project subprojects")
    [(_, opened)] = reply.lines
    assert [m for m, _ in opened["parts"].lines] == [M.PROJECT_SUBPROJECT_LINE, M.PROJECT_SUBPROJECT_BRIEF_AT_FOLD,
                                                    M.PROJECT_SUBPROJECT_MOVE_AT_FOLD]
    text = reply.render(lambda m, f: en.UI_STRINGS[m.value].format(**f))
    assert ("S1's file is written at the project's next fold, with its Brief: Purpose: a dry shed.\n"
            "   Done when: the roof is on.") in text
    assert "T3 · garden shed · topics/garden-shed.md (now in the project) — moves at the next fold" in text
    await _folded(oak)
    [(_, opened)] = (await run(oak, "project subprojects")).lines
    assert [m for m, _ in opened["parts"].lines] == [M.PROJECT_SUBPROJECT_LINE]


async def test_a_part_whose_file_a_fold_wrote_before_its_cut_is_read_from_the_file_in_both_views(oak):
    # One rule for "written yet": a file with text is written, though the cut has not moved the watermark yet.
    await oak.press(await oak.propose())
    oak.world.ws.seed(U, subproject_state_path(SLUG, "S1"),
                      "## Brief\nPurpose: a dry shed.\n\n## Next step\nOrder the felt.\n")
    assert (await oak.record()).session.structure_logged == 0          # the cut is still to come
    view = await oak.world.service.project_view(U, PLACE, None, subproject="S1")
    assert "Next step (S1's state file as it stands now, as of the last fold):\nOrder the felt." in view
    assert "was opened since the last fold" not in view
    [(_, opened)] = (await run(oak, "project subprojects")).lines
    assert [m for m, _ in opened["parts"].lines] == [M.PROJECT_SUBPROJECT_LINE]


async def test_a_brief_of_several_lines_keeps_the_listings_indent_on_each_line(oak):
    from src.locales import en
    await oak.press(await oak.propose())          # the Brief: "Purpose: a dry shed.\nDone when: the roof is on."
    text = (await run(oak, "project subprojects")).render(lambda m, f: en.UI_STRINGS[m.value].format(**f))
    assert "with its Brief: Purpose: a dry shed.\n   Done when: the roof is on." in text


async def test_an_item_queued_to_leave_a_part_is_listed_as_staying_in_its_file_until_the_fold(oak):
    await oak.press(await oak.propose())
    await _folded(oak)
    s1 = subproject_state_path(SLUG, "S1")
    oak.world.ws.seed(U, s1, oak.world.ws.live_text(U, s1) + "\n## Notes\nN1 · gutters · -\n")
    await oak.press(await oak.service.propose_restructure(U, PLACE, opens=[], closes=[],
                                                          moves=[{"item": "N1", "to": "project"}], reason="Upkeep."))
    view = await oak.world.service.project_view(U, PLACE, None, subproject="S1")
    assert "Items to move out of S1 at the next fold; until then they stay in its file, under their ids:" in view
    assert "- N1 · gutters · - (to the project) — moves at the next fold" in view
