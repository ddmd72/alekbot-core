"""One-off M6 report of the `cases/` move (design `workspace_cases_root`): the owner's visible facts that name a
`projects/` path, with the path each would have after the move. The owner edits or deletes each one in the Cabinet;
this script writes nothing to Firestore.

    python scripts/with_secrets.py -- python scripts/migration/workspace_cases_facts_report.py \
        (--user-id U --account-id A | --all-active)

Ids and the project come from `.env` (`scripts/_firestore.py`, `EnvironmentConfig`); the report goes to
`scripts/memory/workspace_cases_move/` (gitignored) and the console gets counts only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from google.cloud.firestore import FieldFilter  # noqa: E402

from scripts.migration.workspace_cases_move import DEFAULT_OUT_DIR, active_users  # noqa: E402
from src.domain.entities import FactState  # noqa: E402
from src.domain.workspace import workspace_kind  # noqa: E402
from src.domain.workspace_move_map import map_old_path, referenced_paths  # noqa: E402

VISIBLE_STATES = (FactState.CURRENT.value, FactState.STALE.value)


def _strings(value: Any) -> List[str]:
    """Every string inside a metadata value (dicts and lists walked)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return []


async def facts_for(db: Any, facts_collection: str, projects: Any, user_id: str, account_id: str
                    ) -> List[Dict[str, Any]]:
    slugs = frozenset(p.slug for p in await projects.list_projects(user_id))
    query = (db.collection(facts_collection)
             .where(filter=FieldFilter("created_by_user_id", "==", user_id))
             .where(filter=FieldFilter("account_id", "==", account_id))
             .where(filter=FieldFilter("is_current", "==", True)))
    found: List[Dict[str, Any]] = []
    async for snap in query.stream():
        data = snap.to_dict() or {}
        if data.get("state") not in VISIBLE_STATES:
            continue
        texts = [data.get("text") or "", data.get("context") or "", *_strings(data.get("metadata") or {})]
        paths = sorted({p for t in texts if "projects/" in t for p in referenced_paths(t)})
        if not paths:
            continue
        found.append({"fact_id": snap.id, "state": data.get("state"), "text": data.get("text"),
                      "paths": [{"path": p, "after_move": map_old_path(p, slugs, workspace_kind(p))}
                                for p in paths]})
    return found


async def run(users: Sequence[Tuple[str, str]], out_dir: Path) -> int:
    from scripts._firestore import async_client
    from src.adapters.firestore_project_store import FirestoreProjectStore
    from src.config.environment import EnvironmentConfig

    env = EnvironmentConfig()
    db = async_client()
    projects = FirestoreProjectStore(db, env.projects_collection)
    if not users:
        users = await active_users(db, env.domain_users_collection)
    report: Dict[str, Any] = {}
    for user_id, account_id in users:
        report[user_id] = await facts_for(db, env.domain_facts_collection, projects, user_id, account_id)
        print(f"user {user_id[:8]}: facts naming projects/ = {len(report[user_id])}")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"facts-report-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"report: {path}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--all-active", action="store_true")
    who.add_argument("--user-id")
    parser.add_argument("--account-id")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()
    if args.user_id and not args.account_id:
        parser.error("--user-id needs --account-id")
    users = [] if args.all_active else [(args.user_id, args.account_id)]
    sys.exit(asyncio.run(run(users, args.out_dir)))


if __name__ == "__main__":
    main()
