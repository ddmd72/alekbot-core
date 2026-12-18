"""One-off: give one existing Learning project its language's course map (alek-ops designs/learning_cycle_plan.md, Ю1).

A project created after the course packs shipped is seeded by code the first time its profile names a language that
has a pack. A project whose profile named its language before that holds no map; this script seeds one named project
the same way (`course_pack.seed_course`): the pack's phrase stages as topics at the end of topics.md (a block already
there by topic and name is not added twice; the learner's own topics stay as they are), targets.md with its heading
line, and course_map.md last. A project that already holds a course map is left alone.

Dry run by default: it prints what it would write and writes nothing. `--write` writes, each file under the generation
it read (a file changed meanwhile fails the write; run it again).

Usage: python -m scripts.learning_course_map_seed --user <USER_ID> --project <SLUG> [--pack <CODE>] [--write]
`--pack` names the pack when the profile's language does not select one (`es`). The bucket comes from
GCS_WORKSPACE_BUCKET and the project from the environment, as in `.env`. Output stays on the terminal: it names the
user's project and topics, so it is not pasted into tracked files.
"""
import argparse
import asyncio
from datetime import date, datetime, timezone
from typing import List, Optional

from src.domain.course_map import COURSE_MAP_FILE
from src.domain.course_pack import CoursePack, seed_course
from src.domain.project_fold_inputs import project_file_path
from src.domain.project_packages import ProjectPackages
from src.domain.project_registry import read_registry
from src.domain.project_template import LOG_FILE, ProjectType, RegistryRole
from src.domain.workspace import WorkspaceWriteMeta
from src.ports.project_store_port import ProjectStorePort
from src.ports.workspace_store_port import WorkspaceStorePort

SEED_ORIGIN = "background:course_map_seed"


class SeedRefused(Exception):
    """The project cannot be seeded; the message says why."""


async def _text(store: WorkspaceStorePort, user_id: str, path: str) -> tuple:
    try:
        blob = await store.read(user_id, path)
    except FileNotFoundError:
        return "", 0
    return blob.data.decode("utf-8", errors="replace"), blob.entry.generation


def _pack(packages: ProjectPackages, language: str, code: Optional[str]) -> CoursePack:
    if code:
        found = next((p for p in packages.type_package(ProjectType.LEARNING).course_packs if p.code == code), None)
        if found is None:
            raise SeedRefused(f"no course pack {code!r}")
        return found
    found = packages.course_pack(ProjectType.LEARNING, language)
    if found is None:
        raise SeedRefused(f"the profile's language {language!r} selects no course pack; name one with --pack")
    return found


async def seed_project(workspace: WorkspaceStorePort, projects: ProjectStorePort, packages: ProjectPackages,
                       user_id: str, slug: str, *, today: date, pack_code: Optional[str] = None,
                       write: bool = False) -> List[str]:
    """The report of seeding one project (and, with `write`, the writes done). SeedRefused when there is no such
    Learning project or no pack serves it."""
    project = await projects.get_project(user_id, slug)
    if project is None or project.template != ProjectType.LEARNING.value:
        raise SeedRefused(f"{slug}: no Learning project of that name")
    template = packages.compose(project.slug, project.template,
                                [(m.name, m.composition_params()) for m in project.modules])
    profile = template.ledgers_with_role(RegistryRole.PROFILE)[0]
    profile_text, _ = await _text(workspace, user_id, project_file_path(slug, profile.path))
    record = next((r for r in read_registry(profile_text, profile) if r.fields is not None), None)
    language = (record.fields or {}).get("language", "") if record is not None else ""
    pack = _pack(packages, language, pack_code)
    paths = [COURSE_MAP_FILE, *(r.path for r in template.ledgers_with_role(RegistryRole.BLOCKS)),
             *(r.path for r in template.ledgers_with_role(RegistryRole.TARGETS))]
    texts, generations = {}, {}
    for relative in paths:
        texts[relative], generations[relative] = await _text(workspace, user_id, project_file_path(slug, relative))
    report = [f"{slug}: profile language {language!r}, pack {pack.code} ({pack.language})"]
    if texts[COURSE_MAP_FILE].strip():
        return [*report, "course_map.md is already there: nothing to do"]
    log_text, _ = await _text(workspace, user_id, project_file_path(slug, LOG_FILE))
    seed = seed_course(pack, template, texts, log_text, today)
    for relative in sorted(seed.files, key=lambda r: r == COURSE_MAP_FILE):   # the map last, as the service writes it
        old, new = texts.get(relative, ""), seed.files[relative]
        added = [line for line in new.splitlines() if line not in set(old.splitlines())]
        verb = "create" if not old else "update"
        report.append(f"{verb} {relative}: {len(added)} new lines" + ("" if relative == COURSE_MAP_FILE else ":"))
        if relative != COURSE_MAP_FILE:
            report.extend(f"  + {line}" for line in added)
        if write:
            await workspace.put(user_id, project_file_path(slug, relative), new.encode("utf-8"),
                                WorkspaceWriteMeta(origin=SEED_ORIGIN), generations[relative])
    report.append("written" if write else "dry run: nothing written (pass --write to write)")
    return report


async def _main(user_id: str, slug: str, pack_code: Optional[str], write: bool) -> None:
    from scripts._firestore import async_client
    from src.adapters.filesystem_project_template_loader import load_project_packages
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.adapters.gcs_workspace_adapter import GcsWorkspaceAdapter
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    from src.config.settings import load_settings
    settings = load_settings()
    bucket = settings.get("GCS_WORKSPACE_BUCKET") or ""
    if not bucket:
        raise SystemExit("GCS_WORKSPACE_BUCKET is not set")
    projects = FirestoreProjectStore(async_client(), settings["ENVIRONMENT_CONFIG"].projects_collection)
    try:
        lines = await seed_project(GcsWorkspaceAdapter(bucket), projects, load_project_packages(PROJECT_PACKAGES_ROOT),
                                   user_id, slug, today=datetime.now(timezone.utc).date(), pack_code=pack_code,
                                   write=write)
    except SeedRefused as e:
        raise SystemExit(str(e)) from None
    for line in lines:
        print(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", required=True, help="the user id the project belongs to")
    parser.add_argument("--project", required=True, help="the Learning project's slug")
    parser.add_argument("--pack", default=None, help="the pack's code, when the profile's language selects none")
    parser.add_argument("--write", action="store_true", help="write the files (default: dry run, nothing written)")
    args = parser.parse_args()
    asyncio.run(_main(args.user, args.project, args.pack, args.write))
