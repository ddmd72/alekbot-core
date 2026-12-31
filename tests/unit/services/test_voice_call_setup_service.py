from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.services.voice_call_setup_service import VoiceCallSetupError, VoiceCallSetupService
from tests.support.voice_tickets import call_kind_key, ticket_key


def _service(store=None, agent=None):
    store = store or AsyncMock()
    alert = AsyncMock()
    provider = AsyncMock(return_value=agent)
    return VoiceCallSetupService(store, alert, provider, digest_key=b"k" * 32), store, alert


@pytest.mark.asyncio
async def test_claim_refuses_when_a_call_is_in_flight():
    store = AsyncMock()
    store.set_if_absent.return_value = False  # a live marker is there: the store's atomic claim refuses
    service, _, _ = _service(store)
    assert await service.claim("u1", {"call_id": "c1"}, ttl_s=300) is False
    store.set_if_absent.assert_awaited_once_with("voice_one_call:u1", {"in_flight": True, "call_id": "c1"}, ttl_s=300)
    store.set.assert_not_called()


@pytest.mark.asyncio
async def test_claim_writes_the_holder_into_the_marker():
    store = AsyncMock()
    store.set_if_absent.return_value = True  # no live marker: the store's atomic claim stores it
    service, _, _ = _service(store)
    assert await service.claim("u1", {"call_id": "c1"}, ttl_s=300) is True
    store.set_if_absent.assert_awaited_once_with("voice_one_call:u1", {"in_flight": True, "call_id": "c1"}, ttl_s=300)
    store.set.assert_not_called()  # the claim is the marker's only write


@pytest.mark.asyncio
async def test_prepare_stores_session_identity_and_kind_on_the_ticket():
    agent = MagicMock()
    agent.session_config = AsyncMock(return_value={"instructions": "you are Lelik", "tools": []})
    service, store, _ = _service(agent=agent)
    await service.prepare("t1", "u1", "a1", "web")
    writes = {c.args[0]: c.args[1] for c in store.set.await_args_list}
    assert writes[ticket_key("t1")] == {"instructions": "you are Lelik", "tools": [],
                                          "user_id": "u1", "account_id": "a1", "call_kind": "web", "mode": "lelik"}
    assert writes[call_kind_key("t1")] == {"call_kind": "web", "mode": "lelik"}


@pytest.mark.asyncio
async def test_the_location_flag_rides_on_the_ticket_only_when_set():
    from src.domain.voice_control_protocol import LOCATION_AT_START_FIELD
    agent = MagicMock()
    agent.session_config = AsyncMock(return_value={"instructions": "you are Lelik", "tools": []})
    service, store, _ = _service(agent=agent)
    await service.prepare("t1", "u1", "a1", "web", location_at_start=True)
    await service.prepare("t2", "u1", "a1", "web")
    writes = {c.args[0]: c.args[1] for c in store.set.await_args_list}
    assert writes[ticket_key("t1")][LOCATION_AT_START_FIELD] is True
    assert LOCATION_AT_START_FIELD not in writes[ticket_key("t2")]


@pytest.mark.asyncio
async def test_prepare_failure_releases_alerts_and_raises():
    agent = MagicMock()
    agent.session_config = AsyncMock(side_effect=RuntimeError("no prompt"))
    service, store, alert = _service(agent=agent)
    with pytest.raises(VoiceCallSetupError):
        await service.prepare("t1", "u1", "a1", "web")
    deleted = {c.args[0] for c in store.delete.await_args_list}
    assert deleted == {ticket_key("t1"), "voice_one_call:u1"}
    alert.post.assert_awaited_once()


@pytest.mark.asyncio
async def test_prepare_without_a_configured_lelik_fails_closed():
    service, store, alert = _service(agent=None)
    with pytest.raises(VoiceCallSetupError):
        await service.prepare("t1", "u1", "a1", "web")
    alert.post.assert_awaited_once()


