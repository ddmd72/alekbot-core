"""ProjectManagementService (alek-ops design project_conversational_management.md, slice S1): where a turn is, the reads,
the proposals of a new project and of a bind, and the owner's save of them, in the world of
`tests/support/project_management_world.py`. Assertions are on what is stored and what the owner is answered."""
from datetime import date, datetime, timezone

import pytest

import src.services.project_management_service as management_module
from src.domain.channel_binding import ChannelBinding
from src.domain.project_management_texts import SPEND_UNREADABLE
from src.domain.project_spend import ProjectBillingTag, ProjectSpendKind
from tests.support.clock_instants import pin_datetime
from src.domain.exceptions import ProjectDraftRefused, ProjectDraftRejected
from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_choice import InteractiveChoice
from src.domain.messaging import MessageRef
from src.domain.project_catalogue import section_text
from src.domain.project import AttachedModule, ProjectExecutionSetting
from src.domain.project_command import ProjectReply
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind, SaveOutcome, SaveRefusal
from src.domain.project_draft_receipt import PROJECT_DRAFT_SAVE_KIND
from src.domain.project_owner_text import OwnerTextPayload
from src.domain.exceptions import InboxSendRefused
from src.domain.project_inbox_sending import inbox_sender
from src.domain.project_proposal import ProjectPlace, ProjectPlaceKind
from src.domain.ui_messages import UIMessage as M
from src.domain.user import PerformanceTier
from src.locales import en
from src.services.project_draft_save_choice import ProjectDraftSaveChoice
from tests.support.project_management_world import (
    BRIEF,
    DM,
    INJECTION,
    P1,
    P2,
    SLUG,
    U,
    ManagementWorld,
    in_project,
    new_args,
    primary,
    project_binding,
    unbound,
)


@pytest.fixture
async def world(kit_db):
    return await ManagementWorld(kit_db).start()


# ------------------------------------------------------------------------------------------------ place

async def test_the_primary_chat_an_unbound_fit_channel_and_the_owners_project_channel_are_places(world):
    assert (await world.service.place(U, "slack", DM, "im")).kind is ProjectPlaceKind.PRIMARY
    assert await world.service.place(U, "slack", P1, "channel") == unbound()
    await world.existing(bound_channel=P2)
    assert await world.service.place(U, "slack", P2, "channel") == in_project(channel=P2)


@pytest.mark.parametrize("channel, channel_type, stored", [
    (P1, "channel", project_binding(owner="u2")),                         # another owner's project
    (P1, "channel", ChannelBinding(channel_id=P1, agent_type="tutor", intent="tutor_chat", created_by=U)),
    ("D0DM2", "im", None),                                                 # a DM that is not the primary
])
async def test_anywhere_else_is_no_place(world, channel, channel_type, stored):
    if stored is not None:
        await world.adapter.save(stored)
    assert await world.service.place(U, "slack", channel, channel_type) is None


async def test_without_a_primary_an_unbound_channel_is_no_place(world):
    await world.state._primary_collection.document(U).delete()
    assert await world.service.place(U, "slack", P1, "channel") is None


# ------------------------------------------------------------------------------------------------ reads

async def test_a_project_reads_with_its_cost_and_its_state_and_names_its_channel_only_in_the_main_chat(world):
    await world.existing(bound_channel=P2)
    view = await world.service.project_view(U, primary(), SLUG)
    # A goal made before modes reads that it has none yet (RFC D19: the view shows the mode per value).
    assert view.startswith(f"Project {SLUG}: type goal; mode: none yet (made before projects had modes); modules: "
                           f"none; model: claude · balanced · medium (cost medium, "
                           f"x1 the main setting's price); channel: <#{P2}>; folds so far: 0; a fold is being written "
                           "now: no.")
    assert "Passport (state.md as it stands now: a saved Brief at once, the rest as of the last fold):\n-" in view
    # A channel bound to nothing may be read by other people: only that the project exists and its type, never its
    # channel, model, Brief, Passport or next step.
    elsewhere = await world.service.project_view(U, unbound(), SLUG)
    assert elsewhere == (f"Project {SLUG}: type goal. In a channel bound to nothing only that it exists and its type "
                         "are read.")
    assert [part in elsewhere for part in (P2, "channel:", "model:", "Brief", "Passport", "Next step", "next step")] == [
        False] * 7
    assert "channel: this channel;" in await world.service.project_view(U, in_project(channel=P2), None)


async def test_a_project_reads_with_what_it_cost_except_where_other_people_may_read(world, monkeypatch):
    pin_datetime(monkeypatch, management_module, datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc))
    await world.existing(bound_channel=P2)
    assert "Spend: nothing has been counted for this project yet." in await world.service.project_view(
        U, primary(), SLUG)
    await world.store.record(ProjectBillingTag(U, SLUG, ProjectSpendKind.TURN), 2.0, date(2026, 12, 10))
    await world.store.record(ProjectBillingTag(U, SLUG, ProjectSpendKind.FOLD), 1.0, date(2026, 11, 20))
    for place in (primary(), in_project(channel=P2)):
        view = await world.service.project_view(U, place, SLUG)
        assert "counted since 2026-11-20" in view
        assert "$3.00 in all, $2.00 in the last 7 days" in view
        assert "folds, which summarise the session into the project's state, $1.00 in all, $0.00 in the last 7 days" \
            in view
    assert "Spend" not in await world.service.project_view(U, unbound(), SLUG)


async def test_a_spend_under_a_cent_reads_as_under_a_cent(world, monkeypatch):
    pin_datetime(monkeypatch, management_module, datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc))
    await world.existing(bound_channel=P2)
    await world.store.record(ProjectBillingTag(U, SLUG, ProjectSpendKind.KEEPALIVE), 0.001, date(2026, 12, 10))
    view = await world.service.project_view(U, primary(), SLUG)
    assert "<$0.01 in all, <$0.01 in the last 7 days (today and the 6 days before it, UTC)" in view


async def test_a_spend_that_cannot_be_read_says_so_and_the_rest_of_the_view_stands(world, monkeypatch):
    await world.existing(bound_channel=P2)

    async def broken(user_id, slug):
        raise RuntimeError("firestore down")
    monkeypatch.setattr(world.store, "get_spend", broken)
    view = await world.service.project_view(U, primary(), SLUG)
    assert view.startswith(f"Project {SLUG}: type goal;") and SPEND_UNREADABLE in view


async def test_the_state_sections_come_from_the_live_state_file(world):
    await world.service.propose_new_project(U, primary(), **new_args())
    await world.saves.save(U, "ab12")
    view = await world.service.project_view(U, primary(), SLUG)
    assert f"Brief (state.md as it stands now: a saved Brief at once, the rest as of the last fold):\n{BRIEF}" in view
    assert "model: openai · eco · low (cost low, x0.05 the main setting's price); channel: no channel" in view


async def test_the_view_names_every_registry_by_the_path_of_the_file_that_holds_it(world):
    """Smart answers a count or a list of the project's work from the registry file; the view names each one by the
    path its template resolves, and that path is the live file the project was created with."""
    await world.service.propose_new_project(U, primary(), **new_args())
    await world.saves.save(U, "ab12")
    await world.store.attach_module(U, SLUG, AttachedModule(name="catalogue", params={"kind": "bugs"}),
                                    expected_count=2)
    view = await world.service.project_view(U, primary(), SLUG)
    folder = f"projects/{SLUG}/"
    files_line = next(line for line in view.split("\n") if line.startswith("Files: "))
    assert files_line.startswith(
        f"Files: under {folder} (view that folder for every file). Registries: "
        f"{folder}materials.md (catalogue:kind=materials,fields=ref,use); {folder}review.md (learning); "
        f"{folder}mistakes.md (learning); {folder}bugs.md (catalogue:kind=bugs). Notes: {folder}notes/. ")
    created = world.files()
    assert all(f"{folder}{name}" in created for name in ("materials.md", "review.md", "mistakes.md"))
    assert view.index("Files: ") < view.index("Passport (state.md as it stands now: a saved Brief at once, the rest as of the last fold)")


async def test_a_project_whose_modules_no_longer_compose_points_to_its_folder(world):
    await world.existing()
    await world.store.attach_module(U, SLUG, AttachedModule(name="retired-module", params={}), expected_count=0)
    view = await world.service.project_view(U, primary(), SLUG)
    assert f"Files: under projects/{SLUG}/; its registries cannot be named now (" in view
    assert "view that folder to find them." in view


@pytest.mark.parametrize("place, slug, line", [
    (in_project(), "other-plan", "only that project is read"),
    (primary(), None, "name the project"),
    (primary(), "nothing-here", "no project named nothing-here"),
])
async def test_a_read_that_may_not_be_made_or_finds_nothing_says_so(world, place, slug, line):
    assert line in await world.service.project_view(U, place, slug)


async def test_a_channel_bound_to_nothing_reads_only_whether_a_project_exists_and_its_type(world):
    await world.service.propose_new_project(U, primary(), **new_args())
    await world.saves.save(U, "ab12")
    assert await world.service.project_view(U, unbound(), SLUG) == (
        f"Project {SLUG}: type goal. In a channel bound to nothing only that it exists and its type are read.")
    assert "no project named nothing-here" in await world.service.project_view(U, unbound(), "nothing-here")


async def test_the_places_open_proposal_is_read_back_and_a_later_one_replaces_it(world):
    assert await world.service.open_proposal(U, unbound()) is None
    await world.service.propose_new_project(U, unbound(), **new_args())
    shown = await world.service.open_proposal(U, unbound())
    assert shown.startswith(f"The current proposal here, posted to the owner and not taken yet: a new project {SLUG}, "
                            "with this channel as its workroom; type goal")
    assert shown.endswith(f"Its Brief:\n{BRIEF}") and "model: openai · eco · low" in shown
    await world.existing("pond-plan")                                     # a later proposal replaces it
    await world.service.propose_bind(U, unbound(), slug="pond-plan", reason="The pond work lives here.")
    assert await world.service.open_proposal(U, unbound()) == (
        "The current proposal here, posted to the owner and not taken yet: bind this channel to project pond-plan "
        "(why: The pond work lives here.).")


async def test_a_project_whose_price_is_unknown_reads_cost_unknown(world):
    await world.sessions.create_project(U, SLUG, "goal", ProjectExecutionSetting(provider="grok",
                                                                                 tier=PerformanceTier.ECO))
    assert "(cost unknown)" in await world.service.project_view(U, primary(), SLUG)


async def test_the_list_answers_only_in_the_main_chat(world):
    assert await world.service.projects_view(U, primary()) == "The owner has no projects yet."
    await world.existing(bound_channel=P2)
    await world.existing("pond-plan")
    assert await world.service.projects_view(U, primary()) == (
        f"The owner's projects:\n- {SLUG}: no description yet; type goal; modules: none; channel: <#{P2}>\n"
        "- pond-plan: no description yet; type goal; modules: none; channel: no channel")
    assert "only in the owner's main chat." in await world.service.projects_view(U, unbound())
    assert f"read project {SLUG} instead" in await world.service.projects_view(U, in_project())


