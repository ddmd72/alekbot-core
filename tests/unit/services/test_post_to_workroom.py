"""`UserNotificationService.post_to_workroom`: a text posted as it is into a project's channel and stored as one background
turn, with no agent. The real project store and session services on the evaluating Firestore fake; the channel records."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.project import PendingFold, ProjectExecutionSetting, SessionCut, TurnKind
from src.domain.project_post import ProjectPost
from src.domain.user import PerformanceTier
from src.services.project_session_service import ProjectSessionService
from src.services.project_session_target import ProjectSessionTarget
from src.services.user_notification_service import UserNotificationService
from tests.support.fact_review_world import FakeChannelBindings
from tests.support.firestore_eval import EvalDb

USER, SLUG, ROOM = "u1", "demo-project", "C0PROJ1"
TEXT, FRAME = "Toy line one.\nToy line two.", "[System: toy frame]"


class Channel:
    def __init__(self):
        self.posts, self.broken = [], False

    async def send_long_text(self, text, link_list=None):
        self.posts.append(text)
        if self.broken:
            raise RuntimeError("toy channel down")


class Users:
    async def get_user(self, user_id):
        return SimpleNamespace(platform_identities={"slack": "U0TOY"})


class Inactive:
    def __init__(self):
        self.inactive = False

    async def is_inactive(self, user_id):
        return self.inactive


class Rig:
    def __init__(self):
        self.store = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.sessions = ProjectSessionService(self.store, draw_key=lambda: "k-1")
        self.bindings, self.channel, self.inactive = FakeChannelBindings(), Channel(), Inactive()
        self.made = []
        self.service = self.build(ProjectSessionTarget(self.bindings, self.sessions, users=Users()))

    def build(self, target):
        factory = SimpleNamespace(create=lambda platform, channel_id: self.made.append((platform, channel_id)) or self.channel)
        return UserNotificationService(state_repo=None, channel_factory=factory, coordinator=None, notification_sla={},
                                       inactive_users=self.inactive, project_target=target)

    async def post(self):
        return await self.service.post_to_workroom(USER, SLUG, TEXT, turn_id="toy:1", frame=FRAME)

    async def turns(self):
        project = await self.store.get_project(USER, SLUG)
        return await self.store.load_turns(USER, SLUG, project.session.current_seqs())


@pytest.fixture
async def rig():
    rig = Rig()
    await rig.sessions.create_project(USER, SLUG, "demo-template",
                                      ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED))
    await rig.store.set_bound_channel(USER, SLUG, ROOM)
    rig.bindings.bindings[ROOM] = ChannelBinding(channel_id=ROOM, agent_type="project", intent="project", created_by=USER,
                                                 kind=BINDING_KIND_PROJECT, project_slug=SLUG)
    return rig


async def test_the_text_is_posted_as_it_is_with_a_mention_and_stands_in_the_talk_as_a_background_turn(rig):
    assert await rig.post() is ProjectPost.SENT
    assert rig.channel.posts == [f"<@U0TOY> {TEXT}"] and rig.made == [("slack", ROOM)]
    [turn] = await rig.turns()
    assert (turn.kind, turn.text, turn.answer) == (TurnKind.BACKGROUND, FRAME, TEXT)
    session = (await rig.store.get_project(USER, SLUG)).session
    assert session.last_owner_turn_started_at is None and session.last_owner_seq is None         # no word of the owner's


async def test_after_a_fold_the_turn_goes_into_the_new_talk(rig):
    await rig.sessions.append_background_turn(USER, SLUG, turn_id="toy:0", text="toy", tool_activity="", answer="toy",
                                              prompt_tokens=None)
    await rig.store.save_pending_fold(USER, SLUG, PendingFold(
        fold_id="fold-1", generation=0, active_from_seq=2, kept_seqs=[], output={},
        stored_at=datetime(2026, 11, 2, tzinfo=timezone.utc)))
    assert await rig.store.commit_cut(USER, SLUG, SessionCut(fold_id="fold-1", expected_generation=0, active_from_seq=2))
    assert await rig.turns() == []
    assert await rig.post() is ProjectPost.SENT
    [turn] = await rig.turns()
    assert turn.answer == TEXT and (await rig.store.get_project(USER, SLUG)).session.generation == 1


async def test_without_a_room_or_for_a_locked_owner_nothing_is_sent(rig):
    rig.inactive.inactive = True
    assert await rig.post() is ProjectPost.NO_ROOM
    rig.inactive.inactive = False
    await rig.store.set_bound_channel(USER, SLUG, None)
    assert await rig.post() is ProjectPost.NO_ROOM
    rig.service = rig.build(None)
    assert await rig.post() is ProjectPost.NO_ROOM and not rig.channel.posts


async def test_what_fails_before_the_send_may_be_tried_again_and_a_send_that_breaks_off_may_not(rig, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(rig.bindings, "get", None)
        assert await rig.post() is ProjectPost.NOT_STARTED and not rig.channel.posts
    rig.channel.broken = True
    assert await rig.post() is ProjectPost.UNSURE and not await rig.turns()


async def test_a_turn_that_is_not_stored_does_not_unsay_the_post(rig, monkeypatch):
    async def down(*_, **__):
        raise RuntimeError("toy store down")
    monkeypatch.setattr(rig.sessions, "append_background_turn", down)
    assert await rig.post() is ProjectPost.SENT and len(rig.channel.posts) == 1
