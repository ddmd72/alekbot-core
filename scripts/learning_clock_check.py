"""Read-only: a user's Learning projects, each one's stored learning `clock` next to the words due on a day (never writes).

Usage: python -m scripts.learning_clock_check --user <USER_ID> [--day YYYY-MM-DD]
The bucket comes from GCS_WORKSPACE_BUCKET and the project from the environment, as in `.env`. Output stays on the
terminal: it names the user's projects and words, so it is not pasted into tracked files.
"""
import argparse
import asyncio
from datetime import date, datetime, timezone

from scripts._firestore import async_client
from src.adapters.filesystem_project_template_loader import load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.gcs_workspace_adapter import GcsWorkspaceAdapter
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.config.settings import load_settings
from src.domain.project_fold_inputs import project_file_path
from src.domain.project_registry import read_registry
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.word_schedule import DueWord, clock_from_fields, due_today


async def _text(store: GcsWorkspaceAdapter, user_id: str, slug: str, path: str) -> str:
    try:
        return (await store.read(user_id, project_file_path(slug, path))).data.decode("utf-8", errors="replace")
    except FileNotFoundError:
        return ""


async def check(user_id: str, day: date) -> None:
    settings = load_settings()
    bucket = settings.get("GCS_WORKSPACE_BUCKET") or ""
    if not bucket:
        raise SystemExit("GCS_WORKSPACE_BUCKET is not set")
    projects = FirestoreProjectStore(async_client(), settings["ENVIRONMENT_CONFIG"].projects_collection)
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    workspace = GcsWorkspaceAdapter(bucket)
    for project in await projects.list_projects(user_id):
        if project.template != ProjectType.LEARNING.value:
            continue
        template = packages.compose(project.slug, project.template, [(m.name, m.composition_params()) for m in project.modules])
        words_ledger = template.ledgers_with_role(RegistryRole.WORDS)[0]
        known = []
        for record in read_registry(await _text(workspace, user_id, project.slug, words_ledger.path), words_ledger):
            clock = clock_from_fields(record.fields) if record.fields is not None else None
            if clock is not None and record.fields is not None:
                known.append(DueWord(record.record_id, record.fields.get("word", ""), clock))
        due, later = due_today(known, day)
        print(f"{project.slug} ({'closed' if project.archived else 'open'}): words={len(known)} "
              f"due_on_{day.isoformat()}={[w.record_id for w in due]} waiting={len(later)}")
        print(f"  clock: {project.clock.model_dump(mode='json') if project.clock is not None else None}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", required=True)
    parser.add_argument("--day", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    args = parser.parse_args()
    asyncio.run(check(args.user, args.day))
