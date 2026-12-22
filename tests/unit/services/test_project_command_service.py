"""ProjectCommandService (PROJECT_CHANNELS_RFC §5.6, §5.7 "Attaching"): `$project` over the real stores on one
evaluating Firestore fake (project store, channel bindings with their caching service, notification state, session
store), the real workspace service over the in-memory store, the real fold scheduler over the recording task queue, the
shipped packages, a recording hand-off route and an in-memory channel lookup. Assertions are on what is stored.

Default world: `u1`'s primary is the DM `D0DM1`; `C0PROJ1` and `C0PROJ2` are private channels with 4 members.
"""
import datetime as _dt
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List, Optional

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_channel_binding_adapter import FirestoreChannelBindingAdapter
from src.adapters.firestore_notification_state_adapter import FirestoreNotificationStateAdapter
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.firestore_session_store import FirestoreSessionStore
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.exceptions import WorkspaceRefused
from src.domain.chat_channel import ChannelInfo, ChannelVisibility
from src.domain.llm import Message, MessagePart
from src.domain.project import AttachedModule, PendingFold, ProjectExecutionSetting
from src.domain.project_command import ProjectReply, parse_project_command
from src.domain.project_files import ATTACH_ORIGIN, CODE_VIEW_PLACEHOLDER, CREATE_ORIGIN
from src.domain.project_spend import ProjectBillingTag, ProjectSpendKind
from src.domain.ui_messages import UIMessage
from src.domain.user import PerformanceTier
from src.ports.chat_channel_info_port import ChatChannelInfoPort
from src.services.channel_binding_service import ChannelBindingService
from src.services.channel_session_handoff import ChannelSessionHandoff
from src.services.project_command_service import ProjectCommandQueues, ProjectCommandService
from src.services.project_fold_scheduler import ProjectFoldScheduler
from src.services.project_session_service import ProjectSessionService
from src.services.workspace_service import WorkspaceService
from tests.support.recording_task_queue import make_task_queue
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED, thinking_effort="medium")
P1, P2, AGENT, DM = "C0PROJ1", "C0PROJ2", "C0AGENT", "D0DM1"
SLUG = "garden-plan"
M = UIMessage
# Every new Goal and Area is created with its materials catalogue, ahead of the modules chosen.
MATERIALS = AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use"]})
MATERIALS_LABEL = "catalogue:kind=materials,fields=ref,use"


class Lookup(ChatChannelInfoPort):
    def __init__(self) -> None:
        self.channels: Dict[str, ChannelInfo] = {}

    async def describe(self, channel_id: str) -> ChannelInfo:
        if channel_id not in self.channels:
            raise RuntimeError("channel_not_found")
        return self.channels[channel_id]


def info(channel_id: str, visibility=ChannelVisibility.PRIVATE, shared=False, members=4) -> ChannelInfo:
    return ChannelInfo(channel_id, visibility, shared, members)


class Bindings(FirestoreChannelBindingAdapter):
    """The real adapter; `before_bind` / `before_unbind` write a competing state through it right before the
    conditional write, i.e. between the service's read and its write."""
    before_bind = None
    before_unbind = None

    async def bind_if_absent(self, binding, *, replaceable_kind=None):
        if self.before_bind is not None:
            await self.before_bind(self)
        return await super().bind_if_absent(binding, replaceable_kind=replaceable_kind)

    async def unbind_if(self, channel_id, *, kind, owner=None, slug=None):
        if self.before_unbind is not None:
            await self.before_unbind(self, channel_id)
        return await super().unbind_if(channel_id, kind=kind, owner=owner, slug=slug)


def project_binding(channel_id=P1, owner="u1", slug=SLUG) -> ChannelBinding:
    return ChannelBinding(channel_id=channel_id, agent_type=BINDING_KIND_PROJECT, intent=BINDING_KIND_PROJECT,
                          created_by=owner, kind=BINDING_KIND_PROJECT, project_slug=slug)


def agent_binding(channel_id=P1) -> ChannelBinding:
    return ChannelBinding(channel_id=channel_id, agent_type="tutor", intent="tutor_chat", created_by="u1")


class World:
    def __init__(self, kit_db, *, folds: bool = True) -> None:
        self.db = kit_db(indexes=INDEXES_FILE)
        self.store = FirestoreProjectStore(self.db, "eval_projects")
        self.sessions = ProjectSessionService(self.store, draw_key=lambda: "amber-falcon-river")
        self.adapter = Bindings(self.db, SimpleNamespace(firestore_collection_prefix="eval_"))
        self.bindings = ChannelBindingService(self.adapter)
        self.ws = InMemoryWorkspaceStore()
        self.workspace = WorkspaceService(self.ws)
        self.chat_sessions = FirestoreSessionStore(self.db, collection_prefix="eval_")
        self.routed: List[List[str]] = []
        self.route_fails = False
        self.state = FirestoreNotificationStateAdapter(self.db, SimpleNamespace(
            user_notification_state_collection="eval_user_notification_state", firestore_collection_prefix="eval_"))
        self.lookup = Lookup()
        self.lookup.channels.update({P1: info(P1), P2: info(P2)})
        queue, self.tasks = make_task_queue()
        self.setting_fails = False
        self.service = ProjectCommandService(
            store=self.store, sessions=self.sessions, packages=PACKAGES, bindings=self.bindings,
            workspace=self.workspace, workspace_store=self.ws,
            queues=ProjectCommandQueues(folds=ProjectFoldScheduler(queue, self.store) if folds else None),
            handoff=ChannelSessionHandoff(self.chat_sessions, self._route, self._batch),
            notification_state=self.state, channel_info=self.lookup, main_setting=self._setting,
            new_id=lambda: "n1")

    async def _route(self, user_id: str, session_id: str, messages: List[Message]) -> None:
        if self.route_fails:
            raise RuntimeError("queue down")
        self.routed.append([m.parts[0].text for m in messages])

    @staticmethod
    async def _batch() -> int:
        return 10

    async def _setting(self, user_id: str) -> ProjectExecutionSetting:
        if self.setting_fails:
            raise RuntimeError("config down")
        return SETTING

    async def run(self, command: str, channel: str = P1, user: str = "u1", platform: str = "slack",
                  channel_type: str = "channel") -> ProjectReply:
        return await self.service.run(user, platform, channel, channel_type, parse_project_command(command))

    async def binding(self, channel: str = P1) -> Optional[ChannelBinding]:
        return await self.adapter.get(channel)

    def files(self, user: str = "u1") -> Dict[str, str]:
        return {path: self.ws.live_text(uid, path) for (uid, path) in self.ws.objects
                if uid == user and self.ws.live_text(uid, path) is not None}

    async def seed_chat(self, channel: str = P1, count: int = 2) -> None:
        messages = [Message(role="user", parts=[MessagePart(text=f"m{i}")], created_at=1_790_000_000.0 + i)
                    for i in range(count)]
        await self.chat_sessions.append_messages_batch(f"u1:{channel}", messages, owner_id="u1", raise_on_error=True)

    async def existing(self, bound_channel: Optional[str] = None) -> None:
        await self.sessions.create_project("u1", SLUG, "goal", SETTING)
        if bound_channel is not None:
            await self.adapter.save(project_binding(bound_channel))
            await self.store.set_bound_channel("u1", SLUG, bound_channel)


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.state.save_primary("u1", "slack", DM)
    return w


def fields(reply: ProjectReply, message: UIMessage) -> dict:
    return next(dict(f) for m, f in reply.lines if m is message)


# ------------------------------------------------------------------------------------------------ create

async def test_create_writes_the_files_the_record_and_the_binding_and_hands_off_the_channel(world):
    await world.seed_chat(count=2)
    reply = await world.run(f"project {SLUG} goal-dispatcher catalogue:kind=people,fields=role,contact learning")
    assert reply.messages() == (M.PROJECT_CREATED, M.PROJECT_MEMBERS, M.PROJECT_HISTORY_HANDED_OFF)
    assert fields(reply, M.PROJECT_CREATED) == {
        "slug": SLUG, "project": f"`{SLUG}`",
        "template": f"goal + {MATERIALS_LABEL} + catalogue:kind=people,fields=role,contact + learning"}
    assert fields(reply, M.PROJECT_MEMBERS) == {"count": "2"}
    assert fields(reply, M.PROJECT_HISTORY_HANDED_OFF) == {"count": "2"}
    folder = f"projects/{SLUG}/"
    files = world.files()
    assert sorted(files) == [folder + name for name in ("log.md", "materials.md", "mistakes.md", "people.md", "review.md",
                                                        "state.md")]
    assert all(e.origin == CREATE_ORIGIN for e in await world.ws.list("u1", folder))
    state = files[folder + "state.md"]
    assert state.index("## Recurring mistakes") < state.index("## Handoff")
    assert f"## Recurring mistakes\n{CODE_VIEW_PLACEHOLDER}" in state
    assert files[folder + "people.md"].startswith("# PE<n> · name · aliases · role · contact · description")
    assert await world.store.get_state_snapshot("u1", SLUG) == state
    project = await world.store.get_project("u1", SLUG)
    assert (project.template, project.execution, project.bound_channel) == ("goal", SETTING, P1)
    assert project.modules == [MATERIALS,
                               AttachedModule(name="catalogue", params={"kind": "people", "fields": ["role", "contact"]}),
                               AttachedModule(name="learning")]
    assert await world.binding() == project_binding()
    assert world.routed == [["m0", "m1"]]
    assert (await world.chat_sessions.load_session(f"u1:{P1}")).history == []


async def test_a_repeat_after_files_without_a_record_completes(world):
    await WorkspaceService(world.ws).write_background("u1", f"projects/{SLUG}/state.md", "half", origin=CREATE_ORIGIN)
    reply = await world.run(f"project {SLUG} goal-dispatcher")
    assert reply.messages()[0] is M.PROJECT_CREATED
    assert await world.store.get_project("u1", SLUG) is not None
    assert world.ws.live_text("u1", f"projects/{SLUG}/state.md") == "half"     # an earlier attempt's file is reused


@pytest.mark.parametrize("command, expected", [
    (f"project {SLUG}", M.PROJECT_TYPE_REQUIRED),
    (f"project {SLUG} work", M.PROJECT_TYPE_UNKNOWN),
    (f"project {SLUG} goal-dispatcher catalogue:kind=rules", M.PROJECT_CREATE_REFUSED),
    (f"project {SLUG} goal-dispatcher missing", M.PROJECT_CREATE_REFUSED),
    (f"project {SLUG} goal-dispatcher catalogue:kind=people,kind=sources", M.PROJECT_CREATE_REFUSED),
])
async def test_a_create_the_packages_refuse_writes_nothing(world, command, expected):
    reply = await world.run(command)
    assert reply.messages() == (expected,)
    assert (world.files(), await world.store.get_project("u1", SLUG), await world.binding()) == ({}, None, None)


async def test_the_type_lists_come_from_the_packages(world):
    # A type with modes lists its mode words after it: a goal, an area or a learning project is created by typing one
    # (RFC D19).
    assert fields(await world.run(f"project {SLUG}"), M.PROJECT_TYPE_REQUIRED)["types"] == (
        "`area` (`area-standard | area-topic`), "
        "`goal` (`goal-dispatcher | goal-engineer | goal-shaping | goal-mapping`), "
        "`learning` (`learning-words | learning-sentences | learning-grammar | learning-independent`)")
    assert world.service.usage_fields()["modules"] == "`catalogue:kind=…[,fields=…][,prefix=…]`, `learning`"


