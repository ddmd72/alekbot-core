"""`learner_record`'s `due_today` takes the silence ladder's round cap (`LearningSilenceReader.round_cap`), so the tool
lists the words the learning clock's round counted: cut to the most needed after two full silent days, read from the
stored owner turn and the calls kept in the project, never from stored ladder state. Over the record tool's world
(`test_workspace_service_catalogue_record.World`): the real project store over `EvalDb`, the shipped packages and the
in-memory workspace store."""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
from src.domain.learning_silence import CUT_ROUND_CAP
from src.domain.project import Project, ProjectSessionState
from src.domain.tutor_call_review_texts import TUTOR_CALL_ORIGIN, call_file_path
from src.domain.user import UserProfile
from src.domain.word_schedule import ROUND_CAP
from src.services.learning_silence_reader import LearningSilenceReader
from src.services.workspace_service import WorkspaceService
from tests.unit.services.test_workspace_service_catalogue_record import SETTING, TODAY, USER, World

SLUG = "vokabeln"
WORDS = 17       # between the cut cap (15) and the full one (20)


class Users:
    def __init__(self, timezone_name: str = "UTC") -> None:
        self.profile = UserProfile(user_id=USER, email="learner@example.com", account_id="a1")
        self.profile.config.timezone = timezone_name

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return self.profile if user_id == USER else None


async def _world(owner_day: Optional[date]) -> World:
    world = World()
    reader = LearningSilenceReader(projects=world.projects, workspace=world.store, users=Users())  # type: ignore[arg-type]
    world.service = WorkspaceService(world.store, registry_ledger=world.guard.ledger_for,
                                     registry_template=world.guard.catalogues, round_cap=reader.round_cap)
    at = datetime(owner_day.year, owner_day.month, owner_day.day, 9, tzinfo=timezone.utc) if owner_day else None
    assert await world.projects.create_project(Project(
        user_id=USER, slug=SLUG, template="learning", execution=SETTING, provenance_key="amber-falcon-river",
        created_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
        session=ProjectSessionState(last_finished_owner_turn_started_at=at)))
    call = world.call(tools={LEARNER_RECORD_TOOL})
    for i in range(WORDS):
        added = await world.service.catalogue_record(call, SLUG, LEARNER_RECORD_TOOL,
                                                     {"kind": "word", "op": "add", "word": f"W{i}"}, TODAY)
        assert not added.failed, added.text
    return world


async def _due(world: World) -> str:
    answer = await world.service.catalogue_record(world.call(tools={LEARNER_RECORD_TOOL}), SLUG, LEARNER_RECORD_TOOL,
                                                  {"op": "due_today"}, TODAY)
    assert not answer.failed, answer.text
    return answer.text


def _listed(text: str) -> int:
    return len(text.splitlines()) - 1


async def test_due_today_follows_the_cut_after_two_full_silent_days():
    assert _listed(await _due(await _world(TODAY - timedelta(days=2)))) == WORDS
    cut = await _due(await _world(TODAY - timedelta(days=3)))
    assert _listed(cut) == CUT_ROUND_CAP and f"{WORDS - CUT_ROUND_CAP} more are due" in cut


async def test_a_call_kept_in_the_project_lifts_the_cut():
    world = await _world(TODAY - timedelta(days=5))
    world.store.seed(USER, call_file_path(SLUG, f"call-{(TODAY - timedelta(days=1)).isoformat()}-1830-0a1b2c3d.md"),
                     "# Call", origin=TUTOR_CALL_ORIGIN)
    assert _listed(await _due(world)) == WORDS


async def test_no_known_activity_and_no_reader_give_the_full_round():
    assert _listed(await _due(await _world(None))) == WORDS
    reader = LearningSilenceReader(projects=World().projects, workspace=World().store, users=Users())  # type: ignore[arg-type]
    assert await reader.round_cap(USER, "no-such-project", TODAY) == ROUND_CAP