# --- hook 6, feed (COACHING_PLATFORM_RFC §5.7, §6.6) ---------------------------------------------------------------

from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD, Collect, tool_from_config  # noqa: E402
from src.domain.coaching_hooks import Feed  # noqa: E402
from src.domain.voice_call_pace import PACE_CONFIG_FIELD, PACE_REMEMBERED_FIELD  # noqa: E402
from src.domain.voice_mode import VoiceMode  # noqa: E402
from src.domain.voice_pace import VoicePace  # noqa: E402
from tests.unit.web.test_voice_web_call_app import MemoryStore  # noqa: E402

_NOTE_TOOL = Collect(declaration={"name": "jot_note", "description": "Jot one line down.",
                                  "parameters": {"type": "object", "properties": {"line": {"type": "string"}}}},
                     fields=("line",), ack="Noted.")


class _ModeAgent:
    def __init__(self):
        self.asked = []

    async def session_config(self, user_id, account_id, mode=VoiceMode.LELIK, *, lesson=False):
        self.asked.append((mode, lesson))
        return {"instructions": "base", "tools": [{"name": "end_call"}]}


def _fed(feed):
    store, agent = MemoryStore(), _ModeAgent()
    asked = []

    async def bound_project(user_id):      # the open project the user's voice binding names (P8: the host reads it)
        return SimpleNamespace(user_id=user_id, slug="garden-shed", template="toy")

    async def recording_feed(project, name):
        asked.append((project.user_id, name))
        return await feed(project, name)
    service = VoiceCallSetupService(store, AsyncMock(), AsyncMock(return_value=agent), digest_key=b"k" * 32,
                                    feed=recording_feed, bound_project=bound_project)
    return service, store, agent, asked


@pytest.mark.asyncio
async def test_a_fed_call_gets_the_block_the_opening_on_its_kind_record_and_only_the_new_tools_key():
    async def feed(project, name):
        return Feed(block="the type's block", opening={"toy_opening": {"slug": "garden-shed"}}, tools=(_NOTE_TOOL,))
    service, store, agent, asked = _fed(feed)
    await service.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    ticket = store.data[ticket_key("t1")]
    assert asked == [("u1", "tutor")] and agent.asked == [(VoiceMode.TUTOR, True)]
    assert ticket["instructions"] == "base\n\nthe type's block"
    assert ticket["tools"] == [{"name": "end_call"}]          # the relay declares the call-local tool from its key
    assert [tool_from_config(t) for t in ticket[CALL_LOCAL_TOOLS_FIELD]] == [_NOTE_TOOL]
    assert set(ticket) == {"instructions", "tools", CALL_LOCAL_TOOLS_FIELD, "user_id", "account_id", "call_kind", "mode",
                           "project"}
    assert ticket["project"] == "garden-shed"                 # the project that fed it (NATIVE_CALL_APP_RFC §5.8)
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor", "project": "garden-shed",
                                               "toy_opening": {"slug": "garden-shed"}}


@pytest.mark.asyncio
async def test_a_fed_call_without_tools_carries_no_tools_key_and_an_unfed_call_is_as_before():
    async def feed(project, name):
        return Feed(block="b") if name == "tutor" else None
    service, store, agent, asked = _fed(feed)
    await service.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    await service.prepare("t2", "u1", "a1", "web", VoiceMode.LELIK)
    assert CALL_LOCAL_TOOLS_FIELD not in store.data[ticket_key("t1")]
    assert store.data[ticket_key("t2")] == {"instructions": "base", "tools": [{"name": "end_call"}], "user_id": "u1",
                                            "account_id": "a1", "call_kind": "web", "mode": "lelik"}
    assert store.data[call_kind_key("t2")] == {"call_kind": "web", "mode": "lelik"}
    assert agent.asked == [(VoiceMode.TUTOR, True), (VoiceMode.LELIK, False)]
    assert asked == [("u1", "tutor"), ("u1", "lelik")]