async def test_a_folder_holding_other_files_is_refused(world):
    world.ws.seed("u1", f"projects/{SLUG}/notes.md", "mine")
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages() == (M.PROJECT_FOLDER_TAKEN,)
    assert (await world.store.get_project("u1", SLUG), await world.binding()) == (None, None)


async def test_a_failed_setting_read_answers_check_failed_and_writes_nothing(world):
    world.setting_fails = True
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages() == (M.PROJECT_CHECK_FAILED,)
    assert (world.files(), await world.binding()) == ({}, None)


# ------------------------------------------------------------------------------------------------ bind checks

async def _no_primary(w: World) -> None:
    await w.state._primary_collection.document("u1").delete()


async def _primary_here(w: World) -> None:
    await w.state.save_primary("u1", "slack", P1)


async def _others_primary(w: World) -> None:
    await w.state.save_primary("u2", "slack", P1)


async def _public(w: World) -> None:
    w.lookup.channels[P1] = info(P1, ChannelVisibility.PUBLIC)


async def _shared_public(w: World) -> None:
    w.lookup.channels[P1] = info(P1, ChannelVisibility.PUBLIC, shared=True)


async def _group_dm(w: World) -> None:
    w.lookup.channels[P1] = info(P1, ChannelVisibility.GROUP_DM)


async def _dm_lookup(w: World) -> None:
    w.lookup.channels[P1] = info(P1, ChannelVisibility.DM, members=0)


async def _lookup_fails(w: World) -> None:
    del w.lookup.channels[P1]


async def _primary_read_fails(w: World) -> None:
    async def boom(*a, **k):
        raise RuntimeError("down")
    w.state.get_primary = boom


async def _reverse_read_fails(w: World) -> None:
    async def boom(*a, **k):
        raise RuntimeError("down")
    w.state.primary_users_of = boom


REFUSALS = [
    (_public, "channel", M.PROJECT_PUBLIC_REFUSED),
    (_shared_public, "channel", M.PROJECT_SHARED_REFUSED),
    (_group_dm, "channel", M.PROJECT_GROUP_DM_REFUSED),
    (_dm_lookup, "channel", M.PROJECT_DM_REFUSED),
    (None, "im", M.PROJECT_DM_REFUSED),
    (None, "mpim", M.PROJECT_DM_REFUSED),
    (_lookup_fails, "channel", M.PROJECT_CHECK_FAILED),
    (_no_primary, "channel", M.PROJECT_NO_PRIMARY_REFUSED),
    (_primary_here, "channel", M.PROJECT_PRIMARY_REFUSED),
    (_others_primary, "channel", M.PROJECT_OTHERS_PRIMARY_REFUSED),
    (_primary_read_fails, "channel", M.PROJECT_CHECK_FAILED),
    (_reverse_read_fails, "channel", M.PROJECT_CHECK_FAILED),
]
REFUSAL_IDS = ["public", "shared", "group-dm-mention", "dm-lookup", "im", "mpim", "lookup-fails", "no-primary",
               "primary-here", "others-primary", "primary-read-fails", "reverse-read-fails"]


@pytest.mark.parametrize("mode", ["create", "existing", "move"])
@pytest.mark.parametrize("setup, channel_type, expected", REFUSALS, ids=REFUSAL_IDS)
async def test_every_bind_refusal_writes_nothing(world, mode, setup, channel_type, expected):
    await world.seed_chat()
    if mode == "existing":
        await world.existing()
    elif mode == "move":
        await world.existing(bound_channel=P2)
    before = (await world.store.get_project("u1", SLUG), world.files(), await world.binding(P2))
    if setup is not None:
        await setup(world)
    reply = await world.run(f"project {SLUG} goal-dispatcher" if mode == "create" else f"project {SLUG}",
                            channel_type=channel_type)
    assert reply.messages() == (expected,)
    assert all(not f for _, f in reply.lines)                      # no id, name or count of anyone in the reply
    assert (await world.store.get_project("u1", SLUG), world.files(), await world.binding(P2)) == before
    assert await world.binding() is None
    assert world.routed == []


@pytest.mark.parametrize("setup, expected", [(_public, M.PROJECT_PUBLIC_REFUSED),
                                             (_no_primary, M.PROJECT_NO_PRIMARY_REFUSED)], ids=["public", "no-primary"])
async def test_an_already_bound_channel_that_is_no_longer_fit_stays_bound_and_says_so(world, setup, expected):
    await world.existing(bound_channel=P1)
    await setup(world)
    reply = await world.run(f"project {SLUG}")
    assert reply.messages() == (expected, M.PROJECT_STILL_BOUND)
    assert fields(reply, M.PROJECT_STILL_BOUND) == {"slug": SLUG}
    assert await world.binding() == project_binding()


async def test_a_bind_succeeds_once_the_primary_is_set(world):
    await _no_primary(world)
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages() == (M.PROJECT_NO_PRIMARY_REFUSED,)
    await world.state.save_primary("u1", "telegram", "777")      # a Telegram primary counts as set
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED


async def test_another_users_telegram_primary_with_the_same_id_does_not_refuse(world):
    await world.state.save_primary("u2", "telegram", P1)
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED


@pytest.mark.parametrize("stored, expected", [
    (agent_binding(), M.PROJECT_AGENT_CHANNEL_REFUSED),
    (project_binding(owner="u2", slug="demo-project"), M.PROJECT_NOT_OWNER),
    (project_binding(slug="demo-project"), M.PROJECT_CHANNEL_TAKEN),
], ids=["agent", "other-owner", "other-slug"])
async def test_a_channel_holding_another_binding_is_refused(world, stored, expected):
    await world.adapter.save(stored)
    reply = await world.run(f"project {SLUG} goal-dispatcher")
    assert reply.messages() == (expected,)
    assert (await world.binding(), await world.store.get_project("u1", SLUG), world.files()) == (stored, None, {})


async def test_a_failed_binding_read_answers_check_failed(world):
    async def boom(channel_id):
        raise RuntimeError("down")
    world.adapter.get = boom
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages() == (M.PROJECT_CHECK_FAILED,)
    assert world.files() == {}


# ------------------------------------------------------------------------------------------------ bind, move, already

async def test_bind_existing_writes_the_binding_and_the_record(world):
    await world.existing()
    reply = await world.run(f"project {SLUG}")
    assert reply.messages() == (M.PROJECT_BOUND, M.PROJECT_MEMBERS)
    assert await world.binding() == project_binding()
    assert (await world.store.get_project("u1", SLUG)).bound_channel == P1


async def test_move_unbinds_the_old_channel_and_writes_no_file(world):
    await world.existing(bound_channel=P2)
    reply = await world.run(f"project {SLUG}")
    assert reply.messages() == (M.PROJECT_MOVED, M.PROJECT_MEMBERS)
    assert fields(reply, M.PROJECT_MOVED)["old_channel"] == P2
    assert (await world.binding(P2), await world.binding()) == (None, project_binding())
    assert (await world.store.get_project("u1", SLUG)).bound_channel == P1
    assert world.files() == {}


async def test_already_bound_writes_no_binding_and_retries_the_hand_off(world):
    await world.existing(bound_channel=P1)
    await world.seed_chat(count=3)
    reply = await world.run(f"project {SLUG}")
    assert reply.messages() == (M.PROJECT_ALREADY_BOUND, M.PROJECT_MEMBERS, M.PROJECT_HISTORY_HANDED_OFF)
    assert world.routed == [["m0", "m1", "m2"]]


async def test_args_for_an_existing_project_are_ignored_and_said_so(world):
    await world.existing()
    reply = await world.run(f"project {SLUG} area-standard learning")
    assert reply.messages() == (M.PROJECT_BOUND, M.PROJECT_MEMBERS, M.PROJECT_ARGS_IGNORED)
    assert fields(reply, M.PROJECT_ARGS_IGNORED) == {"slug": SLUG, "template": "goal"}
    assert (await world.store.get_project("u1", SLUG)).modules == []


async def test_a_channel_with_only_the_owner_and_the_bot_has_the_no_members_line(world):
    world.lookup.channels[P1] = info(P1, members=2)
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages() == (M.PROJECT_CREATED, M.PROJECT_MEMBERS_NONE)


async def test_a_failed_hand_off_keeps_the_messages_and_says_so(world):
    await world.seed_chat()
    world.route_fails = True
    reply = await world.run(f"project {SLUG} goal-dispatcher")
    assert reply.messages()[-1] is M.PROJECT_HISTORY_HANDOFF_FAILED
    assert len((await world.chat_sessions.load_session(f"u1:{P1}")).history) == 2


# ------------------------------------------------------------------------------------------------ races

@pytest.mark.parametrize("competing, expected", [
    (agent_binding(), M.PROJECT_AGENT_CHANNEL_REFUSED),
    (project_binding(owner="u2", slug="demo-project"), M.PROJECT_NOT_OWNER),
    (project_binding(slug="demo-project"), M.PROJECT_CHANNEL_TAKEN),
], ids=["agent", "other-owner", "own-other-slug"])
async def test_a_binding_written_between_the_check_and_the_write_survives(world, competing, expected):
    await world.seed_chat()

    async def before(adapter):
        await adapter.save(competing)
    world.adapter.before_bind = before
    reply = await world.run(f"project {SLUG} goal-dispatcher")
    assert reply.messages() == (expected, M.PROJECT_LEFT_UNBOUND)
    assert await world.binding() == competing
    assert (await world.store.get_project("u1", SLUG)).bound_channel is None
    assert world.routed == []


async def test_the_same_project_bound_meanwhile_counts_as_bound(world):
    async def before(adapter):
        await adapter.save(project_binding())
    world.adapter.before_bind = before
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED
    assert (await world.store.get_project("u1", SLUG)).bound_channel == P1


async def test_a_move_whose_old_channel_was_rebound_meanwhile_leaves_it_and_binds_here(world):
    await world.existing(bound_channel=P2)

    async def before(adapter, channel_id):
        await adapter.save(agent_binding(P2))
    world.adapter.before_unbind = before
    reply = await world.run(f"project {SLUG}")
    assert reply.messages()[0] is M.PROJECT_BOUND
    assert (await world.binding(P2), await world.binding()) == (agent_binding(P2), project_binding())


async def test_a_move_that_then_loses_the_bind_leaves_the_project_unbound(world):
    await world.existing(bound_channel=P2)

    async def before(adapter):
        await adapter.save(agent_binding())
    world.adapter.before_bind = before
    reply = await world.run(f"project {SLUG}")
    assert reply.messages() == (M.PROJECT_AGENT_CHANNEL_REFUSED, M.PROJECT_LEFT_UNBOUND)
    assert (await world.binding(P2), (await world.store.get_project("u1", SLUG)).bound_channel) == (None, None)


async def test_a_bound_existing_project_losing_the_race_has_no_left_unbound_line(world):
    await world.existing()

    async def before(adapter):
        await adapter.save(agent_binding())
    world.adapter.before_bind = before
    assert (await world.run(f"project {SLUG}")).messages() == (M.PROJECT_AGENT_CHANNEL_REFUSED,)


