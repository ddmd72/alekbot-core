"""The owner inbox's composition (src/composition/owner_inbox_setup.py, owner_inbox_types.py): no inbox without a task
queue, the types built from the declarative registry, and each registered type's built-in policy on the settings floor
every process resolves over."""
from datetime import time
from types import SimpleNamespace
from typing import Any, List, Mapping, Sequence, Union

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition import built_in_config, owner_inbox_setup
from src.composition.built_in_config import build_built_in_config
from src.composition.owner_inbox_setup import build_owner_inbox
from src.composition.owner_inbox_types import OWNER_INBOX_TYPES, InboxTypeDeps, InboxTypeRegistration
from src.domain.coaching_types.learning.course_name import CourseSummary
from src.domain.language import LanguageCode
from src.domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from src.domain.owner_inbox_policy import (
    InboxInvariants, InboxSchedule, InboxSettings, InboxTypePolicy, Provenance,
)
from src.domain.coaching_types.learning.lesson_call import LESSON_CALL_TYPE_ID
from src.domain.money_transaction import MONEY_TRANSACTION_TYPE_ID
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.domain.voice_note import VOICE_NOTE_TYPE_ID
from src.ports.owner_inbox_item_type_port import InboxItemTypePort
from src.services.coaching_types.learning.course_choice_service import CourseChoiceService
from src.services.project_session_service import ProjectSessionService
from tests.support.firestore_eval import EvalDb
from tests.support.fixed_language import FixedLanguage
from tests.support.lesson_call_world import Files, LessonCallWorld
from tests.support.owner_inbox_store import owner_inbox_env, owner_inbox_store
from tests.support.task_file_fakes import InMemoryMediaStorage

POLICY = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(time(8, 30), time(20, 0)), interval_days=3,
                           expire_days=60),
    invariants=InboxInvariants(provenance=Provenance.OUTSIDE, wakes_bot=True))


class _Scripted(InboxItemTypePort):
    def __init__(self, type_id: str) -> None:
        self._type_id = type_id

    @property
    def type_id(self) -> str:
        return self._type_id

    @property
    def policy(self) -> InboxTypePolicy:
        return POLICY

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        return {}

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        return HandOutcome.not_started()

    async def render(self, item: OwnerInboxItem) -> List[str]:
        return []

    async def on_final(self, item: OwnerInboxItem) -> None:
        return None


BANK = InboxTypeRegistration("bank_transaction", POLICY, lambda deps: _Scripted("bank_transaction"))
ABSENT = InboxTypeRegistration("memory_submission", POLICY, lambda deps: None)


SECRETARY_DEPS = ("workspace_service", "file_conversion_service", "users", "language_service")


def _build(task_queue: Any = object(), media: Any = None, secretary: Sequence[str] = ()):
    """`secretary` names which of the inbox secretary's dependencies are given (`SECRETARY_DEPS`, reviewer addition,
    inbox secretary): placeholders, since building the secretary calls none of them."""
    store = owner_inbox_store()
    container = SimpleNamespace(config_service=object())
    if secretary:
        container = SimpleNamespace(config_service=SimpleNamespace(effective_for=object()), context_builder=object(),
                                    assembly_service=None, quota_service=None, prompt_content_store=None)
        if "file_conversion_service" in secretary:
            container.file_conversion_service = object()
    given = {name: object() for name in ("workspace_service", "users", "language_service") if name in secretary}
    owner_zones = object()
    inbox = build_owner_inbox(store.db, owner_inbox_env(), container=container, ops=SimpleNamespace(task_queue=task_queue),
                              owner_zones=owner_zones, media=media, **given)
    return inbox, container, owner_zones


def test_there_is_no_inbox_without_a_task_queue():
    inbox, _, _ = _build(task_queue=None)

    assert inbox is None