@pytest.mark.asyncio
async def test_without_a_feed_no_call_is_fed():
    store, agent = MemoryStore(), _ModeAgent()
    service = VoiceCallSetupService(store, AsyncMock(), AsyncMock(return_value=agent), digest_key=b"k" * 32)
    await service.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    assert store.data[ticket_key("t1")]["instructions"] == "base" and agent.asked == [(VoiceMode.TUTOR, False)]
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor"}


# -- hook 6's host side (P8): the call setup reads the voice binding, the type answers for the open project ----------

async def _bound_world(pointer):
    """The real `VoiceBoundProject` over the project store on the evaluating fake: `vokabeln` (learning, open),
    `garden-shed` (goal, open) and `old-shed` (learning, closed); the user's pointer names one or none."""
    from datetime import datetime, timezone

    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.domain.project import ProjectArchive, ProjectExecutionSetting
    from src.domain.user import PerformanceTier
    from src.services.project_session_service import ProjectSessionService
    from src.services.voice_bound_project import VoiceBoundProject
    from tests.support.firestore_eval import EvalDb
    setting = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
    projects = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(projects, draw_key=lambda: "amber-falcon-river")
    for slug, kind in (("vokabeln", "learning"), ("garden-shed", "goal"), ("old-shed", "learning")):
        await sessions.create_project("u1", slug, kind, setting)
    await projects.archive_project("u1", "old-shed", ProjectArchive(
        outcome="stopped", archived_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))

    async def get_user(user_id):
        return SimpleNamespace(tutor_project=pointer)
    return VoiceBoundProject(SimpleNamespace(get_user=get_user), projects)  # type: ignore[arg-type]


@pytest.mark.asyncio
@pytest.mark.parametrize("pointer,read", [(None, []), ("old-shed", []), ("garden-shed", []),
                                          ("vokabeln", [("u1", "vokabeln")])],
                         ids=["no-binding", "closed", "another-type", "bound-learning"])
async def test_learnings_feed_is_asked_only_for_the_open_learning_project_the_binding_names(pointer, read):
    from src.composition.coaching_setup import learning_feed
    asked = []

    class _Tutor:                     # Learning's call context, recorded: what the type reads for the call
        async def call_context(self, project):
            asked.append((project.user_id, project.slug))
            return None
    feed = learning_feed(_Tutor())
    store, agent = MemoryStore(), _ModeAgent()
    service = VoiceCallSetupService(store, AsyncMock(), AsyncMock(return_value=agent), digest_key=b"k" * 32,
                                    feed=feed, bound_project=await _bound_world(pointer))
    await service.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    assert asked == read
    assert store.data[ticket_key("t1")]["instructions"] == "base" and agent.asked == [(VoiceMode.TUTOR, False)]


