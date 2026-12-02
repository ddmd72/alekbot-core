"""ProjectManagementService (alek-ops design project_conversational_management.md, slice S1): where a turn is, the reads,
the proposals of a new project and of a bind, and the owner's save of them, in the world of
`tests/support/project_management_world.py`. Assertions are on what is stored and what the owner is answered."""
import pytest

from src.domain.channel_binding import ChannelBinding
from src.domain.exceptions import ProjectDraftRefused, ProjectDraftRejected
from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_choice import InteractiveChoice
from src.domain.messaging import MessageRef
from src.domain.project import ProjectExecutionSetting
from src.domain.project_command import ProjectReply
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind, SaveOutcome, SaveRefusal
from src.domain.project_draft_receipt import PROJECT_DRAFT_SAVE_KIND
from src.domain.project_owner_text import OwnerTextPayload
from src.domain.project_proposal import ProjectPlaceKind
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
    assert view.startswith(f"Project {SLUG}: type goal; modules: none; model: claude · balanced · medium (cost medium, "
                           f"x1 the main setting's price); channel: <#{P2}>; folds so far: 0; a fold is being written "
                           "now: no.")
    assert "Passport (as this session started):\n-" in view
    # A channel bound to nothing may be read by other people: only that the project exists and its type, never its
    # channel, model, Brief, Passport or next step.
    elsewhere = await world.service.project_view(U, unbound(), SLUG)
    assert elsewhere == (f"Project {SLUG}: type goal. In a channel bound to nothing only that it exists and its type "
                         "are read.")
    assert [part in elsewhere for part in (P2, "channel:", "model:", "Brief", "Passport", "Next step", "next step")] == [
        False] * 7
    assert "channel: this channel;" in await world.service.project_view(U, in_project(channel=P2), None)


async def test_the_state_sections_come_from_the_snapshot(world):
    await world.service.propose_new_project(U, primary(), **new_args())
    await world.saves.save(U, "ab12")
    view = await world.service.project_view(U, primary(), SLUG)
    assert f"Brief (as this session started):\n{BRIEF}" in view
    assert "model: openai · eco · low (cost low, x0.05 the main setting's price); channel: no channel" in view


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
        f"The owner's projects:\n- {SLUG}: type goal; modules: none; channel: <#{P2}>\n"
        "- pond-plan: type goal; modules: none; channel: no channel")
    assert "only in the owner's main chat." in await world.service.projects_view(U, unbound())
    assert f"read project {SLUG} instead" in await world.service.projects_view(U, in_project())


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


async def test_saving_a_new_project_from_the_main_chat_creates_it_without_a_channel(world):
    await world.service.propose_new_project(U, primary(), **new_args())
    saved = await world.saves.save(U, "ab12")
    assert saved.reply == ProjectReply.of(M.PROJECT_CREATED_NO_CHANNEL, slug=SLUG, template="goal + learning")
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
    assert outcome.note.startswith(f"Project `{SLUG}` (`goal + learning`) is created")
    assert not outcome.keep_options and await world.store.get_project(U, SLUG) is not None


async def test_a_click_that_may_pass_later_keeps_its_own_label(world):
    choice = ProjectDraftSaveChoice(world.saves, world.store, _Language(), _Localization())
    await world.service.propose_new_project(U, primary(), **new_args())

    async def boom(user_id, slug):
        raise RuntimeError("store down")
    world.store.get_project = boom
    outcome = await choice.handle(_press("ab12"), U, "a1")
    assert outcome.keep_options and [o.label for o in outcome.message.options] == ["Create without a channel"]