async def test_a_binding_that_appeared_and_vanished_answers_check_failed(world):
    async def before(adapter):
        await adapter.save(agent_binding())
    world.adapter.before_bind = before
    real_get = world.adapter.get
    reads = []

    async def get(channel_id):
        reads.append(channel_id)
        return None if len(reads) > 1 else await real_get(channel_id)
    world.adapter.get = get
    reply = await world.run(f"project {SLUG} goal-dispatcher")
    assert reply.messages() == (M.PROJECT_CHECK_FAILED, M.PROJECT_LEFT_UNBOUND)


# ------------------------------------------------------------------------------------------------ add

async def _created(world: World, command: str = f"project {SLUG} goal-dispatcher") -> None:
    assert (await world.run(command)).messages()[0] is M.PROJECT_CREATED


async def test_add_writes_the_files_records_the_module_and_inserts_its_sections(world):
    await _created(world)
    reply = await world.run("project add learning")
    assert reply.messages() == (M.PROJECT_MODULE_ADDED,)
    assert fields(reply, M.PROJECT_MODULE_ADDED) == {"module": "learning", "slug": SLUG,
                                                     "files": "`mistakes.md`, `review.md`"}
    folder = f"projects/{SLUG}/"
    entries = {e.path: e for e in await world.ws.list("u1", folder)}
    assert entries[folder + "review.md"].origin == ATTACH_ORIGIN
    assert entries[folder + "state.md"].fire == "attach:n1"
    state = world.ws.live_text("u1", folder + "state.md")
    assert state.index("## Recurring mistakes") < state.index("## Handoff")
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, AttachedModule(name="learning")]


async def test_add_a_catalogue_takes_the_composed_prefix(world):
    await _created(world, f"project {SLUG} area-standard")
    reply = await world.run("project add catalogue:kind=sources,fields=url")
    assert fields(reply, M.PROJECT_MODULE_ADDED)["module"] == "catalogue:kind=sources,fields=url"
    assert world.ws.live_text("u1", f"projects/{SLUG}/sources.md").startswith("# SR<n> · name · aliases · url ·")


async def test_add_is_refused_while_a_fold_is_pending_and_writes_nothing(world):
    await _created(world)
    project = await world.store.get_project("u1", SLUG)
    await world.store.save_pending_fold("u1", SLUG, PendingFold(
        fold_id="fold-a", generation=0, active_from_seq=project.session.next_seq, kept_seqs=[], output={},
        stored_at=project.created_at))
    before = world.files()
    assert (await world.run("project add learning")).messages() == (M.PROJECT_ADD_FOLD_PENDING,)
    assert world.files() == before
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS]


async def test_add_is_refused_when_a_file_of_that_name_exists_and_writes_nothing(world):
    # S5 (alek-ops design project_conversational_management.md: adopt-on-reattach): a file at a module registry's path
    # is adopted when it reads as that registry, and refused naming the file and why when it does not ("mine" does not).
    await _created(world)
    world.ws.seed("u1", f"projects/{SLUG}/mistakes.md", "mine")
    reply = await world.run("project add learning")
    assert reply.messages() == (M.PROJECT_ADD_FILE_UNREADABLE,)
    found = fields(reply, M.PROJECT_ADD_FILE_UNREADABLE)
    assert set(found) == {"path", "reason"} and found["path"] == "mistakes.md" and "mine" in found["reason"]
    assert world.ws.live_text("u1", f"projects/{SLUG}/mistakes.md") == "mine"
    assert world.ws.live_text("u1", f"projects/{SLUG}/review.md") is None
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS]


async def test_add_reuses_a_file_an_earlier_attach_wrote(world):
    await _created(world)
    world.ws.seed("u1", f"projects/{SLUG}/review.md", "# earlier\n", origin=ATTACH_ORIGIN)
    assert (await world.run("project add learning")).messages() == (M.PROJECT_MODULE_ADDED,)
    assert world.ws.live_text("u1", f"projects/{SLUG}/review.md") == "# earlier\n"


async def test_add_with_a_state_that_keeps_changing_attaches_and_leaves_state_to_the_fold(world, caplog):
    await _created(world)
    path = f"projects/{SLUG}/state.md"
    real_read = world.ws.read

    async def read(user_id, p, *a, **k):
        blob = await real_read(user_id, p, *a, **k)
        if p == path:
            world.ws.seed(user_id, path, blob.data.decode() + "edited\n", origin="chat")
        return blob
    world.ws.read = read
    assert (await world.run("project add learning")).messages() == (M.PROJECT_MODULE_ADDED,)
    assert "## Recurring mistakes" not in world.ws.live_text("u1", path)
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, AttachedModule(name="learning")]
    assert "left to the next fold" in caplog.text


@pytest.mark.parametrize("command, expected", [
    ("project add missing", M.PROJECT_ADD_REFUSED),
    ("project add catalogue:kind=rules", M.PROJECT_ADD_REFUSED),
    ("project add catalogue:kind=people,kind=sources", M.PROJECT_ADD_REFUSED),
])
async def test_add_refused_by_the_composition_writes_nothing(world, command, expected):
    await _created(world)
    before = world.files()
    assert (await world.run(command)).messages() == (expected,)
    assert world.files() == before


async def test_add_twice_the_same_catalogue_kind_is_refused_by_the_prefix_clash(world):
    await _created(world)
    assert (await world.run("project add catalogue:kind=people")).messages() == (M.PROJECT_MODULE_ADDED,)
    reply = await world.run("project add catalogue:kind=persons,prefix=pe")
    assert reply.messages() == (M.PROJECT_ADD_REFUSED,)


@pytest.mark.parametrize("stored, expected", [
    (None, M.PROJECT_NOT_BOUND), (agent_binding(), M.PROJECT_NOT_BOUND),
    (project_binding(owner="u2"), M.PROJECT_NOT_OWNER), (project_binding(slug="missing"), M.PROJECT_NOT_BOUND),
], ids=["unbound", "agent", "other-owner", "no-record"])
@pytest.mark.parametrize("command", ["project add learning", "project", "project off"])
async def test_add_status_and_off_need_the_owners_project(world, stored, expected, command):
    if stored is not None:
        await world.adapter.save(stored)
    if command == "project off" and stored is not None and stored.is_project and stored.created_by == "u1":
        expected = M.PROJECT_UNBOUND_FOLD_NOT_QUEUED     # no record: no fold to request, the binding still goes
    assert (await world.run(command)).messages() == (expected,)


# ------------------------------------------------------------------------------------------------ off, status

async def test_off_requests_the_unbind_fold_then_unbinds_and_clears_the_record(world):
    await _created(world)
    assert (await world.run("project off")).messages() == (M.PROJECT_UNBOUND,)
    assert [body["trigger"] for task, body in world.tasks.worker_tasks() if task == "project_fold"] == ["unbind"]
    assert await world.binding() is None
    assert (await world.store.get_project("u1", SLUG)).bound_channel is None


async def test_off_without_a_fold_scheduler_says_the_fold_was_not_queued(kit_db):
    world = World(kit_db, folds=False)
    await world.state.save_primary("u1", "slack", DM)
    await _created(world)
    assert (await world.run("project off")).messages() == (M.PROJECT_UNBOUND_FOLD_NOT_QUEUED,)
    assert await world.binding() is None


async def test_off_in_a_channel_that_became_public_still_unbinds(world):
    await _created(world)
    await _public(world)
    await _no_primary(world)
    assert (await world.run("project off")).messages() == (M.PROJECT_UNBOUND,)
    assert await world.binding() is None


@pytest.mark.parametrize("meanwhile", [None, project_binding(slug="demo-project")], ids=["deleted", "moved"])
async def test_off_losing_the_binding_meanwhile_deletes_nothing(world, meanwhile):
    await _created(world)

    async def before(adapter, channel_id):
        await adapter.delete(channel_id)
        if meanwhile is not None:
            await adapter.save(meanwhile)
    world.adapter.before_unbind = before
    assert (await world.run("project off")).messages() == (M.PROJECT_NOT_BOUND,)
    assert await world.binding() == meanwhile


async def test_off_keeps_a_record_that_names_another_channel(world):
    await _created(world)
    await world.store.set_bound_channel("u1", SLUG, P2)
    assert (await world.run("project off")).messages() == (M.PROJECT_UNBOUND,)
    assert (await world.store.get_project("u1", SLUG)).bound_channel == P2


async def test_status_names_the_project_and_its_model(world):
    await _created(world, f"project {SLUG} goal-dispatcher learning")
    reply = await world.run("project")
    # The status now always ends with its spend line (design S6); nothing is counted for a project just created.
    assert reply.messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND_NONE)
    assert fields(reply, M.PROJECT_STATUS) == {"slug": SLUG, "project": f"`{SLUG}`",
                                               "template": f"goal + {MATERIALS_LABEL} + learning",
                                               "model": "claude · balanced · medium",
                                               "mode": ProjectReply.of(M.PROJECT_STATUS_MODE, mode="goal-dispatcher")}


SPEND_TODAY = _dt.datetime(2026, 12, 10, 12, 0, tzinfo=_dt.timezone.utc)
date = _dt.date


def _render(reply: ProjectReply, lang: str) -> str:
    from src.locales import en, es, fr, uk
    strings = {"en": en, "uk": uk, "fr": fr, "es": es}[lang].UI_STRINGS
    return reply.render(lambda message, f: strings[message.value].format(**f))


async def _spend(world, kind: ProjectSpendKind, amount: float, day: date) -> None:
    await world.store.record(ProjectBillingTag("u1", SLUG, kind), amount, day)


async def test_status_with_nothing_counted_yet_says_so(world):
    await _created(world)
    world.service._clock = lambda: SPEND_TODAY
    reply = await world.run("project")
    assert reply.messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND_NONE)


async def test_status_shows_the_week_the_total_since_counting_began_and_each_kind(world):
    await _created(world)
    world.service._clock = lambda: SPEND_TODAY
    await _spend(world, ProjectSpendKind.TURN, 2.0, date(2026, 12, 10))
    await _spend(world, ProjectSpendKind.KEEPALIVE, 0.5, date(2026, 12, 4))
    await _spend(world, ProjectSpendKind.FOLD, 1.0, date(2026, 12, 1))       # before the 7 days
    reply = await world.run("project")
    assert reply.messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND)
    assert fields(reply, M.PROJECT_SPEND) == {"week": "$2.50", "total": "$3.50", "since": "2026-12-01",
                                              "turns": "$2.00", "keepalive": "$0.50", "folds": "$1.00"}


async def test_status_shows_a_tiny_nonzero_amount_as_under_a_cent(world):
    await _created(world)
    world.service._clock = lambda: SPEND_TODAY
    await _spend(world, ProjectSpendKind.KEEPALIVE, 0.001, date(2026, 12, 10))
    assert fields(await world.run("project"), M.PROJECT_SPEND) == {
        "week": "<$0.01", "total": "<$0.01", "since": "2026-12-10", "turns": "$0.00", "keepalive": "<$0.01",
        "folds": "$0.00"}