def test_the_registered_types_are_the_voice_note_and_the_money_transaction_and_without_the_voice_notes_dependencies_the_inbox_has_only_the_money_type_and_the_shared_parts():
    # reviewer edit, owner inbox intake: money_transaction is a second registered type; since the mailbox it needs the
    # media store (its envelopes' files live there), which is given here; the voice note, whose other dependencies are
    # absent, is still left out
    # reviewer edit, inbox secretary: the money box's type is now the envelope box, whose hand-over is the secretary
    # (design E.7: one builder for every registration with an intake and a secretary), so it needs the secretary's
    # dependencies as well as the media store; they are given here
    # reviewer edit, lesson calls in the owner inbox: the lesson call is a third registered type; built only with the
    # call-file service, which is not given here, so it is left out as the voice note is
    inbox, container, owner_zones = _build(media=InMemoryMediaStorage(), secretary=SECRETARY_DEPS)

    assert [r.type_id for r in OWNER_INBOX_TYPES] == [VOICE_NOTE_TYPE_ID, MONEY_TRANSACTION_TYPE_ID, LESSON_CALL_TYPE_ID]
    assert inbox is not None and list(inbox.types) == [MONEY_TRANSACTION_TYPE_ID] and inbox.voice_notes is None
    assert inbox.settings is container.config_service and inbox.owner_zones is owner_zones
    assert inbox.chat is None and inbox.choices == () and inbox.ledger is None        # no notifications, no chat surface


def test_with_no_registered_type_the_inbox_is_built_with_no_types(monkeypatch):
    monkeypatch.setattr(owner_inbox_setup, "OWNER_INBOX_TYPES", ())

    inbox, _, _ = _build()

    assert inbox is not None and dict(inbox.types) == {}


def test_a_registered_type_is_built_and_one_whose_dependencies_are_absent_is_left_out(monkeypatch):
    monkeypatch.setattr(owner_inbox_setup, "OWNER_INBOX_TYPES", (BANK, ABSENT))

    inbox, _, _ = _build()

    assert inbox is not None and list(inbox.types) == ["bank_transaction"]


def test_a_registrations_policy_built_ins_are_the_floors_members(monkeypatch):
    monkeypatch.setattr(built_in_config, "OWNER_INBOX_TYPES", (BANK,))

    floor = build_built_in_config()

    assert floor.family("inbox_schedule") == {"bank_transaction": "interval"}
    assert floor.family("inbox_run_times") == {"bank_transaction": ["08:30", "20:00"]}
    assert floor.family("inbox_interval_days") == {"bank_transaction": 3}
    assert floor.family("inbox_expire_days") == {"bank_transaction": 60}


def test_the_floors_inbox_members_are_the_voice_notes_built_ins_of_the_rfc_and_the_money_transactions():
    floor = build_built_in_config()

    # VOICE_NOTES_RFC §9.10, §10.3: daily at 08:30, no interval (its schedule is not `interval`), 90 days to the
    # expiry of a failed item
    # reviewer edit, owner inbox intake: 30 days to expiry since the mailbox: never past the media bucket's age rule
    # (money_transaction.py)
    # reviewer edit, inbox secretary (design A.3, E.7): the money transaction box runs daily at 07:00 (no interval),
    # its expiry unchanged
    # reviewer edit, lesson calls in the owner inbox: the lesson call is on demand (press-only: never on a clock), no
    # run times, no interval, and a week to expiry (the owner's week: no open item lingers past it)
    assert floor.family("inbox_schedule") == {VOICE_NOTE_TYPE_ID: "daily", MONEY_TRANSACTION_TYPE_ID: "daily",
                                              LESSON_CALL_TYPE_ID: "on_demand"}
    assert floor.family("inbox_run_times") == {VOICE_NOTE_TYPE_ID: ["08:30"], MONEY_TRANSACTION_TYPE_ID: ["07:00"],
                                               LESSON_CALL_TYPE_ID: []}
    assert floor.family("inbox_interval_days") == {VOICE_NOTE_TYPE_ID: None, MONEY_TRANSACTION_TYPE_ID: None,
                                                   LESSON_CALL_TYPE_ID: None}
    assert floor.family("inbox_expire_days") == {VOICE_NOTE_TYPE_ID: 90, MONEY_TRANSACTION_TYPE_ID: 30,
                                                 LESSON_CALL_TYPE_ID: 7}
    assert not hasattr(floor, "inbox_to_cabinet_days") and not hasattr(floor, "inbox_digest_max_items")    # §9.10


def test_with_no_registered_type_the_floor_has_no_inbox_members(monkeypatch):
    monkeypatch.setattr(built_in_config, "OWNER_INBOX_TYPES", ())

    floor = build_built_in_config()

    assert all(not floor.family(key) for key in (
        "inbox_schedule", "inbox_run_times", "inbox_interval_days", "inbox_expire_days"))


