"""`TutorCallService`: a tutor call's block from the bound Learning project, and the call's summary into that project's
inbox. Fakes with semantics for the workspace, the project store and the inbox; the extractor is scripted."""
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_write import write_learner_record
from src.domain.project_inbox import InboxSourceKind, InboxState, InboxWhose
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.voice_mode import VoiceMode
from src.ports.companion_extractor_port import CompanionExtractorPort
from src.services.tutor_call_service import TutorCallService
from src.services.voice_call_setup_service import VoiceCallSetupService
from tests.support.voice_tickets import DIGEST_KEY, call_kind_key, ticket_key
from tests.unit.web.test_voice_web_call_app import MemoryStore

NOW = datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS, PROFILE = (TEMPLATE.ledgers_with_role(role)[0] for role in (RegistryRole.WORDS, RegistryRole.PROFILE))
WHOLE = {
    "active_minutes": {"words": 12}, "words": [{"word": "das Haus", "state": "used"}],
    "step_2_verbatim": "Ich habe ein Haus.", "step_10_verbatim": "Bis morgen.", "task": "Five sentences.",
    "could_not_say": [],
}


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


class Inbox:
    def __init__(self):
        self.items = []

    async def put(self, item):
        self.items.append(item)
        return item

    async def list_open(self, user_id, slug):
        return [i for i in self.items if i.state is InboxState.NEW]


class Users:
    async def get_user(self, user_id):
        return SimpleNamespace(config=SimpleNamespace(timezone="UTC"))


class Extractor(CompanionExtractorPort):
    def __init__(self, result: Dict[str, Any]):
        self.result, self.calls = result, []

    async def extract(self, companion_type: str, account_id: str, created_by_user_id: str,
                      messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.calls.append((companion_type, messages))
        return self.result


def _service(bound="vokabeln", archived=None, result=None, files=None):
    async def bound_project(user_id):
        return bound

    async def template_of(user_id, slug):
        return TEMPLATE
    files = files if files is not None else {"projects/vokabeln/words.md": _file(WORDS, op="add", word="das Haus", use="say"),
                                             "projects/vokabeln/profile.md": _file(PROFILE, op="add", language="German")}
    inbox, extractor = Inbox(), Extractor(result if result is not None else WHOLE)
    service = TutorCallService(bound_project, Projects(archived), template_of, Files(files), Users(), extractor, inbox,
                               now=lambda: NOW)
    return service, inbox, extractor


async def test_an_unbound_user_has_no_context():
    service, _, _ = _service(bound=None)
    assert await service.call_context("u1") is None


async def test_a_closed_bound_project_has_no_context():
    service, _, _ = _service(archived=SimpleNamespace(outcome="stopped"))
    assert await service.call_context("u1") is None


async def test_a_bound_open_project_gives_its_block():
    service, _, _ = _service()

    context = await service.call_context("u1")

    assert context is not None and context.slug == "vokabeln"
    assert 'language: "German"' in context.block and '{id: "W1", word: "das Haus"}' in context.block


async def test_a_failing_read_gives_no_context_rather_than_failing_the_call():
    service, _, _ = _service(files={})
    service._workspace = SimpleNamespace(read=_raise)
    assert await service.call_context("u1") is None


async def _raise(*args, **kwargs):
    raise RuntimeError("store down")


async def test_the_summary_lands_in_the_inbox_as_a_voice_item_of_the_senders_judgement():
    service, inbox, extractor = _service()

    assert await service.deliver_summary("u1", "a1", "ticket-1", "vokabeln", [{"request_text": "Hallo"}])

    (item,) = inbox.items
    assert extractor.calls[0][0] == "voice_tutor_project"
    assert item.source.kind is InboxSourceKind.VOICE and item.whose is InboxWhose.SENDER_JUDGEMENT
    assert item.addressee.ref == "vokabeln" and item.quoted_owner_words == ""
    assert "step_2_verbatim: Ich habe ein Haus." in item.text and "ticket-1" not in item.source.turn_id


async def test_a_missing_required_field_marks_the_item_incomplete():
    service, inbox, _ = _service(result={k: v for k, v in WHOLE.items() if k != "task"})

    await service.deliver_summary("u1", "a1", "ticket-1", "vokabeln", [{"request_text": "Hallo"}])

    assert "incomplete: task" in inbox.items[0].text


async def test_a_closed_project_takes_no_summary():
    service, inbox, extractor = _service(archived=SimpleNamespace(outcome="stopped"))

    assert not await service.deliver_summary("u1", "a1", "ticket-1", "vokabeln", [{"request_text": "Hallo"}])
    assert inbox.items == [] and extractor.calls == []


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
    service, _, _ = _service()
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)

    assert store.data[ticket_key("t1")]["instructions"].startswith("base\n\n")
    assert '{id: "W1", word: "das Haus"}' in store.data[ticket_key("t1")]["instructions"]
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor", "tutor_project": "vokabeln"}


async def test_an_unbound_tutor_call_and_other_modes_are_unchanged():
    service, _, _ = _service(bound=None)
    setup, store = _setup(service)

    await setup.prepare("t1", "u1", "a1", "web", VoiceMode.TUTOR)
    await setup.prepare("t2", "u1", "a1", "web", VoiceMode.INTERPRETER)

    assert store.data[ticket_key("t1")]["instructions"] == "base"
    assert store.data[call_kind_key("t1")] == {"call_kind": "web", "mode": "tutor"}
    assert store.data[ticket_key("t2")]["instructions"] == "base"
