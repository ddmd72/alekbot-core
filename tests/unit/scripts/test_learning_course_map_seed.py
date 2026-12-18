"""The one-off seed of an existing Learning project (`scripts/learning_course_map_seed.py`): a dry run by default that
reports and writes nothing; `--write` writes the same files the service's seed writes, the learner's own topics kept."""
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from scripts.learning_course_map_seed import SeedRefused, seed_project
from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.services.project_session_service import ProjectSessionService
from tests.support.firestore_eval import EvalDb
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
SLUG = "linguas"
TODAY = date(2026, 12, 8)
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
OWN_TOPICS = "B1 · At Farmácia Exemplo · Asking for vitamin C · open\n"
PROFILE = "PR1 · Spanish · 15 · 08:30 · - · -\n"
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
async def world():
    projects = FirestoreProjectStore(EvalDb(), "eval_projects")
    await ProjectSessionService(projects, draw_key=lambda: "amber-falcon-river").create_project(
        USER, SLUG, "learning", SETTING)
    store = InMemoryWorkspaceStore()
    store.seed(USER, f"projects/{SLUG}/profile.md", PROFILE)
    store.seed(USER, f"projects/{SLUG}/topics.md", OWN_TOPICS)
    return store, projects, load_project_packages(PROJECT_PACKAGES_ROOT)


async def test_the_dry_run_reports_the_stages_after_the_learners_topics_and_writes_nothing(world):
    store, projects, packages = world
    before = {path: len(versions) for path, versions in store.objects.items()}
    report = await seed_project(store, projects, packages, USER, SLUG, today=TODAY)
    assert report[0] == "linguas: profile language 'Spanish', pack es (Spanish (Spain))"
    assert "update topics.md: 19 new lines:" in report and "create targets.md: 1 new lines:" in report
    assert "  + B2 · Phrases, stage 1: repairing a conversation · F01-F04: asking the other side to repeat, to write it " \
           "down, to spell it · open" in report
    assert report[-1].startswith("dry run: nothing written")
    assert {path: len(versions) for path, versions in store.objects.items()} == before


async def test_write_mode_writes_the_seed_once_and_keeps_the_learners_topics(world):
    store, projects, packages = world
    await seed_project(store, projects, packages, USER, SLUG, today=TODAY, write=True)
    topics = store.live_text(USER, f"projects/{SLUG}/topics.md")
    assert topics.startswith(OWN_TOPICS) and topics.count("\n") == 20
    assert store.live_text(USER, f"projects/{SLUG}/course_map.md") == packages.course_pack("learning", "Spanish").map_text
    assert store.live_text(USER, f"projects/{SLUG}/targets.md") == "# T<n> · item · why\n"
    again = await seed_project(store, projects, packages, USER, SLUG, today=TODAY, write=True)
    assert again[-1] == "course_map.md is already there: nothing to do"


async def test_a_project_whose_language_selects_no_pack_is_refused_unless_a_pack_is_named(world):
    store, projects, packages = world
    store.seed(USER, f"projects/{SLUG}/profile.md", "PR1 · Testish · 15 · 08:30 · - · -\n")
    with pytest.raises(SeedRefused, match="selects no course pack"):
        await seed_project(store, projects, packages, USER, SLUG, today=TODAY)
    report = await seed_project(store, projects, packages, USER, SLUG, today=TODAY, pack_code="es")
    assert "pack es" in report[0]
    with pytest.raises(SeedRefused, match="no Learning project"):
        await seed_project(store, projects, packages, USER, "other", today=TODAY)


def test_the_script_explains_itself_with_help():
    out = subprocess.run([sys.executable, "-m", "scripts.learning_course_map_seed", "--help"], cwd=ROOT,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and "--write" in out.stdout and "Dry run by default" in out.stdout