@pytest.mark.parametrize("registration", OWNER_INBOX_TYPES + (BANK,), ids=lambda r: r.type_id)
def test_every_registrations_type_id_is_its_built_instances_id(registration):
    built = registration.build(InboxTypeDeps(db_client=object(), env_config=owner_inbox_env()))

    assert built is None or built.type_id == registration.type_id
    assert built is None or built.policy == registration.policy


@pytest.mark.parametrize("custom, system, present", [
    (["voice-notes"], [], True),
    (["shopping-list"], [], False),
    ([], ["voice-notes"], False),            # only the owner's own skill is his protocol
])
async def test_the_wake_up_asks_whether_the_owner_has_his_own_voice_notes_skill(custom, system, present):
    from src.composition.owner_inbox_types import voice_notes_skill_present

    class Skills:
        async def list_owned(self, user_id):
            return ([SimpleNamespace(name=n) for n in custom], [SimpleNamespace(name=n) for n in system])

    assert await voice_notes_skill_present(Skills())("usr-1") is present         # type: ignore[arg-type]


def test_the_money_box_is_built_only_with_the_media_store_and_the_secretary_and_the_bundle_carries_the_store():
    # reviewer edit, inbox secretary: the box's hand-over is the secretary (design E.7), so the box is built only when
    # the secretary is too; without it there would be a box no run can hand on (the removed store-only state)
    from src.services.envelope_box_item_type import EnvelopeBoxItemType
    from tests.support.task_file_fakes import InMemoryMediaStorage
    media = InMemoryMediaStorage()
    inbox, _, _ = _build(media=media, secretary=SECRETARY_DEPS)
    assert inbox is not None and list(inbox.types) == [MONEY_TRANSACTION_TYPE_ID] and inbox.media is media
    assert isinstance(inbox.types[MONEY_TRANSACTION_TYPE_ID], EnvelopeBoxItemType)
    without, _, _ = _build()
    assert without is not None and MONEY_TRANSACTION_TYPE_ID not in without.types and without.media is None
    no_media, _, _ = _build(secretary=SECRETARY_DEPS)
    assert no_media is not None and MONEY_TRANSACTION_TYPE_ID not in no_media.types
    for missing in SECRETARY_DEPS:
        partial, _, _ = _build(media=InMemoryMediaStorage(), secretary=[d for d in SECRETARY_DEPS if d != missing])
        assert partial is not None and MONEY_TRANSACTION_TYPE_ID not in partial.types, missing


class _CallFiles(Files):
    """`Files` with the press on an already sent call, which the type's build takes."""

    async def send_again(self, user_id, request):
        return True


async def _courses() -> CourseChoiceService:
    """u1's Learning project `vokabeln`, the one `LessonCallWorld`'s call opened with."""
    projects = FirestoreProjectStore(EvalDb(), "eval_projects")
    await ProjectSessionService(projects, draw_key=lambda: "amber-falcon-river").create_project(
        "u1", "vokabeln", "learning",
        ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium"))

    async def summary_of(user_id, slug):
        return CourseSummary("de")

    return CourseChoiceService(projects, None, None, summary_of)     # type: ignore[arg-type]


@pytest.mark.parametrize("with_courses, with_languages, course", [
    (True, True, "Німецька"),
    (False, True, None),
    (True, False, None),
], ids=["named", "no-courses", "no-language-service"])
async def test_a_kept_lesson_calls_card_names_its_course_in_the_callers_ui_language_when_both_are_wired(
        with_courses, with_languages, course, caplog):
    registration = next(r for r in OWNER_INBOX_TYPES if r.type_id == LESSON_CALL_TYPE_ID)
    built = registration.build(InboxTypeDeps(
        db_client=object(), env_config=owner_inbox_env(), call_text_files=_CallFiles(),     # type: ignore[arg-type]
        courses=await _courses() if with_courses else None,
        language_service=FixedLanguage(ui=LanguageCode.UK) if with_languages else None))
    world = LessonCallWorld()
    await world.ended("ticket-1")
    item = await world.item("ticket-1")
    caplog.clear()

    card = await built.render(item)

    assert card.course == course and card.lines
    # an unwired name is not asked for: asked, it would fail on every render and only the log would tell
    assert "could not be read" not in caplog.text