async def test_status_without_a_readable_spend_still_answers(world, monkeypatch, caplog):
    await _created(world)

    async def broken(user_id, slug):
        raise RuntimeError("firestore down")
    monkeypatch.setattr(world.store, "get_spend", broken)
    assert (await world.run("project")).messages() == (M.PROJECT_STATUS,)
    assert "spend of garden-plan for u1 not read" in caplog.text


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
async def test_the_status_spend_line_renders_in_every_language(world, lang):
    await _created(world)
    world.service._clock = lambda: SPEND_TODAY
    none = _render(await world.run("project"), lang)
    await _spend(world, ProjectSpendKind.TURN, 2.0, date(2026, 12, 10))
    await _spend(world, ProjectSpendKind.FOLD, 0.001, date(2026, 12, 1))
    text = _render(await world.run("project"), lang)
    assert none.count("\n\n") == 1 and "{" not in none and "$" not in none.split("\n\n")[1]
    spend = text.split("\n\n")[1]
    assert "{" not in spend and "2026-12-01" in spend
    assert [spend.count(amount) for amount in ("$2.00", "<$0.01", "$0.00")] == [3, 1, 1]


# ------------------------------------------------------------------------------------------------ list, not yet

async def test_list_in_the_primary_names_every_project_and_its_channel(world):
    await _created(world)
    await world.sessions.create_project("u1", "demo-project", "area", SETTING)
    reply = await world.run("project list", channel=DM)
    assert reply.messages() == (M.PROJECT_LIST,)
    projects = fields(reply, M.PROJECT_LIST)["projects"]
    assert [dict(f) for _, f in projects.lines] == [
        {"slug": SLUG, "project": f"`{SLUG}`", "template": f"goal + {MATERIALS_LABEL}", "channel": f"<#{P1}>"},
        {"slug": "demo-project", "project": "`demo-project`", "template": "area",
         "channel": M.PROJECT_LIST_NO_CHANNEL}]


async def test_list_with_no_project_is_empty_and_works_from_a_telegram_primary(world):
    await world.state.save_primary("u1", "telegram", "777")
    reply = await world.run("project list", channel="777", platform="telegram")
    assert fields(reply, M.PROJECT_LIST)["projects"] is M.PROJECT_LIST_EMPTY


@pytest.mark.parametrize("channel", [P1, AGENT, "D0DM2"])
async def test_list_anywhere_but_the_primary_reads_no_project(world, channel):
    await _created(world)
    reads = []
    real = world.store.list_projects

    async def counted(user_id):
        reads.append(user_id)
        return await real(user_id)
    world.store.list_projects = counted
    assert (await world.run("project list", channel=channel)).messages() == (M.PROJECT_LIST_PRIMARY_ONLY,)
    assert reads == []


async def test_list_without_a_primary_says_so(world):
    await _no_primary(world)
    assert (await world.run("project list", channel=DM)).messages() == (M.PROJECT_LIST_NO_PRIMARY,)
    await _primary_read_fails(world)
    assert (await world.run("project list", channel=DM)).messages() == (M.PROJECT_CHECK_FAILED,)


@pytest.mark.parametrize("command, word", [("project model", "model"), ("project brief topic alpha", "brief"),
                                           ("project rules", "rules")])
async def test_a_reserved_word_answers_talk_instead_and_reads_nothing(world, command, word):
    reply = await world.run(command, channel="777", platform="telegram")
    assert reply.messages() == (M.PROJECT_TALK_INSTEAD,)
    assert fields(reply, M.PROJECT_TALK_INSTEAD) == {"word": word}


# ------------------------------------------------------------------------------------------------ workspace refusals

async def test_a_workspace_refusal_at_create_answers_its_reason_and_binds_nothing(world):
    world.ws.fail_next["put"] = [WorkspaceRefused("the workspace is full", reason="caps")]
    reply = await world.run(f"project {SLUG} goal-dispatcher")
    assert reply.messages() == (M.PROJECT_CREATE_REFUSED,)
    assert fields(reply, M.PROJECT_CREATE_REFUSED) == {"reason": "the workspace is full"}
    assert (await world.store.get_project("u1", SLUG), await world.binding()) == (None, None)


async def test_a_file_taken_meanwhile_at_create_answers_folder_taken(world):
    world.ws.before_put = [lambda: world.ws.seed("u1", f"projects/{SLUG}/log.md", "mine")]
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages() == (M.PROJECT_FOLDER_TAKEN,)
    assert (await world.store.get_project("u1", SLUG), await world.binding()) == (None, None)


async def test_a_workspace_refusal_or_a_file_taken_meanwhile_at_add_refuses_it(world):
    await _created(world)
    world.ws.fail_next["put"] = [WorkspaceRefused("the workspace is full", reason="caps")]
    assert (await world.run("project add learning")).messages() == (M.PROJECT_ADD_REFUSED,)
    world.ws.before_put = [lambda: world.ws.seed("u1", f"projects/{SLUG}/mistakes.md", "mine")]
    reply = await world.run("project add learning")
    assert reply.messages() == (M.PROJECT_ADD_FILE_EXISTS,)
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS]


@pytest.mark.parametrize("meanwhile, expected", [("fold", M.PROJECT_ADD_FOLD_PENDING), ("attach", M.PROJECT_ADD_CHANGED),
                                                  ("gone", M.PROJECT_NOT_BOUND)])
async def test_the_record_changing_before_the_attach_refuses_it(world, meanwhile, expected):
    await _created(world)
    real = world.store.attach_module

    async def attach(user_id, slug, module, *, expected_count):
        if meanwhile == "fold":
            project = await world.store.get_project(user_id, slug)
            await world.store.save_pending_fold(user_id, slug, PendingFold(
                fold_id="fold-a", generation=0, active_from_seq=project.session.next_seq, kept_seqs=[], output={},
                stored_at=project.created_at))
        elif meanwhile == "attach":
            await real(user_id, slug, AttachedModule(name="catalogue", params={"kind": "people"}),
                       expected_count=expected_count)
        else:
            slug = "missing"
        return await real(user_id, slug, module, expected_count=expected_count)
    world.store.attach_module = attach
    assert (await world.run("project add learning")).messages() == (expected,)
    assert "## Recurring mistakes" not in world.ws.live_text("u1", f"projects/{SLUG}/state.md")


async def test_add_with_no_state_file_or_the_sections_already_there_leaves_state_alone(world):
    await _created(world)
    path = f"projects/{SLUG}/state.md"
    world.ws.objects.pop(("u1", path))
    assert (await world.run("project add learning")).messages() == (M.PROJECT_MODULE_ADDED,)
    assert world.ws.live_text("u1", path) is None
    await world.run("project off")
    await _created(world, "project demo-project goal-dispatcher")
    path = "projects/demo-project/state.md"
    world.ws.seed("u1", path, "## Next step\nGo.\n\n## Recurring mistakes\nx\n\n## Handoff\nNothing.\n")
    generation = (await world.ws.read("u1", path)).entry.generation
    assert (await world.run("project add learning")).messages() == (M.PROJECT_MODULE_ADDED,)
    assert (await world.ws.read("u1", path)).entry.generation == generation


async def test_a_refused_state_write_at_add_is_logged_and_the_module_stays(world, caplog):
    await _created(world)

    async def refuse(*a, **k):
        raise WorkspaceRefused("state.md would pass its size limit", reason="size")
    world.workspace.replace_background = refuse
    assert (await world.run("project add learning")).messages() == (M.PROJECT_MODULE_ADDED,)
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, AttachedModule(name="learning")]
    assert "sections not inserted" in caplog.text


async def test_status_without_a_thinking_effort_shows_provider_and_tier(world):
    await world.sessions.create_project("u1", SLUG, "goal",
                                        ProjectExecutionSetting(provider="gemini", tier=PerformanceTier.ECO))
    await world.adapter.save(project_binding())
    assert fields(await world.run("project"), M.PROJECT_STATUS)["model"] == "gemini · eco"


# ------------------------------------------------------------------------------------------------ other users, off race

class _Users:
    def __init__(self, *ids: str) -> None:
        self.ids = ids

    async def list_users(self):
        return [SimpleNamespace(user_id=i) for i in self.ids]


async def _seed(world: World, user: str, channel: str, texts: List[str]) -> None:
    messages = [Message(role="user", parts=[MessagePart(text=t)], created_at=1_790_000_000.0 + i)
                for i, t in enumerate(texts)]
    await world.chat_sessions.append_messages_batch(f"{user}:{channel}", messages, owner_id=user, raise_on_error=True)


async def test_a_bind_hands_off_every_other_users_session_in_the_channel(world):
    world.service._handoff._users = _Users("u1", "u2", "u3")
    await _seed(world, "u2", P1, ["x0", "x1"])
    await _seed(world, "u2", P2, ["elsewhere"])
    await world.run(f"project {SLUG} goal-dispatcher")
    assert world.routed == [["x0", "x1"]]
    assert (await world.chat_sessions.load_session(f"u2:{P1}")).history == []
    assert len((await world.chat_sessions.load_session(f"u2:{P2}")).history) == 1


async def test_a_failing_hand_off_of_another_user_never_changes_the_owners_reply(world):
    world.service._handoff._users = _Users("u2")
    await _seed(world, "u2", P1, ["x0"])
    world.route_fails = True
    reply = await world.run(f"project {SLUG} goal-dispatcher")
    assert reply.messages()[:2] == (M.PROJECT_CREATED, M.PROJECT_MEMBERS)
    assert len((await world.chat_sessions.load_session(f"u2:{P1}")).history) == 1


async def test_off_that_loses_the_race_clears_the_channel_the_record_still_names(world):
    await _created(world)

    async def before(adapter, channel_id):
        await adapter.delete(channel_id)
        await adapter.save(project_binding(slug="demo-project"))
    world.adapter.before_unbind = before
    assert (await world.run("project off")).messages() == (M.PROJECT_NOT_BOUND,)
    assert (await world.store.get_project("u1", SLUG)).bound_channel is None


# ------------------------------------------------------------------------------------------------ visibility check off

async def test_without_a_channel_info_port_no_lookup_runs_and_the_reply_has_no_member_count(world):
    """The visibility check is off by default: a channel the lookup would refuse binds, and nothing about its readers
    is claimed."""
    await world.existing()
    world.lookup.channels[P1] = info(P1, ChannelVisibility.PUBLIC, shared=True)
    world.service._channel_info = None
    reply = await world.run(f"project {SLUG}")
    assert reply.messages() == (M.PROJECT_BOUND,)
    assert await world.binding() == project_binding()


async def test_without_a_channel_info_port_the_other_bind_rules_still_hold(world):
    await _primary_here(world)
    world.service._channel_info = None
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages() == (M.PROJECT_PRIMARY_REFUSED,)
    assert (await world.run(f"project {SLUG} goal-dispatcher", channel_type="mpim")).messages() == (M.PROJECT_DM_REFUSED,)


# ------------------------------------------------------------------------------------------------ the projects specialist's saves

from src.domain.project_proposal import NewProject  # noqa: E402

CHOSEN = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")
BRIEF = "Purpose: a herb bed by May.\nDone when: the bed is planted.\nOut of scope: -\nConstraints: -"


def new_project(project_type="goal", modules=()) -> NewProject:
    mode = {"goal": "goal-dispatcher", "area": "area-standard"}.get(project_type)
    return NewProject(project_type=project_type, modules=tuple(modules), brief=BRIEF, execution=CHOSEN, mode=mode)


