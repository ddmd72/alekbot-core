"""The course of a tutor call at the web routes (NATIVE_CALL_APP_RFC §5.8): the list, and the start
that names one. The call setup is the real one over the in-memory voice store; the courses are a table."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from quart import Quart

from src.domain.coaching_hooks import Feed
from src.domain.language import LanguageCode
from src.domain.voice_course import VoiceCourse
from src.services.voice_call_setup_service import VoiceCallSetupService
from src.web.voice_web_call_app import create_voice_web_call_blueprint
from tests.unit.web.test_voice_ui_language_route import FakeLanguages
from tests.unit.web.test_voice_web_call_app import AUTH, CIPHER, MemoryStore, _room, signed_in_verifier

COURSES = (VoiceCourse("palabras", "Іспанська", "es", "A2", last=True), VoiceCourse("toy", "Toylang"))


class _Courses:
    def __init__(self, *courses, broken=False):
        self.courses, self.broken, self.moved, self.asked = courses, broken, [], []

    async def open_courses(self, user_id, ui_language):
        self.asked.append((user_id, ui_language))
        if self.broken:
            raise RuntimeError("store down")
        return self.courses

    async def open_course(self, user_id, slug):
        if self.broken:
            raise RuntimeError("store down")
        return next((SimpleNamespace(user_id=user_id, slug=slug, template="learning")
                     for c in self.courses if c.project == slug), None)

    async def chosen(self, user_id, slug):
        self.moved.append((user_id, slug))


class _World:
    def __init__(self, courses, *, pointer="palabras", fed=True, languages=True):
        self.store, self.room, self.courses = MemoryStore(), _room(), courses

        async def feed(project, mode):
            return Feed(block=f"course {project.slug}") if fed and mode == "tutor" else None

        async def bound(user_id):
            return SimpleNamespace(user_id=user_id, slug=pointer) if pointer else None
        agent = SimpleNamespace(session_config=AsyncMock(side_effect=lambda **_: {"instructions": "base", "tools": []}))
        self.alert = AsyncMock()
        setup = VoiceCallSetupService(self.store, self.alert, AsyncMock(return_value=agent), digest_key=b"k" * 32,
                                      feed=feed, bound_project=bound)
        app = Quart(__name__)
        app.register_blueprint(create_voice_web_call_blueprint(
            cabinet_sessions=signed_in_verifier("u1"), call_setup=setup, media_room=self.room, ephemeral_store=self.store,
            relay_base_url="wss://relay.example.com", cipher=CIPHER, digest_key=b"k" * 32, tutor_courses=courses,
            language_service=FakeLanguages({"u1": LanguageCode.UK}) if languages else None))
        self.client = app.test_client()

    async def listed(self):
        resp = await self.client.get("/api/voice/tutor-courses", headers=AUTH)
        return resp.status_code, await resp.get_json()

    async def start(self, **body):
        resp = await self.client.post("/api/voice/web-call", json={"sdp": "OFFER", "mid": "0", "mode": "tutor", **body},
                                      headers=AUTH)
        return resp.status_code, await resp.get_json()

    def tickets(self):
        return [value for key, value in self.store.data.items() if key.startswith("voice_ticket:")]


async def test_the_list_has_each_open_course_in_the_ui_language():
    world = _World(_Courses(*COURSES))
    assert await world.listed() == (200, {"courses": [
        {"project": "palabras", "name": "Іспанська", "language": "es", "level": "A2", "last": True},
        {"project": "toy", "name": "Toylang", "language": None, "level": None, "last": False}]})
    assert world.courses.asked == [("u1", LanguageCode.UK)]


async def test_a_list_that_cannot_be_read_is_503_and_one_not_wired_404():
    assert await _World(_Courses(broken=True)).listed() == (503, {"error": "unavailable"})
    assert (await _World(None).listed())[0] == 404
    assert (await _World(_Courses(*COURSES), languages=False).listed())[0] == 404


async def test_the_list_needs_a_session():
    resp = await _World(_Courses(*COURSES)).client.get("/api/voice/tutor-courses")
    assert resp.status_code == 401


async def test_the_named_course_takes_the_call_whatever_the_binding_names_and_the_binding_follows():
    world = _World(_Courses(*COURSES), pointer="palabras")
    status, _ = await world.start(project="toy")
    assert status == 201 and world.courses.moved == [("u1", "toy")]
    [ticket] = world.tickets()
    assert ticket["instructions"] == "base\n\ncourse toy" and ticket["project"] == "toy"


@pytest.mark.parametrize("body", [{}, {"project": None}], ids=["absent", "null"])
async def test_a_start_that_names_no_course_goes_where_the_binding_points(body):
    world = _World(_Courses(*COURSES), pointer="palabras")
    status, _ = await world.start(**body)
    assert status == 201 and world.courses.moved == []
    assert world.tickets()[0]["instructions"] == "base\n\ncourse palabras"


@pytest.mark.parametrize("courses", [_Courses(*COURSES), _Courses(*COURSES, broken=True), None],
                         ids=["no-such-course", "unreadable", "not-wired"])
async def test_a_course_that_cannot_take_the_call_is_refused_and_nothing_is_claimed(courses):
    world = _World(courses)
    assert await world.start(project="nowhere") == (409, {"error": "course_unavailable"})
    assert world.store.data == {} and not world.room.open_caller.called


async def test_a_refused_course_leaves_the_running_call_alone():
    world = _World(_Courses(*COURSES))
    _, first = await world.start(project="palabras")
    before = dict(world.store.data)
    assert (await world.start(project="nowhere"))[0] == 409
    assert world.store.data == before and f"voice_web_call:{first['call_id']}" in before


async def test_a_course_its_type_cannot_open_is_refused_never_run_as_another_call():
    world = _World(_Courses(*COURSES), fed=False)
    assert await world.start(project="toy") == (409, {"error": "course_unavailable"})
    assert world.store.data == {} and world.courses.moved == [] and not world.alert.post.called


@pytest.mark.parametrize("project", [7, ["toy"], {"slug": "toy"}, True])
async def test_a_course_that_is_no_text_is_a_bad_request(project):
    world = _World(_Courses(*COURSES))
    assert await world.start(project=project) == (400, {"error": "invalid request"})
    assert world.store.data == {}


@pytest.mark.parametrize("mode", ["lelik", "interpreter"])
async def test_the_other_modes_have_no_course(mode):
    world = _World(_Courses(*COURSES))
    status, _ = await world.start(mode=mode, project="nowhere")
    assert status == 201 and world.courses.moved == []
    [ticket] = world.tickets()
    assert ticket["instructions"] == "base" and "project" not in ticket


async def test_the_project_a_call_is_fed_from_is_on_its_ticket_and_kind_records():
    """`VoiceCallSetupService.prepare`: the relay's session config and the end-of-call report both know the project."""
    world = _World(_Courses(*COURSES))
    await world.start(project="toy")
    records = [v for k, v in world.store.data.items() if k.startswith(("voice_ticket:", "voice_call_kind:"))]
    assert [r["project"] for r in records] == ["toy", "toy"]