async def test_a_call_reads_the_whole_list_and_a_background_run_the_open_projects_names_only(world):
    """PROJECT_INBOX_RFC §4.4: nobody but the owner hears a call; a background run may have read outside content."""
    await world.existing(bound_channel=P2)
    await world.existing("pond-plan")
    voice = ProjectPlace(ProjectPlaceKind.VOICE, "slack", DM, "im")
    background = ProjectPlace(ProjectPlaceKind.BACKGROUND, "slack", DM, "im")
    assert await world.service.projects_view(U, voice) == await world.service.projects_view(U, primary())
    assert await world.service.projects_view(U, background) == (
        f"The owner's open projects, by name:\n- {SLUG}\n- pond-plan")


async def test_the_board_lists_the_open_projects_oldest_first_one_line_each_and_follows_a_rename(world, monkeypatch):
    """PROJECT_INBOX_RFC §4.9: Smart's `open_projects` block; a closed project is left out, no open project is no
    block, each line is the specialist's list line head (`render_board_line`), oldest first (not by id), and a rename
    reaches the next read."""
    import src.services.project_session_service as session_module
    from src.domain.project import ProjectArchive
    from src.domain.project_management_texts import OPEN_PROJECTS_HEADER
    assert await world.service.open_projects_board(U) is None
    for day, slug in ((1, "garden-shed"), (2, "community-garden"), (3, "pond-plan")):
        pin_datetime(monkeypatch, session_module, datetime(2026, 11, day, tzinfo=timezone.utc))
        await world.existing(slug)
    await world.store.archive_project(U, "pond-plan", ProjectArchive(
        outcome="dropped", archived_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))
    board = await world.service.open_projects_board(U)
    assert board == ("open_projects {\n" + OPEN_PROJECTS_HEADER + "\n"
                     "    - garden-shed: no description yet\n"
                     "    - community-garden: no description yet\n}")
    await world.store.set_names(U, "garden-shed", "Garden shed", ["shed"], expected_title=None, expected_aliases=[],
                                description="A dry shed for the garden tools by spring.")
    renamed = await world.service.open_projects_board(U)
    assert "    - Garden shed (garden-shed); also called shed: A dry shed for the garden tools by spring.\n" in renamed
    assert "pond-plan" not in renamed and renamed != board
    await world.store.archive_project(U, "garden-shed", ProjectArchive(
        outcome="reached", archived_at=datetime(2026, 12, 2, tzinfo=timezone.utc)))
    await world.store.archive_project(U, "community-garden", ProjectArchive(
        outcome="dropped", archived_at=datetime(2026, 12, 2, tzinfo=timezone.utc)))
    assert await world.service.open_projects_board(U) is None


async def test_a_send_with_no_inbox_or_from_a_channel_bound_to_nothing_stores_nothing(world):
    await world.existing("garden-shed")
    sender = inbox_sender(ProjectPlaceKind.PRIMARY, {"turn_id": "slack:Ev1"}, U, "f")
    with pytest.raises(InboxSendRefused, match="channel bound to nothing"):
        await world.service.send_to_inbox(U, "a1", unbound(), sender, project="garden-shed", text="The felt came.",
                                          file_ref=None, quoted="")
    with pytest.raises(InboxSendRefused, match="file_ref must name"):
        await world.service.send_to_inbox(U, "a1", primary(), sender, project="garden-shed", text="The felt came.",
                                          file_ref="email:msg-1", quoted="")
    world.service._inbox = None
    with pytest.raises(InboxSendRefused, match="not available in this deployment"):
        await world.service.send_to_inbox(U, "a1", primary(), sender, project="garden-shed", text="The felt came.",
                                          file_ref=None, quoted="")
    assert world.db.collection(f"eval_projects/{U}:garden-shed/project_inbox").docs == {}


# ------------------------------------------------------------------------------------------------ propose a new project

async def test_a_new_project_here_is_stored_as_the_places_latest_proposal_with_its_cost(world):
    stored, heading = await world.service.propose_new_project(U, unbound(), **new_args())
    assert (stored.code, heading, stored.draft.kind, stored.draft.slug) == ("ab12", "Brief", ProjectDraftKind.CREATE,
                                                                            SLUG)
    payload = stored.draft.payload
    assert (payload.channel.channel_id, payload.origin, payload.cost_class, payload.ratio) == (P1, "slack:C0PROJ1",
                                                                                               "low", 0.05)
    assert payload.execution == ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO,
                                                        thinking_effort="low")
    assert [m.name for m in payload.modules] == ["learning"] and payload.brief == BRIEF
    assert world.stored_drafts()["u1:ab12"]["payload"]["type_reason"] == "It ends once the bed is planted."
    assert await world.drafts.current_proposal(U, "slack:C0PROJ1") == "ab12"
    assert world.files() == {} and await world.store.get_project(U, SLUG) is None     # nothing created


async def test_a_new_project_in_the_main_chat_has_no_channel_and_takes_module_parameters_by_the_spec(world):
    stored, _ = await world.service.propose_new_project(U, primary(), **new_args(
        modules=[{"name": "catalogue", "params": [{"name": "kind", "values": ["herbs"]},
                                                  {"name": "fields", "values": ["bed", "sown"]},
                                                  {"name": "prefix", "values": ["hb"]}]}],
        thinking_effort=None))
    payload = stored.draft.payload
    assert payload.channel is None and payload.execution.thinking_effort is None
    assert payload.modules[0].params == {"kind": "herbs", "fields": ["bed", "sown"], "prefix": "HB"}


@pytest.mark.parametrize("place, over, fragment", [
    (in_project(), {}, "already holds a project"),
    (unbound(), {"slug": "Herb_Bed"}, "cannot name a project"),
    (unbound(), {"modules": [{"name": "garden"}]}, "no module 'garden'"),
    (unbound(), {"modules": [{"params": []}]}, "needs a name"),
    (unbound(), {"modules": [{"name": "catalogue", "params": [{"name": "kind", "values": []}]}]},
     "non-empty list of texts"),
    (unbound(), {"modules": [{"name": "catalogue", "params": [{"name": "colour", "values": ["x"]}]}]},
     "colour"),
    (unbound(), {"project_type": "work"}, "type 'work' is not built"),
    (unbound(), {"tier": "fastest"}, "tier 'fastest' is not a tier"),
    (unbound(), {"provider": "gemini"}, "provider 'gemini'"),
    (unbound(), {"brief": INJECTION}, "brief was flagged"),
    (unbound(), {"model_reason": INJECTION}, "model_reason was flagged"),
])
async def test_a_proposal_code_refuses_stores_nothing(world, place, over, fragment):
    with pytest.raises(ProjectDraftRejected, match=fragment):
        await world.service.propose_new_project(U, place, **new_args(**over))
    assert world.stored_drafts() == {} and await world.drafts.current_proposal(U, place.origin) is None


@pytest.mark.parametrize("place, hint", [(unbound(), "propose_bind binds it"), (primary(), "choose another name")])
async def test_a_name_the_owner_already_has_is_refused_with_what_to_do(world, place, hint):
    await world.existing()
    with pytest.raises(ProjectDraftRejected, match=hint):
        await world.service.propose_new_project(U, place, **new_args())


async def test_the_same_proposal_twice_in_a_place_is_refused_and_a_changed_one_replaces_it(world):
    await world.service.propose_new_project(U, unbound(), **new_args())
    with pytest.raises(ProjectDraftRejected, match="already made here"):
        await world.service.propose_new_project(U, unbound(), **new_args(type_reason="Worded otherwise."))
    stored, _ = await world.service.propose_new_project(U, unbound(), **new_args(tier="performance"))
    assert await world.drafts.current_proposal(U, "slack:C0PROJ1") == stored.code == "cd34"
    await world.service.propose_new_project(U, unbound(P2), **new_args())       # another place: not a repeat


async def test_a_full_code_space_is_an_error_not_a_proposal(world):
    world.codes[:] = ["ab12"] * 6
    await world.drafts.create_draft(U, "ab12", ProjectDraft(
        user_id=U, slug=SLUG, kind=ProjectDraftKind.BRIEF, origin=DraftOrigin.MODEL, reason="r", generation=0,
        payload=OwnerTextPayload(text="t", base="0", heading="Brief")))
    with pytest.raises(RuntimeError, match="draft code"):
        await world.service.propose_new_project(U, unbound(), **new_args())


# ------------------------------------------------------------------------------------------------ propose a bind

async def test_a_bind_is_stored_for_an_existing_project(world):
    await world.existing(bound_channel=P2)
    stored = await world.service.propose_bind(U, unbound(), slug=SLUG, reason="You said this channel is for it.")
    assert (stored.draft.kind, stored.draft.payload.channel.channel_id, stored.draft.reason) == (
        ProjectDraftKind.BIND, P1, "You said this channel is for it.")
    assert await world.drafts.current_proposal(U, "slack:C0PROJ1") == stored.code


@pytest.mark.parametrize("place, slug, reason, fragment", [
    (primary(), SLUG, "r", "only a channel bound to nothing"),
    (unbound(), SLUG, " ", "reason must say something"),
    (unbound(), "pond-plan", "r", "no project named pond-plan"),
    (unbound(), SLUG, INJECTION, "reason was flagged"),
])
async def test_a_bind_code_refuses_stores_nothing(world, place, slug, reason, fragment):
    await world.existing()
    with pytest.raises(ProjectDraftRejected, match=fragment):
        await world.service.propose_bind(U, place, slug=slug, reason=reason)
    assert world.stored_drafts() == {}


# ------------------------------------------------------------------------------------------------ the owner's save

async def test_saving_a_new_project_here_creates_it_with_its_brief_and_model_and_binds_the_channel(world):
    await world.service.propose_new_project(U, unbound(), **new_args())
    saved = await world.saves.save(U, "ab12")
    assert saved.outcome is SaveOutcome.APPLIED and saved.reply.messages()[0] is M.PROJECT_CREATED
    project = await world.store.get_project(U, SLUG)
    assert (project.bound_channel, project.execution.provider, project.execution.tier) == (P1, "openai",
                                                                                           PerformanceTier.ECO)
    assert f"## Brief\n{BRIEF}\n" in world.files()[f"projects/{SLUG}/state.md"]
    assert await world.adapter.get(P1) == project_binding()
    assert world.stored_drafts() == {}                                   # the save deleted the draft


async def test_a_new_projects_listed_multi_line_brief_is_shown_and_created_exactly_as_proposed(world):
    """The owner's acceptance: the Brief he sees (the draft's text, the file) and the one the project keeps after the
    click are the same text, its language, line breaks and lists included, and the specialist reads it back so."""
    brief = ("Purpose: грядка трав до травня\n"
             "Done when:\n- грядку засаджено\n- полив налагоджено\n\n"
             "Out of scope: -\nConstraints:\n- без нових інструментів")
    stored, _ = await world.service.propose_new_project(U, unbound(), **new_args(brief=brief))
    assert stored.draft.payload.brief == brief
    assert (await world.saves.save(U, "ab12")).outcome is SaveOutcome.APPLIED
    state = world.files()[f"projects/{SLUG}/state.md"]
    assert section_text(state, "Brief") == brief
    assert f"## Brief\n{brief}\n" in state
    view = await world.service.project_view(U, in_project(), SLUG)
    assert all(line in view for line in brief.split("\n") if line)


