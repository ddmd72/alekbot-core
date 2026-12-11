"""`TutorCallService`: a tutor call's block from the bound Learning project. Fakes with semantics for the workspace and
the project store."""
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Dict

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.voice_mode import VoiceMode
from src.services.tutor_call_service import CallDelivery, TutorCallService
from src.services.voice_call_setup_service import VoiceCallSetupService
from tests.support.voice_tickets import DIGEST_KEY, call_kind_key, ticket_key
from tests.unit.web.test_voice_web_call_app import MemoryStore

NOW = datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS, PROFILE = (TEMPLATE.ledgers_with_role(role)[0] for role in (RegistryRole.WORDS, RegistryRole.PROFILE))


def _file(ledger, **args):
    out = write_learner_record(TEMPLATE, ledger, "", "", args, today=date(2026, 3, 2))
    assert out.written
    return out.text.encode()


class Files:
    def __init__(self, files: Dict[str, bytes]):
        self.files = files

    async def read(self, user_id, path, generation=None, max_bytes=None):
        if path not in self.files:
            raise FileNotFoundError(path)
        return SimpleNamespace(data=self.files[path])


class Projects:
    def __init__(self, archived=None):
        self.project = SimpleNamespace(slug="vokabeln", archived=archived, modes=[SimpleNamespace(mode="learning-practice")])

    async def get_project(self, user_id, slug):
        return self.project if slug == "vokabeln" else None


class Users:
    async def get_user(self, user_id):
        return SimpleNamespace(config=SimpleNamespace(timezone="UTC"))


def _service(bound="vokabeln", archived=None, files=None):
    async def bound_project(user_id):
        return bound

    async def template_of(user_id, slug):
        return TEMPLATE
    files = files if files is not None else {"projects/vokabeln/words.md": _file(WORDS, op="add", word="das Haus", use="say"),
                                             "projects/vokabeln/profile.md": _file(PROFILE, op="add", language="German")}
    delivery = CallDelivery(notifications=None, files=None, ensure_agents=None)  # type: ignore[arg-type]  # unused by call_context
    return TutorCallService(bound_project, Projects(archived), template_of, Files(files), Users(), delivery=delivery,
                            now=lambda: NOW)


async def test_an_unbound_user_has_no_context():
    service = _service(bound=None)
    assert await service.call_context("u1") is None


async def test_a_closed_bound_project_has_no_context():
    service = _service(archived=SimpleNamespace(outcome="stopped"))
    assert await service.call_context("u1") is None


async def test_a_bound_open_project_gives_its_block():
    service = _service()

    context = await service.call_context("u1")

    assert context is not None and context.slug == "vokabeln"
    assert 'language: "German"' in context.block and '{id: "W1", word: "das Haus"}' in context.block


async def test_a_failing_read_gives_no_context_rather_than_failing_the_call():
    service = _service(files={})
    service._workspace = SimpleNamespace(read=_raise)
    assert await service.call_context("u1") is None


async def _raise(*args, **kwargs):
    raise RuntimeError("store down")


class _Agent:
    async def session_config(self, user_id, account_id, mode=VoiceMode.LELIK):
        return {"instructions": "base", "tools": []}


def _setup(tutor):
    store = MemoryStore()

    async def provider(user_id):
        return _Agent()
    return VoiceCallSetupService(store, SimpleNamespace(post=_raise), provider, digest_key=DIGEST_KEY,
                                 tutor_calls=tutor), store


async def test_a_bound_tutor_call_carries_the_block_and_names_the_project_on_its_record():
    service = _service()
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    assert store.data[ticket_key("t1")]["instructions"].startswith("base\n\n")
    assert '{id: "W1", word: "das Haus"}' in store.data[ticket_key("t1")]["instructions"]
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor", "tutor_project": "vokabeln"}


async def test_an_unbound_tutor_call_and_other_modes_are_unchanged():
    service = _service(bound=None)
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    await setup.prepare("t2", "u1", "a1", "web", VoiceMode.INTERPRETER)

    assert store.data[ticket_key("t1")]["instructions"] == "base"
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor"}
    assert store.data[ticket_key("t2")]["instructions"] == "base"