@pytest.mark.asyncio
async def test_a_binding_that_cannot_be_read_runs_the_call_unfed_and_logs_it(caplog):
    asked = []

    async def bound_project(user_id):
        raise RuntimeError("users down")

    async def feed(project, name):
        asked.append(name)
        return Feed(block="b")
    store, agent = MemoryStore(), _ModeAgent()
    service = VoiceCallSetupService(store, AsyncMock(), AsyncMock(return_value=agent), digest_key=b"k" * 32,
                                    feed=feed, bound_project=bound_project)
    await service.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    assert asked == [] and agent.asked == [(VoiceMode.TUTOR, False)]
    assert store.data[ticket_key("t1")]["instructions"] == "base"
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor"}
    assert any(r.levelname == "ERROR" and "voice binding" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_without_a_feed_the_binding_is_never_read():
    async def bound_project(user_id):
        raise AssertionError("read without a feed")
    store, agent = MemoryStore(), _ModeAgent()
    service = VoiceCallSetupService(store, AsyncMock(), AsyncMock(return_value=agent), digest_key=b"k" * 32,
                                    bound_project=bound_project)
    await service.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    assert store.data[ticket_key("t1")]["instructions"] == "base" and agent.asked == [(VoiceMode.TUTOR, False)]


# -- how fast Lelik starts (decisions/lelik_voice_modes.md § The speed of his voice) ---------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("mode, feed_pace, stored, on_ticket, remembers", [
    pytest.param(VoiceMode.TUTOR, None, VoicePace.SLOW, {"start": "slow", "remembered": True}, True, id="tutor"),
    pytest.param(VoiceMode.TUTOR, None, None, {"start": None, "remembered": True}, True, id="tutor-never-changed"),
    pytest.param(VoiceMode.TUTOR, VoicePace.UNHURRIED, VoicePace.SLOW,
                 {"start": "unhurried", "usual": "unhurried", "remembered": False}, False, id="the-courses-own-pace-wins"),
    pytest.param(VoiceMode.LELIK, None, VoicePace.SLOW, None, False, id="lelik"),
    pytest.param(VoiceMode.INTERPRETER, None, VoicePace.SLOW, None, False, id="interpreter"),
])
async def test_the_pace_a_call_starts_at_and_whether_a_change_is_kept(mode, feed_pace, stored, on_ticket, remembers):
    async def feed(project, name):
        return Feed(block="b", pace=feed_pace) if feed_pace is not None else None

    async def bound_project(user_id):
        return SimpleNamespace(user_id=user_id, slug="garden-shed", template="toy")

    async def remembered_pace(user_id):
        return stored
    store = MemoryStore()
    service = VoiceCallSetupService(store, AsyncMock(), AsyncMock(return_value=_ModeAgent()), digest_key=b"k" * 32,
                                    feed=feed, bound_project=bound_project, remembered_pace=remembered_pace)

    await service.prepare("t1", "u1", "a1", "web", mode)

    assert store.data[ticket_key("t1")].get(PACE_CONFIG_FIELD) == on_ticket
    assert (PACE_REMEMBERED_FIELD in store.data[call_kind_key("t1")]) is remembers


@pytest.mark.asyncio
@pytest.mark.parametrize("mode, asked", [(VoiceMode.TUTOR, "only-course"), (VoiceMode.LELIK, "garden-shed"),
                                         (VoiceMode.INTERPRETER, "garden-shed")])
async def test_only_a_tutor_call_asks_for_the_course_of_a_call_that_names_none(mode, asked):
    reads, fed = [], []

    def reader(slug):
        async def read(user_id):
            reads.append(slug)
            return SimpleNamespace(user_id=user_id, slug=slug, template="toy")
        return read

    async def feed(project, name):
        fed.append((project.slug, name))
        return None
    service = VoiceCallSetupService(MemoryStore(), AsyncMock(), AsyncMock(return_value=_ModeAgent()), digest_key=b"k" * 32,
                                    feed=feed, bound_project=reader("garden-shed"), course_of_call=reader("only-course"))
    await service.prepare("t1", "u1", "a1", "web", mode)
    assert reads == [asked] and fed == [(asked, mode.value)]


@pytest.mark.asyncio
@pytest.mark.parametrize("away", [True, False])
async def test_the_ticket_says_that_the_text_starts_away_only_when_the_type_says_so(away):
    from src.composition.coaching_setup import learning_feed
    from src.services.coaching_types.learning.tutor_call_service import TutorCallContext

    class _Tutor:
        async def call_context(self, project):
            return TutorCallContext(project.slug, "b", text_away=away)
    store = MemoryStore()
    service = VoiceCallSetupService(store, AsyncMock(), AsyncMock(return_value=_ModeAgent()), digest_key=b"k" * 32,
                                    feed=learning_feed(_Tutor()), bound_project=await _bound_world("vokabeln"))
    await service.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    assert store.data[ticket_key("t1")].get("text_away_at_start") is (True if away else None)