async def test_saving_a_new_project_from_the_main_chat_creates_it_without_a_channel(world):
    await world.service.propose_new_project(U, primary(), **new_args())
    saved = await world.saves.save(U, "ab12")
    assert saved.reply == ProjectReply.of(M.PROJECT_CREATED_NO_CHANNEL, slug=SLUG, project=f"`{SLUG}`",
                                          template="goal + catalogue:kind=materials,fields=ref,use + learning")
    assert (await world.store.get_project(U, SLUG)).bound_channel is None


async def test_an_earlier_proposal_of_the_place_is_stale_and_writes_nothing(world):
    await world.service.propose_new_project(U, unbound(), **new_args())
    await world.service.propose_new_project(U, unbound(), **new_args(tier="balanced"))
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, "ab12")
    assert (refused.value.reason, refused.value.reply) == (SaveRefusal.STALE, None)
    assert await world.store.get_project(U, SLUG) is None


async def _direct(world, draft: ProjectDraft, code: str = "zz99") -> str:
    """A draft stored as a proposal without the proposal's checks: what the click finds when they would fail now."""
    await world.drafts.create_draft(U, code, draft)
    await world.drafts.set_current_proposal(U, draft.payload.origin, code)
    return code


async def test_a_check_that_fails_at_the_click_refuses_with_the_reason(world):
    stored, _ = await world.service.propose_new_project(U, unbound(), **new_args())
    payload = stored.draft.payload.model_copy(update={"execution": ProjectExecutionSetting(
        provider="gemini", tier=PerformanceTier.ECO)})
    code = await _direct(world, stored.draft.model_copy(update={"payload": payload}))
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, code)
    assert refused.value.reason is SaveRefusal.STALE
    assert refused.value.reply.messages() == (M.PROJECT_PROPOSAL_CHANGED,)
    assert await world.store.get_project(U, SLUG) is None


@pytest.mark.parametrize("field", ["brief", "type_reason"])
async def test_a_text_the_security_check_flags_at_the_click_is_rejected(world, field):
    stored, _ = await world.service.propose_new_project(U, unbound(), **new_args())
    payload = stored.draft.payload.model_copy(update={field: INJECTION})
    code = await _direct(world, stored.draft.model_copy(update={"payload": payload}))
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, code)
    assert refused.value.reason is SaveRefusal.REJECTED and await world.store.get_project(U, SLUG) is None


async def test_a_project_made_meanwhile_under_the_name_refuses_the_creation_for_good(world):
    await world.service.propose_new_project(U, unbound(), **new_args())
    await world.existing()
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, "ab12")
    assert refused.value.reason is SaveRefusal.STALE
    assert refused.value.reply == ProjectReply.of(M.PROJECT_PROPOSAL_EXISTS, slug=SLUG)
    assert await world.adapter.get(P1) is None


async def test_a_failed_read_at_the_click_keeps_the_proposal_for_another_press(world):
    await world.service.propose_new_project(U, unbound(), **new_args())

    async def boom(channel_id):
        raise RuntimeError("down")
    world.adapter.get = boom
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, "ab12")
    assert refused.value.reason is SaveRefusal.UNAVAILABLE
    assert "u1:ab12" in world.stored_drafts()


async def test_saving_a_bind_moves_the_project_here(world):
    await world.existing(bound_channel=P2)
    stored = await world.service.propose_bind(U, unbound(), slug=SLUG, reason="You said so.")
    saved = await world.saves.save(U, stored.code)
    assert saved.reply.messages()[0] is M.PROJECT_MOVED
    assert (await world.adapter.get(P1), await world.adapter.get(P2)) == (project_binding(), None)


async def test_a_bind_whose_project_is_gone_or_whose_reason_is_flagged_is_refused(world):
    await world.existing()
    stored = await world.service.propose_bind(U, unbound(), slug=SLUG, reason="You said so.")
    flagged = await _direct(world, stored.draft.model_copy(update={"reason": INJECTION}), "yy88")
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, flagged)
    assert refused.value.reason is SaveRefusal.REJECTED
    await world.drafts.set_current_proposal(U, "slack:C0PROJ1", stored.code)
    await world.store._ref(U, SLUG).delete()
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.saves.save(U, stored.code)
    assert refused.value.reply == ProjectReply.of(M.PROJECT_PROPOSAL_NO_PROJECT, slug=SLUG)


async def test_an_owner_text_draft_handed_to_this_applier_is_unavailable(world):
    draft = ProjectDraft(user_id=U, slug=SLUG, kind=ProjectDraftKind.BRIEF, origin=DraftOrigin.MODEL, reason="r",
                         generation=0, payload=OwnerTextPayload(text="t", base="0", heading="Brief"))
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.service.apply(draft, "ab12")
    assert refused.value.reason is SaveRefusal.UNAVAILABLE


# ------------------------------------------------------------------------------------------------ the click

class _Language:
    async def resolve_ui_language(self, user_id):
        return "en"


class _Localization:
    def get_ui_string(self, lang, message):
        return en.UI_STRINGS[message.value]


def _press(code: str) -> InteractiveChoice:
    from datetime import datetime, timezone
    return InteractiveChoice(
        binding=InteractiveBinding(kind=PROJECT_DRAFT_SAVE_KIND, id=SLUG), option_id=code, platform="slack",
        platform_user_id="U0OWNER", message_ref=MessageRef(platform="slack", channel_id=P1, message_id="1.2"),
        at=datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc))


async def test_the_owners_click_creates_the_proposed_project_and_a_members_does_nothing(world):
    choice = ProjectDraftSaveChoice(world.saves, world.store, _Language(), _Localization())
    await world.service.propose_new_project(U, unbound(), **new_args())
    assert await choice.handle(_press("ab12"), "u2", "a2") is None
    outcome = await choice.handle(_press("ab12"), U, "a1")
    assert outcome.note.startswith(
        f"Project `{SLUG}` (`goal + catalogue:kind=materials,fields=ref,use + learning`) is created")
    assert not outcome.keep_options and await world.store.get_project(U, SLUG) is not None


async def test_a_click_that_may_pass_later_keeps_its_own_label(world):
    choice = ProjectDraftSaveChoice(world.saves, world.store, _Language(), _Localization())
    await world.service.propose_new_project(U, primary(), **new_args())

    async def boom(user_id, slug):
        raise RuntimeError("store down")
    world.store.get_project = boom
    outcome = await choice.handle(_press("ab12"), U, "a1")
    assert outcome.keep_options and [o.label for o in outcome.message.options] == ["Create without a channel"]


# ------------------------------------------------------------------------------------------------ changes of a project
# (S2-S5: a module attached or removed, another model, the channel unbound; proposed in the project's own channel)

from src.domain.project import AttachedModule, PendingFold  # noqa: E402
from src.domain.project_draft import FRESH_START  # noqa: E402
from src.services.project_draft_service import ProjectDraftService  # noqa: E402
from src.services.project_fold_scheduler import ProjectFoldScheduler  # noqa: E402
from tests.support.recording_task_queue import make_task_queue  # noqa: E402

LEARNING = AttachedModule(name="learning")
CHANGES = (ProjectDraftKind.ATTACH, ProjectDraftKind.DETACH, ProjectDraftKind.MODEL, ProjectDraftKind.UNBIND)
ECO = {"provider": "openai", "tier": "eco", "thinking_effort": None}


@pytest.fixture
async def room(world):
    """The owner's project `herb-bed` bound to C0PROJ2, with every proposal kind saved by the service."""
    await world.existing(bound_channel=P2)
    world.saves = ProjectDraftService(world.drafts, {k: world.service for k in (*CHANGES, ProjectDraftKind.CREATE,
                                                                                ProjectDraftKind.BIND)})
    return world


def here():
    return in_project(channel=P2)


def model_args(**over):
    args = dict(ECO, reason="Short notes need no large model.", trade_off="Plainer answers, a twentieth of the price.",
                offer_fresh_start=False)
    args.update(over)
    return args


async def _pending(world) -> None:
    project = await world.store.get_project(U, SLUG)
    await world.store.save_pending_fold(U, SLUG, PendingFold(
        fold_id="fold-a", generation=0, active_from_seq=project.session.next_seq, kept_seqs=[], output={},
        stored_at=project.created_at))


async def test_an_attach_is_stored_against_the_modules_read_and_its_save_attaches(room):
    stored = await room.service.propose_module_attach(U, here(), module={"name": "learning", "params": []},
                                                      reason="You keep returning to what each herb needs.")
    payload = stored.draft.payload
    assert (stored.draft.kind, payload.module, payload.expected, payload.channel_id) == (
        ProjectDraftKind.ATTACH, LEARNING, [], P2)
    assert await room.drafts.current_proposal(U, "slack:C0PROJ2") == stored.code
    saved = await room.saves.save(U, stored.code)
    assert saved.reply.messages() == (M.PROJECT_MODULE_ADDED,)
    assert (await room.store.get_project(U, SLUG)).modules == [LEARNING]


@pytest.mark.parametrize("place, module, reason, fragment", [
    (unbound(), {"name": "learning", "params": []}, "r", "only in that project's own channel"),
    (primary(), {"name": "learning", "params": []}, "r", "only in that project's own channel"),
    (here(), {"name": "learning", "params": []}, " ", "reason must say something"),
    (here(), {"name": "garden", "params": []}, "r", "no module 'garden'"),
    (here(), {"name": "catalogue", "params": [{"name": "kind", "values": ["a", "b"]}]}, "r", "kind"),
    (here(), {"name": "learning", "params": []}, INJECTION, "reason was flagged"),
])
async def test_an_attach_the_code_refuses_stores_nothing(room, place, module, reason, fragment):
    with pytest.raises(ProjectDraftRejected, match=fragment):
        await room.service.propose_module_attach(U, place, module=module, reason=reason)
    assert room.stored_drafts() == {}


async def test_an_attach_of_a_module_the_project_has_or_while_a_fold_is_pending_is_refused(room):
    await room.service.propose_module_attach(U, here(), module={"name": "learning", "params": []}, reason="r")
    await room.saves.save(U, "ab12")
    with pytest.raises(ProjectDraftRejected, match="already has learning"):
        await room.service.propose_module_attach(U, here(), module={"name": "learning", "params": []}, reason="r")
    await _pending(room)
    with pytest.raises(ProjectDraftRejected, match="being folded"):
        await room.service.propose_module_attach(
            U, here(), module={"name": "catalogue", "params": [{"name": "kind", "values": ["herbs"]}]}, reason="r")