async def test_bind_refusal_is_the_bind_checks_of_a_channel(world):
    assert await world.service.bind_refusal("u1", "slack", P1, "channel") is None
    assert (await world.service.bind_refusal("u1", "slack", DM, "im")).messages() == (M.PROJECT_DM_REFUSED,)
    assert (await world.service.bind_refusal("u1", "slack", "C0GONE", "channel")).messages() == (
        M.PROJECT_CHECK_FAILED,)          # the channel lookup failed: refused, never bound


async def test_create_here_writes_the_brief_and_the_chosen_execution_and_binds_the_channel(world):
    applied = await world.service.create_here("u1", "slack", P1, "channel", SLUG, new_project(
        modules=[AttachedModule(name="learning")]))
    assert applied.done and applied.reply.messages()[:2] == (M.PROJECT_CREATED, M.PROJECT_MEMBERS)
    project = await world.store.get_project("u1", SLUG)
    assert (project.execution, project.bound_channel, project.modules) == (CHOSEN, P1, [MATERIALS,
                                                                                         AttachedModule(name="learning")])
    state = world.files()[f"projects/{SLUG}/state.md"]
    assert f"## Brief\n{BRIEF}\n\n## Focus" in state
    assert await world.store.get_state_snapshot("u1", SLUG) == state
    assert await world.binding() == project_binding()


async def test_create_here_refuses_a_project_that_exists_by_then_and_binds_nothing(world):
    await world.existing()
    applied = await world.service.create_here("u1", "slack", P1, "channel", SLUG, new_project())
    assert not applied.done and applied.reply == ProjectReply.of(M.PROJECT_PROPOSAL_EXISTS, slug=SLUG)
    assert await world.binding() is None


async def test_create_here_in_a_channel_no_longer_fit_writes_nothing(world):
    world.lookup.channels[P1] = info(P1, visibility=ChannelVisibility.PUBLIC)
    applied = await world.service.create_here("u1", "slack", P1, "channel", SLUG, new_project())
    assert not applied.done and applied.reply.messages() == (M.PROJECT_PUBLIC_REFUSED,)
    assert (world.files(), await world.store.get_project("u1", SLUG)) == ({}, None)


async def test_create_here_after_a_failed_binding_read_is_a_check_failure(world):
    async def boom(channel_id):
        raise RuntimeError("down")
    world.adapter.get = boom
    applied = await world.service.create_here("u1", "slack", P1, "channel", SLUG, new_project())
    assert not applied.done and applied.reply.messages() == (M.PROJECT_CHECK_FAILED,)


async def test_create_unbound_creates_the_project_with_no_channel(world):
    applied = await world.service.create_unbound("u1", SLUG, new_project("area"))
    assert applied.done
    assert applied.reply == ProjectReply.of(M.PROJECT_CREATED_NO_CHANNEL, slug=SLUG, project=f"`{SLUG}`",
                                            template=f"area + {MATERIALS_LABEL}")
    project = await world.store.get_project("u1", SLUG)
    assert (project.template, project.execution, project.bound_channel) == ("area", CHOSEN, None)
    assert BRIEF in world.files()[f"projects/{SLUG}/state.md"]
    assert await world.binding() is None


@pytest.mark.parametrize("setup, expected", [
    ("exists", M.PROJECT_PROPOSAL_EXISTS), ("folder", M.PROJECT_FOLDER_TAKEN), ("type", M.PROJECT_TYPE_UNKNOWN)])
async def test_create_unbound_refusals_write_nothing_new(world, setup, expected):
    project_type = "goal"
    if setup == "exists":
        await world.existing()
    elif setup == "folder":
        world.ws.seed("u1", f"projects/{SLUG}/notes.md", "mine")
    else:
        project_type = "work"
    applied = await world.service.create_unbound("u1", SLUG, new_project(project_type))
    assert not applied.done and applied.reply.messages() == (expected,)
    assert f"projects/{SLUG}/state.md" not in world.files()


async def test_create_unbound_refuses_a_brief_the_type_has_no_section_for(world, monkeypatch):
    from src.services import project_command_service
    def no_section(state, template, brief):
        raise project_command_service.TemplateError("the type's state.md has no owner-only section for the brief")
    monkeypatch.setattr(project_command_service, "with_brief", no_section)
    applied = await world.service.create_unbound("u1", SLUG, new_project())
    assert not applied.done and applied.reply.messages() == (M.PROJECT_CREATE_REFUSED,)


async def test_bind_here_moves_an_existing_project_to_this_channel(world):
    await world.existing(bound_channel=P2)
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG)
    assert applied.done and applied.reply.messages()[0] is M.PROJECT_MOVED
    assert (await world.binding(P1), await world.binding(P2)) == (project_binding(), None)


async def test_bind_here_of_a_project_that_is_gone_is_refused(world):
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG)
    assert not applied.done and applied.reply == ProjectReply.of(M.PROJECT_PROPOSAL_NO_PROJECT, slug=SLUG)
    assert await world.binding() is None


@pytest.mark.parametrize("command, word", [("project model", "model"), ("project brief x", "brief"),
                                           ("project rules", "rules")])
async def test_model_brief_and_rules_tell_the_owner_to_say_what_he_wants_and_read_nothing(world, command, word):
    reply = await world.run(command, channel="777", platform="telegram")
    assert reply == ProjectReply.of(M.PROJECT_TALK_INSTEAD, word=word)


# ------------------------------------------------------------------------------------------------ changes of a project
# (alek-ops design project_conversational_management.md, S2-S5: the projects specialist's saves in the project's channel)

LEARNING = AttachedModule(name="learning")
PEOPLE = AttachedModule(name="catalogue", params={"kind": "people", "fields": ["role"]})


async def _pending(world: World) -> None:
    project = await world.store.get_project("u1", SLUG)
    await world.store.save_pending_fold("u1", SLUG, PendingFold(
        fold_id="fold-a", generation=0, active_from_seq=project.session.next_seq, kept_seqs=[], output={},
        stored_at=project.created_at))


async def test_add_module_here_runs_add_when_the_modules_are_the_ones_proposed_against(world):
    await _created(world)
    applied = await world.service.add_module_here("u1", P1, SLUG, LEARNING, [MATERIALS])
    assert applied.done and applied.reply.messages() == (M.PROJECT_MODULE_ADDED,)
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, LEARNING]
    again = await world.service.add_module_here("u1", P1, SLUG, PEOPLE, [MATERIALS])
    assert (again.done, again.reply.messages()) == (False, (M.PROJECT_PROPOSAL_MODULES_CHANGED,))


@pytest.mark.parametrize("channel, slug", [(P2, SLUG), (P1, "other-plan")])
async def test_a_change_saved_where_the_channel_no_longer_holds_the_project_writes_nothing(world, channel, slug):
    await _created(world)
    before = world.files()
    for applied in (await world.service.add_module_here("u1", channel, slug, LEARNING, []),
                    await world.service.detach_here("u1", channel, slug, LEARNING, [LEARNING]),
                    await world.service.switch_model("u1", channel, slug, SETTING, SETTING, fresh=False),
                    await world.service.unbind_here("u1", channel, slug)):
        assert (applied.done, applied.reply.messages()) == (False, (M.PROJECT_PROPOSAL_NOT_HERE,))
    assert world.files() == before and await world.binding() == project_binding()


async def test_add_module_here_while_a_fold_is_pending_asks_for_another_press(world):
    await _created(world)
    await _pending(world)
    applied = await world.service.add_module_here("u1", P1, SLUG, LEARNING, [MATERIALS])
    assert (applied.done, applied.reply.messages()) == (False, (M.PROJECT_CHANGE_FOLD_PENDING,))


async def test_detach_here_removes_the_module_and_keeps_its_files(world):
    await _created(world)
    await world.run("project add learning")
    files = world.files()
    applied = await world.service.detach_here("u1", P1, SLUG, LEARNING, [MATERIALS, LEARNING])
    assert applied.done and fields(applied.reply, M.PROJECT_MODULE_REMOVED) == {"module": "learning", "slug": SLUG}
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS]
    assert world.files() == files                                      # files and state.md untouched until the fold


@pytest.mark.parametrize("expected, module, message", [
    ([MATERIALS], LEARNING, M.PROJECT_PROPOSAL_MODULES_CHANGED),       # the list changed since the proposal
    ([MATERIALS, LEARNING], PEOPLE, M.PROJECT_PROPOSAL_MODULES_CHANGED),  # the module is not attached
])
async def test_detach_here_on_a_changed_list_writes_nothing(world, expected, module, message):
    await _created(world)
    await world.run("project add learning")
    applied = await world.service.detach_here("u1", P1, SLUG, module, expected)
    assert (applied.done, applied.reply.messages()) == (False, (message,))
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, LEARNING]


async def test_detach_here_while_a_fold_is_pending_or_racing_another_change_writes_nothing(world, monkeypatch):
    from src.domain.project import ModuleDetach
    await _created(world)
    await world.run("project add learning")
    await _pending(world)
    applied = await world.service.detach_here("u1", P1, SLUG, LEARNING, [MATERIALS, LEARNING])
    assert applied.reply.messages() == (M.PROJECT_CHANGE_FOLD_PENDING,)
    for outcome, message in ((ModuleDetach.CHANGED, M.PROJECT_PROPOSAL_MODULES_CHANGED),
                             (ModuleDetach.NO_PROJECT, M.PROJECT_PROPOSAL_NO_PROJECT)):
        async def detach(*args, outcome=outcome, **kwargs):
            return outcome
        monkeypatch.setattr(world.store, "detach_module", detach)
        assert (await world.service.detach_here("u1", P1, SLUG, LEARNING, [MATERIALS, LEARNING])).reply.messages() == (
            message,)
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, LEARNING]


async def test_a_reattach_adopts_the_module_files_that_still_read(world):
    await _created(world)
    await world.run("project add learning")
    folder = f"projects/{SLUG}/"
    world.ws.seed("u1", folder + "review.md", world.ws.live_text("u1", folder + "review.md") +
                  "Q1 · item · key · topic · 1 · 2026-12-03 · 2026-12-01 · pass · 0\n", origin="fold")
    await world.service.detach_here("u1", P1, SLUG, LEARNING, [MATERIALS, LEARNING])
    kept = world.ws.live_text("u1", folder + "review.md")
    reply = await world.run("project add learning")
    assert reply.messages() == (M.PROJECT_MODULE_ADDED,)
    assert world.ws.live_text("u1", folder + "review.md") == kept   # adopted, never overwritten
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, LEARNING]


async def test_a_reattach_refuses_a_module_file_that_does_not_read_and_names_why(world):
    await _created(world)
    world.ws.seed("u1", f"projects/{SLUG}/review.md", "free notes, not records\n", origin="chat")
    reply = await world.run("project add learning")
    assert reply.messages() == (M.PROJECT_ADD_FILE_UNREADABLE,)
    found = fields(reply, M.PROJECT_ADD_FILE_UNREADABLE)
    assert found["path"] == "review.md" and "free notes, not records" in found["reason"]
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS]


