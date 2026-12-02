"""ProjectCloseReminders and `UserNotificationService.post_closed_project_reminders`: after the owner's close is saved,
the project's open reminders reach his primary chat as one message, and the primary session keeps the pair (the bare
system frame as the user part, the message as the model's turn), so Smart reads it on his next turn there. In the world
of `tests/support/project_management_world.py`, with the real note store, the real session store and a recording
primary channel."""
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import List, Tuple

import pytest

from src.adapters.dateutil_recurrence_adapter import DateutilRecurrenceAdapter
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from src.config.environment import EnvironmentConfig
from src.domain.agent_note import NoteCreate
from src.domain.project_close_reminders import CloseReminder
from src.domain.project_draft import ProjectDraftKind
from src.services.localization_service import LocalizationService
from src.services.project_close_reminders import ProjectCloseReminders
from src.services.project_draft_service import ProjectDraftService
from src.services.user_notification_service import UserNotificationService
from tests.support.project_management_world import DM, P2, SLUG, U, ManagementWorld, in_project

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
WEEKLY = "FREQ=WEEKLY;BYDAY=SA"


class Channel:
    def __init__(self, broken: bool = False) -> None:
        self.posts: List[Tuple[str, str]] = []
        self.broken = broken

    async def send_literal(self, text: str, thread_id=None) -> None:
        if self.broken:
            raise RuntimeError("slack down")
        self.posts.append(("literal", text))


class Channels:
    """Every channel the service opens, by id; the posts land on the `Channel` of that id."""

    def __init__(self) -> None:
        self.by_id = {}

    def create(self, platform: str, channel_id: str) -> Channel:
        return self.by_id.setdefault(channel_id, Channel())


class World:
    def __init__(self, management: ManagementWorld) -> None:
        self.m = management
        self.notes = FirestoreAgentNoteAdapter(management.db, EnvironmentConfig())
        self.channels = Channels()
        self.notifier = UserNotificationService(
            state_repo=management.state, channel_factory=self.channels, coordinator=None, notification_sla={},
            session_store=management.chat_sessions, localization=LocalizationService(FileLocalizationAdapter()))
        users = SimpleNamespace(get_user=self._user)
        self.reminders = ProjectCloseReminders(notes=self.notes, users=users, recurrence=DateutilRecurrenceAdapter(),
                                               notifier=self.notifier, clock=lambda: NOW)
        management.service._close_reminders = self.reminders
        management.saves = ProjectDraftService(management.drafts, {k: management.service for k in ProjectDraftKind})

    @staticmethod
    async def _user(user_id: str):
        return SimpleNamespace(config=SimpleNamespace(timezone="Europe/Berlin"))

    async def reminder(self, text: str, due: datetime, slug=SLUG, recurrence=None) -> None:
        await self.notes.create_note(NoteCreate(user_id=U, text=text, instruction=f"Remind the owner: {text}.",
                                                due=due, recurrence=recurrence, project_slug=slug))

    async def close(self) -> None:
        stored = await self.m.service.propose_close(U, in_project(channel=P2), outcome="reached",
                                                    reason="You said the bed is planted.")
        await self.m.saves.save(U, stored.code)

    def primary_posts(self) -> List[Tuple[str, str]]:
        return self.channels.by_id[DM].posts if DM in self.channels.by_id else []

    async def primary_history(self):
        return (await self.m.chat_sessions.load_session(f"{U}:{DM}")).history


@pytest.fixture
async def world(kit_db):
    management = await ManagementWorld(kit_db).start()
    await management.existing(bound_channel=P2)
    return World(management)


EXPECTED = ("Project `herb-bed` is closed, and these of its reminders are still set; they keep firing here as they "
            "are:\n- Water the herb bed: next 2026-12-05 08:30, repeats {weekly}\n"
            "- Order seeds for spring: 2027-01-10 10:00, once\nTell me which to keep, move or cancel.")


async def test_a_close_lists_the_projects_open_reminders_in_the_primary_chat_and_its_session(world):
    await world.reminder("Order seeds for spring", datetime(2027, 1, 10, 9, 0, tzinfo=timezone.utc))
    await world.reminder("Water the herb bed", datetime(2026, 12, 5, 7, 30, tzinfo=timezone.utc), recurrence=WEEKLY)
    await world.reminder("Call the plumber", datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc), slug=None)
    await world.reminder("Lock the garden shed", datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc), slug="pond-plan")
    await world.close()
    text = EXPECTED.format(weekly=DateutilRecurrenceAdapter().describe(WEEKLY))
    assert world.primary_posts() == [("literal", text)]
    history = await world.primary_history()
    assert [(m.role, m.parts[0].text) for m in history] == [
        ("user", "[System: project herb-bed closed — Alek listed its open reminders]"), ("model", text)]
    assert history[1].parts[0].full_text == text
    assert [n.text for n in await world.notes.list_active_notes(U, NOW)] == [          # nothing changed by the close
        "Order seeds for spring", "Water the herb bed", "Call the plumber", "Lock the garden shed"]


async def test_a_close_without_open_reminders_sends_nothing(world):
    await world.reminder("Call the plumber", datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc), slug=None)
    await world.reminder("Water the herb bed", datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc))   # fired already
    await world.close()
    assert world.primary_posts() == [] and await world.primary_history() == []
    assert (await world.m.store.get_project(U, SLUG)).archived is not None


async def test_a_notice_that_fails_never_changes_the_saved_close(world, monkeypatch):
    await world.reminder("Order seeds for spring", datetime(2027, 1, 10, 9, 0, tzinfo=timezone.utc))

    async def down(*args, **kwargs):
        raise RuntimeError("notes store down")
    monkeypatch.setattr(world.notes, "list_active_notes", down)
    await world.close()
    assert world.primary_posts() == [] and await world.primary_history() == []
    assert (await world.m.store.get_project(U, SLUG)).archived.outcome == "reached"


async def test_a_post_that_fails_stores_no_pair_and_no_primary_posts_nothing(world):
    one = [CloseReminder(text="Order seeds for spring", when="2027-01-10 10:00")]
    world.channels.by_id[DM] = Channel(broken=True)
    assert await world.notifier.post_closed_project_reminders(U, SLUG, one) is False
    assert await world.primary_history() == []
    await world.m.state._primary_collection.document(U).delete()
    world.channels.by_id.clear()
    assert await world.notifier.post_closed_project_reminders(U, SLUG, one) is False
    assert world.channels.by_id == {}
    assert await world.notifier.post_closed_project_reminders(U, SLUG, []) is False