async def test_a_removal_says_what_stays_and_what_goes_and_its_save_detaches(room):
    await room.service.propose_module_attach(U, here(), module={"name": "learning", "params": []}, reason="r")
    await room.saves.save(U, "ab12")
    stored = await room.service.propose_module_detach(U, here(), module="learning", reason="You stopped reviewing.")
    payload = stored.draft.payload
    assert (payload.files, payload.sections, payload.expected) == (["mistakes.md", "review.md"],
                                                                    ["Recurring mistakes"], [LEARNING])   # a goal keeps its own Due
    saved = await room.saves.save(U, stored.code)
    assert saved.reply.messages() == (M.PROJECT_MODULE_REMOVED,)
    assert (await room.store.get_project(U, SLUG)).modules == []
    assert f"projects/{SLUG}/review.md" in room.files()


async def test_a_removal_of_a_module_the_project_lacks_names_its_modules(room):
    with pytest.raises(ProjectDraftRejected, match="its modules: none"):
        await room.service.propose_module_detach(U, here(), module="learning", reason="r")


async def test_a_removal_saved_after_the_modules_changed_is_refused_for_good(room):
    await room.service.propose_module_attach(U, here(), module={"name": "learning", "params": []}, reason="r")
    await room.saves.save(U, "ab12")
    stored = await room.service.propose_module_detach(U, here(), module="learning", reason="r")
    await room.store.attach_module(U, SLUG, AttachedModule(name="catalogue", params={"kind": "herbs"}),
                                   expected_count=1)
    with pytest.raises(ProjectDraftRefused) as refused:
        await room.saves.save(U, stored.code)
    assert (refused.value.reason, refused.value.reply.messages()) == (SaveRefusal.STALE,
                                                                       (M.PROJECT_PROPOSAL_MODULES_CHANGED,))


async def test_a_change_while_a_fold_is_pending_keeps_the_proposal_for_another_press(room):
    stored = await room.service.propose_module_attach(U, here(), module={"name": "learning", "params": []},
                                                      reason="r")
    await _pending(room)
    with pytest.raises(ProjectDraftRefused) as refused:
        await room.saves.save(U, stored.code)
    assert refused.value.reason is SaveRefusal.UNAVAILABLE and f"u1:{stored.code}" in room.stored_drafts()


async def test_a_model_proposal_carries_both_models_its_cost_and_its_trade_off(room):
    stored = await room.service.propose_model(U, here(), **model_args(offer_fresh_start=True))
    payload = stored.draft.payload
    assert (payload.execution.provider, payload.previous, payload.cost_class, payload.ratio, payload.fresh_offered) == (
        "openai", room.main, "low", 0.05, True)
    assert payload.trade_off == "Plainer answers, a twentieth of the price."


@pytest.mark.parametrize("over, fragment", [
    ({"provider": "claude", "tier": "balanced", "thinking_effort": "medium"}, "already runs on this model"),
    ({"trade_off": " "}, "trade_off must say something"),
    ({"trade_off": "x" * 2000}, "trade_off is 2000 characters"),
    ({"tier": "fastest"}, "not a tier"),
    ({"trade_off": INJECTION}, "trade_off was flagged"),
])
async def test_a_model_proposal_the_code_refuses_stores_nothing(room, over, fragment):
    with pytest.raises(ProjectDraftRejected, match=fragment):
        await room.service.propose_model(U, here(), **model_args(**over))
    assert room.stored_drafts() == {}


async def test_the_same_change_twice_in_one_session_is_refused(room):
    await room.service.propose_model(U, here(), **model_args())
    with pytest.raises(ProjectDraftRejected, match="already made here"):
        await room.service.propose_model(U, here(), **model_args(reason="Worded otherwise."))


async def test_saving_a_model_switches_it_now_and_announces_it_and_the_fresh_option_folds(room):
    # The fresh-start fix (a0b170d70): [Switch] applies at once and announces; [Switch and start fresh] queues the
    # `new` fold and waits for its cut (the setting is pending, nothing announced yet; the cut is pinned in
    # test_project_fold_task.py).
    queue, tasks = make_task_queue()
    room.commands._folds = ProjectFoldScheduler(queue, room.store)
    stored = await room.service.propose_model(U, here(), **model_args(offer_fresh_start=True))
    saved = await room.saves.save(U, stored.code)
    assert saved.reply.messages() == (M.PROJECT_MODEL_SWITCHED,)
    project = await room.store.get_project(U, SLUG)
    assert (project.execution.provider, project.execution.tier) == ("openai", PerformanceTier.ECO)
    assert project.pending_execution is None
    assert [b for t, b in tasks.worker_tasks() if t == "project_fold"] == []
    fresh = await room.service.propose_model(U, here(), **model_args(
        tier="performance", offer_fresh_start=True, reason="Harder work now.",
        trade_off="A higher price for deeper answers."))
    saved = await room.saves.save(U, fresh.code, FRESH_START)
    assert saved.reply.messages() == (M.PROJECT_MODEL_SWITCHED_FRESH,)
    project = await room.store.get_project(U, SLUG)
    assert (project.execution.provider, project.execution.tier) == ("openai", PerformanceTier.ECO)   # not yet
    assert project.pending_execution == ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE)
    assert [b["trigger"] for t, b in tasks.worker_tasks() if t == "project_fold"] == ["new"]


async def test_a_model_saved_after_the_projects_model_changed_or_no_longer_allowed_is_refused(room):
    stored = await room.service.propose_model(U, here(), **model_args())
    await room.store.set_execution(U, SLUG, ProjectExecutionSetting(provider="claude", tier=PerformanceTier.ECO))
    with pytest.raises(ProjectDraftRefused) as refused:
        await room.saves.save(U, stored.code)
    assert refused.value.reply.messages() == (M.PROJECT_PROPOSAL_MODEL_CHANGED,)
    draft = stored.draft.model_copy(update={"payload": stored.draft.payload.model_copy(update={
        "execution": ProjectExecutionSetting(provider="gemini", tier=PerformanceTier.ECO)})})
    await room.drafts.create_draft(U, "zz99", draft)
    await room.drafts.set_current_proposal(U, "slack:C0PROJ2", "zz99")
    with pytest.raises(ProjectDraftRefused) as refused:
        await room.saves.save(U, "zz99")
    assert refused.value.reply.messages() == (M.PROJECT_PROPOSAL_CHANGED,)


async def test_a_flagged_trade_off_at_the_click_is_rejected(room):
    stored = await room.service.propose_model(U, here(), **model_args())
    draft = stored.draft.model_copy(update={"payload": stored.draft.payload.model_copy(update={
        "trade_off": INJECTION})})
    await room.drafts.create_draft(U, "zz99", draft)
    await room.drafts.set_current_proposal(U, "slack:C0PROJ2", "zz99")
    with pytest.raises(ProjectDraftRefused) as refused:
        await room.saves.save(U, "zz99")
    assert refused.value.reason is SaveRefusal.REJECTED


async def test_an_option_the_kind_does_not_offer_finds_no_draft(room):
    stored = await room.service.propose_unbind(U, here(), reason="You want the channel back.")
    with pytest.raises(ProjectDraftRefused) as refused:
        await room.saves.save(U, stored.code, FRESH_START)
    assert refused.value.reason is SaveRefusal.NOT_FOUND


async def test_saving_an_unbind_frees_the_channel_and_keeps_the_project(room):
    stored = await room.service.propose_unbind(U, here(), reason="You want the channel back.")
    assert isinstance(stored.draft.payload.channel_id, str) and stored.draft.generation == 0
    saved = await room.saves.save(U, stored.code)
    assert saved.reply.messages()[0] in (M.PROJECT_UNBOUND, M.PROJECT_UNBOUND_FOLD_NOT_QUEUED)
    assert await room.adapter.get(P2) is None and await room.store.get_project(U, SLUG) is not None


async def test_a_change_of_a_project_gone_meanwhile_is_refused_at_the_proposal(room, monkeypatch):
    async def none(*args):
        return None
    monkeypatch.setattr(room.store, "get_project", none)
    with pytest.raises(ProjectDraftRejected, match="not found"):
        await room.service.propose_unbind(U, here(), reason="r")


def _press_option(option: str) -> InteractiveChoice:
    choice = _press(option)
    return choice.model_copy(update={"binding": InteractiveBinding(kind=PROJECT_DRAFT_SAVE_KIND, id=SLUG),
                                     "message_ref": MessageRef(platform="slack", channel_id=P2, message_id="1.2")})


async def test_the_fresh_button_saves_with_its_option_and_a_kept_message_shows_both_buttons(room):
    choice = ProjectDraftSaveChoice(room.saves, room.store, _Language(), _Localization())
    stored = await room.service.propose_model(U, here(), **model_args(offer_fresh_start=True))
    real = room.commands.switch_model

    async def down(*args, **kwargs):
        raise RuntimeError("store down")
    room.commands.switch_model = down
    kept = await choice.handle(_press_option(f"{stored.code}.fresh"), U, "a1")
    assert kept.keep_options and [o.label for o in kept.message.options] == ["Switch", "Switch and start fresh"]
    room.commands.switch_model = real
    done = await choice.handle(_press_option(f"{stored.code}.fresh"), U, "a1")
    assert done.note.startswith(f"Project `{SLUG}` runs on openai · eco from your next message")


async def test_each_change_is_the_project_channels_open_proposal_with_what_it_changes(room):
    head = "The current proposal here, posted to the owner and not taken yet: "
    await room.service.propose_module_attach(U, here(), module={"name": "learning", "params": []}, reason="r1")
    assert await room.service.open_proposal(U, here()) == f"{head}add module learning to project {SLUG} (why: r1)."
    await room.saves.save(U, "ab12")
    await room.service.propose_module_detach(U, here(), module="learning", reason="r2")
    assert await room.service.open_proposal(U, here()) == (
        f"{head}remove module learning from project {SLUG}; its files stay as plain files: mistakes.md, review.md; "
        "the state.md sections that leave at the next fold: Recurring mistakes (why: r2).")
    await room.service.propose_model(U, here(), **model_args(offer_fresh_start=True))
    shown = await room.service.open_proposal(U, here())
    assert shown.startswith(f"{head}switch project {SLUG} from claude · balanced · medium to openai · eco")
    assert "x0.05 the main setting's price; a second button also starts fresh)" in shown
    assert shown.endswith("trade-off: Plainer answers, a twentieth of the price.).")
    await room.service.propose_unbind(U, here(), reason="r3")
    assert await room.service.open_proposal(U, here()) == f"{head}unbind this channel from project {SLUG} (why: r3)."


async def test_a_fresh_switch_waits_for_its_fold_and_a_second_click_on_the_draft_does_nothing(room):
    queue, tasks = make_task_queue()
    room.commands._folds = ProjectFoldScheduler(queue, room.store)
    stored = await room.service.propose_model(U, here(), **model_args(offer_fresh_start=True))
    saved = await room.saves.save(U, stored.code, FRESH_START)
    assert saved.reply.messages() == (M.PROJECT_MODEL_SWITCHED_FRESH,)
    waiting = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
    project = await room.store.get_project(U, SLUG)
    assert (project.execution.provider, project.pending_execution) == ("claude", waiting)
    for option in (FRESH_START, None):
        with pytest.raises(ProjectDraftRefused) as refused:
            await room.saves.save(U, stored.code, option)
        assert refused.value.reason is SaveRefusal.NOT_FOUND
    assert (await room.store.get_project(U, SLUG)).pending_execution == waiting
    assert [b["trigger"] for t, b in tasks.worker_tasks() if t == "project_fold"] == ["new"]