async def test_switch_model_sets_the_execution_now_with_the_notice_and_a_fresh_start_folds(world):
    await _created(world)
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
    applied = await world.service.switch_model("u1", P1, SLUG, eco, SETTING, fresh=False)
    assert applied.done and fields(applied.reply, M.PROJECT_MODEL_SWITCHED) == {"slug": SLUG, "model": "openai · eco"}
    project = await world.store.get_project("u1", SLUG)
    assert project.execution == eco
    assert [t for t, _ in world.tasks.worker_tasks() if t == "project_fold"] == []
    fresh = await world.service.switch_model("u1", P1, SLUG, SETTING, eco, fresh=True)
    assert fresh.reply.messages() == (M.PROJECT_MODEL_SWITCHED_FRESH,)
    assert [b["trigger"] for t, b in world.tasks.worker_tasks() if t == "project_fold"] == ["new"]


async def test_switch_model_from_a_setting_that_changed_meanwhile_writes_nothing(world):
    await _created(world)
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
    applied = await world.service.switch_model("u1", P1, SLUG, eco, eco, fresh=True)
    assert (applied.done, applied.reply.messages()) == (False, (M.PROJECT_PROPOSAL_MODEL_CHANGED,))
    assert (await world.store.get_project("u1", SLUG)).execution == SETTING
    assert world.tasks.worker_tasks() == []


async def test_switch_model_of_a_project_gone_meanwhile_is_refused(world, monkeypatch):
    await _created(world)

    async def gone(*args, **kwargs):
        return False
    monkeypatch.setattr(world.store, "set_execution", gone)
    applied = await world.service.switch_model("u1", P1, SLUG, SETTING.model_copy(update={"thinking_effort": None}),
                                               SETTING, fresh=False)
    assert applied.reply.messages() == (M.PROJECT_PROPOSAL_NO_PROJECT,)


async def test_switch_model_without_a_fold_scheduler_switches_without_folding(kit_db):
    world = World(kit_db, folds=False)
    await world.state.save_primary("u1", "slack", "D0DM1")
    await _created(world)
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
    applied = await world.service.switch_model("u1", P1, SLUG, eco, SETTING, fresh=True)
    # No fold can be queued: the switch applies at once and the owner is told the fresh start did not happen.
    assert applied.done and applied.reply == ProjectReply.of(M.PROJECT_MODEL_SWITCHED_NOT_FRESH, slug=SLUG,
                                                            model="openai · eco")
    project = await world.store.get_project("u1", SLUG)
    assert (project.execution, project.pending_execution) == (eco, None)


async def test_unbind_here_folds_then_unbinds_and_keeps_the_project(world):
    await _created(world)
    applied = await world.service.unbind_here("u1", P1, SLUG)
    assert applied.done and applied.reply.messages() == (M.PROJECT_UNBOUND,)
    assert await world.binding() is None and (await world.store.get_project("u1", SLUG)).bound_channel is None
    assert [b["trigger"] for t, b in world.tasks.worker_tasks() if t == "project_fold"] == ["unbind"]


async def test_a_project_change_after_a_failed_binding_read_is_a_check_failure(world):
    await _created(world)

    async def boom(channel_id):
        raise RuntimeError("down")
    world.adapter.get = boom
    applied = await world.service.unbind_here("u1", P1, SLUG)
    assert (applied.done, applied.reply.messages()) == (False, (M.PROJECT_CHECK_FAILED,))


async def test_a_change_of_a_project_whose_record_is_gone_is_refused(world, monkeypatch):
    await _created(world)

    async def none(*args):
        return None
    monkeypatch.setattr(world.store, "get_project", none)
    applied = await world.service.add_module_here("u1", P1, SLUG, LEARNING, [])
    assert applied.reply.messages() == (M.PROJECT_PROPOSAL_NO_PROJECT,)


async def test_a_fresh_switch_whose_fold_cannot_be_queued_switches_now_and_says_the_fresh_start_did_not_happen(
        world, monkeypatch):
    await _created(world)

    async def not_queued(*args, **kwargs):
        return False
    monkeypatch.setattr(world.service._folds, "request", not_queued)
    eco = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
    applied = await world.service.switch_model("u1", P1, SLUG, eco, SETTING, fresh=True)
    assert applied.done and applied.reply.messages() == (UIMessage.PROJECT_MODEL_SWITCHED_NOT_FRESH,)
    project = await world.store.get_project("u1", SLUG)
    assert (project.execution, project.pending_execution) == (eco, None)


MATERIALS = AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use"]})


@pytest.mark.parametrize("project_type, other", [("goal", "learning"), ("area", "catalogue:kind=glossary")])
async def test_every_new_goal_and_area_starts_with_its_materials_catalogue(world, project_type, other):
    mode = {"goal": "goal-dispatcher", "area": "area-standard"}[project_type]
    reply = await world.run(f"project {SLUG} {mode} {other}")
    assert reply.messages()[0] is M.PROJECT_CREATED
    project = await world.store.get_project("u1", SLUG)
    assert project.modules[0] == MATERIALS and len(project.modules) == 2
    materials = world.files()[f"projects/{SLUG}/materials.md"]
    assert materials.startswith("# MA<n> · name · aliases · ref · use · description")


async def test_a_proposal_naming_the_materials_catalogue_itself_is_not_doubled(world):
    own = AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use", "owner"]})
    applied = await world.service.create_unbound("u1", SLUG, new_project("goal", modules=(own,)))
    assert applied.done
    assert (await world.store.get_project("u1", SLUG)).modules == [own]


# ------------------------------------------------------------------------------------------------ the owner's close

from datetime import datetime, timezone  # noqa: E402

from src.domain.project import ProjectArchive  # noqa: E402

CLOSED = ProjectArchive(outcome="reached", archived_at=datetime(2026, 11, 20, 9, 30, tzinfo=timezone.utc))


async def test_close_records_it_frees_the_channel_and_queues_the_last_fold(world):
    await world.existing(bound_channel=P2)
    world.service._clock = lambda: CLOSED.archived_at
    applied = await world.service.close_project("u1", SLUG, "reached", channel_id=P2)
    assert applied.done and applied.reply == ProjectReply.of(M.PROJECT_CLOSED, slug=SLUG, project=f"`{SLUG}`",
                                                             outcome="reached")
    project = await world.store.get_project("u1", SLUG)
    assert (project.archived, project.bound_channel, await world.binding(P2)) == (CLOSED, None, None)
    assert [b["trigger"] for t, b in world.tasks.worker_tasks() if t == "project_fold"] == ["close"]


@pytest.mark.parametrize("bound, channel, message", [
    (P2, P1, M.PROJECT_PROPOSAL_NOT_HERE),             # the channel the close was proposed in no longer holds it
    (None, None, M.PROJECT_PROPOSAL_NO_PROJECT),       # proposed by name, the project is gone
])
async def test_a_close_that_finds_no_project_where_it_was_proposed_records_nothing(world, bound, channel, message):
    if bound is not None:
        await world.existing(bound_channel=bound)
    applied = await world.service.close_project("u1", SLUG, "reached", channel_id=channel)
    assert not applied.done and applied.reply.messages() == (message,)
    project = await world.store.get_project("u1", SLUG)
    assert project is None or project.archived is None
    assert world.tasks.worker_tasks() == []


async def test_a_closed_project_is_bound_by_no_command_and_changed_by_no_change(world):
    await world.existing(bound_channel=P2)
    await world.store.archive_project("u1", SLUG, CLOSED)        # closed, its channel not yet released
    reply = await world.run(f"project {SLUG}")
    assert reply == ProjectReply.of(M.PROJECT_IS_ARCHIVED, slug=SLUG)
    assert await world.binding(P1) is None
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG)
    assert not applied.done and applied.reply == ProjectReply.of(M.PROJECT_IS_ARCHIVED, slug=SLUG)
    added = await world.service.add_module_here("u1", P2, SLUG, AttachedModule(name="learning"), [])
    assert not added.done and added.reply == ProjectReply.of(M.PROJECT_PROPOSAL_ARCHIVED, slug=SLUG)
    assert (await world.store.get_project("u1", SLUG)).modules == []


async def test_a_reopen_binds_the_closed_project_and_says_it_was_reopened(world):
    await world.existing()
    await world.store.archive_project("u1", SLUG, CLOSED)
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG, reopen=True)
    assert applied.done and M.PROJECT_REOPENED in applied.reply.messages()
    project = await world.store.get_project("u1", SLUG)
    assert (project.archived, project.bound_channel, await world.binding(P1)) == (None, P1, project_binding())


async def test_list_names_the_closed_projects_apart_after_the_others(world):
    await _created(world)
    await world.sessions.create_project("u1", "demo-project", "area", SETTING)
    await world.store.archive_project("u1", "demo-project", CLOSED.model_copy(update={"outcome": "closed"}))
    reply = await world.run("project list", channel=DM)
    assert reply.messages() == (M.PROJECT_LIST, M.PROJECT_LIST_ARCHIVED)
    assert [dict(f) for _, f in fields(reply, M.PROJECT_LIST)["projects"].lines] == [
        {"slug": SLUG, "project": f"`{SLUG}`", "template": f"goal + {MATERIALS_LABEL}", "channel": f"<#{P1}>"}]
    assert [dict(f) for _, f in fields(reply, M.PROJECT_LIST_ARCHIVED)["projects"].lines] == [
        {"slug": "demo-project", "project": "`demo-project`", "template": "area", "outcome": "closed",
         "date": "2026-11-20"}]


async def test_list_with_only_closed_projects_says_none_is_open(world):
    await world.existing()
    await world.store.archive_project("u1", SLUG, CLOSED)
    reply = await world.run("project list", channel=DM)
    assert fields(reply, M.PROJECT_LIST)["projects"] is M.PROJECT_LIST_EMPTY
    assert reply.messages() == (M.PROJECT_LIST, M.PROJECT_LIST_ARCHIVED)


# ------------------------------------------------------------------------------------------------ names (title first)

CLOSED_AT = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)

def _rendered(reply: ProjectReply) -> str:
    from src.locales import en

    def text(message: UIMessage, values) -> str:
        return en.UI_STRINGS[message.value].format(**values)
    return reply.render(text)


async def test_a_titled_project_is_shown_title_first_and_an_untitled_one_by_its_id_alone(world):
    from src.domain.project import ProjectArchive
    from src.domain.project_proposal import NewProject
    shed = NewProject(project_type="goal", mode="goal-dispatcher", modules=(), brief="Purpose: a dry garden shed.", execution=SETTING,
                      title="Garden shed", aliases=("shed",))
    made = await world.service.create_unbound("u1", "garden-shed", shed)
    assert made.done and "Project Garden shed (`garden-shed`) (`goal + " in _rendered(made.reply)
    stored = await world.store.get_project("u1", "garden-shed")
    assert (stored.title, stored.aliases) == ("Garden shed", ["shed"])
    await world.sessions.create_project("u1", "herb-bed", "area", SETTING)          # made before titles
    trip = NewProject(project_type="goal", mode="goal-dispatcher", modules=(), brief="Purpose: a weekend away.", execution=SETTING,
                      title="Weekend in Coimbra")
    await world.service.create_unbound("u1", "coimbra-weekend", trip)
    await world.store.archive_project("u1", "coimbra-weekend", ProjectArchive(outcome="reached", archived_at=CLOSED_AT))
    listed = _rendered(await world.run("project list", channel=DM))
    assert "- Garden shed (`garden-shed`) (`goal + " in listed
    assert "- `herb-bed` (`area`) — " in listed                                    # byte for byte as before titles
    assert "- Weekend in Coimbra (`coimbra-weekend`) (`goal + " in listed