async def test_a_plain_switch_while_a_fresh_one_waits_replaces_it(room):
    queue, tasks = make_task_queue()
    room.commands._folds = ProjectFoldScheduler(queue, room.store)
    fresh = await room.service.propose_model(U, here(), **model_args(offer_fresh_start=True))
    await room.saves.save(U, fresh.code, FRESH_START)
    plain = await room.service.propose_model(U, here(), **model_args(tier="performance", reason="Harder work now.",
                                                                       trade_off="A higher price for deeper answers."))
    saved = await room.saves.save(U, plain.code)
    assert saved.reply.messages() == (M.PROJECT_MODEL_SWITCHED,)
    project = await room.store.get_project(U, SLUG)
    assert (project.execution, project.pending_execution) == (
        ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE), None)


# ------------------------------------------------------------------------------------------------ the owner's close
# (proposed in the project's own channel or by name in the main chat; a bind of a closed project reopens it)

from datetime import datetime, timezone  # noqa: E402

from src.domain.project import ProjectArchive  # noqa: E402
from tests.support.project_management_world import MAIN, PACKAGES  # noqa: E402

CLOSED_ON = datetime(2026, 11, 20, 9, 30, tzinfo=timezone.utc)


@pytest.fixture
async def closing(room):
    """`room` whose saves take every kind, the close among them, and whose close is stamped CLOSED_ON."""
    room.saves = ProjectDraftService(room.drafts, {k: room.service for k in ProjectDraftKind})
    room.commands._clock = lambda: CLOSED_ON
    return room


def _with_status(status: str) -> str:
    """The goal's state.md as after a fold: its Passport carries a status line."""
    head = "## Passport\nWritten by code at the first fold."
    skeleton = PACKAGES.types["goal"].skeleton["state.md"]
    assert head in skeleton
    return skeleton.replace(head, f"## Passport\nname: {SLUG}\ntype: goal\nstatus: {status}\nlast fold: 2026-11-10")


async def test_a_close_is_proposed_in_the_projects_channel_or_by_name_in_the_main_chat(closing):
    here_one = await closing.service.propose_close(U, here(), outcome="reached", reason="You planted the bed.")
    payload = here_one.draft.payload
    assert (here_one.draft.kind, payload.outcome, payload.channel_id) == (ProjectDraftKind.ARCHIVE, "reached", P2)
    assert await closing.drafts.current_proposal(U, "slack:C0PROJ2") == here_one.code
    assert await closing.service.open_proposal(U, here()) == (
        "The current proposal here, posted to the owner and not taken yet: close project herb-bed as reached (why: "
        "You planted the bed.).")
    by_name = await closing.service.propose_close(U, primary(), outcome="dropped", reason="You gave it up.", slug=SLUG)
    assert (by_name.draft.payload.outcome, by_name.draft.payload.channel_id) == ("dropped", None)
    assert await closing.drafts.current_proposal(U, "slack:D0DM1") == by_name.code


@pytest.mark.parametrize("place, over, fragment", [
    (unbound(), {}, "never in a channel bound to nothing"),
    (here(), {"slug": "pond-plan"}, "only that project is closed"),
    (primary(), {}, "name the project to close"),
    (primary(), {"slug": "pond-plan"}, "no project named pond-plan"),
    (here(), {"outcome": "closed"}, r"does not close a goal; one of \['reached', 'dropped'\]"),
    (here(), {"outcome": "active"}, "does not close a goal"),
    (here(), {"reason": " "}, "reason must say something"),
    (primary(), {"slug": SLUG, "reason": " "}, "reason must say something"),
    (here(), {"reason": INJECTION}, "reason was flagged"),
])
async def test_a_close_the_code_refuses_stores_nothing(closing, place, over, fragment):
    args = {"outcome": "reached", "reason": "r", **over}
    with pytest.raises(ProjectDraftRejected, match=fragment):
        await closing.service.propose_close(U, place, **args)
    assert closing.stored_drafts() == {}


async def test_an_area_closes_as_closed_and_only_so(world):
    await world.sessions.create_project(U, "garden-plan", "area", MAIN)
    stored = await world.service.propose_close(U, primary(), outcome="closed", reason="You stopped keeping this area.",
                                               slug="garden-plan")
    assert stored.draft.payload.outcome == "closed"
    with pytest.raises(ProjectDraftRejected, match=r"does not close a area; one of \['closed'\]"):
        await world.service.propose_close(U, primary(), outcome="reached", reason="r2", slug="garden-plan")


async def test_saving_a_close_records_it_frees_the_channel_and_queues_the_last_fold(closing):
    queue, tasks = make_task_queue()
    closing.commands._folds = ProjectFoldScheduler(queue, closing.store)
    stored = await closing.service.propose_close(U, here(), outcome="reached", reason="You planted the bed.")
    saved = await closing.saves.save(U, stored.code)
    assert saved.reply.messages() == (M.PROJECT_CLOSED,)
    project = await closing.store.get_project(U, SLUG)
    assert (project.archived, project.bound_channel) == (ProjectArchive(outcome="reached", archived_at=CLOSED_ON), None)
    assert await closing.adapter.get(P2) is None
    assert [b["trigger"] for t, b in tasks.worker_tasks() if t == "project_fold"] == ["close"]


async def test_a_close_from_the_main_chat_frees_the_projects_channel(closing):
    stored = await closing.service.propose_close(U, primary(), outcome="dropped", reason="You gave it up.", slug=SLUG)
    saved = await closing.saves.save(U, stored.code)
    assert saved.reply.messages() == (M.PROJECT_CLOSED_FOLD_NOT_QUEUED,)          # no fold scheduler in this world
    assert (await closing.store.get_project(U, SLUG)).archived.outcome == "dropped"
    assert (await closing.adapter.get(P2), (await closing.store.get_project(U, SLUG)).bound_channel) == (None, None)


async def test_a_close_while_a_fold_is_pending_keeps_the_proposal_for_another_press(closing):
    stored = await closing.service.propose_close(U, here(), outcome="reached", reason="r")
    await _pending(closing)
    with pytest.raises(ProjectDraftRefused) as refused:
        await closing.saves.save(U, stored.code)
    assert refused.value.reason is SaveRefusal.UNAVAILABLE and f"u1:{stored.code}" in closing.stored_drafts()
    assert refused.value.reply.messages() == (M.PROJECT_CHANGE_FOLD_PENDING,)
    project = await closing.store.get_project(U, SLUG)
    assert (project.archived, await closing.adapter.get(P2)) == (None, project_binding(P2))


async def test_a_save_after_a_crash_past_the_close_finishes_the_rest(closing):
    stored = await closing.service.propose_close(U, here(), outcome="reached", reason="r")
    first = ProjectArchive(outcome="reached", archived_at=CLOSED_ON.replace(hour=8))
    await closing.store.archive_project(U, SLUG, first)               # the close stood; the steps after it did not run
    saved = await closing.saves.save(U, stored.code)
    assert saved.reply.messages() == (M.PROJECT_CLOSED_FOLD_NOT_QUEUED,)
    project = await closing.store.get_project(U, SLUG)
    assert (project.archived, project.bound_channel, await closing.adapter.get(P2)) == (first, None, None)


async def test_a_closed_project_is_changed_by_nothing_and_its_name_stays_taken(closing):
    stored = await closing.service.propose_close(U, here(), outcome="reached", reason="r")
    await closing.saves.save(U, stored.code)
    with pytest.raises(ProjectDraftRejected, match="is closed; nothing of it is changed here"):
        await closing.service.propose_unbind(U, here(), reason="r2")
    with pytest.raises(ProjectDraftRejected, match="closed already, as reached"):
        await closing.service.propose_close(U, primary(), outcome="dropped", reason="r3", slug=SLUG)
    with pytest.raises(ProjectDraftRejected, match="already has a closed project named herb-bed .*propose_bind "
                                                   "reopens it"):
        await closing.service.propose_new_project(U, unbound(), **new_args())
    with pytest.raises(ProjectDraftRejected, match="already has a closed project named herb-bed .*choose another"):
        await closing.service.propose_new_project(U, primary(), **new_args())


async def test_a_closed_project_reads_as_closed_and_lists_apart(closing):
    await closing.existing("pond-plan")
    stored = await closing.service.propose_close(U, here(), outcome="reached", reason="r")
    await closing.saves.save(U, stored.code)
    assert (await closing.service.project_view(U, primary(), SLUG)).startswith(
        f"Project {SLUG} (closed on 2026-11-20 as reached): type goal;")
    assert await closing.service.project_view(U, unbound(), SLUG) == (
        f"Project {SLUG}: type goal. In a channel bound to nothing only that it exists and its type are read. It is "
        "closed; binding it here reopens it.")
    assert await closing.service.projects_view(U, primary()) == (
        "The owner's projects:\n- pond-plan: no description yet; type goal; modules: none; channel: no channel\n"
        "Closed projects (their names stay taken; binding one to a channel reopens it):\n"
        f"- {SLUG}: no description yet; type goal (closed on 2026-11-20 as reached)")


async def test_the_close_sets_the_passports_status_and_a_reopen_sets_it_back(world):
    world.saves = ProjectDraftService(world.drafts, {k: world.service for k in ProjectDraftKind})
    state = _with_status("active")
    await world.sessions.create_project(U, SLUG, "goal", MAIN, state_snapshot=state)
    world.ws.seed(U, f"projects/{SLUG}/state.md", state)
    stored = await world.service.propose_close(U, primary(), outcome="reached", reason="r", slug=SLUG)
    await world.saves.save(U, stored.code)
    closed = _with_status("reached")
    assert (world.files()[f"projects/{SLUG}/state.md"], await world.store.get_state_snapshot(U, SLUG)) == (
        closed, closed)

    bind = await world.service.propose_bind(U, unbound(), slug=SLUG, reason="The bed needs a second season.")
    assert bind.draft.payload.reopens is True
    assert await world.service.open_proposal(U, unbound()) == (
        "The current proposal here, posted to the owner and not taken yet: reopen the closed project herb-bed here "
        "(why: The bed needs a second season.).")
    saved = await world.saves.save(U, bind.code)
    assert M.PROJECT_REOPENED in saved.reply.messages()
    project = await world.store.get_project(U, SLUG)
    assert (project.archived, project.bound_channel, await world.adapter.get(P1)) == (None, P1, project_binding())
    assert (world.files()[f"projects/{SLUG}/state.md"], await world.store.get_state_snapshot(U, SLUG)) == (
        state, state)


async def test_a_bind_proposed_before_the_close_is_refused_at_the_click(closing):
    bind = await closing.service.propose_bind(U, unbound(), slug=SLUG, reason="The bed moves here.")
    close = await closing.service.propose_close(U, here(), outcome="dropped", reason="r")
    await closing.saves.save(U, close.code)
    with pytest.raises(ProjectDraftRefused) as refused:
        await closing.saves.save(U, bind.code)
    assert (refused.value.reason, refused.value.reply.messages()) == (SaveRefusal.STALE, (M.PROJECT_IS_ARCHIVED,))
    assert (await closing.store.get_project(U, SLUG)).archived is not None and await closing.adapter.get(P1) is None


# ------------------------------------------------------------------------------------------------ names beside the id

SHED, TRIP = "garden-shed", "coimbra-weekend"


async def _titled(world, slug, title, aliases=(), *, bound_channel=None, closed=False):
    """A project stored with names as given (no check: the checks are what the tests exercise)."""
    from datetime import datetime, timezone
    from src.domain.project import ProjectArchive
    await world.sessions.create_project(U, slug, "goal", world.main, title=title, aliases=list(aliases))
    if bound_channel is not None:
        await world.adapter.save(project_binding(bound_channel, U, slug))
        await world.store.set_bound_channel(U, slug, bound_channel)
    if closed:
        await world.store.archive_project(U, slug, ProjectArchive(
            outcome="reached", archived_at=datetime(2026, 12, 3, tzinfo=timezone.utc)))


async def _save(world, stored):
    """The owner's save of a stored proposal through the service's own applier."""
    draft = await world.drafts.get_draft(U, stored.code)
    return await world.service.apply(draft, stored.code)


async def test_a_new_project_carries_its_title_and_aliases_from_the_proposal_into_its_record(world):
    stored, _ = await world.service.propose_new_project(U, primary(), **new_args(
        slug=SHED, title="Garden shed", aliases=["shed", "Коїмбра"]))
    assert stored.draft.title == "Garden shed"
    assert (stored.draft.payload.title, stored.draft.payload.aliases) == ("Garden shed", ["shed", "Коїмбра"])
    reply = await _save(world, stored)
    assert reply.messages()[0] is M.PROJECT_CREATED_NO_CHANNEL
    record = await world.store.get_project(U, SHED)
    assert (record.slug, record.title, record.aliases) == (SHED, "Garden shed", ["shed", "Коїмбра"])


@pytest.mark.parametrize("over, refusal", [
    ({"title": "Coimbra"}, "'Coimbra' is already a name of project coimbra-weekend (closed; its names stay taken)"),
    ({"title": "Garden shed", "aliases": ["weekend in coimbra"]}, "is already a name of project coimbra-weekend"),
    ({"slug": "coimbra", "title": "Garden shed"}, "'coimbra' is already a name of project coimbra-weekend"),
    ({"title": "`shed`"}, "title holds a line break, a backtick, '<' or '>'"),
    ({"title": "Garden shed", "aliases": ["shed", "Shed"]}, "two aliases are the same name"),
])
async def test_a_new_projects_names_are_well_formed_and_no_name_of_another_project(world, over, refusal):
    await _titled(world, TRIP, "Weekend in Coimbra", ["Coimbra"], closed=True)
    with pytest.raises(ProjectDraftRejected) as refused:
        await world.service.propose_new_project(U, primary(), **new_args(**{"slug": SHED, **over}))
    assert refusal in str(refused.value)
    assert world.stored_drafts() == {}


async def test_a_name_another_project_took_after_the_proposal_refuses_the_save(world):
    stored, _ = await world.service.propose_new_project(U, primary(), **new_args(slug=SHED, title="Garden shed"))
    await _titled(world, TRIP, "Weekend in Coimbra", ["garden shed"])
    with pytest.raises(ProjectDraftRefused) as refused:
        await _save(world, stored)
    assert refused.value.reason is SaveRefusal.STALE
    assert refused.value.reply.messages() == (M.PROJECT_PROPOSAL_CHANGED,)
    assert await world.store.get_project(U, SHED) is None


async def test_a_project_is_found_by_its_title_or_an_alias_as_the_owner_says_it(world):
    await _titled(world, SHED, "Garden shed", ["the hut"])
    stored = await world.service.propose_bind(U, unbound(), slug="GARDEN SHED", reason="You said this is the shed.")
    assert (stored.draft.slug, stored.draft.title) == (SHED, "Garden shed")
    view = await world.service.project_view(U, primary(), "the hut")
    assert view.startswith("Project Garden shed (garden-shed); also called the hut: type goal;")
    assert ("- Garden shed (garden-shed); also called the hut: no description yet; type goal;"
            in await world.service.projects_view(U, primary()))


async def test_words_that_name_no_project_exactly_are_never_resolved_to_one(world):
    await _titled(world, SHED, "Garden shed")
    await _titled(world, "garden-beds", "Garden beds")
    view = await world.service.project_view(U, primary(), "garden")
    assert "no project is named exactly 'garden'" in view and "never pick one" in view
    assert "Garden shed (garden-shed)" in view and "Garden beds (garden-beds)" in view
    with pytest.raises(ProjectDraftRejected) as refused:          # others may read an unbound channel
        await world.service.propose_bind(U, unbound(), slug="garden", reason="You said this is for the garden.")
    assert "ask the owner for the project's exact name or title" in str(refused.value)
    assert "garden-shed" not in str(refused.value) and "garden-beds" not in str(refused.value)
    with pytest.raises(ProjectDraftRejected) as refused:
        await world.service.propose_close(U, primary(), outcome="reached", reason="You said it is done.",
                                          slug="garden")
    assert "Ask him which one" in str(refused.value)
    assert world.stored_drafts() == {}


async def test_a_rename_in_the_projects_channel_changes_its_names_and_nothing_else(world):
    await world.existing(bound_channel=P2)                                       # made before titles
    stored = await world.service.propose_rename(U, in_project(channel=P2), title="Herb bed", aliases=["herbs"],
                                                reason="You call it the herb bed.")
    payload = stored.draft.payload
    assert (stored.draft.kind, payload.title, payload.aliases, payload.previous_title, payload.channel_id) == (
        ProjectDraftKind.RENAME, "Herb bed", ["herbs"], None, P2)
    reply = await _save(world, stored)
    assert reply.messages() == (M.PROJECT_RENAMED,)
    assert reply.render(lambda m, f: en.UI_STRINGS[m.value].format(**f)) == (
        f"Project `{SLUG}` is now called «Herb bed»; the other names it answers to: herbs. Its files and its channel "
        "stay as they were.")
    record = await world.store.get_project(U, SLUG)
    assert (record.slug, record.title, record.aliases, record.bound_channel) == (SLUG, "Herb bed", ["herbs"], P2)
    assert (await world.bindings.get(P2)).project_slug == SLUG


async def test_a_rename_by_name_in_the_main_chat_keeps_the_aliases_left_out(world):
    await _titled(world, SHED, "Garden shed", ["shed"])
    stored = await world.service.propose_rename(U, primary(), title="Tool shed", aliases=None,
                                                reason="You call it the tool shed now.", slug="shed")
    await _save(world, stored)
    record = await world.store.get_project(U, SHED)
    assert (record.title, record.aliases) == ("Tool shed", ["shed"])


@pytest.mark.parametrize("place, slug, title, refusal", [
    ("unbound", None, "Tool shed", "never in a channel bound to nothing"),
    ("primary", "weekend in coimbra", "Tool shed", "is closed; its names stay as they are"),
    ("primary", "shed", "Garden shed", "already has exactly these names"),
    ("primary", "shed", "Coimbra", "is already a name of project coimbra-weekend (closed; its names stay taken)"),
    ("primary", None, "Tool shed", "name the project to rename"),
])
async def test_a_rename_is_refused_where_it_cannot_hold(world, place, slug, title, refusal):
    await _titled(world, SHED, "Garden shed", ["shed"])
    await _titled(world, TRIP, "Weekend in Coimbra", ["Coimbra"], closed=True)
    where = unbound() if place == "unbound" else primary()
    with pytest.raises(ProjectDraftRejected) as refused:
        await world.service.propose_rename(U, where, title=title, aliases=None, reason="You asked to rename it.",
                                           slug=slug)
    assert refusal in str(refused.value)


@pytest.mark.parametrize("between, reason", [
    ("renamed", "the project's names changed since the proposal"),
    ("closed", "the project was closed, and a closed project keeps its names"),
])
async def test_a_rename_saved_over_names_that_moved_on_is_refused_and_writes_nothing(world, between, reason):
    from datetime import datetime, timezone
    from src.domain.project import ProjectArchive
    await _titled(world, SHED, "Garden shed", ["shed"])
    stored = await world.service.propose_rename(U, primary(), title="Tool shed", aliases=["hut"],
                                                reason="You call it the tool shed now.", slug=SHED)
    if between == "renamed":
        await world.store.set_names(U, SHED, "Shed", [], expected_title="Garden shed", expected_aliases=["shed"])
    else:
        await world.store.archive_project(U, SHED, ProjectArchive(
            outcome="dropped", archived_at=datetime(2026, 12, 3, tzinfo=timezone.utc)))
    before = await world.store.get_project(U, SHED)
    with pytest.raises(ProjectDraftRefused) as refused:
        await _save(world, stored)
    assert refused.value.reason is SaveRefusal.STALE
    assert dict(refused.value.reply.lines[0][1]) == {"reason": reason}
    after = await world.store.get_project(U, SHED)
    assert (after.title, after.aliases) == (before.title, before.aliases)


# ------------------------------------------------------------------------------------------------ the description

from src.domain.project import NamesChange  # noqa: E402
from tests.support.redelivery_world import require  # noqa: E402

SHED_LINE = "A dry garden shed, standing and locking by June"
TRIP_LINE = "A weekend in Coimbra with the old town and the botanical garden"


async def _described(world, slug, title, description, *, bound_channel=None, closed=False):
    """A project stored with a title and a description (an older project: `description=None`), closed after."""
    await _titled(world, slug, title, bound_channel=bound_channel)
    if description is not None:
        require(await world.store.set_names(U, slug, title, [], expected_title=title, expected_aliases=[],
                                            description=description) is NamesChange.SET, "the description is set")
    if closed:
        await world.store.archive_project(U, slug, ProjectArchive(
            outcome="reached", archived_at=datetime(2026, 12, 3, tzinfo=timezone.utc)))


async def test_the_board_gives_each_project_one_line_with_its_description_or_says_it_has_none(world):
    await _described(world, SHED, "Garden shed", SHED_LINE, bound_channel=P2)
    await _described(world, "herb-bed", None, None)                                 # made before descriptions
    await _described(world, TRIP, "Weekend in Coimbra", TRIP_LINE, closed=True)
    await _described(world, "pond-plan", None, None, closed=True)
    assert await world.service.projects_view(U, primary()) == (
        "The owner's projects:\n"
        f"- Garden shed (garden-shed): {SHED_LINE}; type goal; modules: none; channel: <#{P2}>\n"
        "- herb-bed: no description yet; type goal; modules: none; channel: no channel\n"
        "Closed projects (their names stay taken; binding one to a channel reopens it):\n"
        f"- Weekend in Coimbra (coimbra-weekend): {TRIP_LINE}; type goal (closed on 2026-12-03 as reached)\n"
        "- pond-plan: no description yet; type goal (closed on 2026-12-03 as reached)")