async def test_the_status_and_the_bind_reply_name_the_project_by_its_title(world):
    from src.domain.project_proposal import NewProject
    shed = NewProject(project_type="goal", mode="goal-dispatcher", modules=(), brief="Purpose: a dry garden shed.", execution=SETTING,
                      title="Garden shed")
    await world.service.create_unbound("u1", "garden-shed", shed)
    bound = await world.service.bind_here("u1", "slack", P1, "channel", "garden-shed")
    assert bound.done and "workroom of project Garden shed (`garden-shed`)" in _rendered(bound.reply)
    assert "This channel is the workroom of project Garden shed (`garden-shed`) (" in _rendered(
        await world.run("project"))


# ------------------------------------------------------------------------------------------------ the inbox
# PROJECT_INBOX_RFC A1 (the status says items wait, nothing is posted) and A5 (closing a project clears its inbox).

from unittest.mock import AsyncMock  # noqa: E402

def _with_inbox(world: World):
    from src.adapters.firestore_project_inbox import FirestoreProjectInbox
    inbox = FirestoreProjectInbox(world.db, "eval_projects")
    world.sessions._inbox = inbox
    return inbox


async def _waiting(inbox, n: int) -> None:
    from tests.support.project_inbox_items import inbox_item
    for k in range(n):
        await inbox.put(inbox_item(f"felt note {k}", slug=SLUG, sender_turn=f"chat:t{k}"))


async def test_status_says_how_many_items_wait_in_the_inbox(world):
    await _created(world)
    await _waiting(_with_inbox(world), 2)
    reply = await world.run("project")
    assert reply.messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND_NONE, M.PROJECT_INBOX_WAITING)
    assert fields(reply, M.PROJECT_INBOX_WAITING) == {"count": "2"}
    assert "New items wait in the inbox: 2." in _render(reply, "en")


async def test_status_has_no_inbox_line_when_nothing_waits_or_the_count_fails(world, monkeypatch, caplog):
    await _created(world)
    inbox = _with_inbox(world)
    assert (await world.run("project")).messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND_NONE)
    await _waiting(inbox, 1)
    monkeypatch.setattr(inbox, "open_count", AsyncMock(side_effect=RuntimeError("store down")))
    assert (await world.run("project")).messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND_NONE)
    assert any(r.levelname == "ERROR" and "not counted" in r.getMessage() for r in caplog.records)


async def test_close_drops_every_waiting_item_and_a_repeated_close_drops_nothing_more(world):
    await world.existing(bound_channel=P2)
    inbox = _with_inbox(world)
    await _waiting(inbox, 3)
    world.service._clock = lambda: CLOSED.archived_at
    assert (await world.service.close_project("u1", SLUG, "reached", channel_id=P2)).done
    docs = world.db.collection(f"eval_projects/u1:{SLUG}/project_inbox").docs
    assert {(d["state"], d["drop_reason"], d["dropped_at"]) for d in docs.values()} == {
        ("dropped", "project_closed", CLOSED.archived_at)}
    assert await inbox.open_count("u1", SLUG) == 0
    before = {k: dict(v) for k, v in docs.items()}
    await world.service.close_project("u1", SLUG, "reached", channel_id=None)   # a repeated press
    assert {k: dict(v) for k, v in world.db.collection(f"eval_projects/u1:{SLUG}/project_inbox").docs.items()} == before


async def test_a_failed_inbox_clear_is_logged_and_the_close_stands(world, monkeypatch, caplog):
    await world.existing(bound_channel=P2)
    inbox = _with_inbox(world)
    monkeypatch.setattr(inbox, "drop_all", AsyncMock(side_effect=RuntimeError("store down")))
    applied = await world.service.close_project("u1", SLUG, "reached", channel_id=P2)
    assert applied.done and (await world.store.get_project("u1", SLUG)).archived is not None
    assert any(r.levelname == "ERROR" and "not cleared" in r.getMessage() for r in caplog.records)


# ------------------------------------------------------------------------------------------------ project mode


async def test_a_goal_or_an_area_is_never_created_without_its_mode_and_nothing_is_written(world):
    reply = await world.run(f"project {SLUG} goal")
    assert reply.messages() == (M.PROJECT_MODE_REQUIRED,)
    assert fields(reply, M.PROJECT_MODE_REQUIRED)["modes"] == "`goal-dispatcher`, `goal-engineer`, `goal-shaping`, `goal-mapping`"
    assert (await world.run("project the-skoda area")).messages() == (M.PROJECT_MODE_REQUIRED,)
    assert world.files() == {} and await world.store.get_project("u1", SLUG) is None


async def test_a_mode_word_in_the_type_position_creates_the_project_with_that_first_entry(world):
    assert (await world.run(f"project {SLUG} goal-shaping")).messages()[0] is M.PROJECT_CREATED
    project = await world.store.get_project("u1", SLUG)
    assert (project.template, [(e.mode, e.generation, e.proposal) for e in project.modes]) == (
        "goal", [("goal-shaping", 0, None)])
    assert (await world.run("project the-skoda area-standard", channel=P2)).messages()[0] is M.PROJECT_CREATED
    assert (await world.store.get_project("u1", "the-skoda")).mode == "area-standard"


async def test_the_usage_lists_each_types_mode_words(world):
    assert "`goal` (`goal-dispatcher | goal-engineer | goal-shaping | goal-mapping`)" in world.service.usage_fields()["types"]


async def test_the_status_has_one_mode_sentence_per_case(world):
    """The mode in force; none yet with the type's modes for a record made before modes; nothing for a type
    without modes."""
    from src.domain.project import Project
    from src.services.project_command_service import ProjectCommandService
    await _created(world)
    moded = fields(await world.run("project"), M.PROJECT_STATUS)["mode"]
    assert moded.lines == ((M.PROJECT_STATUS_MODE, {"mode": "goal-dispatcher"}),)
    await world.sessions.create_project("u1", "garden-shed", "goal", SETTING)
    await world.adapter.save(project_binding(P2, slug="garden-shed"))
    await world.store.set_bound_channel("u1", "garden-shed", P2)
    unmoded = fields(await world.run("project", channel=P2), M.PROJECT_STATUS)["mode"]
    assert unmoded.lines == ((M.PROJECT_STATUS_NO_MODE, {
        "modes": "`goal-dispatcher`, `goal-engineer`, `goal-shaping`, `goal-mapping`"}),)
    work = Project.model_validate({**(await world.store.get_project("u1", "garden-shed")).model_dump(),
                                   "template": "work"})
    assert ProjectCommandService._status_mode(work).lines == ()



# ------------------------------------------------------------------------------------------------ the tutor binding

def _with_tutor(world):
    from src.adapters.firestore_user_repo import FirestoreUserRepository
    from src.composition.coaching_setup import learning_lifecycle
    from src.services.coaching_types.learning.tutor_binding_service import TutorBindingService
    users = FirestoreUserRepository(world.db, SimpleNamespace(domain_users_collection="eval_users",
                                                              is_production=False), None)
    # The binding a close releases reaches the service as Learning's part of hook 5, as composition wires it (P8).
    world.service._lifecycle = learning_lifecycle(TutorBindingService(users))
    return users


async def test_a_close_releases_the_tutor_binding_that_names_the_project_and_no_other(world):
    from src.domain.user import UserProfile
    users = _with_tutor(world)
    await users.create_user(UserProfile(user_id="u1", account_id="a1", display_name="Learner", email="learner@example.com"))
    await world.existing(bound_channel=P2)
    from src.services.coaching_types.learning.tutor_binding_service import TutorBindingService
    tutor = TutorBindingService(users)      # the binding's own writes, over the same user records
    await tutor.bind("u1", "palavras")
    assert (await world.service.close_project("u1", SLUG, "reached", channel_id=P2)).done
    assert (await users.get_user("u1")).tutor_project == "palavras"    # bound elsewhere: this close leaves it

    await world.store.reopen_project("u1", SLUG)
    assert (await tutor.bind("u1", SLUG)).previous == "palavras"
    assert (await world.service.close_project("u1", SLUG, "reached", channel_id=None)).done
    assert (await users.get_user("u1")).tutor_project is None


async def test_a_failed_tutor_release_is_logged_and_the_close_stands(world, monkeypatch, caplog):
    users = _with_tutor(world)
    monkeypatch.setattr(users, "clear_tutor_project", AsyncMock(side_effect=RuntimeError("store down")))
    await world.existing(bound_channel=P2)
    applied = await world.service.close_project("u1", SLUG, "reached", channel_id=P2)
    assert applied.done and (await world.store.get_project("u1", SLUG)).archived is not None
    assert any(r.levelname == "ERROR" and "not released" in r.getMessage() for r in caplog.records)


# ------------------------------------------------------------------------------------------------ hook 5, lifecycle

def _recording_lifecycle(world):
    """Hook 5 recording what it is told, and what the store held at that moment (COACHING_PLATFORM_RFC §5.7)."""
    told = []

    async def lifecycle(event, told_project):
        user_id, slug, project_type = told_project.user_id, told_project.slug, told_project.template
        project = await world.store.get_project(user_id, slug)
        told.append((event.value, user_id, slug, project_type, sorted(world.files()),
                     None if project is None else project.archived is not None))
    world.service._lifecycle = lifecycle
    return told


async def test_the_lifecycle_hook_is_told_of_a_create_after_its_files_and_before_its_record(world):
    told = _recording_lifecycle(world)
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED
    folder = f"projects/{SLUG}/"
    assert told == [("created", "u1", SLUG, "goal",
                     [folder + name for name in ("log.md", "materials.md", "state.md")], None)]


async def test_a_create_refused_before_its_files_tells_the_lifecycle_hook_nothing(world):
    told = _recording_lifecycle(world)
    _coaching_area(world)
    assert (await world.run(f"project {SLUG} area-standard")).messages() == (M.PROJECT_CREATE_REFUSED,)
    assert told == []


async def test_the_lifecycle_hook_is_told_of_a_close_after_it_is_recorded_and_of_a_reopen_before_it(world):
    # RFC §5.7 row 5: the type may refuse a reopen, so it is asked while the project is still closed.
    await world.existing(bound_channel=P2)
    told = _recording_lifecycle(world)
    assert (await world.service.close_project("u1", SLUG, "reached", channel_id=P2)).done
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG, reopen=True)
    assert applied.done and M.PROJECT_REOPENED in applied.reply.messages()
    assert [(event, user, slug, kind, archived) for event, user, slug, kind, _, archived in told] == [
        ("closed", "u1", SLUG, "goal", True), ("reopened", "u1", SLUG, "goal", True)]
    project = await world.store.get_project("u1", SLUG)
    assert project is not None and project.archived is None


async def test_a_refused_reopen_tells_the_lifecycle_hook_nothing(world):
    await world.sessions.create_project("u1", SLUG, "area", SETTING)
    await world.store.archive_project("u1", SLUG, CLOSED.model_copy(update={"outcome": "closed"}))
    told = _recording_lifecycle(world)
    _coaching_area(world)
    assert not (await world.service.bind_here("u1", "slack", P1, "channel", SLUG, reopen=True)).done
    assert told == []