async def test_get_project_shows_the_description_on_its_second_line_but_not_where_others_may_read(world):
    await _described(world, SHED, "Garden shed", SHED_LINE)
    await _described(world, "herb-bed", None, None)
    assert (await world.service.project_view(U, primary(), SHED)).split("\n")[1] == f"Description: {SHED_LINE}."
    assert (await world.service.project_view(U, primary(), "herb-bed")).split("\n")[1] == (
        "Description: no description yet.")
    assert SHED_LINE not in await world.service.project_view(U, unbound(), SHED)


async def test_a_new_project_carries_its_description_stripped_from_the_proposal_into_its_record(world):
    stored, _ = await world.service.propose_new_project(U, primary(), **new_args(
        slug=SHED, title="Garden shed", description=f"  {SHED_LINE} "))
    assert stored.draft.payload.description == SHED_LINE
    assert "described as: " + SHED_LINE in await world.service.open_proposal(U, primary())
    record_before = await world.store.get_project(U, SHED)
    await _save(world, stored)
    assert record_before is None and (await world.store.get_project(U, SHED)).description == SHED_LINE


async def test_the_same_new_project_with_another_description_is_another_proposal(world):
    await world.service.propose_new_project(U, primary(), **new_args(slug=SHED, title="Garden shed",
                                                                     description=SHED_LINE))
    other, _ = await world.service.propose_new_project(U, primary(), **new_args(
        slug=SHED, title="Garden shed", description="A garden shed for the tools"))
    assert other.draft.payload.description == "A garden shed for the tools"


@pytest.mark.parametrize("description, refusal", [
    ("", "description is empty"),
    ("A dry garden shed.\nThe roof before the rain.", "description holds a line break"),
    ("x" * 161, "description is 161 characters, over the cap of 160"),
])
async def test_a_malformed_description_refuses_the_proposal_and_stores_nothing(world, description, refusal):
    await _described(world, SHED, "Garden shed", None, bound_channel=P2)
    for propose in (
            lambda: world.service.propose_new_project(U, primary(), **new_args(slug="tool-hut", description=description)),
            lambda: world.service.propose_rename(U, primary(), title="Garden shed", aliases=None, slug=SHED,
                                                 reason="You described it.", description=description)):
        with pytest.raises(ProjectDraftRejected) as refused:
            await propose()
        assert refusal in str(refused.value)
    assert world.stored_drafts() == {}


async def test_a_description_flagged_by_the_security_check_is_refused(world):
    await _described(world, SHED, "Garden shed", None)
    with pytest.raises(ProjectDraftRejected):
        await world.service.propose_rename(U, primary(), title="Garden shed", aliases=None, slug=SHED,
                                           reason="You described it.", description=INJECTION[:150])
    assert world.stored_drafts() == {}


async def test_the_rename_proposal_sets_the_description_on_save_and_keeps_the_names(world):
    await _described(world, SHED, "Garden shed", None, bound_channel=P2)       # an older project: none yet
    stored = await world.service.propose_rename(U, in_project(SHED, P2), title="Garden shed", aliases=None,
                                                reason="It had no description yet.", description=SHED_LINE)
    payload = stored.draft.payload
    assert (payload.description, payload.previous_description, payload.title) == (SHED_LINE, None, "Garden shed")
    assert "and the description: " + SHED_LINE in await world.service.open_proposal(U, in_project(SHED, P2))
    reply = await _save(world, stored)
    assert reply.messages() == (M.PROJECT_RENAMED, M.PROJECT_DESCRIPTION_LINE)
    assert reply.render(lambda m, f: en.UI_STRINGS[m.value].format(**f)).endswith(f"Description: {SHED_LINE}")
    record = await world.store.get_project(U, SHED)
    assert (record.title, record.aliases, record.description, record.bound_channel) == (
        "Garden shed", [], SHED_LINE, P2)


async def test_a_rename_that_leaves_the_description_out_keeps_it(world):
    await _described(world, SHED, "Garden shed", SHED_LINE)
    stored = await world.service.propose_rename(U, primary(), title="Tool shed", aliases=None, slug=SHED,
                                                reason="You call it the tool shed now.")
    assert stored.draft.payload.description == stored.draft.payload.previous_description == SHED_LINE
    reply = await _save(world, stored)
    assert reply.messages() == (M.PROJECT_RENAMED,)
    record = await world.store.get_project(U, SHED)
    assert (record.title, record.description) == ("Tool shed", SHED_LINE)


async def test_the_same_description_is_offered_once_per_place_and_generation_and_an_unchanged_one_not_at_all(world):
    await _described(world, SHED, "Garden shed", SHED_LINE)
    with pytest.raises(ProjectDraftRejected, match="already has exactly these names and this description"):
        await world.service.propose_rename(U, primary(), title="Garden shed", aliases=None, slug=SHED,
                                           reason="r", description=f" {SHED_LINE} ")
    await world.service.propose_rename(U, primary(), title="Garden shed", aliases=None, slug=SHED,
                                       reason="Say what it is for.", description=TRIP_LINE)
    with pytest.raises(ProjectDraftRejected, match="already made here and the owner did not take it"):
        await world.service.propose_rename(U, primary(), title="Garden shed", aliases=None, slug=SHED,
                                           reason="Once more, in other words.", description=TRIP_LINE)
    assert len(world.stored_drafts()) == 1


async def test_a_description_saved_over_one_that_moved_on_is_refused_and_writes_nothing(world):
    await _described(world, SHED, "Garden shed", None)
    stored = await world.service.propose_rename(U, primary(), title="Garden shed", aliases=None, slug=SHED,
                                                reason="It had no description yet.", description=SHED_LINE)
    await world.store.set_names(U, SHED, "Garden shed", [], expected_title="Garden shed", expected_aliases=[],
                                description=TRIP_LINE)
    with pytest.raises(ProjectDraftRefused) as refused:
        await _save(world, stored)
    assert refused.value.reason is SaveRefusal.STALE
    assert dict(refused.value.reply.lines[0][1]) == {"reason": "the project's names changed since the proposal"}
    assert (await world.store.get_project(U, SHED)).description == TRIP_LINE



# ------------------------------------------------------------------------------------------------ project mode

from src.domain.project_mode import ProjectModeEntry  # noqa: E402
from src.services.project_draft_service import ProjectDraftService  # noqa: E402


async def test_a_new_goal_without_a_mode_or_with_another_types_mode_is_refused_and_stores_nothing(world):
    with pytest.raises(ProjectDraftRejected) as missing:
        await world.service.propose_new_project(U, unbound(), **new_args(mode=None))
    assert "needs its mode" in str(missing.value)
    with pytest.raises(ProjectDraftRejected) as wrong:
        await world.service.propose_new_project(U, unbound(), **new_args(mode="area-topic"))
    assert "not of a goal" in str(wrong.value)
    assert world.stored_drafts() == {}


async def test_a_new_goal_stores_its_mode_and_reason_and_a_different_mode_is_another_proposal(world):
    stored, _ = await world.service.propose_new_project(
        U, unbound(), **new_args(mode="goal-shaping", mode_reason="The shed is not specified yet."))
    assert (stored.draft.payload.mode, stored.draft.payload.mode_reason) == ("goal-shaping",
                                                                             "The shed is not specified yet.")
    again, _ = await world.service.propose_new_project(
        U, unbound(), **new_args(mode="goal-mapping", mode_reason="The way is unknown."))
    assert again.code != stored.code


async def test_the_save_of_a_new_goal_writes_its_first_mode_entry_with_the_proposal_code(world):
    await world.service.propose_new_project(
        U, unbound(), **new_args(mode="goal-shaping", mode_reason="The shed is not specified yet."))
    assert (await world.saves.save(U, "ab12")).outcome is SaveOutcome.APPLIED
    record = await world.store.get_project(U, SLUG)
    assert [(e.mode, e.generation, e.proposal) for e in record.modes] == [("goal-shaping", 0, "ab12")]
    assert record.mode == "goal-shaping"


async def test_a_draft_stored_before_modes_is_refused_at_the_save(world):
    stored, _ = await world.service.propose_new_project(U, unbound(), **new_args())
    old = stored.draft.model_copy(update={"payload": stored.draft.payload.model_copy(update={
        "mode": None, "mode_reason": None})})
    with pytest.raises(ProjectDraftRefused) as refused:
        await world.service.apply(old, stored.code)
    assert refused.value.reason is SaveRefusal.STALE
    assert await world.store.get_project(U, SLUG) is None


@pytest.fixture
async def moded(world):
    await world.existing(bound_channel=P2)
    await world.store.append_mode(
        U, SLUG, ProjectModeEntry(mode="goal-shaping", since=datetime(2026, 12, 1, tzinfo=timezone.utc), generation=0),
        expected_current=None)
    world.saves = ProjectDraftService(world.drafts, {ProjectDraftKind.MODE: world.service})
    return world


async def test_a_mode_proposal_is_stored_with_the_mode_it_read_and_its_save_appends_without_a_new_generation(moded):
    stored = await moded.service.propose_mode(U, in_project(channel=P2), mode="goal-dispatcher",
                                              reason="The result is now stated with its test.")
    assert (stored.draft.kind, stored.draft.payload.previous) == (ProjectDraftKind.MODE, "goal-shaping")
    before = await moded.store.get_project(U, SLUG)
    saved = await moded.saves.save(U, stored.code)
    assert saved.outcome is SaveOutcome.APPLIED and saved.reply.messages() == (M.PROJECT_MODE_SET,)
    after = await moded.store.get_project(U, SLUG)
    assert [(e.mode, e.proposal) for e in after.modes] == [("goal-shaping", None), ("goal-dispatcher", stored.code)]
    assert after.session.generation == before.session.generation


@pytest.mark.parametrize("place, mode, fragment", [
    (primary(), "goal-dispatcher", "only in that project's own channel"),
    (unbound(), "goal-dispatcher", "only in that project's own channel"),
    (in_project(channel=P2), "area-topic", "not of a goal"),
    (in_project(channel=P2), "goal-shaping", "already runs in mode"),
])
async def test_a_mode_proposal_the_code_refuses_stores_nothing(moded, place, mode, fragment):
    with pytest.raises(ProjectDraftRejected) as refused:
        await moded.service.propose_mode(U, place, mode=mode, reason="The work moved on.")
    assert fragment in str(refused.value)
    assert moded.stored_drafts() == {}