def _raising_lifecycle(world, at):
    """Hook 5 raising at one event (COACHING_PLATFORM_RFC §5.7): the host neither catches nor retries it."""
    async def lifecycle(event, project):
        if event.value == at:
            raise RuntimeError("the type's lifecycle failed")
    world.service._lifecycle = lifecycle


async def test_a_lifecycle_that_raises_at_a_create_propagates_and_leaves_the_files_under_no_record(world):
    # RFC §5.7 hook 5, created: "a crash between leaves a root under no record, completed by the same command repeated".
    _raising_lifecycle(world, "created")
    with pytest.raises(RuntimeError, match="the type's lifecycle failed"):
        await world.run(f"project {SLUG} goal-dispatcher")
    folder = f"projects/{SLUG}/"
    assert sorted(world.files()) == [folder + name for name in ("log.md", "materials.md", "state.md")]
    assert await world.store.get_project("u1", SLUG) is None
    _recording_lifecycle(world)
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED
    assert await world.store.get_project("u1", SLUG) is not None


async def test_a_lifecycle_that_raises_at_a_close_propagates_after_the_close_is_recorded(world):
    # The hook runs last, after the archive, the passport status, the fold request and the channels' release: a raise
    # reaches the caller with the close already standing; a second close finds the project closed.
    await world.existing(bound_channel=P2)
    _raising_lifecycle(world, "closed")
    with pytest.raises(RuntimeError, match="the type's lifecycle failed"):
        await world.service.close_project("u1", SLUG, "reached", channel_id=P2)
    project = await world.store.get_project("u1", SLUG)
    assert project is not None and project.archived is not None and project.archived.outcome == "reached"
    assert await world.binding(P2) is None


def _refusing_lifecycle(world, at):
    """Hook 5 answering a refusal at one event (COACHING_PLATFORM_RFC §5.7 row 5), told events recorded."""
    from src.domain.coaching_hooks import LifecycleRefusal
    told = []

    async def lifecycle(event, project):
        told.append(event.value)
        return LifecycleRefusal("the garden shed is locked for the winter") if event.value == at else None
    world.service._lifecycle = lifecycle
    return told


async def test_a_reopen_the_type_refuses_writes_nothing_and_answers_the_refusals_reason(world):
    await world.existing(bound_channel=P2)
    assert (await world.service.close_project("u1", SLUG, "reached", channel_id=P2)).done
    told = _refusing_lifecycle(world, "reopened")
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG, reopen=True)
    assert not applied.done and applied.reply.messages() == (M.PROJECT_REOPEN_REFUSED,)
    assert fields(applied.reply, M.PROJECT_REOPEN_REFUSED) == {
        "slug": SLUG, "reason": "the garden shed is locked for the winter"}
    project = await world.store.get_project("u1", SLUG)
    assert project.archived is not None and project.archived.outcome == "reached"
    assert project.bound_channel is None and await world.binding(P1) is None and told == ["reopened"]


async def test_a_refusal_at_a_create_is_logged_and_the_project_is_created(world, caplog):
    told = _refusing_lifecycle(world, "created")
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED
    project = await world.store.get_project("u1", SLUG)
    assert project is not None and project.archived is None and told == ["created"]
    assert any(r.levelname == "WARNING" and "refusal is ignored" in r.getMessage()
               and "the garden shed is locked for the winter" in r.getMessage() for r in caplog.records)


async def test_a_refusal_at_a_close_is_logged_and_the_close_stands(world, caplog):
    await world.existing(bound_channel=P2)
    told = _refusing_lifecycle(world, "closed")
    assert (await world.service.close_project("u1", SLUG, "reached", channel_id=P2)).done
    project = await world.store.get_project("u1", SLUG)
    assert project.archived is not None and project.archived.outcome == "reached" and told == ["closed"]
    assert await world.binding(P2) is None
    assert any(r.levelname == "WARNING" and "refusal is ignored" in r.getMessage() for r in caplog.records)


async def test_the_create_tells_the_lifecycle_hook_the_record_it_then_stores(world):
    seen = []

    async def lifecycle(event, project):
        seen.append(project)
    world.service._lifecycle = lifecycle
    assert (await world.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED
    stored = await world.store.get_project("u1", SLUG)
    (told,) = seen
    assert (told.provenance_key, told.created_at, told.template, told.modes) == (
        stored.provenance_key, stored.created_at, stored.template, stored.modes)


# ------------------------------------------------------------------------------------------------ coaching types

def _coaching_area(world, *, mode_owner=None, registered=frozenset()):
    """The service's packages with the area pack marked a coaching type (COACHING_PLATFORM_RFC §5.7; no shipped
    template sets the flag yet)."""
    from dataclasses import replace
    from src.domain.project_template import ProjectType
    area = PACKAGES.types[ProjectType.AREA]
    coaching = replace(area, pack=replace(area.pack, coaching=True, mode_owner=mode_owner))
    world.service._packages = replace(PACKAGES, types={**PACKAGES.types, ProjectType.AREA: coaching},
                                      registered_coaching_types=registered)


async def test_an_unregistered_coaching_type_is_refused_at_creation_and_nothing_is_written(world):
    from src.domain.project_template import ProjectType
    _coaching_area(world)
    reply = await world.run(f"project {SLUG} area-standard")
    assert reply.messages() == (M.PROJECT_CREATE_REFUSED,)
    assert "area is a coaching type whose programme is not registered" in fields(reply, M.PROJECT_CREATE_REFUSED)["reason"]
    assert world.files() == {} and await world.store.get_project("u1", SLUG) is None and await world.binding(P1) is None
    _coaching_area(world, registered=frozenset({ProjectType.AREA}))
    assert (await world.run(f"project {SLUG} area-standard")).messages()[0] is M.PROJECT_CREATED


async def test_a_proposed_project_of_an_unregistered_coaching_type_is_refused_at_its_save(world):
    from src.domain.project_proposal import NewProject
    _coaching_area(world)
    new = NewProject(project_type="area", modules=(), brief="Keep the beds weeded.", execution=SETTING, mode="area-standard")
    applied = await world.service.create_unbound("u1", SLUG, new)
    assert not applied.done and applied.reply.messages() == (M.PROJECT_CREATE_REFUSED,)
    assert world.files() == {} and await world.store.get_project("u1", SLUG) is None


async def test_a_closed_project_of_an_unregistered_coaching_type_is_not_reopened_and_stays_closed(world):
    await world.sessions.create_project("u1", SLUG, "area", SETTING)
    await world.store.archive_project("u1", SLUG, CLOSED.model_copy(update={"outcome": "closed"}))
    _coaching_area(world)
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG, reopen=True)
    assert not applied.done and applied.reply.messages() == (M.PROJECT_REOPEN_REFUSED,)
    assert fields(applied.reply, M.PROJECT_REOPEN_REFUSED)["slug"] == SLUG
    project = await world.store.get_project("u1", SLUG)
    assert project.archived is not None and project.bound_channel is None and await world.binding(P1) is None


async def test_the_shipped_learning_type_is_refused_at_creation_and_a_closed_learning_project_is_not_reopened(world):
    # COACHING_PLATFORM_RFC §6.3 P5a, §8.2: Learning's template says `coaching: true` and no coaching programme is
    # registered, so the type is refused at creation and at reopen; nothing is written either way.
    reply = await world.run(f"project {SLUG} learning-words")
    assert reply.messages() == (M.PROJECT_CREATE_REFUSED,)
    assert ("learning is a coaching type whose programme is not registered"
            in fields(reply, M.PROJECT_CREATE_REFUSED)["reason"])
    assert world.files() == {} and await world.store.get_project("u1", SLUG) is None and await world.binding(P1) is None
    await world.sessions.create_project("u1", SLUG, "learning", SETTING)
    await world.store.archive_project("u1", SLUG, CLOSED.model_copy(update={"outcome": "stopped"}))
    applied = await world.service.bind_here("u1", "slack", P1, "channel", SLUG, reopen=True)
    assert not applied.done and applied.reply.messages() == (M.PROJECT_REOPEN_REFUSED,)
    project = await world.store.get_project("u1", SLUG)
    assert project.archived is not None and project.bound_channel is None and await world.binding(P1) is None


async def test_project_mode_is_refused_where_the_programme_keeps_the_mode(world):
    assert (await world.run(f"project {SLUG} area-standard")).messages()[0] is M.PROJECT_CREATED
    _coaching_area(world, mode_owner="coaching")
    reply = await world.run("project mode area-topic")
    assert reply.messages() == (M.PROJECT_MODE_REFUSED,)
    assert "kept by its coaching programme" in fields(reply, M.PROJECT_MODE_REFUSED)["reason"]
    assert (await world.store.get_project("u1", SLUG)).mode == "area-standard"
    _coaching_area(world)                                  # a coaching type without a mode owner: the command sets it
    assert (await world.run("project mode area-topic")).messages()[0] is M.PROJECT_MODE_SET


# ------------------------------------------------------------------------------------ plan checks in the spend line

# The line of a project whose plans were never checked, as each language showed it before plan checks were counted.
LINE_WITHOUT_CHECKS = {
    "en": 'Spent: $3.50 in the last 7 days, $3.50 since 2026-12-09 (turns $2.00, cache pings $0.50, folds $1.00).',
    "uk": 'Витрачено: $3.50 за останні 7 днів, $3.50 з 2026-12-09 (репліки $2.00, підтримка кешу $0.50, підсумки сесії $1.00).',
    "fr": 'Dépensé : $3.50 sur les 7 derniers jours, $3.50 depuis le 2026-12-09 (échanges $2.00, maintien du cache $0.50, synthèses $1.00).',
    "es": 'Gastado: $3.50 en los últimos 7 días, $3.50 desde el 2026-12-09 (turnos $2.00, mantenimiento de caché $0.50, resúmenes $1.00).',
}


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
async def test_a_project_with_no_plan_check_shows_the_line_it_always_showed(world, lang):
    await _created(world)
    world.service._clock = lambda: SPEND_TODAY
    for kind, amount in ((ProjectSpendKind.TURN, 2.0), (ProjectSpendKind.KEEPALIVE, 0.5), (ProjectSpendKind.FOLD, 1.0)):
        await _spend(world, kind, amount, date(2026, 12, 9))
    assert _render(await world.run("project"), lang).split("\n\n")[1] == LINE_WITHOUT_CHECKS[lang]


@pytest.mark.parametrize("lang, label", [("en", "plan checks"), ("uk", "перевірки плану"),
                                         ("fr", "vérifications de plan"), ("es", "revisiones del plan")])
async def test_a_project_that_paid_for_a_plan_check_shows_it_beside_the_other_kinds(world, lang, label):
    await _created(world)
    world.service._clock = lambda: SPEND_TODAY
    await _spend(world, ProjectSpendKind.TURN, 2.0, date(2026, 12, 9))
    await _spend(world, ProjectSpendKind.PLAN_CHECK, 0.25, date(2026, 12, 1))
    reply = await world.run("project")
    assert reply.messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND_CHECKS)
    assert fields(reply, M.PROJECT_SPEND_CHECKS) == {
        "week": "$2.00", "total": "$2.25", "since": "2026-12-01", "turns": "$2.00", "keepalive": "$0.00",
        "folds": "$0.00", "checks": "$0.25"}
    line = _render(reply, lang).split("\n\n")[1]
    assert f"{label} $0.25" in line and "{" not in line