async def test_a_mode_save_after_another_change_landed_is_refused_and_writes_nothing(moded):
    stored = await moded.service.propose_mode(U, in_project(channel=P2), mode="goal-dispatcher", reason="Checkable now.")
    await moded.store.append_mode(
        U, SLUG, ProjectModeEntry(mode="goal-mapping", since=datetime(2026, 12, 2, tzinfo=timezone.utc), generation=0),
        expected_current="goal-shaping")
    with pytest.raises(ProjectDraftRefused) as refused:
        await moded.saves.save(U, stored.code)
    assert refused.value.reason is SaveRefusal.STALE
    assert (await moded.store.get_project(U, SLUG)).mode == "goal-mapping"


async def test_the_event_of_a_saved_mode_carries_both_modes_in_its_lines_and_its_frame(moded):
    from src.domain.project_draft_event import DraftEventResult, draft_event
    stored = await moded.service.propose_mode(U, in_project(channel=P2), mode="goal-dispatcher", reason="Checkable now.")
    event = draft_event(stored.draft, stored.code, DraftEventResult.DONE, "applied", "ok")
    assert (event.mode, event.previous_mode) == ("goal-dispatcher", "goal-shaping")
    assert "now runs in mode goal-dispatcher" in event.changes[0] and "instead of goal-shaping" in event.changes[0]
    assert "mode is now goal-dispatcher" in event.frame() and "before it was goal-shaping" in event.frame()


async def test_the_view_names_the_mode_and_its_history(moded):
    view = await moded.service.project_view(U, in_project(channel=P2), None)
    # The history names how each entry was confirmed in words, never by a code (owner rule: no draft codes).
    assert "mode: goal-shaping;" in view and (
        "Mode history: goal-shaping since 2026-12-01 (the owner's command) (oldest first; the last is in force).") in view



async def test_the_view_of_a_project_made_before_modes_says_it_has_none_yet(world):
    await world.existing(bound_channel=P2)
    view = await world.service.project_view(U, in_project(channel=P2), None)
    assert "; mode: none yet (made before projects had modes);" in view and "Mode history" not in view


async def test_the_view_reads_the_mode_history_oldest_first_with_the_last_in_force(moded):
    view = await moded.service.project_view(U, in_project(channel=P2), None)
    assert "Mode history: goal-shaping since 2026-12-01 (the owner's command) (oldest first; the last is in force)." in view
    assert "K7" not in view and "proposal " not in view.split("Mode history: ", 1)[1].split("\n", 1)[0]



async def test_a_saved_mode_names_the_project_by_its_title_then_its_id(moded):
    await moded.store.set_names(U, SLUG, "Herb bed", [], expected_title=None, expected_aliases=[])
    stored = await moded.service.propose_mode(U, in_project(channel=P2), mode="goal-dispatcher",
                                              reason="The result is now stated with its test.")
    saved = await moded.saves.save(U, stored.code)
    assert saved.reply.lines == ((M.PROJECT_MODE_SET, {"project": f"Herb bed (`{SLUG}`)", "mode": "goal-dispatcher"}),)


# ------------------------------------------------------------------------------------------------ a file handed over
# A project's run reads only its own folder (decision workspace_cases_root.md), so a workspace file an item names goes
# as a copy kept in the target's folder; a drive or chat file goes by its ref. The world's service gets the inbox
# with the copy (`InboxHandover`), as `build_project_drafts` wires it.

class _HandoverWorld(ManagementWorld):
    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        from src.ports.project_inbox_port import InboxHandover
        from src.services.project_management_service import ProjectManagementService
        from src.services.workspace_service import WorkspaceService
        workspace = WorkspaceService(self.ws)

        async def keep_copy(user_id: str, src: str, dst: str, origin: str):
            return await workspace.keep_copy_background(user_id, src, dst, origin=origin)

        old = self.service
        self.service = ProjectManagementService(
            store=old._store, packages=old._packages, drafts=old._drafts, commands=old._commands,
            bindings=old._bindings, notification_state=old._notification_state, security=old._security,
            catalogue=old._catalogue, main_setting=old._main_setting, code_source=old._code_source,
            inbox=InboxHandover(port=self.inbox, keep_copy=keep_copy))


@pytest.fixture
async def handover(kit_db):
    world = await _HandoverWorld(kit_db).start()
    await world.existing("garden-shed")
    await world.existing("kitchen-garden")
    world.ws.seed(U, "cases/coimbra-weekend.md", "Train to Coimbra on Friday.")
    world.ws.seed(U, "binary_files/felt-invoice.pdf", b"%PDF felt invoice")
    world.ws.seed(U, "references/voice-notes/2026-12-17-roof.md", "The roofer comes on Tuesday.",
                  origin="background:voice_note")
    return world


def _main_chat(turn: str = "slack:Ev1"):
    return inbox_sender(ProjectPlaceKind.PRIMARY, {"turn_id": turn}, U, "f")


async def _send(world, file_ref, sender=None, place=None, text="The felt came; lay it on a dry day."):
    return await world.service.send_to_inbox(U, "a1", place or primary(), sender or _main_chat(),
                                             project="garden-shed", text=text, file_ref=file_ref, quoted="")


async def _waiting(world, slug="garden-shed"):
    return await world.inbox.list_open(U, slug)


async def test_a_workspace_file_goes_as_a_copy_kept_in_the_projects_inbox_folder(handover):
    result = await _send(handover, "workspace:cases/coimbra-weekend.md")

    (item,) = await _waiting(handover)
    copy = item.file_ref.removeprefix("workspace:")
    assert copy == f"projects/garden-shed/inbox/{item.item_id[:8]}-coimbra-weekend.md"
    assert handover.ws.live_text(U, copy) == "Train to Coimbra on Friday."
    assert handover.ws.live_text(U, "cases/coimbra-weekend.md") == "Train to Coimbra on Friday."
    assert f"a copy kept in the project's folder, workspace:{copy}" in result


async def test_a_binary_goes_to_the_projects_files_and_outside_content_stays_marked(handover):
    from src.domain.workspace import is_outside_content
    await _send(handover, "workspace:binary_files/felt-invoice.pdf")
    await _send(handover, "workspace:references/voice-notes/2026-12-17-roof.md", text="The roofer comes on Tuesday.")

    refs = sorted(i.file_ref.removeprefix("workspace:") for i in await _waiting(handover))
    binary, outside = sorted(refs, key=lambda r: "/files/" not in r)
    assert binary.startswith("projects/garden-shed/files/") and binary.endswith("-felt-invoice.pdf")
    assert outside.startswith("projects/garden-shed/inbox/outside/") and is_outside_content(outside)


async def test_a_resend_reuses_the_copy(handover):
    await _send(handover, "workspace:cases/coimbra-weekend.md")
    again = await _send(handover, "workspace:cases/coimbra-weekend.md")

    (item,) = await _waiting(handover)
    copy = item.file_ref.removeprefix("workspace:")
    assert again.startswith("Tool note: already sent.")
    assert len(handover.ws.versions_of(U, copy)) == 1


async def test_a_missing_source_refuses_the_send(handover):
    with pytest.raises(InboxSendRefused, match=r"file_ref: workspace:cases/lisbon\.md does not exist; nothing was sent"):
        await _send(handover, "workspace:cases/lisbon.md")

    assert await _waiting(handover) == []


async def test_a_projects_run_cannot_hand_over_a_file_outside_its_own_folder(handover):
    sender = inbox_sender(ProjectPlaceKind.PROJECT,
                          {"turn_id": "slack:Ev2", "history_session_id": f"project:{U}:kitchen-garden"}, U, "f")

    with pytest.raises(InboxSendRefused, match="is outside projects/kitchen-garden/"):
        await _send(handover, "workspace:cases/coimbra-weekend.md", sender=sender,
                    place=in_project("kitchen-garden"))

    assert await _waiting(handover) == []
    assert not [p for (_, p) in handover.ws.objects if p.startswith("projects/garden-shed/")]


async def test_a_drive_ref_is_stored_as_given(handover):
    await _send(handover, "drive:od1:item-42")

    (item,) = await _waiting(handover)
    assert item.file_ref == "drive:od1:item-42"
    assert not [p for (_, p) in handover.ws.objects if p.startswith("projects/garden-shed/")]


async def test_a_send_refused_for_a_full_inbox_leaves_no_copy(handover):
    from src.domain.project_inbox import MAX_OPEN_ITEMS
    for n in range(MAX_OPEN_ITEMS):
        await _send(handover, None, text=f"Item {n} for the shed.")

    with pytest.raises(InboxSendRefused, match="items waiting"):
        await _send(handover, "workspace:cases/coimbra-weekend.md")

    assert not [p for (_, p) in handover.ws.objects if p.startswith("projects/garden-shed/")]


# ------------------------------------------------------------------------------------------------ a mode kept by a programme

def _goal_mode_kept(world):
    """The service's packages with the goal pack marked a coaching type whose programme keeps the mode
    (COACHING_PLATFORM_RFC §5.7; no shipped template sets the flags yet)."""
    from dataclasses import replace
    from src.domain.project_template import ProjectType
    packages = world.service._packages
    goal = packages.types[ProjectType.GOAL]
    kept = replace(goal, pack=replace(goal.pack, coaching=True, mode_owner="coaching"))
    world.service._packages = replace(packages, types={**packages.types, ProjectType.GOAL: kept})


async def test_a_mode_proposal_is_refused_where_the_programme_keeps_the_mode_and_stores_nothing(moded):
    _goal_mode_kept(moded)
    with pytest.raises(ProjectDraftRejected) as refused:
        await moded.service.propose_mode(U, in_project(channel=P2), mode="goal-dispatcher", reason="Checkable now.")
    assert "kept by its coaching programme" in str(refused.value)
    assert moded.stored_drafts() == {}


async def test_a_mode_save_is_refused_once_the_programme_keeps_the_mode_and_writes_nothing(moded):
    stored = await moded.service.propose_mode(U, in_project(channel=P2), mode="goal-dispatcher", reason="Checkable now.")
    _goal_mode_kept(moded)
    with pytest.raises(ProjectDraftRefused) as refused:
        await moded.saves.save(U, stored.code)
    assert refused.value.reason is SaveRefusal.STALE
    assert (await moded.store.get_project(U, SLUG)).mode == "goal-shaping"


async def test_a_projects_plan_checks_are_named_in_its_spend_only_once_one_was_paid_for(world, monkeypatch):
    pin_datetime(monkeypatch, management_module, datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc))
    await world.existing(bound_channel=P2)
    await world.store.record(ProjectBillingTag(U, SLUG, ProjectSpendKind.FOLD), 1.0, date(2026, 12, 10))
    before = await world.service.project_view(U, primary(), SLUG)
    assert "plan check" not in before
    assert "into the project's state, $1.00 in all, $1.00 in the last 7 days. An amount shown as" in before
    await world.store.record(ProjectBillingTag(U, SLUG, ProjectSpendKind.PLAN_CHECK), 0.5, date(2026, 11, 20))
    after = await world.service.project_view(U, primary(), SLUG)
    assert "$1.00 in all, $1.00 in the last 7 days; plan checks, where" in after
    assert "$0.50 in all, $0.00 in the last 7 days. An amount shown as" in after
